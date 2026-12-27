"""Before a buy or a sell: the gates, what rival funds did and what followed, points for and against, and a rating anyone can take apart.

Also share A against share B, and the later result of decisions the reader wrote down (the journal itself stays in the browser).
The rating sums visible parts with weights we chose. It says how the evidence leans, never what to do, and a failed gate comes before any rating.
Costs: 22.2 bp a round trip in cash shares plus assumed slippage by how easily the share trades. Nothing here is a test and no other part reads it.
"""
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import desk as D                                                               # noqa: E402
import explore as E                                                            # noqa: E402
import factors as F                                                            # noqa: E402
import mandate as MD                                                           # noqa: E402
import pm                                                                      # noqa: E402
import model as M                                                              # noqa: E402
import tech as C                                                               # noqa: E402
import today as T                                                              # noqa: E402
from core.costs import ROUND_TRIP_BP                                           # noqa: E402

PARTS = {"business": ("The business and its price", 35), "fit": ("Fit with the portfolio", 20), "rivals": ("What rival funds do", 15), "chart": ("The chart", 15), "drivers": ("Outside drivers", 15)}      # judgement
clip = lambda x, a=0, b=100: max(a, min(b, x))
r1, r2 = pm.r1, pm.r2
STCG, LTCG = 20, 12.5


def slip(cr):
    """Assumed slippage one way in bp, by the share's daily delivery in Rs crore (the policy's own buckets, not yet measured)."""
    return 20 if not cr or cr < 35 else 10 if cr < 100 else 5


def mkt(con, p):
    """Nifty 500 price return from the end of month p to the end of the next."""
    a, b = B.month_end(con, p), B.month_end(con, B.back(p, -1))
    s = B.mem(("ixd", "Nifty 500"), lambda: dict(con.execute("SELECT date, close FROM index_daily WHERE index_name = 'Nifty 500' AND date >= '2018-12-01'")))
    return s[b] / s[a] - 1 if a and b else None


# ---------- rivals ----------
def rivals(con, key, n=12):
    """The funds a manager is measured against: same official category; for theme funds, the closest books by shares held."""
    def build():
        t, b, ks = pm.tables(con), B.base(con)["schemes"], pm.members(con, key)
        w = (pm.unit(con, key) or {}).get("w") or {}
        cat = (t["bench"].get(ks[0]) or {}).get("category") if ks else None
        out = []
        for k, s in b.items():
            if k in ks or not s["live"] or s["passive"] or s["kind"] not in ("Equity", "Hybrid"):
                continue
            c = (t["bench"].get(k) or {}).get("category")
            free = pm.theme(cat)
            if cat and not free and c != cat:
                continue
            x = B.book(con, [k], None)["w"]
            if len(x) < 8:
                continue
            m = B.meet(w, x) if w else 0
            out.append((m if free or not cat else (s["months"][s["last"]]["aum"] or 0) ** .5 / 10 + m, k, round(m)))
        out.sort(reverse=True)
        return [(k, m) for _, k, m in out[:n]]
    return B.mem(("rivals", key), build)


def path(con, isin):
    """scheme key -> {month: (shares on today's count, weight %, value)} for one share, every active scheme."""
    def build():
        b = B.base(con)["schemes"]
        key = {(s["house"], m["scheme"]): k for k, s in b.items() for m in s["months"].values()}
        raw = defaultdict(dict)
        for h, s, p, q, w, v in con.execute("SELECT house, scheme, period, quantity, weight_pct, value_cr FROM fund_position WHERE isin = ? AND superseded_by IS NULL", (isin,)):
            k = key.get((h, s))
            if k and not b[k]["passive"] and b[k]["kind"] == "Equity":
                raw[k][p] = [q or 0, w or 0, v or 0]
        ps = sorted({p for v in raw.values() for p in v})
        fac, f = {}, 1.0
        for a, z in reversed(list(zip(ps, ps[1:]))):                            # shares before a split are restated on today's count
            fac[z] = f
            f *= B.split_factor(con, a, z).get(isin, 1)
        if ps:
            fac[ps[0]] = f
            for v in raw.values():
                for p in v:
                    v[p][0] *= fac.get(p, 1)
        return dict(raw)
    return B.mem(("path", isin), build)


def crowd(con, isin):
    """Month by month: how many active schemes bought or sold, the net money, and what the share then did against the Nifty 500."""
    b, pa = B.base(con)["schemes"], path(con, isin)
    ps = sorted({p for s in b.values() for p in s["months"]})
    out = []
    for p in ps[1:]:
        q = B.back(p)
        if q not in ps:
            continue
        buy = sell = 0
        net = 0.0
        for k, v in pa.items():
            if p not in b[k]["months"] or q not in b[k]["months"]:
                continue
            a, c = v.get(q, [0, 0, 0]), v.get(p, [0, 0, 0])
            if not a[0] and not c[0]:
                continue
            ch = c[0] / a[0] - 1 if a[0] else 1
            px = c[2] / c[0] if c[0] else a[2] / a[0] if a[0] else 0
            net += (c[0] - a[0]) * px
            buy += ch > B.STILL; sell += ch < -B.STILL
        def after(n):
            x = y = 1.0
            for j in range(n):
                m = B.back(p, -j)
                r, i = pm.rets(con, m).get(isin), mkt(con, m)
                if r is None or i is None or B.back(m, -1) >= T.now().date().isoformat()[:7]:
                    return None
                x *= 1 + r; y *= 1 + i
            return r1(100 * (x / y - 1))
        out.append({"month": T.month(p), "buy": buy, "sell": sell, "net": round(net), "a1": after(1), "a3": after(3)})
    return out


def rival_rows(con, key, isin):
    b, t, pa = B.base(con)["schemes"], pm.tables(con), path(con, isin)
    out = []
    for k, m in rivals(con, key):
        s, v = b[k], pa.get(k, {})
        ps = [p for p in sorted(s["months"]) if p >= B.back(s["last"], 3)]
        now, was = v.get(s["last"]), v.get(ps[0]) if ps else None
        held = sorted(v)
        what = "Does not hold it" if not now and not was else "Sold out" if not now else "New" if not was else "Bought more" if now[0] > was[0] * 1.02 else "Sold some" if now[0] < was[0] * .98 else "No change"
        first = None
        if now:
            run = s["last"]
            while B.back(run) in v or (B.back(run) not in s["months"] and B.back(run, 2) in v):
                run = B.back(run) if B.back(run) in v else B.back(run, 2)
            first = run
        n, dn = B.counts(con, [k]).get(isin, (0, 0))
        rel = None
        if first and first < s["last"]:
            x = y = 1.0
            p = first
            while p < s["last"]:
                r, i = pm.rets(con, p).get(isin), mkt(con, p)
                if r is not None and i is not None:
                    x *= 1 + r; y *= 1 + i
                p = B.back(p, -1)
            rel = r1(100 * (x / y - 1))
        o = t["official"].get(k) or {}
        out.append({"key": k, "n": n, "dn": dn, "name": s["name"], "house": s["house_name"], "who": ", ".join(x["name"] for x in t["who"].get(k, [])[:2]), "what": what, "w": r2(now[1]) if now else 0, "since": T.month(first) if first else None, "start": first == min(s["months"]) if first else False, "rel": rel,
                    "y1": r1(o.get("direct_1y")), "gap": r1(o["direct_1y"] - o["bench_1y"]) if o.get("direct_1y") is not None and o.get("bench_1y") is not None else None, "common": m})
    return out


# ---------- gates ----------
def gates(con, isin, side, crore=0):
    """Hard stops first. Each fails closed: not known counts as not passed."""
    f, out = B.facts(con)[isin], []
    add = lambda name, ok, text: out.append({"name": name, "ok": ok, "text": text})
    ok = f["ours"] and D.cleared(con)(isin)
    add("Compliance", ok, "On the cleared list." if ok else "Not on the cleared list, so nobody may act on it until compliance clears it by hand.")
    d, tier, asm = D.delivery(con).get(isin, (None, None, None))
    add("Easy enough to trade", bool(d and d >= B.FLOOR), f"About ₹{d:,.0f} crore changes hands a day; the policy asks for ₹{B.FLOOR} crore." if d else "Daily delivery is not known.")
    if crore:
        n = crore / (d * pm.SPEED) if d else None
        add("Size against the market", bool(n and n <= 10), f"₹{crore:,.0f} crore would take about {n:.1f} days at a fifth of normal delivery." if n else "Cannot be worked out without delivery data.")
    if side == "buy":
        add("Exchange watch list", asm == "none" if asm else None, "Not on NSE's extra surveillance list." if asm == "none" else f"On NSE's surveillance list ({T.clean(asm)})." if asm else "Not checked by us.")
        p = con.execute("SELECT pct_promoter_shares_pledged FROM pledge_snapshot WHERE isin = ? ORDER BY announced_at DESC LIMIT 1", (isin,)).fetchone()
        add("Promoter pledge", p[0] <= 10 if p and p[0] is not None else None,          # not known still stops a purchase
             f"{p[0]:.1f}% of promoter shares are pledged." if p and p[0] is not None else "Pledge figures are not published for it, which is not the same as no pledge.")
        n = T.one(con, "SELECT count(*) FROM disclosure_gap d JOIN operator_label o ON o.row_key = 'gap:' || d.gap_id WHERE d.isin = ? AND lower(o.label) IN ('real', 'y', 'yes')", isin) or 0
        out.append(M.gate(con, isin))
        add("Disclosure", not n, f"{n} confirmed gap{'s' if n > 1 else ''} in what it tells investors." if n else "No confirmed gap in what it tells investors.")
    return out


# ---------- the parts of the rating ----------
def business(con, isin):
    v = con.execute("SELECT pe, peer_pe, implied_g_12, sales_cagr_5y, netdebt_ebitda, roce, peer_roce FROM valuation_snapshot WHERE isin = ?", (isin,)).fetchone()
    q, s, pro, con_ = F.growth(con, isin), [], [], []
    if v:
        pe, peer, imp, cagr, debt, roce, proce = v
        if pe and peer:
            x = pe / peer
            s.append(clip(50 + 50 * (1 - x)))
            if x < .85:
                pro.append((2, "Cheaper than its industry", f"{pe:.0f} times earnings against {peer:.0f} for the middle company."))
            elif x > 1.25:
                con_.append((2 if x < 1.8 else 3, "Dearer than its industry", f"{pe:.0f} times earnings against {peer:.0f} for the middle company."))
        if imp is not None and cagr is not None:
            g = 100 * (cagr - imp)
            s.append(clip(50 + 2 * g))
            (pro if g > 5 else con_).append((2, "Price asks for less than it has delivered" if g > 5 else "Price asks for more than it has delivered", f"The price needs {100 * imp:.0f}% growth a year; sales grew {100 * cagr:.0f}% a year over five years.")) if abs(g) > 5 else None
        if roce is not None:
            s.append(clip(10 + 2.5 * roce))
            if roce >= 20:
                pro.append((2, "Earns well on its capital", f"Return on capital {roce:.0f}%."))
            elif roce < 10:
                con_.append((2, "Earns little on its capital", f"Return on capital {roce:.0f}%."))
        if debt is not None and D.sectors(con).get(isin) != "Financials":
            s.append(clip(70 - 11 * max(0, debt)))
            if debt > 3:
                con_.append((2, "Heavy debt", f"Debt is {debt:.1f} times yearly operating profit."))
    if q:
        s.append(clip(35 + 1.6 * q["yoy"]))
        if q["yoy"] >= 15:
            pro.append((3 if q["yoy"] >= 25 else 2, "Growing fast", f"Revenue up {q['yoy']:.0f}% in the quarter to {q['period']}."))
        elif q["yoy"] < 3:
            con_.append((3 if q["yoy"] < -5 else 2, "Not growing" if q["yoy"] > -3 else "Shrinking", f"Revenue {q['yoy']:+.0f}% in the quarter to {q['period']}."))
    return (round(st.mean(s)), len(s) / 5) if s else (None, 0), pro, con_


def traded(u, isin, side, pct):
    """Weights of the shares after buying or selling pct % of the whole fund; the rest moves in proportion."""
    w, pct = u["w"], pct / (u.get("nav") or 1)
    have = w.get(isin, 0)
    if side == "buy":
        new = {i: x * (1 - pct / 100) for i, x in w.items()}
        new[isin] = new.get(isin, 0) + pct
        return new
    pct = min(pct, have)
    new = {i: x * 100 / (100 - pct) if pct < 100 else x for i, x in w.items()}
    new[isin] = (have - pct) * 100 / (100 - pct) if pct < 100 else 0
    return new


def fit(con, isin, u, side, pct):
    """What a trade of pct % of the fund does to distance from the benchmark and to sector tilts."""
    if not u:
        return (None, 0), [], [], None
    f, w, b, pro, con_ = B.facts(con), dict(u["w"]), u["b"], [], []
    nav = u.get("nav") or 1                                                   # w holds shares of the money in shares; what the page prints is of the whole fund
    have = pm.filed(u).get(isin, 0)
    pct = min(pct, have) if side == "sell" else pct
    new = traded(u, isin, side, pct)
    a, z = pm.te_split(con, w, b), pm.te_split(con, new, b)
    sec = f[isin]["sector"]
    gap = lambda x: nav * sum(v for i, v in x.items() if i in f and f[i]["sector"] == sec) - sum(v for i, v in b.items() if i in f and f[i]["sector"] == sec)
    g0, g1 = gap(w), gap(new)
    d = f[isin].get("delivery")
    cr = pct / 100 * sum(u["val"].values()) / nav if u["val"] else None
    days = cr / (d * pm.SPEED) if cr and d else None
    out = {"pct": r2(pct), "crore": round(cr) if cr else None, "days": r1(days), "te0": a and a["te"], "te1": z and z["te"], "w0": r2(have), "w1": r2(nav * new.get(isin, 0)), "b": r2(b.get(isin, 0)), "a0": r2(have - b.get(isin, 0)), "a1": r2(nav * new.get(isin, 0) - b.get(isin, 0)), "sector": sec, "s0": r1(g0), "s1": r1(g1), "name": u["name"], "bench": u["bench"]["name"]}
    s = 50
    if a and z:
        dte = z["te"] - a["te"] if abs(z["te"] - a["te"]) >= .05 else 0
        s -= 60 * dte
        if dte <= -.05:
            pro.append((1, "Brings the fund closer to its benchmark", f"Expected straying goes from {a['te']:.1f} to {z['te']:.1f} points a year."))
        elif dte >= .15:
            con_.append((1, "Takes the fund further from its benchmark", f"Expected straying goes from {a['te']:.1f} to {z['te']:.1f} points a year."))
    if abs(g1) > abs(g0) and abs(g1) > 5:
        s -= 15
        con_.append((2, f"Adds to a large {'over' if g1 > 0 else 'under'}weight", f"{sec} goes from {g0:+.1f} to {g1:+.1f} points against the benchmark."))
    elif abs(g1) < abs(g0) and abs(g0) > 3:
        s += 10
        pro.append((1, f"Narrows a large {'over' if g0 > 0 else 'under'}weight", f"{sec} goes from {g0:+.1f} to {g1:+.1f} points against the benchmark."))
    if days and days > 5:
        s -= min(25, 2 * days)
        con_.append((3 if days > 15 else 2, "Slow to trade", f"About {days:.0f} days at a fifth of normal delivery."))
    return (round(clip(s)), 1), pro, con_, out


def rival_part(con, isin):
    r = B.flows(con)["rows"].get(isin, {"buy": 0, "sell": 0, "net": 0, "new": 0, "gone": 0})
    n, pro, con_ = r["buy"] + r["sell"], [], []
    s = 100 * (r["buy"] + 3) / (n + 6)
    m = T.month(B.flows(con)["month"])
    if n >= 5 and max(r["buy"], r["sell"]) >= 1.4 * min(r["buy"], r["sell"]) and (r["buy"] > r["sell"]) != (r["net"] > 0):
        con_.append((1, "Funds are split", f"In {m}, {r['buy']} schemes bought and {r['sell']} sold, yet the money went the other way: net ₹{abs(r['net']):,.0f} crore {'bought' if r['net'] > 0 else 'sold'}."))
        s = 50
    elif n >= 5 and r["buy"] >= 1.4 * r["sell"]:
        pro.append((2, "Funds are buying", f"In {m}, {r['buy']} schemes bought and {r['sell']} sold, net ₹{abs(r['net']):,.0f} crore {'bought' if r['net'] > 0 else 'sold'}."))
    elif n >= 5 and r["sell"] >= 1.4 * r["buy"]:
        con_.append((2, "Funds are selling", f"In {m}, {r['sell']} schemes sold and {r['buy']} bought, net ₹{abs(r['net']):,.0f} crore {'bought' if r['net'] > 0 else 'sold'}."))
    own = 100 * B.flows(con)["own"].get(isin, 0) / (B.flows(con)["schemes"] or 1)
    if own > 40:
        con_.append((1, "Crowded", f"{own:.0f}% of active schemes already hold it."))
    return (round(s), 1 if n >= 5 else .4), pro, con_


def chart_part(con, isin):
    """Worked out for every share by the nightly preparation; only the marks are kept, not the price history behind them."""
    return B.mem(("chartmark", isin), lambda: _chart_part(con, isin))


def _chart_part(con, isin):
    r = B.STORE["now"].get(("tech", isin)) or C.read(con, isin)
    if not r:
        return (None, 0), [], [], None
    sc, _ = C.score(r)
    k, title, why = C.stage(r)
    pro, con_ = [], []
    if k == "up":
        pro.append((2, "The trend is up", why))
    elif k in ("down", "top"):
        con_.append((2, "The trend is down" if k == "down" else "The trend is fading", why))
    for x in C.setup(r):
        if x["tone"] == "good":
            pro.append((1, x["name"], x["text"]))
        elif x["tone"] == "bad" or x["tone"] == "hot":
            con_.append((1, x["name"], x["text"]))
    return (sc, 1), pro, con_, {"score": sc, "stage": title}


def driver_part(con, isin):
    sg, st_ = F.signs(con).get(isin), F.now_of(con)
    if not sg:
        return (None, 0), [], []
    pro, con_, a, t = [], [], 0, 0
    for k, e in sg.items():
        if st_[k]["sign"] is None or not e["dir"]:
            continue
        p = st_[k]["sign"] * e["dir"]
        a += p * e["mag"]; t += e["mag"]
        if p and st_[k]["big"]:
            (pro if p > 0 else con_).append((2 if e["ev"] == "Filed" else 1, f"{E.D[k][0]} is {'helping' if p > 0 else 'hurting'}", f"{st_[k]['text']}. {e['why']}." + ("" if e["ev"] == "Filed" else " A textbook link.")))
    return (round(clip(50 + 35 * a / t)), .7) if t else (None, 0), pro, con_


def marks(con, isin, u, side="buy", pct=1.0):
    """The five parts for one share, each 0-100 as seen by a buyer, with the points behind them."""
    out, pro, con_ = {}, [], []
    out["business"], a, b = business(con, isin); pro += [("business", *x) for x in a]; con_ += [("business", *x) for x in b]
    out["rivals"], a, b = rival_part(con, isin); pro += [("rivals", *x) for x in a]; con_ += [("rivals", *x) for x in b]
    out["chart"], a, b, ch = chart_part(con, isin); pro += [("chart", *x) for x in a]; con_ += [("chart", *x) for x in b]
    out["drivers"], a, b = driver_part(con, isin); pro += [("drivers", *x) for x in a]; con_ += [("drivers", *x) for x in b]
    mp = M.point(con, isin)          # named among the points, never added to the rating: the model uses the same price and growth figures
    if mp:
        (pro if mp[0] else con_).append(("model", *mp[1:]))
    if side == "sell":
        pro, con_ = con_, pro
        out = {k: (None if s is None else 100 - s, c) for k, (s, c) in out.items()}
    out["fit"], a, b, wi = fit(con, isin, u, side, pct); pro += [("fit", *x) for x in a]; con_ += [("fit", *x) for x in b]
    have = {k: v for k, v in out.items() if v[0] is not None}
    tw = sum(PARTS[k][1] for k in have)
    total = round(sum(v[0] * PARTS[k][1] for k, v in have.items()) / tw) if tw else None
    known = sum(PARTS[k][1] * v[1] for k, v in have.items()) / 100
    point = lambda L: [{"part": PARTS[k][0] if k in PARTS else "Our model", "size": n, "name": a, "text": b} for k, n, a, b in sorted(L, key=lambda x: -x[1])]
    return {"total": total, "known": round(100 * known), "parts": [{"key": k, "name": PARTS[k][0], "weight": PARTS[k][1], "value": out[k][0]} for k in PARTS], "pros": point(pro), "cons": point(con_), "chart": ch, "whatif": wi}


def trade(con, isin, side="buy", key=None, picks=None, pct=1.0):
    """One share, one side, one fund."""
    B.fresh(con)
    f = B.facts(con).get(isin)
    if not f:
        return {"found": False, "error": "We hold no data on this share."}
    u = pm.unit(con, key, picks) if key else None
    m = marks(con, isin, u, side, pct)
    cr = (m["whatif"] or {}).get("crore") or 0
    g = gates(con, isin, side, cr)
    if u:
        g[1:1] = MD.after(con, u, isin, side, traded(u, isin, side, pct), cr)
    stop = [x["name"] for x in g if not x["ok"]]
    t = m["total"]
    word = "Not enough evidence" if t is None else f"Evidence leans {'for' if t >= 60 else 'against' if t < 45 else 'neither way on'} {'buying' if side == 'buy' else 'selling'}"
    conf = "High" if m["known"] >= 85 and t is not None and abs(t - 50) >= 18 else "Medium" if m["known"] >= 65 and t is not None and abs(t - 50) >= 8 else "Low"
    h = crowd(con, isin)
    same = [x for x in h if (x["buy"] > x["sell"]) == (side == "buy") and x["buy"] + x["sell"] >= 5 and x["buy"] != x["sell"]]
    a3 = [x["a3"] for x in same if x["a3"] is not None]
    a1 = [x["a1"] for x in same if x["a1"] is not None]
    cost = ROUND_TRIP_BP["delivery"]["bp"] + 2 * slip(f["delivery"])
    who = u["key"] if u else None
    ev = F.dates(con, isin)
    warn = next((f"{x} on {T.day(d)}." for d, x in ev if (__import__('datetime').date.fromisoformat(d) - T.now().date()).days <= 15), None)
    v = lambda L: f"{len(L)} earlier month{'s' if len(L) != 1 else ''} like this; the share then {'beat' if st.median(L) > 0 else 'lagged'} the Nifty 500 by {abs(st.median(L)):.1f} points in the middle case, and beat it in {sum(x > 0 for x in L)}"
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "name": f["name"], "sector": f["sector"], "side": side, "word": word, "rating": t, "confidence": conf, "known": m["known"], "gates": g, "stop": stop, "parts": m["parts"], "pros": m["pros"], "cons": m["cons"], "whatif": m["whatif"], "chart": m["chart"],
           "rivals": rival_rows(con, key, isin) if u and u["ks"] else [], "crowd": h[::-1], "after": (f"When more funds {'bought' if side == 'buy' else 'sold'} than {'sold' if side == 'buy' else 'bought'} it: over three months, " + v(a3) + ". Too few months to lean on.") if len(a3) >= 3 else "Too few earlier months to say what usually followed.",
           "a1": len(a1), "cost": {"bp": round(cost, 1), "text": f"A round trip costs about {cost / 100:.2f}% ({ROUND_TRIP_BP['delivery']['bp']}bp in taxes and charges, {2 * slip(f['delivery'])}bp assumed slippage), so the idea has to beat the index by more than that." +
                                                               (f" In your own account a gain is also taxed: {STCG}% within a year, {LTCG}% after." if who == "me" or not who else " A mutual fund pays no tax on its own gains; its investors do.")},
           "soon": warn, "events": [{"on": T.day(d), "text": x} for d, x in ev],
           "asks": asks(m, side, f), "notes": ["The rating adds five parts with weights we chose. It says how the evidence leans; it is not advice and not a forecast.", "Fund files show month ends and arrive up to ten days late, so a rival may already have changed its mind.",
                                               "A failed gate stops the trade whatever the rating says.", "Our model's view is named among the points and can stop a purchase. It is not added to the rating, because it uses the same price and growth figures."]}
    T.assert_plain(out, skip=B.SKIP + ("key", "side"))
    return out


def asks(m, side, f):
    """Pre-mortem prompts built from the weak points of this very case."""
    out = [f"It is a year from now and {'buying' if side == 'buy' else 'selling'} {f['symbol']} was a mistake. What happened?"]
    out += [f"What if \"{x['name'].lower() if not x['name'][:2].isupper() else x['name']}\" gets worse?" for x in m["cons"][:2]]
    out.append("Which number, published when, would prove you wrong?")
    return out


def compare(con, a, b, key=None, picks=None, pct=1.0, side="ab"):
    """Share A against share B, both seen as a buy for the same portfolio."""
    B.fresh(con)
    f = B.facts(con)
    if a not in f or b not in f or a == b:
        return {"found": False, "error": "Pick two different shares."}
    u = pm.unit(con, key, picks) if key else None
    X = [marks(con, i, u, "buy", pct) for i in (a, b)]
    G = [gates(con, i, "buy", (x["whatif"] or {}).get("crore") or 0) for i, x in zip((a, b), X)]
    if u:
        for i, x, g in zip((a, b), X, G):
            g[1:1] = MD.after(con, u, i, "buy", traded(u, i, "buy", pct), (x["whatif"] or {}).get("crore") or 0)
    bad = [[g["name"] for g in q if not g["ok"]] for q in G]
    sa, sb = f[a]["symbol"], f[b]["symbol"]
    ta, tb = X[0]["total"], X[1]["total"]
    dif = (ta or 0) - (tb or 0)
    lead, li = (sa, 0) if dif >= 0 else (sb, 1)
    stage = X[li]["chart"] and X[li]["chart"]["stage"] in ("Downtrend", "Losing its trend")
    if ta is None or tb is None:
        o, why = "Defer", "One of the two has too little data to rate."
    elif bad[0] and bad[1]:
        o, why = "Neither yet", "Neither share is on the cleared list, and nobody may act on a share until compliance clears it." if bad[0] == bad[1] == ["Compliance"] else f"Both stop at a gate: {sa} on {T.joined([x.lower() for x in bad[0]])}, {sb} on {T.joined([x.lower() for x in bad[1]])}."
    elif bad[0] or bad[1]:
        k = 1 if bad[0] else 0
        o, why = (f"Prefer {(sa, sb)[k]}" if X[k]["total"] >= 50 else "Defer"), f"{(sa, sb)[1 - k]} stops at a gate ({T.joined([x.lower() for x in bad[1 - k]])})." + ("" if X[k]["total"] >= 50 else f" {(sa, sb)[k]} passes, but its own evidence is weak.")
    elif max(ta, tb) < 45:
        o, why = "Neither", "The evidence leans against both."
    elif abs(dif) < 6:
        o, why = "Defer", f"Only {abs(dif)} points apart, which is inside the noise of a rating like this."
    elif stage:
        o, why = "Stage entry", f"{lead} leads by {abs(dif)} points, but its chart is weak. Start small and add only if the trend turns."
    else:
        o, why = f"Prefer {lead}", f"{lead} leads by {abs(dif)} points across the five parts."
    under = None
    if bad[0] and bad[1] and ta is not None and tb is not None:
        under = f"On the evidence alone it leans to {lead}, {max(ta, tb)} against {min(ta, tb)}." if abs(dif) >= 6 else f"On the evidence alone they are level, {ta} against {tb}."
    kn = min(X[0]["known"], X[1]["known"])
    conf = "High" if kn >= 85 and abs(dif) >= 18 else "Medium" if kn >= 65 and abs(dif) >= 10 else "Low"
    va, vb = (con.execute("SELECT price, mcap_cr, pe, peer_pe, pb, ev_ebitda, roce, roe, netdebt_ebitda, implied_g_12, sales_cagr_5y FROM valuation_snapshot WHERE isin = ?", (i,)).fetchone() or (None,) * 11 for i in (a, b))
    ga, gb = F.growth(con, a), F.growth(con, b)
    ra, rb = (B.mem(("tech", i), lambda i=i: C.read(con, i)) for i in (a, b))
    lines = []
    def ln(name, x, y, fmt, hi=None):
        if x is None and y is None:
            return
        w = None if hi is None or x is None or y is None or abs(x - y) < 1e-9 else (0 if (x > y) == hi else 1)
        lines.append({"name": name, "a": "Not known" if x is None else fmt(x), "b": "Not known" if y is None else fmt(y), "win": w})
    z = lambda v, k, m=1: None if v[k] is None else v[k] * m
    ln("Market value", z(va, 1), z(vb, 1), T.money); ln("Price to earnings", z(va, 2), z(vb, 2), lambda v: f"{v:.1f}", False); ln("Middle of its industry", z(va, 3), z(vb, 3), lambda v: f"{v:.1f}")
    ln("Price to book", z(va, 4), z(vb, 4), lambda v: f"{v:.1f}", False); ln("Company value to operating profit", z(va, 5), z(vb, 5), lambda v: f"{v:.1f}", False); ln("Return on capital", z(va, 6), z(vb, 6), lambda v: f"{v:.0f}%", True)
    ln("Debt to operating profit", z(va, 8), z(vb, 8), lambda v: f"{v:.1f} times", False); ln("Sales growth, five years", z(va, 10, 100), z(vb, 10, 100), lambda v: f"{v:.0f}% a year", True); ln("Growth the price assumes", z(va, 9, 100), z(vb, 9, 100), lambda v: f"{v:.0f}% a year", False)
    ln("Newest quarter, sales", ga and ga["yoy"], gb and gb["yoy"], lambda v: f"{v:+.0f}%", True)
    for n in (63, 252):
        ln(f"Price, {C.SPAN[n]}", *((None if not r or r["rs"][n][0] is None else 100 * r["rs"][n][0]) for r in (ra, rb)), lambda v: f"{v:+.0f}%", True)
    ln("Volatility a year", *((None if not r else 100 * r["vol"].get(60, r["vol"].get(20, 0))) for r in (ra, rb)), lambda v: f"{v:.0f}%", False)
    ln("Delivery a day", f[a]["delivery"], f[b]["delivery"], lambda v: f"₹{v:,.0f} crore", True)
    fl = B.flows(con)
    ln("Active funds holding it", fl["own"].get(a, 0), fl["own"].get(b, 0), lambda v: f"{v} of {fl['schemes']}")
    card = lambda i, x, g, q: {"isin": i, "symbol": f[i]["symbol"], "name": f[i]["name"], "sector": f[i]["sector"], "total": x["total"], "known": x["known"], "gates": g, "stop": q, "pros": x["pros"][:6], "cons": x["cons"][:6], "whatif": x["whatif"], "chart": x["chart"]}
    out = {"found": True, "outcome": o, "why": why, "under": under, "confidence": conf, "gap": abs(dif), "a": card(a, X[0], G[0], bad[0]), "b": card(b, X[1], G[1], bad[1]), "parts": [{"name": p["name"], "weight": p["weight"], "a": p["value"], "b": q["value"]} for p, q in zip(X[0]["parts"], X[1]["parts"])], "lines": lines,
           "fund": u and u["name"], "change": [f"{x['name']}: {x['text']}" for x in X[li]["cons"][:3]], "notes": ["Gates come first. After them, five parts are added with weights we chose, shown beside each bar. This is a way to see the case, not advice."]}
    T.assert_plain(out, skip=B.SKIP + ("fund", "win"))
    return out


def outcome(con, items):
    """What happened after each journal entry: 'ISIN:date:side' -> price then and now, against the Nifty 500, less a round trip."""
    B.fresh(con)
    f, out = B.facts(con), []
    ix = con.execute("SELECT date, close FROM index_daily WHERE index_name = 'Nifty 500' AND date >= '2026-01-01' ORDER BY date").fetchall()
    for x in items[:60]:
        i, d, s = x
        if i not in f:
            continue
        px = con.execute("SELECT date, max(adj_close) FROM price_daily WHERE entity = ? AND +kind = 'stock' AND date >= ? AND adj_close > 0 GROUP BY date ORDER BY date", (i, d)).fetchall()
        k = [c for a, c in ix if a >= d]
        r = {"isin": i, "date": d, "side": s, "symbol": f[i]["symbol"], "sessions": max(0, len(px) - 1)}
        if len(px) > 1 and len(k) > 1:
            a, b = 100 * (px[-1][1] / px[0][1] - 1), 100 * (k[-1] / k[0] - 1)
            c = (ROUND_TRIP_BP["delivery"]["bp"] + 2 * slip(f[i]["delivery"])) / 100
            r |= {"share": r1(a), "index": r1(b), "net": r1((a - b) * (1 if s == "buy" else -1) - c), "to": T.day(px[-1][0])}
        out.append(r)
    return {"rows": out, "note": "Against the Nifty 500 from the first close on or after the day you wrote it, less the cost of a round trip, before your own tax."}


def _selftest():
    assert slip(None) == 20 and slip(60) == 10 and slip(500) == 5 and sum(w for _, w in PARTS.values()) == 100 and clip(120) == 100
    print("trade selftest ok")


if __name__ == "__main__":
    _selftest()
