"""階段 2.4 成交量與趨勢健康（離線；合成資料）。"""
import numpy as np

from core.academy import vol
from tests.test_academy_structure import series
from tests.test_academy_trend import UP


def with_volume(d, adv_mult, corr_mult, spike_at=None):
    r = vol.trend_reference(d, len(d) - 1)
    v = np.full(len(d), 1000.0)
    bounds = [*r.pivots, len(d) - 1]
    for a, b, k in zip(bounds, bounds[1:], r.kinds):
        v[a + 1:b + 1] = 1000 * (adv_mult if k == "L" else corr_mult)
    if spike_at is not None:
        v[spike_at] = 8000
    d = d.copy()
    d["Volume"] = v
    d["VOL20"] = d["Volume"].rolling(20).mean()
    return d


def test_healthy_weak_and_unclear():
    base = series(UP)
    healthy = vol.reference(with_volume(base, 1.6, 0.8), len(base) - 1)
    weak = vol.reference(with_volume(base, 0.8, 1.6), len(base) - 1)
    flat = vol.reference(with_volume(base, 1.0, 1.0), len(base) - 1)
    assert healthy.state == vol.STATES[0] and healthy.truth["adv_more"] and healthy.up
    assert weak.state == vol.STATES[1] and weak.truth["corr_more"]
    assert flat.state == vol.STATES[2]


def test_spike_detected_only_when_recent():
    base = series(UP)
    n = len(base) - 1
    assert vol.reference(with_volume(base, 1, 1, spike_at=n - 3), n).spike_at == n - 3
    assert vol.reference(with_volume(base, 1, 1, spike_at=n - 40), n).spike_at is None


def perfect(ref):
    return vol.VolAnswer(state=ref["state"], pivots=list(zip(ref["pivots"], ref["pivot_prices"])),
                         spike=vol.SPIKE_ANS[0] if ref["spike"] else vol.SPIKE_ANS[1], spike_read=vol.SPIKE_READ[0],
                         evidence={k for k, v in ref["truth"].items() if v}, risk=vol.RISKS[0], note="上漲段量較大，跌破關鍵價位才算破壞")


def test_grade_perfect_and_majors():
    base = series(UP)
    ref = vol.reference(with_volume(base, 1.6, 0.8), len(base) - 1).shifted(0, 1.0)
    r = vol.grade(perfect(ref), ref)
    assert r.total == 100 and r.passed, [(i.label, i.got, i.why) for i in r.items if i.got < i.full]
    a = perfect(ref); a.spike_read = vol.SPIKE_READ[1]
    assert "predict" in vol.grade(a, ref).major
    a = perfect(ref); a.evidence = a.evidence | {"down"}
    assert "reversed" in vol.grade(a, ref).major
    a = perfect(ref); a.state = vol.STATES[1]
    assert vol.grade(a, ref).sections["量價關係"] == 0
