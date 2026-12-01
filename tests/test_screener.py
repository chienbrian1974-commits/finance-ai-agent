"""選股引擎離線測試（價格為測試用人工資料）。"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from core import screener as sc
from core.net import ProviderError, cache


def prices(n=300, drift=0.1, seed=1, end="2026-11-30"):
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(drift, 1.0, n))
    c = np.maximum(c, 20)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6 + rng.normal(0, 1e4, n)},
                        index=pd.bdate_range(end=end, periods=n))


def row(close, turnover, d=date(2026, 11, 30)):
    return {"session_date": d, "open": close, "high": close, "low": close, "close": close, "volume": 1e6,
            "turnover": turnover, "change": 1.0}


def test_conditions_never_look_ahead():
    d = prices()
    full = sc.conditions(sc.features(d))
    for cut in (150, 200, 260):      # 砍掉未來資料後，過去每一天的結果必須完全相同
        pd.testing.assert_frame_equal(sc.conditions(sc.features(d.iloc[:cut])), full.iloc[:cut])


def test_volume_condition_ignores_locked_limit_up():
    d = prices()
    d.iloc[-1] = [130, 130, 130, d["Close"].iloc[-2] * 1.09, 9e6]
    d.iloc[-1, :4] = d["Close"].iloc[-1]
    assert not sc.conditions(sc.features(d))["volume"].iloc[-1]
    d.iloc[-1, d.columns.get_loc("Low")] *= 0.97
    assert sc.conditions(sc.features(d))["volume"].iloc[-1]


def test_verdict_needs_both_halves_and_enough_samples():
    h = lambda n, halves: sc.History(n, 60, 5, 55, 1, halves).verdict   # noqa: E731
    assert "樣本太少" in h(10, (5, 5))
    assert h(500, (3, 2)) == "兩段時間都優於平均"
    assert "前後不一致" in h(500, (6, -2)) and h(500, (-2, -3)) == "兩段時間都不如平均"


@pytest.fixture
def tw(monkeypatch):
    cache.clear()
    frames = {"2330": prices(seed=1), "2317": prices(seed=2), "2454": prices(seed=3), "2603": prices(seed=4)}
    table = {c: row(float(d["Close"].iloc[-1]), 1e9 - i) for i, (c, d) in enumerate(frames.items())}
    table["0050"] = row(100, 9e12)                      # ETF 不列入
    otc = {"6488": row(500, 5e8)}
    frames["6488"] = prices(seed=5)                     # 與官方收盤 500 不一致 → 排除
    monkeypatch.setattr(sc._official, "_table", lambda x: table if x == "TWSE" else otc, raising=False)
    monkeypatch.setattr(sc, "_flagged", lambda: {"2317": "處置股"})
    monkeypatch.setattr(sc, "_valuation", lambda: {"2603": {"pe": 7, "yield": 6, "pb": 0.9}, "2330": {"pe": 30, "yield": 1, "pb": 8}})
    monkeypatch.setattr(sc, "_download", lambda insts: {i.code: frames[i.code] for i in insts})
    yield frames
    cache.clear()


def test_tw_excludes_flagged_etf_and_mismatched_prices(tw):
    r = sc.screen("TW")
    assert r.pool == 3 and r.session == date(2026, 11, 30)
    assert any(x.startswith("2317") for x in r.excluded["官方注意股／處置股"])
    assert any(x.startswith("6488") for x in r.excluded["收盤與官方不一致或資料不足"])
    codes = {p.instrument.code for ps in r.picks.values() for p in ps}
    assert not codes & {"2317", "6488", "0050"}
    assert [p.instrument.code for p in r.picks["value"]] == ["2603"]


def test_tw_ignores_todays_intraday_bar(tw):
    for c in tw:
        extra = tw[c].iloc[[-1]].copy() * 1.5
        extra.index = [pd.Timestamp("2026-12-01")]
        tw[c] = pd.concat([tw[c], extra])
    assert sc.screen("TW").session == date(2026, 11, 30) and sc.screen("TW").pool == 3


def test_missing_risk_list_stops_the_screen(tw, monkeypatch):
    def boom():
        raise ProviderError("twse", "HTTP 503")
    monkeypatch.setattr(sc, "_flagged", boom)
    with pytest.raises(ProviderError):
        sc.screen("TW")


def test_wording_is_not_advice():
    text = "".join(s.name + s.rules + s.watch for s in sc.STRATEGIES.values())
    assert not any(w in text for w in ("推薦", "建議買", "必漲", "保證獲利", "目標價"))
