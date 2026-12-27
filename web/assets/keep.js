/* Keeps what you type for good. Holdings, draft portfolios, journal, screens, saved views and follows are written to this browser first and then to the
   store (dashboard/ledger.py): a private file store online for the clients' app, a folder on this PC for the owner's desk. The page says "saved" only after
   the store has confirmed. Until then the save waits in this browser and is tried again, also after the page was closed. */
"use strict";
{
const {ls, save, cell} = kit, BOX = "keeping", KEYS = {books: "books", follow: "follow", journal: "journal", screens: "scs", ideaViews: "idv", votes: "votes", checks: "checks", desk: "dk", tries: "tries", folds: "folds"}, SLOW = {desk: 1, folds: 1};      // SLOW: clicked often, so saved once it has been left alone for a while
const NAMES = {books: "Draft portfolios", follow: "Funds and managers you follow", journal: "Trade journal", screens: "Saved screens", ideaViews: "Saved views of the ideas list", votes: "How you voted, and why", checks: "Findings you checked", desk: "The fund you look at", tries: "Weights you are trying out", folds: "Blocks you keep open"};
const sorted = v => Array.isArray(v) ? v.map(sorted) : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map(k => [k, sorted(v[k])])) : v;
const sum = v => { let a = 5381, b = 52711; for (const c of JSON.stringify(sorted(v)) ?? "") { const k = c.codePointAt(0); a = Math.imul(a, 33) ^ k; b = Math.imul(b, 31) + k | 0; } return (a >>> 0).toString(36) + (b >>> 0).toString(36); };
const none = v => v == null || (Array.isArray(v) ? !v.length : typeof v === "object" && !Object.keys(v).length);
const fresh = () => crypto.randomUUID ? crypto.randomUUID() : ([1e7] + -1e3 + -4e3 + -8e3 + -1e11).replace(/[018]/g, c => (c ^ crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> c / 4).toString(16));
let heard = () => {};
const put = ls.set.bind(ls); ls.set = (k, v) => { put(k, v); if (k === "updates" || k in KEYS) heard(); };          // every part of the page stores through here

window.keepPart = () => ({
  kp: {on: null, who: "", role: "", where: "", n: 0, total: null, copied: {}, people: [], docs: {}}, kc: "", ke: "", kbusy: false, kt: 0, kin: false, khist: null, kdoc: "", kfor: "", ksync: "", folds: ls.get("folds", {}),
  kb: {pass: "", known: {}, out: [], ...ls.get(BOX, {})},
  kwrite() { put(BOX, this.kb); },
  async kask(what, body = {}) {
    const r = await fetch("/api/ledger/" + what, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({...body, pass: this.kb.pass})}), j = await r.json().catch(() => ({}));
    if (j.on && !j.who && r.ok) { this.kp = {...this.kp, on: true, who: ""}; const e = new Error(j.say || "Type your saving code."); e.code = 401; throw e; }
    if (!r.ok) { const e = new Error(j.error || "The store did not answer."); e.code = r.status; throw e; }
    return j;
  },
  startKeep() {
    heard = () => { clearTimeout(this._kl); this._kl = setTimeout(() => this.klook(), 1500); };
    this.kload(); setInterval(() => { if (!document.hidden && this.kp.on !== false) this.kb.out.length ? this.ksend() : this.kload(); }, 60000);
    addEventListener("online", () => this.ksend()); addEventListener("pagehide", () => this.klook(true)); document.addEventListener("visibilitychange", () => document.hidden && this.klook());
  },

  /* what this browser holds now, one entry for each thing that is saved */
  kmap() { return {...Object.fromEntries(Object.entries(this.ups).filter(([k]) => k.startsWith("s-")).map(([k, u]) => ["holdings/" + k, {w: u.w, on: u.on, crore: u.crore || 0, base: u.base || ""}])), ...Object.fromEntries(Object.entries(KEYS).map(([d, k]) => [d, this[k]]))}; },
  kname(d) { return NAMES[d] || "Holdings: " + (this.dks?.schemes.find(s => "holdings/" + s.key === d)?.name || (d === "holdings/" + this.dk?.key ? this.dk.name : d.slice(11).replaceAll("-", " "))); },
  kapply(d, p) {                               // take a version from the store into this browser
    if (d.startsWith("holdings/")) { const k = d.slice(9), m = {...this.ups}; if (p) m[k] = {...p, old: m[k]?.old || []}; else delete m[k]; this.ups = m; put("updates", m); if (k === this.dk?.key) { this.upgone = null; this.upSave(); } return; }
    if (d === "desk") { if (p?.key && p.key !== this.dk?.key) { this.dk = p; put("desk", p); this.shk = ""; this.reopen(); this.loadAlerts(); } return; }
    const k = KEYS[d]; this[k] = p ?? (Array.isArray(this[k]) ? [] : {}); put(d, this[k]);
    if (d === "tries") this.loadTry();
    if (d === "folds" || d === "checks" || d === "votes") dispatchEvent(new Event("insredraw"));
    if (d === "books") { if (!this.books[this.bn]) this.bn = Object.keys(this.books)[0] || ""; put("book", this.bn); this.loadBook(); }
  },
  kqueue(d, action, payload, parent, reason = "") { this.kb.out.push({id: fresh(), doc: d, action, payload: payload == null ? null : JSON.parse(JSON.stringify(payload)), parent: parent || "", reason, sum: sum(payload)}); },
  klook(leaving) {                             // anything typed since the last look goes into the queue
    if (!this.kin) return;
    const m = this.kmap(), {known, out} = this.kb;
    for (const d of new Set([...Object.keys(m), ...Object.keys(known)])) {
      if (d === "desk" && !m[d]?.key) continue;
      if (SLOW[d] && !leaving) { const s = sum(m[d]), z = (this._ks ||= {}); if (z[d]?.s !== s) z[d] = {s, at: Date.now()}; if (s !== known[d]?.sum && Date.now() - z[d].at < 12000) { clearTimeout(this._kd); this._kd = setTimeout(() => this.klook(), 12500); continue; } }
      const v = none(m[d]) ? null : m[d], last = out.filter(o => o.doc === d && o.action !== "aside").pop(), was = last ? last.sum : known[d]?.sum ?? sum(null); if (sum(v) === was) continue;
      if (last && !last.tried) { if (v) Object.assign(last, {payload: JSON.parse(JSON.stringify(v)), action: "save", sum: sum(v)}); else Object.assign(last, {payload: null, action: "delete", sum: sum(null)}); }      // not sent yet: one version is enough
      else this.kqueue(d, v ? "save" : "delete", v, last?.id || known[d]?.id, v ? this._kwhy?.[d] || "" : d.startsWith("holdings/") ? "Went back to the published portfolio" : "Removed on the page");
    }
    this._kwhy = null; this.kwrite(); if (!leaving) this.ksend();
  },
  async ksend() {                              // one after another, oldest first; a save leaves the queue only when the store has it
    if (this.kbusy || !this.kin || !this.kb.out.length) return; this.kbusy = true; clearTimeout(this._kr); let again = 0;
    try { while (this.kb.out.length) {
      const o = this.kb.out[0]; o.tried = true; this.kwrite();
      try { const r = await this.kask("save", o); this.kb.known[o.doc] = o.action === "aside" ? this.kb.known[o.doc] : {id: r.id, sum: o.sum, at: r.at}; this.kp.where = r.where; this.kp.n++; if (this.kp.total != null) this.kp.total++; this.kb.out.shift(); this.kt = 0; this.ke = ""; }
      catch (e) {
        if (e.code === 400) { this.ke = `${this.kname(o.doc)} could not be saved: ${e.message} It stays in this browser.`; this.kb.known[o.doc] = {...(this.kb.known[o.doc] || {}), sum: o.sum, no: true}; this.kb.out.shift(); continue; }
        this.ke = e.code === 401 ? "" : e.message; again = e.code === 401 ? 0 : Math.min(120, 10 * 2 ** this.kt++); break;
      } finally { this.kwrite(); } } }
    finally { this.kbusy = false; }
    if (again) this._kr = setTimeout(() => this.ksend(), again * 1000); else if (!this.kb.out.length && this.khist) this.khistory(this.kdoc);
  },
  async kload() {                              // at the start, every minute, and after signing in: what does the store have that this browser does not?
    if (this.kbusy) return; let r;
    try { r = await this.kask("saved"); } catch (e) { if (e.code !== 401) this.ke = e.message; else this.kin = false; return; }
    if (!r.on) { this.kp.on = false; this.kp.gate = r.gate || ""; return; }
    if (this.kbusy) return;                                                    // a save started while we asked: its answer is newer than this one
    const {docs, ...rest} = r, first = !this.kin; this.kp = {...this.kp, ...rest, docs}; document.documentElement.dataset.role = r.role || ""; this.ke = ""; const m = this.kmap(), took = [];
    for (const [d, x] of Object.entries(docs)) {
      const k = this.kb.known[d], v = none(m[d]) ? null : m[d], theirs = x.deleted ? null : x.payload, mine = this.kb.out.some(o => o.doc === d) || sum(v) !== (k?.sum ?? sum(null));
      if (k?.id === x.id || k?.no) continue;                                   // 'no': the store refused what is typed here; it stays until it is put right
      if (sum(v) === sum(theirs)) { this.kb.known[d] = {id: x.id, sum: sum(theirs), at: x.at}; continue; }
      if (mine && k) continue;                                                 // changed here and elsewhere: the change made here goes on top, the other stays in the earlier versions
      if (mine && v && !SLOW[d]) this.kqueue(d, "aside", v, "", "Was in a browser that had not saved online before");
      this.kb.known[d] = {id: x.id, sum: sum(theirs), at: x.at}; this.kapply(d, theirs); took.push(d);
    }
    this.kin = true; this.kwrite(); if (took.length) this.say(first ? "Your saved lists are here." : "A list changed on another device. This page now shows it."); this.klook();
  },
  async kjoin() { const code = this.kc.trim(); if (!code) return; this.ke = ""; try { const r = await fetch("/api/ledger/join", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({code})}).then(r => r.json()); if (!r.pass) { this.ke = r.say || "That code is not right."; return; } this.kb.pass = r.pass; this.kc = ""; this.kwrite(); await this.kload(); } catch { this.ke = "The app did not answer. Try again in a moment."; } },
  kout() { this.klook(true); const t = Date.now(), go = () => this.kb.out.length && this.kp.on && this.kp.who && Date.now() - t < 6000 ? (this.ksend(), setTimeout(go, 400)) : window.deskOut(!!(this.kp.on && this.kp.who) && !this.kb.out.length); go(); },
  kleave() { this.kb = {pass: "", known: {}, out: []}; this.kwrite(); this.kin = false; this.kp = {...this.kp, who: "", docs: {}}; this.khist = null; this.say("New changes now stay in this browser only. What was saved stays saved."); },

  get kwait() { return this.kb.out.length; },
  get kstate() {                               // [tone, short words] for the line at the foot of every page
    if (this.kp.on === null) return ["", this.ke ? "Saving: no answer yet" : "Checking the store"];
    if (!this.kp.on || !this.kp.who) return ["", (this.kp.gate ? `Signed in as ${this.kp.gate}. ` : "") + "Lists stay in this browser"];
    if (this.kwait) return this.ke ? ["bad", `${this.kwait} not saved yet, trying again`] : ["", "Saving"];
    const t = this.klast, me = this.kp.gate ? `Signed in as ${this.kp.gate}. ` : ""; return ["good", me + (t ? "Saved " + this.kwhen(t.at) : "Nothing to save yet")];
  },
  get klast() { const a = Object.entries(this.kb.known).filter(([, k]) => k?.at).map(([doc, k]) => ({doc, ...k})); return a.sort((x, y) => x.at < y.at ? 1 : -1)[0] || null; },
  kwhen(t) { const d = new Date(t), z = {timeZone: "Asia/Kolkata"}; return (d.toDateString() === new Date().toDateString() ? "" : d.toLocaleDateString("en-GB", {day: "numeric", month: "short", ...z}) + ", ") + d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit", second: "2-digit", ...z}); },
  get ksay() {
    const t = this.klast, c = this.kp.copied || {}; if (this.kwait) return `${this.kwait} ${this.kwait === 1 ? "change is" : "changes are"} waiting in this browser. ${this.ke || "Sending now."}`;
    return t ? `${this.kname(t.doc)} was saved to ${this.kp.where} at ${this.kwhen(t.at)}. Receipt ${t.id.slice(0, 8)}. ` + (c.upto && c.upto >= new Date(t.at).toISOString().slice(0, 19) ? `Second copy ${this.k2}: ${this.kwhen(c.at)}.` : `The second copy ${this.k2} follows within 15 minutes${this.kp.where === "this PC" ? "" : " while that computer is on"}.`) : "Nothing has been typed yet. Every change you make is saved by itself.";
  },
  get k2() { return this.kp.where === "this PC" ? "in the private online store" : "on the desk owner's computer"; },
  get kdocs() { const a = Object.keys(this.kp.docs), h = "holdings/" + (this.dk?.key || ""); return [...new Set([...(h.startsWith("holdings/s-") ? [h] : []), ...a])].map(d => [d, this.kname(d)]); },
  async khistory(d, who) { this.kdoc = d; if (who !== undefined) this.kfor = who; if (!this.kin || !d) return; try { this.khist = (await this.kask("history", {doc: d, ...(this.kfor ? {owner: this.kfor} : {})})).rows; } catch (e) { this.khist ||= []; this.ke = e.message; } },
  kdiff(i) {                                   // what a version changed against the one before it
    const r = this.khist[i], b = this.khist.slice(i + 1).find(x => x.action !== "aside"); if (r.action === "delete") return r.reason || "Removed"; if (r.action === "aside") return "Kept aside: " + (r.reason || "changed on two devices");
    if (!this.kdoc.startsWith("holdings/")) { const n = v => Array.isArray(v) ? v.length : Object.keys(v || {}).length; return `${n(r.payload)} ${n(r.payload) === 1 ? "entry" : "entries"}` + (b?.payload ? `, ${n(b.payload)} before` : ""); }
    const w = r.payload.w, o = b?.payload?.w || {}, nm = x => this.shl.find(s => s.isin === x)?.symbol || x, c = [...new Set([...Object.keys(w), ...Object.keys(o)])].filter(x => (w[x] || 0) !== (o[x] || 0)); if (!b?.payload) return `First list, ${Object.keys(w).length} companies`;
    return (r.reason ? r.reason + ". " : "") + (c.length ? c.slice(0, 4).map(x => `${nm(x)} ${o[x] || 0}% to ${w[x] || 0}%`).join(", ") + (c.length > 4 ? ` and ${c.length - 4} more` : "") : "Same weights");
  },
  kuse(i) { const r = this.khist[i]; this.klook(true); this.kapply(this.kdoc, r.payload); this._kwhy = {[this.kdoc]: `Back to the version of ${this.kwhen(r.at_ist)}`}; this.klook(); this.say("That version is in use again. The one before it is kept."); },
  async kall(csv) {
    let j; try { j = await this.kask("all"); } catch (e) { return this.say(e.message); }
    const name = "saved_lists_" + new Date(Date.now() + 198e5).toISOString().slice(0, 10); if (!csv) return save(name + ".json", JSON.stringify(j, null, 1), "application/json");
    await this.loadShares(); const sh = new Map(this.shl.map(s => [s.isin, s])), H = ["Receipt", "Saved at", "By", "Belongs to", "What", "Action", "Reason", "Version before", "ISIN", "Symbol", "Weight % of fund", "Check sum"], R = [];
    for (const e of j.events) { const b = [e.event_id, e.at_ist, e.actor, e.owner, this.kname(e.doc), e.action, e.reason, e.parent_event_id || ""]; const w = Object.entries(e.payload?.w || {}); if (e.doc.startsWith("holdings/") && w.length) for (const [i, x] of w) R.push([...b, i, sh.get(i)?.symbol || "", x, e.sha256]); else R.push([...b, "", "", "", e.sha256]); }
    save(name + ".csv", "\ufeff" + [H, ...R].map(r => r.map(x => cell(String(x))).join(",")).join("\r\n"), "text/csv");
  },
  async kcheck() { this.ksync = "Reading the store."; try { const r = await this.kask("check"); const {docs, ...rest} = r; this.kp = {...this.kp, ...rest, docs}; this.ksync = `${r.total ?? r.n} versions read back from ${r.where}, ${r.bad ? r.bad + " damaged" : "none damaged"}.`; } catch (e) { this.ksync = e.message; } },
  async know() { this.ksync = "Copying now."; try { const r = await this.kask("sync"); this.ksync = r.say; setTimeout(() => this.kcheck(), 20000); } catch (e) { this.ksync = e.message; } },
});
}
