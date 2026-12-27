"""Fund-manager holdings from the operator's fund-house folder (public monthly portfolio disclosures).

  python scripts/fund_managers.py snapshot [source_dir]   copy the public-disclosure files into data/raw/fund_managers_source/<date>/ (gzip + sha256)
  python scripts/fund_managers.py load                    load the newest snapshot into research.db (backup first; holdings are append-only)
  python scripts/fund_managers.py selftest

What is copied: each fund house's holdings CSV (the *_hybrid file when it exists: it is the *_data file plus hybrid schemes),
its fund_benchmark.json, the provenance fields of each month's normalized.json, the AMFI disclosure-page list and the
symbol map. Never copied: client contacts, House Q's own ratings / targets / research notes, app settings or secrets.

Point in time. The files carry the portfolio date but no public disclosure time. announced_at is therefore the first time
the row was seen: the source's own 'retrieved' stamp for that house and month when it has one, else this snapshot's time
(basis stored per row). On 2026-12-22 every row was first seen that day, so any query dated earlier sees none of them.
The SEBI deadline (mutual-fund portfolios public within 10 days of month end) is kept in public_by_rule, labelled inferred
and NOT used by as_of(); adopting it is the operator's decision.

Every weight is as parsed by the source dashboard (verification 'unverified'). Overweight / underweight is measured against
the scheme's benchmark constituents found in the same files; where the source substituted NIFTY 500 for a benchmark it had
no list for, that is stored as benchmark_basis 'substituted'. Hit/miss (fund_manager_performance) follows the source's
definition (largest overweight each month; Hit if it beat the benchmark to the next portfolio date) recomputed here from
our own prices. Descriptive only: no test, no signal, nothing else in the engine reads these tables.
"""
import gzip
import hashlib
import json
import re
import shutil
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
RAW = ROOT / "data" / "raw" / "fund_managers_source"
DB = ROOT / "data" / "research.db"
SRC = Path(r"fund_house_files")
AUTO = Path(r"fund_house_updates")        # the copy its own daily updater works in (19:00): new months are parsed there first
SHARES = re.compile(r"^data/([a-z0-9]+)/ratings_shares\.csv\.gz$")       # share counts as printed in the houses' public sheets; no rating is in it, whatever its name says
IST = timezone(timedelta(hours=5, minutes=30))
NEVER = re.compile(r"contact|pl_coverage|pl_rating|pl_public|research_notes|ratings|call_?s?_?log|valuation_data|equity_report|secrets|\.streamlit|\.env", re.I)
NAMES = {"icici": "ICICI Prudential Life (ULIP funds)", "sbi": "SBI Life (ULIP funds)", "invesco": "Invesco Mutual Fund",
         "kotak": "Kotak Mahindra Mutual Fund", "jm": "JM Financial Mutual Fund", "edelweiss": "Edelweiss Mutual Fund", "navi": "Navi Mutual Fund", "trust": "Trust Mutual Fund"}   # houses whose files carry no name
KIND = {"icici": "Life insurer (ULIP funds)", "sbi": "Life insurer (ULIP funds)", "icicipension": "Pension fund"}
SEBI_RULE = "SEBI: mutual funds publish month-end portfolios within 10 days of month end (deadline, not the actual time)"
DEFINITION = ("Each month, the scheme's largest overweight against its benchmark; Hit if that stock's return to the next portfolio date "
              "beat the benchmark index (source dashboard definition, recomputed from this engine's prices)")

SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_manager (manager_id TEXT PRIMARY KEY, name TEXT NOT NULL, amc TEXT NOT NULL, benchmark TEXT,
  first_period TEXT, last_period TEXT, n_funds INTEGER);
CREATE TABLE IF NOT EXISTS fund_manager_fund (manager_id TEXT NOT NULL, house TEXT NOT NULL, fund TEXT NOT NULL, benchmark TEXT,
  benchmark_basis TEXT, first_period TEXT, last_period TEXT, PRIMARY KEY (manager_id, house, fund));
CREATE TABLE IF NOT EXISTS fund_manager_holding (id INTEGER PRIMARY KEY, house TEXT NOT NULL, house_name TEXT, house_kind TEXT,
  fund TEXT NOT NULL, managers TEXT, period TEXT NOT NULL, portfolio_date TEXT, company_raw TEXT, company TEXT, sector TEXT,
  bb_code TEXT, isin TEXT, symbol TEXT, line INTEGER NOT NULL, weight_pct REAL, benchmark TEXT, benchmark_basis TEXT,
  bench_weight_pct REAL, active_pct REAL, action TEXT, source TEXT, source_file TEXT, sha256 TEXT, announced_at TEXT,
  announced_basis TEXT, public_by_rule TEXT, as_of TEXT, fetched_at TEXT, verification TEXT NOT NULL, superseded_by INTEGER,
  raw_path TEXT, UNIQUE (house, fund, period, company_raw, line, weight_pct));
CREATE INDEX IF NOT EXISTS fmh_isin ON fund_manager_holding (isin, period);
CREATE INDEX IF NOT EXISTS fmh_fund ON fund_manager_holding (house, fund, period);
CREATE TABLE IF NOT EXISTS fund_benchmark_weight (index_name TEXT NOT NULL, period TEXT NOT NULL, bb_code TEXT NOT NULL, isin TEXT,
  company TEXT, weight_pct REAL, source_file TEXT, PRIMARY KEY (index_name, period, bb_code));
CREATE TABLE IF NOT EXISTS fund_manager_performance (house TEXT NOT NULL, fund TEXT NOT NULL, managers TEXT, period TEXT NOT NULL,
  d0 TEXT, d1 TEXT, isin TEXT, company TEXT, active_pct REAL, stock_ret REAL, bench_ret REAL, rel_ret REAL, verdict TEXT,
  benchmark TEXT, benchmark_basis TEXT, definition TEXT, source TEXT, announced_at TEXT, verification TEXT,
  PRIMARY KEY (house, fund, period));
CREATE TABLE IF NOT EXISTS fund_manager_disclosure_log (source_file TEXT NOT NULL, sha256 TEXT NOT NULL, house TEXT, period TEXT,
  source_url TEXT, disclosure_date TEXT, fetched_at TEXT, snapshot TEXT, rows INTEGER, PRIMARY KEY (sha256, house, period));
"""


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


_private = {}


def private(src):
    """Houses the source keeps off GitHub (its .gitignore names them): portfolio and advisory accounts, not public monthly disclosures. Never read here."""
    if src not in _private:
        _private[src] = {h for g in (src / ".gitignore", SRC / ".gitignore", AUTO / ".gitignore") if g.exists() for h in re.findall(r"(?m)^/([a-z0-9]+)_data\.csv\s*$", g.read_text(encoding="utf-8", errors="replace"))}
    return _private[src]


def public(rel, src=SRC):
    """May this file of the source folder be read? rel uses forward slashes."""
    m = re.match(r"(?:data/)?([a-z0-9]+)(?:_(?:data|hybrid)\.csv$|/)", rel)
    return (not NEVER.search(rel) or bool(SHARES.match(rel))) and not (m and m.group(1) in private(src))


def snapshot(src=SRC, day=None):
    """Copy the public-disclosure files only. Returns the snapshot folder; a second change on one day gets its own folder, so no raw copy is ever overwritten."""
    day = day or date.today().isoformat()
    out = RAW / day
    if (out / "manifest.json").exists():
        out = RAW / f"{day}_{datetime.now(IST):%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    man, prov = [], []
    houses = sorted(h for h in {p.name[:-len("_data.csv")] for p in src.glob("*_data.csv")} if h not in private(src))
    for h in houses:
        f = src / f"{h}_hybrid.csv"
        f = f if f.exists() else src / f"{h}_data.csv"
        extra = [src / "data" / h / "fund_benchmark.json"]
        for p in [f] + [e for e in extra if e.exists()]:
            assert public(p.relative_to(src).as_posix(), src), p
            dst = out / (f"{h}__{p.name}.gz")
            with open(p, "rb") as a, gzip.open(dst, "wb") as b:
                shutil.copyfileobj(a, b)
            man.append({"house": h, "file": dst.name, "source": str(p.relative_to(src)), "sha256": sha(p), "bytes": p.stat().st_size,
                        "modified": datetime.fromtimestamp(p.stat().st_mtime, IST).isoformat(timespec="seconds")})
        for n in sorted((src / "data" / h).glob("20??-??/normalized.json")):
            j = json.loads(n.read_text(encoding="utf-8"))
            prov.append({"house": h, "month": j.get("month") or n.parent.name, "house_name": j.get("house"), "retrieved": j.get("retrieved"),
                         "source_page": j.get("source_page"), "sha256": sha(n)})
    for rel in ("assets/nse_symbols.csv", "assets/manager_history.csv", "assets/official_managers.csv", "data/amfi/amc_disclosure_pages.json"):
        p = src / rel
        if p.exists():
            shutil.copyfile(p, out / p.name)
            man.append({"house": None, "file": p.name, "source": rel, "sha256": sha(p), "bytes": p.stat().st_size})
    (out / "provenance.json").write_text(json.dumps(prov, ensure_ascii=False, indent=0), encoding="utf-8")
    meta = {"snapshot_at": datetime.now(IST).isoformat(timespec="seconds"), "source_dir": str(src), "excluded": NEVER.pattern, "files": man}
    (out / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def newest():   # init_db loads every snapshot oldest first; a fresh `load` adds the newest
    s = sorted(p for p in RAW.glob("20??-??-??*") if (p / "manifest.json").exists())
    return s[-1] if s else None


def parse_date(s):
    for f in ("%d-%m-%Y", "%d-%b-%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s).strip(), f).date()
        except ValueError:
            pass
    return None


def weight(s):
    try:
        v = float(str(s).strip().rstrip("%"))
    except ValueError:
        return None
    return None if v != v else v


def norm(n):
    n = re.sub(r"[^a-z0-9& ]", " ", str(n).lower())
    n = re.sub(r"\b(ltd|limited|the|co|company|corporation|corp|india|inc)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def people(fm):
    return [p.strip() for p in re.split(r"\s*&\s*|\s*,\s*|\s+and\s+", str(fm or "")) if p.strip() and p.strip().lower() not in ("nan", "none")]


def slug(n):
    return re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")


def isin_map(con, snap):
    """BB code -> ISIN through the source's NSE symbol map, then exact normalized name; ambiguous names are never guessed."""
    al = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    by_bb, sym_of = {}, {v: k for k, v in al.items()}
    p = snap / "nse_symbols.csv"
    if p.exists():
        for r in pd.read_csv(p, dtype=str).itertuples():
            s = str(r.symbol).replace(".NS", "")
            if s in al:
                by_bb[str(r._1).strip()] = al[s]
    names = {}
    for i, n in con.execute("SELECT isin, name_current FROM entity"):
        names.setdefault(norm(n), set()).add(i)
    by_name = {k: next(iter(v)) for k, v in names.items() if len(v) == 1}
    return by_bb, by_name, sym_of


def load(con, snap=None, now=None):
    snap = snap or newest()
    if snap is None:
        return {"loaded": 0, "note": "no snapshot"}
    now = now or datetime.now(IST).isoformat(timespec="seconds")
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    prov = {(p["house"], p["month"]): p for p in json.loads((snap / "provenance.json").read_text(encoding="utf-8"))}
    con.executescript(SCHEMA)
    by_bb, by_name, sym_of = isin_map(con, snap)
    known_ix = {r[0].lower(): r[0] for r in con.execute("SELECT DISTINCT index_name FROM index_daily")}
    hold, bench, log, fb = [], {}, [], {}
    seen = {r[0] for r in con.execute("SELECT DISTINCT sha256 FROM fund_manager_disclosure_log")}     # a file already loaded adds nothing: only its index lists are read again
    for m in man["files"]:
        if not m["house"] or not m["file"].endswith(".csv.gz"):
            continue
        h = m["house"]
        bj = snap / f"{h}__fund_benchmark.json.gz"
        fb[h] = json.loads(gzip.open(bj, "rt", encoding="utf-8").read()) if bj.exists() else {}
        d = pd.read_csv(snap / m["file"], dtype=str, encoding="utf-8-sig", compression="gzip")
        d.columns = [c.strip() for c in d.columns]
        d["Fund"], d["FM"] = d["Fund"].astype(str).str.strip(), d["FM"].fillna("").astype(str).str.strip()
        d["dt"] = d["Date"].map(parse_date)
        is_ix = (d["Fund"] == d["FM"]) | d["Fund"].str.match(r"(?i)^(nifty|s&p bse|bse)\b")
        for r in d[is_ix & d["BB code"].notna()].itertuples(index=False):
            if r.dt is None:
                continue
            k = (r.Fund.upper(), r.dt.strftime("%Y-%m"), str(r._5).strip())
            bench.setdefault(k, (by_bb.get(str(r._5).strip()) or by_name.get(norm(r.Company)), r.Company, weight(r.Weight), m["file"]))
        if m["sha256"] in seen:
            continue
        f = d[~is_ix].copy()
        f["line"] = f.groupby(["Fund", "Date", "Company_icici format"], dropna=False).cumcount()     # a blank name is still a line
        months = set()
        for r in f.itertuples(index=False):
            dt = r.dt
            per = dt.strftime("%Y-%m") if dt else None
            if per is None:
                continue
            months.add(per)
            bb = None if pd.isna(r._5) else str(r._5).strip()
            isin = (by_bb.get(bb) if bb else None) or (by_name.get(norm(r.Company)) if isinstance(r.Company, str) else None)
            pv = prov.get((h, per)) or {}
            ann, basis = (pv["retrieved"] + "+05:30", "source retrieved stamp") if pv.get("retrieved") else (man["snapshot_at"], "first seen in this snapshot")
            ann = min(ann, man["snapshot_at"])
            rule = None if h in KIND else (dt.replace(day=1) + timedelta(days=32)).replace(day=10).isoformat()
            hold.append((h, pv.get("house_name") or NAMES.get(h, h), KIND.get(h, "Mutual fund"), r.Fund, r.FM, per, dt.isoformat(), r._2, r.Company, r.Sector, bb, isin,
                         sym_of.get(isin), int(r.line), weight(r.Weight), pv.get("source_page"), m["source"], m["sha256"], ann, basis,
                         rule, per, pv.get("retrieved") or man["snapshot_at"], f"{snap.name}/{m['file']}"))
        for per in sorted(months):
            pv = prov.get((h, per)) or {}
            log.append((m["source"], m["sha256"], h, per, pv.get("source_page"), None, pv.get("retrieved") or man["snapshot_at"], snap.name, int((f["dt"].map(lambda x: x and x.strftime("%Y-%m")) == per).sum())))
    H = pd.DataFrame(hold, columns=["house", "house_name", "house_kind", "fund", "managers", "period", "portfolio_date", "company_raw", "company", "sector", "bb_code",
                                    "isin", "symbol", "line", "weight_pct", "source", "source_file", "sha256", "announced_at", "announced_basis", "public_by_rule",
                                    "as_of", "fetched_at", "raw_path"])
    B = pd.DataFrame([(a, b, c, *v) for (a, b, c), v in bench.items()], columns=["index_name", "period", "bb_code", "isin", "company", "weight_pct", "source_file"])
    # active weight against the scheme's benchmark list of the same month, else the newest list within the 3 months before
    ix_months = {k: sorted(set(g["period"])) for k, g in B.groupby("index_name")}
    bw = {(a, b, c): w for a, b, c, w in B[["index_name", "period", "bb_code", "weight_pct"]].itertuples(index=False)}

    def bench_of(h, fund):
        b = fb.get(h, {}).get(fund) or {}
        ix = str(b.get("index") or "").strip().upper()
        return (ix or None), ("substituted" if "used" in str(b.get("note") or "") else "printed" if ix else None)

    out_b, out_bb, out_bw, out_a = [], [], [], []
    for r in H[["house", "fund", "period", "bb_code", "weight_pct"]].itertuples(index=False):
        ix, basis = bench_of(r.house, r.fund)
        ps = [p for p in ix_months.get(ix, []) if p <= r.period and p >= (pd.Period(r.period) - 3).strftime("%Y-%m")] if ix else []
        if not ps or r.weight_pct is None or not r.bb_code:
            out_b.append(ix); out_bb.append(basis if ix else None); out_bw.append(None); out_a.append(None)
            continue
        w = bw.get((ix, ps[-1], r.bb_code), 0.0) or 0.0
        out_b.append(ix); out_bb.append(basis); out_bw.append(w); out_a.append(round(r.weight_pct - w, 4))
    H["benchmark"], H["benchmark_basis"], H["bench_weight_pct"], H["active_pct"] = out_b, out_bb, out_bw, out_a
    H["action"] = H["active_pct"].map(lambda a: None if a is None or pd.isna(a) else "overweight" if a > 0 else "underweight" if a < 0 else "neutral")
    H["verification"] = "unverified"
    cols = list(H.columns)
    before = con.execute("SELECT count(*) FROM fund_manager_holding").fetchone()[0]
    con.executemany(f"INSERT OR IGNORE INTO fund_manager_holding ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [tuple(None if (isinstance(v, float) and pd.isna(v)) else v for v in row) for row in H[cols].itertuples(index=False)])
    added = con.execute("SELECT count(*) FROM fund_manager_holding").fetchone()[0] - before
    con.commit()                                              # long reads follow: never hold the write lock through them
    # a changed weight for the same line is a restatement: the older row points at the newer one, nothing is deleted
    # (read first, then write by id: the correlated UPDATE this replaces held the write lock for over ten minutes at 690,000 rows)
    old = con.execute("""SELECT top, id FROM (SELECT id, max(id) OVER (PARTITION BY house, fund, period, company_raw, line) AS top FROM fund_manager_holding
                         WHERE superseded_by IS NULL) WHERE top > id""").fetchall()
    con.executemany("UPDATE fund_manager_holding SET superseded_by = ? WHERE id = ?", old)
    con.commit()
    con.execute("DELETE FROM fund_benchmark_weight")       # derived from the snapshot on every load
    con.executemany("INSERT INTO fund_benchmark_weight VALUES (?,?,?,?,?,?,?)", [tuple(None if (isinstance(v, float) and pd.isna(v)) else v for v in r) for r in B.itertuples(index=False)])
    con.executemany("INSERT OR IGNORE INTO fund_manager_disclosure_log VALUES (?,?,?,?,?,?,?,?,?)", log)
    cur = pd.read_sql("SELECT house, fund, managers, period, benchmark, benchmark_basis FROM fund_manager_holding WHERE superseded_by IS NULL", con).drop_duplicates()
    link, mgr = {}, {}
    for r in cur.itertuples(index=False):
        for p in people(r.managers):
            k = (slug(p), r.house, r.fund)
            a = link.setdefault(k, [r.benchmark, r.benchmark_basis, r.period, r.period])
            a[2], a[3] = min(a[2], r.period), max(a[3], r.period)
            mgr.setdefault(slug(p), {"name": p, "amc": set(), "funds": set(), "b": set()})
            mgr[slug(p)]["amc"].add(r.house); mgr[slug(p)]["funds"].add((r.house, r.fund)); mgr[slug(p)]["b"].add(r.benchmark if isinstance(r.benchmark, str) else "")
    con.execute("DELETE FROM fund_manager_fund"); con.execute("DELETE FROM fund_manager")
    con.executemany("INSERT INTO fund_manager_fund VALUES (?,?,?,?,?,?,?)", [(*k, *v) for k, v in link.items()])
    per = {m: [v[2] for k, v in link.items() if k[0] == m] + [v[3] for k, v in link.items() if k[0] == m] for m in mgr}
    con.executemany("INSERT INTO fund_manager VALUES (?,?,?,?,?,?,?)", [(m, v["name"], " / ".join(sorted(v["amc"])), " / ".join(sorted(b for b in v["b"] if b)) or None,
                                                                       min(per[m]), max(per[m]), len(v["funds"])) for m, v in mgr.items()])
    con.commit()
    perf = performance(con, known_ix)
    return {"snapshot": snap.name, "rows_in_files": len(H), "added": added, "benchmark_rows": len(B), "managers": len(mgr), "performance_rows": perf}


def performance(con, known_ix):
    """Largest overweight per scheme and month, Hit if it beat the benchmark index to the next portfolio date. Our prices only."""
    h = pd.read_sql("""SELECT house, fund, managers, period, portfolio_date, isin, company, active_pct, benchmark, benchmark_basis, announced_at
                       FROM fund_manager_holding WHERE superseded_by IS NULL AND isin IS NOT NULL AND active_pct IS NOT NULL""", con)
    if h.empty:
        return 0
    dates = h.groupby(["house", "fund"])["portfolio_date"].apply(lambda s: sorted(set(s))).to_dict()
    top = h.loc[h.groupby(["house", "fund", "period"])["active_pct"].idxmax()]
    top = top[top["active_pct"] > 0]
    isins = tuple(set(top["isin"]))
    px = pd.read_sql(f"SELECT entity AS isin, date, adj_close FROM price_daily WHERE entity IN ({','.join('?' * len(isins))}) AND date >= '2025-03-01'", con, params=isins)
    px = {i: g.set_index("date")["adj_close"].sort_index() for i, g in px.groupby("isin")}
    ixs = {i: g.set_index("date")["close"].sort_index() for i, g in pd.read_sql("SELECT index_name, date, close FROM index_daily WHERE date >= '2025-03-01'", con).groupby("index_name")}
    at = lambda s, d: (s[s.index <= d].iloc[-1] if (s is not None and (s.index <= d).any()) else None)
    rows = []
    for r in top.itertuples(index=False):
        ds = dates[(r.house, r.fund)]
        nxt = [x for x in ds if x > r.portfolio_date]
        d1 = nxt[0] if nxt and (pd.Timestamp(nxt[0]) - pd.Timestamp(r.portfolio_date)).days <= 40 else None
        ix = known_ix.get((r.benchmark or "").lower())
        s0, s1 = (at(px.get(r.isin), r.portfolio_date), at(px.get(r.isin), d1)) if d1 else (None, None)
        b0, b1 = (at(ixs.get(ix), r.portfolio_date), at(ixs.get(ix), d1)) if d1 and ix else (None, None)
        sr = s1 / s0 - 1 if s0 and s1 else None
        br = b1 / b0 - 1 if b0 and b1 else None
        rel = sr - br if sr is not None and br is not None else None
        rows.append((r.house, r.fund, r.managers, r.period, r.portfolio_date, d1, r.isin, r.company, r.active_pct, sr, br, rel,
                     None if rel is None else "Hit" if rel > 0 else "Miss", r.benchmark, r.benchmark_basis, DEFINITION,
                     "recomputed from price_daily and index_daily", r.announced_at, "inferred" if rel is not None else "pending"))
    con.execute("DELETE FROM fund_manager_performance")         # derived: rebuilt from holdings and prices on every load
    con.executemany("INSERT INTO fund_manager_performance VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def _selftest():
    assert parse_date("31-10-2026") == date(2026, 10, 31) and parse_date("30-Oct-26") == date(2026, 10, 30) and parse_date("x") is None
    assert weight("8.46%") == 8.46 and weight("") is None and weight("nan%") is None
    assert people("Nikhil Mathur & Gopal Agrawal, Bhagyesh Kagalkar") == ["Nikhil Mathur", "Gopal Agrawal", "Bhagyesh Kagalkar"]
    assert norm("Zydus Lifesciences Limited") == norm("Zydus Lifesciences Ltd.") and NEVER.search("assets/client_contacts.csv") and NEVER.search("pl_coverage.csv")
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.execute("INSERT INTO fund_manager_holding (house, fund, period, company_raw, line, weight_pct, verification, announced_at) VALUES ('h','f','2026-11','x',0,1.0,'unverified','2026-12-22')")
    con.execute("INSERT OR IGNORE INTO fund_manager_holding (house, fund, period, company_raw, line, weight_pct, verification, announced_at) VALUES ('h','f','2026-11','x',0,1.0,'unverified','2026-12-23')")
    assert con.execute("SELECT count(*), min(announced_at) FROM fund_manager_holding").fetchone() == (1, "2026-12-22"), "a reload must keep the first-seen time"
    print("fund_managers selftest ok")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "snapshot":
        print(snapshot(Path(sys.argv[2]) if len(sys.argv) > 2 else SRC))
    elif cmd == "load":
        import corrections
        from init_db import backup
        b = backup(DB)
        con = sqlite3.connect(DB, timeout=120)
        with con:
            rep = load(con)
            corrections.record(con, "fund_manager_holding", "update", rep.get("added", 0),
                               "schema migration: fund_manager, fund_manager_fund, fund_manager_holding, fund_benchmark_weight, fund_manager_performance, "
                               f"fund_manager_disclosure_log added; holdings appended from snapshot {rep.get('snapshot')}; no existing table changed", str(b))
        print(json.dumps(rep, indent=1))
    elif cmd == "selftest":
        _selftest()
    else:
        sys.exit(__doc__)
