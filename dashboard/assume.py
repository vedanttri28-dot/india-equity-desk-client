"""What if sales go up or down? The filed accounts of a company as a small sum the reader can change.

  page(con, key)          every company of the category at once, and what the whole fund earns
  page(con, key, isin)    one company: this year's sum, its own past as a check, and the brokers' next years as a starting point

The sum starts from the last four filed quarters. Materials move with sales, staff does not, and the reader decides about the other costs. Interest, wear and other income stay as they are.
How sales are split over materials, staff and other costs comes from the cost lines in the results filings, and only when they reproduce the margin (proof.agree uses the same limit).
Arithmetic on filed figures, never a forecast: it has no error band because it makes no claim about what will happen.
"""
import json
import re
import sqlite3
import sys
import zlib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import company as C
import model as M
import notes as N
import reading as X
import shortlist
import statements as S
import today as T

OWN, BOOK = N.mark(Path(__file__)), ROOT / "data/screener.db"
MAT = ("CostOfMaterialsConsumed", "PurchasesOfStockInTrade", "ChangesInInventoriesOfFinishedGoodsWorkInProgressAndStockInTrade")


def split(sym, opm):
    """₹ of every ₹100 of sales that go to materials, staff and the rest, from the last four filed quarters."""
    F = [f for f in S.filings(sym, None) if (f.get("q") or {}).get("RevenueFromOperations")][-4:]
    F = [f for f in F if f["basis"] == F[-1]["basis"] and f["q"].get("EmployeeBenefitExpense") is not None and f["q"].get("OtherExpenses") is not None] if F else []
    if len(F) < 2 or opm is None:
        return None
    s = lambda *k: sum(f["q"].get(x) or 0 for f in F for x in k)
    r = s("RevenueFromOperations")
    m, e, o = 100 * s(*MAT) / r, 100 * s("EmployeeBenefitExpense") / r, 100 * s("OtherExpenses") / r
    rest = 100 - opm - m - e                                                   # what is left when the margin on file is right
    if abs(rest - o) > 3 or rest < 0 or m < 0:
        return None
    return {"mat": round(m, 1), "staff": round(e, 1), "other": round(rest, 1), "n": len(F), "from": T.month(F[0]["end"][:7]), "to": T.month(F[-1]["end"][:7]), "url": F[-1]["url"], "at": T.day(F[-1]["at"][:10])}


def book(i):
    """The saved Screener page of one company: yearly figures and the last four quarters, ₹ crore."""
    o = sqlite3.connect(f"file:{BOOK.as_posix()}?mode=ro", uri=True)
    r = o.execute("SELECT read, url, body FROM book WHERE isin = ?", (i,)).fetchone()
    o.close()
    if not r:
        return None
    b = json.loads(zlib.decompress(r[2]))
    f = lambda x: float(m[0].replace(",", "")) if (m := re.search(r"-?[\d,]*\.?\d+", x or "")) else None
    t = b["tables"].get("profit-loss")
    pl = {k[0]: {c: f(v) for c, v in zip(t["cols"], k[1:]) if f(v) is not None} for k in t["rows"]} if t else {}
    q = (b["tables"].get("quarters") or {}).get("cols") or []
    top = {k: f(v) for k, v in b["top"]}
    return {"pl": pl, "cols": t["cols"] if t else [], "q": q[-1] if q else None, "cap": top.get("Market Cap"), "price": top.get("Current Price"), "read": r[0], "url": r[1]}


def sums(con, i):
    """The last four quarters of one company, ₹ crore, or None with a reason."""
    k = book(i)
    if not k or not k["pl"]:
        return None, "we hold no accounts"
    pl = k["pl"]
    g = lambda n, y: (pl.get(n) or {}).get(y)
    if "Financing Profit" in pl or not pl.get("Sales") or not pl.get("Operating Profit"):
        return None, "a lender or an insurer, whose income is not sales"
    ys = [y for y in k["cols"] if re.fullmatch(r"[A-Z][a-z]{2} \d{4}", y)]
    y = "TTM" if g("Sales", "TTM") and g("Net Profit", "TTM") is not None else ys[-1] if ys else None
    sales, op, np_ = (g(n, y) for n in ("Sales", "Operating Profit", "Net Profit")) if y else (None,) * 3
    v = con.execute("SELECT price, mcap_cr, peer_pe, price_date FROM valuation_snapshot WHERE isin = ?", (i,)).fetchone()
    if not v or not v[0] or not v[1]:                                          # outside the Nifty 500: the price printed on the saved page, with its date
        v = (k["price"], k["cap"], None, k["read"])
    if not sales or op is None or np_ is None or not v[0] or not v[1]:
        return None, "we hold no price or no full year of accounts"
    t = next((x for x in (g("Tax %", n) for n in reversed(ys[-2:])) if x is not None and 5 <= x <= 40), 25)
    q = k["q"] if y == "TTM" and k["q"] else ys[-1]
    return {"sales": sales, "op": op, "oi": g("Other Income", y) or 0, "int": g("Interest", y) or 0, "dep": g("Depreciation", y) or 0, "np": np_, "tax": round(t), "to": q, "ttm": y == "TTM",
            "price": v[0], "mcap": v[1], "peer": v[2], "on": T.day(v[3][:10]), "ys": ys, "pl": pl, "opm": 100 * op / sales, "url": k["url"] + "#profit-loss"}, None


def category(con, key):
    def build():
        import front as F
        U, rows, no = F.universe(con, key), [], []
        side = {j: s for s, j in shortlist.names(con)}
        nm, back = T.names(con), {j: r["sym"] for (_, j), r in shortlist.names(con).items()}
        for i in [*U, *(k for k in side if k not in U)]:
            name = N.person(i, con) or (nm.get(i) or {}).get("name") or i
            a, why = sums(con, i)
            if not a:
                no.append([name, why])
                continue
            z = split(U[i][5] if i in U else back.get(i, ""), a["opm"])
            rows.append({"isin": i, "name": name, "seg": U[i][1] if i in U else None, "w": round(U[i][3], 2) if i in U else 0, "b": round(U[i][2], 2) if i in U else 0, "cat": i in U, "side": side.get(i), "s": round(a["sales"]), "op": round(a["op"]), "np": round(a["np"]), "tax": a["tax"], "cap": round(a["mcap"]), "z": z and [z["mat"], z["staff"], z["other"]]})
        return {"rows": sorted(rows, key=lambda r: -max(r["w"], r["b"])), "no": no}
    return B.mem(("assume", OWN, BOOK.stat().st_mtime_ns, M.mark(con), key, date.today().isoformat()), build)


SRC = [["Sales, profit, interest and tax", "company filings as collected by Screener, last four quarters", "https://www.screener.in", "outside"], ["Materials, staff and other costs", "results filed with the NSE", "https://www.nseindia.com/companies-listing/corporate-filings-financial-results", "filed"], ["Price", "NSE close", "https://www.nseindia.com", "filed"], ["Brokers' averages", "Yahoo Finance, assumed by analysts and filed by nobody", "https://finance.yahoo.com", "outside"], ["The sum", "our own", None, "ours"]]


def page(con, key, i=None):
    if key not in B.base(con)["schemes"]:
        return {"found": False, "why": "Choose a fund first."}
    d = category(con, key)
    head = {"found": True, "src": SRC, **d}
    if not i:
        return head
    a, why = sums(con, i)
    r = con.execute("SELECT alias FROM entity_alias WHERE isin = ? AND alias_type = 'nse_symbol' LIMIT 1", (i,)).fetchone()
    name = N.person(i, con) or (T.names(con).get(i) or {}).get("name") or (r and r[0]) or i
    if not a:
        return {"found": True, "one": None, "src": SRC, "miss": f"The sum does not work for {name}: {why}."}
    me = next((x for x in d["rows"] if x["isin"] == i), None)
    b = S.books(con, i)
    ah = b.get("ahead") if b.get("found") else None
    pe = a["mcap"] / a["np"] if a["np"] > 0 else None
    us = usual(con, i)
    pl, past = a["pl"], []
    for p, n in zip(a["ys"], a["ys"][1:]):
        s0, s1, o0, o1 = (pl["Sales"].get(p), pl["Sales"].get(n), pl["Operating Profit"].get(p), pl["Operating Profit"].get(n))
        if p[:3] == n[:3] and int(n[4:]) - int(p[4:]) == 1 and None not in (s0, s1, o0, o1) and s0 > 0 and o0 > .02 * s0:
            past.append([n[4:], round(100 * (s1 / s0 - 1), 1), round(100 * (o1 / o0 - 1), 1)])
    z = split(r[0] if r else "", a["opm"])
    keep = {k: a[k] for k in ("sales", "op", "oi", "int", "dep", "np", "tax", "to", "ttm", "price", "mcap", "on", "url")}
    out = {"isin": i, "name": name, **keep, "z": z, "pe": pe and round(pe, 1), "usual": us and round(us, 1), "peer": a["peer"] and round(a["peer"], 1), "past": past[-11:], "w": me["w"] if me else 0, "b": me["b"] if me else 0,
           "ahead": ah and ah.get("rows") and {k: ah.get(k) for k in ("rows", "same", "target", "price", "shares", "base", "on", "note")}}
    return {"found": True, "src": SRC, "one": out}


def usual(con, i):
    import investors as I
    try:
        return (B.mem(("assumepe", OWN, i, date.today().isoformat()), lambda: (I.measures(con, i, C.universe(con), {}) or {}).get("pe_usual")))
    except (KeyError, TypeError, ZeroDivisionError):
        return None


def after(o, u=0, p=0, m=0, w=0, v=1.0):
    """The sum itself, the twin of `sum1` in assume.js: sales volume, prices, material prices and other costs, each in %. Returns sales, operating profit, net profit."""
    z = o["z"] or [100 - 100 * o["op"] / o["s"], 0, 0]
    s, q = o["s"], 1 + u / 100
    s1 = s * q * (1 + p / 100)
    c = s * (z[0] * q * (1 + m / 100) + z[1] * (1 + w / 100) + z[2] * (1 + v * u / 100) * (1 + w / 100)) / 100
    base = o["op"] - (s - s * sum(z) / 100)                                    # rounding of the filed shares
    e = s1 - c + base
    return s1, e, o["np"] + (e - o["op"]) * (1 - o["tax"] / 100)


def _selftest(con=None):
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    o = {"s": 1000, "op": 100, "np": 60, "tax": 25, "z": [60, 20, 10]}
    assert [round(x, 6) for x in after(o)] == [1000, 100, 60]
    assert [round(x, 6) for x in after(o, u=10)] == [1100, 130, 82.5] and round(after(o, p=1)[1], 6) == 110 and round(after(o, u=10, v=0)[1], 6) == 140
    assert round(after({**o, "z": None}, u=10)[1], 6) == 110
    d = page(con, X.HOME)
    assert len(d["rows"]) > 70 and sum(r["z"] is not None for r in d["rows"]) > 45
    for r in d["rows"][:12]:
        x = page(con, X.HOME, r["isin"])
        assert x["one"]["name"] == r["name"]
        T.assert_plain(x, skip=("isin", "url", "src", "ahead"))
    print("assume selftest ok:", len(d["rows"]), "companies,", sum(r["z"] is not None for r in d["rows"]), "with their cost lines; not counted:", d["no"][:6], len(d["no"]))
    if "-v" in sys.argv:
        for r in d["rows"][:22]:
            print(r["name"], r["w"], r["z"], "np", r["np"], "sales -10% ->", round(100 * (after(r, u=-10)[2] / r["np"] - 1)) if r["np"] > 0 else "loss")
        one = page(con, X.HOME, "INE323A01026")["one"]
        print(json.dumps({k: v for k, v in one.items() if k != "ahead"}, ensure_ascii=False))


if __name__ == "__main__":
    _selftest()
