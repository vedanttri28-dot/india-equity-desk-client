"""Hedges for one fund, against its own benchmark and inside its own rulebook. Built on scripts/hedge_quarter.py: a fund cannot run a hedge for days or weeks, so nothing here is shorter than a quarter.

  risk(con, key, picks)   what a hedge held for a quarter would do for the fund and for its gap to the benchmark; the bets behind that gap and what could shrink each;
                          which holdings may carry covered calls; SEBI's words on all of it
Descriptive. Weights are sensitivities ("moves as much as"), never orders, lots or sizes. Index closes stand in for futures prices.
"""
import statistics as st

import numpy as np

import boat as B
import mandate as MD
import model as M
import pm
import today as T
import hedge_model as H
import hedge_quarter as Q

r1, r2 = pm.r1, pm.r2
SEBI = {"url": MD.SEBI["doc"], "name": MD.SEBI["name"]}
LAW = [("Same share only", "A short futures position counts as a hedge, outside the exposure limit, only when it is on the same share the fund holds and no larger than that holding (paragraph 13.18, pages 226 to 227). An index future against a basket of shares is not covered by that wording, so compliance decides how it counts."),
       ("The whole book", "Shares, bonds and open futures together may not pass 100% of the fund's net assets (paragraph 13.18, page 226)."),
       ("Selling calls", "A fund may sell a call only on a Nifty 50 or Sensex share it already holds, on at most 15% of the value of its shares. Index funds may not (paragraph 13.15.1, page 218).")]


def held_list(con, name):
    return B.mem(("hx", name), lambda: {i for (i,) in con.execute("SELECT isin FROM index_weight WHERE index_name = ? AND period = (SELECT max(period) FROM index_weight WHERE index_name = ?)", (name, name))})


def futures(con):
    return B.mem("fno", lambda: {i for (i,) in con.execute("SELECT isin FROM universe_tier WHERE in_fno = 1 AND as_of = (SELECT max(as_of) FROM universe_tier)")})


def field(con):
    """The same quarter-long hedge across every fund we can measure, newest week, and what earlier weeks turned out to be worth."""
    def build():
        if not T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'fund_hedge_q'"):
            return None
        d = T.one(con, "SELECT max(as_of) FROM fund_hedge_q")
        R = con.execute("SELECT back_cut, back_gap, fall_raw, fall_hedged, rise_raw, rise_hedged FROM fund_hedge_q WHERE as_of = ?", (d,)).fetchall()
        if len(R) < 30:
            return None
        s = con.execute("SELECT as_of, fund, hedged, gap, gap_hedged FROM fund_hedge_q_score").fetchall()
        mid = lambda k, m=100: round(m * st.median(x[k] for x in R if x[k] is not None), 1)
        return {"n": len(R), "on": T.day(d), "own": round(mid(0)), "gap": round(mid(1)), "fall": [mid(2), mid(3)], "rise": [mid(4), mid(5)], "first": T.day(T.one(con, "SELECT min(as_of) FROM fund_hedge_q")),
                "live": {"weeks": len({x[0] for x in s}), "own": round(100 * st.median(1 - abs(x[2]) / abs(x[1]) for x in s if x[1])), "gap": round(100 * st.median(1 - abs(x[4]) / abs(x[3]) for x in s if x[3]))} if s else None}
    return B.mem(("hfield", T.now().date().isoformat(), M.mark(con)), build)


def quarter(con, u, act, one, eq, share_):
    """What each kind of hedge did when it was opened once and held for a quarter. Every row uses the same tenth of the fund, so they can be compared; the last one shows the whole market part."""
    import desk
    w, b, f = u["w"], u["b"], B.facts(con)
    top = [i for i in sorted(act, key=lambda i: -abs(act[i])) if i in f][:3]     # the three widest gaps to the benchmark
    shut = {**w, **{i: b.get(i, 0) for i in top}}
    px = desk.prices(con, [*w, *b])
    px = px.set_axis([str(d)[:10] for d in px.index])
    q = Q.quarters(con, w, b, px, None, [shut])
    if q is None or len(q["to"]) < Q.FEW:
        return None
    F, futs = q["r"][:, 0], Q.futures(q)
    a = Q.best([r for r in futs if r["w"] is not None and r["ok"].all()])
    p1 = lambda v: None if v is None else r1(100 * v)
    base = Q.split(q, F)
    def row(name, how, r, kind, note=""):
        s = Q.split(q, r)
        return {"name": name, "how": how, "kind": kind, "down": p1(s["down"]), "up": p1(s["up"]), "worst": p1(s["worst"]), "gap": p1(s["gap"]), "note": note}
    room = None if eq is None else 100 * share_ - eq
    rows = [row("As it is", "Fully invested, nothing changed.", F, "base")]
    rows.append(row("A tenth more in cash", "Sell a tenth of every holding, buy it back later." + ("" if room is None else f" Its document asks for at least {eq:.0f}% in shares, so it has {max(0, room):.0f} points of room."), (1 - Q.UNIT) * F - Q.UNIT * Q.CASH_COST, "cash", "" if room is None or room >= 100 * Q.UNIT else "More than its document allows"))
    if a:
        x = q["x"][:, list(H.FUTURES).index(a["name"])]
        rows.append(row(f"A tenth short in {a['name']} futures", "Open once, roll monthly, close after the quarter.", F - Q.UNIT * x - Q.UNIT * Q.FUT_COST, "future"))
    rows.append(row("Its three widest gaps closed", "Move " + T.joined([f"{f[i]['symbol']} ({act[i]:+.1f})".replace("-", "\u2212") for i in top]) + " to benchmark weight.", q["r"][:, 2] - Q.CASH_COST * sum(abs(act[i]) for i in top) / 200, "bet"))
    if a:
        rows.append(row(f"The whole market part, short {a['name']}", f"A position worth {100 * a['w']:.0f}% of the fund. Shown for its price, not as an option most funds have.", a["h"], "full"))
    full = [{"name": r["name"], "w": None if r["w"] is None else round(100 * r["w"]), "cut": None if r["cut"] is None else round(100 * r["cut"]), "gcut": None if r["gcut"] is None else round(100 * r["gcut"]), "n": r["n"]} for r in futs]
    full.sort(key=lambda r: -(r["cut"] if r["cut"] is not None else -999))
    n, d = len(F), int((F < 0).sum())
    k = Q.split(q, F)["when"]
    return {"rows": rows, "full": full, "n": n, "falls": d, "rises": n - d, "from": T.day(q["from"][0]), "to": T.day(q["to"][-1]), "worst_when": f"{T.day(k[0])} to {T.day(k[1])}", "best": a and a["name"], "base": {x: p1(base[x]) for x in ("down", "up", "worst", "gap")}}


def risk(con, key, picks=None):
    u = pm.unit(con, key, picks)
    if not u or not u["b"]:
        return {"found": False}

    def build():
        f, w, b = B.facts(con), u["w"], u["b"]
        one = (u["ks"] or [u.get("like")])[0] if len(u["ks"]) <= 1 else None
        px = pm.daily(con)
        days, y, z = H.series(con, u, px)
        if y is None or z is None:
            return {"found": False, "error": "Too few of its shares have a year of prices, so no hedge can be measured."}
        beta = float(np.cov(y, z)[0, 1] / z.var(ddof=1))
        te = float((y - z).std() * 250 ** .5 * 100)

        # the bets behind the gap
        act = {i: w.get(i, 0) - b.get(i, 0) for i in set(w) | set(b)}
        ids = [i for i in act if i in px.columns and px[i].notna().sum() >= H.FIT]
        R = px[ids].iloc[-(H.YEAR + 1):].pct_change(fill_method=None).iloc[1:].fillna(0).to_numpy()
        ww, bw = (np.array([x.get(i, 0) for i in ids]) for x in (w, b))
        ww, bw = ww / ww.sum(), bw / bw.sum()
        C = np.cov(R, rowvar=False) * 250
        a = ww - bw
        v = float(a @ C @ a)
        part = a * (C @ a) / v if v > 0 else a * 0
        rel = R - z[:, None]                                                   # each share's move beside the benchmark
        sd = rel.std(0)
        rho = (rel - rel.mean(0)).T @ (rel - rel.mean(0)) / len(rel) / np.where(np.outer(sd, sd) > 0, np.outer(sd, sd), 1)
        fno, bets = futures(con), []
        def without(j):                                                        # straying once this one gap is closed and the rest moves in proportion
            n = ww.copy(); n[j] = 0; n = n / n.sum() * (1 - bw[j]); n[j] = bw[j]
            d = n - bw
            return float(d @ C @ d) ** .5 * 100
        for j in np.argsort(-part)[:10]:
            i, x = ids[j], 100 * a[j]
            if part[j] < .02 or i not in f:
                continue
            may, why = MD.may(con, one, i) if one else ("core", "")
            op = [k for k in range(len(ids)) if k != j and a[k] * a[j] < 0 and abs(a[k]) >= .003 and ids[k] in f]
            mate = max(op, key=lambda k: rho[j, k], default=None)
            near = [k for k in range(len(ids)) if k != j and x < 0 and ids[k] in f and f[ids[k]]["ours"] and (f[ids[k]]["delivery"] or 0) >= B.FLOOR and rho[j, k] >= .3]
            near = [k for k in sorted(near, key=lambda k: -rho[j, k])[:6] if not one or MD.may(con, one, ids[k])[0] in ("core", "side")][:2]
            ways = []
            if x > 0:
                ways.append("Sell part of it")
                ways.append("A short future on the same share counts as a hedge" if i in fno else "It has no listed future")
            else:
                ways.append({"core": "You may buy it", "side": "You may buy it from the part left for other shares", "ask": "Ask compliance before buying it", "no": "The fund may not buy it"}[may])
                if near:
                    ways.append("Closest movers you may own: " + T.joined([f"{f[ids[k]]['symbol']} ({rho[j, k]:.2f})" for k in near]))
            bets.append({"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "a": r1(x), "part": round(100 * part[j]), "te": r1(without(j)), "future": i in fno, "ways": ways, "why": why,
                         "mate": {"isin": ids[mate] if f[ids[mate]]["ours"] else None, "symbol": f[ids[mate]]["symbol"], "a": r1(100 * a[mate]), "rho": r2(rho[j, mate])} if mate is not None and rho[j, mate] >= .25 else None})
        in50 = held_list(con, "NIFTY 50") | held_list(con, "S&P Bse Sensex")
        share_ = 1 - (u["cash"] or 0) / 100
        call = sorted(((x, i) for i, x in w.items() if i in in50), reverse=True)
        p = MD.profile(con, one) if one else None
        room = 100 * share_ - p["eq"][0] if p and p["eq"] and p["eq"][0] > 0 and u["cash"] is not None else None
        fl = field(con)
        hold = quarter(con, u, act, one, p["eq"][0] if p and p["eq"] and p["eq"][0] > 0 and u["cash"] is not None else None, share_)
        R = {r["kind"]: r for r in hold["rows"]} if hold else {}
        if hold and "future" in R:
            t, z0, full = R["future"], R["base"], R["full"]
            head = f"Held for a quarter, a tenth of the fund short in {hold['best']} futures took {r1(t['down'] - z0['down'])} points off its average falling quarter and gave up {r1(z0['up'] - t['up'])} in a rising one."
            lesson = f"Hedging its whole market part would have turned an average rising quarter from {z0['up']}% into {full['up']}%, and moved its usual quarterly gap to the benchmark from {z0['gap']} to {full['gap']} points. " + (f"Closing its three widest gaps took that gap to {R['bet']['gap']}: the bets are the cheaper place to cut risk." if R["bet"]["gap"] < z0["gap"] else "Closing its three widest gaps would not have narrowed it either.")
        elif hold:
            head, lesson = f"In an average falling quarter it lost {-R['base']['down']}%, and in a rising one it made {R['base']['up']}%.", "No index future has enough shared history with it to judge a hedge."
        else:
            head, lesson = "Too few of its shares have the price history to judge a hedge held for a quarter.", "What is left is the size of each bet, below."
        out = {"found": True, "name": u["name"], "bench": u["bench"]["name"], "kind": u["bench"]["kind"], "month": T.month(u["month"]), "beta": r2(beta), "te": r1(te), "days": len(y), "hold": hold, "bets": bets, "head": head, "lesson": lesson,
               "cash": {"text": f"One point more in cash takes about {beta / 100:.3f} off the fund's {beta:.2f} sensitivity to its benchmark." + (f" Its document asks for at least {p['eq'][0]:.0f}% in shares; it has {100 * share_:.0f}%, so there {'are' if room > 0 else 'is no room:'} {abs(room):.0f} points {'of room' if room > 0 else 'below that'}." if room is not None else ""), "room": r1(room)},
               "calls": {"n": len(call), "share": r1(sum(x for x, _ in call) * share_), "rows": [{"isin": i, "symbol": f[i]["symbol"], "w": r1(x)} for x, i in call[:8]], "cap": 15, "may": not (p and p["kind"] == "index")},
               "field": fl, "law": [{"name": n, "text": t} for n, t in LAW], "sebi": SEBI,
               "notes": [f"Every hedge here is opened once and left alone for {Q.HELD} sessions, about three months. A fund cannot run hedges for days or weeks, so shorter ones are left out. That length is our working rule: we found no SEBI rule that sets a minimum.",
                         "The hedge's weight is fitted on the 120 sessions before each quarter, so no quarter helped to choose its own hedge.", "Today's portfolio is held fixed through every quarter. Its shares were picked since, so the levels flatter it: read the difference between two lines, not the level of one.",
                         f"Costs: {Q.FUT_COST * 1e4:.0f} hundredths of a percent of the futures position a quarter (three monthly rolls, with slippage assumed), {Q.CASH_COST * 1e4:.0f} of any money moved to cash and back. Interest on the cash and the premium in futures prices are left out, and both would help the hedge a little.",
                         "Index closes stand in for futures prices. Margin is not measured. Selling calls cannot be tested here: we hold no option prices.", "'Closest movers' compares how shares moved beside the benchmark over a year. Below about 0.13 is noise, and a link can fade.", "A scheme may use futures only if its own document says so. This page measures; it does not tell anyone to trade."]}
        T.assert_plain(out, skip=pm.SKIP + ("key",))
        return out
    return build() if key == "me" or picks else B.mem(("hrisk", key, T.now().date().isoformat()), build)


def _selftest(con):
    B.fresh(con)
    k = next(k for k in B.base(con)["schemes"] if k.startswith("s-uti-") and "transportation" in k)
    x = risk(con, k)
    R = {r["kind"]: r for r in x["hold"]["rows"]}
    assert x["found"] and x["hold"]["n"] >= Q.FEW and 0 < x["beta"] < 2 and x["bets"], x
    assert R["base"]["down"] < R["cash"]["down"] < 0 < R["cash"]["up"] < R["base"]["up"] and R["base"]["worst"] < R["future"]["worst"], R      # a hedge costs something in rising quarters and saves something in falling ones
    assert R["full"]["gap"] > R["base"]["gap"], R                                # hedging the market away moves the fund away from its benchmark
    for r in x["bets"]:
        assert r["te"] < x["te"] + .3, (r["symbol"], r["te"], x["te"])
    n = next(k for k in B.base(con)["schemes"] if "largecap" in k and B.base(con)["schemes"][k]["live"])
    y = risk(con, n)
    assert y["calls"]["n"] >= 10 and y["hold"]["full"][0]["cut"] > 40, (n, y["calls"]["n"], y["hold"]["full"][0])
    return x


if __name__ == "__main__":
    import sqlite3
    x = _selftest(sqlite3.connect(f"file:{H.DB}?mode=ro", uri=True))
    print(x["head"], x["lesson"], x["cash"]["text"], x["field"], sep="\n")
    for r in x["hold"]["rows"] + x["hold"]["full"]:
        print(r)
    for r in x["bets"]:
        print(r)
    print(x["calls"])
