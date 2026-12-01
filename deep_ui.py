"""個股研究頁的「財報與評價」「法人與持股」「新聞」。"""
from __future__ import annotations

import re
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from core import news_intel
from core.analysis import fundamental, ownership
from core.analysis.common import SectionReport
from core.instruments import Instrument
from core.net import ProviderError, log, memo
from design.tokens import BLUE as C1, NEUTRAL as GREY, ORANGE as C2, TEAL as C3
from tutor_ui import render_section

TAIPEI = ZoneInfo("Asia/Taipei")



def _load(kind: str, inst: Instrument) -> SectionReport | None:
    fn = {"fund": fundamental.analyze, "own": ownership.analyze}[kind]
    try:
        with st.spinner("整理資料中…"):
            return memo(("deep", kind, inst.symbol), 1800, lambda: fn(inst))
    except ProviderError as e:
        log.warning("%s %s 失敗：%s", inst.symbol, kind, e)
        st.info(f"無法取得：{e.reason}")
    return None


def _sections(rep: SectionReport, key: str) -> None:
    titles = [s.title for s in rep.sections]
    pick = st.radio("選擇要看的部分", titles, horizontal=True, key=f"{key}_{rep.instrument.symbol}")
    render_section(rep, rep.sections[titles.index(pick)])
    if rep.unavailable:
        with st.expander(f"無法取得的資料（{len(rep.unavailable)}）"):
            for u in rep.unavailable:
                st.markdown(f"- {u}")
    st.caption("　".join(rep.notes) + "　僅供學習與研究，不構成投資建議。")


def _style(fig: go.Figure, height: int) -> None:
    # 圖例放在標題上方並預留空間，避免互相蓋住
    fig.update_layout(height=height, hovermode="x unified", margin=dict(l=10, r=10, t=75, b=10), bargap=0.3,
                      legend=dict(orientation="h", yanchor="bottom", y=1.14, xanchor="left", x=0))
    st.plotly_chart(fig, width="stretch", theme="streamlit")


def render_fundamental(inst: Instrument) -> None:
    st.subheader("財報與評價")
    rep = _load("fund", inst)
    if rep is None:
        return
    st.caption(f"最新財報期間：{rep.as_of:%Y-%m-%d}（歷史資料）")
    q = rep.tables["quarters"]
    rev = q.columns[0]
    x = [f"{d.year} Q{(d.month - 1) // 3 + 1}" if inst.market == "TW" else f"{d:%Y-%m}" for d in q.index]
    fig = make_subplots(rows=1, cols=2, subplot_titles=(rev, "獲利率（%）"))
    fig.add_trace(go.Bar(x=x, y=q[rev], name="營收", marker_color=C1, showlegend=False), row=1, col=1)
    for col, color in (("毛利率%", C1), ("營業利益率%", C2), ("淨利率%", C3)):
        if q[col].notna().any():
            fig.add_trace(go.Scatter(x=x, y=q[col], name=col[:-1], line=dict(color=color, width=2)), row=1, col=2)
    _style(fig, 330)
    _sections(rep, "fund")
    if "per" in rep.tables:
        with st.expander("本益比近 5 年走勢"):
            p = rep.tables["per"]
            h = p["PER"].where(p["PER"] > 0)
            f = go.Figure(go.Scatter(x=pd.to_datetime(p.index), y=h, line=dict(color=C1, width=2), name="本益比"))
            if h.notna().any():
                f.add_hline(y=h.median(), line=dict(color=GREY, dash="dot", width=1), annotation_text=f"中位數 {h.median():.1f}")
            _style(f, 280)
    if "peers" in rep.tables:
        with st.expander("同業比較（營收最大的幾家；毛利率等為今年累計）"):
            t = rep.tables["peers"].copy()
            t.columns = ["公司", "今年累計營收（百萬元）", "毛利率%", "營業利益率%", "淨利率%", "本益比", "股價淨值比", "殖利率%"]
            st.dataframe(t, width="stretch")
            st.caption("來源：證交所、櫃買中心。空白＝來源沒有數字（例如虧損時沒有本益比）。")
    with st.expander("歷年數字" if inst.market == "US" else "近 12 季數字"):
        t = q.iloc[::-1].round(2)
        t.index = [f"{d:%Y-%m-%d}" for d in t.index]
        st.dataframe(t, width="stretch")


def render_ownership(inst: Instrument) -> None:
    st.subheader("法人與持股")
    st.caption("台股看「三大法人每日買賣超」，美股看「機構每季持有量」，兩者定義不同，不能互相比較。")
    rep = _load("own", inst)
    if rep is None:
        return
    if "net" in rep.tables:
        n = rep.tables["net"].tail(20)
        fig = go.Figure()
        for g, color in (("外資", C1), ("投信", C2), ("自營商", C3)):
            fig.add_trace(go.Bar(x=[d[5:] for d in n.index], y=n[g], name=g, marker_color=color))
        fig.update_layout(barmode="group", xaxis_type="category")
        st.markdown("**三大法人近 20 日買賣超（張）**")
        _style(fig, 340)
    _sections(rep, "own")
    for k, title in (("holders", "前十大機構"), ("insiders", "最近的內部人公開市場交易")):
        if k in rep.tables:
            with st.expander(title):
                st.dataframe(rep.tables[k], hide_index=True, width="stretch")


def _md(s: str) -> str:
    """外部文字一律當純文字顯示：把 Markdown 與 HTML 的特殊符號跳脫。"""
    return re.sub(r"([\\`*_{}\[\]()<>#+!|$~:-])", r"\\\1", s)


def _card(c: news_intel.NewsCard, general: bool, nested: bool = False) -> None:
    with st.container(border=True):
        st.link_button(_md(c.title), c.url, width="stretch")
        when = c.time.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M（台北時間）") if c.time else "時間不明"
        also = f"　另有：{'、'.join(c.also[:4])}" if c.also else ""
        st.caption(f"{when}　｜　{_md(c.source)}{_md(also)}　｜　{c.topic.name}")
        st.markdown(f"**來源摘要**：{_md(c.summary)}" if c.summary else ":gray[來源沒有提供摘要，請點標題看原文。]")
        if not general:
            st.caption(f"相關產業：{'、'.join(c.industries) or '標題與摘要沒有明確提到'}　｜　"
                       f"同時提到的公司：{'、'.join(_md(x) for x in c.stocks) or '沒有明確提到'}")
        title = "這類新聞可以怎麼想（一般性提示，不是對這則新聞的判斷）"
        with (st.popover("怎麼想（一般性提示）") if nested else st.expander(title)):      # 展開區塊裡不再放展開區塊
            t = c.topic
            st.markdown(f"- 可能的正面影響：{t.up}\n- 可能的負面影響：{t.down}\n- 短期：{t.short}\n- 長期：{t.long}")


def render_news(inst: Instrument) -> None:
    st.subheader("新聞")
    try:
        with st.spinner("整理新聞中…"):
            cards = news_intel.stock_news(inst)
    except ProviderError as e:
        log.warning("新聞取得失敗 %s：%s", inst.symbol, e)
        st.info(f"無法取得新聞：{e.reason}")
        cards = []
    direct, other = [c for c in cards if c.direct], [c for c in cards if not c.direct]
    if cards and not direct:
        st.caption("沒有標題直接提到這家公司的新聞，以下是來源列為相關的新聞。")
    shown = (direct or other)[:8]
    for c in shown[:3]:
        _card(c, False)
    if len(shown) > 3:
        with st.expander(f"更多新聞（{len(shown) - 3}）"):      # 先顯示三則，其餘收起來，手機不會太長
            for c in shown[3:]:
                _card(c, False, nested=True)
    if direct and other:
        with st.expander(f"其他相關新聞（{len(other)}）"):
            for c in other:
                st.link_button(_md(c.title), c.url)
    macro, bad = news_intel.macro_news()
    with st.expander(f"總體經濟官方公告（{len(macro[:6])}）"):
        for c in macro[:6]:
            _card(c, True, nested=True)
    st.caption("無法取得：" + "；".join(bad) if bad else "")
    st.caption("標題與摘要都來自原始來源，已濾除論壇貼文並合併重複標題。分類與相關公司依關鍵字判斷，可能有誤。")
