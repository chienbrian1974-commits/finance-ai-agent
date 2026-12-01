"""財報與評價：成長、獲利能力、現金流、財務結構、評價、同業比較。

台股：FinMind（財報、評價歷史）＋證交所／櫃買中心官方（同業）。美股：SEC 10-K 年報。
兩個市場的口徑不同（台股為季報、美股為年報），不直接互相比較。
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from .. import deep_data as dd
from ..instruments import Instrument
from ..net import ProviderError, log
from ..providers.registry import price_provider
from .common import Book, SectionReport, good, growth, ratio
from .technical import Quiz, Section

YI = 1e8


def _quarter(d: date) -> str:
    return f"{d.year} Q{(d.month - 1) // 3 + 1}"


def analyze(inst: Instrument) -> SectionReport:
    if inst.asset_type != "stock":
        raise ProviderError("財報", f"{inst.asset_label}沒有公司財報，這個面向不適用")
    return _tw(inst) if inst.market == "TW" else _us(inst)


def safe_roe(ni: float, end: float, begin: float) -> float:
    """期初與期末股東權益都要是正數；其中一個為負時平均值會很小，算出來的 ROE 沒有意義。"""
    if not good(ni, end, begin) or end <= 0 or begin <= 0:
        return float("nan")
    return ratio(ni, (end + begin) / 2)


def _compare(new: float, old: float, up: str, down: str) -> str:
    return up if new > old else down if new < old else "持平"


# ---- 各段（台美共用的文字組裝；所有數字都先登錄成事實）------------------------------
def _sec_growth(b: Book, src: str, rev: pd.Series, eps: pd.Series, unit_div: float, unit: str, ccy: str, lag: int, label,
                extra: list[str], basis: str) -> Section | None:
    fs = b.new()
    lines = list(extra)
    d = rev.index[-1]
    r1 = rev.iloc[-1] / unit_div
    b.put("fund.rev.latest", f"{label(d)} 營收", r1, unit, d, src, 1)
    lines.append(f"{label(d)} 營收 {r1:,.1f} {unit}。")
    if len(rev) > lag:
        g = growth(rev.iloc[-1], rev.iloc[-1 - lag])
        if b.put("fund.rev.yoy", "營收年增率", g, "%", d, src, 1):
            lines.append(f"營收年增率 {g:+.1f}%。")
    if len(eps):
        de = eps.index[-1]
        b.put("fund.eps.latest", f"{label(de)} 每股盈餘（EPS）", eps.iloc[-1], ccy, de, src)
        lines.append(f"{label(de)} EPS {eps.iloc[-1]:,.2f} {ccy}。")
        if len(eps) > lag:
            g = growth(eps.iloc[-1], eps.iloc[-1 - lag])
            if b.put("fund.eps.yoy", "EPS 年增率", g, "%", de, src, 1):
                lines.append(f"EPS 年增率 {g:+.1f}%。")
            else:
                lines.append("去年同期 EPS 為零或負數，年增率沒有意義，不計算。")
    quiz = None
    y = fs.get("fund.rev.yoy")
    if y:
        quiz = Quiz("和去年同期相比，最新的營收是成長還是衰退？", ["成長", "衰退"], "成長" if y.value > 0 else "衰退", f"營收年增率 {y.value:+.1f}%。")
    return Section("growth", "營收與獲利成長",
                   f"營收是公司賣東西收到的錢；EPS 是每一股分到的獲利。比較時要和「去年同期」比，才不會被淡旺季影響。{basis}",
                   lines, ["營收成長但 EPS 沒跟上，可能是成本上升或一次性費用，要看毛利率與營業利益率。",
                           "EPS 大幅成長也可能來自業外收入（例如處分資產），不一定能持續。"], fs, quiz)


def _sec_margin(b: Book, src: str, m: pd.DataFrame, roe: float, lag: int, label, roe_note: str) -> Section | None:
    fs = b.new()
    lines = []
    d = m.index[-1]
    for col, name in (("gross", "毛利率"), ("op", "營業利益率"), ("net", "淨利率")):
        v = m[col].iloc[-1]
        if not b.put(f"fund.margin.{col}", f"{label(d)} {name}", v, "%", d, src, 1):
            continue
        t = f"{label(d)} {name} {v:.1f}%"
        if len(m) > lag and good(float(m[col].iloc[-1 - lag])):
            o = float(m[col].iloc[-1 - lag])
            b.put(f"fund.margin.{col}_prev", f"去年同期{name}", o, "%", m.index[-1 - lag], src, 1)
            t += f"，去年同期 {o:.1f}%（{_compare(v, o, '上升', '下降')}）"
        lines.append(t + "。")
    if b.put("fund.roe", f"股東權益報酬率 ROE（{roe_note}）", roe, "%", d, src, 1):
        lines.append(f"ROE（{roe_note}）{roe:.1f}%。")
    if not lines:
        return None
    return Section("margin", "獲利能力", "毛利率＝扣掉直接成本後剩下的比例；營業利益率再扣掉研發、銷售、管理費用；淨利率是最後真正賺到的比例。"
                   "ROE 是公司用股東的錢賺錢的效率。", lines,
                   ["不同產業的毛利率差很多（軟體高、代工低），和同業比才有意義。", "ROE 高也可能是因為負債多、股東權益少，要和負債比率一起看。"], fs)


def _sec_cash(b: Book, src: str, d, ocf: float, capex: float, ni: float, div: float, unit: str, period: str) -> Section | None:
    fs = b.new()
    lines = []
    if not b.put("fund.cf.ocf", f"營業現金流（{period}）", ocf / div, unit, d, src, 1):
        return None
    lines.append(f"{period}營業現金流 {ocf / div:,.1f} {unit}。")
    if b.put("fund.cf.capex", f"資本支出（{period}）", abs(capex) / div, unit, d, src, 1):
        fcf = ocf - abs(capex)
        b.put("fund.cf.fcf", f"自由現金流（{period}）", fcf / div, unit, d, src, 1)
        lines.append(f"資本支出 {abs(capex) / div:,.1f} {unit}，自由現金流 {fcf / div:,.1f} {unit}。")
    q = ratio(ocf, ni)
    if b.put("fund.cf.quality", "營業現金流 ÷ 淨利", q, "%", d, src, 0):
        lines.append(f"營業現金流是淨利的 {q:.0f}%{'，帳上獲利有現金支撐' if q >= 80 else '，獲利轉成現金的比例偏低，值得了解原因'}。")
    return Section("cash", "現金流", "獲利是會計數字，現金流是真正收到的錢。營業現金流扣掉資本支出（蓋廠、買設備）就是自由現金流，"
                   "可以用來還債、配息或投資。", lines,
                   ["快速擴廠的公司自由現金流可能暫時為負，不一定是壞事，要看投資能否帶來成長。",
                    "如果淨利很高但營業現金流長期偏低，可能是應收帳款或存貨堆積。"], fs)


def _sec_debt(b: Book, src: str, d, assets: float, liab: float, cur_a: float, cur_l: float, financial: bool) -> Section | None:
    fs = b.new()
    v = ratio(liab, assets)
    if not b.put("fund.debt.ratio", "負債比率（負債 ÷ 資產）", v, "%", d, src, 1):
        return None
    lines = [f"{d:%Y-%m-%d} 負債比率 {v:.1f}%。"]
    c = ratio(cur_a, cur_l)
    if b.put("fund.debt.current", "流動比率（流動資產 ÷ 流動負債）", c, "%", d, src, 0):
        lines.append(f"流動比率 {c:.0f}%（{'短期資產足以支應短期負債' if c >= 100 else '短期資產少於短期負債'}）。")
    if financial:
        lines.append("金融業的存款、保單都算負債，負債比率天生很高，不能和一般產業比較。")
    return Section("debt", "財務結構", "負債比率看公司有多少資產是借來的；流動比率看一年內要還的錢，手上的短期資產夠不夠付。", lines,
                   ["負債不一定是壞事，但利率上升時，負債高的公司利息壓力較大。", "各產業的正常水準不同，建議和同業及公司自己的歷史比較。"], fs)


# ---- 台股 -------------------------------------------------------------------------
def _tw(inst: Instrument) -> SectionReport:
    code, today = inst.code, date.today()
    start = date(today.year - 3, 1, 1)
    src = "FinMind（整理自公開資訊觀測站）"
    inc = dd.pivot(dd.fm("TaiwanStockFinancialStatements", code, start))
    if inc.empty or "Revenue" not in inc:
        raise ProviderError("FinMind", "沒有這檔的財報資料")
    rep_un: list[str] = []

    def opt(what, fn, default):
        try:
            return fn()
        except (ProviderError, ValueError, KeyError) as e:
            log.warning("%s %s 取得失敗：%s", code, what, e)
            rep_un.append(f"{what}：{getattr(e, 'reason', type(e).__name__)}")
            return default
    bal = opt("資產負債表", lambda: dd.pivot(dd.fm("TaiwanStockBalanceSheet", code, start)), pd.DataFrame())
    cf = opt("現金流量表", lambda: dd.pivot(dd.fm("TaiwanStockCashFlowsStatement", code, start)), pd.DataFrame())
    mon = opt("月營收", lambda: dd.fm("TaiwanStockMonthRevenue", code, date(today.year - 2, 1, 1)), [])
    per = opt("本益比歷史", lambda: dd.fm("TaiwanStockPER", code, today - timedelta(days=365 * 5)), [])
    market = opt("同業資料", dd.tw_market_table, pd.DataFrame())

    b = Book(f"{code} {inst.company_name}")
    secs: list[Section | None] = []
    ind = str(market.loc[code, "industry"]) if code in market.index else ""
    financial = ind == "17"

    extra: list[str] = ["金融業的營收口徑和一般公司不同，波動較大，建議以 EPS 為主。"] if financial else []
    b.new()
    if mon:
        mm = {(r["revenue_year"], r["revenue_month"]): r["revenue"] for r in mon}
        (y, m), v = max(mm.items())
        g = growth(v, mm.get((y - 1, m)))
        msgs = [("fund.mrev.latest", f"{y} 年 {m} 月營收", v / YI, "億元", 1)]
        extra.append(f"{y} 年 {m} 月營收 {v / YI:,.1f} 億元" + (f"，年增 {g:+.1f}%。" if good(g) else "。"))
        for fid, lab, val, u, dec in msgs + [("fund.mrev.yoy", "月營收年增率", g, "%", 1)]:
            b.put(fid, lab, val, u, f"{y}-{m:02d}", src, dec)
    keep = dict(b.cur.facts)
    s = _sec_growth(b, src, inc["Revenue"].dropna(), inc.get("EPS", pd.Series(dtype=float)).dropna(), YI, "億元", "元", 4, _quarter, extra,
                    "台股每月公布月營收、每季公布財報；以下財報數字是「單季」。")
    s.facts.facts.update(keep)
    secs.append(s)

    n = pd.DataFrame(index=inc.index)
    for col, t in (("gross", "GrossProfit"), ("op", "OperatingIncome"), ("net", "IncomeAfterTaxes")):
        n[col] = (inc[t] / inc["Revenue"] * 100).where(inc["Revenue"] > 0) if t in inc else np.nan
    own = inc["EquityAttributableToOwnersOfParent"] if "EquityAttributableToOwnersOfParent" in inc else inc.get("IncomeAfterTaxes")
    ttm_ni = float(own.iloc[-4:].sum()) if own is not None and len(own) >= 4 and own.iloc[-4:].notna().all() else float("nan")
    roe = float("nan")
    eqc = "EquityAttributableToOwnersOfParent"
    if eqc in bal and len(bal[eqc].dropna()) >= 5 and good(ttm_ni):
        e = bal[eqc].dropna()
        roe = safe_roe(ttm_ni, float(e.iloc[-1]), float(e.iloc[-5]))
    secs.append(_sec_margin(b, src, n, roe, 4, _quarter, "近四季淨利 ÷ 平均股東權益"))

    col = next((c for c in ("CashFlowsFromOperatingActivities", "NetCashInflowFromOperatingActivities") if c in cf), None)
    if financial:
        rep_un.append("現金流：金融業的現金流包含存放款進出，一般的判讀方式不適用")
    elif col and len(cf) >= 5:
        q = dd.decumulate(cf[col].dropna())
        x = dd.decumulate(cf["PropertyAndPlantAndEquipment"].dropna()) if "PropertyAndPlantAndEquipment" in cf else pd.Series(dtype=float)
        o4 = float(q.iloc[-4:].sum()) if len(q) >= 4 and q.iloc[-4:].notna().all() else float("nan")
        x4 = float(x.iloc[-4:].sum()) if len(x) >= 4 and x.iloc[-4:].notna().all() else float("nan")
        secs.append(_sec_cash(b, src, q.index[-1], o4, x4, ttm_ni, YI, "億元", "近四季"))
    if {"Liabilities", "TotalAssets"} <= set(bal.columns):
        r = bal.iloc[-1]
        secs.append(_sec_debt(b, src, bal.index[-1], float(r["TotalAssets"]), float(r["Liabilities"]),
                              float(r.get("CurrentAssets", np.nan)), float(r.get("CurrentLiabilities", np.nan)), financial))

    tables: dict[str, pd.DataFrame] = {}
    fs = b.new()
    lines: list[str] = []
    if per:
        p = pd.DataFrame(per).set_index("date").astype({"PER": float, "PBR": float, "dividend_yield": float})
        d, last = p.index[-1], p.iloc[-1]
        for col_, fid, name in (("PER", "pe", "本益比"), ("PBR", "pb", "股價淨值比")):
            h = p[col_][p[col_] > 0]
            if last[col_] <= 0 or h.empty:
                b.put(f"fund.val.{fid}", name, float("nan"), "倍", d, src)
                if fid == "pe":
                    lines.append("近四季獲利為零或負數，沒有本益比。")
                continue
            rank = float((h < last[col_]).mean() * 100)
            b.put(f"fund.val.{fid}", name, last[col_], "倍", d, src)
            b.put(f"fund.val.{fid}_rank", f"{name}在近 5 年的位置", rank, "%", d, src, 0)
            b.put(f"fund.val.{fid}_med", f"{name}近 5 年中位數", float(h.median()), "倍", d, src)
            lines.append(f"{name} {last[col_]:.2f} 倍，高於近 5 年 {rank:.0f}% 的交易日（中位數 {h.median():.2f} 倍）。")
        b.put("fund.val.yield", "殖利率", last["dividend_yield"], "%", d, src)
        lines.append(f"殖利率 {last['dividend_yield']:.2f}%（以過去的股利計算）。")
        tables["per"] = p
    peers = market[market["industry"] == ind] if ind else pd.DataFrame()
    if len(peers) >= 5:
        osrc = "證交所／櫃買中心"
        pname = dd.TW_INDUSTRY.get(ind, f"產業代碼 {ind}")
        me = market.loc[code]
        when = f"{today:%Y-%m-%d}"
        b.put("fund.peer.n", f"{pname}業公司家數", len(peers), "家", when, osrc, 0)
        lines.append(f"同業：{pname}業（上市＋上櫃共 {len(peers)} 家）。")
        for c_, fid, name, u in (("pe", "pe", "本益比", "倍"), ("pb", "pb", "股價淨值比", "倍"), ("gross", "gross", "毛利率", "%"),
                                 ("op", "op", "營業利益率", "%"), ("net", "net", "淨利率", "%")):
            s_ = pd.to_numeric(peers[c_], errors="coerce")
            s_ = s_[s_ > 0] if c_ in ("pe", "pb") else s_
            s_ = s_.dropna()
            mine = float(pd.to_numeric(me[c_], errors="coerce"))
            if len(s_) >= 5 and good(mine):
                md = float(s_.median())
                name = name + ("（今年累計）" if fid in ("gross", "op", "net") else "")
                b.put(f"fund.peer.{fid}_me", f"{name}（同業比較用）", mine, u, when, osrc)
                b.put(f"fund.peer.{fid}_med", f"同業{name}中位數", md, u, when, osrc)
                lines.append(f"{name} {mine:.2f}{u}，同業中位數 {md:.2f}{u}（{_compare(mine, md, '高於', '低於')}同業）。")
        top = peers.assign(rev=pd.to_numeric(peers["rev"], errors="coerce")).sort_values("rev", ascending=False)
        top = pd.concat([top.loc[[code]], top.drop(index=code).head(6)]) if code in top.index else top.head(6)
        tables["peers"] = top[["name", "rev", "gross", "op", "net", "pe", "pb", "yield"]]
    if lines:
        secs.append(Section("value", "評價與同業比較", "本益比＝股價 ÷ 每股盈餘，代表市場願意用幾倍的獲利買這家公司；股價淨值比是和公司淨資產比。"
                            "評價高低要和自己的歷史、同業比，單看數字沒有意義。", lines,
                            ["本益比高可能代表市場預期成長，也可能只是太貴；本益比低可能便宜，也可能是市場預期獲利下滑。",
                             "景氣循環股在獲利最高峰時本益比反而最低，容易誤判。"], fs))
    tables["quarters"] = pd.DataFrame({"營收（億元）": inc["Revenue"] / YI, "毛利率%": n["gross"], "營業利益率%": n["op"], "淨利率%": n["net"],
                                       "EPS（元）": inc.get("EPS", np.nan),
                                       # 一般說的稅後純益是「歸屬母公司業主」，和 EPS 同一口徑
                                       "稅後純益（億元）": own / YI if own is not None else np.nan}, index=inc.index).tail(12)
    out = [s for s in secs if s]
    return SectionReport(inst, inc.index[-1], out, b.all, tables, rep_un,
                         ["台股財報為單季；現金流量表原為年初至今累計，已還原成單季再加總近四季。", "FinMind 資料限非商業用途。"])


# ---- 美股 -------------------------------------------------------------------------
REV = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"]


def _us_financial(cik: int) -> bool:
    """SEC 產業代碼 6000–6799 為金融業（銀行、保險、券商等）。"""
    try:
        return 6000 <= int(dd.sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").get("sic") or 0) <= 6799
    except (ProviderError, ValueError):
        return False


def _us(inst: Instrument) -> SectionReport:
    src = "SEC EDGAR（10-K 年報）"
    cik = dd.sec_cik(inst)
    try:
        body = dd.sec_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
    except ProviderError as e:
        raise ProviderError("SEC EDGAR", "沒有 XBRL 財報資料") if "404" in e.reason else e
    g = body.get("facts", {}).get("us-gaap", {})
    A = lambda c, inst_=False: dd.sec_annual(g, c, inst_)   # noqa: E731
    rev = A(REV)
    if rev.empty or (date.today() - rev.index[-1]).days > 500:
        raise ProviderError("SEC EDGAR", "沒有近期的 10-K 年報（外國公司申報 20-F，格式不同，目前不支援）")
    d, y = rev.index[-1], lambda x: f"{x.year} 年度（至 {x:%Y-%m-%d}）"
    at = lambda s, k=d: float(s.get(k, np.nan))   # noqa: E731  一定要同一個會計年度，不混用不同年
    gp, cost = A(["GrossProfit"]), A(["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"])
    op, ni = A(["OperatingIncomeLoss"]), A(["NetIncomeLoss"])
    eps = dd.sec_annual(g, ["EarningsPerShareDiluted", "EarningsPerShareBasic"])
    eq = A(["StockholdersEquity"], True)
    ast, lia = A(["Assets"], True), A(["Liabilities"], True)
    ca, cl = A(["AssetsCurrent"], True), A(["LiabilitiesCurrent"], True)
    ocf = A(["NetCashProvidedByUsedInOperatingActivities"])
    capex = A(["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"])

    b = Book(f"{inst.code} {inst.company_name}")
    M, un = 1e8, []
    financial = _us_financial(cik)
    secs = [_sec_growth(b, src, rev, eps[eps.index <= d], M, "億美元", "USD", 1, y, [], "美股這裡使用年報（10-K），是完整會計年度，不是單季。")]
    m = pd.DataFrame(index=rev.index)
    gross = gp.reindex(rev.index).fillna(rev - cost.reindex(rev.index))
    for col, s in (("gross", gross), ("op", op), ("net", ni)):
        m[col] = (s.reindex(rev.index) / rev * 100).where(rev > 0)
    prev = [x for x in eq.index if 350 <= (d - x).days <= 380]
    roe = safe_roe(at(ni), at(eq), at(eq, prev[0])) if prev else float("nan")
    if prev and not good(roe):
        un.append("ROE：期初或期末股東權益為零、負數或缺漏，比率沒有意義")
    secs.append(_sec_margin(b, src, m, roe, 1, y, "年度淨利 ÷ 平均股東權益"))
    if financial:
        un.append("現金流：金融業的現金流包含存放款進出，一般的判讀方式不適用")
    else:
        secs.append(_sec_cash(b, src, d, at(ocf), at(capex), at(ni), M, "億美元", f"{d.year} 年度"))
    liab = at(lia) if good(at(lia)) else at(ast) - at(eq)
    secs.append(_sec_debt(b, src, d, at(ast), liab, at(ca), at(cl), financial))

    fs = b.new()
    lines = []
    try:
        bars = price_provider(inst).get_daily(inst, date.today() - timedelta(days=20))
        px, pd_ = float(bars.frame["close"].iloc[-1]), bars.last_session
        sh = [e for e in body["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
              if (date.today() - date.fromisoformat(e["end"])).days < 400]
        if "." in inst.code:
            un.append("本益比、股價淨值比：多種股份類別，財報的每股數字不一定對應這個代號，不計算")
        elif dd.splits_since(inst, d):
            un.append("本益比、股價淨值比：年報之後有股票分割，每股數字口徑不同，不計算")
        else:
            psrc = f"{bars.source}（股價）＋SEC"
            pe = ratio(px, at(eps), False)
            b.put("fund.val.price", "計算評價用的股價", px, "USD", pd_, bars.source)
            if b.put("fund.val.pe", "本益比（股價 ÷ 最近年度 EPS）", pe, "倍", pd_, psrc, 1):
                lines.append(f"以 {pd_:%Y-%m-%d} 收盤 {px:,.2f} USD 與 {d.year} 年度 EPS 計算，本益比 {pe:.1f} 倍。")
            else:
                lines.append("最近年度 EPS 為零或負數，沒有本益比。")
            if sh and good(at(eq)):
                pb = ratio(px * float(sh[-1]["val"]), at(eq), False)
                if b.put("fund.val.pb", "股價淨值比", pb, "倍", pd_, psrc, 1):
                    lines.append(f"股價淨值比 {pb:.1f} 倍。")
            else:
                un.append("股價淨值比：SEC 沒有近期的總股數")
    except ProviderError as e:
        un.append(f"評價：{e.reason}")
    un.append("同業比較：美股沒有免費的官方產業彙總資料")
    if lines:
        secs.append(Section("value", "評價", "本益比＝股價 ÷ 每股盈餘。這裡用最近一個「完整會計年度」的 EPS，如果之後幾季獲利變化很大，會和一般網站的近四季本益比不同。",
                            lines, ["本益比高可能代表市場預期成長，也可能只是太貴。", "景氣循環股在獲利最高峰時本益比反而最低，容易誤判。"], fs))
    t = pd.DataFrame({"營收（億美元）": rev / M, "毛利率%": m["gross"], "營業利益率%": m["op"], "淨利率%": m["net"],
                      "EPS（USD）": eps.reindex(rev.index),
                      "稅後純益（億美元）": ni.reindex(rev.index) / M}).tail(6)
    return SectionReport(inst, d, [s for s in secs if s], b.all, {"quarters": t}, un, ["美股使用 10-K 年報；同一段的數字都取自同一個會計年度。"])
