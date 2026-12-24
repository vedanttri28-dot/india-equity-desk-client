"""Correction audit trail (roadmap 11.10): every manual change to stored data gets one row, written when the change is made.

    python scripts/corrections.py list            print the log
    python scripts/corrections.py seed            add the corrections made before this table existed (idempotent)

In code: corrections.record(con, table, action, rows, reason, backup=None, by="claude") inside the same transaction as the
change. The table is append-only and carried by init_db (PRESERVE). Rows a rebuild would reproduce (derived tables) are
still logged: the log says what was changed by hand, not what is primary.
"""
import sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = """CREATE TABLE IF NOT EXISTS data_correction (id INTEGER PRIMARY KEY, made_at TEXT NOT NULL, tbl TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('delete','update','restore','suppress','refuse_load','overwrite')),
  n_rows INTEGER, reason TEXT NOT NULL, backup TEXT, made_by TEXT NOT NULL, UNIQUE (made_at, tbl, action))"""

SEED = [  # corrections made on 2026-12-17 before this table existed; made_at = time of the evidence named in the reason
    ("2026-12-17T19:07:47+05:30", "disclosure_gap", "restore", 50,
     "[time = pre-restore backup file] 18:49 catch-up of gap_universe/gap_peer re-issued every cross-sector gap id; the 50 worksheet gaps were matched back to their old ids (gap_ids.restore)",
     "data/backups/disclosure_gap_before_id_restore_2026-12-17.csv"),
    ("2026-12-17T15:33:06+05:30", "forward_prediction", "suppress", 6,
     "[time = forward.py backup taken just before the change] one headline hit brent and cpi on the same sectors with opposite signs; the cpi rows were suppressed (suppressed_reason), kept, never scored (forward.dedupe_news)",
     None),
    ("2026-12-17T18:50:00+05:30", "data/raw/catalysts", "overwrite", 1,
     "[time approximate, ~18:50 per state/blockers.md] the 15:25 catalyst raw board-meeting response (2026-12-17_2027-03-17) was overwritten by a rerun before the never-overwrite fix; sha256 of the lost file d4a912be... in state/blockers.md",
     None),
    ("2026-12-17T20:11:38+05:30", "company_financials", "delete", 3,
     "[time = backup file] COROMANDEL Q4FY26 XBRL tags revenue 100x low (600,366,000 INR = 60 cr vs ~6,004 cr); the filing is now refused at load (fetch_quarterly.scale_outlier); raw XBRL kept",
     "data/backups/company_financials_coromandel_q4fy26_scale_error_2026-12-17.csv"),
]


ACTIONS = ("delete", "update", "restore", "suppress", "refuse_load", "overwrite")


def record(con, tbl, action, rows, reason, backup=None, by="claude", made_at=None):
    if action not in ACTIONS or not reason:   # INSERT OR IGNORE would swallow a CHECK failure silently
        raise ValueError(f"bad correction: action {action!r}, reason {reason!r}")
    con.execute(SCHEMA)
    con.execute("INSERT OR IGNORE INTO data_correction (made_at, tbl, action, n_rows, reason, backup, made_by) VALUES (?,?,?,?,?,?,?)",
                (made_at or datetime.now(IST).isoformat(timespec="seconds"), tbl, action, rows, reason, backup, by))


def _selftest():
    con = sqlite3.connect(":memory:")
    record(con, "t", "delete", 1, "why", made_at="2026-01-01T00:00:00+05:30")
    record(con, "t", "delete", 1, "why", made_at="2026-01-01T00:00:00+05:30")      # same correction twice: one row
    assert con.execute("SELECT count(*) FROM data_correction").fetchone()[0] == 1
    try:
        record(con, "t", "rename", 1, "x"); raise AssertionError("bad action accepted")
    except ValueError:
        pass


if __name__ == "__main__":
    _selftest()
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    con.execute(SCHEMA)
    if sys.argv[1:2] == ["seed"]:
        for m, t, a, n, r, b in SEED:
            record(con, t, a, n, r, b, made_at=m)
        con.commit()
    for r in con.execute("SELECT made_at, tbl, action, n_rows, reason, backup FROM data_correction ORDER BY made_at"):
        print(" | ".join("" if x is None else str(x) for x in r))
