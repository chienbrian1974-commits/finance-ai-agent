"""「今日焦點股」分頁：依公開條件篩選，並附上同一條件的歷史檢驗。不是投資建議。"""
from __future__ import annotations

import streamlit as st

from core.net import ProviderError
from core.screener import HOLD, MAX_PICKS, STRATEGIES, Pick, ScreenResult, screen


def _open(symbol: str) -> None:
    st.session_state["research_symbol"] = symbol
    st.session_state["main_tab"] = "🔎 個股研究"
    st.query_params["symbol"] = symbol


def _pick(p: Pick, key: str) -> None:
    i = p.instrument
    with st.container(border=True):
        a, b, c = st.columns([2, 4.5, 1.2])
        a.markdown(f"**{i.code} {i.company_name}**")
        color = "red" if p.change_pct > 0 else "green" if p.change_pct < 0 else "gray"   # 台股慣例：紅漲綠跌
        a.markdown(f"{p.close:,.2f} {i.currency}　:{color}[{p.change_pct:+.2f}%]")
        if p.turnover is not None:
            a.caption(f"成交金額 {p.turnover / 1e8:,.1f} 億元")
        b.markdown("✅ " + "　·　".join(p.reasons))
        b.markdown("⚠️ " + "　·　".join(p.cautions) if p.cautions else ":gray[沒有觸發自動檢查的風險項目（不代表沒有風險）]")
        c.button("研究 →", key=f"focus_{key}_{i.symbol}", on_click=_open, args=(i.symbol,), width="stretch")


def _strategy(res: ScreenResult, key: str) -> None:
    s, n = STRATEGIES[key], res.matched[key]
    st.subheader(s.name)
    st.markdown(f"**條件**：{s.rules}")
    h = res.history.get(key)
    if h is not None:
        st.markdown(f"**這個條件過去有用嗎？** {h.verdict}。約 2 年內出現 {h.n:,} 次，之後 {HOLD} 個交易日上漲比例 {h.up_ratio:.0f}%、"
                    f"報酬中位數 {h.median:+.2f}%；同一批股票任意一天則是 {h.base_up:.0f}%、{h.base_median:+.2f}%。")
    else:
        st.markdown("**這個條件過去有用嗎？** 沒有歷史評價資料，無法檢驗。")
    st.caption(f"要留意：{s.watch}")
    if not n:
        st.info("最近一個交易日沒有股票符合這組條件。")
        return
    if n > res.pool * 0.4:
        st.warning(f"{res.pool} 檔中有 {n} 檔符合，多半是大盤整體的走勢造成，這次篩選的參考價值低。")
    if n > MAX_PICKS:
        st.caption(f"共 {n} 檔符合，列出成交金額最大的 {MAX_PICKS} 檔。")
    for p in res.picks[key]:
        _pick(p, key)


def render_focus() -> None:
    st.header("⭐ 今日焦點股")
    st.warning("這是**依固定條件篩選**的名單，不是推薦或買賣建議，也沒有考慮你的財務狀況與風險承受度。"
               "請把它當成研究的起點，點「研究 →」看完整資料後自己判斷。")
    market = {"台股": "TW", "美股": "US"}[st.radio("市場", ["台股", "美股"], horizontal=True, key="focus_market")]
    try:
        with st.spinner("篩選中，第一次約需 30～60 秒…"):
            res = screen(market)
    except ProviderError as e:
        st.error(f"⛔ 目前無法產生名單：{e.reason}。資料不完整時不會列出股票。")
        return
    st.caption(f"依 {res.session:%Y-%m-%d} 的收盤資料篩選，共檢查 {res.pool} 檔　｜　" + "　".join(res.notes))
    keys = [k for k in res.picks if k in STRATEGIES]
    pick = st.radio("條件", keys, horizontal=True, key=f"focus_strategy_{market}",
                    format_func=lambda k: f"{STRATEGIES[k].name}（{res.matched[k]}）")
    _strategy(res, pick)
    with st.expander("名單怎麼來的、有哪些限制"):
        st.markdown("- 條件只用當天以前的資料；歷史檢驗與今日篩選用同一段程式，以隔日收盤進場計算，未扣手續費與稅。\n"
                    "- **歷史檢驗偏樂觀**：股票池是用「現在」的熱門或大型股，過去表現差而退場的公司不在裡面。比較的基準也有同樣的偏差，"
                    "所以重點看條件與基準的差距，不要看絕對數字。\n"
                    "- 很多股票會在同一天一起符合條件，實際獨立的樣本比次數少得多。\n"
                    "- 還沒納入營收、財報趨勢、三大法人與新聞。")
        for why, names in res.excluded.items():
            if names:
                st.markdown(f"- 已排除（{why}，{len(names)} 檔）：{'、'.join(names)}")
        st.caption("來源：" + ("證交所、櫃買中心（收盤、評價、注意／處置股）、Yahoo Finance（歷史價格）" if market == "TW"
                             else "Yahoo Finance（歷史價格）、SEC（公司清單）"))
