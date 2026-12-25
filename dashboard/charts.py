"""Charts from one quarter to thirty years, and what they show, for one share or one market.

From 2019: NSE closing prices, repaired and adjusted for splits, bonuses and dividends. Before 2019: Yahoo's history from data/long.db (scripts/long_prices.py), cleaned by fixed rules and never checked against NSE, so it is always labelled.
Ranges of five years and more use weekly closes. The last close is the price itself; earlier ones are lower by the dividends paid since.
Everything here describes the past. Nothing here is a forecast, and no signal is called 'working' unless the test registry says so.
"""
import json
import sqlite3
import statistics as st
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import company as C                                                            # noqa: E402
import rivals as V                                                             # noqa: E402
import tech as X                                                               # noqa: E402
import today as T                                                              # noqa: E402
import why as W                                                                # noqa: E402
import ohlc                                                                    # noqa: E402

LONG = Path(__file__).resolve().parents[1] / "data/long.db"
JOIN = "2019-01-01"
SPANS = (1, 3, 5, 10, 20, 30)
MARKET = {"brent": ("Brent crude oil", "BRENT_FUT", "BZ=F", "US$ a barrel"), "usdinr": ("US dollar in rupees", "USDINR", "USDINR=X", "\u20b9 for US$1"), "copper": ("Copper", "COPPER_FUT", "HG=F", "US$ a pound"), "aluminium": ("Aluminium", "ALUMINIUM_FUT", "ALI=F", "US$ a tonne"),
          "steel": ("Steel makers (US-listed fund SLX)", None, "SLX", "US$ a share"), "gold": ("Gold", "GOLD_FUT", "GC=F", "US$ an ounce"), "us10y": ("US 10-year yield", "US10Y_YIELD", None, "% a year"), "in10y": ("India 10-year government bond yield", "IN10Y_YIELD", None, "% a year"), "jpyinr": ("Japanese yen in rupees", "JPYINR", "JPYINR=X", "\u20b9 for \u00a51"),
          "freight": ("Dry bulk freight (US-listed fund BDRY)", None, "BDRY", "US$ a share"), "sensex": ("Sensex", "SENSEX", "^BSESN", "points"), "nifty": ("Nifty 50", "NIFTY50", "^NSEI", "points"), "nifty500": ("Nifty 500", "NIFTY500", "^CRSLDX", "points")}


def long_rows(k, cols="d, c, v"):
    if not LONG.exists():
        return [], None
    o = sqlite3.connect(f"file:{LONG.as_posix()}?mode=ro", uri=True)
    try:
        return o.execute(f"SELECT {cols} FROM wk WHERE id = ? ORDER BY d", (k,)).fetchall(), o.execute("SELECT first, cut, dropped, join_d, join_c FROM meta WHERE id = ?", (k,)).fetchone()
    finally:
        o.close()


def week(d):
    return date.fromisoformat(d).isocalendar()[:2]


def weekly(rows):
    """[(date, close, volume)] daily -> the last close and the summed volume of each week."""
    out = {}
    for d, c, v in rows:
        k = week(d)
        out[k] = (d, c, (out[k][2] if k in out else 0) + (v or 0))
    return [out[k] for k in sorted(out)]


def share_weeks(con, isin):
    """Weekly closes with dividends added back, oldest first: Yahoo before 2019, ours after. Also where the history starts and why."""
    new = con.execute("SELECT date, max(adj_close), max(volume) FROM price_daily WHERE entity = ? AND adj_close > 0 GROUP BY date ORDER BY date", (isin,)).fetchall()
    old, m = long_rows(isin)
    if not new:
        new = [(r[0], r[4], r[5]) for r in ohlc.read(con, isin, JOIN)]
    f = 1.0
    if old and m and m[3]:
        a = next((c for d, c, _ in new if d == m[3]), None)
        f = a / m[4] if a and m[4] and 0.5 < a / m[4] < 2 else 1.0
    w = [(d, c * f, v or 0) for d, c, v in old if d < JOIN] + weekly(new)
    return w, (m[0] if m and old else (new[0][0] if new else None)), bool(old), (m[1] if m else None)


def index_weeks(con, name="sensex"):
    """A market's weekly closes. Prices only: an index of this kind leaves dividends out."""
    n, own, ya, unit = MARKET[name]
    old, _ = long_rows(ya) if ya else ([], None)
    new = con.execute("SELECT date, max(close), 0 FROM price_daily WHERE entity = ? AND close > 0 GROUP BY date ORDER BY date", (own,)).fetchall() if own else []
    cut = new[0][0] if new else "9999"
    return [(d, c, v or 0) for d, c, v in old if d < cut] + weekly(new)


def at_or_before(rows, d):
    """Value of the last row on or before a day, by bisection."""
    lo, hi = 0, len(rows)
    while lo < hi:
        mid = (lo + hi) // 2
        if rows[mid][0] <= d:
            lo = mid + 1
        else:
            hi = mid
    return rows[lo - 1] if lo else None


def back_years(d, y):
    x = date.fromisoformat(d)
    try:
        return x.replace(year=x.year - y).isoformat()
    except ValueError:
        return x.replace(year=x.year - y, day=28).isoformat()


def yearly_pace(rows, y):
    """Growth a year over the last y years; None when the history is shorter."""
    if not rows:
        return None
    end, a = rows[-1], at_or_before(rows, back_years(rows[-1][0], y))
    if not a or (date.fromisoformat(back_years(end[0], y)) - date.fromisoformat(a[0])).days > 21:
        return None
    return 100 * ((end[1] / a[1]) ** (1 / y) - 1)


def quarters(rows):
    """{(calendar year, quarter 1-4): return}, each from the last close of the quarter before."""
    last = {}
    for d, c, _ in rows:
        last[(int(d[:4]), (int(d[5:7]) - 1) // 3 + 1)] = c
    ks, out = sorted(last), {}
    for a, b in zip(ks, ks[1:]):
        if (b[0] * 4 + b[1]) - (a[0] * 4 + a[1]) == 1:
            out[b] = 100 * (last[b] / last[a] - 1)
    return out


def falls(rows, n=5, floor=20):
    """The deepest falls from a high, each with how long it took to get back. Overlapping falls are one fall."""
    out, hi, lo = [], rows[0], rows[0]
    for r in rows[1:]:
        if r[1] >= hi[1]:
            if lo[1] < hi[1]:
                out.append((lo[1] / hi[1] - 1, hi[0], lo[0], r[0]))
            hi = lo = r
        elif r[1] < lo[1]:
            lo = r
    if lo[1] < hi[1]:
        out.append((lo[1] / hi[1] - 1, hi[0], lo[0], None))
    out = sorted(x for x in out if x[0] <= -floor / 100)[:n]
    wk = lambda a, b: round((date.fromisoformat(b) - date.fromisoformat(a)).days / 30.44)
    return [{"fall": round(100 * f), "from": T.day(a), "low": T.day(b), "back": T.day(c) if c else None, "down": wk(a, b), "up": wk(b, c) if c else None, "a": a, "b": b, "c": c} for f, a, b, c in sorted(out, key=lambda x: x[1], reverse=True)]


def holds(rows, idx):
    """If bought at any week's close and held 1, 3 or 5 years: how the outcomes spread, and how often it beat the Sensex."""
    out = []
    for y in (1, 3, 5):
        r, b = [], []
        for d, c, _ in rows:
            z = back_years(d, -y)
            if z > rows[-1][0]:
                break
            e = at_or_before(rows, z)
            g = 100 * ((e[1] / c) ** (1 / y) - 1)
            r.append(g)
            i0, i1 = at_or_before(idx, d), at_or_before(idx, z)
            if i0 and i1 and i0 is not i1:
                b.append(g > 100 * ((i1[1] / i0[1]) ** (1 / y) - 1))
        if len(r) >= 52:
            r.sort()
            out.append({"years": y, "n": len(r), "apart": round(len(r) / 52 / y, 1), "low": round(r[0]), "q1": round(r[len(r) // 4]), "mid": round(r[len(r) // 2]), "q3": round(r[3 * len(r) // 4]), "high": round(r[-1]), "up": round(100 * sum(x > 0 for x in r) / len(r)), "beat": round(100 * sum(b) / len(b)) if len(b) > 50 else None})
    return out


def sig(x, n=5):
    return float(f"{x:.{n}g}")


def table_of(q):
    ys = sorted({y for y, _ in q}, reverse=True)
    return [[y, [None if (y, k) not in q else round(q[y, k], 1) for k in (1, 2, 3, 4)]] for y in ys]


def quarter_habit(q, m):
    """For each quarter of the year: middle return, how many years it rose, how many it beat the market."""
    out = []
    for k in (1, 2, 3, 4):
        r = [(q[x], m.get(x)) for x in q if x[1] == k]
        if len(r) >= 5:
            out.append({"q": ["Jan to Mar", "Apr to Jun", "Jul to Sep", "Oct to Dec"][k - 1], "n": len(r), "mid": round(st.median(a for a, _ in r), 1), "up": sum(a > 0 for a, _ in r), "beat": sum(b is not None and a > b for a, b in r), "of": sum(b is not None for _, b in r)})
    return out


def stages(w):
    """Weinstein's four stages from the 30-week average: how long the present one has lasted."""
    c = np.array([x[1] for x in w])
    if len(c) < 45:
        return None
    m = X.sma(c, 30)
    s = [0 if m[i] != m[i] or i < 36 else (1 if c[i] > m[i] and m[i] > m[i - 6] else -1 if c[i] < m[i] and m[i] < m[i - 6] else 0) for i in range(len(c))]
    n = 1
    while n < len(s) and s[-1 - n] == s[-1]:
        n += 1
    name = {1: "Rising (stage 2)", -1: "Falling (stage 4)", 0: "Turning or flat (stage 1 or 3)"}[s[-1]]
    return {"name": name, "tone": {1: "up", -1: "down", 0: "mid"}[s[-1]], "weeks": n, "since": T.day(w[-n][0])}


def crosses(c, d):
    """The last crossing of the 50-day over or under the 200-day average."""
    a, b = X.sma(c, 50), X.sma(c, 200)
    g = a - b
    for i in range(len(c) - 1, 200, -1):
        if g[i] == g[i] and g[i - 1] == g[i - 1] and (g[i] > 0) != (g[i - 1] > 0):
            return {"up": bool(g[i] > 0), "on": T.day(d[i]), "since": round(float(100 * (c[-1] / c[i] - 1)), 1)}
    return None


def chart(con, isin):
    B.fresh(con)
    return B.mem(("lchart", isin), lambda: _chart(con, isin))


def _chart(con, isin):
    f = B.facts(con).get(isin)
    day = W.bars(con, isin, 520)
    if not f or len(day) < 60:
        return {"found": False, "error": "There are fewer than 60 daily prices for this share, too few for a chart."}
    w, first, yahoo, cut = share_weeks(con, isin)
    sx = B.mem("sensex_w", lambda: index_weeks(con, "sensex"))
    r = X.tech(con, isin)
    fine = [x[:2] for x in w if x[0] < JOIN] + [(x[0], x[4]) for x in W.bars(con, isin, 4000) if x[0] >= JOIN]          # daily where we have it, so one year here is the same year as on every other page
    sf = B.mem("sensex_f", lambda: [x[:2] for x in sx if x[0] < JOIN] + con.execute("SELECT date, max(close) FROM price_daily WHERE entity = 'SENSEX' AND close > 0 AND date >= ? GROUP BY date ORDER BY date", (JOIN,)).fetchall())
    ix = dict(con.execute("SELECT date, close FROM index_daily WHERE index_name = 'Nifty 500' AND date >= ?", (day[0][0],)))
    q, qs = quarters(w), B.mem("sensex_q", lambda: quarters(sx))
    col = lambda i, n=5: [sig(x[i] or 0, n) for x in day]
    hit = [{"on": x["on"], "at": x["at"], "q": x["q"], "yoy": x["yoy"], "d1": x["raw1"], "over1": x["d1"], "over5": x["d5"]} for x in C.reactions(con, isin)][:16]
    c = np.array([x[4] for x in day])
    top = max(w, key=lambda x: x[1])
    pace = [{"years": y, "own": rnd(yearly_pace(fine, y)), "index": rnd(yearly_pace(sf, y))} for y in SPANS]
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "name": f["name"], "seg": V.segments(con).get(isin), "on": T.day(day[-1][0]),
           "day": {"d": [x[0] for x in day], "o": col(1), "h": col(2), "l": col(3), "c": col(4), "v": [round(x[5] or 0) for x in day], "x": [ix.get(x[0]) for x in day]},
           "week": {"d": [x[0] for x in w], "c": [sig(x[1]) for x in w], "v": [round(x[2]) for x in w], "x": [None if not (z := at_or_before(sx, x[0])) else round(z[1]) for x in w]},
           "first": T.day(w[0][0]) if w else None, "yahoo": yahoo, "cut": T.day(cut) if cut else None, "pace": pace, "table": table_of(q), "market": {y: v for y, v in table_of({k: v for k, v in qs.items() if k in q})}, "habit": quarter_habit(q, qs), "falls": falls(w) if len(w) > 60 else [], "holds": holds(w, sx),
           "stage": stages(w), "cross": crosses(c, [x[0] for x in day]), "peak": {"on": T.day(top[0]), "far": round(100 * (w[-1][1] / top[1] - 1), 1)}, "results": hit,
           "read": {k: r.get(k) for k in ("stage", "tone", "say", "setups", "support", "resist", "score", "parts", "word", "strength", "figures")} if r.get("found") else None,
           "src": [["Prices since January 2019", "NSE daily files, adjusted for splits, bonuses and dividends", "filed"], ["Prices before 2019", "Yahoo Finance, bad prints removed by fixed rules; not checked against NSE" + (f". History before {T.day(cut)} is cut because a split there could not be verified" if cut else ""), "outside"] if yahoo else None,
                   ["Five years and longer", "Weekly closes with dividends added back. The Sensex line leaves dividends out, which flatters the share by one to one and a half points a year", "ours"], ["Averages, RSI, stages", "Worked out by us from those prices. RSI uses Wilder's 14-period method", "ours"]]}
    out["src"] = [x for x in out["src"] if x]
    return out


def rnd(x, n=1):
    return None if x is None else round(x, n)


def _selftest(con=None):
    con = con or sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    rows = [(f"{2000 + i // 52}-{1 + (i % 52) * 12 // 52:02d}-{1 + (i * 7) % 28:02d}", 100 * 1.002 ** i, 1) for i in range(520)]
    assert falls([("2020-01-01", 100, 0), ("2020-02-01", 60, 0), ("2020-03-01", 80, 0), ("2020-06-01", 101, 0)])[0]["fall"] == -40
    assert abs(quarters([("2019-12-31", 100, 0), ("2020-03-31", 110, 0), ("2020-06-30", 99, 0)])[2020, 2] + 10) < 1e-9 and rows
    x = _chart(con, "INE101A01026")
    assert x["found"] and x["week"]["d"][0] < "2003-01-01" and len(x["table"]) >= 20 and x["pace"][3]["own"] and len(json.dumps(x)) < 260_000, (x["week"]["d"][0], len(json.dumps(x)))
    g = [b / a for a, b in zip(x["week"]["c"], x["week"]["c"][1:])]
    assert 0.55 < min(g) and max(g) < 1.7, (min(g), max(g))                    # no split left in the long line


if __name__ == "__main__":
    _selftest()
    print("charts self-test passed")
