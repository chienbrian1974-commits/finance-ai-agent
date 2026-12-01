"""把個股總覽畫成一張可下載的 PNG。伺服器沒有中文字型時丟出 FontMissing，不產生缺字的圖。"""
from __future__ import annotations

import io
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from .overview import MINUS, NOTE, PLUS, Overview

# (路徑, ttc 內的字型編號)：macOS 與 Linux（packages.txt 安裝的 fonts-noto-cjk，編號 3 是繁體中文）
FONTS = (("/System/Library/Fonts/STHeiti Medium.ttc", 0), ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 3),
         ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 3), ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 3))
W, PAD = 1200, 48
INK, SUB, BG, CARD = "#1f1f1d", "#6b6a66", "#f6f5f1", "#ffffff"
COLOR = {PLUS: "#2a78d6", MINUS: "#eb6834", NOTE: "#8a8984"}       # 支持／留意用藍橘，避免和紅漲綠跌混淆
LABEL = {PLUS: "支持", MINUS: "留意", NOTE: "參考"}


class FontMissing(RuntimeError):
    pass


def font_file() -> tuple[str, int] | None:
    return next(((p, i) for p, i in FONTS if Path(p).exists()), None)


def _font(size: int) -> ImageFont.FreeTypeFont:
    f = font_file()
    if f is None:
        raise FontMissing("伺服器沒有中文字型")
    return ImageFont.truetype(f[0], size, index=f[1])


_EMOJI = re.compile(r"[\U0001F000-\U0001FAFF☀-➿️]")


def plain(s: str) -> str:
    return _EMOJI.sub("", s.replace("**", "")).strip()


_TOKEN = re.compile(r"（\d{4}-\d{2}(?:-\d{2})?）|[A-Za-z0-9.,%+\-']+[，。、）？！：]?|.[，。、）？！：]?|\n")


def wrap(text: str, font, width: int) -> list[str]:
    """依寬度斷行；英數字、日期不從中間切開，標點不放在行首。"""
    lines, cur = [], ""
    for tok in _TOKEN.findall(text):
        for part in ([tok] if font.getlength(tok) <= width else list(tok)):
            if part == "\n" or (cur and font.getlength(cur + part) > width):
                lines.append(cur.rstrip())
                cur = "" if part == "\n" else part.lstrip()
            else:
                cur += part
    return lines + [cur] if cur or not lines else lines


def render_png(ov: Overview, price: str = "", change: float | None = None, price_note: str = "", my_note: str = "") -> bytes:
    big, h2, body, small = _font(44), _font(28), _font(22), _font(18)
    # 先在很高的畫布上畫，最後依內容裁切
    img = Image.new("RGB", (W, 6000), BG)
    d = ImageDraw.Draw(img)
    i, y = ov.instrument, PAD
    d.text((PAD, y), f"{i.code} {i.company_name}"[:34], font=big, fill=INK)
    y += 62
    if price:
        d.text((PAD, y), price, font=h2, fill=INK)
        if change is not None:
            up, down = ("#0b8f4d", "#d9363e") if i.market == "US" else ("#d9363e", "#0b8f4d")     # 美股綠漲紅跌，台股紅漲綠跌
            c = up if change > 0 else down if change < 0 else SUB
            d.text((PAD + h2.getlength(price) + 24, y), f"{change:+.2f}%", font=h2, fill=c)
        y += 42
    d.text((PAD, y), f"個股綜合體檢圖　{price_note}　製作：{ov.made_at.astimezone(ZoneInfo('Asia/Taipei')):%Y-%m-%d %H:%M} 台北時間", font=small, fill=SUB)
    y += 44

    # 一眼看懂：每個面向一條「支持 ■ 留意 ■ 參考 ■」
    top = y
    y += 22
    rows = len(ov.facets)
    d.rounded_rectangle((PAD, top, W - PAD, top + 34 + rows * 46 + 44), 16, fill=CARD)
    for f in ov.facets:
        d.text((PAD + 24, y), f.name, font=body, fill=INK)
        x = PAD + 190
        for kind in (PLUS, MINUS, NOTE):
            for _ in f.of(kind):
                d.rounded_rectangle((x, y + 2, x + 46, y + 28), 5, fill=COLOR[kind])
                x += 52
        d.text((W - PAD - 24, y), f.tone, font=body, fill=INK, anchor="ra")
        y += 46
    x = PAD + 190
    for kind in (PLUS, MINUS, NOTE):
        d.rounded_rectangle((x, y + 4, x + 18, y + 22), 4, fill=COLOR[kind])
        d.text((x + 26, y + 2), {PLUS: "支持的訊號", MINUS: "要留意的訊號", NOTE: "參考資訊"}[kind], font=small, fill=SUB)
        x += 190
    y = top + 34 + rows * 46 + 44 + 24

    # 各面向明細：兩欄
    col_w = (W - PAD * 2 - 24) // 2
    ys = [y, y]
    for f in ov.facets:
        k = 0 if ys[0] <= ys[1] else 1
        x0, y0 = PAD + k * (col_w + 24), ys[k]
        lines: list[tuple[str, str, str]] = []
        if f.error:
            lines.append(("", f.error if f.tone == "不適用" else f"無法取得：{f.error}", SUB))
        order = {PLUS: 0, MINUS: 1, NOTE: 2}
        for s in sorted(f.signals, key=lambda s: order[s.kind]):
            lines.append((s.kind, plain(s.text) + (f"（{s.as_of}）" if s.as_of else ""), INK))
        wrapped = [(kind, wrap(t, body, col_w - 112), c) for kind, t, c in lines]
        h = 66 + sum(len(ls) * 30 + 8 for _, ls, _ in wrapped) + 12
        d.rounded_rectangle((x0, y0, x0 + col_w, y0 + h), 16, fill=CARD)
        d.text((x0 + 22, y0 + 18), f.name, font=h2, fill=INK)
        d.text((x0 + col_w - 22, y0 + 24), f.tone, font=small, fill=SUB, anchor="ra")
        yy = y0 + 66
        for kind, ls, c in wrapped:
            if kind:
                d.rounded_rectangle((x0 + 20, yy + 2, x0 + 72, yy + 28), 6, fill=COLOR[kind])
                d.text((x0 + 46, yy + 15), LABEL[kind], font=small, fill="white", anchor="mm")
            for ln in ls:
                d.text((x0 + (84 if kind else 22), yy), ln, font=body, fill=c)
                yy += 30
            yy += 8
        ys[k] = y0 + h + 24
    y = max(ys)

    blocks = [("放在一起看", [plain(t) for t in ov.story])]
    if my_note.strip():
        blocks.append(("我的看法（自己填寫）", [plain(my_note.strip())[:400]]))
    for title, texts in blocks:
        ls = [ln for t in texts for ln in wrap(t, body, W - PAD * 2 - 44)]
        h = 66 + len(ls) * 32 + 14
        d.rounded_rectangle((PAD, y, W - PAD, y + h), 16, fill=CARD)
        d.text((PAD + 22, y + 18), title, font=h2, fill=INK)
        for n, ln in enumerate(ls):
            d.text((PAD + 22, y + 66 + n * 32), ln, font=body, fill=INK)
        y += h + 24
    foot = ("訊號依固定規則由公開資料產生，只描述現況、不預測股價，也不是買賣建議；各面向重要性不同，不能直接比數量。"
            "資料來源：證交所、櫃買中心、集保、FinMind、SEC、FINRA、Yahoo Finance、Google 新聞（依面向不同）。")
    for ln in wrap(foot, small, W - PAD * 2):
        d.text((PAD, y), ln, font=small, fill=SUB)
        y += 26
    buf = io.BytesIO()
    img.crop((0, 0, W, y + PAD - 16)).save(buf, "PNG", optimize=True)
    return buf.getvalue()
