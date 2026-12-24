"""Load the Screener crawl (scripts/fetch_screener.py) into the snapshot tables (called by init_db).

vendor_fundamentals_snapshot  restated tables, NOT point in time (absent from core.pit.PIT_TABLES on purpose)
company_classification        NSE 4-level chain from the page's /market/ links
sector_member                 transmission_rule sector -> companies via exposure_map.json 'sector_members'
company_document              transcript / PPT / recording / annual-report links (primary docs on BSE/company sites)
"""
import json, re
from datetime import datetime
from pathlib import Path

from fetch_screener import classification

ROOT = Path(__file__).resolve().parents[1]
MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def num(t):
    t = (t or "").replace(",", "").replace("%", "").strip()
    try:
        return float(t)
    except ValueError:
        return None


def period_end(label):
    m = re.fullmatch(r"([A-Z][a-z]{2}) (\d{4})", label or "")
    if not m:
        return None
    y, mo = int(m[2]), MON[m[1]]
    nxt = datetime(y + (mo == 12), mo % 12 + 1, 1)
    return (nxt.fromordinal(nxt.toordinal() - 1)).strftime("%Y-%m-%d")


def load_db(con, asof, isin_of):
    data = json.loads((ROOT / f"data/processed/screener_{asof}.json").read_text(encoding="utf-8"))
    emap = json.loads((ROOT / "scripts/exposure_map.json").read_text(encoding="utf-8"))["sector_members"]
    fin, cls, docs, miss = [], [], [], []
    for sym, v in data.items():
        isin = isin_of.get(sym)
        if not isin or "tables" not in v:
            miss.append(sym); continue
        for st, t in v["tables"].items():
            if not t:
                continue
            for row in t["rows"]:
                for lab, cell in zip(t["columns"][1:], row[1:]):
                    unit = "%" if "%" in cell or row[0].endswith("%") else ("days" if "Days" in row[0] else "INR cr")
                    fin.append((isin, sym, st, row[0], lab, period_end(lab), num(cell), unit, v["basis"], "screener.in", v["source"], asof))
        raw = ROOT / f"data/raw/screener/{sym}_{asof}.html"
        c = classification(raw.read_text(encoding="utf-8")) if raw.exists() else {"codes": None}
        codes = (c.get("codes") or []) + [None] * 4
        cls.append((isin, sym, *codes[:4], c.get("broad_industry"), c.get("industry"), json.dumps(c.get("indices") or []), v["source"], asof))
        for cc in v["documents"]["concalls"]:
            for k in ("transcript", "ppt", "recording"):
                if cc.get(k):
                    docs.append((isin, sym, k, cc["month"], cc[k], "screener.in", asof))
        for a in v["documents"]["annual_reports"]:
            docs.append((isin, sym, "annual_report", a["title"], a["url"], "screener.in", asof))
    con.executemany("INSERT OR REPLACE INTO vendor_fundamentals_snapshot VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)", fin)
    con.executemany("INSERT OR REPLACE INTO company_classification VALUES (?,?,?,?,?,?,?,?,?,?,?)", cls)
    con.executemany("INSERT OR IGNORE INTO company_document VALUES (?,?,?,?,?,?,?)", docs)
    members, unmatched = [], []
    for sector, names in emap.items():
        if sector.startswith("_"):
            continue
        for n in names:
            col = "broad_industry" if n[:2] == "b:" else "basic_industry"
            hit = con.execute(f"SELECT isin FROM company_classification WHERE {col} = ?", (n[2:],)).fetchall()
            if not hit:
                unmatched.append(f"{sector}:{n}")
            members += [(sector, i, n, asof) for (i,) in hit]
    con.executemany("INSERT OR IGNORE INTO sector_member VALUES (?,?,?,?)", members)
    return {"fin_rows": len(fin), "classified": sum(1 for r in cls if r[2]), "docs": len(docs),
            "members": len(members), "unmatched_names": unmatched, "no_isin": miss}
