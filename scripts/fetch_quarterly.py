"""Quarterly consolidated results from NSE XBRL, as originally filed (point in time; restatements ignored here).

Sources (free NSE): legacy /api/corporates-financial-results (to Dec 2024) and
/api/integrated-filing-results (SEBI integrated filing, 2025 on). Per quarter the EARLIEST consolidated original
filing is kept. The fact used is the one whose context period equals the quarter exactly and carries no dimension.
ebitda = PBT before exceptional items + finance costs + D&A - other income  (= revenue - operating expenses,
models/definitions.yaml).  Values in INR crore.

Writes data/raw/nse_results_xbrl/<SYM>/<quarter_end>_<seq>.xml and data/processed/quarterly_results_<asof>.json.
Usage: python scripts/fetch_quarterly.py 2026-12-15                       (the six hotels -> quarterly_results_<asof>.json)
       python scripts/fetch_quarterly.py 2026-12-15 --universe --max-syms=60 (NSE 500, resumable nightly chunks ->
       data/processed/quarterly_universe/<SYM>.json, then loaded into company_financials by load_universe())
Universe mode records revenue / other income / EBITDA as filed. Banks and insurers file a different XBRL taxonomy,
so their revenue comes back empty: recorded as missing, never filled from a restated source.
"""
import json, re, sqlite3, sys, time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/nse_results_xbrl"
SYMS = ["INDHOTEL", "EIHOTEL", "CHALET", "ITCHOTELS", "THELEELA", "LEMONTREE"]
FROM = date(2022, 4, 1)          # FY2023 on: post-COVID quarters only
TAGS = ("RevenueFromOperations", "OtherIncome", "FinanceCosts", "DepreciationDepletionAndAmortisationExpense",
        "ProfitBeforeExceptionalItemsAndTax",
        # banking taxonomy (in-bse-fin): banks report no RevenueFromOperations; kept as their own line items, never summed into revenue
        "InterestEarned", "InterestExpended", "OperatingProfitBeforeProvisionAndContingencies")


def d(s, fmt):
    return datetime.strptime(s.title(), fmt)


def quarter_facts(xml, q_end):
    """{tag: crore} for the context whose period is exactly the 3-month quarter ending q_end, no dimensions."""
    ctx = {}
    for cid, body in re.findall(r'<xbrli:context id="([^"]+)">(.*?)</xbrli:context>', xml, re.S):
        if "explicitMember" in body or "typedMember" in body:
            continue
        sd, ed = re.search(r"<xbrli:startDate>([^<]+)", body), re.search(r"<xbrli:endDate>([^<]+)", body)
        if sd and ed:
            ctx[cid] = (date.fromisoformat(sd.group(1).strip()), date.fromisoformat(ed.group(1).strip()))
    out = {}
    for tag in TAGS:
        hits = {c: float(v) for c, v in re.findall(rf'<[\w-]+:{tag}\b[^>]*contextRef="([^"]+)"[^>]*>\s*([-\d.]+)\s*<', xml)
                if c in ctx and ctx[c][1] == q_end and 80 <= (ctx[c][1] - ctx[c][0]).days <= 95}
        if len(set(hits.values())) > 1:
            # some filers stamp the full-year column (FourD) with quarter dates; OneD is the quarter column in every format seen
            assert "OneD" in hits, (tag, hits)
            hits = {"OneD": hits["OneD"]}
            out["_disambiguated"] = True
        out[tag] = next(iter(hits.values())) / 1e7 if hits else None
    out["hotel_segment_revenue"] = hotel_segment(xml, q_end)
    cap = re.search(r'<[\w-]+:PaidUpValueOfEquityShareCapital\s[^>]*contextRef="OneD"[^>]*>\s*([\d.]+)\s*<', xml)
    out["paid_up_capital"] = float(cap[1]) / 1e7 if cap else None      # unit check only (scale_outlier), never loaded as a figure
    return out


def hotel_segment(xml, q_end):
    """Quarter SegmentRevenue of the segment described as hotel/hospitality; None if the filing reports no segments."""
    period = {cid: (re.search(r"<xbrli:startDate>([^<]+)", b), re.search(r"<xbrli:endDate>([^<]+)", b))
              for cid, b in re.findall(r'<xbrli:context id="([^"]+)">(.*?)</xbrli:context>', xml, re.S)}
    def is_q(c):
        sd, ed = period.get(c, (None, None))
        return bool(sd and ed) and date.fromisoformat(ed.group(1).strip()) == q_end and \
            80 <= (date.fromisoformat(ed.group(1).strip()) - date.fromisoformat(sd.group(1).strip())).days <= 95
    desc = dict(re.findall(r'<[\w-]+:DescriptionOfReportableSegment\b[^>]*contextRef="([^"]+)"[^>]*>([^<]*)<', xml))
    hot = [c for c, t in desc.items() if re.search(r"hotel|hospitality", t, re.I) and is_q(c)]
    vals = {c: float(v) for c, v in re.findall(r'<[\w-]+:SegmentRevenue\b[^>]*contextRef="([^"]+)"[^>]*>\s*([-\d.]+)\s*<', xml) if c in hot}
    if len(set(vals.values())) > 1:   # same FourD-with-quarter-dates mislabel: keep the One* (quarter) column
        vals = {c: v for c, v in vals.items() if c.startswith("One")}
    assert len(set(vals.values())) <= 1, vals
    return next(iter(vals.values())) / 1e7 if vals else None


def ebitda(f):
    p, fc, da, oi = (f[k] for k in ("ProfitBeforeExceptionalItemsAndTax", "FinanceCosts",
                                    "DepreciationDepletionAndAmortisationExpense", "OtherIncome"))
    return None if None in (p, fc, da) else p + fc + da - (oi or 0.0)


def filings(s, sym, basis="Consolidated"):
    """[(quarter_end date, filed_at IST str, xbrl url, seq)] originals of one basis (Consolidated/Standalone) from both endpoints."""
    out = []
    for x in s.get(f"https://www.nseindia.com/api/corporates-financial-results?index=equities&symbol={quote(sym, safe='')}&period=Quarterly",
                   timeout=40).json():
        # the legacy endpoint calls standalone results 'Non-Consolidated'; the integrated endpoint calls them 'Standalone'
        if x["consolidated"] == ("Non-Consolidated" if basis == "Standalone" else basis) and x.get("xbrl", "").endswith(".xml"):
            out.append((d(x["toDate"], "%d-%b-%Y").date(), d(x["broadCastDate"], "%d-%b-%Y %H:%M:%S"), x["xbrl"], x["seqNumber"]))
    page, seen = 1, 0
    while True:
        j = s.get(f"https://www.nseindia.com/api/integrated-filing-results?index=equities&symbol={quote(sym, safe='')}&page={page}", timeout=40).json()
        rows = j.get("data") or []
        for x in rows:
            if (x.get("type") == "Integrated Filing- Financials" and x.get("consolidated") == basis
                    and x.get("type_Sub") == "Original" and (x.get("xbrl") or "").endswith(".xml")):
                out.append((d(x["qe_Date"], "%d-%b-%Y").date(), d(x["broadcast_Date"], "%d-%b-%Y %H:%M:%S"), x["xbrl"], x["seq_Id"]))
        seen += len(rows)
        if not rows or seen >= int(j.get("totalCount") or 0):
            break
        page += 1; time.sleep(0.7)
    return out


def session():
    s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    s.get("https://www.nseindia.com", timeout=40)
    return s


def main(asof):
    s = session()
    rows = []
    for sym in SYMS:
        (RAW / sym).mkdir(parents=True, exist_ok=True)
        # NSE's listing drops filings between calls: keep a union by filing id so a rerun never loses a quarter
        lp = RAW / sym / "listing.json"
        known = {x[3]: x for x in json.loads(lp.read_text(encoding="utf-8"))} if lp.exists() else {}
        for q, at, url, seq in filings(s, sym):
            known.setdefault(seq, [q.isoformat(), at.isoformat(), url, seq])
        lp.write_text(json.dumps(sorted(known.values()), indent=0), encoding="utf-8")
        first = {}
        for q, at, url, seq in ((date.fromisoformat(a), datetime.fromisoformat(b), u, k) for a, b, u, k in known.values()):
            if q >= FROM and (q not in first or at < first[q][0]):
                first[q] = (at, url, seq)
        for q in sorted(first):
            at, url, seq = first[q]
            p = RAW / sym / f"{q}_{seq}.xml"
            if not p.exists():
                p.write_bytes(s.get(url, timeout=60).content); time.sleep(0.5)
            f = quarter_facts(p.read_text(encoding="utf-8", errors="replace"), q)
            rows.append({"symbol": sym, "quarter_end": q.isoformat(), "filed_at_ist": at.isoformat(), "xbrl": url,
                         "revenue": f["RevenueFromOperations"],
                         "hotel_revenue": f["hotel_segment_revenue"] if f["hotel_segment_revenue"] is not None else f["RevenueFromOperations"],
                         "hotel_revenue_basis": "segment" if f["hotel_segment_revenue"] is not None else "total (no segments reported)",
                         "other_income": f["OtherIncome"], "ebitda": ebitda(f), "facts": f})
        time.sleep(1)
    out = ROOT / f"data/processed/quarterly_results_{asof}.json"
    out.write_text(json.dumps({"fetched_at": asof, "source": "NSE XBRL (legacy + integrated filing), consolidated, earliest original",
                               "unit": "INR crore", "rows": rows}, indent=1), encoding="utf-8")
    return rows


UNI = ROOT / "data/processed/quarterly_universe"


def symbol_rows(s, sym):
    """Same rule as main(): union listing, earliest consolidated original per quarter, quarter-context facts."""
    (RAW / sym).mkdir(parents=True, exist_ok=True)
    lp = RAW / sym / "listing.json"
    known = {x[3]: x for x in json.loads(lp.read_text(encoding="utf-8"))} if lp.exists() else {}
    for q, at, url, seq in filings(s, sym):
        known.setdefault(seq, [q.isoformat(), at.isoformat(), url, seq])
    lp.write_text(json.dumps(sorted(known.values()), indent=0), encoding="utf-8")
    basis = "consolidated"
    if not known:                  # no subsidiaries -> NSE has only standalone filings; use them, labelled, never mixed with consolidated
        lp = RAW / sym / "listing_standalone.json"
        known = {x[3]: x for x in json.loads(lp.read_text(encoding="utf-8"))} if lp.exists() else {}
        for q, at, url, seq in filings(s, sym, "Standalone"):
            known.setdefault(seq, [q.isoformat(), at.isoformat(), url, seq])
        lp.write_text(json.dumps(sorted(known.values()), indent=0), encoding="utf-8")
        basis = "standalone"
    first = {}
    for q, at, url, seq in ((date.fromisoformat(a), datetime.fromisoformat(b), u, k) for a, b, u, k in known.values()):
        if q >= FROM and (q not in first or at < first[q][0]):
            first[q] = (at, url, seq)
    rows = []
    for q in sorted(first):
        at, url, seq = first[q]
        p = RAW / sym / f"{q}_{seq}.xml"
        if not p.exists():
            r = s.get(url, timeout=60)
            if r.status_code != 200 or b"<" not in r.content[:200]:
                continue                                   # not stored: retried next run
            p.write_bytes(r.content); time.sleep(0.5)
        f = quarter_facts(p.read_text(encoding="utf-8", errors="replace"), q)
        rows.append({"symbol": sym, "quarter_end": q.isoformat(), "filed_at_ist": at.isoformat(), "xbrl": url, "basis": basis,
                     "revenue": f["RevenueFromOperations"], "other_income": f["OtherIncome"], "ebitda": ebitda(f), "facts": f})
    return rows


def reparse_cached():
    """Recompute facts of every stored universe row from its cached XBRL (no network): picks up tags added to TAGS later."""
    n = 0
    for fp in sorted(UNI.glob("*.json")):
        j = json.loads(fp.read_text(encoding="utf-8")); changed = False
        for r in j["rows"]:
            seq = {u: k for _, _, u, k in json.loads(((RAW / r["symbol"] / "listing.json") if r.get("basis", "consolidated") == "consolidated"
                   else (RAW / r["symbol"] / "listing_standalone.json")).read_text(encoding="utf-8"))}.get(r["xbrl"])
            p = RAW / r["symbol"] / f"{r['quarter_end']}_{seq}.xml"
            if seq and p.exists():
                f = quarter_facts(p.read_text(encoding="utf-8", errors="replace"), date.fromisoformat(r["quarter_end"]))
                if f != r.get("facts"):
                    r["facts"] = f; changed = True; n += 1
        if changed:
            fp.write_text(json.dumps(j, indent=0), encoding="utf-8")
    return n


def universe(asof, max_syms):
    """Resumable: a symbol is refetched only if its file is older than 30 days or the company has filed results since; oldest (or never-fetched) first."""
    UNI.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    syms = sorted({a for (a,) in con.execute("""SELECT a.alias FROM entity_alias a JOIN entity e ON e.isin = a.isin
                                                WHERE a.alias_type = 'nse_symbol' AND e.isin LIKE 'IN%'""")} - set(SYMS))
    try:                           # names with an open thesis go first among those due (their nightly checks wait on these filings)
        pri = {a for (a,) in con.execute("SELECT DISTINCT symbol FROM thesis WHERE status = 'open'")}
    except sqlite3.OperationalError:
        pri = set()
    filed = dict(con.execute("""SELECT a.alias, date(max(substr(n.announced_at, 1, 10)), '+2 days') FROM news_item n JOIN entity_alias a ON a.isin = n.isin AND a.alias_type = 'nse_symbol'
                                WHERE n.event_type = 'Outcome of Board Meeting' GROUP BY 1"""))
    con.close()                    # any board-meeting outcome counts: one filer in twelve does not mention results in the headline (28 of 342 in Q2 FY27)
    def age(sym):                  # an empty file written before the standalone fallback (v2 source) is due again
        f = UNI / f"{sym}.json"
        if not f.exists():
            return ""
        j = json.loads(f.read_text(encoding="utf-8"))
        return "" if not j["rows"] and ("standalone" not in j["source"] or "&" in sym) else j["fetched_at"]      # M&M and four others came back empty until 2026-12-24: the "&" was not encoded
    cutoff = date.fromordinal(date.fromisoformat(asof).toordinal() - 30).isoformat()
    todo = [x for x in sorted(syms, key=lambda x: (x not in pri, age(x))) if age(x) < cutoff or filed.get(x, "") >= age(x)][:max_syms]      # results announced since the last fetch; the XBRL can follow days later, so look again for two more nights
    s, done, fail = session(), 0, []
    for sym in todo:
        try:
            rows = symbol_rows(s, sym)
        except (requests.RequestException, ValueError) as e:     # NSE throttles: back off, keep going, retry next run
            fail.append(f"{sym}: {type(e).__name__}"); time.sleep(20); s = session(); continue
        (UNI / f"{sym}.json").write_text(json.dumps({"fetched_at": asof, "symbol": sym, "unit": "INR crore", "rows": rows,
                                                     "source": "NSE XBRL, consolidated (standalone only if no consolidated filing exists), earliest original"}, indent=0), encoding="utf-8")
        done += 1; time.sleep(1)
    return done, fail, len(syms) - sum(1 for x in syms if age(x))


def nii(f):
    """Bank net interest income = interest earned - interest expended (both as filed); None unless both are present."""
    e, x = f.get("InterestEarned"), f.get("InterestExpended")
    return None if e is None or x is None else e - x


def scale_outlier(r, rows):
    """True when a quarter's revenue is 30x or more away from the median of the company's other quarters (needs >= 4 others).
    COROMANDEL Q4FY26 tagged 600,366,000 INR (60 cr) for ~6,004 cr, its annual figure equally 100x low: a filer scale error.
    The whole filing is refused (every line shares the error): no value, never a rescaled guess."""
    v = r.get("revenue")
    others = sorted(x["revenue"] for x in rows if x is not r and x.get("revenue") and x["revenue"] > 0)
    if not v or v <= 0 or len(others) < 4:
        return False
    m = others[len(others) // 2]
    if not (1 / 30 < v / m < 30):
        return True
    # IGIL Q1FY27 (stated 'Lakhs'): every figure 10x low, share capital included. Capital off by a power of ten AND revenue off by about the same
    # power = a unit error. Capital alone is a tagging slip or a bonus issue (revenue does not move); revenue alone is business.
    cap = lambda x: (x.get("facts") or {}).get("paid_up_capital")
    caps = sorted(cap(x) for x in rows if x is not r and cap(x))
    if not cap(r) or len(caps) < 4:
        return False
    ratio = cap(r) / caps[len(caps) // 2]
    return any(abs(ratio / p - 1) < 0.03 and 0.4 < v / m / p < 2.5 for p in (0.001, 0.01, 0.1, 10, 100, 1000))


def load_universe(con):
    """company_financials rows from quarterly_universe/*.json; idempotent (skips rows already present)."""
    isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    n = 0
    for f in sorted(UNI.glob("*.json")) if UNI.exists() else []:
        j = json.loads(f.read_text(encoding="utf-8"))
        for r in j["rows"]:
            if scale_outlier(r, j["rows"]):
                print(f"refused {r['symbol']} {r['quarter_end']}: revenue {r['revenue']} fails the unit check against the company's other quarters (filer scale error)")
                continue
            for item, v, ver in (("revenue", r["revenue"], "verified"), ("other_income", r["other_income"], "verified"),
                                 ("ebitda", r["ebitda"], "inferred"),
                                 ("interest_earned", (r.get("facts") or {}).get("InterestEarned"), "verified"),
                                 ("net_interest_income", nii(r.get("facts") or {}), "inferred")):
                if v is None or r["symbol"] not in isin or con.execute(
                        "SELECT 1 FROM company_financials WHERE isin = ? AND period_end = ? AND line_item = ? AND source_url = ?",
                        (isin[r["symbol"]], r["quarter_end"], item, r["xbrl"])).fetchone():
                    continue
                con.execute("""INSERT INTO company_financials (isin, period_end, period_type, basis, line_item, value, unit, source_type,
                               source, source_url, announced_at, fetched_at, verification) VALUES (?,?,'Q',?,?,?,'INR cr','filing',?,?,?,?,?)""",
                            (isin[r["symbol"]], r["quarter_end"], r.get("basis", "consolidated"), item, v,
                             "NSE XBRL" + ({"ebitda": "; = PBT pre-exceptional + finance cost + D&A - other income",
                                            "net_interest_income": "; = interest earned - interest expended"}.get(item, "")),
                             r["xbrl"], r["filed_at_ist"] + "+05:30", j["fetched_at"], ver))
                n += 1
    con.commit()
    return n



def _selftest():
    assert nii({}) is None and nii({"InterestEarned": 10.0}) is None and nii({"InterestEarned": 10.0, "InterestExpended": 6.5}) == 3.5
    xml = ('<xbrli:context id="OneD"><xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate>'
           '</xbrli:period></xbrli:context><xbrli:context id="FourD"><xbrli:period><xbrli:startDate>2026-04-01</xbrli:startDate>'
           '<xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>'
           '<in-capmkt:RevenueFromOperations contextRef="OneD" unitRef="INR">3613778000</in-capmkt:RevenueFromOperations>'
           '<in-capmkt:RevenueFromOperations contextRef="FourD" unitRef="INR">7059839000</in-capmkt:RevenueFromOperations>'
           '<in-capmkt:OtherIncome contextRef="OneD">24414000</in-capmkt:OtherIncome>'
           '<in-capmkt:FinanceCosts contextRef="OneD">364274000</in-capmkt:FinanceCosts>'
           '<in-capmkt:DepreciationDepletionAndAmortisationExpense contextRef="OneD">366079000</in-capmkt:DepreciationDepletionAndAmortisationExpense>'
           '<in-capmkt:ProfitBeforeExceptionalItemsAndTax contextRef="OneD">891269000</in-capmkt:ProfitBeforeExceptionalItemsAndTax>')
    qs = [{"revenue": x} for x in (7042.3, 9654.1, 8779.5, 8164.8, 10294.1)]
    assert scale_outlier({"revenue": 60.04}, qs) and not scale_outlier({"revenue": 6003.7}, qs) and not scale_outlier({"revenue": 60.0}, qs[:3])
    qc = [{"revenue": x, "facts": {"paid_up_capital": 86.43}} for x in (300.9, 303.7, 319.7, 368.6, 398.0)]
    assert scale_outlier({"revenue": 37.1, "facts": {"paid_up_capital": 8.643}}, qc)                # IGIL: both 10x low
    assert not scale_outlier({"revenue": 371.0, "facts": {"paid_up_capital": 8.643}}, qc)           # capital mis-tagged, revenue fine
    assert not scale_outlier({"revenue": 37.1, "facts": {"paid_up_capital": 86.43}}, qc)            # a real collapse in revenue
    f = quarter_facts(xml, date(2026, 9, 30))
    assert abs(f["RevenueFromOperations"] - 361.3778) < 1e-9          # quarter, not the half-year context
    assert abs(ebitda(f) - (89.1269 + 36.4274 + 36.6079 - 2.4414)) < 1e-9


if __name__ == "__main__" and "--reparse" in sys.argv:          # offline: new TAGS from cached XBRL, then load new line items
    _selftest()
    print("rows re-read:", reparse_cached(), "; new company_financials rows:", load_universe(sqlite3.connect(ROOT / "data/research.db", timeout=60)))
    sys.exit()

if __name__ == "__main__" and "--universe" in sys.argv:
    _selftest()
    mx = next((int(x.split("=")[1]) for x in sys.argv if x.startswith("--max-syms=")), 60)
    a = next((x for x in sys.argv[1:] if not x.startswith("--")), "2026-12-15")
    done, fail, never = universe(a, mx)
    c = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    print(f"fetched {done} symbols, {len(fail)} failed {fail[:5]}; {never} never fetched before this run; loaded {load_universe(c)} new rows")
    sys.exit()

if __name__ == "__main__":
    _selftest()
    rows = main(sys.argv[1] if len(sys.argv) > 1 else "2026-12-15")
    for r in rows:
        print(r["symbol"], r["quarter_end"], r["filed_at_ist"][:16], f"rev {r['revenue']:.1f}" if r["revenue"] else "rev NONE", f"hotel {r['hotel_revenue']:.1f} ({r['hotel_revenue_basis'][:7]})" if r["hotel_revenue"] else "",
              f"ebitda {r['ebitda']:.1f}" if r["ebitda"] is not None else "ebitda NONE")
