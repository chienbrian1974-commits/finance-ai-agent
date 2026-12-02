"""頭肩頂、頭肩底（離線；合成的教科書型態）。"""
import pytest

from core.academy import hs
from tests.test_academy_structure import series

# 上漲 → 左肩 → 谷 → 頭 → 谷 → 右肩 → 跌破
TOP = [(0, 80), (60, 110), (75, 100), (90, 118), (105, 100.5), (120, 110.5), (145, 88)]


def find(d, kind):
    return [p for k, p in hs.candidates(d) if k == kind]


def test_textbook_top_is_detected_and_confirmed():
    d = series(TOP)
    p5 = find(d, "hs_top")[0]
    r = hs.reference(d, p5, len(d) - 1, True)
    assert r.valid and r.status.startswith("已確認") and r.slope == "水平"
    assert all(r.checks.values()) and r.invalid == p5[2].price
    assert r.confirm < r.neck and r.neck_pts[0][0] == p5[1].i


def test_forming_before_breakdown_and_no_lookahead():
    d = series(TOP)
    p5 = find(d, "hs_top")[0]
    assert hs.reference(d, p5, p5[4].confirmed_at, True).status == "形成中"
    assert all(p.confirmed_at > p.i for p in p5)


def test_sloped_neck_uses_line_value():
    d = series([(0, 80), (60, 110), (75, 100), (90, 118), (105, 102.2), (120, 111), (150, 88)])
    p5 = find(d, "hs_top")[0]
    r = hs.reference(d, p5, len(d) - 1, True)
    assert r.slope == "向上" and r.valid
    assert r.neck == pytest.approx(hs.neck_at(p5, len(d) - 1))
    assert r.neck > p5[3].price          # 頸線向上延伸，決定日的頸線比 N2 高


def test_close_above_head_is_failure():
    d = series([(0, 80), (60, 110), (75, 100), (90, 118), (105, 100.5), (120, 110.5), (130, 104), (150, 125)])
    p5 = find(d, "hs_top")[0]
    assert hs.reference(d, p5, len(d) - 1, True).status == "已失效"


def test_head_not_high_enough_is_lookalike():
    d = series([(0, 80), (60, 110), (75, 100), (90, 111), (105, 100.5), (120, 110.5), (145, 88)])
    got = find(d, "hs_top")
    assert got
    r = hs.reference(d, got[0], len(d) - 1, True)
    assert not r.valid and not r.checks["head"] and r.status == "不成立"


def test_no_prior_trend_is_lookalike():
    d = series([(0, 109), (40, 109.3), (60, 110), (75, 100), (90, 118), (105, 100.5), (120, 110.5), (145, 88)])
    r = hs.reference(d, find(d, "hs_top")[0], len(d) - 1, True)
    assert not r.valid and not r.checks["prior"]


def test_steep_neck_is_lookalike():
    d = series([(0, 80), (60, 110), (75, 96), (90, 118), (105, 104), (120, 111), (145, 88)])
    r = hs.reference(d, find(d, "hs_top")[0], len(d) - 1, True)
    assert not r.valid and not r.checks["neck"]


def test_bottom_is_the_mirror():
    d = series([(t, 200 - p) for t, p in TOP])
    p5 = find(d, "hs_bottom")[0]
    r = hs.reference(d, p5, len(d) - 1, False)
    assert r.valid and r.status.startswith("已確認") and r.confirm > r.neck and r.invalid == p5[2].price


def test_noise_rarely_produces_valid_hs():
    n = 0
    for seed in range(20):
        d = series([(0, 100), (300, 100)], noise=1.5, seed=seed)
        n += sum(hs.reference(d, p, len(d) - 1, k == "hs_top").valid for k, p in hs.candidates(d))
    assert n <= 3
