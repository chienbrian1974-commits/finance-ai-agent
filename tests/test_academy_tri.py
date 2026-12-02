"""上升、下降、對稱三角形（離線；合成資料）。"""
from core.academy import tri
from tests.test_academy_structure import series

# 上升三角形：高點 110 附近、低點 102 → 105，之後向上突破
ASC = [(0, 100), (20, 110), (35, 102), (50, 110.2), (65, 105), (85, 120)]


def last_window(d, kind, end=None):
    got = [p for k, p in tri.candidates(d) if k == kind]
    if not got:
        return None
    return max(got, key=lambda p: p[-1].i) if end is None else min(got, key=lambda p: abs(p[-1].i - end))


def ref(points, kind, decision=None, end=None, **kw):
    d = series(points, **kw)
    p4 = last_window(d, kind, end)
    assert p4 is not None, f"找不到 {kind}"
    return d, p4, tri.reference(d, p4, len(d) - 1 if decision is None else decision(p4), kind)


def test_ascending_confirms_upward():
    d, p4, r = ref(ASC, "tri_asc")
    assert r.valid and r.status.startswith("已確認") and r.direction == "up"
    assert r.upper_slope == "水平" and r.lower_slope == "向上" and r.confirm > r.upper > r.lower > r.invalid
    assert all(r.checks.values())


def test_forming_before_breakout_no_lookahead():
    d, p4, r = ref(ASC, "tri_asc", decision=lambda p: p[-1].confirmed_at)
    assert r.status == "形成中" and all(p.confirmed_at > p.i for p in p4)


def test_ascending_breaking_lower_line_fails():
    _, _, r = ref([(0, 100), (20, 110), (35, 102), (50, 110.2), (65, 105), (72, 107), (90, 95)], "tri_asc")
    assert r.status == "已失效"


def test_false_breakout_fails():
    _, _, r = ref([(0, 100), (20, 110), (35, 102), (50, 110.2), (65, 105), (75, 112.5), (77, 108), (90, 107)], "tri_asc", end=65)
    assert r.status == "已失效" and r.direction == "up"


def test_descending_is_mirror():
    _, _, r = ref([(t, 210 - p) for t, p in ASC], "tri_desc")
    assert r.valid and r.direction == "down" and r.status.startswith("已確認") and r.lower_slope == "水平" and r.confirm < r.lower < r.upper < r.invalid


def test_symmetric_breaks_either_way():
    pts = [(0, 100), (20, 112), (35, 100), (50, 109), (65, 103)]
    _, _, up = ref(pts + [(85, 118)], "tri_sym")
    _, _, down = ref(pts + [(75, 107), (95, 88)], "tri_sym", end=75)
    assert up.valid and up.direction == "up" and up.status.startswith("已確認")
    assert down.direction == "down" and down.status.startswith("已確認")
    assert up.upper_slope == "向下" and up.lower_slope == "向上" and up.confirm > up.invalid


def test_not_flat_enough_is_lookalike():
    _, _, r = ref([(0, 100), (20, 110), (35, 102), (50, 111.8), (65, 105), (85, 120)], "tri_asc")
    assert not r.valid and not r.checks["highs"] and "不夠平" in r.reasons[0]


def test_no_breakout_until_apex_fails():
    pts = [(0, 100), (20, 112), (35, 100), (50, 109), (65, 103), (70, 105.5), (110, 105.6)]
    _, _, r = ref(pts, "tri_sym")
    assert r.status == "已失效" and r.direction is None


def test_noise_rarely_valid():
    n = 0
    for seed in range(15):
        d = series([(0, 100), (300, 100)], noise=1.5, seed=seed)
        n += sum(tri.reference(d, p, len(d) - 1, k).valid for k, p in tri.candidates(d))
    assert n <= 6


def test_trend_then_small_wiggle_is_not_a_triangle():
    # 第一段是 45 根的大漲，後面三段只有幾根：各段長短差太多
    _, _, r = ref([(0, 70), (45, 115), (53, 101), (60, 110), (68, 104), (85, 120)], "tri_sym", end=61)
    assert not r.valid and not r.checks["legs"] and any("長短差太多" in x for x in r.reasons)
