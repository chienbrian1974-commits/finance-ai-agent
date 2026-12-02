"""雙底與雙頂的偵測與參考答案。規則見 docs/academy/04_型態教學規格.md 第 1、2 節。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import pandas as pd

from .structure import BREAK_ATR, Pivot, evaluate, known, prior_trend, zigzag

NAMES = {"double_bottom": "雙底", "double_top": "雙頂"}
SAME_ATR, MIN_GAP, MAX_GAP = 1.0, 10, 120
MIN_LEG = 5               # 中間的反彈（回檔）兩邊各至少 5 根；更短通常是單一消息造成的跳空，不是型態
LOOKALIKE_ATR = 2.5       # 兩個底（頂）相差 1～2.5 ATR：外觀像但不成立


@dataclass
class Reference:
    """參考答案。位置用「第幾根」，價格用原始價格；換算成題目座標由呼叫端處理。"""
    pattern: str                     # double_bottom / double_top / none
    valid: bool                      # 結構是否成立（外觀像但不成立 → False）
    pivots: list[int]                # 關鍵轉折的位置（L1、H、L2 或 H1、L、H2）
    pivot_prices: list[float]
    neck: float
    confirm: float
    invalid: float
    status: str                      # 形成中／已確認／已確認但量未增／已失效／不成立
    status_at: int | None
    volume_ok: bool | None
    atr: float
    decision: int                    # 題目停在第幾根
    reasons: list[str] = field(default_factory=list)   # 不成立的原因
    checks: dict[str, bool] = field(default_factory=dict)   # 每項結構條件是否成立（證據清單的對錯）
    neck_pts: tuple | None = None    # 斜的頸線：((位置, 價格), (位置, 價格))；水平頸線為 None
    slope: str = "水平"               # 頸線方向：水平／向上／向下
    # 三角形等「兩條邊界」的型態：上下邊界的兩點座標、決定日的價位、方向；對稱三角形另記突破方向
    upper_pts: tuple | None = None
    lower_pts: tuple | None = None
    upper: float | None = None
    lower: float | None = None
    upper_slope: str | None = None
    lower_slope: str | None = None
    direction: str | None = None     # up／down（已突破的方向）

    def to_dict(self) -> dict:
        return asdict(self)


def _shape(p3: tuple[Pivot, Pivot, Pivot], bottom: bool) -> bool:
    kinds = "LHL" if bottom else "HLH"
    return "".join(p.kind for p in p3) == kinds


def reference(d: pd.DataFrame, p3: tuple[Pivot, Pivot, Pivot], decision: int, bottom: bool) -> Reference:
    """依規則計算一組三個轉折在 decision 這一根時的參考答案。"""
    a, b, c = p3
    at = float(d["ATR"].iloc[c.i])
    gap = abs(a.price - c.price)
    neck = b.price
    invalid = (min(a.price, c.price) - 0.5 * at) if bottom else (max(a.price, c.price) + 0.5 * at)
    confirm = neck + BREAK_ATR * at if bottom else neck - BREAK_ATR * at
    reasons = []
    if gap > SAME_ATR * at:
        reasons.append(f"兩個{'底' if bottom else '頂'}相差 {gap / at:.1f} ATR，超過 1 ATR")
    if not MIN_GAP <= c.i - a.i <= MAX_GAP:
        reasons.append(f"兩個{'底' if bottom else '頂'}相隔 {c.i - a.i} 根，不在 10～120 根之間")
    legs = (b.i - a.i, c.i - b.i)
    if min(legs) < MIN_LEG:
        reasons.append(f"中間{'反彈' if bottom else '回檔'}的兩段只有 {legs[0]} 根和 {legs[1]} 根，太短（各至少 {MIN_LEG} 根）")
    if not prior_trend(d, a.i, -1 if bottom else 1, a.price):
        reasons.append(f"之前沒有明顯的{'下跌' if bottom else '上漲'}")
    checks = {"prior": prior_trend(d, a.i, -1 if bottom else 1, a.price), "same": gap <= SAME_ATR * at,
              "gap": MIN_GAP <= c.i - a.i <= MAX_GAP, "legs": min(b.i - a.i, c.i - b.i) >= MIN_LEG}
    valid = not reasons
    if valid:
        br = evaluate(d, c.i + 1, decision, neck, invalid, bottom)
        status, status_at, vol = br.status, br.at, br.volume_ok
    else:
        status, status_at, vol = "不成立", None, None
    return Reference("double_bottom" if bottom else "double_top", valid, [a.i, b.i, c.i], [a.price, b.price, c.price],
                     neck, confirm, invalid, status, status_at, vol, at, decision, reasons, checks)


def candidates(d: pd.DataFrame) -> list[tuple[str, tuple[Pivot, Pivot, Pivot]]]:
    """所有「外觀接近」的三點組合（含外觀像但不成立的），交給出題流程挑選。"""
    piv = zigzag(d)
    out = []
    for i in range(len(piv) - 2):
        p3 = (piv[i], piv[i + 1], piv[i + 2])
        for bottom in (True, False):
            if _shape(p3, bottom):
                at = d["ATR"].iloc[p3[2].i]
                if pd.notna(at) and abs(p3[0].price - p3[2].price) <= LOOKALIKE_ATR * at and p3[2].i - p3[0].i <= MAX_GAP + 40:
                    out.append(("double_bottom" if bottom else "double_top", p3))
    return out


def visible_pivots(d: pd.DataFrame, decision: int) -> list[Pivot]:
    return known(zigzag(d.iloc[:decision + 1]), decision)
