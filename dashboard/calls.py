"""Earnings calls: how sure did management sound, against the same person's own earlier calls.

  page(con, key)          the newest call of every company of the category and of the model's list
  page(con, key, isin)    one company, call by call, with the questions it did not answer and the page they are on

The words are counted by scripts/call_reader.py. Two measures decide the verdict: doubt words in every 1,000 spoken, and the share of questions for a number that got one.
A change counts only when it is larger than two standard errors of a normal call, so most calls read "about as usual". It is about words, never about honesty.
"""
import json
import math
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import model as M
import notes as N
import shortlist
import today as T

OWN, FILE = N.mark(Path(__file__)), ROOT / "data/processed/call_reader.json"
LEAST, WORDS, ASKED = 3, 600, 3                                                # earlier calls needed, words a speaker needs, questions a call needs
SURE = {"less": "Less sure than usual", "surer": "Surer than usual", "mixed": "Mixed", "same": "About as usual", "new": "No history yet"}


def stamp():
    return FILE.stat().st_mtime_ns if FILE.exists() else 0


def month(c):
    """2026-11. A transcript without a known filing time keeps the month printed in the library."""
    return c["at"][:7] if c.get("at") else datetime.strptime(c["per"], "%b %Y").strftime("%Y-%m")


def lead(c):
    """The chief who spoke most; without a named chief, whoever outside investor relations spoke most."""
    P = [p for p in c["people"] if p["w"] >= WORDS]
    boss = [p for p in P if p["boss"]]
    rest = [p for p in P if "relations" not in (p["role"] or "").lower()]
    return max(boss or rest or P, key=lambda p: p["w"], default=None)


def same(a, b):
    k = lambda n: {w for w in n.lower().replace(".", " ").split() if len(w) > 2 and w not in ("mrs", "shri", "sir")}
    return len(k(a) & k(b)) >= 2 or k(a) == k(b)


def read(L):
    """The calls of one company, oldest first, each measured against those before it."""
    out = []
    for c in L:
        p = lead(c)
        r = {k: c[k] for k in ("per", "at", "url", "asked", "gave", "refused", "no", "soft", "firm")}
        r["m"] = month(c)
        r["people"] = [[q["name"], q["role"], q["w"]] for q in sorted(c["people"], key=lambda q: -q["w"])[:5]]
        r["lead"] = p and [p["name"], p["role"], bool(p["boss"])]
        r["w"], r["k"] = (p["w"], p["doubt"]) if p else (0, 0)
        r["rate"] = round(1000 * p["doubt"] / p["w"], 1) if p else None
        r["straight"] = round(100 * c["gave"] / c["asked"]) if c["asked"] >= ASKED else None
        own = [x for x in out if x["lead"] and p and same(x["lead"][0], p["name"])]
        base = own if len(own) >= LEAST else [x for x in out if x["rate"] is not None]
        r["same"] = len(own) >= LEAST
        r["z"] = r["za"] = r["usual"] = r["usuala"] = None
        if p and len(base) >= LEAST:
            m = sum(x["k"] for x in base) / sum(x["w"] for x in base) * 1000
            sd = max(st.stdev(x["rate"] for x in base), math.sqrt(max(m, .3) * 1000 / p["w"]))
            r["z"], r["usual"] = round((r["rate"] - m) / (sd * math.sqrt(1 + 1 / len(base))), 1), round(m, 1)
        ans = [x for x in out if x["asked"] >= ASKED]
        if r["straight"] is not None and len(ans) >= LEAST:
            q = sum(x["gave"] for x in ans) / sum(x["asked"] for x in ans)
            sd = math.sqrt(max(q * (1 - q), .06) / c["asked"])
            sd = max(sd, st.stdev(x["straight"] for x in ans) / 100)
            r["za"], r["usuala"] = round((c["gave"] / c["asked"] - q) / sd, 1), round(100 * q)
        bad, good = (r["z"] or 0) >= 2 or (r["za"] or 0) <= -2, (r["z"] or 0) <= -2 or (r["za"] or 0) >= 2
        r["v"] = "new" if r["z"] is None and r["za"] is None else "mixed" if bad and good else "less" if bad else "surer" if good else "same"
        out.append(r)
    return out


def book():
    def build():
        by = {}
        for k, c in json.loads(FILE.read_text(encoding="utf-8"))["calls"].items():
            if c.get("isin") and c.get("people") and (c.get("at") or c.get("per")):
                by.setdefault(c["isin"], []).append(c)
        out = {}
        for i, L in by.items():
            L.sort(key=lambda c: (month(c), sum(p["w"] for p in c["people"])))
            keep = {month(c): c for c in L}                                 # one call filed twice in a month: the fuller copy
            out[i] = read([keep[m] for m in sorted(keep)])
        return out
    return B.mem(("callsbook", OWN, stamp()), build)


def say(r, name):
    """What changed, with the figures in it."""
    if not r["lead"]:
        return "The transcript does not show who spoke enough to measure."
    who = f"{r['lead'][0]}" + (f" ({r['lead'][1]})" if r["lead"][1] else "")
    S = []
    if r["z"] is None:
        S.append(f"{who} used {r['rate']} doubting words in every 1,000. There are too few earlier calls to say whether that is usual.")
    else:
        S.append(f"{who} used {r['rate']} doubting words in every 1,000, against {r['usual']} on {'their own' if r['same'] else 'the company’s'} earlier calls" + (", clearly more than usual." if r["z"] >= 2 else ", clearly fewer than usual." if r["z"] <= -2 else ". That is within the normal range."))
    if r["straight"] is not None:
        S.append(f"Analysts asked for a number {r['asked']} times and " + (f"got one {'once' if r['gave'] == 1 else str(r['gave']) + ' times'} ({r['straight']}%" if r["gave"] else "never got one (0%") + (f", usually {r['usuala']}%" if r["usuala"] is not None else "") + ")" + (", clearly fewer straight answers than usual." if (r["za"] or 0) <= -2 else ", clearly more than usual." if (r["za"] or 0) >= 2 else "."))
    if r["refused"]:
        S.append(f"Management declined to answer {'once' if r['refused'] == 1 else str(r['refused']) + ' times'}.")
    return " ".join(S)


SRC = [["Every call", "transcripts filed with the NSE and the BSE; each quote opens its page", "https://www.nseindia.com/companies-listing/corporate-filings-announcements", "filed"], ["The word count", "our own, by fixed word lists", None, "ours"]]


def page(con, key, i=None):
    import front as F
    if key not in B.base(con)["schemes"] or not FILE.exists():
        return {"found": False, "why": "Choose a fund first."}

    def build():
        K, U, nm = book(), F.universe(con, key), T.names(con)
        side = {j: s for s, j in shortlist.names(con)}
        rows, no = [], []
        for j in [*U, *(k for k in side if k not in U)]:
            name = N.person(j, con) or (nm.get(j) or {}).get("name") or j
            L = K.get(j)
            if not L:
                no.append(name)
                continue
            r = L[-1]
            rows.append({"isin": j, "name": name, "w": round(U[j][3], 2) if j in U else 0, "b": round(U[j][2], 2) if j in U else 0, "cat": j in U, "side": side.get(j), "per": T.month(r["m"]), "at": (r["at"] or "")[:10], "url": r["url"], "v": r["v"], "z": r["z"], "za": r["za"], "rate": r["rate"], "usual": r["usual"], "straight": r["straight"], "usuala": r["usuala"], "asked": r["asked"], "refused": r["refused"], "who": r["lead"] and r["lead"][0], "n": len(L), "past": [x["v"] for x in L][-8:]})
        every = [x for L in K.values() for x in L if x["v"] != "new"]
        o = {"less": 0, "mixed": 1, "surer": 2, "same": 3, "new": 4}
        rows.sort(key=lambda r: (o[r["v"]], -max(r["w"], r["b"])))
        return {"rows": rows, "no": sorted(no), "marked": round(100 * sum(x["v"] != "same" for x in every) / len(every)), "read": sum(map(len, K.values())), "firms": len(K)}
    d = B.mem(("calls", OWN, stamp(), M.mark(con), key), build)
    head = {"found": True, **d, "words": SURE, "src": SRC}
    if not i:
        return head
    L = book().get(i)
    if not L:
        return {**head, "one": None, "miss": "We hold no readable transcript for this company. Some file none, others file a scanned picture without text."}
    r = L[-1]
    name = next((x["name"] for x in d["rows"] if x["isin"] == i), None) or N.person(i, con) or (T.names(con).get(i) or {}).get("name") or i
    pick = lambda x, k, n: [{"by": q["by"], "p": q["p"], "t": q["t"], **({"q": q["q"]} if q.get("q") else {}), "url": f"{x['url']}#page={q['p']}", "when": T.month(x["m"])} for q in x[k][:n]]
    old = [q for x in L[-5:-1][::-1] for q in pick(x, "no", 2)][:4]
    return {**head, "one": {"isin": i, "name": name, "v": r["v"], "say": say(r, name), "on": f"filed {T.day(r['at'])}" if r["at"] else f"{T.month(r['m'])}, filing time not known", "url": r["url"], "people": r["people"], "words": sum(p[2] for p in r["people"]), "no": pick(r, "no", 6), "soft": pick(r, "soft", 5), "firm": pick(r, "firm", 5), "old": old,
                            "line": [[T.month(x["m"]), x["rate"], x["usual"], x["straight"], x["refused"], x["lead"] and x["lead"][0], x["v"], x["url"], x["asked"]] for x in L]}}


def _selftest(con=None):
    import collections
    import sqlite3
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    mk = lambda n, k, asked, gave: {"per": "x", "at": f"2025-{n:02d}-01", "url": "u", "asked": asked, "gave": gave, "refused": 0, "no": [], "soft": [], "firm": [], "people": [{"name": "Asha Rao", "role": "managing director", "boss": True, "w": 4000, "doubt": k, "firm": 1}]}
    L = read([mk(1, 8, 10, 7), mk(2, 9, 10, 6), mk(3, 8, 10, 7), mk(4, 40, 10, 1), mk(5, 9, 10, 7)])
    assert [x["v"] for x in L[:3]] == ["new"] * 3 and L[3]["v"] == "less" and L[4]["v"] == "same" and same("Guruprasad Mudlapur", "Mr. Guruprasad Mudlapur")
    import reading as X
    d = page(con, X.HOME)
    assert len(d["rows"]) > 70 and d["marked"] < 25
    n = 0
    for r in d["rows"]:
        o = page(con, X.HOME, r["isin"])["one"]
        n += len(o["no"])
        T.assert_plain({"say": o["say"], "v": SURE[o["v"]]})
    print("calls selftest ok:", len(d["rows"]), collections.Counter(r["v"] for r in d["rows"]), "marked", d["marked"], "% of", d["read"], "calls;", n, "refusals quoted; none:", d["no"])
    if "-v" in sys.argv:
        for r in d["rows"][:16]:
            print(r["name"], r["v"], r["z"], r["za"], r["per"], r["who"])
            print("   ", page(con, X.HOME, r["isin"])["one"]["say"])


if __name__ == "__main__":
    _selftest()
