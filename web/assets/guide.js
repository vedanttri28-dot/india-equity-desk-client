/* The Chatbot: a panel that stays beside every page, with two helpers (operator, 27 Dec 2026). "site" answers only from this dashboard (brain.py, rag.py, guide.py) and also opens pages,
   sets sliders and switches funds. "ai" is Gemini for any other question; it sees nothing of this site. The reader picks one when the panel opens and can change at the top; each
   keeps its own talk, in this tab only (sessionStorage). Without a key Gemini opens in a tab of its own with the question copied. */
"use strict";
window.gdMd = (() => {                         // the few marks the model may use, everything else escaped first
  const esc = s => s.replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const line = s => esc(s).replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|\s)\*([^*\s][^*]*)\*(?=[\s.,;:]|$)/g, "$1<i>$2</i>").replace(/\s?\[(\d{1,2})\]/g, '<sup class="gds">$1</sup>');
  return text => {
    const out = []; let L = [], T = [];
    const flush = () => { if (L.length) { out.push(`<ul>${L.map(x => `<li>${x}</li>`).join("")}</ul>`); L = []; } if (T.length) { const [h, ...r] = T.filter(c => !c.every(x => /^:?-+:?$/.test(x))); out.push(`<div class="gdtb"><table><thead><tr>${h.map(c => `<th>${line(c)}</th>`).join("")}</tr></thead><tbody>${r.map(c => `<tr>${c.map(x => `<td>${line(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`); T = []; } };
    for (const s of String(text).split("\n").map(s => s.trim())) {
      const li = /^(?:[-•*]|\d{1,2}[.)])\s+(.+)/.exec(s);
      if (/^\|.*\|$/.test(s)) { if (L.length) flush(); T.push(s.slice(1, -1).split("|").map(c => c.trim())); } else if (li) { if (T.length) flush(); L.push(line(li[1])); } else { flush(); if (s) out.push(`<p>${line(s.replace(/^#+\s*/, ""))}</p>`); }
    }
    flush(); return out.join("");
  };
})();
window.guidePart = get => {
  const ls = () => { try { return localStorage; } catch { return {getItem: () => null, setItem() {}}; } };
  let m = {}; try { m = JSON.parse(sessionStorage.getItem("guide")) || {}; } catch { /* a private window without storage starts empty */ }
  const ISIN = /^IN[A-Z0-9]{10}$/, WITH = ["file", "assume", "quant", "calls", "checks", "trade"];
  return {
    gdOn: !!m.on && innerWidth >= 1280, gdQ: "", gdBusy: false, gdLogs: m.logs?.site ? m.logs : {ai: [], site: []}, gdWay: m.logs?.site ? m.way || "" : "", gdC: m.c || "", gdT: m.t || "", gdAi: null, gdWeb: false, gdHow: "",
    get gdLog() { return this.gdLogs[this.gdWay] || []; },
    gdPush(w, x) { this.gdLogs[w] = [...this.gdLogs[w], x].slice(-24); },
    gdKeep() { try { sessionStorage.setItem("guide", JSON.stringify({on: this.gdOn, logs: this.gdLogs, way: this.gdWay, c: this.gdC, t: this.gdT})); } catch { /* the talk is then forgotten on reload */ } if (document.body.classList.contains("gdon") !== this.gdOn) { document.body.classList.toggle("gdon", this.gdOn); setTimeout(() => dispatchEvent(new Event("resize")), 60); } },
    async gdMode() { if (this.gdAi !== null || !this.insF) return; try { const r = await get("f_ask", {q: "", f: this.insF}); this.gdAi = !!r.ai; this.gdWeb = !!r.web; this.gdHow = r.how || ""; } catch { /* asked again when the panel opens next */ } },      // no key on the clients' app: nothing to choose
    gdPick2(w) { this.gdWay = w; this.gdKeep(); this.$nextTick(() => { document.getElementById("gdq")?.focus(); this.gdDown(); }); },
    get gdMine() { return !!this.bp; },                                       // holdings typed on this site: they go to Google only while the reader's own switch is on
    get gdFoot() {
      if (!this.gdWay) return "";
      if (this.gdWay === "ai") return this.gdAi === false ? "Gemini is Google's. What you paste there goes to Google." : "Your question goes to Google, which may read it and use it to improve its products. Nothing you typed on this site goes along.";
      return this.gdAi ? `An AI writes the answer from what this site holds, and every figure is checked against its source. Your question and the passages it needs go to Google, which may read them; ${this.gdMine && this.gdShare ? "your own list goes too when you ask about it." : "holdings you typed do not."}` : "Answers come from this site only. Your question stays here.";
    },
    gdCopy(q) { navigator.clipboard?.writeText(q).catch(() => { const t = Object.assign(document.createElement("textarea"), {value: q}); document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); }); },
    gdShare: ls().getItem("gdshare") === "1", gdSetShare(v) { this.gdShare = v; try { ls().setItem("gdshare", v ? "1" : "0"); } catch { /* off again after a reload */ } },
    gdOpen(v = true) { this.gdOn = v; if (v) this.gdMode(); this.gdKeep(); if (v) this.$nextTick(() => { (document.getElementById("gdq") || document.querySelector(".gdw2 button:not(:disabled)"))?.focus(); this.gdDown(); }); else document.querySelector(".gdb")?.focus(); },
    gdDown() { const e = document.querySelector(".gdl"); if (e) e.scrollTop = e.scrollHeight; },
    get gdHere() { return WITH.includes(this.tab) && ISIN.test(this.arg) ? this.arg : ""; },
    get gdTry() {
      if (this.gdWay === "ai") return ["What does a repo rate cut do to truck loans?", "How do carmakers hedge steel prices?", "Explain operating leverage simply", "Who are the big makers of EV batteries?"];
      if (this.gdAi) return this.gdHere ? ["Why did it move?", "What is the case for and against it?", "What did its management promise?", "What if its sales fall 10%?"] : {
        fund: ["Why is my fund behind or ahead?", "Which rule am I closest to breaking?", "Which holdings report next?"], rivals: ["What do my rivals own that I do not?", "What are my blind spots?"], ipo: ["Which open offers get the most bids?"], hedging: ["Has the model proven anything yet?", "What would cash have saved me?"]}[this.tab] || ["Why did Bosch fall?", "Who is exposed to rare earth magnets?", "Compare Maruti and Hyundai", "Where is my fund weaker than its rivals?"];
      return this.gdHere ? ["Why did it move?", "Is it expensive?", "What if its sales fall 10%?", "Does its chief sound sure?", "Do the numbers add up?"] : {
        fund: ["How risky is my portfolio?", "Which holding hurt me most?", "Why is my fund behind?"], rivals: ["What did other funds buy?", "My blind spots", "Hits and misses"], home: ["What moved today?", "What if oil goes up 10%?", "Which shares should I avoid?", "What if sales fall 5%?"],
        ipo: ["Can I trust the grey market premium?", "Oswal Cables IPO"], hedging: ["Which trades did you find for me?", "Does the model work?", "Protect my fund"]}[this.tab] || ["Why did Bosch fall?", "What if sales go up 10%?", "Compare Maruti and Hyundai", "Tractor sales"];
    },
    async gdAsk(text) {
      const q = (text ?? this.gdQ).trim(); if (!q || this.gdBusy) return; if (!this.gdWay) this.gdWay = "site";
      const w = this.gdWay, L = this.gdLogs[w], ai = w === "ai", h = []; this.gdQ = ""; this.gdBusy = true;
      for (let i = 0; i < L.length; i++) { const a = L[i + 1]; if (L[i].q && a && !a.q) h.push([L[i].q.slice(0, 400), (a.text || (a.say || []).join(" ")).slice(0, 900)]); }
      this.gdPush(w, {q}); this.$nextTick(() => this.gdDown());
      const at = {f: this.insF, c: this.gdHere || this.gdC, t: this.gdT};
      let r; try { r = await get("f_ask", ai ? {q: q.slice(0, 600), f: this.insF, w: "g", h: JSON.stringify(h.slice(-3))} : {q: q.slice(0, 600), ...at, n: window.TS?.n ?? 6, h: JSON.stringify(h.slice(-3)), ...(this.gdShare && this.gdAi && this.bp ? {p: this.bp} : {})}); } catch { r = {say: ["The answer did not arrive. Check the connection and ask again."], go: [], err: 1}; }
      if (!r.err) this.gdAi = !!r.ai;
      const {say = [], go = [], pick, swap: fund, alt, put, search, fixed, jump} = r;
      this.gdPush(w, {text: r.text || "", src: r.src || [], own: r.own || [], ask: r.ask || [], note: r.note || "", ai: !!r.text && !r.raw, none: r.none ? q : "", open: r.open ? q : "", on: !ai && !!r.ai, say, go, pick, fund, alt, put, search, rest: r.q || "", fixed: fixed?.length ? fixed.map(x => x[1]).join(", ") : ""}); if (!r.err) { this.gdC = r.c || ""; this.gdT = r.t || ""; }
      this.gdBusy = false; if (jump && fund) this.gdFund(fund); else if (jump && go[0]) this.gdGo(go[0][0], put, true); this.gdKeep(); this.$nextTick(() => this.gdDown());
    },
    gdGo(h, p, stay) {                        // an answer can also set the sliders of the page it opens
      if (p) for (const k in p) if (k.startsWith("as.")) INS.put(k, p[k]); if (p?.versus && h === "trade/versus") h += "/" + p.versus.join(",");
      const same = location.hash === "#/" + h; location.hash = "#/" + h; if (same || p) dispatchEvent(new Event("insredraw")); if (innerWidth < 1100 && !stay) this.gdOpen(false);
    },
    gdFund(f) { this.setDesk(f[0]); this.gdPush(this.gdWay, {say: [`Done. Every page now follows ${f[1]}.`], go: [["fund", "Its portfolio"], ["rivals", "Beside its rivals"]]}); this.gdKeep(); this.$nextTick(() => this.gdDown()); },
    gdPick(p, rest) { this.gdAsk(`${p[1]} ${rest}`.trim()); },
    gdFind(w) { this.q = w; this.askLib(); if (innerWidth < 1100) this.gdOpen(false); },
    gdNew() { this.gdLogs[this.gdWay] = []; this.gdWay = ""; this.gdC = this.gdT = ""; this.gdKeep(); this.$nextTick(() => (document.getElementById("gdq") || document.querySelector(".gdw2 button:not(:disabled)"))?.focus()); },
  };
};
