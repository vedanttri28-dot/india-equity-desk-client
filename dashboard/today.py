"""Plain-English payloads for the one-page dashboard (stdlib only, read-only DB).

today(con)          everything on the main page
stock(con, isin)    the stock drawer
sector(con, key)    the sector drawer
graduation(con)     what must be true before real money (GRADUATION_CRITERIA.md)
ask(q, names)       a plain question -> (search words, symbol) for the research library

Rules: no internal code reaches the reader (assert_plain), and no probability is ever made up. A number of that kind appears only
as a measured base rate with its sample size; everything else says that no edge is proven.
"""
import json, math, re, sqlite3, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from core.sessions import add_sessions, date_note, shift_risk                                        # noqa: E402
IST = timezone(timedelta(hours=5, minutes=30))
LEAN, MAJOR = 1.0, 2.0        # robust sigmas. MAJOR is the size every stored shock study uses; LEAN only colours a sector tile

# driver -> (price series, change type, short name, phrase when up, phrase when down)
DRIVERS = {"brent": ("BRENT_FUT", "log", "crude", "Crude oil is up", "Crude oil is down"),
           "inr_usd": ("USDINR_ECB", "log", "dollar vs rupee", "The rupee is weaker", "The rupee is stronger"),
           "us10y": ("US10Y_YIELD", "diff", "US yields", "US bond yields are up", "US bond yields are down"),
           "global_risk_off": ("US_VIX", "log", "global nerves", "Global markets are more nervous", "Global markets are calmer"),
           "dxy": ("DXY", "log", "dollar", "The dollar is stronger worldwide", "The dollar is weaker worldwide"),
           "gold": ("GOLD_FUT", "log", "gold", "Gold is up", "Gold is down"),
           "natgas": ("NATGAS_FUT", "log", "natural gas", "Natural gas is up", "Natural gas is down")}
OTHER_DRIVERS = {"repo": "RBI policy rate", "cpi": "inflation", "gdp": "growth", "monsoon": "monsoon", "govt_capex": "government spending", "gst_change": "GST change",
                 "geo_risk": "geopolitical risk", "china_export_curbs": "China export curbs", "fii_flows": "foreign fund flows", "air_travel": "air travel demand"}
SECTORS = {"banks": "Banks", "nbfc": "Non-bank lenders", "it_services": "IT services", "pharma": "Pharma", "autos": "Autos", "auto_components": "Auto parts", "tyres": "Tyres", "fmcg": "Consumer staples",
           "metals": "Metals", "oil_marketing": "Refiners and fuel retail", "upstream_oil": "Oil producers", "city_gas": "City gas", "cement": "Cement", "real_estate": "Real estate", "power": "Power",
           "hotels": "Hotels", "aviation": "Airlines", "capital_goods": "Capital goods", "chemicals": "Chemicals", "consumer_durables": "Consumer durables", "paints": "Paints", "defence": "Defence",
           "capital_markets": "Brokers and exchanges", "insurance": "Insurance", "railways": "Railways", "agri_inputs": "Farm inputs", "fertilisers": "Fertilisers", "logistics": "Logistics",
           "jewellery": "Jewellery", "textiles": "Textiles", "electronics_mfg": "Electronics makers", "infra_construction": "Construction", "gold_finance": "Gold lenders"}
TILES = [("banks", "Nifty Bank"), ("it_services", "Nifty IT"), ("pharma", "Nifty Pharma"), ("autos", "Nifty Auto"), ("fmcg", "Nifty FMCG"), ("metals", "Nifty Metal"),
         ("oil_marketing", "Nifty Oil & Gas"), ("cement", "Nifty Cement"), ("real_estate", "Nifty Realty"), ("power", "Nifty Power"), ("hotels", "Nifty India Tourism"), ("capital_goods", "Nifty Capital Goods")]
MISSING = {"Dated catalyst": "a dated event", "Promoter pledge": "promoter pledge data", "Valuation reconciled": "valuation checked against filings", "Liquid, not on ASM": "enough daily trading",
           "Cleared by your compliance list": "compliance clearance", "Expected move beats cost and the index": "a proven edge after costs"}
EXPOSURE = {"BU.fx_cost_share": "Spends {p} of the parent company's revenue in foreign currency", "BU.fx_revenue_share": "Earns {p} of the parent company's revenue in foreign currency", "BU.fuel_cost_share": "Fuel and power cost {p} of revenue",
            "BU.raw_material_share": "Materials cost {p} of revenue", "BU.operating_leverage": "Staff costs are {p} of revenue", "BU.floating_debt_share": "{p} of its debt carries a floating rate",
            "BU.hedge_ratio": "Has covered {p} of the currency exposure it discloses", "BU.seasonality_h2_share": "Earns {p} of yearly revenue between October and March"}
# exposure that shows how much a driver matters to a company
RELEVANT = {"brent": ("BU.fuel_cost_share", "BU.raw_material_share"), "inr_usd": ("BU.fx_revenue_share", "BU.fx_cost_share"), "us10y": ("BU.floating_debt_share",)}
FLAGS = {"India VIX above 20": "Market volatility is high", "Nifty 500 below 200-day average": "The market is below its long-term trend",
         "FII 20-day net selling above Rs 20,000 cr": "Foreign funds are selling heavily", "Geopolitical risk spike": "Geopolitical risk has jumped"}
NAMES = {"INDHOTEL": "Indian Hotels (Taj)", "EIHOTEL": "EIH (Oberoi)", "ITCHOTELS": "ITC Hotels", "CHALET": "Chalet Hotels", "LEMONTREE": "Lemon Tree Hotels", "THELEELA": "The Leela Palaces", "NYKAA": "Nykaa"}
CODE = re.compile(r"\bBU\.|\b[a-z0-9]+_[a-z0-9_]+\b|\btier ?\d|\bT[123]\b|\brule.?sector|\bURES\b|compliance restricted", re.I)
WATCH_WRONG = "Results or guidance confirm slower growth than the price assumes, or the company stops giving a figure it used to give."


def rows(con, sql, *a):
    c = con.execute(sql, a)
    k = [d[0] for d in c.description]
    return [dict(zip(k, r)) for r in c]


def one(con, sql, *a):
    r = con.execute(sql, a).fetchone()
    return r[0] if r else None


def body(con, table):
    r = one(con, f"SELECT body_json FROM {table} ORDER BY as_of DESC LIMIT 1")
    return json.loads(r) if r else {}


def now():
    return datetime.now(IST)


def person(s):
    """A fund's team as a reader sees it: no title glued to a name (MrGopal Agrawal), and nothing where the file named nobody."""
    return "" if "not parsed" in (s or "") else re.sub(r"\bMr\.?(?=[A-Z])|\s+Associate Fund Manager\b", "", s or "")


def clean(s):
    """Stored research text -> what a reader sees."""
    s = re.sub(r",?\s*\(?verification_[\d-]+\.md\)?", "", str(s or ""))
    s = re.sub(r"\(Screener restated[^)]*\)", "(restated figures, not checked against filings)", s)
    s = re.sub(r"'metric: ([a-z_]+)'", lambda m: m[1].replace("_", " "), s).replace("metric: ", "")
    s = re.sub(r"\[no mention of ([a-z_]+) in the (\d{4})-(\d{2}) call\]", lambda m: f"No mention of {m[1].replace('_', ' ')} on this call.", s)
    s = re.sub(r"\bFCF\b", "cash-flow", s).replace("gap(s)", "gaps").replace("figure(s)", "figures").replace(" vs ", " against ")
    s = re.sub(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\b", lambda m: m[0].replace("_", " "), s)
    return s[:1].upper() + s[1:]


def assert_plain(obj, where="", skip=("url", "key", "isin", "id", "quote", "headline", "symbol", "src", "day")):
    """Raise if any reader-facing string still carries an internal code. Quotes and headlines are other people's words."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in skip:
                assert_plain(v, f"{where}.{k}", skip)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            assert_plain(v, where, skip)
    elif isinstance(obj, str) and CODE.search(obj):
        raise AssertionError(f"internal code on the page at {where}: {obj[:120]}")


def pct(v, d=0):
    return f"{v * 100:.{d}f}%"


def money(cr):
    return None if not cr else f"₹{cr / 1e5:.2f} lakh crore" if cr >= 1e5 else f"₹{cr:,.0f} crore"


class Whole(dict):
    """A fund's full list as its manager typed it: {isin: percent of the whole fund}, with the fund's size in crore and the day it was typed.
    It comes with the question from the reader's own browser and is never stored here."""
    crore, on = None, None


def day(iso, year=True):
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d:%b}" + (f" {d.year}" if year else "")


def month(p):
    return f"{date.fromisoformat(p + '-01'):%b %Y}" if re.fullmatch(r"\d{4}-\d{2}", p or "") else p


def wait(iso, today):
    n = (date.fromisoformat(iso[:10]) - today).days
    return "today" if n <= 0 else "tomorrow" if n == 1 else f"{n} days"


def names(con):
    """isin -> symbol, display name, industry, market value."""
    out = {}
    for r in rows(con, """SELECT e.isin, e.name_current AS name, c.symbol, c.basic_industry AS sector, v.mcap_cr,
                          (SELECT alias FROM entity_alias a WHERE a.isin = e.isin AND alias_type = 'nse_symbol' LIMIT 1) AS alias
                          FROM entity e LEFT JOIN company_classification c USING (isin) LEFT JOIN valuation_snapshot v USING (isin) WHERE e.isin LIKE 'IN%'"""):
        sym = r["symbol"] or r["alias"] or ""
        out[r["isin"]] = {"isin": r["isin"], "symbol": sym, "name": NAMES.get(sym) or re.sub(r"\s+(Ltd\.?|Limited)$", "", r["name"]), "sector": r["sector"] or "Industry not known", "mcap": money(r["mcap_cr"]), "cr": r["mcap_cr"] or 0}
    return out


def closes(con, entity, n=270):
    if entity == "USDINR_ECB":       # the reference fixing; the other daily feed has bad ticks
        r = con.execute("SELECT period, value FROM macro_series WHERE series_id = 'ECB_USDINR' ORDER BY period DESC LIMIT ?", (n,)).fetchall()
    else:
        r = con.execute("SELECT date, adj_close FROM price_daily WHERE entity = ? AND adj_close IS NOT NULL ORDER BY date DESC LIMIT ?", (entity, n)).fetchall()
    return r[::-1]


def robust_z(ch):
    """Same scale as the morning briefing: latest change against 1.4826 x the median absolute deviation of the 250 before it."""
    w = sorted(ch[-251:-1])
    if len(w) < 120:
        return 0.0
    mid = lambda v: (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2
    m = mid(w)
    mad = 1.4826 * mid(sorted(abs(x - m) for x in w))
    return (ch[-1] - m) / mad if mad else 0.0


def moves(con, today):
    """driver -> latest move. Prices older than 4 days count as no move."""
    out = {}
    for d, (ent, how, short, up, down) in DRIVERS.items():
        s = [(a, float(b)) for a, b in closes(con, ent) if b and (how == "diff" or b > 0)]
        if len(s) < 130 or (today - date.fromisoformat(s[-1][0][:10])).days > 4:
            continue
        v = [b for _, b in s]
        ch = [math.log(b / a) if how == "log" else b - a for a, b in zip(v, v[1:])]
        rel = v[-1] / v[-2] - 1
        out[d] = {"z": robust_z(ch), "before": robust_z(ch[:-1]), "sign": 1 if ch[-1] > 0 else -1, "short": short, "say": up if ch[-1] > 0 else down, "on": s[-1][0][:10], "last": v[-1], "chg": rel, "raw": ch[-1],
                  "size": f"{abs(ch[-1]):.2f} points" if how == "diff" else f"{abs(rel) * 100:.1f}%"}
    return out


def vix_word(v):
    return "calm" if v < 15 else "normal" if v <= 20 else "alert"


def index_moves(con):
    """Index name (upper case) -> (move, when). A live exchange snapshot wins only while it is newer than the last stored close."""
    last = one(con, "SELECT max(date) FROM index_daily")
    prev = one(con, "SELECT max(date) FROM index_daily WHERE date < ?", last)
    a, b = (dict(con.execute("SELECT upper(index_name), close FROM index_daily WHERE date = ?", (d,)).fetchall()) for d in (last, prev))
    out = {k: (a[k] / b[k] - 1, last, a[k]) for k in a if a[k] and b.get(k)}
    t = one(con, "SELECT max(nse_timestamp) FROM market_snapshot")
    if t and t[:10] > last:
        for n, p, v in con.execute("SELECT upper(index_name), pct_change, last FROM market_snapshot WHERE nse_timestamp = ?", (t,)):
            if p is not None:
                out[n] = (p / 100, t, v)
    return out, (t if t and t[:10] > last else last)


def macro(con, mv, ix, when):
    """The five numbers."""
    out = []
    def add(label, value, chg=None, dot=None, word=None, on=None, up_is=None):
        out.append({"label": label, "value": value, "chg": None if chg is None else round(chg * 100, 2), "dot": dot, "word": word, "on": on and day(on, False)})
    n5, vx = ix.get("NIFTY 500"), ix.get("INDIA VIX")
    if n5:
        add("Nifty 500", f"{n5[2]:,.0f}", n5[0], on=n5[1])
    if vx:
        w = vix_word(vx[2])
        add("Market nerves (VIX)", f"{vx[2]:.1f}", None, {"calm": "good", "normal": "mid", "alert": "bad"}[w], {"calm": "Calm", "normal": "Normal", "alert": "High"}[w], on=vx[1])
    for d, label, f in (("brent", "Brent crude", "${:.1f}"), ("inr_usd", "US dollar", "₹{:.2f}")):
        if d in mv:
            add(label, f.format(mv[d]["last"]), mv[d]["chg"], on=mv[d]["on"])
    g = con.execute("SELECT period, value FROM macro_series WHERE series_id = 'GPR_DAILY' ORDER BY period DESC LIMIT 251").fetchall()
    if g:
        past = sorted(x for _, x in g[1:])
        q = lambda p: past[int(p * (len(past) - 1))]
        w = ("bad", "High") if g[0][1] > q(.95) else ("mid", "Raised") if g[0][1] > q(.75) else ("good", "Calm")
        add("World tension (GPR)", f"{g[0][1]:.0f}", None, *w, on=g[0][0])
    return out


def rules(con):
    return rows(con, "SELECT driver, sector, direction, magnitude, channel, disclosure FROM transmission_rule WHERE path = 'direct' AND sector NOT LIKE 'driver:%' ORDER BY magnitude DESC, driver")


def effect(r, m):
    return {"positive": 1, "negative": -1}.get(r["direction"], 0) * m["sign"]


def joined(v):
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " and " + v[-1] if v else ""


def meaning(con, mv, rl, flags_on, vix):
    """Two to four sentences: each major move with whom it should help or hurt, then the market mood."""
    out = []
    for d, m in sorted(mv.items(), key=lambda x: -abs(x[1]["z"])):
        if abs(m["z"]) < MAJOR or len(out) == 3:
            continue
        side = lambda s: [SECTORS.get(r["sector"], clean(r["sector"])).lower().replace("it services", "IT services") for r in rl if r["driver"] == d and effect(r, m) == s and r["magnitude"] >= 2][:4]
        bad, good = side(-1), side(1)
        if bad or good:
            out.append({"text": f"{m['say']} {m['size']}, an unusually large move. " + " ".join(x for x in (f"Expected to hurt {joined(bad)}." if bad else "", f"Expected to help {joined(good)}." if good else "") if x), "tone": "bad" if len(bad) > len(good) else "good"})
    if not out:
        near = sorted((m for m in mv.values() if abs(m["z"]) >= LEAN), key=lambda m: -abs(m["z"]))[:2]
        out.append({"text": "No major macro movement today." + (" " + " ".join(f"{m['say']} {m['size']}, within its usual range." for m in near)), "tone": "calm"})
    mood = {"calm": "Markets are calm", "normal": "Markets are in their normal range", "alert": "Markets are nervous"}[vix_word(vix)] if vix else "Market mood not known"
    out.append({"text": f"{mood} (VIX {vix:.0f})." + (" " + ". ".join(FLAGS.get(f, clean(f)) for f in flags_on) + ": stay defensive." if flags_on else " No warning flag is on.") if vix else mood + ".", "tone": "bad" if flags_on else "calm"})
    return out


def push(sec, mv, rl):
    """(tone, reason) of a sector tile from the strongest expected link that is moving at least a little."""
    act = [(r, mv[r["driver"]]) for r in rl if r["sector"] == sec and r["driver"] in mv and abs(mv[r["driver"]]["z"]) >= LEAN]
    if not act:
        return "flat", "steady", None, None
    act.sort(key=lambda x: -(x[0]["magnitude"] * min(abs(x[1]["z"]), 3)))
    net = sum(effect(r, m) * r["magnitude"] for r, m in act)
    r, m = act[0]
    return ("good" if net > 0 else "bad" if net < 0 else "mixed"), f"{m['short']} {'up' if m['sign'] > 0 else 'down'}", r, m


def tiles(con, mv, rl, ix):
    out = []
    for sec, name in TILES:
        tone, why, _, _ = push(sec, mv, rl)
        i = ix.get(name.upper())
        out.append({"key": sec, "name": SECTORS[sec], "tone": tone, "why": why, "move": None if not i else round(i[0] * 100, 2)})
    return out


def chance(kind, w, band="LOW"):
    """What may honestly be said about the odds. Never a number without a stored sample behind it."""
    m = w.get("measured")                       # {hit, n, test}: only a confirmed setup carries it
    if m and m.get("n"):
        return f"Base rate: {m['hit']:.0%} of past cases went the right way (n={m['n']}, source: test #{m['test']})", band
    if kind == "exploratory":
        return "PAPER ONLY: no proven edge", band
    if re.search(r"overreaction|results jump", w.get("setup", "")):
        return "Tested, no edge found", "LOW"
    return f"Confidence: {band}. No forward-validated edge yet", band


def thesis(v, newest=None):
    g, h, pe, ppe = (v.get(k) for k in ("implied_g_12", "sales_cagr_5y", "pe", "peer_pe"))
    a = None if g is None or h is None else f"The price assumes about {pct(g)} growth a year; sales grew {pct(h)} a year over the last five" + (f" and {pct(newest)} in the newest quarter." if newest is not None else ".")
    b = None if not pe or not ppe else f"It trades at {pe:.1f} times earnings against {ppe:.1f} for its industry."
    return " ".join(x for x in (a, b) if x) or "The price looks low against its own history."


def catalysts(con, today):
    out = {}
    for r in rows(con, "SELECT isin, symbol, event_date, kind, announced_at, source_url FROM catalyst_calendar WHERE event_date >= ? ORDER BY event_date", today.isoformat()):
        out.setdefault(r["isin"], []).append(r)
    return out


CAT = {"results": "Results", "fundraise": "Fund-raising decision", "dividend": "Dividend decision", "buyback": "Buyback decision", "board_meeting": "Board meeting"}


def dated(iso, year=True):
    """'13 Jan 2027 (session shift risk: ...)' for any future date shown on the page."""
    n = date_note(iso)
    return day(iso, year) + (f" ({n})" if n else "")


def cat_name(k):
    return CAT.get(k) or ("Trades without " + k.split(": ")[1] if k.startswith("ex_date") and k.split(": ")[1] != "other" else "Company event")


FILED = (("BU.fx_revenue_share",), ("BU.fx_cost_share",), ("BU.raw_material_share", "BU.fuel_cost_share"), ("BU.operating_leverage",))      # the four line items an annual report can give for most companies


def cards(con, sel, exp, nm, cats, today):
    import explore
    ex = explore.latest(con, today.isoformat())
    ideas = {i["isin"]: i for i in exp.get("ideas", [])}
    raw = [("call", w) for w in sel.get("calls", [])] + [("watch", w) for w in sel.get("watch", [])]
    seen = {w["isin"] for _, w in raw}
    raw += [("exploratory", {"isin": i, "setup": "", "valuation": {}}) for i in ideas if i not in seen]
    out = []
    for kind, w in raw:
        i, n, x = w["isin"], nm.get(w["isin"], {}), ideas.get(w["isin"])
        c = next(iter(cats.get(i, [])), None)
        miss = [MISSING.get(k["item"], clean(k["item"])) for k in w.get("checks", []) if not k["ok"]]
        if kind == "exploratory":
            miss = list(dict.fromkeys(MISSING.get(m["item"], clean(m["item"]).lower()) for m in x["what_is_missing_vs_confirmed_call"]))
        cov = sum(any(ex.get((i, e), {}).get("ver") == "verified" for e in g) for g in FILED) / len(FILED)
        wt = explore.weight(cov, 0, why="No past cases exist for this kind of setup, so it cannot rank above low. Coverage is the share of four annual-report figures we have checked.")
        ch, conf = chance("exploratory" if x else kind, w, wt["band"])
        wait_n = (date.fromisoformat(c["event_date"]) - today).days if c else None
        v = w.get("valuation") or {}
        if kind == "call" and w.get("thesis"):
            t = clean(w["thesis"])
        elif x and not v:
            xv = x["valuation"]
            t = thesis({"implied_g_12": xv["implied_growth"], "sales_cagr_5y": xv["sales_growth_5y"], "pe": xv["pe"], "peer_pe": xv["peer_pe"]}, xv.get("newest_quarter_growth"))
        else:
            t = thesis(v)
        out.append({"isin": i, "symbol": n.get("symbol") or w.get("symbol"), "name": n.get("name") or w.get("name"), "sector": n.get("sector"), "mcap": n.get("mcap"),
                    "kind": kind, "badge": {"call": "Buy candidate", "watch": "Watchlist", "exploratory": "Exploratory"}[kind], "also": "Also an exploratory idea, paper only" if x and kind == "watch" else None,
                    "thesis": t, "chance": ch, "confidence": conf, "weight": wt, "wait": wait_n, "why": ("On the paper list: " + clean(x["trigger"]).lower() if kind == "exploratory" else f"Passed every check on {day(sel['as_of'])}" if kind == "call" else f"Passed the {day(sel['as_of'], False)} screen: " + ("priced for less growth than it has delivered" if w.get("setup", "").startswith("valuation") else clean(w.get("setup", "")).lower())) + ".",
                    "todo": f"Nothing to do today. Wait for {cat_name(c['kind']).lower()} on {day(c['event_date'], False)}." if c else "Nothing to do today. No date to wait for yet.", "next": f"{cat_name(c['kind'])}, {dated(c['event_date'])}" if c else None, "missing": miss,
                    "wrong": clean((x or {}).get("what_would_invalidate") or w.get("invalidate") or WATCH_WRONG)})
    out.sort(key=lambda c: ({"call": 0, "watch": 1, "exploratory": 2}[c["kind"]], len(c["missing"])))
    return out


def avoid(sel, nm):
    out = []
    for a in sel.get("avoid", []):
        ok = any(r.startswith("Verified") for r in a["reasons"])
        out.append({"isin": a["isin"], "symbol": a["symbol"], "name": nm.get(a["isin"], {}).get("name", a["name"]), "verified": ok,
                    "label": "Verified problem" if ok else "Not checked by a person yet"})
    return sorted(out, key=lambda a: not a["verified"])


BOILER = re.compile(r"^.{2,90}?\s(?:has informed the Exchange|has submitted to the Exchange|has submitted the Exchange|informed the Exchange)\s*(?:regarding|about|that|of)?[,:]?\s*(?:the|a copy of)?\s*['\"]?", re.I)


RISE = re.compile(r"\b(?:ris(?:e|es|ing)|rose|surg\w+|jump\w*|climb\w*|gain\w*|spik\w+|soar\w*|ralli\w*|rally|higher|hik\w+|rais\w+|up|strengthen\w*|strong|accelerat\w+|high)\b", re.I)
DROP = re.compile(r"\b(?:fall\w*|fell|drop\w*|slip\w*|slid\w*|slump\w*|eas(?:e|es|ed|ing)|cut\w*|lower\w*|declin\w+|down|weak\w*|plung\w+|sink\w*|low|cool\w*)\b", re.I)


def headline_sign(text, span):
    """+1 / -1 when the words beside the driver's own name say it rose or fell; 0 when they do not settle it."""
    cuts = [m.span() for m in re.finditer(r"\b(?:as|while|after|amid|but|on|and|despite)\b|[;:,?!]", text)]      # stay inside the driver's own clause
    a = max([e for _, e in cuts if e <= span[0]], default=0)
    near = text[a:min([s for s, _ in cuts if s >= span[1]], default=len(text))]
    up, down = bool(RISE.search(near)), bool(DROP.search(near))
    return up - down


def news(con, mv, lists, nm, limit=80):
    """Last 7 days: filings and headlines about listed names, plus headlines on drivers that are moving or have no price of their own."""
    from live_news import ROUTINE, driver_match
    since = (now() - timedelta(days=7)).isoformat()
    live = {d for d, m in mv.items() if abs(m["z"]) >= LEAN} | set(OTHER_DRIVERS)
    links, mag = {}, {(r["driver"], r["sector"]): r["magnitude"] for r in rules(con)}
    for r in rows(con, """SELECT l.news_id, l.driver, l.rule_sector, l.direction, l.isin FROM news_link l JOIN news_item n USING (news_id) WHERE n.announced_at >= ?""", since):
        links.setdefault(r["news_id"], []).append(r)
    out, seen = [], set()
    for n in rows(con, "SELECT news_id, announced_at, source, source_type, source_url, headline, isin, event_type FROM news_item n WHERE announced_at >= ? AND NOT (n.source_type = 'press' AND (n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%')) ORDER BY announced_at DESC", since):
        ln, head = links.get(n["news_id"], []), n["headline"] or ""
        mine = [i for i in dict.fromkeys([n["isin"], *(x["isin"] for x in ln)]) if i in lists]
        # older links may come from an earlier version of the keyword rules: ask the current one again
        hit = {d: m for d in {x["driver"] for x in ln} - {None} for m in [driver_match(d, head)] if m}
        hit = hit if live & set(hit) else {}
        drv = sorted((x for x in ln if x["driver"] in hit and x["rule_sector"]), key=lambda x: -(mag.get((x["driver"], x["rule_sector"])) or 0))
        official = n["source_type"] != "press"
        routine = bool(official and (ROUTINE.search(head) or ROUTINE.search(n["event_type"] or "")))
        reg = n["source_type"] not in ("press", "exchange") and not mine and not drv
        if not (mine or drv or reg) or (head, n["isin"]) in seen:
            continue
        seen.add((head, n["isin"]))
        side = {}
        for x in drv:                              # a stored direction means 'if the driver rises', so the headline has to say which way it went
            e = {"positive": 1, "negative": -1}.get(x["direction"], 0) * headline_sign(head, hit[x["driver"]].span())
            side.setdefault(SECTORS.get(x["rule_sector"], clean(x["rule_sector"])), []).append(e)
        tags = []
        for word, want in (("Positive", 1), ("Negative", -1)):
            secs = [k for k, v in side.items() if sum(v) and (sum(v) > 0) == (want > 0)][:2]
            if secs:
                tags.append({"tone": "good" if want > 0 else "bad", "text": f"{word} for {joined(secs)}"})
        if drv and not tags:
            tags = [{"tone": "mixed", "text": f"Mixed or unclear for {joined(list(side)[:2])}"}]
        short = BOILER.sub("", head).strip(" '\".") if official else head
        url = n["source_url"] if re.match(r"https?://", n["source_url"] or "") else None
        out.append({"id": n["news_id"], "at": n["announced_at"], "headline": (short[:1].upper() + short[1:]) if len(short) > 8 else head, "url": url,
                    "source": clean(n["source"]).replace("NSE corporate announcements", "Company filing"), "tags": tags,
                    "stocks": [{"isin": i, "symbol": nm[i]["symbol"]} for i in mine if i in nm][:4], "quiet": routine or reg})
    main = [x for x in out if not x["quiet"]][:limit]
    return main + [x for x in out if x["quiet"]][:limit]




def score(con, today):
    """One honest line about closed paper results."""
    a = rows(con, "SELECT symbol, hold, net_after_tax_bp AS net FROM paper_attribution WHERE status = 'closed' AND as_of = (SELECT max(as_of) FROM paper_attribution)")
    x = rows(con, "SELECT l.symbol, o.hold, o.net_after_tax_bp AS net FROM exploratory_outcome o JOIN exploratory_log l USING (idea_id) WHERE o.confounded IS NULL")
    n, won = len(a) + len(x), sum(r["net"] > 0 for r in a + x)
    full = sum(r["hold"] == 20 for r in a + x)
    due = []
    for lane, sql in (("watchlist", "SELECT symbol, entry_ref_date FROM paper_long"), ("exploratory", "SELECT symbol, entry_ref_date FROM exploratory_log")):
        for s, d in con.execute(sql):
            due += [(add_sessions(d, k), lane) for k in (1, 5, 20) if add_sessions(d, k) >= today]
    nxt = min(due) if due else None
    t = f"{n} closed paper outcome{'' if n == 1 else 's'}" if n else "No closed paper outcome yet"
    if n and not full:
        t += f", all measured over short windows. {'None' if not won else won} beat the Nifty 500 after costs"
    elif full >= 20:
        t += f". {won / n:.0%} beat the Nifty 500 after costs"
    return {"text": t + ("." if full >= 20 else ". Too few to judge."), "next": f"Next result due: {nxt[0]:%A} {day(nxt[0].isoformat(), False)} ({nxt[1]}).{' This date carries a ' + shift_risk(nxt[0].isoformat()) + '.' if shift_risk(nxt[0].isoformat()) else ''}" if nxt else None, "n": n}


def status(con, t):
    """Live or not, and only problems a reader should care about. A job counts as missed one hour after its time limit has passed."""
    bad, beat = [], one(con, "SELECT max(beat_at) FROM worker_beat")
    cur, began = one(con, "SELECT current_job FROM worker_beat"), one(con, "SELECT job_started FROM worker_beat")
    if not beat or (t - datetime.fromisoformat(beat)).total_seconds() > 600:
        bad.append("The background engine is not running, so nothing is updating.")
    ran = {r[0]: r for r in con.execute("SELECT job, last_start, fails FROM worker_status")}
    catching = bool(cur and began and (t - datetime.fromisoformat(began)).total_seconds() < 5400 and one(con, "SELECT 1 FROM job_schedule WHERE job = ?", cur))      # a daily job is running and jobs run one at a time: after the laptop slept, the others are next in line, not missed
    late = [] if catching else [j for j, exp, to in con.execute("SELECT job, expected_at, timeout_s FROM job_schedule")
            if j != cur and t > datetime.fromisoformat(exp) + timedelta(seconds=to + 3600) and (j not in ran or ran[j][1] < exp)]
    broken = [j for j, r in ran.items() if (r[2] or 0) >= 3]
    k = len(set(late + broken))
    if k:
        bad.append(f"{k} background update{'s' if k > 1 else ''} missed or failing. Details under Audit.")
    px = one(con, "SELECT max(date) FROM price_daily WHERE kind = 'stock'")
    if not px or (t.date() - date.fromisoformat(px)).days > 4:
        bad.append(f"Stock prices stop at {day(px) if px else 'an unknown date'}.")
    return {"ok": not bad, "problems": bad, "updated": beat, "prices": px and day(px, False)}


def hero(st, sel, pol, cds, cats, nm, today):
    flags = [k for k, f in (pol.get("regime", {}).get("flags") or {}).items() if f["on"]]
    tripped = pol.get("kill_switch", {}).get("tripped")
    mine = [c["isin"] for c in cds]
    res = lambda pick: sorted((e["event_date"], i) for i, es in cats.items() if pick(i) and i in nm for e in es if e["kind"] == "results")
    n = (res(lambda i: i in mine) or res(lambda i: True) or [None])[0]
    nxt = f"Next catalyst: {nm[n[1]]['name']} results, {day(n[0], False)} ({wait(n[0], today)})." if n else "No dated catalyst ahead yet."
    if not st["ok"] and any("not running" in p or "prices stop" in p for p in st["problems"]):
        return {"state": "stale", "title": "No answer today", "text": "The data is out of date. Treat everything below as old until it refreshes.", "next": " ".join(st["problems"])}
    if tripped or flags:
        return {"state": "caution", "title": "Caution", "text": ("The loss limit was reached, so new ideas are paused. " if tripped else "") + "".join(FLAGS.get(f, clean(f)) + ". " for f in flags) + "Stay defensive.", "next": nxt}
    calls = [c for c in cds if c["kind"] == "call"]
    if calls:
        c = calls[0]
        return {"state": "call", "title": f"{len(calls)} opportunit{'y' if len(calls) == 1 else 'ies'}", "text": c["thesis"], "next": f"Wrong if: {c['wrong']}", "card": c,
                "todo": "Read the full picture before deciding anything. Leave at the event, at the stop, or after 20 trading days, whichever comes first."}
    left = (date.fromisoformat(n[0]) - today).days if n and n[1] in mine else 99
    if left <= 10:
        return {"state": "prep", "title": "Prep now", "text": f"{nm[n[1]]['name']} reports results on {day(n[0], False)} ({wait(n[0], today)}).", "next": f"Do nothing now. Review it {'on ' + day((date.fromisoformat(n[0]) - timedelta(days=3)).isoformat(), False) if left > 3 else 'before the results'}."}
    return {"state": "none", "title": "Nothing today", "text": "Stay in the index and liquid fund. No stock passes every check.", "next": nxt}


def changes(con, mv, sel):
    """What is new since the previous screen and the previous trading day."""
    b = con.execute("SELECT as_of, body_json FROM selective_long_screen ORDER BY as_of DESC LIMIT 2").fetchall()
    out = [{"kind": "New" if abs(m["z"]) >= MAJOR else "Cleared", "text": f"{m['say']} {m['size']}" if abs(m["z"]) >= MAJOR else f"{m['short']} is back in its usual range"}
           for m in mv.values() if (abs(m["z"]) >= MAJOR) != (abs(m["before"]) >= MAJOR)]
    since = None
    if len(b) == 2:
        since, old = day(b[1][0], False), json.loads(b[1][1])
        g = lambda o, k: {w["symbol"] for w in o.get(k, [])}
        new, gone = g(sel, "watch") - g(old, "watch"), g(old, "watch") - g(sel, "watch")
        if new:
            out.append({"kind": "New", "text": f"on the watchlist: {joined(sorted(new))}"})
        out += [{"kind": "Dropped", "text": f"{s} {'still qualifies but ranks below the five-name limit' if s in g(sel, 'capped_watch') else 'no longer qualifies'}"} for s in sorted(gone)]
    return {"since": since, "items": out}


def summary(h, cds, av, d):
    """Plain text for a message to friends and family."""
    v = [f"India research, {d.day} {d:%b %Y}", f"{h['title']}. {h['text']} {h['next']}", ""]
    v += [f"{c['name']} ({c['symbol']}): {c['badge']}. {c['next'] or 'No date yet'}. No action today." for c in cds]
    return "\n".join(v + ["", "Avoid for now: " + ", ".join(a["name"] for a in av) + ".", "Research only. Not investment advice."])


def today(con):
    t = now()
    d = t.date()
    sel, exp, pol, nm, cats = body(con, "selective_long_screen"), body(con, "exploratory_screen"), body(con, "policy_state"), names(con), catalysts(con, d)
    mv, rl, (ix, when) = moves(con, d), rules(con), index_moves(con)
    cds = cards(con, sel, exp, nm, cats, d)
    st = status(con, t)
    flags = [k for k, f in (pol.get("regime", {}).get("flags") or {}).items() if f["on"]]
    vix = ix.get("INDIA VIX", (0, 0, 0))[2]
    lists = {c["isin"] for c in cds} | {a["isin"] for a in sel.get("avoid", [])}
    live = when[:10] == d.isoformat()
    h, av = hero(st, sel, pol, cds, cats, nm, d), avoid(sel, nm)
    fl = pol.get("regime", {}).get("flags") or {}
    hi, trend = fl.get("India VIX above 20", {}), fl.get("Nifty 500 below 200-day average", {})
    risk = "Risk off" if hi.get("on") or trend.get("on") else "Risk on" if trend.get("on") is False else "Trend not known"
    fii = fl.get("FII 20-day net selling above Rs 20,000 cr", {})
    wait_fii = re.search(r"(\d+) of (\d+)", fii.get("note") or "")
    regime = [{"dot": "bad" if trend.get("on") else "good", "text": f"Nifty 500 {abs(trend['value']) * 100:.1f}% {'above' if trend['value'] >= 0 else 'below'} its 200-day average"} if trend.get("value") is not None else None,
              {"dot": "mid" if fii.get("on") is None else "bad" if fii["on"] else "good", "text": f"Foreign flows: {int(wait_fii[2]) - int(wait_fii[1])} more sessions needed" if wait_fii else "Foreign funds selling heavily" if fii.get("on") else "Foreign flows normal"},
              {"dot": "bad" if risk == "Risk off" else "good", "text": risk}]
    out = {"at": t.isoformat(timespec="seconds"), "day": d.isoformat(), "status": st, "hero": h, "regime": [r for r in regime if r], "changes": changes(con, mv, sel), "summary": summary(h, cds[:5], av, d),
           "close": "Live from the exchange" if live and len(when) > 10 else f"At the close on {date.fromisoformat(when[:10]):%A} {day(when, False)}",
           "macro": macro(con, mv, ix, when), "meaning": meaning(con, mv, rl, flags, vix), "cards": cds[:5], "more": max(0, len(cds) - 5),
           "avoid": av, "news": news(con, mv, lists, nm), "score": score(con, d), "news_rate": __import__("explore").news_rate(con), "screened": sel.get("as_of") and day(sel["as_of"])}
    assert_plain(out)
    return out


def sector(con, key):
    if key not in SECTORS:
        raise KeyError(key)
    mv, rl, nm = moves(con, now().date()), rules(con), names(con)
    tone, why, r, m = push(key, mv, rl)
    act = [(x, mv.get(x["driver"])) for x in rl if x["sector"] == key]
    links = [{"text": f"{DRIVERS[x['driver']][2] if x['driver'] in DRIVERS else OTHER_DRIVERS.get(x['driver'], clean(x['driver']))}".capitalize().replace("Us yields", "US yields").replace("Rbi", "RBI").replace("Gst", "GST") + f" up usually {'helps' if x['direction'] == 'positive' else 'hurts' if x['direction'] == 'negative' else 'cuts both ways'}",
              "why": clean(x["channel"]), "ok": bool(x["disclosure"]), "label": "Backed by company filings" if x["disclosure"] else "Expected link, not proven", "now": bool(q and abs(q["z"]) >= LEAN)} for x, q in act]
    mem = [i for (i,) in con.execute("SELECT isin FROM sector_member WHERE rule_sector = ?", (key,)) if i in nm]
    ex = {}
    for e in RELEVANT.get(r["driver"], ()) if r else ():
        for i, v in con.execute("SELECT isin_or_sector, max(estimate) FROM exposure_estimate WHERE exposure_id = ? AND basis = 'bottom_up' GROUP BY 1", (e,)):
            if i in mem and v > ex.get(i, (0,))[0]:
                ex[i] = (v, e)
    top = sorted(mem, key=lambda i: (-ex.get(i, (0,))[0], -nm[i]["cr"]))[:3]
    base = "No link is moving enough today to look up past cases."
    if r:
        base = f"Today's move in {m['short']} is smaller than the moves we have measured, so there is no base rate for it."
        if abs(m["z"]) >= MAJOR:
            vx = [v for _, v in closes(con, "INDIAVIX", 251)]
            regime = "vix_high" if vx[-1] > sorted(vx[:-1])[len(vx[:-1]) // 2] else "vix_low"
            s = DRIVERS[r["driver"]][0].replace("_ECB", "")
            q = rows(con, "SELECT n, mean_bp, pct_up FROM analog_summary WHERE driver_series = ? AND sign = ? AND size_bucket = ? AND vix_regime = ? AND k = 5 AND n >= 8 AND ',' || rule_sectors || ',' LIKE ? ORDER BY n DESC LIMIT 1",
                     s, m["sign"], "3+" if abs(m["z"]) >= 3 else "2-3", regime, f"%,{key},%")
            base = (f"After {q[0]['n']} similar past moves, the sector beat the Nifty 50 over five days {q[0]['pct_up']:.0f}% of the time, by {q[0]['mean_bp'] / 100:+.1f}% on average. History, not a tested signal."
                    if q else "Fewer than 8 similar past moves, so there is no base rate worth showing.")
    out = {"name": SECTORS[key], "tone": tone, "why": why, "links": links, "base": base, "count": len(mem),
           "stocks": [{**{k: nm[i][k] for k in ("isin", "symbol", "name", "mcap")}, "note": exposure_text(ex[i][1], ex[i][0]) if i in ex else None} for i in top]}
    assert_plain(out)
    return out


def exposure_text(eid, v):
    if v > 1.5:
        return re.sub(r"\{p\} of (the parent company's )?revenue", f"{v:.1f} times the parent company's own revenue", EXPOSURE[eid])
    return EXPOSURE[eid].format(p=pct(v, 1 if 0 < v < 0.1 else 0))


def quote_of(dq):
    """'...; quotes: p288: text | p253: text' -> [(page, text)]"""
    tail = (dq or "").split("quotes:", 1)
    return [(int(p), q.strip()) for p, q in re.findall(r"p(\d+): (.*?)(?= \| p\d+: |$)", tail[1])][:2] if len(tail) == 2 else []


def stock(con, isin):
    nm = names(con)
    if isin not in nm:
        raise KeyError(isin)
    from core.compliance import is_restricted
    n, d = nm[isin], now().date()
    sel, exp, cats = body(con, "selective_long_screen"), body(con, "exploratory_screen"), catalysts(con, d)
    cds = {c["isin"]: c for c in cards(con, sel, exp, nm, cats, d)}
    av = next((a for a in sel.get("avoid", []) if a["isin"] == isin), None)
    v = (rows(con, "SELECT pe, peer_pe, implied_g_12, sales_cagr_5y, pe_check, price, price_date FROM valuation_snapshot WHERE isin = ?", isin) or [{}])[0]
    px = [(a, round(b, 2)) for a, b in closes(con, isin, 260)]
    first = px[0][0] if px else "9999"
    dots = [{"day": a, "label": "Results"} for (a,) in con.execute("""SELECT DISTINCT e.effective_at FROM event e JOIN event_reaction r USING (event_id) WHERE r.isin_or_sector = ? AND e.event_type = 'results' AND e.effective_at >= ? ORDER BY 1""", (isin, first))]
    val = []
    if v.get("pe") and v.get("peer_pe"):
        gap = v["pe"] / v["peer_pe"] - 1
        word = "about the same as" if abs(gap) < .1 else ("cheaper than" if gap < 0 else "more expensive than")
        val.append(f"P/E {v['pe']:.1f} against {v['peer_pe']:.1f} for its industry: {word} peers." + (" The P/E disagrees with a second source, so read it with care." if v.get("pe_check") else ""))
    if v.get("implied_g_12") is not None:
        val.append(f"The price assumes cash flow grows about {pct(v['implied_g_12'])} a year for ten years" + (f"; sales grew {pct(v['sales_cagr_5y'])} a year over the last five." if v.get("sales_cagr_5y") is not None else "."))
    exps, seen = [], set()
    for e in rows(con, "SELECT exposure_id, term, estimate, data_quality, verification, source_url FROM exposure_estimate WHERE isin_or_sector = ? AND basis = 'bottom_up' ORDER BY announced_at DESC", isin):
        if e["exposure_id"] in EXPOSURE and e["exposure_id"] not in seen and e["estimate"] is not None:
            seen.add(e["exposure_id"])
            exps.append({"text": exposure_text(e["exposure_id"], e["estimate"]), "ok": e["verification"] == "verified", "url": e["source_url"], "size": e["estimate"],
                         "src": [{"page": p, "quote": q} for p, q in quote_of(e["data_quality"])]})
    exps.sort(key=lambda e: -e["size"])
    gaps = []
    for g in rows(con, "SELECT rule, period_prev, period_curr, quote_prev, quote_curr, external_evidence, status, detector_id FROM disclosure_gap WHERE isin = ? ORDER BY period_curr DESC, gap_id DESC LIMIT 12", isin):
        what = {"disappearance": "Stopped giving a figure", "moving_target": "Moved a target", "measure_switch": "Changed how a target is measured", "peer_asymmetry": "Leaves out a figure its peers give"}.get(g["rule"], clean(g["rule"]))
        metric = re.sub(r"^metric: ", "", g["external_evidence"] or "").replace("_", " ").replace("ebitda", "EBITDA").replace("gnpa", "bad loans").replace("nim", "interest margin") if (g["external_evidence"] or "").startswith("metric: ") else ""
        gaps.append({"what": f"{what}{': ' + metric if metric else ''}", "before": month(g["period_prev"]), "now": month(g["period_curr"]), "quote": [clean(g["quote_prev"] or ""), clean(g["quote_curr"] or "")]})
    tier = one(con, "SELECT tier FROM universe_tier WHERE isin = ? ORDER BY as_of DESC LIMIT 1", isin)
    pl = rows(con, "SELECT pct_promoter_shares_pledged AS p, shp_quarter AS q FROM pledge_snapshot WHERE isin = ? ORDER BY announced_at DESC LIMIT 1", isin)
    blind = not one(con, "SELECT 1 FROM news_item WHERE isin = ? AND source_type = 'exchange' LIMIT 1", isin)
    facts = [{"k": "Liquidity", "v": {1: "High", 2: "Good"}.get(tier, "Low: hard to trade in size")},
             {"k": "Compliance", "v": "Needs compliance clearance before any real trade" if is_restricted(isin, d.isoformat()) else "Cleared on your list"},
             {"k": "Promoter shares pledged", "v": f"{pl[0]['p']:.1f}% at {day(pl[0]['q'])}" if pl and pl[0]["p"] is not None else "Not known: the exchange has no record, which is not the same as zero"}]
    if blind:
        facts.append({"k": "News", "v": "Not scannable: we receive no exchange filings for this company, so silence is not good news"})
    c = cds.get(isin)
    w = next((w for k in ("calls", "watch", "capped_watch") for w in sel.get(k, []) if w["isin"] == isin), {})
    out = {**{k: n[k] for k in ("isin", "symbol", "name", "sector", "mcap")}, "card": c, "checks": [{"item": clean(k["item"]), "ok": bool(k["ok"])} for k in w.get("checks", [])], "prices": px, "dots": dots,
           "events": [{"day": e["event_date"], "text": f"{cat_name(e['kind'])}, {dated(e['event_date'])}", "url": e["source_url"]} for e in cats.get(isin, [])][:4],
           "valuation": val, "exposures": exps, "gaps": gaps, "facts": facts,
           "avoid": av and {"reasons": [clean(r) for r in av["reasons"]], "verified": any(r.startswith("Verified") for r in av["reasons"]),
                            "evidence": [{"what": clean(g["kind"]) + (f": {clean(g['metric']).lower()}" if g.get("metric") else ""), "note": clean(g.get("why")) if g.get("why") else None, "ok": g.get("label") in ("verified", "real"),
                                          "sides": [{"when": g[s]["period"] if not re.fullmatch(r"\d{4}-\d{2}", g[s]["period"] or "") else month(g[s]["period"]), "quote": clean(g[s]["quote"]), "url": (g[s].get("call") or {}).get("url"), "day": (g[s].get("call") or {}).get("call_date")} for s in ("before", "now") if g.get(s)]} for g in sorted(av.get("evidence", []), key=lambda g: g.get("label") not in ("verified", "real"))]},
           "wrong": c["wrong"] if c else "Their next results and calls give the missing figures again, or growth catches up with what the price assumes." if av else "We hold no view on this stock, so there is nothing to disprove.",
           "counter": clean((next((i for i in exp.get("ideas", []) if i["isin"] == isin), {}) or {}).get("reviewer_note") or "") or None,
           "sources": ["Prices: Yahoo daily closes, adjusted (vendor)", "P/E and growth: Screener, restated figures (not checked against filings)", "Cost and currency shares: the company's own annual report, page quoted", "Calls: transcripts filed with the exchange"]}
    assert_plain(out)
    return out


def graduation(con):
    if not one(con, "SELECT 1 FROM sqlite_master WHERE name = 'graduation_state'"):
        return {"checks": [], "note": "Not computed yet.", "met": 0, "total": 0}
    g = body(con, "graduation_state")
    assert_plain(g, skip=("section",))
    return g


STOP = set("a an the what did does do say said says saying about on of for in to is are was were and or how has have had which who when why their its it they tell me any show find with by from at this that companies company".split())


def ask(q, nm):
    """('what did TCS say about margins') -> ('margins', 'TCS'). Quoted phrases stay whole."""
    sym_of = {n["symbol"].upper(): n["symbol"] for n in nm.values() if n["symbol"]}
    sym, keep = None, []
    for w in re.findall(r'"[^"]+"|[\w&%.-]+', q):
        w2 = w.strip(".-")
        if sym is None and w2.upper() in sym_of and (w2.isupper() or len(sym_of) and w2.lower() not in STOP and len(w2) > 4):
            sym = sym_of[w2.upper()]
        elif w2 and w2.lower() not in STOP:
            keep.append(w2)
    return " ".join(keep), sym


def _selftest():
    n = {"a": {"symbol": "TCS"}, "b": {"symbol": "INFY"}}
    assert ask("what did TCS say about margins", n) == ("margins", "TCS") and ask("rare earth magnets", n) == ("rare earth magnets", None)
    for bad in ("BU.fx_cost_share", "tier 3", "rule_sectors", "fx_cost_share", "compliance restricted"):
        try:
            assert_plain({"x": [{"y": bad}]})
        except AssertionError:
            continue
        raise RuntimeError(bad)
    assert_plain({"url": "https://a/b_c", "x": "Q4FY26 call"})
    assert "%" not in chance("watch", {})[0] and "no proven edge" in chance("exploratory", {})[0] and "n=12" in chance("call", {"measured": {"hit": .68, "n": 12, "test": 9}})[0]
    assert chance("watch", {"setup": "post-results overreaction"})[0] == "Tested, no edge found"
    assert clean("2 disclosure gap(s), e.g. 'metric: order_book'; see verification_2026-12-15.md") == "2 disclosure gaps, e.g. order book; see"
    assert exposure_text("BU.fx_cost_share", 0.42) == "Spends 42% of the parent company's revenue in foreign currency" and "5.6 times" in exposure_text("BU.fx_cost_share", 5.59)
    assert headline_sign("Brent surges 5.5% in two sessions", (0, 5)) == 1 and headline_sign("as crude prices fall again", (3, 8)) == -1 and headline_sign("Fed and gold: what next", (8, 12)) == 0
    assert headline_sign("Gold poised for second weekly fall as Fed rate concerns loom", (39, 47)) == 0      # gold fell, not rates
    assert quote_of("x; quotes: p288: Fuel 377 | p253: Revenue 9")== [(288, "Fuel 377"), (253, "Revenue 9")]
    assert add_sessions("2026-12-18", 1) == date(2026, 12, 21) and add_sessions("2026-12-16", 5) == date(2026, 12, 23)
    ch = [0.01 * (-1) ** i for i in range(251)] + [0.05]
    assert robust_z(ch) > 2 and abs(robust_z(ch[:-1] + [0.0])) < 1
    ok = {"ok": True, "problems": []}
    flag = {"regime": {"flags": {"India VIX above 20": {"on": True}}}}
    assert hero(ok, {}, {}, [], {}, {}, date(2026, 12, 19))["state"] == "none" and hero(ok, {}, flag, [], {}, {}, date(2026, 12, 19))["state"] == "caution"
    soon = {"a": [{"event_date": "2026-12-27", "kind": "results"}]}
    assert hero(ok, {}, {}, [{"isin": "a", "kind": "watch"}], soon, {"a": {"name": "X"}}, date(2026, 12, 19))["state"] == "prep" and hero(ok, {}, {}, [{"isin": "a", "kind": "watch"}], soon, {"a": {"name": "X"}}, date(2026, 12, 10))["state"] == "none"
    assert hero({"ok": False, "problems": ["The background engine is not running, so"]}, {}, {}, [], {}, {}, date(2026, 12, 19))["state"] == "stale"
    con = sqlite3.connect(":memory:")
    con.executescript("""CREATE TABLE worker_beat (beat_at, current_job, job_started); CREATE TABLE worker_status (job, last_start, fails); CREATE TABLE job_schedule (job, expected_at, timeout_s);
                         CREATE TABLE price_daily (kind, date); INSERT INTO worker_beat VALUES ('2026-12-19T16:59:40+05:30', NULL, NULL); INSERT INTO price_daily VALUES ('stock', '2026-12-18');
                         INSERT INTO worker_status VALUES ('a', '2026-12-19T01:00:00+05:30', 0); INSERT INTO job_schedule VALUES ('a', '2026-12-19T01:00:00+05:30', 600);""")
    t = datetime(2026, 12, 19, 17, 0, tzinfo=IST)
    assert status(con, t)["ok"]
    con.execute("INSERT INTO job_schedule VALUES ('b', '2026-12-19T15:30:00+05:30', 600)"); assert not status(con, t)["ok"]      # 90 min late
    con.execute("UPDATE worker_beat SET current_job = 'news', job_started = '2026-12-19T16:59:00+05:30'"); assert not status(con, t)["ok"]      # the minute-by-minute news job does not excuse it
    con.execute("UPDATE worker_beat SET current_job = 'a'"); assert status(con, t)["ok"]                                          # a daily job does: 'b' is next in line
    con.execute("UPDATE worker_beat SET current_job = NULL")
    con.execute("UPDATE job_schedule SET expected_at = '2026-12-19T16:10:00+05:30' WHERE job = 'b'"); assert status(con, t)["ok"]  # 50 min: not yet
    con.execute("UPDATE price_daily SET date = '2026-12-10'"); assert "prices stop" in status(con, t)["problems"][0]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest()
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    a = sys.argv[1:]
    r = today(c) if not a else sector(c, a[1]) if a[0] == "sector" else graduation(c) if a[0] == "graduation" else stock(c, next(i for i, n in names(c).items() if n["symbol"] == a[0]))
    print(json.dumps(r, ensure_ascii=False, indent=1))
