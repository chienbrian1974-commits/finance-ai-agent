"""上升、下降、對稱三角形的偵測與參考答案。規則見 docs/academy/04_型態教學規格.md 第 5～7 節。

四個交替的轉折（兩個高點、兩個低點）決定兩條邊界：
- 上升三角形：高點水平（相差 ≤ 0.75 ATR）、低點上升 → 上方水平線（兩高點平均）＋下方上升線。
- 下降三角形：鏡像。
- 對稱三角形：高點下降、低點上升，兩條都是斜線；方向未定，往哪邊突破就以那邊確認。
三角形是整理型態，不需要前置趨勢。
"""
from __future__ import annotations

import pandas as pd

from .double import Reference
from .structure import BREAK_ATR, CONFIRM_BARS, FAIL_BARS, VOL_RATIO, Pivot, zigzag

NAMES = {"tri_asc": "上升三角形", "tri_desc": "下降三角形", "tri_sym": "對稱三角形"}
FLAT_ATR = 0.75           # 兩點相差 ≤ 0.75 ATR 算水平
LOOK_FLAT_ATR = 1.5       # 0.75～1.5 ATR：外觀像，但邊界不夠平
MIN_LEG = 3
BALANCE = 4               # 最長的一段不超過最短的 4 倍：第一段若是一大段趨勢，後面只是小整理，不算三角形
MIN_SPAN, MAX_SPAN = 10, 120
MIN_HEIGHT_ATR = 2.0      # 開始時上下邊界至少相距 2 ATR，太窄的不算三角形


def _line(p: tuple[float, float], q: tuple[float, float]):
    (i1, p1), (i2, p2) = p, q
    k = (p2 - p1) / (i2 - i1)
    return lambda j: p1 + k * (j - i1), k


def _flat(i1: int, i2: int, v: float):
    return lambda j: v, 0.0


def family(p4: tuple[Pivot, ...], atr: float) -> tuple[str, bool, str] | None:
    """依高低點的方向判斷像哪一種三角形：(型態, 邊界夠不夠平, 不夠平的原因)；都不像回傳 None。"""
    hs_ = [p for p in p4 if p.kind == "H"]
    ls_ = [p for p in p4 if p.kind == "L"]
    if len(hs_) != 2 or len(ls_) != 2:
        return None
    dh, dl = (hs_[1].price - hs_[0].price) / atr, (ls_[1].price - ls_[0].price) / atr
    if dl > FLAT_ATR and -FLAT_ATR <= dh <= LOOK_FLAT_ATR:
        return "tri_asc", dh <= FLAT_ATR, f"兩個高點相差 {abs(dh):.1f} ATR，上方邊界不夠平（≤ {FLAT_ATR:g}）"
    if dh < -FLAT_ATR and -LOOK_FLAT_ATR <= dl <= FLAT_ATR:
        return "tri_desc", dl >= -FLAT_ATR, f"兩個低點相差 {abs(dl):.1f} ATR，下方邊界不夠平（≤ {FLAT_ATR:g}）"
    if dh < -FLAT_ATR and dl > FLAT_ATR:
        return "tri_sym", True, ""
    return None


def _word(k: float, atr: float, span: int) -> str:
    move = k * span / atr
    return "水平" if abs(move) <= FLAT_ATR else ("向上" if move > 0 else "向下")


def reference(d: pd.DataFrame, p4: tuple[Pivot, ...], decision: int, pattern: str) -> Reference:
    last = p4[-1]
    at = float(d["ATR"].iloc[last.i])
    fam = family(p4, at)
    hs_ = [p for p in p4 if p.kind == "H"]
    ls_ = [p for p in p4 if p.kind == "L"]
    hpts, lpts = [(p.i, p.price) for p in hs_], [(p.i, p.price) for p in ls_]
    if pattern == "tri_asc":
        v = (hs_[0].price + hs_[1].price) / 2
        upper, ku = _flat(hs_[0].i, hs_[1].i, v)
        hpts = [(hs_[0].i, v), (hs_[1].i, v)]
        lower, kl = _line(*lpts)
    elif pattern == "tri_desc":
        v = (ls_[0].price + ls_[1].price) / 2
        lower, kl = _flat(ls_[0].i, ls_[1].i, v)
        lpts = [(ls_[0].i, v), (ls_[1].i, v)]
        upper, ku = _line(*hpts)
    else:
        upper, ku = _line(*hpts)
        lower, kl = _line(*lpts)
    first = p4[0]
    legs = [b.i - a.i for a, b in zip(p4, p4[1:])]
    height = upper(first.i) - lower(first.i)
    checks = {"highs": fam is not None and fam[0] == pattern and (fam[1] or pattern != "tri_asc"),
              "lows": fam is not None and fam[0] == pattern and (fam[1] or pattern != "tri_desc"),
              "span": MIN_SPAN <= last.i - first.i <= MAX_SPAN, "legs": min(legs) >= MIN_LEG and max(legs) <= BALANCE * min(legs), "wide": height >= MIN_HEIGHT_ATR * at}
    reasons = []
    if fam is None or fam[0] != pattern:
        reasons.append("高低點的方向不符合這種三角形")
    elif not fam[1]:
        reasons.append(fam[2])
    if not checks["span"]:
        reasons.append(f"第一個到最後一個轉折 {last.i - first.i} 根，不在 {MIN_SPAN}～{MAX_SPAN} 根之間")
    if min(legs) < MIN_LEG:
        reasons.append(f"有一段只有 {min(legs)} 根，太短（各段至少 {MIN_LEG} 根）")
    elif max(legs) > BALANCE * min(legs):
        reasons.append(f"各段長短差太多（{'、'.join(map(str, legs))} 根）：比較像一段趨勢後的小整理，不是三角形")
    if not checks["wide"]:
        reasons.append(f"開始時上下邊界只相距 {height / at:.1f} ATR，太窄（至少 {MIN_HEIGHT_ATR:g}）")
    # 尖端：兩條線相交的位置（三角形一定收斂）
    apex = None if ku == kl else (lower(0) - upper(0)) / (ku - kl)
    valid = not reasons
    status, status_at, vol, direction = "不成立", None, None, None
    if valid:
        status, status_at, vol, direction = evaluate(d, last.i + 1, decision, upper, lower, CONFIRM_DIR[pattern], apex)
    U, L = upper(decision), lower(decision)
    if pattern == "tri_desc":
        confirm, invalid = L - BREAK_ATR * at, U + BREAK_ATR * at
    else:   # 上升：向上確認、跌破下方失效；對稱：confirm＝上方確認價，invalid＝下方確認價
        confirm, invalid = U + BREAK_ATR * at, L - BREAK_ATR * at
    span = max(1, last.i - first.i)
    return Reference(pattern, valid, [p.i for p in p4], [p.price for p in p4], U, confirm, invalid, status, status_at, vol, at, decision, reasons,
                     checks, None, "水平", tuple(hpts), tuple(lpts), U, L, _word(ku, at, span), _word(kl, at, span), direction)


CONFIRM_DIR = {"tri_asc": "up", "tri_desc": "down", "tri_sym": "both"}


def evaluate(d: pd.DataFrame, start: int, upto: int, upper, lower, confirm: str, apex: float | None, hold: int = 0):
    """兩條邊界型態的突破／失效；只看收盤。

    confirm：up（只認向上突破）、down（只認向下跌破）、both（兩邊都可以，例如對稱三角形）。
    hold：反方向突破要站穩幾根才算失效（三角形 0＝立即失效；楔形 3）。
    """
    limit = start + CONFIRM_BARS - 1
    if apex is not None and apex > start:
        limit = min(limit, int(apex))
    end = min(upto, limit, len(d) - 1)
    for j in range(start, end + 1):
        c, a = float(d["Close"].iloc[j]), float(d["ATR"].iloc[j])
        U, L = upper(j), lower(j)
        up, down = c >= U + BREAK_ATR * a, c <= L - BREAK_ATR * a
        against = confirm == "up" and down or confirm == "down" and up
        if against:
            if hold == 0:
                return "已失效", j, None, None
            stay = range(j + 1, min(j + hold, upto) + 1)
            if len(stay) == hold and all((float(d["Close"].iloc[m]) > upper(m)) if up else (float(d["Close"].iloc[m]) < lower(m)) for m in stay):
                return "已失效", j + hold, None, None
            continue
        if up and confirm != "down" or down and confirm != "up":
            go_up = up and confirm != "down"
            vr = d["VOL20"].iloc[j]
            vol_ok = bool(d["Volume"].iloc[j] >= VOL_RATIO * vr) if pd.notna(vr) else None
            for m in range(j + 1, min(j + FAIL_BARS, upto) + 1):
                cm = float(d["Close"].iloc[m])
                if (go_up and cm < upper(m)) or (not go_up and cm > lower(m)):
                    return "已失效", m, vol_ok, "up" if go_up else "down"
            return ("已確認" if vol_ok else "已確認但量未增"), j, vol_ok, "up" if go_up else "down"
    if upto >= limit:
        return "已失效", limit, None, None              # 到尖端（或 30 根）都沒有突破
    return "形成中", None, None, None


def candidates(d: pd.DataFrame) -> list[tuple[str, tuple[Pivot, ...]]]:
    """四個交替轉折、方向像某一種三角形的組合（含邊界不夠平的外觀像）。"""
    piv = zigzag(d)
    out = []
    for i in range(len(piv) - 3):
        p4 = tuple(piv[i:i + 4])
        at = d["ATR"].iloc[p4[-1].i]
        if pd.isna(at) or p4[-1].i - p4[0].i > MAX_SPAN + 40:
            continue
        fam = family(p4, float(at))
        if fam:
            out.append((fam[0], p4))
    return out
