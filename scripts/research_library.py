"""Point-in-time research library (ARCHITECTURE_ROADMAP #3), 2026-12-17.

Full-text search (SQLite FTS5, BM25) over every cached earnings-call transcript and annual report, one row per PDF PAGE so
every hit cites a page. Each document carries announced_at = the exchange dissemination time:
  BSE-cached calls  -> NSE transcript filing time from call_alignment (calls without one stay undated),
  hotel NSE calls   -> NSE filing time from data/raw/transcripts/manifest.json,
  annual reports    -> NSE dissemination time from data/raw/annual_reports/manifest.json.
search(as_of=D) returns only documents with announced_at <= D (point in time); undated documents never match an as_of
query. Lives in its own file data/library.db: derived, rebuildable from raw PDFs, not part of init_db or its backups.
Text is pypdfium2's page text (fast); detectors keep using the pdfplumber cache, so wording can differ slightly.
Usage: python scripts/research_library.py build
       python scripts/research_library.py search "<words or \"a phrase\">" [--as-of=YYYY-MM-DD] [--sym=INFY] [--kind=call|annual_report] [--n=10]
"""
import json, re, sqlite3, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data/library.db"
IST_END = "T23:59:59+05:30"
SCHEMA = """
CREATE TABLE IF NOT EXISTS doc (doc_id TEXT PRIMARY KEY, symbol TEXT, isin TEXT, kind TEXT, period TEXT, announced_at TEXT,
  announced_basis TEXT, url TEXT, path TEXT, sha256 TEXT, pages INTEGER, indexed_at TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS page USING fts5(text, doc_id UNINDEXED, page_no UNINDEXED, tokenize = 'porter unicode61');
"""


def pages_of(pdf):
    import pypdfium2 as pdfium
    d = pdfium.PdfDocument(str(pdf))
    try:
        return [d[i].get_textpage().get_text_range() for i in range(len(d))]
    finally:
        d.close()


def documents(con_db):
    """Yield (doc_id, symbol, isin, kind, period, announced_at, basis, url, path, sha256) for every cached PDF."""
    filed = {cid: (t, u) for cid, t, u in con_db.execute("SELECT call_id, transcript_filed_at, coalesce(transcript_url, bse_pdf_url) FROM call_alignment")}
    isin = dict(con_db.execute("SELECT symbol, isin FROM company_classification"))
    man = json.loads((ROOT / "data/raw/transcripts_bse/manifest.json").read_text(encoding="utf-8"))
    for url, v in man.items():
        if "path" not in v:
            continue
        p = ROOT / v["path"].replace("\\", "/")
        cid = f"BSE_{v['symbol']}_{p.stem}"
        t, nse_url = filed.get(cid, (None, None))
        yield (cid, v["symbol"], isin.get(v["symbol"]), "call", v.get("month"), t, "NSE transcript filing time" if t else "undated: no NSE filing found",
               nse_url or url, p, v.get("sha256"))
    p2 = ROOT / "data/raw/transcripts_category/manifest.json"          # smaller shares of the clients' fund category (fetch_category_calls.py)
    for url, v in (json.loads(p2.read_text(encoding="utf-8")) if p2.exists() else {}).items():
        if "path" in v:
            p = ROOT / v["path"].replace("\\", "/")
            yield (f"CAT_{v['symbol']}_{p.stem}", v["symbol"], v["isin"], "call", v.get("month"), None, "undated: exchange time not looked up", url, p, v["sha256"])
    man = json.loads((ROOT / "data/raw/transcripts/manifest.json").read_text(encoding="utf-8"))
    for rel, v in man.items():
        p = ROOT / rel
        yield (f"NSE_{v['symbol']}_{p.stem}", v["symbol"], v.get("isin"), "call", v["announced_at"][:7], v["announced_at"], "NSE transcript filing time",
               v["url"], p, v.get("sha256"))
    man = json.loads((ROOT / "data/raw/annual_reports/manifest.json").read_text(encoding="utf-8"))
    for fy, rows in man.items():
        if not isinstance(rows, dict):
            continue
        for sym, v in rows.items():
            p = ROOT / f"data/raw/annual_reports/{sym}/AR_{fy}.pdf"
            yield (f"AR_{sym}_{fy}", sym, isin.get(sym), "annual_report", fy, v.get("disseminated"), "NSE dissemination time" if v.get("disseminated") else "undated",
                   v["url"], p, v.get("sha256"))


def link(lib, s="main"):
    """page_doc: which document a page row belongs to. The same is in the page table, but there SQLite has to walk past the whole text of a page to read it: 14 s for a common word."""
    lib.execute(f"CREATE TABLE IF NOT EXISTS {s}.page_doc (id INTEGER PRIMARY KEY, doc_id TEXT, page_no INTEGER)")
    lib.execute(f"DELETE FROM {s}.page_doc WHERE doc_id NOT IN (SELECT doc_id FROM {s}.doc)")
    lib.execute(f"INSERT INTO {s}.page_doc SELECT rowid, doc_id, page_no FROM {s}.page WHERE rowid > (SELECT coalesce(max(id), 0) FROM {s}.page_doc)")
    lib.commit()
    a, b = (lib.execute(f"SELECT count(*) FROM {s}.{t}").fetchone()[0] for t in ("page_doc", "page"))
    assert a == b, (a, b)
    return a


def build():
    db = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    lib = sqlite3.connect(LIB)
    lib.executescript(SCHEMA)
    have = {d: s for d, s in lib.execute("SELECT doc_id, path FROM doc")}
    # one filing, one entry: a hotel call is cached both from BSE and from NSE under the same NSE filing URL; keep the first
    dup = lib.execute("""SELECT b.doc_id FROM doc a JOIN doc b ON a.url = b.url AND a.doc_id < b.doc_id""").fetchall()
    for (d,) in dup:
        lib.execute("DELETE FROM page WHERE doc_id = ?", (d,)); lib.execute("DELETE FROM doc WHERE doc_id = ?", (d,))
    urls = {u for (u,) in lib.execute("SELECT url FROM doc")}
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    new = skipped = failed = 0
    for doc_id, sym, isin, kind, period, ann, basis, url, p, sha in documents(db):
        if doc_id in have:                                            # immutable raw files: refresh only the dating, never re-index
            lib.execute("UPDATE doc SET announced_at = ?, announced_basis = ?, url = ? WHERE doc_id = ?", (ann, basis, url, doc_id)); skipped += 1
            continue
        if url in urls:
            skipped += 1; continue                                    # same filing already indexed under another cache
        if not p.exists():
            failed += 1; continue
        try:
            pg = pages_of(p)
        except Exception as e:                                        # broken PDF: logged, skipped, never guessed
            print("unreadable", p.relative_to(ROOT), type(e).__name__); failed += 1; continue
        lib.executemany("INSERT INTO page (text, doc_id, page_no) VALUES (?,?,?)", [(t, doc_id, i + 1) for i, t in enumerate(pg) if t.strip()])
        lib.execute("INSERT INTO doc VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (doc_id, sym, isin, kind, period, ann, basis, url,
                                                                        str(p.relative_to(ROOT)), sha, len(pg), now))
        urls.add(url); new += 1
        if new % 100 == 0:
            lib.commit(); print("indexed", new)
    lib.commit()
    link(lib)
    print("removed duplicate filings", len(dup), "new", new, "already indexed", skipped, "missing/unreadable", failed,
          lib.execute("SELECT kind, count(*), sum(pages), sum(announced_at IS NULL) FROM doc GROUP BY kind").fetchall())


def fts_query(q):
    """User text -> safe FTS5 expression: "quoted phrases" kept, other words quoted one by one (implicit AND); no operators."""
    phrases = re.findall(r'"([^"]+)"', q)
    words = re.findall(r"[\w%&.-]+", re.sub(r'"[^"]*"', " ", q))
    terms = [f'"{p.replace(chr(34), "")}"' for p in phrases] + [f'"{w}"' for w in words]
    if not terms:
        raise ValueError("empty query")
    return " ".join(terms)


def search(q, as_of=None, sym=None, kind=None, n=10, lib=None, mark=("[", "]")):
    lib = lib or sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True)
    as_of = as_of or datetime.now().date().isoformat()
    cut = as_of + IST_END if len(as_of) == 10 else as_of
    sql = """SELECT d.symbol, d.kind, d.period, d.announced_at, p.page_no, d.url,
                    snippet(page, 0, ?, ?, ' … ', 24) AS snip, bm25(page) AS score, d.doc_id
             FROM page p JOIN doc d ON d.doc_id = p.doc_id
             WHERE page MATCH ? AND d.announced_at IS NOT NULL AND d.announced_at <= ?"""
    args = [*mark, fts_query(q), cut]
    if sym:
        sql += " AND d.symbol = ?"; args.append(sym)
    if kind:
        sql += " AND d.kind = ?"; args.append(kind)
    return lib.execute(sql + " ORDER BY score LIMIT ?", args + [n]).fetchall()


def _selftest():
    lib = sqlite3.connect(":memory:")
    lib.executescript(SCHEMA)
    lib.executemany("INSERT INTO doc VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [("a", "X", None, "call", "2026-07", "2026-07-20T18:00:00+05:30", "t", "u", "p", None, 2, "t"),
                     ("b", "X", None, "call", "2026-10", "2026-10-20T18:00:00+05:30", "t", "u", "p", None, 1, "t"),
                     ("c", "Y", None, "call", "2026-10", None, "undated", "u", "p", None, 1, "t")])
    lib.executemany("INSERT INTO page (text, doc_id, page_no) VALUES (?,?,?)",
                    [("we target 60 hotel openings", "a", 2), ("we now target 50 hotel openings", "b", 1), ("hotel openings guidance", "c", 1)])
    assert [r[4] for r in search("hotel openings", "2026-08-01", lib=lib)] == [2]           # October call not yet public; undated never
    assert len(search("hotel openings", "2026-10-20", lib=lib)) == 2                       # same day counts (end of day IST)
    assert len(search('"target 50"', "2026-12-17", lib=lib)) == 1 and not search("openings", "2026-12-17", sym="Y", lib=lib)
    assert fts_query('NEAR(a b) OR "x y" -z') == '"x y" "NEAR" "a" "b" "OR" "-z"'          # operators neutralised
    assert len(search("openings", "2026-12-17", lib=lib)) == 2                             # porter stemming: openings ~ opening
    assert link(lib) == 3
    lib.execute("DELETE FROM page WHERE doc_id = 'c'"); lib.execute("DELETE FROM doc WHERE doc_id = 'c'")          # the last rows go and their numbers are used again
    lib.execute("INSERT INTO doc VALUES ('d','Z',NULL,'call','2026-11',NULL,'t','u','p',NULL,1,'t')"); lib.execute("INSERT INTO page (text, doc_id, page_no) VALUES ('x','d',7)")
    assert link(lib) == 3 and lib.execute("SELECT doc_id, page_no FROM page_doc ORDER BY id DESC").fetchone() == ("d", 7)


if __name__ == "__main__":
    _selftest()
    if sys.argv[1] == "build":
        build()
    else:
        kw = dict(a[2:].split("=", 1) for a in sys.argv[3:] if a.startswith("--"))
        for r in search(sys.argv[2], kw.get("as-of"), kw.get("sym"), kw.get("kind"), int(kw.get("n", 10))):
            print(f"{r[0]:<11} {r[1]:<13} {r[2] or '':<8} filed {(r[3] or '')[:16]}  p{r[4]:<4} {r[6]}\n            doc_id {r[8]}  {r[5]}#page={r[4]}")
