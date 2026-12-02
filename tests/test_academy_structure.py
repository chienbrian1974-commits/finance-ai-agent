"""結構引擎與雙底雙頂（離線；用合成的教科書型態與雜訊）。"""
import numpy as np
import pandas as pd
import pytest

from core.academy import double, structure as s


def series(points, noise=0.0, seed=1, vol=1000.0, spike_at=None):
    """依轉折點線性內插出收盤價，再做 OHLC。points：[(第幾根, 價格)]。"""
    xs, ys = zip(*points)
    c = np.interp(np.arange(xs[-1] + 1), xs, ys)
    c = c + np.random.default_rng(seed).normal(0, noise, len(c))
    o = np.r_[c[0], c[:-1]]
    v = np.full(len(c), vol)
    if spike_at is not None:
        v[spike_at] = vol * 3
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + 0.6, "Low": np.minimum(o, c) - 0.6, "Close": c, "Volume": v},
                     index=pd.bdate_range("2024-01-01", periods=len(c)))
    return s.prepare(d)


# 下跌 → 低點 1 → 反彈 → 低點 2 → 突破
DB = [(0, 140), (60, 100), (80, 115), (100, 100.5), (125, 125)]


def find(d, kind):
    return [p for k, p in double.candidates(d) if k == kind]


def test_zigzag_never_uses_future_bars():
    d = series(DB)
    for p in s.zigzag(d):
        assert p.confirmed_at > p.i
    assert all(p.confirmed_at <= 90 for p in s.known(s.zigzag(d), 90))


def test_textbook_double_bottom_confirms_with_volume():
    d = series(DB, spike_at=None)
    p3 = find(d, "double_bottom")[0]
    br_bar = next(j for j in range(p3[2].i + 1, len(d)) if d["Close"].iloc[j] >= p3[1].price + 0.3 * d["ATR"].iloc[j])
    d.loc[d.index[br_bar], "Volume"] = 5000
    r = double.reference(d, p3, len(d) - 1, True)
    assert r.valid and r.status == "已確認" and r.volume_ok and r.status_at == br_bar
    assert r.invalid < min(r.pivot_prices[0], r.pivot_prices[2]) < r.neck < r.confirm


def test_breakout_without_volume_is_labelled():
    d = series(DB)
    r = double.reference(d, find(d, "double_bottom")[0], len(d) - 1, True)
    assert r.status == "已確認但量未增" and r.volume_ok is False


def test_status_depends_on_decision_day_only():
    d = series(DB)
    p3 = find(d, "double_bottom")[0]
    assert double.reference(d, p3, p3[2].confirmed_at, True).status == "形成中"


def test_breakdown_before_breakout_is_failure():
    d = series([(0, 140), (60, 100), (80, 115), (100, 100.5), (110, 108), (130, 85)])
    r = double.reference(d, find(d, "double_bottom")[0], len(d) - 1, True)
    assert r.status == "已失效"


def test_false_breakout_is_failure():
    d = series([(0, 140), (60, 100), (80, 115), (100, 100.5), (115, 118.5), (117, 108), (130, 106)])
    r = double.reference(d, find(d, "double_bottom")[0], len(d) - 1, True)
    assert r.status == "已失效" and r.status_at is not None


def test_lookalike_without_prior_trend_is_invalid():
    d = series([(0, 100), (40, 100.2), (60, 100), (80, 115), (100, 100.5), (125, 125)])
    r = double.reference(d, find(d, "double_bottom")[0], len(d) - 1, True)
    assert not r.valid and r.status == "不成立" and any("沒有明顯的下跌" in x for x in r.reasons)


def test_bottoms_too_far_apart_in_price_is_invalid():
    d = series([(0, 140), (60, 100), (80, 118), (100, 103), (125, 128)])
    r = double.reference(d, find(d, "double_bottom")[0], len(d) - 1, True)
    assert not r.valid and any("超過 1 ATR" in x for x in r.reasons)


def test_double_top_is_the_mirror():
    d = series([(x, 240 - y) for x, y in DB])
    r = double.reference(d, find(d, "double_top")[0], len(d) - 1, False)
    assert r.valid and r.status.startswith("已確認") and r.invalid > max(r.pivot_prices[0], r.pivot_prices[2]) > r.neck > r.confirm


def test_noise_rarely_produces_valid_patterns():
    d = series([(0, 100), (300, 100)], noise=0.3, seed=3)
    assert all(not double.reference(d, p3, len(d) - 1, k == "double_bottom").valid for k, p3 in double.candidates(d))


def test_pullback_inside_uptrend_is_not_a_prior_downtrend():
    # 從 80 漲到 120，回檔到 108 形成兩個低點：高點到低點夠遠，但 40 根前的價格更低，不算下跌趨勢
    d = series([(0, 80), (45, 120), (60, 108), (75, 116), (90, 108.3), (110, 125)])
    got = find(d, "double_bottom")
    assert got, "應該找得到外觀像雙底的候選"
    r = double.reference(d, got[0], len(d) - 1, True)
    assert not r.valid and any("下跌" in x for x in r.reasons)


def test_too_short_leg_is_invalid():
    # 頸線高點之後 2 根就跳空到第二個底：單一事件，不是型態
    d = series([(0, 140), (60, 100), (80, 115), (82, 100.5), (110, 125)])
    got = find(d, "double_bottom")
    assert got
    r = double.reference(d, got[0], len(d) - 1, True)
    assert not r.valid and any("太短" in x for x in r.reasons)
