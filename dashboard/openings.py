"""What a manager could look at next: questions raised by the portfolio's own numbers, shares worth a check on both sides, dates, and buying or selling that rules force on others.

Everything uses public information and is open to anyone: index notices, AMFI's list, month-end portfolios. It names things to check, never what to do. The rating is trade.py's.
"""
import csv
import json
import statistics as st
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "dashboard"), str(ROOT / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import desk as D                                                               # noqa: E402
import factors as F                                                            # noqa: E402
import mandate as MD                                                           # noqa: E402
import model as M                                                             # noqa: E402
import pm                                                                      # noqa: E402
import today as T                                                              # noqa: E402
import trade as X                                                              # noqa: E402

r1, r2 = pm.r1, pm.r2


def caps(con):
    """Who may move between AMFI's large, mid and small lists in January: average market value from July so far, ranked, with a safety margin on both sides of the line."""
    def build():
        d = T.now().date()
        half = (f"{d.year}-07-01", f"{d.year}-12-31") if d.month > 6 else (f"{d.year}-01-01", f"{d.year}-06-30")
        eff = f"1 Feb {d.year + 1}" if d.month > 6 else f"1 Aug {d.year}"
        old = {i: r for i, r in con.execute("SELECT isin, rank FROM amfi_cap_rank WHERE as_of = (SELECT max(as_of) FROM amfi_cap_rank)")}
        f = B.facts(con)
        avg = dict(con.execute("SELECT entity, avg(adj_close) FROM price_daily WHERE +kind = 'stock' AND date BETWEEN ? AND ? AND adj_close > 0 GROUP BY entity", half))
        cap = {}
        for i, p, m in con.execute("SELECT isin, price, mcap_cr FROM valuation_snapshot WHERE price > 0 AND mcap_cr > 0"):
            if i in avg:
                cap[i] = m * avg[i] / p
        gone = sorted(r for i, r in old.items() if i not in cap and r <= 300)     # large names we hold no price for keep their old place
        L = sorted(cap, key=lambda i: -cap[i])
        new, k = {}, 0
        for n, i in enumerate(L):
            while k < len(gone) and gone[k] <= n + 1 + k:
                k += 1
            new[i] = n + 1 + k
        band = lambda r: "Large" if r <= 100 else "Mid" if r <= 250 else "Small"
        out = []
        for i, r in new.items():
            o = old.get(i)
            if o and band(o) != band(r) and i in f:
                line = 100 if 100 in (*range(min(o, r), max(o, r)),) else 250
                far = abs(r - line)
                if far >= (4 if line == 100 else 8):
                    out.append({"isin": i, "symbol": f[i]["symbol"], "name": f[i]["name"], "was": band(o), "to": band(r), "old": o, "new": r, "up": r < o, "sure": "Likely" if far >= (12 if line == 100 else 25) else "Close call"})
        out.sort(key=lambda x: (x["sure"] != "Likely", x["new"]))
        return {"rows": out, "eff": eff, "from": T.day(half[0]), "text": f"AMFI ranks companies by average market value from {T.day(half[0])} to {T.day(half[1])} and publishes the new list in the first days after that. Funds then have until about {eff} to follow it. This is our own estimate from prices so far. It leaves out companies we hold no price for, and new listings can push everyone down a place or two."}
    return B.mem(("caps", T.now().date().isoformat()), build)


def index_moves(con):
    """Names joining or leaving the Nifty 500 on a date still ahead, from NSE's own notices."""
    p = ROOT / "data/processed/index_changes_nifty500.json"
    if not p.exists():
        return []
    d = T.now().date().isoformat()
    sy = {v["symbol"]: i for i, v in B.facts(con).items()}
    return [{"isin": sy.get(r["symbol"]), "symbol": r["symbol"], "name": r["company"].strip(), "in": r["action"] == "include", "on": T.day(r["effective_date"]), "url": r["source_url"], "told": T.day(r["announced_at"][:10])} for r in json.loads(p.read_text(encoding="utf-8"))["rows"] if r["effective_date"] >= d]


def streaks(con):
    """Shares that far more schemes bought than sold (or the reverse) in each of the last three months."""
    def build():
        b, f = B.base(con), B.facts(con)
        ps = [b["newest"], B.back(b["newest"]), B.back(b["newest"], 2)]
        cnt = {p: defaultdict(lambda: [0, 0, 0.0]) for p in ps}
        for k, s in b["schemes"].items():
            if s["passive"] or s["kind"] != "Equity":
                continue
            for p in ps:
                if p in s["months"]:
                    for i, (what, ch, cr) in (B.moves(con, k, p) or {}).items():
                        c = cnt[p][i]
                        c[0] += what in ("New", "Added"); c[1] += what in ("Exited", "Trimmed"); c[2] += cr
        out = {}
        for i in f:
            c = [cnt[p][i] for p in ps if i in cnt[p]]
            if len(c) == 3 and f[i]["ours"]:
                if all(x[0] >= 5 and x[0] >= 1.3 * x[1] and x[2] > 0 for x in c):
                    out[i] = {"way": 1, "buy": sum(x[0] for x in c), "sell": sum(x[1] for x in c), "net": round(sum(x[2] for x in c))}
                elif all(x[1] >= 5 and x[1] >= 1.3 * x[0] and x[2] < 0 for x in c):
                    out[i] = {"way": -1, "buy": sum(x[0] for x in c), "sell": sum(x[1] for x in c), "net": round(sum(x[2] for x in c))}
        return out
    return B.mem(("streaks",), build)


def ahead(con, i, m, bm):
    """The share against the fund's benchmark over about m months, from the daily table."""
    px = pm.daily(con)
    if i not in px.columns:
        return None
    n = 21 * m
    a = px[i].dropna()
    if len(a) <= n or n not in bm:
        return None
    return 100 * (a.iloc[-1] / a.iloc[-1 - n] - bm[n])


def nxt(con, key, picks=None):
    u = pm.unit(con, key, picks)
    if not u:
        return {"found": False}

    def build():
        f, w, b = B.facts(con), u["w"], u["b"]
        px, sk, fl = pm.daily(con), streaks(con), B.flows(con)
        bm = {}
        for n in (63, 126):
            t = {i: x for i, x in b.items() if i in px.columns and px[i].notna().iloc[-1 - n]}
            s = sum(t.values())
            bm[n] = sum(x * px[i].iloc[-1] / px[i].iloc[-1 - n] for i, x in t.items()) / s if s else 1
        riv = X.rivals(con, key, 8) if u["ks"] else []
        rb = defaultdict(int)
        for k, _ in riv:
            for i in B.positions(con, B.base(con)["schemes"][k]["last"]).get(k, {}):
                rb[i] += 1
        V = M.views(con)
        likes, shuns = ({i for i, v in V.items() if v["view"] == k} for k in ("watch", "avoid"))
        pool = [i for i in set(b) | set(rb) | likes | {i for i, s in sk.items() if s["way"] > 0} if f.get(i, {}).get("ours") and (f[i]["delivery"] or 0) >= B.FLOOR]
        secs = {f[i]["sector"] for i in b if i in f}
        one = u["ks"][0] if len(u["ks"]) == 1 else None
        fits = {i: MD.may(con, one, i) for i in pool} if one else {}
        barred = sum(v[0] in ("ask", "no") for v in fits.values())
        pool = [i for i in pool if (fits[i][0] in ("core", "side") if one else f[i]["sector"] in secs) and w.get(i, 0) - b.get(i, 0) < 1]
        shut = sorted((i for i in pool if i in shuns), key=lambda i: -b.get(i, 0))          # the model would avoid these, so they are never put forward to buy
        pool = [i for i in pool if i not in shuns]
        pool.sort(key=lambda i: -(99 * (i in likes) + b.get(i, 0) - w.get(i, 0) + .4 * rb.get(i, 0) + (1 if sk.get(i, {}).get("way") == 1 else 0)))
        def rate(i, side):
            m = X.marks(con, i, None, side)
            g = X.gates(con, i, side)
            return {"isin": i, "symbol": f[i]["symbol"], "name": f[i]["name"], "sector": f[i]["sector"], "rating": m["total"], "w": r2(w.get(i, 0)), "b": r2(b.get(i, 0)), "a": r2(w.get(i, 0) - b.get(i, 0)), "rel": r1(ahead(con, i, 6, bm)), "rivals": rb.get(i, 0), "of": len(riv),
                    "stop": [x["name"] for x in g if x["ok"] is False], "unk": [x["name"] for x in g if x["ok"] is None], "model": V[i]["view"] if i in V and V[i]["view"] != "lean" else None, "mtext": V[i]["text"] if i in V else None, "may": fits[i][0] if i in fits else None, "why": fits[i][1] if i in fits else None, "stage": m["chart"] and m["chart"]["stage"], "for": [x["name"] for x in m["pros"][:3]], "against": [x["name"] for x in m["cons"][:2]], "streak": {1: "Funds have bought it three months running", -1: "Funds have sold it three months running"}.get(sk.get(i, {}).get("way"))}
        buy = sorted((rate(i, "buy") for i in pool[:36]), key=lambda r: (r["model"] != "watch", -(r["rating"] or 0)))
        held = sorted((i for i in w if f.get(i, {}).get("ours")), key=lambda i: (i not in shuns, -w[i]))[:45]
        sell = sorted((rate(i, "sell") for i in held), key=lambda r: (r["model"] != "avoid", -(r["rating"] or 0)))
        Q = []
        add = lambda size, kind, title, why, i=None, side=None: Q.append({"size": size, "kind": kind, "title": title, "why": why, "isin": i, "symbol": f[i]["symbol"] if i else None, "side": side})
        for r in [r for r in sell if r["model"] == "avoid" and r["w"] >= .3][:3]:
            add(3 if V[r["isin"]]["sure"] else 2, "Model", f"Our model would avoid {r['symbol']}. Why do you hold {r['w']:.1f}%?", V[r["isin"]]["text"] + (" We checked this one in the filing." if V[r["isin"]]["sure"] else " Nobody has checked this one by hand yet."), r["isin"], "sell")
        for r in [r for r in buy if r["model"] == "watch" and r["w"] < .05 and (r["rating"] or 0) >= 50][:2]:
            add(2, "Model", f"Our model is watching {r['symbol']} and you own none. Worth a look?", V[r["isin"]]["text"], r["isin"], "buy")
        for i in [i for i in w if i in V and V[i]["flags"] and V[i]["view"] == "watch" and w[i] >= .3][:2]:
            add(2, "Model", f"Something changed at {f[i]['symbol']}, which our model watches. Have you read it?", ". ".join(V[i]["flags"]) + ".", i, "sell")
        br = M.brief(con, key, w, b, f)
        if br["warned"]:
            add(3, "Model", "A market warning is on. Is the fund carrying the market risk you want?", br["warn"] + (" " + br["cover"]["text"] if br["cover"] else ""))
        for r in [x for x in sell if x["a"] > .4 and (x["rel"] or 0) <= -8 and (x["rating"] or 0) >= 50][:3]:
            add(3, "Held", f"Is {r['symbol']} still worth {r['w']:.1f}% of the fund?", f"It trails the benchmark by {abs(r['rel']):.0f} points over six months and you hold {r['a']:.1f} points more than the index. {'Against it: ' + T.joined([x.lower() for x in r['for'][:2]]) + '.' if r['for'] else ''}", r["isin"], "sell")
        for r in [x for x in buy if x["a"] < -.4 and (x["rel"] or 0) >= 5 and (x["rating"] or 0) >= 52][:3]:
            add(3, "Missing", f"Why {'do you not own' if r['w'] < .05 else 'do you own so little of'} {r['symbol']}?", f"It leads the benchmark by {r['rel']:.0f} points over six months, and you hold {abs(r['a']):.1f} points less than the index." + (f" {r['rivals']} of your {r['of']} closest rivals {'owns' if r['rivals'] == 1 else 'own'} it." if r["rivals"] else ""), r["isin"], "buy")
        for i in [i for i in w if sk.get(i, {}).get("way") == -1 and w[i] >= .5][:2]:
            add(2, "Held", f"Others have been leaving {f[i]['symbol']} for three months. Do you know why?", f"{sk[i]['sell']} sales against {sk[i]['buy']} purchases by active schemes, a net ₹{abs(sk[i]['net']):,.0f} crore out.", i, "sell")
        for i in sorted((i for i in sk if sk[i]["way"] == 1 and w.get(i, 0) - b.get(i, 0) < -.3 and i in b), key=lambda i: -sk[i]["net"])[:2]:
            add(2, "Missing", f"Others have been building {f[i]['symbol']} for three months. Are you late or early?", f"{sk[i]['buy']} purchases against {sk[i]['sell']} sales by active schemes, a net ₹{sk[i]['net']:,.0f} crore in.", i, "buy")
        d0 = T.now().date()
        evs = [(d, i, x, k) for d, i, x, k in con.execute("SELECT event_date, isin, description, kind FROM catalyst_calendar WHERE event_date >= ? ORDER BY event_date", (d0.isoformat(),)) if i in w or i in b]
        for d, i, x, k in evs:
            a = w.get(i, 0) - b.get(i, 0)
            if k == "results" and (date.fromisoformat(d) - d0).days <= 30 and abs(a) >= .8:
                add(2, "Date", f"{f[i]['symbol']} reports on {T.day(d)}. Are you happy with your gap?", f"You hold {abs(a):.1f} points {'more' if a > 0 else 'less'} than the benchmark going in.", i, "sell" if a > 0 else "buy")
        val = u["val"]
        slow = sorted(((val[i] / (f[i]["delivery"] * pm.SPEED), i) for i in w if val.get(i) and f.get(i, {}).get("delivery") and w[i] >= .5), reverse=True)[:1]
        for n, i in slow:
            if n > 15:
                add(1, "Size", f"Could you get out of {f[i]['symbol']} if you had to?", f"₹{val[i]:,.0f} crore would take about {n:.0f} days at a fifth of normal delivery.", i, "sell")
        for r in pm.rules(con, u, f):
            if r["ok"] is None:       # exempt, so nothing to ask
                continue
            if not r["ok"] or (r["kind"] == "at most" and r["have"] >= .85 * r["limit"]) or (r["kind"] == "at least" and r["have"] < r["limit"] + 3):
                add(3 if not r["ok"] else 1, "Rule", f"{r['name']}: {r['have']:g}{r['unit']} against {r['kind']} {r['limit']}{r['unit']}", r["text"])
        fa = F.fund(con, key, picks)
        for x in [x for x in fa.get("rows", []) if x["dir"]][:1]:
            add(2, "Driver", f"Do you mean to bet on {x['name'][0].lower() + x['name'][1:] if x['name'][:2] not in ('US', 'RB', 'GS') else x['name']}?", f"{F.CAUSE[x['key']]} would {'help' if x['dir'] > 0 else 'hurt'} this fund against its benchmark. {x['now']}.")
        Q.sort(key=lambda q: -q["size"])
        kinds, q2 = defaultdict(int), []
        for q in Q:
            kinds[q["kind"]] += 1
            if kinds[q["kind"]] <= 4:
                q2.append(q)
        cp = caps(con)
        touch = lambda i: "You hold it" if i in w else "In your benchmark" if i in b else ""
        out = {"found": True, "name": u["name"], "bench": u["bench"]["name"], "month": T.month(u["month"]), "ask": q2[:9], "buy": [r for r in buy if (r["rating"] or 0) >= 50][:12], "sell": [r for r in sell if (r["rating"] or 0) >= 48 or r["model"] == "avoid"][:12], "nb": len(pool[:36]), "barred": barred, "model": br, "shut": [{"isin": i, "symbol": f[i]["symbol"], "text": V[i]["text"]} for i in shut], "ns": len(held),
               "dates": [{"on": T.day(d), "isin": i, "symbol": f[i]["symbol"], "what": T.clean(k.split(":")[0]) if not k.startswith("ex_date") else "Goes ex-" + k.split(":")[-1].strip(), "text": x[:140], "a": r2(w.get(i, 0) - b.get(i, 0)), "w": r2(w.get(i, 0))} for d, i, x, k in evs if i in f][:30],
               "index": [{**r, "touch": touch(r["isin"])} for r in index_moves(con)], "caps": {**cp, "rows": sorted(({**r, "touch": touch(r["isin"])} for r in cp["rows"]), key=lambda r: (not r["touch"], r["sure"] != "Likely", r["new"]))[:40]},
               "build": [{"isin": i, "symbol": f[i]["symbol"], "sector": f[i]["sector"], **{k: v for k, v in sk[i].items()}, "w": r2(w.get(i, 0)), "b": r2(b.get(i, 0))} for i in sorted(sk, key=lambda i: (f[i]["sector"] not in secs, -abs(sk[i]["net"])))[:30]],
               "notes": ["These are questions raised by the numbers, not advice. A rating says how the evidence leans.", "Buying or selling ahead of index and list changes is open to everyone because the notices are public. Many others do the same, so much of the move may already have happened by the time you act.",
                         "Only what is public is used. Trading on another fund's unpublished orders is front-running and against the law."]}
        T.assert_plain(out, skip=B.SKIP + ("key", "url", "text", "kind"))
        return out
    return build() if key == "me" or picks else B.mem(("pm_next", key, T.now().date().isoformat(), M.mark(con)), build)


def warm(con):
    """The opening desk, ready before anyone asks: the shared tables, every page of the first fund, and each benchmark's daily level."""
    import desk
    import hedge
    first = pm.desk_list(con)["first"]["key"]
    B.mem("px_all", lambda: desk.all_prices(con))
    for fn in (lambda: pm.fund(con, first), lambda: pm.ship(con, first), lambda: F.grid(con), lambda: F.fund(con, first), lambda: nxt(con, first), lambda: hedge.risk(con, first)):
        fn()
    for i in B.facts(con):
        X.chart_part(con, i)
    for k, e in B.base(con)["ent"].items():
        if e["type"] == "Scheme":
            u = pm.unit(con, k)
            if u and u["b"]:
                pm.bench_px(con, u)


B.EXTRA.append(warm)


if __name__ == "__main__":
    print("openings: import only")
