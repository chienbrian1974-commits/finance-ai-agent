"""階段 2.4 成交量與趨勢健康（規格：docs/academy/09_階段2規格.md）。

沿用 2.1 的四個轉折與趨勢方向；量用「當天成交量 ÷ 20 日均量」，不同股票可以比較。
- 推進段：順著趨勢走的那幾段（上升趨勢＝低點到高點）；修正段：反向的幾段。最後一個轉折到決定日的那段也算。
- 推進段平均量 ≥ 修正段 × 1.15＝量價配合（健康）；≤ × 0.87＝量價背離（轉弱警訊）；其他＝不明顯。
- 爆量：最近 20 根有一天量 ≥ 2.5 倍 20 日均量。爆量有兩種解讀（力竭或突破確認），要看之後的收盤。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .grading import Item, PREDICT, Result, VOL_SECTIONS
from .structure import known, zigzag
from .trend import reference as trend_reference

HEALTHY, WEAK, SPIKE, RECENT = 1.15, 0.87, 2.5, 20
STATES = ("量價配合（健康）", "量價背離（轉弱警訊）", "不明顯")
SPIKE_ANS = ("有", "沒有")
SPIKE_READ = ("可能是力竭（高潮），也可能是突破確認，要看之後的收盤", "爆量一定是買點", "爆量一定是主力出貨")
RISKS = ("量價背離只是警訊；收盤越過關鍵價位，趨勢才算被破壞", "量縮就代表一定會反轉", "只要量增就一定會繼續漲")
EVIDENCE = [("adv_more", "推進段的平均量比修正段大"), ("corr_more", "修正段的平均量比推進段大"), ("spike", "最近 20 根有爆量（≥ 2.5 倍均量）"),
            ("up", "趨勢方向是上升"), ("down", "趨勢方向是下降")]


@dataclass
class VolRef:
    state: str
    up: bool
    adv: float                 # 推進段平均量（倍數）
    corr: float                # 修正段平均量（倍數）
    spike_at: int | None
    pivots: list[int]
    pivot_prices: list[float]
    kinds: str
    atr: float
    truth: dict[str, bool] = field(default_factory=dict)

    def shifted(self, offset: int, k: float) -> dict:
        return {"pattern": "vol", "state": self.state, "up": self.up, "adv": self.adv, "corr": self.corr, "valid": True,
                "spike": self.spike_at is not None, "spike_at": None if self.spike_at is None else self.spike_at - offset,
                "pivots": [i - offset for i in self.pivots], "pivot_prices": [p * k for p in self.pivot_prices], "kinds": self.kinds,
                "atr": self.atr * k, "truth": dict(self.truth), "invalid": None}


def reference(d: pd.DataFrame, decision: int) -> VolRef | None:
    tr = trend_reference(d, decision)
    if tr is None or tr.state == "盤整":
        return None
    up = tr.state.startswith("上升")
    ratio = (d["Volume"] / d["VOL20"]).astype(float)
    bounds = [*tr.pivots, decision]
    adv, corr = [], []
    for a, b, kind in zip(bounds, bounds[1:], tr.kinds):
        seg = ratio.iloc[a + 1:b + 1].dropna().tolist()
        (adv if (kind == "L") == up else corr).extend(seg)     # 上升趨勢：從低點出發的那段是推進
    if len(adv) < 3 or len(corr) < 3:
        return None
    a_m, c_m = sum(adv) / len(adv), sum(corr) / len(corr)
    state = STATES[0] if a_m >= HEALTHY * c_m else STATES[1] if a_m <= WEAK * c_m else STATES[2]
    recent = ratio.iloc[max(0, decision - RECENT + 1):decision + 1]
    spikes = recent[recent >= SPIKE]
    spike_at = int(d.index.get_loc(spikes.index[-1])) if len(spikes) else None
    truth = {"adv_more": a_m > c_m, "corr_more": c_m > a_m, "spike": spike_at is not None, "up": up, "down": not up}
    return VolRef(state, up, round(a_m, 2), round(c_m, 2), spike_at, tr.pivots, tr.pivot_prices, tr.kinds, float(d["ATR"].iloc[decision]), truth)


@dataclass
class VolAnswer:
    state: str | None = None
    pivots: list[tuple[int, float]] = field(default_factory=list)
    spike: str | None = None
    spike_read: str | None = None
    evidence: set[str] = field(default_factory=set)
    risk: str | None = None
    note: str = ""


def grade(ans: VolAnswer, ref: dict, hints: int = 0) -> Result:
    items: list[Item] = []
    major: list[str] = []
    add = lambda s, l, g, f, w: items.append(Item(s, l, g, f, w))   # noqa: E731
    S1, S2, S3, S4, S5 = VOL_SECTIONS
    atr = ref["atr"]
    # ① 量價關係
    why = f"推進段平均 {ref['adv']:.2f} 倍、修正段平均 {ref['corr']:.2f} 倍均量"
    if ans.state == ref["state"]:
        add(S1, "量價關係", 20, 20, f"正確：{ref['state']}（{why}）")
    elif ans.state == STATES[2] or ref["state"] == STATES[2]:
        add(S1, "量價關係", 10, 20, f"接近：參考答案是「{ref['state']}」（{why}）")
    else:
        add(S1, "量價關係", 0, 20, f"參考答案是「{ref['state']}」（{why}）")
    # ② 推進與修正段：標出最近四個轉折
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
    add(S2, "四個轉折", round(20 * hit / len(want), 1), 20, f"對到 {hit:g} / {len(want)} 個（轉折把趨勢切成推進段與修正段）")
    # ③ 爆量判斷
    want_sp = SPIKE_ANS[0] if ref["spike"] else SPIKE_ANS[1]
    add(S3, "有沒有爆量", 10 if ans.spike == want_sp else 0, 10,
        f"參考答案：{want_sp}" + (f"（第 {ref['spike_at']} 根，≥ 2.5 倍均量）" if ref["spike"] else "（最近 20 根都沒有 ≥ 2.5 倍均量）"))
    if ans.spike_read in SPIKE_READ[1:]:
        major.append("predict")
    add(S3, "爆量的解讀", 10 if ans.spike_read == SPIKE_READ[0] else 0, 10, "爆量有兩種解讀：力竭或突破確認，要看之後的收盤")
    # ④ 證據
    tr = ref["truth"]
    good = [e for e in ans.evidence if tr.get(e)]
    bad = [e for e in ans.evidence if e in tr and not tr[e]]
    n_true = sum(tr.values())
    add(S4, "證據", max(0.0, round(20 * len(good) / n_true - 5 * len(bad), 1)), 20,
        f"這張圖成立的證據有 {n_true} 項，你勾對 {len(good)} 項、勾錯 {len(bad)} 項（勾錯每項 −5）")
    if (ans.evidence & {"up"} and not ref["up"]) or (ans.evidence & {"down"} and ref["up"]):
        major.append("reversed")
    # ⑤ 失效條件與說明
    if ans.risk in RISKS[1:]:
        major.append("predict")
    add(S5, "失效條件", 15 if ans.risk == RISKS[0] else 0, 15, f"參考答案：{RISKS[0]}")
    note = ans.note.strip()
    if note and PREDICT.search(note):
        major.append("predict")
        add(S5, "一句話說明", 0, 5, "說明裡有預測或保證的字眼")
    else:
        add(S5, "一句話說明", 5 if note else 0, 5, "有寫，沒有預測字眼" if note else "沒有寫說明")
    return Result(items, list(dict.fromkeys(major)), hints, dict(tr), VOL_SECTIONS)
