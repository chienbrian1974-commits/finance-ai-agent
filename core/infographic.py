"""財報圖卡：把最新一期財報畫成一張可分享的直式圖（PNG）。

- 所有數字都來自財報與評價模組的已驗證資料；長條的長度依數字計算，座標從 0 開始（有負數時含負數）。
- 缺的資料寫「無法取得」，不留假數字；不給買賣結論。
- 插圖是程式畫的示意圖，不使用任何照片或公司商標。
- 「公司展望」沒有免費的結構化來源，只在使用者自己輸入（含出處）時才出現，並標明未經系統查證。
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

from .bundle import Bundle
from .net import ProviderError
from .overview import MINUS, PLUS
from .report_image import FontMissing, font_file, plain, wrap

S = 2                       # 以兩倍尺寸繪製再縮小，邊緣才會平滑
W, OUT_W, M = 1080, 1440, 24
NAVY, NAVY2, BLUE, PALE, LINE = "#0b2a5b", "#154a94", "#2a78d6", "#eaf3fd", "#bcd6f2"
INK, SUB, WHITE, RED, GREEN, ORANGE, GRID = "#14233d", "#5b6b82", "#ffffff", "#c9302c", "#0d8a4f", "#eb6834", "#dde6f0"
TINT_G, TINT_R, YELLOW = "#f0faf4", "#fdf2f1", "#ffe066"
BOLD = (("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 3), ("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc", 3),
        ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 3))


@dataclass
class Period:
    """一期財報；沒有的數字是 None。"""
    label: str
    revenue: float | None
    net_income: float | None
    eps: float | None
    gross: float | None
    op: float | None
    net: float | None


@dataclass
class Outlook:
    """使用者自己輸入的公司展望。"""
    rows: list[tuple[str, str]]
    source: str

    @property
    def valid(self) -> bool:
        return bool(self.source.strip()) and any(a.strip() and b.strip() for a, b in self.rows)


@dataclass
class Card:
    code: str
    name: str
    tw: bool
    period_end: date
    now: Period
    prev: Period | None             # 去年同期（台股）或前一年度（美股）
    history: list[Period]
    valuation: list[tuple[str, str, str]]      # (名稱, 數值, 說明)
    pe_rank: float | None
    pluses: list[str]
    minuses: list[str]
    conclusion: str
    highlights: list[str]
    sources: str
    semiconductor: bool
    price_date: str = ""
    missing: list[str] = field(default_factory=list)

    @property
    def unit(self) -> str:
        return "億元" if self.tw else "億美元"

    @property
    def no_margin(self) -> bool:
        return self.now.gross is None and self.now.op is None and self.now.net is None

    @property
    def growth(self) -> float | None:
        a, b = self.now.revenue, self.prev.revenue if self.prev else None
        return (a / b - 1) * 100 if a is not None and b is not None and b > 0 else None


def _num(v) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v) else float(v)


def money(v: float | None, tw: bool) -> str:
    """億 → 好讀的寫法。"""
    if v is None:
        return "無法取得"
    cur = "NT$" if tw else "US$"
    sign = "-" if v < 0 else ""
    a = abs(v)
    if a >= 10000:
        return f"{sign}{cur}{a / 10000:,.3f} 兆"
    return f"{sign}{cur}{a:,.1f} 億"


def pct(v: float | None, signed: bool = False) -> str:
    return "無法取得" if v is None else f"{v:+.1f}%" if signed else f"{v:.1f}%"


GENERIC_RISK = ("過去的成長不代表未來會延續", "景氣循環、匯率與地緣政治可能影響獲利", "股價可能早已反映好消息")


def _pick(b: Bundle, kind: str, n: int) -> list[str]:
    order = ["財報與評價", "技術面", "法人與持股", "大盤環境"]
    by = {f.name: f.of(kind) for f in b.overview.facets}
    out = [s.text.split("（")[0] if name == "財報與評價" and "年同期" not in s.text else s.text for name in order for s in by.get(name, [])]
    return out[:n]


def build(b: Bundle) -> Card:
    if b.fund is None:
        raise ProviderError("財報圖卡", b.errors.get("fund", "沒有財報資料"))
    q, tw = b.fund.tables["quarters"], b.instrument.market == "TW"
    c_rev = "營收（億元）" if tw else "營收（億美元）"
    c_ni, c_eps = ("稅後純益（億元）", "EPS（元）") if tw else ("稅後純益（億美元）", "EPS（USD）")
    q = q[q[c_rev].notna()]
    if q.empty:
        raise ProviderError("財報圖卡", "沒有營收資料")

    def period(i) -> Period:
        d, r = q.index[i], q.iloc[i]
        lab = f"{d.year} Q{(d.month - 1) // 3 + 1}" if tw else f"{d.year} 年度"
        return Period(lab, *(_num(r.get(c)) for c in (c_rev, c_ni, c_eps, "毛利率%", "營業利益率%", "淨利率%")))

    end = q.index[-1]
    want = 365
    prev_i = next((i for i in range(len(q) - 1) if abs((end - q.index[i]).days - want) <= 20), None)   # 一定要是同一季／前一年度
    now, f = period(-1), b.fund.facts
    val, rank = [], None
    pe, pb, yld = f.get("fund.val.pe"), f.get("fund.val.pb"), f.get("fund.val.yield")
    med = f.get("fund.peer.pe_med")
    if pe:
        val.append(("本益比", f"{pe.value:.1f} 倍", f"同業中位數 {med.value:.1f} 倍" if med else "以最近年度 EPS 計算" if not tw else ""))
    else:
        val.append(("本益比", "—", "獲利為負或資料不足"))
    if pb:
        val.append(("股價淨值比", f"{pb.value:.1f} 倍", ""))
    if yld:
        val.append(("殖利率", f"{yld.value:.2f}%", "以過去股利計算"))
    roe = f.get("fund.roe")
    if roe:
        val.append(("ROE", f"{roe.value:.1f}%", "近四季" if tw else "年度"))
    r = f.get("fund.val.pe_rank")
    rank = float(r.value) if r else None
    pluses, minuses = _pick(b, PLUS, 4), _pick(b, MINUS, 4)
    tone = {x.name: x.tone for x in b.overview.facets}
    first = {"偏正面": "財報訊號偏正面，但財報亮眼不代表股價必然上漲。", "要留意": "財報訊號有較多要留意的地方，但也可能已反映在股價。",
             }.get(tone.get("財報與評價", ""), "財報訊號好壞參半。")
    watch = [n for n in ("技術面", "法人與持股", "大盤環境") if tone.get(n) == "要留意"]
    text = first + (f"{'、'.join(watch)}目前要留意。" if watch else "") + \
        f"研究時應同時檢視股價估值、{'季度' if tw else '年度'}營收、毛利率與現金流；避免只憑單一期財報做決定，並理解集中持有單一股票的風險。"
    ind = " ".join(str(x.value) for x in (b.company.facts.facts.values() if b.company else []) if x.id == "co.industry").lower()
    missing = [n for n, v in (("稅後純益", now.net_income), ("EPS", now.eps), ("毛利率", now.gross)) if v is None]
    if now.gross is None and now.op is None:
        text = text.replace("毛利率與現金流", "每股盈餘與資產品質")
    return Card(b.instrument.code, b.instrument.company_name, tw, end, now, period(prev_i) if prev_i is not None else None,
                [period(i) for i in range(max(0, len(q) - 8), len(q))], val[:4], rank, pluses,
                minuses + [x for x in GENERIC_RISK if len(minuses) < 3][:max(0, 3 - len(minuses))], text,
                [x for x in ("財報亮眼不代表股價必然上漲", "股價估值", "毛利率與現金流", "每股盈餘與資產品質") if x in text],
                "FinMind（整理自公開資訊觀測站）、證交所／櫃買中心" if tw else "SEC EDGAR 10-K 年報、Yahoo Finance（股價）",
                "半導體" in ind or "semiconductor" in ind, pe.as_of if pe else "", missing)


# ---- 繪圖工具（座標用 1080 寬的設計尺寸，內部乘 S）---------------------------------
class Pen:
    def __init__(self, h: int):
        self.img = Image.new("RGB", (W * S, h * S), WHITE)
        self.d = ImageDraw.Draw(self.img)
        self.cache: dict = {}

    def font(self, size: float, bold: bool = False):
        key = (size, bold)
        if key not in self.cache:
            f = next(((p, i) for p, i in BOLD if Path(p).exists()), None) if bold else None
            f = f or font_file()
            if f is None:
                raise FontMissing("伺服器沒有中文字型")
            self.cache[key] = ImageFont.truetype(f[0], int(size * S), index=f[1])
        return self.cache[key]

    def width(self, s: str, size: float, bold: bool = False) -> float:
        return self.font(size, bold).getlength(s) / S

    def text(self, x, y, s, size, color=INK, bold=False, anchor="la", fit: float | None = None) -> float:
        """fit：超過這個寬度就縮小字級。回傳實際字級。"""
        while fit and size > 10 and self.width(s, size, bold) > fit:
            size -= 1
        fake = 1 if bold and not any(Path(p).exists() for p, _ in BOLD) and size >= 16 else 0     # 沒有粗體字型時描邊加粗
        self.d.text((x * S, y * S), s, font=self.font(size, bold), fill=color, anchor=anchor, stroke_width=fake, stroke_fill=color)
        return size

    def box(self, x0, y0, x1, y1, r=0, fill=None, outline=None, w=1, corners=None):
        self.d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S), r * S, fill=fill, outline=outline, width=int(w * S), corners=corners)

    def line(self, pts, color, w=1.5):
        self.d.line([(x * S, y * S) for x, y in pts], fill=color, width=max(1, int(w * S)), joint="curve")

    def poly(self, pts, color):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=color)

    def dot(self, x, y, r, color):
        self.d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=color)

    def gradient(self, x0, y0, x1, y1, c0, c1, r=0, corners=(True,) * 4):
        w, h = int((x1 - x0) * S), int((y1 - y0) * S)
        a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (c0, c1))
        strip = Image.new("RGB", (w, 1))
        strip.putdata([tuple(int(a[k] + (b[k] - a[k]) * i / max(1, w - 1)) for k in range(3)) for i in range(w)])
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), r * S, fill=255, corners=corners)
        self.img.paste(strip.resize((w, h)), (int(x0 * S), int(y0 * S)), mask)

    def panel(self, x0, y0, x1, y1, title, icon):
        self.box(x0, y0, x1, y1, 14, WHITE, LINE, 1.5)
        self.gradient(x0, y0, x1, y0 + 52, NAVY, NAVY2, 14, (True, True, False, False))
        icon(self, x0 + 34, y0 + 26)
        self.text(x0 + 62, y0 + 26, title, 24, WHITE, True, "lm", fit=x1 - x0 - 80)


def _i_bars(p, x, y, c=WHITE):
    for k, h in enumerate((8, 14, 20)):
        p.box(x - 14 + k * 10, y + 11 - h, x - 7 + k * 10, y + 11, 1, c)


def _i_pie(p, x, y, c=WHITE):
    p.d.pieslice(((x - 13) * S, (y - 13) * S, (x + 13) * S, (y + 13) * S), 0, 270, fill=c)
    p.d.pieslice(((x - 10) * S, (y - 16) * S, (x + 16) * S, (y + 10) * S), 270, 360, fill=c)


def _i_line(p, x, y, c=WHITE):
    p.line([(x - 14, y + 8), (x - 4, y - 2), (x + 3, y + 4), (x + 14, y - 10)], c, 3)
    p.poly([(x + 14, y - 12), (x + 5, y - 10), (x + 13, y - 2)], c)


def _i_lens(p, x, y, c=WHITE):
    p.d.ellipse(((x - 13) * S, (y - 13) * S, (x + 7) * S, (y + 7) * S), outline=c, width=3 * S)
    p.line([(x + 5, y + 5), (x + 14, y + 14)], c, 4)


def _i_coin(p, x, y, c=WHITE):
    for k in range(3):
        p.d.ellipse(((x - 14) * S, (y + 4 - k * 8) * S, (x + 14) * S, (y + 14 - k * 8) * S), fill=c, outline=PALE, width=S)


def _wafer(p: Pen, cx, cy, r):
    """半導體公司：晶圓示意圖。"""
    size = int(r * 2 * S)
    im = Image.new("RGB", (size, size), NAVY)
    d = ImageDraw.Draw(im)
    step = max(6, size // 22)
    for gx in range(0, size, step):
        for gy in range(0, size, step):
            t = (gx + gy * 0.7) / (size * 1.7)
            col = tuple(int(150 + 70 * math.sin(6.283 * (t * 1.1 + 0.55 + k / 4))) for k in range(3))
            d.rectangle((gx + 1, gy + 1, gx + step - 2, gy + step - 2), fill=col)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    p.img.paste(im, (int((cx - r) * S), int((cy - r) * S)), mask)
    p.d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), outline="#dfe9f7", width=3 * S)


def _skyline(p: Pen, x0, y1):
    """其他公司：上升長條與折線的抽象圖。"""
    for k, h in enumerate((40, 70, 58, 96, 120, 150)):
        p.box(x0 + k * 48, y1 - h, x0 + 34 + k * 48, y1, 4, ("#2f66b5", "#3d7fd4")[k % 2])
    p.line([(x0 + 17 + k * 48, y1 - h - 22) for k, h in enumerate((40, 70, 58, 96, 120, 150))], "#ffd166", 4)


# ---- 各區塊 ---------------------------------------------------------------------
def _header(p: Pen, c: Card) -> int:
    p.gradient(0, 0, W, 210, "#06204a", NAVY2)
    _wafer(p, 900, 128, 118) if c.semiconductor else _skyline(p, 745, 196)
    p.box(0, 210, W, 260, 0, WHITE)       # 晶圓超出標題列的部分蓋掉
    p.box(0, 208, W, 214, 0, BLUE)
    name = c.name if c.tw else f"{c.code} {c.name}"
    p.text(40, 26, f"{name}｜{c.now.label}", 54, WHITE, True, fit=690 if c.semiconductor else 680)
    p.text(40, 98, "財報與投資觀察", 50, WHITE, True)
    p.text(42, 168, f"財報期間至 {c.period_end:%Y/%m/%d}｜製作 {date.today():%Y/%m/%d}", 20, "#d5e4f8")
    return 232


def _kpis(p: Pen, c: Card, y: int) -> int:
    p.box(M, y, W - M, y + 112, 14, PALE, LINE, 1.5)
    n, cw = c.now, (W - 2 * M) / 4
    items = [("營收", money(n.revenue, c.tw), _i_coin), ("稅後純益", money(n.net_income, c.tw), _i_bars),
             ("每股盈餘 EPS", "無法取得" if n.eps is None else f"{'-' if n.eps < 0 else ''}{'NT$' if c.tw else 'US$'}{abs(n.eps):,.2f}", _i_line), ("毛利率", pct(n.gross), _i_pie)]
    if c.no_margin:        # 金融業沒有毛利率，改放 ROE
        roe = next((v for lab, v, _ in c.valuation if lab == "ROE"), "無法取得")
        items[3] = ("ROE" + ("（近四季）" if c.tw else "（年度）"), roe, _i_pie)
    for k, (lab, v, icon) in enumerate(items):
        x = M + k * cw
        if k:
            p.line([(x, y + 16), (x, y + 96)], LINE, 1.5)
        icon(p, x + 42, y + 32, BLUE)
        p.text(x + 70, y + 32, lab, 21, INK, True, "lm")
        p.text(x + cw / 2, y + 78, v, 33, NAVY if v != "無法取得" else SUB, True, "mm", fit=cw - 24)
    return y + 132


def nice_max(v: float) -> float:
    """座標上限：取稍大於最大值、可以等分四格的整齊數字。"""
    if v <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(v))
    return next(k * e for k in (1, 1.2, 1.6, 2, 2.4, 3.2, 4, 6, 8, 10, 12) if k * e >= v * 1.02)


def _growth(p: Pen, c: Card, x0, y0, x1, y1) -> None:
    p.panel(x0, y0, x1, y1, "營收年增" if c.tw else "營收年成長", _i_bars)
    ps = [x for x in (c.prev, c.now) if x is not None and x.revenue is not None]
    g = c.growth
    if g is not None:
        col = RED if (g >= 0) == c.tw else GREEN          # 台股紅＝增加，美股綠＝增加
        p.box(x0 + 150, y0 + 66, x1 - 110, y0 + 106, 10, col)
        p.text((x0 + 150 + x1 - 110) / 2, y0 + 86, f"年{'增 +' if g >= 0 else '減 '}{abs(g):.1f}%", 25, WHITE, True, "mm")
    else:
        p.text((x0 + x1) / 2, y0 + 86, "沒有可比較的去年同期資料", 18, SUB, anchor="mm")
    p.text(x0 + 16, y0 + 74, f"單位：{c.unit}", 16, SUB)
    top, base, left = y0 + 150, y1 - 46, x0 + 92
    hi = nice_max(max((x.revenue for x in ps), default=1))
    for k in range(5):
        v, yy = hi * k / 4, base - (base - top) * k / 4
        p.line([(left, yy), (x1 - 20, yy)], GRID if k else SUB, 1)
        p.text(left - 8, yy, f"{v:,.0f}" if hi >= 8 else f"{v:,.1f}", 16, SUB, anchor="rm")
    slot = (x1 - 20 - left) / 2
    for k, x in enumerate(ps):
        cx = left + slot * (k + 0.5)
        h = max(0, x.revenue) / hi * (base - top)
        p.box(cx - 50, base - h, cx + 50, base, 4, NAVY if x is c.now else BLUE, corners=(True, True, False, False))
        p.text(cx, base - h - 8, f"{x.revenue:,.1f}", 21, INK, True, "mb")
        p.text(cx, base + 24, x.label, 19, INK, True, "mm")


def _margins(p: Pen, c: Card, x0, y0, x1, y1) -> None:
    p.panel(x0, y0, x1, y1, "獲利能力", _i_bars)
    rows = [("毛利率", c.now.gross, c.prev.gross if c.prev else None), ("營業利益率", c.now.op, c.prev.op if c.prev else None),
            ("稅後純益率", c.now.net, c.prev.net if c.prev else None)]
    vals = [v for _, a, b in rows for v in (a, b) if v is not None]
    left, right, top, base = x0 + 132, x1 - 96, y0 + 72, y1 - 70
    lo, hi = min(0, math.floor(min(vals, default=0) / 20) * 20), max(20, math.ceil(max(vals, default=20) / 20) * 20)
    lo = max(lo, -200)
    X = lambda v: left + (min(max(v, lo), hi) - lo) / (hi - lo) * (right - left)   # noqa: E731
    step = 20 if hi - lo <= 120 else 50 if hi - lo <= 300 else 100
    for v in range(int(math.ceil(lo / step)) * step, int(hi) + 1, step):
        p.line([(X(v), top), (X(v), base)], SUB if v == 0 else GRID, 1)
        p.text(X(v), base + 16, f"{v}%", 16, SUB, anchor="mm")
    rh = (base - top) / 3
    for k, (lab, v, old) in enumerate(rows):
        cy = top + rh * (k + 0.5)
        p.text(left - 12, cy, lab, 19, INK, True, "rm")
        if v is None:
            p.text(X(0) + 8, cy, "無法取得", 19, SUB, anchor="lm")
            continue
        a, b_ = sorted((X(0), X(v)))
        p.box(a, cy - 19, max(b_, a + 1), cy + 19, 4, BLUE, corners=(v < 0, v >= 0, v >= 0, v < 0))
        if old is not None:
            p.line([(X(old), cy - 26), (X(old), cy + 26)], ORANGE, 4)
        p.text(max(b_, X(old) if old is not None else b_) + 12, cy, f"{v:.1f}%", 24, NAVY, True, "lm")
    if any(o is not None for _, _, o in rows):
        p.line([(x0 + 30, y1 - 28), (x0 + 30, y1 - 12)], ORANGE, 4)
        p.text(x0 + 42, y1 - 20, f"橘線＝{c.prev.label}", 16, SUB, anchor="lm")


def _eps(p: Pen, c: Card, x0, y0, x1, y1) -> None:
    """金融業等沒有毛利率的公司，用每股盈餘走勢代替獲利能力。"""
    p.panel(x0, y0, x1, y1, "每股盈餘 EPS 走勢", _i_bars)
    h = [x for x in c.history if x.eps is not None]
    if not h:
        p.text((x0 + x1) / 2, (y0 + y1) / 2, "EPS 資料目前無法取得", 19, SUB, anchor="mm")
        return
    p.text(x0 + 18, y0 + 66, f"單位：{'元' if c.tw else '美元'}　（這類公司沒有毛利率）", 16, SUB)
    left, right, top, bottom = x0 + 18, x1 - 18, y0 + 122, y1 - 52
    hi, lo = max(0, max(x.eps for x in h)), min(0, min(x.eps for x in h))
    rng = (hi - lo) or 1
    Y = lambda v: bottom - (v - lo) / rng * (bottom - top)   # noqa: E731
    slot = (right - left) / len(h)
    for k, x in enumerate(h):
        cx = left + slot * (k + 0.5)
        a, b = sorted((Y(0), Y(x.eps)))
        p.box(cx - min(24, slot * .34), a, cx + min(24, slot * .34), max(b, a + 1), 3, NAVY if x is c.history[-1] else BLUE)
        p.text(cx, a - 4, f"{x.eps:,.2f}", 15, INK, anchor="mb", fit=slot - 2)
        p.text(cx, y1 - 26, x.label.replace(" 年度", "").replace("20", "", 1) if c.tw else x.label.replace(" 年度", ""), 14, SUB, anchor="mm", fit=slot - 2)
    p.line([(left, Y(0)), (right, Y(0))], SUB, 1)


def _trend(p: Pen, c: Card, x0, y0, x1, y1) -> None:
    h = c.history
    p.panel(x0, y0, x1, y1, f"近 {len(h)} {'季' if c.tw else '年'}走勢", _i_line)
    left, right = x0 + 24, x1 - 24
    slot = (right - left) / max(1, len(h))
    p.text(left, y0 + 64, f"營收（{c.unit}）", 17, INK, True)
    top, base = y0 + 108, y0 + 196
    hi = max((x.revenue for x in h if x.revenue is not None), default=1) or 1
    for k, x in enumerate(h):
        cx = left + slot * (k + 0.5)
        if x.revenue is not None:
            bh = max(0, x.revenue) / hi * (base - top)
            p.box(cx - min(24, slot * .34), base - bh, cx + min(24, slot * .34), base, 4, NAVY if x is h[-1] else BLUE, corners=(True, True, False, False))
            p.text(cx, base - bh - 4, f"{x.revenue:,.0f}" if hi >= 100 else f"{x.revenue:,.1f}", 14, INK, anchor="mb", fit=slot - 2)
        p.text(cx, base + 14, x.label.replace(" 年度", "").replace("20", "", 1) if c.tw else x.label.replace(" 年度", ""), 14, SUB, anchor="mm", fit=slot - 2)
    p.line([(left, base), (right, base)], SUB, 1)
    p.text(left, y0 + 222, "毛利率（%）", 17, INK, True)
    pts = [(left + slot * (k + 0.5), x.gross) for k, x in enumerate(h) if x.gross is not None]
    if len(pts) < 2:
        p.text((left + right) / 2, y0 + 270, "這類公司沒有毛利率，或資料無法取得", 17, SUB, anchor="mm")
        return
    vs = [v for _, v in pts]
    lo, rng = min(vs), max(max(vs) - min(vs), 1)
    Y = lambda v: y1 - 24 - (v - lo) / rng * 34   # noqa: E731
    p.line([(x, Y(v)) for x, v in pts], BLUE, 3)
    for x, v in pts:
        p.dot(x, Y(v), 5, WHITE)
        p.dot(x, Y(v), 4, BLUE)
        p.text(x, Y(v) - 9, f"{v:.1f}", 14, INK, anchor="mb")


def _valuation(p: Pen, c: Card, x0, y0, x1, y1) -> None:
    p.panel(x0, y0, x1, y1, "評價與報酬率", _i_pie)
    y = y0 + 62
    if not c.valuation:
        p.text((x0 + x1) / 2, (y0 + y1) / 2, "評價資料目前無法取得", 19, SUB, anchor="mm")
    for k, (lab, v, note) in enumerate(c.valuation):
        if k % 2 == 0:
            p.box(x0 + 2, y, x1 - 2, y + 42, 0, "#f4f8fd")
        p.text(x0 + 18, y + 21, lab, 18, INK, True, "lm")
        p.text(x0 + 130, y + 21, v, 20, NAVY, True, "lm")
        p.text(x1 - 14, y + 21, note, 14, SUB, anchor="rm", fit=x1 - x0 - 260)
        y += 42
    if c.pe_rank is not None:
        p.text(x0 + 18, y1 - 60, f"本益比在近 5 年的位置：{c.pe_rank:.0f}%", 16, INK)
        a, b = x0 + 18, x1 - 18
        p.box(a, y1 - 34, b, y1 - 24, 5, GRID)
        p.dot(a + (b - a) * c.pe_rank / 100, y1 - 29, 9, NAVY)
        p.text(a, y1 - 12, "低", 13, SUB, anchor="lm")
        p.text(b, y1 - 12, "高", 13, SUB, anchor="rm")


def _outlook(p: Pen, o: Outlook, y: int) -> int:
    rows = [(a.strip(), b.strip()) for a, b in o.rows if a.strip() and b.strip()][:4]
    h = 62 + len(rows) * 40 + 34
    p.panel(M, y, W - M, y + h, "公司展望（使用者輸入，系統未查證）", _i_lens)
    yy = y + 58
    for k, (a, b) in enumerate(rows):
        if k % 2 == 0:
            p.box(M + 2, yy, W - M - 2, yy + 40, 0, "#f4f8fd")
        p.text(M + 20, yy + 20, a[:20], 19, INK, True, "lm")
        p.text(M + 240, yy + 20, b[:60], 19, NAVY, anchor="lm", fit=W - 2 * M - 270)
        yy += 40
    p.text(M + 20, yy + 18, f"出處：{o.source.strip()[:70]}", 15, SUB, anchor="lm", fit=W - 2 * M - 40)
    return y + h + 18


def _observe(p: Pen, c: Card, y: int) -> int:
    half = (W - 2 * M - 48) / 2
    cols = [("支持的訊號", c.pluses or ["目前沒有觸發支持的訊號"], GREEN, TINT_G), ("要留意的訊號", c.minuses, RED, TINT_R)]
    wrapped = [[wrap(plain(t), p.font(18), int((half - 60) * S)) for t in col[1]] for col in cols]
    need = max(sum(len(ls) * 27 + 8 for ls in w) for w in wrapped)
    h = 52 + 16 + 46 + need + 30
    p.panel(M, y, W - M, y + h, "訊號整理（依固定規則）", _i_lens)
    for k, (title, _, col, tint) in enumerate(cols):
        x = M + 16 + k * (half + 16)
        p.box(x, y + 66, x + half, y + h - 14, 12, tint)
        p.box(x + 10, y + 76, x + half - 10, y + 112, 8, col)
        cx, cy = x + 34, y + 94
        if k == 0:
            p.line([(cx - 9, cy), (cx - 2, cy + 7), (cx + 11, cy - 8)], WHITE, 4)
        else:
            p.poly([(cx, cy - 12), (cx + 13, cy + 11), (cx - 13, cy + 11)], WHITE)
            p.line([(cx, cy - 4), (cx, cy + 4)], col, 3)
            p.dot(cx, cy + 8, 1.6, col)
        p.text(x + 58, cy, title, 21, WHITE, True, "lm")
        yy = y + 126
        for ls in wrapped[k]:
            p.dot(x + 24, yy + 12, 5, col)
            for ln in ls:
                p.text(x + 40, yy, ln, 18, INK)
                yy += 27
            yy += 8
    return y + h + 18


def _conclusion(p: Pen, c: Card, y: int) -> int:
    lines = wrap(c.conclusion, p.font(20), int((W - 2 * M - 270) * S))
    h = max(96, len(lines) * 33 + 34)
    p.gradient(M, y, W - M, y + h, "#06204a", NAVY, 14)
    _i_line(p, M + 40, y + h / 2)
    p.text(M + 72, y + h / 2, "研究重點", 26, WHITE, True, "lm")
    p.line([(M + 206, y + 18), (M + 206, y + h - 18)], "#6f8fbf", 1.5)
    # 逐字找出要強調的範圍
    marks = [False] * len(c.conclusion)
    for w in c.highlights:
        i = c.conclusion.find(w)
        if i >= 0:
            marks[i:i + len(w)] = [True] * len(w)
    pos, yy = 0, y + (h - len(lines) * 33) / 2 + 3
    for ln in lines:
        x, start = M + 226, c.conclusion.find(ln, pos)
        for k, ch in enumerate(ln):
            p.text(x, yy, ch, 20, YELLOW if start >= 0 and marks[start + k] else WHITE)
            x += p.width(ch, 20)
        pos = start + len(ln) if start >= 0 else pos
        yy += 33
    return y + h + 14


def render(c: Card, outlook: Outlook | None = None) -> bytes:
    p = Pen(2400)
    y = _header(p, c)
    y = _kpis(p, c, y)
    mid = 552
    _growth(p, c, M, y, mid - 8, y + 370)
    (_eps if c.no_margin else _margins)(p, c, mid + 8, y, W - M, y + 370)
    y += 388
    _trend(p, c, M, y, 640, y + 322)
    _valuation(p, c, 656, y, W - M, y + 322)
    y += 340
    if outlook is not None and outlook.valid:
        y = _outlook(p, outlook, y)
    y = _observe(p, c, y)
    y = _conclusion(p, c, y)
    foot = (f"資料來源：{c.sources}。" + (f"評價依 {c.price_date} 股價。" if c.price_date else "")
            + ("營收與獲利為單季合併數字。" if c.tw else "營收與獲利為完整會計年度，不是單季。")
            + (f"無法取得：{'、'.join(c.missing)}。" if c.missing else "") + "圖為示意，僅供教育與研究，不構成投資建議。")
    for ln in wrap(foot, p.font(15), int((W - 2 * M) * S)):
        p.text(M, y, ln, 15, SUB)
        y += 23
    out = p.img.crop((0, 0, W * S, int((y + 18) * S)))
    out = out.resize((OUT_W, int(out.height * OUT_W / out.width)), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
