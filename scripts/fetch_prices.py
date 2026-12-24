"""Daily prices -> data/raw/prices/<ticker>.csv (as fetched) and research.db price_daily.
Source: Yahoo Finance via yfinance = vendor_reported. Spot-check against NSE before treating as verified.
A daily close is knowable at that day's close: announced_at = date (15:30 IST).
Run: python scripts/fetch_prices.py [start=2019-01-01]
"""
import sys, time
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "prices"
IST = timezone(timedelta(hours=5, minutes=30))

# ticker -> (entity key used in the DB, kind)
UNIVERSE = {
    "INDHOTEL.NS": ("INE053A01029", "stock"), "ITCHOTELS.NS": ("INE379A01028", "stock"),
    "LEMONTREE.NS": ("INE970X01018", "stock"), "EIHOTEL.NS": ("INE230A01023", "stock"),
    "THELEELA.NS": ("INE0AQ201015", "stock"), "CHALET.NS": ("INE427F01016", "stock"),
    "^NSEI": ("NIFTY50", "index"), "^CRSLDX": ("NIFTY500", "index"), "^BSESN": ("SENSEX", "index"),
    "^INDIAVIX": ("INDIAVIX", "index"), "NIFTYSMLCAP250.NS": ("NIFTYSMALLCAP250", "index"),
    "INR=X": ("USDINR", "fx"), "BZ=F": ("BRENT_FUT", "commodity"), "CL=F": ("WTI_FUT", "commodity"),
    # global / cross-asset (cross-sector drivers): Yahoo, vendor_reported
    "DX-Y.NYB": ("DXY", "fx"), "^TNX": ("US10Y_YIELD", "rate"), "^GSPC": ("SP500", "global_index"), "^IXIC": ("NASDAQ", "global_index"),
    "^N225": ("NIKKEI", "global_index"), "^HSI": ("HANGSENG", "global_index"), "000001.SS": ("SHANGHAI", "global_index"),
    "^FTSE": ("FTSE100", "global_index"), "^GDAXI": ("DAX", "global_index"), "EEM": ("EM_ETF", "global_index"), "^VIX": ("US_VIX", "global_index"),
    "GC=F": ("GOLD_FUT", "commodity"), "SI=F": ("SILVER_FUT", "commodity"), "HG=F": ("COPPER_FUT", "commodity"),
    "NG=F": ("NATGAS_FUT", "commodity"), "ALI=F": ("ALUMINIUM_FUT", "commodity"), "ZW=F": ("WHEAT_FUT", "commodity"),
    "ZC=F": ("CORN_FUT", "commodity"), "SB=F": ("SUGAR_FUT", "commodity"), "CT=F": ("COTTON_FUT", "commodity"),
    "KC=F": ("COFFEE_FUT", "commodity"), "RB=F": ("GASOLINE_FUT", "commodity"), "HO=F": ("HEATINGOIL_FUT", "commodity"),
    "EURINR=X": ("EURINR", "fx"), "GBPINR=X": ("GBPINR", "fx"), "JPYINR=X": ("JPYINR", "fx"), "CNY=X": ("USDCNY", "fx"),
}


def fname(tk):
    return tk.replace('^', 'IDX_').replace('=', '_')


def fetch(start="2019-01-01", only=None):
    import yfinance as yf
    yf.set_tz_cache_location(str(ROOT / "data" / "raw" / ".yf_cache"))  # private cache: avoids the shared sqlite lock
    OUT.mkdir(parents=True, exist_ok=True)
    fetched = datetime.now(IST).isoformat(timespec="seconds")
    report = {}
    for tk in (only or UNIVERSE):
        for attempt in range(3):
            try:
                df = yf.Ticker(tk).history(start=start, auto_adjust=False, actions=False)
                break
            except Exception as e:  # transient Yahoo errors
                df, err = None, e
                time.sleep(2 * (attempt + 1))
        if df is None or df.empty:
            report[tk] = "FAILED"
            continue
        df.index = df.index.tz_localize(None).date
        df.index.name = "date"
        df = df[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]
        df.to_csv(OUT / f"{fname(tk)}.csv")
        report[tk] = (len(df), str(df.index.min()), str(df.index.max()))
        if only:  # partial refresh: own fetch time, so the other files keep their vintage
            (OUT / f"_fetched_at_{fname(tk)}.txt").write_text(fetched, encoding="utf-8")
    if not only:
        (OUT / "_fetched_at.txt").write_text(fetched, encoding="utf-8")
    return report, fetched


def load_db(con, fetched):
    import pandas as pd
    import yfinance as yf
    for tk, (key, kind) in UNIVERSE.items():
        p = OUT / f"{fname(tk)}.csv"
        if not p.exists():
            continue
        own = OUT / f"_fetched_at_{fname(tk)}.txt"
        fetched_tk = own.read_text(encoding="utf-8").strip() if own.exists() else fetched
        vintage = f"{fetched_tk}|yfinance {yf.__version__}"  # SPEC §7: vendor vintage stored with every extraction
        df = pd.read_csv(p)
        rows = [(key, tk, kind, r.date, r.Close, r._5, None if pd.isna(r.Volume) else float(r.Volume),
                 "vendor_reported", "yahoo", f"https://finance.yahoo.com/quote/{tk}",
                 f"{r.date}T15:30:00+05:30" if kind in ("stock", "index") else f"{r.date}T23:59:00+05:30",
                 fetched_tk, vintage, "unverified")
                for r in df.itertuples(index=False) if pd.notna(r.Close)]
        con.executemany("INSERT OR REPLACE INTO price_daily VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--only=")]
    only = next((a.split("=", 1)[1].split(",") for a in sys.argv[1:] if a.startswith("--only=")), None)
    start = args[0] if args else "2019-01-01"
    rep, fetched = fetch(start, only)
    for k, v in rep.items():
        print(f"{k:14} {v}")
    import sqlite3
    con = sqlite3.connect(ROOT / "data" / "research.db")
    load_db(con, fetched)
    print("price_daily rows:", con.execute("SELECT COUNT(*) FROM price_daily").fetchone()[0])
