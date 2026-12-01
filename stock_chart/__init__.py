"""互動股價圖（TradingView Lightweight Charts）。畫面操作都在瀏覽器完成；載入失敗時由 price_chart 的 Plotly 圖備援。"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
LIB = HERE / "vendor" / "lightweight-charts.standalone.production.js"
PREFS, FAILED = "chart_prefs", "chart_failed"
_VALID_IND = {"volume", "sma20", "sma50", "sma60", "bb", "rsi", "macd"}
_VALID_RANGE = {"", "1M", "3M", "6M", "1Y", "2Y", "5Y", "ALL"}


def _js() -> str:
    # 函式庫只載入一次；已經有同版時略過
    return f"if(!window.LightweightCharts){{{LIB.read_text(encoding='utf-8')}}}\n" + (HERE / "chart.js").read_text(encoding="utf-8")


@st.cache_resource(show_spinner=False)
def _component(stamp: float):
    return st.components.v2.component("tradepilot_stock_chart", html=(HERE / "chart.html").read_text(encoding="utf-8"),
                                      css=(HERE / "chart.css").read_text(encoding="utf-8"), js=_js())


def clean_prefs(p) -> dict:
    """瀏覽器送回來的設定要先檢查，不合格的部分捨棄。"""
    if not isinstance(p, dict):
        return {}
    out: dict = {}
    if p.get("mode") in ("simple", "advanced"):
        out["mode"] = p["mode"]
    if p.get("range") in _VALID_RANGE:
        out["range"] = p["range"]
    if isinstance(p.get("ind"), list):
        out["ind"] = [x for x in p["ind"] if x in _VALID_IND]
    d = p.get("dates")
    if isinstance(d, list) and len(d) == 2 and all(isinstance(x, str) and len(x) == 10 for x in d):
        out["dates"] = d
    if out.get("range") == "" and "dates" not in out:
        out.pop("range")
    return out


def render(payload: dict, key: str, on_need_all) -> None:
    """畫圖。使用者按 ALL 而且還沒有完整歷史時呼叫 on_need_all（在下一輪執行前）。"""
    stamp = max(f.stat().st_mtime for f in (*HERE.glob("chart.*"), LIB))
    def save_prefs() -> None:      # 回呼在下一輪之前執行，設定不會慢一拍
        state = st.session_state.get(key)
        prefs = clean_prefs(getattr(state, "prefs", None) or (state or {}).get("prefs"))
        if prefs:
            st.session_state[PREFS] = prefs

    result = _component(stamp)(key=key, data=payload, on_need_change=on_need_all, on_prefs_change=save_prefs, on_failed_change=lambda: None)
    if getattr(result, "failed", None):
        st.session_state[FAILED] = True
        st.rerun()


def available() -> bool:
    return LIB.exists() and not st.session_state.get(FAILED)
