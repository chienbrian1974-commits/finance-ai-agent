"""矩形（含突破與假突破）。規則見 docs/academy/04_型態教學規格.md 第 12～14 節。

兩個高點相差 ≤ 0.75 ATR、兩個低點相差 ≤ 0.75 ATR：上下兩條水平線（各取兩點平均）。
任一邊收盤越過 0.3 ATR 就以那個方向確認；3 根內收回區間＝假突破（已失效）。
最後一個轉折後 30 根內都沒有突破，也算失效（和其他型態相同的時間限制）。
"""
from __future__ import annotations

import pandas as pd

from .double import Reference
from .structure import BREAK_ATR, Pivot, zigzag
from .tri import BALANCE, FLAT_ATR, LOOK_FLAT_ATR, MAX_SPAN, MIN_HEIGHT_ATR, MIN_LEG, MIN_SPAN, evaluate

NAMES = {"rect": "矩形"}
LOOK_HEIGHT_ATR = 1.0     # 1～2 ATR 寬的區間：外觀像，但太窄（只是雜訊）


def _sides(p4: tuple[Pivot, ...]):
    return [p for p in p4 if p.kind == "H"], [p for p in p4 if p.kind == "L"]


def reference(d: pd.DataFrame, p4: tuple[Pivot, ...], decision: int, pattern: str = "rect") -> Reference:
    first, last = p4[0], p4[-1]
    at = float(d["ATR"].iloc[last.i])
    hs_, ls_ = _sides(p4)
    top, bot = (hs_[0].price + hs_[1].price) / 2, (ls_[0].price + ls_[1].price) / 2
    dh, dl = abs(hs_[1].price - hs_[0].price) / at, abs(ls_[1].price - ls_[0].price) / at
    legs = [b.i - a.i for a, b in zip(p4, p4[1:])]
    height = top - bot
    checks = {"highs": dh <= FLAT_ATR, "lows": dl <= FLAT_ATR, "span": MIN_SPAN <= last.i - first.i <= MAX_SPAN,
              "legs": min(legs) >= MIN_LEG and max(legs) <= BALANCE * min(legs), "wide": height >= MIN_HEIGHT_ATR * at}
    reasons = []
    if not checks["highs"]:
        reasons.append(f"兩個高點相差 {dh:.1f} ATR，上邊界不夠平（≤ {FLAT_ATR:g}）")
    if not checks["lows"]:
        reasons.append(f"兩個低點相差 {dl:.1f} ATR，下邊界不夠平（≤ {FLAT_ATR:g}）")
    if not checks["span"]:
        reasons.append(f"第一個到最後一個轉折 {last.i - first.i} 根，不在 {MIN_SPAN}～{MAX_SPAN} 根之間")
    if min(legs) < MIN_LEG:
        reasons.append(f"有一段只有 {min(legs)} 根，太短（各段至少 {MIN_LEG} 根）")
    elif max(legs) > BALANCE * min(legs):
        reasons.append(f"各段長短差太多（{'、'.join(map(str, legs))} 根）")
    if not checks["wide"]:
        reasons.append(f"區間只有 {height / at:.1f} ATR 寬，太窄（至少 {MIN_HEIGHT_ATR:g}），只是雜訊")
    upper, lower = (lambda j: top), (lambda j: bot)
    valid = not reasons
    status, status_at, vol, direction = "不成立", None, None, None
    if valid:
        status, status_at, vol, direction = evaluate(d, last.i + 1, decision, upper, lower, "both", None)
    confirm, invalid = top + BREAK_ATR * at, bot - BREAK_ATR * at      # 上方確認價、下方確認價
    hpts = ((hs_[0].i, top), (hs_[1].i, top))
    lpts = ((ls_[0].i, bot), (ls_[1].i, bot))
    return Reference("rect", valid, [p.i for p in p4], [p.price for p in p4], top, confirm, invalid, status, status_at, vol, at, decision,
                     reasons, checks, None, "水平", hpts, lpts, top, bot, "水平", "水平", direction)


def candidates(d: pd.DataFrame) -> list[tuple[str, tuple[Pivot, ...]]]:
    """四個交替轉折、兩邊都接近水平（≤ 1.5 ATR，含外觀像），區間至少 1 ATR 寬。"""
    piv = zigzag(d)
    out = []
    for i in range(len(piv) - 3):
        p4 = tuple(piv[i:i + 4])
        at = d["ATR"].iloc[p4[-1].i]
        if pd.isna(at) or p4[-1].i - p4[0].i > MAX_SPAN + 40:
            continue
        hs_, ls_ = _sides(p4)
        if len(hs_) != 2 or len(ls_) != 2:
            continue
        dh, dl = abs(hs_[1].price - hs_[0].price) / at, abs(ls_[1].price - ls_[0].price) / at
        height = (hs_[0].price + hs_[1].price - ls_[0].price - ls_[1].price) / 2 / at
        if dh <= LOOK_FLAT_ATR and dl <= LOOK_FLAT_ATR and height >= LOOK_HEIGHT_ATR:
            out.append(("rect", p4))
    return out
