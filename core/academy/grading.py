"""雙底／雙頂的 100 分制評分（規格：docs/academy/06）。

全部由規則計算、可重現；每一個扣分都附上原因，回饋頁直接顯示。AI 不參與給分。
座標一律是「題目座標」：位置以圖的第一根為 0，價格以決定日收盤＝100（cases.shift_ref 的輸出）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

NONE = "none"
PATTERNS = {"double_bottom": "雙底", "double_top": "雙頂", "hs_top": "頭肩頂", "hs_bottom": "頭肩底",
            "tri_asc": "上升三角形", "tri_desc": "下降三角形", "tri_sym": "對稱三角形",
            "wedge_rise": "上升楔形", "wedge_fall": "下降楔形", "flag_bull": "多頭旗形", "flag_bear": "空頭旗形", "rect": "矩形",
            NONE: "沒有可確認的型態"}
TWO_WAY = {"tri_sym", "rect"}      # 方向未定：寫上方與下方兩個確認價，往哪邊突破就以那邊確認
# 突破方向：向上為 True；對稱三角形方向未定（None）。對稱三角形的 confirm／invalid 是「上方／下方確認價」，上方一定比下方高
BULLISH = {"double_bottom": True, "double_top": False, "hs_bottom": True, "hs_top": False, "tri_asc": True, "tri_desc": False, "tri_sym": None,
           "wedge_rise": False, "wedge_fall": True, "flag_bull": True, "flag_bear": False, "rect": None}   # 上升楔形向下跌破才確認（偏空）
DIRECTIONS = ("向上", "向下", "尚未突破")
INVALID_RULE = {"double_bottom": "較低的底 − 0.5 ATR", "double_top": "較高的頂 ＋ 0.5 ATR", "hs_top": "頭部的高點", "hs_bottom": "頭部的低點",
                "tri_asc": "下邊界 − 0.3 ATR", "tri_desc": "上邊界 ＋ 0.3 ATR", "tri_sym": "下邊界 − 0.3 ATR",
                "wedge_rise": "上邊界 ＋ 0.3 ATR，並站穩 3 根", "wedge_fall": "下邊界 − 0.3 ATR，並站穩 3 根",
                "flag_bull": "下緣 − 0.3 ATR 與「回檔一半旗竿」兩者較高的", "flag_bear": "上緣 ＋ 0.3 ATR 與「反彈一半旗竿」兩者較低的",
                "rect": "下邊界 − 0.3 ATR"}
STATUSES = ("形成中", "已確認", "已確認但量未增", "已失效", "不成立")
ADJACENT = {frozenset(("已確認", "已確認但量未增"))}
VOLUME = ("放量（≥ 1.3 倍均量）", "未放量", "尚未突破")
ROLES = ("量能是加分的確認，不是保證", "有放量就一定會成功")
SLOPES = ("水平", "向上", "向下")
RULES = ("收盤越過確認價", "盤中碰到就算")
HINT_COST, MAX_HINTS = 10, 2
PREDICT = re.compile(r"一定|保證|必定|必然|穩賺|必漲|必跌|肯定會|絕對會|穩了")
SECTIONS = ("型態辨識", "波段高低點", "頸線與重要位置", "成交量與確認條件", "分析理由與失效條件")
SKILL_OF = {"型態辨識": "pattern", "波段高低點": "trend", "頸線與重要位置": "sr", "成交量與確認條件": "volume", "分析理由與失效條件": "risk",
            "趨勢判斷": "trend", "關鍵價位": "sr", "趨勢證據": "trend", "失效條件與說明": "risk",
            "趨勢線選點": "trend", "趨勢線位置": "sr", "方向與狀態": "trend", "通道線": "sr",
            "區域位置": "sr", "測試次數": "sr", "支撐或壓力": "sr", "區域證據": "sr",
            "量價關係": "volume", "推進與修正段": "trend", "爆量判斷": "volume", "量能證據": "volume",
            "週線趨勢": "trend", "日線趨勢": "trend", "一致或衝突": "trend", "多週期證據": "trend", "寫法與說明": "integrated"}
TREND_SECTIONS = ("趨勢判斷", "波段高低點", "關鍵價位", "趨勢證據", "失效條件與說明")
TLINE_SECTIONS = ("趨勢線選點", "趨勢線位置", "方向與狀態", "通道線", "失效條件與說明")
ZONE_SECTIONS = ("區域位置", "測試次數", "支撐或壓力", "區域證據", "失效條件與說明")
VOL_SECTIONS = ("量價關係", "推進與修正段", "爆量判斷", "量能證據", "失效條件與說明")
MTF_SECTIONS = ("週線趨勢", "日線趨勢", "一致或衝突", "多週期證據", "寫法與說明")

# 重大觀念錯誤（出現任一項一律補考），以及主要相關的能力
MAJOR = {
    "early_confirm": ("還沒突破就判定「已確認」", "pattern"),
    "wrong_side": ("失效價放在錯的一邊", "risk"),
    "reversed": ("把方向弄反（例如雙底當雙頂、上升當下降、支撐當壓力）", "pattern"),
    "no_invalid": ("判定型態成立，卻沒有寫失效價", "risk"),
    "no_prior": ("沒有前置趨勢，仍判定型態成立", "trend"),
    "predict": ("用預測或保證的語句當理由", "risk"),
}


@dataclass(frozen=True)
class Evidence:
    id: str
    text: str


def evidence_list(pattern: str) -> list[Evidence]:
    """可以由程式驗證的證據；學習者勾選，對錯可以客觀計算。"""
    if pattern.startswith("tri_"):
        return _tri_evidence(pattern)
    if pattern.startswith("wedge_"):
        return _wedge_evidence(pattern)
    if pattern.startswith("flag_"):
        return _flag_evidence(pattern)
    if pattern == "rect":
        return [Evidence("highs", "兩個高點相差不超過 0.75 ATR（上邊界水平）"), Evidence("lows", "兩個低點相差不超過 0.75 ATR（下邊界水平）"),
                Evidence("span", "第一個到最後一個轉折相隔 10～120 根"), Evidence("legs", "每段至少 3 根，而且長短不會差太多（不超過 4 倍）"),
                Evidence("wide", "區間至少 2 ATR 寬"), Evidence("broke", "收盤已越過上邊界或下邊界至少 0.3 ATR"),
                Evidence("volume", "突破當天成交量 ≥ 1.3 倍 20 日均量")]
    bull = BULLISH.get(pattern, True)
    d, up = ("下跌", "跌破") if bull else ("上漲", "漲破")
    broke = Evidence("broke", f"收盤已{'突破' if bull else '跌破'}頸線至少 0.3 ATR")
    tail = [broke, Evidence("volume", "突破當天成交量 ≥ 1.3 倍 20 日均量"), Evidence("invalid", f"收盤已{up}失效價")]
    if pattern.startswith("hs_"):
        w, v = ("低", "峰") if bull else ("高", "谷")
        return [Evidence("prior", f"型態之前有明顯的{d}（40 根內淨{d} ≥ 3 ATR）"),
                Evidence("head", f"頭比兩肩{w}至少 1 ATR"),
                Evidence("shoulders", "兩肩相差不超過 1.5 ATR"),
                Evidence("legs", "五個轉折之間每段至少 3 根"),
                Evidence("neck", f"頸線不陡（兩個{v}相差不超過 2 ATR）"), *tail]
    w = "底" if bull else "頂"
    return [Evidence("prior", f"型態之前有明顯的{d}（40 根內淨{d} ≥ 3 ATR）"),
            Evidence("same", f"兩個{w}相差小於 1 ATR"),
            Evidence("gap", f"兩個{w}相隔 10～120 根"),
            Evidence("legs", f"中間{'反彈' if bull else '回檔'}的兩段各至少 5 根"), *tail]


def _flag_evidence(pattern: str) -> list[Evidence]:
    bull = pattern == "flag_bull"
    a, w = ("上漲", "回檔") if bull else ("下跌", "反彈")
    return [Evidence("pole", f"有一根很陡的旗竿：15 根內{a} ≥ 4 ATR"), Evidence("face", "旗面長度在 5～25 根之間"),
            Evidence("shallow", f"旗面{w}不超過旗竿的 50%"), Evidence("drift", f"旗面平行或略為{'向下' if bull else '向上'}（不是繼續{a}）"),
            Evidence("parallel", "旗面上下兩條線接近平行"),
            Evidence("broke", f"收盤已{'突破上' if bull else '跌破下'}緣至少 0.3 ATR"), Evidence("volume", "突破當天成交量 ≥ 1.3 倍 20 日均量"),
            Evidence("invalid", f"收盤已越過失效價（{'跌破下緣或回檔超過一半' if bull else '突破上緣或反彈超過一半'}）")]


def _wedge_evidence(pattern: str) -> list[Evidence]:
    rise = pattern == "wedge_rise"
    w = "高" if rise else "低"
    return [Evidence("highs", f"高點一個比一個{w}"), Evidence("lows", f"低點一個比一個{w}"),
            Evidence("converge", "兩條線收斂（不是平行的通道）"), Evidence("span", "第一個到最後一個轉折相隔 10～120 根"),
            Evidence("legs", "每段至少 3 根，而且長短不會差太多（不超過 4 倍）"), Evidence("wide", "開始時上下線至少相距 2 ATR"),
            Evidence("broke", f"收盤已{'跌破下' if rise else '突破上'}邊界至少 0.3 ATR"),
            Evidence("volume", "突破當天成交量 ≥ 1.3 倍 20 日均量"),
            Evidence("invalid", f"收盤已{'站上上' if rise else '跌破下'}邊界並維持 3 根（失效）")]


def _tri_evidence(pattern: str) -> list[Evidence]:
    highs = {"tri_asc": "兩個高點相差不超過 0.75 ATR（上邊界水平）", "tri_desc": "高點一個比一個低", "tri_sym": "高點一個比一個低"}[pattern]
    lows = {"tri_asc": "低點一個比一個高", "tri_desc": "兩個低點相差不超過 0.75 ATR（下邊界水平）", "tri_sym": "低點一個比一個高"}[pattern]
    out = [Evidence("highs", highs), Evidence("lows", lows), Evidence("span", "第一個到最後一個轉折相隔 10～120 根"),
           Evidence("legs", "每段至少 3 根，而且長短不會差太多（不超過 4 倍）"), Evidence("wide", "開始時上下邊界至少相距 2 ATR"),
           Evidence("broke", "收盤已越過邊界至少 0.3 ATR" if pattern == "tri_sym" else f"收盤已{'突破上' if pattern == 'tri_asc' else '跌破下'}邊界至少 0.3 ATR"),
           Evidence("volume", "突破當天成交量 ≥ 1.3 倍 20 日均量")]
    if pattern != "tri_sym":
        out.append(Evidence("invalid", f"收盤已{'跌破' if pattern == 'tri_asc' else '漲破'}失效價"))
    return out


@dataclass
class Answer:
    pattern: str = NONE
    status: str | None = None
    pivots: list[tuple[int, float]] = field(default_factory=list)
    neck: float | None = None
    slope: str | None = None
    confirm: float | None = None
    rule: str | None = None
    volume: str | None = None
    role: str | None = None
    invalid: float | None = None
    evidence: set[str] = field(default_factory=set)
    note: str = ""
    upper: float | None = None          # 兩條邊界的型態（三角形等）：上下邊界在決定日的價位與方向
    lower: float | None = None
    upper_slope: str | None = None
    lower_slope: str | None = None
    direction: str | None = None        # 突破方向：向上／向下／尚未突破


@dataclass
class Item:
    section: str
    label: str
    got: float
    full: float
    why: str


@dataclass
class Result:
    items: list[Item]
    major: list[str]          # MAJOR 的 key
    hints: int
    truth: dict[str, bool]    # 每項證據在圖上是否為真
    names: tuple[str, ...] = SECTIONS   # 五個評分項目的名稱（趨勢題用 TREND_SECTIONS）

    @property
    def sections(self) -> dict[str, float]:
        out = {s: 0.0 for s in self.names}
        for it in self.items:
            out[it.section] += it.got
        return {s: round(max(0.0, min(20.0, v)), 1) for s, v in out.items()}

    @property
    def penalty(self) -> int:
        return HINT_COST * min(self.hints, MAX_HINTS)

    @property
    def total(self) -> float:
        return round(max(0.0, sum(self.sections.values()) - self.penalty), 1)

    @property
    def passed(self) -> bool:
        return self.total >= 80 and not self.major

    def to_dict(self) -> dict:
        return {"total": self.total, "sections": self.sections, "major": self.major, "hints": self.hints, "passed": self.passed}


def truth(ref: dict | None, bars, family: str = "double_bottom") -> dict[str, bool]:
    """證據在決定日是否為真。ref 為 None（沒有型態）時，以 family 的證據清單全部為假。"""
    if ref is None:
        return {e.id: False for e in evidence_list(family)}
    r = ref
    broke = r["status"] in ("已確認", "已確認但量未增") or (r["status"] == "已失效" and r["volume_ok"] is not None)
    close = float(bars["Close"].iloc[-1])
    bull = BULLISH[r["pattern"]]
    out = {e.id: bool(r.get("checks", {}).get(e.id, False)) for e in evidence_list(r["pattern"])}
    out.update(broke=broke, volume=bool(r["volume_ok"]) if broke else False)
    if "invalid" in out:
        out["invalid"] = (close < r["invalid"]) if bull else (close > r["invalid"])
    return out


_DIR = {"up": "向上", "down": "向下"}


def _near(diff: float, atr: float, full: float, half: float, partial: float) -> float:
    return full if diff <= 0.5 * atr else partial if diff <= 1.0 * atr else half


def grade(ans: Answer, ref: dict | None, bars, hints: int = 0, family: str = "double_bottom") -> Result:
    """ref：cases.shift_ref 的參考答案（沒有型態時為 None）；bars：題目看得到的 K 線（題目座標）；
    family：這一課的型態（沒有型態的題目用來決定證據清單）。"""
    items: list[Item] = []
    major: list[str] = []
    add = lambda s, l, g, f, w: items.append(Item(s, l, g, f, w))   # noqa: E731
    tr = truth(ref, bars, family)
    real = ref is not None and ref["valid"]                     # 參考答案：型態成立
    ref_pat = ref["pattern"] if real else NONE
    ref_status = ref["status"] if ref is not None else None
    atr = ref["atr"] if ref is not None else float((bars["High"] - bars["Low"]).tail(20).mean())
    claims = ans.pattern != NONE and ans.status != "不成立"       # 學習者主張型態成立

    # ① 型態辨識
    S = SECTIONS[0]
    if ans.pattern == ref_pat or (not real and not claims and (ans.pattern == NONE or ref is None or ans.pattern == ref["pattern"])):
        add(S, "型態名稱", 12, 12, f"正確：{PATTERNS[ref_pat]}" + ("（外觀像，但規則不成立）" if ref is not None and not real else ""))
    else:
        add(S, "型態名稱", 0, 12, f"參考答案是「{PATTERNS[ref_pat]}」，你的答案是「{PATTERNS.get(ans.pattern, ans.pattern)}」")
        a_dir, r_dir = BULLISH.get(ans.pattern), BULLISH.get(ref_pat)
        if real and a_dir is not None and r_dir is not None and a_dir != r_dir:
            major.append("reversed")
    if not real:
        ok = not claims
        add(S, "狀態", 8 if ok else 0, 8, "正確：沒有成立的型態" if ok else "這張圖沒有成立的型態，不應判定任何狀態")
    elif ans.status == ref_status and ref.get("direction") and ref["pattern"] in TWO_WAY and ans.direction != _DIR[ref["direction"]]:
        add(S, "狀態", 4, 8, f"狀態正確，但突破方向是「{_DIR[ref['direction']]}」")
    elif ans.status == ref_status:
        add(S, "狀態", 8, 8, f"正確：{ref_status}")
    elif ans.status and frozenset((ans.status, ref_status)) in ADJACENT:
        add(S, "狀態", 4, 8, f"接近：參考答案是「{ref_status}」，差在突破日的量是否 ≥ 1.3 倍均量")
    else:
        add(S, "狀態", 0, 8, f"參考答案是「{ref_status}」，你的答案是「{ans.status or '未作答'}」")
    if claims and ans.status in ("已確認", "已確認但量未增") and not tr["broke"]:
        major.append("early_confirm")
    if claims and ref is not None and not tr.get("prior", True):
        major.append("no_prior")

    # ② 波段高低點
    S = SECTIONS[1]
    want = list(zip(ref["pivots"], ref["pivot_prices"])) if real or (ref is not None and ans.pattern != NONE) else []
    used: set[int] = set()
    hit = 0.0
    for wi, wp in want:
        best, bi = 0.0, None
        for k, (i, p) in enumerate(ans.pivots):
            if k in used:
                continue
            s = 1.0 if abs(i - wi) <= 3 and abs(p - wp) <= 0.5 * atr else 0.5 if abs(i - wi) <= 6 and abs(p - wp) <= atr else 0.0
            if s > best:
                best, bi = s, k
        if bi is not None:
            used.add(bi)
        hit += best
    extra = len(ans.pivots) - len(used)
    base = 20 * hit / len(want) if want else 20.0
    add(S, "關鍵轉折", round(base, 1), 20, f"對到 {hit:g} / {len(want)} 個（±3 根、±0.5 ATR 全對；±6 根、±1 ATR 一半）" if want
        else "這張圖沒有需要標的型態轉折")
    if extra:
        add(S, "多標的轉折", -min(6, 2 * extra), 0, f"多標了 {extra} 個與型態無關的點")

    # ③ 頸線與重要位置
    S = SECTIONS[2]
    if real and ref.get("upper_pts"):
        for side, label in (("upper", "上邊界"), ("lower", "下邊界")):
            v = getattr(ans, side)
            if v is None:
                add(S, f"{label}價位", 0, 5, f"沒有畫{label}")
            else:
                g = _near(abs(v - ref[side]), atr, 5, 0, 2.5)
                add(S, f"{label}價位", g, 5, f"參考{label}在決定日 {ref[side]:.2f}，你的 {v:.2f}（差 {abs(v - ref[side]) / atr:.1f} ATR）")
            ok = getattr(ans, side + "_slope") == ref[side + "_slope"]
            add(S, f"{label}方向", 2 if ok else 0, 2, ("正確：" if ok else "") + f"參考{label}方向是「{ref[side + '_slope']}」")
        cl = "上方確認價" if ref["pattern"] in TWO_WAY else "確認價"
        if ans.confirm is None:
            add(S, cl, 0, 6, f"沒有寫{cl}")
        else:
            g = _near(abs(ans.confirm - ref["confirm"]), atr, 6, 0, 3)
            add(S, cl, g, 6, f"參考{cl} {ref['confirm']:.2f}（邊界 ± 0.3 ATR，在決定日的位置），你的 {ans.confirm:.2f}")
    elif real:
        if ans.neck is None:
            add(S, "頸線價位", 0, 10, "沒有畫頸線")
        else:
            g = _near(abs(ans.neck - ref["neck"]), atr, 10, 0, 5)
            add(S, "頸線價位", g, 10, f"參考頸線 {ref['neck']:.2f}，你的 {ans.neck:.2f}（差 {abs(ans.neck - ref['neck']) / atr:.1f} ATR）")
        ok = ans.slope == ref.get("slope", "水平")
        why = "雙底／雙頂的頸線是中間那個高點（低點）的水平線" if ref["pattern"].startswith("double") else f"頸線連接兩個{'谷' if ref['pattern'] == 'hs_top' else '峰'}，這張圖的方向是「{ref.get('slope', '水平')}」"
        add(S, "頸線方向", 4 if ok else 0, 4, ("正確：" if ok else "") + why)
        if ans.confirm is None:
            add(S, "確認價", 0, 6, "沒有寫確認價")
        else:
            g = _near(abs(ans.confirm - ref["confirm"]), atr, 6, 0, 3)
            add(S, "確認價", g, 6, f"參考確認價 {ref['confirm']:.2f}（頸線 ± 0.3 ATR），你的 {ans.confirm:.2f}")
    else:
        ok = ans.neck is None
        add(S, "頸線與重要位置", 20 if ok else 10, 20, "沒有成立的型態，不需要頸線" if ok else "沒有成立的型態，畫出的頸線不適用")

    # ④ 成交量與確認條件
    S = SECTIONS[3]
    add(S, "確認條件", 8 if ans.rule == RULES[0] else 0, 8, "以收盤越過為準，盤中碰到容易被假突破騙" if ans.rule != RULES[0] else "正確：以收盤為準")
    want_vol = VOLUME[2] if not (real and tr["broke"]) else (VOLUME[0] if ref["volume_ok"] else VOLUME[1])
    if not real:
        want_vol = VOLUME[2]
    add(S, "量能判斷", 6 if ans.volume == want_vol else 0, 6, f"參考答案：{want_vol}")
    add(S, "量能的角色", 6 if ans.role == ROLES[0] else 0, 6, "量能只是提高可信度，不是保證")
    if ans.role == ROLES[1]:
        major.append("predict")

    # ⑤ 分析理由與失效條件
    S = SECTIONS[4]
    if real:
        bull = BULLISH[ref["pattern"]] is not False          # 對稱三角形：下方確認價必須在上方確認價之下
        il = "下方確認價" if ref["pattern"] in TWO_WAY else "失效價"
        if ans.invalid is None:
            add(S, il, 0, 10, f"沒有寫{il}")
            if claims:
                major.append("no_invalid")
        else:
            ok_side = ans.invalid < ref["confirm"] if bull else ans.invalid > ref["confirm"]
            if not ok_side:
                add(S, il, 0, 10, f"{il}應該在{'上方' if il == '下方確認價' else ''}確認價的{'下方' if bull else '上方'}" + ("" if il == "下方確認價" else "（看錯時才會碰到的位置）"))
                if claims:
                    major.append("wrong_side")
            else:
                g = _near(abs(ans.invalid - ref["invalid"]), atr, 10, 3, 6)
                add(S, il, g, 10, f"參考{il} {ref['invalid']:.2f}（{INVALID_RULE[ref['pattern']]}），你的 {ans.invalid:.2f}")
    else:
        add(S, "失效價", 10 if not claims else 0, 10, "沒有成立的型態，不需要失效價" if not claims else "型態不成立")
    good = [e for e in ans.evidence if tr.get(e)]
    bad = [e for e in ans.evidence if e in tr and not tr[e]]
    if any(tr.values()):
        add(S, "證據", min(8, 2 * len(good)) - 2 * len(bad), 8, f"勾對 {len(good)} 項、勾錯 {len(bad)} 項")
    else:
        add(S, "證據", 8 - 2 * len(bad), 8, "這張圖上列出的證據都不成立" + (f"，勾錯 {len(bad)} 項" if bad else ""))
    note = ans.note.strip()
    if note and PREDICT.search(note):
        major.append("predict")
        add(S, "一句話說明", 0, 2, "說明裡有預測或保證的字眼")
    else:
        add(S, "一句話說明", 2 if note else 0, 2, "有寫，沒有預測字眼" if note else "沒有寫說明")

    return Result(items, list(dict.fromkeys(major)), min(hints, MAX_HINTS), tr)
