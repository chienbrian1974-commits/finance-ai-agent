"""階段 2.2 趨勢線與通道（離線；合成資料）。"""
from core.academy import tline as tl
from tests.test_academy_structure import series
from tests.test_academy_trend import UP


def ref_at_end(points):
    d = series(points)
    return d, tl.reference(d, len(d) - 1)


def test_up_trendline_valid_and_channel():
    d, r = ref_at_end(UP)
    assert r.direction == "上升趨勢線" and r.status == "有效"
    (i1, p1), (i2, p2) = r.anchors
    assert p2 > p1 and i1 < r.mid[0] < i2 and r.channel(r.mid[0]) == r.mid[1]


def test_break_below_line_needs_redraw():
    _, r = ref_at_end(UP + [(70, 101)])
    assert r.status == "已被突破，需要重畫" and r.status_at is not None


def test_down_trendline_is_mirror_and_range_has_none():
    _, r = ref_at_end([(t, 220 - p) for t, p in UP])
    assert r.direction == "下降趨勢線" and r.anchors[1][1] < r.anchors[0][1]
    d, none = ref_at_end([(0, 100), (15, 110), (28, 102), (42, 110.3), (55, 101.8), (65, 106)])
    assert none is None


def answer(ref):
    line = [tuple(x) for x in ref["lower_pts"]]
    chan = [tuple(x) for x in ref["upper_pts"]]
    return tl.TlineAnswer(direction=ref["direction"], status=ref["status"], line=line, chan=chan, risk=tl.RISKS[0], note="跌破趨勢線就重畫")


def test_grade_perfect_and_errors():
    d, r = ref_at_end(UP)
    ref = r.shifted(0, 1.0)
    n = len(d) - 1
    res = tl.grade(answer(ref), ref, n)
    assert res.total == 100 and res.passed, [(i.label, i.got, i.why) for i in res.items if i.got < i.full]
    a = answer(ref); a.direction = "下降趨勢線"
    assert "reversed" in tl.grade(a, ref, n).major
    a = answer(ref); a.chan = None; a.line = [(p[0], p[1] + 3 * ref["atr"]) for p in a.line]
    s = tl.grade(a, ref, n).sections
    assert s["通道線"] == 0 and s["趨勢線位置"] == 0
    a = answer(ref); a.risk = tl.RISKS[2]
    assert "predict" in tl.grade(a, ref, n).major
