"""What companies talk about on their earnings calls: 27 subjects counted in every call on file, sentence by sentence, with the page each sentence is on.

  topics(con)        doc id -> {"n": sentences, "t": {subject: [count, [[page, sentence], ...]]}}. A call never changes, so each one is read once and kept
                     in data/processed/call_topics.json; only new calls are read.
  company(con, isin) what the newest call brings up more than the four before it, and what went missing
  field(con, isins)  how many companies of a group raise each subject, quarter by quarter, and who raised it first

A count says how often a subject came up, never whether it is good news. Questions are counted too (an analyst's question is part of the call), but only
statements are quoted. The word lists are fixed; no model reads the text. The speaker is not known, so a sentence is "said on the call", not "said by management".
"""
import json
import re
import sqlite3
import threading
from collections import defaultdict
from pathlib import Path

import boat as B
import notes as N
import today as T

ROOT = Path(__file__).resolve().parents[1]
LIB, KEEP = ROOT / "data/library.db", ROOT / "data/processed/call_topics.json"
VERSION = 3
TOPICS = {
    "Exports": r"\bexports?\b|overseas (market|customer)|export volume",
    "Electric vehicles": r"\bEVs?\b|electric (vehicle|car|two|three|bus|scooter|2|3|mobility)|\bBEVs?\b",
    "Price increases": r"price (hike|increase)|(raised|increased|hiked|taking|taken|took) (a |the |our |any )?(calibrated |further )?price",
    "Discounts": r"\bdiscount",
    "Raw material costs": r"raw material|commodity (cost|price|inflation|basket)|(steel|alumin(i)?um|copper|rubber) price|input cost",
    "Rare earth magnets": r"rare[- ]earth|\bmagnets?\b",
    "Chips": r"semi-?conductor|\bchips?\b",
    "New factories and lines": r"capacity (expansion|addition)|new (plant|factory|facility|production line)|greenfield|brownfield|commission(ed|ing) ",
    "Capital spending": r"\bcapex\b|capital expenditure",
    "Order book": r"order (book|win|inflow|intake|pipeline)|new orders|(won|win) (an |new |the )?(order|business)",
    "Rural demand": r"\brural\b",
    "Costlier models": r"premiumi[sz]ation|premium (segment|product|model|motorcycle|bike|end)|(better|richer|favou?rable) (product )?mix",
    "New models": r"(new|model|product) launch|launch(ed|ing)? (a |the |our |of )?(new|all-new)|new model",
    "Making parts in India": r"locali[sz](ation|ing|ed)|import substitution|indigeni[sz]",
    "US tariffs": r"\btariffs?\b",
    "GST": r"\bGST\b",
    "Market share": r"market share",
    "Working capital": r"working capital|receivables?\b|inventory days|debtor days",
    "Debt": r"net debt|debt[- ]free|deleverag|\bborrowings?\b|repa(y|id|yment) ",
    "Margin targets": r"margin (guidance|target|aspiration|trajectory)|(target|guid|aspir)\w*[^.]{0,60}\bmargin",
    "Shortages": r"shortage|supply[- ](chain )?(issue|disruption|constraint|bottleneck)",
    "Wages": r"\bwages?\b|employee (cost|expense)|labou?r code|gratuity",
    "Freight and fuel": r"\bfreight\b|fuel (cost|price)|diesel price|\bATF\b",
    "Online shopping deliveries": r"quick commerce|e-?commerce",
    "Emission and safety rules": r"\bCAFE\b|emission (norm|standard)|\bBS[- ]?(VI|6|7)\b|\bTREM\b|safety (norm|regulation|feature)",
    "Buying other companies": r"\bacqui(re|red|ring|sition)",
    "Hybrids and CNG": r"\bhybrids?\b|\bCNG\b"}
RX = {k: re.compile(v, re.I if k not in ("GST", "Electric vehicles") else re.I) for k, v in TOPICS.items()}
ANY = re.compile("|".join(f"(?:{v})" for v in TOPICS.values()), re.I)
CUT = re.compile(r"(?<=[.?!])\s+(?=[A-Z\"\u201c])")
NOT = re.compile(r"House Q|House Q|House Q|from the line of|next question|\bsafe harbou?r\b|forward[- ]looking statement", re.I)
ASKS = re.compile(r"\b(could|can|would|if) you\b|\bmy (first |second |next )?question|wanted to (understand|know|check)|\bsir\b|just (wanted|trying) to|help us understand|your (view|sense|thoughts)", re.I)       # an analyst asking, not a statement
NAMED = re.compile(r"^(?:[A-Z][\w.\u2019' -]{1,40}|Moderator|Management): ")
LOCK = threading.Lock()
MONTH = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def when(period):
    """'Nov 2026' or '2026-11' -> 2026-11"""
    m = re.fullmatch(r"([A-Z][a-z]{2}) (\d{4})", period or "")
    return f"{m[2]}-{MONTH[m[1]]:02d}" if m else (period or "")[:7]


def quarter(ym):
    """The results quarter a call in this month is about: calls of October to December discuss the quarter to September."""
    y, m = int(ym[:4]), int(ym[5:7])
    q = (m - 1) // 3 * 3
    return f"{y - 1}-12" if q == 0 else f"{y}-{q:02d}"


def read(pages):
    """[(page number, text)] of one call -> the counts"""
    n, t = 0, {}
    for p, text in pages:
        for s in CUT.split(re.sub(r"\s+", " ", text or "")):
            if len(s) < 25 or NOT.search(s):
                continue
            n += 1
            s = NAMED.sub("", s)
            if not ANY.search(s):
                continue
            for k, rx in RX.items():
                if rx.search(s):
                    c = t.setdefault(k, [0, []])
                    c[0] += 1
                    if 60 <= len(s) <= 420 and not s.rstrip().endswith("?") and not ASKS.search(s):
                        c[1].append([p, s.strip()])
    for c in t.values():                                                       # sentences with a figure say more than sentences without
        c[1] = sorted(c[1], key=lambda x: not re.search(r"\d", x[1]))[:5]
    return {"n": n, "t": t}


def topics(con=None):
    """Every call on file. New ones are read here (about 30 a second); the answer is kept in memory and on disk."""
    def build():
        with LOCK:
            old = json.loads(KEEP.read_text(encoding="utf-8")) if KEEP.exists() else {}
            old = old["calls"] if old.get("v") == VERSION else {}
            lib = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True)
            ids = {d for (d,) in lib.execute("SELECT doc_id FROM doc WHERE kind = 'call'")}
            new = ids - set(old)
            if new:
                span = {}                                                      # the pages of a document lie next to each other: one pass finds each one's place
                for r, d in lib.execute("SELECT id, c1 FROM page_content"):
                    a = span.get(d)
                    span[d] = (a[0], r) if a else (r, r)
                for d in sorted(new):
                    if d in span:
                        old[d] = read([(p, t) for t, p, x in lib.execute("SELECT c0, c2, c1 FROM page_content WHERE id BETWEEN ? AND ?", span[d]) if x == d])
                try:
                    tmp = KEEP.with_suffix(".tmp")
                    tmp.write_text(json.dumps({"v": VERSION, "calls": old}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                    tmp.replace(KEEP)
                except OSError as e:                                           # a copy that may not write still answers from memory
                    print("said: not kept on disk", repr(e))
            lib.close()
            return old
    return B.mem(("said", VERSION, stamp()), build)


def stamp():
    lib = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True)
    x = lib.execute("SELECT count(*), max(rowid) FROM doc WHERE kind = 'call'").fetchone()
    lib.close()
    return x


def docs(con=None):
    """isin -> its calls, oldest first: [month, doc id, link, pages]. One call a results quarter: the longest."""
    def build():
        lib, out = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True), defaultdict(dict)
        K = topics(con)
        for d, i, p, u, n in lib.execute("SELECT doc_id, isin, period, url, pages FROM doc WHERE kind = 'call' AND isin IS NOT NULL"):
            ym = when(p)
            if not re.fullmatch(r"\d{4}-\d{2}", ym) or K.get(d, {}).get("n", 0) < 60:      # a covering letter is not a call
                continue
            q = quarter(ym)
            if q not in out[i] or K[d]["n"] > K[out[i][q][1]]["n"]:
                out[i][q] = [ym, d, u, n]
        lib.close()
        return {i: [out[i][q] for q in sorted(out[i])] for i in out}
    return B.mem(("saiddocs", VERSION, stamp()), build)


def rate(x, k):
    return 100 * x["t"].get(k, [0])[0] / x["n"]


def cite(d, page, u):
    return f"{u}#page={page}" if u and page else u


def company(con, isin, back=4):
    """The newest call beside up to four before it. None when fewer than two calls are on file."""
    L, K = docs(con).get(isin) or [], topics(con)
    if len(L) < 3:
        return None
    z, before = L[-1], L[-1 - back:-1]
    x, old = K[z[1]], [K[c[1]] for c in before]
    rows = []
    for k in TOPICS:
        now, was = rate(x, k), sum(rate(o, k) for o in old) / len(old)
        c = x["t"].get(k, [0, []])
        oldc = sum(o["t"].get(k, [0])[0] for o in old) / len(old)
        rows.append({"topic": k, "now": c[0], "was": round(oldc, 1), "line": [K[d[1]]["t"].get(k, [0])[0] for d in L[-9:]], "gap": now - was, "say": c[1]})
    up = sorted((r for r in rows if r["now"] >= 4 and r["now"] >= 2 * r["was"] and r["say"]), key=lambda r: -r["gap"])[:4]
    gone = []
    for r in sorted((r for r in rows if r["was"] >= 3 and r["now"] <= .25 * r["was"]), key=lambda r: r["gap"])[:3]:
        last = next(([d, K[d[1]]["t"][r["topic"]][1][0]] for d in reversed(before) if K[d[1]]["t"].get(r["topic"], [0, []])[1]), None)
        if last:
            gone.append(r | {"say": [], "last": {"when": T.month(last[0][0]), "text": last[1][1], "page": last[1][0], "url": cite(last[0][1], last[1][0], last[0][2])}})
    keep = lambda r: {k: r[k] for k in ("topic", "now", "was", "line")}
    return {"call": T.month(z[0]), "url": z[2], "n": len(L), "months": [T.month(d[0]) for d in L[-9:]], "before": len(before),
            "up": [keep(r) | {"say": [{"text": s, "page": p, "url": cite(z[1], p, z[2])} for p, s in r["say"][:2]]} for r in up], "gone": [keep(r) | {"last": r["last"]} for r in gone],
            "all": [keep(r) for r in sorted(rows, key=lambda r: -r["now"]) if r["now"] or r["was"]][:14]}


def first(con, isins, topic, least=3):
    """Who in a group brought a subject up first (at least three sentences in one call), and who did later."""
    D, K, out = docs(con), topics(con), []
    for i in isins:
        for d in D.get(i, []):
            if K[d[1]]["t"].get(topic, [0])[0] >= least:
                out.append([i, d[0], d[1]])
                break
    return sorted(out, key=lambda r: r[1])


def field(con, isins, back=9):
    """Subject by quarter: of the companies with a call about that quarter, the share that raised the subject at least twice."""
    D, K = docs(con), topics(con)
    qs = sorted({quarter(d[0]) for i in isins for d in D.get(i, [])})[-back - 1:]
    by = {q: [(i, d) for i in isins for d in D.get(i, []) if quarter(d[0]) == q] for q in qs}
    qs = [q for q in qs if len(by[q]) >= 5][-back:]
    if len(qs) < 3:
        return None
    rows = []
    for k in TOPICS:
        v = [round(100 * sum(K[d[1]]["t"].get(k, [0])[0] >= 2 for _, d in by[q]) / len(by[q])) for q in qs]
        n = [sum(K[d[1]]["t"].get(k, [0])[0] for _, d in by[q]) for q in qs]
        a = qs.index(f"{int(qs[-1][:4]) - 1}{qs[-1][4:]}") if f"{int(qs[-1][:4]) - 1}{qs[-1][4:]}" in qs else 0
        rows.append({"topic": k, "v": v, "n": n, "ch": v[-1] - v[a]})
    return {"quarters": [T.month(q) for q in qs], "of": [len(by[q]) for q in qs], "rows": sorted(rows, key=lambda r: -r["v"][-1]), "year": T.month(qs[a])}


def _selftest(con=None):
    assert quarter("2026-11") == "2026-09" and quarter("2026-02") == "2025-12" and quarter("2026-05") == "2026-03" and when("Nov 2026") == "2026-11"
    x = read([(3, "We raised prices by 2% in April to cover steel price changes and it held well. Are you seeing discounts rise in the market now, given demand? The GST cut helped entry-level cars a great deal during this quarter, more than we expected.")])
    assert x["n"] == 3 and x["t"]["Price increases"][0] == 1 and x["t"]["Raw material costs"][0] == 1 and x["t"]["Discounts"] == [1, []] and x["t"]["GST"][1][0][0] == 3
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    D = docs(c)
    assert len(D) > 100
    a = company(c, "INE101A01026")                                             # Mahindra: each quoted sentence is on the page it is cited to
    lib = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True)
    for r in a["up"]:
        for s in r["say"]:
            d = next(d for d in D["INE101A01026"] if d[2] == s["url"].split("#")[0])
            t = " ".join(x for (x,) in lib.execute("SELECT text FROM page WHERE doc_id = ? AND page_no = ?", (d[1], s["page"])))
            assert s["text"] in re.sub(r"\s+", " ", t), s


if __name__ == "__main__":
    import time
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    print("saved figures", B.load(c))
    t = time.time()
    topics(c)
    print("read", round(time.time() - t, 1), "s", round(KEEP.stat().st_size / 1e6, 1), "MB")
    _selftest(c)
    print("said self-test passed")
    for i in ("INE323A01026", "INE101A01026"):
        a = company(c, i)
        print(a["call"], [(r["topic"], r["now"], r["was"], r["say"][0]["text"][:110]) for r in a["up"]], [(r["topic"], r["now"], r["was"]) for r in a["gone"]])
