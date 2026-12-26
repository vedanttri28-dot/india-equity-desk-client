/* The home page: "What do you want to do today?" Five jobs, each with its own colour, and under the chosen one a short list of questions with the
   answer that is true right now. The menu uses the same five names and colours, so home and menu are one map. Everything shown here comes from
   figures other pages already load; nothing is computed on this page and nothing is stored outside this browser. */
"use strict";
{
const {ls} = kit, sg = v => v > 0 ? "+" : v < 0 ? "−" : "", one = v => `${sg(v)}${Math.abs(v)}`;
const SEC = {"My day": "day", Timeline: "time", "Look up": "look", "My fund": "fund", Decide: "deal", Companies: "co", Rivals: "riv", Market: "mkt", Records: "rec"}, ICON = {"My day": "n_today", Timeline: "trend", "Look up": "n_library", "My fund": "n_fund", Decide: "n_trade", Companies: "n_file", Rivals: "n_houses", Market: "n_markets", Records: "n_score"};

window.homePart = get => ({
  hmJob: ls.get("homejob2", "day"), hmCo: ls.get("homeco", null),
  hmKey(name) { return SEC[name] || "fund"; }, hmIcon: name => ICON[name] || "n_home",
  tint() { requestAnimationFrame(() => { const m = document.querySelector("meta[name=theme-color]"); if (m) m.content = getComputedStyle(document.body).getPropertyValue("--sec").trim() || m.content; }); },      // the phone's own status bar takes the colour of the section
  get hmSec() { return this.tab === "home" ? this.hmJob : SEC[this.section] || "fund"; },
  hmSet(k) { this.hmJob = k; ls.set("homejob2", k); },
  hmKeys(e) { const L = this.hmTiles.map(t => t.k), i = L.indexOf(this.hmJob), n = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: L.length - 1}[e.key]; if (n === undefined) return; e.preventDefault(); this.hmSet(L[(n + L.length) % L.length]); this.$nextTick(() => document.querySelector(".jt[aria-selected=true]")?.focus()); },
  hmPick(isin) { this.hmCo = {isin, symbol: this.symOf(isin) || isin}; ls.set("homeco", this.hmCo); },
  get hmC() { const R = (this.pg.fund?.rows || []).filter(r => r.isin); return this.hmCo || [...R].filter(r => r.w && r.a > 0).sort((a, b) => b.a - a.a)[0] || R[0] || null; },
  get hmHeld() { const c = this.hmC, r = c && this.pg.fund?.rows?.find(r => r.isin === c.isin); return !c || !this.pg.fund?.held ? "" : r ? `You hold ${this.p2(this.all1(r))}, the benchmark ${this.p2(r.b || 0)}.` : "Neither you nor your benchmark holds it."; },
  get hmDay() { return new Date().toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "long"}); },

  openHome() {                               // in the order a reader sees them; each answer fills its own line when it arrives
    this.names(); this.pull("day", "f_day", {f: this.insF});
    this.pull("fund", "fund", this.fp).then(f => { if (!f?.held) return; this.pull("next", "next", this.fp).then(() => { this.pull("season", "season", this.fp); if (this.dk.key !== "me") this.pull("ship", "ship", {key: this.dk.key}); }); });
  },

  get hmTiles() {
    const f = this.pg.fund, n = this.pg.next, c = this.hmC, m = this.bd.find(r => /NIFTY50$/.test(r.key)) || this.bd[0], D = this.dks;
    const y = this.pg.day, W = this.insW, me = x => W ? W[x[0]]?.[0] || 0 : x[5], t = y && y.rows.filter(x => x[17] === y.at && x[6] != null).reduce((s, x) => s + me(x) * x[6] / 100, 0);
    return [
      {k: "day", name: "Start my day", icon: "n_today", now: y ? `Fund ${one(+t.toFixed(2))}% on ${y.weekday}` : "What changed since you last looked"},
      {k: "fund", name: "Check my fund", icon: "n_fund", now: f?.now?.gap != null ? `${one(f.now.gap)} points since ${f.now.from.replace(/ \d{4}$/, "")}` : "Benchmark, risk, results, alerts"},
      {k: "time", name: "See my timeline", icon: "trend", now: "Every bet, beside a rival's"},
      {k: "deal", name: "Decide a trade", icon: "n_trade", now: n?.ask?.length ? `${n.ask.length} questions to settle` : "Buy, sell, compare, try out"},
      {k: "co", name: "Study a company", icon: "n_file", now: c ? `${c.symbol}, or any other` : "Chart, business, owners, brokers"},
      {k: "riv", name: "Watch my rivals", icon: "n_houses", now: D ? `${D.schemes.length.toLocaleString("en-IN")} funds, ${D.people.length} managers` : "Every house and manager"},
      {k: "mkt", name: "Follow the market", icon: "n_markets", now: m ? `${m.name} ${this.chg(m)}` : "Prices, news, outside forces"},
      {k: "look", name: "Look something up", icon: "n_library", now: "Any word, any document"}];
  },

  get hmJobs() {
    const f = this.pg.fund, n = this.pg.next, s = this.pg.season, sh = this.pg.ship, y = this.pg.day, c = this.hmC, S = c?.symbol || "a company", i = c?.isin || "", go = (...a) => () => this.to(...a);
    const risk = f?.risky?.[0], A = (this.al?.rows || []).filter(a => this.isOpen(a)), hi = A.filter(a => a.level === "High").length, md = A.filter(a => a.level === "Medium").length;
    const near = this.bd.slice(0, 4).map(r => `${r.name} ${this.chg(r)}`).join(", "), top = (n?.build || []).filter(r => r.way > 0).slice(0, 3).map(r => r.symbol).join(", ");
    const W = this.insW, me = x => W ? W[x[0]]?.[0] || 0 : x[5], M = (y?.rows || []).filter(x => x[17] === y.at && x[6] != null && me(x) > 0).sort((a, b) => Math.abs(me(b) * b[6]) - Math.abs(me(a) * a[6])), pt = x => `${x[2]} ${x[6] < 0 ? "fell" : "rose"} ${Math.abs(x[6]).toFixed(1)}%`, day0 = y ? M.reduce((t, x) => t + me(x) * x[6] / 100, 0) : null, st = (y?.stories || []).filter(x => x.mine.length), rv = y?.rivals || [], DID = {N: "bought into", X: "sold all its", A: "added to", T: "cut"}, w = "Reading last night's figures.";
    return {
      day: [
        ["What moved my fund, and why?", M[0] ? `The fund moved ${one(+day0.toFixed(2))}% on ${y.weekday}. ${pt(M[0])}${M[0][13] ? `: ${M[0][13].text.replace(/[.?!]+$/, "")}` : ", and nothing filed or printed explains it"}.` : y ? "No prices for your shares yet." : w, go("moved")],
        ["What has the market not joined up yet?", st[0]?.title || (y ? "No story touches your shares today." : w), st[0] ? go("gaps", "s", st[0].id) : go("gaps")],
        ["Is there another one?", st[1]?.title || (y ? "Every story, with the case against it." : w), st[1] ? go("gaps", "s", st[1].id) : go("gaps")],
        ["What should I buy, hold back on or sell?", "Six questions answered for every company, from results, price, news, chart and other funds.", go("read")],
        ["What did my rivals just do?", rv.length ? rv.slice(0, 2).map(r => `${r[0]} ${DID[r[3]]} ${r[2]}${r[3] === "A" || r[3] === "T" ? ` by ${Math.abs(r[4]).toFixed(0)}%` : r[3] === "X" ? " shares" : ""}`).join("; ") + `. ${y.month} files.` : y ? "No large trade in the newest files." : w, go("rivals")],
        ["Which outside force is moving?", y?.drivers?.[0]?.gauge ? `${y.drivers.slice(0, 2).map(g => g.gauge.name).join(" and ")} moved most this month. See who gains and who loses.` : "Oil, metals, the rupee, rates, war, rules and rain.", go("drivers")],
        ["Does anything need me now?", this.al ? A.length ? `${hi} high and ${md} medium alerts are open.${y?.votes?.length ? ` ${y.votes.length} shareholder votes are due.` : ""}` : "No open alerts." : "Filings, price jumps and limits on your holdings.", go("alerts")],
        ["Take me through the whole day", "Before the open, while the market is open, and after the close.", go("today")]],
      look: [
        ["Find a word in articles, filings, calls and annual reports", "Every page that uses it, with the page number and the date it became public.", go("library")],
        ["Who is taking market share from whom?", "Cars, two-wheelers, trucks, three-wheelers and tractors sold each month, by maker, beside what you own.", go("sales")],
        ["What is the price of something, and what moves with it?", "Copper, crude, the rupee, any share or index.", go("markets")],
        ["Which website has the figure I need?", "Vehicle sales, freight, ports, fuel, foreign money and ratings, and direct links to any company's page elsewhere.", go("sites")],
        ["Where does a number come from?", "Every source we use, how far back it goes, and how each measure is worked out.", go("sources")],
        ["What has a company said and filed?", "Its calls, annual reports, presentations and exchange filings.", go("file", i, "papers")],
        ["Work with the figures in Excel", "Download any table, or build one from a word.", go("excel")]],
      fund: [
        ["Am I ahead of my benchmark?", f?.now?.gap != null ? `${one(f.now.gap)} points since ${f.now.from}: fund ${one(f.now.fund)}%, benchmark ${one(f.now.bench)}%.` : f?.head || "Every holding beside its benchmark weight.", go("fund")],
        ...this.dk?.key?.startsWith("s-") ? [["I have traded since. Can the desk use my holdings?", this.up ? `Yes. Every page uses your list of ${this.dayf(this.up.on)}. Change it any time.` : "Type or paste them once. Every page, limit and alert then follows your list.", go("fund", "edit")]] : [],
        ["Show me my fund as a map", "Every holding sized by its weight and coloured by its move.", go("fund")],
        ["Does anything need me now?", this.al ? A.length ? `${hi} high and ${md} medium alerts are open.` : "No open alerts." : "Filings, price jumps and limits on your holdings.", go("alerts")],
        ["Where is my risk?", risk ? `${risk.symbol} causes ${Math.round(risk.part)}% of the likely straying from the benchmark.` : "The bets that cause it, and what would shrink them.", go("fund", "risk")],
        ["What did I catch, and what did I miss?", sh ? `Ahead in ${sh.win} of ${sh.n} months, ${one(sh.total)} points in all.` : "Month by month, company by company.", go("fund", "ship")],
        ["Which results should I prepare for?", s?.say?.at(-1) || "Your holdings by results date.", go("fund", "ahead")],
        ["Show me every panel at once", "Your fund, your markets, the Nifty 500 map and the news on one board.", go("today", "board")]],
      time: [
        ["Where was I right and wrong, month by month?", "Every sector and share you held more or less of than the benchmark, and what it earned or cost.", go("times")],
        ["What did a rival do that I did not?", "Their trades, what anyone could read that month, and what the share did next.", go("times")],
        ["What could I change now?", "The gaps between you and them where today's evidence points the same way.", go("times")],
        ["What do my own trades say about me?", "When you buy, when you sell, what you hold on to, and what each habit brought.", go("mirror")],
        ["Show me every fund's return against the benchmark", "All funds of your kind, by month, then by sector, then by share.", go("rivals")]],
      deal: [
        ["Which shares does our hedge model like, and which would it avoid?", "Every name since 17 December 2026, the reason, the result so far, and which mutual funds are buying or selling it.", go("hedging")],
        ["Do six separate readings agree with the model?", "Business, price, news, outside forces, chart and owners each say yes or no, then the best case on each side.", go("hedging", "team")],
        ["Does any rule or fund here have a real edge?", "Five questions that separate skill from luck, asked of the model, your fund and your rivals.", go("hedging", "edge")],
        ["Which shares have the strongest case right now?", "Each claim with its figures, its documents and the case against it.", go("ideas")],
        ["What should I settle first?", n?.ask?.[0]?.title || "The gaps that stand out, ranked.", go("next")],
        [`Should I buy ${S}?`, this.hmHeld || "Pros, cons, limits, costs and what rivals did.", () => this.setTr({isin: i, side: "buy"})],
        [`Should I sell ${S}?`, this.hmHeld || "The same checks, from the other side.", () => this.setTr({isin: i, side: "sell"})],
        ["I have two companies and room for one", "Both go through the same checks. The answer can be neither.", go("trade", "versus")],
        ["What if sales go up or down by 10%?", "Slide sales, prices and costs and watch profit, the share price and your fund move with them.", go("assume")],
        ["What if I changed a few weights?", this.tries1.length ? `You have ${this.tries1.length} changes waiting.` : "See risk, limits and past shocks before and after.", go("fund", "try")],
        ["What did I decide before, and was I right?", this.journal.length ? `${this.journal.length} decisions written down.` : "Your notes and how each one has done since.", go("trade", "journal")],
        ["Would futures or more cash have protected my fund?", "What each saved in falling quarters, what it cost in rising ones, and what SEBI allows.", go("hedging", "cover")],
        ["I'm stuck", "Say what the problem is and get the page that settles it.", go("stuck")]],
      co: [
        [`What happened to ${S}, and why?`, this.hmHeld || "The move, the reason, six questions answered and the case to buy, wait or sell.", go("file", i)],
        [`What does the chart of ${S} say?`, "One quarter to thirty years, with averages, volume and RSI, read in words.", go("file", i, "chart")],
        [`What is the proof for and against ${S}?`, "Cash, returns on capital, orders, price, calls and chart, each with its document.", go("file", i, "proof")],
        [`Show me everything Screener has on ${S}`, "Every table, with a link to the same place on Screener.", go("file", i, "screener")],
        [`What if ${S}'s sales go up or down?`, "Change sales, prices, materials or the P/E and see the profit and the share price that follow.", go("file", i, "assume")],
        [`Do the numbers say ${S} deserves its place?`, "Six measurements, what it adds to your fund's risk, and what each weight would do.", go("file", i, "quant")],
        ["Did the chief sound sure on the last call?", "Each chief against their own earlier calls, with the questions they would not answer.", go("calls")],
        ["Where do the accounts not add up?", "Eleven checks for figures that stopped fitting each other, company by company.", go("checks")],
        ["Which new share offers are coming, and who gets the money?", "Price, bids, grey market premium, and how much goes to the business, to lenders and to the sellers.", go("ipo")],
        ["Is the business getting better?", "Sales, profit, cash and returns by year and quarter, beside its peers.", go("file", i, "numbers")],
        [`Show me the balance sheet, profit and cash flow of ${S}`, "All three statements as filed, ten years of history, and what brokers assume next.", go("file", i, "books")],
        ["What could move the share?", "Oil, the rupee, rates, policy and more, each with how sure we are.", go("file", i, "factors")],
        [`Which promoters and funds hold ${S}, and what do brokers say?`, "Shareholding at each quarter end, each mutual fund's weight beside its benchmark, and every public broker view.", go("file", i, "owners")],
        ["What has the company said and filed?", "Earnings calls, annual reports, presentations and exchange filings.", go("file", i, "papers")],
        ["Find companies that fit my rules", "Screen the Nifty 500 with your fund's weight beside every figure.", go("screen")]],
      riv: [
        ["Where do I rank against funds of my kind?", "The newest NAV and your place over a week, a month, a year and up to ten years, beside every rival.", go("ranks")],
        ["How am I doing against each rival, month by month?", "The whole fund, then the sector, then the share: weights, trades, and what each won or lost.", go("rivals")],
        ["What did my rivals just buy and sell?", "The newest month's trades of every fund of your kind.", go("money")],
        ["Which funds look most like mine?", "Shared holdings, and what they do differently.", () => this.dk?.key?.startsWith("s-") ? this.to("boat", this.dk.key) : this.to("boat")],
        [`Which mutual funds hold ${S}, and how much?`, "The share as a % of each fund's money, beside the weight in its own benchmark.", go("houses", "who", i)],
        ["Which managers are really different?", "How different each portfolio is today, and how far ahead of its benchmark the fund finished over the past one, three and five years.", go("houses", "skill")],
        ["Open any house, manager or fund", this.dks ? `${this.dks.houses.length} fund houses.` : "Pick a house to see its funds.", go("houses")]],
      mkt: [
        ["How are the markets?", near || "India and the world, with charts.", go("markets")],
        ["What is the news saying?", this.d?.news?.[0]?.title || "Headlines linked to the sectors they touch.", go("news")],
        ["What if oil, the rupee or metals move?", "Move a slider and see what it does to you and to each rival.", go("ahead")],
        ["Which outside force is moving, and who feels it?", "Oil, metals, the rupee, rates, monsoon and policy.", go("drivers")],
        ["Which sectors are leading?", "Every sector, with what pushes it.", go("sectors")],
        ["Who sells to whom in India?", "Money flows between 35 sectors, from official tables.", go("supply")],
        ["Read me the morning brief", "The day in one page of text.", () => this.go("brief", "daily")]]}[this.hmJob] || [];
  },

  get hmChips() {                             // one tap instead of typing
    const n = this.pg.next, big = (this.pg.fund?.rows || []).filter(r => r.isin && r.w).sort((a, b) => b.w - a.w), co = (i, s) => ({t: s, on: this.hmC?.isin === i, go: () => this.hmPick(i)}), uniq = L => L.filter((x, i) => x.t && L.findIndex(y => y.t === x.t) === i).slice(0, 8);
    if (["fund", "day"].includes(this.hmJob)) return this.dkperson ? this.dkfunds.slice(0, 6).map(s => ({t: s.name, on: s.key === this.dk.key, go: () => this.setDesk(s.key)})) : [];
    if (this.hmJob === "deal") return uniq((n?.ask || []).map(a => co(a.isin, a.symbol)));
    if (this.hmJob === "co") return uniq([...this.recentf.slice(0, 4).map(i => co(i, this.symOf(i))), ...big.map(r => co(r.isin, r.symbol))]);
    if (this.hmJob === "look") return ["freight rates", "rare earth", "price hike", "order book", "GST"].map(w => ({t: w, go: () => this.to("library", w)}));
    if (this.hmJob === "mkt") return (this.recent.length ? this.recent : ["crude", "rupee", "repo rate", "gold", "steel", "monsoon"]).slice(0, 6).map(w => ({t: w, go: () => this.to("markets", w)}));
    return [];
  },
});
}
