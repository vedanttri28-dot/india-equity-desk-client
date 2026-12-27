"""Who is in the same boat: fund managers, fund houses, schemes and the reader's own portfolio compared by what they hold, how it behaved and what they do next.

Built on fund_position / fund_scheme_month / fund_nav (scripts/fund_positions.py). Holdings and share counts are as parsed by the source dashboard;
value / share count matches our own closes. NAVs are AMFI's. Descriptive only: no test, no call, read by nothing else. Similarity weights are a judgement.
"""
import gc
import math
import os
import pickle
import re
import sqlite3
import statistics as st
import sys
import threading
import time
import traceback
from collections import Counter
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import desk as D                                                               # noqa: E402
import explore as E                                                            # noqa: E402
import smart as S                                                              # noqa: E402
import today as T                                                              # noqa: E402
import fund_positions as FP                                                    # noqa: E402
import ohlc                                                                    # noqa: E402

KEY = re.compile(r"[smhl]-[a-z0-9-]{2,140}|me")
SKIP = D.SKIP + ("key", "name", "house", "who", "a", "b", "scheme", "label", "manager")
WEIGHT = {"stocks": 45, "sectors": 20, "returns": 15, "size": 10, "trading": 5, "risk": 5}          # judgement, not fitted
PART = {"stocks": "Same shares", "sectors": "Same sectors", "returns": "Moves together", "size": "Same company size", "trading": "Same ease of trading", "risk": "Same volatility"}
SIZE = ("Large", "Mid", "Small")
FLOOR = 35                                                                    # Rs crore a day, the policy's liquidity floor
STILL = 0.005                                                                 # a share count that moved less than 0.5% did not move
WINDOW, NEED = 36, 12


def ready(con):
    return bool(T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'fund_position'") and T.one(con, "SELECT 1 FROM fund_position LIMIT 1"))


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def back(p, n=1):
    y, m = map(int, p.split("-"))
    t = y * 12 + m - 1 - n
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


# Own store: about 3,000 small results per data load, too many for the shared page cache. When a table behind it changes, warm() builds a second
# store and swaps it in, so readers never wait; the finished store is also kept on disk for the next start.
STORE = {"now": {}, "stamp": None, "lock": threading.RLock()}
BUILD = threading.local()                                  # set only in the thread that is building the next store
FILE = E.ROOT / "data/cache/boat.pkl"
RAW = {"hist"}                                             # plain copies of the portfolio files, one fund each: never kept on disk


EXTRA = []                                                 # slow figures of the pages built on top of this one, worked out in the same quiet run
CODE = [Path(__file__).with_name(n + ".py") for n in ("boat", "pm", "tech", "factors", "trade", "openings", "company", "mine", "hedge", "mandate", "desk", "model", "front", "notes", "ideas", "drivers", "investors", "charts", "why", "rivals", "reading")] + [Path(__file__).resolve().parents[1] / "config" / n for n in ("research_notes.json", "drivers.json")]


def stamp(con):
    ixo = con.execute("SELECT max(announced_at) FROM index_weight_official").fetchone()[0] if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'index_weight_official'").fetchone() else None
    return (ixo, (old("SELECT at FROM made")[:1] or [(None,)])[0][0], max(p.stat().st_mtime_ns for p in CODE if p.exists()), T.now().date().isoformat(), *con.execute("SELECT (SELECT max(id) FROM fund_position), (SELECT count(*) FROM fund_nav), (SELECT max(rowid) FROM price_daily), (SELECT max(id) FROM fund_manager_holding), (SELECT max(rowid) FROM valuation_snapshot), (SELECT max(date) FROM index_daily), (SELECT max(rowid) FROM event_reaction), (SELECT max(rowid) FROM company_financials), (SELECT max(computed_at) FROM selective_long_screen), (SELECT count(*) FROM exploratory_log)").fetchone(), *(old("SELECT at FROM made") or [(None,)])[0])


def fresh(con):
    """First use without the server's warm-up (tests, commands): remember what the store is built from."""
    if STORE["stamp"] is None:
        STORE["stamp"] = stamp(con)


def mem(key, fn):
    m, lock = getattr(BUILD, "at", None) or (STORE["now"], STORE["lock"])
    if key not in m:
        with lock:
            if key not in m:
                m[key] = fn()
    return m[key]


def nice(s):
    """ADITYA BIRLA SUN LIFE FRONTLINE EQUITY FUND -> title case; mixed case is left alone."""
    s = re.sub(r"\s*\(.*?\)\s*$", "", s.strip())
    return " ".join(w if w in ("ESG", "PSU", "MNC", "ELSS", "SBI", "UTI", "HDFC", "ICICI", "DSP", "LIC", "MF", "NPS", "BNP", "HSBC", "PGIM", "ITI", "NJ", "IT") else w.capitalize() for w in s.split()) if s.isupper() else s


# ---------- the months before April 2025 (scripts/fund_history.py) ----------
HIST = E.ROOT / "data/fund_history.db"
FEED = "2025-04"                                           # the monthly feed starts here; `months` holds the feed, `past` what was read from the houses' older files


def old(sql, *a):
    """Rows from the older files. Nothing when that database is not here."""
    if not HIST.exists():
        return []
    c = sqlite3.connect(f"file:{HIST.as_posix()}?mode=ro", uri=True)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def every_month(s):
    return {**s["past"], **s["months"]}


# ---------- shared tables, rebuilt only when the data changes ----------
def base(con):
    """Schemes, managers and houses with their month files. Built once: about two seconds."""
    def build():
        now = T.now().isoformat(timespec="seconds")
        mgr = {}
        for h, f, m, p in con.execute("SELECT house, fund, managers, max(period) FROM fund_manager_holding NOT INDEXED WHERE superseded_by IS NULL AND managers != '' AND announced_at <= ? GROUP BY house, fund", (now,)):
            mgr[h, f.lower()] = m
        sch, now_ = {}, dict(old("SELECT was, now FROM alias"))                    # a fund that was renamed is one fund
        for r in T.rows(con, """SELECT house, house_name, scheme, fund, period, as_of, classification AS kind, aum_cr, value_cr, listed_pct, lines, managers, benchmark
                                FROM fund_scheme_month WHERE announced_at <= ? ORDER BY period""", now):
            k = f"s-{r['house']}-{FP.norm(r['scheme'])}"
            k = now_.get(k, k)
            s = sch.setdefault(k, {"key": k, "house": r["house"], "months": {}, "past": {}})
            s.update(house_name=r["house_name"], scheme=r["scheme"], name=nice(r["scheme"]), fund=r["fund"], kind=r["kind"], team=T.person(r["managers"] or mgr.get((r["house"], r["fund"].lower())) or s.get("team")))
            s["months"][r["period"]] = {"scheme": r["scheme"], "value": r["value_cr"], "aum": r["aum_cr"] or (100 * r["value_cr"] / r["listed_pct"] if r["listed_pct"] else None), "listed": r["listed_pct"], "lines": r["lines"], "as_of": r["as_of"]}
        for i, k, n, p, d, v, a, w, m in old("SELECT id, key, scheme, period, as_of, value_cr, aum_cr, listed_pct, lines FROM scheme_month WHERE announced_at <= ? ORDER BY period", now):
            if k in sch:
                sch[k]["past"][p] = {"scheme": n, "value": v, "aum": a, "listed": w, "lines": m, "as_of": d, "id": i}
        newest = max(p for s in sch.values() for p in s["months"])
        for s in sch.values():
            s["last"] = max(s["months"])
            s["live"] = s["last"] >= back(newest, 1) and s["months"][s["last"]]["listed"] >= 1
            s["passive"] = bool(re.search(r"\bindex\b|equal weight|\betf\b|nifty|sensex|arbitrage", s["scheme"], re.I))
        ent = {}
        for k, s in sch.items():
            if not s["live"]:
                continue
            ent[k] = {"key": k, "type": "Scheme", "name": s["name"], "house": s["house_name"], "members": [k], "kind": s["kind"]}
            h = f"h-{s['house']}"
            ent.setdefault(h, {"key": h, "type": "Fund house", "name": s["house_name"], "house": s["house_name"], "members": [], "kind": "Equity"})
            if s["kind"] == "Equity":
                ent[h]["members"].append(k)
            if s["team"] and s["kind"] == "Equity":
                m = f"m-{s['house']}-{slug(s['team'])}"[:140]
                ent.setdefault(m, {"key": m, "type": "Manager", "name": s["team"], "house": s["house_name"], "members": [], "kind": "Equity"})["members"].append(k)
        return {"schemes": sch, "ent": {k: e for k, e in ent.items() if e["members"]}, "newest": newest}
    return mem("boat_base", build)


def positions(con, period):
    """scheme key -> {isin: (weight, value cr, shares)} for one month."""
    def build():
        out, b = {}, base(con)
        if period < FEED:
            key = {s["past"][period]["id"]: k for k, s in b["schemes"].items() if period in s["past"]}
            for m, i, w, v, q in old("SELECT x.sm, s.isin, x.weight_pct, x.value_cr, x.quantity FROM scheme_month m JOIN position x ON x.sm = m.id JOIN share s ON s.id = x.share WHERE m.period = ?", period):
                if m in key:
                    out.setdefault(key[m], {})[i] = (w or 0, v or 0, q or 0)
            return out
        key = {(s["house"], m["scheme"], p): k for k, s in b["schemes"].items() for p, m in s["months"].items() if p == period}
        for h, s, i, w, v, q in con.execute("SELECT house, scheme, isin, weight_pct, value_cr, quantity FROM fund_position WHERE period = ? AND superseded_by IS NULL", (period,)):
            k = key.get((h, s, period))
            if k:
                out.setdefault(k, {})[i] = (w or 0, v or 0, q or 0)
        return out
    return mem(("pos", period), build)


def cap_ranks(con):
    """isin -> place in AMFI's newest list, under the code our tables use (a split changes a share's code)."""
    ids = {k: i for q in ("SELECT DISTINCT isin FROM fund_position", "SELECT isin FROM entity") for i, in con.execute(q) for k in ((i, i[:9]) if i[7:9] == "01" else (i,))}
    return {ohlc.one_share(i, ids) or i: r for i, r in con.execute("SELECT isin, rank FROM amfi_cap_rank WHERE as_of = (SELECT max(as_of) FROM amfi_cap_rank) ORDER BY rank DESC")}


def facts(con):
    """isin -> label, sector, size bucket, average daily delivery. Shares outside the Nifty 500 take the sector most of their file's industry label has."""
    def build():
        nm, sec, dl = T.names(con), D.sectors(con), D.delivery(con)
        cap = {i: SIZE[0] if r <= 100 else SIZE[1] if r <= 250 else SIZE[2] for i, r in cap_ranks(con).items()}
        ind, names, vote = {}, {}, {}
        for i, n, x in con.execute("SELECT isin, name, industry FROM fund_position WHERE period >= ? AND superseded_by IS NULL GROUP BY isin, name, industry", (back(base(con)["newest"], 3),)):
            names.setdefault(i, n or i)
            if x:
                ind.setdefault(i, x)
                if i in sec:
                    vote.setdefault(x, {}).setdefault(sec[i], set()).add(i)
        best = {x: max(v, key=lambda s: len(v[s])) for x, v in vote.items()}
        out = {}
        for i in set(names) | set(nm):
            n = re.sub(r"^\s*(EQ|EQUITY)\s*-\s*", "", names.get(i, i), flags=re.I)
            n = re.sub(r"\b(ltd|limited)\b\.?.*$", "", n, flags=re.I).strip(" .-*^#$@") or n
            out[i] = {"symbol": nm[i]["symbol"] if i in nm else nice(n)[:28], "name": nm[i]["name"] if i in nm else nice(n), "sector": sec.get(i) or best.get(ind.get(i)) or "Not classified", "size": cap.get(i, SIZE[2]), "delivery": dl.get(i, (None,))[0], "ours": i in nm}
        return out
    return mem("boat_facts", build)


def pos_of(con, k, p):
    """One scheme, one month. The scheme's whole history is read at once, so a long timeline does not load every other fund."""
    m = (getattr(BUILD, "at", None) or (STORE["now"],))[0]
    if ("pos", p) in m:
        return m["pos", p].get(k, {})

    def build():
        s, out = base(con)["schemes"][k], {}
        for q, m in s["months"].items():
            out[q] = {i: (w or 0, v or 0, n or 0) for i, w, v, n in con.execute("SELECT isin, weight_pct, value_cr, quantity FROM fund_position WHERE house = ? AND scheme = ? AND period = ? AND superseded_by IS NULL", (s["house"], m["scheme"], q))}
        ids = {m["id"]: q for q, m in s["past"].items()}
        if ids:
            for q in ids.values():
                out[q] = {}
            for m, i, w, v, n in old(f"SELECT x.sm, s.isin, x.weight_pct, x.value_cr, x.quantity FROM position x JOIN share s ON s.id = x.share WHERE x.sm IN ({','.join('?' * len(ids))})", *ids):
                out[ids[m]][i] = (w or 0, v or 0, n or 0)
        return out
    return mem(("hist", k), build).get(p, {})


def split_factor(con, p0, p1):
    """isin -> how many shares one share became between two month ends (split or bonus), read from the files themselves:
    price in the file fell while our adjusted price did not; outside our price list, price fell and holders' share counts rose by the same factor."""
    def implied():
        px = {}
        for i, p, v in con.execute("SELECT isin, period, value_cr * 1e7 / quantity FROM fund_position WHERE quantity > 0 AND value_cr > 0 AND superseded_by IS NULL"):
            px.setdefault((i, p), []).append(v)
        out = {}
        for (i, p), v in px.items():
            out.setdefault(p, {})[i] = st.median(v)
        for p, i, v in old("SELECT p.period, s.isin, p.px FROM price p JOIN share s ON s.id = p.share"):
            out.setdefault(p, {})[i] = v
        return out

    def held(p, i):
        """How many shares each scheme held in month p."""
        if p < FEED:
            return {k: v[i][2] for k, v in positions(con, p).items() if v.get(i, (0, 0, 0))[2]}
        key = {(s["house"], m["scheme"]): k for k, s in base(con)["schemes"].items() for m in s["months"].values()}
        return {key.get((h, s), (h, s)): q for h, s, q in con.execute("SELECT house, scheme, quantity FROM fund_position WHERE period = ? AND isin = ? AND quantity > 0 AND superseded_by IS NULL", (p, i))}

    def build():
        raw, a = mem("implied", implied), closes(con)
        x0, x1, d0, d1, out = raw.get(p0, {}), raw.get(p1, {}), month_end(con, p0), month_end(con, p1), {}
        new = ohlc.resplits(d0, d1) if d0 and d1 else {}
        for i, v in x1.items():
            if i not in x0:
                continue
            r, c0, c1 = v / x0[i], a.get(i, {}).get(d0), a.get(i, {}).get(d1)
            f = r / (c1 / c0) if c0 and c1 else None
            if f is not None:
                if f < 0.8 or f > 1.25:
                    out[i] = 1 / f
            elif i in new:                                                     # outside our price list: NSE's own list of splits and bonuses
                out[i] = new[i][0]
            elif r < 0.7:
                q0, q1 = held(p0, i), held(p1, i)
                g = [q1[k] / q0[k] for k in q0 if k in q1]
                if g and abs(st.median(g) * r - 1) < 0.35 and st.median(g) > 1.4:
                    out[i] = st.median(g)
        return out
    return mem(("split", p0, p1), build)


def month_end(con, p):
    return mem("month_ends", lambda: dict(con.execute("SELECT substr(date, 1, 7), max(date) FROM index_daily WHERE index_name = 'Nifty 500' GROUP BY 1"))).get(p)


def closes(con):
    """isin -> {month-end date: adjusted close}, demerger days neutralised, today's Nifty 500 names."""
    def build():
        import pandas as pd
        from factor_returns import without_demergers
        px = pd.read_sql("SELECT entity, date, adj_close FROM price_daily WHERE +kind = 'stock' AND adj_close > 0 AND date >= '2020-12-01'", con)
        gone = pd.read_sql("SELECT entity, date, adj_close FROM price_daily_former WHERE adj_close > 0 AND date BETWEEN '2020-12-01' AND '2025-04-30'", con)      # shares that were in the Nifty 500 then
        px = pd.concat([px, gone[~gone.entity.isin(px.entity.unique())]]).pivot(index="date", columns="entity", values="adj_close")
        px = without_demergers(con, px).ffill(limit=5)
        ends = [month_end(con, p) for p in sorted({d[:7] for d in px.index})]
        px = px.loc[[d for d in ends if d in px.index]]
        return {c: {d: float(v) for d, v in px[c].items() if v == v} for c in px.columns}
    return mem("boat_closes", build)


def returns(con, p):
    """isin -> return from the end of month p to the end of the next month."""
    a, d0, d1 = closes(con), month_end(con, p), month_end(con, back(p, -1))
    return {i: v[d1] / v[d0] - 1 for i, v in a.items() if d0 in v and d1 in v} if d0 and d1 else {}


def index_list(con, p, ix="NIFTY 500"):
    """Weights inside an index for month p, else the newest list in the three months before it. isin -> percent, summing to 100."""
    def build():
        q = T.one(con, "SELECT max(period) FROM fund_benchmark_weight WHERE index_name = ? AND period BETWEEN ? AND ?", ix, back(p, 3), p)
        w = dict(con.execute("SELECT isin, weight_pct FROM fund_benchmark_weight WHERE index_name = ? AND period = ? AND isin IS NOT NULL AND weight_pct > 0", (ix, q))) if q else {}
        t = sum(w.values())
        return {i: 100 * v / t for i, v in w.items()} if t > 60 else {}
    return mem(("ixl", ix, p), build)


def market(con):
    """Nifty 500 by month, with the index's own dividend yield added: NAVs include dividends, the price index does not."""
    def build():
        r = con.execute("SELECT date, close, div_yield FROM index_daily WHERE index_name = 'Nifty 500' ORDER BY date").fetchall()
        end = {}
        for d, c, y in r:
            end[d[:7]] = (c, y or 1.2)
        ps = sorted(end)
        return {b: end[b][0] / end[a][0] - 1 + end[a][1] / 1200 for a, b in zip(ps, ps[1:])}
    return mem("boat_market", build)


def navs(con):
    """scheme key -> {month: return} from AMFI month-end NAVs, direct plan, growth option."""
    def build():
        code = {}
        for c, h, s in con.execute("SELECT code, house, scheme FROM fund_nav_scheme"):
            code.setdefault(c, set()).add(f"s-{h}-{FP.norm(s)}")
        v = {}
        for c, d, n in con.execute("SELECT code, nav_date, nav FROM fund_nav ORDER BY code, nav_date"):
            v.setdefault(c, {})[d[:7]] = n
        out = {}
        for c, ks in code.items():
            s = v.get(c, {})
            r = {p: s[p] / s[back(p)] - 1 for p in s if back(p) in s and s[back(p)] > 0}
            for k in ks:
                out[k] = {p: x for p, x in r.items() if abs(x) < 0.6}
        return out
    return mem("boat_navs", build)


# ---------- one thing to compare ----------
def entity(con, key, picks=None):
    """A scheme, manager, house, list or the reader's portfolio in one shape. None when unknown."""
    if key == "me":
        ids = facts(con)
        w = {i: float(x) for i, x in (picks or {}).items() if i in ids and x > 0}
        return {"key": "me", "type": "Portfolio", "name": "My portfolio", "house": "", "members": [], "w": norm100(w), "cash": round(100 - sum(w.values()), 1), "size": None, "month": None} if w else None
    if key.startswith("l-"):
        w = {i: 1.0 for i, k in S.lists(con).items() if k == key[2:]}
        nm = {"watch": "Our watch list", "avoid": "Our avoid list", "paper": "Our paper ideas"}
        return {"key": key, "type": "List", "name": nm[key[2:]], "house": "", "members": [], "w": norm100(w), "cash": None, "size": None, "month": None} if w and key[2:] in nm else None
    b = base(con)
    e = b["ent"].get(key)
    if not e:
        return None
    return mem(("ent", key), lambda: {**e, **book(con, e["members"], None)})


def norm100(w):
    t = sum(w.values())
    return {i: 100 * v / t for i, v in w.items()} if t else {}


def book(con, members, lag):
    """Value-weighted holdings of several schemes. lag None = each scheme's newest month, n = n months before it."""
    b, val, aum, listed, ps = base(con)["schemes"], {}, 0, 0, []
    for k in members:
        p = b[k]["last"] if lag is None else back(b[k]["last"], lag)
        m = b[k]["months"].get(p)
        if not m:
            continue
        ps.append(p)
        aum += m["aum"] or 0
        for i, (w, v, q) in pos_of(con, k, p).items():
            val[i] = val.get(i, 0) + v
            listed += v
    return {"w": norm100(val), "val": val, "size": round(aum) if aum else None, "cash": round(100 - 100 * listed / aum, 1) if aum else None, "month": max(ps) if ps else None, "n": len(ps)}


def monthly(con, e):
    """Monthly returns: NAV for funds (weighted by fund size today), prices x today's fixed weights for a portfolio or list."""
    if e["members"]:
        nv, b = navs(con), base(con)["schemes"]
        out = {}
        for k in e["members"]:
            a = b[k]["months"][b[k]["last"]]["aum"] or 0
            for p, r in nv.get(k, {}).items():
                x = out.setdefault(p, [0, 0])
                x[0] += a * r; x[1] += a
        tot = sum(b[k]["months"][b[k]["last"]]["aum"] or 0 for k in e["members"] if k in nv)
        return {p: s / a for p, (s, a) in out.items() if a > 0.5 * tot}
    c, out = closes(con), {}
    for p in sorted({d[:7] for v in c.values() for d in v})[:-1]:
        r = returns(con, p)
        have = sum(w for i, w in e["w"].items() if i in r)
        if have >= 60:
            out[back(p, -1)] = sum(w * r[i] for i, w in e["w"].items() if i in r) / have
    return {p: r for p, r in out.items() if p < T.now().date().isoformat()[:7]}


def record(con, e, n=WINDOW, m=None):
    """Return, volatility, distance from the index, falls and recovery. For funds: published NAVs, after the fund's own costs, before the investor's tax."""
    r, m = monthly(con, e), m or market(con)                                    # m: another yardstick, month -> return
    ps = [p for p in sorted(r) if p in m]
    if len(ps) < NEED:
        return None
    use = ps[-n:]
    a, b = [r[p] for p in use], [m[p] for p in use]
    x = [i - j for i, j in zip(a, b)]
    grow = lambda v: math.prod(1 + i for i in v)
    te = st.stdev(x) * 12 ** .5
    path, peak, low, at, out_line = 1, 1, 0, None, []
    top_at, back_in = use[0], None
    worst = None
    for p, i in zip(use, a):
        path *= 1 + i
        if path >= peak:
            if worst and worst["back"] is None:
                worst["back"] = p
            peak, top_at = path, p
        elif path / peak - 1 < low:
            low = path / peak - 1
            worst = {"from": top_at, "low": p, "back": None}
    k = 1; q = 1
    out_line.append([back(use[0]), 100.0, 100.0])                                # the start itself, so that the chart's own percentage is the whole period's
    for p, i, j in zip(use, a, b):
        k *= 1 + i; q *= 1 + j
        out_line.append([p, round(100 * k, 1), round(100 * q, 1)])
    yr = min(12, len(a))
    roll = [grow(a[i - 12:i]) > grow(b[i - 12:i]) for i in range(12, len(a) + 1)]
    return {"months": len(use), "from": T.month(use[0]), "to": T.month(use[-1]), "year": round((grow(a[-yr:]) - 1) * 100, 1), "byear": round((grow(b[-yr:]) - 1) * 100, 1), "pa": round((grow(a) ** (12 / len(a)) - 1) * 100, 1), "bpa": round((grow(b) ** (12 / len(b)) - 1) * 100, 1),
            "vol": round(st.stdev(a) * 12 ** .5 * 100, 1), "bvol": round(st.stdev(b) * 12 ** .5 * 100, 1), "te": round(te * 100, 1), "ir": round(st.mean(x) * 12 / te, 2) if te > 0.001 else None, "beta": round(st.covariance(a, b) / st.variance(b), 2),
            "fall": round(low * 100, 1), "fell": f"{T.month(worst['from'])} to {T.month(worst['low'])}" if worst else None, "recovered": (f"Back to its peak by {T.month(worst['back'])}" if worst["back"] else "Not back to its peak yet") if worst else None,
            "beat": sum(i > 0 for i in x), "roll": sum(roll), "rolls": len(roll), "line": out_line, "x": dict(zip(use, x))}


def shape(con, w):
    """Sector, size, trading and concentration split of a 100% book."""
    f = facts(con)
    sec, size = {}, {k: 0 for k in SIZE}
    thin = known = 0
    for i, x in w.items():
        g = f.get(i) or {"sector": "Not classified", "size": SIZE[2], "delivery": None}
        sec[g["sector"]] = sec.get(g["sector"], 0) + x
        size[g["size"]] += x
        thin += x if (g["delivery"] or 0) < FLOOR else 0
    v = sorted(w.values(), reverse=True)
    return {"sectors": sec, "size": size, "thin": thin, "n": len(w), "top5": sum(v[:5]), "top10": sum(v[:10]), "top20": sum(v[:20]), "names": 1e4 / sum(x * x for x in v) if v else 0}


def meet(a, b):
    """Money in the same place: the smaller of the two weights, summed. 0 = nothing shared, 100 = the same book."""
    return sum(min(x, b[i]) for i, x in a.items() if i in b)


def corr(a, b):
    ps = sorted(set(a) & set(b))[-WINDOW:]
    x, y = [a[p] for p in ps], [b[p] for p in ps]
    return (st.correlation(x, y), len(ps)) if len(ps) >= NEED and len(set(x)) > 1 and len(set(y)) > 1 else (None, len(ps))


def alike(con, a, b, sa, sb, ra, rb):
    """Two books -> score out of 100, its parts, and the facts in words."""
    p = {"stocks": meet(a["w"], b["w"]), "sectors": meet(sa["sectors"], sb["sectors"]), "size": meet(sa["size"], sb["size"]), "trading": 100 - abs(sa["thin"] - sb["thin"])}
    rho, n = corr(ra["x"], rb["x"]) if ra and rb else (None, 0)
    if rho is not None:
        p["returns"] = 100 * max(0, rho)
        p["risk"] = 100 * min(ra["vol"], rb["vol"]) / max(ra["vol"], rb["vol"])
    tot = sum(WEIGHT[k] for k in p)
    score = sum(WEIGHT[k] * v for k, v in p.items()) / tot
    both = sorted((i for i in a["w"] if i in b["w"]), key=lambda i: -min(a["w"][i], b["w"][i]))
    f = facts(con)
    why = [f"{len(both)} of {len(a['w'])} holdings are also held here, and {p['stocks']:.0f}% of the money sits in the same shares"]
    top = [f[i]["symbol"] for i in both[:3] if i in f]
    if top:
        why.append(f"Biggest shared positions: {T.joined(top)}")
    s = max(sa["sectors"], key=lambda k: min(sa["sectors"][k], sb["sectors"].get(k, 0)))
    why.append(f"{p['sectors']:.0f}% of the sector mix matches; both lean on {s.lower()} ({sa['sectors'][s]:.0f}% and {sb['sectors'].get(s, 0):.0f}%)")
    if rho is not None:
        why.append(f"Results relative to the Nifty 500 moved {'closely together' if rho >= .6 else 'partly together' if rho >= .3 else 'separately'} ({rho:.2f} over {n} months)")
    else:
        why.append("Not enough shared return history to compare how they move")
    return round(score), {k: round(v) for k, v in p.items()}, why, both


def moves(con, k, p1=None):
    """One scheme between two months, in shares: isin -> (what, change in shares as a fraction, Rs crore bought or sold)."""
    s = base(con)["schemes"][k]
    p1 = p1 or s["last"]
    return mem(("moves", k, p1), lambda: _moves(con, k, s, p1))


def _moves(con, k, s, p1):
    p0 = back(p1)
    if p0 not in s["months"] or p1 not in s["months"]:
        return None
    a, b, f = pos_of(con, k, p0), pos_of(con, k, p1), split_factor(con, p0, p1)
    out = {}
    for i in set(a) | set(b):
        q0, q1 = a.get(i, (0, 0, 0))[2] * f.get(i, 1), b.get(i, (0, 0, 0))[2]
        if not q0 and not q1:
            continue
        px = b[i][1] / q1 if q1 else a[i][1] / q0 if q0 else 0                  # a full exit is priced at the month before
        ch = q1 / q0 - 1 if q0 else None
        what = "New" if not q0 else "Exited" if not q1 else "Added" if ch > STILL else "Trimmed" if ch < -STILL else "Held"
        out[i] = (what, ch, (q1 - q0) * px)
    return out


def counts(con, ks):
    """Shares held by these schemes together and shares traded since the month before, on today's count: isin -> (held, traded). None where a file prints no count or there is no file to compare with."""
    def build(k):
        s = base(con)["schemes"][k]
        p1, p0 = s["last"], back(s["last"])
        b, a = pos_of(con, k, p1), pos_of(con, k, p0) if p0 in s["months"] else None
        f, out = split_factor(con, p0, p1) if a is not None else {}, {}
        for i in set(a or ()) | set(b):
            q1 = b[i][2] or None if i in b else 0
            q0 = None if a is None else (a[i][2] * f.get(i, 1) or None) if i in a else 0
            out[i] = (None if q1 is None else round(q1), None if q0 is None or q1 is None else round(q1 - q0))
        return out
    each = [mem(("counts", k), lambda k=k: build(k)) for k in ks]
    if len(each) == 1:
        return each[0]
    add = lambda v: None if None in v else sum(v)
    return {i: tuple(add([x[i][j] for x in each if i in x]) for j in (0, 1)) for i in set().union(*each)}


def flows(con):
    """Every active equity scheme, newest month against the month before, by share count. isin -> buyers, sellers, new, exits, net Rs crore."""
    def build():
        b = base(con)
        out, used = {}, 0
        for k, s in b["schemes"].items():
            if s["kind"] != "Equity" or s["passive"] or s["last"] != b["newest"]:
                continue
            m = moves(con, k)
            if not m:
                continue
            used += 1
            for i, (what, ch, cr) in m.items():
                r = out.setdefault(i, {"buy": 0, "sell": 0, "new": 0, "gone": 0, "held": 0, "net": 0.0})
                r["net"] += cr
                r["buy"] += what in ("New", "Added"); r["sell"] += what in ("Exited", "Trimmed"); r["new"] += what == "New"; r["gone"] += what == "Exited"; r["held"] += what != "Exited"
        eq = [k for k, s in b["schemes"].items() if s["kind"] == "Equity" and not s["passive"] and s["live"]]
        own, val = {}, {}
        for k in eq:
            for i, (w, v, q) in positions(con, b["schemes"][k]["last"]).get(k, {}).items():
                own[i] = own.get(i, 0) + 1
                val[i] = val.get(i, 0) + v
        return {"month": b["newest"], "used": used, "schemes": len(eq), "rows": out, "own": own, "val": val}
    return mem("boat_flows", build)


def tag(lst, i):
    """Our list a share is on. Names below the list limits are left out: they would label half the market."""
    k = lst.get(i) or ""
    return "" if k.startswith("capped") else S.KIND.get(k, "")


def crowding(con, w):
    """How full the boat is: the average share of active equity schemes holding what this book holds."""
    fl = flows(con)
    return round(sum(x * 100 * fl["own"].get(i, 0) / fl["schemes"] for i, x in w.items()) / 100) if w else None


# ---------- pages ----------
def directory(con):
    """Everything that can be picked, for the search boxes."""
    fresh(con)
    def build():
        out = [{"key": e["key"], "type": e["type"], "name": e["name"], "house": e["house"], "n": len(e["members"])} for e in base(con)["ent"].values()]
        teams = Counter(e["house"] for e in out if e["type"] == "Manager")
        for e in out:                                      # the house cards show these three
            if e["type"] == "Fund house":
                x = entity(con, e["key"])
                e.update(size=x["size"], teams=teams[e["house"]], month=T.month(x["month"]) if x["month"] else None)
        out += [{"key": f"l-{k}", "type": "List", "name": n, "house": "", "n": 0} for k, n in (("watch", "Our watch list"), ("avoid", "Our avoid list"), ("paper", "Our paper ideas"))]
        return sorted(out, key=lambda e: ({"List": 0, "Fund house": 1, "Manager": 2, "Scheme": 3}[e["type"]], e["name"].lower()))
    return mem("boat_dir", build)


def cover(con):
    b, fl = base(con), flows(con)
    live = [s for s in b["schemes"].values() if s["live"]]
    return (f"{len(live)} schemes at {len({s['house'] for s in live})} fund houses, newest month {T.month(b['newest'])}. Share counts and values come from the monthly files as parsed by the source dashboard (not verified by us, but value divided by "
            f"share count matches our own month-end prices). Fund returns are AMFI's published NAVs, direct plan. Portfolios become public with a lag of up to ten days, so everything here is already old when you read it.")


def boat(con, key, picks=None, peers="manager", only=None):
    """The same-boat page for one manager, house, scheme or the reader's portfolio. only: compare with these schemes and no others."""
    fresh(con)
    me = entity(con, key, picks)
    if not me:
        return {"found": False}
    f, b, fl = facts(con), base(con), flows(con)
    if isinstance(picks, T.Whole) and key.startswith("s-"):                      # the scheme, with the list its manager typed instead of the published one
        w = {i: x for i, x in picks.items() if i in f and x > 0}
        me = {**me, "w": norm100(w), "cash": round(100 - sum(w.values()), 1), "size": picks.crore or me["size"]} if w else me
    want = {"manager": "Manager", "scheme": "Scheme", "house": "Fund house"}[peers]
    sm, rm = shape(con, me["w"]), record(con, me)
    mine = set(me["members"])
    rows = []
    for k, e in b["ent"].items():
        if only is not None and k not in only or e["type"] != want or k == key or set(e["members"]) & mine or e["kind"] != "Equity" or (want == "Scheme" and b["schemes"][k]["passive"]):
            continue
        x = entity(con, k)
        if len(x["w"]) < 10:
            continue
        sx = mem(("shape", k), lambda: shape(con, x["w"]))
        rx = mem(("rec", k), lambda: record(con, x))
        score, part, why, both = alike(con, me, x, sm, sx, rm, rx)
        rows.append({"key": k, "name": x["name"], "house": x["house"], "type": x["type"], "score": score, "parts": [{"name": PART[p], "value": part.get(p)} for p in WEIGHT], "common": len(both), "why": why, "month": T.month(x["month"]), "size": x["size"], "_s": sx, "_r": rx, "_e": x})
    rows.sort(key=lambda r: -r["score"])
    top = rows[:12]
    # what the boat did last month, in shares
    act = {}
    for r in top[:10]:
        for k in r["_e"]["members"]:
            for i, (what, ch, cr) in (moves(con, k) or {}).items():
                a = act.setdefault(i, {"buy": set(), "sell": set(), "net": 0.0})
                a["net"] += cr
                if what in ("New", "Added"):
                    a["buy"].add(r["key"])
                elif what in ("Exited", "Trimmed"):
                    a["sell"].add(r["key"])
    avg, nav = {}, lambda e: 1 - (e["cash"] or 0) / 100                        # what the page prints is of the whole fund, cash included
    for r in top[:10]:
        for i, x in r["_e"]["w"].items():
            avg[i] = avg.get(i, 0) + x * nav(r["_e"]) / min(10, len(top))
    own = lambda i: sum(i in r["_e"]["w"] for r in top[:10])
    slim = lambda i: {"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "sector": f[i]["sector"], "mine": round(nav(me) * me["w"].get(i, 0), 2), "peers": round(avg.get(i, 0), 2), "held": own(i), "buy": len(act.get(i, {}).get("buy", ())), "sell": len(act.get(i, {}).get("sell", ())), "net": round(act.get(i, {}).get("net", 0))}
    ids = [i for i in act if i in f]
    buying = sorted((i for i in ids if len(act[i]["buy"]) > len(act[i]["sell"]) and i not in me["w"]), key=lambda i: (-(len(act[i]["buy"]) - len(act[i]["sell"])), -act[i]["net"]))[:10]
    selling = sorted((i for i in ids if len(act[i]["sell"]) > len(act[i]["buy"]) and i in me["w"]), key=lambda i: (-(len(act[i]["sell"]) - len(act[i]["buy"])), act[i]["net"]))[:10]
    only = sorted((i for i in me["w"] if i in f and own(i) <= 1), key=lambda i: -me["w"][i])[:8]
    miss = sorted((i for i in avg if i in f and i not in me["w"]), key=lambda i: -avg[i])[:10]
    more = sorted((i for i in me["w"] if i in f and i in avg), key=lambda i: -(me["w"][i] - avg[i]))[:8]
    # figures side by side
    ix = index_list(con, b["newest"])
    med = lambda v: round(st.median(v), 1) if v else None
    act_of = lambda w: 100 - meet(w, ix)
    P = top[:10]
    line = lambda name, unit, m, v, tip: {"name": name, "unit": unit, "mine": None if m is None else round(m, 1), "mid": med([x for x in v if x is not None]), "low": round(min([x for x in v if x is not None]), 1) if any(x is not None for x in v) else None, "high": round(max([x for x in v if x is not None]), 1) if any(x is not None for x in v) else None, "tip": tip}
    g = lambda r, k: r["_r"][k] if r["_r"] else None
    table = [line("Not in listed shares", "%", me["cash"], [r["_e"]["cash"] for r in P], "Cash, debt, gold, units and derivatives margin together. The files do not split it further here."),
             line("Number of companies", "", sm["n"], [r["_s"]["n"] for r in P], "Listed shares only."), line("Ten largest", "%", nav(me) * sm["top10"], [nav(r["_e"]) * r["_s"]["top10"] for r in P], "Share of the whole fund, filed weights."),
             line("Different from the Nifty 500", "%", act_of(me["w"]), [act_of(r["_e"]["w"]) for r in P], "Active share: 0 is the index, 100 shares nothing with it."), line("Large companies", "%", sm["size"]["Large"], [r["_s"]["size"]["Large"] for r in P], "AMFI's list: the 100 biggest."),
             line("Small companies", "%", sm["size"]["Small"], [r["_s"]["size"]["Small"] for r in P], "AMFI's list: rank 251 and below."), line("Trades under ₹35 crore a day", "%", sm["thin"], [r["_s"]["thin"] for r in P], "Average daily delivery below the policy's floor, or not known."),
             line("Return, last 12 months", "%", rm and rm["year"], [g(r, "year") for r in P], "Funds: AMFI NAV after fund costs. Your portfolio: today's weights held fixed, before costs and tax."), line("Volatility a year", "%", rm and rm["vol"], [g(r, "vol") for r in P], "From monthly returns."),
             line("Largest fall", "%", rm and rm["fall"], [g(r, "fall") for r in P], "Month-end to month-end, so shorter falls are missed."), line("Tracking error", "%", rm and rm["te"], [g(r, "te") for r in P], "How far monthly results stray from the Nifty 500 in a year."),
             line("How crowded", "%", crowding(con, me["w"]), [crowding(con, r["_e"]["w"]) for r in P], "Average share of active equity schemes that hold the same names.")]
    secs = sorted(set(sm["sectors"]) | {s for r in P for s in r["_s"]["sectors"]}, key=lambda s: -sm["sectors"].get(s, 0))
    ixs = shape(con, ix)["sectors"] if ix else {}
    sect = [{"name": s, "mine": round(nav(me) * sm["sectors"].get(s, 0), 1), "peers": round(sum(nav(r["_e"]) * r["_s"]["sectors"].get(s, 0) for r in P) / len(P), 1) if P else 0, "index": round(ixs.get(s, 0), 1)} for s in secs]
    sect = [s for s in sect if max(s["mine"], s["peers"], s["index"]) >= 1][:16]
    lk = [{"a": i, "b": j, "v": round(meet(x["_e"]["w"], y["_e"]["w"]))} for i, x in enumerate(top) for j, y in enumerate(top) if i < j]
    mean = st.mean(r["score"] for r in top[:10]) if top else 0
    far = [{"key": r["key"], "name": r["name"], "house": r["house"], "score": r["score"], "common": r["common"]} for r in rows[-5:][::-1]]
    head = f"{top[0]['name']}{'' if top[0]['name'] == top[0]['house'] else ' (' + top[0]['house'] + ')'} is the closest match" if top else "No fund is close enough to compare"
    out = {"found": True, "key": key, "name": me["name"], "house": me["house"], "type": me["type"], "month": T.month(me["month"]) if me["month"] else None, "size": me["size"], "schemes": len(me["members"]), "head": head, "tight": "Crowded boat" if mean >= 60 else "Shared boat" if mean >= 45 else "Mostly on its own", "mean": round(mean),
           "peers": [{k: v for k, v in r.items() if k[0] != "_"} for r in top], "links": [l for l in lk if l["v"] >= 25], "of": len(rows), "table": table, "sectors": sect, "buying": [slim(i) for i in buying], "selling": [slim(i) for i in selling], "only": [slim(i) for i in only], "missing": [slim(i) for i in miss], "more": [slim(i) for i in more], "far": far,
           "acts": f"{T.month(back(b['newest']))} to {T.month(b['newest'])}", "weights": [{"name": PART[k], "value": v} for k, v in WEIGHT.items()], "cover": cover(con),
           "notes": ["The score adds six measured similarities. Their weights are our judgement, never fitted to returns; a missing measure drops out and the rest are scaled up.", "Buying and selling are read from share counts, with splits and bonuses removed, so a price rise never looks like a purchase.",
                     "Peers buying a share is not a reason to buy it. Whether following funds makes money was never tested here."]}
    T.assert_plain(out, skip=SKIP)
    return out


def combine(con, keys, picks=None):
    """Two to five books side by side and blended in equal parts."""
    fresh(con)
    es = [e for e in (entity(con, k, picks) for k in keys) if e]
    if len(es) < 2:
        return {"found": False}
    f, fl, ix = facts(con), flows(con), index_list(con, base(con)["newest"])
    sh, rc = [shape(con, e["w"]) for e in es], [record(con, e) for e in es]
    n = len(es)
    mix = {}
    for e in es:
        for i, x in e["w"].items():
            mix[i] = mix.get(i, 0) + x / n
    sx = shape(con, mix)
    cells = [[100 if a is b else round(meet(a["w"], b["w"])) for b in es] for a in es]
    rho = [[None if a is b or not a or not b else corr(a["x"], b["x"])[0] for b in rc] for a in rc]
    pair = [cells[i][j] for i in range(n) for j in range(i + 1, n)]
    row = lambda i: {"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "sector": f[i]["sector"], "w": [round(e["w"].get(i, 0), 2) for e in es], "mix": round(mix[i], 2), "index": round(ix.get(i, 0), 2), "crowd": round(100 * fl["own"].get(i, 0) / fl["schemes"])}
    have = lambda i: sum(i in e["w"] for e in es)
    ids = [i for i in mix if i in f]
    allin = sorted((i for i in ids if have(i) == n), key=lambda i: -mix[i])
    some = sorted((i for i in ids if 2 <= have(i) < n), key=lambda i: -mix[i])
    lone = sorted((i for i in ids if have(i) == 1), key=lambda i: -max(e["w"].get(i, 0) for e in es))
    # the other side: one book clearly above the index while another holds less than the index does
    other = []
    for i in set(ids) | {i for i in ix if i in f and ix[i] >= 0.5}:
        a = [e["w"].get(i, 0) - ix.get(i, 0) for e in es]
        if max(a) >= 1 and min(a) <= -0.25:
            hi, lo = a.index(max(a)), a.index(min(a))
            other.append({"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "gap": round(max(a) - min(a), 2), "a": es[hi]["name"], "above": round(max(a), 2), "b": es[lo]["name"], "below": round(min(a), 2)})
    other.sort(key=lambda o: -o["gap"])
    ixs = shape(con, ix)["sectors"] if ix else {}
    secs = sorted({s for x in sh for s in x["sectors"]}, key=lambda s: -sx["sectors"].get(s, 0))
    sect = [{"name": s, "w": [round(x["sectors"].get(s, 0), 1) for x in sh], "mix": round(sx["sectors"].get(s, 0), 1), "index": round(ixs.get(s, 0), 1)} for s in secs if sx["sectors"].get(s, 0) >= 1][:16]
    # blended record from the months all of them have
    rs = [monthly(con, e) for e in es]
    ps = sorted(set.intersection(*(set(r) for r in rs)))[-WINDOW:]
    blend = None
    if len(ps) >= NEED:
        m = market(con)
        ps = [p for p in ps if p in m]
        z = [sum(r[p] for r in rs) / n for p in ps]
        vols = [st.stdev([r[p] for p in ps]) for r in rs]
        x = [a - m[p] for a, p in zip(z, ps)]
        blend = {"months": len(ps), "vol": round(st.stdev(z) * 12 ** .5 * 100, 1), "avg": round(st.mean(vols) * 12 ** .5 * 100, 1), "te": round(st.stdev(x) * 12 ** .5 * 100, 1), "tes": [round(st.stdev([r[p] - m[p] for p in ps]) * 12 ** .5 * 100, 1) for r in rs]}
    away = [100 - meet(e["w"], ix) for e in es]
    crowd = crowding(con, mix)
    p = st.mean(pair)
    verdict = "Mostly the same portfolio" if p >= 50 else "Partly the same portfolio" if p >= 25 else "Clearly different portfolios"
    out = {"found": True, "books": [{"key": e["key"], "name": e["name"], "house": e["house"], "type": e["type"], "month": T.month(e["month"]) if e["month"] else None, "n": s["n"], "top10": round(s["top10"]), "active": round(a), "cash": e["cash"], "size": e["size"], "crowd": crowding(con, e["w"]), "year": r and r["year"], "vol": r and r["vol"]} for e, s, r, a in zip(es, sh, rc, away)],
           "matrix": cells, "together": [[None if v is None else round(v, 2) for v in r] for r in rho], "overlap": round(p), "verdict": verdict, "all": [row(i) for i in allin[:25]], "nall": len(allin), "some": [row(i) for i in some[:25]], "nsome": len(some), "lone": [row(i) for i in lone[:15]], "nlone": len(lone), "other": other[:15],
           "sectors": sect, "mix": {"n": len(mix), "names": round(sx["names"]), "each": round(st.mean(s["names"] for s in sh)), "top10": round(sx["top10"]), "active": round(100 - meet(mix, ix)), "away": round(st.mean(away)), "crowd": crowd, "size": {k: round(v) for k, v in sx["size"].items()}, "thin": round(sx["thin"])},
           "blend": blend, "cover": cover(con),
           "notes": ["Blended in equal parts, listed shares only. This shows what the mix would look like. It does not suggest holding it.", "Overlap is the smaller of the two weights in every share, summed. 100% would be the same portfolio.",
                     "Holds more or less is measured against the Nifty 500. A fund that follows another index can look tilted here simply because of that."]}
    T.assert_plain(out, skip=SKIP)
    return out


def brinson(con, w_by, ix="NIFTY 500"):
    """Month-by-month attribution against an index: {month: {isin: weight}} -> effects by sector, in points, summed over months.
    allocation = (held - index share of the sector) x (sector's index return - index return); choice = index share x (own - index return inside the sector); mix = both together."""
    f, eff, used, gap, tot, btot = facts(con), {}, [], [], 0, 0
    for p in sorted(w_by):
        r, b = returns(con, p), index_list(con, p, ix)
        w = {i: x for i, x in w_by[p].items() if i in r}
        b = {i: x for i, x in b.items() if i in r}
        if not b or sum(w.values()) < 50:
            continue
        used.append(p)
        gap.append(100 - sum(w.values()))
        w, b = norm100(w), norm100(b)
        S_ = lambda i: f[i]["sector"] if i in f else "Not classified"
        def by(g):
            o = {}
            for i, x in g.items():
                s = o.setdefault(S_(i), [0, 0])
                s[0] += x / 100; s[1] += x / 100 * r[i]
            return o
        W, B = by(w), by(b)
        rb = sum(v[1] for v in B.values())
        btot += rb; tot += sum(v[1] for v in W.values())
        for s in set(W) | set(B):
            ws, wr = W.get(s, (0, 0)); bs, br = B.get(s, (0, 0))
            pr, xr = (wr / ws if ws else None), (br / bs if bs else rb)
            pr = xr if pr is None else pr
            e = eff.setdefault(s, [0, 0, 0])
            e[0] += (ws - bs) * (xr - rb); e[1] += bs * (pr - xr); e[2] += (ws - bs) * (pr - xr)
    if len(used) < 3:
        return None
    q = lambda v: round(100 * v, 2)
    rows = sorted([{"name": s, "alloc": q(a), "pick": q(c), "mix": q(m), "sum": q(a + c + m)} for s, (a, c, m) in eff.items()], key=lambda r: -r["sum"])
    out = {"months": len(used), "from": T.month(back(used[0], -1)), "to": T.month(back(used[-1], -1)), "alloc": q(sum(e[0] for e in eff.values())), "pick": q(sum(e[1] for e in eff.values())), "mix": q(sum(e[2] for e in eff.values())), "total": q(tot - btot), "held": q(tot), "index": q(btot), "missing": round(st.mean(gap)), "rows": rows, "ix": ix}
    assert abs(out["alloc"] + out["pick"] + out["mix"] - out["total"]) < 0.05, "attribution must add up to the difference"
    return out


def style(con, w):
    """Price-based style legs plus what the holdings trade at today."""
    rd = T.one(con, "SELECT max(rebalance_date) FROM factor_leg WHERE version = 'f2'")
    leg = {}
    for i, k, l in mem("legs", lambda: con.execute("SELECT isin, factor, leg FROM factor_leg WHERE version = 'f2' AND rebalance_date = ?", (rd,)).fetchall()):
        leg.setdefault(k, {})[i] = l
    val = mem("val_now", lambda: {r[0]: r[1:] for r in con.execute("SELECT isin, pe, pb, roce, sales_cagr_5y FROM valuation_snapshot")})
    ix = index_list(con, base(con)["newest"])

    def harm(b, k):                                     # what a rupee of the book pays: total price over total earnings
        v = [(x, val[i][k]) for i, x in b.items() if i in val and val[i][k] and val[i][k] > 0]
        t = sum(x for x, _ in v)
        return (round(t / sum(x / y for x, y in v), 1), round(t)) if t > 40 else (None, round(t))

    def mid(b, k):
        v = sorted((val[i][k], x) for i, x in b.items() if i in val and val[i][k] is not None)
        t, c = sum(x for _, x in v), 0
        for y, x in v:
            c += x
            if c >= t / 2 and t > 40:
                return y
    legs = [{"name": D.STYLE[k], "in": round(sum(x for i, x in w.items() if v.get(i) == "long")), "against": round(sum(x for i, x in w.items() if v.get(i) == "short"))} for k, v in leg.items()]
    pe, pb = harm(w, 0), harm(w, 1)
    gr, ro = mid(w, 3), mid(w, 2)
    ig, io = mid(ix, 3), mid(ix, 2)
    pct = lambda v, m=100: None if v is None else round(v * m, 1)
    return {"legs": legs, "on": T.day(rd) if rd else None, "value": [{"name": "Price to earnings", "mine": pe[0], "index": harm(ix, 0)[0], "unit": ""}, {"name": "Price to book", "mine": pb[0], "index": harm(ix, 1)[0], "unit": ""}, {"name": "Return on capital, middle rupee", "mine": pct(ro, 1), "index": pct(io, 1), "unit": "%"}, {"name": "Five-year sales growth, middle rupee", "mine": pct(gr), "index": pct(ig), "unit": "%"}], "cover": pe[1]}


def xray(con, key, picks=None):
    """Everything the files say about one manager, house or scheme over time."""
    fresh(con)
    e = entity(con, key, picks)
    if not e or not e["members"]:
        return {"found": False}
    b, f, lst = base(con), facts(con), S.lists(con)
    sch = [b["schemes"][k] for k in e["members"]]
    s0, rec, ix = shape(con, e["w"]), record(con, e), index_list(con, b["newest"])
    months = sorted({p for s in sch for p in s["months"]})
    # behaviour through time: only schemes present in both months count
    line, first = [], {}
    val = {}                                                # month -> {isin: value}
    for p in months:
        pos = {s["key"]: pos_of(con, s["key"], p) for s in sch if p in s["months"]}
        v = val.setdefault(p, {})
        for g in pos.values():
            for i, (w, x, q) in g.items():
                v[i] = v.get(i, 0) + x
        buy = sell = base_v = 0
        c = {"New": 0, "Exited": 0, "Added": 0, "Trimmed": 0}
        big = {}
        n = 0
        for k in pos:
            m = moves(con, k, p)
            if not m:
                continue
            n += 1
            base_v += sum(x for _, x, _ in pos_of(con, k, back(p)).values())
            for i, (what, ch, cr) in m.items():
                if what != "Held":
                    c[what] += 1
                    big[i] = big.get(i, 0) + cr
                    buy += max(cr, 0); sell -= min(cr, 0)
        tops = lambda sign: [{"symbol": f[i]["symbol"], "isin": i if f[i]["ours"] else None, "cr": round(big[i])} for i in sorted(big, key=lambda i: -sign * big[i])[:3] if i in f and sign * big[i] >= 1]
        line.append({"month": T.month(p), "p": p, "schemes": len(pos), "names": len(v), "new": c["New"], "gone": c["Exited"], "more": c["Added"], "less": c["Trimmed"], "turn": round(100 * min(buy, sell) / base_v, 1) if n and base_v else None, "net": round(buy - sell) if n else None, "bought": tops(1), "sold": tops(-1), "compared": n})
    t = [x["turn"] for x in line if x["turn"] is not None][-12:]
    now_m = {}
    for s in sch:
        for i, (what, ch, cr) in (moves(con, s["key"]) or {}).items():
            a = now_m.setdefault(i, [0, set()])
            a[0] += cr; a[1].add(what)
    was_, nav = book(con, e["members"], 1), 1 - (e["cash"] or 0) / 100         # weights on the page are of the whole fund, cash included
    lastw = {i: x * (1 - (was_["cash"] or 0) / 100) for i, x in was_["w"].items()}
    cn, held_in = counts(con, e["members"]), {}
    for i in e["w"]:
        if i in f:
            held_in[f[i]["sector"]] = held_in.get(f[i]["sector"], 0) + 1
    act = lambda i: {"n": cn.get(i, (0, 0))[0], "dn": cn.get(i, (0, 0))[1], "isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "sector": f[i]["sector"], "w": round(nav * e["w"].get(i, 0), 2), "was": round(lastw.get(i, 0), 2), "cr": round(now_m[i][0]) if i in now_m else 0,
                     "what": "New" if i in now_m and i not in lastw else "Exited" if i in lastw and i not in e["w"] else "Added" if i in now_m and now_m[i][0] > 0 else "Trimmed" if i in now_m and now_m[i][0] < 0 else "Held", "index": round(ix.get(i, 0), 2), "list": tag(lst, i), "held": round(100 * flows(con)["own"].get(i, 0) / flows(con)["schemes"])}
    ids = [i for i in e["w"] if i in f]
    ch = sorted((i for i in now_m if i in f and abs(now_m[i][0]) >= 1), key=lambda i: -now_m[i][0])
    # printed index when the scheme has one we hold a list for, else the Nifty 500
    names = {r[0]: r[1] for r in con.execute("SELECT DISTINCT fund, benchmark FROM fund_manager_holding WHERE house = ? AND benchmark_basis = 'printed' AND superseded_by IS NULL AND benchmark IS NOT NULL", (sch[0]["house"],))}
    bm = {names.get(s["fund"]) for s in sch}
    yard = bm.pop() if len(bm) == 1 and None not in bm else "NIFTY 500"
    yard = yard if index_list(con, b["newest"], yard) else "NIFTY 500"
    yl = index_list(con, b["newest"], yard)
    w_by = {p: norm100(v) for p, v in val.items() if p >= back(b["newest"], 12) and p < b["newest"]}
    if not returns(con, back(b["newest"])):
        w_by.pop(back(b["newest"]), None)
    at = brinson(con, w_by, yard)
    if at and rec:
        got = monthly(con, e)
        ps = [back(p, -1) for p in w_by if back(p, -1) in got]
        at["nav"] = round(100 * sum(got[p] for p in ps), 2) if len(ps) == at["months"] else None
    hits = {}
    for s in sch:
        for i, v in con.execute("SELECT isin, verdict FROM fund_manager_performance WHERE house = ? AND fund = ? AND verdict IS NOT NULL AND benchmark_basis = 'printed'", (s["house"], s["fund"])):
            h = hits.setdefault(f[i]["sector"] if i in f else "Not classified", [0, 0])
            h[0] += v == "Hit"; h[1] += 1
    hn, hd = sum(h[0] for h in hits.values()), sum(h[1] for h in hits.values())
    ys, ns = shape(con, yl)["sectors"] if yl else {}, shape(con, ix)["sectors"] if ix else {}
    out = {"found": True, "key": key, "name": e["name"], "house": e["house"], "type": e["type"], "month": T.month(e["month"]), "size": e["size"], "cash": e["cash"], "crowd": crowding(con, e["w"]), "active": round(100 - meet(e["w"], yl)) if yl else None, "yard": yard.replace("NIFTY", "Nifty").replace("S&P BSE", "BSE"),
           "schemes": [{"key": s["key"], "name": s["name"], "kind": s["kind"], "size": round(s["months"][s["last"]]["aum"] or 0), "month": T.month(s["last"]), "names": s["months"][s["last"]]["lines"], "cash": round(100 - s["months"][s["last"]]["listed"], 1), "team": s["team"] or "Not named in the files"} for s in sorted(sch, key=lambda s: -(s["months"][s["last"]]["aum"] or 0))],
           "n": s0["n"], "top5": round(nav * s0["top5"], 1), "top10": round(nav * s0["top10"], 1), "top20": round(nav * s0["top20"], 1), "names": round(s0["names"]), "thin": round(s0["thin"]), "sizes": [{"name": k, "mine": round(v), "index": round(shape(con, ix)["size"][k]) if ix else None} for k, v in s0["size"].items()],
           "sectors": sorted([{"name": s, "n": held_in.get(s, 0), "mine": round(nav * s0["sectors"].get(s, 0), 1), "index": round(ys.get(s, 0), 1), "by": round(nav * s0["sectors"].get(s, 0) - ys.get(s, 0), 1)} for s in set(s0["sectors"]) | set(ys) if max(s0["sectors"].get(s, 0), ys.get(s, 0)) >= 1], key=lambda r: -r["by"]),
           "top": [act(i) for i in sorted(ids, key=lambda i: -e["w"][i])[:15]], "bought": [act(i) for i in ch[:12] if now_m[i][0] > 0], "sold": [act(i) for i in ch[::-1][:12] if now_m[i][0] < 0], "ours": [act(i) for i in ids if i in lst and not lst[i].startswith("capped")],
           "record": rec and {k: v for k, v in rec.items() if k != "x"}, "style": style(con, e["w"]), "timeline": line[::-1], "turnover": round(12 * st.mean(t)) if len(t) >= 6 else None, "turn_n": len(t), "attribution": at,
           "hits": {"hit": hn, "n": hd, "chance": E.coin(hn, hd) if hd else None, "rows": sorted([{"name": k, "hit": v[0], "n": v[1]} for k, v in hits.items()], key=lambda r: -r["n"])} if hd >= 6 else None, "since": T.month(months[0]), "cover": cover(con),
           "notes": ["The record belongs to the schemes. The files name today's team only, so older months may have been run by someone else.", "Turnover is the smaller of buying and selling at month-end prices, so trades opened and closed inside a month are missed.",
                     "Attribution uses month-end holdings and our own prices, before costs. The gap to the published NAV is trading inside the month, cash, costs and shares we have no price for.", "Price ratios are Screener's restated figures as of today. They describe the portfolio now and say nothing about past decisions."]}
    T.assert_plain(out, skip=SKIP)
    return out


def tape(con):
    """What active equity schemes bought and sold in the newest month, in shares, next to our own lists."""
    fresh(con)
    fl, f, lst = flows(con), facts(con), S.lists(con)
    def row(i):
        r = fl["rows"][i]
        d = f[i]["delivery"]
        return {"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "sector": f[i]["sector"], "buy": r["buy"], "sell": r["sell"], "new": r["new"], "gone": r["gone"], "net": round(r["net"]), "held": fl["own"].get(i, 0), "share": round(100 * fl["own"].get(i, 0) / fl["schemes"]), "value": round(fl["val"].get(i, 0)), "days": round(fl["val"].get(i, 0) / d) if d else None, "list": tag(lst, i)}
    ids = [i for i in fl["rows"] if i in f]
    sec = {}
    for i in ids:
        s = sec.setdefault(f[i]["sector"], [0, 0, 0])
        s[0] += fl["rows"][i]["net"]; s[1] += fl["rows"][i]["buy"]; s[2] += fl["rows"][i]["sell"]
    flags = []
    for i, k in lst.items():
        r = fl["rows"].get(i)
        if not r or i not in f or r["buy"] + r["sell"] < 5:
            continue
        side = r["buy"] / (r["buy"] + r["sell"])
        if k == "avoid" and side >= 0.6:
            flags.append({**row(i), "text": f"On our avoid list, yet {r['buy']} schemes bought and {r['sell']} sold"})
        elif k in ("watch", "paper") and side <= 0.4:
            flags.append({**row(i), "text": f"{S.KIND[k]}, yet {r['sell']} schemes sold and {r['buy']} bought"})
    held = sorted((i for i in fl["own"] if i in f), key=lambda i: -fl["own"][i])
    full = sorted((i for i in fl["val"] if i in f and f[i]["delivery"] and i in fl["rows"]), key=lambda i: -fl["val"][i] / f[i]["delivery"])
    out = {"month": T.month(fl["month"]), "from": T.month(back(fl["month"])), "used": fl["used"], "schemes": fl["schemes"], "bought": [row(i) for i in sorted(ids, key=lambda i: -fl["rows"][i]["net"])[:20]], "sold": [row(i) for i in sorted(ids, key=lambda i: fl["rows"][i]["net"])[:20]],
           "wide": [row(i) for i in sorted(ids, key=lambda i: -(fl["rows"][i]["buy"] - fl["rows"][i]["sell"]))[:15]], "left": [row(i) for i in sorted(ids, key=lambda i: fl["rows"][i]["buy"] - fl["rows"][i]["sell"])[:15]], "new": [row(i) for i in sorted(ids, key=lambda i: -fl["rows"][i]["new"])[:12]], "gone": [row(i) for i in sorted(ids, key=lambda i: -fl["rows"][i]["gone"])[:12]],
           "crowded": [row(i) for i in held[:15] if i in fl["rows"]], "stuck": [row(i) for i in full[:12]], "sectors": sorted([{"name": s, "net": round(v[0]), "buy": v[1], "sell": v[2]} for s, v in sec.items()], key=lambda s: -s["net"]), "flags": flags, "cover": cover(con),
           "notes": ["Net amounts price the change in share count at month-end. A new scheme with no file the month before is left out.", "Days to sell divides what these schemes own by one average day of delivery in the whole market. Nobody could be the only seller, so real exits take longer.", "Big net buying can be a share sale or a listing the funds were offered, not a view."]}
    T.assert_plain(out, skip=SKIP)
    return out


def stock(con, isin):
    """The fund view of one share for the stock drawer and the portfolio table."""
    fresh(con)
    f, fl, b = facts(con), flows(con), base(con)
    if isin not in f:
        return {"found": False}
    r = fl["rows"].get(isin, {"buy": 0, "sell": 0, "new": 0, "gone": 0, "net": 0})
    hist = []
    for p, n, q, v in con.execute("SELECT period, count(*), sum(quantity), sum(value_cr) FROM fund_position WHERE isin = ? AND superseded_by IS NULL AND quantity > 0 GROUP BY period ORDER BY period", (isin,)):
        hist.append({"month": T.month(p), "n": n, "value": round(v)})
    who = []
    for k, s in b["schemes"].items():
        if s["live"] and s["kind"] == "Equity" and not s["passive"]:
            x = positions(con, s["last"]).get(k, {}).get(isin)
            m = (moves(con, k) or {}).get(isin) if s["last"] == b["newest"] else None
            if x or (m and m[0] == "Exited"):
                n, dn = counts(con, [k]).get(isin, (0, 0))
                who.append({"key": k, "n": n, "dn": dn, "name": s["name"], "team": s["team"], "w": round(x[0], 2) if x else 0, "value": round(x[1]) if x else 0, "what": m[0] if m else "No month before", "cr": round(m[2]) if m else None})
    who.sort(key=lambda x: -x["value"])
    d = f[isin]["delivery"]
    out = {"found": True, "month": T.month(fl["month"]), "own": fl["own"].get(isin, 0), "schemes": fl["schemes"], "value": round(fl["val"].get(isin, 0)), "days": round(fl["val"].get(isin, 0) / d) if d else None, "buy": r["buy"], "sell": r["sell"], "new": r["new"], "gone": r["gone"], "net": round(r["net"]), "who": who[:40], "history": hist[-20:]}
    T.assert_plain(out, skip=SKIP + ("team",))
    return out


def watch(con, keys):
    """Alert rows for followed managers, houses and schemes: entries and exits of size, newest month."""
    fresh(con)
    out, f = [], facts(con)
    for k in keys:
        e = entity(con, k)
        if not e or not e["members"]:
            continue
        x = xray(con, k)
        last = {r["symbol"]: r for r in x["top"]}
        rows = [r for r in x["bought"] if r["what"] == "New"][:3] + [r for r in x["sold"] if r["what"] == "Exited"][:3] + [r for r in x["bought"] if r["what"] == "Added"][:2] + [r for r in x["sold"] if r["what"] == "Trimmed"][:2]
        for r in rows:
            out.append({"key": k, "who": e["name"], "isin": r["isin"], "symbol": r["symbol"], "what": r["what"], "cr": abs(r["cr"]), "w": r["w"], "was": r["was"], "period": base(con)["newest"], "major": r["what"] in ("New", "Exited") and max(r["w"], r["was"]) >= 1})
    return out


def load(con):
    """Take the store the last prepare.py run left on disk. True when it matches today's data; an older one of the same code is shown meanwhile."""
    if not ready(con):
        return True
    now = stamp(con)
    if STORE["stamp"] == now and ("warm",) in STORE["now"]:
        return True
    if not FILE.exists():
        return False
    gc.disable()                                           # collecting while five thousand tables are read in doubles the pause
    try:
        with FILE.open("rb") as f:                         # straight from the file, never the whole file in memory beside what comes out of it
            at, m = pickle.load(f)                         # written by build() only
        if at[0] != now[0]:                                # made by other code: its tables may look different
            return False
        if STORE["stamp"] != at or ("warm",) not in STORE["now"]:
            STORE.update(now=m, stamp=at)
            gc.freeze()                                    # they stay for hours: the collector need not walk them again and again
        return at == now
    except Exception:                                      # an old or half-written file is simply rebuilt
        return False
    finally:
        gc.enable()


def build(con):
    """Work out the whole store and keep it on disk. Runs in prepare.py, a process of its own: inside the server it slowed every page five times."""
    now = stamp(con)
    b = base(con)
    flows(con); navs(con); directory(con); market(con)
    for k, e in b["ent"].items():                          # the first same-boat page would otherwise pay for all of these
        if e["kind"] == "Equity":
            x = entity(con, k)
            mem(("shape", k), lambda: shape(con, x["w"]))
            mem(("rec", k), lambda: record(con, x))
    for fn in EXTRA:
        try:
            fn(con)
        except Exception:                                  # one page's figures must not cost the others theirs
            traceback.print_exc()
    m = STORE["now"]
    for k in [k for k in m if k[0] in RAW]:                # read again in a moment when a page asks; 83 of 206 MB on 27 Dec 2026, when the clients' app ran out of memory
        del m[k]
    m[("warm",)] = True
    STORE["stamp"] = now
    FILE.parent.mkdir(exist_ok=True)
    tmp = FILE.with_suffix(f".{os.getpid()}.tmp")          # its own name: two programs saving at once must not write into one file
    with tmp.open("wb") as f:
        pickle.dump((now, m), f, protocol=5)
    settle(tmp, FILE)


def settle(tmp, dst, tries=40):
    """Put a finished file in place. Windows refuses while another program is reading the old one, so wait for it: a second or two."""
    for k in range(tries):
        try:
            return tmp.replace(dst)
        except PermissionError:
            if k == tries - 1:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(.5)


def warm(con):
    """For tests and commands: the store from disk, or built here."""
    if ready(con) and not load(con):
        STORE.update(now={}, stamp=None)
        build(con)


def _selftest(con=None):
    assert meet({"a": 60, "b": 40}, {"a": 30, "c": 70}) == 30 and meet({"a": 100}, {"a": 100}) == 100 and back("2026-01") == "2025-12" and back("2026-12", -1) == "2027-01"
    assert nice("HDFC FLEXI CAP FUND") == "HDFC Flexi Cap Fund" and nice("quant Small Cap Fund") == "quant Small Cap Fund" and KEY.fullmatch("s-hdfc-flexicap") and not KEY.fullmatch("s-x' OR 1")
    x = {f"2025-{m:02d}": m / 100 for m in range(1, 13)}
    assert abs(corr(x, x)[0] - 1) < 1e-9 and corr({"2025-01": 1}, x)[0] is None
    if con is None or not ready(con):
        return
    b = base(con)
    key = next(k for k, e in b["ent"].items() if e["type"] == "Manager")
    r = boat(con, key)
    assert r["found"] and r["peers"] and all(0 <= p["score"] <= 100 for p in r["peers"]) and r["peers"][0]["score"] >= r["peers"][-1]["score"] and key not in [p["key"] for p in r["peers"]]
    e = entity(con, key)
    s = shape(con, e["w"])
    q = record(con, e)
    assert alike(con, e, e, s, s, q, q)[0] == 100, "a book must match itself completely"
    c = combine(con, [key, r["peers"][0]["key"], "h-ppfas"])
    assert c["found"] and c["matrix"][0][1] == c["matrix"][1][0] and c["matrix"][0][0] == 100
    a = xray(con, "h-ppfas")
    assert a["found"] and a["record"] and a["attribution"] and abs(sum(x["sum"] for x in a["attribution"]["rows"]) - a["attribution"]["total"]) < 0.2
    k = b["ent"]["h-ppfas"]["members"][0]
    n, m = counts(con, [k]), moves(con, k) or {}
    assert all(d is None or (d > 0) == (m[i][0] in ("New", "Added") or m[i][0] == "Held" and m[i][1] > 0) for i, (q, d) in n.items() if i in m and d), "shares traded must agree with the trade's own word"
    assert counts(con, [k, k])[next(iter(n))][0] == 2 * n[next(iter(n))][0]
    ix = {p: index_list(con, p) for p in (back(b["newest"], n) for n in range(2, 8))}
    z = brinson(con, ix)
    assert abs(z["total"]) < 0.01 and abs(z["alloc"]) < 0.01 and abs(z["pick"]) < 0.01, "the index held against itself must show no effect"
    t = tape(con)
    assert t["used"] > 200 and t["bought"][0]["net"] > 0 > t["sold"][0]["net"]
    assert boat(con, "me", {"INE009A01021": 5, "INE467B01029": 5})["found"] and not boat(con, "me", {})["found"] and entity(con, "s-none-x") is None


if __name__ == "__main__":
    import sqlite3
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest(sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True, timeout=60))
    print("boat selftest ok")
