"""題庫檔：只存代號、日期與分類（不存價格），而且每一類都有人工檢查過的題目。"""
import json

import pytest
from collections import Counter

from core.academy import cases as cs
from core.academy.structure import RULE_VERSION

ALLOWED = {"id", "symbol", "pattern", "kind", "start", "decision", "pivots", "status", "rule_version", "reviewed", "note", "lesson", "kinds"}


def test_case_file_stores_no_prices():
    raw = json.loads(cs.FILE.read_text(encoding="utf-8"))
    assert raw and all(set(c) <= ALLOWED and set(c) >= ALLOWED - {"lesson", "kinds"} for c in raw)


def test_cases_are_consistent():
    cases = cs.load()
    assert len({c.id for c in cases}) == len(cases)
    for c in cases:
        assert c.kind in cs.KINDS and c.symbol.split(":")[0] in ("TW", "US")
        assert c.start < c.decision and all(c.start <= p <= c.decision for p in c.pivots)
        assert (c.pattern == "none") == (c.kind == "none") == (not c.pivots)
        assert (c.pattern == "trend") == (c.kind in cs.TREND_KINDS) and (c.pattern == "tline") == (c.kind in cs.TLINE_KINDS)
        assert (c.pattern == "zone") == (c.kind in cs.ZONE_KINDS) and (c.pattern == "vol") == (c.kind in cs.VOL_KINDS)
        assert (c.pattern == "mtf") == (c.kind in cs.MTF_KINDS)
        assert c.pattern == "none" or len(c.pivots) == len(c.kinds or cs.PATTERNS[c.pattern][2])


@pytest.mark.parametrize("lesson", list(cs.LESSONS))
def test_enough_reviewed_cases_per_pattern(lesson):
    rev = [c for c in cs.load() if c.reviewed and c.rule_version == RULE_VERSION and c.lesson == lesson]
    by = Counter(c.pattern for c in rev)
    pats = cs.LESSONS[lesson]
    assert all(by[p] >= 8 for p in pats) and (lesson in ("trend", "tline", "zone", "vol", "mtf") or by["none"] >= 4)
    kinds = Counter((c.pattern, c.kind) for c in rev)
    if lesson in ("trend", "tline", "zone", "vol", "mtf"):  # 階段 2：各種狀態各至少 2 題
        assert all(kinds[(lesson, k)] >= 2 for k in {"trend": cs.TREND_KINDS, "tline": cs.TLINE_KINDS, "zone": cs.ZONE_KINDS,
                                                       "vol": cs.VOL_KINDS, "mtf": cs.MTF_KINDS}[lesson])
        assert {c.symbol[:2] for c in rev} == {"TW", "US"}
        return
    for p in pats:
        assert all(kinds[(p, k)] >= 2 for k in ("confirmed", "failed", "lookalike", "forming"))
    assert {c.symbol[:2] for c in rev} == {"TW", "US"}
    assert all(c.pattern in pats + ("none",) for c in rev)
