"""The Timeline page: what you bet on month by month, what paid, what one rival did differently, what was public when they did it, and what is worth changing.

A bet is a weight that differs from the benchmark's. What it earned in a month = (weight at the start less the benchmark's) x (the share's return less the benchmark's), in basis points of the fund, before costs (rivals.earned).
A hit is a bet that earned something over the period, a miss one that cost something. Nothing here is a forecast, and no rule below was tuned on returns.

Fund houses never say why they traded. So a trade is set beside what anyone could read on that day: the newest results, filings of the weeks before and what the price had done. Nothing published after the month's end is shown as a reason for it.

What is worth changing, by fixed rules (weights in % of the fund, `case` = the six questions of reading.py):
  buy    you hold at least 0.5 less than the rivals do on average, two or more of them hold it, and the case is to buy
  cut    you hold at least 0.25 more than the benchmark, it cost you over the period, and the case is to sell, or it leans against and our model avoids it
  bank   the same overweight, it paid, but the case has turned to sell
  keep   the same overweight, it cost you, but the case is still to buy: the price fell, not the business
  leave  you hold more than the benchmark, and two or more rivals sold over the last three months while none bought
"""
import re
import statistics as st
from datetime import date, timedelta
from pathlib import Path

import boat as B
import notes as N
import reading as X
import rivals as R
import today as T
import why as W

BET = 0.25                                                                     # a gap under a quarter of a per cent of the fund is not counted as a bet
OWN = N.mark(Path(__file__))                                                   # a change here reworks this page only (not in boat.CODE)
GOOD = {"deal", "order", "sales", "plant", "money", "price", "stop", "rating", "people", "press", "legal"}
SPUN = R.SPUN
r2 = lambda x: None if x is None else round(float(x), 2)
pl = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
up = lambda x: "rose" if x > 0 else "fell"


def tip(v):
    """Every month we hold, also when the page shows only some of them."""
    return v.get("all") or v["months"]


def prev(v, p):
    ps = [v["start"]] + v["months"]
    return ps[ps.index(p) - 1]


def grown(xs):
    a = 1.0
    for x in xs:
        a *= 1 + (x or 0) / 100
    return 100 * (a - 1)


def moves(v, k, i, ps):
    """This fund's trades in one share: [month, code, change in shares %, crore, bp of the fund]."""
    out = []
    for p in ps:
        x = ((v["mv"].get(k, {}).get(p)) or {}).get("m", {}).get(i)
        if x:
            out.append([p, *x])
    return out


def stance(v, k, i, ps):
    """What one fund did with one share over the period, as the end of a sentence."""
    w0, w1, mv = v["w"][k].get(prev(v, ps[0]), {}).get(i, 0), v["w"][k].get(ps[-1], {}).get(i, 0), moves(v, k, i, ps)
    new, out = next((m for m in mv if m[1] == "N"), None), next((m for m in reversed(mv) if m[1] == "X"), None)
    got = str(i) in v["gift"].get(k, {})
    if w0 < .02 and got:
        return f"received it when {SPUN[v['rows'][i][3]][3]}, and " + (f"sold it all by {T.month(ps[-1])}" if w1 < .02 else f"had {w1:.1f}% of the fund in it by {T.month(ps[-1])}")
    if w0 < .02 and not new:
        return "never held it"
    if w0 < .02:
        s = f"bought it in {T.month(new[0])}"
        return s + (f" and sold it all in {T.month(out[0])}" if out and w1 < .02 else f" and had {w1:.1f}% of the fund in it by {T.month(ps[-1])}")
    if w1 < .02:
        return f"held {w0:.1f}% at the start and sold it all" + (f" in {T.month(out[0])}" if out else "")
    q = 1.0
    for m in mv:
        q *= 1 + (m[2] or 0) / 100 if m[1] in "AT" else 1
    did = f"bought {100 * (q - 1):.0f}% more shares" if q > 1.08 else f"cut the number of shares by {100 * (1 - q):.0f}%" if q < .92 else "hardly traded it"
    return f"held {w0:.1f}% at the start, {did} and ended at {w1:.1f}%"


def results(con, isin, z):
    """The newest quarter that was public at moment z, against the same quarter a year before. As filed; None when we hold no such pair."""
    rows = con.execute("SELECT period_end, line_item, basis, value, announced_at, source_url FROM company_financials WHERE isin = ? AND period_type = 'Q' AND line_item IN ('revenue', 'ebitda', 'interest_earned') AND announced_at <= ? AND value IS NOT NULL ORDER BY announced_at", (isin, z)).fetchall()
    g = {}
    for e, k, b, x, at, u in rows:
        g.setdefault((b, k), {}).setdefault(e, (x, at, u))
    for k, word in (("revenue", "sales"), ("interest_earned", "interest earned")):
        for b in ("consolidated", "standalone"):
            q = g.get((b, k))
            if not q:
                continue
            e = max(q)
            old = q.get(f"{int(e[:4]) - 1}{e[4:]}")
            if not old or old[0] <= 0 or (date.fromisoformat(z[:10]) - date.fromisoformat(q[e][1][:10])).days > 130:
                continue
            s = 100 * (q[e][0] / old[0] - 1)
            t = f"Results for the quarter to {T.month(e[:7])}: {word} {'up' if s > 0 else 'down'} {abs(s):.0f}% on a year before"
            o = g.get((b, "ebitda")) or {}
            a = o.get(f"{int(e[:4]) - 1}{e[4:]}")
            if e in o and a and a[0] > 0 and o[e][0] > 0:
                y = 100 * (o[e][0] / a[0] - 1)
                t += f", operating profit {'up' if y > 0 else 'down'} {abs(y):.0f}%"
            return {"on": T.day(q[e][1][:10]), "text": t + ".", "url": q[e][2], "source": "Results filed with the NSE", "at": q[e][1]}
    return None


def public(con, v, i, p, buy):
    """What anyone could read when a fund traded in month p. Nothing later than the last day of that month."""
    isin, end = v["rows"][i][3], B.month_end(con, p)
    z = f"{end}T23:59:59+05:30"
    a = f"{(date.fromisoformat(p + '-01') - timedelta(days=45)).isoformat()}T00:00:00+05:30"
    out = []
    ms = v["months"]
    j = ms.index(p)
    before = [m for m in ms[max(0, j - 3):j] if v["r"][m].get(i) is not None and v["bench"]["month"].get(m) is not None]
    if len(before) == 3:
        x = grown(v["r"][m][i] for m in before) - grown(v["bench"]["month"][m] for m in before)
        out.append({"on": "Price", "text": f"In the three months before, the share had {'beaten' if x > 0 else 'lagged'} the benchmark by {abs(x):.0f} points" + ((", so they bought strength." if x > 5 else ", so they bought it after a fall." if x < -5 else ".") if buy else (", so they sold into strength." if x > 5 else ", so they sold a share that was already weak." if x < -5 else ".")), "url": None, "source": "NSE closing prices"})
    q = results(con, isin, z)
    if q:
        out.append(q)
    seen = 0
    for f in W.filings(con, isin, a, z):
        if f["kind"] in GOOD and seen < 2 and len(f["text"]) > 24:
            seen += 1
            out.append({"on": T.day(f["at"][:10]), "text": f"{f['label']}: {short(f['text'])}", "url": f["url"], "source": f["source"], "at": f["at"]})
    assert all((x.get("at") or "") <= z for x in out), "a reason cannot be newer than the trade"
    return [{k: x.get(k) for k in ("on", "text", "url", "source")} for x in out]


def short(s, n=190):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "\u2026"


def big(con, isin):
    return B.mem(("tpast", isin, OWN), lambda: W.past(con, isin, 2, 16))


def moved(con, isin, a, z):
    """The largest days between two dates, with the reason on file."""
    L = sorted((d for d in big(con, isin) if a < d["on"] <= z), key=lambda d: -abs(d["over"]))[:3]
    out = []
    for d in sorted(L, key=lambda d: d["on"]):
        y = d["why"][0] if d["why"] else None
        out.append({"on": d["when"], "move": float(d["move"]), "text": f"{y['label']}: {short(y['text'], 170)}" if y else f"No filing explains it. {d['note'] or ''}".strip(), "url": y["url"] if y else None, "source": y["source"] if y else "NSE closing prices"})
    return out


def lately(v, k, i, n=6):
    """Net change in this fund's number of shares over the last months, in %. -100 = sold out, None = no trade, 999 = new."""
    mv = moves(v, k, i, tip(v)[-n:])
    if not mv:
        return None
    if mv[-1][1] == "X":
        return -100
    if any(m[1] == "N" for m in mv):
        return 999
    q = 1.0
    for m in mv:
        q *= 1 + (m[2] or 0) / 100
    return 100 * (q - 1)


def now_say(v, me, o, i, more, gain, E):
    """What the call means today. (tone, label, sentence)"""
    last = tip(v)[-1]
    a, b, bm = (v["w"][me["key"]].get(last) or {}).get(i, 0), (v["w"][o["key"]].get(last) or {}).get(i, 0), v["b"][last].get(i, 0)
    r, late, who = E.get(v["rows"][i][3]), lately(v, o["key"], i), o["name"]
    case, line = (r["case"], r["line"]) if r else (None, "It is outside the shares we follow closely, so start with its accounts.")
    if gain > 0 and more:                                                      # they won by holding more
        if late is not None and late <= -25:
            return "bad", "Too late to copy", f"{who} {'has since sold all of it' if late <= -99 else f'has cut its shares by {-late:.0f}% in the last six months'}. The gain is behind them."
        if a >= b - .25:
            return "", "You have caught up", f"You hold {a:.1f}%, they hold {b:.1f}%. {line}"
        return {"buy": ("good", "Look at buying", f"You hold {a:.1f}%, they hold {b:.1f}%, and the case still stands. {line}"), "sell": ("bad", "Leave it", f"They still hold {b:.1f}%, but the case has turned. {line}")}.get(case, ("", "Wait for a better entry" if r else "Not known", f"You hold {a:.1f}%, they hold {b:.1f}%. {line}"))
    if gain > 0:                                                               # they won by holding less
        if a <= bm + .1:
            return "", "Already dealt with", f"You hold {a:.1f}%, no more than the benchmark's {bm:.1f}%. {line}"
        return {"sell": ("bad", "Look at cutting", f"You still hold {a:.1f}% against {bm:.1f}% in the benchmark. {line}"), "buy": ("good", "The case still stands", f"It cost you, but the reading is still to buy. {line}")}.get(case, ("", "Decide again", f"You hold {a:.1f}% against {bm:.1f}% in the benchmark. {line}"))
    if more:                                                                   # you won because they held more of a laggard
        return ("bad", "Stay out", f"They still hold {b:.1f}%. {line}") if case == "sell" else ("", "You were right to hold less", f"You hold {a:.1f}%, they hold {b:.1f}%. {line}")
    return {"buy": ("good", "Keep it", f"You hold {a:.1f}%, they hold {b:.1f}%. {line}"), "sell": ("bad", "Think about taking the gain", f"You hold {a:.1f}%. {line}")}.get(case, ("", "Hold, and watch it", f"You hold {a:.1f}%. {line}"))


def call(con, v, me, o, i, gain, ps, E, name):
    k, isin = o["key"], v["rows"][i][3]
    s = [prev(v, ps[0])] + ps
    wo, wm = [v["w"][k].get(p, {}).get(i, 0) for p in s], [v["w"][me["key"]].get(p, {}).get(i, 0) for p in s]
    more = sum(wo[:-1]) > sum(wm[:-1])
    ret, bm = grown(v["r"][p].get(i) for p in ps), grown(v["bench"]["month"].get(p) for p in ps)
    mt, mm = moves(v, k, i, ps), moves(v, me["key"], i, ps)
    lead = sorted((m for m in mt if (m[1] in "NA") == more), key=lambda m: -abs(m[4] or 0))
    t = lead[0] if lead and (lead[0][1] in "NX" or abs(lead[0][2] or 0) >= 8) else None
    since = None
    if t and ps.index(t[0]) + 1 < len(ps):
        q = ps[ps.index(t[0]) + 1:]
        since = f"From the end of that month it {up(grown(v['r'][p].get(i) for p in q))} {abs(grown(v['r'][p].get(i) for p in q)):.0f}%, the benchmark {up(grown(v['bench']['month'].get(p) for p in q))} {abs(grown(v['bench']['month'].get(p) for p in q)):.0f}%."
    tone, label, say = now_say(v, me, o, i, more, gain, E)
    r = E.get(isin)
    seen = isin.startswith("IN") and len(isin) == 12
    return {"isin": isin, "name": name(i), "seg": v["rows"][i][2], "gain": round(gain, 1), "more": more, "did": f"{o['name']} {stance(v, k, i, ps)}. You {stance(v, me['key'], i, ps)}.", "ret": r2(ret), "bm": r2(bm),
            "months": s, "o": wo, "me": wm, "b": [v["b"].get(p, {}).get(i, 0) for p in s], "px": [round(100 + grown(v["r"][p].get(i) for p in ps[:j]), 1) for j in range(len(s))], "bx": [round(100 + grown(v["bench"]["month"].get(p) for p in ps[:j]), 1) for j in range(len(s))],
            "ot": [m[:4] for m in mt], "mt": [m[:4] for m in mm], "trade": [t[0], t[1], t[2], t[3]] if t else None, "since": since,
            "public": public(con, v, i, t[0], t[1] in "NA") if t and seen else [], "moved": moved(con, isin, f"{s[0]}-31", B.month_end(con, ps[-1])) if seen else [],
            "now": {"tone": tone, "label": label, "text": say, "case": r and r["case"], "next": r and r.get("next")}}


def habits(v, k, ps):
    """How one fund's bets went: counted, not judged."""
    won, lost, over, under, n5, bets = [], [], 0.0, 0.0, 0.0, 0
    for p in ps:
        e, w, b = R.earned(v, k, p), v["w"][k].get(prev(v, p)), v["b"].get(prev(v, p), {})
        if not e:
            continue
        g = {i: w.get(i, 0) - b.get(i, 0) for i in e}
        for i, x in e.items():
            over, under = over + (x if g[i] > 0 else 0), under + (x if g[i] < 0 else 0)
            if abs(g[i]) >= BET:
                bets += 1
                (won if x > 0 else lost).append(abs(x))
        n5 += sum(e[i] for i in sorted(g, key=lambda i: -g[i])[:5])
    after = {"buy": [], "sell": []}
    for p in ps:
        q = tip(v)[tip(v).index(p) + 1:][:3]
        if len(q) < 3:
            continue
        for i, x in (((v["mv"].get(k, {}).get(p)) or {}).get("m") or {}).items():
            if x[0] in "NX" or abs(x[1] or 0) >= 10:
                rs = [v["r"][m].get(i) for m in q]
                if None not in rs:
                    after["buy" if x[0] in "NA" else "sell"].append(grown(rs) - grown(v["bench"]["month"][m] for m in q))
    last = v["months"][-1]
    w, b = v["w"][k].get(last, {}), v["b"][last]
    files = [p for p in ps if R.earned(v, k, p)]
    done = lambda a, side: {"n": len(a), "right": sum((x > 0) == (side == "buy") for x in a), "mid": r2(st.median(a)) if a else None}
    return {"key": k, "months": len(files), "bets": bets, "right": len(won), "win": r2(st.mean(won)) if won else None, "loss": r2(st.mean(lost)) if lost else None, "over": round(over, 1), "under": round(under, 1), "top5": round(n5, 1), "buy": done(after["buy"], "buy"), "sell": done(after["sell"], "sell"),
            "away": round(sum(abs(w.get(i, 0) - b.get(i, 0)) for i in set(w) | set(b)) / 2), "trades": round(sum(len(((v["mv"].get(k, {}).get(p)) or {}).get("m") or {}) for p in files) / len(files), 1) if files else None}


def lessons(v, me, o, h, g, ps):
    """What the counting says about the way you work, beside the rival. Each one carries its figures."""
    out, P = [], lambda x: f"{'+' if x > 0 else chr(8722)}{abs(x) / 100:.2f}%"
    pts = lambda x: f"{abs(x) / 100:.2f}%"
    if h["over"] < 0 < h["under"]:
        out.append(["You avoid well and pick less well", f"Shares you held less of than the benchmark added {pts(h['under'])}. Shares you held more of cost {pts(h['over'])}. The fund is earning its lead by leaving things out, so the names you add to deserve the harder questions."])
    elif h["under"] < 0 < h["over"]:
        out.append(["You pick well and pay for what you leave out", f"Shares you held more of added {pts(h['over'])}. Shares you held less of, or not at all, cost {pts(h['under'])}. Look at the large benchmark names you are light on: that is where the lead goes."])
    elif h["over"] or h["under"]:
        out.append(["Where the lead came from", f"What you held more of gave {P(h['over'])} and what you held less of gave {P(h['under'])}."])
    if h["win"] and h["loss"]:
        n = f"{h['right']} of {h['bets']} monthly bets paid"
        a = f"A good one earned {h['win'] / 100:.3f}% of the fund on average, a bad one cost {h['loss'] / 100:.3f}%."
        out.append(["Your wins are bigger than your losses" if h["win"] > h["loss"] * 1.08 else "Your losses are bigger than your wins" if h["loss"] > h["win"] * 1.08 else "Your wins and losses are the same size", f"{n}. {a}" + (" Cutting a losing overweight a little sooner would help more than being right more often." if h["loss"] > h["win"] * 1.08 else "")])
    if h["away"] and g["away"] and abs(h["away"] - g["away"]) >= 8:
        less = h["away"] < g["away"]
        out.append(["You stay closer to the benchmark" if less else "You stray further from the benchmark", f"{h['away']}% of your fund is different from the benchmark. For {o['name']} it is {g['away']}%. " + ("The same good idea therefore adds less to your fund than to theirs, and the same mistake costs you less." if less else "Your ideas, right or wrong, move the fund more than theirs do.")])
    if h["buy"]["n"] >= 5:
        b = h["buy"]
        t = f"{b['right']} of your {b['n']} sizeable purchases beat the benchmark over the next three months; the middle one {'beat' if b['mid'] > 0 else 'lagged'} it by {abs(b['mid']):.1f} points."
        if g["buy"]["n"] >= 5:
            t += f" For {o['name']} it was {g['buy']['right']} of {g['buy']['n']}."
        out.append(["How your purchases did", t])
    if h["sell"]["n"] >= 5:
        b = h["sell"]
        out.append(["How your sales did", f"{b['right']} of the {b['n']} shares you cut or sold went on to lag the benchmark over the next three months" + (", so most sales were right." if b["right"] > b["n"] * .55 else ", so many were sold too early." if b["right"] < b["n"] * .45 else ", about what a coin would give.")])
    seg = {}
    for f, s in ((me, 1), (o, 0)):
        for i, x in R.total(v, f["key"], ps).items():
            seg.setdefault(v["rows"][i][2] or "Other", [0, 0])[s] += x
    d = max(seg.items(), key=lambda kv: kv[1][0] - kv[1][1], default=None)
    if d and d[1][0] - d[1][1] >= 20:
        out.append([f"The largest gap is in {d[0][:1].lower() + d[0][1:] if not d[0].startswith('Cars and SUVs') else 'cars and SUVs'}", f"It gave {o['name']} {P(d[1][0])} and you {P(d[1][1])}."])
    return out


def changes(con, v, me, others, ps, E, name):
    """The five fixed rules of the docstring. At most five names each, the largest first."""
    last, k = tip(v)[-1], me["key"]                                             # what to do is about today, whichever months are being looked at
    w, b, mine = v["w"][k].get(last) or {}, v["b"][last], R.total(v, k, ps)
    live = [o for o in others if last in v["w"][o["key"]]]
    out = {x: [] for x in ("buy", "cut", "bank", "keep", "leave")}
    may = {}
    try:
        import mandate
        may = {i: mandate.may(con, k, v["rows"][i][3]) for i in range(len(v["rows"])) if v["rows"][i][3]}
    except Exception as e:
        print("timeline: no rulebook", repr(e))
    for i, row in enumerate(v["rows"]):
        r = E.get(row[3])
        if not r:
            continue
        a, bm, held = w.get(i, 0), b.get(i, 0), [(o["name"], v["w"][o["key"]][last].get(i, 0)) for o in live]
        avg, own, cost = sum(x for _, x in held) / len(held) if held else 0, sum(x > .02 for _, x in held), mine.get(i, 0)
        late = [lately(v, o["key"], i) for o in live]
        sold, bought = sum(x is not None and x <= -8 for x in late), sum(x is not None and x >= 8 for x in late)
        avoid = (r.get("model") or {}).get("view") == "avoid"
        it = {"isin": row[3], "name": name(i), "seg": row[2], "me": r2(a), "b": r2(bm), "riv": r2(avg), "own": own, "of": len(live), "earned": round(cost, 1), "case": r["case"], "line": r["line"], "yes": r["yes"], "no": r["no"], "next": r.get("next"), "model": r.get("model"), "sold": sold, "bought": bought}
        P = f"{'+' if cost > 0 else chr(8722)}{abs(cost) / 100:.2f}%"
        if avg - a >= .5 and own >= 2 and r["case"] == "buy" and not avoid and (may.get(i) or ("core",))[0] != "no":
            side = may.get(i, ("core",))[0]
            out["buy"].append((avg - a, it | {"why": f"{own} of {len(live)} rivals hold it, {avg:.1f}% on average. You hold {a:.1f}%, the benchmark {bm:.1f}%." + (" It would use the part your scheme keeps for shares outside the theme." if side == "side" else " Check that your scheme document allows it." if side == "ask" else "")}))
        elif a - bm >= BET:
            t = f"You hold {a:.1f}%, the benchmark {bm:.1f}%, the rivals {avg:.1f}% on average. It gave {P} over the period."
            if cost < -3 and (r["case"] == "sell" or avoid and r["no"] >= r["yes"]):
                out["cut"].append((-cost, it | {"why": t}))
            elif cost > 3 and r["case"] == "sell":
                out["bank"].append((cost, it | {"why": t}))
            elif cost < -3 and r["case"] == "buy":
                out["keep"].append((-cost, it | {"why": t}))
            elif sold >= 2 and not bought:
                out["leave"].append((a - bm, it | {"why": f"{sold} of {len(live)} rivals cut or sold it in the last three months and none bought. You hold {a:.1f}%, the benchmark {bm:.1f}%."}))
    return {x: [t[1] for t in sorted(L, key=lambda t: -t[0])[:5]] for x, L in out.items()}


def page(con, key, other="", n=12, e=""):
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}
    import span
    v = span.cut(R.versus(con, key, other), n, e)
    live = [f for f in v["funds"] if f["files"]]
    others = [f for f in live if not f["me"]]
    if not live or not live[0]["me"] or not others:
        return {"found": True, "alone": True, "why": "No fund measured against the same benchmark has its holdings in our files, so there is nobody to compare with yet."}
    ps = [p for p in v["months"] if R.earned(v, key, p)]
    if not ps:
        return {"found": True, "alone": True, "why": f"We hold no portfolio file of yours for the months chosen, {T.month(v['months'][0])} to {T.month(v['months'][-1])}. Move the time slider."}
    have = {o["key"]: [p for p in ps if R.earned(v, o["key"], p)] for o in others}
    lead = lambda o: grown(o["nav"].get(p) for p in ps) if all(p in o["nav"] for p in ps) else -999
    if other not in have or not have[other]:                                   # the best of those we can follow for most of the period
        ok = [o for o in others if len(have[o["key"]]) >= .8 * len(ps)] or [max(others, key=lambda o: len(have[o["key"]]))]
        other = max(ok, key=lead)["key"]
    return B.mem(("times", key, other, n, e, OWN, N.mark(N.FILE), N.wave(con)), lambda: _page(con, v, live[0], others, next(o for o in others if o["key"] == other), ps, have))


def _page(con, v, me, others, o, ps, have):
    both, E, last = have[o["key"]], X.every(con), v["months"][-1]
    name = lambda i: N.person(v["rows"][i][3], con) or v["rows"][i][1]
    if not both:
        first = min((m, f["name"]) for f in others for m in (v.get("all") and R.versus(con, me["key"], o["key"] if v.get("plus") else "")["funds"][[x["key"] for x in v["funds"]].index(f["key"])]["months"] or f["months"])[:1])
        return {"found": True, "alone": True, "why": f"No rival's portfolio file for these months is here. The first is {first[1]}'s, for {T.month(first[0])}: move the time slider past it."}
    d, run = {}, []
    for f, said in ((me, "this fund"), (o, f"{o['name']}'s fund")):             # months before a manager took over are not that manager's bets
        w = [x for x in f["who"] if x.get("since")]
        early = [p for p in both if w and p < min(x["since"] for x in w)[:7]]
        if early:
            t0 = min(w, key=lambda x: x["since"])
            run.append(f"{t0['name']} has run {said} " + (f"at least since {T.month(t0['since'][:7])}, the first month our files name its manager. We cannot say who chose the bets in the {len(early)} earlier months here." if t0["loose"] else
                       f"since {T.month(t0['since'][:7])}. {len(early)} of these {len(both)} months came before that, so the bets in them were chosen by whoever ran it then."))
    for p in both:
        for i, x in R.earned(v, o["key"], p, me["key"]).items():
            d[i] = d.get(i, 0) + x
    d = {i: x for i, x in d.items() if v["rows"][i][3]}
    top = sorted(d, key=lambda i: -d[i])
    up_, down = [i for i in top[:6] if d[i] >= 4], [i for i in top[::-1][:4] if d[i] <= -4]
    h = {f["key"]: habits(v, f["key"], ps) for f in [me] + others}
    out = {"found": True, "other": o["key"], "name": o["name"], "from": both[0], "to": both[-1], "n": len(ps), "both": len(both), "asked": len(ps), "last": last, "run": run,
           "theirs": [call(con, v, me, o, i, d[i], both, E, name) for i in up_], "yours": [call(con, v, me, o, i, d[i], both, E, name) for i in down],
           "habits": [h[f["key"]] for f in [me] + others], "lessons": lessons(v, me, o, h[me["key"]], h[o["key"]], both), "change": changes(con, v, me, others, ps, E, name),
           "src": [["Holdings, share counts and trades", f"Each fund house's own monthly portfolio file, to {T.month(last)}", None, "filed"], ["Share and index returns", "NSE closing prices", "https://www.nseindia.com/all-reports", "filed"], ["What was public", "Company filings to the NSE and results, dated by the exchange", None, "filed"],
                   ["Won and lost, and what to look at", "Our own sums and fixed rules, before trading costs. Not tested as a strategy", None, "ours"]]}
    T.assert_plain(out, skip=("isin", "key", "other", "url", "case", "tone", "view", "o", "me", "b"))
    return out


def warm(con, key):
    v = R.versus(con, key)
    for n in (6, 12, 3, 1, 2, 4, 0):
        page(con, key, "", n)
    for f in v["funds"]:
        if f["files"] and not f["me"]:
            page(con, key, f["key"], 6)


def _selftest(con, key="s-uti-utitransportationandlogistics"):
    v = R.versus(con, key)
    a = page(con, key)
    z = v["months"][-12]
    w = page(con, key, "", 2, v["months"][5])                                  # a window from before any rival's first file says so
    assert "habits" in w or "The first is" in w["why"], w
    x = page(con, key, "", 2, z)                                               # an older window ends where it should, and what to do now is still about today
    assert x["to"] <= z and x["last"] == z and len(x["habits"]) >= 3 and all(c["months"][-1] <= z for c in x["theirs"] + x["yours"])
    assert [q["isin"] for q in page(con, key, "", 0)["change"]["buy"]] == [q["isin"] for q in x["change"]["buy"]]
    assert a["found"] and a["theirs"] and a["other"] != key and len(a["habits"]) >= 3
    k, both = a["other"], [p for p in v["months"][-12:] if R.earned(v, key, p) and R.earned(v, a["other"], p)]
    want = sum(sum(R.earned(v, k, p).values()) - sum(R.earned(v, key, p).values()) for p in both)      # every share's part must add up to the whole gap between the two funds
    got = sum(sum(R.earned(v, k, p, key).values()) for p in both)
    assert abs(want - got) < 3, (want, got)
    for c in a["theirs"] + a["yours"]:
        assert len(c["o"]) == len(c["months"]) == len(c["px"]) and c["now"]["label"] and (c["gain"] > 0) == (c in a["theirs"])
        if c["trade"]:                                                         # a reason set beside a trade was public by the end of that month
            end = B.month_end(con, c["trade"][0])
            for x in c["public"]:
                m = re.match(r"(\d+) (\w{3})\w* (\d{4})", x["on"])
                assert not m or date(int(m[3]), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(m[2]) + 1, int(m[1])).isoformat() <= end, (c["name"], x["on"], end)
    h = a["habits"][0]
    e = sum(sum(R.earned(v, key, p).values()) for p in v["months"][-12:] if R.earned(v, key, p))
    assert abs(h["over"] + h["under"] - e) < 1 and h["right"] <= h["bets"]
    for x in a["change"]["buy"]:
        assert x["case"] == "buy" and x["me"] < x["riv"]
    for x in a["change"]["cut"] + a["change"]["bank"]:
        assert x["me"] > x["b"]


if __name__ == "__main__":
    import json
    import sqlite3
    import time
    c = sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    t = time.time()
    _selftest(c)
    print("timeline self-test passed", round(time.time() - t, 1), "s")
    print(json.dumps(page(c, "s-uti-utitransportationandlogistics"), ensure_ascii=False, default=float)[:9000])
