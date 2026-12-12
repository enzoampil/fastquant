#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import pandas as pd
import yfinance as yf


def get_yahoo_data(symbol, start_date, end_date, dividends=True):
    """Returns pricing data for a YAHOO stock symbol.

    Parameters
    ----------
    symbol : str
        Symbol of the stock in the Yahoo. You can refer to this link:
        https://www.nasdaq.com/market-activity/stocks/screener?exchange=nasdaq.
    start_date : str
        Starting date (YYYY-MM-DD) of the period that you want to get data on
    end_date : str
        Ending date (YYYY-MM-DD) of the period you want to get data on
    dividends: bool
        Include dividends in the dataframe.

    Returns
    -------
    pandas.DataFrame
        Stock data (in OHLCAV format) for the specified company and date range
    """
    # Keep raw prices separate from adjusted prices and dividend cash flows.
    df = yf.download(symbol, start=start_date, end=end_date, auto_adjust=False)
    if isinstance(df.columns, pd.MultiIndex) and "Ticker" in df.columns.names:
        if df.columns.get_level_values("Ticker").nunique() > 1:
            raise ValueError("get_yahoo_data expects a single ticker")
        df.columns = df.columns.droplevel("Ticker")
    if "Adj Close" not in df.columns:
        df["Adj Close"] = float("nan")
    df = df.reset_index()
    rename_dict = {
        "Date": "dt",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Adj Close": "adj_close",
        "Volume": "volume",
        "Dividends": "dividend",
    }
    df["Dividends"] = 0.0
    if dividends:
        payments = yf.Ticker(symbol).dividends
        if not payments.empty:
            # Match exchange-local calendar dates without shifting them to UTC.
            payments = payments.tz_localize(None)
            payments = payments.groupby(payments.index.normalize()).sum()
            dates = df["Date"].dt.tz_localize(None).dt.normalize()
            df["Dividends"] = dates.map(payments)

    rename_list = [
        "dt",
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "dividend",
    ]
    df = df.rename(columns=rename_dict)[rename_list].drop_duplicates()
    df["dividend"] = df["dividend"].fillna(0)
    df["dt"] = pd.to_datetime(df.dt)
    return df.set_index("dt")
