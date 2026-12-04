"""技術分析學院（每課五步驟：教學 → 示範 → 實戰 → 考試 → 複習與能力）。課程內容在 academy_lessons。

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
import academy_store
from core.academy import cases as cs, grading as g, mtf as mf, skills as sk, tline as tl, trend as tr, vol as vo, zone as zn
from academy_lessons import LESSONS, STAGE1, STAGE1_LESSONS, Lesson, needs_boundaries, pivots_needed
from core.instruments import load_master
from core.net import log, memo
from design.components import card
from design.tokens import BLUE, up_down
from ui import load_prices

STEPS = ("1 教學", "2 示範", "3 實戰", "4 考試", "5 複習與能力")
LOG, CUR, RES, HINTS, T0 = "academy_log", "academy_cur", "academy_res", "academy_hints", "academy_t0"
EXAM_MIX = {"confirmed": 34, "failed": 21, "lookalike": 21, "forming": 9, "none": 15}   # 05：確認 40／失效 25／外觀像 25／形成中 10，另加沒有型態

# 重大錯誤對應的補強（05 第 6 節）
REMEDY = {"early_confirm": "回到「教學」複習狀態的判斷，再做 4 題實戰，特別留意「還沒收盤越過確認價」的題目。",
          "wrong_side": "複習失效價：向上突破的型態放在確認價下方、向下突破的放在上方（看錯時才會碰到的位置），再做 3 題實戰。",
          "reversed": "",   # 每課不同：Lesson.reversed_fix
          "no_invalid": "每一題都要先寫失效價：沒有失效條件的判斷，無法檢討對錯。",
          "no_prior": "複習前置趨勢，再做 3 題「外觀像但不成立」的實戰。",
          "predict": "說明只寫看到的證據與條件，不寫「一定、保證」。量能與型態都只是提高或降低可信度。"}


# ---- 資料 ------------------------------------------------------------------
def _prices(symbol: str) -> pd.DataFrame:
    m, code = symbol.split(":")
    inst = load_master()[m][code]
    return memo(("academy.prices", symbol), 3600, lambda: load_prices(inst, "5y").adjusted)


def _built(case_id: str) -> cs.Built | None:
    case = next((c for c in _all() if c.id == case_id), None)
    if case is None:
        return None
    try:
        return memo(("academy.built", case_id), 3600, lambda: (cs.build(case, _prices(case.symbol)),))[0]
    except Exception as e:  # noqa: BLE001 - 資料來源暫時失敗：換一題
        log.warning("學院題目 %s 無法載入：%s", case_id, type(e).__name__)
        return None


def _all() -> list[cs.Case]:
    return memo(("academy.bank",), 600, lambda: [c for c in cs.load() if c.reviewed])


def _bank(L: Lesson) -> list[cs.Case]:
    return [c for c in _all() if c.lesson == L.key and c.pattern in L.patterns + ("none",)]


def _log() -> list[dict]:
    return st.session_state.setdefault(LOG, [])


def _seen() -> set[str]:
    return {e.get("case") for e in _log() if e.get("case")}


def _payload(b: cs.Built, version: str, L: Lesson, *, exam: bool, readonly: bool = False, marks=None, ref=None, future: bool = False) -> dict:
    v, f = b.bars, b.future
    up, down = up_down("TW" if exam else b.case.symbol[:2])
    ratio = lambda x: [None if pd.isna(r) else round(float(r), 2) for r in (x["Volume"] / x["VOL20"])]   # noqa: E731
    col = lambda x, k: [round(float(y), 3) for y in x[k]]                                               # noqa: E731
    p = {"version": version, "o": col(v, "Open"), "h": col(v, "High"), "l": col(v, "Low"), "c": col(v, "Close"), "v": ratio(v),
         "atr": float(v["ATR"].iloc[-1]), "up": up, "down": down, "accent": BLUE, "readonly": readonly, "marks": marks or academy_chart.EMPTY,
         "neck_mode": L.neck_mode, "tools": L.tools, "vol_pane": 0.6 if L.kind == "vol" else 0.28}
    if future:
        p["future"] = {"o": col(f, "Open"), "h": col(f, "High"), "l": col(f, "Low"), "c": col(f, "Close"), "v": ratio(f)}
    if ref:
        p["ref"] = ref
    return p


def _weekly_built(b: cs.Built) -> cs.Built:
    """多週期題的週線：決定日為止的週 K，用同一個比例換算（決定日收盤＝100）。"""
    w = b.ref.week_df.copy()
    w[["Open", "High", "Low", "Close", "ATR"]] *= b.scale
    return cs.Built(b.case, w, w.iloc[0:0], None, b.scale, 0)


def _mtf_charts(L: Lesson, b: cs.Built, version: str, key: str, *, week_marks=None, day_marks=None, ref=None, future=False, exam=False) -> None:
    r = cs.shift_ref(b)
    st.markdown("**週線**（最近兩年，一根＝一週）")
    wref = {"pivots": r["week_pivots"], "pivot_prices": r["week_prices"]} if ref else None
    academy_chart.render(_payload(_weekly_built(b), f"w-{version}", L, exam=exam, readonly=True, marks=week_marks, ref=wref), key=f"{key}_w")
    st.markdown("**日線**（最近 160 根）")
    academy_chart.render(_payload(b, f"d-{version}", L, exam=exam, readonly=True, marks=day_marks, ref=ref, future=future), key=f"{key}_d")


def _pick(kind_pool: list[cs.Case], rnd: random.Random) -> str | None:
    """依序試，第一個能重建的題目（資料或規則變了就跳過）。"""
    pool = kind_pool[:]
    rnd.shuffle(pool)
    for c in pool[:6]:
        if _built(c.id) is not None:
            return c.id
    return None


# ---- 1 教學 ------------------------------------------------------------------
def _teach(L: Lesson) -> None:
    with card("ac-teach"):
        st.markdown(f"#### {L.heading}")
        st.markdown(L.teach)
        st.info(L.note, icon=":material/info:")
        st.caption("看不懂的名詞（ATR、頸線、成交量均量）可以到「名詞解釋」查。")
    st.markdown("#### 概念檢查")
    st.caption("答完送出才會顯示答案；每次送出都會記成「知道」層次的證據。")
    rk, lk = f"academy_quiz_round_{L.key}", f"academy_quiz_last_{L.key}"
    rnd = random.Random(st.session_state.get(rk, 0))
    order = list(range(len(L.concepts)))
    rnd.shuffle(order)
    with st.form(f"academy_quiz_{L.key}"):
        picks = {}
        for n, i in enumerate(order, 1):
            _, q, opts, _, _ = L.concepts[i]
            shown = opts[:]                                   # 選項順序每一輪打亂（正解不會固定在第一個）
            random.Random(f"{L.key}-{st.session_state.get(rk, 0)}-{i}").shuffle(shown)
            picks[i] = st.radio(f"{n}. {q}", shown, index=None, key=f"aq_{L.key}_{st.session_state.get(rk, 0)}_{i}")
        sent = st.form_submit_button("送出概念檢查", type="primary")
    if sent:
        if any(v is None for v in picks.values()):
            st.warning("還有題目沒有作答。")
            return
        out = []
        for i in order:
            skill, q, opts, ans, why = L.concepts[i]
            ok = picks[i] == opts[ans]
            _log().append(sk.concept(skill, f"{L.key}.{i}", ok))
            out.append((ok, f"{q}　{'答對' if ok else '答案是：' + opts[ans]}。{why}"))
        st.session_state[lk] = out
    last = st.session_state.get(lk)
    if last:
        st.markdown(f"**上一次：答對 {sum(ok for ok, _ in last)} / {len(last)} 題。**")
        for ok, text in last:
            (st.success if ok else st.warning)(text)
        if st.button("再做一次（題目順序會改變）", key=f"again_{L.key}"):
            st.session_state[rk] = st.session_state.get(rk, 0) + 1
            st.session_state.pop(lk, None)
            st.rerun()


# ---- 2 示範 ------------------------------------------------------------------
def _demo_case(L: Lesson, pool: list[cs.Case]) -> str | None:
    """示範用的題目。有上下邊界的型態挑決定日時兩條邊界還離得夠遠的（太靠近尖端的突破可信度低，不適合當示範）。"""
    if not L.boundaries:
        return next((c.id for c in pool if _built(c.id)), None)
    best, gap = None, -1.0
    for c in pool[:8]:
        b = _built(c.id)
        r = cs.shift_ref(b) if b else None
        if r and r.get("upper") is not None and (w := (r["upper"] - r["lower"]) / r["atr"]) > gap:
            best, gap = c.id, w
    return best


def _demo(L: Lesson) -> None:
    if L.kind == "trend":
        choices = {f"{cs.TREND_KINDS[k]}範例": _demo_case(L, [c for c in _bank(L) if c.kind == k]) for k in ("up", "down", "range")}
    elif L.kind == "mtf":
        choices = {f"{name}範例": _demo_case(L, [c for c in _bank(L) if c.kind == k]) for k, name in cs.MTF_KINDS.items()}
    elif L.kind == "vol":
        choices = {f"{name}範例": _demo_case(L, [c for c in _bank(L) if c.kind == k]) for k, name in cs.VOL_KINDS.items()}
    elif L.kind == "zone":
        choices = {"支撐範例": _demo_case(L, [c for c in _bank(L) if c.kind == "support"]),
                   "壓力範例": _demo_case(L, [c for c in _bank(L) if c.kind == "resistance"]),
                   "角色互換範例": _demo_case(L, [c for c in _bank(L) if c.kind == "flip_support"])}
    elif L.kind == "tline":
        ok = [c for c in _bank(L) if c.kind == "line_ok"]
        choices = {"上升趨勢線範例": _demo_case(L, [c for c in ok if "上升" in _tline_dir(c)]),
                   "下降趨勢線範例": _demo_case(L, [c for c in ok if "下降" in _tline_dir(c)]),
                   "被突破的趨勢線範例": _demo_case(L, [c for c in _bank(L) if c.kind == "line_broken"])}
    else:
        bank = [c for c in _bank(L) if c.kind == "confirmed"]
        choices = {f"{g.PATTERNS[p]}範例": _demo_case(L, [c for c in bank if c.pattern == p]) for p in L.patterns}
    choices = {k: v for k, v in choices.items() if v}
    if not choices:
        st.info("示範題目暫時無法載入（資料來源沒有回應），請稍後再試。")
        return
    which = st.segmented_control("範例", list(choices), key=f"academy_demo_pick_{L.key}", default=list(choices)[0], label_visibility="collapsed") or list(choices)[0]
    b = _built(choices[which])
    ref = cs.shift_ref(b)
    sk_key = f"academy_demo_step_{L.key}"
    k = min(st.session_state.setdefault(sk_key, 0), len(L.demo_steps) - 1)
    c1, c2, c3 = st.columns([1, 3, 1])
    if c1.button("上一步", disabled=k == 0, width="stretch", key=f"prev_{L.key}"):
        st.session_state[sk_key] = k - 1
        st.rerun()
    c2.markdown(f"**第 {k + 1} / {len(L.demo_steps)} 步：{L.demo_steps[k]}**")
    if c3.button("下一步", disabled=k == len(L.demo_steps) - 1, width="stretch", type="primary", key=f"next_{L.key}"):
        st.session_state[sk_key] = k + 1
        st.rerun()
    if L.kind == "mtf":
        wm, dm = dict(academy_chart.EMPTY), dict(academy_chart.EMPTY)
        if k >= 1:
            wm["pivots"] = [[i, p, kd] for i, p, kd in zip(ref["week_pivots"], ref["week_prices"], ref["week_kinds"])]
        if k >= 3:
            dm["pivots"] = [[i, p, kd] for i, p, kd in zip(ref["pivots"], ref["pivot_prices"], ref["kinds"])]
        st.caption(f"{b.case.symbol}　到 {b.case.decision} 為止（價格以決定日收盤＝100 換算）")
        _mtf_charts(L, b, f"demo-{b.case.id}-{k}", f"academy_demo_{L.key}", week_marks=wm, day_marks=dm, future=k >= 5)
        with card("ac-demo-why"):
            st.markdown(f"**為什麼**：{L.demo_text(ref)[k]}")
        return
    marks = dict(academy_chart.EMPTY)
    if L.kind in ("zone", "vol"):
        pass
    elif k >= 1 and L.kind == "tline":
        marks["pivots"] = [[i, p, kd] for i, p, kd in zip(ref["pivots"][:2], ref["pivot_prices"][:2], ("L", "L") if ref["direction"] == "上升趨勢線" else ("H", "H"))]
    elif k >= 1:
        marks["pivots"] = [[i, p, kd] for i, p, kd in zip(ref["pivots"], ref["pivot_prices"], b.case.kinds or cs.PATTERNS[ref["pattern"]][2])]
    if L.kind in ("zone", "vol"):
        if k >= 1:
            marks["pivots"] = [[i, p, kd] for i, p, kd in zip(ref["pivots"], ref["pivot_prices"], ref["kinds"])]
    if L.kind == "vol":
        pass                                   # 量價課只標轉折，量看下方的量柱
    elif L.kind == "zone":
        if k >= 2:
            marks["confirm"], marks["invalid"] = ref["upper"], ref["lower"]
    elif L.kind == "tline":
        if k >= 2:
            marks["lower_line"] = ref["lower_pts"]
        if k >= 3:
            marks["upper_line"] = ref["upper_pts"]
    elif L.kind == "trend":
        if k >= 3 and ref["invalid"] is not None:
            marks["invalid"] = ref["invalid"]
    elif k >= 2:
        if L.boundaries:
            marks["upper_line"], marks["lower_line"] = ref["upper_pts"], ref["lower_pts"]
        elif L.neck_mode == "line" and ref.get("neck_pts"):
            marks["neck_line"] = ref["neck_pts"]
        else:
            marks["neck"] = ref["neck"]
        marks["confirm"] = ref["confirm"]
    if k >= 3 and L.kind == "pattern":
        marks["invalid"] = ref["invalid"]
    case = b.case
    st.caption(f"{case.symbol}　{case.start} 到 {case.decision}（價格以決定日收盤＝100 換算；下方是成交量相對 20 日均量的倍數）")
    academy_chart.render(_payload(b, f"demo-{case.id}", L, exam=False, readonly=True, marks=marks, future=k >= 5), key=f"academy_demo_chart_{L.key}")
    with card("ac-demo-why"):
        st.markdown(f"**為什麼**：{L.demo_text(ref)[k]}")


# ---- 3 實戰／4 考試 ------------------------------------------------------------
def _slot(L: Lesson, mode: str) -> str:
    return f"{L.key}:{mode}"


def _new_question(L: Lesson, mode: str) -> None:
    rnd = random.Random(time.time_ns())
    seen = _seen()
    bank = [c for c in _bank(L) if c.id not in seen] if mode == "exam" else _bank(L)
    if mode == "exam":
        kind = rnd.choices(list(EXAM_MIX), weights=list(EXAM_MIX.values()))[0]
        cid = _pick([c for c in bank if c.kind == kind], rnd) or _pick(bank, rnd)
    else:
        cid = _pick(bank, rnd)
    st.session_state.setdefault(CUR, {})[_slot(L, mode)] = cid
    st.session_state.setdefault(RES, {}).pop(_slot(L, mode), None)
    st.session_state.setdefault(T0, {})[_slot(L, mode)] = time.time()


def _answer_form(L: Lesson, mode: str, b: cs.Built, marks: dict) -> g.Answer | None:
    key = f"{mode}_{b.case.id}"
    pat = st.radio("型態", [*L.patterns, g.NONE], format_func=g.PATTERNS.get, index=None, horizontal=True, key=f"pat_{key}")
    status = st.radio("決定日的狀態", g.STATUSES, index=None, horizontal=True, key=f"st_{key}", disabled=pat == g.NONE,
                      help="選「沒有可確認的型態」時不用選狀態")
    c1, c2 = st.columns(2)
    slope = up_s = lo_s = direction = None
    bnd = L.boundaries or (L.mixed and needs_boundaries(pat))       # 階段考：依選的型態決定要填頸線還是上下邊界
    need = pivots_needed(pat) if L.mixed else L.min_pivots
    if bnd:
        up_s = c1.radio("上邊界的方向", g.SLOPES, index=None, horizontal=True, key=f"us_{key}")
        lo_s = c2.radio("下邊界的方向", g.SLOPES, index=None, horizontal=True, key=f"ls_{key}")
        direction = c1.radio("突破方向", g.DIRECTIONS, index=None, horizontal=True, key=f"dr_{key}", disabled=pat == g.NONE)
    else:
        slope = c1.radio("頸線的方向", g.SLOPES, index=None, horizontal=True, key=f"sl_{key}")
    rule = c2.radio("怎樣才算突破", g.RULES, index=None, horizontal=True, key=f"ru_{key}")
    vol = c1.radio("突破當天的量", g.VOLUME, index=None, key=f"vo_{key}")
    role = c2.radio("量能的角色", g.ROLES, index=None, key=f"ro_{key}")
    st.markdown("**證據**（勾選在這張圖上成立的，2～4 項）")
    evs = g.evidence_list(pat if pat in L.patterns else L.patterns[0])
    cols = st.columns(2)
    chosen = {e.id for n, e in enumerate(evs) if cols[n % 2].checkbox(e.text, key=f"ev_{key}_{e.id}")}
    note = st.text_input("一句話說明（只寫看到的證據與條件）", key=f"nt_{key}", max_chars=200)
    at = len(b.bars) - 1
    neck = None if bnd else academy_chart.neck_value(marks, at)
    upper, lower = (academy_chart.line_value(marks, "upper", at), academy_chart.line_value(marks, "lower", at)) if bnd else (None, None)
    shown = {"neck": neck, "upper": upper, "lower": lower, "confirm": marks["confirm"], "invalid": marks["invalid"]}
    items = ((("upper", "上邊界（決定日）"), ("lower", "下邊界（決定日）")) if bnd
             else (("neck", "頸線（決定日的位置）" if L.neck_mode == "line" else "頸線"),)) + (("confirm", "確認價"), ("invalid", "失效價"))
    st.caption("圖上標的：" + ("、".join(f"{k}{n} 第 {i} 根 {p:.2f}" for i, p, k, n in _numbered(marks["pivots"])) or "還沒有轉折點")
               + "；" + "、".join(f"{t} {'—' if shown[k] is None else f'{shown[k]:.2f}'}" for k, t in items))
    missing = [t for ok, t in ((pat is not None, "型態"), (pat == g.NONE or status is not None, "狀態"),
                               (pat == g.NONE or marks["invalid"] is not None, "失效價（在圖上用「失效價」工具點）"),
                               (pat == g.NONE or len(marks["pivots"]) >= need, f"至少 {need} 個轉折點")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    return g.Answer(pattern=pat, status=None if pat == g.NONE else status, pivots=[(i, p) for i, p, _ in marks["pivots"]], neck=neck,
                    slope=slope, confirm=marks["confirm"], rule=rule, volume=vol, role=role, invalid=marks["invalid"], evidence=chosen, note=note,
                    upper=upper, lower=lower, upper_slope=up_s, lower_slope=lo_s, direction=None if pat == g.NONE else direction)


def _trend_form(L: Lesson, mode: str, b: cs.Built, marks: dict) -> tr.TrendAnswer | None:
    key = f"{mode}_{b.case.id}"
    c1, c2 = st.columns(2)
    state = c1.radio("決定日的趨勢", tr.STATES, index=None, key=f"ts_{key}")
    phase = c2.radio("目前的階段（盤整或趨勢被破壞時不用選）", tr.PHASES, index=None, horizontal=True, key=f"tp_{key}",
                     disabled=state in (None, "盤整", "上升趨勢被破壞", "下降趨勢被破壞"))
    st.markdown("**證據**（勾選在這張圖上成立的）")
    cols = st.columns(2)
    chosen = {k for n, (k, text) in enumerate(tr.EVIDENCE) if cols[n % 2].checkbox(text, key=f"tev_{key}_{k}")}
    risk = st.radio("什麼情況代表這個判斷錯了？", tr.RISKS, index=None, key=f"tr_{key}")
    note = st.text_input("一句話說明（只寫看到的結構與條件）", key=f"tn_{key}", max_chars=200)
    st.caption("圖上標的：" + ("、".join(f"{k}{n} 第 {i} 根 {p:.2f}" for i, p, k, n in _numbered(marks["pivots"])) or "還沒有轉折點")
               + f"；關鍵價位 {'—' if marks['invalid'] is None else f'{marks["invalid"]:.2f}'}")
    missing = [t for ok, t in ((state is not None, "趨勢"), (risk is not None, "失效條件"),
                               (len(marks["pivots"]) >= L.min_pivots, f"至少 {L.min_pivots} 個轉折點")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    keep_phase = state in ("上升趨勢", "下降趨勢")
    return tr.TrendAnswer(state=state, phase=phase if keep_phase else None, pivots=[(i, p) for i, p, _ in marks["pivots"]],
                          key=marks["invalid"], evidence=chosen, risk=risk, note=note)


def _mtf_form(L: Lesson, mode: str, b: cs.Built) -> mf.MtfAnswer | None:
    key = f"{mode}_{b.case.id}"
    c1, c2 = st.columns(2)
    week = c1.radio("週線的方向", mf.DIRS, index=None, key=f"mw_{key}")
    day = c2.radio("日線的方向", mf.DIRS, index=None, key=f"md_{key}")
    rel = st.radio("兩個週期的關係", mf.RELS, index=None, horizontal=True, key=f"mr_{key}")
    st.markdown("**證據**（勾選在這張圖上成立的）")
    cols = st.columns(2)
    chosen = {k for n, (k, text) in enumerate(mf.EVIDENCE) if cols[n % 2].checkbox(text, key=f"mev_{key}_{k}")}
    write = st.radio("週線和日線不一致時，怎麼寫比較好？", mf.WRITE, index=None, key=f"mk_{key}")
    note = st.text_input("一句話說明（分開寫週線與日線）", key=f"mn_{key}", max_chars=200)
    missing = [t for ok, t in ((week is not None, "週線方向"), (day is not None, "日線方向"), (rel is not None, "關係"), (write is not None, "寫法")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    return mf.MtfAnswer(week=week, day=day, rel=rel, evidence=chosen, write=write, note=note)


def _vol_form(L: Lesson, mode: str, b: cs.Built, marks: dict) -> vo.VolAnswer | None:
    key = f"{mode}_{b.case.id}"
    state = st.radio("量價關係", vo.STATES, index=None, horizontal=True, key=f"vs_{key}")
    c1, c2 = st.columns([1, 3])
    spike = c1.radio("最近 20 根有爆量嗎？（≥ 2.5 倍均量）", vo.SPIKE_ANS, index=None, horizontal=True, key=f"vp_{key}")
    read = c2.radio("爆量應該怎麼解讀？", vo.SPIKE_READ, index=None, key=f"vr_{key}")
    st.markdown("**證據**（勾選在這張圖上成立的）")
    cols = st.columns(2)
    chosen = {k for n, (k, text) in enumerate(vo.EVIDENCE) if cols[n % 2].checkbox(text, key=f"vev_{key}_{k}")}
    risk = st.radio("量價背離之後，什麼時候才算趨勢被破壞？", vo.RISKS, index=None, key=f"vk_{key}")
    note = st.text_input("一句話說明（只寫看到的結構與量）", key=f"vn_{key}", max_chars=200)
    st.caption("圖上標的：" + ("、".join(f"{k}{n} 第 {i} 根 {p:.2f}" for i, p, k, n in _numbered(marks["pivots"])) or "還沒有轉折點"))
    missing = [t for ok, t in ((state is not None, "量價關係"), (spike is not None, "有沒有爆量"), (read is not None, "爆量的解讀"),
                               (risk is not None, "失效條件"), (len(marks["pivots"]) >= L.min_pivots, f"至少 {L.min_pivots} 個轉折點")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    return vo.VolAnswer(state=state, pivots=[(i, p) for i, p, _ in marks["pivots"]], spike=spike, spike_read=read, evidence=chosen, risk=risk, note=note)


def _zone_form(L: Lesson, mode: str, b: cs.Built, marks: dict) -> zn.ZoneAnswer | None:
    key = f"{mode}_{b.case.id}"
    c1, c2 = st.columns(2)
    role = c1.radio("這個區域現在是", zn.ROLES, index=None, horizontal=True, key=f"zr_{key}")
    flip = c2.radio("有沒有角色互換？", zn.FLIP, index=None, horizontal=True, key=f"zf_{key}")
    touches = st.radio("被測試幾次（碰觸區域的轉折數）", zn.TOUCHES, index=None, horizontal=True, key=f"zt_{key}")
    st.markdown("**證據**（勾選在這張圖上成立的）")
    cols = st.columns(2)
    chosen = {k for n, (k, text) in enumerate(zn.EVIDENCE) if cols[n % 2].checkbox(text, key=f"zev_{key}_{k}")}
    risk = st.radio("什麼情況代表這個區域失守？", zn.RISKS, index=None, key=f"zk_{key}")
    note = st.text_input("一句話說明（只寫看到的結構與條件）", key=f"zn_{key}", max_chars=200)
    hi, lo = marks["confirm"], marks["invalid"]
    st.caption(f"圖上標的區域：{'—' if lo is None else f'{lo:.2f}'}～{'—' if hi is None else f'{hi:.2f}'}")
    missing = [t for ok, t in ((hi is not None and lo is not None, "區域上界與下界（在圖上點）"), (role is not None, "角色"),
                               (touches is not None, "測試次數"), (risk is not None, "失守條件")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    return zn.ZoneAnswer(upper=hi, lower=lo, touches=touches, role=role, flip=flip, evidence=chosen, risk=risk, note=note)


def _tline_dir(c: cs.Case) -> str:
    b = _built(c.id)
    return b.ref.direction if b is not None and b.ref is not None else ""


def _tline_form(L: Lesson, mode: str, b: cs.Built, marks: dict) -> tl.TlineAnswer | None:
    key = f"{mode}_{b.case.id}"
    c1, c2 = st.columns(2)
    direction = c1.radio("這是哪一種趨勢線？", tl.DIRS, index=None, key=f"ld_{key}")
    status = c2.radio("決定日時這條線", tl.STATUSES, index=None, key=f"ls2_{key}")
    risk = st.radio("什麼情況代表這條趨勢線失效？", tl.RISKS, index=None, key=f"lr_{key}")
    note = st.text_input("一句話說明（只寫看到的結構與條件）", key=f"ln_{key}", max_chars=200)
    at = len(b.bars) - 1
    v_line, v_chan = academy_chart.line_value(marks, "lower", at), academy_chart.line_value(marks, "upper", at)
    st.caption(f"趨勢線在決定日：{'—' if marks['lower_line'] is None else f'{v_line:.2f}'}；通道線在決定日：{'—' if marks['upper_line'] is None else f'{v_chan:.2f}'}")
    missing = [t for ok, t in ((marks["lower_line"] is not None, "趨勢線（點兩下）"), (direction is not None, "趨勢線種類"),
                               (status is not None, "狀態"), (risk is not None, "失效條件")) if not ok]
    if not st.button("送出答案", type="primary", key=f"go_{key}"):
        return None
    if missing:
        st.warning("送出前請補上：" + "、".join(missing))
        return None
    return tl.TlineAnswer(direction=direction, status=status, line=marks["lower_line"], chan=marks["upper_line"], risk=risk, note=note)


def _numbered(pivots):
    """高點、低點各自編號（L1、H1、L2），和圖上的標籤一致。"""
    cnt = {"H": 0, "L": 0}
    for i, p, k in pivots:
        cnt[k] += 1
        yield i, p, k, cnt[k]


def _hints(L: Lesson, b: cs.Built) -> int:
    used = st.session_state.setdefault(HINTS, {}).get(b.case.id, 0)
    ref = cs.shift_ref(b)
    tips = []
    if ref is None:
        tips = ["先看整張圖的大方向：最近 80 根有沒有明顯的反轉結構？", L.look_for(None)]
    else:
        a, c = ref["pivots"][0], ref["pivots"][-1]
        tips = [f"先看第 {max(0, a - 8)}～{min(len(b.bars) - 1, c + 8)} 根之間。", L.look_for(ref)]
    for t in tips[:used]:
        st.info(t, icon=":material/lightbulb:")
    if used < g.MAX_HINTS:
        st.button(f"看提示（還有 {g.MAX_HINTS - used} 次，每次 −{g.HINT_COST} 分）", key=f"hint_{b.case.id}", on_click=_use_hint, args=(b.case.id,))
    return used


def _use_hint(case_id: str) -> None:
    h = st.session_state.setdefault(HINTS, {})
    h[case_id] = min(g.MAX_HINTS, h.get(case_id, 0) + 1)


def _review(L: Lesson, mode: str, b: cs.Built, res: dict) -> None:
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
        st.error(f"重大觀念錯誤：{g.MAJOR[m][0]}。補強：{REMEDY[m] or L.reversed_fix}", icon=":material/error:")
    if L.kind == "trend":
        st.markdown(f"**這張圖是**：{case.symbol}，{case.start} 到 {case.decision}。參考答案：**{ref['state']}**" + (f"，{ref['phase']}" if ref["phase"] else ""))
    elif L.kind == "tline":
        st.markdown(f"**這張圖是**：{case.symbol}，{case.start} 到 {case.decision}。參考答案：**{ref['direction']}**，{ref['status']}")
    elif L.kind == "mtf":
        st.markdown(f"**這張圖是**：{case.symbol}，到 {case.decision} 為止。參考答案：週線**{ref['week']}**、日線**{ref['day']}**＝**{ref['rel']}**")
    elif L.kind == "vol":
        st.markdown(f"**這張圖是**：{case.symbol}，{case.start} 到 {case.decision}。參考答案：**{ref['state']}**"
                    f"（推進段 {ref['adv']:.2f} 倍、修正段 {ref['corr']:.2f} 倍均量；最近 20 根{'有' if ref['spike'] else '沒有'}爆量）")
    elif L.kind == "zone":
        st.markdown(f"**這張圖是**：{case.symbol}，{case.start} 到 {case.decision}。參考答案：**{ref['role']}**（{'有' if ref['flip'] else '沒有'}角色互換），"
                    f"區域 {ref['lower']:.2f}～{ref['upper']:.2f}，被測試 {ref['touches']} 次")
    else:
        st.markdown(f"**這張圖是**：{case.symbol}，{case.start} 到 {case.decision}。參考答案：**{g.PATTERNS[ref['pattern'] if ref and ref['valid'] else g.NONE]}**"
                    + (f"，狀態「{ref['status']}」" if ref and ref["valid"] else "")
                    + (f"（不成立的原因：{'；'.join(ref['reasons'])}）" if ref and not ref["valid"] else ""))
    if L.kind == "mtf":
        _mtf_charts(L, b, f"rev-{mode}-{case.id}", f"academy_{L.key}_{mode}_review_chart", ref=ref, future=True, exam=mode == "exam")
    else:
        academy_chart.render(_payload(b, f"rev-{mode}-{case.id}", L, exam=mode == "exam", readonly=True, marks=res["marks"], ref=ref, future=True),
                             key=f"academy_{L.key}_{mode}_review_chart")
    st.caption("實線箭頭與實線是你的標記；圓點與虛線是參考答案；淡色 K 線是決定日之後的 30 根。")
    rows = [{"項目": f"{it.section}：{it.label}", "得分": f"{it.got:g} / {it.full:g}" if it.full else f"{it.got:g}", "說明": it.why} for it in r.items]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if r.truth or L.kind == "pattern":
        with st.expander("證據清單在這張圖上的對錯"):
            evs = list(tr.EVIDENCE) if L.kind == "trend" else list(zn.EVIDENCE) if L.kind == "zone" else list(vo.EVIDENCE) if L.kind == "vol" else list(mf.EVIDENCE) if L.kind == "mtf" else [(e.id, e.text) for e in g.evidence_list(ref["pattern"] if ref else L.patterns[0])]
            st.dataframe(pd.DataFrame([{"證據": text, "在圖上成立": "是" if r.truth.get(k) else "否"} for k, text in evs]), hide_index=True, width="stretch")


@st.fragment
def _question(L: Lesson, mode: str) -> None:
    slot = _slot(L, mode)
    cur = st.session_state.setdefault(CUR, {}).get(slot)
    exam = mode == "exam"
    if cur is None:
        st.markdown("考試題目是**沒做過**的真實歷史圖，股票與日期隱藏，價格以決定日收盤＝100 換算；沒有提示，送出後才評分。"
                    if exam else "實戰題目會顯示股票與日期；最多 2 次提示，提示會扣練習分數。")
        st.button("開始考試" if exam else "出一題", type="primary", key=f"start_{slot}", on_click=_new_question, args=(L, mode))
        return
    b = _built(cur)
    if b is None:
        st.warning("這一題暫時無法載入（資料來源沒有回應或資料已更新），請換一題。")
        st.button("換一題", key=f"swap_{slot}", on_click=_new_question, args=(L, mode))
        return
    res = st.session_state.setdefault(RES, {}).get(slot)
    if res and res["case"] == cur:
        _review(L, mode, b, res)
        st.button("下一題" if not exam else "再考一題（會換沒做過的圖）", type="primary", key=f"next_{slot}", on_click=_new_question, args=(L, mode))
        return
    case = b.case
    st.caption(("考試題目（股票與日期在送出後公開）" if exam else f"{case.symbol}　{case.start} 到 {case.decision}")
               + "　價格以決定日收盤＝100 換算；下方是成交量相對 20 日均量的倍數。")
    with st.expander("怎麼標？", expanded=False):
        neck_how = ("選「上邊界」點兩個高點、「下邊界」點兩個低點，各自連成一條線並延伸到決定日；"
                    + ("方向未定的型態（對稱三角形、矩形）：「確認價」填向上突破的價位，「失效價」填向下跌破的價位；" if g.TWO_WAY & set(L.patterns) else "") if L.boundaries
                    else "選「頸線」後點兩下：第一個谷（峰）、第二個谷（峰），會連成一條可以傾斜的線並延伸到決定日；" if L.neck_mode == "line"
                    else "選「頸線」點圖上的價位；")
        if L.kind == "mtf":
            st.markdown("1. 先看上面的週線：最近四個轉折的高點、低點是墊高還是降低？\n"
                        "2. 再看下面的日線，用同樣的方法判斷。\n"
                        "3. 選出兩個週期的方向、關係、證據與寫法，送出。這一課不用在圖上標記。")
        elif L.kind == "vol":
            st.markdown("1. 選「轉折點」，標出最近四個已經確認的轉折，把走勢切成推進段與修正段。\n"
                        "2. 比較下方量柱（相對 20 日均量的倍數）：推進段和修正段，哪邊的量比較大？最近 20 根有沒有超過 2.5 倍的？\n"
                        "3. 在下面選量價關係、爆量與解讀、證據與失效條件，送出。")
        elif L.kind == "zone":
            st.markdown("1. 找圖上好幾次在差不多價位轉向的地方。\n"
                        "2. 選「區域上界」點一次、「區域下界」點一次（靠近轉折會自動對齊；▲▼ 可以微調）。\n"
                        "3. 在下面選角色、測試次數、證據與失守條件，送出。")
        elif L.kind == "tline":
            st.markdown("1. 先判斷趨勢方向。選「趨勢線」，點兩下：上升趨勢點兩個較高的低點、下降趨勢點兩個較低的高點（靠近 K 線最低／最高價會自動對齊）。\n"
                        "2. 選「通道線」，點兩下畫出和趨勢線平行的另一邊（通過兩個連接點中間的轉折）。▲▼ 可以整條微調。\n"
                        "3. 在下面選趨勢線種類、狀態與失效條件，送出。")
        elif L.kind == "trend":
            st.markdown("1. 選「轉折點」，標出決定日當時已經確認的最近四個轉折（高、低交替）；點 K 線會自動對齊最高或最低價。\n"
                        "2. 選「關鍵價位」，點圖上的價位（上升趨勢＝最近一個較高的低點；下降趨勢＝最近一個較低的高點；盤整不用標）。\n"
                        "3. 在下面選趨勢、階段、證據與失效條件，送出。")
        else:
            st.markdown("1. 選「轉折點」，點 K 線：會自動對齊那根的最高或最低價；再點一次可以移除，‹ › 可以前後移一根。\n"
                        f"2. {neck_how}「確認價」「失效價」也是點圖上的價位。靠近已標的轉折點會自動對齊，▲▼ 可以微調。\n"
                        "3. 在下面填狀態、量能與證據，送出。手機上可以左右拖曳圖表，用兩指縮放。")
    if L.kind == "mtf":
        _mtf_charts(L, b, f"{mode}-{case.id}", f"academy_{L.key}_{mode}_chart", exam=exam)
        marks = dict(academy_chart.EMPTY)
    else:
        marks = academy_chart.render(_payload(b, f"{mode}-{case.id}", L, exam=exam), key=f"academy_{L.key}_{mode}_chart")
    hints = 0 if exam else _hints(L, b)
    if L.kind == "mtf":
        ans = _mtf_form(L, mode, b)
        if ans is None:
            return
        result = mf.grade(ans, cs.shift_ref(b), hints=hints)
    elif L.kind == "trend":
        ans = _trend_form(L, mode, b, marks)
        if ans is None:
            return
        result = tr.grade(ans, cs.shift_ref(b), hints=hints)
    elif L.kind == "vol":
        ans = _vol_form(L, mode, b, marks)
        if ans is None:
            return
        result = vo.grade(ans, cs.shift_ref(b), hints=hints)
    elif L.kind == "zone":
        ans = _zone_form(L, mode, b, marks)
        if ans is None:
            return
        result = zn.grade(ans, cs.shift_ref(b), hints=hints)
    elif L.kind == "tline":
        ans = _tline_form(L, mode, b, marks)
        if ans is None:
            return
        result = tl.grade(ans, cs.shift_ref(b), len(b.bars) - 1, hints=hints)
    else:
        ans = _answer_form(L, mode, b, marks)
        if ans is None:
            return
        result = g.grade(ans, cs.shift_ref(b), b.bars, hints=hints, family=L.patterns[0])
    secs = time.time() - st.session_state.get(T0, {}).get(slot, time.time())
    entry = sk.attempt(mode if exam else "practice", case.id, case.symbol, result)
    entry.update(seconds=round(secs), lesson=L.key)
    _log().append(entry)
    st.session_state[RES][slot] = {"case": cur, "result": result, "marks": marks, "seconds": secs}
    st.rerun()


# ---- 階段一階段考 ---------------------------------------------------------------
STAGE, STAGE_N, STAGE_PASS = "academy_stage1", 5, 80


def _stage_start() -> None:
    """五張沒做過的圖，來自五個不同的課；每張的類型依考試配比抽（成立、失效、外觀像、形成中、沒有型態）。"""
    rnd = random.Random(time.time_ns())
    seen, picks = _seen(), []
    for k in rnd.sample(list(STAGE1_LESSONS), min(STAGE_N, len(STAGE1_LESSONS))):
        pool = [c for c in _all() if c.lesson == k and c.id not in picks]
        fresh = [c for c in pool if c.id not in seen]
        kind = rnd.choices(list(EXAM_MIX), weights=list(EXAM_MIX.values()))[0]
        cid = _pick([c for c in fresh if c.kind == kind], rnd) or _pick(fresh, rnd) or _pick(pool, rnd)
        if cid:
            picks.append(cid)
    st.session_state[STAGE] = {"cases": picks, "i": 0, "results": [], "t0": time.time(), "logged": False}


def _stage_next() -> None:
    S = st.session_state[STAGE]
    S["i"] += 1
    S.pop("res", None)
    S["t0"] = time.time()


def _stage_quit() -> None:
    st.session_state.pop(STAGE, None)


def _stage() -> None:
    S = st.session_state.get(STAGE)
    if not S:
        with card("ac-stage"):
            st.markdown(f"#### 階段一階段考\n"
                        f"{STAGE_N} 張**沒做過**的真實歷史圖，分別來自六課中的五課；股票與日期隱藏，價格以決定日收盤＝100 換算，沒有提示。\n\n"
                        f"- 每一張都要先判斷是哪一種型態（或沒有型態），再標轉折、畫線、寫確認與失效條件。\n"
                        f"- **通過標準**：{STAGE_N} 張平均 ≥ {STAGE_PASS} 分，而且沒有任何重大觀念錯誤。\n"
                        "- 每張送出後會立刻顯示評分與參考答案；中途離開不會保留這一場。")
        past = [e for e in _log() if e["type"] == "stage"]
        if past:
            st.caption("過去的階段考：" + "；".join(f"{e['at'][:10]} 平均 {e['avg']:g} 分（{'通過' if e['passed'] else '未通過'}）" for e in past[-5:]))
        st.button("開始階段考", type="primary", key="stage_start", on_click=_stage_start)
        return
    n, i = len(S["cases"]), S["i"]
    if n < STAGE_N:
        st.warning("題庫裡可用的圖不夠，這一場只有 {} 張。".format(n))
    if i >= n:
        _stage_summary(S)
        return
    st.progress(i / max(n, 1), text=f"第 {i + 1} / {n} 張")
    cid = S["cases"][i]
    b = _built(cid)
    if b is None:
        st.warning("這一張暫時無法載入（資料來源沒有回應），會跳過、不計分。")
        if not any(r["case"] == cid for r in S["results"]):
            S["results"].append({"case": cid, "skipped": True})
        st.button("下一張", key=f"stage_skip_{i}", on_click=_stage_next)
        return
    res = S.get("res")
    if res and res["case"] == cid:
        _review(STAGE1, "exam", b, res)
        st.button("下一張" if i + 1 < n else "看總成績", type="primary", key=f"stage_next_{i}", on_click=_stage_next)
        return
    st.caption("股票與日期在送出後公開；價格以決定日收盤＝100 換算；下方是成交量相對 20 日均量的倍數。")
    with st.expander("怎麼標？", expanded=False):
        st.markdown("1. 先判斷型態，再標轉折點：雙底雙頂 3 個；三角形、楔形、矩形 4 個；頭肩、旗形 5 個。\n"
                    "2. 雙底雙頂、頭肩用「頸線」（點兩下，水平的頸線就點在同一個價位）；三角形、楔形、旗形、矩形用「上邊界」「下邊界」。\n"
                    "3. 方向未定的型態（對稱三角形、矩形）：「確認價」填向上突破的價位、「失效價」填向下跌破的價位。")
    marks = academy_chart.render(_payload(b, f"stage-{cid}", STAGE1, exam=True), key="academy_stage_chart")
    ans = _answer_form(STAGE1, "stage", b, marks)
    if ans is None:
        st.button("放棄這一場", key=f"stage_quit_{i}", on_click=_stage_quit)
        return
    fam = ans.pattern if ans.pattern in g.BULLISH else (b.case.pattern if b.case.pattern in g.BULLISH else "double_bottom")
    result = g.grade(ans, cs.shift_ref(b), b.bars, family=fam)
    secs = time.time() - S["t0"]
    entry = sk.attempt("exam", cid, b.case.symbol, result)
    entry.update(seconds=round(secs), lesson=b.case.lesson, stage=1)
    _log().append(entry)
    S["results"].append({"case": cid, "lesson": b.case.lesson, "total": result.total, "major": result.major})
    S["res"] = {"case": cid, "result": result, "marks": marks, "seconds": secs}
    st.rerun()


def _stage_summary(S: dict) -> None:
    done = [r for r in S["results"] if not r.get("skipped")]
    avg = round(sum(r["total"] for r in done) / len(done), 1) if done else 0.0
    majors = sorted({m for r in done for m in r["major"]})
    passed = bool(done) and avg >= STAGE_PASS and not majors and len(done) >= STAGE_N
    if not S["logged"]:
        _log().append({"type": "stage", "stage": 1, "at": datetime.now().isoformat(timespec="seconds"), "avg": avg, "passed": passed,
                       "cases": [r["case"] for r in done], "major": majors})
        S["logged"] = True
    st.markdown("#### 階段一階段考：總成績")
    c1, c2 = st.columns(2)
    c1.metric("平均", f"{avg:g} / 100")
    c2.metric("結果", "通過" if passed else "未通過")
    names = {k: v.title for k, v in LESSONS.items()}
    st.dataframe(pd.DataFrame([{"第幾張": n, "課程": names.get(r["lesson"], "—"), "分數": r["total"],
                                "重大錯誤": "、".join(g.MAJOR[m][0] for m in r["major"]) or "—"} for n, r in enumerate(done, 1)]),
                 hide_index=True, width="stretch")
    if not passed:
        why = []
        if len(done) < STAGE_N:
            why.append(f"有 {STAGE_N - len(done)} 張沒有完成")
        if avg < STAGE_PASS:
            why.append(f"平均 {avg:g} 分，未達 {STAGE_PASS} 分")
        if majors:
            why.append("出現重大觀念錯誤：" + "、".join(g.MAJOR[m][0] for m in majors))
        st.warning("未通過的原因：" + "；".join(why) + "。補強建議在「5 複習與能力」。")
    else:
        st.success("恭喜通過階段一！可以在「5 複習與能力」看各項能力的進度。")
    st.button("再考一次（會換沒做過的圖）", type="primary", key="stage_again", on_click=_stage_start)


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
    stages = [e for e in _log() if e["type"] == "stage"]
    if stages:
        st.markdown("#### 階段考")
        st.dataframe(pd.DataFrame([{"時間": e["at"].replace("T", " "), "階段": f"階段{'一' if e.get('stage') == 1 else e.get('stage')}",
                                    "平均": e["avg"], "結果": "通過" if e["passed"] else "未通過"} for e in reversed(stages[-10:])]),
                     hide_index=True, width="stretch")
    att = [e for e in _log() if e["type"] in ("practice", "exam")]
    if att:
        st.markdown("#### 最近的作答")
        names = {k: v.title for k, v in LESSONS.items()}
        st.dataframe(pd.DataFrame([{"時間": e["at"].replace("T", " "), "課程": names.get(e.get("lesson", "double"), "—"), "類型": "考試" if e["type"] == "exam" else "實戰", "題目": e["case"],
                                    "總分": e["total"], "重大錯誤": "、".join(g.MAJOR[m][0] for m in e["major"]) or "—"} for e in reversed(att[-10:])]),
                     hide_index=True, width="stretch")
        todo = list(dict.fromkeys(m for e in att[-5:] for m in e["major"]))
        if todo:
            st.markdown("**建議補強**")
            for m in todo:
                st.markdown(f"- {g.MAJOR[m][0]}：{REMEDY[m] or '回到「示範」比較兩種型態的方向差別，再做 2 題實戰。'}")
    else:
        st.caption("還沒有實戰或考試紀錄。")
    st.markdown("#### 保存學習紀錄")
    st.caption(academy_store.status_note())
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
    if _log():
        with st.expander("清除這個瀏覽器的學習紀錄"):
            st.caption("清除後無法復原。如果之後還想用，請先按上面的「下載學習紀錄」保存一份。")
            sure = st.checkbox(f"我確定要刪除這個瀏覽器裡的全部 {len(_log())} 筆紀錄", key="academy_clear_sure")
            if st.button("刪除全部紀錄", type="primary", disabled=not sure, key="academy_clear"):
                academy_store.request_clear(LOG)
                st.session_state.pop("academy_clear_sure", None)
                st.rerun()


def render_academy() -> None:
    names = {(L.label or f"第 {n} 課：{L.title}"): k for n, (k, L) in enumerate(LESSONS.items(), 1)}
    names = {**{k: v for k, v in names.items() if LESSONS[v].kind == "pattern"}, STAGE1.title: STAGE1.key,
             **{k: v for k, v in names.items() if LESSONS[v].kind != "pattern"}}
    pick = st.segmented_control("課程", list(names), key="academy_lesson", default=list(names)[0], label_visibility="collapsed") or list(names)[0]
    if names[pick] == STAGE1.key:
        _stage()
        academy_store.sync(LOG)
        return
    L = LESSONS[names[pick]]
    with card("ac-goal"):
        st.markdown(f"**技術分析學院・{pick}**　學會在真實圖表上標出結構、寫出確認與失效條件。"
                    "評分由固定規則計算，每一分都有理由；不教預測漲跌，不構成投資建議。")
    step = st.segmented_control("步驟", STEPS, key="academy_step", default=STEPS[0], label_visibility="collapsed") or STEPS[0]
    if step == STEPS[0]:
        _teach(L)
    elif step == STEPS[1]:
        _demo(L)
    elif step == STEPS[2]:
        _question(L, "practice")
    elif step == STEPS[3]:
        _question(L, "exam")
    else:
        _skills()
    academy_store.sync(LOG)
