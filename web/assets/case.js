/* The pages that argue a case with proof: the six answers opened up, ideas, the timeline against a rival, blind spots, the chart lab, what next, hedging and the Screener shelf.
   They sit in the same boxes as insight.js (x-ins) and use its helpers. Every claim is a full sentence, has its figures drawn beside it and names its source with a link. */
"use strict";
{
const {$, $$, esc, none, num, sg, pc, big, tone, mon, day, by, sum, plur, list, use, link, FILE, sh, srcs, more, seg, chips, tg, pick, box, table, heat, fc, empty, asked, ask, S, put, VIEW, plot, ctag, vtag, own, quote, sorters, typed} = INS;
const {ls} = kit;
const W1 = {1: ["For", "good", "a-up"], 0: ["Mixed", "", "a-mid"], [-1]: ["Against", "bad", "a-down"]};
const mark = v => `<i class="cmk ${v > 0 ? "y" : v < 0 ? "n" : "m"}" aria-hidden="true">${v > 0 ? "▲" : v < 0 ? "▼" : "●"}</i>`;
const cell1 = c => Array.isArray(c) ? link(c[1], esc(c[0])) : esc(c);
const tbl = t => !t ? "" : `${t.cap ? `<h4>${esc(t.cap)}</h4>` : ""}${table(t.h.map((h, i) => `<th${i && t.r.every(r => !/[a-z]{4}/i.test(String([].concat(r[i])[0]))) ? ' class="num"' : ""}>${esc(h)}</th>`).join(""), t.r.map(r => `<tr>${r.map((c, i) => `<td${i && !/[a-z]{4}/i.test(String([].concat(c)[0])) ? ' class="num"' : ""}>${i === 0 && t.i?.[t.r.indexOf(r)] ? sh(t.i[t.r.indexOf(r)], c) : cell1(c)}</td>`).join("")}</tr>`).join(""))}`;
const unit = (x, u, sign) => none(x) ? "–" : u === "%" ? (sign ? sg : num)(x, Math.abs(x) < 10 ? 1 : 0) + "%" : u === "points" ? sg(x, Math.abs(x) < 1 ? 2 : 1) : tk(x);
const tk = x => Math.abs(x) >= 1000 ? big(x) : num(x, x % 1 && Math.abs(x) < 100 ? 1 : 0);          // a figure on an axis: no empty decimals

/* ---------- pictures: pic(c) puts one on the page, pics(el) draws those that need to know their width ---------- */
const PIX = new Map(); let pid = 0;
const fig = (c, body, note = "") => `<figure class="cp cp-${c.t}"><figcaption>${esc(c.h)}</figcaption>${body}${note ? `<p class="cpn">${note}</p>` : ""}</figure>`;
const HTML = {
  rank(c) {
    const v = c.rows.map(r => r[1]), hi = Math.max(0, ...v), lo = Math.min(0, ...v), s = hi - lo || 1, z = -lo / s * 100, two = c.sign;
    return `<ol class="cba${c.t === "pair" ? " duo" : ""}">${c.rows.map(r => { const me = r[0] === c.me || r[2] === "a", w = Math.abs(r[1]) / s * 100; return `<li class="${me ? "me" : ""}"><span class="cn">${r[3] ? sh(r[3], r[0]) : esc(r[0])}</span><span class="ct"><i class="${two || lo < 0 && c.u === "points" ? (r[1] < 0 ? "n" : "p") : ""}" style="left:${(r[1] < 0 ? z - w : z).toFixed(2)}%;width:${Math.max(.6, w).toFixed(2)}%"></i>${lo < 0 ? `<u style="left:${z.toFixed(2)}%"></u>` : ""}</span><b>${unit(r[1], c.u, two)}</b></li>`; }).join("")}</ol>`;
  },
  pair: c => HTML.rank(c),
  bridge(c) {
    let at = c.from; const steps = c.rows.map(([n, d]) => { const a = at; at += d; return [n, d, a, at]; }), all = [0, c.from, c.to, ...steps.flatMap(s => [s[2], s[3]])], lo = Math.min(...all), s = Math.max(...all) - lo || 1, x = v => (v - lo) / s * 100;
    const tot = (n, v) => `<li class="tot"><span class="cn">${n}</span><span class="ct"><i style="left:${x(Math.min(0, v))}%;width:${Math.abs(x(v) - x(0))}%"></i></span><b>₹${num(v)}</b></li>`;
    return `<ol class="cba cbr">${tot("Kept a year before", c.from)}${steps.map(([n, d, a, b]) => `<li><span class="cn">${esc(n)}</span><span class="ct"><i class="${d < 0 ? "n" : "p"}" style="left:${x(Math.min(a, b))}%;width:${Math.max(.8, Math.abs(d) / s * 100)}%"></i></span><b class="${tone(d)}">${d > 0 ? "+" : "−"}₹${num(Math.abs(d))}</b></li>`).join("")}${tot("Kept now", c.to)}</ol>`;
  },
  range(c) {
    const lo = Math.min(0, ...c.rows.map(r => r[1])), hi = Math.max(0, ...c.rows.map(r => r[3])), s = hi - lo || 1, x = v => (v - lo) / s * 100;
    return `<ol class="cba crg">${c.rows.map(([n, a, m, b, ok]) => `<li class="${ok ? "me" : "dimd"}" data-tip="${esc(n)}: ${sg(m, 2)}, and it could be anywhere from ${sg(a, 2)} to ${sg(b, 2)}"><span class="cn">${esc(n)}</span><span class="ct"><i class="${ok ? (m < 0 ? "n" : "p") : ""}" style="left:${x(a)}%;width:${x(b) - x(a)}%"></i><em class="${ok ? (m < 0 ? "n" : "p") : ""}" style="left:${x(m)}%"></em><u style="left:${x(0)}%"></u></span><b>${sg(m, 2)}${c.u || ""}</b></li>`).join("")}</ol><p class="cpn">The bar is the range the true figure could lie in. Grey ones cross zero, so no link is proven.</p>`;
  },
  topics(c) {
    const m = Math.max(1, ...c.rows.flatMap(r => r[1]));
    return `<div class="itw" tabindex="0" role="region" aria-label="${esc(c.h)}"><table class="ctp"><thead><tr><th></th>${c.x.map(x => `<th>${esc(x.replace(" 20", " "))}</th>`).join("")}</tr></thead><tbody>${c.rows.map(([n, v]) => `<tr><th scope="row">${esc(n)}</th>${v.map(x => `<td style="background:color-mix(in srgb,var(--k1) ${x ? Math.round(8 + 50 * x / m) : 0}%,transparent)">${x || ""}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  },
  outlook: c => table(`<th></th>${c.x.map((x, i) => `<th class="num">${esc(x)}${i ? "<small> forecast</small>" : ""}</th>`).join("")}<th class="num">2026 to 2028</th>`, c.rows.map(([n, u, ...v]) => { const g = v[1] && v[3] ? 100 * (v[3] / v[1] - 1) : null; return `<tr><td>${esc(n)}<span class="s2">${esc(u)}</span></td>${v.map(x => `<td class="num">${big(x)}</td>`).join("")}<td class="num">${pc(g, 0)}</td></tr>`; }).join("")),
};
const nice = (a, b, k = 4) => { const s = (b - a) / k || 1, p = 10 ** Math.floor(Math.log10(s)), st = [1, 2, 2.5, 5, 10].map(m => m * p).find(m => m >= s) || s, r = []; for (let v = Math.ceil(a / st) * st; v <= b + 1e-9; v += st) r.push(+v.toPrecision(12)); return r; };
const svg = (W, H, s, h) => `<svg width="${W}" height="${H}" role="img" aria-label="${esc(h)}">${s}</svg>`;
const DRAW = {
  bars(c, W) {
    const all = c.s.flatMap(s => s.v).filter(v => !none(v)), H = 214, R = 46, T = 18, B = Math.min(...all) < 0 ? 42 : 26, n = c.x.length, k = c.s.length, hi = Math.min(c.cap || 1e12, Math.max(0, ...all)), lo = Math.min(0, ...all), pw = W - R, y = v => T + (H - T - B) * (hi - v) / (hi - lo || 1), g = pw / n, bw = Math.min(38, g * (k > 1 ? .38 : .62));
    let s = nice(lo, hi).map(t => `<line class="gl" x1="0" x2="${pw}" y1="${y(t)}" y2="${y(t)}"/><text x="${pw + 7}" y="${y(t) + 4}">${tk(t)}</text>`).join("");
    c.x.forEach((x, i) => { c.s.forEach((q, j) => { const v = q.v[i]; if (none(v)) return; const V = Math.min(v, hi), X = g * (i + .5) + (j - k / 2) * bw + (k > 1 ? 1 : 0), a = y(Math.max(V, 0)), h = Math.max(1, Math.abs(y(V) - y(0))), col = c.sign ? (v < 0 ? "var(--bad)" : "var(--good)") : c.hot === i ? "var(--k2)" : j ? "var(--k2)" : "var(--k1)";
      s += `<g data-tip="${esc(x || "")}${k > 1 ? ", " + esc(q.n) : ""}: ${unit(v, c.u, c.sign)}"><rect x="${X.toFixed(1)}" y="${a.toFixed(1)}" width="${(bw - (k > 1 ? 2 : 0)).toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${col}"/>${(k === 1 && g > 30) || (k > 1 && g > 92) ? `<text class="vl" x="${(X + bw / 2).toFixed(1)}" y="${(v < 0 ? a + h + 12 : a - 5).toFixed(1)}" text-anchor="middle">${v > hi ? "↑" : ""}${c.u === "%" ? num(v, Math.abs(v) < 10 && v % 1 ? 1 : 0) : c.u === "points" ? sg(v, 1) : num(v, Math.abs(v) < 100 && v % 1 ? 1 : 0)}</text>` : ""}</g>`; });
      if (x && (g > 44 || (n - 1 - i) % Math.ceil(52 / g) === 0)) s += `<text x="${(g * (i + .5)).toFixed(1)}" y="${H - 7}" text-anchor="middle">${esc(g < 62 && k === 1 ? x.replace(/ 20(\d\d)$/, " $1") : x)}</text>`; });
    if (lo < 0) s += `<line class="zl" x1="0" x2="${pw}" y1="${y(0)}" y2="${y(0)}"/>`;
    return (k > 1 ? `<p class="clg">${c.s.map((q, j) => `<span><i style="background:var(--k${j + 1})"></i>${esc(q.n)}</span>`).join("")}</p>` : "") + svg(W, H, s, c.h);
  },
  groups: (c, W) => DRAW.bars({...c, u: "%"}, W),
  hist(c, W) {
    const H = 200, T = 30, B = 40, n = c.x.length, g = W / n, hi = Math.max(...c.v), y = v => T + (H - T - B) * (1 - v / hi), m = c.mark?.[0];
    let s = c.x.map((x, i) => `<g data-tip="${esc(x)} a year: ${plur(c.v[i], "company").replace("companys", "companies")}"><rect x="${(g * i + 1).toFixed(1)}" y="${y(c.v[i]).toFixed(1)}" width="${(g - 2).toFixed(1)}" height="${(H - B - y(c.v[i])).toFixed(1)}" rx="2" fill="${m != null && i >= Math.floor(m) ? "var(--k2)" : "var(--k1)"}"/>${g > 24 ? `<text class="vl" x="${(g * (i + .5)).toFixed(1)}" y="${(y(c.v[i]) - 4).toFixed(1)}" text-anchor="middle">${c.v[i]}</text>` : ""}</g>${i % Math.ceil(46 / g) === 0 ? `<text x="${(g * i).toFixed(1)}" y="${H - B + 15}" text-anchor="${i ? "middle" : "start"}">${esc(x.split(" to ")[0])}%</text>` : ""}`).join("");
    if (m != null) { const X = Math.min(W - 2, g * m), e = X > W * .62; s += `<line x1="${X}" x2="${X}" y1="${T - 12}" y2="${H - B}" stroke="var(--ink)" stroke-width="2"/><text class="vl" x="${X + (e ? -6 : 6)}" y="${T - 14}" text-anchor="${e ? "end" : "start"}">${esc(c.mark[1])}</text>`; }
    return svg(W, H, s + `<text x="0" y="${H - 6}">Growth a year over ten years. Height = how many companies managed it.</text>`, c.h);
  },
  dots(c, W) {
    const P = c.rows.filter(r => !none(r[1]) && !none(r[2])), H = 280, L = 40, R = 14, T = 22, B = 40, q = (a, f) => { const s = [...a].sort((x, y) => x - y); return s[Math.floor((s.length - 1) * f)]; }, me = P.find(r => r[3]);
    const rg = (i) => { const v = P.map(r => r[i]); let a = Math.min(q(v, .03), me?.[i] ?? 1e9, 0), b = Math.max(q(v, .96), me?.[i] ?? -1e9); const p = (b - a) * .07; return [a - (a < 0 ? p : 0), b + p]; }, [x0, x1] = rg(1), [y0, y1] = rg(2), cl = (v, a, b) => Math.max(a, Math.min(b, v)), X = v => L + (W - L - R) * (cl(v, x0, x1) - x0) / (x1 - x0), Y = v => T + (H - T - B) * (1 - (cl(v, y0, y1) - y0) / (y1 - y0));
    let s = nice(y0, y1).map(t => `<line class="gl" x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${L - 6}" y="${Y(t) + 4}" text-anchor="end">${tk(t)}</text>`).join("") + nice(x0, x1, 5).map(t => `<text x="${X(t)}" y="${H - B + 16}" text-anchor="middle">${tk(t)}</text>`).join("");
    const box1 = [], fits = (x, y, w) => { const b = [x, y - 11, x + w, y + 3]; if (b[0] < L || b[2] > W || b[1] < 0 || box1.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1])) return false; box1.push(b); return true; };
    for (const r of P) box1.push([X(r[1]) - 5, Y(r[2]) - 5, X(r[1]) + 5, Y(r[2]) + 5]);
    const far = r => Math.hypot((X(r[1]) - W / 2) / W, (Y(r[2]) - H / 2) / H);
    for (const r of [...P].sort((a, b) => (b[3] || 0) - (a[3] || 0) || far(b) - far(a))) {
      const x = X(r[1]), y = Y(r[2]), m = r[3], w = r[0].length * 6.4; s += `<a href="${r[4] ? FILE(r[4]) : "#"}" data-tip="${esc(r[0])}: ${num(r[1], 0)} across, ${num(r[2])} up"><circle cx="${x}" cy="${y}" r="${m ? 8 : 5}" fill="${m ? "var(--k2)" : "var(--k1)"}" fill-opacity="${m ? 1 : .5}" stroke="var(--bg)" stroke-width="1.5"/></a>`;
      if (m || box1.length < P.length + (W > 480 ? 13 : 6)) { const at = [[x + 9, y + 4], [x - 9 - w, y + 4], [x - w / 2, y - 10], [x - w / 2, y + 18]].find(([a, b]) => fits(a, b, w)); if (at) s += `<text x="${at[0]}" y="${at[1]}" class="${m ? "vl" : ""}">${esc(r[0])}</text>`; }
    }
    return svg(W, H, s + `<text x="${W - R}" y="${H - 6}" text-anchor="end">${esc(c.xl)} →</text><text x="0" y="12">↑ ${esc(c.yl)}</text>`, c.h);
  },
  profile(c, W) {
    const H = 270, T = 12, B = 24, sp = Math.min(170, W * .3), pw = W - sp - 50, n = c.c.length, lo = c.bins[0][0], hi = c.bins.at(-1)[0] + c.w, y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo)), x = i => pw * i / (n - 1), now = c.c.at(-1), m = Math.max(...c.bins.map(b => b[1]));
    let s = nice(lo, hi).map(t => `<line class="gl" x1="0" x2="${W - 50}" y1="${y(t)}" y2="${y(t)}"/><text x="${W - 44}" y="${y(t) + 4}">${big(t)}</text>`).join("");
    s += `<path d="M${c.c.map((v, i) => x(i).toFixed(1) + " " + y(v).toFixed(1)).join("L")}" fill="none" stroke="var(--k1)" stroke-width="2"/>`;
    for (const [p, v] of c.bins) if (v > 0) { const a = y(p + c.w), h = Math.max(1, y(p) - a - 1.5), mid = p + c.w / 2; s += `<g data-tip="₹${big(p)} to ₹${big(p + c.w)}: ${num(v)}% of the year's shares changed hands here"><rect x="${pw + 8}" y="${a.toFixed(1)}" width="${(v / m * (sp - 16)).toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="var(--${mid > now ? "bad" : "good"})" fill-opacity=".62"/></g>`; }
    s += `<line x1="0" x2="${W - 50}" y1="${y(now)}" y2="${y(now)}" stroke="var(--ink)" stroke-width="1.5"/><text class="vl" x="2" y="${y(now) - 5}">Today ₹${big(now)}</text><line x1="0" x2="${W - 50}" y1="${y(c.avg)}" y2="${y(c.avg)}" stroke="var(--dim)" stroke-width="1.5" stroke-dasharray="5 4"/><text x="2" y="${y(c.avg) + 14}">Average paid ₹${big(c.avg)}</text>`;
    let last = -99; c.d.forEach((d, i) => { if (i && d.slice(0, 7) !== c.d[i - 1].slice(0, 7) && x(i) - last > 58 && x(i) < pw - 30) { last = x(i); s += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${mon(d).replace(" 20", " ")}</text>`; } });
    return svg(W, H, s, c.h) + `<p class="cpn">Bars on the right show how many of the year's shares traded at each price: green below today's price (those buyers are in profit), red above it.</p>`;
  },
};
const pic = c => { if (!c) return ""; if (HTML[c.t]) return fig(c, HTML[c.t](c)); PIX.set(++pid, c); return fig(c, c.t === "lines" ? `<div class="iread" aria-live="off"></div><div class="cpb" data-pic="${pid}" style="min-height:230px"></div>` : `<div class="cpb" data-pic="${pid}"></div>`); };
function pics(root) {
  for (const b of $$("[data-pic]", root)) {
    const c = PIX.get(+b.dataset.pic); if (!c) continue; PIX.delete(+b.dataset.pic); b.removeAttribute("data-pic");
    if (c.t === "lines") { const one = c.s.length === 1; plot(b, {x: c.x, xt: i => c.x[i].replace(" 20", " "), tick: 1, tw: 58, ends: !one, label: c.h, panes: [{h: 200, fmt: v => tk(v) + (c.u === "%" ? "%" : ""), zero: c.s.some(s => s.v.some(v => v < 0)), lines: c.s.map((s, i) => ({y: s.v, c: `var(--k${i + 1})`, w: i ? 2 : 3.5, name: s.n}))}], read: i => `<b>${esc(c.x[i])}</b>` + c.s.map((s, j) => `<span><i style="background:var(--k${j + 1})"></i>${esc(s.n)} <b>${unit(s.v[i], c.u)}</b></span>`).join("")}); continue; }
    const go = () => { const w = b.clientWidth; if (w > 80 && w !== b.w1) { b.w1 = w; b.innerHTML = DRAW[c.t](c, w); } }; go(); const ro = new ResizeObserver(() => b.isConnected ? go() : ro.disconnect()); ro.observe(b);
  }
}

/* ---------- the six answers, opened ---------- */
const SIXQ = {business: "Is the business getting better?", price: "Is the price fair?", news: "What did the latest news change?", ahead: "Is anything about to help or hurt?", chart: "Who is winning on the chart?", managers: "What are other fund managers doing?"};
const part = (p, open) => `<details class="cq" data-q="${p.id}"${open ? " open" : ""}><summary>${mark(p.v)}<span><b>${esc(p.q)}</b><span class="cql">${esc(p.line)}</span></span></summary><div class="cqb">${p.points?.length ? `<ul class="ibl">${p.points.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}${p.quotes?.length ? `<div class="cqs"><h4>In their own words</h4>${p.quotes.map(q => `<figure class="iq"><blockquote>${esc(q.text)}</blockquote><figcaption>${esc(q.topic)}. ${link(q.url, `Call of ${esc(q.when)}, page ${q.page}`)}</figcaption></figure>`).join("")}</div>` : ""}
  ${p.charts?.length ? `<div class="cps">${p.charts.map(pic).join("")}</div>` : ""}${tbl(p.table)}${srcs(p.src)}<details class="chow"><summary>How this was worked out</summary><p>${esc(p.how)}</p></details></div></details>`;
const lot = z => `<div class="clot" data-lot='${esc(JSON.stringify({p: z.price, c: z.c0, a: z.adv, s: z.sd, y: z.y}))}'><label>I want to trade <span>₹<input type="number" min="0.1" step="0.5" value="${Math.max(1, Math.round(z.rows[2].cr))}" data-in="lot" inputmode="decimal" aria-label="Amount in crore rupees"> crore</span></label><output>${lotSay({p: z.price, c: z.c0, a: z.adv, s: z.sd, y: z.y}, Math.max(1, Math.round(z.rows[2].cr)))}</output></div>`;
function lotSay(z, cr) { if (!(cr > 0)) return "Type an amount."; const cost = z.c + z.y * z.s * Math.sqrt(cr / z.a), d = Math.max(1, Math.ceil(cr / (.1 * z.a) - 1e-9)); return `<b>${Math.round(cr * 1e7 / z.p).toLocaleString("en-IN")} shares.</b> Trading it moves the price against you by about <b>${num(cost, 2)}%</b>, or ₹${num(cr * cost / 100 * 100, 0)} lakh. At a tenth of a usual day's volume it takes <b>${plur(d, "session")}</b>.`; }
// the proofs that lean one way, and any of today's six answers that leans that way without a proof of its own
const sides = (d, r, v) => { const p = d.parts.filter(p => p.v === v); return p.concat((r?.six || []).filter(q => q.v === v && !p.some(x => x.six === q.key)).flatMap(q => { const x = d.parts.find(x => x.six === q.key); return x ? [{id: x.id, line: q.text}] : []; })); };
function evid(d, r, o = {}) {                          // d = the evidence, r = today's reading of the same company
  if (!d?.found) return empty("We do not hold enough on this company to build the case. Its Screener page and filings are linked on its own page.");
  const P = Object.fromEntries(d.heads.map(h => [h[0], d.parts.filter(p => p.six === h[0])])), six = r?.six || [], yes = sides(d, r, 1), no = sides(d, r, -1), z = (P.size || [])[0], first = S("e.open", "");
  const col = (L, h, v) => `<div class="csd ${v > 0 ? "y" : "n"}"><h3>${h}</h3>${L.length ? `<ul>${L.map(p => `<li>${mark(v)}<span>${esc(p.line)} <button type="button" class="link" data-act="see" data-k="${p.id}">See the proof</button></span></li>`).join("")}</ul>` : `<p class="mut">${v > 0 ? "Nothing we hold clearly speaks for it." : "Nothing we hold clearly speaks against it."}</p>`}</div>`;
  return `<div class="cev">${o.top === false ? "" : `<div class="cs2">${col(yes, `What speaks for ${esc(d.name)}`, 1)}${col(no, "What speaks against it", -1)}</div>`}
  ${d.heads.filter(h => h[0] !== "size" && P[h[0]].length).map(([k], i) => { const q = six.find(x => x.key === k); return `<section class="csec"><header><span class="cno">${i + 1}</span><div><h3>${esc(SIXQ[k] || q?.q || k)}</h3>${q ? `<p>${vtag(q.v, q.a)} ${esc(q.text)}</p>` : ""}</div></header>${P[k].map((p, j) => part(p, first ? first === p.id : !i && !j && o.top !== false)).join("")}</section>`; }).join("")}
  ${z ? `<section class="csec"><header><span class="cno">₹</span><div><h3>How much can the market take?</h3><p>${esc(z.line)}</p></div></header>${lot(z.size)}${part({...z, q: "Where that ceiling comes from", line: `NSE's own cost measurement for ${z.size.month}, the usual day's trading and how much the price moves.`}, false)}</section>` : ""}</div>`;
}
const seeIt = (b, B) => { const q = $(`[data-q="${b.dataset.k}"]`, b.closest(".cev")); if (q) { q.open = true; q.scrollIntoView({block: "start", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"}); q.querySelector("summary").focus({preventScroll: true}); } };
const lotIn = a => { const L = a.closest("[data-lot]"); $("output", L).innerHTML = lotSay(JSON.parse(L.dataset.lot), +a.value); };
const evAct = {see: seeIt, lot: lotIn};
const both = (o, i) => Promise.all([ask("f_proof", {f: o.f, isin: i}), ask("f_read", {f: o.f, isin: i}).catch(() => null)]);
VIEW.proof = {
  load: o => both(o, o.a[0]),
  html: ([d, r], o) => d.found ? `${asked(d, o)}${r?.case ? `<div class="ivd ${r.case}"><p class="ivw">${{buy: "Case to buy", wait: "Wait", sell: "Case to sell"}[r.case]}</p><div><p class="lead2">${esc(r.line)}</p><p>Open any line below to see its figures, its charts and the document it comes from.</p></div></div>` : ""}${evid(d, r)}` : evid(d),
  run: el => pics(el), act: evAct,
};
/* the same thing opened under a row of a list */
const fillRow = async (td, o, i) => { td.innerHTML = `<div class="sk" style="height:180px"></div>`; try { const [d, r] = await both(o, i); if (!td.isConnected) return; td.innerHTML = `<p class="itags cfl">${more(`${FILE(i)}/proof`, "Open on its own page")}</p>${evid(d, r)}`; pics(td); sorters(td); } catch (e) { td.innerHTML = `<p class="warnline">This did not load: ${esc(e.message)}.</p>`; } };
window.PROOF = {
  card(b, B, i) { const a = b.closest("article"), x = $(".rcx", a), on = x.hidden, set = (B.six ??= new Set()); if (on) set.add(i); else set.delete(i); x.hidden = !on; a.classList.toggle("wide", on);
    $$("[data-act=six]", a).forEach(q => { q.setAttribute("aria-expanded", on); if (q.classList.contains("link")) q.textContent = on ? "Close the answers" : "Read the six answers"; }); if (on && !x.firstChild) fillRow(x, B.o, i); },
  toggle(b, B) { const i = b.dataset.i, tr = b.closest("tr"); if (!tr) return this.card(b, B, i); const n = tr.nextElementSibling; (B.six ??= new Set()); if (n?.classList.contains("cxr")) { n.remove(); B.six.delete(i); b.setAttribute("aria-expanded", "false"); return; } B.six.add(i); b.setAttribute("aria-expanded", "true"); const x = document.createElement("tr"); x.className = "cxr"; x.innerHTML = `<td colspan="${tr.children.length}"></td>`; tr.after(x); fillRow(x.firstChild, B.o, i); },
  again(el, B) { if (!B.six?.size) return; const L = [...B.six]; B.six.clear(); for (const i of L) { const b = $(`[data-act="six"][data-i="${i}"]`, el); if (b) this.toggle(b, B); } },
  act: evAct,
};

/* ---------- should I go ahead? the case under the trade form ---------- */
VIEW.deal = {
  load: o => both(o, o.a[0]),
  html([d, r], o) {
    if (!d.found) return evid(d);
    const buy = o.a[1] !== "sell", y = sides(d, r, buy ? 1 : -1).length, n = sides(d, r, buy ? -1 : 1).length, s = y - n;
    return `<p class="lead2">${s >= 2 ? `The proof leans towards ${buy ? "buying" : "selling"}: ` : s <= -2 ? `The proof leans against ${buy ? "buying" : "selling"}: ` : "The proof does not settle it: "}${y || "No"} ${y === 1 ? "point supports" : "points support"} ${buy ? "a purchase" : "a sale"} and ${n || "none"} ${n === 1 ? "speaks" : "speak"} against it. The other questions we checked are mixed.${r?.case ? ` Today's reading is ${ctag(r.case)}` : ""}</p>${evid(d, r)}`;
  },
  run: el => pics(el), act: evAct,
};

/* ---------- ideas: claims with their proof ---------- */
const SIDE = {buy: ["More speaks for it than against it", "good"], sell: ["You hold it, and more speaks against it than for it", "bad"], miss: ["The benchmark holds it, you do not, and the proof agrees with you", ""]};
VIEW.claims = {
  load: o => ask("f_claims", {f: o.f}),
  html(d, o) {
    if (!d.found) return empty("Choose a fund to see its ideas."); const sc = S("c.side", ""), W = c => o.w ? [o.w[c.isin]?.[0] || 0, c.b] : [c.w, c.b], L = d.claims.filter(c => !sc || c.side === sc), n = k => d.claims.filter(c => c.side === k).length;
    return `${asked(d, o)}<p class="lead2">We put the same eleven questions to ${d.looked} companies in your category, using their filed accounts, calls, prices and your rivals' portfolios. For ${d.claims.length} of them the answers lean clearly one way. Every line opens its proof.</p>
    ${chips("c.side", [["", "All", d.claims.length], ["sell", "You hold, proof is against", n("sell")], ["buy", "Proof is for", n("buy")], ["miss", "You left out, proof agrees", n("miss")]], sc)}
    <div class="ccl">${L.map(c => { const w = W(c); return `<article class="ccd ${c.side}"><header><h3>${sh(c.isin, c.name)}</h3><span class="mut">${esc(c.seg || "")}</span></header><p class="itags">${tg(SIDE[c.side][0], SIDE[c.side][1])}<span class="mut">You hold ${num(w[0], 2)}%${INS.fw()}, the benchmark ${num(w[1], 2)}%. ${c.held ? `${c.held} of ${d.rivals} rivals hold it.` : "No rival holds it."}</span></p>
      ${(c.side === "buy" ? [["for", 1], ["against", -1]] : [["against", -1], ["for", 1]]).map(([k, v], j) => c[k].length ? `<h4>${j ? "The case the other way" : c.side === "buy" ? "Why" : "What is wrong"}</h4><ul class="clv">${c[k].map(x => `<li>${mark(v)}<span>${esc(x.line)}${x.src ? ` <small>${link(x.src[2], esc(x.src[0]))}</small>` : ""}</span></li>`).join("")}</ul>` : j ? `<p class="mut">We found nothing clear on the other side. That is a reason to look harder, not proof that there is none.</p>` : "").join("")}
      ${c.asks?.[0] ? `<p class="cak"><b>Ask the company:</b> ${esc(c.asks[0][0])}</p>` : ""}
      <p class="cfo"><button type="button" class="act" data-act="opn" data-i="${c.isin}" aria-expanded="false">Open the full proof</button>${c.case ? `<span class="mut">Today's reading: ${ctag(c.case)}</span>` : ""}${c.next ? `<span class="mut">Results on ${esc(/^\d{4}-/.test(c.next) ? day(c.next) : c.next)}</span>` : ""}</p><div class="cop" hidden></div></article>`; }).join("")}</div>
    ${d.aside ? `<p class="mut">${plur(d.aside, "more company").replace("companys", "companies")} met the rule but our daily reading says the opposite, so ${d.aside === 1 ? "it is" : "they are"} left out: ${d.asides.map(x => sh(x[0], x[1])).join(", ")}.</p>` : ""}${srcs(d.src)}`;
  },
  act: {...evAct, async opn(b, B) { const x = $(".cop", b.closest("article")), on = x.hidden; x.hidden = !on; b.setAttribute("aria-expanded", on); b.textContent = on ? "Close the proof" : "Open the full proof"; b.closest("article").classList.toggle("wide", on); if (on && !x.firstChild) await fillRow(x, B.o, b.dataset.i); }},
};
Object.assign(window, {CASEBOOK: {pic, pics, tbl, mark, evid, fillRow, evAct, unit, svg, nice}});
}
