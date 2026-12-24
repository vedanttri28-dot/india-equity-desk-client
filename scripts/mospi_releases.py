"""Actual CPI / IIP release dates from MoSPI's Advance Release Calendar (T021).

Source: the ARC PDF served by https://www.mospi.gov.in/api/documents/get-latest-release-calender (public GET), cached in
data/raw/macro/mospi_arc/. Each published row reads 'Released on <date> <PIB link>'; only those rows are used (planned dates
without 'Released on' are ignored). The PDF gives no time of day -> announced_at = 23:59 IST on the release date
(conservative, same rule as date-only SEBI items).
Reference month: CPI released in month R refers to R-1. IIP released on day >= 20 of R refers to R-1; earlier in the month
(e.g. 1 June) to R-2 (MoSPI's ~28-day IIP lag). Stated rule, labelled 'inferred' in the mapping field.
Coverage: only the ARC currently served (FY2026-27, releases from April 2026); earlier ARCs are not reachable from the
public endpoint, so earlier CPI/IIP rows keep announced_at NULL (excluded by as_of()).
"""
import json, re, sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARC = ROOT / "data/raw/macro/mospi_arc"
OUT = ROOT / "data/processed/mospi_releases.json"
REL = re.compile(r"Released on\s+(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})")


def ref_period(kind, rel):
    k = 1 if kind == "CPI" or rel.day >= 20 else 2
    y, m = rel.year, rel.month - k
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}"


def parse():
    import pdfplumber
    out = []
    for f in sorted(ARC.glob("*.pdf")):
        with pdfplumber.open(f) as p:
            for pg in p.pages:
                for tbl in pg.extract_tables():
                    for r in tbl:
                        line = " | ".join((x or "").replace("\n", " ") for x in r)
                        kind = "CPI" if "Consumer Price Index" in line else "IIP" if "Index of Industrial Production" in line else None
                        m = REL.search(line)
                        if not kind or not m:
                            continue
                        mon = m.group(2)[:3]
                        rel = datetime.strptime(f"{m.group(1)} {mon} {m.group(3)}", "%d %b %Y").date()
                        link = re.search(r"https://www\.pib\.gov\.in/\S.*?PRID=\s*\d+", line)
                        out.append({"kind": kind, "period": ref_period(kind, rel), "released_on": rel.isoformat(),
                                    "announced_at": f"{rel.isoformat()}T23:59:00+05:30",
                                    "pib": re.sub(r"\s+", "", link.group(0)) if link else None, "arc_file": f.name,
                                    "period_mapping": "inferred (MoSPI release lag rule)"})
    OUT.write_text(json.dumps({"built_at": datetime.now().isoformat(timespec="seconds"), "rows": out}, indent=1), encoding="utf-8")
    return out


def lookup():
    """{('CPI'|'IIP', 'YYYY-MM'): announced_at}"""
    if not OUT.exists():
        return {}
    return {(r["kind"], r["period"]): r["announced_at"] for r in json.loads(OUT.read_text(encoding="utf-8"))["rows"]}


def _selftest():
    assert ref_period("CPI", date(2026, 4, 13)) == "2026-03" and ref_period("IIP", date(2026, 4, 28)) == "2026-03"
    assert ref_period("IIP", date(2026, 6, 1)) == "2026-04" and ref_period("CPI", date(2026, 1, 12)) == "2025-12"


if __name__ == "__main__":
    _selftest()
    rows = parse()
    for r in rows:
        print(r["kind"], r["period"], r["released_on"], (r["pib"] or "")[-14:])
    print(len(rows), "releases ->", OUT)
