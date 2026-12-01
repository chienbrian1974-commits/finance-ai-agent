"""供應鏈資料完整性與報價解析（離線）。價格為測試用人工資料。"""
from datetime import datetime, timezone

import pandas as pd
import pytest

from core import supply_chain as sc
from core.instruments import load_master


def test_every_relation_has_source_and_known_companies():
    master = load_master()
    for r in sc.relations():
        assert r["source"] in sc.sources(), r
        assert r["supplier"] != r["customer"]
        for key in (r["supplier"], r["customer"]):
            market, code = key.split(":")
            assert key in sc.companies() and (market not in ("TW", "US") or code in master[market]), key
            assert key not in sc.ALIAS            # ADR 一律用台股代號，避免同一家公司出現兩次
    for s in sc.sources().values():
        assert s.url.startswith("https://") and s.type in ("公司文件", "媒體報導")


def test_no_source_is_copied_from_restricted_platforms():
    assert not any("tpex" in s.url or "finmind" in s.url for s in sc.sources().values())


def test_same_relation_reads_both_ways():
    assert any(p.company.key == "JP:6752" and p.items == ["電池芯"] for p in sc.upstream("US:TSLA"))
    assert any(p.company.key == "US:NVDA" for p in sc.downstream("TW:2330"))
    assert sc.resolve("US:TSM") == "TW:2330" and sc.resolve("TW:1101") is None


def test_media_only_relation_is_not_marked_official():
    p = {x.company.key: x for x in sc.upstream("US:TSLA")}
    assert p["JP:6752"].official and not p["TW:1536"].official


def test_second_tier_never_contains_the_company_or_first_tier():
    t1 = {p.company.key for p in sc.upstream("US:TSLA")} | {"US:TSLA"}
    assert all(p.company.key not in t1 for p, _ in sc.second_tier("US:TSLA"))


def _raw(sym, closes, adj, last="2026-12-01"):
    idx = pd.bdate_range(end=last, periods=len(closes))
    df = pd.DataFrame({"Close": closes, "Adj Close": adj}, index=idx, dtype=float)
    df.columns = pd.MultiIndex.from_product([[sym], df.columns])
    return df


NOW = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)      # 台北 11:00、東京 12:00、紐約前一天晚上


def test_price_uses_adjusted_change_and_flags_intraday():
    c = {"TW:2330": sc.companies()["TW:2330"]}
    p = sc.parse_prices(_raw("2330.TW", [100, 95], [95, 95]), c, NOW)["TW:2330"]     # 除息 5 元：漲跌應為 0
    assert p.close == 95 and p.change_pct == 0 and p.intraday
    late = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    assert not sc.parse_prices(_raw("2330.TW", [100, 95], [95, 95]), c, late)["TW:2330"].intraday


@pytest.mark.parametrize("raw", [_raw("2330.TW", [100], [100]), _raw("2330.TW", [100, 101], [100, 101], "2026-11-01"),
                                 _raw("X", [1, 2], [1, 2])])
def test_missing_or_stale_price_is_omitted(raw):
    assert sc.parse_prices(raw, {"TW:2330": sc.companies()["TW:2330"]}, NOW) == {}


def test_price_failure_is_reported(monkeypatch):
    import yfinance as yf
    from core.net import ProviderError, cache
    cache.clear()
    monkeypatch.setattr(yf, "download", lambda *a, **k: pd.DataFrame())
    with pytest.raises(ProviderError):
        sc.prices(["TW:2330"])
