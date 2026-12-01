"""個股研究頁最上面的「總覽」：一眼看完各面向，並可下載體檢圖。"""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from core import overview as ov
from core.instruments import Instrument
from core.report_image import COLOR, FontMissing, font_file, render_png
from deep_ui import _md
from design.components import card

ICON = {ov.PLUS: ":blue-badge[支持]", ov.MINUS: ":orange-badge[留意]", ov.NOTE: ":gray-badge[參考]"}
NAME = {ov.PLUS: "支持的訊號", ov.MINUS: "要留意的訊號", ov.NOTE: "參考資訊"}
ORDER = {ov.PLUS: 0, ov.MINUS: 1, ov.NOTE: 2}


def build_bars(o: ov.Overview) -> go.Figure:
    names = [f.name for f in o.facets][::-1]
    fig = go.Figure()
    for kind in (ov.PLUS, ov.MINUS, ov.NOTE):
        counts = [len(f.of(kind)) for f in o.facets][::-1]
        hover = ["<br>".join(s.text for s in f.of(kind)).replace("<br><br>", "") for f in o.facets][::-1]
        fig.add_trace(go.Bar(y=names, x=counts, name=NAME[kind], orientation="h", marker_color=COLOR[kind],
                             text=[c or "" for c in counts], textposition="inside", insidetextanchor="middle",
                             hovertext=hover if kind != ov.NOTE else None, hoverinfo="text+name" if kind != ov.NOTE else "x+name"))
    fig.update_layout(barmode="stack", height=270, margin=dict(l=10, r=10, t=40, b=10), bargap=0.35,
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, traceorder="normal"))
    fig.update_xaxes(visible=False)
    return fig


def render_overview_card(inst: Instrument, price: str, change: float | None, price_note: str) -> None:
    st.subheader("總覽：這檔股票現在的樣子")
    with st.spinner("整理技術面、財報、法人、新聞與大盤…（第一次約需 10～30 秒）"):
        o = ov.load(inst)
    with card("overview-story"):
        for line in o.story:
            st.markdown(line.replace("\U0001f4a1 ", ""))
    st.plotly_chart(build_bars(o), width="stretch", theme="streamlit", key=f"ov_bars_{inst.symbol}", config={"displayModeBar": False})
    for f in o.facets:
        counts = "、".join(f"{n} {len(f.of(k))}" for k, n in ((ov.PLUS, "支持"), (ov.MINUS, "留意"), (ov.NOTE, "參考")) if f.of(k))
        with st.expander(f"**{f.name}**　{f.tone}" + (f"（{counts}）" if counts else "")):
            if f.error:
                st.markdown(f.error if f.tone == "不適用" else f"無法取得：{f.error}")
            for s in sorted(f.signals, key=lambda s: ORDER[s.kind]):
                st.markdown(f"{ICON[s.kind]} {_md(s.text)}" + (f"　:gray[{s.as_of}]" if s.as_of else ""))
            st.caption(f"接著研究：{f.ask}")
    st.caption("訊號依固定規則由公開資料產生，只描述現況，不預測股價，也不是買賣建議。"
               "「偏正面／要留意」是指其中一種訊號至少是另一種的兩倍；各面向重要性不同，不能直接比數量。")
    note = st.text_area("我的看法（選填，會印在圖上；不會儲存）", key=f"ov_note_{inst.symbol}", max_chars=400,
                        placeholder="例如：我想研究它是因為…；我最擔心的是…；如果發生…我就要重新評估")
    if font_file() is None:
        st.caption("伺服器還沒有中文字型，暫時無法產生圖片；上面的總覽內容不受影響。")
        return
    try:
        png = render_png(o, price, change, price_note, note)
    except (FontMissing, OSError) as e:
        st.caption(f"圖片產生失敗：{e}")
        return
    with st.expander("預覽體檢圖"):
        st.image(png, width="stretch")
    st.download_button("下載個股綜合體檢圖（PNG）", png, f"{inst.code}_體檢圖_{o.made_at:%Y%m%d}.png", "image/png", type="primary", icon=":material/download:")
