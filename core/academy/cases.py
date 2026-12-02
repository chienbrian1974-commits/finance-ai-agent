"""題庫：只存股票代號、日期與分類，價格在使用時才抓（沿用既有的快取），參考答案用同一套規則重新計算。"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from . import double
from .structure import RULE_VERSION, Pivot, prepare

FILE = Path(__file__).resolve().parents[2] / "data" / "academy" / "cases.json"
KINDS = {"confirmed": "已確認", "failed": "已失效", "lookalike": "外觀像但不成立", "forming": "形成中", "none": "沒有型態"}
BEFORE, MAX_BARS = 60, 200


@dataclass(frozen=True)
class Case:
    id: str
    symbol: str              # 例如 TW:2330
    pattern: str             # double_bottom / double_top / none
    kind: str                # confirmed / failed / lookalike / forming / none
    start: str               # 圖的第一天
    decision: str            # 題目停在哪一天
    pivots: tuple[str, ...]  # 三個關鍵轉折的日期（沒有型態時為空）
    status: str              # 產生時算出的狀態；使用時重算，不一致就不出這題
    rule_version: str = RULE_VERSION
    reviewed: bool = False   # 人工檢查過才可以當考題
    note: str = ""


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
    if case.pattern != "none":
        ids = [_idx(d, x) for x in case.pivots]
        if None in ids:
            return None
        bottom = case.pattern == "double_bottom"
        kinds = "LHL" if bottom else "HLH"
        p3 = tuple(Pivot(i, float(d["Low" if k == "L" else "High"].iloc[i]), k, i) for i, k in zip(ids, kinds))
        ref = double.reference(d, p3, t, bottom)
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
    return None if b.ref is None else ref_dict(b.ref, b.offset, b.scale)


def ref_dict(r: double.Reference, offset: int = 0, k: float = 1.0) -> dict:
    return {"pattern": r.pattern, "valid": r.valid, "pivots": [i - offset for i in r.pivots], "pivot_prices": [p * k for p in r.pivot_prices],
            "neck": r.neck * k, "confirm": r.confirm * k, "invalid": r.invalid * k, "status": r.status,
            "status_at": None if r.status_at is None else r.status_at - offset, "volume_ok": r.volume_ok, "atr": r.atr * k,
            "reasons": list(r.reasons)}
