"""Price-based factor returns for the point-in-time NIFTY 500 (roadmap #2 / 11.4). Descriptive series for attribution, not strategies.

    python scripts/factor_returns.py <run_date>

Universe on each rebalance date t (last session of each month): NIFTY 500 members on t per index_membership (former members
included, priced from price_daily_former; price_daily wins where both exist, the event_study_pit rule).
Signals use only closes on or before t:
    MOM_12_1  close[t-21] / close[t-252] - 1                     long top quintile, short bottom
    LOWVOL    sd of daily log returns over the 250 sessions to t  long lowest-sd quintile, short highest
    REV_1M    close[t] / close[t-21] - 1                          long bottom quintile (losers), short top
    ILLIQ     median traded value (close x volume), 60 sessions  long least liquid quintile, short most liquid
Eligible: price on t and t-252 and >= 200 valid daily returns in the 250-session window (all factors share one eligible set).
Holding: the sessions after t up to and including the next rebalance; each leg is the equal-weighted mean of the day's simple
returns of its names that have a price that day (daily-rebalanced EW, gross of cost). A name that stops trading drops out
of its leg (delisting returns are not known; stated).
Demergers (f2, 2026-12-18): on the ex-date the price drops by the value of the new company, which holders also receive (VEDL
2026-04-30: -65%). No vendor adjusts for it. Every demerger or scheme of arrangement in NSE's corporate-action list, whatever
the size of the move, has its ex-day return set to zero, in the returns and in the signals. f1 counted the drops as losses.
Not built: value, size and quality need point-in-time share counts and book values, which are not stored (as-filed
quarterlies cover ~200 names and carry no share count). Shorts are outside the operator's mandate: these series exist only
to describe where returns came from. Nothing here is tested or traded; no selection is made on these numbers.
"""
import json, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
IST = timezone(timedelta(hours=5, minutes=30))
VERSION = "f2"
LOOKBACK, SKIP, VOL_WIN, VOL_MIN, LIQ_WIN, Q = 252, 21, 250, 200, 60, 5
SIGN = {"MOM_12_1": +1, "LOWVOL": -1, "REV_1M": -1, "ILLIQ": -1}   # +1: long the high-signal quintile

SCHEMA = """
CREATE TABLE IF NOT EXISTS factor_return_daily (date TEXT, factor TEXT, ret REAL, n_long INTEGER, n_short INTEGER, version TEXT,
  PRIMARY KEY (date, factor, version));
CREATE TABLE IF NOT EXISTS factor_summary (factor TEXT, period TEXT, n_days INTEGER, ann_mean REAL, ann_sd REAL, t REAL,
  version TEXT, run_at TEXT, PRIMARY KEY (factor, period, version));
CREATE TABLE IF NOT EXISTS factor_leg (rebalance_date TEXT, factor TEXT, isin TEXT, leg TEXT, version TEXT,
  PRIMARY KEY (rebalance_date, factor, isin, version));
"""


_kept = {}                                                     # the list below for the files and calendar rows it was read from: reading it again takes half a second


def demergers(con, sym2isin, canon):
    f = sorted((ROOT / "data/raw/universe").glob("nse_corporate_actions_all_*.json"))[-1]
    key = (str(f), f.stat().st_mtime_ns, tuple(con.execute("SELECT count(*), max(rowid) FROM catalyst_calendar").fetchone()), len(sym2isin), con.execute("PRAGMA database_list").fetchone()[2])
    if key not in _kept:
        _kept.clear()
        _kept[key] = _demergers(con, sym2isin, canon)
    return {i: set(d) for i, d in _kept[key].items()}


def _demergers(con, sym2isin, canon):
    """{isin: {ex-date}} from NSE's corporate-action list plus the calendar. NCRPS bonuses issued under a scheme are not demergers."""
    from core.mechanical import kind_of                        # one wording rule for every scorer ('De-Merger' was missed here until 2026-12-19)
    ca = json.loads(sorted((ROOT / "data/raw/universe").glob("nse_corporate_actions_all_*.json"))[-1].read_text(encoding="utf-8"))["rows"]
    hit = lambda s: kind_of(s) == "demerger"
    out = {}
    for s, _isin, ex, _rec, subj, *_ in ca:
        isin = sym2isin.get(canon(s)) or sym2isin.get(s)
        if ex and isin and hit(subj):
            out.setdefault(isin, set()).add(datetime.strptime(ex, "%d-%b-%Y").date().isoformat())
    for isin, d, desc in con.execute("SELECT isin, event_date, description FROM catalyst_calendar WHERE kind LIKE 'ex_date:%'"):
        if hit(desc or ""):
            out.setdefault(isin, set()).add(d)
    return out


def without_demergers(con, px):
    """px (date-string index x entity) with every demerger ex-day return set to zero; for outcome scores outside the declared tests."""
    import fetch_index_changes as FIC
    import pandas as pd
    s = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    out = neutralise(px.set_axis(pd.to_datetime(px.index)), demergers(con, s, FIC.canonical_map()))
    return out.set_axis(px.index)


def neutralise(P, dem):
    """Closes before each demerger ex-date scaled so the return across it is exactly zero. Uses no size threshold."""
    import pandas as pd
    P = P.copy()
    for isin, dates in dem.items():
        if isin not in P.columns:
            continue
        for d in sorted(dates):
            x = P[isin].dropna(); pre, post = x[x.index < pd.Timestamp(d)], x[x.index >= pd.Timestamp(d)]
            if len(pre) and len(post):
                P.loc[P.index < pd.Timestamp(d), isin] *= post.iloc[0] / pre.iloc[-1]
    return P


def signals(P, V, t):
    """P, V: DataFrames (sessions x isin) of close and traded value; t: integer row of the rebalance session. Uses rows <= t only."""
    import numpy as np, pandas as pd
    if t < LOOKBACK:
        return None
    lr = np.log(P.iloc[t - VOL_WIN:t + 1]).diff().iloc[1:]
    ok = P.iloc[t].notna() & P.iloc[t - LOOKBACK].notna() & (lr.notna().sum() >= VOL_MIN)
    s = pd.DataFrame({"MOM_12_1": P.iloc[t - SKIP] / P.iloc[t - LOOKBACK] - 1,
                      "LOWVOL": lr.std(),
                      "REV_1M": P.iloc[t] / P.iloc[t - SKIP] - 1,
                      "ILLIQ": V.iloc[t - LIQ_WIN + 1:t + 1].median()})
    return s[ok]


def legs(sig, members):
    """factor -> (long isins, short isins) among members with a signal."""
    out = {}
    s = sig[sig.index.isin(members)]
    for f, sg in SIGN.items():
        x = s[f].dropna()
        if len(x) < 5 * Q:
            continue
        r = x.rank(method="first", pct=True)
        hi, lo = list(x.index[r > 1 - 1 / Q]), list(x.index[r <= 1 / Q])
        out[f] = (hi, lo) if sg > 0 else (lo, hi)
    return out


def build(P, V, M, legrows=None):
    """P/V/M: close, traded value, membership (bool) panels on the same index. Returns list of (date, factor, ret, n_long, n_short).
    legrows, if a list, receives (rebalance_date, factor, isin, 'long'|'short') for every name held."""
    import numpy as np, pandas as pd
    R = P.pct_change(fill_method=None)
    days = P.index
    ends = [i for i in range(len(days) - 1) if days[i].month != days[i + 1].month]
    rows = []
    for k, t in enumerate(ends):
        sig = signals(P, V, t)
        if sig is None:
            continue
        L = legs(sig, M.columns[M.iloc[t].values])
        if legrows is not None:
            legrows += [(days[t].strftime("%Y-%m-%d"), f, i, side) for f, (lg, sh) in L.items() for side, xs in (("long", lg), ("short", sh)) for i in xs]
        stop = ends[k + 1] if k + 1 < len(ends) else len(days) - 1
        for d in range(t + 1, stop + 1):
            day = R.iloc[d]
            for f, (lg, sh) in L.items():
                a, b = day[lg].dropna(), day[sh].dropna()
                if len(a) and len(b):
                    rows.append((days[d].strftime("%Y-%m-%d"), f, float(a.mean() - b.mean()), len(a), len(b)))
    return rows


def load(con, run_date):
    import pandas as pd
    import fetch_index_changes as FIC
    q = lambda sql: pd.read_sql(sql, con)
    a = q(f"SELECT entity, date, close, volume, 0 AS pri FROM price_daily WHERE kind = 'stock' AND date <= '{run_date}'")
    b = q(f"SELECT entity, date, close, volume, 1 AS pri FROM price_daily_former WHERE date <= '{run_date}'")
    px = pd.concat([a, b]).sort_values("pri").drop_duplicates(["entity", "date"], keep="first")
    idx = q(f"SELECT date FROM price_daily WHERE kind = 'index' AND entity = 'NIFTY500' AND date <= '{run_date}'")
    days = pd.DatetimeIndex(sorted(pd.to_datetime(idx.date)))
    px["date"] = pd.to_datetime(px.date)
    P = px.pivot_table(index="date", columns="entity", values="close").reindex(days)
    px["tv"] = px.close * px.volume
    V = px.pivot_table(index="date", columns="entity", values="tv").reindex(days)
    del px, a, b
    mem = q("SELECT symbol, isin, from_date, to_date FROM index_membership WHERE index_name = 'NIFTY 500'")
    sym2isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    sym2isin.update(dict(con.execute("SELECT symbol, isin FROM former_member WHERE isin IS NOT NULL")))
    canon = FIC.canonical_map()
    M = pd.DataFrame(False, index=days, columns=P.columns)
    miss = set()
    for r in mem.itertuples():
        isin = (r.isin if isinstance(r.isin, str) else None) or sym2isin.get(canon(r.symbol)) or sym2isin.get(r.symbol)   # a missing isin reads as NaN, which is truthy
        if isin not in M.columns:
            miss.add(r.symbol); continue
        M.loc[(days >= pd.Timestamp(r.from_date)) & (days <= pd.Timestamp(r.to_date or run_date)), isin] = True
    return neutralise(P, demergers(con, sym2isin, canon)), V, M, miss


def summarise(rows, run_date):
    import numpy as np, pandas as pd
    d = pd.DataFrame(rows, columns=["date", "factor", "ret", "nl", "ns"])
    d["date"] = pd.to_datetime(d.date)
    end = d.date.max()
    out = []
    for f, g in d.groupby("factor"):
        g = g.set_index("date").ret
        per = {"all": g, "last_63": g.iloc[-63:], "last_252": g.iloc[-252:]}
        per.update({str(y): x for y, x in g.groupby(g.index.year)})
        for p, x in per.items():
            if len(x) < 20:
                continue
            m, s = x.mean(), x.std()
            out.append((f, p, len(x), m * 252, s * np.sqrt(252), m / s * np.sqrt(len(x)) if s > 0 else None))
    return out


def _selftest():
    import numpy as np, pandas as pd
    rng = np.random.default_rng(7)
    n, k = 700, 60
    days = pd.bdate_range("2020-01-01", periods=n)
    drift = np.linspace(-0.002, 0.002, k)                    # persistent drift: past winners keep winning
    P = pd.DataFrame(100 * np.exp(np.cumsum(drift + rng.normal(0, 0.01, (n, k)), axis=0)), index=days, columns=[f"S{i}" for i in range(k)])
    V = pd.DataFrame(1e7, index=days, columns=P.columns) * np.arange(1, k + 1)
    M = pd.DataFrame(True, index=days, columns=P.columns)
    rows = build(P, V, M)
    mom = np.mean([r[2] for r in rows if r[1] == "MOM_12_1"])
    assert mom > 0, mom                                       # planted momentum is found with the right sign
    t = 400
    s1 = signals(P, V, t)
    P2 = P.copy(); P2.iloc[t + 1:] *= rng.uniform(0.5, 2, (n - t - 1, k))
    assert s1.equals(signals(P2, V, t))                       # no look-ahead: later prices do not change signals at t
    M2 = M.copy(); M2.loc[:, "S59"] = False                   # a non-member is never held
    assert all("S59" not in sum(legs(signals(P, V, t), M2.columns[M2.iloc[t].values]).get(f, ([], []))[0:2], [])
               for f in SIGN)
    assert signals(P, V, 100) is None
    D = P.copy(); D.iloc[350:, 3] *= 0.35                     # a planted 65% demerger drop disappears; every other return is unchanged
    R0, R1 = P.pct_change(), neutralise(D, {"S3": {days[350].strftime("%Y-%m-%d")}}).pct_change()
    assert abs(R1.iloc[350, 3]) < 1e-12 and np.allclose(R0.drop(index=days[350]).values[1:], R1.drop(index=days[350]).values[1:])
    lr = []; build(P, V, M, lr)
    assert lr and all(side in ("long", "short") for *_, side in lr)
    top = {i for d, f, i, side in lr if f == "ILLIQ" and side == "long"}
    assert top <= {f"S{i}" for i in range(12)}                # ILLIQ long = lowest traded value (S0..S11 of 60)


if __name__ == "__main__":
    _selftest()
    print("factor_returns selftest ok")
    if len(sys.argv) < 2:
        sys.exit(0)
    run_date = datetime.strptime(sys.argv[1], "%Y-%m-%d").strftime("%Y-%m-%d")   # anything but a date stops here: a run replaces the tables
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    P, V, M, miss = load(con, run_date)
    print(f"panel {P.shape[0]} sessions x {P.shape[1]} names; membership symbols without prices: {len(miss)}")
    lr = []
    rows = build(P, V, M, lr)
    assert rows, "no factor returns built: the stored tables are left as they are"
    summ = summarise(rows, run_date)
    run_at = datetime.now(IST).isoformat(timespec="seconds")
    con.executescript(SCHEMA)
    con.execute("DELETE FROM factor_return_daily WHERE version = ?", (VERSION,))
    con.execute("DELETE FROM factor_summary WHERE version = ?", (VERSION,))
    con.execute("DELETE FROM factor_leg WHERE version = ?", (VERSION,))
    con.executemany("INSERT INTO factor_leg VALUES (?,?,?,?,?)", [r + (VERSION,) for r in lr])
    con.executemany("INSERT INTO factor_return_daily VALUES (?,?,?,?,?,?)", [r + (VERSION,) for r in rows])
    con.executemany("INSERT INTO factor_summary VALUES (?,?,?,?,?,?,?,?)", [s + (VERSION, run_at) for s in summ])
    con.commit()
    out = ROOT / f"outputs/factor_returns_{run_date}.json"
    out.write_text(json.dumps({"version": VERSION, "run_at": run_at, "method": __doc__, "missing_symbols": sorted(miss),
                               "summary": [dict(zip(["factor", "period", "n_days", "ann_mean", "ann_sd", "t"], s)) for s in summ]}, indent=1), encoding="utf-8")
    for s in summ:
        if s[1] in ("all", "last_252", "last_63"):
            print(f"{s[0]:9s} {s[1]:9s} n {s[2]:5d}  ann mean {s[3]*100:+6.1f}%  ann sd {s[4]*100:5.1f}%  t {s[5]:+.2f}")
