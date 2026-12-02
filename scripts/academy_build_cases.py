"""產生雙底／雙頂題庫候選（只輸出代號、日期與分類）。用法：.venv/bin/python scripts/academy_build_cases.py

產出的題目 reviewed=False，要人工檢查後才會出現在考試。
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui  # noqa: E402
from core.academy import cases as cs, double  # noqa: E402
from core.academy.structure import prepare, zigzag  # noqa: E402
from core.instruments import load_master  # noqa: E402

SYMBOLS = ["TW:2330", "TW:2317", "TW:2454", "TW:2881", "TW:1301", "TW:2603", "TW:3008", "TW:2412", "TW:2882", "TW:1216", "TW:2308", "TW:2002",
           "TW:3711", "TW:2891", "TW:2382", "US:AAPL", "US:MSFT", "US:JPM", "US:KO", "US:XOM", "US:TSLA", "US:NVDA", "US:AMZN", "US:WMT", "US:PFE",
           "US:DIS", "US:INTC", "US:BA", "US:NKE", "US:CVX"]
PER_SYMBOL = {"confirmed": 2, "failed": 2, "lookalike": 1, "forming": 1, "none": 1}


def make(sym: str, rnd: random.Random) -> list[cs.Case]:
    m, code = sym.split(":")
    inst = load_master()[m][code]
    raw = ui.load_prices(inst, "5y").adjusted
    d = prepare(raw)
    day = lambda i: f"{d.index[i]:%Y-%m-%d}"   # noqa: E731
    got: dict[str, list[cs.Case]] = {k: [] for k in PER_SYMBOL}
    for pat, p3 in double.candidates(d):
        a, _, c = p3
        start = max(0, a.i - cs.BEFORE)
        bottom = pat == "double_bottom"
        final = double.reference(d, p3, min(len(d) - 1, c.i + 40), bottom)
        if not final.valid:
            kind, t = "lookalike", c.confirmed_at + 3
        elif final.status.startswith("已確認"):
            kind, t = ("confirmed", final.status_at + 2) if rnd.random() < 0.7 else ("forming", c.confirmed_at + 1)
        elif final.status == "已失效" and final.status_at is not None:
            kind, t = ("failed", final.status_at + 1) if rnd.random() < 0.7 else ("forming", c.confirmed_at + 1)
        else:
            continue
        if t + 30 >= len(d) or t - start > cs.MAX_BARS or t <= c.confirmed_at:
            continue
        ref = double.reference(d, p3, t, bottom)
        if kind == "forming" and ref.status != "形成中":
            continue
        got[kind].append(cs.Case(f"{code}-{pat[7:]}-{day(c.i)}", sym, pat, kind, day(start), day(t), (day(a.i), day(p3[1].i), day(c.i)), ref.status))
    # 沒有型態：最近 80 根內沒有任何候選的區段
    piv_end = [p3[2].i for _, p3 in double.candidates(d)]
    for t in rnd.sample(range(200, len(d) - 31), min(40, len(d) - 231)):
        if all(not (t - 80 <= e <= t) for e in piv_end) and len(zigzag(d.iloc[t - 160:t + 1])) >= 3:
            got["none"].append(cs.Case(f"{code}-none-{day(t)}", sym, "none", "none", day(t - 160), day(t), (), "沒有型態"))
            break
    out = []
    for k, n in PER_SYMBOL.items():
        rnd.shuffle(got[k])
        out += got[k][:n]
    return out


def main() -> None:
    rnd = random.Random(20261202)
    old = {c.id: c for c in cs.load()}
    new = []
    for s in SYMBOLS:
        try:
            new += make(s, rnd)
        except Exception as e:  # noqa: BLE001 - 一檔失敗就略過
            print("略過", s, type(e).__name__, e)
    merged = {**{c.id: c for c in new}, **{i: c for i, c in old.items() if c.reviewed}}   # 已檢查的保留
    cs.save(sorted(merged.values(), key=lambda c: c.id))
    from collections import Counter
    print(len(merged), Counter((c.pattern, c.kind) for c in merged.values()))


if __name__ == "__main__":
    main()
