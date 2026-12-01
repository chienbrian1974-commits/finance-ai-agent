"""個股研究頁：圖表資料、顏色與 HTML 元件（離線，人工資料）。"""
import html

import pandas as pd
import pytest

from core.quality import check
from design.tokens import GREEN, RED
from price_chart import OVERLAYS, PANELS, RANGES, build, prepare, window
from tests.test_ai import AAPL, NOW, TSMC, synthetic_bars


@pytest.fixture(params=[TSMC, AAPL])
def data(request):
    bars, _ = check(synthetic_bars(request.param), NOW)
    return request.param, prepare(bars.frame)


def test_moving_averages_are_complete_even_for_short_range(data):
    _, d = data
    w = window(d, "1M")
    assert 18 <= len(w) <= 24 and w[["SMA20", "SMA50", "SMA60", "RSI14", "MACD"]].notna().all().all()
    assert w["SMA50"].iloc[-1] == pytest.approx(d["Close"].tail(50).mean())


@pytest.mark.parametrize("span", list(RANGES))
def test_window_never_goes_beyond_range(data, span):
    _, d = data
    w = window(d, span)
    assert w.index[-1] == d.index[-1] and (w.index[-1] - w.index[0]).days <= RANGES[span]


@pytest.mark.parametrize("kind", ["K 線", "走勢線"])
@pytest.mark.parametrize("panels", [[], ["RSI"], list(PANELS)])
def test_chart_builds(data, kind, panels):
    inst, d = data
    fig = build(window(d, "3M"), inst.market, kind, list(OVERLAYS), panels)
    assert len(fig.data) >= 1 + len(OVERLAYS)


def test_candle_colors_follow_market(data):
    inst, d = data
    c = next(t for t in build(d, inst.market, "K 線", [], []).data if t.type == "candlestick")
    assert (c.increasing.fillcolor, c.decreasing.fillcolor) == ((GREEN, RED) if inst.market == "US" else (RED, GREEN))


def test_html_components_escape_external_text(monkeypatch):
    from design import components as ui
    out = []
    monkeypatch.setattr(ui.st, "html", out.append)
    bad = "<script>alert(1)</script>"
    ui.stat_grid([(bad, bad, bad)])
    ui.quote_hero(code=bad, name=bad, meta=bad, price=bad, currency=bad, change_text=bad, color=RED, pills=[(bad, "ok")], footer=bad)
    assert all("<script" not in x and html.escape(bad) in x for x in out) and len(out) == 2


def test_new_listing_with_short_history_does_not_crash():
    bars, _ = check(synthetic_bars(TSMC, n=12), NOW)
    d = prepare(bars.frame)
    assert pd.isna(d["SMA50"].iloc[-1])
    build(window(d, "1Y"), "TW", "K 線", list(OVERLAYS), list(PANELS))
