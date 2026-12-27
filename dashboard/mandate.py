"""What one fund may own, and how much room is left under each limit.

  profile(con, k)            the fund's rulebook: its filed document, SEBI's category rule, and a test for its theme
  may(con, k, isin)          (state, why): core, side (allowed, but only inside the part left for other shares), ask (nobody can tell from public papers), no
  checks(con, u, f, w)       every limit we can measure, with the room left. w replaces the fund's weights for a what-if
  after(con, u, isin, ...)   the same limits once a trade is done
  panel(con, u, f)           the rulebook as the page shows it, with the document's own words

The theme test follows the fund's own benchmark: a share fits when the theme index holds it, or when it is in the same line of business as a member.
Everything read from a document by rule is 'inferred'; the quote and the link sit beside it. Room, never advice.
"""
import json
import re

import boat as B
import pm
import today as T

SEBI = {"doc": "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2026/1774024028162.pdf", "name": "SEBI Master Circular for Mutual Funds, 20 March 2026"}
SAID = {"one": "Paragraph 13.1, item 1 (page 197): at most 10% of a scheme in one company's shares.", "free": "Paragraph 13.1 (page 197) exempts sector, thematic and index funds from the 10% limit on one company.",
        "house": "Paragraph 13.1, item 5 (page 199): all schemes of a fund house together may own at most 10% of a company's voting shares."}
BROAD = re.compile(r"nifty ?(50|100|200|500|next 50|total market|(mid|small|largemid|midsmall)cap.*|100 equal weight|500 multicap.*|500 shariah|dividend.*|200 quality 30|500 value 50|100 esg)|s&p bse (sensex|100|200|500|150 midcap|250 smallcap)|bse (1000|250 largemidcap|quality)", re.I)
OWNERS = {"Nifty MNC", "Nifty PSE", "BSE PSU", "BSE Select Business Groups"}      # about who owns the company, not what it does: membership is the only test
# used only when a theme fund is measured against a broad index: words in its name -> our sector names
WORDS = ((r"\bbank|financ|\bbfsi\b", {"Financials"}), (r"pharma|health", {"Healthcare"}), (r"technolog|\bteck\b|digital|\bit fund", {"Information technology", "Telecom", "Media"}), (r"\bauto", {"Automobiles"}), (r"consum|fmcg|gennext", {"Consumer goods", "Consumer services", "Consumer durables", "Automobiles", "Telecom", "Media", "Textiles"}),
         (r"infra", {"Construction", "Capital goods", "Power", "Telecom", "Oil, gas and coal", "Construction materials", "Services", "Realty", "Metals and mining"}), (r"energy|\bpower\b", {"Power", "Oil, gas and coal", "Capital goods"}), (r"realty|real estate|housing", {"Realty", "Construction materials", "Consumer durables", "Financials"}))
KIND = {"equity": "Shares", "large": "Large companies", "mid": "Mid-size companies", "small": "Small companies", "side": "Shares outside the main theme or size", "abroad": "Foreign shares", "debt": "Cash and bonds", "gold": "Gold, silver, commodities", "trusts": "Property and infrastructure trusts", "funds": "Units of other funds", "futures": "Futures and options"}
FLOORS = {"Large Cap": {"Large": 80}, "Mid Cap": {"Mid": 65}, "Small Cap": {"Small": 65}, "Large & Mid Cap": {"Large": 35, "Mid": 35}, "Multi Cap": {"Large": 25, "Mid": 25, "Small": 25}}
SIZES = {"Large": "large", "Mid": "mid", "Small": "small"}
r1 = lambda x: None if x is None else round(float(x), 1)


def lines_of(con):
    """scheme key -> its newest filed document."""
    def build():
        if not T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'fund_mandate'"):
            return {}
        return {f"s-{r['house']}-{__import__('fund_positions').norm(r['scheme'])}": dict(r) for r in T.rows(con, "SELECT * FROM fund_mandate ORDER BY announced_at, rowid")}
    return pm.mem("mandate_docs", build)


def trade_of(con):
    """isin -> (its line of business, our sector)"""
    return pm.mem("mandate_ind", lambda: dict(con.execute("SELECT isin, basic_industry FROM company_classification WHERE basic_industry IS NOT NULL ORDER BY snapshot_date")))


def profile(con, k):
    def build():
        t = pm.tables(con)
        b = t["bench"].get(k) or {"legs": [("NIFTY 500", 1.0)], "category": None, "name": None, "scheme": k, "kind": "stand-in"}
        s = next((s for s in pm.desk_list(con)["schemes"] if s["key"] == k), None)
        cat, doc = pm.CAT(b["category"]) or "", lines_of(con).get(k)
        L = json.loads(doc["lines"]) if doc else []
        first = lambda kind: next((x for x in L if x["kind"] == kind), None)
        name = (b.get("scheme") or "") + " " + (s["name"] if s else "")
        out = {"key": k, "cat": cat, "doc": doc, "lines": L, "sizes": {}, "side": None, "theme": None, "names": 30 if re.search("focused", cat, re.I) else None, "one": 10}
        eq = first("equity") or first("large") or first("mid") or first("small")
        out["eq"] = (eq["lo"], eq["hi"]) if eq else None
        side = first("side") or first("abroad")
        out["side"] = side["hi"] if side else None
        if s and s["passive"] or re.search(r"\bindex\b|\betf\b", cat, re.I):
            return {**out, "kind": "index", "one": None}
        for c, need in FLOORS.items():
            if re.fullmatch(c.replace(" ", r"\s*") + r"( fund)?", cat, re.I):
                own = {z: next((x["lo"] for x in L if x["kind"] == SIZES[z]), v) or v for z, v in need.items()}
                return {**out, "kind": "size", "sizes": own, "side": out["side"] if out["side"] is not None else (100 - sum(own.values()) if len(own) < 3 else None)}
        if pm.theme(cat):
            ix = [i for i, _ in b["legs"]]
            narrow = [i for i in ix if not BROAD.fullmatch(i)]
            out["one"] = None
            if narrow and b["kind"] != "stand-in":
                p = B.base(con)["newest"]
                mem = {i for n in narrow for i in pm.mem(("mandate_ix", n), lambda: {r[0] for r in con.execute("SELECT isin FROM index_weight WHERE index_name = ? AND period = (SELECT max(period) FROM index_weight WHERE index_name = ?)", (n, n))})} or set(pm.bench_w(con, k, p))
                biz, nm = {}, B.facts(con)
                if not set(narrow) & OWNERS:
                    for i in mem:
                        if i in trade_of(con) and i in nm:
                            biz.setdefault(trade_of(con)[i], nm[i]["symbol"])
                bw, secs = pm.bench_w(con, k, B.base(con)["newest"]), {}
                for i, x in bw.items():
                    secs[nm.get(i, {}).get("sector")] = secs.get(nm.get(i, {}).get("sector"), 0) + x
                return {**out, "kind": "theme", "theme": {"name": T.joined(narrow), "mem": mem, "biz": biz, "secs": secs, "words": None}, "core": out["eq"][0] if out["eq"] else 80}
            words = set().union(*(v for rx, v in WORDS if re.search(rx, name, re.I)))
            return {**out, "kind": "theme" if words else "open theme", "theme": {"name": "its theme", "mem": set(), "biz": {}, "words": words} if words else None, "core": out["eq"][0] if out["eq"] else 80}
        return {**out, "kind": "mixed" if re.search(r"hybrid|advantage|multi asset|savings|children|retire|allocation", cat, re.I) else "open"}
    return pm.mem(("mandate", k), build)


def may(con, k, isin):
    """(state, why). Fails closed: what cannot be told from public papers is 'ask', unless the fund already holds the share."""
    s, why = _may(con, k, isin)
    b = B.base(con)["schemes"].get(k)
    if s == "ask" and b and b["live"] and isin in B.pos_of(con, k, b["last"]):
        return "side", why.split(" Its document")[0].split(" We hold no")[0] + " The fund already holds it, so its house has accepted it."
    return s, why


def _may(con, k, isin):
    p, f = profile(con, k), B.facts(con).get(isin)
    if not f:
        return "ask", "We hold no data on this share."
    out = lambda what: ("side", f"{what} Its document leaves up to {p['side']:.0f}% of the fund for such shares.") if p["side"] else ("ask", f"{what} " + ("Its document names no room for such shares, so ask compliance first." if p["doc"] else "We hold no document for this fund, so ask compliance first."))
    if p["kind"] == "index":
        return ("core", "It is in the index this fund copies.") if isin in pm.bench_w(con, k, B.base(con)["newest"]) else ("no", "An index fund buys what its index holds, and this share is not in it.")
    if p["kind"] == "size":
        z = f["size"]
        if z in p["sizes"]:
            return "core", f"A {SIZES[z] if z != 'Mid' else 'mid-size'} company on AMFI's list, which is what this fund must mostly hold."
        return out(f"A {SIZES[z] if z != 'Mid' else 'mid-size'} company on AMFI's list, outside the fund's main size group.")
    if p["kind"] == "theme":
        t = p["theme"]
        if isin in t["mem"]:
            return "core", f"It is in the {t['name']}."
        x = trade_of(con).get(isin)
        if x and x in t["biz"]:
            return "core", f"Same line of business as {t['biz'][x]} in your benchmark ({x})."
        if t["words"] is not None:
            return ("core", f"{f['sector']} fits the fund's name; the document's own wording decides.") if f["sector"] in t["words"] else out(f"{f['sector']} does not match the fund's name.")
        if not x and t["biz"] and t["secs"].get(f["sector"], 0) >= 8:
            return "core", f"{f['sector']} is {t['secs'][f['sector']]:.0f}% of the {t['name']}. Its exact line of business is not on our files."
        return out(f"Outside the theme: {x or f['sector']} is not a line of business in the {t['name']}.")
    if p["kind"] == "open theme":
        return "ask", "This theme cannot be tested from public data, so its document and compliance decide."
    return "core", "This fund may own any listed company, inside the limits below."


def checks(con, u, f, w=None):
    """Each limit we can measure: have, limit, room. ok None = the limit does not apply or cannot be settled."""
    w, out = w or u["w"], []
    ks = u["ks"] or ([u["like"]] if u.get("like") else [])
    share = 1 - (u["cash"] or 0) / 100
    size = u["size"]

    def add(name, have, limit, kind, text, ok=0, url=None, unit="%"):
        room = (limit - have) if kind == "at most" else have - limit
        ok = (room >= -.05) if ok == 0 else ok
        out.append({"name": name, "have": r1(have), "limit": round(limit, 1) if limit % 1 else int(limit), "kind": kind, "ok": ok, "text": text, "room": r1(room), "crore": round(abs(room) / 100 * size) if size and unit == "%" else None, "url": url, "unit": unit})
    if len(ks) == 1:
        p = profile(con, ks[0])
        doc = p["doc"]["source"] if p["doc"] else None
        said = "The fund's own document" if doc else "SEBI's category rule"
        if p["eq"] and p["eq"][0] > 0 and u["cash"] is not None and p["kind"] != "index":
            have = 100 * share
            add("Money in listed shares", have, p["eq"][0], "at least", f"The fund's own document: {p['eq'][0]:.0f}% to {p['eq'][1]:.0f}% in shares. We count shares it holds directly, so futures and foreign shares are missing from our figure.", ok=True if have >= p["eq"][0] - .05 else None, url=doc)
        for z, v in p["sizes"].items():
            have = sum(x for i, x in w.items() if (f.get(i) or {}).get("size", "Small") == z) * share
            add(f"{z if z != 'Mid' else 'Mid-size'} companies", have, v, "at least", f"{said}: at least {v:.0f}% of the fund in {SIZES[z] if z != 'Mid' else 'mid-size'} companies on AMFI's list.", url=doc)
        if p["kind"] in ("theme", "size"):
            st = {i: may(con, ks[0], i)[0] for i in w}
            core = sum(x for i, x in w.items() if st[i] == "core") * share
            if p["kind"] == "theme":
                add("Money inside the theme", core, p["core"], "at least", f"{said}: at least {p['core']:.0f}% in the theme. We count a share as inside when the theme index holds it or a member runs the same kind of business.", ok=True if core >= p["core"] - .05 else None, url=doc)
            if p["side"]:
                other = sum(x for i, x in w.items() if st[i] != "core") * share
                add("Shares outside the " + ("theme" if p["kind"] == "theme" else "main size group"), other, p["side"], "at most", f"{said} leaves up to {p['side']:.0f}% for them.", url=doc)
        if p["names"]:
            add("Number of companies", sum(x > .01 for x in w.values()), p["names"], "at most", "SEBI's category rule for focused funds: at most 30 companies.", unit="")
        if w:
            i = max(w, key=w.get)
            nm = f.get(i, {}).get("symbol", i)
            if p["one"]:
                add(f"Largest company, {nm}", w[i] * share, 10, "at most", SAID["one"] + " A price rise can carry a holding past it; buying more would not be allowed.", url=SEBI["doc"])
            elif p["kind"] != "index":
                add(f"Largest company, {nm}", w[i] * share, 10, "at most", SAID["free"] + f" The benchmark holds {u['b'].get(i, 0):.1f}%.", ok=True if w[i] * share <= 10 else None, url=SEBI["doc"])
    if u["ks"] or u.get("like"):
        own = pm.owned(con, ks[0].split("-")[1])
        for v, i in sorted(((v, i) for i, v in own.items() if i in w and v >= 5), reverse=True)[:5]:
            out.append({"name": f"The house together owns {f[i]['symbol']}", "have": r1(v), "limit": 10, "kind": "at most", "ok": v < 10, "text": SAID["house"] + " Estimated from the schemes we hold and today's market value.", "room": r1(10 - v), "crore": None, "url": SEBI["doc"], "unit": "%"})
    return out


def after(con, u, isin, side, new, crore=0):
    """Two gates for a trade: may the fund own it, and does any limit break once it is done."""
    ks = u["ks"] or ([u["like"]] if u.get("like") else [])
    if len(ks) != 1:
        return []
    f, out = B.facts(con), []
    p = profile(con, ks[0])
    if side == "buy":
        st, why = may(con, ks[0], isin)
        out.append({"name": "Your fund's rulebook", "ok": st in ("core", "side"), "text": why})
    was, now = checks(con, u, f), checks(con, u, f, new)
    old = {c["name"].split(",")[0]: c for c in was}
    bad = [c for c in now if c["ok"] is False and not c["name"].startswith("The house") and (old.get(c["name"].split(",")[0], {}).get("ok") is not False or c["room"] < old[c["name"].split(",")[0]]["room"] - .05)]
    if side == "buy" and p["one"] and new.get(isin, 0) * (1 - (u["cash"] or 0) / 100) > 10:
        bad = [c for c in bad if not c["name"].startswith("Largest")] + [{"name": f"{f[isin]['symbol']} would be {new[isin] * (1 - (u['cash'] or 0) / 100):.1f}% of the fund", "kind": "at most", "limit": 10, "have": 0}]
    say = lambda c: c["name"] if not c["have"] else f"{c['name']}: {c['have']:.1f}{c.get('unit', '%')} against {c['kind']} {c['limit']}{c.get('unit', '%')}"
    out.append({"name": "Your fund's limits after the trade", "ok": not bad, "text": T.joined([say(c) for c in bad]) + "." if bad else f"None of the {len(now)} limits we can measure would be broken." if now else "No limit could be measured."})
    if side == "buy" and crore:
        cap = pm.mem("mcap", lambda: dict(con.execute("SELECT isin, mcap_cr FROM valuation_snapshot WHERE mcap_cr > 0"))).get(isin)
        have = pm.owned(con, ks[0].split("-")[1]).get(isin, 0)
        if cap:
            z = have + 100 * crore / cap
            out.append({"name": "The house's share of the company", "ok": z <= 10, "text": f"All schemes of the house would own about {z:.1f}% of it. The limit is 10% of the voting shares."})
    return out


def panel(con, u, f):
    """The rulebook as the page shows it."""
    ks = u["ks"] or ([u["like"]] if u.get("like") else [])
    if len(ks) != 1:
        return None
    p = profile(con, ks[0])
    share = 1 - (u["cash"] or 0) / 100
    split = {"core": 0.0, "side": 0.0, "ask": 0.0, "no": 0.0}
    odd = []
    for i, x in u["w"].items():
        s, why = may(con, ks[0], i)
        split[s] += x * share
        if s != "core" and p["kind"] != "open theme":
            odd.append((x, i, s, why))
    t = p["theme"]
    what = {"index": "An index fund: it holds what its index holds, so nothing here is an active choice.", "open": "It may own any listed company.", "mixed": "Shares and bonds: it may own any listed company with the share part.", "open theme": "A theme that public data cannot test. Read the document before a new name.",
            "size": "It must keep most of its money in " + T.joined([{"Large": "large", "Mid": "mid-size", "Small": "small"}[z] + " companies" for z in p["sizes"]]) + "." if p["sizes"] else "",
            "theme": f"A theme fund. We test a share against the {t['name']}: members and companies in the same line of business fit." if t and not t["words"] else "A theme fund measured against a broad index, so a share is tested only by whether its sector fits the fund's name."}[p["kind"]]
    seen = set()
    L = [x for x in p["lines"] if not (x["kind"] in seen or seen.add(x["kind"]))]
    return {"what": what, "kind": p["kind"], "lines": [{"name": KIND[x["kind"]], "lo": x["lo"], "hi": x["hi"], "text": x["what"]} for x in L], "quote": (p["doc"]["allocation"][:900] if p["doc"] else None), "url": p["doc"]["source"] if p["doc"] else None, "seen": T.day(p["doc"]["retrieved"][:10]) if p["doc"] else None,
            "split": {k: r1(v) for k, v in split.items()}, "odd": [{"isin": i if f[i]["ours"] else None, "symbol": f[i]["symbol"], "w": r1(x * share), "state": s, "text": why} for x, i, s, why in sorted(odd, reverse=True)[:8] if i in f], "nodd": len(odd),
            "not": ["Shares of the sponsor's own group: at most 25% of the fund (paragraph 13.1, item 6). We do not hold a list of each sponsor's group.", "Shares, bonds and futures together: at most 100% of the fund (paragraph 13.18). Futures are not in the monthly files we read."],
            "sebi": {"url": SEBI["doc"], "name": SEBI["name"]}, "verification": "inferred"}


def homes(con, key, isin):
    """The same manager's other funds: which of them may own this share, and what they hold."""
    who = [x["key"] for x in pm.tables(con)["who"].get(key, [])]
    b, out = B.base(con)["schemes"], []
    for k in dict.fromkeys(k for p in who for k in pm.members(con, p)):
        s, why = may(con, k, isin)
        u = pm.unit(con, k)
        out.append({"key": k, "name": b[k]["name"], "state": s, "text": why, "w": r1(pm.filed(u).get(isin, 0)), "b": r1(u["b"].get(isin, 0)), "bench": u["bench"]["name"]})
    return sorted(out, key=lambda x: (x["key"] != key, x["name"]))


def _selftest(con):
    B.fresh(con)
    b = B.base(con)["schemes"]
    f = B.facts(con)
    id_ = lambda s: next(i for i, x in f.items() if x["symbol"] == s and x["ours"])
    k = next(k for k in b if k.startswith("s-uti-") and "transportation" in k)
    p = profile(con, k)
    assert p["kind"] == "theme" and p["one"] is None and p["eq"] == (80, 100), {x: p[x] for x in ("kind", "one", "eq")}
    assert may(con, k, id_("EICHERMOT"))[0] == "core" and may(con, k, id_("INFY"))[0] in ("side", "ask") and may(con, k, id_("HDFCBANK"))[0] != "core"
    n = {"index": 0, "theme": 0, "size": 0, "open": 0, "mixed": 0, "open theme": 0}
    for q in b:
        if b[q]["live"]:
            z = profile(con, q)
            n[z["kind"]] += 1
            assert z["side"] is None or 0 <= z["side"] <= 100, (q, z["side"])
    big = [q for q in b if b[q]["live"] and profile(con, q)["cat"] == "Large Cap"][:3]
    for q in big:
        assert may(con, q, id_("TCS"))[0] == "core" and profile(con, q)["sizes"]["Large"] == 80, q
        c = {x["name"]: x for x in checks(con, pm.unit(con, q), f)}
        assert c["Large companies"]["have"] > 60, c
    return n


if __name__ == "__main__":
    import sqlite3
    c = sqlite3.connect(f"file:{(T.ROOT if hasattr(T, 'ROOT') else __import__('pathlib').Path(__file__).resolve().parents[1]) / 'data' / 'research.db'}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    print(_selftest(c))
    k = next(k for k in B.base(c)["schemes"] if k.startswith("s-uti-") and "transportation" in k)
    u = pm.unit(c, k)
    for x in checks(c, u, B.facts(c)):
        print(x["name"], x["have"], x["kind"], x["limit"], x["ok"], "room", x["room"], x["crore"])
    z = panel(c, u, B.facts(c))
    print(z["what"], z["split"], [(o["symbol"], o["w"], o["state"], o["text"]) for o in z["odd"]])
