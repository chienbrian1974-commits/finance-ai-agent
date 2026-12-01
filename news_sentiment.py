"""Yahoo 英文新聞標題與 VADER 情緒分數（從 app.py 原樣移出，圖表工具與個股研究共用）。"""
from __future__ import annotations

import feedparser
import streamlit as st
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer


@st.cache_data(ttl=600, show_spinner=False)
def load_news(symbol: str, n: int = 8) -> list[dict]:
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={symbol}&region=US&lang=en-US"
    feed = feedparser.parse(url, agent="Mozilla/5.0 (market-dashboard)")
    sia = SentimentIntensityAnalyzer()
    rows = []
    for e in feed.entries[:n]:
        title = e.get("title", "")
        score = sia.polarity_scores(title)["compound"] if title.isascii() else None
        rows.append({
            "標題": title,
            "情緒": score,
            "時間": e.get("published", ""),
            "連結": e.get("link", ""),
        })
    return rows


def sentiment_label(score: float | None) -> str:
    if score is None:
        return "—（非英文）"
    if score >= 0.05:
        return f"▲ 正面 {score:+.2f}"
    if score <= -0.05:
        return f"▼ 負面 {score:+.2f}"
    return f"● 中性 {score:+.2f}"
