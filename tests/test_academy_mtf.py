"""階段 2.5 多週期分析（離線；合成資料）。"""
import numpy as np
import pandas as pd

from core.academy import mtf
from core.academy.structure import prepare


def daily(points, seed=1):
    xs, ys = zip(*points)
    c = np.interp(np.arange(xs[-1] + 1), xs, ys) + np.random.default_rng(seed).normal(0, 0.3, xs[-1] + 1)
    o = np.r_[c[0], c[:-1]]
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + 0.6, "Low": np.minimum(o, c) - 0.6, "Close": c, "Volume": 1000.0},
                     index=pd.bdate_range("2022-01-03", periods=len(c)))
    return prepare(d)


# 週線：兩年一路墊高的大波段；最後幾週日線回檔
BIG_UP = [(0, 50), (60, 80), (100, 65), (170, 100), (210, 85), (280, 125), (330, 110), (400, 150), (430, 141), (445, 146), (460, 135), (470, 139.5)]


def test_weekly_resample_and_trend():
    d = daily(BIG_UP)
    w = mtf.weekly(d)
    assert len(w) > 90 and w.index[-1] >= d.index[-1] and (w["High"] >= w["Low"]).all()
    r = mtf.reference(d, len(d) - 1)
    assert r is not None and r.week == "上升" and r.day == "下降" and r.rel == "衝突"   # 週線向上、日線回檔：衝突


def test_relation_rules():
    assert mtf.relation("上升", "上升") == "一致"
    assert mtf.relation("上升", "下降") == "衝突"
    assert mtf.relation("盤整／轉折中", "下降") == "至少一方盤整"


def test_grade_perfect_and_reversed():
    d = daily(BIG_UP)
    ref = mtf.reference(d, len(d) - 1).shifted(0, 1.0)
    a = mtf.MtfAnswer(week=ref["week"], day=ref["day"], rel=ref["rel"], evidence={k for k, v in ref["truth"].items() if v},
                      write=mtf.WRITE[0], note="週線向上，日線回檔中")
    r = mtf.grade(a, ref)
    assert r.total == 100 and r.passed, [(i.label, i.got, i.why) for i in r.items if i.got < i.full]
    a.week = "下降"
    assert "reversed" in mtf.grade(a, ref).major
    a = mtf.MtfAnswer(week=ref["week"], day=ref["day"], rel=ref["rel"], write=mtf.WRITE[2])
    assert "predict" in mtf.grade(a, ref).major
