---
id: assetfeed_sentiment
title: AssetFeed sentiment
---

`examples/assetfeed_sentiment.py` runs the Sentiment Strategy on the daily sentiment index of one asset from [AssetFeed](https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=fastquant).

```
export ASSETFEED_API_KEY=your-key
python examples/assetfeed_sentiment.py AAPL
python examples/assetfeed_sentiment.py bitcoin --asset-class crypto --price-symbol BTC/USDT
```

By default it asks for the last 7 days, so treat the result as a check of the data flow, not as evidence about a strategy.

## How scores reach the backtest

- The index runs from 0 (very bearish) to 100 (very bullish). It is rescaled to -1..1, so the default `senti=0.2` buys at 60 or more and sells at 40 or less.
- A day's score is used on the first price bar after that day. For stocks, Monday gets the latest weekend day.
- A null day means too few posts to tell. It stays NaN: no buy, no sell, and nothing is filled in.
- The data is published with a delay, possibly later than the bar the score is placed on. This is a look back, not a live signal.

## Use it from your own code

With `examples` on your path:

```python
from assetfeed_sentiment import get_assetfeed_sentiment, align_to_bars
from fastquant import backtest, get_yahoo_data

sentiment = get_assetfeed_sentiment("AAPL")
data = get_yahoo_data("AAPL", "YYYY-MM-DD", "YYYY-MM-DD")  # cover the dates in sentiment.index
backtest("sentiment", data, sentiments=align_to_bars(sentiment, data), senti=0.2)
```
