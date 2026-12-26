/* Supply chain page: who sells to whom, drawn as arrows whose width is money. Data: /api/plain/supply (dashboard/supply.py). */
"use strict";
{
const {ls, esc} = window.kit, {num, sign, step} = window.term;
const rs = v => v >= 1e5 ? `₹${(v / 1e5).toFixed(v >= 1e6 ? 0 : 1)} lakh cr` : `₹${num(v, 0)} cr`;
const pc = v => v >= 10 ? v.toFixed(0) + "%" : v >= .95 ? v.toFixed(1).replace(/\.0$/, "") + "%" : "under 1%";
const mv = v => v == null ? "" : `<em class="hx ${step(v, 2)}">${sign(v)}${Math.abs(v).toFixed(1)}%</em>`;
const FINAL = 5;

/* an arrow with a body of width w: from (x0, y0) to (x1, y1), both given at the middle of the band */
function arrow(x0, y0, x1, y1, w, tip = Math.min(11, Math.max(6, w * .5))) {
  const h = w / 2, e = x1 - tip, m = x0 + (e - x0) * .5, g = Math.max(h, 4.5), f = v => v.toFixed(1);
  return `M${f(x0)} ${f(y0 - h)}C${f(m)} ${f(y0 - h)} ${f(m)} ${f(y1 - h)} ${f(e)} ${f(y1 - h)}V${f(y1 - g)}L${f(x1)} ${f(y1)}L${f(e)} ${f(y1 + g)}V${f(y1 + h)}C${f(m)} ${f(y1 + h)} ${f(m)} ${f(y0 + h)} ${f(x0)} ${f(y0 + h)}Z`;
}
const spine = (x0, y0, x1, y1) => { const m = (x0 + x1) / 2; return `M${x0.toFixed(1)} ${y0.toFixed(1)}C${m.toFixed(1)} ${y0.toFixed(1)} ${m.toFixed(1)} ${y1.toFixed(1)} ${(x1 - 9).toFixed(1)} ${y1.toFixed(1)}`; };

/* the figures behind one sector: its biggest suppliers and buyers, the rest folded into one card */
function around(d, at, top) {
  const N = d.nodes, side = (i, o) => {
    const l = d.flows.filter(f => f[i] === at && f[o] !== at).map(f => ({k: f[o], v: f[2]})).sort((a, b) => b.v - a.v), rest = l.slice(top);
    return {all: l, sum: l.reduce((s, r) => s + r.v, 0), show: rest.length > 1 ? [...l.slice(0, top), {k: "", v: rest.reduce((s, r) => s + r.v, 0), n: rest.length}] : l};
  };
  return {n: N[at], in: side(1, 0), out: side(0, 1), self: d.flows.find(f => f[0] === at && f[1] === at)?.[2] || 0};
}
/* second step: a supplier's own suppliers, in proportion to how much of that supplier's output comes here; the same outwards */
function beyond(d, at, near, out, most) {
  const m = new Map();
  for (const r of near.filter(r => r.k && d.nodes[r.k].stage !== FINAL).slice(0, 5)) {
    const tot = d.nodes[r.k].total; if (!tot) continue;
    d.flows.filter(f => f[out ? 0 : 1] === r.k && f[0] !== f[1] && f[out ? 1 : 0] !== at).sort((a, b) => b[2] - a[2]).slice(0, 3).forEach(f => { const k = f[out ? 1 : 0], v = r.v * f[2] / tot, e = m.get(k) || {k, v: 0, via: []}; e.v += v; e.via.push([r.k, v]); m.set(k, e); });
  }
  return [...m.values()].sort((a, b) => b.v - a.v).slice(0, most);
}

function chain(box, o) {
  const W = box.clientWidth, H = box.clientHeight, d = o.d, at = o.at; if (W < 80 || W >= 640 && H < 80 || !d?.nodes[at]) { box.innerHTML = ""; return; }
  if (W < 640) return small(box, o);
  const two = o.steps === 2 && W >= 1000, head = 26, room = H - head, gap = 7, min = two ? 40 : 43, top = Math.max(4, Math.min(10, Math.floor((room + gap) / (min + gap)) - 1)), a = around(d, at, top), N = d.nodes;
  const L = [a.in.show, a.out.show, ...(two ? [beyond(d, at, a.in.show, false, 9), beyond(d, at, a.out.show, true, 9)] : [])].map(l => l.map(r => ({...r})));
  const tall = (l, k) => l.reduce((s, r) => s + Math.max(min, k * r.v), 0) + gap * Math.max(0, l.length - 1);
  let k = 1; { let lo = 0, hi = 1; for (let i = 0; i < 50; i++) { const m = (lo + hi) / 2; L.every(l => tall(l, m) <= room) && Math.max(a.in.sum, a.out.sum) * m <= room * .92 ? lo = m : hi = m; } k = lo; }      // one scale for every arrow on the picture
  const cw = two ? Math.min(200, W * .15) : Math.min(258, W * .235), mw = two ? Math.min(216, W * .17) : Math.min(268, W * .23), cx = (W - mw) / 2, xs = two ? [cw + (cx - 2 * cw) / 2, W - 2 * cw - (cx - 2 * cw) / 2, 0, W - cw] : [0, W - cw];
  const pos = {}; L.forEach((l, c) => { let y = head + (room - tall(l, k)) / 2; for (const r of l) { r.h = Math.max(min, k * r.v); r.x = xs[c]; r.y = y; r.m = y + r.h / 2; r.w = Math.max(1.5, k * r.v); y += r.h + gap; if (r.k) pos[c + r.k] = r; } });
  const mh = Math.min(room, Math.max(188, k * Math.max(a.in.sum, a.out.sum) + 16)), my = head + (room - mh) / 2, bands = [], put = (cls, id, x0, y0, x1, y1, w, tip) => bands.push(`<g class="ar ${cls}${/far/.test(cls) ? "" : " top"}" data-a="${id}" data-tip="${esc(tip)}"><path d="${arrow(x0, y0, x1, y1, w)}"/><path class="run" d="${spine(x0, y0, x1, y1)}"/></g>`);
  const nm = r => r.k ? N[r.k].name : `${r.n} more`;
  const stack = (l, sum, f) => { let y = my + mh / 2 - k * sum / 2; for (const r of l) { f(r, y + k * r.v / 2); y += k * r.v; } };
  stack(L[0], a.in.sum, (r, y) => put("in", "0" + r.k, r.x + cw + 1, r.m, cx - 2, y, r.w, `${nm(r)} to ${a.n.name}: ${rs(r.v)}, ${pc(100 * r.v / a.n.buys)} of what it buys`));
  stack(L[1], a.out.sum, (r, y) => put("out", "1" + r.k, cx + mw + 1, y, r.x - 2, r.m, r.w, `${a.n.name} to ${nm(r)}: ${rs(r.v)}, ${pc(100 * r.v / a.n.total)} of its sales`));
  if (two) for (const c of [2, 3]) for (const r of L[c]) { let y = r.m - k * r.v / 2; for (const [q, v] of r.via) { const p = pos[c - 2 + q], w = Math.max(1.2, k * v); y += k * v / 2; c === 2 ? put("in far", `2${r.k} 0${q}`, r.x + cw + 1, y, p.x - 2, p.m, w, `${N[r.k].name} inside ${N[q].name}: about ${rs(v)} reaches ${a.n.name}`) : put("out far", `3${r.k} 1${q}`, p.x + cw + 1, p.m, r.x - 2, y, w, `${a.n.name} inside ${N[q].name}: about ${rs(v)} goes on to ${N[r.k].name}`); y += k * v / 2; } }
  const card = (r, c) => { const n = N[r.k], far = c > 1, share = c % 2 ? r.v / a.n.total : r.v / a.n.buys, t = r.h >= 40;
    return r.k ? `<button class="nd ${n.stage === FINAL ? "end" : ""} ${r.h < 56 ? "s" : ""}" data-n="${c}${r.k}" data-go="${r.k}" style="left:${r.x.toFixed(1)}px;top:${r.y.toFixed(1)}px;width:${cw.toFixed(1)}px;height:${r.h.toFixed(1)}px"><b>${esc(n.name)}</b><span>${far ? "about " : ""}${rs(r.v)}${far || !t ? "" : `<i>${pc(100 * share)}</i>`}</span>${two ? "" : mv(n[o.span])}</button>`
      : `<div class="nd rest s" data-n="${c}" style="left:${r.x.toFixed(1)}px;top:${r.y.toFixed(1)}px;width:${cw.toFixed(1)}px;height:${r.h.toFixed(1)}px"><b>${r.n} more</b><span>${rs(r.v)}<i>${pc(100 * share)}</i></span></div>`; };
  const heads = [[xs[0], cw, `What ${a.n.stage === FINAL ? "they buy" : "it buys"}`, a.n.buys], ...(a.n.stage === FINAL ? [] : [[xs[1], cw, "Who buys it", a.n.total]]), ...(two ? [[0, cw, "One step further back"], [W - cw, cw, "Where it goes next"]] : [])];
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(`${a.n.name}: ${a.in.all.length} suppliers and ${a.out.all.length} buyers. The tables below hold the same figures.`)}">${bands.sort((p, q) => q.includes("far") - p.includes("far")).join("")}</svg>`
    + heads.map(h => `<p class="nh" style="left:${h[0]}px;width:${h[1]}px"><b>${h[2]}</b></p>`).join("")
    + `<div class="nd mid" style="left:${cx.toFixed(1)}px;top:${my.toFixed(1)}px;width:${mw.toFixed(1)}px;height:${mh.toFixed(1)}px"><h3>${esc(a.n.name)}</h3><p class="big">${rs(a.n.total || a.n.buys)}</p><p>${a.n.stage === FINAL ? "spent on goods and services" : "used in a year"}</p>${a.n.count ? `<p class="mvp">${mv(a.n[o.span])} <span>${a.n.count} listed</span></p>` : ""}${a.n.imported >= 1 ? `<p>${pc(a.n.imported)} comes from abroad</p>` : ""}${a.self > .03 * a.n.total && a.n.total ? `<p>${rs(a.self)} stays inside the sector</p>` : ""}</div>`
    + L.map((l, c) => l.map(r => card(r, c)).join("")).join("");
}

/* phone: the same picture read downwards */
function small(box, o) {
  const d = o.d, a = around(d, o.at, 7), N = d.nodes, big = Math.max(...a.in.show.map(r => r.v), ...a.out.show.map(r => r.v), 1);
  const li = (r, tot) => `<li>${r.k ? `<button class="nd" data-go="${r.k}">` : `<div class="nd rest">`}<b>${esc(r.k ? N[r.k].name : r.n + " more")}</b><span>${rs(r.v)}<i>${pc(100 * r.v / tot)}</i></span>${r.k ? mv(N[r.k][o.span]) : ""}<u style="width:${(100 * r.v / big).toFixed(1)}%"></u>${r.k ? "</button>" : "</div>"}</li>`;
  const down = `<svg class="dn" viewBox="0 0 24 28" aria-hidden="true"><path d="M12 0v20m-7-6 7 8 7-8"/></svg>`;
  box.innerHTML = `<div class="sm"><h4>${a.n.stage === FINAL ? "What they buy" : "What it buys"}</h4><ul>${a.in.show.map(r => li(r, a.n.buys)).join("")}</ul>${down}<div class="nd mid"><h3>${esc(a.n.name)}</h3><p class="big">${rs(a.n.total || a.n.buys)}</p><p class="mvp">${a.n.count ? mv(a.n[o.span]) + `<span>${a.n.count} listed</span>` : ""}</p></div>${a.out.show.length ? `${down}<h4>Who buys it</h4><ul class="gx">${a.out.show.map(r => li(r, a.n.total)).join("")}</ul>` : ""}</div>`;
}

/* the whole economy: six columns, one arrow for each of the largest flows */
function web(box, o) {
  const W = box.clientWidth, H = box.clientHeight, d = o.d; if (W < 80 || W >= 640 && H < 80 || !d) { box.innerHTML = ""; return; }
  if (W < 640) { box.innerHTML = `<div class="sm">${d.stages.map((s, i) => `<h4>${esc(s)}</h4><ul class="two">${Object.entries(d.nodes).filter(([, n]) => n.stage === i).sort((p, q) => (q[1].total || q[1].buys) - (p[1].total || p[1].buys)).map(([k, n]) => `<li><button class="nd" data-go="${k}"><b>${esc(n.name)}</b><span>${rs(n.total || n.buys)}</span>${mv(n[o.span])}</button></li>`).join("")}</ul>`).join("")}</div>`; return; }
  const head = 26, gap = 6, N = d.nodes, cols = d.stages.map((_, i) => Object.keys(N).filter(k => N[k].stage === i)), F = d.flows.filter(f => f[0] !== f[1]).sort((a, b) => b[2] - a[2]).slice(0, o.n || 80);
  const ord = {}; cols.forEach(c => c.forEach((k, i) => ord[k] = (i + .5) / c.length));
  for (let t = 0; t < 12; t++) for (const c of t % 2 ? cols : [...cols].reverse()) { const pull = k => { let s = 0, w = 0; for (const [a, b, v] of F) { const q = a === k ? b : b === k ? a : null; if (q && N[q].stage !== N[k].stage) { s += ord[q] * v; w += v; } } return w ? s / w : ord[k]; }; const p = Object.fromEntries(c.map(k => [k, pull(k)])); c.sort((a, b) => p[a] - p[b]); c.forEach((k, i) => ord[k] = (i + .5) / c.length); }      // order each column so that arrows cross less
  const cw = Math.min(186, W * .138), sx = (W - cw) / (cols.length - 1), at = {}, big = Math.max(...F.map(f => f[2])), top = F[Math.min(12, F.length) - 1]?.[2];      // the 12 largest run once when the drawing opens
  cols.forEach((c, i) => { const h = Math.min(52, (H - head - gap * (c.length - 1)) / c.length), space = c.length > 1 ? Math.min(58, (H - head - h * c.length) / (c.length - 1)) : 0; let y = head + (H - head - h * c.length - space * (c.length - 1)) / 2; for (const k of c) { at[k] = {x: i * sx, y, h, m: y + h / 2}; y += h + space; } });
  const wide = v => Math.max(1.2, 22 * v / big), seen = {}, slot = (k, s, w) => { const q = seen[k + s] ||= {t: 0}; q.t += w; return q; }; F.forEach(f => { slot(f[0], "o", wide(f[2])); slot(f[1], "i", wide(f[2])); });
  const y = (k, s, w) => { const q = seen[k + s], n = at[k], z = Math.min(1, (n.h - 6) / q.t); q.at ??= n.m - q.t * z / 2; const v = q.at + w * z / 2; q.at += w * z; return v; };
  const paths = [...F].sort((a, b) => at[a[0]].m + at[a[1]].m - at[b[0]].m - at[b[1]].m).map(([a, b, v]) => {
    const w = wide(v), p = at[a], q = at[b], y0 = y(a, "o", w), y1 = y(b, "i", w), fwd = q.x > p.x, tip = `${N[a].name} to ${N[b].name}: ${rs(v)}`;
    let c; if (fwd) c = arrow(p.x + cw + 1, y0, q.x - 2, y1, w, 7);
    else { const x0 = p.x + cw + 1, x1 = q.x + (p.x === q.x ? cw + 9 : cw + 9), b1 = Math.max(x0, x1) + 34 + Math.min(40, Math.abs(y0 - y1) * .12); c = `M${x0.toFixed(1)} ${y0.toFixed(1)}C${b1.toFixed(1)} ${y0.toFixed(1)} ${b1.toFixed(1)} ${y1.toFixed(1)} ${x1.toFixed(1)} ${y1.toFixed(1)}`; return `<g class="ar back st${N[a].stage}" data-a="${a} ${b}" data-from="${a}" data-tip="${esc(tip)}"><path class="ln" style="stroke-width:${w.toFixed(1)}" d="${c}"/><path d="M${(x1 - 8).toFixed(1)} ${y1.toFixed(1)}l9 -4.5v9Z"/></g>`; }
    return `<g class="ar${v >= top ? " top" : ""} st${N[a].stage}" data-a="${a} ${b}" data-from="${a}" data-tip="${esc(tip)}"><path d="${c}"/><path class="run" d="${spine(p.x + cw, y0, q.x, y1)}"/></g>`; });
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="The ${F.length} largest flows between ${Object.keys(N).length} sectors. The table below lists them.">${paths.join("")}</svg>`
    + d.stages.map((s, i) => `<p class="nh" style="left:${(i * sx).toFixed(1)}px;width:${cw.toFixed(1)}px">${i < FINAL ? `<i class="st${i}"></i>` : ""}<b>${esc(s)}</b></p>`).join("")
    + Object.entries(at).map(([k, p]) => `<button class="nd web ${N[k].stage === FINAL ? "end" : ""}" data-n="${k}" data-go="${k}" style="left:${p.x.toFixed(1)}px;top:${p.y.toFixed(1)}px;width:${cw.toFixed(1)}px;height:${p.h.toFixed(1)}px"><b>${esc(N[k].name)}</b>${p.h >= 40 ? `<span>${rs(N[k].total || N[k].buys)}</span>` : ""}${mv(N[k][o.span])}</button>`).join("");
}

/* point at a card or an arrow: its own arrows light up and run, the rest step back */
function light(box, el) {
  const g = el?.closest?.(".ar"), n = el?.closest?.("[data-n]"), ids = g ? g.dataset.a.split(" ") : n ? [n.dataset.n] : null, on = [];
  box.classList.toggle("lit", !!ids); for (const q of box.querySelectorAll(".ar")) { const a = q.dataset.a.split(" "), hit = ids && (g ? q === g : a.includes(ids[0])); q.classList.toggle("on", !!hit); if (hit) { on.push(...a); } }
  for (const q of box.querySelectorAll("[data-n]")) q.classList.toggle("on", !!ids && (on.includes(q.dataset.n) || q === n));
}

document.addEventListener("alpine:init", () => {
  Alpine.directive("chain", (el, {expression}, {evaluateLater, effect, cleanup}) => {
    const get = evaluateLater(expression); let o = null, t = 0; el.classList.add("chn");
    const go = () => { cancelAnimationFrame(t); t = requestAnimationFrame(() => { if (!o) return void (el.innerHTML = ""); const f = document.activeElement?.closest?.(".chn") === el ? document.activeElement.dataset.go : null; (o.at ? chain : web)(el, o); light(el, null); if (f) el.querySelector(`[data-go="${f}"]`)?.focus({preventScroll: true}); }); };
    effect(() => get(v => { o = v && {...v, d: Alpine.raw(v.d)}; el.classList.add("new"); go(); setTimeout(() => el.classList.remove("new"), 4600); })); const r = new ResizeObserver(go); r.observe(el);
    el.addEventListener("pointerover", e => light(el, e.target)); el.addEventListener("pointerleave", () => light(el, null)); el.addEventListener("focusin", e => light(el, e.target)); el.addEventListener("focusout", () => light(el, null));
    el.addEventListener("click", e => { const b = e.target.closest("[data-go]"); if (b) location.hash = "#/supply/" + b.dataset.go; });
    cleanup(() => r.disconnect());
  });
});

window.supplyPart = get => ({
  sp: null, spe: "", spv: ls.get("supplyspan", "d1"), sps: 1,
  async openSupply(a) {
    if (!this.sp || a && !this.sp.nodes[a]) { try { const r = await get("supply", a ? {key: a} : {}); this.sp = r; this.spe = ""; if (a && !r.nodes[a]) return void (r.start ? location.replace("#/supply/" + r.start) : this.spe = "This company has no single place on the map."); } catch (e) { return void (this.spe = e.message); } }
  },
  get spa() { return this.sp && this.sp.nodes[this.arg] ? this.arg : null; },
  get spo() { return this.sp && {d: this.sp, at: this.spa, span: this.spv, steps: this.sps}; },
  get spn() { return this.spa && this.sp.nodes[this.spa]; },
  get spr() { if (!this.spa) return null; const a = around(this.sp, this.spa, 99), n = a.n, f = (l, t) => l.map(r => ({k: r.k, n: this.sp.nodes[r.k], v: r.v, p: 100 * r.v / t})); return {in: f(a.in.all, n.buys), out: f(a.out.all, n.total || 1)}; },
  get spb() { return !this.sp ? [] : this.sp.flows.filter(f => f[0] !== f[1]).sort((a, b) => b[2] - a[2]).slice(0, 40).map(([a, b, v]) => ({a, b, v, p: 100 * v / this.sp.nodes[b].buys})); },
  get spd() { return !this.sp ? [] : this.sp.flows.filter(f => f[0] !== f[1] && this.sp.nodes[f[1]].stage !== FINAL && f[0] !== "other").map(([a, b, v]) => ({a, b, v, p: 100 * v / this.sp.nodes[b].buys})).sort((x, y) => y.p - x.p).slice(0, 14); },
  setSpv(v) { this.spv = v; ls.set("supplyspan", v); }, rs, pcs: pc,
});
}
