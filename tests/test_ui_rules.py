"""設計規則：不用 emoji 當圖示、頁面不寫死色碼、漲跌顏色與用字依市場。"""
import re
from pathlib import Path

import pandas as pd
import pytest

from design.tokens import GREEN, RED

ROOT = Path(__file__).resolve().parent.parent
PAGES = [p for p in sorted(ROOT.glob("*.py")) if p.name not in ("test_setup.py", "config.py")]
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿]")


@pytest.mark.parametrize("p", PAGES, ids=lambda p: p.name)
def test_pages_have_no_emoji_icons_or_hardcoded_colors(p):
    text = p.read_text()
    assert not EMOJI.search(text)
    assert not re.search(r"#[0-9a-fA-F]{6}\b", text)


def frame(market):
    d = pd.DataFrame({"Open": [1.0], "High": [3.0], "Low": [0.5], "Close": [2.0]}, index=pd.to_datetime(["2026-12-01"]))
    d.attrs["market"] = market
    return d


def test_lesson_colors_and_words_follow_market():
    import lessons
    assert lessons.colors_of(frame("TW")) == (RED, GREEN) and lessons.colors_of(frame("US")) == (GREEN, RED)
    assert lessons.words_of(frame("US")) == ("綠", "紅") and lessons.colors_of(pd.DataFrame()) == (RED, GREEN)
    assert lessons.classify_candle(1, 3, 0.5, 2, ("綠", "紅"))[0].startswith("綠 K（收盤 > 開盤")
    assert lessons.base_fig(frame("US")).data[0].increasing.fillcolor == GREEN


def test_supply_map_colors_each_company_by_its_own_market():
    import supply_ui
    from core import supply_chain as sc
    from datetime import date
    up = sc.Price(10, 1.0, date(2026, 12, 1), False)
    cs = sc.companies()
    assert supply_ui._color(cs["US:TSLA"], up) == GREEN and supply_ui._color(cs["TW:2330"], up) == supply_ui._color(cs["KR:005930"], up) == RED
    fig = supply_ui.build_map("US:TSLA", sc.upstream("US:TSLA"), [], [], {"US:TSLA": up, "JP:6752": up})
    assert {a.bgcolor for a in fig.layout.annotations if a.bgcolor and "Tesla" in a.text} == {GREEN}


def test_index_cards_use_market_colors_and_report_errors():
    import market_overview as mo
    from core import market_index as mi
    from tests.test_market_index import DATES, bars
    us = mi.IndexSnapshot(mi.INDICES["GSPC"], bars("GSPC", [1, 2, 3], DATES))
    tw = mi.IndexSnapshot(mi.INDICES["TAIEX"], bars("TAIEX", [1, 2, 3], DATES))
    vix = mi.IndexSnapshot(mi.INDICES["VIX"], bars("VIX", [1, 2, 3], DATES))
    assert mo._quote(us)["color"] == GREEN and mo._quote(tw)["color"] == RED and mo._quote(vix)["color"] not in (RED, GREEN)
    assert mo._quote(mi.IndexSnapshot(mi.INDICES["GSPC"], error="連線失敗"))["error"] == "連線失敗"
