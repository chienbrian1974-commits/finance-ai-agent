"""產生階段 2.5 多週期題（只輸出代號、日期與答案）。用法：.venv/bin/python scripts/academy_build_mtf_cases.py"""
from __future__ import annotations

import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui  # noqa: E402
from core.academy import cases as cs, mtf  # noqa: E402
from core.academy.structure import prepare  # noqa: E402
from core.instruments import load_master  # noqa: E402
from scripts.academy_build_cases import MORE, SYMBOLS  # noqa: E402

PER_KIND = {"mtf_aligned": 1, "mtf_conflict": 1, "mtf_mixed": 1}
REL_KIND = {"一致": "mtf_aligned", "衝突": "mtf_conflict", "至少一方盤整": "mtf_mixed"}
WINDOW = 160


def make(sym: str, rnd: random.Random) -> list[cs.Case]:
    m, code = sym.split(":")
    d = prepare(ui.load_prices(load_master()[m][code], "5y").adjusted)
    day = lambda i: f"{d.index[i]:%Y-%m-%d}"   # noqa: E731
    got: dict[str, list[cs.Case]] = {k: [] for k in PER_KIND}
    used: list[int] = []
    lo = 520                                   # 至少兩年的週線
    for t in rnd.sample(range(lo, len(d) - 31), min(60, max(0, len(d) - 31 - lo))):
        if any(abs(t - u) < WINDOW for u in used):
            continue
        r = mtf.reference(d, t)
        if r is None or t - r.day_pivots[0] > WINDOW - 20:
            continue
        kind = REL_KIND[r.rel]
        if len(got[kind]) >= PER_KIND[kind]:
            continue
        used.append(t)
        got[kind].append(cs.Case(f"{code}-mtf-{day(t)}", sym, "mtf", kind, day(t - WINDOW), day(t), tuple(day(i) for i in r.day_pivots),
                                 f"週{r.week}／日{r.day}", lesson="mtf", kinds=r.day_kinds))
    return [c for v in got.values() for c in v]


def main() -> None:
    rnd = random.Random(20261204)
    old = cs.load()
    keep = {c.id: c for c in old if c.lesson != "mtf" or c.reviewed}
    new = []
    for s in SYMBOLS + MORE:
        try:
            new += make(s, rnd)
        except Exception as e:  # noqa: BLE001
            print("略過", s, type(e).__name__, e)
    merged = {**{c.id: c for c in new}, **keep}
    cs.save(sorted(merged.values(), key=lambda c: c.id))
    print(Counter(c.kind for c in merged.values() if c.lesson == "mtf"), Counter(c.status for c in merged.values() if c.lesson == "mtf"))


if __name__ == "__main__":
    main()
