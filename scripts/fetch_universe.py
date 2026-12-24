"""NSE 500 universe snapshot + its raw inputs, all free sources.

  constituents  nsearchives ind_nifty500list.csv            -> data/raw/universe/ind_nifty500list_<asof>.csv
  F&O lots      nsearchives fo_mktlots.csv                  -> data/raw/universe/fo_mktlots_<asof>.csv
  corp actions  /api/corporates-corporateActions, monthly   -> data/raw/universe/nse_corporate_actions_all_<asof>.json
  prices        Yahoo <SYMBOL>.NS daily since 2019          -> data/raw/prices_nse500/<SYMBOL>.csv (+ _fetched_at.txt)

The constituent list is TODAY's: using it for past dates is survivorship bias. Tests stay on the declared fixed
universe until NSE 500 membership history is built (SPEC §16 step 1).
Usage: python scripts/fetch_universe.py 2026-12-15
"""
import csv, json, sys, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
U = ROOT / "data/raw/universe"
PX = ROOT / "data/raw/prices_nse500"
HOTELS = {"INDHOTEL", "EIHOTEL", "LEMONTREE", "CHALET", "ITCHOTELS", "THELEELA"}   # already in data/raw/prices
IST = timezone(timedelta(hours=5, minutes=30))


def constituents(asof):
    with (U / f"ind_nifty500list_{asof}.csv").open(encoding="utf-8") as f:
        return [{k.strip(): v.strip() for k, v in r.items()} for r in csv.DictReader(f)]


def fno_symbols(asof):
    with (U / f"fo_mktlots_{asof}.csv").open(encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return {r[1].strip(): r[2].strip() for r in rows[1:] if len(r) > 2 and r[1].strip()}   # symbol -> current-month lot


def main(asof):
    U.mkdir(parents=True, exist_ok=True); PX.mkdir(parents=True, exist_ok=True)
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": "https://www.nseindia.com/"})
    for name, url in ((f"ind_nifty500list_{asof}.csv", "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"),
                      (f"fo_mktlots_{asof}.csv", "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv")):
        if not (U / name).exists():
            r = s.get(url, timeout=60); r.raise_for_status(); (U / name).write_bytes(r.content)
    cons = constituents(asof)
    assert len(cons) == 500, len(cons)

    # corporate actions, whole market, month by month (the API caps long ranges)
    ca_path = U / f"nse_corporate_actions_all_{asof}.json"
    if not ca_path.exists():
        s.get("https://www.nseindia.com/", timeout=30)
        rows, d, end = [], date(2019, 1, 1), date.fromisoformat(asof)
        while d <= end:
            nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
            u = (f"https://www.nseindia.com/api/corporates-corporateActions?index=equities"
                 f"&from_date={d:%d-%m-%Y}&to_date={min(nxt - timedelta(days=1), end):%d-%m-%Y}")
            for _ in range(3):
                try:
                    r = s.get(u, timeout=60)
                    if r.status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(3); s.get("https://www.nseindia.com/", timeout=30)
            assert r.status_code == 200, (u, r.status_code)
            rows += [[x["symbol"], x["isin"], x["exDate"], x["recDate"], x["subject"], x.get("series")] for x in r.json()]
            d = nxt; time.sleep(0.6)
        ca_path.write_text(json.dumps({"source": "https://www.nseindia.com/api/corporates-corporateActions (monthly)", "fetched_at": asof,
                                       "fields": ["symbol", "isin", "exDate", "recDate", "subject", "series"],
                                       "caBroadcastDate": "not provided -> announced_at NULL", "rows": rows}, indent=0), encoding="utf-8")

    # prices: Yahoo, batched
    import yfinance as yf
    yf.set_tz_cache_location(str(ROOT / "data/raw/.yf_cache"))
    todo = [c["Symbol"] for c in cons if c["Symbol"] not in HOTELS and not (PX / f"{c['Symbol']}.csv").exists()]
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
    return cons, failed


def load_db(con, asof):
    """NSE 500 closes -> price_daily (vendor_reported, own vintage). Hotels come from fetch_prices, not here."""
    import pandas as pd
    import yfinance as yf
    ft = PX / "_fetched_at.txt"
    if not ft.exists():
        return 0
    fetched = ft.read_text(encoding="utf-8").strip()
    vintage = f"{fetched}|yfinance {yf.__version__}"
    isin = {c["Symbol"]: c["ISIN Code"] for c in constituents(asof)}
    n = 0
    for f in sorted(PX.glob("*.csv")):
        sym = f.stem
        if sym not in isin:
            continue
        df = pd.read_csv(f)
        rows = [(isin[sym], f"{sym}.NS", "stock", r.date, r.Close, r._5, None if pd.isna(r.Volume) else float(r.Volume),
                 "vendor_reported", "yahoo", f"https://finance.yahoo.com/quote/{sym}.NS", f"{r.date}T15:30:00+05:30",
                 fetched, vintage, "unverified") for r in df.itertuples(index=False) if pd.notna(r.Close)]
        con.executemany("INSERT OR REPLACE INTO price_daily VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        n += len(rows)
    con.commit()
    return n


if __name__ == "__main__":
    cons, failed = main(sys.argv[1] if len(sys.argv) > 1 else "2026-12-15")
    have = len(list(PX.glob("*.csv")))
    print(f"constituents {len(cons)}; price files {have}; failed {len(failed)} {failed[:20]}")
    print(f"F&O underlyings {len(fno_symbols(sys.argv[1] if len(sys.argv) > 1 else '2026-12-15'))}")
