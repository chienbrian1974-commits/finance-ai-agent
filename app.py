"""TradePilot（Streamlit）

啟動：.venv/bin/streamlit run app.py
然後在瀏覽器打開 http://localhost:8501
"""
from __future__ import annotations

import warnings

import pandas as pd
import streamlit as st

from core.indicators import enrich
from core.net import cache as net_cache, log
from design import nav, status, theme
from design.components import page_header
from design.tokens import delta_mode
import chart_view
from news_sentiment import load_news, sentiment_label
from price_chart import prepare
from ui import footer_master_note, load_prices, pick_instrument, render_status, validate

warnings.filterwarnings("ignore")

PERIODS = {"1 個月": "1mo", "3 個月": "3mo", "6 個月": "6mo", "1 年": "1y", "2 年": "2y", "5 年": "5y"}

st.set_page_config(page_title="TradePilot", page_icon="assets/icon.svg", layout="wide")
theme.apply()


# ---- 介面 ----------------------------------------------------------------
def render_stock_chart() -> None:
    """圖表工具：K 線、均線、RSI、MACD、除權息事件、新聞情緒。"""
    page_header("圖表工具", "輸入任何代號，看 1 個月到 5 年的 K 線與指標。")
    c1, c2 = st.columns([2, 1])
    raw = c1.text_input("股票代號或名稱", value="AAPL", key="dash_symbol",
                        help="台股：2330、00631L、6488；美股：AAPL、BRK.B、SPY；也可以輸入公司名稱，例如 台積電")
    period_label = c2.selectbox("載入期間", list(PERIODS), index=len(PERIODS) - 1, key="dash_period", help="表格與除權息事件的範圍；圖上的時間區間在圖表裡切換。")
    t1, t2 = st.columns(2)
    adjusted = t1.toggle("還原權值（除權息調整）", value=True, key="dash_adj",
                         help="開啟：用還原價畫圖與計算指標，除息缺口不會被誤判成下跌（建議）。關閉：顯示交易所實際成交價。")
    show_news = t2.toggle("顯示新聞與情緒", value=True, key="dash_news")
    dash_inst = pick_instrument(raw, "dash")
    if dash_inst is None:
        return

    with st.spinner("抓取資料中…"):
        data = load_prices(dash_inst, PERIODS[period_label])
    checked = validate(data)
    inst = data.instrument
    status.note(data.fetched_at)
    st.subheader(f"{inst.code} {inst.company_name}".strip(), anchor=False)
    basis = "還原價" if adjusted else "原始價（未還原）"
    render_status(data, checked, basis)
    if data.empty:
        return

    df = enrich(data.adjusted if adjusted else data.raw)
    raw_last = data.raw.iloc[-1]
    # 漲跌幅用還原價計算：除息日的漲跌會扣掉配息，和券商以「參考價」計算的方式一致
    adj = data.adjusted["Close"]
    chg = (adj.iloc[-1] / adj.iloc[-2] - 1) * 100 if len(adj) > 1 else 0.0
    last = df.iloc[-1]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"最新價（{inst.currency}）", f"{raw_last['Close']:,.2f}", f"{chg:+.2f}%", delta_color=delta_mode(inst.market))
    c1.caption("盤中尚未收盤，價格會變動" if checked.partial else "最新收盤價；漲跌幅對比前一交易日（已扣除除權息）")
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

    def chart_data(full: bool):
        d = load_prices(inst, "max") if full else data
        return prepare(d.adjusted if adjusted else d.raw), checked.partial

    chart_view.render(inst, chart_data, basis, "tool")
    st.caption("均線與指標需要足夠天數才會出現（SMA60 需 60 個交易日）。")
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
    "chart": st.Page(_page(render_stock_chart), title="圖表工具", icon=":material/candlestick_chart:", url_path="chart", visibility="hidden"),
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

status.begin()
with st.sidebar:
    status_slot = st.container()
    if st.button("重新整理資料", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        net_cache.clear()
        st.rerun()
    st.caption("資料來源：Yahoo Finance、證交所、櫃買中心、FinMind、Nasdaq Trader、交易所公開 API。僅供學習與研究，不構成投資建議。")

current.run()
with status_slot:        # 頁面跑完才知道這一頁的抓取時間
    status.render()
