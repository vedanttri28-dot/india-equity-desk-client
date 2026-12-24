"""Estimates basis guard (T034, RULES §4.5): a surprise = as-filed actual minus vendor consensus is only meaningful when
both are on the same basis. Yahoo uses STANDALONE figures for some group companies (vendor check 2026-12-16).

Status per symbol from the newest outputs/estimates_vendor_check_<date>.csv (year-ago quarterly revenue, Yahoo vs the
consolidated as-filed value):
  ok        every comparison 'match' (within 2%)
  near      worst comparison 2-10% off: EXCLUDED (a 2-10% basis gap is the size of a typical surprise)
  mismatch  any comparison > 10% off: EXCLUDED
  unchecked never compared: EXCLUDED (fail closed)
Any code computing a surprise must call surprise_allowed() / require_surprise_basis() first.
"""
import csv, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = """CREATE TABLE IF NOT EXISTS estimate_basis (symbol TEXT PRIMARY KEY, status TEXT NOT NULL
            CHECK (status IN ('ok','near','mismatch')), n_checks INTEGER, worst_ratio REAL, source_file TEXT)"""


def classify(rows):
    """rows: [(verdict, ratio)] for one symbol -> (status, worst ratio)."""
    worst = max(rows, key=lambda r: abs(float(r[1]) - 1))[1]
    v = {r[0] for r in rows}
    return ("mismatch" if "MISMATCH" in v else "near" if "near" in v else "ok"), float(worst)


def load(con):
    files = sorted((ROOT / "outputs").glob("estimates_vendor_check_*.csv"))
    con.execute(SCHEMA)
    by = {}
    if not files:
        return 0
    with files[-1].open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by.setdefault(r["symbol"], []).append((r["verdict"], r["ratio"]))
    if not by:                     # an empty check file must not wipe the gate
        raise ValueError(f"{files[-1].name} holds no comparisons; estimate_basis left as it is")
    con.execute("DELETE FROM estimate_basis")
    con.executemany("INSERT INTO estimate_basis VALUES (?,?,?,?,?)",
                    [(s, *classify(v)[:1], len(v), classify(v)[1], files[-1].name) for s, v in by.items()])
    return len(by)


def surprise_allowed(con, symbol):
    r = con.execute("SELECT status FROM estimate_basis WHERE symbol = ?", (symbol,)).fetchone()
    return bool(r) and r[0] == "ok"


def require_surprise_basis(con, symbols):
    """-> the subset allowed; raises if called with nothing allowed (a surprise study with no valid names is a bug)."""
    ok = [s for s in symbols if surprise_allowed(con, s)]
    if symbols and not ok:
        raise ValueError("no symbol has a verified estimates basis; run the vendor check first")
    return ok


def _selftest():
    assert classify([("match", "1.0"), ("match", "0.99")]) == ("ok", 0.99)
    assert classify([("match", "1.0"), ("near", "0.928")])[0] == "near"
    assert classify([("near", "0.939"), ("MISMATCH", "0.898")]) == ("mismatch", 0.898)
    con = sqlite3.connect(":memory:")
    con.execute(SCHEMA)
    con.executemany("INSERT INTO estimate_basis VALUES (?,?,?,?,?)", [("A", "ok", 2, 1.0, "t"), ("B", "mismatch", 2, 0.48, "t")])
    assert surprise_allowed(con, "A") and not surprise_allowed(con, "B") and not surprise_allowed(con, "NEVERCHECKED")
    assert require_surprise_basis(con, ["A", "B", "C"]) == ["A"]
    try:
        require_surprise_basis(con, ["B"]); raise AssertionError("must refuse")
    except ValueError:
        pass


if __name__ == "__main__":
    _selftest()
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    print("symbols classified:", load(con)); con.commit()
    print(dict(con.execute("SELECT status, count(*) FROM estimate_basis GROUP BY status").fetchall()))
