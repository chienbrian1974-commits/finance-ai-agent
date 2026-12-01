"""操盤手訓練：九關，每關有目標、內容、互動練習與過關測驗。進度只保留在這次瀏覽。"""
from __future__ import annotations

import random
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import training as tr
from core.instruments import load_master
from core.net import log
from core.validation import fmt_display_time
from design.components import card, empty_state, stat_grid
from design.tokens import BLUE, NEUTRAL, ORANGE, up_down
from training_content import MODULES, ROADMAP, Module
from ui import load_prices, pick_instrument

POOL = ("TW:2330", "TW:2317", "TW:2454", "TW:2881", "TW:1301", "US:AAPL", "US:MSFT", "US:JPM", "US:KO", "US:XOM", "US:TSLA")
NEED_REPLAYS = 10


def _passed() -> set[str]:
    return st.session_state.setdefault("trader_passed", set())


def _replays() -> list[dict]:
    return st.session_state.setdefault("trader_replays", [])


# ---- 互動工具 -------------------------------------------------------------------
def _tool_ev() -> None:
    a, b, c = st.columns(3)
    win = a.slider("勝率（%）", 10, 90, 40, 5, key="ev_win") / 100
    pay = b.slider("賺的時候賺幾 R", 0.2, 5.0, 2.0, 0.1, key="ev_pay")
    risk = c.slider("每筆風險（% 資金）", 0.5, 15.0, 1.0, 0.5, key="ev_risk") / 100
    ev, eq = tr.expectancy(win, pay), tr.simulate(win, pay, risk)
    dd = tr.max_drawdown(eq)
    stat_grid([("每筆期望值", f"{ev:+.2f} R", "大於 0 才值得重複"), ("打平需要的勝率", f"{tr.breakeven_win_rate(pay) * 100:.0f}%", f"賺賠比 {pay:.1f}"),
               ("100 筆後的中位數", f"{np.median(eq[:, -1]):.0f}", "起點 100"), ("最大回落（中位數）", f"{np.median(dd):.0f}%", "一半的人會遇到更深的")])
    fig = go.Figure()
    for row in eq[:30]:
        fig.add_trace(go.Scatter(y=row, mode="lines", line=dict(color=NEUTRAL, width=1), opacity=0.35, showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(y=np.median(eq, axis=0), name="中位數", line=dict(color=BLUE, width=3)))
    fig.add_trace(go.Scatter(y=np.percentile(eq, 10, axis=0), name="較差的 10%", line=dict(color=ORANGE, width=2, dash="dash")))
    fig.update_layout(height=320, margin=dict(l=4, r=4, t=30, b=4), xaxis_title="第幾筆", yaxis_title="資金", legend=dict(orientation="h", y=1.1, x=0))
    st.plotly_chart(fig, width="stretch", theme="streamlit", key="ev_chart", config={"displayModeBar": False})
    st.caption("數學模擬（300 條路徑、固定亂數），不是市場資料，也不是任何方法的績效。")


def _tool_size() -> None:
    a, b, c = st.columns(3)
    raw = a.text_input("股票（真實波動）", value="2330", key="size_sym")
    capital = b.number_input("練習用資金", 10_000, 100_000_000, 1_000_000, 10_000, key="size_cap")
    risk = c.slider("每筆風險（%）", 0.25, 5.0, 1.0, 0.25, key="size_risk")
    stop_n = st.slider("停損距離（幾個 N）", 0.5, 4.0, 2.0, 0.5, key="size_n")
    inst = pick_instrument(raw, "size")
    if inst is None:
        return
    data = load_prices(inst, "1y")
    if data.empty or len(data.adjusted) < 30:
        empty_state("這檔股票的資料不足", "換一檔再試。")
        return
    n, px = float(tr.atr(data.adjusted).iloc[-1]), float(data.adjusted["Close"].iloc[-1])
    shares = tr.position_size(capital, risk, stop_n * n)
    lots = f"{shares / 1000:,.2f} 張" if inst.market == "TW" else f"{shares:,.0f} 股"
    stat_grid([("N（20 日 ATR）", f"{n:,.2f}", f"約為股價的 {n / px * 100:.1f}%"), ("最多賠", f"{capital * risk / 100:,.0f}", f"資金的 {risk:g}%"),
               ("每股停損距離", f"{stop_n * n:,.2f}", f"{stop_n:g} N"), ("公式算出的數量", lots, f"約 {shares * px:,.0f} {inst.currency}")])
    st.caption(f"{inst.label}，資料到 {data.adjusted.index[-1]:%Y-%m-%d}，抓取於 {fmt_display_time(data.fetched_at)}。資金與股價視為同一幣別。"
               "這是公式練習，不是建議你買這檔或買這麼多；金額超過資金代表這個設定需要槓桿。")


def _tool_plan() -> None:
    with st.form("plan_form"):
        a = st.text_area("大環境（大盤位置、今天的事件）", key="plan_a", max_chars=300)
        b = st.text_area("觀察名單與理由（3～5 檔）", key="plan_b", max_chars=500)
        c = st.text_area("如果…就…", key="plan_c", max_chars=500)
        d = st.text_input("今天的上限（最多虧多少、最多做幾次）", key="plan_d", max_chars=100)
        ok = st.form_submit_button("完成")
    if ok and all(x.strip() for x in (a, b, c, d)):
        st.session_state["trader_plan_done"] = True
    if ok and not st.session_state.get("trader_plan_done"):
        st.warning("四格都要填，空白代表還沒想清楚。")
    if st.session_state.get("trader_plan_done"):
        text = f"# 盤前筆記 {datetime.now(ZoneInfo('Asia/Taipei')):%Y-%m-%d}\n\n## 大環境\n{a}\n\n## 觀察名單\n{b}\n\n## 如果…就…\n{c}\n\n## 今天的上限\n{d}\n"
        st.download_button("下載盤前筆記", text, "盤前筆記.md", "text/markdown", key="plan_dl")


def _tool_playbook() -> None:
    qs = ("為什麼（寫事實）", "什麼條件才做", "什麼情況代表我錯了", "做多大（依公式）", "怎麼出場", "反方最好的理由")
    vals = [st.text_area(q, key=f"pb_{n}", max_chars=300, height=80) for n, q in enumerate(qs)]
    done = sum(bool(v.strip()) for v in vals)
    st.progress(done / len(qs), f"完成 {done}／{len(qs)} 題")
    if vals[0].strip() and not vals[2].strip():
        st.warning("還沒寫「什麼情況代表我錯了」，先不要做。")
    if done == len(qs):
        st.download_button("下載這份計畫", "\n\n".join(f"## {q}\n{v}" for q, v in zip(qs, vals)), "交易計畫.md", "text/markdown", key="pb_dl")


def _scene(seed: int):
    r = random.Random(seed)
    master = load_master()
    for sym in r.sample(POOL, len(POOL)):
        m, code = sym.split(":")
        inst = master[m].get(code)
        if inst is None:
            continue
        try:
            d = load_prices(inst, "5y")
        except Exception as e:  # noqa: BLE001 - 換下一檔
            log.warning("重播資料 %s 失敗：%s", sym, type(e).__name__)
            continue
        s = None if d.empty else tr.scene(d.adjusted, seed)
        if s is not None:
            return inst, s
    return None, None


def _replay_chart(s: tr.Scene, market: str, future: bool, stop: float | None = None, entry: float | None = None) -> go.Figure:
    up, down = up_down(market)
    d = pd.concat([s.visible, s.future]) if future else s.visible
    x = list(range(-len(s.visible) + 1, len(d) - len(s.visible) + 1))
    fig = go.Figure(go.Candlestick(x=x, open=d["Open"], high=d["High"], low=d["Low"], close=d["Close"], showlegend=False,
                                   increasing=dict(line=dict(color=up, width=1), fillcolor=up), decreasing=dict(line=dict(color=down, width=1), fillcolor=down)))
    ma = d["Close"].rolling(20).mean()
    fig.add_trace(go.Scatter(x=x, y=ma, name="20 日均線", line=dict(color=BLUE, width=2)))
    if future:
        fig.add_vline(x=0.5, line=dict(color=NEUTRAL, dash="dash"))
        for y, t in ((entry, "進場"), (stop, "停損")):
            if y is not None:
                fig.add_hline(y=y, line=dict(color=ORANGE if t == "停損" else NEUTRAL, dash="dot"), annotation_text=t)
    fig.update_layout(height=380, margin=dict(l=4, r=4, t=20, b=4), xaxis_rangeslider_visible=False, xaxis_title="第幾個交易日（0＝決定當天）",
                      legend=dict(orientation="h", y=1.08, x=0))
    return fig


def _tool_replay() -> None:
    seed = st.session_state.setdefault("replay_seed", random.randint(1, 10**6))
    with st.spinner("準備歷史盤勢…"):
        inst, s = _scene(seed)
    if s is None:
        empty_state("歷史資料目前無法取得", "請稍後再試。")
        return
    rec = next((r for r in _replays() if r["seed"] == seed), None)
    st.caption(f"第 {len(_replays()) + (0 if rec else 1)} 題　已完成 {len(_replays())}／{NEED_REPLAYS}　股票與日期先隱藏，價格以決定當天＝100，N＝{s.n:.2f}")
    if rec is None:
        st.plotly_chart(_replay_chart(s, inst.market, False), width="stretch", theme="streamlit", key=f"rp_{seed}", config={"displayModeBar": False})
        with st.form(f"replay_{seed}"):
            side = st.radio("你的決定", ("做多", "做空", "不做"), index=None, horizontal=True)
            stop_n = st.select_slider("停損距離（幾個 N）", (1.0, 1.5, 2.0, 2.5, 3.0), value=2.0)
            why = st.text_input("理由（一句話，寫你看到的事實）", max_chars=120)
            go_ = st.form_submit_button("送出，看結果", type="primary")
        if go_:
            if side is None or not why.strip():
                st.warning("請先選決定，並寫一句理由。")
                return
            o = tr.resolve(s, side, stop_n)
            _replays().append({"seed": seed, "股票": inst.label, "決定日": f"{s.decision:%Y-%m-%d}", "決定": side, "停損 N": stop_n, "理由": why.strip(),
                               "結果 R": round(o.r, 2) if side != "不做" else None, "說明": o.reason, "entry": o.entry})
            st.rerun()
        return
    sign = 1 if rec["決定"] == "做多" else -1
    done = rec["決定"] != "不做"
    st.plotly_chart(_replay_chart(s, inst.market, True, rec["entry"] - sign * rec["停損 N"] * s.n if done else None, rec["entry"] if done else None),
                    width="stretch", theme="streamlit", key=f"rpa_{seed}", config={"displayModeBar": False})
    st.markdown(f"**答案：{inst.label}，決定日 {s.decision:%Y-%m-%d}**　{rec['說明']}" + (f"，結果 **{rec['結果 R']:+.2f} R**" if done else ""))
    if not done:
        l, h = tr.resolve(s, "做多", rec["停損 N"]), tr.resolve(s, "做空", rec["停損 N"])
        st.caption(f"如果做多是 {l.r:+.2f}R，做空是 {h.r:+.2f}R。觀望沒有對錯，看的是有沒有理由。")
    st.caption("檢討的是決定：理由是事實嗎？停損合理嗎？單次輸贏不重要。")
    st.button("下一題", key="replay_next", type="primary", on_click=lambda: st.session_state.update(replay_seed=random.randint(1, 10**6)))


def _tool_journal() -> None:
    rows = _replays()
    if not rows:
        empty_state("還沒有紀錄", "先完成「實戰模擬」的題目。")
        return
    s = tr.stats([r["結果 R"] for r in rows])
    items = [("完成題數", f"{len(rows)}", f"其中觀望 {sum(r['決定'] == '不做' for r in rows)}")]
    if s["n"]:
        items += [("勝率", f"{s['win']:.0f}%", f"{s['n']} 筆有進場"), ("平均每筆", f"{s['avg']:+.2f} R", "長期大於 0 才有意義"),
                  ("平均賺／賠", f"{s['avg_win']:+.2f}／{s['avg_loss']:+.2f} R", ""), ("最大連敗", f"{s['losing_streak']} 次", ""),
                  ("超過 1R 的虧損", f"{s['over_loss']} 次", "多半是跳空")]
    stat_grid(items)
    if s["n"] < 30:
        st.caption("樣本還很少，這些數字主要反映運氣，重點是看自己有沒有照規則。")
    df = pd.DataFrame(rows).drop(columns=["seed", "entry"])
    st.dataframe(df, hide_index=True, width="stretch")
    a = st.text_area("一件做對的事", key="jr_a", max_chars=200)
    b = st.text_area("一件要改的事，下次具體怎麼做", key="jr_b", max_chars=200)
    st.download_button("下載日誌（CSV）", ("﻿" + df.to_csv(index=False) + f"\n做對的事,{a}\n要改的事,{b}\n").encode(), "交易日誌.csv", "text/csv", key="jr_dl")


TOOLS = {"ev": ("期望值模擬器", _tool_ev), "size": ("部位計算", _tool_size), "plan": ("盤前筆記", _tool_plan), "playbook": ("交易計畫", _tool_playbook),
         "replay": ("歷史盤勢重播", _tool_replay), "journal": ("我的紀錄", _tool_journal)}


# ---- 頁面 ----------------------------------------------------------------------
def _quiz(m: Module) -> bool:
    ok = 0
    for n, q in enumerate(m.quiz):
        st.markdown(f"**{q.ask}**")
        pick = st.radio(q.ask, q.options, index=None, horizontal=True, label_visibility="collapsed", key=f"tq_{m.key}_{n}")
        if pick:
            right = pick == q.answer
            ok += right
            (st.success if right else st.warning)(("答對了。" if right else "再想想。") + q.why)
    return ok == len(m.quiz)


def _go(i: int) -> None:
    st.session_state["trader_step"] = i


def _summary() -> None:
    """課程總結：學到什麼、做到什麼、還缺什麼。"""
    done = len(_passed())
    st.markdown("#### 你的訓練成果")
    s = tr.stats([r["結果 R"] for r in _replays()])
    stat_grid([("通過關卡", f"{done}／{len(MODULES)}", ""), ("重播題數", f"{len(_replays())}／{NEED_REPLAYS}", ""),
               ("平均每筆", f"{s['avg']:+.2f} R" if s["n"] else "—", "樣本少時只供參考"), ("最大連敗", f"{s['losing_streak']} 次" if s["n"] else "—", "")])
    for m in MODULES:
        st.markdown(f"- {':material/check_circle:' if m.key in _passed() else ':material/radio_button_unchecked:'} **{m.title}**：{m.goal}")
    if done == len(MODULES) and len(_replays()) >= NEED_REPLAYS:
        st.success("完成訓練。你現在有一套流程：盤前準備 → 寫計畫 → 算部位 → 照規則做 → 寫日誌。接下來是持續重複與檢討。")
    else:
        miss = [m.title for m in MODULES if m.key not in _passed()]
        st.info("還沒完成：" + "、".join(miss) + (f"；重播還差 {NEED_REPLAYS - len(_replays())} 題" if len(_replays()) < NEED_REPLAYS else ""))
    st.caption("完成課程不代表能獲利；這裡的練習沒有計入手續費、稅與真實的心理壓力。")


def render_trader_course() -> None:
    with card("trader-intro"):
        st.markdown(f"**這門課在教什麼**：華爾街公司訓練操盤手的順序。{ROADMAP}。")
        st.markdown("**學完你會有**：一份盤前清單、一個算部位的方法、一份交易計畫格式、至少 10 題的模擬紀錄，和每天檢討的日誌。")
        st.caption("內容依公開資料整理，不是任何一家公司的內部教材；不教選股，不提供買賣建議。進度與紀錄只保留在這次瀏覽，可下載保存。")
    titles = [m.title for m in MODULES] + ["課程總結"]
    step = min(st.session_state.setdefault("trader_step", 0), len(titles) - 1)
    st.progress(len(_passed()) / len(MODULES), f"通過 {len(_passed())}／{len(MODULES)} 關")
    st.session_state["trader_nav"] = step
    st.selectbox("關卡", range(len(titles)), key="trader_nav", on_change=lambda: _go(st.session_state["trader_nav"]),
                 format_func=lambda i: f"{i + 1}. {titles[i]}" + ("（已通過）" if i < len(MODULES) and MODULES[i].key in _passed() else ""))
    if step == len(MODULES):
        _summary()
    else:
        m = MODULES[step]
        st.header(f"第 {step + 1} 關：{m.title}", anchor=False)
        with card(f"goal-{m.key}"):
            st.markdown(f"**這一關的目標**：{m.goal}")
            st.markdown(f"**為什麼要學**：{m.why}")
        st.markdown(m.body)
        if m.tool:
            name, fn = TOOLS[m.tool]
            st.markdown(f"#### 動手做：{name}")
            fn()
        st.markdown(f"#### 練習\n{m.task}")
        st.markdown("#### 過關測驗")
        ok = _quiz(m)
        gate = m.key != "replay" or len(_replays()) >= NEED_REPLAYS
        if ok and gate:
            _passed().add(m.key)
            st.success("這一關通過了。")
        elif ok:
            st.info(f"測驗通過，還要完成 {NEED_REPLAYS - len(_replays())} 題重播。")
        if m.sources:
            with st.expander("出處"):
                for t, u in m.sources:
                    st.markdown(f"- [{t}]({u})")
    a, b = st.columns(2)
    if step:
        a.button("上一關", key="trader_prev", on_click=_go, args=(step - 1,), width="stretch")
    if step < len(titles) - 1:
        b.button("下一關", key="trader_next", on_click=_go, args=(step + 1,), width="stretch", type="primary")
