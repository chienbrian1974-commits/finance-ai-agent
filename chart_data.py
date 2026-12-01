"""把現有的行情與指標整理成圖表元件要的格式。不做任何新的計算：指標來自 price_chart.prepare（core.indicators）。"""
from __future__ import annotations

import hashlib

import pandas as pd

from core.instruments import Instrument
from design.tokens import up_down

COLUMNS = {"o": "Open", "h": "High", "l": "Low", "c": "Close", "v": "Volume", "sma20": "SMA20", "sma50": "SMA50", "sma60": "SMA60",
           "bbu": "BB_up", "bbl": "BB_low", "rsi": "RSI14", "macd": "MACD", "sig": "Signal", "hist": "Hist"}


def _values(s: pd.Series, digits: int) -> list:
    return [None if pd.isna(v) else round(float(v), digits) for v in s]


def payload(d: pd.DataFrame, inst: Instrument, *, full: bool, partial: bool, basis: str, prefs: dict | None = None) -> dict:
    """缺值送 None（圖上留空，不補值）；日期是交易所當地日期，只含有資料的交易日。"""
    d = d[~d.index.duplicated(keep="last")].sort_index()
    d = d[d[["Open", "High", "Low", "Close"]].notna().all(axis=1)]
    unit = 1000 if inst.market == "TW" else 1
    cols = {}
    for k, name in COLUMNS.items():
        s = d[name] / unit if k == "v" else d[name]
        cols[k] = _values(s, 0 if k == "v" else 4)
    times = [f"{x:%Y-%m-%d}" for x in d.index]
    sig = hashlib.md5(f"{inst.symbol}|{basis}|{times[0] if times else ''}|{times[-1] if times else ''}|{len(times)}|{cols['c'][-3:]}|{cols['v'][-1:]}|{cols['c'][:2]}".encode()).hexdigest()
    up, down = up_down(inst.market)
    return {"symbol": f"{inst.symbol}", "version": sig, "code": inst.code, "name": inst.company_name, "t": times, "d": cols, "up": up, "down": down,
            "unit": "張" if inst.market == "TW" else "股", "full": full, "partial": partial, "prefs": prefs or {}}
