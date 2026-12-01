"""新聞整理：來源、時間、摘要、分類、相關產業與股票，以及「一般性思考方向」。

- 標題、連結、摘要都來自原始來源，不改寫、不編造；來源沒有摘要就照實說明。
- 正面／負面／短期／長期影響是「依新聞類型」的一般性提示，不是對這則新聞的判讀，畫面會明確標示。
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import feedparser

from .instruments import Instrument, load_master
from .net import ProviderError, http_get, log, memo
from .providers.registry import news_provider


@dataclass(frozen=True)
class Topic:
    name: str
    words: tuple[str, ...]
    up: str
    down: str
    short: str
    long: str


TOPICS = (
    Topic("財報與營收", ("財報", "營收", "eps", "獲利", "毛利", "earnings", "revenue", "profit", "guidance", "quarter", "results"),
          "優於市場預期時，可能提高對未來獲利的預估", "不如預期，或公司下修展望時，可能調降評價",
          "公布前後波動通常變大", "連續幾季的趨勢，比單一季的數字重要"),
    Topic("利率與央行", ("fed", "fomc", "升息", "降息", "利率", "央行", "interest rate", "rate cut", "rate hike", "monetary", "discount rate"),
          "利率下降有利於評價較高的成長股與負債多的公司", "利率上升會提高資金成本、壓低評價",
          "市場常在會議前後提前反應", "影響融資成本、消費與企業投資意願"),
    Topic("通膨與景氣", ("cpi", "ppi", "gdp", "通膨", "景氣", "就業", "inflation", "payroll", "recession", "consumer prices", "personal income", "corporate profits"),
          "景氣成長或通膨降溫時，企業環境較佳", "景氣轉弱或通膨升高，會影響需求與利率",
          "數據公布當天可能出現明顯波動", "要看連續數個月的趨勢，單月數字常會修正"),
    Topic("關稅與地緣政治", ("關稅", "制裁", "出口管制", "戰爭", "選舉", "大選", "tariff", "sanction", "export control", "war ", "congress", "election"),
          "限制放寬或轉單時，部分公司可能受惠", "成本上升、出貨受限或供應鏈重組",
          "消息反覆，短線情緒影響大", "可能改變產能布局與客戶結構"),
    Topic("AI 與半導體", ("ai ", "人工智慧", "輝達", "伺服器", "晶片", "半導體", "先進製程", "cowos", "chip", "nvidia", "semiconductor", "data center"),
          "需求成長時，供應鏈訂單可能增加", "投資過熱或需求不如預期時，庫存與評價會修正",
          "容易受龍頭公司消息牽動", "取決於資本支出能否轉成實際獲利"),
    Topic("投資與擴產", ("擴產", "建廠", "投資", "資本支出", "併購", "收購", "acquire", "acquisition", "merger", "capex", "invest"),
          "可能帶來未來的產能、技術或市場", "短期增加支出與折舊，整合也可能不順",
          "市場會先評估價格與資金來源", "效益通常要數季到數年才看得到"),
    Topic("訴訟與監管", ("訴訟", "罰款", "調查", "違反", "裁罰", "lawsuit", "probe", "antitrust", "investigation", "fine ", "sec charges"),
          "爭議落幕後，不確定性降低", "可能有罰款、限制業務或商譽損失",
          "消息初期常有過度反應", "結果可能要數年，影響程度差異很大"),
    Topic("法人動向與評等", ("外資", "投信", "買超", "賣超", "目標價", "評等", "升評", "降評", "upgrade", "downgrade", "price target", "analyst"),
          "短期可能吸引資金關注", "評等可能落後股價，也可能互相矛盾",
          "影響多半只有幾天", "最終仍取決於公司獲利"),
    Topic("股利與庫藏股", ("股利", "配息", "除息", "庫藏股", "dividend", "buyback", "repurchase"),
          "反映現金充裕或對公司有信心", "大量發放也可能排擠投資",
          "除息日股價會扣除股利", "要看獲利與現金流能否支撐"),
)
OTHER = Topic("其他", (), "要看內容與公司營運的關聯", "要看內容與公司營運的關聯", "先確認消息來源是否可靠", "觀察是否影響營收、成本或競爭力")
INDUSTRY_WORDS = {"半導體": ("半導體", "晶片", "晶圓", "chip", "semiconductor", "foundry"), "AI／伺服器": ("ai ", "人工智慧", "伺服器", "data center"),
                  "金融": ("銀行", "金控", "保險", "bank", "insur"), "電動車／汽車": ("電動車", "汽車", "ev ", "auto", "tesla"),
                  "航運": ("航運", "貨櫃", "shipping"), "能源": ("石油", "油價", "能源", "oil", "energy"), "生技醫療": ("生技", "藥", "drug", "fda", "pharma"),
                  "消費電子": ("iphone", "手機", "筆電", "smartphone", "apple"), "軟體／網路": ("軟體", "雲端", "software", "cloud", "app ")}
COMMON_FIRST = {"Home", "General", "American", "United", "International", "Bank", "First", "National", "Advanced", "Applied",
                "Texas", "Global", "New", "Capital", "Union", "Wells", "Morgan", "Johnson", "Thermo", "Palo", "Analog", "Lam"}
# 使用者論壇貼文不是新聞
FORUM = re.compile(r"股市爆料同學會|爆料同學會|PTT|Dcard")


@dataclass
class NewsCard:
    title: str
    url: str
    time: datetime | None
    source: str
    summary: str                    # 來源提供的摘要；沒有就是空字串
    topic: Topic
    industries: list[str]
    stocks: list[str]
    direct: bool                    # 標題直接提到這家公司
    also: list[str] = field(default_factory=list)   # 其他報導同一件事的來源


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()


def safe_url(u: str) -> str:
    p = urlparse(u or "")
    return u if p.scheme in ("http", "https") and p.netloc else ""


def hit(word: str, text: str) -> bool:
    """中文用包含比對；英文用整字比對（避免 fed 命中 offered、ai 命中 Hyundai）。"""
    w = word.strip()
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?:s|es)?(?![a-z0-9])", text)) if w.isascii() else w in text


def classify(text: str) -> Topic:
    t = text.lower()
    score = {x.name: sum(hit(w, t) for w in x.words) for x in TOPICS}
    best = max(TOPICS, key=lambda x: score[x.name])
    return best if score[best.name] else OTHER


def industries(text: str) -> list[str]:
    t = text.lower()
    return [k for k, ws in INDUSTRY_WORDS.items() if any(hit(w, t) for w in ws)]


def related(text: str, inst: Instrument) -> list[str]:
    """文字中明確出現的上市公司（名稱至少 3 個字，避免「大同」「中華」這類常用詞誤判），以及 (2330)、(NASDAQ: AAPL) 這種代號。"""
    m, out = load_master(), []
    for i in m["TW"].values():
        if i.asset_type == "stock" and len(i.company_name) >= 3 and i.company_name in text:
            out.append(i.label)
    for c in re.findall(r"[（(](\d{4})[)）]", text):
        if c in m["TW"]:
            out.append(m["TW"][c].label)
    for c in re.findall(r"\((?:NASDAQ|NYSE|Nasdaq)?:?\s*([A-Z]{2,5})\)", text):
        if c in m["US"]:
            out.append(f"{c} {m['US'][c].company_name}")
    return [x for x in dict.fromkeys(out) if x != inst.label][:6]


def _key(title: str) -> str:
    t = re.sub(r"\s*[-–|｜]\s*[^-–|｜]{1,20}$", "", title)      # 去掉結尾的「 - 媒體名稱」
    return re.sub(r"[^\w]", "", t).lower()


def mentions(title: str, inst: Instrument) -> bool:
    if inst.market == "TW":
        return inst.company_name in title or bool(re.search(rf"(?<!\d){re.escape(inst.code)}(?!\d)", title))
    words = re.findall(r"[A-Za-z&]+", inst.company_name)
    # 常用字開頭的公司名（Home Depot、Bank of America）要連同第二個字一起出現
    name = " ".join(words[:2]) if words and words[0] in COMMON_FIRST else (words[0] if words else "")
    by_name = len(name) >= 4 and bool(re.search(rf"\b{re.escape(name)}\b", title, re.I))
    return by_name or (len(inst.code) >= 3 and bool(re.search(rf"\b{re.escape(inst.code)}\b", title)))


def build(items, inst: Instrument, limit: int = 12) -> list[NewsCard]:
    cards: dict[str, NewsCard] = {}
    for n in sorted(items, key=lambda x: x.published_utc or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        title, url = clean(n.title), safe_url(n.url)
        if not title or not url or FORUM.search(title):
            continue
        k = _key(title)[:24]
        if k in cards:
            if n.source not in (cards[k].source, *cards[k].also):
                cards[k].also.append(n.source)
            continue
        summary = clean(getattr(n, "summary", ""))[:300]
        text = f"{title} {summary}"
        cards[k] = NewsCard(title, url, n.published_utc, n.source, summary, classify(text), industries(text), related(text, inst), mentions(title, inst))
    return sorted(cards.values(), key=lambda c: (not c.direct, -(c.time.timestamp() if c.time else 0)))[:limit]


def stock_news(inst: Instrument, limit: int = 12) -> list[NewsCard]:
    return build(news_provider(inst).get_news(inst, 60), inst, limit)


_T = {t.name: t for t in TOPICS}
MACRO = (("Fed（聯準會）", "https://www.federalreserve.gov/feeds/press_monetary.xml", _T["利率與央行"]),
         ("BEA（美國經濟分析局）", "https://apps.bea.gov/rss/rss.xml", _T["通膨與景氣"]),
         ("中央銀行（台灣）", "https://www.cbc.gov.tw/tw/rss-302-1.xml", _T["利率與央行"]))


def macro_news(per_source: int = 4) -> tuple[list[NewsCard], list[str]]:
    """官方總體經濟公告。回傳 (新聞, 無法取得的來源)。"""
    def load():
        out, bad = [], []
        for name, url, topic in MACRO:
            try:
                feed = feedparser.parse(http_get("macro", url, timeout=20, retries=1).content)
            except ProviderError as e:
                log.warning("總經來源 %s 失敗：%s", name, e)
                bad.append(f"{name}：{e.reason}")
                continue
            for e in feed.entries[:per_source]:
                title, link = clean(e.get("title", "")), safe_url(e.get("link", ""))
                if not title or not link:
                    continue
                ts = None
                try:
                    ts = parsedate_to_datetime(e["published"])
                    ts = ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
                except (KeyError, TypeError, ValueError):
                    pass
                summary = clean(e.get("summary", ""))[:300]
                out.append(NewsCard(title, link, ts, name, "" if summary == title else summary, topic, [], [], False))
        out.sort(key=lambda c: c.time or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        bad.append("CPI／PPI 官方公告：美國勞工統計局（BLS）不開放程式存取")
        return out, bad
    return memo(("macro_news",), 1800, load)
