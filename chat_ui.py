"""「問 AI 家教」：依目前研究的股票回答，需要密碼。對話只放在這次瀏覽，不會儲存。"""
from __future__ import annotations

import streamlit as st

from core import bundle
from core.ai.llm import get_backend
from core.ai.tutor import MAX_QUESTION, TutorAnswer, chat, is_advice_question
from core.instruments import Instrument
from core.net import log
from deep_ui import _md
from tutor_ui import ai_gate, facts_table

MAX_TURNS = 30
STARTERS = ("各面向的訊號有哪些互相矛盾？可能的原因是什麼？", "技術面和財報的訊號一致嗎？", "如果我是初學者，下一步該研究什麼？")


def _show(ans: TutorAnswer, facts, i: int, symbol: str) -> None:
    if ans.status == "fixed":
        st.markdown("**📐 固定回覆**（依規則整理，沒有使用 AI）")
        st.markdown(ans.explanation)
        return
    if ans.status == "unavailable":
        st.info(f"⛔ AI 家教目前無法使用：{ans.reason}")
        return
    if ans.status == "rejected":
        st.warning(f"⚠️ AI 的回答沒有通過資料查核（{ans.reason}），所以不顯示。可以換個方式再問一次。")
        return
    st.markdown("**🤖 AI 解讀**（依已驗證事實的說明，不是預測）")
    st.write(ans.explanation)
    for p in ans.possibilities:
        st.markdown(f"- **{p.get('scenario', '')}**：{p.get('what_to_watch', '')}")
    if ans.uncertain:
        st.markdown("**❓ 不確定／資料不足**")
        for u in ans.uncertain:
            st.markdown(f"- {u}")
    if ans.question:
        st.markdown(f"**💭 想一想：** {ans.question}")
    with st.expander(f"✅ AI 引用的已驗證事實（{len(ans.facts_used)}）"):
        st.dataframe(facts_table(facts, ans.facts_used), hide_index=True, width="stretch") if ans.facts_used else st.caption("沒有引用資料。")


def _balance(inst: Instrument) -> str:
    """買賣問題的固定回覆：不給答案，列出目前正反兩面的訊號，讓使用者自己判斷。"""
    o = bundle.load(inst).overview
    out = ["這個問題我不能直接回答：沒有人能確定股價會怎麼走，而且適不適合買賣要看你的財務狀況、能承受的損失和投資時間。"
           "下面是目前資料裡正反兩面的訊號："]
    for kind, name in (("plus", "支持的訊號"), ("minus", "要留意的訊號")):
        items = [f"{f.name}：{s.text}（{s.as_of}）" for f in o.facets for s in f.of(kind)]
        out.append(f"**{name}**\n\n" + ("\n".join(f"- {_md(x)}" for x in items) or "- 沒有"))
    miss = [f"{f.name}：{f.error}" for f in o.facets if f.error]
    if miss:
        out.append("**無法取得**\n\n" + "\n".join(f"- {_md(x)}" for x in miss))
    out.append("**可以先問自己**：我打算持有多久？如果下跌兩成我能接受嗎？發生什麼事我會改變想法？")
    return "\n\n".join(out)


def _ask(symbol: str, q: str) -> None:
    st.session_state[f"chat_pending_{symbol}"] = q


def render_chat(inst: Instrument) -> None:
    st.subheader("💬 問 AI 家教")
    if not ai_gate(f"chat_{inst.symbol}"):
        return
    backend = get_backend()
    st.caption(f"AI：{backend.name} {getattr(backend, 'model', '')}。只會依這檔股票的已驗證事實回答，數字和日期都會被查核，但文字敘述無法逐句查核，重要的事請自己對照事實；不提供買賣建議。"
               "問題會送到 AI 服務處理，**請不要輸入個人資料**。")
    log_key = f"chat_{inst.symbol}"
    turns: list[tuple[str, TutorAnswer]] = st.session_state.setdefault(log_key, [])
    facts = None
    if turns or st.session_state.get(f"chat_pending_{inst.symbol}"):
        with st.spinner("準備資料中…"):
            facts = bundle.load(inst).facts()
    for i, (q, a) in enumerate(turns):
        with st.chat_message("user"):
            st.text(q)
        with st.chat_message("assistant"):
            _show(a, facts, i, inst.symbol)
    if len(turns) >= MAX_TURNS:
        st.info(f"這次瀏覽已經問了 {MAX_TURNS} 題，請清除對話再繼續。")
    else:
        pending = st.session_state.pop(f"chat_pending_{inst.symbol}", None)
        if pending:
            history = [(q, a.explanation) for q, a in turns if a.status == "ok"]
            with st.spinner("AI 家教思考中…"):
                ans = TutorAnswer("fixed", _balance(inst)) if is_advice_question(pending) else chat(pending, facts, history)
            log.info("AI 問答 %s：%s", inst.symbol, ans.status)      # 不記錄問題內容
            turns.append((pending[:MAX_QUESTION], ans))
            st.rerun()
        last = turns[-1][1] if turns else None
        sugg = last.follow_ups if last and last.follow_ups else STARTERS
        for n, s in enumerate(sugg[:3]):
            st.button(f"➡️ {s}", key=f"chat_s_{inst.symbol}_{len(turns)}_{n}", on_click=_ask, args=(inst.symbol, s))
        with st.form(f"chat_form_{inst.symbol}", clear_on_submit=True):
            q = st.text_input("你的問題", max_chars=MAX_QUESTION, placeholder="例如：為什麼 RSI 是中性，但均線是空頭排列？")
            if st.form_submit_button("送出") and q.strip():
                _ask(inst.symbol, q)
                st.rerun()
    if turns and st.button("清除對話", key=f"chat_clear_{inst.symbol}"):
        st.session_state[log_key] = []
        st.rerun()
