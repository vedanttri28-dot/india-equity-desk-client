"""Trades worth looking at for one fund: what the background methods found once they had all voted, argued and been overruled.

  page(con, key)   up to five shares to buy or add to, five to trim or sell, and switches that pair one with the other

The votes are the ones scripts/council.py wrote down after the last close of the week, for every Nifty 500 company. This page takes the shares the fund may own, keeps those the votes lean clearly towards or away from,
lets the committee argue each one out with today's figures, and drops what fails. Only what survives is shown, with its reasons, its limits and what would prove it wrong. The dropped ones are named with the reason.
Research, never an order. The amount beside a trade is the point where trading it gets expensive, not advice on how much to trade.
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import committee as C
import front as F
import mandate
import model as M
import notes as N
import ohlc
import proof as P
import quant
import reading as X
import rivals as R
import shortlist
import today as T
from core.sessions import add_sessions

OWN = N.mark(Path(__file__))
LEAN, WEAK, KNOWN, MOST, LOOK, HELD, SESS, SLOW = .34, .15, 3, 5, 9, .25, 20, 30       # a sale needs a smaller lean: it has to pay for a purchase, and the committee still decides
SLOWER = "1% of the fund would take {} sessions to buy at a tenth of its usual trading"
FILE = ROOT / "data/processed/learner.json"
SAYS = {"rank": ("ranks in the top fifth of the Nifty 500", "ranks in the bottom fifth of the Nifty 500"), "proof": ("more filed figures speak for it than against it", "more filed figures speak against it than for it"), "read": ("our daily reading says buy", "our daily reading says sell"),
        "funds": ("more mutual funds bought it than sold it over three months", "more mutual funds sold it than bought it over three months"), "books": (None, "four or more questions are open on its accounts"), "list": ("it is on the model's list of shares it likes", "it is on the model's list to avoid")}
r1, r2 = (lambda x: None if x is None or x != x else round(float(x), 1)), (lambda x: None if x is None or x != x else round(float(x), 2))


def has(con, t):
    return con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (t,)).fetchone() is not None


def mark(con):
    return tuple(con.execute("SELECT max(made_at), max(scored_at), count(*) FROM council_week").fetchone()) if has(con, "council_week") else ()


def path(con, i, days):
    """Daily closes of one share on the given sessions, None before it was listed."""
    from factor_returns import without_demergers
    import pandas as pd
    c = {x[0]: x[4] for x in ohlc.read(con, i, days[0]) if x[4]}
    s = without_demergers(con, pd.DataFrame({i: c}).reindex(days))[i].ffill(limit=5)
    return [r2(v) for v in s]


AGAIN = {1: ["The next quarterly results, if sales grow more slowly than the field or the margin is below the year before's."], -1: ["The next quarterly results, if sales keep up with the field again and the margin is above the year before's."]}


def amounts(con, i, w, size):
    """Where trading gets expensive, and how long the fund's own holding takes to sell."""
    z = P.size(con, i)
    if not z:
        return None
    b = next(r for r in z["rows"] if r["cost"] == .5)
    own = size * w / 100 if size and w else 0
    return {"cost": z["c0"], "cr": b["cr"], "sh": b["sh"], "adv": z["adv"], "month": z["month"], "own": r1(own) or None, "days": max(1, round(own / (.1 * z["adv"]))) if own else None}


def pair(q, a, b):
    """Two shares side by side over the last three years: how alike they move, and which one held up in the benchmark's falling months."""
    if a not in q["x"] or b not in q["x"]:
        return None
    x, y, m = q["C"][a], q["C"][b], q["m"]
    k = ~np.isnan(x) & ~np.isnan(y) & ~np.isnan(m)
    if k.sum() < 260:
        return None
    x, y, m = x[k], y[k], m[k]
    c = float(np.corrcoef(np.diff(np.log(x)), np.diff(np.log(y)))[0, 1])
    s = slice(None, None, -21)
    rx, ry, rm = (np.diff(v[s][::-1]) / v[s][::-1][:-1] for v in (x, y, m))
    f = rm < 0
    g = lambda n: 100 * ((y[-1] / y[-1 - n]) - (x[-1] / x[-1 - n])) if len(x) > n else None
    return {"c": r2(c), "falls": int(f.sum()), "held": r1(100 * float((ry[f] - rx[f]).mean())) if f.sum() >= 5 else None, "y1": r1(g(250)), "m3": r1(g(63))}


def spread(L):
    """Reasons from different desks first, so that one good quarter is not told three times."""
    seen, first, rest = set(), [], []
    for x in L:
        (rest if x["d"] in seen else first).append(x)
        seen.add(x["d"])
    return first + [x for x in rest if not (x["d"] == "business" and x["at"] == "why")]


def one(con, key, i, side, row, V, q, size):
    """One candidate argued out: the card, or the reason it was dropped."""
    m = C.member(con, key, i)
    if not m:
        return None, "we do not hold enough accounts and prices to argue it out"
    r = X.every(con).get(i) or {}
    if side > 0:
        if (M.views(con).get(i) or {}).get("view") == "avoid":
            return None, "it is on the model's list to avoid"
        if r.get("case") == "sell":
            return None, "today's reading says sell"
        if m["case"] == "against":
            return None, "the case against it is stronger today"
        if len(m["stop"]) >= 2:
            return None, "it is too rough just now: " + m["stop"][0][0].lower() + m["stop"][0][1:].rstrip(".")
        a = amounts(con, i, 0, size)
        if a and size and (n := size / 100 / (.1 * a["adv"])) > SLOW:
            return None, SLOWER.format(round(n))
        ok, why = mandate.may(con, key, i)
        if ok not in ("core", "side"):
            return None, why.rstrip(".")[0].lower() + why.rstrip(".")[1:]
    else:
        if r.get("case") == "buy":
            return None, "today's reading says buy"
        if m["case"] in ("for", "wait"):
            return None, "the case for it is stronger today"
    mine, other = (m["bull"], m["bear"]) if side > 0 else (m["bear"], m["bull"])
    if len(mine) < 2:
        return None, "there are too few reasons to show"
    w, b = row[3], row[2]
    act = ("add" if w >= .05 else "buy") if side > 0 else ("sell" if m["case"] == "against" and V["score"] <= -.6 else "trim")
    k = 0 if side > 0 else 1
    brief = lambda L, n: [{**x, "t": x["t"].split("? ", 1)[-1]} for x in spread(L)[:n]]
    return {"isin": i, "name": m["name"], "seg": m["seg"] or row[1], "act": act, "w": w, "b": b, "score": V["score"], "yes": [SAYS[v][k] for v, x in V["votes"].items() if x == side and SAYS[v][k]], "no": [SAYS[v][1 - k] for v, x in V["votes"].items() if x == -side and SAYS[v][1 - k]],
            "why": brief(mine, 4), "but": brief(other, 3), "stop": m["stop"][:2], "wrong": m["change"][:2] or AGAIN[side], "amount": amounts(con, i, w, size), "price": r.get("price"), "next": r.get("next")}, None


def choose(sells, buys, q):
    """Pair what should shrink with what should grow when the two move alike: the market part of the bet cancels out and only the choice between two companies is left."""
    out, free = [], list(buys)
    for s in sells:
        got = [(pair(q, s["isin"], b["isin"]), b) for b in free]
        got = [(p, b) for p, b in got if p and p["c"] >= (.25 if s["seg"] == b["seg"] else .35)]
        if got:
            p, b = max(got, key=lambda x: (x[1]["seg"] == s["seg"], x[0]["c"]))
            free.remove(b)
            out.append({"act": "switch", "isin": s["isin"], "into": b["isin"], "score": round(b["score"] - s["score"], 3), "out": s, "in": b, "pair": p})
        else:
            out.append(s)
    return [t for t in out if t["act"] == "switch"], [t for t in out if t["act"] != "switch"], free


def record(con, key):
    """Earlier trades of this page and what became of them: from the next close after they were written down to today, or to the 20th session."""
    if not has(con, "trade_idea"):
        return {"rows": [], "first": None, "due": None}
    L = con.execute("SELECT on_date, act, isin, into_isin FROM trade_idea WHERE fund = ? ORDER BY on_date DESC, act, isin", (key,)).fetchall()
    ix = dict(con.execute("SELECT date, close FROM price_daily WHERE entity = 'NIFTY500' AND date >= ? AND close > 0", (min((x[0] for x in L), default="9"),)))
    days, rows = sorted(ix), []
    for on, act, i, j in L:
        d = [x for x in days if x > on][:SESS + 1]
        if len(d) < 2:
            continue
        ch = lambda s: (lambda p: 100 * (p[-1] / p[0] - 1) if p[0] and p[-1] else None)(path(con, s, d))
        a, b, m = ch(i), ch(j) if j else None, 100 * (ix[d[-1]] / ix[d[0]] - 1)
        g = None if a is None or (j and b is None) else b - a if j else a - m if act in ("buy", "add") else m - a
        rows.append({"on": T.day(on), "act": act, "isin": i, "name": N.person(i, con) or i, "into": j, "to": (N.person(j, con) or j) if j else None, "gain": r1(g), "n": len(d) - 1, "over": len(d) == SESS + 1})
    first = min((x[0] for x in L), default=None)
    return {"rows": rows[:60], "first": first and T.day(first), "due": first and T.day(add_sessions(first, SESS + 1).__str__())}


def skill(con):
    """How good the learning ranking has been, in round numbers: ten groups from best to worst ranked, and what each did beside the index after costs."""
    if not FILE.exists():
        return None
    d = json.loads(FILE.read_text(encoding="utf-8"))
    ic = [x[1] for x in d["ic"]]
    s = np.cumsum([0, *ic])
    live = con.execute("SELECT count(*), sum(scored_at IS NOT NULL) FROM learner_week").fetchone() if has(con, "learner_week") else (0, 0)
    tr = json.loads(con.execute("SELECT trust FROM council_week ORDER BY on_date DESC LIMIT 1").fetchone()[0]) if has(con, "council_week") and mark(con)[2] else {}
    return {"bands": d["bands"], "rounds": d["rounds"], "from": T.day(d["from"]), "to": T.day(d["to"]), "path": d["path"], "line": [[d["ic"][n][0], round(float((s[n + 1] - s[max(0, n - 51)]) / min(n + 1, 52)), 4)] for n in range(25, len(ic), 4)],
            "live": live[0], "marked": live[1] or 0, "trust": tr, "learnt": con.execute("SELECT closed FROM learner_week ORDER BY on_date DESC LIMIT 1").fetchone()[0] if live[0] else 0}


def page(con, key):
    if key not in B.base(con)["schemes"]:
        return {"found": False, "why": "Choose a fund first."}
    if not mark(con) or not mark(con)[2]:
        return {"found": False, "why": "The methods have not voted yet. They do so after the last close of each week."}
    d = B.mem(("trades", OWN, C.OWN, P.OWN, quant.OWN, M.mark(con), mark(con), key, F.last_day(con)), lambda: _page(con, key))
    return {**d, "record": record(con, key)} if d["found"] else d


def _page(con, key):
    on, made = con.execute("SELECT on_date, made_at FROM council_week ORDER BY on_date DESC LIMIT 1").fetchone()
    V = {i: {"votes": json.loads(v), "score": s, "known": k} for i, v, s, k in con.execute("SELECT isin, votes, score, known FROM council_vote WHERE on_date = ?", (on,))}
    U, v = F.universe(con, key), R.versus(con, key)
    q = quant.book(con, key)
    if not q["found"]:
        return {"found": False, "why": q["why"]}
    size, S = v["funds"][0]["size"] or 0, {i: V[i] for i in U if i in V and V[i]["known"] >= KNOWN}
    up = sorted((i for i in S if S[i]["score"] >= LEAN), key=lambda i: (-S[i]["score"], -U[i][2], i))
    dn = sorted((i for i in S if S[i]["score"] <= -WEAK and U[i][3] >= HELD), key=lambda i: (S[i]["score"], -U[i][3], i))
    keep, drop = {1: [], -1: []}, []
    for side, L in ((1, up), (-1, dn)):
        for i in L[:LOOK]:
            if len(keep[side]) >= MOST:
                break
            t, why = one(con, key, i, side, U[i], S[i], q, size)
            keep[side].append(t) if t else drop.append([i, U[i][0], side, why])
    sw, sells, buys = choose(keep[-1], keep[1], q)
    trades = sw + buys + sells
    ds = [d for d, in con.execute("SELECT date FROM price_daily WHERE entity = 'NIFTY500' AND close > 0 ORDER BY date DESC LIMIT 253")][::-1]
    ix = dict(con.execute("SELECT date, close FROM price_daily WHERE entity = 'NIFTY500' AND date >= ?", (ds[0],)))
    who = {t["isin"] for t in trades} | {t["into"] for t in trades if t.get("into")}
    sl = shortlist.page(con, key)
    out = {"found": True, "key": key, "on": T.day(on), "made": T.day(made[:10]), "month": T.month(v["months"][-1]), "fund": v["funds"][0]["name"], "bench": v["bench"]["name"], "looked": len(S), "of": len(U), "leaned": len(up) + len(dn),
           "trades": trades, "dropped": drop, "days": ds, "index": [r2(ix.get(d)) for d in ds], "px": {i: path(con, i, ds) for i in who}, "skill": skill(con),
           "list": [{"isin": r["isin"], "name": r["name"], "side": r["side"], "st": r["st"], "gap": r["gap"], "since": r["since"], "mine": U.get(r["isin"], [0, 0, 0, 0])[3]} for r in sl.get("rows") or []],
           "src": [["Every reason", "Opens on the company's own page, with the filing, call or price behind it", None, "filed"], ["Weights", f"The fund's own portfolio file for {T.month(v['months'][-1])}", None, "filed"], ["Trading cost", "NSE Clearing's measured cost of an order, plus a rule for larger ones", "https://www.nseclearing.in/", "filed"],
                   ["Which trades are shown", "Our own fixed rules. Research, not an order, and not yet proven as a way to beat the market", None, "ours"]]}
    T.assert_plain(out, skip=("isin", "into", "key", "act", "side", "st", "px", "days", "trust", "at", "d", "url"))
    return out


def _selftest(con=None):
    import sqlite3
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    mk = lambda i, seg, s: {"isin": i, "seg": seg, "score": s, "act": "x"}
    n = 600
    z = np.random.default_rng(1).normal(0, .01, (3, n))
    base = np.cumsum(z[0])
    q = {"x": {"A": 1, "B": 1, "D": 1}, "m": np.exp(base), "C": {"A": np.exp(base + np.cumsum(z[1]) / 2), "B": np.exp(base + np.cumsum(z[2]) / 2), "D": np.exp(np.cumsum(z[2]))}}
    sw, s, b = choose([mk("A", "x", -.5)], [mk("D", "x", .9), mk("B", "y", .6)], q)
    assert len(sw) == 1 and sw[0]["into"] == "B" and not s and [t["isin"] for t in b] == ["D"], (sw, s, b)          # B moves with A, D does not
    d = page(con, X.HOME)
    if d["found"]:
        assert len(d["trades"]) <= 2 * MOST and d["looked"] <= d["of"]
        for t in d["trades"]:
            for c in [t["out"], t["in"]] if t["act"] == "switch" else [t]:
                assert len(c["why"]) >= 2 and c["name"] and all(x["t"] and x["at"] for x in c["why"])
                assert c["act"] in ("buy", "add") or c["w"] >= HELD
        print("trades selftest ok:", [(t["act"], (t.get("out") or t)["name"], t["in"]["name"] if t["act"] == "switch" else "", t["score"]) for t in d["trades"]], len(d["dropped"]), "dropped")
    else:
        print("trades selftest ok, nothing voted on yet:", d["why"])


if __name__ == "__main__":
    _selftest()
