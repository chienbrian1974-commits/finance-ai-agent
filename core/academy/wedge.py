"""上升楔形與下降楔形。規則見 docs/academy/04_型態教學規格.md 第 8、9 節。

上升楔形：高點、低點都上升，但下方線比上方線陡，兩線收斂；收盤跌破下方線 0.3 ATR 確認（偏向轉弱），
收盤突破上方線 0.3 ATR 並站穩 3 根為失效。下降楔形是鏡像。
和平行的上升（下降）通道最容易混淆：兩線沒有明顯收斂就不算楔形。
"""
from __future__ import annotations

import pandas as pd

from .double import Reference
from .structure import BREAK_ATR, FAIL_BARS, Pivot, zigzag
from .tri import BALANCE, FLAT_ATR, MAX_SPAN, MIN_HEIGHT_ATR, MIN_LEG, MIN_SPAN, _line, _word, evaluate

NAMES = {"wedge_rise": "上升楔形", "wedge_fall": "下降楔形"}
CONVERGE = 0.8            # 最後一個轉折時的寬度 ≤ 開始時的 80%：有收斂
PARALLEL = 1.25           # 0.8～1.25：兩線接近平行（通道），外觀像但不是楔形


def family(p4: tuple[Pivot, ...], atr: float) -> str | None:
    """高點、低點同方向移動（都超過 0.75 ATR）時，回傳像哪一種楔形。"""
    hs_ = [p for p in p4 if p.kind == "H"]
    ls_ = [p for p in p4 if p.kind == "L"]
    if len(hs_) != 2 or len(ls_) != 2:
        return None
    dh, dl = (hs_[1].price - hs_[0].price) / atr, (ls_[1].price - ls_[0].price) / atr
    if dh > FLAT_ATR and dl > FLAT_ATR:
        return "wedge_rise"
    if dh < -FLAT_ATR and dl < -FLAT_ATR:
        return "wedge_fall"
    return None


def reference(d: pd.DataFrame, p4: tuple[Pivot, ...], decision: int, pattern: str) -> Reference:
    first, last = p4[0], p4[-1]
    at = float(d["ATR"].iloc[last.i])
    hs_ = [p for p in p4 if p.kind == "H"]
    ls_ = [p for p in p4 if p.kind == "L"]
    hpts, lpts = [(p.i, p.price) for p in hs_], [(p.i, p.price) for p in ls_]
    upper, ku = _line(*hpts)
    lower, kl = _line(*lpts)
    rise = pattern == "wedge_rise"
    fam = family(p4, at)
    w0, w1 = upper(first.i) - lower(first.i), upper(last.i) - lower(last.i)
    ratio = w1 / w0 if w0 > 0 else 9.9
    legs = [b.i - a.i for a, b in zip(p4, p4[1:])]
    same = fam == pattern
    checks = {"highs": same, "lows": same, "converge": ratio <= CONVERGE,
              "span": MIN_SPAN <= last.i - first.i <= MAX_SPAN, "legs": min(legs) >= MIN_LEG and max(legs) <= BALANCE * min(legs),
              "wide": w0 >= MIN_HEIGHT_ATR * at}
    reasons = []
    if not same:
        reasons.append(f"高點和低點沒有一起{'上升' if rise else '下降'}")
    if not checks["converge"]:
        reasons.append(f"兩條線幾乎平行（寬度從 {w0 / at:.1f} 變成 {w1 / at:.1f} ATR），比較像{'上升' if rise else '下降'}通道，不是楔形")
    if not checks["span"]:
        reasons.append(f"第一個到最後一個轉折 {last.i - first.i} 根，不在 {MIN_SPAN}～{MAX_SPAN} 根之間")
    if min(legs) < MIN_LEG:
        reasons.append(f"有一段只有 {min(legs)} 根，太短（各段至少 {MIN_LEG} 根）")
    elif max(legs) > BALANCE * min(legs):
        reasons.append(f"各段長短差太多（{'、'.join(map(str, legs))} 根）：比較像一段趨勢，不是楔形")
    if not checks["wide"]:
        reasons.append(f"開始時上下線只相距 {w0 / at:.1f} ATR，太窄（至少 {MIN_HEIGHT_ATR:g}）")
    apex = None if ku == kl else (lower(0) - upper(0)) / (ku - kl)
    valid = not reasons
    status, status_at, vol, direction = "不成立", None, None, None
    if valid:
        # 上升楔形向下跌破確認、向上突破要站穩 3 根才算失效；下降楔形相反
        status, status_at, vol, direction = evaluate(d, last.i + 1, decision, upper, lower, "down" if rise else "up", apex, hold=FAIL_BARS)
    U, L = upper(decision), lower(decision)
    confirm, invalid = (L - BREAK_ATR * at, U + BREAK_ATR * at) if rise else (U + BREAK_ATR * at, L - BREAK_ATR * at)
    span = max(1, last.i - first.i)
    return Reference(pattern, valid, [p.i for p in p4], [p.price for p in p4], U, confirm, invalid, status, status_at, vol, at, decision, reasons,
                     checks, None, "水平", tuple(hpts), tuple(lpts), U, L, _word(ku, at, span), _word(kl, at, span), direction)


def candidates(d: pd.DataFrame) -> list[tuple[str, tuple[Pivot, ...]]]:
    """四個交替轉折、高低點同方向移動，而且兩線收斂或接近平行（含外觀像的通道）。"""
    piv = zigzag(d)
    out = []
    for i in range(len(piv) - 3):
        p4 = tuple(piv[i:i + 4])
        at = d["ATR"].iloc[p4[-1].i]
        if pd.isna(at) or p4[-1].i - p4[0].i > MAX_SPAN + 40:
            continue
        fam = family(p4, float(at))
        if not fam:
            continue
        hs_ = [(p.i, p.price) for p in p4 if p.kind == "H"]
        ls_ = [(p.i, p.price) for p in p4 if p.kind == "L"]
        up, _ = _line(*hs_)
        lo, _ = _line(*ls_)
        w0, w1 = up(p4[0].i) - lo(p4[0].i), up(p4[-1].i) - lo(p4[-1].i)
        if w0 > 0 and w1 / w0 <= PARALLEL:
            out.append((fam, p4))
    return out
