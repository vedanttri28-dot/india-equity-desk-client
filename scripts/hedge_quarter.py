"""Hedges a fund can live with: opened once, held for a quarter, then judged. Companion to hedge_model.py, which looks at daily swings.

  python scripts/hedge_quarter.py declare         store the declaration (test_registry), once, before the first scored quarter
  python scripts/hedge_quarter.py weekly [date]   once an ISO week: store one row a scheme, score rows whose 63 sessions have passed
  python scripts/hedge_quarter.py selftest

A mutual fund cannot run a hedge for days or weeks, so nothing here is shorter than 63 sessions (about three months). That length is our working rule from
the people who will use this; we found no SEBI rule that sets a minimum period. The hedge weight is fitted on the 120 sessions before a quarter starts and
is then left alone. Today's portfolio is held fixed through five years of quarters, so levels flatter it (the shares were picked since): read the
differences between rows, not the levels. Index closes stand in for futures prices. Descriptive: no order, no size, no forecast.
"""
import json
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "dashboard"), str(ROOT / "scripts")]
import hedge_model as H
from core.costs import ROUND_TRIP_BP

HELD, BACK, FEW, UNIT = 63, 20, 12, .10                       # sessions in a quarter; quarters looked back; fewest quarters worth a figure; the common size
ROLLS, SLIP = 3, 5.0                                           # one round trip a month for three months; 5 bp slippage each time, an assumption until measured
FUT_COST = ROLLS * (ROUND_TRIP_BP["futures"]["bp"] + SLIP) / 1e4
CASH_COST = (ROUND_TRIP_BP["delivery"]["bp"] + 2 * SLIP) / 1e4   # sell once, buy back once
SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_hedge_q (as_of TEXT NOT NULL, week TEXT NOT NULL, key TEXT NOT NULL, period TEXT NOT NULL, quarters INTEGER, fut TEXT, fut_w REAL, act_fut TEXT, act_w REAL, back_cut REAL, back_gap REAL,
  fall_raw REAL, fall_hedged REAL, rise_raw REAL, rise_hedged REAL, computed_at TEXT NOT NULL, verification TEXT NOT NULL, PRIMARY KEY (week, key));
CREATE TABLE IF NOT EXISTS fund_hedge_q_score (as_of TEXT NOT NULL, key TEXT NOT NULL, scored_to TEXT NOT NULL, fund REAL, hedged REAL, gap REAL, gap_hedged REAL, computed_at TEXT NOT NULL, PRIMARY KEY (as_of, key));
"""
NAME = "fund_hedge_effectiveness_quarter_v1"
DECL = {"name": NAME, "kind": "descriptive, forward only; not a trading rule and not a candidate", "question": "does a hedge weight fixed on day D and left alone for 63 sessions shrink a fund's quarterly move, and its quarterly gap to its own benchmark",
        "population": "every active equity or hybrid scheme with a readable portfolio on day D, stored once an ISO week",
        "weights": f"one index future at a time from {list(H.FUTURES)}; the one with the highest R2 over the last {H.FIT} sessions is stored on day D, its weight is the regression slope, never rebalanced",
        "outcome": "fund return over the 63 sessions after D with the portfolio held fixed, the same after the hedge and its cost, and both again as a gap to the benchmark",
        "summary": "across schemes, for each start day: median of 1 - |hedged| / |unhedged|, split by quarters in which the fund rose and fell; start days at least 63 sessions apart count as independent, schemes do not (they own the same shares)",
        "read_at": "4 start days at least 63 sessions apart (about a year)", "costs": f"{FUT_COST * 1e4:.1f} bp of the hedge a quarter: {ROLLS} round trips of futures cost plus {SLIP:.0f} bp assumed slippage; the futures premium and margin are unmeasured and stated",
        "multiple_testing": "no hypothesis is accepted or rejected, so no p-value is reported", "relation": "test 59 (fund_hedge_effectiveness_v1) asks the same of daily swings over 20 sessions and is unchanged"}


def blocks(n, first):
    """Back-to-back quarters ending on the newest session, oldest first: (start row, end row). None begins before `first`."""
    out = []
    e = n - 1
    while e - HELD >= first and len(out) < BACK:
        out.append((e - HELD, e)); e -= HELD
    return out[::-1]


def index_closes(con, days):
    a = []
    for n in H.FUTURES.values():
        s = dict(con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND date >= ?", (n, days[0])))
        a.append([s.get(d) for d in days])
    a = np.array(a, dtype=float).T
    for r in range(1, len(a)):
        a[r] = np.where(np.isnan(a[r]), a[r - 1], a[r])
    return a


def quarters(con, w, b, px, ix=None, extra=None):
    """Every past quarter at today's weights. `w`, `b` and each portfolio in `extra` are {isin: %}. Returns dates and returns, one row a quarter, or None.
    A quarter counts only when at least 70% of the fund and of the benchmark have prices from 120 sessions before it to its end."""
    need = H.FIT + BACK * HELD + 1
    px = px.iloc[-need:]
    days = list(px.index)
    if len(days) < H.FIT + HELD + 1:
        return None
    I = index_closes(con, days) if ix is None else ix[-len(days):]
    ports = [w, b, *(extra or [])]
    ids = [i for i in {i for p in ports for i in p} if i in px.columns]
    P = px[ids].ffill(limit=5).to_numpy()
    V = np.array([[p.get(i, 0.0) for i in ids] for p in ports])
    tot = np.array([sum(p.values()) for p in ports])
    out = {"from": [], "to": [], "r": [], "x": [], "wf": [], "wg": [], "r2": [], "r2g": []}
    for s, e in blocks(len(days), H.FIT):
        seg = P[s - H.FIT:e + 1]
        ok = ~np.isnan(seg).any(0)
        if (V[:, ok].sum(1) < .7 * tot).any():
            continue
        v = V[:, ok] / V[:, ok].sum(1, keepdims=True)
        fit = seg[:H.FIT + 1][:, ok]
        d = (fit[1:] / fit[:-1] - 1) @ v[:2].T                                 # daily moves before the quarter, for the weights only
        i = I[s - H.FIT:s + 1]
        good = ~np.isnan(i).any(0)
        X = np.where(good, i[1:] / np.where(good, i[:-1], 1) - 1, 0)
        bf, qf = np.full(len(good), np.nan), np.full(len(good), np.nan)
        bg, qg = bf.copy(), qf.copy()
        bf[good], qf[good] = H.ols(d[:, 0], X[:, good])
        bg[good], qg[good] = H.ols(d[:, 0] - d[:, 1], X[:, good])
        out["from"].append(days[s]); out["to"].append(days[e])
        out["r"].append(v @ (seg[-1, ok] / seg[H.FIT, ok] - 1))                # bought at the start, left alone to the end
        out["x"].append(np.where(good, I[e] / np.where(good, I[s], 1) - 1, np.nan))
        out["wf"].append(bf); out["wg"].append(bg); out["r2"].append(qf); out["r2g"].append(qg)
    if not out["r"]:
        return None
    return {k: v if k in ("from", "to") else np.array(v) for k, v in out.items()}


def swing(raw, new):
    """How much smaller the quarterly moves were: 0.3 means 30% smaller, below 0 larger."""
    s = raw.std(ddof=1)
    return float(1 - new.std(ddof=1) / s) if len(raw) > 2 and s > 0 else None


def split(q, r):
    """Average falling and rising quarter and the worst one. The split is always the unhedged fund's own quarters, so every row is averaged over the same ones."""
    f = q["r"][:, 0]
    dn, up = f < 0, f >= 0
    k = int(np.argmin(r))
    return {"down": float(r[dn].mean()) if dn.any() else None, "up": float(r[up].mean()) if up.any() else None, "worst": float(r[k]), "when": (q["from"][k], q["to"][k]), "gap": float((r - q["r"][:, 1]).std(ddof=1)) if len(r) > 2 else None}


def futures(q):
    """Each index future at the size that matches the fund, over the quarters its index existed for."""
    F, G, out = q["r"][:, 0], q["r"][:, 0] - q["r"][:, 1], []
    for j, n in enumerate(H.FUTURES):
        ok = ~np.isnan(q["x"][:, j]) & ~np.isnan(q["wf"][:, j])
        if ok.sum() < FEW:
            out.append({"name": n, "n": int(ok.sum()), "w": None, "cut": None, "gcut": None, "r2": None, "r2g": None}); continue
        wf, wg, x = q["wf"][ok, j], q["wg"][ok, j], q["x"][ok, j]
        h = F[ok] - wf * x - np.abs(wf) * FUT_COST
        g = G[ok] - wg * x - np.abs(wg) * FUT_COST
        out.append({"name": n, "n": int(ok.sum()), "w": float(wf[-1]), "cut": swing(F[ok], h), "gcut": swing(G[ok], g), "r2": float(q["r2"][ok, j][-1]), "r2g": float(q["r2g"][ok, j][-1]), "h": h, "ok": ok})
    return out


def best(rows, key="r2"):
    """The index is chosen by how well it tracked before the newest quarter began, never by how the hedge turned out."""
    L = [r for r in rows if r["w"] is not None]
    return max(L, key=lambda r: r[key]) if L else None


def weekly(ro, con, asof=None):
    import desk
    day = ro.execute("SELECT max(date) FROM price_daily WHERE entity = 'NIFTY500' AND date <= ?", (asof or "9999",)).fetchone()[0][:10]
    y, k, _ = date.fromisoformat(day).isocalendar()
    week = f"{y}-W{k:02d}"
    con.executescript(SCHEMA)
    if con.execute("SELECT 1 FROM fund_hedge_q WHERE week = ?", (week,)).fetchone():
        print(f"{week}: already stored, {score(ro, con)} earlier rows scored"); return
    px = desk.prices(ro, desk_ids(ro))
    px.index = [str(d)[:10] for d in px.index]
    px = px[px.index <= day]
    ix = index_closes(ro, list(px.index[-(H.FIT + BACK * HELD + 1):]))
    now, rows = datetime.now().astimezone().isoformat(timespec="seconds"), []
    for key, u in H.units(ro):
        q = quarters(ro, u["w"], u["b"], px, ix)
        if q is None or len(q["to"]) < FEW:
            continue
        R = futures(q); a, g = best(R), best(R, "r2g")
        if not a:
            continue
        raw, hed = split(q, q["r"][:, 0]), None
        if a["ok"].all():
            hed = split(q, a["h"])
        now_w = weight_now(ro, u, px, a["name"]), weight_now(ro, u, px, g["name"], True)
        r = lambda v, d=4: None if v is None else round(v, d)
        rows.append((day, week, key, u["month"], len(q["to"]), a["name"], r(now_w[0], 3), g["name"], r(now_w[1], 3), r(a["cut"], 3), r(g["gcut"], 3), r(raw["down"]), r(hed["down"]) if hed else None, r(raw["up"]), r(hed["up"]) if hed else None, now, "inferred"))
    with con:
        con.executemany(f"INSERT OR IGNORE INTO fund_hedge_q VALUES ({','.join('?' * 17)})", rows)
    print(f"{day} ({week}): {len(rows)} funds measured, {score(ro, con)} earlier rows scored")


def desk_ids(ro):
    return [i for (i,) in ro.execute("SELECT DISTINCT entity FROM price_daily WHERE kind = 'stock'")]


def weight_now(con, u, px, name, gap=False):
    """The weight a hedge started today would carry: the slope over the last 120 sessions."""
    p = px.iloc[-(H.FIT + 1):]
    X = H.index_returns(con, list(p.index))[:, list(H.FUTURES).index(name)][:, None]
    def one(w):
        ids = [i for i in w if i in p.columns and p[i].notna().all()]
        v = np.array([w[i] for i in ids])
        return p[ids].pct_change(fill_method=None).iloc[1:].to_numpy() @ (v / v.sum())
    y = one(u["w"]) - (one(u["b"]) if gap else 0)
    return float(H.ols(y, X)[0][0])


def score(ro, con):
    """Rows whose 63 sessions are complete, each scored once with the weights and the portfolio stored on its own day."""
    import desk
    import pm
    con.executescript(SCHEMA)
    todo = con.execute("SELECT h.as_of, h.key, h.period, h.fut, h.fut_w, h.act_fut, h.act_w FROM fund_hedge_q h LEFT JOIN fund_hedge_q_score s ON s.as_of = h.as_of AND s.key = h.key WHERE s.key IS NULL").fetchall()
    if not todo:
        return 0
    if ro.execute("SELECT count(DISTINCT date) FROM price_daily WHERE entity = 'NIFTY500' AND date > ?", (min(t[0] for t in todo),)).fetchone()[0] < HELD:
        return 0                                                               # no quarter has finished: do not read the prices for nothing
    px = desk.prices(ro, desk_ids(ro))
    px.index = [str(d)[:10] for d in px.index]
    days, names, rows, now = list(px.index), list(H.FUTURES), [], datetime.now().astimezone().isoformat(timespec="seconds")
    for d, k, per, f1, w1, f2, w2 in todo:
        if d not in days or days.index(d) + HELD >= len(days):
            continue
        a = days.index(d)
        win = px.iloc[a:a + HELD + 1].ffill()
        x = index_closes(ro, list(win.index)); x = x[-1] / x[0] - 1
        u = pm.unit(ro, k, None, per)
        if not u or not u["b"]:
            continue
        def one(w):
            ids = [i for i in w if i in win.columns and win[i].iloc[0] > 0]
            v = np.array([w[i] for i in ids])
            return float((win[ids].iloc[-1] / win[ids].iloc[0] - 1).to_numpy() @ (v / v.sum()))
        r, z = one(u["w"]), one(u["b"])
        rows.append((d, k, win.index[-1], round(r, 5), round(r - w1 * x[names.index(f1)] - abs(w1) * FUT_COST, 5), round(r - z, 5), round(r - z - w2 * x[names.index(f2)] - abs(w2) * FUT_COST, 5), now))
    with con:
        con.executemany("INSERT OR IGNORE INTO fund_hedge_q_score VALUES (?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def _selftest():
    import pandas as pd
    assert blocks(400, 120) == [(147, 210), (210, 273), (273, 336), (336, 399)] and not blocks(150, 120)
    g = np.random.default_rng(3)
    n = H.FIT + BACK * HELD + 1
    m = g.normal(.0004, .01, (n, len(H.FUTURES)))
    ix = 100 * np.cumprod(1 + m, 0)
    s = 100 * np.cumprod(1 + 1.1 * m[:, [1]] + g.normal(0, .002, (n, 3)), 0)
    px = pd.DataFrame(s, columns=["A", "B", "C"], index=[f"d{i:05d}" for i in range(n)])
    q = quarters(None, {"A": 60, "B": 40}, {"C": 100}, px, ix, [{"A": 50, "B": 30}])
    assert len(q["to"]) == BACK and q["to"][-1] == px.index[-1] and q["from"][1:] == q["to"][:-1]      # back to back, no overlap
    R = futures(q); a = best(R)
    assert a["name"] == list(H.FUTURES)[1] and abs(a["w"] - 1.1) < .08 and a["cut"] > .75, a          # the true driver is found and removes most of it
    assert max(r["gcut"] for r in R) < .4                                                              # a gap made of single shares is not an index bet
    late = px.copy(); late.iloc[-HELD + 1:] *= 3
    q2 = quarters(None, {"A": 60, "B": 40}, {"C": 100}, late, ix)
    assert np.allclose(q2["wf"], q["wf"], equal_nan=True) and not np.allclose(q2["r"][-1], q["r"][-1, :2])   # the last quarter cannot touch its own weight
    raw = split(q, q["r"][:, 0])
    assert raw["down"] < 0 <= raw["up"] and raw["worst"] <= raw["down"]
    young = px.copy(); young.iloc[:n - 100, 0] = np.nan
    assert quarters(None, {"A": 60, "B": 40}, {"C": 100}, young, ix) is None                          # too little of the fund priced: no figure
    print("hedge_quarter self-test passed")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("declare", "weekly", "selftest"):
        raise SystemExit(__doc__)
    _selftest()
    if cmd != "selftest":
        con = sqlite3.connect(H.DB, timeout=60)
        if cmd == "declare":
            from text_drift_test import declare as reg
            print("declared as test", reg(con, DECL))
        else:
            if not con.execute("SELECT 1 FROM test_registry WHERE name = ?", (NAME,)).fetchone():
                raise SystemExit("declare first")
            weekly(sqlite3.connect(f"file:{H.DB}?mode=ro", uri=True), con, sys.argv[2] if len(sys.argv) > 2 else None)
