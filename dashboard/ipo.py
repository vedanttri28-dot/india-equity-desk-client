"""New listings: what is on offer, who wanted it, what the grey market says, and where the money goes.

  page(con, key)         offers open, coming and just listed, a year of listings, and every prospectus read
  page(con, key, id)     one offer opened up: id = its exchange symbol, or p<number> for an older prospectus

Money figures come from the prospectus filed with SEBI and are used only when its own lines add up (scripts/fetch_ipo.py). Demand by kind of buyer is the
exchange's count. The grey market premium is an unofficial quote collected by InvestorGain: nobody regulates or verifies it, so it always carries its day and
that warning, and nothing else on the desk uses it. The points for and against are fixed rules with the figure in them. They are not a recommendation to apply.
"""
import json
import re
import statistics as st
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import edition
import notes as N
import today as T

OWN = N.mark(Path(__file__))
DEEP, LIVE = ROOT / "data/processed/ipo.json", ROOT / "data/processed/ipo_live.json"
KIND = {"loans": "Paying back loans", "build": "Plants, stores and equipment", "working": "Day-to-day working capital", "reach": "Marketing, technology and research", "buy": "Buying named companies", "group": "Money put into subsidiaries", "other": "Other named plans", "open": "No fixed plan", "costs": "Fees and costs"}
SELL = {"promoter": "Founder or promoter", "promoter group": "Promoter's family or group", "investor": "Investor", "other": "Other holder", "individual": "Individual", "corporate": "Company"}


def stamp():
    return tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in (DEEP, LIVE))


def sent(s):
    s = re.sub(r"\s+", " ", s or "").strip(" .,;")
    return (s[:1].upper() + s[1:]).replace("pre- payment", "pre-payment")


def money(c, uses, costs):
    """Rs crore by use, for one bar: what the company keeps by plan, its costs, and what goes to the people selling."""
    out = {k: 0.0 for k in KIND}
    for w, a, k in uses or []:
        out[k] += a
    out["costs"] = costs
    return {k: round(v, 1) for k, v in out.items() if v > 0} | {"sale": round(c["sale"], 1)}


def deep(u, x):
    """One prospectus, ready for the page."""
    c = x.get("cover")
    if not c:
        return None
    net = x.get("net")
    r = {"id": "p" + re.search(r"_(\d+)\.html", u)[1], "name": re.sub(r"(?i)\s+(limited|ltd\.?)$", "", x["name"].replace("​", "")).strip(), "on": x["on"], "isin": x.get("isin"), "pdf": x["pdf"], "fresh": round(c["fresh"], 1), "sale": round(c["sale"], 1), "total": round(c["total"], 1), "price": x.get("price")}
    if r["name"].isupper() and len(r["name"]) > 6:
        r["name"] = r["name"].title()
    r["bar"] = money(c, x.get("uses"), round(c["fresh"] - net, 2) if net else 0) if x.get("uses") or not c["fresh"] else None
    r["plans"] = [[sent(w), round(a, 1), k] for w, a, k in x.get("uses") or []]
    r["at"], r["shown"] = x.get("at"), x.get("shown") or 0
    r["sellers"] = [[n.title() if n.isupper() and len(n) > 8 else n, SELL.get(k, "Holder"), round(a, 1), cost] for n, k, a, cost, _ in sorted(x.get("sellers") or [], key=lambda s: -s[2])]
    return r


def book():
    def build():
        import fetch_ipo as F
        I = json.loads(DEEP.read_text(encoding="utf-8"))["issues"]
        D = {u: d for u, x in I.items() if (d := deep(u, x))}
        raw = json.loads(LIVE.read_text(encoding="utf-8")) if LIVE.exists() else {"rows": [], "made": None}
        today, L = T.now().date().isoformat(), []
        for r in raw["rows"]:
            d = D.get(r["pros"]) if r.get("pros") else None
            f, o = r.get("draft"), r.get("offer")
            top = r["price"] or (r["band"][-1] if r["band"] else None)
            if not d and o:                                                     # no final prospectus yet: the exchange's description, and the plans the draft already fixes
                d = {"id": r["sym"], "name": None, "on": f and f["on"], "isin": None, "pdf": f and f["pdf"], **o, "price": top, "at": f and f.get("at"), "shown": (f or {}).get("shown", 0), "draft": True,
                     "plans": [[sent(w), round(a, 1), k] for w, a, k in (f or {}).get("uses") or []], "sellers": [[n.title() if n.isupper() and len(n) > 8 else n, SELL.get(k, "Holder"), round(a, 1), c] for n, k, a, c, _ in sorted((f or {}).get("sellers") or [], key=lambda s: -s[2])], "bar": None}
                if f and f.get("uses"):
                    d["bar"] = money(o, f["uses"], 0)
                    d["bar"]["open"] = round(d["bar"].get("open", 0) + f["open"], 1)
                    d["plans"].append(["General purposes, and the costs of the offer. The draft leaves the split open", round(f["open"], 1), "open"])
                elif not o["fresh"]:
                    d["bar"] = {"sale": round(o["sale"], 1)}
            r["grey"] = [] if edition.hides("grey_market") else r["grey"]
            q = [x for x in r["grey"] if not r["listed"] or x[0] < r["listed"]]   # a quote on the listing day already knows the price
            g = q[-1] if q else None
            first, last = r.get("first"), r.get("last")
            z = {"id": r["sym"], "sym": r["sym"], "name": re.sub(r"(?i)\s+(limited|ltd\.?)(\s*-.*)?$", "", r["name"]).strip(), "open": r["open"], "close": r["close"], "listed": r["listed"], "band": r["band"], "price": top, "fixed": r["price"] is not None, "lot": r["lot"], "leads": r["leads"], "registrar": r["registrar"],
                 "bids": {k: [None if v[0] is None else round(v[0], 1), v[1], v[2]] for k, v in (r["bids"] or {}).items()}, "bids_at": r["bids_at"][:16], "final": r["final"], "grey": r["grey"], "g": g and [g[0], g[1], round(100 * g[1] / top, 1) if top else None], "url": None if edition.hides("grey_market") else r["grey_url"], "deep": d,
                 "words": re.sub(r"\s+", " ", r["size"] or "").strip() or None, "second": r.get("second"), "unclear": r.get("unclear") and not d}
            z["state"] = "listed" if r["listed"] and r["listed"] <= today else "coming" if (r["open"] or "9") > today else "open" if (r["close"] or "0") >= today else "closed" if (r["close"] or "0") >= (T.now().date() - timedelta(14)).isoformat() else "off"      # off: two weeks past the close and still no price on the NSE
            if first and r["price"]:
                z["rise"] = [round(100 * (first[0] / r["price"] - 1), 1), round(100 * (first[1] / r["price"] - 1), 1), round(100 * (last[0] / r["price"] - 1), 1) if last else None, last and T.day(last[1])]
            L.append(z)
        return {"live": L, "deep": D, "made": raw["made"], "grey": grade(L)}
    return B.mem(("ipobook", OWN, edition.hidden(), stamp(), T.now().date().isoformat()), build)


def grade(L):
    """How close the last quote before listing came to the first traded price. Counting only: no rule is tested and nobody could trade on it."""
    P = [[z["sym"], z["name"], z["g"][2], z["rise"][0]] for z in L if z.get("rise") and z["g"] and z["g"][2] is not None]
    if len(P) < 10:
        return {"rows": P}
    miss = [abs(a - b) for *_, a, b in P]
    up = [b for *_, a, b in P if a >= 10]
    flat = [b for *_, a, b in P if a < 2]
    return {"rows": P, "n": len(P), "miss": round(st.median(miss), 1), "far": round(sorted(miss)[int(.9 * (len(miss) - 1))], 1), "up": [len(up), sum(b > 0 for b in up), round(st.median(up), 1)] if up else None, "flat": [len(flat), sum(b > 0 for b in flat), round(st.median(flat), 1)] if flat else None, "below": sum(b < a for *_, a, b in P)}


def points(z, G):
    """Fixed rules on the figures of one offer: [side, sentence]. +1 speaks for it, -1 against, 0 is worth knowing."""
    out, d, b = [], z.get("deep") or {}, z.get("bids") or {}
    if d.get("total"):
        s = 100 * d["sale"] / d["total"]
        if s >= 60:
            out.append([-1, "All of the money goes to the holders who are selling. None of it reaches the company." if s > 99 else f"₹{round(s)} of every ₹100 goes to the holders who are selling and never reaches the company."])
        elif s <= 25:
            out.append([1, f"₹{round(100 - s)} of every ₹100 goes into the company." if s else "All of the money goes into the company; no holder sells."])
        else:
            out.append([0, f"₹{round(100 - s)} of every ₹100 goes into the company and ₹{round(s)} to holders who are selling."])
    if d.get("bar") and d["fresh"]:
        a = {k: 100 * v / d["fresh"] for k, v in d["bar"].items() if k != "sale"}
        grow = sum(a.get(k, 0) for k in ("build", "working", "reach", "buy", "group", "other"))
        if a.get("loans", 0) >= 50:
            out.append([-1, f"₹{round(a['loans'])} of every ₹100 the company receives pays back loans. That cuts interest, but builds nothing new."])
        if grow >= 60:
            out.append([1, f"₹{round(grow)} of every ₹100 the company receives has a named plan in the business."])
        if a.get("open", 0) >= 20:
            out.append([-1, f"₹{round(a['open'])} of every ₹100 the company receives has no fixed plan{' yet, or covers costs' if d.get('draft') else ''}."])
    S = [s for s in d.get("sellers") or [] if s[3] is not None and s[2] > 0]
    top = d.get("price") or z.get("price")
    if S and top:
        n, k, a, c = S[0]
        out.append([0, f"{n}, the largest seller, takes ₹{round(a):,} crore. Their shares cost " + (f"₹{c:,.2f} each on average, against a price of ₹{top:,.0f}: {round(top / c):,} times." if c >= .5 and top / c >= 1.5 else f"₹{c:,.2f} each on average, against a price of ₹{top:,.0f}." if c >= .5 else f"next to nothing, against a price of ₹{top:,.0f}.")])
        if "promoter" in k.lower() or "founder" in k.lower():
            out.append([-1, "The founder's side is selling, not only outside investors."])
    q, r, n = ((b.get(k) or [None])[0] for k in ("qib", "retail", "nii"))
    if q is not None:
        if q < 3:
            out.append([-1, f"Institutions bid for {q:g} times the shares kept for them, which is thin."])
        elif q >= 20:
            out.append([1, f"Institutions bid for {q:g} times the shares kept for them."])
        if r is not None and r > 3 * q:
            out.append([-1, f"Small investors were keener ({r:g} times) than institutions ({q:g} times)."])
    m, f = b.get("mf"), b.get("fii")
    if m and m[1] is not None and top and q is not None:
        out.append([1 if m[1] else -1, f"Mutual funds bid for {m[1] / 1e5:,.1f} lakh shares, ₹{m[1] * top / 1e7:,.0f} crore." if m[1] else "No mutual fund bid is recorded on the exchange, apart from any anchor shares."])
    if z.get("g") and z["g"][2] is not None:
        out.append([0, f"The grey market quoted ₹{z['g'][1]:g} over the price on {T.day(z['g'][0])}, {z['g'][2]:g}%. " + (f"Over {G['n']} listings such quotes missed the first price by {G['miss']} points in the middle case and by more than {G['far']} in one of ten." if G.get("n") else "Nobody checks these quotes.")])
    return out


SRC = [["Money, sellers and their cost", "final or red herring prospectus of each company", "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=12", "filed"], ["Dates, price band, demand by kind of buyer", "NSE, public issues", "https://www.nseindia.com/market-data/all-upcoming-issues-ipo", "filed"],
       ["Listing and latest prices", "NSE daily price files", "https://www.nseindia.com/all-reports", "filed"], ["Grey market premium", "InvestorGain: unofficial, unregulated and checked by nobody", "https://www.investorgain.com/report/live-ipo-gmp/331/", "outside"], ["Grouping of the plans, and the points for and against", "our own fixed rules", None, "ours"]]


def src():
    return [s for s in SRC if s[0] != "Grey market premium" or not edition.hides("grey_market")]


def page(con, key, i=None):
    if not DEEP.exists():
        return {"found": False, "why": "No prospectus has been read yet."}
    import front as F
    K = book()
    U = F.universe(con, key) if key in B.base(con)["schemes"] else {}
    if i:
        z = next((x for x in K["live"] if x["id"] == i), None)
        if not z:
            d = next((x for x in K["deep"].values() if x["id"] == i or i.startswith("IN") and x["isin"] == i), None)
            z = d and next((x for x in K["live"] if x["deep"] and x["deep"]["id"] == d["id"]), None) or d and {"id": d["id"], "sym": None, "name": d["name"], "state": "older", "listed": None, "open": None, "close": None, "price": d["price"], "deep": d, "bids": {}, "grey": [], "g": None}
        if not z:
            return {"found": True, "one": None, "miss": "We hold no prospectus or offer for this one. Prospectuses are read for the last twelve months, and back to 2021 for companies on the desk.", "kind": KIND, "src": src()}
        return {"found": True, "one": {**z, "points": points(z, K["grey"]), "days": {k: z.get(k) and T.day(z[k]) for k in ("open", "close", "listed")}}, "grade": {k: v for k, v in K["grey"].items() if k != "rows"}, "kind": KIND, "src": src()}
    nog = {"nog": 1} if edition.hides("grey_market") else {}
    slim = lambda z: nog | {k: z.get(k) for k in ("id", "sym", "name", "open", "close", "listed", "state", "band", "price", "g", "url", "rise", "lot")} | {"t": (z["bids"].get("total") or [None])[0], "q": (z["bids"].get("qib") or [None])[0], "r": (z["bids"].get("retail") or [None])[0], "mf": (z["bids"].get("mf") or [None, None])[1], "grey": z["grey"][-14:] if z["state"] != "listed" else [],
                                                                                                                                  "total": (z["deep"] or {}).get("total"), "bar": (z["deep"] or {}).get("bar"), "fresh": (z["deep"] or {}).get("fresh"), "say": [p for p in points(z, K["grey"]) if p[0]][:3] if z["state"] not in ("listed", "off") else []}
    on = {z["deep"]["id"]: z["id"] for z in K["live"] if z["deep"]}
    deep_ = [{k: d[k] for k in ("id", "name", "on", "isin", "total", "fresh", "sale", "bar")} | {"go": on.get(d["id"], d["id"]), "mine": d["isin"] in U, "w": round(U[d["isin"]][3], 2) if d["isin"] in U else 0} for d in sorted(K["deep"].values(), key=lambda d: d["on"], reverse=True)]
    return {"found": True, "live": [slim(z) for z in K["live"]], "deep": deep_, "grade": K["grey"], "kind": KIND, "unread": sum(1 for d in deep_ if not d["bar"]), "made": K["made"] and T.day(K["made"]) + ", " + K["made"][11:16], "src": src()}


def _selftest(con=None):
    import sqlite3
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    import reading as X
    z = {"deep": {"total": 100, "sale": 80, "fresh": 20, "bar": {"loans": 12, "open": 5, "costs": 3, "sale": 80}, "sellers": [["Asha Rao", "Founder or promoter", 80, 2.0]], "price": 100}, "bids": {"qib": [1.5, 1, 1], "retail": [9, 1, 1], "mf": [None, 0.0, None]}, "g": None}
    P = points(z, {})
    assert [s for s, _ in P].count(-1) == 7 and "50 times" in " ".join(t for _, t in P), P
    d = page(con, X.HOME)
    T.assert_plain({"live": d["live"][:20], "kind": KIND})
    for x in d["deep"]:                                                         # every bar has to come back to the total the prospectus prints
        assert not x["bar"] or abs(sum(x["bar"].values()) - x["total"]) <= max(1, .004 * x["total"]), x
    n = 0
    for x in [*d["live"][:30], *d["deep"][:20]]:
        o = page(con, X.HOME, x.get("go") or x["id"])["one"]
        assert o and all(t[1].endswith(".") for t in o["points"]), o
        n += len(o["points"])
    print("ipo selftest ok: offers", len(d["live"]), "prospectuses", len(d["deep"]), "bars", len(d["deep"]) - d["unread"], "points", n, "| grey", {k: v for k, v in d["grade"].items() if k != "rows"})


if __name__ == "__main__":
    _selftest()
