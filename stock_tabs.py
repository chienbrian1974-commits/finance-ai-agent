"""個股研究頁的分頁內容：在原有功能前面加上重點摘要；資料與計算都沿用 core。"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from chat_ui import render_chat
from core import bundle
from core.analysis.common import SectionReport
from core.instruments import Instrument
from core.net import ProviderError
from core.overview import MINUS, PLUS
from deep_ui import _md, render_fundamental, render_news, render_ownership
from design.components import card, stat_grid
from infographic_ui import render_infographic
from learn_ui import render_report
from news_sentiment import load_news, sentiment_label
from tutor_ui import render_technical_tutor


def _facts(load) -> SectionReport | None:
    try:
        return load()
    except (ProviderError, ValueError):
        return None          # 下方原有的區塊會說明原因


def _stat(rep, fid: str, label: str, note: str = "") -> tuple[str, str, str]:
    f = rep.facts.get(fid) if rep is not None else None
    return (label, f.display(), note or f.as_of) if f is not None else (label, "無法取得", "")


# ---- 技術 ----------------------------------------------------------------------
def render_technical(inst: Instrument, chart_data: pd.DataFrame) -> None:
    rep = _facts(lambda: bundle.tech_report(inst))
    sma50 = chart_data["SMA50"].iloc[-1]
    day = f"{chart_data.index[-1]:%Y-%m-%d}"
    stat_grid([_stat(rep, "tech.ma.sma20", "SMA20"),
               ("SMA50", f"{sma50:,.2f} {inst.currency}" if pd.notna(sma50) else "資料不足", f"{day}・只供圖表參考"),
               _stat(rep, "tech.ma.sma60", "SMA60"), _stat(rep, "tech.rsi.rsi14", "RSI(14)"), _stat(rep, "tech.macd.hist", "MACD 柱狀體"),
               _stat(rep, "tech.kd.k", "K 值"), _stat(rep, "tech.ma.arrangement", "均線排列"), _stat(rep, "tech.levels.trend", "波段趨勢")])
    render_technical_tutor(inst)


# ---- 基本面 --------------------------------------------------------------------
def render_fundamentals(inst: Instrument) -> None:
    rep = _facts(lambda: bundle.deep_report("fund", inst))
    if rep is not None:
        stat_grid([_stat(rep, "fund.rev.latest", "營收"), _stat(rep, "fund.rev.yoy", "營收年增率"), _stat(rep, "fund.eps.latest", "EPS"),
                   _stat(rep, "fund.eps.yoy", "EPS 年增率"), _stat(rep, "fund.margin.gross", "毛利率"), _stat(rep, "fund.margin.op", "營業利益率"),
                   _stat(rep, "fund.val.pe", "本益比"), _stat(rep, "fund.roe", "ROE")])
    render_fundamental(inst)


# ---- 新聞 ----------------------------------------------------------------------
def render_news_sentiment(inst: Instrument) -> None:
    b = bundle.load(inst)
    with card("news-factors"):
        st.markdown("**可能的正面與負面因素**　:gray[依新聞類型的一般性提示，不是對個別新聞的判斷]")
        topics = {c.topic.name: c.topic for c in b.news if c.direct and c.topic.name != "其他"}
        if not topics:
            st.caption("最近標題直接提到這家公司的新聞，沒有可歸類的主題。")
        for name, t in list(topics.items())[:3]:
            st.markdown(f"**{name}**\n\n:blue-badge[可能正面] {t.up}\n\n:orange-badge[可能負面] {t.down}")
    with st.expander("英文標題情緒分數（VADER）"):
        if inst.market == "TW":
            st.caption("這個方法只能評英文標題，台股的中文新聞沒有情緒分數，以下只涵蓋 Yahoo Finance 的少量英文新聞。")
        rows = load_news(inst.yahoo)
        scored = [r for r in rows if r["情緒"] is not None]
        if not scored:
            st.caption("目前沒有可以評分的英文新聞標題。")
        else:
            st.caption(f"{len(scored)} 則的平均 {sum(r['情緒'] for r in scored) / len(scored):+.3f}（-1 最負面、+1 最正面）。"
                       "只看用字，不理解內容，常會誤判。")
            for r in scored:
                st.markdown(f"- {sentiment_label(r['情緒'])}　{_md(r['標題'])}　:gray[{_md(r['時間'])}]")
    render_news(inst)


# ---- AI 研究報告 ----------------------------------------------------------------
VIEWS = ("重點摘要", "完整報告", "財報圖卡", "問 AI")


def _lines(items: list[str], missing: str) -> None:
    for x in items:
        st.markdown(f"- {_md(x)}")
    if not items:
        st.caption(missing)


def _summary(inst: Instrument) -> None:
    b = bundle.load(inst)
    by = {f.name: f for f in b.overview.facets}

    def sig(name: str, kind: str) -> list[str]:
        return [f"{s.text}（{s.as_of}）" if s.as_of else s.text for s in by[name].of(kind)]

    st.caption("由固定規則整理已驗證的資料，不是 AI 預測，也不是買賣建議；AI 解讀在「完整報告」與「問 AI」。")
    c1, c2 = st.columns(2)
    with c1, card("rep-company"):
        st.markdown("**公司營運**")
        _lines(b.sections("company")[0].reading[:6] if b.company else [], f"無法取得：{b.errors.get('company', '沒有資料')}")
    with c2, card("rep-fund"):
        st.markdown("**財報重點**")
        fin = by["財報與評價"]
        _lines(sig("財報與評價", PLUS) + sig("財報與評價", MINUS), fin.error or "沒有觸發訊號")
    c1, c2 = st.columns(2)
    with c1, card("rep-growth"):
        st.markdown("**成長線索**")
        _lines([x for x in sig("財報與評價", PLUS) if "年增" in x or "毛利率" in x], "目前的財報資料沒有成長的訊號。")
        st.caption("沒有專門的成長預測模型；這裡只列已公布的成長數字，不代表未來會延續。")
    with c2, card("rep-risk"):
        st.markdown("**潛在風險**")
        _lines([x for f in by.values() for x in sig(f.name, MINUS)][:6], "自動規則沒有觸發要留意的訊號；不代表沒有風險。")
    with card("rep-value"):
        st.markdown("**估值**")
        value = next((s for s in b.sections("fund") if s.key == "value"), None)
        _lines(value.reading if value else [], f"無法取得：{b.errors.get('fund', '沒有評價資料')}")
    with card("rep-scenario"):
        st.markdown("**情境與觀察重點**　:gray[兩種情境都只是研究用的假設，沒有機率，也不是建議]")
        t = b.tech.facts if b.tech else None

        def level(fid: str) -> str:
            f = t.get(fid) if t else None
            return f.display() if f is not None else "無法取得"

        x, y = st.columns(2)
        x.markdown(":blue-badge[較順利的情境]\n\n" + _md("支持的訊號延續，例如：" + "；".join((sig("財報與評價", PLUS) + sig("技術面", PLUS))[:2]) if sig("財報與評價", PLUS) + sig("技術面", PLUS) else "目前沒有支持的訊號可以延續") + f"\n\n觀察：能否站穩上方壓力 {level('tech.levels.resistance')}、下一期財報是否維持。")
        y.markdown(":orange-badge[較不順利的情境]\n\n" + _md("要留意的訊號擴大，例如：" + "；".join((sig("財報與評價", MINUS) + sig("技術面", MINUS))[:2]) if sig("財報與評價", MINUS) + sig("技術面", MINUS) else "目前沒有要留意的訊號") + f"\n\n觀察：是否跌破下方支撐 {level('tech.levels.support')}、法人與營收是否轉弱。")
        st.caption("支撐與壓力是觀察價位，不是目標價或停損價。")
    if b.errors:
        st.caption("這次沒有納入：" + "；".join(f"{bundle.NAMES[k]}（{v}）" for k, v in b.errors.items()))


def render_ai_report(inst: Instrument) -> None:
    view = st.segmented_control("報告內容", VIEWS, default=VIEWS[0], key=f"ai_tab_{inst.symbol}", required=True, label_visibility="collapsed")
    {VIEWS[0]: _summary, VIEWS[1]: render_report, VIEWS[2]: render_infographic, VIEWS[3]: render_chat}[view](inst)


# ---- 籌碼 ----------------------------------------------------------------------
def render_flows(inst: Instrument) -> None:
    rep = _facts(lambda: bundle.deep_report("own", inst))
    if rep is not None:
        ids = ([("own.foreign.d20", "外資近 20 日"), ("own.trust.d20", "投信近 20 日"), ("own.dealer.d20", "自營商近 20 日"), ("own.hold.foreign", "外資持股")]
               if inst.market == "TW" else
               [("own.inst.pct", "機構持股"), ("own.inst.top10", "前十大機構"), ("own.short.chg", "融券較上期"), ("own.insider.sell_people", "近 90 天內部人賣出")])
        stat_grid([_stat(rep, a, b) for a, b in ids])
    render_ownership(inst)
