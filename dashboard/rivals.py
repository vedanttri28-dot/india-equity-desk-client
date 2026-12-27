"""You against the funds you compete with: every month, every sector, every share, every trade.

Rivals are the schemes measured against the same official benchmark. For a broad fund (more than 14 schemes share the index) they are the largest of its own AMFI category.
One payload carries everything, so the page can turn it from fund to sector to share without asking again.

What a position earned in a month = (fund weight - benchmark weight at the start of the month) x (share's return - benchmark's return in the month). In basis points: 100 = 1%.
Sources: the funds' own monthly portfolio files, NSE index files, AMFI NAVs. Share counts are adjusted for splits and bonuses before a trade is called a trade.
"""
import json
import re
import sqlite3
import statistics as st
import sys
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import pm as P                                                                 # noqa: E402
import today as T                                                              # noqa: E402
import ohlc                                                                    # noqa: E402

FLAT = 0.10                                                                    # a gap under 0.1% of the fund is no position (10 basis points)
BROAD = 14
LIKE = 40                                                                      # per cent of holdings in common before a sector fund counts as a rival
OHLC = Path(__file__).resolve().parents[1] / "data/ohlc.db"
SEG = {"Passenger Cars & Utility Vehicles": "Cars and SUVs", "2/3 Wheelers": "Two and three wheelers", "Commercial Vehicles": "Trucks and buses", "Tractors": "Tractors", "Construction Vehicles": "Construction equipment",
       "Auto Components & Equipments": "Auto parts", "Tyres & Rubber Products": "Tyres", "Airline": "Airlines", "Airport & Airport services": "Airports", "Port & Port services": "Ports", "Shipping": "Shipping",
       "Logistics Solution Provider": "Logistics", "Transport Related Services": "Logistics", "Road Transport": "Logistics", "E-Retail/ E-Commerce": "Online shopping", "Railway Wagons": "Rail", "Ship Building & Allied Services": "Shipbuilding",
       "Tour, Travel Related Services": "Travel", "Castings & Forgings": "Forgings and bearings", "Abrasives & Bearings": "Forgings and bearings", "Aerospace & Defense": "Aerospace and defence", "Oil Storage & Transportation": "Storage terminals",
       "Compressors, Pumps & Diesel Engines": "Engines", "Dealers\u2013Commercial Vehicles, Tractors, Construction Vehicles": "Dealers", "Auto Dealer": "Dealers", "Trading - Minerals": "Minerals trading"}
WORDS = [(r"two.?wheel|2/3|motorcycle", "Two and three wheelers"), (r"passenger car|automobile", "Cars and SUVs"), (r"tyre|rubber", "Tyres"), (r"auto (component|ancill)|auto part", "Auto parts"), (r"logistic|road|courier|transport s", "Logistics"),
         (r"port", "Ports"), (r"airline|aviation", "Airlines"), (r"retail|e-?commerce", "Online shopping"), (r"bearing|cast|forg|industrial prod", "Forgings and bearings"), (r"aero|defen", "Aerospace and defence"), (r"commercial serv", "Business services")]


def segments(con):
    """isin -> the part of the industry it is in: NSE's own label, else the label in the fund's file."""
    def build():
        out = {i: SEG.get(b, b) for i, b in con.execute("SELECT isin, basic_industry FROM company_classification") if b}
        own = set(out)
        for i, x in B.old("SELECT isin, industry FROM share WHERE industry IS NOT NULL"):
            if i not in own:
                out[i] = next((s for p, s in WORDS if re.search(p, x, re.I)), x.strip().capitalize())
        for i, x in con.execute("SELECT isin, industry FROM fund_position WHERE superseded_by IS NULL AND industry IS NOT NULL GROUP BY isin, industry ORDER BY count(*)"):      # the label most files print comes last
            if i not in own:
                out[i] = next((s for p, s in WORDS if re.search(p, x or "", re.I)), (x or "Other").strip().capitalize())
        return out
    return B.mem("rv_seg", build)


def before(con):
    """Shares that stand only in the older files: name and symbol from there, or from the exchange's list of former Nifty 500 members."""
    def build():
        sym = {i: s for i, s in con.execute("SELECT isin, symbol FROM former_member WHERE isin IS NOT NULL")}
        out = {}
        for i, n in B.old("SELECT isin, name FROM share"):
            n = B.nice(re.sub(r"\b(ltd|limited)\b\.?.*$", "", re.sub(r"^\s*(EQ|EQUITY)\s*-\s*", "", n or i, flags=re.I), flags=re.I).strip(" .-*^#$@") or i)
            out[i] = {"symbol": sym.get(i) or n[:28], "name": n, "size": "Small"}
        return out
    return B.mem("rv_before", build)


def rivals(con, key):
    """(scheme keys with a portfolio, me first; schemes with published returns only; the rule in words)"""
    t, b = P.tables(con), B.base(con)["schemes"]
    me = t["bench"].get(key) or {}
    same = [k for k, x in t["bench"].items() if x["name"] == me.get("name") and k in b and not b[k]["passive"] and x["kind"] != "stand-in"]
    size = lambda k: -(P.fund_size(con, k)["cr"] or 0)
    if me.get("name") and 2 <= len([k for k in same if b[k]["live"]]) <= BROAD:
        rule = f"funds measured against the same benchmark, {me['name']}"
        live = [k for k in same if b[k]["live"] and k != key]
    else:
        cat = (t["official"].get(key) or {}).get("category") or me.get("category")
        live = [k for k, s in b.items() if s["live"] and not s["passive"] and k != key and (not cat or (t["official"].get(k) or {}).get("category") == cat)]
        if not cat or re.search("sector|themat", cat, re.I):                        # "thematic" covers defence and pharma alike: keep the ones that own what this fund owns
            mine = {i: w for i, (w, _, _) in B.pos_of(con, key, b[key]["last"]).items()}
            like = {k: sum(min(w, mine.get(i, 0) or 0) for i, (w, _, _) in B.pos_of(con, k, b[k]["last"]).items() if w) for k in live}
            near = sorted((k for k in live if like[k] >= LIKE), key=lambda k: -like[k])[:7]
            live, rule = near or sorted(live, key=lambda k: -like[k])[:3], f"{'sector funds' if cat else 'funds'} that share at least {LIKE}% of their holdings with yours" if near else f"the {'sector ' if cat else ''}funds whose holdings are closest to yours"
        else:
            live = sorted(live, key=size)[:7]
            rule = f"the largest {P.CAT(cat) if cat else 'equity'} funds"
    houses = {k.split("-")[1] for k in live + [key]}
    only = [k for k, x in t["bench"].items() if x["name"] == me.get("name") and me.get("name") and (k not in b or not b[k]["live"]) and k.split("-")[1] not in houses and len(live) <= BROAD and "same" in rule]
    return [key] + sorted(live, key=size), only, rule


def common(con, a, k):
    """How much of two funds is the same, in per cent: share by share, the smaller of the two filed weights."""
    b = B.base(con)["schemes"]
    w = {i: x[0] for i, x in B.pos_of(con, a, b[a]["last"]).items()}
    return sum(min(x[0], w.get(i, 0)) for i, x in B.pos_of(con, k, b[k]["last"]).items() if x[0])


def kin(con, key):
    """Every fund of the same kind, not only those set side by side. A sector fund: the same benchmark, or at least LIKE% of its holdings in common. Any other: its whole SEBI category. -> {"what": words, "rows": [...]}"""
    def build():
        t, b = P.tables(con), B.base(con)["schemes"]
        me, off = t["bench"].get(key) or {}, t["official"]
        cat = (off.get(key) or {}).get("category") or me.get("category")
        narrow, inside = not cat or P.theme(cat) or bool(re.search("sector|themat|services", cat, re.I)), rivals(con, key)[0]
        same = {k for k, x in t["bench"].items() if me.get("name") and x["name"] == me["name"] and x["kind"] != "stand-in"}
        out = []
        for k in set(off) | set(inside) | same | ({k for k, s in b.items() if s["live"] and not s["passive"]} if not cat else set()):
            s, o, x = b.get(k), off.get(k) or {}, t["bench"].get(k) or {}
            if s and (s["passive"] or not s["live"]):
                s = None
            c = (o.get("category") or x.get("category"))
            if k != key and not s and not o or re.search(r"\bindex\b|\betf\b", (o.get("scheme") or x.get("scheme") or ""), re.I):
                continue
            both = round(common(con, key, k)) if s and k != key and (k in same or k in inside or (not cat or P.theme(c) if narrow else c == cat)) else None
            if k != key and k not in inside and not (k in same or (both or 0) >= LIKE if narrow else cat and c == cat):
                continue
            z = P.fund_size(con, k)
            out.append({"key": k, "name": (s or {}).get("name") or B.nice(o.get("scheme") or x.get("scheme") or k), "house": (s or {}).get("house_name") or P.house_name(con, k.split("-")[1]) or P.HOUSES.get(k.split("-")[1], ""), "me": k == key, "files": bool(s),
                        "since": T.month(min(B.every_month(s))) if s else None, "who": ", ".join(w["name"] for w in (t["who"].get(k) or [])[:2]), "size": z["cr"], "size_on": z["on"], "both": both, "bench": x.get("name"),
                        "other": bool(narrow and k not in same and k != key), "ret": [o.get(f"direct_{y}y") for y in (1, 3, 5)], "gap": [r3(o[f"direct_{y}y"] - o[f"bench_{y}y"]) if o.get(f"direct_{y}y") is not None and o.get(f"bench_{y}y") is not None else None for y in (1, 3, 5)]})
        out.sort(key=lambda r: (not r["me"], -(r["size"] or 0)))
        n = len(out) - 1
        what = f"Every fund measured against {me['name']}, and any other with at least {LIKE}% of its holdings in common with yours" if narrow and me.get("name") else f"Every fund with at least {LIKE}% of its holdings in common with yours" if narrow else f"Every fund in the category {P.CAT(cat) if cat else 'Equity'}, as AMFI files it"
        return {"what": what, "n": n, "with": sum(r["files"] and not r["me"] for r in out), "rows": out}
    return B.mem(("kin", key), build)


def ohlc_last(con, isins, d0):
    """isin -> return from the close of d0 to the newest close, split-adjusted. Also the newest date."""
    if not OHLC.exists() or not d0:
        return {}, None
    o = sqlite3.connect(f"file:{OHLC.as_posix()}?mode=ro", uri=True)
    try:
        last = o.execute("SELECT max(date) FROM ohlc WHERE isin = 'INE101A01026'").fetchone()[0] or o.execute("SELECT max(date) FROM ohlc").fetchone()[0]
        out = {}
        for i in isins:
            c = [x for x, in con.execute("SELECT max(adj_close) FROM price_daily WHERE entity = ? AND date IN (?, ?) AND adj_close > 0 GROUP BY date ORDER BY date", (i, d0, last))]
            if len(c) != 2:                                                    # outside the Nifty 500: NSE's files, with its splits, bonuses and dividends taken out
                c = [r[4] for r in ohlc.adjust(o.execute("SELECT date, o, h, l, c, v FROM ohlc WHERE isin = ? AND date >= ? AND c > 0 ORDER BY date", (i, d0)).fetchall(), ohlc.acts(o, i))]
                if any(not 0.6 < b / a < 1.6 for a, b in zip(c, c[1:])):       # a change we cannot explain: no figure
                    continue
            if len(c) >= 2 and c[0]:
                out[i] = c[-1] / c[0] - 1
        return out, last
    finally:
        o.close()


def r3(x):
    return None if x is None else round(x, 3)


SPUN = {"INE1TAE01010": ("INE155A01022", "2025-10", .389, "Tata Motors split its trucks into a separate company"), "INE2J8701016": ("INE640A01023", "2025-10", .548, "SKF India split off its industrial arm")}
#        child: (parent, month of the split, the child's part of the old value, what happened). Shareholders were handed these shares: a new line in a fund's file, not a purchase.
#        The part = the child's price beside the parent's in the first files after the split (Tata: 260.8 and 410.0), or the parent's fall on the ex-date (SKF: 5,008 to 2,266).


def demerged(rows, start, months, W, moves):
    """A demerger is not a purchase. Takes the new line out of the trades and, for a fund whose file left the company out until it was listed, puts in the value it already owned. -> {fund: {share: month}}"""
    ix, ps, out = {r[3]: n for n, r in enumerate(rows)}, [start] + months, {}
    for c, (d, m, part, _) in SPUN.items():
        if c not in ix or d not in ix or m not in ps:
            continue
        for k, w in W.items():
            seen = next((p for p in ps[ps.index(m):] if w.get(p, {}).get(ix[c])), None)
            if not seen or ps.index(seen) - ps.index(m) > 2 or not any(w.get(p, {}).get(ix[d]) for p in ps[:ps.index(m) + 1]):
                continue
            (moves[k].get(seen) or {"m": {}})["m"].pop(ix[c], None)
            for p in ps[ps.index(m):ps.index(seen)]:
                if w.get(p, {}).get(ix[d]):
                    w[p][ix[c]] = r3(w[p][ix[d]] * part / (1 - part))
            out.setdefault(k, {})[str(ix[c])] = m
    return out


def versus(con, key, plus=""):
    """The fund beside its rivals, month by month. plus: one more fund of the same kind, chosen by the reader."""
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}
    if plus and (plus in rivals(con, key)[0] or not any(r["key"] == plus and r["files"] for r in kin(con, key)["rows"])):
        plus = ""
    return B.mem(("versus", key, plus) if plus else ("versus", key), lambda: _versus(con, key, plus))


def _versus(con, key, plus=""):
    b, t = B.base(con)["schemes"], P.tables(con)
    ks, only, rule = rivals(con, key)
    ks = ks + [plus] if plus else ks
    newest = max(b[k]["last"] for k in ks)
    H = {k: B.every_month(b[k]) for k in ks}
    first = min(p for p in H[key] if P.bench_w(con, key, B.back(p)) or p == min(b[key]["months"]))     # a month without benchmark weights cannot be compared
    months, p = [], first
    while p <= newest:
        months.append(p); p = B.back(p, -1)
    fx, sg, nav, gone = B.facts(con), segments(con), B.navs(con), before(con)
    ix = (t["bench"].get(key) or {}).get("name") or "NIFTY 500"
    lev = P.level(con, ((t["bench"].get(key) or {}).get("legs") or [["NIFTY 500", 1]])[0][0])[0]
    idx, rows = {}, []

    def at(i):
        if i not in idx:
            f = fx.get(i) or gone.get(i) or {"symbol": i, "name": i, "size": "Small"}
            idx[i] = len(rows)
            rows.append([f["symbol"], f["name"], sg.get(i, "Other"), i, f["size"]])
        return idx[i]
    W, Q, how, moves = {}, {}, {}, {}
    for k in ks:
        W[k], Q[k], how[k], moves[k], prev = {}, {}, {}, {}, None
        for p in months:
            m = H[k].get(p)
            pos = B.pos_of(con, k, p) if m else None
            if pos:
                W[k][p] = {at(i): r3(w) for i, (w, v, q) in pos.items() if w}
                Q[k][p] = {at(i): round(q) for i, (w, v, q) in pos.items() if w and q}
                if prev:
                    f, a, mv = B.split_factor(con, prev, p), B.pos_of(con, k, prev), {}
                    for i in set(a) | set(pos):
                        q0, q1 = a.get(i, (0, 0, 0))[2] * f.get(i, 1), pos.get(i, (0, 0, 0))[2]
                        if not q0 and not q1:
                            continue
                        px = pos[i][1] / q1 if q1 else a[i][1] / q0 if q0 else 0
                        ch = q1 / q0 - 1 if q0 else None
                        if q0 and q1 and abs(ch) <= B.STILL:
                            continue
                        what = "N" if not q0 else "X" if not q1 else "A" if ch > 0 else "T"
                        cr, aum = (q1 - q0) * px, m["aum"] or 0
                        mv[at(i)] = [what, None if ch is None or not q1 else round(100 * ch, 1), round(cr, 2), round(1e4 * cr / aum, 1) if aum else None, round(q1 - q0)]
                    moves[k][p] = {"from": prev, "m": mv}
                prev = p
            elif prev:                                                         # no file this month: the last one is carried and marked
                W[k][p], Q[k][p] = (x[k][months[months.index(p) - 1]] for x in (W, Q))
                how[k][p] = prev
    bench = {p: {at(i): r3(w) for i, w in P.bench_w(con, key, p).items()} for p in [B.back(first)] + months}
    gift = demerged(rows, B.back(first), months, W, moves)
    R = {}
    for p in months:
        got = P.rets(con, B.back(p))
        R[p] = {n: r3(100 * got[i]) for i, n in idx.items() if i in got}
    now, last = ohlc_last(con, list(idx), B.month_end(con, newest))
    now = {idx[i]: r3(100 * x) for i, x in now.items()}
    wb = bench[newest]
    cov = sum(w for i, w in wb.items() if i in now)
    ixnow = level_now(con, ((t["bench"].get(key) or {}).get("legs") or [["NIFTY 500", 1]])[0][0], B.month_end(con, newest))
    if ixnow is None and cov > 80:
        ixnow = sum(w * now[i] for i, w in wb.items() if i in now) / cov
    F = []
    for k in ks + only:
        o, s, z = t["official"].get(k) or {}, b.get(k) or {}, P.fund_size(con, k)
        F.append({"key": k, "name": short(s.get("name") or o.get("scheme") or k), "full": s.get("name") or o.get("scheme"), "house": s.get("house_name") or P.house_name(con, k.split("-")[1]), "me": k == key, "files": k in W,
                  "who": [{"name": w["name"], "since": w["since"], "loose": w["loose"], "role": w["role"]} for w in (t["who"].get(k) or [])[:3]], "size": z["cr"], "size_on": z["on"], "size_src": z["src"],
                  "ret": {str(y): o.get(f"direct_{y}y") for y in (1, 3, 5, 10)}, "months": sorted(m for m in H.get(k, {}) if m >= first), "nav": {p: r3(100 * x) for p, x in (nav.get(k) or {}).items() if p >= first}, "carried": how.get(k) or {}})
    o = t["official"].get(key) or {}
    return {"found": True, "key": key, "plus": plus, "kin": kin(con, key), "rule": rule, "bench": {"name": ix, "ret": {str(y): o.get(f"bench_{y}y") for y in (1, 3, 5, 10)}, "month": {p: r3(100 * x) for p, x in lev.items() if p >= first}, "est": P.bench_old(con, key) if first < B.FEED else None, "how": P.bench_how(con, key)}, "ret_on": T.day(o["as_of"]) if o.get("as_of") else None,
            "months": months, "start": B.back(first), "funds": F, "rows": rows, "w": W, "q": Q, "b": bench, "r": R, "mv": moves, "gift": gift, "now": {"r": now, "bench": r3(ixnow), "from": T.day(B.month_end(con, newest)), "to": T.day(last) if last else None}, "flat": FLAT,
            "src": [["Holdings and share counts", "each fund house's own monthly portfolio file"], P.bench_how(con, key), ["Fund returns", "AMFI month-end NAV, direct plan, after costs"],
                    ["Share returns", "NSE closing prices, adjusted for splits and bonuses; for a few small shares, the price inside the fund files"]]}


def level_now(con, ix, d0):
    n = P.LEVEL.get(ix, ix)
    r = con.execute("SELECT close FROM index_daily WHERE lower(index_name) = lower(?) AND date IN (?, (SELECT max(date) FROM index_daily WHERE lower(index_name) = lower(?))) ORDER BY date", (n, d0, n)).fetchall()
    return 100 * (r[1][0] / r[0][0] - 1) if len(r) == 2 else None


def short(n):
    n = re.sub(r"\s*(transportation (and|&) logistics|fund|direct|growth|mutual)\b.*$", "", n or "", flags=re.I).strip(" -")
    return {"Aditya Birla Sun Life": "Aditya Birla", "ICICI Prudential": "ICICI Pru"}.get(n, n)


# ---- the same sums in Python, for the stories, the notes and the test

def earned(v, k, p, against="b"):
    """share index -> basis points earned in month p by holding a different weight from the benchmark (or from another fund)."""
    ps = [v["start"]] + v["months"]
    q = ps[ps.index(p) - 1]
    w, r, m = v["w"][k].get(q), v["r"][p], v["bench"]["month"].get(p)
    if not w or m is None:
        return {}
    o = v["b"][q] if against == "b" else v["w"][against].get(q)
    if not o:
        return {}
    return {i: (w.get(i, 0) - o.get(i, 0)) * (r[i] - m) for i in set(w) | set(o) if i in r}


def total(v, k, ps, against="b"):
    out = {}
    for p in ps:
        for i, x in earned(v, k, p, against).items():
            out[i] = out.get(i, 0) + x
    return out


def _selftest(con=None):
    own = con is None
    con = con or sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    k = "s-uti-utitransportationandlogistics"
    v = _versus(con, k)
    live = [f for f in v["funds"] if f["files"]]
    assert v["found"] and live[0]["key"] == k and 4 <= len(live) <= 8 and all("transport" in f["full"].lower() for f in v["funds"]), [f["full"] for f in v["funds"]]
    p = v["months"][-2]
    for f in live[:2]:                                                         # what the positions earned must sit close to what the NAV did against the benchmark
        got = [(sum(earned(v, f["key"], q).values()) / 100, f["nav"][q] - v["bench"]["month"][q]) for q in v["months"][1:] if q in f["nav"] and q in v["bench"]["month"]]
        assert len(got) > 8 and st.median(abs(a - c) for a, c in got) < 0.6, (f["name"], got)
    assert abs(sum(v["b"][p].values()) - 100) < 0.5
    if own:
        con.close()


if __name__ == "__main__":
    _selftest()
    print("rivals self-test passed")
