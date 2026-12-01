"""大盤指數：台股（加權、櫃買）與美股（S&P 500、那斯達克、道瓊、費半、VIX）。

- 指數單位是「點」，不是幣別；指數沒有除權息還原的問題，一律用原始點數。
- 成交金額只採用官方（證交所、櫃買中心）或 FinMind 整理的官方數字；美股指數不提供。
- 每個指數獨立載入：其中一個失敗，不影響其他指數。
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .instruments import Instrument
from .net import ProviderError, cached, http_get, log
from .normalize import finalize, parse_roc_date, session_index, to_number
from .providers.base import Bars, DataKind
from .providers.sources import FinMindPriceProvider, YahooPriceProvider, _now
from .quality import QualityReport, check


@dataclass(frozen=True)
class IndexDef:
    key: str
    name: str
    market: str            # TW / US
    yahoo: str | None
    note: str
    volatility: bool = False   # VIX：波動率指數，漲跌不代表股市漲跌

    @property
    def instrument(self) -> Instrument:
        exchange = {"TPEx": "TPEX", "TAIEX": "TWSE"}.get(self.key, "指數")
        return Instrument(f"{self.market}:INDEX:{self.key}", self.key, self.name, self.market,  # type: ignore[arg-type]
                          exchange, "index", True, {"yahoo": self.yahoo or ""})


INDICES: dict[str, IndexDef] = {d.key: d for d in (
    IndexDef("TAIEX", "加權指數", "TW", "^TWII", "所有上市普通股依市值加權，台積電占比很高"),
    IndexDef("TPEx", "櫃買指數", "TW", None, "上櫃股票依市值加權，中小型股為主"),
    IndexDef("GSPC", "S&P 500", "US", "^GSPC", "美國 500 家大型企業，最常用來代表美股大盤"),
    IndexDef("IXIC", "那斯達克綜合", "US", "^IXIC", "那斯達克上市公司，科技股比重高"),
    IndexDef("DJI", "道瓊工業", "US", "^DJI", "30 家大型企業，依股價（不是市值）加權"),
    IndexDef("SOX", "費城半導體", "US", "^SOX", "美國掛牌的半導體類股，和台股電子股連動高"),
    IndexDef("VIX", "VIX 波動率", "US", "^VIX", "由 S&P 500 選擇權推算的預期波動；越高代表市場越不安", True),
)}


@dataclass
class IndexSnapshot:
    index: IndexDef
    bars: Bars | None = None
    report: QualityReport | None = None
    error: str = ""                        # 無法取得的原因
    official_date: date | None = None      # 官方最新收盤日
    official_close: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.bars is not None and not self.bars.empty

    @property
    def frame(self) -> pd.DataFrame:
        return self.bars.frame if self.bars is not None else pd.DataFrame()

    @property
    def kind(self) -> DataKind:
        return DataKind(self.frame["kind"].iloc[-1]) if self.ok else DataKind.UNAVAILABLE

    @property
    def close(self) -> float | None:
        return float(self.frame["close"].iloc[-1]) if self.ok else None

    @property
    def change(self) -> tuple[float, float] | None:
        """(漲跌點數, 漲跌幅 %)；不足兩天時回傳 None。"""
        if not self.ok or len(self.frame) < 2:
            return None
        a, b = float(self.frame["close"].iloc[-1]), float(self.frame["close"].iloc[-2])
        return a - b, (a / b - 1) * 100

    @property
    def cross_check(self) -> tuple[bool, float, float] | None:
        """(是否一致, 本頁收盤, 官方收盤)；沒有同一天可比對時回傳 None。"""
        if not self.ok or self.official_date is None or self.official_close is None:
            return None
        row = self.frame[self.frame.index.date == self.official_date]
        if row.empty:
            return None
        ours = float(row["close"].iloc[0])
        return abs(ours / self.official_close - 1) <= 0.001, ours, self.official_close


class TwOfficialIndex:
    """證交所 FMTQIK（加權指數、成交金額）與櫃買中心 tpex_index。兩者都只有最近約一個月。"""

    FMTQIK = "https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK"
    TPEX = "https://www.tpex.org.tw/openapi/v1/tpex_index"

    @cached(ttl=1800)
    def taiex(self) -> pd.DataFrame:
        return parse_fmtqik(http_get("twse", self.FMTQIK, timeout=20).json())

    @cached(ttl=1800)
    def tpex(self) -> pd.DataFrame:
        return parse_tpex_index(http_get("tpex", self.TPEX, timeout=20).json())


def parse_fmtqik(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame([{"d": parse_roc_date(r["Date"]), "close": to_number(r["TAIEX"]),
                        "turnover": to_number(r["TradeValue"])} for r in rows])
    return df.set_index("d").sort_index() if len(df) else df


def parse_tpex_index(rows: list[dict]) -> pd.DataFrame:
    """櫃買指數這支 API 用西元日期（20261130），和同網站其他 API 的民國日期不同。"""
    df = pd.DataFrame([{"d": pd.to_datetime(r["Date"], format="%Y%m%d").date(), "open": to_number(r["Open"]),
                        "high": to_number(r["High"]), "low": to_number(r["Low"]), "close": to_number(r["Close"])}
                       for r in rows])
    return df.set_index("d").sort_index() if len(df) else df


_yahoo, _finmind, _official = YahooPriceProvider(), FinMindPriceProvider(), TwOfficialIndex()


def _try(what: str, fn):
    try:
        return fn()
    except (ProviderError, ValueError, KeyError, TypeError) as e:
        log.warning("%s 取得失敗：%s", what, e)
        return None


def _taiex(idx: IndexDef, start: date) -> tuple[Bars, pd.DataFrame | None, list[str]]:
    inst, notes = idx.instrument, []
    fm = _try("加權指數（FinMind）", lambda: _finmind.get_daily(inst, start))
    bars = _try("加權指數（Yahoo）", lambda: _yahoo.get_daily(inst, start))
    if bars is None or bars.empty:
        if fm is None or fm.empty:
            raise ProviderError("加權指數", "Yahoo 與 FinMind 都無法取得")
        bars = fm
        notes.append("Yahoo 無法使用，改用 FinMind（只有收盤後資料）。")
    off = _try("加權指數（證交所）", _official.taiex)
    # 成交金額：FinMind 提供歷史，證交所官方數字優先
    frame = bars.frame.copy()
    frame["volume"], frame["turnover"] = np.nan, np.nan
    if fm is not None and not fm.empty:
        frame["turnover"] = fm.frame["turnover"].reindex(frame.index)
    if off is not None and len(off):
        official = pd.Series(frame.index.date, index=frame.index).map(off["turnover"])
        frame["turnover"] = official.fillna(frame["turnover"])
    return replace(bars, frame=frame, adjusted=None, notes=[]), off, notes


def _tpex(idx: IndexDef, start: date) -> tuple[Bars, pd.DataFrame | None, list[str]]:
    inst, notes = idx.instrument, []
    off = _try("櫃買指數（櫃買中心）", _official.tpex)
    fm = _try("櫃買指數（FinMind）", lambda: _finmind.get_daily(inst, start))
    if fm is not None and not fm.empty:
        frame = fm.frame.copy()
        frame["volume"] = np.nan
        return replace(fm, frame=frame, adjusted=None, notes=[]), off, notes
    if off is None or off.empty:
        raise ProviderError("櫃買指數", "FinMind 與櫃買中心都無法取得")
    df = off.copy()
    df.index = session_index(inst, df.index)
    notes.append("FinMind 無法使用，改用櫃買中心官方資料（只有最近約一個月，沒有成交金額）。")
    return Bars(inst, finalize(inst, df, _now()), None, "櫃買中心 OpenAPI", _now()), off, notes


def load_index(key: str, days: int = 400) -> IndexSnapshot:
    """載入單一指數。任何失敗都寫進 snapshot.error，不丟例外、不用其他數字代替。"""
    idx = INDICES[key]
    start = date.today() - timedelta(days=days)
    off, notes = None, []
    try:
        if key == "TAIEX":
            bars, off, notes = _taiex(idx, start)
        elif key == "TPEx":
            bars, off, notes = _tpex(idx, start)
        else:
            src = _yahoo.get_daily(idx.instrument, start)
            frame = src.frame.copy()
            frame["volume"] = np.nan   # 各指數的 Yahoo 成交量口徑不一致，不採用
            bars = replace(src, frame=frame, adjusted=None, notes=[])
    except ProviderError as e:
        return IndexSnapshot(idx, error=e.reason)
    if bars.empty:
        return IndexSnapshot(idx, error=f"{bars.source} 沒有回傳資料")
    bars, rep = check(bars)
    # 指數沒有漲跌幅限制，VIX 單日大幅跳動屬正常；美股指數本來就沒有成交金額，不必提示
    rep.messages = [(lv, t) for lv, t in rep.messages
                    if "成交金額" not in t and not (idx.volatility and "單日漲跌" in t)]
    snap = IndexSnapshot(idx, bars, rep, notes=notes)
    if off is not None and len(off):
        snap.official_date, snap.official_close = off.index[-1], float(off["close"].iloc[-1])
    return snap


def reading(snap: IndexSnapshot) -> list[str]:
    """依固定規則描述目前位置（只描述事實，不預測）。"""
    if not snap.ok:
        return []
    c = snap.frame["close"]
    last = float(c.iloc[-1])
    if snap.index.volatility:
        pct = float((c < last).mean() * 100)
        return [f"VIX {last:.2f}，高於期間內 {pct:.0f}% 的交易日。"]
    out = []
    for n, label in ((20, "月線"), (60, "季線")):
        if len(c) >= n:
            ma = float(c.rolling(n).mean().iloc[-1])
            out.append(f"{'站上' if last > ma else '低於'}{label}（{ma:,.2f}）{abs(last / ma - 1) * 100:.2f}%")
    hi = float(c.max())
    out.append(f"距離期間最高收盤（{hi:,.2f}）{(last / hi - 1) * 100:.2f}%" if last < hi else "收盤為期間最高")
    return out


def rebased(snaps: list[IndexSnapshot], days: int) -> pd.DataFrame:
    """把多個指數換算成「起點 = 100」，方便比較（只用已收盤資料；以共同的第一個日期為起點）。"""
    cols = {}
    for s in snaps:
        if s.ok:
            f = s.frame[s.frame["kind"] == DataKind.HISTORICAL.value]
            cols[s.index.name] = pd.Series(f["close"].values, index=pd.DatetimeIndex(f.index.date))
    if not cols:
        return pd.DataFrame()
    df = pd.DataFrame(cols).sort_index()
    df = df[df.index >= pd.Timestamp(date.today() - timedelta(days=days))]
    both = df.dropna()
    if both.empty:
        return pd.DataFrame()
    return df.loc[both.index[0]:] / both.iloc[0] * 100
