#!/usr/bin/env python3
"""
Backtest the Sentiment Strategy on AssetFeed's daily sentiment index.

Set ASSETFEED_API_KEY, then:

    python examples/assetfeed_sentiment.py AAPL
    python examples/assetfeed_sentiment.py bitcoin --asset-class crypto --price-symbol BTC/USDT

API reference:
https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=fastquant
"""

import argparse
import os

import pandas as pd
import requests

API_URL = "https://api.assetfeed.com/api/v2/get_chart_data"


def _index_value(value):
    """A value of the index, or NaN when there is none or it is not from 0 to 100."""
    if isinstance(value, (int, float)) and 0 <= value <= 100:
        return float(value)
    return float("nan")


def get_assetfeed_sentiment(identifier, asset_class="stock", days=7, api_key=None):
    """
    Daily sentiment of one asset from AssetFeed.

    Parameters
    ----------
    identifier : str
        Ticker such as "AAPL" or "BTC"; a coin can also be given by its slug ("bitcoin")
    asset_class : str
        "stock", "crypto", etc.
    days : int
        Length of the window to request
    api_key : str
        Defaults to the ASSETFEED_API_KEY environment variable

    Returns
    -------
    pandas.DataFrame
        Indexed by dt, with a sentiment_score column in [-1, 1].
        The index runs from 0 (very bearish) to 100 (very bullish), so 50 maps to 0.
        Days with too few posts to tell are NaN.
    """
    api_key = api_key or os.environ.get("ASSETFEED_API_KEY")
    if not api_key:
        raise ValueError("Set the ASSETFEED_API_KEY environment variable")

    response = requests.get(
        API_URL,
        params={
            "class": asset_class,
            "identifier": identifier,
            "kind": "index",
            "days": days,
        },
        headers={"X-Api-Token": api_key},
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError("AssetFeed request failed: {}".format(body))

    series = body["data"]["series"]
    index = pd.DatetimeIndex([point["date"] for point in series], name="dt")
    values = pd.Series(
        [_index_value(point["value"]) for point in series], index=index, dtype=float
    )
    return ((values - 50) / 50).to_frame("sentiment_score").sort_index()


def align_to_bars(sentiment, prices):
    """
    Put each day's score on the first price bar dated after that day.

    A day's score is only complete once the day is over, so trading on it at
    that day's close would let the backtest look ahead. When several days lead
    to the same bar (a weekend), the latest day wins. Bars without a score stay
    NaN, which the Sentiment Strategy neither buys nor sells on.

    Both inputs need a DatetimeIndex without a timezone, oldest first.
    """
    aligned = pd.Series(float("nan"), index=prices.index)
    for day, score in sentiment["sentiment_score"].items():
        position = prices.index.searchsorted(day + pd.Timedelta(days=1))
        # position 0: the day is older than the price data itself
        if 0 < position < len(prices):
            aligned.iloc[position] = score
    return aligned


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument(
        "identifier", help="Stock or coin ticker (AAPL, BTC), or a coin slug (bitcoin)"
    )
    parser.add_argument("--asset-class", default="stock")
    parser.add_argument(
        "--price-symbol",
        help="Yahoo symbol, or exchange pair for crypto. Defaults to the identifier",
    )
    parser.add_argument("--senti", type=float, default=0.2, help="buy/sell threshold")
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args(argv)

    from fastquant import backtest, get_crypto_data, get_yahoo_data

    try:
        sentiment = get_assetfeed_sentiment(args.identifier, args.asset_class)
    except (
        requests.RequestException,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as error:
        raise SystemExit("Could not read AssetFeed data: {}".format(error))
    if sentiment.empty:
        raise SystemExit("AssetFeed returned no days for " + args.identifier)

    # Follow the dates that actually arrived, and stop at yesterday: the last
    # complete bar. get_crypto_data can hang on an end date with no candle yet.
    yesterday = pd.Timestamp.today().normalize() - pd.Timedelta(days=1)
    first_bar = sentiment.index[0] - pd.Timedelta(days=5)
    last_bar = min(sentiment.index[-1] + pd.Timedelta(days=5), yesterday)
    if args.asset_class == "crypto":
        get_prices, end = get_crypto_data, last_bar
    else:
        # get_yahoo_data leaves the end date out
        get_prices, end = get_yahoo_data, last_bar + pd.Timedelta(days=1)
    prices = get_prices(
        args.price_symbol or args.identifier,
        first_bar.strftime("%Y-%m-%d"),
        end.strftime("%Y-%m-%d"),
    )
    # An unfinished row without a close would turn the portfolio value into NaN
    prices = prices.dropna(subset=["close"])

    scores = align_to_bars(sentiment, prices)
    if scores.isna().all():
        raise SystemExit("No sentiment score falls on a price bar")
    print("Scores by price bar:")
    print(scores.dropna().to_string())

    return backtest(
        "sentiment", prices, sentiments=scores, senti=args.senti, plot=args.plot
    )


if __name__ == "__main__":
    main()
