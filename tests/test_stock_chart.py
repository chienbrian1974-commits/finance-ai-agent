"""互動圖表：資料與指標一致、設定檢查、函式庫完整性（離線）。"""
import hashlib
import json
import math
import re

import pandas as pd
import pytest

import stock_chart
from chart_data import COLUMNS, payload
from core.indicators import enrich
from core.quality import check
from price_chart import prepare
from tests.test_ai import AAPL, NOW, TSMC, synthetic_bars


@pytest.fixture(params=[TSMC, AAPL])
def case(request):
    bars, _ = check(synthetic_bars(request.param), NOW)
    d = prepare(bars.frame)
    return request.param, d, payload(d, request.param, full=False, partial=True, basis="還原價")


def test_payload_is_exactly_the_calculated_data(case):
    inst, d, p = case
    raw = enrich(d[["Open", "High", "Low", "Close", "Volume"]])
    unit = 1000 if inst.market == "TW" else 1
    assert p["t"] == [f"{x:%Y-%m-%d}" for x in d.index] and p["t"] == sorted(set(p["t"]))
    for k, name in COLUMNS.items():
        src = d[name] if name == "SMA50" else raw[name]
        for got, want in zip(p["d"][k], src):
            if pd.isna(want):
                assert got is None
            else:
                assert math.isclose(got, want / (unit if k == "v" else 1), abs_tol=0.51 if k == "v" else 1e-4)


def test_payload_is_json_and_marks_state(case):
    inst, _, p = case
    json.dumps(p, allow_nan=False)
    assert p["partial"] and not p["full"] and (p["up"] != p["down"]) and p["unit"] == ("張" if inst.market == "TW" else "股")


def test_missing_price_rows_are_dropped_not_filled():
    bars, _ = check(synthetic_bars(TSMC), NOW)
    d = prepare(bars.frame)
    d.iloc[100, d.columns.get_loc("Close")] = float("nan")
    p = payload(d, TSMC, full=False, partial=False, basis="x")
    assert len(p["t"]) == len(d) - 1 and f"{d.index[100]:%Y-%m-%d}" not in p["t"]


def test_version_changes_with_data_but_not_with_settings(case):
    inst, d, p = case
    same = payload(d, inst, full=False, partial=True, basis="還原價", prefs={"mode": "advanced"})
    assert same["version"] == p["version"]
    assert payload(d.iloc[:-1], inst, full=False, partial=True, basis="還原價")["version"] != p["version"]
    assert payload(d, inst, full=False, partial=True, basis="原始價")["version"] != p["version"]


@pytest.mark.parametrize("bad,want", [
    (None, {}), ("x", {}), ({"mode": "<script>"}, {}), ({"ind": ["rsi", "evil", 3]}, {"ind": ["rsi"]}), ({"range": "9Y"}, {}),
    ({"range": ""}, {}), ({"range": "", "dates": ["2026-01-01", "2026-02-01"]}, {"range": "", "dates": ["2026-01-01", "2026-02-01"]}),
    ({"mode": "advanced", "range": "5Y", "ind": []}, {"mode": "advanced", "range": "5Y", "ind": []})])
def test_browser_settings_are_validated(bad, want):
    assert stock_chart.clean_prefs(bad) == want


def test_vendor_library_is_the_reviewed_file():
    digest = hashlib.sha256(stock_chart.LIB.read_bytes()).hexdigest()
    assert digest in (stock_chart.HERE / "vendor" / "NOTICE.md").read_text()
    assert (stock_chart.HERE / "vendor" / "LICENSE-APACHE-2.0.txt").exists()


def test_component_never_injects_html_or_external_scripts():
    js = (stock_chart.HERE / "chart.js").read_text()
    assert not re.search(r"innerHTML|insertAdjacentHTML|document\.write|eval\(|https?://", js)
    assert "attributionLogo: true" in js


def test_ranges_and_indicators_match_the_spec():
    js = (stock_chart.HERE / "chart.js").read_text()
    assert re.findall(r'\["(1M|3M|6M|1Y|2Y|5Y|ALL)"', js) == ["1M", "3M", "6M", "1Y", "2Y", "5Y", "ALL"]
    assert 'SIMPLE = ["volume", "sma20", "sma60"]' in js
    for k in ("sma20", "sma50", "sma60", "rsi", "macd", "bb"):
        assert f'["{k}"' in js
