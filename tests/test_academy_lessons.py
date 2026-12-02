"""課程內容：概念題的答案不能固定在同一個位置（打亂後仍以文字比對）。"""
import random
from collections import Counter

from academy_lessons import LESSONS


def test_concepts_are_well_formed():
    for L in LESSONS.values():
        assert len(L.concepts) == 10
        for skill, q, opts, ans, why in L.concepts:
            assert skill in ("pattern", "trend", "sr", "volume", "risk") and 0 <= ans < len(opts) and len(set(opts)) == len(opts) and why


def test_shuffled_answer_positions_vary():
    pos = Counter()
    for L in LESSONS.values():
        for i, (_, _, opts, ans, _) in enumerate(L.concepts):
            shown = opts[:]
            random.Random(f"{L.key}-0-{i}").shuffle(shown)
            pos[shown.index(opts[ans])] += 1
    assert len(pos) >= 3 and max(pos.values()) < 0.6 * sum(pos.values())
