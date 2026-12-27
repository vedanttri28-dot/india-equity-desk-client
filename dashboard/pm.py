"""The fund desk: any manager, scheme or house as "my portfolio", measured against its own official benchmark.

desk list (house, manager, scheme), the portfolio beside its benchmark, hits and misses month by month, and what to look at next.
Holdings: fund_position (month-end files). Benchmarks and official returns: scripts/fund_benchmarks.py. Prices: ours, demerger days neutralised.
Descriptive only: nothing here is a test, a call or an order, and no other part of the engine reads it.
"""
import json
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import desk as D                                                               # noqa: E402
import smart as S                                                              # noqa: E402
import today as T                                                              # noqa: E402
import fund_positions as FP                                                    # noqa: E402

KEY = re.compile(r"[sph]-[a-z0-9-]{2,140}|me")
SKIP = B.SKIP + ("note", "text", "sub") + ("quote",)
FLAT = 0.10                                                                    # a gap to the benchmark under 0.1 point is no position
SPEED = 0.2                                                                    # share of a day's delivery one fund can trade without pushing the price: judgement
mem, back = B.mem, B.back
r1 = lambda v: None if v is None else round(v, 1)
r2 = lambda v: None if v is None else round(v, 2)
pts = lambda v: f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.2f}"


# ---------- who runs what ----------
def person(name):
    """First and last word, so 'Sachin Trivedi' and 'Sachin Dinesh Trivedi' of one house are one manager."""
    w = [x for x in re.sub(r"[^a-z ]", " ", re.sub(r"\b(mr|ms|mrs|dr|shri|smt)\b\.?", " ", name.lower())).split() if x]
    return f"{w[0]}-{w[-1]}" if w else ""


def tables(con):
    """Everything about schemes that is not a holding: official benchmark, returns, category, managers. Missing tables give an empty shell."""
    def build():
        has = lambda t: T.one(con, "SELECT 1 FROM sqlite_master WHERE name = ?", t)
        out = {"bench": {}, "official": {}, "who": {}, "people": {}, "as_of": None}
        if not has("scheme_benchmark"):
            return out
        now = dict(B.old("SELECT was, now FROM alias"))
        sk = lambda h, s: now.get(k := f"s-{h}-{FP.norm(s)}", k)
        for r in sorted(T.rows(con, "SELECT * FROM scheme_benchmark"), key=lambda r: f"s-{r['house']}-{FP.norm(r['scheme'])}" not in now):      # a renamed fund has two rows: the one under today's name comes last and stays
            out["bench"][sk(r["house"], r["scheme"])] = {"name": r["name"], "legs": json.loads(r["legs"]), "kind": r["kind"], "note": r["note"], "category": r["category"], "scheme": r["scheme"], "house": r["house"], "official": r["official_scheme"]}
        out["as_of"] = T.one(con, "SELECT max(as_of) FROM scheme_official")
        off = {}
        for r in T.rows(con, "SELECT * FROM scheme_official ORDER BY as_of"):
            off[r["house"], r["scheme"]] = r
        plain = {(h, FP.norm(s).replace("heath", "health").replace("balanceadv", "balancedadv")): r for (h, s), r in off.items()}      # AMFI's own misprints
        cats = {re.sub("[^a-z]", "", (r["category"] or "").lower()): r["category"] for r in off.values()}
        for k, b in out["bench"].items():
            o = off.get((b["house"], b["official"] or b["scheme"])) or plain.get((b["house"], re.sub("alloc$", "allocation", re.sub("advt$", "advantage", k.split("-")[2].replace("elsstaxsaver", "elss")))))
            if not o and not b["category"]:                                    # AMFI has no line for it (closed-end series, pension schemes): the kind its own name states, if it states one
                n = k.split("-")[2]
                b["category"] = "ELSS" if re.search("elss|tax(ad|series)|longterm(adv|wealth)", n) and "ELSS" in cats.values() else next((v for c, v in sorted(cats.items(), key=lambda x: -len(x[0])) if c and c in n), None)
            if o:
                out["official"][k] = o
        near = max((r[0] for r in con.execute("SELECT max(last_month) FROM fund_manager_role") if r[0]), default=None)
        fund_of = defaultdict(set)                                             # house, plain fund name -> scheme keys
        for h, s, f in con.execute("SELECT DISTINCT house, scheme, fund FROM fund_scheme_month"):
            fund_of[h, FP.norm(f)].add(sk(h, s)); fund_of[h, FP.norm(s)].add(sk(h, s))
        for k, b in out["bench"].items():
            fund_of[b["house"], FP.norm(b["scheme"])].add(k)
            o = out["official"].get(k)
            if o and o["fund"]:
                fund_of[b["house"], FP.norm(o["fund"])].add(k)
        R0, first = T.rows(con, "SELECT house, fund, manager, role, since, joint, last_month, first_month FROM fund_manager_role"), {}
        for r in R0:
            if r["first_month"]:
                k = (r["house"], FP.norm(r["fund"]))
                first[k] = min(first.get(k, "9999"), r["first_month"])
        for r in R0:
            r["manager"] = T.person(r["manager"])
            p = person(r["manager"])
            if not p:
                continue
            pk = f"p-{r['house']}-{p}"
            now = not r["last_month"] or not near or r["last_month"] >= back(near, 2)
            e = out["people"].setdefault(pk, {"key": pk, "house": r["house"], "name": "", "n": 0, "funds": {}})
            if len(r["manager"]) > len(e["name"]) and len(r["manager"].split()) <= 3 or not e["name"]:
                e["name"] = B.nice(r["manager"]) if r["manager"].isupper() else r["manager"]
            if len(r["manager"].split()) == 2:
                e["short"] = r["manager"]
            for k in fund_of.get((r["house"], FP.norm(r["fund"])), ()):
                o = e["funds"].get(k)
                if not o or now and not o["now"]:
                    e["funds"][k] = {"since": r["since"] or r["first_month"], "loose": not r["since"] and r["first_month"] == first.get((r["house"], FP.norm(r["fund"]))), "sole": not r["joint"], "role": r["role"], "now": now, "to": None if now else r["last_month"]}
        for pk, e in out["people"].items():
            e["name"] = e.pop("short", None) or e["name"]
            for k, f in e["funds"].items():
                if f["now"]:
                    out["who"].setdefault(k, []).append({"key": pk, "name": e["name"], "since": f["since"], "loose": f["loose"], "sole": f["sole"], "role": f["role"]})
        for k, L in out["who"].items():                                        # the order the house itself prints: the person who picks the shares comes before the one who runs the bonds
            team = (B.base(con)["schemes"].get(k, {}).get("team") or "").lower()
            L.sort(key=lambda w: team.find(w["name"].split()[-1].lower()) % 10 ** 6)
        return out
    return mem("pm_tables", build)


def house_name(con, h):
    b = B.base(con)
    return next((s["house_name"] for s in b["schemes"].values() if s["house"] == h), None)


def desk_list(con):
    """Every house, manager and scheme the switcher offers. Schemes with no portfolio file are listed too and say so."""
    B.fresh(con)

    def build():
        b, t = B.base(con), tables(con)
        names = {s["house"]: s["house_name"] for s in b["schemes"].values()}
        for h in {x["house"] for x in t["bench"].values()} - set(names):
            names[h] = HOUSES.get(h, h.upper())
        sch = {}
        for k in set(b["schemes"]) | set(t["bench"]):
            s, x, o = b["schemes"].get(k), t["bench"].get(k), t["official"].get(k)
            if s and not s["live"]:
                s = None
            if not s and not o:
                continue
            h, z = (s or x)["house"], fund_size(con, k)
            sch[k] = {"key": k, "name": s["name"] if s else B.nice(x["scheme"]), "house": h, "category": CAT(x and x["category"]) or (s and s["kind"]) or "Other", "size": z["cr"], "size_on": z["on"], "size_src": z["src"],
                      "month": T.month(s["last"]) if s else None, "held": bool(s), "passive": bool(s and s["passive"]), "bench": x and x["name"], "who": [p["key"] for p in t["who"].get(k, [])]}
        ppl = [{"key": pk, "name": e["name"], "house": e["house"], "funds": sorted((k for k, f in e["funds"].items() if f["now"] and k in sch), key=lambda k: -(sch[k]["size"] or 0)), "past": sorted(k for k, f in e["funds"].items() if not f["now"] and k in sch)} for pk, e in t["people"].items()]
        ppl = [p for p in ppl if p["funds"]]
        for p in ppl:
            p["size"] = sum(sch[k]["size"] or 0 for k in p["funds"])
        hs = [{"key": h, "name": names[h], "size": sum(s["size"] or 0 for s in sch.values() if s["house"] == h), "n": sum(s["house"] == h for s in sch.values()), "held": sum(s["house"] == h and s["held"] for s in sch.values())} for h in names]
        hs = sorted((h for h in hs if h["n"]), key=lambda h: -h["size"])
        me = next((p for p in ppl if p["house"] == "uti" and p["key"].endswith("sachin-trivedi")), ppl[0] if ppl else None)
        first = next((k for k in me["funds"] if sch[k]["held"] and "transport" in k), next((k for k in me["funds"] if sch[k]["held"]), None)) if me else max((k for k in sch if sch[k]["held"]), key=lambda k: sch[k]["size"] or 0)
        out = {"houses": hs, "people": sorted(ppl, key=lambda p: p["name"]), "schemes": sorted(sch.values(), key=lambda s: -(s["size"] or 0)), "first": {"house": sch[first]["house"], "who": me and me["key"], "key": first},
               "cover": f"{len(sch)} equity and hybrid schemes at {len(hs)} fund houses. {sum(s['held'] for s in sch.values())} have their month-end portfolio here. For the other {sum(not s['held'] for s in sch.values())} the fund house's site does not let a program read the file, so only AMFI's published returns show."}
        T.assert_plain(out, skip=SKIP + ("house", "who", "funds", "past", "first"))
        return out
    return mem("pm_list", build)


HOUSES = {"kotak": "Kotak Mahindra Mutual Fund", "mahindra": "Mahindra Manulife Mutual Fund", "edelweiss": "Edelweiss Mutual Fund", "jm": "JM Financial Mutual Fund", "trust": "Trust Mutual Fund", "navi": "Navi Mutual Fund", "hsbc": "HSBC Mutual Fund",
          "samco": "Samco Mutual Fund", "other": "Other houses", "axis": "Axis Mutual Fund", "bajaj": "Bajaj Finserv Mutual Fund", "jio": "Jio BlackRock Mutual Fund", "zerodha": "Zerodha Mutual Fund", "unifi": "Unifi Mutual Fund", "angel": "Angel One Mutual Fund", "capitalmind": "Capitalmind Mutual Fund",
          "abakkus": "Abakkus Mutual Fund", "choice": "Choice Mutual Fund", "nuvama": "Nuvama Mutual Fund"}


def theme(c):
    """Sector and theme funds: AMFI files some of them under names such as Services."""
    return bool(re.search(r"sector|thematic|^services$|banking|index|infrastructure|consumption|pharma|technology|energy", CAT(c) or "", re.I))


def CAT(c):
    return re.sub(r"\s+", " ", re.sub(r"^(Equity|Hybrid|Solution|Other)[^-:]*[-:]\s*", "", c)).strip() if c else None


# ---------- one desk: a scheme, a manager's funds together, a house, or the reader's own list ----------
def bench_w(con, k, p):
    """Benchmark weights of one scheme for month p: isin -> percent, summing to 100. {} when nothing within three months before (or the first month after)."""
    legs = (tables(con)["bench"].get(k) or {}).get("legs") or [("NIFTY 500", 1.0)]

    def one(ix):
        def build():
            if o := official(con, ix):                                         # NSE's own weights, where they have been loaded (scripts/index_official.py)
                if p in o:
                    return B.norm100(o[p])
                q = max((m for m in o if back(p, 6) <= m < p), default=None)
                if q:
                    return carried(con, ix, o[q], q, p)
            if p < B.FEED and (w := dict(B.old("SELECT isin, weight_pct FROM index_weight WHERE index_name = ? AND period = ?", ix, p))):
                return B.norm100(w)                                            # carried back from April 2025 by price: scripts/fund_history.py
            q = T.one(con, "SELECT max(period) FROM index_weight WHERE index_name = ? AND period BETWEEN ? AND ?", ix, back(p, 3), p) or T.one(con, "SELECT min(period) FROM index_weight WHERE index_name = ? AND period BETWEEN ? AND ?", ix, p, back(p, -2))
            return B.norm100(dict(con.execute("SELECT isin, weight_pct FROM index_weight WHERE index_name = ? AND period = ? AND weight_pct > 0", (ix, q)))) if q else {}
        return mem(("ixw", ix, p), build)
    out = defaultdict(float)
    for ix, x in legs:
        for i, w in one(ix).items():
            out[i] += w * x
    return B.norm100(out)


def official(con, ix):
    """month -> {isin: weight} as NSE Indices prints them. {} until a licensed or hand-loaded file is there."""
    def build():
        out = {}
        if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'index_weight_official'"):
            for n, p, i, w in con.execute("SELECT index_name, period, isin, weight_pct FROM index_weight_official"):
                out.setdefault(n, {}).setdefault(p, {})[i] = w
        return out
    return mem(("ixo",), build).get(ix, {})


def carried(con, ix, w, q, p):
    """Official weights of month q taken to month p by each share's price. Who is a member in p comes from our own list for p: a share that left goes out, one that joined comes in at our weight for it."""
    w = dict(w)
    for m in months_between(q, p):
        r = B.returns(con, m)                                                  # from the end of m to the end of the next month
        w = {i: x * (1 + (r.get(i) or 0)) for i, x in w.items()}
    w, ours = B.norm100(w), dict(con.execute("SELECT isin, weight_pct FROM index_weight WHERE index_name = ? AND period = ? AND weight_pct > 0", (ix, p)))
    return B.norm100({i: w.get(i, x) for i, x in ours.items()} if ours else w)


def months_between(q, p):
    out = []
    while q < p:
        out.append(q)
        q = back(q, -1)
    return out


def bench_how(con, k):
    """Where the benchmark's weights come from, in words the reader can check. -> [what, said, link, 'filed' | 'ours']"""
    b = tables(con)["bench"].get(k) or {}
    say, ours = [], False
    for ix, _ in b.get("legs") or [("NIFTY 500", 1.0)]:
        o, r = official(con, ix), con.execute("SELECT basis, source FROM index_weight WHERE index_name = ? ORDER BY period DESC LIMIT 1", (ix,)).fetchone()
        if o:
            say.append(f"{ix}: NSE's own published weights, {len(o)} month ends to {T.month(max(o))}. Months between them are carried by each share's price, which is our estimate")
            ours = ours or max(o) < B.FEED
        elif r and r[0] == "tracked":
            who = [x.strip() for x in re.sub("^holdings of ", "", r[1] or "").split(",")]
            who = ", ".join(B.nice(x).replace(" Etf", " ETF") if x.isupper() else x for x in who[:2]) + (f" and {len(who) - 2} more" if len(who) > 2 else "")
            say.append(f"{ix}: read from the monthly files of index funds that copy it" + (f" ({who})" if who else ""))
        else:
            ours, c = True, CHECK.get(ix)
            say.append(f"{ix}: our estimate, the index's members by price and free float" + (f". On {T.day(c['on'])} the {c['matched']} largest were within {max(.01, c['largest']):.2f} points of NSE's own factsheet" if c else "") if ix.startswith("Nifty Transp") or not r else f"{ix}: our estimate, {r[1]}")
    return ["Benchmark weights", ". ".join(say), None, "ours" if ours else "filed"]


def bench_old(con, k):
    """What the benchmark weights before April 2025 rest on, and how far they miss the index's own monthly return. None when there are none."""
    legs = (tables(con)["bench"].get(k) or {}).get("legs") or [("NIFTY 500", 1.0)]
    r = [x for ix, _ in legs for x in B.old("SELECT first, miss, worst, note FROM index_check WHERE index_name = ? AND first IS NOT NULL", ix)]
    if not r:
        return None
    m, w = max(x[1] for x in r), max(x[2] for x in r)
    return {"from": T.month(max(x[0] for x in r)), "to": T.month(back(B.FEED)), "miss": m, "worst": w, "say": f"The index rebuilt this way misses its own published return by {m:.1f} points a month on average and {w:.1f} at worst"}


CHECK = json.loads(f.read_text(encoding="utf-8")) if (f := Path(__file__).resolve().parents[1] / "data/processed/index_check.json").exists() else {}      # ours beside NSE's factsheet: scripts/index_official.py check
# benchmark list -> the index whose daily level we hold; for BSE indices the nearest NSE one
LEVEL = {"Nifty 200 Quality 30": "NIFTY200 Quality 30", "Nifty 500 Multicap 50:25:25": "Nifty500 Multicap 50:25:25", "Nifty 500 Shariah": "Nifty500 Shariah", "Nifty Healthcare": "Nifty Healthcare Index", "BSE 1000": "Nifty 1000", "BSE 250 LargeMidCap": "Nifty LargeMidcap 250", "BSE Healthcare": "Nifty Healthcare Index",
         "BSE Housing": "Nifty Housing", "BSE India Infrastructure": "Nifty Infrastructure", "BSE PSU": "Nifty PSE", "BSE Quality": "NIFTY200 Quality 30", "BSE Teck": "NIFTY IT", "S&P BSE 150 MidCap": "NIFTY Midcap 150", "S&P BSE 250 SmallCap": "NIFTY Smallcap 250", "S&P Bse 100": "Nifty 100", "S&P Bse 500": "Nifty 500", "S&P Bse Sensex": "Nifty 50"}


def level(con, ix):
    """Month -> return of one index with its dividend yield added. (returns, name used, whether it is a neighbour)"""
    def build():
        n = LEVEL.get(ix, ix)
        r = con.execute("SELECT date, close, div_yield FROM index_daily WHERE index_name = (SELECT index_name FROM index_daily WHERE lower(index_name) = lower(?) LIMIT 1) AND date >= '2019-01-01' ORDER BY date", (n,)).fetchall()
        end = {d[:7]: (c, y or 1.2) for d, c, y in r}
        ps = sorted(end)
        return {b: end[b][0] / end[a][0] - 1 + end[a][1] / 1200 for a, b in zip(ps, ps[1:]) if back(b) == a}, n, ix.lower().startswith(("bse", "s&p"))
    return mem(("level", ix), build)


def yard(con, ks):
    """The benchmark's own monthly returns for these schemes, by fund size. None when bonds are part of it or an index has no history here."""
    t, b, out, tot, near = tables(con), B.base(con)["schemes"], defaultdict(float), 0, []
    legs = defaultdict(float)
    for k in ks:
        L = (t["bench"].get(k) or {}).get("legs") or [("NIFTY 500", 1.0)]
        if sum(x for _, x in L) < .95:
            return None, []
        z = size_of(b[k]) or 1
        tot += z
        for ix, x in L:
            legs[ix] += x * z
    got = {ix: level(con, ix) for ix in legs}
    ps = set.intersection(*(set(r) for r, _, _ in got.values())) if got else set()
    for ix, x in legs.items():
        for p in ps:
            out[p] += x / tot * got[ix][0][p]
        if got[ix][2]:
            near.append(f"{got[ix][1]} in place of {ix}")
    return (dict(out) if len(ps) >= 12 else None), near


def members(con, key):
    """Scheme keys behind a desk key, largest first, only those with a portfolio."""
    b = B.base(con)["schemes"]
    if key.startswith("s-"):
        L = [key]
    elif key.startswith("p-"):
        p = next((p for p in desk_list(con)["people"] if p["key"] == key), None)
        L = p["funds"] if p else []
    else:
        L = [s["key"] for s in desk_list(con)["schemes"] if f"h-{s['house']}" == key and s["category"] and not s["passive"]]
    return [k for k in L if k in b and b[k]["live"]]


def size_of(s, p=None):
    m = s["months"].get(p or s["last"]) or {}
    return m.get("aum") or 0


def fund_size(con, k):
    """How big one scheme is: rupees crore, the day it is for and where it stands. The only place that decides this, so that every page prints the same figure.
    The fund house's own month-end portfolio file comes first, because the weights are shares of that total; AMFI's table is used only for a fund without a file."""
    s, o = B.base(con)["schemes"].get(k), tables(con)["official"].get(k) or {}
    if s and s["live"] and size_of(s):
        return {"cr": round(size_of(s)), "on": T.day(B.month_end(con, s["last"])), "src": "portfolio file"}
    if o.get("aum_cr"):
        return {"cr": round(o["aum_cr"]), "on": T.day(o["as_of"]), "src": "AMFI"}
    return {"cr": round(size_of(s)), "on": T.day(B.month_end(con, s["last"])), "src": "portfolio file"} if s and size_of(s) else {"cr": None, "on": None, "src": None}


def filed(u):
    """isin -> its weight in the whole fund, as the fund house prints it (several schemes: rupees held over their size). Every page prints this one. u["w"] leaves the cash out: it is for sums, never for show."""
    p, n = u.get("file") or {}, u.get("nav") or 1
    return {i: p.get(i) or x * n for i, x in u["w"].items()}


def today_(con, u):
    """isin -> the filed weight carried to the newest close: each share grows or shrinks with its price, and cash and bonds stay as they were. (weights, the day), or (None, None). An estimate: it assumes nothing was traded since."""
    px, w = daily(con), filed(u)
    d0 = max((d for d in px.index if d <= u["typed"]), default=None) if u.get("typed") else B.month_end(con, u["month"])
    if d0 not in px.index or px.index[-1] <= d0:
        return None, None
    r = (px.iloc[-1] / px.loc[d0] - 1).dropna()
    grown = {i: x * (1 + float(r.get(i, 0))) for i, x in w.items()}
    whole = 100 + sum(grown.values()) - sum(w.values())
    return {i: 100 * x / whole for i, x in grown.items()}, T.day(px.index[-1])


def unit(con, key, picks=None, p=None):
    """One shape for all: shares w and benchmark b in percent of the money in shares, rupees val, size, schemes behind it."""
    B.fresh(con)
    base = B.base(con)
    if key == "me":
        f = B.facts(con)
        w = {i: float(x) for i, x in (picks or {}).items() if i in f and x > 0}
        if not w:
            return None
        q = base["newest"]
        return {"key": "me", "name": "My own portfolio", "house": None, "ks": [], "w": B.norm100(w), "b": bench_w(con, "me", q), "val": {}, "size": None, "cash": r1(100 - sum(w.values())), "nav": sum(w.values()) / 100, "month": q, "bench": {"name": "Nifty 500 TRI", "kind": "exact", "note": None, "category": None}}
    if picks:
        u = unit(con, key, None, p)
        return u and changed(con, u, picks)
    ks = members(con, key)
    if not ks:
        return None
    t, val, bw, size, months, print_ = tables(con), defaultdict(float), defaultdict(float), 0, [], {}
    for k in ks:
        s = base["schemes"][k]
        q = p or s["last"]
        if q not in s["months"]:
            continue
        months.append(q)
        size += size_of(s, q)
        pos = B.pos_of(con, k, q)
        tot = sum(v for _, v, _ in pos.values())
        print_ = {i: x for i, (x, _, _) in pos.items()} if len(ks) == 1 else {}    # one scheme: the weight its own file prints
        for i, (_, v, _) in pos.items():
            val[i] += v
        for i, w in bench_w(con, k, q).items():
            bw[i] += w * tot
    if not val:
        return None
    b0 = t["bench"].get(ks[0]) or {"name": None, "kind": "stand-in", "note": "No official benchmark found; the Nifty 500 is shown.", "category": None}
    if len(ks) > 1:
        nm = list(dict.fromkeys((t["bench"].get(k) or b0)["name"] or "Nifty 500" for k in ks))
        b0 = {"name": f"Each fund's own benchmark, by fund size ({len(nm)} {'index' if len(nm) == 1 else 'indices'})", "kind": "stand-in" if any((t["bench"].get(k) or b0)["kind"] == "stand-in" for k in ks) else "exact", "note": None, "category": None}
    name = base["schemes"][key]["name"] if key.startswith("s-") else next((x["name"] for x in desk_list(con)["people"] if x["key"] == key), None) or house_name(con, key[2:])
    return {"key": key, "name": name, "house": base["schemes"][ks[0]]["house_name"], "ks": ks, "w": B.norm100(val), "b": B.norm100(bw), "val": dict(val), "size": round(size) if size else None,
            "cash": r1(100 - 100 * sum(val.values()) / size) if size else None, "nav": sum(val.values()) / size if size else 1, "file": print_, "month": max(months), "bench": b0}


# ---------- prices ----------
def rets(con, p):
    """Return of every share from the end of month p to the end of the next: our adjusted closes, else the price inside the fund files with splits removed."""
    def build():
        out, n = dict(B.returns(con, p)), back(p, -1)
        fac = B.split_factor(con, p, n)
        raw = (B.STORE["now"] if getattr(B.BUILD, "at", None) is None else B.BUILD.at[0]).get("implied", {})
        a, c = raw.get(p, {}), raw.get(n, {})
        for i, v in c.items():
            if i not in out and i in a and a[i] > 0:
                r = v * fac.get(i, 1) / a[i] - 1
                if -.35 < r < 1.5:                                             # a deeper one-month fall in a share we have no price for is as likely a demerger as a loss: left out
                    out[i] = r
        return out
    return mem(("pm_rets", p), build)


def daily(con):
    """Last 260 sessions of adjusted closes, one column a share, demerger days neutralised."""
    def build():
        import pandas as pd
        from factor_returns import without_demergers
        d0 = T.one(con, "SELECT min(date) FROM (SELECT DISTINCT date FROM price_daily WHERE entity = 'NIFTY500' OR ticker = '^CRSLDX' ORDER BY date DESC LIMIT 260)") or T.one(con, "SELECT date(max(date), '-380 day') FROM price_daily WHERE kind = 'stock'")
        px = pd.read_sql("SELECT entity, date, adj_close FROM price_daily WHERE +kind = 'stock' AND adj_close > 0 AND date >= ?", con, params=(d0,)).pivot_table(index="date", columns="entity", values="adj_close")
        return without_demergers(con, px).ffill(limit=5)
    return mem("pm_daily", build)


def since(con, w, b, p, on=None):
    """What the last published portfolio and its benchmark have done from that month end to the newest close, if nothing was traded since. A typed list starts at the last close on or before the day it was typed."""
    px = daily(con)
    d0 = max((d for d in px.index if d <= on), default=None) if on else B.month_end(con, p)
    if d0 not in px.index or px.index[-1] <= d0:
        return None
    r = (px.iloc[-1] / px.loc[d0] - 1).dropna()
    def one(x):
        have = {i: v for i, v in x.items() if i in r.index}
        t = sum(have.values())
        return (100 * sum(v * r[i] for i, v in have.items()) / t, t) if t > 50 else (None, t)
    (a, ca), (c, _) = one(w), one(b)
    if a is None or c is None:
        return None
    rel = {i: (w.get(i, 0) - b.get(i, 0)) / 100 * (100 * r[i] - c) for i in set(w) | set(b) if i in r.index}
    return {"from": T.day(d0), "to": T.day(px.index[-1]), "fund": r2(a), "bench": r2(c), "gap": r2(a - c), "covered": round(ca), "_r": {i: 100 * float(v) for i, v in r.items()}, "_c": rel, "_b": c}


def te_split(con, w, b):
    """Tracking error expected from the last year of daily prices, and each share's part of it (parts add up to the whole)."""
    px = daily(con)
    a = {i: w.get(i, 0) - b.get(i, 0) for i in set(w) | set(b)}
    ids = [i for i in a if i in px.columns and px[i].notna().sum() >= 120]
    if len(ids) < 5:
        return None
    import numpy as np
    R = px[ids].pct_change(fill_method=None).iloc[1:].fillna(0).to_numpy()
    bw = np.array([b.get(i, 0) for i in ids]); bw = bw / (bw.sum() or 1)
    ww = np.array([w.get(i, 0) for i in ids]); ww = ww / (ww.sum() or 1)
    aw = ww - bw                                                               # both sides on the shares we have prices for, so a small company without prices is not read as cash
    C = np.cov(R, rowvar=False) * 252
    v = float(aw @ C @ aw)
    te = v ** .5
    part = aw * (C @ aw) / v if v > 0 else aw * 0
    beta = float((ww @ C @ bw) / (bw @ C @ bw)) if bw.any() else None
    return {"te": round(100 * te, 1), "beta": r2(beta), "vol": round(100 * float(ww @ C @ ww) ** .5, 1), "bvol": round(100 * float(bw @ C @ bw) ** .5, 1), "part": {i: 100 * float(x) for i, x in zip(ids, part)}, "covered": round(sum(w.get(i, 0) for i in ids))}


# ---------- the portfolio beside its benchmark ----------
def standing(con, k):
    """AMFI's published returns for one scheme beside its benchmark, and where it stands in its own category."""
    t = tables(con)
    o = t["official"].get(k)
    if not o:
        return None
    peers = [x for q, x in t["official"].items() if x["category"] == o["category"] and x["as_of"] == o["as_of"]]
    rows = []
    for y in (1, 3, 5, 10):
        a, c = o[f"direct_{y}y"], o[f"bench_{y}y"]
        L = sorted((x[f"direct_{y}y"] for x in peers if x[f"direct_{y}y"] is not None), reverse=True)
        rows.append({"years": y, "fund": r1(a), "bench": r1(c), "gap": r1(a - c) if a is not None and c is not None else None, "rank": L.index(a) + 1 if a is not None and len(L) >= 4 else None, "of": len(L), "mid": r1(st.median(L)) if L else None})
    return {"rows": rows, "category": CAT(o["category"]), "on": T.day(o["as_of"]), "source": "AMFI, direct plan, after fund costs, a year for periods over one year"}


def share(con, i, f, lst, extra):
    return {"isin": i if f.get(i, {}).get("ours") else None, "id": i, "symbol": f[i]["symbol"] if i in f else i, "name": f[i]["name"] if i in f else i, "sector": f[i]["sector"] if i in f else "Not classified", "tag": B.tag(lst, i), **extra}


def fund(con, key, picks=None):
    """The portfolio page."""
    u = unit(con, key, picks)
    if not u:
        s = next((s for s in desk_list(con)["schemes"] if s["key"] == key), None)
        if s:                                                                  # listed by AMFI, but its portfolio file is not readable here
            t = tables(con)
            return {"found": True, "held": False, "key": key, "name": s["name"], "house": next(h["name"] for h in desk_list(con)["houses"] if h["key"] == s["house"]), "category": s["category"], "size": s["size"], "size_on": s["size_on"], "size_src": s["size_src"], "bench": s["bench"], "who": who(con, [key]), "standing": standing(con, key), "note": "We hold no portfolio for this scheme: the fund house's site does not let a program read its monthly file. AMFI's published returns are shown; holdings pages stay empty."}
        return {"found": False}

    def build():
        f, lst, fl = B.facts(con), S.lists(con), B.flows(con)
        w, b, sh, nav = u["w"], u["b"], filed(u), u.get("nav") or 1
        est, eday = today_(con, u)
        a = {i: sh.get(i, 0) - b.get(i, 0) for i in set(w) | set(b)}
        te, now = te_split(con, w, b), since(con, w, b, u["month"], u.get("typed"))
        ret = now["_r"] if now else {}
        crore = lambda i: u["val"].get(i)
        mv = {}
        for k in u["ks"]:
            for i, (what, ch, cr) in (B.moves(con, k) or {}).items():
                m = mv.setdefault(i, [0.0, set()]); m[0] += cr; m[1].add(what)
        cn, own_ = B.counts(con, u["ks"]), set(u.get("tried") or ())
        def row(i):
            d = f.get(i, {}).get("delivery")
            m = mv.get(i)
            n, dn = (None, None) if u.get("typed") or i in own_ else cn.get(i, (0, 0))          # a weight set by hand has no share count
            what = None if not m or m[1] <= {"Held"} else next(iter(m[1])) if len(m[1]) == 1 else "Bought" if m[0] > 0 else "Sold"
            return share(con, i, f, lst, {"n": n, "dn": dn, "w": r2(sh.get(i, 0)), "est": r2(est.get(i, 0)) if est else None, "b": r2(b.get(i, 0)), "a": r2(a[i]), "part": r1(te["part"].get(i)) if te else None, "ret": r1(ret.get(i)), "add": r2(now["_c"].get(i)) if now else None,
                    "crore": round(crore(i)) if crore(i) else None, "days": r1(crore(i) / (d * SPEED)) if crore(i) and d else None, "moved": what if what != "Held" else None, "cr": round(m[0]) if m and what and what != "Held" else None,
                    "own": round(100 * fl["own"].get(i, 0) / fl["schemes"]) if fl["schemes"] else None})
        rows = sorted((row(i) for i in a if w.get(i, 0) >= .005 or b.get(i, 0) >= .15), key=lambda r: -r["a"])
        sw, sb = B.shape(con, w), B.shape(con, b) if b else None
        secs = sorted(set(sw["sectors"]) | set(sb["sectors"] if sb else ()), key=lambda s: -abs(sw["sectors"].get(s, 0) - (sb["sectors"].get(s, 0) if sb else 0)))
        tes = defaultdict(float)
        for i, x in (te["part"] if te else {}).items():
            tes[f[i]["sector"] if i in f else "Not classified"] += x
        num = lambda x, s: sum(1 for i in x if x[i] > 0 and (f[i]["sector"] if i in f else "Not classified") == s)
        sect = [{"name": s, "n": num(w, s), "nb": num(b, s), "w": r1(nav * sw["sectors"].get(s, 0)), "b": r1(sb["sectors"].get(s, 0)) if sb else None, "a": r1(nav * sw["sectors"].get(s, 0) - (sb["sectors"].get(s, 0) if sb else 0)), "part": r1(tes.get(s))} for s in secs]
        sect = [s for s in sect if max(s["w"], s["b"] or 0) >= .3]
        act = 100 - B.meet(w, b) if b else None
        e = B.base(con)["ent"].get(key) or {"members": u["ks"], "w": w}
        ym, near = yard(con, u["ks"]) if u["ks"] else (None, [])
        rec = B.record(con, {**e, "w": w, "members": u["ks"]}, m=ym) if ym else None
        over = [r for r in rows if r["a"] > FLAT]
        under = [r for r in rows[::-1] if r["a"] < -FLAT]
        zero = [r for r in under if r["w"] < .005]
        slow = sorted((r for r in rows if r["days"] and r["days"] > 5), key=lambda r: -r["days"])
        top10 = sum(sorted(sh.values(), reverse=True)[:10])
        big = max(w, key=w.get)
        st0 = standing(con, u["ks"][0]) if len(u["ks"]) == 1 else None
        val, legs = B.style(con, w), None
        vb = B.style(con, b) if b else None
        for x, y in zip(val["value"], vb["value"] if vb else ()):
            x["index"] = y["mine"]
        for x, y in zip(val["legs"], vb["legs"] if vb else ()):
            x["net"], x["bnet"] = x["in"] - x["against"], y["in"] - y["against"]
        bits = []
        if act is not None:
            bits.append(f"{act:.0f}% of the share money sits differently from the benchmark" + (" (close to the index)" if act < 40 else " (a real stock picker's book)" if act > 65 else ""))
        if te:
            bits.append(f"expect it to stray about {te['te']:.1f} points a year from the benchmark")
        if now:
            bits.append(f"since {now['from']} it is {'ahead' if now['gap'] > 0 else 'behind'} by {abs(now['gap']):.2f} points if nothing was traded")
        z = fund_size(con, key) if key.startswith("s-") and not u.get("typed") else {"on": T.day(B.month_end(con, u["month"])), "src": "typed by you" if u.get("typed") else "portfolio files"}
        out = {"found": True, "held": True, "key": key, "name": u["name"], "house": u["house"], "category": CAT(u["bench"]["category"]), "size": u["size"], "size_on": z["on"], "size_src": z["src"], "cash": u["cash"], "month": T.month(u["month"]), "typed": u.get("typed") and T.day(u["typed"]), "bench": u["bench"]["name"], "kind": u["bench"]["kind"], "note": u["bench"]["note"],
               "who": who(con, u["ks"]), "funds": [{"key": k, "name": B.base(con)["schemes"][k]["name"], "size": round(size_of(B.base(con)["schemes"][k]))} for k in u["ks"]] if len(u["ks"]) > 1 else [],
               "head": ". ".join(x[0].upper() + x[1:] for x in bits) + "." if bits else "", "active": r1(act), "n": sum(x > 0 for x in w.values()), "bn": len(b), "top10": r1(top10), "biggest": {"symbol": f[big]["symbol"], "w": r1(sh[big])}, "eday": eday,
               "te": te and {k: te[k] for k in ("te", "beta", "vol", "bvol", "covered")}, "now": now and {k: v for k, v in now.items() if k[0] != "_"}, "record": rec and {k: rec[k] for k in ("months", "from", "to", "te", "ir", "beta", "fall", "beat", "pa", "bpa", "line")} | {"near": near[:2]}, "standing": st0,
               "rows": rows, "over": len(over), "under": len(under), "zero": len(zero), "zerow": r1(sum(r["b"] for r in zero)), "sectors": sect, "size_w": sw["size"], "size_b": sb and sb["size"], "style": val["legs"], "value": val["value"],
               "slow": slow[:12], "risky": sorted((r for r in rows if r["part"]), key=lambda r: -r["part"])[:10], "rules": rules(con, u, f), "mandate": __import__("mandate").panel(con, u, f),
               "notes": ["Filed weight is the share of the whole fund, as the fund house's own file prints it for the end of that month. Estimated today is the same weight after the price moves since then, if nothing was traded." + (f" The rest of the fund, {u['cash']}%, is not in listed shares." if u["cash"] else ""),
                         "Straying from the benchmark (tracking error) uses the last year of daily prices and today's gaps. It is an estimate of size, not of direction.",
                         "Days to sell assumes one fund can trade a fifth of a normal day's delivery without moving the price. That share is our judgement.", B.cover(con)]}
        if u.get("typed"):
            out["notes"] = ["This is the list you typed, not the published portfolio." + (f" {u['lost']} of its companies are not in our files and count as cash." if u["lost"] else "")] + out["notes"]
        T.assert_plain(out, skip=SKIP)
        return out
    return build() if key == "me" or picks else mem(("pm_fund", key), build)


def who(con, ks):
    """Current managers of these schemes, with dates."""
    seen = {}
    for k in ks:
        for p in tables(con)["who"].get(k, []):
            o = seen.setdefault(p["key"], {"key": p["key"], "name": p["name"], "since": p["since"], "loose": p["loose"], "sole": p["sole"]})      # loose: the house does not print the start, and this is only the first month our files name them
            if p["since"] and (not o["since"] or p["since"] < o["since"]):
                o["since"], o["loose"] = p["since"], p["loose"]
    return [{**p, "since": when(p["since"])} for p in seen.values()]


def when(s):
    return None if not s else T.month(s[:7]) if len(s) >= 7 else s[:4]


def rules(con, u, f):
    """The limits a scheme has to live inside, with how much room is left (mandate.py). Room, never advice."""
    import mandate
    return mandate.checks(con, u, f)


def changed(con, u, picks):
    """The fund with some weights set by hand, in percent of the whole fund. Money that is freed or needed goes to or comes from cash, and cash below zero is shown as it is."""
    f = B.facts(con)
    if isinstance(picks, T.Whole):                                             # the full list as its manager typed it, in percent of the whole fund
        w = {i: x for i, x in picks.items() if i in f and x > 0}
        size = picks.crore or u["size"] or 0
        return {**u, "w": B.norm100(w), "cash": r1(100 - sum(w.values())), "nav": sum(w.values()) / 100, "file": None, "size": size or None, "val": {i: x * size / 100 for i, x in w.items()} if size else {}, "typed": picks.on, "lost": len(picks) - len(w)} if w else None
    share_, each = 1 - (u["cash"] or 0) / 100, sum(u["val"].values()) / 100
    w = {**u["w"], **{i: float(x) / share_ for i, x in picks.items() if i in f}}
    w = {i: x for i, x in w.items() if x > 0}
    return {**u, "file": {i: x for i, x in (u.get("file") or {}).items() if i not in picks} | {i: float(x) for i, x in picks.items() if i in f}, "nav": share_ * sum(w.values()) / 100, "w": B.norm100(w), "cash": r1(100 - share_ * sum(w.values())), "val": {i: x * each for i, x in w.items()}, "tried": {i: x for i, x in picks.items() if i in f}, "name": f"{u['name']} with your changes"}


def bench_px(con, u):
    """Daily level of this fund's benchmark since 2019: the published index where its level is on file, today's members before that. (series, how it was made)"""
    import pandas as pd
    legs = defaultdict(float)
    for k in u["ks"]:
        L = (tables(con)["bench"].get(k) or {}).get("legs") or [("NIFTY 500", 1.0)]
        t = sum(x for _, x in L)
        for ix, x in L:
            legs[ix] += x / t * (size_of(B.base(con)["schemes"][k]) or 1)
    tot = sum(legs.values()) or 1
    def one(ix):
        def build():
            n = LEVEL.get(ix, ix)
            r = con.execute("SELECT date, close FROM index_daily WHERE index_name = (SELECT index_name FROM index_daily WHERE lower(index_name) = lower(?) LIMIT 1) AND date >= '2019-01-01' ORDER BY date", (n,)).fetchall()
            return pd.Series(dict(r), dtype=float).pct_change(fill_method=None).iloc[1:]
        return mem(("ixday", ix), build)
    parts = {ix: one(ix) for ix in legs}
    if not parts or any(len(p) < 250 for p in parts.values()):
        return None, "The Nifty 500 stands in, because the benchmark's own daily level is not on our files."
    ret = sum(p * legs[ix] / tot for ix, p in parts.items()).dropna()
    note = "The benchmark's own published level."
    if ret.index[0] > "2019-06-30" and len(u["b"]) <= 160:
        def old():
            import desk
            px = desk.prices(con, [i for i, x in u["b"].items() if x > .2])
            r = px.drop(columns="NIFTY500").pct_change(fill_method=None).iloc[1:]
            w = pd.Series({i: u["b"][i] for i in r.columns})
            has = r.notna().mul(w, axis=1).sum(axis=1)
            return (r.fillna(0).mul(w, axis=1).sum(axis=1) / has.where(has >= .5 * w.sum())).dropna()
        early = mem(("ixold", tuple(sorted(legs))), old)
        early = early[early.index < ret.index[0]]
        note = f"The benchmark's own published level since {T.day(ret.index[0])}; before that, today's members at today's weights."
        ret = pd.concat([early, ret])
    return (1 + ret).cumprod() * 100, note


def owned(con, house):
    """Percent of each company held by all of one house's schemes together, newest month: value held / market value at that month end."""
    def build():
        b, tot = B.base(con)["schemes"], defaultdict(float)
        for k, s in b.items():
            if s["house"] == house and s["live"]:
                for i, (_, v, _) in B.pos_of(con, k, s["last"]).items():
                    tot[i] += v
        cap = mem("mcap", lambda: dict(con.execute("SELECT isin, mcap_cr FROM valuation_snapshot WHERE mcap_cr > 0")))
        return {i: 100 * v / cap[i] for i, v in tot.items() if i in cap}
    return mem(("owned", house), build)


# ---------- hits and misses ----------
VERDICT = {"caught": "Caught it", "drag": "Held a laggard", "missed": "Missed it", "dodged": "Dodged it"}
AFTER = (1, 3, 6)


def grid(con, key, picks=None):
    """month -> (held shares %, benchmark shares %, was the file missing) for every month from the first file to the last."""
    b = B.base(con)["schemes"]
    ks = members(con, key)
    if not ks:
        return {}
    ps = sorted({p for k in ks for p in b[k]["months"]})
    out, p = {}, ps[0]
    while p <= ps[-1]:
        val, bw = defaultdict(float), defaultdict(float)
        gap = False
        for k in ks:
            q = p if p in b[k]["months"] else back(p) if back(p) in b[k]["months"] else None      # a missing month uses the file before it
            if not q:
                continue
            gap |= q != p
            pos = B.pos_of(con, k, q)
            tot = sum(v for _, v, _ in pos.values())
            for i, (_, v, _) in pos.items():
                val[i] += v
            for i, w in bench_w(con, k, p).items():
                bw[i] += w * tot
        if val:
            out[p] = (B.norm100(val), B.norm100(bw), gap)
        p = back(p, -1)
    return out


def ship(con, key):
    """Where it stood against the benchmark each month, what the share then did, and what that was worth.
    A share's part of a month = (held % - benchmark %) x (its return - benchmark return); the parts add up to the month's gap exactly."""
    B.fresh(con)
    if key == "me" or not members(con, key):
        return {"found": False}

    def build():
        f, lst, g = B.facts(con), S.lists(con), grid(con, key)
        name = unit(con, key)
        line, per, hist, tot, sec = [], {}, defaultdict(dict), 0.0, defaultdict(lambda: [0.0, 0.0, 0])
        k1 = k2 = 1.0
        for p, (w, b, gap) in g.items():
            for i in set(w) | set(b):
                hist[i][p] = w.get(i, 0) - b.get(i, 0)
            r = rets(con, p)
            if not r or back(p, -1) > max(g) and back(p, -1) > max(m for m in (d[:7] for d in B.closes(con)[next(iter(B.closes(con)))])):
                continue
            w1, b1 = ({i: x for i, x in v.items() if i in r} for v in (w, b))
            if sum(w1.values()) < 60 or sum(b1.values()) < 60 or back(p, -1) >= T.now().date().isoformat()[:7]:
                continue
            miss = 100 - sum(w1.values())
            w1, b1 = B.norm100(w1), B.norm100(b1)
            rw, rb = (sum(x * r[i] for i, x in v.items()) for v in (w1, b1))
            s = 0
            for i in set(w1) | set(b1):
                a = w1.get(i, 0) - b1.get(i, 0)
                c = a * (r[i] - rb / 100)
                s += c
                e = per.setdefault(i, {"add": 0.0, "over": [], "rel": 1.0, "idx": 1.0, "n": 0})
                e["add"] += c; e["over"].append(a); e["rel"] *= 1 + r[i]; e["idx"] *= 1 + rb / 100; e["n"] += 1
                z = sec[f[i]["sector"] if i in f else "Not classified"]
                z[0] += c; z[1] += a
            assert abs(s - (rw - rb)) < 1e-6, "the parts must add up to the gap"
            tot += s; k1 *= 1 + rw / 100; k2 *= 1 + rb / 100
            line.append({"month": T.month(back(p, -1)), "key": back(p, -1), "gap": r2(s), "sum": r2(tot), "fund": r1(100 * k1 - 100), "bench": r1(100 * k2 - 100), "old": gap, "miss": round(miss)})
        if not line:
            return {"found": True, "empty": "There are not yet two month-end files with prices to compare."}
        n = len(line)
        rows = []
        for i, e in per.items():
            a = sum(e["over"]) / e["n"]
            if abs(a) < .03 and abs(e["add"]) < .03:
                continue
            rel = 100 * (e["rel"] / e["idx"] - 1)
            k = ("caught" if e["add"] > 0 else "drag") if a > 0 else ("missed" if e["add"] < 0 else "dodged")
            rows.append(share(con, i, f, lst, {"kind": k, "verdict": VERDICT[k], "avg": r2(a), "now": r2(hist[i].get(max(g), 0)), "add": r2(e["add"]), "rel": r1(rel), "ret": r1(100 * (e["rel"] - 1)), "months": e["n"],
                        "path": [r2(hist[i].get(p, 0)) for p in g]}))
        rows.sort(key=lambda r: -abs(r["add"]))
        tl = trades(con, key, f, lst)
        box = {k: {"n": sum(r["kind"] == k for r in rows), "add": r2(sum(r["add"] for r in rows if r["kind"] == k)), "name": v} for k, v in VERDICT.items()}
        win = sum(x["gap"] > 0 for x in line)
        best, worst = max(line, key=lambda x: x["gap"]), min(line, key=lambda x: x["gap"])
        hs = [{"name": s, "add": r2(v[0]), "avg": r1(v[1] / n)} for s, v in sorted(sec.items(), key=lambda kv: -kv[1][0])]
        gs = {p: (B.shape(con, w)["sectors"], B.shape(con, b)["sectors"] if b else {}) for p, (w, b, _) in g.items()}
        top = sorted({s for a, c in gs.values() for s in set(a) | set(c)}, key=lambda s: -max(abs(a.get(s, 0) - c.get(s, 0)) for a, c in gs.values()))[:12]
        out = {"found": True, "name": name["name"], "house": name["house"], "bench": name["bench"]["name"], "kind": name["bench"]["kind"], "note": name["bench"]["note"], "from": line[0]["month"], "to": line[-1]["month"], "n": n, "total": r2(tot), "win": win,
               "head": f"{'Ahead of' if tot > 0 else 'Behind'} its benchmark by {abs(tot):.1f} points over {n} months, from the shares it held. It won {win} of {n} months. Best {best['month']} ({pts(best['gap'])}), worst {worst['month']} ({pts(worst['gap'])}).",
               "line": line, "box": box, "rows": rows[:140], "more": max(0, len(rows) - 140), "sectors": [s for s in hs if abs(s["add"]) >= .02], "months": [T.month(p) for p in g], "grid": [{"name": s, "path": [r1(gs[p][0].get(s, 0) - gs[p][1].get(s, 0)) for p in g]} for s in top], **tl,
               "notes": ["Points are percentage points of the money in shares, added month by month, before trading costs. The fund's published return also carries its costs, cash and trades inside the month, so the two will not match exactly.",
                         "A portfolio is known only at each month end. A share bought and sold inside a month never shows, and a trade is dated to the month, not the day.",
                         "A month with no file (January and September 2026 for most houses) uses the file before it; those months are marked.", "Missed it and Dodged it only count shares that are in the benchmark."]}
        T.assert_plain(out, skip=SKIP + ("kind",))
        return out
    return mem(("pm_ship", key), build)


def trades(con, key, f, lst):
    """Every sizeable buy and sell, what the share had done before and what it did after, both against the fund's benchmark."""
    b, rows = B.base(con)["schemes"], []
    last = max(back(d[:7]) for d in next(iter(B.closes(con).values()))) if B.closes(con) else None
    now = T.now().date().isoformat()[:7]

    def rel(i, k, p0, n):                                                       # share minus benchmark over n months from the end of p0
        x = y = 1.0
        for j in range(n):
            q = back(p0, -j)
            if back(q, -1) >= now:
                return None
            r = rets(con, q)
            if i not in r:
                return None
            bw = {m: v for m, v in bench_w(con, k, q).items() if m in r}
            t = sum(bw.values())
            if t < 50:
                return None
            x *= 1 + r[i]
            y *= 1 + mem(("bret", k, q), lambda: sum(v * r[m] for m, v in bw.items()) / t)
        return 100 * (x / y - 1)
    for k in members(con, key):
        s = b[k]
        for p in sorted(s["months"])[1:]:
            size = sum(v for _, v, _ in B.pos_of(con, k, p).values())
            for i, (what, ch, cr) in (B.moves(con, k, p) or {}).items():
                if what == "Held" or not size or abs(cr) / size < .004:
                    continue
                buy = what in ("New", "Added")
                pre = rel(i, k, back(p, 4), 3)
                aft = {n: rel(i, k, p, n) for n in AFTER}
                x = next((aft[n] for n in (6, 3, 1) if aft[n] is not None), None)
                h = next((n for n in (6, 3, 1) if aft[n] is not None), None)
                v = None if x is None or h < 3 else ("Right" if (x > 0) == buy else "Wrong") if abs(x) >= 2 else "No difference"
                word = {(True, "Right"): "Good timing", (True, "Wrong"): "Bought late" if (pre or 0) > 8 else "Bought a laggard", (False, "Right"): "Got out in time", (False, "Wrong"): "Sold too early"}.get((buy, v), v)
                rows.append(share(con, i, f, lst, {"month": T.month(p), "mkey": p, "what": what, "cr": round(cr), "size": r2(100 * abs(cr) / size), "buy": buy, "before": r1(pre), "a1": r1(aft[1]), "a3": r1(aft[3]), "a6": r1(aft[6]), "word": word, "scheme": s["name"]}))
    rows.sort(key=lambda r: (r["mkey"], r["size"]), reverse=True)
    def sm(buy):
        v = [r for r in rows if r["buy"] == buy and r["a3"] is not None]
        ok = sum((r["a3"] > 0) == buy for r in v)
        return {"n": len(v), "ok": ok, "mid": r1(st.median(r["a3"] for r in v)) if v else None}
    return {"trades": rows[:160], "alltrades": len(rows), "buys": sm(True), "sells": sm(False)}


def _selftest(con=None):
    assert person("Mr. Sachin Trivedi") == person("SACHIN DINESH TRIVEDI") == "sachin-trivedi" and person("") == ""
    assert CAT("Equity Scheme - Large Cap Fund") == "Large Cap Fund" and CAT(None) is None
    if con:
        L = desk_list(con)
        k = L["first"]["key"]
        x = fund(con, k)
        assert x["found"] and abs(sum(r["w"] for r in x["rows"]) + (x["cash"] or 0) - 100) < 1.5 and abs(sum(r["b"] for r in x["rows"]) - 100) < 4
        for z in [z for z in L["schemes"] if z["held"]][::7]:                   # one figure on every page: the size in the switcher is the size on the fund page, and filed weights and the rest of the fund make a whole
            u, n = unit(con, z["key"]), fund_size(con, z["key"])
            assert u["size"] == n["cr"] == z["size"] and z["size_on"] and z["size_src"], (z["name"], u["size"], n)
            w, (e, on) = filed(u), today_(con, u)
            assert abs(sum(w.values()) + (u["cash"] or 0) - 100) < 1.2, (z["name"], sum(w.values()), u["cash"])
            assert e is None or on and abs(sum(e.values()) - sum(w.values())) < 6, (z["name"], sum(e.values()), sum(w.values()))
        i = max((r for r in x["rows"] if r["isin"]), key=lambda r: r["w"])       # typing the weight a share already has changes nothing
        same = fund(con, k, {i["isin"]: i["w"]})
        assert abs(same["cash"] - x["cash"]) < .11 and abs(next(r["w"] for r in same["rows"] if r["isin"] == i["isin"]) - i["w"]) < .011
        s = ship(con, k)
        assert s["found"] and (s.get("empty") or abs(s["line"][-1]["sum"] - s["total"]) < .02)
        return k, x, s
