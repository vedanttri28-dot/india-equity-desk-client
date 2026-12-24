"""Driver Explorer, sector projections, news flowchart and methodology payloads (stdlib, read-only DB).

A projection is conditional arithmetic, never a forecast, and uses only what is already stored:
  filings part  = exposure share of revenue x driver move x pass-through / EBITDA margin x price response
  history part  = median 5-session move of the sector minus the Nifty 50 after past shocks of the same driver and direction
  projection    = w_filings x filings part + w_history x history part
Shocks: |z| >= 2 on a 250-day sd ending the day before, at least 20 observations apart (hypothesis_search's definition). All sizes and
volatility regimes are pooled, one fixed rule per direction, so nothing is picked by result. Descriptive: no new test is run here.
Sector series: the sector's NSE index; where that index is too young for 8 cases, the equal-weight basket of today's members.
"""
import threading
import bisect, json, math, re, statistics as st, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path

import today as T
import industry_factors                                                       # noqa: E402  (scripts/, put on the path by today)

ROOT = T.ROOT
A = json.loads((ROOT / "config/projection_assumptions.json").read_text(encoding="utf-8"))
K = (1, 5, 20)
SECTOR_INDEX = {"autos": "Nifty Auto", "auto_components": "Nifty Auto", "tyres": "Nifty Auto", "banks": "Nifty Bank", "nbfc": "Nifty NBFC", "it_services": "Nifty IT", "pharma": "Nifty Pharma", "fmcg": "Nifty FMCG",
                "metals": "Nifty Metal", "real_estate": "Nifty Realty", "oil_marketing": "Nifty Oil & Gas", "upstream_oil": "Nifty Oil & Gas", "city_gas": "Nifty Oil & Gas", "power": "Nifty Power", "chemicals": "Nifty Chemicals",
                "cement": "Nifty Cement", "capital_goods": "Nifty Capital Goods", "consumer_durables": "Nifty Consumer Durables", "paints": "Nifty Consumer Durables", "defence": "Nifty India Defence", "hotels": "Nifty India Tourism",
                "aviation": "Nifty India Tourism", "capital_markets": "Nifty Capital Markets", "insurance": "Nifty Insurance", "railways": "Nifty India Railways PSU", "agri_inputs": "Nifty Rural", "logistics": "Nifty Mobility"}
# key -> name, search words
D = {"brent": ("Crude oil", "brent crude oil petrol diesel jet fuel atf"), "inr_usd": ("US dollar against the rupee", "usd inr rupee currency forex fx dollar"), "us10y": ("US bond yields", "us 10 year treasury interest rates"),
     "global_risk_off": ("Global market nerves", "us vix volatility risk off"), "dxy": ("Dollar worldwide", "dxy dollar index"), "gold": ("Gold", "gold bullion"), "natgas": ("Natural gas", "natural gas lng domestic gas"),
     "copper": ("Copper", "copper metal"), "aluminium": ("Aluminium", "aluminium aluminum metal"), "repo": ("RBI policy rate", "repo rbi interest rates mpc"), "cpi": ("Indian inflation", "cpi inflation"), "gdp": ("Indian growth", "gdp growth"),
     "monsoon": ("Monsoon", "monsoon rain el nino"), "govt_capex": ("Government spending", "budget capex infrastructure government capex"), "gst_change": ("GST changes", "gst tax council"),
     "geo_risk": ("World tension", "war geopolitical gpr"), "china_export_curbs": ("China export curbs", "china rare earth export controls"), "fii_flows": ("Foreign fund flows", "fii fpi foreign flows"),
     "air_travel": ("Air travel demand", "airline capacity aviation traffic passengers"), "coking_coal": ("Coking coal", "coking coal steel"), "freight": ("Freight rates", "freight shipping container")}
SERIES = {**{k: v[:2] for k, v in T.DRIVERS.items()}, "copper": ("COPPER_FUT", "log"), "aluminium": ("ALUMINIUM_FUT", "log")}
PRICE_WORD = {"brent": "${:.1f}", "inr_usd": "₹{:.2f}", "us10y": "{:.2f}%", "gold": "${:,.0f}", "natgas": "${:.2f}", "copper": "${:.2f}", "aluminium": "${:,.0f}"}
EVENTS = {"repo": "policy_rate", "govt_capex": "union_budget", "gst_change": "gst_council_meeting", "china_export_curbs": "export_control", "monsoon": "monsoon_season_actual", "geo_risk": "gpr_spike"}
# what a filed line says about a driver: (line, directness, note). Only 'Direct' lines with an unambiguous sign enter the filings part
LINES = {"brent": {"aviation": ("BU.fuel_cost_share", "Direct", "jet fuel"), "oil_marketing": ("BU.raw_material_share", "Direct", "crude oil bought; products reprice too, so no profit effect is computed"),
                   "*": [("BU.fuel_cost_share", "Indirect", "all fuel and power, not only oil"), ("BU.raw_material_share", "Indirect", "all materials, only part is oil-based")]},
         "natgas": {"*": [("BU.raw_material_share", "Indirect", "gas bought at Indian contract prices, not the US price shown here"), ("BU.fuel_cost_share", "Indirect", "all fuel, not only gas")]},
         "gold": {"*": [("BU.raw_material_share", "Indirect", "all materials")]}, "repo": {"*": [("BU.floating_debt_share", "Direct", "share of debt at a floating rate")]}}
_cache, _locks = {}, {}


_next = threading.local()                                  # set only in the thread that works out the next set of slow figures


def cached(key, ttl, fn):
    nxt = getattr(_next, "at", None)
    if nxt is not None and key in _next.keys:
        if key not in nxt:
            nxt[key] = fn()
        return nxt[key]
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    with _locks.setdefault(key, threading.RLock()):      # two pages asking for the same slow figure wait for one calculation
        hit = _cache.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        v = fn()
        if len(_cache) > 300:                            # drop the small per-query entries; the named ones are slow to rebuild
            for k in [k for k in list(_cache) if isinstance(k, tuple)]:
                _cache.pop(k, None)
        _cache[key] = (time.time() + ttl, v)
        return v


def keep(keys, ttl):
    """Nothing in the data changed: let these stay good for longer."""
    for k in keys:
        if k in _cache:
            _cache[k] = (time.time() + ttl, _cache[k][1])


def put(values, ttl):
    for k, v in values.items():
        _cache[k] = (time.time() + ttl, v)


def renew(keys, ttl, fn):
    """Run fn with an empty cache for these keys, then swap the new values in. Readers keep the old ones meanwhile."""
    if not any(k in _cache for k in keys):                 # nothing to keep: work in the open, so a reader waits for this run instead of repeating it
        fn()
        return {k: _cache[k][1] for k in keys if k in _cache}
    _next.at, _next.keys = {}, set(keys)
    try:
        fn()
        got = _next.at
    finally:
        _next.at = None
    put(got, ttl)
    return got


# ---------- series and shocks ----------
def series(con, key, as_of):
    ent, how = SERIES[key]
    return [(d[:10], float(v)) for d, v in cached(("px", ent), 600, lambda: T.closes(con, ent, 5000)) if d[:10] <= as_of and v and (how == "diff" or v > 0)]


def changes(s, how):
    return [(d1, math.log(b / a) if how == "log" else b - a) for (_, a), (d1, b) in zip(s, s[1:])]


def shocks(ch, win=250, least=120, gap=20):
    """Same as hypothesis_search.shocks: [(date, change)] where |z| >= 2 on the sd of the changes before it, one per 20 observations."""
    out, last, v = [], None, [c for _, c in ch]
    for i in range(least, len(v)):
        w = v[max(0, i - win):i]
        m = math.fsum(w) / len(w)
        sd = math.sqrt(math.fsum((x - m) ** 2 for x in w) / (len(w) - 1))      # statistics.stdev works in exact fractions: the same shocks, about 30 times slower
        if sd and abs(v[i]) / sd >= 2 and (last is None or i - last >= gap):
            out.append((ch[i][0], v[i]))
            last = i
    return out


def index_series(con, name):
    return cached(("ix", name), 600, lambda: {d: c for d, c in con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date", (name,))})


def abnormal(con, sector, basket=False):
    """(sessions, log return of the sector minus Nifty 50 per session). Basket: equal weight of today's members."""
    def build():
        n50 = index_series(con, "Nifty 50")
        days = sorted(n50)
        mkt = [None] + [math.log(n50[b] / n50[a]) for a, b in zip(days, days[1:])]
        if not basket:
            x = index_series(con, SECTOR_INDEX.get(sector, "-"))
            own = [None] + [math.log(x[b] / x[a]) if a in x and b in x else None for a, b in zip(days, days[1:])]
        else:
            acc = {}
            mem = [i for (i,) in con.execute("SELECT isin FROM sector_member WHERE rule_sector = ?", (sector,))]
            for i in mem:
                p = con.execute("SELECT date, adj_close FROM price_daily WHERE entity = ? AND adj_close > 0 AND date >= ? ORDER BY date", (i, days[0])).fetchall()
                for (_, a), (d, b) in zip(p, p[1:]):
                    acc.setdefault(d, []).append(math.log(b / a))
            own = [st.mean(acc[d]) if d in acc else None for d in days]
        return days, [None if a is None or b is None else a - b for a, b in zip(own, mkt)]
    return cached(("abn", sector, basket), 1800, build)


def outcomes(con, sector, evs, as_of, basket=False):
    """Every past case: start session, sector minus Nifty 50 over 1, 5 and 20 sessions, VIX the evening before."""
    days, ab = abnormal(con, sector, basket)
    vix = dict(cached(("px", "INDIAVIX"), 600, lambda: T.closes(con, "INDIAVIX", 5000)))
    out, end = [], bisect.bisect_right(days, as_of)
    for d, size in evs:
        i = bisect.bisect_right(days, d)                       # first NSE session after the move was public
        r = {"day": d, "size": size, "vix": vix.get(days[i - 1]) if i else None}
        for k in K:
            w = ab[i:i + k] if i + k <= end else []
            r[k] = None if len(w) < k or any(x is None for x in w) else sum(w) * 100
        if r[1] is not None:
            out.append(r)
    return out


def describe(v):
    if not v:
        return {"n": 0}
    n, m = len(v), st.mean(v)
    sd = st.stdev(v) if n > 1 else None
    return {"n": n, "mean": round(m, 2), "median": round(st.median(v), 2), "worst": round(min(v), 1), "best": round(max(v), 1), "up": sum(x > 0 for x in v), "sd": sd and round(sd, 2), "t": round(m / (sd / math.sqrt(n)), 1) if sd else None}


def history(con, key, sector, sign, as_of):
    """Past cases of this driver moving in this direction. Index first; member basket only when the index has too few cases."""
    def build():
        evs = [(d, c) for d, c in cached(("sh", key, as_of), 1800, lambda: shocks(changes(series(con, key, as_of), SERIES[key][1]))) if c * sign > 0]
        src, oc = "index", outcomes(con, sector, evs, as_of) if sector in SECTOR_INDEX else []
        if sum(o[5] is not None for o in oc) < A["min_cases"]:
            b = outcomes(con, sector, evs, as_of, True)
            if sum(o[5] is not None for o in b) > sum(o[5] is not None for o in oc):
                src, oc = "basket", b
        s = {k: describe([o[k] for o in oc if o[k] is not None]) for k in K}
        vx = [o["vix"] for o in oc if o["vix"]]
        calm = sum(v < 15 for v in vx)
        return {"stats": s, "source": src, "cases": len(oc), "calm": calm, "vix_n": len(vx), "vix": vx, "start": oc[0]["day"] if oc else None}
    return cached(("hist", key, sector, sign, as_of), 900, build)


def regime(h, vix):
    if not h["vix_n"] or not vix:
        return None
    band = T.vix_word(vix)
    same = sum(T.vix_word(v) == band for v in h["vix"])
    return {"ok": same * 2 >= h["vix_n"], "text": f"{same} of {h['vix_n']} past cases came in the same market mood as now (VIX {vix:.0f}, {band})"}


def trial(con, key, sector, as_of):
    """The logged historical search for this driver and sector index: 5 sessions, no lag, all regimes. Nothing is computed here."""
    ent, ix = SERIES.get(key, ("", ""))[0], SECTOR_INDEX.get(sector)
    r = con.execute("""SELECT t_train, p_bh, mean_train_bp, n_train, mean_hold_bp, n_hold, computed_at FROM hypothesis_trial WHERE driver_series IN (?, ?) AND target = ? AND lag = 0 AND window = 5 AND regime = 'all'
                       ORDER BY driver_series = ? DESC, computed_at DESC LIMIT 1""", (ent, ent.replace("_ECB", ""), ix, ent)).fetchone()
    if not r or r[6][:10] > as_of:
        return None
    t, q, mt, nt, mh, nh, _ = r
    return {"t": t, "q": q, "n": nt, "n_hold": nh, "stable": bool(mt and mh and mt * mh > 0 and (nh or 0) >= 5)}


# ---------- exposures ----------
def latest(con, as_of):
    """(stock, line) -> newest filed figure public on or before as_of."""
    def build():
        out = {}
        for r in T.rows(con, """SELECT isin_or_sector AS isin, exposure_id AS e, estimate AS v, data_quality AS dq, verification AS ver, source_url AS url, announced_at AS at FROM exposure_estimate
                                WHERE basis = 'bottom_up' AND estimate IS NOT NULL AND announced_at IS NOT NULL AND substr(announced_at, 1, 10) <= ? ORDER BY announced_at""", as_of):
            out[r["isin"], r["e"]] = r
        return out
    return cached(("exp", as_of), 600, build)


def members(con):
    def build():
        m = {}
        for i, s in con.execute("SELECT isin, rule_sector FROM sector_member"):
            m.setdefault(s, []).append(i)
        return m
    return cached("mem", 600, build)


def margin(con, isin, as_of):
    """EBITDA / revenue over the newest four as-filed quarters public by as_of."""
    def build():
        q = {}
        for pe, b, li, v in con.execute("""SELECT period_end, basis, line_item, value FROM company_financials WHERE isin = ? AND line_item IN ('revenue', 'ebitda') AND superseded_by IS NULL AND period_type NOT LIKE '%Y%'
                                           AND substr(announced_at, 1, 10) <= ? ORDER BY period_end""", (isin, as_of)):
            q.setdefault(b, {}).setdefault(pe, {})[li] = v
        for b in ("consolidated", "standalone"):
            full = [x for _, x in sorted(q.get(b, {}).items()) if x.get("revenue") and x.get("ebitda") is not None][-4:]
            if len(full) == 4:
                return sum(x["ebitda"] for x in full) / sum(x["revenue"] for x in full)
    return cached(("mg", isin, as_of), 1800, build)


def lines(key, sector):
    if key == "inr_usd":
        return [("BU.fx_revenue_share", "Direct", ""), ("BU.fx_cost_share", "Direct", "")]
    m = LINES.get(key, {})
    return [m[sector]] if sector in m else m.get("*", [])


def exposed(con, key, rl, nm, as_of):
    """Every company with a filed figure for this driver, biggest share of revenue first."""
    ex, out = latest(con, as_of), []
    secs = [r["sector"] for r in rl if r["driver"] == key]
    for s in dict.fromkeys(secs + ([x for x in members(con) if x not in secs] if key == "inr_usd" else [])):
        grp = []
        for i in members(con).get(s, []):
            if key == "inr_usd":
                a, b = ex.get((i, "BU.fx_revenue_share")), ex.get((i, "BU.fx_cost_share"))
                if not (a and b) or i not in nm:
                    continue
                v = a["v"] - b["v"]
                grp.append((i, v, "Direct", f"Earns {T.pct(a['v'])} and spends {T.pct(b['v'])} of the parent company's revenue in foreign currency", a, ""))
            else:
                for e, kind, note in lines(key, s):
                    if (i, e) in ex and i in nm:
                        r = ex[i, e]
                        grp.append((i, r["v"], kind, T.exposure_text(e, r["v"]), r, note))
                        break
        size = sorted(abs(g[1]) for g in grp)
        for i, v, kind, text, r, note in grp:
            q = T.quote_of(r["dq"])
            out.append({"isin": i, "symbol": nm[i]["symbol"], "name": nm[i]["name"], "key": s, "sector": T.SECTORS.get(s, T.clean(s)), "share": round(v * 100, 1), "rank": round(100 * bisect.bisect_right(size, abs(v)) / len(size)) if len(size) >= 4 else None,
                        "direct": kind, "text": text, "note": note or None, "ok": r["ver"] == "verified", "page": q[0][0] if q else None, "quote": q[0][1] if q else None, "filed": T.day(r["at"]), "url": r["url"]})
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: (r["direct"] != "Direct", -abs(r["share"]))):
        if r["isin"] not in seen:
            seen.add(r["isin"]); uniq.append(r)
    return uniq


# ---------- weight and projection ----------
def weight(cov, n, t=None, q=None, stable=False, backed=False, why=""):
    """The one confidence rule, used everywhere. Returns the display and its five inputs."""
    nf = 0 if n < 8 else 0.5 if n < 15 else 1.0
    sf = 1.0 if q is not None and q <= 0.05 and abs(t or 0) > 3 else 0.5 if q is not None and q <= 0.20 else 0.0
    cov = max(0.0, min(1.0, cov))
    parts = [("Share of companies or figures backed by filings", 0.30, cov), ("Number of past cases", 0.25, nf), ("Statistical strength after correcting for many tests", 0.20, sf),
             ("Held up on data kept aside", 0.15, 1.0 if stable else 0.0), ("Mechanism backed by filings", 0.10, 1.0 if backed else 0.5)]
    w = round(sum(a * b for _, a, b in parts), 2)
    band = "HIGH" if w >= 0.65 and n >= 15 and stable else "MEDIUM" if w >= 0.40 and n >= 8 else "LOW"
    return {"band": band, "w": w, "n": n, "cov": round(cov * 100), "hold": "stable" if stable else "not stable" if q is not None else "not tested", "parts": [{"what": a, "weight": b, "value": round(c, 2)} for a, b, c in parts], "why": why or None}


def net_share(con, key, sector, isin, as_of):
    """Signed share of revenue that gains when the driver rises, or None when filings do not settle it."""
    ex = latest(con, as_of)
    if key == "inr_usd":
        a, b = ex.get((isin, "BU.fx_revenue_share")), ex.get((isin, "BU.fx_cost_share"))
        return a["v"] - b["v"] if a and b and a["ver"] == b["ver"] == "verified" else None
    if key == "brent" and sector == "aviation":
        r = ex.get((isin, "BU.fuel_cost_share"))
        return -r["v"] if r and r["ver"] == "verified" else None
    return None


def filings_part(con, key, sector, isin, move, as_of, pt):
    s = net_share(con, key, sector, isin, as_of)
    m = margin(con, isin, as_of) if s is not None else None
    if s is None or m is None or m < A["min_margin"]:
        return None
    ebitda = s * move * pt / m
    return {"share": round(s * 100, 1), "margin": round(m * 100, 1), "ebitda": round(ebitda * 100, 2), "price": round(ebitda * A["price_response_5d"] * 100, 2)}


def threshold(con, key, as_of):
    c = [x for _, x in changes(series(con, key, as_of), SERIES[key][1])][-250:]
    return 2 * st.stdev(c) if len(c) > 120 else None


def evidence():
    """Companies' own statements on how much of a cost change they pass on (hand-read, quote checked by scripts/assumption_review.py)."""
    p = ROOT / "data/processed/pass_through_evidence.json"
    return json.loads(p.read_text(encoding="utf-8"))["rows"] if p.exists() else []


def sensitivity(f, hist, pt, resp):
    """What the projection would say under other values of the two assumptions. f is linear in both."""
    if not pt:                                             # the reader typed 0: nothing to scale from
        return []
    v = lambda a, b: A["w_filings"] * f * (a / pt) * (b / resp) + A["w_history"] * hist
    base, alt = v(pt, resp), [(0.5 if pt != 0.5 else 0.7, resp), (pt, 0.15 if resp != 0.15 else 0.25)]
    s = lambda x: f"{x:+.1f}".replace("-", "\u2212")
    return [{"what": f"{a:.0%} reaching profit instead of {pt:.0%}" if b == resp else f"{b:.0%} reaching the price instead of {resp:.0%}", "to": s(v(a, b)) + "%", "by": s(v(a, b) - base) + " points"} for a, b in alt]


def project(con, key, sector, move, as_of, rl, vix, pt=None, isin=None):
    """Conditional 5-session projection of a sector (or one stock in it) against the Nifty 50, with every input."""
    pt = A["pass_through"] if pt is None else pt
    mem = members(con).get(sector, [])
    parts = {i: p for i in mem for p in [filings_part(con, key, sector, i, move, as_of, pt)] if p}
    cov = len(parts) / len(mem) if mem else 0
    rule = next((r for r in rl if r["driver"] == key and r["sector"] == sector), None)
    h = history(con, key, sector, 1 if move > 0 else -1, as_of) if key in SERIES else None
    n = h["stats"][5]["n"] if h else 0
    tr = trial(con, key, sector, as_of)
    w = weight(cov, n, tr and tr["t"], tr and tr["q"], bool(tr and tr["stable"]), bool(rule and rule["disclosure"]))
    out = {"driver": key, "driver_name": D[key][0], "sector": sector, "name": T.SECTORS.get(sector, T.clean(sector)), "weight": w, "n": n, "covered": len(parts), "members": len(mem), "backed": bool(rule and rule["disclosure"]),
           "regime": regime(h, vix) if h else None, "basket": bool(h and h["source"] == "basket")}
    th = threshold(con, key, as_of) if key in SERIES else None
    size = math.log1p(move) if key in SERIES and SERIES[key][1] == "log" and move > -1 else move
    block, weak, hint = [], [], None
    if key not in SERIES:
        block = ["No live price series for this driver, so nothing can be projected."]
    else:
        more = []                                            # what stays in the way however large the move is
        if n < A["min_cases"]:
            more.append(f"Too few past cases: {n}, and {A['min_cases']} are needed.")
        if cov < A["min_coverage"]:
            more.append(f"Filings settle the effect for {len(parts)} of {len(mem)} companies, and half are needed.")
        if isin and isin not in parts:
            more.append("This company's own filings do not settle the effect.")
        if th and abs(size) < th * 0.999:
            lo, hi = (f"\u2212{th:.2f} points", f"+{th:.2f} points") if SERIES[key][1] == "diff" else (f"\u2212{math.ceil(-math.expm1(-th) * 1000) / 10:.1f}%", f"+{math.ceil(math.expm1(th) * 1000) / 10:.1f}%")
            block = [f"The move is too small. We have only measured moves of {lo} or lower and {hi} or higher."]
            hint = f"Enter {lo} or lower, or {hi} or higher, to use the measured cases. " + (f"A larger {'rise' if move > 0 else 'fall'} would still give no projection while the other {'points above stand' if len(more) > 1 else 'point above stands'}." if more else "Nothing else blocks a projection in this direction.")
        block += more
        if tr and tr["t"] is not None and not (abs(tr["t"]) > 3 and (tr["q"] or 0 if tr["q"] is not None else 1) <= 0.05):
            weak.append(f"The logged test found no effect: t {tr['t']:.1f}" + (f", corrected p {tr['q']:.2f}" if tr["q"] is not None else "") + ". It would need t above 3 and corrected p of 0.05 or less.")
        if not out["backed"]:
            weak.append("The link is expected. Filings do not prove it.")
    if block:
        return {**out, "ok": False, "why": " ".join(block), "block": block, "weak": weak, "hint": hint}
    hist = h["stats"][5]
    f = parts[isin]["price"] if isin else st.median(p["price"] for p in parts.values())
    v = A["w_filings"] * f + A["w_history"] * hist["median"]
    if w["band"] == "HIGH" and abs(v) <= hist["sd"]:      # stricter than the score alone: a range that includes zero has no settled direction
        w.update(band="MEDIUM", why="The score alone says high. Held at medium because the range includes zero, so the direction is not settled.")
    div = f * hist["median"] < 0 and min(abs(f), abs(hist["median"])) > 0.1
    return {**out, "ok": True, "move": round(v, 1), "band": hist["sd"], "t": hist["t"], "filings": round(f, 2), "history": hist["median"], "pt": pt, "resp": A["price_response_5d"], "wf": A["w_filings"], "wh": A["w_history"], "updated": T.day(A["updated"]), "sens": sensitivity(f, hist["median"], pt, A["price_response_5d"]),
            "origin": "Your own figure for the first, judgement for the second." if pt != A["pass_through"] else "No filing evidence for this link, so both are assumptions chosen by judgement.",
            "detail": parts.get(isin) if isin else None, "example": None if isin else next(({"symbol": s, **parts[i]} for i, s in [(i, con.execute("SELECT symbol FROM company_classification WHERE isin = ?", (i,)).fetchone()) for i in sorted(parts, key=lambda i: -abs(parts[i]["share"]))[:1]] for s in [s[0] if s else ""]), None),
            "divergence": f"Filings point {'up' if f > 0 else 'down'}, history points {'up' if hist['median'] > 0 else 'down'}. Higher uncertainty." if div else None}


def state(con, key, as_of):
    """The pill: level, 1-day, 5-day and 1-month change, place in the past year. Honest when there is no live series."""
    if key not in SERIES:
        ev = EVENTS.get(key)
        last = con.execute("SELECT effective_at, description FROM event WHERE event_type = ? AND substr(announced_at, 1, 10) <= ? ORDER BY effective_at DESC LIMIT 1", (ev, as_of)).fetchone() if ev else None
        return {"live": False, "text": "This one moves on events, not on a daily price." + (f" Last event on record: {T.day(last[0])}." if last else " We have no event on record for it yet.")}
    s = series(con, key, as_of)
    v, how = [x for _, x in s], SERIES[key][1]
    ch = [c for _, c in changes(s, how)]
    d = lambda k: (v[-1] / v[-1 - k] - 1) * 100 if how == "log" else v[-1] - v[-1 - k]
    old = (date.fromisoformat(as_of) - date.fromisoformat(s[-1][0])).days
    return {"live": True, "level": PRICE_WORD.get(key, "{:.1f}").format(v[-1]), "d1": round(d(1), 2), "d5": round(d(5), 2), "m1": round(d(21), 2), "unit": " pts" if how == "diff" else "%", "pctile": round(100 * sum(x <= v[-1] for x in v[-250:]) / len(v[-250:])),
            "on": T.day(s[-1][0]), "old": old, "fresh": "latest close" if old <= 4 else f"{old} days old", "z": round(T.robust_z(ch), 1), "firing": old <= 4 and abs(T.robust_z(ch)) >= T.MAJOR, "last": d(1) / 100 if how == "log" else d(1)}


def drivers(con):
    d = T.now().date().isoformat()
    ex = latest(con, d)
    return [{"key": k, "name": n, "words": w, "live": k in SERIES, "firing": bool(s.get("firing")), "d1": s.get("d1"), "unit": s.get("unit")} for k, (n, w) in D.items() for s in [cached(("state", k, d), 120, lambda: state(con, k, d))]]


def weekly(s):
    s = s[-260:]
    if not s:
        return []
    p = s[::5] + ([s[-1]] if (len(s) - 1) % 5 else [])
    return [[d, round(v / p[0][1] * 100, 1)] for d, v in p] if p else []


def driver(con, key, as_of=None, move=None, pt=None, isin=None):
    if key not in D:
        raise KeyError(key)
    tod = T.now().date().isoformat()
    as_of = min(as_of or tod, tod)
    nm, rl, s = T.names(con), T.rules(con), state(con, key, as_of)
    vix = next((v for d, v in reversed(T.closes(con, "INDIAVIX", 5000)) if d <= as_of), None)
    diff = key in SERIES and SERIES[key][1] == "diff"
    asked = move is not None
    if key in SERIES and move is None:
        if s["firing"]:
            move = s["last"]
        else:
            c = [abs(x) for _, x in cached(("sh", key, as_of), 1800, lambda: shocks(changes(series(con, key, as_of), SERIES[key][1]))) if x > 0]
            move = round(max(st.median(c) if c else 0, threshold(con, key, as_of) or 0) * 1.05, 3) if diff else math.ceil(max(st.median(c) if c else 0, threshold(con, key, as_of) or 0) * 103) / 100
    filled = None if asked or move is None else f"Filled in from {D[key][0]}: its 1-day move to {s['on']}." if s["firing"] else f"Filled in with a typical large rise in {D[key][0]}, from past cases up to {s['on']}."
    ex = exposed(con, key, rl, nm, as_of)
    mine = [r for r in rl if r["driver"] == key]
    if key == "copper":
        mine = [{"driver": key, "sector": "metals", "direction": "positive", "magnitude": 2, "channel": "Higher metal prices. Found by looking back, so only new cases can confirm it", "disclosure": None}]
    secs, sign = [], 1 if (move or 0) >= 0 else -1
    for r in mine:
        h = history(con, key, r["sector"], sign, as_of) if key in SERIES else None
        exp = {"positive": 1, "negative": -1}.get(r["direction"], 0) * sign
        tr = trial(con, key, r["sector"], as_of)
        st5 = h["stats"][5] if h else {"n": 0}
        secs.append({"key": r["sector"], "name": T.SECTORS.get(r["sector"], T.clean(r["sector"])), "expect": exp, "why": T.clean(r["channel"]), "backed": bool(r["disclosure"]), "stats": h and {str(k): v for k, v in h["stats"].items()}, "basket": bool(h and h["source"] == "basket"),
                     "match": None if not exp or not st5["n"] else st5["up"] if exp > 0 else st5["n"] - st5["up"], "regime": regime(h, vix) if h else None, "tested": tr and {"t": round(tr["t"], 1) if tr["t"] is not None else None, "q": round(tr["q"], 2) if tr["q"] is not None else None, "stable": tr["stable"]},
                     "chart": weekly([(d, c) for d, c in sorted(index_series(con, SECTOR_INDEX.get(r["sector"], "-")).items()) if d <= as_of]) if key in SERIES else [],
                     "proj": project(con, key, r["sector"], move, as_of, rl, vix, pt) if key in SERIES else None})
    secs.sort(key=lambda x: (not (x["proj"] and x["proj"]["ok"]), -(x["proj"]["weight"]["w"] if x["proj"] else 0)))
    evs = [{"on": T.day(a), "text": T.clean(b)[:160]} for a, b in con.execute("SELECT effective_at, description FROM event WHERE event_type = ? AND substr(announced_at, 1, 10) <= ? ORDER BY effective_at DESC LIMIT 8", (EVENTS.get(key), as_of))]
    n_dir = sum(e["direct"] == "Direct" for e in ex)
    out = {"key": key, "name": D[key][0], "as_of": as_of, "state": s, "move": None if move is None else round(move * (1 if diff else 100), 2), "filled": filled, "unit": "points" if diff else "%", "asked": asked, "pt": A["pass_through"] if pt is None else pt, "exposed": ex, "n_direct": n_dir,
           "sectors": secs, "events": evs, "chart": weekly(series(con, key, as_of)) if key in SERIES else [], "stock": {"symbol": nm[isin]["symbol"], "name": nm[isin]["name"]} if isin in nm else None,
           "none": None if ex else "No company on file reports an exposure to this driver. A price correlation is not evidence of exposure, so none is shown.",
           "tested": "The historical search tried this driver against 31 sector indices. Nothing passed every gate, so the history below is description, not a signal." if key in SERIES and key != "aluminium" else "No declared test for this driver. Descriptive only, so no hit rate is shown."}
    T.assert_plain(out, skip=SKIP)
    return out


SKIP = ("page", "url", "key", "sector", "isin", "id", "quote", "headline", "symbol", "src", "day", "words", "driver", "sector_key", "example")


# ---------- sectors ----------
def sector_cell(con, sec, mv, rl, vix, as_of):
    """Strongest firing driver decides the colour. With none firing, show the best-supported link so the reader sees what could move it."""
    cand = []
    for r in rl:
        if r["sector"] == sec and r["driver"] in SERIES:
            m = mv.get(r["driver"])
            fire = bool(m and abs(m["z"]) >= T.MAJOR)
            move = m["chg"] if fire and SERIES[r["driver"]][1] == "log" else m["raw"] if fire else (threshold(con, r["driver"], as_of) or 0) * 1.1
            p = project(con, r["driver"], sec, move, as_of, rl, vix)
            cand.append((fire, p["ok"], p["weight"]["w"], r, m, p))
    if not cand:
        return {"tone": "none", "tag": "No live driver", "weight": weight(0, 0), "proj": None, "firing": False, "link": None}
    fire, ok, _, r, m, p = max(cand, key=lambda c: c[:3])
    tag = f"{m['short']} {'up' if m['sign'] > 0 else 'down'}" if fire else "No active driver"
    tone = "none" if not fire else "mixed" if not ok or p["divergence"] or p["weight"]["band"] == "LOW" or abs(p["move"]) <= 0.5 else "good" if p["move"] > 0 else "bad"
    return {"tone": tone, "tag": tag, "weight": p["weight"], "proj": {"move": p["move"], "band": p["band"], "n": p["n"], "divergence": p["divergence"]} if fire and ok else None, "why": p.get("why") if fire else None, "firing": fire, "link": D[r["driver"]][0], "driver": r["driver"]}


def sectors(con, span="today"):
    k = {"today": 1, "week": 5, "month": 21}[span]
    d = T.now().date()
    mv, rl, (ix, when) = T.moves(con, d), T.rules(con), T.index_moves(con)
    vix = ix.get("INDIA VIX", (0, 0, 0))[2]
    cats = T.catalysts(con, d)
    nm, mem, out = T.names(con), members(con), []
    soon = (d + timedelta(days=30)).isoformat()
    for sec, name in T.TILES:
        s = sorted(index_series(con, name).items())
        move = ix[name.upper()][0] if k == 1 and name.upper() in ix else s[-1][1] / s[-1 - k][1] - 1 if len(s) > k else None
        cell = cached(("cell", sec, d.isoformat(), when), 600, lambda: sector_cell(con, sec, mv, rl, vix, d.isoformat()))
        cat = [{"isin": i, "symbol": nm[i]["symbol"], "text": f"{T.cat_name(e['kind'])}, {T.day(e['event_date'], False)}"} for i in mem.get(sec, []) if i in nm for e in cats.get(i, []) if e["event_date"] <= soon]
        out.append({"key": sec, "name": T.SECTORS[sec], "index": name, "move": None if move is None else round(move * 100, 2), **cell, "catalysts": cat[:4], "size": sum(nm[i]["cr"] for i in mem.get(sec, []) if i in nm)})
    r = {"span": span, "tiles": out, "fresh": f"Index close {T.day(when)}", "shift": f"{soon[:4]} dates carry a {T.shift_risk(soon)}." if T.shift_risk(soon) else None, "firing": [f"{m['say']} {m['size']}" for m in mv.values() if abs(m["z"]) >= T.MAJOR]}
    T.assert_plain(r, skip=SKIP)
    return r


def sector(con, key):
    """The old sector drawer plus projections per driver, most and least exposed names, and catalysts."""
    base = T.sector(con, key)
    d = T.now().date()
    iso, mv, rl, nm = d.isoformat(), T.moves(con, d), T.rules(con), T.names(con)
    vix = T.index_moves(con)[0].get("INDIA VIX", (0, 0, 0))[2]
    ps = []
    for r in rl:
        if r["sector"] != key or r["driver"] not in SERIES:
            continue
        m = mv.get(r["driver"])
        fire = bool(m and abs(m["z"]) >= T.MAJOR)
        move = (m["chg"] if SERIES[r["driver"]][1] == "log" else m["raw"]) if fire else (threshold(con, r["driver"], iso) or 0) * 1.1
        p = project(con, r["driver"], key, move, iso, rl, vix)
        h = history(con, r["driver"], key, 1 if move > 0 else -1, iso)
        ps.append({**p, "firing": fire, "shock": f"{D[r['driver']][0]} {'+' if move > 0 else '−'}{abs(move) * (1 if SERIES[r['driver']][1] == 'diff' else 100):.{2 if SERIES[r['driver']][1] == 'diff' else 1}f}{' points' if SERIES[r['driver']][1] == 'diff' else '%'}", "past": h["stats"][5]})
    ps.sort(key=lambda p: (not p["firing"], not p["ok"], -p["weight"]["w"]))
    pick = next((p["driver"] for p in ps if exposed(con, p["driver"], [r for r in rl if r["sector"] == key], nm, iso)), None)
    ex = [e for e in exposed(con, pick, [r for r in rl if r["sector"] == key], nm, iso) if e["key"] == key] if pick else []
    cats = T.catalysts(con, d)
    cat = [{"isin": i, "name": nm[i]["name"], "text": f"{T.cat_name(e['kind'])}, {T.dated(e['event_date'])}"} for i in members(con).get(key, []) if i in nm for e in cats.get(i, [])][:6]
    out = {**base, "projections": ps, "by": pick and D[pick][0], "most": ex[:3], "least": ex[-3:][::-1] if len(ex) >= 6 else [], "catalysts": cat, "driver": pick}
    T.assert_plain(out, skip=SKIP)
    return out


def stock_extra(con, isin, sh):
    """Projection per firing driver, past behaviour and paper results for the stock drawer."""
    d = T.now().date()
    iso, mv, rl = d.isoformat(), T.moves(con, d), T.rules(con)
    vix = T.index_moves(con)[0].get("INDIA VIX", (0, 0, 0))[2]
    secs = [s for s, m in members(con).items() if isin in m]
    ps, hs = [], []
    for s in secs:
        for r in rl:
            k = r["driver"]
            if r["sector"] != s or k not in SERIES:
                continue
            m = mv.get(k)
            if m and abs(m["z"]) >= T.MAJOR:
                ps.append(project(con, k, s, m["chg"] if SERIES[k][1] == "log" else m["raw"], iso, rl, vix, isin=isin))
            for sg in (1, -1):
                x = history(con, k, s, sg, iso)["stats"][5]
                if x["n"] >= A["min_cases"]:
                    hs.append({"text": f"{D[k][0]} {'up' if sg > 0 else 'down'} sharply: {T.SECTORS.get(s)} beat the Nifty 50 in {x['up']} of {x['n']} cases over five days; median {x['median']:+.1f}%, worst {x['worst']:+.1f}%", "rank": r["magnitude"]})
    hs.sort(key=lambda h: -h["rank"])
    past = [f"{T.day(a)}: {k}-day result {n / 100:+.2f}% against the Nifty 500 after costs (paper)" for a, k, n in con.execute("SELECT logged_on, hold, net_after_tax_bp FROM paper_attribution WHERE symbol = ? AND status = 'closed' AND as_of = (SELECT max(as_of) FROM paper_attribution)", (sh["symbol"],))]
    ex = {e: r["v"] for (i, e), r in latest(con, iso).items() if i == isin}
    pick = "inr_usd" if "BU.fx_revenue_share" in ex else "brent" if ("BU.fuel_cost_share" in ex or "BU.raw_material_share" in ex) else None
    return {"projections": ps, "combined": "Several of its drivers are moving at once. Their effects overlap, so do not add these projections together; a correlation-adjusted total is not built." if sum(p["ok"] for p in ps) > 1 else None,
            "analogs": [h["text"] for h in hs[:4]], "past": past, "driver": pick}


# ---------- news flowchart ----------
def flow(con, nid):
    """News -> drivers -> sectors -> linked sectors -> stocks, 15 boxes at most. Solid only with filings AND a logged test behind the link."""
    from live_news import driver_match
    n = T.rows(con, "SELECT news_id, headline, source, source_type, source_url, announced_at, isin FROM news_item WHERE news_id = ?", nid)
    if not n:
        raise KeyError(nid)
    n = n[0]
    rl, nm, d = T.rules(con), T.names(con), T.now().date().isoformat()
    ln = T.rows(con, "SELECT driver, rule_sector, isin FROM news_link WHERE news_id = ?", nid)
    hits = {k: m for k in dict.fromkeys(x["driver"] for x in ln if x["driver"]) for m in [driver_match(k, n["headline"])] if m}
    named = [i for i in dict.fromkeys([n["isin"], *(x["isin"] for x in ln)]) if i in nm][:3]
    url = n["source_url"] if re.match(r"https?://", n["source_url"] or "") else None
    nodes, edges = [{"id": "news", "col": 0, "name": "This news", "tone": "news", "url": url}], []
    add = lambda **k: None if any(x["id"] == k["id"] for x in nodes) else nodes.append(k)
    sign_known, first, score = True, [], {}
    for k in list(hits)[:3]:
        sg = T.headline_sign(n["headline"], hits[k].span())
        sign_known &= bool(sg)
        add(id="d:" + k, col=1, name=D[k][0] if k in D else T.clean(k), tone="good" if sg > 0 else "bad" if sg < 0 else "grey", key=k, word="up" if sg > 0 else "down" if sg < 0 else "direction unclear")
        edges.append({"a": "news", "b": "d:" + k, "sign": 0, "solid": True, "w": 1})
        for r in [r for r in rl if r["driver"] == k]:
            score.setdefault(r["sector"], []).append((r["magnitude"], k, r, sg))
    # the strongest links first; a driver never loses its last sector
    for sec, v in sorted(score.items(), key=lambda x: -sum(y[0] for y in x[1]))[:4]:
        net = sum({"positive": 1, "negative": -1}.get(r["direction"], 0) * (sg or 1) * m for m, _, r, sg in v)
        solid = any(r["disclosure"] and trial(con, k, sec, d) for _, k, r, _ in v)
        add(id="s:" + sec, col=2, name=T.SECTORS.get(sec, T.clean(sec)), tone="mixed" if not net else "good" if net > 0 else "bad", key=sec, solid=solid)
        first.append((sec, net))
        for m, k, r, sg in v:
            tr = trial(con, k, sec, d)
            edges.append({"a": "d:" + k, "b": "s:" + sec, "sign": {"positive": 1, "negative": -1}.get(r["direction"], 0) * (sg or 1), "solid": bool(r["disclosure"] and tr), "w": m, "why": T.clean(r["channel"])})
    if not hits:
        for i in named:
            for s in [s for s, m in members(con).items() if i in m][:1]:
                add(id="s:" + s, col=2, name=T.SECTORS.get(s, T.clean(s)), tone="grey", key=s, solid=False)
                edges.append({"a": "news", "b": "s:" + s, "sign": 0, "solid": False, "w": 1, "why": "same sector as the company named"})
                first.append((s, 0))
    ind = []
    for a, b, dr, ch in con.execute("SELECT from_sector, to_sector, direction, channel FROM sector_link"):
        src = next((x for x in first if x[0] == a), None)
        if src and b not in score and len({x[0] for x in ind} | {b}) <= 3 and not any(x["id"] == "s:" + b for x in nodes if x["col"] == 2):
            net = {"positive": 1, "negative": -1}.get(dr, 0) * (1 if src[1] > 0 else -1 if src[1] < 0 else 0)
            add(id="i:" + b, col=3, name=T.SECTORS.get(b, T.clean(b)), tone="good" if net > 0 else "bad" if net < 0 else "grey", key=b, solid=False)
            edges.append({"a": "s:" + a, "b": "i:" + b, "sign": net, "solid": False, "w": 1, "why": T.clean(ch)})
            ind.append((b, ch))
    ex = {}
    for k in hits:
        for e in exposed(con, k, [r for r in rl if r["driver"] == k], nm, d):
            ex.setdefault(e["key"], []).append(e["isin"])
    picks = [(i, None) for i in named]
    for s, _ in first:                                          # the most exposed on file, else the largest, one or two per sector
        for i in (ex.get(s) or sorted((x for x in members(con).get(s, []) if x in nm), key=lambda x: -nm[x]["cr"]))[:2 if len(first) < 3 else 1]:
            picks.append((i, s))
    for i, s in picks:
        if sum(x["col"] == 4 for x in nodes) < 5 and len(nodes) < 15:
            add(id="k:" + i, col=4, name=nm[i]["symbol"], tone=next((x["tone"] for x in nodes if x["id"] == f"s:{s}"), "grey"), key=i, full=nm[i]["name"])
            edges.append({"a": f"s:{s}" if s else "news", "b": "k:" + i, "sign": 0, "solid": not s, "w": 1, "why": "named in the news" if not s else "most exposed on file" if i in ex.get(s, []) else "largest in the sector"})
    word = lambda t: {"good": "helped", "bad": "hurt", "mixed": "mixed"}.get(t, "unclear")
    out = {"id": nid, "headline": n["headline"], "at": n["announced_at"], "source": T.clean(n["source"]).replace("NSE corporate announcements", "Company filing"), "url": url, "nodes": nodes, "edges": edges,
           "known": sign_known and bool(hits), "direct": [f"{x['name']} ({word(x['tone'])})" for x in nodes if x["col"] == 2], "indirect": [f"{x['name']} ({next((T.clean(c).lower() for b, c in ind if b == x['key']), '')})" for x in nodes if x["col"] == 3],
           "dashed": sum(not e["solid"] for e in edges), "company_only": not hits}
    T.assert_plain(out, skip=SKIP + ("a", "b"))
    return out


# ---------- methodology ----------
TEST = {"text_flags_post_transcript_drift": ("text", "Do evasive earnings calls lead to weaker prices afterwards?"), "forward_hypotheses_protocol": ("macro", "Does copper moving sharply predict metal stocks? Scored on new cases only"),
        "results_reaction_pit_membership": ("event", "Are big moves on results real, or an artefact of today's index list?"), "disclosure_gaps_post_transcript_drift": ("gap", "Do companies that stop giving a figure underperform afterwards?"),
        "budget_sector_reaction": ("macro", "How do sectors move in the week after a Union Budget?"), "post_results_overreaction_long": ("event", "Buy five days after a big drop on results, hold 20 days"),
        "post_results_jump_drift_long": ("event", "Buy five days after a big jump on results, hold 20 days"), "results_revenue_surprise_drift_forward": ("event", "Do companies that beat revenue estimates keep rising?"),
        "exploratory_longs": ("factor", "Paper ideas where the price assumes less growth than the company delivers"), "module_event_study": ("macro", "How did six sectors behave around macro shocks?"),
        "news_direction_calibration_review": ("macro", "How often does a news headline point a sector the right way?"), "projection_assumption_review": ("factor", "How much of a currency or oil move stays in company profits?"),
        "revenue_acceleration_drift_long": ("event", "Buy after sales growth suddenly speeds up, hold 20 days"), "projection_price_response_review": ("factor", "How much of a profit change reaches the share price in five days?")}


def tests(con):
    sel = T.body(con, "selective_long_screen")
    rs = T.rows(con, "SELECT test_id, name, declared_at, run_at, n, verdict, result FROM test_registry ORDER BY test_id")
    base = lambda n: re.sub(r"_v\d+.*$", "", n)
    newest = {}
    for r in rs:
        newest[base(r["name"])] = r["test_id"]
    out = []
    for r in rs:
        b, v, res = base(r["name"]), r["verdict"] or "", json.loads(r["result"]) if r["result"] else {}
        x = {"id": r["test_id"], "declared": T.day(r["declared_at"]), "n": r["n"], "effect": None, "p": None, "q": None, "holdout": None, "gates": "No"}
        if b.startswith("breadth_gate3_module_"):
            ind = T.clean(b[21:]).lower().replace("it services", "IT services").replace("it enabled", "IT enabled")
            k = re.match(r"(\d+) admitted, effective breadth ([\d.]+)", v)
            x.update(cat="factor", what=f"Which filed cost and currency figures tell {ind} companies apart?", status="Descriptive" if r["n"] else "Not run", gates="Not an edge test", says=f"{k[1]} figures kept; they carry about {k[2]} independent views." if k and r["n"] else T.clean(re.sub(r"^not run: ", "", v)) or "Declared, then replaced before it ran.")
        else:
            cat, what = TEST.get(b, ("event", T.clean(b)))
            x.update(cat=cat, what=what, status="In progress", says="Waiting for new cases.")
            if b == "text_flags_post_transcript_drift" and res.get("primary_z5"):
                p = res["primary_z5"]
                x.update(status="No edge found", effect=f"{p['diff']:+.2f} sd", p=round(p["p_perm"], 2), holdout="None possible", says="Flagged calls did no worse than the others. Tested, no edge found.")
            elif b == "results_reaction_pit_membership":
                x.update(status="Descriptive", effect=f"{(res['pit']['rate'] - res['fixed']['rate']) * 100:+.1f} points", gates="Not an edge test", says="Results days move prices a lot on either list. It says nothing about direction.")
            elif b in ("post_results_overreaction_long", "post_results_jump_drift_long"):
                t = (sel.get("backtest" if "over" in b else "backtest_jump") or {})
                tr, ho = t.get("train") or {}, t.get("holdout") or {}
                g = lambda d, *ks: next((d[k] for k in ks if d.get(k) is not None), None)
                mt, mh = g(tr, "mean_net_bp", "mean_bp", "mean"), g(ho, "mean_net_bp", "mean_bp", "mean")
                x.update(status="No edge found", n=g(tr, "n"), effect=None if mt is None else f"{mt / 100:+.2f}% a trade (t {g(tr, 't'):.1f})", holdout=None if mh is None else f"{mh / 100:+.2f}% (n {g(ho, 'n')})", says="Lost to the index. Tested, no edge found." if "over" in b else "Worked before 2025, then faded on the data kept aside, and lived mostly in hard-to-trade stocks. Not used.")
            elif b == "revenue_acceleration_drift_long" and res.get("train"):
                tr, ho = res["train"], res["holdout"]
                x.update(status="No edge found", n=tr["n"] + ho["n"], effect=f"{tr['mean_bp'] / 100:+.2f}% a trade (t {tr['t']:.1f})", holdout=f"{ho['mean_bp'] / 100:+.2f}% (n {ho['n']})", says="Too weak before 2026 and negative on the 2026 data kept aside.")
            elif b == "budget_sector_reaction":
                x.update(status="No edge found", n=10, gates="Not an edge test", says="One of 24 five-day results stood out, about what chance gives.")
            elif b == "module_event_study":
                x.update(status="Descriptive", gates="Not an edge test", says="No usable pattern.")
            elif b == "news_direction_calibration_review":
                x.update(status="Descriptive", gates="Not an edge test", says=news_rate(con)["text"])
            elif b in ("projection_assumption_review", "projection_price_response_review"):
                x.update(status="Descriptive", gates="Not an edge test", says="Nothing good enough to replace the assumption." if "assumption" in b else "Only a floor can be measured, so the assumption stays.")
            elif b == "exploratory_longs":
                x.update(n=con.execute("SELECT count(*) FROM exploratory_log").fetchone()[0], gates="Not an edge test", says="Paper ideas with rules fixed in advance. Never counted as proof.")
            elif r["run_at"]:
                x["says"] = "No new case has closed yet." if not r["n"] else T.clean(v)
            if newest[b] != r["test_id"] and x["status"] == "In progress":
                x.update(status="Replaced", says=f"Replaced by test #{newest[b]} before it had a result.")
        out.append(x)
    n, adm = con.execute("SELECT count(*), sum(admitted) FROM hypothesis_trial").fetchone()
    out.append({"id": None, "declared": "16 Dec 2026", "n": n, "effect": None, "p": None, "q": None, "holdout": "Checked for each", "gates": "No", "cat": "macro", "what": "Historical search: do macro shocks predict sector moves?", "status": "No edge found", "says": f"{n:,} combinations tried, {adm or 0} passed every gate."})
    rank = {"Confirmed": 0, "In progress": 1, "No edge found": 2, "Descriptive": 3, "Replaced": 4, "Not run": 5}
    return sorted(out, key=lambda x: (rank[x["status"]], -(x["n"] or 0)))


def coin(k, n):
    """Exact two-sided chance of a split at least this uneven if every call were a coin toss."""
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(k, n - k) + 1)) / 2 ** n)


def corrected():
    """The last correction of scored news results, in plain words (written by the rescore, data/processed/score_corrections.json)."""
    p = ROOT / "data/processed/score_corrections.json"
    if not p.exists():
        return None
    c = json.loads(p.read_text(encoding="utf-8")); b, a = c["before"], c["after"]
    return {"on": T.day(c["on"]), "short": f"Corrected {T.day(c['on'])}.",
            "text": f"Corrected {T.day(c['on'])}: {c['rows']} scored results had used a wrong index price, because {c['reason']}. Rescored with the official close, the count went from {b['news_hits']} to {a['news_hits']} right of {a['news_rows']}, and from {b['sector_day_hits']} to {a['sector_day_hits']} of {a['sector_days']} sector days. The old results are kept in a backup."}


def news_rate(con):
    """Live hit rate of news-driven sector directions at one session, with headlines that repeat the same bet counted once beside it."""
    def build():
        r = con.execute("""SELECT count(*), sum(hit), count(DISTINCT start_date), count(DISTINCT target || start_date || expected_sign), count(DISTINCT CASE WHEN hit = 1 THEN target || start_date || expected_sign END)
                           FROM forward_prediction WHERE pred_id LIKE 'news|%' AND horizon_d = 1 AND hit IS NOT NULL AND suppressed_reason IS NULL""").fetchone()
        n, k, s, un, uk = (x or 0 for x in r)
        if not n:
            return {"n": 0, "text": "No news direction has been scored yet.", "more": ""}
        near = coin(uk, un) > 0.05
        return {"n": n, "hits": k, "text": f"Historical direction hit rate: {k}/{n} ({k / n:.1%}){', near chance' if near else ''}. Treat as descriptive only, not a validated signal.",
                "more": f"Many headlines repeat the same bet. Counted once each, {uk} of {un} sector days went the expected way, over {s} trading day{'' if s == 1 else 's'}.", "fixed": corrected()}
    return cached("news_rate", 120, build)


def news_review(con):
    """The stored breakdown (a declared, descriptive review rerun every evening), in plain words."""
    r = con.execute("SELECT test_id, run_at, result FROM test_registry WHERE name = 'news_direction_calibration_review_v1' AND result IS NOT NULL").fetchone()
    if not r:
        return None
    d, by = json.loads(r[2]), {"driver": "Driver", "timing": "Time of the headline", "source": "Source", "evidence": "Link", "regime": "Market mood", "sector": "Sector"}
    cell = [{"by": by[c["by"]], "name": D[c["name"]][0] if c["name"] in D else T.SECTORS.get(c["name"], c["name"][0].upper() + c["name"][1:]), "hits": f"{c['hits']} of {c['units']}", "p": c["p"], "q": c["q"]} for c in d["cells"] if "q" in c]
    c, g = d["causes"], d["lags"]
    say = lambda x: f"{x['hits']} of {x['units']} over {x['sessions']} start day{'' if x['sessions'] == 1 else 's'}" if x["units"] else "none closed yet"
    return {"test": r[0], "on": T.day(r[1]), "cells": cell, "small": len(d["cells"]) - len(cell), "why": [
        f"{c['rows_hypothesis']} of {d['rows']} calls rest on links that no filing has confirmed.", f"{c['rows_in_session']} came from headlines published during trading, but the score starts at the previous close, so part of the move came before the headline.",
        f"On {c['sector_days_pulled_both_ways']} of {c['sector_days']} sector days, headlines pointed the same sector both ways.", f"{d['headlines']} headlines made all {d['rows']} calls, so the calls are far from independent.",
        f"Splits, demergers and the like touched {c['sector_days_with_corporate_action']} sector days; index changes or block deals {c['sector_days_with_index_change_or_block_deal']}.",
        "The size of the driver's move is not used, and neither is whether the news was a surprise. We have no forecast data to measure surprise."],
        "lags": f"Same day: {d['pooled']['hits']} of {d['pooled']['units']}. The next day alone: {say(g['next session alone'])}. Three days: {say(g['3 sessions'])}.",
        "verdict": "Some subgroups deserve a new, separately declared forward test: " + ", ".join(T.clean(x) for x in d["worth_testing"]) + "." if d["worth_testing"] else "No subgroup stands out after correcting for the number looked at. Nothing here is used as a signal."}


def assumptions(con):
    """Where the two judgement numbers came from, what was tried to replace them, and what happened."""
    R = {n: json.loads(x) for n, x in con.execute("SELECT name, result FROM test_registry WHERE name IN ('projection_assumption_review_v1', 'projection_price_response_review_v1') AND result IS NOT NULL")}
    k, g = (R.get("projection_assumption_review_v1") or {}).get("keep") or [], (R.get("projection_price_response_review_v1") or {}).get("g")
    ph = next((x for x in k if x["met_declared_rule"] and not x["usable"]), None)
    met = sum(x["met_declared_rule"] for x in k)
    return {"rows": [{"what": "Share of the move that reaches profit", "now": f"{A['pass_through']:.0%}", "origin": f"Judgement, {T.day(A['updated'])}",
                      "tried": f"Margin changes against driver moves, {len(k)} driver and sector pairs, 8 quarters each. {met} met the rule set in advance"
                               + (f" ({T.SECTORS[ph['sector']].lower()}, {ph['median']:.0%}), but its margins rose as much when the rupee was quiet ({ph['margin_change_driver_quiet']:+.1f} points against {ph['margin_change_driver_moving']:+.1f}), so that is a trend." if ph else ".") if k else "Not reviewed yet.", "result": "Kept as an assumption"},
                     {"what": "Share of a profit change that reaches the price in 5 days", "now": f"{A['price_response_5d']:.0%}", "origin": f"Judgement, {T.day(A['updated'])}",
                      "tried": f"Price reaction to reported yearly profit growth, {g['quarters']} quarters: {g['median_slope']:.0%}, and {g['holdout_last4']:.0%} in the last four. Most reported growth is expected beforehand, so this is a floor. It hints that {A['price_response_5d']:.0%} may be too high." if g else "Not reviewed yet.", "result": "Kept as an assumption"}],
            "said": [{"symbol": r["symbol"], "on": T.day(r["announced_at"]), "page": r["page"], "quote": r["quote"], "url": r["url"], "input": r["input"],
                      "share": "Not a single figure" if r["passed_on"] is None else f"{r['passed_on'][0]:.0%} to {r['passed_on'][1]:.0%}" if isinstance(r["passed_on"], list) else f"{r['passed_on']:.0%}"} for r in evidence()]}


def calibration():
    p = ROOT / "state/projection_log.jsonl"
    rs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
    done = {r["id"]: r for r in rs if r["kind"] == "outcome"}
    return [{"on": T.day(r["day"]), "text": f"{r['shock']}: {r['name']} projected {r['move']:+.1f}% ± {r['band']:.1f}", "actual": f"{done[r['id']]['actual']:+.1f}%" if r["id"] in done else None, "ok": abs(done[r["id"]]["actual"] - r["move"]) <= r["band"] if r["id"] in done else None} for r in rs if r["kind"] == "projection"][::-1]


# declared in scripts/industry_factors.py; nothing beyond the first line is built
SCOPE = [(m["what"], m["state"]) for m in industry_factors.MODULES]      # declared in scripts/industry_factors.py


def method(con):
    one = lambda q, *a: T.one(con, q, *a)
    iso = T.now().date().isoformat()
    rl, pol = T.rules(con), T.body(con, "policy_state")
    sub = {}
    for (i, e), r in latest(con, iso).items():
        if r["ver"] == "verified":
            sub.setdefault(i, 0); sub[i] += 1
    q_all, q_new = one("SELECT count(DISTINCT isin) FROM company_financials"), one("SELECT count(DISTINCT isin) FROM company_financials WHERE period_end = (SELECT max(period_end) FROM company_financials)")
    left = 502 - q_new
    lib = None
    try:
        import sqlite3
        L = sqlite3.connect(f"file:{(ROOT / 'data/library.db').as_posix()}?mode=ro", uri=True)
        lib = (L.execute("SELECT count(*) FROM doc").fetchone()[0], L.execute("SELECT count(*) FROM doc WHERE announced_at IS NOT NULL").fetchone()[0])
        L.close()
    except Exception:
        pass
    sc = T.score(con, T.now().date())
    nr = news_rate(con)
    doing = [{"k": "Quarterly results as filed", "v": f"{q_new} of 502 companies have the newest quarter; {q_all} have at least one", "more": f"About {math.ceil(left / 80)} more nights at 80 a night, where the exchange has them."},
             {"k": "Calls and annual reports", "v": f"{lib[0]:,} documents searchable, {lib[1]:,} with a filing date" if lib else "Search library not available", "more": "Undated documents never appear in a dated search."},
             {"k": "Exposures read from annual reports", "v": f"{len(sub)} companies with at least one quote-checked figure", "more": f"{one('SELECT count(DISTINCT module) FROM module_admission')} industry groups compared so far."},
             {"k": "Event history", "v": f"{one('SELECT count(*) FROM event'):,} events", "more": f"Only {one('SELECT count(*) FROM event WHERE surprise_measured = 1')} have a measured surprise; the rest are dates only."},
             {"k": "Driver to sector links", "v": f"{sum(bool(r['disclosure']) for r in rl)} of {one('SELECT count(*) FROM transmission_rule')} backed by company filings", "more": "The rest are hypotheses and are drawn dashed."},
             {"k": "Paper results", "v": sc["text"], "more": sc["next"]},
             {"k": "News-driven sector calls, next day", "v": nr["text"], "more": nr["more"]}]
    fl = [{"k": T.FLAGS.get(k, T.clean(k)), "v": "On" if f["on"] else "Off" if f["on"] is False else T.clean(f.get("note") or "Not enough data").capitalize()} for k, f in (pol.get("regime", {}).get("flags") or {}).items()]
    af = sorted((ROOT / "outputs").glob("integrity_audit_*.json"))
    au = json.loads(af[-1].read_text(encoding="utf-8")) if af else {}
    dup = au.get("duplicates", {})
    checks = [{"k": "No duplicate prices, events or quarterly figures", "ok": not any(dup.get(k) for k in ("price_daily", "event", "company_financials"))},
              {"k": "Finding numbers stay stable after each nightly run", "ok": not one("SELECT count(*) FROM disclosure_gap g WHERE detector_id LIKE '%universe%' AND NOT EXISTS (SELECT 1 FROM gap_identity i WHERE i.gap_id = g.gap_id)")},
              {"k": "Wrongly scaled filing (Coromandel, March 2026) still refused", "ok": not one("SELECT count(*) FROM company_financials f JOIN entity_alias a USING (isin) WHERE a.alias = 'COROMANDEL' AND f.period_end = '2026-03-31'")},
              {"k": "Analyst estimates used only where they match filings", "ok": bool(one("SELECT count(*) FROM estimate_basis WHERE status = 'ok'"))},
              {"k": "No background job failing", "ok": not one("SELECT count(*) FROM worker_status WHERE fails > 0")}]
    dn = {"gap.disappearance": "Stopped giving a figure (hotels)", "gap.disappearance_universe": "Stopped giving a figure (all sectors)", "gap.moving_target": "Moved a target", "gap.peer_asymmetry_universe": "Leaves out a figure peers give"}
    op = {r["detector"]: r for r in T.rows(con, "SELECT * FROM detector_quality_operator")}
    det = [{"name": dn.get(r["detector"]) or re.sub(r"^guidance\.v?", "Growth guidance reader v", r["detector"]), "n": r["n_labelled"], "wrong": f"{r['fpr']:.0%}" if r["fpr"] is not None else None, "frozen": "frozen" in (r["status"] or ""), "yours": op.get(r["detector"], {}).get("n_labelled", 0)} for r in T.rows(con, "SELECT * FROM detector_quality")]
    lab = {"BU.fx_cost_share": "currency costs", "BU.fx_revenue_share": "currency earnings", "BU.fuel_cost_share": "fuel", "BU.raw_material_share": "materials", "BU.operating_leverage": "staff cost", "BU.floating_debt_share": "floating debt", "BU.seasonality_h2_share": "seasonality"}
    ind = {}
    for m, e, dec, g, tid in con.execute("SELECT module, exposure_id, decision, breadth_gain, test_id FROM module_admission ORDER BY module, breadth_gain DESC"):
        x = ind.setdefault(m, {"name": T.clean(m).replace("It ", "IT "), "kept": [], "test": tid, "n": one("SELECT n FROM test_registry WHERE test_id = ?", tid)})
        if dec == "admitted":
            x["kept"].append(lab.get(e, T.clean(e)))
    W = weight(0.6, 12, 2.1, 0.4, True, False)
    ex = None
    vix = T.index_moves(con)[0].get("INDIA VIX", (0, 0, 0))[2]
    for k, s, m in (("brent", "aviation", 0.10), ("inr_usd", "it_services", 0.02)):
        p = project(con, k, s, m, iso, rl, vix)
        if p["ok"]:
            ex = {**p, "shock": f"{D[k][0]} {m:+.0%}"}
            break
    out = {"assume": {**A, "updated": T.day(A["updated"]), "note": None}, "example": ex, "weight": W, "tests": tests(con), "doing": doing, "flags": fl, "checks": checks, "audit": T.day(af[-1].stem[-10:]) if af else None, "detectors": det,
           "industries": sorted(ind.values(), key=lambda x: -(x["n"] or 0)), "calibration": calibration()[:5], "news_review": news_review(con), "assumptions": assumptions(con), "calibrated": len([c for c in calibration() if c["actual"]]),
           "changes": [{"on": a[:16].replace("T", " "), "text": re.sub(r"\S*[\\/]\S+", "", T.clean(b))[:240]} for a, b in con.execute("SELECT made_at, reason FROM data_correction ORDER BY made_at DESC LIMIT 20")],
           "scope": [{"what": a, "state": b} for a, b in SCOPE], "limits": [{"k": "Crude, dollar, yields, gold, gas", "v": f"{(date.fromisoformat(iso) - date.fromisoformat(series(con, 'brent', iso)[0][0])).days / 365:.0f} years loaded. 30 to 45 years exist for some series."}, {"k": "Sector indices", "v": "2019 at the earliest; several start between 2021 and 2026."},
                      {"k": "Annual reports", "v": "One year loaded (2025-26). 15 to 20 years are reliable for most companies, older ones patchy."}, {"k": "Earnings calls", "v": "2024 onward for most names. Indian companies began hosting calls around 2005 to 2010."}]}
    T.assert_plain(out, skip=SKIP + ("assume",))
    return out


# ---------- calibration log (written by hand or by a job the operator approves; the server never writes) ----------
def log_projections(con):
    """Append today's projections for firing drivers before their outcome exists, and the outcome of those whose 5 sessions have closed."""
    p = ROOT / "state/projection_log.jsonl"
    rs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
    have, done, new = {r["id"] for r in rs if r["kind"] == "projection"}, {r["id"] for r in rs if r["kind"] == "outcome"}, []
    d = T.now().date()
    iso, mv, rl = d.isoformat(), T.moves(con, d), T.rules(con)
    vix = T.index_moves(con)[0].get("INDIA VIX", (0, 0, 0))[2]
    for r in rl:
        m = mv.get(r["driver"])
        if r["driver"] in SERIES and m and abs(m["z"]) >= T.MAJOR:
            move = m["chg"] if SERIES[r["driver"]][1] == "log" else m["raw"]
            q, i = project(con, r["driver"], r["sector"], move, iso, rl, vix), f"{m['on']}|{r['driver']}|{r['sector']}"
            last = max(index_series(con, "Nifty 50"))
            if q["ok"] and i not in have and last <= m["on"]:            # never after the first session of its own window has closed
                new.append({"kind": "projection", "id": i, "day": m["on"], "logged_at": T.now().isoformat(timespec="seconds"), "shock": f"{m['say']} {m['size']}", "name": q["name"], "sector": r["sector"], "basket": q["basket"], "move": q["move"], "band": q["band"], "assumptions": A})
    for r in rs:
        if r["kind"] == "projection" and r["id"] not in done:
            o = outcomes(con, r["sector"], [(r["day"], 0)], iso, r["basket"])
            if o and o[0][5] is not None:
                new.append({"kind": "outcome", "id": r["id"], "scored_at": T.now().isoformat(timespec="seconds"), "actual": round(o[0][5], 2)})
    if new:
        with p.open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in new)
    return new


def _selftest(con=None):
    w = weight(1, 15, 3.5, 0.01, True, True)
    assert w["band"] == "HIGH" and w["w"] == 1.0 and weight(1, 15, 3.5, 0.01, False, True)["band"] == "MEDIUM" and weight(1, 7, 3.5, 0.01, True, True)["band"] == "LOW"
    assert weight(0.73, 12, 1.0, 0.9, True, False)["w"] == 0.54 and weight(0.2, 9)["band"] == "LOW"
    assert describe([1.0, -1.0, 3.0]) == {"n": 3, "mean": 1.0, "median": 1.0, "worst": -1.0, "best": 3.0, "up": 2, "sd": 2.0, "t": 0.9}
    s = sensitivity(-2.0, -1.0, 0.7, 0.25)
    assert [x["by"] for x in s] == ["+0.3 points", "+0.4 points"] and not sensitivity(0, 1, 0, 0.25) and coin(5, 10) == 1.0 and round(coin(0, 10), 4) == 0.002
    ch = [(f"d{i:04}", 0.01 * (-1) ** i) for i in range(300)]
    ch[200] = ("d0200", 0.05); ch[210] = ("d0210", 0.06); ch[230] = ("d0230", -0.07)
    assert [d for d, _ in shocks(ch)] == ["d0200", "d0230"]              # the one 10 observations later belongs to the first
    if con is None:
        return
    # same cases as the stored analog table (its cells are split by size and regime; here they are pooled)
    iso = con.execute("SELECT max(through_date) FROM analog_summary").fetchone()[0]
    for key, sec in (("brent", "autos"), ("us10y", "real_estate"), ("inr_usd", "it_services")):
        for sg in (1, -1):
            got = history(con, key, sec, sg, iso)
            want = con.execute("SELECT sum(n), sum(n * mean_bp) / sum(n), min(n) FROM analog_summary WHERE rule_driver = ? AND sign = ? AND sector_index = ? AND k = 5", (key, sg, SECTOR_INDEX[sec])).fetchone()
            assert got["stats"][5]["n"] == want[0], (key, sec, sg, got["stats"][5], want)
    few = project(con, "global_risk_off", "it_services", -0.1, iso, T.rules(con), 13)      # every blocker is named, not only the first
    assert not few["ok"] and len(few["block"]) == 3 and few["hint"] and few["weak"] and "too small" in few["block"][0], few
    assert not project(con, "copper", "metals", 0.05, iso, T.rules(con), 13)["ok"]          # no filed exposure, so no projection


if __name__ == "__main__":
    import sqlite3
    sys.stdout.reconfigure(encoding="utf-8")
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    _selftest(c)
    a = sys.argv[1:]
    r = log_projections(c) if a == ["log"] else method(c) if a[:1] == ["method"] else sectors(c) if a[:1] == ["sectors"] else flow(c, a[1]) if a[:1] == ["flow"] else driver(c, a[0], move=float(a[1]) if len(a) > 1 else None) if a else "explore selftest ok"
    print(json.dumps(r, ensure_ascii=False, indent=1) if not isinstance(r, str) else r)
