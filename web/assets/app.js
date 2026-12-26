/* The page: the research tabs (the desk tabs are in desk.js), the drawers and the search box. The detailed sections themselves are drawn by deep.js. */
{
const get = (n, p) => getJson(`/api/plain/${n}${p ? "?" + new URLSearchParams(p) : ""}`);
document.addEventListener("alpine:init", () => Alpine.data("app", () => Object.defineProperties({
  d: null, lost: false, span: "today", reg: false, all: false, view: null, vkind: "", fail: false, more: false, want: "",
  tab: "home", arg: "", toast: "", lay: null,
  drivers: [], dq: "", dr: null, dbusy: false, dfail: false, dm: "", dpt: "", das: "", dsec: "", allx: false, dn: 0,      // drivers tab
  sx: null, sspan: "today", sconf: "", sdir: "", ssort: "proj",                                                       // sectors tab
  kq: "", kset: "", kmax: 100, cmp: [],                                                                               // stocks tab
  m: null, mfail: false, ts: "", tc: "", tall: false, iall: false,                                                     // methodology tab
  mp: null, mlay: null, mway: 1, mbusy: false, mfl: false, mn: 0, sm: null, smq: "", smv: "stock", smn: 0, smx: null, cd: null, cdq: "", cdk: "", cdall: false, cn: 0, lt: null, ltq: "", ltl: "core", ltmax: 50, vfail: false,   // map, calls, long-term view
  ov: null, ovf: false, ovq: "", on: 0, ovs: "",                                                                        // overlap of paper picks
  past_q: JSON.parse(localStorage.getItem("searches") || "[]"),
  q: "", asof: "", list: [], found: null, busy: false, n: 0,
  init() {
    this.load();
    setInterval(() => document.hidden || this.load(), 60000);
    document.addEventListener("visibilitychange", () => document.hidden || this.load());
    this.startIns(); this.gdKeep(); this.route(); this.startTerm(); this.startOwn(); this.startKeep();
    setTimeout(() => this.loadDesks().then(() => this.loadAlerts()), 400); setInterval(() => document.hidden || this.loadAlerts(), 600000); if (this.bp) this.loadBook();
    get("overlap").then(r => { this.ovs = r.level === "High" ? r.short : ""; }).catch(() => {});
    addEventListener("resize", () => { this.view?.type === "flow" && this.draws(); this.drawMap(); });
  },
  async load() { try { this.d = await get("page"); this.lost = false; this.asof ||= this.d.day; } catch { this.lost = true; } },
  get feed() { return this.d.news.filter(n => (this.reg || !n.quiet) && (this.span === "week" || n.at.slice(0, 10) === this.d.day)); },
  pc: v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(Math.abs(v) >= 100 ? 0 : 2)}%`,
  fmt: v => v.toLocaleString("en-IN", {maximumFractionDigits: v < 1000 ? 2 : 0}),
  clock: t => new Date(t).toLocaleTimeString("en-IN", {hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata"}).toUpperCase(),
  dayf: t => t ? new Date(t.slice(0, 10) + "T00:00").toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"}) : "date not known",
  when(t) { return t.slice(0, 10) === this.d.day ? this.clock(t) : new Date(t).toLocaleDateString("en-GB", {weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Kolkata"}); },

  go(kind, id) { location.hash = `${kind}/${encodeURIComponent(id)}`; },
  to(tab, arg, sub) { location.hash = `/${tab}${arg ? "/" + encodeURIComponent(arg) : ""}${sub ? "/" + encodeURIComponent(sub) : ""}`; },
  async route() {
    const h = location.hash.slice(1), side = document.getElementById("side"); this.trk();
    if (!h || h.startsWith("/")) {            // a tab
      const [, t, a, b] = h.split("/"), was = this.tab + this.arg;
      this.tab = this.tabs.some(x => x[0] === t) ? t : "home"; this.arg = decodeURIComponent(a || ""); this.sub = decodeURIComponent(b || "");
      side.open && side.close(); closeD();
      document.title = `${this.tabs.find(x => x[0] === this.tab)[1]} · India Research Engine`;
      if (was !== this.tab + this.arg || this.tab === "home" && this.arg) scrollTo(0, 0);
      this.$nextTick(() => [".tabs .grp.on>.gl, .tabs .gh[aria-current]", ".subs [aria-current]"].forEach(q => { const e = document.querySelector(q), b = e?.closest(".tabs .wrap, .subs"); if (b) b.scrollLeft = e.offsetLeft - b.offsetLeft - (b.clientWidth - e.offsetWidth) / 2; }));
      return this.open();
    }
    const i = h.indexOf("/"), kind = h.slice(0, i), id = decodeURIComponent(h.slice(i + 1));
    if (!["stock", "sector", "ready", "flow", "test", "compare", "brief"].includes(kind) || !id) { side.open && side.close(); return; }
    const key = this.want = kind + id;
    this.view = null; this.vkind = kind; this.fail = false; this.more = false; this.lay = null;
    side.open || side.showModal(); side.scrollTop = 0;
    document.getElementById("side-h").focus();
    try {
      const v = await this["v_" + kind](id);
      if (this.want !== key) return;        // a newer drawer was opened while this one loaded
      this.view = {...v, type: kind};
      if (kind === "flow") this.$nextTick(() => this.draws());
    } catch { if (this.want === key) this.fail = true; }
  },
  async v_stock(isin) { const [v, fund] = await Promise.all([get("stock", {isin}), get("fundstock", {isin}).catch(() => null)]); return {...v, fund: fund?.found ? fund : null, sub: [v.symbol, v.sector, v.mcap].filter(Boolean).join(" · ")}; },
  async v_sector(key) { const v = await get("sector", {key}); return {...v, sub: `${v.count} companies we follow`}; },
  async v_ready() { return {...await get("graduation"), name: "Before real money", sub: "Checked every day"}; },
  async v_flow(id) { return {...await get("flow", {id}), name: "How this news could travel", sub: "News, driver, sectors, companies"}; },
  async v_test(id) {
    await this.loadMethod(); const t = this.m.tests.find(t => String(t.id ?? "search") === id), reg = t.id ? (await getJson("/api/test_registry")).find(r => r.test_id === t.id) : null;
    const j = s => { try { return JSON.stringify(JSON.parse(s), null, 2); } catch { return s; } };
    return {...t, name: t.what, sub: (t.id ? `Test #${t.id}, ` : "") + `declared ${t.declared}`, raw: reg ? `${reg.name}\n\n${j(reg.declaration)}\n\n${reg.result ? j(reg.result) : ""}` : "",
      rows: [["Status", t.status], ["Cases", t.n === null ? null : t.n.toLocaleString("en-IN")], ["Effect", t.effect], ["p", t.p], ["Corrected p", t.q], ["Data kept aside", t.holdout], ["Passed every gate", t.gates]]};
  },
  async v_compare(ids) {
    const two = await Promise.all(ids.split(",").slice(0, 2).map(i => get("stock", {isin: i}))), [a, b] = two;
    const yr = s => s.prices.length > 20 ? this.pc((s.prices.at(-1)[1] / s.prices[0][1] - 1) * 100) : "Not enough prices", l = x => x.length ? x.join("\n") : "None on file";
    const rows = [["Industry", s => s.sector], ["Market value", s => s.mcap || "Not known"], ["Price over a year", yr], ["List", s => s.card?.badge || (s.avoid ? "Avoid" : "None")], ["Confidence", s => s.card ? `${s.card.weight.band} (${s.card.weight.w})` : "Not scored"],
      ["Price against its industry", s => l(s.valuation)], ["What moves it", s => l(s.exposures.map(e => e.text))], ["Next date", s => s.events[0]?.text || "None known"], ["Findings on its calls", s => String(s.gaps.length)], ["Sector history", s => l(s.analogs.slice(0, 2))]];
    return {two, rows: rows.map(([k, f]) => [k, f(a), f(b)]), name: "Side by side", sub: `${a.symbol} and ${b.symbol}`};
  },
  closed() { this.want = ""; if (location.hash && !location.hash.startsWith("#/")) history.replaceState(null, "", this.tab === "home" ? location.pathname : `#/${this.tab}${this.arg ? "/" + encodeURIComponent(this.arg) : ""}${this.sub ? "/" + encodeURIComponent(this.sub) : ""}`); },
  open() {                                  // first visit to a tab loads what it needs
    const t = this.tab, a = this.arg;
    this.openDesk(t, a); this.openTerm(t, a); this.openPm(t, a).then(() => this.tab === t && this.openOwn(t, a));
    if (t === "drivers") this.openDrivers();
    if (t === "sectors") a === "matrix" ? deepLoad("mkt") : this.loadSectors();
    if (t === "stocks") { this.names(); if (a === "longterm") this.loadLong(); else if (a === "calls") this.loadCalls(); else if (a === "smart") this.loadSmart(); else if (a) { document.getElementById("company").innerHTML = "<p>Loading the record.</p>"; company(a).catch(e => document.getElementById("company").innerHTML = pending("Company record unavailable", e.message)); } }
    if (t === "news" && a === "all") deepLoad("live");
    if (t === "links") a === "all" ? deepLoad("trans") : this.loadMap();
    if (t === "score") { if (a === "overlap") { this.names(); this.ov || this.loadOverlap(); } else deepLoad(a === "screen" ? "today" : "score"); }
    if (t === "library") { deepLoad("lib"); this.loadMethod(); }
    if (t === "method") this.loadMethod();
    if (t === "audit" && a !== "compliance") { deepLoad("audit"); status().catch(() => {}); }
  },

  // ---------- words ----------
  pc1: v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`,
  pc2: v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}%`,
  sg: v => v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}`,
  cf: w => `Weightage ${w.w.toFixed(2)} · n ${w.n} · coverage ${w.cov}% · holdout ${w.hold}`,
  past(s) { const x = s.stats[5]; return (s.match === null ? `In ${x.n} past cases the sector beat the Nifty 50 ${x.up} times over 5 days` : `In ${x.n} past cases, ${s.match} (${Math.round(100 * s.match / x.n)}%) went the expected way over 5 days`) + `. Middle ${this.pc1(x.median)}, worst ${this.pc1(x.worst)}.`; },
  work(p) { const e = p.detail || p.example; return `${e.symbol ? e.symbol + ": " : ""}${Math.abs(e.share)}% of revenue exposed, ${e.margin}% profit margin. Yearly operating profit changes by ${this.pc1(e.ebitda)}, and ${Math.round(p.resp * 100)}% of that is ${this.pc2(e.price)} on the price.`; },
  async copy() { try { await navigator.clipboard.writeText(this.d.summary); this.say("Copied. Paste it anywhere."); } catch { this.say("The browser blocked copying."); } },
  say(t) { this.toast = t; setTimeout(() => this.toast = "", 2600); },
  note(isin, v) { const n = JSON.parse(localStorage.getItem("notes") || "{}"); if (v === undefined) return n[isin] || ""; n[isin] = v; localStorage.setItem("notes", JSON.stringify(n)); this.say("Saved in this browser."); },

  // ---------- drivers ----------
  get drv() { const s = this.dq.trim().toLowerCase(); return this.drivers.filter(k => !s || (k.name + " " + k.words).toLowerCase().includes(s)); },
  async openDrivers() {
    if (!this.drivers.length) try { this.drivers = await get("drivers"); } catch { this.dfail = true; return; }
    if (this.tab !== "drivers") return;                                     // left the tab while the list was loading
    if (!this.arg || this.arg === "f") return;                              // the forces board and a force's own page are drawn by insight.js
    if (this.arg === "p") return history.replaceState(null, "", "#/drivers/" + (this.drivers.find(k => k.firing) || this.drivers[0]).key), this.route();
    if (this.dr?.key !== this.arg) { this.dr = null; this.dm = ""; this.dpt = ""; this.allx = false; await this.loadDriver(); }
  },
  async loadDriver() {
    const n = ++this.dn; this.dbusy = true; this.dfail = false;
    try { const r = await get("driver", {key: this.arg, move: this.dm, pt: this.dpt, as_of: this.das}); if (n !== this.dn) return; this.dr = r; if (!r.sectors.some(s => s.key === this.dsec && s.chart.length)) this.dsec = r.sectors.find(s => s.chart.length)?.key || ""; }
    catch { if (n === this.dn) this.dfail = true; }
    if (n === this.dn) this.dbusy = false;
  },
  lines() { const s = this.dr.sectors.find(s => s.key === this.dsec); return {series: [{name: this.dr.name, points: this.dr.chart}, ...(s ? [{name: s.name, points: s.chart}] : [])], dp: 1}; },

  // ---------- sectors, stocks, methodology ----------
  async loadSectors() { try { this.sx = await get("sectors", {span: this.sspan}); } catch { this.say("Sectors did not load."); } },
  get tiles() {
    if (!this.sx) return [];
    const rank = {good: 3, bad: 3, mixed: 2, none: 1}, by = {proj: t => rank[t.tone] * 100 + Math.abs(t.proj?.move || 0), move: t => t.move ?? -99, size: t => t.size}[this.ssort];
    return this.sx.tiles.filter(t => (!this.sconf || (this.sconf === "H" ? ["HIGH"] : ["HIGH", "MEDIUM"]).includes(t.weight.band)) && (!this.sdir || t.tone === this.sdir)).sort((a, b) => by(b) - by(a) || b.size - a.size);
  },
  async names() { if (!this.list.length) try { this.list = await get("names"); } catch { this.say("The stock list did not load."); } },
  kind(isin) { const c = this.d?.cards.find(c => c.isin === isin); return c ? c.badge : this.d?.avoid.some(a => a.isin === isin) ? "Avoid" : ""; },
  get rows() {
    const s = this.kq.trim().toLowerCase(), c = this.d?.cards || [];
    const inset = n => !this.kset || (this.kset === "avoid" ? this.d?.avoid.some(a => a.isin === n.isin) : c.some(x => x.isin === n.isin && (x.kind === this.kset || this.kset === "exploratory" && x.also)));
    return this.list.filter(n => inset(n) && (!s || `${n.name} ${n.symbol} ${n.sector}`.toLowerCase().includes(s))).sort((a, b) => b.cr - a.cr);
  },
  async loadMethod() { this.mfail = false; if (!this.m) try { this.m = await get("method"); } catch { this.mfail = true; } },
  get tests() { return this.m.tests.filter(t => (!this.ts || t.status === this.ts) && (!this.tc || t.cat === this.tc)); },

  // ---------- world map, calls, long-term view ----------
  get sview() { return ["longterm", "calls", "smart"].includes(this.arg) ? this.arg : this.arg ? "record" : "list"; },
  async loadMap(way) {
    if (way) this.mway = way;
    const n = ++this.mn; this.mbusy = true; this.mfl = false;
    try { const r = await get("map", {key: this.arg || "conflict", way: this.mway}); if (n !== this.mn) return; this.mp = r; this.$nextTick(() => this.drawMap()); }
    catch { if (n === this.mn) this.mfl = true; }
    if (n === this.mn) this.mbusy = false;
  },
  drawMap() { const W = document.querySelector("[x-ref=map]")?.clientWidth;      // not $refs: Alpine caches it on first use, before the map exists
    if (W && this.mp) this.mlay = this.layout(this.mp, W); },
  async loadSmart() { const n = ++this.smn; this.vfail = false; try { const r = await get("smart", {q: this.smq}); if (n === this.smn) this.sm = r; } catch { this.vfail = true; } },
  async smOpen(isin) { if (this.smx && this.smx.isin === isin) { this.smx = null; return; } this.smx = {isin, busy: true}; try { this.smx = {isin, ...(await get("smart", {isin}))}; } catch { this.smx = {isin, fail: true}; } },
  async loadCalls() { const n = ++this.cn; this.vfail = false; try { const r = await get("candor", {q: this.cdq, kind: this.cdk, all: this.cdall ? 1 : ""}); if (n === this.cn) this.cd = r; } catch { this.vfail = true; } },
  async loadLong() { this.vfail = false; if (!this.lt) try { this.lt = await get("longterm"); } catch { this.vfail = true; } },
  get ltrows() { const s = this.ltq.trim().toLowerCase(); return this.lt ? this.lt.rows.filter(r => s ? `${r.name} ${r.symbol} ${r.sector}`.toLowerCase().includes(s) : !this.ltl || r.label === this.ltl) : []; },
  ltname(k) { return this.lt.labels.find(l => l.key === k).name; },

  // ---------- overlap of paper picks ----------
  async loadOverlap(ids) {
    const n = ++this.on; this.ovf = false;
    try { const r = await get("overlap", ids ? ids.length ? {ids: ids.join(",")} : {none: 1} : {}); if (n === this.on) this.ov = r; } catch { if (n === this.on) this.ovf = true; }
  },
  ovdrop(i) { this.loadOverlap(this.ov.picks.map(p => p.isin).filter(x => x !== i)); },
  ovadd(i) { this.ovq = ""; this.loadOverlap([...this.ov.picks.map(p => p.isin), i]); },
  get ovhits() {
    const s = this.ovq.trim().toLowerCase(), have = new Set(this.ov?.picks.map(p => p.isin)); if (s.length < 2) return [];
    const rank = n => n.symbol.toLowerCase().startsWith(s) ? 0 : n.name.toLowerCase().startsWith(s) ? 1 : `${n.name} ${n.symbol}`.toLowerCase().includes(s) ? 2 : 9;
    return this.list.filter(n => !have.has(n.isin) && rank(n) < 9).sort((a, b) => rank(a) - rank(b) || b.cr - a.cr).slice(0, 6);
  },

  // ---------- flowchart ----------
  nm(id) { return this.view.nodes.find(n => n.id === id)?.name || ""; },
  jump(n) { if (n.col < 2 && !n.key && !n.url) return; n.col === 0 ? n.url && open(n.url, "_blank", "noopener,noreferrer") : n.col === 1 ? this.to("drivers", n.key) : n.col === 4 ? this.go("stock", n.key) : this.go("sector", n.key); },
  draws() {                                 // wide screens run left to right, phones top to bottom
    const W = document.querySelector("[x-ref=flow]")?.clientWidth; if (W && this.view?.type === "flow") this.lay = this.layout(this.view, W);
  },
  layout(v, W) {
    const cols = [0, 1, 2, 3, 4].map(c => v.nodes.filter(n => n.col === c)).filter(c => c.length), H = 54, pos = {}, tall = W < 700;
    let h = 0;
    if (tall) for (const c of cols) { const per = c.length > 2 ? 2 : c.length, w = per === 1 ? Math.min(W, 240) : (W - 14) / 2; c.forEach((n, i) => { const last = i === c.length - 1 && i % per === 0 && per === 2; pos[n.id] = {x: per === 1 || last ? (W - w) / 2 : (i % per) * (w + 14), y: h + Math.floor(i / per) * (H + 12), w, h: H}; }); h += Math.ceil(c.length / per) * (H + 12) + 38; }
    else { const gap = 56, w = (W - gap * (cols.length - 1)) / cols.length, rows = Math.max(...cols.map(c => c.length)); h = rows * (H + 18); cols.forEach((c, k) => c.forEach((n, i) => pos[n.id] = {x: k * (w + gap), y: (h - c.length * (H + 18)) / 2 + i * (H + 18) + 9, w, h: H})); }
    const tone = e => e.sign > 0 ? "good" : e.sign < 0 ? "bad" : "grey", col = {good: "var(--good)", bad: "var(--bad)", grey: "var(--dim)"};
    const svg = v.edges.map(e => {
      const a = pos[e.a], b = pos[e.b]; if (!a || !b) return "";
      const [x1, y1, x2, y2] = tall ? [a.x + a.w / 2, a.y + H, b.x + b.w / 2, b.y - 2] : [a.x + a.w, a.y + H / 2, b.x - 2, b.y + H / 2], mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
      const p = tall ? `M${x1} ${y1}C${x1} ${my} ${x2} ${my} ${x2} ${y2}` : `M${x1} ${y1}C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}`;
      return `<path d="${p}" fill="none" stroke="${col[tone(e)]}" stroke-width="${0.8 + e.w * 0.6}" ${e.solid ? "" : 'stroke-dasharray="5 4"'} marker-end="url(#a-${tone(e)})"/>` + (e.sign ? `<text x="${tall ? x2 + 8 : x2 - 14}" y="${tall ? y2 - 8 : y2 - 6}" font-size="14" font-weight="600" fill="${col[tone(e)]}">${e.sign > 0 ? "+" : "−"}</text>` : "");
    }).join("");
    const word = {good: "helped", bad: "hurt", mixed: "mixed", grey: "unclear", news: ""};
    return {h, svg, nodes: v.nodes.map(n => ({...n, ...pos[n.id], tone: n.col === 1 ? "" : n.tone, say: [n.name, n.full, n.word || word[n.tone]].filter(Boolean).join(", ")}))};
  },

  askWord() { const w = this.q.trim(); document.getElementById("ask").close(); this.mkGo(w); },
  askLib() { const w = this.q.trim(); document.getElementById("ask").close(); this.to("library", w); },      // articles, filings and pages of documents that use the word
  askGo() {                                 // Enter: an exact company or page first, else everything we can find on the word
    const s = this.q.trim().toLowerCase(), n = this.stocks[0]; if (!s) return;
    if (n && (n.symbol.toLowerCase() === s || n.name.toLowerCase() === s)) return this.pick(n.isin);
    const p = this.pal.find(p => p[0].toLowerCase() === s || p[2] === "Page" && s.length > 2 && p[0].toLowerCase().startsWith(s)); if (p) return this.palGo(p[1]);
    if (n && this.words < 3 && n.name.toLowerCase().startsWith(s) && s.length > 4) return this.pick(n.isin);
    this.askLib();
  },

  keys(e) { this.goKeys(e); if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); this.openAsk(); } },
  async openAsk() {
    const a = document.getElementById("ask"); a.open || a.showModal(); a.querySelector("input").select();
    this.names(); this.loadBoats(); if (!this.drivers.length) get("drivers").then(r => this.drivers = r).catch(() => {});
  },
  get words() { return this.q.trim().split(/\s+/).length; },
  get stocks() {
    const s = this.q.trim().toLowerCase(); if (s.length < 2) return [];
    const rank = n => n.symbol.toLowerCase() === s ? 0 : n.symbol.toLowerCase().startsWith(s) ? 1 : n.name.toLowerCase().startsWith(s) ? 2 : n.name.toLowerCase().includes(s) ? 3 : 9;
    return this.list.map(n => [rank(n), n]).filter(n => n[0] < 9).sort((a, b) => a[0] - b[0]).slice(0, 6).map(n => n[1]);
  },
  pick(isin) { document.getElementById("ask").close(); this.to("file", isin); },
  async library() {
    const q = this.q.trim(), n = ++this.n;
    if (q.length < 3) { this.found = null; this.busy = false; return; }
    this.busy = true;
    let r; try { r = await get("ask", {q, as_of: this.asof || ""}); } catch (e) { r = {error: e.message}; }
    if (n !== this.n) return;               // an older answer must not replace a newer one
    for (const h of r.hits || []) h.parts = h.snippet.split("\x02").flatMap((s, i) => i ? [[s.split("\x03")[0], true], [s.split("\x03")[1] || "", false]] : [[s, false]]);
    this.found = r; this.busy = false;
    if (r.hits?.length) { this.past_q = [q, ...this.past_q.filter(p => p !== q)].slice(0, 6); localStorage.setItem("searches", JSON.stringify(this.past_q)); }
  },
}, {...Object.getOwnPropertyDescriptors(deskPart(get)), ...Object.getOwnPropertyDescriptors(termPart(get)), ...Object.getOwnPropertyDescriptors(supplyPart(get)), ...Object.getOwnPropertyDescriptors(pmPart(get)), ...Object.getOwnPropertyDescriptors(upPart(get)), ...Object.getOwnPropertyDescriptors(keepPart()), ...Object.getOwnPropertyDescriptors(ownPart(get)), ...Object.getOwnPropertyDescriptors(homePart(get)), ...Object.getOwnPropertyDescriptors(booksPart(get)), ...Object.getOwnPropertyDescriptors(insightPart(get)), ...Object.getOwnPropertyDescriptors(guidePart(get))})));
}
