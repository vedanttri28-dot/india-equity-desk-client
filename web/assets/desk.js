/* The desk: portfolio, ideas, fund managers, same boat, alerts, compliance, briefs. Portfolios, follows and snoozes stay in this browser. */
{
const ls = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage blocked: the page still works for this visit */ } },
};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const save = (name, text, type = "text/plain") => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], {type: type + ";charset=utf-8"})); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };
const cell = t => { t = t.trim().replace(/\s*\n\s*/g, " "); if (/^[=@]/.test(t) || /^[+\-−](?![\d₹.])/.test(t)) t = "'" + t; return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };     // a cell must never run as a formula

window.kit = {ls, esc, save, cell};

/* one tooltip for every [data-tip]; a popover, so it also shows above the open drawer */
addEventListener("DOMContentLoaded", () => {
  const tt = Object.assign(document.createElement("div"), {id: "tt", popover: "manual"}); tt.setAttribute("role", "tooltip"); document.body.append(tt);
  let on = null;
  const hide = () => { if (on) { on = null; tt.hidePopover(); } };
  const show = (el, x, y) => {
    if (on !== el || !tt.matches(":popover-open")) { on = el; tt.textContent = el.dataset.tip; tt.matches(":popover-open") && tt.hidePopover(); tt.showPopover(); }
    const b = tt.getBoundingClientRect(); tt.style.left = Math.max(8, Math.min(innerWidth - b.width - 8, x + 14)) + "px"; tt.style.top = (y + 18 + b.height > innerHeight ? y - b.height - 12 : y + 18) + "px";
  };
  addEventListener("pointermove", e => { const el = e.target.closest?.("[data-tip]"); el?.dataset.tip ? show(el, e.clientX, e.clientY) : hide(); }, {passive: true});
  addEventListener("focusin", e => { const el = e.target.closest?.("[data-tip]"); if (el?.dataset.tip && el.matches(":focus-visible")) { const b = el.getBoundingClientRect(); show(el, b.left, b.bottom - 10); } else hide(); });
  addEventListener("scroll", hide, {passive: true, capture: true}); addEventListener("hashchange", hide);
  // a finger has no hover: the first tap on a map tile, a dot or a bar reads it out in a strip above the menu, and the strip has the link
  const pk = Object.assign(document.createElement("div"), {className: "peek", hidden: true}); pk.setAttribute("role", "status"); document.body.append(pk);
  let sel = null; const drop = () => { sel?.classList.remove("on1"); sel = null; pk.hidden = true; };
  addEventListener("click", e => {
    if (!matchMedia("(hover:none)").matches || e.target.closest(".peek")) return; const el = e.target.closest?.("[data-tip]"); if (!el?.dataset.tip || !el.matches(".ht,.hs") && el.closest("a,button,summary,label")) return drop();
    if (el === sel && el.matches(".ht")) return drop(); e.preventDefault(); e.stopPropagation(); hide(); drop(); sel = el; el.classList.add("on1");
    const go = el.matches(".ht") && !el.getAttribute("href").endsWith("/") ? el.getAttribute("href") : ""; pk.innerHTML = `<p>${esc(el.dataset.tip)}</p>${go ? `<a class="act" href="${esc(go)}">Open</a>` : el.matches(".hs") ? `<button class="act">Open</button>` : ""}<button class="ib" aria-label="Close"><svg class="i" aria-hidden="true"><use href="#x"/></svg></button>`; pk.hidden = false;
    pk.querySelector("button.act")?.addEventListener("click", () => { const w = sel.dataset.sec; drop(); location.hash = "#/markets/" + encodeURIComponent(w); }); pk.querySelector("a")?.addEventListener("click", () => setTimeout(drop)); pk.querySelector(".ib").addEventListener("click", drop);
  }, true); addEventListener("hashchange", drop);
});

/* each fund house's own colours, from the operator's fund dashboard: as printed, then two darkened until white text reads on them */
const HOUSE = {"360 ONE Mutual Fund":["#1A1A1A","#1A1A1A","#8C6E4D"],
  "Kotak Mahindra Mutual Fund":["#ED1C24","#E31A22","#003874"],
  "Axis Mutual Fund":["#97144D","#97144D","#5B2A6E"],
  "HSBC Mutual Fund":["#DB0011","#DB0011","#3B3B3B"],
  "Edelweiss Mutual Fund":["#0055A5","#0055A5","#C74B1A"],
  "Mahindra Manulife Mutual Fund":["#E31837","#E31837","#00693E"],
  "Bajaj Finserv Mutual Fund":["#0072BC","#0072BC","#00305E"],
  "Abakkus Mutual Fund":["#0F3B63","#0F3B63","#8A6A1F"],
  "JM Financial Mutual Fund":["#1D3F94","#1D3F94","#936B06"],
  "Trust Mutual Fund":["#00587C","#00587C","#C4501B"],
  "Jio BlackRock Mutual Fund":["#1A1A1A","#1A1A1A","#7A5C1E"],
  "Samco Mutual Fund":["#E4572E","#C84B28","#22314F"],
  "Unifi Mutual Fund":["#12406A","#12406A","#5A7D2A"],
  "Navi Mutual Fund":["#4B2E83","#4B2E83","#1F7A4D"],
  "Capitalmind Mutual Fund":["#1B3A4B","#1B3A4B","#B5532B"],
  "Aditya Birla Sun Life Mutual Fund":["#C7222A","#C7222A","#98661B"],
  "Bandhan Mutual Fund":["#E31E24","#DC1D22","#7B2A80"],
  "Bank of India Mutual Fund":["#F37021","#B85519","#003F7D"],
  "Baroda BNP Paribas Mutual Fund":["#F26522","#BD4F1A","#008452"],
  "Canara Robeco Mutual Fund":["#0091D5","#0078B1","#946800"],
  "Carnelian Mutual Fund":["#A6192E","#A6192E","#3A3A3A"],
  "DSP Mutual Fund":["#0A2D5C","#0A2D5C","#007E78"],
  "Franklin Templeton Mutual Fund":["#005598","#005598","#3565F7"],
  "Groww Mutual Fund":["#00B386","#00805F","#4E60EF"],
  "HDFC Mutual Fund":["#004C8F","#004C8F","#DE2027"],
  "Helios Mutual Fund":["#F58220","#AF5C16","#1F2A44"],
  "ICICI Pension Fund Management (NPS)":["#0B4F8A","#0B4F8A","#AF5C16"],
  "ICICI Prudential Mutual Fund":["#B02A30","#B02A30","#B35917"],
  "ITI Mutual Fund":["#1B3C87","#1B3C87","#DC1D22"],
  "Invesco Mutual Fund":["#000AD2","#000AD2","#5B2C83"],
  "LIC Mutual Fund":["#1D4F91","#1D4F91","#906D00"],
  "Mirae Asset Mutual Fund":["#F58220","#AF5C16","#043B72"],
  "Motilal Oswal Mutual Fund":["#E8A317","#976A0F","#2B2A6B"],
  "NJ Mutual Fund":["#003B71","#003B71","#DE1A21"],
  "Nippon India Mutual Fund":["#D7182A","#D7182A","#1D3A8A"],
  "Old Bridge Mutual Fund":["#7A1F2B","#7A1F2B","#896E44"],
  "PGIM India Mutual Fund":["#0A2C5A","#0A2C5A","#007BAA"],
  "PPFAS Mutual Fund":["#1B5E3B","#1B5E3B","#8F6E20"],
  "Quantum Mutual Fund":["#0072BC","#0072BC","#AF5C16"],
  "SBI Mutual Fund":["#2B3990","#2B3990","#0079A0"],
  "Shriram Mutual Fund":["#0E4C92","#0E4C92","#9C6900"],
  "Sundaram Mutual Fund":["#00437A","#00437A","#B05A19"],
  "Tata Mutual Fund":["#1C3F94","#1C3F94","#0079A9"],
  "Taurus Mutual Fund":["#8C1D40","#8C1D40","#926B18"],
  "The Wealth Company Mutual Fund":["#4B2E83","#4B2E83","#8A6D2B"],
  "UTI Mutual Fund":["#003F87","#003F87","#E4002B"],
  "Union Mutual Fund":["#C8102E","#C8102E","#996B00"],
  "WhiteOak Capital Mutual Fund":["#00594C","#00594C","#5E7C1E"],
  "quant Mutual Fund":["#1B1B3A","#1B1B3A","#866D31"]};

/* search-as-you-type: src "funds" (every scheme, manager team and house) or "stocks" */
document.addEventListener("alpine:init", () => Alpine.data("picker", (src, onpick) => ({
  w: "", i: 0, shown: false, uid: "pk" + Math.random().toString(36).slice(2, 8),
  init() { src === "funds" ? this.loadBoats() : src === "stocks" ? this.names() : src === "shares" && this.loadShares(); },
  get hits() {
    const s = this.w.trim().toLowerCase().split(/\s+/).filter(Boolean); if (!s.length) return [];
    const all = src === "desks" ? this.deskAll : src === "funds" ? this.boats.map(b => ({id: b.key, t: b.name, s: b.type === "Fund house" ? "Fund house" : [b.type, b.house].filter(Boolean).join(", ")})) : (src === "shares" ? this.shl : this.list).map(n => ({id: n.isin, t: n.name, s: `${n.symbol} · ${n.sector}`}));
    const hay = h => `${h.t} ${h.s}`.toLowerCase();
    return all.filter(h => s.every(x => hay(h).includes(x))).map(h => [src === "stocks" && h.s.toLowerCase().startsWith(s[0] + " ") ? 0 : h.t.toLowerCase().startsWith(s[0]) ? 1 : 2, h]).sort((a, b) => a[0] - b[0]).slice(0, 9).map(h => h[1]);
  },
  take(h) { if (!h) return; this.w = ""; this.shown = false; this.i = 0; onpick.call(this, h.id, h.t); },
  key(e) { const n = this.hits.length; if (e.key === "ArrowDown") { e.preventDefault(); this.shown = true; this.i = (this.i + 1) % (n || 1); } else if (e.key === "ArrowUp") { e.preventDefault(); this.i = (this.i - 1 + n) % (n || 1); } else if (e.key === "Enter") { e.preventDefault(); this.take(this.hits[this.i]); } else if (e.key === "Escape" && this.shown) { e.stopPropagation(); this.shown = false; } },
})));

window.deskPart = get => ({
  groups: [["My day", [["today", "My day"], ["moved", "What moved"], ["alerts", "Alerts"]]],
    ["Timeline", [["times", "Hits and misses"], ["mirror", "Blind spots"]]],
    ["My fund", [["fund", "Portfolio"], ["book", "Draft portfolio"]]],
    ["Decide", [["hedging", "Hedging"], ["read", "Buy, wait or sell"], ["trade", "Check a trade"], ["assume", "What if sales move"], ["ideas", "Ideas with proof"], ["gaps", "Gaps and stories"], ["next", "What next"], ["lab", "Chart lab"]]],
    ["Companies", [["file", "Company page"], ["quant", "Quant"], ["calls", "Earnings calls"], ["checks", "Accounts check"], ["ipo", "New listings (IPO)"], ["charts", "Chart scan"], ["screen", "Find companies"], ["stocks", "All stocks"]]],
    ["Rivals", [["ranks", "Rankings and NAV"], ["rivals", "Month by month"], ["houses", "Fund houses"], ["money", "Smart money"], ["boat", "Same boat"]]],
    ["Market", [["markets", "Markets"], ["sales", "Vehicle sales"], ["ahead", "What if oil moves"], ["drivers", "Outside forces"], ["sectors", "Sectors"], ["supply", "Supply chain"], ["links", "Transmission"], ["news", "News flow"]]],
    ["Look up", [["library", "Library"], ["sites", "Useful websites"], ["sources", "Sources"], ["excel", "Excel"]]],
    ...window.CLIENT ? [] : [["Records", [["score", "Scorecard"], ["method", "Methodology"], ["audit", "Audit"]]]]],
  cotools: [["quant", "Quant", "Six measurements of whether a share deserves its place, and what it adds to your fund's risk."], ["calls", "Earnings calls", "How sure each chief sounded, against their own earlier calls, and what they would not answer."],
    ["checks", "Accounts check", "Eleven checks for filed figures that stopped fitting each other."], ["ipo", "New listings (IPO)", "Offers open and coming: the price, the bids, and who gets the money."],
    ["charts", "Chart scan", "Every share in your category by trend, momentum and distance from its high."], ["screen", "Find companies", "Screen the Nifty 500 by your own rules, with your fund's weight beside every figure."],
    ["assume", "What if sales move", "Change sales, prices or materials and see the profit and the share price that follow."], ["stocks", "All stocks", "Every company on file in one table you can sort."]],
  pick1: false,
  get section() { const t = this.UNDER[this.tab] || this.tab; return (this.groups.find(g => g[1].some(x => x[0] === t)) || this.groups[0])[0]; },
  get tabs() { return [["home", "Home"], ...this.groups.flatMap(g => g[1]), ["stuck", "I'm stuck"]]; },
  theme: document.documentElement.dataset.theme || "light", sub: "", so: {}, gk: 0,
  books: ls.get("books", {}), bn: ls.get("book", ""), pf: null, pfn: 0, pfb: false, pfe: "", shock: {}, paste: "", bad: [], undo: null, saved: [],
  idl: null, idv: ls.get("ideaViews", {}), idf: {q: "", stage: "", sector: "", driver: "", days: "", flow: "", clear: false, liq: false},
  boats: [], bt: null, bte: "", btn: 0, peers: "mine", mix: null, mixe: "", mixn: 0,
  tp: null, tpe: "", tpv: "money", cr: null, xr: null, xre: "", xrn: 0,
  al: null, ale: "", alv: "open", alq: "", ack: ls.get("ack", {}), follow: ls.get("follow", []), co: null, coe: "",

  // ---------- small helpers ----------
  rec(r) { r.isin ? this.to("file", r.isin) : this.say(`${r.symbol} is outside the Nifty 500, so we keep no record of it.`); },
  shn: v => v == null ? "count not printed" : `${v.toLocaleString("en-IN")} ${v === 1 ? "share" : "shares"}`,
  sht: v => v ? `${v > 0 ? "bought" : "sold"} ${Math.abs(v).toLocaleString("en-IN")} ${Math.abs(v) === 1 ? "share" : "shares"}` : "",
  cro: v => v == null ? "Not known" : `₹${Math.round(v).toLocaleString("en-IN")} cr`,
  crs: v => v == null ? "Not known" : `${v > 0 ? "+" : v < 0 ? "−" : ""}₹${Math.abs(Math.round(v)).toLocaleString("en-IN")} cr`,
  p0: v => v == null ? "–" : `${Math.round(v)}%`, p1: v => v == null ? "–" : `${v.toFixed(1)}%`, p2: v => v == null ? "–" : `${v.toFixed(2)}%`,
  s1: v => { if (v == null) return "–"; const r = Math.round(v * 10) / 10; return `${r > 0 ? "+" : r < 0 ? "−" : ""}${Math.abs(r).toFixed(1)}`; },
  nu: (v, u) => v == null ? "–" : String(v).replace("-", "−") + (u || ""),
  cls: v => v > 0 ? "pos" : v < 0 ? "neg" : "mut",
  mx(rows, ...keys) { return Math.max(1e-9, ...(rows || []).flatMap(r => keys.map(k => Math.abs(r[k] || 0)))); },
  bar: (v, max, mark) => `<i style="left:0;width:${Math.min(100, Math.max(0, v || 0) / max * 100)}%;background:var(--info)"></i>${mark == null ? "" : `<b style="left:${Math.min(100, Math.max(0, mark) / max * 100)}%"></b>`}`,
  dv(v, max, mark, one) { const x = q => 50 + Math.max(-1, Math.min(1, q / (max || 1))) * 50, a = x(v || 0); return `<i style="left:${Math.min(50, a)}%;width:${Math.abs(a - 50)}%;background:var(--${one ? "info" : v < 0 ? "bad" : "good"})"></i>${mark == null ? "" : `<b style="left:${x(mark)}%"></b>`}`; },
  range(r) { const lo = Math.min(r.low, r.mine), hi = Math.max(r.high, r.mine), x = v => (v - lo) / (hi - lo || 1) * 100; return `<i style="left:${x(r.low)}%;width:${x(r.high) - x(r.low)}%"></i><b style="left:${x(r.mid)}%"></b><em style="left:${x(r.mine)}%"></em>`; },
  shade: (v, max, hue) => v == null ? "" : `background:color-mix(in srgb,var(--${hue || (v < 0 ? "bad" : "good")}) ${Math.round(Math.min(1, Math.abs(v) / max) * 42)}%,var(--raise))`,
  exp(e, name) {                              // any table on the page, as shown, to a CSV file
    const t = e.currentTarget.closest("[data-exp]").querySelector("table"); if (!t) return;
    save(`${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}_${this.d?.day || ""}.csv`, "\ufeff" + [...t.rows].filter(r => r.offsetParent !== null || r.closest(".cap")).map(r => [...r.cells].filter(c => !c.hasAttribute("data-skip")).map(c => cell(c.querySelector("input.w")?.value ?? c.innerText)).join(",")).join("\r\n"), "text/csv");
  },
  sortBy(id, k) { const c = this.so[id]; this.so[id] = c && c[0] === k ? [k, -c[1]] : [k, -1]; },
  sorted(id, rows) { const c = this.so[id]; if (!c) return rows || []; const v = r => r[c[0]] ?? null; return [...rows].sort((a, b) => { const x = v(a), y = v(b); return x === null ? 1 : y === null ? -1 : (typeof x === "string" ? x.localeCompare(y) : x - y) * c[1]; }); },
  arrow(id, k) { const c = this.so[id]; return c && c[0] === k ? (c[1] < 0 ? "descending" : "ascending") : "none"; },
  setTheme() { this.theme = this.theme === "light" ? "dark" : "light"; if (this.theme === "dark") document.documentElement.dataset.theme = "dark"; else delete document.documentElement.dataset.theme; document.querySelector("meta[name=theme-color]").content = this.theme === "light" ? "#F6F3EC" : "#101416"; localStorage.setItem("look", this.theme); },
  get houses() { return this.boats.filter(b => b.type === "Fund house").sort((a, b) => (b.size || 0) - (a.size || 0)); },
  get hue() { if (this.onDesk && this.dkhouse) return HOUSE[this.dkhouse.name] || null; const e = this.tab === "money" && this.arg === "xray" && this.sub ? this.xr : this.tab === "boat" && this.arg !== "mix" ? this.bt : null; return (e && HOUSE[e.house || e.name]) || null; },
  paint: n => { const c = HOUSE[n] || ["#4F5663", "#4F5663", "#2B3140"]; return `background:linear-gradient(120deg,${c[1]},${c[2]})`; },

  // ---------- charts: numbers and our own labels only ----------
  two: (rows, names) => ({series: names.map((name, k) => ({name, points: rows.filter(r => r[k + 1] != null).map(r => [r[0].length > 7 ? r[0] : r[0] + "-15", r[k + 1]])})), dp: 1}),
  net(r) {                                    // distance from the middle = how different; lines join peers that also resemble each other
    const n = r.peers.length, C = 240, R = s => 46 + (100 - s) * 1.85, low = Math.min(...r.peers.map(p => p.score)), rg = [75, 50, 25].filter((s, i, a) => !i || a[i - 1] > low), Z = Math.max(R(low) + 15, R(rg[rg.length - 1])) + 10, at = r.peers.map((p, i) => { const a = i / n * 2 * Math.PI - Math.PI / 2; return [C + R(p.score) * Math.cos(a), C + R(p.score) * Math.sin(a)]; });
    return `<svg class="net" viewBox="${C - Z} ${C - Z} ${2 * Z} ${2 * Z}" style="max-width:${Math.round(2.3 * Z)}px" role="img" aria-label="Closest portfolios around ${esc(r.name)}. The list beside it has the same figures.">${rg.map(s => `<circle class="rg" cx="${C}" cy="${C}" r="${R(s)}"/>`).join("")}`
      + r.links.filter(l => l.v >= 55).map(l => `<path d="M${at[l.a].map(v => v.toFixed(1)).join(" ")}L${at[l.b].map(v => v.toFixed(1)).join(" ")}" stroke="var(--dim)" stroke-opacity="${((l.v - 45) / 70).toFixed(2)}" stroke-width="1.5"/>`).join("")
      + `<circle cx="${C}" cy="${C}" r="19" fill="var(--ink)"/><text x="${C}" y="${C + 4.5}" text-anchor="middle" style="fill:var(--bg);font-weight:500;font-size:12px">${this.mineB ? "You" : "It"}</text>`
      + r.peers.map((p, i) => `<a href="#/boat/${esc(p.key)}" data-tip="${esc(`${p.name}. ${p.score} of 100. ${p.why[0]}`)}"><circle cx="${at[i][0].toFixed(1)}" cy="${at[i][1].toFixed(1)}" r="15" fill="var(--info-bg)" stroke="var(--info)" stroke-width="1.5"/><text x="${at[i][0].toFixed(1)}" y="${(at[i][1] + 4.5).toFixed(1)}" text-anchor="middle">${i + 1}</text></a>`).join("")
      + rg.map(s => { const a = Math.PI / Math.max(n, 1) - Math.PI / 2; return `<text class="rl" text-anchor="middle" x="${(C + R(s) * Math.cos(a)).toFixed(1)}" y="${(C + R(s) * Math.sin(a) + 4).toFixed(1)}">${s}</text>`; }).join("") + "</svg>";
  },
  luck(ms) {                                  // each dot is a team; the shaded band is what coin tosses would give 19 times in 20
    const W = 640, H = 300, hi = Math.max(12, ...ms.map(m => m.months)) + 1, x = n => 44 + (n - 4) / (hi - 4) * (W - 60), y = r => 14 + (100 - r) / 100 * (H - 48), b = []; for (let n = 5; n <= hi; n += .5) b.push([n, 98 / Math.sqrt(n)]);
    const seen = {};
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="Months scored against how often the biggest bet beat its index. The table below has the same figures."><path d="${b.map((p, i) => `${i ? "L" : "M"}${x(p[0])} ${y(Math.min(100, 50 + p[1]))}`).join("")}${b.reverse().map(p => `L${x(p[0])} ${y(Math.max(0, 50 - p[1]))}`).join("")}Z" fill="var(--raise2)"/>${[0, 50, 100].map(r => `<path d="M44 ${y(r)}H${W - 16}" stroke="var(--line)"/><text x="36" y="${y(r) + 4}" text-anchor="end" font-size="12.5" fill="var(--dim)">${r}%</text>`).join("")}${[6, 12, 18, 24, 30, 36, 42, 48].filter(n => n < hi).map(n => `<text x="${x(n)}" y="${H - 14}" text-anchor="middle" font-size="12.5" fill="var(--dim)">${n}</text>`).join("")}<text x="${W - 16}" y="${H - 1}" text-anchor="end" font-size="12.5" fill="var(--dim)">months scored</text>`
      + ms.map(m => { const k = m.months + ":" + m.rate, j = seen[k] = (seen[k] ?? -1) + 1; return `<circle cx="${x(m.months) + (j % 2 ? -1 : 1) * Math.ceil(j / 2) * 11}" cy="${y(m.rate)}" r="5.5" fill="var(--info)" stroke="var(--bg)" stroke-width="2" data-tip="${esc(`${m.who} (${m.house}): ${m.hits} of ${m.months} months`)}"/>`; }).join("") + "</svg>";
  },

  // ---------- draft portfolios ----------
  get bk() { return this.books[this.bn] || null; },
  get bp() { return this.bk ? Object.entries(this.bk.picks).filter(e => e[1] > 0).map(([i, w]) => `${i}:${w}`).join(",") : ""; },
  get bookNames() { return Object.keys(this.books); },
  keep() { ls.set("books", this.books); ls.set("book", this.bn); this.loadBook(); clearTimeout(this.alt); this.alt = setTimeout(() => this.loadAlerts(), 1200); },
  newBook(picks = {}, name = "Portfolio") { let n = name, k = 2; while (this.books[n]) n = `${name} ${k++}`; this.books[n] = {picks, crore: this.bk?.crore || 0}; this.bn = n; this.pf = null; this.keep(); },
  rename(v) { v = v.trim().slice(0, 40); if (!v || v === this.bn) return; if (this.books[v]) return this.say("Another portfolio already has that name."); this.books[v] = this.books[this.bn]; delete this.books[this.bn]; this.bn = v; this.keep(); },
  dropBook() { this.undo = {name: this.bn, body: this.books[this.bn]}; delete this.books[this.bn]; this.bn = this.bookNames[0] || ""; this.pf = null; this.keep(); this.say("Removed. Undo is beside the portfolio name."); },
  putBack() { this.books[this.undo.name] = this.undo.body; this.bn = this.undo.name; this.undo = null; this.pf = null; this.keep(); },
  get mineB() { return !!this.bt && (this.bt.key === "me" || this.bt.key === this.dk?.key); },
  async fromFund() {                          // a draft starts as an exact copy of the fund, so every change can be read against it
    if (!this.dks && !await this.loadDesks()) return; const key = this.dk.key; if (key === "me") return this.say("Choose the fund you run at the top of the page first."); const f = await this.pull("fund", "fund", this.fp); if (!f?.held) return this.say("We hold no portfolio file for this fund.");
    const R = f.rows.filter(r => r.isin), P = Object.fromEntries(R.filter(r => r.w > 0).map(r => [r.isin, +r.w.toFixed(2)])); this.newBook(P, `Draft of ${this.dk.name}`.slice(0, 40)); Object.assign(this.bk, {fund: key, fname: this.dk.name, base: {...P}, bmk: Object.fromEntries(R.filter(r => r.b > 0).map(r => [r.isin, +r.b.toFixed(2)]))}); this.keep();
  },
  get dfchg() { const b = this.bk; if (!b?.base) return []; return [...new Set([...Object.keys(b.base), ...Object.keys(b.picks)])].map(i => ({isin: i, was: b.base[i] || 0, now: b.picks[i] || 0, b: b.bmk?.[i] || 0})).filter(r => Math.abs(r.now - r.was) >= .005).sort((x, y) => Math.abs(y.now - y.was) - Math.abs(x.now - x.was)); },
  loadDf() { const b = this.bk; if (!b?.fund) { this.pg.dfa = this.pg.dfb = null; return; } this.pull("dfa", "fund", {key: b.fund}); const c = this.dfchg; if (!c.length) { this.pg.dfb = null; this.pk.dfb = ""; return; } this.pull("dfb", "fund", {key: b.fund, p: c.map(r => `${r.isin}:${r.now}`).join(",")}); },
  setW(i, v) { v = Math.round(Math.max(0, Math.min(100, +v || 0)) * 100) / 100; if (v) this.bk.picks[i] = v; else delete this.bk.picks[i]; this.keep(); },
  addStock(i, name) { if (!this.bk) { this.newBook({[i]: 1}); return; } if (this.bk.picks[i]) return this.say(`${name || "It"} is already there.`); this.bk.picks[i] = 1; this.keep(); this.say(`Added at 1%. Change the weight as you like.`); },
  async fromPaper() { const r = await get("starter"); r.length ? this.newBook(Object.fromEntries(r.map(x => [x.isin, x.w])), "Paper names") : this.say("There are no open paper names today."); },
  async readPaste() {
    await this.names(); const out = {}, bad = [];
    for (const l of this.paste.split(/\n|;/).map(l => l.trim()).filter(Boolean)) {
      const m = l.replace(/%/g, "").match(/^(.+?)[\s,\t]+(\d+(?:\.\d+)?)$/), s = m && m[1].replace(/["',]+$/g, "").trim().toUpperCase(), n = m && this.list.find(n => n.symbol === s || n.isin === s || n.name.toUpperCase() === s);
      n ? out[n.isin] = +(+m[2]).toFixed(2) : /symbol|weight/i.test(l) || bad.push(l);
    }
    this.bad = bad; if (Object.keys(out).length) { this.newBook(out, "Pasted list"); if (!bad.length) this.paste = ""; } else if (!bad.length) this.say("Paste one company and weight on each line.");
  },
  async loadBook() {
    const n = ++this.pfn; this.pfe = ""; this.loadDf(); if (!this.bp) { this.pf = null; this.pfb = false; return; }
    this.pfb = true;
    try { const r = await get("portfolio", {p: this.bp, crore: this.bk.crore || 0, ...this.shock}); if (n !== this.pfn) return; this.pf = r; } catch (e) { if (n === this.pfn) this.pfe = e.message; }
    if (n === this.pfn) this.pfb = false;
  },
  setShock(id, v) { if (v === "" || isNaN(+v)) delete this.shock[id]; else this.shock[id] = +v; this.loadBook(); },
  bookCsv() { save(`${this.bn.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.csv`, "\ufeffsymbol,weight_pct,name,isin\r\n" + this.pf.rows.map(r => [r.symbol, r.w, r.name, r.isin].map(x => cell(String(x))).join(",")).join("\r\n"), "text/csv"); },

  // ---------- ideas ----------
  async loadIdeas() { if (!this.idl) try { this.idl = await get("ideas"); } catch (e) { this.idl = {fail: e.message, rows: []}; } },
  get idrows() {
    const f = this.idf, s = f.q.trim().toLowerCase();
    return this.sorted("ideas", (this.idl?.rows || []).filter(r => (!s || `${r.name} ${r.symbol} ${r.sector} ${r.why}`.toLowerCase().includes(s)) && (!f.stage || r.stage === f.stage) && (!f.sector || r.sector === f.sector) && (!f.driver || r.drivers.includes(f.driver)) && (!f.days || r.days !== null && r.days <= +f.days) && (!f.flow || (f.flow === "in" ? r.fund_change > 0 : r.fund_change < 0)) && (!f.clear || r.cleared) && (!f.liq || r.liquid)));
  },
  get idon() { const f = this.idf; return Object.values(f).some(Boolean); },
  saveView(n) { n = n.trim().slice(0, 30); if (!n) return; this.idv[n] = {f: {...this.idf}, s: this.so.ideas || null}; ls.set("ideaViews", this.idv); this.say("View saved in this browser."); },
  useView(n) { const v = this.idv[n]; if (v) { this.idf = {...v.f}; v.s ? this.so.ideas = [...v.s] : delete this.so.ideas; } },
  dropView(n) { delete this.idv[n]; ls.set("ideaViews", this.idv); },

  // ---------- funds ----------
  async loadBoats() { if (this.boats.length) return; try { const r = await get("boats"); if (Array.isArray(r)) this.boats = r; else this.bte = this.tpe = r.error; } catch { /* the picker stays empty; each page shows its own error */ } },
  bname(k) { return k === "me" ? this.bn || "My portfolio" : this.boats.find(b => b.key === k)?.name || "Loading"; },
  async loadBoat() {
    const n = ++this.btn; if (!this.arg) { await Promise.all([this.loadBoats(), this.loadDesks()]); if (n !== this.btn) return; }
    const D = this.dk, own = D && (this.boats.find(b => b.key === D.key.replace(/^p-/, "m-")) || this.boats.find(b => b.type === "Manager" && b.name === D.name)), key = this.arg || own?.key || (this.bp ? "me" : "l-watch"); this.bte = "";      // starts from the fund on the desk if (this.bt?.key !== key) this.bt = null;
    if (key === "me" && !this.bp) { this.bte = "Your portfolio is empty. Add companies on the Portfolio page first."; return; }
    try { const r = await get("boat", {key, peers: this.peers, f: this.insF || "", p: key === D?.key && this.up ? this.fp.p : this.bp}); if (n !== this.btn) return; r.found ? this.bt = r : this.bte = r.error || "This portfolio is not in the newest files."; } catch (e) { if (n === this.btn) this.bte = e.message; }
  },
  get mixk() { return this.sub.split(",").filter(Boolean); },
  mixGo(ks) { this.to("boat", "mix", ks.join(",")); },
  mixAdd(k) { if (this.mixk.includes(k)) return; if (this.mixk.length >= 5) return this.say("Five at most. Remove one first."); if (k === "me" && !this.bp) return this.say("Your portfolio is empty."); this.mixGo([...this.mixk, k]); },
  async loadMix() {
    const n = ++this.mixn, k = this.mixk; this.mixe = ""; if (k.length < 2) { this.mix = null; return; }
    try { const r = await get("combine", {keys: k.join(","), p: this.bp}); if (n !== this.mixn) return; r.found ? this.mix = r : (this.mix = null, this.mixe = r.error || "One of these has no holdings in the newest files."); } catch (e) { if (n === this.mixn) { this.mix = null; this.mixe = e.message; } }
  },
  async loadTape() { this.tpe = ""; try { const r = await get("tape"); r.found === false ? this.tpe = r.error : this.tp = r; } catch (e) { this.tpe = e.message; } if (!this.cr) get("crowd").then(r => this.cr = r).catch(() => {}); },
  get tprows() { return this.sorted("tape", this.tp?.[{money: "bought", sold: "sold", wide: "wide", left: "left", new: "new", gone: "gone", crowded: "crowded", stuck: "stuck"}[this.tpv]] || []); },
  async loadXray() {
    const key = this.sub, n = ++this.xrn; this.xre = ""; if (!key) { this.xr = null; return; } if (this.xr?.key !== key) this.xr = null;
    try { const r = await get("xray", {key}); if (n !== this.xrn) return; r.found ? this.xr = r : this.xre = r.error || "This portfolio is not in the newest files."; } catch (e) { if (n === this.xrn) this.xre = e.message; }
  },
  followed(k) { return this.follow.some(f => f.key === k); },
  setFollow(k, name) { if (this.followed(k)) this.follow = this.follow.filter(f => f.key !== k); else { if (this.follow.length >= 12) return this.say("Twelve at most. Stop following one first."); this.follow.push({key: k, name}); this.say("Followed. Its trades show under Alerts."); } ls.set("follow", this.follow); this.loadAlerts(); },

  // ---------- alerts ----------
  async loadAlerts() { this.ale = ""; try { this.al = await get("alerts", {...(this.dk ? this.fp : {p: this.bp}), follow: this.follow.map(f => f.key).join(",")}); } catch (e) { this.ale = e.message; } },
  isOpen(a) { const x = this.ack[a.id]; return !x || x !== "done" && x <= (this.d?.day || new Date().toISOString().slice(0, 10)); },
  get alrows() { const s = this.alq.trim().toLowerCase(); return (this.al?.rows || []).filter(a => (this.alv === "all" || this.isOpen(a) === (this.alv === "open")) && (!s || `${a.symbol} ${a.kind} ${a.text} ${a.why}`.toLowerCase().includes(s))); },
  get unseen() { return (this.al?.rows || []).filter(a => a.level !== "Low" && this.isOpen(a)).length; },
  mark(a, days) { if (days === undefined) this.ack[a.id] = "done"; else if (!days) delete this.ack[a.id]; else { const t = new Date((this.d?.day || new Date().toISOString().slice(0, 10)) + "T12:00Z"); t.setUTCDate(t.getUTCDate() + days); this.ack[a.id] = t.toISOString().slice(0, 10); } ls.set("ack", this.ack); },

  // ---------- compliance, briefs, stock extras ----------
  async loadComp() { this.coe = ""; try { this.co = await get("compliance"); } catch (e) { this.coe = e.message; } },
  async v_brief(kind) {
    await this.loadDesks(); const r = await get("brief", {kind, ...(this.dk ? this.fp : {p: this.bp})}), out = []; let ul = null;
    for (const l of r.text_md.split("\n")) {
      const seg = t => t.split("**").map((x, i) => [x, i % 2 === 1]);
      if (l.startsWith("- ")) { ul || out.push(ul = {t: "ul", x: []}); ul.x.push(seg(l.slice(2))); continue; } ul = null;
      if (l.startsWith("## ")) out.push({t: "h", x: l.slice(3)}); else if (l.trim() && !l.startsWith("# ")) out.push({t: "p", x: seg(l)});
    }
    return {...r, sub: this.dayf(r.day) + (this.dk ? `, for ${this.dk.name}` : this.bp ? `, with ${this.bn}` : ""), blocks: out};
  },
  async copyBrief() { try { await navigator.clipboard.writeText(this.view.text_md); this.say("Copied. Paste it into WhatsApp or mail."); } catch { this.say("The browser blocked copying. Use Download instead."); } },
  fileBrief(how) {
    const b = this.view, n = `${b.kind}_${b.day}`; if (how === "print") return print(); if (how === "md") return save(`${n}.md`, b.text_md, "text/markdown");
    const seg = s => s.map(([t, on]) => on ? `<b>${esc(t)}</b>` : esc(t)).join("");
    save(`${n}.html`, `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${esc(b.name)}, ${esc(b.day)}</title><style>body{font:16px/1.55 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#15201f}h2{font-size:1.1rem;margin:1.6rem 0 .5rem}li{margin:.4rem 0}</style><h1>${esc(b.name)}</h1><p>${esc(b.sub)}. A saved copy: it does not update.</p>${b.blocks.map(k => k.t === "h" ? `<h2>${esc(k.x)}</h2>` : k.t === "p" ? `<p>${seg(k.x)}</p>` : `<ul>${k.x.map(x => `<li>${seg(x)}</li>`).join("")}</ul>`).join("")}</html>`, "text/html");
  },

  // ---------- routing and keys ----------
  openDesk(t, a) {
    if (t === "today" && !this.tp) this.loadTape();
    if (t === "book") { this.names(); if (!this.pf && !this.pfb) this.loadBook(); if (!this.saved.length) get("saved").then(r => this.saved = r).catch(() => {}); }
    if (t === "ideas") this.loadIdeas();
    if (t === "money") { this.loadBoats(); if (a === "xray") this.loadXray(); else if (a === "record") { this.smq = ""; this.sm || this.loadSmart(); } else this.tp || this.loadTape(); }
    if (t === "boat") { this.loadBoats(); a === "mix" ? this.loadMix() : this.loadBoat(); }
    if (t === "alerts") { this.loadBoats(); this.loadDesks().then(() => this.loadAlerts()); }
    if (t === "audit" && a === "compliance") this.loadComp();
  },
  get pal() {
    const s = this.q.trim().toLowerCase(); if (!s) return [];
    const pages = [...this.tabs.map(t => [t[1], `#/${t[0]}`, "Page"]), ["Draft portfolio: risk", "#/book/risk", "Page"], ["Draft portfolio: stress tests", "#/book/stress", "Page"], ["Draft portfolio: where returns came from", "#/book/source", "Page"], ["Draft portfolio against funds", "#/boat/me", "Page"], ["Timeline: hits and misses beside a rival", "#/times", "Page"], ["Blind spots in my own trades", "#/mirror", "Page"], ["What if oil or the rupee moves", "#/ahead", "Page"], ["Combine portfolios", "#/boat/mix", "Page"], ["Fund X-ray", "#/money/xray", "Page"], ["Hits and misses", "#/fund/ship", "Page"], ["Results season and news on my fund", "#/fund/ahead", "Page"], ["Bets over time", "#/fund/ship", "Page"], ["Try changes to my fund", "#/fund/try", "Page"], ["Skill map of every manager", "#/houses/skill", "Page"], ["Which mutual funds hold a share, and how much", "#/houses/who", "Page"], ["Hedging: trades the model found for my fund", "#/hedging", "Page"], ["The model's list: shares it likes and shares it would avoid", "#/hedging/list", "Page"], ["Any company argued from both sides", "#/hedging/team", "Page"], ["Protecting the fund with futures or cash", "#/hedging/cover", "Page"], ["Large trades by fund houses", "#/houses/log", "Page"], ["Risk and stress tests of my fund", "#/fund/risk", "Page"], ["Unusual finds", "#/gaps/finds", "Page"], ["Where every number comes from", "#/sources", "Page"], ["Vehicle sales: who is taking market share", "#/sales", "Page"], ["Useful websites: vehicle sales, freight, ports, foreign money, ratings", "#/sites", "Page"], ["Buy or sell: compare two shares", "#/trade/versus", "Page"], ["Decision journal", "#/trade/journal", "Page"], ["Manager track records", "#/money/record", "Page"], ["Holdings against benchmark", "#/stocks/smart", "Page"], ["Long-term view", "#/stocks/longterm", "Page"], ["What calls reveal", "#/stocks/calls", "Page"], ["Morning brief", "#brief/daily", "Brief"], ["Weekly brief", "#brief/weekly", "Brief"], ["Monthly brief", "#brief/monthly", "Brief"]];
    const hit = (t, x = s) => t.toLowerCase().includes(x);
    return [...pages.filter(p => hit(p[0])).slice(0, 4), ...this.drivers.filter(k => s.length > 2 && hit(k.name)).slice(0, 2).map(k => [k.name, `#/drivers/${k.key}`, "Driver"]), ...(s.length > 2 ? this.boats.filter(b => s.split(/\s+/).every(x => hit(`${b.name} ${b.house}`, x))).slice(0, 5).map(b => [b.name, b.type === "List" ? `#/boat/${b.key}` : `#/money/xray/${b.key}`, b.type]) : [])];
  },
  palGo(h) { document.getElementById("ask").close(); location.hash = h; },
  palKey(e) { if (!["ArrowDown", "ArrowUp"].includes(e.key)) return; const r = [...document.querySelectorAll("#ask .r")]; if (!r.length) return; e.preventDefault(); const i = r.indexOf(document.activeElement); const n = e.key === "ArrowDown" ? i + 1 : i - 1; n < 0 ? document.querySelector("#ask input").focus() : r[Math.min(n, r.length - 1)].focus(); },
  goKeys(e) {                                 // g then a letter; / searches
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input,textarea,select,[contenteditable]") || document.querySelector("dialog[open]")) return;
    if (e.key === "/") { e.preventDefault(); return this.openAsk(); }
    const map = {e: "home", t: "today", p: "fund", i: "ideas", m: "money", b: "boat", a: "alerts", d: "drivers", s: "stocks", n: "news", l: "library", k: "markets", x: "excel", c: "supply", f: "fund", w: "next", o: "trade", h: "file", j: "stuck", r: "screen", v: "houses"};
    if (Date.now() - this.gk < 1200 && map[e.key]) { this.gk = 0; e.preventDefault(); this.to(map[e.key]); } else this.gk = e.key === "g" ? Date.now() : 0;
  },
});
}
