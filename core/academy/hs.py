"""頭肩頂與頭肩底的偵測與參考答案。規則見 docs/academy/04_型態教學規格.md 第 3、4 節。

頭肩頂：前置上漲 → 左肩 LS → 谷 N1 → 頭 HD → 谷 N2 → 右肩 RS → 收盤跌破頸線（N1–N2 連線，可以傾斜）。
頭肩底是鏡像。參考答案沿用 double.Reference 的欄位，頸線以「決定日的價位」表示，另附兩點座標。
"""
from __future__ import annotations

import pandas as pd

from .double import Reference
from .structure import BREAK_ATR, Pivot, evaluate, prior_trend, zigzag

NAMES = {"hs_top": "頭肩頂", "hs_bottom": "頭肩底"}
HEAD_ATR = 1.0            # 頭至少比兩肩高（低）1 ATR
SHOULDER_ATR = 1.5        # 兩肩相差不超過 1.5 ATR
STEEP_ATR = 2.0           # 兩個谷（峰）相差超過 2 ATR：頸線太陡，不當成標準頭肩
FLAT_ATR = 0.25           # 兩個谷相差 ≤ 0.25 ATR 視為水平頸線
MIN_SPAN, MAX_SPAN = 15, 160
MIN_LEG = 3               # 五個轉折之間每段至少 3 根（排除單日跳空造成的假轉折）
LOOK_SHOULDER_ATR = 3.0   # 候選（含外觀像但不成立）的兩肩差距上限


def _shape(p5: tuple[Pivot, ...], top: bool) -> bool:
    return "".join(p.kind for p in p5) == ("HLHLH" if top else "LHLHL")


def neck_at(p5: tuple[Pivot, ...], j: int) -> float:
    n1, n2 = p5[1], p5[3]
    return n1.price + (n2.price - n1.price) / (n2.i - n1.i) * (j - n1.i)


def reference(d: pd.DataFrame, p5: tuple[Pivot, ...], decision: int, top: bool) -> Reference:
    ls, n1, hd, n2, rs = p5
    at = float(d["ATR"].iloc[rs.i])
    sgn = 1 if top else -1                          # 頭肩頂：頭在上方
    head_gap = sgn * (hd.price - (max(ls.price, rs.price) if top else min(ls.price, rs.price)))
    sh_gap = abs(ls.price - rs.price)
    legs = [b.i - a.i for a, b in zip(p5, p5[1:])]
    checks = {"prior": prior_trend(d, ls.i, sgn, ls.price), "head": head_gap >= HEAD_ATR * at, "shoulders": sh_gap <= SHOULDER_ATR * at,
              "legs": min(legs) >= MIN_LEG, "neck": abs(n2.price - n1.price) <= STEEP_ATR * at}
    w, a = ("高", "上漲") if top else ("低", "下跌")
    reasons = []
    if not checks["prior"]:
        reasons.append(f"之前沒有明顯的{a}")
    if not checks["head"]:
        reasons.append(f"頭只比肩{w} {head_gap / at:.1f} ATR，不到 {HEAD_ATR:g} ATR")
    if not checks["shoulders"]:
        reasons.append(f"兩肩相差 {sh_gap / at:.1f} ATR，超過 {SHOULDER_ATR:g} ATR")
    if not checks["legs"]:
        reasons.append(f"有一段只有 {min(legs)} 根，太短（各段至少 {MIN_LEG} 根）")
    if not checks["neck"]:
        reasons.append(f"兩個{'谷' if top else '峰'}相差 {abs(n2.price - n1.price) / at:.1f} ATR，頸線太陡")
    if not MIN_SPAN <= rs.i - ls.i <= MAX_SPAN:
        reasons.append(f"左肩到右肩 {rs.i - ls.i} 根，不在 {MIN_SPAN}～{MAX_SPAN} 根之間")
    slope = (n2.price - n1.price) / (n2.i - n1.i)
    neck = neck_at(p5, decision)
    confirm = neck - BREAK_ATR * at if top else neck + BREAK_ATR * at
    invalid = hd.price
    valid = not reasons
    if valid:
        br = evaluate(d, rs.i + 1, decision, n1.price, invalid, not top, slope=slope, origin=n1.i)
        status, status_at, vol = br.status, br.at, br.volume_ok
    else:
        status, status_at, vol = "不成立", None, None
    word = "水平" if abs(n2.price - n1.price) <= FLAT_ATR * at else ("向上" if n2.price > n1.price else "向下")
    return Reference("hs_top" if top else "hs_bottom", valid, [p.i for p in p5], [p.price for p in p5], neck, confirm, invalid,
                     status, status_at, vol, at, decision, reasons, checks, ((n1.i, n1.price), (n2.i, n2.price)), word)


def candidates(d: pd.DataFrame) -> list[tuple[str, tuple[Pivot, ...]]]:
    """外觀接近頭肩的五點組合（頭是五點中最極端的那個；兩肩差距 ≤ 3 ATR）。"""
    piv = zigzag(d)
    out = []
    for i in range(len(piv) - 4):
        p5 = tuple(piv[i:i + 5])
        for top in (True, False):
            if not _shape(p5, top):
                continue
            ls, _, hd, _, rs = p5
            at = d["ATR"].iloc[rs.i]
            extreme = hd.price > max(ls.price, rs.price) if top else hd.price < min(ls.price, rs.price)
            if pd.notna(at) and extreme and abs(ls.price - rs.price) <= LOOK_SHOULDER_ATR * at and rs.i - ls.i <= MAX_SPAN + 40:
                out.append(("hs_top" if top else "hs_bottom", p5))
    return out
