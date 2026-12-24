"""Which brokerage said what about a share, read from public headlines, with the link to the article that says it.

Sources: The Economic Times' own recommendations feed and Bing News' feed for one company at a time. Only the headline and short summary the feed itself gives are read;
no article is opened, no broker's site is crawled, nothing behind a login is touched. A rating is stored only when the headline names the house and the company together.
Usage: python scripts/broker_views.py daily [names] | reread | selftest
Point in time: published_at is the feed's own stamp, first_seen is ours; nothing here feeds a test or a call.
"""
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"), str(ROOT / "dashboard")) if p not in sys.path]
IST = timezone(timedelta(hours=5, minutes=30))
ET = "https://economictimes.indiatimes.com/markets/stocks/recos/rssfeeds/3053611.cms"
SCHEMA = """CREATE TABLE IF NOT EXISTS broker_view (id INTEGER PRIMARY KEY, isin TEXT NOT NULL, broker TEXT NOT NULL, rating TEXT, wording TEXT, action TEXT, target REAL, headline TEXT NOT NULL, publisher TEXT, url TEXT NOT NULL,
 published_at TEXT, first_seen TEXT NOT NULL, verification TEXT NOT NULL DEFAULT 'unverified', UNIQUE (isin, broker, url));
CREATE INDEX IF NOT EXISTS broker_view_isin ON broker_view (isin, published_at);
CREATE TABLE IF NOT EXISTS broker_check (isin TEXT PRIMARY KEY, at TEXT NOT NULL, found INTEGER NOT NULL);"""
# house -> how headlines spell it, the site where it publishes its own reports (None: clients only)
HIDDEN = re.compile(r"\bHouse Q\b|House Q|House Q", re.I)         # the operator wants no House Q rating or target shown, from any source (2026-12-24)
HOUSES = {"Motilal Oswal": (r"Motilal(?: Oswal)?|MOFSL", "motilaloswal.com"), "Morgan Stanley": (r"Morgan Stanley", None), "Citi": (r"Citi(?:group|bank)?(?! Union)", None), "Goldman Sachs": (r"Goldman(?: Sachs)?", None), "Nuvama": (r"Nuvama", "nuvamawealth.com"),
          "Jefferies": (r"Jefferies", None), "CLSA": (r"CLSA", None), "Kotak Institutional Equities": (r"Kotak Institutional(?: Equities)?|Kotak Equities|KIE|Kotak(?! Mahindra| Bank| Life| AMC| MF| Mutual| Alternate)", "kotaksecurities.com"), "HSBC": (r"HSBC", None), "JPMorgan": (r"JP ?Morgan|J\.P\. ?Morgan", None),
          "UBS": (r"UBS", None), "Nomura": (r"Nomura", None), "Macquarie": (r"Macquarie", None), "Bank of America": (r"BofA|Bank of America", None), "Bernstein": (r"Bernstein", None), "Investec": (r"Investec", None), "Barclays": (r"Barclays", None), "Elara": (r"Elara", None), "Emkay": (r"Emkay", "emkayglobal.com"),
          "ICICI Securities": (r"ICICI Sec(?:urities)?|I-Sec", None), "ICICI Direct": (r"ICICI ?[Dd]irect", "icicidirect.com"), "HDFC Securities": (r"HDFC Sec(?:urities)?|HSL", "hdfcsec.com"), "Axis Securities": (r"Axis Sec(?:urities)?|Axis Direct", "simplehai.axisdirect.in"), "Axis Capital": (r"Axis Capital", None),
          "JM Financial": (r"JM Financial", "jmfl.com"), "Antique": (r"Antique(?: Stock Broking)?", None), "Anand Rathi": (r"Anand Rathi", "rathi.com"), "Geojit": (r"Geojit", "geojit.com"),
          "Mirae Asset Sharekhan": (r"Sharekhan", "sharekhan.com"), "IIFL": (r"IIFL(?: Securities| Capital)?(?! Fin)", "iiflsecurities.com"), "Systematix": (r"Systematix", "systematixgroup.in"), "Equirus": (r"Equirus", None), "Choice": (r"Choice (?:Broking|Institutional|Equity)", "choiceindia.com"),
          "SBI Securities": (r"SBI Sec(?:urities)?|SBICAP", "sbisecurities.in"), "Ventura": (r"Ventura", "ventura1.com"), "BOB Capital": (r"BOBCaps?|BOB Capital", "bobcaps.in"), "Centrum": (r"Centrum", None), "DAM Capital": (r"DAM Capital", None), "Ambit": (r"Ambit", None), "Avendus Spark": (r"Avendus|Spark Capital", None),
          "InCred": (r"InCred", None), "Yes Securities": (r"Yes Sec(?:urities)?", "yesinvest.in"), "LKP": (r"LKP", "lkpsec.com"), "Nirmal Bang": (r"Nirmal Bang", "nirmalbang.com"), "KRChoksey": (r"KR ?Choksey", "krchoksey.com"), "Monarch Networth": (r"Monarch", None), "Religare": (r"Religare", "religareonline.com"),
          "Bajaj Broking": (r"Bajaj Broking", "bajajbroking.in"), "Phillip Capital": (r"Phillip ?Capital", None), "Dolat Capital": (r"Dolat", None), "Asit C Mehta": (r"Asit C ?Mehta", None), "Angel One": (r"Angel One", "angelone.in"), "Deutsche Bank": (r"Deutsche", None), "Haitong": (r"Haitong", None)}
RX = {b: re.compile(rf"\b(?:{r})(?![A-Za-z])") for b, (r, _) in HOUSES.items()}
RATE = {"Buy": r"strong buy|top buy|top pick|buy|accumulate|add|outperform|high[- ]perform|overweight|bullish", "Hold": r"hold|neutral|equal[- ]?weight|market ?perform|in[- ]line", "Sell": r"sell|reduce(?=['\"’”]?\s*(?:rating|on|call|stance)\b|['\"’”])|(?<=to )reduce(?=\s*(?:[;,.]|$))|underperform|underweight|bearish"}
WORD = re.compile("|".join(f"(?P<{k}>\\b(?:{v})\\b)" for k, v in RATE.items()), re.I)
ACT = [("Started covering", r"initiat(?!ive)|starts? cover|begins? cover"), ("Raised its rating", r"upgrad(?!\w*\s+(?:its |the )?(?:earnings|outlook|estimates?|target|EPS|forecast|price))"), ("Cut its rating", r"downgrad(?!\w*\s+(?:its |the )?(?:earnings|outlook|estimates?|target|EPS|forecast|price))"), ("Raised its target", r"(rais|hik|lift|increas|bump)\w*[^;]{0,40}(target|TP\b)|target[^;]{0,25}(raised|hiked|lifted)"),
       ("Cut its target", r"(cut|trim|reduc|lower|slash)\w*[^;]{0,40}(target|TP\b)|target[^;]{0,25}(cut|trimmed|reduced|lowered|slashed)"), ("Revised its target", r"revis\w*[^;]{0,30}target|new target"), ("Kept its view", r"maintain|retain|reiterat|remain|keeps?\b|stays?\b|reaffirm"), ("Named it a pick", r"\b(?:top|preferred|best|\d+)[^;]{0,20}(?:picks?|bets?|stocks)\b|\bpicks\b"), ("Sees upside", r"\bsees?\b[^;]{0,40}(?:upside|rally|gains?)")]
IDLE = re.compile(r"\b(?:buy|sell|hold)\s*(?:,|/)?\s*(?:buy|sell|hold)?,?\s*(?:or|and|/)\s*(?:buy|sell|hold)\b\s*[:?-]?|should (?:you|investors)[^?;]*\??|stocks? to (?:buy|sell|watch)[^:;]*:?|time to (?:buy|sell)[^?;]*\??", re.I)
LISTED = re.compile(r"\b[Oo]n\s+(?:[A-Z@][\w&'.@-]*(?:\s+[A-Z@][\w&'.@-]*)*\s*,\s*)*(?:and\s+)?$")      # '... bullish on Muthoot, IIFL': a house named as a share, not as the one who speaks
OBJECT = re.compile(r"\b(?:on|for|of|in|upgrades?|downgrades?|upgraded|downgraded|covering)\s+(?:shares of\s+)?@@|@@\s+(?:shares?|stock|target)\b", re.I)      # a listed broker counts as the share only where the words make it one
SPEAKS = re.compile(r"\s+(?:Capital\s+|Securities\s+)?(?:has\s+|have\s+|also\s+)?(?:rais|hik|cut|trim|slash|maintain|retain|recommend|initiat|upgrad|downgrad|see|reiterat|say|remain|keep|assign|suggest)", re.I)
RUPEES = r"(?:Rs\.?|₹|INR)\s*[\d,]+(?:\.\d+)?"
PAST = re.compile(rf"\b(?:from|versus|vs\.?|against)\s+(?:an?\s+|its\s+|the\s+)?(?:earlier\s+|previous\s+)?(?:target\s+(?:price\s+)?of\s+)?(?:{RUPEES}|['\"‘“]?\b(?:strong buy|buy|accumulate|add|outperform|overweight|hold|neutral|equal[- ]?weight|sell|reduce|underperform|underweight)\b['\"’”]?(?:\s+(?:rating|call)\b)?)(?:\s+(?:earlier|previously)\b)?"
                  rf"|\bby\s+{RUPEES}|\b(?:current\s+(?:market\s+)?price|market\s+price|CMP|closing\s+price|(?:last|previous)\s+close|trading\s+at)\s*(?:of|at|:)?\s*{RUPEES}", re.I)      # what it was before, and today's price: neither is the new view
ELSE = re.compile(r"\b[Tt]arget(?:\s+[Pp]rice)?s?\s+(?:on|for|of)\s+(?:the\s+)?(?!@@|Rs|INR)(?:shares\s+of\s+(?!@@))?[A-Z]")
AIM = re.compile(rf"target(?:\s+price)?(?:\s+(?!Rs|INR)[\w'’&.-]+){{0,6}}?\s+(?:to|of|at)\s+(?:Rs\.?|₹|INR)\s*(\d[\d,]*(?:\.\d+)?)", re.I)
RAW = ROOT / "data/raw/broker_feeds"
TARGET = re.compile(r"(?:Rs\.?|₹|INR)\s*(\d[\d,]*(?:\.\d+)?)(?![\d,]|\s*(?:cr|crore|lakh|bn|billion|per cent|%))", re.I)
NICK = {"M&M": "M&M|Mahindra & Mahindra|Mahindra and Mahindra", "LT": "L&T|Larsen(?: & Toubro)?", "RELIANCE": "RIL|Reliance Industries", "HINDUNILVR": "HUL|Hindustan Unilever", "SBIN": "SBI(?! Life| Card| Sec)|State Bank of India", "INDIGO": "IndiGo|InterGlobe", "ETERNAL": "Zomato|Eternal", "PAYTM": "Paytm|One 97", "NYKAA": "Nykaa",
        "DMART": "DMart|Avenue Supermarts", "POLICYBZR": "PB Fintech|Policybazaar", "HAL": "HAL|Hindustan Aeronautics", "BEL": "BEL|Bharat Electronics", "BHEL": "BHEL", "TMPV": "Tata Motors(?! CV)|Tata Motors PV|TMPV", "TMCV": "Tata Motors CV|TMCV|Tata Motors Commercial", "BAJAJ-AUTO": "Bajaj Auto", "HEROMOTOCO": "Hero Moto(?:Corp)?",
        "EICHERMOT": "Eicher(?: Motors)?", "MARUTI": "Maruti(?: Suzuki)?", "HYUNDAI": "Hyundai(?: Motor)?", "ADANIPORTS": "Adani Ports", "MOTHERSON": "(?:Samvardhana )?Motherson(?! Sumi Wiring)", "BHARTIARTL": "Bharti Airtel|Airtel", "DRREDDY": "Dr\\.? Reddy", "KOTAKBANK": "Kotak (?:Mahindra )?Bank", "ICICIBANK": "ICICI Bank", "LTM": "LTIMindtree|LTM"}
PLAIN = {"indian", "global", "national", "general", "power", "central", "united", "premier", "blue", "star", "page", "action", "bank", "state", "great", "union", "south", "sun", "home", "life", "india", "bharat", "hindustan", "tata", "adani", "bajaj", "aditya", "reliance", "jindal", "godrej", "birla", "max", "motherson", "gujarat", "city", "asian",
         "apollo", "torrent", "piramal", "poly", "supreme", "prestige", "triveni", "welspun", "navin", "schneider", "siemens", "kotak", "motilal", "nippon", "angel", "anand", "choice", "sbi", "hdfc", "icici", "axis", "larsen", "international", "credit", "dalmia", "shree", "century", "sumitomo", "clean", "computer", "five", "firstsource"}


def short(name):
    s = re.sub(r"\((?:India|I)\)|\b(limited|ltd\.?|company|co\.|corporation(?= ltd| limited))\b", " ", name or "", flags=re.I)
    return " ".join(re.sub(r"[.,()]+", " ", s).split())


def spelled(names):
    """isin -> pattern that finds the company in a headline: its full name, and shorter forms while they still belong to one company only."""
    sh = {i: short(n) for i, (_, n) in names.items()}
    out = {}
    for i, (sym, _) in names.items():
        w = sh[i].split()
        forms = {sh[i]}
        for k in range(len(w) - 1, 0, -1):
            f = " ".join(w[:k])
            if sum((o + " ").lower().startswith(f.lower() + " ") for o in sh.values()) > 1 or (k == 1 and (len(f) < 5 or f.lower() in PLAIN)):
                break
            forms.add(f)
        L = [re.escape(f).replace(r"\ ", r"\s+") for f in sorted(forms, key=len, reverse=True)] + ([NICK[sym]] if sym in NICK else []) + ([re.escape(sym)] if len(sym) >= 4 and sym.isalpha() else [])
        out[i] = re.compile(rf"(?<![A-Za-z&])(?:{'|'.join(L)})(?![A-Za-z])")
    return out


def parse(headline, me, more="", price=None):
    """[(house, rating, wording, action, target)] for one company in one headline. Only a part of the headline that names the company counts; a house in another part is not credited with a view on it."""
    if not me.search(headline):
        return []
    cut = r"\s*;\s*|\s+\|\s+|,?\s+(?:while|whereas|but)\s+"
    segs = [s for s in re.split(cut, headline) if s]
    mine = [(s, False) for s in segs if me.search(s)] or [(headline, False)]
    mine += [(s, True) for s in re.split(cut + r"|(?<=[a-z%)])[.?!]\s+|(?<=\d)[.?!]\s+(?=[A-Z])", more or "") if s and me.search(s)]      # the feed's own summary, one clause at a time
    out = {}
    for s, summary in mine:
        if HIDDEN.search(s):                                                    # a clause with House Q in it is never read, so its view cannot land under another house
            continue
        t = PAST.sub(" ", IDLE.sub(" ", me.sub(" @@ ", s)))                                    # the company's own name may hold a house's name ('Kotak Bank')
        hs = sorted((m.start(), b) for b, r in RX.items() if (m := r.search(t)) and (not LISTED.search(t[:m.start()]) or SPEAKS.match(t[m.end():])))
        if not hs or summary and len(hs) > 1 or not OBJECT.search(t) and any(r.search(m.group(0)) for r in RX.values() for m in me.finditer(s)):
            continue
        if len(hs) > 1 and re.search(r"\bon\s+(?!@@)[A-Z]", t):                  # two houses, two companies, one clause: keep only the house whose words hold this company
            ends = [a for a, _ in hs[1:]] + [len(t)]
            hs = [(a, b) for (a, b), e in zip(hs, ends) if "@@" in t[a:e]]
            if len(hs) != 1:
                continue
        words = [(m.start(), m.lastgroup, m.group(0).lower()) for m in WORD.finditer(t)]
        tg = [float(x.replace(",", "")) for x in TARGET.findall(t)] if re.search(r"target|\bTP\b", t, re.I) else []
        if re.search(rf"\brespectively\b|{RUPEES}\s*(?:and|&|/)\s*{RUPEES}", t, re.I) or ELSE.search(t):      # several shares' targets in one clause, or a target on another share: no figure rather than a wrong one
            tg = []
        if len(set(tg)) > 1:
            tg = [float(x.replace(",", "")) for x in AIM.findall(t)]
        tg = [x for x in dict.fromkeys(tg) if not price or .3 * price < x < 4 * price]
        act = next((a for a, r in ACT if re.search(r, t, re.I)), None)
        many = len([1 for _ in re.finditer(r"@@", t)]) == 0
        for n, (at, b) in enumerate(hs):
            end = hs[n + 1][0] if n + 1 < len(hs) else len(t)
            own = [w for w in words if at <= w[0] < end] or (words if len(hs) == 1 else [])
            kinds = {w[1] for w in own}
            w = own[0] if len(kinds) == 1 else None
            v = (b, w and w[1], w and w[2], None if many else act, tg[0] if len(tg) == 1 and len(hs) == 1 else None)
            o = out.get(b)
            out[b] = v if not o else (b, *(o[1:3] if o[1] else v[1:3]), o[3] if o[3] not in (None, "Kept its view", "Sees upside", "Named it a pick") else v[3] or o[3], o[4] or v[4])
    return list(out.values())


def clean(v):
    """A target or rating that a price story mentions in passing is not a view: keep rows that say something."""
    return v[1] or v[3] or v[4]


def names_of(con):
    return {i: (s, n) for i, n, s in con.execute("""SELECT e.isin, e.name_current, a.alias FROM entity e JOIN entity_alias a ON a.isin = e.isin AND a.alias_type = 'nse_symbol' WHERE e.isin LIKE 'IN%'""")}


def query(sym, name):
    n = short(name)
    n = {"INDIGO": "IndiGo", "ETERNAL": "Eternal Zomato", "M&M": "Mahindra & Mahindra", "TMPV": "Tata Motors"}.get(sym, " ".join(n.split()[:3]))
    return [f"https://www.bing.com/news/search?q={quote_plus(q)}&format=rss&mkt=en-IN" for q in (f'"{n}" target price brokerage', f'"{n}" buy sell hold rating')]


def daily(con, count=45):
    import markets as M
    con.executescript(SCHEMA)
    nm = names_of(con)
    pats, now = spelled(nm), lambda: datetime.now(IST).isoformat(timespec="seconds")
    px = dict(con.execute("SELECT isin, price FROM valuation_snapshot WHERE price > 0"))
    add, seen, raw = [], 0, []
    for r in M.feed(ET, "The Economic Times", 60):
        seen += 1
        raw.append({"isin": None, **r})
        for i, p in pats.items():
            add += [(i, *v, r["headline"], r["source"], r["url"], r["at"], now()) for v in parse(r["headline"], p, r["more"], px.get(i)) if clean(v)]
    order = [r[0] for r in con.execute("""SELECT v.isin FROM valuation_snapshot v LEFT JOIN broker_check b ON b.isin = v.isin ORDER BY coalesce(b.at, ''), v.mcap_cr DESC""") if r[0] in nm][:count]
    done = []
    for i in order:
        n = 0
        for u in query(*nm[i]):
            for r in M.feed(u, None, 60):
                raw.append({"isin": i, **r})
                L = [v for v in parse(r["headline"], pats[i], r["more"], px.get(i)) if clean(v)]
                n += len(L)
                add += [(i, *v, r["headline"], r["source"], r["url"], r["at"], now()) for v in L]
            time.sleep(1.2)
        done.append((i, now(), n))
    RAW.mkdir(parents=True, exist_ok=True)                                    # what the feeds said, so a better reader can go over it again
    with open(RAW / f"{now()[:10]}.jsonl", "a", encoding="utf-8") as f:
        f.writelines(json.dumps(x, ensure_ascii=False, default=str) + "\n" for x in raw)
    before = con.execute("SELECT count(*) FROM broker_view").fetchone()[0]
    with con:
        con.executemany("INSERT OR IGNORE INTO broker_view (isin, broker, rating, wording, action, target, headline, publisher, url, published_at, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)", add)
        con.executemany("INSERT OR REPLACE INTO broker_check VALUES (?,?,?)", done)
    return {"feed items": seen, "names checked": len(done), "views found": len(add), "new": con.execute("SELECT count(*) FROM broker_view").fetchone()[0] - before}


def reread(con):
    """Go over the saved feeds with today's reader and correct the stored rows. Nothing is deleted: a row that says nothing any more is blanked, and the pages skip it."""
    import csv
    import corrections as C
    nm = names_of(con)
    pats, px, new = spelled(nm), dict(con.execute("SELECT isin, price FROM valuation_snapshot WHERE price > 0")), {}
    old = {(i, b, u): (k, tuple(v)) for k, i, b, u, *v in con.execute("SELECT id, isin, broker, url, rating, wording, action, target FROM broker_view")}
    want, read = {}, set()
    for i, _, u in old:
        want.setdefault(u, set()).add(i)
    for f in sorted(RAW.glob("*.jsonl")):
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            for i in want.get(r["url"], ()):
                if i in pats and r["isin"] in (None, i):
                    read.add((i, r["url"]))
                    for v in parse(r["headline"], pats[i], r.get("more") or "", px.get(i)):
                        if clean(v):
                            new.setdefault((i, v[0], r["url"]), v[1:])
    diff = [(k, old[k][0], old[k][1], new.get(k, (None,) * 4)) for k in old if (k[0], k[2]) in read and old[k][1] != tuple(new.get(k, (None,) * 4))]
    if not diff:
        return {"read again": len(read), "changed": 0}
    out = ROOT / f"data/backups/broker_view_before_reread_{datetime.now(IST):%Y-%m-%d_%H%M%S}.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "isin", "broker", "url", "rating", "wording", "action", "target"])
        w.writerows([k, *key, *was] for key, k, was, _ in diff)
    with con:
        con.executemany("UPDATE broker_view SET rating = ?, wording = ?, action = ?, target = ? WHERE id = ?", [(*now, k) for _, k, _, now in diff])
        C.record(con, "broker_view", "update", len(diff), "Headline reader corrected: 'Reduce' ratings, 'raised to X from Y' targets, and targets or ratings credited to the wrong house or share; saved feeds read again", str(out.relative_to(ROOT)))
    return {"read again": len(read), "changed": len(diff), "blanked": sum(not any(n) for *_, n in diff), "backup": out.name}


def _selftest():
    nm = {"a": ("KOTAKBANK", "Kotak Mahindra Bank Ltd."), "b": ("INDIGO", "InterGlobe Aviation Ltd."), "c": ("LT", "Larsen & Toubro Ltd."), "d": ("TVSMOTOR", "TVS Motor Company Ltd."), "e": ("TATASTEEL", "Tata Steel Ltd."), "f": ("PAGEIND", "Page Industries Ltd."), "g": ("ICICIBANK", "ICICI Bank Ltd."), "h": ("BAJAJ-AUTO", "Bajaj Auto Ltd.")}
    p = spelled(nm)
    v = lambda i, h, **k: parse(h, p[i], **k)
    h = "Buy, Sell or Hold: Goldman Sachs hikes target price on UltraTech Cements; Elara Capital upgrades Kotak Bank"
    assert [(x[0], x[3]) for x in v("a", h)] == [("Elara", "Raised its rating")] and not v("b", h)
    assert v("c", "Sell or Hold: ICICI Securities maintains Hold on NSDL; Motilal Oswal maintains Buy on L&T")[0][:4] == ("Motilal Oswal", "Buy", "buy", "Kept its view")
    assert v("g", "Buy, Sell or Hold: Citi maintains buy on ICICI Bank; Motilal Oswal remains neutral on Bajaj Auto")[0][:2] == ("Citi", "Buy")
    assert v("h", "Buy, Sell or Hold: Citi maintains buy on ICICI Bank; Motilal Oswal remains neutral on Bajaj Auto")[0][:2] == ("Motilal Oswal", "Hold")
    assert v("d", "TVS Motor share price rallies over 3% after Goldman Sachs upgrades stock to 'Buy', raises target price to Rs 4,900", price=4200)[0] == ("Goldman Sachs", "Buy", "buy", "Raised its rating", 4900.0)
    assert not v("f", "This page explains when to buy") and v("f", "Citi maintains sell on Page Industries")[0][1] == "Sell"
    two = {x[0]: x[1] for x in v("d", "TVS Motor Share Price: Jefferies bullish, Citi bearish! Mixed brokerage views")}
    assert two == {"Jefferies": "Buy", "Citi": "Sell"}, two
    assert not v("e", "Should you buy Tata Steel shares?")
    k = v("d", "TVS Motor Share Price: Buy, sell or hold? What Kotak Institutional Equities recommends", more="Kotak Institutional Equities has downgraded TVS Motor shares, even as it raised its target price for the stock. Buy, sell or hold?")
    assert k == [("Kotak Institutional Equities", None, None, "Cut its rating", None)], k
    assert v("d", "TVS Motor shares in focus after Q2 profit jumps 50%; TVS Motor: CLSA, Nomura see up to 15% upside")[1][3] == "Sees upside"
    q = spelled({"u": ("ULTRACEMCO", "UltraTech Cement Ltd."), "m": ("MUTHOOTFIN", "Muthoot Finance Ltd."), "n": ("NUVAMA", "Nuvama Wealth Management Ltd."), "b": ("BATAINDIA", "Bata India Ltd.")})
    assert [x[0] for x in parse(h, q["u"], more="Goldman Sachs has raised its target on UltraTech Cement, and Elara Capital has upgraded Kotak Bank to buy.")] == ["Goldman Sachs"]
    assert not [x for x in parse("JPMorgan warns on gold prices; downgrades Manappuram, bullish on Muthoot, IIFL – check target prices", q["m"]) if x[0] == "IIFL"]
    assert not parse("Buy, Sell or Hold: Nuvama raises target price on TCS post results; CLSA maintains outperform on HDFC Bank", q["n"], more="Nuvama raised its target on TCS, Motilal Oswal kept a buy.")
    assert [x[:2] for x in parse("Buy, Sell or Hold: Citi reduces target price on Bata India; JM Financial recommends buy on Supreme Industries", q["b"])] == [("Citi", None)]
    z = spelled({"b": ("BANKBARODA", "Bank of Baroda"), "a": ("ADANIPORTS", "Adani Ports and Special Economic Zone Ltd."), "v": ("DIXON", "Dixon Technologies (India) Ltd."), "x": ("AXISBANK", "Axis Bank Ltd."), "t": ("TATACONSUM", "Tata Consumer Products Ltd."), "n": ("NUVAMA", "Nuvama Wealth Management Ltd."), "h": ("BEL", "Bharat Electronics Ltd.")})
    one = lambda i, h, **k: [x[1:] for x in parse(h, z[i], **k)]
    assert one("b", 'Nomura has downgraded Bank of Baroda from a "buy" rating to "neutral"') == [("Hold", "neutral", "Cut its rating", None)]
    assert one("a", "Nomura raised its target price on Adani Ports to Rs 1,930 from Rs 1,850 earlier, implying an upside of 16.5% from the closing price of Rs 1,657", price=1657) == [(None, None, "Raised its target", 1930.0)]
    assert one("v", "Dixon Technologies shares fall 6% as JM Financial downgrades stock to ‘Reduce’; sees 9% downside") == [("Sell", "reduce", "Cut its rating", None)]
    assert one("x", "Bernstein pointed to Axis Bank's AI initiatives") == [(None, None, None, None)]
    assert [x[0] for x in parse("Morgan Stanley remains positive on CG Power, Goldman Sachs upgrades Tata Consumer", z["t"])] != ["Morgan Stanley"]
    assert not parse("Nuvama and Motilal Oswal remain selective but constructive on real estate", z["n"]) and parse("Motilal Oswal initiates coverage on Nuvama Wealth Management with a buy", z["n"])[0][:2] == ("Motilal Oswal", "Buy")
    assert one("h", "HSBC maintained its Buy rating on Bharat Electronics, with a target price of Rs 525 per share, against the current market price of Rs 369", price=369) == [("Buy", "buy", "Kept its view", 525.0)]
    y = spelled({"j": ("JSWENERGY", "JSW Energy Ltd."), "g": ("GVT&D", "GE Vernova T&D India Ltd."), "p": ("PETRONET", "Petronet LNG Ltd.")})
    assert parse("Axis Securities named NTPC and JSW Energy its top picks, assigning both Buy ratings and target prices of ₹370 and ₹590, respectively", y["j"])[0][4] is None
    assert all(x[4] is None for x in parse("Nomura picks HAL, BEL and GE Vernova T&D; sees up to 43% gains", y["g"], more="Nomura has also raised its target price on HAL to ₹6,588 from ₹6,314. Among its picks, GE Vernova T&D India offers the highest potential upside of 40%"))
    assert not parse("House Q and Motilal Oswal downgraded Petronet LNG to Reduce", y["p"])
    print("broker_views selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["selftest"]:
        _selftest()
    elif a[:1] == ["reread"]:
        _selftest()
        print(json.dumps(reread(sqlite3.connect(ROOT / "data/research.db", timeout=120))))
    elif a[:1] == ["daily"]:
        _selftest()
        print(json.dumps(daily(sqlite3.connect(ROOT / "data/research.db", timeout=120), int(a[1]) if len(a) > 1 else 45)))
    else:
        sys.exit(__doc__)
