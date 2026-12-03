"""矩形：突破、假突破、區間太窄（離線；合成資料）。"""
from core.academy import rect
from tests.test_academy_structure import series

BOX = [(0, 90), (15, 110), (30, 100), (45, 110.3), (60, 100.4)]


def ref(points, end=60, decision=None):
    d = series(points)
    got = [p for _, p in rect.candidates(d)]
    assert got, "找不到矩形"
    p4 = min(got, key=lambda p: abs(p[-1].i - end))
    return d, p4, rect.reference(d, p4, len(d) - 1 if decision is None else decision(p4))


def test_breakout_up_and_down():
    _, _, up = ref(BOX + [(75, 120)])
    _, _, dn = ref(BOX + [(70, 108), (85, 92)], end=60)
    assert up.valid and up.direction == "up" and up.status.startswith("已確認") and up.confirm > up.upper > up.lower > up.invalid
    assert dn.direction == "down" and dn.status.startswith("已確認")
    assert up.upper_slope == up.lower_slope == "水平" and all(up.checks.values())


def test_false_breakout_is_failure():
    _, _, r = ref(BOX + [(64, 105), (68, 113.5), (70, 106), (80, 104)])
    assert r.status == "已失效" and r.direction == "up"


def test_forming_no_lookahead():
    _, p4, r = ref(BOX + [(75, 120)], decision=lambda p: p[-1].confirmed_at)
    assert r.status == "形成中" and all(p.confirmed_at > p.i for p in p4)


def test_uneven_top_is_lookalike():
    _, _, r = ref([(0, 90), (15, 110), (30, 100), (45, 112), (60, 100.4), (75, 120)])
    assert not r.valid and not r.checks["highs"]
