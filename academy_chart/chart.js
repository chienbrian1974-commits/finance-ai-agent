// 學院的標記圖：時間軸只顯示「第幾根」（考試不透露日期），價格以決定日收盤＝100。
// 所有文字都用 textContent 放進畫面；標記結果以 setStateValue("marks") 交給 Python 評分。
const DAY = 86400, BASE = 946684800;              // 2000-01-01 起每根加一天，只用來排序，畫面不顯示日期
const T = (i) => BASE + i * DAY, I = (t) => Math.round((t - BASE) / DAY);
// 工具由 Python 決定（每課不同）：[鍵, 名稱, 種類]；種類 pivot＝轉折點、level＝水平價位、line＝兩點連線（存在 鍵_line）
const LINE = { neck: "#2a78d6", upper: "#2a78d6", lower: "#6250d6", confirm: "#1baf7a", invalid: "#c0392b" };
const MAX_PIVOTS = 6;
const EMPTY = { pivots: [], neck: null, neck_line: null, upper_line: null, lower_line: null, confirm: null, invalid: null };
const REF_LINE = { neck: "neck_pts", upper: "upper_pts", lower: "lower_pts" };

function cssVar(el, n, f) { return (getComputedStyle(el).getPropertyValue(n) || "").trim() || f; }
const r2 = (v) => Math.round(v * 100) / 100;

class MarkChart {
  constructor(root) {
    this.root = root; this.wrap = root.querySelector(".wrap"); this.$ = (s) => root.querySelector(s); this.$$ = (s) => [...root.querySelectorAll(s)];
    this.tool = "pivot"; this.sel = null; this.hist = []; this.lines = []; this.offs = [];
    this.on(this.wrap, "click", (e) => this.button(e));
  }
  on(t, n, f, o) { t.addEventListener(n, f, o); this.offs.push(() => t.removeEventListener(n, f, o)); }

  create() {
    const LW = window.LightweightCharts;
    this.chart = LW.createChart(this.$(".chart"), {
      autoSize: true, layout: { background: { color: "transparent" }, attributionLogo: true },
      rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, rightOffset: 3, tickMarkFormatter: (t) => String(I(t)) },
      localization: { timeFormatter: (t) => `第 ${I(t)} 根`, priceFormatter: (p) => p.toFixed(2) },
      crosshair: { mode: LW.CrosshairMode.Normal },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: true },
    });
    this.candles = this.chart.addSeries(LW.CandlestickSeries, { priceLineVisible: false, lastValueVisible: false });
    this.vol = this.chart.addSeries(LW.HistogramSeries, { priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "custom", formatter: (v) => v.toFixed(1) + "×" } }, 1);
    this.marker = LW.createSeriesMarkers(this.candles, []);
    const lineOpt = { lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, pointMarkersVisible: false };
    this.lineS = {}; this.refS = {};                         // 兩點連線（頸線、上下邊界），需要時才建立
    this.newLine = (key, ref) => this.chart.addSeries(LW.LineSeries, { ...lineOpt, color: LINE[key] || "#2a78d6", ...(ref ? { lineWidth: 1, lineStyle: 2 } : {}) });
    this.chart.panes()[1]?.setStretchFactor(0.28);
    this.chart.subscribeClick((p) => this.click(p));
    this.chart.subscribeCrosshairMove((p) => this.legend(p));
  }

  update(data, api) {
    this.api = api;
    if (!this.chart) this.create();
    this.wrap.classList.toggle("ro", !!data.readonly);
    this.setTools(data);
    this.chart?.panes()[1]?.setStretchFactor(data.vol_pane || 0.28);     // 量價課把量的區塊放大
    const fresh = !this.data || this.data.version !== data.version, grew = !fresh && !!data.future !== !!this.data.future;
    this.data = data;
    this.theme();
    if (fresh) {
      this.marks = JSON.parse(JSON.stringify(data.marks || EMPTY));
      this.hist = []; this.sel = null; this.build();
      this.chart.timeScale().fitContent();
    } else if (grew) { this.data = data; this.build(); }
    if (data.readonly) this.marks = JSON.parse(JSON.stringify(data.marks || this.marks));
    this.draw(); this.sync();
  }
  setTools(data) {
    const tools = data.tools || [["pivot", "轉折點", "pivot"], ["neck", "頸線", data.neck_mode === "line" ? "line" : "level"], ["confirm", "確認價", "level"], ["invalid", "失效價", "level"]];
    const sig = JSON.stringify(tools);
    this.tools = Object.fromEntries(tools.map(([k, label, kind]) => [k, { label, kind }]));
    if (sig === this.toolSig) return;
    this.toolSig = sig;
    const seg = this.$(".seg"); seg.textContent = "";
    for (const [k, label] of tools) { const b = document.createElement("button"); b.dataset.tool = k; b.textContent = label; seg.append(b); }
    if (!this.tools[this.tool]) this.tool = "pivot";
  }
  label(k) { return this.tools?.[k]?.label || k; }
  theme() {
    const ink = cssVar(this.wrap, "--st-text-color", "#1f2937"), line = cssVar(this.wrap, "--st-border-color", "#dfe5ee");
    this.ink = ink;
    this.chart.applyOptions({ layout: { textColor: ink, panes: { separatorColor: line } }, grid: { vertLines: { color: line + "55" }, horzLines: { color: line + "55" } } });
  }
  build() {
    const d = this.data, n = d.o.length, fut = d.future || { o: [] };
    const fade = (c) => c + "66", rows = [], vols = [];
    for (let i = 0; i < n; i++) {
      rows.push({ time: T(i), open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] });
      vols.push({ time: T(i), value: d.v[i] ?? 0, color: (d.v[i] ?? 0) >= 1.3 ? d.accent : "#8a94a6aa" });
    }
    for (let k = 0; k < fut.o.length; k++) {                 // 揭曉：決定日之後的走勢（淡色）
      const up = fut.c[k] >= fut.o[k], col = fade(up ? d.up : d.down);
      rows.push({ time: T(n + k), open: fut.o[k], high: fut.h[k], low: fut.l[k], close: fut.c[k], color: col, wickColor: col, borderColor: col });
      vols.push({ time: T(n + k), value: fut.v[k] ?? 0, color: "#8a94a655" });
    }
    this.candles.applyOptions({ upColor: d.up, downColor: d.down, wickUpColor: d.up, wickDownColor: d.down, borderVisible: false });
    this.candles.setData(rows); this.vol.setData(vols);
    if (this.volLine) this.vol.removePriceLine(this.volLine);
    this.volLine = this.vol.createPriceLine({ price: 1.3, color: d.accent, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "1.3 倍均量" });
  }

  // ---- 標記 -------------------------------------------------------------
  click(p) {
    if (this.data.readonly || !p.point || p.logical == null) return;
    const n = this.data.o.length, i = Math.round(p.logical), price = this.candles.coordinateToPrice(p.point.y);
    if (price == null) return;
    if (this.tool === "pivot") {
      if (i < 0 || i >= n) { this.say("請點在題目範圍內的 K 線上"); return; }
      this.push();
      const at = this.marks.pivots.findIndex((x) => x[0] === i);
      if (at >= 0) { this.marks.pivots.splice(at, 1); this.sel = null; this.say(`已移除第 ${i} 根的轉折點`); }
      else {
        if (this.marks.pivots.length >= MAX_PIVOTS) { this.hist.pop(); this.say(`最多標 ${MAX_PIVOTS} 個轉折點，先點已標的點可以移除`); return; }
        const hi = this.data.h[i], lo = this.data.l[i], kind = Math.abs(price - hi) <= Math.abs(price - lo) ? "H" : "L";
        this.marks.pivots.push([i, kind === "H" ? hi : lo, kind]); this.marks.pivots.sort((a, b) => a[0] - b[0]);
        this.sel = { kind: "pivot", i }; this.say(`第 ${i} 根 ${kind === "H" ? "高點" : "低點"} ${(kind === "H" ? hi : lo).toFixed(2)}（‹ › 可以前後微調）`);
      }
    } else if (this.tools[this.tool]?.kind === "line") {
      const key = this.tool, lk = key + "_line", name = this.label(key);
      if (i < 0 || i >= n) { this.say(`${name}的兩點要點在題目範圍內`); return; }
      this.push();
      let pt = [i, r2(price)];                               // 靠近已標的轉折點（±1 根、0.25 ATR）時對齊
      let snapped = false;
      for (const [pi, pp] of this.marks.pivots) if (Math.abs(pi - i) <= 1 && Math.abs(pp - price) <= 0.25 * this.data.atr) { pt = [pi, pp]; snapped = true; }
      if (!snapped) {                                        // 沒有標轉折點時，靠近那根的最低（最高）價就對齊
        const lo = this.data.l[i], hi = this.data.h[i], tol = 0.3 * this.data.atr;
        if (Math.abs(price - lo) <= tol && Math.abs(price - lo) <= Math.abs(price - hi)) pt = [i, lo];
        else if (Math.abs(price - hi) <= tol) pt = [i, hi];
      }
      const nl = this.marks[lk];
      if (!nl || nl.length === 2) { this.marks[lk] = [pt]; this.say(`${name}第一點：第 ${pt[0]} 根 ${pt[1].toFixed(2)}，再點第二點`); }
      else if (nl[0][0] === pt[0]) { this.hist.pop(); this.say("第二點要在不同的 K 線上"); return; }
      else { this.marks[lk] = [nl[0], pt].sort((a, b) => a[0] - b[0]); this.sel = { kind: "line", key }; this.say(`${name}：第 ${this.marks[lk][0][0]} 根到第 ${this.marks[lk][1][0]} 根（▲▼ 可以整條上下微調，再點兩下可以重畫）`); }
    } else {
      this.push();
      let v = price;                                         // 靠近已標轉折點的價位時自動對齊
      for (const [, pp] of this.marks.pivots) if (Math.abs(pp - price) <= 0.25 * this.data.atr) v = pp;
      this.marks[this.tool] = r2(v); this.sel = { kind: "line", key: this.tool };
      this.say(`${this.label(this.tool)} ${v.toFixed(2)}（▲▼ 可以微調）`);
    }
    this.draw(); this.sync();
  }
  push() { this.hist.push(JSON.stringify(this.marks)); if (this.hist.length > 50) this.hist.shift(); }
  button(e) {
    const b = e.target.closest("button"); if (!b || this.data?.readonly) return;
    if (b.dataset.tool) { this.tool = b.dataset.tool; const kind = this.tools[this.tool]?.kind;
      this.say(kind === "pivot" ? "點 K 線標轉折點（自動對齊高點或低點），再點一次可以移除"
        : kind === "line" ? `${this.label(this.tool)}要點兩下（兩個轉折點），會連成一條線延伸到決定日` : `點圖上的價位設定${this.label(this.tool)}`);
      this.draw(); return; }
    const a = b.dataset.act, s = this.sel, n = this.data.o.length;
    if (a === "undo") { const h = this.hist.pop(); if (h) this.marks = JSON.parse(h); else this.say("沒有可以復原的動作"); }
    else if (a === "clear") { this.push(); this.marks = JSON.parse(JSON.stringify(EMPTY)); this.sel = null; }
    else if ((a === "left" || a === "right") && s?.kind === "pivot") {
      const k = this.marks.pivots.findIndex((x) => x[0] === s.i), j = s.i + (a === "left" ? -1 : 1);
      if (k < 0 || j < 0 || j >= n || this.marks.pivots.some((x) => x[0] === j)) return;
      this.push(); const kind = this.marks.pivots[k][2]; this.marks.pivots[k] = [j, kind === "H" ? this.data.h[j] : this.data.l[j], kind]; this.sel = { kind: "pivot", i: j };
      this.say(`轉折點移到第 ${j} 根`);
    } else if ((a === "up" || a === "down") && s?.kind === "line" && this.marks[s.key + "_line"]?.length === 2) {
      this.push(); const dv = (a === "up" ? 1 : -1) * 0.1 * this.data.atr, lk = s.key + "_line"; this.marks[lk] = this.marks[lk].map(([i, p]) => [i, r2(p + dv)]);
      this.say(`${this.label(s.key)}整條移動 0.1 ATR`);
    } else if ((a === "up" || a === "down") && s?.kind === "line" && this.marks[s.key] != null) {
      this.push(); this.marks[s.key] = r2(this.marks[s.key] + (a === "up" ? 1 : -1) * 0.1 * this.data.atr); this.say(`${this.label(s.key)} ${this.marks[s.key].toFixed(2)}`);
    } else if (a === "left" || a === "right") { this.say("先點一個轉折點再微調"); return; }
    else if (a === "up" || a === "down") { this.say("先設定一條線再微調"); return; }
    this.draw(); this.sync();
  }

  draw() {
    for (const b of this.$$("[data-tool]")) b.setAttribute("aria-pressed", String(b.dataset.tool === this.tool));
    for (const l of this.lines) this.candles.removePriceLine(l);
    this.lines = [];
    const m = this.marks, ref = this.data.ref || null, ms = [];
    const cnt = { H: 0, L: 0 };                               // 高點、低點各自編號：L1、H1、L2
    m.pivots.forEach(([i, , k]) => ms.push({ time: T(i), position: k === "H" ? "aboveBar" : "belowBar", shape: k === "H" ? "arrowDown" : "arrowUp",
      color: this.sel?.kind === "pivot" && this.sel.i === i ? this.data.accent : this.ink, text: `${k}${++cnt[k]}` }));
    const levels = Object.keys(this.tools).filter((k) => this.tools[k].kind === "level");
    const lineKeys = Object.keys(this.tools).filter((k) => this.tools[k].kind === "line");
    for (const key of levels) if (m[key] != null)
      this.lines.push(this.candles.createPriceLine({ price: m[key], color: LINE[key], lineWidth: 2, lineStyle: 0, axisLabelVisible: true, title: this.label(key) }));
    if (ref) {
      ref.pivots.forEach((i, j) => ms.push({ time: T(i), position: "atPriceMiddle", price: ref.pivot_prices[j], shape: "circle", color: "#e8a20c", text: "參考" }));
      for (const key of levels) if (ref[key] != null && !(key === "neck" && ref.neck_pts))
        this.lines.push(this.candles.createPriceLine({ price: ref[key], color: LINE[key], lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "參考" + this.label(key) }));
    }
    const last = this.data.o.length - 1 + (this.data.future ? this.data.future.o.length : 0);
    const seg = (pts) => { if (!pts || pts.length !== 2) return []; const [[i1, p1], [i2, p2]] = pts, k = (p2 - p1) / (i2 - i1);
      return [{ time: T(i1), value: p1 }, { time: T(Math.max(last, i2)), value: p1 + k * (Math.max(last, i2) - i1) }]; };
    for (const key of new Set([...lineKeys, ...Object.keys(this.lineS)])) {
      const pts = lineKeys.includes(key) ? m[key + "_line"] : null;
      (this.lineS[key] ||= this.newLine(key, false)).setData(seg(pts));
      if (pts?.length === 1) ms.push({ time: T(pts[0][0]), position: "atPriceMiddle", price: pts[0][1], shape: "square", color: LINE[key] || "#2a78d6", text: this.label(key) + "起點" });
    }
    for (const key of new Set([...Object.keys(REF_LINE), ...Object.keys(this.refS)])) {
      const pts = ref?.[REF_LINE[key]];
      if (pts || this.refS[key]) (this.refS[key] ||= this.newLine(key, true)).setData(seg(pts));
    }
    if (this.data.future) ms.push({ time: T(this.data.o.length - 1), position: "aboveBar", shape: "square", color: "#8a94a6", text: "決定日" });
    ms.sort((a, b) => a.time - b.time);
    try { this.marker.setMarkers(ms); } catch { this.marker.setMarkers(ms.filter((x) => x.position !== "atPriceMiddle")); }
  }
  legend(p) {
    const el = this.$(".legend"), i = p?.time != null ? I(p.time) : null, d = this.data;
    if (i == null || !d) { el.textContent = ""; return; }
    const src = i < d.o.length ? { o: d.o[i], h: d.h[i], l: d.l[i], c: d.c[i], v: d.v[i] } : d.future ? { o: d.future.o[i - d.o.length], h: d.future.h[i - d.o.length], l: d.future.l[i - d.o.length], c: d.future.c[i - d.o.length], v: d.future.v[i - d.o.length] } : null;
    if (!src || src.o == null) { el.textContent = ""; return; }
    el.textContent = `第 ${i} 根　開 ${src.o.toFixed(2)}　高 ${src.h.toFixed(2)}　低 ${src.l.toFixed(2)}　收 ${src.c.toFixed(2)}　量 ${src.v == null ? "—" : src.v.toFixed(1) + " 倍均量"}`;
  }
  say(t) { this.$(".msg").textContent = t; }
  sync() { if (!this.data.readonly) this.api.setStateValue("marks", { ...this.marks, version: this.data.version }); }
  destroy() { this.offs.forEach((f) => f()); this.chart?.remove(); }
}

export default function (component) {
  const { data, parentElement: root, setStateValue, setTriggerValue } = component;
  try {
    const c = (root.__ac ||= new MarkChart(root));
    c.update(data, { setStateValue, setTriggerValue });
  } catch (e) {
    console.error("標記圖載入失敗", e);
    const m = root.querySelector(".msg"); if (m) m.textContent = "標記圖無法載入，請重新整理網頁。";
    return;
  }
  return () => { root.__ac?.destroy(); root.__ac = null; };
}
