/* Timeline: your hits and misses beside a rival's, month by month, in a picture that turns; what they did, what was public when they did it and what you could change.
   Blind spots: what the fund's own trades say about the person who made them. */
"use strict";
{
const {$, $$, esc, none, num, sg, pc, big, tone, pct, mon, day, by, sum, plur, list, use, link, FILE, sh, srcs, more, seg, tg, pick, box, table, heat, fc, empty, asked, ask, S, put, VIEW, plot, ctag, earned, total, nameIn, DID, didCls, sorters} = INS;
const {pic, pics, tbl, mark} = CASEBOOK;
const still = () => matchMedia("(prefers-reduced-motion:reduce)").matches;
const pt = (x, d = 2) => `<b class="${tone(x, .005)}">${sg(x / 100, d)}%</b>`;             // hundredths of a percent -> percent of the fund
const SPAN = [["1", "Last month"], ["3", "3 months"], ["6", "6 months"], ["12", "1 year"], ["60", "Everything we hold"]];

/* ---------- the turning picture: months across, sectors or shares deep, height = more or less than the benchmark, colour = what it earned ---------- */
const VIEWPOINT = {yaw: -.6, tilt: .64};
const RGB = {}; const rgb = v => { const c = getComputedStyle(document.documentElement).getPropertyValue(v).trim(); if (RGB[c]) return RGB[c]; const x = document.createElement("canvas").getContext("2d", {willReadFrequently: true}); x.fillStyle = c; x.fillRect(0, 0, 1, 1); return RGB[c] = [...x.getImageData(0, 0, 1, 1).data].slice(0, 3); };
const mixc = (a, b, t) => a.map((x, i) => Math.round(x + (b[i] - x) * t)), css = (c, a = 1) => `rgb(${c.join(" ")}/${a})`;
function scene(cv, G, all) {                            // G: {rows:[name], cols:[month], h[r][c], e[r][c]}; all: {H, E, on(r, c), month(), pick}
  const x2 = cv.getContext("2d"), nr = G.rows.length, nc = G.cols.length; let faces = [], hot = null;
  const draw = () => {
    const W = cv.clientWidth, H = cv.clientHeight, q = devicePixelRatio || 1; if (!W) return; if (cv.width !== Math.round(W * q)) { cv.width = Math.round(W * q); cv.height = Math.round(H * q); } x2.setTransform(q, 0, 0, q, 0, 0); x2.clearRect(0, 0, W, H); faces = [];
    const good = rgb("--good"), bad = rgb("--bad"), paper = rgb("--bg"), ink = rgb("--ink"), dim = rgb("--dim"), ln = rgb("--line"), {yaw, tilt} = VIEWPOINT, cy = Math.cos(yaw), sy = Math.sin(yaw), ct = Math.cos(tilt), st = Math.sin(tilt), ax = 1, az = Math.min(1.15, Math.max(.6, nr / Math.max(nc, 6) * .95)), top = .62;
    const s = Math.min((W - (W > 420 ? 150 : 112)) / (2 * (ax * Math.abs(cy) + az * Math.abs(sy))), (H - 56) / (2 * (st * (ax * Math.abs(sy) + az * Math.abs(cy)) + top * ct))), ox = W / 2 + (W > 420 ? 18 : 30), oy = H / 2 - 4;
    const P = (x, y, z) => { const X = x * cy + z * sy, Z = -x * sy + z * cy; return [ox + s * X, oy + s * (Z * st - y * ct), Z]; }, cx = c => -ax + 2 * ax * (c + .5) / nc, rz = r => -az + 2 * az * (r + .5) / nr, dx = ax / nc * .74, dz = az / nr * .72;
    const poly = (pts, fill, hit, line) => { x2.beginPath(); pts.forEach((p, i) => i ? x2.lineTo(p[0], p[1]) : x2.moveTo(p[0], p[1])); x2.closePath(); if (fill) { x2.fillStyle = fill; x2.fill(); } if (line) { x2.strokeStyle = line; x2.lineWidth = .6; x2.stroke(); } if (hit) faces.push([pts, hit]); };
    const cells = []; for (let r = 0; r < nr; r++) for (let c = 0; c < nc; c++) if (!none(G.h[r][c])) cells.push([r, c, P(cx(c), 0, rz(r))[2]]); cells.sort((a, b) => a[2] - b[2]);
    const block = ([r, c]) => {
      const h = G.h[r][c] / all.H * top, e = G.e[r][c] || 0, m = all.month(), off = m != null && m !== c, k = Math.min(1, Math.sqrt(Math.abs(e) / all.E)), base = mixc(dim, e >= 0 ? good : bad, Math.abs(e) < .3 ? 0 : .35 + .65 * k), lit = hot && hot[0] === r && hot[1] === c, a = off ? .13 : 1; if (Math.abs(h) < .004) return;
      const X = [cx(c) - dx, cx(c) + dx], Z = [rz(r) - dz, rz(r) + dz], lo = Math.min(0, h), hi = Math.max(0, h), hit = off ? null : [r, c], ed = lit ? css(ink) : css(paper, off ? 0 : .55);
      const nz = cy >= 0 ? Z[1] : Z[0], nx = sy <= 0 ? X[1] : X[0];                                     // the two sides that face the reader
      poly([P(X[0], lo, nz), P(X[1], lo, nz), P(X[1], hi, nz), P(X[0], hi, nz)], css(mixc(base, [0, 0, 0], .1), a), hit, ed);
      poly([P(nx, lo, Z[0]), P(nx, lo, Z[1]), P(nx, hi, Z[1]), P(nx, hi, Z[0])], css(mixc(base, [0, 0, 0], .26), a), hit, ed);
      if (h > 0) poly([P(X[0], hi, Z[0]), P(X[1], hi, Z[0]), P(X[1], hi, Z[1]), P(X[0], hi, Z[1])], css(mixc(base, [255, 255, 255], .16), a), hit, ed);
    };
    cells.filter(([r, c]) => G.h[r][c] < 0).forEach(block);
    poly([P(-ax, 0, -az), P(ax, 0, -az), P(ax, 0, az), P(-ax, 0, az)], css(paper, .42)); x2.strokeStyle = css(ln); x2.lineWidth = 1;
    const seg2 = (a, b) => { x2.beginPath(); x2.moveTo(a[0], a[1]); x2.lineTo(b[0], b[1]); x2.stroke(); }; for (let c = 0; c <= nc; c++) { const x = -ax + 2 * ax * c / nc; seg2(P(x, 0, -az), P(x, 0, az)); } for (let r = 0; r <= nr; r++) { const z = -az + 2 * az * r / nr; seg2(P(-ax, 0, z), P(ax, 0, z)); }
    cells.filter(([r, c]) => G.h[r][c] > 0).forEach(block);
    x2.font = `${W > 420 ? 12 : 11}px "Plus Jakarta Sans",sans-serif`; x2.textBaseline = "middle"; const put1 = (t, p, al, b) => { x2.textAlign = al; x2.lineWidth = 3; x2.strokeStyle = css(paper, .9); x2.strokeText(t, p[0], p[1]); x2.fillStyle = css(b ? ink : dim); x2.fillText(t, p[0], p[1]); };
    const ez = cy >= 0 ? az : -az, step = Math.ceil(nc / (W > 420 ? 8 : 5)), low = top * .06; G.cols.forEach((m, c) => { if ((nc - 1 - c) % step === 0 || all.month() === c) { const p = P(cx(c), 0, ez + Math.sign(ez) * .1); put1(mon(m).replace(/ 20(\d\d)/, " $1"), [p[0], p[1] + 8], "center", all.month() === c); } });
    const L = P(-ax, 0, 0)[0] < P(ax, 0, 0)[0] ? -1 : 1; const at1 = G.rows.map((n, r) => ({n, r, p: P(L * (ax + .06), 0, rz(r))})).sort((a, b) => a.p[1] - b.p[1]); at1.forEach((q, i) => { q.y = i ? Math.max(q.p[1], at1[i - 1].y + 14) : q.p[1]; }); at1.forEach(({n, r, p: [px, , pz], y}) => { const p = [px, y, pz]; put1(n.length > (W > 420 ? 19 : 12) ? n.slice(0, W > 420 ? 18 : 11) + "…" : n, p, "right", hot && hot[0] === r); });
  };
  const at = e => { const b = cv.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top; for (let i = faces.length - 1; i >= 0; i--) { const p = faces[i][0]; let on = false; for (let a = 0, j = p.length - 1; a < p.length; j = a++) if (p[a][1] > y !== p[j][1] > y && x < (p[j][0] - p[a][0]) * (y - p[a][1]) / (p[j][1] - p[a][1]) + p[a][0]) on = !on; if (on) return faces[i][1]; } return null; };
  let drag = null;
  cv.onpointerdown = e => { drag = {x: e.clientX, y: e.clientY, yaw: VIEWPOINT.yaw, tilt: VIEWPOINT.tilt, far: false}; cv.setPointerCapture(e.pointerId); };
  cv.onpointermove = e => { if (drag) { const a = e.clientX - drag.x, b = e.clientY - drag.y; if (Math.abs(a) + Math.abs(b) > 5) drag.far = true; if (drag.far) { VIEWPOINT.yaw = drag.yaw + a * .009; if (e.pointerType === "mouse") VIEWPOINT.tilt = Math.max(.12, Math.min(1.35, drag.tilt + b * .007)); all.redraw(); } return; } const h = at(e); if (String(h) !== String(hot)) { all.hover(h, cv); } cv.style.cursor = h ? "pointer" : "grab"; };
  cv.onpointerup = e => { const d = drag; drag = null; if (d && !d.far) { const h = at(e); if (h) all.pick(h, cv); } }; cv.onpointercancel = () => drag = null; cv.onpointerleave = () => !drag && hot && all.hover(null, cv);
  cv.onkeydown = e => { const k = {ArrowLeft: [-.12, 0], ArrowRight: [.12, 0], ArrowUp: [0, -.08], ArrowDown: [0, .08]}[e.key]; if (k) { e.preventDefault(); VIEWPOINT.yaw += k[0]; VIEWPOINT.tilt = Math.max(.12, Math.min(1.35, VIEWPOINT.tilt + k[1])); all.redraw(); } };
  return {draw, heat(h) { hot = h; draw(); }, G};
}
const CUT = 7;                                          // rows in the picture: the largest seven, the rest as one
function blocks(v, ps, keys, deep) {
  const idx = [...Array(v.rows.length).keys()], name = deep ? i => v.nm[i] : i => v.rows[i][2] || "Other", E = keys.map(k => ps.map(p => earned(v, k, p))), all = [v.start, ...v.months];
  const size = {}; keys.forEach((k, a) => ps.forEach((p, c) => { const e = E[a][c], q = all[all.indexOf(p) - 1]; if (!e) return; for (const i in e) { const g = name(i); size[g] = (size[g] || 0) + (deep ? Math.abs(e[i]) : 0) + (deep ? 0 : Math.abs((v.w[k][q]?.[i] || 0) - (v.b[q]?.[i] || 0))); } }));
  const rows = by(Object.keys(size), g => -size[g]), keep = rows.length > CUT + 1 ? rows.slice(0, CUT) : rows, last = rows.length > keep.length && !deep ? "All other sectors" : null, R = last ? [...keep, last] : keep, slot = new Map(keep.map((g, i) => [g, i]));
  const G = keys.map((k, a) => { const h = R.map(() => ps.map(() => null)), e = R.map(() => ps.map(() => null)); ps.forEach((p, c) => { const x = E[a][c], q = all[all.indexOf(p) - 1]; if (!x) return; R.forEach((_, r) => { h[r][c] = 0; e[r][c] = 0; }); for (const i of idx) { const r = slot.get(name(i)) ?? (last ? R.length - 1 : null); if (r == null) continue; h[r][c] += (v.w[k][q]?.[i] || 0) - (v.b[q]?.[i] || 0); e[r][c] += x[i] || 0; } }); return {rows: R, cols: ps, h, e}; });
  const flat = f => G.flatMap(g => g[f].flat()).filter(x => !none(x)).map(Math.abs);
  return {G, H: Math.max(.5, ...flat("h")), E: Math.max(1, ...flat("e")), name, R, last};
}
/* what each bet did over some months: weight against the benchmark, the share against the benchmark, points earned */
function bets(v, k, pp) {
  const T = total(v, k, pp), all = [v.start, ...v.months], out = [], K = KINDS.map(([, a, g]) => ({a, x: a * g, e: 0, n: 0, s: new Set()})); if (!T.n) return null;
  for (const i in T.m) { let o = 0, n = 0, r = 1, m = 1; const D = (p, w, q) => { const a = (w[i] || 0) - (v.b[q]?.[i] || 0), x = v.r[p][i] - v.bench.month[p], z = K.find(z => z.a === Math.sign(a) && z.x === Math.sign(x)); if (z) { z.e += a * x; z.n++; z.s.add(i); } return a; }; for (const p of pp) { const q = all[all.indexOf(p) - 1], w = v.w[k]?.[q]; if (!w || v.r[p]?.[i] == null) continue; o += D(p, w, q); n++; r *= 1 + v.r[p][i] / 100; m *= 1 + v.bench.month[p] / 100; } if (n) out.push({i: +i, o: o / n, x: 100 * (r / m - 1), e: T.m[i]}); }
  return {rows: out, kinds: K, n: T.n, sum: sum(out.map(r => r.e))};
}
const KINDS = [["Held more, and it beat the benchmark", 1, 1, "Right to own it"], ["Held less, and it fell behind", -1, 1, "Right to leave it"], ["Held more, and it fell behind", 1, -1, "Wrong to own it"], ["Held less, and it beat the benchmark", -1, -1, "Wrong to leave it"]];
const row1 = (v, r) => `<li class="${r.e > 0 ? "u" : "d"}"><span><b>${sh(v.rows[r.i][3], v.nm[r.i])}</b> ${r.o * r.x * r.e < 0 ? `The weight changed over these months. It was ${r.e > 0 ? "higher when the share beat the benchmark and lower when it fell behind" : "lower when the share beat the benchmark and higher when it fell behind"}.` : `Held ${num(Math.abs(r.o), Math.abs(r.o) < 1 ? 2 : 1)} points ${r.o > 0 ? "more" : "less"} than the benchmark. The share ${r.x > 0 ? "beat" : "trailed"} it by ${num(Math.abs(r.x), 0)}%.`}</span>${pt(r.e)}</li>`;
const side = (v, k, who, pp, n) => {
  const b = bets(v, k, pp); if (!b) return `<div class="tms"><h3>${esc(who)}</h3><p class="mut">No portfolio file for ${pp.length > 1 ? "these months" : mon(pp[0])}.</p></div>`;
  const hit = by(b.rows.filter(r => r.e > .05), r => -r.e), miss = by(b.rows.filter(r => r.e < -.05), r => r.e);
  return `<div class="tms"><header><h3>${esc(who)}</h3><span>${pt(b.sum)} against the benchmark</span></header>
    <div class="tmq">${KINDS.map(([t, o, g, w], j) => { const z = b.kinds[j]; return `<div class="${g > 0 ? "u" : "d"}"><span>${t}</span><b>${pt(z.e)}</b><small>${pp.length > 1 ? `${plur(z.n, "monthly choice")} in ${plur(z.s.size, "share")}` : plur(z.s.size, "share")}. ${w}.</small></div>`; }).join("")}</div>
    <h4 class="tmh">Hits <small>${hit.length}</small></h4>${hit.length ? `<ul class="tml">${hit.slice(0, n).map(r => row1(v, r)).join("")}</ul>` : `<p class="mut">None.</p>`}
    <h4 class="tmh">Misses <small>${miss.length}</small></h4>${miss.length ? `<ul class="tml">${miss.slice(0, n).map(r => row1(v, r)).join("")}</ul>` : `<p class="mut">None.</p>`}</div>`;
};
const deed = (t, who) => { const [m, k, p, c] = t; return `${who} ${{N: "started buying", X: "sold everything", A: "added", T: "cut"}[k]} in ${mon(m)}${p == null ? "" : `, ${num(Math.abs(p), 0)}% ${p > 0 ? "more" : "fewer"} shares`}${c == null ? "" : `, about ₹${num(Math.abs(c), 0)} crore`}.`; };
const card = (c, d, i, mine) => `<details class="tcd" data-c="${mine ? "y" : "t"}${i}"${!i && !mine ? " open" : ""}><summary><span><b>${esc(c.name)}</b><small>${esc(c.seg || "")}</small></span><span class="tcg">${mine ? "You earned" : `${esc(d.name)} earned`} ${pt(Math.abs(c.gain)).replace("neg", "pos")} more</span></summary>
  <p class="isay">${esc(c.did)}</p><p>Over these months the share returned ${pct(c.ret, 0)} and the benchmark ${pct(c.bm, 0)}. ${esc(c.since || "")}</p>
  <div class="i2"><div><div class="iread" aria-live="off"></div><div data-tc="${mine ? "y" : "t"}${i}" style="min-height:300px"></div></div>
  <div>${[...c.ot.map(t => [t[0], deed(t, d.name)]), ...c.mt.map(t => [t[0], deed(t, "You")])].length ? `<h4>The trades</h4><ul class="irds il">${by([...c.ot.map(t => [t[0], deed(t, d.name), t[1]]), ...c.mt.map(t => [t[0], deed(t, "You"), t[1]])], t => t[0]).map(t => `<li>${mark(/[NA]/.test(t[2]) ? 1 : -1)} ${esc(t[1])}</li>`).join("")}</ul>` : `<p class="mut">Neither of you traded it much. The difference is the size you each started with.</p>`}
  ${c.public.length ? `<h4>What was public when ${esc(d.name)} traded</h4><ul class="irt">${c.public.map(p => `<li><time>${esc(p.on)}</time>${link(p.url, esc(p.text))}<span class="s2">${esc(p.source)}</span></li>`).join("")}</ul>` : ""}
  ${c.moved.length ? `<h4>What moved the share</h4><ul class="irt">${c.moved.map(p => `<li class="${p.move > 0 ? "u" : "d"}"><time>${esc(p.on)}</time><b class="${tone(p.move)}">${pc(p.move)}</b> ${link(p.url, esc(p.text))}</li>`).join("")}</ul>` : ""}
  <p class="tcn"><b>Today: ${esc(c.now.label)}.</b> ${esc(c.now.text)} ${more(`${FILE(c.isin)}/proof`, "See the full proof")}</p></div></div></details>`;
const CHG = [["buy", "Worth buying more of", "They own more, you own less, and the evidence is for it"], ["cut", "Worth cutting", "It has cost you and the evidence is against it"], ["bank", "Worth taking some profit", "It has paid, and the evidence has turned"], ["keep", "Behind so far, but the evidence is still for it", "A loss alone is not a reason to sell"], ["leave", "Leave it to them", "They made money here, but the evidence is no longer for it"]];
VIEW.times = {
  again: /^tl\.(n$|r\.)/,
  async load(o) {
    const n = S("tl.n", "12"), v = await ask("f_rivals", {f: o.f}); if (!v.found) return {t: await ask("f_times", {f: o.f, n}), v};
    await nameIn(v, o.f); const r = S("tl.r." + o.f, ""), ok = v.funds.some(f => f.key === r && !f.me); return {v, n, t: await ask("f_times", {f: o.f, n, ...(ok ? {r} : {})})};
  },
  html({t, v}, o) {
    if (!v?.found || t.alone || !t.found) return `${asked(t, o)}${empty(esc(t.why || t.error || "This fund has no rival with portfolio files for the same months, so there is nothing to set it beside."))}`;
    const me = v.funds.find(f => f.me), H = Object.fromEntries(t.habits.map(h => [h.key, h])), a = H[me.key], b = H[t.other], n = S("tl.n", "12"), deep = S("tl.by", "sector") === "share", flat = S("tl.flat", "0") === "1", E = t.change, any = CHG.some(([k]) => E[k]?.length), tw = h => h ? h.over + h.under : null;
    const line = (n, f, g) => `<tr><td>${n}</td><td class="num">${a ? f(a) : "–"}</td><td class="num">${b ? f(b) : "–"}</td></tr>`;
    return `${asked(t, o)}<div class="ibar">${seg("tl.n", SPAN, n)}${pick("tl.r." + o.f, v.funds.filter(f => !f.me).map(f => [f.key, `${f.name}${f.who?.[0]?.name ? ", " + f.who[0].name : ""}`]), t.other, "Beside")}</div>
    <p class="lead2">${esc(mon(t.from))} to ${esc(mon(t.to))}. Your choices against the benchmark ${a ? `${tw(a) >= 0 ? "added" : "cost"} ${num(Math.abs(tw(a)) / 100, 2)}% of the fund` : "cannot be measured"}; ${esc(t.name)}'s ${b ? `${tw(b) >= 0 ? "added" : "cost"} ${num(Math.abs(tw(b)) / 100, 2)}%` : "cannot be measured"}.${b && a ? ` ${tw(b) > tw(a) ? `They are ahead by ${num((tw(b) - tw(a)) / 100, 2)}.` : `You are ahead by ${num((tw(a) - tw(b)) / 100, 2)}.`}` : ""}</p>
    ${box("Every bet, month by month", `<div class="ibar">${seg("tl.by", [["sector", "Sectors"], ["share", "Shares that mattered most"]], deep ? "share" : "sector")}${seg("tl.flat", [["0", "3D"], ["1", "Flat table"]], flat ? "1" : "0")}</div>
      <p class="tkey"><span><i class="tup"></i>Rises from the floor: held more than the benchmark</span><span><i class="tdn"></i>Hangs below it: held less</span><span><i style="background:var(--good)"></i>It paid</span><span><i style="background:var(--bad)"></i>It cost</span></p>
      <p class="tsay" aria-live="polite">Drag either picture to turn both. Point at a block to read it, press it to see the shares inside.</p>
      <div class="tpair">${[[me.key, `You (${me.name})`], [t.other, t.name]].map(([k, w], i) => `<figure><figcaption>${esc(w)}</figcaption>${flat ? `<div data-fl="${i}"></div>` : `<canvas class="t3" data-s="${i}" tabindex="0" role="img" aria-label="${esc(w)}: blocks for each month and ${deep ? "share" : "sector"}. The flat table has the same figures."></canvas>`}</figure>`).join("")}</div>
      <div class="tsl"><button type="button" class="act" data-act="play" aria-pressed="false">Play the months</button><input type="range" min="0" max="1" value="0" data-in="month" aria-label="Month"><output></output></div><div class="tin"></div>`)}
    ${box(`<span class="tmt">Hits and misses</span>`, `<div class="ih tmb"></div>`, "", "A hit is a choice that earned more than the benchmark would have, by owning more of a share that won or less of one that lost. Weights are those published at the end of the month before.")}
    ${t.theirs.length ? box(`Where ${esc(t.name)} got ahead of you, and what was known at the time`, t.theirs.map((c, i) => card(c, t, i)).join(""), "", "Fund houses never publish their reasons. So each card shows what they did, what anyone could read that month and what moved the share after.") : ""}
    ${t.yours.length ? box(`Where you got ahead of ${esc(t.name)}`, t.yours.map((c, i) => card(c, t, i, true)).join("")) : ""}
    ${box("What you could change", any ? CHG.filter(([k]) => E[k]?.length).map(([k, h, w]) => `<div class="tch"><h3>${h}</h3><p class="mut">${w}.</p><ul class="il">${E[k].map(c => `<li><p><b>${sh(c.isin, c.name)}</b> ${ctag(c.case)} ${esc(c.why)}</p><p>${esc(c.line)}</p><p class="itags">${more(`${FILE(c.isin)}/proof`, "The full proof")}${more(`#/trade/${c.isin}/${/cut|bank/.test(k) ? "sell" : "buy"}`, /cut|bank/.test(k) ? "Check a sale" : "Check a purchase")}</p></li>`).join("")}</ul></div>`).join("") : empty(`No share passes both tests today: a gap between you and ${esc(t.name)}, and evidence that points the same way. That is an answer too. The habits below are where the difference comes from.`))}
    ${box("How you each work", `<div class="i2"><div><dl class="irul">${t.lessons.map(([h, x]) => `<dt>${esc(h)}</dt><dd>${esc(x)}</dd>`).join("")}</dl>${more("#/mirror", "What your own trades say about you")}</div><div>${table(`<th></th><th class="num">You</th><th class="num">${esc(t.name)}</th>`, [line("Monthly bets that paid", h => `${h.right} of ${h.bets}`), line("A good one earned, on average", h => pt(h.win, 3)), line("A bad one cost", h => pt(-Math.abs(h.loss), 3)), line("From holding more than the benchmark", h => pt(h.over)), line("From holding less", h => pt(h.under)), line("From the five largest bets", h => pt(h.top5)), line("Purchases that beat the benchmark in three months", h => h.buy.n ? `${h.buy.right} of ${h.buy.n}` : "–"), line("Sales that then fell behind", h => h.sell.n ? `${h.sell.right} of ${h.sell.n}` : "–"), line("Part of the fund that differs from the benchmark", h => num(h.away, 0) + "%"), line("Trades a month", h => num(h.trades, 0)), line("Months counted", h => h.months)].join(""))}</div></div>`, "", "A record of what happened, not a forecast. A few dozen trades can look good or bad by luck.")}
    ${srcs(t.src)}`;
  },
  run(el, {t, v}, o, B) {
    clearInterval(B.play); if (!t?.found || t.alone || !v?.found) return; const me = v.funds.find(f => f.me), keys = [me.key, t.other], has = p => keys.some(k => earned(v, k, p)), ps = v.months.filter(p => p >= t.from && p <= t.to && has(p)), deep = S("tl.by", "sector") === "share", K = blocks(v, ps, keys, deep), who = [`You (${me.name})`, t.name], say = $(".tsay", el), hint = say.textContent; let m = null, cell = null;
    const word = (a, [r, c]) => { const h = K.G[a].h[r][c], e = K.G[a].e[r][c]; return none(h) ? `${esc(who[a])} has no file for that month.` : `<b>${esc(K.R[r])}, ${mon(ps[c])}.</b> ${a ? esc(t.name) : "You"} held ${num(Math.abs(h))} points ${h >= 0 ? "more" : "less"} than the benchmark. It ${e >= 0 ? "earned" : "cost"} ${pt(Math.abs(e)).replace(/pos|neg/, e >= 0 ? "pos" : "neg").replace("+", "")} of the fund that month.`; };
    const all = {H: K.H, E: K.E, month: () => m, redraw: () => { cancelAnimationFrame(B.raf); B.raf = requestAnimationFrame(() => SC.forEach(s => s.draw())); }, hover(h, cv) { SC.forEach(s => s.heat(h)); say.innerHTML = h ? word(+cv.dataset.s, h) : cell ? word(cell.a, cell.h) : esc(hint); }, pick(h, cv) { cell = {a: +cv.dataset.s, h}; inside(); }};
    const SC = $$("canvas.t3", el).map((cv, i) => scene(cv, K.G[i], all));
    $$("[data-fl]", el).forEach((x, a) => { const g = K.G[a]; x.innerHTML = table(`<th>${deep ? "Share" : "Sector"}</th>${ps.map(p => `<th class="num">${mon(p).replace(/ 20(\d\d)/, " $1")}</th>`).join("")}`, g.rows.map((n, r) => `<tr><td>${esc(n)}</td>${ps.map((_, c) => none(g.h[r][c]) ? "<td></td>" : `<td class="num" style="${heat(g.e[r][c], K.E, .3)}" data-tip="${esc(n)}, ${mon(ps[c])}: it ${g.e[r][c] >= 0 ? "earned" : "cost"} ${num(Math.abs(g.e[r][c]) / 100, 2)}% of the fund">${sg(g.h[r][c])}</td>`).join("")}</tr>`).join(""), "stick") + `<p class="mut">Points held above or below the benchmark. The shade is what it earned or cost.</p>`; });
    const inside = () => { const x = $(".tin", el); if (!cell) { x.innerHTML = ""; return; } const {a, h: [r, c]} = cell, k = keys[a], pp = [ps[c]], b = bets(v, k, pp), L = b ? by(b.rows.filter(q => (deep ? v.nm[q.i] === K.R[r] : (K.R[r] === K.last ? !K.R.includes(K.name(q.i)) : K.name(q.i) === K.R[r]))), q => -Math.abs(q.e)) : []; x.innerHTML = `<div class="tinb"><p>${word(a, cell.h)} <button type="button" class="link" data-act="shut">Close</button></p><ul class="tml">${L.slice(0, 12).map(q => row1(v, q)).join("")}</ul></div>`; all.hover(null, el); };
    const lists = () => { const pp = m == null ? ps : [ps[m]]; $(".tmt", el).textContent = `Hits and misses, ${m == null ? `${mon(ps[0])} to ${mon(ps.at(-1))}` : mon(ps[m])}`; $(".tmb", el).innerHTML = keys.map((k, a) => side(v, k, who[a], pp, 6)).join(""); $(".tsl output", el).textContent = m == null ? "The whole period" : mon(ps[m]); };
    const sl = $(".tsl input", el); sl.max = ps.length; const step = i => { m = i ? i - 1 : null; sl.value = i; lists(); all.redraw(); };
    B.tl = {step, n: ps.length, now: () => m == null ? 0 : m + 1, shut() { cell = null; inside(); say.textContent = hint; }}; lists();
    const ro = new ResizeObserver(() => { if (!el.isConnected || !SC.length || !$("canvas.t3", el)) return ro.disconnect(); all.redraw(); }); $$("canvas.t3", el).forEach(c => ro.observe(c));
    if (SC.length && !B.seen && !still()) { B.seen = true; const a = VIEWPOINT.yaw, t0 = performance.now(), go = q => { const k = Math.min(1, (q - t0) / 900), z = 1 - (1 - k) ** 3; VIEWPOINT.yaw = a - .55 * (1 - z); SC.forEach(s => s.draw()); if (k < 1 && el.isConnected) requestAnimationFrame(go); else VIEWPOINT.yaw = a; }; requestAnimationFrame(go); } else all.redraw();
    [...t.theirs.map((c, i) => ["t" + i, c]), ...t.yours.map((c, i) => ["y" + i, c])].forEach(([id, c]) => { const bx = $(`[data-tc=${id}]`, el), W = [["You", c.me, 1], [t.name, c.o, 2], ["Benchmark", c.b, 8]]; const mk = (T, w) => T.map(q => ({i: c.months.indexOf(q[0]), t: deed(q, w), y: c.px[c.months.indexOf(q[0])]})).filter(q => q.i >= 0);
      plot(bx, {x: c.months, xt: i => mon(c.months[i]).replace(/ 20(\d\d)/, " $1"), tick: 1, tw: 58, label: `${c.name}: price and weights`, marks: [...mk(c.ot, t.name), ...mk(c.mt, "You")], panes: [{h: 150, name: "The share and the benchmark, start = 100. Dots are trades.", lines: [{y: c.px, c: "var(--ink)", w: 2.5}, {y: c.bx, c: "var(--dim)", w: 1.5, dash: "4 4"}]}, {h: 96, name: "% of each fund", fmt: x => num(x, 0) + "%", zero: true, lines: W.map(([n, y, k]) => ({y, c: k === 8 ? "var(--dim)" : `var(--k${k})`, w: 2, dash: k === 8 ? "4 4" : ""}))}],
        read: i => `<b>${mon(c.months[i])}</b><span>Share <b>${num(c.px[i], 0)}</b></span><span>Benchmark <b>${num(c.bx[i], 0)}</b></span>${W.map(([n, y, k]) => `<span><i style="background:${k === 8 ? "var(--dim)" : `var(--k${k})`}"></i>${esc(n)} <b>${num(y[i], 2)}%</b></span>`).join("")}`}); });
  },
  act: {
    month(a, B) { clearInterval(B.play); B.tl.step(+a.value); },
    shut(b, B) { B.tl.shut(); },
    play(b, B) { if (b.getAttribute("aria-pressed") === "true") { clearInterval(B.play); b.setAttribute("aria-pressed", "false"); b.textContent = "Play the months"; return; } b.setAttribute("aria-pressed", "true"); b.textContent = "Pause"; let i = B.tl.now(); if (i >= B.tl.n) i = 0; B.tl.step(++i); B.play = setInterval(() => { if (B.dead || !b.isConnected || ++i > B.tl.n) { clearInterval(B.play); b.setAttribute("aria-pressed", "false"); b.textContent = "Play the months"; if (!B.dead && b.isConnected) B.tl.step(0); return; } B.tl.step(i); }, 1500); },
  },
};
/* ---------- blind spots ---------- */
const TONE = {[-1]: ["Costing you", "bad"], 0: ["Worth knowing", ""], 1: ["Working for you", "good"]};
const better = c => `<div class="mrb"><h3>How to do better</h3><p>${esc(c.better)}</p></div>`;
VIEW.mirror = {
  load: o => ask("f_mirror", {f: o.f}),
  html(d, o) {
    if (!d.found) return `${asked(d, o)}${empty(esc(d.why || d.error || "This fund has too few monthly files to say anything about how it trades."))}`; const bad = d.cards.filter(c => c.tone < 0), good = d.cards.filter(c => c.tone > 0);
    return `${asked(d, o)}<p class="lead2">We read ${d.n + 1} monthly files, ${esc(d.span)}, and followed ${d.trades} trades ${esc(d.who)} chose to make. These are the patterns in them. ${bad.length} of ${d.cards.length} look like they cost money, ${good.length} ${good.length === 1 ? "is a strength" : "are strengths"}.</p>
    <ol class="mrl">${d.cards.map((c, i) => `<li><button type="button" class="link" data-act="go" data-k="${c.id}">${esc(c.h)}</button></li>`).join("")}</ol>
    ${d.cards.map(c => `<article class="mrc" id="mr-${c.id}"><p class="itags">${tg(TONE[c.tone][0], TONE[c.tone][1])}</p><h2>${esc(c.h)}</h2><div class="${c.chart ? "i2" : ""}"><div><p class="lead2">${esc(c.say)}</p><ul class="ibl">${c.points.filter(Boolean).map(p => `<li>${esc(p)}</li>`).join("")}</ul>${c.replay ? `<p>${esc(c.replay)}</p>` : ""}${c.chart ? "" : better(c)}</div>${c.chart ? `<div>${pic(c.chart)}${better(c)}</div>` : ""}</div>${tbl(c.table)}${c.src ? srcs(c.src) : ""}<details class="chow"><summary>How this was worked out</summary><p>${esc(c.how)}</p></details></article>`).join("")}
    <p class="mut">These come from month-end files, so trades opened and closed inside a month are invisible. The counts are small and luck plays a part: treat each one as a question to ask yourself, not a verdict.</p>${srcs(d.src)}`;
  },
  run: el => pics(el),
  act: {go(b, B) { $("#mr-" + b.dataset.k, B.el)?.scrollIntoView({block: "start", behavior: still() ? "auto" : "smooth"}); }},
};
/* ---------- funds of your kind only: who they are, and what they bought and sold ---------- */
const nmv = (v, i) => sh(v.rows[i][3], v.nm[i]), lastOf = (v, k) => [...v.months].reverse().find(p => v.w[k]?.[p]);
const leans = (v, k) => { const p = lastOf(v, k); if (!p) return null; const w = v.w[k][p], b = v.b[p] || {}, L = [...new Set([...Object.keys(w), ...Object.keys(b)])].map(i => [+i, (w[i] || 0) - (b[i] || 0)]); return {p, more: by(L, x => -x[1]).slice(0, 3), less: by(L, x => x[1]).slice(0, 3)}; };
const did = (v, k, p) => { const m = v.mv[k]?.[p]; return m ? by(Object.entries(m.m).filter(([i]) => v.rows[i][3]), ([, x]) => -Math.abs(x[3] ?? 0)) : null; };
VIEW.kin = {
  load: async o => { const v = await ask("f_rivals", {f: o.f}); return v.found ? nameIn(v, o.f) : v; },
  html(v, o) {
    if (!v.found) return `${asked(v, o)}${empty("We could not find other funds of this kind.")}`;
    const card = (f, n) => { const L = leans(v, f.key), T = L && did(v, f.key, L.p), t1 = ks => (T || []).filter(([, x]) => ks.includes(x[0])).slice(0, 3).map(([i, x]) => `${nmv(v, i)} <span class="mut">₹${num(Math.abs(x[2]), 0)} crore</span>`).join(", ");
      return `<article class="knc${f.me ? " me" : ""}"><header><span class="ifn" style="--c:var(--k${n % 8 + 1})">${esc(f.me ? `You: ${f.full || f.name}` : f.full || f.name)}</span></header>
      <p class="mut">${f.who?.length ? f.who.slice(0, 3).map(w => esc(w.name) + (w.since ? `, since ${mon(w.since)}` : "")).join("; ") : "Manager not known"}. ₹${num(f.size, 0)} crore.</p>
      <dl class="ifacts">${[1, 3, 5].filter(y => !none(f.ret?.[y])).map(y => `<div><dt>${y === 1 ? "1 year" : `${y} years, a year`}</dt><dd>${num(f.ret[y])}% <small class="${tone(f.ret[y] - v.bench.ret[y])}">${sg(f.ret[y] - v.bench.ret[y])}</small></dd></div>`).join("")}</dl>
      ${L ? `<ul class="ibl"><li><b>Leans towards</b> ${L.more.map(([i, x]) => `${nmv(v, i)} <span class="mut">${sg(x)}</span>`).join(", ")}</li><li><b>Leans away from</b> ${L.less.map(([i, x]) => `${nmv(v, i)} <span class="mut">${sg(x)}</span>`).join(", ")}</li>${T ? `<li><b>Bought in ${mon(L.p)}:</b> ${t1("NA") || "nothing large"}</li><li><b>Sold in ${mon(L.p)}:</b> ${t1("XT") || "nothing large"}</li>` : ""}</ul>` : `<p class="mut">It publishes returns, but we have no readable portfolio file from it, so its shares are not shown.</p>`}
      <p class="itags">${f.me ? more("#/times", "Your hits and misses") : `${f.files ? `<button type="button" class="act sm" data-act="beside" data-k="${f.key}">Set beside mine</button><button type="button" class="act sm" data-act="open" data-k="${f.key}">Open this fund</button>` : ""}`}</p></article>`; };
    return `${asked(v, o)}<p class="lead2">Only funds of your own kind, measured against ${esc(v.bench.name)}. The small figure beside a return is the gap to that benchmark in points; “leans” are points of weight above or below it.</p><div class="kng">${v.funds.map(card).join("")}</div>${srcs(v.src)}`;
  },
  act: {open(b) { dispatchEvent(new CustomEvent("pickfund", {detail: b.dataset.k})); }, beside(b, B) { put("tl.r." + B.o.f, b.dataset.k); location.hash = "#/times"; }},
};
VIEW.tape = {
  load: VIEW.kin.load,
  html(v, o) {
    if (!v.found) return `${asked(v, o)}${empty("We could not find other funds of this kind.")}`; const ps = v.months.filter(p => v.funds.some(f => v.mv[f.key]?.[p])).reverse(), p = ps.includes(S("tp.m", "")) ? S("tp.m", "") : ps[0], F = v.funds.filter(f => v.mv[f.key]?.[p]), R = {};
    for (const f of F) for (const [i, x] of Object.entries(v.mv[f.key][p].m)) if (v.rows[i][3]) (R[i] ??= {i: +i, cr: 0, by: {}}, R[i].cr += x[2] || 0, R[i].by[f.key] = x);
    const L = Object.values(R), up = by(L.filter(r => r.cr > 0), r => -r.cr), dn = by(L.filter(r => r.cr < 0), r => r.cr), same = L.filter(r => { const s = Object.values(r.by).map(x => /[NA]/.test(x[0]) ? 1 : -1); return s.length > 1 && Math.abs(sum(s)) === s.length; }), me = v.funds.find(f => f.me), alone = me ? L.filter(r => { const m = r.by[me.key], q = Object.entries(r.by).filter(([k]) => k !== me.key); return m && q.length && q.every(([, x]) => /[NA]/.test(x[0]) !== /[NA]/.test(m[0])); }) : [], w = v.r[v.months[v.months.indexOf(p) + 1]] || v.now.r;
    const tb = (Q, h) => box(h, Q.length ? table(`<th>Share</th><th class="num" data-sort>All together, ₹ crore</th>${F.map(f => `<th>${esc(f.me ? "You" : f.name)}</th>`).join("")}<th class="num" data-sort>Share since</th>`, Q.slice(0, +S("tp.n", 10)).map(r => `<tr><td>${nmv(v, r.i)}<span class="s2">${esc(v.rows[r.i][2] || "")}</span></td><td class="num" data-x="${r.cr}"><b class="${tone(r.cr)}">${sg(r.cr, 0)}</b></td>${F.map(f => { const x = r.by[f.key]; return `<td>${x ? `${tg(x[0] === "N" || x[0] === "X" ? DID[x[0]] : `${DID[x[0]]} ${num(Math.abs(x[1]), 0)}%`, didCls(x[0]))}<span class="s2">₹${num(Math.abs(x[2]), 0)} crore, ${num(Math.abs(x[3] || 0) / 100, 1)}% of the fund</span>` : `<span class="mut">–</span>`}</td>`; }).join("")}<td class="num" data-x="${w[r.i] ?? ""}">${pct(w[r.i])}</td></tr>`).join("")) : empty("None."));
    const nm = Q => list(Q.slice(0, 6).map(r => nmv(v, r.i)));
    return `${asked(v, o)}<div class="ibar">${pick("tp.m", ps.map(x => [x, mon(x)]), p, "Month")}</div><p class="lead2">In ${mon(p)}, ${plur(F.length, "fund")} of your kind with files for two months in a row put most money into ${nm(up.slice(0, 3)) || "nothing"} and took most out of ${nm(dn.slice(0, 3)) || "nothing"}.</p>
    ${same.length || alone.length ? `<ul class="ibl">${same.length ? `<li><b>Funds that traded the same way:</b> ${nm(by(same, r => -Math.abs(r.cr)))}.</li>` : ""}${alone.length ? `<li><b>You went the other way from every rival that traded it:</b> ${nm(by(alone, r => -Math.abs(r.cr)))}.</li>` : ""}</ul>` : ""}
    ${tb(up, "Most money in")}${tb(dn, "Most money out")}${Math.max(up.length, dn.length) > +S("tp.n", 10) ? `<p class="imid"><button type="button" class="act" data-set="tp.n" data-v="60">Show every trade</button></p>` : ""}
    <p class="mut">Worked out from share counts in month-end files, valued at the month-end price. “Share since” is ${v.r[v.months[v.months.indexOf(p) + 1]] ? "the share's return in the month after" : `its return from ${esc(v.now.from)} to ${esc(v.now.to)}`}. ${more("#/rivals", "Every fund, every month")}</p>${srcs(v.src)}`;
  },
};
}
