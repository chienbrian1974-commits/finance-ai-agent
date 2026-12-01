"""市場儀表板（Streamlit）

啟動：.venv/bin/streamlit run app.py
然後在瀏覽器打開 http://localhost:8501
"""
from __future__ import annotations

import warnings

import feedparser
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from core.indicators import enrich
from core.net import cache as net_cache, log
from design import nav, theme
from ui import footer_master_note, load_prices, pick_instrument, render_status, validate

warnings.filterwarnings("ignore")

# ---- 配色（dataviz 參考色盤；台股慣例：紅漲綠跌）----------------------------
UP = "#e34948"      # 漲：紅
DOWN = "#0ca30c"    # 跌：綠
S1 = "#2a78d6"      # 系列 1：藍（SMA20、RSI、MACD）
S2 = "#eb6834"      # 系列 2：橘（SMA60、Signal）
GUIDE = "#8a8984"   # 參考線（RSI 30/70）

PERIODS = {"1 個月": "1mo", "3 個月": "3mo", "6 個月": "6mo", "1 年": "1y", "2 年": "2y", "5 年": "5y"}

st.set_page_config(page_title="TradePilot", page_icon="assets/icon.svg", layout="wide")
theme.apply()


# ---- 資料 ----------------------------------------------------------------
@st.cache_data(ttl=600, show_spinner=False)
def load_news(symbol: str, n: int = 8) -> list[dict]:
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={symbol}&region=US&lang=en-US"
    feed = feedparser.parse(url, agent="Mozilla/5.0 (market-dashboard)")
    sia = SentimentIntensityAnalyzer()
    rows = []
    for e in feed.entries[:n]:
        title = e.get("title", "")
        score = sia.polarity_scores(title)["compound"] if title.isascii() else None
        rows.append({
            "標題": title,
            "情緒": score,
            "時間": e.get("published", ""),
            "連結": e.get("link", ""),
        })
    return rows


@st.cache_data(ttl=60, show_spinner=False)
def load_btc() -> tuple[str, float] | None:
    import ccxt

    for ex_id in ("binance", "kraken", "okx"):
        try:
            ex = getattr(ccxt, ex_id)({"enableRateLimit": True, "timeout": 10000})
            return ex_id, float(ex.fetch_ticker("BTC/USDT")["last"])
        except Exception:  # noqa: BLE001
            continue
    return None


def sentiment_label(score: float | None) -> str:
    if score is None:
        return "—（非英文）"
    if score >= 0.05:
        return f"▲ 正面 {score:+.2f}"
    if score <= -0.05:
        return f"▼ 負面 {score:+.2f}"
    return f"● 中性 {score:+.2f}"


# ---- 圖表 ----------------------------------------------------------------
def build_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    fig = make_subplots(
        rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.04,
        row_heights=[0.52, 0.14, 0.17, 0.17],
        subplot_titles=(f"{symbol} 價格", "成交量", "RSI(14)", "MACD 藍／Signal 橘"),
    )
    fig.add_trace(go.Candlestick(
        x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
        name="K 線", increasing=dict(line=dict(color=UP, width=1), fillcolor=UP),
        decreasing=dict(line=dict(color=DOWN, width=1), fillcolor=DOWN),
    ), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["SMA20"], name="SMA20", line=dict(color=S1, width=2)), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["SMA60"], name="SMA60", line=dict(color=S2, width=2)), row=1, col=1)

    vol_colors = [UP if c >= o else DOWN for c, o in zip(df["Close"], df["Open"])]
    fig.add_trace(go.Bar(x=df.index, y=df["Volume"], name="成交量", marker_color=vol_colors,
                         showlegend=False), row=2, col=1)

    fig.add_trace(go.Scatter(x=df.index, y=df["RSI14"], name="RSI14", line=dict(color=S1, width=2),
                             showlegend=False), row=3, col=1)
    for level, text in ((70, "超買 70"), (30, "超賣 30")):
        fig.add_hline(y=level, line=dict(color=GUIDE, width=1, dash="dash"), row=3, col=1,
                      annotation_text=text, annotation_position="right",
                      annotation_font=dict(size=10, color=GUIDE))

    hist_colors = [UP if v >= 0 else DOWN for v in df["Hist"].fillna(0)]
    fig.add_trace(go.Bar(x=df.index, y=df["Hist"], name="MACD 柱", marker_color=hist_colors,
                         showlegend=False), row=4, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["MACD"], name="MACD", line=dict(color=S1, width=2),
                             showlegend=False), row=4, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["Signal"], name="Signal", line=dict(color=S2, width=2),
                             showlegend=False), row=4, col=1)

    fig.update_layout(
        height=860, hovermode="x unified", margin=dict(l=10, r=60, t=40, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="left", x=0),
        xaxis_rangeslider_visible=False, bargap=0.15,
    )
    fig.update_yaxes(range=[0, 100], row=3, col=1)
    # 跳過週末空白
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


# ---- 介面 ----------------------------------------------------------------
def render_stock_chart() -> None:
    """圖表工具：K 線、均線、RSI、MACD、除權息事件、新聞情緒。"""
    c1, c2 = st.columns([2, 1])
    raw = c1.text_input("股票代號或名稱", value="AAPL", key="dash_symbol",
                        help="台股：2330、00631L、6488；美股：AAPL、BRK.B、SPY；也可以輸入公司名稱，例如 台積電")
    period_label = c2.selectbox("期間", list(PERIODS), index=2, key="dash_period")
    t1, t2 = st.columns(2)
    adjusted = t1.toggle("還原權值（除權息調整）", value=True, key="dash_adj",
                         help="開啟：用還原價畫圖與計算指標，除息缺口不會被誤判成下跌（建議）。關閉：顯示交易所實際成交價。")
    show_news = t2.toggle("顯示新聞與情緒", value=True, key="dash_news")
    dash_inst = pick_instrument(raw, "dash")
    if dash_inst is None:
        return

    with st.spinner("抓取資料中…"):
        data = load_prices(dash_inst, PERIODS[period_label])
    status = validate(data)
    inst = data.instrument
    st.header(f"{inst.code} {inst.company_name}".strip())
    basis = "還原價" if adjusted else "原始價（未還原）"
    render_status(data, status, basis)
    if data.empty:
        return

    df = enrich(data.adjusted if adjusted else data.raw)
    raw_last = data.raw.iloc[-1]
    # 漲跌幅用還原價計算：除息日的漲跌會扣掉配息，和券商以「參考價」計算的方式一致
    adj = data.adjusted["Close"]
    chg = (adj.iloc[-1] / adj.iloc[-2] - 1) * 100 if len(adj) > 1 else 0.0
    last = df.iloc[-1]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"最新價（{inst.currency}）", f"{raw_last['Close']:,.2f}", f"{chg:+.2f}%", delta_color="inverse")  # 紅漲綠跌
    c1.caption("盤中尚未收盤，價格會變動" if status.partial else "最新收盤價；漲跌幅對比前一交易日（已扣除除權息）")
    # 狀態說明用 caption，不用 delta（delta 會加上漲跌箭頭，容易誤讀）
    if pd.notna(last["SMA20"]):
        c2.metric("SMA20", f"{last['SMA20']:,.2f}")
        c2.caption("收盤在均線之上" if last["Close"] > last["SMA20"] else "收盤在均線之下")
    else:
        c2.metric("SMA20", "資料不足")
    if pd.notna(last["RSI14"]):
        rsi = last["RSI14"]
        c3.metric("RSI(14)", f"{rsi:.1f}")
        c3.caption("超買區（>70）" if rsi > 70 else "超賣區（<30）" if rsi < 30 else "中性區（30–70）")
    else:
        c3.metric("RSI(14)", "資料不足")
    if pd.notna(last["MACD"]):
        c4.metric("MACD", f"{last['MACD']:.3f}")
        c4.caption("MACD 在訊號線之上" if last["MACD"] > last["Signal"] else "MACD 在訊號線之下")
    else:
        c4.metric("MACD", "資料不足")

    st.plotly_chart(build_chart(df, inst.code), width="stretch", theme="streamlit")
    st.caption(f"顏色依台股慣例：紅色為上漲、綠色為下跌。圖表與指標使用{basis}。"
               "均線與指標需要足夠天數才會出現（SMA60 需 60 個交易日）。")
    if not data.events.empty:
        ev = data.events.copy()
        ev.index = ev.index.strftime("%Y-%m-%d")
        with st.expander(f"期間內的除權息／分割事件（{len(ev)} 筆）"):
            st.dataframe(ev.rename(columns={"Dividends": "現金股利", "Stock Splits": "分割比例"}), width="stretch")

    with st.expander("資料表（最近 30 個交易日）"):
        table = df[["Open", "High", "Low", "Close", "Volume", "SMA20", "SMA60", "RSI14", "MACD", "Signal"]].tail(30)
        table.index = table.index.strftime("%Y-%m-%d")
        st.dataframe(table.iloc[::-1].round(2), width="stretch")
        st.caption(f"價格為{basis}。")

    if show_news:
        st.subheader("新聞與情緒")
        news = load_news(inst.yahoo)
        if not news:
            st.caption("這個代號目前沒有 Yahoo Finance 新聞。")
        else:
            if inst.market == "TW":
                st.caption("台股新聞目前只有 Yahoo Finance 英文來源，數量和相關性有限。")
            scored = [r["情緒"] for r in news if r["情緒"] is not None]
            if scored:
                avg = sum(scored) / len(scored)
                st.caption(f"VADER 平均情緒分數 {avg:+.3f}（-1 最負面、+1 最正面；只評英文標題）")
            st.dataframe(
                pd.DataFrame([{**r, "情緒": sentiment_label(r["情緒"])} for r in news]),
                width="stretch", hide_index=True,
                column_config={"連結": st.column_config.LinkColumn("連結", display_text="開啟")},
            )
    footer_master_note()


from ai_research import render_ai_research  # noqa: E402
from focus import render_focus  # noqa: E402
from learning_center import render_learning_center  # noqa: E402
from market_overview import render_overview  # noqa: E402
from research import render_research  # noqa: E402
from supply_ui import render_supply_chain  # noqa: E402


def _page(render, *args):
    """一個頁面出錯只影響那一頁；細節寫進 log，畫面不顯示技術訊息。"""
    def run() -> None:
        try:
            render(*args)
        except Exception as e:  # noqa: BLE001  Streamlit 的 rerun／stop 不是 Exception，不會被攔截
            log.exception("頁面發生錯誤：%s", type(e).__name__)
            st.error(f"這一頁暫時無法顯示（{type(e).__name__}）。請按側邊欄的「重新整理資料」或重新整理網頁；其他頁面不受影響。",
                     icon=":material/error:")
    return run


PAGES = {
    "market": st.Page(_page(render_overview), title="市場總覽", icon=":material/monitoring:", default=True),
    "focus": st.Page(_page(render_focus), title="今日焦點股", icon=":material/filter_alt:", url_path="focus"),
    "research": st.Page(_page(render_research), title="個股研究", icon=":material/search:", url_path="research"),
    "chart": st.Page(_page(render_stock_chart), title="圖表工具", icon=":material/candlestick_chart:", url_path="chart"),
    "ai": st.Page(_page(render_ai_research), title="AI 研究中心", icon=":material/auto_awesome:", url_path="ai"),
    "supply": st.Page(_page(render_supply_chain), title="產業與供應鏈", icon=":material/account_tree:", url_path="supply"),
    "learn": st.Page(_page(render_learning_center, PERIODS), title="投資學習中心", icon=":material/school:", url_path="learn"),
}
st.logo("assets/logo.svg", size="large", icon_image="assets/icon.svg")
current = st.navigation({"市場": [PAGES["market"], PAGES["focus"]], "研究": [PAGES[k] for k in ("research", "chart", "ai", "supply")],
                         "學習": [PAGES["learn"]]}, expanded=True)
pending = st.session_state.pop(nav.PENDING, None)
if pending:
    st.switch_page(PAGES[pending[0]], query_params=pending[1])
if current.url_path == "" and st.query_params.get("symbol"):     # 舊的分享連結 /?symbol=TW:2330
    st.switch_page(PAGES["research"], query_params={"symbol": st.query_params["symbol"]})

with st.sidebar:
    btc = load_btc()
    if btc:
        st.caption(f"BTC/USDT（{btc[0]}）　**{btc[1]:,.0f}**")
    else:
        st.caption("BTC 價格暫時抓不到")
    if st.button("重新整理資料", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        net_cache.clear()
        st.rerun()
    st.caption("資料來源：Yahoo Finance、證交所、櫃買中心、FinMind、Nasdaq Trader、交易所公開 API。僅供學習與研究，不構成投資建議。")

current.run()
