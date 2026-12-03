"""階段 2.3 支撐壓力區與角色互換（規格：docs/academy/09_階段2規格.md）。

- 轉折：沿用 2.5 ATR 的 ZigZag，只用決定日當時已確認、最近 160 根內的轉折。
- 區域：以每個轉折為中心，找 ±0.5 ATR 內的其他轉折；被碰觸最多次（同數取最近）的那一群就是區域，
  上下界＝這群轉折的最高與最低價（至少 0.4 ATR 寬）。
- 角色：區域在決定日收盤下方＝支撐、上方＝壓力（收盤要離區域至少 0.3 ATR，否則不出題）。
- 角色互換：這群轉折裡有另一種（例如現在是支撐，但碰觸裡有高點＝這裡曾經是壓力）。
- 價格站到現在這一側之後，收盤曾經越過區域另一側 0.3 ATR（例如支撐被跌破又收復）：角色不清楚，不出題。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .grading import Item, PREDICT, Result, ZONE_SECTIONS
from .structure import BREAK_ATR, known, zigzag

WINDOW, TOL_ATR, MIN_WIDTH_ATR, GAP_ATR = 160, 0.5, 0.4, 0.3
ROLES = ("支撐", "壓力")
FLIP = ("有角色互換", "沒有角色互換")
TOUCHES = ("2 次", "3 次", "4 次", "5 次以上")
RISKS = ("收盤越過區域另一側 0.3 ATR（這個區域失守）", "盤中影線碰到區域就算失守", "碰到支撐區就一定會反彈")
EVIDENCE = [("multi", "這個價位區被測試了至少兩次"), ("below", "決定日收盤在區域上方（區域在下面）"), ("above", "決定日收盤在區域下方（區域在上面）"),
            ("flip", "同一個區域先當壓力、後來變支撐（或相反）"), ("recent", "最近一次碰觸在最近 30 根內")]


@dataclass
class ZoneRef:
    role: str
    flip: bool
    touches: int
    upper: float
    lower: float
    members: list[tuple[int, float, str]]     # 碰觸區域的轉折（位置、價格、高低）
    atr: float
    decision: int
    truth: dict[str, bool] = field(default_factory=dict)

    def shifted(self, offset: int, k: float) -> dict:
        return {"pattern": "zone", "role": self.role, "flip": self.flip, "touches": self.touches, "valid": True,
                "confirm": self.upper * k, "invalid": self.lower * k,             # 給標記圖畫參考線：confirm＝上界、invalid＝下界
                "upper": self.upper * k, "lower": self.lower * k, "atr": self.atr * k, "truth": dict(self.truth),
                "pivots": [i - offset for i, _, _ in self.members], "pivot_prices": [p * k for _, p, _ in self.members],
                "kinds": "".join(x for _, _, x in self.members)}


def reference(d: pd.DataFrame, decision: int) -> ZoneRef | None:
    piv = [p for p in known(zigzag(d.iloc[:decision + 1]), decision) if p.i >= decision - WINDOW]
    if len(piv) < 2:
        return None
    at = float(d["ATR"].iloc[decision])
    best = None
    for seed in piv:
        grp = [p for p in piv if abs(p.price - seed.price) <= TOL_ATR * at]
        key = (len(grp), max(p.i for p in grp))
        if best is None or key > best[0]:
            best = (key, grp)
    grp = sorted(best[1], key=lambda p: p.i)
    if len(grp) < 2:
        return None
    lo, hi = min(p.price for p in grp), max(p.price for p in grp)
    if hi - lo < MIN_WIDTH_ATR * at:
        mid = (hi + lo) / 2
        lo, hi = mid - MIN_WIDTH_ATR * at / 2, mid + MIN_WIDTH_ATR * at / 2
    close = float(d["Close"].iloc[decision])
    if lo - GAP_ATR * at < close < hi + GAP_ATR * at:
        return None                                    # 收盤在區域裡或太近：角色不明，不出題
    role = "支撐" if close > hi else "壓力"
    now_kind = "L" if role == "支撐" else "H"           # 支撐區應該是被低點碰觸
    after = d["Close"].iloc[grp[-1].i + 1:decision + 1].astype(float).to_numpy()
    side = after > hi if role == "支撐" else after < lo      # 價格已經站到現在這一側
    if side.any():
        rest = after[int(side.argmax()):]
        if (role == "支撐" and (rest < lo - GAP_ATR * at).any()) or (role == "壓力" and (rest > hi + GAP_ATR * at).any()):
            return None                                # 站上（跌破）之後又失守再收復：角色不清楚
    kinds = [p.kind for p in grp]
    flip = any(k != now_kind for k in kinds)
    truth = {"multi": True, "below": role == "支撐", "above": role == "壓力", "flip": flip, "recent": decision - grp[-1].i <= 30}
    return ZoneRef(role, flip, len(grp), hi, lo, [(p.i, p.price, p.kind) for p in grp], at, decision, truth)


@dataclass
class ZoneAnswer:
    upper: float | None = None
    lower: float | None = None
    touches: str | None = None
    role: str | None = None
    flip: str | None = None
    evidence: set[str] = field(default_factory=set)
    risk: str | None = None
    note: str = ""


def touches_label(n: int) -> str:
    return TOUCHES[min(n, 5) - 2]


def grade(ans: ZoneAnswer, ref: dict, hints: int = 0) -> Result:
    items: list[Item] = []
    major: list[str] = []
    add = lambda s, l, g, f, w: items.append(Item(s, l, g, f, w))   # noqa: E731
    S1, S2, S3, S4, S5 = ZONE_SECTIONS
    atr = ref["atr"]
    # ① 區域位置：中心 14、和參考區域有重疊 6
    if ans.upper is None or ans.lower is None:
        add(S1, "區域", 0, 20, "上界、下界都要標")
    else:
        hi, lo = max(ans.upper, ans.lower), min(ans.upper, ans.lower)
        diff = abs((hi + lo) / 2 - (ref["upper"] + ref["lower"]) / 2)
        add(S1, "區域中心", 14 if diff <= 0.5 * atr else 7 if diff <= atr else 0, 14,
            f"參考區域 {ref['lower']:.2f}～{ref['upper']:.2f}，你的 {lo:.2f}～{hi:.2f}（中心差 {diff / atr:.1f} ATR）")
        overlap = max(0.0, min(hi, ref["upper"]) - max(lo, ref["lower"]))
        width = hi - lo
        ok = overlap > 0 and width <= 3 * atr
        add(S1, "區域寬度", 6 if ok else 0, 6, "和參考區域有重疊、寬度合理" if ok else ("太寬了：區域通常不超過 3 ATR" if width > 3 * atr else "和參考區域沒有重疊"))
    # ② 測試次數
    want = touches_label(ref["touches"])
    if ans.touches == want:
        add(S2, "測試次數", 20, 20, f"正確：{want}")
    elif ans.touches and abs(TOUCHES.index(ans.touches) - TOUCHES.index(want)) == 1:
        add(S2, "測試次數", 10, 20, f"接近：參考答案是 {want}")
    else:
        add(S2, "測試次數", 0, 20, f"參考答案是 {want}（轉折落在區域 ±0.5 ATR 內才算一次）")
    # ③ 支撐或壓力
    ok = ans.role == ref["role"]
    add(S3, "角色", 12 if ok else 0, 12, f"{'正確：' if ok else '參考答案是：'}{ref['role']}（區域在收盤{'下方' if ref['role'] == '支撐' else '上方'}）")
    if ans.role and not ok:
        major.append("reversed")
    want_flip = FLIP[0] if ref["flip"] else FLIP[1]
    add(S3, "角色互換", 8 if ans.flip == want_flip else 0, 8, f"參考答案：{want_flip}")
    # ④ 證據
    tr = ref["truth"]
    good = [e for e in ans.evidence if tr.get(e)]
    bad = [e for e in ans.evidence if e in tr and not tr[e]]
    n_true = sum(tr.values())
    add(S4, "證據", max(0.0, round(20 * len(good) / n_true - 5 * len(bad), 1)), 20,
        f"這張圖成立的證據有 {n_true} 項，你勾對 {len(good)} 項、勾錯 {len(bad)} 項（勾錯每項 −5）")
    # ⑤ 失效條件與說明
    if ans.risk == RISKS[2]:
        major.append("predict")
    add(S5, "失效條件", 15 if ans.risk == RISKS[0] else 0, 15, f"參考答案：{RISKS[0]}")
    note = ans.note.strip()
    if note and PREDICT.search(note):
        major.append("predict")
        add(S5, "一句話說明", 0, 5, "說明裡有預測或保證的字眼")
    else:
        add(S5, "一句話說明", 5 if note else 0, 5, "有寫，沒有預測字眼" if note else "沒有寫說明")
    return Result(items, list(dict.fromkeys(major)), hints, dict(tr), ZONE_SECTIONS)
