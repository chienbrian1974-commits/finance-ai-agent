"""把一檔股票所有面向的資料收集在一起（共用快取），給教學、測驗、綜合報告與 AI 問答使用。"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import news_intel, overview
from .ai.facts import Fact, FactSheet
from .analysis import company, fundamental, ownership, technical
from .analysis.common import SectionReport
from .analysis.technical import Section, TechnicalReport
from .instruments import Instrument
from .net import ProviderError, log, memo

NAMES = {"company": "公司概況", "tech": "技術面", "fund": "財報與評價", "own": "法人與持股", "news": "新聞"}


@dataclass
class Bundle:
    instrument: Instrument
    overview: overview.Overview
    company: SectionReport | None = None
    tech: TechnicalReport | None = None
    fund: SectionReport | None = None
    own: SectionReport | None = None
    news: list = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)      # 面向 → 無法取得的原因

    @property
    def subject(self) -> str:
        return f"{self.instrument.code} {self.instrument.company_name}"

    def sections(self, part: str) -> list[Section]:
        rep = getattr(self, part)
        return rep.sections if rep is not None else []

    def facts(self) -> FactSheet:
        """全部已驗證事實。新聞只放標題，而且標成「外部文字」，不當作數字依據。"""
        fs = FactSheet(self.subject)
        for part in ("company", "tech", "fund", "own"):
            rep = getattr(self, part)
            if rep is not None:
                fs.merge(FactSheet(self.subject, dict(rep.facts.facts), list(rep.facts.missing)))
                fs.missing += [u for u in getattr(rep, "unavailable", []) if u not in fs.missing]
        for n, c in enumerate([c for c in self.news if c.direct][:6], 1):
            fs.add(Fact(f"news.{n}", "新聞標題（外部文字，未經查證）", f"{c.title}", "", f"{c.time:%Y-%m-%d}" if c.time else "", c.source))
        for f in self.overview.facets:
            if f.name == "大盤環境":
                for n, s in enumerate(f.signals, 1):
                    fs.add(Fact(f"market.{n}", "大盤位置", s.text, "", s.as_of, "大盤指數"))
        fs.missing += [f"{NAMES[k]}：{v}" for k, v in self.errors.items()]
        return fs


def tech_report(inst: Instrument) -> TechnicalReport:
    return memo(("tutor.report", inst.symbol), 900, lambda: technical.analyze(inst))


def company_report(inst: Instrument) -> SectionReport:
    return memo(("deep", "company", inst.symbol), 1800, lambda: company.analyze(inst))


def deep_report(kind: str, inst: Instrument) -> SectionReport:
    fn = {"fund": fundamental.analyze, "own": ownership.analyze}[kind]
    return memo(("deep", kind, inst.symbol), 1800, lambda: fn(inst))


def load(inst: Instrument) -> Bundle:
    b = Bundle(inst, overview.load(inst))     # 總覽會平行抓好大部分資料，下面多半直接用快取
    jobs = {"company": lambda: company_report(inst), "tech": lambda: tech_report(inst),
            "fund": lambda: deep_report("fund", inst), "own": lambda: deep_report("own", inst),
            "news": lambda: news_intel.stock_news(inst)}
    for name, fn in jobs.items():
        try:
            setattr(b, name, fn())
        except ProviderError as e:
            b.errors[name] = e.reason
        except Exception as e:  # noqa: BLE001 - 一個面向失敗不影響其他面向
            log.exception("%s %s 失敗", inst.symbol, name)
            b.errors[name] = f"資料格式異常（{type(e).__name__}）"
    return b
