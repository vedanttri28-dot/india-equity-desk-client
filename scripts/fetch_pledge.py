"""Promoter pledge snapshot for NSE 500 (NSE api/corporate-pledgedata, one call per symbol, 2 s apart).

    python scripts/fetch_pledge.py <date> [--max-syms=N]     raw JSON -> data/raw/pledge/<date>/<SYM>.json (+ manifest sha256)
                                                             then loads table pledge_snapshot

The API returns only the latest shareholding quarter, and its broadcastDt is NSE's daily republish time (every symbol
shows the same 16:30 stamp), not the company's disclosure time. So announced_at = our first-seen fetch time (conservative
PIT); broadcast_dt is kept as the vendor field. History builds forward from weekly snapshots; a quarter seen again later
keeps its first-seen time. Resumable: symbols already saved for <date> are skipped.
"""
import hashlib, json, sqlite3, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
IST = timezone(timedelta(hours=5, minutes=30))
RAW = ROOT / "data/raw/pledge"
URL = "https://www.nseindia.com/api/corporate-pledgedata"
SCHEMA = """CREATE TABLE IF NOT EXISTS pledge_snapshot (isin TEXT, symbol TEXT, shp_quarter TEXT, announced_at TEXT,
  broadcast_dt TEXT, pct_promoter_shares_pledged REAL, pct_total_shares_pledged REAL, promoter_holding_pct REAL,
  source_url TEXT, raw_file TEXT, verification TEXT DEFAULT 'vendor_reported',
  PRIMARY KEY (isin, shp_quarter, pct_promoter_shares_pledged, pct_total_shares_pledged))"""  # a revised figure is a new row


def f(x):
    try:
        return float(str(x).strip())
    except (TypeError, ValueError):
        return None


def parse(sym, j, fetched_at, raw_file):
    """One row per shareholding quarter in the response (normally one)."""
    out = []
    for d in (j or {}).get("data") or []:
        if d.get("shp"):
            q = datetime.strptime(d["shp"], "%d-%b-%Y").date().isoformat()
            out.append({"symbol": sym, "shp_quarter": q, "announced_at": fetched_at, "broadcast_dt": d.get("broadcastDt"),
                        "pct_promoter_shares_pledged": f(d.get("percPromoterShares")), "pct_total_shares_pledged": f(d.get("percTotShares")),
                        "promoter_holding_pct": f(d.get("percPromoterHolding")), "source_url": f"{URL}?index=equities&symbol={sym}",
                        "raw_file": raw_file})
    return out


def load(con):
    """Insert every saved snapshot; a quarter already stored keeps its first-seen announced_at (INSERT OR IGNORE)."""
    con.execute(SCHEMA)
    isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    n = 0
    for day in sorted(p for p in RAW.iterdir() if p.is_dir()) if RAW.exists() else []:
        man = json.loads((day / "manifest.json").read_text(encoding="utf-8")) if (day / "manifest.json").exists() else {}
        for fp in sorted(day.glob("*.json")):
            if fp.name == "manifest.json" or fp.stem not in isin:
                continue
            raw = f"data/raw/pledge/{day.name}/{fp.name}"
            for r in parse(fp.stem, json.loads(fp.read_text(encoding="utf-8")), man.get(fp.name, {}).get("fetched_at"), raw):
                n += con.execute("""INSERT OR IGNORE INTO pledge_snapshot (isin, symbol, shp_quarter, announced_at, broadcast_dt,
                                    pct_promoter_shares_pledged, pct_total_shares_pledged, promoter_holding_pct, source_url, raw_file)
                                    VALUES (?,?,?,?,?,?,?,?,?,?)""", (isin[fp.stem], *r.values())).rowcount
    con.commit()
    return n


def fetch(asof, max_syms):
    from fetch_quarterly import session
    from fetch_screener import symbols
    day = RAW / asof
    day.mkdir(parents=True, exist_ok=True)
    mp = day / "manifest.json"
    man = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    todo = [s for s in symbols(asof) if f"{s}.json" not in man][:max_syms]
    s, fail = session(), []
    for sym in todo:
        time.sleep(2)
        try:
            r = s.get(URL, params={"index": "equities", "symbol": sym}, timeout=40)
            j = r.json()
        except Exception as e:                       # throttled: back off, new session, next run resumes
            fail.append(sym); time.sleep(20); s = session(); continue
        b = json.dumps(j, ensure_ascii=False).encode("utf-8")
        (day / f"{sym}.json").write_bytes(b)
        man[f"{sym}.json"] = {"fetched_at": datetime.now(IST).isoformat(timespec="seconds"), "sha256": hashlib.sha256(b).hexdigest(), "status": r.status_code}
        if len(man) % 25 == 0:
            mp.write_text(json.dumps(man, indent=0), encoding="utf-8")
    mp.write_text(json.dumps(man, indent=0), encoding="utf-8")
    return len(todo) - len(fail), fail


def _selftest():
    j = {"data": [{"broadcastDt": "17-Dec-2026 16:30:59", "shp": "30-Sep-2026", "percPromoterShares": "     2.95",
                   "percTotShares": "     2.16", "percPromoterHolding": "    73.15"}]}
    r = parse("SOLARINDS", j, "2026-12-17T20:00:00+05:30", "x")[0]
    assert r["shp_quarter"] == "2026-09-30" and r["pct_promoter_shares_pledged"] == 2.95 and r["announced_at"].startswith("2026-12-17T20")
    assert parse("X", {"data": []}, "t", "x") == [] and parse("X", None, "t", "x") == []


if __name__ == "__main__":
    _selftest()
    asof = sys.argv[1]
    mx = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--max-syms=")), 600)
    ok, fail = fetch(asof, mx)
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    n = load(con)
    tot = con.execute("SELECT count(*), sum(pct_promoter_shares_pledged > 0) FROM pledge_snapshot").fetchone()
    print(f"fetched {ok}, failed {len(fail)} {fail[:5]}; new rows {n}; pledge_snapshot {tot[0]} rows, {tot[1]} with promoter shares pledged")
