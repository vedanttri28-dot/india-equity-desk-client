"""The pages that argue a case: timeline, blind spots, evidence, claims, chart lab, what next, cover, Screener. front.py hands these names over.

Kept apart from front.py so that a change here does not make the whole desk rework its figures.
"""
import json
import re
import sqlite3
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import assume
import boat as B
import bonds
import calls
import checks
import committee
import edge
import brain
import guide
import ipo
import lab
import mirror
import notes as N
import proof as P
import quant
import ranks
import reading as X
import rivals as R
import sales
import shortlist
import sites
import span
import timeline
import today as T
import trades
import whatif
from core import mechanical

ROOT = Path(__file__).resolve().parents[1]
OWN = N.mark(Path(__file__))
NAMES = {"f_times", "f_mirror", "f_proof", "f_claims", "f_lab", "f_labs", "f_next", "f_screener", "f_bonds", "f_list", "f_sites", "f_sales", "f_quant", "f_edge", "f_team", "f_assume", "f_calls", "f_checks", "f_ipo", "f_ranks", "f_guide", "f_ask", "f_span", "f_trades"}
BOOK = ROOT / "data/screener.db"
PARTS = [("analysis", "Pros, cons and growth"), ("peers", "Peers"), ("quarters", "Quarterly results"), ("profit-loss", "Profit and loss"), ("balance-sheet", "Balance sheet"), ("cash-flow", "Cash flow"), ("ratios", "Ratios"), ("shareholding", "Shareholding"), ("documents", "Documents"), ("chart", "Price chart")]


def shelf(con, isin):
    """One company's Screener page as we last read it, with the address of every part."""
    import front as F
    if not BOOK.exists():
        return {"found": False}
    o = sqlite3.connect(f"file:{BOOK.as_posix()}?mode=ro", uri=True)
    r = o.execute("SELECT sym, read, url, body FROM book WHERE isin = ?", (isin,)).fetchone()
    all_ = B.mem(("screenernames", BOOK.stat().st_mtime_ns), lambda: sorted((N.person(i, con) or json.loads(zlib.decompress(b))["name"], i, s) for i, s, b in o.execute("SELECT isin, sym, body FROM book")))
    o.close()
    if not r:
        return {"found": False, "names": all_, "sites": sites.company(con, isin)}
    b = json.loads(zlib.decompress(r[3]))
    act = sorted((d, x) for d, k in mechanical.ex_dates(con).get(isin, {}).items() for x in k.split("+") if x in ("split", "bonus", "consolidation", "demerger", "rights") and r[1][:10] < d <= F.last_day(con))
    old = f"Screener's page was read before the {T.joined(sorted({k for _, k in act}))} of {T.day(act[-1][0])}, so the price, earnings, dividend and book value for one share below are from before it and cannot be set beside today's price. The links open today's page." if act else None
    return {"found": True, "isin": isin, "symbol": r[0], "name": N.person(isin, con) or b["name"], "read": T.day(r[1]), "old": old, "url": r[2], "cons": b["cons"], "links": [[t, f"{r[2]}#{k}", k] for k, t in PARTS], "top": b["top"], "ranges": b["ranges"], "tables": b["tables"], "docs": b["docs"], "names": all_, "sites": sites.company(con, isin),
            "src": [["Every figure on this page", f"Screener.in, read {T.day(r[1])}, {'group' if b['cons'] else 'company-only'} accounts, ₹ crore unless marked", r[2], "outside"], ["Documents", "filed by the company with the BSE; the links open the BSE's copy", f"{r[2]}#documents", "filed"]]}


def claims(con, key):
    """Shares where the evidence leans clearly one way, best argued first. A claim is the evidence page in short: every line opens there."""
    def build():
        import front as F
        v, E, out, seen, aside = R.versus(con, key), X.every(con), [], 0, []
        last, U = v["months"][-1], F.universe(con, key)
        w, b, ix = v["w"][key].get(last) or {}, v["b"][last], {r[3]: j for j, r in enumerate(v["rows"])}
        for i in U:
            p = P.page(con, key, i)
            if not p["found"] or len(p["parts"]) < 6:
                continue
            seen += 1
            j, r = ix.get(i), E.get(i) or {}
            net, core = p["for"] - p["against"], {x["id"]: x["v"] for x in p["parts"]}
            a, z = w.get(j, 0), b.get(j, 0)
            side = "buy" if net >= 3 and core.get("price", 0) >= 0 and max(core.get("growth", 0), core.get("margin", 0), core.get("cash", 0)) > 0 else "sell" if net <= -2 and a >= .05 else "miss" if net <= -2 and z >= 1 and a < .05 else None
            if not side:
                continue
            if r.get("case") == ("sell" if side == "buy" else "buy"):              # the daily reading says the opposite: neither is shown as a claim
                aside.append([i, p["name"]])
                continue
            pick = lambda s, n: [{"id": x["id"], "q": x["q"], "line": x["line"], "src": x["src"][0] if x["src"] else None} for x in p["parts"] if x["v"] == s][:n]
            out.append({"isin": i, "name": p["name"], "seg": p["seg"], "side": side, "net": net, "yes": p["for"], "no": p["against"], "of": len(p["parts"]), "w": round(a, 2), "b": round(z, 2), "for": pick(1, 5), "against": pick(-1, 5), "next": r.get("next"), "case": r.get("case"), "asks": (r.get("asks") or [])[:1],
                        "held": sum((v["w"][f["key"]].get(f["months"][-1]) or {}).get(j, 0) > .05 for f in v["funds"] if f["files"] and f["months"] and not f["me"]) if j is not None else 0})
        out.sort(key=lambda c: (-abs(c["net"]), -max(c["w"], c["b"])))
        return {"found": True, "claims": out, "aside": len(aside), "asides": aside, "looked": seen, "of": len(U), "rivals": sum(1 for f in v["funds"] if f["files"] and not f["me"]), "on": T.day(F.last_day(con)), "month": T.month(last),
                "src": [["Every line", "Opens on the company's evidence page with its own source and page number", None, "filed"], ["Which companies are listed", "Fixed rule: the answers that speak for beat those against by three or more, the price is not against it and the business is not weak; or two more against than for on a share you hold or the benchmark holds. Not tested as a strategy", None, "ours"]]}
    return B.mem(("claims", OWN, P.OWN, key, T.now().date().isoformat()), build)


def labs(con, key):
    """All the rules side by side, so that one good-looking result can be seen among the others."""
    def build():
        rows = []
        for a in lab.IF:
            p = lab.page(con, key, a)
            k = p["h"].get(20)
            rows.append([a, lab.IF[a][1], lab.IF[a][2], p["n"], k and k["mean"], k and k["u"], k and k["e"], k and k["half"] and k["half"][0][2], k and k["half"] and k["half"][1][2], [x[:2] for x in p["now"]][:6]])
        return {"found": True, "rows": rows, "of": len(rows), "src": [["Prices and volumes since January 2019", "NSE daily price files, adjusted for splits and bonuses", "https://www.nseindia.com/all-reports", "filed"], ["Counting", "Our own sums, before costs and tax", None, "ours"]]}
    return B.mem(("labs", OWN, lab.OWN, key, T.now().date().isoformat()), build)


def rate_news(con):
    """Headlines about India's own rates and bonds, newest first; another country's rate decision has its own subject."""
    import drivers
    import macro
    L = [x for x in drivers.heads(con, {"words": macro.S["rates"][3]}, n=80)["rows"] if "rates" in dict(macro.about(x["text"])) and "Variable Rate" not in x["text"]]      # the RBI's routine money auctions say nothing about where rates go
    return {"n": len(L), "rows": L[:10]}


def route(con, name, key, one):
    i = one("isin")
    ok = re.fullmatch(r"IN[A-Z0-9]{10}", i or "")
    if name == "f_times":
        r = one("r")
        return timeline.page(con, key, r if r in B.base(con)["schemes"] else "", *span.ask(one))
    if name == "f_mirror":
        return mirror.page(con, key, *span.ask(one))
    if name == "f_span":
        return span.page(con, key, *span.ask(one))
    if name == "f_trades":
        return trades.page(con, key)
    if name == "f_proof":
        return P.page(con, key, i) if ok else {"found": False}
    if name == "f_claims":
        return claims(con, key)
    if name == "f_lab":
        return lab.page(con, key, one("a") or "volup", one("b"))
    if name == "f_labs":
        return labs(con, key)
    if name == "f_sales":
        return sales.page(con, key, *span.ask(one))
    if name == "f_sites":
        if not ok:                                  # no company asked for: the fund's largest holding
            v = R.versus(con, key)
            w = (v["w"].get(key) or {}).get(v["months"][-1]) if v.get("found") else None
            i = v["rows"][max(w, key=w.get)][3] if w else None
        return sites.page(con, i)
    if name == "f_list":
        return shortlist.page(con, key)
    if name in ("f_assume", "f_calls", "f_checks"):
        return {"f_assume": assume, "f_calls": calls, "f_checks": checks}[name].page(con, key, i if ok else None)
    if name == "f_guide":
        return guide.page(con, key, one("q") or "", one("c"), one("t"))
    if name == "f_ask":
        import desk
        return brain.page(con, key, one("q") or "", one("c") or "", one("t") or "", span.ask(one)[0], one("h") or "", desk.parse(one("p")) if one("p") else None, one("w") or "")
    if name == "f_ipo":
        a = one("a") or ""
        return ipo.page(con, key, a if re.fullmatch(r"[A-Za-z0-9&-]{1,24}", a) else None)
    if name == "f_ranks":
        return ranks.page(con, key, *span.ask(one))
    if name == "f_quant":
        return quant.page(con, key, i if ok else None)
    if name == "f_edge":
        return edge.page(con, key)
    if name == "f_team":
        return committee.page(con, key, i if ok else None)
    if name == "f_next":
        return whatif.page(con, key)
    if name == "f_bonds":
        r = bonds.rates(con)
        return {**r, "felt": bonds.felt(con, key), "flows": bonds.flows(con), "news": rate_news(con)} if r["found"] else r
    return shelf(con, i) if ok else {"found": False}


def warm(con, key):
    timeline.warm(con, key)
    for n in (6, 3, 12, 0):
        mirror.page(con, key, n)
        span.page(con, key, n, "")
    trades.page(con, key)
    claims(con, key)
    labs(con, key)
    whatif.page(con, key)
    bonds.felt(con, key)
    shortlist.page(con, key)
    quant.warm(con, key)
    committee.page(con, key)
    edge.page(con, key)
    assume.page(con, key)
    calls.page(con, key)
    checks.page(con, key)
    ipo.page(con, key)
    ranks.page(con, key)


def _selftest(con=None):
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    s = shelf(c, "INE323A01026")
    assert s["found"] and s["symbol"] == "BOSCHLTD" and s["tables"]["quarters"]["rows"] and all(u.startswith("https://www.screener.in/company/") for _, u, _ in s["links"])
    assert not shelf(c, "INE000000000")["found"]
    x = claims(c, P.RD.HOME)
    b = page(c, P.RD.HOME, "f_bonds", lambda k: "") if "page" in globals() else bonds.rates(c)
    assert b["found"] and len(b["wx"]) > 600
    assert x["looked"] > 30 and all(q["side"] in ("buy", "sell", "miss") for q in x["claims"])


if __name__ == "__main__":
    import time
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    print("saved figures", B.load(c)); t = time.time()
    x = claims(c, P.RD.HOME); print(round(time.time() - t, 1), "s", x["looked"], "of", x["of"], len(json.dumps(x)))
    for q in x["claims"]: print(q["side"], q["name"], q["yes"], q["no"], q["w"], q["b"], q["case"], "|", [y["id"] for y in q["for"]], [y["id"] for y in q["against"]])
    _selftest(c); print("more self-test passed")
