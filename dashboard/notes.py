"""The written research: twelve or so notes, each with quotes checked word for word on the page they cite.

config/research_notes.json holds the text. This module adds what changes by itself: how far each price has moved since the date the
note depends on, how each share has done, who owns it, and what the background model says. Nothing here is a call to trade.
"""
import zlib
import json, re, sqlite3
from datetime import date
from pathlib import Path

import boat as B
import charts as H
import model
import rivals as R
import today as T
import why as W

HERE = Path(__file__).resolve().parent
FILE = HERE / "config/research_notes.json" if (HERE / "config/research_notes.json").is_file() else HERE.parent / "config/research_notes.json"
LIB = HERE.parent / "data/library.db"
SERIES = {**H.MARKET, "diesel": ("US diesel futures", "HEATINGOIL_FUT", None, "US$ a gallon"), "natgas": ("Natural gas", "NATGAS_FUT", None, "US$ per mmBtu")}
CALL = {"TMCV": "Tata Motors trucks", "TMPV": "Tata Motors cars", "INDIGO": "IndiGo", "ADANIPORTS": "Adani Ports", "M&M": "Mahindra & Mahindra", "MARUTI": "Maruti Suzuki", "MOTHERSON": "Motherson", "MSUMI": "Motherson Wiring", "SONACOMS": "Sona Comstar", "CONCOR": "Container Corporation", "ZFCVINDIA": "ZF Commercial Vehicle", "GESHIP": "Great Eastern Shipping", "SCI": "Shipping Corporation", "MAZDOCK": "Mazagon Dock", "IRCTC": "IRCTC", "CEATLTD": "CEAT", "MRF": "MRF", "UNOMINDA": "Uno Minda", "TVSMOTOR": "TVS Motor", "TIINDIA": "Tube Investments", "BALKRISIND": "Balkrishna Industries", "APOLLOTYRE": "Apollo Tyres", "SHRIRAMFIN": "Shriram Finance", "CHOLAFIN": "Cholamandalam", "HYUNDAI": "Hyundai Motor India", "ADANIENT": "Adani Enterprises", "ARE&M": "Amara Raja", "JSWINFRA": "JSW Infrastructure", "BDL": "Bharat Dynamics", "BEL": "Bharat Electronics", "HAL": "Hindustan Aeronautics", "TENNIND": "Tenneco Clean Air", "SHRIPISTON": "Shriram Pistons", "GRSE": "Garden Reach Shipbuilders"}
BY_ISIN = {"INE2J8701016": "SKF India Industrial", "INE640A01023": "SKF India", "INE925R01014": "CMS Info Systems"}      # two companies since the 2025 split
STALE = 100                                                                     # days after which a note says it is old


def mark(p):
    """The same file gives the same mark on every computer."""
    return zlib.crc32(p.read_bytes())


def wave(con):
    """Changes each hour that brought news, so a page never keeps an old story for long."""
    return (con.execute("SELECT max(announced_at) FROM news_item").fetchone()[0] or "")[:13]


def read():
    return json.loads(FILE.read_text(encoding="utf-8"))["notes"]


def level(con, k, d=None):
    r = con.execute("SELECT date, close FROM price_daily WHERE entity = ? AND date <= ? AND close IS NOT NULL ORDER BY date DESC LIMIT 1", (SERIES[k][1], d or "9999")).fetchone()
    return r and (r[0], r[1])


def since(con, k, d):
    a, z = level(con, k, d), level(con, k)
    if not a or not z:
        return None
    return {"id": k, "name": SERIES[k][0], "unit": SERIES[k][3], "from": round(a[1], 2), "from_on": T.day(a[0]), "now": round(z[1], 2), "now_on": T.day(z[0]), "ch": round(100 * (z[1] / a[1] - 1), 1)}


def held(v, i):
    """What the fund and its rivals own of one share at the newest month, and the benchmark weight."""
    n = next((j for j, r in enumerate(v["rows"]) if r[3] == i), None)
    p = v["months"][-1]
    if n is None:
        return {"me": 0.0, "b": 0.0, "riv": None}
    f = [x for x in v["funds"] if x["files"]]
    return {"me": round(v["w"][f[0]["key"]].get(p, {}).get(n, 0), 2), "b": round(v["b"].get(p, {}).get(n, 0), 2), "riv": [[x["name"], round(v["w"][x["key"]].get(p, {}).get(n, 0), 2)] for x in f[1:]]}


def ids(con):
    return {s: (i, n) for i, s, n in con.execute("SELECT isin, symbol, company_name FROM company_classification")} if "company_name" in [c[1] for c in con.execute("PRAGMA table_info(company_classification)")] else {s: (i, s) for i, s in con.execute("SELECT isin, symbol FROM company_classification")}


def person(i, con):
    f = B.facts(con).get(i) or {}
    if i in BY_ISIN or f.get("symbol") in CALL:
        return BY_ISIN.get(i) or CALL[f["symbol"]]
    n = re.sub(r"\b([A-Z])\.([a-z])\.([a-z])\b", lambda m: "".join(m.groups()).upper(), re.sub(r"\b(Beml|Itc|Dlm|Tci|Ktm|Rk|Vst|Mrf|Vrl|Lg|Bls|Cie|Zf|Jk|Jsw|Gmr|Hal|Ksb|Tvs)\b", lambda m: m.group(0).upper(), B.nice(f.get("name") or "").replace("UNO Minda", "Uno Minda")))
    return re.sub(r"\b(?!Dr\b|Mr\b|St\b|Lt\b|Ltd\b|Pvt\b)[B-DF-HJ-NP-TV-XZ][b-df-hj-np-tv-xz]{1,4}\b", lambda m: m[0].upper(), n)      # a short word without a vowel is a set of initials: NTPC, DLF, SRF


def all(con, key):
    B.fresh(con)
    return B.mem(("notes", key, mark(FILE)), lambda: _all(con, key))


def _all(con, key):
    v, sy, mv, out = R.versus(con, key), ids(con), model.views(con), []
    today = con.execute("SELECT max(date) FROM price_daily WHERE kind = 'stock'").fetchone()[0]
    for n in read():
        o = {k: n[k] for k in ("id", "kind", "title", "gist", "what", "against", "wrong", "check")}
        o["on"], o["old"] = T.day(n["on"]), (date.fromisoformat(today) - date.fromisoformat(n["on"])).days > STALE
        o["hook"], o["ask"] = n.get("hook"), n["asks"]["*"]
        o["drivers"], o["table"] = n.get("drivers", []), n.get("table")
        o["move"] = [x for x in (since(con, k, d) for k, d in n.get("move", [])) if x]
        if o["hook"] and o["hook"][0] in {x["id"] for x in o["move"]}:
            m = next(x for x in o["move"] if x["id"] == o["hook"][0])
            o["hook"] = [f"{m['ch']:+.0f}%".replace("-", "\u2212"), o["hook"][1]]
        o["shares"] = []
        for s, side, say in n["shares"]:
            i = sy.get(s, (None,))[0]
            if not i:
                continue
            m = mv.get(i)
            b = W.because(con, i) or {}
            o["shares"].append({"symbol": s, "isin": i, "name": person(i, con), "side": side, "say": say, "day": b.get("day"), "month": b.get("month"), "year": b.get("year"), **(held(v, i) if v["found"] else {}), "model": {"view": m["view"], "label": m["label"]} if m else None})
        o["proof"] = [{"name": person(sy[p["sym"]][0], con), "symbol": p["sym"], "who": p.get("who") or p.get("filing"), "doc": "Filing to the NSE" if "filing" in p else f"Results call, {p['period']}", "page": p.get("page"), "on": T.day(p["on"]), "quote": p["quote"], "url": p["url"]} for p in n["proof"]]
        out.append(o)
    return out


norm = lambda s: re.sub(r"\s+", " ", re.sub("[\u2018\u2019]", "'", re.sub("[\ufffe\u200b]", "", s))).strip().lower()


def check():
    """Every call quote must stand word for word on its page. Filing quotes were checked when the note was written (the PDF is linked)."""
    if not LIB.is_file():
        return None
    l, bad, n = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True), [], 0
    for x in read():
        for p in x["proof"]:
            assert len(p["quote"].split()) <= 26 and p["url"].startswith("https://") and p["on"] <= x["on"], p
            if "page" in p:
                t = l.execute("SELECT text FROM page WHERE doc_id = ? AND page_no = ?", (p["doc"], p["page"])).fetchone()
                n += 1
                if not t or norm(p["quote"]) not in norm(t[0]):
                    bad.append((x["id"], p["sym"], p["page"], p["quote"]))
    l.close()
    assert not bad, bad
    return n


def _selftest(con=None):
    own = con is None
    con = con or sqlite3.connect(f"file:{(HERE.parent / 'data/research.db').as_posix()}?mode=ro", uri=True)
    n = check()
    a = _all(con, "s-uti-utitransportationandlogistics")
    assert len(a) >= 10 and len({x["id"] for x in a}) == len(a)
    for x in a:
        assert x["shares"] and x["against"] and x["wrong"] and x["proof"], x["id"]
        assert not re.search(r"hedg|you should|must buy|must sell", json.dumps(x), re.I), x["id"]
    if own:
        con.close()
    return n


if __name__ == "__main__":
    print("notes ok", _selftest())
