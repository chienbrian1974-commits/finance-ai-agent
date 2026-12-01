"""可重複使用的畫面元件。"""
from __future__ import annotations

import html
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


# ---- 以 HTML 呈現的小元件（所有文字都先跳脫，外部文字不會被當成 HTML）------------------
def _esc(s) -> str:
    return html.escape(str(s))


def pill(text: str, tone: str = "neutral") -> str:
    return f'<span class="tp-pill tp-{tone}">{_esc(text)}</span>'


def quote_hero(*, code: str, name: str, meta: str, price: str, currency: str, change_text: str, color: str, pills: list[tuple[str, str]],
               footer: str) -> None:
    """股價摘要：代號、名稱、價格、漲跌、狀態、更新時間。"""
    tags = "".join(pill(t, tone) for t, tone in pills)
    st.html(f"""<div class="tp-hero"><div class="tp-hero-top"><div><div class="tp-code">{_esc(code)}</div><div class="tp-name">{_esc(name)}</div>
<div class="tp-muted">{_esc(meta)}</div></div><div class="tp-hero-price"><div><span class="tp-price">{_esc(price)}</span>
<span class="tp-cur">{_esc(currency)}</span></div><div class="tp-change" style="color:{color}">{_esc(change_text)}</div></div></div>
<div class="tp-pills">{tags}</div><div class="tp-muted tp-foot">{_esc(footer)}</div></div>""")


def stat_grid(items: list[tuple[str, str, str]]) -> None:
    """一排自動換行的小數字卡：(名稱, 數值, 說明)。手機兩欄。"""
    cells = "".join(f'<div class="tp-stat"><div class="tp-stat-l">{_esc(a)}</div><div class="tp-stat-v">{_esc(b)}</div>'
                    f'<div class="tp-stat-n">{_esc(c)}</div></div>' for a, b, c in items)
    st.html(f'<div class="tp-stats">{cells}</div>')


def quote_grid(items: list[dict]) -> None:
    """指數或股票的小報價卡：name、value、change、color、note；取不到時給 error。手機兩欄。"""
    cells = []
    for i in items:
        if i.get("error"):
            body = f'<div class="tp-stat-n">無法取得：{_esc(i["error"])}</div>'
        else:
            body = (f'<div class="tp-stat-v">{_esc(i["value"])}</div><div class="tp-delta" style="color:{i["color"]}">{_esc(i["change"])}</div>'
                    f'<div class="tp-stat-n">{_esc(i["note"])}</div>')
        cells.append(f'<div class="tp-stat"><div class="tp-stat-l">{_esc(i["name"])}</div>{body}</div>')
    st.html(f'<div class="tp-stats">{"".join(cells)}</div>')
