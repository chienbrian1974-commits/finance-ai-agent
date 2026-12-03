"""投資學習中心：兩大類——課程、名詞解釋。"""
from __future__ import annotations

import streamlit as st

from academy_ui import render_academy
from chat_ui import render_chat
from design.components import card, disclaimer, error_state, page_header
from glossary_ui import render_glossary
from learn_ui import render_learn, render_quiz
from lessons import render_learning
from stock_context import choose, price_args
from trader_course import render_trader_course

CATS = ("課程", "名詞解釋")
VIEWS = ("操盤手訓練", "技術分析基礎", "技術分析學院", "個股學習（七步驟）", "測驗")
ABOUT = {"操盤手訓練": "像操盤手一樣思考：機率、風險、計畫、模擬、檢討。",
         "技術分析基礎": "看懂 K 線與 8 種常用指標；操盤手訓練的先修。",
         "技術分析學院": "在真實圖表上標結構、寫條件，規則評分（雙底雙頂、頭肩、三角形、楔形、旗形、矩形與假突破）。",
         "個股學習（七步驟）": "用一檔真實股票，從公司到籌碼走一遍研究流程。",
         "測驗": "檢查自己理解了多少。"}


def _course(periods: dict[str, str]) -> None:
    st.session_state.setdefault("learning_view", VIEWS[0])
    view = st.segmented_control("課程", VIEWS, key="learning_view", required=True, label_visibility="collapsed")
    st.caption(f"{ABOUT[view]}　建議順序：技術分析基礎 → 技術分析學院 → 操盤手訓練 → 個股學習 → 測驗。看不懂的詞到「名詞解釋」查。")
    if view == "操盤手訓練":
        render_trader_course()
        return
    if view == "技術分析學院":
        render_academy()
        return
    if view == "技術分析基礎":
        with card("ta-goal"):
            st.markdown("**學完會什麼**：看得懂一張股價圖，說得出趨勢、動能、波動、量能各代表什麼，也知道它們**不能**告訴你什麼。"
                        "這 8 課是工具；怎麼用這些工具做決定、控制風險，在「操盤手訓練」。")
        render_learning(periods)
        return
    inst = choose("learn_center")
    if inst is None:
        return
    if view == "個股學習（七步驟）":
        args = price_args(inst)
        if args is None:
            error_state("行情", "資料來源沒有回應")
            return
        render_learn(inst, args)
    else:
        render_quiz(inst)
    st.divider()
    render_chat(inst)


def render_learning_center(periods: dict[str, str]) -> None:
    page_header("投資學習中心")
    st.session_state.setdefault("learn_cat", CATS[0])
    cat = st.segmented_control("分類", CATS, key="learn_cat", required=True, label_visibility="collapsed")
    if cat == "名詞解釋":
        render_glossary()
    else:
        _course(periods)
    disclaimer()
