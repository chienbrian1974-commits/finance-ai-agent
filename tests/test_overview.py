"""個股總覽：規則、缺資料處理、體檢圖（離線，人工資料）。"""
import re
from datetime import datetime, timezone

import pytest

from core import overview as ov
from core import report_image
from core.ai.facts import Fact, FactSheet
from core.instruments import load_master
from core.net import ProviderError, cache


def sheet(**kw):
    s = FactSheet("2330 台積電")
    for k, v in kw.items():
        s.add(Fact(k.replace("__", "."), k, v, "", "2026-11-30", "t"))
    return s


def kinds(sig):
    return {s.text[:4]: s.kind for s in sig}


def test_rules_split_plus_minus_and_skip_missing():
    sig = ov.technical_signals(sheet(tech__ma__arrangement="空頭排列", tech__macd__hist=1.2, tech__rsi__rsi14=75.0))
    assert [s.kind for s in sig] == [ov.MINUS, ov.PLUS, ov.MINUS] and all(s.as_of for s in sig)
    assert ov.technical_signals(sheet()) == [] and ov.fundamental_signals(sheet()) == [] and ov.ownership_signals(sheet()) == []
    assert ov.fundamental_signals(sheet(fund__rev__yoy=float("nan"))) == []


def test_insider_selling_and_news_are_never_judged():
    sig = ov.ownership_signals(sheet(own__insider__sell_people=3.0))
    assert [s.kind for s in sig] == [ov.NOTE]
    assert all(s.kind == ov.NOTE for s in ov.news_signals([], datetime.now(timezone.utc)))


def make(tones):
    i = load_master()["TW"]["2330"]
    fs = []
    for name, (p, m) in tones.items():
        fs.append(ov.Facet(name, [ov.Signal(ov.PLUS, "好")] * p + [ov.Signal(ov.MINUS, "壞")] * m))
    return ov.Overview(i, fs, datetime(2026, 12, 1, tzinfo=timezone.utc))


def test_story_points_out_conflict_without_verdict():
    text = "".join(make({"技術面": (0, 4), "財報與評價": (5, 0)}).story)
    assert "不一致" in text and "公司財報偏正面" in text
    assert not re.search(r"值得(投資|買)|買進|賣出|目標價|建議", text)


def test_one_facet_failing_does_not_break_the_rest(monkeypatch):
    cache.clear()

    def boom(*a, **k):
        raise ProviderError("x", "連線失敗")

    for mod in (ov.technical, ov.fundamental, ov.ownership):
        monkeypatch.setattr(mod, "analyze", boom)
    monkeypatch.setattr(ov.news_intel, "stock_news", lambda i: [])
    monkeypatch.setattr(ov.market_index, "load_index", lambda k: (_ for _ in ()).throw(KeyError("壞格式")))
    o = ov.build(load_master()["TW"]["2330"])
    assert [f.tone for f in o.facets] == ["無法取得"] * 3 + ["只有參考資訊", "無法取得"]
    assert o.facets[0].error == "連線失敗"


@pytest.mark.skipif(report_image.font_file() is None, reason="沒有中文字型")
def test_png_renders_and_grows_with_note():
    o = make({"技術面": (3, 1), "財報與評價": (5, 0), "新聞": (0, 0)})
    o.facets[2].error = "來源逾時"
    a = report_image.render_png(o, "2,280.00 TWD", -1.2, "2026-11-30 收盤")
    b = report_image.render_png(o, "2,280.00 TWD", -1.2, "2026-11-30 收盤", "我的想法" * 60)
    assert a[:8] == b"\x89PNG\r\n\x1a\n" and len(b) > len(a)


def test_png_refuses_without_chinese_font(monkeypatch):
    monkeypatch.setattr(report_image, "FONTS", ())
    with pytest.raises(report_image.FontMissing):
        report_image.render_png(make({"技術面": (1, 0)}))
