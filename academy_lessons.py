"""技術分析學院各課的內容：教學文字、概念題、示範步驟、提示。

頁面流程（academy_ui）對每一課都一樣；新增一課只要在這裡加一筆 Lesson，並在題庫產生對應的題目。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from core.academy import flag, hs, tri, wedge
from core.academy.structure import BREAK_ATR, CONFIRM_BARS, FAIL_BARS, PRIOR_ATR, PRIOR_BARS, VOL_RATIO

Concept = tuple[str, str, list[str], int, str]      # (能力, 題目, 選項, 正解位置, 解說)


@dataclass(frozen=True)
class Lesson:
    key: str                       # 題庫的 lesson 欄位
    title: str
    patterns: tuple[str, ...]      # 這一課的型態（作答選項，另加「沒有可確認的型態」）
    neck_mode: str                 # flat：一點的水平頸線；line：兩點連線；none：沒有頸線（用上下邊界）
    heading: str
    teach: str                     # 教學內容（Markdown）
    note: str                      # 真實資料的提醒
    concepts: list[Concept]
    demo_steps: tuple[str, ...]
    demo_text: Callable[[dict], list[str]]     # 參考答案 → 每一步的「為什麼」
    look_for: Callable[[dict | None], str]     # 第二個提示：看什麼
    reversed_fix: str                          # 方向弄反時的補強
    min_pivots: int
    boundaries: bool = False       # 上下兩條邊界（三角形等），作答時要畫兩條線、選兩個方向與突破方向
    mixed: bool = False            # 階段考：所有型態混在一起，工具與作答欄位依選的型態而定

    @property
    def tools(self) -> list[list[str]]:
        """標記圖的工具列：[鍵, 名稱, 種類]。"""
        if self.mixed:
            return [["pivot", "轉折點", "pivot"], ["neck", "頸線", "line"], ["upper", "上邊界", "line"], ["lower", "下邊界", "line"],
                    ["confirm", "確認價", "level"], ["invalid", "失效價", "level"]]
        if self.boundaries:
            return [["pivot", "轉折點", "pivot"], ["upper", "上邊界", "line"], ["lower", "下邊界", "line"], ["confirm", "確認價", "level"], ["invalid", "失效價", "level"]]
        return [["pivot", "轉折點", "pivot"], ["neck", "頸線", "line" if self.neck_mode == "line" else "level"], ["confirm", "確認價", "level"], ["invalid", "失效價", "level"]]


SHARED = [
    ("sr", "為什麼距離都用 ATR 當單位？", ["不同股價、不同波動的股票，可以用同一把尺比較", "因為 ATR 可以預測漲跌", "交易所規定的"], 0,
     "ATR 是平均每天的波動幅度。100 元的股票差 2 元，和 10 元的股票差 2 元，意義完全不同。"),
    ("volume", "突破當天沒有放量，代表什麼？", ["仍然算突破，但可信度較低，狀態記為「已確認但量未增」", "型態一定失敗", "一定是假突破"], 0,
     "量能是輔助證據：有放量比較可信，沒有放量不等於失敗。"),
    ("volume", "放量突破之後，股價一定會照方向走嗎？", ["不一定；量能只提高可信度，不是保證", "一定會", "量越大走得越遠"], 0,
     "本平台用真實資料檢查過：型態確認後仍有相當比例失敗。任何型態都不是保證。"),
    ("risk", f"突破後 {FAIL_BARS} 根內，收盤又回到頸線內，代表？", ["假突破，判定為已失效", "還是已確認", f"要再等 {CONFIRM_BARS} 根才知道"], 0,
     "突破後很快收回，代表越過頸線的力量不足；本課把它當成失效。"),
]


# ---- 第一課：雙底與雙頂 ----------------------------------------------------------
def _double_demo(ref: dict) -> list[str]:
    bottom = ref["pattern"] == "double_bottom"
    w, a = ("底", "下跌") if bottom else ("頂", "上漲")
    i1, i2, i3 = ref["pivots"]
    p1, p2, p3 = ref["pivot_prices"]
    return [
        f"型態開始（第 {i1} 根）之前 {PRIOR_BARS} 根，價格淨{a}超過 {PRIOR_ATR:g} 個 ATR：有趨勢可以反轉，這是判斷型態的第一步。",
        f"第一個{w}在第 {i1} 根（{p1:.2f}），第二個{w}在第 {i3} 根（{p3:.2f}），相差 {abs(p1 - p3) / ref['atr']:.1f} 個 ATR（≤ 1），相隔 {i3 - i1} 根。中間的{'高點' if bottom else '低點'}在第 {i2} 根（{p2:.2f}）。",
        f"頸線＝第 {i2} 根的{'高點' if bottom else '低點'} {ref['neck']:.2f}。確認價＝頸線{'＋' if bottom else '－'} {BREAK_ATR} ATR＝{ref['confirm']:.2f}，要看**收盤**。",
        f"失效價＝較{'低的底 − ' if bottom else '高的頂 ＋ '}0.5 ATR＝{ref['invalid']:.2f}。收盤越過這裡，就承認判斷錯了。",
        _status_text(ref),
        "淡色是決定日之後的 30 根。型態確認後，接下來的走勢有好有壞——所以每一次判斷都要先寫好失效價。",
    ]


def _status_text(ref: dict) -> str:
    s = f"決定日狀態：**{ref['status']}**。"
    if ref["status_at"] is not None and ref["status"].startswith("已確認"):
        s += f"第 {ref['status_at']} 根收盤越過確認價，" + ("當天量 ≥ 1.3 倍均量。" if ref["volume_ok"] else "但當天量不到 1.3 倍均量。")
    return s


DOUBLE = Lesson(
    key="double", title="雙底與雙頂", patterns=("double_bottom", "double_top"), neck_mode="flat",
    heading="雙底（W）與雙頂（M）",
    teach=(f"- **雙底**：下跌一段之後，價格兩次跌到差不多的位置都被撐住（兩個「底」），中間有一次反彈。反彈的高點畫一條水平線，就是**頸線**。\n"
           f"- **雙頂**：上漲一段之後，兩次漲到差不多的位置都被壓回，是雙底的鏡像。\n"
           f"- **型態成立的條件**（本課的規則，全部用 ATR＝平均每日波動當尺）：\n"
           f"  1. 之前要有趨勢：型態開始前 {PRIOR_BARS} 根，淨下跌（雙頂是淨上漲）至少 {PRIOR_ATR:g} 個 ATR。\n"
           f"  2. 兩個底（頂）相差不超過 1 個 ATR，相隔 10～120 根；中間的反彈（回檔）兩段各至少 5 根。\n"
           f"  3. **確認**：第二個底之後 {CONFIRM_BARS} 根內，收盤越過頸線再多 {BREAK_ATR} 個 ATR。突破日成交量 ≥ {VOL_RATIO} 倍 20 日均量比較可信；沒有放量記為「已確認但量未增」。\n"
           f"  4. **失效**：收盤跌破較低的底再往下 0.5 ATR；或突破後 {FAIL_BARS} 根內收回頸線內（假突破）；或 {CONFIRM_BARS} 根內都沒有突破。\n"
           "- **五種狀態**：形成中、已確認、已確認但量未增、已失效、不成立（外觀像，但不符合上面的條件）。"),
    note="用本平台的真實資料檢查過：雙底、雙頂確認後，仍有相當比例失敗，而且沒有可靠的方向優勢。這一課教的是「看懂結構、寫出條件與失效點」，不是用型態預測漲跌。",
    concepts=[
        ("pattern", "雙底的「頸線」是哪一條？", ["兩個低點之間反彈的最高點，所畫的水平線", "第一個低點的水平線", "20 日均線"], 0,
         "頸線是兩個底中間那次反彈的高點；收盤越過它，型態才算確認。"),
        ("pattern", "雙頂的形狀比較像哪個字母？", ["M", "W", "V"], 0, "雙頂是兩個接近的高點、中間一個回檔低點，像 M；雙底像 W。"),
        ("trend", "兩個低點價位接近，但之前一路上漲，算雙底嗎？", ["不算：雙底是下跌之後的反轉型態，需要前置下跌", "算：只要兩個低點接近就是雙底", "要看成交量才知道"], 0,
         "反轉型態要有東西可以反轉。上漲途中的回檔出現兩個低點，比較像整理，不是雙底。"),
        ("trend", "本課的「前置趨勢」怎麼判斷？", [f"型態開始前 {PRIOR_BARS} 根，淨下跌（上漲）至少 {PRIOR_ATR:g} 個 ATR", "前一天是下跌", "只要均線向下就算"], 0,
         "用淨移動而不是只看高點到低點的距離，上漲途中的回檔才不會被誤認成下跌趨勢。"),
        ("sr", "雙底的「確認價」是？", [f"頸線再往上 {BREAK_ATR} 個 ATR，而且要看收盤", "頸線本身，盤中碰到就算", "第二個低點"], 0,
         "多留一點距離並且只看收盤，可以減少盤中假突破的誤判。"),
        SHARED[0], SHARED[1], SHARED[2],
        ("risk", "雙底的「失效價」放在哪裡？", ["較低的那個底再往下 0.5 ATR", "頸線上方", "第一個低點上方一點"], 0,
         "收盤跌破兩個底，代表這個「底」沒有守住，原本的判斷就不成立。"),
        SHARED[3],
    ],
    demo_steps=("看前置趨勢", "標出兩個底與中間的高點", "畫頸線與確認價", "寫下失效價", "判斷決定日的狀態", "揭曉之後 30 根"),
    demo_text=_double_demo,
    look_for=lambda ref: ("找找看有沒有兩個價位接近、相隔 10 根以上的低點（高點）；如果找不到，答案可能是沒有型態。" if ref is None else
                          "找兩個價位接近的" + ("谷底" if ref["pattern"] == "double_bottom" else "高點") + "，再檢查它們之前有沒有明顯的趨勢。"),
    reversed_fix="回到「示範」看一次雙底與雙頂的差別（W 與 M），再做 2 題實戰。",
    min_pivots=3,
)


# ---- 第二課：頭肩頂與頭肩底 --------------------------------------------------------
def _hs_demo(ref: dict) -> list[str]:
    top = ref["pattern"] == "hs_top"
    a, w, v = ("上漲", "高", "谷") if top else ("下跌", "低", "峰")
    (i1, i2, i3, i4, i5), (p1, p2, p3, p4, p5) = ref["pivots"], ref["pivot_prices"]
    at = ref["atr"]
    edge = max(p1, p5) if top else min(p1, p5)
    return [
        f"左肩（第 {i1} 根）之前 {PRIOR_BARS} 根，價格淨{a}超過 {PRIOR_ATR:g} 個 ATR。頭肩{'頂' if top else '底'}是{a}之後的反轉型態，沒有前置趨勢就不算。",
        f"左肩 {p1:.2f}（第 {i1} 根）、頭 {p3:.2f}（第 {i3} 根）、右肩 {p5:.2f}（第 {i5} 根）。頭比兩肩{w} {abs(p3 - edge) / at:.1f} ATR（≥ {hs.HEAD_ATR:g}），"
        f"兩肩相差 {abs(p1 - p5) / at:.1f} ATR（≤ {hs.SHOULDER_ATR:g}）。兩個{v}在第 {i2}、{i4} 根。",
        f"頸線連接兩個{v}（{p2:.2f} → {p4:.2f}），方向「{ref['slope']}」；延伸到決定日是 {ref['neck']:.2f}。確認價＝頸線{'－' if top else '＋'} {BREAK_ATR} ATR＝{ref['confirm']:.2f}，要看**收盤**。",
        f"失效價＝頭部的{'高點' if top else '低點'} {ref['invalid']:.2f}。確認前收盤{'漲過' if top else '跌破'}頭部，代表{'上漲' if top else '下跌'}力道沒有減弱，型態就不成立。",
        _status_text(ref),
        "淡色是決定日之後的 30 根。頭肩是常被引用的型態，但真實資料中確認後失敗的情況並不少——判斷之前先寫好失效價。",
    ]


HS = Lesson(
    key="hs", title="頭肩頂與頭肩底", patterns=("hs_top", "hs_bottom"), neck_mode="line",
    heading="頭肩頂與頭肩底",
    teach=(f"- **頭肩頂**：上漲一段之後出現三個高點——左肩、頭（最高）、右肩，兩肩高度接近。兩個肩與頭之間的兩個**谷**連成一條線，就是**頸線**（可以傾斜）。\n"
           f"- **原理**：第三次上攻（右肩）沒辦法再創新高，上漲力道減弱。\n"
           f"- **頭肩底**：下跌之後出現三個低點，中間最低，是頭肩頂的鏡像。\n"
           f"- **型態成立的條件**（本課的規則，用 ATR 當尺）：\n"
           f"  1. 之前要有趨勢：左肩之前 {PRIOR_BARS} 根，淨上漲（頭肩底是淨下跌）至少 {PRIOR_ATR:g} 個 ATR。\n"
           f"  2. 頭比兩肩高（低）至少 {hs.HEAD_ATR:g} ATR；兩肩相差不超過 {hs.SHOULDER_ATR:g} ATR；五個轉折之間每段至少 {hs.MIN_LEG} 根；"
           f"左肩到右肩 {hs.MIN_SPAN}～{hs.MAX_SPAN} 根。\n"
           f"  3. 頸線不能太陡：兩個谷（峰）相差不超過 {hs.STEEP_ATR:g} ATR。\n"
           f"  4. **確認**：右肩之後 {CONFIRM_BARS} 根內，收盤越過「當天的頸線位置」再多 {BREAK_ATR} ATR。頸線是斜的，每一天的位置都不同。\n"
           f"  5. **失效**：確認前收盤越過頭部；或突破後 {FAIL_BARS} 根內收回頸線內；或 {CONFIRM_BARS} 根內沒有突破。\n"
           "- **常見誤判**：只找三個高點卻沒有前置上漲；兩肩高度差太多；頸線很陡；右肩還沒形成就下結論。"),
    note="頭肩是最常被引用的型態之一，但用本平台的真實資料看，符合全部條件的例子不多，確認後失敗的也不少。這一課教的是「辨認結構、畫對頸線、寫出條件」，不是預測。",
    concepts=[
        ("pattern", "頭肩頂的三個高點，哪一個最高？", ["中間的頭", "左肩", "右肩"], 0, "頭肩頂的頭是最高點，兩肩較低而且高度接近。"),
        ("pattern", "頭肩頂的「頸線」怎麼畫？", ["連接頭兩側的兩個谷，可以傾斜", "畫在頭的最高點", "一定是水平線"], 0,
         "頸線連接兩個谷。兩個谷不一定一樣高，所以頸線可以傾斜。"),
        ("trend", "三個高點中間最高，但之前是一路下跌，算頭肩頂嗎？", ["不算：頭肩頂是上漲之後的反轉型態", "算：形狀對就好", "要看右肩的量"], 0,
         "沒有前置上漲，就沒有東西可以反轉；下跌中的反彈出現三個高點，不是頭肩頂。"),
        ("trend", "右肩還沒出現，只看到左肩和頭，可以說是頭肩頂嗎？", ["不行：要等右肩形成、再看收盤是否跌破頸線", "可以，先猜", "看到頭就可以確定"], 0,
         "右肩還沒形成就下結論，是頭肩最常見的誤判之一。"),
        ("sr", "頸線是斜的，確認價怎麼算？", [f"用「當天」頸線的位置，再往突破方向多 {BREAK_ATR} ATR", "用第一個谷的價位", "用頭的價位"], 0,
         "斜的頸線每一天的價位都不同，要延伸到當天再比較。"),
        SHARED[0], SHARED[1], SHARED[2],
        ("risk", "頭肩頂的失效價放在哪裡？", ["頭部的高點：確認前收盤漲過頭部就不成立", "頸線下方", "右肩的低點"], 0,
         "收盤漲過頭部，代表上漲力道沒有減弱，頭肩頂的前提就不存在了。"),
        SHARED[3],
    ],
    demo_steps=("看前置趨勢", "標出左肩、頭、右肩與兩個谷", "畫頸線（連接兩個谷）與確認價", "寫下失效價", "判斷決定日的狀態", "揭曉之後 30 根"),
    demo_text=_hs_demo,
    look_for=lambda ref: ("找找看有沒有三個高點（低點）、中間最突出、兩邊差不多；如果找不到，答案可能是沒有型態。" if ref is None else
                          "找三個" + ("高點" if ref["pattern"] == "hs_top" else "低點") + "：中間最突出、兩邊差不多，再檢查之前有沒有明顯的趨勢。"),
    reversed_fix="回到「示範」比較頭肩頂與頭肩底（頭在上方或下方），再做 2 題實戰。",
    min_pivots=5,
)

# ---- 第三課：三角形 ------------------------------------------------------------
TRI_NAMES = {"tri_asc": "上升三角形", "tri_desc": "下降三角形", "tri_sym": "對稱三角形"}


def _tri_demo(ref: dict) -> list[str]:
    kind = ref["pattern"]
    name = TRI_NAMES[kind]
    piv = "、".join(f"第 {i} 根 {p:.2f}" for i, p in zip(ref["pivots"], ref["pivot_prices"]))
    if kind == "tri_sym":
        conf = (f"上方確認價＝上邊界 ＋ 0.3 ATR＝{ref['confirm']:.2f}；下方確認價＝下邊界 − 0.3 ATR＝{ref['invalid']:.2f}。"
                "對稱三角形方向未定，兩個方向都要先寫好。")
        inv = f"往哪邊突破就以那邊確認。向上突破時，收盤跌破 {ref['invalid']:.2f} 就代表向上的看法錯了；向下突破時反過來。"
    else:
        up = kind == "tri_asc"
        conf = f"確認價＝{'上' if up else '下'}邊界{'＋' if up else '－'} 0.3 ATR＝{ref['confirm']:.2f}（用決定日邊界的位置），要看**收盤**。"
        inv = f"失效價＝{'下' if up else '上'}邊界{'－' if up else '＋'} 0.3 ATR＝{ref['invalid']:.2f}。收盤{'跌破' if up else '漲破'}另一邊，代表{'買方' if up else '賣方'}沒有守住，三角形就不成立。"
    status = _status_text(ref) + (f"突破方向：{'向上' if ref.get('direction') == 'up' else '向下'}。" if ref.get("direction") else "")
    return [
        f"三角形是**整理**型態：價格在一段區間裡來回，而且越擠越窄。它不需要前置趨勢，但要看得出「高點」和「低點」各自的方向。",
        f"四個轉折：{piv}。高點連線「{ref['upper_slope']}」、低點連線「{ref['lower_slope']}」，所以是**{name}**。",
        f"上邊界在決定日 {ref['upper']:.2f}、下邊界 {ref['lower']:.2f}。{conf}",
        inv,
        status,
        "淡色是決定日之後的 30 根。三角形突破後也常常失敗，所以每一次都要先寫好另一邊的條件。",
    ]


TRI = Lesson(
    key="tri", title="三角形", patterns=("tri_asc", "tri_desc", "tri_sym"), neck_mode="none",
    heading="上升、下降、對稱三角形",
    teach=(f"- **上升三角形**：上方是接近水平的壓力（兩個高點相差 ≤ {tri.FLAT_ATR:g} ATR），下方的低點一個比一個高。賣方在同一價位賣、買方願意用越來越高的價格買。\n"
           f"- **下降三角形**：鏡像——下方水平支撐，上方的高點一個比一個低。\n"
           f"- **對稱三角形**：高點越來越低、低點越來越高，兩條邊界收斂；**方向未定**，往哪邊突破就以那邊確認。\n"
           f"- **型態成立的條件**（本課的規則）：\n"
           f"  1. 至少兩個高點、兩個低點交替；每段至少 {tri.MIN_LEG} 根，最長的一段不超過最短的 {tri.BALANCE} 倍（第一段若是一大段趨勢，後面只是小整理，不算三角形）。\n"
           f"  2. 第一個到最後一個轉折相隔 {tri.MIN_SPAN}～{tri.MAX_SPAN} 根；開始時上下邊界至少相距 {tri.MIN_HEIGHT_ATR:g} ATR。\n"
           f"  3. **確認**：收盤越過「當天」邊界的位置再多 {BREAK_ATR} ATR（邊界是斜的，每天的位置都不同）。突破日量 ≥ {VOL_RATIO} 倍均量比較可信。\n"
           f"  4. **失效**：上升三角形收盤跌破下邊界 {BREAK_ATR} ATR（下降三角形反過來）；突破後 {FAIL_BARS} 根內收回；或到兩線交會的尖端（最多 {CONFIRM_BARS} 根）都沒有突破。\n"
           "- **作答方式**：畫上邊界、下邊界兩條線，各選方向。**對稱三角形**的「確認價」填向上突破的價位、「失效價」填向下跌破的價位——兩個方向的條件都要寫。\n"
           "- **常見誤判**：只有一個低點就畫上升線；邊界不夠平就當成上升（下降）三角形；預設對稱三角形一定往原來的趨勢方向突破。"),
    note="三角形是很常見的整理型態，但用本平台的真實資料看，突破後收回、或一直沒有突破的例子很多。這一課教的是畫對邊界、寫出兩邊的條件，不是猜方向。",
    concepts=[
        ("pattern", "上升三角形的上邊界長什麼樣子？", ["接近水平：兩個高點差不多高", "向上傾斜", "向下傾斜"], 0, "上升三角形是「水平壓力＋墊高的低點」。"),
        ("pattern", "高點越來越低、低點越來越高，是哪一種？", ["對稱三角形", "上升三角形", "下降三角形"], 0, "兩條邊界都在收斂，方向未定。"),
        ("trend", "對稱三角形之前是上漲，突破方向一定是向上嗎？", ["不一定：要等收盤真的越過邊界才知道", "一定向上", "一定向下"], 0,
         "預設方向是三角形最常見的誤判；本課兩個方向的條件都要寫。"),
        ("trend", "第一段是一大段上漲，後面只有幾根小整理，算三角形嗎？", ["不算：各段長短差太多，比較像趨勢後的小休息", "算", "看量能決定"], 0,
         "三角形是一段時間的來回整理，各段長度不會差太多。"),
        ("sr", "邊界是斜線，確認價要用哪一天的邊界位置？", ["當天（決定日）邊界延伸到的位置", "第一個轉折的價位", "四個轉折的平均"], 0,
         "斜線每一天的位置都不同，要延伸到當天再比較。"),
        SHARED[0], SHARED[1], SHARED[2],
        ("risk", "上升三角形的失效價放在哪裡？", ["下邊界再往下 0.3 ATR", "上邊界上方", "第一個高點"], 0, "跌破墊高的低點連線，代表買方沒有守住。"),
        SHARED[3],
    ],
    demo_steps=("看整理區間", "標出兩個高點與兩個低點", "畫上下邊界與確認價", "寫下另一邊的條件", "判斷決定日的狀態", "揭曉之後 30 根"),
    demo_text=_tri_demo,
    look_for=lambda ref: ("找找看有沒有一段來回整理、高低點越擠越窄的區間；如果找不到，答案可能是沒有型態。" if ref is None else
                          "分別看兩個高點、兩個低點：哪一邊是水平的？哪一邊在移動？"),
    reversed_fix="回到「示範」比較上升與下降三角形（哪一邊是水平的），再做 2 題實戰。",
    min_pivots=4, boundaries=True,
)

# ---- 第四課：楔形 --------------------------------------------------------------
def _wedge_demo(ref: dict) -> list[str]:
    rise = ref["pattern"] == "wedge_rise"
    name = "上升楔形" if rise else "下降楔形"
    piv = "、".join(f"第 {i} 根 {p:.2f}" for i, p in zip(ref["pivots"], ref["pivot_prices"]))
    w = "上升" if rise else "下降"
    return [
        f"先看大方向：高點和低點都在{w}。光是這樣只是一段{w}走勢——要判斷是不是楔形，得看兩條線有沒有**收斂**。",
        f"四個轉折：{piv}。高點連線「{ref['upper_slope']}」、低點連線「{ref['lower_slope']}」，"
        f"{'下方線比上方線陡' if rise else '上方線比下方線陡'}，兩條線越來越近，所以是**{name}**，不是平行的通道。",
        f"上邊界在決定日 {ref['upper']:.2f}、下邊界 {ref['lower']:.2f}。確認價＝{'下邊界 − ' if rise else '上邊界 ＋ '}0.3 ATR＝{ref['confirm']:.2f}："
        f"{name}{'向下跌破才確認，代表上漲動能減弱' if rise else '向上突破才確認，代表下跌動能減弱'}。",
        f"失效價＝{'上邊界 ＋ ' if rise else '下邊界 − '}0.3 ATR＝{ref['invalid']:.2f}，而且要**站穩 3 根**才算失效（楔形常會短暫刺穿邊界）。",
        _status_text(ref) + (f"突破方向：{'向上' if ref.get('direction') == 'up' else '向下'}。" if ref.get("direction") else ""),
        "淡色是決定日之後的 30 根。楔形只是說「原來方向的力道在減弱」，確認之後的走勢一樣有好有壞。",
    ]


WEDGE = Lesson(
    key="wedge", title="楔形", patterns=("wedge_rise", "wedge_fall"), neck_mode="none",
    heading="上升楔形與下降楔形",
    teach=(f"- **上升楔形**：高點、低點都在上升，但下方線比上方線陡，兩條線**收斂**。價格雖然創高，每次上漲的幅度卻越來越小，代表動能減弱。\n"
           f"- **下降楔形**：鏡像——高點、低點都在下降，上方線比下方線陡，兩條線收斂。\n"
           f"- **方向和名字相反**：上升楔形是**向下**跌破才確認（偏向轉弱），下降楔形是**向上**突破才確認（偏向轉強）。\n"
           f"- **型態成立的條件**（本課的規則）：\n"
           f"  1. 兩個高點、兩個低點交替，高點和低點同方向移動（各超過 {tri.FLAT_ATR:g} ATR）。\n"
           f"  2. 兩條線收斂：最後一個轉折時的寬度不超過開始時的 {int(wedge.CONVERGE * 100)}%。接近平行的是**通道**，不是楔形。\n"
           f"  3. 每段至少 {tri.MIN_LEG} 根、最長一段不超過最短的 {tri.BALANCE} 倍；第一到最後一個轉折 {tri.MIN_SPAN}～{tri.MAX_SPAN} 根；開始時兩線至少相距 {tri.MIN_HEIGHT_ATR:g} ATR。\n"
           f"  4. **確認**：上升楔形收盤跌破「當天」下邊界 {BREAK_ATR} ATR；下降楔形收盤突破上邊界 {BREAK_ATR} ATR。\n"
           f"  5. **失效**：往反方向越過另一條線 {BREAK_ATR} ATR **並站穩 {FAIL_BARS} 根**；或確認後 {FAIL_BARS} 根內收回；或到兩線交會的尖端（最多 {CONFIRM_BARS} 根）都沒有突破。\n"
           "- **常見誤判**：把平行的上升通道當成楔形；把任何一段上漲都畫成楔形；以為上升楔形會繼續上漲。"),
    note="楔形講的是「力道減弱」，不是「一定反轉」。用本平台的真實資料看，楔形確認後失敗、或一直沒有突破的例子都不少。",
    concepts=[
        ("pattern", "上升楔形和上升通道最大的差別是？", ["楔形的兩條線收斂，通道的兩條線接近平行", "楔形的高點比較高", "沒有差別"], 0,
         "兩條線越來越近才是楔形；平行的是通道。"),
        ("pattern", "上升楔形通常往哪個方向確認？", ["向下：收盤跌破下方線", "向上：收盤突破上方線", "兩邊都可以"], 0,
         "上升楔形代表上漲動能減弱，確認方向和名字相反。"),
        ("trend", "上升楔形裡，哪一條線比較陡？", ["下方線（低點墊高得比較快）", "上方線", "一樣陡"], 0,
         "低點上升得比高點快，兩條線才會收斂。"),
        ("trend", "只看到價格一路上漲，可以直接畫成上升楔形嗎？", ["不行：要有兩個高點、兩個低點，而且兩線收斂", "可以", "只要漲超過 10% 就可以"], 0,
         "把任何上漲都畫成楔形是常見誤判。"),
        ("sr", "下降楔形的確認價是？", [f"當天上邊界再往上 {BREAK_ATR} ATR，看收盤", "第一個高點", "下邊界"], 0, "邊界是斜的，要用當天的位置。"),
        SHARED[0], SHARED[1], SHARED[2],
        ("risk", "上升楔形收盤刺穿上方線一天就跌回來，算失效嗎？", [f"不算：要站穩 {FAIL_BARS} 根才算失效", "算", "要等 30 根"], 0,
         "楔形常常短暫刺穿邊界，本課要求站穩 3 根才判定失效。"),
        SHARED[3],
    ],
    demo_steps=("看高低點的方向", "標出兩個高點與兩個低點", "畫兩條線與確認價", "寫下失效價", "判斷決定日的狀態", "揭曉之後 30 根"),
    demo_text=_wedge_demo,
    look_for=lambda ref: ("找找看有沒有高點、低點同方向移動，而且兩條線越來越近的區段；如果兩線平行或找不到，答案可能是沒有型態。" if ref is None else
                          "先看高點、低點是一起上升還是一起下降，再比較兩條線哪一條比較陡、有沒有收斂。"),
    reversed_fix="回到「示範」比較上升楔形與下降楔形（確認方向和名字相反），再做 2 題實戰。",
    min_pivots=4, boundaries=True,
)

# ---- 第五課：旗形 --------------------------------------------------------------
def _flag_demo(ref: dict) -> list[str]:
    bull = ref["pattern"] == "flag_bull"
    (b, t, f1, f2, f3), (pb, pt, p1, p2, p3) = ref["pivots"], ref["pivot_prices"]
    pole = abs(pt - pb)
    deepest = min(p1, p3) if bull else max(p1, p3)
    a, w = ("上漲", "回檔") if bull else ("下跌", "反彈")
    return [
        f"旗形的前提是一根**很陡的旗竿**：第 {b} 根到第 {t} 根（{t - b} 根）{a}了 {pole / ref['atr']:.1f} 個 ATR（要 15 根內 ≥ 4 ATR）。沒有急{a[0]}的旗竿，就不是旗形。",
        f"竿頂之後是旗面：轉折在第 {f1}、{f2}、{f3} 根，{w}最多到 {deepest:.2f}，只{w}了旗竿的 {abs(pt - deepest) / pole:.0%}（不超過 50%），"
        f"旗面長 {f3 - t} 根（5～25 根）。",
        f"上緣在決定日 {ref['upper']:.2f}、下緣 {ref['lower']:.2f}，兩條線接近平行、{'略向下' if bull else '略向上'}——是短暫的{'獲利了結' if bull else '反彈'}，不是趨勢反轉。"
        f"確認價＝{'上緣 ＋ ' if bull else '下緣 − '}0.3 ATR＝{ref['confirm']:.2f}。",
        f"失效價＝{ref['invalid']:.2f}（{'下緣 − 0.3 ATR，和「回檔超過旗竿一半」的價位，取比較高的' if bull else '上緣 ＋ 0.3 ATR，和「反彈超過旗竿一半」的價位，取比較低的'}）。"
        "旗面拖超過 25 根還沒突破，也算失效。",
        _status_text(ref),
        "淡色是決定日之後的 30 根。旗形是「順勢」的型態，但一樣會失敗；先寫失效價，再看結果。",
    ]


FLAG = Lesson(
    key="flag", title="旗形", patterns=("flag_bull", "flag_bear"), neck_mode="none",
    heading="多頭旗形與空頭旗形",
    teach=(f"- **多頭旗形**：急漲一段（**旗竿**）之後，價格以小幅、平行或略向下的通道整理（**旗面**），再向上突破。代表急漲後的短暫獲利了結，沒有破壞上漲結構。\n"
           f"- **空頭旗形**：鏡像——急跌的旗竿，接小幅反彈的旗面，再向下跌破。\n"
           f"- **型態成立的條件**（本課的規則）：\n"
           f"  1. 旗竿：{flag.POLE_BARS} 根內上漲（下跌）≥ {flag.POLE_ATR:g} ATR。\n"
           f"  2. 旗面：竿頂之後至少兩個高點、兩個低點（含竿頂），長 {flag.FACE_MIN}～{flag.FACE_MAX} 根；"
           f"回檔（反彈）不超過旗竿的 {flag.RETRACE:.0%}；平行或略為逆著旗竿方向（不是繼續順著漲）；上下兩條線接近平行。\n"
           f"  3. **確認**：多頭旗形收盤突破「當天」上緣 {BREAK_ATR} ATR；空頭旗形收盤跌破下緣 {BREAK_ATR} ATR。突破日量 ≥ {VOL_RATIO} 倍均量比較可信。\n"
           f"  4. **失效**：多頭旗形收盤跌破下緣 {BREAK_ATR} ATR，或回檔超過旗竿一半；突破後 {FAIL_BARS} 根內收回；旗面超過 {flag.FACE_MAX} 根仍未突破。\n"
           "- **作答方式**：標五個轉折（竿底、竿頂、旗面三點），畫上緣（連接高點）、下緣（連接低點）兩條線。\n"
           "- **常見誤判**：旗面太長（超過 25 根就不是旗形）；回檔太深；沒有明顯的旗竿，只是一般的上漲途中休息。"),
    note="旗形是順勢的型態，但用本平台的真實資料看，符合「急旗竿＋淺旗面」的例子不多，突破後收回的也常見。這一課教的是判斷旗竿與旗面是否合格。",
    concepts=[
        ("pattern", "多頭旗形的「旗竿」是什麼？", ["一段很陡的急漲（15 根內 ≥ 4 ATR）", "一條水平的壓力線", "成交量最大的那一天"], 0, "沒有急漲的旗竿，就不是旗形。"),
        ("pattern", "多頭旗形的旗面通常長什麼樣子？", ["小幅、平行或略向下的整理", "繼續大漲", "比旗竿還長的盤整"], 0, "旗面是急漲後的短暫休息。"),
        ("trend", "旗面整理了 40 根還沒突破，還算旗形嗎？", [f"不算：旗面超過 {flag.FACE_MAX} 根就不是旗形", "算", "要看成交量"], 0, "旗形是短暫的整理，拖太久就失去意義。"),
        ("trend", "急漲之後回檔到旗竿的 70%，還算多頭旗形嗎？", [f"不算：回檔超過 {flag.RETRACE:.0%} 代表上漲結構被破壞", "算", "回檔越深越好"], 0, "旗形的回檔要淺。"),
        ("sr", "多頭旗形的確認價怎麼算？", [f"當天上緣的位置再往上 {BREAK_ATR} ATR，看收盤", "竿頂的價位", "旗面最低點"], 0, "上緣可能略向下，要用當天的位置。"),
        SHARED[0], SHARED[1], SHARED[2],
        ("risk", "多頭旗形的失效價放在哪裡？", ["下緣 − 0.3 ATR 和「回檔一半旗竿」兩者中比較高的", "竿頂上方", "竿底"], 0, "先碰到哪一個，就代表旗形的前提不存在。"),
        SHARED[3],
    ],
    demo_steps=("找旗竿", "標出竿頂之後的旗面", "畫上下緣與確認價", "寫下失效價", "判斷決定日的狀態", "揭曉之後 30 根"),
    demo_text=_flag_demo,
    look_for=lambda ref: ("找找看有沒有一段很陡的急漲（急跌），後面接一段短而淺的整理；如果找不到，答案可能是沒有型態。" if ref is None else
                          "先找旗竿：哪一段在 15 根內走了很大一段？再看它後面的整理有沒有太深、太長。"),
    reversed_fix="回到「示範」比較多頭旗形與空頭旗形（旗竿的方向），再做 2 題實戰。",
    min_pivots=5, boundaries=True,
)

# ---- 第六課：矩形、突破與假突破 ------------------------------------------------------
def _rect_demo(ref: dict) -> list[str]:
    piv = "、".join(f"第 {i} 根 {p:.2f}" for i, p in zip(ref["pivots"], ref["pivot_prices"]))
    height = (ref["upper"] - ref["lower"]) / ref["atr"]
    d = ref.get("direction")
    if ref["status"].startswith("已確認"):
        brk = f"第 {ref['status_at']} 根收盤越過{'上' if d == 'up' else '下'}邊界 0.3 ATR，之後 3 根都沒有收回區間：這是**有效的突破**，方向{'向上' if d == 'up' else '向下'}。"
    elif ref["status"] == "已失效" and d:
        brk = f"第 {ref['status_at']} 根之前曾經收盤越過邊界，但 3 根內又收回區間：這是**假突破**。"
    elif ref["status"] == "已失效":
        brk = "最後一個轉折後 30 根都沒有收盤越過邊界，這個矩形已經失去意義。"
    else:
        brk = "到決定日為止還沒有收盤越過邊界：形成中。盤中的影線碰到邊界不算突破。"
    return [
        "先找一段**橫向整理**：價格在兩個價位之間來回，高點差不多高、低點差不多低。這代表買賣雙方暫時平衡。",
        f"四個轉折：{piv}。兩個高點、兩個低點各自相差不超過 0.75 ATR，所以上下兩條都是水平線。",
        f"上邊界 {ref['upper']:.2f}、下邊界 {ref['lower']:.2f}，區間 {height:.1f} ATR 寬（至少 2 ATR，太窄只是雜訊）。"
        f"矩形方向未定：上方確認價 {ref['confirm']:.2f}、下方確認價 {ref['invalid']:.2f}，兩個都要先寫好。",
        "**突破**＝收盤離開區間至少 0.3 ATR（不是盤中影線）。**假突破**＝突破後 3 根內收盤又回到區間裡——追價的人沒有接手，原本的平衡又回來了。",
        _status_text(ref) + " " + brk,
        "淡色是決定日之後的 30 根。突破有效之後也不保證會一直走下去；判斷的重點是「收盤」和「3 根內有沒有收回」。",
    ]


RECT = Lesson(
    key="rect", title="矩形與假突破", patterns=("rect",), neck_mode="none",
    heading="矩形、突破與假突破",
    teach=(f"- **矩形**：價格在水平的上下邊界之間來回，上下各至少碰兩次。代表買賣雙方在兩個價位暫時平衡。\n"
           f"- **突破**：收盤離開一個已經定義好的區間（矩形、三角形、頸線、前高前低），越過至少 {BREAK_ATR} ATR。**只看收盤**，盤中影線穿過去不算。\n"
           f"- **假突破**：收盤突破之後，{FAIL_BARS} 根內又收回原本的區間。常見的情況是突破那天量不大、收回時量增（不是必要條件）。\n"
           f"- **型態成立的條件**（本課的規則）：\n"
           f"  1. 兩個高點相差 ≤ {tri.FLAT_ATR:g} ATR、兩個低點相差 ≤ {tri.FLAT_ATR:g} ATR：上下兩條水平線（各取兩點平均）。\n"
           f"  2. 區間至少 {tri.MIN_HEIGHT_ATR:g} ATR 寬（太窄只是雜訊）；每段至少 {tri.MIN_LEG} 根、長短不超過 {tri.BALANCE} 倍；第一到最後一個轉折 {tri.MIN_SPAN}～{tri.MAX_SPAN} 根。\n"
           f"  3. **確認**：任一邊收盤越過 {BREAK_ATR} ATR，方向就是突破的方向。突破日量 ≥ {VOL_RATIO} 倍均量比較可信，沒有量增要記為「已確認但量未增」。\n"
           f"  4. **失效**：突破後 {FAIL_BARS} 根內收回區間（假突破）；或最後一個轉折後 {CONFIRM_BARS} 根都沒有突破。\n"
           "- **作答方式**：矩形方向未定——「確認價」填向上突破的價位、「失效價」填向下跌破的價位，並選突破方向。\n"
           "- **常見誤判**：只碰一次就畫邊界；用盤中影線當突破；把正常的回測（回到邊界附近但收盤沒有回到區間內）當成假突破。"),
    note="突破看起來很明確，但用本平台的真實資料看，突破後 3 根內收回的假突破並不少。這一課的重點是「收盤」與「突破後有沒有站穩」。",
    concepts=[
        ("pattern", "矩形的上下邊界是什麼樣子？", ["兩條水平線：高點差不多高、低點差不多低", "兩條向上傾斜的線", "一條斜線加一條水平線"], 0, "兩邊都水平才是矩形。"),
        ("pattern", "什麼是假突破？", [f"收盤突破後，{FAIL_BARS} 根內又收回區間", "盤中碰到邊界但收盤沒過", "突破後繼續往同方向走"], 0,
         "盤中碰到根本不算突破；突破後很快收回才是假突破。"),
        ("trend", "矩形突破之前，可以預先知道方向嗎？", ["不行：方向未定，兩個方向的條件都要寫", "一定往原來的趨勢方向", "一定向上"], 0, "預設方向是常見誤判。"),
        ("trend", "盤中最高價超過上邊界，但收盤在區間內，算突破嗎？", ["不算：本課只看收盤", "算", "要看成交量"], 0, "用盤中影線當突破是最常見的錯誤。"),
        ("sr", "矩形的上方確認價是？", [f"上邊界再往上 {BREAK_ATR} ATR，看收盤", "上邊界本身", "兩個高點中比較高的那個"], 0, "多留一點距離，減少假突破的誤判。"),
        SHARED[0], SHARED[1], SHARED[2],
        ("risk", "區間只有 1 ATR 寬，適合畫成矩形嗎？", [f"不適合：至少要 {tri.MIN_HEIGHT_ATR:g} ATR，太窄只是雜訊", "適合，越窄越好", "看心情"], 0, "太窄的區間，一般的波動就會碰到兩邊。"),
        SHARED[3],
    ],
    demo_steps=("找橫向整理", "標出兩個高點與兩個低點", "畫上下邊界與兩個確認價", "突破與假突破", "判斷決定日的狀態", "揭曉之後 30 根"),
    demo_text=_rect_demo,
    look_for=lambda ref: ("找找看最近有沒有一段在兩個價位之間來回的整理；如果找不到，答案可能是沒有型態。" if ref is None else
                          "分別比較兩個高點、兩個低點是不是差不多高；再看決定日之前有沒有收盤越過邊界、之後有沒有收回。"),
    reversed_fix="矩形沒有預設方向：回到「示範」看突破方向怎麼判斷。",
    min_pivots=4, boundaries=True,
)

LESSONS: dict[str, Lesson] = {"double": DOUBLE, "hs": HS, "tri": TRI, "wedge": WEDGE, "flag": FLAG, "rect": RECT}


# ---- 階段一階段考：六課的型態混在一起 ---------------------------------------------------
BOUNDARY_PREFIX = ("tri_", "wedge_", "flag_", "rect")
PIVOTS_NEEDED = {"double_bottom": 3, "double_top": 3, "hs_top": 5, "hs_bottom": 5, "flag_bull": 5, "flag_bear": 5}   # 其他（三角形、楔形、矩形）4 個

STAGE1 = Lesson(
    key="stage1", title="階段一階段考", patterns=tuple(p for L in LESSONS.values() for p in L.patterns), neck_mode="line",
    heading="", teach="", note="", concepts=[], demo_steps=(), demo_text=lambda ref: [], look_for=lambda ref: "",
    reversed_fix="回到對應課程的「示範」比較方向相反的兩種型態，再做 2 題實戰。", min_pivots=3, mixed=True,
)


def needs_boundaries(pattern: str | None) -> bool:
    return bool(pattern) and pattern.startswith(BOUNDARY_PREFIX)


def pivots_needed(pattern: str | None) -> int:
    return PIVOTS_NEEDED.get(pattern or "", 4 if needs_boundaries(pattern) else 3)
