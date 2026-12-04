"""題庫：只存股票代號、日期與分類，價格在使用時才抓（沿用既有的快取），參考答案用同一套規則重新計算。"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from . import double, flag, hs, mtf, rect, tline, trend, tri, vol, wedge, zone
from .structure import RULE_VERSION, Pivot, prepare

FILE = Path(__file__).resolve().parents[2] / "data" / "academy" / "cases.json"
KINDS = {"confirmed": "已確認", "failed": "已失效", "lookalike": "外觀像但不成立", "forming": "形成中", "none": "沒有型態"}
TREND_KINDS = {"up": "上升趨勢", "down": "下降趨勢", "range": "盤整", "up_broken": "上升趨勢被破壞", "down_broken": "下降趨勢被破壞"}
TLINE_KINDS = {"line_ok": "有效", "line_broken": "已被突破，需要重畫"}
KINDS.update(TREND_KINDS)
ZONE_KINDS = {"support": "支撐", "resistance": "壓力", "flip_support": "支撐（原本是壓力）", "flip_resistance": "壓力（原本是支撐）"}
KINDS.update(TLINE_KINDS)
VOL_KINDS = {"vol_healthy": "量價配合（健康）", "vol_weak": "量價背離（轉弱警訊）", "vol_unclear": "不明顯"}
KINDS.update(ZONE_KINDS)
MTF_KINDS = {"mtf_aligned": "一致", "mtf_conflict": "衝突", "mtf_mixed": "至少一方盤整"}
KINDS.update(VOL_KINDS)
KINDS.update(MTF_KINDS)
BEFORE, MAX_BARS = 60, 260


@dataclass(frozen=True)
class Case:
    id: str
    symbol: str              # 例如 TW:2330
    pattern: str             # double_bottom / double_top / hs_top / hs_bottom / none
    kind: str                # confirmed / failed / lookalike / forming / none
    start: str               # 圖的第一天
    decision: str            # 題目停在哪一天
    pivots: tuple[str, ...]  # 關鍵轉折的日期（雙底 3 個、頭肩 5 個；沒有型態時為空）
    status: str              # 產生時算出的狀態；使用時重算，不一致就不出這題
    rule_version: str = RULE_VERSION
    reviewed: bool = False   # 人工檢查過才可以當考題
    note: str = ""
    lesson: str = "double"   # 屬於哪一課（double／hs／tri／wedge／flag／rect）；沒有型態的題目也要知道是哪一課的
    kinds: str = ""          # 轉折的高低順序（三角形可以從高點或低點開始，例如 HLHL）；空白＝用型態的預設


# 每個型態：偵測模組、旗標（雙底 True／頭肩頂 True）、轉折種類順序
PATTERNS = {"double_bottom": (double, True, "LHL"), "double_top": (double, False, "HLH"),
            "hs_top": (hs, True, "HLHLH"), "hs_bottom": (hs, False, "LHLHL"),
            "tri_asc": (tri, "tri_asc", ""), "tri_desc": (tri, "tri_desc", ""), "tri_sym": (tri, "tri_sym", ""),
            "wedge_rise": (wedge, "wedge_rise", ""), "wedge_fall": (wedge, "wedge_fall", ""),
            "flag_bull": (flag, "flag_bull", "LHLHL"), "flag_bear": (flag, "flag_bear", "HLHLH"),
            "rect": (rect, "rect", "")}
LESSONS = {"double": ("double_bottom", "double_top"), "hs": ("hs_top", "hs_bottom"), "tri": ("tri_asc", "tri_desc", "tri_sym"),
           "wedge": ("wedge_rise", "wedge_fall"), "flag": ("flag_bull", "flag_bear"), "rect": ("rect",),
           "trend": ("trend",), "tline": ("tline",), "zone": ("zone",), "vol": ("vol",), "mtf": ("mtf",)}   # 階段 2：趨勢題（不是型態；參考答案由 trend.reference 計算）


def reference(d: pd.DataFrame, pattern: str, pivots: tuple, decision: int) -> double.Reference:
    mod, flag, _ = PATTERNS[pattern]
    return mod.reference(d, pivots, decision, flag)


def load(path: Path = FILE) -> list[Case]:
    if not path.exists():
        return []
    return [Case(**{**c, "pivots": tuple(c["pivots"])}) for c in json.loads(path.read_text(encoding="utf-8"))]


def save(cases: list[Case], path: Path = FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(c) for c in cases], ensure_ascii=False, indent=1), encoding="utf-8")


def _idx(d: pd.DataFrame, day: str) -> int | None:
    hit = [i for i, t in enumerate(d.index) if f"{t:%Y-%m-%d}" == day]
    return hit[0] if hit else None


@dataclass
class Built:
    """一題可以直接使用的題目：圖（以決定日收盤＝100 換算）、後續、參考答案（同樣換算）。"""
    case: Case
    bars: pd.DataFrame       # start～decision
    future: pd.DataFrame     # decision 後 30 根
    ref: double.Reference | None
    scale: float             # 原始價格 × scale ＝ 題目價格
    offset: int              # 第一根在完整資料中的位置


def build(case: Case, raw: pd.DataFrame) -> Built | None:
    """依規則重算；資料或規則變了導致結果不同時回傳 None（這題暫時不用）。"""
    d = prepare(raw)
    s, t = _idx(d, case.start), _idx(d, case.decision)
    if s is None or t is None or t - s > MAX_BARS:
        return None
    ref = None
    if case.pattern == "trend":
        ref = trend.reference(d, t)
        if ref is None or ref.state != case.status or [f"{d.index[i]:%Y-%m-%d}" for i in ref.pivots] != list(case.pivots):
            return None
    elif case.pattern == "mtf":
        ref = mtf.reference(d, t)
        if ref is None or f"週{ref.week}／日{ref.day}" != case.status or [f"{d.index[i]:%Y-%m-%d}" for i in ref.day_pivots] != list(case.pivots):
            return None
    elif case.pattern == "vol":
        ref = vol.reference(d, t)
        if ref is None or ref.state != case.status or [f"{d.index[i]:%Y-%m-%d}" for i in ref.pivots] != list(case.pivots):
            return None
    elif case.pattern == "zone":
        ref = zone.reference(d, t)
        if ref is None or [f"{d.index[i]:%Y-%m-%d}" for i, _, _ in ref.members] != list(case.pivots):
            return None
    elif case.pattern == "tline":
        ref = tline.reference(d, t)
        if ref is None or ref.status != case.status or [f"{d.index[i]:%Y-%m-%d}" for i in ref.pivots] != list(case.pivots):
            return None
    elif case.pattern != "none":
        ids = [_idx(d, x) for x in case.pivots]
        if None in ids:
            return None
        kinds = case.kinds or PATTERNS[case.pattern][2]
        pts = tuple(Pivot(i, float(d["Low" if k == "L" else "High"].iloc[i]), k, i) for i, k in zip(ids, kinds))
        ref = reference(d, case.pattern, pts, t)
        if ref.status != case.status:
            return None
    k = 100 / float(d["Close"].iloc[t])
    view = d.iloc[s:t + 1].copy()
    fut = d.iloc[t + 1:t + 31].copy()
    for f in (view, fut):
        f[["Open", "High", "Low", "Close", "ATR"]] *= k
    return Built(case, view, fut, ref, k, s)


def shift_ref(b: Built) -> dict | None:
    """參考答案換到題目座標：位置以圖的第一根為 0，價格以決定日收盤＝100。"""
    if b.ref is None:
        return None
    if isinstance(b.ref, (trend.TrendRef, tline.TlineRef, zone.ZoneRef, vol.VolRef, mtf.MtfRef)):
        return b.ref.shifted(b.offset, b.scale)
    return ref_dict(b.ref, b.offset, b.scale)


def ref_dict(r: double.Reference, offset: int = 0, k: float = 1.0) -> dict:
    return {"pattern": r.pattern, "valid": r.valid, "pivots": [i - offset for i in r.pivots], "pivot_prices": [p * k for p in r.pivot_prices],
            "neck": r.neck * k, "confirm": r.confirm * k, "invalid": r.invalid * k, "status": r.status,
            "status_at": None if r.status_at is None else r.status_at - offset, "volume_ok": r.volume_ok, "atr": r.atr * k,
            "reasons": list(r.reasons), "checks": {x: bool(v) for x, v in r.checks.items()}, "slope": r.slope,
            "neck_pts": None if r.neck_pts is None else [[i - offset, p * k] for i, p in r.neck_pts],
            "upper_pts": None if r.upper_pts is None else [[i - offset, p * k] for i, p in r.upper_pts],
            "lower_pts": None if r.lower_pts is None else [[i - offset, p * k] for i, p in r.lower_pts],
            "upper": None if r.upper is None else r.upper * k, "lower": None if r.lower is None else r.lower * k,
            "upper_slope": r.upper_slope, "lower_slope": r.lower_slope, "direction": r.direction}
