"""Compliance gate (SPEC §14). Fail closed: every name is restricted unless the operator has cleared it
in config/restricted_list.csv for the date in question. Missing file, bad row, unknown name -> restricted.
Not legal advice.
"""
import csv
from pathlib import Path

LIST = Path(__file__).resolve().parents[2] / "config" / "restricted_list.csv"
FIELDS = ["isin", "status", "cleared_from", "cleared_to", "cleared_by", "note"]


def is_restricted(isin, date, path=LIST):
    """True unless a row says status=cleared with cleared_from <= date <= cleared_to (both required)."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error):
        return True
    for r in rows:
        if (r.get("isin") == isin and (r.get("status") or "").strip().lower() == "cleared"
                and r.get("cleared_from") and r.get("cleared_to") and r.get("cleared_by")
                and r["cleared_from"] <= date <= r["cleared_to"]):
            return False
    return True


def _selftest(tmp):
    p = Path(tmp) / "r.csv"
    assert is_restricted("X", "2026-12-15", p)                         # no file
    p.write_text("isin,status,cleared_from,cleared_to,cleared_by,note\n"
                 "A,cleared,2026-12-01,2026-12-31,compliance,ok\n"
                 "B,cleared,2026-12-01,,compliance,no end date\n"
                 "C,restricted,2026-12-01,2026-12-31,compliance,\n", encoding="utf-8")
    assert not is_restricted("A", "2026-12-15", p)
    assert is_restricted("A", "2027-01-02", p)                         # outside window
    assert is_restricted("B", "2026-12-15", p)                         # incomplete row
    assert is_restricted("C", "2026-12-15", p) and is_restricted("Z", "2026-12-15", p)


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _selftest(d)
    print("compliance selftest ok")
