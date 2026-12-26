"""Unusual things worth a look, found by fixed rules in public filings, fund files and prices.

Each find says what happened in one sentence, gives the figures behind it with their source, and stops there. A find is a reason to look,
not a call. Rules (the same for every fund):
  holders   someone who must report bought or sold at least 0.3% of the company, or a promoter kept buying, in the last 100 days
  deals     a named seller or buyer moved at least 25 crore rupees in the exchange's bulk and block list, last 21 days
  rivals    at least two rival funds changed their share count the same way over the last three files, by 0.4% of a fund in all, and none the other way
  alone     the fund is at least 0.6 points above or below the benchmark and no rival is on the same side; or a benchmark share of 0.6% or more that no fund in the category owns
  winners   at least five of India's twenty best long-run funds own a share this fund holds less of than its benchmark
  apart     price and profit went opposite ways over a year
  nonews    a move at least 1.8 times the usual size, on at least twice the usual volume, with no filing or headline found (last six sessions)
  owners    foreign or Indian institutions changed their stake by at least 4 points in a year
  brokers   the highest and lowest published targets are far apart, or nearly every recent estimate change went one way
"""
import json, re, sqlite3
from datetime import date, timedelta
from pathlib import Path

import boat as B
import company as C
import investors as I
import model
import notes as N
import rivals as R
import today as T
import why as W

HERE = Path(__file__).resolve().parent
MOST = 130
ORDER = ["holders", "rivals", "apart", "winners", "nonews", "alone", "owners", "brokers"]
KIND = {"holders": "Big holders", "rivals": "Rival funds", "alone": "Rival funds", "winners": "Best long-run funds", "apart": "Price against profit", "nonews": "Moved without news", "owners": "Shareholding change", "brokers": "Brokers"}
SMALL = {"llp", "llc", "fzco", "plc", "huf", "fmr", "gqg", "sbi", "hdfc", "icici", "uti", "lic", "ii", "iii", "svf", "de", "fil", "amc", "jp", "bnp", "ubs"}


def cr(x):
    return "\u20b9{:,.0f} crore".format(x) if x >= 100 else "\u20b9{:,.1f} crore".format(x)


def pc(x, d=1):
    return f"{abs(x):.{d}f}%"


def who(s):
    """Filing names in capitals become readable, without the legal tail."""
    s = re.sub(r"\s+", " ", s or "").strip()
    s = re.sub(r"\s*\((through|formerly|acting|de|huf|under).*?\)", "", s, flags=re.I)
    s = re.sub(r"^(m/s\.?|funds under the management of)\s*", "", s, flags=re.I)
    if re.search(r"\bgqg\b", s, re.I):
        return "GQG Partners"
    s = re.sub(r"(?i)^fmr llc.*", "Fidelity (FMR and FIL)", s)
    s = re.sub(r"(?i)^svf .*meerkat.*", "SoftBank Vision Fund II", s)
    s = re.sub(r"(?i)\s*under its various schemes|\s*through its various.*|\s+a/c$|,? under.*schemes?$", "", s)
    if s.isupper():
        s = " ".join(w if w.lower() in SMALL else w.capitalize() for w in s.split())
    s = " ".join(w.upper() if w.lower() in {"sbi", "hdfc", "icici", "uti", "gqg", "lic", "llp", "llc", "huf"} else w for w in s.split())
    return re.sub(r"\b(Private|Pvt\.?) (Limited|Ltd\.?)$", "", s).strip(" ,.")


def dates(s):
    """'13-NOV-2024 to 17-NOV-2026' -> two ISO dates."""
    d = []
    for a, m, y in re.findall(r"(\d{2})-([A-Z]{3})-(\d{4})", (s or "").upper()):
        d.append(f"{y}-{'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split().index(m) + 1:02d}-{a}")
    return d


def marks(n):
    return ",".join("?" * len(n))


def holders(con, ids, end):
    a, rows, seen, out = (end - timedelta(100)).isoformat(), {}, set(), {}
    for i, h, p, side, mode, pct, aft, td, at, url in con.execute(f"SELECT isin, holder, promoter, side, mode, pct, after_pct, trade_dates, announced_at, attachment FROM holder_trade WHERE isin IN ({marks(ids)}) AND announced_at >= ? ORDER BY announced_at", (*ids, a)):
        k = (i, h, side, pct, aft, td)
        if k in seen or not pct:
            continue
        seen.add(k)
        rows.setdefault((i, h, side), []).append((pct, aft, dates(td), at[:10], url, mode, p))
    for (i, h, side), x in rows.items():
        tot, prom = sum(r[0] for r in x), bool(x[-1][6]) and not re.search(r"mutual fund|asset management", h, re.I)   # one fund house ticks 'promoter' by mistake
        issue = any("prefer" in (r[5] or "").lower() for r in x)
        if tot < 0.3 and not (prom and side == "buy" and len(x) >= 3):
            continue
        d = sorted(y for r in x for y in r[2])
        name, verb = who(h), "bought" if side == "buy" else "sold"
        span = f"on {T.day(d[0])}" if d and d[0] == d[-1] else f"between {T.day(d[0])} and {T.day(d[-1])}" if d else ""
        out.setdefault(i, []).append({"who": name, "prom": prom, "side": side, "pct": round(tot, 2), "after": x[-1][1], "span": span, "n": len(x), "issue": issue, "on": x[-1][3], "url": x[-1][4], "last": d[-1] if d else x[-1][3]})
    return out


def deals(con, ids, end):
    a, got = (end - timedelta(21)).isoformat(), {}
    for d, kind, i, c, side, q, px in con.execute(f"SELECT DISTINCT deal_date, kind, isin, client, side, qty, price FROM large_deal WHERE kind IN ('bulk', 'block') AND isin IN ({marks(ids)}) AND deal_date >= ? AND qty * price > 0", (*ids, a)):
        got.setdefault((d, i), {}).setdefault((who(c), side.upper()), {}).setdefault(kind, []).append(q * px / 1e7)
    out = {}
    for (d, i), x in got.items():
        t = {}
        for (c, side), k in x.items():
            v = max(sum(set(y)) if kind == "bulk" else sum(y) for kind, y in k.items())   # one trade can stand in both lists
            t.setdefault(c, {})[side] = v
        net = {c: s.get("BUY", 0) - s.get("SELL", 0) for c, s in t.items()}
        rows = sorted(((c, v) for c, v in net.items() if abs(v) >= 25 and abs(v) > 0.2 * sum(t[c].values())), key=lambda r: -abs(r[1]))
        if rows:
            out.setdefault(i, []).append({"on": d, "rows": [[c, round(v)] for c, v in rows], "px": None})
    return out


def ask(kind, i, title, text, facts, src, side="look", score=1.0, on=None):
    return {"id": f"{kind}-{i}", "k": kind, "kind": KIND[kind], "isin": i, "title": title, "text": text, "facts": facts, "src": src, "side": side, "score": round(score, 2), "on": on}


def of_holders(con, ids, nm, end, rv=()):
    H, D, out = holders(con, ids, end), deals(con, ids, end), []
    also = {}
    for i in set(H) | set(D):
        for c in {(x["who"], x["side"]) for x in H.get(i, [])} | {(c, "buy" if v > 0 else "sell") for x in D.get(i, []) for c, v in x["rows"]}:
            also.setdefault(c, set()).add(i)
    for i in set(H) | set(D):
        h, d = sorted(H.get(i, []), key=lambda r: -r["pct"]), sorted(D.get(i, []), key=lambda r: r["on"], reverse=True)
        facts, src, n = [], [], nm[i]
        for r in h[:4]:
            facts.append([("Promoter " if r["prom"] else "") + r["who"], f"{'Bought' if r['side'] == 'buy' else 'Sold'} {r['pct']:.2f}% of the company {r['span']}" + (", as a new share issue" if r["issue"] else "") + (f"; now holds {r['after']:.2f}%" if r["after"] is not None else "")])
            src.append([f"{r['who']}: stake change", f"Takeover-rule disclosure to the NSE, {T.day(r['on'])}", r["url"], "filed"])
        for x in d[:2]:
            for c, v in x["rows"][:5]:
                facts.append([c, f"{'Bought' if v > 0 else 'Sold'} {cr(abs(v))} on {T.day(x['on'])}"])
            src.append([f"Named buyers and sellers, {T.day(x['on'])}", "NSE bulk and block deal list", None, "filed"])
        if d and (not h or d[0]["on"] >= h[0]["last"]):
            x = d[0]; s = [r for r in x["rows"] if r[1] < 0]; b = [r for r in x["rows"] if r[1] > 0]
            big = x["rows"][0]
            src.sort(key=lambda r: r[1] != "NSE bulk and block deal list")           # the card shows the first source: it must be the one for its title
            tot = sum(v for _, v in s) or sum(v for _, v in b)
            if s and b:
                gs, gb = s[0][0], ", ".join(r[0] for r in b[:3])
                title, text = f"{n}: large holders sold, fund houses bought", f"On {T.day(x['on'])} {gs}{' and ' + str(len(s) - 1) + ' others' if len(s) > 1 else ''} sold {cr(-sum(v for _, v in s))}. The buyers were {gb}{' and others' if len(b) > 3 else ''}."
            else:
                title = f"{n}: {big[0]} {'bought' if big[1] > 0 else 'sold'} {cr(abs(tot))} in one day"
                text = f"{T.day(x['on'])}. " + "The other side is not named, because no single buyer or seller reached the reporting line."
            on, side, score = x["on"], "down" if s and not b else "look", 3 + min(3, abs(tot) / 800)
        else:
            r = h[0]
            on = r["last"]
            if r["prom"]:
                if r["side"] == "sell":
                    title, side, score = f"{n}: the promoter sold {pc(r['pct'])} of the company", "down", 3 + min(3, r["pct"] / 2)
                    text = f"{r['who']} sold {r['span']} and now holds {r['after']:.1f}%. Ask what the money is for." if r["after"] is not None else f"{r['who']} sold {r['span']}."
                elif r["issue"]:
                    title, side, score = f"{n}: new shares were issued to the promoter", "look", 2.2 + min(2, r["pct"] / 3)
                    text = f"{r['who']} took {pc(r['pct'])} of the company in new shares {r['span']}. Check whether it paid in cash or with a business it already owned."
                else:
                    title, side, score = f"{n}: the promoter keeps buying in the market", "up", 2.6
                    text = f"{r['who']} bought {r['n']} times {r['span']}, {r['pct']:.2f}% in all. Small amounts, but steady."
            else:
                title = f"{n}: {r['who']} {'bought' if r['side'] == 'buy' else 'sold'} {pc(r['pct'])} of the company"
                side, score = "up" if r["side"] == "buy" else "down", 2 + min(2, r["pct"] / 2)
                text = f"The holder reported it {T.day(r['on'])}, for trades {r['span']}." + (f" It {'now' if r['side'] == 'buy' else 'still'} owns {r['after']:.1f}%." if r["after"] is not None else "")
                o = next((y for y in h[1:] if y["side"] != r["side"]), None)
                if o:
                    text += f" {o['who']} was on the other side of the market, {'buying' if o['side'] == 'buy' else 'selling'} {pc(o['pct'])}."
        lead = (x["rows"][0][0], "buy" if x["rows"][0][1] > 0 else "sell") if d and (not h or d[0]["on"] >= h[0]["last"]) else (h[0]["who"], h[0]["side"])
        more = [nm[j] for j in also.get(lead, ()) if j != i]
        if more and not re.search(r"mutual fund", lead[0], re.I):
            text += f" {lead[0]} also {'bought' if lead[1] == 'buy' else 'sold'} {' and '.join(more[:3])} in the last hundred days."
        mate = next((y for y in rv if y.split()[0].lower() in lead[0].lower()), None)
        if mate:
            text += f" The same house runs the {mate} rival fund."
        out.append(ask("holders", i, title, text, facts, src, side, score, on))
    return out


def of_rivals(con, v, nm):
    f = [x for x in v["funds"] if x["files"]]
    ps, me, out = v["months"][-3:], f[0]["key"], []
    lab, p = [T.day(q + "-28")[3:] for q in ps], v["months"][-1]
    net, ups = {}, {}
    for x in f:
        aum = (x["size"] or 0)
        for q in ps:
            for i, m in ((v["mv"][x["key"]].get(q) or {}).get("m") or {}).items():
                net.setdefault(i, {}).setdefault(x["key"], []).append((q, m))
    for n, by in net.items():
        i, sm = v["rows"][n][3], {}
        if i not in nm:                                                        # sold by everyone since, or not a listed Indian share
            continue
        for k, ms in by.items():
            b = sum(m[3] or 0 for _, m in ms)
            if abs(b) >= 10:
                sm[k] = b
        up, dn = [x for x in f[1:] if sm.get(x["key"], 0) > 0], [x for x in f[1:] if sm.get(x["key"], 0) < 0]
        mine = sm.get(me, 0)
        side = up if len(up) >= 2 and not dn else dn if len(dn) >= 2 and not up else None
        if not side or sum(abs(sm[x["key"]]) for x in side) < 40:
            continue
        bought = side is up
        if (mine > 0) == bought and mine:
            continue
        w, wb = v["w"][me].get(p, {}).get(n, 0), v["b"].get(p, {}).get(n, 0)
        facts = [[x["name"], f"{'Added' if sm[x['key']] > 0 else 'Cut'} {abs(sm[x['key']]) / 100:.2f}% of its fund; now {v['w'][x['key']].get(p, {}).get(n, 0):.2f}%"] for x in side]
        facts.append(["Your fund", (f"{'Added' if mine > 0 else 'Cut'} {abs(mine) / 100:.2f}%" if mine else "No real change") + f"; now {w:.2f}%, benchmark {wb:.2f}%"])
        out.append(ask("rivals", i, f"{nm[i]}: {len(side)} rival funds {'bought' if bought else 'sold'}, you {'did the opposite' if mine else 'did not'}", f"No rival went the other way. Counting real changes in shares held between {lab[0]} and {lab[-1]} the side is clear: " + (", ".join(x["name"] for x in side[:-1]) + " and " + side[-1]["name"]) + ".", facts,
                       [["Share counts, adjusted for splits and bonuses", f"Each fund house's own portfolio files, {lab[0]} to {lab[-1]}", None, "filed"], ["Change as a share of the fund", "Worked out by us from the share count and that month's price", None, "ours"]], "up" if bought else "down", 2.6 + len(side) * .3 + sum(abs(sm[x["key"]]) for x in side) / 300, B.month_end(con, p)))
    for n in set(v["b"].get(p, {})) | set(v["w"][me].get(p, {})):
        i, wb = v["rows"][n][3], v["b"].get(p, {}).get(n, 0)
        w, o = v["w"][me].get(p, {}).get(n, 0) - wb, [v["w"][x["key"]].get(p, {}).get(n, 0) - wb for x in f[1:]]
        if i in nm and abs(w) >= .6 and len(o) >= 3 and all((y < .1) if w > 0 else (y > -.1) for y in o):
            facts = [["Your fund", f"{w + wb:.2f}%"], ["Benchmark", f"{wb:.2f}%"]] + [[x["name"], f"{y + wb:.2f}%"] for x, y in zip(f[1:], o)]
            out.append(ask("alone", i, f"{nm[i]}: you are the only one {'above' if w > 0 else 'below'} the benchmark", f"You hold {abs(w):.1f} points {'more' if w > 0 else 'less'} than the benchmark. None of the {len(o)} rivals has the same view. This is a position to be sure about.", facts,
                           [["Weights", f"Each fund house's own portfolio file, {T.day(p + '-28')[3:]}", None, "filed"], ["Benchmark weights", "Worked out by us from NSE's members, prices and free float", None, "ours"]], "look", 2.4 + abs(w), B.month_end(con, p)))
    return out


def of_nobody(con, v, nm):
    """A benchmark share that no fund in the category owns."""
    f, p, out, U = [x for x in v["funds"] if x["files"]], v["months"][-1], [], C.universe(con)
    for n, wb in v["b"].get(p, {}).items():
        i = v["rows"][n][3]
        if i not in nm or wb < .6 or any(v["w"][x["key"]].get(p, {}).get(n, 0) >= .02 for x in f):
            continue
        ever = [q for q in v["months"] if any(v["w"][x["key"]].get(q, {}).get(n, 0) >= .02 for x in f)]
        u = U.get(i) or {}
        out.append(ask("alone", i, f"{nm[i]}: {wb:.1f}% of the benchmark, and no fund in your group owns it", (f"The last to hold it was in the files for {T.day(ever[-1] + '-28')[3:]}. " if ever else f"None has owned it since our files begin in {T.day(v['months'][0] + '-28')[3:]}. ") + "If it does well, every one of them loses to the benchmark together, and the first to own it is alone.", [["Benchmark weight", f"{wb:.2f}%"], ["Funds that own it", f"0 of {len(f)}"], ["Share price, one year", f"{u['y1']:+.0f}%" if u.get("y1") is not None else "Not known"], ["Price to earnings", f"{u['pe']:.0f} times" if u.get("pe") else "Not meaningful"], ["Sales, quarter to " + (u.get("q") or ""), f"{u['yoy']:+.0f}% on a year before" if u.get("yoy") is not None else "Not known"]],
                       [["Weights", f"Each fund house's own portfolio file, {T.day(p + '-28')[3:]}", None, "filed"], ["Benchmark weights", "Worked out by us from NSE's members, prices and free float", None, "ours"]], "look", 3 + wb, B.month_end(con, p)))
    return out


def of_winners(con, key, v, nm):
    b, out, f = I.best(con, key), [], {x["key"]: x for x in v["funds"]}
    for r in b["rows"]:
        if r["own"] < 5 or r["isin"] not in nm or r["me"] >= r["b"] * .75 and r["me"] >= .5:
            continue
        add, cut = r["in"], r["out"]
        if cut > add:
            continue
        x = [b["funds"][j] for j, w, d in r["f"][:5]]
        facts = [[b["funds"][j]["name"], f"{w:.2f}% of the fund" + (f", {d.lower()}" if d else "")] for j, w, d in r["f"][:6]] + [["Your fund", f"{r['me']:.2f}%; benchmark {r['b']:.2f}%"]]
        out.append(ask("winners", r["isin"], f"{r['name']}: {r['own']} of India's 20 best ten-year funds own it, " + ("you do not" if r["me"] < .05 else "you hold less than your benchmark"), (f"{add} of them bought more in the last three months, {cut or 'none'} sold. " if add else "None of them sold in the last three months. ") + "These managers were picked on ten-year returns alone, not on their view of transport.", facts,
                       [["Who the 20 are", f"Highest ten-year return over their own benchmark among {b['of']} diversified funds; AMFI, {b['on']}", "https://www.amfiindia.com/research-information/other-data/scheme-performance", "ours"], ["What they hold", "Each fund house's own portfolio files", None, "filed"]], "up", 1.8 + r["own"] * .2 + add * .35, None))
    return out


def of_price(con, key, ids, nm):
    U, M, out = C.universe(con), {}, []
    est = I.est(con) if hasattr(I, "est") else {}
    for i in ids:
        u = U.get(i)
        if not u:
            continue
        m = I.measures(con, i, U, est) or {}
        q, y, pr = m.get("q"), u.get("y1"), m.get("qeps")
        s = m.get("qsales")
        if y is not None and pr is not None and s is not None and 0 < abs(pr) < 300 and s > 0:
            ob = next((x for x in C.results(con, i).get("rows", [])[:1]), {})
            src = [["Share price change", f"NSE closing price, one year to {T.day(con.execute('SELECT max(date) FROM price_daily WHERE entity=?', (i,)).fetchone()[0])}", None, "ours"], ["Sales and profit", f"Company results for the quarter to {q}, as shown by Screener", f"https://www.screener.in/company/{u['symbol'].replace('&', '%26')}/", "filed"]]
            facts = [["Share price, one year", f"{y:+.1f}%"], [f"Profit, quarter to {q}", f"{pr:+.0f}% on a year before"], [f"Sales, quarter to {q}", f"{s:+.0f}% on a year before"], ["Price to earnings", f"{u['pe']:.0f} times" if u.get("pe") else "Not meaningful"]] + ([["Own usual price to earnings", f"{m['pe_usual']:.0f} times (middle of {m['pe_n']} year ends)"]] if m.get("pe_usual") else [])
            if y <= -10 and pr >= 15 and s >= 10:
                out.append(ask("apart", i, f"{nm[i]}: profit up {pr:.0f}%, share price down {abs(y):.0f}%", f"Sales grew {s:.0f}% as well. Either the market expects the profit to fall back, or it is looking elsewhere." + (f" At {u['pe']:.0f} times earnings it sits below its own usual {m['pe_usual']:.0f}." if m.get("pe_usual") and u.get("pe") and u["pe"] < .9 * m["pe_usual"] else ""), facts, src, "up", 2 + min(2, (pr - y) / 60), None))
            elif y >= 30 and pr <= -10:
                out.append(ask("apart", i, f"{nm[i]}: share price up {y:.0f}%, profit down {abs(pr):.0f}%", "The price has run ahead of the last results. The next set has to show the recovery it already assumes.", facts, src, "down", 2 + min(2, (y - pr) / 80), None))
        fi, di = u.get("fiich"), u.get("diich")
        if fi is not None and di is not None and (abs(fi) >= 4 or abs(di) >= 4):
            big, oth = (fi, di) if abs(fi) >= abs(di) else (di, fi)
            a = "Foreign institutions" if big is fi else "Indian institutions"
            pr_ = u.get("proch") or 0
            facts = [["Foreign institutions", f"{u['fii']:.1f}% now, {fi:+.1f} points in a year"], ["Indian institutions", f"{u['dii']:.1f}% now, {di:+.1f} points in a year"], ["Promoters", f"{u['promoter']:.1f}% now, {u['proch'] or 0:+.1f} points in a year" if u.get("promoter") else "None: no promoter group"]]
            text = (f"{'Indian' if big is fi else 'Foreign'} institutions took the other side, {oth:+.1f} points." if big * oth < 0 and abs(oth) >= 1.5 else f"The promoters' share fell {abs(pr_):.1f} points, through a sale or new shares." if pr_ <= -3 else "No other group moved as much.") + ("" if y is None else f" The share has {'risen' if y > 0 else 'fallen'} {abs(y):.0f}% over the year." if abs(y) >= .5 else " The share is where it was a year ago.")
            out.append(ask("owners", i, f"{nm[i]}: {a.replace('Foreign', 'foreign')} {'raised' if big > 0 else 'cut'} their stake by {abs(big):.1f} points in a year", text, facts, [["Shareholding by group", "Company filing to the exchange each quarter, as shown by Screener", f"https://www.screener.in/company/{u['symbol'].replace('&', '%26')}/#shareholding", "filed"]], "up" if big > 0 else "down", 1 + min(2, abs(big) / 5), None))
    return out


def of_nonews(con, ids, nm):
    out = []
    ds = [r[0] for r in con.execute("SELECT DISTINCT date FROM price_daily WHERE entity = ? ORDER BY date DESC LIMIT 6", ("INE585B01010",))]
    for i in ids:
        for d in ds:
            b = W.because(con, i, d)
            if b and b["on"] == d and b["odd"] and (b["vol"] or 0) >= 2 and abs(b["day"]) >= 1.8 * (b["usual"] or 9):
                out.append(ask("nonews", i, f"{nm[i]}: {'rose' if b['day'] > 0 else 'fell'} {re.search(r'[\d.]+%', b['say']).group(0)} and nobody has said why", b["say"] + f" We found no filing and no headline for {T.day(d)}.", [["Move that day", f"{b['day']:+.1f}%"], ["Usual daily move", f"{b['usual']:.1f}%"], ["Volume against usual", f"{b['vol']:.1f} times"], [f"{b['seg']}, middle share", f"{b['group']:+.1f}%" if b["group"] is not None else "Not known"]],
                               [["Price and volume", f"NSE, {T.day(d)}", None, "filed"], ["Filings and headlines searched", "NSE announcements, Economic Times and Mint feeds, from the evening before to the close", None, "ours"]], "look", 1.6 + min(2, abs(b["day"]) / 5) + (d == ds[0]) * .8, d))
                break
    return out


def of_brokers(con, ids, nm):
    out, est = [], None
    for i in ids:
        s = B.facts(con).get(i, {}).get("symbol")
        e = C.estimates(s) if s else None
        n = next((x for x in (e or {}).get("rows", []) if x["name"] == "This year"), None)
        if n and (n["n"] or 0) >= 8 and (n["up"] or 0) + (n["down"] or 0) >= 6:
            up, dn = n["up"] or 0, n["down"] or 0
            if max(up, dn) >= 5 * max(1, min(up, dn)):
                raised = up > dn
                out.append(ask("brokers", i, f"{nm[i]}: analysts are {'raising' if raised else 'cutting'} forecasts almost in step", f"In the last month {up} raised and {dn} cut their profit forecast for this year. Worth asking what they have seen since the last results.", [["Raised, last 30 days", str(up)], ["Cut, last 30 days", str(dn)], ["Analysts counted", str(n["n"])], ["Their earnings forecast, this year", f"\u20b9{n['eps']:,.1f} a share (estimate)"]], [["Broker estimates, assumed by them and not by us", f"Yahoo Finance consensus, {e['on']}", f"https://finance.yahoo.com/quote/{s.replace('&', '%26')}.NS/analysis/", "outside"]], "up" if raised else "down", 1.3 + min(1.5, max(up, dn) / 12), None))
    return out


def finds(con, key):
    B.fresh(con)
    return B.mem(("finds", key), lambda: _finds(con, key))


def _finds(con, key):
    v = R.versus(con, key)
    p, me = v["months"][-1], v["funds"][0]["key"]
    live = set(v["b"].get(p, {})) | {n for f in v["funds"] if f["files"] for n in v["w"][f["key"]].get(p, {})}
    size = {n: max(v["b"].get(p, {}).get(n, 0), v["w"][me].get(p, {}).get(n, 0) * 2, max((v["w"][f["key"]].get(p, {}).get(n, 0) for f in v["funds"][1:] if f["files"]), default=0) / 2) for n in live}
    live = sorted(live, key=lambda n: -size[n])[:MOST]                        # a broad fund's list is cut at the shares that matter to it
    ids = [v["rows"][n][3] for n in live if v["rows"][n][3].startswith("INE")]
    nm = {i: N.person(i, con) or v["rows"][n][1] for n in live for i in [v["rows"][n][3]]}
    end, mv, out, why = date.fromisoformat(con.execute("SELECT max(date) FROM price_daily WHERE kind = 'stock'").fetchone()[0]), model.views(con), [], {}
    for name, fn in (("holders", lambda: of_holders(con, ids, nm, end, [f["name"] for f in v["funds"][1:]])), ("rivals", lambda: of_rivals(con, v, nm)), ("nobody", lambda: of_nobody(con, v, nm)), ("winners", lambda: of_winners(con, key, v, nm)), ("price", lambda: of_price(con, key, ids, nm)), ("nonews", lambda: of_nonews(con, ids, nm)), ("brokers", lambda: of_brokers(con, ids, nm))):
        out += fn()
    seg = {r[3]: r[2] for r in v["rows"]}
    for x in out:
        i = x["isin"]
        h, m = N.held(v, i), mv.get(i)
        x |= {"symbol": (B.facts(con).get(i) or {}).get("symbol"), "name": nm[i], "seg": seg.get(i), "me": h["me"], "b": h["b"], "model": {"view": m["view"], "label": m["label"]} if m else None, "when": T.day(x["on"]) if x["on"] else None}
        x["title"] = nm[i] + x["title"][x["title"].find(": "):] if ": " in x["title"] else x["title"]      # one name for a share on every page
        x["score"] += min(1.2, max(h["me"], h["b"]) / 5)                       # a share that matters to the fund comes first
        if m and m["view"] == "avoid" and x["side"] == "up":
            x["side"], x["score"] = "look", x["score"] - 1.5                    # never put forward as a buy
    out.sort(key=lambda x: -x["score"])
    return {"found": True, "rows": out, "n": len(ids), "end": T.day(end.isoformat()), "month": T.day(p + "-28")[3:], "counts": {KIND[k]: sum(x["kind"] == KIND[k] for x in out) for k in ORDER}, "rules": __doc__.split("\n\n")[1]}


def _selftest(con=None):
    assert dates("13-NOV-2024 to 17-NOV-2026") == ["2024-11-13", "2026-11-17"] and who("SBI MUTUAL FUND") == "SBI Mutual Fund" and who("SVF II Meerkat (DE) LLC").startswith("SoftBank")
    own = con is None
    con = con or sqlite3.connect(f"file:{(HERE.parent / 'data/research.db').as_posix()}?mode=ro", uri=True)
    f = _finds(con, "s-uti-utitransportationandlogistics")
    assert f["rows"] and all(x["src"] and x["facts"] and x["title"] for x in f["rows"])
    assert not any(x["side"] == "up" and (x["model"] or {}).get("view") == "avoid" for x in f["rows"])
    assert not re.search(r"\bhedg|House Q|House Q", json.dumps(f), re.I)
    if own:
        con.close()


if __name__ == "__main__":
    _selftest()
    print("ideas ok")
