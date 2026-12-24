"""Large holders and promoters who bought or sold: disclosures under SEBI's takeover rules (Regulation 29), from NSE's own list.

  python scripts/holder_trades.py                  this month and last month (worker job, daily)
  python scripts/holder_trades.py since 2025-01    every month from then to now
  python scripts/holder_trades.py load             read the saved files again (init_db does this; no network)

One call a month, two seconds apart, raw answer kept with its sha256 in data/raw/holder_trades/ (a changed answer is a new file, never an overwrite).
announced_at = NSE's time stamp on the filing. Only holders above 5%, promoters and their groups must file, so silence proves nothing.
NSE's separate insider-trading list is not used: on 2026-12-24 it held no rows at all for July to December 2026."""
import hashlib
import json
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
RAW, DB = ROOT / "data" / "raw" / "holder_trades", ROOT / "data" / "research.db"
IST = timezone(timedelta(hours=5, minutes=30))
URL = "https://www.nseindia.com/api/corporate-sast-reg29"
SCHEMA = """CREATE TABLE IF NOT EXISTS holder_trade (app_no TEXT NOT NULL, symbol TEXT NOT NULL, isin TEXT, holder TEXT, promoter INTEGER, side TEXT, mode TEXT, kind TEXT, shares REAL,
  pct REAL, after_pct REAL, trade_dates TEXT, announced_at TEXT NOT NULL, attachment TEXT, raw_file TEXT, verification TEXT NOT NULL, PRIMARY KEY (app_no, symbol, holder, side, shares));
CREATE INDEX IF NOT EXISTS holder_trade_isin ON holder_trade (isin, announced_at);"""


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse(j, isin, raw):
    out = []
    for d in j.get("data") or []:
        side = "buy" if re.match(r"acq", d.get("acqSaleType") or "", re.I) else "sell" if re.match(r"(sale|sell|disp)", d.get("acqSaleType") or "", re.I) else "both" if "both" in (d.get("acqSaleType") or "").lower() else None
        try:
            at = datetime.strptime(d["timestamp"], "%d-%b-%Y %H:%M").replace(tzinfo=IST).isoformat()
        except (KeyError, TypeError, ValueError):
            continue
        n = num(d.get("noOfShareSale")) if side == "sell" else num(d.get("noOfShareAcq")) or num(d.get("noOfShareSale"))
        p = num(d.get("totSaleShare")) if side == "sell" else num(d.get("totAcqShare")) or num(d.get("totSaleShare"))
        out.append((str(d.get("application_no") or at), d["symbol"], isin.get(d["symbol"]), " ".join((d.get("acquirerName") or "").split()), int(d.get("promoterType") == "Y"), side, d.get("acquisitionMode"), d.get("acqType"), n, p,
                    num(d.get("totAftShare")), d.get("acquirerDate"), at, d.get("attachement"), raw, "verified"))
    return out


def load(con):
    con.executescript(SCHEMA)
    isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    L = [r for p in sorted(RAW.glob("20*.json")) for r in parse(json.loads(p.read_text(encoding="utf-8")), isin, p.name)]
    n = con.execute("SELECT count(*) FROM holder_trade").fetchone()[0]
    with con:
        con.executemany(f"INSERT OR IGNORE INTO holder_trade VALUES ({','.join('?' * 16)})", L)
    return con.execute("SELECT count(*) FROM holder_trade").fetchone()[0] - n


def fetch(first):
    from fetch_quarterly import session
    RAW.mkdir(parents=True, exist_ok=True)
    mp = RAW / "manifest.json"
    man = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    s, m, got = session(), first, 0
    while m <= date.today():
        end = min((m.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1), date.today())
        time.sleep(2)
        r = s.get(URL, params={"index": "equities", "from_date": f"{m:%d-%m-%Y}", "to_date": f"{end:%d-%m-%Y}"}, timeout=60)
        r.raise_for_status()
        j = r.json()
        b = json.dumps(j.get("data") or [], sort_keys=True).encode()
        h = hashlib.sha256(b).hexdigest()
        if h not in {v["sha256"] for v in man.values()} and j.get("data"):
            name = f"{m:%Y-%m}_{h[:8]}.json"
            (RAW / name).write_text(json.dumps({"data": j["data"]}, ensure_ascii=False), encoding="utf-8")
            man[name] = {"sha256": h, "rows": len(j["data"]), "url": r.url, "fetched_at": datetime.now(IST).isoformat(timespec="seconds")}
            got += 1
        m = end + timedelta(days=1) if end.day != date.today().day or end != date.today() else date.today() + timedelta(days=1)
        m = m if m > date.today() else m.replace(day=1)
    mp.write_text(json.dumps(man, indent=0), encoding="utf-8")
    return got


def _selftest():
    j = {"data": [{"acqSaleType": "Acquisition", "acquirerName": "A  B", "promoterType": "Y", "symbol": "X", "timestamp": "21-Dec-2026 12:19", "noOfShareAcq": "81,017", "totAcqShare": "0.05", "totAftShare": "3.72", "application_no": "1"},
                  {"acqSaleType": "Sale", "acquirerName": "C", "promoterType": "N", "symbol": "X", "timestamp": "21-Dec-2026 12:20", "noOfShareSale": "10", "totSaleShare": "2.1", "totAftShare": "0", "application_no": "2"}, {"symbol": "X", "timestamp": "bad"}]}
    r = parse(j, {"X": "INE1"}, "f")
    assert [(x[3], x[4], x[5], x[8], x[9], x[10]) for x in r] == [("A B", 1, "buy", 81017.0, .05, 3.72), ("C", 0, "sell", 10.0, 2.1, 0.0)] and r[0][12] == "2026-12-21T12:19:00+05:30"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest()
    a = sys.argv[1:]
    con = sqlite3.connect(DB, timeout=60)
    if a == ["load"]:
        print("new rows", load(con))
    elif not a or a[0] == "since" and len(a) == 2:
        first = date.fromisoformat(a[1] + "-01") if a else (date.today().replace(day=1) - timedelta(days=1)).replace(day=1)
        print("files", fetch(first), "new rows", load(con), "total", con.execute("SELECT count(*), min(announced_at), max(announced_at), sum(isin IS NOT NULL), sum(side = 'buy'), sum(side = 'sell'), sum(side IS NULL) FROM holder_trade").fetchone())
    else:
        sys.exit(__doc__)
