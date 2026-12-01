"""線上實際發生過的錯誤：Streamlit 熱更新只重載部分模組時，快取自訂類別出現 PicklingError。"""
import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_load_prices_survives_partial_module_reload(monkeypatch):
    import ui
    from core.instruments import load_master
    from core.marketdata import PriceData
    from core.net import cache

    cache.clear()
    inst = load_master()["US"]["AAPL"]
    old = sys.modules["core.marketdata"]
    calls = []
    monkeypatch.setattr(ui, "fetch_daily", lambda i, p: calls.append(p) or PriceData(i, None, None, None))
    try:
        del sys.modules["core.marketdata"]
        importlib.import_module("core.marketdata")
        first = ui.load_prices(inst, "1mo")
        assert ui.load_prices(inst, "1mo") is first and calls == ["1mo"]
    finally:
        sys.modules["core.marketdata"] = old
        import core
        core.marketdata = old
        cache.clear()


def test_failures_are_not_cached():
    from core.net import cache, memo

    cache.clear()
    with pytest.raises(ZeroDivisionError):
        memo(("t", 1), 60, lambda: 1 / 0)
    assert memo(("t", 1), 60, lambda: 7) == 7


@pytest.mark.parametrize("name", ["ui.py", "tutor_ui.py", "research.py", "market_overview.py", "lessons.py", "overview_ui.py", "supply_ui.py", "learn_ui.py", "chat_ui.py", "infographic_ui.py", "ai_research.py", "learning_center.py", "stock_context.py"])
def test_custom_classes_are_not_pickled_by_streamlit_cache(name):
    assert "st.cache_data" not in (ROOT / name).read_text().replace("不要用 st.cache_data", "")
