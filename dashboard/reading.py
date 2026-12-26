"""Buy, wait or sell: every company we follow read by the same six questions, in words.

  1 business   is it getting better?                 newest quarter, margin, return on capital, cash
  2 price      is it asking a fair price?            P/E against its own usual and its industry, growth the price needs
  3 news       what did the latest news change?      results and big days, and how the share took them
  4 ahead      is anything about to help or hurt?    forecasts, outside forces, our stories
  5 chart      are buyers in control?                200-day average, its slope, how stretched it is
  6 managers   what are other managers doing?        all active equity funds, newest month

Each answer is yes (1), mixed (0), no (-1) or not known (None). The case, by fixed rules set on 25 Dec 2026 before the list was looked at:
  buy    at least three yes and no more than one no; business and price not no; the chart not no; not on the model's avoid list
  sell   at least three no and no more than one yes; or on the model's avoid list with at least two no and no more than two yes
  wait   everything else, with the answer that stands in the way named

`ways` reads the same share as five kinds of investor would, with checks taken from the published rules in investors.py. It explains; it does not vote.
A company has one reading, whichever fund is open. (The first draft let the rivals of the transport fund vote in question 6; the vote now belongs to all active funds, so that two managers never see two answers about one company. That change was made for this reason alone and the rules above were left as they were.)
It is worked out once a day from closing prices; the fund's own weight and its rivals' trades are laid over it when a page is opened.
Nothing here is a tested signal: tests #9, #10 and #58 found no dependable profit after results. The case is a research reading, never an order or a size.
"""
import re, sqlite3
import statistics as st
from datetime import date, timedelta
from pathlib import Path

import boat as B
import company as C
import drivers as D
import investors as I
import model
import notes as N
import rivals as R
import tech as X
import today as T
import trade as TR
import why as W

Q = {"business": "Is the business getting better?", "price": "Is the price fair?", "news": "What did the latest news change?", "ahead": "Is anything about to help or hurt?", "chart": "Are buyers in control?", "managers": "What are other managers doing?"}
WORD = {"buy": "Case to buy", "wait": "Wait", "sell": "Case to sell"}
SAY = {1: "Yes", 0: "Mixed", -1: "No", None: "Not known"}
SAYS = {"news": {1: "For the better", 0: "Not much", -1: "For the worse", None: "Nothing recent"}, "ahead": {1: "Help", 0: "Balanced", -1: "Hurt", None: "Nothing clear"}, "managers": {1: "Buying", 0: "Split", -1: "Selling", None: "Too few to say"}, "price": {1: "Yes, on the cheap side", 0: "About fair", -1: "No, it is high", None: "Not known"}}
CR = re.compile(r"(?:rs\.?|inr|\u20b9)\s*([\d,]+(?:\.\d+)?)\s*(crore|cr\b|lakh)", re.I)
pc = lambda x, d=0: f"{abs(x):.{d}f}%"
cap = lambda s: s[:1].upper() + s[1:]
rnd = lambda x, d=1: None if x is None else round(float(x), d)
rs = lambda x: f"\u20b9{x:,.0f}" if x >= 100 else f"\u20b9{x:,.1f}"


pn = lambda q: "net profit" if q.get("lender") else "operating profit"


def quarter(con, i):
    """Newest quarter against the same quarter a year before: sales, operating profit, margin then and now."""
    s, o, on, _ = C.pages(con, i)
    q = s.get("quarters", {}) if s else {}
    qs = (o or {}).get("quarters", [])
    if not qs or C.year_before(qs[-1]) not in qs:
        return {}
    a, z = C.year_before(qs[-1]), qs[-1]
    qs = qs if qs.index(z) - qs.index(a) == 4 else []                          # the last four add up to a year only when none is missing
    g = lambda k, p: (q.get(k) or {}).get(p)
    k = "Operating Profit" if "Operating Profit" in q else "Net Profit"          # a lender: Screener's "financing profit" leaves out other income and is often below zero, so it says nothing
    m = "OPM %" if "OPM %" in q else "Financing Margin %"
    top = "Sales" if "Sales" in q else "Revenue"
    return {"q": z, "sales": C.grow(g(top, a), g(top, z)), "op": C.grow(g(k, a), g(k, z)), "opv": g(k, z), "opw": g(k, a), "m0": g(m, a), "m1": g(m, z), "year": sum(x for x in (g(top, p) for p in qs[-4:]) if x) or None, "net": sum(x for x in (g("Net Profit", p) for p in qs[-4:]) if x) or None, "lender": k != "Operating Profit", "on": on}


# ---------- the six answers: (value, sentence) ----------
def business(m, q):
    good, bad, say = 0, 0, []
    if q.get("sales") is not None:
        op, s = q.get("op"), q["sales"]
        x = f"Sales {'rose' if s >= 0 else 'fell'} {pc(s)} in the quarter to {q['q']}"
        what = pn(q)
        if op is not None:
            x += (f" and {what} {'rose' if op >= 0 else 'fell'} {pc(op)}" if (op >= 0) == (s >= 0) else f" but {what} {'rose' if op >= 0 else 'fell'} {pc(op)}") + (", so costs grew faster than sales" if s > 0 and op < s - 5 else ", so it kept more of each rupee" if s > 0 and op > s + 5 else "")
        elif (q.get("opv") or 0) < 0:
            x += f", with {'a net' if q['lender'] else 'an operating'} loss of \u20b9{-q['opv']:,.0f} crore"
        elif (q.get("opw") or 0) < 0 < (q.get("opv") or 0):
            x += ", and it moved from an operating loss to a profit"
        say.append(x + ".")
        good += (s >= 10) + ((op or -1) >= 12) + bool((q.get("opw") or 0) < 0 < (q.get("opv") or 0))
        bad += (s < 0) + ((op if op is not None else 0) <= -10) + ((q.get("opv") or 1) < 0)
    rc = m.get("roce")
    if rc is not None and not m.get("arm"):
        good, bad = good + (rc >= 18), bad + (rc < 9)
        say.append(f"It earns {rc:.0f}% on the money in the business" + (f", up from {m['roce_was']:.0f}% three years ago" if m.get("roce_was") and rc > m["roce_was"] + 2 else f", down from {m['roce_was']:.0f}% three years ago" if m.get("roce_was") and rc < m["roce_was"] - 2 else "") + ".")
    if m.get("cash") is not None and 0 < m["cash"] < 400:
        good, bad = good + (m["cash"] >= 90), bad + (m["cash"] < 50)
        if m["cash"] < 60:
            say.append(f"Only {pc(m['cash'])} of five years' profit arrived as cash.")
    if (m.get("de") or 0) > 1.5:
        bad += 1
        say.append(f"Debt is {m['de']:.1f} times what shareholders have in it.")
    if not say:
        return None, "We hold no accounts we can read for it."
    if (m.get("years") or 9) < 3:
        say.append(f"We hold only {'one full year' if m['years'] == 1 else 'two full years'} of group accounts for it, so longer comparisons are missing.")
    return (1 if good >= 3 and not bad or good >= 4 else -1 if bad >= 2 and good <= 1 or bad >= 3 else 0), " ".join(say)


def price(m, u):
    n, say, known = 0, [], 0
    pe, us, rel, need, g5 = u.get("pe"), m.get("pe_usual"), u.get("rel"), u.get("need"), u.get("g5")
    if pe and us:
        x, known = pe / us, known + 1
        n += (x <= .85) - (x >= 1.2)
        say.append(f"It trades at {pe:.0f} times earnings, {'against its usual' if abs(x - 1) >= .08 else 'close to its usual'} {us:.0f}" + (f", and {'costlier' if rel >= 1.15 else 'cheaper' if rel <= .87 else 'level'} {'than' if rel >= 1.15 or rel <= .87 else 'with'} its industry" if rel else "") + ".")
    elif pe:
        say.append(f"It trades at {pe:.0f} times earnings" + (f", {'costlier than' if rel >= 1.15 else 'cheaper than' if rel <= .87 else 'level with'} its industry" if rel else "") + ".")
    else:
        say.append(f"It made a loss {m['np_when']}, so there is no price-to-earnings figure." if (m.get("np") or 0) < 0 else "We hold no price-to-earnings figure for it.")
    if rel:
        known += 1
        n += (rel <= .8) - (rel >= 1.3)
    if need is not None and g5 is not None:
        known += 1
        n += (need <= g5 - 8) - (need >= g5 + 8)
        say.append(f"The price needs its cash profit to grow {need:.0f}% a year for ten years; sales have grown {g5:.0f}% a year." if need > 0 else f"The price asks for no growth at all; sales have grown {g5:.0f}% a year.")
    if pe and pe > 80 and n > -1:
        n -= 1
    if not known and not (pe and pe > 80):
        return None, " ".join(say)
    v = 1 if n >= 2 or n == 1 and known == 1 else -1 if n <= -2 or n == -1 and known == 1 else 0
    if v == 1 and (m.get("opm_hi") or 0) >= 90 and not m.get("arm"):
        v = 0
        say.append("But its margin is the best in about ten years, and a cyclical share looks cheapest just before profits turn down.")
    return v, " ".join(say)


def results_read(q, r, p, est):
    """The newest results and what the share did with them."""
    if not r or not q.get("sales") or r["d1"] is None:
        return None
    op, d = q.get("op"), r["d1"]
    good, bad = (op if op is not None else q["sales"]) >= 12, (op if op is not None else q["sales"]) < 0
    took = f"the share {'gained' if d > 0 else 'lost'} {pc(d, 1)} against its industry the next day"
    if r.get("d5") is not None and abs(r["d5"]) >= 3 and r["d5"] * d > 0 and abs(r["d5"]) > abs(d) + 1:
        took += f" and {pc(r['d5'], 1)} within a week"
    dear = p == -1
    if good and d <= -2:
        v, x = (-1 if dear else 1 if p == 1 else 0), f"Good numbers, yet {took}. Holders had hoped for more" + (", and at this price there was no room for less." if dear else ". The business did its part, so the lower price is worth a look." if p == 1 else ".")
    elif good and d >= 2:
        v, x = 1, f"Good numbers, and {took}. They were better than people had expected."
    elif bad and d <= -2:
        v, x = -1, f"Weak numbers, and {took}. The market had not seen it coming."
    elif bad and d >= 2:
        v, x = 1, f"Weak numbers, yet {took}. The bad news was already in the price."
    else:
        v, x = 0, f"The numbers were {'good' if good else 'weak' if bad else 'steady'} and {'the share hardly moved' if abs(d) < 1 else took}, so they were about what people expected."
    return {"on": r["on"], "at": r["at"], "title": f"Results for the quarter to {q['q']}", "move": r["raw1"], "text": x, "v": v, "kind": "results", "url": None, "source": "NSE filing time and closing prices"}


def amount(t):
    """The largest sum named in a headline, in crore."""
    v = [float(a.replace(",", "")) / (100 if b.lower().startswith("l") else 1) for a, b in CR.findall(t or "") if a.strip(",")]
    return max(v) if v else None


def day_read(e, m, q, name):
    """One big day in plain words: what is known and how to read it. e comes from why.py."""
    w = e["why"][0] if e["why"] else None
    kinds, mv = {x.get("kind") for x in e["why"]}, e["move"]
    alone = not (e.get("note") or "").endswith("the group.")
    c = next((x for x in e["why"] if x.get("kind") == "split" or x.get("kind") == "press" and re.search(r"stock split|bonus (shares?|issue)|split, bonus", x["text"], re.I)), None)
    if c and c["kind"] == "press":
        return 0, c, "A split or bonus changes the number of shares, not what the business earns. The move came from trading, not from profit."
    if c:
        return 0, c, f"{c['text'].split('. All prices')[0].rstrip('.')}. A split or bonus changes the number of shares, not what the business earns. The move came from trading, not from profit."
    if not w:
        return 0, None, (f"{e['note']} We found no filing or headline that explains it. Wait for the reason before acting on it." if alone else f"{e['note']} Look at what moved the group, not at {name}.") if e.get("note") else "We found no filing or headline that explains it. Wait for the reason before acting on it."
    k, a, yr = w.get("kind"), amount(w["text"]), q.get("year")
    if k == "results":                                                         # the results have a reading of their own
        return None, w, ""
    if not alone:
        return 0, w, f"{e['note']} Look at what moved the group first."
    if k == "order" and a and yr:
        s = 100 * a / yr
        return (1 if s >= 5 else 0), w, f"The order is worth about {s:.1f}% of a year's sales" + (", enough to matter." if s >= 5 else ", so it changes little.")
    if k == "order":
        return 0, w, "The filing's title gives no amount. Open it and set the order against a year's sales before reacting."
    if k == "legal":
        s = 100 * a / q["net"] if a and (q.get("net") or 0) > 0 else None
        return (-1 if s and s >= 10 else 0), w, f"The sum is about {s:.1f}% of a year's profit" + (", so it matters if it stands." if s >= 10 else ", so it is noise unless more follow.") if s else "Orders like this are common and often appealed. Set the sum against a year's profit before reacting."
    if k == "deal" and re.search(r"joint venture", w["text"], re.I):
        return (1 if mv > 0 else 0), w, "A joint venture shares the cost and the profit. Ask how much each side puts in and when sales start."
    if k == "deal":
        return (1 if mv > 0 else -1 if (m.get("de") or 0) > 1 else 0), w, "A purchase or stake sale brings debt or new shares first and profit later. " + (f"With debt at {m['de']:.1f} times shareholders' money, funding is the question to ask." if (m.get("de") or 0) > .7 else "It has little debt, so it can afford one; the price paid is the question to ask." if m.get("de") is not None else "Ask what was paid and how it is funded.")
    if k == "stop":
        return 0, w, "Lost output is usually a one-time cost. Ask how many days it lasts and whether customers wait or go elsewhere."
    if k == "sales":
        return (1 if mv > 0 else -1), w, f"Monthly sales are the first hard number of a quarter, and the market took these {'well' if mv > 0 else 'badly'}."
    if k == "biz":
        return (1 if mv > 0 else -1), w, f"An update like this comes a few weeks before the results, so it is the first look at the quarter. The market took it {'well' if mv > 0 else 'badly'}."
    if k == "other" or (k == "press" and w.get("source") == "NSE filing"):
        return 0, w, "The company filed this in the day before the move. No report we hold says it was the reason, so do not read the move as an answer to it."
    if k == "money":
        return (-1 if mv < 0 else 0), w, "New shares spread the same profit more thinly until the money earns something."
    if k == "people":
        return (-1 if mv < 0 else 0), w, "A change at the top matters most when results are already weak."
    if k == "price":
        return (1 if mv > 0 else 0), w, "Raising prices protects the margin only if customers keep buying. Watch the next two months of sales."
    if k == "rating":
        return (1 if mv > 0 else -1), w, "A credit rating changes what it pays to borrow, which matters most to lenders and firms with debt."
    return (1 if mv > 0 else -1), w, f"The market took it as {'good' if mv > 0 else 'bad'} news about this company alone" + (f": {e['note'][:1].lower() + e['note'][1:].split(':')[0].rstrip('.')}." if e.get("note") else ".")


def told(x):
    """One event as a sentence that names it: the day, what was filed or reported, what the share did, how to read it."""
    if x["kind"] == "results":
        return x["text"]
    if x["kind"] in ("none", "split"):
        return f"{x['on']}: {x['text']}"
    return f"{x['on']}: {x['title'].rstrip('. ')}. The share {'rose' if x['move'] > 0 else 'fell'} {pc(x['move'], 1)} that day. {x['text']}"


def news(con, i, m, q, p, name):
    """Newest first: the results and the big days of the last three months, each with how to read it."""
    out, now = [], W.because(con, i)
    since = (T.now().date() - timedelta(days=92)).isoformat()
    rx = C.reactions(con, i)
    r = results_read(q, rx[0] if rx and rx[0]["at"] >= (T.now().date() - timedelta(days=130)).isoformat() else None, p, None)
    past = W.past(con, i, 1, 8, since)
    if now and now["big"] and not any(e["on"] == now["on"] for e in past):
        past.insert(0, {"on": now["on"], "when": T.day(now["on"]), "move": round(now["day"], 1), "note": None if now["group"] is None else f"{cap(W.seg_word(now['seg']))} shares {'rose' if now['group'] > 0 else 'fell'} {W.pct(now['group'])} that day" + (", so much of it was the group." if now["group"] * now["day"] > 0 and abs(now["group"]) >= .4 * abs(now["day"]) else ": this was the company alone."), "why": [x for x in now["why"] if x["kind"] not in ("before", "group")][:2]})
    for e in past:
        v, w, text = day_read(e, m, q, name)
        if v is None:
            continue
        out.append({"on": e["when"], "at": e["on"], "title": W.cut(w["text"].split(". All prices")[0], 190) if w else ("Rose" if e["move"] > 0 else "Fell") + f" {pc(e['move'], 1)} with no reason published", "move": e["move"], "text": text, "v": v, "kind": (w or {}).get("kind") or "none", "url": (w or {}).get("url"), "source": (w or {}).get("source") or "NSE closing prices"})
    # two neighbouring days about one split are one event
    keep = []
    for x in sorted(out, key=lambda x: x["at"], reverse=True):
        y = next((y for y in keep if x["kind"] == y["kind"] == "split" and x["title"] == y["title"]), None)
        if y:
            y["more"] = f"It moved {x['move']:+.1f}% on {x['on']}."
        else:
            keep.append(x)
    if r:
        keep.append(r)
    keep.sort(key=lambda x: x["at"], reverse=True)
    recent = [x["v"] for x in keep[:4] if x["kind"] != "split"]
    s = sum(recent)
    if not keep:
        return None, "Nothing of note in three months: no big day, and no results we can match to a price.", []
    lead = next((x for x in keep if x["v"]), r or keep[0])
    return (1 if s > 0 else -1 if s < 0 else 0), told(lead), keep[:5]


def went_up(g):
    """Whether the force itself rose. The rupee's price is quoted as rupees for a dollar, so there a higher figure is a weaker rupee."""
    return (g["gauge"]["m3"] < 0) if g["id"] == "rupee" else (g["gauge"]["m3"] > 0)


def moved(g):
    a = g["gauge"]
    if g["id"] == "rupee":
        return f"The rupee has {'gained' if went_up(g) else 'lost'} {pc(a['m3'])} against the dollar in three months"
    return f"{a['name']} is {'up' if a['m3'] > 0 else 'down'} {f'{abs(a["m3"]):.2f} points' if a.get('pts') else pc(a['m3'])} in three months"


def ahead(sym, est, gauges, ns):
    """Forecast changes, outside forces that have really moved, and our own stories."""
    n, say = 0, []
    for x in ns:                                                               # what we found ourselves comes first
        n += {"up": 2, "down": -2}.get(x["mine"][0], 0)
        say.append([abs({"up": 2, "down": -2}.get(x["mine"][0], 0)) + .5, f"{x['mine'][1]}.", ["story", x["id"], x["title"], {"up": 1, "down": -1}.get(x["mine"][0], 0)]])
    y = next((r for r in est if r["name"] == "This year"), None)
    if y and y.get("n") and (y["up"] or 0) + (y["down"] or 0) >= 3 and (y["up"] or 0) != (y["down"] or 0) and max(y["up"] or 0, y["down"] or 0) >= 2 * min(y["up"] or 0, y["down"] or 0):
        up = (y["up"] or 0) > (y["down"] or 0)
        n += 1 if up else -1
        say.append([1.6, f"{int(y['up'] if up else y['down'])} of {int(y['n'])} analysts {'raised' if up else 'cut'} this year's profit forecast in the last 30 days" + (f"; the average is {pc(y['ch'])} {'higher' if y['ch'] > 0 else 'lower'} than three months ago" if y.get("ch") is not None and abs(y["ch"]) >= 1 and (y["ch"] > 0) == up else "") + ".", None])
    for g, eff, why in gauges:
        a = g["gauge"]
        if eff == "flat" or not a or a.get("m3") is None or g["id"] in ("gulf", "taxcut", "electric", "rules", "magnets", "tariffs", "rain"):
            continue
        big = abs(a["m3"]) >= (0.2 if a.get("pts") else 2.5 if g["id"] == "rupee" else 7)
        if not big:
            continue
        s = 1 if went_up(g) == (eff == "rise") else -1
        n += s
        say.append([1.2, f"{moved(g)}, which {'helps' if s > 0 else 'hurts'} it: {why[:1].lower() + why[1:].rstrip('.')}.", ["driver", g["id"], g["name"], s]])
    say.sort(key=lambda x: -x[0])
    if not say:
        return None, "No forecast change, outside force or story of ours points either way.", []
    return (1 if n >= 1 else -1 if n <= -1 else 0), " ".join(x[1] for x in say[:3]), [x[2] for x in say if x[2]][:3]


def chart(con, i, m):
    sc = TR.chart_part(con, i)
    stg = (sc[3] or {}).get("stage")
    over, off = m.get("over200"), m.get("offhi")
    if not stg or stg == "Too young to call" or over is None:
        return None, "Fewer than 200 sessions of prices, so its long trend cannot be read yet."
    rise = m.get("rise200")
    where = f"The price is {pc(over)} {'above' if over >= 0 else 'below'} its 200-day average" if over is not None else "The price is near its long average"
    tail = f". It is {pc(off)} under its high of the year." if off is not None and off <= -3 else ", close to its high of the year." if off is not None else "."
    if stg == "Uptrend":
        if (over or 0) >= 30:
            return 0, f"{where}, which is rising. Buyers are in control, but this is far for a share to run ahead of its average, and late buyers often get a better price."
        return 1, f"{where}, which is rising" + (f", and {pc(off)} under its high of the year." if off is not None and off <= -3 else ", and it is close to its high of the year.")
    if stg == "Downtrend":
        return -1, f"{where}, which is falling{tail}"
    if stg == "Losing its trend":
        return 0, f"{where}, which has not turned down yet{tail} The rise has stopped."
    return 0, f"{where}, but the average is not rising yet{tail}"


def managers(fl, i):
    r = fl["rows"].get(i, {"buy": 0, "sell": 0, "net": 0})
    k = r["buy"] + r["sell"]
    if k < 5:
        return None, f"Only {k or 'no'} active fund{'' if k == 1 else 's'} traded it in {T.month(fl['month'])}, too few to say anything."
    z = (r["buy"] >= 1.4 * r["sell"] and r["net"] > 0) - (r["sell"] >= 1.4 * r["buy"] and r["net"] < 0)
    return z, f"Across all active funds {r['buy']} bought and {r['sell']} sold in {T.month(fl['month'])}, net \u20b9{abs(r['net']):,.0f} crore {'bought' if r['net'] > 0 else 'sold'}."


def rivals_did(v, n):
    """What the chosen fund's rivals did with one share over the last three files, in words. It is shown beside the reading and does not vote."""
    if n is None:
        return None
    ps, b, s = v["months"][-3:], [], []
    for f in v["funds"][1:]:
        if f["files"]:
            m = [(v["mv"].get(f["key"], {}).get(p) or {}).get("m", {}).get(n) for p in ps]
            c, z = sum(x[2] or 0 for x in m if x), sum(x[3] or 0 for x in m if x)
            if abs(z) >= 10:                                                   # a tenth of a point of that fund
                (b if c > 0 else s).append(f["name"])
    return "; ".join(x for x in (f"{T.joined(b)} bought" if b else "", f"{T.joined(s)} sold" if s else "") if x) + f" in the three months to {T.month(ps[-1])}." if b or s else None


# ---------- five kinds of investor ----------
ok3 = lambda v, f: None if v is None else bool(f(v))


def ways(m, u, q, est):
    """The same share through five ways of investing. Each check: (passed, words if passed, words if not)."""
    y = next((r for r in est if r["name"] == "This year"), None)
    fac = m["pe"] / m["pe_usual"] if m.get("pe") and m.get("pe_usual") else None
    arm = m.get("arm")
    g = lambda k: m.get(k)
    W_ = [
        ("Quality", "Buys fine businesses and holds them", [
            (ok3(g("roe5"), lambda v: v >= 15), f"earned {g('roe5') or 0:.0f}% a year on shareholders' money over five years", f"earned only {g('roe5') or 0:.0f}% a year on shareholders' money over five years"),
            (None if arm else ok3(g("roce5"), lambda v: v >= 18), f"makes {g('roce5') or 0:.0f}% a year on the capital it uses, over five years", f"makes only {g('roce5') or 0:.0f}% a year on the capital it uses, over five years"),
            (ok3(g("de"), lambda v: v < .5), "has little debt", f"owes {g('de') or 0:.1f} times what shareholders own"),
            (ok3(g("cash"), lambda v: v >= 85), "turns its profit into cash", f"has turned only {g('cash') or 0:.0f}% of its profit into cash"),
            (ok3(fac, lambda v: v <= 1.1), "is no costlier than usual", f"costs {m.get('pe') or 0:.0f} times earnings against its usual {m.get('pe_usual') or 0:.0f}")]),
        ("Growth at a fair price", "Pays up for growth, within reason", [
            (ok3(g("eps5"), lambda v: v >= 15), f"has grown profit {g('eps5') or 0:.0f}% a year for five years", f"has grown profit only {g('eps5') or 0:.0f}% a year for five years" if (g("eps5") or 0) >= 0 else "has seen profit shrink over five years"),
            (ok3(q.get("op"), lambda v: v >= 12), f"grew {pn(q)} {q.get('op') or 0:.0f}% last quarter", f"{f'grew {pn(q)} only' if (q.get('op') or 0) >= 0 else f'saw {pn(q)} fall'} {abs(q.get('op') or 0):.0f}% last quarter"),
            (ok3(q.get("sales"), lambda v: v >= 12), f"grew sales {q.get('sales') or 0:.0f}% last quarter", f"{'grew sales only' if (q.get('sales') or 0) >= 0 else 'saw sales fall'} {abs(q.get('sales') or 0):.0f}% last quarter"),
            (ok3(g("peg"), lambda v: v <= 1.5), f"has a P/E only {g('peg') or 0:.1f} times its growth rate", f"has a P/E {g('peg') or 0:.1f} times its growth rate"),
            (ok3(g("loss"), lambda v: v == 0), "has not lost money in ten years", f"lost money in {g('loss') or 0} of the last ten years")]),
        ("Bargain", "Wants a margin of safety", [
            (ok3(g("pe"), lambda v: v <= 15) if fac is None else fac <= .8, f"costs {m.get('pe') or 0:.0f} times earnings" + (f" against its usual {m['pe_usual']:.0f}" if fac else ""), f"costs {m.get('pe') or 0:.0f} times earnings" + (f", no discount to its usual {m['pe_usual']:.0f}" if fac else "")),
            (ok3(g("offhi"), lambda v: v <= -30), f"has fallen {abs(g('offhi') or 0):.0f}% from its high", f"is only {abs(g('offhi') or 0):.0f}% below its high"),
            (ok3(g("loss"), lambda v: v == 0), "has stayed profitable for ten years", f"lost money in {g('loss') or 0} of the last ten years"),
            (ok3(g("de"), lambda v: v < 1), "can carry its debt", f"owes {g('de') or 0:.1f} times what shareholders own"),
            (ok3(m.get("rk_ey"), lambda v: v >= 60), "earns more for its whole price than most companies", "earns less for its whole price than most companies")]),
        ("Cycle", "Buys an industry in its bad years", [
            (None if arm else ok3(g("opm_hi"), lambda v: v < 70), "is not at the top of its margin range", f"has a margin better than in {g('opm_hi') or 0:.0f}% of its past years"),
            (ok3(fac, lambda v: v < .95), "is cheaper than its usual", "is not cheaper than its usual"),
            (ok3(g("rank"), lambda v: v < 50), "is out of favour", f"has beaten {g('rank') or 0:.0f}% of the market over a year"),
            (ok3(g("over200"), lambda v: v < 15), "has not run ahead of its average price", f"stands {g('over200') or 0:.0f}% above its 200-day average"),
            (ok3(g("de"), lambda v: v < .7), "can survive a bad year", f"owes {g('de') or 0:.1f} times what shareholders own")]),
        ("Trend", "Owns what is already rising", [
            (ok3(g("stack"), bool), "stands above its 50, 150 and 200-day averages, in that order", "does not stand above its averages in the right order"),
            (ok3(g("rise200"), bool), "has a rising 200-day average", "has a 200-day average that is not rising"),
            (ok3(g("offhi"), lambda v: v >= -25), "is within a quarter of its high", f"is {abs(g('offhi') or 0):.0f}% below its high"),
            (ok3(g("rank"), lambda v: v >= 70), f"has beaten {g('rank') or 0:.0f}% of the market over a year", f"has beaten only {g('rank') or 0:.0f}% of the market over a year"),
            (ok3((y or {}).get("n") and (y["up"] or 0) - (y["down"] or 0), lambda v: v >= 0), "is not having its forecasts cut", "is having its forecasts cut")])]
    out = []
    for name, idea, ch in W_:
        k = [c for c in ch if c[0] is not None]
        if len(k) < 3:
            out.append({"name": name, "idea": idea, "v": None, "word": "Cannot say", "text": "Too few of its checks can be answered.", "n": sum(c[0] for c in k), "of": len(k), "checks": []})
            continue
        y_, n_ = [c[1] for c in k if c[0]], [c[2] for c in k if not c[0]]
        s = len(y_) / len(k)
        v = 1 if s >= .8 else -1 if s <= .4 else 0
        a, z = T.joined(y_[:2]), T.joined(n_[:2])
        text = (f"It {a}." if not n_ else f"It {a}, but it {z}." if v == 1 or y_ and v == 0 else f"It {z}" + (f", though it {y_[0]}." if y_ else "."))
        out.append({"name": name, "idea": idea, "v": v, "word": {1: "Buy", 0: "Wait", -1: "Leave it"}[v], "text": text, "n": len(y_), "of": len(k), "checks": [[bool(c[0]), cap(c[1] if c[0] else c[2])] for c in k]})
    return out


# ---------- one share ----------
SHORT = {"business": ("the business is improving", "the business is getting worse"), "price": ("the price is on the cheap side", "the price is high"), "news": ("the latest news helped", "the latest news hurt"), "ahead": ("conditions ahead are improving", "conditions ahead are getting harder"), "chart": ("the share is in a rising trend", "the share is in a falling trend"), "managers": ("other funds are buying", "other funds are selling")}
FIRST = ["ahead", "business", "news", "price", "chart", "managers"]


def verdict(a, mv):
    yes, no = [k for k in Q if a[k] == 1], [k for k in Q if a[k] == -1]
    avoid = mv == "avoid"
    if len(yes) >= 3 and len(no) <= 1 and not {"business", "price", "chart"} & set(no) and not avoid:
        return "buy", yes, no
    if len(no) >= 3 and len(yes) <= 1 or avoid and len(no) >= 2 and len(yes) <= 2:
        return "sell", yes, no
    return "wait", yes, no


def line(v, yes, no, a):
    f = lambda ks, s: T.joined([SHORT[k][s] for k in FIRST if k in ks][:2])
    if v == "buy":
        return cap(f(yes, 0)) + "." + (f" Against it, {f(no, 1)}." if no else "")
    if v == "sell":
        return cap(f(no, 1)) + "." + (f" In its favour, {f(yes, 0)}." if yes else "")
    if yes and no:
        return cap(f(yes, 0)) + ", but " + f(no, 1) + "."
    if yes:
        return cap(f(yes, 0)) + ", but there is not enough else to go on yet."
    if no:
        return cap(f(no, 1)) + ", and nothing pulls the other way yet."
    return "Nothing stands out either way."


def change(v, a, m, u, nx, est, links):
    """What would move the case, with the figure to watch."""
    out, pe, us, px = [], u.get("pe"), m.get("pe_usual"), u.get("price")
    if a["price"] == -1 and pe and us and pe > us * 1.1:
        out.append(f"A better price. At its usual {us:.0f} times earnings the share would be about {rs(px * us / pe)}, against {rs(px)} now. That is arithmetic, not a target.")
    if m.get("over200") is not None and px:
        avg = px / (1 + m["over200"] / 100)
        if a["chart"] == -1:
            out.append(f"A close back above its 200-day average, now {rs(avg)}.")
        elif v == "buy" or a["chart"] == 1:
            out.append(f"A close below its 200-day average, now {rs(avg)}, would end the rising trend.")
    if a["business"] == -1:
        out.append("A quarter in which operating profit grows again.")
    elif v == "buy":
        out.append("A quarter in which operating profit grows more slowly than sales.")
    if a["ahead"] == -1:
        y, bad = next((r for r in est if r["name"] == "This year"), None) or {}, [x[2] for x in links if x[3] < 0 and x[0] == "driver"]
        if (y.get("down") or 0) > (y.get("up") or 0):
            out.append("Analysts raising forecasts instead of cutting them.")
        elif bad:
            out.append(f"A turn in what is hurting it from outside: {T.joined(bad)}.")
    if nx:
        out.append(f"Results on {T.day(nx)}.")
    return out[:4]


def asks(a, m, q, u, events, drv, notes, name):
    """Questions for a meeting with the company, each from something we could see and could not explain. The most pointed first."""
    out, op, sl = [], q.get("op"), q.get("sales")
    for n in notes:
        out.append([n["ask"], f"From our story: {n['title']}"])
    e = next((x for x in events if x["kind"] == "none" and abs(x["move"] or 0) >= 4), None)
    if e:
        out.append([f"The share {'rose' if e['move'] > 0 else 'fell'} {pc(e['move'], 1)} on {e['on']} and nothing was published. What happened?", "NSE closing prices; no filing or headline found"])
    if op is not None and sl is not None and sl > 0 and op < sl - 5:
        out.append([f"Sales grew {pc(sl)} but {pn(q)} {'grew only ' + pc(op) if op >= 0 else 'fell ' + pc(op)} in the quarter to {q['q']}. Which cost rose, and how much of it can you pass on?", f"Quarterly results, {q['q']}"])
    if q.get("m0") is not None and q.get("m1") is not None and not q.get("lender") and q["m1"] >= q["m0"] + 3:
        out.append([f"The margin went from {q['m0']:.0f}% to {q['m1']:.0f}% in a year. How much of that is cheaper material, and how much will stay?", f"Quarterly results, {q['q']}"])
    if m.get("cash") is not None and 0 < m["cash"] < 60 and not m.get("arm"):
        out.append([f"Only {pc(m['cash'])} of five years' profit arrived as cash. What is it tied up in, and when does it come back?", "Cash flow statements, five years"])
    if m.get("roce_was") and m.get("roce") is not None and m["roce"] < m["roce_was"] - 4 and not m.get("arm"):
        out.append([f"Return on capital has gone from {m['roce_was']:.0f}% to {m['roce']:.0f}% in three years. Which of the new investments has not paid yet?", "Yearly accounts"])
    if (m.get("de") or 0) > 1.2 and not m.get("arm"):
        out.append([f"Debt is {m['de']:.1f} times shareholders' money. What level are you aiming for, and by when?", "Balance sheet"])
    for g, eff, why in drv:
        x = g["gauge"]
        if x and x.get("m3") is not None and not x.get("pts") and eff in ("fall", "rise") and abs(x["m3"]) >= 7 and went_up(g) != (eff == "rise"):
            out.append([f"{moved(g)}. How long do your contracts protect you, and what happens after that?", "Market prices"])
    if a["price"] == -1 and u.get("need") is not None and u.get("g5") is not None and u["need"] >= u["g5"] + 5:
        out.append([f"The share price needs cash profit to grow {u['need']:.0f}% a year for ten years, against past sales growth of {u['g5']:.0f}%. Where would that come from?", "Our own working from the price and the accounts"])
    out.append(["What would make you change this year's plan, and which number would show it first?", None])
    seen, keep = set(), []
    for x in out:
        if x[0] not in seen:
            seen.add(x[0]); keep.append(x)
    return keep[:7]


def every(con):
    """isin -> the reading of every company we hold accounts for. The heavy part: once a day, in the quiet run."""
    return B.mem(("readings", N.mark(N.FILE), N.mark(D.FILE)), lambda: _every(con))


def _every(con):
    f, U, sy, mv, sg, fl = B.facts(con), C.universe(con), N.ids(con), model.views(con), R.segments(con), B.flows(con)
    traded = {i for i, in con.execute("SELECT DISTINCT entity FROM price_daily NOT INDEXED WHERE date = ?", (last_day(con),))}
    M = I.measure_all(con, sorted(i for i in f if i.startswith("INE") and (i in traded or i in U)))
    notes, G = {}, {}
    for n in N.read():
        for s, side, say in n["shares"]:
            if s in sy:
                notes.setdefault(sy[s][0], []).append({"id": n["id"], "title": n["title"], "ask": n["asks"].get(s) or n["asks"]["*"], "mine": [side, say]})
    board = {r["id"]: r for r in D.board(con, None)["rows"]}
    for g in D.read():
        for s in g["shares"]:
            G.setdefault(s[0], []).append((board[g["id"]] | {"id": g["id"], "name": g["name"]}, s[1], s[2]))
    nxt = dict(con.execute("SELECT isin, min(event_date) FROM catalyst_calendar WHERE kind = 'results' AND event_date >= ? GROUP BY isin", (T.now().date().isoformat(),)))
    out = {}
    for i, m in M.items():
        u, x = U.get(i) or {}, f.get(i) or {}
        sym, nm = x.get("symbol"), N.person(i, con) or x.get("name")
        q, est = quarter(con, i), (C.estimates(sym) or {}).get("rows") or []
        A, say, mine, drv = {}, {}, notes.get(i, []), G.get(sym, [])
        A["business"], say["business"] = business(m, q)
        A["price"], say["price"] = price(m, u)
        A["news"], say["news"], events = news(con, i, m, q, A["price"], nm)
        A["ahead"], say["ahead"], links = ahead(sym, est, drv, mine)
        A["chart"], say["chart"] = chart(con, i, m)
        A["managers"], say["managers"] = managers(fl, i)
        w = mv.get(i) or {}
        c, yes, no = verdict(A, w.get("view"))
        lead = next((x for x in mine if (x["mine"][0] == "up" and c == "buy") or (x["mine"][0] == "down" and c == "sell")), None)
        out[i] = {"isin": i, "symbol": sym, "name": nm, "seg": sg.get(i) or "Other", "case": c, "word": WORD[c], "line": line(c, yes, no, A), "yes": len(yes), "no": len(no), "known": sum(a is not None for a in A.values()),
                  "why": f"{lead['mine'][1]}." if lead else None, "story": [lead["id"], lead["title"]] if lead else None,
                  "six": [{"key": k, "q": Q[k], "v": A[k], "a": SAYS.get(k, SAY)[A[k]], "text": say[k]} for k in Q], "links": links, "news": events, "ways": ways(m, u, q, est), "change": change(c, A, m, u, nxt.get(i), est, links), "asks": asks(A, m, q, u, events, drv, mine, nm),
                  "model": {"view": w["view"], "label": w["label"], "text": w["text"]} if w else None, "price": rnd(u.get("price"), 1), "day": rnd(u.get("d1")), "m3": rnd(u.get("m3")), "y1": rnd(u.get("y1")), "mcap": rnd(u.get("mcap"), 0), "next": T.day(nxt[i]) if i in nxt else None, "q": q.get("q")}
    return out


LIGHT = ("isin", "symbol", "name", "seg", "case", "word", "line", "yes", "no", "known", "why", "story", "model", "price", "day", "m3", "y1", "mcap", "next")
ORDER = {"buy": 0, "sell": 1, "wait": 2}


def table(con, key, all_=False):
    """The list for one fund: what it, its benchmark and its rivals hold, or every company we follow."""
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}

    def build():
        E, v = every(con), R.versus(con, key)
        ix, last = {r[3]: n for n, r in enumerate(v["rows"])}, v["months"][-1]
        me, bw = v["w"][v["funds"][0]["key"]].get(last) or {}, v["b"].get(last) or {}
        rows = [{k: E[i][k] for k in LIGHT} | {"six": [x["v"] for x in E[i]["six"]], "me": round(me.get(ix.get(i), 0), 2), "b": round(bw.get(ix.get(i), 0), 2)} for i in (E if all_ else dict.fromkeys(I.pool(con, key))) if i in E]
        rows.sort(key=lambda r: (ORDER[r["case"]], -(r["yes"] - r["no"]) if r["case"] != "sell" else r["yes"] - r["no"], -max(r["me"], r["b"]), -(r["mcap"] or 0)))
        return {"found": True, "on": T.day(last_day(con)), "month": T.month(last), "rows": rows, "n": len(rows), "count": {k: sum(r["case"] == k for r in rows) for k in WORD}, "heads": list(Q.values()), "rules": __doc__.split("The case, by fixed rules")[1].split("`ways`")[0], "src": SRC}
    return B.mem(("reading", key, all_, N.mark(N.FILE), N.mark(D.FILE)), build)


SRC = [["Results", "Company accounts as collected by Screener; results filing times from the NSE", "https://www.screener.in", "filed"], ["Prices and volumes", "NSE closing prices", "https://www.nseindia.com/all-reports", "filed"], ["Forecast changes", "Yahoo Finance, analyst counts over 30 days", "https://finance.yahoo.com", "outside"],
       ["What funds did", "Each fund house's monthly portfolio file", None, "filed"], ["Stories", "Company calls and filings, each quoted with its page", None, "filed"], ["The case", "Our own fixed rules. Not tested as a strategy", None, "ours"]]


def last_day(con):
    return con.execute("SELECT max(date) FROM price_daily WHERE entity = 'INE585B01010' AND close > 0").fetchone()[0]


def one(con, key, i):
    """One company in full, with the chosen fund's weight and what its rivals did."""
    B.fresh(con)
    r = every(con).get(i)
    if not r:
        return {"found": False, "why": "We give no reading here. The six questions need at least one full year of group accounts and a price, and we do not hold both for this company yet."}
    r = r | {"found": True, "on": T.day(last_day(con)), "me": None, "b": None, "rivals": None, "src": SRC}
    if key in B.base(con)["schemes"]:
        v = R.versus(con, key)
        n = next((j for j, x in enumerate(v["rows"]) if x[3] == i), None)
        r |= N.held(v, i) | {"rivals": rivals_did(v, n)}
    return r


HOME = "s-uti-utitransportationandlogistics"


def _selftest(con=None):
    fx = {"id": "rupee", "name": "The rupee", "gauge": {"name": "US dollar in rupees", "m3": -3.1}}
    assert ahead("X", [], [(fx, "fall", "Exports")], [])[0] == -1 and ahead("X", [], [(fx, "rise", "Pays in dollars")], [])[0] == 1 and "rupee has gained 3%" in ahead("X", [], [(fx, "fall", "Exports")], [])[1]      # fewer rupees for a dollar is a stronger rupee: bad for an exporter
    oil = {"id": "oil", "name": "Oil", "gauge": {"name": "Brent crude oil", "m3": -12.1}}
    assert ahead("X", [], [(oil, "fall", "Fuel")], [])[0] == 1
    z = dict.fromkeys(Q, 0)
    assert verdict(z | {"business": 1, "ahead": 1, "news": 1}, None)[0] == "buy" and verdict(z | {"business": 1, "ahead": 1, "news": 1}, "avoid")[0] == "wait"
    assert verdict(z | {"business": 1, "ahead": 1, "news": 1, "price": -1}, None)[0] == "wait" and verdict(z | {"business": -1, "chart": -1, "news": -1}, None)[0] == "sell" and verdict(z | {"price": -1, "chart": -1}, "avoid")[0] == "sell"
    assert amount("order worth Rs 1,250 crore and Rs. 50 lakh") == 1250 and amount("no sum") is None
    con = con or sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    import time
    t0 = time.time()
    E = every(con)
    print(f"{len(E)} companies in {time.time() - t0:.0f} s")
    t = table(con, HOME)
    assert len(E) > 450 and t["n"] >= 45 and all(r["case"] in WORD and len(r["six"]) == 6 and len(r["ways"]) == 5 and 1 <= len(r["asks"]) <= 7 for r in E.values()), t.get("n")
    assert not any(r["case"] == "buy" and (r["model"] or {}).get("view") == "avoid" for r in E.values())          # the model's avoid list always stops a buy
    s = str(E) + str(t)
    assert "nan" not in re.findall(r"\bnan\b", s) and not re.search(r"House Q|House Q", s, re.I) and "None%" not in s and "None " not in " ".join(x["text"] for r in E.values() for x in r["six"])
    o = one(con, HOME, "INE323A01026")
    assert o["found"] and o["b"] > 0 and not one(con, HOME, "nothing")["found"]
    return t


if __name__ == "__main__":
    t = _selftest()
    print("reading ok", t["count"])
