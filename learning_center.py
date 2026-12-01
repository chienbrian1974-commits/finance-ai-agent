"""投資學習中心：技術分析課程、個股學習（七步驟）、測驗（沿用原有功能）。"""
from __future__ import annotations

import streamlit as st

from chat_ui import render_chat
from design.components import disclaimer, error_state, page_header
from learn_ui import render_learn, render_quiz
from lessons import render_learning
from stock_context import choose, price_args

VIEWS = ("技術分析課程", "個股學習（七步驟）", "測驗")


def render_learning_center(periods: dict[str, str]) -> None:
    page_header("投資學習中心", "從課程開始，或直接用一檔真實的股票學習與測驗。")
    st.session_state.setdefault("learning_view", VIEWS[0])
    view = st.segmented_control("內容", VIEWS, key="learning_view", required=True, label_visibility="collapsed")
    if view == VIEWS[0]:
        render_learning(periods)
        return
    inst = choose("learn_center")
    if inst is None:
        return
    if view == VIEWS[1]:
        args = price_args(inst)
        if args is None:
            error_state("行情", "資料來源沒有回應")
            return
        render_learn(inst, args)
    else:
        render_quiz(inst)
    st.divider()
    render_chat(inst)
    disclaimer()
