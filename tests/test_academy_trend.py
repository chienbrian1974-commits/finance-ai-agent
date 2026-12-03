"""階段 2.1 趨勢的定義（離線；合成資料）。"""
from core.academy import trend as tr
from tests.test_academy_structure import series

# 低 100 → 高 110 → 低 104 → 高 116 → 回檔到 110（最後確認的轉折是高點 116）
UP = [(0, 100), (15, 110), (28, 104), (42, 116), (55, 110)]


def at_end(points):
    d = series(points)
    return d, tr.reference(d, len(d) - 1)


def test_uptrend_in_pullback():
    _, r = at_end(UP)
    assert r.state == "上升趨勢" and r.phase == "修正" and r.kinds[-1] == "H" and r.key == r.pivot_prices[r.kinds.rfind("L")]
    assert r.truth["hh"] and r.truth["hl"] and not r.truth["broke_low"]


def test_uptrend_advancing():
    _, r = at_end(UP + [(62, 112.5), (70, 108.5), (82, 120)])
    assert r.state == "上升趨勢" and r.phase == "推進"


def test_broken_uptrend():
    _, r = at_end(UP + [(70, 101)])
    assert r.state == "上升趨勢被破壞" and r.truth["broke_low"]


def test_downtrend_and_range():
    _, dn = at_end([(t, 220 - p) for t, p in UP])
    assert dn.state == "下降趨勢" and dn.phase == "修正"
    _, rg = at_end([(0, 100), (15, 110), (28, 102), (42, 110.3), (55, 101.8), (65, 106)])
    assert rg.state == "盤整" and rg.key is None and rg.phase is None


def test_no_lookahead():
    d = series(UP + [(70, 101)])
    r = tr.reference(d, 56)
    assert all(i <= 56 for i in r.pivots) and r.state == "上升趨勢"


def perfect(ref):
    return tr.TrendAnswer(state=ref["state"], phase=ref["phase"], pivots=list(zip(ref["pivots"], ref["pivot_prices"])), key=ref["invalid"],
                          evidence={k for k, v in ref["truth"].items() if v}, risk=tr.RISKS[tr.WANT_RISK[ref["state"]]], note="高點低點都墊高，跌破較高的低點就不成立")


def test_grade_perfect_and_major():
    d, r = at_end(UP)
    ref = r.shifted(0, 1.0)
    res = tr.grade(perfect(ref), ref)
    assert res.total == 100 and res.passed and set(res.sections) == set(tr.TREND_SECTIONS)
    a = perfect(ref); a.state = "下降趨勢"
    assert "reversed" in tr.grade(a, ref).major
    a = perfect(ref); a.key = None
    assert "no_invalid" in tr.grade(a, ref).major
    a = perfect(ref); a.risk = tr.RISKS[3]
    assert "predict" in tr.grade(a, ref).major


def test_range_answer():
    _, r = at_end([(0, 100), (15, 110), (28, 102), (42, 110.3), (55, 101.8), (65, 106)])
    ref = r.shifted(0, 1.0)
    a = perfect(ref)
    assert a.key is None and tr.grade(a, ref).total == 100


def test_wrong_points_are_not_also_counted_as_extra():
    d, r = at_end(UP)
    ref = r.shifted(0, 1.0)
    a = perfect(ref); a.pivots = [(1, 50.0), (2, 51.0), (3, 52.0), (4, 53.0)]
    labels = [i.label for i in tr.grade(a, ref).items]
    assert "多標的轉折" not in labels
    a.pivots = a.pivots + [(5, 1.0), (6, 2.0), (7, 3.0), (8, 4.0)]
    assert any(i.label == "多標的轉折" and i.got == -4 for i in tr.grade(a, ref).items)
