"""What a fund manager may not see about their own decisions, from the portfolio files alone. Every measure is worked out the same way for the rivals, so a habit can be told from the market.

  page(con, key)   findings, each with: say (the finding), points, chart, better (what could change), replay (what that would have done), n, how
Months run from one published file to the next. Files show month ends only, so trades inside a month are not seen, and no fund house says why it traded.
Everything is before trading costs and tax unless it says so. A replay looks back with today's knowledge: it is a record, never a forecast, and no rule here has been tested.
"""
import json
import math
import sqlite3
import statistics as st
from pathlib import Path

import boat as B
import notes as N
import proof as X
import rivals as R
import timeline as TL
import today as T

ROOT = Path(__file__).resolve().parents[1]
OWN = N.mark(Path(__file__))
TINY = .5                                                                      # a holding this small (% of the fund) cannot move the result
inr, med = X.inr, X.med
plur = lambda n, w, s="s": f"{n} {w}{'' if n == 1 else s}"
pp = lambda x, d=1: f"{abs(x):.{d}f} point{'' if round(abs(x), d) == 1 else 's'}"
mean = lambda v: sum(v) / len(v) if v else None


def files(v, k):
    """Months that start from a file of this fund: (month, month before)."""
    w = v["w"].get(k) or {}
    return [(p, TL.prev(v, p)) for p in v["months"] if w.get(TL.prev(v, p)) and p in v["r"]]


def held(v, k, q, p):
    """One month's return of the shares as published at its start, %, and the weights used."""
    w, r = v["w"][k][q], v["r"][p]
    s = {i: x for i, x in w.items() if i in r and x > 0}
    t = sum(s.values())
    return (sum(x * r[i] for i, x in s.items()) / t if t else None), {i: x / t for i, x in s.items()} if t else {}


def frozen(v, k):
    """The first portfolio left alone, beside what was really held. Money that came in later does not matter: both are returns."""
    F = files(v, k)
    if len(F) < 2:
        return None
    val = dict(held(v, k, F[0][1], F[0][0])[1])
    ix = {r[3]: j for j, r in enumerate(v["rows"])}
    a = z = b = 1.0
    path, by = [[F[0][1], 0, 0, 0]], {}
    for p, q in F:
        r, bm = v["r"][p], v["bench"]["month"].get(p)
        if bm is None:
            return None
        ra, wa = held(v, k, q, p)
        t = sum(val.values())
        rf = sum(x * r.get(i, bm) for i, x in val.items()) / t
        for i in set(wa) | set(val):
            by[i] = by.get(i, 0) + (wa.get(i, 0) - val.get(i, 0) / t) * (r.get(i, bm) - rf)
        val = {i: x * (1 + r.get(i, bm) / 100) for i, x in val.items()}
        for c, (d, m, part, _) in R.SPUN.items():                              # a portfolio left alone would have been handed the demerged company too
            if m == p and ix.get(d) in val and c in ix:
                val[ix[c]] = val.get(ix[c], 0) + val[ix[d]] * part
                val[ix[d]] *= 1 - part
        a, z, b = a * (1 + ra / 100), z * (1 + rf / 100), b * (1 + bm / 100)
        path.append([p, round(100 * (a - 1), 2), round(100 * (z - 1), 2), round(100 * (b - 1), 2)])
    return {"path": path, "real": 100 * (a - 1), "left": 100 * (z - 1), "bench": 100 * (b - 1), "gap": 100 * (a - z), "by": sorted(by.items(), key=lambda x: x[1]), "from": F[0][1], "to": F[-1][0], "n": len(F)}


def trades(v, k):
    """Every change of share count that was a choice. When a fund puts new money to work it buys a little of everything: a change close to that month's middle change is not counted as a decision."""
    out, flow = [], 0
    for p in v["months"]:
        m = (v["mv"].get(k, {}).get(p) or {}).get("m") or {}
        w0, w1 = v["w"][k].get((v["mv"].get(k, {}).get(p) or {}).get("from")) or {}, v["w"][k].get(p) or {}
        kept = set(w0) & set(w1)
        if not kept:
            continue
        mid = st.median([(m.get(i) or [0, 0])[1] or 0 for i in kept])
        for i, x in m.items():
            ch = 100 if x[0] == "N" else -100 if x[0] == "X" else x[1] or 0
            if x[0] in "AT" and abs(ch - mid) < 5:
                flow += 1
                continue
            out.append({"p": p, "i": i, "what": x[0], "ch": ch, "cr": x[2], "bp": x[3], "buy": ch > (mid if x[0] in "AT" else 0)})
    return out, flow


def rel(v, i, ps):
    """How far a share ran ahead of the benchmark over some months, points."""
    r = [v["r"].get(p, {}).get(i) for p in ps]
    b = [v["bench"]["month"].get(p) for p in ps]
    return None if not ps or None in r or None in b else TL.grown(r) - TL.grown(b)


def around(v, p, back=3, ahead=3):
    M = TL.tip(v)
    j = M.index(p)
    return M[max(0, j - back):j], M[j + 1:j + 1 + ahead]


def winners(v, k):
    """What was sold and what was bought: shares that had been winning or losing, against the usual mix of the portfolio at the time."""
    tr, _ = trades(v, k)
    out = {"sell": [], "buy": []}
    base = []
    for t in tr:
        a, z = around(v, t["p"])
        if len(a) < 3:
            continue
        x = rel(v, t["i"], a)
        if x is None:
            continue
        y = rel(v, t["i"], z) if len(z) == 3 else None
        out["buy" if t["buy"] else "sell"].append((x, y, t))
    for p in v["months"]:
        a, _ = around(v, p)
        w = v["w"][k].get(a[-1]) if len(a) == 3 else None
        base += [x > 0 for i in (w or {}) if (x := rel(v, i, a)) is not None]
    return {**out, "base": 100 * mean(base) if base else None}


def bets(v, k):
    """Months of every active position, by its size rank: what the biggest few made, what the rest made, what the tiny ones made. Basis points of the fund."""
    top = mid = tiny = under = 0.0
    n = tn = tw = 0
    never, seen = {}, set()
    for p, q in files(v, k):
        w, b, e = v["w"][k][q], v["b"].get(q, {}), R.earned(v, k, p)
        o = sorted((i for i in e if w.get(i, 0) > b.get(i, 0)), key=lambda i: b.get(i, 0) - w.get(i, 0))
        top += sum(e[i] for i in o[:5])
        for i in o[5:]:
            if w.get(i, 0) < TINY:
                tiny += e[i]
            else:
                mid += e[i]
        under += sum(x for i, x in e.items() if w.get(i, 0) <= b.get(i, 0))
        tn += sum(0 < x < TINY for x in w.values()); tw += sum(x for x in w.values() if x < TINY); n += 1
        seen |= {i for i, x in w.items() if x > 0}
        for i, x in e.items():
            if not w.get(i):
                never[i] = never.get(i, 0) + x
    return {"top": top, "mid": mid, "tiny": tiny, "under": under, "n": n, "tn": tn / n if n else 0, "tw": tw / n if n else 0, "never": sorted(((i, x) for i, x in never.items() if i not in seen), key=lambda x: x[1])}


def first(v, me, o):
    """Shares both funds chose to buy: who moved first, and what the share did in between."""
    def when(k):
        d = {}
        for t in trades(v, k)[0]:
            if t["buy"]:
                d.setdefault(t["i"], t["p"])
        return d
    a, b, out = when(me), when(o), []
    for i in set(a) & set(b):
        x, y = v["months"].index(a[i]), v["months"].index(b[i])
        if x != y:
            lo, hi = min(x, y), max(x, y)
            out.append({"i": i, "lead": y - x, "ran": rel(v, i, v["months"][lo + 1:hi + 1])})
    return out


def tiles(con, v, k):
    """Weights by cash and return group, fund and benchmark, and what the difference earned."""
    A = X.accounts(con)
    ti = {j: X.tiers(A[r[3]]) if r[3] in A else None for j, r in enumerate(v["rows"])}
    c = lambda i: ti[i] and ti[i]["c"]
    last = v["months"][-1]
    out = {g: {"w": sum(x for i, x in (v["w"][k].get(last) or {}).items() if c(i) == g), "b": sum(x for i, x in v["b"].get(last, {}).items() if c(i) == g), "bp": 0.0} for g in (1, 2, 3, None)}
    q = v["w"][k].get(files(v, k)[0][1]) or {}
    for g in out:
        out[g]["was"] = sum(x for i, x in q.items() if c(i) == g)
    for p, _ in files(v, k):
        for i, x in R.earned(v, k, p).items():
            out[c(i)]["bp"] += x
    rt = {j: (t["roce"], t["conv"]) for j, t in ti.items() if t and t["roce"] is not None and t["conv"] is not None}
    avg = lambda w, n: sum(x * max(-100, min(200, rt[i][n])) for i, x in w.items() if i in rt) / max(1e-9, sum(x for i, x in w.items() if i in rt))
    return {"g": out, "roce": [avg(v["w"][k].get(last) or {}, 0), avg(v["b"].get(last, {}), 0)], "conv": [avg(v["w"][k].get(last) or {}, 1), avg(v["b"].get(last, {}), 1)], "ti": ti}


def exits(con, v, k):
    """Sessions needed to sell each holding at a tenth of its usual trading."""
    s = B.base(con)["schemes"][k]
    pos, out = B.pos_of(con, k, s["last"]), []
    aum = s["months"][s["last"]]["aum"] or sum(x[1] for x in pos.values())
    for i, (w, val, q) in pos.items():
        z = X.size(con, i) if val else None
        if z and z["adv"]:
            cost = z["c0"] + z["y"] * z["sd"] * math.sqrt(val / z["adv"])
            out.append([N.person(i, con) or (B.facts(con).get(i) or {}).get("name") or i, i, round(val, 1), round(w, 2), max(1, round(val / (.1 * z["adv"]))), round(cost, 1)])
    return sorted(out, key=lambda r: -r[4]), aum


def weather(v, k):
    f = next(f for f in v["funds"] if f["key"] == k)
    up, down = [], []
    for p, x in f["nav"].items():
        b = v["bench"]["month"].get(p)
        if b is not None and p in v["months"]:
            (up if b > 0 else down).append(x - b)
    return up, down


def page(con, key, n=0, e=""):
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}
    return B.mem(("mirror", OWN, X.OWN, key, n, e, T.now().date().isoformat()), lambda: _page(con, key, n, e))


def _page(con, key, n=0, e=""):
    import span
    v = span.cut(R.versus(con, key), n, e)
    most = max((len(files(v, f["key"])) for f in v["funds"]), default=0)
    name = lambda i: v["rows"][i][1] if not v["rows"][i][1].isupper() else v["rows"][i][1].title()
    nm = lambda i: N.person(v["rows"][i][3], con) or name(i)
    me = next(f for f in v["funds"] if f["key"] == key)
    oth = [f for f in v["funds"] if f["key"] != key and len(files(v, f["key"])) >= min(6, most)]
    size = me["size"] or 0
    crore = lambda pts: inr(abs(pts) / 100 * size)                             # points of the fund in rupees, on today's size
    F = files(v, key)
    if len(F) < 2:                                                             # one month has no pattern in it
        return {"found": True, "short": True, "name": me["name"], "n": len(F), "cards": [], "span": f"{T.month(v['start'])} to {T.month(v['months'][-1])}"}
    span = f"{T.month(F[0][1])} to {T.month(F[-1][0])}"
    ref = lambda a: ", ".join(a)
    cards = []

    # 1. left alone
    fz = frozen(v, key)
    if fz:
        o = [(f["name"], g) for f in oth if (g := frozen(v, f["key"]))]
        hurt, helped = [(nm(i), x) for i, x in fz["by"][:3] if x < 0], [(nm(i), x) for i, x in fz["by"][::-1][:3] if x > 0]
        good = fz["gap"] > 0
        star = max(((f, g) for f in oth if (g := frozen(v, f["key"]))), key=lambda x: x[1]["gap"], default=None)
        far = star and star[1]["gap"] > fz["gap"] + 3
        by = lambda g, n: sorted(((lab, sum(x for i, x in g["by"] if v["rows"][i][n] == lab)) for lab in {v["rows"][i][n] for i, _ in g["by"]}), key=lambda x: -x[1])
        sizes = {"Large": "large companies", "Mid": "mid-sized companies", "Small": "small companies"}
        cards.append({"id": "frozen", "tone": -1 if far or not good else 1, "h": f"Your trading {'added' if good else 'cost'} {pp(fz['gap'])}. " + (f"{star[0]['name']}'s added {pp(star[1]['gap'])}." if far else "It earned its keep." if good else "Doing nothing would have done better."),
                      "say": f"If you had locked the portfolio of {T.month(fz['from'])} and gone home, its shares would have returned {fz['left']:.1f}% by {T.month(fz['to'])}. What you really held returned {fz['real']:.1f}%, and the benchmark {fz['bench']:.1f}%. On today's fund size that difference is about {crore(fz['gap'])} crore.",
                      "points": [f"The changes that hurt most: {ref([f'{n} ({x:+.1f})' for n, x in hurt])}, in points." if hurt else "", f"The changes that helped most: {ref([f'{n} ({x:+.1f})' for n, x in helped])}." if helped else "", ("The same sum for your rivals: " + ref([f"{n} {g['gap']:+.1f}" for n, g in o]) + " points.") if o else "",
                                 (f"Where {star[0]['name']}'s changes paid: " + ref([f"{nm(i)} ({x:+.1f})" for i, x in star[1]["by"][::-1][:5]]) + f". By size, {sizes.get(by(star[1], 4)[0][0], by(star[1], 4)[0][0])} gave it {by(star[1], 4)[0][1]:+.1f} points; the same group gave you {dict(by(fz, 4)).get(by(star[1], 4)[0][0], 0):+.1f}. By business, its best was {by(star[1], 2)[0][0].lower()} ({by(star[1], 2)[0][1]:+.1f}; yours {dict(by(fz, 2)).get(by(star[1], 2)[0][0], 0):+.1f}).") if far else ""],
                      "chart": {"t": "lines", "h": "Growth of the shares held, %", "x": [T.month(r[0]) for r in fz["path"]], "s": [{"n": "What you held", "v": [r[1] for r in fz["path"]]}, {"n": "Portfolio left alone", "v": [r[2] for r in fz["path"]]}, {"n": "Benchmark", "v": [r[3] for r in fz["path"]]}] + ([{"n": star[0]["name"], "v": [dict((r[0], r[1]) for r in star[1]["path"]).get(r[0]) for r in fz["path"]]}] if far else []), "u": "%"},
                      "better": (f"Open the Timeline and set your changes beside {star[0]['name']}'s, month by month. The names above are where it moved and you did not. " if far else "") + "For each new trade, write down what it has to do in six months to be worth making. The decision log on this site keeps that and scores it.",
                      "how": f"{fz['n']} months. Both lines use the shares published at each month end and their prices since, before trading costs, fees and cash. Shares handed out in a demerger go to both. A share with no price in a month is given the benchmark's return."})

    # 2. selling winners
    ws = winners(v, key)
    if len(ws["sell"]) >= 10 and ws["base"] is not None:
        S = ws["sell"]
        won = [x for x in S if x[0] > 0]
        share = 100 * len(won) / len(S)
        aft = [x[1] for x in won if x[1] is not None]
        lose = [x[1] for x in S if x[0] <= 0 and x[1] is not None]
        ob = [(f["name"], 100 * mean([x[0] > 0 for x in y["sell"]]), y["base"]) for f in oth if len((y := winners(v, f["key"]))["sell"]) >= 10]
        bias = share - ws["base"]
        cost = sum(-t["bp"] * a / 1e4 for x, a, t in won if a is not None and t["bp"])       # points of the fund the sold winners went on to make or lose
        best = sorted((x for x in won if x[1] is not None), key=lambda x: -x[1])[:3]
        cards.append({"id": "winners", "tone": -1 if bias > 8 and mean(aft or [0]) > 0 else 1 if bias < -8 else 0, "h": f"When you sell, it is a winner {share:.0f} times out of 100." if bias > 5 else f"You do not sell winners early: {share:.0f} of 100 sales were shares that had been ahead." if bias < 5 else "",
                      "say": f"Of {len(S)} cuts you chose to make, {len(won)} were shares that had beaten the benchmark over the three months before. Across everything you held, only {ws['base']:.0f} in 100 had." if bias > 5 else f"Of {len(S)} cuts you chose to make, {len(won)} were shares ahead of the benchmark over the three months before, close to the {ws['base']:.0f} in 100 across your whole portfolio.",
                      "points": [f"In the three months after you cut them, those winners moved {mean(aft):+.1f} points against the benchmark on average ({sum(a > 0 for a in aft)} of {len(aft)} kept beating it)." if len(aft) >= 5 else "", f"The losers you cut moved {mean(lose):+.1f} points in the three months after ({len(lose)} cases)." if len(lose) >= 5 else "",
                                 "Winners you cut that ran on: " + ref([f"{nm(t['i'])} in {T.month(t['p'])}, {a:+.0f} points after" for _, a, t in best if a > 0]) + "." if best and best[0][1] > 0 else "", "Your rivals: " + ref([f"{n} sold winners {a:.0f} times in 100 (their usual mix {b:.0f})" for n, a, b in ob]) + "." if ob else ""],
                      "chart": {"t": "pair", "h": "Shares that had been winning, out of every 100", "rows": [["Among what you sold", round(share), "a"], ["Among all you held", round(ws["base"]), "b"]]},
                      "better": "Before cutting a share that is ahead, ask whether the reason you own it has changed or only its price. If only the price, cut it in thirds over three months." if bias > 5 else "Keep this. Most managers sell what has gone up and keep what has gone down.",
                      "replay": f"Had you kept those {plur(len(aft), 'winner')} three more months, the fund would have been {pp(cost, 2)} {'better' if cost > 0 else 'worse'} off in all." if len(aft) >= 5 and abs(cost) >= .01 else "",
                      "src": [["The habit has a name: the disposition effect", "Odean (1998), Are Investors Reluctant to Realize Their Losses?", "https://faculty.haas.berkeley.edu/odean/papers%20current%20versions/areinvestorsreluctant.pdf", "outside"]],
                      "how": "A cut counts as a choice when the share count fell clearly more than the portfolio's middle change that month, which removes sales made only to meet withdrawals. 'Ahead' means it beat the benchmark over the three months before."})

    # 3. buying
    buy = [x for x in ws["buy"] if x[1] is not None]
    if len(buy) >= 10:
        up, dn = [x[1] for x in buy if x[0] > 0], [x[1] for x in buy if x[0] <= 0]
        a, b = mean(up), mean(dn)
        if len(up) >= 5 and len(dn) >= 5:
            better = "after they had fallen behind" if b > a else "after they had started to win"
            luck = 2 * math.sqrt(st.pvariance(up) / len(up) + st.pvariance(dn) / len(dn))
            cards.append({"id": "buying", "tone": 0, "h": f"{100 * len(up) / len(buy):.0f} of 100 buys were shares already running. They {'gained' if a > 0 else 'lost'} {pp(abs(a))} against the benchmark afterwards; the ones you bought in a weak patch {'gained' if b > 0 else 'lost'} {pp(abs(b))}." + " This could still be luck.", "say": f"You chose to buy {len(buy)} times with three months of history on either side. Shares bought while behind the benchmark went on to do {b:+.1f} points against it in three months ({len(dn)} buys); shares bought while ahead did {a:+.1f} ({len(up)} buys).",
                          "points": [f"{100 * len(up) / len(buy):.0f} in 100 of your buys were shares already ahead, against {ws['base']:.0f} in 100 of your holdings.", "Your fund house says it looks for good companies in a weak patch. " + ("The record of these months agrees with that: the weak-patch buys did better." if b > a else "In these months the weak-patch buys did worse, so check that the weakness was passing."), f"How sure is this? With {len(buy)} buys, luck alone can open a gap of about {luck:.0f} points; this one is {abs(a - b):.1f}. " + "Treat it as a pattern to watch, not a proven habit."],
                          "chart": {"t": "pair", "h": "Points against the benchmark in the three months after you bought", "rows": [["Bought while behind", round(b, 1), "a"], ["Bought while ahead", round(a, 1), "b"]], "u": "points"},
                          "better": "Split the reason for each buy into two lists, 'cheap and hurt' and 'working', and size the one that has paid you." , "how": f"{len(buy)} buys with three months of prices on both sides. Shares bought in the same month move together, so the real uncertainty is wider than the figure given.",
                          "src": [["How the fund describes its own method", "UTI Transportation & Logistics Fund presentation, page 12", "https://www.utimf.com/mutual-funds/uti-transportation-logistics-fund", "filed"]] if key == X.RD.HOME else []})

    # 4. big bets and small ones
    bt = bets(v, key)
    ob = [(f["name"], bets(v, f["key"])) for f in oth]
    z = {"Your five largest overweights": bt["top"], "Your other overweights": bt["mid"], f"Holdings under {TINY}% of the fund": bt["tiny"], "Shares you hold less of than the benchmark": bt["under"]}
    lead = max(z.items(), key=lambda x: x[1])
    lag = min(z.items(), key=lambda x: x[1])
    cards.append({"id": "bets", "tone": 1 if bt["top"] > 0 else -1, "h": f"Your five biggest bets {'made' if bt['top'] > 0 else 'lost'} {pp(bt['top'] / 100)}. Your {bt['tn']:.0f} smallest holdings {'made' if bt['tiny'] >= 0 else 'lost'} {pp(bt['tiny'] / 100, 2)}.",
                  "say": f"Against the benchmark, most of what you gained came from {lead[0][:1].lower() + lead[0][1:]} ({lead[1] / 100:+.1f} points)" + (f" and most of what you gave up from {lag[0][:1].lower() + lag[0][1:]} ({lag[1] / 100:+.1f})." if lag[1] <= -5 else ". None of the four groups below lost much."),
                  "points": [f"On average you owned {bt['tn']:.0f} shares that were each under {TINY}% of the fund: {bt['tw']:.1f}% of the money in all. A share of that size has to double to add half a point.", "Rivals' five biggest bets: " + ref([f"{n} {x['top'] / 100:+.1f} points" for n, x in ob]) + "." if ob else ""],
                  "chart": {"t": "rank", "h": "Points of the fund gained or lost against the benchmark, " + span, "rows": [[a, round(b / 100, 2)] for a, b in z.items()], "u": "points", "sign": 1},
                  "better": f"Give each holding under {TINY}% a date by which it either becomes a real position or goes. The research time it takes is the same as for a large one." if bt["tn"] >= 8 else "Keep the tail short.",
                  "how": f"{bt['n']} months. Each month: (your weight minus the benchmark's) x (the share's return minus the benchmark's). Gains and losses are added, not compounded."})

    # 4b. how much is a copy
    last = v["months"][-1]
    same = lambda k, p: sum(min(x, v["b"].get(p, {}).get(i, 0)) for i, x in (v["w"][k].get(p) or {}).items())
    s1, s0 = same(key, last), same(key, F[0][1])
    ob = [(f["name"], same(f["key"], f["months"][-1])) for f in oth]
    cards.append({"id": "copy", "tone": -1 if s1 > 65 else 0, "h": f"{s1:.0f} of every ₹100 in your fund does what the index does.", "say": f"Holding by holding, {inr(s1 / 100 * size)} crore of your {inr(size)} crore sits exactly where the benchmark puts it. Everything you add or lose has to come from the other {inr((1 - s1 / 100) * size)} crore.",
                  "points": [f"In {T.month(F[0][1])} it was {s0:.0f} of every ₹100, so the fund has moved {'closer to' if s1 > s0 + 1 else 'away from' if s1 < s0 - 1 else 'neither closer to nor away from'} the index.", "Rivals: " + ref([f"{n} {x:.0f}" for n, x in ob]) + "." if ob else ""],
                  "chart": {"t": "lines", "h": "Part of each fund that matches the benchmark, %", "x": [T.month(p) for _, p in F] + [T.month(last)], "s": [{"n": f["name"], "v": [round(same(f["key"], p), 1) if (v["w"].get(f["key"]) or {}).get(p) else None for p in [q for _, q in F] + [last]]} for f in [me] + oth], "u": "%"},
                  "better": "To be ahead of rivals who own the same large names, either be more different where you have a real reason, or accept that the ranking will be decided by a few holdings. The first card shows which ones decided it.", "src": [["Why the share that differs matters", "Cremers and Petajisto (2009), How Active Is Your Fund Manager?", "https://academic.oup.com/rfs/article-abstract/22/9/3329/1572256", "outside"]],
                  "how": "For every share, the smaller of your weight and the benchmark's, added up. Both come from published files and index data."})

    # 5. never owned
    nv = [(i, x) for i, x in bt["never"] if x < -5][:5]
    if nv:
        tot = sum(x for _, x in nv)
        cards.append({"id": "never", "tone": -1, "h": f"{plur(len(nv), 'share')} you have never owned cost you {pp(tot / 100)}.", "say": "No decision was recorded on these, but the benchmark holds them, so not owning them was a bet too: " + ref([f"{nm(i)} ({x / 100:+.1f})" for i, x in nv]) + ", in points.",
                      "points": [f"{nm(i)}: held by " + (ref([f['name'] for f in oth if (v['w'][f['key']].get(f['months'][-1]) or {}).get(i)]) or "no rival either") + "." for i, _ in nv[:4]], "chart": {"t": "rank", "h": "Points lost by not owning it, " + span, "rows": [[nm(i), round(x / 100, 2), 0, v["rows"][i][3]] for i, x in nv], "u": "points", "sign": 1},
                      "better": "Write one line on why you do not own each of the benchmark's largest names. If you cannot, hold it at the benchmark's weight until you can.", "how": "Only shares absent from every file of yours in the period. Benchmark weights are worked out from the index's members and free float."})

    # 6. who is first
    LL = [(f, x) for f in oth if len(x := first(v, key, f["key"])) >= 6]
    if LL:
        f, x = min(LL, key=lambda a: mean([t["lead"] > 0 for t in a[1]]))
        late = [t for t in x if t["lead"] < 0]
        ran = [t["ran"] for t in late if t["ran"] is not None]
        cards.append({"id": "first", "tone": -1 if len(late) > .55 * len(x) else 1 if len(late) < .45 * len(x) else 0, "h": f"{f['name']} got there before you in {len(late)} of {len(x)} shares you both bought." if len(late) * 2 >= len(x) else f"You were ahead of {f['name']} in {len(x) - len(late)} of {len(x)} shares you both bought.",
                      "say": f"When it was first, you followed {mean([-t['lead'] for t in late]):.0f} months later on average, and the share had moved {mean(ran):+.1f} points against the benchmark by then." if ran else f"You moved first in the other {len(x) - len(late)}.",
                      "points": [f"{g['name']}: first in {sum(t['lead'] < 0 for t in y)} of {len(y)}." for g, y in LL if g is not f] + ["Where waiting cost most: " + ref([f"{nm(t['i'])} ({t['ran']:+.0f} points)" for t in sorted((t for t in late if t["ran"]), key=lambda t: -t["ran"])[:3] if t["ran"] > 0]) + "." if any((t["ran"] or 0) > 0 for t in late) else ""],
                      "chart": {"t": "pair", "h": f"Who bought first, you or {f['name']}", "rows": [["You were first", len(x) - len(late), "a"], [f"{f['name']} was first", len(late), "b"]]},
                      "better": "Rivals' files are public by the tenth of each month. A share two of them start buying in the same month is worth a call to its management that week. The Timeline lists those shares.", "how": "The first month in which each fund chose to add to a share, inside the period we hold files for. Being first is not the same as being right, and a fund that already owned a share before the first file has no 'first' here."})

    # 7. the way out
    ex, aum = exits(con, v, key)
    slow = [r for r in ex if r[4] > 20]
    if slow and v["late"]:                                                     # about today's portfolio, so it has no place beside an older span
        val = sum(r[2] for r in slow)
        cards.append({"id": "exits", "tone": -1 if val > .05 * aum else 0, "h": f"{inr(val)} crore of the fund could not be sold within a month.", "say": f"{plur(len(slow), 'holding')} would take more than 20 sessions to sell at a tenth of the usual trading. {slow[0][0]} would take {slow[0][4]:,} and give up about {slow[0][5]:.0f}% of its value on the way out.",
                      "points": [f"That is {100 * val / aum:.1f}% of the fund.", "When a small company disappoints, everyone who owns it needs the same door. Those are the holdings where a mistake cannot be undone."] + ([f"{o['name']}: {sum(r[2] for r in e if r[4] > 20) / a2 * 100:.1f}% of the fund is as slow." for o in oth if (e := exits(con, v, o["key"])) and (a2 := e[1]) and (e := e[0])]),
                      "chart": None, "table": {"h": ["Holding", "Worth, ₹ cr", "% of fund", "Sessions to sell", "Cost of selling, %"], "r": [[r[0], f"{r[2]:,.0f}", f"{r[3]:.2f}", f"{r[4]:,}", f"{r[5]:.1f}"] for r in slow[:14]], "i": [r[1] for r in slow[:14]]},
                      "better": "Set the size of a small holding by how long it takes to leave, before looking at how much you like it. Each company's evidence page shows that ceiling.",
                      "src": [["Measured trading cost", "NSE Clearing, Security Category Impact Cost file, December 2026", "https://nsearchives.nseindia.com/content/nsccl/C_CATG_DEC2026.T01", "filed"], ["Cost of large orders", "Toth and others (2011), the square-root law of price impact", X.ROOTLAW, "outside"]], "how": "Usual trading is the middle day of the last 60 sessions on NSE. BSE volume and block deals are left out, so a negotiated sale could be faster."})

    # 8. cash flow, the rule the fund is known for
    ti = tiles(con, v, key)
    g = ti["g"]
    t1, t3 = g[1], g[3]
    d = t1["w"] - t1["b"]
    ot = [(f["name"], tiles(con, v, f["key"])) for f in oth]
    never3 = sorted(((nm(i), v["r"], i) for i in range(len(v["rows"])) if (ti["ti"][i] or {}).get("c") == 3 and (v["b"].get(v["months"][-1], {}).get(i, 0) > .3)), key=lambda x: x[0])
    low = [(i, x) for i, x in R.total(v, key, [p for p, _ in F]).items() if (ti["ti"].get(i) or {}).get("c") in (2, 3)] if hasattr(R, "total") else []
    cost = sorted((x for x in low if x[1] < 0), key=lambda x: x[1])[:3]
    cards.append({"id": "cash", "tone": 1 if t1["bp"] > 0 else -1, "h": f"Companies that bring in cash every year are {t1['w']:.0f}% of your fund and {t1['b']:.0f}% of the benchmark. " + ("Your bets among them paid." if t1["bp"] > 0 else "Your bets among them did not pay."),
                  "say": f"Your choices among companies with cash in all of the last five years {'added' if t1['bp'] > 0 else 'cost'} {pp(t1['bp'] / 100)} against the benchmark. Your choices among those with cash in 3 or 4 years {'added' if g[2]['bp'] > 0 else 'cost'} {pp(g[2]['bp'] / 100)}, and among the weakest {'added' if t3['bp'] > 0 else 'cost'} {pp(t3['bp'] / 100)}.",
                  "points": [f"Weighted by holding, your companies turn ₹{ti['conv'][0]:.0f} of every ₹100 of operating profit into cash and earn {ti['roce'][0]:.0f}% on capital. The benchmark's: ₹{ti['conv'][1]:.0f} and {ti['roce'][1]:.0f}%.", f"In {T.month(F[0][1])} cash-every-year companies were {t1['was']:.0f}% of the fund.", "Rivals hold: " + ref([f"{n} {x['g'][1]['w']:.0f}%" for n, x in ot]) + " in the same group." if ot else "",
                             "Where a weaker cash record cost you most: " + ref([f"{nm(i)} ({x / 100:+.1f})" for i, x in cost]) + "." if cost else ""],
                  "chart": {"t": "groups", "h": "Share of the fund by how often the business brought in cash, last five years, %", "x": ["All 5 years", "3 or 4 years", "2 or fewer", "No five-year record"], "s": [{"n": "Your fund", "v": [round(g[k]["w"], 1) for k in (1, 2, 3, None)]}, {"n": "Benchmark", "v": [round(g[k]["b"], 1) for k in (1, 2, 3, None)]}], "u": "%"},
                  "better": "Cash flow tells you a company is sound, not that its shares will win: rivals who own the same sound companies earn the same. The edge is in the ones where cash is about to improve. The list below the chart shows them.",
                  "table": turning(con, v, key, nm), "src": [["How your fund house sorts companies by cash", "UTI Transportation & Logistics Fund presentation, May 2020, page 15", "https://www.utimf.com/mutual-funds/uti-transportation-logistics-fund", "filed"], ["Accounts", "company filings as collected by Screener", "https://www.screener.in", "filed"]],
                  "how": "Cash from the business, counted over the last five full years, group accounts. Lenders, new listings and holding companies have no reading and are shown apart. Mahindra's accounts include its finance arm, which drags its cash count down. Today's accounts are applied to all months, so this describes the holdings; it is not a test of a rule."})

    # 9. good and bad weather
    up, dn = weather(v, key)
    if len(up) >= 4 and len(dn) >= 4:
        ob = [(f["name"], [mean(x) if x else None for x in weather(v, f["key"])]) for f in oth]
        a, b = mean(up), mean(dn)
        cards.append({"id": "weather", "tone": 0, "h": f"You {'win' if b > 0 else 'lose'} in falling months and {'win' if a > 0 else 'lose'} in rising ones.", "say": f"In the {len(dn)} months the benchmark fell, your fund did {b:+.2f} points against it on average. In the {len(up)} months it rose, {a:+.2f}.",
                      "points": [f"{n}: {x[1]:+.2f} in falls, {x[0]:+.2f} in rises." for n, x in ob if None not in x], "chart": {"t": "pair", "h": "Points against the benchmark in a usual month", "rows": [["Benchmark fell", round(b, 2), "a"], ["Benchmark rose", round(a, 2), "b"]], "u": "points"},
                      "better": "If you are paid for beating rivals, the rising months decide the ranking: that is where most of them make their lead." if a < b else "Your lead comes from rises, so a fall is where you would give it back. The Hedging page shows what cover would have cost and saved.",
                      "how": "The fund's published NAV, direct plan, after fees, against the benchmark's index. A handful of months can come from luck."})

    # 10. what the files do not show
    r = [(p, me["nav"][p], held(v, key, q, p)[0]) for p, q in F if p in me["nav"]]
    if len(r) >= 6:
        a, b = TL.grown([x[1] for x in r]), TL.grown([x[2] for x in r])
        cards.append({"id": "unseen", "tone": 1 if a > b else -1, "h": f"{pp(a - b)} {'came from' if a > b else 'went missing in'} what the monthly files do not show.", "say": f"Your published shares returned {b:.1f}% over these {len(r)} months. The fund itself returned {a:.1f}%. The difference is fees, idle cash, dividends and trades made between two month ends.",
                      "points": ["Take your direct plan's expense ratio out first. What is left is cash and timing inside the month."], "chart": {"t": "pair", "h": "Return over the period, %", "rows": [["Shares as published", round(b, 1), "b"], ["The fund", round(a, 1), "a"]], "u": "%"},
                      "better": "You can check this one and we cannot: compare each month's dealing sheet with the month-end price. If trades inside the month lose money, spread them out.", "src": [["The gap researchers use to judge unseen trading", "Kacperczyk, Sialm and Zheng (2008), Unobserved Actions of Mutual Funds", "https://www.nber.org/papers/w11766", "outside"]], "how": "Fund return is the direct plan's NAV from AMFI, after fees. The shares' return leaves out cash and fees and uses prices with dividends added back."})
    for c in cards:
        c["points"] = [p for p in c["points"] if p]
    tr, flow = trades(v, key)
    line = ["frozen", "buying", "copy", "winners", "weather", "exits", "first", "cash", "bets", "never", "unseen"]
    order = sorted(cards, key=lambda c: (c["id"] != "frozen", c["tone"] >= 0, line.index(c["id"])))
    return {"found": True, "name": me["name"], "who": ref([w["name"] for w in me["who"][:2]]), "span": span, "n": len(F), "size": size, "rivals": [f["name"] for f in oth], "cards": order, "trades": len(tr), "flow": flow,
            "src": [["Shares held each month", "each fund house's own monthly portfolio file", "#/sources", "filed"], ["Prices", "NSE daily price files", "https://www.nseindia.com/all-reports", "filed"], ["Fund returns", "AMFI daily NAVs", "https://www.amfiindia.com/net-asset-value/nav-history", "filed"]]}


def turning(con, v, key, nm):
    """Companies whose cash is getting better: last year's cash share well above its own five-year figure, with the holder counts."""
    A, last = X.accounts(con), v["months"][-1]
    out = []
    for j, r in enumerate(v["rows"]):
        a = A.get(r[3])
        t = a and X.tiers(a)
        if not t or not t["conv"] or t["conv"] < 5:
            continue
        y = a["y"][t["to"]]
        now = 100 * y["cfo"] / y["op"] if (y.get("op") or 0) > 0 else None
        if now is None or now < t["conv"] + 20 or now < 70 or (t["now"] or 0) < 12 or now > 250:
            continue
        w = [(v["w"][f["key"]].get(f["months"][-1]) or {}).get(j, 0) if f["months"] else 0 for f in v["funds"]]
        out.append([nm(j), f"{t['conv']:.0f}", f"{now:.0f}", f"{t['now']:.0f}%", f"{w[0]:.2f}", f"{v['b'].get(last, {}).get(j, 0):.2f}", f"{sum(x > 0 for x in w[1:])} of {len(w) - 1}", r[3], now - t["conv"]])
    out.sort(key=lambda r: -r[8])
    return {"cap": "Cash is improving: last year against its own five-year record", "h": ["Company", "₹ of cash per ₹100 of profit, 5 years", "Last year", "Return on capital", "Your weight, %", "Benchmark, %", "Rivals holding it"], "r": [r[:7] for r in out[:10]], "i": [r[7] for r in out[:10]]} if out else None


def _selftest(con=None):
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    v = R.versus(c, X.RD.HOME)
    fz = frozen(v, X.RD.HOME)
    assert abs((fz["real"] - fz["left"]) - fz["gap"]) < 1e-6
    b = bets(v, X.RD.HOME)                                                     # the four groups add up to everything earned against the benchmark
    t = sum(R.total(v, X.RD.HOME, [p for p, _ in files(v, X.RD.HOME)]).values())
    assert abs(b["top"] + b["mid"] + b["tiny"] + b["under"] - t) < 1, (b, t)
    p = page(c, X.RD.HOME)
    assert len(p["cards"]) >= 6 and all(x["h"] and x["say"] and x["better"] for x in p["cards"]) and "nan" not in json.dumps(p).lower().replace("finan", "").replace("ominan", "").replace("enan", "")


if __name__ == "__main__":
    import time
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    print("saved figures", B.load(c))
    t = time.time()
    p = page(c, X.RD.HOME)
    print(round(time.time() - t, 1), "s", len(json.dumps(p)), "bytes", p["who"], p["span"], "choices", p["trades"], "flow", p["flow"])
    for x in p["cards"]:
        print(f"\n[{x['tone']:+d}] {x['h']}\n  {x['say']}")
        for y in x["points"]:
            print("   -", y)
        print("   BETTER:", x["better"], "| REPLAY:", x.get("replay", ""), "| TABLE", json.dumps((x.get("table") or {}).get("r", [])[:6], ensure_ascii=False))
    _selftest(c)
    print("mirror self-test passed")
