"""技術指標教學用的圖：每個指標一張，只用技術分析模組算好的資料。"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from design.tokens import BLUE as C1, NEUTRAL as GREY, ORANGE as C2, TEAL as C3, up_down


def _line(d, col, name, color, dash=None):
    return go.Scatter(x=d.index, y=d[col], name=name, line=dict(color=color, width=2, dash=dash))


def _candles(d, UP, DOWN):
    return go.Candlestick(x=d.index, open=d["Open"], high=d["High"], low=d["Low"], close=d["Close"], name="K 線",
                          increasing=dict(line=dict(color=UP, width=1), fillcolor=UP), decreasing=dict(line=dict(color=DOWN, width=1), fillcolor=DOWN))


def indicator_chart(daily: pd.DataFrame, key: str, facts=None, market: str = "TW") -> go.Figure:
    UP, DOWN = up_down(market)
    tw = market == "TW"
    d = daily.tail(30 if key == "candle" else 120)
    two = key in ("macd", "rsi", "kd", "volume")
    fig = make_subplots(rows=2 if two else 1, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.6, 0.4] if two else None)
    fig.add_trace(_candles(d, UP, DOWN), row=1, col=1)
    if key == "ma":
        for col, n, c in (("SMA5", "5 日", C3), ("SMA20", "20 日（月線）", C1), ("SMA60", "60 日（季線）", C2)):
            fig.add_trace(_line(d, col, n, c), row=1, col=1)
    elif key == "bb":
        for col, n, c, dash in (("BB_up", "上軌", C2, None), ("BB_mid", "中軌", C1, "dot"), ("BB_low", "下軌", C3, None)):
            fig.add_trace(_line(d, col, n, c, dash), row=1, col=1)
    elif key == "levels" and facts is not None:
        for fid, n, c in (("tech.levels.resistance", "壓力", C2), ("tech.levels.support", "支撐", C1)):
            f = facts.get(fid)
            if f is not None:
                fig.add_hline(y=f.value, line=dict(color=c, dash="dash", width=2), annotation_text=f"{n} {f.value:,.2f}", annotation_position="top left")
    elif key == "macd":
        fig.add_trace(go.Bar(x=d.index, y=d["Hist"], name="柱狀體", marker_color=[UP if v >= 0 else DOWN for v in d["Hist"].fillna(0)]), row=2, col=1)
        fig.add_trace(_line(d, "MACD", "MACD", C1), row=2, col=1)
        fig.add_trace(_line(d, "Signal", "訊號線", C2), row=2, col=1)
    elif key in ("rsi", "kd"):
        for col, n, c in ((("RSI14", "RSI(14)", C1),) if key == "rsi" else (("K", "K", C1), ("D", "D", C2))):
            fig.add_trace(_line(d, col, n, c), row=2, col=1)
        for y in ((70, 30) if key == "rsi" else (80, 20)):
            fig.add_hline(y=y, line=dict(color=GREY, dash="dash", width=1), row=2, col=1, annotation_text=str(y))
        fig.update_yaxes(range=[0, 100], row=2, col=1)
    elif key == "volume":
        k = 1000 if tw else 1
        fig.add_trace(go.Bar(x=d.index, y=d["Volume"] / k, name=f"成交量（{'張' if tw else '股'}）",
                             marker_color=[UP if c >= o else DOWN for c, o in zip(d["Close"], d["Open"])]), row=2, col=1)
        fig.add_trace(go.Scatter(x=d.index, y=d["VOL20"] / k, name="20 日均量", line=dict(color=C1, width=2)), row=2, col=1)
    fig.update_layout(height=460 if two else 360, hovermode="x unified", margin=dict(l=10, r=10, t=40, b=10), bargap=0.15,
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    fig.update_xaxes(rangeslider_visible=False, rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig
