/* The fund manager's own pages: which fund you sit at, how it stands against its benchmark, hits and misses, what moves it, what next,
   the buy or sell check, A or B, the journal, and one file per share (chart, factors, brokers, documents).
   The chosen fund and the journal stay in this browser. */
"use strict";
{
const NOHOLD = "We hold no readable portfolio here, so there is nothing to measure. Pick another fund above.", EMPTY = "This draft is empty. Pick a fund above, or start a draft from the fund you run.";
const {ls, esc, save, cell} = kit;
const sg = v => v > 0 ? "+" : v < 0 ? "−" : "";
const inr = v => (Math.abs(v) >= 1000 ? Math.round(v) : +v.toFixed(Math.abs(v) < 100 ? 2 : 1)).toLocaleString("en-IN");

/* ---------- the price chart: candles, averages, volume and one pane under it, one crosshair through all three ---------- */
const PANE = {rsi: "RSI, 14 days", macd: "MACD", rs: "Against the Nifty 500, start = 100"};
function candles(box, o) {
  const W = box.clientWidth, H = (o.h || box.clientHeight || 460) - 48, c = o.chart, N = c.d.length, n = Math.min(o.n, N), from = N - n; if (W < 80 || H < 160) { box.innerHTML = ""; return; }
  const R = 58, w = W - R, cut = k => c[k].slice(from), D = cut("d"), O = cut("o"), Hi = cut("h"), Lo = cut("l"), C = cut("c"), V = cut("v"), sw = w / n, bw = Math.max(1, Math.min(11, sw * .68)), x = i => i * sw + sw / 2;
  const hv = Math.round(H * .11), hp = Math.round(H * .2), foot = 18, h1 = H - hv - hp - foot - 20, y2 = h1 + 8, y3 = y2 + hv + 12;
  const M = [["m20", "20-day average", "var(--s2)"], ["m50", "50-day average", "var(--s1)"], ["m200", "200-day average", "var(--s3)"]].filter(m => o.ma).map(m => [...m, cut(m[0])]);
  const all = [...Hi, ...Lo, ...M.flatMap(m => m[3])].filter(v => v != null), near = v => v != null && v > Math.min(...Lo) * .93 && v < Math.max(...Hi) * 1.07, L = (o.levels || []).filter(l => near(l.price)); all.push(...L.map(l => l.price));
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * .04; lo -= pad; hi += pad;
  const y = v => (hi - v) / (hi - lo) * h1, raw = (hi - lo) / 6, mag = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 2.5, 5, 10].find(k => k * mag >= raw) * mag, T = []; for (let t = Math.ceil(lo / st) * st; t <= hi; t += st) T.push(t);
  const f = v => v.toFixed(1), wick = [[], []], body = [[], []];
  for (let i = 0; i < n; i++) { const u = C[i] >= O[i] ? 0 : 1, a = y(Math.max(O[i], C[i])), b = y(Math.min(O[i], C[i])); wick[u].push(`M${f(x(i))} ${f(y(Hi[i]))}V${f(y(Lo[i]))}`); body[u].push(`M${f(x(i) - bw / 2)} ${f(a)}h${f(bw)}v${f(Math.max(1, b - a))}h-${f(bw)}z`); }
  const vm = Math.max(...V, 1), vol = [[], []]; for (let i = 0; i < n; i++) vol[C[i] >= O[i] ? 0 : 1].push(`M${f(x(i) - bw / 2)} ${y2 + hv}v-${f(V[i] / vm * hv)}h${f(bw)}V${y2 + hv}z`);
  const path = (a, Y) => { let s = "", on = false; a.forEach((v, i) => { if (v == null) { on = false; return; } s += `${on ? "L" : "M"}${f(x(i))} ${f(Y(v))}`; on = true; }); return s; };
  const p = o.pane, P = cut(p === "macd" ? "macd" : p), S2 = p === "macd" ? cut("sig") : null, pv = [...P, ...(S2 || [])].filter(v => v != null); let a = p === "rsi" ? 0 : Math.min(...pv), b = p === "rsi" ? 100 : Math.max(...pv); if (a === b) { a -= 1; b += 1; } const yp = v => y3 + (b - v) / (b - a) * hp;
  const lab = p === "rsi" ? [70, 30] : p === "macd" ? [0] : [100].filter(v => v > a && v < b), k = Math.max(2, Math.min(8, Math.floor(w / 96))), tone = {good: "var(--good)", bad: "var(--bad)", info: "var(--info)"};
  const word = d => new Date(d + "T00:00").toLocaleDateString("en-GB", n > 300 ? {month: "short", year: "2-digit"} : {day: "numeric", month: "short"});
  let used = []; const put = v => { let t = y(v); for (const u of used) if (Math.abs(u - t) < 15) t = u + (t >= u ? 15 : -15); used.push(t); return Math.max(8, Math.min(h1 - 4, t)); };
  const last = C.at(-1); used.push(y(last)); const said = [], named = l => { const t = y(l.price); if (said.some(u => Math.abs(u - t) < 17)) return false; said.push(t); return true; };
  box.innerHTML = `<p class="cr"></p><p class="cr c2r"></p><div class="cw" style="height:${H}px"><svg width="${W}" height="${H}" tabindex="0" role="img" aria-label="Daily prices, ${esc(D[0])} to ${esc(D.at(-1))}. Closed at ${inr(last)}. Arrow keys read each day.">
    ${T.map(t => `<path class="gr" d="M0 ${f(y(t))}H${w}"/>${Math.abs(y(t) - y(last)) < 13 || L.some(l => Math.abs(y(l.price) - y(t)) < 13) ? "" : `<text class="yt" x="${w + 7}" y="${f(y(t) + 4)}">${inr(t)}</text>`}`).join("")}
    <path d="${wick[0].join("")}" stroke="var(--good)" fill="none"/><path d="${wick[1].join("")}" stroke="var(--bad)" fill="none"/><path d="${body[0].join("")}" fill="var(--good)"/><path d="${body[1].join("")}" fill="var(--bad)"/>
    ${M.map(m => `<path d="${path(m[3], y)}" fill="none" stroke="${m[2]}" stroke-width="1.7" stroke-linejoin="round"/>`).join("")}
    ${L.map(l => `<g data-tip="${esc(l.tip)}"><path d="M0 ${f(y(l.price))}H${w}" stroke="${tone[l.tone]}" stroke-width="1.3" stroke-dasharray="6 4"/><path d="M0 ${f(y(l.price))}H${w}" stroke="transparent" stroke-width="12"/>${named(l) ? `<text class="ln" x="6" y="${f(y(l.price) - 5)}" style="fill:${tone[l.tone]}">${esc(l.name)}</text>` : ""}<text x="${w + 7}" y="${f(put(l.price) + 4)}" style="fill:${tone[l.tone]}">${inr(l.price)}</text></g>`).join("")}
    <path d="${vol[0].join("")}" fill="var(--good)" opacity=".45"/><path d="${vol[1].join("")}" fill="var(--bad)" opacity=".45"/><text class="yt" x="${w + 7}" y="${y2 + 10}">Volume</text>
    ${p === "rsi" ? `<rect x="0" y="${f(yp(70))}" width="${w}" height="${f(yp(30) - yp(70))}" fill="var(--dim)" opacity=".1"/>` : ""}
    ${lab.map(v => `<path class="gr" d="M0 ${f(yp(v))}H${w}"/><text class="yt" x="${w + 7}" y="${f(yp(v) + 4)}">${v}</text>`).join("")}<path d="${path(P, yp)}" fill="none" stroke="var(--s1)" stroke-width="1.7"/>${S2 ? `<path d="${path(S2, yp)}" fill="none" stroke="var(--s2)" stroke-width="1.5"/>` : ""}
    <text x="4" y="${y3 + 9}" style="font-family:var(--sans);letter-spacing:0">${PANE[p]}</text>
    ${Array.from({length: k}, (_, i) => { const j = Math.round(i / (k - 1) * (n - 1)); return `<text class="xt" x="${f(x(j))}" y="${H - 3}" text-anchor="${i ? i === k - 1 ? "end" : "middle" : "start"}">${word(D[j])}</text>`; }).join("")}
    <g class="tagv" transform="translate(${w + 1} ${f(y(last))})"><rect y="-9" width="${R - 1}" height="18" rx="4" style="fill:var(--ink)"/><text x="6" y="4">${inr(last)}</text></g><path class="xv" hidden d="" stroke="var(--dim)" stroke-dasharray="3 3"/></svg></div>`;
  const svg = box.querySelector("svg"), v = box.querySelector(".xv"), [r1, r2] = box.querySelectorAll(".cr"); let at = null;
  const show = i => {
    const off = i == null; at = off ? null : i; i = off ? n - 1 : i; const ch = i ? (C[i] / C[i - 1] - 1) * 100 : 0;
    r1.innerHTML = `<span class="mut">${new Date(D[i] + "T00:00").toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"})}</span><span>Open <b>${inr(O[i])}</b></span><span>High <b>${inr(Hi[i])}</b></span><span>Low <b>${inr(Lo[i])}</b></span><span>Close <b>${inr(C[i])}</b> <em class="${ch >= 0 ? "pos" : "neg"}">${sg(ch)}${Math.abs(ch).toFixed(2)}%</em></span><span>Volume <b>${(V[i] / 1e5).toFixed(1)} lakh</b></span>`;
    r2.innerHTML = M.map(m => `<span><i style="background:${m[2]}"></i>${m[1]} <b>${m[3][i] == null ? "–" : inr(m[3][i])}</b></span>`).join("") + `<span>${PANE[p]} <b>${P[i] == null ? "–" : P[i].toFixed(1)}</b>${S2 && S2[i] != null ? `, signal <b>${S2[i].toFixed(1)}</b>` : ""}</span>`;
    off ? v.setAttribute("hidden", "") : (v.removeAttribute("hidden"), v.setAttribute("d", `M${f(x(i))} 0V${H - foot}`));
  };
  svg.onpointermove = e => { const q = svg.getBoundingClientRect(); show(Math.max(0, Math.min(n - 1, Math.floor((e.clientX - q.left) / sw)))); };
  svg.onpointerleave = svg.onblur = () => show(null);
  svg.onkeydown = e => { const s = {ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9}[e.key]; if (!s) return; e.preventDefault(); show(Math.max(0, Math.min(n - 1, (at ?? n - 1) + s * (e.shiftKey ? 10 : 1)))); };
  show(null);
}
document.addEventListener("alpine:init", () => Alpine.directive("candle", (el, {expression}, {evaluateLater, effect, cleanup}) => {
  const ev = evaluateLater(expression); let was = ""; el.classList.add("cv");
  const go = () => { if (!el._o || !el.isConnected) return; const k = el.clientWidth + "x" + el.clientHeight; if (k === was) return; was = k; candles(el, el._o); }, ro = new ResizeObserver(() => requestAnimationFrame(go)); ro.observe(el);
  effect(() => ev(o => { el._o = o ? Alpine.raw(o) : null; was = ""; o ? requestAnimationFrame(go) : el.innerHTML = ""; })); cleanup(() => ro.disconnect());
}));

const INS = ["times", "mirror", "lab", "ahead", "hedging", "ideas", "houses", "money", "moved", "read", "gaps", "charts", "rivals", "drivers", "library", "sources", "quant", "assume", "calls", "checks", "ipo", "ranks"], DESK = ["home", "today", "fund", "next", "trade", "file", "screen", "stuck", "alerts", ...INS];      // pages that follow the fund chosen at the top
const UNDER = {stuck: "next"}, SAME = {time: "ship", moves: "risk", season: "ahead", news: "ahead", rules: ""}, PART = {peers: "numbers", results: "numbers", brokers: "owners"};      // old addresses still open the page that took them in
/* ---------- the light that follows the cursor: moved with transforms only, asleep when the cursor rests ---------- */
let on = false, due = 0, at = null, spots = [], found = -1e9;
const calm = matchMedia("(prefers-reduced-motion: reduce)"), fine = matchMedia("(hover:hover) and (pointer:fine)");
function heads() {                           // the coloured heads on screen, each with a soft highlight of its own; looked up at most every other second
  if (performance.now() - found < 2000 && spots.every(s => s.i.isConnected)) return; found = performance.now();
  spots = [...document.querySelectorAll(".ondesk>.dkb,.ondesk .hh")].filter(h => h.offsetParent).map(h => { let w = h.querySelector(":scope>.shn"); if (!w) { w = document.createElement("span"); w.className = "shn"; w.setAttribute("aria-hidden", "true"); w.append(document.createElement("i")); h.prepend(w); } const r = h.getBoundingClientRect(); return {i: w.firstChild, x: r.left, y: r.top + scrollY}; });
}
function shine() {                           // eleven times a second is enough: the graphics chip glides between the points (transition in pm.css)
  due = 0; if (!on || !at) return; const [x, y] = at, g = document.querySelector(".glow>i"); heads();
  if (g) { g.style.transform = `translate3d(${x}px,${y}px,0)`; g.classList.add("go"); } for (const s of spots) s.i.style.transform = `translate3d(${Math.round(x - s.x)}px,${Math.round(y - s.y + scrollY)}px,0)`;
}
function lit(want) { on = want && fine.matches && !calm.matches; document.documentElement.classList.toggle("lit", on); }
addEventListener("pointermove", e => { if (!on || e.pointerType === "touch") return; at = [e.clientX, e.clientY]; due ||= setTimeout(shine, 90); }, {passive: true});
[calm, fine].forEach(m => m.addEventListener("change", () => lit(ls.get("glow", true))));
lit(ls.get("glow", true));

window.pmPart = get => ({
  dk: ls.get("desk", null), dks: null, dke: "", pg: {}, pe: {}, pn: {}, pk: {},
  bq: "", bside: "", bmax: 24, shk: "", shq: "", shmax: 18, trk: "all", fdrv: "", nside: "buy", gridq: "",
  tq: {side: "buy", isin: "", pct: 1, ...ls.get("tradeform", {})}, why: "", wrong: "", journal: ls.get("journal", []), jo: null, joe: "", vs: ls.get("versus", {a: "", b: ""}),
  trd: ls.get("trd", false), tspan: "1y", tma: true, tlv: true, tpane: "rsi", recentf: ls.get("files", []), brm: false, docn: {},
  tries: ls.get("tries", {}), glow: ls.get("glow", true), UNDER,
  get onDesk() { return DESK.includes(this.tab); },
  get fa() { return SAME[this.arg] ?? this.arg; },

  // ---------- which fund you sit at ----------
  loadDesks() { return this.dks ? Promise.resolve(true) : this._ld ||= this.askDesks().finally(() => this._ld = null); },      // three parts of a page ask at once: one request
  async askDesks() {
    try { const r = await get("desks"); if (r.error) throw Error(r.error); this.dks = r; } catch (e) { this.dke = e.message; return false; }
    const f = this.dks.first, known = k => k === "me" || k?.startsWith("h-") ? true : k?.startsWith("p-") ? this.dks.people.some(p => p.key === k) : this.dks.schemes.some(s => s.key === k);
    if (!this.dk || !known(this.dk.key)) this.dk = {house: f.house, who: f.who, key: f.key, name: this.dks.schemes.find(s => s.key === f.key).name};
    this.dke = ""; return true;
  },
  get deskAll() { const D = this.dks; return D ? D._all ||= [...D.schemes.map(s => ({id: s.key, t: s.name, s: [s.category, s.held ? "" : "returns only"].filter(Boolean).join(", ")})), ...D.people.map(p => ({id: p.key, t: p.name, s: "Manager, " + (D.houses.find(h => h.key === p.house)?.name || "")})), ...D.houses.map(h => ({id: "h-" + h.key, t: h.name, s: "Whole house"}))] : []; },
  get dkpeople() { return (this.dks?.people || []).filter(p => p.house === this.dk?.house); },
  get dkperson() { return this.dks?.people.find(p => p.key === this.dk?.who) || null; },
  get dkfunds() { const p = this.dkperson, all = this.dks?.schemes || []; return p ? p.funds.map(k => all.find(s => s.key === k)).filter(Boolean) : all.filter(s => s.house === this.dk?.house); },
  get dkhouse() { return this.dk?.key === "me" ? null : this.dks?.houses.find(h => h.key === this.dk?.house) || null; },
  setDesk(key, who) {
    const D = this.dks; if (!D || !key) return; let d; if (key === "me" && this.dk?.key && this.dk.key !== "me") ls.set("fundwas", this.dk.key);      // a draft has no rivals of its own: the rival pages keep the last fund
    if (key === "me") d = {house: "me", who: "", key, name: this.bn || "My own portfolio"};
    else if (key.startsWith("p-")) { const p = D.people.find(p => p.key === key); if (!p) return this.say("This manager has no fund on file."); d = {house: p.house, who: key, key: p.funds.length > 1 ? key : p.funds[0], name: p.name}; }
    else if (key.startsWith("h-")) { const h = D.houses.find(h => "h-" + h.key === key); if (!h) return this.say("This fund house is not on file."); d = {house: h.key, who: "", key, name: h.name}; }
    else { const s = D.schemes.find(s => s.key === key); if (!s) return this.say("This fund is not in the switcher."); d = {house: s.house, who: who ?? (s.who.includes(this.dk?.who) ? this.dk.who : s.who[0] || ""), key, name: s.name}; }
    this.dk = d; ls.set("desk", d); this.shk = ""; this.bq = ""; this.fdrv = ""; this.reopen(); this.loadAlerts();
  },
  reopen() { const t = this.tab; return this.openPm(t, this.arg).then(() => this.tab === t && this.openOwn(t, this.arg)); },
  setHouse(h) { if (h === "me") return this.setDesk("me"); const s = this.dks.schemes.filter(s => s.house === h), b = s.find(s => s.held && !s.passive) || s.find(s => s.held) || s[0]; this.setDesk(b.key, ""); },
  setWho(w) { if (!w) { this.dk.who = ""; ls.set("desk", this.dk); return; } const p = this.dks.people.find(p => p.key === w), S = this.dks.schemes; this.setDesk(p.funds.find(k => S.find(s => s.key === k)?.held) || p.funds[0], w); },
  who1(f) { return (f?.who || []).map(w => w.name + (w.since ? `, since ${w.since}` : "") + (w.sole && f.who.length === 1 ? ", on their own" : "")).join("; "); },

  // ---------- loading: one slot per page part, an older answer never replaces a newer one ----------
  async pull(slot, name, params) {
    const n = this.pn[slot] = (this.pn[slot] || 0) + 1, id = JSON.stringify(params); if (this.pk[slot] === id && this.pg[slot]) return this.pg[slot];
    if (this.pk[slot] !== id) this.pg[slot] = null; this.pe[slot] = "";
    try { const r = await get(name, params); if (n !== this.pn[slot]) return null; if (r.error || r.found === false) throw Error(r.error || NOHOLD); this.pg[slot] = r; this.pk[slot] = id; return r; }
    catch (e) { if (n === this.pn[slot]) { this.pe[slot] = e.message || "This did not load."; this.pk[slot] = ""; } return null; }
  },
  prime() {                                  // once the page is quiet, ask for the fund's other tabs: the server then has them ready and a click shows them at once
    const k = this.dk.key, n = k + (this.fp.p || ""); if (this._pr === n || (k === "me" && !this.bp)) return; this._pr = n; clearTimeout(this._pt);
    this._pt = setTimeout(async () => { for (const name of ["fund", "cover", "ffactors", "ship", "season", "fnews", "next", "portfolio"]) { if (this.dk.key !== k || document.hidden) return; await fetch(`/api/plain/${name}?${new URLSearchParams(this.fp)}`, {priority: "low"}).then(r => r.arrayBuffer()).catch(() => 0); } }, 2500);
  },
  get fp() { const k = this.dk?.key; return k === "me" ? {key: k, p: this.bp} : this.up ? {key: k, p: this.whole(this.up.w, this.up)} : {key: k}; },
  async openPm(t, a) {
    if (DESK.includes(t)) { if (!await this.loadDesks()) return; } else return;
    if (this.dk.key === "me" && !this.bp && t !== "file" && !INS.includes(t)) { this.pe.fund = this.pe.next = this.pe.ff = this.pe.ship = EMPTY; this.pg = {...this.pg, fund: null, next: null, ff: null, ship: null}; if (t !== "trade") return t === "home" && this.names(); }
    this.prime(); if (t === "home") return this.openHome();
    if (INS.includes(t)) return void (this.pull("fund", "fund", this.fp), this.loadCat());
    if (t === "today") { this.pull("fund", "fund", this.fp).then(f => f?.held && a === "board" && this.pull("next", "next", this.fp)); return; }
    if (t === "fund") {
      this.ht || this.loadHeat(); if (a === "edit") { this.names(); this.openUp(); }
      const f = await this.pull("fund", "fund", this.fp); if (f && !f.held) return;
      const v = SAME[a] ?? a;
      if (v === "ship") this.pull("ship", "ship", {key: this.dk.key});
      if (v === "risk") { this.pull("hg", "cover", this.fp); this.pull("fp", "portfolio", {...this.fp, ...this.shock}); const r = await this.pull("ff", "ffactors", this.fp); if (r?.rows && !r.rows.some(x => x.key === this.fdrv)) this.fdrv = r.rows[0]?.key || ""; }
      if (v === "try") { this.names(); this.openUp(); this.pull("fp", "portfolio", {...this.fp, ...this.shock}); this.loadTry(); }
    }
    if (t === "next") this.pull("next", "next", this.fp);
    if (t === "trade") { this.names(); if (a === "versus") this.loadVs(); else if (a === "journal") this.loadJo(); else { if (/^IN[A-Z0-9]{10}$/.test(a)) { this.tq.isin = a; if (["buy", "sell"].includes(this.sub)) this.tq.side = this.sub; } this.loadTr(); if (!this.tq.isin) this.pull("next", "next", this.fp); } }
    if (t === "file") { this.names(); if (/^IN[A-Z0-9]{10}$/.test(a)) this.loadFile(); else this.pull("fund", "fund", this.fp); }
  },
  // ---------- try changes: new weights for a few names, kept per fund in this browser ----------
  get tries0() { return this.tries[this.dk?.key] || {}; },
  nowW(i) { return this.pg.fund?.rows?.find(r => r.isin === i)?.w || 0; },
  get tries1() { return Object.entries(this.tries0).map(([isin, w]) => ({isin, w, now: this.nowW(isin), b: this.pg.fund?.rows?.find(r => r.isin === isin)?.b || 0})); },
  setTry(i, v) {
    const m = {...this.tries0}; if (v === null) delete m[i]; else { if (!(i in m) && Object.keys(m).length >= 20) return this.say("Twenty changes at most. Undo one first."); m[i] = Math.round(Math.max(0, Math.min(100, +v || 0)) * 100) / 100; }
    this.tries = {...this.tries, [this.dk.key]: m}; if (!Object.keys(m).length) delete this.tries[this.dk.key]; ls.set("tries", this.tries); this.loadTry();
  },
  clearTry() { const t = {...this.tries}; delete t[this.dk.key]; this.tries = t; ls.set("tries", t); this.loadTry(); },
  loadTry() {
    let p = Object.entries(this.tries0).map(([i, w]) => `${i}:${w}`).join(","); if (p && this.up) { const c = 1 - (this.pg.fund?.cash || 0) / 100; p = this.whole({...this.up.w, ...Object.fromEntries(Object.entries(this.tries0).map(([i, w]) => [i, w * c]))}, this.up); }      // on top of your own list, in its units
    if (!p) { this.pg.tf = this.pg.tp = null; this.pk.tf = this.pk.tp = ""; return; }
    const keep = [this.pg.tf, this.pg.tp], q = {key: this.dk.key, p}; this.pull("tf", "fund", q); this.pull("tp", "portfolio", q); [this.pg.tf, this.pg.tp] = [this.pg.tf || keep[0], this.pg.tp || keep[1]];      // the last answer stays up until the new one is in
  },
  get tryrows() {
    return this.vsrows(this.pg.fund, this.pg.tf, this.pg.fp, this.pg.tp);
  },
  vsrows(a, b, ra, rb) {
    if (!a?.held || !b?.held) return []; const P = this.p1, u = (v, x) => v == null ? "Not known" : v + x;
    return [["Differs from the benchmark", u(a.active, "%"), u(b.active, "%")], ["Likely to stray, points a year", u(a.te?.te, ""), u(b.te?.te, "")], ["Moves when the benchmark moves 1%", u(a.te?.beta, "%"), u(b.te?.beta, "%")], ["Swings a year", u(a.te?.vol, "%"), u(b.te?.vol, "%")],
      ["Not in listed shares", u(a.cash, "%"), u(b.cash, "%")], ["Companies", a.n, b.n], ["Ten largest", P(a.top10), P(b.top10)], ...(ra || rb ? [["A one-in-20 day loses", this.p2(ra?.risk?.rows?.[0].v95), this.p2(rb?.risk?.rows?.[0].v95)]] : [])];
  },
  get trysay() {
    const a = this.pg.fund.te?.te, b = this.pg.tf.te?.te, bad = this.pg.tf.rules.filter(r => r.ok === false), c = this.pg.tf.cash, d = b - a;
    return [a == null || b == null ? "" : Math.abs(d) < .05 ? `The fund would stray about as much as now, ${b} points a year.` : `The fund would stray ${b} points a year instead of ${a}.`, c < 0 ? `It would need ${(-c).toFixed(1)}% more money than it has.` : "", bad.length ? `${bad.length} of its limits would be broken.` : "It would stay inside every limit we can measure."].filter(Boolean).join(" ");
  },
  near: v => [.25, .5, 1, 2, 3, 5].reduce((a, b) => Math.abs(b - v) < Math.abs(a - v) ? b : a),
  fShock(id, v) { if (v === "" || isNaN(+v)) delete this.shock[id]; else this.shock[id] = +v; this.pull("fp", "portfolio", {...this.fp, ...this.shock}); },
  hcut: v => v > 2 ? `${v}% smaller` : v < -2 ? `${-v}% larger` : "No change",
  setGlow() { this.glow = !this.glow; ls.set("glow", this.glow); lit(this.glow); this.say(this.glow ? "The light follows your cursor." : "Cursor light is off."); },

  agl: e => e === NOHOLD ? "" : e === EMPTY ? "Type or paste one" : "Try again",
  again(...slots) { if (slots.some(s => this.pe[s] === EMPTY)) return this.to("book"); slots.forEach(s => this.pk[s] = ""); this.reopen(); },

  // ---------- against the benchmark ----------
  get facts1() {
    const f = this.pg.fund; if (!f?.held) return []; const t = f.te || {}, n = f.now;
    return [["Fund size", f.size ? this.cro(f.size) : "Not set", f.cash != null ? `${f.cash}% not in listed shares` : ""], ["Differs from benchmark", `${f.active}%`, f.active < 40 ? "of its shares: close to the index" : f.active > 65 ? "of its shares: a stock picker's book" : "of the money in shares", "Active share: the part of the portfolio that sits differently from the benchmark. Under 40% usually means close to the index."],
      ["Likely to stray", t.te == null ? "Not known" : `${t.te} points`, "a year, up or down", "Expected tracking error, from a year of daily prices and today's gaps"], ["If the index moves 1%", t.beta == null ? "Not known" : `${t.beta}%`, "is the fund's usual move", "Beta against the fund's own benchmark"],
      [f.typed ? "Since your update" : "Since " + (n?.from || "month end"), n?.gap == null ? (f.typed ? "Not yet" : "Not known") : `${sg(n.gap)}${Math.abs(n.gap)} points`, n ? `fund ${this.s1(n.fund)}%, benchmark ${this.s1(n.bench)}%` : "" || (f.typed ? "starts with the next close" : ""), f.typed ? "Your list from the day you last changed it" : "If nothing was traded after the last published portfolio", n?.gap],
      ["Companies", String(f.n), `${f.bn} in the benchmark; top ten ${Math.round(f.top10)}%`]];
  },
  get bets() {
    const s = this.bq.trim().toLowerCase(), l = (this.pg.fund?.rows || []).filter(r => (!s || `${r.symbol} ${r.name} ${r.sector}`.toLowerCase().includes(s)) && (!this.bside || (this.bside === "over" ? r.a > 0 : this.bside === "under" ? r.a < 0 && r.w > 0 : this.bside === "none" ? !r.w : r.moved)));
    return this.sorted("bets", this.so.bets ? l : [...l].sort((a, b) => Math.abs(b.a) - Math.abs(a.a)));
  },
  get betmax() { return this.mx(this.pg.fund?.rows, "a"); },

  // ---------- hits and misses ----------
  get shiprows() { const s = this.shq.trim().toLowerCase(); const l = (this.pg.ship?.rows || []).filter(r => (!this.shk || r.kind === this.shk) && (!s || `${r.symbol} ${r.name} ${r.sector}`.toLowerCase().includes(s))); return this.so.ship ? this.sorted("ship", l) : [...l].sort((a, b) => Math.abs(b.add) - Math.abs(a.add)); },
  get shipline() { const s = this.pg.ship; return s ? {series: [{name: "Points ahead of the benchmark, added up", points: s.line.map(r => [r.key + "-28", r.sum])}], base: 0, rel: false, unit: " pts", dp: 1} : null; },
  get shipcols() { const s = this.pg.ship; return s ? {rows: s.line.map(r => [r.month, r.gap]), names: ["Points ahead"], tone: true, label: "Points ahead of the benchmark each month"} : null; },
  get trades1() { return (this.pg.ship?.trades || []).filter(t => this.trk === "all" || (this.trk === "buy") === t.buy); },
  tiny(l, w = 92, h = 24) { const v = l.filter(x => x != null); if (v.length < 2) return ""; const lo = Math.min(0, ...v), hi = Math.max(0, ...v), y = q => 2 + (hi - q) / (hi - lo || 1) * (h - 4), z = y(0).toFixed(1); return `<svg class="ty" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><path d="M0 ${z}H${w}" class="z"/><path d="${l.map((q, i) => q == null ? "" : `${i ? "L" : "M"}${(i / (l.length - 1) * w).toFixed(1)} ${y(q).toFixed(1)}`).join("")}" class="${v.at(-1) >= 0 ? "u" : "d"}"/></svg>`; },

  // ---------- what moves it ----------
  get dr1() { return this.pg.ff?.rows.find(r => r.key === this.fdrv) || null; },
  get gridrows() { const s = this.gridq.trim().toLowerCase(); return (this.pg.grid?.rows || []).filter(r => !s || r.name.toLowerCase().includes(s)); },
  gcell: c => !c ? "" : `background:color-mix(in srgb,var(--${c.d > 0 ? "s1" : c.d < 0 ? "s2" : "dim"}) ${[0, 26, 48, 74][c.m]}%,var(--raise))`,
  dots3: n => `<span class="d3" role="img" aria-label="${n} of 3">${[1, 2, 3].map(i => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`,

  // ---------- buy or sell, A or B ----------
  keepForm() { ls.set("tradeform", {side: this.tq.side, isin: this.tq.isin, pct: this.tq.pct}); },
  setTr(o) { Object.assign(this.tq, o); this.keepForm(); const h = `#/trade/${this.tq.isin}/${this.tq.side}`; this.tq.isin && location.hash !== h ? location.hash = h : this.loadTr(); },
  loadTr() { if (!this.tq.isin) { this.pg.tr = null; return; } this.keepForm(); this.why = this.wrong = ""; const d = this.dk.key === "me" && !this.bp ? {} : this.fp; if (this.dk.key.startsWith("s-")) this.pull("hm", "homes", {key: this.dk.key, isin: this.tq.isin}); else this.pg.hm = null; return this.pull("tr", "trade", {isin: this.tq.isin, side: this.tq.side, pct: this.tq.pct, ...d}); },
  verdict(r) { return r == null ? "mut" : r >= 60 ? "good" : r <= 40 ? "bad" : "mid"; },
  setVs(o) { Object.assign(this.vs, o); ls.set("versus", this.vs); this.sub ? this.to("trade", "versus") : this.loadVs(); },
  loadVs() { const q = this.sub.split(","); if (q.length === 2 && q.every(x => /^IN[A-Z0-9]{10}$/.test(x))) { Object.assign(this.vs, {a: q[0], b: q[1]}); ls.set("versus", this.vs); } if (!this.vs.a || !this.vs.b) { this.pg.vs = null; return; } if (this.vs.a === this.vs.b) { this.pg.vs = null; this.pe.vs = "Pick two different companies."; return; } const d = this.dk.key === "me" && !this.bp ? {} : this.fp; return this.pull("vs", "versus", {a: this.vs.a, b: this.vs.b, pct: this.tq.pct, ...d}); },
  nameOf(i) { const n = this.list.find(n => n.isin === i); return n ? n.name : ""; },
  symOf(i) { return this.list.find(n => n.isin === i)?.symbol || ""; },
  memo(t) {                                    // the one-page note for the investment committee, as plain text
    const L = [`${t.side === "buy" ? "BUY" : "SELL"} CHECK: ${t.name} (${t.symbol})`, `${this.dk.name}, ${this.dayf(this.d?.day || new Date().toISOString())}`, "", `${t.word}. Evidence ${t.rating} of 100, confidence ${t.confidence.toLowerCase()}.`, ""];
    if (t.stop.length) L.push(`STOPPED BY: ${t.stop.join(", ")}.`, ""); L.push("Checks that stop a trade"); t.gates.forEach(g => L.push(`${g.ok ? "Pass" : g.ok === false ? "FAIL" : "Not known"}  ${g.name}: ${g.text}`));
    L.push("", "For"); t.pros.forEach(p => L.push(`+ ${p.name}. ${p.text}`)); L.push("", "Against"); t.cons.forEach(p => L.push(`- ${p.name}. ${p.text}`));
    const w = t.whatif; if (w) L.push("", `Effect on ${w.name}`, `Weight ${w.w0}% to ${w.w1}% (benchmark ${w.b}%). Likely straying ${w.te0} to ${w.te1} points a year. ₹${w.crore} crore, about ${w.days} days.`);
    if (t.rivals.length) { L.push("", "Rival funds"); t.rivals.forEach(r => L.push(`${r.name}: ${r.what}, holds ${r.w}%.`)); } if (t.after) L.push(t.after); L.push("", t.cost.text);
    if (this.why) L.push("", "My reason", this.why); if (this.wrong) L.push("", "What would prove me wrong", this.wrong); L.push("", "Research notes, not advice. Nothing here places an order."); return L.join("\n");
  },
  memoFile(t) { save(`${t.symbol}_${t.side}_check_${this.d?.day || ""}.txt`, this.memo(t)); },
  async memoCopy(t) { try { await navigator.clipboard.writeText(this.memo(t)); this.say("Copied. Paste it into a mail or a note."); } catch { this.say("The browser blocked copying. Use Download instead."); } },

  // ---------- journal ----------
  note1(t) {
    if (!this.why.trim()) return this.say("Write one line on why first. That is the part you will want to read later.");
    const on = this.d?.day || new Date(Date.now() + 198e5).toISOString().slice(0, 10);
    this.journal.unshift({id: Date.now(), isin: t.isin, symbol: t.symbol, name: t.name, side: t.side, on, rating: t.rating, word: t.word, stop: t.stop, why: this.why.trim().slice(0, 600), wrong: this.wrong.trim().slice(0, 600), fund: this.dk.name, pct: this.tq.pct, learned: ""});
    ls.set("journal", this.journal); this.why = this.wrong = ""; this.jo = null; this.say("Written down. The journal will show what the share did next.");
  },
  async loadJo() {
    this.joe = ""; if (!this.journal.length) { this.jo = {}; return; }
    try { const r = await get("outcome", {j: this.journal.slice(0, 60).map(e => `${e.isin}:${e.on}:${e.side}`).join(",")}); this.jo = Object.fromEntries((r.rows || []).map(x => [`${x.isin}:${x.date}:${x.side}`, x])); this.jon = r.note; } catch (e) { this.joe = e.message; }
  },
  jon: "", jout(e) { return this.jo?.[`${e.isin}:${e.on}:${e.side}`]; },
  jset(e, k, v) { e[k] = v.slice(0, 600); ls.set("journal", this.journal); this.say("Saved in this browser."); },
  jdrop(e) { this.jgone = e; this.journal = this.journal.filter(x => x.id !== e.id); ls.set("journal", this.journal); this.say("Removed. Undo is at the top of the journal."); }, jgone: null,
  jback() { this.journal = [...this.journal, this.jgone].sort((a, b) => b.id - a.id); this.jgone = null; ls.set("journal", this.journal); },
  jcsv() { save("decision-journal.csv", "\ufeff" + [["Date", "Buy or sell", "Symbol", "Fund", "Rating", "Reason", "What would prove it wrong", "Against the Nifty 500, after costs", "What I learned"], ...this.journal.map(e => [e.on, e.side, e.symbol, e.fund, e.rating, e.why, e.wrong, this.jout(e)?.net ?? "", e.learned || ""])].map(r => r.map(x => cell(String(x ?? ""))).join(",")).join("\r\n"), "text/csv"); },
  get jsum() { const r = this.journal.map(e => this.jout(e)?.net).filter(v => v != null); return r.length ? {n: r.length, ok: r.filter(v => v > 0).length, mid: [...r].sort((a, b) => a - b)[Math.floor(r.length / 2)]} : null; },

  // ---------- one file per share ----------
  get fv() { const s = PART[this.sub] || this.sub; return ["proof", "quant", "assume", "screener", "chart", "numbers", "books", "owners", "factors", "papers"].includes(s) ? s : "why"; },
  fileGo(i, v) { this.to("file", i, v || (this.fv === "why" ? "" : this.fv)); },
  loadFile() {
    const isin = this.arg, v = this.fv; this.recentf = [isin, ...this.recentf.filter(x => x !== isin)].slice(0, 10); ls.set("files", this.recentf);
    this.pull("tech", "tech", {isin}); if (v === "factors") this.pull("fac", "factors", {isin}); if (v === "owners" || v === "papers") this.pull("bro", "brokers", {isin});
    if (this.dk.key !== "me" || this.bp) this.pull("fund", "fund", this.fp);
  },
  qbar(r, all) {                             // one line a way: its average falling quarter to the left of zero, its average rising one to the right
    const m = Math.max(...all.flatMap(x => [Math.abs(x.down || 0), Math.abs(x.up || 0)])) || 1, w = v => Math.abs(v || 0) / m * 100, s = v => v == null ? "–" : this.pc1(v), neg = (r.up ?? 0) < 0, pos = (r.down ?? 0) > 0;
    return `<span class="qb"><b class="${pos ? "pos" : "neg"}">${s(r.down)}</b><i><u class="${pos ? "g" : ""}" style="width:${w(r.down)}%"></u></i><i class="r"><u class="${neg ? "" : "g"}" style="width:${w(r.up)}%"></u></i><b class="${neg ? "neg" : "pos"}">${s(r.up)}</b></span>`; },
  get band1() { return [this.dk?.key === "me" ? "" : this.dkhouse?.name, ...this.pills1].filter(Boolean); },
  get pills1() { const f = this.pg.fund; if (!f) return []; const w = this.who1(f); return [f.held && f.house && this.dk.key !== "me" ? "Benchmark: " + f.bench : f.bench, w.length < 90 ? w : (f.who || []).length + " managers", f.typed ? "Your own list, " + f.typed : f.month ? "Portfolio of " + f.month : ""].filter(Boolean); },
  openTrd() { this.trd = true; kit.ls.set("trd", true); },
  all1(r) { return r?.all ?? r?.w ?? 0; },      // a weight in the whole fund, as the fund house prints it; w is of the listed shares alone
  get mine1() { return this.pg.fund?.rows?.find(r => r.isin === this.arg) || null; },
  get candle() {
    const t = this.pg.tech; if (!t?.chart) return null;
    const l = !this.tlv ? [] : [...t.support.slice(0, 2).map(s => ({price: s.price, tone: "good", name: `Floor, held ${s.times} times`, tip: `Buyers stepped in here ${s.times} times, last on ${s.last}`})), ...t.resist.slice(0, 2).map(s => ({price: s.price, tone: "bad", name: `Ceiling, stopped it ${s.times} times`, tip: `Sellers stepped in here ${s.times} times, last on ${s.last}`}))];
    if (this.tlv && t.wrong?.price) l.push({price: t.wrong.price, tone: "info", name: "The rise is broken below this", tip: `${Math.abs(t.wrong.far)}% below today's price`});
    return {chart: t.chart, n: {"3m": 63, "6m": 126, "1y": 250, "2y": 520}[this.tspan], ma: this.tma, pane: this.tpane, levels: l};
  },
  target(c) { const a = Math.min(c.low, c.price), b = Math.max(c.high, c.price), x = v => (v - a) / (b - a || 1) * 100; return `<i style="left:${x(c.low)}%;width:${x(c.high) - x(c.low)}%"></i><b style="left:${x(c.mean)}%"></b><em style="left:${x(c.price)}%"></em>`; },
  inr, ev1: e => /^(Filed|Reported)/.test(e) || /filing/i.test(e) ? "good" : /measured/i.test(e) ? "info" : "",
});
}
