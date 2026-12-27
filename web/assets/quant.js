/* The Quant tab: one share measured for the chosen fund, drawn rather than told. quant.py works the figures out with the open formulas of quant-formulas-trading.
   VIEW.quant = one company (x-ins="insO('quant', [isin])"), VIEW.quants = the whole category. */
"use strict";
{
const {$, $$, esc, none, num, sg, pct, big, tone, day, plur, link, FILE, sh, srcs, more, chips, tg, box, table, empty, asked, ask, S, VIEW, plot, PLOT} = INS;
const {svg, nice, mark} = CASEBOOK;
const QT = i => `${FILE(i)}/quant`;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
/* draws into an element now and again whenever its width changes */
const fit = (b, fn) => { if (!b) return; const go = () => { const w = b.clientWidth; if (w > 60 && w !== b.w1) { b.w1 = w; b.innerHTML = fn(w); } }; go(); const ro = new ResizeObserver(() => b.isConnected ? go() : ro.disconnect()); ro.observe(b); };
const WORD = {for: "leans for it", against: "leans against it", split: "does not settle it"};
const Vw = v => v > 0 ? ["For", "good"] : v < 0 ? ["Against", "bad"] : ["Neither", ""];

/* ---------- the map: what the business says across, what the price behaviour says up ---------- */
function mapSvg(M, me, W) {
  const P = M.filter(r => r[6] != null && (r[9] || r[0] === me)), H = Math.max(330, Math.min(470, W * .62)), L = 30, R = 8, T = 26, B = 34, mx = Math.max(4, ...P.map(r => Math.abs(r[6]))), my = Math.max(4, ...P.map(r => Math.abs(r[7])));
  const X = v => L + (W - L - R) * (v + mx + .5) / (2 * mx + 1), Y = v => T + (H - T - B) * (my + .5 - v) / (2 * my + 1), cw = (W - L - R) / (2 * mx + 1), ch = (H - T - B) / (2 * my + 1), x0 = X(0), y0 = Y(0);
  const Q = [[x0, T, W - R - x0, y0 - T, "g", "Both speak for it", W - R - 8, T + 16, "end"], [L, y0, x0 - L, H - B - y0, "b", "Both speak against it", L + 8, H - B - 8, "start"], [L, T, x0 - L, y0 - T, "", W < 520 ? "Price ahead" : "The price behaves well, the business does not back it", L + 8, T + 16, "start"], [x0, y0, W - R - x0, H - B - y0, "", W < 520 ? "Business ahead" : "The business is good, the price does not show it", W - R - 8, H - B - 8, "end"]];
  let s = Q.map(([x, y, w, h, c]) => `<rect class="qfld ${c}" x="${x}" y="${y}" width="${Math.max(0, w)}" height="${Math.max(0, h)}"/>`).join("") + Q.map(q => `<text class="qt ${q[4]}" x="${q[6]}" y="${q[7]}" text-anchor="${q[8]}">${q[5]}</text>`).join("");
  s += `<text x="${W - R}" y="${H - 8}" text-anchor="end">More answers for the business →</text><text x="${L}" y="14">↑ More measurements for the share</text>`;
  const cell = {}; for (const r of P) (cell[r[6] + "," + r[7]] ??= []).push(r);
  const placed = [], at = {}; let dots = "";
  for (const k in cell) {
    const C = cell[k].sort((a, b) => (b[0] === me) - (a[0] === me) || (b[4] || 0) - (a[4] || 0)), gap = Math.min(13, Math.sqrt(cw * ch * .8 / C.length));
    C.forEach((r, i) => { const a = i * 2.4, d = i ? gap * Math.sqrt(i) * .78 : 0, x = X(r[6]) + Math.cos(a) * Math.min(d, cw * .46) * 1.1, y = Y(r[7]) + Math.sin(a) * Math.min(d, ch * .44); at[r[0]] = [x, y]; });
  }
  for (const r of [...P].sort((a, b) => (a[0] === me) - (b[0] === me) || (a[4] || 0) - (b[4] || 0))) {
    const [x, y] = at[r[0]], m = r[0] === me, h = r[4] > .02, rad = m ? 9 : h ? 4 + Math.min(6, Math.sqrt(r[4]) * 1.6) : 3.6; placed.push([x - rad, y - rad, x + rad, y + rad]);
    dots += `<a href="${QT(r[0])}" data-tip="${esc(r[2])}: ${sg(r[7], 0)} on the measurements, ${sg(r[6], 0)} on the business${h ? `. You hold ${num(r[4], 1)}% (${INS.fwt()})` : ". You do not hold it"}"><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${rad.toFixed(1)}" class="${m ? "me" : h ? "own" : "out"}"/></a>`;
  }
  const free = (x, y, w) => { const b = [x, y - 10, x + w, y + 3]; if (b[0] < 2 || b[2] > W - 2 || placed.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1])) return false; placed.push(b); return true; };
  for (const r of [...P].filter(r => r[4] > .02 || r[0] === me).sort((a, b) => (b[0] === me) - (a[0] === me) || b[4] - a[4]).slice(0, W > 620 ? 16 : 7)) { const [x, y] = at[r[0]], t = r[2].length > 20 ? r[1] : r[2], w = t.length * 6.3, p = [[x + 11, y + 4], [x - 11 - w, y + 4], [x - w / 2, y - 12], [x - w / 2, y + 20]].find(q => free(q[0], q[1], w)); if (p) dots += `<text class="${r[0] === me ? "vl" : ""}" x="${p[0]}" y="${p[1]}">${esc(t)}</text>`; }
  return svg(W, H, s + dots, "Every company of the category, by what its business and its price behaviour say");
}
const mapKey = `<p class="qkey"><span><i class="own"></i>You hold it, larger for a larger weight</span><span><i class="out"></i>You do not hold it</span><span><i class="me"></i>This company</span></p>`;

/* ---------- one ruler for each question: every company of the category as a tick, this one as the marker ---------- */
const ZONE = {
  lead: d => ({lo: 0, hi: 100, good: [95, 100], bad: [0, 5], f: v => num(v, 0) + "%", l: "chance that its true lead is above zero"}),
  trend: d => ({good: [Math.max(0, d.x.trendix ?? 0), 1e9], bad: [-1e9, Math.min(0, d.x.trendix ?? 0)], f: v => sg(v, 0) + "%", l: "change in twelve months"}),
  month: d => ({good: [0, .8 * d.mid], bad: [1.25 * d.mid, 1e9], f: v => num(v, 0) + "%", l: "average loss in its worst months", flip: 1}),
  storm: () => ({good: [0, .8], bad: [1.3, 1e9], f: v => num(v, 1) + "×", l: "swings now against its own usual", flip: 1}),
  mix: () => ({good: [-1e9, .85], bad: [1.2, 1e9], f: v => num(v, 1), l: "move for each 1% of your fund", flip: 1}),
  exit: () => ({good: [0, 5], bad: [20, 1e9], log: 1, lo: 1, f: v => num(v, 0), l: "sessions needed to sell", flip: 1}),
};
function ruler(d, k, W) {
  const z = ZONE[k](d), R = d.strips[k], v = R.map(r => r[1]).sort((a, b) => a - b), mine = d.votes.find(q => q[0] === k)[3], q = f => v[Math.floor((v.length - 1) * f)], H = 74, T = 26, BB = 24, L = 4, RR = 4;
  if (none(mine)) return `<p class="mut">Not enough history.</p>`;
  let a = z.lo ?? Math.min(q(.02), mine), b = z.hi ?? Math.max(q(z.log ? .97 : .98), mine); if (!z.log && z.hi == null) { const p = (b - a) * .05; a -= p; b += p; }
  const g = z.log ? Math.log : x => x, X0 = x => L + (W - L - RR) * (g(clamp(x, a, b)) - g(a)) / (g(b) - g(a)), X = x => z.flip ? W - X0(x) : X0(x), y = T + (H - T - BB) / 2;
  const zone = (r, c) => { const p = X(r[0]), n = X(r[1]), u = Math.min(p, n), w = Math.abs(p - n); return w > 1 ? `<rect class="qz ${c}" x="${u.toFixed(1)}" y="${T}" width="${w.toFixed(1)}" height="${H - T - BB}" rx="4"/>` : ""; };
  const nm = { ...d.nm, ...Object.fromEntries(d.map.map(r => [r[0], r[2]])) }; let s = `<rect class="qz" x="${L}" y="${T}" width="${W - L - RR}" height="${H - T - BB}" rx="4"/>` + zone(z.good, "g") + zone(z.bad, "b");
  s += R.filter(r => r[0] !== d.isin).map(r => `<a href="${QT(r[0])}" data-tip="${esc(nm[r[0]] || "")}: ${z.f(r[1])}"><rect class="qh" x="${(X(r[1]) - 4).toFixed(1)}" y="${T}" width="8" height="${H - T - BB}"/><rect class="qk" x="${(X(r[1]) - 1).toFixed(1)}" y="${T + 4}" width="2" height="${H - T - BB - 8}"/></a>`).join("");
  const x = X(mine), t = z.f(mine), e = x > W - 60 ? "end" : x < 50 ? "start" : "middle";
  s += `<path class="qm" d="M${x} ${y - 13}l7 13l-7 13l-7 -13z"/><text class="vl" x="${clamp(x, 2, W - 2)}" y="14" text-anchor="${e}">${t}</text>`;
  const ends = z.flip ? [b, a] : [a, b]; s += `<text x="${L}" y="${H - 6}">${z.f(ends[0])}</text><text x="${W - RR}" y="${H - 6}" text-anchor="end">${z.f(ends[1])}</text><text x="${W / 2}" y="${H - 6}" text-anchor="middle">${W > 300 ? z.l : ""}</text>`;
  return svg(W, H, s, `${d.name}: ${t}, ${z.l}`);
}

/* ---------- the weight slider: everything that changes when the weight does ---------- */
const poly = (c, x) => c[0] + c[1] * x + (c[2] || 0) * x * x;
const TE = (d, x) => 100 * Math.sqrt(Math.max(0, poly(d.dial.track, x / 100)));
const top = d => Math.min(30, Math.max(8, Math.ceil(2 * Math.max(d.x.w, d.x.b))));
const best = d => clamp(-d.dial.track[1] / (2 * d.dial.track[2]) * 100, 0, top(d));
function atW(d, x) {
  const te = TE(d, x), need = 100 * d.ir * poly(d.dial.need, x / 100) / (te / 100), part = 100 * (x / 100) * poly(d.dial.part, x / 100) / poly(d.dial.total, x / 100), cr = x / 100 * d.size, dc = Math.abs(cr - d.x.cr);
  return {te, need, part, cr, month: d.x.month / 100 * cr, days: d.x.adv ? Math.max(1, cr / (.1 * d.x.adv)) : null, dc, cost: d.lot && dc > .05 ? d.lot.c0 + d.lot.y * d.lot.sd * Math.sqrt(dc / d.lot.adv) : null, move: d.x.adv ? Math.max(1, Math.ceil(dc / (.1 * d.x.adv))) : null};
}
const curW = new Map();
function curve(d, W) {
  const x = curW.get(d.isin) ?? d.x.w, H = 250, L = 6, R = 52, T = 26, B = 34, hi = top(d), n = 80, V = Array.from({length: n + 1}, (_, i) => TE(d, hi * i / n)), a = Math.min(...V), b = Math.max(...V), p = (b - a) * .12 || .1, X = v => L + (W - L - R) * v / hi, Y = v => T + (H - T - B) * (1 - (v - a + p) / (b - a + 2 * p));
  let s = nice(a - p, b + p).map(t => `<line class="gl" x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${W - R + 7}" y="${Y(t) + 4}">${num(t, b - a < 1.5 ? 2 : 1)}%</text>`).join("") + nice(0, hi, 6).map(t => `<text x="${X(t)}" y="${H - 12}" text-anchor="${t ? "middle" : "start"}">${num(t, t % 1 ? 1 : 0)}%</text>`).join("");
  s += `<path d="M${V.map((v, i) => X(hi * i / n).toFixed(1) + " " + Y(v).toFixed(1)).join("L")}" class="ql"/><text x="${L}" y="12">Tracking risk of the whole fund, % a year</text>`;
  const out = d.x.w < .05 && d.x.b < .05, pts = [...(out ? [] : [[d.x.b, "Benchmark"]]), [best(d), "Lowest"]], used = [];
  for (const [v, t] of pts) { const px = X(v), py = Y(TE(d, v)), w = t.length * 6.6; let ty = py + 20; if (used.some(u => Math.abs(u[0] - px) < (u[1] + w) / 2 + 6)) ty += 16; used.push([px, w]); s += `<circle class="qb" cx="${px}" cy="${py}" r="5"/><text x="${clamp(px, w / 2 + 2, W - R - w / 2)}" y="${Math.min(H - B + 2, ty)}" text-anchor="middle">${t} ${num(v, 1)}%</text>`; }
  if (Math.abs(x - d.x.w) > .05) s += `<circle class="qn0" cx="${X(d.x.w)}" cy="${Y(TE(d, d.x.w))}" r="6"/>`;
  const px = X(x), py = Y(TE(d, x)); s += `<line class="qv" x1="${px}" x2="${px}" y1="${T}" y2="${H - B}"/><circle class="qme" cx="${px}" cy="${py}" r="9"/><text class="vl" x="${clamp(px, 40, W - R - 40)}" y="${Math.max(T + 8, py - 16)}" text-anchor="middle">${Math.abs(x - d.x.w) < .05 ? "You " : ""}${num(x, 1)}%</text>`;
  return svg(W, H, s, `Tracking risk of the fund at each weight in ${d.name}`);
}
function needSay(d, x, z) {
  const a = z.need, n = num(Math.abs(a), 1); if (Math.abs(a) < .15) return `At this weight ${esc(d.name)} has to do about as well as the benchmark.`;
  if (a > 0) return `It has to beat the benchmark by <b>${n}% a year</b> to be worth the risk it adds.`;
  if (x < .05 && d.x.b < .05) return `It moves differently from your other shares. A small holding would cut the fund's tracking risk, so it could lag the benchmark by up to <b>${n}% a year</b> and still pay its way.`;
  return x < d.x.b ? `Holding this little pays only if it lags the benchmark by about <b>${n}% a year</b>.` : `It cuts so much of your tracking risk that it could lag the benchmark by <b>${n}% a year</b> and still pay its way.`;
}
function reads(d) {
  const x = curW.get(d.isin) ?? d.x.w, z = atW(d, x), n0 = atW(d, d.x.w), mv = Math.abs(x - d.x.w) > .05, was = (v, f) => mv ? `<small>now ${f(v)}</small>` : "";
  const T1 = [["Tracking risk", `${num(z.te, 2)}%`, was(n0.te, v => num(v, 2) + "%")], ["Its part of the fund's ups and downs", `${num(z.part, 1)}%`, was(n0.part, v => num(v, 1) + "%")], ["Cost of one of its bad months", `₹${big(z.month)} crore`, was(n0.month, v => `₹${big(v)} crore`)], ["Sessions to sell it all", none(z.days) ? "–" : num(z.days, 0), was(n0.days, v => none(v) ? "–" : num(v, 0))]];
  return `<p class="qneed">${needSay(d, x, z)}</p><dl class="qrd">${T1.map(([a, b, c]) => `<div><dt>${a}</dt><dd>${b}${c}</dd></div>`).join("")}</dl>${mv ? `<p class="qmv">Going from ${num(d.x.w, 1)}% to ${num(x, 1)}% means ${x > d.x.w ? "buying" : "selling"} ₹${big(z.dc)} crore.${none(z.cost) ? "" : ` At a tenth of the usual volume that takes ${plur(z.move, "session")}; done in one go it would cost about ${num(z.cost, 2)}% of the amount.`} <button type="button" class="link" data-act="wback">Back to today's weight</button></p>` : ""}`;
}

/* ---------- a histogram of every 21-session stretch ---------- */
function hist(d, W) {
  const h = d.hist, n = h.n.length, H = 230, T = 34, B = 30, g = W / n, m = Math.max(...h.n), Y = v => T + (H - T - B) * (1 - v / m), X = v => (v - h.x[0]) / h.w * g;
  let s = h.n.map((v, i) => { const a = h.x[i], b = a + h.w; return `<g data-tip="${sg(a, h.w % 1 ? 1 : 0)}% to ${sg(b, h.w % 1 ? 1 : 0)}%: ${num(100 * v / h.all, 1)}% of the time"><rect x="${(i * g + 1).toFixed(1)}" y="${Y(v).toFixed(1)}" width="${Math.max(1, g - 2).toFixed(1)}" height="${(H - B - Y(v)).toFixed(1)}" rx="2" class="${b <= -d.x.var + h.w / 2 ? "qhb" : a >= 0 ? "qhg" : "qhm"}"/></g>`; }).join("");
  const xv = X(-d.x.var); s += `<line class="qv" x1="${xv}" x2="${xv}" y1="${T - 8}" y2="${H - B}"/><text class="vl" x="${xv + 6}" y="${T - 12}">One stretch in twenty lost more than ${num(d.x.var, 0)}%</text>`;
  nice(h.x[0], h.x[n - 1] + h.w, W > 460 ? 7 : 4).forEach(t => { const x = X(t); if (x > 14 && x < W - 14) s += `<text x="${x}" y="${H - 10}" text-anchor="middle">${sg(t, 0)}%</text>`; });
  return svg(W, H, s, "How often each 21-session return happened");
}

/* ---------- what each holding has to earn ---------- */
function needs(d) {
  const R = d.needs, m = Math.max(...R.map(r => Math.abs(r[2])), .5), lo = Math.min(0, ...R.map(r => r[2])), hi = Math.max(0, ...R.map(r => r[2])), s = hi - lo || 1, z = -lo / s * 100;
  return `<ol class="qnd"><li class="hd"><span>Company</span><span>Must earn over the benchmark, a year</span><b></b><em>Did, a year</em></li>${R.map(r => { const w = Math.abs(r[2]) / s * 100; return `<li class="${r[0] === d.isin ? "me" : ""}" data-tip="${esc(r[1])}: you ${num(r[4], 2)}%, benchmark ${num(r[5], 2)}%"><a href="${QT(r[0])}">${esc(r[1])}</a><span class="ct"><i style="left:${(r[2] < 0 ? z - w : z).toFixed(2)}%;width:${Math.max(.6, w).toFixed(2)}%"></i><u style="left:${z}%"></u></span><b>${sg(r[2])}%</b><em class="${tone(r[3])}">${sg(r[3], 0)}%</em></li>`; }).join("")}</ol>`;
}

const FORMS = [["Chance that the lead is real", "Bailey and López de Prado, 2012", "probabilistic_sharpe", "Daily lead over the benchmark, corrected for lopsided and fat-tailed days."], ["Bad months", "Expected shortfall", "cvar, var_historical", "Average of the worst 5% of all 21-session returns."], ["Swings now", "RiskMetrics, 1996", "ewma_vol", "Yesterday counts most; each day further back counts 6% less."],
  ["Part of the fund's risk", "Portfolio theory", "risk_contributions", "Weight times how the share moves with the rest of the fund, three years of daily returns."], ["What it has to earn", "Black and Litterman, 1992 (reverse optimisation)", "implied_returns", "The lead each share must deliver if the fund wants half a point of extra return for each point of tracking risk. The half point is our choice, a level often called good."],
  ["Distance from its group", "Pairs trading", "zscore, ou_half_life", "Price against the average of its group, compared with its own last year."], ["Cost of a large order", "Square-root law (Torre, 1997)", "sqrt_impact", "Added to the order cost that NSE Clearing measures."]];
const foot = d => `<details class="idet"><summary>The formulas, and what they cannot tell you</summary><ul class="ibl"><li>Everything here describes the past three years, or the time since listing. We have not tested any of it as a forecast, and a share can leave its past behaviour without warning.</li><li>Dividends are in most share prices and never in the benchmark, which flatters shares by about their dividend yield.</li><li>Sessions to sell assume you are a tenth of the usual volume. The figures are before costs unless a cost is named.</li></ul>
  ${table("<th>What is measured</th><th>Method</th><th>Function</th><th>In plain words</th>", FORMS.map(f => `<tr><td>${f[0]}</td><td>${f[1]}</td><td><code>${f[2]}</code></td><td>${f[3]}</td></tr>`).join(""))}${table("<th>Question</th><th>The fixed rule for its vote</th>", d.qs.map(q => `<tr><td>${esc(q[1])}</td><td>${esc(q[2])}</td></tr>`).join(""))}</details>${srcs(d.src)}`;

const sayTop = d => {
  const y = d.votes.filter(v => v[1] > 0).length, n = d.votes.filter(v => v[1] < 0).length, e = d.ev, b = e ? e[0] - e[1] : null;
  const biz = b === null ? "We do not hold enough accounts to say what the business adds." : b >= 2 ? `The business does too: ${e[0]} of the answers on ${link(`${FILE(d.isin)}/proof`, "The proof")} speak for it and ${e[1]} against.` : b <= -2 ? `The business speaks against it: ${e[1]} answers on ${link(`${FILE(d.isin)}/proof`, "The proof")} against, ${e[0]} for.` : `The business is evenly split: ${e[0]} answers for and ${e[1]} against on ${link(`${FILE(d.isin)}/proof`, "The proof")}.`;
  return `${y} of the six measurements speak for ${esc(d.name)} and ${n} against. ${d.verdict !== "for" && b >= 2 ? biz.replace("does too", "speaks for it") : d.verdict !== "for" && b <= -2 ? biz.replace("speaks", d.verdict === "against" ? "also speaks" : "speaks") : biz}`;
};
VIEW.quant = {
  load: o => ask("f_quant", {f: o.f, isin: o.a[0]}),
  html(d, o) {
    if (!d.found) return empty(esc(d.why || "We hold no prices for this company."));
    const l = d.lot, val = d.yours ? d.x.cr : .02 * d.size;
    return `<div class="qtop"><div class="qsay ${d.verdict}"><p class="qhl">The maths ${WORD[d.verdict]}</p><p class="lead2">${sayTop(d)}</p><ul class="qv6">${d.votes.map(([k, v]) => `<li><button type="button" data-act="qgo" data-k="${k}">${mark(v)}<span>${esc(d.qs.find(q => q[0] === k)[1])}</span><b class="${Vw(v)[1] === "good" ? "pos" : Vw(v)[1] === "bad" ? "neg" : "mut"}">${Vw(v)[0]}</b></button></li>`).join("")}</ul><p class="mut">Measured on ${esc(d.on)}, for the weights in the ${esc(d.month)} file. Nothing here is a forecast.</p></div>
      <div class="qmap"><h3>Where it stands in your category</h3><div data-q="map"></div>${mapKey}</div></div>
    ${box("Six measurements, against every company of your category", `<div class="qrs">${d.votes.map(([k, v, t]) => `<article id="qr-${k}"><header><h3>${esc(d.qs.find(q => q[0] === k)[1])}</h3>${tg(...Vw(v))}</header><div data-q="${k}"></div><p>${esc(t)}</p></article>`).join("")}</div>`, "", "Each thin line is one company. The diamond is this one. Right is always better; the shaded ends are where it counts for or against. Press a line to open that company.")}
    ${box("What if you held more, or less?", `<div class="qwt"><div><div data-q="curve"></div><label class="qsl"><span>Weight in the fund</span><input type="range" min="0" max="${top(d)}" step="0.1" value="${curW.get(d.isin) ?? d.x.w}" data-in="qw" aria-label="Weight in the fund, per cent"></label></div><div data-q="reads">${reads(d)}</div></div>`, "", `Drag the weight. The rest of the fund shrinks or grows in step. This shows what each weight does to ${esc(d.fund)}, not how much to buy.`)}
    ${box("Three years, day by day", PLOT("qline", 430))}
    <div class="ih"><div>${box("How a month in this share has gone", `<div data-q="hist"></div><p class="mut">Best stretch ${sg(d.x.best, 0)}%, worst ${sg(d.x.worst, 0)}%. The deepest fall from a peak was ${num(Math.abs(d.x.mdd), 0)}%.</p>`, "", `Every stretch of 21 sessions in ${num(d.x.years, 1)} years.`)}
    ${l && val > .05 ? box("Selling it: fast and dear, or slow and risky", `${PLOT("qexit", 210)}<p class="mut">${d.yours ? "Your holding" : "A 2% position"} of ₹${big(val)} crore, sold in equal parts.</p>`, "", "The cost of pushing the price falls when you take longer. The risk that the price moves meanwhile grows.") : ""}</div>
    ${box("What each holding has to earn", needs(d), "", `The lead each share must deliver to be worth its place at its ${INS.fwt()}, and the lead it did deliver. Sums to ${num(d.ir * d.te, 1)}% a year for the fund.`)}</div>
    ${d.gap ? box(`How far it has run from other ${esc(d.gap.seg.toLowerCase())} shares`, `${PLOT("qgap", 210)}<p class="mut">${Math.abs(d.gap.now) >= 2 ? `It stands ${num(Math.abs(d.gap.now), 1)} times its usual distance ${d.gap.now > 0 ? "above" : "below"} its group, which is far.` : `It stands ${num(Math.abs(d.gap.now), 1)} times its usual distance ${d.gap.now > 0 ? "above" : "below"} its group, which is normal.`} ${d.gap.life && d.gap.life < 250 ? `In the last two years half of such a gap closed in about ${d.gap.life} sessions.` : "In the last two years such gaps have shown no habit of closing."} Compared with ${d.gap.peers.map(esc).join(", ")}.</p>`, "", "Zero is its average distance over the past year.") : ""}${foot(d)}`;
  },
  run(el, d) {
    if (!d.found) return; el.qd = d; const q = k => $(`[data-q="${k}"]`, el), l = d.line, x = d.x;
    fit(q("map"), W => mapSvg(d.map, d.isin, W)); d.votes.forEach(([k]) => fit(q(k), W => ruler(d, k, W))); fit(q("curve"), W => curve(d, W)); fit(q("hist"), W => hist(d, W));
    const two = (a, b, p) => [{y: b, c: "var(--k2)", w: 2, name: "Benchmark"}, {y: a, c: "var(--k1)", w: 2.5, name: d.name}];
    plot($("[data-plot=qline]", el), {x: l.d, ends: 1, label: "Growth of 100 rupees, fall from the peak and swings", panes: [{h: 190, name: "₹100 became", log: 1, lines: two(l.a, l.m)}, {h: 90, name: "Below its highest close, %", zero: 1, fmt: v => num(v, 0) + "%", lines: two(l.fa, l.fm).map((s, i) => ({...s, name: i ? "" : "", fill: 0}))}, {h: 90, name: "Swings, % a year", fmt: v => num(v, 0) + "%", lines: two(l.va, l.vm).map(s => ({...s, name: ""}))}],
      read: i => `<b>${esc(day(l.d[i]))}</b><span><i style="background:var(--k1)"></i>${esc(d.name)}: ₹100 became ₹${big(l.a[i])}, ${num(Math.abs(l.fa[i]), 0)}% below its peak, swinging ${num(l.va[i], 0)}% a year</span><span><i style="background:var(--k2)"></i>Benchmark: ₹${big(l.m[i])}, ${num(Math.abs(l.fm[i]), 0)}% below, ${num(l.vm[i], 0)}% a year</span>`});
    const e = $("[data-plot=qexit]", el); if (e) { const v = d.yours ? x.cr : .02 * d.size, D = Array.from({length: 30}, (_, i) => i + 1), c = D.map(n => d.lot.c0 + d.lot.y * d.lot.sd * Math.sqrt(v / n / d.lot.adv)), r = D.map(n => d.lot.sd * Math.sqrt(n / 3)), p = D.map(n => 100 * v / n / d.lot.adv);
      plot(e, {x: D.map(String), xt: i => D[i] === 1 ? "1 session" : String(D[i]), tick: 1, tw: 62, ends: 1, label: "Cost and price risk by number of sessions", panes: [{h: 170, zero: 1, fmt: v => num(v, 1) + "%", lines: [{y: c, c: "var(--k1)", w: 2.5, name: "Trading cost"}, {y: r, c: "var(--k2)", w: 2.5, name: "Price risk"}]}], read: i => `<b>Over ${plur(D[i], "session")}</b><span><i style="background:var(--k1)"></i>costs about ${num(c[i], 2)}%</span><span><i style="background:var(--k2)"></i>the price may move ${num(r[i], 1)}% meanwhile</span><span class="mut">${num(p[i], 0)}% of the usual volume each session</span>`}); }
    const g = $("[data-plot=qgap]", el); if (g) plot(g, {x: d.gap.d, label: "Distance from its group", panes: [{h: 170, zero: 1, band: [-2, 2], min: Math.min(-3, ...d.gap.z.filter(v => !none(v))), max: Math.max(3, ...d.gap.z.filter(v => !none(v))), fmt: v => sg(v, 0), lines: [{y: d.gap.z, c: "var(--k1)", w: 2.5}]}], read: i => `<b>${esc(day(d.gap.d[i]))}</b><span>${sg(d.gap.z[i], 1)} times its usual distance</span>`});
  },
  act: {
    qw(a, B) { const d = B.d; curW.set(d.isin, +a.value); redial(a.closest(".qwt"), d); },
    wback(b, B) { curW.delete(B.d.isin); const w = b.closest(".qwt"); $("input", w).value = B.d.x.w; redial(w, B.d); },
    qgo(b) { const e = $(`#qr-${b.dataset.k}`); e?.scrollIntoView({block: "center", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"}); e?.classList.add("hit"); setTimeout(() => e?.classList.remove("hit"), 1400); },
  },
};
function redial(w, d) { const c = $("[data-q=curve]", w); c.innerHTML = curve(d, c.clientWidth); $("[data-q=reads]", w).innerHTML = reads(d); }

/* ---------- the whole category ---------- */
VIEW.quants = {
  load: o => ask("f_quant", {f: o.f}),
  html(d, o) {
    if (!d.found) return empty(esc(d.why || "Choose a fund first."));
    const w = S("q.who", ""), own = r => o.w ? o.w[r[0]]?.[0] || 0 : r[4], C = d.map.filter(r => r[9]), R = C.filter(r => !w || (w === "own" ? own(r) > .02 : own(r) <= .02)).sort((a, b) => b[7] - a[7] || (b[6] ?? -9) - (a[6] ?? -9)), up = C.filter(r => r[7] >= 2 && r[6] >= 2), dn = C.filter(r => r[7] <= -1 && r[6] <= -1 && own(r) > .02), L = a => a.map(r => `<li>${link(QT(r[0]), esc(r[2]))} <span class="mut">${own(r) > .02 ? `you hold ${num(own(r), 1)}%${INS.fw()}` : "not in your fund"}</span></li>`).join("");
    return `${asked(d, o)}<p class="lead2">${d.wide ? "Your 40 largest holdings and the model's own list on one map; your category has too many companies to draw. Search any other by name." : "Every company of your category on one map."} Across: what its accounts, calls and owners say. Up: how the share has behaved and what it does to your fund. Press a dot to open the company.</p>
    <div class="qtop wide"><div class="qmap"><div data-q="map"></div>${mapKey.replace(/<span><i class="me">.*?<\/span>/, "")}</div><div class="qsd"><h3>Both speak for it</h3><ul>${L(up) || "<li>None today.</li>"}</ul><h3>You hold it, and both speak against it</h3><ul>${L(dn) || "<li>None today.</li>"}</ul></div></div>
    ${box(d.wide ? "The companies on the map, measured" : "Every company, measured", `${chips("q.who", [["", "All", C.length], ["own", "You hold", C.filter(r => own(r) > .02).length], ["not", "You do not hold", C.filter(r => own(r) <= .02).length]], w)}${table(`<th>Company</th><th class="num" data-sort>You${INS.fwh()}</th><th class="num" data-sort>Benchmark</th>${["Lead", "Trend", "Bad month", "Swings", "In your fund", "Way out"].map(h => `<th class="qc">${h}</th>`).join("")}<th class="num" data-sort>Measured</th><th class="num" data-sort>Business</th>`, R.map(r => `<tr><td><a class="co1" href="${QT(r[0])}">${esc(r[2])}</a><span class="s2">${esc(r[3] || "")}</span></td><td class="num">${num(own(r), 2)}</td><td class="num">${num(r[5], 2)}</td>${r[8].map((v, i) => `<td class="qc"><i class="qsq ${v > 0 ? "y" : v < 0 ? "n" : ""}" data-tip="${esc(d.qs[i][1])} ${Vw(v)[0]}"></i></td>`).join("")}<td class="num"><b class="${tone(r[7])}">${sg(r[7], 0)}</b></td><td class="num">${none(r[6]) ? "–" : `<b class="${tone(r[6])}">${sg(r[6], 0)}</b>`}</td></tr>`).join(""))}`, "", "Green counts for the share, red against, by fixed rules listed at the foot of the page.")}${foot(d)}`;
  },
  run(el, d) { if (d.found) fit($("[data-q=map]", el), W => mapSvg(d.map, null, W)); },
  act: {},
};
window.QUANT = {fit, mapSvg, Vw};
}
