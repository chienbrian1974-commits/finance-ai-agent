"""每日焦點股：用公開、固定的條件，從流動性高的股票中篩選。

- 這是「條件篩選」，不是投資建議：列出符合的條件、需要留意的風險，以及同一套條件過去的表現。
- 只用已收盤的資料；台股最新收盤必須與官方一致才列入，官方公告的注意股／處置股一律排除。
- 過去表現用同一份程式計算（同一個條件函式），避免「篩選一套、回測另一套」。
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd
import ta

from .instruments import SYMBOL_DIR, Instrument, load_master
from .net import ProviderError, http_get, limiter, log, memo
from .normalize import to_number
from .providers.sources import TwOfficialDailyProvider
from .validation import expected_last_session, market_phase

TW_POOL, MAX_PICKS, HOLD = 80, 100, 20        # MAX_PICKS：名單上限（股票池最多 100 檔，等於全部列出）
_official = TwOfficialDailyProvider()


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    rules: str
    watch: str
    tw_only: bool = False
    technical: bool = True


STRATEGIES = {s.key: s for s in (
    Strategy("trend", "趨勢偏強", "收盤 > 月線 > 季線、月線往上、RSI 50～70、MACD 柱狀體為正、距離月線 8% 以內",
             "趨勢可能隨時反轉；跌破月線代表條件不再成立。"),
    Strategy("volume", "量增上漲", "單日上漲 2% 以上、成交量達 20 日均量 1.5 倍以上、收盤在月線之上、不是一價鎖死",
             "單日爆量也可能是短線過熱，要看後續量能是否延續。"),
    Strategy("rebound", "跌深轉強", "近 10 日 RSI 曾低於 35、收盤站回 5 日線、當日上漲、MACD 柱狀體連續 2 日回升",
             "原本的下跌趨勢可能還沒結束，反彈失敗的機會不低。"),
    Strategy("value", "評價偏低", "本益比 15 倍以下（且為正）、殖利率 4% 以上、股價淨值比 2 以下",
             "便宜通常有原因：獲利可能正在下滑，過去的股利也不保證未來照發。", True, False),
)}


@dataclass
class Pick:
    instrument: Instrument
    close: float
    change_pct: float
    turnover: float | None
    reasons: list[str]
    cautions: list[str]


@dataclass
class History:
    """同一條件過去的表現（隔日起持有 20 個交易日），與「同一批股票任意一天」相比。"""
    n: int
    up_ratio: float
    median: float
    base_up: float
    base_median: float
    half_diffs: tuple[float, float] = (0.0, 0.0)   # 前半段、後半段：中位數與平均的差

    @property
    def verdict(self) -> str:
        if self.n < 30:
            return "樣本太少，無法判斷"
        # 前後兩段時間都要差 1 個百分點以上，才不會把一時的巧合當成有效
        if all(d > 1 for d in self.half_diffs):
            return "兩段時間都優於平均"
        if all(d < -1 for d in self.half_diffs):
            return "兩段時間都不如平均"
        return "與平均差不多，或前後不一致"


@dataclass
class ScreenResult:
    market: str
    session: date
    picks: dict[str, list[Pick]]
    matched: dict[str, int]
    history: dict[str, History]
    pool: int
    excluded: dict[str, list[str]]
    notes: list[str] = field(default_factory=list)


# ---- 指標與條件 ----------------------------------------------------------------
def features(df: pd.DataFrame) -> pd.DataFrame:
    d = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    c = d["Close"]
    for n in (5, 20, 60):
        d[f"m{n}"] = c.rolling(n).mean()
    d["chg"] = c.pct_change() * 100
    d["m20_up"] = d["m20"] > d["m20"].shift(5)
    d["dist20"] = (c / d["m20"] - 1) * 100
    d["rsi"] = ta.momentum.RSIIndicator(c, window=14).rsi()
    d["hist"] = ta.trend.MACD(c, window_slow=26, window_fast=12, window_sign=9).macd_diff()
    d["vol_ratio"] = d["Volume"] / d["Volume"].rolling(20).mean()
    d["rsi_low10"] = d["rsi"].rolling(10).min()
    d["vola20"] = d["chg"].rolling(20).std()
    return d


def conditions(d: pd.DataFrame) -> pd.DataFrame:
    """每一天是否符合各條件。今日篩選與歷史檢驗共用這個函式，只使用當天以前的資料。"""
    locked = d["High"] <= d["Low"] * 1.001
    return pd.DataFrame({
        "trend": (d["Close"] > d["m20"]) & (d["m20"] > d["m60"]) & d["m20_up"] & d["rsi"].between(50, 70)
        & (d["hist"] > 0) & (d["dist20"] < 8),
        "volume": (d["chg"] >= 2) & (d["vol_ratio"] >= 1.5) & (d["Close"] > d["m20"]) & ~locked,
        "rebound": (d["rsi_low10"] < 35) & (d["Close"] > d["m5"]) & (d["chg"] > 0)
        & (d["hist"] > d["hist"].shift(1)) & (d["hist"].shift(1) > d["hist"].shift(2)),
    }).fillna(False)


def reasons_for(key: str, r: pd.Series) -> list[str]:
    if key == "trend":
        return [f"收盤 {r.Close:,.2f} > 月線 {r.m20:,.2f} > 季線 {r.m60:,.2f}", f"RSI {r.rsi:.1f}", f"距離月線 {r.dist20:+.1f}%"]
    if key == "volume":
        return [f"當日 {r.chg:+.1f}%", f"成交量為 20 日均量 {r.vol_ratio:.1f} 倍", f"收盤高於月線 {r.m20:,.2f}"]
    return [f"近 10 日 RSI 最低 {r.rsi_low10:.1f}，目前 {r.rsi:.1f}", f"站回 5 日線 {r.m5:,.2f}", f"當日 {r.chg:+.1f}%"]


def cautions_for(r: pd.Series, val: dict | None) -> list[str]:
    out = []
    if r.rsi > 70:
        out.append(f"RSI {r.rsi:.0f}，短線偏熱")
    if r.Close < r.m60:
        out.append(f"仍在季線 {r.m60:,.2f} 之下")
    if r.dist20 > 10:
        out.append(f"高於月線 {r.dist20:.0f}%，乖離較大")
    if r.vola20 > 4:
        out.append(f"近 20 日波動大（每日標準差 {r.vola20:.1f}%）")
    if val is not None:
        pe = val.get("pe", np.nan)
        if pd.isna(pe) or pe <= 0:
            out.append("沒有本益比（近四季可能虧損）")
        elif pe > 40:
            out.append(f"本益比 {pe:.0f} 倍，評價偏高")
    return out


def backtest(frames: dict[str, pd.DataFrame]) -> dict[str, History]:
    """每檔股票「條件開始成立」的那天算一次；隔日收盤進場，觀察之後 20 個交易日。"""
    hits: dict[str, list[pd.Series]] = {"trend": [], "volume": [], "rebound": []}
    base: list[pd.Series] = []
    for d in frames.values():
        c = d["Close"]
        fwd = (c.shift(-(HOLD + 1)) / c.shift(-1) - 1) * 100
        valid = fwd.notna() & d["m60"].notna()
        base.append(fwd[valid])
        cond = conditions(d)
        for k in hits:
            hits[k].append(fwd[cond[k] & ~cond[k].shift(1, fill_value=False) & valid])
    allb = pd.concat(base) if base else pd.Series(dtype=float)
    if allb.empty:
        return {}
    mid = allb.index.min() + (allb.index.max() - allb.index.min()) / 2
    out = {}
    for k, parts in hits.items():
        v = pd.concat(parts)
        halves = [float(v[m(v)].median() - allb[m(allb)].median()) if m(v).any() else 0.0
                  for m in (lambda x: x.index <= mid, lambda x: x.index > mid)]
        out[k] = History(len(v), float((v > 0).mean() * 100) if len(v) else 0.0, float(v.median()) if len(v) else 0.0,
                         float((allb > 0).mean() * 100), float(allb.median()), (halves[0], halves[1]))
    return out


# ---- 資料 ----------------------------------------------------------------------
def _valuation() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for src, url, f in (
        ("twse", "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL", ("Code", "PEratio", "DividendYield", "PBratio")),
        ("tpex", "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis",
         ("SecuritiesCompanyCode", "PriceEarningRatio", "YieldRatio", "PriceBookRatio"))):
        for r in http_get(src, url, timeout=30).json():
            out[r[f[0]].strip()] = {"pe": to_number(r[f[1]]), "yield": to_number(r[f[2]]), "pb": to_number(r[f[3]])}
    return out


def _flagged() -> dict[str, str]:
    """官方公告的注意股與處置股 → 排除原因。取不到時丟出 ProviderError（不在缺少風險名單的情況下列股票）。"""
    out: dict[str, str] = {}
    base_tw, base_tp = "https://openapi.twse.com.tw/v1/announcement/", "https://www.tpex.org.tw/openapi/v1/"
    for src, url, code, why in (
        ("twse", base_tw + "notice", "Code", "注意股"), ("twse", base_tw + "punish", "Code", "處置股"),
        ("tpex", base_tp + "tpex_trading_warning_information", "SecuritiesCompanyCode", "注意股"),
        ("tpex", base_tp + "tpex_disposal_information", "SecuritiesCompanyCode", "處置股")):
        for r in http_get(src, url, timeout=30).json():
            c = str(r.get(code, "")).strip()
            if re.fullmatch(r"\d{4}[A-Z]?", c):
                out[c] = why
    return out


def _download(insts: list[Instrument]) -> dict[str, pd.DataFrame]:
    """一次批次下載約 2 年還原日 K。"""
    import yfinance as yf

    limiter.acquire("yahoo")
    try:
        raw = yf.download([i.yahoo for i in insts], period="2y", auto_adjust=True, group_by="ticker", progress=False, threads=True)
    except Exception as e:  # noqa: BLE001
        raise ProviderError("Yahoo Finance", f"批次下載失敗（{type(e).__name__}）") from e
    out = {}
    for i in insts:
        if i.yahoo in raw.columns.get_level_values(0):
            d = raw[i.yahoo].dropna(subset=["Open", "High", "Low", "Close"])
            if len(d) >= 130:
                out[i.code] = d
    if not out:
        raise ProviderError("Yahoo Finance", "沒有回傳任何股票的歷史資料")
    return out


# ---- 主流程 --------------------------------------------------------------------
def _screen_tw() -> ScreenResult:
    master = load_master()["TW"]
    rows = {**_official._table("TWSE"), **_official._table("TPEX")}
    flagged, val = _flagged(), _valuation()
    stocks = {c: r for c, r in rows.items() if c in master and master[c].asset_type == "stock" and pd.notna(r["close"])}
    session = max(r["session_date"] for r in stocks.values())
    days = {x: max(r["session_date"] for c, r in stocks.items() if master[c].exchange == x) for x in ("TWSE", "TPEX")}
    ranked = sorted((c for c, r in stocks.items() if r["session_date"] == session and r["close"] >= 10 and pd.notna(r["turnover"])),
                    key=lambda c: -stocks[c]["turnover"])[:TW_POOL]
    excluded = {"官方注意股／處置股": [f"{c} {master[c].company_name}（{flagged[c]}）" for c in ranked if c in flagged],
                "收盤與官方不一致或資料不足": []}
    pool = [c for c in ranked if c not in flagged]
    raw = _download([master[c] for c in pool])
    frames = {}
    for c in pool:
        d = raw.get(c)
        d = d[d.index.date <= session] if d is not None else None   # 去掉今天盤中
        if d is None or d.empty or d.index[-1].date() != session or abs(d["Close"].iloc[-1] / stocks[c]["close"] - 1) > 0.005:
            excluded["收盤與官方不一致或資料不足"].append(f"{c} {master[c].company_name}")
            continue
        frames[c] = features(d)
    res = _collect("TW", session, {c: master[c] for c in frames}, frames, val, {c: stocks[c]["turnover"] for c in frames})
    cheap = []
    for c in frames:
        v = val.get(c, {})
        pe, y, pb = v.get("pe", np.nan), v.get("yield", np.nan), v.get("pb", np.nan)
        if 0 < pe <= 15 and y >= 4 and pb <= 2:
            r = frames[c].iloc[-1]
            cheap.append(Pick(master[c], float(r.Close), float(r.chg), stocks[c]["turnover"],
                              [f"本益比 {pe:.1f}", f"殖利率 {y:.1f}%", f"股價淨值比 {pb:.2f}"], cautions_for(r, v)))
    res.picks["value"], res.matched["value"] = cheap[:MAX_PICKS], len(cheap)
    res.excluded = excluded
    late = [n for x, n in (("TWSE", "上市"), ("TPEX", "上櫃")) if days[x] != session]
    if late:
        res.notes.append(f"{'、'.join(late)}的官方資料還沒更新到 {session:%m/%d}，這次沒有納入。")
    res.notes.append(f"範圍：{session:%Y-%m-%d} 成交金額前 {TW_POOL} 大、股價 10 元以上的上市櫃普通股。")
    return res


def _screen_us() -> ScreenResult:
    master = load_master()["US"]
    with (SYMBOL_DIR / "us_large.csv").open(encoding="utf-8") as f:
        pool = [r["code"] for r in csv.DictReader(f) if r["code"] in master]
    raw = _download([master[c] for c in pool])
    probe = master["AAPL"]
    session = expected_last_session(probe)
    if market_phase(probe) == "盤中":   # 盤中只看前一個已收盤的交易日
        session = max(d.index[d.index.date < session][-1].date() for d in raw.values())
    frames, bad = {}, []
    for c in pool:
        d = raw.get(c)
        d = d[d.index.date <= session] if d is not None else None
        if d is None or d.empty or d.index[-1].date() != session:
            bad.append(f"{c} {master[c].company_name}")
            continue
        frames[c] = features(d)
    if not frames:
        raise ProviderError("Yahoo Finance", f"還沒有 {session} 的美股收盤資料")
    turnover = {c: float(d["Close"].iloc[-1] * d["Volume"].iloc[-1]) for c, d in frames.items()}  # 只用來排序，不顯示
    res = _collect("US", session, {c: master[c] for c in frames}, frames, {}, turnover)
    for ps in res.picks.values():
        for p in ps:
            p.turnover = None
    res.excluded = {"沒有最新收盤資料": bad}
    res.notes += ["範圍：SEC 公司清單中排在最前面的 100 家（大致為大型公司；這份名單是固定快照）。",
                  "美股沒有免費的官方收盤與評價資料，所以沒有官方比對，也沒有「評價偏低」這一類。"]
    return res


def _collect(market: str, session: date, insts: dict[str, Instrument], frames: dict[str, pd.DataFrame],
             val: dict[str, dict], turnover: dict[str, float]) -> ScreenResult:
    picks: dict[str, list[Pick]] = {k: [] for k in ("trend", "volume", "rebound")}
    matched = {k: 0 for k in picks}
    for c in sorted(frames, key=lambda x: -turnover[x]):
        d, last = frames[c], frames[c].iloc[-1]
        today = conditions(d).iloc[-1]
        for k in picks:
            if bool(today[k]):
                matched[k] += 1
                if len(picks[k]) < MAX_PICKS:
                    picks[k].append(Pick(insts[c], float(last.Close), float(last.chg), turnover[c], reasons_for(k, last),
                                         cautions_for(last, val.get(c, {}) if market == "TW" else None)))
    return ScreenResult(market, session, picks, matched, backtest(frames), len(frames), {})


def screen(market: str) -> ScreenResult:
    """結果快取 1 小時。任何必要來源失敗都丟出 ProviderError，不用不完整的資料湊名單。"""
    try:
        return memo(("screener", market), 3600, _screen_tw if market == "TW" else _screen_us)
    except ProviderError:
        raise
    except (KeyError, ValueError, IndexError) as e:
        log.exception("選股失敗")
        raise ProviderError("每日篩選", f"資料格式異常（{type(e).__name__}）") from e
