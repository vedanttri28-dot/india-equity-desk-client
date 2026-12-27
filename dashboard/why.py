"""What happened to a share today, and why. Price and volume from NSE's daily file; the reasons from filings, headlines, corporate actions, results, broker notes, big trades and the rest of its group.

Three honest answers: 'Reported' (a filing or a headline names the cause), 'Likely' (something happened at the same time) and 'Nothing found' (nothing public explains it, which is itself worth knowing).
"""
import html
import re
import sqlite3
import statistics as st
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import rivals as V                                                             # noqa: E402
import tech as X                                                               # noqa: E402
import today as T                                                              # noqa: E402
import ohlc                                                                    # noqa: E402

JUNK = re.compile(r"\bamong (the )?\w+ (stocks|shares)|\bstocks? to (buy|watch|sell)|\bVWAP\b|marubozu|rsi trend|golden cross|dma\b|top \w+ stocks|full list|check (the )?list|stock picks|stocks in (focus|news)|record dates? next week|trade setup|breakout stocks|"
                  r"do you own|sensex today|nifty today|stock market (today|live)|52-week (high|low)s?\b.*stocks|overbought|oversold|closing bell|ahead of market|\bmultibagger|among \d+ (companies|stocks|shares)|brokerage outlook|fixed return|\bbonds?: get", re.I)
HIDE = re.compile(r"\bHouse Q\b|House Q|House Q", re.I)      # no House Q view, from any source
DULL = re.compile(r"allotment of (equity )?shares|\besop|\besos|esps|stock option|trading window|newspaper|loss of share|share certificate|74 ?\(5\)|unclaimed|book closure|investor complaint|compliance certificate|schedule of meet|machine readable|srutini|scrutini|postal ballot|reclassification application|regulation 31 ?a\b|"
                  r"esg rating|related party|annual general meeting|shareholders meeting|monitoring agency|certificate under sebi|company secretary|analysts?/institutional|investor meet|closure of register|general updates$|copy of|brsr|in principle approval|"
                  r"registrar|\brta\b|office address|code of conduct|commercial papers?|debenture|non[- ]*convertible|regulations? 57\b|30 and 30a|utili[sz]ation certificate|grant of |interaction with (the )?media|imposition of fine|allotment of [\d,]+ (securities|non)", re.I)
NOCAUSE = re.compile(r"investor presentation|significant increase in volume|rumour verification - reg|incorporation of|announcement under regulation 30[^a-z]*(\(lodr\))?[^a-z]*(updates?)?$|\bloan portfolio of", re.I)      # worth listing, never the reason for a big day
CAUSE, MOVED = re.compile(r"\b(after|as|amid|following|because|due to|on (reports?|news)|why)\b", re.I), re.compile(r"\b(shares?|stocks?)\b.*\b(surge|jump|zoom|rall|gain|rise|rose|soar|up|fall|fell|crash|crack|plunge|slump|drop|slide|down|tank|hit)", re.I)
KIND = [("results", "Results", r"financial result|outcome of board meeting|integrated filing"), ("sales", "Monthly sales", r"monthly business|production, sales|sales (figures|volume)|sales update|sales for the month"), ("biz", "Business update", r"quarterly update|(company|business|operational) update|update (at the end of|for (the )?)q"), ("deal", "Deal", r"acqui|merger|amalgam|stake|joint venture|demerg|sale or disposal|scheme of arr"),
        ("order", "Order win", r"bagging|receiving of order|order win|contract|(secures?|bags?|wins?|receives?)\b.{0,40}\border|letter of (award|intent)"), ("legal", "Tax or legal order", r"action\(s\)|orders? passed|litigation|penalt|gst (demand|order)|tax demand"), ("people", "Management change", r"resign|cessation|change in (management|director|auditor)|appoint"),
        ("rating", "Credit rating", r"credit rating"), ("stop", "Disruption", r"disruption|fire|strike|flood|accident|shutdown"), ("price", "Price rise", r"price (increase|hike|revision)"), ("split", "Split or bonus", r"bonus|split|sub-?division|record date"), ("rumour", "Reply to a news report", r"rumour|clarification|news verification|sought clarification"),
        ("money", "Raising money", r"placement|preferential|rights issue|issue of securities"), ("plant", "New plant or capacity", r"capacity|commencement|commercial production"), ("press", "Company announcement", r"press release|update")]
RANK = {"split": 0, "results": 1, "stop": 2, "deal": 3, "sales": 4, "biz": 4, "price": 5, "rumour": 6, "order": 7, "money": 8, "rating": 9, "people": 10, "legal": 11, "plant": 12, "press": 13, "other": 14}


def clean(h):
    """An exchange headline without its legal opening."""
    h = re.sub(r"\s+", " ", h or "").strip()
    h = re.sub(r"^.{3,90}? has (informed|submitted|filed|intimated)( to| with)?( the)? exchange,?( a copy)?( about| regarding| that| of)?\s*", "", h, flags=re.I)
    h = re.sub(r"^a press release dated ([A-Z][a-z]+ \d+, \d{4}),? titled\s*", "Press release: ", h)
    h = re.sub(r"^the exchange has sought clarification from .{3,80}? with respect to recent news item captioned\s*", "Asked by the exchange about a news report: ", h, flags=re.I)
    h = html.unescape(re.sub(r"^(Press release: )[\"\u201c]\s*", r"\1", h)).strip(" .'\"\u201c\u201d")
    return cut(h[:1].upper() + h[1:], 260)


def cut(s, n):
    """At most n letters, ended at a whole word."""
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" ,;:-") + "\u2026"


def causes(rows):
    """What may stand as the reason for a big day: no paperwork; a headline that says why the share moved comes first."""
    rows = [w for w in rows if not NOCAUSE.search(w["text"])]
    return sorted(rows, key=lambda w: -(bool(MOVED.search(w["text"])) + bool(CAUSE.search(w["text"])))) if rows and rows[0]["label"] == "In the press" else rows


def kind_of(h, et=""):
    s = f"{et or ''} {h or ''}"
    return next(((k, n) for k, n, p in KIND if re.search(p, s, re.I)), ("other", "Filing"))


def bars(con, isin, n=300, upto=None):
    """[(date, open, high, low, close, volume)] adjusted for splits and bonuses, newest last."""
    since = (date.fromisoformat(upto or T.now().date().isoformat()) - timedelta(days=int(n * 1.5) + 12)).isoformat()
    return [(d, o or c, h or c, l or c, c, v or 0) for d, o, h, l, c, v in ohlc.read(con, isin, since) if c and (not upto or d <= upto)][-n:]


def day_all(con):
    """isin -> move of the newest session for every share in NSE's file: return, volume against its own usual, year high and low. Split-adjusted with our own closes."""
    def build():
        o = sqlite3.connect(f"file:{V.OHLC.as_posix()}?mode=ro", uri=True)
        try:
            ds = [d for d, in o.execute("SELECT date FROM ohlc WHERE isin = 'INE101A01026' ORDER BY date DESC LIMIT 258")]
            adj, out, book = {}, {}, {}
            for i, d, c in con.execute("SELECT entity, date, max(adj_close) FROM price_daily WHERE +kind = 'stock' AND date >= ? AND adj_close > 0 GROUP BY entity, date", (ds[-1],)):
                adj.setdefault(i, {})[d] = c
            for i, d, h, l, c, v, val in o.execute("SELECT isin, date, h, l, c, v, val FROM ohlc WHERE isin IN (SELECT isin FROM ohlc WHERE date = ?) AND date >= ? ORDER BY isin, date", (ds[0], ds[-1])):
                f = 1.0
                if i in adj:
                    if d not in adj[i] or not c:
                        continue
                    f = adj[i][d] / c
                book.setdefault(i, []).append((d, (h or c) * f, (l or c) * f, c * f, (v or 0) / f, val or 0))
            for i in [i for i in book if i not in adj]:                        # outside the Nifty 500: NSE's own list of splits, bonuses and dividends
                if L := ohlc.acts(o, i):
                    vals = {x[0]: x[5] for x in book[i]}
                    book[i] = [(d, h, l, c, v, vals[d]) for d, _, h, l, c, v in ohlc.adjust([(x[0], x[3], x[1], x[2], x[3], x[4]) for x in book[i]], L)]
        finally:
            o.close()
        for i, r in book.items():
            if i not in adj:                                                   # a jump too large to be a day's trading is still left: keep only what follows it
                j = max((k for k in range(1, len(r)) if not 0.6 < r[k][3] / r[k - 1][3] < 1.6), default=0)
                r = r[j:]
            if len(r) < 25 or r[-1][0] != ds[0] or not r[-2][3]:
                continue
            c = [x[3] for x in r]
            usual = st.median(x[4] for x in r[-61:-1]) or 0
            sd = st.pstdev([c[j] / c[j - 1] - 1 for j in range(max(1, len(c) - 121), len(c) - 1)]) or 0.02
            ds_ = [x[0] for x in r]
            g = lambda m: None if (j := X.ago(ds_, m)) is None else 100 * (c[-1] / c[j] - 1)
            out[i] = {"day": 100 * (c[-1] / c[-2] - 1), "vol": r[-1][4] / usual if usual else None, "sh": [round(r[-1][4]), round(usual)], "week": 100 * (c[-1] / c[-6] - 1) if len(c) > 5 else None, "month": g(1), "q": g(3), "year": g(12), "close": c[-1], "sd": 100 * sd, "val": r[-1][5],
                      "hi": max(x[1] for x in r), "lo": min(x[2] for x in r), "newhi": len(c) > 240 and c[-1] >= max(c[:-1]), "newlo": len(c) > 240 and c[-1] <= min(c[:-1])}
        return {"on": ds[0], "prev": ds[1], "r": out, "days": ds}
    return B.mem("why_day", build)


def names_by(con):
    """First words of a company's name -> isin, for filings of smaller companies the feed does not tag."""
    return B.mem("why_names", lambda: {re.sub(r"[^a-z0-9]+", " ", f["name"].lower()).strip(): i for i, f in B.facts(con).items()})


def filings(con, isin, a, z):
    """Filings of one company between two moments, dull ones left out, most telling first."""
    rows = con.execute("SELECT announced_at, headline, event_type, source_url FROM news_item WHERE isin = ? AND announced_at > ? AND announced_at <= ? AND source_type = 'exchange' ORDER BY announced_at DESC", (isin, a, z)).fetchall()
    if not rows and isin not in V.B.mem("why_tagged", lambda: {i for i, in con.execute("SELECT isin FROM company_classification")}):
        f = B.facts(con).get(isin)
        if f:
            w = " ".join(f["name"].split()[:3])
            rows = con.execute("SELECT announced_at, headline, event_type, source_url FROM news_item WHERE announced_at > ? AND announced_at <= ? AND isin IS NULL AND source_type = 'exchange' AND headline LIKE ? ORDER BY announced_at DESC LIMIT 40", (max(a, (date.fromisoformat(z[:10]) - timedelta(days=60)).isoformat()), z, w + "%")).fetchall()
    out = []
    for at, h, et, u in rows:
        if DULL.search(h or "") or DULL.search(et or ""):
            continue
        k, n = kind_of(h, et)
        out.append({"at": at, "kind": k, "label": n, "text": clean(h) if len(clean(h)) > 14 else (et or clean(h)), "url": u if re.match(r"https?://", u or "") else None, "source": "NSE filing"})
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: (RANK[r["kind"]], r["at"])):
        k = re.sub(r"\W+", "", r["text"].lower())[:50]
        if k not in seen:
            seen.add(k); uniq.append(r)
    return uniq


def press(con, isin, a, z):
    rows = con.execute("SELECT DISTINCT n.announced_at, n.headline, n.source, n.source_url FROM news_link l JOIN news_item n USING (news_id) WHERE l.isin = ? AND n.source_type = 'press' AND n.announced_at > ? AND n.announced_at <= ? ORDER BY n.announced_at DESC", (isin, a, z)).fetchall()
    rows += con.execute("SELECT published_at, headline, publisher, url FROM broker_view WHERE isin = ? AND published_at > ? AND published_at <= ? AND broker NOT LIKE '%PL %'", (isin, a, z)).fetchall()
    out, seen = [], set()
    for at, h, s, u in rows:
        k = re.sub(r"\W+", "", (h or "").lower())[:60]
        if not h or k in seen or HIDE.search(h):
            continue
        seen.add(k)
        out.append({"at": at, "kind": "press", "label": "In the press", "text": h, "url": u if re.match(r"https?://", u or "") else None, "source": s, "weak": bool(JUNK.search(h))})
    return out


def seg_word(s):
    """'Cars and SUVs' in front of 'shares': 'car'."""
    return {"Cars and SUVs": "car", "Two and three wheelers": "two-wheeler", "Trucks and buses": "truck", "Tractors": "tractor", "Tyres": "tyre", "Airlines": "airline", "Airports": "airport", "Ports": "port", "Forgings and bearings": "forging and bearing", "Finance": "lender"}.get(s, re.sub(r"\b[A-Z][a-z]+\b", lambda m: m[0].lower(), s) if s else "other")


def pct(x, d=1):
    return f"{abs(x):.{d}f}%"


def act_text(t):
    """'Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share' in plain words."""
    t = re.sub(r"\s*\|.*$", "", t).strip()
    m = re.search(r"from\s+rs?\.?\s*(\d+).*?to\s+rs?\.?\s*(\d+)", t, re.I) if re.search("split|sub-?division", t, re.I) else None
    if m:
        return f"Share split, face value \u20b9{m[1]} to \u20b9{m[2]}"
    m = re.search(r"bonus\D*(\d+)\s*:\s*(\d+)", t, re.I)
    if m:
        return f"Bonus of {m[1]} new shares for every {m[2]} held"
    m = re.search(r"dividend\s*-\s*r[se]\.?\s*([\d.]+)\s*per share", t, re.I)
    return re.sub(r"(?i)\s*-\s*r[se]\.?\s*[\d.]+\s*per share", f" of \u20b9{float(m[1]):g} a share", t, count=1)[:200] if m else t[:200]


def times(v):
    return "about twice" if 1.8 <= v < 2.3 else f"{v:.0f} times" if v >= 3 else f"{v:.1f} times"


def traded(v):
    """The day's volume as a figure, never as a word: 'thin' and 'heavy' say nothing a reader can check."""
    if not v:
        return ""
    return f", with {times(v)} the usual number of shares traded" if v >= 1.05 else f", with {100 * v:.0f}% of the usual number of shares traded" if v < 0.95 else ", with about the usual number of shares traded"


def seg_day(con, seg, prev, on):
    """isin -> move on one day for every share of a group that really traded (over Rs 50 lakh). The share itself is in it, so everyone in the group is shown the same middle value."""
    def build():
        ids, P = [i for i, s in V.segments(con).items() if s == seg], {}
        o = sqlite3.connect(f"file:{V.OHLC.as_posix()}?mode=ro", uri=True)
        try:
            for i, d, c, val in o.execute(f"SELECT isin, date, c, val FROM ohlc WHERE isin IN ({','.join('?' * len(ids))}) AND date IN (?, ?)", (*ids, prev, on)):
                if c and (d == prev or (val or 0) > 5e6):
                    P.setdefault(i, {})[d] = c
        finally:
            o.close()
        new = ohlc.resplits(prev, on)                                          # these closes are as printed: a split or bonus is not a move
        out = {i: 100 * (p[on] * new.get(i, (1,))[0] / p[prev] - 1) for i, p in P.items() if len(p) == 2}
        return {i: x for i, x in out.items() if -45 < x < 60}
    return B.mem(("why_seg", seg, prev, on), build) if seg else {}


def recut(con, isin, on, day):
    """One sentence for a share that split or gave a bonus in the last week: a reader who saw the price fall to a fraction must not take that for the move, or the move for the split."""
    a = (date.fromisoformat(on) - timedelta(days=7)).isoformat()
    n, L = B.mem(("why_recut", on), lambda: ohlc.resplits(a, on)).get(isin, (1, []))
    if not L:
        return ""
    t = " ".join(x for _, x in L).lower()
    what = "split and bonus" if "bonus" in t and re.search("split|sub", t) else "bonus" if "bonus" in t else "split" if n > 1 else "merging of shares"
    size = f"{n:g} shares for every 1" if n > 1 and abs(n - round(n)) < 1e-6 else f"{round(n * 10) / 10:g} shares for every 1" if n > 1 else f"1 share for every {1 / n:g}"
    r = bars(con, isin, 12, on)
    k = next((j for j, x in enumerate(r) if x[0] >= L[0][0]), 0)
    if not k or r[-1][0] != on:
        return ""
    if k == len(r) - 1:
        return f" The {what} ({size}) took effect this day. The price before it is put on the same share count, so this move is trading and not the {what}."
    first, both = 100 * (r[k][4] / r[k - 1][4] - 1), 100 * (r[-1][4] / r[k - 1][4] - 1)
    way = lambda x: f"{'up' if x > 0 else 'down'} {pct(x)}"
    return f" This is trading, not the {what} ({size}): that took effect on {T.day(L[0][0])} and is already taken out. The share was {way(first)} that day and is {way(both)} since the close before it."


def because(con, isin, upto=None):
    """One share, one day: what it did, the reasons found, and how sure we are."""
    D = day_all(con)
    m = D["r"].get(isin)
    if upto and upto != D["on"]:
        r = bars(con, isin, 130, upto)
        if len(r) < 30:
            return None
        c, usual = [x[4] for x in r], st.median(x[5] or 0 for x in r[-61:-1])
        sd = 100 * (st.pstdev([c[j] / c[j - 1] - 1 for j in range(max(1, len(c) - 121), len(c) - 1)]) or .02)
        m, on, prev = {"day": 100 * (c[-1] / c[-2] - 1), "vol": (r[-1][5] or 0) / usual if usual else None, "sh": [round(r[-1][5] or 0), round(usual)], "sd": sd, "close": c[-1]}, r[-1][0], r[-2][0]
    else:
        on, prev = D["on"], D["prev"]
    if not m:
        return None
    f, sg = B.facts(con).get(isin) or {}, V.segments(con)
    a, z = f"{prev}T15:30:00+05:30", f"{on}T23:59:59+05:30"
    why, big = [], abs(m["day"]) >= max(2.0, 1.5 * m["sd"])
    acts = {}
    for d, k, t in con.execute("SELECT event_date, kind, description FROM catalyst_calendar WHERE isin = ? AND event_date BETWEEN ? AND ? UNION SELECT effective_at, kind, detail FROM mechanical_event WHERE isin = ? AND effective_at BETWEEN ? AND ?", (isin, prev, on, isin, prev, on)):
        if re.search(r"split|bonus|sub-?division|dividend|demerger|rights|buy ?back", t or "", re.I) and not re.search(r"board|meeting", k or "", re.I):
            acts.setdefault(d, set()).add(act_text(t))
    for d, ts in acts.items():
        split = any(re.search("split|bonus", t, re.I) for t in ts)
        why.append({"at": d, "kind": "split", "label": f"{'New price basis' if split else 'Traded without its payout'} from {T.day(d)}", "text": "; ".join(t if not j else t[:1].lower() + t[1:] for j, t in enumerate(sorted(ts))) + "." + (" All prices here are already adjusted for it, so the move is real." if split else ""), "url": None, "source": "NSE corporate actions", "hard": split and d == on})
    if big:
        r = bars(con, isin, 3, prev)
        was = 100 * (r[-1][4] / r[-2][4] - 1) if len(r) > 1 and r[-1][0] == prev else 0
        if was * m["day"] < 0 and abs(was) >= max(3.0, 1.5 * m["sd"]):
            why.append({"at": prev, "kind": "before", "label": "It follows a jump" if was > 0 else "It follows a fall", "text": f"It {'rose' if was > 0 else 'fell'} {pct(was)} on {T.day(prev)}, so part of this move is a step back.", "url": None, "source": "NSE closing prices"})
    F, H = causes(filings(con, isin, a, z)), causes(press(con, isin, a, z))
    why += [dict(x, hard=x["kind"] in ("results", "stop", "deal", "sales", "price", "order", "money", "rating", "split")) for x in F[:4]] + [dict(x, hard=not x["weak"]) for x in H if not x["weak"]][:4]
    group = list(seg_day(con, sg.get(isin), prev, on).values())
    gm = st.median(group) if len(group) >= 4 else None
    seg = sg.get(isin, "")
    if gm is not None and big and gm * m["day"] > 0 and abs(gm) >= 0.4 * abs(m["day"]):
        why.append({"at": on, "kind": "group", "label": "The whole group moved", "text": f"The typical share in {seg_word(seg)} {'rose' if gm > 0 else 'fell'} {pct(gm)} the same day.", "url": None, "source": "NSE closing prices", "hard": True})
    for c, s, q, p, k in con.execute("SELECT client, side, qty, price, kind FROM large_deal WHERE isin = ? AND deal_date = ? AND kind != 'short' ORDER BY qty * price DESC LIMIT 2", (isin, on)):
        why.append({"at": on, "kind": "trade", "label": "Large trade", "text": f"{c} {'bought' if str(s).upper().startswith('B') else 'sold'} \u20b9{(q or 0) * (p or 0) / 1e7:,.0f} crore in a {k} deal.", "url": None, "source": "NSE large deals", "hard": True})
    hard = [w for w in why if w.get("hard")]
    sure = "Reported" if any(w["kind"] == "press" and re.search(r"share|stock|surge|jump|fall|crash|rall|slump|gain|drop", w["text"], re.I) for w in hard) else "Likely" if hard else "Nothing found"
    v = m["vol"]
    say = f"{'Rose' if m['day'] > 0 else 'Fell'} {pct(m['day'])}" if abs(m["day"]) >= 0.05 else "Closed flat"
    say += traded(v)
    if gm is not None:
        say += f"; {seg_word(seg)} shares {'rose' if gm > 0 else 'fell'} {pct(gm)} on the day" if abs(gm) >= 0.05 else f"; {seg_word(seg)} shares were flat"
    say = say + "." + recut(con, isin, on, m["day"])
    odd = big and sure == "Nothing found"
    why.sort(key=lambda w: (not w.get("hard"), {"results": 0, "split": 0, "press": 1, "before": 1}.get(w["kind"], 2), w["kind"] != "before"))
    return {"isin": isin, "symbol": f.get("symbol"), "name": f.get("name"), "seg": seg, "on": on, "day": round(m["day"], 4), "vol": round(v, 1) if v else None, "shares": m.get("sh"), "group": round(gm, 2) if gm is not None else None, "big": big, "say": say, "sure": sure, "odd": odd, "usual": round(m["sd"], 2),
            "why": [{k: x for k, x in w.items() if k not in ("hard", "weak")} | {"when": T.day(w["at"][:10]) if w["at"] else None} for w in why[:6]], "close": round(m["close"], 2),
            "week": rnd(m.get("week")), "month": rnd(m.get("month")), "year": rnd(m.get("year")), "newhi": m.get("newhi"), "newlo": m.get("newlo")}


def rnd(x):
    return None if x is None else round(x, 1)


def past(con, isin, years=3, n=14, since=""):
    """The biggest days of the last years against its own usual size, each with the reason on file."""
    r = bars(con, isin, 252 * years + 60)
    if len(r) < 90:
        return []
    c, d = np.array([x[4] for x in r], float), [x[0] for x in r]
    ch = np.concatenate([[0], c[1:] / c[:-1] - 1])
    ix = dict(con.execute("SELECT date, close FROM index_daily WHERE index_name = 'Nifty 500' AND date >= ?", (d[0],)))
    m = np.array([0] + [ix[b] / ix[a] - 1 if a in ix and b in ix else 0 for a, b in zip(d, d[1:])])
    x = ch - m
    sd = np.array([x[max(1, j - 120):j].std() if j > 40 else np.nan for j in range(len(x))])
    score = np.where(np.isnan(sd) | (sd == 0), 0, abs(x) / sd)
    out, seg = [], V.segments(con).get(isin, "")
    for j in sorted(np.argsort(-score)[:n]):
        if score[j] < 2.5 or d[j] < since:
            continue
        a, z = f"{d[j - 1]}T15:30:00+05:30", f"{d[j]}T15:30:00+05:30"
        F = causes(filings(con, isin, a, z))[:2]
        H = causes([w for w in press(con, isin, a, f"{d[j]}T23:59:59+05:30") if not w["weak"]])[:1]
        ex = con.execute("SELECT detail FROM mechanical_event WHERE isin = ? AND effective_at = ? LIMIT 1", (isin, d[j])).fetchone()
        e = [{"label": "Corporate action", "text": act_text(ex[0]), "url": None, "source": "NSE corporate actions", "kind": "split"}] if ex else []
        w, mv, note = (e + H + F)[:2], 100 * ch[j], None
        g = list(seg_day(con, seg, d[j - 1], d[j]).values())
        if len(g) >= 4:                                                        # with no filing, the group still says whether it was the company or the sector
            gm = st.median(g)
            note = f"{seg_word(seg)[:1].upper() + seg_word(seg)[1:]} shares {'rose' if gm > 0 else 'fell'} {pct(gm)} that day" + (", so much of it was the group." if gm * mv > 0 and abs(gm) >= 0.4 * abs(mv) else ": this was the company alone.")
        out.append({"note": note, "on": d[j], "when": T.day(d[j]), "move": round(100 * ch[j], 1), "over": round(100 * x[j], 1), "why": [{k: y.get(k) for k in ("label", "text", "url", "source", "kind")} for y in w]})
    return out[::-1]


def _selftest_words():
    assert traded(11.2) == ", with 11 times the usual number of shares traded" and traded(2) == ", with about twice the usual number of shares traded" and "1.3 times" in traded(1.3)
    assert traded(.4) == ", with 40% of the usual number of shares traded" and "about the usual" in traded(1.02) and traded(None) == ""


def _selftest(con=None):
    _selftest_words()
    for t in ("RTA Correspondence Address Change", "Code of Conduct under SEBI (Prohibition of Insider Trading) Regulations, 2015", "Issuance of Commercial Papers of Rs. 100 Crores", "Allotment of 3,00,000 non- convertible debentures", "Grant of ADS-RSUs", "Submission of reclassification application with exchanges as per Regulation 31A"):
        assert DULL.search(t), t                                               # paperwork once named as the reason for a 5 to 15% day
    assert not DULL.search("Resignation of Statutory Auditor") and not DULL.search("Zydus receives EIR from the USFDA") and NOCAUSE.search("Investor Presentation")
    assert kind_of('Press release: Jupiter Wagons secures order for 2,583 wagons')[0] == "order" and kind_of("Sales for the month of September 2026")[0] == "sales" and kind_of("Quarterly Update Q2 FY2026-27")[0] == "biz"
    assert causes([{"text": "GAIL target price", "label": "In the press"}, {"text": "GAIL shares fall over 6% after JPMorgan downgrades", "label": "In the press"}])[0]["text"].startswith("GAIL shares fall") and cut("one two three", 9) == "one two\u2026"
    assert clean("Bosch Limited has informed the Exchange about General Updates - Allotment of Bonus Equity Shares") == "General Updates - Allotment of Bonus Equity Shares"
    assert kind_of("Outcome of Board Meeting")[0] == "results" and kind_of("x has informed about Disruption of Operations")[0] == "stop" and JUNK.search("Bosch among 3 stocks closed crossing above VWAP") and not JUNK.search("Bosch shares crash 6% after bonus shares, stock split record date")
    con = con or sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    b = because(con, "INE323A01026", "2026-12-24")
    assert b and round(b["day"]) == -11 and b["sure"] == "Reported" and any("bonus" in (w["text"] + w["label"]).lower() for w in b["why"]) and b["why"][0]["kind"] == "press" and any(w["kind"] == "before" for w in b["why"]) and not any(w["label"].startswith("Traded without its bonus") for w in b["why"]), b
    assert "is already taken out" in b["say"] and "up 19.5% that day" in b["say"] and "up 6.0% since" in b["say"], b["say"]        # the split was the day before: the fall is trading, and the page has to say so
    assert "took effect this day" in because(con, "INE323A01026", "2026-12-23")["say"] and "taken out" not in because(con, "INE101A01026", "2026-12-24")["say"]
    q = past(con, "INE323A01026")
    assert len(q) > 5 and all(x["note"] is None or re.search(r"(rose|fell) [\d.]+% that day(, so much of it was the group|: this was the company alone)\.$", x["note"]) for x in q) and any(x["note"] for x in q)
    assert act_text("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share") == "Share split, face value \u20b910 to \u20b92" and act_text("Bonus 3:1") == "Bonus of 3 new shares for every 1 held" and act_text("Dividend - Rs 270 Per Share | record 04-Aug-2026") == "Dividend of \u20b9270 a share" and act_text("Interim Dividend - Re 0.50 Per Share") == "Interim Dividend of \u20b90.5 a share"


if __name__ == "__main__":
    _selftest()
    print("why self-test passed")
