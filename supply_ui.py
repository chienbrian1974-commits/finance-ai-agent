"""「供應鏈」：選一家公司，看它從上游到下游的公司與股價漲跌。"""
from __future__ import annotations

from collections import Counter

import plotly.graph_objects as go
import streamlit as st

from core import supply_chain as sc
from core.instruments import Instrument
from core.net import ProviderError, log

UP, DOWN, GREY, LINE = "#e34948", "#0ca30c", "#8a8984", "rgba(138,137,132,0.35)"
POPULAR = ("US:TSLA", "US:AAPL", "US:NVDA", "US:AMD", "US:AVGO", "US:QCOM", "TW:2330", "TW:2317", "TW:2303")
PER_COLUMN = 16
OLD_YEARS = 2


def _open(symbol: str) -> None:
    st.session_state["research_symbol"] = symbol
    st.session_state["main_tab"] = "🔎 個股研究"
    st.query_params["symbol"] = symbol


def _focus(key: str) -> None:
    st.session_state["sc_company"] = key
    st.session_state["main_tab"] = "🔗 供應鏈"


def _color(p: sc.Price | None) -> str:
    if p is None or abs(p.change_pct) < 0.005:
        return GREY
    return UP if p.change_pct > 0 else DOWN


def _price_text(c: sc.Company, p: sc.Price | None) -> str:
    if p is None:
        return f":gray[沒有股價（{c.note or '目前無法取得'}）]"
    color = {UP: "red", DOWN: "green", GREY: "gray"}[_color(p)]
    return f"{p.close:,.2f} {c.currency}　:{color}[**{p.change_pct:+.2f}%**]"


def _stamp(p: sc.Price) -> str:
    return f"{p.session:%m/%d}" + ("・🟡 盤中延遲" if p.intraday else "・⚪ 收盤")


def _badge(p: sc.Partner) -> str:
    years = (sc.date.today() - p.latest).days / 365
    old = f"・⏳ {years:.0f} 年前的資料" if years >= OLD_YEARS else ""
    return f"{'📄 公司文件' if p.official else '🗞️ 媒體報導'} {p.latest:%Y-%m}{old}"


def summary(partners: list[sc.Partner], px: dict[str, sc.Price]) -> str:
    v = sorted(px[p.company.key].change_pct for p in partners if p.company.key in px)
    if not v:
        return "沒有可用的股價"
    n = len(v)
    mid = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
    return f"{n} 家有股價：{sum(x > 0 for x in v)} 漲、{sum(x < 0 for x in v)} 跌，漲跌幅中位數 {mid:+.2f}%"


def _rank(partners: list[sc.Partner], px: dict[str, sc.Price]) -> list[sc.Partner]:
    """有股價的在前，其次公司文件優先，再依漲跌幅大小。"""
    def k(p):
        q = px.get(p.company.key)
        return (q is None, not p.official, -abs(q.change_pct) if q else 0)
    return sorted(partners, key=k)


def build_map(key: str, up: list[sc.Partner], down: list[sc.Partner], tier2, px: dict[str, sc.Price]) -> go.Figure:
    """由左到右：上游的上游 → 上游 → 這家公司 → 下游。顏色是最近一個交易日的漲跌。"""
    up_s, down_s = _rank(up, px)[:PER_COLUMN], _rank(down, px)[:PER_COLUMN]
    shown = {p.company.key for p in up_s}
    t2: dict[str, sc.Company] = {}
    links2 = []
    for p, via in tier2:
        if via.key in shown and (p.company.key in t2 or len(t2) < PER_COLUMN):
            t2[p.company.key] = p.company
            links2.append((p.company.key, via.key))
    cols = [("上游的上游", list(t2.values())), ("上游（供應商）", [p.company for p in up_s]), ("", [sc.companies()[key]]),
            ("下游（客戶）", [p.company for p in down_s])]
    cols = [c for c in cols if c[1]]
    rows = max(len(c[1]) for c in cols)
    pos: dict[tuple[str, str], tuple[float, float]] = {}
    fig = go.Figure()
    for x, (title, cs) in enumerate(cols):
        for i, c in enumerate(cs):
            pos[(title, c.key)] = (x, -(i + 0.5) * rows / len(cs))
    links = [(("上游的上游", a), ("上游（供應商）", b)) for a, b in links2]
    links += [(("上游（供應商）", p.company.key), ("", key)) for p in up_s] + [(("", key), ("下游（客戶）", p.company.key)) for p in down_s]
    for a, b in links:
        (x0, y0), (x1, y1) = pos[a], pos[b]
        fig.add_shape(type="path", path=f"M {x0},{y0} C {x0 + .5},{y0} {x1 - .5},{y1} {x1},{y1}", line=dict(color=LINE, width=1.5), layer="below")
    items = {("上游（供應商）", p.company.key): p.role for p in up_s} | {("下游（客戶）", p.company.key): p.role for p in down_s}
    four = len(cols) > 3                       # 四欄時縮小，手機寬度才不會互相蓋住
    room = 9 if four else 12
    xs, ys, text, color, hover = [], [], [], [], []
    for (title, k), (x, y) in pos.items():
        c, p = sc.companies()[k], px.get(k)
        tail = c.name.split(" ")[-1]
        name = c.name if len(c.name) <= room else tail if not tail.isascii() else c.name[:room + 1]
        xs.append(x), ys.append(y), color.append(_color(p))
        text.append(f"{name}<br>{f'<b>{p.change_pct:+.2f}%</b>' if p else '無股價'}")
        hover.append(f"{c.label}<br>{items.get((title, k), '')}" + (f"<br>{p.close:,.2f} {c.currency}（{p.session}）" if p else ""))
    for x, y, t, col, h in zip(xs, ys, text, color, hover):
        fig.add_annotation(x=x, y=y, text=t, showarrow=False, bgcolor=col, font=dict(color="white", size=10 if four else 12), borderpad=3, width=74 if four else 104,
                           hovertext=h)
    for x, (title, _) in enumerate(cols):
        fig.add_annotation(x=x, y=0.45, text=f"<b>{title or '這家公司'}</b>", showarrow=False, font=dict(size=13))
    # 標註不算在座標範圍內，放一組透明的點撐開
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", marker=dict(opacity=0), hoverinfo="skip", showlegend=False))
    fig.update_xaxes(visible=False, range=[-0.5, len(cols) - 0.5], fixedrange=True)
    fig.update_yaxes(visible=False, range=[-rows, 0.8], fixedrange=True)
    fig.update_layout(height=max(260, 46 * rows + 70), margin=dict(l=0, r=0, t=5, b=5))
    return fig


def _cards(partners: list[sc.Partner], px: dict[str, sc.Price], where: str, here: str) -> None:
    for start in range(0, len(partners), 3):
        for col, p in zip(st.columns(3), partners[start:start + 3]):
            c, q = p.company, px.get(p.company.key)
            with col.container(border=True):
                st.markdown(f"**{c.label}**　:gray[{sc.MARKET_NAME[c.market]}]")
                st.markdown(_price_text(c, q))
                st.markdown(f"內容：{p.role}" if p.items else ":gray[出處沒有說明供應的品項]")
                st.caption(_badge(p) + (f"　｜　{_stamp(q)}" if q else ""))
                a, b = st.columns(2)
                if c.instrument:
                    a.button("研究 →", key=f"sc_r_{here}_{where}_{c.key}", on_click=_open, args=(c.instrument.symbol,), width="stretch")
                if sc.upstream(c.key) or len(sc.downstream(c.key)) > 1:
                    b.button("看它的鏈", key=f"sc_f_{here}_{where}_{c.key}", on_click=_focus, args=(c.key,), width="stretch")


def _chain(key: str, here: str) -> None:
    me = sc.companies()[key]
    up, down, tier2 = sc.upstream(key), sc.downstream(key), sc.second_tier(key)
    keys = [key] + [p.company.key for p in up + down] + [p.company.key for p, _ in tier2]
    px: dict[str, sc.Price] = {}
    try:
        with st.spinner(f"抓取 {len(set(keys))} 家公司的股價中…"):
            px = sc.prices(keys)
    except ProviderError as e:
        log.warning("供應鏈報價失敗：%s", e)
        st.warning(f"⛔ 股價目前無法取得：{e.reason}。下面仍列出公司關係，不會用其他數字代替。")
    mine = px.get(key)
    st.markdown(f"### {me.label}　{_price_text(me, mine)}")
    if mine:
        st.caption(_stamp(mine) + "　｜　紅＝上漲、綠＝下跌、灰＝平盤或沒有股價　｜　來源：Yahoo Finance，漲跌幅已扣除除權息")
    c1, c2 = st.columns(2)
    c1.markdown(f"**⬆️ 上游 {len(up)} 家**　{summary(up, px)}" if up else "**⬆️ 上游**　目前沒有收錄到有出處的供應商")
    c2.markdown(f"**⬇️ 下游 {len(down)} 家**　{summary(down, px)}" if down else "**⬇️ 下游**　目前沒有收錄到有出處的客戶")
    st.plotly_chart(build_map(key, up, down, tier2, px), width="stretch", theme="streamlit", key=f"sc_map_{here}",
                    config={"displayModeBar": False})
    extra = max(0, len(up) - PER_COLUMN) + max(0, len(down) - PER_COLUMN)
    st.caption("由左到右是上游到下游，數字是各市場最近一個交易日的漲跌幅（各國交易日不同，不一定是同一天）。滑過方塊可看供應內容。"
               + (f"圖上每欄最多 {PER_COLUMN} 家，其餘 {extra} 家列在下方。" if extra else ""))
    views = {f"⬆️ 上游（{len(up)}）": (up, "up"), f"⬇️ 下游（{len(down)}）": (down, "down")}
    views = {k: v for k, v in views.items() if v[0]}
    if views:
        pick = st.radio("列出", list(views), horizontal=True, key=f"sc_view_{here}_{key}")
        partners, where = views[pick]
        markets = Counter(sc.MARKET_NAME[p.company.market] or "其他" for p in partners)
        if len(markets) > 1 and len(partners) > 6:
            m = st.radio("市場", ["全部", *markets], horizontal=True, key=f"sc_mk_{here}_{key}_{where}",
                         format_func=lambda x: x if x == "全部" else f"{x}（{markets[x]}）")
            partners = [p for p in partners if m == "全部" or (sc.MARKET_NAME[p.company.market] or "其他") == m]
        _cards(_rank(partners, px), px, where, here)
    if tier2:
        with st.expander(f"上游的上游（{len({p.company.key for p, _ in tier2})} 家）"):
            for p, via in tier2:
                st.markdown(f"- {p.company.label} → {via.label}：{p.role}　{_price_text(p.company, px.get(p.company.key))}")
            st.caption("代表這些公司供應「上游公司」，不代表它們的產品一定用在這家公司身上。")
    with st.expander("出處與限制"):
        srcs = {s.id: s for p in up + down for s in p.sources} | {s.id: s for p, _ in tier2 for s in p.sources}
        for s in sorted(srcs.values(), key=lambda s: s.date, reverse=True):
            st.markdown(f"- {'📄' if s.official else '🗞️'} {s.date:%Y-%m-%d}　[{s.title}]({s.url})")
        st.markdown("- 名單**不完整**：多數公司不公開供應商，這裡只收錄公司文件或媒體明確寫到的。沒列出不代表沒有關係。\n"
                    "- 📄 公司文件是公司自己揭露的；🗞️ 媒體報導沒有經過公司證實，⏳ 標記的可能已經改變。\n"
                    "- 有供應關係**不代表股價會一起漲跌**：要看這筆生意占該公司營收多少。\n"
                    "- 想看台灣各產業的上中下游分布，可以到 [櫃買中心產業價值鏈資訊平台](https://ic.tpex.org.tw/)（外部網站；那是產業位置，不是供應關係）。")


def render_supply_chain() -> None:
    st.header("🔗 供應鏈")
    st.caption("選一家公司，看它的上游供應商到下游客戶，以及各公司的股價漲跌。每一條關係都有出處，不是 AI 推測。")
    cs = sc.companies()
    options = [k for k in POPULAR] + sorted((k for k in cs if k not in POPULAR and not k.startswith("X:")), key=lambda k: cs[k].label)
    if st.session_state.get("sc_company") not in options:
        last = st.session_state.get("sc_last")      # 切到別的分頁時元件狀態會被清掉，記住上次選的公司
        st.session_state["sc_company"] = last if last in options else options[0]
    quick = st.columns(5)
    for i, k in enumerate(POPULAR[:5]):
        quick[i].button(cs[k].name, key=f"sc_q_{k}", on_click=_focus, args=(k,), width="stretch",
                        type="primary" if st.session_state["sc_company"] == k else "secondary")
    key = st.selectbox(f"或從收錄的 {len(options)} 家公司中選擇（可輸入代號或名稱）", options, key="sc_company",
                       format_func=lambda k: f"{cs[k].label}（上游 {len(sc.upstream(k))}・下游 {len(sc.downstream(k))}）")
    st.session_state["sc_last"] = key
    _chain(key, "tab")
    st.caption("僅供學習與研究，不構成投資建議。")


def render_supply_facet(inst: Instrument) -> None:
    st.subheader("🔗 供應鏈")
    key = sc.resolve(inst.symbol)
    if key is None:
        st.info(f"目前沒有收錄 {inst.label} 有出處的供應鏈關係。沒有收錄不代表沒有，只是還沒找到可查證的來源。")
        return
    _chain(key, "facet")
