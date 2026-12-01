"""操盤手訓練、名詞解釋、總覽白話、焦點股全部列出（離線，人工資料）。"""
import re

import numpy as np
import pandas as pd
import pytest

from core import training as tr
from glossary_data import CATS, TERMS, search
from training_content import MODULES


# ---- 計算 --------------------------------------------------------------------
def test_expectancy_examples_in_the_lesson_are_correct():
    assert tr.expectancy(0.7, 0.3) == pytest.approx(-0.09) and tr.expectancy(0.4, 2) == pytest.approx(0.2)
    assert tr.expectancy(0.3, 3) == pytest.approx(0.2) and tr.breakeven_win_rate(2) == pytest.approx(1 / 3)


def test_recovery_table_is_correct():
    for loss, need in ((10, 11), (20, 25), (50, 100), (80, 400)):
        assert round((1 / (1 - loss / 100) - 1) * 100) == need


def test_simulation_is_reproducible_and_bounded():
    a = tr.simulate(0.4, 2, 0.01)
    assert (a == tr.simulate(0.4, 2, 0.01)).all() and a.shape == (300, 101) and (a > 0).all()
    assert (tr.max_drawdown(tr.simulate(0.4, 2, 0.1)) <= 0).all()
    assert np.median(tr.max_drawdown(tr.simulate(0.4, 2, 0.1))) < np.median(tr.max_drawdown(a))


def test_position_size_matches_formula_and_rejects_bad_input():
    assert tr.position_size(1_000_000, 1, 50) == 200
    assert tr.position_size(1_000_000, 1, 0) == tr.position_size(0, 1, 5) == tr.position_size(1, 1, float("nan")) == 0


def frame(n=400, seed=1):
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + r.normal(0, 0.02, n))
    o = c * (1 + r.normal(0, 0.005, n))
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * 0.99, "Close": c, "Volume": 1000.0}, index=pd.bdate_range("2024-01-01", periods=n))


def test_scene_hides_the_future_and_rescales_to_100():
    d = frame()
    s = tr.scene(d, 5)
    assert len(s.visible) == tr.LOOKBACK and len(s.future) == tr.HOLD and s.visible.index[-1] < s.future.index[0]
    assert s.visible["Close"].iloc[-1] == pytest.approx(100) and s.decision == s.visible.index[-1]
    assert s.n == pytest.approx(tr.atr(d).loc[s.decision] * 100 / d["Close"].loc[s.decision])
    assert tr.scene(frame(100), 1) is None


def scene_with(rows):
    vis = frame(120).tail(tr.LOOKBACK)
    fut = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=pd.bdate_range("2026-01-01", periods=len(rows)))
    return tr.Scene(vis, fut, 2.0, vis.index[0], vis.index[-1])


def test_resolve_stop_gap_and_time_exit():
    calm = [(100, 101, 99, 100)] * 19 + [(100, 109, 99, 108)]
    assert tr.resolve(scene_with(calm), "做多", 2).r == pytest.approx(2)            # 4 元風險、賺 8
    assert tr.resolve(scene_with(calm), "做空", 2).reason == "碰到停損"              # 最高 109 > 104
    stop = [(100, 101, 95, 96)] + calm[:19]
    assert tr.resolve(scene_with(stop), "做多", 2).r == -1
    gap = [(100, 101, 99, 100), (90, 91, 89, 90)] + calm[:18]
    o = tr.resolve(scene_with(gap), "做多", 2)
    assert o.r == pytest.approx(-2.5) and "跳空" in o.reason
    assert tr.resolve(scene_with(calm), "不做", 2).r == 0


def test_stats_counts_only_entered_trades():
    s = tr.stats([1.0, None, -1.0, -1.5, 2.0])
    assert s["n"] == 4 and s["win"] == 50 and s["losing_streak"] == 2 and s["over_loss"] == 1 and tr.stats([None]) == {"n": 0}


# ---- 內容 --------------------------------------------------------------------
def test_every_module_is_complete_and_gives_no_trading_advice():
    assert len({m.key for m in MODULES}) == len(MODULES) == 9
    for m in MODULES:
        assert m.goal and m.why and len(m.body) > 100 and m.task and m.quiz
        for q in m.quiz:
            assert q.answer in q.options and len(set(q.options)) == len(q.options) >= 2 and q.why
        assert not re.search(r"保證(獲利|賺)|穩賺|必漲|建議(買進|賣出)|目標價(為|是)", m.body)
        assert all(u.startswith("https://") for _, u in m.sources)


def test_glossary_has_full_names_and_search():
    assert len(TERMS) >= 80 and len({t.zh for t in TERMS}) == len(TERMS) and {t.cat for t in TERMS} == set(CATS)
    assert all(t.en and t.mean and t.read for t in TERMS)
    rsi = search("rsi")[0]
    assert rsi.en == "Relative Strength Index" and rsi.zh == "相對強弱指標"
    assert search("本益比")[0].abbr == "P/E" and not search("不存在的詞") and all(t.cat == "財報" for t in search("", "財報"))


# ---- 總覽白話 ------------------------------------------------------------------
def test_overview_has_plain_words_for_judged_signals():
    import overview_ui
    from core import overview as ov
    from tests.test_learning import TSMC, make
    b = make(TSMC)
    judged = [s for f in b.overview.facets for s in f.signals if s.kind != ov.NOTE]
    assert judged and all(overview_ui.plain(s.text, s.kind) for s in judged)
    for t in ("月營收年增 +59.7%", "財報營收年增 -2.9%", "每股盈餘年增 -47.1%", "毛利率 66.4%（去年同期 59.5%）", "自由現金流 -49.6 億元", "外資近 20 日買賣超 -208,192 張",
              "加權指數低於季線 6.6%", "融券（放空）較上期 +12.0%", "本益比在近 5 年的 90% 位置（80% 以上偏貴、20% 以下偏低）"):
        assert overview_ui.plain(t), t


def test_good_and_bad_words_differ_for_the_same_number():
    import overview_ui as u
    from core import overview as ov
    assert u.plain("毛利率 66.4%（去年同期 59.5%）", ov.PLUS) != u.plain("毛利率 50.0%（去年同期 59.5%）", ov.MINUS)
    assert u.plain("外資近 20 日買賣超 -197,639 張", ov.MINUS) == "外資賣的比買的多"


def test_headline_is_plain_and_never_a_verdict():
    import overview_ui
    from tests.test_overview import make as mk
    text = overview_ui.headline(mk({"技術面": (0, 4), "財報與評價": (5, 0), "新聞": (0, 0)}))
    assert "公司獲利" in text and "股價走勢" in text and "不一致" in text and not re.search(r"值得|建議|買進|賣出", text)


def test_focus_list_is_not_cut_to_eight():
    from core import screener
    assert screener.MAX_PICKS >= 100
