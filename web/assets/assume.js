/* What if sales move? VIEW.assume = one company, VIEW.assumes = every company of the category under the same change. The figures come from assume.py; `sum1` is the twin of its `after`. */
"use strict";
{
const {$, $$, esc, none, num, sg, pct, big, tone, plur, link, FILE, sh, srcs, more, chips, box, table, empty, asked, ask, S, put, VIEW} = INS;
const {svg, nice} = CASEBOOK, {fit} = QUANT;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), cr = v => `${v < 0 ? "−" : ""}₹${Math.round(Math.abs(v)).toLocaleString("en-IN")} crore`;
const START = {u: 10, p: 0, m: 0, w: 0}, now = () => ({u: +S("as.u", 10), p: +S("as.p", 0), m: +S("as.m", 0), w: +S("as.w", 0), v: +S("as.v", 1)});
const PE = new Map(), YR = new Map();
const base = o => ({s: o.sales ?? o.s, op: o.op, np: o.np, tax: o.tax, z: o.z ? (Array.isArray(o.z) ? o.z : [o.z.mat, o.z.staff, o.z.other]) : null});

/* sales, operating profit and net profit after the change; the materials move with units, staff does not */
function sum1(o, L) {
  const z = o.z || [100 - 100 * o.op / o.s, 0, 0], q = 1 + L.u / 100, s1 = o.s * q * (1 + L.p / 100), k = o.z ? 1 + L.w / 100 : 1;
  const c = o.s * (z[0] * q * (1 + L.m / 100) + z[1] * k + z[2] * (1 + L.v * L.u / 100) * k) / 100, e = s1 - c + o.op - (o.s - o.s * (z[0] + z[1] + z[2]) / 100);
  return {s: s1, op: e, np: o.np + (e - o.op) * (1 - o.tax / 100)};
}
const LV = one => [["u", "Units it sells", -50, 50, 1], ["p", "Prices it charges", -25, 25, 1], ["m", one && !one.z ? "All its running costs" : "Price of its materials", -30, 30, 1], ...(one && !one.z ? [] : [["w", "Staff and other costs", -25, 25, 1]])];
const CASES = [["Sales up 10%", {u: 10}], ["Sales down 10%", {u: -10}], ["Sales down 25%", {u: -25}], ["Materials 10% dearer", {m: 10}], ["Prices cut 5%", {p: -5}], ["Dearer materials, passed on by half", {m: 10, half: 1}], ["Back to today", {}]];
const what = L => { const t = []; if (L.u) t.push(`${num(Math.abs(L.u), 0)}% ${L.u > 0 ? "more" : "fewer"} units sold`); if (L.p) t.push(`prices ${num(Math.abs(L.p), 0)}% ${L.p > 0 ? "higher" : "lower"}`); if (L.m) t.push(`materials ${num(Math.abs(L.m), 0)}% ${L.m > 0 ? "dearer" : "cheaper"}`); if (L.w) t.push(`staff and other costs ${num(Math.abs(L.w), 0)}% ${L.w > 0 ? "higher" : "lower"}`); return INS.list(t); };
const slide = (k, n, a, b, st, v, sub) => `<div class="islide"><label for="as-${k}">${n}</label><b data-lv="${k}">${v ? sg(v, 0) + "%" : "No change"}</b><input id="as-${k}" type="range" min="${a}" max="${b}" step="${st}" value="${v}" data-in="lv" data-k="${k}"><p class="mut">${sub}</p></div>`;
const caseRow = L => `<div class="ichips">${CASES.map((c, i) => `<button type="button" class="chip" data-act="case" data-k="${i}" aria-pressed="${!c[1].half && ["u", "p", "m", "w"].every(k => (c[1][k] || 0) === L[k])}">${c[0]}</button>`).join("")}</div>`;
const moves = (L, all) => `<div class="aso"><span class="mut">${all ? "Their" : "Its"} other costs, such as freight, power and advertising, move with units sold</span><div class="seg" role="group" aria-label="How far other costs move with sales">${[[1, "Fully"], [.5, "Half"], [0, "Not at all"]].map(([v, t]) => `<button type="button" data-act="ov" data-v="${v}" aria-pressed="${L.v === v}">${t}</button>`).join("")}</div></div>`;

/* ---------- from today's profit to the new one, step by step ---------- */
function steps(o, L) {
  const S0 = {u: 0, p: 0, m: 0, w: 0, v: L.v}, R = [["Profit now", 0, o.np, "t"]]; let at = o.np; const c = {...S0};
  for (const [k, n] of [["u", "Units sold"], ["p", "Prices"], ["m", o.z ? "Materials" : "Running costs"], ["w", "Staff and other costs"]]) { if (!L[k]) continue; c[k] = L[k]; const x = sum1(o, c).np; R.push([n, at, x, x >= at ? "g" : "b"]); at = x; }
  R.push(["Profit after", 0, at, "t"]); return R;
}
function fall(o, L) {
  const R = steps(o, L), v = R.flatMap(r => [r[1], r[2]]), a = Math.min(0, ...v), b = Math.max(0, ...v), X = x => 100 * (x - a) / (b - a || 1);
  return `<ol class="asw">${R.map(r => `<li class="${r[3]}"><span>${r[0]}</span><span class="ct"><i style="left:${X(Math.min(r[1], r[2])).toFixed(2)}%;width:${Math.max(.6, X(Math.max(r[1], r[2])) - X(Math.min(r[1], r[2]))).toFixed(2)}%"></i>${a < 0 ? `<u style="left:${X(0)}%"></u>` : ""}</span><b>${r[3] === "t" ? cr(r[2]) : `${sg(r[2] - r[1] > 0 ? Math.ceil(r[2] - r[1]) : Math.floor(r[2] - r[1]), 0)}`}</b></li>`).join("")}</ol>`;
}
/* ---------- what one per cent does ---------- */
function one1(o, L) {
  const f = k => (sum1(o, {u: 0, p: 0, m: 0, w: 0, v: L.v, [k]: 1}).np - o.np), R = [["1% more units", f("u")], ["1% higher prices", f("p")], [o.z ? "1% dearer materials" : "1% higher running costs", f("m")], ...(o.z ? [["1% higher staff and other costs", f("w")]] : [])], m = Math.max(...R.map(r => Math.abs(r[1]))) || 1, pc = o.np > 0;
  return `<ol class="asw o1">${R.map(r => `<li class="${r[1] >= 0 ? "g" : "b"}"><span>${r[0]}</span><span class="ct"><i style="${r[1] >= 0 ? "left:50%" : `left:${50 - 50 * Math.abs(r[1]) / m}%`};width:${50 * Math.abs(r[1]) / m}%"></i><u style="left:50%"></u></span><b>${pc ? sg(100 * r[1] / o.np, 1) + "%" : sg(r[1], 0) + " cr"}</b></li>`).join("")}</ol>`;
}
/* ---------- the company's own past, beside the sum ---------- */
function past(d, o, L, W) {
  const P = d.past, H = Math.max(230, Math.min(280, W * .45)), l = 8, r = 46, T = 14, B = 34, xs = P.map(p => p[1]), ys = P.map(p => clamp(p[2], -100, 150)), x0 = Math.min(-5, ...xs) - 3, x1 = Math.max(10, ...xs) + 3, y = u => 100 * (sum1(o, {u, p: 0, m: 0, w: 0, v: L.v}).op / o.op - 1), y0 = Math.min(-10, ...ys, Math.max(-100, y(x0))) - 5, y1 = Math.max(15, ...ys, Math.min(150, y(x1))) + 5;
  const X = v => l + (W - l - r) * (v - x0) / (x1 - x0), Y = v => T + (H - T - B) * (y1 - v) / (y1 - y0);
  let s = nice(y0, y1, 5).map(t => `<line class="${t ? "gl" : "zl"}" x1="${l}" x2="${W - r}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${W - r + 6}" y="${Y(t) + 4}">${sg(t, 0)}%</text>`).join("") + nice(x0, x1, W < 420 ? 4 : 6).map(t => `<text x="${X(t)}" y="${H - 14}" text-anchor="middle">${sg(t, 0)}%</text>`).join("") + `<line class="zl" x1="${X(0)}" x2="${X(0)}" y1="${T}" y2="${H - B}"/>`;
  const pts = Array.from({length: 41}, (_, i) => x0 + (x1 - x0) * i / 40).filter(u => y(u) >= y0 && y(u) <= y1); s += `<path class="ql" d="M${pts.map(u => X(u).toFixed(1) + " " + Y(y(u)).toFixed(1)).join("L")}"/>`;
  const used = []; s += P.map(p => { const a = X(p[1]), b = Y(clamp(p[2], y0, y1)), hit = y => used.some(q => Math.abs(q[0] - a) < 36 && Math.abs(q[1] - y) < 14) || P.some(q => q !== p && Math.abs(X(q[1]) - a) < 24 && Math.abs(Y(clamp(q[2], y0, y1)) - y + 5) < 11), ty = !hit(b - 9) ? b - 9 : !hit(b + 18) ? b + 18 : null; if (ty) used.push([a, ty]); return `<g data-tip="${p[0]}: sales ${sg(p[1])}%, operating profit ${sg(p[2])}%"><circle class="qme" cx="${a}" cy="${b}" r="5.5"/>${ty ? `<text x="${a}" y="${ty}" text-anchor="middle">${p[0]}</text>` : ""}</g>`; }).join("");
  if (L.u) { const a = X(clamp(L.u, x0, x1)), b = Y(clamp(y(clamp(L.u, x0, x1)), y0, y1)); s += `<circle class="qn0" cx="${a}" cy="${b}" r="8"/>`; }
  return svg(W, H, s, "Sales growth and operating profit growth of each year, with the line this page uses");
}
const pastSay = (d, o, L) => {
  const P = d.past.filter(p => Math.abs(p[1]) >= 3); if (P.length < 4) return "";
  const q = P.map(p => p[2] / p[1]).sort((a, b) => a - b), m = q.length % 2 ? q[(q.length - 1) / 2] : (q[q.length / 2 - 1] + q[q.length / 2]) / 2, y = sum1(o, {u: 1, p: 0, m: 0, w: 0, v: L.v}).op / o.op * 100 - 100;
  return `In the middle one of ${P.length} past years, each 1% of sales came with ${num(m, 1)}% of operating profit. The sum on this page uses ${num(y, 1)}%. ${Math.abs(m - y) < .6 ? "The two are close." : m > y ? "The past moved more, because prices and material costs changed as well." : "The past moved less: costs grew along with sales, so take the sum as the generous case."}`;
};

/* ---------- what the price already needs ---------- */
function need(d, o, L) {
  if (o.np <= 0 || !d.usual || d.past.length < 1) return ""; const t = d.mcap / d.usual, g = 100 * (t / o.np - 1), per = k => 100 * (sum1(o, {u: 0, p: 0, m: 0, w: 0, v: L.v, [k]: 1}).np - o.np) / o.np, u = g / per("u"), p = g / per("p");
  const f = x => x > 200 ? "more than three times as many" : `${num(Math.abs(x), 0)}% ${x > 0 ? "more" : "fewer"}`;
  return Math.abs(g) < 4 ? `<p>Buyers pay ₹${num(d.pe, 0)} for ₹1 of its profit, about what they usually pay (₹${num(d.usual, 0)}). The price asks for nothing special.</p>`
    : g > 0 ? `<p>Buyers pay ₹${num(d.pe, 0)} for ₹1 of its profit. They usually paid ₹${num(d.usual, 0)}. To be worth ${`₹${Math.round(d.price).toLocaleString("en-IN")}`} at the usual price, it has to earn ${cr(t)} a year, <b>${num(g, 0)}% more than now</b>.</p><p>With today's costs that takes ${f(u)} units, or prices ${num(p, 1)}% higher with no customer lost.</p>`
    : `<p>Buyers pay ₹${num(d.pe, 0)} for ₹1 of its profit, below the ₹${num(d.usual, 0)} they usually paid. At the usual price the share would be worth the same with <b>${num(-g, 0)}% less profit</b>, which is what ${f(u)} units would do.</p>`;
}

/* ---------- the answer beside the sliders ---------- */
function answer(d, o, L) {
  const r = sum1(o, L), pe = PE.get(d.isin) ?? d.pe, val = r.np > 0 && d.pe ? d.price * (r.np / o.np) * (pe / d.pe) : null, ch = val ? 100 * (val / d.price - 1) : null, dp = o.np > 0 ? 100 * (r.np / o.np - 1) : null;
  const w = what(L), more1 = o.np <= 0 ? (r.np > o.np ? r.np > 0 ? `its loss of ${cr(-o.np)} turns into a profit of ${cr(r.np)}` : `its loss narrows from ${cr(-o.np)} to ${cr(-r.np)}` : r.np < o.np ? `its loss grows from ${cr(-o.np)} to ${cr(-r.np)}` : "") : r.np <= 0 ? `its profit of ${cr(o.np)} turns into a loss of ${cr(-r.np)}` : `its profit ${dp >= 0 ? "rises" : "falls"} ${num(Math.abs(dp), 0)}%, from ${cr(o.np)} to ${cr(r.np)}`;
  const row = (n, a, b, c) => `<div><dt>${n}</dt><dd><small>${a}</small>${b}${none(c) ? "" : `<em class="${tone(c)}">${sg(c, 0)}%</em>`}</dd></div>`;
  return `<p class="asay">${w ? `With ${w} for a full year, ${more1}.` : `Move a slider. Everything starts from the last four quarters, to ${esc(d.to)}.`}</p>
    ${fall(o, L)}
    <dl class="asd">${row("Sales", cr(o.s), cr(r.s), 100 * (r.s / o.s - 1))}${row("Operating profit", cr(o.op), cr(r.op), o.op > 0 ? 100 * (r.op / o.op - 1) : null)}${row("Kept from ₹100 of sales", `₹${num(100 * o.op / o.s, 1)}`, `₹${num(100 * r.op / r.s, 1)}`)}${d.pe ? row(`Share price at ₹${num(pe, 0)} for ₹1 of profit`, `₹${Math.round(d.price).toLocaleString("en-IN")}`, val ? `₹${Math.round(val).toLocaleString("en-IN")}` : "No profit to value", ch) : ""}</dl>
    ${none(ch) || !(d.w || d.b) ? "" : `<p class="asf">${d.w ? `You hold ${num(d.w, 2)}%${INS.fw()}, so the fund would ${ch >= 0 ? "gain" : "lose"} <b class="${tone(ch)}">${num(Math.abs(d.w * ch / 100), 2)}%</b>. The benchmark, with ${num(d.b, 2)}%, would ${ch >= 0 ? "gain" : "lose"} ${num(Math.abs(d.b * ch / 100), 2)}%.` : `You hold none. The benchmark, with ${num(d.b, 2)}%, would ${ch >= 0 ? "gain" : "lose"} ${num(Math.abs(d.b * ch / 100), 2)}%.`}</p>`}
    ${d.pe ? "" : `<p class="mut">It made a loss over the last four quarters, so there is no price for ₹1 of profit to work with.</p>`}`;
}

/* ---------- the brokers' next years, open to change ---------- */
function years(d) {
  const A = d.ahead, z = A?.rows?.at(-1), b = A?.base; if (!A?.same || !z?.sales || !(z.keep > 0) || !(z.pe > 0) || !(b?.sales > 0) || !A.shares) return null;
  const n = A.rows.length, s0 = {g: Math.round(100 * ((z.sales / b.sales) ** (1 / n) - 1)), m: Math.round(z.keep * 10) / 10, pe: Math.round(A.target?.pe || z.pe)}, w = YR.get(d.isin) || s0, v = b.sales * (1 + w.g / 100) ** n * w.m / 100 / A.shares * w.pe, t = Math.max(.25, (new Date(z.name.replace(" ", " 28, ")) - Date.now()) / 31557600000), top = x => Math.max(10, Math.ceil(x * 2 / 10) * 10);
  return {A, z, b, n, s0, w, v, gap: 100 * (v / A.price - 1), pa: 100 * ((v / A.price) ** (1 / t) - 1), keys: [["g", "Sales grow each year by", -20, Math.max(40, top(s0.g)), 1, x => `${sg(x, 0)}%`, `Brokers assume ${s0.g}% a year`], ["m", "Kept as profit from ₹100 of sales", 0, top(s0.m), .5, x => `₹${num(x, 1)}`, `Brokers assume ₹${s0.m}${none(b.profit) ? "" : `. It kept ₹${num(100 * b.profit / b.sales, 1)} in ${esc(b.name)}`}`], ["pe", "What buyers pay for ₹1 of profit", 1, Math.max(top(s0.pe), Math.ceil(z.pe / 10) * 10 + 10), 1, x => `₹${num(x, 0)}`, `The average target assumes ₹${s0.pe}. Today's price is ₹${num(z.pe, 0)} on the same profit`]]};
}
function yearSay(d) {
  const y = years(d), A = y.A, t = A.target || {}, m = Math.max(y.v, A.price, t.high || 0) * 1.04, bar = (n, v, c, e = "") => `<li class="${c}"><span>${n}</span><span class="ct"><i style="left:0;width:${100 * v / m}%"></i>${e}</span><b>₹${Math.round(v).toLocaleString("en-IN")}</b></li>`;
  return `<p class="asay">On your numbers the share is worth ₹${Math.round(y.v).toLocaleString("en-IN")} in ${esc(y.z.name)}, <b class="${tone(y.gap)}">${sg(y.gap, 0)}%</b> from today, or ${sg(y.pa, 0)}% a year before tax.</p><ol class="asw yr">${bar("Price now", A.price, "t")}${bar("Your case", y.v, y.v >= A.price ? "g" : "b")}${t.mean ? bar("Brokers' average target", t.mean, "kk", t.low ? `<em style="left:${100 * t.low / m}%;width:${100 * (t.high - t.low) / m}%" data-tip="Targets run from ₹${Math.round(t.low).toLocaleString("en-IN")} to ₹${Math.round(t.high).toLocaleString("en-IN")}"></em>` : "") : ""}</ol>`;
}

const paint = (B, L) => { const d = B.d.one, o = base(d); $(".asx", B.el).innerHTML = answer(d, o, L); for (const k of ["one1", "need"]) { const e = $(`[data-q=${k}]`, B.el); if (e) e.innerHTML = k === "one1" ? one1(o, L) : need(d, o, L); } const p = $("[data-q=past]", B.el); if (p) p.innerHTML = past(d, o, L, p.clientWidth); const s = $("[data-q=pasts]", B.el); if (s) s.textContent = pastSay(d, o, L); };
const relabel = (B, L) => { for (const k of ["u", "p", "m", "w"]) { const e = $(`[data-lv=${k}]`, B.el), a = $("#as-" + k, B.el); if (e) e.textContent = L[k] ? sg(L[k], 0) + "%" : "No change"; if (a) a.value = L[k]; } $$("[data-act=case]", B.el).forEach((b, i) => b.setAttribute("aria-pressed", !CASES[i][1].half && ["u", "p", "m", "w"].every(k => (CASES[i][1][k] || 0) === L[k]))); };
const half = d => { const z = d.one ? base(d.one).z : null; return z ? Math.round(z[0] * 10 / 2 / 100) : 3; };          // the price rise that covers half of a 10% rise in materials
const act = redo => ({
  lv(a, B) { put("as." + a.dataset.k, +a.value); const L = now(); relabel(B, L); redo(B, L); },
  case(b, B) { const c = CASES[+b.dataset.k][1]; for (const k of ["u", "p", "m", "w"]) put("as." + k, c[k] || 0); if (c.half) put("as.p", half(B.d)); const L = now(); relabel(B, L); redo(B, L); },
  ov(b, B) { put("as.v", +b.dataset.v); const L = now(); $$("[data-act=ov]", B.el).forEach(x => x.setAttribute("aria-pressed", +x.dataset.v === L.v)); redo(B, L); },
});
const notes = d => `<details class="idet"><summary>How the sum works, and what it leaves out</summary><ul class="ibl"><li>It starts from the last four filed quarters and keeps the change for a full year. Materials move with the units sold. Staff does not. Interest, wear, other income and the tax rate stay as they are.</li><li>A price rise is assumed to lose no customer, and a price cut to win none. In life both move together, so set both sliders.</li><li>The split over materials, staff and other costs comes from the results the company filed. It is used only when it gives the same margin as the accounts, within ₹3 of every ₹100.</li><li>The share value is profit times what buyers pay today for ₹1 of profit. Buyers usually pay less after bad news and more after good news, so real moves tend to be larger than the sum.</li><li>It is arithmetic on your assumptions. It does not say what sales will do.</li></ul></details>${srcs(d.src)}`;
const pickr = (tab, sub, ph) => `<span class="pk nar" x-data="picker('stocks', function(id) { this.to(${tab === "file" ? `'file', id, 'assume'` : `'${tab}', id`}) })"><input type="search" class="mini" x-model="w" @input="shown = true; i = 0" @focus="shown = true" @blur.debounce.150ms="shown = false" @keydown="key($event)" placeholder="${ph}" aria-label="${ph}" role="combobox" :aria-expanded="shown && hits.length > 0" :aria-controls="uid"><ul x-show="shown && hits.length" :id="uid" role="listbox"><template x-for="(h, n) in hits" :key="h.id"><li role="option" :aria-selected="n === i" @mousedown.prevent="take(h)"><b x-text="h.t"></b><span x-text="h.s"></span></li></template></ul></span>`;

VIEW.assume = {
  load: o => ask("f_assume", {f: o.f, isin: o.a[0]}),
  html(D, o) {
    if (!D.found) return empty(esc(D.why)); if (!D.one) return empty(esc(D.miss || "We hold no accounts for this company."));
    const d = D.one, L = now(), b = base(d), y = years(d), z = d.z, sub = {u: `${cr(b.s)} of sales over the last four quarters, to ${esc(d.to)}`, p: "The same goods, sold dearer or cheaper", m: z ? `₹${num(z.mat, 0)} of every ₹100 of sales` : `₹${num(100 - 100 * b.op / b.s, 0)} of every ₹100 of sales`, w: z ? `Staff ₹${num(z.staff, 0)} and other costs ₹${num(z.other, 0)} of every ₹100` : ""};
    if (L.w && !d.z) L.w = 0;
    return `${caseRow(L)}<div class="asg"><section class="asc"><div class="wis one">${LV(d).map(([k, n, a, e, st]) => slide(k, n, a, e, st, L[k], sub[k])).join("")}
      ${d.pe ? `<div class="islide"><label for="as-pe">What buyers pay for ₹1 of profit</label><b data-lv="pe">₹${num(PE.get(d.isin) ?? d.pe, 0)}</b><input id="as-pe" type="range" min="5" max="${Math.max(60, Math.ceil(d.pe * 1.5 / 10) * 10)}" step="1" value="${Math.round(PE.get(d.isin) ?? d.pe)}" data-in="pe"><p class="mut">₹${num(d.pe, 0)} now${d.usual ? `, usually ₹${num(d.usual, 0)}` : ""}${d.peer ? `, its industry ₹${num(d.peer, 0)}` : ""}</p></div>` : ""}</div>
      ${z ? moves(L) : `<p class="mut">We hold no filed cost lines for this company, so all running costs are assumed to move with units sold. That makes the effect of sales look smaller than it probably is.</p>`}</section><div><section class="asx" aria-live="polite">${answer(d, b, L)}</section>${d.usual && b.np > 0 ? box("What today's price already asks for", `<div class="asn" data-q="need">${need(d, b, L)}</div>`) : ""}</div></div>
    <div class="ih">${box("What one per cent does to its profit", `<div data-q="one1">${one1(b, L)}</div><p class="mut">${z ? `Cost lines from the results of ${esc(z.from)} to ${esc(z.to)}, ${link(z.url, `filed ${esc(z.at)}`)}.` : ""}</p>`, "", "The longest bar is the line to ask the management about.")}
    ${d.past.length >= 4 && b.op > 0 ? box("Did the past behave like this?", `<div data-q="past"></div><p data-q="pasts">${pastSay(d, b, L)}</p>`, link(d.url, "Its yearly accounts"), "Each dot is one year: across, how much sales changed; up, how much operating profit changed. The line is the sum on this page, the ring is your slider.") : ""}</div>
    ${y ? box("The next years, starting from the brokers' averages", `<div class="asg"><div class="wis one">${y.keys.map(([k, n, a, e, st, f, was]) => `<div class="islide"><label for="ay-${k}">${n}</label><b data-ly="${k}">${f(y.w[k])}</b><input id="ay-${k}" type="range" min="${a}" max="${e}" step="${st}" value="${y.w[k]}" data-in="yr" data-k="${k}"><p class="mut">${was}</p></div>`).join("")}<button type="button" class="act" data-act="yback">Back to the brokers' averages</button></div><div class="asy">${yearSay(d)}</div></div>${d.ahead.note ? `<p class="mut">${esc(d.ahead.note)}</p>` : ""}`, more(`${FILE(d.isin)}/books`, "The statements"), `Broker estimates, assumed. Yahoo's averages of ${esc(d.ahead.on || "")}.`) : box("The next years", empty("No usable broker estimates of its sales and profit are published, so there is nothing to start from."))}
    ${notes(D)}`;
  },
  run(el, D) { if (!D.one) return; const p = $("[data-q=past]", el), o = base(D.one); fit(p, W => past(D.one, o, now(), W)); },
  act: {...act(paint),
    pe(a, B) { PE.set(B.d.one.isin, +a.value); $("[data-lv=pe]", B.el).textContent = `₹${num(+a.value, 0)}`; paint(B, now()); },
    yr(a, B) { const d = B.d.one, y = years(d); YR.set(d.isin, {...y.w, [a.dataset.k]: +a.value}); $(`[data-ly=${a.dataset.k}]`, B.el).textContent = y.keys.find(k => k[0] === a.dataset.k)[5](+a.value); $(".asy", B.el).innerHTML = yearSay(d); },
    yback(b, B) { const d = B.d.one; YR.delete(d.isin); const y = years(d); for (const k of y.keys) { $("#ay-" + k[0], B.el).value = y.w[k[0]]; $(`[data-ly=${k[0]}]`, B.el).textContent = k[5](y.w[k[0]]); } $(".asy", B.el).innerHTML = yearSay(d); }},
};

/* ---------- the whole category under one change ---------- */
function field(D, L) {
  const R = D.rows.map(r => { const o = base(r), a = sum1(o, {...L, w: r.z ? L.w : 0}), y = r.cap ? 100 * r.np / r.cap : 0, y1 = r.cap ? 100 * a.np / r.cap : 0; return {...r, a, y, y1, ch: r.np > 0 ? 100 * (a.np / r.np - 1) : null}; }), look = k => R.reduce((s, r) => [s[0] + r[k] * r.y / 100, s[1] + r[k] * r.y1 / 100, s[2] + r[k]], [0, 0, 0]);
  const me = look("w"), b = look("b"), g = x => x[0] > 0 ? 100 * (x[1] / x[0] - 1) : null, w = S("as.set", "own"), Q = R.filter(r => w === "own" ? r.w > .02 : w === "miss" ? r.cat && r.w <= .02 : w === "model" ? r.side : true), hurt = L.u || L.p || L.m || L.w;
  const V = [...Q].sort((p, q) => (none(p.ch) ? 1 : 0) - (none(q.ch) ? 1 : 0) || Math.abs(q.ch) - Math.abs(p.ch)), top = Math.min(150, Math.max(10, ...V.map(r => Math.abs(r.ch || 0))));
  const say = hurt ? `With ${what(L)} everywhere for a year, the companies in your fund would earn ${num(Math.abs(g(me)), 0)}% ${g(me) >= 0 ? "more" : "less"}, and those in the benchmark ${num(Math.abs(g(b)), 0)}% ${g(b) >= 0 ? "more" : "less"}.` : "Move a slider to change every company at once.";
  const li = r => { const h = none(r.ch) ? 0 : Math.min(top, Math.abs(r.ch)) / top * 50; return `<a class="asr" href="${FILE(r.isin)}/assume" data-tip="${esc(r.name)}: profit ${cr(r.np)} now, ${cr(r.a.np)} after"><span>${esc(r.name)}<small>${r.w > .02 ? `You ${num(r.w, 2)}%` : r.side ? `The model ${r.side === "watch" ? "likes it" : "would avoid it"}` : "Not held"}${r.z ? "" : ", no cost lines"}</small></span><span class="ct"><i class="${r.ch >= 0 ? "g" : "b"}" style="${r.ch >= 0 ? "left:50%" : `left:${50 - h}%`};width:${h}%"></i><u style="left:50%"></u></span><b class="${tone(r.ch)}">${none(r.ch) ? (r.a.np > 0 ? "Turns a profit" : r.a.np > r.np ? "Loses less" : r.a.np < r.np ? "Loses more" : "Loss") : r.a.np <= 0 ? "To a loss" : sg(r.ch, 0) + "%"}</b></a>`; };
  return `<p class="asay">${say}</p><p class="mut">For every ₹100 in the fund the companies earn ₹${num(me[0], 2)} a year, and would earn ₹${num(me[1], 2)}. For the benchmark it is ₹${num(b[0], 2)}, and would be ₹${num(b[1], 2)}. Loss-making companies count as minus.</p>${chips("as.set", [["own", "You hold", R.filter(r => r.w > .02).length], ["miss", "You do not hold", R.filter(r => r.cat && r.w <= .02).length], ["model", "The model's list", R.filter(r => r.side).length], ["all", "All", R.length]], w)}<div class="ascol">${V.map(li).join("") || empty("None.")}</div>`;
}
VIEW.assumes = {
  load: o => ask("f_assume", {f: o.f}),
  html(D, o) {
    if (!D.found) return `${asked(D, o)}${empty(esc(D.why))}`; const L = now();
    return `${asked(D, o)}<div class="asp"><p class="lead2">Start with one company, or move all of them at once further down.</p><div class="asq">${pickr("assume", "", "Pick a company")}<p class="sug">${D.rows.filter(r => r.w > .02).slice(0, 10).map(r => `<a class="chip" href="#/assume/${r.isin}">${esc(r.name)}</a>`).join("")}</p></div></div>
    ${box("Every company at once", `${caseRow(L)}<div class="wis four">${LV(null).map(([k, n, a, e, st]) => slide(k, {u: "Units they sell", p: "Prices they charge", m: "Price of their materials", w: "Staff and other costs"}[k], a, e, st, L[k], {u: "The same change for all", p: "The same goods, dearer or cheaper", m: "From each company's filed share of sales", w: "From each company's filed share of sales"}[k])).join("")}</div>${moves(L, 1)}<div class="asf1">${field(D, L)}</div>`, "", "How far each company's profit would move, the largest first. Press a name to open it.")}
    ${D.no.length ? `<p class="mut">Not counted: ${D.no.map(x => esc(x[0])).join(", ")}.</p>` : ""}${notes(D)}`;
  },
  run() {},
  act: act((B, L) => $(".asf1", B.el).innerHTML = field(B.d, L)),
};
}
