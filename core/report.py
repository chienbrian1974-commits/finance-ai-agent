"""綜合研究報告：七個部分，每一部分分成「已驗證事實／規則解讀／不確定」，可下載成 Markdown。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .ai.facts import Fact
from .analysis.technical import Section
from .bundle import Bundle
from .overview import MINUS

DISCLAIMER = "本報告由公開資料依固定規則整理，僅供學習與研究，不預測股價，也不構成投資建議。"


@dataclass
class Part:
    title: str
    facts: list[Fact] = field(default_factory=list)
    readings: list[tuple[str, str]] = field(default_factory=list)      # (解讀, 依據的資料)
    uncertain: list[str] = field(default_factory=list)
    links: list[tuple[str, str, str]] = field(default_factory=list)    # (標題, 網址, 說明)


def _from_sections(title: str, secs: list[Section], error: str | None, unavailable: list[str]) -> Part:
    p = Part(title)
    for s in secs:
        p.facts += list(s.facts.facts.values())
        src = "、".join(sorted({f.source for f in s.facts.facts.values()})) or "規則"
        as_of = max((f.as_of for f in s.facts.facts.values()), default="")
        p.readings += [(f"{s.title}：{line}", f"{src}（{as_of}）" if as_of else src) for line in s.reading]
        p.uncertain += [f"{s.title}：{x}" for x in s.possibilities]
        p.uncertain += [f"{m}：目前無法取得" for m in s.facts.missing]
    if error:
        p.uncertain.append(f"整個面向無法取得：{error}")
    p.uncertain += [f"無法取得：{u}" for u in unavailable]
    return p


def build(b: Bundle) -> list[Part]:
    def part(title, key):
        rep = getattr(b, key)
        return _from_sections(title, b.sections(key), b.errors.get(key), list(getattr(rep, "unavailable", []) or []))

    parts = [part("1. 公司概況", "company"), part("2. 技術面", "tech"), part("3. 財報與評價", "fund"), part("4. 法人與持股", "own")]

    news = Part("5. 新聞與產業")
    for c in [c for c in b.news if c.direct][:6]:
        when = f"{c.time:%Y-%m-%d}" if c.time else "時間不明"
        news.links.append((c.title, c.url, f"{when}・{c.source}・{c.topic.name}"))
    topics = {c.topic.name: c.topic for c in b.news if c.direct and c.topic.name != "其他"}
    news.uncertain += [f"「{n}」類新聞（一般性說明）：可能的正面 — {t.up}；可能的負面 — {t.down}" for n, t in list(topics.items())[:3]]
    news.uncertain.append("標題未經查證，也無法確定和股價漲跌的因果關係。")
    if b.errors.get("news"):
        news.uncertain.append(f"新聞無法取得：{b.errors['news']}")
    parts.append(news)

    risk = Part("6. 風險")
    for f in b.overview.facets:
        risk.readings += [(f"{f.name}：{s.text}", f"資料日期 {s.as_of}" if s.as_of else f.name) for s in f.of(MINUS)]
        if f.error:
            risk.uncertain.append(f"{f.name}{'' if f.tone == '不適用' else '無法取得'}：{f.error}（少了這個面向，判斷要更保守）")
    if not risk.readings:
        risk.readings.append(("自動規則沒有觸發要留意的訊號；不代表沒有風險。", "固定規則"))
    risk.uncertain += ["沒有納入：公司尚未公布的消息、產業政策、匯率、訴訟與黑天鵝事件。", "規則只看過去的資料，情況改變時會落後。"]
    parts.append(risk)

    obs = Part("7. 觀察重點")
    obs.readings += [(t.replace("**", "").replace("💡 ", ""), "第 2～6 部分的訊號") for t in b.overview.story]
    if b.tech is not None:
        for fid in ("tech.levels.support", "tech.levels.resistance", "tech.ma.sma20", "tech.ma.sma60"):
            f = b.tech.facts.get(fid)
            if f:
                obs.facts.append(f)
        obs.uncertain.append("支撐、壓力與均線是觀察價位，不是目標價，也不是停損價。")
    obs.uncertain += [f.ask for f in b.overview.facets if f.ask and not f.error]
    parts.append(obs)
    return parts


def _cell(s: str) -> str:
    return str(s).replace("|", "／").replace("\n", " ")


def to_markdown(b: Bundle, parts: list[Part], ai=None, my_note: str = "") -> str:
    out = [f"# {b.subject} 綜合研究報告", "", f"製作時間：{b.overview.made_at:%Y-%m-%d %H:%M} UTC", "", f"> {DISCLAIMER}", ""]
    for p in parts:
        out += [f"## {p.title}", ""]
        if p.facts:
            out += ["### ✅ 已驗證事實", "", "| 項目 | 數值 | 資料日期 | 來源 |", "|---|---|---|---|"]
            out += [f"| {_cell(f.label)} | {_cell(f.display())} | {_cell(f.as_of)} | {_cell(f.source)} |" for f in p.facts] + [""]
        if p.links:
            out += ["### 📰 新聞（原始連結）", ""] + [f"- [{_cell(t).replace('[', '〔').replace(']', '〕')}](<{u}>)（{_cell(d)}）" for t, u, d in p.links] + [""]
        if p.readings:
            out += ["### 📐 規則解讀（依固定規則，不是預測）", ""] + [f"- {t}　〔依據：{src}〕" for t, src in p.readings] + [""]
        if p.uncertain:
            out += ["### ❓ 不確定／需要自己判斷", ""] + [f"- {u}" for u in p.uncertain] + [""]
    if ai is not None and ai.status == "ok":
        out += ["## 🤖 AI 解讀（已通過數字查核，仍可能出錯）", "", ai.explanation, ""]
        out += [f"- {p.get('scenario', '')}：{p.get('what_to_watch', '')}" for p in ai.possibilities] + [""]
    if my_note.strip():
        out += ["## ✍️ 我的看法", "", my_note.strip(), ""]
    return "\n".join(out)
