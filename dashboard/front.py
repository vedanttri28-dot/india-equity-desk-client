"""The day, the readings, the gaps, the rivals and the charts: what those pages ask for, put together from the engines.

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
import markets as M
import model
import notes as N
import reading as X
import rivals as R
import tech
import today as T
import why as W

HERE = Path(__file__).resolve().parent
NAMES = {"f_day", "f_ideas", "f_note", "f_rivals", "f_drivers", "f_driver", "f_chart", "f_what", "f_reading", "f_read", "f_sources", "f_news", "f_names", "f_market", "f_scan", "f_macro"}
MORE = set(re.findall(r'"(f_\w+)"', re.search(r"^NAMES = .*", (HERE / "more.py").read_text(encoding="utf-8"), re.M)[0]))      # answered by more.py, which holds the list: a new page there leaves this file, and so the desk's prepared figures, alone
NAMES |= MORE
LEAD = ["costs-turned", "ev-capacity", "indigo-fuel", "maruti-fire", "quick-commerce", "tyres", "tractors", "tankers", "ports-shift", "trucks", "magnets", "rules-slip"]


def last_day(con):
    return con.execute("SELECT max(date) FROM price_daily WHERE kind = 'stock'").fetchone()[0]


HOME = "s-uti-utitransportationandlogistics"


def offered(con, key):
    """(name, its funds with a portfolio file) of anything the switcher offers, None for anything else. A manager's key starts with p- there and is not one of boat.py's keys."""
    L = R.P.desk_list(con)
    x = next((x for x in L["people"] + L["schemes"] if x["key"] == key), None) or next((h for h in L["houses"] if f"h-{h['key']}" == key), None)
    return x and (x["name"], R.P.members(con, key))


def solo(con, key):
    """These pages set one fund beside its rivals. A house or a manager with several funds is answered with their largest share fund, and the page says so."""
    b = B.base(con)
    if key in b["schemes"]:
        return key
    e = b["ent"].get(key) if key else None
    m = e["members"] if e else (offered(con, key) or (None, []))[1] if key and key != "me" else []
    return max([k for k in m if not b["schemes"][k]["passive"]] or m or [HOME], key=lambda k: (b["schemes"][k]["live"], b["schemes"][k]["kind"] == "Equity", b["schemes"][k]["months"][b["schemes"][k]["last"]]["aum"] or 0))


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


WORLD = (("IN10Y_YIELD", "India 10-year yield"), ("SP500", "S&P 500"), ("NASDAQ", "Nasdaq"), ("NIKKEI", "Japan, Nikkei 225"), ("HANGSENG", "Hong Kong, Hang Seng"), ("BRENT_FUT", "Brent crude"), ("COPPER_FUT", "Copper"), ("ALUMINIUM_FUT", "Aluminium"), ("GOLD_FUT", "Gold"), ("USDINR", "US dollar in rupees"), ("DXY", "US dollar index"), ("US10Y_YIELD", "US 10-year yield"), ("INDIAVIX", "India VIX"))


def world(con):
    """What happened outside before the open: the newest close of each market we store, beside the one before it."""
    out = []
    for k, n in WORLD:
        r = con.execute("SELECT date, max(close) FROM price_daily WHERE entity = ? AND close > 0 GROUP BY date ORDER BY date DESC LIMIT 45", (k,)).fetchall()
        j = tech.ago([q for q, _ in r[::-1]], 1) if len(r) > 1 else None                              # a month as on every other page: the close on the same date a month earlier
        if j is not None:
            pts = k in ("US10Y_YIELD", "IN10Y_YIELD")                                            # a yield moves in points
            mv = lambda a, b: round(a - b, 2) if pts else round(100 * (a / b - 1), 2)
            out.append({"id": k, "name": n, "now": round(r[0][1], 2), "day": mv(r[0][1], r[1][1]), "month": mv(r[0][1], r[::-1][j][1]), "pts": pts, "on": T.day(r[0][0]), "at": r[0][0]})
    return out


def readings(con, key, all_):
    """Every reading, and the shares of this fund and its rivals that have none because they are outside the NSE 500: isin -> [name, weight]."""
    t = X.table(con, key, all_)
    have = {r["isin"] for r in t["rows"]}
    return {**t, "rest": {i: [u[0], u[3]] for i, u in universe(con, key).items() if i not in have}}


ASK = re.compile(r"notice of (postal ballot|extra ?-?ordinary general meeting|annual general meeting|court convened|nclt convened|meeting of (equity )?shareholders)|postal ballot notice|egm notice|agm notice", re.I)
DONE = re.compile(r"s[cr]*r?utini|voting result|results? of (the )?(postal|e-?voting|remote)|proceedings|outcome of", re.I)


def votes(con, U, on, held):
    """Shareholder votes called in the last 40 days on shares the fund holds or could hold, with no result filed yet. A fund must vote and write down why."""
    n, called, done = ",".join("?" * len(U)), {}, {}
    since = (date.fromisoformat(on) - timedelta(days=40)).isoformat()
    for i, at, h, u in con.execute(f"SELECT isin, announced_at, headline, source_url FROM news_item WHERE isin IN ({n}) AND event_type = 'Shareholders meeting' AND announced_at >= ? ORDER BY announced_at", (*U, since)):
        if DONE.search(h):
            done[i] = at
        elif ASK.search(h):
            m = re.search(r"held on ([A-Z][a-z]+ \d{1,2}, ?\d{4})", h)
            d = datetime.strptime(m.group(1).replace(", ", ","), "%B %d,%Y").date().isoformat() if m else None
            called[i] = [N.person(i, con), i, "Shareholder meeting" if d or "general meeting" in h.lower() else "Postal ballot", T.day(at[:10]), T.day(d) if d else None, u, round(held.get(i, 0), 2), d or at[:10]]
    return sorted((x for i, x in called.items() if not (i in done and done[i] > x[7]) and not (x[4] and x[7] < on)), key=lambda x: (-(x[6] > 0), x[7]))


def day_(con, key):
    B.fresh(con)
    return B.mem(("fday", key, N.mark(N.FILE), N.mark(D.FILE), N.wave(con)), lambda: _day(con, key))


def _day(con, key):
    v, U, on = R.versus(con, key), universe(con, key), last_day(con)
    p, mv, n = v["months"][-1], [], ",".join("?" * len(U))
    for f in v["funds"][1:]:
        for i, x in (((v["mv"].get(f["key"], {}).get(p)) or {}).get("m") or {}).items():
            if x[3] is not None and abs(x[3]) >= 25 and v["rows"][i][3].startswith("INE"):
                mv.append([f["name"], v["rows"][i][3], N.person(v["rows"][i][3], con) or v["rows"][i][1], x[0], x[1], x[2], x[3], round(v["w"][f["key"]][p].get(i, 0), 2), round(v["w"][v["funds"][0]["key"]].get(p, {}).get(i, 0), 2)])
    mv.sort(key=lambda x: -abs(x[6]))
    cal = [[T.day(d), d, i, N.person(i, con), k, re.sub(r"\s+", " ", t)[:150], round(U[i][3], 2)] for d, i, k, t in con.execute(f"SELECT event_date, isin, kind, description FROM catalyst_calendar WHERE isin IN ({n}) AND event_date > ? ORDER BY event_date LIMIT 40", (*U, on))]
    rows = market(con, key)
    seg = {}
    for r in rows:
        if r[17] == on and r[6] is not None:
            seg.setdefault(r[3], []).append(r[6])
    dr = [g for g in D.board(con, key)["rows"] if g.get("gauge") or g.get("top")]
    dr.sort(key=lambda g: -abs((g.get("gauge") or {}).get("m1") or 0))
    st_ = [{k: n[k] for k in ("id", "kind", "title", "gist", "hook", "old", "on")} | {"mine": [[s["name"], s["side"]] for s in n["shares"] if s["isin"] in U][:6]} for n in N.all(con, key) if sum(s["isin"] in U for s in n["shares"]) >= 1]
    ix = [x for x in (level(con, v["bench"]["name"]), level(con, "Nifty 500")) if x]
    return {"found": True, "on": T.day(on), "at": on, "weekday": date.fromisoformat(on).strftime("%A"), "fund": v["funds"][0]["full"], "bench": v["bench"]["name"], "month": T.month(p), "levels": ix[:1 if len(ix) > 1 and ix[0]["name"].lower() == "nifty 500" else 2], "world": world(con),
            "rows": rows, "segs": sorted(([s, round(st.median(x), 2), len(x)] for s, x in seg.items() if len(x) >= 4), key=lambda x: -x[1]), "rivals": mv[:12], "nrivals": len(v["funds"]) - 1, "drivers": dr[:7], "stories": st_, "calendar": cal[:16], "votes": votes(con, list(U), on, {i: u[3] for i, u in U.items()}),
            "src": {"px": ["Prices, volumes and index levels", f"NSE closing prices, {T.day(on)}", "https://www.nseindia.com/all-reports", "filed"], "why": ["Reasons for a move", "Company filings to the NSE; Economic Times and Mint headlines", None, "filed"], "riv": ["Rival trades", f"Each fund house's own portfolio file, {T.month(p)}", None, "filed"],
                    "out": ["Markets overnight", "Yahoo Finance, last close of each market; India's yield from the Reserve Bank and NSE's 10-year bond index; India VIX from the NSE", "https://finance.yahoo.com", "outside"], "cal": ["Dates", "Board-meeting and corporate-action notices filed with the NSE", "https://www.nseindia.com/companies-listing/corporate-filings-board-meetings", "filed"], "vote": ["Votes", "Shareholder-meeting notices filed with the NSE", "https://www.nseindia.com/companies-listing/corporate-filings-announcements", "filed"]}}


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
            "funds": [{"name": f["name"], "me": f["me"], "w": [None if p not in v["w"][f["key"]] else v["w"][f["key"]][p].get(n, 0) for p in ms], "n": [v["q"][f["key"]].get(p, {}).get(n) for p in ms], "x": [(v["mv"][f["key"]].get(p) or {}).get("m", {}).get(n) for p in ms], "carried": sorted(f["carried"])} for f in v["funds"] if f["files"]],
            "src": [["Weights and share counts", "Each fund house's own monthly portfolio file", None, "filed"], R.P.bench_how(con, key)]}


def safe(fn, *a):
    try:
        x = fn(*a)
        return x if x and (not isinstance(x, dict) or x.get("found", True)) else None
    except Exception as e:                                                    # one missing panel must not take the page down; the page says the panel is empty
        print("front:", fn.__module__, fn.__name__, a[1:], repr(e))
        return None


LAB = {"BU.raw_material_share": "Materials, share of sales", "BU.operating_leverage": "Staff cost, share of sales", "BU.fx_revenue_share": "Earned in foreign currency", "BU.fx_cost_share": "Spent in foreign currency", "BU.fuel_cost_share": "Fuel, share of sales"}


def what(con, key, i):
    """One company: what happened, why, what it did before, what it said, and what every rival fund did with it."""
    B.fresh(con)
    if not re.fullmatch(r"IN[A-Z0-9]{10}", i or ""):
        return {"found": False}
    return B.mem(("fwhat", key, i, N.mark(N.FILE), N.mark(D.FILE), N.wave(con)), lambda: _what(con, key, i))


def _what(con, key, i):
    f, b = B.facts(con).get(i) or {}, W.because(con, i)
    if not f and not b:
        return {"found": False}
    sym, v, fi = f.get("symbol"), R.versus(con, key), D.filed(con, [i]).get(i) or {}
    nx = con.execute("SELECT event_date, kind, description FROM catalyst_calendar WHERE isin = ? AND event_date > ? ORDER BY event_date LIMIT 4", (i, last_day(con))).fetchall()
    return {"found": True, "isin": i, "symbol": sym, "name": N.person(i, con) or (b or {}).get("name"), "seg": next((r[2] for r in v["rows"] if r[3] == i), None) or (b or {}).get("seg"), "now": b, "past": safe(W.past, con, i, 3, 16) or [],
            "held": N.held(v, i), "months": funds_by_month(con, key, i), "notes": [{"id": n["id"], "kind": n["kind"], "title": n["title"], "gist": n["gist"], "mine": next([s["side"], s["say"]] for s in n["shares"] if s["isin"] == i)} for n in N.all(con, key) if any(s["isin"] == i for s in n["shares"])],
            "drivers": [{"id": x["id"], "name": x["name"], "side": s[1], "say": s[2]} for x in D.read() for s in x["shares"] if s[0] == sym], "said": said(con, i, sym), "next": [[T.day(d), k, re.sub(r"\s+", " ", t)[:140]] for d, k, t in nx],
            "filed": [[LAB[k], x[0], x[1], x[3], x[2]] for k, x in fi.items() if k in LAB]}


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
    import sales
    vs = sorted(sales.load()["rows"]) or ["2026-11"]
    calls = len({(q["sym"], q.get("doc")) for n in N.read() + D.read() for q in n["proof"] if "page" in q})
    files = [[x["name"], x["house"], len(x["months"]), T.month(max(x["months"])) if x["months"] else "returns only", ", ".join(T.month(m) for m in x["carried"]) or "none", T.month(min(x["months"])) if x["months"] else ""] for x in v["funds"]]
    old, est = B.old("SELECT count(DISTINCT key), count(DISTINCT house), min(period), count(*) FROM scheme_month")[:1] or [(0, 0, None, 0)], v["bench"].get("est")
    b = B.base(con)["schemes"]
    live, how = [s for s in b.values() if s["live"]], R.P.bench_how(con, key)
    return {"found": True, "files": files, "data": [
        ["Share prices and volumes", "NSE closing prices through Yahoo Finance, checked against the NSE's own daily file", f"{day(p[0])} to {day(p[1])}", f"{p[2]} shares", "Daily, evening", "https://www.nseindia.com/all-reports", "filed"],
        ["Share prices before 2019", "Yahoo Finance weekly history, cleaned of undone splits and false prints by fixed rules", "From each share's first day on Yahoo, 1996 at the earliest, to 2018", "Shares in this category and the indices", "Once", "https://finance.yahoo.com", "outside"],
        ["Fund portfolios", "The monthly portfolio file each fund house must publish", months, f"{v['kin']['with']} other funds of your kind have files here; {len(live)} funds at {len({s['house'] for s in live})} houses in all", "When a new month is published", None, "filed"],
        *([["Fund portfolios before April 2025", f"The same files, from the archive pages of the {old[0][1]} houses that let a program read them. For the other houses the holdings start in April 2025", f"{T.month(old[0][2])} at the earliest, to Mar 2025", f"{old[0][3]:,} month-ends of {sum(bool(s['past']) for s in live)} funds still open", "Once", None, "filed"]] if old[0][0] else []),
        ["Fund returns and size", "AMFI scheme performance, direct plan, after costs", f"As on {day(o)}", "Every open equity scheme", "Weekly", "https://www.amfiindia.com/research-information/other-data/scheme-performance", "filed"],
        [how[0], how[1] + ". Days after the last month end are carried by price: our estimate", f"Apr 2025 to {T.month(v['months'][-1])}" if est else months, v["bench"]["name"], "Every month", how[2], how[3]],
        *([["Benchmark weights before April 2025", f"Carried back from April 2025 by each share's price, with the members NSE's notices name. {est['say']}", f"{est['from']} to {est['to']}", v["bench"]["name"], "Once", "https://www.nseindia.com/resources/exchange-communication-press-releases", "ours"]] if est else []),
        ["Company filings", "NSE corporate announcements", f"{day(f[0])} to {day(f[1])}", f"{f[2]:,} filings", "Every minute while the desk PC is on", "https://www.nseindia.com/companies-listing/corporate-filings-announcements", "filed"],
        ["Headlines", "Economic Times and Mint public feeds. They show only the latest, so older headlines cannot be added. A word search also reads the public feeds of The Hindu, BusinessLine, Business Standard, ET Infra, Autocar Professional, The Loadstar, gCaptain and others", f"{day(h[0])} to {day(h[1])}", f"{h[2]:,} stored", "Every minute while the desk PC is on", None, "outside"],
        ["Management's words", "Results-call transcripts filed by each company", "Latest call of each company; page and date beside every quote", f"{calls} calls quoted", "When a call is filed", None, "filed"],
        ["Accounts, ten years", "Company results as collected by Screener; restated by the companies where later years changed", "Year to March 2017 onward", "NIFTY 500 companies", "Weekly", "https://www.screener.in", "filed"],
        ["Cost and currency shares", "Annual report, year to March 2026, read by hand with the page noted", "Year to March 2026", f"{ev:,} figures", "Yearly", None, "filed"],
        ["Big holders' trades", "Takeover-rule and insider disclosures to the NSE", f"{day(ht[0])} to {day(ht[1])}", f"{ht[2]:,} reports", "Daily", "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading", "filed"],
        ["Bulk and block deals", "NSE's daily list, and its archive for the days before 14 Dec 2026", f"{day(ld[0])} to {day(ld[1])}", f"{ld[2]:,} rows", "Daily", "https://www.nseindia.com/report-detail/display-bulk-and-block-deals", "filed"],
        ["Broker targets", "Read from public headlines. Their estimates, on their assumptions, not ours", f"{day(bv[0])} to {day(bv[1])}", f"{bv[2]:,} headlines", "Daily", None, "outside"],
        ["Analyst averages", "Yahoo Finance consensus. Estimates by brokers, not facts. Yahoo shows only today's, so older ones cannot be added", "From 15 Dec 2026; one copy a day", "NIFTY 500 companies", "Daily", "https://finance.yahoo.com", "outside"],
        ["Oil, metals, currencies", "Yahoo Finance front-month futures; European Central Bank fixing for the rupee", "From 2000 to 2007, by series", "11 series", "Daily", "https://finance.yahoo.com", "outside"],
        ["Vehicles sold to customers, by maker", "FADA, the dealers' body, monthly releases counted from registrations", f"{T.month(vs[0])} to {T.month(vs[-1])}, each beside the same month a year before", "Cars, two-wheelers, trucks, three-wheelers, tractors", "Early each month", "https://www.fada.in/press-release-list.php", "outside"],
        ["India's bond yields and policy rates", "Reserve Bank of India, Weekly Statistical Supplement and front page; the days between are worked out from the NSE's 10-year bond index", "2012 to now", "The 10-year yield since 2012; other lengths since Dec 2026", "Weekly from the RBI, daily from the NSE", "https://www.rbi.org.in/Scripts/WSSViewDetail.aspx?TYPE=Section&PARAM1=4", "filed"],
        ["World tension index", "Caldara and Iacoviello, Geopolitical Risk Index", "Jan 1985 to 14 Dec 2026", "Daily", "When published, about ten days late", "https://www.matteoiacoviello.com/gpr.htm", "outside"],
        ["Rules, rates and rain", "Reserve Bank, GST Council, China's commerce ministry and India's weather office, their own releases", "2019 to 2026", "One link beside each date", "When released", None, "filed"]],
        "metrics": [
        ["Above or below the benchmark", "The share's weight in the fund minus its weight in the benchmark, in percentage points. A gap under 0.1 is treated as none.", "Month by month"],
        ["Earned from a position", "Weight above or below the benchmark at the start of the month, times the share's return that month less the benchmark's return. In per cent of the fund.", "Month by month"],
        ["Bought, sold, added, cut", "The change in the number of shares, corrected for splits and bonuses. A weight that moved only because the price moved is not counted.", "Month by month"],
        ["Return over 1 month, 3 months, 1 year", "From the close on the same date that many months earlier (or the last session before it) to the latest close. Dividends are included for shares and left out for indices.", "Every page"],
        ["Usual volume", "The middle value of the 60 sessions before. '3 times the usual number of shares' is the day's count divided by that.", "What happened, Price"],
        ["A share's usual day", "The standard deviation of its daily moves over the 120 sessions before, so about two days in three are smaller.", "What moved, What happened"],
        ["A big move", "At least 2%, and at least 1.5 times the share's own usual day.", "What moved, What happened"],
        ["How a group moved on a day", "The middle move of its shares, the share itself included, among those that traded more than \u20b950 lakh.", "What moved, What happened"],
        ["A move nobody explained", "At least 1.8 times the usual day on at least twice the usual volume, with no filing and no headline found, in the last six sessions.", "Unusual finds"],
        ["Moving average (50 and 200 day, 10 and 40 week)", "The plain average of the last closing prices. Above a rising 200-day line is the usual test of a long upward trend.", "Price, Chart scan"],
        ["RSI (14)", "Wilder's relative strength index: average gain against average loss over 14 sessions, from 0 to 100. Above 70 is called stretched, below 30 washed out.", "Price, Chart scan"],
        ["Stage", "Stan Weinstein's four stages, on weekly prices and the 30-week average: base, rising, topping, falling.", "Price, Chart scan"],
        ["Return a year", "The yearly rate that turns the first price into the last, dividends included for shares, left out for indices.", "Price, Chart scan"],
        ["Quarter habit", "The middle return of the same calendar quarter in every year we hold, and how often it beat the Sensex. A description of the past.", "Price, Chart scan"],
        ["Free cash flow", "Cash from operations less money spent on fixed assets.", "Business"],
        ["Return on capital (ROCE)", "Operating profit after depreciation as a share of net worth plus debt. As shown by Screener.", "What happened, Business"],
        ["Price to earnings (P/E)", "Share price divided by the last twelve months' profit per share.", "What happened, Business"],
        ["Buy, wait or sell", "Six questions, each answered for, against or neither: the business, the price paid, the news and how the share took it, what comes next, the chart, and what other funds are doing. Fixed rules turn the six answers into one word. They are written out on the page. Our own work, not tested as a strategy.", "Buy, wait or sell"],
        ["Funds buying or selling", "Money put in less money taken out over three months by every active fund we hold files for, counted from share counts.", "Buy, wait or sell"],
        ["Materials share", "Cost of materials divided by sales, from the profit and loss page of the annual report. Goods bought for resale are left out.", "Drivers"],
        ["Net foreign currency", "Foreign currency earned less spent, as shares of the parent company's sales.", "Drivers"]],
        "finds": F.__doc__.split("\n\n")[1], "record": model.record(con)}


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


def page1(con, key, more):
    """Prices, all macro news and what it touches. `more`: shares the reader typed in that the category does not cover, by code only."""
    import macro
    return macro.board(con, key, tuple(sorted(set(re.findall(r"\bIN[A-Z0-9]{10}\b", more or ""))))[:80])


def route(con, name, one):
    """one(field) -> str. Returns (status, payload). `fund` in the answer names the fund the page is about when a house or a manager was asked for."""
    ask = one("f") or HOME
    b = B.base(con)
    a = None if ask in b["schemes"] or ask == "me" else (b["ent"][ask]["name"], b["ent"][ask]["members"]) if ask in b["ent"] else offered(con, ask)
    if not a and ask not in b["schemes"] and ask != "me":
        return 404, {"found": False}
    key, i = solo(con, ask), one("isin")
    ok = re.fullmatch(r"IN[A-Z0-9]{10}", i or "")
    fn = {"f_day": lambda: day_(con, key), "f_ideas": lambda: ideas(con, key), "f_note": lambda: note(con, key, one("id")), "f_rivals": lambda: R.versus(con, key, one("r") or ""), "f_drivers": lambda: D.board(con, key), "f_driver": lambda: D.one(con, key, one("id")),
          "f_chart": lambda: H.chart(con, i) if ok else {"found": False}, "f_what": lambda: what(con, key, i), "f_reading": lambda: readings(con, key, bool(one("all"))), "f_read": lambda: X.one(con, key, i) if ok else {"found": False},
          "f_sources": lambda: sources(con, key), "f_news": lambda: news(con, one("q")), "f_scan": lambda: scan(con, key), "f_macro": lambda: page1(con, key, one("x")), "f_names": lambda: names(con, key),
          "f_market": lambda: {"found": True, "rows": market(con, key), "on": T.day(last_day(con)), "src": [["Prices and volumes", "NSE closing prices", "https://www.nseindia.com/all-reports", "filed"], ["Reasons", "Company filings to the NSE; Economic Times and Mint headlines", None, "filed"]]}}
    if name in MORE:
        import more
        r = more.route(con, name, key, one)
    else:
        r = fn[name]()
    return 200, {**r, "fund": b["schemes"][key]["name"], "asked": None if ask == key else a[0] if a else "your draft portfolio", "nofile": bool(a and not a[1])}


def warm(con):
    """The first page of the day must not be the slow one: these are worked out with the shared tables and kept on disk."""
    if HOME not in B.base(con)["schemes"]:
        return
    X.every(con)
    X.table(con, HOME, True)
    for fn in (X.table, day_, ideas, names, sources, scan):
        fn(con, HOME)
    for g in D.read():
        D.one(con, HOME, g["id"])
    page1(con, HOME, "")
    for i in universe(con, HOME):
        what(con, HOME, i)
    import more
    more.warm(con, HOME)


B.EXTRA.append(warm)
BAD = re.compile(r"House Q|House Q|House Q", re.I)


def _selftest(con=None):
    own = con is None
    con = con or sqlite3.connect(f"file:{(HERE.parent / 'data/research.db').as_posix()}?mode=ro", uri=True)
    q = {"f": "s-uti-utitransportationandlogistics", "isin": "INE101A01026", "id": "oil", "q": "tyre"}
    for n in sorted(NAMES - {"f_news", "f_note"} if own else {"f_day", "f_rivals", "f_what", "f_read", "f_names"}):
        s, x = route(con, n, lambda k: q.get(k, ""))
        t = json.dumps(x, default=str)
        assert s == 200 and x["found"] and len(t) > 900, n
        m = BAD.search(t)
        assert not m, (n, t[max(0, m.start() - 80):m.end() + 60])
        assert "NaN" not in t and "Infinity" not in t, n
    assert route(con, "f_note", lambda k: {"id": "tyres"}.get(k, ""))[1]["title"]
    assert not route(con, "f_what", lambda k: {"isin": "x' OR 1=1"}.get(k, ""))[1]["found"] and not route(con, "f_read", lambda k: {"isin": "x' OR 1=1"}.get(k, ""))[1]["found"]
    e = B.base(con)["ent"]
    h, L = "h-uti", R.P.desk_list(con)
    p, none = next(x for x in L["people"] if len(R.P.members(con, x["key"])) > 1), next(x for x in L["people"] if not R.P.members(con, x["key"]))
    assert solo(con, h) in e[h]["members"] and solo(con, HOME) == HOME
    for x in L["people"]:                                                      # every manager the switcher offers gets a page about one of their own funds
        assert solo(con, x["key"]) in (R.P.members(con, x["key"]) or [HOME]), x["key"]
    at = lambda key: route(con, "f_note", lambda k: {"id": "tyres", "f": key}.get(k, ""))
    assert at(p["key"])[1]["asked"] == p["name"] and not at(p["key"])[1]["nofile"] and at(none["key"])[1]["nofile"] and at("p-nobody")[0] == 404 and all(at(f"h-{x['key']}")[0] == 200 for x in L["houses"])
    assert route(con, "f_day", lambda k: "x' OR 1=1" if k == "f" else "")[0] == 404
    w = day_(con, HOME)
    assert len(w["world"]) >= 9 and len(w["rows"]) >= 45 and all(not DONE.search(x[2]) for x in w["votes"]) and DONE.search("submitted the Exchange a copy Srutinizers report of  Postal Ballot") and ASK.search("Notice of Extraordinary General Meeting to be held on January 16, 2027")
    if own:
        con.close()


if __name__ == "__main__":
    _selftest()
    print("front ok")
