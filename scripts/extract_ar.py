"""Bottom-up exposure extraction from annual reports (SPEC §5, §16 step 5).

Two halves:
  1. `pages`  : PDF -> per-page text cache (data/processed/annual_reports/<SYM>_<FY>.pages.json).
  2. `locate` : print pages whose text matches each exposure's search terms, with a snippet, so a human
                reads the note and records the figure in data/processed/exposures/<SYM>_<FY>.json.
`verify_quotes` (used by init_db) asserts every recorded quote occurs on the cited page: a figure
without its source text never enters the DB.

python scripts/extract_ar.py pages  <SYM> <FY> <pdf>
python scripts/extract_ar.py locate <SYM> <FY> [exposure_id]
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "processed" / "annual_reports"

# where each bottom-up exposure lives in an Indian annual report (Ind AS 107 notes, Schedule III, Rule 8 disclosures)
TERMS = {
    "BU.fuel_cost_share": [r"power and fuel", r"power & fuel", r"total expenses"],
    "BU.fx_revenue_share": [r"foreign exchange earnings", r"earnings in foreign"],
    "BU.fx_cost_share": [r"foreign exchange outgo", r"expenditure in foreign"],
    "BU.floating_debt_share": [r"variable rate borrowings", r"floating rate", r"fixed rate borrowings"],
    "BU.rate_sensitivity_disclosed": [r"interest rate sensitivity", r"increase in basis points", r"basis points"],
    "BU.fx_sensitivity_disclosed": [r"foreign currency sensitivity", r"currency sensitivity"],
    "BU.hedge_ratio": [r"unhedged", r"hedged foreign currency", r"forward contract"],
    "BU.operating_leverage": [r"employee benefits expense", r"rent", r"total expenses"],
}


FX_PAGE = re.compile(r"foreign\s+exchange\s+(?:earn|outgo|used|inflow)|(?:earnings|expenditure)\s+in\s+foreign|exchange\s+earnings", re.I)
PL_PAGE = [re.compile(x, re.I) for x in (r"employee\s+benefit", r"finance\s+cost", r"depreciation", r"revenue\s+from\s+(?:operations|contract)")]


def table_page(t):
    return bool(FX_PAGE.search(t)) or all(rx.search(t) for rx in PL_PAGE)


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def doubled(t):
    """A PDF that lays its text down twice (GLAND FY2026) comes out of pdfplumber as 'CCoosstt ooff'. More than half the words doubled = unusable."""
    w = [x for x in t.split() if len(x) >= 6]
    return len(w) > 20 and sum(len(x) % 2 == 0 and x[::2] == x[1::2] for x in w) > len(w) / 2


def build_pages(sym, fy, pdf):
    """pdfium reads every page (seconds, little memory); the pages that carry the tables we read by hand are read again with
    pdfplumber, which keeps a table row on one line. Until 2026-12-19 pdfplumber read all pages (3 minutes, 2 GB per report)."""
    import pypdfium2
    out = CACHE / f"{sym}_{fy}.pages.json"
    CACHE.mkdir(parents=True, exist_ok=True)
    doc = pypdfium2.PdfDocument(str(pdf))
    pages, engine = [doc[i].get_textpage().get_text_range().replace("\r\n", "\n") for i in range(len(doc))], "pypdfium2"
    doc.close()
    want = [i for i, t in enumerate(pages) if table_page(t)]
    try:
        import pdfplumber
        with pdfplumber.open(pdf) as d:
            for i in want:
                p = d.pages[i]
                t = p.extract_text()
                if t and not doubled(t):
                    pages[i] = t
                p.close()
        engine = f"pypdfium2, pdfplumber on {len(want)} table pages"
    except Exception:              # pdfminer cannot parse some PDFs (HYUNDAI, NESTLEIND): the pdfium text stays
        pass
    out.write_text(json.dumps({"pdf": str(Path(pdf).as_posix()), "engine": engine, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return out, len(pages)


def load_pages(sym, fy):
    return json.loads((CACHE / f"{sym}_{fy}.pages.json").read_text(encoding="utf-8"))["pages"]


def locate(sym, fy, only=None, width=160):
    pages = load_pages(sym, fy)
    for eid, pats in TERMS.items():
        if only and eid != only:
            continue
        print(f"\n== {eid}")
        for pat in pats:
            hits = [(i + 1, m.start()) for i, t in enumerate(pages) for m in re.finditer(pat, t, re.I)]
            print(f"  /{pat}/: {len(hits)} hits on pages {sorted({h[0] for h in hits})[:25]}")


def num(x):
    """Indian-format figure from a filing: '1,49,021.06' -> 149021.06, '(805.02)' -> -805.02."""
    if re.search(r" [+-] ", x):    # a disclosed total split over lines, or gross less a printed line: each term is checked against a quote
        t = re.split(r" ([+-]) ", x)
        return num(t[0]) + sum(num(v) * (1 if op == "+" else -1) for op, v in zip(t[1::2], t[2::2]))
    x = x.strip()
    neg = x.startswith("(") and x.endswith(")")
    v = float(x.strip("()").replace(",", ""))
    return -v if neg else v


def verify_record(rec, pages):
    """Every quote must sit on its cited page; every component string must sit inside one of the quotes.
    Returns a list of failures (empty = clean)."""
    bad = []
    for it in rec["items"]:
        for pg, q in it["quotes"]:
            if not (1 <= pg <= len(pages)) or norm(q) not in norm(pages[pg - 1]):
                bad.append((it["exposure_id"], f"quote not on p{pg}", q))
        for k in ("num", "den"):
            for term in (re.split(r" [+-] ", it[k]) if k in it else []):
                if not any(term in q for _, q in it["quotes"]):
                    bad.append((it["exposure_id"], f"{k} {term} not in any quote", ""))
    return bad


def estimate(it):
    f = it["formula"]
    if f == "value":
        return float(it["value"])
    n, d = num(it["num"]), num(it["den"])
    k = float(it.get("scale", 1))  # unit change num->den (e.g. rupees -> crore = 1e-7); both units must be quoted in the item
    return k * n / d if f == "num/den" else n / (n + d) if f == "num/(num+den)" else None


def load_record(path):
    """-> (record, [(exposure_id, estimate, item)]); raises if any quote or component fails."""
    rec = json.loads(Path(path).read_text(encoding="utf-8"))
    bad = verify_record(rec, load_pages(rec["symbol"], rec["fy"]))
    if bad:
        raise ValueError(f"{path}: {bad}")
    return rec, [(it["exposure_id"], estimate(it), it) for it in rec["items"]]


def _selftest():
    pages = ["Power and fuel   12.5\nTotal expenses 100", "nothing"]
    rec = {"items": [{"exposure_id": "x", "formula": "num/den", "num": "12.5", "den": "100",
                      "quotes": [[1, "power and fuel 12.5"], [1, "Total expenses 100"]]}]}
    assert verify_record(rec, pages) == [] and estimate(rec["items"][0]) == 0.125
    rec["items"][0]["quotes"][0][0] = 2
    assert verify_record(rec, pages)[0][1] == "quote not on p2"
    rec["items"][0]["quotes"][0][0] = 1; rec["items"][0]["num"] = "13.5"
    assert "not in any quote" in verify_record(rec, pages)[0][1]
    assert estimate({"formula": "num/den", "num": "1,00,00,000", "den": "2", "scale": 1e-7}) == 0.5
    two = {"items": [{"exposure_id": "y", "formula": "num/den", "num": "12.5 + 7.5", "den": "100",
                      "quotes": [[1, "power and fuel 12.5"], [1, "Total expenses 100"]]}]}
    assert "7.5 not in any quote" in verify_record(two, pages)[0][1]
    two["items"][0]["num"] = "12.5 + 12.5"
    assert verify_record(two, pages) == [] and estimate(two["items"][0]) == 0.25
    assert num("1,49,021.06") == 149021.06 and num("(805.02)") == -805.02
    assert table_page("Employee benefits expense 1 Finance costs 2 Depreciation 3 Revenue from\noperations 4") and not table_page("Finance costs")
    assert doubled("CCoosstt mmaatteerriiaallss " * 30) and not doubled("Cost materials consumed " * 30)
    assert table_page("(C) Foreign  Exchange\nEarnings and outgo: 5")
    assert num("100 - 30 + 5") == 75 and num("10 - (5)") == 15


if __name__ == "__main__":
    _selftest()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "selftest"
    if cmd == "pages":
        print(build_pages(*sys.argv[2:5]))
    elif cmd == "locate":
        locate(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        print("extract_ar selftest ok")
