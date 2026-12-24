/* Joins keep.js (the saving code) to the new pages: what is typed is stored under the same names as before, and "saved" is only said once the store has it. */
"use strict";
const OLD = {books: "books", follow: "follow", journal: "journal", scs: "screens", idv: "ideaViews"};          // lists typed on the earlier pages stay in the store untouched
const keeper = Object.defineProperties({
  dk: {key: FUND, name: "UTI Transportation and Logistics"}, dks: null, bn: "", shl: [], say: toast, upgone: null,
  get ups() { return ls.get("updates", {}); }, set ups(v) { /* keep.js writes it itself */ },
  upSave() { H = null; open(true); }, loadBook() {}, async loadShares() { this.shl = (await ask("f_names")).rows.map(r => ({isin: r[2], symbol: r[1]})); },
}, Object.getOwnPropertyDescriptors(keepPart()));
for (const [k, d] of Object.entries(OLD)) Object.defineProperty(keeper, k, {get: () => ls.get(d, null), set: () => { /* keep.js writes it itself */ }});
const keepBox = () => {
  const k = keeper, [tone, t] = k.kstate, on = k.kp.on, hist = (k.khist || []).slice(0, 12);
  return `<p><b class="${tone === "good" ? "up" : tone === "bad" ? "dn" : ""}">${esc(t)}</b></p><p class="mut" style="font-size:15px;margin-top:4px">${esc(on && k.kp.who ? k.ksay : on ? "Type your saving code once and your list is kept online, whatever happens to this computer." : on === false ? "There is no store here, so your list stays in this browser." : "Asking the store.")}</p>
    ${on && !k.kp.who ? `<form class="pills" style="margin-top:10px" data-form="join"><input class="inp" id="kcode" type="password" autocomplete="off" aria-label="Saving code" placeholder="Saving code"><button class="pill" type="button" data-act="join">Use this code</button></form>${k.ke ? `<p class="dn" style="margin-top:6px">${esc(k.ke)}</p>` : ""}` : ""}
    ${on && k.kp.who ? `<details style="margin-top:12px"${k.khist ? " open" : ""} id="khis"><summary class="b" style="cursor:pointer">Earlier versions</summary>${hist.length ? `<ul class="list" style="margin-top:8px">${hist.map((r, i) => `<li style="padding:10px 0 8px;display:flex;gap:12px;align-items:baseline"><span style="flex:1"><b>${esc(k.kwhen(r.at_ist))}</b><br><small class="mut">${esc(k.kdiff(i))}</small></span>${i && r.payload ? `<button type="button" class="pill" data-act="older" data-n="${i}">Use this one</button>` : i ? "" : `<small class="mut">In use</small>`}</li>`).join("")}</ul>` : `<p class="mut" style="margin-top:8px">${k.khist ? "None yet." : "Reading."}</p>`}</details>` : ""}`;
};
let KSAID = "";
setInterval(() => { const e = $("#keepbox"); if (!e || document.activeElement?.id === "kcode") return; const s = keepBox(); if (s !== KSAID || !e.firstChild) { KSAID = s; e.innerHTML = s; const h = $("#khis"); if (h) h.ontoggle = () => { if (h.open && !keeper.khist) keeper.khistory("holdings/" + FUND); }; } }, 500);
Object.assign(PAGES.holdings.act, {
  async join() { keeper.kc = $("#kcode").value; $("#kcode").blur(); await keeper.kjoin(); if (keeper.kp.who) toast("Your code works. Your list is kept online from now on."); },
  older(b) { keeper.kuse(+b.dataset.n); },
});
keeper.loadShares().catch(() => {}); keeper.startKeep();
