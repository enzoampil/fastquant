#!/usr/bin/env python3
import datetime
import importlib.util
from pathlib import Path

import pandas as pd
import pytest

import fastquant
from fastquant import backtest

EXAMPLE = Path(__file__).parents[2] / "examples" / "assetfeed_sentiment.py"
spec = importlib.util.spec_from_file_location("assetfeed_sentiment", str(EXAMPLE))
assetfeed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assetfeed)

# Seven days that end the day before yesterday
LAST_DAY = datetime.date.today() - datetime.timedelta(days=2)
DAYS = [LAST_DAY - datetime.timedelta(days=6 - i) for i in range(7)]
VALUES = [70, None, 50, 30, 55, 45, 52]


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


@pytest.fixture
def api(monkeypatch):
    calls = []
    body = {
        "success": True,
        "data": {
            "series": [
                {"date": day.isoformat(), "value": value}
                for day, value in zip(DAYS, VALUES)
            ]
        },
    }

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(body)

    monkeypatch.setattr(assetfeed.requests, "get", fake_get)
    monkeypatch.setenv("ASSETFEED_API_KEY", "test-key")
    return calls


def daily_prices(first, last):
    index = pd.date_range(first, last, name="dt")
    close = [100.0 + i for i in range(len(index))]
    return pd.DataFrame({"close": close, "open": close}, index=index)


def scores_for(values, first_day):
    index = pd.date_range(first_day, periods=len(values), name="dt")
    return pd.DataFrame({"sentiment_score": values}, index=index)


def test_request_and_scaling(api):
    sentiment = assetfeed.get_assetfeed_sentiment("AAPL")

    url, kwargs = api[0]
    assert url == "https://api.assetfeed.com/api/v2/get_chart_data"
    assert kwargs["params"] == {
        "class": "stock",
        "identifier": "AAPL",
        "kind": "index",
        "days": 7,
    }
    assert kwargs["headers"] == {"X-Api-Token": "test-key"}
    assert list(sentiment.index) == list(pd.to_datetime(DAYS))
    assert sentiment.sentiment_score.iloc[0] == pytest.approx(0.4)
    assert sentiment.sentiment_score.iloc[3] == pytest.approx(-0.4)
    # A null day is unknown, not zero
    assert pd.isna(sentiment.sentiment_score.iloc[1])


def test_missing_key(monkeypatch):
    monkeypatch.delenv("ASSETFEED_API_KEY", raising=False)
    with pytest.raises(ValueError):
        assetfeed.get_assetfeed_sentiment("AAPL")


def test_unsuccessful_reply(monkeypatch):
    monkeypatch.setattr(
        assetfeed.requests,
        "get",
        lambda url, **kwargs: FakeResponse({"success": False}),
    )
    with pytest.raises(RuntimeError):
        assetfeed.get_assetfeed_sentiment("AAPL", api_key="test-key")


def reply_with(monkeypatch, values):
    series = [
        {"date": day.isoformat(), "value": value} for day, value in zip(DAYS, values)
    ]
    body = {"success": True, "data": {"series": series}}
    monkeypatch.setattr(
        assetfeed.requests, "get", lambda url, **kwargs: FakeResponse(body)
    )


def test_values_outside_the_index_are_unknown(monkeypatch):
    reply_with(monkeypatch, [500, -1, float("inf"), "n/a", 10**400, 100, 0])
    scores = assetfeed.get_assetfeed_sentiment("AAPL", api_key="test-key")

    assert scores.sentiment_score.iloc[:5].isna().all()
    assert list(scores.sentiment_score.iloc[5:]) == [1.0, -1.0]


@pytest.mark.parametrize(
    "error",
    [
        assetfeed.requests.exceptions.ChunkedEncodingError("cut off"),
        assetfeed.requests.exceptions.ConnectionError("dropped"),
        ValueError("not json"),
    ],
)
def test_command_line_explains_a_broken_reply(monkeypatch, error):
    def broken_get(url, **kwargs):
        raise error

    monkeypatch.setattr(assetfeed.requests, "get", broken_get)
    monkeypatch.setenv("ASSETFEED_API_KEY", "test-key")

    with pytest.raises(SystemExit, match="Could not read AssetFeed data"):
        assetfeed.main(["AAPL"])


def test_score_goes_to_the_next_bar():
    prices = daily_prices("2025-03-03", "2025-03-07")
    scores = assetfeed.align_to_bars(
        scores_for([0.5, float("nan"), -0.5], "2025-03-03"), prices
    )

    assert pd.isna(scores["2025-03-03"])
    assert scores["2025-03-04"] == 0.5
    # The unknown day is not filled from the day before
    assert pd.isna(scores["2025-03-05"])
    assert scores["2025-03-06"] == -0.5
    assert pd.isna(scores["2025-03-07"])


def test_weekend_goes_to_monday():
    # Friday 2025-03-07 to Sunday 2025-03-09, prices on weekdays only
    index = pd.DatetimeIndex(["2025-03-06", "2025-03-07", "2025-03-10"], name="dt")
    prices = pd.DataFrame({"close": [1.0, 2.0, 3.0]}, index=index)
    scores = assetfeed.align_to_bars(scores_for([0.5, 0.1, -0.3], "2025-03-07"), prices)

    assert scores.dropna().to_dict() == {pd.Timestamp("2025-03-10"): -0.3}


def test_strategy_trades_on_seven_days(api):
    sentiment = assetfeed.get_assetfeed_sentiment("AAPL")
    prices = daily_prices(DAYS[0], LAST_DAY + datetime.timedelta(days=1))

    _, history = backtest(
        "sentiment",
        prices,
        sentiments=assetfeed.align_to_bars(sentiment, prices),
        senti=0.2,
        plot=False,
        verbose=0,
        return_history=True,
    )

    orders = history["orders"]
    # 70 on day one buys at the close of day two, 30 on day four sells on day five
    assert list(orders.type) == ["buy", "sell"]
    assert list(orders.price) == pytest.approx(
        [prices.close.iloc[1], prices.close.iloc[4]], rel=0.002
    )


@pytest.mark.parametrize(
    "argv, loader, end_offset",
    [
        # get_yahoo_data leaves the end date out, get_crypto_data keeps it
        (["AAPL"], "get_yahoo_data", 0),
        (["bitcoin", "--asset-class", "crypto"], "get_crypto_data", -1),
    ],
)
def test_command_line(api, monkeypatch, capsys, argv, loader, end_offset):
    requested = []

    def fake_prices(symbol, start, end):
        requested.append((symbol, start, end))
        prices = daily_prices(start, LAST_DAY + datetime.timedelta(days=1))
        # Yahoo can return a last row that has no close yet
        prices.iloc[-1, prices.columns.get_loc("close")] = float("nan")
        return prices

    monkeypatch.setattr(fastquant, loader, fake_prices)

    result = assetfeed.main(argv)

    # Prices never reach past the last complete day
    start = DAYS[0] - datetime.timedelta(days=5)
    end = datetime.date.today() + datetime.timedelta(days=end_offset)
    assert requested == [(argv[0], str(start), str(end))]
    assert len(result) == 1
    assert not result.final_value.isna().any()
    assert "Scores by price bar:" in capsys.readouterr().out
