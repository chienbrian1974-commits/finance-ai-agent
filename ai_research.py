"""AI 研究中心：把同一檔股票的體檢圖、財報圖卡、綜合報告、AI 問答集中在一頁（沿用原有功能）。"""
from __future__ import annotations

import streamlit as st

from chat_ui import render_chat
from design.components import disclaimer, error_state, page_header
from infographic_ui import render_infographic
from learn_ui import render_report
from overview_ui import render_overview_card
from stock_context import choose, price_args

VIEWS = ("總覽與體檢圖", "財報圖卡", "綜合研究報告", "問 AI 家教")


def render_ai_research() -> None:
    page_header("AI 研究中心", "用同一檔股票的已驗證資料，產生總覽、圖卡、報告，並向 AI 家教提問。")
    inst = choose("ai")
    if inst is None:
        return
    st.session_state.setdefault("ai_view", VIEWS[0])
    view = st.segmented_control("內容", VIEWS, key="ai_view", required=True, label_visibility="collapsed")
    if view == VIEWS[0]:
        args = price_args(inst)
        if args is None:
            error_state("行情", "資料來源沒有回應")
        else:
            render_overview_card(inst, *args)
    elif view == VIEWS[1]:
        render_infographic(inst)
    elif view == VIEWS[2]:
        render_report(inst)
    else:
        render_chat(inst)
    disclaimer()
