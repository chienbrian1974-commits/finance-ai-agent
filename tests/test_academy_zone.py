"""階段 2.3 支撐壓力區與角色互換（離線；合成資料）。"""
from core.academy import zone as zn
from tests.test_academy_structure import series

# 兩次在 100 附近止跌（支撐），之後漲上去
SUPPORT = [(0, 112), (15, 100), (30, 110), (45, 100.4), (60, 109), (75, 114)]
# 先在 110 附近兩次受壓，突破後回測 110 止跌（角色互換：壓力→支撐）
FLIPPED = [(0, 100), (15, 110), (30, 102), (45, 110.2), (58, 104), (72, 118), (85, 110.5), (100, 120)]


def at_end(points):
    d = series(points)
    return d, zn.reference(d, len(d) - 1)


def test_support_zone():
    _, r = at_end(SUPPORT)
    assert r.role == "支撐" and r.touches >= 2 and not r.flip and r.lower <= 100.5 <= r.upper + 1


def test_role_reversal():
    _, r = at_end(FLIPPED)
    assert r.role == "支撐" and r.flip and r.members[0][2] == "H" and r.truth["flip"]


def test_resistance_is_mirror():
    _, r = at_end([(t, 220 - p) for t, p in SUPPORT])
    assert r.role == "壓力" and r.truth["above"]


def answer(ref):
    return zn.ZoneAnswer(upper=ref["upper"], lower=ref["lower"], touches=zn.touches_label(ref["touches"]), role=ref["role"],
                         flip=zn.FLIP[0] if ref["flip"] else zn.FLIP[1], evidence={k for k, v in ref["truth"].items() if v},
                         risk=zn.RISKS[0], note="兩次止跌的區域，收盤跌破下界就失效")


def test_grade_perfect_and_errors():
    for pts in (SUPPORT, FLIPPED):
        _, r = at_end(pts)
        ref = r.shifted(0, 1.0)
        res = zn.grade(answer(ref), ref)
        assert res.total == 100 and res.passed, [(i.label, i.got, i.why) for i in res.items if i.got < i.full]
    a = answer(ref); a.role = "壓力"
    assert "reversed" in zn.grade(a, ref).major
    a = answer(ref); a.upper, a.lower = ref["upper"] + 10 * ref["atr"], ref["lower"] - 10 * ref["atr"]
    assert zn.grade(a, ref).sections["區域位置"] == 14          # 中心對、但寬到不合理
    a = answer(ref); a.risk = zn.RISKS[2]
    assert "predict" in zn.grade(a, ref).major


def test_old_resistance_below_price_counts_as_flip():
    # 兩次在 110 受壓，之後直接突破上去、還沒回測：現在在價格下方，曾經是壓力
    _, r = at_end([(0, 100), (15, 110), (30, 102), (45, 110.2), (58, 104), (75, 122)])
    assert r.role == "支撐" and r.flip and set(r.members[i][2] for i in range(len(r.members))) == {"H"}


def test_zone_broken_then_recovered_is_skipped():
    _, r = at_end(SUPPORT[:-1] + [(70, 94), (85, 112)])
    assert r is None or r.lower > 100.5         # 支撐被跌破又收復：不會再把 100 這個區域當成乾淨的支撐
