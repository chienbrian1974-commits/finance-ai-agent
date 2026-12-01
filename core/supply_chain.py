"""供應鏈：讀取 data/supply_chain 的關係資料（每一條都有出處），並批次取得股價。

- 關係只來自公司文件或媒體報導，不用 AI 推測；出處沒有說明供應品項時就留空。
- 一條關係是「誰供應誰」，所以同一份資料可以從任何一家公司往上游或下游看。
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .instruments import Instrument, load_master
from .net import ProviderError, limiter, log, memo

DIR = Path(__file__).resolve().parent.parent / "data" / "supply_chain"
# 美股掛牌的 ADR 與台股是同一家公司
ALIAS = {"US:TSM": "TW:2330", "US:UMC": "TW:2303", "US:ASX": "TW:3711", "US:SKHY": "KR:000660"}
SHORT = {"US:TSLA": "Tesla 特斯拉", "US:AAPL": "Apple 蘋果", "US:NVDA": "NVIDIA 輝達", "US:AMD": "AMD 超微", "US:AVGO": "Broadcom 博通",
         "US:QCOM": "Qualcomm 高通", "US:MU": "Micron 美光", "US:FN": "Fabrinet", "US:GFS": "GlobalFoundries 格羅方德",
         "US:AMKR": "Amkor 艾克爾", "US:CRUS": "Cirrus Logic", "US:SWKS": "Skyworks", "US:CSCO": "Cisco 思科", "US:NOK": "Nokia",
         "US:AMZN": "Amazon 亞馬遜", "US:LRCX": "Lam Research 科林研發", "US:KLAC": "KLA 科磊", "US:ENTG": "Entegris 英特格",
         "US:UCTT": "Ultra Clean", "US:ICHR": "Ichor", "US:AMAT": "Applied Materials 應材", "US:ASML": "ASML 艾司摩爾",
         "US:CRWV": "CoreWeave", "US:MSFT": "Microsoft 微軟", "US:META": "Meta", "US:ANET": "Arista", "US:CRDO": "Credo",
         "US:ALAB": "Astera Labs", "US:SIMO": "慧榮 Silicon Motion", "US:CLS": "Celestica", "US:GOOGL": "Alphabet（Google）",
         "US:CIEN": "Ciena", "US:DELL": "Dell 戴爾", "US:HPE": "HPE 慧與", "US:IBM": "IBM", "US:TXN": "Texas Instruments 德儀",
         "US:INTC": "Intel 英特爾", "US:AOSL": "Alpha & Omega 萬國半導體", "US:SONY": "Sony 索尼", "US:SMCI": "Supermicro 美超微",
         "US:GLW": "Corning 康寧", "US:COHR": "Coherent", "US:LITE": "Lumentum", "US:ADI": "Analog Devices 亞德諾",
         "US:STM": "STMicro 意法半導體", "US:NXPI": "NXP 恩智浦", "US:ON": "ON Semi 安森美", "US:MMM": "3M", "US:JBL": "Jabil 捷普",
         "US:WDC": "Western Digital", "US:KN": "Knowles"}
# 各市場（時區、收盤時間）：判斷最後一根是盤中還是已收盤
CLOSES = {"TW": ("Asia/Taipei", time(13, 30)), "US": ("America/New_York", time(16, 0)), "KR": ("Asia/Seoul", time(15, 30)),
          "JP": ("Asia/Tokyo", time(15, 30)), "CN": ("Asia/Shanghai", time(15, 0))}
MARKET_NAME = {"TW": "台股", "US": "美股", "KR": "韓國", "JP": "日本", "CN": "中國", "X": ""}


@dataclass(frozen=True)
class Source:
    id: str
    type: str          # 公司文件 / 媒體報導
    title: str
    date: date
    url: str

    @property
    def official(self) -> bool:
        return self.type == "公司文件"


@dataclass(frozen=True)
class Company:
    key: str
    name: str
    yahoo: str = ""
    currency: str = ""
    note: str = ""                      # 未上市等說明
    instrument: Instrument | None = None  # 台股、美股才有，可以進個股研究頁

    @property
    def market(self) -> str:
        return self.key.split(":")[0]

    @property
    def label(self) -> str:
        code = self.key.split(":")[1]
        return f"{code} {self.name}" if self.instrument else self.name


@dataclass
class Partner:
    """某家公司的一個上游或下游夥伴；同一對公司可能有好幾個出處。"""
    company: Company
    items: list[str] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)

    @property
    def official(self) -> bool:
        return any(s.official for s in self.sources)

    @property
    def role(self) -> str:
        return "、".join(self.items) or "出處未說明供應內容"

    @property
    def latest(self) -> date:
        return max(s.date for s in self.sources)


@dataclass(frozen=True)
class Price:
    close: float
    change_pct: float
    session: date
    intraday: bool


def _read(name: str) -> list[dict]:
    with (DIR / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def sources() -> dict[str, Source]:
    return {r["id"]: Source(r["id"], r["type"], r["title"], date.fromisoformat(r["date"]), r["url"]) for r in _read("sources.csv")}


@lru_cache(maxsize=1)
def relations() -> list[dict]:
    return _read("relations.csv")


@lru_cache(maxsize=1)
def companies() -> dict[str, Company]:
    out = {r["key"]: Company(r["key"], r["name"], r["yahoo"], r["currency"], "" if r["yahoo"] else r["market"]) for r in _read("foreign.csv")}
    master = load_master()
    for r in relations():
        for key in (r["supplier"], r["customer"]):
            if key in out:
                continue
            market, code = key.split(":", 1)
            inst = master[market][code]
            out[key] = Company(key, SHORT.get(key, inst.company_name), inst.yahoo, inst.currency, "", inst)
    return out


def resolve(symbol: str) -> str | None:
    key = ALIAS.get(symbol, symbol)
    return key if key in companies() else None


def _partners(key: str, mine: str, other: str) -> list[Partner]:
    out: dict[str, Partner] = {}
    for r in relations():
        if r[mine] != key:
            continue
        p = out.setdefault(r[other], Partner(companies()[r[other]]))
        if r["item"] and r["item"] not in p.items:
            p.items.append(r["item"])
        src = sources()[r["source"]]
        if src not in p.sources:
            p.sources.append(src)
    return sorted(out.values(), key=lambda p: (not p.official, not p.items))


def upstream(key: str) -> list[Partner]:
    return _partners(key, "customer", "supplier")


def downstream(key: str) -> list[Partner]:
    return _partners(key, "supplier", "customer")


def second_tier(key: str) -> list[tuple[Partner, Company]]:
    """上游的上游：(供應商, 它供應的那家上游公司)。"""
    out, seen = [], {key} | {p.company.key for p in upstream(key)}
    for t1 in upstream(key):
        for p in upstream(t1.company.key):
            if p.company.key not in seen:
                out.append((p, t1.company))
    return out


def is_intraday(market: str, session: date, now: datetime) -> bool:
    tz, close = CLOSES[market]
    local = now.astimezone(ZoneInfo(tz))
    return session == local.date() and local.time() < close


def parse_prices(raw: pd.DataFrame, want: dict[str, Company], now: datetime) -> dict[str, Price]:
    """收盤價用原始價，漲跌幅用還原價（扣除除權息）。資料不足兩天就不算，不補值。"""
    out = {}
    have = set(raw.columns.get_level_values(0))
    for key, c in want.items():
        if c.yahoo not in have:
            continue
        d = raw[c.yahoo].dropna(subset=["Close", "Adj Close"])
        if len(d) < 2 or d["Adj Close"].iloc[-2] <= 0:
            continue
        session = d.index[-1].date()
        if (now.date() - session).days > 10:      # 停牌或資料中斷：太舊的價格不當成目前行情
            continue
        out[key] = Price(float(d["Close"].iloc[-1]), float(d["Adj Close"].iloc[-1] / d["Adj Close"].iloc[-2] - 1) * 100,
                         session, is_intraday(c.market, session, now))
    return out


def prices(keys: list[str]) -> dict[str, Price]:
    """批次取得股價（快取 10 分鐘）。沒拿到的公司不會出現在結果裡。"""
    want = {k: companies()[k] for k in sorted(set(keys)) if companies()[k].yahoo}
    if not want:
        return {}

    def load():
        import yfinance as yf

        limiter.acquire("yahoo")
        try:
            raw = yf.download([c.yahoo for c in want.values()], period="1mo", auto_adjust=False, group_by="ticker",
                              progress=False, threads=True)
        except Exception as e:  # noqa: BLE001
            raise ProviderError("Yahoo Finance", f"批次報價失敗（{type(e).__name__}）") from e
        out = parse_prices(raw, want, datetime.now(ZoneInfo("UTC"))) if raw is not None and len(raw) else {}
        if not out:
            raise ProviderError("Yahoo Finance", "沒有回傳任何股價")
        if len(out) < len(want):
            log.warning("供應鏈報價缺 %s", [k for k in want if k not in out])
        return out

    return memo(("supply_prices", tuple(want)), 600, load)
