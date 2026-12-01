"""價格圖的資料準備與 Plotly 備援圖。指標沿用 core.indicators，互動圖（stock_chart）與備援圖用同一份結果。"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from core.indicators import enrich
from design.tokens import AMBER, BLUE, NEUTRAL, ORANGE, TEAL, VIOLET, up_down

RANGES = {"1M": 31, "3M": 92, "6M": 183, "1Y": 366, "2Y": 731, "5Y": 1827}
OVERLAYS = ("SMA20", "SMA50", "SMA60", "布林通道")
PANELS = ("成交量", "RSI", "MACD")
_LINE = {"SMA20": BLUE, "SMA50": ORANGE, "SMA60": VIOLET}


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """用完整歷史計算指標，再切期間，短期間也有均線。SMA50 只供圖上顯示，AI 與測驗不使用。"""
    d = enrich(frame.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}))
    d["SMA50"] = d["Close"].rolling(50).mean()
    return d


def window(d: pd.DataFrame, span: str) -> pd.DataFrame:
    return d[d.index >= d.index[-1] - pd.Timedelta(days=RANGES[span])]


def build(d: pd.DataFrame, market: str, kind: str, overlays: list[str], panels: list[str]) -> go.Figure:
    up, down = up_down(market)
    k = 1000 if market == "TW" else 1
    names = [f"成交量（{'張' if market == 'TW' else '股'}）" if p == "成交量" else "RSI(14)" if p == "RSI" else "MACD(12,26,9)" for p in panels]
    heights = [0.62] + [0.38 / len(panels)] * len(panels) if panels else [1.0]
    fig = make_subplots(rows=1 + len(panels), cols=1, shared_xaxes=True, vertical_spacing=0.05, row_heights=heights, subplot_titles=["", *names])
    if kind == "K 線":
        fig.add_trace(go.Candlestick(x=d.index, open=d["Open"], high=d["High"], low=d["Low"], close=d["Close"], name="K 線", showlegend=False,
                                     increasing=dict(line=dict(color=up, width=1), fillcolor=up),
                                     decreasing=dict(line=dict(color=down, width=1), fillcolor=down)), row=1, col=1)
    else:
        fig.add_trace(go.Scatter(x=d.index, y=d["Close"], name="收盤", line=dict(color=BLUE if "SMA20" not in overlays else NEUTRAL, width=2),
                                 showlegend=False), row=1, col=1)
    for o in overlays:
        if o in _LINE and d[o].notna().any():
            fig.add_trace(go.Scatter(x=d.index, y=d[o], name=o, line=dict(color=_LINE[o], width=2)), row=1, col=1)
        elif o == "布林通道":
            for col, n in (("BB_up", "布林上軌"), ("BB_low", "布林下軌")):
                fig.add_trace(go.Scatter(x=d.index, y=d[col], name=n, line=dict(color=TEAL, width=1.5, dash="dot")), row=1, col=1)
    for r, p in enumerate(panels, 2):
        if p == "成交量":
            fig.add_trace(go.Bar(x=d.index, y=d["Volume"] / k, name="成交量", showlegend=False,
                                 marker_color=[up if c >= o else down for c, o in zip(d["Close"], d["Open"])]), row=r, col=1)
        elif p == "RSI":
            fig.add_trace(go.Scatter(x=d.index, y=d["RSI14"], name="RSI", showlegend=False, line=dict(color=BLUE, width=2)), row=r, col=1)
            for y in (70, 30):
                fig.add_hline(y=y, line=dict(color=NEUTRAL, dash="dash", width=1), row=r, col=1)
            fig.update_yaxes(range=[0, 100], tickvals=[30, 70], row=r, col=1)
        else:
            fig.add_trace(go.Bar(x=d.index, y=d["Hist"], name="柱狀體", showlegend=False,
                                 marker_color=[up if v >= 0 else down for v in d["Hist"].fillna(0)]), row=r, col=1)
            fig.add_trace(go.Scatter(x=d.index, y=d["MACD"], name="MACD", line=dict(color=BLUE, width=2)), row=r, col=1)
            fig.add_trace(go.Scatter(x=d.index, y=d["Signal"], name="訊號線", line=dict(color=AMBER, width=2)), row=r, col=1)
    fig.update_layout(height=340 + 110 * len(panels), hovermode="x unified", margin=dict(l=4, r=4, t=34, b=4), bargap=0.15,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0))
    fig.update_xaxes(rangeslider_visible=False, rangebreaks=[dict(bounds=["sat", "mon"])])
    fig.update_yaxes(automargin=True)
    return fig
