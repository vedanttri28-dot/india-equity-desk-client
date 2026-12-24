"""Thesis tracker (roadmap 11.12): every watch / avoid name on the selective screen gets a versioned thesis, and every
night its stated assumptions are checked against what has been filed or priced since. Research record only: no call,
no size, nothing here changes a gate.

thesis        one row per version, never updated. A new version is written when the screen's statement for that name
              changes; a name that leaves the screen gets a final 'closed' version. Latest version = max(version).
thesis_check  append-only observations. A row is written only when the observation for (thesis_id, item) differs
              from the last one, so the table reads as a dated history of what changed.

Checks (point in time: only data announced after the thesis was opened counts):
  results    newest as-filed consolidated quarterly revenue (company_financials, announced after opened_at), YoY vs
             the growth the price implies. watch: holds if YoY > implied, breaks if below ('results confirm slower
             growth than the price implies'). avoid: holds if YoY < implied, breaks if YoY >= implied.
             No new filing -> 'pending'. Revenue growth is a proxy for the FCF growth the reverse DCF implies (stated).
  price      watch only: close below the 52-week (250-session) low of the prior closes -> breaks (the stated invalidation).
  new_gap    disclosure gaps first found (gap_identity.first_seen) after opened_at for the name -> 'flag' (detector
             output, needs_human_confirmation; never a 'breaks' on its own).
  catalyst   next dated event in catalyst_calendar on or after today -> 'info'.
  vs_index   stock minus NIFTY 500 since the reference close on the opening date -> 'info' (descriptive).
Usage: python scripts/thesis_tracker.py [YYYY-MM-DD]     (worker: daily 20:10)
"""
import hashlib, json, re, sqlite3, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
IMPLIED = re.compile(r"price implies (\d+(?:\.\d+)?)% a year FCF growth for 10 years vs (\d+(?:\.\d+)?)% 5-year sales growth")

SCHEMA = """
CREATE TABLE IF NOT EXISTS thesis (thesis_id TEXT PRIMARY KEY, symbol TEXT, isin TEXT, side TEXT, version INTEGER, status TEXT,
    opened_at TEXT, screen_as_of TEXT, statement TEXT, assumptions_json TEXT, catalyst TEXT, invalidate TEXT, statement_hash TEXT,
    UNIQUE (symbol, side, version));
CREATE TABLE IF NOT EXISTS thesis_check (thesis_id TEXT, checked_at TEXT, item TEXT, expected TEXT, observed TEXT, verdict TEXT,
    source TEXT, PRIMARY KEY (thesis_id, item, checked_at));
"""


def now():
    return datetime.now(IST).isoformat(timespec="seconds")


def theses_from_screen(body):
    """-> {(symbol, side): dict(isin, statement, assumptions, catalyst, invalidate)} from the screen JSON."""
    out = {}
    for w in body.get("watch", []):
        v = w.get("valuation") or {}
        out[(w["symbol"], "watch")] = {
            "isin": w["isin"], "statement": f"{w['setup']}: {w['evidence']}",
            "assumptions": {"implied_growth": v.get("implied_g_12"), "history_growth": v.get("sales_cagr_5y"),
                            "pe": v.get("pe"), "peer_pe": v.get("peer_pe"), "basis": "reverse DCF at 12%, Screener restated (unverified)"},
            "catalyst": w.get("catalyst"),
            "invalidate": "results or guidance that confirm slower growth than the price implies; a close below the 52-week low; any disclosure gap on the next call"}
    for a in body.get("avoid", []):
        text = "; ".join(a.get("reasons", []))
        m = IMPLIED.search(text)
        out[(a["symbol"], "avoid")] = {
            "isin": a["isin"], "statement": text,
            "assumptions": {"implied_growth": float(m[1]) / 100 if m else None, "history_growth": float(m[2]) / 100 if m else None,
                            "basis": "reverse DCF at 12%, Screener restated (unverified)" if m else "disclosure evidence only"},
            "catalyst": None, "invalidate": "results that grow at or above the growth the price implies"}
    return out


def sync_versions(con, body, at):
    """Write a new version for every new or changed statement, a 'closed' version for names that left the screen.
    A name that still qualifies but sits below the list limit has not left: its open thesis stays open, unchanged."""
    capped = {(x["symbol"], side) for side in ("watch", "avoid") for x in body.get(f"capped_{side}", [])}
    want = theses_from_screen(body)
    latest = {(r[0], r[1]): r for r in con.execute(
        """SELECT symbol, side, version, statement_hash, status, thesis_id, isin FROM thesis t
           WHERE version = (SELECT max(version) FROM thesis u WHERE u.symbol = t.symbol AND u.side = t.side)""")}
    written = []
    for (sym, side), t in want.items():
        h = hashlib.sha256(json.dumps([t["statement"], t["assumptions"], t["catalyst"]], sort_keys=True).encode()).hexdigest()[:16]
        prev = latest.get((sym, side))
        if prev and prev[3] == h and prev[4] == "open":
            continue
        ver = (prev[2] + 1) if prev else 1
        tid = f"{sym}:{side}:v{ver}"
        con.execute("INSERT INTO thesis VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tid, sym, t["isin"], side, ver, "open", at, body.get("as_of"), t["statement"], json.dumps(t["assumptions"]),
                     t["catalyst"], t["invalidate"], h))
        written.append(tid)
    for (sym, side), prev in latest.items():
        if (sym, side) not in want and (sym, side) not in capped and prev[4] == "open":
            tid = f"{sym}:{side}:v{prev[2] + 1}"
            con.execute("INSERT INTO thesis VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (tid, sym, prev[6], side, prev[2] + 1, "closed", at, body.get("as_of"), "left the screen", "{}", None, None, "closed"))
            written.append(tid)
    return written


def yoy(rows):
    """rows: [(period_end, value)] quarterly, any order -> (period_end, yoy) for the newest quarter with a year-ago quarter."""
    by = dict(rows)
    for pe in sorted(by, reverse=True):
        d = date.fromisoformat(pe)
        ago = next((p for p in by if abs((date.fromisoformat(p) - d.replace(year=d.year - 1)).days) <= 5), None)
        if ago and by[ago]:
            return pe, by[pe] / by[ago] - 1
    return None


def below_52w_low(closes):
    """closes oldest first -> True when the last close is under the min of the prior 250 (needs 251)."""
    return len(closes) >= 251 and closes[-1] < min(closes[-251:-1])


TIER_HIGH = re.compile(r"litigation|action\(s\)|orders passed|material issue|change in auditors|cessation|resignation|change in management|"
                       r"outcome of board meeting|financial result|integrated filing- financial|acquisition|amalgamation|merger|demerger|"
                       r"takeover|credit rating|fraud|default|insolvency|news verification|restructuring|buyback|preferential issue", re.I)
TIER_MED = re.compile(r"press release|updates|analyst|investor presentation|investor meet|agreement|tie up|commencement|"
                      r"dividend|appointment|issue of securities", re.I)   # fixed 2026-12-17 from NSE's category list, not from any thesis name's filings


def filings_since(con, isin, opened_at, asof):
    """(announced_at, headline, tier) of the company's non-routine NSE filings announced after opened_at, newest first; routine = live_news.ROUTINE."""
    from live_news import ROUTINE
    rows = con.execute("""SELECT announced_at, headline, COALESCE(event_type, '') FROM news_item WHERE isin = ? AND source = 'NSE corporate announcements'
                          AND announced_at > ? AND announced_at <= ? ORDER BY announced_at DESC""", (isin, opened_at, asof + "T23:59:59+05:30")).fetchall()
    out = []
    for at, h, et in rows:
        if ROUTINE.search(et) or ROUTINE.search(h or ""):
            continue
        tier = "high" if TIER_HIGH.search(et) else "medium" if TIER_MED.search(et) else "low"
        out.append((at, h or "", tier))
    return out


def check(con, t, asof):
    tid, sym, isin, side, opened_at, assum = t
    a = json.loads(assum)
    out = []
    ig = a.get("implied_growth")
    rows = con.execute("""SELECT period_end, value, announced_at, source_url, basis FROM company_financials WHERE isin = ? AND line_item = 'revenue'
                          AND period_type = 'Q' AND superseded_by IS NULL AND announced_at <= ?""",
                       (isin, f"{asof}T23:59:59+05:30")).fetchall()
    basis = "consolidated" if any(r[4] == "consolidated" for r in rows) else "standalone"   # no-subsidiary filers only: never mixed
    rows = [r for r in rows if r[4] == basis]
    new = [r for r in rows if r[2] and r[2] > opened_at]
    y = yoy([(r[0], r[1]) for r in rows]) if new else None
    if ig is None:
        out.append(("results", "no implied growth stated", "-", "n/a", ""))
    elif not y or y[0] not in {r[0] for r in new}:
        out.append(("results", f"revenue YoY vs implied {ig:.1%}", "no as-filed quarter announced since the thesis opened", "pending", ""))
    else:
        g = y[1]
        holds = g > ig if side == "watch" else g < ig
        src = next(r[3] for r in new if r[0] == y[0])
        out.append(("results", f"revenue YoY {'above' if side == 'watch' else 'below'} implied {ig:.1%}",
                    f"{y[0]} revenue YoY {g:.1%} (as filed, {basis})", "holds" if holds else "breaks", src or ""))
    if side == "watch":
        closes = [c for (c,) in con.execute("SELECT close FROM price_daily WHERE entity = ? AND date <= ? ORDER BY date", (isin, asof))]
        if len(closes) < 251:
            out.append(("price", "close stays above the 52-week low", f"only {len(closes)} closes", "pending", "price_daily"))
        else:
            lo = min(closes[-251:-1])
            out.append(("price", "close stays above the 52-week low", f"close {closes[-1]:.2f} vs 52-week low {lo:.2f}",
                        "breaks" if below_52w_low(closes) else "holds", "price_daily (Yahoo, vendor)"))
    ng = con.execute("SELECT count(*) FROM gap_identity WHERE key LIKE ? AND first_seen > ?", (f"%|{isin}|%", opened_at)).fetchone()[0]
    out.append(("new_gap", "no new disclosure gap", f"{ng} new gap(s) since opened" if ng else "none", "flag" if ng else "holds",
                "disclosure_gap (detector output, needs_human_confirmation)"))
    try:                           # promoter pledge, newest NSE snapshot (fetch_pledge.py, weekly); any pledge on a watch name is a flag
        pl = con.execute("""SELECT shp_quarter, pct_promoter_shares_pledged FROM pledge_snapshot WHERE isin = ?
                            ORDER BY announced_at DESC, shp_quarter DESC LIMIT 1""", (isin,)).fetchone()
    except sqlite3.OperationalError:
        pl = None
    if pl and pl[1] is not None:
        out.append(("pledge", "no promoter pledge", f"{pl[1]:.2f}% of promoter shares pledged ({pl[0]})",
                    ("flag" if pl[1] > 0 else "holds") if side == "watch" else "info", "pledge_snapshot (NSE, vendor_reported)"))
    fl = filings_since(con, isin, opened_at, asof)   # company filings since the thesis opened, ranked by NSE category (roadmap 11.8)
    hi = [x for x in fl if x[2] == "high"]
    obs = (f"{len(fl)} non-routine filing(s), {len(hi)} high: {hi[0][1][:120]} ({hi[0][0][:10]})" if hi
           else f"{len(fl)} non-routine filing(s), none high" if fl else "none")
    out.append(("filings", "no high-relevance filing", obs, "flag" if hi and side == "watch" else "info",
                "news_item (NSE corporate announcements; tiers by NSE category, fixed in thesis_tracker.TIER_HIGH/TIER_MED)"))
    ev = con.execute("SELECT event_date, description FROM catalyst_calendar WHERE isin = ? AND event_date >= ? ORDER BY event_date LIMIT 1",
                     (isin, asof)).fetchone()
    out.append(("catalyst", "next dated event", f"{ev[0]}: {ev[1][:120]}" if ev else "none dated", "info", "catalyst_calendar (NSE)"))
    d0 = opened_at[:10]
    p = con.execute("""SELECT (SELECT close FROM price_daily WHERE entity = ? AND date <= ? ORDER BY date DESC LIMIT 1),
                              (SELECT close FROM price_daily WHERE entity = ? AND date <= ? ORDER BY date DESC LIMIT 1),
                              (SELECT close FROM price_daily WHERE entity = 'NIFTY500' AND date <= ? ORDER BY date DESC LIMIT 1),
                              (SELECT close FROM price_daily WHERE entity = 'NIFTY500' AND date <= ? ORDER BY date DESC LIMIT 1)""",
                    (isin, d0, isin, asof, d0, asof)).fetchone()
    if all(p):
        out.append(("vs_index", "descriptive", f"{(p[1] / p[0] - p[3] / p[2]) * 1e4:+.0f} bp vs NIFTY 500 since {d0} (gross)", "info", "price_daily"))
    return out


def run(asof):
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    con.executescript(SCHEMA)
    body = json.loads(con.execute("SELECT body_json FROM selective_long_screen ORDER BY as_of DESC LIMIT 1").fetchone()[0])
    at = now()
    written = sync_versions(con, body, at)
    con.commit()                 # the reads below can be slow on a busy disk: never hold the write lock through them
    new = []
    for t in con.execute("""SELECT thesis_id, symbol, isin, side, opened_at, assumptions_json FROM thesis t WHERE status = 'open'
                            AND version = (SELECT max(version) FROM thesis u WHERE u.symbol = t.symbol AND u.side = t.side)""").fetchall():
        for item, exp, obs, verdict, src in check(con, t, asof):
            last = con.execute("SELECT observed, verdict FROM thesis_check WHERE thesis_id = ? AND item = ? ORDER BY checked_at DESC LIMIT 1",
                               (t[0], item)).fetchone()
            if last != (obs, verdict):
                new.append((t[0], at, item, exp, obs, verdict, src))
    con.executemany("INSERT INTO thesis_check VALUES (?,?,?,?,?,?,?)", new)
    con.commit()
    print(f"versions written {len(written)} {written[:12]}; observations changed {len(new)}")
    for r in con.execute("""SELECT c.thesis_id, c.item, c.verdict, c.observed FROM thesis_check c
                            WHERE c.checked_at = (SELECT max(checked_at) FROM thesis_check d WHERE d.thesis_id = c.thesis_id AND d.item = c.item)
                            AND c.verdict IN ('breaks', 'flag') ORDER BY 1"""):
        print("  ", r)


def _selftest():
    for et, tier in [("Pendency of Litigation(s)/dispute(s) or the outcome impacting the Company", "high"), ("Outcome of Board Meeting", "high"),
                     ("Change in Auditors", "high"), ("Updates", "medium"), ("Press Release", "medium"), ("Record Date", "low")]:
        got = "high" if TIER_HIGH.search(et) else "medium" if TIER_MED.search(et) else "low"
        assert got == tier, (et, got)
    pe, g = yoy([("2026-09-30", 110.0), ("2025-09-30", 100.0), ("2026-06-30", 90.0)])
    assert pe == "2026-09-30" and abs(g - 0.1) < 1e-12
    assert yoy([("2026-09-30", 110.0), ("2026-06-30", 100.0)]) is None
    assert below_52w_low([10.0] * 250 + [9.0]) and not below_52w_low([10.0] * 250 + [10.0]) and not below_52w_low([9.0] * 10)
    m = IMPLIED.search("price implies 34% a year FCF growth for 10 years vs 15% 5-year sales growth (Screener)")
    assert (m[1], m[2]) == ("34", "15")
    con = sqlite3.connect(":memory:"); con.executescript(SCHEMA)
    b = {"as_of": "x", "watch": [], "avoid": [{"symbol": "A", "isin": "I", "reasons": ["price implies 30% a year FCF growth for 10 years vs 10% 5-year sales growth"]}]}
    assert sync_versions(con, b, "t1") == ["A:avoid:v1"] and sync_versions(con, b, "t2") == []
    b["avoid"][0]["reasons"].append("new evidence")
    assert sync_versions(con, b, "t3") == ["A:avoid:v2"]
    assert sync_versions(con, {"as_of": "y", "watch": [], "avoid": [], "capped_avoid": [{"symbol": "A"}]}, "t3b") == []
    assert sync_versions(con, {"as_of": "y", "watch": [], "avoid": []}, "t4") == ["A:avoid:v3"]
    assert con.execute("SELECT status FROM thesis WHERE thesis_id = 'A:avoid:v3'").fetchone()[0] == "closed"
    assert con.execute("SELECT count(*) FROM thesis").fetchone()[0] == 3          # nothing overwritten
    print("thesis_tracker selftest ok")


if __name__ == "__main__":
    _selftest()
    run(sys.argv[1] if len(sys.argv) > 1 else datetime.now(IST).date().isoformat())
