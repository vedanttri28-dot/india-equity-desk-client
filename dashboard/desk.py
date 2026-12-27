"""The fund manager's desk: model portfolio, stress test, idea list, alerts, fund-manager pages, compliance view and written briefs.

Paper and descriptive only. Nothing here places or sizes a trade, clears a name, changes a list, or is read by a screen, a test or the
graduation check. Weights are typed in by the reader and never suggested. Every figure that rests on an assumption says so.
"""
import re
import sqlite3
import os
import sys
import textwrap
from datetime import date, timedelta
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import explore as E                                                            # noqa: E402
import overlap as O                                                            # noqa: E402
import smart as S                                                              # noqa: E402
import today as T                                                              # noqa: E402

MAXN, DAYS, MIN_DAYS, LISTN = 100, 250, 200, 300
SECTOR = {"IN0101": "Chemicals", "IN0102": "Construction materials", "IN0103": "Metals and mining", "IN0201": "Automobiles", "IN0202": "Consumer durables", "IN0203": "Textiles", "IN0204": "Media", "IN0205": "Realty",
          "IN0206": "Consumer services", "IN0301": "Oil, gas and coal", "IN0401": "Consumer goods", "IN0501": "Financials", "IN0601": "Healthcare", "IN0701": "Construction", "IN0702": "Capital goods", "IN0801": "Information technology",
          "IN0901": "Services", "IN1001": "Telecom", "IN1101": "Power", "IN1201": "Diversified"}      # NSE's sector level
STYLE = {"MOM_12_1": "Past-year winners", "LOWVOL": "Calm stocks", "REV_1M": "Last month's losers", "ILLIQ": "Thinly traded"}
# scenario -> name, unit, default, lowest, highest
SHOCK = {"crude": ("Crude oil", "%", 10, -50, 100), "rupee": ("Dollar against the rupee", "%", 5, -20, 30), "rates": ("RBI policy rate", "points", 0.5, -3, 3), "market": ("Nifty 500", "%", -10, -60, 40)}
LINKED = {"Oil, gas and coal", "Metals and mining"}      # home prices follow the dollar, so filed currency shares overstate the effect: direction only
DRIVER = {"crude": "brent", "rupee": "inr_usd", "rates": "repo"}
SKIP = tuple(E.SKIP) + tuple(S.SKIP) + ("text_md",)


def sectors(con):
    return E.cached("nse_sector", 3600, lambda: {i: SECTOR.get(s, "Not classified") for i, s in con.execute("SELECT isin, sector_code FROM company_classification")})


def delivery(con):
    """isin -> (average daily delivery in Rs crore, tier, surveillance stage) from the newest liquidity snapshot."""
    def build():
        out = {}
        for i, t, a, b in con.execute("SELECT isin, tier, asm_stage, basis FROM universe_tier WHERE as_of = (SELECT max(as_of) FROM universe_tier)"):
            m = re.search(r"avg daily delivery ([\d.]+) cr", b or "")
            out[i] = (float(m[1]) if m else None, t, a)
        return out
    return E.cached("deliv", 1800, build)


def smart_rows(con):
    return {r["isin"]: r for r in E.cached("smart_rows", 900, lambda: S.summary(con, T.now().isoformat(timespec="seconds")))} if S.tables(con) else {}


def index_weights(con):
    """Newest Nifty 500 list with weights inside the fund-house files."""
    p = T.one(con, "SELECT max(period) FROM fund_benchmark_weight WHERE index_name = 'NIFTY 500'") if S.tables(con) else None
    return p, dict(con.execute("SELECT isin, weight_pct FROM fund_benchmark_weight WHERE index_name = 'NIFTY 500' AND period = ? AND isin IS NOT NULL", (p,))) if p else {}


def cleared(con):
    from core.compliance import is_restricted
    d, seen = T.now().date().isoformat(), {}                   # the answer for each name is read from the file once per page, never kept longer
    return lambda i: seen[i] if i in seen else seen.setdefault(i, not is_restricted(i, d))


def prices(con, ids):
    """Adjusted closes, dates x (stocks + Nifty 500), demerger days neutralised as in the paper scores."""
    import boat as B
    P = B.mem("px_all", lambda: all_prices(con))
    return P[sorted({i for i in [*ids, "NIFTY500"] if i in P.columns})].dropna(how="all")


def all_prices(con):
    """One table for every share, read once per price load: 500 shares since 2019 take 8 MB, and a fund page used to read its own every time.
    The '+' keeps SQLite off the index on kind: jumping around the file for 840,000 rows took 39 s, reading it straight through takes 3.5."""
    import pandas as pd
    from factor_returns import without_demergers
    px = pd.read_sql("SELECT entity, date, adj_close FROM price_daily WHERE (+kind = 'stock' OR +entity = 'NIFTY500') AND adj_close > 0", con).pivot_table(index="date", columns="entity", values="adj_close")
    return without_demergers(con, px) if len(px) else px


def fall(r):
    """Largest fall from a peak of a return series, as a negative fraction."""
    c = (1 + r).cumprod()
    return float((c / c.cummax().clip(lower=1) - 1).min())


BM = lambda px: px["BENCH" if "BENCH" in px.columns else "NIFTY500"]      # a fund is measured against its own benchmark, a typed list against the Nifty 500


def history(px, w):
    """Trailing behaviour of these fixed weights on the invested part. Picked with today's knowledge, so it describes risk, not skill."""
    import pandas as pd
    ix = px["NIFTY500"].dropna()
    r = px.reindex(ix.index)[list(w)].pct_change(fill_method=None).iloc[-DAYS:] if w else px.iloc[:0]
    m = ix.pct_change().iloc[-DAYS:]
    k = BM(px).reindex(ix.index).ffill().pct_change(fill_method=None).iloc[-DAYS:]
    use = [i for i in w if r[i].notna().sum() >= MIN_DAYS] if len(r) else []
    if not use:
        return None, {}, r
    ww = {i: w[i] / sum(w[i] for i in use) for i in use}
    p = r[use].fillna(0).mul(pd.Series(ww), axis=1).sum(axis=1)
    mv = m.var()
    beta = {i: float(r[i].cov(m) / mv) for i in use}
    mb, q = sum(ww[i] * beta[i] for i in use), k
    m = q
    c, k = (1 + p).cumprod() * 100, (1 + m.fillna(0)).cumprod() * 100
    return {"from": T.day(str(p.index[0])), "to": T.day(str(p.index[-1])), "days": len(p), "share": round(100 * sum(w[i] for i in use) / sum(w.values())), "ret": float(c.iloc[-1] / 100 - 1), "bench": float(k.iloc[-1] / 100 - 1),
            "vol": float(p.std() * 250 ** .5), "bvol": float(m.std() * 250 ** .5), "te": float((p - m).std() * 250 ** .5), "fall": fall(p), "bfall": fall(m.fillna(0)), "beta": float(p.cov(q) / q.var()), "mbeta": round(float(mb), 3),
            "line": [[str(d), round(float(a), 2), round(float(b), 2)] for d, a, b in list(zip(p.index, c, k))[::3] + [(p.index[-1], c.iloc[-1], k.iloc[-1])]]}, beta, r[use]


def episodes(px, w, vix):
    """Replay on past stress picked by rule, not by eye: the five worst 20-day index falls since 2019 (no overlap) and the five biggest one-day jumps in volatility."""
    ix = px["NIFTY500"].dropna()
    if not w or len(ix) < 300:
        return []
    dates, tot, out, bm, s = list(ix.index), sum(w.values()), [], BM(px).reindex(ix.index).ffill(), px.reindex(ix.index)

    def play(a, b, name):
        A, Z = s.iloc[a].to_dict(), s.iloc[b].to_dict()                         # a row at a time: asking for each share by itself was most of the wait
        have = {i: float(Z[i] / A[i] - 1) for i in w if A[i] == A[i] and Z[i] == Z[i]}
        sw = sum(w[i] for i in have)
        if sw < tot / 2:
            return {"name": name, "when": f"{T.day(str(dates[a]))} to {T.day(str(dates[b]))}", "bench": round((bm.iloc[b] / bm.iloc[a] - 1) * 100, 1), "move": None, "share": round(100 * sw / tot)}
        return {"name": name, "when": f"{T.day(str(dates[a]))} to {T.day(str(dates[b]))}", "bench": round((bm.iloc[b] / bm.iloc[a] - 1) * 100, 1), "move": round(100 * sum(w[i] * v for i, v in have.items()) / sw, 1), "share": round(100 * sw / tot)}
    r20 = (ix.shift(-20) / ix - 1).dropna()
    taken = []
    for d in r20.sort_values().index:
        a = dates.index(d)
        if all(abs(a - x) >= 20 for x in taken):
            taken.append(a)
            out.append(play(a, a + 20, "Market fall over 20 days"))
        if len(taken) == 5:
            break
    v = [(d, x) for d, x in vix if d in ix.index]
    jump = sorted(((v[k][1] / v[k - 1][1] - 1, v[k][0]) for k in range(1, len(v))), reverse=True)
    seen = []
    for _, d in jump:
        a = dates.index(d)
        if 0 < a < len(dates) - 5 and all(abs(a - x) >= 20 for x in seen):
            seen.append(a)
            out.append(play(a - 1, a + 4, "Volatility jump, five days"))
        if len(seen) == 5:
            break
    return out


def named(con, px, w):
    """Replays the brief asked for by name, each window chosen by a stated rule from stored series. 2008 cannot be replayed: most of these shares have no stored price then."""
    ix = px["NIFTY500"].dropna()
    if not w or len(ix) < 300:
        return []
    s, tot, out, dates, bm = px.reindex(ix.index), sum(w.values()), [], list(ix.index), BM(px).reindex(ix.index).ffill()

    def play(a, b, name, rule):
        A, Z = s.loc[a].to_dict(), s.loc[b].to_dict()
        have = {i: float(Z[i] / A[i] - 1) for i in w if A[i] == A[i] and Z[i] == Z[i]}
        sw = sum(w[i] for i in have)
        mv = 100 * sum(w[i] * v for i, v in have.items()) / sw if sw >= tot / 2 else None
        nm = T.names(con)
        out.append({"name": name, "when": f"{T.day(a)} to {T.day(b)}", "rule": rule, "bench": round((bm[b] / bm[a] - 1) * 100, 1), "move": None if mv is None else round(mv, 1), "share": round(100 * sw / tot), "worst": [{"symbol": nm[i]["symbol"], "move": round(100 * v, 1)} for i, v in sorted(have.items(), key=lambda t: w[t[0]] * t[1])[:3]] if mv is not None else []})

    def slide(lo, hi, name, rule):
        x = ix[(ix.index >= lo) & (ix.index <= hi)]
        if len(x) > 20:
            b = (x / x.cummax()).idxmin()
            play(x[:b].idxmax(), b, name, rule)
    slide("2020-01-01", "2020-06-30", "Covid crash, 2020", "Largest fall of the Nifty 500 in the first half of 2020")
    slide("2022-01-01", "2022-06-30", "Rate shock, 2022", "Largest fall of the Nifty 500 in the first half of 2022, when central banks raised rates")
    ser = lambda k: [(d, v) for d, v in E.series(con, k, dates[-1]) if d >= dates[0]]
    for k, n, name, rule in (("brent", 20, "Crude shock", "Fastest 20-day rise in Brent since 2019"), ("inr_usd", 20, "Rupee slide", "Fastest 20-day rise of the dollar against the rupee since 2019"), ("us10y", 60, "US rate shock", "Largest 60-day rise in the US ten-year yield since 2019")):
        v = ser(k)
        if len(v) > n:
            j = max(range(len(v) - n), key=lambda i: v[i + n][1] - v[i][1] if k == "us10y" else v[i + n][1] / v[i][1])
            a, b = ([d for d in dates if d <= v[x][0]] for x in (j, j + n))
            if a and b:
                play(a[-1], b[-1], name, rule)
    g = con.execute("SELECT period FROM macro_series WHERE series_id = 'GPR_DAILY' AND period >= ? AND superseded_by IS NULL ORDER BY value DESC LIMIT 1", (dates[0],)).fetchone()
    if g:
        a = [d for d in dates if d < g[0]]
        if a and dates.index(a[-1]) + 20 < len(dates):
            play(a[-1], dates[dates.index(a[-1]) + 20], "Geopolitical shock", "Twenty days after the highest reading of the news-based tension index since 2019")
    return out


def risk(px, w, tot, crore):
    """Loss measures for these fixed weights, and the longest record the prices allow."""
    import pandas as pd
    ix = px["NIFTY500"].dropna()
    r = px.reindex(ix.index)[list(w)].pct_change(fill_method=None)
    ww = {i: w[i] / sum(w.values()) for i in w}
    v = pd.Series(ww)[r.columns]
    cov = r.notna().mul(v, axis=1).sum(axis=1)
    p = (r.fillna(0).mul(v, axis=1).sum(axis=1) / cov.where(cov >= 0.6)).dropna()          # days on which at least 60% of the money has a price
    if len(p) < MIN_DAYS:
        return None

    def loss(x, name):
        out = {"name": name, "days": len(x)}
        for q, z in ((95, 1.645), (99, 2.326)):
            cut = x.quantile(1 - q / 100)
            out[f"v{q}"], out[f"c{q}"], out[f"n{q}"] = round(-100 * float(cut), 2), round(-100 * float(x[x <= cut].mean()), 2), round(100 * z * float(x.std()), 2)
        out["cap"] = round(out["v95"] * tot / 100, 2)
        out["crore"] = round(out["v95"] / 100 * tot / 100 * crore, 2) if crore else None
        return out
    c = (1 + p).cumprod()
    dd = c / c.cummax().clip(lower=1) - 1
    low = dd.idxmin()
    top = c[:low].idxmax() if c[:low].max() >= 1 else c.index[0]
    after = c[low:][c[low:] >= c[top]]
    b = BM(px).reindex(ix.index).ffill().pct_change(fill_method=None).reindex(p.index).fillna(0)
    return {"rows": [loss(p.iloc[-DAYS:], "Last 250 days")] + ([loss(p, f"Since {T.day(str(p.index[0]))}")] if len(p) > 2 * DAYS else []), "fall": round(100 * float(dd.min()), 1), "from": T.day(str(top)), "low": T.day(str(low)), "back": T.day(str(after.index[0])) if len(after) else None,
            "took": len(c[low:after.index[0]]) - 1 if len(after) else None, "now": round(100 * float(dd.iloc[-1]), 1), "index": round(100 * fall(b), 1), "since": T.day(str(p.index[0]))}


def stress(con, w, beta, shock, exp, nm):
    """One row per scenario. Profit effects only where a verified filing gives the size; everyone else is named, never estimated."""
    d, tot, out = T.now().date().isoformat(), sum(w.values()), []
    mem, rl = E.members(con), T.rules(con)
    sec, nse = {i: [s for s, m in mem.items() if i in m] for i in w}, sectors(con)
    for k in ("crude", "rupee", "rates"):
        name, unit, *_ = SHOCK[k]
        move, drv, rows, lean = shock[k], DRIVER[k], [], []
        for i in w:
            f = None
            linked = k == "rupee" and nse.get(i) in LINKED
            if k != "rates" and not linked:
                for s in sec[i] or [""]:
                    f = E.filings_part(con, drv, s, i, move / 100, d, E.A["pass_through"]) or f
            if f:
                rows.append({"isin": i, "symbol": nm[i]["symbol"], "w": w[i], "profit": f["ebitda"], "text": f"{abs(f['share'])}% of revenue exposed, {f['margin']}% profit margin"})
                continue
            for (dk, way), (firm, text, ver) in exp[i]["risks"].items():
                if dk == drv:
                    hit = way * (1 if move > 0 else -1)
                    lean.append({"isin": i, "symbol": nm[i]["symbol"], "tone": "good" if hit > 0 else "bad" if hit < 0 else "mixed", "text": text + (", but it sells at home at dollar-linked prices, so the size is not computed" if linked else ""), "ver": ver})
        cov = sum(r["w"] for r in rows)
        out.append({"id": k, "name": name, "move": move, "unit": unit, "cover": round(100 * cov / tot) if tot else 0, "profit": round(sum(r["w"] * r["profit"] for r in rows) / cov, 1) if cov else None, "price": None,
                    "rows": sorted(rows, key=lambda r: r["w"] * r["profit"]), "lean": lean,
                    "basis": "No holding here has a filed figure that settles the size, so only the direction is shown." if k != "rates" and not rows else f"Filed exposure × move × {E.A['pass_through']:.0%} assumed to reach profit ÷ profit margin. The assumption is a judgement, not a measurement." if k != "rates" else "Too few filings state the size of an interest-rate effect, so only the direction is shown."})
    bw = sum(w[i] for i in beta if i in w)
    out.append({"id": "market", "name": SHOCK["market"][0], "move": shock["market"], "unit": "%", "cover": round(100 * bw / tot) if tot else 0, "profit": None, "price": round(sum(w[i] * beta[i] for i in beta if i in w) / bw * shock["market"], 1) if bw else None,
                "rows": sorted([{"isin": i, "symbol": nm[i]["symbol"], "w": w[i], "price": round(beta[i] * shock["market"], 1), "text": f"moved {beta[i]:.2f} times the index over the last year"} for i in beta if i in w], key=lambda r: r["w"] * r["price"]), "lean": [],
                "basis": "Each stock's own sensitivity to the Nifty 500 over the last 250 trading days × the index move. Sensitivities rise in real sell-offs."})
    for drv, name in (("monsoon", "A weak monsoon"), ("geo_risk", "Rising geopolitical tension")):
        lean = []
        for i in w:
            for r in rl:
                if r["driver"] == drv and r["sector"] in sec[i]:
                    sg = {"positive": 1, "negative": -1}.get(r["direction"], 0) * (-1 if drv == "monsoon" else 1)
                    lean.append({"isin": i, "symbol": nm[i]["symbol"], "tone": "good" if sg > 0 else "bad" if sg < 0 else "mixed", "text": f"{T.SECTORS.get(r['sector'], T.clean(r['sector']))} link", "ver": "Verified" if r["disclosure"] else "Hypothesis"})
                    break
        out.append({"id": drv.replace("_", "-"), "name": name, "move": None, "unit": "", "cover": 0, "profit": None, "price": None, "rows": [], "lean": lean, "basis": "Direction of the sector link only. No filing gives a size, so none is shown."})
    return out


def portfolio(con, picks, shock=None, crore=0, u=None):
    """picks: {isin: percent of capital}. Everything is computed from stored data on each call; nothing is saved.
    u: a fund (pm.unit). Then the list is its portfolio, the yardstick its own benchmark, and the limits its own rulebook."""
    note = None
    if u:
        share_ = 1 - (u["cash"] or 0) / 100
        picks, crore = {i: x * share_ for i, x in u["w"].items()}, u["size"] or 0
    nm, sec, dl, sm, ok, lst = T.names(con), sectors(con), delivery(con), smart_rows(con), cleared(con), S.lists(con)
    shock = {**{k: v[2] for k, v in SHOCK.items()}, **(shock or {})}
    w = {i: float(x) for i, x in picks.items() if i in nm and x > 0}
    tot = sum(w.values())
    controls = [{"id": k, "name": v[0], "unit": v[1], "value": shock[k], "low": v[3], "high": v[4]} for k, v in SHOCK.items()]
    if not w:
        return {"empty": True, "controls": controls, "max": MAXN}
    from policy_engine import POLICY, hurdle, slippage_bp
    pol = T.body(con, "policy_state").get("regime", {})
    exp = O.exposures(con, list(w))
    px = prices(con, w)
    if u:
        import pm
        bs, note = pm.bench_px(con, u)
        if bs is not None:
            px["BENCH"] = bs.reindex(px.index).ffill()
    vix = con.execute("SELECT date, adj_close FROM price_daily WHERE entity = 'INDIAVIX' AND adj_close > 0 ORDER BY date").fetchall()
    h, beta, ret = history(px, {i: w[i] for i in w if i in px})
    bp, bw = (u["month"], u["b"]) if u else index_weights(con)
    held, bench = {}, {}
    for i, x in w.items():
        held[sec.get(i, "Not classified")] = held.get(sec.get(i, "Not classified"), 0) + x
    for i, x in bw.items():
        bench[sec.get(i, "Not classified")] = bench.get(sec.get(i, "Not classified"), 0) + (x or 0)
    bt = sum(bench.values())
    sect = sorted([{"name": s, "held": round(held.get(s, 0), 2), "inv": round(100 * held.get(s, 0) / tot, 1), "bench": round(100 * bench.get(s, 0) / bt, 1) if bt else None} for s in set(held) | {s for s in bench if bench[s] > 0.02 * bt}], key=lambda s: (-s["inv"], -(s["bench"] or 0)))
    # shared risks and pairs
    groups = {}
    for i in w:
        for (k, way), (firm, text, ver) in exp[i]["risks"].items():
            groups.setdefault((k, way), []).append({"isin": i, "symbol": nm[i]["symbol"], "firm": firm, "text": text, "ver": ver, "w": w[i]})
    say = {1: "rise helps", -1: "rise hurts", 0: "effect goes both ways"}
    risks = sorted([{"name": ("Weak rupee helps" if way > 0 else "Weak rupee hurts") if k == "inr_usd" else f"{O.COST[k]}: a {say[way]}" if way else f"{O.COST[k]}: {say[way]}", "tone": "good" if way > 0 else "bad" if way < 0 else "mixed", "weight": round(sum(m["w"] for m in v), 2),
                     "inv": round(100 * sum(m["w"] for m in v) / tot), "firm": sum(m["firm"] for m in v), "members": sorted(v, key=lambda m: -m["w"])} for (k, way), v in groups.items()], key=lambda r: -r["inv"])
    pairs = []
    if len(ret.columns) > 1:
        c = ret.corr(min_periods=MIN_DAYS)
        cols = list(c.columns)
        pairs = sorted([{"a": nm[a]["symbol"], "b": nm[b]["symbol"], "rho": round(float(c.at[a, b]), 2)} for x, a in enumerate(cols) for b in cols[x + 1:] if c.at[a, b] == c.at[a, b]], key=lambda p: -p["rho"])
    # holdings table
    slip = {i: slippage_bp(dl.get(i, (None,))[0]) for i in w}
    long = {r["isin"]: r for r in E.cached("longterm", 900, lambda: __import__("views")._all(con))}
    import views
    rows = []
    for i, x in sorted(w.items(), key=lambda t: -t[1]):
        s, dv = sm.get(i, {}), dl.get(i, (None, None, None))
        rows.append({"isin": i, "symbol": nm[i]["symbol"], "name": nm[i]["name"], "sector": sec.get(i, "Not classified"), "w": round(x, 2), "bench": round(bw[i], 2) if i in bw else None, "beta": round(beta[i], 2) if i in beta else None, "delivery": dv[0],
                     "days": round(crore * x / 100 / (dv[0] * 0.1), 1) if crore and dv[0] else None, "list": S.KIND.get(lst.get(i)) or "", "funds": s.get("share"), "long": views.LABEL[long[i]["label"]] if i in long else "Not scored", "cleared": ok(i)})
    # the written policy, for the part held outside the core
    cap = pol.get("satellite_gross_cap", 0.0) * 100
    sat, nam = POLICY["max_sector"] * 100, POLICY["max_name"] * 100
    sy = lambda v: T.joined(v[:6]) + (f" and {len(v) - 6} more" if len(v) > 6 else "")
    ck = lambda what, bad, good: {"what": what, "ok": not bad, "text": bad or good}
    over = [r["symbol"] for r in rows if r["w"] > nam + 1e-9]
    crowd = [s["name"] for s in sect if s["held"] > sat + 1e-9]
    thin = [r["symbol"] for r in rows if slip[r["isin"]] is None]
    blocked = [r["symbol"] for r in rows if not r["cleared"]]
    shared = [f"{r['name'].lower() if not r['name'].startswith('Weak') else r['name'][0].lower() + r['name'][1:]} ({r['firm']} names)" for r in risks if r["firm"] > 1]
    close = [f"{p['a']} and {p['b']}" for p in pairs if p["rho"] >= O.RHO]
    watched = [r["symbol"] for r in rows if (dl.get(r["isin"], (None, None, "none"))[2] or "none") != "none"]
    policy = [ck(f"At most {nam:.0f}% in one company", over and f"Above it: {sy(over)}", "Every holding is inside it"), ck(f"At most {sat:.0f}% in one sector", crowd and f"Above it: {sy(crowd)}", "Every sector is inside it"),
              ck(f"At most {cap:.1f}% outside the core today", tot > cap + 1e-9 and f"{tot:.1f}% is invested here", f"{tot:.1f}% is invested here"), ck("One position per shared driver", shared and f"Shared: {sy(shared)}", "No filed exposure is shared"),
              ck("No two holdings that move together (0.7 or more)", close and f"{sy(close)}", "No pair is that close"), ck("Enough trading each day (₹35 crore delivered)", thin and f"Below it or not known: {sy(thin)}", "Every holding trades enough"),
              ck("Cleared on your compliance list", blocked and f"Restricted until you clear them: {sy(blocked)}", "Every holding is cleared"), ck("No extra exchange surveillance", watched and f"Under surveillance: {sy(watched)}", "None under surveillance")]
    if u:
        import mandate
        import boat
        policy = [{"what": c["name"], "ok": c["ok"] is not False, "text": f"{c['have']:g}{c['unit']} against {c['kind']} {c['limit']}{c['unit']}" + (". The limit does not apply to this fund" if c["ok"] is None else "")} for c in mandate.checks(con, u, boat.facts(con))]
    # costs, hurdle, tax
    kn = {i: slip[i] for i in w if slip[i] is not None}
    cost = None
    if kn:
        sl = sum(w[i] * kn[i] for i in kn) / sum(w[i] for i in kn)
        idx = {k: v.get("index_mean_bp", 0) for k, v in (next(iter(T.body(con, "policy_state").get("hurdles", {}).values()), {}) or {}).items()}
        h20 = hurdle(20, sl, idx.get("20d", 0))
        cost = {"round": round((h20["cost_bp"] + sl) / 100, 2), "slip": round(sl / 100, 2), "need20": round(h20["required_gross_bp"] / 100, 2), "cover": round(100 * sum(w[i] for i in kn) / tot)}
    if h:
        c = (cost["round"] / 100 if cost else 0.00222)
        net = h["ret"] - c
        net = net * (1 - POLICY["stcg"]) if net > 0 else net
        h.update({"net": round(net * 100, 1), "liquid": round(POLICY["liquid_fund_yield"] * 100, 1), **{k: round(h[k] * 100, 1) for k in ("ret", "bench", "vol", "bvol", "te", "fall", "bfall")}, "beta": round(h["beta"], 2)})
    legs = {}
    rd = T.one(con, "SELECT max(rebalance_date) FROM factor_leg WHERE version = 'f2'")
    for i, f, l in con.execute("SELECT isin, factor, leg FROM factor_leg WHERE version = 'f2' AND rebalance_date = ?", (rd,)):
        if i in w:
            legs.setdefault(f, {"long": 0, "short": 0})[l] = legs.setdefault(f, {"long": 0, "short": 0}).get(l, 0) + w[i]
    style = [{"name": n, "in": round(100 * legs.get(f, {}).get("long", 0) / tot), "against": round(100 * legs.get(f, {}).get("short", 0) / tot)} for f, n in STYLE.items()]
    unknown = [{"symbol": nm[i]["symbol"], "text": " and ".join(exp[i]["gaps"])} for i in w if exp[i]["gaps"]]
    import json as _json
    import boat as B
    past = named(con, px, {i: w[i] for i in w if i in px})
    crash = _json.loads((E.ROOT / "config/crash_2008.json").read_text(encoding="utf-8"))
    if h and beta:
        drop = crash["trough_close"] / crash["peak_close"] - 1
        past.append({"name": "Global financial crisis, 2008", "when": f"{T.day(crash['peak'])} to {T.day(crash['trough'])}", "rule": f"An estimate, not a replay: we hold no 2008 prices for these shares. It is the index fall (Yahoo, not verified) times today's sensitivity of {h['mbeta']:.2f} to the Nifty 500", "bench": round(100 * drop, 1), "move": round(max(-100, 100 * drop * h["mbeta"]), 1), "share": h["share"], "worst": [], "guess": True})
    # what the written limits leave of this list: name cap, then sector cap, then the cap on everything outside the core
    keep, why = {}, {}
    for i in w:
        keep[i] = min(w[i], nam) if ok(i) else 0.0
        why[i] = "not cleared by you" if not ok(i) else f"above {nam:.0f}% in one company" if w[i] > nam else ""
    for g in {sec.get(i, "Not classified") for i in w}:
        m = [i for i in w if sec.get(i, "Not classified") == g]
        t = sum(keep[i] for i in m)
        if t > sat:
            for i in m:
                keep[i] *= sat / t
                why[i] = why[i] or f"more than {sat:.0f}% in one sector"
    t = sum(keep.values())
    if t > cap:
        for i in w:
            keep[i] *= cap / t
            why[i] = why[i] or f"more than {cap:.1f}% outside the core"
    room = {"rows": [{"symbol": nm[i]["symbol"], "now": round(w[i], 2), "most": round(keep[i], 2), "why": why[i]} for i in sorted(w, key=lambda i: -(w[i] - keep[i]))], "total": round(sum(keep.values()), 2), "cash": round(100 - sum(keep.values()), 2)}
    bel = sorted([{"symbol": nm[i]["symbol"], "needs": round(100 * long[i]["implied"]), "grew": None if long[i].get("hist") is None else round(100 * long[i]["hist"]), "span": long[i].get("span"), "w": round(w[i], 2)} for i in w if i in long and long[i].get("implied") is not None], key=lambda b: -(b["needs"] - (b["grew"] or 0)))
    bs = sum(b["w"] for b in bel)
    deep = None
    if B.ready(con):
        B.fresh(con)
        z = B.shape(con, B.norm100(w))
        newest = B.base(con)["newest"]
        wb = {B.back(newest, k): B.norm100(w) for k in range(1, 13) if B.returns(con, B.back(newest, k))}
        ixz = B.shape(con, B.index_list(con, newest))
        fl = B.flows(con)
        deep = {"attribution": B.brinson(con, wb), "sizes": [{"name": k, "mine": round(v), "index": round(ixz["size"][k])} for k, v in z["size"].items()], "crowd": B.crowding(con, B.norm100(w)), "value": B.style(con, B.norm100(w))["value"], "month": T.month(fl["month"]), "schemes": fl["schemes"]}
        for x in rows:
            v = fl["rows"].get(x["isin"], {})
            x.update({"own": round(100 * fl["own"].get(x["isin"], 0) / fl["schemes"]), "buyers": v.get("buy", 0), "sellers": v.get("sell", 0), "net": round(v.get("net", 0))})
    v = sorted((100 * x / tot for x in w.values()), reverse=True)
    conc = {"top5": round(sum(v[:5])), "top10": round(sum(v[:10])), "top20": round(sum(v[:20])), "names": round(1e4 / sum(x * x for x in v), 1), "days": max([x["days"] for x in rows if x["days"] is not None], default=None)}
    big = [i for i in sorted(w, key=lambda i: -w[i]) if len(ret.columns) and i in ret.columns][:12]
    cm = ret[big].corr(min_periods=MIN_DAYS) if len(big) > 1 else None
    grid = {"names": [nm[i]["symbol"] for i in big], "cells": [[None if cm.at[a, b] != cm.at[a, b] else round(float(cm.at[a, b]), 2) for b in big] for a in big]} if cm is not None else None
    bsum = sum(bw.values())
    share = sum(min(100 * w[i] / tot, 100 * bw.get(i, 0) / bsum) for i in w) if bsum else None
    out = {"empty": False, "bench_name": u["bench"]["name"] if u and "BENCH" in px.columns else "Nifty 500", "bench_note": note, "of": u["name"] if u else None, "left": round(100 - 100 * tot / sum(picks.values()), 1) if u and sum(picks.values()) else 0, "at": T.now().isoformat(timespec="seconds"), "max": MAXN, "controls": controls, "total": round(tot, 2), "cash": round(100 - tot, 2), "count": len(w), "rows": rows, "sectors": sect, "bench_month": T.month(bp) if bp else None, "active": None if share is None else round(100 - share),
           "risks": risks, "pairs": pairs[:6], "policy": policy, "breaks": sum(not p["ok"] for p in policy), "history": h, "style": style, "style_on": T.day(rd) if rd else None, "stress": stress(con, w, beta, shock, exp, nm), "episodes": episodes(px, {i: w[i] for i in w if i in px}, vix), "named": past, "risk": risk(px, {i: w[i] for i in w if i in px}, tot, crore) if any(i in px for i in w) else None, "room": room,
           "believe": {"rows": bel, "needs": round(sum(b["w"] * b["needs"] for b in bel) / bs) if bs else None, "share": round(100 * bs / tot)}, "deep": deep, "conc": conc, "grid": grid,
           "cost": cost, "unknown": unknown, "crore": crore}
    T.assert_plain(out, skip=SKIP)
    return out


def starter(con):
    """The names on paper today at the policy's 3% ceiling: a place to start reading from, not a suggestion."""
    return [{"isin": i, "w": O.NAME * 100} for i in O.default_picks(con)]


def saved(con):
    if not T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'portfolio'"):
        return []
    out = {}
    for n, v, at, i, w in con.execute("""SELECT p.name, p.version, p.created_at, h.isin, h.weight_pct FROM portfolio p JOIN portfolio_holding h USING (portfolio_id)
                                         WHERE p.version = (SELECT max(version) FROM portfolio q WHERE q.name = p.name) ORDER BY p.name, h.weight_pct DESC"""):
        out.setdefault(n, {"name": n, "version": v, "at": at, "items": []})["items"].append({"isin": i, "w": w})
    return list(out.values())


# ---------- ideas ----------
def ideas(con):
    """Every name on any of our lists in one table: fewest missing checks first, then the confidence score, then the nearest date."""
    d = T.now().date()
    sel, exp, nm, cats = T.body(con, "selective_long_screen"), T.body(con, "exploratory_screen"), T.names(con), T.catalysts(con, d)
    sm, sec, dl, ok = smart_rows(con), sectors(con), delivery(con), cleared(con)
    import views
    long = {r["isin"]: r for r in E.cached("longterm", 900, lambda: views._all(con))}
    ex = E.latest(con, d.isoformat())
    log = {i for (i,) in con.execute("SELECT isin FROM exploratory_log")}
    rows = []

    def add(i, stage, tone, **k):
        c, s, l, dv = next(iter(cats.get(i, [])), None), sm.get(i, {}), long.get(i, {}), dl.get(i, (None, None, None))
        v = O.exposures(con, [i])[i]["risks"]
        rows.append({"isin": i, "symbol": nm[i]["symbol"], "name": nm[i]["name"], "sector": sec.get(i, "Not classified"), "stage": stage, "tone": tone, "date": c and c["event_date"], "event": f"{T.cat_name(c['kind'])}, {T.day(c['event_date'], False)}" if c else None,
                     "days": (date.fromisoformat(c["event_date"]) - d).days if c else None, "long": views.LABEL[l["label"]] if l else "Not scored", "needs": None if l.get("implied") is None else round(l["implied"] * 100), "grew": None if l.get("hist") is None else round(l["hist"] * 100), "span": l.get("span"),
                     "pe": l.get("pe") and round(l["pe"], 1), "peer": l.get("peer") and round(l["peer"], 1), "funds": s.get("share"), "over": s.get("ow"), "under": s.get("uw"), "fund_change": s.get("change"), "delivery": dv[0], "liquid": dv[1] in (1, 2), "cleared": ok(i),
                     "drivers": sorted({"Rupee" if a == "inr_usd" else O.COST[a] for (a, _), x in v.items() if x[0]}), "filed": sum(any((i, e) in ex for e in g) for g in T.FILED), **k})
    full = T.cards(con, {**sel, "watch": sel.get("watch", []) + sel.get("capped_watch", [])}, exp, nm, cats, d) if sel else []
    low = {x["isin"] for x in sel.get("capped_watch", [])}
    for c in full:
        i = c["isin"]
        add(i, "Buy candidate" if c["kind"] == "call" else "Paper idea" if c["kind"] == "exploratory" else "Watch, below the limit" if i in low else "Watchlist", "good" if c["kind"] == "call" else "info" if c["kind"] == "exploratory" else "warn",
            why=c["thesis"], missing=c["missing"], score=c["weight"]["w"], band=c["weight"]["band"], wrong=c["wrong"], paper=i in log)
    for i in log - {r["isin"] for r in rows}:
        if i in nm:
            add(i, "Paper idea", "info", why="Logged earlier on the paper list and still being scored.", missing=[], score=None, band=None, wrong="See the paper log.", paper=True)
    for k, stage in (("avoid", "Avoid"), ("capped_avoid", "Avoid, below the limit")):
        for a in sel.get(k, [])[:12]:
            if a["isin"] in nm:
                rs = [T.clean(x) for x in a["reasons"]]
                add(a["isin"], stage, "bad", why=rs[0] if rs else "", missing=[], score=None, band=None, wrong="The problem is withdrawn or reversed in a filing.", paper=False, checked=any(r.startswith("Verified") for r in a["reasons"]))
    order = {"Buy candidate": 0, "Watchlist": 1, "Paper idea": 1, "Watch, below the limit": 2, "Avoid": 3, "Avoid, below the limit": 4}
    rows.sort(key=lambda r: (order[r["stage"]], len(r["missing"]), -(r["score"] or 0), r["days"] if r["days"] is not None else 999))
    one = T.body(con, "one_step_away") if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'one_step_away'") else {}
    calls = sum(r["stage"] == "Buy candidate" for r in rows)
    out = {"rows": rows, "head": f"{calls} buy candidate{'' if calls == 1 else 's'} today" if calls else "No buy candidate today", "why": T.clean(one.get("why_no_calls")) if one.get("why_no_calls") and not calls else None, "screened": T.day(sel["as_of"]) if sel.get("as_of") else None,
           "more": max(0, len(sel.get("capped_avoid", [])) - 12), "stages": [s for s in order if any(r["stage"] == s for r in rows)], "sectors": sorted({r["sector"] for r in rows}), "drivers": sorted({x for r in rows for x in r["drivers"]}),
           "rule": "Order: list first, then fewest missing checks, then the confidence score, then the nearest date. The score says how much evidence exists. It is not a chance of success."}
    T.assert_plain(out, skip=SKIP + ("quote",))
    return out


# ---------- alerts ----------
HIGH, MID, LOW = "High", "Medium", "Low"


def touched(con, u, k, z):
    """How much of the chosen fund a driver's move usually helps or hurts, beside its benchmark. Weights only; the links are rules, most of them untested."""
    if not u:
        return ""
    import factors
    sg, way = factors.signs(con), 1 if z > 0 else -1
    share = lambda x, s: sum(v for i, v in x.items() if (sg.get(i, {}).get(k) or {}).get("dir") == s * way)
    a, b, c, d = share(u["w"], 1), share(u["w"], -1), share(u["b"], 1), share(u["b"], -1)
    if a + b < 1:
        return f". Our links tie it to almost nothing in {u['name']}"
    return f". Our links say that tends to help {a:.0f}% of {u['name']} and hurt {b:.0f}%" + (f" (benchmark {c:.0f}% and {d:.0f}%)" if u["b"] else "")


def alerts(con, extra=(), follow=(), u=None):
    """Everything worth a look for the names on our lists, the paper ideas and the reader's own portfolio. Rules only, newest first inside each level."""
    now, nm = T.now(), T.names(con)
    d, iso = now.date(), now.date().isoformat()
    why = {i: S.KIND[k] for i, k in S.lists(con).items() if i in nm and not k.startswith("capped")}      # names below the list limits would drown the rest
    for i in extra:
        if i in nm:
            why.setdefault(i, f"In {u['name']}" if u else "In your portfolio")
    out = []
    add = lambda level, kind, text, at, i=None, link=None: out.append({"id": re.sub(r"[^a-z0-9]+", "-", f"{kind} {i or ''} {at} {text[:50]}".lower()), "level": level, "kind": kind, "text": text, "at": at[:10], "on": T.day(at), "isin": i, "symbol": nm[i]["symbol"] if i else None, "why": why.get(i), "to": link})
    pol = T.body(con, "policy_state")
    for f, x in (pol.get("regime", {}).get("flags") or {}).items():
        if x.get("on"):
            add(HIGH, "Market", T.FLAGS.get(f, T.clean(f)), x.get("as_of") or iso)
    if u:
        import boat
        import mandate
        for c in mandate.checks(con, u, boat.facts(con)):
            if c["ok"] is False:
                add(HIGH, "Limit", f"{u['name']}: {c['name'][0].lower() + c['name'][1:]} is {c['have']:g}{c['unit']}, against {c['kind']} {c['limit']}{c['unit']}", iso, link="fund")
    if pol.get("kill_switch", {}).get("tripped"):
        add(HIGH, "Market", "The loss limit was reached. New ideas are paused.", iso)
    mv = T.moves(con, d)
    for k, m in mv.items():
        if abs(m["z"]) >= T.MAJOR:
            add(MID, "Driver", f"{m['say']} {m['size']}, more than twice its usual daily range" + touched(con, u, k, m["z"]), m["on"], link=f"drivers/{k}")
    for i in why:
        s = T.closes(con, i, 260)
        v = [b for _, b in s]
        if len(v) > 130:
            z, ch = T.robust_z([b / a - 1 for a, b in zip(v, v[1:])]), (v[-1] / v[-2] - 1) * 100
            if abs(z) >= 2 and (d - date.fromisoformat(s[-1][0][:10])).days <= 5:
                add(HIGH if abs(z) >= 4 else MID, "Price", f"{'Up' if ch > 0 else 'Down'} {abs(ch):.1f}% in one day, {abs(z):.1f} times its usual daily range", s[-1][0], i)
    from live_news import ROUTINE
    from thesis_tracker import TIER_HIGH
    since, q = (now - timedelta(days=5)).isoformat(), ",".join("?" * len(why))
    n = {}
    for i, at, h, et in con.execute(f"SELECT isin, announced_at, headline, COALESCE(event_type, '') FROM news_item WHERE isin IN ({q}) AND source = 'NSE corporate announcements' AND announced_at > ? ORDER BY announced_at DESC", (*why, since)):
        if TIER_HIGH.search(et) and not ROUTINE.search(et) and not ROUTINE.search(h or "") and n.get(i, 0) < 3:
            n[i] = n.get(i, 0) + 1
            add(MID, "Filing", textwrap.shorten(T.clean(re.sub(T.BOILER, "", h or et).strip(" .") or et), 170, placeholder="…"), at, i)
    for r in con.execute(f"SELECT isin, event_date, kind FROM catalyst_calendar WHERE event_date BETWEEN ? AND ? AND isin IN ({q}) ORDER BY event_date", (iso, (d + timedelta(days=21)).isoformat(), *why)):
        left = (date.fromisoformat(r[1]) - d).days
        add(MID if left <= 7 else LOW, "Date", f"{T.cat_name(r[2])} on {T.dated(r[1])} ({T.wait(r[1], d)})", r[1], r[0])
    for tab, col, kind, word in (("universe_tier", "asm_stage", "Surveillance", "Exchange surveillance"), ("universe_tier", "tier", "Liquidity", "Trading tier")):
        t = [x for (x,) in con.execute(f"SELECT DISTINCT as_of FROM {tab} ORDER BY as_of DESC LIMIT 2")]
        if len(t) == 2:
            a, b = (dict(con.execute(f"SELECT isin, {col} FROM {tab} WHERE as_of = ?", (x,))) for x in t)
            for i in why:
                if i in a and i in b and a[i] != b[i]:
                    say = f"{word} changed from {b[i]} to {a[i]}" if col == "asm_stage" else ("Now trades less than our liquidity floor or lost its futures listing" if a[i] > b[i] else "Now easier to trade")
                    add(HIGH if col == "asm_stage" else MID, kind, say, t[0], i)
    pl = {}
    for i, at, v in con.execute(f"SELECT isin, announced_at, pct_promoter_shares_pledged FROM pledge_snapshot WHERE isin IN ({q}) ORDER BY announced_at", tuple(why)):
        pl.setdefault(i, []).append((at, v))
    for i, v in pl.items():
        if len(v) > 1 and v[-1][1] is not None and v[-2][1] is not None and abs(v[-1][1] - v[-2][1]) >= 0.5:
            add(HIGH if v[-1][1] > v[-2][1] else LOW, "Pledge", f"Promoter shares pledged went from {v[-2][1]:.1f}% to {v[-1][1]:.1f}%", v[-1][0], i)
    told, fresh = set(), S.back(iso[:7], 1)              # a finding on an old call that software only reached now is not news
    for k, at in con.execute("SELECT key, first_seen FROM gap_identity WHERE first_seen > ? ORDER BY first_seen DESC", ((now - timedelta(days=14)).isoformat(),)):
        part = k.split("|")
        i = part[1]
        if i in why and i not in told and part[3] >= fresh:
            told.add(i)
            add(LOW, "Earnings call", "Software found a figure management stopped giving. Nobody has checked it yet.", at, i)
    for i, r in smart_rows(con).items():
        if i in why and r["change"] is not None and abs(r["change"]) >= 15 and r["ow"] + r["uw"] >= 10:
            add(LOW, "Funds", f"Share of schemes overweight {'rose' if r['change'] > 0 else 'fell'} by {abs(r['change'])} points in three months, to {r['share']}%", T.one(con, "SELECT max(fetched_at) FROM fund_manager_disclosure_log") or iso, i)
    import boat as B
    if B.ready(con):
        fl, day0 = B.flows(con), T.one(con, "SELECT max(announced_at) FROM fund_scheme_month") or iso
        for x in B.watch(con, follow):
            size = f"₹{x['cr']:,} crore" if x["cr"] else "a small amount"
            add(MID if x["major"] else LOW, "Followed fund", f"{x['who']}: {x['what'].lower()} {x['symbol']}, {size} in {T.month(x['period'])}" + (f", now {x['w']}% of the shares" if x["w"] else f", was {x['was']}%"), day0, x["isin"] if x["isin"] in nm else None, f"money/xray/{x['key']}")
        for i in why:
            v = fl["rows"].get(i)
            if v and v["buy"] + v["sell"] >= 10 and abs(v["buy"] - v["sell"]) >= 0.4 * (v["buy"] + v["sell"]):
                add(LOW, "Funds", f"{v['buy']} schemes bought and {v['sell']} sold in {T.month(fl['month'])}, net {'buying' if v['net'] > 0 else 'selling'} of ₹{abs(v['net']):,.0f} crore", day0, i, "money")
    for p in T.status(con, now)["problems"]:
        add(HIGH, "Data", p, iso, link="audit")
    seen, uniq = set(), []
    for a in out:                                          # one filing can arrive twice under two headings
        key = (a["isin"], a["kind"], a["text"], a["at"])
        if key not in seen:
            seen.add(key); uniq.append(a)
    rank = {HIGH: 0, MID: 1, LOW: 2}
    uniq.sort(key=lambda a: a["at"], reverse=True)
    uniq.sort(key=lambda a: rank[a["level"]])
    out = {"at": now.isoformat(timespec="seconds"), "rows": uniq, "counts": {k: sum(a["level"] == k for a in uniq) for k in rank}, "names": len(why),
           "rules": ["High: a market warning that is on, a new surveillance stage, a rise in pledged shares, a price move of four or more times the usual range, or a fault in our own data.",
                     "Medium: a price move of two to four times the usual range, an important filing in the last five days, or a date within a week.", "Low: later dates, unchecked findings from earnings calls, and shifts in what funds hold.",
                     "Done and snoozed marks stay in this browser; nothing is sent to a phone or by mail. An alert never changes a list and never trades."]}
    T.assert_plain(out, skip=SKIP)
    return out


# ---------- fund managers ----------
def tilts(sec, rows):
    """rows of schemes from scheme_view -> {(house, fund): {sector: points}}: sector share of the stocks we can classify, minus the same share in the scheme's benchmark."""
    h, b = {}, {}
    for i, r in rows:
        s = sec.get(i)
        if not s:
            continue
        k = (r[0], r[2])
        w = r[4] or 0
        h.setdefault(k, {})[s] = h.setdefault(k, {}).get(s, 0) + w
        if r[5] is not None:
            b.setdefault(k, {})[s] = b.setdefault(k, {}).get(s, 0) + w - r[5]
    out = {}
    for k in b:
        ht, bt = sum(h[k].values()), sum(b[k].values())
        if ht > 0 and bt > 50:                            # a benchmark list we can barely map is no yardstick
            out[k] = {s: 100 * h[k].get(s, 0) / ht - 100 * b[k].get(s, 0) / bt for s in set(h[k]) | set(b[k])}
    return out


def people(s):
    return [x.strip() for x in re.split(r"[&,]", s or "") if x.strip()]


def manager(con, who, house):
    """One manager team: newest schemes, biggest bets, adds and trims, sector tilt, monthly record, and where they touch our lists."""
    now, nm, sec, lst = T.now().isoformat(timespec="seconds"), T.names(con), sectors(con), S.lists(con)
    by0, by3 = (E.cached(k, 900, lambda n=n: S.scheme_view(con, now, n)) for k, n in (("smart_now", 0), ("smart_3m", 3)))
    mine = lambda r: r[0] == house and (r[3] or "") == who
    f0, f3, held = {}, {}, {}
    for i, rs in by0.items():
        for r in rs:
            if mine(r):
                if r[4] is not None:
                    f0.setdefault(r[2], {})[i] = r[4]
                held.setdefault(i, []).append(r)
    for i, rs in by3.items():
        for r in rs:
            if r[0] == house and r[2] in f0 and r[4] is not None:
                f3.setdefault(r[2], {})[i] = r[4]
    if not f0:
        return {"found": False}
    disp = lambda i, rs: nm[i]["symbol"] if i in nm else next((r[6] for r in rs if r[6]), i)
    bets = []
    for i, rs in held.items():
        a = [r[5] for r in rs if r[5] is not None]
        if a:
            bets.append({"isin": i if i in nm else None, "symbol": disp(i, rs), "active": round(sum(a) / len(a), 2), "weight": round(sum(r[4] or 0 for r in rs) / len(rs), 2), "list": S.KIND.get(lst.get(i)) or ""})
    big = [{"isin": i if i in nm else None, "symbol": disp(i, rs), "weight": round(sum(r[4] or 0 for r in rs) / len(f0), 2), "active": None, "list": S.KIND.get(lst.get(i)) or ""} for i, rs in held.items() if any(r[4] for r in rs)]
    both = [f for f in f0 if f in f3]
    ch = []
    for i in {x for f in both for x in f0[f]} | {x for f in both for x in f3[f]}:
        a, b = (sum(g[f].get(i, 0) for f in both) / len(both) for g in (f0, f3))
        if abs(a - b) >= 0.25:
            ch.append({"isin": i if i in nm else None, "symbol": disp(i, held.get(i) or by3[i]), "now": round(a, 2), "before": round(b, 2), "by": round(a - b, 2), "new": b == 0, "gone": a == 0})
    ch.sort(key=lambda c: -c["by"])
    tt = tilts(sec, [(i, r) for i, rs in held.items() for r in rs])
    tilt = {}
    for v in tt.values():
        for k, x in v.items():
            tilt[k] = tilt.get(k, 0) + x / len(tt)
    measured = len({r[2] for rs in held.values() for r in rs if r[5] is not None})
    rec = T.rows(con, """SELECT fund, period, d0, d1, isin, company, rel_ret, verdict FROM fund_manager_performance WHERE managers = ? AND house = ? AND benchmark_basis = 'printed' ORDER BY period DESC, fund""", who, house)
    done = [r for r in rec if r["verdict"]]
    from fund_managers import NAMES
    out = {"found": True, "who": who, "house": NAMES.get(house) or T.one(con, "SELECT max(house_name) FROM fund_manager_holding WHERE house = ?", house), "schemes": [{"fund": f, "names": len(v), "sum": round(sum(v.values()))} for f, v in sorted(f0.items())], "measured": measured,
           "bets": sorted(bets, key=lambda b: -b["active"])[:12], "least": sorted(bets, key=lambda b: b["active"])[:6], "big": sorted(big, key=lambda b: -b["weight"])[:12] if not bets else [], "adds": [c for c in ch if c["by"] > 0][:10], "trims": [c for c in ch if c["by"] < 0][::-1][:10], "compared": len(both),
           "tilt": sorted([{"name": k, "by": round(v, 1)} for k, v in tilt.items() if abs(v) >= 0.1], key=lambda t: -t["by"]), "ours": [{"isin": i, "symbol": nm[i]["symbol"], "list": S.KIND[lst[i]], "weight": round(max(r[4] or 0 for r in held[i]), 2)} for i in held if i in lst and i in nm and any(r[4] for r in held[i])],
           "months": len(done), "hits": sum(r["verdict"] == "Hit" for r in done), "chance": E.coin(sum(r["verdict"] == "Hit" for r in done), len(done)) if done else None,
           "record": [{"fund": r["fund"], "month": T.month(r["period"]), "symbol": nm[r["isin"]]["symbol"] if r["isin"] in nm else r["company"], "rel": None if r["rel_ret"] is None else round(r["rel_ret"] * 100, 1), "verdict": {"Hit": "Beat", "Miss": "Lagged"}.get(r["verdict"], "Waiting")} for r in rec[:24]],
           "note": "The source credits every scheme to the team named today. If a manager changed, older months may belong to someone else."}
    T.assert_plain(out, skip=SKIP + ("record", "company"))
    return out


def crowd(con):
    """Sector tilt by fund house, and the names most and least owned. Counts and averages of the newest portfolios, nothing more."""
    def build():
        now, nm, sec = T.now().isoformat(timespec="seconds"), T.names(con), sectors(con)
        by, houses, names = E.cached("smart_now", 900, lambda: S.scheme_view(con, now, 0)), {}, {}
        for (h, f), v in tilts(sec, [(i, r) for i, rs in by.items() for r in rs]).items():
            houses.setdefault(h, []).append(v)
        names = {r[0]: r[1] for rs in by.values() for r in rs}
        from fund_managers import NAMES
        hs = sorted([h for h in houses if len(houses[h]) >= 2], key=lambda h: -len(houses[h]))[:14]
        avg = lambda h, s: sum(v.get(s, 0) for v in houses[h]) / len(houses[h])
        ss = sorted({s for h in hs for v in houses[h] for s in v}, key=lambda s: -sum(abs(avg(h, s)) for h in hs))[:12]
        rows = [r for r in smart_rows(con).values() if r["share"] is not None and r["ow"] + r["uw"] >= 20 and r["isin"] in nm]
        slim = lambda v: [{k: r[k] for k in ("isin", "symbol", "ow", "uw", "share", "change")} for r in v]
        moved = [r for r in rows if r["change"] is not None]
        return {"houses": [{"name": NAMES.get(h) or names[h], "schemes": len(houses[h]), "cells": [round(avg(h, s), 1) for s in ss]} for h in hs], "sectors": ss, "most": slim(sorted(rows, key=lambda r: (-r["share"], -r["ow"]))[:12]), "least": slim(sorted(rows, key=lambda r: (r["share"], -r["uw"]))[:12]),
                "up": slim(sorted(moved, key=lambda r: -r["change"])[:10]), "down": slim(sorted(moved, key=lambda r: r["change"])[:10])}
    return E.cached("crowd", 900, build)


# ---------- compliance and data freshness ----------
def compliance(con):
    import csv
    now, nm = T.now(), T.names(con)
    d = now.date().isoformat()
    with open(E.ROOT / "config/restricted_list.csv", newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("isin")]
    ok = cleared(con)
    clear = [{"isin": r["isin"], "symbol": nm[r["isin"]]["symbol"], "name": nm[r["isin"]]["name"], "to": T.day(r["cleared_to"]), "left": (date.fromisoformat(r["cleared_to"]) - now.date()).days} for r in rows if r["isin"] in nm and ok(r["isin"])]
    q = lambda sql: T.one(con, sql)
    src = E.cached("desk_fresh", 120, lambda: [("Stock prices", q("SELECT max(date) FROM price_daily WHERE kind = 'stock'"), 4, "Yahoo, checked weekly against NSE files"), ("Index closes", q("SELECT max(date) FROM index_daily"), 4, "NSE daily index file"), ("News and filings", q("SELECT max(fetched_at) FROM (SELECT fetched_at FROM news_item ORDER BY rowid DESC LIMIT 500)"), 1, "NSE, RBI, SEBI, ET, Mint"),
           ("Foreign and domestic flows", q("SELECT max(period) FROM macro_series WHERE series_id = 'FII_NET_CASH'"), 4, "NSE provisional figures"), ("Bulk and block deals", q("SELECT max(deal_date) FROM large_deal"), 5, "NSE large-deal snapshot"), ("Results dates", q("SELECT max(loaded_at) FROM catalyst_calendar"), 3, "NSE board meetings"),
           ("Quarterly results", q("SELECT max(fetched_at) FROM company_financials"), 4, "As filed, NSE XBRL"), ("Company ratios", q("SELECT max(snapshot_date) FROM vendor_fundamentals_snapshot"), 30, "Screener, restated and not verified"), ("Liquidity and surveillance", q("SELECT max(as_of) FROM universe_tier"), 8, "NSE delivery and surveillance files"),
           ("Promoter pledges", q("SELECT max(announced_at) FROM pledge_snapshot"), 8, "NSE pledge disclosure"), ("Fund portfolios", q("SELECT max(fetched_at) FROM fund_manager_disclosure_log") if S.tables(con) else None, 40, "Monthly portfolios through the fund-house dashboard, checked every Sunday"), ("Weekly screen", q("SELECT max(as_of) FROM selective_long_screen"), 8, "Our own rules")])
    fresh = [{"name": n, "on": T.day(str(v)) if v else "Never", "old": not v or (now.date() - date.fromisoformat(str(v)[:10])).days > lim, "from": s} for n, v, lim, s in src]
    fix = [{"on": T.day(a), "what": T.clean(t), "rows": n, "why": T.clean(r.split("; ")[0])[:200]} for a, t, n, r in con.execute("SELECT made_at, tbl, n_rows, reason FROM data_correction ORDER BY made_at DESC LIMIT 12")]
    lay = [{"name": n, "ok": s == "ok", "note": x} for n, s, x in con.execute("SELECT name, status, note FROM layer_status ORDER BY layer")]
    g = T.graduation(con)
    out = {"cleared": sorted(clear, key=lambda c: c["symbol"]), "restricted": len(nm) - len(clear), "total": len(nm), "expired": sum(1 for r in rows if not ok(r["isin"])), "fresh": fresh, "stale": sum(f["old"] for f in fresh), "fixes": fix, "layers": lay, "met": g.get("met", 0), "of": g.get("total", 0),
           "checks": [{"item": c["item"], "ok": c["ok"], "now": c["now"]} for c in g.get("checks", [])], "paid": "Free sources only. FRED, Tapetide, CommodityPriceAPI, HuggingFace and data.gov.in keys were skipped by you on 19 Dec 2026.", "today": T.day(d)}
    T.assert_plain(out, skip=SKIP)
    return out


SAVED = E.ROOT / "data/cache/desk.pkl"
SLOW = ("smart_rows", "smart_now", "smart_cover", "smart_team", "smart_3m", "longterm", "crowd")


def stamp(con):
    """Changes whenever prices, vendor ratios or fund portfolios do."""
    return con.execute("SELECT (SELECT max(rowid) FROM fund_manager_holding), (SELECT max(rowid) FROM price_daily), (SELECT max(snapshot_date) FROM vendor_fundamentals_snapshot)").fetchone() if S.tables(con) else None


def tag(con):
    import views
    return ([Path(m.__file__).stat().st_mtime_ns for m in (S, sys.modules[__name__], T, views)], stamp(con), T.now().date().isoformat())


_was = {"tag": None}


def load(con):
    """The slow shared figures from the last prepare.py run. True when they match today's data."""
    import pickle
    now = tag(con)
    if _was["tag"] != now and SAVED.exists():
        try:
            with SAVED.open("rb") as f:
                was, got = pickle.load(f)                  # written by build() only
            if was[0] == now[0]:
                E.put(got, 1500)
                _was["tag"] = was
        except Exception:                                  # an old or half-written file is simply rebuilt
            pass
    if _was["tag"]:
        E.keep(SLOW, 1500)
    return _was["tag"] == now


def build(con):
    import pickle
    import boat as B
    import views
    now = tag(con)

    def work():
        if S.tables(con):
            S.smart(con)
            E.cached("smart_3m", 1500, lambda: S.scheme_view(con, T.now().isoformat(timespec="seconds"), 3))
            crowd(con)
        E.cached("longterm", 1500, lambda: views._all(con))
    got = E.renew(SLOW, 1500, work)
    SAVED.parent.mkdir(exist_ok=True)
    tmp = SAVED.with_suffix(f".{os.getpid()}.tmp")
    with tmp.open("wb") as f:
        pickle.dump((now, got), f, protocol=5)
    B.settle(tmp, SAVED)


# ---------- written briefs ----------
KINDS = {"daily": "Morning brief", "weekly": "Weekly summary", "monthly": "Monthly report"}


def brief(con, kind="daily", extra=(), u=None):
    """The same facts as the pages, as Markdown that can be pasted or saved."""
    t, now = T.today(con), T.now()
    d = now.date()
    al, idl = alerts(con, extra, (), u), ideas(con)
    L = [f"# {KINDS[kind]}, {d:%A} {T.day(d.isoformat())}", "", f"**{t['hero']['title']}.** {t['hero']['text']} {t['hero']['next']}", "", "## Market", ""]
    L += [f"- {m['label']}: {m['value']}" + (f" ({m['chg']:+.2f}%)" if m["chg"] is not None else f", {m['word'].lower()}" if m.get("word") else "") for m in t["macro"]] + [f"- {r['text']}" for r in t["regime"]] + ["", "## What it means", ""] + [f"- {b['text']}" for b in t["meaning"]]
    top = [a for a in al["rows"] if a["level"] != LOW][:12]
    L += ["", "## Alerts", ""] + ([f"- {a['level']}: {a['symbol'] + ', ' if a['symbol'] else ''}{a['text']}{'' if a['kind'] == 'Date' else f" ({a['on']})"}" for a in top] or ["- None above low."])
    L += ["", "## Ideas", ""] + ([f"- {r['symbol']} ({r['stage']}): {r['why']}" + (f" Still missing: {', '.join(r['missing'])}." if r["missing"] else "") + (f" Next: {r['event']}." if r["event"] else "") for r in idl["rows"] if not r["stage"].startswith("Avoid") and "limit" not in r["stage"]] or ["- None."])
    L += ["", f"Avoid for now: {', '.join(r['symbol'] for r in idl['rows'] if r['stage'] == 'Avoid')}.", "", "## Shared risk", ""]
    o = O.check(con)
    L += [f"- {o['head']}"] + [f"- {r['name']}: {', '.join(m['symbol'] for m in r['members'])} ({r['level'].lower()})" for r in o["risks"][:4]] + [f"- If each took the policy's 3% ceiling, {o['cash']}% of capital would still have to stay in cash."]
    if S.tables(con):
        fl = S.flags(list(smart_rows(con).values()))
        L += ["", "## Fund managers", ""] + ([f"- {f['symbol']}: {f['ow']} schemes over, {f['uw']} under. {f['list_name']}." for f in fl] or ["- No disagreement with our lists."]) + ["- Weights come from monthly portfolios as parsed by the source, not verified."]
        if kind == "monthly":
            c = crowd(con)
            L += [f"- Most widely overweight: {', '.join(r['symbol'] for r in c['most'][:8])}", f"- Most widely underweight: {', '.join(r['symbol'] for r in c['least'][:8])}"]
    if kind != "daily":
        cats = [(e["event_date"], i, e["kind"]) for i, es in T.catalysts(con, d).items() for e in es]
        nm = T.names(con)
        L += ["", "## Dates ahead", ""] + [f"- {T.dated(a)}: {nm[i]['symbol']}, {T.cat_name(k).lower()}" for a, i, k in sorted(cats) if i in nm and (date.fromisoformat(a) - d).days <= (14 if kind == "weekly" else 45)][:40]
        a = T.rows(con, "SELECT symbol, hold, setup, market_bp, sector_bp, idio_bp, net_after_tax_bp AS net FROM paper_attribution WHERE status = 'closed' AND as_of = (SELECT max(as_of) FROM paper_attribution) ORDER BY hold DESC, symbol")
        L += ["", "## Paper results", "", t["score"]["text"], ""] + ([f"- {r['symbol']}, {r['hold']} day{'s' if r['hold'] > 1 else ''}: {r['net'] / 100:+.2f}% against the Nifty 500 after costs, assumed slippage and tax" for r in a if r["net"] is not None] or ["- None closed."])
        g = T.graduation(con)
        L += [] if not g.get("checks") else ["", "## Before real money", "", f"{g.get('met', 0)} of {g.get('total', 0)} conditions met."] + [f"- {'Met' if c['ok'] else 'Open'}: {c['item']} ({c['now']})" for c in g.get("checks", [])]
    L += ["", "Research only, on paper. Not investment advice, not an order, not a position size. A week with no buy candidate is a normal result.", ""]
    md = "\n".join(L)
    if T.CODE.search(md):
        raise AssertionError(f"internal code in the brief: {T.CODE.search(md)[0]}")
    return {"kind": kind, "name": KINDS[kind], "day": d.isoformat(), "text_md": md}


def parse(s):
    """'INE...:3,INE...:2.5' -> {isin: weight}; raises ValueError on anything else.
    With 'all:9300:2026-12-24' in front it is a fund's full list (today.Whole): percent of the whole fund, its size in crore and the day it was typed."""
    out, head, rest = {}, *s.partition(",")[::2]
    m = re.fullmatch(r"all:(\d{1,7}):(20\d\d-\d\d-\d\d)", head)
    if m:
        try:
            out, s = T.Whole(), rest
            out.crore, out.on = int(m[1]) or None, date.fromisoformat(m[2]).isoformat()
        except ValueError:
            raise ValueError("The day of this list is not valid.") from None
    for x in [x for x in s.split(",") if x]:
        m = re.fullmatch(r"(IN[A-Z0-9]{10}):(\d{1,3}(?:\.\d{1,2})?)", x)
        if not m:
            raise ValueError("Each holding is a company and a weight.")
        out[m[1]] = float(m[2])
    if m0 := isinstance(out, T.Whole):
        if not 1 <= len(out) <= LISTN or not 0 < sum(out.values()) <= 150:
            raise ValueError(f"A list needs one to {LISTN} companies, and weights that add to 150% at most.")
    if not m0 and (len(out) > MAXN or sum(out.values()) > 100.001):
        raise ValueError(f"Up to {MAXN} companies, and the weights may not add to more than 100%.")
    return out


def _selftest(con=None):
    import pandas as pd
    assert parse("INE009A01021:3,INE467B01029:2.5") == {"INE009A01021": 3.0, "INE467B01029": 2.5} and parse("") == {}
    a = parse("all:9300:2026-12-24,INE009A01021:3.25,INE467B01029:101")
    assert isinstance(a, T.Whole) and dict(a) == {"INE009A01021": 3.25, "INE467B01029": 101.0} and (a.crore, a.on) == (9300, "2026-12-24") and parse("all:0:2026-12-24,INE009A01021:3").crore is None
    for bad in ("all:9300:2026-12-24", "all:9300:2026-13-40,INE009A01021:3", "all:9300:2026-12-24,INE009A01021:99,INE467B01029:99", "INE009A01021", "x:1", "INE009A01021:-3", "INE009A01021:60,INE467B01029:60", "INE009A01021:1e5"):
        try:
            parse(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")
    assert abs(fall(pd.Series([.1, -.5, .2])) + .5) < 1e-9 and fall(pd.Series([-.1, .5])) < -.09 and people("A & B, C") == ["A", "B", "C"]
    i = pd.date_range("2024-01-01", periods=300).strftime("%Y-%m-%d")
    m = pd.Series([.01 if k % 2 else -.008 for k in range(300)], index=i)
    px = pd.DataFrame({"A": (1 + 2 * m).cumprod(), "NIFTY500": (1 + m).cumprod()})
    h, b, _ = history(px, {"A": 5.0})
    assert abs(b["A"] - 2) < 1e-6 and abs(h["beta"] - 2) < 1e-6 and h["te"] > 0, "a stock that always moves twice the index has a sensitivity of 2"
    t = tilts({"x": "A", "y": "B"}, [("x", ("h", "", "f", "", 60.0, 10.0, "")), ("y", ("h", "", "f", "", 40.0, -10.0, ""))])["h", "f"]
    assert abs(t["A"] - 10) < 1e-9 and abs(sum(t.values())) < 1e-9, "sector tilts must cancel out"
    if con is None:
        return
    p = portfolio(con, {"INE009A01021": 10, "INE467B01029": 5}, {"rupee": 5}, 1000)
    r = next(s for s in p["stress"] if s["id"] == "rupee")
    f = [E.filings_part(con, "inr_usd", "it_services", i, .05, T.now().date().isoformat(), E.A["pass_through"])["ebitda"] for i in ("INE009A01021", "INE467B01029")]
    assert abs(r["profit"] - (10 * f[0] + 5 * f[1]) / 15) < .06 and p["cash"] == 85 and p["breaks"] >= 3 and any(not c["ok"] and "one company" in c["what"] for c in p["policy"]), "weights above 3% must be named"
    down = next(s for s in portfolio(con, {"INE009A01021": 10}, {"rupee": -5})["stress"] if s["id"] == "rupee")
    assert down["profit"] < 0 < r["profit"], "an exporter gains from a weak rupee and loses from a strong one"
    assert portfolio(con, {})["empty"] and ideas(con)["rows"] and alerts(con)["rules"]
    c = compliance(con)
    assert len(c["cleared"]) + c["restricted"] == c["total"]
    for k in KINDS:
        assert "Not investment advice" in brief(con, k)["text_md"]
    if S.tables(con):
        m = S.managers(con)[0]
        g = manager(con, m["who"], con.execute("SELECT house FROM fund_manager_performance WHERE managers = ? LIMIT 1", (m["who"],)).fetchone()[0])
        assert g["found"] and g["months"] >= 6 and crowd(con)["houses"]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    c = sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True, timeout=60)
    if sys.argv[1:] and (sys.argv[1] in KINDS or sys.argv[1] == "auto") and len(sys.argv) == 2:
        d = T.now().date()
        for k in [sys.argv[1]] if sys.argv[1] != "auto" else ["daily"] * (d.weekday() < 5) + ["weekly"] * (d.weekday() == 5) + ["monthly"] * (d.day == 1):
            b = brief(c, k)
            out = E.ROOT / "outputs/reports" / f"{k}_{b['day']}.md"
            out.parent.mkdir(exist_ok=True)
            out.write_text(b["text_md"], encoding="utf-8")
            print(out)
    elif sys.argv[1:]:
        sys.exit(f"usage: desk.py [auto|{'|'.join(KINDS)}]")
    else:
        _selftest(c)
        print("desk selftest ok")
