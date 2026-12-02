"""把技術分析學院的學習紀錄保存在使用者自己的瀏覽器（localStorage）。

- 打開頁面時讀一次舊紀錄，合併進這次的紀錄。
- 讀完之後，每次紀錄有變化就寫回瀏覽器；還沒讀到之前不寫，避免空白的新分頁蓋掉舊紀錄。
- 只存在這台裝置的這個瀏覽器：換裝置要用下載／上傳；瀏覽器清除網站資料或無痕模式時不會保留。
- 不經過伺服器、不需要帳號，也不改資料庫。
"""
from __future__ import annotations

import streamlit as st

from core.academy import skills as sk

KEY = "tradepilot-academy-log"
RESTORED, STATUS = "academy_restored", "academy_store_status"

_JS = """
export default function (component) {
  const { data, setStateValue } = component;
  let ls = null;
  try { ls = window.localStorage; ls.getItem("__tp_probe"); } catch (e) { ls = null; }
  if (data.mode === "read") {
    if (window.__tpAcademyRead === data.nonce) return;
    window.__tpAcademyRead = data.nonce;
    let text = "";
    try { text = ls ? (ls.getItem(data.key) || "") : ""; } catch (e) { text = ""; }
    setStateValue("saved", { text: text, ok: ls !== null, nonce: data.nonce });
    return;
  }
  if (!ls) return;
  try {
    if (data.mode === "clear") { ls.removeItem(data.key); window.__tpAcademyLast = ""; return; }
    if (data.text && window.__tpAcademyLast !== data.text) { ls.setItem(data.key, data.text); window.__tpAcademyLast = data.text; }
  } catch (e) { /* 空間不足或被封鎖：畫面上的紀錄仍然可以下載 */ }
}
"""


@st.cache_resource(show_spinner=False)
def _component():
    return st.components.v2.component("tradepilot_academy_store", html="<div></div>", js=_JS)


def sync(log_key: str) -> None:
    """每次畫學院頁面都呼叫一次（放在頁面最後，讓這一輪新增的紀錄也寫進去）。"""
    log = st.session_state.setdefault(log_key, [])
    nonce = st.session_state.setdefault("academy_store_nonce", id(st.session_state))
    if not st.session_state.get(RESTORED):
        res = _component()(key="academy_store", data={"mode": "read", "key": KEY, "nonce": nonce}, on_saved_change=lambda: None)
        saved = getattr(res, "saved", None)
        if isinstance(saved, dict) and saved.get("nonce") == nonce:
            st.session_state[RESTORED] = True
            st.session_state[STATUS] = "ok" if saved.get("ok") else "blocked"
            text = saved.get("text") or ""
            if text:
                try:
                    st.session_state[log_key] = sk.merge(sk.load(text), log)
                except ValueError:
                    st.session_state[STATUS] = "bad"       # 舊資料格式不對：不載入，之後會被新的紀錄覆蓋
            st.rerun()
        return
    if st.session_state.pop("academy_store_clear", False):
        _component()(key="academy_store", data={"mode": "clear", "key": KEY})
        return
    _component()(key="academy_store", data={"mode": "write", "key": KEY, "text": sk.dump(log) if log else ""})


def status_note() -> str:
    s = st.session_state.get(STATUS)
    if s == "blocked":
        return "這個瀏覽器不允許網站保存資料（例如無痕模式），紀錄只會留在這個分頁；請用下載保存。"
    if s == "bad":
        return "瀏覽器裡的舊紀錄格式無法辨識，已略過。"
    return "紀錄會自動保存在這台裝置的這個瀏覽器，重新整理或下次打開都還在。換電腦或手機時，請用下載／上傳帶過去。"


def request_clear(log_key: str) -> None:
    st.session_state[log_key] = []
    st.session_state["academy_store_clear"] = True
