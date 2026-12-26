"""Is it an edge or just a number? Six checks on any rule, after an idea the operator sent on 26 December 2026.

  python scripts/edge_check.py declare    write test "monday_open_to_close_nifty_v1" into test_registry (once, before the first run)
  python scripts/edge_check.py run        read NSE's daily index files and the past trades of the model's two rules -> data/processed/edge.json
  python scripts/edge_check.py selftest

The six checks: bigger than its own noise (t), better than the same number of days picked at random (2,000 draws), alive in both halves, where the money comes from,
what is left without the ten best, and the worst year. An idea counts as an edge only when it passes all of the fixed limits in LIMITS after costs.
The Monday rule is one declared trial. The model's two rules (tests 9 and 10) were scored on 17 December 2026; here they are only read again, so nothing is counted twice.
"""
import csv
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import costs                                                        # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT, RAW, DB = ROOT / "data/processed/edge.json", ROOT / "data/raw/nse_index_close", ROOT / "data/research.db"
NAME, DRAWS, BEST = "monday_open_to_close_nifty_v1", 2000, 10
LIMITS = {"t": 3.0, "luck": .01, "t_without_best": 2.0}
DECLARED = {"name": NAME, "kind": "calendar rule, one trial; research only, not a candidate and outside the mandate as a day trade", "source": "an idea the operator pasted on 2026-12-26: buy Nasdaq futures at Monday's open, sell at the close",
            "rule": "Nifty 50: long from the open to the close of every session that falls on a Monday, 2019-01-01 to the newest file", "cost": "4 bp a round trip (core/costs.py intraday, operator figure)", "primary": "t of the mean net return of those sessions against zero",
            "shuffle": "2,000 draws without replacement of as many sessions from all sessions of the period, share with a higher t before costs", "halves": "first and second half of the Mondays by date, both means above zero", "break": "without the ten best Mondays t stays at 2 or more",
            "pass": "t >= 3 net, shuffle share <= 1%, both halves above zero, t without the ten best >= 2, and no calendar year with a loss larger than the average year's gain", "context_not_tested": "the night from Friday's close to Monday's open, Mondays after a falling and a rising last session, the other weekdays, the Nifty Transportation & Logistics index",
            "trials": 1, "holdout": "none possible beyond the halves: the idea was found on another market, the Indian data were not looked at before this declaration"}


US = {"name": "monday_open_to_close_qqq_replication_v1", "kind": "re-run of somebody else's claim, descriptive", "claim": "Nasdaq futures, one contract, Monday open to close since 2020: +191,000 dollars, t about 3.2; without the ten best Mondays 104,000 dollars and t under 2",
      "rule": "QQQ (the Nasdaq 100 fund) from the open to the close of every session that falls on a Monday, 2020-01-02 on, Yahoo daily prices, 4 bp a round trip assumed", "difference": "a futures day starts the evening before, this uses the cash session", "trials": 0}
FUNDS = {"name": "fund_lead_edge_check_v1", "kind": "descriptive, no hypothesis is accepted or rejected", "question": "is a fund's monthly lead over its own benchmark, and over the Nifty 500, bigger than its own noise", "population": "the fund chosen on the page and the funds of its category, every month with a net asset value",
         "outcome": "month's change in net asset value of the direct plan minus the index's change plus a twelfth of its dividend yield", "checks": "the same five limits; the shuffle gives every month's lead a random sign, 2,000 times", "limit": "about two years of months for the category's own benchmark, so hardly any fund can pass; the page says how many months it would take"}


def t_of(x):
    x = np.asarray(x, float)
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 and x.std(ddof=1) > 0 else 0.0


def checks(x, years, pool=None, seed=7, best=BEST):
    """x = one net result a trade or period, in per cent, in date order. pool = every result the same rule could have drawn (gross, with x's own gross mean added back) or None for sign flips."""
    x, rng = np.asarray(x, float), np.random.default_rng(seed)
    n, t = len(x), t_of(x)
    if pool is None:                                                           # no wider pool: would the same results with random signs look this good?
        s = np.array([t_of(x * rng.choice((-1, 1), n)) for _ in range(DRAWS)])
        beat = int((s >= t).sum())
    else:
        pool = np.asarray(pool, float)
        s = np.array([t_of(rng.choice(pool, n, replace=False)) for _ in range(DRAWS)])
        beat = int((s >= t).sum())
    h, cut = n // 2, min(best, max(1, n // 10)) if n < 100 else best
    kept = np.sort(x)[:-cut] if n > cut + 3 else x[:0]
    by = {}
    for v, y in zip(x, years):
        by.setdefault(str(y), []).append(float(v))
    Y = [[y, round(sum(v), 2), len(v)] for y, v in sorted(by.items())]
    tot, av = float(x.sum()), float(np.mean([y[1] for y in Y]))
    r = {"n": n, "mean": round(float(x.mean()), 3), "sd": round(float(x.std(ddof=1)), 3) if n > 1 else None, "total": round(tot, 1), "t": round(t, 2), "beat": beat, "draws": DRAWS, "luck": round(beat / DRAWS, 4), "halves": [[round(float(p.mean()), 3), round(t_of(p), 2), len(p)] for p in (x[:h], x[h:])],
         "cut": cut, "left": round(float(kept.sum()), 1) if len(kept) else None, "tleft": round(t_of(kept), 2) if len(kept) else None, "years": Y, "shape": [int(v) for v in np.histogram(s, np.arange(-4, 4.5, .5))[0]]}
    r["pass"] = [t >= LIMITS["t"], r["luck"] <= LIMITS["luck"], all(p[0] > 0 for p in r["halves"]), bool(r["tleft"] is not None and r["tleft"] >= LIMITS["t_without_best"]), av > 0 and min(y[1] for y in Y) >= -av]
    r["need"] = int(np.ceil((LIMITS["t"] * r["sd"] / r["mean"]) ** 2)) if r["mean"] > 0 and r["sd"] else None      # how many results of this size and noise it takes to reach t = 3
    return r


def sessions(name):
    """[(date, open, close)] of one index from NSE's own daily files."""
    out = {}
    for p in sorted(RAW.rglob("*.csv")):
        with p.open(encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                if (r.get("Index Name") or "").strip().lower() == name.lower():
                    try:
                        d = datetime.strptime(r["Index Date"].strip(), "%d-%m-%Y").date()
                        out[d] = (float(r["Open Index Value"]), float(r["Closing Index Value"]))
                    except ValueError:
                        pass
    return [(d, *out[d]) for d in sorted(out)]


def monday(name, cost, S=None):
    S = S or sessions(name)
    day = np.array([100 * (c / o - 1) for _, o, c in S])
    wk = np.array([d.weekday() for d, *_ in S])
    m = wk == 0
    r = checks(day[m] - cost, [d.year for (d, *_), k in zip(S, m) if k], pool=day - cost)
    at = [i for i in np.where(m)[0] if i]
    night = np.array([100 * (S[i][1] / S[i - 1][2] - 1) for i in at])
    red = np.array([S[i - 1][2] < S[i - 2][2] if i > 1 else False for i in at])
    d1 = np.array([day[i] for i in at])
    r["where"] = {"The night before, close to Monday's open": round(float(night.mean()), 3), "Monday, open to close": round(float(d1.mean()), 3), "Mondays after a falling session": [round(float(d1[red].mean()), 3), int(red.sum())], "Mondays after a rising session": [round(float(d1[~red].mean()), 3), int((~red).sum())]}
    r["week"] = [[n, round(float(day[wk == k].mean()), 3), round(t_of(day[wk == k]), 2), int((wk == k).sum())] for k, n in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"))]
    r["from"], r["to"] = S[0][0].isoformat(), S[-1][0].isoformat()
    return r


def rule(name):
    """Past trades of one of the model's rules, net of costs, slippage and tax against the Nifty 500, averaged by month of entry: trades of one month overlap and are not separate evidence."""
    f = max((ROOT / "outputs").glob(f"backtest_harness_{name}_*.csv"))
    M, B = {}, {}
    for r in csv.DictReader(f.open(encoding="utf-8")):
        v = float(r["vs_index_offset_bp"]) / 100
        M.setdefault(r["entry"][:7], []).append(v)
        B.setdefault(r["bucket"], []).append(v)
    k = sorted(M)
    r = checks([np.mean(M[m]) for m in k], [m[:4] for m in k])
    r.update(trades=sum(map(len, M.values())), where={b.replace("Rs ", "₹").replace("+ a day", "").replace(" cr", " crore") + (" or more" if "+" in b else "") + " traded a day": [round(float(np.mean(v)), 2), len(v)] for b, v in sorted(B.items())})
    r["from"], r["to"] = k[0], k[-1]
    return r


def declare():
    con = sqlite3.connect(DB, timeout=60)
    for d in (DECLARED, US, FUNDS):
        if not con.execute("SELECT 1 FROM test_registry WHERE name = ?", (d["name"],)).fetchone():
            con.execute("INSERT INTO test_registry (name, declared_at, declaration) VALUES (?,?,?)", (d["name"], datetime.now().astimezone().isoformat(timespec="seconds"), json.dumps(d)))
            con.commit()
        print("declared", con.execute("SELECT test_id, name, declared_at FROM test_registry WHERE name = ?", (d["name"],)).fetchone())


def nasdaq():
    """[(date, open, close)] of QQQ, kept on disk so that a run without the internet uses the last copy."""
    p = ROOT / "data/raw/prices/QQQ_daily.csv"
    try:
        import yfinance
        d = yfinance.download("QQQ", start="2020-01-01", progress=False, auto_adjust=False)
        d.columns = [c[0] for c in d.columns]
        d = d[d.index.date < datetime.now().date()]
        if len(d) > 1500:
            d[["Open", "Close"]].to_csv(p)
    except Exception as e:                                                     # no internet, or Yahoo changed its answer
        print("Yahoo:", type(e).__name__, str(e)[:80])
    with p.open(encoding="utf-8") as f:
        return [(datetime.fromisoformat(r["Date"][:10]).date(), float(r["Open"]), float(r["Close"])) for r in csv.DictReader(f)]


def run():
    con = sqlite3.connect(DB, timeout=60)
    reg = {n: con.execute("SELECT test_id, declared_at, run_at FROM test_registry WHERE name = ?", (n,)).fetchone() for n in (NAME, US["name"], FUNDS["name"])}
    assert all(reg.values()), "declare the tests first"
    row, cost = reg[NAME], costs.ROUND_TRIP_BP["intraday"]["bp"] / 100
    u = monday("QQQ", cost, nasdaq())
    a, b = monday("Nifty 50", cost), monday("Nifty Transportation & Logistics", cost)
    out = {"made": datetime.now().astimezone().isoformat(timespec="seconds"), "limits": LIMITS, "test": [row[0], row[1]], "cost": cost, "tests": {n: list(r[:2]) for n, r in reg.items()}, "nasdaq": u, "claim": US["claim"], "monday": a, "monday_transport": b, "rules": {"post_results_overreaction_long_v1": rule("post_results_overreaction_long_v1"), "post_results_jump_drift_long_v1": rule("post_results_jump_drift_long_v1")}}
    if not row[2]:                                                             # the first run is the test; later runs only bring the page up to date
        con.execute("UPDATE test_registry SET run_at = ?, n = ?, result = ?, verdict = ? WHERE name = ?", (out["made"], a["n"], json.dumps({k: a[k] for k in ("mean", "t", "luck", "halves", "tleft", "years", "pass", "from", "to")}), "PASS" if all(a["pass"]) else "NULL", NAME))
        con.commit()
    if not reg[US["name"]][2]:
        con.execute("UPDATE test_registry SET run_at = ?, n = ?, result = ?, verdict = 'DESCRIPTIVE' WHERE name = ?", (out["made"], u["n"], json.dumps({k: u[k] for k in ("mean", "t", "luck", "halves", "tleft", "years", "pass", "from", "to")}), US["name"]))
        con.commit()
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    tmp.replace(OUT)
    for n, r in (("Monday, QQQ", u), ("Monday, Nifty 50", a), ("Monday, transport index", b), *out["rules"].items()):
        print(n, {k: r[k] for k in ("n", "mean", "t", "luck", "halves", "left", "tleft", "years", "pass", "need")}, r.get("where"), r.get("week"))


def selftest():
    rng = np.random.default_rng(3)
    good, none_ = rng.normal(.5, 1, 400), rng.normal(0, 1, 400)
    y = [2019 + i // 100 for i in range(400)]
    g, z = checks(good, y), checks(none_, y)
    assert all(g["pass"]) and not all(z["pass"]) and g["beat"] < 5 and z["luck"] > .02
    few = np.zeros(200) + rng.normal(0, .1, 200)
    few[:8] = 12                                                               # an edge made of eight days falls apart without them
    f = checks(few, [2019 + i // 50 for i in range(200)])
    assert not f["pass"][3] and abs(f["left"]) < 5 and sum(g["shape"]) <= DRAWS and g["need"] < 60
    print("edge_check selftest ok")


if __name__ == "__main__":
    {"declare": declare, "run": run, "selftest": selftest}[sys.argv[1]]()
