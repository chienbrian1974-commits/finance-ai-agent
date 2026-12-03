"""個人能力模型（規格：docs/academy/06 第 2 節）。

輸入是一串學習紀錄（練習、考試、概念題），輸出每項能力的三個層次。純函式、不依賴 Streamlit；
紀錄目前存在瀏覽器工作階段，可以匯出／匯入 JSON（之後接資料庫時沿用同一個格式）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime

from .grading import MAJOR, SKILL_OF

FORMAT = "tradepilot-academy-log/1"
SKILLS = {"pattern": "型態辨識", "trend": "趨勢分析", "sr": "支撐與壓力", "volume": "量能分析",
          "indicator": "指標判讀", "integrated": "整合分析", "risk": "風險與失效"}
LEVELS = ("知道", "能解釋", "能應用")
KNOW_N, KNOW_MIN, KNOW_RATE = 10, 4, 0.8   # 最近 10 題（至少要有 4 題）正確率 ≥ 80%
EXPLAIN_N, APPLY_N, GOOD = 3, 3, 16
STALE_DAYS = 30


def attempt(mode: str, case_id: str, symbol: str, result, when: datetime | None = None) -> dict:
    """一次練習或考試的紀錄（只存分數與錯誤代碼，不存價格）。"""
    return {"type": mode, "case": case_id, "symbol": symbol, "at": (when or datetime.now()).isoformat(timespec="seconds"),
            "sections": result.sections, "total": result.total, "major": result.major, "hints": result.hints}


def concept(skill: str, qid: str, correct: bool, when: datetime | None = None) -> dict:
    return {"type": "concept", "skill": skill, "q": qid, "ok": bool(correct), "at": (when or datetime.now()).isoformat(timespec="seconds")}


@dataclass
class Level:
    skill: str
    know: bool
    explain: bool
    apply: bool
    stale: bool               # 能應用但超過 30 天沒有新的考試證據
    demoted: bool             # 最近 2 次考試都 < 12，從能應用退回
    next_step: str
    recent: list[dict]        # 最近的證據（哪題、幾分、哪天）

    @property
    def level(self) -> str | None:
        return LEVELS[2] if self.apply else LEVELS[1] if self.explain else LEVELS[0] if self.know else None


def _score(ev: dict, skill: str) -> float | None:
    """這次作答中屬於這項能力的評分項目（可能不只一項，例如趨勢題的「趨勢判斷」「波段高低點」「趨勢證據」）的平均。"""
    got = [v for sec, v in ev["sections"].items() if SKILL_OF.get(sec) == skill and v is not None]
    return round(sum(got) / len(got), 1) if got else None


def _related(ev: dict, skill: str) -> bool:
    return any(MAJOR[m][1] == skill for m in ev.get("major", []) if m in MAJOR)


def levels(log: list[dict], today: date | None = None) -> dict[str, Level]:
    today = today or date.today()
    out = {}
    for sk in SKILLS:
        con = [e for e in log if e["type"] == "concept" and e["skill"] == sk][-KNOW_N:]
        know = len(con) >= KNOW_MIN and sum(e["ok"] for e in con) / len(con) >= KNOW_RATE
        prac = [e for e in log if e["type"] == "practice" and _score(e, sk) is not None]
        good_prac = [e for e in prac if _score(e, sk) >= GOOD and e.get("hints", 0) <= 1]
        explain = know and len(good_prac) >= EXPLAIN_N
        exams = [e for e in log if e["type"] == "exam" and _score(e, sk) is not None]
        good_ex = [e for e in exams if _score(e, sk) >= GOOD]
        charts = {e["case"] for e in good_ex}
        symbols = {e["symbol"] for e in good_ex}
        clean = not any(_related(e, sk) for e in exams[-5:])
        apply_ = explain and len(charts) >= APPLY_N and len(symbols) >= 2 and clean
        demoted = apply_ and len(exams) >= 2 and all(_score(e, sk) < 12 for e in exams[-2:])
        apply_ = apply_ and not demoted
        stale = apply_ and (today - datetime.fromisoformat(exams[-1]["at"]).date()).days > STALE_DAYS
        if sk in ("indicator", "integrated"):
            nxt = "課程尚未開放（之後的階段）"
        elif not know:
            nxt = f"概念題：最近 {len(con)} 題答對 {sum(e['ok'] for e in con)} 題；需要至少 {KNOW_MIN} 題、正確率 ≥ {KNOW_RATE:.0%}"
        elif not explain:
            nxt = f"練習：還差 {EXPLAIN_N - len(good_prac)} 次這一項 ≥ {GOOD}/20（提示 ≤ 1 次）"
        elif not apply_:
            need = []
            if len(charts) < APPLY_N:
                need.append(f"還差 {APPLY_N - len(charts)} 張不同的圖考試 ≥ {GOOD}/20")
            if len(symbols) < 2:
                need.append("至少要有 2 檔不同的股票")
            if not clean:
                need.append("最近 5 次考試不能有相關的重大錯誤")
            if demoted:
                need.append("最近 2 次考試都低於 12 分，已退回「能解釋」")
            nxt = "考試：" + "；".join(need)
        else:
            nxt = "超過 30 天沒有考試，建議複習一次" if stale else "已達成，可以挑戰下一課"
        recent = [{"case": e["case"], "type": e["type"], "score": _score(e, sk), "at": e["at"][:10]} for e in (prac + exams)[-3:]]
        out[sk] = Level(sk, know, explain, apply_, stale, demoted, nxt, recent)
    return out


def dump(log: list[dict]) -> str:
    return json.dumps({"format": FORMAT, "exported": datetime.now().isoformat(timespec="seconds"), "log": log}, ensure_ascii=False, indent=1)


def load(text: str) -> list[dict]:
    """匯入 JSON；格式不對時拋出 ValueError（訊息給使用者看）。"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError("檔案不是有效的 JSON") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("log"), list):
        raise ValueError("這不是 TradePilot 學院匯出的學習紀錄")
    log = []
    for e in data["log"]:
        if not isinstance(e, dict) or e.get("type") not in ("concept", "practice", "exam", "stage") or "at" not in e:
            raise ValueError("學習紀錄裡有無法辨識的項目")
        datetime.fromisoformat(e["at"])
        log.append(e)
    return log


def merge(a: list[dict], b: list[dict]) -> list[dict]:
    """合併兩份紀錄（重複的不會重算），依時間排序。"""
    seen, out = set(), []
    for e in a + b:
        k = json.dumps(e, sort_keys=True, ensure_ascii=False)
        if k not in seen:
            seen.add(k)
            out.append(e)
    return sorted(out, key=lambda e: e["at"])
