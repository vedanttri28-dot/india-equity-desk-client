"""Inputs for universe tiering (SPEC §2, build step 2), all free NSE sources.

  ASM:       https://www.nseindia.com/api/reportASM (current snapshot; changes, refresh before publishing)
             -> data/raw/nse_asm_<asof>.json (full list kept for provenance)
  Liquidity: sec_bhavdata_full_DDMMYYYY.csv for every weekday in the 6 months to <asof>
             -> data/raw/nse_delivery_<asof>.csv (NSE 500 + hotel rows; delivery value = DELIV_QTY x AVG_PRICE)
             A weekday whose file is missing, or whose DATE1 is another day (NSE re-serves the prior session on holidays), is logged as no-session.

Snapshots are dated by fetch day and never back-filled: universe_tier holds one row per (isin, snapshot), and
tier_as_of(con, isin, date) returns the newest snapshot on or before the date, or None (= unknown = tier 3).
A new snapshot reuses delivery rows already fetched for earlier snapshots (facts about past sessions) and fetches only
the sessions it lacks. Worker job 'tiers' (Sunday 06:30) fetches and stores a snapshot.

Usage: python scripts/fetch_tier_inputs.py 2026-12-15            fetch inputs (does not touch the DB)
       python scripts/fetch_tier_inputs.py 2026-12-20 --store    fetch, then write that snapshot to universe_tier
"""
import csv, io, json, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
HOTELS = ["INDHOTEL", "EIHOTEL", "LEMONTREE", "CHALET", "ITCHOTELS", "THELEELA"]


LIQ_FLOOR_CR, MIN_SESSIONS = 35.0, 100          # F&O eligibility proxy: avg daily delivery >= Rs 35 cr over >= 100 sessions
SOURCES = ("https://www.nseindia.com/api/reportASM ; https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_<DDMMYYYY>.csv ;"
           " https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv")


def universe(asof):
    """Declared FIXED universe: the newest NSE 500 list on or before asof (scripts/fetch_universe.py) + the hotel module."""
    lists = sorted(p for p in (RAW / "universe").glob("ind_nifty500list_*.csv") if p.stem[-10:] <= asof)
    syms = {r["Symbol"].strip() for r in csv.DictReader(lists[-1].open(encoding="utf-8"))} if lists else set()
    return syms | set(HOTELS)


def snapshots():
    """Dates with all three inputs on disk."""
    lots = {p.stem[-10:] for p in (RAW / "universe").glob("fo_mktlots_*.csv")}
    asm = {p.stem[-10:] for p in RAW.glob("nse_asm_*.json")}
    dl = {p.stem[-10:] for p in RAW.glob("nse_delivery_????-??-??.csv")}
    return sorted(lots & asm & dl)


def compute_tiers(asof, univ):
    """univ: {symbol: isin}. -> rows for universe_tier. Unknown inputs fail closed to tier 3 (SPEC §2)."""
    with (RAW / "universe" / f"fo_mktlots_{asof}.csv").open(encoding="utf-8") as f:
        fo_rows = list(csv.reader(f))
    fo_list = {r[1].strip(): r[2].strip() for r in fo_rows[1:] if len(r) > 2 and r[1].strip()}
    asm = json.loads((RAW / f"nse_asm_{asof}.json").read_text(encoding="utf-8"))["data"]
    on_asm = {x["symbol"]: x["asmSurvIndicator"] + " (" + k + ")" for k, v in asm.items() if isinstance(v, dict) for x in v.get("data", [])}
    deliv = {}
    with (RAW / f"nse_delivery_{asof}.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            deliv.setdefault(r["SYMBOL"], []).append(float(r["DELIV_QTY"]) * float(r["AVG_PRICE"]) / 1e7)
    out = []
    for sym, isin in univ.items():
        lot = fo_list.get(sym) or None
        v = deliv.get(sym, [])
        adv = sum(v) / len(v) if len(v) >= MIN_SESSIONS else None
        liq = None if adv is None else int(adv >= LIQ_FLOOR_CR)
        stage = on_asm.get(sym, "none")
        tier = 1 if (lot is not None and stage == "none" and liq == 1) else 2 if (stage == "none" and liq == 1) else 3
        out.append((isin, asof, int(lot is not None), stage, liq, tier,
            f"F&O lot list snapshot; ASM report snapshot ({stage}); avg daily delivery {adv:.1f} cr over {len(v)} sessions"
            f" vs floor {LIQ_FLOOR_CR:.0f} cr (proxy: NSE's quarter-sigma order-size test not computed)" if adv is not None else
            f"F&O lot list snapshot; ASM {stage}; delivery history < {MIN_SESSIONS} sessions -> liquidity unknown -> tier 3",
            SOURCES))
    return out


def store(con, asof, univ):
    rows = compute_tiers(asof, univ)
    con.executemany("INSERT OR REPLACE INTO universe_tier (isin, as_of, in_fno, asm_stage, liquidity_ok, tier, basis, source_url) VALUES (?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def tier_as_of(con, isin, d):
    """Newest snapshot on or before d (YYYY-MM-DD) -> (tier, asm_stage, as_of), or None = unknown (treat as tier 3)."""
    return con.execute("SELECT tier, asm_stage, as_of FROM universe_tier WHERE isin = ? AND as_of <= ? ORDER BY as_of DESC LIMIT 1",
                       (isin, d[:10])).fetchone()


def main(asof):
    d1 = date.fromisoformat(asof)
    SYMS = universe(asof)
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": "https://www.nseindia.com/"})
    s.get("https://www.nseindia.com/", timeout=20)

    lots = RAW / "universe" / f"fo_mktlots_{asof}.csv"
    if not lots.exists():
        r = s.get("https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv", timeout=30); r.raise_for_status()
        lots.write_text(r.text, encoding="utf-8")
    r = s.get("https://www.nseindia.com/api/reportASM", timeout=30); r.raise_for_status()
    (RAW / f"nse_asm_{asof}.json").write_text(json.dumps({"fetched_at": asof, "source": "https://www.nseindia.com/api/reportASM",
                                                         "data": r.json()}, indent=0), encoding="utf-8")

    out = RAW / f"nse_delivery_{asof}.csv"
    have = {row["DATE"] for row in csv.DictReader(out.open(encoding="utf-8"))} if out.exists() else set()
    rows, missing = [], []
    lo = (d1 - timedelta(days=182)).isoformat()
    if not out.exists():                               # reuse past sessions already fetched for earlier snapshots
        prior = sorted(p for p in RAW.glob("nse_delivery_????-??-??.csv") if p.stem[-10:] < asof)
        if prior:
            for x in csv.DictReader(prior[-1].open(encoding="utf-8")):
                if lo <= x["DATE"] <= asof and x["SYMBOL"] in SYMS:
                    rows.append(x); have.add(x["DATE"])
    d = d1 - timedelta(days=182)
    while d <= d1:
        if d.weekday() < 5 and d.isoformat() not in have:
            u = f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"
            for _ in range(3):
                try:
                    r = s.get(u, timeout=40); break
                except requests.RequestException:
                    time.sleep(3)
            if r.status_code == 200 and r.text.startswith("SYMBOL"):
                got = 0
                for x in csv.DictReader(io.StringIO(r.text), skipinitialspace=True):
                    x = {k.strip(): (v or "").strip() for k, v in x.items()}
                    if datetime.strptime(x["DATE1"], "%d-%b-%Y").date() != d:   # holiday: NSE re-serves the prior session
                        break
                    got += 1
                    if x["SYMBOL"] in SYMS and x["SERIES"] == "EQ":
                        rows.append({"DATE": d.isoformat(), "SYMBOL": x["SYMBOL"], "AVG_PRICE": x["AVG_PRICE"],
                                     "TTL_TRD_QNTY": x["TTL_TRD_QNTY"], "DELIV_QTY": x["DELIV_QTY"], "SOURCE": u})
                if not got:
                    missing.append(d.isoformat())
            else:
                missing.append(d.isoformat())
            time.sleep(0.5)
        d += timedelta(days=1)
    new = not out.exists()
    with out.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["DATE", "SYMBOL", "AVG_PRICE", "TTL_TRD_QNTY", "DELIV_QTY", "SOURCE"])
        if new:
            w.writeheader()
        w.writerows(rows)
    (RAW / f"nse_delivery_{asof}.missing.json").write_text(json.dumps({"no_file_weekdays (holidays or not published)": missing}), encoding="utf-8")
    return len(rows), missing


def _univ(con):
    return {a: i for a, i in con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'")
            if a in universe("9999-12-31")}


if __name__ == "__main__":
    asof = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    n, miss = main(asof)
    print("rows", n, "| weekdays with no file:", len(miss), miss[:20])
    if "--store" in sys.argv:
        import sqlite3
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        print("tiers stored:", store(con, asof, _univ(con)), dict(con.execute(
            "SELECT tier, count(*) FROM universe_tier WHERE as_of = ? GROUP BY tier", (asof,)).fetchall()))
        con.commit()
