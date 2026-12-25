/* Two things a fund manager opens every day.
   1. The three statements of a company: as filed, or ten years of them, in rupees, as a share, or as a change; what brokers assume next stands beside
      them in tinted columns, always labelled an estimate. The what-if works on the reader's own numbers and never leaves the page.
   2. The fund's own market map: holdings sized by weight, or bets sized by their distance from the benchmark. */
"use strict";
{
const {ls, save} = kit, sg = v => v > 0 ? "+" : v < 0 ? "−" : "", cr = v => Math.round(v).toLocaleString("en-IN");
const BASE = {pl: ["Sales", "Revenue", "Total income"], bs: ["Total assets"]}, NAME = {pl: "Profit and loss", bs: "Balance sheet", cf: "Cash flow"};
const back = (cols, i) => { const [m, y] = cols[i].name.split(" "); return cols.findIndex(c => c.name === `${m} ${y - 1}` && c.sub === cols[i].sub); };      // the same period one year before, or nothing
const HX = new WeakMap(), byIsin = rows => { const k = Alpine.raw(rows); if (!HX.has(k)) HX.set(k, new Map(k.map(r => [r.isin, r]))); return HX.get(k); };

window.booksPart = get => ({
  // ---------- statements ----------
  stm: {s: "pl", p: "y", v: "v", ...ls.get("bookview", {})}, wi: {}, _wi: "",
  setBk(o) { this.stm = {...this.stm, ...o}; ls.set("bookview", this.stm); },
  get bkP() { const f = this.pg.books?.filed; return [...(f ? [["y", "Yearly"], ["q", this.stm.s === "pl" ? "Quarterly" : "Half-yearly"]] : []), ...(this.pg.books?.long?.[this.stm.s]?.rows.length ? [["t", "Ten years"]] : [])]; },
  get bkp() { return this.bkP.some(k => k[0] === this.stm.p) ? this.stm.p : this.bkP[0]?.[0] || "y"; },
  get bkV() { return [["v", "₹ crore"], ...(this.bkB ? [["p", this.stm.s === "bs" ? "% of assets" : "% of sales"]] : []), ["c", "Change, %"]]; },
  get bkv() { return this.bkV.some(k => k[0] === this.stm.v) ? this.stm.v : "v"; },
  get bkB() {                                // what 100% is: total assets, or the sales of the same period; null when the company files neither
    const {s} = this.stm, p = this.bkp, T = this.pg.books && this.bkRaw(s, p), S = s === "bs" ? "bs" : "pl", P = this.pg.books && this.bkRaw(S, p); if (!T?.cols.length || !P?.cols.length) return null;
    const b = BASE[S].map(n => P.rows.find(r => r.name === n && r.v.some(Boolean))).find(Boolean), v = b && T.cols.map(c => { const j = P.cols.findIndex(k => k.name === c.name && (p === "t" || k.sub === c.sub)); return j < 0 ? null : b.v[j]; }); return v?.some(Boolean) ? v : null;
  },
  bkRaw(s, p) { const B = this.pg.books; return p === "t" ? B.long[s] : B.filed?.[s][p]; },
  get bkT() {
    const B = this.pg.books; if (!B) return null; const {s} = this.stm, v = this.bkv, p = this.bkp, T = this.bkRaw(s, p); if (!T?.cols.length) return {cols: [], rows: []};
    let cols = T.cols, rows = T.rows; const A = B.ahead;
    if (s === "pl" && p !== "q" && A?.same && A.rows.length) {                 // the brokers' columns go on the end, for the three lines they estimate
      const add = {Sales: "sales", "Net profit": "profit", "Profit a share, ₹": "eps"};
      cols = [...cols, ...A.rows.map(r => ({name: r.name, sub: "", est: true}))]; rows = rows.map(r => ({...r, v: r.k === "h" ? [] : [...r.v, ...A.rows.map(e => add[r.name] ? e[add[r.name]] : null)]}));
    }
    if (v === "v") return {cols, rows};
    if (v === "c") return {cols, rows: rows.map(r => ({...r, v: r.v.map((x, i) => { const j = back(cols.map(c => c.est ? {...c, sub: T.cols.at(-1).sub} : c), i), b = r.v[j]; return j < 0 || x == null || !(b > 0) || x < 0 ? null : 100 * (x / b - 1); })}))};
    const base = this.bkB, at = i => cols[i].est ? A.rows[i - T.cols.length].sales : base[i];
    return {cols, rows: rows.map(r => ({...r, v: r.k === "n" || r.k === "p" ? r.v.map(() => null) : r.v.map((x, i) => x == null || !at(i) ? null : 100 * x / at(i))}))};
  },
  bkn(r, v) { if (v == null) return r.k === "h" ? "" : "–"; if (this.bkv === "c") return sg(Math.round(v)) + cr(Math.abs(v)) + "%"; if (this.bkv === "p") return v.toFixed(1).replace("-", "−") + "%"; return (r.k === "n" ? v.toFixed(Math.abs(v) < 100 ? 2 : 1) : r.k === "p" ? cr(v) + "%" : Math.abs(v) < 10 && v % 1 ? v.toFixed(1) : cr(v)).replace("-", "−").replace(/^−0(\.0)?$/, "0"); },
  bkScroll(el) { const c = [...el.querySelectorAll("thead th")], e = c.findIndex(x => x.classList.contains("es")); el.scrollLeft = e > 1 ? c[e - 1].offsetLeft - c[0].offsetWidth : 1e5; },      // the newest filed column first in view, estimates to its right
  get bksrc() { const B = this.pg.books; return !B ? "" : this.bkp === "t" ? `Screener's tables, restated, ${B.long.basis}${B.long.on ? ", read " + B.long.on : ""}` : `Filed with the exchange, ${B.filed.basis === "consolidated" ? "group accounts" : "the company alone"}. Press a date for the filing`; },
  get bkadd() { const f = this.pg.books?.filed; return !f ? "" : f.nbad ? `We added up every statement: ${f.good} sums agree and ${f.nbad} do not, in the company's own filing. They are listed under How to read this page.` : `We added up every statement and all ${f.good} sums agree.`; },
  async saveBooks() {
    const B = this.pg.books, S = [], sheet = (name, T, unit) => T?.cols.length && S.push({name, rows: [[unit, ...T.cols.map(c => c.name)], ...(T.cols.some(c => c.on) ? [["Filed on", ...T.cols.map(c => c.on || "")]] : []), ...T.rows.map(r => [r.name, ...(r.k === "h" ? [] : r.v)])]});
    for (const s of ["pl", "bs", "cf"]) { if (B.filed) { sheet(`${NAME[s]}, yearly`, B.filed[s].y, "₹ crore, as filed"); sheet(`${NAME[s]}, ${s === "pl" ? "quarters" : "half-years"}`, B.filed[s].q, "₹ crore, as filed"); } }
    for (const s of ["pl", "bs", "cf"]) sheet(`${NAME[s]}, ten years`, B.long?.[s], "₹ crore, Screener, restated");
    const A = B.ahead; if (A?.rows?.length) S.push({name: "Broker estimates", rows: [["Broker estimate, assumed. Yahoo average, " + A.on, ...A.rows.map(r => r.name)], ["Sales, ₹ crore", ...A.rows.map(r => r.sales)], ["Net profit, ₹ crore (profit a share times today's shares)", ...A.rows.map(r => r.profit)], ["Profit a share, ₹", ...A.rows.map(r => r.eps)], ["Lowest guess, ₹", ...A.rows.map(r => r.low)], ["Highest guess, ₹", ...A.rows.map(r => r.high)], ["Analysts", ...A.rows.map(r => r.n)], [], ["Broker", "Target, ₹", "Date", "Read in"], ...A.brokers.map(b => [b.broker, b.target, b.on, b.url])]});
    if (B.filed) S.push({name: "Sources", rows: [["Period", "Filed on", "Filing"], ...B.filed.pl.q.cols.concat(B.filed.pl.y.cols).map(c => [`${c.name}, ${c.sub}`, c.on, c.url])]});
    const b = await term.workbook(S); save(`${B.symbol.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-statements.xlsx`, b, b.type); this.say(`Saved with ${S.length} sheets.`);
  },
  get wif() {                                // the reader's own case, started from the brokers' averages
    const A = this.pg.books?.ahead, z = A?.rows?.at(-1), b = A?.base; if (!A?.same || !z?.sales || !(z.keep > 0) || !(z.pe > 0) || !(b.sales > 0) || !A.shares) return null;
    const n = A.rows.length, g0 = 100 * ((z.sales / b.sales) ** (1 / n) - 1), pe = A.target?.pe || z.pe, start = {g: Math.round(g0), m: Math.round(z.keep * 10) / 10, pe: Math.round(pe)}, id = this.pg.books.isin;
    if (this._wi !== id) queueMicrotask(() => { this._wi = id; this.wi = {...start}; });
    const w = this._wi === id ? this.wi : start, value = b.sales * (1 + w.g / 100) ** n * w.m / 100 / A.shares * w.pe, top = v => Math.max(10, Math.ceil(v * 2 / 10) * 10), gap = 100 * (value / A.price - 1), was = b.profit != null ? 100 * b.profit / b.sales : null;
    const yrs = Math.max(.25, (new Date(z.name.replace(" ", " 28, ")) - Date.now()) / 31557600000);
    return {start, value, gap, when: z.name, pa: 100 * ((value / A.price) ** (1 / yrs) - 1), keys: [
      {k: "g", name: "Sales grow each year by", lo: -20, hi: Math.max(40, top(start.g)), step: 1, say: v => `${v ?? start.g}%`, was: `Brokers assume ${start.g}% a year`},
      {k: "m", name: "Kept as profit from ₹100 of sales", lo: 0, hi: top(start.m), step: .5, say: v => `₹${v ?? start.m}`, was: `Brokers assume ₹${start.m}${was == null ? "" : `. It kept ₹${was.toFixed(1)} in ${b.name}`}`},
      {k: "pe", name: "What buyers pay for ₹1 of profit", lo: 1, hi: top(start.pe), step: 1, say: v => `₹${v ?? start.pe}`, was: `The average target assumes ₹${start.pe}. Today's price is ₹${z.pe} on the same profit`}]};
  },

  // ---------- the fund's own map ----------
  fmv: ls.get("fundmap", "hold"), mapw: ls.get("whosemap", "all"),
  setFmv(v) { this.fmv = v; ls.set("fundmap", v); }, setMapw(v) { this.mapw = v; ls.set("whosemap", v); if (v === "fund" && !this.pg.fund) this.pull("fund", "fund", this.fp); },
  get fmhold() {
    const f = this.pg.fund, k = this.hk; if (!f?.held || !this.ht) return null; const H = byIsin(this.ht.rows), say = v => v == null ? "no daily price on file" : `${sg(v)}${Math.abs(v).toFixed(2)}% over ${this.hname[k]}`;
    return {k, max: this.hmax[k], rows: f.rows.filter(r => r.w > 0).map(r => { const c = H.get(r.isin)?.[k] ?? null; return {isin: r.isin || "", symbol: r.symbol, name: r.name, sector: r.sector || "Other", area: r.w, wt: r.w, [k]: c, tip: `${r.name}: ${say(c)}. ${r.w.toFixed(2)}% of the fund, ${r.b ? r.b.toFixed(2) + "% of the benchmark" : "not in the benchmark"}`}; })};
  },
  get fmview() {
    if (this.fmv === "hold") return this.fmhold; const f = this.pg.fund; if (!f?.held) return null;
    const R = f.rows.filter(r => Math.abs(r.a) >= .05), big = R.map(r => Math.abs(r.add || 0)).sort((a, b) => b - a);
    return {k: "add", sum: true, max: Math.max(.04, big[Math.min(3, big.length - 1)] || 0), rows: R.map(r => ({isin: r.isin || "", symbol: r.symbol, name: r.name, sector: r.sector || "Other", area: Math.abs(r.a), add: r.add, low: r.a < 0, tip: `${r.name}: you hold ${r.w.toFixed(2)}%, the benchmark ${(r.b || 0).toFixed(2)}%. ${r.add == null ? "No price to score it" : `That ${r.add >= 0 ? "added" : "cost"} ${Math.abs(r.add).toFixed(2)} points`}`}))};
  },
  get fmsay() {
    const f = this.pg.fund; if (!f?.held) return ""; const names = l => l.map(r => r.symbol).join(", ");
    if (this.fmv === "gap") { const S = f.rows.filter(r => r.add).sort((a, b) => b.add - a.add), up = S.slice(0, 3).filter(r => r.add > 0), dn = S.slice(-3).filter(r => r.add < 0).reverse(); return f.now ? `${Math.abs(f.now.gap)} points ${f.now.gap >= 0 ? "ahead of" : "behind"} the benchmark since ${f.now.from}, if nothing was traded.${up.length ? ` Helped most: ${names(up)}.` : ""}${dn.length ? ` Hurt most: ${names(dn)}.` : ""}` : ""; }
    if (!this.ht) return "Reading the day's prices."; const k = this.hk, H = byIsin(this.ht.rows), at = r => H.get(r.isin)?.[k], M = w => { let s = 0, t = 0; for (const r of f.rows) { const c = at(r); if (r[w] > 0 && c != null) { s += r[w] * c; t += r[w]; } } return t ? s / t : 0; };
    const L = f.rows.filter(r => r.w > 0 && at(r) != null).map(r => ({symbol: r.symbol, v: r.w * at(r)})).sort((a, b) => b.v - a.v), me = M("w"), it = M("b"), day = new Date(this.ht.asof).toLocaleDateString("en-GB", {day: "numeric", month: "short"});
    return `Your shares ${me >= 0 ? "rose" : "fell"} ${Math.abs(me).toFixed(1)}% over ${this.hname[k]} to ${day}, the benchmark ${it >= 0 ? "rose" : "fell"} ${Math.abs(it).toFixed(1)}%.${L[0]?.v > 0 ? ` Lifted by ${names(L.slice(0, 2).filter(r => r.v > 0))}` : ""}${L.at(-1)?.v < 0 ? `${L[0]?.v > 0 ? "," : " Held"} held back by ${names(L.slice(-2).filter(r => r.v < 0).reverse())}`.replace("Held held", "Held") : ""}.`;
  },
  get fmkey() { const f = this.pg.fund; return this.fmv === "hold" ? `Size: weight in the ${f?.month || "last"} portfolio. Colour: price move. Grey: hardly moved, or no daily price on file. Uses today's known weights for every span, so a year's figure is not the fund's return.` : "Size: distance from the benchmark. Green helped, red hurt. Dashed: you hold less than the benchmark, or none."; }
});
}
