"""導覽、跳轉與舊分享連結（離線：各頁內容換成標記文字，不抓資料）。"""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGES = {"market": ("market_overview", "render_overview"), "focus": ("focus", "render_focus"), "research": ("research", "render_research"),
         "ai": ("ai_research", "render_ai_research"), "supply": ("supply_ui", "render_supply_chain"), "learn": ("learning_center", "render_learning_center")}


@pytest.fixture
def app(monkeypatch):
    import importlib

    for key, (mod, fn) in PAGES.items():
        monkeypatch.setattr(importlib.import_module(mod), fn, lambda *a, _k=key: st.header(f"PAGE {_k}"))
    return lambda: AppTest.from_file(APP, default_timeout=30)


def shown(at):
    assert not at.exception, at.exception
    return [h.value for h in at.header]


def test_default_page_is_market(app):
    assert shown(app().run()) == ["PAGE market"]


@pytest.mark.parametrize("key", list(PAGES))
def test_every_page_is_reachable(app, key):
    at = app()
    at.session_state["nav_to"] = (key, {})
    assert shown(at.run()) == [f"PAGE {key}"]


def test_old_share_link_opens_research_with_symbol(app):
    at = app()
    at.query_params["symbol"] = "US:TSLA"
    assert shown(at.run()) == ["PAGE research"] and at.query_params["symbol"] in ("US:TSLA", ["US:TSLA"])


def test_jump_buttons_set_target_and_stock(app, monkeypatch):
    import market_overview
    from design.nav import open_chain, open_stock

    def page(*a):
        st.button("go", key="go", on_click=open_stock, args=("TW:2330",))
        st.button("chain", key="chain", on_click=open_chain, args=("US:TSLA",))
    monkeypatch.setattr(market_overview, "render_overview", page)
    at = app().run()
    at.button(key="go").click().run()
    assert shown(at) == ["PAGE research"] and at.session_state["research_symbol"] == "TW:2330"
    assert at.query_params["symbol"] in ("TW:2330", ["TW:2330"])
    at = app().run()
    at.button(key="chain").click().run()
    assert shown(at) == ["PAGE supply"] and at.session_state["sc_company"] == "US:TSLA"


def test_one_broken_page_shows_message_not_traceback(app, monkeypatch):
    import focus
    monkeypatch.setattr(focus, "render_focus", lambda: 1 / 0)
    at = app()
    at.session_state["nav_to"] = ("focus", {})
    at.run()
    assert not at.exception and "ZeroDivisionError" in at.error[0].value


def test_change_colors_follow_market():
    from design import tokens as t
    assert t.up_down("TW") == t.up_down("KR") == t.up_down("JP") == t.up_down("CN") == (t.RED, t.GREEN)
    assert t.up_down("US") == (t.GREEN, t.RED)
    assert t.change_name("TW", 1) == t.change_name("US", -1) == "red" and t.change_name("US", 1) == "green"
    assert t.change_name("TW", 0) == t.change_name("US", None) == t.change_name("US", float("nan")) == "gray"
    assert t.delta_mode("TW") == "inverse" and t.delta_mode("US") == "normal"
    assert t.legend("TW", "US") == "台股紅漲綠跌、美股綠漲紅跌" and t.legend("US") == "美股綠漲紅跌"


def test_no_secret_in_theme_config():
    text = (Path(APP).parent / ".streamlit" / "config.toml").read_text().lower()
    assert "key" not in text and "password" not in text and "token" not in text.replace("tokens.py", "")
    assert ".streamlit/secrets.toml" in (Path(APP).parent / ".gitignore").read_text()


def test_bitcoin_is_gone_from_the_site():
    import ast
    root = Path(APP).parent
    for p in [*root.glob("*.py"), *(root / "core").rglob("*.py"), *(root / "design").glob("*.py")]:
        if p.name == "test_setup.py":       # 環境檢查工具，不是網站
            continue
        text = p.read_text()
        assert "load_btc" not in text and "BTC/USDT" not in text, p
        names = {a.name for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Import) for a in n.names}
        assert "ccxt" not in names, p


def test_sidebar_pages_and_hidden_chart_tool(app):
    at = app().run()
    shown(at)
    side = " ".join(m.value for m in at.sidebar.markdown) + " ".join(c.value for c in at.sidebar.caption)
    assert "台股" in side and "美股" in side and "抓取時間" in side and "BTC" not in side
    text = Path(APP).read_text()
    assert text.count('visibility="hidden"') == 1


@pytest.mark.parametrize("now,market,expect", [
    ("2026-12-02T15:00", "US", "盤中"), ("2026-12-02T13:00", "US", "盤前"), ("2026-12-02T22:00", "US", "已收盤"), ("2026-12-05T15:00", "US", "休市"),
    ("2026-11-26T16:00", "US", "休市"), ("2026-11-27T17:00", "US", "盤中"), ("2026-11-27T18:30", "US", "已收盤")])     # 感恩節與翌日提早收盤（UTC）
def test_us_status_uses_calendar_and_early_close(now, market, expect):
    from datetime import datetime, timezone
    from design.status import market_status
    assert market_status(market, datetime.fromisoformat(now).replace(tzinfo=timezone.utc))[0] == expect


def test_tw_status_is_unknown_without_reliable_calendar(monkeypatch):
    from datetime import date, datetime, timezone
    from design import status
    now = datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc)       # 台北 10:00 週三
    monkeypatch.setattr(status, "tw_trading_days", lambda: None)
    assert status.market_status("TW", now)[0] == "未知"
    monkeypatch.setattr(status, "tw_trading_days", lambda: (date(2026, 1, 1), date(2026, 12, 1), frozenset()))
    assert status.market_status("TW", now)[0] == "未知"
    monkeypatch.setattr(status, "tw_trading_days", lambda: (date(2026, 1, 1), date(2026, 12, 31), frozenset({date(2026, 12, 2)})))
    assert status.market_status("TW", now)[0] == "盤中"
