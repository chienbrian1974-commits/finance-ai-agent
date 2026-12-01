"""大盤指數離線測試。官方列為 2026-11-30 實際錄下的回應；其餘價格為測試用人工資料。"""
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

from core import market_index as mi
from core.net import ProviderError
from core.normalize import finalize, session_index
from core.providers.base import Bars, DataKind

FETCHED = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
FMTQIK = [{"Date": "1151130", "TradeVolume": "12258192143", "TradeValue": "1044432522234", "Transaction": "3809206",
           "TAIEX": "41119.55", "Change": "1811.47"}]
TPEX = [{"Date": "20261130", "Open": "288.16", "High": "303.17", "Low": "288.16", "Close": "303.09", "Change": "17.32"}]


def bars(key, closes, dates, turnover=np.nan, partial=None):
    inst = mi.INDICES[key].instrument
    c = np.array(closes, float)
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 5.0, "turnover": turnover},
                      index=session_index(inst, dates))
    return Bars(inst, finalize(inst, df, FETCHED, partial), None, "test", FETCHED)


DATES = ["2026-11-26", "2026-11-27", "2026-11-30"]


@pytest.fixture
def sources(monkeypatch):
    def boom(*a, **k):
        raise ProviderError("x", "連線失敗")

    monkeypatch.setattr(mi._yahoo, "get_daily", boom)
    monkeypatch.setattr(mi._finmind, "get_daily", boom)
    monkeypatch.setattr(mi._official, "taiex", boom)
    monkeypatch.setattr(mi._official, "tpex", boom)
    return monkeypatch


def test_official_parsers_handle_both_date_formats():
    t, p = mi.parse_fmtqik(FMTQIK), mi.parse_tpex_index(TPEX)
    assert t.index[-1] == p.index[-1] == date(2026, 11, 30)
    assert t["close"].iloc[-1] == 41119.55 and t["turnover"].iloc[-1] == 1044432522234
    assert p["close"].iloc[-1] == 303.09


def test_taiex_uses_official_turnover_and_cross_checks(sources):
    sources.setattr(mi._yahoo, "get_daily", lambda *a, **k: bars("TAIEX", [39000, 39308.08, 41119.55], DATES))
    sources.setattr(mi._finmind, "get_daily", lambda *a, **k: bars("TAIEX", [39000, 39308.08, 41119.55], DATES, [1e11, 2e11, 3e11]))
    sources.setattr(mi._official, "taiex", lambda: mi.parse_fmtqik(FMTQIK))
    s = mi.load_index("TAIEX")
    assert s.ok and s.frame["turnover"].tolist() == [1e11, 2e11, 1044432522234]   # 官方優先、其餘用 FinMind
    assert s.frame["volume"].isna().all()                                         # Yahoo 指數成交量不採用
    assert s.change[0] == pytest.approx(1811.47) and s.change[1] == pytest.approx(4.608, abs=0.01)
    assert s.cross_check == (True, 41119.55, 41119.55)


def test_cross_check_detects_mismatch(sources):
    sources.setattr(mi._yahoo, "get_daily", lambda *a, **k: bars("TAIEX", [39000, 39308, 42000], DATES))
    sources.setattr(mi._official, "taiex", lambda: mi.parse_fmtqik(FMTQIK))
    assert mi.load_index("TAIEX").cross_check[0] is False


def test_tpex_falls_back_to_official(sources):
    sources.setattr(mi._official, "tpex", lambda: mi.parse_tpex_index(TPEX))
    s = mi.load_index("TPEx")
    assert s.ok and s.close == 303.09 and "櫃買中心" in s.bars.source and any("FinMind 無法使用" in n for n in s.notes)


def test_total_failure_is_reported_not_invented(sources):
    for key in mi.INDICES:
        s = mi.load_index(key)
        assert not s.ok and s.error and s.close is None and s.change is None and s.kind == DataKind.UNAVAILABLE


def test_rebased_starts_at_100_and_ignores_partial_bars():
    snaps = [mi.IndexSnapshot(mi.INDICES["TAIEX"], bars("TAIEX", [100, 110, 121], DATES, partial=date(2026, 11, 30))),
             mi.IndexSnapshot(mi.INDICES["GSPC"], bars("GSPC", [50, 55, 60], DATES))]
    r = mi.rebased(snaps, 100000)
    assert r.iloc[0].tolist() == [100, 100] and r["加權指數"].iloc[1] == pytest.approx(110)
    assert np.isnan(r["加權指數"].iloc[-1]) and r["S&P 500"].iloc[-1] == pytest.approx(120)


def test_reading_describes_position_only():
    s = mi.IndexSnapshot(mi.INDICES["GSPC"], bars("GSPC", list(range(100, 170)), pd.bdate_range("2026-08-24", periods=70)))
    text = "".join(mi.reading(s))
    assert "站上月線" in text and "站上季線" in text and "收盤為期間最高" in text
    assert not any(w in text for w in ("買", "賣", "將會", "預期"))
