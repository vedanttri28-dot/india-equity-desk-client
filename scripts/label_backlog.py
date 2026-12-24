"""Operator label backlog (T029): how many rows of each human label sheet still need a y/n, so the Audit tab can show it.

Reads the newest file of each label family in outputs/ (operator-filled CSVs) and the AR hand-check flags in
data/processed/exposures/*.json; writes table label_backlog (replaced each run). Read-only toward the sheets.
Usage: python scripts/label_backlog.py
"""
import csv, json, sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
FAMILIES = {   # family -> (glob, label column, what a label decides)
    "hotel_gaps": ("gap_label_sample_*.csv", "is_real_gap (y/n)", "gap detector false-positive rate (hotels)"),
    "universe_gaps": ("gap_universe_label_sample_*.csv", "is_real_gap (y/n)", "vanished-metric detector precision"),
    "peer_gaps": ("gap_peer_label_sample_*.csv", "is_real_gap (y/n)", "peer-asymmetry detector precision"),
    "news_links": ("news_link_label_sample_*.csv", "correct", "driver-link precision per driver"),
    "concall_exposures": ("exposure_disclosure_label_sample_*.csv", "correct", "concall exposure extractor precision"),
}
SCHEMA = """CREATE TABLE IF NOT EXISTS label_backlog (family TEXT PRIMARY KEY, file TEXT, rows INTEGER, labelled INTEGER,
            label_column TEXT, decides TEXT, updated_at TEXT)"""


def is_label(v):
    return (v or "").strip().lower() in ("y", "n", "yes", "no")


def count(path, col):
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return len(rows), sum(is_label(r.get(col)) for r in rows)


def rows():
    out = []
    for fam, (pat, col, decides) in FAMILIES.items():
        files = sorted((ROOT / "outputs").glob(pat))
        if files:
            n, k = count(files[-1], col)
            out.append((fam, files[-1].relative_to(ROOT).as_posix(), n, k, col, decides))
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "data/processed/exposures").glob("*_FY2026.json")]
    ar = [r for r in recs if "extract_ar_lines" in r.get("extracted_by", "")]
    out.append(("ar_statement_lines", "data/processed/exposures/*_FY2026.json", len(ar), sum(bool(r.get("hand_checked")) for r in ar),
                "hand_checked (extract_ar_lines.py mark)", "admission of AR statement-line exposures"))
    return out


def store(con):
    con.execute(SCHEMA)
    now = datetime.now(IST).isoformat(timespec="seconds")
    con.execute("DELETE FROM label_backlog")
    r = rows()
    con.executemany("INSERT INTO label_backlog VALUES (?,?,?,?,?,?,?)", [(*x, now) for x in r])
    con.commit()
    return r


def _selftest():
    assert is_label(" Y ") and is_label("no") and not is_label("") and not is_label("maybe")


if __name__ == "__main__":
    _selftest()
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    for x in store(con):
        print(f"{x[0]:20s} {x[3]:>4}/{x[2]:<4} labelled  {x[1]}")
