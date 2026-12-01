// 所有文字都用 textContent 放進畫面，資料不會被當成 HTML。
// 縮放、平移、指標開關、模式切換都在瀏覽器內完成；只有「需要更長的歷史」才通知 Python。
const RANGES = [["1M", 31], ["3M", 92], ["6M", 183], ["1Y", 366], ["2Y", 731], ["5Y", 1827], ["ALL", 0]];
const IND = [["volume", "成交量"], ["sma20", "SMA20"], ["sma50", "SMA50"], ["sma60", "SMA60"], ["bb", "布林通道"], ["rsi", "RSI"], ["macd", "MACD"]];
const SIMPLE = ["volume", "sma20", "sma60"];
const DEF = { mode: "simple", range: "6M", ind: ["volume", "sma20", "sma60"] };
const C = { sma20: "#2a78d6", sma50: "#eb6834", sma60: "#6250d6", bb: "#1baf7a", rsi: "#2a78d6", macd: "#2a78d6", sig: "#eda100" };

function cssVar(el, name, fallback) { return (getComputedStyle(el).getPropertyValue(name) || "").trim() || fallback; }
function shift(day, n) { const d = new Date(day + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() - n); return d.toISOString().slice(0, 10); }
function num(v, d = 2) { return v == null ? "—" : v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); }
function big(v) { if (v == null) return "—"; for (const [n, u] of [[1e9, "B"], [1e6, "M"], [1e3, "K"]]) if (Math.abs(v) >= n) return (v / n).toFixed(1) + u; return String(Math.round(v)); }

class StockChart {
  constructor(root) {
    this.root = root; this.wrap = root.querySelector(".wrap"); this.series = {}; this.dead = false;
    this.$ = (s) => root.querySelector(s); this.$$ = (s) => [...root.querySelectorAll(s)];
    for (const [k] of RANGES) { const b = document.createElement("button"); b.textContent = k; b.dataset.range = k; this.$(".ranges").append(b); }
    for (const [k, t] of IND) { const b = document.createElement("button"); b.textContent = t; b.dataset.ind = k; this.$(".chips").append(b); }
    this.on(this.wrap, "click", (e) => this.click(e));
    this.on(document, "fullscreenchange", () => { if (!document.fullscreenElement && this.native) { this.native = false; this.setFull(false); } });
    this.on(document, "keydown", (e) => { if (e.key === "Escape" && this.full && !this.native) this.setFull(false); });
    this.ro = new ResizeObserver(() => this.layout()); this.ro.observe(this.wrap);
    this.on(window, "orientationchange", () => setTimeout(() => this.layout(), 250));
    for (const ev of ["wheel", "pointerdown", "touchstart"]) this.on(this.$(".chart"), ev, () => { this.want = null; }, { passive: true, capture: true });
    this.initSlider();
  }
  on(t, n, f, o) { t.addEventListener(n, f, o); (this.offs ||= []).push(() => t.removeEventListener(n, f, o)); }

  create() {
    const LW = window.LightweightCharts;
    this.chart = LW.createChart(this.$(".chart"), {
      autoSize: true, layout: { background: { color: "transparent" }, attributionLogo: true },
      rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, rightOffset: 2, minBarSpacing: 0.05 },
      crosshair: { mode: LW.CrosshairMode.Normal }, localization: { locale: "zh-TW", dateFormat: "yyyy-MM-dd" },
      // 直向滑動留給網頁捲動；橫向拖曳平移、滾輪與雙指縮放由圖表處理
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: true, axisDoubleClickReset: true },
    });
    this.chart.subscribeCrosshairMove((p) => this.legend(p));
    this.chart.subscribeDblClick(() => this.reset());
    this.chart.timeScale().subscribeVisibleLogicalRangeChange(() => { this.drawSlider(); this.warnEdge(); if (this.data) this.legend(); });
  }

  // ---- 資料 ------------------------------------------------------------
  update(data, api) {
    this.api = api;
    if (!this.chart) this.create();
    const first = !this.data, switched = !first && this.data.symbol !== data.symbol, changed = first || this.data.version !== data.version;
    const keep = !first && !switched ? this.visible() : null;
    this.data = data;
    if (first || switched) this.pref = { ...DEF, ...(data.prefs || {}) };
    const t = this.$(".title"); t.textContent = data.code + " "; const sm = document.createElement("small"); sm.textContent = data.name; t.append(sm);
    this.theme();
    if (changed) {
      this.times = data.t; this.build();
      if (this.pendingAll && data.full) { this.pendingAll = false; this.say(""); this.applyRange("ALL"); }
      else if (keep) this.setVisible(keep.from, keep.to);
      else { if (this.pref.range === "ALL" && !data.full) this.pref.range = "6M"; this.restore(); }
    }
    this.sync();
  }
  theme() {
    const ink = cssVar(this.wrap, "--st-text-color", "#1f2937"), line = cssVar(this.wrap, "--st-border-color", "#dfe5ee");
    this.ink = ink;
    this.chart.applyOptions({ layout: { textColor: ink, panes: { separatorColor: line } }, grid: { vertLines: { color: line + "55" }, horzLines: { color: line + "55" } } });
  }
  active() { return this.pref.mode === "simple" ? SIMPLE : this.pref.ind; }
  line(key, color, pane, opt = {}) {
    const s = this.chart.addSeries(window.LightweightCharts.LineSeries, { color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, ...opt }, pane);
    s.setData(this.col(key)); return s;
  }
  col(key) { const v = this.data.d[key]; return this.times.map((t, i) => (v[i] == null ? { time: t } : { time: t, value: v[i] })); }

  // 依目前的指標重建數列；時間範圍由呼叫端保留
  build() {
    const LW = window.LightweightCharts, d = this.data.d, { up, down } = this.data, on = new Set(this.active());
    for (const s of Object.values(this.series).flat()) this.chart.removeSeries(s);
    this.series = {};
    const s = this.series;
    s.candle = this.chart.addSeries(LW.CandlestickSeries, { upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down, priceLineVisible: false }, 0);
    s.candle.setData(this.times.map((t, i) => ({ time: t, open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] })));
    for (const k of ["sma20", "sma50", "sma60"]) if (on.has(k)) s[k] = this.line(k, C[k], 0);
    if (on.has("bb")) s.bb = ["bbu", "bbl"].map((k) => this.line(k, C.bb, 0, { lineWidth: 1, lineStyle: 2 }));
    let pane = 0; this.panes = ["price"];
    if (on.has("volume")) {
      pane++; this.panes.push("volume");
      s.volume = this.chart.addSeries(LW.HistogramSeries, { priceFormat: { type: "custom", minMove: 1, formatter: big }, priceLineVisible: false, lastValueVisible: false }, pane);
      s.volume.setData(this.times.map((t, i) => (d.v[i] == null ? { time: t } : { time: t, value: d.v[i], color: (d.c[i] >= d.o[i] ? up : down) + "99" })));
    }
    if (on.has("rsi")) {
      pane++; this.panes.push("rsi");
      s.rsi = this.line("rsi", C.rsi, pane, { autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }) });
      for (const p of [70, 30]) s.rsi.createPriceLine({ price: p, color: "#8a8984", lineStyle: 2, lineWidth: 1, axisLabelVisible: false });
    }
    if (on.has("macd")) {
      pane++; this.panes.push("macd");
      s.hist = this.chart.addSeries(LW.HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, pane);
      s.hist.setData(this.times.map((t, i) => (d.hist[i] == null ? { time: t } : { time: t, value: d.hist[i], color: (d.hist[i] >= 0 ? up : down) + "aa" })));
      s.macd = this.line("macd", C.macd, pane); s.sig = this.line("sig", C.sig, pane);
    }
    this.layout(); this.legend();
  }

  // ---- 範圍 ------------------------------------------------------------
  last() { return this.times[this.times.length - 1]; }
  visible() { const r = this.chart.timeScale().getVisibleLogicalRange(); if (!r || !this.times) return null; const n = this.times.length, at = (x) => this.times[Math.min(n - 1, Math.max(0, x))]; return { from: at(Math.ceil(r.from - 0.01)), to: at(Math.floor(r.to + 0.01)) }; }
  idx(day) { let a = 0, b = this.times.length; while (a < b) { const m = (a + b) >> 1; if (this.times[m] < day) a = m + 1; else b = m; } return a; }
  // 用「第幾根」設定範圍，非交易日自動對到最近的交易日；少於 5 根也留出空間
  setVisible(from, to) {
    const n = this.times.length; let a = Math.min(this.idx(from), n - 1), b = this.idx(to);
    if (b >= n || this.times[b] > to) b--;
    b = Math.max(b, a); if (b - a < 4) a = Math.max(0, b - 4);
    this.show({ from: a - 0.5, to: b + (b === n - 1 ? 1.5 : 0.5) });
  }
  // 記住要求的範圍：版面高寬改變（轉向、全螢幕、展開指標）後再套用一次，直到使用者自己縮放或平移
  show(r) { this.want = r; this.chart.timeScale().setVisibleLogicalRange(r); }
  applyRange(k) {
    const days = RANGES.find((r) => r[0] === k)[1];
    if (k === "ALL" && !this.data.full) { this.pendingAll = true; this.pref.range = "ALL"; this.say("載入完整歷史中…"); this.api.setTriggerValue("need", "ALL"); return; }
    this.pref.range = k; this.pref.dates = null;
    this.setVisible(k === "ALL" ? this.times[0] : shift(this.last(), days), this.last());
    if (k !== "ALL" && !this.data.full && shift(this.last(), days) < this.times[0]) this.say("這段期間的資料沒有那麼早，顯示目前有的全部。"); else this.say("");
  }
  restore() { if (this.pref.dates) this.setVisible(...this.pref.dates); else this.applyRange(this.pref.range); }
  reset() { this.applyRange("6M"); this.auto(); this.sync(); this.save(); }
  auto() { for (const p of this.chart.panes()) try { p.priceScale("right").applyOptions({ autoScale: true }); } catch { /* 沒有價格軸的區塊 */ } }
  zoom(f) {
    const ts = this.chart.timeScale(), r = ts.getVisibleLogicalRange(); if (!r) return;
    const n = this.times.length, w = Math.min(Math.max((r.to - r.from) * f, 5), n + 4), right = Math.min(r.to, n + 1);
    this.show({ from: right - w, to: right });
  }
  pan(dir) { const ts = this.chart.timeScale(), r = ts.getVisibleLogicalRange(), w = (r.to - r.from) * 0.25 * dir, n = this.times.length; let a = r.from + w, b = r.to + w; if (b > n + 2) { a -= b - n - 2; b = n + 2; } if (a < -2) { b += -2 - a; a = -2; } this.show({ from: a, to: b }); }
  warnEdge() { const r = this.chart.timeScale().getVisibleLogicalRange(); if (r && r.from < -3 && !this.data.full && this.pref.mode === "advanced" && !this.pendingAll) this.say("要看更早的資料請按 ALL。"); }

  // ---- 操作 ------------------------------------------------------------
  click(e) {
    const b = e.target.closest("button"); if (!b || b.disabled) return;
    if (b.dataset.mode) { const keep = this.visible(); this.pref.mode = b.dataset.mode; this.build(); if (keep) this.setVisible(keep.from, keep.to); }
    else if (b.dataset.range) this.applyRange(b.dataset.range);
    else if (b.dataset.ind) { const k = b.dataset.ind, keep = this.chart.timeScale().getVisibleLogicalRange(); this.pref.ind = this.pref.ind.includes(k) ? this.pref.ind.filter((x) => x !== k) : [...this.pref.ind, k]; this.build(); if (keep) this.show(keep); }
    else { const a = b.dataset.act; if (a === "in") this.zoom(0.7); else if (a === "out") this.zoom(1 / 0.7); else if (a === "left") this.pan(-1); else if (a === "right") this.pan(1);
      else if (a === "auto") this.auto(); else if (a === "reset") return this.reset(); else if (a === "full") return this.toggleFull(); else if (a === "dates") this.dates();
      if (["in", "out", "left", "right", "auto"].includes(a)) return; }
    this.sync(); this.save();
  }
  dates() {
    const f = this.$(".from").value, t = this.$(".to").value;
    if (!f || !t) return this.say("請選開始與結束日期。");
    if (f > t) return this.say("開始日期不能晚於結束日期。");
    if (f > this.last() || t < this.times[0]) return this.say(`這段日期沒有資料。目前載入 ${this.times[0]} 到 ${this.last()}` + (this.data.full ? "。" : "，更早的請先按 ALL。"));
    this.pref.dates = [f, t]; this.pref.range = ""; this.setVisible(f, t);
    this.say(f < this.times[0] ? `最早只有 ${this.times[0]}` + (this.data.full ? "。" : "，更早的請先按 ALL。") : "");
  }
  say(t) { this.$(".msg").textContent = t; }
  sync() {
    const adv = this.pref.mode === "advanced", on = new Set(this.active());
    this.wrap.classList.toggle("advanced", adv);
    this.$$(".adv").forEach((x) => (x.hidden = !adv));
    this.$$("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === this.pref.mode)));
    this.$$("[data-range]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.range === this.pref.range)));
    this.$$("[data-ind]").forEach((b) => b.setAttribute("aria-pressed", String(on.has(b.dataset.ind))));
    const v = this.visible(); if (v) { const f = this.$(".from"), t = this.$(".to"); f.min = t.min = this.data.full ? this.times[0] : ""; f.max = t.max = this.last(); f.value = v.from; t.value = v.to; }
    this.layout(); this.drawSlider();
  }
  // 只有不連續的設定變更才存到 Session State（縮放與平移不會通知伺服器）
  save() { clearTimeout(this.saver); this.saver = setTimeout(() => { if (!this.dead && !this.pendingAll) this.api.setStateValue("prefs", { mode: this.pref.mode, range: this.pref.range, ind: this.pref.ind, dates: this.pref.dates || null }); }, 700); }

  legend(p) {
    const d = this.data?.d; if (!d) return; const n = this.times.length;
    const vr = this.chart.timeScale().getVisibleLogicalRange(); let i = vr ? Math.min(n - 1, Math.max(0, Math.floor(vr.to + 0.01))) : n - 1; if (p && p.logical != null && p.point) i = Math.min(n - 1, Math.max(0, Math.round(p.logical)));
    const box = this.$(".legend"); box.textContent = "";
    const add = (t, c) => { const s = document.createElement("span"); s.textContent = t + "　"; if (c) s.style.color = c; box.append(s); };
    const prev = i ? d.c[i - 1] : null, chg = prev ? (d.c[i] / prev - 1) * 100 : null, col = chg == null || Math.abs(chg) < 0.005 ? null : chg > 0 ? this.data.up : this.data.down;
    add(this.times[i] + (this.data.partial && i === n - 1 ? "（盤中）" : "")); add(`開 ${num(d.o[i])} 高 ${num(d.h[i])} 低 ${num(d.l[i])} 收 ${num(d.c[i])}`); if (chg != null) add(`${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%`, col);
    const on = this.active();
    if (on.includes("volume")) add(`量 ${big(d.v[i])} ${this.data.unit}`);
    for (const k of ["sma20", "sma50", "sma60"]) if (on.includes(k)) add(`${k.toUpperCase()} ${num(d[k][i])}`, C[k]);
    if (on.includes("bb")) add(`布林 ${num(d.bbu[i])}／${num(d.bbl[i])}`, C.bb);
    if (on.includes("rsi")) add(`RSI ${num(d.rsi[i], 1)}`, C.rsi);
    if (on.includes("macd")) add(`MACD ${num(d.macd[i], 3)}／訊號 ${num(d.sig[i], 3)}`, C.macd);
  }

  // ---- 版面與全螢幕 -------------------------------------------------------
  layout() {
    if (!this.chart || this.dead) return;
    const box = this.$(".chart"), small = this.wrap.clientWidth < 640, subs = (this.panes?.length || 1) - 1;
    if (this.full) { box.style.height = "0px"; const lg = this.$(".legend"), cs = this.$(".chartbox").clientHeight - (getComputedStyle(lg).position === "static" ? lg.offsetHeight : 0); box.style.height = Math.max(180, cs) + "px"; }
    else box.style.height = (small ? 320 : 400) + subs * (small ? 84 : 100) + "px";
    // 等圖表依新高度重排後，再分配各區高度：主圖最高，下方指標固定高度
    clearTimeout(this.fit); this.fit = setTimeout(() => this.fitPanes(subs, small), 60);
    this.drawSlider();
  }
  fitPanes(subs, small) {
    if (this.dead || !this.chart) return;
    const panes = this.chart.panes(), h = this.$(".chart").clientHeight - 28;
    if (this.want) this.chart.timeScale().setVisibleLogicalRange(this.want);
    if (panes.length !== (this.panes?.length || 1) || subs < 1 || h <= 0) return;
    const sub = Math.round(Math.max(36, Math.min(this.full ? h * 0.18 : small ? 84 : 100, (h * 0.5) / subs)));
    panes[0].setStretchFactor ? (panes[0].setStretchFactor(h - sub * subs), panes.slice(1).forEach((p) => p.setStretchFactor(sub))) : panes.slice(1).forEach((p) => p.setHeight(sub));
  }
  async toggleFull() {
    if (this.full) { if (this.native && document.fullscreenElement) await document.exitFullscreen().catch(() => {}); this.native = false; return this.setFull(false); }
    // 電腦與 Android 用瀏覽器全螢幕；不支援時（iPhone）放到瀏覽器的最上層，蓋滿整個網頁
    this.native = false;
    if (this.wrap.requestFullscreen) {
      // 有些內嵌瀏覽器會一直不回應，最多等 0.4 秒就改用蓋滿網頁
      const ok = await Promise.race([this.wrap.requestFullscreen().then(() => true, () => false), new Promise((r) => setTimeout(() => r(false), 400))]);
      this.native = ok && !!document.fullscreenElement;
    }
    this.setFull(true);
  }
  setFull(v) {
    this.full = v; this.wrap.classList.toggle("full", v); this.$("[data-act=full]").textContent = v ? "離開" : "全螢幕";
    document.documentElement.style.overflow = v ? "hidden" : "";
    if (v && !this.native && this.wrap.showPopover) try { this.wrap.setAttribute("popover", "manual"); this.wrap.showPopover(); } catch { this.wrap.removeAttribute("popover"); }
    else if (!v && this.wrap.hasAttribute("popover")) { try { this.wrap.hidePopover(); } catch { /* 已經關閉 */ } this.wrap.removeAttribute("popover"); }
    requestAnimationFrame(() => this.layout()); setTimeout(() => this.layout(), 200);
  }

  // ---- Range Slider（自己畫：全部收盤線＋可拖曳的視窗）------------------------------
  initSlider() {
    const el = this.$(".slider"); let drag = null;
    const x2i = (x) => (x / el.clientWidth) * (this.times.length - 1);
    const win = () => { const r = this.chart.timeScale().getVisibleLogicalRange(), n = this.times.length - 1; return r ? [Math.max(0, r.from), Math.min(n, r.to)] : [0, n]; };
    const set = (a, b) => { const n = this.times.length - 1; if (b - a < 5) return; this.show({ from: Math.max(-0.5, a), to: Math.min(n + 1.5, b) }); };
    this.on(el, "pointerdown", (e) => { if (!this.times) return; const r = el.getBoundingClientRect(), x = e.clientX - r.left, [a, b] = win(), n = this.times.length - 1, xa = (a / n) * r.width, xb = (b / n) * r.width, grip = e.pointerType === "touch" ? 22 : 10;
      drag = { x, a, b, kind: Math.abs(x - xa) < grip && (xb - xa > 2 * grip || x <= xa) ? "l" : Math.abs(x - xb) < grip ? "r" : x > xa && x < xb ? "m" : "j" };
      if (drag.kind === "j") { const w = b - a, c = Math.min(Math.max(x2i(x), w / 2), n - w / 2); set(c - w / 2, c + w / 2); drag = { x, a: c - w / 2, b: c + w / 2, kind: "m" }; }
      try { el.setPointerCapture(e.pointerId); } catch { /* 模擬事件沒有指標 */ } });
    this.on(el, "pointermove", (e) => { if (!drag) return; const x = e.clientX - el.getBoundingClientRect().left, n = this.times.length - 1, dx = x2i(x) - x2i(drag.x);
      if (drag.kind === "l") set(Math.min(drag.a + dx, drag.b - 5), drag.b); else if (drag.kind === "r") set(drag.a, Math.max(drag.b + dx, drag.a + 5));
      else { const w = drag.b - drag.a, a = Math.min(Math.max(drag.a + dx, 0), n - w); set(a, a + w); } });
    const end = () => { if (drag) { drag = null; this.pref.range = ""; const v = this.visible(); if (v) this.pref.dates = [v.from, v.to]; this.sync(); this.save(); } };
    this.on(el, "pointerup", end); this.on(el, "pointercancel", end);
    this.on(el, "keydown", (e) => { if (e.key === "ArrowLeft") this.pan(-1); else if (e.key === "ArrowRight") this.pan(1); else return; e.preventDefault(); });
  }
  drawSlider() {
    const el = this.$(".slider"); if (!this.times || !this.chart || el.hidden || !el.clientWidth) return;
    const cv = el.querySelector("canvas"), dpr = window.devicePixelRatio || 1, w = el.clientWidth, h = el.clientHeight;
    if (cv.width !== w * dpr || cv.height !== h * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
    const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
    const c = this.data.d.c, n = c.length, step = Math.max(1, Math.floor(n / w)); let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < n; i += step) { if (c[i] < lo) lo = c[i]; if (c[i] > hi) hi = c[i]; }
    g.beginPath(); for (let i = 0; i < n; i += step) { const x = (i / Math.max(1, n - 1)) * w, y = h - 5 - ((c[i] - lo) / (hi - lo || 1)) * (h - 10); i ? g.lineTo(x, y) : g.moveTo(x, y); }
    g.strokeStyle = C.sma20; g.lineWidth = 1.2; g.stroke();
    const r = this.chart.timeScale().getVisibleLogicalRange(); if (!r) return;
    const a = (Math.max(0, r.from) / Math.max(1, n - 1)) * w, b = (Math.min(n - 1, r.to) / Math.max(1, n - 1)) * w;
    g.fillStyle = "rgba(120,130,150,.28)"; g.fillRect(0, 0, a, h); g.fillRect(b, 0, w - b, h);
    g.fillStyle = this.ink; for (const x of [a, b]) { g.fillRect(Math.min(Math.max(x - 2, 0), w - 4), 8, 4, h - 16); }
    const v = this.visible(); if (v) el.setAttribute("aria-valuetext", `${v.from} 到 ${v.to}`);
  }
  destroy() { this.dead = true; clearTimeout(this.saver); if (this.full) this.setFull(false); this.ro.disconnect(); (this.offs || []).forEach((f) => f()); this.chart?.remove(); }
}

export default function (component) {
  const { data, parentElement: root, setStateValue, setTriggerValue } = component;
  try {
    const c = (root.__tp ||= new StockChart(root));
    c.update(data, { setStateValue, setTriggerValue });
  } catch (e) {
    console.error("圖表載入失敗", e);
    root.__tp?.destroy?.(); root.__tp = null;
    const m = root.querySelector(".msg"); if (m) m.textContent = "互動圖表無法載入，改用備援圖表。";
    if (!root.__failed) { root.__failed = true; setStateValue("failed", true); }
    return;
  }
  return () => { root.__tp?.destroy(); root.__tp = null; };
}
