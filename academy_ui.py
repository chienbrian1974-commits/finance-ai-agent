"""技術分析學院：雙底與雙頂（五步驟：教學 → 示範 → 實戰 → 考試 → 複習與能力）。

題目來自人工檢查過的真實歷史圖（data/academy/cases.json）；價格以決定日收盤＝100 換算，
評分全部由規則計算（core.academy.grading），學習紀錄存在這個瀏覽器工作階段，可以匯出／匯入。
"""
from __future__ import annotations

import random
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import academy_chart
from core.academy import cases as cs, grading as g, skills as sk
from core.academy.structure import BREAK_ATR, CONFIRM_BARS, FAIL_BARS, PRIOR_ATR, PRIOR_BARS, VOL_RATIO
from core.instruments import load_master
from core.net import log, memo
from design.components import card
from design.tokens import BLUE, up_down
from ui import load_prices

STEPS = ("1 教學", "2 示範", "3 實戰", "4 考試", "5 複習與能力")
LOG, CUR, RES, HINTS, T0 = "academy_log", "academy_cur", "academy_res", "academy_hints", "academy_t0"
EXAM_MIX = {"confirmed": 34, "failed": 21, "lookalike": 21, "forming": 9, "none": 15}   # 05：確認 40／失效 25／外觀像 25／形成中 10，另加沒有型態

# 概念題：每項能力 2 題，答題紀錄是「知道」層次的證據
CONCEPTS = [
    ("pattern", "雙底的「頸線」是哪一條？", ["兩個低點之間反彈的最高點，所畫的水平線", "第一個低點的水平線", "20 日均線"], 0,
     "頸線是兩個底中間那次反彈的高點；收盤越過它，型態才算確認。"),
    ("pattern", "雙頂的形狀比較像哪個字母？", ["M", "W", "V"], 0, "雙頂是兩個接近的高點、中間一個回檔低點，像 M；雙底像 W。"),
    ("trend", "兩個低點價位接近，但之前一路上漲，算雙底嗎？", ["不算：雙底是下跌之後的反轉型態，需要前置下跌", "算：只要兩個低點接近就是雙底", "要看成交量才知道"], 0,
     "反轉型態要有東西可以反轉。上漲途中的回檔出現兩個低點，比較像整理，不是雙底。"),
    ("trend", "本課的「前置趨勢」怎麼判斷？", [f"型態開始前 {PRIOR_BARS} 根，淨下跌（上漲）至少 {PRIOR_ATR:g} 個 ATR", "前一天是下跌", "只要均線向下就算"], 0,
     "用淨移動而不是只看高點到低點的距離，上漲途中的回檔才不會被誤認成下跌趨勢。"),
    ("sr", "雙底的「確認價」是？", [f"頸線再往上 {BREAK_ATR} 個 ATR，而且要看收盤", "頸線本身，盤中碰到就算", "第二個低點"], 0,
     "多留一點距離並且只看收盤，可以減少盤中假突破的誤判。"),
    ("sr", "為什麼距離都用 ATR 當單位？", ["不同股價、不同波動的股票，可以用同一把尺比較", "因為 ATR 可以預測漲跌", "交易所規定的"], 0,
     "ATR 是平均每天的波動幅度。100 元的股票差 2 元，和 10 元的股票差 2 元，意義完全不同。"),
    ("volume", "突破當天沒有放量，代表什麼？", ["仍然算突破，但可信度較低，狀態記為「已確認但量未增」", "型態一定失敗", "一定是假突破"], 0,
     "量能是輔助證據：有放量比較可信，沒有放量不等於失敗。"),
    ("volume", "放量突破之後，股價一定會漲嗎？", ["不一定；量能只提高可信度，不是保證", "一定會漲", "量越大漲越多"], 0,
     "本平台用真實資料檢查過：型態確認後仍有相當比例失敗。任何型態都不是保證。"),
    ("risk", "雙底的「失效價」放在哪裡？", ["較低的那個底再往下 0.5 ATR", "頸線上方", "第一個低點上方一點"], 0,
     "收盤跌破兩個底，代表這個「底」沒有守住，原本的判斷就不成立。"),
    ("risk", f"突破後 {FAIL_BARS} 根內，收盤又回到頸線內，代表？", ["假突破，判定為已失效", "還是已確認", f"要再等 {CONFIRM_BARS} 根才知道"], 0,
     "突破後很快收回，代表越過頸線的力量不足；本課把它當成失效。"),
]
# 重大錯誤對應的補強（05 第 6 節）
REMEDY = {"early_confirm": "回到「教學」複習狀態的判斷，再做 4 題實戰，特別留意「還沒收盤越過確認價」的題目。",
          "wrong_side": "複習失效價：雙底放在兩個底下方、雙頂放在兩個頂上方，再做 3 題實戰。",
          "reversed": "回到「示範」看一次雙底與雙頂的差別（W 與 M），再做 2 題實戰。",
          "no_invalid": "每一題都要先寫失效價：沒有失效條件的判斷，無法檢討對錯。",
          "no_prior": "複習前置趨勢，再做 3 題「外觀像但不成立」的實戰。",
          "predict": "說明只寫看到的證據與條件，不寫「一定、保證」。量能與型態都只是提高或降低可信度。"}


# ---- 資料 ------------------------------------------------------------------
def _prices(symbol: str) -> pd.DataFrame:
    m, code = symbol.split(":")
    inst = load_master()[m][code]
    return memo(("academy.prices", symbol), 3600, lambda: load_prices(inst, "5y").adjusted)


def _built(case_id: str) -> cs.Built | None:
    case = next((c for c in _bank() if c.id == case_id), None)
    if case is None:
        return None
    try:
        return memo(("academy.built", case_id), 3600, lambda: (cs.build(case, _prices(case.symbol)),))[0]
    except Exception as e:  # noqa: BLE001 - 資料來源暫時失敗：換一題
        log.warning("學院題目 %s 無法載入：%s", case_id, type(e).__name__)
        return None


def _bank() -> list[cs.Case]:
    return memo(("academy.bank",), 600, lambda: [c for c in cs.load() if c.reviewed and c.pattern in ("double_bottom", "double_top", "none")])


def _log() -> list[dict]:
    return st.session_state.setdefault(LOG, [])


def _seen() -> set[str]:
    return {e.get("case") for e in _log() if e.get("case")}


def _payload(b: cs.Built, version: str, *, exam: bool, readonly: bool = False, marks=None, ref=None, future: bool = False) -> dict:
    v, f = b.bars, b.future
    up, down = up_down("TW" if exam else b.case.symbol[:2])
    ratio = lambda x: [None if pd.isna(r) else round(float(r), 2) for r in (x["Volume"] / x["VOL20"])]   # noqa: E731
    col = lambda x, k: [round(float(y), 3) for y in x[k]]                                               # noqa: E731
    p = {"version": version, "o": col(v, "Open"), "h": col(v, "High"), "l": col(v, "Low"), "c": col(v, "Close"), "v": ratio(v),
         "atr": float(v["ATR"].iloc[-1]), "up": up, "down": down, "accent": BLUE, "readonly": readonly, "marks": marks or academy_chart.EMPTY}
    if future:
        p["future"] = {"o": col(f, "Open"), "h": col(f, "High"), "l": col(f, "Low"), "c": col(f, "Close"), "v": ratio(f)}
    if ref:
        p["ref"] = ref
    return p


def _pick(kind_pool: list[cs.Case], rnd: random.Random) -> str | None:
    """依序試，第一個能重建的題目（資料或規則變了就跳過）。"""
    pool = kind_pool[:]
    rnd.shuffle(pool)
    for c in pool[:6]:
        if _built(c.id) is not None:
            return c.id
    return None


# ---- 1 教學 ------------------------------------------------------------------
def _teach() -> None:
    with card("ac-teach"):
        st.markdown("#### 雙底（W）與雙頂（M）")
        st.markdown(
            f"- **雙底**：下跌一段之後，價格兩次跌到差不多的位置都被撐住（兩個「底」），中間有一次反彈。反彈的高點畫一條水平線，就是**頸線**。\n"
            f"- **雙頂**：上漲一段之後，兩次漲到差不多的位置都被壓回，是雙底的鏡像。\n"
            f"- **型態成立的條件**（本課的規則，全部用 ATR＝平均每日波動當尺）：\n"
            f"  1. 之前要有趨勢：型態開始前 {PRIOR_BARS} 根，淨下跌（雙頂是淨上漲）至少 {PRIOR_ATR:g} 個 ATR。\n"
            f"  2. 兩個底（頂）相差不超過 1 個 ATR，相隔 10～120 根；中間的反彈（回檔）兩段各至少 5 根。\n"
            f"  3. **確認**：第二個底之後 {CONFIRM_BARS} 根內，收盤越過頸線再多 {BREAK_ATR} 個 ATR。突破日成交量 ≥ {VOL_RATIO} 倍 20 日均量比較可信；沒有放量記為「已確認但量未增」。\n"
            f"  4. **失效**：收盤跌破較低的底再往下 0.5 ATR；或突破後 {FAIL_BARS} 根內收回頸線內（假突破）；或 {CONFIRM_BARS} 根內都沒有突破。\n"
            "- **五種狀態**：形成中、已確認、已確認但量未增、已失效、不成立（外觀像，但不符合上面的條件）。")
        st.info("用本平台的真實資料檢查過：雙底、雙頂確認後，仍有相當比例失敗，而且沒有可靠的方向優勢。"
                "這一課教的是「看懂結構、寫出條件與失效點」，不是用型態預測漲跌。", icon=":material/info:")
        st.caption("看不懂的名詞（ATR、頸線、成交量均量）可以到「名詞解釋」查。")
    st.markdown("#### 概念檢查")
    st.caption("答完送出才會顯示答案；每次送出都會記成「知道」層次的證據。")
    rnd = random.Random(st.session_state.get("academy_quiz_round", 0))
    order = list(range(len(CONCEPTS)))
    rnd.shuffle(order)
    with st.form("academy_quiz"):
        picks = {}
        for n, i in enumerate(order, 1):
            _, q, opts, _, _ = CONCEPTS[i]
            picks[i] = st.radio(f"{n}. {q}", opts, index=None, key=f"aq_{st.session_state.get('academy_quiz_round', 0)}_{i}")
        sent = st.form_submit_button("送出概念檢查", type="primary")
    if sent:
        if any(v is None for v in picks.values()):
            st.warning("還有題目沒有作答。")
            return
        out = []
        for i in order:
            skill, q, opts, ans, why = CONCEPTS[i]
            ok = picks[i] == opts[ans]
            _log().append(sk.concept(skill, f"double.{i}", ok))
            out.append((ok, f"{q}　{'答對' if ok else '答案是：' + opts[ans]}。{why}"))
        st.session_state["academy_quiz_last"] = out
    last = st.session_state.get("academy_quiz_last")
    if last:
        st.markdown(f"**上一次：答對 {sum(ok for ok, _ in last)} / {len(last)} 題。**")
        for ok, text in last:
            (st.success if ok else st.warning)(text)
        if st.button("再做一次（題目順序會改變）"):
            st.session_state["academy_quiz_round"] = st.session_state.get("academy_quiz_round", 0) + 1
            st.session_state.pop("academy_quiz_last", None)
            st.rerun()


# ---- 2 示範 ------------------------------------------------------------------
DEMO_STEPS = ("看前置趨勢", "標出兩個底與中間的高點", "畫頸線與確認價", "寫下失效價", "判斷決定日的狀態", "揭曉之後 30 根")


def _demo() -> None:
    bank = [c for c in _bank() if c.kind == "confirmed"]
    choices = {"雙底範例": next((c.id for c in bank if c.pattern == "double_bottom" and _built(c.id)), None),
               "雙頂範例": next((c.id for c in bank if c.pattern == "double_top" and _built(c.id)), None)}
    choices = {k: v for k, v in choices.items() if v}
    if not choices:
        st.info("示範題目暫時無法載入（資料來源沒有回應），請稍後再試。")
        return
    which = st.segmented_control("範例", list(choices), key="academy_demo_pick", default=list(choices)[0], label_visibility="collapsed") or list(choices)[0]
    b = _built(choices[which])
    ref = cs.shift_ref(b)
    k = st.session_state.setdefault("academy_demo_step", 0)
    k = min(k, len(DEMO_STEPS) - 1)
    c1, c2, c3 = st.columns([1, 3, 1])
    if c1.button("上一步", disabled=k == 0, width="stretch"):
        st.session_state["academy_demo_step"] = k - 1
        st.rerun()
    c2.markdown(f"**第 {k + 1} / {len(DEMO_STEPS)} 步：{DEMO_STEPS[k]}**")
    if c3.button("下一步", disabled=k == len(DEMO_STEPS) - 1, width="stretch", type="primary"):
        st.session_state["academy_demo_step"] = k + 1
        st.rerun()
    bottom = ref["pattern"] == "double_bottom"
    marks = {"pivots": [], "neck": None, "confirm": None, "invalid": None}
    if k >= 1:
        marks["pivots"] = [[i, p, kd] for i, p, kd in zip(ref["pivots"], ref["pivot_prices"], ("LHL" if bottom else "HLH"))]
    if k >= 2:
        marks["neck"], marks["confirm"] = ref["neck"], ref["confirm"]
    if k >= 3:
        marks["invalid"] = ref["invalid"]
    case = b.case
    st.caption(f"{case.symbol}　{case.start} 到 {case.decision}（價格以決定日收盤＝100 換算；下方是成交量相對 20 日均量的倍數）")
    academy_chart.render(_payload(b, f"demo-{case.id}", exam=False, readonly=True, marks=marks, future=k >= 5), key="academy_demo_chart")
    w, a = ("底", "下跌") if bottom else ("頂", "上漲")
    i1, i2, i3 = ref["pivots"]
    p1, p2, p3 = ref["pivot_prices"]
    text = [
        f"型態開始（第 {i1} 根）之前 {PRIOR_BARS} 根，價格淨{a}超過 {PRIOR_ATR:g} 個 ATR：有趨勢可以反轉，這是判斷型態的第一步。",
        f"第一個{w}在第 {i1} 根（{p1:.2f}），第二個{w}在第 {i3} 根（{p3:.2f}），相差 {abs(p1 - p3) / ref['atr']:.1f} 個 ATR（≤ 1），相隔 {i3 - i1} 根。中間的{'高點' if bottom else '低點'}在第 {i2} 根（{p2:.2f}）。",
        f"頸線＝第 {i2} 根的{'高點' if bottom else '低點'} {ref['neck']:.2f}。確認價＝頸線{'＋' if bottom else '－'} {BREAK_ATR} ATR＝{ref['confirm']:.2f}，要看**收盤**。",
        f"失效價＝較{'低的底 − ' if bottom else '高的頂 ＋ '}0.5 ATR＝{ref['invalid']:.2f}。收盤越過這裡，就承認判斷錯了。",
        f"決定日狀態：**{ref['status']}**。" + (f"第 {ref['status_at']} 根收盤越過確認價，" + ("當天量 ≥ 1.3 倍均量。" if ref["volume_ok"] else "但當天量不到 1.3 倍均量。") if ref["status_at"] is not None and ref["status"].startswith("已確認") else ""),
        "淡色是決定日之後的 30 根。型態確認後，接下來的走勢有好有壞——所以每一次判斷都要先寫好失效價。",
    ]
    with card("ac-demo-why"):
        st.markdown(f"**為什麼**：{text[k]}")


# ---- 3 實戰／4 考試 ------------------------------------------------------------
def _new_question(mode: str) -> None:
    rnd = random.Random(time.time_ns())
    seen = _seen()
    bank = [c for c in _bank() if c.id not in seen] if mode == "exam" else _bank()
    if mode == "exam":
        kind = rnd.choices(list(EXAM_MIX), weights=list(EXAM_MIX.values()))[0]
        cid = _pick([c for c in bank if c.kind == kind], rnd) or _pick(bank, rnd)
    else:
        cid = _pick(bank, rnd)
    st.session_state.setdefault(CUR, {})[mode] = cid
    st.session_state.setdefault(RES, {}).pop(mode, None)
    st.session_state.setdefault(T0, {})[mode] = time.time()


def _answer_form(mode: str, b: cs.Built, marks: dict) -> g.Answer | None:
    key = f"{mode}_{b.case.id}"
    pat = st.radio("型態", list(g.PATTERNS), format_func=g.PATTERNS.get, index=None, horizontal=True, key=f"pat_{key}")
    status = st.radio("決定日的狀態", g.STATUSES, index=None, horizontal=True, key=f"st_{key}", disabled=pat == g.NONE,
                      help="選「沒有可確認的型態」時不用選狀態")
    c1, c2 = st.columns(2)
    slope = c1.radio("頸線的方向", g.SLOPES, index=None, horizontal=True, key=f"sl_{key}")
    rule = c2.radio("怎樣才算突破", g.RULES, index=None, horizontal=True, key=f"ru_{key}")
    vol = c1.radio("突破當天的量", g.VOLUME, index=None, key=f"vo_{key}")
    role = c2.radio("量能的角色", g.ROLES, index=None, key=f"ro_{key}")
    st.markdown("**證據**（勾選在這張圖上成立的，2～4 項）")
    evs = g.evidence_list(pat if pat in ("double_bottom", "double_top") else "double_bottom")
    cols = st.columns(2)
    chosen = {e.id for n, e in enumerate(evs) if cols[n % 2].checkbox(e.text, key=f"ev_{key}_{e.id}")}
    note = st.text_input("一句話說明（只寫看到的證據與條件）", key=f"nt_{key}", max_chars=200)
    st.caption("圖上標的：" + ("、".join(f"{k}{n} 第 {i} 根 {p:.2f}" for i, p, k, n in _numbered(marks["pivots"])) or "還沒有轉折點")
               + "；" + "、".join(f"{t} {'—' if marks[k] is None else f'{marks[k]:.2f}'}" for k, t in (("neck", "頸線"), ("confirm", "確認價"), ("invalid", "失效價"))))
    missing = [t for ok, t in ((pat is not None, "型態"), (pat == g.NONE or status is not None, "狀態"),
                               (pat == g.NONE or marks["invalid"] is not None, "失效價（在圖上用「失效價」工具點）"),
                               (pat == g.NONE or len(marks["pivots"]) >= 3, "至少 3 個轉折點")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    return g.Answer(pattern=pat, status=None if pat == g.NONE else status, pivots=[(i, p) for i, p, _ in marks["pivots"]], neck=marks["neck"],
                    slope=slope, confirm=marks["confirm"], rule=rule, volume=vol, role=role, invalid=marks["invalid"], evidence=chosen, note=note)


def _numbered(pivots):
    """高點、低點各自編號（L1、H1、L2），和圖上的標籤一致。"""
    cnt = {"H": 0, "L": 0}
    for i, p, k in pivots:
        cnt[k] += 1
        yield i, p, k, cnt[k]


def _hints(b: cs.Built) -> int:
    used = st.session_state.setdefault(HINTS, {}).get(b.case.id, 0)
    ref = cs.shift_ref(b)
    tips = []
    if ref is None:
        tips = ["先看整張圖的大方向：最近 80 根有沒有「下跌後兩次止跌」或「上漲後兩次受壓」的結構？", "找找看有沒有兩個價位接近、相隔 10 根以上的低點（高點）；如果找不到，答案可能是沒有型態。"]
    else:
        a, c = ref["pivots"][0], ref["pivots"][2]
        tips = [f"先看第 {max(0, a - 8)}～{min(len(b.bars) - 1, c + 8)} 根之間。", "找兩個價位接近的" + ("谷底" if ref["pattern"] == "double_bottom" else "高點") + "，再檢查它們之前有沒有明顯的趨勢。"]
    for t in tips[:used]:
        st.info(t, icon=":material/lightbulb:")
    if used < g.MAX_HINTS:
        st.button(f"看提示（還有 {g.MAX_HINTS - used} 次，每次 −{g.HINT_COST} 分）", key=f"hint_{b.case.id}", on_click=_use_hint, args=(b.case.id,))
    return used


def _use_hint(case_id: str) -> None:
    h = st.session_state.setdefault(HINTS, {})
    h[case_id] = min(g.MAX_HINTS, h.get(case_id, 0) + 1)


def _review(mode: str, b: cs.Built, res: dict) -> None:
    """作答後：分數、逐項說明、重大錯誤與補強、參考答案疊在同一張圖。"""
    r: g.Result = res["result"]
    case = b.case
    ref = cs.shift_ref(b)
    c1, c2, c3 = st.columns(3)
    c1.metric("總分", f"{r.total:g} / 100")
    c2.metric("結果", "通過" if r.passed else "需要補考" if r.major else "未達 80 分")
    c3.metric("作答時間", f"{res['seconds'] / 60:.1f} 分鐘")
    if r.penalty:
        st.caption(f"使用 {r.hints} 次提示，扣 {r.penalty} 分（只影響練習分數）。")
    for m in r.major:
        st.error(f"重大觀念錯誤：{g.MAJOR[m][0]}。補強：{REMEDY[m]}", icon=":material/error:")
    st.markdown(f"**這張圖是**：{case.symbol}，{case.start} 到 {case.decision}。參考答案：**{g.PATTERNS[ref['pattern'] if ref and ref['valid'] else g.NONE]}**"
                + (f"，狀態「{ref['status']}」" if ref and ref["valid"] else "")
                + (f"（不成立的原因：{'；'.join(ref['reasons'])}）" if ref and not ref["valid"] else ""))
    academy_chart.render(_payload(b, f"rev-{mode}-{case.id}", exam=mode == "exam", readonly=True, marks=res["marks"], ref=ref, future=True),
                         key=f"academy_{mode}_review_chart")
    st.caption("實線箭頭與實線是你的標記；圓點與虛線是參考答案；淡色 K 線是決定日之後的 30 根。")
    rows = [{"項目": f"{it.section}：{it.label}", "得分": f"{it.got:g} / {it.full:g}" if it.full else f"{it.got:g}", "說明": it.why} for it in r.items]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with st.expander("證據清單在這張圖上的對錯"):
        evs = g.evidence_list(ref["pattern"] if ref else "double_bottom")
        st.dataframe(pd.DataFrame([{"證據": e.text, "在圖上成立": "是" if r.truth.get(e.id) else "否"} for e in evs]), hide_index=True, width="stretch")


@st.fragment
def _question(mode: str) -> None:
    cur = st.session_state.setdefault(CUR, {}).get(mode)
    exam = mode == "exam"
    if cur is None:
        st.markdown("考試題目是**沒做過**的真實歷史圖，股票與日期隱藏，價格以決定日收盤＝100 換算；沒有提示，送出後才評分。"
                    if exam else "實戰題目會顯示股票與日期；最多 2 次提示，提示會扣練習分數。")
        st.button("開始考試" if exam else "出一題", type="primary", key=f"start_{mode}", on_click=_new_question, args=(mode,))
        return
    b = _built(cur)
    if b is None:
        st.warning("這一題暫時無法載入（資料來源沒有回應或資料已更新），請換一題。")
        st.button("換一題", key=f"swap_{mode}", on_click=_new_question, args=(mode,))
        return
    res = st.session_state.setdefault(RES, {}).get(mode)
    if res and res["case"] == cur:
        _review(mode, b, res)
        st.button("下一題" if not exam else "再考一題（會換沒做過的圖）", type="primary", key=f"next_{mode}", on_click=_new_question, args=(mode,))
        return
    case = b.case
    st.caption(("考試題目（股票與日期在送出後公開）" if exam else f"{case.symbol}　{case.start} 到 {case.decision}")
               + "　價格以決定日收盤＝100 換算；下方是成交量相對 20 日均量的倍數。")
    with st.expander("怎麼標？", expanded=False):
        st.markdown("1. 選「轉折點」，點 K 線：會自動對齊那根的最高或最低價；再點一次可以移除，‹ › 可以前後移一根。\n"
                    "2. 選「頸線」「確認價」「失效價」，點圖上的價位；靠近已標的轉折點會自動對齊，▲▼ 可以微調。\n"
                    "3. 在下面填狀態、量能與證據，送出。手機上可以左右拖曳圖表，用兩指縮放。")
    marks = academy_chart.render(_payload(b, f"{mode}-{case.id}", exam=exam), key=f"academy_{mode}_chart")
    hints = 0 if exam else _hints(b)
    ans = _answer_form(mode, b, marks)
    if ans is None:
        return
    result = g.grade(ans, cs.shift_ref(b), b.bars, hints=hints)
    secs = time.time() - st.session_state.get(T0, {}).get(mode, time.time())
    entry = sk.attempt(mode if exam else "practice", case.id, case.symbol, result)
    entry["seconds"] = round(secs)
    _log().append(entry)
    st.session_state[RES][mode] = {"case": cur, "result": result, "marks": marks, "seconds": secs}
    st.rerun()


# ---- 5 複習與能力 ----------------------------------------------------------------
def _skills() -> None:
    lv = sk.levels(_log())
    st.markdown("#### 我的能力")
    st.caption("三個層次要依序達成：知道（概念題）→ 能解釋（練習 ≥ 16/20 三次、提示 ≤ 1）→ 能應用（考試 ≥ 16/20、3 張不同的圖、至少 2 檔股票、最近 5 次沒有相關的重大錯誤）。"
               "不提供綜合分數。")
    mark = lambda ok: "達成" if ok else "—"   # noqa: E731
    rows = [{"能力": sk.SKILLS[k], "知道": mark(v.know), "能解釋": mark(v.explain), "能應用": mark(v.apply) + ("（需要複習）" if v.stale else ""),
             "下一步": v.next_step} for k, v in lv.items()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    att = [e for e in _log() if e["type"] in ("practice", "exam")]
    if att:
        st.markdown("#### 最近的作答")
        st.dataframe(pd.DataFrame([{"時間": e["at"].replace("T", " "), "類型": "考試" if e["type"] == "exam" else "實戰", "題目": e["case"],
                                    "總分": e["total"], "重大錯誤": "、".join(g.MAJOR[m][0] for m in e["major"]) or "—"} for e in reversed(att[-10:])]),
                     hide_index=True, width="stretch")
        todo = list(dict.fromkeys(m for e in att[-5:] for m in e["major"]))
        if todo:
            st.markdown("**建議補強**")
            for m in todo:
                st.markdown(f"- {g.MAJOR[m][0]}：{REMEDY[m]}")
    else:
        st.caption("還沒有實戰或考試紀錄。")
    st.markdown("#### 保存學習紀錄")
    st.caption("紀錄目前只存在這個瀏覽器分頁；關掉分頁或重新整理後會消失。請下載保存，下次再上傳接續。")
    c1, c2 = st.columns(2)
    c1.download_button("下載學習紀錄（JSON）", sk.dump(_log()), file_name=f"tradepilot-academy-{datetime.now():%Y%m%d}.json",
                       mime="application/json", width="stretch", disabled=not _log())
    up = c2.file_uploader("上傳學習紀錄", type=["json"], key="academy_upload", label_visibility="collapsed")
    if up is not None and st.session_state.get("academy_upload_done") != up.file_id:
        try:
            got = sk.load(up.getvalue().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            st.error(f"無法匯入：{e}")
        else:
            st.session_state[LOG] = sk.merge(_log(), got)
            st.session_state["academy_upload_done"] = up.file_id
            st.success(f"已匯入 {len(got)} 筆紀錄。")
            st.rerun()


def render_academy() -> None:
    with card("ac-goal"):
        st.markdown("**技術分析學院・第一課：雙底與雙頂**　學會在真實圖表上標出結構、寫出確認與失效條件。"
                    "評分由固定規則計算，每一分都有理由；不教預測漲跌，不構成投資建議。")
    step = st.segmented_control("步驟", STEPS, key="academy_step", default=STEPS[0], label_visibility="collapsed") or STEPS[0]
    if step == STEPS[0]:
        _teach()
    elif step == STEPS[1]:
        _demo()
    elif step == STEPS[2]:
        _question("practice")
    elif step == STEPS[3]:
        _question("exam")
    else:
        _skills()
