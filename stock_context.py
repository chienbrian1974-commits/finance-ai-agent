"""AI 研究中心與投資學習中心共用：目前研究的是哪一檔股票、最新價格摘要。"""
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from core.instruments import Instrument, load_master
from core.net import ProviderError, log
from core.providers.base import DataKind
from core.providers.registry import price_provider
from core.quality import check
from design import status
from design.components import empty_state
from ui import pick_instrument


def selected() -> Instrument | None:
    sym = st.session_state.get("research_symbol") or ""
    market, _, code = sym.partition(":")
    return load_master().get(market, {}).get(code)


def choose(key: str) -> Instrument | None:
    """選股列：預設是個股研究正在看的那一檔，換股後其他頁面也跟著換。"""
    cur = selected()
    raw = st.text_input("股票代號或公司名稱", value=cur.code if cur else "", key=f"pick_{key}_{cur.symbol if cur else ''}",
                        placeholder="例如：2330、台積電、TSLA")
    if not raw.strip():
        empty_state("先選一檔股票", "輸入代號或公司名稱，或從「個股研究」選好再回來。")
        return None
    if cur is not None and raw.strip().upper() == cur.code.upper():
        inst = cur
    else:
        inst = pick_instrument(raw, f"pick_{key}")
    if inst is None:
        return None
    if not inst.verified:
        st.info("這個代號不在官方代號清單，無法進行完整研究。")
        return None
    if cur is None or inst.symbol != cur.symbol:
        st.session_state["research_symbol"] = inst.symbol
        st.rerun()
    st.markdown(f"#### {inst.code} {inst.company_name}")
    st.caption(f"{'台股' if inst.market == 'TW' else '美股'}・{inst.exchange_label}・{inst.asset_label}")
    return inst


def price_args(inst: Instrument) -> tuple[str, float | None, str] | None:
    """總覽與體檢圖需要的（價格、漲跌幅、日期說明）。算法與個股研究頁相同：價格用原始價、漲跌用還原價。"""
    try:
        bars, _ = check(price_provider(inst).get_daily(inst, date.today() - timedelta(days=183)))
    except ProviderError as e:
        log.warning("行情取得失敗 %s：%s", inst.symbol, e)
        return None
    if bars.empty:
        return None
    status.note(bars.fetched_at)
    adj = (bars.adjusted if bars.adjusted is not None else bars.frame)["close"]
    chg = (adj.iloc[-1] / adj.iloc[-2] - 1) * 100 if len(adj) > 1 else None
    last = bars.frame.iloc[-1]
    note = "盤中延遲" if DataKind(last["kind"]) == DataKind.DELAYED else "收盤"
    return f"{last['close']:,.2f} {inst.currency}", chg, f"{bars.frame.index[-1]:%Y-%m-%d} {note}"
