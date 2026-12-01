"""價格圖區塊：互動圖（簡易／進階）＋備援圖。放在 fragment 裡，改設定只重跑這一塊，不重跑整頁。"""
from __future__ import annotations

from typing import Callable

import pandas as pd
import streamlit as st

import stock_chart
from chart_data import payload
from core.instruments import Instrument
from core.net import ProviderError, log
from design.components import card
from design.tokens import legend
from price_chart import OVERLAYS, PANELS, RANGES, window
from price_chart import build as build_plotly


def _fallback(inst: Instrument, data: pd.DataFrame) -> None:
    a, b = st.columns([3, 1], vertical_alignment="center")
    st.session_state.setdefault("research_span", "6M")
    span = a.segmented_control("期間", list(RANGES), key="research_span", required=True, label_visibility="collapsed")
    with b.popover("圖表設定", icon=":material/tune:", width="stretch"):
        kind = st.segmented_control("圖形", ["K 線", "走勢線"], default="K 線", key="research_kind", required=True)
        overlays = st.pills("疊加", OVERLAYS, default=["SMA20", "SMA60"], selection_mode="multi", key="research_overlays")
        panels = st.pills("下方指標", PANELS, default=["成交量"], selection_mode="multi", key="research_panels")
    st.plotly_chart(build_plotly(window(data, span), inst.market, kind, list(overlays), list(panels)), width="stretch", theme="streamlit",
                    key=f"price_{inst.symbol}", config={"scrollZoom": True, "displaylogo": False})


def _set(key: str, value) -> None:
    st.session_state[key] = value


@st.fragment
def render(inst: Instrument, load: Callable[[bool], tuple[pd.DataFrame, bool]], basis: str, key: str) -> None:
    """load(full) 回傳（含指標的資料, 最後一根是否盤中）。full=True 時要給完整歷史。"""
    flag = f"chart_full_{key}_{inst.symbol}"
    full = bool(st.session_state.get(flag))
    try:
        data, partial = load(full)
    except ProviderError as e:
        if not full:
            raise
        log.warning("完整歷史取得失敗 %s：%s", inst.symbol, e)
        st.session_state[flag] = full = False
        data, partial = load(False)
        st.warning(f"完整歷史目前無法取得：{e.reason}。顯示近 5 年的資料。")
    with card(f"chart-{key}"):
        if not stock_chart.available():
            st.caption("目前使用備援圖表。")
            _fallback(inst, data)
            st.button("改回互動圖表", key=f"chart_retry_{key}", on_click=_set, args=(stock_chart.FAILED, False))
        else:
            stock_chart.render(payload(data, inst, full=full, partial=partial, basis=basis, prefs=st.session_state.get(stock_chart.PREFS)),
                               key=f"live_{key}", on_need_all=lambda: _set(flag, True))
            st.button("圖表沒有出現？改用備援圖表", key=f"chart_fb_{key}", type="tertiary", on_click=_set, args=(stock_chart.FAILED, True))
        st.caption(f"日線・{basis}・{legend(inst.market)}。資料 {data.index[0]:%Y-%m-%d} 到 {data.index[-1]:%Y-%m-%d}。目前只有日線資料，沒有分時圖。")
