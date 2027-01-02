"""Rankings and NAV: the fund beside every fund of its own kind, on the figures AMFI prints each evening.

  page(con, key)    NAV today, returns over ten spans with the rank in each, the rank month by month, calendar years and quarters, one-year stretches,
                    risk, a monthly instalment, size, expense ratio and managers

Funds: the ones rivals.py compares (same benchmark, or the nearest of the same kind). Direct plan, growth option, after costs.
Returns: from the last NAV on or before the same date that many months earlier to the newest NAV. One year and more is a yearly rate. Under a year it is the whole change.
The benchmark is NSE's index with its dividend yield added day by day, because a fund's NAV has its dividends in it. Against the official total return it is within
0.15 points a year (checked by the self-test).
When a fund has no daily NAVs here (scripts/fetch_nav.py keeps them for the clients' category) every fund is measured at month-ends instead, and the page says so.
A rank says who was ahead. It says nothing about who will be.
"""
import sqlite3
import statistics as st
import sys
from bisect import bisect_right
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "dashboard"), str(ROOT / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import notes as N                                                              # noqa: E402
import pm as P                                                                 # noqa: E402
import rivals as R                                                             # noqa: E402
import today as T                                                              # noqa: E402
from policy_engine import POLICY                                               # noqa: E402

OWN, DB = N.mark(Path(__file__)), ROOT / "data/nav.db"
SPANS = [("1w", "1 week", 0), ("1m", "1 month", 1), ("3m", "3 months", 3), ("6m", "6 months", 6), ("ytd", "This year", 0), ("1y", "1 year", 12), ("2y", "2 years", 24), ("3y", "3 years", 36), ("5y", "5 years", 60), ("10y", "10 years", 120)]
YEARS = {"1y": 1, "2y": 2, "3y": 3, "5y": 5, "10y": 10}
r2 = lambda v: None if v is None else round(v, 2)


def back(d, months):
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    for k in range(4):
        try:
            return date(y, m + 1, d.day - k)
        except ValueError:
            pass


class Line:
    """A price series: dates (ISO, sorted) and values."""
    def __init__(s, rows):
        s.d, s.v = [r[0] for r in rows], [r[1] for r in rows]

    def at(s, d, slack=10):
        """(date, value) on d or the last one before it, at most `slack` days older. None before the start."""
        k = bisect_right(s.d, d) - 1
        return None if k < 0 or (date.fromisoformat(d) - date.fromisoformat(s.d[k])).days > slack else (s.d[k], s.v[k])

    def ret(s, a, b, years=None, slack=10):
        """Per cent from a to b; a yearly rate when years is given."""
        x, y = s.at(a, slack), s.at(b, slack)
        if not x or not y or x[0] == y[0]:
            return None
        g = y[1] / x[1]
        return 100 * ((g ** (1 / years) if years else g) - 1)

    def cut(s, a, b):
        i, j = bisect_right(s.d, a) - 1, bisect_right(s.d, b)
        return Line(list(zip(s.d[max(i, 0):j], s.v[max(i, 0):j])))


def index_line(con, key):
    """The benchmark with dividends: price change plus the index's dividend yield for the days in between. (Line, name, stand-in's name) or (None, name, None)."""
    x = P.tables(con)["bench"].get(key) or {}
    legs = x.get("legs") or [["NIFTY 500", 1]]
    if len(legs) != 1:
        return None, x.get("name"), None
    n = P.LEVEL.get(legs[0][0], legs[0][0])
    L = con.execute("SELECT date, close, div_yield FROM index_daily WHERE index_name = (SELECT index_name FROM index_daily WHERE lower(index_name) = lower(?) LIMIT 1) ORDER BY date", (n,)).fetchall()
    out, v, p = [], 100.0, None
    for d, c, y in L:
        if p:
            v *= c / p[1] + (p[2] or 1.2) / 100 * (date.fromisoformat(d) - date.fromisoformat(p[0])).days / 365
        out.append((d, v))
        p = (d, c, y)
    return (Line(out) if len(out) > 250 else None), x.get("name") or n, n if n.lower() != (x.get("name") or n).lower() else None


def lines_of(con, ks):
    """scheme key -> its direct plan's NAVs. Daily where we keep them, else month-ends with whatever days came since. Also the regular plan's newest NAV."""
    code = {}
    for c, h, s in con.execute("SELECT code, house, scheme FROM fund_nav_scheme"):
        code.setdefault(f"s-{h}-{P.FP.norm(s)}", c)
    o = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True) if DB.exists() else None
    out, reg, ter = {}, {}, {}
    try:
        if o:
            for c, plan, k in o.execute("SELECT code, plan, key FROM fund"):
                if plan == "direct":
                    code[k] = c
                else:
                    reg[k] = o.execute("SELECT d, nav FROM nav WHERE code = ? ORDER BY d DESC LIMIT 1", (c,)).fetchone()
            for k, d, a, b in o.execute("SELECT key, d, regular, direct FROM ter ORDER BY d"):
                ter[k] = [d, a, b]
        for k in ks:
            if k in code:
                x = dict(con.execute("SELECT nav_date, nav FROM fund_nav WHERE code = ?", (code[k],)))
                if o:
                    x.update(o.execute("SELECT d, nav FROM nav WHERE code = ?", (code[k],)))
                if x:
                    out[k] = Line(sorted(x.items()))
    finally:
        if o:
            o.close()
    return out, reg, ter


def nth(n):
    return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def ranks(vals):
    """Best first; equal figures share a rank. None stays None."""
    L = sorted((v for v in vals if v is not None), reverse=True)
    return [None if v is None else L.index(v) + 1 for v in vals]


def xirr(paid, n_paid, dates, end, worth):
    """Yearly rate of equal payments on these dates."""
    lo, hi = -.95, 3.0
    age = [(date.fromisoformat(end) - date.fromisoformat(d)).days / 365 for d in dates]
    for _ in range(70):
        m = (lo + hi) / 2
        if sum(paid * (1 + m) ** a for a in age) > worth:
            hi = m
        else:
            lo = m
    return 100 * m


def month_ends(line, a, b):
    """The last date the series has in each month from a to b."""
    out = {}
    for d in line.d[max(0, bisect_right(line.d, a) - 1):bisect_right(line.d, b)]:
        out[d[:7]] = d
    return [d for m, d in sorted(out.items())]


def risk(L, ix, a, b, daily, years):
    """How rough the ride was from a to b. Needs the whole span."""
    x = L.cut(a, b)
    if L.d[0] > a or len(x.d) < (200 if daily else 11) or L.ret(a, b, years) is None:      # no NAV near one of the two ends: nothing is said rather than a guess
        return None
    y = (date.fromisoformat(b) - date.fromisoformat(x.d[0])).days / 365.25
    r = [q / p - 1 for p, q in zip(x.v, x.v[1:])]
    k = len(r) / y
    vol = st.pstdev(r) * k ** .5
    top, tat, fall = x.v[0], x.d[0], (0, None, None)
    for d, v in zip(x.d, x.v):
        if v >= top:
            top, tat = v, d
        if v / top - 1 < fall[0]:
            fall = (v / top - 1, tat, d)
    back_ = next((d for d, v in zip(x.d, x.v) if fall[2] and d > fall[2] and v >= x.v[x.d.index(fall[1])]), None)
    ret = L.ret(a, b, years) / 100                                             # the same figure as in the tables above it
    out = {"ret": r2(100 * ret), "vol": r2(100 * vol), "fall": r2(100 * fall[0]), "from": T.day(fall[1]) if fall[1] else None, "low": T.day(fall[2]) if fall[2] else None, "back": T.day(back_) if back_ else None, "pay": r2((ret - POLICY["liquid_fund_yield"]) / vol) if vol else None}
    if ix:
        ms = [m for m in month_ends(L, a, b)]
        P_ = [(L.ret(p, q), ix.ret(p, q)) for p, q in zip(ms, ms[1:])]
        P_ = [(f, g) for f, g in P_ if f is not None and g is not None]
        up, dn = [x for x in P_ if x[1] > 0], [x for x in P_ if x[1] < 0]
        mean = lambda L_, i: sum(z[i] for z in L_) / len(L_)
        mb = mean(P_, 1)
        out |= {"beta": r2(sum((f - mean(P_, 0)) * (g - mb) for f, g in P_) / sum((g - mb) ** 2 for _, g in P_)), "up": round(100 * mean(up, 0) / mean(up, 1)) if up else None, "dn": round(100 * mean(dn, 0) / mean(dn, 1)) if dn else None,
                "won": sum(f > g for f, g in P_), "of": len(P_)}
    return out


def stretches(L, ix, a, b):
    """Every one-year stretch ending between a and b: worst, middle, best, and how often it beat the benchmark."""
    out, won, n = [], 0, 0
    for d, v in zip(L.d, L.v):
        if a <= d <= b:
            p = back(date.fromisoformat(d), 12).isoformat()
            x = L.ret(p, d)
            if x is None:
                continue
            out.append(x)
            y = ix.ret(p, d) if ix else None
            if y is not None:
                n += 1
                won += x > y
    if len(out) < 6:
        return None
    s = sorted(out)
    q = lambda f: r2(s[round((len(s) - 1) * f)])
    return {"lo": q(0), "q1": q(.25), "mid": q(.5), "q3": q(.75), "hi": q(1), "now": r2(out[-1]), "n": len(out), "won": round(100 * won / n) if n else None}


def monthly_plan(L, end, years):
    """Rs 10,000 on the same day of every month, up to a month before the end."""
    e, inv = date.fromisoformat(end), []
    for m in range(12 * years, 0, -1):
        x = L.at(back(e, m).isoformat(), 10)
        if not x:
            return None
        inv.append(x)
    worth = sum(10000 * L.at(end)[1] / v for _, v in inv)
    return {"put": 10000 * len(inv), "worth": round(worth), "rate": r2(xirr(10000, len(inv), [back(e, m).isoformat() for m in range(12 * years, 0, -1)], end, worth))}


def gap_story(F, me, L, v, E, span, months):
    """Where a gap to the first fund and to the next one above came from."""
    vals = [f["ret"].get(span) for f in F]
    mine = vals[me]
    if mine is None or sum(x is not None for x in vals) < 2:
        return None
    rk = ranks(vals)
    n = sum(x is not None for x in vals)
    y = YEARS.get(span)
    word = lambda a, b: f"{abs(round(a, 1) - round(b, 1)):.1f} points" + (" a year" if y and y > 1 else "")      # the difference of the two figures as the page prints them
    name = dict((s, w) for s, w, _ in SPANS)[span]
    say = [f"Over {name.lower() if span != 'ytd' else 'this year so far'} it is number {rk[me]} of {n}, with {mine:+.1f}%{' a year' if y and y > 1 else ''}.".replace("-", "−")]
    order = sorted((i for i in range(len(F)) if vals[i] is not None), key=lambda i: -vals[i])
    if rk[me] > 1:
        up = order[order.index(me) - 1]
        say.append(f"The next place up is {F[up]['name']}, {word(vals[up], mine)} ahead.")
        top = order[0]
        if top != up:
            say.append(f"The first is {F[top]['name']}, {word(vals[top], mine)} ahead.")
        d = [(L[F[me]["key"]].ret(a, b, slack=12), L[F[top]["key"]].ret(a, b, slack=12), b) for a, b in zip(months, months[1:])]
        d = sorted(((x - z, b) for x, z, b in d if x is not None and z is not None))
        if len(d) >= 3 and d[0][0] < 0:
            worst = [x for x in d[:3] if x[0] < 0]
            say.append(f"Against {F[top]['name']}, the months that cost most were " + T.joined([f"{T.month(b[:7])} ({x:.1f} points)".replace("-", "−") for x, b in worst]) + f". It did better in {sum(x > 0 for x, _ in d)} of {len(d)} months, the part months at each end included.")
    else:
        dn = order[1]
        say.append(f"The next one is {F[dn]['name']}, {word(mine, vals[dn])} behind.")
    return say


def causes(con, key, F, start, E):
    """span -> rival -> the shares that made the difference to that rival: (your weight - theirs) x (share - benchmark), month by month, added up. Full months with files only."""
    v = R.versus(con, key)
    if not v["found"]:
        return {}
    out, f = {}, {x["key"]: x for x in v["funds"]}
    for s in ("3m", "1y", "3y", "5y"):
        ps = [p for p in v["months"] if p > start.get(s, "9")[:7] and p <= E[:7] and p in v["bench"]["month"]]
        for k in [x["key"] for x in F if x["key"] != key and x["key"] in v["w"]]:
            seq = [v["start"]] + v["months"]
            run = [p for p in ps if all(v["w"][z].get(seq[seq.index(p) - 1]) for z in (key, k)) and all(p in (f[z]["nav"] or {}) for z in (key, k))]
            if len(run) < 2:
                continue
            got = R.total(v, key, run, k)
            avg = lambda z, i: sum(v["w"][z][seq[seq.index(p) - 1]].get(i, 0) for p in run) / len(run)

            def row(i):
                g = 1.0
                for p in run:
                    g *= 1 + (v["r"][p].get(i) or 0) / 100
                return [v["rows"][i][3], v["rows"][i][1], round(got[i] / 100, 2), round(avg(key, i), 1), round(avg(k, i), 1), round(100 * (g - 1))]
            L = sorted(got, key=lambda i: got[i])
            out.setdefault(s, {})[k] = {"from": T.month(run[0]), "to": T.month(run[-1]), "n": len(run), "sum": round(sum(got.values()) / 100, 1), "gap": round(sum(f[key]["nav"][p] - f[k]["nav"][p] for p in run), 1),
                                        "lost": [row(i) for i in L[:5] if got[i] < -5], "won": [row(i) for i in L[::-1][:5] if got[i] > 5]}
    return out


def page(con, key, n=None, e=""):
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False, "why": "Choose a mutual fund at the top of the page, and its rankings appear here."}
    mark = 0
    if DB.exists():                                                            # what is in it, not the file's time: a copy on another machine has another time
        o = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
        mark = (*o.execute("SELECT count(*), max(d) FROM nav").fetchone(), *o.execute("SELECT count(*), max(d) FROM ter").fetchone())
        o.close()
    p = B.mem(("ranks", OWN, key, mark), lambda: _page(con, key))
    if n is None or not p["found"]:
        return p
    return p | {"win": B.mem(("ranks_win", OWN, key, mark, n, e, p["at"]), lambda: window(con, key, n, e, p["at"]))}


def window(con, key, n, e, E):
    """Every fund's return over the months chosen with the slider: to the day if they end now, else between month-ends. Total, never a yearly rate."""
    import span
    ks, only, _ = R.rivals(con, key)
    L = lines_of(con, ks + only)[0]
    if e:
        z = (date(int(e[:4]) + (e[5:] == "12"), int(e[5:]) % 12 + 1, 1) - timedelta(days=1)).isoformat()
        E = min(E, z)
    first = span.first(con, key)
    a = first if not n else (date.fromisoformat(B.back(e, n - 1) + "-01") - timedelta(days=1)).isoformat() if e else back(date.fromisoformat(E), n).isoformat()
    a = max(a, first)
    ix = index_line(con, key)[0]
    ret = {k: r2(L[k].ret(a, E, None, 10)) for k in ks + only if k in L}
    return {"from": T.day(a), "to": T.day(E), "a": a, "z": E, "ret": ret, "bench": r2(ix.ret(a, E, None, 10)) if ix else None}


def _page(con, key):
    ks, only, rule = R.rivals(con, key)
    t, schemes = P.tables(con), B.base(con)["schemes"]
    L, reg, ter = lines_of(con, ks + only)
    ks = [k for k in ks + only if k in L]
    if key not in ks:
        return {"found": False, "why": "AMFI's files hold no NAV that we can tie to this fund by name, so there is nothing to rank."}
    top = max(x.d[-1] for x in L.values())
    year = back(date.fromisoformat(top), 12).isoformat()
    daily = all(len(L[k].cut(max(year, L[k].d[0]), top).d) >= .8 * 245 * min(1, (date.fromisoformat(top) - date.fromisoformat(max(year, L[k].d[0]))).days / 365) for k in ks)
    ix, bname, stand = index_line(con, key)
    if daily:
        E = min(L[k].d[-1] for k in ks if L[k].d[-1] >= (date.fromisoformat(top) - timedelta(days=10)).isoformat())
        ks = [k for k in ks if L[k].d[-1] >= E]
    else:                                                                      # one rule for everyone: the last month-end they all have
        own = {}
        for k in ks:
            ends = {}
            for d, v in zip(L[k].d, L[k].v):
                ends[d[:7]] = (d, v)
            own[k] = z = L[k].d[-1]                                             # a fund whose NAVs stop on the 24th has no month-end for that month, whatever the others have
            L[k] = Line([ends[m] for m in sorted(ends) if m < z[:7] or int(z[8:]) > 27])
        late = (date.fromisoformat(top) - timedelta(days=10)).isoformat()
        ks = [k for k in ks if L[k].d]
        last = min((L[k].d[-1][:7] for k in ks if own[k] >= late), default="")
        for k in ks:
            L[k] = Line([(d, v) for d, v in zip(L[k].d, L[k].v) if d[:7] <= last])
        ks = [k for k in ks if L[k].d and L[k].d[-1][:7] == last]
        if key not in ks:
            return {"found": False, "why": "This fund has no NAV for the last month, so it cannot be ranked beside the others."}
        E = max(L[k].d[-1] for k in ks)                                          # the 28th for one and the 30th for another are the same month-end: each uses its own
    ks = [k for k in ks if L[k].d and L[k].d[0] <= E]                             # a fund whose first NAV came after that day has nothing to rank yet
    if key not in ks:
        return {"found": False, "why": "This fund is too new: its first NAV came after the last day all its rivals have one for."}
    e = date.fromisoformat(E)
    start = {s: (e - timedelta(days=7) if s == "1w" else date(e.year - 1, 12, 31) if s == "ytd" else back(e, m)).isoformat() for s, _, m in SPANS}
    spans = [s for s in SPANS if daily or s[0] != "1w"]
    slack = 10 if daily else 6
    rets = lambda x: {s: r2(x.ret(start[s], E, YEARS.get(s), slack)) for s, _, _ in spans}
    F = []
    for k in ks:
        s, o, x, z = schemes.get(k) or {}, t["official"].get(k) or {}, L[k], P.fund_size(con, k)
        n0 = x.at(E)
        j = bisect_right(x.d, E) - 1
        f = {"key": k, "name": R.short(s.get("name") or o.get("scheme") or k), "full": s.get("name") or o.get("scheme"), "me": k == key, "files": bool(s.get("last")), "nav": n0[1], "on": T.day(n0[0]), "day": r2(100 * (x.v[j] / x.v[j - 1] - 1)) if daily and j else None,
             "reg": [reg[k][1], T.day(reg[k][0])] if reg.get(k) else None, "from": x.d[0], "since": T.day(x.d[0]), "ret": rets(x), "life": r2(x.ret(x.d[0], E, y)) if (y := (e - date.fromisoformat(x.d[0])).days / 365.25) >= 1 else None,
             "risk": {w: risk(x, ix, back(e, m).isoformat(), E, daily, m // 12) for w, m in (("1y", 12), ("3y", 36), ("5y", 60))}, "roll": stretches(x, ix, back(e, 36).isoformat(), E), "plan": {str(y): monthly_plan(x, E, y) for y in (1, 3, 5, 10)},
             "size": z["cr"], "size_on": z["on"], "size_src": z["src"], "ter": ter.get(k) and [T.day(ter[k][0]), ter[k][1], ter[k][2]], "who": [{"name": w["name"], "since": T.month(w["since"]) if w.get("since") else None, "loose": w["loose"]} for w in (t["who"].get(k) or [])[:3]]}
        m = s.get("months") or {}
        ps = sorted(m)
        if ps:
            pos = sorted((w for w, _, _ in B.pos_of(con, k, ps[-1]).values() if w), reverse=True)
            f |= {"shares": len(pos), "top10": r2(sum(pos[:10])), "month": T.month(ps[-1])}
            nv = B.navs(con).get(k) or {}                                      # money in or out: what the size did beyond its own return
            run = [p for p in ps if p >= B.back(ps[-1], 12)]
            if len(run) >= 10 and all(m[p].get("aum") for p in (run[0], run[-1])):
                g, ok, p = 1.0, True, run[0]
                while p < run[-1]:
                    p = B.back(p, -1)
                    ok &= p in nv
                    g *= 1 + nv.get(p, 0)
                if ok:
                    f["flow"] = [round(m[run[-1]]["aum"] - m[run[0]]["aum"] * g), T.month(run[0]), T.month(run[-1])]
        F.append(f)
    me = next(i for i, f in enumerate(F) if f["me"])
    for i, r in enumerate(zip(*[ranks([f["ret"][s] for f in F]) for s, _, _ in spans])):
        F[i]["rank"] = dict(zip([s for s, _, _ in spans], r))
    bench = {"name": bname, "stand": stand, "ret": rets(ix) if ix else {}, "risk": {w: risk(ix, None, back(e, m).isoformat(), E, True, m // 12) for w, m in (("1y", 12), ("3y", 36), ("5y", 60))} if ix else {}, "roll": stretches(ix, None, back(e, 36).isoformat(), E) if ix else None, "plan": {str(y): monthly_plan(ix, E, y) for y in (1, 3, 5, 10)} if ix else {}}
    mid = {s: r2(st.median([f["ret"][s] for f in F if f["ret"][s] is not None])) if sum(f["ret"][s] is not None for f in F) > 2 else None for s, _, _ in spans}

    ends = month_ends(L[key], L[key].d[0], E)
    hist = {}
    for w, m in (("3m", 3), ("1y", 12), ("3y", 36)):                           # the rank as it stood at every month-end
        G = {"d": [], "r": [[] for _ in F], "v": [[] for _ in F], "n": []}
        for d in ends:
            a = back(date.fromisoformat(d), m).isoformat()
            v = [r2(L[f["key"]].ret(a, d, m / 12 if m > 12 else None, slack)) for f in F]
            k = sum(x is not None for x in v)
            if v[me] is None or k < 3:
                if G["d"]:
                    break
                continue
            G["d"].append(d)
            G["n"].append(k)
            for i, x in enumerate(ranks(v)):
                G["r"][i].append(x)
                G["v"][i].append(v[i])
        if len(G["d"]) > 2:
            hist[w] = G

    def table(cuts):
        """[(label, a, b)] -> rows of returns with ranks, the benchmark and the count, for the spans in which at least two funds ran the whole way."""
        out = []
        for name, a, b in cuts:
            v = [r2(L[f["key"]].ret(a, b, slack=slack)) if L[f["key"]].d[0] <= a else None for f in F]
            if v[me] is not None and sum(x is not None for x in v) >= 2:
                out.append({"name": name, "v": v, "r": ranks(v), "b": r2(ix.ret(a, b)) if ix else None})
        return out
    ys = [(str(y), f"{y - 1}-12-31", min(f"{y}-12-31", E)) for y in range(int(L[key].d[0][:4]) + 1, e.year + 1)]
    q0, qs = date(e.year, 3 * ((e.month - 1) // 3) + 1, 1), []
    for _ in range(12):
        a, b = q0 - timedelta(days=1), min(back(q0, -3) - timedelta(days=1), e)
        qs.append((f"{q0:%b} to {b:%b %Y}", a.isoformat(), b.isoformat()))
        q0 = back(q0, 3)
    ms = [(T.month(b[:7]), a, b) for a, b in zip(ends, ends[1:])][-12:]
    parts = {"years": table(ys)[::-1], "quarters": table(qs), "months": table(ms)[::-1]}

    say = {}
    for s in ("3m", "1y", "3y", "5y"):
        a = start.get(s)
        g = gap_story(F, me, L, None, E, s, [a, *[d for d in ends if a < d]])
        if g:
            say[s] = g
    why = causes(con, key, F, start, E)
    week = back(e, 36).isoformat()                                             # the drawing: every day for three years, one day a week before that
    axis = [d for j, d in enumerate(L[key].d) if d <= E and (not daily or d >= week or date.fromisoformat(d).isocalendar()[1] != date.fromisoformat(L[key].d[min(j + 1, len(L[key].d) - 1)]).isocalendar()[1])]
    draw = lambda x, slack_: [None if x.d[0] > d else (lambda z: None if not z else float(f"{z[1]:.6g}"))(x.at(d, slack_)) for d in axis]
    q = lambda site, f: "https://www.google.com/search?q=" + quote_plus(f"site:{site} {f['full']} direct growth NAV")
    return {"found": True, "key": key, "name": F[me]["name"], "full": F[me]["full"], "rule": rule, "daily": daily, "on": T.day(E), "at": E, "spans": [[s, w] for s, w, _ in spans], "start": {s: T.day(start[s]) for s, _, _ in spans}, "funds": F, "me": me, "bench": bench, "mid": mid, "hist": hist, "parts": parts, "say": say, "why": why,
            "x": axis, "y": [draw(L[f["key"]], 12 if daily else 45) for f in F], "b": draw(ix, 12) if ix else None, "safe": round(100 * POLICY["liquid_fund_yield"], 2),
            "sites": [[w, [[f["name"], q(d, f)] for f in F]] for w, d in (("Moneycontrol", "moneycontrol.com"), ("Value Research", "valueresearchonline.com"), ("Morningstar India", "morningstar.in"))],
            "src": [["NAVs", f"AMFI, direct plan, growth option, to {T.day(E)}", "https://www.amfiindia.com/net-asset-value", "filed"], ["Benchmark", f"{stand or bname}: NSE's daily close with the index's own dividend yield added", "https://www.nseindia.com/all-reports", "ours"],
                    ["Fund size", "Each fund house's month-end portfolio file; AMFI's table for a fund without one", None, "filed"], ["Official returns", f"AMFI's performance tables, {T.day(t['as_of'])}" if t.get("as_of") else "AMFI's performance tables", "https://www.amfiindia.com/otherdata/fund-performance", "filed"],
                    ["Expense ratios", "AMFI, as each fund house files them", "https://www.amfiindia.com/ter-of-mf-schemes", "filed"], ["Holdings and managers", "the fund houses' own monthly files", None, "filed"]]}


def _selftest(con=None):
    assert ranks([3, None, 5, 3]) == [2, None, 1, 2] and back(date(2026, 12, 31), 6) == date(2026, 6, 30)
    x = Line([("2025-01-01", 100.0), ("2025-07-01", 110.0), ("2026-01-01", 121.0)])
    assert abs(x.ret("2025-01-01", "2026-01-01") - 21) < 1e-9 and x.ret("2024-12-01", "2026-01-01") is None and x.at("2025-07-05") == ("2025-07-01", 110.0) and x.at("2025-08-01") is None
    assert abs(xirr(100, 2, ["2025-01-01", "2025-01-01"], "2026-01-01", 220) - 10) < .01
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    key = "s-uti-utitransportationandlogistics"
    r = page(con, key)
    if not r["found"]:
        return print("ranks: no fund of the category here")
    t, worst, wb = P.tables(con)["official"], 0, 0
    L, _, _ = lines_of(con, [f["key"] for f in r["funds"]])
    ix = index_line(con, key)[0]
    for f in r["funds"]:                                                       # the same returns as AMFI's own table, on AMFI's day
        o = t.get(f["key"]) or {}
        for y in (1, 3, 5, 10):
            a = o.get(f"direct_{y}y")
            if a is not None and r["daily"]:
                worst = max(worst, abs(L[f["key"]].ret(back(date.fromisoformat(o["as_of"]), 12 * y).isoformat(), o["as_of"], y) - a))
    o = t[key]
    for y in (1, 3):
        wb = max(wb, abs(ix.ret(back(date.fromisoformat(o["as_of"]), 12 * y).isoformat(), o["as_of"], y) - o[f"bench_{y}y"]))
    assert worst < .1 and wb < .15, (worst, wb)
    n = len(r["funds"])
    assert all(abs(f["risk"][w]["ret"] - f["ret"][w]) < .02 for f in r["funds"] for w in ("1y", "3y", "5y") if f["risk"][w])
    for n_, e_ in ((0, ""), (36, ""), (1, ""), (0, "2024-02"), (12, "2024-02"), (120, "")):      # every span the slider can ask for, "All" among them
        w = page(con, key, n_, e_)["win"]
        assert w["a"] < w["z"] and date.fromisoformat(w["a"]) and w["ret"][key] is not None, (n_, e_, w)
    for s, z in r["why"].items():                                              # the shares must explain most of the gap between the two NAVs, or the list is not worth reading
        for k, x in z.items():
            assert x["lost"] and x["won"] and abs(x["sum"] - x["gap"]) < 1.5 + .5 * x["n"], (s, k, x["sum"], x["gap"], x["n"])
    for s, _ in r["spans"]:
        k = sorted(f["rank"][s] for f in r["funds"] if f["rank"][s])
        assert not k or k[0] == 1 and k[-1] <= n
        assert not s.endswith("y") or all((f["ret"][s] is None) == (f["from"] > back(date.fromisoformat(r["at"]), 12 * YEARS[s]).isoformat()) for f in r["funds"]), s
    assert len(r["x"]) == len(r["y"][0]) == len(r["b"]) and r["y"][r["me"]][-1] == float(f"{r['funds'][r['me']]['nav']:.6g}")
    other = next(k for k in B.base(con)["schemes"] if k.startswith("s-hdfc-") and "flexi" in k)
    z = page(con, other)
    assert z["found"] and (z["daily"] or z["at"][8:] >= "27"), (z.get("why"), z.get("at"))
    print(f"ranks selftest ok: {n} funds to {r['on']}, {worst:.2f} points off AMFI at most, benchmark {wb:.2f}; month-end basis for {z['name']}: {not z['daily']}")


if __name__ == "__main__":
    _selftest()
