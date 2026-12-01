"""學習模式的案例：全部從這檔股票自己的真實資料算出來，資料不足就不給案例。"""
from __future__ import annotations

from zoneinfo import ZoneInfo

import pandas as pd


def volume_case(daily: pd.DataFrame) -> str | None:
    """近一年成交量最大的一天，以及之後 5 個交易日。"""
    d = daily.tail(250)
    v = d["Volume"].iloc[:-5].dropna()
    if len(v) < 60 or "VOL20" not in d:
        return None
    ts = v.idxmax()
    i = daily.index.get_loc(ts)
    avg = daily["VOL20"].iloc[i - 1] if i else float("nan")
    if i < 1 or pd.isna(avg) or avg <= 0:
        return None
    c = daily["Close"]
    return (f"近一年成交量最大的一天是 {ts:%Y-%m-%d}，約為前 20 日均量的 {v.max() / avg:.1f} 倍，當天股價 {(c.iloc[i] / c.iloc[i - 1] - 1) * 100:+.1f}%，"
            f"之後 5 個交易日 {(c.iloc[i + 5] / c.iloc[i] - 1) * 100:+.1f}%。爆量代表很多人在這天改變看法，但不保證方向。")


def margin_case(q: pd.DataFrame, quarterly: bool) -> str | None:
    m = q["毛利率%"].dropna() if "毛利率%" in q else pd.Series(dtype=float)
    if len(m) < 4:
        return None
    lab = (lambda d: f"{d.year} Q{(d.month - 1) // 3 + 1}") if quarterly else (lambda d: f"{d:%Y-%m} 結束的年度")
    hi, lo = m.idxmax(), m.idxmin()
    return (f"這 {len(m)} {'季' if quarterly else '年'}裡，毛利率最高是 {lab(hi)} 的 {m[hi]:.1f}%，最低是 {lab(lo)} 的 {m[lo]:.1f}%。"
            "差距越大，代表獲利越容易受景氣、產品組合或成本影響。")


def flow_case(net: pd.DataFrame, daily: pd.DataFrame) -> str | None:
    """近 20 日外資買賣超與同期股價是否同方向。"""
    if len(net) < 21 or "外資" not in net:
        return None
    n = net.tail(20)
    c = pd.Series(daily["Close"].values, index=[f"{d:%Y-%m-%d}" for d in daily.index])
    before, last = str(net.index[-21])[:10], str(n.index[-1])[:10]
    if before not in c.index or last not in c.index:
        return None
    total, chg = float(n["外資"].sum()), (c[last] / c[before] - 1) * 100
    same = "同方向" if (total > 0) == (chg > 0) else "方向相反"
    return (f"{last} 為止的 20 個交易日，外資合計{'買超' if total > 0 else '賣超'} {abs(total):,.0f} 張，同期股價 {chg:+.1f}%，兩者{same}。"
            "法人買賣只是供需的一部分，不是股價的全部原因。")


def news_case(daily: pd.DataFrame, cards: list, tz: str) -> str | None:
    """近 10 個交易日漲跌最大的一天，列出當天標題直接提到公司的新聞。"""
    chg = daily["Close"].pct_change().tail(10).dropna() * 100
    if chg.empty:
        return None
    ts = chg.abs().idxmax()
    same = [c for c in cards if c.direct and c.time and c.time.astimezone(ZoneInfo(tz)).date() == ts.date()]
    head = f"近 10 個交易日波動最大的是 {ts:%Y-%m-%d}（{chg[ts]:+.1f}%）。"
    if not same:
        return head + "目前收錄的新聞裡沒有當天的標題，不能確定原因。"
    return head + "當天的新聞標題：" + "；".join(f"「{c.title[:40]}」" for c in same[:2]) + "。時間相同不代表就是原因。"
