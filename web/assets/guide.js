/* The Guide: a panel that stays beside every page. guide.py understands the sentence; this file shows the talk and opens the page. The talk lives in this tab only (sessionStorage). */
"use strict";
window.guidePart = get => {
  let m = {}; try { m = JSON.parse(sessionStorage.getItem("guide")) || {}; } catch { /* a private window without storage starts empty */ }
  const ISIN = /^IN[A-Z0-9]{10}$/, WITH = ["file", "assume", "quant", "calls", "checks", "trade"];
  return {
    gdOn: !!m.on && innerWidth >= 1280, gdQ: "", gdBusy: false, gdLog: m.log || [], gdC: m.c || "", gdT: m.t || "",
    gdKeep() { try { sessionStorage.setItem("guide", JSON.stringify({on: this.gdOn, log: this.gdLog.slice(-24), c: this.gdC, t: this.gdT})); } catch { /* the talk is then forgotten on reload */ } if (document.body.classList.contains("gdon") !== this.gdOn) { document.body.classList.toggle("gdon", this.gdOn); setTimeout(() => dispatchEvent(new Event("resize")), 60); } },
    gdOpen(v = true) { this.gdOn = v; this.gdKeep(); if (v) this.$nextTick(() => { document.getElementById("gdq")?.focus(); this.gdDown(); }); else document.querySelector(".gdb")?.focus(); },
    gdDown() { const e = document.querySelector(".gdl"); if (e) e.scrollTop = e.scrollHeight; },
    get gdHere() { return WITH.includes(this.tab) && ISIN.test(this.arg) ? this.arg : ""; },
    get gdTry() {
      return this.gdHere ? ["Why did it move?", "Is it expensive?", "What if its sales fall 10%?", "Does its chief sound sure?", "Do the numbers add up?"] : {
        fund: ["How risky is my portfolio?", "Which holding hurt me most?", "Why is my fund behind?"], rivals: ["What did other funds buy?", "My blind spots", "Hits and misses"], home: ["What moved today?", "What if oil goes up 10%?", "Which shares should I avoid?", "What if sales fall 5%?"],
        ipo: ["Can I trust the grey market premium?", "Oswal Cables IPO"], hedging: ["Does the model work?", "Protect my fund", "The committee"]}[this.tab] || ["Why did Bosch fall?", "What if sales go up 10%?", "Compare Maruti and Hyundai", "Tractor sales"];
    },
    async gdAsk(text) {
      const q = (text ?? this.gdQ).trim(); if (!q || this.gdBusy) return; this.gdQ = ""; this.gdBusy = true; this.gdLog.push({q}); this.$nextTick(() => this.gdDown());
      let r; try { r = await get("f_guide", {q: q.slice(0, 240), f: this.insF, c: this.gdHere || this.gdC, t: this.gdT}); } catch { r = {say: ["The answer did not arrive. Check the connection and ask again."], go: [], err: 1}; }
      const {say = [], go = [], pick, swap: fund, alt, put, search, fixed, jump} = r; this.gdLog.push({say, go, pick, fund, alt, put, search, rest: r.q || "", fixed: fixed?.length ? fixed.map(x => x[1]).join(", ") : ""}); this.gdLog = this.gdLog.slice(-24); if (!r.err) { this.gdC = r.c || ""; this.gdT = r.t || ""; }
      this.gdBusy = false; if (jump && fund) this.gdFund(fund); else if (jump && go[0]) this.gdGo(go[0][0], put, true); this.gdKeep(); this.$nextTick(() => this.gdDown());
    },
    gdGo(h, p, stay) {                        // an answer can also set the sliders of the page it opens
      if (p) for (const k in p) if (k.startsWith("as.")) INS.put(k, p[k]); if (p?.versus && h === "trade/versus") h += "/" + p.versus.join(",");
      const same = location.hash === "#/" + h; location.hash = "#/" + h; if (same || p) dispatchEvent(new Event("insredraw")); if (innerWidth < 1100 && !stay) this.gdOpen(false);
    },
    gdFund(f) { this.setDesk(f[0]); this.gdLog.push({say: [`Done. Every page now follows ${f[1]}.`], go: [["fund", "Its portfolio"], ["rivals", "Beside its rivals"]]}); this.gdKeep(); this.$nextTick(() => this.gdDown()); },
    gdPick(p, rest) { this.gdAsk(`${p[1]} ${rest}`.trim()); },
    gdFind(w) { this.q = w; this.askLib(); if (innerWidth < 1100) this.gdOpen(false); },
    gdNew() { this.gdLog = []; this.gdC = this.gdT = ""; this.gdKeep(); document.getElementById("gdq")?.focus(); },
  };
};
