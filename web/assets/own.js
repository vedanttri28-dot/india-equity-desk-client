/* Pages that follow the chosen fund and the company tabs beside the chart: "I'm stuck", every fund house, the screener, results season, fund news,
   numbers, peers, owners, results, and the newest portfolios's portfolios. Saved screens stay in this browser. */
"use strict";
{
const {ls, esc, save, cell} = kit;
const sg = v => v > 0 ? "+" : v < 0 ? "−" : "", med = l => { const s = [...l].sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : 0; };

/* ---------- names on two axes, with a line splitting each: used for the skill map and for peers ---------- */
function quad(box, o) {
  const W = box.clientWidth, H = o.h || box.clientHeight || 360, R = o.rows; if (W < 120 || H < 120 || !R.length) { box.innerHTML = ""; return; }
  const q = (k, f) => { const s = R.map(r => r[k]).sort((a, b) => a - b); return s[Math.round(f * (s.length - 1))]; }, wide = R.length > 40 ? .01 : 0;
  const span = (k, sp) => { let a = Math.min(q(k, wide), sp ?? Infinity), b = Math.max(q(k, 1 - wide), sp ?? -Infinity); if (a === b) { a -= 1; b += 1; } const p = (b - a) * .07; return [a - p, b + p]; }, [x0, x1] = span("x", o.sx), [y0, y1] = span("y", o.sy);
  const L = 44, B = 40, w = W - L - 8, h = H - B, cl = (v, a, b) => Math.max(a, Math.min(b, v)), X = v => L + (cl(v, x0, x1) - x0) / (x1 - x0) * w, Y = v => 4 + (y1 - cl(v, y0, y1)) / (y1 - y0) * (h - 8), tick = (a, b, n) => { const raw = (b - a) / n, m = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 5, 10].find(k => k * m >= raw) * m, t = []; for (let v = Math.ceil(a / st) * st; v <= b; v += st) t.push(+v.toFixed(6)); return t; };
  const named = R.length <= 24, me = R.filter(r => r.me), rest = R.filter(r => !r.me), put = [], label = r => { const x = X(r.x), y = Y(r.y), tw = r.n.length * 6.6 + 14, left = x + tw > W, bx = left ? x - tw : x + 8; if (!r.me && put.some(p => Math.abs(p[1] - y) < 13 && bx < p[0] + p[2] && bx + tw > p[0])) return ""; put.push([bx, y, tw]); return `<text class="qn${r.me ? " me" : ""}" x="${(left ? x - 9 : x + 9).toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="${left ? "end" : "start"}">${esc(r.n)}</text>`; };
  const ln = me.map(label).join("") + (named ? rest.map(label).join("") : "");
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(o.label)}">${tick(y0, y1, 5).map(t => `<path class="gr" d="M${L} ${Y(t).toFixed(1)}H${W - 8}"/><text class="yt" x="${L - 7}" y="${(Y(t) + 4).toFixed(1)}" text-anchor="end">${t}</text>`).join("")}${tick(x0, x1, Math.max(3, Math.min(7, W / 110))).map(t => `<text class="xt" x="${X(t).toFixed(1)}" y="${h + 14}" text-anchor="middle">${t}</text>`).join("")}
    ${o.sx == null ? "" : `<path d="M${X(o.sx).toFixed(1)} 0V${h}" stroke="var(--dim)" stroke-dasharray="4 4"/>`}${o.sy == null ? "" : `<path d="M${L} ${Y(o.sy).toFixed(1)}H${W - 8}" stroke="var(--dim)" stroke-dasharray="4 4"/>`}
    ${(o.corner || []).map((c, i) => `<text class="qc" x="${i % 2 ? W - 14 : L + 6}" y="${i < 2 ? 18 : h - 8}" text-anchor="${i % 2 ? "end" : "start"}">${esc(c)}</text>`).join("")}
    ${[...rest, ...me].map(r => `<circle class="qd${r.me ? " me" : ""}${r.off ? " off" : ""}" cx="${X(r.x).toFixed(1)}" cy="${Y(r.y).toFixed(1)}" r="${r.me ? 7.5 : named ? 6 : 5}" data-k="${esc(r.k || "")}" data-tip="${esc(r.t)}"/>`).join("")}${ln}
    <text class="xt" x="${L + w / 2}" y="${H - 6}" text-anchor="middle">${esc(o.x)}</text><text class="xt" transform="translate(11 ${h / 2}) rotate(-90)" text-anchor="middle">${esc(o.y)}</text></svg>`;
  box.onclick = e => { const k = e.target.dataset?.k; if (k && o.go) o.go(k); };
}
document.addEventListener("alpine:init", () => Alpine.directive("quad", (el, {expression}, {evaluateLater, effect, cleanup}) => {
  const ev = evaluateLater(expression); let was = ""; el.classList.add("cv");
  const go = () => { if (!el._o || !el.isConnected) return; const k = el.clientWidth + "x" + el.clientHeight; if (k === was) return; was = k; quad(el, el._o); }, ro = new ResizeObserver(() => requestAnimationFrame(go)); ro.observe(el);
  effect(() => ev(o => { el._o = o ? Alpine.raw(o) : null; was = ""; o ? requestAnimationFrame(go) : el.innerHTML = ""; })); cleanup(() => ro.disconnect());
}));

/* ---------- the screener: field -> [name, decimals, what it is] ---------- */
const F = {mcap: ["Market value, ₹ cr", 0, "In crore, at the last close"], price: ["Price, ₹", 1, ""], pe: ["P/E", 1, "Price for ₹1 of yearly profit"], rel: ["P/E against industry", 2, "1 is the same as the middle company of its industry, 0.8 is a fifth cheaper"], pb: ["P/B", 1, "Price for ₹1 of book value"], ev: ["Value / op. profit", 1, "Company value with debt, over yearly operating profit"], fcf: ["Free cash yield, %", 1, "Cash left after investment, against market value"], debt: ["Debt / op. profit", 1, "Years of operating profit needed to repay net debt. Minus means more cash than debt"],
  need: ["Growth priced in, %", 0, "Yearly growth in free cash the price assumes for ten years, at a 12% required return"], g5: ["Sales, 5 years, %", 0, "Sales growth a year over five years"], yoy: ["Sales, last quarter, %", 0, "Against the same quarter a year before"], roce: ["ROCE, %", 0, "Return on capital employed"],
  d1: ["1 day, %", 1, ""], m1: ["1 month, %", 1, ""], m3: ["3 months, %", 1, ""], m6: ["6 months, %", 1, ""], y1: ["1 year, %", 1, ""], high: ["From 1-year high, %", 0, "How far below its highest close of the year"], rank: ["Strength, 0 to 100", 0, "Where its one-year price move ranks among the shares we follow"],
  net: ["Fund money, 3 months, ₹ cr", 0, "Net bought by the funds on file over three months"], own: ["Funds that hold it, %", 0, "Share of the schemes on file that own it"], promoter: ["Promoters, %", 1, "Promoter holding"], proch: ["Promoters, 1-year change", 1, "In points"], fii: ["Foreign funds, %", 1, ""], fiich: ["Foreign, 1-year change", 1, "In points"], dii: ["Indian funds, %", 1, "Mutual funds, insurers, pension funds"], diich: ["Indian, 1-year change", 1, "In points"], pledge: ["Promoter pledge, %", 1, "Share of promoter shares pledged for loans"],
  cr: ["Delivered a day, ₹ cr", 0, "Average delivery value: how easy it is to trade"], w: ["In your fund, %", 2, "Weight in the fund chosen above"], b: ["In its benchmark, %", 2, ""], a: ["More or less than benchmark", 2, "In points"]};
const VIEW = {basic: ["Main", ["price", "mcap", "pe", "roce", "yoy", "y1", "a"]], value: ["Value", ["pe", "rel", "pb", "ev", "fcf", "debt", "need"]], growth: ["Growth", ["yoy", "g5", "need", "roce", "pe", "y1"]], price: ["Price", ["d1", "m1", "m3", "m6", "y1", "high", "rank"]], owners: ["Owners", ["own", "net", "promoter", "proch", "fii", "fiich", "dii", "diich", "pledge"]], mine: ["Your fund", ["w", "b", "a", "m6", "pe", "yoy", "net"]]};
const PRESET = [["Good business, out of favour", "High return on capital, a fifth or more below its high", [["roce", 20, null], ["high", null, -20], ["debt", null, 2]], "basic"], ["Growing, and not dear", "Sales up 15% or more, no dearer than its industry", [["yoy", 15, null], ["g5", 12, null], ["rel", null, 1]], "value"],
  ["Sales speeding up", "Last quarter well above the five-year pace", [["yoy", 25, null], ["g5", null, 20], ["roce", 12, null]], "growth"], ["Funds are building it", "Net fund buying, price above its past", [["net", 300, null], ["m6", 0, null], ["cr", 35, null]], "owners"], ["Funds are leaving", "Net fund selling of ₹300 crore or more", [["net", null, -300]], "owners"],
  ["Cash rich", "More cash than debt, 4% free cash yield", [["debt", null, 0], ["fcf", 4, null]], "value"], ["Promoters adding", "Promoter holding up over a year, no pledge", [["proch", .5, null], ["pledge", null, 0]], "owners"], ["Priced for less than it did", "Price assumes less growth than the last five years delivered", [["need", 0, null], ["g5", 10, null], ["roce", 15, null]], "value"], ["In your benchmark, not in your fund", "The bets you make by leaving something out", [["b", .3, null], ["w", null, 0]], "mine"]];

window.ownPart = get => ({
  sc: ls.get("screen", {f: [], view: "basic", sector: "", size: "", name: ""}), scs: ls.get("screens", []), scmax: 50, scq: "", scn: "",
  hq: "", hsort: "size", skc: "", skw: "", whoq: "", whomax: 40, wside: "", hby: "sector", hmon: 12, nkind: "", nq: "", ssq: "",
  sy: null, sy0: "", talked: "", stk: "",
  F, VIEW, PRESET,

  // ---------- the newest portfolios ----------
  startOwn() { this.loadSync(); setInterval(() => document.hidden || this.loadSync(), 60000); },
  async loadSync() {
    try { const r = await get("sync"); if (!r.found) return; const old = this.sy0; this.sy = r; this.sy0 = r.loaded || "";
      if (old && old !== this.sy0) { this.dks = null; this.pk = {}; this.boats = []; this.say("New fund portfolios arrived. This page now shows them."); setTimeout(() => this.reopen(), 1500); } } catch { /* the next minute asks again */ }
  },
  ago(t) { if (!t) return "not yet"; const m = Math.round((Date.now() - Date.parse(t)) / 60000); return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`; },
  get syOld() { return !this.sy?.checked || Date.now() - Date.parse(this.sy.checked) > 5.4e6; },
  get hero1() { return this.dk?.key === "me" || !this.dkhouse ? "background:linear-gradient(90deg,#0B1F3A,#2C4A73)" : this.paint(this.dkhouse.name).replace("120deg", "90deg"); },
  get crumb1() { const h = this.dkhouse; return this.dk?.key === "me" ? "Draft portfolio" : [h?.name, this.dkperson?.name].filter((x, i, l) => x && x !== this.dk?.name && l.indexOf(x) === i).join(" / ") || "Fund house"; },

  // ---------- loading ----------
  openOwn(t, a) {
    if (t === "houses") { this.pull("houses", "houses"); if (a === "skill") this.pull("skill", "skill"); if (a === "who") { this.names(); if (this.sub) this.pull("who", "sides", /^IN[A-Z0-9]{10}$/.test(this.sub) ? {isin: this.sub} : {sector: this.sub}); } if (!this.dks) this.loadDesks(); }
    if (t === "screen") { this.pull("screen", "screen"); if (this.dk?.key !== "me" || this.bp) this.pull("fund", "fund", this.fp); }
    if (t === "stuck") this.pull("fund", "fund", this.fp).then(f => { if (!f?.held) return; this.pull("next", "next", this.fp); this.pull("season", "season", this.fp); });
    const v = t === "fund" && this.fa;
    if (v === "ahead") { this.pull("season", "season", this.fp); this.pull("fnews", "fnews", this.fp); }
    if (v === "ship") this.pull("heat", "bets", {...this.fp, by: this.hby, months: this.hmon});
    if (t === "file" && /^IN[A-Z0-9]{10}$/.test(a)) {
      const isin = a, L = {numbers: [["num", "numbers"], ["peer", "peers"], ["res", "results"]], owners: [["ownr", "owners"]], books: [["books", "books"]]}[this.fv] || [], at = ["peers", "results", "brokers"].includes(this.sub) && "at-" + this.sub;
      Promise.all(L.map(([k, n]) => this.pull(k, n, {isin}))).then(() => at && setTimeout(() => document.getElementById(at)?.scrollIntoView({block: "start"}), 250));
    }
  },
  setHeat(o) { Object.assign(this, o); this.pull("heat", "bets", {...this.fp, by: this.hby, months: this.hmon}); },
  heatmax() { return Math.max(1, ...(this.pg.heat?.rows || []).flatMap(r => r.v.map(Math.abs))) * .8; },

  // ---------- results season and fund news ----------
  get ssrows() { const s = this.ssq.trim().toLowerCase(), l = (this.pg.season?.rows || []).filter(r => !s || `${r.symbol} ${r.sector}`.toLowerCase().includes(s)); return this.so.ss ? this.sorted("ss", l) : l; },
  get weeks1() { const w = this.pg.season?.weeks; return w?.length ? {rows: w.map(x => [x.name, x.w]), names: ["Share of the fund reporting, %"], label: "Share of the fund that reports each week", f: v => v.toFixed(1)} : null; },
  get nrows() { const s = this.nq.trim().toLowerCase(); return (this.pg.fnews?.rows || []).filter(r => (!this.nkind || r.kind === this.nkind) && (!s || `${r.symbol} ${r.text}`.toLowerCase().includes(s))); },
  get nkinds() { return [...new Set((this.pg.fnews?.rows || []).map(r => r.kind))]; },
  ntone: k => k === "Filing" ? "" : k === "Broker" ? "info" : k === "Large trade" ? "warn" : "",

  // ---------- every fund house ----------
  get hrows() {
    const s = this.hq.trim().toLowerCase(), l = (this.pg.houses?.rows || []).filter(r => !s || r.name.toLowerCase().includes(s)), k = {size: r => r.size || 0, name: null, ahead: r => r.judged >= 3 ? r.ahead / r.judged : -1, managers: r => r.managers}[this.hsort];
    return k ? [...l].sort((a, b) => k(b) - k(a)) : [...l].sort((a, b) => a.name.localeCompare(b.name));
  },
  openHouse(k, tab = "fund") { if (!this.dks) return this.loadDesks().then(ok => ok && this.openHouse(k, tab)); this.setHouse(k); this.to(tab); },
  openFund(k, a) { if (!this.dks) return this.loadDesks().then(ok => ok && this.openFund(k, a)); this.setDesk(k); this.to("fund", a); },
  get skillcat() { return [...new Set((this.pg.skill?.rows || []).map(r => r.category))].sort(); },
  skn: "3",
  skall() { return (this.pg.skill?.rows || []).filter(r => r.at[this.skn]).map(r => ({...r, y: r.at[this.skn][0], spot: r.at[this.skn][1]})).sort((a, b) => b.y - a.y); },
  get sktime() { const S = this.pg.skill; return S ? `${this.skn === "1" ? "one year" : this.skn === "3" ? "three years" : "five years"}, ${S.span[this.skn].join(" to ")}` : ""; },
  get skrows() { const s = this.skw.trim().toLowerCase(); return this.skall().filter(r => (!this.mineOnly || !this.cat || this.cat.keys.includes(r.key)) && (!this.skc || r.category === this.skc) && (!s || `${r.name} ${r.who} ${r.house}`.toLowerCase().includes(s))); },
  get skquad() {
    const S = this.pg.skill; if (!S) return null; const on = new Set(this.skrows.map(r => r.key)), mine = this.dkperson ? this.dkperson.funds : [this.dk?.key];
    return {rows: this.skall().filter(r => on.has(r.key) || !(this.mineOnly && this.cat) && mine.includes(r.key)).map(r => ({x: r.x, y: r.y, n: r.name.replace(/ Fund$/, ""), k: r.key, me: mine.includes(r.key), t: `${r.name}, ${r.who || r.house}. ${r.x}% different, ${this.s1(r.y)} points a year against its benchmark over the past ${this.sktime}`})),
      sx: S.split, sy: 0, x: `How different its ${S.month} portfolio is from the benchmark, % of the money`, y: `Points a year ahead, past ${this.skn === "1" ? "year" : this.skn + " years"}`, corner: ["Quiet winners", "Stars", "Passive and lagging", "Stubborn"], label: "Active funds by how different they are and how far ahead of their benchmark. The table beside it has the same figures.", go: k => this.openFund(k)};
  },
  whoGo(x) { this.to("houses", "who", x); },
  get whorows() { const s = this.whoq.trim().toLowerCase(), l = (this.pg.who?.rows || []).filter(r => (!this.mineOnly || !this.cat || this.cat.keys.includes(r.key)) && (!this.wside || (this.wside === "over" ? r.a > .05 : this.wside === "under" ? r.a < -.05 && r.w > 0 : !r.w)) && (!s || `${r.name} ${r.house} ${r.who}`.toLowerCase().includes(s))); return this.so.who ? this.sorted("who", l) : l; },

  // ---------- the screener ----------
  get scall() { const S = this.pg.screen; if (!S) return []; const raw = Alpine.raw(S); return raw._all ||= raw.rows.map(x => Object.fromEntries(raw.cols.map((c, i) => [c, x[i]]))); },
  get scrows() {
    const m = Object.fromEntries((this.pg.fund?.rows || []).filter(r => r.isin).map(r => [r.isin, r])), c = this.sc, s = this.scq.trim().toLowerCase(), has = !!this.pg.fund?.rows;
    const l = this.scall.map(r => { const x = m[r.isin]; return {...r, w: has ? x?.w || 0 : null, b: has ? x?.b || 0 : null, a: has ? x?.a || 0 : null}; })
      .filter(r => (!c.sector || r.sector === c.sector) && (!c.size || r.size === c.size) && (!s || `${r.symbol} ${r.name} ${r.industry}`.toLowerCase().includes(s)) && c.f.every(([k, a, b]) => (a == null && b == null) || (r[k] != null && (a == null || r[k] >= a) && (b == null || r[k] <= b))));
    return this.so.sc ? this.sorted("sc", l) : [...l].sort((a, b) => (b.mcap || 0) - (a.mcap || 0));
  },
  get sccols() { const v = VIEW[this.sc.view]?.[1] || VIEW.basic[1]; return [...new Set([...this.sc.f.map(f => f[0]), ...v])].slice(0, 11); },
  get scsectors() { return [...new Set(this.scall.map(r => r.sector))].sort(); },
  keepSc() { ls.set("screen", this.sc); this.scmax = 50; },
  usePre(p) { this.sc = {...this.sc, f: p[2].map(f => [...f]), view: p[3], name: p[0]}; this.so.sc = null; this.keepSc(); },
  addF(k) { if (!k) return; if (this.sc.f.some(f => f[0] === k)) return this.say("That filter is already in the list."); this.sc.f.push([k, null, null]); this.sc.name = ""; this.keepSc(); },
  setF(i, j, v) { const n = v === "" ? null : +v; if (n !== null && isNaN(n)) return; this.sc.f[i][j] = n; this.sc.name = ""; this.keepSc(); },
  dropF(i) { this.sc.f.splice(i, 1); this.sc.name = ""; this.keepSc(); },
  saveSc() { const n = this.scn.trim().slice(0, 40); if (!n) return this.say("Give the screen a name first."); this.scs = [...this.scs.filter(s => s.name !== n), {...JSON.parse(JSON.stringify(this.sc)), name: n}].slice(-20); ls.set("screens", this.scs); this.sc.name = n; this.scn = ""; this.keepSc(); this.say("Saved in this browser."); },
  openSc(s) { this.sc = JSON.parse(JSON.stringify(s)); this.keepSc(); },
  dropSc(n) { this.scs = this.scs.filter(s => s.name !== n); ls.set("screens", this.scs); },
  scv(r, k) { const v = r[k]; return v == null ? "–" : `${["a", "proch", "fiich", "diich", "net", "d1", "m1", "m3", "m6", "y1"].includes(k) ? sg(v) : v < 0 ? "−" : ""}${Math.abs(v).toLocaleString("en-IN", {minimumFractionDigits: F[k][1], maximumFractionDigits: F[k][1]})}`; },
  scc: (r, k) => ["a", "proch", "fiich", "diich", "net", "d1", "m1", "m3", "m6", "y1", "yoy"].includes(k) ? (r[k] > 0 ? "pos" : r[k] < 0 ? "neg" : "") : "",
  sccsv() { const c = this.sccols, R = this.scrows; save(`screen_${this.d?.day || ""}.csv`, "\ufeff" + [["Symbol", "Company", "Sector", "Industry", ...c.map(k => F[k][0])], ...R.map(r => [r.symbol, r.name, r.sector, r.industry, ...c.map(k => r[k] ?? "")])].map(l => l.map(x => cell(String(x))).join(",")).join("\r\n"), "text/csv"); },

  // ---------- company tabs ----------
  ycols(D, a, b) { const g = k => D?.find(r => r.name === k); const s = g(a[0]) || g(a[1]), n = g(b); return {s, n}; },
  get growc() { const c = this.pg.num?.chart; return c?.length ? {rows: c.map(r => [r.name, r.sales, r.profit]), names: ["Sales", "Net profit"], label: "Sales and net profit by year, ₹ crore", f: v => Math.round(v).toLocaleString("en-IN")} : null; },
  get yoyc() { const c = this.pg.num?.growth; return c?.length ? {rows: c.map(r => [r.name, r.sales, r.profit == null ? null : Math.max(-100, Math.min(150, r.profit))]), names: ["Sales", "Net profit"], label: "Growth against the same quarter a year before, %"} : null; },
  numv: (r, v) => v == null ? "–" : (Math.abs(v) >= 100 || Number.isInteger(v) ? Math.round(v).toLocaleString("en-IN") : v.toFixed(Math.abs(v) < 10 ? 2 : 1)).replace("-", "−") + (r.unit === "%" ? "%" : ""),
  get peerquad() { const p = this.pg.peer; return p?.dots?.length > 2 ? {rows: p.dots.map(d => ({x: d.x, y: d.y, n: d.name, k: d.isin, me: d.me, t: `${d.name}: return on capital ${d.x}%, P/E ${d.y}`})), sx: p.mid.roce, sy: p.mid.pe, x: "Return on capital, %", y: "P/E", label: "Peers by return on capital and P/E", go: k => this.fileGo(k, "peers")} : null; },
  place(k) { const p = this.pg.peer?.place?.[k]; return p ? `${p.n} of ${p.of}` : "–"; },
  get ownline() { const o = this.pg.ownr; if (!o) return null; const at = c => { const [m, y] = c.split(" "); return `${y}-${String("JanFebMarAprMayJunJulAugSepOctNovDec".indexOf(m) / 3 + 1).padStart(2, "0")}-28`; }; const R = o.rows.filter(r => /Promoter|nstitution/.test(r.name)).slice(0, 3); return {series: R.map(r => ({name: r.name, points: o.cols.map((c, i) => [at(c), r.v[i]]).filter(p => p[1] != null)})), rel: false, unit: "%", dp: 1}; },
  get reactc() { const r = this.pg.res?.rows; return r?.length ? {rows: r.slice(0, 16).reverse().map(x => [x.q || x.on, x.d5]), names: ["Against its industry, one week"], tone: true, label: "Points against its industry in the week after each result"} : null; },

  // ---------- stuck? questions with an answer from this fund's own figures ----------
  get stuck() {
    const f = this.pg.fund, n = this.pg.next, s = this.pg.season, out = [], P = v => `${sg(v)}${Math.abs(v).toFixed(1)}`; if (!f?.held) return out;
    const act = [...f.rows].filter(r => r.isin), big = act.filter(r => r.w && r.a > 0).sort((a, b) => b.a - a.a)[0], drag = act.filter(r => r.add != null).sort((a, b) => a.add - b.add)[0], help = act.filter(r => r.add != null).sort((a, b) => b.add - a.add)[0], risk = f.risky?.[0];
    const go = (...a) => () => this.to(...a), chk = (isin, side) => () => this.setTr({isin, side});
    if (big) out.push({k: "one", q: "I cannot decide on one company", a: `Your largest bet is ${big.symbol}, ${P(big.a)} points above the benchmark. Start there, or type any other name.`, b: `Check ${big.symbol}`, go: chk(big.isin, "sell"), pick: true});
    if (f.now?.gap != null) out.push({k: "lag", q: f.now.gap < 0 ? "My fund is behind. What went wrong?" : "I am ahead. Is it skill or one lucky name?", a: `${P(f.now.gap)} points against the benchmark since ${f.now.from}. ${f.now.gap < 0 ? drag ? `${drag.symbol} cost most, ${P(drag.add)}.` : "" : help ? `${help.symbol} gave most, ${P(help.add)}.` : ""}`, b: "See hits and misses", go: go("fund", "ship")});
    if (n?.buy?.length) { const c = n.buy.filter(r => !r.stop?.length).slice(0, 2); out.push({k: "cash", q: "I have cash. Where should I look first?", a: c.length ? `Of ${n.nb} names, the evidence leans most towards ${c.map(r => `${r.symbol} (${r.rating} of 100)`).join(" and ")}. That is where to look first, not an instruction to buy.` : `${n.nb} names looked at and none passes every check today. Waiting is a valid answer.`, b: "Open the list", go: go("next")}); }
    if (risk) out.push({k: "risk", q: "I need to cut risk without selling everything", a: `${risk.symbol} alone causes ${Math.round(risk.part)}% of the likely straying from the benchmark.`, b: `Check a sale of ${risk.symbol}`, go: chk(risk.isin, "sell")});
    if (s?.found) out.push({k: "res", q: "Which results should I prepare for?", a: s.say.at(-1) || "No dates known yet.", b: "Open results season", go: go("fund", "ahead")});
    out.push({k: "riv", q: "What are my rivals doing?", a: n?.build?.length ? `Most money across all funds went into ${n.build.filter(r => r.way > 0).slice(0, 3).map(r => r.symbol).join(", ")} over three months.` : "See the funds with the most alike portfolios and their last trades.", b: "See look-alike funds", go: () => this.dk.key.startsWith("h-") ? this.to("houses") : this.to("boat", this.dk.key)});
    out.push({k: "tech", q: "I know the business, not the chart", a: `The chart is read for you in words: the trend, the floor and ceiling prices, and what would break it.`, b: big ? `Read ${big.symbol}'s chart` : "Open a chart", go: go("file", big?.isin || "", big ? "chart" : "")});
    out.push({k: "ab", q: "Two companies, room for one", a: "Both go through the same checks, then five parts with visible weights. It can also answer neither.", b: "Compare two", go: go("trade", "versus")});
    out.push({k: "out", q: "What outside event could hurt me most?", a: "Oil, the rupee, rates, metals and policy, each against what you hold, with names that lean the other way.", b: "See what moves the fund", go: go("fund", "risk")});
    const m = f.mandate, tight = (f.rules || []).filter(r => r.ok !== null && r.room != null).sort((a, b) => a.room - b.room)[0];
    if (m || tight) out.push({k: "may", q: "What am I allowed to buy?", a: `${m?.what || "We have not found this fund's own document, so only the rules every fund follows are checked."}${tight ? ` Tightest limit: ${tight.name.toLowerCase()}, ${tight.have}${tight.unit} against ${tight.kind} ${tight.limit}${tight.unit}.` : ""}`, b: "See its rules and room", go: () => { this.to("fund"); setTimeout(() => document.querySelector("[data-board=fund] [data-p=rules]")?.scrollIntoView({block: "center"}), 900); }});
    out.push({k: "try", q: "What if I changed a few weights?", a: "Type new weights and see straying, sectors, limits and past shocks before and after. Nothing is sent anywhere.", b: "Try changes", go: go("fund", "try")});
    out.push({k: "meet", q: "I have a meeting in ten minutes", a: "Five lines on the fund: where it stands, the largest bets, what helped, what hurt and what is next.", b: "Write them", go: () => { this.talked = this.talk().join("\n"); this.$nextTick(() => document.getElementById("talk")?.scrollIntoView({block: "center"})); }});
    return out;
  },
  talk() {
    const f = this.pg.fund, s = this.pg.season, P = v => `${sg(v)}${Math.abs(v).toFixed(1)}`; if (!f?.held) return []; const A = f.rows.filter(r => r.isin), over = A.filter(r => r.a > 0).sort((a, b) => b.a - a.a).slice(0, 3), un = A.filter(r => r.a < 0).sort((a, b) => a.a - b.a).slice(0, 3), up = A.filter(r => r.add != null).sort((a, b) => b.add - a.add)[0], dn = A.filter(r => r.add != null).sort((a, b) => a.add - b.add)[0], st = f.standing?.rows?.at(-1);
    return [`${this.dk.name}, portfolio of ${f.month}.`, `1. ${f.now?.gap != null ? `Since ${f.now.from} the fund is ${P(f.now.fund)}% against ${P(f.now.bench)}% for its benchmark, ${P(f.now.gap)} points.` : f.head}`, st ? `2. Over ${st.years} ${st.years > 1 ? "years" : "year"} it is ${P(st.gap)} points ${st.years > 1 ? "a year " : ""}against the benchmark, rank ${st.rank} of ${st.of} in its category.` : `2. ${f.head}`, `3. Largest bets for: ${over.map(r => `${r.symbol} ${P(r.a)}`).join(", ")}. Against: ${un.map(r => `${r.symbol} ${P(r.a)}`).join(", ")}.`, up && dn ? `4. Helped most: ${up.symbol} ${P(up.add)} points. Hurt most: ${dn.symbol} ${P(dn.add)} points.` : `4. ${f.active}% of the money sits away from the benchmark.`, `5. ${s?.say?.at(-1) || "No result dates known yet."}`];
  },
  async talkCopy() { try { await navigator.clipboard.writeText(this.talked); this.say("Copied."); } catch { this.say("The browser blocked copying. Select the text instead."); } },
});
}
