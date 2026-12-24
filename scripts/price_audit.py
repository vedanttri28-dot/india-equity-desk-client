"""Every stored daily return of today's NIFTY 500 names against NSE's own daily price files (data/raw/bhavcopy_cm). Read-only on the DB, no network.

Returns are compared, not levels: Yahoo restates old closes for splits and bonuses, NSE does not. Days with any corporate action are left out.
Usage: python scripts/price_audit.py <run_date>        check what is on disk -> outputs/price_audit_<run_date>.csv
       python scripts/price_audit.py <run_date> weekly fetch NSE's newest daily files first (worker, Sunday), then check. Never repairs: new faults are listed.
       python scripts/price_audit.py <run_date> fix    by hand: rewrite the repair list, back up the rows, apply, log
Days already read and explained are in data/processed/price_mismatch_reviewed.csv.
"""
import bisect, csv, io, json, re, sqlite3, sys, time, zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TOL = 0.015          # a daily return that differs by more than 1.5 points is listed


def nse_closes(isins):
    """[(isin, date, close, volume)] for the wanted ISINs, EQ and BE series."""
    out = []
    for f in sorted((ROOT / "data/raw/bhavcopy_cm").glob("*/*.zip")):
        m = re.search(r"cm(\d{2}[A-Z]{3}\d{4})bhav|_(\d{8})_F_", f.name)
        d = (datetime.strptime(m.group(1), "%d%b%Y") if m.group(1) else datetime.strptime(m.group(2), "%Y%m%d")).date().isoformat()
        z = zipfile.ZipFile(f)
        rd = csv.reader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8", "replace")))
        h = [x.strip() for x in next(rd)]
        col = lambda *n: next(h.index(x) for x in n if x in h)
        i, s, c, v = col("ISIN"), col("SERIES", "SctySrs"), col("CLOSE", "ClsPric"), col("TOTTRDQTY", "TtlTradgVol")
        out += [(isins[r[i].strip()], d, float(r[c]), float(r[v] or 0)) for r in rd if len(r) > i and r[s].strip() in ("EQ", "BE") and r[i].strip() in isins]
    return pd.DataFrame(out, columns=["isin", "date", "nse", "nse_vol"]).sort_values("nse_vol").drop_duplicates(["isin", "date"], keep="last")


def compare(px, nse, skip):
    """Rows where the stored return and NSE's return over the same two sessions disagree. px: isin, date, close."""
    m = px.merge(nse, on=["isin", "date"]).sort_values(["isin", "date"])
    g = m.groupby("isin")
    m["ours"], m["theirs"] = g.close.pct_change(), g.nse.pct_change()
    m["diff"] = m.ours - m.theirs
    return m, m[(m["diff"].abs() > TOL) & pd.Series([k not in skip for k in zip(m["isin"], m.date)], index=m.index)]


def run(asof):
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    px = pd.read_sql("SELECT entity isin, date, close, volume, source FROM price_daily WHERE kind = 'stock'", con)
    ids = {i: i for i in px["isin"].unique()}
    ids.update({a: i for a, i in con.execute("SELECT alias, isin FROM entity_alias WHERE alias LIKE 'IN%' AND length(alias) = 12") if i in ids})
    nse = nse_closes(ids)
    acts = {}
    for i, d in con.execute("SELECT isin, substr(effective_at, 1, 10) FROM mechanical_event UNION SELECT isin, event_date FROM catalyst_calendar WHERE kind LIKE 'ex_date:%'"):
        acts.setdefault(i, []).append(d)
    days = sorted(set(nse.date)); nxt = lambda d: days[min(bisect.bisect_left(days, d), len(days) - 1)]      # an ex-date on a closed day shows at the next session
    skip = {(i, nxt(d)) for i, v in acts.items() for d in v}
    m, bad = compare(px, nse, skip)
    bad.to_csv(ROOT / f"outputs/price_audit_{asof}.csv", index=False)
    extra = px[(px.date >= nse.date.min()) & (px.date <= nse.date.max()) & ~px.date.isin(set(nse.date))]
    return m, bad, nse, extra, px


def repairs(g, actions):
    """Dates in one stock's history whose stored close is wrong, each with the good date that sets the split scale.
    g: date, close, volume, nse, nse_vol sorted by date. k = stored / NSE moves only at corporate actions, so anything else is a fault:
    a run of days that leaves the level and comes back within 30 sessions, or old history that missed a split or bonus."""
    d, k = g.date.to_list(), (g.close / g.nse).to_numpy()
    near = lambda a, b, tol=0.01: abs(a / b - 1) < tol
    act = lambda a, b: any(a < x <= b for x in actions)
    out, i, n = {}, 1, len(d)
    while i < n:
        stale = g.volume.iat[i] == 0 and g.nse_vol.iat[i] > 0 and not near(k[i], k[i - 1], 0.0005)
        if (near(k[i], k[i - 1]) and not stale) or act(d[i - 1], d[i]):
            i += 1; continue
        back = next((j for j in range(i + 1, min(i + 31, n - 1)) if near(k[j], k[i - 1]) and near(k[j + 1], k[i - 1])), None)
        if back and not act(d[i - 1], d[back]):
            out.update({d[x]: (d[i - 1], 1.0) for x in range(i, back)}); i = back + 1; continue
        # a rights issue has no printed factor: Yahoo's own step, taken up to 15 days before the ex-date, is the factor for all older days
        soon = (date.fromisoformat(d[i]) + timedelta(days=15)).isoformat() if len(d[i]) == 10 else d[i]
        rights = [(e, k[i] / k[i - 1]) for e, f in actions.items() if f is None and d[i] < e <= soon and 0.3 < k[i] / k[i - 1] < 0.99]
        ahead = rights or [x for x in actions.items() if x[0] > d[i] and x[1] and near(k[i] / k[i - 1], x[1], 0.02)]
        since = max((e for e in actions if e <= d[i - 1]), default="")     # steady since the last action
        if ahead and all(near(k[x], k[i - 1], 0.02) for x in range(max(0, i - 60), i) if d[x] >= since):
            at = {v: j for j, v in enumerate(d)}                        # every earlier day needs the factor, also before older splits
            for x in range(i):
                right = k[at[out[d[x]][0]]] if d[x] in out else k[x]
                out[d[x]] = (d[i], right * ahead[0][1] / k[i])
        i += 1
    return out


def build_fixes(con, m):
    """-> data/processed/price_fixes.csv. Applied by refresh_daily.apply_fixes after every price load, so a vendor reload cannot undo it."""
    from fetch_bhavcopy_former import subject_factor
    acts = {}
    for i, e, t in con.execute("SELECT isin, substr(effective_at, 1, 10), detail FROM mechanical_event WHERE kind IN ('split','bonus','rights','demerger')"):
        acts.setdefault(i, {})[e] = subject_factor(t or "")
    rows = []
    for i, g in m.groupby("isin"):
        nse = dict(zip(g.date, g.nse)); vol = dict(zip(g.date, g.nse_vol))
        rows += [(i, d, nse[d], vol[d], ref, nse[ref] / scale) for d, (ref, scale) in repairs(g, acts.get(i, {})).items()]
    f = pd.DataFrame(rows, columns=["isin", "date", "nse_close", "nse_volume", "ref_date", "ref_nse_close"]).sort_values(["isin", "date"])
    f.to_csv(ROOT / "data/processed/price_fixes.csv", index=False)
    return f


def _selftest():
    D = [f"d{x:02d}" for x in range(12)]
    g = pd.DataFrame({"date": D, "close": [10.0] * 5 + [10.0] * 7, "volume": [1] * 5 + [0] + [1] * 6, "nse": [10.0] * 5 + [10.4] + [10.0] * 6, "nse_vol": 1})
    assert repairs(g, {}) == {"d05": ("d04", 1.0)}                                                   # a repeated day
    g = pd.DataFrame({"date": D, "close": [100.0] * 5 + [25.0] * 7, "volume": 1, "nse": [100.0] * 10 + [25.0] * 2, "nse_vol": 1})
    assert repairs(g, {"d10": 0.25}) == {x: ("d05", 1.0) for x in D[:5]}                             # bonus carried back only part of the way
    g2 = g.assign(close=[50.0] * 2 + [100.0] * 3 + [25.0] * 7)                                 # an older 2:1 split before it keeps its own factor
    assert repairs(g2, {"d02": 0.5, "d10": 0.25})["d00"] == ("d05", 0.5)
    R = [f"2025-01-{x:02d}" for x in range(1, 13)]                                              # rights on the 11th, Yahoo's step on the 6th
    assert repairs(g.assign(date=R, close=[100.0] * 5 + [96.0] * 5 + [96.0] * 2, nse=[100.0] * 10 + [96.0] * 2), {"2025-01-11": None}) == {x: ("2025-01-06", 1.0) for x in R[:5]}
    assert repairs(g.assign(close=25.0), {"d10": 0.25}) == {}                                  # a proper restatement is left alone
    px = pd.DataFrame({"isin": ["A"] * 4, "date": list("1234"), "close": [10, 11, 11, 5.5]})
    nse = pd.DataFrame({"isin": ["A"] * 4, "date": list("1234"), "nse": [20, 22, 24, 12.0], "nse_vol": [1] * 4})
    assert list(compare(px, nse, set())[1].date) == ["3"] and compare(px, nse, {("A", "3")})[1].empty      # a split-restated level is fine, a wrong return is not


def fetch_new():
    """NSE daily files for stored sessions after the newest file on disk. A 404 means NSE did not trade that day."""
    import fetch_bhavcopy_former as F
    from fetch_quarterly import session
    have = {f.name for f in F.RAW.glob("*/*.zip")}
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    days = [date.fromisoformat(d) for (d,) in con.execute("SELECT DISTINCT date FROM price_daily WHERE kind = 'stock' AND date > date('now', '-60 day') ORDER BY 1")]
    con.close()
    s, got, none = session(), 0, []
    for d in days:
        name = F.url(d).rsplit("/", 1)[1]
        if name in have:
            continue
        q = s.get(F.url(d), timeout=60)
        if q.status_code == 200 and q.content[:2] == b"PK":
            f = F.RAW / str(d.year) / name; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(q.content); got += 1
        else:
            none.append((d.isoformat(), q.status_code))
        time.sleep(1)
    return got, none


def link_new_isins(con):
    """A face-value split gives a share a new ISIN (BOSCHLTD, 2026-12-23) while our records keep the old one. The newest NSE daily file shows which
    symbols changed; the new code becomes an alias (type old_isin, which every reader already follows), so exchange files and fund portfolios that use it still find the company."""
    f = max((ROOT / "data/raw/bhavcopy_cm").glob("*/*_F_*.zip"), key=lambda p: p.name, default=None)
    if not f:
        return []
    z = zipfile.ZipFile(f)
    rows = list(csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8", "replace"))))
    ours = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    known = {a for (a,) in con.execute("SELECT alias FROM entity_alias")} | {a for (a,) in con.execute("SELECT isin FROM entity")}
    new = sorted({(ours[r["TckrSymb"]], r["ISIN"], r["TckrSymb"], r["TradDt"]) for r in rows if r["SctySrs"].strip() in ("EQ", "BE") and r["TckrSymb"] in ours and r["ISIN"] not in known})
    con.executemany("INSERT INTO entity_alias (isin, alias_type, alias, valid_from, reason, source_url) VALUES (?,'old_isin',?,?,'the newer ISIN: seen in the newest NSE daily file, after a face-value change',?)", [(i, n, d, f.name) for i, n, _, d in new])
    con.commit()
    return [(s, i, n) for i, n, s, _ in new]


def report(asof, got=None, none=()):
    m, bad, nse, extra, _ = run(asof)
    f = ROOT / "data/processed/price_mismatch_reviewed.csv"
    known = {(r["isin"], r["date"]) for r in csv.DictReader(f.open(encoding="utf-8"))} if f.exists() else set()
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    sym = dict(con.execute("SELECT isin, symbol FROM company_classification"))
    new = [{"symbol": sym.get(i), "date": d, "ours": round(a, 4), "nse": round(b, 4)} for i, d, a, b in zip(bad["isin"], bad.date, bad.ours, bad.theirs) if (i, d) not in known]
    out = {"returns_compared": len(m), "names": int(m["isin"].nunique()), "through": nse.date.max(), "files_fetched": got, "no_file": list(none), "repaired_days": con.execute("SELECT count(*) FROM price_daily WHERE source = 'nse bhavcopy fix'").fetchone()[0],
           "reviewed": len(bad) - len(new), "new": len(new), "largest_new": max((abs(x["ours"] - x["nse"]) for x in new), default=0), "list": new[:50]}
    (ROOT / f"outputs/price_audit_{asof}.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(json.dumps(out, default=str)[:1500])


def fix(asof):
    import corrections, refresh_daily
    m = run(asof)[0]
    old = {(r["isin"], r["date"]): r for r in csv.DictReader((ROOT / "data/processed/price_fixes.csv").open(encoding="utf-8"))}
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    f = build_fixes(con, m).astype({"isin": str})
    keys = set(zip(f["isin"], f.date))                        # days repaired earlier read as right now, so they are kept in the list
    keep = pd.DataFrame([r for k, r in old.items() if k not in keys], columns=f.columns)
    pd.concat([f, keep]).sort_values(["isin", "date"]).to_csv(ROOT / "data/processed/price_fixes.csv", index=False)
    bk = f"data/backups/price_daily_vendor_faults_{datetime.now():%Y-%m-%dT%H%M%S}.csv"
    pd.read_sql("SELECT * FROM price_daily WHERE kind = 'stock' AND entity IN (%s)" % ",".join("?" * f["isin"].nunique()), con, params=sorted(set(f["isin"]))).to_csv(ROOT / bk, index=False)
    n = refresh_daily.apply_fixes(con)
    corrections.record(con, "price_daily", "update", n, f"price_audit fix {asof}: {len(f)} stock-days newly found against NSE's daily files; list in data/processed/price_fixes.csv", bk)
    con.commit(); print("new in list", len(f), "kept", len(keep), "rows updated", n, "second pass", refresh_daily.apply_fixes(con)); con.commit()


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    _selftest()
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["weekly"], ["fix"]):
        sys.exit("usage: price_audit.py <run_date> [weekly|fix]")
    asof = date.fromisoformat(sys.argv[1]).isoformat()
    if sys.argv[2:] == ["fix"]:
        fix(asof)
    got = ()
    if sys.argv[2:] == ["weekly"]:
        got = fetch_new()
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        print("new ISINs:", link_new_isins(con))
        con.close()
    report(asof, *got)
