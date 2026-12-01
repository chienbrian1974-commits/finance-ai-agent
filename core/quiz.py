"""測驗題庫：資料題（答案由已驗證事實決定）＋觀念題（固定內容）。缺資料的題目不會出現。"""
from __future__ import annotations

import random
from dataclasses import dataclass

from .bundle import Bundle

STEPS = ("公司與產業", "股價與成交量", "技術指標", "公司財務", "法人與持股", "新聞", "整合")


@dataclass(frozen=True)
class Item:
    id: str
    step: int                 # 1～7
    question: str
    options: tuple[str, ...]
    answer: str
    why: str
    as_of: str = ""           # 資料題才有資料日期

    @property
    def is_data(self) -> bool:
        return bool(self.as_of)


CONCEPTS = (
    Item("c1a", 1, "A 股價 1,000 元、B 股價 50 元，可以說 A 公司比較大嗎？", ("可以", "不可以，還要看股數"), "不可以，還要看股數",
         "公司規模看市值（股價 × 已發行股數），單看股價沒有意義。"),
    Item("c2a", 2, "除息日股價開低，通常代表什麼？", ("公司出問題", "股利已從股價扣除", "一定會跌更多"), "股利已從股價扣除",
         "除息日的參考價會扣掉股利，所以看長期走勢要用還原價。"),
    Item("c2b", 2, "成交量放大代表什麼？", ("一定會漲", "交易變熱絡，方向還要看價格", "一定會跌"), "交易變熱絡，方向還要看價格",
         "每一筆成交都有人買也有人賣，量本身不決定方向。"),
    Item("c3a", 3, "RSI 超過 70 表示一定會下跌嗎？", ("一定", "不一定，強勢時可以維持很久"), "不一定，強勢時可以維持很久",
         "RSI 高代表近期漲勢強，強勢股常在高檔停留很久。"),
    Item("c3b", 3, "移動平均線屬於哪一種指標？", ("領先指標", "落後指標"), "落後指標", "均線用過去價格平均，訊號會比股價慢。"),
    Item("c4a", 4, "本益比很低，代表股票一定便宜嗎？", ("是", "不一定，可能市場預期獲利下滑"), "不一定，可能市場預期獲利下滑",
         "分母是過去的獲利；景氣循環股在獲利高峰時本益比反而最低。"),
    Item("c4b", 4, "淨利很高、營業現金流卻長期很低，應該留意什麼？", ("沒問題", "帳款或存貨可能收不回現金"), "帳款或存貨可能收不回現金",
         "獲利是會計數字，現金流才是真正收到的錢。"),
    Item("c5a", 5, "美股 13F 資料可以當成台股的「三大法人當日買賣超」來看嗎？", ("可以", "不可以，13F 是季底持有量且會延後公布"),
         "不可以，13F 是季底持有量且會延後公布", "13F 最慢在季末 45 天後公布，是存量；三大法人買賣超是每日流量。"),
    Item("c5b", 5, "公司主管賣出自家股票，一定是看壞公司嗎？", ("一定", "不一定，可能是預定計畫或繳稅"), "不一定，可能是預定計畫或繳稅",
         "很多賣出是事先排定的 10b5-1 計畫或繳稅，買進通常比賣出更值得注意。"),
    Item("c6a", 6, "新聞標題寫「大利多」，最先該做什麼？", ("馬上買進", "點開原文確認來源與內容"), "點開原文確認來源與內容",
         "標題常被簡化或誇大，要看原始來源與是否已反映在股價。"),
    Item("c6b", 6, "股價大漲當天剛好有一則新聞，可以確定新聞就是原因嗎？", ("可以", "不可以，時間相同不等於因果"), "不可以，時間相同不等於因果",
         "還可能是大盤、產業或其他消息造成。"),
    Item("c7a", 7, "財報很好但股價下跌，合理的下一步是？", ("認定市場錯了", "找出市場在擔心什麼並查證"), "找出市場在擔心什麼並查證",
         "股價反映的是對未來的預期，好財報可能早就被預期了。"),
    Item("c7b", 7, "支持的訊號比較多，就代表一定值得買嗎？", ("是", "不是，各訊號重要性不同"), "不是，各訊號重要性不同",
         "訊號可能彼此重複，而且重要性、時間長短都不同。"),
)


def build(b: Bundle) -> list[Item]:
    out: list[Item] = []
    inst = b.instrument

    def add(id_, step, q, opts, ans, why, as_of):
        if ans in opts and as_of:
            out.append(Item(id_, step, q, tuple(opts), ans, why, str(as_of)))

    f = {p: (getattr(b, p).facts if getattr(b, p) is not None else None) for p in ("company", "tech", "fund", "own")}

    def get(part, fid):
        x = f[part].get(fid) if f[part] is not None else None
        return x if x is not None and not isinstance(x.value, str) else None

    if inst.asset_type == "stock":
        tw = inst.market == "TW"
        add("limit", 1, f"{inst.code} 這種股票，一般情況下有固定的單日漲跌幅限制嗎？", ("有，10%", "沒有固定限制"), "有，10%" if tw else "沒有固定限制",
            "台股一般為 10%（新上市前 5 日等情況例外）。" if tw else "美股沒有固定漲跌幅，但波動太大時會暫停交易。", "規則")
    for part, step in (("tech", 3), ("fund", 4), ("own", 5)):
        for s in b.sections(part):
            if s.quiz:
                st = 2 if s.key in ("candle", "volume") else step
                as_of = next(iter(s.facts.facts.values())).as_of if s.facts.facts else ""
                add(f"{part}.{s.key}", st, s.quiz.question, s.quiz.options, s.quiz.answer, s.quiz.why, as_of)
    x = get("tech", "tech.ma.close_vs_sma60")
    if x and x.value:
        add("vs60", 3, "最新收盤在季線（60 日均線）的上面還是下面？", ("上面", "下面"), "上面" if x.value > 0 else "下面", f"收盤相對季線 {x.value:+.2f}%。", x.as_of)
    g, p = get("fund", "fund.margin.gross"), get("fund", "fund.margin.gross_prev")
    if g and p and g.value != p.value:
        add("gm", 4, "和去年同期比，毛利率上升還是下降？", ("上升", "下降"), "上升" if g.value > p.value else "下降", f"{g.value:.1f}%，去年同期 {p.value:.1f}%。", g.as_of)
    x = get("fund", "fund.cf.fcf")
    if x and x.value:
        add("fcf", 4, "這家公司的自由現金流是正的還是負的？", ("正的", "負的"), "正的" if x.value > 0 else "負的", f"自由現金流 {x.display()}。", x.as_of)
    g, p = get("fund", "fund.peer.pe_me"), get("fund", "fund.peer.pe_med")
    if g and p and g.value != p.value:
        add("peer", 4, "它的本益比高於還是低於同業中位數？", ("高於", "低於"), "高於" if g.value > p.value else "低於", f"{g.value:.1f} 倍，同業中位數 {p.value:.1f} 倍。", g.as_of)
    for who, name in (("foreign", "外資"), ("trust", "投信")):
        x = get("own", f"own.{who}.d20")
        if x and x.value:
            add(f"{who}20", 5, f"近 20 日{name}合計是買超還是賣超？", ("買超", "賣超"), "買超" if x.value > 0 else "賣超", f"合計 {x.value:+,.0f} 張。", x.as_of)
    x = get("own", "own.short.chg")
    if x and x.value:
        add("short", 5, "最近一期的融券（放空）餘額比上期增加還是減少？", ("增加", "減少"), "增加" if x.value > 0 else "減少", f"變化 {x.value:+.1f}%。", x.as_of)
    tones = {x.name: x.tone for x in b.overview.facets}
    names = [n for n, t in tones.items() if t in ("偏正面", "要留意", "好壞參半")]
    if len(names) >= 3:
        worst = max(b.overview.facets, key=lambda x: len(x.of("minus")))
        n = len(worst.of("minus"))
        if n and sum(len(x.of("minus")) == n for x in b.overview.facets) == 1:
            add("most_minus", 7, "目前哪一個面向「要留意」的訊號最多？", names, worst.name, f"{worst.name}有 {n} 個。", f"{b.overview.made_at:%Y-%m-%d}")
    return out + list(CONCEPTS)


def pick(items: list[Item], step: int | None, n: int, seed: int) -> list[Item]:
    """出題：資料題與觀念題混合；seed 固定時順序固定（避免重新整理就換題）。"""
    pool = [i for i in items if step is None or i.step == step]
    r = random.Random(seed)
    data, concept = [i for i in pool if i.is_data], [i for i in pool if not i.is_data]
    r.shuffle(data)
    r.shuffle(concept)
    take = data[:max(n - min(len(concept), n // 2), 0)]
    take += concept[:n - len(take)]
    take += [i for i in data if i not in take][:n - len(take)]
    r.shuffle(take)
    return take
