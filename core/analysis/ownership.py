"""法人與持股。

台股與美股的資料定義完全不同，分開呈現、不互相換算：
- 台股三大法人：每日「買賣超」（流量）；融資融券：每日餘額；集保股權分散：每週。
- 美股機構持股（13F）：每季底「持有量」（存量），最慢 45 天後才公布；融券：每月兩次；內部人：交易後兩個營業日內申報。
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from .. import deep_data as dd
from ..instruments import Instrument
from ..net import ProviderError, log
from .common import Book, SectionReport, good, ratio
from .technical import Quiz, Section

GROUPS = {"外資": ("Foreign_Investor", "Foreign_Dealer_Self"), "投信": ("Investment_Trust",), "自營商": ("Dealer_self", "Dealer_Hedging")}


def analyze(inst: Instrument) -> SectionReport:
    return _tw(inst) if inst.market == "TW" else _us(inst)


def net_table(rows: list[dict]) -> pd.DataFrame:
    """三大法人每日買賣超（張）。外資含外資自營商；自營商含自行買賣與避險。"""
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["net"] = (df["buy"] - df["sell"]) / 1000
    p = df.pivot_table(index="date", columns="name", values="net", aggfunc="sum").fillna(0.0)
    return pd.DataFrame({g: p[[c for c in cols if c in p]].sum(axis=1) for g, cols in GROUPS.items()}).sort_index()


def streak(s: pd.Series) -> int:
    """連續買超（正）或賣超（負）天數；最後一天為 0 時回傳 0。"""
    n, sign = 0, np.sign(s.iloc[-1]) if len(s) else 0
    for v in reversed(s.tolist()):
        if sign == 0 or np.sign(v) != sign:
            break
        n += 1
    return int(n * sign)


def _side(v: float) -> str:
    return "買超" if v > 0 else "賣超" if v < 0 else "買賣平衡"


def _tw(inst: Instrument) -> SectionReport:
    code, today, src = inst.code, date.today(), "FinMind（整理自證交所／櫃買中心）"
    b, un, secs, tables = Book(f"{code} {inst.company_name}"), [], [], {}
    errors: list[ProviderError] = []

    def opt(what, fn):
        try:
            return fn()
        except (ProviderError, ValueError, KeyError) as e:
            log.warning("%s %s 取得失敗：%s", code, what, e)
            un.append(f"{what}：{getattr(e, 'reason', type(e).__name__)}")
            if isinstance(e, ProviderError):
                errors.append(e)
            return None

    net = opt("三大法人", lambda: net_table(dd.fm("TaiwanStockInstitutionalInvestorsBuySell", code, today - timedelta(days=100), 3600)))
    as_of = today
    if net is not None and not net.empty:
        fs, d = b.new(), net.index[-1]
        as_of = date.fromisoformat(d)
        lines = []
        for i, g in enumerate(GROUPS):
            s = net[g]
            k = ("foreign", "trust", "dealer")[i]
            b.put(f"own.{k}.d1", f"{g}當日買賣超", s.iloc[-1], "張", d, src, 0)
            t = f"{g}：{d} {_side(s.iloc[-1])} {abs(s.iloc[-1]):,.0f} 張"
            for n in (5, 20):
                if len(s) >= n:
                    v = float(s.iloc[-n:].sum())
                    b.put(f"own.{k}.d{n}", f"{g}近 {n} 日買賣超", v, "張", d, src, 0)
                    t += f"，近 {n} 日{_side(v)} {abs(v):,.0f} 張"
            st = streak(s)
            if abs(st) >= 3:
                b.put(f"own.{k}.streak", f"{g}連續{_side(st)}天數", abs(st), "天", d, src, 0)
                t += f"，已連續{_side(st)} {abs(st)} 天"
            lines.append(t + "。")
        f5 = fs.get("own.foreign.d5")
        secs.append(Section("inst", "三大法人買賣超", "三大法人是外資、投信（國內基金公司）和自營商（券商自己的資金）。買賣超＝買進減賣出，是每天的「流量」，"
                            "不代表他們總共持有多少。每個交易日收盤後公布。", lines,
                            ["法人買超不保證股價上漲：外資買賣可能是避險、換股或指數調整，自營商很多是權證避險，方向性較弱。",
                             "投信的持股集中在少數股票，連續買超時對中小型股影響較大，但也可能在季底作帳後反手賣出。"], fs,
                            Quiz("外資近 5 日合計是買超還是賣超？", ["買超", "賣超"], _side(f5.value), f"近 5 日合計 {f5.value:,.0f} 張。")
                            if f5 and f5.value else None))
        tables["net"] = net
    mg = opt("融資融券", lambda: dd.fm("TaiwanStockMarginPurchaseShortSale", code, today - timedelta(days=60), 3600))
    if mg:
        fs, m = b.new(), pd.DataFrame(mg).set_index("date")
        d = m.index[-1]
        mb, sb = float(m["MarginPurchaseTodayBalance"].iloc[-1]), float(m["ShortSaleTodayBalance"].iloc[-1])
        b.put("own.margin.balance", "融資餘額", mb, "張", d, src, 0)
        b.put("own.margin.short", "融券餘額", sb, "張", d, src, 0)
        lines = [f"{d} 融資餘額 {mb:,.0f} 張、融券餘額 {sb:,.0f} 張。"]
        if len(m) >= 6:
            dm, ds = mb - float(m["MarginPurchaseTodayBalance"].iloc[-6]), sb - float(m["ShortSaleTodayBalance"].iloc[-6])
            b.put("own.margin.chg5", "融資近 5 日增減", dm, "張", d, src, 0)
            b.put("own.margin.short_chg5", "融券近 5 日增減", ds, "張", d, src, 0)
            lines.append(f"近 5 日融資{'增加' if dm >= 0 else '減少'} {abs(dm):,.0f} 張、融券{'增加' if ds >= 0 else '減少'} {abs(ds):,.0f} 張。")
        r = ratio(sb, mb)
        if b.put("own.margin.ratio", "券資比（融券 ÷ 融資）", r, "%", d, src, 2):
            lines.append(f"券資比 {r:.2f}%。")
        secs.append(Section("margin", "融資融券", "融資是向券商借錢買股票（看漲），融券是借股票來賣（看跌），大多是散戶。券資比高代表放空的人相對多。", lines,
                            ["融資大增而股價下跌時，可能出現被迫賣出（斷頭）的賣壓。", "融券多時，如果股價上漲，放空者回補可能推升股價，但也可能是法人避險造成。"], fs))
    sh = opt("外資持股比率", lambda: dd.fm("TaiwanStockShareholding", code, today - timedelta(days=45), 3600))
    td = opt("集保股權分散", lambda: dd.tdcc(code))
    fs, lines = b.new(), []
    if sh:
        x = pd.DataFrame(sh).set_index("date")["ForeignInvestmentSharesRatio"].astype(float)
        b.put("own.hold.foreign", "外資持股比率", x.iloc[-1], "%", x.index[-1], src)
        lines.append(f"{x.index[-1]} 外資持股比率 {x.iloc[-1]:.2f}%。")
        if len(x) >= 21:
            c = float(x.iloc[-1] - x.iloc[-21])
            b.put("own.hold.foreign_chg20", "外資持股比率近 20 日變化", c, "個百分點", x.index[-1], src)
            lines.append(f"近 20 日變化 {c:+.2f} 個百分點。")
    if td:
        dt = f"{td['date'][:4]}-{td['date'][4:6]}-{td['date'][6:8]}"
        big = sum(td["pct"].get(k, 0) for k in range(12, 16))
        huge, small = td["pct"].get(15, 0.0), sum(td["pct"].get(k, 0) for k in (1, 2, 3))
        tsrc = "集保結算所"
        b.put("own.hold.big400", "400 張以上大戶持股比例", big, "%", dt, tsrc)
        b.put("own.hold.big1000", "1,000 張以上大戶持股比例", huge, "%", dt, tsrc)
        b.put("own.hold.small10", "10 張以下小股東持股比例", small, "%", dt, tsrc)
        lines.append(f"{dt} 集保資料：400 張以上持有 {big:.2f}%，1,000 張以上持有 {huge:.2f}%，10 張以下持有 {small:.2f}%。")
    elif td is None and not any(u.startswith("集保") for u in un):
        un.append("集保股權分散：沒有這檔的資料")
    if lines:
        secs.append(Section("holders", "股權結構", "外資持股比率每日公布；集保股權分散每週公布一次，依持股張數分級，可以看出股票集中在大戶還是散戶手上。", lines,
                            ["大戶包含公司派、法人、外資保管帳戶，不一定是「主力」。", "單一週的數字意義有限，要看連續幾週的變化方向；免費來源只有最新一週。"], fs))
    if not secs:
        raise errors[0] if errors else ProviderError("法人與持股", "沒有這檔的資料")
    return SectionReport(inst, as_of, secs, b.all, tables, un, ["三大法人買賣超是流量，和美股 13F 的季底持有量是不同的東西，不能互相比較。", "FinMind 資料限非商業用途。"])


def _us(inst: Instrument) -> SectionReport:
    b, un, secs, tables = Book(f"{inst.code} {inst.company_name}"), [], [], {}

    def opt(what, fn):
        try:
            return fn()
        except (ProviderError, ValueError, KeyError) as e:
            log.warning("%s %s 取得失敗：%s", inst.code, what, e)
            un.append(f"{what}：{getattr(e, 'reason', type(e).__name__)}")
            return None
    as_of = date.today()
    h = opt("機構持股", lambda: dd.yahoo_holders(inst))
    if h:
        fs, lines, src = b.new(), [], "Yahoo Finance（整理自 13F，非官方）"
        top = h["top"]
        rep_d = ""
        if len(top):
            rep_d = f"{pd.Timestamp(top['Date Reported'].max()):%Y-%m-%d}"
            t = top.head(10)
            tables["holders"] = pd.DataFrame({"機構": t["Holder"], "持股比例%": (t["pctHeld"] * 100).round(2), "股數": t["Shares"],
                                              "較上季變化%": (t["pctChange"] * 100).round(2) if "pctChange" in t else np.nan,
                                              "申報基準日": pd.to_datetime(t["Date Reported"]).dt.strftime("%Y-%m-%d")})
            s10 = float(t["pctHeld"].sum() * 100)
            b.put("own.inst.top10", "前十大機構合計持股", s10, "%", rep_d, src)
            lines.append(f"前十大機構合計持有 {s10:.2f}%（{rep_d} 的申報）。")
        for k, fid, lab in (("institutionsPercentHeld", "pct", "機構持股比例"), ("insidersPercentHeld", "insider", "內部人持股比例")):
            v = h["major"].get(k)
            if good(v):
                b.put(f"own.inst.{fid}", lab, v * 100, "%", rep_d, src)
                lines.append(f"{lab} {v * 100:.2f}%。")
        if lines:
            secs.append(Section("inst", "機構持股（13F）", "13F 是大型機構每季向 SEC 申報的「季底持有量」，最慢在季末 45 天後才公布，看到時可能已經過時。"
                                "它是存量，不是每天的買賣，也不包含放空部位。", lines,
                                ["大型機構很多是指數型基金，持股增減可能只是追蹤指數。", "13F 看不到公布之後的買賣，不能用來判斷機構現在在做什麼。"], fs))
    si = opt("融券餘額", lambda: dd.short_interest(inst))
    if si:
        fs, x, src = b.new(), si[-1], "FINRA"
        d = x["settlementDate"]
        q, dc = float(x["currentShortPositionQuantity"]) / 1e4, x.get("daysToCoverQuantity")
        b.put("own.short.qty", "融券餘額", q, "萬股", d, src, 0)
        lines = [f"{d} 融券餘額 {q:,.0f} 萬股。"]
        if len(si) >= 2 and si[-2]["currentShortPositionQuantity"]:
            c = (x["currentShortPositionQuantity"] / si[-2]["currentShortPositionQuantity"] - 1) * 100
            b.put("own.short.chg", "融券較上期變化", c, "%", d, src, 1)
            lines.append(f"較上一期（{si[-2]['settlementDate']}）{c:+.1f}%。")
            b.put("own.short.prev_date", "上一期融券基準日", si[-2]["settlementDate"], "", d, src)
        if good(dc):
            b.put("own.short.dtc", "回補天數（融券 ÷ 日均量）", dc, "天", d, src)
            lines.append(f"回補天數 {dc:.2f} 天。")
        secs.append(Section("short", "融券（Short Interest）", "融券餘額是目前被放空、還沒買回的股數。FINRA 每月公布兩次，而且有落後。"
                            "回補天數是以平均成交量計算，放空者全部買回需要幾天。", lines,
                            ["融券多代表看空的人多，但其中也有套利與避險，不全是看跌。", "回補天數高時，股價若快速上漲可能引發集中回補。"], fs))
    ins = opt("內部人交易", lambda: dd.insiders(inst)) if inst.asset_type == "stock" else None
    if inst.asset_type != "stock":
        un.append("內部人交易：ETF 不適用")
    if ins is not None:
        tx, n_form, n_read = ins
        fs, src = b.new(), "SEC Form 4"
        d = f"{date.today():%Y-%m-%d}"
        buy, sell = [t for t in tx if t["code"] == "P"], [t for t in tx if t["code"] == "S"]
        lines = []
        b.put("own.insider.forms", "近 90 天 Form 4 份數", n_form, "份", d, src, 0)
        for k, ts, lab in (("buy", buy, "買進"), ("sell", sell, "賣出")):
            people, shares = len({t["name"] for t in ts}), float(np.nansum([t["shares"] for t in ts])) / 1e4
            b.put(f"own.insider.{k}_people", f"公開市場{lab}人數", people, "人", d, src, 0)
            b.put(f"own.insider.{k}_shares", f"公開市場{lab}股數", shares, "萬股", d, src, 2)
            lines.append(f"公開市場{lab}：{people} 人、{shares:,.2f} 萬股。")
        plan = sum(t["plan"] for t in sell)
        if sell:
            b.put("own.insider.plan", "賣出中屬於預定計畫（10b5-1）的筆數", plan, "筆", d, src, 0)
            b.put("own.insider.sell_n", "公開市場賣出筆數", len(sell), "筆", d, src, 0)
            lines.append(f"賣出 {len(sell)} 筆中有 {plan} 筆屬於事先排定的計畫。")
        b.put("own.insider.read", "實際讀取的 Form 4 份數", n_read, "份", d, src, 0)
        lines.insert(0, f"近 90 天有 {n_form} 份申報，" + ("以下為全部申報的統計。" if n_read == n_form else f"以下只統計最近 {n_read} 份，不是全部。"))
        secs.append(Section("insider", "內部人交易", "公司主管、董事買賣自家股票，要在兩個營業日內向 SEC 申報（Form 4）。這裡只算公開市場的買進與賣出，"
                            "不含獎酬股票、選擇權履約與繳稅代扣。", lines,
                            ["內部人賣出的原因很多（繳稅、分散投資、預定計畫），訊號較弱。", "多位內部人同時用自己的錢買進，通常被認為比較有參考價值，但仍不保證股價表現。"], fs))
        if tx:
            t = pd.DataFrame(sorted(tx, key=lambda r: r["date"], reverse=True)[:15])
            tables["insiders"] = pd.DataFrame({"日期": t["date"], "姓名": t["name"], "職稱": t["title"], "買賣": t["code"].map({"P": "買進", "S": "賣出"}),
                                               "股數": t["shares"], "價格": t["price"], "預定計畫": t["plan"].map({True: "是", False: ""})})
    un.append("ETF 持股明細：沒有免費且授權明確的來源")
    if not secs:
        raise ProviderError("法人與持股", "；".join(un[:3]))
    return SectionReport(inst, as_of, secs, b.all, tables, un, ["美股沒有像台股三大法人那樣的每日買賣超資料。"])
