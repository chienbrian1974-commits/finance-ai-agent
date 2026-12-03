"""產生題庫候選（只輸出代號、日期與分類）。用法：.venv/bin/python scripts/academy_build_cases.py [--lesson double|hs]

產出的題目 reviewed=False，要人工檢查後才會出現在考試。
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui  # noqa: E402
from core.academy import cases as cs, double, flag, hs, rect, tri, wedge  # noqa: E402
from core.academy.structure import prepare, zigzag  # noqa: E402
from core.instruments import load_master  # noqa: E402

SYMBOLS = ["TW:2330", "TW:2317", "TW:2454", "TW:2881", "TW:1301", "TW:2603", "TW:3008", "TW:2412", "TW:2882", "TW:1216", "TW:2308", "TW:2002",
           "TW:3711", "TW:2891", "TW:2382", "US:AAPL", "US:MSFT", "US:JPM", "US:KO", "US:XOM", "US:TSLA", "US:NVDA", "US:AMZN", "US:WMT", "US:PFE",
           "US:DIS", "US:INTC", "US:BA", "US:NKE", "US:CVX"]
# 頭肩比較少見，多用一些股票
MORE = ["TW:2303", "TW:2357", "TW:2395", "TW:2409", "TW:2474", "TW:2801", "TW:2886", "TW:1101", "TW:1303", "TW:2105", "TW:2207", "TW:2912",
        "TW:3034", "TW:3045", "TW:4904", "US:GOOGL", "US:META", "US:ORCL", "US:CSCO", "US:IBM", "US:MCD", "US:PG", "US:JNJ", "US:MRK",
        "US:HD", "US:GS", "US:CAT", "US:MMM", "US:T", "US:VZ"]
PER_SYMBOL = {"confirmed": 2, "failed": 2, "lookalike": 1, "forming": 1, "none": 1}
PER_SYMBOL_TRI = {"confirmed": 3, "failed": 2, "lookalike": 2, "forming": 1, "none": 1}   # 三種三角形共用，每檔多抽一些


def make(sym: str, rnd: random.Random, lesson: str) -> list[cs.Case]:
    m, code = sym.split(":")
    inst = load_master()[m][code]
    raw = ui.load_prices(inst, "5y").adjusted
    d = prepare(raw)
    day = lambda i: f"{d.index[i]:%Y-%m-%d}"   # noqa: E731
    pats = cs.LESSONS[lesson]
    mods = {cs.PATTERNS[p][0] for p in pats}
    got: dict[str, list[cs.Case]] = {k: [] for k in PER_SYMBOL}
    for mod in mods:
        for pat, pts in mod.candidates(d):
            first, last = pts[0], pts[-1]
            start = max(0, first.i - cs.BEFORE)
            if pat not in pats:
                continue
            final = cs.reference(d, pat, pts, min(len(d) - 1, last.i + 40))
            if not final.valid:
                kind, t = "lookalike", last.confirmed_at + 3
            elif final.status.startswith("已確認"):
                kind, t = ("confirmed", final.status_at + 2) if rnd.random() < 0.7 else ("forming", last.confirmed_at + 1)
            elif final.status == "已失效" and final.status_at is not None:
                kind, t = ("failed", final.status_at + 1) if rnd.random() < 0.7 else ("forming", last.confirmed_at + 1)
            else:
                continue
            if t + 30 >= len(d) or t - start > cs.MAX_BARS or t <= last.confirmed_at:
                continue
            ref = cs.reference(d, pat, pts, t)
            if kind == "forming" and ref.status != "形成中":
                continue
            short = pat.replace("double_", "").replace("_", "-")
            got[kind].append(cs.Case(f"{code}-{short}-{day(last.i)}", sym, pat, kind, day(start), day(t), tuple(day(p.i) for p in pts),
                                     ref.status, lesson=lesson, kinds="".join(p.kind for p in pts) if pat.startswith(("tri_", "wedge_", "rect")) else ""))
    # 沒有型態：最近 80 根內沒有任何型態候選（雙底頂與頭肩都沒有）的區段
    ends = [pts[-1].i for mod in (double, hs, tri, wedge, rect) for _, pts in mod.candidates(d)]
    # 旗形的細轉折候選到處都有；「沒有型態」只排除真正成立的旗形
    ends += [pts[-1].i for pat, pts in flag.candidates(d) if flag.reference(d, pts, min(len(d) - 1, pts[-1].i + 30), pat).valid]
    for t in rnd.sample(range(200, len(d) - 31), min(40, len(d) - 231)):
        if all(not (t - 80 <= e <= t) for e in ends) and len(zigzag(d.iloc[t - 160:t + 1])) >= 3:
            got["none"].append(cs.Case(f"{code}-{lesson}-none-{day(t)}", sym, "none", "none", day(t - 160), day(t), (), "沒有型態", lesson=lesson))
            break
    # 同一檔股票的題目不要重疊（相鄰的轉折組合常常是同一個型態，會變成重複的題目）
    out, used = [], []
    for k, n in (PER_SYMBOL_TRI if lesson in ("tri", "wedge", "flag", "rect") else PER_SYMBOL).items():
        rnd.shuffle(got[k])
        took = 0
        for c in got[k]:
            span = (c.pivots[0], c.pivots[-1]) if c.pivots else (c.start, c.decision)
            if took < n and all(span[1] < a or span[0] > b for a, b in used):
                out.append(c)
                used.append(span)
                took += 1
    return out


def main() -> None:
    lesson = sys.argv[sys.argv.index("--lesson") + 1] if "--lesson" in sys.argv else "double"
    rnd = random.Random(20261202)
    old = cs.load()
    keep = {c.id: c for c in old if c.lesson != lesson or c.reviewed}       # 其他課的題目、這一課已檢查的題目都保留
    new = []
    for s in SYMBOLS + (MORE if lesson in ("hs", "tri", "wedge", "flag", "rect") else []):
        try:
            new += make(s, rnd, lesson)
        except Exception as e:  # noqa: BLE001 - 一檔失敗就略過
            print("略過", s, type(e).__name__, e)
    merged = {**{c.id: c for c in new}, **keep}
    cs.save(sorted(merged.values(), key=lambda c: c.id))
    from collections import Counter
    print(len(merged), Counter((c.lesson, c.pattern, c.kind) for c in merged.values() if c.lesson == lesson))


if __name__ == "__main__":
    main()
