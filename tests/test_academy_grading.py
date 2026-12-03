"""評分器與能力模型（離線；合成資料）。"""
from datetime import date, datetime, timedelta

import pytest

from core.academy import double, grading as g, skills as sk
from core.academy.cases import ref_dict
from tests.test_academy_structure import DB, find, series


@pytest.fixture
def confirmed():
    d = series(DB)
    p3 = find(d, "double_bottom")[0]
    r = double.reference(d, p3, len(d) - 1, True)
    return d, ref_dict(r)


def perfect(ref) -> g.Answer:
    return g.Answer(pattern=ref["pattern"], status=ref["status"], pivots=list(zip(ref["pivots"], ref["pivot_prices"])),
                    neck=ref["neck"], slope="水平", confirm=ref["confirm"], rule=g.RULES[0],
                    volume=g.VOLUME[0] if ref["volume_ok"] else g.VOLUME[1], role=g.ROLES[0], invalid=ref["invalid"],
                    evidence={"prior", "same", "gap", "legs", "broke"}, note="兩個底接近、收盤越過頸線，跌破失效價就放棄這個判斷")


def test_perfect_answer_scores_100(confirmed):
    d, ref = confirmed
    r = g.grade(perfect(ref), ref, d)
    assert r.total == 100 and r.passed and not r.major, [(i.label, i.got, i.why) for i in r.items if i.got < i.full]


def test_hints_cost_points_and_are_capped(confirmed):
    d, ref = confirmed
    assert g.grade(perfect(ref), ref, d, hints=5).total == 100 - 2 * g.HINT_COST


def test_reversed_direction_is_major(confirmed):
    d, ref = confirmed
    a = perfect(ref); a.pattern = "double_top"
    r = g.grade(a, ref, d)
    assert "reversed" in r.major and not r.passed


def test_confirm_before_breakout_is_major():
    d = series(DB)
    p3 = find(d, "double_bottom")[0]
    ref = ref_dict(double.reference(d, p3, p3[2].confirmed_at, True))
    assert ref["status"] == "形成中"
    a = perfect(ref); a.status = "已確認"; a.evidence = {"prior", "same"}
    r = g.grade(a, ref, d.iloc[:p3[2].confirmed_at + 1])
    assert "early_confirm" in r.major


def test_invalid_on_wrong_side_and_missing(confirmed):
    d, ref = confirmed
    a = perfect(ref); a.invalid = ref["neck"] + 5
    assert "wrong_side" in g.grade(a, ref, d).major
    a.invalid = None
    assert "no_invalid" in g.grade(a, ref, d).major


def test_prediction_words_are_major(confirmed):
    d, ref = confirmed
    a = perfect(ref); a.note = "型態成立所以一定會漲"
    assert "predict" in g.grade(a, ref, d).major
    a = perfect(ref); a.role = g.ROLES[1]
    assert "predict" in g.grade(a, ref, d).major


def test_pivot_tolerance_and_extra_points(confirmed):
    d, ref = confirmed
    atr = ref["atr"]
    a = perfect(ref)
    a.pivots = [(i + 5, p + 0.8 * atr) for i, p in a.pivots] + [(1, 140.0)]
    sec = g.grade(a, ref, d).sections["波段高低點"]
    assert sec == pytest.approx(10 - 2)          # 三個都只對一半，多標一個扣 2


def test_false_evidence_costs_points(confirmed):
    d, ref = confirmed
    a = perfect(ref); a.evidence = a.evidence | {"invalid"}
    assert g.grade(a, ref, d).sections["分析理由與失效條件"] == 20 - 2


def test_lookalike_answered_as_none_scores_well():
    d = series([(0, 100), (40, 100.2), (60, 100), (80, 115), (100, 100.5), (125, 125)])
    ref = ref_dict(double.reference(d, find(d, "double_bottom")[0], len(d) - 1, True))
    assert not ref["valid"]
    a = g.Answer(pattern=g.NONE, rule=g.RULES[0], volume=g.VOLUME[2], role=g.ROLES[0], evidence={"same", "gap", "legs"}, note="之前沒有下跌，不是反轉型態")
    r = g.grade(a, ref, d)
    assert r.passed and r.total >= 90, r.items
    claim = perfect(ref); claim.status = "已確認"
    assert "no_prior" in g.grade(claim, ref, d).major


def test_no_pattern_chart():
    d = series([(0, 100), (150, 130)], noise=0.3)
    a = g.Answer(pattern=g.NONE, rule=g.RULES[0], volume=g.VOLUME[2], role=g.ROLES[0], note="趨勢向上，沒有反轉結構")
    assert g.grade(a, None, d).total == 100
    a.pattern, a.status = "double_bottom", "形成中"
    assert g.grade(a, None, d).sections["型態辨識"] == 0


# ---- 能力模型 ----
def ev(mode, score, case="c1", sym="TW:2330", major=(), hints=0, days_ago=0):
    t = datetime(2026, 12, 1) - timedelta(days=days_ago)
    return {"type": mode, "case": case, "symbol": sym, "at": t.isoformat(), "sections": {s: score for s in g.SECTIONS},
            "total": score * 5, "major": list(major), "hints": hints}


def knows(skill="pattern", n=10, ok=10):
    return [sk.concept(skill, f"q{i}", i < ok, datetime(2026, 11, 1)) for i in range(n)]


def test_levels_require_order():
    lv = sk.levels([ev("exam", 20, f"c{i}", f"S{i}") for i in range(5)], date(2026, 12, 2))["pattern"]
    assert lv.level is None                       # 沒有概念題，就算考試高分也不顯示能應用
    lv = sk.levels(knows(ok=7), date(2026, 12, 2))["pattern"]
    assert not lv.know and "答對 7 題" in lv.next_step


def test_full_path_to_apply_and_stale_and_demote():
    log = knows() + [ev("practice", 17, hints=1)] * 3
    assert sk.levels(log, date(2026, 12, 2))["pattern"].level == "能解釋"
    log += [ev("exam", 18, "a", "TW:2330"), ev("exam", 17, "b", "US:AAPL"), ev("exam", 16, "c", "US:AAPL")]
    lv = sk.levels(log, date(2026, 12, 2))["pattern"]
    assert lv.level == "能應用" and not lv.stale
    assert sk.levels(log, date(2027, 2, 1))["pattern"].stale
    demoted = sk.levels(log + [ev("exam", 10, "d"), ev("exam", 11, "e")], date(2026, 12, 2))["pattern"]
    assert demoted.level == "能解釋" and demoted.demoted


def test_practice_with_many_hints_does_not_count():
    log = knows() + [ev("practice", 20, hints=2)] * 5
    assert sk.levels(log, date(2026, 12, 2))["pattern"].level == "知道"


def test_related_major_error_blocks_apply():
    log = knows("risk") + [ev("practice", 18)] * 3 + [ev("exam", 18, c, s) for c, s in (("a", "A"), ("b", "B"), ("c", "B"))]
    assert sk.levels(log, date(2026, 12, 2))["risk"].level == "能應用"
    log.append(ev("exam", 18, "d", "B", major=["wrong_side"]))
    assert sk.levels(log, date(2026, 12, 2))["risk"].level == "能解釋"


def test_export_import_roundtrip_and_validation():
    log = knows() + [ev("exam", 18)]
    back = sk.load(sk.dump(log))
    assert back == log and sk.merge(log, back) == sorted(log, key=lambda e: e["at"])
    for bad in ("not json", '{"format": "x", "log": []}', '{"format": "%s", "log": [{"type": "hack", "at": "2026-01-01"}]}' % sk.FORMAT):
        with pytest.raises(ValueError):
            sk.load(bad)


# ---- 頭肩 ----
from core.academy import hs  # noqa: E402
from tests.test_academy_hs import TOP  # noqa: E402


def hs_ref(points=TOP):
    d = series(points)
    p5 = [p for k, p in hs.candidates(d) if k == "hs_top"][0]
    return d, ref_dict(hs.reference(d, p5, len(d) - 1, True))


def hs_perfect(ref):
    a = perfect(ref)
    a.slope = ref["slope"]
    a.evidence = {"prior", "head", "shoulders", "legs", "neck", "broke"}
    a.note = "頭比兩肩高，收盤跌破頸線；收盤站回頭部之上就放棄"
    return a


def test_hs_perfect_answer_scores_100():
    d, ref = hs_ref()
    assert ref["neck_pts"] and len(ref["pivots"]) == 5
    r = g.grade(hs_perfect(ref), ref, d, family="hs_top")
    assert r.total == 100 and r.passed, [(i.label, i.got, i.why) for i in r.items if i.got < i.full]


def test_hs_reversed_and_slope():
    d, ref = hs_ref([(0, 80), (60, 110), (75, 100), (90, 118), (105, 102.2), (120, 111), (150, 88)])
    assert ref["slope"] == "向上"
    a = hs_perfect(ref); a.slope = "水平"
    assert g.grade(a, ref, d).sections["頸線與重要位置"] == 16
    a = hs_perfect(ref); a.pattern = "hs_bottom"
    assert "reversed" in g.grade(a, ref, d).major
    a = hs_perfect(ref); a.pattern = "double_top"        # 同方向但型態不同：不是重大錯誤，只是名稱不對
    r = g.grade(a, ref, d)
    assert "reversed" not in r.major and r.sections["型態辨識"] == 8


def test_hs_invalid_must_be_above_confirm_for_top():
    d, ref = hs_ref()
    a = hs_perfect(ref); a.invalid = ref["confirm"] - 3
    assert "wrong_side" in g.grade(a, ref, d).major


def test_hs_lookalike_and_family_evidence():
    d, ref = hs_ref([(0, 80), (60, 110), (75, 100), (90, 111), (105, 100.5), (120, 110.5), (145, 88)])
    assert not ref["valid"] and not ref["checks"]["head"]
    a = g.Answer(pattern=g.NONE, rule=g.RULES[0], volume=g.VOLUME[2], role=g.ROLES[0], evidence={"prior", "shoulders"}, note="頭不夠高，不是頭肩頂")
    r = g.grade(a, ref, d, family="hs_top")
    assert r.passed and set(r.truth) == {e.id for e in g.evidence_list("hs_top")}
    assert set(g.truth(None, d, "hs_top")) == set(r.truth)


# ---- 三角形 ----
from core.academy import tri  # noqa: E402
from tests.test_academy_tri import ASC  # noqa: E402

SYM = [(0, 100), (20, 112), (35, 100), (50, 109), (65, 103), (85, 118)]


def tri_ref(points, kind):
    d = series(points)
    p4 = max((p for k, p in tri.candidates(d) if k == kind), key=lambda p: p[-1].i)
    return d, ref_dict(tri.reference(d, p4, len(d) - 1, kind))


def tri_perfect(ref):
    a = perfect(ref)
    a.neck, a.slope = None, None
    a.upper, a.lower, a.upper_slope, a.lower_slope = ref["upper"], ref["lower"], ref["upper_slope"], ref["lower_slope"]
    a.direction = {"up": "向上", "down": "向下"}.get(ref["direction"], "尚未突破")
    a.evidence = {"highs", "lows", "span", "legs", "broke"}
    a.note = "高點水平、低點墊高，收盤越過上邊界；跌破下邊界就放棄"
    return a


def test_tri_perfect_answers_score_100():
    for pts, kind in ((ASC, "tri_asc"), ([(t, 210 - p) for t, p in ASC], "tri_desc"), (SYM, "tri_sym")):
        d, ref = tri_ref(pts, kind)
        r = g.grade(tri_perfect(ref), ref, d, family="tri_asc")
        assert r.total == 100 and r.passed, (kind, [(i.label, i.got, i.why) for i in r.items if i.got < i.full])


def test_tri_sym_wrong_direction_and_reversal_rules():
    d, ref = tri_ref(SYM, "tri_sym")
    a = tri_perfect(ref); a.direction = "向下"
    assert g.grade(a, ref, d).sections["型態辨識"] == 16
    a = tri_perfect(ref); a.pattern = "tri_asc"           # 對稱答成上升：名稱錯，但不是方向弄反
    assert "reversed" not in g.grade(a, ref, d).major
    d2, ref2 = tri_ref(ASC, "tri_asc")
    a = tri_perfect(ref2); a.pattern = "tri_desc"
    assert "reversed" in g.grade(a, ref2, d2).major


def test_tri_lower_confirm_above_upper_is_wrong_side():
    d, ref = tri_ref(SYM, "tri_sym")
    a = tri_perfect(ref); a.invalid = ref["confirm"] + 1
    r = g.grade(a, ref, d)
    assert "wrong_side" in r.major and any(i.label == "下方確認價" for i in r.items)


def test_tri_boundaries_scored_separately():
    d, ref = tri_ref(ASC, "tri_asc")
    a = tri_perfect(ref); a.lower = None; a.upper_slope = "向下"
    assert g.grade(a, ref, d).sections["頸線與重要位置"] == 20 - 5 - 2


# ---- 楔形 ----
from core.academy import wedge  # noqa: E402
from tests.test_academy_wedge import RISE  # noqa: E402


def wedge_ref(points, kind, end=55):
    d = series(points)
    p4 = min((p for k, p in wedge.candidates(d) if k == kind), key=lambda p: abs(p[-1].i - end))
    return d, ref_dict(wedge.reference(d, p4, len(d) - 1, kind))


def test_wedge_perfect_answers_and_reversal():
    for pts, kind in ((RISE + [(75, 97)], "wedge_rise"), ([(t, 210 - p) for t, p in RISE + [(75, 97)]], "wedge_fall")):
        d, ref = wedge_ref(pts, kind)
        a = tri_perfect(ref)
        a.evidence = {"highs", "lows", "converge", "legs", "broke"}
        r = g.grade(a, ref, d, family="wedge_rise")
        assert r.total == 100 and r.passed, (kind, [(i.label, i.got, i.why) for i in r.items if i.got < i.full])
    d, ref = wedge_ref(RISE + [(75, 97)], "wedge_rise")
    a = tri_perfect(ref); a.pattern = "wedge_fall"
    assert "reversed" in g.grade(a, ref, d).major
    a = tri_perfect(ref); a.invalid = ref["confirm"] - 2        # 上升楔形的失效價要在確認價上方
    assert "wrong_side" in g.grade(a, ref, d).major


def test_wedge_channel_answered_as_none_passes():
    d, ref = wedge_ref([(0, 105), (10, 100), (25, 110), (40, 105), (55, 115), (75, 97)], "wedge_rise")
    assert not ref["valid"]
    a = g.Answer(pattern=g.NONE, rule=g.RULES[0], volume=g.VOLUME[2], role=g.ROLES[0], evidence={"highs", "lows"}, note="兩線平行，是通道不是楔形")
    assert g.grade(a, ref, d, family="wedge_rise").passed


# ---- 旗形 ----
from core.academy import flag  # noqa: E402
from tests.test_academy_flag import BULL  # noqa: E402


def flag_ref(points, kind):
    d = series(points)
    got = [p for k, p in flag.candidates(d) if k == kind]
    p5 = max(got, key=lambda p: abs(p[1].price - p[0].price))
    return d, ref_dict(flag.reference(d, p5, len(d) - 1, kind))


def test_flag_perfect_answers_and_reversal():
    for pts, kind in ((BULL + [(55, 126)], "flag_bull"), ([(t, 220 - p) for t, p in BULL + [(55, 126)]], "flag_bear")):
        d, ref = flag_ref(pts, kind)
        a = tri_perfect(ref)
        a.evidence = {"pole", "face", "shallow", "drift", "broke"}
        r = g.grade(a, ref, d, family="flag_bull")
        assert r.total == 100 and r.passed, (kind, [(i.label, i.got, i.why) for i in r.items if i.got < i.full])
    d, ref = flag_ref(BULL + [(55, 126)], "flag_bull")
    a = tri_perfect(ref); a.pattern = "flag_bear"
    assert "reversed" in g.grade(a, ref, d).major


# ---- 矩形 ----
from core.academy import rect  # noqa: E402
from tests.test_academy_rect import BOX  # noqa: E402


def test_rect_perfect_and_direction():
    d = series(BOX + [(75, 120)])
    p4 = min((p for _, p in rect.candidates(d)), key=lambda p: abs(p[-1].i - 60))
    ref = ref_dict(rect.reference(d, p4, len(d) - 1))
    a = tri_perfect(ref)
    a.evidence = {"highs", "lows", "span", "legs", "broke"}
    r = g.grade(a, ref, d, family="rect")
    assert r.total == 100 and r.passed, [(i.label, i.got, i.why) for i in r.items if i.got < i.full]
    assert any(i.label == "上方確認價" for i in r.items) and any(i.label == "下方確認價" for i in r.items)
    a.direction = "向下"
    assert g.grade(a, ref, d, family="rect").sections["型態辨識"] == 16


def test_stage_records_roundtrip_and_do_not_change_levels():
    stage = {"type": "stage", "stage": 1, "at": "2026-12-03T10:00:00", "avg": 85.0, "passed": True, "cases": ["a"], "major": []}
    log = knows() + [stage]
    assert sk.load(sk.dump(log)) == log
    assert sk.levels(log, date(2026, 12, 3))["pattern"].level == sk.levels(knows(), date(2026, 12, 3))["pattern"].level


def test_stage_pattern_helpers():
    from academy_lessons import STAGE1, needs_boundaries, pivots_needed
    assert len(STAGE1.patterns) == 12 and len(set(STAGE1.patterns)) == 12
    assert pivots_needed("double_top") == 3 and pivots_needed("hs_bottom") == 5 and pivots_needed("tri_sym") == 4 and pivots_needed("flag_bull") == 5
    assert needs_boundaries("rect") and needs_boundaries("wedge_fall") and not needs_boundaries("hs_top") and not needs_boundaries(None)
