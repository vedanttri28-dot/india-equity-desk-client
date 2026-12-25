"""India's bonds, rates and economy: the 10-year government bond yield, the curve, what shares earn beside it, the RBI's rates, foreign money and the official numbers.

  rates(con)       everything about India's rates that is the same for every fund
  felt(con, key)   what the fund, its benchmark and its shares did in the weeks the yield moved
  economy(con)     the official Indian numbers, newest first print, each with its month and its source
Yields come from RBI pages through scripts/fetch_gsec.py. 'filed' marks RBI's own print, 'ours' a day worked out from NSE's bond index. Descriptive: no forecast, no odds.
"""
import json
import sqlite3
import statistics
from bisect import bisect_right
from datetime import date, timedelta
from pathlib import Path

import numpy as np

import boat as B
import notes as N
import tech as X
import today as T

ROOT = Path(__file__).resolve().parents[1]
OWN = N.mark(Path(__file__))
ENT, WSS, HOME = "IN10Y_YIELD", "https://www.rbi.org.in/Scripts/WSSViewDetail.aspx?TYPE=Section&PARAM1=4", "https://www.rbi.org.in/"
POINTS = [("INGS_3Y", 3), ("INGS_5Y", 5), ("INGS_10Y", 10), ("INGS_15Y", 15), ("INGS_30Y", 30)]
r2 = lambda x, d=2: None if x is None else round(float(x), d)
# name, series, how to read it, what it is, whether a rise is good news (1), bad news (-1) or neither for Indian shares as a whole, source, address
NUMBERS = [("Consumer prices", "CPI_ALLINDIA_COMBINED_YOY", "level", "% more than a year before", -1, "Ministry of Statistics", "https://www.mospi.gov.in/cpi"),
           ("Factory output", "IIP22.GENERAL_YOY", "level", "% more than a year before", 1, "Ministry of Statistics", "https://www.mospi.gov.in/iip"),
           ("Vehicles made", "IIP22.MANUFACTURING_MANUFACTURE_OF_MOTOR_VEHIC_YOY", "level", "% more than a year before", 1, "Ministry of Statistics", "https://www.mospi.gov.in/iip"),
           ("Building goods made", "IIP22.INFRASTRUCTURE_CONSTRUCTION_GOODS_YOY", "level", "% more than a year before", 1, "Ministry of Statistics", "https://www.mospi.gov.in/iip"),
           ("Bank loans", "CREDIT.I_GROSS_BANK_CREDIT_II_III", "yoy", "% more than a year before", 1, "Reserve Bank of India", "https://www.rbi.org.in/Scripts/Data_Sectoral_Deployment.aspx"),
           ("Vehicle loans", "CREDIT.4_7_VEHICLE_LOANS", "yoy", "% more than a year before", 1, "Reserve Bank of India", "https://www.rbi.org.in/Scripts/Data_Sectoral_Deployment.aspx"),
           ("Foreign exchange reserves", "FXRES_TOTALRESERVESUSD", "bn", "US$ billion", 1, "Reserve Bank of India", "https://www.rbi.org.in/Scripts/WSSViewDetail.aspx?TYPE=Section&PARAM1=2")]


def ten(con):
    """[(day, yield, 'verified' or 'inferred')], oldest first."""
    return con.execute("SELECT date, close, verification FROM price_daily WHERE entity = ? AND close > 0 ORDER BY date", (ENT,)).fetchall()


def ser(con, sid):
    return con.execute("SELECT period, value FROM macro_series WHERE series_id = ? AND value IS NOT NULL ORDER BY period", (sid,)).fetchall()


def back(ds, v, months):
    j = X.ago(ds, months, 10)
    return None if j is None or j < 0 else v[j]


def asof(rows, d):
    j = bisect_right([p for p, _ in rows], d) - 1
    return rows[j][1] if j >= 0 else None


def flows(con):
    """What foreign funds and Indian institutions bought less what they sold on the exchanges, ₹ crore a day."""
    f, d = dict(ser(con, "FII_NET_CASH")), dict(ser(con, "DII_NET_CASH"))
    ds = sorted(set(f) & set(d))
    if not ds:
        return None
    m = [x for x in ds if x[:7] == ds[-1][:7]]
    run = 0
    for x in reversed(ds):
        if (f[x] > 0) != (f[ds[-1]] > 0):
            break
        run += 1
    return {"on": ds[-1], "f": round(f[ds[-1]]), "d": round(d[ds[-1]]), "mf": round(sum(f[x] for x in m)), "md": round(sum(d[x] for x in m)), "n": len(m), "month": T.month(ds[-1][:7]), "run": run, "from": ds[0], "x": ds[-24:], "fx": [round(f[x]) for x in ds[-24:]], "dx": [round(d[x]) for x in ds[-24:]]}


def economy(con):
    out = []
    for name, sid, how, unit, good, who, url in NUMBERS:
        r = ser(con, sid)
        if how == "yoy":
            q = {p[:7]: v for p, v in r}
            r = [(p, 100 * (v / q[b] - 1)) for p, v in q.items() if (b := f"{int(p[:4]) - 1}{p[4:]}") in q and q[b]]
        elif how == "bn":
            r = [(p, v / 1000) for p, v in r]
        if len(r) < 3:
            continue
        yr = asof([(p[:7], v) for p, v in r], f"{int(r[-1][0][:4]) - 1}{r[-1][0][4:7]}")
        out.append({"name": name, "unit": unit, "now": r2(r[-1][1], 1), "was": r2(r[-2][1], 1), "year": r2(yr, 1), "good": good, "on": T.day(r[-1][0]) if len(r[-1][0]) > 7 and how == "bn" else T.month(r[-1][0][:7]), "at": r[-1][0], "line": [r2(v, 2) for _, v in (r[::4] if how == "bn" else r)[-24:]], "src": [who, url]})
    return out


def pays(con, name, W):
    """What the index's companies earn for every ₹100 of price (one over the P/E NSE prints), beside the bond yield of the same day."""
    q = con.execute("SELECT date, pe FROM index_daily WHERE index_name = ? AND pe > 0 ORDER BY date", (name,)).fetchall()
    ds, v = [a for a, _, _ in W], [b for _, b, _ in W]
    g = [(d, 100 / pe, v[j]) for d, pe in q if (j := bisect_right(ds, d) - 1) >= 0 and (date.fromisoformat(d) - date.fromisoformat(ds[j])).days < 8]
    if len(g) < 250:
        return None
    gap = [a - b for _, a, b in g]
    wk = g[::5] + ([g[-1]] if (len(g) - 1) % 5 else [])
    return {"name": name, "on": T.day(g[-1][0]), "pe": r2(100 / g[-1][1], 1), "earn": r2(g[-1][1]), "bond": r2(g[-1][2]), "gap": r2(gap[-1]), "med": r2(statistics.median(gap)), "wider": round(100 * sum(x < gap[-1] for x in gap) / len(gap)), "from": T.month(g[0][0][:7]), "n": len(g),
            "x": [a for a, _, _ in wk], "e": [r2(b) for _, b, _ in wk], "b": [r2(c) for _, _, c in wk]}


def miss(con):
    import fetch_gsec
    return fetch_gsec.check(con)


def rates(con):
    return B.mem(("bonds", OWN, N.wave(con), T.now().date().isoformat()), lambda: _rates(con))


def _rates(con):
    W = ten(con)
    if len(W) < 300:
        return {"found": False}
    ds, v = [a for a, _, _ in W], [b for _, b, _ in W]
    ch = lambda m: (lambda a: None if a is None else r2(v[-1] - a))(back(ds, v, m))
    wk = bisect_right(ds, (date.fromisoformat(ds[-1]) - timedelta(7)).isoformat()) - 1
    d1 = [abs(b - a) for a, b in zip(v[-251:], v[-250:])]
    yr = [(b, a) for a, b, _ in W if a > (date.fromisoformat(ds[-1]) - timedelta(365)).isoformat()]
    own = [(a, b) for a, b, k in W if k == "verified"][-1]
    m = miss(con)
    pol = [(p, x) for p, x in ser(con, "REPO")]
    wkrepo, now = ser(con, "IN_REPO_WEEK"), {k: (ser(con, k) or [(None, None)])[-1] for k in ("IN_REPO", "IN_SDF", "IN_CRR", "IN91D")}
    tb, tb1 = ser(con, "IN91D_WEEK"), ser(con, "IN364D_WEEK")
    us = con.execute("SELECT date, max(close) FROM price_daily WHERE entity = 'US10Y_YIELD' AND close > 0 GROUP BY date ORDER BY date").fetchall()
    cpi = ser(con, "CPI_ALLINDIA_COMBINED_YOY")
    pts = [[lab, y, r2(x[-1][1]), x[-1][0]] for sid, y in POINTS if (x := ser(con, sid)) for lab in [f"{y} years"]]
    last = pts[0][3] if pts else ds[-1]
    ly = (date.fromisoformat(last) - timedelta(364)).isoformat()
    b91 = now["IN91D"] if now["IN91D"][1] else tb[-1]
    short = [["RBI rate", 0, asof(wkrepo, last) if now["IN_REPO"][1] is None else now["IN_REPO"][1], asof(wkrepo, ly), last], ["3 months", .25, b91[1], asof(tb, ly), b91[0]], ["1 year", 1, tb1[-1][1], asof(tb1, ly), tb1[-1][0]]]
    curve = [[a, b, r2(c), r2(d), T.day(e)] for a, b, c, d, e in short if c] + [[a, b, c, r2(asof(list(zip(ds, v)), ly)) if b == 10 else None, T.day(e)] for a, b, c, e in pts]
    usl = lambda d: asof(us, d)
    step = [(a, b) for i, (a, b) in enumerate(wkrepo) if not i or b != wkrepo[i - 1][1]]
    weekly = {}
    for a, b, _ in W:
        weekly[date.fromisoformat(a).isocalendar()[:2]] = (a, r2(b))
    w = list(weekly.values())
    return {"found": True, "now": r2(v[-1]), "at": ds[-1], "on": T.day(ds[-1]), "how": W[-1][2], "rbi": [r2(own[1], 4), T.day(own[0])], "day": r2(100 * (v[-1] - v[-2]), 1), "w1": r2(v[-1] - v[wk]), "m1": ch(1), "m3": ch(3), "y1": ch(12), "usual": r2(100 * statistics.median(d1), 1),
            "hi": [r2(max(yr)[0]), T.day(max(yr)[1])], "lo": [r2(min(yr)[0]), T.day(min(yr)[1])], "line": [r2(x) for x in v[-44:]], "miss": m, "wx": [a for a, _ in w], "wy": [b for _, b in w],
            "repo": {"now": now["IN_REPO"][1] or pol[-1][1], "on": T.day(pol[-1][0]), "ch": r2(pol[-1][1] - pol[-2][1]), "rises": sum(b[1] > a[1] for a, b in zip(pol, pol[1:])), "since": T.day(next((b[0] for a, b in zip(pol, pol[1:]) if b[1] != a[1]), pol[-1][0])), "sdf": now["IN_SDF"][1], "crr": now["IN_CRR"][1], "x": [a for a, _ in step] + [ds[-1]], "y": [b for _, b in step] + [now["IN_REPO"][1] or pol[-1][1]]},
            "over": r2(v[-1] - (now["IN_REPO"][1] or pol[-1][1])), "tb": [r2(now["IN91D"][1] or (tb[-1][1] if tb else None)), T.day(now["IN91D"][0] or tb[-1][0])],
            "us": {"now": r2(us[-1][1]), "on": T.day(us[-1][0]), "gap": r2(v[-1] - us[-1][1]), "gap1": r2(asof(list(zip(ds, v)), (date.fromisoformat(ds[-1]) - timedelta(365)).isoformat()) - usl((date.fromisoformat(ds[-1]) - timedelta(365)).isoformat()))},
            "real": {"cpi": cpi[-1][1], "month": T.month(cpi[-1][0]), "v": r2(v[-1] - cpi[-1][1])} if cpi else None, "curve": curve, "curve_on": T.day(last), "curve_was": T.day(ly), "pay": pays(con, "Nifty 50", W),
            "src": [["Yields and the RBI's own rates", "Reserve Bank of India, front page and Weekly Statistical Supplement (10-year par yield by FBIL)", WSS, "filed"], ["Days between two RBI figures", f"worked out from the price of NSE's 10-year government bond index; on its own that method misses RBI's next weekly figure by {m['median_bp'] / 100:.2f} point in a typical week", "https://www.nseindia.com/all-reports", "ours"],
                    ["US yield", "Yahoo Finance, last close", "https://finance.yahoo.com/quote/%5ETNX", "outside"], ["Earnings of the Nifty 50", "one divided by the P/E NSE prints each day", "https://www.nseindia.com/all-reports", "filed"]]}


def felt(con, key):
    """The fund, the benchmark and each share in weeks the yield moved 0.05 point or more, three years, today's holdings. Then the yield's own effect beside the market's."""
    return B.mem(("bondfelt", OWN, key, N.wave(con), T.now().date().isoformat()), lambda: _felt(con, key))


def _felt(con, key):
    import proof
    import rivals as R
    import whatif
    if key not in B.base(con)["schemes"]:
        return None
    v = R.versus(con, key)
    ks, M, S, L = whatif.sums(con, v)
    if key not in L:
        return None
    y = {}
    for a, b, _ in ten(con):
        y[whatif.D.H.week(a)] = b
    dy = np.array([100 * (y[b] - y[a]) if a in y and b in y else np.nan for a, b in zip(ks, ks[1:])])
    f, b = L[key][0], L["b"][0]
    ok = ~(np.isnan(dy) | np.isnan(f) | np.isnan(b))
    if ok.sum() < 100:
        return None
    side = lambda m: {"n": int(m.sum()), "me": r2(f[m].mean()), "b": r2(b[m].mean()), "won": int((f[m] > b[m]).sum())} if m.sum() > 4 else None
    def fit(z):
        k = ok & ~np.isnan(z)
        if k.sum() < 100:
            return None
        A = np.column_stack([M[k][:, 0], dy[k] / 10])                           # Indian shares, and the yield in tenths of a point
        c, se, _ = proof.fit(z[k], A)
        h = k.sum() // 2
        c1, c2 = proof.fit(z[k][:h], A[:h])[0], proof.fit(z[k][h:], A[h:])[0]
        return [r2(c[1]), r2(2.58 * se[1]), bool(abs(c[1]) > 2.58 * se[1] and c1[1] * c2[1] > 0 and c1[1] * c[1] > 0)]
    last, rows = v["months"][-1], []
    w, bw = v["w"][key].get(last) or {}, v["b"][last]
    for j, z in S.items():
        if w.get(j, 0) >= .05 or bw.get(j, 0) >= .3:
            q = fit(z)
            if q:
                r = v["rows"][j]
                rows.append([r[3], N.person(r[3], con) or r[1], r2(w.get(j, 0)), r2(bw.get(j, 0)), *q])
    return {"weeks": int(ok.sum()), "up": side(ok & (dy >= 5)), "down": side(ok & (dy <= -5)), "gap": fit(f - b), "own": fit(f), "bench": v["bench"]["name"], "looked": len(rows), "clear": sorted((r for r in rows if r[6]), key=lambda r: r[4])}


def _selftest(con=None):
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    assert asof([("a", 1), ("c", 3)], "b") == 1 and asof([("b", 1)], "a") is None
    r = rates(c)
    assert r["found"] and 3 < r["lo"][0] <= r["now"] <= r["hi"][0] < 12, (r["lo"], r["now"], r["hi"])
    assert r["how"] in ("verified", "inferred") and abs(r["now"] - r["rbi"][0]) < .6                      # our last days may not wander off RBI's last print
    assert r["miss"]["median_bp"] < 6, r["miss"]
    assert [x[1] for x in r["curve"]] == sorted(x[1] for x in r["curve"]) and all(3 < x[2] < 12 for x in r["curve"])
    assert r["pay"] and abs(100 / r["pay"]["pe"] - r["pay"]["earn"]) < .02 and r2(r["pay"]["earn"] - r["pay"]["bond"], 1) == r2(r["pay"]["gap"], 1)
    e = economy(c)
    assert len(e) >= 5 and all(x["line"] and x["src"][1].startswith("https://") for x in e)
    assert flows(c)["n"] and "NaN" not in json.dumps([r, e])
    return r["now"]


if __name__ == "__main__":
    import time
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    B.load(c); t = time.time()
    r = _rates(c); print({k: x for k, x in r.items() if k not in ("wx", "wy", "line", "src", "pay")}); print({k: x for k, x in (r["pay"] or {}).items() if k not in "xeb"}); print(len(r["wx"]), r["wx"][0], r["wy"][0], len(json.dumps(r)))
    for e in economy(c): print({k: x for k, x in e.items() if k != "line"})
    f = flows(c); print({k: x for k, x in f.items() if k not in ("x", "fx", "dx")})
    import reading
    print(_felt(c, reading.HOME), round(time.time() - t, 1), "s"); _selftest(c); print("bonds self-test passed")
