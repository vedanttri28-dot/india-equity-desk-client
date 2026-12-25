"""The chart, read out loud: trend, strength against the market, momentum, volume and risk for one share, in plain words.

Prices: NSE's daily files (open, high, low, volume) on our split-adjusted scale (scripts/ohlc.py). Everything is computed from closes already printed.
A description of what the price has done, never a forecast. It cannot lift a share past a compliance, governance or liquidity flag.
"""
import math
import re
import statistics as st
import sys
from bisect import bisect_right
from calendar import monthrange
from datetime import date
from pathlib import Path

import numpy as np

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import desk as D                                                               # noqa: E402
import explore as E                                                            # noqa: E402
import today as T                                                              # noqa: E402
import ohlc                                                                    # noqa: E402

PARTS = {"trend": ("Trend", 30), "strength": ("Against the market", 25), "momentum": ("Momentum", 15), "volume": ("Volume", 15), "risk": ("Room and risk", 15)}      # judgement, never fitted to returns
SPAN = {21: "1 month", 63: "3 months", 126: "6 months", 252: "1 year"}        # each is counted from the same date that many months earlier, see ago()


def sma(x, n):
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def ema(x, n):
    out, k = np.empty(len(x)), 2 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = x[i] * k + out[i - 1] * (1 - k)
    return out


def wilder(x, n):
    """Wilder's smoothing, the standard one for RSI and ATR. First value is the plain mean of the first n."""
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    out[n - 1] = x[:n].mean()
    for i in range(n, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def rsi(c, n=14):
    d = np.diff(c)
    up, dn = wilder(np.clip(d, 0, None), n), wilder(np.clip(-d, 0, None), n)
    r = np.full(len(c), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = np.where(dn == 0, np.where(up == 0, 50, 100), 100 - 100 / (1 + up / dn))
    r[1:][np.isnan(up)] = np.nan
    return r


def atr(h, l, c, n=14):
    p = np.concatenate([[c[0]], c[:-1]])
    return wilder(np.maximum(h - l, np.maximum(abs(h - p), abs(l - p))), n)


def pivots(h, l, k=5):
    """Turning points: a high (low) that no session within k days on either side beats."""
    hi = [i for i in range(k, len(h) - k) if h[i] == max(h[i - k:i + k + 1])]
    lo = [i for i in range(k, len(l) - k) if l[i] == min(l[i - k:i + k + 1])]
    return hi, lo


def levels(h, l, c, a, days=250):
    """Prices the share turned at more than once in the last year, grouped when closer than one normal day's range. (price, times, last session)."""
    s = max(0, len(c) - days)
    hi, lo = pivots(h[s:], l[s:])
    pt = sorted([(h[s + i], s + i) for i in hi] + [(l[s + i], s + i) for i in lo])
    out, grp = [], []
    for p, i in pt:
        if grp and p - grp[0][0] > max(a, .015 * c[-1]):
            out.append(grp); grp = []
        grp.append((p, i))
    if grp:
        out.append(grp)
    return [(st.mean(p for p, _ in g), len(g), max(i for _, i in g)) for g in out if len(g) >= 2]


def ago(d, months, slack=10):
    """Place of the last session on or before the same date some months earlier. The one rule for '1 month', '3 months' and '1 year' on every page; None when the history is too short."""
    e = date.fromisoformat(d[-1])
    y, m = divmod(e.year * 12 + e.month - 1 - months, 12)
    day = next(date(y, m + 1, k) for k in range(e.day, 0, -1) if k <= monthrange(y, m + 1)[1])
    j = bisect_right(d, day.isoformat()) - 1
    return j if j >= 0 and (day - date.fromisoformat(d[j])).days <= slack else None


def ret(x, j):
    return float(x[-1] / x[j] - 1) if j is not None and x[j] > 0 and x[-1] > 0 else None


def index_line(con, name, days):
    s = B.mem(("ixd", name), lambda: dict(con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND date >= '2018-12-01'", (name,))))
    out, last = [], None
    for d in days:
        last = s.get(d, last)
        out.append(last or np.nan)
    return np.array(out, dtype=float)


def read(con, isin):
    """The raw reading: arrays and figures, no words. None when the history is under 60 sessions."""
    rows = ohlc.read(con, isin, "2022-06-01")
    if len(rows) < 60:
        return None
    d = [r[0] for r in rows]
    c = np.array([r[4] for r in rows], float)
    o, h, l = (np.array([r[k] if r[k] is not None else r[4] for r in rows], float) for k in (1, 2, 3))
    v = np.array([r[5] or 0 for r in rows], float)
    n = len(c)
    A = atr(h, l, c)
    m = {k: sma(c, k) for k in (20, 50, 100, 200)}
    R = rsi(c)
    mac = ema(c, 12) - ema(c, 26)
    sig = ema(mac, 9)
    x500 = index_line(con, "Nifty 500", d)
    f = B.facts(con).get(isin, {})
    rule = B.mem("rule_sector", lambda: dict(con.execute("SELECT isin, group_concat(rule_sector) FROM sector_member GROUP BY isin")))
    sx = next((E.SECTOR_INDEX[s] for s in (rule.get(isin) or "").split(",") if s in E.SECTOR_INDEX), None)
    xs = index_line(con, sx, d) if sx else None
    lr = np.diff(np.log(c))
    yr = c[-252:]
    peak = np.maximum.accumulate(yr)
    fall = yr / peak - 1
    back = h[-252:].max(), l[-252:].min()
    g = o[1:] / c[:-1] - 1
    obv = np.cumsum(np.sign(np.concatenate([[0], np.diff(c)])) * v)
    vb = {k: float(v[-k:].mean()) for k in (5, 20, 50)}
    ups = sum(v[-50:][i] for i in range(min(50, n)) if n - 50 + i > 0 and c[n - min(50, n) + i] > c[n - min(50, n) + i - 1])
    lv = levels(h, l, c, A[-1])
    out = {"d": d, "o": o, "h": h, "l": l, "c": c, "v": v, "m": m, "rsi": R, "macd": mac, "sig": sig, "obv": obv, "x500": x500, "xs": xs, "sx": sx, "atr": float(A[-1]), "n": n, "f": f,
           "rs": {k: (ret(c, j), ret(x500, j), ret(xs, j) if xs is not None else None) for k in SPAN for j in [ago(d, k // 21)]}, "high": float(back[0]), "low": float(back[1]), "fall": float(fall[-1]), "worst": float(fall.min()),
           "vol": {k: float(lr[-k:].std(ddof=1) * 252 ** .5) for k in (20, 60, 250) if len(lr) >= k}, "gaps": int((abs(g[-250:]) > .03).sum()), "vb": vb, "ups": float(ups / v[-50:].sum()) if v[-50:].sum() else None, "levels": lv, "full": sum(r[1] is not None for r in rows) / len(rows)}
    return out


def slope(x, n=20):
    return float(x[-1] / x[-1 - n] - 1) if len(x) > n and x[-1 - n] == x[-1 - n] and x[-1] == x[-1] else None


def stage(r):
    """One of four well-known stages, from the 200-day average (150 when the share is young) and its slope."""
    c, m = r["c"][-1], r["m"]
    lg = m[200] if m[200][-1] == m[200][-1] else m[100]
    s = slope(lg)
    if s is None:
        return "young", "Too young to call", "Fewer than 200 sessions of prices, so the long trend cannot be read yet."
    mid = m[50][-1]
    if c > lg[-1] and s > .003 and mid > lg[-1]:
        return "up", "Uptrend", "The price is above a rising long average. Trend followers are comfortable here."
    if c < lg[-1] and s < -.003 and mid < lg[-1]:
        return "down", "Downtrend", "The price is below a falling long average. Trend followers stay away until that changes."
    if c > lg[-1]:
        return "base", "Trying to turn up", "The price is back above its long average, but the average itself is not rising yet."
    return "top", "Losing its trend", "The price has slipped under its long average while the average has not turned down yet."


def score(r):
    """0 to 100 from five visible parts. A tidy way to say how the chart looks; the weights are our judgement."""
    c, m, p = r["c"][-1], r["m"], {}
    ok = lambda x: x == x and x is not None
    # trend: above the 50 and 200 day averages, both rising
    t = [c > m[50][-1] if ok(m[50][-1]) else None, c > m[200][-1] if ok(m[200][-1]) else None, m[50][-1] > m[200][-1] if ok(m[200][-1]) else None, (slope(m[50]) or 0) > 0 if ok(m[50][-1]) else None, (slope(m[200]) or 0) > 0 if slope(m[200]) is not None else None]
    t = [x for x in t if x is not None]
    p["trend"] = sum(t) / len(t) if t else .5
    # strength: ahead of the Nifty 500 over 1, 3, 6, 12 months; the longer spans count more
    w = {21: 1, 63: 2, 126: 2, 252: 2}
    s = [(w[k], 1 / (1 + math.exp(-12 * (a - b) / (k / 63) ** .5))) for k, (a, b, _) in r["rs"].items() if a is not None and b is not None]
    p["strength"] = sum(a * b for a, b in s) / sum(a for a, _ in s) if s else .5
    q = r["rsi"][-1]
    p["momentum"] = .5 * min(1, max(0, (q - 30) / 40)) + .5 * (r["macd"][-1] > r["sig"][-1])
    p["volume"] = min(1, max(0, ((r["ups"] or .5) - .35) / .3)) * .7 + .3 * (r["obv"][-1] > sma(r["obv"], 50)[-1] if r["n"] >= 50 else .5)
    st200 = c / m[50][-1] - 1 if ok(m[50][-1]) else 0
    far = abs(st200) / max(.01, 3 * r["atr"] / c)
    p["risk"] = max(0, 1 - .5 * min(1, far) - .5 * min(1, max(0, (r["vol"].get(60, .3) - .2) / .4)))
    part = [{"name": PARTS[k][0], "value": round(100 * p[k]), "weight": PARTS[k][1]} for k in PARTS]
    return round(sum(x["value"] * x["weight"] for x in part) / 100), part


def setup(r):
    """The patterns a chart reader would name today, each with the plain rule that found it."""
    c, h, l, v, m, out = r["c"], r["h"], r["l"], r["v"], r["m"], []
    n = r["n"]
    u = float(np.median(v[-61:-1]))                                             # the usual volume, as everywhere: the middle of the 60 sessions before
    busy = v[-1] / u if u else 1
    much = f"{busy:.0f}" if busy >= 3 else f"{busy:.1f}"
    hi55 = h[-56:-1].max() if n > 56 else None
    add = lambda name, tone, text, lab=None: out.append({"name": name, "tone": tone, "text": text, "lab": lab})      # lab: the same rule in the chart lab, where every past case is counted
    if hi55 and c[-1] > hi55:
        add("It closed at its highest price in eleven weeks", "good", f"The last close beat the previous high of {hi55:,.0f}, set in the 55 sessions before" + (f", and {much} times the usual number of shares changed hands." if busy >= 1.5 else ". No more shares than usual changed hands, so few buyers have yet backed the new price."), "high")
    if n > 56 and c[-1] < l[-56:-1].min():
        add("It closed at its lowest price in eleven weeks", "bad", f"The last close is under {l[-56:-1].min():,.0f}, the lowest price of the 55 sessions before. Everyone who bought in that time and kept the share is now losing money on it.", "low")
    if n > 200 and c[-1] > m[200][-1] and m[50][-1] > m[200][-1] and abs(c[-1] / m[50][-1] - 1) < .02 and c[-1] < h[-20:].max() * .97:
        add("It has come back to its 50-day average after a rise", "good", f"The price is within 2% of the average of the last 50 sessions ({m[50][-1]:,.0f}) while both averages still point up. A close well under that line would say the rise is over.")
    w = [(np.std(c[i - 19:i + 1]) / np.mean(c[i - 19:i + 1])) for i in range(max(20, n - 126), n)]
    if len(w) > 60 and w[-1] <= sorted(w)[len(w) // 10]:
        add("Its price has hardly moved for a month", "mid", f"Over the last 20 sessions the closes stayed within {100 * (c[-20:].max() / c[-20:].min() - 1):.1f}% of each other, among the narrowest spells of the last six months. Buyers and sellers agree on the price for now; it says nothing about which way it goes next.", "quiet")
    if n > 221:
        x = m[50] - m[200]
        k = next((i for i in range(1, 21) if (x[-i] > 0) != (x[-i - 1] > 0)), None)
        if k:
            add(f"Its 50-day average has crossed {'above' if x[-1] > 0 else 'below'} its 200-day average", "good" if x[-1] > 0 else "bad", f"It happened {k} session{'s' if k > 1 else ''} ago: the average price of the last ten weeks is now {'higher' if x[-1] > 0 else 'lower'} than that of the last ten months. The averages follow the price, so most of the move is already behind it.", "gold" if x[-1] > 0 else "dead")
    q = r["rsi"][-1]
    if q >= 72:
        add("It has risen on most days of the last three weeks", "hot", f"Its RSI, which compares the size of rises with the size of falls over 14 sessions, is {q:.0f} out of 100. The share is up {100 * (c[-1] / c[-15] - 1):+.0f}% in that time.", "rsi75")
    if q <= 28:
        add("It has fallen on most days of the last three weeks", "mid", f"Its RSI, which compares the size of rises with the size of falls over 14 sessions, is {q:.0f} out of 100. The share has moved {100 * (c[-1] / c[-15] - 1):+.0f}% in that time.", "rsi25")
    dv = r["rsi"]
    if n > 80:
        a, b = int(np.argmax(c[-60:-15])) + n - 60, n - 1 - int(np.argmax(c[-10:][::-1]))
        if c[b] > c[a] * 1.01 and dv[b] < dv[a] - 5 and dv[a] > 60:
            add("Its newest high came with smaller rises than the one before", "hot", f"The price reached {c[b]:,.0f}, above the earlier peak of {c[a]:,.0f}, but the RSI only reached {dv[b]:.0f} against {dv[a]:.0f} then: each step up has been getting smaller.")
    if busy >= 3:
        add(f"{much} times the usual number of shares changed hands", "mid", f"On {T.day(r['d'][-1])}, {v[-1] / 1e5:,.1f} lakh shares traded; on a usual day of the last 60 it is {u / 1e5:,.1f} lakh. Somebody large bought or sold. The price moved {100 * (c[-1] / c[-2] - 1):+.1f}% that day.", "vol3")
    return out


def tidy(p):
    return f"₹{p:,.0f}" if p >= 200 else f"₹{p:,.1f}"


def called(isin, con):
    """The name people use, the same on every page: 'Tata Motors trucks' and 'Tata Motors cars' are two companies. Imported late because notes.py reads this module's neighbours."""
    import notes
    return notes.person(isin, con)


def tech(con, isin):
    B.fresh(con)
    r = B.mem(("tech", isin), lambda: read(con, isin))
    f = B.facts(con).get(isin)
    if not r or not f:
        return {"found": False, "error": "There are fewer than 60 daily prices for this share, too few to read a chart."}
    c, m, a = float(r["c"][-1]), r["m"], r["atr"]
    k, title, why = stage(r)
    sc, part = score(r)
    sup = sorted(((p, n, i) for p, n, i in r["levels"] if p < c - .3 * a), reverse=True)[:3]
    res = sorted((p, n, i) for p, n, i in r["levels"] if p > c + .3 * a)[:3]
    lv = lambda L: [{"price": round(float(p), 1), "times": n, "far": round(float(100 * (p / c - 1)), 1), "last": T.day(r["d"][i])} for p, n, i in L]
    # the line under which the reading is wrong: one normal day below the nearest support, the 50-day average or the last swing low
    base = [p for p, _, _ in sup[:1]] + ([float(m[50][-1])] if m[50][-1] == m[50][-1] and m[50][-1] < c else [])
    line = max(base) - a if base else c - 3 * a
    if c - line < 1.5 * a:
        line = c - 2 * a
    up = res[0][0] if res else (r["high"] if r["high"] > c * 1.01 else None)
    rel = lambda n: None if r["rs"][n][0] is None or r["rs"][n][1] is None else 100 * (r["rs"][n][0] - r["rs"][n][1])
    say = []
    r6 = rel(126) if rel(126) is not None else rel(63)
    pt = lambda x: f"{abs(x):.0f} point" + ("" if round(abs(x)) == 1 else "s")
    say.append(why)
    if r6 is not None:
        say.append(f"Over {'six' if rel(126) is not None else 'three'} months it is {pt(r6)} {'ahead of' if r6 > 0 else 'behind'} the Nifty 500" + ("." if rel(21) is None else ", and over the last month level with it." if abs(rel(21)) < .5 else f", and over the last month {pt(rel(21))} {'ahead' if rel(21) > 0 else 'behind'}."))
    q = r["rsi"][-1]
    say.append("Momentum is strong." if q > 60 else "Momentum is weak." if q < 40 else "Momentum is in the middle: neither side is in charge.")
    if r["ups"]:
        say.append(f"In the last 50 sessions {100 * r['ups']:.0f}% of the volume came on up days" + (", a sign of buying." if r["ups"] > .56 else ", a sign of selling." if r["ups"] < .44 else ", which is balanced."))
    say.append(f"Its daily range, opening jumps included, averaged {100 * a / c:.1f}% over the last 14 sessions." + (f" It is {abs(100 * r['fall']):.0f}% below its high of the last year." if r["fall"] < -.02 else " It is at or near its high of the last year."))
    # what a chart reader would do with a decision already taken on fundamentals
    stretch = (c / m[50][-1] - 1) / (a / c) if m[50][-1] == m[50][-1] else 0
    timing = (("Wait", "The trend is down. If the fundamental case is strong, a chart reader would still wait for the price to get back above its 200-day average, or buy a first small part only.") if k == "down" else
              ("In parts", "The trend is up but the price is stretched, " + f"{stretch:.0f} normal days above its 50-day average. A chart reader would buy in parts and leave room for a dip.") if k == "up" and stretch > 4 else
              ("No objection", "The trend is up and the price is not stretched. The chart gives no reason to delay a decision already made on fundamentals.") if k == "up" else
              ("In parts", "The trend is unclear. A chart reader would start small and add only once the long average turns up.") if k in ("base", "young") else
              ("Wait", "The trend is weakening. A chart reader would let it settle first."))
    sell = (("Take your time", "The trend is up, so the chart gives no reason to hurry a sale.") if k == "up" and stretch <= 4 else ("Into strength", "The price is stretched. A chart reader who wants out would sell into this strength.") if k == "up" else
            ("No reason to wait", "The trend is down. The chart gives no reason to wait for a better price.") if k == "down" else ("In parts", "The trend is unclear. Selling in parts avoids having to pick the day."))
    s = slice(-520, None)
    J = lambda x, dp=2: [None if y != y else round(float(y), dp) for y in x[s]]
    rs_line = r["c"] / r["x500"]
    v20 = r["vb"][20]
    figures = [("Price", tidy(c), f"Close on {T.day(r['d'][-1])}")] + [(f"{n}-day average", tidy(float(m[n][-1])) if m[n][-1] == m[n][-1] else "Not enough prices", f"Price is {100 * (c / m[n][-1] - 1):+.1f}% from it, average {'rising' if (slope(m[n]) or 0) > 0 else 'falling'}" if m[n][-1] == m[n][-1] else "") for n in (20, 50, 100, 200)] + [
        ("High of the year", tidy(r["high"]), f"{100 * (c / r['high'] - 1):.1f}% from here"), ("Low of the year", tidy(r["low"]), f"{100 * (c / r['low'] - 1):+.1f}% above it"),
        ("RSI, 14 days", f"{q:.0f}", "Over 70 is hot, under 30 is cold"), ("MACD", "Above its signal" if r["macd"][-1] > r["sig"][-1] else "Below its signal", f"{100 * (r['macd'][-1] - r['sig'][-1]) / c:+.2f}% of the price"),
        ("20-day change", f"{100 * ret(r['c'], -21):+.1f}%", "Rate of change"), ("Normal daily range", f"{100 * a / c:.1f}%", f"Average true range, 14 days: {tidy(a)}"),
        ("Volatility a year", f"{100 * r['vol'].get(60, r['vol'].get(20, 0)):.0f}%", "From the last 60 sessions"), ("Largest fall in a year", f"{100 * r['worst']:.0f}%", "Peak to low, closing prices"), ("Opening jumps over 3%", str(r["gaps"]), "In the last 250 sessions"),
        ("Volume, last 5 days", f"{r['vb'][5] / v20:.1f} times" if v20 else "Not known", "Against its 20-day average"), ("Volume, 20 days", f"{v20 / r['vb'][50]:.1f} times" if r["vb"][50] else "Not known", "Against its 50-day average"),
        ("Delivery a day", f"₹{f['delivery']:,.0f} crore" if f.get("delivery") else "Not known", "Shares really changing hands, average"), ("Money flow (OBV)", "Rising" if r["obv"][-1] > r["obv"][-21] else "Falling", "Volume added on up days, taken off on down days, over 20 sessions")]
    line, up, c = float(line), up and float(up), float(c)
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "name": called(isin, con) or f["name"], "sector": f["sector"], "on": T.day(r["d"][-1]), "price": round(c, 2), "score": sc, "parts": part, "stage": title, "tone": {"up": "good", "down": "bad"}.get(k, "mid"),
           "word": "Strong chart" if sc >= 70 else "Good chart" if sc >= 55 else "Mixed chart" if sc >= 40 else "Weak chart", "say": say, "setups": setup(r), "buy": {"word": timing[0], "text": timing[1]}, "sell": {"word": sell[0], "text": sell[1]},
           "wrong": {"price": round(line, 1), "far": round(100 * (line / c - 1), 1)}, "target": {"price": round(up, 1), "far": round(100 * (up / c - 1), 1)} if up else None, "ratio": round((up - c) / (c - line), 1) if up and c > line else None,
           "support": lv(sup), "resist": lv(res), "figures": [{"name": x, "value": y, "text": z} for x, y, z in figures],
           "strength": [{"name": SPAN[n], "own": T_(x), "index": T_(y), "sector": T_(z), "gap": round(100 * (x - y), 1) if x is not None and y is not None else None} for n, (x, y, z) in r["rs"].items()], "sectorindex": r["sx"],
           "chart": {"d": r["d"][s], "o": J(r["o"]), "h": J(r["h"]), "l": J(r["l"]), "c": J(r["c"]), "v": [round(x) for x in r["v"][s]], "m20": J(m[20]), "m50": J(m[50]), "m200": J(m[200]), "rsi": J(r["rsi"], 1), "macd": J(r["macd"]), "sig": J(r["sig"]), "rs": J(100 * rs_line / rs_line[s][0], 1)},
           "notes": ["This describes prices up to the last close. It is not a forecast, and it never outranks a compliance, governance or liquidity flag.", "The score adds five parts with weights we chose: trend 30, strength against the market 25, momentum 15, volume 15, room and risk 15.",
                     "Prices are NSE's daily files, put on one scale for splits and bonuses. Dividends are not added back."]}
    T.assert_plain(out, skip=B.SKIP + ("chart", "d", "sectorindex"))
    return out


def T_(x):
    return None if x is None or x != x else round(100 * x, 1)


def _selftest():
    x = np.arange(1, 60, dtype=float)
    assert sma(x, 5)[-1] == 57 and np.isnan(sma(x, 5)[3]) and abs(rsi(x)[-1] - 100) < 1e-9
    c = np.array([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03])
    assert abs(rsi(c)[14] - 70.5) < .2, rsi(c)[14]                          # the worked example in Wilder's method: 70.53 on the 15th close
    h, l = c + .5, c - .5
    assert .9 < atr(h, l, c)[-1] < 1.3
    k = np.array([10, 11, 12, 13, 14, 15, 14, 13, 12, 11, 10, 9, 10, 11, 12, 13, 14, 15.05, 14, 13, 12, 11, 10], float)
    hi, lo = pivots(k, k)
    assert hi == [5, 17] and lo == [11]
    print("tech selftest ok")


if __name__ == "__main__":
    _selftest()
