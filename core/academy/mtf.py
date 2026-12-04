"""階段 2.5 多週期分析（規格：docs/academy/09_階段2規格.md）。

- 週線：把日 K 轉成週 K（週一到週五；決定日那週算到決定日為止），同樣用 2.1 的規則判斷趨勢；
  週線的轉折門檻用 2 ATR（2.5 在兩年的週線上常常湊不到四個轉折）。
- 日線：2.1 的規則。被破壞的狀態在這一課都算「盤整／轉折中」。
- 關係：方向相同＝一致；相反＝衝突；有一邊（或兩邊）是盤整＝至少一方盤整。
- 寫法：以週線為主要方向、日線看位置（例如週線上升、日線下降＝大趨勢中的修正）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .grading import Item, PREDICT, Result, MTF_SECTIONS
from .structure import prepare
from .trend import reference as trend_reference

WEEK_K = 2.0
WEEKS = 104
DIRS = ("上升", "下降", "盤整／轉折中")
RELS = ("一致", "衝突", "至少一方盤整")
WRITE = ("以週線為主要方向、日線看位置（例如週線上升、日線下降＝大趨勢中的修正）", "以日線為準，週線不用看", "週線和日線衝突時，一定會反轉")
EVIDENCE = [("w_up", "週線的高點、低點都墊高"), ("w_down", "週線的高點、低點都降低"), ("d_up", "日線的高點、低點都墊高"),
            ("d_down", "日線的高點、低點都降低"), ("same", "週線和日線的方向相同")]


def weekly(d: pd.DataFrame) -> pd.DataFrame:
    """日 K → 週 K（以週五為一週的結束；最後一週到資料的最後一天為止），再加上 ATR 與 20 週均量。"""
    w = d[["Open", "High", "Low", "Close", "Volume"]].resample("W-FRI").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
    return prepare(w)


def direction(state: str | None) -> str:
    return DIRS[0] if state == "上升趨勢" else DIRS[1] if state == "下降趨勢" else DIRS[2]


def relation(w: str, dd: str) -> str:
    if DIRS[2] in (w, dd):
        return RELS[2]
    return RELS[0] if w == dd else RELS[1]


@dataclass
class MtfRef:
    week: str
    day: str
    rel: str
    week_df: pd.DataFrame          # 決定日為止的週 K（最多兩年）
    week_pivots: list[int]         # 在 week_df 中的位置
    week_prices: list[float]
    day_pivots: list[int]
    day_prices: list[float]
    day_kinds: str
    week_kinds: str
    atr: float
    truth: dict[str, bool] = field(default_factory=dict)

    def shifted(self, offset: int, k: float) -> dict:
        return {"pattern": "mtf", "week": self.week, "day": self.day, "rel": self.rel, "valid": True, "invalid": None,
                "pivots": [i - offset for i in self.day_pivots], "pivot_prices": [p * k for p in self.day_prices], "kinds": self.day_kinds,
                "week_pivots": list(self.week_pivots), "week_prices": [p * k for p in self.week_prices], "week_kinds": self.week_kinds,
                "atr": self.atr * k, "truth": dict(self.truth)}


def reference(d: pd.DataFrame, decision: int) -> MtfRef | None:
    day = trend_reference(d, decision)
    w_all = weekly(d.iloc[:decision + 1])
    w = w_all.iloc[-WEEKS:]
    wk = trend_reference(w, len(w) - 1, WEEK_K) if len(w) >= 40 else None
    if day is None or wk is None:
        return None
    wd, dd = direction(wk.state), direction(day.state)
    truth = {"w_up": wk.truth["hh"] and wk.truth["hl"], "w_down": wk.truth["lh"] and wk.truth["ll"],
             "d_up": day.truth["hh"] and day.truth["hl"], "d_down": day.truth["lh"] and day.truth["ll"], "same": wd == dd and wd != DIRS[2]}
    return MtfRef(wd, dd, relation(wd, dd), w, wk.pivots, wk.pivot_prices, day.pivots, day.pivot_prices, day.kinds, wk.kinds,
                  float(d["ATR"].iloc[decision]), truth)


@dataclass
class MtfAnswer:
    week: str | None = None
    day: str | None = None
    rel: str | None = None
    evidence: set[str] = field(default_factory=set)
    write: str | None = None
    note: str = ""


def grade(ans: MtfAnswer, ref: dict, hints: int = 0) -> Result:
    items: list[Item] = []
    major: list[str] = []
    add = lambda s, l, g, f, w: items.append(Item(s, l, g, f, w))   # noqa: E731
    S1, S2, S3, S4, S5 = MTF_SECTIONS
    for sec, mine, want, label in ((S1, ans.week, ref["week"], "週線"), (S2, ans.day, ref["day"], "日線")):
        if mine == want:
            add(sec, label, 20, 20, f"正確：{label}{want}")
        elif mine and DIRS[2] in (mine, want):
            add(sec, label, 10, 20, f"接近：參考答案是{label}「{want}」")
        else:
            add(sec, label, 0, 20, f"參考答案是{label}「{want}」，你的答案是「{mine or '未作答'}」")
            if mine and DIRS[2] not in (mine, want):
                major.append("reversed")
    add(S3, "關係", 20 if ans.rel == ref["rel"] else 0, 20, f"參考答案：{ref['rel']}（週線{ref['week']}、日線{ref['day']}）")
    tr = ref["truth"]
    good = [e for e in ans.evidence if tr.get(e)]
    bad = [e for e in ans.evidence if e in tr and not tr[e]]
    n_true = sum(tr.values())
    if n_true:
        add(S4, "證據", max(0.0, round(20 * len(good) / n_true - 5 * len(bad), 1)), 20,
            f"這張圖成立的證據有 {n_true} 項，你勾對 {len(good)} 項、勾錯 {len(bad)} 項（勾錯每項 −5）")
    else:
        add(S4, "證據", max(0, 20 - 5 * len(bad)), 20, "清單上的證據在這張圖都不成立" + (f"，勾錯 {len(bad)} 項" if bad else ""))
    if ans.write == WRITE[2]:
        major.append("predict")
    add(S5, "寫法", 15 if ans.write == WRITE[0] else 0, 15, f"參考答案：{WRITE[0]}")
    note = ans.note.strip()
    if note and PREDICT.search(note):
        major.append("predict")
        add(S5, "一句話說明", 0, 5, "說明裡有預測或保證的字眼")
    else:
        add(S5, "一句話說明", 5 if note else 0, 5, "有寫，沒有預測字眼" if note else "沒有寫說明")
    return Result(items, list(dict.fromkeys(major)), hints, dict(tr), MTF_SECTIONS)
