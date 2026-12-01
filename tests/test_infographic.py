"""財報圖卡（離線，人工資料）。"""
import io
from datetime import date

import pandas as pd
import pytest
from PIL import Image

from core import infographic as ig
from core.analysis.common import Book, SectionReport
from core.net import ProviderError
from tests.test_learning import make

needs_font = pytest.mark.skipif(ig.font_file() is None, reason="沒有中文字型")


def bundle(rev=(100, 110, 120, 130, 150), ni=(10, 11, 12, 13, 15), gross=(50.0,) * 5, drop=()):
    b = make()
    idx = [date(2025, 9, 30), date(2025, 12, 31), date(2026, 3, 31), date(2026, 6, 30), date(2026, 9, 30)]
    q = pd.DataFrame({"營收（億元）": rev, "毛利率%": gross, "營業利益率%": gross, "淨利率%": gross, "EPS（元）": [1.0] * 5, "稅後純益（億元）": ni},
                     index=idx, dtype=float).drop(index=list(drop))
    book = Book("2330 台積電")
    book.put("fund.val.pe", "本益比", 20.0, "倍", "2026-11-30", "t")
    b.fund = SectionReport(b.instrument, idx[-1], [], book.all, {"quarters": q})
    return b


def test_card_compares_same_quarter_last_year():
    c = ig.build(bundle())
    assert c.now.label == "2026 Q3" and c.prev.label == "2025 Q3" and c.growth == pytest.approx(50)


def test_missing_same_quarter_means_no_growth_number():
    c = ig.build(bundle(drop=[date(2025, 9, 30)]))
    assert c.prev is None and c.growth is None


@pytest.mark.parametrize("base", [0, -5])
def test_growth_is_not_computed_on_non_positive_base(base):
    assert ig.build(bundle(rev=(base, 110, 120, 130, 150))).growth is None


def test_no_fund_data_raises_with_reason():
    with pytest.raises(ProviderError) as e:
        ig.build(make())
    assert "連線失敗" in e.value.reason


def test_no_verdict_in_text():
    c = ig.build(bundle())
    assert not any(w in c.conclusion for w in ("值得投資", "買進", "賣出", "目標價", "建議買"))


def test_money_and_axis():
    assert ig.money(14942.43, True) == "NT$1.494 兆" and ig.money(-2.67, False) == "-US$2.7 億" and ig.money(None, True) == "無法取得"
    for v in (0.3, 7, 99, 531, 14942):
        assert v <= ig.nice_max(v) <= v * 2.1


def test_outlook_needs_source():
    assert not ig.Outlook([("營收", "100")], "").valid and not ig.Outlook([("營收", "")], "公告").valid
    assert ig.Outlook([("營收", "100")], "公司公告").valid


@needs_font
@pytest.mark.parametrize("kw", [{}, {"ni": (-5,) * 5, "gross": (-30.0,) * 5}, {"gross": (float("nan"),) * 5}, {"gross": (-900.0, 1, 2, 3, 4)},
                                {"drop": [date(2025, 9, 30)]}, {"rev": (0, 0, 0, 0, 0)}, {"ni": (float("nan"),) * 5}])
def test_render_handles_odd_data(kw):
    c = ig.build(bundle(**kw))
    im = Image.open(io.BytesIO(ig.render(c)))
    assert im.width == ig.OUT_W and 1800 < im.height < 2600


@needs_font
def test_outlook_adds_a_panel():
    c = ig.build(bundle())
    h = lambda o: Image.open(io.BytesIO(ig.render(c, o))).height   # noqa: E731
    assert h(ig.Outlook([("營收", "100")], "公司公告")) > h(None) == h(ig.Outlook([("營收", "100")], ""))
