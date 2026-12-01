"""公司概況：代號、產業、成立與上市日期、股本。只用官方登錄資料，不自行描述公司業務。"""
from __future__ import annotations

import math
from datetime import date

from .. import deep_data as dd
from .. import supply_chain as sc
from ..instruments import Instrument
from ..net import ProviderError, log
from ..normalize import to_number
from .common import Book, SectionReport
from .technical import Section

LISTS = {"TWSE": ("twse", "https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "證交所",
                  {"name": "公司名稱", "ind": "產業別", "born": "成立日期", "listed": "上市日期", "cap": "實收資本額", "shares": "已發行普通股數或TDR原股發行股數"}),
         "TPEX": ("tpex", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", "SecuritiesCompanyCode", "櫃買中心",
                  {"name": "CompanyName", "ind": "SecuritiesIndustryCode", "born": "DateOfIncorporation", "listed": "DateOfListing",
                   "cap": "Paidin.Capital.NTDollars", "shares": "IssueShares"})}


def _day(s: str) -> str:
    s = (s or "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:]}" if len(s) == 8 and s.isdigit() else ""


def _tw(inst: Instrument, b: Book, lines: list[str]) -> None:
    src, url, key, label, f = LISTS[inst.exchange]
    row = next((r for r in dd._json(src, url) if str(r.get(key, "")).strip() == inst.code), None)
    if row is None:
        raise ProviderError(label, "公司基本資料裡沒有這個代號")
    today = f"{date.today():%Y-%m-%d}"
    ind = dd.TW_INDUSTRY.get(str(row[f["ind"]]).strip())
    if ind:
        b.put("co.industry", "官方產業分類", ind, "", today, label)
        lines.append(f"官方產業分類：{ind}。")
    for k, name in (("born", "成立日期"), ("listed", "上市日期" if inst.exchange == "TWSE" else "上櫃日期")):
        d = _day(row[f[k]])
        if d:
            b.put(f"co.{k}", name, d, "", today, label)
            lines.append(f"{name}：{d}。")
    cap, shares = to_number(row[f["cap"]]), to_number(row[f["shares"]])
    if b.put("co.capital", "實收資本額", cap / 1e8, "億元", today, label, 1):
        lines.append(f"實收資本額 {cap / 1e8:,.1f} 億元。")
    if b.put("co.shares", "已發行股數", shares / 1e8, "億股", today, label, 2):
        lines.append(f"已發行 {shares / 1e8:,.2f} 億股。")
    if math.isfinite(shares) and shares > 0:
        lines.append("公司規模（市值）＝股價 × 已發行股數，所以單看股價高低不能判斷公司大小。")


def _us(inst: Instrument, b: Book, lines: list[str]) -> None:
    cik = dd.sec_cik(inst)
    d = dd.sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    today, label = f"{date.today():%Y-%m-%d}", "SEC EDGAR"
    for k, fid, name in (("sicDescription", "industry", "SEC 產業分類"), ("stateOfIncorporation", "state", "註冊地代碼"),
                         ("category", "filer", "申報類別")):
        v = str(d.get(k) or "").strip()
        if v:
            b.put(f"co.{fid}", name, v, "", today, label)
            lines.append(f"{name}：{v}。")
    fy = str(d.get("fiscalYearEnd") or "")
    if len(fy) == 4:
        v = f"{int(fy[:2])} 月 {int(fy[2:])} 日"
        b.put("co.fy_end", "會計年度結束日", v, "", today, label)
        lines.append(f"會計年度結束日：{v}（看財報時要注意，不一定是 12 月底）。")


def analyze(inst: Instrument) -> SectionReport:
    b = Book(f"{inst.code} {inst.company_name}")
    fs = b.new()
    today, lines, un = date.today(), [], []
    kind = f"{'台股' if inst.market == 'TW' else '美股'}・{inst.exchange_label}・{inst.asset_label}"
    b.put("co.market", "市場與類型", kind, "", today, "官方代號清單")
    lines.append(f"{kind}，以 {inst.currency} 交易，交易時段 {inst.info.open_time:%H:%M}–{inst.info.close_time:%H:%M}（當地時間）。")
    if inst.asset_type == "stock":
        try:
            (_tw if inst.market == "TW" else _us)(inst, b, lines)
        except (ProviderError, KeyError, ValueError) as e:
            log.warning("%s 公司資料失敗：%s", inst.symbol, e)
            un.append(f"公司基本資料：{getattr(e, 'reason', type(e).__name__)}")
    else:
        lines.append(f"這是{inst.asset_label}，不是單一公司，沒有公司基本資料與財報。")
    key = sc.resolve(inst.symbol)
    if key:
        for name, ps in (("上游供應商", sc.upstream(key)), ("下游客戶", sc.downstream(key))):
            if ps:
                names = "、".join(p.company.name for p in ps[:6]) + ("等" if len(ps) > 6 else "")
                lines.append(f"有出處的{name}：{names}（名單不完整）。")
                up = name.startswith("上")
                for p in ps[:20]:      # 一家一個事實，供應內容照出處寫，避免 AI 把某一家的內容套到全部
                    src = "公司文件" if p.official else "媒體報導"
                    b.put(f"co.{'up' if up else 'down'}.{p.company.key}", f"{name}：{p.company.name}", f"{p.role}", "", p.latest, src)
    sec = Section("company", "公司與產業", "買一檔股票等於買這家公司的一小部分，所以第一步是知道它在哪個產業、靠什麼賺錢、規模多大。"
                  "同一個產業的公司常受同樣的景氣影響。", lines,
                  ["產業分類是登記的大類，不一定反映公司現在主要的營收來源，要看年報的營收結構。",
                   "規模大的公司通常比較穩定，但成長空間可能較小；規模小的公司相反。"], fs)
    return SectionReport(inst, today, [sec], b.all, {}, un, [])
