"""產生階段 2.3 支撐壓力區題（只輸出代號、日期與答案）。用法：.venv/bin/python scripts/academy_build_zone_cases.py"""
from __future__ import annotations

import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui  # noqa: E402
from core.academy import cases as cs, zone  # noqa: E402
from core.academy.structure import prepare  # noqa: E402
from core.instruments import load_master  # noqa: E402
from scripts.academy_build_cases import MORE, SYMBOLS  # noqa: E402

PER_KIND = {"support": 1, "resistance": 1, "flip_support": 1, "flip_resistance": 1}
WINDOW, NEAR_ATR = 170, 4.0


def make(sym: str, rnd: random.Random) -> list[cs.Case]:
    m, code = sym.split(":")
    d = prepare(ui.load_prices(load_master()[m][code], "5y").adjusted)
    day = lambda i: f"{d.index[i]:%Y-%m-%d}"   # noqa: E731
    got: dict[str, list[cs.Case]] = {k: [] for k in PER_KIND}
    used: list[int] = []
    for t in rnd.sample(range(WINDOW + 60, len(d) - 31), min(120, len(d) - WINDOW - 91)):
        r = zone.reference(d, t)
        if r is None or any(abs(t - u) < WINDOW for u in used):
            continue
        c, at = float(d["Close"].iloc[t]), r.atr
        if min(abs(c - r.upper), abs(c - r.lower)) > NEAR_ATR * at:          # 區域離現在太遠，沒有參考意義
            continue
        kind = ("flip_" if r.flip else "") + ("support" if r.role == "支撐" else "resistance")
        if len(got[kind]) >= PER_KIND[kind]:
            continue
        used.append(t)
        got[kind].append(cs.Case(f"{code}-zone-{day(t)}", sym, "zone", kind, day(t - WINDOW), day(t),
                                 tuple(day(i) for i, _, _ in r.members), f"{r.role}／{r.touches} 次", lesson="zone",
                                 kinds="".join(x for _, _, x in r.members)))
    return [c for v in got.values() for c in v]


def main() -> None:
    rnd = random.Random(20261203)
    old = cs.load()
    keep = {c.id: c for c in old if c.lesson != "zone" or c.reviewed}
    new = []
    for s in SYMBOLS + MORE:
        try:
            new += make(s, rnd)
        except Exception as e:  # noqa: BLE001
            print("略過", s, type(e).__name__, e)
    merged = {**{c.id: c for c in new}, **keep}
    cs.save(sorted(merged.values(), key=lambda c: c.id))
    print(Counter(c.kind for c in merged.values() if c.lesson == "zone"))


if __name__ == "__main__":
    main()
