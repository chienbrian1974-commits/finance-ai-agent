"""多頭旗形與空頭旗形。規則見 docs/academy/04_型態教學規格.md 第 10、11 節。

旗面的回檔通常不到一般轉折的門檻（2.5 ATR），所以旗竿與旗面都用較細的轉折（1 ATR）找：
旗竿＝15 根內上漲（下跌）≥ 4 ATR 的一段；旗面＝竿頂之後的「低、高、低」（空頭旗形為「高、低、高」）。
五個轉折：竿底、竿頂、旗面三點；上緣連接竿頂與旗面的高點，下緣連接旗面的兩個低點。
"""
from __future__ import annotations

import pandas as pd

from .double import Reference
from .structure import BREAK_ATR, FAIL_BARS, VOL_RATIO, Pivot, zigzag
from .tri import _line, _word

NAMES = {"flag_bull": "多頭旗形", "flag_bear": "空頭旗形"}
FINE_K = 1.0              # 旗面轉折的門檻（ATR 倍數）
POLE_ATR, POLE_BARS = 4.0, 15
FACE_MIN, FACE_MAX = 5, 25
RETRACE = 0.5             # 回檔不超過旗桿的 50%
DRIFT_ATR = 0.5           # 多頭旗形的旗面兩條線最多上升 0.5 ATR（平行或略向下）
PARALLEL = (0.35, 1.6)    # 旗面結束與開始的寬度比（旗面常略為收窄；只排除明顯收斂或擴大的）
MIN_LEG = 2
# 候選（含外觀像）的放寬範圍
LOOK_POLE_ATR, LOOK_POLE_BARS, LOOK_FACE_MAX = 3.0, 25, 40


def _face(fine: list[Pivot], top: Pivot, bull: bool) -> tuple[Pivot, Pivot, Pivot] | None:
    after = [p for p in fine if p.i > top.i]
    want = "LHL" if bull else "HLH"
    if len(after) < 3 or "".join(p.kind for p in after[:3]) != want:
        return None
    return tuple(after[:3])


def candidates(d: pd.DataFrame) -> list[tuple[str, tuple[Pivot, ...]]]:
    fine = zigzag(d, FINE_K)
    out = []
    for a, b in zip(fine, fine[1:]):
        bull = a.kind == "L"
        at = d["ATR"].iloc[b.i]
        if pd.isna(at) or b.i - a.i > LOOK_POLE_BARS or abs(b.price - a.price) < LOOK_POLE_ATR * at:
            continue
        face = _face(fine, b, bull)
        if face is None or face[-1].i - b.i > LOOK_FACE_MAX:
            continue
        out.append(("flag_bull" if bull else "flag_bear", (a, b, *face)))
    return out


def reference(d: pd.DataFrame, p5: tuple[Pivot, ...], decision: int, pattern: str) -> Reference:
    base, top, f1, f2, f3 = p5
    bull = pattern == "flag_bull"
    sgn = 1 if bull else -1
    at = float(d["ATR"].iloc[top.i])
    pole = sgn * (top.price - base.price)
    hpts = [(top.i, top.price), (f2.i, f2.price)] if bull else [(f1.i, f1.price), (f3.i, f3.price)]
    lpts = [(f1.i, f1.price), (f3.i, f3.price)] if bull else [(top.i, top.price), (f2.i, f2.price)]
    upper, ku = _line(*hpts)
    lower, kl = _line(*lpts)
    face_len = f3.i - top.i
    deepest = min(f1.price, f3.price) if bull else max(f1.price, f3.price)
    retr = sgn * (top.price - deepest) / pole if pole > 0 else 9.9
    rise_u, rise_l = sgn * (upper(f3.i) - upper(top.i)) / at, sgn * (lower(f3.i) - lower(top.i)) / at
    w0, w1 = upper(top.i) - lower(top.i), upper(f3.i) - lower(f3.i)
    ratio = w1 / w0 if w0 > 0 else 9.9
    legs = [q.i - p.i for p, q in zip(p5[1:], p5[2:])]
    checks = {"pole": pole >= POLE_ATR * at and top.i - base.i <= POLE_BARS, "face": FACE_MIN <= face_len <= FACE_MAX,
              "shallow": retr <= RETRACE, "drift": max(rise_u, rise_l) <= DRIFT_ATR,
              "parallel": PARALLEL[0] <= ratio <= PARALLEL[1] and min(legs) >= MIN_LEG}
    a, w = ("上漲", "回檔") if bull else ("下跌", "反彈")
    reasons = []
    if not checks["pole"]:
        reasons.append(f"旗竿不夠急：{top.i - base.i} 根{a} {pole / at:.1f} ATR（要 {POLE_BARS} 根內 ≥ {POLE_ATR:g} ATR）")
    if not checks["face"]:
        reasons.append(f"旗面 {face_len} 根，不在 {FACE_MIN}～{FACE_MAX} 根之間")
    if not checks["shallow"]:
        reasons.append(f"{w}了旗竿的 {retr:.0%}，超過 {RETRACE:.0%}")
    if not checks["drift"]:
        reasons.append(f"旗面還在順著旗竿方向{a}，不是整理")
    if not checks["parallel"]:
        reasons.append("旗面的上下兩條線不夠平行，或轉折之間太近")
    valid = not reasons
    status, status_at, vol, direction = "不成立", None, None, None
    floor = top.price - sgn * RETRACE * pole            # 回檔超過一半的價位
    if valid:
        status, status_at, vol, direction = _evaluate(d, f3.i + 1, decision, upper, lower, bull, floor, top.i + FACE_MAX)
    U, L = upper(decision), lower(decision)
    if bull:
        confirm, invalid = U + BREAK_ATR * at, max(L - BREAK_ATR * at, floor)
    else:
        confirm, invalid = L - BREAK_ATR * at, min(U + BREAK_ATR * at, floor)
    span = max(1, face_len)
    return Reference(pattern, valid, [p.i for p in p5], [p.price for p in p5], U, confirm, invalid, status, status_at, vol, at, decision,
                     reasons, checks, None, "水平", tuple(hpts), tuple(lpts), U, L, _word(ku, at, span), _word(kl, at, span), direction)


def _evaluate(d: pd.DataFrame, start: int, upto: int, upper, lower, bull: bool, floor: float, limit: int):
    """多頭旗形：收盤突破上緣 0.3 ATR 確認；跌破下緣 0.3 ATR 或回檔超過旗桿一半失效；旗面超過 25 根仍未突破也失效。"""
    end = min(upto, limit, len(d) - 1)
    for j in range(start, end + 1):
        c, a = float(d["Close"].iloc[j]), float(d["ATR"].iloc[j])
        U, L = upper(j), lower(j)
        if bull and (c <= L - BREAK_ATR * a or c < floor) or not bull and (c >= U + BREAK_ATR * a or c > floor):
            return "已失效", j, None, None
        if bull and c >= U + BREAK_ATR * a or not bull and c <= L - BREAK_ATR * a:
            vr = d["VOL20"].iloc[j]
            vol_ok = bool(d["Volume"].iloc[j] >= VOL_RATIO * vr) if pd.notna(vr) else None
            for m in range(j + 1, min(j + FAIL_BARS, upto) + 1):
                cm = float(d["Close"].iloc[m])
                if (bull and cm < upper(m)) or (not bull and cm > lower(m)):
                    return "已失效", m, vol_ok, "up" if bull else "down"
            return ("已確認" if vol_ok else "已確認但量未增"), j, vol_ok, "up" if bull else "down"
    if upto >= limit and start <= limit:
        return "已失效", limit, None, None
    if start > limit:
        return "已失效", start, None, None
    return "形成中", None, None, None
