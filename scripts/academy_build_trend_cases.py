"""產生階段 2.1 趨勢題（只輸出代號、日期與答案）。用法：.venv/bin/python scripts/academy_build_trend_cases.py

每檔股票隨機抽決定日，依規則算出趨勢狀態；各狀態盡量平均。產出的題目 reviewed=False，人工檢查後才會出題。
"""
from __future__ import annotations

import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui  # noqa: E402
from core.academy import cases as cs, trend  # noqa: E402
from core.academy.structure import prepare  # noqa: E402
from core.instruments import load_master  # noqa: E402
from scripts.academy_build_cases import MORE, SYMBOLS  # noqa: E402

PER_STATE = {"上升趨勢": 1, "下降趨勢": 1, "盤整": 1, "上升趨勢被破壞": 1, "下降趨勢被破壞": 1}
WINDOW = 160


def make(sym: str, rnd: random.Random) -> list[cs.Case]:
    m, code = sym.split(":")
    d = prepare(ui.load_prices(load_master()[m][code], "5y").adjusted)
    day = lambda i: f"{d.index[i]:%Y-%m-%d}"   # noqa: E731
    got: dict[str, list[cs.Case]] = {k: [] for k in PER_STATE}
    used: list[tuple[int, int]] = []
    for t in rnd.sample(range(WINDOW + 60, len(d) - 31), min(80, len(d) - WINDOW - 91)):
        r = trend.reference(d, t)
        if r is None or len(got[r.state]) >= PER_STATE[r.state] or t - r.pivots[0] > WINDOW - 20:
            continue
        if r.state == "盤整":                                        # 盤整：決定日收盤要還在四個轉折的範圍內（已經跑出去的是突破，屬於 2.3）
            c, at = float(d["Close"].iloc[t]), float(d["ATR"].iloc[t])
            if not min(r.pivot_prices) - 0.3 * at <= c <= max(r.pivot_prices) + 0.3 * at:
                continue
        if any(not (t < a or t - WINDOW > b) for a, b in used):      # 同一檔不要重疊
            continue
        used.append((t - WINDOW, t))
        kind = {v: k for k, v in cs.TREND_KINDS.items()}[r.state]
        got[r.state].append(cs.Case(f"{code}-trend-{day(t)}", sym, "trend", kind, day(t - WINDOW), day(t),
                                    tuple(day(i) for i in r.pivots), r.state, lesson="trend", kinds=r.kinds))
    return [c for v in got.values() for c in v]


def main() -> None:
    rnd = random.Random(20261203)
    old = cs.load()
    keep = {c.id: c for c in old if c.lesson != "trend" or c.reviewed}
    new = []
    for s in SYMBOLS + MORE:
        try:
            new += make(s, rnd)
        except Exception as e:  # noqa: BLE001
            print("略過", s, type(e).__name__, e)
    merged = {**{c.id: c for c in new}, **keep}
    cs.save(sorted(merged.values(), key=lambda c: c.id))
    print(Counter(c.status for c in merged.values() if c.lesson == "trend"))


if __name__ == "__main__":
    main()
