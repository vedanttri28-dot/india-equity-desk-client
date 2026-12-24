"""Point-in-time access (RULES §3). Analysis code reads fact tables only through as_of()."""
import sqlite3

# tables with announced_at + superseded_by semantics
PIT_TABLES = {"macro_series", "company_financials", "event", "news_item", "mechanical_event", "price_daily"}


def as_of(con, table, date, where="", params=()):
    """Rows knowable on `date`: announced_at <= date, and (for restatable tables) the latest
    version that was itself announced by `date`. Rows with unknown announced_at are excluded."""
    if table not in PIT_TABLES:
        raise ValueError(f"{table} is not a point-in-time table")
    cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    sql = f"SELECT * FROM {table} t WHERE t.announced_at IS NOT NULL AND t.announced_at <= ?"
    if "superseded_by" in cols:
        # a row is current at `date` unless a superseding row was already public by then
        sql += (f" AND NOT EXISTS (SELECT 1 FROM {table} s WHERE s.id = t.superseded_by"
                f" AND s.announced_at IS NOT NULL AND s.announced_at <= ?)")
        params = (date, date, *params)
    else:
        params = (date, *params)
    if where:
        sql += f" AND ({where})"
    con.row_factory = sqlite3.Row
    return con.execute(sql, params).fetchall()


def _selftest():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE company_financials (id INTEGER PRIMARY KEY, v REAL, announced_at TEXT, superseded_by INTEGER)")
    con.executemany("INSERT INTO company_financials VALUES (?,?,?,?)",
                    [(1, 100, "2026-05-20", 2), (2, 90, "2026-08-10", None), (3, 5, None, None)])
    assert [r["v"] for r in as_of(con, "company_financials", "2026-04-30")] == []          # not yet filed
    assert [r["v"] for r in as_of(con, "company_financials", "2026-06-01")] == [100]       # original
    assert [r["v"] for r in as_of(con, "company_financials", "2026-09-01")] == [90]        # restated
    try:
        as_of(con, "candidate", "2026-01-01"); raise AssertionError
    except ValueError:
        pass


if __name__ == "__main__":
    _selftest(); print("pit selftest ok")
