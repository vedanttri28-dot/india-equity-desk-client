"""NSE corporate announcements 2019-01-01..asof for every NSE 500 name (+ hotels), one call per symbol.

Append-only per symbol (NSE drops filings between calls, seen with EIH Q2FY24): rows are merged by seq_id and
never deleted. Timestamps are NSE dissemination times, IST (exchdisstime / an_dt).
Output: data/raw/nse_announcements/<SYM>.json  {symbol, fetched: [dates], rows: {seq_id: row}}
Usage: python scripts/fetch_announcements.py 2026-12-15
"""
import json, sys, time
from datetime import datetime
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_screener import symbols

OUT = ROOT / "data/raw/nse_announcements"
KEEP = ("seq_id", "symbol", "sm_isin", "sm_name", "smIndustry", "desc", "attchmntText", "attchmntFile", "an_dt",
        "exchdisstime", "sort_date", "hasXbrl")


def session():
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json",
                      "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
    s.get("https://www.nseindia.com/", timeout=30)
    return s


def main(asof, syms=None, since="2019-01-01"):
    OUT.mkdir(parents=True, exist_ok=True)
    to, frm = (datetime.strptime(d, "%Y-%m-%d").strftime("%d-%m-%Y") for d in (asof, since))
    s, log = session(), {}
    for sym in (syms if syms is not None else symbols(asof)):   # syms: explicit list (former NIFTY 500 members, event_study_pit)
        p = OUT / f"{sym}.json"
        have = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"symbol": sym, "fetched": [], "rows": {}}
        if asof in have["fetched"]:
            continue
        for attempt in range(4):
            try:
                r = s.get("https://www.nseindia.com/api/corporate-announcements",
                          params={"index": "equities", "symbol": sym, "from_date": frm, "to_date": to}, timeout=90)
                if r.status_code == 200:
                    rows = r.json(); break
                time.sleep(15 * (attempt + 1)); s = session()
            except (requests.RequestException, ValueError):
                time.sleep(10 * (attempt + 1)); s = session()
        else:
            log[sym] = "failed"; continue
        new = 0
        for x in rows:
            k = str(x.get("seq_id"))
            if k not in have["rows"]:
                have["rows"][k] = {f: x.get(f) for f in KEEP}; new += 1
        have["fetched"].append(asof)
        p.write_text(json.dumps(have), encoding="utf-8")
        log[sym] = new
        time.sleep(1.5)
    return log


if __name__ == "__main__":
    log = main(sys.argv[1] if len(sys.argv) > 1 else "2026-12-15")
    bad = [k for k, v in log.items() if v == "failed"]
    print(f"symbols {len(log)}, new rows {sum(v for v in log.values() if v != 'failed')}, failed {bad}")


def load_db(con, isin_of, fetched):
    """news_item rows keyed 'nse:<seq_id>' (same key as the hotel seed: INSERT OR IGNORE keeps curated rows).
    ISIN via today's symbol map (ISINs change on face-value splits), else the filing's own ISIN."""
    rows = []
    for p in OUT.glob("*.json"):
        if p.stem not in isin_of:                         # past NIFTY 500 members: event_study_pit reads them, the news feed does not
            continue
        for x in json.loads(p.read_text(encoding="utf-8"))["rows"].values():
            t = x.get("exchdisstime") or x.get("an_dt")
            try:
                ts = datetime.strptime(t, "%d-%b-%Y %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S+05:30")
            except (TypeError, ValueError):
                continue                                  # no dissemination time -> not knowable at a known instant
            head = (x.get("attchmntText") or x.get("desc") or "").strip()[:300] or x.get("desc") or "(no text)"
            rows.append((f"nse:{x['seq_id']}", ts, "exchange", "NSE corporate announcements", x.get("attchmntFile"), head,
                         isin_of.get(x.get("symbol")) or x.get("sm_isin"), x.get("desc"), fetched, "verified"))
    con.executemany("""INSERT OR IGNORE INTO news_item (news_id, announced_at, source_type, source, source_url, headline, isin,
                       event_type, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?)""", rows)
    return len(rows)
