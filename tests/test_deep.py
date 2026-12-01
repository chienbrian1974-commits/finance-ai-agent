"""財報、籌碼、新聞模組離線測試（數字為測試用人工資料，除非註明）。"""
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

from core import deep_data as dd
from core import news_intel as ni
from core.ai.facts import Fact, FactSheet
from core.ai.guard import check_numbers
from core.analysis import fundamental as fu
from core.analysis import ownership as ow
from core.analysis.common import growth, ratio
from core.instruments import load_master
from core.net import ProviderError, cache
from core.providers.base import NewsItem

M = load_master()
TSMC, ETF, AAPL = M["TW"]["2330"], M["TW"]["0050"], M["US"]["AAPL"]


# ---- 數字查核：中文字後面直接接數字（曾經漏檢）-------------------------------------
@pytest.mark.parametrize("text", ["RSI是55.3", "股價漲到2600元", "大約9999張", "股價 400 元", "（55.3）"])
def test_guard_checks_numbers_right_after_chinese(text):
    fs = FactSheet("2330 台積電")
    fs.add(Fact("a", "RSI(14)", 42.82, "", "2026-11-26", "t"))
    fs.add(Fact("b", "400 張以上大戶持股比例", 86.85, "%", "2026-11-27", "t"))
    assert not check_numbers(text, fs).ok
    for ok in ("RSI是42.8", "400 張以上持有86.85%", "SMA20 與 Q3"):
        assert check_numbers(ok, fs).ok, ok


# ---- 財報計算 --------------------------------------------------------------------
def test_decumulate_cash_flow():
    s = pd.Series({date(2025, 3, 31): 10.0, date(2025, 6, 30): 25.0, date(2025, 9, 30): 45.0, date(2025, 12, 31): 70.0, date(2026, 3, 31): 12.0})
    assert dd.decumulate(s).tolist() == [10, 15, 20, 25, 12]
    assert np.isnan(dd.decumulate(s.drop(date(2025, 6, 30)))[date(2025, 9, 30)])     # 缺前一季不能用累計值代替


def test_ratios_refuse_meaningless_bases():
    assert np.isnan(growth(5, -3)) and np.isnan(growth(5, 0)) and np.isnan(ratio(1, 0)) and np.isnan(ratio(1, -2))
    assert growth(12, 10) == pytest.approx(20)
    assert np.isnan(fu.safe_roe(2235, 5454, -3908))                                  # 期初權益為負（波音的情況）
    assert fu.safe_roe(10, 60, 40) == pytest.approx(20)


def fact(end, val, start=None, form="10-K", filed="2026-01-01"):
    return {"end": end, "val": val, "form": form, "filed": filed} | ({"start": start} if start else {})


def test_sec_annual_prefers_current_concept_and_latest_filing():
    facts = {"Old": {"units": {"USD": [fact("2022-12-31", 1, "2022-01-01"), fact("2023-12-31", 2, "2023-01-01")]}},
             "New": {"units": {"USD": [fact("2023-12-31", 20, "2023-01-01"), fact("2024-12-31", 30, "2024-01-01"),
                                       fact("2024-12-31", 31, "2024-01-01", filed="2026-02-01"),
                                       fact("2024-12-31", 9, "2024-10-01"),                  # 單季，不是年度
                                       fact("2025-03-31", 5, "2024-04-01", form="10-Q")]}}}
    s = dd.sec_annual(facts, ["Old", "New"])
    assert s.to_dict() == {date(2022, 12, 31): 1, date(2023, 12, 31): 20, date(2024, 12, 31): 31}


@pytest.fixture
def tw(monkeypatch):
    cache.clear()
    q = [date(y, m, d) for y in (2024, 2025, 2026) for m, d in ((3, 31), (6, 30), (9, 30), (12, 31))][:11]
    def rows(**cols):
        return [{"date": f"{d}", "type": t, "value": float(v[i])} for t, v in cols.items() for i, d in enumerate(q)]
    n = len(q)
    data = {
        "TaiwanStockFinancialStatements": rows(Revenue=[1e11 * (1 + .1 * i) for i in range(n)], GrossProfit=[5e10] * n, OperatingIncome=[3e10] * n,
                                               IncomeAfterTaxes=[2e10] * n, EPS=[1 + .1 * i for i in range(n)]),
        "TaiwanStockBalanceSheet": rows(TotalAssets=[1e12] * n, Liabilities=[4e11] * n, EquityAttributableToOwnersOfParent=[6e11] * n,
                                        CurrentAssets=[3e11] * n, CurrentLiabilities=[2e11] * n),
        "TaiwanStockCashFlowsStatement": rows(CashFlowsFromOperatingActivities=[3e10 * (1 + i % 4) for i in range(n)],
                                              PropertyAndPlantAndEquipment=[-1e10 * (1 + i % 4) for i in range(n)]),
        "TaiwanStockMonthRevenue": [{"revenue_year": y, "revenue_month": 10, "revenue": v} for y, v in ((2025, 1e10), (2026, 1.2e10))],
        "TaiwanStockPER": [{"date": f"2026-11-{i:02d}", "PER": 10.0 + i, "PBR": 2.0, "dividend_yield": 3.0} for i in range(1, 29)],
    }
    monkeypatch.setattr(dd, "fm", lambda ds, code, start, ttl=0: data[ds])
    peers = pd.DataFrame({"name": ["x"] * 6, "industry": ["24"] * 6, "pe": [10, 12, 14, 16, 18, np.nan], "pb": [1, 2, 3, 4, 5, 6],
                          "yield": [1] * 6, "gross": [10, 20, 30, 40, 50, 60], "op": [5] * 6, "net": [4] * 6, "rev": range(6), "period": ["115 Q3"] * 6},
                         index=["2330", "a", "b", "c", "d", "e"])
    monkeypatch.setattr(dd, "tw_market_table", lambda: peers)
    yield data, peers
    cache.clear()


def texts(rep):
    return {s.key: " ".join(s.reading) for s in rep.sections}


def test_tw_fundamental_report(tw):
    r = fu.analyze(TSMC)
    t = texts(r)
    assert list(t) == ["growth", "margin", "cash", "debt", "value"]
    assert "年增 +20.0%" in t["growth"] and "負債比率 40.0%" in t["debt"] and "流動比率 150%" in t["debt"]
    assert "近四季營業現金流 1,200.0 億元" in t["cash"] and "自由現金流 800.0 億元" in t["cash"]   # 累計已還原成單季
    assert "本益比 38.00 倍" in t["value"] and "同業中位數 14.00倍" in t["value"]
    for s in r.sections:
        assert check_numbers(" ".join(s.reading), r.facts).ok, (s.key, check_numbers(" ".join(s.reading), r.facts).unsupported)


def test_financial_industry_hides_cash_flow(tw):
    tw[1]["industry"] = "17"
    r = fu.analyze(TSMC)
    assert "cash" not in texts(r) and any("金融業" in u for u in r.unavailable) and "天生很高" in texts(r)["debt"]


def test_partial_outage_keeps_the_rest(tw, monkeypatch):
    ok = dd.fm
    def flaky(ds, *a, **k):
        if ds in ("TaiwanStockBalanceSheet", "TaiwanStockPER"):
            raise ProviderError("FinMind", "HTTP 402")
        return ok(ds, *a, **k)
    monkeypatch.setattr(dd, "fm", flaky)
    r = fu.analyze(TSMC)
    assert "growth" in texts(r) and "debt" not in texts(r)
    assert {u.split("：")[0] for u in r.unavailable} >= {"資產負債表", "本益比歷史"}
    assert any("ROE" in m for m in r.facts.missing)


def test_loss_making_company_has_no_pe(tw):
    for x in tw[0]["TaiwanStockPER"]:
        x["PER"] = 0.0
    r = fu.analyze(TSMC)
    assert "沒有本益比" in texts(r)["value"] and r.facts.get("fund.val.pe") is None


def test_etf_has_no_fundamentals():
    with pytest.raises(ProviderError, match="不適用"):
        fu.analyze(ETF)


# ---- 籌碼 ------------------------------------------------------------------------
def test_institutional_net_groups_and_units():
    rows = [{"date": "2026-11-30", "name": n, "buy": b, "sell": s} for n, b, s in (
        ("Foreign_Investor", 54092583, 50428800), ("Foreign_Dealer_Self", 0, 0), ("Investment_Trust", 1749067, 456394),
        ("Dealer_self", 218000, 206100), ("Dealer_Hedging", 481224, 347849))]      # 2330 在 2026-11-30 的真實紀錄
    n = ow.net_table(rows).iloc[-1]
    assert round(n["外資"]) == 3664 and round(n["投信"]) == 1293 and round(n["自營商"]) == 145     # 股 → 張


def test_streak():
    assert ow.streak(pd.Series([5, -1, 2, 3.0])) == 2 and ow.streak(pd.Series([1, -1, -2, -3.0])) == -3 and ow.streak(pd.Series([1, 0.0])) == 0


def test_tdcc_parser_handles_bom_and_totals():
    rows = [{"﻿資料日期": "20261127", "證券代號": "2330  ", "持股分級": str(i), "人數": "1", "股數": "1", "占集保庫存數比例%": "5.00"} for i in range(1, 18)]
    d = dd.parse_tdcc(rows)["2330"]
    assert d["date"] == "20261127" and set(d["pct"]) == set(range(1, 16))          # 16、17 是調整與合計


FORM4 = """<ownershipDocument><aff10b5One>true</aff10b5One><reportingOwner><reportingOwnerId><rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><officerTitle>CFO</officerTitle></reportingOwnerRelationship></reportingOwner><nonDerivativeTable>%s</nonDerivativeTable></ownershipDocument>"""
TX = """<nonDerivativeTransaction><transactionDate><value>2026-11-25</value></transactionDate><transactionCoding><transactionCode>%s</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>10</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>"""


def test_form4_counts_only_open_market_trades():
    t = dd.parse_form4(FORM4 % (TX % "S" + TX % "F" + TX % "M" + TX % "A"))        # F 繳稅、M 履約、A 獎酬都不算
    assert len(t) == 1 and t[0]["code"] == "S" and t[0]["plan"] and t[0]["shares"] == 1000


def us(monkeypatch, n_form, n_read, **over):
    trade = {"date": "2026-11-25", "name": "A", "title": "CEO", "code": "S", "plan": True, "shares": 10000.0, "price": 1.0}
    src = {"yahoo_holders": lambda i: (_ for _ in ()).throw(ProviderError("Yahoo Finance", "x")), "short_interest": lambda i: [],
           "insiders": lambda i: ([trade], n_form, n_read)} | over
    for k, v in src.items():
        monkeypatch.setattr(dd, k, v)
    return ow.analyze(AAPL)


def test_insider_summary_discloses_partial_reading(monkeypatch):
    assert "不是全部" in texts(us(monkeypatch, 60, 40))["insider"]
    r = us(monkeypatch, 5, 5)
    assert "全部申報" in texts(r)["insider"]
    assert check_numbers(texts(r)["insider"], r.facts).ok and any(u.startswith("機構持股") for u in r.unavailable)


def test_us_etf_has_no_insider_section(monkeypatch):
    si = [{"settlementDate": "2026-11-13", "currentShortPositionQuantity": 5e7, "daysToCoverQuantity": 1.5}]
    monkeypatch.setattr(dd, "yahoo_holders", lambda i: (_ for _ in ()).throw(ProviderError("Yahoo Finance", "x")))
    monkeypatch.setattr(dd, "short_interest", lambda i: si)
    monkeypatch.setattr(dd, "insiders", lambda i: pytest.fail("ETF 不應查內部人"))
    assert list(texts(ow.analyze(M["US"]["SPY"]))) == ["short"]


# ---- 新聞 ------------------------------------------------------------------------
def item(title, url="https://e.com/a", src="UDN", h=1, summary=""):
    return NewsItem(title, url, datetime(2026, 11, 30, h, tzinfo=timezone.utc), src, summary)


def test_news_dedupes_filters_forum_and_bad_urls():
    cards = ni.build([item("台積電十月營收創新高 - UDN", h=3), item("台積電十月營收創新高 - 自由財經", src="自由財經", h=2),
                      item("2330 台積電 閒聊 - 股市爆料同學會 - CMoney"), item("台積電 惡意", url="javascript:alert(1)"),
                      item("大盤收漲", h=5)], TSMC)
    assert [c.title for c in cards] == ["台積電十月營收創新高 - UDN", "大盤收漲"]
    assert cards[0].also == ["自由財經"] and cards[0].direct and not cards[1].direct
    assert cards[0].topic.name == "財報與營收" and cards[0].summary == ""            # 沒有摘要就是空的，不自行產生


def test_english_keywords_match_whole_words():
    assert ni.classify("Company offered a new plan").name == "其他"                 # offered 不含 Fed
    assert "AI／伺服器" not in ni.industries("Hyundai sales rise") and ni.classify("Fed cuts rates").name == "利率與央行"
    assert ni.mentions("Apple unveils", AAPL) and not ni.mentions("Pineapple prices", AAPL)
    assert not ni.mentions("Buying a home today", M["US"]["HD"]) and ni.mentions("Home Depot beats", M["US"]["HD"])


def test_related_needs_explicit_mention():
    assert ni.related("聯發科與(2454)", TSMC) == ["2454 聯發科"]
    assert ni.related("大同世界與中華民國", TSMC) == []


def test_macro_partial_failure(monkeypatch):
    cache.clear()
    monkeypatch.setattr(ni, "http_get", lambda *a, **k: (_ for _ in ()).throw(ProviderError("macro", "HTTP 403")))
    cards, bad = ni.macro_news()
    assert cards == [] and len(bad) == 4
    cache.clear()


def test_external_text_is_escaped():
    import deep_ui
    out = deep_ui._md("a [x](http://e) <script> $y$ :red[q] *b* `c`")
    for ch in "[]()<>$:*`":
        assert out.count("\\" + ch) == out.count(ch) > 0


def test_finmind_news_time_is_utc(monkeypatch):
    """FinMind 新聞時間是 UTC（以 Yahoo 網址內嵌的 UTC 時間驗證過），不能當成台北時間。"""
    from core.providers import sources
    cache.clear()
    monkeypatch.setattr(sources, "_finmind", lambda *a, **k: [{"date": "2026-11-30 23:16:00", "title": "t", "link": "https://e.com", "source": "UDN"}])
    n = sources.FinMindNewsProvider().get_news(TSMC, 1)[0]
    assert n.published_utc == datetime(2026, 11, 30, 23, 16, tzinfo=timezone.utc)
    cache.clear()
