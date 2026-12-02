"""共用結構規則：ZigZag 轉折、前置趨勢、突破、失效。

- 所有距離都以 ATR（20 日平均真實波幅）為單位，不同價位、不同波動的股票可以比較。
- 轉折只用「當時已經知道」的資料判定（反向走了 k × ATR 才確認），出題時不會偷看未來。
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..training import atr

RULE_VERSION = "2026.12-2"
K_PIVOT = 2.5            # 轉折門檻（ATR 倍數）
BREAK_ATR = 0.3          # 收盤越過頸線多少才算突破
VOL_RATIO = 1.3          # 突破日量 ≥ 20 日均量的倍數
CONFIRM_BARS = 30        # 最後一個轉折後多少根內要突破
FAIL_BARS = 3            # 突破後幾根內收回算假突破
PRIOR_BARS, PRIOR_ATR = 40, 3.0   # 前置趨勢：型態前 40 根的「淨」移動至少 3 ATR（上漲途中的回檔不算下跌趨勢）


@dataclass(frozen=True)
class Pivot:
    i: int           # 第幾根
    price: float
    kind: str        # "H" 或 "L"
    confirmed_at: int  # 第幾根時才確認（之前的人看不到這個轉折）


def prepare(d: pd.DataFrame) -> pd.DataFrame:
    """欄位統一成 Open/High/Low/Close/Volume，並加上 ATR 與 20 日均量。"""
    d = d[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "High", "Low", "Close"]).copy()
    d["ATR"] = atr(d)
    d["VOL20"] = d["Volume"].rolling(20).mean()
    return d


def zigzag(d: pd.DataFrame, k: float = K_PIVOT) -> list[Pivot]:
    """價格從極值反向移動超過 k × ATR，才確認那個極值是轉折。"""
    a = d["ATR"].bfill().to_numpy()
    hi, lo = d["High"].to_numpy(), d["Low"].to_numpy()
    out: list[Pivot] = []
    if len(d) < 2:
        return out
    mode, ext_i, ext = 0, 0, 0.0
    lo_i = hi_i = 0
    for i in range(1, len(d)):
        th = k * a[i]
        if mode == 0:
            if hi[i] >= hi[hi_i]:
                hi_i = i
            if lo[i] <= lo[lo_i]:
                lo_i = i
            if hi[i] - lo[lo_i] > th and lo_i < i:
                out.append(Pivot(lo_i, float(lo[lo_i]), "L", i))
                mode, ext_i, ext = 1, i, hi[i]
            elif hi[hi_i] - lo[i] > th and hi_i < i:
                out.append(Pivot(hi_i, float(hi[hi_i]), "H", i))
                mode, ext_i, ext = -1, i, lo[i]
        elif mode == 1:
            if hi[i] >= ext:
                ext_i, ext = i, hi[i]
            elif ext - lo[i] > th:
                out.append(Pivot(ext_i, float(ext), "H", i))
                mode, ext_i, ext = -1, i, lo[i]
        else:
            if lo[i] <= ext:
                ext_i, ext = i, lo[i]
            elif hi[i] - ext > th:
                out.append(Pivot(ext_i, float(ext), "L", i))
                mode, ext_i, ext = 1, i, hi[i]
    return out


def known(pivots: list[Pivot], upto: int) -> list[Pivot]:
    """到第 upto 根為止已經確認的轉折。"""
    return [p for p in pivots if p.confirmed_at <= upto]


def prior_trend(d: pd.DataFrame, start: int, direction: int, price: float | None = None) -> bool:
    """型態開始（start，價位 price）前 PRIOR_BARS 根，價格朝 direction（+1 漲／-1 跌）淨移動至少 PRIOR_ATR 個 ATR。

    兩個條件都要：從窗口第一根收盤到起點是淨下跌（或上漲），而且窗口內的最高（最低）點到起點也夠遠。
    只看「高點到起點」會把上漲途中的回檔誤當成下跌趨勢。
    """
    a = d["ATR"].iloc[start]
    w = d.iloc[max(0, start - PRIOR_BARS):start + 1]
    if len(w) < 10 or pd.isna(a):
        return False
    px = float(w["Close"].iloc[-1] if price is None else price)
    net = px - float(w["Close"].iloc[0])
    swing = (px - w["High"].max()) if direction < 0 else (px - w["Low"].min())
    need = PRIOR_ATR * a
    return direction * net >= need and direction * swing >= need


@dataclass(frozen=True)
class Break:
    status: str            # 形成中／已確認／已確認但量未增／已失效
    at: int | None         # 狀態改變的那一根
    volume_ok: bool | None


def evaluate(d: pd.DataFrame, start: int, upto: int, neck: float, invalid: float, up: bool,
             slope: float = 0.0, origin: int | None = None) -> Break:
    """從 start 到 upto（含），依規則判斷突破或失效；只看收盤。

    頸線可以傾斜：第 j 根的頸線＝neck + slope × (j − origin)（雙底、雙頂 slope＝0）。
    """
    base = neck
    origin = start if origin is None else origin
    end = min(upto, start + CONFIRM_BARS - 1, len(d) - 1)
    for j in range(start, end + 1):
        neck = base + slope * (j - origin)
        c, a = d["Close"].iloc[j], d["ATR"].iloc[j]
        if (up and c < invalid) or (not up and c > invalid):
            return Break("已失效", j, None)
        if (up and c >= neck + BREAK_ATR * a) or (not up and c <= neck - BREAK_ATR * a):
            vol_ok = bool(d["Volume"].iloc[j] >= VOL_RATIO * d["VOL20"].iloc[j]) if pd.notna(d["VOL20"].iloc[j]) else None
            # 假突破：之後 FAIL_BARS 根內收回頸線內
            for m in range(j + 1, min(j + FAIL_BARS, upto) + 1):
                cm, neck = d["Close"].iloc[m], base + slope * (m - origin)
                if (up and cm < neck) or (not up and cm > neck):
                    return Break("已失效", m, vol_ok)
            return Break("已確認" if vol_ok else "已確認但量未增", j, vol_ok)
    if upto >= start + CONFIRM_BARS - 1:
        return Break("已失效", start + CONFIRM_BARS - 1, None)      # 時間內沒有突破
    return Break("形成中", None, None)
