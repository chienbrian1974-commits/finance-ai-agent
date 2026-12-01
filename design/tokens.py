"""顏色與間距。頁面不要自己寫色碼，從這裡拿。"""
from __future__ import annotations

RED, GREEN = "#d9363e", "#0b8f4d"
BLUE, ORANGE, TEAL, AMBER, VIOLET, NEUTRAL = "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#6250d6", "#8a8984"
NAVY = "#1e3a8a"

# 漲跌顏色依市場慣例：台股與日、韓、陸股紅漲綠跌；美股綠漲紅跌
GREEN_UP_MARKETS = {"US"}


def up_down(market: str) -> tuple[str, str]:
    """(上漲色, 下跌色)"""
    return (GREEN, RED) if market in GREEN_UP_MARKETS else (RED, GREEN)


def change_color(market: str, change: float | None) -> str:
    if change is None or change != change or abs(change) < 0.005:
        return NEUTRAL
    up, down = up_down(market)
    return up if change > 0 else down


def change_name(market: str, change: float | None) -> str:
    """Streamlit Markdown 顏色名稱。"""
    return {RED: "red", GREEN: "green", NEUTRAL: "gray"}[change_color(market, change)]


def delta_mode(market: str) -> str:
    """st.metric 的 delta_color：normal＝綠漲紅跌，inverse＝紅漲綠跌。"""
    return "normal" if market in GREEN_UP_MARKETS else "inverse"


def legend(*markets: str) -> str:
    """畫面上的顏色說明。"""
    red = any(m not in GREEN_UP_MARKETS for m in markets)
    green = any(m in GREEN_UP_MARKETS for m in markets)
    parts = (["台股紅漲綠跌" if set(markets) <= {"TW", "US"} else "台、日、韓、陸股紅漲綠跌"] if red else []) + (["美股綠漲紅跌"] if green else [])
    return "、".join(parts)
