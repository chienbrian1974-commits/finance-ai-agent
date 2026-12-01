"""操盤手訓練用的計算：期望值、連續交易模擬、波動與部位、歷史盤勢重播。全部是教學工具，不產生任何買賣建議。"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

HOLD, LOOKBACK = 20, 90


def expectancy(win_rate: float, payoff: float) -> float:
    """每承擔 1 單位風險（1R）的平均結果：勝率 × 賺的 R － 敗率 × 1R。"""
    return win_rate * payoff - (1 - win_rate)


def breakeven_win_rate(payoff: float) -> float:
    return 1 / (1 + payoff) if payoff > 0 else float("nan")


def simulate(win_rate: float, payoff: float, risk: float, trades: int = 100, paths: int = 300, seed: int = 7) -> np.ndarray:
    """模擬資金曲線（起點 100）。每次拿目前資金的 risk 比例承擔風險；是數學模擬，不是市場資料。"""
    rng = np.random.default_rng(seed)
    r = np.where(rng.random((paths, trades)) < win_rate, payoff, -1.0)
    eq = 100 * np.cumprod(1 + risk * r, axis=1)
    return np.hstack([np.full((paths, 1), 100.0), eq])


def max_drawdown(eq: np.ndarray) -> np.ndarray:
    peak = np.maximum.accumulate(eq, axis=1)
    return ((eq - peak) / peak).min(axis=1) * 100


def atr(d: pd.DataFrame, n: int = 20) -> pd.Series:
    """平均真實波幅（ATR）：海龜訓練把它叫 N。用 Wilder 平滑。"""
    prev = d["Close"].shift(1)
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - prev).abs(), (d["Low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def position_size(capital: float, risk_pct: float, stop_distance: float) -> float:
    """可承擔的股數 = 資金 × 每筆風險 ÷ 每股可能的虧損。"""
    if capital <= 0 or risk_pct <= 0 or not stop_distance or stop_distance <= 0 or math.isnan(stop_distance):
        return 0.0
    return capital * risk_pct / 100 / stop_distance


# ---- 歷史盤勢重播 ----------------------------------------------------------------
@dataclass(frozen=True)
class Scene:
    visible: pd.DataFrame      # 看得到的 K 線（價格以最後收盤為 100）
    future: pd.DataFrame       # 之後 HOLD 根（作答後才公開）
    n: float                   # 決定當天的 ATR（同樣換算成 100 基準）
    start: pd.Timestamp        # 真實日期，作答後才顯示
    decision: pd.Timestamp


def scene(d: pd.DataFrame, seed: int) -> Scene | None:
    d = d[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "High", "Low", "Close"])
    lo, hi = LOOKBACK + 30, len(d) - HOLD - 1
    if hi <= lo:
        return None
    i = int(np.random.default_rng(seed).integers(lo, hi))
    a = atr(d).iloc[i]
    base = d["Close"].iloc[i]
    if pd.isna(a) or base <= 0:
        return None
    k = 100 / base
    px = d[["Open", "High", "Low", "Close"]] * k
    px["Volume"] = d["Volume"]
    return Scene(px.iloc[i - LOOKBACK + 1:i + 1], px.iloc[i + 1:i + 1 + HOLD], float(a * k), d.index[i - LOOKBACK + 1], d.index[i])


@dataclass(frozen=True)
class Outcome:
    r: float                   # 結果（以 R 計；沒做是 0）
    reason: str
    days: int
    entry: float
    exit: float


def resolve(s: Scene, side: str, stop_n: float) -> Outcome:
    """隔天開盤進場；碰到停損就出場（跳空越過停損以開盤價計），否則第 20 天收盤出場。"""
    if side == "不做":
        return Outcome(0.0, "這次選擇觀望", 0, float("nan"), float("nan"))
    sign = 1 if side == "做多" else -1
    entry = float(s.future["Open"].iloc[0])
    risk = stop_n * s.n
    stop = entry - sign * risk
    for k, (_, b) in enumerate(s.future.iterrows(), 1):
        if k > 1 and sign * (b.Open - stop) <= 0:
            return Outcome(sign * (b.Open - entry) / risk, "跳空越過停損，以開盤價出場", k, entry, float(b.Open))
        if sign * ((b.Low if sign > 0 else b.High) - stop) <= 0:
            return Outcome(-1.0, "碰到停損", k, entry, stop)
    out = float(s.future["Close"].iloc[-1])
    return Outcome(sign * (out - entry) / risk, f"持有 {len(s.future)} 天後收盤出場", len(s.future), entry, out)


def stats(rs: list[float]) -> dict:
    """訓練紀錄統計；只算有進場的。"""
    t = [r for r in rs if r is not None]
    if not t:
        return {"n": 0}
    wins, losses = [r for r in t if r > 0], [r for r in t if r <= 0]
    run = worst = 0
    for r in t:
        run = run + 1 if r <= 0 else 0
        worst = max(worst, run)
    return {"n": len(t), "win": len(wins) / len(t) * 100, "avg": sum(t) / len(t), "avg_win": sum(wins) / len(wins) if wins else 0.0,
            "avg_loss": sum(losses) / len(losses) if losses else 0.0, "losing_streak": worst, "over_loss": sum(r < -1.001 for r in t)}
