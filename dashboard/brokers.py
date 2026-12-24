"""One share's paper trail: what each brokerage last said, the analysts' average, where to find their reports, and every call, recording, presentation and annual report.

Ratings come from public headlines (scripts/broker_views.py) and are unverified: the link is there so the reader can check. Descriptive only.
"""
import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "dashboard"), str(ROOT / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import broker_views as V                                                       # noqa: E402
import markets as M                                                            # noqa: E402
import today as T                                                              # noqa: E402

EST = ROOT / "data/raw/estimates"
KIND = {"transcript": "Call transcripts", "recording": "Call recordings", "ppt": "Presentations", "annual_report": "Annual reports"}
STANCE = {"Buy": 1, "Hold": 0, "Sell": -1}


def consensus(sym):
    """Yahoo's analyst average from our own dated snapshots, newest and oldest."""
    days = sorted(p.name for p in EST.glob("20??-??-??") if (p / f"{sym}.json").exists())
    def one(d):
        j = json.loads((EST / d / f"{sym}.json").read_text(encoding="utf-8"))
        t, r = j.get("analyst_price_targets") or {}, j.get("recommendations_summary") or {}
        r0 = next((x for x in (r.values() if isinstance(r, dict) else r) if x.get("period") == "0m"), {})
        e = (j.get("earnings_estimate") or {}).get("0y") or {}
        c = {"Strong buy": r0.get("strongBuy"), "Buy": r0.get("buy"), "Hold": r0.get("hold"), "Sell": r0.get("sell"), "Strong sell": r0.get("strongSell")}
        rev = (j.get("eps_revisions") or {}).get("0y") or {}
        return {"price": t.get("current"), "mean": t.get("mean"), "high": t.get("high"), "low": t.get("low"), "votes": c if any(c.values()) else None, "eps": e.get("avg"), "epsn": e.get("numberOfAnalysts"), "up": rev.get("upLast30days"), "down": rev.get("downLast30days"), "on": T.day(d)}
    if not days:
        return None
    a, z = one(days[0]), one(days[-1])
    if not z["mean"] and not z["votes"]:
        return None
    n = sum(v or 0 for v in (z["votes"] or {}).values())
    return {**z, "n": n or None, "gap": round(100 * (z["mean"] / z["price"] - 1), 1) if z["mean"] and z["price"] else None, "was": a["mean"] if len(days) > 1 else None, "wason": a["on"], "buys": round(100 * ((z["votes"]["Strong buy"] or 0) + (z["votes"]["Buy"] or 0)) / n) if n else None}


def brokers(con, isin):
    f = B.facts(con).get(isin)
    if not f:
        return {"found": False}
    sym, name = f["symbol"], f["name"]
    me = B.mem("spelled", lambda: V.spelled(V.names_of(con))).get(isin)
    cons = consensus(sym)
    px = cons and cons["price"]
    rows = []
    if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'broker_view'"):
        rows = [{"broker": b, "rating": r, "wording": w, "action": a, "target": t, "headline": h, "source": p, "url": u, "at": d} for b, r, w, a, t, h, p, u, d in
                con.execute("SELECT broker, rating, wording, action, target, headline, publisher, url, published_at FROM broker_view WHERE isin = ? AND (rating IS NOT NULL OR action IS NOT NULL OR target IS NOT NULL)", (isin,)) if not V.HIDDEN.search(f"{b} {h}")]
    also = []
    if me:
        jobs, t0 = [M.POOL.submit(M.feed, u, None, 1800) for u in V.query(sym, name)] + [M.POOL.submit(M.feed, V.ET, "The Economic Times", 1800)], time.time()
        for j in jobs:                                                          # a slow feed is there on the next look
            try:
                got = j.result(timeout=max(.2, 3 - (time.time() - t0)))
            except Exception:
                continue
            for r in got:
                L = [v for v in V.parse(r["headline"], me, r["more"], px) if V.clean(v)]
                rows += [{"broker": b, "rating": k, "wording": w, "action": a, "target": t, "headline": r["headline"], "source": r["source"], "url": r["url"], "at": r["at"]} for b, k, w, a, t in L]
                if not L and me.search(r["headline"]) and re.search(r"brokerage|analyst|target|rating|upgrade|downgrade", r["headline"], re.I):
                    also.append({"headline": r["headline"], "source": r["source"], "url": r["url"], "at": r["at"]})
    seen, by, hist = set(), {}, []
    for r in sorted(rows, key=lambda r: r["at"] or "", reverse=True):
        k = (r["broker"], re.sub(r"\W+", "", r["headline"].lower())[:60])
        if k in seen:
            continue
        seen.add(k)
        r["on"] = T.day(r["at"][:10]) if r["at"] else "No date"
        r["age"] = (T.now() - datetime.fromisoformat(r["at"])).days if r["at"] else None
        r["upside"] = round(100 * (r["target"] / px - 1), 1) if r["target"] and px else None
        hist.append(r)
        o = by.setdefault(r["broker"], {**{k: r[k] for k in ("broker", "rating", "wording", "action", "target", "upside", "headline", "source", "url", "on", "age", "at")}, "n": 0})
        o["n"] += 1
        for k in ("rating", "target"):                                          # the newest headline may leave it out; an older one within a year still counts, with its own date
            if o[k] is None and r[k] is not None and (r["age"] or 0) < 370:
                o[k] = r[k]
                o[k + "_on"] = r["on"]
                if k == "rating":
                    o["wording"] = r["wording"]
                else:
                    o["upside"] = r["upside"]
    L = sorted(by.values(), key=lambda r: r["at"] or "", reverse=True)
    recent = [r for r in L if r["rating"] and (r["age"] or 0) < 200]
    cnt = {k: sum(r["rating"] == k for r in recent) for k in STANCE}
    docs = {}
    for t, p, u in con.execute("SELECT doc_type, period_label, url FROM company_document WHERE isin = ? GROUP BY url", (isin,)):
        docs.setdefault(t, []).append({"when": p, "url": u, "k": stamp(p)})
    for v in docs.values():
        v.sort(key=lambda d: d["k"], reverse=True)
        for d in v:
            del d["k"]
    s = V.short(name)
    g = lambda q: "https://www.google.com/search?q=" + quote_plus(q)
    houses = [{"name": b, "url": g(f'site:{d} "{s}"')} for b, (_, d) in V.HOUSES.items() if d]
    if cons and cons["n"]:
        head = f"{cons['n']} analysts: {cons['buys']}% say buy." + (f" Their average target is ₹{cons['mean']:,.0f}, {abs(cons['gap']):.0f}% {'above' if cons['gap'] > 0 else 'below'} the price." if cons["gap"] is not None else "")
    else:
        head = "No analyst average is published for it on Yahoo."
    if cons and cons["gap"] is not None and cons["buys"] is not None:
        head += " Analysts lean to buy on most shares, so a sell or a cut tells you more than another buy." if cons["buys"] >= 60 else ""
    out = {"found": True, "isin": isin, "symbol": sym, "name": name, "head": head, "consensus": cons, "houses": L, "history": hist[:80], "count": cnt, "also": sorted(also, key=lambda r: r["at"] or "", reverse=True)[:12], "docs": [{"key": k, "name": n, "rows": docs.get(k, [])} for k, n in KIND.items()],
           "reports": houses, "more": [{"name": "All brokers on Trendlyne", "url": g(f"site:trendlyne.com research reports {s}")}, {"name": "Any broker's PDF", "url": g(f'"{s}" research report target price filetype:pdf')}],
           "notes": ["Ratings and targets are read from public headlines by a fixed rule and can be wrong or old. Open the article before you rely on one.", "Foreign houses such as Morgan Stanley or Citi send reports to clients only, so what the press quotes is all that can be shown. The search links open the houses that publish their own reports.",
                     "The analyst average is Yahoo's, unverified, from our own daily copy."]}
    T.assert_plain(out, skip=B.SKIP + ("key", "url", "headline", "source"))
    return out


MON = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def stamp(p):
    """'Nov 2026' or 'Financial Year 2026' -> sortable month number."""
    y = re.search(r"(20\d\d)", p or "")
    m = re.search(r"\b(" + "|".join(MON) + ")", (p or "").lower())
    return int(y.group(1)) * 12 + (MON[m.group(1)] if m else 0) if y else 0


def _selftest():
    assert stamp("Nov 2026") > stamp("Jul 2026") > stamp("Nov 2025") > stamp(None) == 0
    print("brokers selftest ok")


if __name__ == "__main__":
    _selftest()
