"""個股研究頁最上面的「總覽」：一眼看完各面向，並可下載體檢圖。"""
from __future__ import annotations

import re

import streamlit as st

from core import overview as ov
from core.instruments import Instrument
from core.report_image import FontMissing, font_file, render_png
from deep_ui import _md
from design.components import card

STATE = {"偏正面": ("好", "green", "目前大多是好的訊號"), "要留意": ("小心", "orange", "目前大多是要小心的訊號"), "好壞參半": ("有好有壞", "gray", "好壞訊號差不多"),
         "只有參考資訊": ("只供參考", "gray", "這裡不判斷好壞"), "無法取得": ("拿不到資料", "gray", ""), "不適用": ("不適用", "gray", "")}
NAME = {"技術面": "股價走勢", "財報與評價": "公司獲利", "法人與持股": "大戶買賣", "新聞": "最近消息", "大盤環境": "整體市場"}
# 把訊號翻成白話；比對開頭或關鍵字，沒有對應就只顯示原文
PLAIN = ((r"^均線多頭排列", "短、中、長期平均成本一路墊高，近期走勢偏強"), (r"^均線空頭排列", "短期平均低於長期平均，近期走勢偏弱"),
         (r"^收盤比季線 \+", "股價比近三個月的平均成本高"), (r"^收盤比季線 -", "股價比近三個月的平均成本低"),
         (r"^MACD 柱狀體 \+", "短期動能正在轉強"), (r"^MACD 柱狀體 -", "短期動能偏弱"), (r"^RSI", "短線熱度：太高是過熱，太低是過冷"),
         (r"：上升趨勢", "高點和低點一路墊高"), (r"：下降趨勢", "高點和低點一路降低"), (r"^週線判斷：偏多", "幾週的方向往上"), (r"^週線判斷：偏空", "幾週的方向往下"),
         (r"^月線判斷：偏多", "幾個月的方向往上"), (r"^月線判斷：偏空", "幾個月的方向往下"),
         (r"^月營收年增 \+", "最近一個月比去年同月賣得多"), (r"^月營收年增 -", "最近一個月比去年同月賣得少"), (r"^財報營收年增 \+", "收入比去年同期多"), (r"^財報營收年增 -", "收入比去年同期少"),
         (r"^每股盈餘年增 \+", "每一股賺的錢比去年多"), (r"^每股盈餘年增 -", "每一股賺的錢比去年少"), (r"^毛利率", "賣東西扣掉成本後，剩下的比例"),
         (r"^股東權益報酬率", "用股東的錢賺錢的效率"), (r"^自由現金流 -", "現金流出大於流入，要看是不是在擴廠"), (r"^自由現金流", "扣掉投資後還有現金剩下"),
         (r"^流動比率", "短期要還的錢還不還得出來"), (r"^本益比在近 5 年", "和自己的過去比，現在貴還是便宜"), (r"^本益比", "用幾倍的獲利在買這家公司"),
         (r"買賣超 \+", "買的比賣的多"), (r"買賣超 -", "賣的比買的多"), (r"^融券（放空）較上期 \+", "看跌的人變多"), (r"^融券（放空）較上期 -", "看跌的人變少"),
         (r"高於月線", "大盤比近一個月的平均高"), (r"低於月線", "大盤比近一個月的平均低"), (r"高於季線", "大盤比近三個月的平均高"), (r"低於季線", "大盤比近三個月的平均低"))


# 同一個數字，好與不好的說法不同
BY_KIND = {("毛利率", ov.PLUS): "賣東西的利潤比去年高", ("毛利率", ov.MINUS): "賣東西的利潤比去年低", ("股東權益報酬率", ov.PLUS): "用股東的錢賺錢的效率高",
           ("股東權益報酬率", ov.MINUS): "用股東的錢賺錢的效率低", ("本益比在近 5 年", ov.PLUS): "和自己的過去比，現在偏便宜", ("本益比在近 5 年", ov.MINUS): "和自己的過去比，現在偏貴",
           ("RSI", ov.MINUS): "短線漲得太快，偏熱", ("流動比率", ov.MINUS): "一年內要還的錢比手上可動用的多",
           ("近 90 天內部人公開市場買進", ov.PLUS): "公司主管自己掏錢買進股票"}


def plain(text: str, kind: str = "") -> str:
    for (head, k), words in BY_KIND.items():
        if k == kind and text.startswith(head):
            return words
    if "買賣超" in text:
        return text.split("近")[0] + ("買的比賣的多" if "+" in text else "賣的比買的多")
    return next((p for rx, p in PLAIN if re.search(rx, text)), "")


def headline(o: ov.Overview) -> str:
    """一段白話總結：哪些面向好、哪些要小心、哪些不知道；不下結論。"""
    tone = {f.name: f.tone for f in o.facets}
    say = lambda kinds: [NAME[n] for n, t in tone.items() if t in kinds]   # noqa: E731
    parts = []
    if good := say({"偏正面"}):
        parts.append(f"**{'、'.join(good)}** 目前狀況好")
    if bad := say({"要留意"}):
        parts.append(f"**{'、'.join(bad)}** 要小心")
    if mix := say({"好壞參半"}):
        parts.append(f"**{'、'.join(mix)}** 有好有壞")
    text = "；".join(parts) + "。" if parts else "目前沒有足夠的訊號可以整理。"
    if miss := say({"無法取得"}):
        text += f"（{'、'.join(miss)}的資料拿不到，判斷要更保守）"
    if good and bad:
        text += "\n\n兩邊**不一致**：先弄清楚是哪一邊的資訊比較新、比較重要。"
    return text


def _list(o: ov.Overview, kind: str, empty: str) -> None:
    if not any(f.of(kind) for f in o.facets):
        st.caption(empty)
    for f in o.facets:
        if f.of(kind):
            st.markdown(f"**{NAME[f.name]}**\n" + "\n".join(
                f"- {plain(s.text, kind) or _md(s.text)}" + (f"　:gray[{_md(s.text)}]" if plain(s.text, kind) else "") for s in f.of(kind)))


def render_overview_card(inst: Instrument, price: str, change: float | None, price_note: str) -> None:
    st.subheader("總覽：這檔股票現在的樣子")
    with st.spinner("整理技術面、財報、法人、新聞與大盤…（第一次約需 10～30 秒）"):
        o = ov.load(inst)
    with card("overview-story"):
        st.markdown(headline(o))
    a, b = st.columns(2)
    with a, card("overview-good"):
        st.markdown("#### :material/thumb_up: 好的地方")
        _list(o, ov.PLUS, "目前沒有觸發好的訊號。")
    with b, card("overview-bad"):
        st.markdown("#### :material/warning: 要小心的地方")
        _list(o, ov.MINUS, "自動規則沒有觸發要小心的訊號；不代表沒有風險。")
    st.markdown("#### 五個角度分開看")
    for f in o.facets:
        word, color, why = STATE.get(f.tone, (f.tone, "gray", ""))
        p, m = len(f.of(ov.PLUS)), len(f.of(ov.MINUS))
        with st.expander(f"**{NAME[f.name]}**　:{color}-badge[{word}]" + (f"　{p} 個好、{m} 個要小心" if p or m else "")):
            if f.error:
                st.markdown(f.error if f.tone == "不適用" else f"無法取得：{f.error}")
            elif why:
                st.caption(why)
            for s in f.signals:
                tag = {ov.PLUS: "好", ov.MINUS: "小心", ov.NOTE: "參考"}[s.kind]
                mean = plain(s.text, s.kind)
                st.markdown(f"- 〔{tag}〕{_md(s.text)}" + (f"　:gray[→ {mean}]" if mean else "") + (f"　:gray[{s.as_of}]" if s.as_of else ""))
            st.caption(f"接著研究：{f.ask}")
    st.caption("訊號依固定規則由公開資料產生，只描述現況，不預測股價，也不是買賣建議。"
               "「好／小心」是指其中一種訊號至少是另一種的兩倍；各角度重要性不同，不能直接比數量。看不懂的詞可以到投資學習中心的「名詞解釋」查。")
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
