"""側邊欄：市場狀態與資料抓取時間。狀態只依交易日曆判斷；日曆不可靠時顯示「未知」。"""
from __future__ import annotations

from datetime import date, datetime, timezone

import pandas as pd
import streamlit as st

from core.calendars import tw_trading_days
from core.instruments import load_master
from core.validation import _calendar, is_session, local_now, market_phase
from core.validation import fmt_display_time

_KEY = "_data_at"


def begin() -> None:
    st.session_state[_KEY] = None


def note(ts) -> None:
    """頁面抓到資料時呼叫；記錄這一頁最新的抓取時間。"""
    if ts is None:
        return
    cur = st.session_state.get(_KEY)
    if cur is None or ts > cur:
        st.session_state[_KEY] = ts


def market_status(market: str, now_utc: datetime | None = None) -> tuple[str, str]:
    """(狀態, 說明)。台股的備援日曆已知有缺漏，只有它可用時不猜，回傳未知。"""
    inst = load_master()[market]["2330" if market == "TW" else "AAPL"]
    now = local_now(inst, now_utc)
    today, clock = now.date(), f"當地 {now:%H:%M}"
    if today.weekday() >= 5:
        return "休市", f"週末・{clock}"
    if market == "TW":
        days = tw_trading_days()
        if days is None or not days[0] <= today <= days[1]:
            return "未知", f"交易日曆無法確認・{clock}"
    else:
        _, known = is_session(inst, today)
        if not known:
            return "未知", f"交易日曆無法確認・{clock}"
    phase = market_phase(inst, now_utc)
    if phase == "休市日":
        return "休市", f"交易日曆・{clock}"
    early = _early_close(inst, today)
    if early is not None and phase == "盤中" and now.time() >= early:
        return "已收盤", f"今日提早 {early:%H:%M} 收盤・{clock}"
    return phase, clock + (f"・今日提早 {early:%H:%M} 收盤" if early is not None else "")


def _early_close(inst, d: date):
    """交易日曆登記的提早收盤時間（美股感恩節翌日等）；一般日回傳 None。"""
    cal = _calendar(inst.info.calendar)
    if inst.market != "US" or cal is None:
        return None
    try:
        close = cal.session_close(pd.Timestamp(d)).tz_convert(inst.timezone).time()
    except Exception:  # noqa: BLE001 - 日曆沒有這一天
        return None
    return close if close < inst.info.close_time else None


def render() -> None:
    for market, name in (("TW", "台股"), ("US", "美股")):
        try:
            state, why = market_status(market)
        except Exception:  # noqa: BLE001 - 側邊欄不能影響頁面
            state, why = "未知", "目前無法判斷"
        tone = {"盤中": "green", "未知": "orange"}.get(state, "gray")
        st.markdown(f"**{name}**　:{tone}-badge[{state}]")
        st.caption(why)
    ts = st.session_state.get(_KEY)
    st.caption(f"本頁行情抓取時間：{fmt_display_time(ts)}" if ts is not None else "本頁行情抓取時間：未知（這一頁沒有提供）")
