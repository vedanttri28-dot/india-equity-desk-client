/* The home page: "What do you want to do today?" Five jobs, each with its own colour, and under the chosen one a short list of questions with the
   answer that is true right now. The menu uses the same five names and colours, so home and menu are one map. Everything shown here comes from
   figures other pages already load; nothing is computed on this page and nothing is stored outside this browser. */
"use strict";
{
const {ls} = kit, sg = v => v > 0 ? "+" : v < 0 ? "−" : "", one = v => `${sg(v)}${Math.abs(v)}`;
const SEC = {"My fund": "fund", Decide: "deal", Companies: "co", Rivals: "riv", Market: "mkt", Records: "rec"}, ICON = {"My fund": "n_fund", Decide: "n_trade", Companies: "n_file", Rivals: "n_houses", Market: "n_markets", Records: "n_score"};

window.homePart = get => ({
  hmJob: ls.get("homejob", "fund"), hmCo: ls.get("homeco", null),
  hmKey(name) { return SEC[name] || "fund"; }, hmIcon: name => ICON[name] || "n_home",
  tint() { requestAnimationFrame(() => { const m = document.querySelector("meta[name=theme-color]"); if (m) m.content = getComputedStyle(document.body).getPropertyValue("--sec").trim() || m.content; }); },      // the phone's own status bar takes the colour of the section
  get hmSec() { return this.tab === "home" ? this.hmJob : SEC[this.section] || "fund"; },
  hmSet(k) { this.hmJob = k; ls.set("homejob", k); },
  hmKeys(e) { const L = this.hmTiles.map(t => t.k), i = L.indexOf(this.hmJob), n = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: L.length - 1}[e.key]; if (n === undefined) return; e.preventDefault(); this.hmSet(L[(n + L.length) % L.length]); this.$nextTick(() => document.querySelector(".jt[aria-selected=true]")?.focus()); },
  hmPick(isin) { this.hmCo = {isin, symbol: this.symOf(isin) || isin}; ls.set("homeco", this.hmCo); },
  get hmC() { const R = (this.pg.fund?.rows || []).filter(r => r.isin); return this.hmCo || [...R].filter(r => r.w && r.a > 0).sort((a, b) => b.a - a.a)[0] || R[0] || null; },
  get hmHeld() { const c = this.hmC, r = c && this.pg.fund?.rows?.find(r => r.isin === c.isin); return !c || !this.pg.fund?.held ? "" : r ? `You hold ${this.p2(r.w || 0)}, the benchmark ${this.p2(r.b || 0)}.` : "Neither you nor your benchmark holds it."; },
  get hmDay() { return new Date().toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "long"}); },

  openHome() {                               // in the order a reader sees them; each answer fills its own line when it arrives
    this.names();
    this.pull("fund", "fund", this.fp).then(f => { if (!f?.held) return; this.pull("next", "next", this.fp).then(() => { this.pull("hg", "hedge", this.fp); this.pull("season", "season", this.fp); if (this.dk.key !== "me") this.pull("ship", "ship", {key: this.dk.key}); }); });
  },

  get hmTiles() {
    const f = this.pg.fund, n = this.pg.next, c = this.hmC, m = this.bd.find(r => /NIFTY50$/.test(r.key)) || this.bd[0], D = this.dks;
    return [
      {k: "fund", name: "Check my fund", icon: "n_fund", now: f?.now?.gap != null ? `${one(f.now.gap)} points since ${f.now.from.replace(/ \d{4}$/, "")}` : "Benchmark, risk, results, alerts"},
      {k: "deal", name: "Decide a trade", icon: "n_trade", now: n?.ask?.length ? `${n.ask.length} questions to settle` : "Buy, sell, compare, try out"},
      {k: "co", name: "Study a company", icon: "n_file", now: c ? `${c.symbol}, or any other` : "Chart, business, owners, brokers"},
      {k: "riv", name: "Watch my rivals", icon: "n_houses", now: D ? `${D.schemes.length.toLocaleString("en-IN")} funds, ${D.people.length} managers` : "Every house and manager"},
      {k: "mkt", name: "Follow the market", icon: "n_markets", now: m ? `${m.name} ${this.chg(m)}` : "Prices, news, outside forces"}];
  },

  get hmJobs() {
    const f = this.pg.fund, n = this.pg.next, s = this.pg.season, sh = this.pg.ship, h = this.pg.hg?.hold, c = this.hmC, S = c?.symbol || "a company", i = c?.isin || "", go = (...a) => () => this.to(...a);
    const risk = f?.risky?.[0], A = (this.al?.rows || []).filter(a => this.isOpen(a)), hi = A.filter(a => a.level === "High").length, md = A.filter(a => a.level === "Medium").length, fut = h?.rows.find(r => r.kind === "future");
    const near = this.bd.slice(0, 4).map(r => `${r.name} ${this.chg(r)}`).join(", "), top = (n?.build || []).filter(r => r.way > 0).slice(0, 3).map(r => r.symbol).join(", ");
    return {
      fund: [
        ["Am I ahead of my benchmark?", f?.now?.gap != null ? `${one(f.now.gap)} points since ${f.now.from}: fund ${one(f.now.fund)}%, benchmark ${one(f.now.bench)}%.` : f?.head || "Every holding beside its benchmark weight.", go("fund")],
        ...this.dk?.key?.startsWith("s-") ? [["I have traded since. Can the desk use my holdings?", this.up ? `Yes. Every page uses your list of ${this.dayf(this.up.on)}. Change it any time.` : "Type or paste them once. Every page, limit and alert then follows your list.", go("fund", "edit")]] : [],
        ["Show me my fund as a map", "Every holding sized by its weight and coloured by its move.", go("fund")],
        ["Does anything need me now?", this.al ? A.length ? `${hi} high and ${md} medium alerts are open.` : "No open alerts." : "Filings, price jumps and limits on your holdings.", go("alerts")],
        ["Where is my risk, and can I protect it for a quarter?", risk ? `${risk.symbol} causes ${Math.round(risk.part)}% of the likely straying.${fut ? ` A tenth of the fund hedged for a quarter saved ${Math.abs(fut.down - h.base.down).toFixed(1)} points in falling ones and cost ${Math.abs(h.base.up - fut.up).toFixed(1)} in rising ones.` : ""}` : "The bets that cause it, and hedges a fund can hold for months.", go("fund", "risk")],
        ["What did I catch, and what did I miss?", sh ? `Ahead in ${sh.win} of ${sh.n} months, ${one(sh.total)} points in all.` : "Month by month, company by company.", go("fund", "ship")],
        ["Which results should I prepare for?", s?.say?.at(-1) || "Your holdings by results date.", go("fund", "ahead")],
        ["Show me the day on one page", "Your fund, your markets, the Nifty 500 map and the news.", go("today")]],
      deal: [
        ["What should I settle first?", n?.ask?.[0]?.title || "The gaps that stand out, ranked.", go("next")],
        [`Should I buy ${S}?`, this.hmHeld || "Pros, cons, limits, costs and what rivals did.", () => this.setTr({isin: i, side: "buy"})],
        [`Should I sell ${S}?`, this.hmHeld || "The same checks, from the other side.", () => this.setTr({isin: i, side: "sell"})],
        ["I have two companies and room for one", "Both go through the same checks. The answer can be neither.", go("trade", "versus")],
        ["What if I changed a few weights?", this.tries1.length ? `You have ${this.tries1.length} changes waiting.` : "See risk, limits and past shocks before and after.", go("fund", "try")],
        ["What did I decide before, and was I right?", this.journal.length ? `${this.journal.length} decisions kept in this browser.` : "Your notes and how each one has done since.", go("trade", "journal")],
        ["I'm stuck", "Say what the problem is and get the page that settles it.", go("stuck")]],
      co: [
        [`What does the chart of ${S} say?`, "The trend, the floor and ceiling prices and what would break it, in words.", go("file", i)],
        ["Is the business getting better?", "Sales, profit, cash and returns by year and quarter, beside its peers.", go("file", i, "numbers")],
        [`Show me the balance sheet, profit and cash flow of ${S}`, "All three statements as filed, ten years of history, and what brokers assume next.", go("file", i, "books")],
        ["What could move the share?", "Oil, the rupee, rates, policy and more, each with how sure we are.", go("file", i, "factors")],
        ["Who owns it, and what do brokers say?", "Funds against their benchmarks, promoters, and every public broker view.", go("file", i, "owners")],
        ["What has the company said and filed?", "Earnings calls, annual reports, presentations and exchange filings.", go("file", i, "papers")],
        ["Find companies that fit my rules", "Screen the Nifty 500 with your fund's weight beside every figure.", go("screen")]],
      riv: [
        ["What did fund managers just buy and sell?", top ? `Most money in three months went into ${top}.` : "The newest month's trades across all funds.", go("money")],
        ["Which funds look most like mine?", "Shared holdings, and what they do differently.", () => this.dk?.key?.startsWith("s-") ? this.to("boat", this.dk.key) : this.to("boat")],
        [`Which funds own ${S}?`, "Each one's weight against its own benchmark.", go("houses", "who", i)],
        ["Which managers are really different?", "How far each strays from the index, and what it brought.", go("houses", "skill")],
        ["Open any house, manager or fund", this.dks ? `${this.dks.houses.length} fund houses.` : "Pick a house to see its funds.", go("houses")]],
      mkt: [
        ["How are the markets?", near || "India and the world, with charts.", go("markets")],
        ["What is the news saying?", this.d?.news?.[0]?.title || "Headlines linked to the sectors they touch.", go("news")],
        ["Which outside force is moving, and who feels it?", "Oil, metals, the rupee, rates, monsoon and policy.", go("drivers")],
        ["Which sectors are leading?", "Every sector, with what pushes it.", go("sectors")],
        ["Who sells to whom in India?", "Money flows between 35 sectors, from official tables.", go("supply")],
        ["Read me the morning brief", "The day in one page of text.", () => this.go("brief", "daily")]]}[this.hmJob] || [];
  },

  get hmChips() {                             // one tap instead of typing
    const n = this.pg.next, big = (this.pg.fund?.rows || []).filter(r => r.isin && r.w).sort((a, b) => b.w - a.w), co = (i, s) => ({t: s, on: this.hmC?.isin === i, go: () => this.hmPick(i)}), uniq = L => L.filter((x, i) => x.t && L.findIndex(y => y.t === x.t) === i).slice(0, 8);
    if (this.hmJob === "fund") return this.dkperson ? this.dkfunds.slice(0, 6).map(s => ({t: s.name, on: s.key === this.dk.key, go: () => this.setDesk(s.key)})) : [];
    if (this.hmJob === "deal") return uniq((n?.ask || []).map(a => co(a.isin, a.symbol)));
    if (this.hmJob === "co") return uniq([...this.recentf.slice(0, 4).map(i => co(i, this.symOf(i))), ...big.map(r => co(r.isin, r.symbol))]);
    if (this.hmJob === "mkt") return (this.recent.length ? this.recent : ["crude", "rupee", "repo rate", "gold", "steel", "monsoon"]).slice(0, 6).map(w => ({t: w, go: () => this.to("markets", w)}));
    return [];
  },
});
}
