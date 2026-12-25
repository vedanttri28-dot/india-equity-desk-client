"""What moves transport shares: eleven outside forces, each with its level, its history, the shares it touches, and where each fact is from.

config/drivers.json is written by hand, with quotes checked on their page. Levels, headlines, events and filed figures are read fresh.
The 'last times this happened' table lists every earlier case; it is a list of what followed, not a test and not a forecast.
"""
import json, re, sqlite3
from bisect import bisect_right
from datetime import date, timedelta
from pathlib import Path

import boat as B
import charts as H
import model
import notes as N
import rivals as R
import tech as X
import today as T
import why as W

HERE = Path(__file__).resolve().parent
FILE = HERE / "config/drivers.json" if (HERE / "config/drivers.json").is_file() else HERE.parent / "config/drivers.json"
EVENT = {"oil": ["brent"], "gulf": ["geopolitics"], "rupee": ["inr_usd"], "rates": ["repo"], "magnets": ["china_export_curbs"], "rain": ["monsoon"], "taxcut": ["gst_change"]}
NAME = {**N.SERIES, "gpr": ("World tension index", None, None, "30-day average, 100 = usual"), "repo": ("RBI policy rate", None, None, "% a year")}
SOURCE = {"US10Y_YIELD": "Yahoo Finance, last close", "IN10Y_YIELD": "Reserve Bank of India; days between its figures from NSE's 10-year bond index", "BRENT_FUT": "Yahoo Finance, front-month futures", "USDINR": "Yahoo Finance; European Central Bank rate for one-day moves", "gpr": "Geopolitical Risk Index, Caldara and Iacoviello, matteoiacoviello.com", "repo": "Reserve Bank of India press releases"}
FX = ("BU.fx_revenue_share", "BU.fx_cost_share")
WIDE = 26                                                                       # weeks between two counted cases


def read():
    return json.loads(FILE.read_text(encoding="utf-8"))["drivers"]


def gpr(con):
    r = con.execute("SELECT period, value FROM macro_series WHERE series_id = 'GPR_DAILY' ORDER BY period").fetchall()
    out, q, s = [], [], 0.0
    for d, v in r:
        q.append(v); s += v
        if len(q) > 30:
            s -= q.pop(0)
        if len(q) == 30:
            out.append((d, s / 30, 0))
    return H.weekly(out)


def series(con, k):
    """Weekly closes, oldest first."""
    if k == "gpr":
        return gpr(con)
    if k == "repo":
        return [(d, v, 0) for d, v in con.execute("SELECT period, value FROM macro_series WHERE series_id = 'REPO' ORDER BY period")]
    if k in H.MARKET:
        return H.index_weeks(con, k)
    return H.weekly(con.execute("SELECT date, max(close), 0 FROM price_daily WHERE entity = ? AND close > 0 GROUP BY date ORDER BY date", (N.SERIES[k][1],)).fetchall())


def daily(con, k):
    if k in ("gpr", "repo") or not NAME[k][1]:
        return [(d, c) for d, c, _ in series(con, k)]
    return con.execute("SELECT date, max(close) FROM price_daily WHERE entity = ? AND close > 0 GROUP BY date ORDER BY date", (NAME[k][1],)).fetchall()


def gauge(con, k):
    d = daily(con, k)
    if not d:
        return None
    on, x = d[-1]
    pts = k in ("us10y", "in10y", "repo")                                                # a rate moves in points, not per cent

    ds = [q for q, _ in d]

    def ch(months):
        j = X.ago(ds, months, 200 if k == "repo" else 10) if months else bisect_right(ds, (date.fromisoformat(on) - timedelta(7)).isoformat()) - 1   # a policy rate stands until the next decision
        a = d[j][1] if j is not None and j >= 0 else None
        return None if a is None else round(x - a, 2) if pts else round(100 * (x / a - 1), 1)
    yr = [c for q, c in d if q > (date.fromisoformat(on) - timedelta(365)).isoformat()]
    return {"id": k, "name": NAME[k][0], "unit": NAME[k][3], "now": round(x, 4 if x < 2 else 2), "on": T.day(on), "pts": pts, "w1": ch(0), "m1": ch(1), "m3": ch(3), "y1": ch(12), "lo": round(min(yr), 2), "hi": round(max(yr), 2),
            "spark": [round(r[1], 3) for r in H.weekly([(q, c, 0) for q, c in d[-262:]])], "src": SOURCE.get(NAME[k][1]) or SOURCE.get(k) or "Yahoo Finance, front-month futures"}


def filed(con, ids):
    n = ",".join("?" * len(ids))
    out = {}
    for i, e, x, u, at, dq in con.execute(f"SELECT isin_or_sector, exposure_id, estimate, source_url, announced_at, data_quality FROM exposure_estimate WHERE basis = 'bottom_up' AND isin_or_sector IN ({n})", ids):
        pg = re.search(r"p(\d+):", dq or "")
        out.setdefault(i, {})[e] = [round(100 * x, 1), u, T.day(at[:10]) if at else None, pg and int(pg.group(1))]
    return out


def heads(con, g, days=45, n=14):
    since, rx = (date.today() - timedelta(days)).isoformat(), re.compile(g["words"], re.I)
    out, seen = [], set()
    for h, u, s, at in con.execute("SELECT headline, source_url, source, announced_at FROM news_item WHERE source_type != 'exchange' AND announced_at >= ? ORDER BY announced_at DESC", (since,)):
        k = re.sub(r"\W+", "", (h or "").lower())[:48]
        if h and rx.search(h) and not W.HIDE.search(h) and not W.JUNK.search(h) and k not in seen:
            seen.add(k)
            out.append({"text": W.clean(h), "url": u if (u or "").startswith("http") else None, "source": s, "at": at[:16], "when": T.day(at[:10])})
    return {"n": len(out), "rows": out[:n]}


def happened(con, gid):
    ks = EVENT.get(gid)
    if not ks:
        return []
    out = []
    for d, ty, txt, u in con.execute(f"SELECT effective_at, event_type, description, source_url FROM event WHERE driver IN ({','.join('?' * len(ks))}) ORDER BY effective_at DESC LIMIT 60", ks):
        if ty in ("driver_shock", "shock") or ty is None:
            continue
        t = txt
        if ty == "export_control":
            t = "China: " + re.sub(r"\s*\(No\.[^)]*\)", "", txt.split(": ", 1)[-1])
        elif ty == "gst_council_meeting":
            m = re.search(r"meeting (\d+)", txt)
            t = f"GST Council, meeting {m.group(1)}" if m else txt
        elif ty.startswith("rbi") or gid == "rates":
            m = re.search(r"(hold|hike|cut) (\d+) bp, repo ([\d.]+)%", txt)
            t = ("No change" if m.group(1) == "hold" else f"{'Raised' if m.group(1) == 'hike' else 'Cut'} by {int(m.group(2)) / 100:g} points") + f", rate now {float(m.group(3)):.2f}%" if m else txt
        elif gid == "rain":
            m = re.search(r"(actual|forecast) (\d{4}): ([\d.]+)%", txt)
            t = f"{'Season ended at' if m.group(1) == 'actual' else 'April forecast'} {m.group(3)}% of the long-run average" if m else txt
        elif ty == "gpr_spike":
            m = re.search(r"spike: (\d+)", txt)
            t = f"World tension index jumped to {m.group(1)}" if m else txt
        elif ty == "threshold_move":
            m = re.match(r"(\w+) (up|down) ([\d.]+)%", txt)
            t = f"{ {'BRENT_FUT': 'Brent oil', 'USDINR': 'The dollar'}.get(m.group(1), m.group(1)) } {'rose' if m.group(2) == 'up' else 'fell'} {float(m.group(3)):.1f}% in a day" + (" against the rupee" if m.group(1) == "USDINR" else "") if m else txt
        out.append({"on": T.day(d[:10]), "at": d[:10], "text": t[:1].upper() + t[1:220], "url": u if (u or "").startswith("http") and " " not in u else None})
    return out[:14]


def cases(con, k, names, back=8, keep=9):
    """Earlier stretches of eight weeks in which the price moved the same way at least three quarters as far as now, and what the named shares did next against the Sensex."""
    s = [(d, c) for d, c, _ in series(con, k)]
    if len(s) < 200 or k in ("repo", "gpr", "freight"):
        return None
    ch = lambda i: s[i][1] / s[i - back][1] - 1
    now = ch(len(s) - 1)
    lim, sg, sx = .75 * abs(now), 1 if now > 0 else -1, [(d, c) for d, c, _ in H.index_weeks(con, "sensex")]
    if abs(now) < .02:
        return {"now": round(100 * now, 1), "back": back, "rows": [], "names": [], "quiet": True}
    pick, i = [], back
    while i < len(s) - 27:
        if sg * ch(i) >= lim:
            pick.append(i); i += WIDE
        else:
            i += 1
    P = {n: [(d, c) for d, c, _ in H.share_weeks(con, n)[0]] for n in names}

    def move(r, a, z):
        x, y = H.at_or_before(r, a), H.at_or_before(r, z)
        x, y = (v[1] if isinstance(v, (tuple, list)) else v for v in (x, y))
        return None if not x or not y or r[0][0] > a else 100 * (y / x - 1)
    rows = []
    for i in pick[-keep:]:
        a, z = s[i][0], s[i + 26][0]
        m = move(sx, a, z)
        rows.append({"on": T.day(a), "ch": round(100 * ch(i), 1), "mkt": None if m is None else round(m, 1), "v": [None if m is None or (y := move(P[n], a, z)) is None else round(y - m, 1) for n in names]})
    return {"now": round(100 * now, 1), "back": back, "rows": rows[::-1], "names": [[n, N.person(n, con)] for n in names], "won": [[sum(r["v"][j] is not None and r["v"][j] > 0 for r in rows), sum(r["v"][j] is not None for r in rows)] for j in range(len(names))], "from": T.day(s[0][0]), "quiet": False}


def card(con, g):
    a, h = gauge(con, g["series"]) if g["series"] else None, heads(con, g, 30, 1)
    ev = [e for e in happened(con, g["id"])]
    return {"id": g["id"], "name": g["name"], "group": g["group"], "line": g["line"], "gauge": a, "news": h["n"], "top": h["rows"][:1], "event": ev[0] if ev else None}


def board(con, key):
    B.fresh(con)
    return B.mem(("drivers", N.mark(FILE), N.wave(con)), lambda: {"found": True, "rows": [card(con, g) for g in read()], "extra": [x for x in (gauge(con, k) for k in ("diesel", "aluminium", "gold", "us10y", "jpyinr", "freight", "natgas")) if x]})


def one(con, key, gid):
    B.fresh(con)
    g = next((x for x in read() if x["id"] == gid), None)
    return B.mem(("driver", key, gid, N.mark(FILE), N.wave(con)), lambda: _one(con, key, g)) if g else {"found": False}


def _one(con, key, g):
    v, sy, mv = R.versus(con, key), N.ids(con), model.views(con)
    o = {k: g[k] for k in ("id", "name", "group", "line", "why", "notes")} | {"found": True, "table": g.get("table"), "gauges": [x for x in (gauge(con, k) for k in ([g["series"]] if g["series"] else []) + g["more"]) if x]}
    o["chart"] = None
    if g["series"]:
        s = series(con, g["series"])
        o["chart"] = {"id": g["series"], "name": NAME[g["series"]][0], "unit": NAME[g["series"]][3], "step": g["series"] == "repo", "d": [r[0] for r in s], "c": [round(r[1], 4 if r[1] < 2 else 2) for r in s]}
    o["shares"] = []
    for s, side, say in g["shares"]:
        i = sy[s][0]
        b, m = W.because(con, i) or {}, mv.get(i)
        o["shares"].append({"symbol": s, "isin": i, "name": N.person(i, con), "side": side, "say": say, "day": b.get("day"), "month": b.get("month"), "year": b.get("year"), **{k: x for k, x in N.held(v, i).items() if k != "riv"}, "model": {"view": m["view"], "label": m["label"]} if m else None})
    ids = [r[3] for r in v["rows"] if r[3].startswith("INE")]
    f, p = filed(con, ids), v["months"][-1]
    if g.get("show") == "fx":
        o["filed"] = {"kind": "fx", "cols": ["Earned abroad", "Spent abroad", "Net"], "rows": sorted(([(B.facts(con).get(i) or {}).get("symbol"), i, N.person(i, con), x[FX[0]][0], x[FX[1]][0], round(x[FX[0]][0] - x[FX[1]][0], 1), x[FX[0]][1], x[FX[0]][3], x[FX[0]][2]] for i, x in f.items() if FX[0] in x and FX[1] in x), key=lambda r: -r[5]),
                       "say": "Share of the parent company's own sales, year to March 2026. Printed in each annual report; the division is ours.", "slide": [-10, 10, 5]}
    elif g.get("show"):
        o["filed"] = {"kind": "cost", "cols": [g["fig"]], "rows": sorted(([(B.facts(con).get(i) or {}).get("symbol"), i, N.person(i, con), x[g["show"]][0], None, None, x[g["show"]][1], x[g["show"]][3], x[g["show"]][2]] for i, x in f.items() if g["show"] in x), key=lambda r: -r[3]),
                       "say": "Cost of materials as a share of sales, year to March 2026, group accounts. Goods bought for resale are left out. Printed in each annual report; the division is ours.", "slide": [-10, 10, -5]}
        if g["id"] == "oil":
            x = f.get(sy["INDIGO"][0], {}).get("BU.fuel_cost_share")
            o["fuel"] = {"name": "IndiGo", "share": x[0], "url": x[1], "page": x[3], "on": x[2]} if x else None
    o["cases"] = cases(con, g["series"], [sy[s][0] for s in g["ask"]]) if g["series"] else None
    o["events"], o["news"] = happened(con, g["id"]), heads(con, g)
    o["proof"] = [{"name": N.person(sy[q["sym"]][0], con), "symbol": q["sym"], "isin": sy[q["sym"]][0], "who": q["who"], "doc": f"Results call, {q['period']}", "page": q["page"], "on": T.day(q["on"]), "quote": q["quote"], "url": q["url"]} for q in g["proof"]]
    ttl = {n["id"]: [n["id"], n["kind"], n["title"]] for n in N.read()}
    o["notes"] = [ttl[n] for n in g["notes"]]
    return o


def check():
    if not N.LIB.is_file():
        return None
    l, n = sqlite3.connect(f"file:{N.LIB.as_posix()}?mode=ro", uri=True), 0
    for g in read():
        for p in g["proof"]:
            t = l.execute("SELECT text FROM page WHERE doc_id = ? AND page_no = ?", (p["doc"], p["page"])).fetchone()
            assert t and N.norm(p["quote"]) in N.norm(t[0]), (g["id"], p["quote"])
            n += 1
    l.close()
    return n


def _selftest(con=None):
    own = con is None
    con = con or sqlite3.connect(f"file:{(HERE.parent / 'data/research.db').as_posix()}?mode=ro", uri=True)
    n, k = check(), "s-uti-utitransportationandlogistics"
    assert len(board(con, k)["rows"]) == len(read()) >= 10
    for g in read():
        o = one(con, k, g["id"])
        assert o["shares"] and o["proof"] and o["why"] and not re.search(r"\bhedg|House Q", json.dumps(o), re.I), g["id"]
    assert not one(con, k, "nothing")["found"]
    if own:
        con.close()
    return n


if __name__ == "__main__":
    print("drivers ok", _selftest())
