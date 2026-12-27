/* Hedging: the trades our own model found for the fund being looked at (figures from trades.py). The answer first; how the model reads is not on the page.
   VIEW.trades  a list of trades on the left, the one chosen on the right: why, the case against, what would prove it wrong, and how much the market can take. */
"use strict";
{
const {$, esc, none, num, sg, pc, big, tone, day, plur, list, use, link, FILE, sh, srcs, more, seg, tg, box, table, empty, asked, ask, S, VIEW, plot, PLOT} = INS, {pics, pic} = CASEBOOK;
const ACT = {switch: ["Switch", ""], buy: ["Buy", "good"], add: ["Add", "good"], trim: ["Cut", "bad"], sell: ["Sell", "bad"]}, DESK = {business: "Business", price: "Price", news: "News", owners: "Funds", forces: "Outside forces", chart: "Chart"};
const side = x => x.act === "buy" || x.act === "add", cr = v => `₹${num(v, v < 10 ? 1 : 0)} crore`;
const lines = (c, L) => `<ul class="tdw">${L.map(x => `<li><b>${DESK[x.d] || ""}</b><p>${esc(x.t)} ${more(`${FILE(c.isin)}${x.at === "why" ? "" : "/" + x.at.split("/")[0]}`, "See it")}</p></li>`).join("")}</ul>`;
const held = c => c.w > 0 ? `${num(c.w, 2)}% of your fund${INS.fw()}, ${num(c.b, 2)}% of the benchmark` : c.b > 0 ? `You hold none. It is ${num(c.b, 2)}% of the benchmark` : "Neither you nor the benchmark holds it";
const much = c => { const a = c.amount; if (!a) return ""; return `<li>${esc(c.name)}: the market trades ${cr(a.adv)} on a usual day. One order above ${cr(a.cr)} costs more than 0.5% in price${a.days ? `. Your whole holding, ${cr(a.own)}, would take ${plur(a.days, "session")} at a tenth of the usual trading` : ""}.</li>`; };
const half = (c, h) => `<div><h3>${h} ${sh(c.isin, c.name)}</h3><p class="mut">${esc(c.seg)}. ${held(c)}. ₹${num(c.price, c.price < 100 ? 2 : 0)}.</p>${lines(c, c.why)}</div>`;
const against = (c, h) => c.but.length || c.stop.length ? `<div><h3>${h}</h3>${c.stop.length ? `<ul class="ibl">${c.stop.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}${lines(c, c.but)}</div>` : "";
const title = t => t.act === "switch" ? `${esc(t.out.name)} <span class="tda">into</span> ${esc(t.in.name)}` : esc(t.name);
const short = t => t.act === "switch" ? `Sell ${num(t.out.w, 1)}% of the fund (${INS.fwt()}) in one, buy the other` : `${num(t.w, 1)}% of your fund (${INS.fwt()}), ${num(t.b, 1)}% of the benchmark`;
function one(t, d) {
  const two = t.act === "switch", c = two ? null : t, p = t.pair;
  return `<article class="tdx"><header><p class="itags">${tg(two ? "Switch" : ACT[t.act][0], ACT[t.act][1])}</p><h2>${two ? `Sell ${sh(t.out.isin, t.out.name)}, buy ${sh(t.in.isin, t.in.name)}` : `${ACT[t.act][0]} ${sh(t.isin, t.name)}`}</h2>
    ${two && p ? `<p class="lead2">Over the last three months ${esc(t.in.name)} ${p.m3 >= 0 ? "beat" : "trailed"} ${esc(t.out.name)} by ${num(Math.abs(p.m3), 0)} points${none(p.y1) ? "" : `, and over a year it ${p.y1 >= 0 ? "beat" : "trailed"} it by ${num(Math.abs(p.y1), 0)}`}.${none(p.held) ? "" : ` In the ${p.falls} months of the past three years when the benchmark fell, ${esc(t.in.name)} did ${num(Math.abs(p.held), 1)} points a month ${p.held >= 0 ? "better" : "worse"}${p.held < 0 ? ", so this switch adds risk in a falling market" : ", so this switch also protects the fund in a falling market"}.`}</p>` : ""}</header>
    ${PLOT("pairc", 250)}
    <div class="tdh${two ? "" : " solo"}">${two ? half(t.out, "Why sell") + half(t.in, "Why buy") : half(c, side(c) ? "Why buy" : "Why cut") + against(c, side(c) ? "The case against buying" : "The case for keeping it")}</div>
    ${two && (t.out.but.length || t.in.but.length || t.in.stop.length) ? `<div class="tdh">${against(t.out, `The case for keeping ${esc(t.out.name)}`)}${against(t.in, `The case against ${esc(t.in.name)}`)}</div>` : ""}
    <div class="tdh"><div><h3>What would prove it wrong</h3><ul class="ibl">${(two ? [...t.out.wrong.map(x => [t.out, x]), ...t.in.wrong.map(x => [t.in, x])] : c.wrong.map(x => [c, x])).map(([q, x]) => `<li>${two ? `<b>${esc(q.name)}:</b> ` : ""}${esc(x)}</li>`).join("")}</ul></div>
    <div><h3>How much the market can take</h3><ul class="ibl">${two ? much(t.out) + much(t.in) : much(c)}</ul></div></div>
    <p class="itags">${(two ? [t.out, t.in] : [c]).map(q => more(`#/trade/${q.isin}/${side(q) ? "buy" : "sell"}`, `Check ${side(q) ? "buying" : "selling"} ${q.name} against your fund's rules`)).join("")}${two ? "" : more(`${FILE(c.isin)}/proof`, "The full proof")}</p></article>`;
}
function good(d) {                                    // how well the ranking behind these trades has done, on history and since
  const k = d.skill; if (!k) return ""; const B = k.bands, a = B[0], z = B.at(-1), last = k.rounds;
  return box("How good has it been?", `<div class="i2"><div class="iprose"><p>We ran the same ranking on the past, letting it see only what was public on each day. In ${last} rounds from ${esc(k.from)} to ${esc(k.to)}, the tenth of shares it ranked lowest beat the Nifty 500 only ${num(z.won, 0)}% of the time and ended ${num(Math.abs(z.mean), 2)} points behind it over the next 20 sessions. The tenth it ranked highest beat it ${num(a.won, 0)}% of the time and ended ${num(Math.abs(a.mean), 2)} points ${a.mean < 0 ? "behind" : "ahead"}.</p>
    <p><b>So trust it more on what to sell than on what to buy.</b> Neither result is strong enough to call proven.</p><p>It learns again every week as new prices, results and fund files come in. Each week's trades are stored before anyone knows how they end, so the record below cannot be tidied up later.</p></div>
    <div>${pic({t: "bars", h: "Points beside the Nifty 500 over 20 sessions, after costs", sign: 1, u: "points", x: B.map((_, i) => i === 0 ? "Highest" : i === B.length - 1 ? "Lowest" : `Tenth ${i + 1}`), s: [{n: "", v: B.map(b => b.mean)}]})}</div></div>`);
}
const track = d => { const r = d.record; return box("The record since we started", r.rows.length ? table(`<th>Trade</th><th>Put down</th><th class="num" data-sort>Share</th><th class="num" data-sort>Nifty 500</th><th class="num" data-sort>Right by</th>`, r.rows.map(x => `<tr><td>${tg(ACT[x.act]?.[0] || x.act, ACT[x.act]?.[1])} ${sh(x.isin, x.name)}</td><td>${esc(x.on)}</td><td class="num">${pc(x.ret)}</td><td class="num">${pc(x.idx)}</td><td class="num" data-x="${x.net}"><b class="${tone(x.net)}">${sg(x.net)}</b></td></tr>`).join("")) : `<p>The first trades were put down on ${esc(r.first)}. Each is marked 20 sessions later against the Nifty 500, after costs, whether it worked or not. The first results are due about ${esc(r.due)}.</p>`); };
VIEW.trades = {
  load: o => ask("f_trades", {f: o.f}),
  html(d, o) {
    if (!d.found) return `${asked(d, o)}${empty(esc(d.why || "This fund has no portfolio file we can read, so there is nothing to set trades against."))}`;
    const T = d.trades, k = Math.min(+S("hg.k", 0) || 0, T.length - 1), n = a => T.filter(t => a.includes(t.act)).length, L = d.list, sw = T.filter(t => t.act === "switch").length;
    const G = [["Switches", ["switch"]], ["Buy or add", ["buy", "add"]], ["Cut or sell", ["trim", "sell"]]];
    return `${asked(d, o)}${T.length ? `<p class="lead2">${plur(T.length, "trade")} came through for your fund on prices of ${esc(d.on)} and your ${esc(d.month)} file: ${list([sw && `${sw} switch${sw > 1 ? "es" : ""}`, n(["buy", "add"]) && `${n(["buy", "add"])} to buy or add`, n(["trim", "sell"]) && `${n(["trim", "sell"])} to cut`].filter(Boolean))}. We read all ${d.of} companies of your category to find them.</p>
    <div class="tdg"><nav class="tdl" aria-label="Trades">${G.map(([h, a]) => { const Q = T.map((t, i) => [t, i]).filter(([t]) => a.includes(t.act)); return Q.length ? `<h3>${h}</h3>${Q.map(([t, i]) => `<button type="button" data-set="hg.k" data-v="${i}" aria-pressed="${i === k}"><span>${title(t)}</span><small>${esc(short(t))}</small></button>`).join("")}` : ""; }).join("")}</nav>${one(T[k], d)}</div>
    <p class="isrc">These are leads to check, not orders. We do not know your cash, your limits or what you have already decided.</p>` : box("No trade came through this week", `<p>We read all ${d.of} companies of your category on prices of ${esc(d.on)}. None had enough separate reasons pointing the same way. That is a normal answer.</p>`)}
    ${d.dropped.length ? box("Looked good, then failed a check", `<ul class="ibl">${d.dropped.map(([i, n, s, w]) => `<li><b>${sh(i, n)}</b> <span class="mut">(${s > 0 ? "buy" : "sell"})</span> ${esc(w)}</li>`).join("")}</ul>`) : ""}
    ${L.length ? box("The model's own list", `<p>Six shares it liked and eleven it would avoid when we began on 17 December 2026, plus every name since. The figure is what the share has done against the Nifty 500 from that day.</p><div class="tdc">${[["watch", "It likes"], ["avoid", "It would avoid"]].map(([s, h]) => `<div><h3>${h}</h3><ul>${L.filter(x => x.side === s).map(x => `<li${x.st === "on" ? "" : ' class="off"'}>${sh(x.isin, x.name)}${x.mine ? ` <span class="mut">you hold it</span>` : ""}<b class="${none(x.gap) ? "" : tone(s === "avoid" ? -x.gap : x.gap)}" data-tip="${s === "avoid" ? "Green when the share fell behind, as the model expected" : "Green when the share got ahead, as the model expected"}. Since ${esc(x.since)}">${none(x.gap) ? "–" : sg(x.gap)}</b></li>`).join("")}</ul></div>`).join("")}</div><p>${more("#/hedging/list", "Why each name is on it, and which funds are trading it")}</p>`) : ""}
    ${good(d)}${track(d)}
    ${box("Protecting the whole fund", `<p>Selling index futures or holding more cash softens a fall in every share at once. It also takes the same bite out of a rise, and SEBI limits how much a fund may use. ${more("#/hedging/cover", "What it would have saved you, and what it would have cost")}</p>`)}
    ${srcs(d.src)}`;
  },
  run(el, d) {
    pics(el); const T = d.trades || [], t = T[Math.min(+S("hg.k", 0) || 0, T.length - 1)], bx = $("[data-plot=pairc]", el); if (!t || !bx) return;
    const N = t.act === "switch" ? [[t.in, 1], [t.out, 2]] : [[t, 1]], g = y => { const j = y.findIndex(v => !none(v)); return j < 0 ? null : y.map(v => none(v) ? null : 100 * v / y[j]); }, Q = N.map(([c, k]) => ({c, k, y: d.px[c.isin] && g(d.px[c.isin])})).filter(q => q.y), ix = g(d.index);
    if (!Q.length) { bx.remove(); return; }
    plot(bx, {x: d.days, ends: 1, label: `${Q.map(q => q.c.name).join(" and ")} beside the Nifty 500 over a year`, panes: [{h: 200, name: "₹100 a year ago became", fmt: v => num(v, 0), lines: [{y: ix, c: "var(--dim)", w: 1.75, dash: "5 4", name: "Nifty 500"}, ...Q.toReversed().map(q => ({y: q.y, c: `var(--k${q.k})`, w: 2.75, name: q.c.name}))]}],
      read: i => `<b>${esc(day(d.days[i]))}</b>${Q.map(q => `<span><i style="background:var(--k${q.k})"></i>${esc(q.c.name)} <b>₹${num(q.y[i], 0)}</b></span>`).join("")}<span><i style="background:var(--dim)"></i>Nifty 500 <b>₹${num(ix[i], 0)}</b></span>`});
  },
};
}
