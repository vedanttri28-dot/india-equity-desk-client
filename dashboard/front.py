"""The new front of the desk: what each page asks for, put together from the engines.

Every answer carries `src`: [what, where from, link or None, "filed" | "outside" | "ours"]. filed = printed by a company, fund house,
exchange or regulator; outside = somebody else's estimate or record; ours = worked out here. Read only. No call to trade is made here.
"""
import json, re, sqlite3
import statistics as st
from datetime import date, datetime, timedelta
from pathlib import Path

import boat as B
import brokers
import charts as H
import company as C
import drivers as D
import ideas as F
import investors as I
import markets as M
import model
import notes as N
import rivals as R
import tech
import today as T
import why as W

HERE = Path(__file__).resolve().parent
NAMES = {"f_today", "f_ideas", "f_note", "f_rivals", "f_drivers", "f_driver", "f_chart", "f_share", "f_styles", "f_best", "f_sources", "f_news", "f_names", "f_market", "f_scan"}
CODE = ("front.py", "notes.py", "ideas.py", "drivers.py", "investors.py", "charts.py", "why.py", "rivals.py")
LEAD = ["costs-turned", "ev-capacity", "indigo-fuel", "maruti-fire", "quick-commerce", "tyres", "tractors", "tankers", "ports-shift", "trucks", "magnets", "rules-slip"]


def last_day(con):
    return con.execute("SELECT max(date) FROM price_daily WHERE kind = 'stock'").fetchone()[0]


def level(con, name):
    r = con.execute("SELECT date, close FROM index_daily WHERE lower(index_name) = lower(?) ORDER BY date DESC LIMIT 2", (R.P.LEVEL.get(name, name),)).fetchall()
    return {"name": name, "now": r[0][1], "day": round(100 * (r[0][1] / r[1][1] - 1), 2), "on": T.day(r[0][0])} if len(r) == 2 else None


def universe(con, key):
    """isin -> [name, segment, benchmark weight, own weight, held by a rival] for every share the category could own."""
    v = R.versus(con, key)
    p, me, out = v["months"][-1], v["funds"][0]["key"], {}
    for n, r in enumerate(v["rows"]):
        if not r[3].startswith("INE"):
            continue
        b, w = v["b"].get(p, {}).get(n, 0), v["w"][me].get(p, {}).get(n, 0)
        riv = sum(v["w"][f["key"]].get(p, {}).get(n, 0) > .02 for f in v["funds"][1:] if f["files"])
        if b or w or riv:
            out[r[3]] = [N.person(r[3], con) or r[1], r[2], round(b, 2), round(w, 2), riv, r[0]]
    return out


def market(con, key):
    """Every share of the category with its day, week, month and year, for the heat view and the search."""
    U, rows = universe(con, key), []
    for i, u in U.items():
        b = W.because(con, i)
        if b:
            rows.append([i, u[5], u[0], u[1], u[2], u[3], b["day"], b["week"], b["month"], b["year"], b["vol"], b["say"], b["sure"], (b["why"][:1] or [None])[0], b["newhi"], b["newlo"], b["odd"], b["on"], b["big"]])
    return rows


def today(con, key):
    B.fresh(con)
    return B.mem(("front", key, N.mark(N.FILE), N.wave(con)), lambda: _today(con, key))


def _today(con, key):
    v, nt, fd = R.versus(con, key), {n["id"]: n for n in N.all(con, key)}, F.finds(con, key)
    rows, on = market(con, key), last_day(con)
    dd = W.day_all(con)
    seg = {s: list(W.seg_day(con, s, dd["prev"], dd["on"]).values()) for s in {r[3] for r in rows}}                  # the same group figure as in every sentence on the page
    seg = sorted(([s, round(st.median(x), 2), len(x)] for s, x in seg.items() if len(x) >= 4), key=lambda x: -x[1])
    p = v["months"][-1]
    mv = []
    for f in v["funds"][1:]:
        m = v["mv"].get(f["key"], {}).get(p)
        for i, x in ((m or {}).get("m") or {}).items():
            if x[3] is not None and abs(x[3]) >= 25 and v["rows"][i][3].startswith("INE"):
                mv.append([f["name"], v["rows"][i][3], N.person(v["rows"][i][3], con) or v["rows"][i][1], x[0], x[1], x[2], x[3], round(v["w"][f["key"]][p].get(i, 0), 2), round(v["w"][v["funds"][0]["key"]].get(p, {}).get(i, 0), 2)])
    mv.sort(key=lambda x: -abs(x[6]))
    U = universe(con, key)
    n = ",".join("?" * len(U))
    cal = [[T.day(d), d, i, N.person(i, con), k, re.sub(r"\s+", " ", t)[:150]] for d, i, k, t in con.execute(f"SELECT event_date, isin, kind, description FROM catalyst_calendar WHERE isin IN ({n}) AND event_date >= ? ORDER BY event_date LIMIT 14", (*U, on))]
    lead = [nt[i] for i in LEAD if i in nt]
    seen, picks = set(), []
    for x in fd["rows"]:                                                       # one find a share and a mix of kinds, so the page is not ten of a kind
        if x["isin"] in seen or sum(y["kind"] == x["kind"] for y in picks) >= 2:
            continue
        seen.add(x["isin"]); picks.append(x)
        if len(picks) == 8:
            break
    dr = D.board(con, key)["rows"]
    ix = [x for x in (level(con, v["bench"]["name"]), level(con, "Nifty 500"), level(con, "Nifty Auto")) if x]
    return {"found": True, "on": T.day(on), "at": on, "weekday": date.fromisoformat(on).strftime("%A"), "fund": v["funds"][0]["full"], "bench": v["bench"]["name"], "month": T.day(p + "-28")[3:], "levels": ix, "stories": [{k: n[k] for k in ("id", "kind", "title", "gist", "move", "shares", "drivers", "hook")} | {"quotes": len(n["proof"]), "first": n["proof"][0]} for n in lead],
            "rows": rows, "hi": [[r[0], r[2], r[8], r[9]] for r in rows if r[14]], "lo": [[r[0], r[2], r[8], r[9]] for r in rows if r[15]], "segs": seg, "finds": picks, "nfinds": len(fd["rows"]), "rivals": mv[:9], "drivers": dr, "calendar": cal, "nshares": len(rows),
            "src": [["Prices, volumes and index levels", f"NSE closing prices, {T.day(on)}", "https://www.nseindia.com/all-reports", "filed"], ["Reasons for a move", "Company filings to the NSE; Economic Times and Mint headlines", None, "filed"], ["Rival moves", f"Each fund house's own portfolio file, {T.day(p + '-28')[3:]}", None, "filed"], ["Stories", "Written by us from company calls and filings. Every quote is linked to its page", None, "ours"]]}


def ideas(con, key):
    f = F.finds(con, key)
    return {"found": True, "notes": N.all(con, key), "finds": f["rows"], "counts": f["counts"], "rules": f["rules"], "end": f["end"], "month": f["month"], "n": f["n"], "record": model.record(con), "age": model.age(con)}


def note(con, key, nid):
    n = next((x for x in N.all(con, key) if x["id"] == nid), None)
    return {"found": True, **n, "next": [[x["id"], x["title"]] for x in N.all(con, key) if x["id"] != nid][:4], "links": [[g["id"], g["name"]] for g in D.read() if nid in g["notes"]]} if n else {"found": False}


def said(con, i, sym):
    """Every quote this desk holds from the company or about it."""
    out = []
    for n in N.read():
        for p in n["proof"]:
            if p["sym"] == sym:
                out.append({"quote": p["quote"], "who": p.get("who") or p.get("filing"), "doc": f"Results call, {p['period']}" if "page" in p else "Filing to the NSE", "page": p.get("page"), "on": T.day(p["on"]), "at": p["on"], "url": p["url"], "note": [n["id"], n["title"]]})
    for g in D.read():
        for p in g["proof"]:
            if p["sym"] == sym and not any(x["quote"] == p["quote"] for x in out):
                out.append({"quote": p["quote"], "who": p["who"], "doc": f"Results call, {p['period']}", "page": p["page"], "on": T.day(p["on"]), "at": p["on"], "url": p["url"], "driver": [g["id"], g["name"]]})
    return sorted(out, key=lambda x: x["at"], reverse=True)[:8]


def funds_by_month(con, key, i):
    v = R.versus(con, key)
    n = next((j for j, r in enumerate(v["rows"]) if r[3] == i), None)
    ms = v["months"]
    if n is None:
        return None
    return {"months": ms, "b": [v["b"].get(p, {}).get(n, 0) for p in ms], "r": [v["r"][p].get(n) for p in ms], "m": [v["bench"]["month"].get(p) for p in ms],
            "funds": [{"name": f["name"], "me": f["me"], "w": [None if p not in v["w"][f["key"]] else v["w"][f["key"]][p].get(n, 0) for p in ms], "x": [(v["mv"][f["key"]].get(p) or {}).get("m", {}).get(n) for p in ms], "carried": sorted(f["carried"])} for f in v["funds"] if f["files"]],
            "src": [["Weights and share counts", "Each fund house's own monthly portfolio file", None, "filed"], ["Benchmark weight", "Worked out by us from NSE's members, prices and free float", None, "ours"]]}


def share(con, key, i):
    B.fresh(con)
    if not re.fullmatch(r"IN[A-Z0-9]{10}", i or ""):
        return {"found": False}
    return B.mem(("fshare", key, i, N.mark(N.FILE), N.wave(con)), lambda: _share(con, key, i))


def safe(fn, *a):
    try:
        x = fn(*a)
        return x if x and (not isinstance(x, dict) or x.get("found", True)) else None
    except Exception as e:                                                    # one missing panel must not take the page down; the page says the panel is empty
        print("front:", fn.__module__, fn.__name__, a[1:], repr(e))
        return None


def _share(con, key, i):
    f = B.facts(con).get(i) or {}
    b = W.because(con, i)
    if not f and not b:
        return {"found": False}
    sym, nm = f.get("symbol"), N.person(i, con) or (b or {}).get("name")
    u = C.universe(con).get(i) or {}
    st, v = I.styles(con, key), R.versus(con, key)
    row = next((r for r in st["rows"] if r["isin"] == i), None)
    bst = next((r for r in I.best(con, key)["rows"] if r["isin"] == i), None)
    g = safe(model.point, con, i)
    m = model.views(con).get(i)
    ns = [n for n in N.all(con, key) if any(s["isin"] == i for s in n["shares"])]
    dr = [{"id": x["id"], "name": x["name"], "side": s[1], "say": s[2]} for x in D.read() for s in x["shares"] if s[0] == sym]
    br = safe(brokers.brokers, con, i)
    fs = [x for x in F.finds(con, key)["rows"] if x["isin"] == i]
    fi = D.filed(con, [i]).get(i) or {}
    lab = {"BU.raw_material_share": "Materials, share of sales", "BU.operating_leverage": "Staff cost, share of sales", "BU.fx_revenue_share": "Earned in foreign currency", "BU.fx_cost_share": "Spent in foreign currency", "BU.fuel_cost_share": "Fuel, share of sales"}
    nx = con.execute("SELECT event_date, kind, description FROM catalyst_calendar WHERE isin = ? AND event_date >= ? ORDER BY event_date LIMIT 3", (i, last_day(con))).fetchall()
    return {"found": True, "isin": i, "symbol": sym, "name": nm, "full": f.get("name"), "seg": v and next((r[2] for r in v["rows"] if r[3] == i), None) or (b or {}).get("seg"), "size": f.get("size"), "industry": u.get("industry"), "now": b, "past": safe(W.past, con, i, 3, 16) or [],
            "held": N.held(v, i), "months": funds_by_month(con, key, i), "model": {"view": m["view"], "label": m["label"], "text": m["text"], "on": m["on"]} if m else None, "point": g,
            "notes": [{"id": n["id"], "kind": n["kind"], "title": n["title"], "gist": n["gist"], "mine": next([s["side"], s["say"]] for s in n["shares"] if s["isin"] == i)} for n in ns], "finds": fs, "drivers": dr, "said": said(con, i, sym), "next": [[T.day(d), k, re.sub(r"\s+", " ", t)[:140]] for d, k, t in nx],
            "nums": safe(C.numbers, con, i), "results": safe(C.results, con, i), "peers": peers(con, i), "owners": safe(owners, con, i), "brokers": br and {k: br[k] for k in ("head", "consensus", "houses", "count", "reports", "notes")} | {"houses": br["houses"][:10], "reports": br["reports"][:4]}, "estimates": safe(C.estimates, sym) if sym else None,
            "lens": row, "lenses": [{k: x[k] for k in ("id", "name", "kind", "rules")} for x in st["lenses"]], "best": bst and {"own": bst["own"], "in": bst["in"], "out": bst["out"], "f": [[I.best(con, key)["funds"][j]["name"], w, d] for j, w, d in bst["f"][:8]], "of": I.best(con, key)["of"]},
            "filed": [[lab[k], x[0], x[1], x[3], x[2]] for k, x in fi.items() if k in lab], "u": {k: u.get(k) for k in ("pe", "pb", "ev", "roce", "g5", "mcap", "cr", "pledge", "q", "yoy", "rank", "price")}}


def peers(con, i):
    p = safe(C.peers, con, i)
    return p and p | {"rows": [r | {"name": N.person(r["isin"], con) or r["name"]} for r in p["rows"]]}


def owners(con, i):
    o = C.owners(con, i)
    return o.get("found") and {k: o[k] for k in ("say", "cols", "rows", "on", "month", "over", "under", "none", "trades", "deals", "pledge")} | {"found": True, "funds": o["funds"][:12]}


QUOTE = re.compile(r"share price$|share price today,? live|stock price, news|stock quote|price target today$", re.I)      # a quote page is not an article


ASIDE = re.compile(r"\b(usb|hdmi|ethernet|laptops?|router|gta|nintendo|switch 2|xbox|playstation|steam deck|vibe coders|video ?games?|gam(er|ers|ing)|docking station|network ports?|smart tv|your tv|horoscope|recipes?|movies?|box office|cricket|football|premier league|wwe|celebrity|(died|dies|dead) (at|aged)|funeral|pastor|homeowner)\b", re.I)
TRADE = re.compile(r"\b(india\w*|crore|lakh|nse|bse|sebi|rbi|gst|nifty|sensex|andhra|gujarat|maharashtra|tamil nadu|kerala|karnataka|odisha|mumbai|delhi|ship(s|ping|yards?|ments?|owners?|builders?)?|tankers?|vessels?|cargo|freight|container|blockade|sanctions?|strait|hormuz|red sea|airlines?|aviation|aircraft|truck(s|ers|ing)?|railways?|highways?|refin(ers?|ery|eries)|crude|diesel|petrol|fuel|evs?|car ?makers?|auto ?makers?|two-wheelers?|scooters?|tractors?|terminals?|logistics|warehous\w+|concession|dredging|suppliers?|factory|plant|capacity|capital|market share|makers?|manufacturers?|mining|launch(es|ed)?|norms|emission\w*)\b", re.I)


def worth(x):
    """Is this article about business, trade or India? Gadgets, games and sport share words with our sectors ('ports', 'fleet', 'tyre')."""
    t = x["headline"] + " " + (x.get("more") or "")
    return x["from"] in ("Filing", "Regulator") or not ASIDE.search(x["headline"]) and bool(x["from"] != "World press" or x.get("biz") or TRADE.search(t))


def news(con, q):
    q = re.sub(r"\s+", " ", (q or "").strip())[:60]
    if len(q) < 2:
        return {"found": False, "q": q}
    r = M.wire(con, q)
    r["rows"] = [x | {"headline": W.clean(x["headline"]), "worth": worth(x)} for x in r["rows"] if not W.HIDE.search(x["headline"] + " " + (x.get("source") or "") + " " + (x.get("more") or "")) and not QUOTE.search(x["headline"])]
    return {"found": True, **r}


def names(con, key):
    B.fresh(con)

    def build():
        U = universe(con, key)
        rows = [[u[5], u[0], i, u[1], 1] for i, u in U.items()]
        rows += [[f.get("symbol"), N.person(i, con), i, None, 0] for i, f in B.facts(con).items() if i not in U and i.startswith("INE") and f.get("symbol")]
        return {"found": True, "rows": rows, "drivers": [[g["id"], g["name"]] for g in D.read()], "notes": [[n["id"], n["title"]] for n in N.read()]}
    return B.mem(("fnames", key), build)


def spanof(con, sql, *a):
    r = con.execute(sql, a).fetchone()
    return r if r and r[0] else (None, None, 0)


def sources(con, key):
    B.fresh(con)
    return B.mem(("fsources", key), lambda: _sources(con, key))


def _sources(con, key):
    day = lambda x: T.day(x[:10]) if x else "not known"
    p = [*spanof(con, "SELECT min(date), max(date) FROM price_daily WHERE entity = 'INE585B01010'"), con.execute("SELECT count(*) FROM company_classification").fetchone()[0]]   # one old share gives the span; a count over every row takes twenty seconds
    f = spanof(con, "SELECT min(announced_at), max(announced_at), count(*) FROM news_item WHERE source_type = 'exchange'")
    h = spanof(con, "SELECT min(announced_at), max(announced_at), count(*) FROM news_item WHERE source_type != 'exchange'")
    o = con.execute("SELECT max(as_of) FROM scheme_official").fetchone()[0]
    ht = spanof(con, "SELECT min(announced_at), max(announced_at), count(*) FROM holder_trade")
    ld = spanof(con, "SELECT min(deal_date), max(deal_date), count(*) FROM large_deal")
    ev = con.execute("SELECT count(*) FROM exposure_estimate WHERE basis = 'bottom_up'").fetchone()[0]
    bv = spanof(con, "SELECT min(published_at), max(published_at), count(*) FROM broker_view")
    v = R.versus(con, key)
    months = f"{T.day(v['months'][0] + '-28')[3:]} to {T.day(v['months'][-1] + '-28')[3:]}"
    calls = len({(q["sym"], q.get("doc")) for n in N.read() + D.read() for q in n["proof"] if "page" in q})
    files = [[x["name"], x["house"], len(x["months"]), T.day(max(x["months"]) + "-28")[3:] if x["months"] else "returns only", ", ".join(T.day(m + "-28")[3:] for m in x["carried"]) or "none"] for x in v["funds"]]
    return {"found": True, "files": files, "data": [
        ["Share prices and volumes", "NSE closing prices through Yahoo Finance, checked against the NSE's own daily file", f"{day(p[0])} to {day(p[1])}", f"{p[2]} shares", "Daily, evening", "https://www.nseindia.com/all-reports", "filed"],
        ["Share prices before 2019", "Yahoo Finance weekly history, cleaned of undone splits and false prints by fixed rules", "From each share's first day on Yahoo, 1996 at the earliest, to 2018", "Shares in this category and the indices", "Once", "https://finance.yahoo.com", "outside"],
        ["Fund portfolios", "The monthly portfolio file each fund house must publish", months, f"{sum(x['files'] for x in v['funds'])} transport funds here", "When a new month is published", None, "filed"],
        ["Fund returns and size", "AMFI scheme performance, direct plan, after costs", f"As on {day(o)}", "Every open equity scheme", "Weekly", "https://www.amfiindia.com/research-information/other-data/scheme-performance", "filed"],
        ["Benchmark weights", "NSE index members with each day's price and free float", months, v["bench"]["name"], "Daily", "https://www.niftyindices.com", "ours"],
        ["Company filings", "NSE corporate announcements", f"{day(f[0])} to {day(f[1])}", f"{f[2]:,} filings", "Every minute while the desk PC is on", "https://www.nseindia.com/companies-listing/corporate-filings-announcements", "filed"],
        ["Headlines", "Economic Times and Mint public feeds. A word search also reads the public feeds of The Hindu, BusinessLine, Business Standard, ET Infra, Autocar Professional, The Loadstar, gCaptain and others", f"{day(h[0])} to {day(h[1])}", f"{h[2]:,} stored", "Every minute while the desk PC is on", None, "outside"],
        ["Management's words", "Results-call transcripts filed by each company", "Latest call of each company; page and date beside every quote", f"{calls} calls quoted", "When a call is filed", None, "filed"],
        ["Accounts, ten years", "Company results as collected by Screener; restated by the companies where later years changed", "Year to March 2017 onward", "NIFTY 500 companies", "Weekly", "https://www.screener.in", "filed"],
        ["Cost and currency shares", "Annual report, year to March 2026, read by hand with the page noted", "Year to March 2026", f"{ev:,} figures", "Yearly", None, "filed"],
        ["Big holders' trades", "Takeover-rule and insider disclosures to the NSE", f"{day(ht[0])} to {day(ht[1])}", f"{ht[2]:,} reports", "Daily", "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading", "filed"],
        ["Bulk and block deals", "NSE daily list", f"{day(ld[0])} to {day(ld[1])}", f"{ld[2]:,} rows", "Daily", "https://www.nseindia.com/report-detail/display-bulk-and-block-deals", "filed"],
        ["Broker targets", "Read from public headlines. Their estimates, on their assumptions, not ours", f"{day(bv[0])} to {day(bv[1])}", f"{bv[2]:,} headlines", "Daily", None, "outside"],
        ["Analyst averages", "Yahoo Finance consensus. Estimates by brokers, not facts", "From 15 Dec 2026; one copy a day", "NIFTY 500 companies", "Daily", "https://finance.yahoo.com", "outside"],
        ["Oil, metals, currencies", "Yahoo Finance front-month futures; European Central Bank fixing for the rupee", "From 2000 to 2007, by series", "11 series", "Daily", "https://finance.yahoo.com", "outside"],
        ["World tension index", "Caldara and Iacoviello, Geopolitical Risk Index", "Jan 1985 to 14 Dec 2026", "Daily", "When published, about ten days late", "https://www.matteoiacoviello.com/gpr.htm", "outside"],
        ["Rules, rates and rain", "Reserve Bank, GST Council, China's commerce ministry and India's weather office, their own releases", "2019 to 2026", "One link beside each date", "When released", None, "filed"]],
        "metrics": [
        ["Above or below the benchmark", "The share's weight in the fund minus its weight in the benchmark, in percentage points. A gap under 0.1 is treated as none.", "Rivals"],
        ["Earned from a position", "Weight above or below the benchmark at the start of the month, times the share's return that month less the benchmark's return. In hundredths of a per cent of the fund (bp).", "Rivals"],
        ["Bought, sold, added, cut", "The change in the number of shares, corrected for splits and bonuses. A weight that moved only because the price moved is not counted.", "Rivals"],
        ["Return over 1 month, 3 months, 1 year", "From the close on the same date that many months earlier (or the last session before it) to the latest close. Dividends are included for shares and left out for indices.", "Today, Share, Drivers, Charts"],
        ["Usual volume", "The middle value of the 60 sessions before. '3 times its usual volume' is the day's volume divided by that.", "Today, Share, Charts"],
        ["A share's usual day", "The standard deviation of its daily moves over the 120 sessions before, so about two days in three are smaller.", "Today, Share"],
        ["A big move", "At least 2%, and at least 1.5 times the share's own usual day.", "Today, Share"],
        ["How a group moved on a day", "The middle move of its shares, the share itself included, among those that traded more than \u20b950 lakh.", "Today, Share"],
        ["A move nobody explained", "At least 1.8 times the usual day on at least twice the usual volume, with no filing and no headline found, in the last six sessions.", "Opportunities"],
        ["Moving average (50 and 200 day, 10 and 40 week)", "The plain average of the last closing prices. Above a rising 200-day line is the usual test of a long upward trend.", "Charts"],
        ["RSI (14)", "Wilder's relative strength index: average gain against average loss over 14 sessions, from 0 to 100. Above 70 is called stretched, below 30 washed out.", "Charts"],
        ["Stage", "Stan Weinstein's four stages, on weekly prices and the 30-week average: base, rising, topping, falling.", "Charts"],
        ["Return a year", "The yearly rate that turns the first price into the last, dividends included for shares, left out for indices.", "Charts"],
        ["Quarter habit", "The middle return of the same calendar quarter in every year we hold, and how often it beat the Sensex. A description of the past.", "Charts"],
        ["Free cash flow", "Cash from operations less money spent on fixed assets.", "Share"],
        ["Return on capital (ROCE)", "Operating profit after depreciation as a share of net worth plus debt. As shown by Screener.", "Share, Investors"],
        ["Price to earnings (P/E)", "Share price divided by the last twelve months' profit per share.", "Share, Investors"],
        ["Investor match", "Checks passed out of checks we could answer, using each investor's published rules. Our reading of the rules, not the investor's opinion.", "Investors"],
        ["Best twenty funds", "Diversified equity funds ranked by ten-year return above their own benchmark, direct plan, after costs.", "Investors"],
        ["Materials share", "Cost of materials divided by sales, from the profit and loss page of the annual report. Goods bought for resale are left out.", "Drivers"],
        ["Net foreign currency", "Foreign currency earned less spent, as shares of the parent company's sales.", "Drivers"]],
        "finds": F.__doc__.split("\n\n")[1], "technical": I.CHARTS if hasattr(I, "CHARTS") else [], "record": model.record(con)}


def scan(con, key):
    """The chart readings of every share the category could own, one row each."""
    B.fresh(con)

    def build():
        rows = []
        for i, u in universe(con, key).items():
            t = safe(tech.tech, con, i)
            if not t:
                continue
            g = {f["name"]: f for f in t["figures"]}
            far = lambda k: (m := re.search(r"([+-]?[\d.]+)%", (g.get(k) or {}).get("text", ""))) and float(m.group(1))
            s6 = next((x for x in t["strength"] if x["name"] == "6 months"), {})
            rows.append([i, u[5], u[0], u[1], t["price"], t["word"], t["tone"], t["stage"], int(g["RSI, 14 days"]["value"]) if "RSI, 14 days" in g else None, far("200-day average"), far("High of the year"), s6.get("gap"), [[x["name"], x["tone"]] for x in t["setups"]], u[2], u[3], t["score"]])
        return {"found": True, "rows": rows, "on": T.day(last_day(con)), "src": [["Prices and volumes", "NSE closing prices, adjusted for splits and bonuses", "https://www.nseindia.com/all-reports", "filed"], ["Averages, RSI, stages, patterns", "Worked out by us from those prices. They describe the chart; our own tests found no pattern that reliably forecasts a return", None, "ours"]]}
    return B.mem(("fscan", key), build)


def route(con, name, one):
    """one(field) -> str. Returns (status, payload)."""
    key = one("f") or "s-uti-utitransportationandlogistics"
    if key not in B.base(con)["schemes"]:
        return 404, {"found": False}
    i = one("isin")
    if name == "f_today":
        return 200, today(con, key)
    if name == "f_ideas":
        return 200, ideas(con, key)
    if name == "f_note":
        return 200, note(con, key, one("id"))
    if name == "f_rivals":
        return 200, R.versus(con, key)
    if name == "f_drivers":
        return 200, D.board(con, key)
    if name == "f_driver":
        return 200, D.one(con, key, one("id"))
    if name == "f_chart":
        return 200, H.chart(con, i) if re.fullmatch(r"IN[A-Z0-9]{10}", i or "") else {"found": False}
    if name == "f_share":
        return 200, share(con, key, i)
    if name == "f_styles":
        return 200, I.styles(con, key)
    if name == "f_best":
        return 200, I.best(con, key)
    if name == "f_sources":
        return 200, sources(con, key)
    if name == "f_news":
        return 200, news(con, one("q"))
    if name == "f_scan":
        return 200, scan(con, key)
    if name == "f_market":
        return 200, {"found": True, "rows": market(con, key), "on": T.day(last_day(con)), "src": [["Prices and volumes", "NSE closing prices", "https://www.nseindia.com/all-reports", "filed"], ["Reasons", "Company filings to the NSE; Economic Times and Mint headlines", None, "filed"]]}
    return 200, names(con, key)


def warm(con):
    """The first page of the day must not be the slow one: these are worked out with the shared tables and kept on disk."""
    key = "s-uti-utitransportationandlogistics"
    if key not in B.base(con)["schemes"]:
        return
    for fn in (today, ideas, I.styles, I.best, names, sources, scan):
        fn(con, key)
    for g in D.read():
        D.one(con, key, g["id"])
    for i in universe(con, key):
        share(con, key, i)


B.EXTRA.append(warm)
BAD = re.compile(r"\bun?hedg|\bhedg|House Q|House Q|House Q", re.I)


def _selftest(con=None):
    own = con is None
    con = con or sqlite3.connect(f"file:{(HERE.parent / 'data/research.db').as_posix()}?mode=ro", uri=True)
    q = {"f": "s-uti-utitransportationandlogistics", "isin": "INE101A01026", "id": "oil", "q": "tyre"}
    for n in sorted(NAMES - {"f_news", "f_note"}):
        s, x = route(con, n, lambda k: q.get(k, ""))
        t = json.dumps(x, default=str)
        assert s == 200 and x["found"] and len(t) > 900, n
        m = BAD.search(t)
        assert not m, (n, t[max(0, m.start() - 80):m.end() + 60])
        assert "NaN" not in t and "Infinity" not in t, n
    assert route(con, "f_note", lambda k: {"id": "tyres"}.get(k, ""))[1]["title"]
    assert not route(con, "f_share", lambda k: {"isin": "x' OR 1=1"}.get(k, ""))[1]["found"]
    if own:
        con.close()


if __name__ == "__main__":
    _selftest()
    print("front ok")
