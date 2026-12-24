/* Rivals: you against the other funds that are measured against the same benchmark. Whole fund, then sector, then share, then every single trade. */
"use strict";
const FC = ["--f1", "--f2", "--f3", "--f4", "--f5", "--f6"], fc = i => `var(${FC[i]})`;
const fnd = (f, i) => `<span class="fnd" style="--c:${fc(i)}">${esc(f.me ? "You (" + f.name + ")" : f.name)}</span>`;
const DID = {N: "Bought, new", X: "Sold all", A: "Added", T: "Cut"};
const gapOK = v => v.flat ?? .1;

/* what a different weight earned in month p: (weight at the start less the benchmark's) x (the share's return less the benchmark's) */
function earned(v, k, p, other) {
  const ps = [v.start, ...v.months], q0 = ps[ps.indexOf(p) - 1], w = v.w[k]?.[q0], r = v.r[p], m = v.bench.month[p], o = other ? v.w[other]?.[q0] : v.b[q0], out = {};
  if (!w || !o || m == null || !r) return null;
  for (const i of new Set([...Object.keys(w), ...Object.keys(o)])) if (r[i] != null) out[i] = ((w[i] || 0) - (o[i] || 0)) * (r[i] - m);
  return out;
}
function total(v, k, ps, other) { const out = {}; let n = 0; for (const p of ps) { const e = earned(v, k, p, other); if (!e) continue; n++; for (const i in e) out[i] = (out[i] || 0) + e[i]; } return {m: out, n}; }
const net = (v, k, ps, i) => { let c = null, cr = 0, codes = []; for (const p of ps) { const x = v.mv[k]?.[p]?.m?.[i]; if (!x) continue; codes.push(x[0]); cr += x[2] || 0; c = 1; } return c ? {codes, cr} : null; };
/* typed holdings, if any, stand beside the last file as "today" */
function typed() { const u = ls.get("updates", {})[FUND]; return u?.w && Object.keys(u.w).length ? u : null; }

const heat = (x, max, kind) => { if (none(x) || Math.abs(x) < (kind === "gap" ? .05 : .5)) return ""; const a = Math.min(.5, .08 + .42 * Math.abs(x) / max).toFixed(2); return `background:rgba(${kind === "gap" ? (x > 0 ? "11,87,194" : "226,140,0") : x > 0 ? "10,122,61" : "194,42,28"},${a})`; };
const SP = [["1", "Last month"], ["3", "3 months"], ["6", "6 months"], ["12", "1 year"], ["20", "All 20 months"]];

function race(v, ps) {                                  // month by month, each fund's return less the benchmark's, compounded
  return v.funds.map((f, i) => { let a = 1, b = 1, on = false; const y = [0, ...ps.map(p => { const x = f.nav?.[p], m = v.bench.month[p]; if (x == null || m == null) return on ? null : null; on = true; a *= 1 + x / 100; b *= 1 + m / 100; return 100 * (a / b - 1); })]; return {f, i, y, n: y.filter(x => x != null).length - 1, end: y.at(-1), own: 100 * (a - 1), bm: 100 * (b - 1)}; }).filter(x => x.n > 0);
}
const spanOf = (v, k) => v.months.slice(-Number(k));

function rivalText(v, ps, R) {                          // the three sentences a manager reads first
  const me = R.find(x => x.f.me), best = by(R.filter(x => !x.f.me && x.n === ps.length && x.f.files), x => -x.end)[0], out = [], nm = i => esc(v.nm[i] || v.rows[i][1]);
  if (!me) return "";
  const t = total(v, me.f.key, ps), top = Object.entries(t.m).sort((a, b) => b[1] - a[1]), per = ps.length === 1 ? "Last month" : `Over ${ps.length} months to ${mon(ps.at(-1))}`;
  out.push(`${per} your fund returned ${pc(me.own)} after costs, ${Math.abs(me.end) < .05 ? "level with" : `<b class="${tone(me.end)}">${num(Math.abs(me.end))}% ${me.end > 0 ? "ahead of" : "behind"}</b>`} the benchmark.`);
  if (top.length > 4) out.push(`What helped most: ${list(top.slice(0, 3).map(([i, x]) => `${sh(v.rows[i][3], v.nm[i] || v.rows[i][1])} (${sg(x / 100, 2)}%)`))}. What hurt most: ${list(top.slice(-3).reverse().map(([i, x]) => `${sh(v.rows[i][3], v.nm[i] || v.rows[i][1])} (${sg(x / 100, 2)}%)`))}.`);
  if (best) { const d = Object.entries(total(v, best.f.key, ps, me.f.key).m).sort((a, b) => b[1] - a[1]).slice(0, 3); out.push(best.end > me.end ? `${esc(best.f.name)} did best, ${num(best.end - me.end)} points ahead of you. Most of that gap came from ${list(d.map(([i, x]) => `${nm(i)} (${sg(x / 100, 2)}%)`))}.` : `You did better than every rival we can compare over this period. ${esc(best.f.name)} came closest.`); }
  return out.map(x => `<p>${x}</p>`).join("");
}

/* the tree: whole fund, sectors, shares. Side by side = one column a fund; month by month = one column a month for one fund */
function grid(v) {
  const how = S("rv.how", "side"), what = S("rv.what", "gap"), ps = spanOf(v, S("rv.span", "6")), F = v.funds.filter(f => f.files), pick = F.find(f => f.key === S("rv.fund", F[0].key)) || F[0], end = v.months.at(-1), T = typed();
  const months = how === "months", cols = months ? ps.map(p => ({p, k: pick.key, t: mon(p).replace(" 20", " ")})) : F.map(f => ({k: f.key, f, i: v.funds.indexOf(f)}));
  const val = (c, i) => {
    if (what === "earn") return c._e ??= months ? (earned(v, c.k, c.p) || 0) : total(v, c.k, ps), months ? (c._e ? c._e[i] ?? 0 : null) : c._e.n ? c._e.m[i] ?? 0 : null;
    if (what === "moves") { const x = net(v, c.k, months ? [c.p] : ps, i); return x ? x.cr : null; }
    const p = months ? c.p : end, w = v.w[c.k]?.[p]; if (!w) return null; const x = !months && c.f.me && T ? T.w[v.rows[i][3]] || 0 : w[i] || 0; return what === "gap" ? x - (v.b[p]?.[i] || 0) : x;
  };
  const SG = {}; v.rows.forEach((r, i) => { if (!r[3]) return; const any = cols.some(c => { const x = val(c, i); return x && Math.abs(x) >= (what === "earn" ? .5 : .02); }); if (any) (SG[r[2] || "Other"] ??= []).push(i); });
  const add = (c, ids) => { const a = ids.map(i => val(c, i)).filter(x => x != null); return a.length ? sum(a) : null; };
  const segs = Object.entries(SG).map(([s, ids]) => [s, ids, Math.max(...cols.map(c => Math.abs(add(c, ids) || 0)))]).sort((a, b) => b[2] - a[2]), mx1 = Math.max(1, ...segs.map(s => s[2])), mx2 = Math.max(1, ...segs.flatMap(([, ids]) => ids.flatMap(i => cols.map(c => Math.abs(val(c, i) || 0))))), open = new Set(S("rv.open", []));
  const f = x => what === "earn" ? sg(x / 100, 2) : what === "moves" ? (Math.abs(x) < .5 ? "0" : sg(x, 0)) : what === "gap" ? sg(x, 2) : num(x, 2), kind = what === "gap" || what === "w" ? "gap" : "pl";
  const td = (x, mx, c, i) => { const m = what === "moves" && i != null ? net(v, c.k, months ? [c.p] : ps, i) : null; return `<td class="cell" style="${what === "w" ? "" : heat(x, mx, kind)}"${m ? ` data-tip="${m.codes.map(k => DID[k]).join(", then ")}"` : ""}>${x == null ? "–" : (what === "gap" || what === "w") && Math.abs(x) < .005 ? "0" : f(x)}</td>`; };
  const all = v.rows.map((_, i) => i).filter(i => v.rows[i][3]), whole = what === "earn" ? cols.map(c => add(c, all)) : null, real = what === "earn" ? cols.map(c => { const g = v.funds.find(z => z.key === c.k), q = months ? [c.p] : ps.filter(p => earned(v, c.k, p)), a = q.reduce((s, p) => s + ((g.nav[p] ?? NaN) - v.bench.month[p]) * 100, 0); return a; }) : null;
  const head = `<thead><tr><th>${months ? "Sector, then share" : "Sector, then share"}</th>${cols.map(c => `<th${c.f ? "" : ' class="nw"'}>${c.f ? fnd(c.f, c.i) + (c.f.me && T && what !== "earn" && what !== "moves" ? `<br><small>typed ${esc(day(T.on || ""))}</small>` : "") : c.t}</th>`).join("")}${!months && (what === "gap" || what === "w") ? "<th>Benchmark</th>" : ""}</tr></thead>`;
  const extra = i => !months && (what === "gap" || what === "w") ? `<td class="mut">${num(typeof i === "number" ? v.b[end]?.[i] || 0 : sum(i.map(j => v.b[end]?.[j] || 0)), 2)}</td>` : "";
  const body = (whole ? `<tr class="sum"><td>All positions</td>${whole.map(x => td(x, 400, {}, null)).join("")}</tr><tr><td class="mut">Fund's return less benchmark's</td>${real.map(x => `<td>${none(x) ? "–" : sg(x / 100, 2)}</td>`).join("")}</tr>` : "") + segs.map(([s, ids]) => `<tr><td><button type="button" data-act="seg" data-s="${esc(s)}" aria-expanded="${open.has(s)}">${ic("fwd")}${esc(s)}</button> <small class="mut">${ids.length}</small></td>${cols.map(c => td(add(c, ids), mx1, c, null)).join("")}${extra(ids)}</tr>` + (open.has(s) ? ids.map(i => [i, Math.max(...cols.map(c => Math.abs(val(c, i) || 0)))]).sort((a, b) => b[1] - a[1]).map(([i]) => `<tr class="kid"><td><a href="#/rivals/share/${esc(v.rows[i][3])}">${esc(v.nm[i] || v.rows[i][1])}</a></td>${cols.map(c => td(val(c, i), mx2, c, i)).join("")}${extra(i)}</tr>`).join("") : "")).join("");
  const SAY = {gap: `Weight in the fund less weight in the benchmark, in percentage points${months ? ", at each month end" : `, at the end of ${mon(end)}`}. Blue is above the benchmark, amber below.`, earn: `What each position added to or took from the fund against its benchmark${months ? " in that month" : ", summed over the period"}, in per cent of the fund. The last line shows what the fund really did; the difference is cash, costs and trades inside the month.`, moves: `Money put in or taken out${months ? " that month" : ", summed over the period"}, in ₹ crore, counted from the number of shares held. A weight that moved only with the price is not a trade.`, w: `Share of the fund, in per cent${months ? ", at each month end" : `, at the end of ${mon(end)}`}.`};
  return `<div class="sh"><h2>Sector by sector, share by share</h2><span class="push">${seg("rv.how", [["side", "Side by side"], ["months", "Month by month"]], how)}</span><p>${SAY[what]} Open a sector to see its shares. Open a share to see every fund's record in it.</p></div>
  <div class="pills" style="margin-bottom:12px;gap:12px">${seg("rv.what", [["gap", "Above or below benchmark"], ["earn", "Won or lost"], ["moves", "Bought or sold"], ["w", "Weight"]], what)}${months || what === "earn" || what === "moves" ? seg("rv.span", SP, S("rv.span", "6")) : ""}${months ? `<label>Fund <select class="inp" data-in="fund">${F.map(f => `<option value="${esc(f.key)}"${f === pick ? " selected" : ""}>${esc(f.me ? "You (" + f.name + ")" : f.name)}</option>`).join("")}</select></label>` : ""}<button type="button" class="pill" data-act="allseg">${open.size ? "Close all sectors" : "Open all sectors"}</button></div>
  <div class="tw stick"><table class="tree">${head}<tbody>${body || `<tr><td colspan="9">Nothing to show for this period.</td></tr>`}</tbody></table></div>`;
}

/* every trade, one month at a time */
function diary(v) {
  const F = v.funds.filter(f => f.files), p = v.months.includes(S("rv.month", "")) ? S("rv.month", "") : v.months.at(-1), me = F[0], cnt = {};
  for (const f of F) for (const [i, x] of Object.entries(v.mv[f.key]?.[p]?.m || {})) { const s = x[0] === "N" || x[0] === "A" ? 1 : -1; (cnt[i] ??= []).push([f, s]); }
  const crowd = Object.entries(cnt).map(([i, a]) => [i, a.filter(x => x[1] > 0), a.filter(x => x[1] < 0)]), same = crowd.filter(([, b, s]) => (b.length >= 3 && !s.length) || (s.length >= 3 && !b.length)), against = crowd.filter(([, b, s]) => (b.length === 1 && b[0][0].me && s.length >= 2) || (s.length === 1 && s[0][0].me && b.length >= 2));
  const nm = i => sh(v.rows[i][3], v.nm[i] || v.rows[i][1]);
  const col = f => { const m = v.mv[f.key]?.[p]; if (!m) return `<div><h3>${fnd(f, v.funds.indexOf(f))}</h3><p class="mut" style="margin-top:6px">${v.w[f.key]?.[p] ? "First file we hold, so no trades can be worked out." : "No file for this month."}</p></div>`; const e = Object.entries(m.m).filter(([i]) => v.rows[i][3]).sort((a, b) => Math.abs(b[1][3] ?? 0) - Math.abs(a[1][3] ?? 0)), late = m.from && v.months.indexOf(p) - v.months.indexOf(m.from) > 1;
    return `<div><h3>${fnd(f, v.funds.indexOf(f))}</h3><p class="mut" style="font-size:14px">${plur(e.length, "trade")}${late ? `, over two months since ${mon(m.from)}` : ""}</p><ul class="list" style="margin-top:8px">${["N", "X", "A", "T"].flatMap(k => e.filter(x => x[1][0] === k)).slice(0, S("rv.long", "") ? 99 : 9).map(([i, x]) => `<li style="padding:8px 0 6px;display:flex;gap:10px;align-items:baseline"><i class="tag t-${x[0] === "N" || x[0] === "A" ? "up" : "dn"}">${DID[x[0]]}${x[0] === "A" || x[0] === "T" ? " " + num(Math.abs(x[1]), 0) + "%" : ""}</i><span style="flex:1;min-width:0">${nm(i)}</span><span class="nw mut">${x[2] == null ? "" : "₹" + num(Math.abs(x[2]), Math.abs(x[2]) < 10 ? 1 : 0) + " cr"}</span></li>`).join("") || `<li class="mut" style="padding:8px 0">No trades.</li>`}</ul></div>`; };
  return `<div class="sh"><h2>Every trade, month by month</h2><span class="push"><label>Month <select class="inp" data-in="month">${[...v.months].reverse().map(m => `<option value="${m}"${m === p ? " selected" : ""}>${mon(m)}</option>`).join("")}</select></label></span><p>Counted from the number of shares in each fund's file, corrected for splits and bonuses. Amounts are the shares traded at the month's average price.</p></div>
  ${same.length ? `<p><b>Moving together:</b> ${same.map(([i, b, s]) => `${nm(i)} (${(b.length || s.length)} funds ${b.length ? "bought" : "sold"})`).join(", ")}.</p>` : ""}${against.length ? `<p><b>You went the other way:</b> ${against.map(([i, b, s]) => `${nm(i)} (you ${b.some(x => x[0].me) ? "bought" : "sold"}, ${plur(b.some(x => x[0].me) ? s.length : b.length, "rival")} ${b.some(x => x[0].me) ? "sold" : "bought"})`).join(", ")}.</p>` : ""}
  <div class="diary" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:26px;margin-top:16px">${F.map(col).join("")}</div><p style="margin-top:12px"><button type="button" class="pill" data-set="rv.long" data-v="${S("rv.long", "") ? "" : "1"}">${S("rv.long", "") ? "Show fewer" : "Show every trade"}</button></p>`;
}

const RSRC = v => [["Holdings and share counts", `Each fund house's own monthly portfolio file, ${mon(v.months[0])} to ${mon(v.months.at(-1))}`, null, "filed"], ["Fund returns", `AMFI net asset values, direct plan, after costs, to ${v.ret_on}`, "https://www.amfiindia.com/net-asset-value/nav-history", "filed"], ["Share returns", "NSE closing prices, adjusted for splits and bonuses", "https://www.nseindia.com/all-reports", "filed"], ["Benchmark weights and won or lost", "NSE's members, prices and free float; the sums are ours", null, "ours"]];
async function versus() { const v = await ask("f_rivals"); if (!v.nm) { const n = await ask("f_names"), m = new Map(n.rows.map(r => [r[2], r[1]])); v.nm = v.rows.map(r => m.get(r[3]) || r[1]); } return v; }

PAGES.rivals = {
  title: () => "Rivals",
  async load(a) { const v = await versus(); if (a[0] === "share") return {v, one: await ask("f_share", {isin: a[1]})}; return {v}; },
  html(d, a) {
    const v = d.v; if (d.one) return d.one.found ? `<div class="head"><div><h1>${esc(d.one.name)}: every fund, every month</h1><p>${esc(d.one.seg || "")}. How much each transport fund held, when it traded, and what that won or lost against the benchmark. ${more(SH(d.one.isin), "Everything about " + esc(d.one.name))}</p></div></div>${PLOT("wts", 330)}<div style="margin-top:20px">${shareGrid(d.one.months, 1)}</div>` : `<div class="empty">No transport fund's file names this share.</div>`;
    const ps = spanOf(v, S("rv.span", "6")), R = race(v, ps), tbl = v.funds.map((f, i) => { const x = R.find(r => r.i === i), t = f.months.length, w = v.months.filter(p => f.nav?.[p] != null && v.bench.month[p] != null), ahead = w.filter(p => f.nav[p] > v.bench.month[p]).length; return `<tr><td>${fnd(f, i)}</td><td class="l">${esc(f.who?.[0]?.name || "–")}${f.who?.[0]?.since ? ` <small class="mut">since ${mon(f.who[0].since)}</small>` : ""}</td><td data-x="${f.size ?? ""}">₹${num(f.size, 0)} cr</td>${[1, 3, 5, 10].map(y => { const q = f.ret?.[y], b = v.bench.ret[y]; return `<td data-x="${q ?? ""}">${none(q) ? "–" : `${num(q)}% <small class="${tone(q - b)}">${sg(q - b)}</small>`}</td>`; }).join("")}<td data-x="${ahead / (w.length || 1)}">${w.length ? `${ahead} of ${w.length}` : "No file"}</td></tr>`; }).join("");
    return `<div class="head"><div><h1>You against the other transport funds</h1><p>Only funds measured against ${esc(v.bench.name)}. ${v.funds.length - 1} rivals; ${v.funds.filter(f => !f.files && !f.me).map(f => esc(f.name)).join(", ") || "none"} ${v.funds.some(f => !f.files && !f.me) ? "publishes returns, but its holdings are not in our files yet" : ""}.</p></div><div>${more("#/holdings", typed() ? "Your typed holdings are in use" : "Type in your holdings of today")}</div></div>
    <section><div class="sh"><h2>The whole fund</h2><span class="push">${seg("rv.span", SP, S("rv.span", "6"))}</span></div><div class="two" style="margin-top:0"><div>${PLOT("race", 330)}</div><div class="prose" style="font-size:16px">${rivalText(v, ps, R)}</div></div>
    <div class="tw" style="margin-top:18px"><table><thead><tr><th>Fund</th><th class="l">Manager</th><th data-sort>Size</th><th data-sort>1 year</th><th data-sort>3 years</th><th data-sort>5 years</th><th data-sort>10 years</th><th data-sort>Months ahead of benchmark</th></tr></thead><tbody>${tbl}<tr class="mut"><td>Benchmark</td><td class="l">${esc(v.bench.name)}</td><td></td>${[1, 3, 5, 10].map(y => `<td>${num(v.bench.ret[y])}%</td>`).join("")}<td></td></tr></tbody></table></div><p class="src" style="margin-top:8px">Returns a year to ${esc(v.ret_on)}, direct plan, after costs. The small figure is the gap to the benchmark in points.</p>
    <details style="margin-top:10px"><summary class="b" style="cursor:pointer">Month by month: each fund's return less the benchmark's</summary><div class="tw stick" style="margin-top:10px"><table><thead><tr><th>Fund</th>${v.months.map(p => `<th>${mon(p).replace(" 20", " ")}</th>`).join("")}</tr></thead><tbody>${v.funds.map((f, i) => `<tr><td>${fnd(f, i)}</td>${v.months.map(p => { const x = f.nav?.[p] == null || v.bench.month[p] == null ? null : f.nav[p] - v.bench.month[p]; return `<td class="cell" style="${heat(x == null ? null : x * 100, 250, "pl")}">${sg(x)}</td>`; }).join("")}</tr>`).join("")}<tr><td class="mut">Benchmark's own return</td>${v.months.map(p => `<td class="mut">${sg(v.bench.month[p])}</td>`).join("")}</tr></tbody></table></div></details></section>
    <section class="sec">${grid(v)}</section><section class="sec">${diary(v)}</section>${srcs(RSRC(v))}`;
  },
  run(d, a, m) {
    if (d.one) {
      if (!d.one.found) return; const g = d.one.months, F = g.funds.map((f, i) => ({f, i})).filter(x => x.f.me || x.f.w.some(w => w)), px = g.r.reduce((a, r) => [...a, a.at(-1) * (1 + (r || 0) / 100)], [100]).slice(1);
      const tw = $(".tw", m); if (tw) tw.scrollLeft = tw.scrollWidth;
      const W = F.map(({f}) => f.w.map((w, j) => w)); plot($("#wts"), {x: g.months, xt: j => mon(g.months[j]).replace(" 20", " "), tw: 58, tick: 1, ends: true, label: "Weight of this share in each fund by month", panes: [
        {h: 220, name: "Weight, % of each fund", min: 0, fmt: x => num(x, 0) + "%", lines: [{y: g.b, c: "#8b94a3", w: 2, dash: 1, name: "Benchmark"}, ...F.map(({f, i}, n) => ({y: W[n], c: fc(i), w: f.me ? 4 : 2, name: f.me ? "You" : f.name}))]},
        {h: 70, name: "The share's price, start = 100", lines: [{y: px, c: "var(--ink)", w: 1.5}], fmt: x => num(x, 0)}],
        read: j => `<b>${mon(g.months[j])}</b>` + F.map(({f, i}, n) => { const x = f.x[j]; return W[n][j] == null ? "" : `<span><i style="background:${fc(i)}"></i>${esc(f.me ? "You" : f.name)} <b>${num(W[n][j], 2)}%</b>${x ? ` ${x[0] === "N" ? "bought in" : x[0] === "X" ? "sold out" : (x[1] > 0 ? "added " : "cut ") + num(Math.abs(x[1]), 0) + "%"}` : ""}</span>`; }).join("") + `<span class="mut">Benchmark ${num(g.b[j], 2)}%</span>`});
      return;
    }
    const v = d.v, ps = spanOf(v, S("rv.span", "6")), R = race(v, ps);
    plot($("#race"), {x: [ps.length ? "" : "", ...ps], xt: i => i ? mon(ps[i - 1]).replace(" 20", " ") : "Start", tw: 58, tick: 1, ends: true, label: "Each fund's return against the benchmark", panes: [{h: 270, zero: true, fmt: x => sg(x, 0) + "%", name: "Ahead of or behind the benchmark", lines: [...R].reverse().map(r => ({y: r.y, c: fc(r.i), w: r.f.me ? 4 : 2, name: r.f.me ? "You" : r.f.name}))}], read: i => (i ? `<b>${mon(ps[i - 1])}</b> ` : "<b>Start</b> ") + R.map(r => `<span><i style="background:${fc(r.i)}"></i>${esc(r.f.me ? "You" : r.f.name)} <b>${pc(r.y[i])}</b></span>`).join("")});
  },
  act: {
    seg(b) { const o = new Set(S("rv.open", [])); o.has(b.dataset.s) ? o.delete(b.dataset.s) : o.add(b.dataset.s); put("rv.open", [...o]); draw(); $(`[data-act="seg"][data-s="${CSS.escape(b.dataset.s)}"]`)?.focus({preventScroll: true}); },
    allseg(b, d) { put("rv.open", S("rv.open", []).length ? [] : [...new Set(d.v.rows.map(r => r[2] || "Other"))]); draw(); },
    fund(s) { put("rv.fund", s.value); draw(); }, month(s) { put("rv.month", s.value); draw(); },
  },
};

/* one share, every fund, every month: used on the share page and under Rivals */
function shareGrid(g, full) {
  if (!g) return `<div class="empty">No transport fund's file names this share, and it is not in the benchmark.</div>`;
  const n = full ? g.months.length : 8, a = g.months.length - n, ms = g.months.slice(a), pre = (arr, j) => j + a > 0 ? arr[j + a - 1] : null, F = g.funds.filter(f => f.w.some(x => x));
  const row = (f, i) => { const W = f.w.slice(a); let won = 0, k = 0; const cells = W.map((w, j) => { const x = f.x[j + a], b = g.b[j + a] || 0, w0 = pre(f.w, j), b0 = pre(g.b, j), r = g.r[j + a], m = g.m[j + a], e = w0 == null || b0 == null || r == null || m == null ? null : (w0 - b0) * (r - m); if (e != null) { won += e; k++; } return `<td class="cell" style="${w == null ? "" : heat(w - b, 5, "gap")}">${w == null ? `<span class="mut">no file</span>` : `<b>${num(w, 2)}</b>${x ? `<br><i class="tag t-${x[0] === "N" || x[0] === "A" ? "up" : "dn"}" style="margin:0">${x[0] === "N" ? "New" : x[0] === "X" ? "Sold all" : sg(x[1], 0) + "%"}</i>` : ""}`}</td>`; }).join(""); return `<tr><td><span class="fnd" style="--c:${fc(i)}">${f.me ? "You" : esc(f.name)}</span></td>${cells}<td class="${tone(won, 1)}"><b>${k ? sg(won / 100, 2) + "%" : "–"}</b></td></tr>`; };
  return `<div class="tw stick"><table><thead><tr><th>Weight, % of fund</th>${ms.map(m => `<th>${mon(m).replace(" 20", " ")}</th>`).join("")}<th>Won or lost</th></tr></thead><tbody>${g.funds.map((f, i) => F.includes(f) || f.me ? row(f, i) : "").join("")}<tr><td class="mut">Benchmark</td>${g.b.slice(a).map(x => `<td class="mut">${num(x, 2)}</td>`).join("")}<td></td></tr><tr><td class="mut">Share's return, month</td>${g.r.slice(a).map(x => `<td class="${tone(x)}">${sg(x)}%</td>`).join("")}<td></td></tr></tbody></table></div>
  <p class="src" style="margin-top:8px">Blue is above the benchmark's weight, amber below. The tag is the change in the number of shares that month. Won or lost is against the benchmark, in per cent of the fund, over the months shown.</p>${srcs(g.src)}`;
}
