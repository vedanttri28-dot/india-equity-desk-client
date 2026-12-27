"""End-of-day incremental refresh (run by the worker after 18:30 IST; resumable, idempotent).

1. Yahoo closes for every NSE 500 stock + hotel/driver series, last 10 calendar days -> data/raw/prices_daily/<run_ts>.csv
   (long format, raw as fetched). Rows newer than what price_daily holds are appended with this batch's vintage.
   If the overlap disagrees with stored adj_close by > 0.5% (a split/bonus/rights back-adjustment), the full history is
   re-fetched into the same batch and replaces that entity's rows; old/new ratio logged to data/raw/prices_daily/_revisions.jsonl.
2. NSE ind_close_all archive for the newest sessions -> index_daily.
4. ECB reference rates (frankfurter.dev, base USD; same currencies as the raw file): missing days appended to
   data/raw/macro/frankfurter_USD_2019_2026.json (init_db rebuilds from it) and to macro_series. USD/INR shock detection
   for briefings and forward registration uses this series (Yahoo USDINR daily changes are contaminated, 2026-12-16).
3. NSE provisional FII/DII cash flows (fiidiiTradeReact) -> macro_series FII_NET_CR / DII_NET_CR (announced_at = first seen).
Usage: python scripts/refresh_daily.py            (load_increments(con) is also called by init_db so rebuilds keep them)
"""
import csv, io, json, sqlite3, sys, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
IST = timezone(timedelta(hours=5, minutes=30))
OUT = ROOT / "data/raw/prices_daily"
COLS = ["entity", "ticker", "kind", "date", "close", "adj_close", "volume", "fetched_at", "full_history"]


def targets(con):
    t = {f"{a}.NS": (isin, "stock") for a, isin in con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'")}
    from fetch_prices import UNIVERSE
    t.update({tk: (key, kind) for tk, (key, kind) in UNIVERSE.items()})
    return t


def capital_actions(con, start):
    """{isin: {ex_date: [factor, ...]}} for splits and bonuses going ex on or after start (NSE, catalyst_calendar)."""
    from fetch_bhavcopy_former import subject_factor
    out = {}
    for isin, d, desc in con.execute("SELECT isin, event_date, description FROM catalyst_calendar WHERE kind LIKE 'ex_date:%' AND event_date >= ?", (start,)):
        f = subject_factor(desc or "")
        if f:
            out.setdefault(isin, {}).setdefault(d, []).append(f)
    return out


def unadjusted_from(series, actions):
    """series [(date, adj close)] oldest first -> the first ex-date Yahoo has not (fully) back-adjusted for, else None.
    The ex-date move is compared with the smallest action that day, so half of a double action (BOSCHLTD 2026-12-23:
    split 10->2 and bonus 3:1, 20x together) is caught too. An unadjusted bar would be a false crash in every one-time score."""
    for ex in sorted(actions):
        pre, post = [c for d, c in series if d < ex], [c for d, c in series if d >= ex]
        if pre and post and post[0] / pre[-1] < max(actions[ex]) ** 0.5:
            return ex
    return None


def fetch_prices(con, days=10, kinds=None):
    import pandas as pd
    import yfinance as yf
    yf.set_tz_cache_location(str(ROOT / "data/raw/.yf_cache"))
    OUT.mkdir(parents=True, exist_ok=True)
    tg = {k: v for k, v in targets(con).items() if kinds is None or v[1] in kinds}
    now = datetime.now(IST).isoformat(timespec="seconds")
    start = (date.today() - timedelta(days=days)).isoformat()
    last = dict(con.execute("SELECT entity || '|' || date, adj_close FROM price_daily WHERE date >= ?", (start,)).fetchall())
    rows, revised, tks = [], [], list(tg)
    acts = capital_actions(con, start)
    for i in range(0, len(tks), 80):
        chunk = tks[i:i + 80]
        for attempt in range(3):
            try:
                df = yf.download(chunk, start=start, auto_adjust=False, actions=False, group_by="ticker", threads=True, progress=False)
                break
            except Exception:
                time.sleep(5 * (attempt + 1))
        else:
            continue
        for tk in chunk:
            try:
                x = df[tk].dropna(subset=["Close"])
            except KeyError:
                continue
            ent, kind = tg[tk]
            nowi = datetime.now(IST)                   # never store an unfinished bar
            if kind in ("stock", "index"):             # NSE closes 15:30 IST
                last_ok = nowi.date() - timedelta(days=0 if nowi.hour >= 16 else 1)
            else:                                      # an overseas session dated D ends around 03:30 IST on D+1
                last_ok = nowi.date() - timedelta(days=1 if nowi.hour >= 4 else 2)
            x = x[[d.date() <= last_ok for d in x.index]]
            full = False
            for d, r in x.iterrows():
                old = last.get(f"{ent}|{d.date()}")
                if old and r["Adj Close"] and abs(r["Adj Close"] / old - 1) > 0.005:
                    full = True; break
            if full:                                   # vendor back-adjusted history: take the whole series again
                h = yf.Ticker(tk).history(start="2019-01-01", auto_adjust=False, actions=False).dropna(subset=["Close"])
                h.index = h.index.tz_localize(None)
                h = h[[d.date() <= last_ok for d in h.index]]       # the reload must not bring today's unfinished bar back in
                revised.append({"entity": ent, "ticker": tk, "seen_at": now})
                x = h
            hold = unadjusted_from([(str(d.date()), r["Adj Close"]) for d, r in x.iterrows()], acts.get(ent, {}))
            if hold:                                   # bars from the ex-date on wait until Yahoo adjusts; the next runs pick them up
                print(f"held {tk} from {hold}: Yahoo has not adjusted for the split/bonus yet")
                x = x[[str(d.date()) < hold for d in x.index]]
            for d, r in x.iterrows():
                rows.append([ent, tk, kind, str(d.date()), r["Close"], r["Adj Close"], None if pd.isna(r["Volume"]) else float(r["Volume"]), now, int(full)])
        time.sleep(1)
    p = OUT / f"{now[:19].replace(':', '')}.csv"
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS); w.writerows(rows)
    if revised:
        with (OUT / "_revisions.jsonl").open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in revised)
    return p, len(rows), len(revised)


def unfinished(kind, day, fetched_at):
    """True when a bar was fetched before its own session ended: NSE by 16:00 IST that day, every overseas series by 04:00 IST the next."""
    return fetched_at < (day + "T16:00" if kind in ("stock", "index") else (date.fromisoformat(day) + timedelta(days=1)).isoformat() + "T04:00")


def stale_dates(rows):
    """Dates on which Yahoo repeated the previous day for (almost) every stock: zero volume in >= 90% of >= 50 bars. Seen on an
    exchange holiday (2026-01-15) and on a session Yahoo never filled (2025-03-18). Such a day would count as a session."""
    n = {}
    for r in rows:
        if r["kind"] == "stock":
            a = n.setdefault(r["date"], [0, 0]); a[0] += 1; a[1] += not float(r["volume"] or 0)
    return {d for d, (k, z) in n.items() if k >= 50 and z >= 0.9 * k}


def load_increments(con):
    """Apply every batch in order. New dates are appended; a full_history batch replaces that entity's rows; a stored bar
    that was fetched before its own session ended is replaced by the first finished one, and an unfinished bar is never loaded."""
    import yfinance as yf
    n = 0
    for p in sorted(OUT.glob("*.csv")):
        rows = [r for r in csv.DictReader(p.open(encoding="utf-8")) if not unfinished(r["kind"], r["date"], r["fetched_at"])]
        for ent in {r["entity"] for r in rows if r["full_history"] == "1"}:
            con.execute("DELETE FROM price_daily WHERE entity = ?", (ent,))
        have = dict(con.execute("SELECT entity, max(date) FROM price_daily GROUP BY entity").fetchall())
        early = {(e, d) for e, k, d, f in con.execute("SELECT entity, kind, date, fetched_at FROM price_daily WHERE fetched_at < date(date, '+1 day') || 'T04:00'") if unfinished(k, d, f)}
        fixed = {(r["entity"], r["date"]) for r in rows} & early
        con.executemany("DELETE FROM price_daily WHERE entity = ? AND date = ?", sorted(fixed))
        stale = stale_dates(rows)
        new = [r for r in rows if r["date"] not in stale and (r["full_history"] == "1" or r["date"] > have.get(r["entity"], "") or (r["entity"], r["date"]) in fixed)]
        con.executemany("INSERT OR REPLACE INTO price_daily VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        [(r["entity"], r["ticker"], r["kind"], r["date"], float(r["close"]), float(r["adj_close"]),
                          float(r["volume"]) if r["volume"] else None, "vendor_reported", "yahoo", f"https://finance.yahoo.com/quote/{r['ticker']}",
                          f"{r['date']}T15:30:00+05:30" if r["kind"] in ("stock", "index") else f"{r['date']}T23:59:00+05:30",
                          r["fetched_at"], f"{r['fetched_at']}|yfinance {yf.__version__}|daily", "unverified") for r in new])
        n += len(new)
    apply_fixes(con)
    fill_index_gaps(con)            # a replaced history drops the closes filled from NSE; put them back before anyone can read the hole (commits)
    return n


FIXES = ROOT / "data/processed/price_fixes.csv"


def apply_fixes(con):
    """Put NSE's close where Yahoo's history is wrong (scripts/price_audit.py). The scale comes from a good day of the same stock, so later
    splits carry through, and a second run changes nothing."""
    n = 0
    for r in csv.DictReader(FIXES.open(encoding="utf-8")) if FIXES.exists() else ():
        ref = con.execute("SELECT close FROM price_daily WHERE entity = ? AND date = ?", (r["isin"], r["ref_date"])).fetchone()
        old = con.execute("SELECT close, source FROM price_daily WHERE entity = ? AND date = ?", (r["isin"], r["date"])).fetchone()
        if not ref or not old:
            continue
        k = ref[0] / float(r["ref_nse_close"])
        new = float(r["nse_close"]) * k
        if old[1] == "nse bhavcopy fix" and abs(old[0] / new - 1) < 1e-6:
            continue
        n += con.execute("""UPDATE price_daily SET adj_close = adj_close * ? / close, close = ?, volume = ?, source_type = 'exchange', source = 'nse bhavcopy fix', verification = 'inferred'
                            WHERE entity = ? AND date = ?""", (new, new, float(r["nse_volume"]) / k, r["isin"], r["date"])).rowcount
    return n


NSE_INDEX = {"NIFTY50": ("^NSEI", "Nifty 50"), "NIFTY500": ("^CRSLDX", "Nifty 500"), "NIFTYSMALLCAP250": ("NIFTYSMLCAP250.NS", "Nifty Smallcap 250"), "INDIAVIX": ("^INDIAVIX", "India VIX")}
FILL_AFTER = "2019-01-01"      # older gaps too since 2026-12-19: one was a Budget session, 2025-02-01 (outputs/data_fix_impact_2026-12-19.md)


def fill_index_gaps(con):
    """Yahoo leaves the Nifty 500 out on some sessions (the last four sessions held on a 1 January: 2021, 2024, 2025, 2026). Take NSE's own close for a
    session that has stock bars but no index bar, so benchmark returns have no hole."""
    n = 0
    for ent, (tick, name) in NSE_INDEX.items():
        n += con.execute("""INSERT INTO price_daily SELECT ?, ?, 'index', i.date, i.close, i.close, NULL, 'exchange', 'nse ind_close_all', 'https://nsearchives.nseindia.com/content/indices/',
                            i.date || 'T15:30:00+05:30', i.date || 'T18:00:00+05:30', i.source_file, 'verified' FROM index_daily i
                            WHERE i.index_name = ? AND i.date > ? AND i.close > 0 AND NOT EXISTS (SELECT 1 FROM price_daily p WHERE p.entity = ? AND p.date = i.date)
                            AND (SELECT count(*) FROM price_daily p WHERE p.kind = 'stock' AND p.date = i.date) > 0""", (ent, tick, name, FILL_AFTER, ent)).rowcount
    con.commit()
    return n


def refresh_indices(con):
    import fetch_index_history as F
    got, _ = F.fetch(date.today().isoformat(), (date.today() - timedelta(days=10)).isoformat())
    rows = F.build()
    since = (date.today() - timedelta(days=45)).isoformat()                     # by day and name, not by day alone: NSE adds the bond indices to a file hours after the share indices
    have = set(con.execute("SELECT date, index_name FROM index_daily WHERE date >= ?", (since,)))
    new = [r for r in rows if r[0] >= since and (r[0], r[1]) not in have]
    con.executemany("INSERT OR REPLACE INTO index_daily VALUES (?,?,?,?,?,?,?,?,?)", [(*r, datetime.now(IST).isoformat(timespec="seconds")) for r in new])
    con.commit()
    return got, len(new), fill_index_gaps(con)


def store_fii_dii(con, payload, seen_at):
    """first-seen rule: a (series, date) already stored keeps its value; NSE may revise later."""
    n = 0
    for x in payload:
        sid = "FII_NET_CASH" if x["category"].startswith("FII") else "DII_NET_CASH"
        d = datetime.strptime(x["date"], "%d-%b-%Y").date().isoformat()
        if con.execute("SELECT 1 FROM macro_series WHERE series_id = ? AND period = ?", (sid, d)).fetchone():
            continue
        con.execute("""INSERT INTO macro_series (series_id, period, value, unit, layer, source_type, source, source_url, as_of, announced_at, fetched_at, verification)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (sid, d, float(x["netValue"]), "INR cr", "B", "exchange", "NSE provisional FII/DII cash",
                                                          "https://www.nseindia.com/api/fiidiiTradeReact", d, seen_at, seen_at, "verified"))
        n += 1
    return n


def load_fii_dii_raw(con):
    """init_db: replay every saved NSE response in fetch order (file name = IST fetch time) -> same rows as the live job."""
    n = 0
    for f in sorted((ROOT / "data/raw/fii_dii").glob("*.json")):
        t = f.stem                                     # e.g. 2026-12-16T000741
        seen = f"{t[:13]}:{t[13:15]}:{t[15:17]}+05:30"
        n += store_fii_dii(con, json.loads(f.read_text(encoding="utf-8")), seen)
    return n


def fii_dii(con):
    import requests
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": "https://www.nseindia.com/reports/fii-dii"})
    s.get("https://www.nseindia.com/", timeout=30); time.sleep(1)
    r = s.get("https://www.nseindia.com/api/fiidiiTradeReact", timeout=30); r.raise_for_status()
    now = datetime.now(IST).isoformat(timespec="seconds")
    raw = ROOT / "data/raw/fii_dii"; raw.mkdir(parents=True, exist_ok=True)
    (raw / f"{now[:19].replace(':', '')}.json").write_text(r.text, encoding="utf-8")
    n = store_fii_dii(con, r.json(), now)
    con.commit()
    return n


def large_deals(con):
    """NSE bulk/block/short-sale snapshot (latest session only) -> large_deal. announced_at = first seen.
    Older days, and any day this list misses, come from NSE's archive: fetch_deals.py."""
    import requests
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json",
                                              "Referer": "https://www.nseindia.com/report-detail/display-bulk-and-block-deals"})
    s.get("https://www.nseindia.com/", timeout=30); time.sleep(1)
    r = s.get("https://www.nseindia.com/api/snapshot-capital-market-largedeal", timeout=30); r.raise_for_status()
    now = datetime.now(IST).isoformat(timespec="seconds")
    raw = ROOT / "data/raw/large_deals"; raw.mkdir(parents=True, exist_ok=True)
    f = raw / f"{now[:19].replace(':', '')}.json"; f.write_text(r.text, encoding="utf-8")
    isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    rows = []
    for key, kind in (("BULK_DEALS_DATA", "bulk"), ("BLOCK_DEALS_DATA", "block"), ("SHORT_DEALS_DATA", "short")):
        for x in r.json().get(key) or []:
            d = datetime.strptime(x["date"], "%d-%b-%Y").date().isoformat()
            num = lambda v: float(str(v).replace(",", "")) if v not in (None, "", "-") else None
            rows.append((d, kind, x["symbol"], isin.get(x["symbol"]), x.get("clientName"), x.get("buySell"), num(x.get("qty")), num(x.get("watp")), now, f.name))
    before = con.total_changes
    con.executemany("INSERT OR IGNORE INTO large_deal VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    return con.total_changes - before


def _selftest():
    bosch = {"2026-12-23": [0.2, 0.25]}
    pre = [("2026-12-21", 59000.0), ("2026-12-22", 59100.0)]
    assert unadjusted_from(pre + [("2026-12-23", 2955.0)], bosch) == "2026-12-23"                       # nothing adjusted
    assert unadjusted_from([(d, c / 5) for d, c in pre] + [("2026-12-23", 2955.0)], bosch) == "2026-12-23"    # split only
    assert unadjusted_from([(d, c / 20) for d, c in pre] + [("2026-12-23", 2800.0)], bosch) is None     # adjusted, -5% day
    assert unadjusted_from(pre, bosch) is None and unadjusted_from(pre, {}) is None                     # not ex yet / no action
    con = sqlite3.connect(":memory:")
    con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO price_daily VALUES ('E','E.NS','stock','2026-12-14',10,10,1,'vendor_reported','yahoo',NULL,'x','x','v0','unverified')")
    tmp = OUT; globals()["OUT"] = Path(ROOT / "data/raw/.selftest_prices"); OUT.mkdir(parents=True, exist_ok=True)
    try:
        with (OUT / "a.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(COLS)
            w.writerows([["E", "E.NS", "stock", "2026-12-14", 10, 10, 1, "2026-12-15T16:01:00+05:30", 0], ["E", "E.NS", "stock", "2026-12-15", 11, 11, 1, "2026-12-15T16:01:00+05:30", 0]])
        assert load_increments(con) == 1 and load_increments(con) == 0          # append-only, idempotent
        assert unfinished("commodity", "2026-12-18", "2026-12-18T18:45:09+05:30") and not unfinished("commodity", "2026-12-17", "2026-12-18T18:45:09+05:30")
        con.execute("UPDATE price_daily SET fetched_at = '2026-12-15T14:01:00+05:30' WHERE date = '2026-12-15'")      # as if stored mid-session
        (OUT / "a.csv").unlink()
        with (OUT / "b.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(COLS)
            w.writerows([["E", "E.NS", "stock", "2026-12-15", 11.5, 11.5, 1, "2026-12-16T18:45:00+05:30", 0], ["E", "E.NS", "stock", "2026-12-21", 12, 12, 1, "2026-12-21T18:45:00+05:30", 0]]
                        + [[f"Z{i}", "Z", "stock", "2026-12-25", 5, 5, 0, "2026-12-25T18:45:00+05:30", 0] for i in range(60)])
        load_increments(con)
        assert con.execute("SELECT close FROM price_daily WHERE date = '2026-12-15'").fetchall() == [(11.5,)]        # the mid-session price is replaced, not doubled
        assert not con.execute("SELECT count(*) FROM price_daily WHERE date = '2026-12-25'").fetchone()[0]            # a repeated day is no session
        con.executemany("INSERT INTO index_daily (date, index_name, close, source_file, fetched_at) VALUES (?, 'Nifty 500', 100, 'f', 't')", [("2026-12-14",), ("2026-12-21",), ("2026-12-25",)])
        filled = "SELECT count(*) FROM price_daily WHERE source = 'nse ind_close_all'"
        assert con.execute(filled).fetchone()[0] == 0 and fill_index_gaps(con) == 2 and fill_index_gaps(con) == 0          # both sessions with stock bars, not the repeated day
        with (OUT / "c.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(COLS)
            w.writerow(["NIFTY500", "^CRSLDX", "index", "2026-12-21", 101, 101, 1, "2026-12-21T18:45:00+05:30", 1])
        load_increments(con)                            # Yahoo restates the index and lacks 14 December: NSE's close must still be there afterwards
        assert con.execute("SELECT date, close FROM price_daily WHERE entity = 'NIFTY500' ORDER BY 1").fetchall() == [("2026-12-14", 100.0), ("2026-12-21", 101.0)]
    finally:
        for q in OUT.glob("*"): q.unlink()
        OUT.rmdir(); globals()["OUT"] = tmp


def ecb_fx(con):
    import requests, load_macro
    raw = ROOT / "data/raw/macro/frankfurter_USD_2019_2026.json"
    fx = json.loads(raw.read_text(encoding="utf-8"))
    last = max(fx["rates"])
    start = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
    if start > date.today().isoformat():
        return 0
    syms = sorted(fx["rates"][last])
    r = requests.get(f"https://api.frankfurter.dev/v1/{start}..", params={"base": "USD", "symbols": ",".join(syms)},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=40)
    new = {d: v for d, v in r.json().get("rates", {}).items() if d > last}
    if not new:
        return 0
    fx["rates"].update(new)
    tmp = raw.with_suffix(".tmp"); tmp.write_text(json.dumps(fx), encoding="utf-8"); tmp.replace(raw)
    now = datetime.now(IST).isoformat(timespec="seconds")
    rows = [x for x in load_macro.rows(now) if x[0].startswith("ECB_USD") and x[1] in new]
    con.executemany("""INSERT INTO macro_series (series_id, period, value, unit, layer, source_type, source, source_url,
                       as_of, announced_at, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
    con.commit()
    return len(new)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["overseas"]):
        sys.exit("usage: refresh_daily.py [overseas]")      # anything else used to start a full refresh
    _selftest()
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    con.execute("PRAGMA journal_mode = WAL")
    con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
    out = {}
    if sys.argv[1:] == ["overseas"]:                    # by hand: finished overseas bars only, nothing from NSE
        print(fetch_prices(con, kinds={k for _, k in targets(con).values()} - {"stock", "index"}), load_increments(con)); sys.exit()
    for name, fn in (("prices", lambda: fetch_prices(con)), ("load", lambda: load_increments(con)), ("indices", lambda: refresh_indices(con)), ("fii_dii", lambda: fii_dii(con)), ("large_deals", lambda: large_deals(con)), ("missed_deals", lambda: __import__("fetch_deals").recent(con)), ("ecb_fx", lambda: ecb_fx(con))):
        try:
            out[name] = fn()
        except Exception as e:                         # one failing source must not stop the others
            out[name] = f"error {type(e).__name__}: {str(e)[:120]}"
    print(json.dumps(out, default=str))
