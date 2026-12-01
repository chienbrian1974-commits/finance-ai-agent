"""全站 CSS。顏色交給 .streamlit/config.toml，這裡只管間距、卡片與手機版。

只針對自己命名的容器（st-key-tp-*）與少數穩定的 data-testid，減少 Streamlit 升級時失效的機會；
就算失效，畫面只是少了裝飾，功能不受影響。
"""
from __future__ import annotations

import streamlit as st

CSS = """
<style>
[data-testid="stMainBlockContainer"]{max-width:1240px;padding:4rem 2rem 3rem}
[data-testid="stMetric"]{background:var(--tp-card);border:1px solid var(--tp-line);border-radius:14px;padding:14px 16px}
[data-testid="stMetricValue"],[data-testid="stMetricValue"] *{white-space:normal!important;overflow:visible!important;text-overflow:clip!important}
[class*="st-key-tp-card"]{background:var(--tp-card);border:1px solid var(--tp-line);border-radius:14px;padding:18px 20px}
[class*="st-key-tp-hero"]{border-radius:16px;padding:20px 22px;background:var(--tp-card);border:1px solid var(--tp-line)}
:root{--tp-card:rgba(255,255,255,1);--tp-line:rgba(128,140,160,.26)}
[class*="st-key-tp-card"] [data-testid="stMetric"]{background:transparent;border:0;padding:0}
[class*="st-key-tp-row"]{border-bottom:1px solid var(--tp-line);padding:6px 0 8px}
[class*="st-key-tp-row"]:last-of-type{border-bottom:0}
.tp-hero,.tp-stat{background:var(--tp-card);border:1px solid var(--tp-line);border-radius:16px}
.tp-hero{padding:20px 22px}
.tp-hero-top{display:flex;justify-content:space-between;gap:20px;flex-wrap:wrap}
.tp-code{font-size:1.7rem;font-weight:700;line-height:1.15}
.tp-name{font-size:1.02rem;font-weight:600;margin-top:2px}
.tp-hero-price{text-align:right}
.tp-price{font-size:2.1rem;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
.tp-cur{font-size:.85rem;opacity:.7}
.tp-change{font-size:1.1rem;font-weight:600;font-variant-numeric:tabular-nums}
.tp-muted{font-size:.84rem;opacity:.72;margin-top:4px;line-height:1.5}
.tp-foot{margin-top:10px}
.tp-pills{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.tp-pill{font-size:.78rem;padding:3px 10px;border-radius:99px;border:1px solid var(--tp-line);white-space:nowrap}
.tp-ok{background:rgba(11,143,77,.12)}.tp-warn{background:rgba(237,161,0,.16)}.tp-info{background:rgba(42,120,214,.13)}
.tp-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.tp-stat{padding:12px 14px;border-radius:14px;min-width:0}
.tp-stat-l{font-size:.8rem;opacity:.72}
.tp-stat-v{font-size:1.2rem;font-weight:650;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.tp-delta{font-size:.88rem;font-weight:600;font-variant-numeric:tabular-nums}
.tp-stat-n{font-size:.76rem;opacity:.65;line-height:1.4}
@media (max-width:640px){
 .tp-hero{padding:16px}.tp-hero-price{text-align:left;width:100%}.tp-code{font-size:1.4rem}.tp-price{font-size:1.8rem}
 .tp-stats{grid-template-columns:1fr 1fr;gap:10px}.tp-stat{padding:10px 12px}.tp-stat-v{font-size:1.05rem}
 [data-testid="stMainBlockContainer"]{padding:4.5rem 1rem 2rem}
 [class*="st-key-tp-card"],[class*="st-key-tp-hero"]{padding:14px}
 [data-testid="stMain"] button[kind]{min-height:44px}
 [data-testid="stMain"] [data-testid="stRadio"] label{padding-top:6px;padding-bottom:6px}
 [data-testid="stButtonGroup"] button{min-height:42px!important}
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
