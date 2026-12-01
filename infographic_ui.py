"""個股研究頁的「財報圖卡」：產生可下載、可分享的直式圖。"""
from __future__ import annotations

import streamlit as st

from core import bundle, infographic
from core.instruments import Instrument
from core.net import ProviderError, log
from core.report_image import FontMissing


def _outlook(inst: Instrument) -> infographic.Outlook | None:
    with st.expander("加上「公司展望」（選填，自己輸入）"):
        st.caption("法說會的財測沒有免費而且可自動讀取的來源，所以不會自動產生。你可以照公司公告輸入；圖上會標明「使用者輸入，系統未查證」。不會儲存。")
        rows = []
        for n, (a, b) in enumerate((("營收", "例如：US$52.3 – 54.3 billion"), ("毛利率", "例如：65 – 67%"), ("營業利益率", "例如：56.5 – 58.5%"))):
            c1, c2 = st.columns([1, 2])
            rows.append((c1.text_input("項目", a, key=f"ig_k_{inst.symbol}_{n}", max_chars=20, label_visibility="collapsed"),
                         c2.text_input("內容", key=f"ig_v_{inst.symbol}_{n}", max_chars=60, placeholder=b, label_visibility="collapsed")))
        src = st.text_input("出處（必填）", key=f"ig_src_{inst.symbol}", max_chars=70, placeholder="例如：公司 2026/10/15 法人說明會資料")
        o = infographic.Outlook(rows, src)
        if any(v.strip() for _, v in rows) and not src.strip():
            st.warning("請填出處，沒有出處的展望不會放到圖上。")
        return o if o.valid else None


def render_infographic(inst: Instrument) -> None:
    st.subheader("🖼️ 財報圖卡")
    st.caption("用最新一期財報自動畫成一張圖，可以下載分享。數字都來自財報資料，長條長度依數字計算；插圖為程式繪製的示意圖。")
    if inst.asset_type != "stock":
        st.info(f"{inst.asset_label}沒有公司財報，不能產生財報圖卡。")
        return
    try:
        with st.spinner("整理財報並繪圖中…"):
            b = bundle.load(inst)
            card = infographic.build(b)
            png = infographic.render(card, _outlook(inst))
    except ProviderError as e:
        st.info(f"⛔ 無法產生圖卡：{e.reason}")
        return
    except (FontMissing, OSError) as e:
        log.warning("圖卡繪製失敗 %s：%s", inst.symbol, e)
        st.info(f"⛔ 圖卡繪製失敗：{e}")
        return
    st.image(png, width="stretch")
    st.download_button("⬇️ 下載財報圖卡（PNG）", png, f"{inst.code}_{card.now.label.replace(' ', '')}_財報圖卡.png", "image/png", type="primary",
                       key=f"ig_dl_{inst.symbol}")
