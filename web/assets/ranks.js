/* Rankings and NAV (VIEW.ranks, figures from ranks.py): the fund's place among funds of its own kind over ten spans, how that place moved, and what each fund's ride was like. */
"use strict";
{
const {$, $$, esc, none, num, sg, pc, pct, big, tone, mon, day, plur, list, use, link, srcs, more, seg, chips, tg, box, table, heat, fc, empty, asked, ask, S, put, VIEW, plot, PLOT} = INS;
const {svg, nice} = CASEBOOK, {fit} = QUANT;
const nth = n => n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
const rs0 = v => none(v) ? "–" : `₹${Math.round(v).toLocaleString("en-IN")}`, nav = v => none(v) ? "–" : `₹${num(v, v < 100 ? 4 : 3)}`;
const YR = new Set(["2y", "3y", "5y", "10y"]), dot = i => `<i class="rdt" style="background:${fc(i)}"></i>`;
const who = (d, i) => `${dot(i)}<span${d.funds[i].me ? ' class="rme"' : ""}>${esc(d.funds[i].name)}</span>`;
const count = (d, s) => d.funds.filter(f => !none(f.ret[s])).length;
const pick1 = (d, k, w, opts) => { const o = opts.filter(x => x[2] !== 0), v = S(k, w); return o.some(x => x[0] === v) ? v : o.some(x => x[0] === w) ? w : o[0]?.[0]; };

/* ---------- the league: one column a span, best at the top ---------- */
function league(d) {
  const G = d.spans.map(([s, w]) => [s, w, d.funds.map((f, i) => [f.ret[s], i]).filter(x => !none(x[0])).sort((a, b) => b[0] - a[0])]).filter(g => g[2].length > 1 && g[2].some(x => x[1] === d.me)), n = Math.max(...G.map(g => g[2].length));
  return `<div class="rlg" tabindex="0" role="region" aria-label="Place of each fund over each span"><table><thead><tr><th>Place</th>${G.map(g => `<th data-tip="From the close of ${esc(d.start[g[0]])} to ${esc(g[0] === "win" ? d.win.to : d.on)}">${esc(g[1])}<small>from ${esc(d.start[g[0]])}${g[0] === "win" && d.win.to !== d.on ? `<br>to ${esc(d.win.to)}` : ""}</small></th>`).join("")}</tr></thead><tbody>${Array.from({length: n}, (_, r) => `<tr><th>${nth(r + 1)}</th>${G.map(([s, w, L]) => { const x = L[r]; return x ? `<td class="${x[1] === d.me ? "me" : ""}" data-tip="${esc(d.funds[x[1]].name)}, ${esc(w)}: ${pc(x[0], 2)}${YR.has(s) ? " a year" : ""}"><span>${x[1] === d.me ? "" : dot(x[1])}${esc(d.funds[x[1]].name)}</span><b>${pc(x[0])}</b></td>` : `<td class="no"></td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
}

/* ---------- the big table ---------- */
function bigTable(d) {
  const mx = s => Math.max(1, ...d.funds.map(f => Math.abs((f.ret[s] ?? d.bench.ret[s] ?? 0) - (d.bench.ret[s] ?? 0))));
  const row = (name, ret, i) => `<tr${i === d.me ? ' class="rown"' : i == null ? ' class="mut"' : ""}><td>${name}</td>${d.spans.map(([s]) => { const v = ret?.[s], b = d.bench.ret?.[s]; return `<td class="num" data-x="${v ?? ""}"${i == null || none(b) ? "" : ` style="${heat(none(v) ? null : v - b, mx(s))}"`}>${pc(v)}${i == null ? "" : `<small>${none(d.funds[i].rank[s]) ? "too young" : count(d, s) < 2 ? "only one this old" : `${nth(d.funds[i].rank[s])} of ${count(d, s)}`}</small>`}</td>`; }).join("")}${i == null ? "<td></td>" : `<td class="num" data-x="${d.funds[i].life ?? ""}">${pc(d.funds[i].life)}<small>from ${mon(d.funds[i].from)}</small></td>`}</tr>`;
  return table(`<th>Fund</th>${d.spans.map(([s, w]) => `<th class="num" data-sort>${esc(w)}${YR.has(s) ? ", a year" : ""}<small>${s === "win" ? `${esc(d.win.from)} to ${esc(d.win.to)}` : `from ${esc(d.start[s])}`}</small></th>`).join("")}<th class="num" data-sort>Since it began, a year</th>`, d.funds.map((f, i) => row(who(d, i), f.ret, i)).join("") + (Object.values(d.mid).some(v => !none(v)) ? row("Middle fund", d.mid) : "") + (d.b ? row(esc(d.bench.name || "Benchmark"), d.bench.ret) : ""), "rbig");
}

/* ---------- growth ---------- */
const RNG = [["win", "Your span"], ["3m", "3 months"], ["6m", "6 months"], ["1y", "1 year"], ["3y", "3 years"], ["5y", "5 years"], ["10y", "10 years"], ["all", "Longest"]];
function growth(d, el) {
  const s = pick1(d, "k.span", "3y", RNG.map(r => [...r, r[0] === "all" || !none(d.funds[d.me].ret[r[0]]) ? 1 : 0])), way = S("k.way", "sum"), a = s === "all" ? d.x[0] : (d.spans.find(x => x[0] === s), new Date(d.at)), from = s === "all" ? d.x[0] : s === "win" ? d.win.a : (() => { const t = new Date(d.at + "T00:00Z"), m = {"3m": 3, "6m": 6, "1y": 12, "3y": 36, "5y": 60, "10y": 120}[s]; const day0 = t.getUTCDate(); t.setUTCDate(1); t.setUTCMonth(t.getUTCMonth() - m); t.setUTCDate(Math.min(day0, new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 0)).getUTCDate())); return t.toISOString().slice(0, 10); })();
  let k = d.x.findLastIndex(x => x <= from); if (k < 0) k = 0; const z = s === "win" ? Math.max(k + 2, d.x.findLastIndex(x => x <= d.win.z) + 1) : d.x.length, x = d.x.slice(k, z), L = d.funds.map((f, i) => ({f, i, y: d.y[i].slice(k, z)})).filter(o => !none(o.y[0])), young = d.funds.filter((f, i) => none(d.y[i][k]));
  const B = d.b && !none(d.b[k]) ? d.b.slice(k, z) : null, g = y => y.map(v => none(v) ? null : 100 * v / y[0]), gb = B && g(B), rel = way === "gap" && gb;
  const line = y => { const v = g(y); return rel ? v.map((q, j) => none(q) || none(gb[j]) ? null : 100 * (q / gb[j] - 1)) : v; }, D = L.map(o => ({...o, v: line(o.y)}));
  const lines = [...(gb && !rel ? [{y: gb, c: "var(--dim)", w: 2, dash: "5 4", name: "Benchmark"}] : []), ...D.filter(o => !o.f.me).map(o => ({y: o.v, c: fc(o.i), w: 1.75, name: o.f.name})), ...D.filter(o => o.f.me).map(o => ({y: o.v, c: fc(o.i), w: 3.5, name: "You"}))];
  const say = $("[data-young]", el); if (say) say.textContent = young.length ? `Left out because ${young.length > 1 ? "they are" : "it is"} younger than this span: ${list(young.map(f => `${f.name} (from ${f.since})`))}.` : "";
  plot($("[data-plot=growth]", el), {x, ends: 1, label: rel ? "Each fund against the benchmark" : "Growth of 100 rupees in each fund", panes: [{h: 330, zero: !!rel, log: !rel && ["10y", "all"].includes(s), name: rel ? "Ahead of or behind the benchmark since the start, %" : "₹100 became", fmt: v => rel ? sg(v, 0) + "%" : num(v, 0), lines}],
    read: j => `<b>${esc(day(x[j]))}</b>` + D.toSorted((p, q) => (q.v[j] ?? -1e9) - (p.v[j] ?? -1e9)).map(o => none(o.v[j]) ? "" : `<span>${dot(o.i)}${esc(o.f.me ? "You" : o.f.name)} <b>${rel ? pc(o.v[j]) : "₹" + num(o.v[j], 1)}</b></span>`).join("") + (gb && !rel && !none(gb[j]) ? `<span><i style="background:var(--dim)"></i>Benchmark <b>₹${num(gb[j], 1)}</b></span>` : "")});
}

/* ---------- the place through time ---------- */
const HW = [["3m", "3-month return"], ["1y", "1-year return"], ["3y", "3-year return"]];
function through(d, el) {
  const w = pick1(d, "k.hist", "1y", HW.map(x => [...x, d.hist[x[0]] ? 1 : 0])), h = d.hist[w], bx = $("[data-plot=place]", el); if (!h || !bx) return;
  const n = Math.max(...h.n), some = d.funds.map((f, i) => i).filter(i => h.r[i].some(v => !none(v)));
  plot(bx, {x: h.d, ends: 1, label: "Place by month", panes: [{h: 46 + 42 * n, min: -n - .4, max: -.6, ticks: Array.from({length: n}, (_, i) => -i - 1), fmt: v => nth(-v), name: "", lines: some.sort((a, b) => (a === d.me) - (b === d.me)).map(i => ({y: h.r[i].map(v => none(v) ? null : -v), c: fc(i), w: i === d.me ? 4 : 1.75, name: d.funds[i].me ? "You" : d.funds[i].name}))}],
    read: j => `<b>${esc(day(h.d[j]))}</b>` + some.filter(i => !none(h.r[i][j])).sort((a, b) => h.r[a][j] - h.r[b][j]).map(i => `<span>${dot(i)}${nth(h.r[i][j])} ${esc(d.funds[i].me ? "You" : d.funds[i].name)} <b>${pc(h.v[i][j])}</b></span>`).join("")});
}
function placeText(d) {
  const w = pick1(d, "k.hist", "1y", HW.map(x => [...x, d.hist[x[0]] ? 1 : 0])), h = d.hist[w]; if (!h) return "";
  const r = h.r[d.me], n = h.n, L = r.map((v, j) => [v, j]), half = L.filter(([v, j]) => v <= n[j] / 2).length, best = L.reduce((a, x) => x[0] / n[x[1]] <= a[0] / n[a[1]] ? x : a), last = r.length - 1, worst = L.reduce((a, x) => x[0] / n[x[1]] >= a[0] / n[a[1]] ? x : a);
  return `<p>At ${half} of ${r.length} month-ends the fund stood in the upper half. It was ${nth(best[0])} of ${n[best[1]]} at the end of ${mon(h.d[best[1]])}, its best${worst[1] === last ? `. Today it is ${nth(r[last])} of ${n[last]}, its lowest.` : `, and ${nth(worst[0])} of ${n[worst[1]]} at the end of ${mon(h.d[worst[1]])}. Today it is ${nth(r[last])} of ${n[last]}.`}</p>`;
}

/* ---------- years, quarters, months ---------- */
const PW = [["years", "Calendar years"], ["quarters", "Quarters"], ["months", "Months"]];
function periods(d) {
  const k = pick1(d, "k.part", "years", PW.map(x => [...x, d.parts[x[0]]?.length ? 1 : 0])), R = d.parts[k] || [], mx = {years: 15, quarters: 8, months: 4}[k];
  return table(`<th>${{years: "Year", quarters: "Quarter", months: "Month"}[k]}</th><th class="num">Your place</th>${d.funds.map((f, i) => `<th class="num">${who(d, i)}</th>`).join("")}<th class="num">Benchmark</th>`, R.map(r => { const n = r.v.filter(v => !none(v)).length; return `<tr><td>${esc(r.name)}${k === "years" && r.name === d.at.slice(0, 4) ? `<span class="s2">so far</span>` : ""}</td><td class="num"><b class="rpl ${r.r[d.me] <= n / 2 ? "up" : r.r[d.me] > (n + 1) / 2 ? "dn" : ""}">${r.r[d.me]}</b> of ${n}</td>${r.v.map((v, i) => `<td class="num${i === d.me ? " rb" : ""}" style="${heat(none(v) || none(r.b) ? null : v - r.b, mx)}">${pc(v)}</td>`).join("")}<td class="num mut">${pc(r.b)}</td></tr>`; }).join(""), "rper");
}

/* ---------- the shares behind the gap to one rival ---------- */
function shares(d, s) {
  const Y = d.why?.[s]; if (!Y) return ""; const ks = d.funds.filter(f => Y[f.key]), long = Math.max(...ks.map(f => Y[f.key].n)), top = ks.filter(f => Y[f.key].n >= long / 2).sort((a, b) => (b.ret[s] ?? -99) - (a.ret[s] ?? -99))[0], k = Y[S("k.vs", "")] ? S("k.vs") : top.key, x = Y[k], nm = d.funds.find(f => f.key === k).name, mx = Math.max(...[...x.lost, ...x.won].map(r => Math.abs(r[2])), .1);
  const side = (L, c, h) => `<div><h3>${h}</h3>${L.length ? `<ul class="rsh">${L.map(r => `<li><span class="rn"><a class="co1" href="${INS.FILE(r[0])}">${esc(r[1])}</a><small>You ${num(r[3], 1)}%, ${esc(nm)} ${num(r[4], 1)}%. The share ${r[5] < 0 ? "fell" : "rose"} ${num(Math.abs(r[5]), 0)}%.</small></span><span class="rt"><i class="${c}" style="width:${100 * Math.abs(r[2]) / mx}%"></i></span><b class="${c === "g" ? "pos" : "neg"}">${sg(r[2], 1)}</b></li>`).join("")}</ul>` : `<p class="mut">None made more than a twentieth of a point.</p>`}</div>`;
  return `<div class="rvs"><div class="ibar"><b>Against</b>${seg("k.vs", ks.map(f => [f.key, esc(f.name)]), k)}</div><div class="rtwo">${side(x.lost, "b", `Shares that cost you against ${esc(nm)}, points`)}${side(x.won, "g", "Shares that earned you, points")}</div>
    <p class="mut">${x.from} to ${x.to}, ${x.n} full months: ${x.n < {"3m": 2, "1y": 11, "3y": 35, "5y": 59}[s] ? "as far back as we hold both portfolios. Each figure is " : ""}the weight you held beyond theirs, times what the share did beyond the benchmark. All shares together come to ${sg(x.sum)} points. The two NAVs differ by ${sg(x.gap)} over the same months; trades inside a month, cash and costs make up the rest. ${more("#/times", "Every bet, month by month")}</p></div>`;
}

/* ---------- return against swings ---------- */
function scatter(d, w, W) {
  const P = d.funds.map((f, i) => ({i, r: f.risk[w], n: f.me ? "You" : f.name})).filter(p => p.r); if (d.bench.risk?.[w]) P.push({i: -1, r: d.bench.risk[w], n: "Benchmark"});
  const H = Math.max(280, Math.min(360, W * .62)), L = 8, R = 48, T = 30, B = 40, xs = P.map(p => p.r.vol), ys = P.map(p => p.r.ret), pad = (a, b, k) => [a - (b - a || 1) * k, b + (b - a || 1) * k], [x0, x1] = pad(Math.min(...xs), Math.max(...xs), .18), [y0, y1] = pad(Math.min(...ys), Math.max(...ys), .16), X = v => L + (W - L - R) * (v - x0) / (x1 - x0), Y = v => T + (H - T - B) * (1 - (v - y0) / (y1 - y0));
  let s = nice(y0, y1, 4).map(t => `<line class="gl" x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${W - R + 7}" y="${Y(t) + 4}">${num(t, t % 1 ? 1 : 0)}%</text>`).join("") + nice(x0, x1, W < 420 ? 3 : 5).filter(t => X(t) > 16 && X(t) < W - R - 10).map(t => `<text x="${X(t)}" y="${H - 20}" text-anchor="middle">${num(t, t % 1 ? 1 : 0)}%</text>`).join("");
  s += `<text x="${L}" y="14">Return, % a year</text><text x="${W - R}" y="${H - 3}" text-anchor="end">Swings, % a year →</text>`; const used = [];
  for (const p of P.sort((a, b) => (a.i === d.me) - (b.i === d.me))) {
    const x = X(p.r.vol), y = Y(p.r.ret), wd = p.n.length * 7, left = x + wd + 14 > W - R; let ty = y + 4; const tx = left ? x - 11 : x + 11, hit = () => used.some(u => Math.abs(u[1] - ty) < 14 && tx - (left ? wd : 0) < u[0] + u[2] && tx + (left ? 0 : wd) > u[0]); for (let k = 0; k < 6 && hit(); k++) ty += k % 2 ? -14 * (k + 1) : 14 * (k + 1); used.push([left ? tx - wd : tx, ty, wd]);
    s += `<g data-tip="${esc(p.n)}: ${pc(p.r.ret)} a year with swings of ${num(p.r.vol, 1)}%"><circle cx="${x}" cy="${y}" r="${p.i === d.me ? 9 : 7}" fill="${p.i < 0 ? "var(--dim)" : fc(p.i)}" stroke="var(--bg)" stroke-width="2"/><text class="vl" x="${tx}" y="${ty}" text-anchor="${left ? "end" : "start"}">${esc(p.n)}</text></g>`;
  }
  return svg(W, H, s, "Return of each fund against how much it swung");
}
const RW = [["1y", "1 year"], ["3y", "3 years"], ["5y", "5 years"]];
const rw = d => pick1(d, "k.risk", "3y", RW.map(x => [...x, d.funds[d.me].risk[x[0]] ? 1 : 0]));
function riskTable(d, w) {
  const F = d.funds.map((f, i) => ({f, i, r: f.risk[w]})).filter(x => x.r), b = d.bench.risk?.[w], c = r => `<td class="num" data-x="${r.ret}">${pc(r.ret)}</td><td class="num" data-x="${r.vol}">${num(r.vol)}%</td><td class="num" data-x="${r.pay ?? ""}">${none(r.pay) ? "–" : num(r.pay, 2)}</td><td class="num" data-x="${r.fall}">${pc(r.fall)}<small>${esc(r.from || "")} to ${esc(r.low || "")}<br>${r.back ? `made up by ${esc(r.back)}` : "not made up yet"}</small></td>`;
  return table(`<th>Fund</th><th class="num" data-sort>Return a year</th><th class="num" data-sort>Swings a year</th><th class="num" data-sort>Return for each point of swing</th><th class="num" data-sort>Worst fall</th><th class="num" data-sort>Moves with the benchmark</th><th class="num" data-sort>In rising months</th><th class="num" data-sort>In falling months</th><th class="num" data-sort>Months ahead</th>`,
    F.map(({i, r}) => `<tr${i === d.me ? ' class="rown"' : ""}><td>${who(d, i)}</td>${c(r)}<td class="num" data-x="${r.beta ?? ""}">${none(r.beta) ? "–" : num(r.beta, 2)}</td><td class="num" data-x="${r.up ?? ""}">${none(r.up) ? "–" : r.up + "%"}</td><td class="num" data-x="${r.dn ?? ""}">${none(r.dn) ? "–" : r.dn + "%"}</td><td class="num" data-x="${none(r.won) ? "" : r.won / r.of}">${none(r.won) ? "–" : `${r.won} of ${r.of}`}</td></tr>`).join("") + (b ? `<tr class="mut"><td>${esc(d.bench.name || "Benchmark")}</td>${c(b)}<td class="num">1.00</td><td class="num">100%</td><td class="num">100%</td><td></td></tr>` : ""), "rrisk");
}

/* ---------- every one-year stretch ---------- */
function rolls(d) {
  const F = d.funds.map((f, i) => ({i, n: who(d, i), r: f.roll})).filter(x => x.r); if (d.bench.roll) F.push({i: -1, n: "Benchmark", r: d.bench.roll}); if (!F.length) return "";
  const a = Math.min(0, ...F.map(x => x.r.lo)), b = Math.max(...F.map(x => x.r.hi)), X = v => 100 * (v - a) / (b - a);
  return `<ol class="rrl">${F.map(({i, n, r}) => `<li class="${i === d.me ? "me" : ""}" data-tip="Worst ${pc(r.lo)}, middle ${pc(r.mid)}, best ${pc(r.hi)}, the year to today ${pc(r.now)}"><span class="rn">${n}</span><span class="rt"><u style="left:${X(0)}%"></u><i class="w" style="left:${X(r.lo)}%;width:${X(r.hi) - X(r.lo)}%"></i><i class="b" style="left:${X(r.q1)}%;width:${X(r.q3) - X(r.q1)}%;background:${i < 0 ? "var(--dim)" : fc(i)}"></i><em style="left:${X(r.mid)}%"></em><s style="left:${X(r.now)}%"></s></span><b>${pc(r.lo, 0)}</b><b>${pc(r.mid, 0)}</b><b>${pc(r.hi, 0)}</b><b>${none(r.won) ? "" : r.won + "%"}</b></li>`).join("")}</ol>`;
}

/* ---------- a sum every month ---------- */
const YW = [["1", "1 year"], ["3", "3 years"], ["5", "5 years"], ["10", "10 years"]];
function plan(d) {
  const y = pick1(d, "k.plan", "3", YW.map(x => [...x, d.funds[d.me].plan[x[0]] ? 1 : 0])), F = d.funds.map((f, i) => ({i, n: who(d, i), p: f.plan[y]})).filter(x => x.p); if (d.bench.plan?.[y]) F.push({i: -1, n: "Benchmark", p: d.bench.plan[y]}); if (!F.length) return "";
  F.sort((a, b) => b.p.worth - a.p.worth); const put_ = F[0].p.put, mx = Math.max(put_, ...F.map(x => x.p.worth));
  return `<ol class="rpn">${F.map(({i, n, p}) => `<li class="${i === d.me ? "me" : ""}"><span>${n}</span><span class="rt"><i style="width:${100 * p.worth / mx}%;background:${i < 0 ? "var(--dim)" : fc(i)}"></i><u style="left:${100 * put_ / mx}%"></u></span><b>${rs0(p.worth)}</b><em>${pc(p.rate)}</em></li>`).join("")}</ol><p class="mut">${rs0(put_)} was paid in, marked by the thin line. The last column is the yearly rate the payments earned.</p>`;
}

/* ---------- facts ---------- */
function facts(d) {
  return table(`<th>Fund</th><th>Managers</th><th class="num" data-sort>Size</th><th class="num" data-sort>NAV, direct</th><th class="num" data-sort>NAV, regular</th><th class="num" data-sort>Yearly cost, direct</th><th class="num" data-sort>Yearly cost, regular</th><th class="num" data-sort>Shares held</th><th class="num" data-sort>Ten largest</th><th class="num" data-sort>New money, a year</th>`,
    d.funds.map((f, i) => `<tr${f.me ? ' class="rown"' : ""}><td>${who(d, i)}<span class="s2">NAVs from ${esc(f.since)}</span></td><td>${f.who.length ? f.who.map(w => `${esc(w.name)}${w.since ? `<span class="s2">${w.loose ? "at least " : ""}since ${esc(w.since)}</span>` : ""}`).join("") : "–"}</td><td class="num" data-x="${f.size ?? ""}">${none(f.size) ? "–" : `₹${num(f.size, 0)} cr<small>${esc(f.size_on)}, ${esc(f.size_src)}</small>`}</td><td class="num" data-x="${f.nav}">${nav(f.nav)}<small>${esc(f.on)}</small></td><td class="num" data-x="${f.reg?.[0] ?? ""}">${f.reg ? nav(f.reg[0]) : "–"}</td><td class="num" data-x="${f.ter?.[2] ?? ""}">${f.ter ? num(f.ter[2], 2) + "%" : "–"}</td><td class="num" data-x="${f.ter?.[1] ?? ""}">${f.ter ? num(f.ter[1], 2) + "%" : "–"}</td><td class="num" data-x="${f.shares ?? ""}">${f.shares ?? "–"}</td><td class="num" data-x="${f.top10 ?? ""}">${none(f.top10) ? "–" : num(f.top10, 0) + "%"}</td><td class="num" data-x="${f.flow?.[0] ?? ""}"${f.flow ? ` data-tip="${esc(f.flow[1])} to ${esc(f.flow[2])}"` : ""}>${f.flow ? `<span class="${tone(f.flow[0])}">${f.flow[0] < 0 ? "−" : "+"}₹${num(Math.abs(f.flow[0]), 0)} cr</span>` : "–"}</td></tr>`).join(""), "rfac");
}

/* the months chosen with the slider become one more span, first in every list */
function withSpan(d) {
  const w = d.win; if (!d.found || !w || d.spans[0][0] === "win") return d; const v = d.funds.map(f => w.ret[f.key] ?? null), rk = v.map(x => none(x) ? null : 1 + v.filter(y => !none(y) && y > x + 1e-9).length);
  const M = v.filter(x => !none(x)).sort((a, b) => a - b), n = M.length; return {...d, spans: [["win", "Your span"], ...d.spans], start: {...d.start, win: w.from}, funds: d.funds.map((f, i) => ({...f, ret: {...f.ret, win: v[i]}, rank: {...f.rank, win: rk[i]}})), bench: {...d.bench, ret: {...d.bench.ret, win: w.bench}}, mid: {...d.mid, win: n > 2 ? (M[(n - 1) >> 1] + M[n >> 1]) / 2 : null}};
}
VIEW.ranks = {
  span: true, onspan: () => put("k.span", "win"),
  load: async o => withSpan(await ask("f_ranks", {f: o.f, ...TS.p})),
  html(d, o) {
    if (!d.found) return empty(esc(d.why)); const m = d.funds[d.me], opt = (k, w, L) => pick1(d, k, w, L), has = s => !none(m.ret[s]);
    const G = RNG.map(r => [...r, r[0] === "all" || has(r[0]) ? 1 : 0]), H = HW.map(x => [...x, d.hist[x[0]] ? 1 : 0]), P = PW.map(x => [...x, d.parts[x[0]]?.length ? 1 : 0]), K = RW.map(x => [...x, m.risk[x[0]] ? 1 : 0]), Y = YW.map(x => [...x, m.plan[x[0]] ? 1 : 0]), sw = (k, w, L) => seg(k, L.filter(x => x[2]), opt(k, w, L)), sy = pick1(d, "k.say", "1y", d.spans.filter(x => d.say[x[0]]).map(x => [...x, 1])), w = rw(d);
    return `${asked(d, o)}<div class="rtop"><div class="rnv"><div><p class="rnl">NAV on ${esc(m.on)}</p><p class="rnb">${nav(m.nav)}</p><p class="rnd">${none(m.day) ? "Direct plan, month-end" : `${pct(m.day, 2, .005)} on the day, direct plan`}${m.reg ? `. Regular plan ${nav(m.reg[0])}` : ""}.</p></div>
      <dl class="rft">${[["Size", none(m.size) ? null : `₹${num(m.size, 0)} crore on ${esc(m.size_on)}, ${esc(m.size_src)}`], ["Yearly cost", m.ter ? `${num(m.ter[2], 2)}% direct, ${num(m.ter[1], 2)}% regular` : null], ["Managed by", m.who.length ? esc(m.who.map(x => x.name).join(", ")) : null], ["NAVs from", esc(m.since)]].filter(x => x[1]).map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl></div>
      <div><h2 class="rh">Your place among ${plur(d.funds.length, "fund")} of your kind</h2>${league(d)}<p class="mut">${d.win.to === d.on ? `All spans end on ${esc(d.on)}.` : `“Your span” ends on ${esc(d.win.to)}, the others on ${esc(d.on)}.`} Two years and more are yearly rates; “Your span” is always the whole return. ${esc(d.rule && /kind/.test(d.rule) ? d.rule : `Every fund here is measured against ${d.bench.name}.`)}${d.daily ? "" : " We hold month-end NAVs for this kind of fund, so every span runs between month-ends."}</p></div></div>
    ${sy ? box("What put you there", `<p class="rsy">${d.say[sy].map(esc).join(" ")}</p>${shares(d, sy)}`, seg("k.say", d.spans.filter(x => d.say[x[0]]), sy)) : ""}
    ${box("Growth of ₹100", PLOT("growth", 380) + `<p class="mut" data-young></p>`, sw("k.span", "3y", G) + (d.b ? seg("k.way", [["sum", "In rupees"], ["gap", "Against benchmark"]], S("k.way", "sum")) : ""))}
    ${box("Every fund, every span", bigTable(d), "", `NAVs to ${esc(d.on)}. Green is ahead of the benchmark, red behind. Under each figure is the fund's place. Press a heading to sort.`)}
    ${opt("k.hist", "1y", H) ? box("How your place has moved", PLOT("place", 60 + 42 * d.funds.length) + placeText(d), sw("k.hist", "1y", H), "The place at each month-end, by the return over the span chosen. A fund joins once it is old enough.") : ""}
    ${opt("k.part", "years", P) ? box("Year by year", periods(d), sw("k.part", "years", P), "Only funds that ran for the whole period count. Green is ahead of the benchmark.") : ""}
    ${w ? box("Return, and the ride it took", `<div class="rrk"><div data-r="scatter" class="cpb"></div><div class="iprose">${rideText(d, w)}</div></div>${riskTable(d, w)}`, sw("k.risk", "3y", K), "") : ""}
    <div class="ih">${m.roll ? box("Any one year in the past three", `<div class="rrh"><span></span><span></span><b>Worst</b><b>Middle</b><b>Best</b><b>Beat it</b></div>${rolls(d)}<p class="mut">Each bar takes every one-year stretch that ended in the past three years. The thick part holds the middle half, the white line the middle one and the diamond the year to today. 'Beat it' is how often the fund was ahead of the benchmark. A younger fund has fewer stretches, so its bar covers less of the past.</p>`) : ""}
    ${opt("k.plan", "3", Y) ? box("₹10,000 a month", plan(d), sw("k.plan", "3", Y)) : ""}</div>
    ${box("The funds themselves", facts(d), "", `Yearly cost is the expense ratio. New money is what the fund's size gained beyond its own return, worked out from the fund houses' files.`)}
    ${box("The same funds on other sites", `<ul class="rst">${d.sites.map(([n, L]) => `<li><b>${esc(n)}</b><span>${L.map(([t, u]) => link(u, esc(t))).join("")}</span></li>`).join("")}</ul>`, "", "These open a search for the fund on that site. Moneycontrol does not let programs read its pages, so nothing here is copied from it. The figures above come from AMFI, where every fund house files its own.")}
    ${srcs(d.src)}<p class="isrc">A place shows who has been ahead. We have not tested it as a guide to who will be, and nothing on this page is a forecast.</p>`;
  },
  run(el, d) { if (!d.found) return; growth(d, el); through(d, el); const w = rw(d); if (w) fit($("[data-r=scatter]", el), W => scatter(d, w, W)); $$(".rlg td.me", el)[0]?.closest(".rlg") && ($(".rlg", el).scrollLeft = 0); },
};
function rideText(d, w) {
  const F = d.funds.map((f, i) => ({f, i, r: f.risk[w]})).filter(x => x.r), m = d.funds[d.me], r = m.risk[w], n = F.length, pl = k => F.filter(x => x.r[k] > r[k]).length + 1, b = d.bench.risk?.[w], low = F.filter(x => x.r.vol < r.vol).length + 1, y = {"1y": "the past year", "3y": "the past three years", "5y": "the past five years"}[w];
  return `<p>Over ${y} the fund returned ${pc(r.ret)} a year and swung ${num(r.vol)}% a year. ${n > 1 ? `Its return is ${nth(pl("ret"))} of ${n} and its ride was the ${low === 1 ? "calmest" : `${nth(low)} calmest`}.` : ""}</p>${b ? `<p>The benchmark returned ${pc(b.ret)} with swings of ${num(b.vol)}%. ${none(r.up) || none(r.dn) ? "" : `In months when it rose, the fund made ${r.up}% of its gain. In months when it fell, the fund took ${r.dn}% of its loss.`}</p>` : ""}<p>Its worst fall was ${num(Math.abs(r.fall))}%, from ${esc(r.from)} to ${esc(r.low)}. ${r.back ? `It had made that up by ${esc(r.back)}.` : "It has not made that up yet."}</p><p class="mut">"Return for each point of swing" is the return above ${num(d.safe, 1)}% a year, what a liquid fund is assumed to pay, divided by the swings.</p>`;
}
}
