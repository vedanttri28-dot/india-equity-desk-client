"""The supply chain page: who sells to whom (official 2023-24 accounts, scripts/supply_use.py) and how the listed companies of each sector moved.

The arrows describe the economy, not named companies and not a test. Nothing in the engine reads this. Self-test: python dashboard/supply.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "scripts")]
import explore as E  # noqa: E402
import today as T  # noqa: E402

FILE = HERE.parent / "data/processed/supply_use_2023-24.json"
SPANS = ("d1", "w1", "m1", "y1")


def table():
    return E.cached("supply_table", 86400, lambda: json.loads(FILE.read_text(encoding="utf-8")))


def place(con):
    """isin -> sector on this map, from the newest NSE basic industry we hold."""
    to = {b: k for k, n in table()["nodes"].items() for b in n["basic"]}
    return {i: to[b] for i, b in con.execute("SELECT isin, basic_industry FROM company_classification ORDER BY snapshot_date") if b in to}


def supply(con, key=None):
    import markets
    d, at, h = table(), place(con), markets.heat(con)
    by = {}
    for r in h["rows"]:
        if r["isin"] in at:
            by.setdefault(at[r["isin"]], []).append(r)
    nodes = {}
    for k, n in d["nodes"].items():
        l = by.get(k, [])                                  # already largest first
        move = {}
        for s in SPANS:
            g = [r for r in l if r[s] is not None]
            w = sum(r["mcap"] for r in g)
            move[s] = round(sum(r[s] * r["mcap"] for r in g) / w, 2) if w else None
        nodes[k] = {**{x: v for x, v in n.items() if x != "basic"}, **move, "count": len(l), "top": [{x: r[x] for x in ("isin", "symbol", "name", "mcap", *SPANS)} for r in l[:12]]}
    out = {"start": key if key in nodes else at.get(key), "asof": h["asof"], "stages": d["stages"], "nodes": nodes, "flows": d["flows"], "between": d["between_industries"], "url": d["url"],
           "note": "From the Ministry of Statistics' Supply and Use Tables for the year to March 2024, first released in May 2026 and last corrected in November 2026. An arrow is the value of that kind of goods or services used by the buying industry, "
                   "at the price the buyer pays, so it includes imports, transport and shop margins. Grouping its 155 products and 67 industries into these sectors is our work. It shows industries, not contracts between named companies. \"Other factory goods\" is the table's own catch-all line. When an industry buys construction, that is most likely building repairs."}
    T.assert_plain(out, skip=E.SKIP + ("start", "flows"))
    return out


def _selftest(con=None):
    import supply_use
    d = supply_use.build()                                  # the stored file must be what the raw workbook still gives
    assert json.loads(FILE.read_text(encoding="utf-8")) == json.loads(json.dumps(d)), "stored table differs from the workbook"
    if con:
        s = supply(con, "INE081A01020")                     # Tata Steel
        assert s["start"] == "steel" and s["nodes"]["finance"]["count"] > 60 and sum(n["count"] for n in s["nodes"].values()) > 480
        assert supply(con, "nonsense")["start"] is None
        f = {(a, b): v for a, b, v in s["flows"]}
        for k, n in s["nodes"].items():
            assert k in ("homes", "state", "assets", "exports") or abs(sum(v for (a, b), v in f.items() if a == k) - n["total"]) <= max(40, .035 * n["total"]), (k, n["total"])
    print("supply self-test ok")


if __name__ == "__main__":
    _selftest(T.db() if hasattr(T, "db") else __import__("sqlite3").connect(f"file:{(HERE.parent / 'data/research.db').as_posix()}?mode=ro", uri=True))
