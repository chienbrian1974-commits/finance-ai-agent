"""可重複使用的畫面元件。"""
from __future__ import annotations

from contextlib import contextmanager

import streamlit as st


def page_header(title: str, subtitle: str = "") -> None:
    st.title(title, anchor=False)
    if subtitle:
        st.caption(subtitle)


@contextmanager
def card(key: str):
    """白色圓角卡片；key 要全頁唯一。"""
    with st.container(key=f"tp-card-{key}"):
        yield


def empty_state(text: str, hint: str = "") -> None:
    with st.container(key=f"tp-card-empty-{abs(hash(text)) % 10**8}"):
        st.markdown(f":material/inbox: **{text}**")
        if hint:
            st.caption(hint)


def error_state(what: str, reason: str) -> None:
    st.error(f"{what}目前無法取得：{reason}。不會用其他數字代替，請稍後再試。", icon=":material/error:")


def disclaimer() -> None:
    st.caption("資料僅供學習與研究，不構成投資建議。")
