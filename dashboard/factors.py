"""Everything that could move a share, a sector or a fund, which way, how sure we are, and what already offsets it.

Three kinds of evidence, always named: Filed (a figure in the company's own report), Measured (how its price has moved with the driver over a year)
and Textbook (an economic link nobody has proved for this company). Offsets are other shares, long only. Derivative routes are named for
information: they are outside our written policy. Descriptive only: nothing here is a test or feeds one.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import desk as D                                                               # noqa: E402
import explore as E                                                            # noqa: E402
import markets as M                                                            # noqa: E402
import pm                                                                      # noqa: E402
import smart as S                                                              # noqa: E402
import supply as U                                                             # noqa: E402
import today as T                                                              # noqa: E402

GROUPS = ("Prices and money", "Policy and the economy", "Its business", "The company", "Who owns it", "How it trades")
POLICY = {"repo", "cpi", "gdp", "monsoon", "govt_capex", "gst_change", "geo_risk", "china_export_curbs", "air_travel", "fii_flows"}
WORLD = {"brent": "m:BRENT_FUT", "inr_usd": "m:USDINR", "us10y": "m:US10Y_YIELD", "global_risk_off": "m:US_VIX", "dxy": "m:DXY", "gold": "m:GOLD_FUT", "natgas": "m:NATGAS_FUT", "copper": "m:COPPER_FUT", "aluminium": "m:ALUMINIUM_FUT"}
RISE = {"brent": "Crude oil goes up", "inr_usd": "The rupee weakens", "us10y": "US bond yields rise", "global_risk_off": "World markets get nervous", "dxy": "The dollar strengthens worldwide", "gold": "Gold goes up", "natgas": "Gas goes up", "copper": "Copper goes up",
        "aluminium": "Aluminium goes up", "repo": "The RBI raises rates", "cpi": "Inflation rises", "gdp": "Growth picks up", "monsoon": "The monsoon is good", "govt_capex": "The government spends more", "gst_change": "GST is cut", "geo_risk": "World tension rises",
        "china_export_curbs": "China tightens export curbs", "fii_flows": "Foreign funds buy India", "air_travel": "Air travel grows"}
CAUSE = {"brent": "Dearer crude oil", "inr_usd": "A weaker rupee", "us10y": "A rise in US bond yields", "global_risk_off": "Fear in world markets", "dxy": "A stronger dollar worldwide", "gold": "Dearer gold", "natgas": "Dearer gas", "copper": "Dearer copper", "aluminium": "Dearer aluminium",
         "repo": "A rate rise by the RBI", "cpi": "Higher inflation", "gdp": "Faster growth", "monsoon": "A good monsoon", "govt_capex": "More government spending", "gst_change": "A GST cut", "geo_risk": "Rising world tension", "china_export_curbs": "A tighter grip on China's exports",
         "fii_flows": "Foreign buying", "air_travel": "More air travel"}
# where an exchange-traded hedge exists; information only
ROUTE = {"inr_usd": "Dollar-rupee futures trade on NSE.", "brent": "Crude futures trade on MCX, which most equity schemes cannot use.", "gold": "Gold futures and gold exchange-traded funds exist.", "natgas": "Gas futures trade on MCX, which most equity schemes cannot use.",
         "global_risk_off": "Index futures and options reduce the whole market's part of the risk, not this one alone.", "fii_flows": "Index futures reduce the whole market's part of the risk.", "copper": "Copper futures trade on MCX, which most equity schemes cannot use.",
         "aluminium": "Aluminium futures trade on MCX, which most equity schemes cannot use."}
OUTSIDE = "Think in months: a fund cannot run a hedge for a few days, so an offset has to be something it is content to hold. Futures and options are outside our own written policy; a fund's scheme document decides what it may use."
WAY = {1: "helps", -1: "hurts", 0: "cuts both ways"}


def now_of(con):
    """driver -> how it has moved lately: last month's change against its own usual month."""
    iso = T.now().date().isoformat()

    def build():
        out = {}
        for k in E.D:
            s = E.cached(("state", k, iso), 120, lambda: E.state(con, k, iso))
            if s["live"] and s["old"] <= 7:
                ser = E.series(con, k, iso)
                ch = [c for _, c in E.changes(ser, E.SERIES[k][1])][-250:]
                med = sorted(ch)[len(ch) // 2]
                sd = 1.4826 * sorted(abs(c - med) for c in ch)[len(ch) // 2]
                m = sum(ch[-21:])
                z = m / (sd * 21 ** .5) if sd else 0
                sign = 0 if abs(z) < .5 else 1 if z > 0 else -1
                out[k] = {"sign": sign, "z": round(z, 1), "text": f"{'Up' if s['m1'] > 0 else 'Down'} {abs(s['m1']):.1f}{s['unit']} in a month to {s['level']}" + (", a normal month" if abs(z) < 1 else ", more than usual" if abs(z) < 2 else ", far more than usual"), "big": abs(z) >= 1}
            else:
                out[k] = {"sign": None, "z": None, "text": s.get("text") or "No fresh reading.", "big": False}
        return out
    return E.cached(("fnow", iso), 900, build)


def signs(con):
    """isin -> {driver: direction, size 1-3, evidence, why, page, url}. The company's own filed currency figures outrank the sector's textbook link."""
    iso = T.now().date().isoformat()

    def build():
        rl, ex, sec = T.rules(con), E.latest(con, iso), defaultdict(list)
        for s, L in E.members(con).items():
            for i in L:
                sec[i].append(s)
        by = defaultdict(list)
        for r in rl:
            by[r["sector"]].append(r)
        out = {}
        for i in B.facts(con):
            m = {}
            for s in sec.get(i, ()):
                for r in by[s]:
                    d = {"positive": 1, "negative": -1}.get(r["direction"], 0)
                    e = {"dir": d, "mag": r["magnitude"] or 1, "ev": "Filed" if r["disclosure"] else "Textbook", "why": T.clean(r["channel"]), "page": None, "url": None, "sector": T.SECTORS.get(s, T.clean(s))}
                    for x, kind, note in E.lines(r["driver"], s):
                        if (i, x) in ex and r["driver"] != "inr_usd":
                            v = ex[i, x]
                            q = T.quote_of(v["dq"])
                            e |= {"why": f"{e['why']}. {T.exposure_text(x, v['v'])}" + (f" ({note})" if note else ""), "page": q[0][0] if q else None, "url": v["url"], "ev": "Filed" if kind == "Direct" else e["ev"]}
                            if v["v"] < .03 and kind == "Direct":
                                e["mag"] = 1
                            break
                    o = m.get(r["driver"])
                    if not o or (e["ev"] == "Filed", e["mag"]) > (o["ev"] == "Filed", o["mag"]):
                        m[r["driver"]] = e
            a, b = ex.get((i, "BU.fx_revenue_share")), ex.get((i, "BU.fx_cost_share"))
            if a and b:
                net = a["v"] - b["v"]
                q = T.quote_of(a["dq"])
                m["inr_usd"] = {"dir": 0 if abs(net) < .03 else 1 if net > 0 else -1, "mag": 3 if abs(net) >= .4 else 2 if abs(net) >= .15 else 1, "ev": "Filed", "page": q[0][0] if q else None, "url": a["url"], "sector": "",
                                "why": f"Earns {T.pct(a['v'])} and spends {T.pct(b['v'])} of the parent company's revenue in foreign currency"}
            if m:
                out[i] = m
        return out
    return E.cached(("fsigns", iso), 900, build)


def moved(con, own, win=250):
    """How a daily return series has moved with each world driver after the Nifty 500's own move is taken out. own: session -> return."""
    days, v = M.frame(con)
    y = np.array([own.get(d, np.nan) for d in days[-win:]], float)
    mk = M.moves(v["x:Nifty 500"], 0)[-win:]
    ok = ~(np.isnan(y) | np.isnan(mk))
    if ok.sum() < 120:
        return {}, None
    b = np.cov(y[ok], mk[ok])[0, 1] / np.var(mk[ok], ddof=1)
    y = y - b * mk
    out = {}
    for k, key in WORLD.items():
        if key not in v:
            continue
        x = M.moves(v[key], int(M.M[key[2:]][5]))[-win:]
        g = ~(np.isnan(y) | np.isnan(x))
        n = int(g.sum())
        if n < 120 or np.std(x[g]) == 0:
            continue
        r = float(np.corrcoef(y[g], x[g])[0, 1])
        h = n // 2
        r1, r2 = (float(np.corrcoef(y[g][s], x[g][s])[0, 1]) for s in (slice(0, h), slice(h, None)))
        out[k] = {"r": round(r, 2), "n": n, "real": abs(r) >= M.tight(n, len(WORLD)) and r1 * r2 > 0, "one": M.tight(n, len(WORLD))}
    return out, round(float(b), 2)


def price_moves(con, isin):
    days, v = M.frame(con)
    a = v.get("s:" + isin)
    return dict(zip(days, M.moves(a, 0))) if a is not None else {}


def offsets(con, k, d, skip=(), n=5, fund=None):
    """Shares that a rise in driver k pushes the other way: filed figures first, then the stronger link, then the easier to trade. Avoid-list names are left out."""
    f, sg, lst = B.facts(con), signs(con), S.lists(con)
    out = []
    for i, m in sg.items():
        e = m.get(k)
        if e and e["dir"] == -d and i not in skip and f.get(i, {}).get("ours") and "avoid" not in (lst.get(i) or "") and (f[i]["delivery"] or 0) >= B.FLOOR:
            out.append((e["ev"] != "Filed", -e["mag"], -(f[i]["delivery"] or 0), i, e))
    import mandate as MD
    can = {}
    if fund:                                                                   # a transport fund cannot offset crude with a bank
        out = [x for x in sorted(out, key=lambda x: x[:4]) if can.setdefault(x[3], MD.may(con, fund, x[3]))[0] in ("core", "side")]
    return [{"isin": i, "symbol": f[i]["symbol"], "sector": f[i]["sector"], "ev": e["ev"], "why": e["why"], "may": can[i][0] if fund else None} for _, _, _, i, e in sorted(out, key=lambda x: x[:4])[:n]]


def push(e, st):
    """What the driver's last month does to this share: helping, hurting or quiet."""
    if st["sign"] is None:
        return "No live reading"
    if not st["sign"] or not e["dir"]:
        return "Quiet" if e["dir"] else "Both ways"
    return "Helping" if st["sign"] * e["dir"] > 0 else "Hurting"


def stock(con, isin, key=None):
    """Every factor for one share."""
    B.fresh(con)
    f = B.facts(con).get(isin)
    if not f:
        return {"found": False}
    st, sg, rows = now_of(con), signs(con).get(isin, {}), []
    co, beta = moved(con, price_moves(con, isin)) if f["ours"] else ({}, None)
    for k in dict.fromkeys(list(sg) + [k for k, c in co.items() if c["real"]]):
        e, c = sg.get(k), co.get(k)
        name = E.D[k][0]
        if e:
            ev = e["ev"]
            say = f"{CAUSE[k]} {WAY[e['dir']]}{' it' if e['dir'] else ' for it'}. {e['why']}."
            if c and c["real"]:
                same = c["r"] * (e["dir"] or c["r"]) > 0
                say += f" Its price has moved the {'same' if same else 'opposite'} way over the last year (correlation {c['r']:+.2f} after the market)."
        else:
            ev, e = "Measured", {"dir": 1 if c["r"] > 0 else -1, "mag": 1, "page": None, "url": None}
            say = f"{CAUSE[k]} has gone with a {'rising' if c['r'] > 0 else 'falling'} price over the last year (correlation {c['r']:+.2f} after the market). We know no filed reason, so it may be chance."
        rows.append({"group": GROUPS[1] if k in POLICY else GROUPS[0], "key": k, "name": name, "dir": e["dir"], "way": WAY[e["dir"]], "size": e["mag"], "ev": ev, "now": st[k]["text"], "push": push(e, st[k]), "big": st[k]["big"], "text": say, "page": e["page"], "url": e["url"]})
    rows += business(con, isin) + company(con, isin, f) + owners(con, isin, f) + trading(con, isin, f, beta)
    order = {"Filed": 0, "Reported": 0, "Measured": 1, "Textbook": 2}
    live = [r for r in rows if r["group"] in GROUPS[:2]]
    live.sort(key=lambda r: (not (r["big"] and r["push"] in ("Helping", "Hurting")), order[r["ev"]], -r["size"]))
    main = [r for r in live if r["dir"]][:6]
    hedge = []
    for r in main:
        o = offsets(con, r["key"], r["dir"], (isin,))
        hedge.append({"name": r["name"], "risk": f"{CAUSE[r['key']]} hurts it" if r["dir"] < 0 else f"{CAUSE[r['key']]} helps it, so the reverse hurts", "offset": o, "route": ROUTE.get(r["key"], "No simple exchange-traded hedge."), "ev": r["ev"]})
    good, bad = [r["name"] for r in live if r["push"] == "Helping"], [r["name"] for r in live if r["push"] == "Hurting"]
    head = (f"Over the last month, {T.joined([x if x[:2] in ('US', 'RB', 'GS') else x.lower() for x in good[:3]])} moved in its favour" if good else "") + (("; " if good else "Over the last month, ") + f"{T.joined([x if x[:2] in ('US', 'RB', 'GS') else x.lower() for x in bad[:3]])} moved against it" if bad else "")
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "name": f["name"], "sector": f["sector"], "head": (head + ".") if head else "None of its known drivers has moved much in the last month.", "beta": beta, "groups": [{"name": g, "rows": [r for r in (live if g in GROUPS[:2] else rows) if r["group"] == g]} for g in GROUPS],
           "hedge": hedge, "outside": OUTSIDE, "events": [{"on": T.day(d), "text": x} for d, x in dates(con, isin)], "count": len(rows),
           "market": f"For every ₹100 of this share, about ₹{100 * beta:.0f} behaves like the Nifty 500. The rest is its own story, which no index hedge removes." if beta and beta > 0 else None,
           "notes": ["Filed: a figure in the company's own report. Measured: how its price moved over 250 sessions after taking out the market, shown only when it beats chance across all drivers and holds in both halves. Textbook: an economic link that nobody has proved for this company.",
                     "Size runs from 1 (small) to 3 (large) and is our judgement unless the company filed the figure."]}
    out["groups"] = [g for g in out["groups"] if g["rows"]]
    T.assert_plain(out, skip=B.SKIP + ("key", "url"))
    return out


def row(g, name, text, ev, d=None, way="", now="", push_="", size=1, page=None, url=None):
    return {"group": g, "key": None, "name": name, "dir": d, "way": way, "size": size, "ev": ev, "now": now, "push": push_, "big": False, "text": text, "page": page, "url": url}


def business(con, isin):
    """What its industry buys and who buys from it, from the official supply and use tables."""
    t, at = U.table(), U.place(con)
    k = at.get(isin)
    if not k:
        return []
    nd = t["nodes"]
    fl, kf, kt, kv, out = t["flows"], 0, 1, 2, []
    ins, outs = [x for x in fl if x[kt] == k and x[kf] != k], [x for x in fl if x[kf] == k and x[kt] != k]
    ti, to = sum(x[kv] for x in fl if x[kt] == k) or 1, sum(x[kv] for x in fl if x[kf] == k) or 1
    for x in sorted(ins, key=lambda x: -x[kv])[:4]:
        out.append(row(GROUPS[2], f"{nd[x[kf]]['name']} prices", f"{100 * x[kv] / ti:.0f}% of what its industry buys from other businesses is {nd[x[kf]]['name'].lower()}. Dearer supplies squeeze it unless it can pass them on.", "Reported", -1, "hurts", size=3 if x[kv] / ti > .3 else 2 if x[kv] / ti > .12 else 1))
    for x in sorted(outs, key=lambda x: -x[kv])[:3]:
        n = nd.get(x[kt], {}).get("name", x[kt])
        out.append(row(GROUPS[2], f"Demand from {n[0].lower() + n[1:] if not n[:2].isupper() else n}", f"{100 * x[kv] / to:.0f}% of what its industry sells goes to {n[0].lower() + n[1:] if not n[:2].isupper() else n}. When they buy more, it sells more.", "Reported", 1, "helps", size=3 if x[kv] / to > .3 else 2 if x[kv] / to > .12 else 1))
    return out


def growth(con, isin):
    """Newest as-filed quarterly revenue against the same quarter a year before, one basis only."""
    q = {}
    for pe, b, v, a in con.execute("""SELECT period_end, basis, value, announced_at FROM company_financials WHERE isin = ? AND line_item IN ('revenue', 'interest_earned') AND superseded_by IS NULL AND period_type = 'Q' ORDER BY period_end""", (isin,)):
        q.setdefault(b, {})[pe] = (v, a)
    for b in ("consolidated", "standalone"):
        s = q.get(b)
        if s:
            p = max(s)
            y = f"{int(p[:4]) - 1}{p[4:]}"
            if y in s and s[y][0]:
                return {"yoy": 100 * (s[p][0] / s[y][0] - 1), "period": T.month(p[:7]), "filed": T.day(s[p][1][:10])}
    return None


def company(con, isin, f):
    g, out = GROUPS[3], []
    v = con.execute("SELECT pe, peer_pe, implied_g_12, sales_cagr_5y, netdebt_ebitda, interest_cover, roce, price_date FROM valuation_snapshot WHERE isin = ?", (isin,)).fetchone()
    q = growth(con, isin)
    if q:
        out.append(row(g, "Sales growth", f"Revenue in the quarter to {q['period']} was {abs(q['yoy']):.0f}% {'above' if q['yoy'] >= 0 else 'below'} a year before (filed {q['filed']}).", "Filed", 1, "helps", f"{q['yoy']:+.0f}%", "Helping" if q["yoy"] > 12 else "Hurting" if q["yoy"] < 0 else "Quiet", 3))
    if v:
        pe, peer, imp, cagr, debt, cover, roce, _ = v
        if pe and peer:
            out.append(row(g, "Price for its earnings", f"It trades at {pe:.0f} times earnings against {peer:.0f} for the middle company of its industry. A richer price leaves less room for disappointment.", "Reported", -1, "hurts if it is dear", f"{pe:.0f} vs {peer:.0f}", "Hurting" if pe > 1.3 * peer else "Helping" if pe < .8 * peer else "Quiet", 2))
        if imp is not None and cagr is not None:
            out.append(row(g, "Growth the price assumes", f"Today's price needs cash flow to grow about {100 * imp:.0f}% a year for ten years. Its sales grew {100 * cagr:.0f}% a year over the last five.", "Reported", -1, "hurts if growth falls short", f"{100 * imp:.0f}% needed", "Hurting" if imp > cagr + .05 else "Helping" if imp < cagr - .05 else "Quiet", 3))
        if debt is not None and D.sectors(con).get(isin) != "Financials":
            out.append(row(g, "Debt", f"Debt is {debt:.1f} times yearly operating profit" + (f" and profit covers interest {cover:.0f} times." if cover else "."), "Reported", -1, "hurts when rates rise", f"{debt:.1f} times", "Hurting" if debt > 3 else "Quiet", 2 if debt > 2 else 1))
        if roce is not None:
            out.append(row(g, "Return on capital", f"It earns {roce:.0f}% on the capital it uses.", "Reported", 1, "helps", f"{roce:.0f}%", "Helping" if roce > 20 else "Hurting" if roce < 10 else "Quiet", 2))
    ex = E.latest(con, T.now().date().isoformat())
    for e in ("BU.raw_material_share", "BU.operating_leverage", "BU.floating_debt_share", "BU.seasonality_h2_share"):
        r = ex.get((isin, e))
        if r:
            p = T.quote_of(r["dq"])
            nm = {"BU.raw_material_share": "Material costs", "BU.operating_leverage": "Staff costs", "BU.floating_debt_share": "Floating-rate debt", "BU.seasonality_h2_share": "Season"}[e]
            out.append(row(g, nm, T.exposure_text(e, r["v"]) + ".", "Filed", -1 if nm != "Season" else 0, "hurts when it rises" if nm != "Season" else "cuts both ways", f"{100 * r['v']:.0f}%", "", 3 if r["v"] > .5 else 2 if r["v"] > .2 else 1, p[0][0] if p else None, r["url"]))
    seen = set()
    for m, x, quote, at, url in con.execute("SELECT metric, value_pct, quote, announced_at, source_url FROM exposure_disclosure WHERE isin = ? ORDER BY announced_at DESC", (isin,)):
        if m not in seen and len(seen) < 4:
            seen.add(m)
            out.append(row(g, {"customer_concentration": "Reliance on big customers", "export_share": "Exports"}.get(m, T.clean(m)), f"Management said on a call: \"{quote[:180].strip()}\"", "Reported", 0, "cuts both ways", f"{x:.0f}%", "", 2, None, url))
    p = con.execute("SELECT pct_promoter_shares_pledged, promoter_holding_pct, shp_quarter FROM pledge_snapshot WHERE isin = ? ORDER BY announced_at DESC LIMIT 1", (isin,)).fetchone()
    if p and p[0] is not None:
        out.append(row(g, "Promoter pledge", f"{p[0]:.1f}% of the promoters' own shares are pledged as security" + (f"; promoters own {p[1]:.0f}% of the company." if p[1] else "."), "Filed", -1, "hurts", f"{p[0]:.1f}%", "Hurting" if p[0] > 5 else "Quiet", 3 if p[0] > 20 else 1))
    n = T.one(con, "SELECT count(*) FROM disclosure_gap WHERE isin = ? AND status <> 'rejected' AND period_curr = (SELECT max(period_curr) FROM disclosure_gap WHERE isin = ?)", isin, isin)
    if n:
        out.append(row(g, "Numbers it stopped giving", f"Our reader flagged {n} place{'s' if n > 1 else ''} on its newest call where a number given before was missing. The reader is often wrong, so check the call.", "Measured", -1, "hurts", f"{n} to check", "", 1))
    return out


def owners(con, isin, f):
    g, fl, out = GROUPS[4], B.flows(con), []
    r = fl["rows"].get(isin)
    own = 100 * fl["own"].get(isin, 0) / (fl["schemes"] or 1)
    if fl["own"].get(isin):
        out.append(row(g, "Fund ownership", f"{own:.0f}% of active equity schemes hold it. A crowded share falls faster when funds sell together.", "Reported", -1 if own > 35 else 0, "hurts in a rush to sell" if own > 35 else "cuts both ways", f"{own:.0f}%", "", 2 if own > 35 else 1))
    if r:
        out.append(row(g, "Fund buying last month", f"In {T.month(fl['month'])}, {r['buy']} schemes bought and {r['sell']} sold, a net {'purchase' if r['net'] > 0 else 'sale'} of about ₹{abs(r['net']):,.0f} crore.", "Reported", 1, "helps", f"{'+' if r['net'] > 0 else '−'}₹{abs(r['net']):,.0f} cr", "Helping" if r["buy"] > 1.3 * r["sell"] else "Hurting" if r["sell"] > 1.3 * r["buy"] else "Quiet", 2))
    ix = con.execute("SELECT indices FROM company_classification WHERE isin = ? ORDER BY snapshot_date DESC LIMIT 1", (isin,)).fetchone()
    if ix and ix[0]:
        L = json.loads(ix[0])
        out.append(row(g, "Index membership", f"It sits in {len(L)} NSE indices, among them {', '.join(L[:4])}. Index funds must buy when it joins one and sell when it leaves.", "Reported", 0, "cuts both ways", f"{len(L)} indices", "", 1))
    return out


def trading(con, isin, f, beta):
    g, out = GROUPS[5], []
    if beta is not None:
        out.append(row(g, "The market itself", f"When the Nifty 500 moves 1%, it has moved about {beta:.1f}%.", "Measured", 1, "helps when the market rises", f"{beta:.2f}", "", 3 if beta > 1.3 else 2))
    rd = T.one(con, "SELECT max(rebalance_date) FROM factor_leg WHERE version = 'f2'")
    say = {"MOM_12_1": ("Momentum", "among the strongest fifth of shares over the past year", "among the weakest fifth of shares over the past year"), "LOWVOL": ("Calmness", "among the calmest fifth of shares", "among the most jumpy fifth of shares"),
           "REV_1M": ("Last month", "among the worst fifth last month, a group that has sometimes bounced", "among the best fifth last month, a group that has sometimes paused"), "ILLIQ": ("Ease of trading", "among the hardest fifth to trade", "among the easiest fifth to trade")}
    for k, leg in con.execute("SELECT factor, leg FROM factor_leg WHERE version = 'f2' AND rebalance_date = ? AND isin = ?", (rd, isin)):
        if k in say and leg in ("long", "short"):
            out.append(row(g, say[k][0], f"It is {say[k][1 if leg == 'long' else 2]} (as of {T.day(rd)}).", "Measured", 1 if leg == "long" else -1, "a tilt, not a promise", "", "", 1))
    if f.get("delivery"):
        out.append(row(g, "How easily it trades", f"About ₹{f['delivery']:,.0f} crore of it changes hands on a normal day.", "Reported", 1, "helps", f"₹{f['delivery']:,.0f} cr", "Hurting" if f["delivery"] < B.FLOOR else "Quiet", 2 if f["delivery"] < B.FLOOR else 1))
    return out


def dates(con, isin):
    d = T.now().date().isoformat()
    return con.execute("SELECT event_date, description FROM catalyst_calendar WHERE isin = ? AND event_date >= ? ORDER BY event_date LIMIT 6", (isin, d)).fetchall() if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'catalyst_calendar'") else []


# ---------- a whole fund ----------
def fund(con, key, picks=None):
    """How much of the fund each driver helps or hurts, beside its benchmark, and what inside the fund already offsets it."""
    u = pm.unit(con, key, picks)
    if not u:
        return {"found": False}

    def build():
        f, sg, st = B.facts(con), signs(con), now_of(con)
        w, b = u["w"], u["b"]
        px = pm.daily(con)
        act = {i: w.get(i, 0) - b.get(i, 0) for i in set(w) | set(b)}
        def series(x):
            ids = [i for i in x if i in px.columns]
            r = px[ids].pct_change(fill_method=None).fillna(0)
            return dict(zip(r.index, (r.to_numpy() @ np.array([x[i] for i in ids])) / 100))
        co, _ = moved(con, series(act))
        rows = []
        for k in E.D:
            def side(x):
                up = {i: v for i, v in x.items() if (sg.get(i, {}).get(k) or {}).get("dir") == 1}
                dn = {i: v for i, v in x.items() if (sg.get(i, {}).get(k) or {}).get("dir") == -1}
                sz = lambda g: sum(v * sg[i][k]["mag"] for i, v in g.items())
                return up, dn, sz(up) - sz(dn)
            up, dn, net = side(w)
            bu, bd, bnet = side(b)
            hu, hd, bhu, bhd = sum(up.values()), sum(dn.values()), sum(bu.values()), sum(bd.values())
            c = co.get(k)
            if hu + hd < 1 and not (c and c["real"]):
                continue
            gap = net - bnet                                                    # points of the fund x size 1-3, beside the benchmark's own
            d = 0 if abs(gap) < 3 else 1 if gap > 0 else -1
            filed = sum(v for i, v in {**up, **dn}.items() if sg[i][k]["ev"] == "Filed")
            top = lambda g: [{"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "w": round(v, 1)} for i, v in sorted(g.items(), key=lambda x: -x[1] * sg[x[0]][k]["mag"])[:5]]
            lean = "Leans to gain" if d > 0 else "Leans to lose" if d < 0 else "About the same as its benchmark"
            rows.append({"key": k, "name": E.D[k][0], "rise": RISE[k], "up": round(hu, 1), "down": round(hd, 1), "bup": round(bhu, 1), "bdown": round(bhd, 1), "gap": round(gap, 1), "dir": d, "lean": lean, "filed": round(100 * filed / (hu + hd)) if hu + hd else 0, "helped": top(up), "hurt": top(dn), "now": st[k]["text"], "big": st[k]["big"],
                         "push": push({"dir": d}, st[k]) if d else "Quiet", "moved": f"Its lead over the benchmark has moved {'with' if c['r'] > 0 else 'against'} it over a year ({c['r']:+.2f})" if c and c["real"] else None,
                         "offset": offsets(con, k, d, w, fund=u["ks"][0] if len(u["ks"]) == 1 else None) if d else [], "route": ROUTE.get(k, "No simple exchange-traded hedge.")})
        rows.sort(key=lambda r: (-abs(r["gap"])))
        te = pm.te_split(con, w, b)
        hot = [r for r in rows if r["big"] and r["push"] in ("Helping", "Hurting")]
        head = " ".join(f"{r['name']} moved more than usual last month and is {r['push'].lower()} this fund against its benchmark." for r in hot[:2]) or "No driver has moved far enough in the last month to matter much against the benchmark."
        big = [r for r in rows if r["dir"]][:1]
        if big:
            head += f" Its largest lean: it would {'gain' if big[0]['dir'] > 0 else 'lose'} against its benchmark if {big[0]['rise'][0].lower() + big[0]['rise'][1:] if big[0]['rise'][:2] not in ('US', 'GS') else big[0]['rise']}."
        sec = {}
        for i, v in act.items():
            sec.setdefault(f[i]["sector"] if i in f else "Not classified", [0.0])[0] += v
        beta = te and te["beta"]
        out = {"found": True, "name": u["name"], "house": u["house"], "bench": u["bench"]["name"], "month": T.month(u["month"]), "head": head, "rows": rows, "known": round(sum(v for i, v in w.items() if i in sg)), "beta": beta,
               "market": f"The fund moves about {beta:.2f}% when its benchmark moves 1%." + (" A desk that wanted to match the market would need slightly " + ("less" if beta > 1 else "more") + " market exposure; holding cash does the same as an index hedge and is the only route our own policy allows." if abs(beta - 1) > .05 else "") if beta else None, "outside": OUTSIDE,
               "notes": ["Up and down are the share of the fund in companies a rise would help or hurt. The gap multiplies each by its size (1 to 3) and takes away the benchmark's own figure.", "Most links are textbook, not proven. The filed column says how much of the exposed money rests on a figure in a company report."]}
        T.assert_plain(out, skip=B.SKIP + ("key",))
        return out
    return build() if key == "me" or picks else B.mem(("ffund", key, T.now().date().isoformat()), build)


def grid(con):
    """Every sector against every driver."""
    def build():
        st, rl = now_of(con), T.rules(con)
        ks = [k for k in E.D if any(r["driver"] == k for r in rl)]
        rows = []
        for s in sorted({r["sector"] for r in rl}, key=lambda s: T.SECTORS.get(s, s)):
            cells = []
            for k in ks:
                r = next((r for r in rl if r["driver"] == k and r["sector"] == s), None)
                cells.append(None if not r else {"d": {"positive": 1, "negative": -1}.get(r["direction"], 0), "m": r["magnitude"] or 1, "f": bool(r["disclosure"]), "t": f"{CAUSE[k]} {WAY[{'positive': 1, 'negative': -1}.get(r['direction'], 0)]}{'' if r['direction'] in ('positive', 'negative') else ' for'} {T.SECTORS.get(s, T.clean(s)).lower() if s != 'it_services' else 'IT services'}. {T.clean(r['channel'])}." + (" Seen in filings." if r["disclosure"] else " Textbook link.")})
            sc = sum(c["d"] * c["m"] * (st[k]["sign"] or 0) * (1 + st[k]["big"]) for k, c in zip(ks, cells) if c)
            rows.append({"key": s, "name": T.SECTORS.get(s, T.clean(s)), "cells": cells, "push": "Helped" if sc >= 2 else "Hurt" if sc <= -2 else "Quiet", "n": len(E.members(con).get(s, []))})
        out = {"drivers": [{"key": k, "name": E.D[k][0], "rise": RISE[k], "now": st[k]["text"], "sign": st[k]["sign"], "big": st[k]["big"]} for k in ks], "rows": rows,
               "note": "Blue: a rise helps the sector. Amber: a rise hurts it. Darker is stronger. A dot marks links that the sector's own filings support; the rest are textbook links nobody has proved."}
        T.assert_plain(out, skip=B.SKIP + ("key",))
        return out
    return E.cached("fgrid", 900, build)
