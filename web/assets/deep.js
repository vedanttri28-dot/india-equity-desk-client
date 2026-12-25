/* Every toLocaleString with options builds a formatter, about 0.1 ms each; a page shows thousands of numbers. Build each kind once. */
{
  const kept = new Map(), fmt = (C, l, o) => { const k = C.name + l + JSON.stringify(o); let f = kept.get(k); if (!f) kept.set(k, f = new C(l, o)); return f; };
  for (const [P, n, C] of [[Number.prototype, "toLocaleString", Intl.NumberFormat], [Date.prototype, "toLocaleDateString", Intl.DateTimeFormat], [Date.prototype, "toLocaleTimeString", Intl.DateTimeFormat]]) {
    const old = P[n]; P[n] = function (l, o) { return typeof l === "string" && o && !isNaN(this) ? fmt(C, l, o).format(this) : old.call(this, l, o); };
  }
}
/* The detailed tabs, moved from advanced.html on 2026-12-19. Renderers are unchanged unless a comment says so. */
/* One way to read the server. A refused connection (the dashboard restarting takes about 10 s) is retried for 15 s; an error answer is thrown with its reason. */
async function getJson(url) {
  for (const wait of [500, 1000, 2000, 4000, 8000, 0]) {
    let r;
    try { r = await fetch(url); } catch (e) { if (!wait) throw new Error("the dashboard server is not answering"); await new Promise(f => setTimeout(f, wait)); continue; }
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(/^\w*(Error|Exception|Iteration):/.test(j.error || "") ? "the desk hit a fault on this page. It is written down in the log" : j.error || `the server answered ${r.status}`);
    return j;
  }
}
const api = (n, isin) => getJson(`/api/${n}${isin ? `?isin=${encodeURIComponent(isin)}` : ""}`);
const esc = s => s == null ? "" : String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num = (v, d = 2) => v == null || v === "" ? "–" : (+v).toFixed(d);
const BADGE_TXT = {needs_human_confirmation: "needs a human check", moving_target: "target moved", measure_switch: "measure changed",
  disappearance: "number stopped", confirmed_oos: "confirmed out of sample", bottom_up: "from filings", top_down: "from prices",
  macro_crosscheck: "cross-check", watch_item: "watch item"};
// class keeps the raw code (colours key on it); the reader sees plain words
const badge = (v, cls) => v == null ? "" : `<span class="b ${esc(cls ?? v)}">${esc(BADGE_TXT[v] ?? String(v).replace(/_/g, " "))}</span>`;
const pending = (what, why) => `<div class="pending"><b>${esc(what)}: pending.</b> ${esc(why)}</div>`;
const S = {};   // cache of loaded rows

/* A code such as fx_cost_share reads as words on the page; the raw value stays under Technical details. */
const words = v => typeof v === "string" && v.includes("_") ? v.replace(/(?<![\w/\\])[\w.|:+-]*_[\w.|:+-]*(?![\w/\\])/g, w => /\.(py|csv|json|md|cmd|db|jsonl)$/i.test(w) ? w : Hn(w.replace(/^(BU|GLB|IND|gap)\./, "")).replace(/[_|]/g, " ").trim()) : v;
const plainer = t => words(String(t ?? "")).replace(/\btier 1\b/g, "in the futures list").replace(/\btier 2\b/g, "liquid, not in the futures list").replace(/\btier 3\b/g, "thinly traded");
function rowD(title, id, i) {
  const r = S[id][i], cols = S[id + ":cols"];
  openD(title, r, `<dl>${cols.filter(c => c[1]).map(([k, l, f]) => `<dt>${esc(l)}</dt><dd>${f ? f(r[k], r) : esc(words(r[k]))}</dd>`).join("")}</dl>`);
}
function openD(title, obj, extra = "") {
  const rows = Object.entries(obj).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${
    k === "verification" ? badge(v) : esc(typeof v === "object" && v ? JSON.stringify(v) : v)}</dd>`).join("");
  document.getElementById("dbody").innerHTML = `<h2 style="margin-top:4px">${esc(words(title))}</h2>${extra}${extra ? `<details class="tech"><summary>Technical details</summary><dl>${rows}</dl></details>` : `<dl>${rows}</dl>`}`;
  const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false"); d.inert = false;
}
function closeD() { const d = document.getElementById("drawer"); d.classList.remove("open"); d.setAttribute("aria-hidden", "true"); d.inert = true; }
document.addEventListener("keydown", e => e.key === "Escape" && closeD());

// generic table: cols = [[key, label, fmt?]], rows clickable -> drawer
function table(id, rows, cols, title = r => "") {
  S[id] = rows; S[id + ":cols"] = cols;
  if (!rows.length) return "";
  return `<table><thead><tr>${cols.map(c => `<th>${esc(c[1])}</th>`).join("")}</tr></thead><tbody>${
    rows.map((r, i) => `<tr class="click" tabindex="0" onkeydown="event.key === 'Enter' && event.target === this && this.click()" onclick="event.target.closest('a,button,summary') || rowD(${esc(JSON.stringify(String(title(r) || cols[0][1])))}, '${id}', ${i})">${
      cols.map(([k, , f]) => f ? `<td class="${f.n ? "n" : ""}">${f(r[k], r)}</td>` : `<td>${esc(words(r[k]))}</td>`).join("")}</tr>`).join("")
  }</tbody></table>`;
}
const N = (d = 2) => Object.assign(v => num(v, d), {n: 1});
/* one readable line per pre-declared test, whatever shape its stored result has */
function testPrimary(v) {
  if (v == null || v === "") return `<span class="s">not run yet</span>`;
  let r; try { r = JSON.parse(v); } catch (e) { return "–"; }
  if (r.primary_z5 && r.primary_z5.p_perm != null) { const p = r.primary_z5; return `flagged ${num(p.mean_flagged, 2)} vs ${num(p.mean_other, 2)} · p ${num(p.p_perm, 3)}`; }
  if (r.n_calls != null) return `${num(r.n_calls, 0)} calls scored so far, ${num(r.n_flagged, 0)} flagged`;
  if (r.fixed && r.pit && r.diff_ci) return `today's list ${num(100 * r.fixed.rate, 1)}% vs point-in-time ${num(100 * r.pit.rate, 1)}% of results moves at 2σ · difference ${num(100 * r.diff_ci[0], 1)} pts (${num(100 * r.diff_ci[1], 1)} to ${num(100 * r.diff_ci[2], 1)})`;
  if (Array.isArray(r)) { const adm = r.filter(x => x[1] === "admitted").map(x => x[0].replace(/^BU\./, "").replace(/_/g, " ")); return adm.length ? `admitted: ${esc(adm.join(", "))}` : "none admitted"; }
  return "–";
}

/* ---------- health strip ---------- */
async function health() {
  const [layers, tiers, runs, pc, reg, mods, pbo] = await Promise.all(["layers", "tiers", "runs", "pending_counts", "registry", "modules", "trial_pbo"].map(n => api(n)));
  const p = pc[0], tc = [1, 2, 3].map(t => tiers.filter(r => r.tier === t).length);
  const trials = runs.reduce((a, r) => a + (r.n_hypotheses_tested || 0), 0);
  const okL = layers.filter(l => l.status === "ok"), part = layers.filter(l => l.status !== "ok"), names = a => a.map(l => l.name).join(", ");
  const by = {}; mods.filter(m => m.decision === "admitted").forEach(m => { const x = by[m.module] ||= {name: m.module.replace(/_/g, " "), at: m.run_at, n: 0, br: 0}; x.n++; x.br += m.breadth_gain || 0; });
  const ms = Object.values(by).sort((a, b) => a.at < b.at ? 1 : -1), last = ms[0], day = t => new Date(t).toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata"});
  const asOf = tiers.map(t => t.as_of).sort().pop(), empty = Object.entries({"company figures": p.financial_rows, events: p.events, "disclosure gaps": p.gaps, "corporate actions": p.mechanical_events}).filter(([, n]) => !n).map(([k]) => k);
  S.h = {layers, tiers, runs, p, reg, mods, pbo};
  const tiles = [
    ["Data layers", `${okL.length} of ${layers.length} OK`, `OK: ${names(okL)}. Partial or missing: ${names(part)}. Open for the reasons.`, "layers"],
    ["Universe tiers", tc.join(" · "), `T1 pairs-capable · T2 long-only · T3 constrained. Updated ${asOf ? day(asOf) : "never"}`, "tiers"],
    ["Trials logged", trials, `${runs.length} analysis run(s)`, "runs"],
    ["PBO (CSCV S=16)", pbo[0].n ? num(pbo[0].worst, 3) : "n/a", pbo[0].n ? `highest of ${pbo[0].n} finalist checked; limit 0.05` : "no finalist to check yet", "pbo"],
    ["Hotel registry breadth", p.breadth == null ? "n/a" : num(p.breadth, 2), `${p.registry_admitted} of ${p.registry_total} exposures admitted · the original 6 hotels only`, "breadth"],
    ["Sector modules", `${ms.reduce((a, m) => a + m.n, 0)} admitted`, last ? `across ${ms.length} industries. Latest: ${last.name}, breadth ${num(last.br, 2)}, ${day(last.at.replace(" ", "T") + "Z")}` : "none run yet", "modules"],
    ["Transmission rules", p.rules_total, `${p.rules_total - p.rules_hypothesis} disclosure-backed / ${p.rules_hypothesis} hypotheses`, "rules"],
    ["Pending data", empty.length ? `${empty.length} empty` : "None empty", (empty.length ? `Empty: ${empty.join(", ")}` : "No completely empty layers") + `; partial: ${names(part)}`, "pend"],
  ];
  document.getElementById("health").innerHTML = tiles.map(([k, v, s, id]) =>
    `<button class="tile" onclick="healthD('${id}')"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="s">${esc(s)}</div></button>`).join("");
}
function healthD(id) {
  const {layers, tiers, runs, p, reg, mods, pbo} = S.h;
  const box = html => { document.getElementById("dbody").innerHTML = html; const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden","false"); };
  if (id === "layers") box(`<h2>Data layers</h2><p class="s">Checked by hand on ${esc((layers[0]?.checked_at || "").slice(0, 10))}.</p>` + table("hl", layers, [["name","Layer"],["status","Status",v=>badge(v)],["note","Why"]]));
  if (id === "tiers") box(`<h2>Universe tiers</h2>` + table("ht", tiers, [["name_current","Company"],["tier","Tier",N(0)],["in_fno","F&O",v=>v==null?badge("unchecked","missing"):v],["asm_stage","ASM",v=>v??badge("unchecked","missing")],["liquidity_ok","Liquidity",v=>v==null?badge("unchecked","missing"):v],["basis","Basis"]]));
  if (id === "runs") box(`<h2>Analysis runs</h2>` + table("hr", runs, [["run_id","Run"],["n_hypotheses_tested","Trials",N(0)],["primary_window","Primary window"],["started_at","Started"]]));
  if (id === "pbo") box(`<h2>Probability of backtest overfitting</h2><p>Computed only for a search result that first passes t > 3 with the correction for many tests. So far ${pbo[0].n} of ${pbo[0].trials} trials did${pbo[0].n ? `, with a highest value of ${num(pbo[0].worst, 3)}` : ""}. Anything above 0.05 is rejected, and so far no result has passed every gate.</p>`);
  if (id === "breadth") box(`<h2>Hotel exposure registry</h2>` + pending("Effective breadth (cross-sectional)", "BR = N/(1+(N−1)·mean|ρ|) over admitted bottom-up exposures, ρ across the 6 hotels (scripts/breadth_audit.py). n=6 makes ρ very noisy: admitted means not obviously redundant. A breadth on signal returns needs live signals.") +
      table("hreg", reg, [["exposure_id","ID"],["kind","Kind",v=>badge(v, v==="macro_crosscheck"?"inferred":"")],["admitted","Admitted",v=>v?badge("yes","ok"):badge("no","missing")],["disclosure","Disclosure source"]]));
  if (id === "modules") box(mods.length ? moduleTable(mods) : pending("No sector module has run", "scripts/breadth_audit.py --module"));
  if (id === "rules") switchTab("trans");
  if (id === "pend") box(`<h2>Pending layers</h2><dl>${Object.entries(p).map(([k,v])=>`<dt>${esc(k)}</dt><dd>${v ? esc(v) : badge("0 rows","missing")}</dd>`).join("")}</dl>`);
}

/* declared sector modules (breadth_audit.py --module): the same gate 3 on one NSE industry each; read outputs/breadth_audit_<module>_*.md for the figures */
function moduleTable(ms) {
  const by = {};
  ms.forEach(r => { const m = by[r.module] ||= { module: r.module, test: r.test_id, name: r.name, at: r.declared_at, adm: [], ng: [], na: [] };
    const x = r.exposure_id.replace(/^BU\./, "");
    if (r.decision === "admitted") m.adm.push(x); else if (/^not auditable/.test(r.decision)) { if (/^(raw_material_share|fuel_cost_share|fx_revenue_share|fx_cost_share|operating_leverage)$/.test(x)) m.na.push(x); }
    else m.ng.push(`${x} (${r.decision.split(":")[0]})`); });
  const rows = Object.values(by);
  return `<h2>Sector modules · ${rows.length}</h2><p class="s">Each module ran the same test on one NSE industry, declared in the test registry before its annual reports were read. Admitted means "not obviously redundant across the companies compared", nothing more.</p>` +
    table("hmod", rows, [["module", "Industry", v => esc(v.replace(/_/g, " "))], ["test", "Test", (v, r) => `#${v} <small>${esc((r.at || "").slice(0, 16).replace("T", " "))}</small>`],
      ["adm", "Admitted", v => esc(v.join(", ") || "–")], ["ng", "Not added", v => esc(v.join(", ") || "–")], ["na", "Not auditable", v => esc(v.join(", ") || "–")]]);
}

/* ---------- opportunity board ---------- */
async function board() {
  const [pub, blk] = await Promise.all([api("publishable"), api("blocked")]);
  const cols = [["candidate_id","ID"],["structure","Structure"],["universe_tier","Tier",N(0)],["catalyst","Catalyst"],["confidence","Confidence"],["n_trials","Trials",N(0)]];
  document.getElementById("board").innerHTML =
    `<h2>Publishable candidates · ${pub.length}</h2>` +
    (pub.length ? table("pub", pub, cols, r => r.candidate_id)
      : pending("No publishable candidates", "a candidate needs a dated catalyst, a cost-hurdle pass, compliance clearance, and all 19 SPEC §12 fields. So far none has met all of these.")) +
    `<h2>Watch / Blocked · ${blk.length}</h2>` +
    (blk.length ? table("blk", blk, [["candidate_id","ID"],["block_reasons","Blocked by",v=>String(v).split(" ").filter(Boolean).map(x=>badge(x,"bad")).join("")],...cols.slice(1)], r => r.candidate_id)
      : pending("Watch list empty", "no candidates generated yet: the event-study harness and gap engine (SPEC §16 steps 6–7) produce them."));
}

/* ---------- live news ---------- */
async function live() {
  const all = await api("live");
  const rows = S.showall ? all : all.filter(r => (r.drivers || r.sectors) && !/^SEBI/i.test(r.source || ""));
  const last = rows[0]?.announced_at || "–";
  document.getElementById("live").innerHTML =
    `<p class="s">Refreshes every 30 s · newest item ${esc(last)} · the worker polls NSE filings, RBI, SEBI, ET and Mint every minute. Links come from keyword rules (precision unmeasured) and never change a model by themselves.</p>
     <p><label><input type="checkbox" id="showall" ${S.showall ? "checked" : ""} onchange="S.showall=this.checked;live()"> show routine filings, SEBI notices and items that reach no stock</label></p>` +
    (rows.length ? table("lv", rows, [["announced_at","Time (IST)",v=>esc((v||"").slice(5,16).replace("T"," "))],["source","Source",(v,r)=>badge(v, r.verification)],
      ["symbol","Company",(v,r)=>v?`<a href="#" onclick="event.stopPropagation();openCompany('${esc(r.isin)}');return false">${esc(v)}</a>`:"–"],
      ["headline","Headline"],["drivers","Driver",v=>v?v.split(",").map(x=>badge(Hn(x),"inferred")).join(""):"–"],
      ["sectors","Sectors affected",v=>v?v.split(",").map(x=>badge(Hn(x))).join(""):"–"],["n_stocks","Stocks reached",N(0)]], r => r.headline)
      : pending("Live news", "no items yet"));
  document.querySelectorAll("#live tbody tr").forEach((tr, i) => tr.onclick = () => newsD(rows[i]));
}
async function newsD(n) {
  const l = await api("news_stocks", n.news_id);
  document.getElementById("dbody").innerHTML = `<h2>${esc(n.source)} · ${esc(n.announced_at)}</h2><p>${esc(n.headline)}</p>` +
    (n.source_url ? `<p><a href="${esc(n.source_url)}" target="_blank" rel="noopener noreferrer">source</a></p>` : "") +
    `<h2>Reach · ${new Set(l.map(x => x.isin).filter(Boolean)).size} stocks via ${new Set(l.map(x => x.rule_sector).filter(Boolean)).size} rule sectors</h2>` +
    (l.length ? table("nl", l, [["driver","Driver",v=>v?esc(Hn(v)):"–"],["rule_sector","Sector",v=>v?esc(Hn(v)):"–"],["direction","Direction",v=>badge(v, v==="mixed"?"inferred":"")],["magnitude","Strength",N(0)],
      ["symbol","Stock",(v,r)=>v?`<a href="#" onclick="event.stopPropagation();openCompany('${esc(r.isin)}');return false">${esc(v)}</a>`:"–"],["matched_on","Matched on"]])
      : pending("Links", "no driver keyword or company match")) +
    (await Promise.all([...new Set(l.map(x => x.driver).filter(Boolean))].slice(0, 2).map(dr => api("analog_driver", dr)))).map((rows, i) => analogBlock("na" + i, rows)).join("");
  const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false"); d.inert = false;
}
setInterval(() => { if (!document.hidden && !document.getElementById("live").hidden && !document.getElementById("drawer").classList.contains("open")) live().catch(() => {}); }, 30000);

/* ---------- plain English + status ---------- */
const NICE = {brent:"Crude oil", inr_usd:"Weaker rupee (USD/INR up)", us10y:"US bond yields", global_risk_off:"Global risk-off", dxy:"Dollar strength", gold:"Gold",
  natgas:"Natural gas", repo:"RBI policy rate", cpi:"Inflation", gst_change:"GST change", fii_flows:"Foreign investor flows", geo_risk:"Geopolitical risk",
  monsoon:"Monsoon", gdp:"GDP growth", china_export_curbs:"China export curbs", air_travel:"Air travel", govt_capex:"Government capex", it_services:"IT services", nbfc:"NBFCs", fmcg:"FMCG", oil_marketing:"Oil marketing", upstream_oil:"Upstream oil"};
const Hn = s => s == null ? "" : NICE[s] || (s.startsWith("driver:") ? "→ " + Hn(s.slice(7)) : s.replace(/_/g, " ").replace(/^./, c => c.toUpperCase()));
const ago = iso => { const m = (Date.now() - new Date(iso)) / 60000; return m < 1 ? "just now" : m < 90 ? `${Math.round(m)} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`; };
const hhmm = iso => iso ? new Date(iso).toLocaleTimeString("en-IN", {hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata"}) : "–";
/* one health line: jobs failing, jobs cut off mid-run (an earlier worker died), timed jobs whose latest slot passed with no
   start (job_schedule, written by the worker; only jobs that have run before, as in the worker's own catch-up rule), stale data */
function jobHealth(jobs, beat, fr, sch) {
  const cur = beat && beat.current_job, bad = [];
  const failing = jobs.filter(j => j.fails > 0).map(j => j.job);
  const cut = jobs.filter(j => j.last_start && (!j.last_end || j.last_end < j.last_start) && j.job !== cur).map(j => j.job);
  if (failing.length) bad.push(`failing: ${failing.join(", ")}`);
  if (cut.length) bad.push(`stopped mid-run: ${cut.join(", ")} (retried on its next check)`);
  const ran = Object.fromEntries(jobs.map(j => [j.job, j.last_start]));
  const due = (Array.isArray(sch) ? sch : []).filter(s => s.job !== cur && Date.now() > new Date(s.expected_at).getTime() + (s.timeout_s + 1800) * 1000);
  const late = due.filter(s => ran[s.job] && ran[s.job] < s.expected_at).map(s => s.job);
  const never = due.filter(s => !ran[s.job] && s.engine_since && s.expected_at > s.engine_since).map(s => s.job);   // slots before the engine existed do not count
  if (never.length) bad.push(`never ran although its slot passed: ${never.join(", ")}`);
  if (late.length) bad.push(`missed its slot: ${late.join(", ")}`);
  const days = d => d ? (Date.now() - new Date(d + "T18:30:00+05:30")) / 864e5 : Infinity;
  if (days(fr.stock_prices) > 4) bad.push(`stock prices end ${fr.stock_prices || "–"}`);
  if (fr.news && (Date.now() - new Date(fr.news)) / 36e5 > 24) bad.push(`no news for ${ago(fr.news).replace(" ago", "")}`);
  return `<span class="hl">${bad.length ? `<b>Check:</b> ${esc(bad.join(" · "))} · <a href="#/audit">jobs</a>` : "All jobs healthy"}</span>`;
}
async function status() {
  const [b, f, jobs, sch] = await Promise.all([api("beat"), api("freshness"), api("jobs"), api("job_schedule").catch(() => [])]);
  const beat = b[0], age = beat ? (Date.now() - new Date(beat.beat_at)) / 1000 : Infinity, fr = f[0] || {};
  const el = document.getElementById("status");
  el.className = age < 180 ? "ok" : "bad";
  el.innerHTML = (age < 180 ? `<span class="run">Worker RUNNING</span><span>last beat ${hhmm(beat.beat_at)} IST${beat.current_job ? ` · now running: ${esc(beat.current_job)}` : ""}</span>`
      : `<span class="run">Worker not running</span><span>${beat ? `last beat ${hhmm(beat.beat_at)} IST (${ago(beat.beat_at)})` : "never started"} · if you paused automation this is expected; otherwise run start_engine.cmd</span>`) +
    jobHealth(jobs, beat, fr, sch) + `<span class="frm">data to ${esc(fr.stock_prices)} · news ${fr.news ? ago(fr.news) : "–"}</span>` +
    `<span class="fr">Stock prices: ${esc(fr.stock_prices)}</span><span class="fr">Sector indices: ${esc(fr.sector_indices)}</span><span class="fr">Global: ${esc(fr.global_prices)}</span>` +
    `<span class="fr">Newest news: ${fr.news ? ago(fr.news) : "–"}</span><span class="fr">Live index snapshot: ${fr.live_snapshot ? esc(fr.live_snapshot.slice(0, 16).replace("T", " ")) : "–"}</span><span class="fr">FII/DII: ${esc(fr.fii_dii)}</span>`;
}

/* ---------- today at 09:15 ---------- */
const DRV = {"Brent crude": "brent", "USD/INR": "inr_usd", "US 10Y yield": "us10y", "Dollar index": "dxy", "Gold": "gold", "India VIX": null};
async function today() {
  const [br, rules, standing, watch, sel, pol, cats, one] = await Promise.all([api("briefing"), S.rules ? S.rules : api("rules"), api("standing"), api("watchlist"), api("selective"), api("policy"), api("catalysts"), api("one_step")]);
  S.rules = rules;
  if (!br.length) { document.getElementById("today").innerHTML = pending("Briefing", "the worker writes one at 09:00 and 09:16 IST on weekdays (scripts/briefing.py)."); return; }
  const b = JSON.parse(br[0].body_json); S.brief = b;
  const arrow = m => m.change == null ? "" : m.change > 0 ? `<span class="up">▲</span>` : m.change < 0 ? `<span class="dn">▼</span>` : "";
  const hit = m => {                       // sectors helped / hurt by the rule table, only for moves of at least 1 sigma
    const d = DRV[m.name]; if (!d || m.z == null || Math.abs(m.z) < 1) return "";
    const s = Math.sign(m.change), rs = rules.filter(r => r.driver === d && r.path === "direct" && r.direction !== "mixed");
    const helped = rs.filter(r => (r.direction === "positive" ? 1 : -1) * s > 0).map(r => Hn(r.sector)), hurt = rs.filter(r => (r.direction === "positive" ? 1 : -1) * s < 0).map(r => Hn(r.sector));
    return `<div class="s">helps: ${esc(helped.slice(0, 4).join(", ") || "–")}<br>hurts: ${esc(hurt.slice(0, 4).join(", ") || "–")}</div>`;
  };
  const cards = (b.cards || []).map((c, i) => ({...c, i, grp: /^Active/.test(c.status) ? "Active" : /^Watch/.test(c.status) ? "Watch" : "Blocked"}));
  const live = cards.filter(c => c.grp !== "Blocked"), blocked = cards.filter(c => c.grp === "Blocked");
  const st = standing[0] || {}, PRIMARY = ["Brent crude", "USD/INR", "RBI repo rate", "US 10Y yield", "CPI inflation (y/y %)", "Nifty 50", "India VIX",
    "FII net cash (Rs cr)", "DII net cash (Rs cr)", "Geopolitical risk index"];
  const tileHtml = m => `<div class="tile" style="cursor:default"><div class="k">${esc(m.name)}</div><div class="v">${arrow(m)} ${esc(m.change != null && m.unit === "%" ? num(m.last, 2) : m.last)}${m.change == null && m.unit === "%" ? "%" : ""}</div>
       <div class="s">${m.change == null ? "" : `${m.change > 0 ? "+" : ""}${esc(m.change)}${esc(m.unit)}`}${m.z == null ? "" : ` · ${Math.abs(m.z) >= 2 ? "<b>unusual move</b>" : "normal day"}`} · <span class="nw">${esc(m.as_of)}</span></div>${hit(m)}</div>`;
  const prim = PRIMARY.map(n => b.strip.find(m => m.name === n)).filter(Boolean), rest = b.strip.filter(m => !PRIMARY.includes(m.name));
  const wname = t => t.startsWith("spread:") ? t.slice(7).split("-").map(Hn).join(" minus ") : Hn(t);
  const grp = x => Number(x || 0).toLocaleString("en-IN");
  const headline = st.publishable ? `${st.publishable} idea${st.publishable > 1 ? "s" : ""} cleared every check` : "No confirmed edge yet";
  document.getElementById("today").innerHTML = selectivePanel(sel[0], pol[0], cats) + oneStepStrip(one[0]) +
    `<div class="standing"><p class="head">${headline}</p>
       <p>${st.publishable ? "" : `Every idea below is either being watched or blocked by a rule. ${grp(st.trials)} ideas have been tested on past data and ${grp(st.admitted)} passed every check, partly because ${grp(st.trials)} tries need far more history than 2019-2026 to rule out luck.`}
       ${watch.length ? `${watch.length} ideas are being tracked on future events only: ${watch.map(w => `${esc(Hn(w.driver))} → ${esc(wname(w.target))}`).join("; ")}. They score the next time ${esc(Hn(watch[0].driver))} moves sharply.` : ""}</p>
       <div class="facts"><span>${b.kind === "open" ? "Open snapshot" : b.kind === "preopen" ? "Pre-open briefing" : "Briefing"} at <b>${esc(b.generated_at.slice(11, 16))}</b> IST, ${esc(b.generated_at.slice(0, 10))}</span>
         <span>Last NSE close <b>${esc(b.last_nse_close)}</b></span><span>Forward outcomes scored <b>${grp(st.forward_scored)}</b></span></div></div>` +
    `<h2>Markets</h2><div class="strip" style="padding:0">${prim.map(tileHtml).join("")}</div>` +
    (rest.length ? `<div class="strip minor" style="padding:8px 0 0">${rest.map(tileHtml).join("")}</div>` : "") +
    `<p class="s">"Helps" and "hurts" come from the transmission rules, which are hypotheses until a filing or a forward test confirms them.</p>` +
    (b.open_snapshot ? `<h2>09:15 open · NSE indices at ${esc((b.open_snapshot.nse_timestamp || "").slice(11, 16))}</h2><div class="strip" style="padding:0">${b.open_snapshot.indices.slice(0, 10).map(i => tile(i.index, (i.pct > 0 ? "+" : "") + num(i.pct, 2) + "%", num(i.last, 0))).join("")}</div>` : "") +
    `<h2>Ideas to look at</h2>` +
    (live.length ? `<div class="cards">${live.map(c => `<button class="card" onclick="cardD(${c.i})"><span class="st ${c.grp}">${c.grp === "Active" ? "Active" : "Watch"}</span>
        <h3>${esc(c.title)}</h3><p>${esc(c.direction || "")}</p><p class="meta">${esc(c.base_rate || "")}</p>
        <p class="meta">${esc(c.oos || "not tested on new data")} · ${c.cost_pass ? "clears trading cost" : "does not clear trading cost"}</p>
        ${/ against | vs /.test(c.structure || "") ? `<p class="meta"><b>Needs a short position: research only, outside your long-only mandate.</b></p>` : ""}</button>`).join("")}</div>`
      : `<p>No unusual (2-sigma) market move since the last close, so nothing new to watch today. That is a normal day.</p>`) +
    (blocked.length ? `<details class="blocked"><summary>${blocked.length} blocked by the rules</summary>
        <p class="s">Shown for reading only. These come from management's own words on earnings calls; each needs a dated catalyst and a human check before it could be more.</p>
        <ul>${blocked.map(c => `<li><button onclick="cardD(${c.i})">${esc(c.title)}</button></li>`).join("")}</ul></details>` : "") +
    `<h2>News since the last close · ${b.news_since_close.length}</h2>` +
    (b.news_since_close.length ? table("bn", b.news_since_close, [["time", "Time", v => esc(hhmm(v))], ["headline", "Headline"], ["drivers", "Driver", v => v ? v.split(",").map(x => badge(Hn(x), "inferred")).join("") : "–"],
      ["sectors", "Sectors", v => v ? v.split(",").map(x => badge(Hn(x))).join("") : "–"], ["stocks", "Stocks", N(0)]], r => r.headline) : pending("News", "nothing linked since the close"));
}
function oneStepStrip(row) {
  if (!row) return "";
  const b = JSON.parse(row.body_json);
  return `<details class="blocked"><summary>One step away · ${b.exactly_one_missing.length} name${b.exactly_one_missing.length === 1 ? "" : "s"} · why there is no confirmed call</summary>
    <p class="s">${esc(b.why_no_calls)}</p>` +
    table("one", b.all, [["symbol", "Stock"], ["lane", "List", v => ({watchlist: "Watchlist", "watchlist and exploratory": "Watchlist, also an exploratory paper idea"})[v] || "Exploratory, paper only"], ["missing", "Missing", v => `<b>${v.length}</b>: ${v.map(esc).join("; ")}`],
      ["next_event", "Next dated event", v => v ? `${esc(v.date)} ${esc(v.what)}` : "none dated"]], r => r.symbol) +
    `<p class="s">What each item needs</p><ul>${[...new Map(b.all.flatMap(r => r.to_upgrade).map(u => [u.item, u])).values()].map(u => `<li><b>${esc(u.item)}</b> (${esc(u.who)}): ${esc(u.needs)}</li>`).join("")}</ul></details>`;
}
const styleText = v => esc(v ? String(v).replace(/MOM_12_1/g, "momentum").replace(/LOWVOL/g, "low vol").replace(/REV_1M/g, "reversal").replace(/ILLIQ/g, "illiquidity") : "–");
function exploratorySection(row, log, outc) {
  if (!row) return `<h2>Exploratory Paper Log (unvalidated)</h2><p>The exploratory screen has not run yet.</p>`;
  const b = JSON.parse(row.body_json), bp = v => v == null ? "waiting" : `${v > 0 ? "+" : ""}${num(v, 0)} bp`, pct = v => v == null ? "–" : (v * 100).toFixed(0) + "%";
  const done = log.filter(r => r.net_20d != null && !r.confounded), won = done.filter(r => r.net_20d > 0).length;
  const S1 = {A: "Cheap against its own growth", B: "Unexplained fall against peers", C: "Disclosure turned better", D: "Macro tailwind"};
  const sc = b.screened || {}, left = sc["left to screen"];
  return `<h2>Exploratory Paper Log (unvalidated) · ${log.length} logged</h2>
    <p><b>${esc(b.banner)}</b></p>
    <p class="s">A separate lane for ideas that do not pass the main checks. Its rules were fixed before the first screen (test #${esc(b.rules_test_id)}). At most three ideas a week, and none is a normal week. ${left == null ? "" : `This week ${left} liquid names were screened.`}
      Its results are not comparable with the main paper log and never count as evidence for it. ${esc(b.caps[0].toUpperCase() + b.caps.slice(1))}.</p>
    <p class="s">Own kill switch: ${b.lane_active ? "lane on" : "<b>lane off</b>"}; ${esc(b.kill_switch)}. Closed ideas: ${done.length}${done.length ? `, ${won} beat the Nifty 500 after cost and tax` : ""}.</p>` +
    (b.ideas.length ? `<div class="cards">${b.ideas.map(c => `<div class="card" style="cursor:default"><span class="st Blocked">Exploratory idea · paper only</span>
        <h3>${esc(c.symbol)} · ${esc(c.name)}</h3><p>${esc(c.one_line_thesis)}</p>
        ${c.reviewer_note ? `<p><b>Against it:</b> ${esc(c.reviewer_note)}</p>` : ""}
        <p class="meta">${esc(c.market_may_be_right)}</p>
        <p class="meta">${esc(S1[c.setup_type])} · confidence ${esc(c.confidence.toLowerCase())} · entry reference ${num(c.entry_reference.close, 2)} on ${esc(c.entry_reference.date)}</p>
        <p class="meta">Price implies ${pct(c.valuation.implied_growth)} a year · five-year sales growth ${pct(c.valuation.sales_growth_5y)} · newest quarter ${pct(c.valuation.newest_quarter_growth)} · P/E ${num(c.valuation.pe, 1)} against industry ${num(c.valuation.peer_pe, 1)}. ${esc(c.valuation.reconciliation_gap)}.</p>
        ${c.bottom_up_exposure.largest && c.bottom_up_exposure.largest.quote ? `<p class="meta">From the annual report, p${esc(c.bottom_up_exposure.largest.page)}: “${esc(c.bottom_up_exposure.largest.quote)}”</p>` : ""}
        <p class="meta">Expected move: ${esc(c.expected_move_vs_hurdle.expected)}. A 20-session call would need ${num(c.expected_move_vs_hurdle.required_gross_bp_20_sessions, 0)} bp before costs.</p>
        <p class="meta">Wrong if: ${esc(c.what_would_invalidate)}.</p>
        <details><summary>${c.what_is_missing_vs_confirmed_call.length} items missing against a confirmed call</summary><ul class="checks">${c.what_is_missing_vs_confirmed_call.map(m => `<li><b>✗ ${esc(m.item)}</b> <span class="meta">${esc(m.detail)}</span></li>`).join("")}</ul></details></div>`).join("")}</div>`
      : `<p>No exploratory idea this week. Nothing passed the lane's own rules, which is a normal result.</p>`) +
    (log.length ? table("xl", log, [["logged_at", "Logged (IST)", v => esc((v || "").slice(0, 16).replace("T", " "))], ["symbol", "Stock"], ["setup", "Setup", v => esc(S1[v] || v)], ["entry_ref_date", "Entry date"], ["entry_ref_close", "Entry close", N(2)],
      ["cost_bp", "Cost + slippage", (v, r) => num(v + r.slippage_bp, 1) + " bp"], ["net_1d", "1 day", v => bp(v)], ["net_5d", "5 days", v => bp(v)], ["net_20d", "20 days", v => bp(v)], ["liquid_20d", "20 days vs liquid fund", v => bp(v)],
      ["confounded", "Left out because", v => v ? esc(v) : "–"]], r => r.symbol) + `<p class="s">Results are the stock minus the Nifty 500 after cost, assumed slippage and 20% tax on a gain.</p>` : "") +
    (outc.length ? table("xo", outc, [["symbol", "Stock"], ["hold", "Sessions", N(0)], ["exit_date", "Closed"], ["stock_bp", "Stock", v => bp(v)], ["market_bp", "Market", v => bp(v)], ["sector_bp", "Sector", v => bp(v)], ["idio_bp", "Company", v => bp(v)],
      ["sector", "Industry"], ["liquidity", "Traded a day"], ["regime_flags_on", "Warning flags at entry", N(0)], ["style_legs", "Style at entry", styleText], ["style_tilt_bp", "Style tilt", v => v == null ? "–" : bp(v)]], r => r.symbol + r.hold) : "");
}
const cappedList = (id, rows, what) => !(rows || []).length ? "" : `<details class="blocked"><summary>Qualifies but capped · ${rows.length} more name${rows.length === 1 ? "" : "s"} below the ${what} limit</summary>
    <p class="s">These names still meet the list's rules and were left out only because the list is full. They are not calls.${id === "cw" ? "" : " Text flags here have not been read by hand."}</p>` +
  table(id, rows, [["rank", "Rank", (v, r) => `${v} of ${r.qualifying}`], ["symbol", "Stock", (v, r) => `<b>${esc(v)}</b><br><span class="meta">${esc(r.name)}</span>`],
    id === "cw" ? ["checks", "Still missing for a call", v => v.filter(c => !c.ok).map(c => esc(c.item)).join("; ")] : ["reasons", "Why it qualifies", v => v.map(esc).join("<br>")],
    ["to_enter", "What would bring it in"]], r => r.symbol) + "</details>";
function selectivePanel(row, prow, cats) {
  if (!row) return pending("Selective long calls", "run scripts/selective_longs.py");
  const o = JSON.parse(row.body_json), c = o.costs || {}, P = prow ? JSON.parse(prow.body_json) : null;
  const next = sym => (cats || []).find(k => k.symbol === sym);
  const pct = v => v == null ? "–" : (v * 100).toFixed(1) + "%";
  const card = (w, kind) => `<div class="card" style="cursor:default"><span class="st ${kind === "call" ? "Active" : "Watch"}">${kind === "call" ? "Call" : "Watch"}</span>
      <h3>${esc(w.symbol || "")} · ${esc(w.name || "")}</h3><p>${esc(w.setup)}</p><p class="meta">${esc(w.evidence)}</p>
      <p class="meta">Next dated event: ${next(w.symbol) ? `<b>${esc(next(w.symbol).event_date)}</b> ${esc(next(w.symbol).kind)} (NSE, filed ${esc((next(w.symbol).announced_at || "").slice(0, 10))})` : "none dated"} · Review on that date; a watchlist item has no time stop.</p>
      <p class="meta">Wrong if: results or guidance confirm slower growth than the price implies, or a new disclosure gap appears.</p>
      ${w.checks ? `<ul class="checks">${w.checks.map(c => `<li><b>${c.ok ? "✓" : "✗"} ${esc(c.item)}</b> <span class="meta">${esc(plainer(c.detail))} · ${esc(c.verification)}</span></li>`).join("")}</ul>
        <p class="meta"><b>${esc(w.status || "Watchlist")}</b>: ${w.checks.filter(c => !c.ok).length} of ${w.checks.length} checks not met.</p>`
        : w.blocks && w.blocks.length ? `<p class="meta">Not a call because: ${w.blocks.map(esc).join("; ")}</p>` : ""}</div>`;
  const R = P && P.regime, K = P && P.kill_switch, H = P && P.hurdles && P.hurdles["Rs 500 cr+ a day"];
  const core = `<div class="standing"><p class="head">Core and satellite</p>
     <p><b>Core 85-90%: Nifty 500 index fund plus liquid fund / G-sec.</b> Satellite at most 15%, parked in a liquid fund (about 6.5% a year) until a call clears every check.
       Fixed split, rebalanced mechanically. Rules: <span class="nw">SELECTIVE_CALL_POLICY.md</span>.</p>
     ${R ? `<p class="s">Risk throttle: ${R.flags_on} of 4 warning flags on${R.flags_unavailable ? ` (${R.flags_unavailable} not computable yet)` : ""}, so the satellite cap is <b>${pct(R.satellite_gross_cap)}</b>.
       ${Object.entries(R.flags).map(([k, f]) => `${esc(k)}: ${f.on == null ? "not enough data" : f.on ? "<b>ON</b>" : "off"}`).join(" · ")}</p>` : ""}
     ${K ? `<p class="s">Kill switch: satellite drawdown ${pct(K.drawdown)} against a ${pct(K.limit)} limit (${K.tripped ? "<b>TRIPPED: no new calls for a month</b>" : "not tripped"}); ${esc(K.project_kill_check)}.</p>` : ""}
     ${H ? `<p class="s">Bar a call must clear, after 20% short-term gains tax (liquid name, slippage assumed until measured):
       same day <b>${H.same_day.required_gross_bp} bp</b> · 5 sessions <b>${H["5d"].required_gross_bp} bp</b> · 20 sessions <b>${H["20d"].required_gross_bp} bp</b>
       (cost ${H["20d"].cost_bp} bp + slippage ${H["20d"].slippage_bp} bp + the larger of the liquid fund and the Nifty 500's average over the same days).</p>` : ""}</div>`;
  return core + `<div class="standing"><p class="head">Selective long calls (this week) · catalyst sleeve · week of ${esc(o.as_of)}</p>
     <p><b>${o.calls.length ? `${o.calls.length} call${o.calls.length > 1 ? "s" : ""}` : "No high-conviction long call this week — core stays in index/cash."}</b>
       Long-only cash in NSE 500 names; nothing here is an order or a size. A call needs a dated catalyst and a measured surprise or a 2-sigma overreaction with intact fundamentals.</p>
     <p class="s">Every result is measured against the Nifty 500 over the same days, so the index return is already the bar to beat.
       Costs per round trip: same-day exit ${esc(c.same_day_bp)} bp, overnight or longer ${esc(c.delivery_bp)} bp, plus slippage, which is not measured yet, so the true bar is higher.</p>
     <p class="s">History checks: ${esc(o.readings?.test9 || "")} ${esc(o.readings?.test10 || "")}</p></div>` +
    (o.calls.length ? `<div class="cards">${o.calls.map(w => card(w, "call")).join("")}</div>` : "") +
    `<h2>Medium-term watchlist (3-12 months) · not calls · ${o.watch.length}</h2><p class="s">Valuation and filed exposure look interesting, but no catalyst-sleeve setup exists. Kept apart from calls by rule.</p>` +
    (o.watch.length ? `<div class="cards">${o.watch.map(w => card(w, "watch")).join("")}</div>` : `<p>Nothing on the watchlist this week.</p>`) + cappedList("cw", o.capped_watch, "5-name watchlist") +
    `<h2>Avoid for now · ${o.avoid.length}</h2>` +
    (S.avoid = o.avoid, `<table><thead><tr><th>Stock</th><th>Why</th><th>Pledge</th></tr></thead><tbody>${o.avoid.map((a, i) =>
      `<tr class="click" onclick="avoidD(${i})"><td><b>${esc(a.symbol)}</b><br><span class="meta">${esc(a.name)}</span></td><td>${a.reasons.map(esc).join("<br>")}</td>
       <td>${a.pledge_pct == null ? "–" : esc(a.pledge_pct) + "%"}</td></tr>`).join("")}</tbody></table>
     <p class="s">Click a row for the quotes behind each flag. Valuation figures are Screener's restated numbers; promoter pledge is NSE's newest record, and a dash means not known.</p>`) + cappedList("ca", o.capped_avoid, "8-name avoid list") +
    `<h2>Dated events ahead · NSE 500 · ${(cats || []).length}</h2>` +
    ((cats || []).length ? `<table><thead><tr><th>Date</th><th>Stock</th><th>What</th><th>Filed</th></tr></thead><tbody>${cats.map(k => `<tr><td class="nw">${esc(k.event_date)}</td><td><b>${esc(k.symbol)}</b>${k.date_note ? `<br><span class="meta">${esc(k.date_note)}</span>` : ""}</td>
      <td>${esc(k.kind.replace("ex_date: ", "ex-date: ").replace("_", " "))} · <span class="meta">${esc(k.description)}</span></td><td class="nw">${esc((k.announced_at || "–").slice(0, 16).replace("T", " "))}</td></tr>`).join("")}</tbody></table>
      <p class="s">From NSE's board-meeting and corporate-action lists, read every evening. A dated event alone is not a call.</p>` : "<p>No dated events loaded.</p>");
}
function avoidD(i) {
  const a = S.avoid[i], L = {verified: "verified", needs_human_confirmation: "needs your check", false_positive: "false alarm (removed)"};
  const q = (p, side) => `<p class="meta">${esc(side)} (${esc(p.period)}${p.call ? `, call ${esc(p.call.call_date)}` : ""}): “${esc(p.quote)}”${p.call ? ` <a href="${esc(p.call.url)}" target="_blank" rel="noopener">transcript</a>` : ""}</p>`;
  document.getElementById("dbody").innerHTML = `<h2 style="margin-top:4px">${esc(a.symbol)} · ${esc(a.name)}</h2>
    <p>${a.reasons.map(esc).join("<br>")}</p><h3>Quotes behind each flag</h3>` +
    (a.evidence && a.evidence.length ? a.evidence.map(e => `<div class="card" style="cursor:default"><p>${e.metric ? `<b>${esc(e.metric)}</b> · ` : ""}${esc(e.kind)} · <b>${esc(L[e.label] || e.label)}</b></p>
      ${q(e.before, "Before")}${q(e.now, "Now")}<p class="meta">${esc(e.why)}</p></div>`).join("") : "<p>No text-detector flags; valuation reason only.</p>");
  const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false"); d.inert = false;
}
function cardD(i) {
  const c = S.brief.cards[i], a = c.analog_5d || {}, a2 = c.analog_20d || {};
  const band = x => x && x.n >= 3 ? `${x.mean_bp} bp on average (95% band ${x.band_bp[0]} to ${x.band_bp[1]} bp), median ${x.median_bp} bp, rose in ${x.pct_pos}% of ${x.n} cases, worst ${x.worst_bp} bp` : `too few similar cases (n=${x?.n ?? 0})`;
  document.getElementById("dbody").innerHTML = `<div class="st ${esc((c.status || "").split(" ")[0])}">${esc(c.status)}</div><h2 style="margin-top:4px">${esc(c.title)}</h2>
    <dl><dt>Direction</dt><dd>${esc(c.direction)}</dd><dt>Structure</dt><dd>${esc(c.structure)}</dd><dt>Why it might happen</dt><dd>${esc(c.thesis || "")}</dd>
    ${c.analog_5d ? `<dt>Similar past shocks, 5 days</dt><dd>${esc(band(a))}</dd><dt>Similar past shocks, 20 days</dt><dd>${esc(band(a2))}</dd>` : ""}
    <dt>Tested on new data</dt><dd>${esc(c.oos || "not tested")}</dd><dt>Beats trading cost</dt><dd>${c.cost_pass ? "yes" : "no"}</dd>
    <dt>What would prove it wrong</dt><dd>${esc(c.invalidate || "")}</dd>${c.why_blocked ? `<dt>Why blocked</dt><dd>${esc(c.why_blocked)}</dd>` : ""}
    <dt>Other explanation</dt><dd>The market may already be right: past averages are in-sample and every rule is a hypothesis until a disclosure or forward test confirms it.</dd>
    <dt>Evidence</dt><dd>${esc(c.evidence || "")}</dd></dl>`;
  const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false"); d.inert = false;
}

/* ---------- sectors ---------- */
const SECTOR_INDEX = {autos:"Nifty Auto", auto_components:"Nifty Auto", tyres:"Nifty Auto", banks:"Nifty Bank", nbfc:"Nifty NBFC", it_services:"Nifty IT", pharma:"Nifty Pharma",
  fmcg:"Nifty FMCG", metals:"Nifty Metal", real_estate:"Nifty Realty", oil_marketing:"Nifty Oil & Gas", upstream_oil:"Nifty Oil & Gas", city_gas:"Nifty Oil & Gas", power:"Nifty Power",
  chemicals:"Nifty Chemicals", cement:"Nifty Cement", capital_goods:"Nifty Capital Goods", consumer_durables:"Nifty Consumer Durables", paints:"Nifty Consumer Durables",
  defence:"Nifty India Defence", hotels:"Nifty India Tourism", aviation:"Nifty India Tourism", capital_markets:"Nifty Capital Markets", insurance:"Nifty Insurance", railways:"Nifty India Railways PSU",
  agri_inputs:"Nifty Rural", logistics:"Nifty Mobility"};
async function sectors() {
  const [rules, mem, heatRows, sens, sl] = await Promise.all([S.rules || api("rules"), S.memv || api("members_val"), api("sector_heat"), api("sensitivity"), S.slinks || api("sector_links")]);
  S.slinks = sl;
  S.rules = rules; S.memv = mem;
  const SG = {positive: 1, negative: -1, mixed: 0}, direct = rules.filter(r => r.path === "direct");
  const secs = [...new Set(direct.map(r => r.sector))];
  const DRVS = Object.entries(direct.reduce((a, r) => (a[r.driver] = (a[r.driver] || 0) + 1, a), {})).sort((a, b) => b[1] - a[1]).map(x => x[0]).slice(0, 11);
  const SERIES = {brent: "BRENT_FUT", inr_usd: "USDINR", us10y: "US10Y_YIELD", global_risk_off: "US_VIX", dxy: "DXY", gold: "GOLD_FUT", natgas: "NATGAS_FUT"};
  // knock-on: driver A moves driver B (macro chain), B has a direct rule for the sector; shown only where A has no direct rule there
  const chains = rules.filter(r => r.path === "macro_chain" && SG[r.direction]);
  const cellOf = (d, sec) => {
    const r = direct.find(x => x.driver === d && x.sector === sec);
    if (r) return {sg: SG[r.direction], kind: "direct", how: r.channel};
    for (const c of chains.filter(c => c.driver === d)) {
      const r2 = direct.find(x => x.driver === c.sector.slice(7) && x.sector === sec && SG[x.direction]);
      if (r2) return {sg: SG[c.direction] * SG[r2.direction], kind: "indirect", how: `via ${Hn(r2.driver)}`};
    }
    return null;
  };
  const meas = (d, sec) => sens.find(t => t.driver_series === SERIES[d] && t.target === SECTOR_INDEX[sec] && t.n_train >= 8);
  const rows = secs.map(sec => ({sector: sec, ix: heatRows.find(h => h.index_name === SECTOR_INDEX[sec]), stocks: mem.filter(m => m.rule_sector === sec).length}))
    .sort((a, b) => (b.ix?.r20 ?? -9) - (a.ix?.r20 ?? -9));
  const td = (d, sec) => {
    const c = cellOf(d, sec), m = meas(d, sec);
    const cls = !c ? "" : c.sg === 0 ? "mx" : (c.sg > 0 ? "pos" : "neg") + (c.kind === "indirect" ? " ind" : "");
    const tip = `${Hn(sec)} when ${Hn(d)} rises: ${!c ? "no rule" : c.sg > 0 ? "expected to rise" : c.sg < 0 ? "expected to fall" : "mixed"}${c ? ` (${c.kind}, ${c.how})` : ""}` +
      (m ? `. Measured before 2025: ${num(m.mean_train_bp, 0)} bp vs Nifty 50 over 5 days after a 2-sigma rise, n ${m.n_train}` : "");
    return `<td class="hm ${cls}" title="${esc(tip)}">${!c ? "" : c.sg > 0 ? "▲" : c.sg < 0 ? "▼" : "±"}${m ? `<small>${m.mean_train_bp > 0 ? "+" : ""}${num(m.mean_train_bp, 0)}</small>` : ""}</td>`;
  };
  const ret = v => v == null ? `<td class="hm"></td>` : `<td class="hm ${v > 0 ? "pos" : v < 0 ? "neg" : ""} ret" style="--a:${Math.min(1, Math.abs(v) / 0.08).toFixed(2)}">${(v * 100).toFixed(1)}%</td>`;
  document.getElementById("mkt").innerHTML = `<h2>Sectors · what moves them and how they did</h2>
    <p class="s">Each cell: what the rules expect when that driver <b>rises</b>. ▲ rises, ▼ falls, solid = direct rule, pale = knock-on through another driver. Small number = measured average move vs Nifty 50 over 5 days after a 2-sigma rise, before 2025 (only where n ≥ 8; in-sample, not admitted). Hover a cell for the mechanism; click a row for its stocks.</p>
    <div class="hmwrap"><table class="hmap"><thead><tr><th>Sector</th>${DRVS.map(d => `<th><span>${esc(Hn(d))}</span></th>`).join("")}<th>1 day</th><th>20 days</th></tr></thead><tbody>${
      rows.map(r => `<tr class="click" data-sec="${esc(r.sector)}"><th>${esc(Hn(r.sector))} <small>${r.stocks}</small></th>${DRVS.map(d => td(d, r.sector)).join("")}${ret(r.ix?.r1)}${ret(r.ix?.r20)}</tr>`).join("")}</tbody></table></div>
    <p class="s">Rules are hypotheses: ${direct.filter(r => r.disclosure).length} of ${direct.length} direct rules name a filing. Returns use each sector's proxy NSE index.</p><div id="mktold"></div>`;
  document.querySelectorAll("#mkt .hmap tbody tr").forEach(tr => tr.onclick = () => secD(tr.dataset.sec));
  const keep = document.getElementById("mkt").innerHTML;
  await mkt(); document.getElementById("mkt").innerHTML = keep.replace('<div id="mktold"></div>', document.getElementById("mkt").innerHTML);
  document.querySelectorAll("#mkt .hmap tbody tr").forEach(tr => tr.onclick = () => secD(tr.dataset.sec));
  const fs = await api("factor_summary").catch(() => []);
  if (Array.isArray(fs) && fs.length) document.getElementById("mkt").insertAdjacentHTML("beforeend", factorBlock(fs));
}
const FACTOR_NAME = {"MOM_12_1": "Momentum (12-1 months)", "LOWVOL": "Low volatility", "REV_1M": "1-month reversal", "ILLIQ": "Illiquidity (low traded value)"};
/* point-in-time NIFTY 500 factor returns (factor_returns.py): descriptive long-minus-short quintile series, gross, never a strategy */
function factorBlock(fs) {
  const by = {}; fs.forEach(r => (by[r.factor] ||= {})[r.period] = r);
  const cell = r => r ? `${r.ann_mean > 0 ? "+" : ""}${num(r.ann_mean * 100, 1)}% <small>t ${num(r.t, 1)}</small>` : "–";
  const rows = Object.keys(FACTOR_NAME).filter(f => by[f]).map(f => ({ f, all: by[f].all, y: by[f].last_252, q: by[f].last_63 }));
  return `<h2>Style factors · NIFTY 500 as it was on each date</h2>
    <p class="s">Top fifth minus bottom fifth of the members on each month-end (former members included), equal weight, gross of cost, as an annual rate. These describe where returns came from; they are not trades (shorts are outside the mandate) and nothing is selected on them. Value, size and quality are missing: no point-in-time share counts or book values are stored. Run ${esc((fs[0].run_at || "").slice(0, 16).replace("T", " "))}.</p>` +
    table("fac", rows, [["f", "Factor", v => esc(FACTOR_NAME[v])], ["all", "Since Feb 2020", cell], ["y", "Last 12 months", cell], ["q", "Last 3 months", cell]]);
}
function analogBlock(id, rows) {
  if (!rows.length) return "";
  const DRV = {BRENT_FUT: "Crude oil", USDINR: "USD/INR", US10Y_YIELD: "US 10Y yield", US_VIX: "US VIX", DXY: "Dollar index", GOLD_FUT: "Gold", NATGAS_FUT: "Natural gas", COPPER_FUT: "Copper"};
  return `<h2>How similar past shocks played out</h2><p class="s">Sector index minus Nifty 50 over the 5 sessions after past moves of the same size, direction and market mood. History only: not a tested signal, nothing here passed the rules.</p>` +
    table(id, rows, [["driver_series", "Move", (v, r) => `${esc(DRV[v] || v)} ${r.sign > 0 ? "up" : "down"}${r.size_bucket === "3+" ? " sharply" : ""}`],
      ["vix_regime", "Market mood", v => v === "vix_high" ? "nervous" : "calm"], ["sector_index", "Sector index"], ["n", "Times", N(0)],
      ["mean_bp", "Avg 5 days", v => v == null ? "–" : `${v > 0 ? "+" : ""}${(v / 100).toFixed(1)}%`],
      ["band_lo_bp", "95% range of the avg", (v, r) => v == null ? "–" : `${(v / 100).toFixed(1)}% to ${(r.band_hi_bp / 100).toFixed(1)}%`], ["pct_up", "% up", N(0)],
      ["m1", "Path: 1 · 2 · 5 · 10 · 20 days", (v, r) => [r.m1, r.m2, r.mean_bp, r.m10, r.m20].map(x => x == null ? "–" : `${x > 0 ? "+" : ""}${(x / 100).toFixed(1)}`).join(" · ") + "%"]]) +
    `<p class="s">Path = the average move after 1, 2, 5, 10 and 20 sessions over the same past shocks (later windows can have fewer cases). It shows how fast a move built up; no "best lag" is picked from it.</p>`;
}
async function secD(sec) {
  const m = S.memv.filter(x => x.rule_sector === sec).sort((a, b) => (b.mcap_cr ?? 0) - (a.mcap_cr ?? 0)), rs = S.rules.filter(r => r.sector === sec);
  document.getElementById("dbody").innerHTML = `<h2>${esc(Hn(sec))} · ${m.length} stocks</h2>` +
    table("sm", m, [["symbol", "Stock", (v, r) => `<a href="#" onclick="event.stopPropagation();openCompany('${esc(r.isin)}');return false">${esc(v)}</a>`], ["name_current", "Company"], ["tier", "Tier", N(0)],
      ["mcap_cr", "Mkt cap (Rs cr)", N(0)], ["pe", "P/E", N(1)], ["peer_pe", "Industry P/E", N(1)], ["roce", "ROCE %", N(1)]], r => r.symbol) +
    (() => { const sl = (S.slinks || []).filter(l => l.from_sector === sec || l.to_sector === sec);
       return sl.length ? `<h2>Supply chain (hypotheses)</h2><p>${sl.map(l => l.from_sector === sec ? `Feeds demand for <b>${esc(Hn(l.to_sector))}</b> (${esc(l.channel)})` : `Driven by <b>${esc(Hn(l.from_sector))}</b> (${esc(l.channel)})`).join("<br>")}</p>` : ""; })() +
    `<h2>Mechanisms</h2>` + table("sr", rs, [["driver", "Driver", v => esc(Hn(v))], ["direction", "Direction"], ["channel", "How"], ["speed", "Speed"], ["disclosure", "Evidence", v => v ? esc(v) : badge("hypothesis", "hypothesis")]]) +
    `<p class="s">Valuation from Screener's restated statements and the latest close: for screening, never for back-tests.</p>` +
    analogBlock("sa", await api("analog_sector", sec));
  const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false"); d.inert = false;
}

/* ---------- forward scorecard ---------- */
/* test #16: counts only until the declared read point; outcome statistics appear only once it is reached */
function surpriseSection(sx) {
  const d = sx[0];
  if (!d) return "";
  const ex = Object.entries(JSON.parse(d.excluded_json || "{}")), st = JSON.parse(d.stats_json || "{}");
  return `<h2>Revenue surprise test · #${d.test_id} · ${d.status === "accumulating" ? `collecting ${d.n_scored} of 150 events` : esc(d.status)}</h2>
    <p class="s">Declared ${esc(d.declared_at.slice(0, 16).replace("T", " "))} IST, before any event. Does revenue above the archived analyst consensus lead to a 5-session gain vs the Nifty 500, after cost? Only filings after the declaration count. Until 150 events (40 liquid beats) only counts are shown, so nobody reads the result early.</p>
    <div class="strip">${[["Filings since declared", d.n_events], ["Scored", d.n_scored], ["Liquid beats (+2%)", d.n_beat_liquid], ["Left out: split, demerger etc.", d.n_confounded]].map(([k, v]) => `<div class="tile" style="cursor:default"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("")}</div>
    ${ex.length ? `<p class="s">Not scored: ${ex.map(([k, v]) => `${esc(k.replace(/^(excluded|pending): /, ""))} ${v}`).join(" · ")}</p>` : ""}
    ${d.status !== "accumulating" ? `<p class="s">Spearman ${esc(st.rho)} (one-sided p ${esc(st.p_one_sided)}); beats: mean net ${esc(st.beat_mean_net_bp)} bp, t ${esc(st.beat_t_date_clustered)} over ${esc(st.beat_dates)} entry dates.</p>` : ""}`;
}
function thesisSection(th) {
  const by = Object.values(th.reduce((a, r) => { (a[r.thesis_id] ||= {id: r.thesis_id, symbol: r.symbol, side: r.side, version: r.version, opened: r.opened_at, statement: r.statement, items: {}}).items[r.item] = r; return a; }, {}));
  const V = {holds: "holds", breaks: "<b>breaks</b>", flag: "flag: check", pending: "waiting", info: "", "n/a": "–"};
  const c = (t, k) => { const r = t.items[k]; return r ? `${V[r.verdict] ?? esc(r.verdict)}${V[r.verdict] ? " · " : ""}${esc(r.observed)}` : "–"; };
  const breaks = th.filter(r => r.verdict === "breaks").length;
  return `<h2>Theses · ${by.length} tracked · ${breaks ? breaks + " assumption(s) broken" : "no assumption broken yet"}</h2>
    <p class="s">Each watch or avoid name keeps a written thesis that is never edited: a change on the screen adds a new version. Every evening its assumptions are checked against
      only what was filed or priced after the thesis was written. Results growth stands in for the cash-flow growth the price implies. A new detector flag is a prompt to read, not a verdict.</p>` +
    (by.length ? table("thesis", by, [["symbol", "Stock"], ["side", "List", v => v === "watch" ? "Watch" : "Avoid"], ["version", "Version", v => "v" + v],
      ["opened", "Written", v => esc((v || "").slice(0, 10))], ["r", "Results vs what the price implies", (v, t) => c(t, "results")],
      ["p", "Price", (v, t) => t.side === "watch" ? c(t, "price") : "–"], ["g", "New disclosure gaps", (v, t) => c(t, "new_gap")], ["l", "Promoter pledge", (v, t) => c(t, "pledge")], ["fl", "Filings since opened", (v, t) => c(t, "filings")],
      ["k", "Next dated event", (v, t) => c(t, "catalyst")], ["x", "Since written", (v, t) => c(t, "vs_index")]], t => t.id)
      : "<p>No theses yet: the tracker runs after the evening screen.</p>");
}
function reviewSection(rv) {
  if (!rv.length) return "";
  const V = {"reading holds": "The card's reading holds", "reading weak": "The card's reading is weak", "reading wrong": "The card's reading is wrong"};
  const li = (b, s) => b.claims.filter(x => x.stance === s).map(x => `<li>${esc(x.claim)} <span class="s">(${x.evidence.map(e => esc(e.doc_id.replace(/_[0-9a-f]{8}$/, "").replace(/^(BSE|NSE)_/, "").replace(/_/g, " ")) + " p" + esc(e.page_no)).join("; ")})</span></li>`).join("");
  return `<h2>Counter-arguments to the cards · ${rv.length}</h2>
    <p class="s">Claude is asked to argue against one card at a time. Every quote was matched to its page and was public on the review date. The argument is still an opinion and needs your reading; it never changes a card by itself.</p>` +
    rv.map(r => { const b = JSON.parse(r.body); return `<details><summary><b>${esc(r.symbol)}</b> ${esc(b.card || "")} card, as of ${esc(r.as_of)}: ${esc(V[r.verdict] || r.verdict)} (${esc(r.n_quotes)} quotes checked)</summary>
      <h3>Against the card</h3><ul>${li(b, "against")}</ul><h3>For the card</h3><ul>${li(b, "for")}</ul><h3>Why the market may be right</h3><p>${esc(b.market_is_right)}</p><h3>What would change this view</h3><p>${esc(b.what_would_change_my_mind)}</p></details>`; }).join("");
}

async function score() {
  const [sc, rec, watch, pl, pol, ss, dq, gm, bh, pa, sl, th, sx, rv, xs, xl, xo] = await Promise.all([api("scorecard"), api("forward_recent"), api("watchlist"), api("paper_long"),
    api("policy"), api("surprise_summary"), api("detector_quality"), api("guidance_measured"), api("backtest_harness"), api("paper_attribution"), api("slippage_assumption"), api("thesis_latest"), api("surprise_test"), api("agent_reviews"), api("exploratory"), api("exploratory_log"), api("exploratory_outcome")]);
  const P = pol[0] ? JSON.parse(pol[0].body_json) : {}, bp = v => v == null ? "waiting" : `${v > 0 ? "+" : ""}${num(v, 0)} bp`;
  const wname = t => t.startsWith("spread:") ? t.slice(7).split("-").map(Hn).join(" minus ") : Hn(t) + " vs Nifty 500";
  // one row per source + driver, horizons side by side
  const piv = Object.values(sc.reduce((a, r) => { const k = r.source + "|" + r.driver; (a[k] ||= {source: r.source, driver: r.driver})["h" + r.horizon_d] = r; return a; }, {}));
  const cell = r => !r ? "–" : r.evaluated ? `${(r.hit_rate * 100).toFixed(0)}% of ${r.evaluated}${r.sessions ? ` (${r.sessions} session${r.sessions > 1 ? "s" : ""})` : ""} · avg ${num(r.mean_net_bp, 0)} bp · worst ${num(r.worst_net_bp, 0)} bp` : `${r.registered} waiting`;
  const ev = sc.reduce((a, r) => a + r.evaluated, 0), reg = sc.reduce((a, r) => a + r.registered, 0);
  document.getElementById("score").innerHTML =
    `<p class="s">Every flagged event is written down <b>before</b> its outcome exists, then scored when the 1, 5 and 20 trading-day windows close: sector basket minus Nifty 500, net of two futures round trips. This is the only test that cannot be overfitted. Nothing is promoted until a hypothesis has at least 20 independent forward events that beat cost.</p>
     <div class="strip" style="padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px">${tile("Predictions registered", reg, "since tracking began")}${tile("Scored so far", ev, "windows that have closed")}${tile("Promoted", 0, "needs 20 forward events net of cost")}</div>` +
    `<h2>Selective long calls · paper log · ${pl.filter(r => r.kind === "call").length} calls, ${pl.filter(r => r.kind === "watch").length} watch</h2>
     <p class="s">Every call and watch item is written down with its entry reference (last close before the screen) before anything happens. Paper only: no orders. Zero calls is a valid week.</p>` +
    `<p class="s">History behind these: buying after a results drop of 2 sigma or more lost to the index (no edge); the drift after a results jump faded after 2024 (unconfirmed). Neither is a basis for a call. Costs: same-day 4 bp (unverified), delivery 22.2 bp plus unmeasured slippage.</p>` +
    (pl.length ? table("pl", pl, [["logged_at", "Logged (IST)", (v, r) => esc((v || r.logged_on).replace("T", " ").slice(0, 16))], ["symbol", "Stock"], ["status", "Status", (v, r) => esc(v || (r.kind === "call" ? "Call" : "Watch"))], ["trigger", "Why"], ["holding_mode", "Hold", (v, r) => esc(v || r.horizon)],
      ["entry_ref_date", "Entry ref date"], ["entry_ref_close", "Entry ref close", N(2)], ["cost_bp", "Cost bp", N(1)], ["catalyst", "Catalyst"], ["invalidate", "Wrong if"]], r => r.symbol)
      : `<p>No calls and no watch items logged yet.</p>`) +
    exploratorySection(xs[0], xl, xo) +
    `<h2>Results by setup type · ${(P.scorecard || []).length}</h2><p class="s">Hit rate and after-tax result per setup, counted only once 20 sessions have passed. A setup is not judged or dropped until it has 20 outcomes.</p>` +
    table("setups", P.scorecard || [], [["setup", "Setup"], ["kind", "Type", v => v === "call" ? "Call" : "Watch"], ["logged", "Logged", N(0)], ["scored_20d", "Scored", N(0)],
      ["hit_rate", "Hit rate", v => v == null ? "–" : (v * 100).toFixed(0) + "%"], ["mean_net_after_tax_bp", "Mean after tax", v => bp(v)], ["worst_bp", "Worst", v => bp(v)], ["verdict", "Verdict"]], r => r.setup) +
    `<h2>Registered setups after every cost · ${bh.length ? "both closed under your policy" : "not run"}</h2>
     <p><b>Neither post-results setup is a basis for calls.</b> Buying after a drop loses to the index; the jump effect lived in names below your liquidity floor and leaves about +16 bp a trade after cost and tax.</p>
     <p class="s">The two declared post-results tests re-run under your policy: only names trading at least Rs 35 cr a day, round-trip cost 22.2 bp, slippage by liquidity
       (assumed, and on the low side here because traded value stands in for delivery value), 20% short-term gains tax. "Gains taxed alone" taxes every winner and offsets no loser, the one-call view;
       "losses offset" is the book view. Slices by liquidity and market mood are description, not new tests. Before 2025 = test period, from 2025 = holdout.</p>` +
    table("bh", bh, [["setup", "Setup", v => v.startsWith("post_results_overreaction") ? "Buy after a results drop" : "Buy after a results jump"], ["slice", "Slice"],
      ["split", "Period", v => v === "train" ? "before 2025" : "from 2025"], ["n", "Events", N(0)], ["vs_index_offset_mean_bp", "vs index, losses offset", v => bp(v)],
      ["vs_index_mean_bp", "vs index, gains taxed alone", v => bp(v)], ["vs_index_median_bp", "Median", v => bp(v)], ["t", "t", N(2)],
      ["hit_rate", "Beat index", v => v == null ? "–" : (v * 100).toFixed(0) + "%"], ["vs_liquid_mean_bp", "vs liquid fund", v => bp(v)]], r => r.setup + r.slice + r.split) +
    `<h2>Shadow avoid book · research only, no trades · ${(P.shadow_avoid || []).length}</h2>
     <p class="s">The avoid list tracked as if sold, to test the disclosure-gap flags: positive means the stock lagged the Nifty 500 after it was flagged. No shares are sold short, because the mandate is long-only.</p>` +
    table("shadow", P.shadow_avoid || [], [["symbol", "Stock"], ["verified", "Reason", v => v ? "verified flag" : "valuation / unconfirmed flags"], ["entry_ref_date", "From"],
      ["gap_1d_bp", "1 day", v => bp(v)], ["gap_5d_bp", "5 days", v => bp(v)], ["gap_20d_bp", "20 days", v => bp(v)]], r => r.symbol) +
    thesisSection(th) + reviewSection(rv) + surpriseSection(sx) +
    (P.kill_switch ? `<h2>Kill criteria</h2><p>Satellite drawdown ${(P.kill_switch.drawdown * 100).toFixed(1)}% against a -10% limit (${P.kill_switch.tripped ? "<b>tripped</b>" : "not tripped"}).
      ${esc(P.kill_switch.project_kill_check)}. Overrides logged: ${P.kill_switch.overrides}. After 6 months or 20-30 outcomes, if the satellite has not beaten the liquid-fund and index bar after cost and tax, it stops and the money goes passive.</p>` : "") +
    `<h2>Where a surprise is actually measured</h2><p class="s">Base rates are only meaningful where the expectation is known. Everything else is shown as unmeasured or date-only.</p>` +
    table("ss", ss, [["layer", "Layer"], ["event_type", "Event", v => esc(String(v).replace(/_/g, " "))], ["n", "Rows", N(0)], ["n_measured", "With surprise", N(0)], ["label", "Status"], ["note", "Note"]], r => r.event_type) +
    `<h2>Management guidance vs what was filed · ${gm.length}</h2><p class="s">Targets taken from earnings calls by a text rule, compared only with results filed after the target was public. Hand-checked rows are marked. The text rule is frozen: its last version got all five unseen rows it kept wrong, so nothing here feeds an idea.</p>` +
    table("gm", gm, [["symbol", "Stock"], ["fy", "FY"], ["value_text", "Guided"], ["actual", "Filed growth %", N(1)], ["surprise_pp", "Surprise (pts)", N(1)],
      ["hand_label", "Hand check", v => v === "correct" ? "correct" : v === "wrong_value" ? "wrong number parsed" : "–"]], r => r.symbol) +
    `<h2>How often each text detector is wrong</h2><p class="s">Two separate counts. Claude's reading is provisional and never makes a detector usable; only your labels from the label worksheet do (at least 20 labels and at most 20% wrong).</p>` +
    table("dq", dq, [["detector", "Detector", v => esc(String(v).replace(/^gap\./, "").replace(/[._]/g, " "))], ["n_labelled", "Claude read", N(0)],
      ["fpr", "Claude: wrong", v => v == null ? "–" : (v * 100).toFixed(0) + "%"], ["op_n", "Your labels", v => v == null ? "0" : num(v, 0)],
      ["op_fpr", "Yours: wrong", v => v == null ? "–" : (v * 100).toFixed(0) + "%"], ["op_status", "Status", v => v === "usable with spot checks" ? "usable with spot checks" : "needs your check"]], r => r.detector) +
    `<h2>Where results came from · closed paper outcomes</h2>` +
    (pa.some(r => r.status === "closed") ? table("pa", pa.filter(r => r.status === "closed"), [["symbol", "Stock"], ["kind", "Type"], ["hold", "Sessions", N(0)], ["stock_bp", "Stock", v => bp(v)],
      ["market_bp", "Market", v => bp(v)], ["sector_bp", "Sector", v => bp(v)], ["idio_bp", "Company", v => bp(v)], ["net_after_tax_bp", "Beat index after cost and tax", v => bp(v)], ["vs_liquid_bp", "Beat liquid fund (6.5% a year assumed)", v => bp(v)],
      ["style_legs", "Style legs at entry", styleText],
      ["style_tilt_bp", "Style tilt", v => v == null ? "–" : bp(v)]], r => r.symbol + r.hold) +
      `<p class="s">Style tilt adds up the price factors' long-short returns over the same sessions, signed by the legs the stock sat in at entry. It is shown beside the split, not taken out of it: a leg is not a fitted beta, and style overlaps with sector.</p>`
      : `<p>${esc((pa[0] || {}).status || "Attribution not run yet")}. Each closed outcome will split into market (Nifty 500), sector (same-industry peers) and company, before and after cost and tax.</p>`) +
    `<h2>Slippage used in every hurdle</h2><p class="s">Assumed, not measured: there are no fills yet. Liquidity history by delivery value starts 15 Dec 2026, so backtests use traded value, which assigns slippage on the low side.</p>` +
    table("sl", sl, [["bucket", "Daily delivery value"], ["slippage_bp", "Assumed", v => num(v, 0) + " bp"], ["measured_bp", "Measured", v => v == null ? "not yet" : num(v, 0) + " bp"]], r => r.bucket) +
    `<h2>Tracked on future events only</h2><p class="s">Found in a search of past data, then written down. Past data can no longer prove them; only shocks after the registration date count. The verdict uses test #36: an event is left out when a company in the basket had a demerger, split, bonus, rights issue or buyback date inside the five days.</p>` +
    (watch.length ? table("wl", watch, [["driver", "When this moves sharply", v => esc(Hn(v))], ["target", "Expect", (v, r) => esc(`${wname(v)} ${r.expected_sign > 0 ? "to rise with it" : "to fall"}`)],
      ["registered_on", "Since"], ["scored", "Scored", (v, r) => v ? `${v} of ${r.registered}` : "no shock yet"],
      ["hit_rate", "Hit rate", v => v == null ? "–" : (v * 100).toFixed(0) + "%"], ["mean_net_bp", "Avg net (bp)", N(0)], ["worst_net_bp", "Worst (bp)", N(0)],
      ["decision", "Verdict (5 days, needs 15)", (v, r) => v ? badge(v === "watching" ? `watching ${r.decision_n}/15` : v, v === "passed" ? "verified" : v === "failed" ? "bad" : "inferred") : "–"]], r => r.target) : "") +
    `<h2>Track record by driver</h2><p class="s">Each cell: share that went the expected way, net of cost, once the window closed. Predictions starting in the same session move together, so the number of sessions, not of predictions, says how much evidence there is.</p>` + table("sc", piv, [["source", "Source", v => esc(v === "rule" ? "rule hypothesis" : v === "post_hoc" ? "forward-only" : v)], ["driver", "Driver", v => esc(Hn(v))],
      ["h1", "Next day", v => cell(v)], ["h5", "5 days", v => cell(v)], ["h20", "20 days", v => cell(v)]]) +
    `<h2>Latest predictions</h2>` + table("fr", rec, [["registered_at", "Registered", v => esc((v || "").slice(0, 16).replace("T", " "))], ["driver", "Driver", v => esc(Hn(v))], ["target", "Sector", v => esc(Hn(v))],
      ["expected_sign", "Expected", v => v > 0 ? "outperform" : v < 0 ? "underperform" : "unclear"], ["horizon_d", "Days", N(0)], ["start_date", "From"], ["net_of_cost_bp", "Net (bp)", N(0)], ["hit", "Hit", v => v == null ? "pending" : v ? "yes" : "no"],
      ["suppressed_reason", "Counted", v => v ? `<span class="meta">no: ${esc(v.startsWith("secondary") ? "another driver leads this headline" : v.startsWith("ambiguous") ? "drivers in this headline disagree" : v.startsWith("duplicate") ? "duplicate from this headline" : /^(not a repo|headline is not)/.test(v) ? "headline misread" : "registered too late")}</span>` : "yes"]], r => r.pred_id);
}

/* ---------- audit / health ---------- */
async function audit() {
  await Promise.all([health(), board(), feed()]);
  const [jobs, tc, tr, tf, tfr, treg, alc, scov, lbl, disk] = await Promise.all(["jobs", "trial_counts", "trials", "text_flags", "text_flag_rate", "test_registry", "alignment_counts", "said_coverage", "label_backlog", "storage"].map(n => api(n)));
  const fr = tfr[0] || {};
  document.getElementById("jobs").innerHTML = `<h2>Worker jobs</h2>` + table("jb", jobs, [["job", "Job"], ["last_ok", "Last success"], ["last_end", "Last run"], ["fails", "Fails in a row", N(0)], ["next_due", "Next due"], ["message", "Last message", v => `<details><summary>${esc(String(v ?? "–").replace(/[{}"\\]/g, "").replace(/_/g, " ").slice(0, 60))}</summary>${esc(v)}</details>`]], r => r.job);
  const cx = await api("corrections").catch(() => []);
  if (Array.isArray(cx)) document.getElementById("jobs").innerHTML += `<h2>Data corrections · ${cx.length}</h2><p class="s">Every change made by hand to stored data, written when it was made (scripts/corrections.py). Nothing is deleted without a backup named here.</p>` +
    (cx.length ? table("cx", cx, [["made_at", "When", v => esc((v || "").slice(0, 16).replace("T", " "))], ["tbl", "Table"], ["action", "Action"], ["n_rows", "Rows", N(0)], ["reason", "Why", v => esc(String(v ?? "").replace(/_/g, " "))], ["backup", "Backup", v => esc(String(v ?? "").replace("init_db.py", "database builder"))]]) : "<p>None yet.</p>");
  document.getElementById("auditx").innerHTML = `<h2>Hypothesis search · trials logged</h2>` + table("tc", tc, [["run_id", "Run"], ["n", "Trials", N(0)], ["t_over_3", "|t| > 3", N(0)], ["bh_pass", "BH p < 0.05", N(0)], ["forward_watch", "Forward watch", N(0)], ["admitted", "Admitted", N(0)]]) +
    `<h2>Strongest 200 trials (in-sample p)</h2>` + table("trl", tr, [["trial_id", "Trial"], ["n_train", "n", N(0)], ["mean_train_bp", "Mean bp", N(0)], ["t_train", "t", N(2)], ["p_bh", "BH p", N(3)], ["n_hold", "n hold", N(0)], ["mean_hold_bp", "Hold bp", N(0)], ["mechanism", "Rule"], ["reasons", "Failed gates"]], r => r.trial_id) +
    `<h2>What management said on calls · coverage by sector</h2><p class="s">Figures read automatically from earnings-call transcripts. Every one needs a human check; measured precision about 0.8 (16 of 20). Label sheet: outputs/exposure_disclosure_label_sample_2026-12-16.csv.</p>` +
    (scov.length ? table("scov", scov, [["sector", "Sector", v => esc(Hn(v))], ["names", "Companies", N(0)], ["figures", "Figures", N(0)], ["export_share", "Export share", N(0)], ["floating", "Floating rate", N(0)], ["raw_material", "Raw material", N(0)]], r => r.sector) : `<p class="s">No figures yet.</p>`) +
    `<h2>Waiting for a human · label sheets</h2><p class="s">Each sheet is a seeded sample a person marks y or n. Until it is labelled, the precision of that detector is unmeasured and everything it finds stays "needs human confirmation". File and column names are shown exactly as they appear in the spreadsheets, so you can find them.</p>` +
    (lbl.length ? table("lbl", lbl, [["family", "Sheet", v => esc(String(v).replace(/_/g, " "))], ["open", "Still to label", N(0)], ["labelled", "Labelled", N(0)], ["rows", "Rows", N(0)], ["decides", "What the labels measure"], ["file", "File (column)", (v, r) => `${esc(v)} <span class="s">(${/^is_real_gap/.test(r.label_column) ? "mark each gap real or not, y or n" : /^hand_checked/.test(r.label_column) ? "marked as each report is checked by hand" : esc(String(r.label_column).replace(/_/g, " "))})</span>`]], r => r.family) : `<p class="s">No label sheets yet.</p>`) +
    `<h2>Pre-declared tests (declaration stored before any outcome is computed)</h2>` +
    (treg.length ? table("treg", treg, [["test_id", "#"], ["name", "Test"], ["declared_at", "Declared"], ["run_at", "Run"], ["n", "n", N(0)], ["verdict", "Verdict"],
      ["result", "Primary result", v => testPrimary(v)]], r => r.test_id) : pending("Test registry", "no test declared yet")) +
    `<h2>Disk</h2><p class="s">Each full rebuild keeps a copy of the old database in data/backups (about 0.8 GB). Nothing here is deleted automatically; pruning backups is the operator's decision.</p>` +
    `<p class="s">Very large replies can be cut off when a script sends many requests at once. A bare test connection on this PC loses them too, so the cause is the PC's own networking; security software is a guess that has not been tested. In Chrome, 168 requests over 8 tabs had no failure, and pages retry for about 15 seconds.</p>
     <p class="s">Company call recordings are transcribed on this PC with Whisper and measured with Praat, at no cost. Wispr Flow is the operator's dictation and meeting-notes app and is not used for company calls.</p>
     <p class="s">Stored stock returns are compared with NSE's own files every Sunday at 08:30 (job: price audit). New faults are listed in its message and are never repaired automatically.</p>` +
    (disk.length ? table("disk", disk, [["path", "Folder"], ["bytes", "Size (GB)", v => num(v / 1e9, 2)], ["files", "Files", N(0)], ["measured_at", "Measured"]], r => r.path) : `<p class="s">Not measured yet (worker job 06:20).</p>`) +
    `<h2>Concall timeline alignment (NSE transcript timestamps)</h2>` + (alc.length ? table("alc", alc, [["status", "Status", v => badge(v)], ["n", "Calls", N(0)], ["with_call_date", "Printed call date", N(0)]], r => r.status) : "") +
    `<h2>Concall text flags (|z| ≥ 2 vs own prior calls; needs human confirmation)</h2>` +
    (fr.tests ? `<p class="s">${fr.flags} flags from ${fr.tests} call-measure tests = ${num(100 * fr.flags / fr.tests, 1)}%. Pure chance gives about 4.6% at |z| ≥ 2, so as a set these flags are not distinguishable from noise: treat them as a reading list, one call at a time. Scale = larger of the company's own spread and the typical spread across companies.</p>` : "") + (tf.length ? table("tfl", tf, [["symbol", "Stock"], ["call_month", "Month"], ["metric", "Metric"], ["value", "Value", N(2)], ["prior_mean", "Own prior mean", N(2)], ["z", "z", N(1)], ["n_prior", "Prior calls", N(0)]], r => r.call_id) : pending("Text flags", "need 3 prior calls per company; extraction runs nightly"));
}

/* ---------- markets & sectors ---------- */
const heat = v => v == null ? "–" : `<span style="color:${v > 0 ? "var(--ok)" : v < 0 ? "var(--bad)" : "inherit"}">${(v * 100).toFixed(1)}%</span>`;
heat.n = 1;
async function mkt() {
  const [px, sec, macro] = await Promise.all(["market_px", "sector_heat", "macro"].map(n => api(n)));
  const pick = ids => macro.filter(r => ids.some(i => r.series_id === i));
  const key = pick(["CPI_ALLINDIA_COMBINED_YOY", "IIP22.GENERAL_YOY", "TBILL_91D_CUTOFF_YIELD", "TBILL_364D_CUTOFF_YIELD", "CALLMONEY_MAX", "FXRES_TOTALRESERVESUSD", "M3", "WPI11.ALL_COMMODITIES", "GPR_DAILY", "FII_NET_CASH", "DII_NET_CASH", "ECB_USDINR"]);
  const sectoral = sec.filter(r => /^Nifty (Auto|Bank|IT|Pharma|FMCG|Metal|Realty|Media|Energy|PSU Bank|Private Bank|Financial Services|Healthcare|Consumer Durables|Oil & Gas|Commodities|India Consumption|Infrastructure|PSE|CPSE|MNC|Services Sector|India Defence|Capital Markets|Chemicals|Housing|India Tourism|Transportation & Logistics|India Manufacturing|EV & New Age Automotive|50|Midcap 150|Smallcap 250|500)$/i.test(r.index_name));
  document.getElementById("mkt").innerHTML =
    `<h2>Macro panel · latest print per series</h2>` + (key.length ? table("mk", key, [["series_id","Series"],["period","Period"],["value","Value",N(2)],["unit","Unit"],["announced_at","Announced",v=>v?esc(v):badge("not captured","missing")],["verification","",v=>badge(v)]], r => r.series_id) : pending("Macro", "none loaded")) +
    `<p class="s">Repo: 6.00% since 2026-12-04 (MPC resolutions, verified). MoSPI/RBI figures are current published values, not first prints; rows without a captured release time are excluded from point-in-time tests.</p>` +
    `<h2>Sector heatmap · NSE sectoral and broad indices (NSE daily index archive)</h2>` +
    (sectoral.length ? table("sh", sectoral.sort((a, b) => (b.r20 ?? -9) - (a.r20 ?? -9)), [["index_name","Index"],["date","As of"],["r1","1d",heat],["r5","5d",heat],["r20","20d",heat],["r250","1y",heat],["pe","P/E",N(1)],["pe_pct5y","P/E pct (5y)",N(2)],["pb","P/B",N(2)],["div_yield","DY",N(2)]], r => r.index_name)
      + `<p class="s">${sec.length} NSE indices loaded; sorted by 20-day return. P/E percentile = rank of the latest P/E within the index's own last 5 years.</p>`
      : pending("Sectoral index history", "data/processed/nse_index_daily.csv not loaded yet (scripts/fetch_index_history.py)")) +
    `<h2>Cross-asset · FX, rates, commodities, global indices (Yahoo data)</h2>` +
    table("px", px, [["entity","Series"],["kind","Kind",v=>esc({global_index:"Global index",index:"Index",fx:"Currency",commodity:"Commodity",rate:"Interest rate",stock:"Stock",vol:"Volatility",volatility:"Volatility"}[v]||v)],["date","As of"],["adj_close","Last",N(2)],["r1","1d",heat],["r5","5d",heat],["r20","20d",heat],["r250","1y",heat]], r => r.entity) +
    `<p class="s">Futures series are front-month continuous (roll jumps). US10Y_YIELD is ^TNX (yield in %, returns are changes in the level).</p>`;
}

/* ---------- macro & event feed ---------- */
async function feed() {
  const [macro, news, events, reactions, rules] = await Promise.all(["macro","news","events","reactions","rules"].map(n => api(n)));
  const ess = (await api("csv")).filter(n => n.startsWith("event_study_results_")).sort().pop();
  const summ = ess ? await getJson(`/api/csv?name=${encodeURIComponent(ess)}`) : [];
  S.rules = rules;
  const latest = Object.values(macro.reduce((a, r) => (a[r.series_id] = r, a), {}));
  document.getElementById("feed").innerHTML =
    `<h2>Latest macro prints</h2>` + table("mac", latest, [["series_id","Series"],["period","Period"],["value","Value",N(2)],["unit","Unit"],["source_type","Source type"],["announced_at","Announced",v=>v?esc(v):badge("not captured","missing")],["verification","",v=>badge(v)]], r => r.series_id) +
    `<h2>News (exchange announcements)</h2>` + (news.length ? table("nws", news, [["announced_at","Announced"],["symbol","Company",(v,r)=>v?`<a href="#" onclick="event.stopPropagation();openCompany('${esc(r.isin)}');return false">${esc(v)}</a>`:"–"],["headline","Headline"],["event_type","Type"],["rule_sectors","Rule sectors → drivers",(v)=>v?v.split(" ").map(x=>`${badge(x,"inferred")}<span class="s">${rules.filter(r=>r.sector===x).map(r=>esc(Hn(r.driver))).join(", ")}</span>`).join(" "):"–"],["verification","",v=>badge(v)]], r => r.headline) + `<p class="s">Latest 400 exchange announcements. Linkage is by the company's NSE classification → rule sector → driver rules (hypotheses unless a disclosure is named). A headline never changes a model assumption automatically.</p>` : pending("News", "none loaded")) +
    `<h2>Events · latest 15 of ${num((events[0] || {}).n_all || 0, 0)}</h2>` + (events.length ? table("evt", events, [["announced_at","Announced"],["driver","Driver"],["description","Event"],["surprise_measured","Surprise",v=>v?"measured":badge("unmeasured","unverified")],["verification","",v=>badge(v)]], r => r.event_id)
      + (summ.length ? `<h2>Results-day reactions vs base rate (|z| ≥ 2, peer-adjusted)</h2>` + table("ess", summ, [["window","Window",(v,r)=>r.primary==="True"?`${esc(v)} ${badge("primary","ok")}`:esc(v)],["n_events","n"],["hits_2sigma","Hits"],["event_rate","Event rate",N(3)],["base_rate","Base rate",N(3)],["p_one_sided","p (1-sided)",N(4)],["n_confounded","Div/rights in window"]]) : "")
      + `<h2>Primary window (5d), largest |z| first · top ${reactions.length} of ${num((reactions[0] || {}).n_all || 0, 0)} events</h2>`
      + table("rx", reactions, [["event_id","Event"],["raw_return","Raw",N(3)],["peer_adj","Peer-adj",N(3)],["z_peer_adj","z",N(2)],["peer_basket","Basket"],["confounded_by","Confounded",v=>v==null?"–":badge("ex-date in window","unverified")]])
      : pending("Event database", "no dated events yet. Next in build order: event-study harness with 1/2/5/10/20d windows, peer basket, own-sigma scaling (SPEC §4)."));
}

/* ---------- company explorer ---------- */
function openCompany(isin) { closeD(); location.hash = `/stocks/${isin}`; }   // mark loaded first: no race with the default load
async function company(isin) {
  const ents = S.ents || (S.ents = await api("entities"));
  const uni = S.uni || (S.uni = await api("universe"));
  isin = isin || ents[0].isin;
  if (!ents.some(x => x.isin === isin)) return companyLite(isin, ents, uni);
  const [px, fin, exp, calls, audio, txt, gaps, cnews] = await Promise.all(
    ["prices","financials","exposures","concalls","audio","text_metrics","gaps","company_news"].map(n => api(n, isin)));
  const e = ents.find(x => x.isin === isin);
  const sym = e.symbol || e.name_current;
  const csvs = await api("csv"), latestCsv = pre => csvs.filter(n => n.startsWith(pre)).sort().pop();
  const getCsv = n => n ? getJson(`/api/csv?name=${encodeURIComponent(n)}`) : [];
  const [attrAll, wfAll] = await Promise.all([getCsv(latestCsv("beta_attribution_")), getCsv(latestCsv("beta_subset_walkforward_"))]);
  const attr = attrAll.filter(r => r.symbol === sym), wf = wfAll.find(r => r.symbol === sym);
  const lastEnd = attr.map(r => r.window_end).sort().pop();
  const attrRows = [...new Set(attr.map(r => r.factor))].map(f => {
    const xs = attr.filter(r => r.factor === f).map(r => +r.share_of_explained * 100), now = attr.find(r => r.factor === f && r.window_end === lastEnd);
    return {factor: f, latest: +now.share_of_explained * 100, lo: Math.min(...xs), hi: Math.max(...xs), r2: +now.full_r2};
  });
  const confirmed = exp.filter(x => x.label === "confirmed_oos").length;
  document.getElementById("company").innerHTML =
    searchBox(uni) + `<div class="chips">${ents.map(x => `<button aria-pressed="${x.isin===isin}" onclick="company('${x.isin}')">${esc(x.symbol || x.name_current)}</button>`).join("")}</div>
     <div class="grid">
       <div><h2>${esc(e.name_current)} · price, adjusted for splits and dividends (Yahoo data)</h2>${spark(px, cnews.filter(n => /financial result/i.test(n.headline || "")).map(n => n.announced_at))}</div>
       <div><h2>Snapshot</h2><div class="strip" style="padding:0">
         ${tile("Price rows", px.length, px.length ? `${px[0].date} → ${px.at(-1).date}` : "")}
         ${tile("Exposure estimates", exp.length, `${confirmed} confirmed out of sample`)}
         ${tile("Concalls", calls.length, "transcripts / audio")}
         ${tile("Gaps flagged", gaps.length, "disclosure gap register")}
       </div></div>
     </div>
     <div id="extras"></div>
     <details class="tech"><summary>Technical detail: exposure register, statistical tests and beta attribution</summary>
     <h2>Exposure estimates (bottom-up from filings · top-down cross-check)</h2>` +
    (exp.length ? table("exp", exp, [["exposure_id","Exposure"],["basis","Basis",v=>badge(v, v==="bottom_up"?"ok":"inferred")],["term","Term / scope"],["estimate","Est.",N(4)],["t_stat","t",N(1)],["p_bh","p (BH)",N(3)],["oos_r2","OOS R²",N(3)],["label","Label",v=>badge(v)],["verification","",v=>badge(v)]], r => r.exposure_id + " " + (r.term||"")) : pending("Exposures", "none estimated")) +
    (exp.some(x => x.basis === "bottom_up") ? "" : pending("Bottom-up exposures", "no quote-verified annual-report figures for this name yet (SPEC §16 step 5).")) +
    `<h2>Beta attribution · Shapley share of explained variance, all 2^5 subsets, rolling 250d (scripts/beta_attribution.py)</h2>` +
    (attrRows.length ? table("attr", attrRows, [["factor","Factor"],["latest","Latest window %",N(1)],["lo","Min %",N(0)],["hi","Max %",N(0)],["r2","Full R² (latest)",N(3)]]) +
      `<p class="s">Descriptive, nothing selected. Latest window ends ${esc(lastEnd)}; ${attr.length / attrRows.length} windows. Unexplained = 1 − R².` +
      (wf && wf.pbo ? ` Walk-forward subset choice over 31 trials: PBO ${(+wf.pbo).toFixed(3)} (${wf.optimum_is_real === "True" ? "selection generalises" : "selection is overfit"}); OOS variance removed: market+peers ${(+wf.market_peers_mean_var_removed * 1e4).toFixed(2)} vs selected ${esc(wf.best_in_sample_subset)} ${(+wf.best_mean_var_removed * 1e4).toFixed(2)} (×1e-4/day).` : " Walk-forward: history too short.") + `</p>`
      : pending("Beta attribution", "run scripts/beta_attribution.py")) + `</details>` +
    `<div class="grid"><div><h2>Fundamentals (as-reported, filing-dated)</h2>${fin.length ? table("fin", finPivot(fin), [["period_end","Quarter"],["revenue","Revenue",N(1)],["revenue_hotels","Hotel rev.",N(1)],["ebitda","EBITDA*",N(1)],["other_income","Other inc.",N(1)],["filed","Filed (IST)"]]) + `<p class="s">INR cr, consolidated, as first filed (NSE XBRL). Hotel rev. = hotel segment where reported. *EBITDA inferred: PBT pre-exceptional + finance cost + D&amp;A − other income; company-level.</p>` : pending("Fundamentals", "no as-reported rows. Screener figures are restated and barred from tests (SPEC §7).")}</div>
</div>
     <details class="tech"><summary>Raw records: calls, voice and text measures, gap register (for audit)</summary>
     <h2>Concalls</h2>` + (calls.length ? table("cal", calls, [["call_id","Call"],["call_date","Date"],["fiscal_quarter","Quarter / note"],["transcript_path","Transcript",v=>v?badge("local","ok"):badge("none","missing")],["audio_path","Audio",v=>v?badge("local","ok"):badge("none","missing")],["verification","",v=>badge(v)]], r => r.call_id) : pending("Concalls", "none loaded for this name")) +
    `<h2>Audio prosody (weak corroborating signal only; stress score uncalibrated)</h2>` +
    (audio.length ? table("aud", audio, [["call_id","Call"],["metric","Metric"],["value","Value",N(2)],["pipeline","Pipeline"],["verification","",v=>badge(v)]], r => r.metric) : pending("Audio", "no prosody metrics for this name")) +
    `<h2>Concall text metrics</h2>` + (txt.length ? table("txt", txt, [["call_id","Call"],["metric","Metric"],["value","Value",N(2)],["verification","",v=>badge(v)]]) : pending("Text detectors", "answer-discipline and deflection detectors not yet ported; each needs a measured FPR.")) +
    `<h2>Disclosure gap register</h2>` + (gaps.length ? table("gap", gaps, [["rule","Rule",v=>esc(BADGE_TXT[v]||v)],["period_prev","From"],["period_curr","To"],["status","Status",v=>badge(v)]], r => r.rule) : pending("Gap engine", "SPEC §16 step 7.")) + `</details>` +
    (cnews.length ? `<h2>Company announcements</h2>` + table("cn", cnews, [["announced_at","Announced"],["headline","Headline"],["verification","",v=>badge(v)]], r => r.headline) : "");
  document.getElementById("extras").innerHTML = await stockExtras(isin);
}
const PLAIN = {"BU.fuel_cost_share": "Fuel and power cost, share of revenue", "BU.fx_revenue_share": "Earned in foreign currency, share of the parent company's revenue", "BU.fx_cost_share": "Spent in foreign currency, share of the parent company's revenue", "BU.raw_material_share": "Materials, share of revenue", "BU.operating_leverage": "Fixed costs, share of revenue (operating leverage)",
  "BU.floating_debt_share": "Debt at floating rates, share of borrowings", "BU.rate_sensitivity_disclosed": "Profit hit from +1% interest rates, share of revenue",
  "BU.fx_sensitivity_disclosed": "Profit effect of a 3% rupee move, share of revenue", "BU.hedge_ratio": "Foreign-currency exposure covered", "BU.seasonality_h2_share": "Revenue earned in Oct-Mar"};
async function stockExtras(isin) {
  const [val, txt, ex, aud, deals, ug, said, anl, pl, fl] = await Promise.all(["valuation", "company_text", "exposure_plain", "audio_base", "company_deals", "company_ugaps", "company_said", "analog_stock", "company_pledge", "company_factors"].map(n => api(n, isin)));
  const SAID = {export_share: "Exports / overseas", usd_revenue_share: "Revenue in US dollars", fuel_cost_share: "Fuel", raw_material_share: "Raw materials",
    floating_debt_share: "Debt at floating rates", floating_loan_share: "Loans lent at floating rates", hedge_ratio: "Currency exposure covered", customer_concentration: "Largest customers"};
  const saidLatest = Object.values(said.reduce((a, r) => (a[r.metric] ||= r, a), {}));
  saidLatest.forEach((r, i) => S["said" + i] = {figure: `${r.value_pct}%`, quote: r.quote, call: r.call_month, transcript_filed: r.announced_at || "not found", source: r.source_url, status: "needs a human check"});
  const AUD = {wpm: "Speaking speed (words/min)", pauses_per_min: "Pauses per minute", hesitation_per_100w: "Hesitations per 100 words", max_pause_s: "Longest pause (s)",
    f0_sd_hz: "Pitch variation (Hz)", jitter_local_pct: "Voice jitter %", shimmer_local_pct: "Voice shimmer %", hnr_db: "Voice clarity (HNR dB)"};
  const v = val[0], vs = (a, b, d = 1) => a == null ? "–" : `${num(a, d)}${b == null ? "" : ` <span class="s">(industry ${num(b, d)})</span>`}`;
  const metrics = {specificity: "Numbers per 1,000 words", hedging: "Careful words per 1,000 words", promo_ratio: "Promotional words per number", deflection: "Deflections per 1,000 words", blame_ratio: "Share of causes that are external", readability: "Readability (higher = plainer)"};
  const calls = [...new Set(txt.map(t => t.call_month))];
  const piv = Object.keys(metrics).map(m => Object.assign({metric: metrics[m]}, ...calls.map(c => ({[c]: txt.find(t => t.call_month === c && t.metric === m)?.value}))));
  return `<div class="grid"><div><h2>Valuation vs industry</h2>` + (v ? `<dl><dt>Price</dt><dd>${num(v.price, 2)} (${esc(v.price_date)})</dd><dt>Market cap</dt><dd>Rs ${num(v.mcap_cr, 0)} cr</dd>
      <dt>P/E</dt><dd>${vs(v.pe, v.peer_pe)} ${v.pe_check ? badge(`check: Screener shows ${num(v.vendor_pe, 1)}`, "unverified") : ""}</dd><dt>P/B</dt><dd>${vs(v.pb, v.peer_pb, 2)}</dd><dt>EV/EBITDA</dt><dd>${vs(v.ev_ebitda, v.peer_ev_ebitda)}</dd>
      <dt>ROCE</dt><dd>${vs(v.roce, v.peer_roce)}%</dd><dt>ROE</dt><dd>${v.roe == null ? "–" : num(v.roe, 1) + "%"}</dd><dt>FCF yield</dt><dd>${v.fcf_yield == null ? "–" : num(v.fcf_yield * 100, 1) + "%"}</dd><dt>Growth the price assumes</dt><dd>${v.implied_g_12 == null ? "–" : num(v.implied_g_12 * 100, 1) + "%"} a year of free cash flow for 10 years <span class="s">(at 11% / 13% cost of capital: ${v.implied_g_11 == null ? "–" : num(v.implied_g_11 * 100, 1) + "%"} / ${v.implied_g_13 == null ? "–" : num(v.implied_g_13 * 100, 1) + "%"})</span></dd><dt>Sales growth, last 5 years</dt><dd>${v.sales_cagr_5y == null ? "–" : num(v.sales_cagr_5y * 100, 1) + "%"} a year <span class="s">(restated; a COVID-hit FY2021 base inflates it)</span></dd>
      <dt>Debt / EBITDA</dt><dd>${num(v.netdebt_ebitda, 2)} (gross of cash)</dd><dt>Interest cover</dt><dd>${num(v.interest_cover, 1)}x</dd></dl>
      <p class="s">From Screener's restated statements and the latest close; industry = median of the NSE basic industry (3+ names). Screening only.</p>` : pending("Valuation", "no Screener statements for this name")) + `</div>` +
    `<div><h2>What the business is exposed to (from its annual report)</h2>` + (ex.length ? ex.map(e => `<p>${esc(PLAIN[e.exposure_id] || e.exposure_id)}: <b>${num(e.estimate * 100, 1)}%</b><br><span class="bar" style="width:${Math.min(100, Math.abs(e.estimate) * 100) * 2.4}px"></span><span class="s">${esc(e.term || "")} · ${esc(e.verification)}</span></p>`).join("")
      : said.length ? "" : pending("Disclosure exposures", "no annual-report figures and nothing stated on recent calls")) +
    (saidLatest.length ? `<h3>What management said on earnings calls</h3>${saidLatest.map((r, i) => `<p><button class="linkish" onclick="openD('${esc(SAID[r.metric] || r.metric)}', S.said${i})">${esc(SAID[r.metric] || r.metric)}: <b>${num(r.value_pct, 1)}%</b></button>
        <span class="s"> · ${esc(r.call_month)} call${r.announced_at ? `, transcript filed ${esc(r.announced_at.slice(0, 10))}` : ", filing time not found"}</span></p>`).join("")}
        <p class="s">Read automatically from management's own words; each figure needs a human check against the filing before it counts as an exposure. Click one for the exact quote. Spot-check precision 16 of 20 (Audit tab).</p>` : "") + `</div></div>` +
    (ug.length ? `<h2>Numbers management stopped giving (${ug.length})</h2>` + table("ug" + isin, ug, [["metric", "Metric", v => esc(String(v).replace("metric: ", "").replace(/_/g, " "))], ["period_prev", "Last given"], ["quote_prev", "Then", v => `<span class="s">${esc(String(v).slice(0, 260))}</span>`],
       ["period_curr", "Call"], ["quote_curr", "Now", v => `<span class="s">${esc(String(v).replace(/^\[no mention of (\w+) in the/, (_, m) => `[no mention of ${m.replace(/_/g, " ")} in the`).slice(0, 260))}</span>`], ["status", "Status", v => badge(v)]], r => r.period_curr) +
       `<p class="s">A figure given with a number in 2 of the previous 3 calls and not given now. The detector's error rate is unmeasured, so every row needs a human read.</p>` : "") +
    analogBlock("an" + isin, anl) +
    (Array.isArray(fl) && fl.length ? `<h2>Style at the ${esc(fl[0].rebalance_date)} month-end</h2><p class="s">${fl.map(r => `${r.leg === "long" ? "top" : "bottom"} fifth of <b>${esc(FACTOR_NAME[r.factor] || r.factor)}</b>`).join(" · ")}. Middle fifths are not listed. Descriptive context, not a reason to act.</p>` : "") +
    (pl.length ? `<h2>Promoter pledge</h2><p class="s">NSE pledge disclosure for the ${esc(pl[0].shp_quarter)} shareholding: <b>${num(pl[0].pct_promoter_shares_pledged, 2)}%</b> of promoter shares pledged (${num(pl[0].pct_total_shares_pledged, 2)}% of all shares; promoters hold ${num(pl[0].promoter_holding_pct, 2)}%). First seen ${esc(pl[0].announced_at.slice(0, 10))}; captured weekly from 2026-12-17, so earlier quarters are not shown.</p>` : `<h2>Promoter pledge</h2><p class="s">Not known: NSE returned no pledge record for this company. That is not the same as no pledge.</p>`) +
    (deals.length ? `<h2>Bulk, block and short-sale deals (NSE disclosures, captured daily from 2026-12-15)</h2>` + table("dl" + isin, deals, [["deal_date", "Date"], ["kind", "Type"], ["side", "Side"], ["client", "Party"], ["qty", "Quantity", N(0)], ["price", "Avg price", N(2)]]) : "") +
    `<h2>Voice on real earnings calls (vs all real calls processed)</h2>` + (aud.length ? table("au" + isin, aud.map(r => ({...r, metric: r.metric.startsWith("prepared:") ? "Management remarks only: " + (AUD[r.metric.slice(9)] || r.metric.slice(9)) : "Whole call: " + (AUD[r.metric] || r.metric)})),
      [["call_date", "Call"], ["metric", "Measure"], ["value", "Value", N(2)], ["pool_median", "Median of real calls", N(2)], ["pctile", "Percentile", v => v == null ? badge("pool too small", "missing") : num(v, 0)], ["pool_n", "Calls in pool", N(0)]]) +
      `<p class="s">"Management remarks only" is the stretch between the moderator handing over and the first analyst question: management alone, but read from a script. "Whole call" mixes management, moderator and analysts. Phone-quality recordings inflate jitter and shimmer. Weak corroborating signal only. The synthetic NSE test clip is excluded.</p>`
      : pending("Voice", "no real call recording processed for this name yet")) +
    `<h2>How management talks on calls (rules v1, word lists not yet validated)</h2>` + (calls.length ? table("tx" + isin, piv, [["metric", "Measure"], ...calls.map(c => [c, c, N(2)])]) + `<p class="s">Management turns only. Unusual calls (|z| ≥ 2 against the company's own earlier calls) appear in Audit; each needs a human read.</p>` : pending("Concall text", "no BSE transcript processed for this name yet (tier-1 names first)"));
}
function searchBox(uni) {
  return `<p><input type="search" list="unilist" placeholder="Search ${uni.length} NSE 500 names by symbol or name" aria-label="Search companies"
    onchange="const u=S.uni.find(x=>x.symbol===this.value.split(' · ')[0]); if(u) company(u.isin)">
    <datalist id="unilist">${uni.map(u => `<option value="${esc(u.symbol)} · ${esc(u.name_current)}">`).join("")}</datalist></p>`;
}
async function companyLite(isin, ents, uni) {
  const u = uni.find(x => x.isin === isin) || {isin};
  const [px, snap, docs, rules, cnews] = await Promise.all(["prices", "company_snapshot", "company_docs", "company_rules", "company_news"].map(n => api(n, isin)));
  const ratios = snap.filter(r => r.statement === "ratios" || (r.statement === "profit-loss" && /^(Sales|Operating Profit|OPM %|Net Profit|EPS in Rs)$/.test(r.line_item)));
  const piv = {}; for (const r of ratios) (piv[r.line_item] ||= {line_item: r.line_item})[r.period_label] = r.value;
  const periods = [...new Set(ratios.map(r => r.period_label))].slice(-6);
  document.getElementById("company").innerHTML = searchBox(uni) +
    `<div class="chips">${ents.map(x => `<button aria-pressed="false" onclick="company('${x.isin}')">${esc(x.symbol || x.name_current)}</button>`).join("")}</div>
     <div class="grid"><div><h2>${esc(u.name_current)} · ${esc(u.symbol)} · price (orange lines = results filed)</h2>${spark(px, cnews.filter(n => /financial result/i.test(n.headline || "")).map(n => n.announced_at))}</div>
     <div><h2>Classification and tier</h2><dl><dt>NSE sector</dt><dd>${esc(u.sector)}</dd><dt>Industry (broad · basic)</dt><dd>${esc(u.broad_industry)} · ${esc(u.basic_industry)}</dd>
       <dt>Tier</dt><dd>${u.tier ?? badge("unchecked", "missing")} ${u.in_fno ? badge("F&O", "ok") : ""}</dd><dt>Rule sectors</dt><dd>${u.rule_sectors ? u.rule_sectors.split(" ").map(x => badge(x, "inferred")).join("") : badge("none mapped", "missing")}</dd>
       <dt>Compliance</dt><dd>${badge("restricted until cleared", "restricted")}</dd>${cnews.length ? "" : `<dt>Filings</dt><dd>${badge("not scannable", "missing")}</dd>`}</dl></div></div>
     <div id="extras"></div>
     <h2>Drivers that reach this company · ${rules.length} rules (all hypotheses unless a disclosure is named)</h2>` +
    (rules.length ? table("cr", rules, [["driver","Driver",v=>esc(Hn(v))],["sector","Via sector",v=>esc(Hn(v))],["direction","Dir.",v=>badge(v, v==="mixed"?"inferred":"")],["magnitude","Mag",N(0)],["speed","Speed",v=>badge(v||"–","inferred")],["channel","Channel"],["disclosure","Disclosure",v=>v?esc(v):badge("hypothesis","hypothesis")]], r => `${r.driver} → ${r.sector}`) : pending("Transmission", "this company's classification maps to no rule sector yet")) +
    `<h2>Fundamentals snapshot (Screener, RESTATED · screening only, barred from point-in-time tests)</h2>` +
    (periods.length ? table("snap", Object.values(piv), [["line_item","Line"], ...periods.map(p => [p, p, N(1)])], r => r.line_item) : pending("Fundamentals", "no Screener snapshot for this name yet")) +
    `<h2>Primary documents · ${docs.length} links (found via Screener; the documents are BSE/company filings)</h2>` +
    (docs.length ? table("docs", docs, [["doc_type","Type",v=>badge(v)],["period_label","Period"],["url","Link",v=>`<a href="${esc(v)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">open</a>`]]) : pending("Documents", "none indexed")) +
    `<h2>Exchange announcements · ${cnews.length}</h2>` + (cnews.length ? table("cn2", cnews, [["announced_at","Announced"],["headline","Headline"],["event_type","Type"]], r => r.headline) : `<p class="s"><b>Not scannable.</b> NSE returns no filings for this company, so results, alerts and surprises cannot be checked here. Quiet here does not mean nothing happened, and the name is neither on the avoid list nor cleared.</p>`);
  document.getElementById("extras").innerHTML = await stockExtras(isin);
}
function finPivot(fin) {
  const by = {};
  for (const r of fin) { const o = by[r.period_end] || (by[r.period_end] = {period_end: r.period_end, filed: (r.announced_at || "").slice(0, 16).replace("T", " ")}); o[r.line_item] = r.value; }
  return Object.values(by).sort((a, b) => b.period_end.localeCompare(a.period_end));
}
const tile = (k, v, s) => `<div class="tile" style="cursor:default"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
function spark(px, marks = []) {
  if (px.length < 2) return pending("Prices", "none");
  const W = 600, H = 170, pad = 28, ys = px.map(p => p.adj_close), lo = Math.min(...ys), hi = Math.max(...ys);
  const x = i => pad + i * (W - pad - 6) / (px.length - 1), y = v => 6 + (H - 22) * (1 - (v - lo) / (hi - lo || 1));
  const d = px.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.adj_close).toFixed(1)}`).join("");
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Adjusted close history">
    <path d="${d}" fill="none" stroke="currentColor" stroke-width="1.2"/>
    ${marks.map(m => { const i = px.findIndex(p => p.date >= m.slice(0, 10)); return i < 0 ? "" : `<line x1="${x(i).toFixed(1)}" x2="${x(i).toFixed(1)}" y1="6" y2="${H - 16}" stroke="var(--warn)" stroke-width="1" opacity=".55"><title>results filed ${m.slice(0, 10)}</title></line>`; }).join("")}
    <text x="0" y="${y(hi) + 4}">${hi.toFixed(0)}</text><text x="0" y="${y(lo)}">${lo.toFixed(0)}</text>
    <text x="${pad}" y="${H - 2}">${px[0].date}</text><text x="${W - 70}" y="${H - 2}">${px.at(-1).date}</text></svg></div>`;
}

/* ---------- transmission / analogs ---------- */
async function trans(driver) {
  const rules = S.rules || (S.rules = await api("rules"));
  const mem = S.mem || (S.mem = await api("members"));
  const nMem = sec => mem.filter(m => m.rule_sector === sec).length;
  const drivers = [...new Set(rules.map(r => r.driver))];
  const rows = driver ? rules.filter(r => r.driver === driver) : rules;
  document.getElementById("trans").innerHTML =
    `<div class="chips"><button aria-pressed="${!driver}" onclick="trans()">all</button>${drivers.map(d => `<button aria-pressed="${d===driver}" onclick="trans('${esc(d)}')">${esc(Hn(d))}</button>`).join("")}</div>
     <h2>Transmission rules · ${rows.length} (${rows.filter(r=>r.is_hypothesis).length} hypotheses)</h2>` +
    (driver ? flow(driver, rules, nMem, S.slinks || (S.slinks = await api("sector_links"))) : `<p class="s">Pick a driver above to see its flow: driver → sectors it hits directly → other drivers it moves → the sectors those hit.</p>`) +
    `<h2>All rules for this driver</h2>` +
    table("tr", rows, [["driver","Driver",v=>esc(Hn(v))],["sector","Sector",v=>esc(Hn(v))],["direction","Dir.",v=>badge(v, v==="mixed"?"inferred":"")],["magnitude","Mag",N(0)],["path","Path",v=>badge(v==="macro_chain"?"via another driver":v, v==="macro_chain"?"inferred":"")],["speed","Speed*"],["sector","NSE 500 names",(v,r)=>r.path==="macro_chain"?"–":`<a href="#" onclick="event.stopPropagation();memD('${esc(v)}');return false">${nMem(v)}</a>`],["lag_trading_days","Lag (td)",v=>v??badge("unestimated","missing")],["disclosure","Disclosure",v=>v?esc(v):badge("hypothesis","hypothesis")],["confidence","Conf."],["verification","",v=>badge(v)]], r => `${r.driver} → ${r.sector}`) +
    `<p class="s">*Speed is a hypothesis (fast = priced within days via market drivers; slow = via reported P&amp;L). Lags stay "unestimated" until an event study measures them. Macro chains link drivers to drivers (sector = driver:target).</p>` +
    `<div id="trtrials"></div>`;
  if (driver) {
    const tr = (S.trials || (S.trials = await api("trials"))).filter(t => (t.mechanism || "").length && t.trial_id.startsWith(Object.entries(DMAP).find(([k, v]) => v === driver)?.[0] + "|"));
    const ev = (S.dev || (S.dev = await api("driver_events"))).filter(e => e.driver === driver);
    document.getElementById("trtrials").innerHTML = `<h2>Past ${esc(Hn(driver))} ${ev.every(e => e.event_type === "driver_shock") ? "shocks" : "events"} since 2019 · ${ev.length}</h2>` +
      (ev.length ? table("dev", ev.slice(0, 25), [["effective_at", "Date"], ["description", "What happened"], ["regime", "Market mood then", v => esc({vix_high: "nervous", vix_low: "calm"}[v] || "–")],
        ["duration_class", "Turned out (hindsight)", (v, r) => r.event_type.startsWith("monsoon") ? "–" : esc({sustained_shock: "lasted", temporary_scare: "faded", policy_step: "policy step", unknown: "too recent"}[v] || v)]], r => r.event_id) +
        (ev.some(e => e.event_type === "driver_shock") ? `<p class="s">2-sigma moves, at least 20 sessions apart. "Turned out" is known only afterwards and is never used to match today's move.</p>` : "") +
        (ev.some(e => e.event_type === "union_budget" || e.event_type === "gst_council_meeting") ? `<p class="s">Budget and GST Council rows are policy dates only: no time of day in the source (counted from the next session) and no surprise measure. A GST meeting is marked as changing rates only where its own release quotes a "from X% to Y%" line; the rest are unclassified, not "no change".</p>` : "") +
        (ev.some(e => e.event_type === "export_control") ? `<p class="s">China export controls are MOFCOM announcements that impose or tighten controls on goods (entity lists and catalogue re-issues left out), dated by each document's own issue date. MOFCOM's archive often re-posts them later. Release on the issue date is assumed, so these dates are marked inferred. MOFCOM's 2023 list is not served, so the 2023 gallium, germanium and graphite controls are missing.</p>` : "") +
        (ev.some(e => e.event_type.startsWith("monsoon")) ? `<p class="s">Monsoon rows are IMD's own April forecast and end-of-season result, as % of the long-period average (100 = normal). The end-of-season row is compared with IMD's April forecast, published months earlier. Dated 23:59 IST, so counted from the next session.</p>` : "") : pending("Past shocks", "none recorded for this driver")) +
      `<h2>Measured: sector index vs Nifty 50 after a 2-sigma ${esc(Hn(driver))} move (before 2025, in-sample)</h2>` +
      (tr.length ? table("trt", tr.slice(0, 40), [["target", "Sector index"], ["lag", "Starts after (days)", N(0)], ["window", "Over (days)", N(0)], ["regime", "Market mood", v => esc({all: "any", vix_high: "nervous (VIX high)", vix_low: "calm (VIX low)"}[v])],
        ["n_train", "Past shocks", N(0)], ["mean_train_bp", "Avg move (bp)", N(0)], ["t_train", "t", N(1)], ["mean_hold_bp", "2025+ avg (bp)", N(0)], ["admitted", "Passed all gates", v => v ? badge("yes", "ok") : badge("no", "missing")]], r => r.trial_id)
       + `<p class="s">Only the strongest 200 of all trials are listed. None has passed every gate (t > 3, multiple-testing correction, 2025+ holdout, overfitting check, trading cost, named mechanism with the right sign); the forward scorecard is where they get tested for real.</p>`
       : pending("Measured sensitivity", "no strong trial for this driver among the top 200"));
  }
}
const DMAP = {BRENT_FUT: "brent", USDINR: "inr_usd", US10Y_YIELD: "us10y", US_VIX: "global_risk_off", DXY: "dxy", GOLD_FUT: "gold", NATGAS_FUT: "natgas"};
function flow(driver, rules, nMem, slinks = []) {
  const dir = r => r.direction === "positive" ? `<span class="up">▲ ${esc(Hn(r.sector))}</span>` : r.direction === "negative" ? `<span class="dn">▼ ${esc(Hn(r.sector))}</span>` : `<span>◆ ${esc(Hn(r.sector))}</span>`;
  const direct = rules.filter(r => r.driver === driver && r.path === "direct"), chains = rules.filter(r => r.driver === driver && r.path === "macro_chain");
  const col = (t, items) => `<div class="chart" style="padding:10px 12px"><div class="k" style="font-size:11px;color:var(--mute);text-transform:uppercase">${t}</div>${items.join("<br>") || "–"}</div>`;
  return `<h2>${esc(Hn(driver))} rising: how it travels</h2><div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(220px,1fr))">` +
    col("Driver", [`<b>${esc(Hn(driver))} ▲</b>`]) +
    col("Direct sectors (lag)", direct.map(r => `${dir(r)} <span class="s">${r.speed === "fast" ? "days" : "via results"} · <a href="#" onclick="memD('${esc(r.sector)}');return false">${nMem(r.sector)} stocks</a></span>`)) +
    col("Moves other drivers", chains.map(r => `${r.direction === "positive" ? "▲" : r.direction === "negative" ? "▼" : "◆"} ${esc(Hn(r.sector.slice(7)))} <span class="s">${esc(r.channel || "")}</span>`)) +
    col("Indirect sectors", chains.flatMap(c => rules.filter(r => r.driver === c.sector.slice(7) && r.path === "direct").map(r => {
      const sg = (c.direction === "negative" ? -1 : 1) * (r.direction === "negative" ? -1 : r.direction === "positive" ? 1 : 0);
      return `${sg > 0 ? `<span class="up">▲` : sg < 0 ? `<span class="dn">▼` : `<span>◆`} ${esc(Hn(r.sector))}</span> <span class="s">via ${esc(Hn(c.sector.slice(7)))}</span>`; }))) +
    col("Supply-chain knock-on (slow)", direct.flatMap(r => slinks.filter(l => l.from_sector === r.sector).map(l => {
      const sg = (r.direction === "positive" ? 1 : r.direction === "negative" ? -1 : 0) * (l.direction === "negative" ? -1 : 1);
      return `${sg > 0 ? `<span class="up">▲` : sg < 0 ? `<span class="dn">▼` : `<span>◆`} ${esc(Hn(l.to_sector))}</span> <span class="s">${esc(l.channel)}, from ${esc(Hn(r.sector))}</span>`; }))) + `</div>
    <p class="s">Every arrow is a hypothesis unless the rule names a disclosure. Lags are labelled fast (priced within days) or slow (shows up in reported results); measured lags are in the table below where a test exists.</p>`;
}

function memD(sec) {
  const rows = S.mem.filter(m => m.rule_sector === sec);
  document.getElementById("dbody").innerHTML = `<h2>${esc(Hn(sec))} · ${rows.length} NSE 500 names (current classification snapshot)</h2>` +
    table("memt", rows, [["symbol","Symbol",(v,r)=>`<a href="#" onclick="event.stopPropagation();openCompany('${esc(r.isin)}');return false">${esc(v)}</a>`],["name_current","Company"],["matched_on","Matched on"]], r => r.symbol);
  const d = document.getElementById("drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false"); d.inert = false;
}

/* ---------- research search ---------- */
async function lib() {
  const today = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
  document.getElementById("lib").innerHTML = `<div class="standing"><p class="head">Research search · earnings calls and annual reports</p>
    <p class="s">Searches every cached call transcript and FY2026 annual report, page by page. "As of" shows only documents the exchange had published by the end of that day,
      so you can see what was knowable then. Calls with no exchange filing time are left out.</p>
    <form id="libf" class="libf">
      <label>Words or "a phrase" <input name="q" required minlength="2" maxlength="200" placeholder='e.g. "rare earth" magnets'></label>
      <label>As of <input name="as_of" type="date" value="${today}" max="${today}"></label>
      <label>Stock symbol <input name="sym" maxlength="20" placeholder="any" autocapitalize="characters"></label>
      <label>Type <select name="kind"><option value="">calls and annual reports</option><option value="call">calls</option><option value="annual_report">annual reports</option></select></label>
      <button type="submit">Search</button>
    </form></div><div id="libr" aria-live="polite"></div>`;
  document.getElementById("libf").onsubmit = async ev => {
    ev.preventDefault();
    const f = new FormData(ev.target), out = document.getElementById("libr");
    out.innerHTML = "<p>Searching…</p>";
    const r = await fetch("/api/search?" + new URLSearchParams(f).toString()), rows = await r.json();
    if (!r.ok) { out.innerHTML = `<p>${esc(rows.error || "Search failed")}</p>`; return; }
    const hi = t => esc(t || "").replace(/\u0002/g, "<mark>").replace(/\u0003/g, "</mark>");
    out.innerHTML = rows.length ? table("libt", rows, [["symbol", "Stock"], ["kind", "Document", v => v === "call" ? "Earnings call" : "Annual report"], ["period", "Period"],
      ["announced_at", "Published", v => esc((v || "").slice(0, 16).replace("T", " "))],
      ["page", "Page", (v, x) => `<a href="${esc(x.url)}#page=${v}" target="_blank" rel="noopener noreferrer">p${v}</a>`], ["snippet", "Text", v => hi(v)]], x => x.url + x.page)
      + `<p class="s">${rows.length} best matches, most relevant first. Text is machine-read from the PDF, so check the page before quoting.</p>`
      : `<p>Nothing published by ${esc(f.get("as_of") || "today")} matches.</p>`;
  };
}

/* ---------- analog matcher ---------- */
/* Pick a driver, direction, size and market mood; see every sector index after matching past shocks. Reads the stored table only. */
const MATCH = {brent: "Crude oil", inr_usd: "US dollar against the rupee", us10y: "US bond yields", global_risk_off: "US market nerves (VIX)", dxy: "Dollar worldwide", gold: "Gold", natgas: "Natural gas", copper: "Copper"};
async function matcher() {
  const f = S.match ||= {d: "inr_usd", sign: "1", size: "", mood: ""}, el = document.getElementById("matcher");
  const sel = (k, l, o) => `<label>${l} <select onchange="S.match.${k}=this.value;matcher()">${Object.entries(o).map(([v, t]) => `<option value="${v}" ${f[k] === v ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const all = await api("analog_match", f.d);
  const hit = all.filter(r => String(r.sign) === f.sign && (!f.size || r.size_bucket === f.size) && (!f.mood || r.vix_regime === f.mood));
  const rows = hit.filter(r => r.k === 5 && r.n >= (S.matchAll ? 1 : 8)).sort((a, b) => b.n - a.n || a.sector_index.localeCompare(b.sector_index));
  const p = v => v == null ? "–" : `${v > 0 ? "+" : ""}${(v / 100).toFixed(1)}%`;
  for (const r of rows) r.path = [1, 2, 5, 10, 20].map(k => p(hit.find(x => x.k === k && x.sector_index === r.sector_index && x.size_bucket === r.size_bucket && x.vix_regime === r.vix_regime)?.mean_bp)).join(" · ");
  el.innerHTML = `<h2>Find similar past moves</h2><p class="s">Each row is a sector index against the Nifty 50 over the five sessions after past shocks that match. Move sizes are in units of the driver's own normal day. History only, not a tested signal.</p>
    <div class="libf">${sel("d", "When", MATCH)}${sel("sign", "moves", {"1": "up", "-1": "down"})}${sel("size", "by", {"": "any large move", "2-3": "2 to 3 times normal", "3+": "more than 3 times normal"})}${sel("mood", "while the market is", {"": "in any mood", vix_low: "calm", vix_high: "nervous"})}
      <label><span><input type="checkbox" ${S.matchAll ? "checked" : ""} onchange="S.matchAll=this.checked;matcher()"> Show groups with fewer than 8 cases</span></label></div>` +
    (rows.length ? table("mt", rows, [["sector_index", "Sector index"], ["size_bucket", "Size", v => v === "3+" ? "over 3×" : "2–3×"], ["vix_regime", "Market mood", v => v === "vix_high" ? "nervous" : "calm"], ["n", "Cases", N(0)], ["median_bp", "Median", v => p(v)], ["mean_bp", "Average", v => p(v)],
      ["band_lo_bp", "95% range of the average", (v, r) => v == null ? "–" : `${p(v)} to ${p(r.band_hi_bp)}`], ["pct_up", "% up", N(0)], ["worst_bp", "Worst", v => p(v)], ["path", "Average after 1 · 2 · 5 · 10 · 20 days"]], r => r.sector_index) + `<p class="s">Cases known up to ${esc(rows[0].through_date)}.</p>`
      : pending("No group has enough cases", "loosen the size or mood, or tick the box to see thin groups"));
}
async function blockers() {
  const b = await api("plain/blockers"), t = b.text || "", code = s => esc(s).replace(/`([^`]+)`/g, '<code style="overflow-wrap:anywhere">$1</code>');
  const list = (title, a, f) => a.length ? `<h3>${title}</h3><ul>${a.map(x => `<li style="margin-bottom:10px">${f(x)}</li>`).join("")}</ul>` : "";
  document.getElementById("blockers").innerHTML = `<h2>Waiting on you</h2><details class="tech"><summary>${b.yours.length} operator items, ${b.later.length} time-gated, ${b.source.length} need a source you approve. Show commands and drafts.</summary>` +
    list("Yours", b.yours, x => `<b>${code(x.title)}</b>${x.lines.map(l => `<br>${code(l)}`).join("")}`) + list("Waiting for a date", b.later, x => `${esc(x.on)}: ${esc(x.title)}`) + list("Need a source you approve", b.source, x => esc(x.title)) +
    `<p class="s">Tick the boxes yourself in outputs/operator_confirmations.md. This page never writes to it.</p></details><details class="tech"><summary>Full working notes</summary>${t.split("\n").map(l => /^#/.test(l) ? `<h3>${esc(l.replace(/^#+ /, ""))}</h3>` : l.trim() ? `<p>${esc(l.replace(/^- /, ""))}</p>` : "").join("")}</details>`;
}
/* one loader per detailed section; the page calls deepLoad(id) the first time a section is opened */
const PANEL = {today: "Screen", live: "Live news", mkt: "Sector table", trans: "Transmission rules", score: "Scorecard", audit: "Audit", lib: "Library"};
const deepDone = {}, deepLoaders = {today, live, mkt: sectors, trans: () => Promise.all([matcher(), trans()]), score, audit: () => Promise.all([audit(), blockers()]), lib};
function deepLoad(id) {
  if (deepDone[id]) return; deepDone[id] = 1;
  const el = document.getElementById(id); el.querySelector(":scope > .loaderr")?.remove();
  deepLoaders[id]().catch(e => { deepDone[id] = 0; console.error(e); el.insertAdjacentHTML("afterbegin", `<div class="pending loaderr"><b>${PANEL[id]} unavailable:</b> ${esc(e.message)}. <button class="retry" onclick="deepLoad('${id}')">Try again</button></div>`); });
}
setInterval(() => { if (!document.hidden && !document.getElementById("audit").hidden) status().catch(() => {}); }, 30000);
