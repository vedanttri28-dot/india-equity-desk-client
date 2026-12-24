"""The hedge model: for every fund, what would have cut its swings, measured against its own benchmark.

  python scripts/hedge_model.py declare         store the declaration (test_registry), once, before the first scored day
  python scripts/hedge_model.py daily [date]    measure every scheme with a portfolio, store one row a scheme, score rows whose 20 sessions have passed
  python scripts/hedge_model.py selftest

Two different questions, never mixed:
  the market part     how far a short position in an index future would have damped the fund's own daily moves
  the active part     how far it would have damped the gap between the fund and its benchmark, which is what a manager is paid on
Each hedge weight is fitted on 120 sessions and judged on the next 20, rolled through the last year ('next-20' figures). The published portfolio is held
fixed, so this describes today's book, not what the manager did. Index closes stand in for futures prices; the gap between them, roll costs
and margin are not measured. Descriptive: nothing here is an order, a size or a forecast, and no other part of the engine reads it.
"""
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "dashboard"), str(ROOT / "scripts")]
DB = ROOT / "data" / "research.db"
FIT, NEXT, YEAR = 120, 20, 250
# index futures listed on NSE (lot file of 20 Dec 2026) -> the index whose daily close we hold
FUTURES = {"Nifty 50": "Nifty 50", "Nifty Bank": "Nifty Bank", "Nifty Financial Services": "Nifty Financial Services", "Nifty Midcap Select": "Nifty Midcap Select", "Nifty Next 50": "Nifty Next 50", "Nifty India FPI 150": "Nifty India FPI 150"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_hedge (as_of TEXT NOT NULL, key TEXT NOT NULL, period TEXT NOT NULL, beta REAL, te REAL, vol REAL, fut TEXT, fut_w REAL, fut_r2 REAL, fut_cut REAL, act_fut TEXT, act_w REAL, act_r2 REAL, act_cut REAL,
  sessions INTEGER NOT NULL, computed_at TEXT NOT NULL, verification TEXT NOT NULL, PRIMARY KEY (as_of, key));
CREATE TABLE IF NOT EXISTS fund_hedge_score (as_of TEXT NOT NULL, key TEXT NOT NULL, scored_to TEXT NOT NULL, sessions INTEGER NOT NULL, fut_cut REAL, act_cut REAL, computed_at TEXT NOT NULL, PRIMARY KEY (as_of, key));
"""
NAME = "fund_hedge_effectiveness_v1"
DECL = {"name": NAME, "kind": "descriptive, forward only; not a trading rule and not a candidate", "question": "does a hedge weight fixed on day D damp a fund's daily moves (and its gap to its own benchmark) over the next 20 sessions as much as the fitted year said it would",
        "population": "every active equity or hybrid scheme with a readable portfolio on day D", "weights": f"one index future at a time from {list(FUTURES)}; the one with the highest R2 over the last {FIT} sessions is stored on day D, its weight is the regression slope",
        "outcome": "1 - sd(hedged daily return) / sd(unhedged) over the 20 sessions after D, portfolio held fixed", "summary": "median and quartiles across schemes per start day; start days at least 20 sessions apart count as independent, schemes do not (they own the same shares)",
        "read_at": "3 start days at least 20 sessions apart", "costs": "not a return claim, so none is netted; futures basis, roll cost and margin are unmeasured and stated", "multiple_testing": "no hypothesis is accepted or rejected, so no p-value is reported"}


def ols(y, X):
    """Slope and R2 of y on each column of X, one at a time."""
    y, X = y - y.mean(), X - X.mean(0)
    v = (X * X).sum(0)
    b = (X * y[:, None]).sum(0) / v
    return b, np.where(y.var() > 0, b * b * v / (y @ y), 0)


def cut(y, h):
    """Share of the daily swing a hedge removes: 0.3 means the swings are 30% smaller, below 0 means it made them larger."""
    s = y.std()
    return float(1 - (y - h).std() / s) if s > 0 else 0.0


def walk(y, X):
    """Fit on 120 sessions, judge on the next 20, roll on. The choice of index is made on the fitted part only."""
    hed, raw = [], []
    for a in range(0, len(y) - FIT - 5, NEXT):
        b, r2 = ols(y[a:a + FIT], X[a:a + FIT])
        j = int(np.argmax(r2))
        z = slice(a + FIT, min(a + FIT + NEXT, len(y)))
        raw.append(y[z]); hed.append(b[j] * X[z, j])
    return cut(np.concatenate(raw), np.concatenate(hed)) if raw else None


def read(y, X):
    """Every index future against one return series: weight, fit, and what it did out of sample when held to that one index."""
    b, r2 = ols(y[-FIT:], X[-FIT:])
    out = []
    for j in range(X.shape[1]):
        out.append({"w": float(b[j]), "r2": float(r2[j]), "cut": walk(y, X[:, [j]])})
    return out, walk(y, X)


def index_returns(con, days):
    """Daily returns of the futures' indices on these session dates (columns in FUTURES order)."""
    cols = []
    for n in FUTURES.values():
        s = dict(con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND date >= ?", (n, days[0])))
        cols.append([s.get(d) for d in days])
    a = np.array(cols, dtype=float).T
    for r in range(1, len(a)):                                                 # a missing close carries the last one: a zero move, not a gap
        a[r] = np.where(np.isnan(a[r]), a[r - 1], a[r])
    return a[1:] / a[:-1] - 1


def series(con, u, px=None):
    """(session dates, fund returns, benchmark returns) over the last year at today's weights, on the shares we have prices for."""
    import pm
    px = pm.daily(con) if px is None else px
    px = px.iloc[-(YEAR + 1):]
    def one(w):
        ids = [i for i in w if i in px.columns and px[i].notna().sum() >= FIT]
        a = np.array([w[i] for i in ids])
        if a.sum() < 60:
            return None
        return px[ids].pct_change(fill_method=None).iloc[1:].fillna(0).to_numpy() @ (a / a.sum())
    return list(px.index), one(u["w"]), one(u["b"]) if u["b"] else None


def units(con):
    import boat as B
    import pm
    B.fresh(con)
    b = B.base(con)["schemes"]
    for k, s in b.items():
        if s["live"] and not s["passive"] and s["kind"] in ("Equity", "Hybrid"):
            u = pm.unit(con, k)
            if u and u["b"]:
                yield k, u


def daily(con_ro, con, asof=None):
    import pm
    px = pm.daily(con_ro)
    asof = asof or px.index[-1]
    px = px[px.index <= asof]
    asof = px.index[-1]
    days = list(px.index[-(YEAR + 1):])
    X, now, rows = index_returns(con_ro, days), datetime.now().astimezone().isoformat(timespec="seconds"), []
    names = list(FUTURES)
    for k, u in units(con_ro):
        _, y, z = series(con_ro, u, px)
        if y is None or z is None:
            continue
        b, r2 = ols(y[-FIT:], X[-FIT:]); j = int(np.argmax(r2))
        g = y - z
        c, q = ols(g[-FIT:], X[-FIT:]); m = int(np.argmax(q))
        beta = float(np.cov(y, z)[0, 1] / z.var(ddof=1))
        rows.append((asof, k, u["month"], round(beta, 3), round(float(g.std() * 250 ** .5 * 100), 2), round(float(y.std() * 250 ** .5 * 100), 2), names[j], round(float(b[j]), 3), round(float(r2[j]), 3), round(walk(y, X), 3), names[m], round(float(c[m]), 3), round(float(q[m]), 3), round(walk(g, X), 3), len(y), now, "inferred"))
    with con:
        con.executescript(SCHEMA)
        con.executemany(f"INSERT OR IGNORE INTO fund_hedge VALUES ({','.join('?' * 17)})", rows)
    n = score(con_ro, con)
    print(f"{asof}: {len(rows)} funds measured, {n} earlier rows scored")
    return rows


def score(con_ro, con):
    """Rows whose next 20 sessions are complete, each scored once with the weight and the portfolio stored on its own day."""
    import pm
    px = pm.daily(con_ro)
    all_days, done = list(px.index), 0
    todo = {}
    for r in con.execute("SELECT h.as_of, h.key, h.period, h.fut, h.fut_w, h.act_fut, h.act_w FROM fund_hedge h LEFT JOIN fund_hedge_score s ON s.as_of = h.as_of AND s.key = h.key WHERE s.key IS NULL"):
        todo.setdefault(r[0], []).append(r)
    names, now = list(FUTURES), datetime.now().astimezone().isoformat(timespec="seconds")
    for d, L in todo.items():
        if d not in all_days or all_days.index(d) + NEXT >= len(all_days):
            continue
        a = all_days.index(d)
        win = px.iloc[a:a + NEXT + 1]
        X, rows = index_returns(con_ro, list(win.index)), []
        for _, k, p, f1, w1, f2, w2 in L:
            u = pm.unit(con_ro, k, None, p)
            if not u:
                continue
            one = lambda w: win[[i for i in w if i in win.columns]].pct_change(fill_method=None).iloc[1:].fillna(0).to_numpy() @ (lambda v: v / v.sum())(np.array([x for i, x in w.items() if i in win.columns]))
            y, z = one(u["w"]), one(u["b"])
            rows.append((d, k, win.index[-1], len(y), round(cut(y, w1 * X[:, names.index(f1)]), 3), round(cut(y - z, w2 * X[:, names.index(f2)]), 3), now))
        with con:
            con.executemany("INSERT OR IGNORE INTO fund_hedge_score VALUES (?,?,?,?,?,?,?)", rows)
        done += len(rows)
    return done


def declare(con):
    from text_drift_test import declare as reg
    print("declared as test", reg(con, DECL))


def _selftest():
    g = np.random.default_rng(7)
    X = g.normal(0, .01, (250, 3))
    y = 1.2 * X[:, 1] + g.normal(0, .002, 250)
    b, r2 = ols(y, X)
    assert np.argmax(r2) == 1 and abs(b[1] - 1.2) < .05 and r2[1] > .95
    assert walk(y, X) > .75 and walk(g.normal(0, .01, 250), X) < .05           # a real link is found, noise is not
    assert cut(y, 0 * y) == 0 and cut(y, -y) < -.9                             # no hedge changes nothing; the wrong way round doubles the swing
    late = y.copy(); late[200:] = 9.0
    a = [walk(y[:200], X[:200]), walk(late[:200], X[:200])]
    assert a[0] == a[1]                                                        # later data cannot touch an earlier answer
    print("hedge_model self-test passed")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("declare", "daily", "selftest"):
        raise SystemExit(__doc__)
    _selftest()
    if cmd != "selftest":
        con = sqlite3.connect(DB, timeout=60)
        if cmd == "declare":
            declare(con)
        else:
            if not con.execute("SELECT 1 FROM test_registry WHERE name = ?", (NAME,)).fetchone():
                raise SystemExit("declare first")
            ro = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
            daily(ro, con, sys.argv[2] if len(sys.argv) > 2 else None)
