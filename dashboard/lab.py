"""Chart lab: the reader picks what the chart shows, and sees every time it happened in this category and what followed.

  page(con, key, a, b)   a = the condition, b = what else was true (optional)
Counts only past days on which the close was known; the clock starts at the next close. Against the Nifty 500, dividends in, before tax. A record of what happened, never a tested rule:
no verdict on luck or significance is given, because these signals were never declared in test_registry before their history was seen. A later test must be declared first and may count only days after its declaration.
"""
import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np

import boat as B
import front as F
import notes as N
import proof as X
import rivals as R
import tech
import today as T
import why as W

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ohlc                                                                    # noqa: E402

OWN = N.mark(Path(__file__))
AHEAD = (5, 20, 60)
GAP = 20                                                                       # the same share is not counted again for this many sessions
IF = {
    "vol5": ("it traded more than five times its usual volume", "Volume above 5 times usual", "Volume"),
    "vol3": ("it traded more than three times its usual volume", "Volume above 3 times usual", "Volume"),
    "volup": ("it rose 3% or more on three times its usual volume", "Up 3% on 3 times usual volume", "Volume"),
    "voldn": ("it fell 3% or more on three times its usual volume", "Down 3% on 3 times usual volume", "Volume"),
    "dry": ("its volume over ten sessions fell under half the usual", "Ten sessions at under half usual volume", "Volume"),
    "up7": ("it rose 7% or more in one session", "Up 7% in a session", "Price"),
    "dn7": ("it fell 7% or more in one session", "Down 7% in a session", "Price"),
    "high": ("it closed at its highest price of a year for the first time in three months", "New one-year high", "Price"),
    "low": ("it closed at its lowest price of a year for the first time in three months", "New one-year low", "Price"),
    "fall30": ("it had fallen 30% from its one-year high", "30% below its one-year high", "Price"),
    "over200": ("it closed back above its 200-day average after two months below", "Back above the 200-day average", "Averages"),
    "under200": ("it closed below its 200-day average after two months above", "Back below the 200-day average", "Averages"),
    "far": ("it stood 40% above its 200-day average", "40% above the 200-day average", "Averages"),
    "gold": ("its 50-day average crossed above its 200-day average", "50-day crosses above 200-day", "Averages"),
    "dead": ("its 50-day average crossed below its 200-day average", "50-day crosses below 200-day", "Averages"),
    "rsi75": ("its RSI went above 75", "RSI above 75", "Momentum"),
    "rsi25": ("its RSI went below 25", "RSI below 25", "Momentum"),
    "quiet": ("its price moved in the narrowest band of six months", "Narrowest range in six months", "Momentum"),
}
AND = {"": ("", "Nothing else"), "res": ("within three sessions of results", "Results in the last 3 sessions"), "nores": ("with no results in the three sessions before", "No results nearby"), "up": ("while its 200-day average was rising", "200-day average rising"),
       "down": ("while its 200-day average was falling", "200-day average falling"), "lead": ("after beating the Nifty 500 by 10 points over three months", "Ahead of the Nifty 500 by 10 points"), "lag": ("after trailing the Nifty 500 by 10 points over three months", "Behind the Nifty 500 by 10 points")}


def roll(x, n, fn):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = fn(np.lib.stride_tricks.sliding_window_view(x, n), axis=1)
    return out


def data(con, key):
    """One set of arrays a share: prices, volumes and the two things every rule needs, the usual volume and the lead over the market."""
    def build():
        ix = dict(con.execute("SELECT date, close FROM price_daily WHERE entity = 'NIFTY500' AND close > 0"))
        days = sorted(ix)
        at = {d: n for n, d in enumerate(days)}
        m = np.array([ix[d] for d in days])
        out = {}
        for i in F.universe(con, key):
            r = [x for x in ohlc.read(con, i) if x[0] in at and x[4]]
            if len(r) < 300:
                continue
            d, c = [x[0] for x in r], np.array([x[4] for x in r], float)
            v = np.array([x[5] or 0 for x in r], float)
            k = m[[at[x] for x in d]]
            res = {x[:10] for (x,) in con.execute("SELECT announced_at FROM news_item WHERE isin = ? AND source_type = 'exchange' AND (headline LIKE '%financial result%' OR event_type LIKE '%inancial result%')", (i,))}
            near = np.zeros(len(d), bool)
            for x in res:
                j = np.searchsorted(d, x)
                near[j:j + 4] = True
            u = np.full(len(v), np.nan)
            u[60:] = roll(v, 60, np.median)[59:-1]
            s200, s50 = tech.sma(c, 200), tech.sma(c, 50)
            out[i] = {"d": d, "near": near, **{n: np.asarray(x, np.float32) for n, x in (("c", c), ("v", v), ("u", u), ("s200", s200), ("s50", s50), ("rsi", tech.rsi(c)), ("k", k))}}      # kept small: these arrays stay on disk with the other figures
        return out
    return B.mem(("lab", OWN, key, T.now().date().isoformat()), build)


def rule(s, a):
    c, v, u = s["c"], s["v"], s["u"]
    p = np.r_[np.nan, 100 * (c[1:] / c[:-1] - 1)]
    busy = np.divide(v, u, out=np.full(len(v), np.nan), where=u > 0)
    fresh = lambda x, n: x & ~np.r_[False, np.array([x[max(0, j - n):j].any() for j in range(1, len(x))])]
    hi, lo = np.r_[[np.nan], roll(c, 250, np.max)[:-1]], np.r_[[np.nan], roll(c, 250, np.min)[:-1]]
    side = c > s["s200"]
    ok = ~np.isnan(s["s200"])
    held = lambda y: np.array([j >= 40 and ok[j - 40] and (side[j - 40:j] == y).all() for j in range(len(c))])
    x50 = s["s50"] > s["s200"]
    with np.errstate(invalid="ignore"):
        return {"vol5": lambda: busy > 5, "vol3": lambda: busy > 3, "volup": lambda: (busy > 3) & (p >= 3), "voldn": lambda: (busy > 3) & (p <= -3), "dry": lambda: fresh(roll(np.nan_to_num(v), 10, np.mean) < .5 * u, 60), "up7": lambda: p >= 7, "dn7": lambda: p <= -7,
                "high": lambda: fresh(c > hi, 60), "low": lambda: fresh(c < lo, 60), "fall30": lambda: fresh(c < .7 * roll(c, 250, np.max), 60), "over200": lambda: side & held(False), "under200": lambda: ~side & ok & held(True), "far": lambda: fresh(c > 1.4 * s["s200"], 60),
                "gold": lambda: ok & x50 & np.r_[False, ~x50[:-1]] & np.r_[False, ok[:-1]], "dead": lambda: ok & ~x50 & np.r_[False, x50[:-1]] & np.r_[False, ok[:-1]], "rsi75": lambda: fresh(s["rsi"] > 75, 20), "rsi25": lambda: fresh(s["rsi"] < 25, 20),
                "quiet": lambda: fresh((q := roll(c, 20, np.std) / roll(c, 20, np.mean)) <= np.r_[[np.nan], roll(np.nan_to_num(q, nan=9), 126, np.min)[:-1]], 60)}[a]()


def also(s, b):
    if not b:
        return np.ones(len(s["c"]), bool)
    if b in ("res", "nores"):
        return s["near"] if b == "res" else ~s["near"]
    up = s["s200"] > np.r_[np.full(20, np.nan), s["s200"][:-20]]
    if b in ("up", "down"):
        return up & ~np.isnan(s["s200"]) if b == "up" else ~up & ~np.isnan(np.r_[np.full(20, np.nan), s["s200"][:-20]])
    g = np.r_[np.full(60, np.nan), 100 * (s["c"][60:] / s["c"][:-60] - s["k"][60:] / s["k"][:-60])]
    with np.errstate(invalid="ignore"):
        return g >= 10 if b == "lead" else g <= -10


def gap(s, j, n):
    """Points against the market over n sessions, from the close after day j."""
    a, z = j + 1, j + 1 + n
    return None if z >= len(s["c"]) else 100 * float(s["c"][z] / s["c"][a] - s["k"][z] / s["k"][a])


def usual(con, key):
    """The same sum for an ordinary day: every fifth session of every share."""
    return B.mem(("labusual", OWN, key, T.now().date().isoformat()), lambda: {n: (float(np.mean(v)), float(np.median(v)), 100 * float(np.mean(np.array(v) > 0))) for n in AHEAD if (v := [x for s in data(con, key).values() for j in range(200, len(s["c"]), 5) if (x := gap(s, j, n)) is not None])})


def band(rows, n):
    """95% band of the average, counting each calendar month once: shares that trigger together are one event, not many."""
    by = {}
    for t, x in rows:
        by.setdefault(t[:7], []).append(x)
    m = [np.mean(v) for v in by.values()]
    w = np.array([len(v) for v in by.values()], float)
    a = float(np.average(m, weights=w))
    if len(m) < 6:
        return a, None, len(m)
    e = math.sqrt(float(np.sum((w * (np.array(m) - a)) ** 2)) / w.sum() ** 2 * len(m) / (len(m) - 1))
    return a, 1.96 * e, len(m)


def page(con, key, a="volup", b=""):
    if a not in IF or b not in AND:
        return {"found": False}
    return B.mem(("labpage", OWN, key, a, b, T.now().date().isoformat()), lambda: _page(con, key, a, b))


def _page(con, key, a, b):
    D, U = data(con, key), usual(con, key)
    nm = lambda i: N.person(i, con) or F.universe(con, key)[i][1]
    hits, now, path = [], [], []
    for i, s in D.items():
        on = np.flatnonzero(rule(s, a) & also(s, b))
        last = -999
        for j in on:
            if j - last < GAP or j < 200:
                continue
            last = j
            hits.append((s["d"][j], i, j))
            if j >= len(s["c"]) - 5:
                now.append([nm(i), i, T.day(s["d"][j])])
            if j >= 21 and j + 61 < len(s["c"]):
                path.append([100 * float(s["c"][j + t] / s["c"][j + 1] - s["k"][j + t] / s["k"][j + 1]) for t in range(-20, 62)])
    hits.sort(reverse=True)
    out, cost = {}, X.FEES
    for n in AHEAD:
        g = [(t, x) for t, i, j in hits if (x := gap(D[i], j, n)) is not None]
        if len(g) < 8:
            continue
        m, e, mo = band(g, n)
        xs = [x for _, x in g]
        mid = sorted(t for t, _ in g)[len(g) // 2]
        h1, h2 = [x for t, x in g if t < mid], [x for t, x in g if t >= mid]
        out[n] = {"n": len(g), "months": mo, "mean": round(m, 1), "e": e and round(e, 1), "mid": round(float(np.median(xs)), 1), "won": round(100 * np.mean(np.array(xs) > 0)), "u": round(U[n][0], 1), "umid": round(U[n][1], 1), "uwon": round(U[n][2]),
                  "half": [[f"Up to {T.month(mid[:7])}", len(h1), round(float(np.mean(h1)), 1)], [f"{T.month(mid[:7])} on", len(h2), round(float(np.mean(h2)), 1)]] if h1 and h2 else None, "worst": round(min(xs), 1), "best": round(max(xs), 1),
                  "x": [round(x, 1) for x in xs][:900]}
    cases = []
    for t, i, j in hits[:24]:
        s = D[i]
        f = W.filings(con, i, s["d"][j - 1] + "T15:30", t + "T23:59")
        cases.append({"isin": i, "name": nm(i), "on": T.day(t), "day": round(100 * float(s["c"][j] / s["c"][j - 1] - 1), 1), "x": None if not s["u"][j] > 0 else round(float(s["v"][j] / s["u"][j]), 1), "after": [None if (g := gap(s, j, n)) is None else round(g, 1) for n in AHEAD], "filed": f[0] if f else None})
    k = out.get(20)
    first = T.month(min(s["d"][200] for s in D.values() if len(s["d"]) > 200)[:7])
    if not k:
        say = f"This has happened {len(hits)} times to the companies in your category since {first}. That is too few to say anything about what follows."
    else:
        d, hv = k["mean"] - k["u"], k["half"]
        say = (f"Since {first} this has happened {k['n']} times with a month of prices after it. Over the next 20 sessions those shares did {k['mean']:+.1f} points against the Nifty 500 on average. On an ordinary day the same shares did {k['u']:+.1f}, so the difference is {abs(d):.1f} points"
               + (f", give or take {k['e']:.1f}." if k["e"] else ".")
               + ((f" In the first half of the period the average was {hv[0][2]:+.1f} and in the second {hv[1][2]:+.1f}" + (": both on the same side of an ordinary day." if (hv[0][2] - k["u"]) * (hv[1][2] - k["u"]) > 0 else ": the two halves disagree, so there is no steady pattern here.")) if hv else "")
               + (" The difference would not cover the cost of a trade." if abs(d) < cost + .1 else ""))
    return {"found": True, "a": a, "b": b, "if": IF[a][0] + (" " + AND[b][0] if b else ""), "say": say, "n": len(hits), "shares": len({i for _, i, _ in hits}), "of": len(D), "h": out, "path": [[round(x, 2) for x in np.mean(path, axis=0)], len(path)] if len(path) >= 8 else None, "now": now, "cases": cases, "cost": cost,
            "menu": [[k_, v[1], v[2]] for k_, v in IF.items()], "with": [[k_, v[1]] for k_, v in AND.items()],
            "src": [["Prices and volumes since January 2019", "NSE daily price files, adjusted for splits and bonuses", "https://www.nseindia.com/all-reports", "filed"], ["Dates of results", "company filings to the NSE", "https://www.nseindia.com/companies-listing/corporate-filings-announcements", "filed"], ["Counting", "Our own sums, before tax. Today's list of companies, so ones that left the market are missing", None, "ours"]]}


def _selftest(con=None):
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    n = 400
    s = {"d": [f"{x:04d}" for x in range(n)], "c": np.r_[np.full(300, 100.0), np.full(100, 110.0)], "k": np.full(n, 50.0), "v": np.r_[np.full(300, 10.0), [60.0], np.full(99, 10.0)], "u": np.full(n, 10.0), "near": np.zeros(n, bool), "rsi": np.full(n, 50.0), "s200": np.full(n, 100.0), "s50": np.full(n, 90.0)}
    assert list(np.flatnonzero(rule(s, "volup"))) == [300] and list(np.flatnonzero(rule(s, "up7"))) == [300] and not rule(s, "dn7").any()
    assert abs(gap(s, 298, 5) - 10) < 1e-9 and gap(s, 300, 5) == 0 and gap(s, 398, 5) is None        # the clock starts at the close after the signal, so the jump itself is not earned
    assert not page(c, X.RD.HOME, "x")["found"]


if __name__ == "__main__":
    import time
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    t = time.time(); D_ = data(c, X.RD.HOME); print("arrays", len(D_), round(time.time() - t, 1), "s")
    usual(c, X.RD.HOME); print("usual", round(time.time() - t, 1), "s")
    for a in IF:
        p = page(c, X.RD.HOME, a)
        k = p["h"].get(20) or {}
        print(a, p["n"], {x: k.get(x) for x in ("n", "months", "mean", "e", "u", "won", "half")}, "now", [x[0] for x in p["now"]][:4])
    p = page(c, X.RD.HOME, "volup", "res"); print(p["say"], json.dumps(p["cases"][:2], ensure_ascii=False)); print(len(json.dumps(p)), round(time.time() - t, 1), "s")
    _selftest(c); print("lab self-test passed")
