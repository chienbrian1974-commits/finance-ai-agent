"""財報、籌碼模組共用：報告結構與小工具。"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from ..ai.facts import Fact, FactSheet
from ..instruments import Instrument
from .technical import Section


@dataclass
class SectionReport:
    instrument: Instrument
    as_of: date
    sections: list[Section]
    facts: FactSheet
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    unavailable: list[str] = field(default_factory=list)     # 拿不到的資料與原因
    notes: list[str] = field(default_factory=list)


class Book:
    """登錄事實的小工具：缺值自動列入「無法取得」，不會變成數字。"""

    def __init__(self, subject: str):
        self.all = FactSheet(subject)
        self.cur = FactSheet(subject)

    def new(self) -> FactSheet:
        self.cur = FactSheet(self.all.subject)
        return self.cur

    def put(self, fid: str, label: str, value, unit: str, as_of, source: str, decimals: int = 2) -> bool:
        v = value if isinstance(value, str) else (float("nan") if value is None else float(value))
        f = Fact(fid, label, v, unit, str(as_of or ""), source, "歷史", decimals)
        self.cur.add(f)
        self.all.add(f)
        return isinstance(v, str) or not math.isnan(v)


def good(*xs) -> bool:
    return all(x is not None and not (isinstance(x, float) and math.isnan(x)) for x in xs)


def ratio(a, b, pct: bool = True) -> float:
    """a / b；分母為 0、負數或缺值時回傳 NaN（負的分母會讓比率失去意義）。"""
    if not good(a, b) or b <= 0:
        return float("nan")
    return a / b * (100 if pct else 1)


def growth(new, old) -> float:
    """成長率；基期為 0 或負數時沒有意義，回傳 NaN。"""
    return (new / old - 1) * 100 if good(new, old) and old > 0 else float("nan")
