"""Share counts, rupee values, fund sizes and official NAVs for the schemes in fund_managers.py.

  python scripts/fund_positions.py snapshot      copy new or changed normalized.json month files (gzip + sha256) from the source folder
  python scripts/fund_positions.py load          load every snapshot not loaded yet (append-only; a changed line supersedes the old one)
  python scripts/fund_positions.py nav           fetch missing month-end NAVs from AMFI (official, free) and load them
  python scripts/fund_positions.py refresh       fund_managers snapshot + load when its files changed, then the three steps above
  python scripts/fund_positions.py selftest

Point in time: announced_at = the source's own 'retrieved' stamp for that house and month, else the copy time, exactly as in
fund_managers.py. Quantities and values are as parsed by the source dashboard: 'unverified'. NAVs are AMFI's own file: 'verified'
as published; a NAV date is public the same evening, so announced_at = 23:59 IST of the NAV date (inferred).
Descriptive only. No test reads these tables.
"""
import csv
import gzip
import hashlib
import json
import re
import shutil
import sqlite3
import sys
import time
import urllib.request
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fund_managers as FM
import ohlc

RAW = FM.ROOT / "data" / "raw" / "fund_positions_source"
NAV = FM.ROOT / "data" / "raw" / "amfi_nav"
AMFI = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?tp=1&frmdt={d}&todt={d}"
NAV_FROM = "2019-01"
RUPEES = {"icicipension"}          # its value field is in rupees, not lakh: checked 2026-12-23 against fund size (93 of 93 months) and price x shares (330 of 330)

SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_scheme_month (house TEXT NOT NULL, scheme TEXT NOT NULL, fund TEXT NOT NULL, period TEXT NOT NULL, as_of TEXT,
  house_name TEXT, classification TEXT, aum_cr REAL, value_cr REAL, listed_pct REAL, lines INTEGER, managers TEXT, benchmark TEXT, source TEXT,
  sha256 TEXT, announced_at TEXT NOT NULL, announced_basis TEXT, verification TEXT NOT NULL, PRIMARY KEY (house, scheme, period));
CREATE TABLE IF NOT EXISTS fund_position (id INTEGER PRIMARY KEY, house TEXT NOT NULL, scheme TEXT NOT NULL, period TEXT NOT NULL, isin TEXT NOT NULL,
  raw_isin TEXT, name TEXT, industry TEXT, quantity REAL, value_cr REAL, weight_pct REAL, announced_at TEXT NOT NULL, verification TEXT NOT NULL,
  superseded_by INTEGER);
CREATE INDEX IF NOT EXISTS fpos_scheme ON fund_position (house, scheme, period);
CREATE INDEX IF NOT EXISTS fpos_isin ON fund_position (isin, period);
CREATE INDEX IF NOT EXISTS fpos_share ON fund_position (isin, superseded_by, house, scheme, period, quantity, weight_pct, value_cr);
CREATE TABLE IF NOT EXISTS fund_position_file (sha256 TEXT PRIMARY KEY, house TEXT, period TEXT, raw_path TEXT, loaded_at TEXT, rows INTEGER);
CREATE TABLE IF NOT EXISTS amfi_cap_rank (as_of TEXT NOT NULL, rank INTEGER NOT NULL, isin TEXT NOT NULL, symbol TEXT, company TEXT, PRIMARY KEY (as_of, isin));
CREATE TABLE IF NOT EXISTS fund_nav (code INTEGER NOT NULL, nav_date TEXT NOT NULL, nav REAL NOT NULL, announced_at TEXT, verification TEXT,
  PRIMARY KEY (code, nav_date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fund_nav_scheme (code INTEGER NOT NULL, name TEXT NOT NULL, plan TEXT, house TEXT NOT NULL, scheme TEXT NOT NULL, basis TEXT, PRIMARY KEY (house, scheme));
"""


def snapshot(src=FM.SRC):
    seen = {f["sha256"] for m in RAW.glob("*/manifest.json") for f in json.loads(m.read_text(encoding="utf-8"))["files"]}
    out, files = RAW / date.today().isoformat(), []
    for p in sorted((src / "data").glob("*/20??-??/normalized.json")):
        house, period = p.parts[-3], p.parts[-2]
        if not FM.public(p.relative_to(src).as_posix(), src):
            continue
        h = FM.sha(p)
        if h in seen:
            continue
        out.mkdir(parents=True, exist_ok=True)
        dst = out / f"{house}__{period}__{h[:8]}.json.gz"
        with open(p, "rb") as a, gzip.open(dst, "wb") as b:
            shutil.copyfileobj(a, b)
        files.append({"house": house, "period": period, "file": dst.name, "sha256": h, "bytes": p.stat().st_size})
    cap = src / "assets" / "cap_list.csv"                      # AMFI's half-yearly list that defines large (1-100), mid (101-250) and small caps
    if cap.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cap, RAW / f"amfi_cap_list_{FM.sha(cap)[:8]}.csv")
    if files:
        m = out / "manifest.json"
        old = json.loads(m.read_text(encoding="utf-8"))["files"] if m.exists() else []
        m.write_text(json.dumps({"snapshot_at": datetime.now(FM.IST).isoformat(timespec="seconds"), "source_dir": str(src / "data"), "files": old + files},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    return len(files)


def lines(scheme, isins, unit=1e-2):
    """Listed shares of one scheme, one row per ISIN (a scheme can print the same share twice): isin -> [raw, name, industry, qty, value cr, weight]."""
    out = {}
    for x in scheme.get("holdings") or []:
        raw = str(x.get("isin") or "").strip().upper()
        if not re.fullmatch(r"IN[E98][0-9A-Z]{9}", raw):
            continue
        r = out.setdefault(ohlc.one_share(raw, isins) or raw, [raw, x.get("name"), x.get("industry"), 0.0, 0.0, 0.0])
        for k, v in ((3, x.get("quantity")), (4, (x.get("value_lakh") or 0) * unit), (5, x.get("weight"))):
            r[k] += v or 0
    return out


def load(con):
    con.executescript(SCHEMA)
    for p in sorted(RAW.glob("amfi_cap_list_*.csv")):
        with open(p, newline="", encoding="utf-8-sig") as g:
            con.executemany("INSERT OR IGNORE INTO amfi_cap_rank VALUES (?,?,?,?,?)", [(x["asof"], int(x["rank"]), x["isin"], x["symbol"], x["company"]) for x in csv.DictReader(g)])
    con.commit()
    isins = ohlc.wanted(con)
    done = {r[0] for r in con.execute("SELECT sha256 FROM fund_position_file")}
    n = new = 0
    for m in sorted(RAW.glob("*/manifest.json")):
        man = json.loads(m.read_text(encoding="utf-8"))
        for f in man["files"]:
            if f["sha256"] in done:
                continue
            j = json.loads(gzip.open(m.parent / f["file"], "rt", encoding="utf-8").read())
            t = j.get("retrieved") or j.get("generated")
            ann, basis = (min(t + "+05:30", man["snapshot_at"]), "source retrieved stamp") if t else (man["snapshot_at"], "first seen in this snapshot")
            schemes = j.get("schemes")
            rows = 0
            for s in (schemes.values() if isinstance(schemes, dict) else []):
                L = lines(s, isins, 1e-7 if f["house"] in RUPEES else 1e-2)
                if not L:
                    continue
                key = (f["house"], s["scheme"], f["period"])
                val, listed = sum(r[4] for r in L.values()), sum(r[5] for r in L.values())
                mg = s.get("managers") or []
                mg = " & ".join(x if isinstance(x, str) else str(x.get("name") or "") for x in mg) if isinstance(mg, list) else str(mg)
                con.execute("INSERT OR REPLACE INTO fund_scheme_month VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (*key[:2], s.get("fund") or s["scheme"], f["period"], s.get("as_of"), FM.NAMES.get(f["house"]) or j.get("house") or f["house"], s.get("classification"),
                             s.get("aum_cr"), round(val, 2), round(listed, 3), len(L), mg, s.get("benchmark"), j.get("source_page") or s.get("holdings_url"), f["sha256"], ann, basis, "unverified"))
                old = {i: (d, q, v, w) for d, i, q, v, w in con.execute(
                    "SELECT id, isin, quantity, value_cr, weight_pct FROM fund_position WHERE house = ? AND scheme = ? AND period = ? AND superseded_by IS NULL", key)}
                for i, r in L.items():
                    o = old.pop(i, None)
                    if o and all(abs((a or 0) - b) < 1e-6 for a, b in zip(o[1:], r[3:])):
                        continue
                    c = con.execute("INSERT INTO fund_position (house, scheme, period, isin, raw_isin, name, industry, quantity, value_cr, weight_pct, announced_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                    (*key, i, *r, ann, "unverified"))
                    new += 1
                    if o:
                        con.execute("UPDATE fund_position SET superseded_by = ? WHERE id = ?", (c.lastrowid, o[0]))
                for o in old.values():                                                  # a line the newer file no longer has
                    con.execute("UPDATE fund_position SET superseded_by = 0 WHERE id = ?", (o[0],))
                rows += len(L)
            con.execute("INSERT INTO fund_position_file VALUES (?,?,?,?,?,?)", (f["sha256"], f["house"], f["period"], f"{m.parent.name}/{f['file']}", datetime.now(FM.IST).isoformat(timespec="seconds"), rows))
            con.commit()
            n += 1
    return {"files": n, "rows_added": new, "joined": join_codes(con)}


def join_codes(con):
    """A split or a new face value gives a share a new ISIN. The rows under the newer code move to the code the share already has here, so it is one holding and not a sale and a purchase.
    raw_isin keeps what the file printed."""
    L = [(i, a) for a, i in ohlc.wanted(con).items() if a != i and len(a) == 12]
    n = sum(con.execute("UPDATE fund_position SET isin = ? WHERE isin = ?", x).rowcount for x in L)
    con.commit()
    return n


def norm(n):
    n = re.sub(r"\(.*?\)|erstwhile.*|formerly.*", " ", n.lower().replace("&", " and "))
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    n = re.sub(r"\b(the|fund|scheme|plan|direct|growth|option|an?|elss tax saver|india)\b", lambda m: "elss" if m[0].startswith("elss") else " ", n)
    return re.sub(r"\s+", "", n)


def parse_nav(text):
    """AMFI history file -> [(code, name, plan, option, nav, iso date)] for Direct Plan growth options."""
    out, head = [], None
    for ln in text.splitlines():
        c = [x.strip() for x in ln.split(";")]
        if c[0] == "Scheme Code":
            head = {k: i for i, k in enumerate(c)}
            continue
        if not head or len(c) < len(head) or not c[0].isdigit():
            continue
        name, plan, opt = c[head["Scheme Name"]], c[head["Plan"]] if "Plan" in head else "", c[head["Option"]] if "Option" in head else ""
        full = re.sub(r"dividend yield", "", f"{name} {plan} {opt}".lower())                  # a fund type, not a payout option
        if "direct" not in full or not re.search(r"growth|cumulative", full) or re.search(r"idcw|dividend|bonus|payout|reinvest", full):
            continue
        try:
            out.append((int(c[0]), name, plan, opt, float(c[head["Net Asset Value"]]), datetime.strptime(c[head["Date"]], "%d-%b-%Y").date().isoformat()))
        except ValueError:
            pass
    return out


def nav(con, fetch=True):
    con.executescript(SCHEMA)
    NAV.mkdir(parents=True, exist_ok=True)
    want = [r[0] for r in con.execute("SELECT max(date) FROM index_daily WHERE index_name = 'Nifty 50' AND date >= ? GROUP BY substr(date, 1, 7) ORDER BY 1", (NAV_FROM + "-01",))]
    this = date.today().isoformat()[:7]
    want = [d for d in want if d[:7] < this]                                            # finished months only
    got = 0
    for d in want if fetch else ():
        p = NAV / f"{d}.txt.gz"
        if p.exists():
            continue
        try:
            q = urllib.request.Request(AMFI.format(d=datetime.fromisoformat(d).strftime("%d-%b-%Y")), headers={"User-Agent": "Mozilla/5.0"})
            b = urllib.request.urlopen(q, timeout=120).read()
        except OSError as e:
            print("nav", d, e)
            continue
        if b"Net Asset Value" not in b or len(b) < 100000:
            print("nav", d, "no data in answer", len(b))
            continue
        with gzip.open(p, "wb") as z:
            z.write(b)
        with open(NAV / "manifest.jsonl", "a", encoding="utf-8") as m:
            m.write(json.dumps({"date": d, "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b), "fetched_at": datetime.now(FM.IST).isoformat(timespec="seconds"), "url": AMFI.split("?")[0]}) + "\n")
        got += 1
        time.sleep(1.5)
    rows = {p.name[:10]: parse_nav(gzip.open(p, "rt", encoding="utf-8", errors="replace").read()) for p in sorted(NAV.glob("20*.txt.gz"))}
    newest = {}
    for d, L in rows.items():
        for r in L:
            newest[r[0]] = r                                                            # the newest name AMFI prints for the code
    by = {}
    for r in newest.values():
        by.setdefault(norm(r[1]), []).append(r)
    link = []
    for house, scheme in con.execute("SELECT DISTINCT house, scheme FROM fund_scheme_month"):
        m = by.get(norm(scheme)) or []
        last = max((r[5] for r in m), default=None)
        m = [r for r in m if r[5] == last]
        if len(m) == 1:                                                                 # an ambiguous name is never guessed
            link.append((m[0][0], m[0][1], "Direct Plan, Growth", house, scheme, "scheme name"))
    codes = {l[0] for l in link}
    con.execute("DROP TABLE fund_nav_scheme")
    con.executescript(SCHEMA)
    con.execute("DELETE FROM fund_nav_scheme")                                          # derived from names on every load
    con.executemany("INSERT OR IGNORE INTO fund_nav_scheme VALUES (?,?,?,?,?,?)", link)
    con.executemany("INSERT OR IGNORE INTO fund_nav VALUES (?,?,?,?,?)", [(r[0], r[5], r[4], f"{r[5]}T23:59:00+05:30", "verified") for L in rows.values() for r in L if r[0] in codes])
    con.commit()
    return {"fetched": got, "months": len(rows), "schemes_linked": len(codes), "schemes": con.execute("SELECT count(*) FROM (SELECT DISTINCT house, scheme FROM fund_scheme_month)").fetchone()[0],
            "navs": con.execute("SELECT count(*) FROM fund_nav").fetchone()[0]}


def refresh(con, src=None, fetch=True):
    """Everything from the source folder (or a tree laid out like it) that we do not hold yet. The holdings CSVs are loaded only when one of them changed."""
    src = src or FM.SRC
    out, snap = {}, FM.newest()
    if src.exists():
        old = {f["source"]: f["sha256"] for f in json.loads((snap / "manifest.json").read_text(encoding="utf-8"))["files"]} if snap else {}
        now = {p.name: FM.sha(p) for p in [*src.glob("*_hybrid.csv"), *(q for q in src.glob("*_data.csv") if not (src / q.name.replace("_data", "_hybrid")).exists())] if FM.public(p.name, src)}
        if any(old.get(k) != v for k, v in now.items()):
            FM.snapshot(src); snap = FM.newest()
        con.executescript(FM.SCHEMA)
        held = {r[0] for r in con.execute("SELECT DISTINCT sha256 FROM fund_manager_disclosure_log")}
        want = {f["sha256"] for f in json.loads((snap / "manifest.json").read_text(encoding="utf-8"))["files"] if f["house"] and f["file"].endswith(".csv.gz")} if snap else set()
        if want - held:                                       # new files, or a snapshot whose load was cut short
            out["holdings"] = FM.load(con)
        out["copied"] = snapshot(src)
    else:
        out["note"] = "source folder not found; only NAVs refreshed"
    out["positions"] = load(con)
    if fetch or out.get("copied"):
        out["nav"] = nav(con, fetch)
    import fund_benchmarks
    out["benchmarks"] = fund_benchmarks.refresh(con, src=src)
    return out


def _selftest():
    L = lines({"holdings": [{"isin": "INE002A01018", "name": "R", "industry": "x", "quantity": 10, "value_lakh": 100, "weight": 1.5},
                            {"isin": "INE002A01018", "name": "R", "industry": "x", "quantity": 5, "value_lakh": 50, "weight": .5}, {"isin": "INF1", "weight": 9}]}, {})
    assert L == {"INE002A01018": ["INE002A01018", "R", "x", 15.0, 1.5, 2.0]}
    t = ("Scheme Code;Scheme Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date\n\n1;A Large Cap Fund;Direct Plan;GROWTH;x;;23.60;01-Dec-2026\n"
         "2;A Large Cap Fund;Direct Plan;IDCW Payout;x;;19;01-Dec-2026\n3;A Large Cap Fund;Regular Plan;Growth;x;;19;01-Dec-2026\n4;A;Direct Plan;Growth;x;;N.A.;01-Dec-2026")
    assert parse_nav(t) == [(1, "A Large Cap Fund", "Direct Plan", "GROWTH", 23.6, "2026-12-01")]
    assert norm("HDFC Flexi Cap Fund") == norm("HDFC Flexi Cap Fund (Erstwhile HDFC Equity)") != norm("HDFC Large Cap Fund")
    print("fund_positions selftest ok")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "snapshot":
        print("files copied", snapshot())
    elif cmd in ("load", "nav", "refresh"):
        c = sqlite3.connect(FM.DB, timeout=120)
        print(json.dumps({"load": load, "nav": nav, "refresh": refresh}[cmd](c), ensure_ascii=False))
    elif cmd == "selftest":
        _selftest()
    else:
        sys.exit(__doc__)
