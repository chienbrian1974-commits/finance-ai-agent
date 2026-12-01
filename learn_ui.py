"""個股研究頁的學習模式（七個步驟）、測驗模式與綜合報告。"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from core import bundle, cases, quiz, report
from core.ai.tutor import explain
from core.instruments import Instrument
from core.net import ProviderError
from deep_ui import _md, render_fundamental, render_news, render_ownership
from indicator_charts import indicator_chart
from overview_ui import render_overview_card
from supply_ui import render_supply_facet
from tutor_ui import ai_gate, facts_table, render_section, render_technical_tutor

TAIPEI = ZoneInfo("Asia/Taipei")
GOALS = ("先知道你買的是什麼：公司在哪個產業、規模多大、和誰做生意。", "看懂一根 K 棒與成交量，知道價格是怎麼來的。",
         "學會八種常用技術指標，知道它們能說什麼、不能說什麼。", "看公司賺不賺錢、錢有沒有真的進來、現在的價格反映多少期待。",
         "看誰在買賣、誰持有，並了解每種資料的更新頻率與限制。", "學會查證新聞來源，分清楚事實、影響與推測。", "把六個步驟放在一起，寫下自己的看法。")
FACET_OF = {3: "技術面", 4: "財報與評價", 5: "法人與持股", 6: "新聞", 2: "大盤環境"}


# ---- 進度與測驗紀錄（只在這次瀏覽）-------------------------------------------------
def _done(symbol: str) -> set[int]:
    return st.session_state.setdefault("learn_progress", {}).setdefault(symbol, set())


def _log() -> list[dict]:
    return st.session_state.setdefault("quiz_log", [])


def _record(inst: Instrument, it: quiz.Item, choice: str, where: str) -> None:
    """同一題只記第一次作答，避免看到答案後改答。"""
    seen = st.session_state.setdefault("quiz_seen", set())
    key = (where, inst.symbol, it.id)
    if key not in seen:
        seen.add(key)
        _log().append({"時間": datetime.now(TAIPEI).strftime("%m-%d %H:%M"), "股票": f"{inst.code} {inst.company_name}", "步驟": quiz.STEPS[it.step - 1],
                       "題目": it.question, "你的答案": choice, "結果": "✅" if choice == it.answer else "❌"})


def _question(inst: Instrument, it: quiz.Item, n: int, where: str) -> bool | None:
    tag = f"資料題・{it.as_of}" if it.is_data else "觀念題"
    st.markdown(f"**第 {n} 題　{it.question}**　:gray[{tag}]")
    choice = st.radio(it.question, it.options, index=None, horizontal=True, label_visibility="collapsed", key=f"q_{where}_{inst.symbol}_{it.id}")
    if choice is None:
        return None
    _record(inst, it, choice, where)
    ok = choice == it.answer
    (st.success if ok else st.warning)(("✅ 答對了！" if ok else f"❌ 答案是「{it.answer}」。") + it.why)
    return ok


# ---- 學習模式 ------------------------------------------------------------------
def _goto(symbol: str, step: int) -> None:
    st.session_state[f"learn_step_{symbol}"] = step


def _finish(symbol: str, step: int) -> None:
    _done(symbol).add(step)
    if step < len(quiz.STEPS):
        _goto(symbol, step + 1)


def _case(text: str | None) -> None:
    st.markdown("#### 📌 案例（這檔股票的真實資料）")
    st.markdown(_md(text)) if text else st.caption("這檔股票沒有足夠的資料可以做案例。")


def _takeaway(b: bundle.Bundle, step: int) -> None:
    st.markdown("#### 📝 重點整理")
    name = FACET_OF.get(step)
    f = next((x for x in b.overview.facets if x.name == name), None)
    if step == 1:
        for line in (b.sections("company")[0].reading if b.company else ["公司資料目前無法取得。"])[:4]:
            st.markdown(f"- {line}")
    elif step == 7:
        for line in b.overview.story:
            st.markdown(f"- {line}")
    elif f is not None and f.error:
        st.markdown(f"- {name}：{f.error}")
    elif f is not None:
        for s in f.signals[:5]:
            st.markdown(f"- {_md(s.text)}　:gray[{s.as_of}]")
    st.markdown({1: "- 買股票是買公司的一部分，先懂公司再看股價。", 2: "- 價格要和成交量、大盤一起看，單日漲跌的意義有限。",
                 3: "- 指標是過去價格算出來的，互相矛盾很常見，重點是知道原因。", 4: "- 好公司不等於好價格，財報要和預期、同業一起看。",
                 5: "- 先確認資料是流量還是存量、多久更新一次，再下判斷。", 6: "- 先看原文與來源，再想影響是短期還是長期。",
                 7: "- 寫下你的理由與「什麼情況會改變想法」，比猜漲跌更重要。"}[step])


def _content(inst: Instrument, b: bundle.Bundle, step: int, overview_args: tuple) -> None:
    tw = inst.market == "TW"
    if step == 1:
        if b.company:
            render_section(b.company, b.company.sections[0])
            for u in b.company.unavailable:
                st.info(f"⛔ {u}")
        render_supply_facet(inst)
    elif step == 2:
        if b.tech is None:
            st.info(f"⛔ 行情無法取得：{b.errors.get('tech', '')}")
            return
        for key in ("candle", "volume"):
            s = next(s for s in b.tech.sections if s.key == key)
            st.plotly_chart(indicator_chart(b.tech.daily, key, b.tech.facts, inst.market), width="stretch", theme="streamlit", key=f"learn_{key}_{inst.symbol}")
            render_section(b.tech, s)
        _case(cases.volume_case(b.tech.daily))
    elif step == 3:
        render_technical_tutor(inst)          # 內含指標圖、多週期比較與歷史案例
    elif step == 4:
        render_fundamental(inst)
        if b.fund is not None:
            _case(cases.margin_case(b.fund.tables["quarters"], tw))
    elif step == 5:
        render_ownership(inst)
        _case(cases.flow_case(b.own.tables["net"], b.tech.daily) if b.own is not None and "net" in b.own.tables and b.tech is not None else None)
    elif step == 6:
        render_news(inst)
        _case(cases.news_case(b.tech.daily, b.news, inst.timezone) if b.tech is not None else None)
    else:
        render_overview_card(inst, *overview_args)
        st.divider()
        render_report(inst)


def render_learn(inst: Instrument, overview_args: tuple) -> None:
    key = f"learn_step_{inst.symbol}"
    step = st.session_state.setdefault(key, 1)
    done = _done(inst.symbol)
    st.progress(len(done) / len(quiz.STEPS), f"學習進度：完成 {len(done)}／{len(quiz.STEPS)} 步（只保留在這次瀏覽）")
    nav = f"learn_nav_{inst.symbol}"
    st.session_state[nav] = step            # 步驟存在自己的狀態，切換分頁後元件被清掉也不會跑回第一步
    st.radio("步驟", range(1, len(quiz.STEPS) + 1), horizontal=True, key=nav, label_visibility="collapsed",
             format_func=lambda n: f"{'✅' if n in done else n} {quiz.STEPS[n - 1]}", on_change=lambda: _goto(inst.symbol, st.session_state[nav]))
    st.header(f"步驟 {step}：{quiz.STEPS[step - 1]}")
    st.info(f"🎯 這一步的目標：{GOALS[step - 1]}")
    with st.spinner("準備這檔股票的真實資料…（第一次約需 10～30 秒）"):
        b = bundle.load(inst)
    _content(inst, b, step, overview_args)
    _takeaway(b, step)
    st.markdown("#### 🧠 小測驗")
    for n, it in enumerate(quiz.pick(quiz.build(b), step, 3, seed=step), 1):
        _question(inst, it, n, "learn")
    a, c = st.columns(2)
    if step > 1:
        a.button("← 上一步", key=f"learn_prev_{inst.symbol}", on_click=_goto, args=(inst.symbol, step - 1), width="stretch")
    c.button("完成這一步" + (" →" if step < len(quiz.STEPS) else ""), key=f"learn_next_{inst.symbol}", type="primary", on_click=_finish,
             args=(inst.symbol, step), width="stretch")
    if len(done) == len(quiz.STEPS):
        st.success("🎉 七個步驟都完成了！可以切到「測驗」模式看看理解了多少。")


# ---- 測驗模式 ------------------------------------------------------------------
def _new_round(symbol: str) -> None:
    n = st.session_state.get(f"quiz_round_{symbol}", 0) + 1
    st.session_state[f"quiz_round_{symbol}"] = n


def render_quiz(inst: Instrument) -> None:
    st.subheader("測驗")
    st.caption("資料題的答案由這檔股票的已驗證資料決定，觀念題測理解。每題只記第一次作答。")
    with st.spinner("準備題目中…（第一次約需 10～30 秒）"):
        items = quiz.build(bundle.load(inst))
    c1, c2 = st.columns([3, 1])
    names = ["全部", *quiz.STEPS]
    scope = c1.selectbox("範圍", names, key=f"quiz_scope_{inst.symbol}")
    n = c2.selectbox("題數", (5, 10, 15), key=f"quiz_n_{inst.symbol}")
    rnd = st.session_state.setdefault(f"quiz_round_{inst.symbol}", 1)
    step = names.index(scope) or None
    qs = quiz.pick(items, step, n, seed=rnd)
    if not qs:
        st.info("這個範圍目前沒有題目（資料無法取得）。")
        return
    if len(qs) < n:
        st.caption(f"這個範圍只有 {len(qs)} 題。")
    results = [_question(inst, it, i, f"quiz{rnd}") for i, it in enumerate(qs, 1)]
    answered = [r for r in results if r is not None]
    if answered:
        st.metric("這一回合", f"{sum(answered)}／{len(answered)} 題答對", f"還有 {len(qs) - len(answered)} 題" if len(answered) < len(qs) else None, delta_color="off")
    st.button("換一組題目", key=f"quiz_new_{inst.symbol}", on_click=_new_round, args=(inst.symbol,))
    if _log():
        with st.expander(f"測驗紀錄（{len(_log())} 題，只保留在這次瀏覽）"):
            df = pd.DataFrame(_log())
            wrong = Counter(df.loc[df["結果"] == "❌", "步驟"])
            st.markdown(f"答對率 **{(df['結果'] == '✅').mean() * 100:.0f}%**" + (f"，最常答錯：{wrong.most_common(1)[0][0]}" if wrong else ""))
            st.dataframe(df.iloc[::-1], hide_index=True, width="stretch")


# ---- 綜合報告 ------------------------------------------------------------------
def render_report(inst: Instrument) -> None:
    st.subheader("綜合研究報告")
    try:
        with st.spinner("整理報告中…"):
            b = bundle.load(inst)
            parts = report.build(b)
    except ProviderError as e:
        st.info(f"⛔ 無法產生報告：{e.reason}")
        return
    st.caption(report.DISCLAIMER + "　✅ 已驗證事實　📐 規則解讀　❓ 不確定")
    for p in parts:
        with st.expander(f"{p.title}　（✅ {len(p.facts) + len(p.links)}　📐 {len(p.readings)}　❓ {len(p.uncertain)}）"):
            if p.facts:
                st.markdown("**✅ 已驗證事實**")
                st.dataframe(pd.DataFrame([{"項目": f.label, "數值": f.display(), "資料日期": f.as_of, "來源": f.source} for f in p.facts]),
                             hide_index=True, width="stretch")
            for title, url, d in p.links:
                st.link_button(_md(title), url)
                st.caption(_md(d))
            if p.readings:
                st.markdown("**📐 規則解讀**（依固定規則，不是預測）")
                for t, src in p.readings:
                    st.markdown(f"- {_md(t)}　:gray[依據：{_md(src)}]")
            if p.uncertain:
                st.markdown("**❓ 不確定／需要自己判斷**")
                for u in p.uncertain:
                    st.markdown(f"- {_md(u)}")
    key = f"report_ai_{inst.symbol}_{b.overview.made_at:%Y%m%d%H%M}"
    if ai_gate(f"report_{inst.symbol}"):
        if st.button("🤖 請 AI 綜合解讀這份報告", key=f"btn_{key}"):
            with st.spinner("AI 整理中…（只會使用已驗證事實）"):
                st.session_state[key] = explain("綜合所有面向", b.facts(), "\n".join(t for p in parts for t, _ in p.readings)[:4000])
        ans = st.session_state.get(key)
        if ans is not None and ans.status == "ok":
            st.markdown("**🤖 AI 解讀**（依已驗證事實，不是預測）")
            st.write(ans.explanation)
            for p in ans.possibilities:
                st.markdown(f"- **{p.get('scenario', '')}**：{p.get('what_to_watch', '')}")
            for u in ans.uncertain:
                st.markdown(f"- ❓ {u}")
            with st.expander("AI 引用的已驗證事實"):
                st.dataframe(facts_table(b.facts(), ans.facts_used), hide_index=True, width="stretch")
        elif ans is not None:
            st.warning(f"⚠️ AI 解讀無法顯示：{ans.reason}")
    note = st.session_state.get(f"ov_note_{inst.symbol}", "")
    st.download_button("⬇️ 下載完整報告（Markdown）", report.to_markdown(b, parts, st.session_state.get(key), note), f"{inst.code}_研究報告_{b.overview.made_at:%Y%m%d}.md",
                       "text/markdown", key=f"report_dl_{inst.symbol}")
