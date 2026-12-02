"""學院的標記圖（Lightweight Charts，和個股圖共用同一份函式庫）。

payload 由 academy_ui.chart_payload 產生：題目 K 線（決定日收盤＝100）、成交量倍數、ATR、顏色，
揭曉時再加上後續走勢與參考答案。使用者的標記經 clean_marks 檢查後才拿去評分。
"""
from __future__ import annotations

import math
from pathlib import Path

import streamlit as st

from stock_chart import LIB

HERE = Path(__file__).resolve().parent
LEVELS, LINES = ("neck", "confirm", "invalid"), ("neck_line", "upper_line", "lower_line")
EMPTY = {"pivots": [], **{k: None for k in LEVELS + LINES}}


def _js() -> str:
    return f"if(!window.LightweightCharts){{{LIB.read_text(encoding='utf-8')}}}\n" + (HERE / "chart.js").read_text(encoding="utf-8")


@st.cache_resource(show_spinner=False)
def _component(stamp: float):
    return st.components.v2.component("tradepilot_academy_chart", html=(HERE / "chart.html").read_text(encoding="utf-8"),
                                      css=(HERE / "chart.css").read_text(encoding="utf-8"), js=_js())


def _num(v, lo: float, hi: float) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi else None


def clean_marks(m, n_bars: int) -> dict:
    """瀏覽器送回來的標記：型別、範圍都檢查；不合格的部分捨棄。"""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in EMPTY.items()}
    if not isinstance(m, dict):
        return out
    piv = []
    for p in m.get("pivots") or []:
        if isinstance(p, (list, tuple)) and len(p) == 3 and isinstance(p[0], int) and 0 <= p[0] < n_bars and p[2] in ("H", "L"):
            price = _num(p[1], 0, 1e6)
            if price is not None:
                piv.append((p[0], price, p[2]))
    out["pivots"] = sorted(dict((p[0], p) for p in piv).values())[:6]
    for k in LEVELS:
        out[k] = _num(m.get(k), 0, 1e6)
    for k in LINES:
        nl = m.get(k)
        if isinstance(nl, (list, tuple)) and len(nl) == 2:
            pts = []
            for q in nl:
                if isinstance(q, (list, tuple)) and len(q) == 2 and isinstance(q[0], int) and 0 <= q[0] < n_bars and _num(q[1], 0, 1e6) is not None:
                    pts.append((q[0], float(q[1])))
            if len(pts) == 2 and pts[0][0] != pts[1][0]:
                out[k] = sorted(pts)
    return out


def line_value(marks: dict, key: str, at: int) -> float | None:
    """第 at 根的價位：有兩點連線（key_line）時延伸計算，否則用水平價位 key。"""
    nl = marks.get(key + "_line")
    if nl:
        (i1, p1), (i2, p2) = nl
        return p1 + (p2 - p1) / (i2 - i1) * (at - i1)
    return marks.get(key)


def line_slope(marks: dict, key: str, atr: float) -> str | None:
    """兩點連線的方向（水平／向上／向下），整段變化 ≤ 0.75 ATR 視為水平；沒有畫線回傳 None。"""
    nl = marks.get(key + "_line")
    if not nl:
        return None
    (_, p1), (_, p2) = nl
    return "水平" if abs(p2 - p1) <= 0.75 * atr else ("向上" if p2 > p1 else "向下")


def neck_value(marks: dict, at: int) -> float | None:
    return line_value(marks, "neck", at)


def render(payload: dict, key: str) -> dict:
    """畫圖並回傳目前的標記（已檢查）。"""
    stamp = max(f.stat().st_mtime for f in (*HERE.glob("chart.*"), LIB))
    res = _component(stamp)(key=key, data=payload, on_marks_change=lambda: None)
    raw = getattr(res, "marks", None)
    if isinstance(raw, dict) and raw.get("version") != payload.get("version"):
        raw = None                    # 上一題留下來的標記
    return clean_marks(raw if raw is not None else payload.get("marks"), len(payload["o"]))
