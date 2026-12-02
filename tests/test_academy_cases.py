"""題庫檔：只存代號、日期與分類（不存價格），而且每一類都有人工檢查過的題目。"""
import json
from collections import Counter

from core.academy import cases as cs
from core.academy.structure import RULE_VERSION

ALLOWED = {"id", "symbol", "pattern", "kind", "start", "decision", "pivots", "status", "rule_version", "reviewed", "note"}


def test_case_file_stores_no_prices():
    raw = json.loads(cs.FILE.read_text(encoding="utf-8"))
    assert raw and all(set(c) == ALLOWED for c in raw)


def test_cases_are_consistent():
    cases = cs.load()
    assert len({c.id for c in cases}) == len(cases)
    for c in cases:
        assert c.kind in cs.KINDS and c.symbol.split(":")[0] in ("TW", "US")
        assert c.start < c.decision and all(c.start <= p <= c.decision for p in c.pivots)
        assert (c.pattern == "none") == (c.kind == "none") == (not c.pivots)


def test_enough_reviewed_cases_per_pattern():
    rev = [c for c in cs.load() if c.reviewed and c.rule_version == RULE_VERSION]
    by = Counter(c.pattern for c in rev)
    assert by["double_bottom"] >= 8 and by["double_top"] >= 8 and by["none"] >= 4
    kinds = Counter((c.pattern, c.kind) for c in rev)
    for p in ("double_bottom", "double_top"):
        assert all(kinds[(p, k)] >= 3 for k in ("confirmed", "failed", "lookalike", "forming"))
    assert {c.symbol[:2] for c in rev} == {"TW", "US"}
