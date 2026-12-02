"""技術分析學院各課的內容：教學文字、概念題、示範步驟、提示。

頁面流程（academy_ui）對每一課都一樣；新增一課只要在這裡加一筆 Lesson，並在題庫產生對應的題目。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from core.academy import hs, tri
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

    @property
    def tools(self) -> list[list[str]]:
        """標記圖的工具列：[鍵, 名稱, 種類]。"""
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

LESSONS: dict[str, Lesson] = {"double": DOUBLE, "hs": HS, "tri": TRI}
