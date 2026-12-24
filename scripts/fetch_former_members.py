"""Prices for past NIFTY 500 members outside today's universe (T023, survivorship).

Who: symbols in index_membership (fetch_index_changes.py) that are not in today's list.
ISIN: NSE EQUITY_L.csv (listed today) first, else the ISIN on the symbol's NSE corporate actions since 2019
      (data/raw/universe/nse_corporate_actions_all_<asof>.json), else unresolved (listed in the report, no prices stored).
Prices: Yahoo <SYMBOL>.NS daily since 2019 -> data/raw/prices_former/<SYMBOL>.csv; delisted names usually return nothing
        (that gap IS the survivorship hole and is reported, never filled by guesswork).
Storage: table former_member + table price_daily_former (same columns, kind stock_former; price_daily untouched, so code that means "today's NSE 500"
         by kind = 'stock' is unchanged; a test that wants point-in-time membership asks index_membership explicitly).
Usage: python scripts/fetch_former_members.py fetch <asof> | load <asof>
"""
import csv, io, json, sqlite3, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
U = ROOT / "data/raw/universe"
PX = ROOT / "data/raw/prices_former"
IST = timezone(timedelta(hours=5, minutes=30))


def former_symbols(con, asof):
    today = {r["Symbol"].strip() for r in csv.DictReader((U / f"ind_nifty500list_{asof}.csv").open(encoding="utf-8"))}
    return sorted({s for (s,) in con.execute("SELECT DISTINCT symbol FROM index_membership WHERE index_name = 'NIFTY 500'")} - today)


def isin_map(asof):
    """symbol -> (isin, name, source)."""
    out = {}
    eq = U / f"EQUITY_L_{asof}.csv"
    if eq.exists():
        for r in csv.DictReader(eq.open(encoding="utf-8", errors="replace")):
            r = {k.strip(): (v or "").strip() for k, v in r.items()}
            out[r["SYMBOL"]] = (r["ISIN NUMBER"], r["NAME OF COMPANY"], "NSE EQUITY_L.csv (listed)")
    ca = json.loads((U / f"nse_corporate_actions_all_{asof}.json").read_text(encoding="utf-8"))["rows"]
    for sym, isin, *_ in ca:
        out.setdefault(sym, (isin, None, "NSE corporate actions 2019+ (latest ISIN on file)"))
    return out


def fetch(asof):
    import requests, yfinance as yf
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": "https://www.nseindia.com/"})
    eq = U / f"EQUITY_L_{asof}.csv"
    if not eq.exists():
        r = s.get("https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv", timeout=60)
        assert r.status_code == 200 and b"SYMBOL" in r.content[:200], r.status_code
        eq.write_bytes(r.content)
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    syms = former_symbols(con, asof)
    PX.mkdir(parents=True, exist_ok=True)
    yf.set_tz_cache_location(str(ROOT / "data/raw/.yf_cache"))
    todo = [t for t in syms if not (PX / f"{t}.csv").exists()]
    failed = []
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        df = yf.download([f"{t}.NS" for t in chunk], start="2019-01-01", auto_adjust=False, actions=False,
                         group_by="ticker", threads=True, progress=False)
        for t in chunk:
            try:
                x = df[f"{t}.NS"].dropna(subset=["Close"])
            except KeyError:
                x = None
            if x is None or x.empty:
                failed.append(t); continue
            x = x[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]
            x.index = x.index.tz_localize(None).date if getattr(x.index, "tz", None) else x.index.date
            x.index.name = "date"
            x.to_csv(PX / f"{t}.csv")
        time.sleep(1)
    (PX / "_fetched_at.txt").write_text(datetime.now(IST).isoformat(timespec="seconds"), encoding="utf-8")
    (PX / "_failed.json").write_text(json.dumps(failed), encoding="utf-8")
    print(f"former members {len(syms)}; price files {len(list(PX.glob('*.csv')))}; no Yahoo data {len(failed)}")


def load(con, asof="2026-12-15"):
    import pandas as pd
    import yfinance as yf
    con.execute("""CREATE TABLE IF NOT EXISTS former_member (symbol TEXT PRIMARY KEY, isin TEXT, name TEXT, isin_source TEXT,
                   has_prices INTEGER NOT NULL, first_price TEXT, last_price TEXT)""")
    ft = PX / "_fetched_at.txt"
    if not ft.exists():
        return 0, 0
    fetched = ft.read_text(encoding="utf-8").strip()
    vintage = f"{fetched}|yfinance {yf.__version__}"
    imap = isin_map(asof)
    con.execute("DELETE FROM former_member")
    con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
    con.execute("DELETE FROM price_daily_former")
    n_px = 0
    syms = former_symbols(con, asof)
    for sym in syms:
        isin, name, src = imap.get(sym, (None, None, "unresolved"))
        f = PX / f"{sym}.csv"
        rows = []
        if isin and f.exists():
            df = pd.read_csv(f)
            rows = [(isin, f"{sym}.NS", "stock_former", r.date, r.Close, r._5, None if pd.isna(r.Volume) else float(r.Volume),
                     "vendor_reported", "yahoo", f"https://finance.yahoo.com/quote/{sym}.NS", f"{r.date}T15:30:00+05:30",
                     fetched, vintage, "unverified") for r in df.itertuples(index=False) if pd.notna(r.Close)]
            # an ISIN already priced as a current member (renamed symbol) must not be duplicated under another kind
            if con.execute("SELECT 1 FROM price_daily WHERE entity = ? AND kind = 'stock' LIMIT 1", (isin,)).fetchone():
                rows = []
            con.executemany("INSERT OR REPLACE INTO price_daily_former VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        elsewhere = con.execute("SELECT min(date), max(date) FROM price_daily WHERE entity = ? AND kind = 'stock'", (isin,)).fetchone() if isin else (None, None)
        span = (rows[0][3], rows[-1][3]) if rows else elsewhere      # priced as a current stock (hotel module): has prices there
        con.execute("INSERT INTO former_member VALUES (?,?,?,?,?,?,?)", (sym, isin, name, src, int(span[0] is not None), *span))
        n_px += len(rows)
    con.execute("UPDATE index_membership SET isin = (SELECT isin FROM former_member f WHERE f.symbol = index_membership.symbol) "
                "WHERE isin IS NULL AND symbol IN (SELECT symbol FROM former_member WHERE isin IS NOT NULL)")
    con.commit()
    return len(syms), n_px


if __name__ == "__main__":
    cmd, asof = (sys.argv[1:3] + ["fetch", "2026-12-15"][len(sys.argv[1:3]):])
    if cmd == "fetch":
        fetch(asof)
    elif cmd == "load":
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        n, k = load(con, asof)
        r = con.execute("SELECT count(*), sum(isin IS NOT NULL), sum(has_prices) FROM former_member").fetchone()
        print(f"former members {r[0]}; with ISIN {r[1]}; with prices {r[2]}; price rows {k}")
        print("isin sources:", con.execute("SELECT isin_source, count(*) FROM former_member GROUP BY 1").fetchall())
