"""全站 CSS。顏色交給 .streamlit/config.toml，這裡只管間距、卡片與手機版。

只針對自己命名的容器（st-key-tp-*）與少數穩定的 data-testid，減少 Streamlit 升級時失效的機會；
就算失效，畫面只是少了裝飾，功能不受影響。
"""
from __future__ import annotations

import streamlit as st

CSS = """
<style>
[data-testid="stMainBlockContainer"]{max-width:1240px;padding:2.5rem 2rem 3rem}
[data-testid="stMetric"]{background:var(--tp-card);border:1px solid var(--tp-line);border-radius:14px;padding:14px 16px}
[data-testid="stMetricValue"],[data-testid="stMetricValue"] *{white-space:normal!important;overflow:visible!important;text-overflow:clip!important}
[class*="st-key-tp-card"]{background:var(--tp-card);border:1px solid var(--tp-line);border-radius:14px;padding:18px 20px}
[class*="st-key-tp-hero"]{border-radius:16px;padding:20px 22px;background:var(--tp-card);border:1px solid var(--tp-line)}
:root{--tp-card:rgba(255,255,255,1);--tp-line:rgba(128,140,160,.26)}
@media (max-width:640px){
 [data-testid="stMainBlockContainer"]{padding:3.2rem 1rem 2rem}
 [class*="st-key-tp-card"],[class*="st-key-tp-hero"]{padding:14px}
 [data-testid="stMain"] button[kind]{min-height:44px}
 [data-testid="stMain"] [data-testid="stRadio"] label{padding-top:6px;padding-bottom:6px}
 h1{font-size:1.5rem!important} h2{font-size:1.25rem!important} h3{font-size:1.1rem!important}
}
</style>
"""
DARK = "<style>:root{--tp-card:#1a2436!important}</style>"


def apply() -> None:
    """每一頁執行一次。深色模式由 Streamlit 的主題決定。"""
    st.html(CSS)
    if getattr(st.context.theme, "type", None) == "dark":
        st.html(DARK)
