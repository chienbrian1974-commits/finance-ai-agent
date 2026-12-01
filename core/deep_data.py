"""財報、評價、籌碼的原始資料抓取。每個函式只負責「抓＋整理」，不做判斷。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .instruments import Instrument
from .net import ProviderError, http_get, limiter, memo
from .normalize import to_number
from .providers.sources import SecFinancialProvider, _finmind

_sec = SecFinancialProvider()
DAY = 86400

TW_INDUSTRY = {"01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織纖維", "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷",
               "09": "造紙", "10": "鋼鐵", "11": "橡膠", "12": "汽車", "14": "建材營造", "15": "航運", "16": "觀光餐旅",
               "17": "金融保險", "18": "貿易百貨", "20": "其他", "21": "化學", "22": "生技醫療", "23": "油電燃氣",
               "24": "半導體", "25": "電腦及週邊設備", "26": "光電", "27": "通信網路", "28": "電子零組件", "29": "電子通路",
               "30": "資訊服務", "31": "其他電子", "32": "文化創意", "33": "農業科技", "35": "綠能環保", "36": "數位雲端",
               "37": "運動休閒", "38": "居家生活"}


# ---- 台股：FinMind --------------------------------------------------------------
def fm(dataset: str, code: str, start: date, ttl: float = DAY / 2) -> list[dict]:
    return memo(("fm", dataset, code, start), ttl, lambda: _finmind(dataset, data_id=code, start_date=f"{start:%Y-%m-%d}"))


def pivot(rows: list[dict]) -> pd.DataFrame:
    """FinMind 財報長表 → 以季底日期為索引的寬表。"""
    rows = [r for r in rows if not r["type"].endswith("_per")]
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).pivot_table(index="date", columns="type", values="value", aggfunc="last")
    df.index = pd.to_datetime(df.index).date
    return df.sort_index()


def decumulate(s: pd.Series) -> pd.Series:
    """台股現金流量表是「年初至今累計」；還原成單季。缺少前一季時該季為 NaN，不用累計值代替。"""
    out = {}
    for d, v in s.items():
        q = (d.month - 1) // 3 + 1
        if q == 1:
            out[d] = v
        else:
            prev = [x for x in s.index if x.year == d.year and (x.month - 1) // 3 + 1 == q - 1]
            out[d] = v - s[prev[0]] if prev else np.nan
    return pd.Series(out, dtype=float)


# ---- 台股：官方全市場（產業、評價、毛利率）----------------------------------------
def _json(source: str, url: str, ttl: float = DAY / 2):
    def load():
        try:
            return http_get(source, url, timeout=60).json()
        except ValueError as e:
            raise ProviderError(source, "回傳格式不正確") from e
    return memo(("json", url), ttl, load)


def tw_market_table() -> pd.DataFrame:
    """每家公司：產業、本益比、淨值比、殖利率、毛利率、營益率、淨利率、單季累計營收。"""
    def build() -> pd.DataFrame:
        info: dict[str, dict] = {}
        T, P = "https://openapi.twse.com.tw/v1/", "https://www.tpex.org.tw/openapi/v1/"
        for src, url, c, n, i in (("twse", T + "opendata/t187ap03_L", "公司代號", "公司簡稱", "產業別"),
                                  ("tpex", P + "mopsfin_t187ap03_O", "SecuritiesCompanyCode", "CompanyAbbreviation", "SecuritiesIndustryCode")):
            for r in _json(src, url):
                info[r[c].strip()] = {"name": r[n].strip(), "industry": r[i].strip()}
        for src, url, c, pe, pb, y in (
                ("twse", T + "exchangeReport/BWIBBU_ALL", "Code", "PEratio", "PBratio", "DividendYield"),
                ("tpex", P + "tpex_mainboard_peratio_analysis", "SecuritiesCompanyCode", "PriceEarningRatio", "PriceBookRatio", "YieldRatio")):
            for r in _json(src, url, 3600):
                k = r[c].strip()
                if k in info:
                    info[k] |= {"pe": to_number(r[pe]), "pb": to_number(r[pb]), "yield": to_number(r[y])}
        for src, url in (("twse", T + "opendata/t187ap17_L"), ("tpex", P + "mopsfin_187ap17_O")):
            for r in _json(src, url):
                k = str(r.get("公司代號") or r.get("SecuritiesCompanyCode") or "").strip()
                if k not in info:
                    continue
                def pick(*words):
                    return next((to_number(v) for kk, v in r.items() if any(w in kk for w in words)), np.nan)
                info[k] |= {"gross": pick("毛利率"), "op": pick("營業利益率"), "net": pick("稅後純益率"), "rev": pick("營業收入(百萬元)"),
                            "period": f"{r.get('年度') or r.get('Year')} Q{r.get('季別') or r.get('Season')}"}
        df = pd.DataFrame.from_dict(info, orient="index")
        for col in ("pe", "pb", "yield", "gross", "op", "net", "rev", "period"):
            if col not in df:
                df[col] = np.nan
        return df
    return memo(("tw_market_table",), DAY / 4, build)


# ---- 台股：集保股權分散（每週）-----------------------------------------------------
def parse_tdcc(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in rows:
        r = {k.lstrip("﻿").strip(): str(v).strip() for k, v in r.items()}
        lv = int(r["持股分級"])
        if lv > 15:            # 16 = 差異調整、17 = 合計
            continue
        d = out.setdefault(r["證券代號"], {"date": r["資料日期"], "pct": {}, "people": {}})
        d["pct"][lv], d["people"][lv] = to_number(r["占集保庫存數比例%"]), to_number(r["人數"])
    return out


def tdcc(code: str) -> dict | None:
    table = memo(("tdcc",), DAY / 2, lambda: parse_tdcc(
        http_get("tdcc", "https://openapi.tdcc.com.tw/v1/opendata/1-5", timeout=90).json()))
    return table.get(code)


# ---- 美股：SEC -------------------------------------------------------------------
def sec_json(url: str, ttl: float = DAY / 2) -> dict:
    return memo(("sec", url), ttl, lambda: http_get("sec", url, headers=_sec._headers()).json())


def sec_cik(inst: Instrument) -> int:
    cik = _sec._cik_map().get(inst.yahoo.upper())
    if not cik:
        raise ProviderError("SEC EDGAR", "SEC 沒有這檔的公司代碼")
    return cik


def sec_annual(facts: dict, concepts: list[str], instant: bool = False, unit: str | None = None) -> pd.Series:
    """10-K 年度數字。同一項目公司可能換過會計科目：各科目都取，以「最近仍在使用」的科目為主，其餘只補缺的年度。"""
    found: list[pd.Series] = []
    for c in concepts:
        units = facts.get(c, {}).get("units", {})
        entries = units.get(unit) if unit else (next(iter(units.values())) if units else None)
        vals: dict[date, tuple[str, float]] = {}
        for e in entries or []:
            if not str(e.get("form", "")).startswith("10-K"):
                continue
            end = date.fromisoformat(e["end"])
            if not instant:
                if "start" not in e or not 350 <= (end - date.fromisoformat(e["start"])).days <= 380:
                    continue
            if end not in vals or e.get("filed", "") >= vals[end][0]:   # 有更正時採用較新申報
                vals[end] = (e.get("filed", ""), float(e["val"]))
        if vals:
            found.append(pd.Series({k: v[1] for k, v in vals.items()}).sort_index())
    if not found:
        return pd.Series(dtype=float)
    found.sort(key=lambda s: s.index[-1], reverse=True)
    out = found[0]
    for s in found[1:]:
        out = out.combine_first(s)
    return out.sort_index()


def parse_form4(xml: str) -> list[dict]:
    """內部人申報：只取公開市場買進（P）與賣出（S）；獎酬、選擇權、代扣稅不算。"""
    root = ET.fromstring(xml)
    def txt(node, path):
        x = node.find(path)
        return (x.text or "").strip() if x is not None else ""
    who = txt(root, ".//reportingOwner/reportingOwnerId/rptOwnerName")
    title = txt(root, ".//reportingOwner/reportingOwnerRelationship/officerTitle")
    plan = txt(root, ".//aff10b5One").lower() in ("true", "1")
    out = []
    for t in root.findall(".//nonDerivativeTransaction"):
        code = txt(t, "transactionCoding/transactionCode")
        if code in ("P", "S"):
            out.append({"date": txt(t, "transactionDate/value"), "name": who, "title": title, "code": code, "plan": plan,
                        "shares": to_number(txt(t, "transactionAmounts/transactionShares/value")),
                        "price": to_number(txt(t, "transactionAmounts/transactionPricePerShare/value"))})
    return out


def insiders(inst: Instrument, days: int = 90, cap: int = 40) -> tuple[list[dict], int, int]:
    """回傳 (交易, 期間內 Form 4 份數, 實際讀取份數)。"""
    def load():
        cik = sec_cik(inst)
        rc = sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
        since = f"{date.today() - timedelta(days=days):%Y-%m-%d}"
        rows = [(a, p) for f, d, a, p in zip(rc["form"], rc["filingDate"], rc["accessionNumber"], rc["primaryDocument"])
                if f == "4" and d >= since]
        tx: list[dict] = []
        for acc, doc in rows[:cap]:
            if not re.fullmatch(r"[\w./-]+\.xml", doc):
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc.split('/')[-1]}"
            try:
                tx += parse_form4(http_get("sec", url, headers=_sec._headers()).text)
            except ET.ParseError:
                continue
        return tx, len(rows), min(len(rows), cap)
    return memo(("insiders", inst.symbol, days), DAY / 4, load)


def short_interest(inst: Instrument) -> list[dict]:
    """FINRA 融券餘額（每月公布兩次）。"""
    import requests

    def load():
        limiter.acquire("finra")
        body = {"limit": 20, "compareFilters": [{"compareType": "equal", "fieldName": "symbolCode", "fieldValue": inst.code}],
                "dateRangeFilters": [{"fieldName": "settlementDate", "startDate": f"{date.today() - timedelta(days=150):%Y-%m-%d}",
                                      "endDate": f"{date.today():%Y-%m-%d}"}]}
        try:
            r = requests.post("https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest", json=body,
                              headers={"Accept": "application/json"}, timeout=(6, 30))
            r.raise_for_status()
            if r.status_code == 204 or not r.content:
                raise ProviderError("FINRA", "沒有這個代號的融券資料")
            return sorted(r.json(), key=lambda x: x["settlementDate"])
        except (requests.RequestException, ValueError) as e:
            raise ProviderError("FINRA", f"融券資料無法取得（{type(e).__name__}）") from e
    return memo(("short", inst.symbol), DAY / 2, load)


def yahoo_holders(inst: Instrument) -> dict:
    """機構持股（Yahoo 整理自 13F，非官方）。"""
    import yfinance as yf

    def load():
        limiter.acquire("yahoo")
        try:
            t = yf.Ticker(inst.yahoo)
            major, top = t.major_holders, t.institutional_holders
        except Exception as e:  # noqa: BLE001
            raise ProviderError("Yahoo Finance", f"機構持股無法取得（{type(e).__name__}）") from e
        m = major["Value"].to_dict() if major is not None and "Value" in major else {}
        if not m and (top is None or top.empty):
            raise ProviderError("Yahoo Finance", "沒有機構持股資料")
        return {"major": m, "top": top if top is not None else pd.DataFrame()}
    return memo(("holders", inst.symbol), DAY / 2, load)


def splits_since(inst: Instrument, d: date) -> bool:
    import yfinance as yf

    limiter.acquire("yahoo")
    try:
        s = yf.Ticker(inst.yahoo).splits
    except Exception as e:  # noqa: BLE001
        raise ProviderError("Yahoo Finance", f"分割紀錄無法取得（{type(e).__name__}）") from e
    return bool(len(s) and s.index[-1].date() > d)
