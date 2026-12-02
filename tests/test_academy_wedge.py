"""上升楔形、下降楔形（離線；合成資料）。"""
from core.academy import wedge
from tests.test_academy_structure import series

RISE = [(0, 105), (10, 100), (25, 112), (40, 106), (55, 115)]


def ref(points, kind, end=55, decision=None):
    d = series(points)
    got = [p for k, p in wedge.candidates(d) if k == kind]
    assert got, f"找不到 {kind}"
    p4 = min(got, key=lambda p: abs(p[-1].i - end))
    return d, p4, wedge.reference(d, p4, len(d) - 1 if decision is None else decision(p4), kind)


def test_rising_wedge_confirms_on_breakdown():
    _, p4, r = ref(RISE + [(75, 97)], "wedge_rise")
    assert r.valid and all(r.checks.values()) and r.status.startswith("已確認") and r.direction == "down"
    assert r.upper_slope == "向上" and r.lower_slope == "向上" and r.confirm < r.lower < r.upper < r.invalid


def test_forming_no_lookahead():
    _, p4, r = ref(RISE + [(75, 97)], "wedge_rise", decision=lambda p: p[-1].confirmed_at)
    assert r.status == "形成中" and all(p.confirmed_at > p.i for p in p4)


def test_breakout_up_that_holds_fails():
    _, _, r = ref(RISE + [(62, 111.5), (75, 126), (90, 127)], "wedge_rise")
    assert r.status == "已失效"


def test_breakout_up_that_falls_back_does_not_fail_immediately():
    # 向上突破只維持 1 根就跌回線內：不算失效，之後再跌破下方線才確認
    _, _, r = ref(RISE + [(62, 111.5), (66, 117.8), (68, 112), (85, 96)], "wedge_rise")
    assert r.status.startswith("已確認") and r.direction == "down"


def test_parallel_channel_is_lookalike():
    _, _, r = ref([(0, 105), (10, 100), (25, 110), (40, 105), (55, 115), (75, 97)], "wedge_rise")
    assert not r.valid and not r.checks["converge"] and "通道" in r.reasons[0]


def test_falling_wedge_is_mirror():
    _, _, r = ref([(t, 210 - p) for t, p in RISE + [(75, 97)]], "wedge_fall")
    assert r.valid and r.direction == "up" and r.status.startswith("已確認") and r.confirm > r.upper and r.invalid < r.lower
