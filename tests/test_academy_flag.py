"""多頭旗形、空頭旗形（離線；合成資料）。"""
from core.academy import flag
from tests.test_academy_structure import series

# 竿底 100（第 15 根）→ 竿頂 116（第 25 根）→ 旗面 112.5／114.5／112 → 向上突破
BULL = [(0, 104), (15, 100), (25, 116), (30, 112.5), (35, 114.5), (41, 112)]


def ref(points, kind, decision=None):
    d = series(points)
    got = [p for k, p in flag.candidates(d) if k == kind]
    assert got, f"找不到 {kind}"
    p5 = max(got, key=lambda p: p[1].price - p[0].price if kind == "flag_bull" else p[0].price - p[1].price)
    return d, p5, flag.reference(d, p5, len(d) - 1 if decision is None else decision(p5), kind)


def test_bull_flag_confirms():
    _, p5, r = ref(BULL + [(55, 126)], "flag_bull")
    assert r.valid and all(r.checks.values()) and r.status.startswith("已確認") and r.direction == "up", r.reasons
    assert r.confirm > r.upper > r.lower >= r.invalid


def test_forming_no_lookahead():
    _, p5, r = ref(BULL + [(55, 126)], "flag_bull", decision=lambda p: p[-1].confirmed_at)
    assert r.status == "形成中" and all(p.confirmed_at > p.i for p in p5)


def test_deep_retrace_is_lookalike():
    _, _, r = ref([(0, 104), (15, 100), (25, 116), (30, 106), (35, 110), (41, 105.5), (55, 120)], "flag_bull")
    assert not r.valid and not r.checks["shallow"]


def test_breaking_lower_edge_fails():
    _, _, r = ref(BULL + [(45, 114.2), (58, 100)], "flag_bull")
    assert r.status == "已失效"


def test_no_breakout_within_25_bars_fails():
    _, _, r = ref(BULL + [(45, 113.8), (49, 112.6), (53, 113.5), (57, 112.8), (61, 113.4), (65, 113)], "flag_bull")
    assert r.status == "已失效"


def test_slow_pole_is_lookalike():
    _, _, r = ref([(0, 104), (5, 100), (27, 116), (32, 112.5), (37, 114.5), (43, 112), (57, 126)], "flag_bull")
    assert not r.valid and not r.checks["pole"]


def test_bear_flag_is_mirror():
    _, _, r = ref([(t, 220 - p) for t, p in BULL + [(55, 126)]], "flag_bear")
    assert r.valid and r.direction == "down" and r.status.startswith("已確認") and r.confirm < r.lower and r.invalid >= r.upper
