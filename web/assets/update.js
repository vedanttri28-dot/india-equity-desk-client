/* Your own holdings. A fund manager trades every day while the published portfolio is a month end, so they can type the fund as it is now.
   From then on every question the pages ask carries that list ("p=all:size:day,..."), and risk, limits, hedges, alerts and checks follow it.
   The list lives in this browser only: the server works out the answer and keeps nothing. */
"use strict";
{
const {ls, save, cell} = kit, OLD = 20, MOST = 300;
const today = () => new Date(Date.now() + 198e5).toISOString().slice(0, 10), r2 = v => Math.round(v * 100) / 100;      // the day in India
const same = s => String(s).toUpperCase().replace(/&/g, " AND ").replace(/[^A-Z0-9]+/g, " ").replace(/\b(LTD|LIMITED|THE)\b/g, " ").replace(/\bCOMPANY\b/g, "CO").replace(/\bCORPORATION\b/g, "CORP").replace(/\s+/g, " ").trim();
const num = s => { const t = String(s).replace(/[,\s%₹]/g, ""); return /^\d+(\.\d+)?$|^\.\d+$/.test(t) ? +t : NaN; };

function cells(l) {                            // one line of a spreadsheet: tabs, semicolons, or commas with quotes
  if (l.includes("\t")) return l.split("\t").map(x => x.trim().replace(/^"|"$/g, ""));
  if (l.includes(";")) return l.split(";").map(x => x.trim());
  if (/,/.test(l)) return (l.match(/("([^"]|"")*"|[^,]*)(,|$)/g) || []).slice(0, -1).concat(l.endsWith(",") ? [""] : []).map(x => x.replace(/,$/, "").trim().replace(/^"|"$/g, "").replace(/""/g, '"'));
  const m = l.match(/^(.+?)\s+([\d.]+\s*%?)$/); return m ? [m[1].trim(), m[2]] : [l.trim()];
}
/* A pasted list -> weights by share. all = [[isin, symbol, name], ...]. Takes the column headed weight, % or NAV; without a heading the last number up to 100. Nothing is guessed: a line it cannot place is given back. */
function readList(text, all) {
  const by = new Map(), put = (k, i) => k && by.set(k, by.has(k) && by.get(k) !== i ? null : i), ids = new Set(all.map(s => s[0]));
  for (const [i, sym, name] of all) { put(same(sym), i); if (same(name) !== same(sym)) put(same(name), i); }
  let col = -1, pct = false; const got = {}, bad = [];
  for (const l of text.split(/\r?\n/).map(l => l.trim()).filter(l => /[^\s,;"]/.test(l))) {
    const c = cells(l), code = l.match(/\bIN[EF9][A-Z0-9]{9}\b/)?.[0], id = code ? (ids.has(code) ? code : null) : c.map(x => by.get(same(x))).find(Boolean);
    if (!id && !c.some(x => !isNaN(num(x)))) { const k = c.findIndex(x => /weight|%|\bnav\b|\baum\b|allocation/i.test(x)); if (k >= 0) col = k; continue; }      // a heading
    let v = col >= 0 ? num(c[col] ?? "") : NaN; if (col >= 0 && /%/.test(c[col] ?? "")) pct = true;
    if (col < 0) { const p = c.filter(x => /%/.test(x) && !isNaN(num(x))).pop(); if (p) pct = true; v = p ? num(p) : c.map(num).filter(x => x >= 0 && x <= 100).pop() ?? NaN; }
    if (id && v >= 0 && v <= 100) got[id] = (got[id] || 0) + v;
    else if (!/^\W*(sub ?|grand )?total\b|\bcash\b|treps|receivable|payable|reverse repo/i.test(l)) bad.push(l.replace(/\s+/g, " ").slice(0, 60));
  }
  const v = Object.values(got), sum = v.reduce((a, b) => a + b, 0), part = !pct && v.length >= 8 && v.every(x => x <= 1) && sum > .5 && sum <= 1.05;      // Excel keeps 4.5% as 0.045
  return {w: Object.fromEntries(Object.entries(got).map(([i, x]) => [i, r2(part ? x * 100 : x)])), bad};
}
window.readList = readList;

window.upPart = get => ({
  ups: ls.get("updates", {}), shl: [], upt: "", upbad: [], upgone: null, upq: "",
  get up() { return this.ups[this.dk?.key] || null; },
  whole: (w, u) => `all:${Math.min(9999999, Math.round(u.crore || 0))}:${u.on},` + Object.entries(w).filter(e => e[1] > 0).map(([i, x]) => `${i}:${r2(x)}`).join(","),
  async loadShares() { if (!this.shl.length) try { this.shl = (await get("shares")).map(([isin, symbol, name, sector]) => ({isin, symbol, name, sector})); } catch { this.say("The company list did not load. Try again in a moment."); } },
  openUp() { if (this.dk.key === "me") return this.to("book"); if (!this.dk.key.startsWith("s-")) return; this.loadShares(); return this.pull("pub", "fund", {key: this.dk.key}); },
  get upbase() {                               // the published list, in percent of the whole fund
    const p = this.pg.pub?.key === this.dk?.key ? this.pg.pub : null; if (!p?.held) return {};
    return Object.fromEntries(p.rows.filter(r => r.w > 0).map(r => [r.id, r2(r.w * (100 - (p.cash || 0)) / 100)]).filter(e => e[1] > 0));
  },
  get upw() { return this.up?.w || this.upbase; },
  get uprows() {                               // new names first, then the published order, so a row stays where it is while you type
    const b = this.upbase, w = this.upw, at = this._at?.n === this.shl.length ? this._at.m : (this._at = {n: this.shl.length, m: new Map(this.shl.map(s => [s.isin, s]))}).m, q = this.upq.trim().toLowerCase();
    return [...new Set([...Object.keys(w).filter(i => !(i in b)), ...Object.keys(b)])].map(i => ({id: i, ...(at.get(i) || {symbol: i, name: i, sector: ""}), was: b[i] || 0, w: w[i] || 0})).filter(r => !q || `${r.symbol} ${r.name} ${r.sector}`.toLowerCase().includes(q)).sort((x, y) => (x.was > 0) - (y.was > 0) || y.was - x.was);
  },
  get upsum() { return r2(Object.values(this.upw).reduce((a, b) => a + b, 0)); },
  get upnew() { const p = this.pg.pub; return this.up && p?.held && this.up.base && p.month !== this.up.base ? p.month : ""; },      // the fund house has published a newer month since
  upPut(w, step) {                             // every change goes through here; the list before it is kept when the day changes or a whole list is replaced
    if (!Object.values(w).some(x => x > 0)) return this.say("Leave at least one company in the list.");
    if (Object.keys(w).length > MOST) return this.say(`A list holds up to ${MOST} companies.`);
    const u = this.up, on = today(), old = u && (step || u.on !== on) ? [{on: u.on, w: u.w, crore: u.crore}, ...(u.old || [])].slice(0, OLD) : u?.old || [];
    this.ups = {...this.ups, [this.dk.key]: {w, on, crore: u?.crore ?? this.pg.pub?.size ?? 0, base: u?.base || this.pg.pub?.month || "", old}}; this.upSave();
  },
  upSave() {
    ls.set("updates", this.ups); clearTimeout(this._ut);
    this._ut = setTimeout(() => { const keep = this.pg.fund; this.pull("fund", "fund", this.fp); this.pg.fund ||= keep; this.loadAlerts(); this.prime(); }, 500);      // the last figures stay up until the new ones are in
  },
  setUp(i, v) { const w = {...this.upw}; v = r2(Math.max(0, Math.min(100, +v || 0))); if (v) w[i] = v; else delete w[i]; this.upPut(w); },
  addUp(i, name) { if (this.upw[i]) return this.say(`${name} is already in the list.`); this.setUp(i, 1); this.say(`${name} added at 1%. Change the weight as you like.`); },
  upCrore(v) { if (!this.up) this.upPut({...this.upbase}); if (this.up) { this.ups[this.dk.key].crore = Math.max(0, Math.min(9999999, +v || 0)); this.upSave(); } },
  async upRead(all) {                          // all: the paste is the whole fund; otherwise only the companies in it change
    await this.loadShares(); if (!this.shl.length) return; const {w, bad} = readList(this.upt, this.shl.map(s => [s.isin, s.symbol, s.name])), n = Object.keys(w).length, sum = Object.values(w).reduce((a, b) => a + b, 0);
    this.upbad = bad; if (!n) return this.say("No company and weight found. Paste one company on each line."); if (sum > 150) { this.upbad = [`the weights add to ${Math.round(sum)}%, so another column was read. Keep only the company and its weight`]; return; }
    const m = all ? Object.fromEntries(Object.entries(w).filter(e => e[1] > 0)) : {...this.upw}; if (!all) for (const [i, x] of Object.entries(w)) x > 0 ? m[i] = x : delete m[i];
    this.upPut(m, true); if (!bad.length) this.upt = ""; this.say(all ? `Your list now has ${n} companies.` : `${n} ${n === 1 ? "company" : "companies"} changed.`);
  },
  async upFile(e) { const f = e.target.files[0]; e.target.value = ""; if (!f) return; if (f.size > 2e6 || /\.xlsx?$/i.test(f.name)) return this.say("Open the file in Excel, copy the rows and paste them here."); this.upt = await f.text(); },
  upBack(k) { const o = this.up.old[k], u = this.up; this.ups = {...this.ups, [this.dk.key]: {...u, w: o.w, crore: o.crore, on: today(), old: [{on: u.on, w: u.w, crore: u.crore}, ...u.old.filter((x, i) => i !== k)].slice(0, OLD)}}; this.upSave(); this.say("That version is in use again."); },
  upDrop() { this.upgone = {key: this.dk.key, u: this.up}; const m = {...this.ups}; delete m[this.dk.key]; this.ups = m; this.upSave(); this.say("Every page uses the published portfolio again. Undo is on this page."); },
  upUndo() { this.ups = {...this.ups, [this.upgone.key]: this.upgone.u}; this.upgone = null; this.upSave(); },
  upKeep() { this.ups[this.dk.key].base = this.pg.pub.month; this.upSave(); },
  upCsv() { save(`${this.dk.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}_${today()}.csv`, "\ufeffISIN,Symbol,Company,Weight % of fund\r\n" + this.uprows.filter(r => r.w).map(r => [r.id, r.symbol, r.name, r.w].map(x => cell(String(x))).join(",")).join("\r\n"), "text/csv"); },
  get upcmp() {
    const a = this.pg.pub, b = this.pg.fund; if (!a?.held || !b?.held) return []; const u = (v, x) => v == null ? "Not known" : v + x, bad = f => f.rules.filter(r => r.ok === false).length;
    return [["Companies", a.n, b.n], ["Not in listed shares", u(a.cash, "%"), u(b.cash, "%")], ["Ten largest", this.p1(a.top10), this.p1(b.top10)], ["Differs from the benchmark", u(a.active, "%"), u(b.active, "%")], ["Likely to stray, points a year", u(a.te?.te, ""), u(b.te?.te, "")], ["Moves when the benchmark moves 1%", u(a.te?.beta, "%"), u(b.te?.beta, "%")], ["Limits broken", bad(a), bad(b)]];
  },
  tryKeep() {                                  // "Try changes" becomes the list every page uses
    const c = 1 - (this.pg.fund.cash || 0) / 100, w = {...this.upw}; if (!Object.keys(w).length) return this.say("The published list is still loading. Try again in a moment.");
    for (const [i, x] of Object.entries(this.tries0)) { const v = r2(x * c); if (v) w[i] = v; else delete w[i]; } this.upPut(w, true); this.clearTry(); this.say("Done. Every page now uses this list."); this.to("fund", "edit");
  },
});
}
