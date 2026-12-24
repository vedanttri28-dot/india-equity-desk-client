"""Open, high, low, close, volume and value of every share we follow or a fund holds, from NSE's own daily files.

  python scripts/ohlc.py update          read daily files not read yet into data/ohlc.db (derived, can be deleted and rebuilt)
  python scripts/ohlc.py daily           fetch the newest daily files first, then update (worker, weekdays 19:25)
  python scripts/ohlc.py selftest

Prices here are as traded (never adjusted). read() scales them with our stored close, which is back-adjusted for splits and bonuses, so a chart has
no false crash. Point in time: a session's file is public the same evening.
"""
import csv
import io
import re
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT, DB = ROOT / "data/raw/bhavcopy_cm", ROOT / "data/ohlc.db", ROOT / "data/research.db"
SCHEMA = """CREATE TABLE IF NOT EXISTS ohlc (isin TEXT NOT NULL, date TEXT NOT NULL, o REAL, h REAL, l REAL, c REAL, v REAL, val REAL, PRIMARY KEY (isin, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done (file TEXT PRIMARY KEY, date TEXT, rows INTEGER);"""


def day_of(name):
    m = re.search(r"cm(\d{2}[A-Z]{3}\d{4})bhav|_(\d{8})_F_", name)
    return (datetime.strptime(m[1], "%d%b%Y") if m[1] else datetime.strptime(m[2], "%Y%m%d")).date().isoformat() if m else None


def parse(text, day, isins):
    """One daily file -> rows for the wanted shares; the series with more volume wins when a share trades in two."""
    rd = csv.reader(io.StringIO(text))
    h = [x.strip() for x in next(rd)]
    col = lambda *n: next(h.index(x) for x in n if x in h)
    i, s = col("ISIN"), col("SERIES", "SctySrs")
    k = [col(*n) for n in (("OPEN", "OpnPric"), ("HIGH", "HghPric"), ("LOW", "LwPric"), ("CLOSE", "ClsPric"), ("TOTTRDQTY", "TtlTradgVol"), ("TOTTRDVAL", "TtlTrfVal"))]
    out = {}
    for r in rd:
        if len(r) <= max(k) or r[s].strip() not in ("EQ", "BE", "BZ"):
            continue
        a = isins.get(r[i].strip())
        if not a:
            continue
        v = [float(r[x] or 0) for x in k]
        if a not in out or v[4] > out[a][6]:
            out[a] = (a, day, *v)
    return list(out.values())


def wanted(con):
    ids = {i: i for (i,) in con.execute("SELECT isin FROM entity")}
    try:
        ids |= {i: i for (i,) in con.execute("SELECT DISTINCT isin FROM fund_position")}
    except sqlite3.OperationalError:
        pass
    return ids | {a: i for a, i in con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'old_isin'")}


def update():
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=60)
    ids = wanted(con)
    con.close()
    out = sqlite3.connect(OUT, timeout=60)
    out.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)
    done = {f for (f,) in out.execute("SELECT file FROM done")}
    n = rows = 0
    for f in sorted(RAW.glob("*/*.zip"), key=lambda p: day_of(p.name) or ""):
        d = day_of(f.name)
        if f.name in done or not d:
            continue
        z = zipfile.ZipFile(f)
        L = parse(z.read(z.namelist()[0]).decode("utf-8", "replace"), d, ids)
        out.executemany("INSERT OR REPLACE INTO ohlc VALUES (?,?,?,?,?,?,?,?)", L)
        out.execute("INSERT INTO done VALUES (?,?,?)", (f.name, d, len(L)))
        n += 1; rows += len(L)
        if n % 100 == 0:
            out.commit()
    out.commit()
    return {"files": n, "rows": rows, "through": out.execute("SELECT max(date) FROM ohlc").fetchone()[0]}


def read(con, isin, since="2019-01-01"):
    """[(date, open, high, low, close, volume)] on our adjusted scale; a day without a daily file has only its close."""
    px = con.execute("SELECT date, max(adj_close), max(volume) FROM price_daily WHERE entity = ? AND date >= ? AND adj_close > 0 GROUP BY date ORDER BY date", (isin, since)).fetchall()
    raw = {}
    if OUT.exists():
        o = sqlite3.connect(f"file:{OUT.as_posix()}?mode=ro", uri=True, timeout=10)
        raw = {r[0]: r[1:] for r in o.execute("SELECT date, o, h, l, c, v FROM ohlc WHERE isin = ? AND date >= ?", (isin, since))}
        o.close()
    if not px:
        return [(d, *r) for d, r in sorted(raw.items())]
    out = []
    for d, c, v in px:
        r = raw.get(d)
        if r and r[3] and r[1] >= r[2] > 0:
            f = c / r[3]
            out.append((d, r[0] * f, r[1] * f, r[2] * f, c, r[4] / f))          # volume on the same share count as the price
        else:
            out.append((d, None, None, None, c, v))
    return out


def _selftest():
    old = "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,\nAAA,EQ,10,12,9,11,11,10,100,1100,01-JAN-2020,5,INE000A01011,\nAAA,BE,10,12,9,11,11,10,5,55,01-JAN-2020,5,INE000A01011,\n"
    assert parse(old, "2020-01-01", {"INE000A01011": "X"}) == [("X", "2020-01-01", 10.0, 12.0, 9.0, 11.0, 100.0, 1100.0)]
    assert day_of("cm01JAN2020bhav.csv.zip") == "2020-01-01" and day_of("BhavCopy_NSE_CM_0_0_0_20261218_F_0000.csv.zip") == "2026-12-18"
    print("ohlc selftest ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        _selftest()
    elif cmd in ("update", "daily"):
        if cmd == "daily":
            sys.path.insert(0, str(ROOT / "scripts"))
            import price_audit
            print("fetched", price_audit.fetch_new())
        print(update())
    else:
        sys.exit(__doc__)
