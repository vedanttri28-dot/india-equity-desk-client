/* The desk's front: helpers, the address bar, search, sources and the chart engine. Pages are in front_pages.js and front_rivals.js. No library is used. */
"use strict";
const $ = (s, e = document) => e.querySelector(s), $$ = (s, e = document) => [...e.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/(^|[\s(])-(?=[\d₹])/g, "$1−").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const none = x => x == null || x === "" || Number.isNaN(x);
const num = (x, d = 1) => none(x) ? "–" : (x < 0 ? "−" : "") + Math.abs(x).toLocaleString("en-IN", {minimumFractionDigits: d, maximumFractionDigits: d});
const sg = (x, d = 1) => none(x) ? "–" : (+Math.abs(x).toFixed(d) === 0 ? "" : x > 0 ? "+" : "−") + Math.abs(x).toLocaleString("en-IN", {minimumFractionDigits: d, maximumFractionDigits: d});
const pc = (x, d = 1) => none(x) ? "–" : sg(x, d) + "%";
const big = x => none(x) ? "–" : num(x, Math.abs(x) >= 1000 ? 0 : Math.abs(x) >= 100 ? 1 : 2);
const tone = (x, e = .05) => none(x) || Math.abs(x) < e ? "" : x > 0 ? "up" : "dn";
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const mon = m => none(m) ? "–" : MON[+m.slice(5, 7) - 1] + " " + m.slice(0, 4), day = d => +d.slice(8, 10) + " " + MON[+d.slice(5, 7) - 1] + " " + d.slice(0, 4);
const by = (a, f) => [...a].sort((x, y) => f(x) - f(y)), sum = a => a.reduce((x, y) => x + y, 0), plur = (n, w) => n + " " + w + (n === 1 ? "" : "s");
const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
const SHARED = new Set(["updates", "books", "book", "follow", "journal", "screens", "ideaViews", "keeping"]), lk = k => SHARED.has(k) ? k : "fd_" + k;      // typed lists keep the names they had before
const kit = {
  ls: {get(k, d) { try { return JSON.parse(localStorage.getItem(lk(k))) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem(lk(k), JSON.stringify(v)); } catch { /* private window */ } }},
  save(name, text, type = "text/plain") { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], {type: type + ";charset=utf-8"})); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); },
  cell(t) { t = t.trim().replace(/\s*\n\s*/g, " "); if (/^[=@]/.test(t) || /^[+\-−](?![\d₹.])/.test(t)) t = "'" + t; return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; },
};
const ls = kit.ls;
const I = {
  back: "M15 5l-7 7 7 7", fwd: "M9 5l7 7-7 7", go: "M4 12h15M13 6l6 6-6 6", out: "M14 5h5v5M19 5l-8 8M10 6H6a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1v-4",
  today: "M5 6h14v13H5zM5 10h14M9 3v4M15 3v4", ideas: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5.9 1.2.9 2h5.4c0-.8.3-1.5.9-2A6 6 0 0 0 12 3z", rivals: "M4 19V9M10 19V5M16 19v-7M21 19H3",
  drivers: "M12 20a8 8 0 1 1 8-8M12 12l4-4M20 18l-3-3M17 18l3-3", charts: "M4 5v14h16M7 15l4-5 3 3 5-7", investors: "M9 11a3.2 3.2 0 1 0 0-6.4A3.2 3.2 0 0 0 9 11zM3 19c.5-3.4 2.8-5 6-5s5.500 1.600 6 5M16 5.200a3 3 0 0 1 0 5.600M18 14.500c1.700.7 2.700 2.200 3 4.500", sources: "M6 4h9l4 4v12H6zM14 4v5h5M9 13h6M9 16.500h6", x: "M6 6l12 12M18 6L6 18"};
const ic = (n, c = "") => `<svg class="i ${c}" viewBox="0 0 24 24" aria-hidden="true"><path d="${I[n]}"/></svg>`;
const ok = u => /^https?:\/\//.test(u || "");
const link = (u, t, extra = "") => ok(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer"${extra}>${t}</a>` : t;
const SH = i => `#/share/${encodeURIComponent(i)}`, sh = (i, n) => `<a href="${SH(i)}">${esc(n)}</a>`;
const TAGS = {filed: "Filed", outside: "Outside", ours: "Our working"};
const srcs = (a, say = "Where this is from") => a?.length ? `<p class="src"><b>${say}:</b> ${a.map(([w, t, u, k]) => { if (u === "filed" || u === "ours" || u === "outside") { k = u; u = null; } return `<span><i class="tag t-${k}">${TAGS[k] || ""}</i>${esc(w)}: ${link(u, esc(t))}.</span>`; }).join(" ")}</p>` : "";
const more = (h, t) => `<a class="more" href="${h}">${t} ${ic("go")}</a>`;
const pct = (x, d = 1, e) => `<span class="${tone(x, e)}">${pc(x, d)}</span>`;
const tri = s => `<i class="tri ${s === "up" ? "u" : s === "down" ? "d" : "f"}"></i>`;
const seg = (id, opts, now) => `<span class="seg" role="group">${opts.map(([v, t]) => `<button type="button" data-set="${id}" data-v="${esc(v)}" aria-pressed="${String(v) === String(now)}">${t}</button>`).join("")}</span>`;
const pills = (id, opts, now) => `<div class="pills">${opts.map(([v, t, n]) => `<button type="button" class="pill" data-set="${id}" data-v="${esc(v)}" aria-pressed="${String(v) === String(now)}">${esc(t)}${n == null ? "" : ` <small>${n}</small>`}</button>`).join("")}</div>`;
const spark = (v, w = 120, h = 30) => { if (!v || v.length < 3) return ""; const a = Math.min(...v), b = Math.max(...v), y = x => (h - 3 - (h - 6) * (x - a) / (b - a || 1)).toFixed(1); return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><path d="M${v.map((x, i) => (i * (w - 6) / (v.length - 1) + 2).toFixed(1) + " " + y(x)).join("L")}"/><circle cx="${w - 4}" cy="${y(v.at(-1))}" r="3" fill="var(--sign)"/></svg>`; };
function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove("on"), 3600); }

/* ---------- asking the desk ---------- */
const KEPT = new Map();
const FUND = "s-uti-utitransportationandlogistics";
async function ask(name, p = {}) {
  const q = new URLSearchParams({f: FUND, ...p}).toString(), k = name + "?" + q, had = KEPT.get(k);
  if (had && Date.now() - had.t < (name === "f_news" ? 60e3 : 180e3)) return had.v;
  for (let n = 0; ; n++) {
    try {
      const r = await fetch("/api/plain/" + k), v = await r.json();
      if (!r.ok) throw Object.assign(new Error(v.error || "No answer"), {stop: r.status < 500});
      KEPT.set(k, {t: Date.now(), v}); return v;
    } catch (e) { if (had) return had.v; if (e.stop || n >= 4) throw e; await new Promise(z => setTimeout(z, 700 * 2 ** n)); }
  }
}

/* ---------- pages and the two arrows ---------- */
const PAGES = {};                                      // name -> {load(args), html(data, args), run?(data, args, main), nav, title}
const NAV = [["today", "Today", "Today"], ["ideas", "Opportunities", "Ideas"], ["rivals", "Rivals", "Rivals"], ["drivers", "Drivers", "Drivers"], ["charts", "Charts", "Charts"], ["investors", "Investors", "Investors"], ["sources", "Sources", "Sources"]];
const TRAIL = {a: [], i: -1, y: []};
let NOW = {}, TURN = 0;
const here = () => location.hash.replace(/^#\/?/, "") || "today";
function track() {
  const h = here(), t = TRAIL;
  if (t.a[t.i] === h) return false;
  if (t.a[t.i - 1] === h) { t.i--; paint(); return true; }
  if (t.a[t.i + 1] === h) { t.i++; paint(); return true; }
  t.a = [...t.a.slice(0, t.i + 1), h]; t.y.length = t.a.length; t.i++; paint(); return false;
  function paint() { $("#back").disabled = t.i < 1; $("#fwd").disabled = t.i >= t.a.length - 1; }
}
async function open(back) {
  const turn = ++TURN, [name, ...rest] = here().split("/"), args = rest.map(x => { try { return decodeURIComponent(x); } catch { return x; } }), P = PAGES[name] || PAGES.today, main = $("#main");
  $$("#nav a").forEach(a => a.dataset.p === (P.nav || name) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  hide(); let slow = setTimeout(() => { main.innerHTML = `<p class="wait" role="status">Loading…</p>`; }, 160), data;
  try { data = await P.load(args); } catch (e) { clearTimeout(slow); if (turn !== TURN) return; main.innerHTML = `<div class="empty"><h2>This page did not load.</h2><p>The desk did not answer. ${esc(e.message)}</p><p style="margin-top:12px"><button class="btn" type="button" data-act="again">Try again</button></p></div>`; return; }
  clearTimeout(slow); if (turn !== TURN) return;
  NOW = {P, args, data}; draw(); document.title = (P.title ? P.title(data, args) + " · " : "") + "Fund desk";
  scrollTo(0, back ? TRAIL.y[TRAIL.i] || 0 : 0); if (!back && track.go) main.focus({preventScroll: true}); track.go = 1;
}
function draw() { const {P, args, data} = NOW, main = $("#main"), y = scrollY; main.innerHTML = P.html(data, args); P.run?.(data, args, main); sorters(main); document.body.dataset.at = here(); if (scrollY !== y) scrollTo(0, y); }
addEventListener("hashchange", () => { const b = track(); open(b); });
addEventListener("scroll", () => { TRAIL.y[TRAIL.i] = scrollY; }, {passive: true});

/* settings a page keeps: data-set="name" data-v="value" */
const SET = ls.get("set", {});
const S = (k, d) => SET[k] ?? d;
function put(k, v) { SET[k] = v; ls.set("set", SET); }
document.addEventListener("click", e => {
  const a = e.target.closest("[data-set]"); if (a) { put(a.dataset.set, a.dataset.v); const id = a.dataset.set, v = a.dataset.v; draw(); $$(`[data-set="${CSS.escape(id)}"]`).find(b => b.dataset.v === v)?.focus({preventScroll: true}); return; }
  const b = e.target.closest("[data-act]"); if (b) { if (b.dataset.act === "again") open(true); else NOW.P?.act?.[b.dataset.act]?.(b, NOW.data, NOW.args); }
});
document.addEventListener("input", e => { const a = e.target.closest("[data-in]"); if (a) NOW.P?.act?.[a.dataset.in]?.(a, NOW.data, NOW.args); });
$("#back").innerHTML = ic("back"); $("#fwd").innerHTML = ic("fwd");
$("#back").onclick = () => TRAIL.i > 0 && history.back(); $("#fwd").onclick = () => TRAIL.i < TRAIL.a.length - 1 && history.forward();
$("#nav").innerHTML = NAV.map(([p, l, s]) => `<a href="#/${p}" data-p="${p}">${ic(p)}<span class="l">${l}</span><span class="s">${s}</span></a>`).join("");
if (matchMedia("(hover:hover)").matches) { let f = 0; addEventListener("pointermove", e => { if (!f) f = requestAnimationFrame(() => { f = 0; document.body.style.setProperty("--mx", e.clientX + "px"); document.body.style.setProperty("--my", e.clientY + "px"); }); }, {passive: true}); }

/* a table sorts by the header that is pressed */
function sorters(root) {
  for (const h of $$("th[data-sort]", root)) { h.tabIndex = 0; h.setAttribute("role", "columnheader"); const run = () => { const t = h.closest("table"), i = [...h.parentNode.children].indexOf(h), up = h.getAttribute("aria-sort") === "descending", b = t.tBodies[0], v = r => { const c = r.children[i], x = c.dataset.x ?? c.textContent; return x === "" || x === "–" ? null : isNaN(x) ? x : +x; };
    $$("th[aria-sort]", t).forEach(x => x.removeAttribute("aria-sort")); h.setAttribute("aria-sort", up ? "ascending" : "descending");
    b.append(...[...b.rows].sort((p, q) => { const x = v(p), y = v(q); return x === null ? 1 : y === null ? -1 : (typeof x === "string" ? x.localeCompare(y) : x - y) * (up ? 1 : -1); })); };
    h.onclick = run; h.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); run(); } }; }
}
/* small notes on hover or focus: data-tip */
{ const tip = $("#tip"); const show = e => { const a = e.target.closest?.("[data-tip]"); if (!a) return tip.hidden = true; tip.textContent = a.dataset.tip; tip.hidden = false; const r = a.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight; tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + "px"; tip.style.top = (r.top > h + 14 ? r.top - h - 8 : r.bottom + 8) + "px"; };
  document.addEventListener("pointerover", show); document.addEventListener("focusin", show); addEventListener("scroll", () => { tip.hidden = true; }, {passive: true}); }

/* ---------- search: a share, a driver, a story, or any word in the news ---------- */
const q = $("#q"), hits = $("#hits"); let NAMES = null, pick = -1;
function hide() { hits.hidden = true; q.setAttribute("aria-expanded", "false"); pick = -1; }
async function look() {
  const t = q.value.trim(); if (!t) return hide();
  NAMES ??= await ask("f_names"); if (q.value.trim() !== t) return;
  const w = t.toLowerCase(), rank = r => { const s = (r[0] || "").toLowerCase(), n = r[1].toLowerCase(); return s === w ? 0 : n.startsWith(w) || s.startsWith(w) ? 1 : n.includes(" " + w) ? 2 : n.includes(w) ? 3 : 9; };
  const S1 = NAMES.rows.map(r => [rank(r) + (r[4] ? 0 : .5), r]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0]).slice(0, 7), D1 = NAMES.drivers.filter(d => d[1].toLowerCase().includes(w)).slice(0, 3), N1 = t.length > 2 ? NAMES.notes.filter(n => n[1].toLowerCase().includes(w)).slice(0, 3) : [];
  hits.innerHTML = `<a class="word" role="option" href="#/search/${encodeURIComponent(t)}">Articles and filings about “${esc(t)}”</a>` + S1.map(([, r]) => `<a role="option" href="${SH(r[2])}">${esc(r[1])}<small>${esc(r[3] || "Outside this sector")}</small></a>`).join("") + D1.map(d => `<a role="option" href="#/driver/${d[0]}">${esc(d[1])}<small>Driver</small></a>`).join("") + N1.map(n => `<a role="option" href="#/note/${n[0]}">${esc(n[1])}<small>Story</small></a>`).join("");
  hits.hidden = false; q.setAttribute("aria-expanded", "true"); pick = -1;
}
q.addEventListener("input", look); q.addEventListener("focus", () => { ask("f_names").then(n => NAMES = n).catch(() => 0); if (q.value) look(); });
q.addEventListener("keydown", e => { const a = $$("a", hits); if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (!a.length) return; pick = (pick + (e.key === "ArrowDown" ? 1 : -1) + a.length) % a.length; a.forEach((x, i) => x.setAttribute("aria-selected", i === pick)); a[pick].scrollIntoView({block: "nearest"}); } else if (e.key === "Escape") hide(); });
$("#find").addEventListener("submit", e => { e.preventDefault(); const a = $$("a", hits), t = q.value.trim(); if (!t) return; const exact = NAMES?.rows.find(r => (r[0] || "").toLowerCase() === t.toLowerCase() || r[1].toLowerCase() === t.toLowerCase()); location.hash = pick >= 0 ? a[pick].getAttribute("href") : exact ? SH(exact[2]) : "#/search/" + encodeURIComponent(t); q.blur(); hide(); });
document.addEventListener("pointerdown", e => { if (!e.target.closest("#find")) hide(); });
addEventListener("keydown", e => { if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))) { e.preventDefault(); q.focus(); q.select(); } });
hits.addEventListener("click", () => { q.value = ""; });

/* ---------- charts ----------
   plot(box, {x: [dates], panes: [{h, lines: [{y, c, w, dash, name}], bars: [{y, c(i)}], candles: {o,h,l,c}, log, levels: [{y, t}], band: [a, b], fmt, zero, name}], read(i) -> html, marks: [{i, t, c}], label}) */
function plot(box, o) {
  const out = o.read ? box.previousElementSibling : null, n = o.x.length; let at = null, G = null;
  function ticks(a, b, log, k = 5) {
    if (log && b / a > 3) { const r = []; for (let e = Math.floor(Math.log10(a)); e <= Math.log10(b); e++) for (const m of b / a > 60 ? [1, 3] : [1, 2, 5]) { const v = m * 10 ** e; if (v >= a && v <= b) r.push(v); } if (r.length > 2) return r.length > 8 ? r.filter((_, i) => i % 2 === 0) : r; }
    const s = (b - a) / k, p = 10 ** Math.floor(Math.log10(s)), st = [1, 2, 2.5, 5, 10].map(m => m * p).find(m => m >= s) || s, r = []; for (let v = Math.ceil(a / st) * st; v <= b + 1e-9; v += st) r.push(+v.toPrecision(12)); return r;
  }
  function paint() {
    const W = box.clientWidth; if (!W || !n) return;
    const names = o.ends && W > 520, R = names ? 118 : 56, pw = W - R, bar = !!o.slots, X = i => bar ? pw * (i + .5) / n : n > 1 ? 1 + (pw - 2) * i / (n - 1) : pw / 2; let y0 = 8, s = ""; const P = [];
    for (const p of o.panes) {
      const v = []; for (const l of p.lines || []) for (const y of l.y) if (!none(y)) v.push(y); if (p.candles) { for (const y of p.candles.l) if (!none(y)) v.push(y); for (const y of p.candles.h) if (!none(y)) v.push(y); } for (const b of p.bars || []) for (const y of b.y) if (!none(y)) v.push(y); if (p.zero) v.push(0); for (const l of p.levels || []) if (l.fit) v.push(l.y);
      let a = p.min ?? Math.min(...v), b = p.max ?? Math.max(...v); if (!isFinite(a)) { a = 0; b = 1; } if (a === b) { a -= 1; b += 1; } const log = p.log && a > 0; if (p.min == null && !(p.zero && a === 0)) a = log ? a / 1.04 : a - (b - a) * .05; if (p.max == null && !(p.zero && b === 0)) b = log ? b * 1.04 : b + (b - a) * .05;
      const la = log ? Math.log(a) : a, lb = log ? Math.log(b) : b, top = y0, Y = y => top + p.h * (1 - ((log ? Math.log(y) : y) - la) / (lb - la)), f = p.fmt || big; P.push({Y, top, h: p.h, p});
      if (p.band) s += `<rect x="0" y="${Y(p.band[1])}" width="${pw}" height="${Y(p.band[0]) - Y(p.band[1])}" fill="#eef3fa"/>`;
      for (const t of p.ticks || ticks(a, b, log, p.h < 90 ? 2 : 5)) s += `<line class="gl" x1="0" x2="${pw}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${pw + 8}" y="${Y(t) + 4}">${f(t)}</text>`;
      if (p.zero && a < 0) s += `<line x1="0" x2="${pw}" y1="${Y(0)}" y2="${Y(0)}" stroke="#8b94a3" stroke-width="1.5"/>`;
      for (const l of p.levels || []) if (l.y > a && l.y < b) s += `<line x1="0" x2="${pw}" y1="${Y(l.y)}" y2="${Y(l.y)}" stroke="${l.c || "#4c535f"}" stroke-width="1.5" stroke-dasharray="5 5"/><text x="4" y="${Y(l.y) - 5}" style="fill:${l.c || "#4c535f"}">${esc(l.t)}</text>`;
      const bw = Math.max(1, Math.min(26, pw / n * .72)), bs = p.bars || []; bs.forEach((b, k) => { const w = bs.length > 1 ? Math.max(1, Math.min(20, pw / n * .8 / bs.length - 1)) : bw; b.y.forEach((y, i) => { if (none(y)) return; const x = X(i) - (bs.length > 1 ? (bs.length * (w + 1)) / 2 - k * (w + 1) : w / 2), z = Y(Math.max(a, 0)), t = Y(y); s += `<rect x="${x.toFixed(1)}" y="${Math.min(z, t).toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(1, Math.abs(z - t)).toFixed(1)}" rx="${w > 7 ? 2 : 0}" fill="${typeof b.c === "function" ? b.c(i) : b.c}"/>`; }); });
      if (p.candles) { const c = p.candles; for (let i = 0; i < n; i++) if (!none(c.c[i])) { const u = c.c[i] >= c.o[i], k = u ? "var(--up)" : "var(--dn)", x = X(i).toFixed(1); s += `<path d="M${x} ${Y(c.h[i]).toFixed(1)}V${Y(c.l[i]).toFixed(1)}" stroke="${k}" stroke-width="1"/><rect x="${(X(i) - bw / 2).toFixed(1)}" y="${Math.min(Y(c.o[i]), Y(c.c[i])).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, Math.abs(Y(c.o[i]) - Y(c.c[i]))).toFixed(1)}" fill="${k}"/>`; } }
      const ends = []; for (const l of p.lines || []) { let d = "", pen = false, last = null; l.y.forEach((y, i) => { if (none(y)) { if (!l.join) pen = false; return; } d += (pen ? "L" : "M") + X(i).toFixed(1) + " " + Y(y).toFixed(1); pen = true; last = i; }); if (l.step) d = d.replace(/L([\d.]+) ([\d.]+)/g, "H$1V$2"); if (l.fill && last !== null) { const i0 = l.y.findIndex(y => !none(y)); s += `<path d="${d}L${X(last).toFixed(1)} ${top + p.h}L${X(i0).toFixed(1)} ${top + p.h}Z" fill="${l.c}" opacity=".08"/>`; } s += `<path d="${d}" fill="none" stroke="${l.c}" stroke-width="${l.w || 2}" stroke-linejoin="round" stroke-linecap="round"${l.dash ? ` stroke-dasharray="${l.dash}"` : ""}/>`; if (names && l.name && last !== null) ends.push({y: Y(l.y[last]), l, x: X(last)}); }
      ends.sort((x, y) => x.y - y.y); for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 15); const over = ends.length ? ends.at(-1).y - (top + p.h) : 0; if (over > 0) for (let i = ends.length - 1; i >= 0; i--) ends[i].y = Math.min(ends[i].y, (ends[i + 1]?.y ?? top + p.h + 15) - 15);
      for (const e of ends) s += `<circle cx="${pw + 44}" cy="${e.y - 1}" r="4" fill="${e.l.c}"/><text x="${pw + 52}" y="${e.y + 4}" style="fill:var(--ink)">${esc(e.l.name)}</text>`;
      if (p.name) s += `<text x="2" y="${top + 11}" style="fill:var(--ink);font-weight:700;paint-order:stroke;stroke:#fff;stroke-width:4px">${esc(p.name)}</text>`;
      y0 += p.h + 20;
    }
    for (const m of o.marks || []) s += `<g data-tip="${esc(m.t)}"><circle cx="${X(m.i)}" cy="${m.y != null ? P[0].Y(m.y) : P[0].top + P[0].h - 7}" r="${m.r || 5}" fill="${m.c || "var(--yel)"}" stroke="${m.s || "#15181d"}" stroke-width="1.5"/></g>`;
    const H = y0 + 8, gap = o.tick || (n > 0 && o.x[0].length > 4 ? null : 1); let lastX = -99; const span = n > 1 && o.x[0].length >= 10 ? (new Date(o.x[n - 1]) - new Date(o.x[0])) / 864e5 : 0, name = i => { const d = o.x[i]; if (o.xt) return o.xt(i); return span > 1200 ? d.slice(0, 4) : MON[+d.slice(5, 7) - 1] + (span > 200 ? " " + d.slice(2, 4) : ""); };
    for (let i = 0; i < n; i++) { const d = o.x[i], pr = o.x[i - 1]; if (gap || !pr ? true : span > 1200 ? d.slice(0, 4) !== pr.slice(0, 4) : d.slice(0, 7) !== pr.slice(0, 7)) { if (!gap && !i) continue; const x = X(i); if (x - lastX < (o.tw || (span > 1200 ? 44 : 52)) || x > pw - 8 && !bar) continue; lastX = x; s += `<text x="${x < 24 && !bar ? 0 : x}" y="${H - 6}" text-anchor="${x < 24 && !bar ? "start" : "middle"}">${esc(name(i))}</text>`; } }
    box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(o.label || "Chart")}">${s}<g class="cx" hidden></g></svg>`; G = {X, P, pw, H, bar}; if (out) out.innerHTML = o.read(n - 1);
  }
  function move(i) { if (!G || i === at) return; at = i; const g = $(".cx", box); if (i === null) { g.setAttribute("hidden", ""); if (out) out.innerHTML = o.read(n - 1); return; } const x = G.X(i); let s = `<line x1="${x}" x2="${x}" y1="${G.P[0].top}" y2="${G.H - 22}" stroke="#15181d" stroke-width="1" stroke-dasharray="3 3"/>`; for (const p of G.P) for (const l of p.p.lines || []) if (!none(l.y[i])) s += `<circle cx="${x}" cy="${p.Y(l.y[i])}" r="4" fill="${l.c}" stroke="#fff" stroke-width="2"/>`; g.innerHTML = s; g.removeAttribute("hidden"); if (out) out.innerHTML = o.read(i); }
  const near = e => { const r = box.getBoundingClientRect(), x = e.clientX - r.left; return Math.max(0, Math.min(n - 1, G.bar ? Math.floor(x / G.pw * n) : Math.round(x / G.pw * (n - 1)))); };
  box.classList.add("plot"); box.tabIndex = 0; box.onpointermove = box.onpointerdown = e => G && move(near(e)); box.onpointerleave = e => e.pointerType !== "touch" && move(null);
  box.onkeydown = e => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); move(Math.max(0, Math.min(n - 1, (at ?? n - 1) + (e.key === "ArrowLeft" ? -1 : 1)))); } };
  paint(); const ro = new ResizeObserver(() => { if (!box.isConnected) return ro.disconnect(); if (box.clientWidth !== ro.w) { ro.w = box.clientWidth; paint(); } }); ro.w = box.clientWidth; ro.observe(box);
}
const PLOT = (id, h) => `<div class="read" id="${id}r" aria-live="off"></div><div id="${id}" style="min-height:${h}px"></div>`;

/* averages and Wilder's RSI, worked out here from the closes the desk sent */
const sma = (c, k) => { let s = 0, m = 0; return c.map((x, i) => { s += x ?? 0; m += x != null; if (i >= k) { s -= c[i - k] ?? 0; m -= c[i - k] != null; } return i >= k - 1 && m === k ? s / k : null; }); };
const rsi = (c, k = 14) => { let u = 0, d = 0; return c.map((x, i) => { if (!i) return null; const g = x - c[i - 1], up = Math.max(g, 0), dn = Math.max(-g, 0); if (i <= k) { u += up / k; d += dn / k; return i === k ? 100 - 100 / (1 + u / (d || 1e-9)) : null; } u = (u * (k - 1) + up) / k; d = (d * (k - 1) + dn) / k; return 100 - 100 / (1 + u / (d || 1e-9)); }); };
