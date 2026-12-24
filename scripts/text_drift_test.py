"""Pre-declared test: do concall text flags predict the price drift AFTER the transcript is published?

Registered in test_registry before any outcome is computed (declare(); a re-run reuses the same declaration and only
fills the result). The declaration is the dict DECL below; editing it creates a new test_id.

Timeline per call (call_alignment): results filed -> call -> transcript filed (NSE timestamp) -> entry_session close.
POINT-IN-TIME GUARD: post-transcript returns start at the close of entry_session (first close strictly after the
transcript timestamp). Pre-transcript control window = results-filing reaction session close -> close before entry.

Outcome  abnormal return AR_k = log return of the stock minus Nifty 500 over k sessions from the entry close,
         z_k = AR_k / (sd of daily AR over the 250 sessions ending the day before entry * sqrt(k)).
'Bad' flag = a text flag in the direction a worse call would take: answer_discipline, answer_any_number, specificity
         z <= -2; deflection, answer_deflection, hedging, blame_ratio, promo_ratio z >= +2.
Primary  5-session z: bad-flag calls vs eligible unflagged calls, expected LOWER (one-sided).
         p from 10,000 label permutations (seeded) and Welch t. Context windows 1/2/10/20: reported, not tested.
Controls placebo A = same contrast on the pre-transcript window (already priced?); placebo B = same contrast on a
         window starting 20 sessions after entry (should be ~0). Per-metric secondaries with BH.
Holdout  not possible yet: flaggable calls are the 4th cached call of each company (mostly H2 2026), so there is no
         earlier period to fit on. Stated, not faked. Nothing here can be promoted; forward events decide.
Usage: python scripts/text_drift_test.py
"""
import json, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
BAD_LOW = {"answer_discipline", "answer_any_number", "specificity"}
BAD_HIGH = {"deflection", "answer_deflection", "hedging", "blame_ratio", "promo_ratio"}
DECL = {"name": "text_flags_post_transcript_drift_v1",
        "hypothesis": "calls with a bad-direction text flag have lower 5-session abnormal return after the transcript is published",
        "population": "cached calls with >= 3 prior calls and an NSE transcript timestamp (call_alignment)",
        "outcome": "AR vs Nifty 500 from entry_session close, scaled by own 250d AR sd * sqrt(k)",
        "primary_window": 5, "context_windows": [1, 2, 10, 20], "expected_direction": "flagged lower",
        "test": "one-sided permutation (10,000, seed 20261216) + Welch t", "controls": ["pre-transcript window", "entry+20 placebo"],
        "secondaries": "per metric, BH 0.05", "holdout": "none available (stated)"}
# v2: suggested by v1's (untested) 1-day context window, so it may ONLY be scored on calls whose transcript is
# published after its own declaration time. Forward-only; same outcome definition otherwise.
DECL2 = {**DECL, "name": "text_flags_post_transcript_drift_v2_forward_1d",
         "hypothesis": "calls with a bad-direction text flag have lower 1-session abnormal return after the transcript is published",
         "population": "calls whose NSE transcript timestamp is AFTER this declaration (forward only), >= 3 prior calls",
         "primary_window": 1, "context_windows": [2, 5, 20], "origin": "v1 context window 1d (p 0.03, untested); forward test only",
         "min_n_flagged_to_read": 20}
REG = """CREATE TABLE IF NOT EXISTS test_registry (
  test_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, declared_at TEXT NOT NULL, declaration TEXT NOT NULL,
  run_at TEXT, n INTEGER, result TEXT, verdict TEXT
);"""


def declare(con, decl=DECL):
    con.executescript(REG)
    r = con.execute("SELECT test_id, declaration FROM test_registry WHERE name = ?", (decl["name"],)).fetchone()
    if r:
        assert json.loads(r[1]) == decl, "declaration changed after registration: bump the name instead"
        return r[0]
    con.execute("INSERT INTO test_registry (name, declared_at, declaration) VALUES (?,?,?)",
                (decl["name"], datetime.now(IST).isoformat(timespec="seconds"), json.dumps(decl)))
    con.commit()
    return con.execute("SELECT test_id FROM test_registry WHERE name = ?", (decl["name"],)).fetchone()[0]


def run_forward(con):
    """v2: only calls whose transcript was filed after the declaration. Reports n until min_n_flagged_to_read."""
    tid = declare(con, DECL2)
    t0 = con.execute("SELECT declared_at FROM test_registry WHERE test_id = ?", (tid,)).fetchone()[0]
    al = pd.read_sql("SELECT * FROM call_alignment WHERE transcript_filed_at > ? AND entry_session IS NOT NULL", con, params=(t0,))
    tm = pd.read_sql("SELECT call_id, isin, call_month, metric FROM text_metric WHERE metric NOT IN ('words', 'qa_version')", con).sort_values("call_month")
    elig = set(tm[tm.groupby(["isin", "metric"]).cumcount() >= 3].call_id)
    fl = pd.read_sql("SELECT call_id, metric, z FROM text_flag", con)
    fl = fl[(fl.metric.isin(BAD_LOW) & (fl.z <= -2)) | (fl.metric.isin(BAD_HIGH) & (fl.z >= 2))]
    df = al[al.call_id.isin(elig)].copy()
    res = {"n_calls": len(df), "n_flagged": int(df.call_id.isin(set(fl.call_id)).sum())}
    if len(df):
        ar = returns(con)
        df["z1"] = [window_z(ar, i, s, 1) for i, s in zip(df["isin"], df.entry_session)]
        if res["n_flagged"] >= DECL2["min_n_flagged_to_read"]:
            res["primary_z1"] = contrast(df, "z1", df.call_id.isin(set(fl.call_id)), np.random.default_rng(20261216))
    verdict = "accumulating: read at >= 20 flagged forward calls" if "primary_z1" not in res else (
        "forward evidence: flags precede lower 1d drift" if res["primary_z1"].get("p_perm", 1) < 0.05 and res["primary_z1"]["diff"] < 0 else "forward null")
    con.execute("UPDATE test_registry SET run_at = ?, n = ?, result = ?, verdict = ? WHERE test_id = ?",
                (datetime.now(IST).isoformat(timespec="seconds"), res["n_calls"], json.dumps(res), verdict, tid))
    con.commit()
    return tid, res, verdict


def returns(con):
    px = pd.read_sql("SELECT entity, date, adj_close FROM price_daily WHERE kind = 'stock' AND date >= '2023-06-01'", con)
    px = px.pivot(index="date", columns="entity", values="adj_close").sort_index()
    mk = pd.read_sql("SELECT date, close FROM index_daily WHERE index_name = 'Nifty 500' AND date >= '2023-06-01'", con).set_index("date").close
    idx = px.index.intersection(mk.index)
    r = np.log(px.loc[idx]).diff()
    return r.sub(np.log(mk.loc[idx]).diff(), axis=0)                  # daily abnormal log return


def window_z(ar, isin, start, k):
    """z of AR over k sessions after the close of `start` (exclusive), sd from 250 sessions ending the day before start."""
    if isin not in ar.columns or start not in ar.index:
        return np.nan
    i = ar.index.get_loc(start)
    s = ar[isin]
    fwd, hist = s.iloc[i + 1:i + 1 + k], s.iloc[max(0, i - 250):i].dropna()
    if len(fwd) < k or fwd.isna().any() or len(hist) < 120:
        return np.nan
    return float(fwd.sum() / (hist.std(ddof=1) * np.sqrt(k)))


def contrast(df, col, flagged, rng, n_perm=10000):
    d = df[[col]].assign(f=flagged).dropna()
    a, b = d[d.f][col].to_numpy(), d[~d.f][col].to_numpy()
    if len(a) < 5 or len(b) < 5:
        return {"n_flagged": len(a), "n_other": len(b)}
    obs = a.mean() - b.mean()
    pool, na = d[col].to_numpy(), len(a)
    perm = np.array([(lambda x: x[:na].mean() - x[na:].mean())(rng.permutation(pool)) for _ in range(n_perm)])
    return {"n_flagged": len(a), "n_other": len(b), "mean_flagged": round(a.mean(), 3), "mean_other": round(b.mean(), 3),
            "median_flagged": round(float(np.median(a)), 3), "pct_neg_flagged": round(100 * (a < 0).mean(), 1),
            "worst_flagged": round(a.min(), 2), "diff": round(obs, 3), "p_perm": float((perm <= obs).mean()),
            "p_welch": float(stats.ttest_ind(a, b, equal_var=False, alternative="less").pvalue)}


def run(con):
    tid = declare(con)
    al = pd.read_sql("SELECT * FROM call_alignment WHERE transcript_filed_at IS NOT NULL AND entry_session IS NOT NULL", con)
    tm = pd.read_sql("SELECT call_id, isin, call_month, metric FROM text_metric WHERE metric NOT IN ('words', 'qa_version')", con).sort_values("call_month")
    elig = set(tm[tm.groupby(["isin", "metric"]).cumcount() >= 3].call_id)
    fl = pd.read_sql("SELECT call_id, metric, z FROM text_flag", con)
    fl = fl[(fl.metric.isin(BAD_LOW) & (fl.z <= -2)) | (fl.metric.isin(BAD_HIGH) & (fl.z >= 2))]
    df = al[al.call_id.isin(elig)].copy()
    ar = returns(con)
    sess = list(ar.index)
    for k in (1, 2, 5, 10, 20):
        df[f"z{k}"] = [window_z(ar, i, s, k) for i, s in zip(df["isin"], df.entry_session)]
    df["z5_placebo"] = [window_z(ar, i, sess[sess.index(s) + 20], 5) if s in sess and sess.index(s) + 20 < len(sess) else np.nan
                        for i, s in zip(df["isin"], df.entry_session)]
    # pre-transcript: from the close of the results reaction session to the close before entry
    def pre(row):
        if not isinstance(row.results_filed_at, str) or row.entry_session not in sess:
            return np.nan
        t = datetime.fromisoformat(row.results_filed_at)
        r0 = next((d for d in sess if datetime.fromisoformat(d + "T15:30:00+05:30") > t), None)
        if r0 is None:
            return np.nan
        k = sess.index(row.entry_session) - sess.index(r0)
        return window_z(ar, row["isin"], r0, k) if k >= 1 else np.nan
    df["z_pre"] = df.apply(pre, axis=1)
    rng = np.random.default_rng(20261216)
    flagged = df.call_id.isin(set(fl.call_id))
    res = {"primary_z5": contrast(df, "z5", flagged, rng),
           "context": {f"z{k}": contrast(df, f"z{k}", flagged, rng, 2000) for k in (1, 2, 10, 20)},
           "placebo_pre_transcript": contrast(df, "z_pre", flagged, rng, 2000),
           "placebo_entry_plus_20": contrast(df, "z5_placebo", flagged, rng, 2000)}
    sec = {}
    for m in sorted(BAD_LOW | BAD_HIGH):
        ids = set(fl[fl.metric == m].call_id)
        if ids:
            sec[m] = contrast(df, "z5", df.call_id.isin(ids), rng, 2000)
    ps = {m: v["p_perm"] for m, v in sec.items() if "p_perm" in v}
    if ps:
        k = sorted(ps, key=ps.get); n = len(k)
        q = np.minimum.accumulate([ps[m] * n / (i + 1) for i, m in enumerate(k)][::-1])[::-1]
        for m, qq in zip(k, q):
            sec[m]["p_bh"] = round(float(min(qq, 1)), 4)
    res["secondary"] = sec
    p = res["primary_z5"].get("p_perm")
    verdict = ("insufficient sample" if p is None else
               "flags carry post-publication information (still exploratory: no holdout)" if p < 0.05 and res["primary_z5"]["diff"] < 0 else
               "null: no evidence that flags predict post-transcript drift")
    con.execute("UPDATE test_registry SET run_at = ?, n = ?, result = ?, verdict = ? WHERE test_id = ?",
                (datetime.now(IST).isoformat(timespec="seconds"), int(df.z5.notna().sum()), json.dumps(res), verdict, tid))
    con.commit()
    df.to_csv(ROOT / "outputs/text_drift_calls.csv", index=False)
    return tid, df, res, verdict


def _selftest():
    idx = [f"2026-01-{d:02d}" for d in range(1, 31)]
    ar = pd.DataFrame({"X": [0.01 if i % 2 else -0.01 for i in range(30)]}, index=idx)
    ar.iloc[:, 0] = ar.iloc[:, 0].astype(float)
    assert np.isnan(window_z(ar, "X", idx[25], 5))                       # not enough history -> NaN, never a guess
    assert np.isnan(window_z(ar, "Y", idx[5], 1))


if __name__ == "__main__":
    _selftest()
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    if "--forward" in sys.argv:
        print(run_forward(con)); sys.exit()
    tid, df, res, verdict = run(con)
    print(f"test #{tid}: n = {int(df.z5.notna().sum())} calls with a 5-session post-transcript window")
    print(json.dumps({k: v for k, v in res.items() if k != "secondary"}, indent=1))
    print("secondary:", json.dumps(res["secondary"]))
    print("VERDICT:", verdict)
