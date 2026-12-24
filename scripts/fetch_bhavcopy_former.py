"""Exchange closes for past NIFTY 500 members that Yahoo no longer serves (T024: delisted / merged names).

Source: NSE CM bhavcopy archives, one zip per session (official exchange closes, include ISIN):
  to 2024-07-05  https://nsearchives.nseindia.com/content/historical/EQUITIES/<YYYY>/<MON>/cm<DD><MON><YYYY>bhav.csv.zip
  from 2024-07-08 https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_<YYYYMMDD>_F_0000.csv.zip
Raw zips kept in data/raw/bhavcopy_cm/<YYYY>/ (resumable). Sessions = NIFTY50 dates in price_daily within the union of the
target symbols' membership spans. Only series EQ/BE rows of target symbols are kept.
adj_close: close x cumulative split/bonus factor from NSE corporate actions (ex-date), dividends NOT adjusted -> verification
'inferred' (close itself is the exchange print). Loaded into price_daily_former (source 'nse_bhavcopy').
Usage: python scripts/fetch_bhavcopy_former.py fetch | load
"""
import csv, io, json, re, sqlite3, sys, time, zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
RAW = ROOT / "data/raw/bhavcopy_cm"
OUT = ROOT / "data/processed/bhav_former.csv"
NEW_FMT = date(2024, 7, 8)
IST = timezone(timedelta(hours=5, minutes=30))


def targets(con):
    return {s: (a, b) for s, a, b in con.execute("""SELECT f.symbol, min(m.from_date), max(m.to_date) FROM former_member f
                 JOIN index_membership m ON m.symbol = f.symbol WHERE f.has_prices = 0 GROUP BY f.symbol""")}


def url(d):
    if d >= NEW_FMT:
        return f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    m = d.strftime("%b").upper()
    return f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{d.year}/{m}/cm{d:%d}{m}{d.year}bhav.csv.zip"


def rows_of(d, raw, want):
    """[(symbol, isin, date, close, volume)] for wanted symbols, EQ/BE series, both file formats."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    out = []
    for r in csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8", "replace"))):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        sym = r.get("SYMBOL") or r.get("TckrSymb")
        ser = r.get("SERIES") or r.get("SctySrs")
        if sym in want and ser in ("EQ", "BE"):
            out.append((sym, r.get("ISIN") or r.get("ISIN"), d.isoformat(), float(r.get("CLOSE") or r.get("ClsPric")),
                        float(r.get("TOTTRDQTY") or r.get("TtlTradgVol") or 0)))
    return out


def fetch():
    from fetch_quarterly import session
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    tg = targets(con)
    lo, hi = min(a for a, _ in tg.values()), max(b for _, b in tg.values())
    days = [date.fromisoformat(d) for (d,) in con.execute("SELECT DISTINCT date FROM price_daily WHERE entity = 'NIFTY50' AND date BETWEEN ? AND ? ORDER BY date", (lo, hi))]
    s, got, miss = session(), 0, []
    for d in days:
        f = RAW / str(d.year) / url(d).rsplit("/", 1)[1]
        if f.exists():
            continue
        try:
            r = s.get(url(d), timeout=60)
        except Exception as e:
            miss.append((d.isoformat(), type(e).__name__)); time.sleep(10); s = session(); continue
        if r.status_code != 200 or r.content[:2] != b"PK":
            miss.append((d.isoformat(), r.status_code)); time.sleep(1); continue
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(r.content); got += 1
        time.sleep(0.6)
    (RAW / "_missing.json").write_text(json.dumps(miss), encoding="utf-8")
    print(f"sessions {len(days)}, fetched now {got}, missing {len(miss)} {miss[:5]}")


def subject_factor(subj):
    """NSE action text -> what a pre-ex close is multiplied by (split 10->2 => 0.2; bonus 1:1 => 0.5); None for anything else."""
    m = re.search(r"split.*?rs\.?\s*(\d+(?:\.\d+)?)\D+?(?:rs\.?|re\.?)\s*(\d+(?:\.\d+)?)", subj, re.I)
    b = re.search(r"bonus\s*-?\s*(\d+)\s*:\s*(\d+)", subj, re.I)
    if m and float(m.group(1)) > float(m.group(2)):
        return float(m.group(2)) / float(m.group(1))
    return int(b.group(2)) / (int(b.group(1)) + int(b.group(2))) if b else None


def split_factors(sym):
    """[(ex_date, factor)] where a pre-ex close must be multiplied by factor (split 10->2 => 0.2; bonus 1:1 => 0.5)."""
    ca = json.loads(sorted((ROOT / "data/raw/universe").glob("nse_corporate_actions_all_*.json"))[-1].read_text(encoding="utf-8"))["rows"]
    out = []
    for s, _isin, ex, _rec, subj, *_ in ca:
        if s != sym or not ex:
            continue
        fac = subject_factor(subj)
        if fac:
            out.append((datetime.strptime(ex, "%d-%b-%Y").date().isoformat(), fac))
    return out


def load(con):
    tg = targets(con)
    keep = []
    for f in sorted(RAW.glob("*/*.zip")):
        m = re.search(r"cm(\d{2})([A-Z]{3})(\d{4})bhav|_(\d{8})_F_", f.name)
        d = datetime.strptime(m.group(1) + m.group(2) + m.group(3), "%d%b%Y").date() if m.group(1) else datetime.strptime(m.group(4), "%Y%m%d").date()
        keep += [r for r in rows_of(d, f.read_bytes(), tg) if tg[r[0]][0] <= r[2] <= tg[r[0]][1]]
    fetched = datetime.now(IST).isoformat(timespec="seconds")
    vint = f"{fetched}|nse bhavcopy archive"
    con.execute("DELETE FROM price_daily_former WHERE source = 'nse_bhavcopy'")
    n = 0
    by = {}
    for r in keep:
        by.setdefault(r[0], []).append(r)
    for sym, rs in by.items():
        fac = split_factors(sym)
        isin = con.execute("SELECT isin FROM former_member WHERE symbol = ?", (sym,)).fetchone()[0] or rs[-1][1]
        out = []
        for _s, _i, d, c, v in sorted(rs, key=lambda x: x[2]):
            k = 1.0
            for ex, f_ in fac:
                if d < ex:
                    k *= f_
            out.append((isin, f"{sym} (NSE)", "stock_former", d, c, c * k, v, "exchange_reported", "nse_bhavcopy", url(date.fromisoformat(d)),
                        f"{d}T15:30:00+05:30", fetched, vint, "inferred"))
        con.executemany("INSERT OR REPLACE INTO price_daily_former VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
        con.execute("UPDATE former_member SET has_prices = 1, first_price = ?, last_price = ?, isin = coalesce(isin, ?) WHERE symbol = ?",
                    (out[0][3], out[-1][3], isin, sym))
        n += len(out)
    con.commit()
    return len(by), n


def _selftest():
    assert url(date(2020, 1, 2)).endswith("/2020/JAN/cm02JAN2020bhav.csv.zip")
    assert url(date(2024, 7, 8)).endswith("BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip")
    old = "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,\nHDFC,EQ,1,1,1,2466.4,1,1,1701396,1,02-JAN-2020,1,INE001A01036,\nHDFC,N1,1,1,1,9,1,1,1,1,02-JAN-2020,1,X,\n"
    b = io.BytesIO(); zipfile.ZipFile(b, "w").writestr("x.csv", old)
    assert rows_of(date(2020, 1, 2), b.getvalue(), {"HDFC"}) == [("HDFC", "INE001A01036", "2020-01-02", 2466.4, 1701396.0)]


if __name__ == "__main__":
    _selftest()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if cmd == "fetch":
        fetch()
    else:
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
        print("symbols, rows:", load(con))
        r = con.execute("SELECT count(*), sum(has_prices) FROM former_member").fetchone()
        print(f"former members {r[0]}, with prices {r[1]} ({r[1] / r[0]:.1%})")
