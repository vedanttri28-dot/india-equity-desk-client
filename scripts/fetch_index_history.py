"""Every NSE index (broad, sectoral, thematic, strategy) daily since 2019 from NSE's own archive.

nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv: one file per session with OHLC, close,
P/E, P/B, dividend yield, volume, turnover for every index. Resumable: existing files are skipped; weekdays with
no file (holidays) are logged. Polite: one request at a time with a delay, retries with backoff.
Then writes data/processed/nse_index_daily.csv (long format, one row per index per day; source file kept).

Usage: python scripts/fetch_index_history.py 2026-12-15 [start=2019-01-01]
"""
import csv, io, json, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/nse_index_close"
OUT = ROOT / "data/processed/nse_index_daily.csv"
URL = "https://nsearchives.nseindia.com/content/indices/ind_close_all_{:%d%m%Y}.csv"
_bud = ROOT / "data/raw/macro/union_budget/manifest.json"
# weekend special sessions (budget days on a Saturday/Sunday): weekends are otherwise never requested (T054)
SPECIAL = {r["date"] for r in json.loads(_bud.read_text(encoding="utf-8"))["rows"]} if _bud.exists() else set()


def late(s, days=30):
    """NSE adds the bond indices to a day's file late in the evening, after our 18:45 run has read it: between 16 and 24 December 2026 every stored file lacked them.
    A stored file without them is asked for again, and replaced only by one that has every line of the old one and more."""
    got = 0
    for p in sorted(RAW.glob("ind_close_all_*.csv"), key=lambda p: datetime.strptime(p.stem[-8:], "%d%m%Y"))[-days:]:
        old = p.read_bytes()
        if b"Benchmark G-Sec" in old:
            continue
        try:
            r = s.get(URL.format(datetime.strptime(p.stem[-8:], "%d%m%Y")), timeout=40)
        except requests.RequestException:
            continue
        names = lambda b: {x.split(b",")[0].strip() for x in b.splitlines() if x.strip()}
        if r.status_code == 200 and b"Benchmark G-Sec" in r.content and names(old) <= names(r.content):
            keep = RAW / "_early"
            keep.mkdir(exist_ok=True)
            (keep / p.name).write_bytes(old)
            p.write_bytes(r.content)
            got += 1
        time.sleep(0.35)
    return got


def fetch(asof, start="2019-01-01"):
    RAW.mkdir(parents=True, exist_ok=True)
    miss_p = RAW / "_no_file.json"
    missing = set(json.loads(miss_p.read_text())) if miss_p.exists() else set()
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"})
    d, end, got = date.fromisoformat(start), date.fromisoformat(asof), late(s)
    while d <= end:
        p = RAW / f"ind_close_all_{d:%d%m%Y}.csv"
        if (d.weekday() < 5 or d.isoformat() in SPECIAL) and not p.exists() and d.isoformat() not in missing:
            for attempt in range(4):
                try:
                    r = s.get(URL.format(d), timeout=40)
                    break
                except requests.RequestException:
                    time.sleep(2 ** attempt * 2)
            else:
                r = None
            if r is not None and r.status_code == 200 and r.text.lstrip().startswith("Index Name"):
                p.write_bytes(r.content); got += 1
            elif r is not None and r.status_code == 404 and (end - d).days > 3:   # recent days may just not be published yet
                missing.add(d.isoformat())
            elif r is not None and r.status_code in (403, 429, 503):
                time.sleep(30)                       # throttled: back off, retry this day next run
            time.sleep(0.35)
        d += timedelta(days=1)
    miss_p.write_text(json.dumps(sorted(missing)), encoding="utf-8")
    return got, len(missing)


def num(x):
    x = (x or "").strip()
    try:
        return float(x)
    except ValueError:
        return None


def build():
    rows = []
    for p in sorted(RAW.glob("ind_close_all_*.csv")):
        day = datetime.strptime(p.stem[-8:], "%d%m%Y").date()
        for r in csv.DictReader(io.StringIO(p.read_text(encoding="utf-8", errors="replace"))):
            r = {k.strip(): v for k, v in r.items() if k}
            d_in = r.get("Index Date", "").strip()
            try:
                if datetime.strptime(d_in, "%d-%m-%Y").date() != day:
                    continue                          # a re-served file for another session
            except ValueError:
                continue
            rows.append([day.isoformat(), r["Index Name"].strip(), num(r.get("Closing Index Value")), num(r.get("P/E")),
                         num(r.get("P/B")), num(r.get("Div Yield")), num(r.get("Turnover (Rs. Cr.)")), p.name])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["date", "index", "close", "pe", "pb", "div_yield", "turnover_cr", "source_file"]); w.writerows(rows)
    return rows


if __name__ == "__main__":
    asof = sys.argv[1] if len(sys.argv) > 1 else "2026-12-15"
    got, miss = fetch(asof, sys.argv[2] if len(sys.argv) > 2 else "2019-01-01")
    rows = build()
    print(f"new files {got}; holidays/no-file {miss}; rows {len(rows)}; indices {len({r[1] for r in rows})}; "
          f"days {len({r[0] for r in rows})}")
