"""個股總覽：把各面向的已驗證事實整理成「支持／要留意／無法取得」的體檢表。

規則固定而且公開（見每條訊號的文字）；只描述現況，不加總成分數、不給買賣結論。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from . import market_index, news_intel
from .ai.facts import FactSheet
from .analysis import fundamental, ownership, technical
from .instruments import Instrument
from .net import ProviderError, cache, log, memo

PLUS, MINUS, NOTE = "plus", "minus", "note"


@dataclass(frozen=True)
class Signal:
    kind: str
    text: str
    as_of: str = ""


@dataclass
class Facet:
    name: str
    signals: list[Signal] = field(default_factory=list)
    error: str = ""                 # 整個面向都拿不到的原因
    ask: str = ""                   # 接下來可以研究的問題

    def of(self, kind: str) -> list[Signal]:
        return [s for s in self.signals if s.kind == kind]

    @property
    def tone(self) -> str:
        p, m = len(self.of(PLUS)), len(self.of(MINUS))
        if self.error:
            return "不適用" if "不適用" in self.error else "無法取得"
        if not p and not m:
            return "只有參考資訊"
        if p >= 2 * m and p > m:
            return "偏正面"
        if m >= 2 * p and m > p:
            return "要留意"
        return "好壞參半"


@dataclass
class Overview:
    instrument: Instrument
    facets: list[Facet]
    made_at: datetime

    @property
    def story(self) -> list[str]:
        """把各面向放在一起看的描述（不是結論）。"""
        by: dict[str, list[str]] = {}
        for f in self.facets:
            by.setdefault(f.tone, []).append(f.name)
        out = [f"**{tone}**：{'、'.join(by[tone])}" for tone in ("偏正面", "好壞參半", "要留意", "只有參考資訊", "不適用", "無法取得") if tone in by]
        t = {f.name: f.tone for f in self.facets}
        if {t.get("財報與評價"), t.get("技術面")} == {"偏正面", "要留意"}:
            better, worse = ("公司財報", "股價走勢") if t["財報與評價"] == "偏正面" else ("股價走勢", "公司財報")
            out.append(f"💡 {better}偏正面，但{worse}要留意，兩者**不一致**。這正是最值得研究的地方：市場在擔心或期待什麼？")
        elif "偏正面" in by and "要留意" in by:
            out.append("💡 不同面向的訊號**不一致**，先弄清楚是哪一邊的資訊比較新、比較重要。")
        return out


class _Rules:
    """把事實套用到固定規則；事實不存在就跳過（不猜）。"""

    def __init__(self, fs: FactSheet):
        self.fs, self.out = fs, []

    def val(self, fid: str):
        f = self.fs.get(fid)
        return None if f is None else f.value

    def add(self, fid: str, kind: str | None, text: str) -> None:
        f = self.fs.get(fid)
        if f is not None and kind:
            self.out.append(Signal(kind, text, f.as_of))

    def num(self, fid: str, text: str, plus: Callable[[float], bool] = lambda v: False, minus: Callable[[float], bool] = lambda v: False,
            note: bool = False) -> None:
        f = self.fs.get(fid)
        if f is None or isinstance(f.value, str):
            return
        kind = PLUS if plus(f.value) else MINUS if minus(f.value) else NOTE if note else None
        self.add(fid, kind, text.format(v=f.value))


def technical_signals(fs: FactSheet) -> list[Signal]:
    r = _Rules(fs)
    a = r.val("tech.ma.arrangement")
    r.add("tech.ma.arrangement", {"多頭排列": PLUS, "空頭排列": MINUS}.get(a, NOTE), f"均線{a}" if a else "")
    r.num("tech.ma.close_vs_sma60", "收盤比季線 {v:+.1f}%", lambda v: v > 0, lambda v: v < 0)
    r.num("tech.macd.hist", "MACD 柱狀體 {v:+.2f}", lambda v: v > 0, lambda v: v < 0)
    r.num("tech.rsi.rsi14", "RSI {v:.0f}（70 以上偏熱、30 以下偏冷）", minus=lambda v: v > 70, note=True)
    t = r.val("tech.levels.trend")
    r.add("tech.levels.trend", {"上升趨勢": PLUS, "下降趨勢": MINUS}.get(t, NOTE), f"波段高低點：{t}" if t else "")
    for k, name in (("weekly", "週線"), ("monthly", "月線")):
        v = r.val(f"tech.tf.{k}.verdict")
        r.add(f"tech.tf.{k}.verdict", {"偏多": PLUS, "偏空": MINUS}.get(v, NOTE), f"{name}判斷：{v}" if v else "")
    return r.out


def fundamental_signals(fs: FactSheet) -> list[Signal]:
    r = _Rules(fs)
    pos, neg = (lambda v: v > 0), (lambda v: v < 0)
    r.num("fund.mrev.yoy", "月營收年增 {v:+.1f}%", pos, neg)
    r.num("fund.rev.yoy", "財報營收年增 {v:+.1f}%", pos, neg)
    r.num("fund.eps.yoy", "每股盈餘年增 {v:+.1f}%", pos, neg)
    g, gp = r.val("fund.margin.gross"), r.val("fund.margin.gross_prev")
    if g is not None and gp is not None:
        r.add("fund.margin.gross", PLUS if g > gp else MINUS if g < gp else NOTE, f"毛利率 {g:.1f}%（去年同期 {gp:.1f}%）")
    r.num("fund.roe", "股東權益報酬率 {v:.1f}%（15% 以上算高、5% 以下算低）", lambda v: v >= 15, lambda v: v < 5, True)
    fcf = r.fs.get("fund.cf.fcf")
    r.num("fund.cf.fcf", "自由現金流 " + (fcf.display() if fcf else ""), pos, neg)
    r.num("fund.debt.current", "流動比率 {v:.0f}%（低於 100% 要留意）", minus=lambda v: v < 100, note=True)
    r.num("fund.val.pe_rank", "本益比在近 5 年的 {v:.0f}% 位置（80% 以上偏貴、20% 以下偏低）", lambda v: v <= 20, lambda v: v >= 80, True)
    me, med = r.val("fund.peer.pe_me"), r.val("fund.peer.pe_med")
    if me is not None and med is not None:
        r.add("fund.peer.pe_me", NOTE, f"本益比 {me:.1f}，同業中位數 {med:.1f}")
    elif r.val("fund.val.pe") is not None:
        r.num("fund.val.pe", "本益比 {v:.1f}", note=True)
    return r.out


def ownership_signals(fs: FactSheet) -> list[Signal]:
    r = _Rules(fs)
    pos, neg = (lambda v: v > 0), (lambda v: v < 0)
    for k, name in (("foreign", "外資"), ("trust", "投信")):
        r.num(f"own.{k}.d20", name + "近 20 日買賣超 {v:+,.0f} 張", pos, neg)
    # 和「外資近 20 日」是同一件事的不同說法，只當參考，避免重複計算
    r.num("own.foreign.d5", "外資近 5 日買賣超 {v:+,.0f} 張", note=True)
    r.num("own.hold.foreign_chg20", "外資持股比率近 20 日 {v:+.2f} 個百分點", note=True)
    r.num("own.margin.chg5", "融資近 5 日 {v:+,.0f} 張", note=True)
    r.num("own.hold.big400", "400 張以上大戶持股 {v:.1f}%", note=True)
    r.num("own.inst.pct", "機構持股 {v:.1f}%", note=True)
    r.num("own.short.chg", "融券（放空）較上期 {v:+.1f}%", lambda v: v <= -10, lambda v: v >= 10, True)
    buy, sell = r.val("own.insider.buy_people"), r.val("own.insider.sell_people")
    if buy is not None:
        r.add("own.insider.buy_people", PLUS if buy > 0 else NOTE, f"近 90 天內部人公開市場買進 {buy:.0f} 人")
    if sell is not None:      # 內部人賣出常是預定計畫或繳稅，不直接當成負面
        r.add("own.insider.sell_people", NOTE, f"近 90 天內部人公開市場賣出 {sell:.0f} 人（常見原因包含預定計畫與繳稅）")
    return r.out


def news_signals(cards: list, now: datetime) -> list[Signal]:
    """新聞只整理，不判斷好壞：標題情緒不可靠。"""
    recent = [c for c in cards if c.direct and c.time and now - c.time <= timedelta(days=7)]
    if not recent:
        return [Signal(NOTE, "近 7 天沒有標題直接提到這家公司的新聞")]
    out = [Signal(NOTE, f"近 7 天至少有 {len(recent)} 則標題直接提到這家公司的新聞", f"{max(c.time for c in recent):%Y-%m-%d}")]
    return out + [Signal(NOTE, f"〔{c.topic.name}〕{c.title[:46]}{'…' if len(c.title) > 46 else ''}", f"{c.time:%Y-%m-%d}") for c in recent[:3]]


def market_signals(snaps: list) -> list[Signal]:
    out = []
    for s in snaps:
        if not s.ok:
            continue
        c, d = s.frame["close"], f"{s.frame.index[-1]:%Y-%m-%d}"
        for n, lab in ((20, "月線"), (60, "季線")):
            if len(c) >= n:
                gap = (c.iloc[-1] / c.rolling(n).mean().iloc[-1] - 1) * 100
                out.append(Signal(PLUS if gap > 0 else MINUS, f"{s.index.name}{'高於' if gap > 0 else '低於'}{lab} {abs(gap):.1f}%", d))
    return out


ASKS = {
    "技術面": "股價現在是在趨勢中，還是在反彈或整理？到「技術面」看支撐與壓力在哪裡。",
    "財報與評價": "成長能不能延續？現在的價格反映了多少期待？到「財報與評價」看同業比較與本益比走勢。",
    "法人與持股": "誰在買、誰在賣？方向一致嗎？到「法人與持股」看每日變化。",
    "新聞": "最近的消息是一次性的，還是會影響長期獲利？點開原文看。",
    "大盤環境": "這檔股票的漲跌，是自己的原因還是跟著大盤？到「儀表板」比較。",
}


def build(inst: Instrument) -> Overview:
    def tech():
        return technical_signals(memo(("tutor.report", inst.symbol), 900, lambda: technical.analyze(inst)).facts)

    def fund():
        return fundamental_signals(memo(("deep", "fund", inst.symbol), 1800, lambda: fundamental.analyze(inst)).facts)

    def own():
        return ownership_signals(memo(("deep", "own", inst.symbol), 1800, lambda: ownership.analyze(inst)).facts)

    def news():
        return news_signals(news_intel.stock_news(inst), datetime.now(timezone.utc))

    def market():
        keys = (("TPEx",) if inst.exchange == "TPEX" else ("TAIEX",)) if inst.market == "TW" else ("GSPC", "IXIC")
        snaps = [memo(("overview.index", k), 900, lambda k=k: market_index.load_index(k)) for k in keys]
        sig = market_signals(snaps)
        if not sig:
            raise ProviderError("大盤", "指數資料目前無法取得")
        return sig

    jobs = {"技術面": tech, "財報與評價": fund, "法人與持股": own, "新聞": news, "大盤環境": market}
    facets = []
    with ThreadPoolExecutor(len(jobs)) as ex:
        futures = {name: ex.submit(fn) for name, fn in jobs.items()}
        for name, fut in futures.items():
            f = Facet(name, ask=ASKS[name])
            try:
                f.signals = fut.result()
                if not f.signals:
                    f.error = "沒有足夠的資料"
            except ProviderError as e:
                f.error = e.reason
            except Exception as e:  # noqa: BLE001 - 一個面向失敗不影響其他面向
                log.exception("總覽 %s %s 失敗", inst.symbol, name)
                f.error = f"資料格式異常（{type(e).__name__}）"
            facets.append(f)
    return Overview(inst, facets, datetime.now(timezone.utc))


def load(inst: Instrument) -> Overview:
    """全部成功快取 15 分鐘；有面向失敗就不快取太久，下次重試。"""
    key = ("overview", inst.symbol, date.today().isoformat())
    hit = cache.get(key)
    if hit is None:
        hit = build(inst)
        cache.set(key, hit, 60 if any(f.error for f in hit.facets) else 900)
    return hit
