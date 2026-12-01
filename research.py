"""個股研究分頁：跨市場搜尋 → 個股研究頁。資料全部透過 core.providers（Provider 層）取得。

版面：股價摘要 → 圖表 → 分頁（一次只載入一個）。
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from core.instruments import Instrument, load_master
from core.net import ProviderError, log
from core.providers.base import DataKind, Quote
from core.providers.registry import price_provider
from core.quality import QualityReport, check
from core.search import search
from core.validation import market_phase
from design import nav
from design.components import card, disclaimer, empty_state, error_state, page_header, quote_hero, stat_grid
from design.tokens import change_color, legend
from overview_ui import render_overview_card
from price_chart import OVERLAYS, PANELS, RANGES, prepare, window
from price_chart import build as build_chart
from stock_tabs import render_ai_report, render_flows, render_fundamentals, render_news_sentiment, render_technical
from supply_ui import render_supply_facet

HISTORY_DAYS = 900        # 圖表最長 2 年，多抓一些才能算出期初的均線
TAIPEI = ZoneInfo("Asia/Taipei")
KIND_BADGE = {DataKind.REALTIME: "即時", DataKind.DELAYED: "延遲", DataKind.HISTORICAL: "歷史", DataKind.UNAVAILABLE: "無法取得"}
MARKET_FILTER = {"全部": None, "台股": "TW", "美股": "US"}


# ---- 格式化 ------------------------------------------------------------------
def fmt_time(ts, inst: Instrument) -> str:
    """同時顯示交易所當地時間與台北時間（台股兩者相同時只顯示一次）。"""
    if ts is None or pd.isna(ts):
        return "—"
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t
    local = t.tz_convert(inst.timezone)
    tpe = t.tz_convert(TAIPEI)
    if inst.timezone == "Asia/Taipei":
        return f"{tpe:%Y-%m-%d %H:%M}（台北時間）"
    return f"{local:%Y-%m-%d %H:%M}（紐約時間）／{tpe:%m-%d %H:%M}（台北時間）"


def fmt_volume(v: float | None, inst: Instrument) -> str:
    if v is None or pd.isna(v):
        return "無法取得"
    if inst.market == "TW":
        return f"{v / 1000:,.0f} 張（{v:,.0f} 股）"
    return f"{v:,.0f} 股"


def fmt_money(v: float | None, inst: Instrument) -> str:
    if v is None or pd.isna(v):
        return "無法取得（來源未提供）"
    if inst.currency == "TWD":
        return f"{v / 1e8:,.2f} 億元"
    return f"{v / 1e6:,.1f} 百萬 USD"


def compact(v: float | None, unit: str, divisor: float = 1) -> str:
    """短格式：台股用萬／億，美股用 K／M／B。"""
    if v is None or pd.isna(v):
        return "—"
    x = v / divisor
    if unit in ("張", "元"):
        if x >= 1e8:
            return f"{x / 1e8:,.1f} 億{'' if unit == '元' else unit}"
        if x >= 1e4:
            return f"{x / 1e4:,.1f} 萬{unit if unit == '張' else ''}"
        return f"{x:,.0f} {unit}"
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if x >= size:
            return f"{x / size:,.1f}{suffix}"
    return f"{x:,.0f}"


# ---- 搜尋 --------------------------------------------------------------------
def _select(symbol: str) -> None:
    st.session_state["research_symbol"] = symbol
    st.query_params["symbol"] = symbol


def _clear() -> None:
    st.session_state.pop("research_symbol", None)
    st.query_params.pop("symbol", None)


POPULAR = ("TW:2330", "TW:2317", "TW:2454", "US:TSLA", "US:NVDA", "US:AAPL")


def render_search() -> None:
    page_header("個股研究", "搜尋台股或美股，查看股價、技術、財報、籌碼、新聞與研究報告。")
    with card("search"):
        c1, c2 = st.columns([3, 1.2], vertical_alignment="bottom")
        q = c1.text_input("股票代號或公司名稱", key="research_query", placeholder="例如：2330、台積電、00631L、AAPL、apple、BRK.B")
        mk = c2.segmented_control("市場", list(MARKET_FILTER), default="全部", required=True, key="research_market")
        st.caption("代號來自證交所、櫃買中心與 Nasdaq Trader 的官方清單。")
    if not q.strip():
        st.markdown("**常看的股票**")
        master = load_master()
        row = st.container(horizontal=True)
        for s in POPULAR:
            m, code = s.split(":")
            i = master[m].get(code)
            if i:
                row.button(f"{i.code} {i.company_name if m == 'TW' else i.company_name.split(',')[0].split(' ')[0]}", key=f"pop_{s}", on_click=_select, args=(s,))
        return
    results = search(q, MARKET_FILTER[mk], limit=20)
    if not results:
        empty_state(f"找不到「{q.strip()}」", "官方代號清單裡沒有符合的股票，請確認代號，或改用公司名稱搜尋。")
        return
    st.caption(f"找到 {len(results)} 筆{'（只顯示前 20 筆）' if len(results) == 20 else ''}")
    with card("results"):
        for r in results:
            i = r.instrument
            a, b = st.columns([4, 1.2], vertical_alignment="center")
            a.markdown(f"**{i.code}**　{i.company_name}　:gray[{'台股' if i.market == 'TW' else '美股'}・{i.exchange_label}・{i.asset_label}]")
            b.button("研究", key=f"go_{i.symbol}", on_click=_select, args=(i.symbol,), width="stretch")


# ---- 研究頁 ------------------------------------------------------------------
def quote_from(frame: pd.DataFrame, inst: Instrument, source: str) -> Quote:
    last = frame.iloc[-1]
    prev = frame["close"].iloc[-2] if len(frame) > 1 else None
    return Quote(inst, float(last["close"]), float(prev) if prev is not None else None, frame.index[-1].date(),
                 last["ts_utc"], DataKind(last["kind"]), source,
                 None if pd.isna(last["volume"]) else float(last["volume"]),
                 None if pd.isna(last["turnover"]) else float(last["turnover"]))


def render_hero(q: Quote, change: float | None, amount: float | None) -> None:
    inst = q.instrument
    phase = market_phase(inst)
    kind, tone = {DataKind.REALTIME: ("即時", "ok"), DataKind.DELAYED: ("盤中延遲報價", "warn"), DataKind.HISTORICAL: ("收盤資料", "info")}.get(
        q.kind, ("無法取得", "warn"))
    quote_hero(code=inst.code, name=inst.company_name, price=f"{q.price:,.2f}", currency=inst.currency,
               meta=f"{'台股' if inst.market == 'TW' else '美股'}・{inst.exchange_label}・{inst.asset_label}",
               change_text="漲跌無法取得" if change is None else f"{amount:+,.2f}（{change:+.2f}%）", color=change_color(inst.market, change),
               pills=[(f"市場：{phase}", "ok" if phase == "盤中" else "neutral"), (kind, tone), (legend(inst.market), "neutral")],
               footer=f"資料時間 {fmt_time(q.as_of_utc, inst)}・來源 {q.source}・漲跌以還原價計算（已扣除除權息）")
    tw = inst.market == "TW"
    stat_grid([("資料日期", f"{q.session_date:%Y-%m-%d}", "交易所當地日期"),
               ("成交量", compact(q.volume, "張" if tw else "股", 1000 if tw else 1), fmt_volume(q.volume, inst)),
               ("成交金額", compact(q.turnover, "元" if tw else "USD"), "來源未提供，不估算" if q.turnover is None else fmt_money(q.turnover, inst)),
               ("交易時段", f"{inst.info.open_time:%H:%M}–{inst.info.close_time:%H:%M}", inst.timezone)])


def render_price_chart(inst: Instrument, data: pd.DataFrame, basis: str) -> None:
    with card("chart"):
        a, b = st.columns([3, 1], vertical_alignment="center")
        span = a.segmented_control("期間", list(RANGES), default="6M", key="research_span", required=True, label_visibility="collapsed")
        with b.popover("圖表設定", icon=":material/tune:", width="stretch"):
            kind = st.segmented_control("圖形", ["K 線", "走勢線"], default="K 線", key="research_kind", required=True)
            overlays = st.pills("疊加", OVERLAYS, default=["SMA20", "SMA50"], selection_mode="multi", key="research_overlays")
            panels = st.pills("下方指標", PANELS, default=["成交量"], selection_mode="multi", key="research_panels")
            st.toggle("還原權值（除權息調整）", value=True, key="research_adj", help="開啟：用還原價畫圖，除息缺口不會被誤判成下跌。關閉：交易所實際成交價。")
        st.plotly_chart(build_chart(window(data, span), inst.market, kind, list(overlays), list(panels)), width="stretch", theme="streamlit",
                        key=f"price_{inst.symbol}", config={"displayModeBar": False})
        st.caption(f"日線・{basis}・{legend(inst.market)}。目前只有日線資料，沒有 1D 分時圖。")


def render_status(rep: QualityReport, bars, provider, inst: Instrument) -> None:
    """警告直接顯示；一般說明與交叉比對收進「資料狀態」。"""
    notes = []
    for level, text in rep.messages:
        if level in ("warning", "error"):
            getattr(st, level)(text)
        else:
            notes.append(text)
    try:
        cc = provider.cross_check(inst, bars)
        if cc.ok is False:
            st.warning(f"交叉比對：{cc.session_date:%Y-%m-%d} 收盤價與 {cc.other_source} 差異 {cc.diff_pct:.2f}%"
                       f"（本頁 {cc.ours:,.2f}／對方 {cc.theirs:,.2f}），請自行查證。")
        elif cc.ok is True:
            notes.append(f"交叉比對：{cc.session_date:%Y-%m-%d} 收盤價 {cc.ours:,.2f}，與 {cc.other_source}（{cc.theirs:,.2f}）一致。")
        else:
            notes.append(f"交叉比對：{cc.other_source} 目前沒有可比對的同日資料。")
    except ProviderError as e:
        notes.append(f"交叉比對：第二來源暫時無法取得（{e.reason}）。")
    with st.expander("資料狀態、來源與近 20 日數字", icon=":material/verified:"):
        for n in notes + list(bars.notes):
            st.markdown(f"- {n}")
        st.markdown(f"- 抓取時間：{fmt_time(bars.fetched_at, inst)}\n- 時效類別：收盤資料＝已收盤；盤中延遲報價＝尚未收盤（免費來源都不是即時報價）")
        t = bars.frame.tail(20).iloc[::-1]
        st.dataframe(pd.DataFrame({
            "開": t["open"], "高": t["high"], "低": t["low"], "收": t["close"],
            "成交量": [fmt_volume(v, inst) for v in t["volume"]],
            "成交金額": [fmt_money(v, inst).split("（")[0] for v in t["turnover"]],
            "時效": [KIND_BADGE[DataKind(k)] for k in t["kind"]],
            "資料時間": [fmt_time(ts, inst) for ts in t["ts_utc"]],
        }, index=[f"{d:%Y-%m-%d}" for d in t.index]), width="stretch")


def _learn(view: str) -> None:
    st.session_state["learning_view"] = view
    nav.go("learn")


def render_stock(inst: Instrument) -> None:
    row = st.container(horizontal=True)
    row.button("換一檔", on_click=_clear, icon=":material/search:")
    row.button("用這檔學習", on_click=_learn, args=("個股學習（七步驟）",), icon=":material/school:")
    row.button("測驗", on_click=_learn, args=("測驗",), icon=":material/quiz:")
    provider = price_provider(inst)
    try:
        with st.spinner("抓取行情中…"):
            bars = provider.get_daily(inst, date.today() - timedelta(days=HISTORY_DAYS))
    except ProviderError as e:
        log.warning("行情取得失敗 %s：%s", inst.symbol, e)
        page_header(inst.label)
        error_state("行情", e.reason)
        return
    bars, _ = check(bars)
    if bars.empty:
        page_header(inst.label)
        error_state("行情", f"{bars.source} 沒有回傳資料")
        return

    adj_close = (bars.adjusted if bars.adjusted is not None else bars.frame)["close"]
    change = (adj_close.iloc[-1] / adj_close.iloc[-2] - 1) * 100 if len(adj_close) > 1 else None
    amount = float(adj_close.iloc[-1] - adj_close.iloc[-2]) if len(adj_close) > 1 else None
    q = quote_from(bars.frame, inst, bars.source)
    render_hero(q, change, amount)

    use_adj = st.session_state.get("research_adj", True) and bars.adjusted is not None
    data = prepare(bars.adjusted if use_adj else bars.frame)
    render_price_chart(inst, data, "還原價" if use_adj else "原始價" + ("（無法取得還原係數）" if bars.adjusted is None else ""))
    # 品質訊息只針對最近半年（圖表為了算均線會抓更長的歷史）
    cut = bars.frame.index[-1] - pd.Timedelta(days=183)
    recent = replace(bars, frame=bars.frame[bars.frame.index >= cut], adjusted=None if bars.adjusted is None else bars.adjusted[bars.adjusted.index >= cut])
    render_status(check(recent)[1], recent, provider, inst)

    overview_args = (f"{q.price:,.2f} {inst.currency}", change, f"{q.session_date:%Y-%m-%d} {'盤中延遲' if q.kind == DataKind.DELAYED else '收盤'}")
    tabs = {"總覽": lambda: render_overview_card(inst, *overview_args), "技術": lambda: render_technical(inst, data),
            "基本面": lambda: render_fundamentals(inst), "籌碼": lambda: render_flows(inst), "新聞": lambda: render_news_sentiment(inst),
            "AI 研究報告": lambda: render_ai_report(inst), "供應鏈": lambda: render_supply_facet(inst)}
    for tab, render in zip(st.tabs(list(tabs), key=f"facet_{inst.symbol}", on_change="rerun"), tabs.values()):
        if tab.open:      # 只載入打開的分頁
            with tab:
                render()
    disclaimer()


def render_research() -> None:
    # 支援網址參數 ?symbol=TW:2330，可直接分享某一檔的研究頁
    sym = st.query_params.get("symbol")
    if sym and st.session_state.get("research_symbol") != sym:
        st.session_state["research_symbol"] = sym
    selected = st.session_state.get("research_symbol")
    if selected:
        market, _, code = selected.partition(":")
        inst = load_master().get(market, {}).get(code)
        if inst is None:
            st.error(f"代號「{selected}」不在官方代號清單裡。")
            st.button("← 回到搜尋", on_click=_clear)
            return
        render_stock(inst)
    else:
        render_search()
