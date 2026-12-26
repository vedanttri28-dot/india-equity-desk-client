"""Is it an edge or just a number? The six checks of scripts/edge_check.py, laid out for the model's rules, the Monday idea the operator sent, and the funds of the category.

  page(con, key)    every rule and every fund beside the same five limits, best explained first

The rules come from data/processed/edge.json (scripts/edge_check.py run). The funds are worked out here from month-end net asset values, as declared in test 63: descriptive, nobody is accepted or rejected.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import edge_check as E
import notes as N
import rivals as R
import timeline
import today as T

OWN = N.mark(Path(__file__))
FILE = ROOT / "data/processed/edge.json"
CHECKS = [["Bigger than its own noise", "The average result divided by its error, called t. Under 2 is a coin flip; we ask for 3."], ["Better than luck", "The same results are reshuffled 2,000 times. At most 1 reshuffle in 100 may look as good."], ["Both halves agree", "Cut the record in two. Both halves have to make money."],
          ["Survives losing its best days", "Take the best results out. What is left must still have a t of 2 or more."], ["No year that would make you quit", "The worst calendar year may not lose more than an average year makes."]]
NAMES = {"nasdaq": ["Buy the Nasdaq every Monday, sell at the close", "The idea you sent, run again on the Nasdaq 100 fund QQQ"], "monday": ["The same idea in India: buy the Nifty 50 every Monday", "Open to close, every Monday since January 2019"], "monday_transport": ["The same idea on your benchmark", "Nifty Transportation & Logistics, since the NSE began publishing its opening value in December 2024"],
         "post_results_overreaction_long_v1": ["Model rule 1: buy a share that fell hard on its results", "Bought five sessions after the results, held for twenty, against the Nifty 500"], "post_results_jump_drift_long_v1": ["Model rule 2: buy a share that jumped on its results", "Bought five sessions after the results, held for twenty, against the Nifty 500"]}


def n_(x, d=2):
    return f"{x:,.{d}f}".replace("-", "−")


def verdict(r, what):
    """One line a reader can repeat, built from which limits were passed."""
    k, unit = sum(r["pass"]), {"day": "Monday", "month": "month"}[what]
    if r["mean"] <= 0:
        return "bad", f"No edge. It lost {n_(-r['mean'])}% {'a ' + unit if what == 'day' else 'a month'} on average{', after costs' if what == 'day' else ''}."
    if k == 5:
        return "good", "It passes all five limits. That is rare, and it still says nothing about next year."
    miss = [c for c, ok in zip(("it is not clear of its own noise", "luck could have done it", "one half of the record lost money", f"without its {r['cut']} best {unit}s little is left", "one year lost more than a normal year makes"), r["pass"]) if not ok]
    return ("", f"Not proven: {T.joined(miss)}.") if k else ("bad", f"It made {n_(r['mean'])}% a {unit}, and fails every limit.")


def series(con):
    """Month's change of an index plus a twelfth of its dividend yield, per cent."""
    out = {}
    for name in ("Nifty 500", "Nifty Transportation & Logistics"):
        end = {}
        for d, c, y in con.execute("SELECT date, close, div_yield FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date", (name,)):
            end[d[:7]] = (c, y or 0, d)
        ps = sorted(end)
        out[name] = {b: 100 * (end[b][0] / end[a][0] - 1) + end[a][1] / 12 for a, b in zip(ps, ps[1:]) if B.back(b) == a}
    return out


def lead(nav, ix, last):
    k = sorted(p for p in nav if p in ix and p <= last)
    return k, [100 * nav[p] - ix[p] for p in k]


def funds(con, key):
    v, I = R.versus(con, key), series(con)
    if not v.get("found"):
        return []
    nav, own, out = B.navs(con), I.get(v["bench"]["name"]) or v["bench"]["month"], []
    last = max(p for p in (nav.get(key) or {"": 0}))
    for f in v["funds"]:
        s = nav.get(f["key"]) or {}
        for ix, nm, tag in ((own, v["bench"]["name"], "own"), (I["Nifty 500"], "Nifty 500", "wide")):
            k, x = lead(s, ix, last)
            if len(k) < 12 or tag == "wide" and not f["me"]:
                continue
            r = E.checks(x, [p[:4] for p in k])
            r.update(id=f"{tag}-{f['key']}", name=f"{'Your fund' if f['me'] else f['name']} against {'its benchmark' if tag == 'own' else 'the Nifty 500'}", sub=f"{f['full']}, {len(k)} months since {T.month(k[0])}, after the fund's own costs", kind="fund", me=f["me"], what="month", line=[[p, round(a, 2)] for p, a in zip(k, x)], wide=tag == "wide", index=nm, ret=f["ret"], bret=v["bench"]["ret"])
            r["from"], r["to"] = k[0], k[-1]
            out.append(r)
    me = next((r for r in out if r["me"] and not r["wide"]), None)
    if me:
        mine = dict(me["line"])
        for r in out:                                                          # the others are younger: only the months both funds lived through can be compared
            both = [(x, mine[p]) for p, x in r["line"] if p in mine]
            if not r["me"] and len(both) >= 12:
                r["same"] = [len(both), round(sum(a for a, _ in both) / len(both), 2), round(sum(b for _, b in both) / len(both), 2)]
        try:
            h = timeline.habits(v, key, [p for p in v["months"][-12:] if R.earned(v, key, p)])
            me["where"] = {"Shares held above the benchmark": round(h["over"] / 100, 2), "Shares held below the benchmark": round(h["under"] / 100, 2)}
            me["where_t"] = f"What each side added to the fund over the last {h['months']} months, in points"
        except (KeyError, TypeError, ValueError):
            pass
    return out


def tell(r):
    """What the record means for the reader, in two or three plain sentences."""
    i, S = r["id"], []
    if i == "nasdaq":
        S = [f"The claim holds up when we run it again: {r['n']} Mondays, {n_(r['mean'])}% a Monday after costs. Before costs its t is {n_(r['week'][0][2], 1)}, close to the 3.2 you were told; after costs it is {n_(r['t'], 1)}.",
             f"It also breaks where the author said it would. Without the ten best Mondays the total falls from {n_(r['total'], 0)}% to {n_(r['left'], 0)}%. In 2021 and 2022 it made nothing.", f"Mondays after a falling Friday made {n_(r['where']['Mondays after a falling session'][0])}%, after a rising one {n_(r['where']['Mondays after a rising session'][0])}%, so the pattern he describes is there. It was found by looking, on a market this fund cannot buy."]
    elif i == "monday":
        S = [f"In India the idea loses. Over {r['n']} Mondays the Nifty 50 fell {n_(-r['week'][0][1])}% from open to close on average, before costs.", f"The gain comes overnight instead: from the last close to Monday's open the index rose {n_(r['where'][chr(84) + 'he night before, close to Monday' + chr(39) + 's open'])}% on average. A fund that has to buy on a Monday has, on average, paid less at the close than at the open.", "We declared the test before looking, and it failed. It is not in the model, and the weekday table is here to show how easy it is to find a pattern by staring."]
    elif i == "monday_transport":
        S = [f"Only {r['n']} Mondays exist for this index. The average is {n_(r['mean'])}% and its t is {n_(r['t'], 1)}, which is nothing."]
    elif r["kind"] == "rule":
        S = [f"{r['trades']} past trades, put together by month because trades of the same month move together: {r['n']} months, {n_(r['mean'])}% a month's trades against the Nifty 500 after costs, price slippage and tax.", "This is why the model has put no money anywhere. Its list is a reading list; a rule has to pass these limits before it becomes a call."]
    elif r["kind"] == "fund":
        who = "Your fund" if r["me"] else r["name"].split(" against")[0]
        S = [f"{who} was {n_(abs(r['mean']))}% a month {'ahead of' if r['mean'] > 0 else 'behind'} {r['index']} over {r['n']} months, and the gap swung by {n_(r['sd'])}% from month to month."]
        if r["need"] and r["need"] > r["n"]:
            y = r["need"] / 12
            S.append(f"At that lead and that swing it takes about {y:,.0f} years of months to tell skill from luck." if y < 200 else "The lead is so small beside the swing that no working life is long enough to prove it.")
        if r.get("same"):
            n, a, b = r["same"]
            S.append(f"In the {n} months both funds existed, {who} averaged {n_(a)}% a month against the benchmark and your fund {n_(b)}%.")
        if r["wide"]:
            S.append("This compares a transport fund with the whole market, so most of the gap is the sector and not the choice of shares.")
        a, b = r["ret"].get("10"), r["bret"].get("10")
        if not r["wide"] and a and b:
            S.append(f"The fund's own fact sheet covers longer: over ten years {n_(a, 1)}% a year against {n_(b, 1)}% for the benchmark, dividends included.")
    return S


def page(con, key):
    def build():
        if not FILE.exists():
            return {"found": False, "why": "The checks have not been run yet."}
        d, rows = json.loads(FILE.read_text(encoding="utf-8")), []
        for i in ("monday", "monday_transport", "nasdaq"):
            rows.append({**d[i], "id": i, "kind": "idea", "what": "day"})
        rows += [{**r, "id": i, "kind": "rule", "what": "month"} for i, r in d["rules"].items()]
        for r in rows:
            r["name"], r["sub"] = NAMES[r["id"]]
        rows = [x for x in rows if x["kind"] == "rule"] + [x for x in rows if x["kind"] == "idea"] + funds(con, key)
        for r in rows:
            r["tone"], r["say"] = verdict(r, r["what"])
            r["tell"] = tell(r)
        w = con.execute("SELECT count(*), sum(n20 IS NOT NULL) FROM (SELECT vs_index_20d_bp n20 FROM paper_long UNION ALL SELECT vs_index_20d_bp FROM shadow_avoid)").fetchone() if has(con) else (None, None)
        return {"found": True, "made": T.day(d["made"][:10]), "checks": CHECKS, "limits": d["limits"], "rows": rows, "tests": d["tests"], "claim": d["claim"], "paper": list(w), "passed": sum(all(r["pass"]) for r in rows), "rules": sum(r["kind"] == "rule" for r in rows),
                "src": [["Nifty 50 and transport index, open and close of every session", "NSE daily index files", "https://www.nseindia.com/all-reports", "filed"], ["Nasdaq 100 fund QQQ, open and close", "Yahoo Finance, unchecked", "https://finance.yahoo.com/quote/QQQ/history", "outside"], ["Month-end value of a unit, direct plans", "AMFI", "https://www.amfiindia.com/net-asset-value/nav-history", "filed"],
                        ["Past trades of the model's rules", "Our own record: results filed with the NSE, NSE closes, costs, slippage and 20% tax taken off", None, "ours"], ["The five limits", "Our own sums, written down before the first run as tests 61, 62 and 63", None, "ours"]]}
    return B.mem(("edge", OWN, N.mark(FILE) if FILE.exists() else 0, key, T.now().date().isoformat()), build)


def has(con):
    c = {r[1] for r in con.execute("PRAGMA table_info(paper_long)")} & {r[1] for r in con.execute("PRAGMA table_info(shadow_avoid)")}
    return "vs_index_20d_bp" in c


def _selftest(con=None):
    import sqlite3
    import reading as X
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    d = page(con, X.HOME)
    assert d["found"] and len(d["rows"]) >= 7 and all(len(r["pass"]) == 5 and r["say"] and r["tell"] for r in d["rows"])
    assert d["passed"] == 0 or all(all(r["pass"]) for r in d["rows"] if r["tone"] == "good")
    me = next(r for r in d["rows"] if r["id"] == "own-" + X.HOME)
    assert me["n"] >= 20 and abs(sum(v for _, v in me["line"]) / me["n"] - me["mean"]) < .01
    print("edge selftest ok:", [(r["name"][:44], r["n"], r["mean"], r["t"], r["luck"], sum(r["pass"]), r["need"]) for r in d["rows"]])


if __name__ == "__main__":
    _selftest()
