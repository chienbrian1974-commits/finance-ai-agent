"""階段 2.2 趨勢線題、2.4 量價題：沿用 2.1 已人工檢查過的「有趨勢」的圖（同樣的轉折），改問趨勢線與通道（tline）或量價關係（vol）。

用法加上 --lesson vol 產生量價題。

用法：.venv/bin/python scripts/academy_build_tline_cases.py
"""
from __future__ import annotations

import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui  # noqa: E402
from core.academy import cases as cs, tline, vol  # noqa: E402
from core.academy.structure import prepare  # noqa: E402
from core.instruments import load_master  # noqa: E402


VOL_KIND = {v: k for k, v in cs.VOL_KINDS.items()}


def main() -> None:
    lesson = sys.argv[sys.argv.index("--lesson") + 1] if "--lesson" in sys.argv else "tline"
    old = cs.load()
    keep = [c for c in old if c.lesson != lesson]
    new = []
    for c in old:
        if c.lesson != "trend" or not c.reviewed or c.kind == "range":
            continue
        m, code = c.symbol.split(":")
        d = prepare(ui.load_prices(load_master()[m][code], "5y").adjusted)
        t = [i for i, x in enumerate(d.index) if f"{x:%Y-%m-%d}" == c.decision][0]
        if lesson == "vol":
            r = vol.reference(d, t)
            if r is None:
                continue
            new.append(replace(c, id=c.id.replace("-trend-", "-vol-"), pattern="vol", kind=VOL_KIND[r.state], status=r.state, lesson="vol",
                               note="沿用 2.1 已人工檢查的圖（2026-12-03）"))
            continue
        r = tline.reference(d, t)
        if r is None:
            continue
        kind = "line_ok" if r.status == tline.STATUSES[0] else "line_broken"
        new.append(replace(c, id=c.id.replace("-trend-", "-tline-"), pattern="tline", kind=kind, status=r.status, lesson="tline",
                           note="沿用 2.1 已人工檢查的圖（2026-12-03）"))
    cs.save(sorted(keep + new, key=lambda c: c.id))
    print(Counter(c.kind for c in new))


if __name__ == "__main__":
    main()
