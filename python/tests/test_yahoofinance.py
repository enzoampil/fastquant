from unittest.mock import Mock

import pandas as pd
import pytest

from fastquant import get_yahoo_data
from fastquant.data.stocks import yahoofinance


@pytest.fixture
def yahoo(monkeypatch):
    client = Mock()
    monkeypatch.setattr(yahoofinance, "yf", client)
    client.download.return_value = pd.DataFrame(
        {
            "Open": [10, 12],
            "High": [12, 13],
            "Low": [9, 11],
            "Close": [11, 12],
            "Adj Close": [10.5, 12],
            "Volume": [100, 120],
        },
        index=pd.date_range("2024-01-02", periods=2, name="Date"),
    )
    return client


@pytest.mark.parametrize("multi", [False, True])
def test_yahoo_exchange_dates_and_prices(yahoo, multi):
    prices = yahoo.download.return_value
    if multi:
        prices.columns = pd.MultiIndex.from_product(
            [prices.columns, ["PTT.BK"]], names=["Price", "Ticker"]
        )
    yahoo.Ticker.return_value.dividends = pd.Series(
        [0.5], index=pd.DatetimeIndex(["2024-01-03"], tz="Asia/Bangkok")
    )
    data = get_yahoo_data("PTT.BK", "2024-01-02", "2024-01-04")
    yahoo.download.assert_called_once_with(
        "PTT.BK", start="2024-01-02", end="2024-01-04", auto_adjust=False
    )
    assert list(data) == [
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "dividend",
    ]
    assert data.index.name == "dt"
    assert data.index.equals(prices.index)
    assert data.close.tolist() == [11, 12]
    assert data.adj_close.tolist() == [10.5, 12]
    assert data.dividend.tolist() == [0, 0.5]


@pytest.mark.parametrize("dividends", [False, True])
def test_yahoo_missing_adjustment_and_no_payments(yahoo, dividends):
    yahoo.download.return_value = yahoo.download.return_value.drop(
        columns="Adj Close"
    )
    yahoo.Ticker.return_value.dividends = pd.Series(dtype=float)
    data = get_yahoo_data(
        "^GSPC", "2024-01-02", "2024-01-04", dividends=dividends
    )
    assert data.adj_close.isna().all()
    assert data.dividend.tolist() == [0, 0]
    if not dividends:
        yahoo.Ticker.assert_not_called()


def test_yahoo_rejects_multiple_tickers(yahoo):
    prices = yahoo.download.return_value
    yahoo.download.return_value = pd.concat(
        {"AAA": prices, "BBB": prices}, axis=1, names=["Ticker", "Price"]
    )
    with pytest.raises(ValueError, match="single ticker"):
        get_yahoo_data("AAA BBB", "2024-01-02", "2024-01-04")


def test_yahoo_combines_payments_on_same_day(yahoo):
    yahoo.Ticker.return_value.dividends = pd.Series(
        [0.25, 0.5], index=pd.DatetimeIndex(["2024-01-02", "2024-01-02"])
    )
    data = get_yahoo_data("AAA", "2024-01-02", "2024-01-04")
    assert data.dividend.tolist() == [0.75, 0]
