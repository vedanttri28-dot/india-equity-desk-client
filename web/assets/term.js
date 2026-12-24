/* The terminal layer: panels that move, minimise and maximise; one chart with a shared crosshair; the stock map; the Markets and Excel pages.
   Layouts, the board and the crosshair setting stay in this browser. An imported file is read here; only a column you chart goes to the local server. */
"use strict";
{
const {ls, esc, save} = kit;
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const use = (id, c = "i") => `<svg class="${c}" aria-hidden="true"><use href="#${id}"/></svg>`;
const sign = v => v > 0 ? "+" : v < 0 ? "−" : "";
const num = (v, dp) => { const a = Math.abs(v); return (v < 0 ? "−" : "") + a.toLocaleString("en-IN", {minimumFractionDigits: dp ?? 0, maximumFractionDigits: dp ?? (a >= 1000 ? 0 : a >= 10 ? 2 : 4)}); };
const day = (t, yr = true) => new Date(t.slice(0, 10) + "T00:00").toLocaleDateString("en-GB", yr ? {day: "numeric", month: "short", year: "numeric"} : {day: "numeric", month: "short"});
const hm = t => t.slice(11, 16);

/* ---------- one line chart, used everywhere ---------- */
const bus = new Set(), cross = {on: ls.get("cross", true)};
const near = (D, t) => { let a = 0, b = D.length - 1; while (a < b) { const m = a + b >> 1; D[m] < t ? a = m + 1 : b = m; } return a; };
function line(box, o) {
  const S = o.series.filter(s => s.points.length > 1), W = box.clientWidth, foot = 20, right = o.axis === false ? 0 : 58, H = (o.h || box.clientHeight || 230) - 26;
  if (!S.length || W < 60 || H < 60) { box.innerHTML = S.length ? "" : `<p class="mut">No prices for this period.</p>`; return null; }
  const D = S.length === 1 ? S[0].points.map(p => p[0]) : [...new Set(S.flatMap(s => s.points.map(p => p[0])))].sort(), at = new Map(D.map((d, i) => [d, i])), n = D.length, w = W - right, h = H - foot;
  const P = S.map(s => s.points.map(p => [at.get(p[0]), p[1]])), all = P.flatMap(p => p.map(q => q[1])); if (o.base != null) all.push(o.base);
  let lo = o.lo ?? Math.min(...all), hi = o.hi ?? Math.max(...all); if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / Math.max(2, Math.floor(h / 46)), mag = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 2.5, 5, 10].find(k => k * mag >= raw) * mag, pad = (hi - lo) * 0.05;
  if (o.lo == null) lo -= pad; if (o.hi == null) hi += pad;
  const x = i => i / (n - 1) * w, y = v => 4 + (hi - v) / (hi - lo) * (h - 8), dp = st >= 10 ? 0 : st >= 1 ? (st % 1 ? 1 : 0) : Math.min(4, Math.ceil(-Math.log10(st) + (st / mag === 2.5 ? 1 : 0)));
  const col = S.map((s, k) => s.color || `var(--s${k + 1})`), path = P.map(p => p.map((q, i) => `${i ? "L" : "M"}${x(q[0]).toFixed(1)} ${y(q[1]).toFixed(1)}`).join("")), id = "g" + Math.random().toString(36).slice(2, 8), T = [];
  for (let t = Math.ceil(lo / st) * st; t <= hi; t += st) T.push(t);
  const clock = D[0].length > 10, one = clock && D[0].slice(0, 10) === D.at(-1).slice(0, 10), long = !clock && Date.parse(D.at(-1)) - Date.parse(D[0]) > 4e10, lab = d => one ? hm(d) : long ? new Date(d.slice(0, 10)).toLocaleDateString("en-GB", {month: "short", year: "2-digit"}) : day(d, false), k = Math.max(2, Math.min(7, Math.floor(w / 92)));
  const up = o.base != null && S.length === 1 ? S[0].points.at(-1)[1] >= o.base : null; if (up !== null && !S[0].color) col[0] = up ? "var(--good)" : "var(--bad)";
  const ends = right && S.length < 3 ? S.map(s => y(s.points.at(-1)[1])) : [];
  const tagy = S.map(s => Math.max(9, Math.min(h - 9, y(s.points.at(-1)[1])))); if (S.length === 2 && Math.abs(tagy[0] - tagy[1]) < 20) { const m = Math.max(19, Math.min(h - 19, (tagy[0] + tagy[1]) / 2)), up = tagy[0] <= tagy[1]; tagy[0] = m + (up ? -10 : 10); tagy[1] = m + (up ? 10 : -10); }
  const unit = o.unit || "", say = v => v == null ? "–" : num(v, o.dp ?? Math.max(dp, Math.abs(v) < 1000 ? 2 : 0)) + unit;
  box.innerHTML = `<p class="cr"></p><div class="cw" style="height:${H}px"><svg width="${W}" height="${H}" tabindex="0" role="img" aria-label="${esc(S.map(s => `${s.name}: ${say(s.points[0][1])} on ${D[0].slice(0, 10)}, ${say(s.points.at(-1)[1])} on ${D.at(-1).slice(0, 10)}`).join(". "))}. Arrow keys read each point.">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col[0]}" stop-opacity=".22"/><stop offset="1" stop-color="${col[0]}" stop-opacity="0"/></linearGradient></defs>
    ${T.map(t => `<path class="gr" d="M0 ${y(t).toFixed(1)}H${w}"/>${ends.some(e => Math.abs(e - y(t)) < 14) ? "" : `<text class="yt" x="${w + 7}" y="${(y(t) + 4).toFixed(1)}">${num(t, dp)}</text>`}`).join("")}
    ${o.band ? `<rect x="0" y="${y(o.band)}" width="${w}" height="${y(-o.band) - y(o.band)}" fill="var(--dim)" opacity=".12"/>` : ""}
    ${S.length === 1 ? `<path d="${path[0]}L${x(P[0].at(-1)[0]).toFixed(1)} ${h}L${x(P[0][0][0]).toFixed(1)} ${h}Z" fill="url(#${id})"/>` : ""}
    ${o.base == null ? "" : `<path d="M0 ${y(o.base).toFixed(1)}H${w}" stroke="var(--dim)" stroke-dasharray="3 4"/>`}
    ${path.map((d, i) => `<path d="${d}" fill="none" stroke="${col[i]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`).join("")}
    ${(o.marks || []).map(m => at.get(D[near(D, m)])).filter(i => i > 0).map(i => { const q = P[0][i]; return q ? `<circle cx="${x(q[0])}" cy="${y(q[1])}" r="4.5" fill="var(--warn)" stroke="var(--raise)" stroke-width="2"/>` : ""; }).join("")}
    ${Array.from({length: k}, (_, i) => { const j = Math.round(i / (k - 1) * (n - 1)); return `<text class="xt" x="${x(j).toFixed(1)}" y="${H - 4}" text-anchor="${i ? i === k - 1 ? "end" : "middle" : "start"}">${lab(D[j])}</text>`; }).join("")}
    ${right ? S.map((s, i) => { const v = s.points.at(-1)[1]; return `<g class="tagv" transform="translate(${w + 1} ${tagy[i].toFixed(1)})"><rect y="-9" width="${right - 1}" height="18" rx="4" style="fill:${col[i]}"/><text x="6" y="4">${num(v, Math.max(dp, Math.abs(v) < 100 ? 2 : Math.abs(v) < 1000 ? 1 : 0))}</text></g>`; }).slice(0, S.length > 2 ? 0 : 2).join("") : ""}
    <g class="xh" hidden><path class="v"/><path class="hz"/><g class="ps"></g><g class="hv"><rect y="-9" width="${right - 1}" height="18" rx="4"/><text x="6" y="4"></text></g></g></svg></div>`;
  const svg = box.querySelector("svg"), g = box.querySelector(".xh"), read = box.querySelector(".cr"), M = P.map(p => new Map(p));
  const val = (k, i) => { for (let j = i; j >= 0 && j > i - 12; j--) if (M[k].has(j)) return M[k].get(j); return null; };
  const me = {long: clock, i: null,
    show(i, py) {
      const last = i == null; i = last ? n - 1 : i; me.i = last ? null : i;
      read.innerHTML = S.map((s, k) => { const v = val(k, i), b = o.base ?? (o.rel === false ? null : P[k][0][1]), c = v == null || !b || o.rel === false ? "" : o.pts ? `${sign(v - b)}${Math.abs((v - b) * 100).toFixed(1)} bp` : `${sign(v - b)}${Math.abs((v / b - 1) * 100).toFixed(2)}%`;
        return `<span><i style="background:${col[k]}"></i>${S.length > 1 || o.name !== false ? esc(s.name) : ""} <b>${say(v)}</b>${c ? ` <em class="${v >= b ? "pos" : "neg"}">${c}</em>` : ""}</span>`; }).join("") + `<span class="mut">${(o.marks || []).some(m => near(D, m) === i) ? "Results, " : ""}${clock ? (one ? hm(D[i]) : day(D[i], false) + " " + hm(D[i])) : day(D[i])}</span>`;
      if (last) { g.setAttribute("hidden", ""); return; }
      g.removeAttribute("hidden"); g.querySelector(".v").setAttribute("d", `M${x(i).toFixed(1)} 0V${h}`);
      g.querySelector(".ps").innerHTML = S.map((s, k) => { const v = val(k, i); return v == null ? "" : `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="4.5" fill="${col[k]}" stroke="var(--raise)" stroke-width="2"/>`; }).join("");
      const hz = py != null && py > 0 && py < h; g.querySelector(".hz").setAttribute("d", hz ? `M0 ${py}H${w}` : ""); const t = g.querySelector(".hv"); t.style.display = hz && right ? "" : "none";
      if (hz) { t.setAttribute("transform", `translate(${w + 1} ${Math.max(9, Math.min(h - 9, py))})`); t.querySelector("text").textContent = num(lo + (1 - (py - 4) / (h - 8)) * (hi - lo), dp); }
    },
    sync(d) { d == null ? me.show(null) : D[0] <= d && D.at(-1) >= d ? me.show(near(D, d)) : me.show(null); }};
  const tell = i => { for (const c of bus) if (c !== me && c.long === me.long) c.sync(i == null ? null : D[i]); };
  svg.onpointermove = e => { if (!cross.on) return; const b = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.round((e.clientX - b.left) / w * (n - 1)))); me.show(i, e.clientY - b.top); tell(i); };
  svg.onpointerleave = () => { me.show(null); tell(null); };
  svg.onkeydown = e => { const s = {ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9}[e.key]; if (!s) return; e.preventDefault(); const i = Math.max(0, Math.min(n - 1, (me.i ?? n - 1) + s * (e.shiftKey ? 10 : 1))); me.show(i); tell(i); };
  svg.onblur = () => { me.show(null); tell(null); };
  me.show(null); return me;
}

/* columns either side of zero: one or two series, a tooltip on every slot */
function cols(box, o) {
  const W = box.clientWidth, H = o.h || box.clientHeight || 160, R = o.rows, K = o.names.length; if (W < 60 || H < 50 || !R.length) { box.innerHTML = ""; return; }
  const right = 52, foot = 18, w = W - right, h = H - foot, v = R.flatMap(r => r.slice(1)).filter(q => q != null), lo = Math.min(0, ...v), hi = Math.max(0, ...v), y = q => 6 + (hi - q) / (hi - lo || 1) * (h - 10), sw = w / R.length, bw = Math.max(1.5, Math.min(18, (sw - 2) / K - 1)), z = y(0);
  const c = (q, k) => o.colors?.[k] || (o.tone ? q < 0 ? "var(--bad)" : "var(--good)" : `var(--s${k + 1})`), f = o.f || (q => num(q, Math.abs(q) < 100 ? 1 : 0));
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(o.label || o.names.join(" and "))}"><path class="gr" d="M0 ${z.toFixed(1)}H${w}"/>${[hi, lo].filter(q => Math.abs(q) > (hi - lo) * .08).map(q => `<path class="gr" d="M0 ${y(q).toFixed(1)}H${w}" opacity=".5"/><text class="yt" x="${w + 6}" y="${y(q) + 4}">${f(q)}</text>`).join("")}<text class="yt" x="${w + 6}" y="${z + 4}">0</text>`
    + R.map((r, i) => `<g data-tip="${esc(`${r[0]}: ${o.names.map((m, k) => `${m} ${r[k + 1] == null ? "not known" : f(r[k + 1])}`).join(", ")}`)}"><rect x="${(i * sw).toFixed(1)}" width="${sw.toFixed(1)}" height="${h}" fill="transparent"/>${r.slice(1).map((q, k) => q == null ? "" : `<rect x="${(i * sw + sw / 2 + (k - K / 2) * (bw + 1)).toFixed(1)}" y="${Math.min(z, y(q)).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, Math.abs(y(q) - z)).toFixed(1)}" rx="${Math.min(3, bw / 3)}" fill="${c(q, k)}"/>`).join("")}</g>`).join("")
    + [0, R.length - 1].map((i, k) => `<text class="xt" x="${k ? w : 0}" y="${H - 3}" text-anchor="${k ? "end" : "start"}">${esc(R[i][0])}</text>`).join("") + "</svg>";
}

/* each dot is one day; the line is the least-squares fit */
function dots(box, o) {
  const W = box.clientWidth, H = o.h || box.clientHeight || 260, p = o.rows; if (W < 80 || p.length < 5) { box.innerHTML = ""; return; }
  const q = (a, f) => { const s = [...a].sort((m, n) => m - n); return s[Math.floor(f * (s.length - 1))]; }, ax = Math.max(Math.abs(q(p.map(r => r[1]), .005)), q(p.map(r => r[1]), .995)) * 1.1, ay = Math.max(Math.abs(q(p.map(r => r[2]), .005)), q(p.map(r => r[2]), .995)) * 1.1, x = v => W / 2 + v / ax * (W / 2 - 8), y = v => (H - 20) / 2 - v / ay * ((H - 20) / 2 - 6);
  const mx = p.reduce((s, r) => s + r[1], 0) / p.length, my = p.reduce((s, r) => s + r[2], 0) / p.length, b = p.reduce((s, r) => s + (r[1] - mx) * (r[2] - my), 0) / p.reduce((s, r) => s + (r[1] - mx) ** 2, 0), a = my - b * mx, lim = Math.min(ax, Math.abs(b) > 1e-9 ? ay / Math.abs(b) : ax);
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(`Daily moves of ${o.x} across and ${o.y} up, ${p.length} days`)}"><path class="gr" d="M${W / 2} 0V${H - 20}M0 ${(H - 20) / 2}H${W}"/>${p.filter(r => Math.abs(r[1]) <= ax && Math.abs(r[2]) <= ay).map(r => `<circle cx="${x(r[1]).toFixed(1)}" cy="${y(r[2]).toFixed(1)}" r="4" fill="var(--s1)" fill-opacity=".45" data-tip="${esc(`${day(r[0])}: ${o.x} ${sign(r[1])}${Math.abs(r[1]).toFixed(2)}, ${o.y} ${sign(r[2])}${Math.abs(r[2]).toFixed(2)}`)}"/>`).join("")}<path d="M${x(-lim)} ${y(a - b * lim)}L${x(lim)} ${y(a + b * lim)}" stroke="var(--s2)" stroke-width="2"/><text class="xt" x="${W - 2}" y="${H - 4}" text-anchor="end">${esc(o.x)} →</text><text class="xt" x="${W / 2 + 6}" y="11">↑ ${esc(o.y)}</text></svg>`;
}

/* ---------- the stock map: area = market value, colour = move ---------- */
function squarify(items, x, y, w, h, out) {
  let i = 0; const tot = items.reduce((s, r) => s + r.v, 0), k = w * h / (tot || 1);
  while (i < items.length && w > .5 && h > .5) {
    const side = Math.min(w, h); let row = [], sum = 0, worst = Infinity;
    for (; i < items.length; i++) { const a = items[i].v * k, s = sum + a, big = Math.max(...row, a), small = Math.min(...row, a), r = Math.max(side * side * big / (s * s), s * s / (side * side * small)); if (r > worst) break; row.push(a); sum = s; worst = r; }
    const t = sum / side; let o = 0;
    row.forEach((a, j) => { const l = a / t, it = items[i - row.length + j]; w >= h ? out.push({...it, x, y: y + o, w: t, h: l}) : out.push({...it, x: x + o, y, w: l, h: t}); o += l; });
    w >= h ? (x += t, w -= t) : (y += t, h -= t);
  }
  return out;
}
const step = (v, m) => v == null ? "hn" : Math.abs(v) < m * .08 ? "hz" : (v > 0 ? "hg" : "hr") + (Math.abs(v) < m * .35 ? 1 : Math.abs(v) < m * .8 ? 2 : 3);
function heat(box, o) {
  const W = box.clientWidth, H = box.clientHeight; if (W < 80 || H < 80 || !o.rows.length) { box.innerHTML = ""; return; }
  const by = {}; for (const r of o.rows.slice(0, W < 560 ? 130 : 500)) if (r.area > 0 || r.mcap > 0) (by[r.sector] ||= []).push({v: r.area ?? r.mcap ** .72, r});      // a gentle power, so the largest names do not swallow the map
  const secs = squarify(Object.entries(by).map(([s, l]) => ({s, l, v: l.reduce((a, b) => a + b.v, 0)})).sort((a, b) => b.v - a.v), 0, 0, W, H, []);
  box.innerHTML = secs.map(s => {
    const head = s.h > 44 && s.w > 54 ? 17 : 0, m = s.l.filter(t => t.r[o.k] != null), size = r => r.wt ?? r.mcap, avg = o.sum ? m.reduce((a, t) => a + t.r[o.k], 0) : m.reduce((a, t) => a + t.r[o.k] * size(t.r), 0) / (m.reduce((a, t) => a + size(t.r), 0) || 1), u = o.sum ? "" : "%", dp = o.sum ? 2 : 1;
    const t = squarify(s.l.sort((a, b) => b.v - a.v), s.x + 1, s.y + 1 + head, s.w - 2, s.h - 2 - head, []);
    return (head ? `<button class="hs" style="left:${s.x + 1}px;top:${s.y + 1}px;width:${s.w - 2}px" data-sec="${esc(s.s)}" data-tip="${esc(`${s.s}: ${sign(avg)}${Math.abs(avg).toFixed(2)}${o.sum ? " points" : "% weighted by size"}, ${s.l.length} ${s.l.length > 1 ? "companies" : "company"}`)}">${esc(s.s)}${s.w > 130 ? ` <i>${sign(avg)}${Math.abs(avg).toFixed(dp)}${u}</i>` : ""}</button>` : "")
      + t.map(q => { const r = q.r, c = r[o.k], fs = Math.min(19, (q.w - 10) / (r.symbol.length * .74 + (r.symbol.match(/[MW&]/g) || []).length * .22)), big = fs >= 8.5 && q.h > fs * 1.5; return `<a class="ht ${step(c, o.max)}${r.low ? " hu" : ""}" tabindex="-1" href="#stock/${r.isin}" style="left:${q.x.toFixed(1)}px;top:${q.y.toFixed(1)}px;width:${Math.max(1, q.w - 1).toFixed(1)}px;height:${Math.max(1, q.h - 1).toFixed(1)}px;font-size:${fs.toFixed(1)}px" data-tip="${esc(r.tip || `${r.name}: ${c == null ? "no price" : sign(c) + Math.abs(c).toFixed(2) + "%"}. ₹${num(r.mcap)} crore${r.pe ? `, P/E ${r.pe}` : ""}`)}">${big ? `<b>${esc(r.symbol)}</b>${q.h > fs * 2.9 && fs > 9.5 && c != null ? `<span>${sign(c)}${Math.abs(c).toFixed(dp)}${u}</span>` : ""}` : ""}</a>`; }).join("");
  }).join("");
}

/* ---------- Excel: .xlsx in and out, no library ---------- */
const crcT = Uint32Array.from({length: 256}, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ n >>> 1 : n >>> 1; return n >>> 0; });
const crc = b => { let c = 0xFFFFFFFF; for (const x of b) c = crcT[(c ^ x) & 255] ^ c >>> 8; return (c ^ 0xFFFFFFFF) >>> 0; };
const pipe = async (b, S, f) => new Uint8Array(await new Response(new Blob([b]).stream().pipeThrough(new S(f))).arrayBuffer());
async function zip(files) {
  const e = new TextEncoder(), out = [], dir = []; let at = 0;
  for (const [n, t] of files) {
    const name = e.encode(n), raw = e.encode(t), z = await pipe(raw, CompressionStream, "deflate-raw"), h = new DataView(new ArrayBuffer(30)), c = new DataView(new ArrayBuffer(46)), sum = crc(raw);
    [[0, 0x04034b50, 4], [4, 20, 2], [8, 8, 2], [12, 0x21, 2], [14, sum, 4], [18, z.length, 4], [22, raw.length, 4], [26, name.length, 2]].forEach(([o, v, s]) => s === 4 ? h.setUint32(o, v, true) : h.setUint16(o, v, true));
    [[0, 0x02014b50, 4], [4, 20, 2], [6, 20, 2], [10, 8, 2], [14, 0x21, 2], [16, sum, 4], [20, z.length, 4], [24, raw.length, 4], [28, name.length, 2], [42, at, 4]].forEach(([o, v, s]) => s === 4 ? c.setUint32(o, v, true) : c.setUint16(o, v, true));
    out.push(h.buffer, name, z); dir.push(c.buffer, name); at += 30 + name.length + z.length;
  }
  const size = dir.reduce((s, b) => s + b.byteLength, 0), end = new DataView(new ArrayBuffer(22)); [[0, 0x06054b50, 4], [8, files.length, 2], [10, files.length, 2], [12, size, 4], [16, at, 4]].forEach(([o, v, s]) => s === 4 ? end.setUint32(o, v, true) : end.setUint16(o, v, true));
  return new Blob([...out, ...dir, end.buffer], {type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
}
const colName = i => { let s = ""; for (i++; i; i = (i - 1) / 26 | 0) s = String.fromCharCode(65 + (i - 1) % 26) + s; return s; };
const serial = d => Math.round(Date.parse(d + "T00:00Z") / 864e5) + 25569;
const xsafe = s => String(s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, "").replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`).slice(0, 32000);
/* text goes in as text cells, so nothing in a sheet can run as a formula */
async function workbook(sheets) {
  const used = new Set(), names = sheets.map(s => { let n = s.name.replace(/[\\/?*[\]:]/g, " ").slice(0, 28) || "Sheet", k = 2; while (used.has(n.toLowerCase())) n = n.slice(0, 25) + " " + k++; used.add(n.toLowerCase()); return n; });
  const cellX = (v, r, c) => { const a = colName(c) + r; if (v == null || v === "") return ""; if (typeof v === "number" && isFinite(v)) return `<c r="${a}"${r === 1 ? ' s="1"' : ""}><v>${v}</v></c>`; if (r > 1 && /^\d{4}-\d\d-\d\d$/.test(v)) return `<c r="${a}" s="2"><v>${serial(v)}</v></c>`; return `<c r="${a}" t="inlineStr"${r === 1 ? ' s="1"' : ""}><is><t xml:space="preserve">${xsafe(v)}</t></is></c>`; };
  const sheet = s => { const wide = Math.max(...s.rows.map(r => r.length)), W = Array.from({length: wide}, (_, c) => Math.min(60, Math.max(9, ...s.rows.slice(0, 200).map(r => String(r[c] ?? "").length + 2)))); return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${W.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols><sheetData>${s.rows.map((r, i) => `<row r="${i + 1}">${r.map((v, c) => cellX(v, i + 1, c)).join("")}</row>`).join("")}</sheetData>${s.rows.length > 2 ? `<autoFilter ref="A1:${colName(wide - 1)}${s.rows.length}"/>` : ""}</worksheet>`; };
  const x = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', ns = "http://schemas.openxmlformats.org", R = `${ns}/officeDocument/2006/relationships`;
  return zip([["[Content_Types].xml", `${x}<Types xmlns="${ns}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${names.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("")}</Types>`],
    ["_rels/.rels", `${x}<Relationships xmlns="${ns}/package/2006/relationships"><Relationship Id="rId1" Type="${R}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ["xl/workbook.xml", `${x}<workbook xmlns="${ns}/spreadsheetml/2006/main" xmlns:r="${R}"><sheets>${names.map((n, i) => `<sheet name="${xsafe(n)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets></workbook>`],
    ["xl/_rels/workbook.xml.rels", `${x}<Relationships xmlns="${ns}/package/2006/relationships">${names.map((_, i) => `<Relationship Id="rId${i + 1}" Type="${R}/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("")}<Relationship Id="rIdS" Type="${R}/styles" Target="styles.xml"/></Relationships>`],
    ["xl/styles.xml", `${x}<styleSheet xmlns="${ns}/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="dd\\-mmm\\-yyyy"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0B1F3A"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`],
    ...sheets.map((s, i) => [`xl/worksheets/sheet${i + 1}.xml`, sheet(s)])]);
}
async function unzip(buf) {
  const v = new DataView(buf), u = new Uint8Array(buf); let e = buf.byteLength - 22; while (e >= 0 && v.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0) throw Error("This is not an .xlsx file. Save it as Excel Workbook (.xlsx) or CSV and try again.");
  const n = v.getUint16(e + 10, true); let p = v.getUint32(e + 16, true), F = {};
  for (let i = 0; i < n; i++) { const nl = v.getUint16(p + 28, true); F[new TextDecoder().decode(u.subarray(p + 46, p + 46 + nl))] = [v.getUint16(p + 10, true), v.getUint32(p + 20, true), v.getUint32(p + 24, true), v.getUint32(p + 42, true)]; p += 46 + nl + v.getUint16(p + 30, true) + v.getUint16(p + 32, true); }
  return {has: k => k in F, async text(k) { const [m, c, full, o] = F[k]; if (full > 8e7) throw Error("A sheet in this file is too large to open here."); const s = o + 30 + v.getUint16(o + 26, true) + v.getUint16(o + 28, true), b = u.subarray(s, s + c); return new TextDecoder().decode(m ? await pipe(b, DecompressionStream, "deflate-raw") : b); }};
}
async function readXlsx(buf) {
  const z = await unzip(buf), xml = async k => new DOMParser().parseFromString(await z.text(k), "application/xml"), T = (d, n) => [...d.getElementsByTagNameNS("*", n)];
  const wb = await xml("xl/workbook.xml"), rel = Object.fromEntries(T(await xml("xl/_rels/workbook.xml.rels"), "Relationship").map(r => [r.getAttribute("Id"), r.getAttribute("Target").replace(/^\/?(xl\/)?/, "xl/")])), old = T(wb, "workbookPr")[0]?.getAttribute("date1904") === "1";
  const str = z.has("xl/sharedStrings.xml") ? T(await xml("xl/sharedStrings.xml"), "si").map(s => T(s, "t").filter(t => t.parentNode.localName !== "rPh").map(t => t.textContent).join("")) : [];
  const st = z.has("xl/styles.xml") ? await xml("xl/styles.xml") : null, cus = st ? Object.fromEntries(T(st, "numFmt").map(f => [f.getAttribute("numFmtId"), f.getAttribute("formatCode").replace(/"[^"]*"|\[[^\]]*\]|\\./g, "")])) : {}, xf = st ? T(T(st, "cellXfs")[0] || st, "xf").map(x => { const i = +x.getAttribute("numFmtId"); return i >= 14 && i <= 22 || /[dy]/i.test(cus[i] || ""); }) : [];
  const out = [];
  for (const s of T(wb, "sheet").slice(0, 20)) {
    const f = rel[s.getAttributeNS("http://schemas.openxmlformats.org/officeDocument/2006/relationships", "id")]; if (!f || !z.has(f)) continue;
    const rows = []; for (const r of T(await xml(f), "row").slice(0, 20000)) { const row = []; for (const c of T(r, "c")) { const ref = (c.getAttribute("r") || "").match(/^[A-Z]+/)?.[0], i = ref ? [...ref].reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) - 1 : row.length; if (i > 200) continue; const t = c.getAttribute("t"), raw = T(c, "v")[0]?.textContent; let v = t === "s" ? str[+raw] : t === "inlineStr" ? T(c, "t").map(q => q.textContent).join("") : t === "str" || t === "e" ? raw : t === "b" ? raw === "1" ? "Yes" : "No" : raw === undefined ? "" : +raw; if (typeof v === "number" && xf[+c.getAttribute("s")]) v = new Date((v - 25569 + (old ? 1462 : 0)) * 864e5).toISOString().slice(0, 10); row[i] = v ?? ""; } rows.push(Array.from(row, q => q ?? "")); }
    out.push({name: s.getAttribute("name"), rows: rows.filter(r => r.some(q => q !== ""))});
  }
  return out;
}
function readCsv(t) {
  t = t.replace(/^\ufeff/, ""); const l = t.slice(0, 4000).split("\n")[0], d = [",", "\t", ";"].map(c => [l.split(c).length, c]).sort((a, b) => b[0] - a[0])[0][1], out = [[]]; let q = false, s = "";
  for (let i = 0; i < t.length; i++) { const c = t[i]; if (q) { if (c === '"') t[i + 1] === '"' ? (s += '"', i++) : q = false; else s += c; } else if (c === '"') q = true; else if (c === d) { out.at(-1).push(s); s = ""; } else if (c === "\n") { out.at(-1).push(s.replace(/\r$/, "")); s = ""; out.push([]); if (out.length > 20000) break; } else s += c; }
  if (s) out.at(-1).push(s);
  return out.map(r => r.map(v => { const n = plain(v); return n == null || /^0\d/.test(v) ? v.trim() : n; })).filter(r => r.some(v => v !== ""));
}
const plain = v => { if (typeof v === "number") return v; const s = String(v).replace(/[₹$€,%\s]/g, "").replace("−", "-").replace(/^\((.+)\)$/, "-$1"); return /^-?\d*\.?\d+(e-?\d+)?$/i.test(s) ? +s : null; };
const asDate = v => {      // day first, as Indian files write it, unless that is impossible
  const s = String(v).trim(), p = (y, m, d) => { y = +y < 100 ? 2000 + +y : +y; const t = new Date(Date.UTC(y, m - 1, d)); return t.getUTCMonth() === m - 1 && y > 1950 && y < 2100 ? t.toISOString().slice(0, 10) : null; }; let m;
  if (m = s.match(/^(\d{4})-(\d\d)-(\d\d)/)) return p(m[1], +m[2], +m[3]);
  if (m = s.match(/^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{2,4})$/)) return p(m[3], +m[2], +m[1]) || p(m[3], +m[1], +m[2]);
  if (m = s.match(/^(\d{1,2})[-/ ]([a-z]{3})[a-z]*[-/ ,]+(\d{2,4})$/i)) return p(m[3], "janfebmaraprmayjunjulaugsepoctnovdec".indexOf(m[2].toLowerCase()) / 3 + 1, +m[1]);
  if (m = s.match(/^([a-z]{3})[a-z]* (\d{1,2}),? (\d{4})$/i)) return p(m[3], "janfebmaraprmayjunjulaugsepoctnovdec".indexOf(m[1].toLowerCase()) / 3 + 1, +m[2]);
  return null;
};
const saveBook = async (name, sheets) => { const b = await workbook(sheets); save(name, b, b.type); };

/* ---------- panels ---------- */
const ICON = [[/risk|limit|before real|stress|crash/i, "alert"], [/news|article|headline/i, "n_news"], [/date|calendar|ahead|when/i, "calendar"], [/chart|price|return|history|line/i, "chart"], [/avoid/i, "ban"], [/watch|idea|opportunit/i, "n_ideas"], [/fund|manager|house|holding/i, "n_money"], [/sector|industry/i, "n_sectors"], [/test|score|hit|done|record/i, "n_score"], [/link|flow|travel|map/i, "n_links"], [/compan|stock|name/i, "n_stocks"], [/alike|peer|same/i, "n_boat"]];
const saveSt = (id, st) => ls.set("desk2:" + id, st);
const pageOf = el => el.closest(".board")?.dataset.board || location.hash.split("/")[1] || "today";
function tools(p) {
  const t = document.createElement("span"); t.className = "pt";
  t.innerHTML = `<button class="tb tvb" data-a="tab" aria-pressed="false" aria-label="Show the figures as a table" data-tip="Show as a table">${use("table")}</button><button class="tb" data-a="xls" aria-label="Download this panel for Excel" data-tip="Download for Excel">${use("n_excel")}</button><button class="tb" data-a="min" aria-label="Minimise" data-tip="Minimise">${use("minus")}</button><button class="tb" data-a="max" aria-label="Maximise" aria-pressed="false" data-tip="Maximise">${use("max")}</button>`;
  return t;
}
const title = p => p.querySelector(":scope>.hd>h2,:scope>.ph>h2")?.innerText.trim() || "Panel";
function dress(p) {                          // any section with a heading gets the same head and the same three buttons
  if (p._d || p.classList.contains("pan") || p.closest(".deep,#side,#ask,.box") || p.parentElement.closest(".pn,.pan")) return; p._d = 1;
  let h = p.querySelector(":scope>.hd>h2:first-child")?.parentElement; const h2 = h ? h.querySelector("h2") : p.querySelector(":scope>h2,:scope>.sec>h2"); if (!h2) return;
  p.classList.add("pn");
  if (!h) { h = document.createElement("div"); h.className = "hd"; p.prepend(h); h.append(h2); }
  h2.classList.remove("sec"); const ic = ICON.find(i => i[0].test(h2.textContent)); h2.insertAdjacentHTML("beforebegin", use(p.dataset.i || (ic ? ic[1] : "dotgrid"), "i hi")); h.append(tools(p));
  if (ls.get("min:" + pageOf(p), []).includes(title(p))) setMin(p, true, false);
}
function setMin(p, on, keep = true) {
  p.classList.toggle("min", on); const b = p.querySelector("[data-a=min]"); if (b) { b.setAttribute("aria-label", on ? "Open again" : "Minimise"); b.dataset.tip = on ? "Open again" : "Minimise"; b.innerHTML = use(on ? "plus" : "minus"); }
  const board = p.closest(".board");
  if (keep && !board) { const k = "min:" + pageOf(p), l = new Set(ls.get(k, [])); on ? l.add(title(p)) : l.delete(title(p)); ls.set(k, [...l]); }
  if (board) { const st = ls.get("desk2:" + board.dataset.board, {}); if (keep) { st.min = {...st.min, [p.dataset.p]: on}; saveSt(board.dataset.board, st); } dock(board); }
}
function setMax(p, on) {
  $$(".max").forEach(q => { q.classList.remove("max"); const b = q.querySelector("[data-a=max]"); b.innerHTML = use("max"); b.setAttribute("aria-label", "Maximise"); b.setAttribute("aria-pressed", "false"); b.dataset.tip = "Maximise"; });
  document.body.classList.toggle("maxed", on); if (!on) $$(".board").forEach(refit);
  if (on) { p.classList.remove("min"); p.classList.add("max"); p.scrollTop = 0; const b = p.querySelector("[data-a=max]"); b.innerHTML = use("restore"); b.setAttribute("aria-label", "Back to its place"); b.setAttribute("aria-pressed", "true"); b.dataset.tip = "Back to its place (Esc)"; }
  document.dispatchEvent(new Event("panels"));
}
/* the few panels a page shows at first, with their width and height; every other panel waits, by name, under "More on this page". A page not listed shows all. */
const OPEN = {today: {yours: [7, 9], mine: [5, 9], map: [8, 11], news: [4, 11]}, fund: {fmap: [8, 13], line: [4, 6], sect: [4, 7], bets: [12, 14]}, books: {st: [12, 16], est: [7, 12], look: [5, 12]}, ship: {lead: [7, 8], quad: [5, 8], names: [12, 13]}, risk: {hold: [8, 13], room: [4, 10], bets: [12, 12]},
  ahead: {top: [5, 13], weeks: [7, 6], last: [7, 7]}, try: {edit: [7, 12], diff: [5, 12]}, next: {ask: [5, 14], list: [7, 14]}, trade: {pros: [4, 8], cons: [4, 8], gates: [4, 8], fx: [4, 8]}, versus: {fly: [6, 8], turn: [6, 4], figs: [12, 12]},
  chart: {candle: [8, 13], read: [4, 13]}, peers: {table: [12, 13]}, numbers: {say: [5, 9], grow: [7, 9], years: [12, 13]}, owners: {line: [6, 9], funds: [6, 9]}, results: {react: [6, 9], est: [6, 9]}, factors: {all: [8, 16], hdg: [4, 14]}, brokers: {houses: [8, 13], cons: [4, 8]},
  markets: {board: [12, 8], world: [12, 16]}, word: {price: [7, 9], wire: [5, 9], moves: [12, 12]}, supply: {flow: [12, 15], names: [12, 8]}};
const shut = (b, k, st) => st.min?.[k] ?? !!(OPEN[b] && !OPEN[b][k]);
const pans = b => [...b.children].filter(c => c.classList.contains("pan"));
function dock(b) {                          // the foot of a page: every panel that is closed, by name
  const d = b.querySelector(":scope>.dock"); if (!d) return; if (d.nextElementSibling) b.append(d);
  const l = pans(b), id = b.dataset.board, m = l.filter(p => p.classList.contains("min")), st = ls.get("desk2:" + id, {}), own = !!(st.size || st.order || Object.keys(st.min || {}).length), any = l.some(p => OPEN[id] && !OPEN[id][p.dataset.p]);
  d.hidden = !m.length && !own;
  d.innerHTML = `${m.length ? `<span>More on this page</span>${m.map(p => `<button data-open="${p.dataset.p}">${esc(p.dataset.t)}</button>`).join("")}` : ""}<i></i>${m.length > 1 ? `<button class="q" data-every="1">Open all</button>` : any && !m.length ? `<button class="q" data-every="0">Show fewer</button>` : ""}${own ? `<button class="q" data-reset>Reset this layout</button>` : ""}`;
  refit(b);
}
function openPan(b, k) {
  const p = pans(b).find(p => p.dataset.p === k); if (!p) return; b.append(p); setMin(p, false); keepOrder(b);
  setTimeout(() => { p.scrollIntoView({block: "center", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"}); const h = p.querySelector(".ph h2"); h?.setAttribute("tabindex", "-1"); h?.focus({preventScroll: true}); }, 90);
}
function every(b, on) { const id = b.dataset.board, st = ls.get("desk2:" + id, {}); st.min = {}; if (on) pans(b).forEach(p => st.min[p.dataset.p] = false); saveSt(id, st); pans(b).forEach(p => p.classList.toggle("min", shut(id, p.dataset.p, st))); dock(b); }
function head(p, st) {                       // title bar, the three buttons, the corner to pull, and the saved size
  p._d = 1; const h = document.createElement("div"); h.className = "ph"; h.innerHTML = `<button class="grip" aria-label="Move ${esc(p.dataset.t)}. Arrow keys move it, Shift and arrow keys resize it" data-tip="Drag to move">${use(p.dataset.i || "dotgrid", "i hi")}${use("grip", "i gr2")}</button><h2>${esc(p.dataset.t)}</h2>`; const x = p.querySelector(":scope>.px"); if (x) h.append(x); const tl = tools(p); tl.prepend(h.querySelector(".grip")); h.append(tl); p.prepend(h);
  p.insertAdjacentHTML("beforeend", `<button class="all" data-a="all">Show all</button><span class="rz" aria-hidden="true"></span>`); p._w = p.dataset.w; p._h = p.dataset.h; size(p, ...(st.size?.[p.dataset.p] || OPEN[p.parentElement?.dataset.board]?.[p.dataset.p] || [p._w, p._h]));
  if (shut(p.parentElement.dataset.board, p.dataset.p, st)) p.classList.add("min");
}
function late(p) {                           // a panel whose figures came after the page was drawn
  const b = p.parentElement, k = p.dataset.p, st = ls.get("desk2:" + b.dataset.board, {}); head(p, st); if (!b._first.includes(k)) b._first.splice(pans(b).indexOf(p), 0, k);
  if (st.order?.includes(k)) for (const o of st.order) { const q = pans(b).find(q => q.dataset.p === o); if (q) b.append(q); }
  dock(b);
}
function board(b) {                         // called when the page is drawn: apply the saved order, sizes and minimised panels
  const id = b.dataset.board, st = ls.get("desk2:" + id, {}); b.insertAdjacentHTML("beforeend", `<div class="dock" role="group" aria-label="More on this page" hidden></div>`);
  for (const p of pans(b)) {
    head(p, st);
  }
  b._first = pans(b).map(p => p.dataset.p); for (const k of (st.order || []).filter(k => b._first.includes(k))) b.append(pans(b).find(p => p.dataset.p === k));
  dock(b);
  b._fw = 0; new ResizeObserver(() => { if (b.clientWidth !== b._fw) { b._fw = b.clientWidth; refit(b); } }).observe(b);
  new MutationObserver(l => { if (l.some(m => { const t = m.target.nodeType === 1 ? m.target : m.target.parentElement; return t && !t.closest(".cv,.dock,svg,.ph"); })) refit(b); }).observe(b, {childList: true, subtree: true, characterData: true}); fit(b);
}
const size = (p, w, h) => { p.dataset.w = w; p.dataset.h = h; p.style.setProperty("--w", w); p.style.setProperty("--h", h); };
/* ---------- fit: a panel takes the height its content needs; long tables and charts give or take a little so that no gaps are left between panels.
   Heights are counted in steps of 12 px (one stored row = 4 steps). A panel the reader resized by hand keeps that size. ---------- */
const STEP = 12, UNIT = 4;
const wide = (w, bw) => bw < 700 ? 12 : bw < 940 ? (w <= 6 ? 6 : 12) : bw < 1090 && w === 3 ? 4 : w;
function pack(L, H) {                        // each panel goes to the highest free place, in reading order
  const top = Array(12).fill(0), out = L.map((p, i) => { let best = 0, y = Infinity; for (let c = 0; c + p.w <= 12; c++) { const t = Math.max(...top.slice(c, c + p.w)); if (t < y) { y = t; best = c; } } top.fill(y + H[i], best, best + p.w); return {x: best, y, w: p.w, h: H[i]}; }), end = Math.max(...top);
  const free = (o, x, y0, y1) => x >= 0 && x < 12 && !out.some(q => q !== o && q.x <= x && x < q.x + q.w && q.y < y1 && y0 < q.y + q.h);
  out.forEach((o, i) => { if (L[i].hand) return; while (free(o, o.x + o.w, o.y, o.y + o.h)) o.w++; while (free(o, o.x - 1, o.y, o.y + o.h)) { o.x--; o.w++; } });
  out.forEach((o, i) => { if (L[i].hand) return; let to = end; for (const q of out) if (q !== o && q.y >= o.y + o.h && q.x < o.x + o.w && o.x < q.x + q.w) to = Math.min(to, q.y); o.h = to - o.y; });
  let blank = 0, area = 0; out.forEach((o, i) => { area += o.w * o.h; blank += o.w * Math.max(0, o.h - (L[i].flex ? Math.max(L[i].want, L[i].cap * 1.35) : L[i].want)); });
  return {out, end, cost: blank + 2 * (12 * end - area)};
}
function fit(b) {
  const bw = b.clientWidth; if (!bw || document.body.classList.contains("maxed")) return;
  if (getComputedStyle(b).display !== "grid") return pans(b).forEach(p => { const pb = p.querySelector(":scope>.pb"); if (p.classList.contains("min") || !pb || pb.classList.contains("nos")) return; p.classList.remove("cut"); p.classList.toggle("cut", !p._all && p.offsetHeight > 860); });
  const P = pans(b).filter(p => !p.classList.contains("min")), st = ls.get("desk2:" + b.dataset.board, {}).size || {}; if (!P.length) return;
  const L = P.map(p => ({p, hand: !!st[p.dataset.p], w: st[p.dataset.p] ? (bw < 700 ? 12 : +p.dataset.w) : wide(+p.dataset.w, bw), cap: +p.dataset.h * UNIT, chart: !!p.querySelector(":scope>.pb.nos")})), at = P.map(p => p.querySelector(":scope>.pb")?.scrollTop || 0);
  const was = P.map(p => p.style.gridColumn); L.forEach(q => q.p.style.gridColumn = `span ${q.w}`); b.classList.add("sizeup"); const nat = L.map(q => Math.ceil((q.p.offsetHeight + STEP) / STEP)); b.classList.remove("sizeup"); P.forEach((p, i) => at[i] && (p.querySelector(":scope>.pb").scrollTop = at[i]));
  const dk = b.querySelector(":scope>.dock"), dh = dk && !dk.hidden ? Math.ceil((dk.offsetHeight + 12) / STEP) : 0, k = JSON.stringify([bw, dh, L.map((q, i) => [q.p.dataset.p, q.w, q.cap, q.hand, q.chart, nat[i], !!q.p._all])]);
  if (b._k === k) return P.forEach((p, i) => p.style.gridColumn = was[i]); b._k = k;      // same panels, same content heights: the places stand
  L.forEach((q, i) => { q.flex = !q.hand && !q.p._all && (q.chart || nat[i] > q.cap * 1.15); q.want = q.p._all ? nat[i] : q.hand || q.chart ? q.cap : q.flex ? q.cap : nat[i]; q.most = q.chart ? q.cap * 1.35 : Math.min(nat[i], q.cap * 1.35); });
  let H = L.map(q => q.want), best = pack(L, H); const cost = (H, r) => r.cost + L.reduce((s, q, i) => s + (q.flex ? q.w * Math.abs(H[i] - q.cap) * .12 : 0), 0) + r.end * .6; let c0 = cost(H, best);
  for (let pass = 0; pass < 3 && c0 > 0; pass++) { let moved = false; L.forEach((q, i) => { if (!q.flex) return; const lo = Math.max(16, Math.round(q.cap * .62)); for (let h = lo; h <= q.most; h += 1) { if (h === H[i]) continue; const T = [...H]; T[i] = h; const r = pack(L, T), c = cost(T, r); if (c < c0 - .01) { H = T; best = r; c0 = c; moved = true; } } }); if (!moved) break; }
  best.out.forEach((o, i) => { const s = L[i].p.style; s.gridColumn = `${o.x + 1} / span ${o.w}`; s.gridRow = `${o.y + 1} / span ${o.h}`; L[i].p.classList.toggle("cut", !L[i].hand && !L[i].chart && !L[i].p._all && nat[i] > o.h + 1); });
  if (dh) dk.style.gridRow = `${best.end + 1} / span ${dh}`;
  b.classList.add("fitted");
}
const due = new Map(), refit = b => { if (!b || due.has(b)) return; due.set(b, setTimeout(() => { due.delete(b); if (b.isConnected) fit(b); }, 40)); };
const keepSize = p => { refit(p.closest(".board")); const b = p.closest(".board"), st = ls.get("desk2:" + b.dataset.board, {}); st.size = {...st.size, [p.dataset.p]: [+p.dataset.w, +p.dataset.h]}; saveSt(b.dataset.board, st); };
const keepOrder = b => { const st = ls.get("desk2:" + b.dataset.board, {}); st.order = pans(b).map(p => p.dataset.p); saveSt(b.dataset.board, st); };
window.foldAll = b => { const l = $$(".page .board").find(x => x.offsetParent); if (!l) return; const p = pans(l), on = p.some(q => !q.classList.contains("min")); setMax(null, false); p.forEach(q => setMin(q, on)); b.textContent = on ? "Open all" : "Minimise all"; };
window.openNamed = k => { const b = $$(".board").find(x => x.offsetParent); if (b) openPan(b, k); };
window.resetBoard = () => {
  const b = $$(".board").find(x => x.offsetParent); if (!b) return; const id = b.dataset.board; saveSt(id, {});
  for (const k of b._first) { const p = pans(b).find(p => p.dataset.p === k); if (!p) continue; b.append(p); size(p, ...(OPEN[id]?.[k] || [p._w, p._h])); p._all = false; p.classList.remove("whole"); p.classList.toggle("min", shut(id, k, {})); }
  b._k = ""; dock(b);
};
/* what a panel would look like in Excel: its table as shown, else the figures behind its chart */
const cellV = c => { if (c.dataset.v) return isNaN(c.dataset.v) ? c.dataset.v : +c.dataset.v; const t = (c.querySelector("input.w")?.value ?? c.innerText).trim().replace(/\s*\n\s*/g, " "), n = plain(t); return n != null && !/^0\d/.test(t) ? n : t; };
function grab(p) {
  const t = $$("table", p).find(t => t.offsetParent || p.classList.contains("min")); if (t && t.rows.length > 1) return [...t.rows].map(r => [...r.cells].filter(c => !c.hasAttribute("data-skip")).map(cellV));
  const c = $$(".cv", p).find(c => c._o); if (c) return behind(c);
  const l = $$("li,article", p).filter(l => l.offsetParent && !l.parentElement.closest("li,article")); return l.length ? [[title(p)], ...l.map(l => l.innerText.split("\n").map(s => s.trim()).filter(Boolean).map(s => plain(s) ?? s))] : [[title(p)], [p.innerText.trim()]];
}
function behind(c) {                         // the figures a chart was drawn from
  if (c._o.chart) { const x = c._o.chart; return [["Date", "Open", "High", "Low", "Close", "Volume"], ...x.d.map((d, i) => [d, x.o[i], x.h[i], x.l[i], x.c[i], x.v[i]]).slice(-(c._o.n || 250))]; }
  if (c._o.rows?.[0]?.n) return [["Name", c._o.x, c._o.y], ...c._o.rows.map(r => [r.n, r.x, r.y])];
  return c._o.series ? [["Date", ...c._o.series.map(s => s.name)], ...[...new Set(c._o.series.flatMap(s => s.points.map(q => q[0])))].sort().map(d => [d.replace("T", " ").slice(0, 16), ...c._o.series.map(s => s.points.find(q => q[0] === d)?.[1] ?? null)])] : c._o.k ? [["Symbol", "Name", "Sector", "Market value, crore", "1 day %", "1 week %", "1 month %", "1 year %"], ...c._o.rows.map(r => [r.symbol, r.name, r.sector, r.mcap, r.d1, r.w1, r.m1, r.y1])] : [["", ...(c._o.names || [c._o.x, c._o.y])], ...c._o.rows];
}
document.addEventListener("click", async e => {
  const o = e.target.closest("[data-open]"); if (o) return openPan(o.closest(".board"), o.dataset.open);
  const ev = e.target.closest("[data-every]"); if (ev) return every(ev.closest(".board"), ev.dataset.every === "1"); if (e.target.closest("[data-reset]")) return resetBoard();
  const al = e.target.closest(".pan>.all");
  if (al) { const p = al.parentElement, q = p.parentElement; p._all = !p._all; p.classList.toggle("whole", p._all); al.textContent = p._all ? "Show less" : "Show all"; q._k = ""; fit(q); if (!p._all) p.scrollIntoView({block: "nearest"}); return; }
  const b = e.target.closest(".pt [data-a]"); if (!b) return; const p = b.closest(".pn,.pan"), a = b.dataset.a;
  if (a === "min") { if (p.classList.contains("max")) setMax(p, false); setMin(p, !p.classList.contains("min")); }
  if (a === "max") { if (p.classList.contains("min")) setMin(p, false); setMax(p, !p.classList.contains("max")); }
  if (a === "tab") {                         // the chart, or the same figures as a table
    const on = !p.classList.contains("tabbed"), cv = $$(".cv", p).filter(c => c._o); p.classList.toggle("tabbed", on); p.querySelector(".tabv")?.remove(); b.setAttribute("aria-pressed", on); b.dataset.tip = on ? "Show the chart" : "Show as a table"; b.setAttribute("aria-label", on ? "Show the chart" : "Show the figures as a table"); b.innerHTML = use(on ? "chart" : "table");
    if (on && cv.length) { const d = document.createElement("div"); d.className = "tabv"; d.tabIndex = 0; d.innerHTML = cv.map(c => { const R = behind(c), n = v => typeof v === "number" ? num(v, Number.isInteger(v) ? 0 : 2) : esc(v ?? "–"); return `<table class="t d"><thead><tr>${R[0].map((h, i) => `<th${i ? ' class="num"' : ""}>${esc(h)}</th>`).join("")}</tr></thead><tbody>${(c._o.series ? R.slice(1).reverse() : R.slice(1)).slice(0, 400).map(r => `<tr>${r.map((v, i) => `<td${i ? ' class="num"' : ""}>${n(v)}</td>`).join("")}</tr>`).join("")}</tbody></table>`; }).join(""); p.append(d); }
  }
  if (a === "xls") { const n = title(p); saveBook(`${n.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "panel"}.xlsx`, [{name: n, rows: grab(p)}]); }
});
document.addEventListener("dblclick", e => { const h = e.target.closest(".ph,.pn>.hd"); if (h && !e.target.closest("button,a,select,input,label")) { const p = h.parentElement; getSelection()?.removeAllRanges(); setMax(p, !p.classList.contains("max")); } });
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && document.querySelector(".max") && !document.querySelector("dialog[open]")) { e.preventDefault(); return setMax(null, false); }
  const g = e.target.closest?.(".grip"), d = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key]; if (!g || !d) return; e.preventDefault();
  const p = g.closest(".pan"), b = p.parentElement;
  if (e.shiftKey) { size(p, clampW(+p.dataset.w + d[0]), clampH(+p.dataset.h + d[1])); return keepSize(p); }
  const l = pans(b).filter(q => !q.classList.contains("min")), t = l[l.indexOf(p) + (d[0] || d[1])]; if (t) { d[0] + d[1] > 0 ? t.after(p) : t.before(p); keepOrder(b); g.focus(); }
});
const clampW = w => Math.max(3, Math.min(12, w)), clampH = h => Math.max(4, Math.min(24, h));
document.addEventListener("pointerdown", e => {
  const rz = e.target.closest(".rz"), gr = e.target.closest(".grip") || e.pointerType === "mouse" && e.target.closest(".ph"); if (!rz && !gr || e.button || document.body.classList.contains("maxed")) return;
  if (!e.target.closest(".grip") && e.target.closest("button,a,select,input,label")) return;
  const p = e.target.closest(".pan"), b = p?.parentElement; if (!b?.classList.contains("board")) return; const x0 = e.clientX, y0 = e.clientY, r0 = p.getBoundingClientRect(), cw = (b.clientWidth + 12) / 12; let on = false, last = null; e.preventDefault();
  const move = m => {
    if (!on && Math.hypot(m.clientX - x0, m.clientY - y0) < 6) return; if (!on) { on = true; p.classList.add(rz ? "sizing" : "moving"); document.body.classList.add("grabbing"); }
    if (rz) { p.style.gridColumn = p.style.gridRow = ""; return size(p, clampW(Math.round((r0.width + 12 + m.clientX - x0) / cw)), clampH(Math.round((r0.height + 12 + m.clientY - y0) / 48))); }
    const t = document.elementsFromPoint(m.clientX, m.clientY).map(q => q.closest(".pan")).find(q => q && q !== p && q.parentElement === b); if (!t) { last = null; return; } if (t === last) return; last = t;
    p.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING ? t.after(p) : t.before(p);
  };
  const end = () => { removeEventListener("pointermove", move); p.classList.remove("moving", "sizing"); document.body.classList.remove("grabbing"); if (on) rz ? keepSize(p) : keepOrder(b); };
  addEventListener("pointermove", move); addEventListener("pointerup", end, {once: true}); addEventListener("pointercancel", end, {once: true});
});
addEventListener("DOMContentLoaded", () => {
  const scan = r => { r.matches?.(".page section") && dress(r); $$(".page section", r).forEach(dress); $$(".board", r).concat(r.matches?.(".board") ? [r] : []).forEach(b => b._b || (b._b = 1, board(b))); if (r.matches?.(".pan") && !r._d && r.parentElement?._b) late(r); };
  scan(document.body); new MutationObserver(l => { for (const m of l) for (const n of m.addedNodes) if (n.nodeType === 1) scan(n); }).observe(document.querySelector("main"), {childList: true, subtree: true});
  addEventListener("hashchange", () => setMax(null, false));
});

/* ---------- x-line, x-cols, x-dots, x-heat: give the element data, it draws itself and redraws when its size changes ---------- */
document.addEventListener("alpine:init", () => {
  const put = (name, draw, live) => Alpine.directive(name, (el, {expression}, {evaluateLater, effect, cleanup}) => {
    const ev = evaluateLater(expression); let me = null, was = ""; el.classList.add("cv");
    const go = () => { if (!el._o || !el.isConnected) return; const k = el.clientWidth + "x" + (el._o.h || el.clientHeight); if (k === was) return; was = k; if (me) bus.delete(me); me = draw(el, el._o); if (live && me) bus.add(me); };
    const ro = new ResizeObserver(() => requestAnimationFrame(go)); ro.observe(el);
    effect(() => ev(o => { el._o = o ? Alpine.raw(o) : null; was = ""; if (o) requestAnimationFrame(go); else el.innerHTML = ""; })); cleanup(() => { ro.disconnect(); if (me) bus.delete(me); });
  });
  put("line", line, true); put("cols", cols); put("dots", dots); put("heat", heat);
});

/* ---------- exchanges: ordinary local hours, turned into India time ---------- */
const EX = [["NSE, Mumbai", "Asia/Kolkata", [[9.25, 15.5]]], ["Tokyo", "Asia/Tokyo", [[9, 11.5], [12.5, 15.5]]], ["Sydney", "Australia/Sydney", [[10, 16]]], ["Seoul", "Asia/Seoul", [[9, 15.5]]], ["Shanghai", "Asia/Shanghai", [[9.5, 11.5], [13, 15]]], ["Hong Kong", "Asia/Hong_Kong", [[9.5, 12], [13, 16]]], ["Frankfurt", "Europe/Berlin", [[9, 17.5]]], ["London", "Europe/London", [[8, 16.5]]], ["New York", "America/New_York", [[9.5, 16]]]];
const offset = (tz, t) => { const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", weekday: "short"}).formatToParts(t).map(q => [q.type, q.value])); return {h: +p.hour + p.minute / 60, wd: p.weekday, off: (Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - Math.floor(t / 6e4) * 6e4) / 36e5}; };

const START = ["m:NIFTY50", "m:NIFTYBANK", "m:INDIAVIX", "m:USDINR", "m:BRENT_FUT", "m:GOLD_FUT", "m:US10Y_YIELD", "m:SP500", "m:NASDAQ", "m:NIKKEI", "m:HANGSENG", "m:BTC"];
const J = getJson;

window.termPart = get => ({
  cross: cross.on, rail: ls.get("rail", true), mine: ls.get("board", START), bd: [], bde: "", bdn: 0,
  ix: {key: ls.get("ix", "m:NIFTY50"), span: "1m"}, ixd: null, ixe: "", ixn: 0, ht: null, hk: "d1", hte: "", pu: null, pue: "", mvk: "d1",
  wd: null, wde: "", tick: Date.now(), addq: "", adds: [], addb: false, addn: 0,
  mk: null, mkn: 0, mq: "", wf: "Business", wq: "", wmax: 40, cm: null, cme: "", cot: "sectors", win: "1y", bare: false, pr: null, pre: "", prv: "lines", prn: 0, mch: null, msp: "1y", che: "", chn: 0, wr: null, wre: "", tk: null, recent: ls.get("words", []),
  xf: null, xs: 0, xc: {}, xe: "", xbusy: false, xpick: {markets: true, stocks: true, sectors: true, flows: true, board: true, book: true, watch: true}, xser: null, xsn: "", drop: false,
  num, spark(l, prev, w = 84, h = 26) { if (!l || l.length < 2) return ""; const lo = Math.min(...l, prev ?? Infinity), hi = Math.max(...l, prev ?? -Infinity), y = v => 2 + (hi - v) / (hi - lo || 1) * (h - 4), up = l.at(-1) >= (prev ?? l[0]); return `<svg class="sp ${up ? "u" : "d"}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${prev == null ? "" : `<path class="b" d="M0 ${y(prev).toFixed(1)}H${w}"/>`}<path d="${l.map((v, i) => `${i ? "L" : "M"}${(i / (l.length - 1) * w).toFixed(1)} ${y(v).toFixed(1)}`).join("")}"/></svg>`; },
  chg: r => r.chg == null ? "–" : r.pts ? `${sign(r.chg)}${Math.abs(r.chg).toFixed(1)} bp` : `${sign(r.chg)}${Math.abs(r.chg).toFixed(2)}%`,
  tone: v => v > 0 ? "pos" : v < 0 ? "neg" : "mut", stp: step,
  setCross() { cross.on = this.cross = !this.cross; ls.set("cross", this.cross); if (!cross.on) bus.forEach(c => c.show(null)); this.say(this.cross ? "Crosshair on. It follows your cursor across every chart." : "Crosshair off."); },
  setRail() { this.rail = !this.rail; ls.set("rail", this.rail); },
  at(t) { return !t ? "" : t.length <= 10 ? day(t, false) : t.slice(0, 10) === new Date(this.tick + 198e5).toISOString().slice(0, 10) ? hm(t) : `${day(t, false)}, ${hm(t)}`; },

  // ---------- today's board ----------
  startTerm() { this.loadStrip(); setInterval(() => { this.tick = Date.now(); if (document.hidden) return; this.loadStrip(); if (this.tab === "today") { this.loadIx(); this.loadPulse(); } if (this.tab === "markets") { this.loadWorld(); if (this.msp === "1d" && this.mk?.main) this.loadMch(); } }, 60000); },
  async loadStrip() { const n = ++this.bdn; if (!this.mine.length) { this.bd = []; return; } try { const r = await get("board", {keys: this.mine.join("|")}); if (n === this.bdn) { this.bd = r.rows; this.bde = ""; } } catch (e) { this.bde = e.message; } },
  async loadIx() { const n = ++this.ixn; try { const r = await get("chart", {keys: this.ix.key, span: this.ix.span}); if (n === this.ixn) { this.ixd = r; this.ixe = ""; } } catch (e) { if (n === this.ixn) this.ixe = e.message; } },
  setIx(o) { Object.assign(this.ix, o); ls.set("ix", this.ix.key); this.ixd = null; this.loadIx(); },
  async loadHeat() { this.hte = ""; try { this.ht = await get("heat"); } catch (e) { this.hte = e.message; } },
  async loadPulse() { try { this.pu = await get("pulse"); this.pue = ""; } catch (e) { this.pue = e.message; } },
  ln(r, more = {}) { return r?.series?.length ? {series: r.series.map(s => ({name: s.name, points: s.points})), base: r.series.length === 1 ? r.series[0].prev : null, ...more} : null; },
  get movers() { const k = this.mvk, l = (this.ht?.rows || []).filter(r => r[k] != null).sort((a, b) => b[k] - a[k]); return {up: l.slice(0, 7), down: l.slice(-7).reverse()}; },
  get mvmax() { const m = this.movers; return Math.max(1, ...[...m.up, ...m.down].map(r => Math.abs(r[this.mvk]))); },
  get secs() { return (this.pu?.sectors || []).filter(s => !s.size && s[this.hk] != null).sort((a, b) => b[this.hk] - a[this.hk]); },
  hmax: {d1: 3, w1: 6, m1: 12, y1: 50}, hname: {d1: "1 day", w1: "1 week", m1: "1 month", y1: "1 year"},
  secGo(e) { const s = e.target.closest("[data-sec]"); if (s) { this.kq = ""; this.wq = ""; this.mkGo(s.dataset.sec); } },

  // ---------- markets ----------
  async loadWorld() { try { this.wd = await get("world"); this.wde = ""; } catch (e) { this.wde = e.message; } },
  get sess() {                               // where each exchange is in its day, on a 24-hour India clock
    const t = this.tick, ist = offset("Asia/Kolkata", t);
    return {now: ist.h / 24 * 100, rows: EX.map(([n, tz, hrs]) => { const o = offset(tz, t), d = ist.off - o.off, open = !["Sat", "Sun"].includes(o.wd) && hrs.some(h => o.h >= h[0] && o.h < h[1]), next = hrs.map(h => h[0]).find(h => h > o.h); const bars = hrs.flatMap(([a, b]) => { a = (a + d + 24) % 24; b = (b + d + 24) % 24; return b > a ? [[a, b]] : [[a, 24], [0, b]]; }); const f = h => { h = (h + d + 24) % 24; return `${Math.floor(h)}:${String(Math.round(h % 1 * 60)).padStart(2, "0")}`; }; return {n, open, bars: bars.map(([a, b]) => [a / 24 * 100, (b - a) / 24 * 100]), text: open ? `Open until ${f(hrs.at(-1)[1])}` : next !== undefined && !["Sat", "Sun"].includes(o.wd) ? `Opens ${f(next)}` : `Next ${f(hrs[0][0])}`}; })};
  },
  keepMine() { ls.set("board", this.mine); this.loadStrip(); },
  pin(k, name) { if (this.mine.includes(k)) return this.unpin(k); if (this.mine.length >= 24) return this.say("Twenty-four at most. Remove one first."); this.mine.push(k); this.keepMine(); this.say(`${name || "It"} is on your board and in the strip at the top.`); },
  unpin(k) { this.mine = this.mine.filter(x => x !== k); this.bd = this.bd.filter(r => r.key !== k); this.keepMine(); },
  shift(k, d) { const i = this.mine.indexOf(k), j = i + d; if (j < 0 || j >= this.mine.length) return; const m = [...this.mine]; [m[i], m[j]] = [m[j], m[i]]; this.mine = m; this.bd = m.map(q => this.bd.find(r => r.key === q)).filter(Boolean); ls.set("board", m); },
  async suggest() { const q = this.addq.trim(), n = ++this.addn; if (q.length < 2) { this.adds = []; return; } this.addb = true; const [a, b] = await Promise.all([get("find", {q}).catch(() => ({hits: []})), get("lookup", {q}).catch(() => ({rows: []}))]); if (n === this.addn) { const h = new Set(); this.adds = [...a.hits, ...b.rows].filter(r => !h.has(r.key) && h.add(r.key)).slice(0, 14); this.addb = false; } },
  mkGo(w) { w = String(w).trim(); if (w) this.to("markets", w); },
  async loadMk() {
    const w = this.arg, n = ++this.mkn; this.mq = w && !/^[mxsy]:/.test(w) ? w : ""; this.cm = this.pr = this.mch = this.wr = this.tk = null; this.cme = this.pre = this.che = this.wre = ""; this.wf = "Business"; this.wq = ""; this.wmax = 40; this.mk = null;
    if (!w) { this.loadWorld(); return; }
    let key = null, name = w;
    try {
      if (/^[mxsy]:/.test(w)) { const r = await get("board", {keys: w}); if (n !== this.mkn) return; if (!r.rows[0]) { this.mk = {q: w, fail: "No price for this one. Try its name instead."}; return; } key = w; name = r.rows[0].name; this.mk = {q: w, word: name, main: r.rows[0], hits: [], driver: null}; const f = await get("find", {q: name}); if (n !== this.mkn) return; this.mk.driver = f.driver; this.mk.hits = f.hits; }
      else { const f = await get("find", {q: w}); if (n !== this.mkn) return; key = f.main?.key; this.mk = {q: w, word: w, main: null, hits: f.hits, driver: f.driver}; if (key) get("board", {keys: key}).then(r => { if (n === this.mkn) this.mk.main = r.rows[0]; }); this.recent = [w, ...this.recent.filter(x => x.toLowerCase() !== w.toLowerCase())].slice(0, 8); ls.set("words", this.recent); }
    } catch (e) { if (n === this.mkn) this.mk = {q: w, fail: e.message}; return; }
    this.mkey = key; const word = this.mk.word;
    get("wire", {q: word}).then(r => { if (n === this.mkn) this.wr = r; if (r.late) setTimeout(() => n === this.mkn && get("wire", {q: word}).then(r => { if (n === this.mkn) this.wr = r; }), 5000); }).catch(e => { if (n === this.mkn) this.wre = e.message; });
    get("talk", {q: word}).then(r => { if (n === this.mkn) this.tk = r; }).catch(e => { if (n === this.mkn) this.tk = {found: false, error: e.message}; });
    if (key) { this.loadMch(); this.loadCo(); }
  },
  mkey: null,
  async loadMch() { const n = ++this.chn, k = this.mkey; try { const r = await get("chart", {keys: k, span: this.msp}); if (n === this.chn && k === this.mkey) { this.mch = r; this.che = r.series.length ? "" : "No prices for this period."; } } catch (e) { if (n === this.chn) this.che = e.message; } },
  async loadCo() {
    const k = this.mkey, w = this.win, net = this.bare, n = this.mkn; this.cm = null; this.cme = "";
    try { const r = await get("comove", {key: k, win: w, net: net ? 1 : 0}); if (n !== this.mkn || w !== this.win || net !== this.bare) return; if (!r.found) { this.cme = r.error; return; } this.cm = r; if (!this.pr) { const best = [...r.sectors, ...r.world].sort((a, b) => Math.abs(b.r) - Math.abs(a.r))[0]; best && this.loadPair(best.key); } } catch (e) { if (n === this.mkn) this.cme = e.message; }
  },
  async loadPair(b) { const n = ++this.prn, a = this.mkey; this.pre = ""; try { const r = await get("pair", {a, b, span: this.win === "2y" ? "3y" : "1y"}); if (n !== this.prn || a !== this.mkey) return; r.found ? this.pr = r : (this.pr = null, this.pre = r.error); } catch (e) { if (n === this.prn) this.pre = e.message; } },
  get cols2() { const l = this.cm?.[this.cot] || [], k = this.cot === "stocks" ? 14 : 12; return [["Moves with it", l.filter(r => r.r > 0).slice(0, k)], ["Moves against it", l.filter(r => r.r < 0).slice(-k).reverse()]]; },
  cbar(r) { const c = this.cm, x = v => 50 + v * 50; return `<u style="left:${x(-c.one)}%;width:${c.one * 100}%"></u><i style="left:${Math.min(50, x(r.r))}%;width:${Math.abs(r.r) * 50}%;background:var(--${r.r < 0 ? "s2" : "s1"});opacity:${Math.abs(r.r) >= c.many && r.held ? 1 : .42}"></i>`; },
  get wires() { const s = this.wq.trim().toLowerCase(); return (this.wr?.rows || []).filter(r => (!this.wf || (this.wf === "Business" ? r.biz : this.wf === "Filing" ? ["Filing", "Regulator"].includes(r.from) : this.wf === "India" ? r.from === "Indian press" || r.from === "Publisher feed" : r.from === "World press")) && (!s || `${r.headline} ${r.source}`.toLowerCase().includes(s))); },
  who(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } },
  hue2: s => { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return `background:hsl(${h} 38% 38%)`; },

  // ---------- Excel ----------
  live: n => `${location.origin}/api/sheet/${n}.csv`,
  async copyText(t) { try { await navigator.clipboard.writeText(t); this.say("Copied. Paste it into Excel."); } catch { this.say("The browser blocked copying. Select the address and copy it."); } },
  async fetchSheet(n, p) { const r = await fetch(`/api/sheet/${n}.csv${p ? "?" + new URLSearchParams(p) : ""}`); if (!r.ok) throw Error((await r.json().catch(() => ({}))).error || "One sheet did not load."); return readCsv(await r.text()); },
  async makeBook() {
    const p = this.xpick, out = []; this.xbusy = true;
    try {
      const want = [["markets", "World markets"], ["stocks", "Nifty 500"], ["sectors", "Sector indices"], ["flows", "Fund flows"]].filter(s => p[s[0]]); const got = await Promise.all(want.map(s => this.fetchSheet(s[0]))); want.forEach((s, i) => out.push({name: s[1], rows: got[i]}));
      if (p.board && this.bd.length) out.unshift({name: "My board", rows: [["Name", "Kind", "Last", "Change % (yields: bp)", "Time (IST)"], ...this.bd.map(r => [r.name, r.group, r.last, r.chg, r.at.replace("T", " ").slice(0, 16)])]});
      if (p.book && this.pf?.rows) out.push({name: "Portfolio " + this.bn, rows: [["Symbol", "Name", "Weight %", "ISIN"], ...this.pf.rows.map(r => [r.symbol, r.name, r.w, r.isin])]});
      if (p.watch && this.d) out.push({name: "Watch and avoid", rows: [["List", "Symbol", "Name", "Why"], ...this.d.cards.map(c => [c.badge, c.symbol, c.name, c.thesis]), ...this.d.avoid.map(a => ["Avoid", a.symbol || "", a.name, a.label])]});
      if (!out.length) return this.say("Tick at least one sheet."); await saveBook(`market-desk_${this.d?.day || new Date().toISOString().slice(0, 10)}.xlsx`, out); this.say(`Saved with ${out.length} sheet${out.length > 1 ? "s" : ""}.`);
    } catch (e) { this.say(e.message); } finally { this.xbusy = false; }
  },
  async makeWord() { const k = this.mkey, w = this.mk.word, out = []; this.xbusy = true; try { if (this.wr) out.push({name: "Articles", rows: await this.fetchSheet("news", {q: w})}); if (k) { out.push({name: "Moves together", rows: await this.fetchSheet("together", {key: k})}, {name: "Price history", rows: await this.fetchSheet("history", {key: k})}); } if (this.tk?.found) out.push({name: "Who mentions it", rows: [["Symbol", "Company", "Pages", "Newest"], ...this.tk.top.map(r => [r.symbol, r.name, r.pages, r.last])]}); await saveBook(`${w.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "market"}.xlsx`, out); } catch (e) { this.say(e.message); } finally { this.xbusy = false; } },
  async readFile(f) {
    this.xe = ""; this.xf = null; this.xser = null; this.drop = false; if (!f) return; if (f.size > 2e7) { this.xe = "Files up to 20 MB, please."; return; }
    try { const sheets = /\.(csv|tsv|txt)$/i.test(f.name) ? [{name: f.name, rows: readCsv(await f.text())}] : /\.xlsx$|\.xlsm$/i.test(f.name) ? await readXlsx(await f.arrayBuffer()) : null; if (!sheets) throw Error("Use an .xlsx or .csv file. An older .xls file must be saved as .xlsx first."); const ok = sheets.filter(s => s.rows.length > 1); if (!ok.length) throw Error("There are no rows in this file."); this.xf = {name: f.name, sheets: ok}; await this.names(); this.setSheet(0); } catch (e) { this.xe = e.message; }
  },
  setSheet(i) {
    this.xs = +i; this.xser = null; const R = this.xf.sheets[i].rows, h = Math.max(0, R.slice(0, 15).findIndex((r, k) => r.filter(v => v !== "").length > 1 && r.filter(v => typeof v === "string" && v && !asDate(v)).length >= Math.min(2, r.length) && R[k + 1])), head = R[h].map((v, c) => String(v || "Column " + colName(c)).slice(0, 40)), body = R.slice(h + 1), S = body.slice(0, 60), frac = f => head.map((_, c) => S.filter(r => f(r[c] ?? "")).length / S.length);
    const known = new Set(this.list.flatMap(n => [n.symbol, n.isin, n.name.toUpperCase()])), K = frac(v => known.has(String(v).trim().toUpperCase().replace(/\.(NS|BO)$/, ""))), D = frac(v => typeof v === "string" && asDate(v)), N = frac(v => plain(v) != null && v !== ""), named = (re, F, min = .4) => head.findIndex((t, c) => re.test(t) && F[c] >= min), best = F => { const m = Math.max(...F); return m > .3 ? F.indexOf(m) : -1; };
    const id = best(K), date = best(D), w = named(/weight|alloc|% ?(of|port|aum)|^%$/i, N), v = named(/value|amount|invested|market ?val|mkt|worth/i, N), q = named(/qty|quantity|shares|units|holding/i, N), any = head.findIndex((_, c) => c !== id && c !== date && N[c] > .6);
    this.xc = {head, body, id, date, how: w >= 0 ? "weight" : v >= 0 ? "value" : q >= 0 ? "quantity" : "weight", amt: w >= 0 ? w : v >= 0 ? v : q >= 0 ? q : id >= 0 ? any : -1, val: any, kind: id >= 0 ? "stocks" : date >= 0 && any >= 0 ? "series" : ""};
  },
  match(v) { const s = String(v ?? "").trim().toUpperCase().replace(/\.(NS|BO)$/, "").replace(/\s+(LTD\.?|LIMITED)$/, ""); return s && this.list.find(n => n.symbol === s || n.isin === s || n.name.toUpperCase() === s); },
  get xhold() {                              // the holdings we recognise, as weights
    const c = this.xc; if (!c.body || c.id < 0) return {rows: [], bad: [], sum: 0}; const px = new Map((this.ht?.rows || []).map(r => [r.isin, r.last])), m = {}, bad = [];
    for (const r of c.body) { const t = r[c.id]; if (t === "" || t == null || /^(grand )?total|^cash/i.test(t)) continue; const n = this.match(t), a = c.amt >= 0 ? plain(r[c.amt] ?? "") : 1; if (!n) { bad.push(String(t).slice(0, 40)); continue; } if (!(a > 0)) continue; (m[n.isin] ||= {isin: n.isin, symbol: n.symbol, name: n.name, a: 0}).a += c.how === "quantity" ? a * (px.get(n.isin) || 0) : a; }
    const rows = Object.values(m).filter(r => r.a > 0), tot = rows.reduce((s, r) => s + r.a, 0), frac = c.how === "weight" && tot <= 1.5; for (const r of rows) r.w = +(c.how === "weight" ? frac ? r.a * 100 : r.a : r.a / tot * 100).toFixed(2);
    return {rows: rows.sort((a, b) => b.w - a.w), bad, sum: rows.reduce((s, r) => s + r.w, 0)};
  },
  xToBook() { const h = this.xhold; if (!h.rows.length) return; if (h.sum > 100.5) return this.say("These weights add to more than 100%. Choose value or quantity instead."); this.newBook(Object.fromEntries(h.rows.filter(r => r.w > 0).map(r => [r.isin, r.w])), this.xf.name.replace(/\.\w+$/, "").slice(0, 30) || "Imported"); this.to("book"); },
  xToBoard() { const h = this.xhold.rows.slice(0, 24 - this.mine.length); if (!h.length) return this.say("Your board is full. Remove something first."); const add = h.map(r => "s:" + r.isin).filter(k => !this.mine.includes(k)); this.mine.push(...add); this.keepMine(); this.say(`${add.length} added to your board.`); },
  async xToSeries() {
    const c = this.xc, m = {}; for (const r of c.body) { const d = asDate(r[c.date] ?? ""), v = plain(r[c.val] ?? ""); if (d && v != null) m[d] = v; } const D = Object.keys(m).sort().slice(-750); this.xe = "";
    if (D.length < 60) { this.xe = `Only ${D.length} rows have both a date and a number. At least 60 are needed to compare with markets.`; return; }
    this.xsn = c.head[c.val]; this.xser = {line: {series: [{name: this.xsn, points: D.map(d => [d, m[d]])}]}, co: null}; this.xbusy = true;
    try { const r = await get("comove", {series: D.map(d => `${d}:${+m[d].toFixed(4)}`).join(","), win: "1y"}); r.found ? this.xser.co = r : this.xe = r.error; } catch (e) { this.xe = e.message; } finally { this.xbusy = false; }
  },
  get xtop() { const c = this.xser?.co; return c ? [...c.sectors, ...c.world, ...c.stocks].sort((a, b) => Math.abs(b.r) - Math.abs(a.r)).slice(0, 20) : []; },

  openTerm(t, a) {
    if (t === "today") { this.ixd || this.loadIx(); this.ht || this.loadHeat(); this.loadPulse(); }
    if (t === "markets") this.loadMk();
    if (t === "supply") this.openSupply(a);
    if (t === "excel") { this.names(); this.ht || this.loadHeat(); this.bp && !this.pf && this.loadBook(); }
  },
});
window.term = {num, sign, step, workbook, readXlsx, readCsv, asDate, plain, squarify};      // for the page test
}
