/* The time slider in the left menu. One window of months for the whole site: drag either end, drag the middle to shift it, or press 1, 2, 3, 4, 6, 12 or All.
   Pages that follow it have `span: true` in their VIEW and read the window through TS. The rules for cutting are those of span.py.
   The small bars are the fund's own month-by-month result against its benchmark, so the reader sees which months they are choosing. */
"use strict";
{
const {ls} = kit, {esc, mon, num, sg, tone, day, ask, plur, use, VIEW, put} = INS;
const was = ls.get("span", {}), M0 = ls.get("spanm", []);
const LEN = [1, 2, 3, 4, 6, 12, 36, 0], short = m => mon(m).slice(0, 3), yr = m => m.slice(0, 4);
const TS = window.TS = {
  n: LEN.includes(was.n) || was.n > 0 && was.n < 121 ? was.n : 6, e: /^20\d\d-\d\d$/.test(was.e || "") ? was.e : "", months: M0, d: null, f: "",
  get key() { return TS.n + "|" + TS.e; },
  get p() { return {n: TS.n, ...(TS.e ? {e: TS.e} : {})}; },
  get now() { return !TS.e || !TS.months.length || TS.e >= TS.months.at(-1); },
  cut(M) { let z = TS.e ? M.filter(m => m <= TS.e).length : M.length; z = Math.max(1, z); return M.slice(TS.n ? Math.max(0, z - TS.n) : 0, z); },
  cutV(v) { const w = TS.cut(v.months), a = v.months.indexOf(w[0]); return {...v, months: w, start: a ? v.months[a - 1] : v.start, all: v.all || v.months}; },
  between(ps) { return !ps.length ? "" : ps.length === 1 ? mon(ps[0]) : yr(ps[0]) === yr(ps.at(-1)) ? `${short(ps[0])} to ${mon(ps.at(-1))}` : `${mon(ps[0])} to ${mon(ps.at(-1))}`; },
  len(k) { return k === 1 ? "1 month" : k > 23 && k % 12 === 0 ? `${k / 12} years` : `${k} months`; },
  ask: f => ask("f_span", {f, ...TS.p}),
  stamp(txt, extra = "") { return `<p class="wst">${use("clock")}<b>${txt}</b>${extra ? ` <span>${extra}</span>` : ""}<button type="button" class="link" data-ts="open">Change the months</button></p>`; },
  set(n, e) {
    if (e && TS.months.length && e >= TS.months.at(-1)) e = ""; if (n === TS.n && e === TS.e) return; TS.n = n; TS.e = e; ls.set("span", {n, e});
    document.querySelectorAll(".ins[data-ts]").forEach(x => x.offsetParent && VIEW[x.dataset.ts]?.onspan?.()); dispatchEvent(new Event("span"));
  },
};
const live = () => [...document.querySelectorAll(".ins[data-ts]")].some(e => e.offsetParent);
document.addEventListener("alpine:init", () => Alpine.directive("tspan", (el, {expression}, {evaluateLater, effect, cleanup}) => {
  let f = "", a = 0, b = 0, drag = null, wait = 0, dead = false; const ev = evaluateLater(expression || "''");
  el.classList.add("tsw"); el.innerHTML = `<div class="tsh"><span>Time span</span><b></b></div><div class="tsv" aria-hidden="true"></div><div class="tsk"><i class="tsi"></i><i class="tso"></i><span class="tst" role="slider" tabindex="0" aria-label="First month"></span><span class="tst" role="slider" tabindex="0" aria-label="Last month"></span></div><div class="tse"><span></span><span></span></div><div class="tsn" role="group" aria-label="Number of months">${LEN.map(n => `<button type="button" data-n="${n}" aria-label="${n === 36 ? "3 years" : n ? TS.len(n) : "Everything we hold"}">${n === 36 ? "3y" : n || "All"}</button>`).join("")}</div><p class="tsf"></p>`;
  const q = s => el.querySelector(s), [t1, t2] = el.querySelectorAll(".tst"), track = q(".tsk");
  const place = () => { const M = TS.months, w = M.length ? TS.cut(M) : []; a = M.indexOf(w[0]); b = M.indexOf(w.at(-1)); };
  const paint = () => {
    const M = TS.months, N = M.length; if (!N) return; const x = i => 100 * i / N, mx = Math.max(1, ...(TS.d?.gap || []).map(g => Math.abs(g || 0))), n = b - a + 1;
    q(".tsh b").textContent = n === N ? "Everything" : TS.len(n);
    q(".tsv").innerHTML = M.map((m, i) => { const g = TS.d?.f === f ? TS.d.gap[i] : null, h = g == null ? 0 : Math.max(3, 46 * Math.abs(g) / mx); return `<i class="${i < a || i > b ? "off" : ""}" data-tip="${esc(mon(m))}${g == null ? "" : `: ${sg(g, 1)} points against the benchmark`}"><s class="${g > 0 ? "u" : "d"}" style="height:${h}%"></s></i>`; }).join("");
    q(".tsi").style.cssText = `left:${x(a)}%;width:${x(n)}%`; t1.style.left = x(a) + "%"; t2.style.left = x(b + 1) + "%";
    [[t1, a], [t2, b]].forEach(([t, i]) => { t.setAttribute("aria-valuemin", 0); t.setAttribute("aria-valuemax", N - 1); t.setAttribute("aria-valuenow", i); t.setAttribute("aria-valuetext", mon(M[i])); });
    const E = el.querySelectorAll(".tse span"); E[0].textContent = mon(M[a]); E[1].textContent = b === N - 1 ? "now" : mon(M[b]);
    el.querySelectorAll("[data-n]").forEach(k => { k.setAttribute("aria-pressed", +k.dataset.n === (n === N ? 0 : n)); k.hidden = +k.dataset.n === 36 && N < 37; });
    const on = live(); el.classList.toggle("dull", !on); q(".tsf").textContent = on ? (TS.d?.f === f && TS.d.fund ? `Bars: ${TS.d.fund} against its benchmark each month.` : "") : "This page shows the latest figures. The span is kept for the pages that use it.";
  };
  const send = () => { const M = TS.months; TS.set(a === 0 && b === M.length - 1 ? 0 : b - a + 1, b === M.length - 1 ? "" : M[b]); };
  const at = e => { const r = track.getBoundingClientRect(); return TS.months.length * (e.clientX - r.left) / r.width; };
  track.onpointerdown = e => { const x = at(e), N = TS.months.length; if (!N) return; e.preventDefault(); const da = Math.abs(x - a), db = Math.abs(x - b - 1), near = Math.max(1, .09 * N); drag = {x, a, b, how: x < a - near || x > b + 1 + near ? "jump" : Math.min(da, db) <= near && (b - a > 0 || x < a || x > b + 1 || Math.min(da, db) < .35) ? (da < db || da === db && x < a ? "a" : "b") : "all"}; track.setPointerCapture(e.pointerId);
    if (drag.how === "jump") { const w = b - a, m = Math.max(0, Math.min(N - 1 - w, Math.round(x - (w + 1) / 2))); a = m; b = m + w; drag = {x, a, b, how: "all"}; paint(); } };
  track.onpointermove = e => { if (!drag) return; const N = TS.months.length, d = Math.round(at(e) - drag.x), c = (v, lo, hi) => Math.max(lo, Math.min(hi, v)); if (drag.how === "a") a = c(drag.a + d, 0, b); else if (drag.how === "b") b = c(drag.b + d, a, N - 1); else { const w = drag.b - drag.a; a = c(drag.a + d, 0, N - 1 - w); b = a + w; } paint(); };
  track.onpointerup = track.onpointercancel = () => { if (drag) { drag = null; send(); } };
  [t1, t2].forEach((t, k) => t.onkeydown = e => { const s = {ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, Home: -99, End: 99}[e.key]; if (!s) return; e.preventDefault(); const N = TS.months.length; if (k) b = Math.max(a, Math.min(N - 1, b + s)); else a = Math.max(0, Math.min(b, a + s)); paint(); clearTimeout(wait); wait = setTimeout(send, 350); });
  q(".tsn").onclick = e => { const n = e.target.closest("[data-n]")?.dataset.n; if (n == null) return; TS.set(+n, +n ? TS.e : ""); };
  const again = async () => { place(); paint(); if (!f) return; const me = f; try { const d = await TS.ask(me); if (dead || me !== f || !d.found) return; d.f = me; TS.d = d; TS.months = d.months; ls.set("spanm", d.months); place(); paint(); } catch { /* the slider still works from the saved list of months */ } };
  const note = () => requestAnimationFrame(paint);
  effect(() => ev(k => { if (k && k !== f) { f = TS.f = k; again(); } })); addEventListener("span", again); addEventListener("insdrawn", note); addEventListener("hashchange", note);
  place(); paint(); cleanup(() => { dead = true; removeEventListener("span", again); removeEventListener("insdrawn", note); removeEventListener("hashchange", note); });
}));
document.addEventListener("click", e => { if (!e.target.closest("[data-ts=open]")) return; const d = document.querySelector(".tsd"); if (d?.offsetParent) { d.open = true; scrollTo({top: 0}); d.querySelector(".tst").focus(); } else { const t = document.querySelector(".tabs .tst"); t?.scrollIntoView({block: "nearest"}); t?.focus(); const w = document.querySelector(".tabs .tsw"); w?.classList.add("hey"); setTimeout(() => w?.classList.remove("hey"), 1200); } });
}
