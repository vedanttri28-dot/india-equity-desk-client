"""Live news loop: poll, store, link to drivers / sectors / stocks. Runs until stopped (Ctrl+C).

Every POLL seconds:
  NSE market-wide announcements for today (exchange, verified, IST dissemination time)
  RBI press releases RSS, SEBI RSS (regulator) ; ET Markets + Mint Markets RSS (press, unverified)
Each NEW item is linked once:
  company filing / headline naming a company -> its rule sectors (sector_member) -> driver rules on those sectors
  headline matching a driver keyword        -> transmission_rule direct rows -> rule sectors (stocks via sector_member)
Links are hypotheses (keyword_v1 classifier, no measured precision). A headline never changes a model assumption.
Prices and correlations stay end-of-day (no free intraday source; SPEC v2 drops intraday windows).
Stop this loop before `init_db.py` (rebuild deletes the DB).
Usage: python scripts/live_news.py [--once] [--poll 60]
"""
import argparse, html, json, re, sqlite3, sys, time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET   # expat in 3.14 caps entity expansion; feeds are fixed regulator/press URLs

import requests

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
RSS = {  # name: (url, source_type, verification)
    "RBI press releases": ("https://www.rbi.org.in/pressreleases_rss.xml", "regulator", "verified"),
    "SEBI": ("https://www.sebi.gov.in/sebirss.xml", "regulator", "verified"),
    "ET Markets": ("https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "press", "unverified"),
    "Mint Markets": ("https://www.livemint.com/rss/markets", "press", "unverified"),
}
CLASSIFIER = "keyword_v1.3"   # v1.2 (2026-12-18): RBI variable-rate (VRR/VRRR) liquidity auctions are no longer read as a repo-rate change
# v1.3 (2026-12-18, after reading all 61 driver-tagged headlines; precision still unmeasured): foreign inflation is not India CPI,
# company or AI capex is not government capex, a company's GST demand is not a GST rate change
DRIVER_WORDS = {   # keyword_v1.3: word-boundary, case-insensitive; a hit only proposes a link
    "brent": r"crude|brent|oil price|opec", "inr_usd": r"rupee|\binr\b|forex reserve", "repo": r"repo rate|\bmpc\b|\brbi\b(?![^.]*variable rate)[^.]{0,40}\b(rate|policy)\b|rbi monetary policy",
    "cpi": r"inflation|\bcpi\b", "monsoon": r"monsoon|rainfall|\bimd\b", "geo_risk": r"\bwar\b|hormuz|missile|sanction|ceasefire|airstrike",
    "govt_capex": r"\b(govt|government|centre|public|budget|railways?)\b[^.]{0,40}\bcapex\b|\bcapex\b[^.]{0,40}\b(govt|government|centre|budget)\b|union budget|infrastructure spend", "gst_change": r"\bgst\b", "fii_flows": r"\bfiis?\b|\bfpis?\b|foreign (portfolio )?investor",
    "us10y": r"treasury yield|federal reserve|\bfed\b|\bfomc\b", "global_risk_off": r"sell-?off|risk-off|\bvix\b|global rout",
    "natgas": r"natural gas|\blng\b", "gold": r"gold price|gold rate|gold prices", "air_travel": r"air traffic|passenger traffic|airfare",
    "china_export_curbs": r"rare earth|china export",
}
DRIVER_RE = {d: re.compile(p, re.I) for d, p in DRIVER_WORDS.items()}
INDIA = re.compile(r"\bindian?\b|\brbi\b|\bmospi\b", re.I)
FOREIGN = re.compile(r"\bU\.?S\.?\b|\bFed\b|European Central Bank|\bECB\b|Bank of England|Dow Jones|S&P 500|Nasdaq|\bChina\b|\bJapan\b|\bUK\b")
GST_DISPUTE = re.compile(r"\bgst (demand|notice|order|penalty)|show[- ]cause", re.I)


def driver_match(d, text):
    """Match object of driver d in a headline, or None (pattern miss, or the headline is about something else)."""
    text = text or ""
    if (d == "cpi" and FOREIGN.search(text) and not INDIA.search(text)) or (d == "gst_change" and GST_DISPUTE.search(text)):
        return None
    return DRIVER_RE[d].search(text)

ROUTINE = re.compile(r"allotment|\besop|\besos|trading window|\bkyc\b|newspaper|loss of share|duplicate share|share certificate|"
                     r"74\s*\(5\)|unclaimed|book closure|investor complaints|compliance certificate", re.I)   # stored, never propagated


def now():
    return datetime.now(IST).isoformat(timespec="seconds")


def nse_today(s):
    d = datetime.now(IST).strftime("%d-%m-%Y")
    r = s.get("https://www.nseindia.com/api/corporate-announcements", params={"index": "equities", "from_date": d, "to_date": d}, timeout=60)
    r.raise_for_status()
    out = []
    for x in r.json():
        t = x.get("exchdisstime") or x.get("an_dt")
        try:
            ts = datetime.strptime(t, "%d-%b-%Y %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S+05:30")
        except (TypeError, ValueError):
            continue
        head = (x.get("attchmntText") or x.get("desc") or "").strip()[:300] or "(no text)"
        out.append({"news_id": f"nse:{x['seq_id']}", "announced_at": ts, "source_type": "exchange", "source": "NSE corporate announcements",
                    "source_url": x.get("attchmntFile"), "headline": head, "symbol": x.get("symbol"), "event_type": x.get("desc"),
                    "verification": "verified"})
    return out


def rss(s, name, url, st, ver):
    r = s.get(url, timeout=60); r.raise_for_status()
    out = []
    for it in ET.fromstring(r.content.lstrip(b"\xef\xbb\xbf")).iter("item"):
        title, link, pub = ((it.findtext(k) or "").strip() for k in ("title", "link", "pubDate"))
        try:
            ts = parsedate_to_datetime(pub).astimezone(IST).isoformat(timespec="seconds")
        except (TypeError, ValueError):
            try:   # SEBI: date only ("15 Dec, 2026 +0530") -> earliest provable time = min(end of that day, first seen now)
                day_end = datetime.strptime(pub, "%d %b, %Y %z").replace(hour=23, minute=59, second=59).astimezone(IST)
                ts = min(day_end, datetime.now(IST)).isoformat(timespec="seconds")
            except ValueError:
                continue                               # no publication date at all -> not placed in time, skipped
        if title:
            out.append({"news_id": f"{name}:{link or title}"[:400], "announced_at": ts, "source_type": st, "source": name,
                        "source_url": link, "headline": html.unescape(title)[:300], "symbol": None, "event_type": None, "verification": ver})
    return out


def name_index(con):
    """Company names / symbols for matching press headlines. Short or generic names are skipped to avoid false hits."""
    idx = []
    for isin, name, sym in con.execute("""SELECT e.isin, e.name_current, (SELECT alias FROM entity_alias a WHERE a.isin = e.isin
                                          AND alias_type = 'nse_symbol' LIMIT 1) FROM entity e WHERE e.isin LIKE 'IN%'"""):
        short = re.sub(r"\b(limited|ltd\.?|the|company|co\.?|india|of)\b", " ", name or "", flags=re.I)
        short = re.sub(r"\s+", " ", re.sub(r"[.,()&]+", " ", short)).strip()   # 'Foods Ltd.' left a stray '.' that never matched
        if len(short) >= 5:
            idx.append((re.compile(rf"\b{re.escape(short)}\b"), isin, f"name:{short}"))   # case-sensitive: 'central bank' is not Central Bank of India
        if sym and len(sym) >= 4 and sym.isalpha():
            idx.append((re.compile(rf"\b{re.escape(sym)}\b"), isin, f"symbol:{sym}"))
    return idx


def links(con, item, names, sym2isin):
    t, out = item["headline"], []
    if ROUTINE.search(t) or ROUTINE.search(item.get("event_type") or ""):
        return []
    isins = {sym2isin[item["symbol"]]: f"filing:{item['symbol']}"} if item.get("symbol") in sym2isin else {}
    if not isins and item["source_type"] == "press":
        hits = [(m.span(), isin, how) for rx, isin, how in names for m in [rx.search(t)] if m]
        # longest match wins: 'Union Bank' inside 'City Union Bank' is not a second company
        isins = {isin: how for sp, isin, how in hits if not any(o[0] <= sp[0] and sp[1] <= o[1] and o != sp for o, _, _ in hits)}
    for isin, how in isins.items():
        # company news reaches the company and its sector peers; it does not assert that any driver moved
        secs = [s for (s,) in con.execute("SELECT rule_sector FROM sector_member WHERE isin = ?", (isin,))] or [None]
        out += [("company", None, sec, isin, None, None, how) for sec in secs]
    if item["source_type"] != "exchange":            # exchange filings are company-specific; drivers come from press/regulator text
        for d in DRIVER_RE:
            m = driver_match(d, t)
            if m:
                rows = con.execute("SELECT sector, direction, magnitude FROM transmission_rule WHERE driver = ? AND path = 'direct'", (d,)).fetchall()
                out += [("driver", d, sec, None, dr, mg, f"keyword:{m.group(0).lower()}") for sec, dr, mg in rows] or [("driver", d, None, None, None, None, f"keyword:{m.group(0).lower()}")]
    return out


def store(con, items, names, sym2isin):
    new = 0
    for it in items:
        isin = sym2isin.get(it.get("symbol"))
        cur = con.execute("""INSERT OR IGNORE INTO news_item (news_id, announced_at, source_type, source, source_url, headline, isin,
                             event_type, classifier, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                          (it["news_id"], it["announced_at"], it["source_type"], it["source"], it["source_url"], it["headline"], isin,
                           it["event_type"], CLASSIFIER, now(), it["verification"]))
        new += cur.rowcount
        # also link items first stored by another loader (fetch_announcements), which never linked them
        if cur.rowcount or not con.execute("SELECT 1 FROM news_link WHERE news_id = ?", (it["news_id"],)).fetchone():
            if not cur.rowcount:    # live blogs rewrite their title: link on the headline stored at announced_at, never on a later one
                it = {**it, "headline": con.execute("SELECT headline FROM news_item WHERE news_id = ?", (it["news_id"],)).fetchone()[0]}
            con.executemany("INSERT OR IGNORE INTO news_link VALUES (?,?,?,?,?,?,?,?,?,?)",
                            [(it["news_id"], *l, CLASSIFIER, now()) for l in links(con, it, names, sym2isin)])
    con.commit()
    return new


def poll_once(con, s, names, sym2isin, log):
    for name, fn in [("NSE", lambda: nse_today(s))] + [(n, (lambda n=n, a=a: rss(s, n, *a))) for n, a in RSS.items()]:
        try:
            log[name] = store(con, fn(), names, sym2isin)
        except Exception as e:   # one dead feed must not stop the others
            log[name] = f"error {type(e).__name__}: {str(e)[:80]}"
    return log


def _selftest():
    assert DRIVER_RE["brent"].search("Brent crude jumps 4% on Hormuz threat") and DRIVER_RE["geo_risk"].search("Brent crude jumps 4% on Hormuz threat")
    assert DRIVER_RE["repo"].search("RBI keeps repo rate unchanged") and not DRIVER_RE["repo"].search("Fed rate hike casts a shadow")
    assert not DRIVER_RE["repo"].search("RBI to conduct 28-day Variable Rate Repo (VRR) auction under LAF on December 21, 2026")
    assert DRIVER_RE["repo"].search("RBI raises policy rate by 25 bps")
    assert not driver_match("cpi", "Gold Steadies as Traders Weigh Lower Oil and Sticky US Inflation") and driver_match("cpi", "India CPI inflation eases; US stocks rise")
    assert driver_match("cpi", "India bonds slip as Brent surges 5.5% in two sessions, fans inflation worries")
    assert not driver_match("govt_capex", "AI bubble, hyperscaler credit risks top market concerns; 56% expect capex cuts: BofA")
    assert driver_match("govt_capex", "Government capex rises 12% in April-November")
    assert not driver_match("gst_change", "Allahabad HC stays 704 crore GST demand") and driver_match("gst_change", "GST cut on cement lifts demand")
    assert not DRIVER_RE["repo"].search("Report on quarterly results") and not DRIVER_RE["gst_change"].search("biggest gain")
    con = sqlite3.connect(":memory:")
    con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO entity VALUES ('INE000000001','Acme Hotels Limited','x')")
    con.execute("INSERT INTO sector_member VALUES ('hotels','INE000000001','i:Hotels','t')")
    con.execute("""INSERT INTO transmission_rule (driver, sector, channel, direction, magnitude, confidence, verification, path)
                   VALUES ('brent','hotels','c','negative',1,'low','unverified','direct')""")
    it = {"news_id": "t:1", "announced_at": "2026-12-15T10:00:00+05:30", "source_type": "press", "source": "t", "source_url": None,
          "headline": "Acme Hotels shares slide as crude spikes", "symbol": None, "event_type": None, "verification": "unverified"}
    assert store(con, [it], name_index(con), {}) == 1 and store(con, [it], name_index(con), {}) == 0     # idempotent
    got = {r[0] for r in con.execute("SELECT link_type FROM news_link WHERE news_id = 't:1'")}
    assert got == {"company", "driver"}, got
    blog = {**it, "news_id": "t:blog", "headline": "Stock market live updates"}
    store(con, [blog], name_index(con), {}); store(con, [{**blog, "headline": "Stock market live: crude jumps"}], name_index(con), {})
    assert not con.execute("SELECT 1 FROM news_link WHERE news_id = 't:blog' AND driver IS NOT NULL").fetchone()    # a rewritten title never links back in time
    con.execute("INSERT INTO entity VALUES ('INE000000002','Dotted Foods Ltd.','x')")
    assert any(i == "INE000000002" for _, i, _ in name_index(con)) and [r for r, i, _ in name_index(con) if i == "INE000000002"][0].search("Dotted Foods among 5 stocks")
    con.execute("INSERT INTO entity VALUES ('INE000000003','Union Bank of India','x')")
    con.execute("INSERT INTO entity VALUES ('INE000000004','City Union Bank Limited','x')")
    got = {l[3] for l in links(con, {**it, "headline": "Buy City Union Bank as central bank holds"}, name_index(con), {}) if l[0] == "company"}
    assert got == {"INE000000004"}, got
    assert links(con, {**it, "headline": "Acme Hotels: Allotment of 2,000 shares under ESOP"}, name_index(con), {}) == []


if __name__ == "__main__":
    _selftest()
    a = argparse.ArgumentParser(); a.add_argument("--once", action="store_true"); a.add_argument("--poll", type=int, default=60)
    args = a.parse_args()
    con = sqlite3.connect(ROOT / "data/research.db", timeout=30)
    con.execute("PRAGMA journal_mode = WAL")
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json, application/xml, text/xml",
                                              "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
    s.get("https://www.nseindia.com/", timeout=30)
    names, sym2isin = name_index(con), dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    while True:
        log = poll_once(con, s, names, sym2isin, {})
        print(now(), json.dumps(log), flush=True)
        if args.once:
            break
        time.sleep(max(30, args.poll))      # floor 30 s: polite to NSE and the feeds
