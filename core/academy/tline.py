"""階段 2.2 趨勢線與通道（規格：docs/academy/09_階段2規格.md）。

沿用 2.1 的轉折（決定日當時已確認的最近四個）：
- 上升趨勢線：連接兩個較高的低點；下降趨勢線：連接兩個較低的高點。
- 狀態：第二個連接點之後，任一天收盤越過趨勢線 0.3 ATR＝「已被突破，需要重畫」；否則＝「有效」。
- 通道線：和趨勢線平行，通過兩個連接點中間的那個轉折（上升趨勢是中間的高點）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .grading import Item, PREDICT, Result, TLINE_SECTIONS
from .structure import BREAK_ATR
from .trend import reference as trend_reference

STATUSES = ("有效", "已被突破，需要重畫")
DIRS = ("上升趨勢線", "下降趨勢線")
RISKS = ("收盤越過趨勢線 0.3 ATR（趨勢線失效，要重畫）", "盤中影線碰到趨勢線就算失效", "價格碰到通道線就一定會反轉")
SLOPE_FLAT = 0.75


@dataclass
class TlineRef:
    direction: str                      # 上升趨勢線／下降趨勢線
    status: str
    status_at: int | None
    anchors: list[tuple[int, float]]    # 趨勢線的兩個連接點
    mid: tuple[int, float]              # 通道線通過的點
    atr: float
    decision: int
    pivots: list[int] = field(default_factory=list)
    kinds: str = ""

    def value(self, j: int) -> float:
        (i1, p1), (i2, p2) = self.anchors
        return p1 + (p2 - p1) / (i2 - i1) * (j - i1)

    def channel(self, j: int) -> float:
        return self.value(j) + (self.mid[1] - self.value(self.mid[0]))

    def shifted(self, offset: int, k: float) -> dict:
        (i1, _), (i2, _) = self.anchors
        d = self.decision
        sh = lambda pts: [[i - offset, p * k] for i, p in pts]   # noqa: E731
        line = [(i1, self.value(i1)), (i2, self.value(i2))]
        chan = [(i1, self.channel(i1)), (i2, self.channel(i2))]
        return {"pattern": "tline", "direction": self.direction, "status": self.status, "valid": True,
                "status_at": None if self.status_at is None else self.status_at - offset,
                "pivots": [i - offset for i, _ in [*self.anchors, self.mid]], "pivot_prices": [p * k for _, p in [*self.anchors, self.mid]],
                "lower_pts": sh(line), "upper_pts": sh(chan),            # 給標記圖畫參考線：lower＝趨勢線、upper＝通道線
                "line": self.value(d) * k, "chan": self.channel(d) * k, "atr": self.atr * k,
                "slope": slope_word(line[0][1] * k, line[1][1] * k, self.atr * k)}


def slope_word(p1: float, p2: float, atr: float) -> str:
    return "水平" if abs(p2 - p1) <= SLOPE_FLAT * atr else ("向上" if p2 > p1 else "向下")


def reference(d: pd.DataFrame, decision: int) -> TlineRef | None:
    tr = trend_reference(d, decision)
    if tr is None or tr.state == "盤整":
        return None
    up = tr.state.startswith("上升")
    pts = list(zip(tr.pivots, tr.pivot_prices, tr.kinds))
    want = "L" if up else "H"
    anchors = [(i, p) for i, p, k in pts if k == want][-2:]
    mid = next((i, p) for i, p, k in pts if k != want and anchors[0][0] < i < anchors[1][0])
    at = float(d["ATR"].iloc[decision])
    ref = TlineRef("上升趨勢線" if up else "下降趨勢線", "有效", None, anchors, mid, at, decision, tr.pivots, tr.kinds)
    for j in range(anchors[1][0] + 1, decision + 1):
        c, a = float(d["Close"].iloc[j]), float(d["ATR"].iloc[j])
        if (up and c < ref.value(j) - BREAK_ATR * a) or (not up and c > ref.value(j) + BREAK_ATR * a):
            ref.status, ref.status_at = STATUSES[1], j
            break
    return ref


@dataclass
class TlineAnswer:
    direction: str | None = None
    status: str | None = None
    line: list[tuple[int, float]] | None = None      # 學習者畫的趨勢線（兩點）
    chan: list[tuple[int, float]] | None = None      # 學習者畫的通道線（兩點）
    risk: str | None = None
    note: str = ""


def _at(pts, j):
    (i1, p1), (i2, p2) = pts
    return p1 + (p2 - p1) / (i2 - i1) * (j - i1)


def grade(ans: TlineAnswer, ref: dict, decision: int, hints: int = 0) -> Result:
    """decision：題目座標中決定日的位置（最後一根）。"""
    items: list[Item] = []
    major: list[str] = []
    add = lambda s, l, g, f, w: items.append(Item(s, l, g, f, w))   # noqa: E731
    S1, S2, S3, S4, S5 = TLINE_SECTIONS
    atr = ref["atr"]
    anchors = list(zip(ref["pivots"][:2], ref["pivot_prices"][:2]))
    # ① 選點：趨勢線的兩端是否落在兩個連接點附近
    if not ans.line:
        add(S1, "連接點", 0, 20, "沒有畫趨勢線")
    else:
        got, used = 0.0, set()
        for wi, wp in anchors:
            best, bk = 0.0, None
            for k, (i, p) in enumerate(ans.line):
                if k in used:
                    continue
                sc = 10.0 if abs(i - wi) <= 3 and abs(p - wp) <= 0.5 * atr else 5.0 if abs(i - wi) <= 6 and abs(p - wp) <= atr else 0.0
                if sc > best:
                    best, bk = sc, k
            if bk is not None:
                used.add(bk)
            got += best
        kind = "較高的低點" if ref["direction"] == DIRS[0] else "較低的高點"
        add(S1, "連接點", got, 20, f"參考趨勢線連接兩個{kind}：第 {anchors[0][0]} 根與第 {anchors[1][0]} 根（每點 ±3 根、±0.5 ATR 給 10 分）")
    # ② 決定日位置
    if not ans.line:
        add(S2, "決定日位置", 0, 20, "沒有畫趨勢線")
    else:
        v = _at(ans.line, decision)
        diff = abs(v - ref["line"])
        add(S2, "決定日位置", 20 if diff <= 0.5 * atr else 10 if diff <= atr else 0, 20,
            f"參考趨勢線延伸到決定日是 {ref['line']:.2f}，你的 {v:.2f}（差 {diff / atr:.1f} ATR）")
    # ③ 方向與狀態
    ok_dir = ans.direction == ref["direction"]
    add(S3, "方向", 6 if ok_dir else 0, 6, f"{'正確：' if ok_dir else '參考答案是：'}{ref['direction']}")
    if ans.direction and not ok_dir:
        major.append("reversed")
    ok_st = ans.status == ref["status"]
    add(S3, "狀態", 14 if ok_st else 0, 14, f"{'正確：' if ok_st else '參考答案是：'}{ref['status']}" +
        (f"（第 {ref['status_at']} 根收盤越過趨勢線 0.3 ATR）" if ref["status_at"] is not None else "（第二個連接點之後沒有收盤越過趨勢線 0.3 ATR）"))
    # ④ 通道線
    if not ans.chan:
        add(S4, "通道線", 0, 20, "沒有畫通道線")
    else:
        v = _at(ans.chan, decision)
        diff = abs(v - ref["chan"])
        add(S4, "通道線", 20 if diff <= 0.5 * atr else 10 if diff <= atr else 0, 20,
            f"參考通道線（和趨勢線平行、通過中間的轉折）在決定日是 {ref['chan']:.2f}，你的 {v:.2f}")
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
    return Result(items, list(dict.fromkeys(major)), hints, {}, TLINE_SECTIONS)
