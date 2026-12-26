"""Where the numbers don't add up: eleven fixed checks on filed accounts, company by company.

A flag means that two figures which normally move together have come apart. It is a question for the company, never proof of anything: every check carries the ordinary reasons for it and what would settle it.
The limits were set before the first run and are the same for every company. How many companies of the category raise the same flag is shown beside each, because a flag that half the category raises says little.

  page(con, key)          the category and the model's list, check by check
  page(con, key, isin)    one company, with the years behind every flag

Lenders and insurers are left out: their cash flow, debt and stock mean something else.
"""
import json
import re
import sqlite3
import statistics as st
import sys
import zlib
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import model as M
import notes as N
import proof as P
import shortlist
import today as T

OWN, BOOK = N.mark(Path(__file__)), ROOT / "data/screener.db"
# id: short name, the question, why it matters, ordinary reasons, what would settle it, the fixed limit
C = {
    "cash": ["Profit without cash", "Does the profit arrive as cash?", "Sales can be booked before anyone has paid. Over three years profit and cash should meet.", ["Fast growth that ties money up in stock and customers' bills", "A one-off gain that never was cash"], "Ask how much of what customers owe is more than 180 days old. The note on trade receivables in the annual report lists it.", "Cash from the business over three years is less than 60% of net profit"],
    "owed": ["Customers owe more", "Are customers paying more slowly?", "When bills grow faster than sales, some of the sales may not be good ones.", ["A new large customer on longer terms", "Sales crowded into the last month of the year"], "Ask for the age of the unpaid bills and the terms of the five largest customers.", "Days of sales owed are a quarter, and at least ten days, above the average of the three years before"],
    "stock": ["Stock piling up", "Is stock growing faster than sales?", "Goods that do not sell sit in stock at full value, which holds the profit up.", ["Stocking ahead of a launch or a festival", "Dearer raw materials"], "Ask how much stock is older than a year and what was written off.", "Days of stock are a quarter, and at least fifteen days, above the average of the three years before"],
    "other": ["Profit from elsewhere", "How much of the profit has nothing to do with the business?", "Interest, gains on investments and one-off sales are not the thing you are paying for.", ["A large cash pile earning interest", "One sale of land or a subsidiary"], "Read the note on other income and take out what will not come back.", "Other income is more than 30% of profit before tax"],
    "interest": ["Interest does not fit the debt", "Does the interest bill fit the debt on the balance sheet?", "The debt is counted on one day, 31 March. Interest is paid all year. A bill far too large for the debt means it carried more during the year.", ["Seasonal borrowing that is repaid by March", "Lease and bank charges counted as interest"], "Ask for the average debt through the year and for bills sold to banks.", "Interest is more than 16% of average debt, on debt that is large enough to matter"],
    "tax": ["Little tax on the profit", "Is it paying tax like a profitable company?", "Tax officers and shareholders are shown the same profit. When the tax stays small, one of them may see a different one.", ["Losses from earlier years being used up", "Tax holidays for new plants and export zones"], "Read the note that reconciles the tax charge, line by line.", "Tax was under 15% of profit on average over three profitable years"],
    "wear": ["Wear and tear got cheaper", "Did it stretch the life of its machines?", "Writing machines off over more years lifts profit without a rupee more in the till.", ["New land or buildings, which wear slowly", "Old machines already written down to nothing"], "Look for a change in useful lives in the accounting policies note.", "The yearly charge as a share of fixed assets is a quarter below the average of the three years before"],
    "unbuilt": ["Projects that do not finish", "Is money stuck in unfinished projects?", "Money in unfinished work is not written off and earns nothing. If it stays there for years it may be worth less than it says.", ["One very large plant that takes years to build"], "The annual report must show how old unfinished work is and which projects are late.", "Unfinished work has been more than 35% of finished assets for three years in a row"],
    "lost": ["Profit that never reached the owners", "Did the profit end up in the owners' funds?", "Profit that is not paid out should add to the owners' money. A gap means something was charged to it directly.", ["Buying back its own shares", "A demerger or an acquisition of a sister company", "Falls in the value of investments or pensions"], "Read the statement of changes in equity: it lists every such item.", "Owners' funds grew by less than half of what three years of undistributed profit should have added"],
    "filed": ["The figure changed after filing", "Is an old quarter different now?", "Companies may correct an earlier quarter. It is worth knowing which, and why.", ["A business sold and taken out of the past figures", "Excise duty or freight shown on another line"], "Compare the two filings. The later one has a note on restated figures.", "Sales of a quarter as first filed differ by more than 5% from the figure shown for that quarter now, while its other quarters agree"],
    "people": ["The people who sign the accounts left", "Did the auditor or the finance chief resign?", "They know the numbers best. A resignation in the middle of a term deserves a phone call.", ["A better job or retirement", "Audit firms leaving small clients or changing group rules"], "The auditor's resignation letter is filed with the exchange and must give the reason.", "A resignation filed in the last two years, including at a material subsidiary"],
}
ORDER = list(C)


def n_(s):
    s = re.sub(r"[,%\s]", "", s or "")
    try:
        return float(s)
    except ValueError:
        return None


def books():
    """isin -> yearly figures as {row: {year: value}}, odd-length and company-only columns left out."""
    def build():
        o, out = sqlite3.connect(f"file:{BOOK.as_posix()}?mode=ro", uri=True), {}
        for i, s, read, url, body in o.execute("SELECT isin, sym, read, url, body FROM book"):
            b, y = json.loads(zlib.decompress(body)), {}
            for part in ("profit-loss", "balance-sheet", "cash-flow", "ratios"):
                t = b["tables"].get(part)
                if not t:
                    continue
                ends = [c for c in t["cols"] if re.fullmatch(r"[A-Z][a-z]{2} \d{4}", c)]
                fin = max({c[:3] for c in ends if part != "balance-sheet"} or {"Mar"}, key=lambda m: sum(c.startswith(m) for c in ends))
                for r in t["rows"]:
                    y[part[0] + ":" + r[0].split("  ")[0]] = {int(c[-4:]): n_(v) for c, v in zip(t["cols"], r[1:]) if c in ends and c.startswith(fin) and n_(v) is not None}
            q = b["tables"].get("quarters")
            sales = next((dict(zip(q["cols"], map(n_, r[1:]))) for r in q["rows"] if r[0] in ("Sales", "Revenue")), {}) if q else {}
            out[i] = {"sym": s, "read": read, "url": url, "cons": b["cons"], "y": y, "q": sales, "lender": bool(q and any("Financing" in r[0] for r in q["rows"])) or "p:Financing Profit" in y}
        o.close()
        return out
    return B.mem(("checkbooks", OWN, BOOK.stat().st_mtime_ns), build)


def rs(x):
    return ("−" if x < 0 else "") + "₹" + P.ind(round(abs(x))) + " crore"


def flags(b):
    """id -> (True, False or None when it cannot be told, sentence, chart)."""
    y, out = b["y"], {}
    g = lambda k: y.get(k) or {}
    np_, cfo, sales, op = g("p:Net Profit"), g("c:Cash from Operating Activity"), g("p:Sales"), g("p:Operating Profit")
    last = max(np_, default=None)
    if not last:
        return {}
    span = f"in the three years to {last}"
    bars = lambda h, series, n=8, u="₹ crore": {"h": h, "x": (x := sorted(set().union(*(s for _, s in series)))[-n:]), "s": [[a, [s.get(i) for i in x]] for a, s in series], "u": u}

    def three(s, back=0):
        v = [s.get(last - back - j) for j in range(3)]
        return None if None in v else v

    a, c = three(np_), three(cfo)
    if a and c:
        A, K = sum(a), sum(c)
        out["cash"] = (A > 0 and K < .6 * A, f"It reported {rs(A)} of net profit {span}. The business brought in {rs(K)} of cash" + (f", {100 * K / A:.0f} for every ₹100 of profit." if A > 0 and K > 0 else "."), bars("Net profit and the cash the business brought in, ₹ crore", [["Net profit", np_], ["Cash from the business", cfo]]))

    def slower(k, floor, what, h):
        s = g(k)
        v, p = s.get(last), three(s, 1)
        if v is None or not p:
            return None
        m = st.mean(p)
        return (v > 1.25 * m and v - m >= floor, f"{what} came to {v:.0f} days of sales in {last}, against {m:.0f} on average in the three years before.", bars(h, [["Days", s]], u="days"))
    for k, key, fl, w, h in (("owed", "r:Debtor Days", 10, "Unpaid bills of customers", "Days of sales customers owe"), ("stock", "r:Inventory Days", 15, "Goods in stock", "Days of stock")):
        r = slower(key, fl, w, h)
        if r:
            out[k] = (r[0], r[1].replace("days of sales", "days of cost") if k == "stock" else r[1], r[2])
    oi, pbt = g("p:Other Income"), g("p:Profit before tax")
    if last in oi and (pbt.get(last) or 0) > 0:
        s = 100 * oi[last] / pbt[last]
        out["other"] = (s > 30, f"Other income was {rs(oi[last])} in {last}, {max(0, s):.0f}% of its profit before tax of {rs(pbt[last])}.", bars("Profit before tax, and how much of it was other income, ₹ crore", [["Profit before tax", pbt], ["Other income", oi]]))
    it, dt = g("p:Interest"), g("b:Borrowings")
    if last in it and last in dt and last - 1 in dt:
        av = (dt[last] + dt[last - 1]) / 2
        if av > 0:
            r = 100 * it[last] / av
            big = it[last] > .05 * max(op.get(last) or 0, 1) and it[last] >= 10
            out["interest"] = (r > 16 and big, f"It paid {rs(it[last])} of interest in {last} on debt that averaged {rs(av)} at the two year ends. That is {r:.0f}% a year." if r > 16 and big else f"Interest was {r:.0f}% of its year-end debt in {last}, which fits." if r <= 16 else f"Its debt and interest are too small to matter ({rs(it[last])} of interest in {last}).", bars("Interest paid as % of average year-end debt", [["%", {k: round(100 * it[k] / ((dt[k] + dt[k - 1]) / 2), 1) for k in it if k in dt and k - 1 in dt and dt[k] + dt[k - 1] > 0}]], u="%"))
    tx = g("p:Tax %")
    t3, p3 = three(tx), three(pbt)
    if t3 and p3 and min(p3) > 0:
        m = sum(a * b_ for a, b_ in zip(t3, p3)) / sum(p3)
        out["tax"] = (m < 15, f"It booked tax of {m:.0f}% of its profit {span}. The normal rate for a company is about 25%.", bars("Tax as % of profit before tax", [["%", tx]], u="%"))
    dep, fa = g("p:Depreciation"), g("b:Fixed Assets")
    rate = {k: round(100 * dep[k] / ((fa[k] + fa[k - 1]) / 2), 1) for k in dep if k in fa and k - 1 in fa and fa[k] + fa[k - 1] > 0}
    if last in rate and three(rate, 1):
        m = st.mean(three(rate, 1))
        cut = (m - rate[last]) / 100 * (fa[last] + fa[last - 1]) / 2
        hit = rate[last] < .75 * m and cut > .05 * max(op.get(last) or 0, 1)
        out["wear"] = (hit, f"It wrote off {rate[last]:.1f}% of its fixed assets in {last}, against {m:.1f}% a year before that." + (f" At the old rate the charge would have been about {rs(cut)} higher." if hit else ""), bars("Wear and tear charged, % of fixed assets", [["%", rate]], u="%"))
    wip = g("b:CWIP")
    w3, f3 = three(wip), three(fa)
    if w3 and f3 and min(f3) > 0:
        s = [100 * a / b_ for a, b_ in zip(w3, f3)]
        out["unbuilt"] = (min(s) > 35, f"Unfinished projects stood at {rs(w3[0])} in {last}, {s[0]:.0f}% of the assets in use. A year before it was {s[1]:.0f}%, and {s[2]:.0f}% before that.", bars("Assets in use and unfinished work, ₹ crore", [["In use", fa], ["Unfinished", wip]]))
    res, eq, pay = g("b:Reserves"), g("b:Equity Capital"), g("p:Dividend Payout %")
    if a and all(last - j in res and last - j in eq for j in (0, 3)):
        kept = sum(np_[last - j] * (1 - min(100, pay.get(last - j) or 0) / 100) for j in range(3))
        grew = res[last] + eq[last] - res[last - 3] - eq[last - 3]
        fine = kept > 0 and sum(a) > 0
        hit = fine and grew < .5 * kept and kept - grew > .1 * (res[last - 3] + eq[last - 3])
        if fine:
            out["lost"] = (hit, f"It kept {rs(kept)} of profit {span}, after dividends. The owners' funds " + (f"grew by {rs(grew)}." if grew >= 0 else f"fell by {rs(-grew)}."), bars("Owners' funds at each year end, ₹ crore", [["Owners' funds", {k: res[k] + eq[k] for k in res if k in eq}]]))
    return out


MON = {m: j for j, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def refiled(con, i, b):
    """Sales of each quarter as first filed beside the figure shown for it now."""
    f, now = {}, {}
    for p, v, a, u in con.execute("SELECT period_end, value, announced_at, source_url FROM company_financials WHERE isin = ? AND line_item = 'revenue' AND period_type = 'Q' AND basis = ? AND value > 0", (i, "consolidated" if b["cons"] else "standalone")):
        f[p[:7]] = (v, a, u)
    for c, v in b["q"].items():
        m = re.fullmatch(r"([A-Z][a-z]{2}) (\d{4})", c)
        if m and v:
            now[f"{m[2]}-{MON[m[1]]:02d}"] = v
    k = sorted(set(f) & set(now))
    if len(k) < 5:
        return None
    r = {p: now[p] / f[p][0] for p in k}
    mid = st.median(r.values())
    if abs(mid - 1) > .02:                                                     # the two count sales differently in every quarter (excise, freight): nothing can be read from it
        return None
    odd = [p for p in k if abs(r[p] / mid - 1) > .05]
    worst = max(k, key=lambda p: abs(r[p] / mid - 1))
    if len(odd) > len(k) / 2:
        return None
    t = f"Sales of the quarter to {T.month(worst)} were {rs(f[worst][0])} when first filed and are shown as {rs(now[worst])} now." if odd else f"The sales of its last {len(k)} quarters are the same today as when they were filed."
    return bool(odd), t, {"h": "Sales of each quarter, as first filed and as shown now, ₹ crore", "x": [T.month(p) for p in k][-8:], "s": [["As first filed", [round(f[p][0]) for p in k][-8:]], ["As shown now", [now[p] for p in k][-8:]]], "u": "₹ crore"}, f[worst][2] if odd else None


LEFT = re.compile(r"resign", re.I)
AUD = re.compile(r"statutory auditor|auditors?\b", re.I)
CFO = re.compile(r"chief financial officer|\bCFO\b", re.I)
SKIP = re.compile(r"secretarial auditor|cost auditor|internal auditor|appointment of (?:M/s|statutory)|reappoint", re.I)


def left(con, i):
    since, out, seen = (T.now().date() - timedelta(730)).isoformat(), [], set()
    for at, h, u in con.execute("SELECT announced_at, headline, source_url FROM news_item WHERE isin = ? AND announced_at >= ? AND headline LIKE '%resign%' ORDER BY announced_at DESC", (i, since)):
        w = "auditor" if AUD.search(h) and not SKIP.search(h) else "finance chief" if CFO.search(h) else None
        sub = bool(re.search(r"subsidiar", h, re.I))
        if w and (w, sub, at[:7]) not in seen:
            seen.add((w, sub, at[:7]))
            out.append([w, sub, at[:10], re.sub(r"\s+", " ", h)[:220], u])
    return out


def one(con, i):
    """Every check on one company."""
    def build():
        b = books().get(i)
        if not b or b["lender"]:
            return None
        F = flags(b)
        r = refiled(con, i, b)
        if r:
            F["filed"] = (r[0], r[1], r[2])
        L = left(con, i)
        feed = con.execute("SELECT count(*) FROM news_item WHERE isin = ?", (i,)).fetchone()[0]
        if L:
            F["people"] = (True, " ".join(f"{'The auditor' if w == 'auditor' else 'The finance chief'}{' of a material subsidiary' if s else ''} resigned: filed {T.day(d)}." for w, s, d, *_ in L[:3]), None)
        elif feed > 20:
            F["people"] = (False, "No resignation of the auditor or the finance chief has been filed in the last two years.", None)
        out = {}
        for k, (hit, t, ch) in F.items():
            out[k] = {"hit": bool(hit), "t": t, "chart": ch}
            if k == "filed" and r and r[3]:
                out[k]["link"] = ["The first filing", r[3]]
            if k == "people" and L:
                out[k]["links"] = [[f"{T.day(d)}: {h}", u] for _, _, d, h, u in L[:4]]
        return {"sym": b["sym"], "read": T.day(b["read"]), "url": b["url"], "cons": b["cons"], "f": out}
    return B.mem(("checks1", OWN, BOOK.stat().st_mtime_ns, i, N.wave(con)), build)


SEC = {"cash": "cash-flow", "owed": "ratios", "stock": "ratios", "other": "profit-loss", "interest": "profit-loss", "tax": "profit-loss", "wear": "balance-sheet", "unbuilt": "balance-sheet", "lost": "balance-sheet", "filed": "quarters"}


def page(con, key, i=None):
    import front as F
    if key not in B.base(con)["schemes"]:
        return {"found": False, "why": "Choose a fund first."}

    def build():
        U, rows, no = F.universe(con, key), [], []
        side = {}
        for (s, j), r in shortlist.names(con).items():
            side.setdefault(j, (s, r["sym"]))
        nm = T.names(con)
        for j in [*U, *(k for k in side if k not in U)]:
            r = one(con, j)
            name = N.person(j, con) or (nm.get(j) or {}).get("name") or (r or {}).get("sym") or j
            if not r or len(r["f"]) < 5:
                no.append(name)
                continue
            rows.append({"isin": j, "name": name, "w": round(U[j][3], 2) if j in U else 0, "b": round(U[j][2], 2) if j in U else 0, "cat": j in U, "side": side.get(j, (None,))[0], "v": [None if k not in r["f"] else int(r["f"][k]["hit"]) for k in ORDER], "n": sum(x["hit"] for x in r["f"].values()), "of": len(r["f"])})
        rows.sort(key=lambda r: (-r["n"], -max(r["w"], r["b"])))
        cat = [r for r in rows if r["cat"]]
        rate = [[sum(r["v"][n] == 1 for r in cat), sum(r["v"][n] is not None for r in cat)] for n in range(len(ORDER))]
        return {"rows": rows, "rate": rate, "no": sorted(no)}
    d = B.mem(("checks", OWN, BOOK.stat().st_mtime_ns, M.mark(con), N.wave(con), key), build)
    head = {"found": True, **d, "checks": [[k, C[k][0], C[k][1], C[k][5]] for k in ORDER], "src": [["Yearly and quarterly accounts", "company filings as collected by Screener, restated where the company restated them", "https://www.screener.in", "outside"], ["Quarterly sales as first filed", "results files on the NSE", "https://www.nseindia.com/companies-listing/corporate-filings-financial-results", "filed"], ["Resignations", "company announcements on the NSE", "https://www.nseindia.com/companies-listing/corporate-filings-announcements", "filed"], ["The limits", "our own, fixed before the first run and never tested as a way to find fraud or to pick shares", None, "ours"]]}
    if not i:
        return head
    r = one(con, i)
    if not r:
        return {**head, "one": None, "miss": "We do not run these checks here: it is a lender or an insurer, or we hold no accounts for it."}
    me = next((x for x in d["rows"] if x["isin"] == i), None)
    L = []
    for n, k in enumerate(ORDER):
        x = r["f"].get(k)
        L.append({"id": k, "name": C[k][0], "q": C[k][1], "why": C[k][2], "plain": C[k][3], "settle": C[k][4], "limit": C[k][5], "rate": d["rate"][n], "link": [f"Screener, read {r['read']}", f"{r['url']}#{SEC[k]}"] if k in SEC else None, **({"hit": x["hit"], "t": x["t"], "chart": x["chart"], "links": x.get("links") or ([x["link"]] if x.get("link") else [])} if x else {"hit": None, "t": "We hold too few years, or it does not apply."})})
    L.sort(key=lambda x: (x["hit"] is not True, x["hit"] is None, ORDER.index(x["id"])))
    return {**head, "one": {"isin": i, "name": me["name"] if me else N.person(i, con) or r["sym"], "n": sum(x["hit"] is True for x in L), "of": sum(x["hit"] is not None for x in L), "list": L, "basis": "group" if r["cons"] else "company-only", "w": me and me["w"], "b": me and me["b"]}}


def _selftest(con=None):
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    y = {"p:Net Profit": {2021: 90, 2022: 90, 2023: 90, 2024: 100, 2025: 100, 2026: 100}, "c:Cash from Operating Activity": {2024: 10, 2025: 20, 2026: 30}, "r:Debtor Days": {2023: 40, 2024: 40, 2025: 40, 2026: 60}, "b:Reserves": {2023: 500, 2026: 520}, "b:Equity Capital": {2023: 10, 2026: 10}, "p:Tax %": {2024: 25, 2025: 25, 2026: 26}, "p:Profit before tax": {2024: 130, 2025: 130, 2026: 130}}
    f = flags({"y": y})
    assert f["cash"][0] and f["owed"][0] and f["lost"][0] and not f["tax"][0] and "20 for every" in f["cash"][1] and set(C) == set(ORDER) and len(C) == 11
    import reading as X
    d = page(con, X.HOME)
    assert len(d["rows"]) > 70 and all(len(r["v"]) == 11 for r in d["rows"])
    for r in d["rows"]:
        o = page(con, X.HOME, r["isin"])["one"]
        assert o["n"] == r["n"], r["name"]
        T.assert_plain(o, skip=("isin", "id", "links", "link"))
    print("checks selftest ok:", len(d["rows"]), "companies;", dict(zip(ORDER, d["rate"])), "none:", len(d["no"]))
    if "-v" in sys.argv:
        for r in d["rows"][:22]:
            print(r["name"], r["w"], r["side"], [ORDER[n] for n, v in enumerate(r["v"]) if v == 1])
        for x in page(con, X.HOME, d["rows"][0]["isin"])["one"]["list"]:
            print(x["hit"], x["name"], "|", x["t"])


if __name__ == "__main__":
    _selftest()
