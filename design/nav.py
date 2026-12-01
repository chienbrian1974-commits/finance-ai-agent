"""跳到其他頁面。按鈕的回呼裡不能直接切換頁面，所以先記下目的地，下一輪執行時由 app.py 切換。"""
from __future__ import annotations

import streamlit as st

PENDING = "nav_to"


def go(page: str, **query: str) -> None:
    st.session_state[PENDING] = (page, query)


def open_stock(symbol: str) -> None:
    """到個股研究頁看某一檔。"""
    st.session_state["research_symbol"] = symbol
    go("research", symbol=symbol)


def open_chain(key: str) -> None:
    st.session_state["sc_company"] = key
    st.session_state["sc_last"] = key
    go("supply")
