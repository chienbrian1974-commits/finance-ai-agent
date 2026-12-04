"""階段 2.1 趨勢的定義與階段：用決定日當時「已經確認」的轉折判斷趨勢（規格：docs/academy/09_階段2規格.md）。

- 最近兩個高點、兩個低點：高點與低點都墊高（各 > 0.5 ATR）＝上升趨勢；都降低＝下降趨勢；其他＝盤整。
- 上升趨勢中，收盤跌破最近一個較高的低點 0.3 ATR＝「上升趨勢被破壞」（下降趨勢相反）。
- 階段：最後一個確認的轉折是高點、而且收盤還在它下方＝修正（回檔）；否則＝推進。下降趨勢相反。
- 關鍵價位：上升趨勢＝最近一個較高的低點；下降趨勢＝最近一個較低的高點；盤整沒有。
評分（100 分）沿用五項各 20 分，但項目換成趨勢題的內容（TREND_SECTIONS）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .grading import Item, MAJOR, PREDICT, Result, TREND_SECTIONS
from .structure import BREAK_ATR, K_PIVOT, Pivot, known, zigzag

STEP_ATR = 0.5
STATES = ("上升趨勢", "下降趨勢", "盤整", "上升趨勢被破壞", "下降趨勢被破壞")
PHASES = ("推進", "修正")
RISKS = ("收盤跌破最近一個較高的低點", "收盤漲破最近一個較低的高點", "收盤離開最近的高低點範圍", "只要出現一根反向的大 K 線就代表趨勢結束")
WANT_RISK = {"上升趨勢": 0, "上升趨勢被破壞": 0, "下降趨勢": 1, "下降趨勢被破壞": 1, "盤整": 2}
EVIDENCE = [("hh", "後面的高點比前面的高點高"), ("lh", "後面的高點比前面的高點低"), ("hl", "後面的低點比前面的低點高"),
            ("ll", "後面的低點比前面的低點低"), ("flat_h", "兩個高點差不多高（相差不超過 0.5 ATR）"), ("flat_l", "兩個低點差不多低（相差不超過 0.5 ATR）"),
            ("last_high", "最後一個確認的轉折是高點"), ("broke_low", "收盤已跌破最近的低點至少 0.3 ATR"),
            ("broke_high", "收盤已漲破最近的高點至少 0.3 ATR")]


@dataclass
class TrendRef:
    state: str
    phase: str | None
    pivots: list[int]          # 最近四個確認的轉折（依時間）
    pivot_prices: list[float]
    kinds: str
    key: float | None          # 關鍵價位（趨勢失效價）
    atr: float
    truth: dict[str, bool] = field(default_factory=dict)

    def shifted(self, offset: int, k: float) -> dict:
        return {"pattern": "trend", "state": self.state, "phase": self.phase, "pivots": [i - offset for i in self.pivots],
                "pivot_prices": [p * k for p in self.pivot_prices], "kinds": self.kinds, "invalid": None if self.key is None else self.key * k,
                "atr": self.atr * k, "truth": dict(self.truth), "valid": True}


def last_four(d: pd.DataFrame, decision: int, k: float = K_PIVOT) -> tuple[Pivot, ...] | None:
    piv = known(zigzag(d.iloc[:decision + 1], k), decision)
    return tuple(piv[-4:]) if len(piv) >= 4 else None


def reference(d: pd.DataFrame, decision: int, k: float = K_PIVOT) -> TrendRef | None:
    p4 = last_four(d, decision, k)
    if p4 is None:
        return None
    at = float(d["ATR"].iloc[decision])
    hs_ = [p for p in p4 if p.kind == "H"]
    ls_ = [p for p in p4 if p.kind == "L"]
    close = float(d["Close"].iloc[decision])
    hh, lh = hs_[1].price > hs_[0].price + STEP_ATR * at, hs_[1].price < hs_[0].price - STEP_ATR * at
    hl, ll = ls_[1].price > ls_[0].price + STEP_ATR * at, ls_[1].price < ls_[0].price - STEP_ATR * at
    last = p4[-1]
    broke_low = close < ls_[1].price - BREAK_ATR * at
    broke_high = close > hs_[1].price + BREAK_ATR * at
    if hh and hl:
        state, key = ("上升趨勢被破壞" if broke_low else "上升趨勢"), ls_[1].price
        phase = None if broke_low else ("修正" if last.kind == "H" and close < last.price else "推進")
    elif lh and ll:
        state, key = ("下降趨勢被破壞" if broke_high else "下降趨勢"), hs_[1].price
        phase = None if broke_high else ("修正" if last.kind == "L" and close > last.price else "推進")
    else:
        state, key, phase = "盤整", None, None
    truth = {"hh": hh, "lh": lh, "hl": hl, "ll": ll, "flat_h": not (hh or lh), "flat_l": not (hl or ll), "last_high": last.kind == "H",
             "broke_low": broke_low, "broke_high": broke_high}
    return TrendRef(state, phase, [p.i for p in p4], [p.price for p in p4], "".join(p.kind for p in p4), key, at, truth)


@dataclass
class TrendAnswer:
    state: str | None = None
    phase: str | None = None
    pivots: list[tuple[int, float]] = field(default_factory=list)
    key: float | None = None
    evidence: set[str] = field(default_factory=set)
    risk: str | None = None
    note: str = ""


ADJ = {frozenset(("上升趨勢被破壞", "盤整")), frozenset(("下降趨勢被破壞", "盤整")), frozenset(("上升趨勢", "上升趨勢被破壞")),
       frozenset(("下降趨勢", "下降趨勢被破壞"))}


def grade(ans: TrendAnswer, ref: dict, hints: int = 0) -> Result:
    items: list[Item] = []
    major: list[str] = []
    add = lambda s, l, g, f, w: items.append(Item(s, l, g, f, w))   # noqa: E731
    S1, S2, S3, S4, S5 = TREND_SECTIONS
    atr = ref["atr"]
    # ① 趨勢判斷
    if ans.state == ref["state"]:
        add(S1, "趨勢", 14, 14, f"正確：{ref['state']}")
    elif ans.state and frozenset((ans.state, ref["state"])) in ADJ:
        add(S1, "趨勢", 7, 14, f"接近：參考答案是「{ref['state']}」")
    else:
        add(S1, "趨勢", 0, 14, f"參考答案是「{ref['state']}」，你的答案是「{ans.state or '未作答'}」")
    up = {"上升趨勢", "上升趨勢被破壞"}
    dn = {"下降趨勢", "下降趨勢被破壞"}
    if ans.state in up and ref["state"] in dn or ans.state in dn and ref["state"] in up:
        major.append("reversed")
    if ref["phase"] is None:
        add(S1, "階段", 6 if ans.phase is None else 3, 6, "這張圖不需要判斷推進或修正" if ans.phase is None else "這張圖沒有進行中的趨勢，不需要判斷推進或修正")
    else:
        ok = ans.phase == ref["phase"]
        add(S1, "階段", 6 if ok else 0, 6, f"{'正確：' if ok else '參考答案是：'}{ref['phase']}" +
            ("（最後一個轉折是高點、收盤還在它下方＝回檔中）" if ref["phase"] == "修正" and ref["state"].startswith("上升") else ""))
    # ② 波段高低點：最近四個轉折
    want = list(zip(ref["pivots"], ref["pivot_prices"]))
    used, hit = set(), 0.0
    for wi, wp in want:
        best, bi = 0.0, None
        for k, (i, p) in enumerate(ans.pivots):
            if k in used:
                continue
            sc = 1.0 if abs(i - wi) <= 3 and abs(p - wp) <= 0.5 * atr else 0.5 if abs(i - wi) <= 6 and abs(p - wp) <= atr else 0.0
            if sc > best:
                best, bi = sc, k
        if bi is not None:
            used.add(bi)
        hit += best
    add(S2, "最近四個轉折", round(20 * hit / len(want), 1), 20, f"對到 {hit:g} / {len(want)} 個（±3 根、±0.5 ATR 全對；±6 根、±1 ATR 一半）")
    extra = len(ans.pivots) - len(want) - 2        # 比四個多標一兩個更早的轉折不扣分（看趨勢本來就會往前看）
    if extra > 0:
        add(S2, "多標的轉折", -min(6, 2 * extra), 0, f"標了 {len(ans.pivots)} 個轉折，比需要的 {len(want)} 個多太多；請只標最近的四個")
    # ③ 關鍵價位
    if ref["invalid"] is None:
        add(S3, "關鍵價位", 20 if ans.key is None else 10, 20, "盤整沒有單一的趨勢失效價" if ans.key is None else "盤整沒有單一的趨勢失效價，畫出的價位不適用")
    elif ans.key is None:
        add(S3, "關鍵價位", 0, 20, "沒有標關鍵價位（趨勢失效價）")
        if ref["state"] in ("上升趨勢", "下降趨勢"):
            major.append("no_invalid")
    else:
        diff = abs(ans.key - ref["invalid"])
        g = 20 if diff <= 0.5 * atr else 10 if diff <= atr else 0
        add(S3, "關鍵價位", g, 20, f"參考關鍵價位 {ref['invalid']:.2f}（{'最近一個較高的低點' if ref['state'] in up else '最近一個較低的高點'}），你的 {ans.key:.2f}")
    # ④ 趨勢證據
    tr = ref["truth"]
    good = [e for e in ans.evidence if tr.get(e)]
    bad = [e for e in ans.evidence if e in tr and not tr[e]]
    if any(tr.values()):
        n_true = sum(tr.values())
        add(S4, "證據", max(0.0, round(20 * len(good) / n_true - 5 * len(bad), 1)), 20,
            f"這張圖成立的證據有 {n_true} 項，你勾對 {len(good)} 項、勾錯 {len(bad)} 項（勾錯每項 −5）")
    else:
        add(S4, "證據", max(0, 20 - 5 * len(bad)), 20, "清單上的證據在這張圖都不成立" + (f"，勾錯 {len(bad)} 項" if bad else ""))
    # ⑤ 失效條件與說明
    want_risk = RISKS[WANT_RISK[ref["state"]]]
    if ans.risk == RISKS[3]:
        major.append("predict")
    add(S5, "失效條件", 15 if ans.risk == want_risk else 0, 15, f"參考答案：{want_risk}")
    note = ans.note.strip()
    if note and PREDICT.search(note):
        major.append("predict")
        add(S5, "一句話說明", 0, 5, "說明裡有預測或保證的字眼")
    else:
        add(S5, "一句話說明", 5 if note else 0, 5, "有寫，沒有預測字眼" if note else "沒有寫說明")
    return Result(items, list(dict.fromkeys(major)), hints, dict(tr), TREND_SECTIONS)


assert set(MAJOR) >= {"reversed", "no_invalid", "predict"}
