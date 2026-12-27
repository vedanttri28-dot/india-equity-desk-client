"""Open, high, low, close, volume and value of every share we follow or a fund holds, from NSE's own daily files.

  python scripts/ohlc.py update          read daily files not read yet into data/ohlc.db (derived, can be deleted and rebuilt)
  python scripts/ohlc.py daily           fetch the newest daily files first, then update (worker, weekdays 19:25)
  python scripts/ohlc.py selftest

Prices here are as traded (never adjusted). read() puts them on today's share count, so a chart has no false crash: with our stored close, which is
already adjusted, or, for a share outside the Nifty 500, with the splits, bonuses and dividends in NSE's own corporate-action lists (table action).
Point in time: a session's file is public the same evening; an action counts from its ex-date.
"""
import csv
import io
import json
import re
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT, DB = ROOT / "data/raw/bhavcopy_cm", ROOT / "data/ohlc.db", ROOT / "data/research.db"
SCHEMA = """CREATE TABLE IF NOT EXISTS ohlc (isin TEXT NOT NULL, date TEXT NOT NULL, o REAL, h REAL, l REAL, c REAL, v REAL, val REAL, PRIMARY KEY (isin, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done (file TEXT PRIMARY KEY, date TEXT, rows INTEGER);
CREATE TABLE IF NOT EXISTS known (isin TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS action (isin TEXT NOT NULL, date TEXT NOT NULL, symbol TEXT, factor REAL, cash REAL, text TEXT NOT NULL, PRIMARY KEY (isin, date, text)) WITHOUT ROWID;"""
CASH = re.compile(r"dividend\s*-?\s*r[se]\.?\s*(\d+(?:\.\d+)?|\.\d+)", re.I)


def one_share(code, ids):
    """The code our tables use for this one. A split gives an equity share a new ISIN: its first nine characters (company, share class) stay, the last three change."""
    return ids.get(code) or (ids.get(code[:9]) if code[:3] == "INE" and code[7:9] == "01" else None)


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
        a = one_share(r[i].strip(), isins)
        if not a:
            continue
        v = [float(r[x] or 0) for x in k]
        if a not in out or v[4] > out[a][6]:
            out[a] = (a, day, *v)
    return list(out.values())


def wanted(con):
    """Any code of a share -> the code our tables use: the one in the Nifty 500 list, else the first one a fund's file printed."""
    ids = {i: i for (i,) in con.execute("SELECT isin FROM entity")}
    ids |= {a: i for a, i in con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'old_isin'")}
    for i in [*ids.values()]:
        if i[:3] == "INE" and i[7:9] == "01":
            ids.setdefault(i[:9], i)
    try:
        held = [i for i, _ in con.execute("SELECT isin, min(period) FROM fund_position GROUP BY isin ORDER BY 2, 1")]
    except sqlite3.OperationalError:
        held = []
    share = lambda i: i[:3] == "INE" and i[7:9] == "01"
    fam = {}
    for i in filter(share, held):
        fam.setdefault(i[:9], []).append(i)
    for k, L in fam.items():
        if len(L) > 1 and con.execute(f"SELECT 1 FROM fund_position WHERE isin IN ({','.join('?' * len(L))}) AND superseded_by IS NULL GROUP BY house, scheme, period HAVING count(DISTINCT isin) > 1 LIMIT 1", L).fetchone():
            ids[k] = None                                                      # one portfolio holds both: two different shares, never joined
    for i in held:
        if i not in ids:
            ids[i] = (ids.setdefault(i[:9], i) if share(i) else None) or i
    return {k: v for k, v in ids.items() if v}


def factor_of(text):
    """NSE's words for an action -> what a price before the ex-date is multiplied by (10 to 2 = 0.2, bonus 1:1 = 0.5, 1 to 10 = 10). None for anything else."""
    t = re.sub(r"\s+", " ", text or "")
    if re.search(r"ncrps|debenture|preference|ncd", t, re.I):                    # a bonus paid in other paper leaves the share count alone
        return None
    m = re.search(r"(?:split|sub-?\s?division|consolidation).*?r[se]\.?\s*(\d+(?:\.\d+)?)\D+?r[se]\.?\s*(\d+(?:\.\d+)?)", t, re.I)
    b = re.search(r"bonus\s*-?\s*(\d+)\s*:\s*(\d+)", t, re.I)
    f = (float(m[2]) / float(m[1]) if m and float(m[1]) and float(m[2]) else 1) * (int(b[2]) / (int(b[1]) + int(b[2])) if b else 1)
    return f if f != 1 else None


def actions(ids):
    """[(isin, ex-date, symbol, factor, rupees a share, text)] from every corporate-action list on disk."""
    out = {}
    for f in sorted((ROOT / "data/raw/universe").glob("nse_corporate_actions_all_*.json")):
        for s, i, ex, _, t, *_ in json.loads(f.read_text(encoding="utf-8"))["rows"]:
            out[i, ex, t.strip()] = s
    for f in sorted((ROOT / "data/raw/catalysts").glob("*/corporate_actions_*.json")):
        j = json.loads(f.read_text(encoding="utf-8"))
        for r in j if isinstance(j, list) else j.get("data") or []:
            out[r.get("isin") or "", r.get("exDate") or "", (r.get("subject") or "").strip()] = r.get("symbol")
    rows = {}
    for (i, ex, t), s in out.items():
        a = one_share(i, ids)
        f, cash = factor_of(t), sum(map(float, CASH.findall(t)))
        if a and re.match(r"\d\d-\w{3}-\d{4}$", ex) and (f or cash):
            d = datetime.strptime(ex, "%d-%b-%Y").date().isoformat()
            rows[a, d, t] = (a, d, s, f, cash or None, t)
    return list(rows.values())


def lines(f, ids):
    z = zipfile.ZipFile(f)
    return parse(z.read(z.namelist()[0]).decode("utf-8", "replace"), day_of(f.name), ids)


def update():
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=60)
    ids = wanted(con)
    con.close()
    out = sqlite3.connect(OUT, timeout=60)
    out.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)
    done = {f for (f,) in out.execute("SELECT file FROM done")}
    for a, in out.execute("SELECT DISTINCT isin FROM ohlc").fetchall():           # rows stored before a new code was known to be the same share
        if (i := one_share(a, ids)) and i != a:
            out.execute("UPDATE OR IGNORE ohlc SET isin = ? WHERE isin = ?", (i, a))
            out.execute("DELETE FROM ohlc WHERE isin = ?", (a,))
    L = actions(ids)
    if L:
        out.execute("DELETE FROM action")
        out.executemany("INSERT OR REPLACE INTO action VALUES (?,?,?,?,?,?)", L)
    known = {i for i, in out.execute("SELECT isin FROM known")}
    fresh = {a: i for a, i in ids.items() if i not in known}                       # a share a fund bought for the first time: its history is in the files already read
    n = rows = 0
    for f in sorted(RAW.glob("*/*.zip"), key=lambda p: day_of(p.name) or ""):
        d = day_of(f.name)
        if not d or f.name in done and not fresh:
            continue
        L = lines(f, fresh if f.name in done else ids)
        out.executemany("INSERT OR REPLACE INTO ohlc VALUES (?,?,?,?,?,?,?,?)", L)
        if f.name not in done:
            out.execute("INSERT INTO done VALUES (?,?,?)", (f.name, d, len(L)))
        n += 1; rows += len(L)
        if n % 100 == 0:
            out.commit()
    out.executemany("INSERT OR IGNORE INTO known VALUES (?)", {(i,) for i in ids.values()})
    out.commit()
    return {"files": n, "rows": rows, "new shares": len(set(fresh.values())), "through": out.execute("SELECT max(date) FROM ohlc").fetchone()[0]}


def acts(o, isin):
    """[(ex-date, factor, rupees)] of one share, oldest first."""
    try:
        return [r for r in o.execute("SELECT date, factor, cash FROM action WHERE isin = ? ORDER BY date", (isin,))]
    except sqlite3.OperationalError:                                               # a price file made before the table existed
        return []


def adjust(rows, L):
    """[(date, o, h, l, c, v)] as traded -> the same days on the newest share count and without the drop a dividend makes. An action the price does not show is left out."""
    k, share, by = [1.0] * (len(rows) + 1), [1.0] * (len(rows) + 1), {}
    for d, f, cash in L:                                                           # a split and a bonus on one day are one change of the share count
        a, b = by.get(d, (1.0, 0.0))
        by[d] = (a * (f or 1), b + (cash or 0))
    for d, (f, cash) in sorted(by.items()):
        j = next((n for n, r in enumerate(rows) if r[0] >= d), 0)
        if not j or not rows[j][4] or not rows[j - 1][4]:
            continue
        x = 1.0
        if f != 1 and 0.6 < rows[j][4] / (rows[j - 1][4] * f) < 1.6:
            x = f
            share[j] *= f
        if cash and cash < 0.4 * rows[j - 1][4]:
            x *= 1 - cash / rows[j - 1][4]
        k[j] *= x
    out, a, s = [], 1.0, 1.0
    for n in range(len(rows) - 1, -1, -1):
        a, s = a * k[n + 1], s * share[n + 1]
        d, o, h, l, c, v = rows[n]
        out.append((d, *(None if p is None else p * a for p in (o, h, l, c)), v / s if v else v))
    return out[::-1]


def resplits(d0, d1, by="isin"):
    """isin (or symbol) -> (how many shares one became after d0 and up to d1, [(ex-date, NSE's words)]), for every share that changed."""
    out = {}
    if OUT.exists():
        o = sqlite3.connect(f"file:{OUT.as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            for i, d, f, t in o.execute(f"SELECT {'symbol' if by == 'symbol' else 'isin'}, date, factor, text FROM action WHERE date > ? AND date <= ? AND factor IS NOT NULL ORDER BY date", (d0, d1)):
                n, L = out.get(i, (1.0, []))
                out[i] = (n / f, L + [(d, t)])
        except sqlite3.OperationalError:                                           # a price file made before the table existed
            pass
        finally:
            o.close()
    return out


def read(con, isin, since="2019-01-01"):
    """[(date, open, high, low, close, volume)] on our adjusted scale; a day without a daily file has only its close."""
    px = con.execute("SELECT date, max(adj_close), max(volume) FROM price_daily WHERE entity = ? AND date >= ? AND adj_close > 0 GROUP BY date ORDER BY date", (isin, since)).fetchall()
    raw, L = {}, []
    if OUT.exists():
        o = sqlite3.connect(f"file:{OUT.as_posix()}?mode=ro", uri=True, timeout=10)
        raw = {r[0]: r[1:] for r in o.execute("SELECT date, o, h, l, c, v FROM ohlc WHERE isin = ? AND date >= ?", (isin, since))}
        L = [] if px else acts(o, isin)
        o.close()
    if not px:
        return adjust([(d, *r) for d, r in sorted(raw.items())], L)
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
    assert parse(old, "2020-01-01", {"INE000A01": "X"}) == [("X", "2020-01-01", 10.0, 12.0, 9.0, 11.0, 100.0, 1100.0)]       # a new code after a split is still the same share
    assert one_share("INE000A07011", {"INE000A07": "X"}) is None and one_share("IN9155A01020", {"IN9155A01": "X"}) is None      # a bond or a differential share is not
    for t, f in (("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share", .2), ("Bonus 3:1", .25), ("Bonus 1:1", .5), ("Bonus 1:2", 2 / 3), ("Face Value Split (Sub-Division) - From Rs 5 /- Per Share To Re 1/- Per Share", .2),
                 ("Consolidation Of Equity Shares From Re 1 Per Share To Rs 10 Per Share", 10.0), ("Scheme Of Arrangement - Bonus Ncrps 4:1", None), ("Dividend - Rs 5 Per Share", None)):
        assert factor_of(t) == f or abs((factor_of(t) or 0) - (f or 9)) < 1e-9, (t, factor_of(t))
    assert [float(x) for x in CASH.findall("Interim Dividend - Rs 2.50 Per Share/Special Dividend - Re 1 Per Share")] == [2.5, 1.0]
    day = lambda n, c, v=100.0: (f"2026-01-{n:02d}", c, c, c, c, v)
    r = adjust([day(1, 1000.0), day(2, 1010.0), day(3, 205.0), day(4, 200.0)], [("2026-01-03", .2, None)])                       # 10 to 2: 1010 becomes 202, so the ex-date is +1.5%, not -80%
    assert [round(x[4], 2) for x in r] == [200.0, 202.0, 205.0, 200.0] and [x[5] for x in r] == [500.0, 500.0, 100.0, 100.0], r
    r = adjust([day(1, 400.0), day(2, 100.0), day(5, 51.0)], [("2026-01-02", .25, None), ("2026-01-04", .5, None)])              # two of them, the second on a closed day
    assert [round(x[4], 2) for x in r] == [50.0, 50.0, 51.0], r
    r = adjust([day(1, 100.0), day(2, 95.0)], [("2026-01-02", None, 5.0)])                                                      # a dividend of 5 is not a fall of 5%
    assert [round(x[4], 2) for x in r] == [95.0, 95.0], r
    assert adjust([day(1, 100.0), day(2, 99.0)], [("2026-01-02", .5, None)])[0][4] == 100.0                                    # the price never moved: the split did not happen that day
    r = adjust([day(1, 248.6), day(2, 29.83)], [("2026-01-02", .2, None), ("2026-01-02", .5, None)])                           # Fineotex, 31 Oct 2025: a bonus and a split on one day
    assert round(100 * (r[1][4] / r[0][4] - 1), 1) == 20.0, r
    assert adjust([], [("2026-01-02", .5, None)]) == [] and adjust([day(3, 9.0)], [("2026-01-02", .5, None)]) == [day(3, 9.0)]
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
