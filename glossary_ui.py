"""名詞解釋：查縮寫、英文全名、白話意思與常見誤會。"""
from __future__ import annotations

import random

import streamlit as st

from design.components import card, empty_state
from glossary_data import CATS, TERMS, Term, search


def _term(t: Term) -> None:
    with card(f"term-{TERMS.index(t)}"):
        st.markdown(f"**{t.zh}**" + (f"　:blue-badge[{t.abbr}]" if t.abbr else "") + f"　:gray[{t.cat}]")
        st.caption(f"英文全名：{t.en}")
        st.markdown(t.mean)
        st.markdown(f"**怎麼看**：{t.read}")
        if t.myth:
            st.markdown(f"**常見誤會**：{t.myth}")


def _flash() -> None:
    """小測驗：看意思猜名詞。"""
    seed = st.session_state.setdefault("gloss_seed", 1)
    r = random.Random(seed)
    t = r.choice(TERMS)
    opts = [t.title] + [x.title for x in r.sample([x for x in TERMS if x.cat == t.cat and x is not t] or [x for x in TERMS if x is not t], 2)]
    r.shuffle(opts)
    with card("gloss-flash"):
        st.markdown(f"**這是哪個名詞？**　{t.mean}")
        pick = st.radio("選一個", opts, index=None, key=f"gloss_{seed}", label_visibility="collapsed")
        if pick:
            (st.success if pick == t.title else st.warning)(("答對了。" if pick == t.title else f"答案是「{t.title}」。") + f"英文全名：{t.en}")
        st.button("換一題", key="gloss_next", on_click=lambda: st.session_state.update(gloss_seed=seed + 1))


def render_glossary() -> None:
    st.caption(f"收錄 {len(TERMS)} 個常用名詞：縮寫、英文全名、白話意思、怎麼看、常見誤會。")
    q = st.text_input("搜尋", key="gloss_q", placeholder="例如：RSI、本益比、外資、滑價")
    st.session_state.setdefault("gloss_cat", "全部")
    cat = st.pills("分類", ["全部", *CATS], key="gloss_cat", required=True)
    hits = search(q, None if cat == "全部" else cat)
    if not hits:
        empty_state(f"找不到「{q.strip()}」", "換個寫法，或清掉分類再試一次。")
        return
    if not q.strip() and cat == "全部":
        st.markdown("#### 隨手練一題")
        _flash()
        st.markdown("#### 全部名詞")
        for c in CATS:
            group = [t for t in hits if t.cat == c]
            with st.expander(f"{c}（{len(group)}）"):
                for t in group:
                    st.markdown(f"**{t.title}**　:gray[{t.en}]\n\n{t.mean}　**怎麼看**：{t.read}" + (f"　**誤會**：{t.myth}" if t.myth else ""))
        return
    st.caption(f"{len(hits)} 個")
    for t in hits:
        _term(t)
