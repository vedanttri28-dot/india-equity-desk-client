"""Screener.in public company pages for the NSE 500 (+ hotels): document index + current fundamentals snapshot.

robots.txt allows /company/<SYM>/ pages; disallowed paths (/company/source/quarter/*, query strings) are never used.
One page per company, 2 s apart, resumable (raw HTML cached under data/raw/screener/<SYM>_<asof>.html).

What it is used for (SPEC §7):
  documents  concall transcript / PPT / recording links and annual-report links. Links point to BSE/company
             primary documents -> the primary document is what gets read later, Screener is only the index.
  tables     quarters, P&L, balance sheet, cash flow, ratios, shareholding. RESTATED vendor history: stored as
             vendor_derived snapshot for valuation/screening and for reconciliation against XBRL; never used as
             point-in-time history in a test.
Output: data/processed/screener_<asof>.json  {symbol: {basis, documents, tables}}

Usage: python scripts/fetch_screener.py 2026-12-15
"""
import csv, json, re, sys, time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/screener"
SECTIONS = ["quarters", "profit-loss", "balance-sheet", "cash-flow", "ratios", "shareholding"]


def symbols(asof):
    # newest list snapshot on or before asof (daily jobs run on dates with no new list; never a later list)
    lists = sorted(p for p in (ROOT / "data/raw/universe").glob("ind_nifty500list_*.csv") if p.stem[-10:] <= asof)
    if not lists:
        raise FileNotFoundError(f"no NIFTY 500 list snapshot on or before {asof}")
    u = lists[-1]
    syms = [r["Symbol"].strip() for r in csv.DictReader(u.open(encoding="utf-8"))]
    return syms + [s for s in ("ITCHOTELS", "THELEELA", "INDHOTEL", "EIHOTEL", "LEMONTREE", "CHALET") if s not in syms]


def get(s, url):
    for attempt in range(4):
        try:
            r = s.get(url, timeout=40)
            if r.status_code == 429:
                time.sleep(30 * (attempt + 1)); continue
            return r
        except requests.RequestException:
            time.sleep(5 * (attempt + 1))
    return None


def table(sec):
    t = sec.find("table", class_="data-table") if sec else None
    if t is None:
        return None
    head = [th.get_text(" ", strip=True) for th in t.find("thead").find_all("th")] if t.find("thead") else []
    rows = []
    for tr in t.find("tbody").find_all("tr") if t.find("tbody") else []:
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if cells and cells[0]:
            rows.append([re.sub(r"\s*\+$", "", cells[0])] + cells[1:])
    return {"columns": head, "rows": rows}


def parse(html):
    soup = BeautifulSoup(html, "lxml")
    docs = {"concalls": [], "annual_reports": []}
    cc = soup.find("div", class_="concalls")
    for li in (cc.find_all("li") if cc else []):
        when = li.find("div")
        links = {(a.get("title") or a.get_text(strip=True)): a["href"] for a in li.find_all("a", href=True)}
        docs["concalls"].append({"month": when.get_text(strip=True) if when else None,
                                 "transcript": links.get("Raw Transcript") or links.get("Transcript"),
                                 "ppt": links.get("PPT"), "recording": links.get("REC") or links.get("Rec")})
    ar = soup.find("div", class_="annual-reports")
    for a in (ar.find_all("a", href=True) if ar else []):
        if "Annual Report" in a.get_text():
            docs["annual_reports"].append({"title": a.get_text(strip=True), "url": a["href"]})
    tables = {sid: table(soup.find("section", id=sid)) for sid in SECTIONS}
    return docs, tables


def classification(html):
    """NSE 4-level industry chain from the page's /market/<macro>/<sector>/<industry>/<basic>/ links, plus index memberships."""
    soup = BeautifulSoup(html, "lxml")
    out = {"codes": None, "broad_industry": None, "industry": None, "indices": []}
    for a in soup.find_all("a", href=re.compile(r"^/market/IN")):
        codes = [c for c in a["href"].split("/") if c.startswith("IN")]
        if a.get("title") == "Industry":
            out["codes"], out["industry"] = codes, a.get_text(strip=True)
        elif a.get("title") == "Broad Industry":
            out["broad_industry"] = a.get_text(strip=True)
    for a in soup.find_all("a", href=re.compile(r"^/company/N[A-Z0-9]+/$")):
        t = a.get_text(" ", strip=True)
        if t.lower().startswith(("nifty", "bse", "s&p bse")):
            out["indices"].append(t)
    return out


def is_stub(html):
    """Screener's consolidated page of a company without consolidated accounts: full tables marked '(S)', but no industry links and no price."""
    return 'href="/market/IN' not in html


MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def last_month(t):
    """Newest period of a table as year * 12 + month; 0 when it has none (TTM is not a period)."""
    hits = [re.match(r"([A-Z][a-z]{2}) (\d{4})", c) for c in (t or {}).get("columns", [])]
    return max([int(m[2]) * 12 + MON[m[1]] for m in hits if m], default=0)


def is_stale(tables, asof):
    """Consolidated accounts that stopped (TATAELXSI 2015, COLPAL 2010): annual figures over 15 months old or quarters over 7."""
    now = int(asof[:4]) * 12 + int(asof[5:7])
    return now - last_month(tables["profit-loss"]) > 15 or now - last_month(tables["balance-sheet"]) > 15 or now - last_month(tables["quarters"]) > 7


def refetch_stubs(asof, today):
    """Standalone pages for every stub or stale consolidated page cached on `asof` -> <SYM>_<today>.html and screener_<today>.json
    (those names only). Nothing is overwritten. A standalone page that is itself stale is not used."""
    old = []
    for p in sorted(RAW.glob(f"*_{asof}.html")):
        h = p.read_text(encoding="utf-8")
        if is_stub(h) or is_stale(parse(h)[1], asof):
            old.append(p.stem[:-11])
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0"}); out, bad = {}, []
    for sym in old:
        raw = RAW / f"{sym}_{today}.html"
        if not raw.exists():
            r = get(s, f"https://www.screener.in/company/{sym}/"); time.sleep(2)
            if r is None or r.status_code != 200 or is_stub(r.text):
                bad.append((sym, None if r is None else r.status_code)); continue
            raw.write_text("<!-- basis:standalone -->\n" + r.text, encoding="utf-8")
        docs, tables = parse(raw.read_text(encoding="utf-8"))
        if is_stale(tables, today):
            bad.append((sym, "standalone page stale too")); continue
        out[sym] = {"basis": "standalone", "source": f"https://www.screener.in/company/{sym}/", "fetched_at": today, "source_type": "vendor_derived",
                    "restated": True, "documents": docs, "tables": tables}
    (ROOT / f"data/processed/screener_{today}.json").write_text(json.dumps(out), encoding="utf-8")
    return len(old), len(out), bad


def main(asof):
    RAW.mkdir(parents=True, exist_ok=True)
    out_p = ROOT / f"data/processed/screener_{asof}.json"
    out = json.loads(out_p.read_text(encoding="utf-8")) if out_p.exists() else {}
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0"})
    for i, sym in enumerate(symbols(asof)):
        if sym in out:
            continue
        raw = RAW / f"{sym}_{asof}.html"
        basis = "consolidated"
        if not raw.exists():
            r = get(s, f"https://www.screener.in/company/{sym}/consolidated/"); time.sleep(2)
            if r is None or r.status_code != 200:
                out[sym] = {"error": None if r is None else r.status_code}; continue
            html = r.text
            q = table(BeautifulSoup(html, "lxml").find("section", id="quarters"))
            if not q or not q["rows"] or is_stub(html) or is_stale(parse(html)[1], asof):   # no (current) consolidated accounts -> standalone page
                r2 = get(s, f"https://www.screener.in/company/{sym}/"); time.sleep(2)
                if r2 is not None and r2.status_code == 200:
                    html, basis = r2.text, "standalone"
            raw.write_text(f"<!-- basis:{basis} -->\n" + html, encoding="utf-8")
        html = raw.read_text(encoding="utf-8")
        if html.startswith("<!-- basis:standalone"):
            basis = "standalone"
        docs, tables = parse(html)
        out[sym] = {"basis": basis, "source": f"https://www.screener.in/company/{sym}/" + ("consolidated/" if basis == "consolidated" else ""),
                    "fetched_at": asof, "source_type": "vendor_derived", "restated": True, "documents": docs, "tables": tables}
        if i % 20 == 0:
            out_p.write_text(json.dumps(out), encoding="utf-8")
    out_p.write_text(json.dumps(out), encoding="utf-8")
    return out


def _selftest():
    t = lambda a, b, q: {"profit-loss": {"columns": ["", a, "TTM"]}, "balance-sheet": {"columns": ["", b]}, "quarters": {"columns": ["", q]}}
    assert not is_stale(t("Mar 2026", "Sep 2026", "Sep 2026"), "2026-12-15") and not is_stale(t("Dec 2025", "Dec 2025", "Sep 2026"), "2026-12-15")
    assert is_stale(t("Mar 2015", "Mar 2015", "Mar 2015"), "2026-12-15") and is_stale(t("Mar 2025", "Mar 2025", "Sep 2026"), "2026-12-15")
    assert is_stale(t("Mar 2026", "Mar 2026", "Mar 2026"), "2026-12-15") and is_stale({"profit-loss": None, "balance-sheet": None, "quarters": None}, "2026-12-15")


if __name__ == "__main__" and "--stubs" in sys.argv:        # python scripts/fetch_screener.py --stubs 2026-12-15 2026-12-18
    print("stubs, fetched, failed:", *refetch_stubs(*[a for a in sys.argv[1:] if not a.startswith("--")]))
    sys.exit()

if __name__ == "__main__":
    out = main(sys.argv[1] if len(sys.argv) > 1 else "2026-12-15")
    ok = [v for v in out.values() if "documents" in v]
    print(f"pages {len(ok)}/{len(out)}; with transcripts {sum(1 for v in ok if any(c['transcript'] for c in v['documents']['concalls']))}; "
          f"transcript links {sum(1 for v in ok for c in v['documents']['concalls'] if c['transcript'])}; "
          f"annual reports {sum(len(v['documents']['annual_reports']) for v in ok)}; "
          f"with P&L {sum(1 for v in ok if v['tables'].get('profit-loss'))}")
