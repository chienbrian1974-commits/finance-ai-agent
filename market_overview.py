"""「儀表板」分頁：台股大盤與美股大盤。資料由 core.market_index 提供。"""
from __future__ import annotations

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from core.instruments import MARKETS
from core.market_index import INDICES, IndexSnapshot, load_index, reading, rebased
from core.providers.base import DataKind
from core.validation import fmt_display_time, market_phase

UP, DOWN = "#e34948", "#0ca30c"
# 類別色固定順序，跟著指數走（不因選擇而改變）
COLORS = {"加權指數": "#2a78d6", "S&P 500": "#eb6834", "那斯達克綜合": "#1baf7a", "費城半導體": "#eda100"}
S1, S2 = "#2a78d6", "#eb6834"
BADGE = {DataKind.DELAYED: "🟡 延遲（盤中）", DataKind.HISTORICAL: "⚪ 已收盤", DataKind.UNAVAILABLE: "⛔ 無法取得"}
SPANS = {"1 個月": 31, "3 個月": 92, "6 個月": 183, "1 年": 366}


def _card(col, s: IndexSnapshot) -> None:
    with col.container(border=True):
        if not s.ok:
            st.markdown(f"**{s.index.name}**")
            st.caption(f"⛔ 無法取得：{s.error}")
            return
        chg = s.change
        st.metric(s.index.name, f"{s.close:,.2f}", f"{chg[0]:+,.2f}（{chg[1]:+.2f}%）" if chg else None,
                  # 股市指數依台股慣例紅漲綠跌；VIX 的漲跌沒有好壞，用灰色
                  delta_color="off" if s.index.volatility else "inverse", help=s.index.note)
        st.caption(f"{BADGE[s.kind]}・{s.frame.index[-1]:%m/%d}")


def _turnover_text(s: IndexSnapshot) -> str:
    t = s.frame["turnover"].dropna()
    return "" if t.empty else f"{t.index[-1]:%m/%d} 成交金額 {t.iloc[-1] / 1e8:,.0f} 億元"


def _chart(s: IndexSnapshot, days: int) -> go.Figure:
    f = s.frame.copy()
    f["m20"], f["m60"] = f["close"].rolling(20).mean(), f["close"].rolling(60).mean()
    f = f[f.index >= f.index[-1] - timedelta(days=days)]
    has_to = f["turnover"].notna().any()
    fig = make_subplots(rows=2 if has_to else 1, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        row_heights=[0.74, 0.26] if has_to else [1.0],
                        subplot_titles=(f"{s.index.name}（點）", "成交金額（億元）") if has_to else (f"{s.index.name}（點）",))
    if s.index.volatility:
        fig.add_trace(go.Scatter(x=f.index, y=f["close"], name="VIX", line=dict(color=S1, width=2)), row=1, col=1)
    else:
        fig.add_trace(go.Candlestick(x=f.index, open=f["open"], high=f["high"], low=f["low"], close=f["close"], name="K 線",
                                     increasing=dict(line=dict(color=UP, width=1), fillcolor=UP),
                                     decreasing=dict(line=dict(color=DOWN, width=1), fillcolor=DOWN)), row=1, col=1)
        fig.add_trace(go.Scatter(x=f.index, y=f["m20"], name="月線（20 日）", line=dict(color=S1, width=2)), row=1, col=1)
        fig.add_trace(go.Scatter(x=f.index, y=f["m60"], name="季線（60 日）", line=dict(color=S2, width=2)), row=1, col=1)
    if has_to:
        colors = [UP if c >= o else DOWN for c, o in zip(f["close"], f["open"])]
        fig.add_trace(go.Bar(x=f.index, y=f["turnover"] / 1e8, marker_color=colors, name="成交金額", showlegend=False), row=2, col=1)
    fig.update_layout(height=480 if has_to else 380, hovermode="x unified", margin=dict(l=10, r=10, t=50, b=10),
                      bargap=0.15, xaxis_rangeslider_visible=False, showlegend=not s.index.volatility,
                      legend=dict(orientation="h", yanchor="bottom", y=1.06, xanchor="left", x=0))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


def _compare_chart(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for name in df.columns:
        y = df[name]
        fig.add_trace(go.Scatter(x=df.index, y=y, name=name, line=dict(color=COLORS[name], width=2), connectgaps=True,
                                 hovertemplate="%{y:.1f}"))
    fig.add_hline(y=100, line=dict(color="#8a8984", width=1, dash="dot"))
    fig.update_layout(height=360, hovermode="x unified", margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


def _market(market: str, title: str, snaps: dict[str, IndexSnapshot], days: int) -> None:
    keys = [k for k, d in INDICES.items() if d.market == market]
    info = MARKETS[market]
    st.subheader(title)
    place = "台北" if market == "TW" else "紐約"
    st.caption(f"市場狀態：**{market_phase(INDICES[keys[0]].instrument)}**　｜　交易時段 "
               f"{info.open_time:%H:%M}–{info.close_time:%H:%M}（{place}時間）　｜　日期為交易所當地日期")
    for i in range(0, len(keys), 3):
        row = keys[i:i + 3]
        for col, k in zip(st.columns(3), row):
            _card(col, snaps[k])

    ok = [k for k in keys if snaps[k].ok]
    if not ok:
        return
    pick = st.radio("查看走勢", ok, horizontal=True, key=f"idx_{market}", format_func=lambda k: INDICES[k].name)
    s = snaps[pick]
    st.markdown("　·　".join([*reading(s), *([t] if (t := _turnover_text(s)) else [])]))
    cc = s.cross_check
    if cc is not None and cc[0]:
        st.caption(f"✅ {s.official_date:%m/%d} 收盤 {cc[1]:,.2f}，與官方（{cc[2]:,.2f}）一致")
    elif cc is not None:
        st.warning(f"{s.official_date:%m/%d} 收盤 {cc[1]:,.2f} 與官方 {cc[2]:,.2f} 不一致，請以官方為準。")
    for level, text in s.report.messages:
        # 盤中與尚未更新的說明已經在卡片標示，這裡用小字，避免首頁充滿提示框
        (st.caption if level == "info" else getattr(st, level))(text)
    for n in s.notes:
        st.caption(f"ℹ️ {n}")
    st.plotly_chart(_chart(s, days), width="stretch", theme="streamlit", key=f"chart_{market}")
    st.caption(f"{s.index.note}　｜　來源：{s.bars.source}，抓取於 {fmt_display_time(s.bars.fetched_at)}")


def render_overview() -> None:
    st.header("📊 大盤總覽")
    days = SPANS[st.radio("圖表期間", list(SPANS), index=2, horizontal=True, key="overview_span")]
    with st.spinner("抓取大盤資料中…"):
        snaps = {k: load_index(k) for k in INDICES}

    _market("TW", "🇹🇼 台股大盤", snaps, days)
    st.divider()
    _market("US", "🇺🇸 美股大盤", snaps, days)
    st.divider()

    st.subheader("台美股走勢比較")
    cmp = rebased([snaps[k] for k in ("TAIEX", "GSPC", "IXIC", "SOX")], days)
    if cmp.empty:
        st.caption("⛔ 目前沒有足夠的資料可以比較。")
    else:
        st.plotly_chart(_compare_chart(cmp), width="stretch", theme="streamlit", key="chart_compare")
        st.caption(f"各指數以 {cmp.index[0]:%Y-%m-%d} 的收盤為 100，只使用已收盤的資料。指數以當地貨幣計算，未換算匯率；"
                   "台股比美股早收盤，同一個日期的美股走勢要到隔天才會反映在台股。")
        with st.expander("資料表"):
            t = cmp.tail(20).iloc[::-1].round(2)
            t.index = t.index.strftime("%Y-%m-%d")
            st.dataframe(t, width="stretch")
    st.caption("紅漲綠跌為台股慣例。「期間最高」與 VIX 百分位以最近約 13 個月計算。台股資料來源：證交所、櫃買中心、FinMind、Yahoo Finance；"
               "美股：Yahoo Finance（非即時）。僅供學習與研究，不構成投資建議。")
