"""The evidence behind one company's rating: ten questions, each answered in full sentences with the figures, a picture, a comparison with its competitors and the page it came from.

  page(con, key, isin)      everything on one company, for the fund being looked at
  size(con, isin)           how much can be bought or sold before the trade itself costs too much: NSE's measured cost, plus the square-root rule for larger orders
  accounts(con)             yearly and quarterly accounts of every company we hold (500 large ones and the smaller shares of the transport category)

Every part has: v (1 speaks for owning it, -1 against, 0 neither), line (the finding), points (why), charts, src (what, where, link, kind) and how (the working).
Kinds: filed (company or exchange document), outside (vendor or broker, assumed), ours (our own working). Years are restated accounts: right for judging a company today,
never used for a test on the past. Nothing here is a tested signal, and nothing changes the rating, which comes from reading.py.
"""
import json
import math
import re
import sqlite3
import statistics as st
import sys
import threading
from collections import defaultdict
from pathlib import Path

import numpy as np

import boat as B
import company as C
import drivers as D
import notes as N
import pm as P
import reading as RD
import rivals as R
import said as SD
import sales
import statements as S
import today as T

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ohlc                                                                    # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OWN = N.mark(Path(__file__))
SMALL, COST, WB = ROOT / "data/processed/category_accounts.json", ROOT / "data/processed/impact_cost.json", ROOT / "data/raw/macro/worldbank_cmo"
MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
WANT = {("profit-loss", "Sales"): "sales", ("profit-loss", "Revenue"): "sales", ("profit-loss", "Operating Profit"): "op", ("profit-loss", "Financing Profit"): "op", ("profit-loss", "OPM %"): "opm", ("profit-loss", "Financing Margin %"): "opm",
        ("profit-loss", "Net Profit"): "np", ("profit-loss", "EPS in Rs"): "eps", ("cash-flow", "Cash from Operating Activity"): "cfo", ("cash-flow", "Free Cash Flow"): "fcf", ("ratios", "ROCE %"): "roce", ("ratios", "Working Capital Days"): "wc",
        ("ratios", "Debtor Days"): "dd", ("ratios", "Inventory Days"): "inv", ("balance-sheet", "Borrowings"): "debt"}
CASH_TIERS, RETURN_TIERS = (5, 3), (20, 12)                                    # our cut-offs, declared here before the first run: UTI prints its tiers but not where it cuts them
IMPACT = 1.0                                                                   # the square-root rule's constant: "about one" in the studies; one is on the careful side
FEES = .222                                                                    # delivery trade, both ways, % (scripts/core/costs.py)
LAW = "https://www.sebi.gov.in/sebi_data/commondocs/oct-2023/Chapter-4-Comprehensive_Risk_Management_for_Cash_p.pdf"
ROOTLAW = "https://arxiv.org/abs/1105.1694"
CMO = "https://thedocs.worldbank.org/en/doc/2ac43f46629cf90c2ea5b8929a343593-0050012026/related/CMO-October-2026-Forecasts.pdf"
OUTLOOK = {"brent": ("Brent crude oil", "US$ a barrel", 69, 91, 79, 70), "aluminium": ("Aluminium", "US$ a tonne", 2632, 3250, 3100, 3000), "copper": ("Copper", "US$ a tonne", 9947, 13200, 13000, 12500), "iron": ("Iron ore", "US$ a tonne", 100.2, 98, 95, 92),
           "rubber": ("Natural rubber", "US$ a kilo", 1.77, 2.20, 2.30, 2.32), "lng": ("Liquefied gas, Japan", "US$ per mmBtu", 12, 20, 18, 13), "lead": ("Lead", "US$ a tonne", 1962, 1910, 1925, 1950)}      # 2025 actual, 2026-2028 forecast, October 2026 edition
FEEDS = {"Tyres": ["rubber", "brent"], "Airlines": ["brent"], "Cars and SUVs": ["iron", "aluminium", "copper"], "Two and three wheelers": ["iron", "aluminium", "copper"], "Auto parts": ["iron", "aluminium", "copper", "rubber"], "Trucks and buses": ["iron", "aluminium", "copper"]}
PLACE = {"INE287B01021": "Auto parts"}                                          # Subros makes car air conditioning; the industry file puts it with forgings
LOCK = threading.Lock()
inr = lambda x, d=0: f"₹{ind(x, d)}"


def ind(x, d=0):
    """1,78,045, the way Indian accounts print it."""
    s, n = "-" if x < 0 else "", f"{abs(x):.{d}f}"
    a, _, z = n.partition(".")
    if len(a) > 3:
        a = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", a[:-3]) + "," + a[-3:]
    return s + a + ("." + z if z else "")

pct = lambda x, d=0: f"{abs(x):.{d}f}%"
updown = lambda x, a="rose", b="fell": a if x >= 0 else b
med = lambda v: st.median(v) if v else None
rnd = lambda x, d=1: None if x is None or x != x else round(x, d)


# ---------- accounts ----------
def key_of(label):
    m = re.match(r"([A-Z][a-z]{2}) (\d{4})(.*)", label or "", re.S)
    return (f"{m[2]}-{MON[m[1]]:02d}", bool(re.search(r"\d+m", m[3]))) if m and m[1] in MON else (None, False)


def accounts(con):
    """isin -> {y: {period: line values}, q: ..., odd: years that are not twelve months, url, name, sym, lender, read, basis}"""
    def build():
        out = {}

        def put(i, s, l, label, v):
            k, odd = key_of(label)
            if k is None or v is None:
                return
            a = out.setdefault(i, {"y": defaultdict(dict), "q": defaultdict(dict), "odd": set(), "lender": False})
            n = WANT.get(("profit-loss" if s == "quarters" else s, l))
            if n:
                a["q" if s == "quarters" else "y"][k][n] = v
                a["lender"] |= l in ("Financing Profit", "Revenue")
                if odd and s != "quarters":
                    a["odd"].add(k)
        for i, s, l, p, v, b, d in con.execute("""SELECT v.isin, v.statement, v.line_item, v.period_label, v.value, v.basis, v.snapshot_date FROM vendor_fundamentals_snapshot v
                JOIN (SELECT isin i, max(snapshot_date) d FROM vendor_fundamentals_snapshot GROUP BY isin) m ON m.i = v.isin AND m.d = v.snapshot_date WHERE v.line_item IN (%s)""" % ",".join("?" * len({l for _, l in WANT})), sorted({l for _, l in WANT})):
            put(i, s, l, p, v)
            if i in out:
                out[i].update(basis=b, read=d)
        if SMALL.exists():
            for i, a in json.loads(SMALL.read_text(encoding="utf-8")).items():
                if i in out:
                    continue
                for s, t in a["tables"].items():
                    for l, *v in t["rows"]:
                        for c, x in zip(t["columns"][1:], v):
                            put(i, s, l, c, figure(x))
                if i in out:
                    out[i].update(basis=a["basis"], read=a["read"], url=a["url"], sym=a["symbol"], name=re.sub(r"\s+(Ltd\.?|Limited)$", "", a["name"]))
        fx = B.facts(con)
        for i, a in out.items():
            a["sym"] = a.get("sym") or (fx.get(i) or {}).get("symbol")
            a["url"] = a.get("url") or f"https://www.screener.in/company/{a['sym']}/" + ("consolidated/" if a["basis"] == "consolidated" else "")
            a["name"] = a.get("name") or N.person(i, con) or (fx.get(i) or {}).get("name") or a["sym"]
            for t in (a["y"], a["q"]):
                for x in t.values():                                           # Screener prints whole per cents; the change of a year needs the decimals
                    if not a["lender"] and x.get("opm") is not None and x.get("op") is not None and (x.get("sales") or 0) > 0 and abs(100 * x["op"] / x["sales"] - x["opm"]) < 1:
                        x["opm"] = 100 * x["op"] / x["sales"]
            a["y"], a["q"] = {k: a["y"][k] for k in sorted(a["y"]) if "sales" in a["y"][k]}, {k: a["q"][k] for k in sorted(a["q"])}
        return out
    return B.mem(("proofacc", OWN, SMALL.stat().st_mtime_ns if SMALL.exists() else 0), build)


def figure(x):
    m = re.fullmatch(r"[+]?(-?[\d,]*\.?\d+)%?", (x or "").strip()) if isinstance(x, str) else None
    return float(m[1].replace(",", "")) if m else x if isinstance(x, (int, float)) else None


def back(k, years=1):
    return f"{int(k[:4]) - years}{k[4:]}"


def cagr(a, z, n):
    return None if not a or not z or a <= 0 or z <= 0 else 100 * ((z / a) ** (1 / n) - 1)


def tiers(a):
    """How often the business brought in cash, how much of its profit arrived as cash, and what it earned on its capital, over the last five full years."""
    ys = [k for k in a["y"] if k not in a["odd"] and "cfo" in a["y"][k]][-5:]
    if len(ys) < 5 or a["lender"] or back(ys[-1], 4) != ys[0]:
        return None
    y = a["y"]
    pos, cfo, op = sum(y[k]["cfo"] > 0 for k in ys), sum(y[k]["cfo"] for k in ys), sum(y[k].get("op") or 0 for k in ys)
    ro = [y[k]["roce"] for k in ys if y[k].get("roce") is not None]
    avg = sum(ro) / len(ro) if len(ro) == 5 else None
    return {"from": ys[0], "to": ys[-1], "pos": pos, "cfo": cfo, "op": op, "conv": 100 * cfo / op if op > 0 else None, "roce": avg, "now": ro[-1] if ro else None, "fcf": sum(y[k].get("fcf") or 0 for k in ys),
            "c": 1 if pos >= CASH_TIERS[0] else 2 if pos >= CASH_TIERS[1] else 3, "r": None if avg is None else 1 if avg >= RETURN_TIERS[0] else 2 if avg >= RETURN_TIERS[1] else 3}


def group(con, i):
    """Its listed competitors: the companies in the same part of the industry whose accounts we hold."""
    sg, A = {**R.segments(con), **PLACE}, accounts(con)
    s = sg.get(i)
    g = [j for j in A if sg.get(j) == s and j != i and A[j]["q"]]
    return s or "its industry", g


def words(s):
    return {"Cars and SUVs": "car makers", "Two and three wheelers": "two- and three-wheeler makers", "Auto parts": "auto parts makers", "Tyres": "tyre makers", "Airlines": "airlines", "Trucks and buses": "truck and bus makers", "Ports": "port companies", "Logistics": "logistics companies"}.get(s, f"companies in {s[:1].lower() + s[1:]}")


def src(a, extra=()):
    return [["Yearly and quarterly accounts", f"company filings as collected by Screener, {'group' if a['basis'] == 'consolidated' else 'company-only'} accounts, read {T.day(a['read'])}", a["url"], "filed"], *extra]


# ---------- 1. is it winning ----------
def growth(con, i, A):
    a = A[i]
    s, G = group(con, i)
    q = list(a["q"])
    if len(q) < 5 or back(q[-1]) not in a["q"]:
        return None
    z = q[-1]
    me = lambda k: cagr(a["q"].get(back(k), {}).get("sales"), a["q"][k].get("sales"), 1)
    g = me(z)
    if g is None:
        return None
    rest = [j for j in G if A[j]["q"].get(z, {}).get("sales") and A[j]["q"].get(back(z), {}).get("sales")]
    each = sorted(([A[j]["name"], cagr(A[j]["q"][back(z)]["sales"], A[j]["q"][z]["sales"], 1), j] for j in rest), key=lambda r: -(r[1] or -999))
    each = [r for r in each if r[1] is not None]
    pts, charts, v, share = [], [], 0, None
    line = f"Sales were {inr(a['q'][z]['sales'])} crore in the quarter to {T.month(z)}, {pct(g)} {'above' if g >= 0 else 'below'} the same quarter a year before."
    if len(each) >= 3:
        s0, s1 = sum(A[j]["q"][back(z)]["sales"] for j in rest), sum(A[j]["q"][z]["sales"] for j in rest)
        them, mid = 100 * (s1 / s0 - 1), med([r[1] for r in each])
        v = 1 if g >= mid + 3 else -1 if g <= mid - 3 else 0
        beat = sum(r[1] < g for r in each)
        line += f" The middle one of {len(each)} other listed {words(s)} {updown(mid, 'grew', 'shrank')} {pct(mid)}, so it is {'growing faster than its field' if v > 0 else 'falling behind its field' if v < 0 else 'moving with its field'}."
        top = max(rest, key=lambda j: A[j]["q"][z]["sales"] - A[j]["q"][back(z)]["sales"])
        rise, most = s1 - s0, A[top]["q"][z]["sales"] - A[top]["q"][back(z)]["sales"]
        if len(each) >= 4 and rise > 0 and most > .5 * rise:                   # one giant's bad quarter a year ago must not pass for the group's growth
            wo = 100 * ((s1 - A[top]["q"][z]["sales"]) / (s0 - A[top]["q"][back(z)]["sales"]) - 1)
            pts.append(f"Added together, the {len(each)} grew {pct(them)}, but {100 * most / rise:.0f}% of that came from {A[top]['name']} alone. Without it the others grew {pct(wo)}.")
        pts.append(f"It grew faster than {beat} of those {len(each)} companies. The fastest was {each[0][0]} at {each[0][1]:+.0f}%, the slowest {each[-1][0]} at {each[-1][1]:+.0f}%.")
        ks = [k for k in q[-13:] if all(k in A[j]["q"] and A[j]["q"][k].get("sales") for j in rest)] if len(rest) <= 25 else []
        full = rest
        if len(ks) < 6 and len(rest) <= 25:                                    # one late listing must not cut the history of the rest
            full = [j for j in rest if sum(1 for k in q[-13:] if A[j]["q"].get(k, {}).get("sales")) == len(q[-13:])]
            ks = q[-13:] if len(full) >= 3 else []
        if len(ks) >= 6:
            sh = [100 * a["q"][k]["sales"] / (a["q"][k]["sales"] + sum(A[j]["q"][k]["sales"] for j in full)) for k in ks]
            share = sh[-1] - sh[ks.index(back(z))] if back(z) in ks else None
            if share is not None:
                worth = abs(share) / 100 * (a["q"][z]["sales"] + sum(A[j]["q"][z]["sales"] for j in full))
                pts.append(f"Of every ₹100 these companies sold, ₹{sh[-1]:.1f} was its own, " + ("the same as a year before." if abs(share) < .15 else f"against ₹{sh[ks.index(back(z))]:.1f} a year before. That shift is worth about {inr(worth)} crore of sales a quarter."))
            charts.append({"t": "lines", "h": f"Its share of all sales by listed {words(s)}, %", "x": [T.month(k) for k in ks], "s": [{"n": a["name"], "v": [round(x, 2) for x in sh]}], "u": "%"})
        charts.append({"t": "rank", "h": f"Sales growth, quarter to {T.month(z)} against a year before, %", "rows": [[n, round(x, 1), 0, j] for n, x, j in pick([[a["name"], g, i], *each], i, 13)], "me": a["name"], "u": "%"})
    sold = sales.company(con, i)
    pts += [s for s, _, _ in sold]                                             # what customers registered, which comes out months before the accounts
    old = [me(k) for k in q[-8:] if back(k) in a["q"]]
    old = [x for x in old if x is not None]
    if len(old) >= 4:
        run = "speeding up" if old[-1] > old[-2] > old[-3] else "slowing" if old[-1] < old[-2] < old[-3] else None
        pts.append(f"Growth in the last {len(old)} quarters, oldest first: " + ", ".join(f"{x:+.0f}%" for x in old) + "." + (f" It has been {run} for three quarters in a row." if run else ""))
    ys = [k for k in a["y"] if k not in a["odd"]]
    if len(ys) >= 6 and back(ys[-1], 5) in ys:
        L = cagr(a["y"][back(ys[-1], 5)]["sales"], a["y"][ys[-1]]["sales"], 5)
        if L is not None:
            pts.append(f"Over the five years to {T.month(ys[-1])} its sales {updown(L, 'grew', 'shrank')} {pct(L)} a year." + (" That count starts from the Covid year, which flatters it." if ys[-1] == "2026-03" else ""))
    return {"id": "growth", "six": "business", "q": "Is it winning business from its competitors?", "v": v, "line": line, "points": pts, "charts": charts, "src": src(a, [["Which companies count as competitors", "NSE's industry labels", "https://www.nseindia.com/products-services/industry-classification", "filed"], *([["Vehicles sold to customers", f"FADA, the dealers' body, release of {sold[0][2]}", sold[0][1], "outside"]] if sold else [])]),
            "how": f"Growth compares one quarter with the same quarter a year before, so seasons cancel out. The group is every listed company with the same industry label whose accounts we hold ({len(G)}). Group accounts include overseas arms and side businesses, so a share of the group's sales is not a share of vehicles sold. It speaks for the company when it beats the middle competitor by 3 points or more, against it when it trails by 3."}


def pick(rows, i, n):
    """The best, the worst and the company itself, in order."""
    rows = sorted((r for r in rows if r[1] is not None), key=lambda r: -r[1])
    if len(rows) <= n:
        return rows
    k = next(j for j, r in enumerate(rows) if r[2] == i)
    keep = set(range(n // 2)) | set(range(len(rows) - n // 2 + 1, len(rows))) | {k}
    return [r for j, r in enumerate(rows) if j in keep]


# ---------- 2. margins ----------
def bridge(sym):
    """What moved the operating margin over a year, from the cost lines in the results the company filed."""
    f = [x for x in S.filings(sym, None) if (x.get("q") or {}).get("RevenueFromOperations")]
    if len(f) < 5:
        return None
    z = f[-1]
    o = next((x for x in f if x["end"][:7] == back(z["end"][:7]) and x["basis"] == z["basis"]), None)
    if not o:
        return None

    def cut(x):
        q, r = x["q"], x["q"]["RevenueFromOperations"]
        m = sum(q.get(k) or 0 for k in ("CostOfMaterialsConsumed", "PurchasesOfStockInTrade", "ChangesInInventoriesOfFinishedGoodsWorkInProgressAndStockInTrade"))
        e, oth = q.get("EmployeeBenefitExpense"), q.get("OtherExpenses")
        if e is None or oth is None:
            return None
        return {"mat": 100 * m / r, "staff": 100 * e / r, "other": 100 * oth / r, "margin": 100 * (r - m - e - oth) / r}
    a, b = cut(o), cut(z)
    if not a or not b or not -40 < b["margin"] < 70 or not -40 < a["margin"] < 70:
        return None
    return {"q": z["end"][:7], "was": a, "now": b, "url": z["url"], "url0": o["url"], "at": z["at"], "rows": [["Materials and goods bought", a["mat"] - b["mat"]], ["Staff", a["staff"] - b["staff"]], ["Everything else: freight, power, advertising, warranty", a["other"] - b["other"]]]}


def agree(b, m1, m0):
    """The filed cost lines may only explain a margin they reproduce. On 25 Dec 2026 Tata Motors' trucks read as 0.1% to 7.7% (a loss on shares sat in 'other expenses') when the margin had gone from 11% to 10%."""
    return abs(b["now"]["margin"] - m1) <= 1.5 and abs(b["was"]["margin"] - m0) <= 1.5


def margin(con, i, A):
    a = A[i]
    s, G = group(con, i)
    q = [k for k in a["q"] if a["q"][k].get("opm") is not None]
    if len(q) < 5 or back(q[-1]) not in q or a["lender"]:
        return None
    z = q[-1]
    m1, m0 = a["q"][z]["opm"], a["q"][back(z)]["opm"]
    ch = m1 - m0
    ys = [k for k in a["y"] if a["y"][k].get("opm") is not None and k not in a["odd"]][-10:]
    ten = [a["y"][k]["opm"] for k in ys]
    avg = sum(ten[-5:]) / len(ten[-5:]) if len(ten) >= 5 else None
    oth = [(A[j]["q"][z]["opm"] - A[j]["q"][back(z)]["opm"], A[j]["name"], A[j]["q"][z]["opm"], j) for j in G if A[j]["q"].get(z, {}).get("opm") is not None and A[j]["q"].get(back(z), {}).get("opm") is not None and not A[j]["lender"]]
    gm = med([r[0] for r in oth]) if len(oth) >= 3 else None
    b, note = bridge(a["sym"]), None
    if b and b["q"] == z and not agree(b, m1, m0):
        note = f"The cost lines in the two filings give a different margin, ₹{b['now']['margin']:.1f} now and ₹{b['was']['margin']:.1f} a year before. That usually means they include one-off items, excise duty or finance costs, which the figure above leaves out. So we do not split the change line by line."
        b = None
    if b and b["q"] == z:
        m1, m0, ch = b["now"]["margin"], b["was"]["margin"], b["now"]["margin"] - b["was"]["margin"]
    line = f"It {'kept' if m1 >= 0 else 'lost'} ₹{abs(m1):.1f} {'of' if m1 >= 0 else 'on'} every ₹100 of sales {'as operating profit ' if m1 >= 0 else 'from its operations '}in the quarter to {T.month(z)}, against {'' if m0 >= 0 else 'a loss of '}₹{abs(m0):.1f} a year before."
    pts, charts, v = [note] if note else [], [], 0
    if b and b["q"] == z:
        big = max(b["rows"], key=lambda r: abs(r[1]))
        if abs(big[1]) >= .3:
            line += f" The biggest change was in {big[0].split(':')[0].lower()}, which {'took ₹%.1f more' % -big[1] if big[1] < 0 else 'took ₹%.1f less' % big[1]} out of every ₹100."
        pts.append("Line by line, each ₹100 of sales now pays for: " + ", ".join(f"{n} ₹{b['now'][k]:.1f} (was ₹{b['was'][k]:.1f})" for n, k in (("materials and goods", "mat"), ("staff", "staff"), ("everything else", "other"))) + ".")
        charts.append({"t": "bridge", "h": f"What moved the margin between {T.month(back(z))} and {T.month(z)}, in rupees of every ₹100 of sales", "from": round(m0, 1), "to": round(m1, 1), "rows": [[n, round(x, 2)] for n, x in b["rows"]]})
    if gm is not None:
        side = ("The squeeze is on the whole group, which points to material prices or demand and usually passes." if ch <= -1 and gm <= -.5 else "Its competitors held their margins, so this is the company's own problem until it shows otherwise." if ch <= -1 else
                "Most of the group improved too, so part of this is a kinder season for everyone." if ch >= 1 and gm >= .5 else "Its competitors did not improve, so this is its own doing." if ch >= 1 else "It held up better than its group." if ch >= gm + .7 else "It did worse than its group." if ch <= gm - .7 else "Neither moved much.")
        pts.append(f"The middle company among {len(oth)} listed {words(s)} saw its margin {updown(gm, 'rise', 'fall')} {abs(gm):.1f} points over the same year. {side}")
        v = 1 if ch >= 1 and ch >= gm else -1 if ch <= -1 and ch <= gm - .5 else 0
        rk = sorted(oth, key=lambda r: -r[2])
        above = sum(r[2] < a["q"][z]["opm"] for r in rk)
        pts.append(f"Its margin is the highest of them; the next is {rk[0][1]} at {rk[0][2]:.0f}%." if above == len(rk) else f"Its margin is higher than {above} of the {len(rk)}. The highest is {rk[0][1]} at {rk[0][2]:.0f}%.")
        charts.append({"t": "rank", "h": f"Operating margin, quarter to {T.month(z)}, %", "rows": [[n, round(x, 1), 0, j] for n, x, j in pick([[a["name"], a["q"][z]["opm"], i], *[[r[1], r[2], r[3]] for r in oth]], i, 13)], "me": a["name"], "u": "%"})
    if avg is not None:
        hi, lo = max(zip(ten, ys)), min(zip(ten, ys))
        pts.append(f"Its yearly margin has averaged {avg:.0f}% over five years. The best of the last {len(ten)} years was {hi[0]:.0f}% ({T.month(hi[1])}) and the worst {lo[0]:.0f}% ({T.month(lo[1])}).")
        charts.append({"t": "bars", "h": "Operating margin by year, %", "x": [T.month(k)[-4:] if k[5:] == ys[-1][5:] else T.month(k) for k in ys], "s": [{"n": "Margin", "v": ten}], "u": "%"})
    x = [["The two sets of quarterly results compared", f"filed with NSE on {T.day(b['at'][:10])}", b["url"], "filed"], ["The same quarter a year before", "filed with NSE", b["url0"], "filed"]] if b else []
    return {"id": "margin", "six": "business", "q": "Where did the margin go, and will it come back?", "v": v, "line": line, "points": pts, "charts": charts, "src": x + src(a),
            "how": "Operating profit is sales minus materials, staff and other running costs, before interest, tax and depreciation. The split uses the cost lines the company filed for each quarter. A fall that the whole group shares is read as passing; a fall it suffers alone is read as its own. That is a rule of thumb, not a forecast."}


# ---------- 3. cash and return on capital ----------
def cash(con, i, A):
    a, t = A[i], tiers(A[i])
    if not t:
        return None
    s, G = group(con, i)
    oth = [(A[j]["name"], x, j) for j in G if (x := tiers(A[j])) and x["to"] == t["to"]]
    span = f"the five years to {T.month(t['to'])}"
    line = f"Running the business brought in cash in {t['pos']} of the last 5 years."
    if t["conv"] is not None:
        line += f" Out of every ₹100 of operating profit in {span}, ₹{t['conv']:.0f} arrived as cash."
    pts, charts = [], []
    v = 1 if t["c"] == 1 and (t["conv"] or 0) >= 70 and t["r"] in (1, 2) else -1 if t["c"] == 3 or (t["conv"] is not None and t["conv"] < 45) or t["r"] == 3 else 0
    if v:                                                                      # the sentence names what decided the verdict, else good cash can stand under "against"
        line = verdict(t, v, span)
    if t["roce"] is not None:
        pts.append(f"It earned {t['roce']:.0f}% a year on the capital in the business, on average, and {t['now']:.0f}% in the last year. " + ("That is well above what money costs, so growth adds value." if t["roce"] >= RETURN_TIERS[0] else "That is above what money costs, though not by much." if t["roce"] >= RETURN_TIERS[1] else "That is close to or below what money costs, so growth alone does not make owners richer."))
    if len(oth) >= 3:
        c = [r for r in oth if r[1]["conv"] is not None]
        ro = [r for r in oth if r[1]["roce"] is not None]
        if t["conv"] is not None and c:
            pts.append(f"The middle company among {len(c)} listed {words(s)} turned ₹{med([r[1]['conv'] for r in c]):.0f} of every ₹100 into cash. This one does better than {sum(r[1]['conv'] < t['conv'] for r in c)} of them.")
            charts.append({"t": "dots", "h": f"Cash and return against its competitors, {span}", "xl": "Cash from every ₹100 of operating profit, ₹", "yl": "Return on capital, % a year", "rows": [[a["name"], rnd(t["conv"], 0), rnd(t["roce"]), 1, i]] + [[n, rnd(x["conv"], 0), rnd(x["roce"]), 0, j] for n, x, j in c if x["roce"] is not None and abs(x["conv"]) < 250 and x["roce"] > -60]})
        if t["roce"] is not None and ro:
            pts.append(f"Its return on capital beats {sum(r[1]['roce'] < t['roce'] for r in ro)} of {len(ro)} competitors.")
    ys = [k for k in a["y"] if "cfo" in a["y"][k] and k not in a["odd"]][-10:]
    charts.insert(0, {"t": "bars", "h": "Operating profit and the cash that arrived, ₹ crore", "x": [T.month(k)[-4:] if k[5:] == ys[-1][5:] else T.month(k) for k in ys], "s": [{"n": "Operating profit", "v": [a["y"][k].get("op") for k in ys]}, {"n": "Cash from the business", "v": [a["y"][k]["cfo"] for k in ys]}], "u": "₹ crore"})
    w = [(k, a["y"][k].get("wc")) for k in ys if a["y"][k].get("wc") is not None]
    if len(w) >= 4 and abs(w[-1][1] - w[-4][1]) >= 8:
        d = w[-1][1] - w[-4][1]
        pts.append(f"Money tied up in stock and unpaid bills went from {w[-4][1]:.0f} days of sales in {T.month(w[-4][0])} to {w[-1][1]:.0f} in {T.month(w[-1][0])}. " + ("Each extra day is cash the business has earned but cannot use yet." if d > 0 else "That freed cash."))
    if t["fcf"]:
        pts.append(f"After what it spent on plants and machines, {'₹%s crore was left' % format(round(t['fcf']), ',') if t['fcf'] > 0 else 'it was short by ₹%s crore' % format(round(-t['fcf']), ',')} over the five years.")
    ct = {1: "the top cash group (cash in all 5 years)", 2: "the middle cash group (3 or 4 of 5 years)", 3: "the bottom cash group (2 years or fewer)"}[t["c"]]
    rt = {1: f"the top return group ({RETURN_TIERS[0]}% or more)", 2: f"the middle return group ({RETURN_TIERS[1]} to {RETURN_TIERS[0]}%)", 3: f"the bottom return group (under {RETURN_TIERS[1]}%)", None: None}[t["r"]]
    pts.append(f"Sorted the way your fund house sorts companies, it falls in {ct}" + (f" and {rt}." if rt else "."))
    if a["basis"] == "consolidated" and a["sym"] in C.ARM:
        if v < 0:
            v, line = 0, f"Running the business brought in cash in {t['pos']} of the last 5 years. These accounts include {C.ARM[a['sym']]}, which hands out cash when it grows, so a low figure is not counted against it."
        pts.append(f"These accounts include {C.ARM[a['sym']]}. A lender hands out cash when it grows, which makes the group's cash look worse than the main business really is, so we do not count this against it.")
    return {"id": "cash", "six": "business", "q": "Does the profit arrive as cash, and does it earn enough on its capital?", "v": v, "line": line, "points": pts, "charts": charts, "tier": [t["c"], t["r"]],
            "src": src(a, [["Sorting companies by cash and return", "UTI Transportation & Logistics Fund presentation, May 2020, page 15", "https://www.utimf.com/mutual-funds/uti-transportation-logistics-fund", "filed"]]),
            "how": f"The fund house counts how many of the last five years brought in cash from the business and the five-year average return on capital, and puts companies in three groups on each. It does not publish where it draws the lines, so ours are: cash in 5, 3 to 4, or fewer than 3 years; return of {RETURN_TIERS[0]}% or more, {RETURN_TIERS[1]} to {RETURN_TIERS[0]}%, or less. It speaks for the company with cash in all five years, at least ₹70 of every ₹100 of profit in cash and a return of {RETURN_TIERS[1]}% or more."}


def verdict(t, v, span):
    """The cash and capital answer in one sentence that names the reason for it."""
    got = f"₹{t['conv']:.0f} of every ₹100 of operating profit in {span} arrived as cash" if t["conv"] is not None else f"the business brought in cash in {t['pos']} of the last 5 years"
    if v > 0:
        return f"Its profit is real cash: {got}, and it earned {t['roce']:.0f}% a year on its capital."
    if t["c"] == 3:
        return f"The business brought in cash in only {t['pos']} of the last 5 years." if t["pos"] else "The business used up cash in every one of the last 5 years."
    if t["conv"] is not None and t["conv"] < 45:
        return f"Only {got}." if t["conv"] >= 0 else f"Over {span} the business used up cash while its accounts showed an operating profit."
    r = f"{t['roce']:.0f}" if round(t["roce"]) < RETURN_TIERS[1] else f"{t['roce']:.1f}"
    return f"It earned only {r}% a year on its capital over {span}, under the {RETURN_TIERS[1]}% that money roughly costs, so growing adds little for its owners." + (" The cash itself does arrive." if t["conv"] is not None and t["conv"] >= 70 else "")


# ---------- 4. what the price needs ----------
def grown(con):
    """Operating profit growth a year over ten years, for every company with accounts that long: the record any promise has to beat."""
    def build():
        A = accounts(con)
        out = []
        for i, a in A.items():
            ys = [k for k in a["y"] if k not in a["odd"] and a["y"][k].get("op") is not None]
            if ys and back(ys[-1], 10) in ys and not a["lender"]:
                g = cagr(a["y"][back(ys[-1], 10)]["op"], a["y"][ys[-1]]["op"], 10)
                if g is not None:
                    out.append(round(g, 1))
        return sorted(out)
    return B.mem(("proofgrown", OWN), build)


def pe_years(con, i, a):
    """Price at each year end over that year's profit a share, both on today's share count."""
    v = con.execute("SELECT price, pe FROM valuation_snapshot WHERE isin = ?", (i,)).fetchone()
    ys = [k for k in a["y"] if k not in a["odd"] and (a["y"][k].get("eps") or 0) > 0 and k >= "2019-03"]
    if not v or not v[0] or not v[1] or v[1] <= 0 or not ys:
        return None
    ttm = con.execute("SELECT value FROM vendor_fundamentals_snapshot WHERE isin = ? AND statement = 'profit-loss' AND line_item = 'EPS in Rs' AND period_label LIKE 'TTM%' ORDER BY snapshot_date DESC LIMIT 1", (i,)).fetchone()
    f = v[0] / v[1] / ttm[0] if ttm and ttm[0] and ttm[0] > 0 else 1.0
    f = 1.0 if .8 < f < 1.25 else f                                            # only a split or bonus since the page was read moves this
    out = []
    for k in ys:
        c = con.execute("SELECT close FROM price_daily WHERE entity = ? AND date <= ? AND date >= ? AND close > 0 ORDER BY date DESC LIMIT 1", (i, f"{k}-31", f"{k}-10")).fetchone()
        if c:
            out.append([k, round(c[0] / (a["y"][k]["eps"] * f), 1)])
    return {"rows": out, "now": round(v[1], 1), "price": v[0], "f": f} if len(out) >= 4 else None


def price(con, i, A, ah):
    a, u = A[i], C.universe(con).get(i) or {}
    s, G = group(con, i)
    U = C.universe(con)
    pts, charts, v, line = [], [], 0, None
    need, g5, pe = u.get("need"), u.get("g5"), u.get("pe")
    T10 = grown(con)
    x = []
    if need is not None and T10:
        n = sum(g >= need for g in T10)
        line = f"At today's price, a buyer who wants 12% a year needs free cash flow to " + (f"grow {need:.0f}% a year for ten years." if need >= .5 else "stay where it is for ten years; it need not grow." if need > -.5 else f"do no better than shrink {-need:.0f}% a year for ten years.")
        if need >= .5:
            line += f" {n or 'None'} of {len(T10)} listed companies grew operating profit that fast over the past ten."
        pts.append(f"Of {len(T10)} listed companies with ten years of accounts, {n} grew operating profit that fast ({100 * n / len(T10):.0f} in 100). The middle one managed {med(T10):.0f}% a year. These are today's Nifty 500 members, the ones that did well enough to be there, so the true odds are lower.")
        if g5 is not None:
            pts.append(f"Its own sales grew {g5:.0f}% a year over the last five years. " + ("The price asks for more than it has shown." if need > g5 + 3 else "The price asks for less than it has already shown." if need < g5 - 3 else "The price asks for about what it has shown."))
            v = -1 if need > g5 + 8 else 1 if need < g5 - 3 else 0
        ks = sorted({int(math.floor(g / 5) * 5) for g in T10})
        rng = range(max(-20, ks[0]), min(50, ks[-1]) + 5, 5)
        charts.append({"t": "hist", "h": "How fast listed companies really grew operating profit, a year over ten years", "x": [f"{k} to {k + 5}%" for k in rng], "v": [sum(k <= g < k + 5 for g in T10) for k in rng], "mark": [round((min(max(need, rng[0]), rng[-1] + 4.9) - rng[0]) / 5, 2), f"needed: {need:.0f}%"], "u": "companies"})
        x.append(["Growth the price needs", "our own working: cash flow for ten years, then 5% growth, at 12% a year", "#/methodology", "ours"])
    h = pe_years(con, i, a)
    if h:
        ps = [p for _, p in h["rows"]]
        m = med(ps)
        x.append(["Closing prices at each year end", "NSE daily price files", "https://www.nseindia.com/all-reports", "filed"])
        d = 100 * (m / h["now"] - 1)
        lo, hi = np.percentile(ps, 25), np.percentile(ps, 75)
        t = f"It trades at {h['now']:.0f} times the last four quarters' profit. At its last {len(ps)} year ends it was usually between {lo:.0f} and {hi:.0f}, with {m:.0f} in the middle."
        t += f" Back at {m:.0f} times, on the same profit, the price would be {pct(d)} {'lower' if d < 0 else 'higher'}." if abs(d) >= 5 else " That is where it is now."
        if line is None:
            line = t
        else:
            pts.append(t)
        v = v or (1 if d >= 15 else -1 if d <= -25 else 0)
        charts.append({"t": "bars", "h": "Price for every ₹1 of yearly profit, at each year end and today", "x": [T.month(k) for k, _ in h["rows"]] + ["Today"], "s": [{"n": "P/E", "v": ps + [h["now"]]}], "u": "", "hot": len(ps), "cap": round(3 * m)})
        z = (ah or {}).get("rows") or []
        if z and z[-1].get("eps") and z[-1]["eps"] > 0 and not ah.get("note"):
            tgt = m * z[-1]["eps"]
            ch = 100 * (tgt / h["price"] - 1)
            net = ch * (1 - .125) - FEES if ch > 0 else ch - FEES
            pts.append(f"A sum worth doing: brokers' average forecast is ₹{z[-1]['eps']:,.0f} a share for {z[-1]['name']} (assumed, not filed). At its own middle multiple of {m:.0f}, that is {inr(tgt)}, {pct(ch)} {'above' if ch >= 0 else 'below'} today's price" + (f", or {net:.0f}% after 12.5% tax and trading costs." if ch > 0 else "."))
            x.append(["Broker forecast", "average collected by Yahoo Finance; assumed, not filed", f"https://finance.yahoo.com/quote/{a['sym']}.NS/analysis", "outside"])
    peers = [(U[j]["name"], U[j]["pe"], U[j].get("yoy"), U[j].get("roce"), j) for j in G if j in U and U[j].get("pe")]
    if pe and len(peers) >= 3:
        mp = med([p[1] for p in peers])
        pts.append(f"Its {len(peers)} listed competitors trade at {mp:.0f} times profit in the middle. " + (f"It costs {pe / mp:.1f} times as much as they do" if pe > mp * 1.1 else "It costs less than they do" if pe < mp * .9 else "It costs about the same") + (f" and earns {u['roce']:.0f}% on its capital against their {med([p[3] for p in peers if p[3] is not None]):.0f}%." if u.get("roce") is not None and any(p[3] is not None for p in peers) else "."))
        charts.append({"t": "dots", "h": "Price against return on capital: a high price needs a high return behind it", "xl": "Return on capital, %", "yl": "P/E", "rows": [[a["name"], u.get("roce"), pe, 1, i]] + [[n, r, p, 0, j] for n, p, _, r, j in peers if r is not None and p < 200 and -20 < r < 100]}) if u.get("roce") is not None else None
    if line is None:
        return None
    return {"id": "price", "six": "price", "q": "What has to come true for today's price to make sense?", "v": v, "line": line, "points": pts, "charts": charts, "src": x + src(a),
            "how": "The growth the price needs is worked backwards: which yearly growth in free cash flow makes ten years of cash, plus everything after at 5%, worth today's price at 12% a year. It starts from the average free cash flow of the last three years, so a company that has just spent heavily on plants looks more demanding than it is. It speaks against the price when the need is more than 8 points above its own five-year sales growth."}


# ---------- 5. results ----------
def results(con, i, A):
    r = [x for x in C.reactions(con, i) or [] if x.get("d5") is not None][:12]
    if len(r) < 4:
        return None
    up = [x for x in r if x["d5"] > 0]
    line = f"After {len(up)} of its last {len(r)} results, the share beat the Nifty 500 over the next five sessions. The average gap was {sum(x['d5'] for x in r) / len(r):+.1f} points."
    z = r[0]
    pts = [f"The latest, on {z['on']}, came with sales {pct(z['yoy'])} {'above' if z['yoy'] >= 0 else 'below'} a year before. The share {updown(z['d1'], 'beat', 'trailed')} the market by {abs(z['d1']):.1f} points that day and {updown(z['d5'], 'beat', 'trailed')} it by {abs(z['d5']):.1f} over five sessions."] if z.get("yoy") is not None and z.get("d1") is not None else []
    f = [x for x in r if x.get("yoy") is not None]
    if len(f) >= 6:
        m = med([x["yoy"] for x in f])
        hi, lo = [x["d5"] for x in f if x["yoy"] >= m], [x["d5"] for x in f if x["yoy"] < m]
        if len(hi) >= 3 and len(lo) >= 3:
            a, b = sum(hi) / len(hi), sum(lo) / len(lo)
            pts.append(f"When sales growth was in its better half, the next five sessions averaged {a:+.1f} points against the market; in its weaker half, {b:+.1f}. " + ("The market pays it for growth." if a > b + 1.5 else "Growth alone has not moved it, so look at what was said about the next quarter." if abs(a - b) <= 1.5 else "Good growth was often already in the price."))
    big = max(r, key=lambda x: abs(x["d5"]))
    pts.append(f"The largest move was after the results of {big['on']}: {big['d5']:+.1f} points against the market in five sessions.")
    return {"id": "results", "six": "news", "q": "What did the market do with its last results?", "v": 1 if len(up) >= .67 * len(r) else -1 if len(up) <= .33 * len(r) else 0, "line": line, "points": pts,
            "charts": [{"t": "bars", "h": "Share against the Nifty 500 in the five sessions after each result, points", "x": [x["q"] for x in r[::-1]], "s": [{"n": "Five sessions", "v": [x["d5"] for x in r[::-1]]}], "u": "points", "sign": 1}],
            "src": [["Time each result was filed", "NSE announcements", f"https://www.nseindia.com/get-quotes/equity?symbol={A[i]['sym'].replace('&', '%26')}" if i in A else "https://www.nseindia.com", "filed"], ["Prices", "NSE daily price files", "https://www.nseindia.com/all-reports", "filed"]],
            "how": f"Counted from the first close after each result was filed. {len(r)} results is a small number: a run like this can come from luck, so read it as history, not as odds."}


# ---------- 6. calls ----------
def calls(con, i):
    c = SD.company(con, i)
    if not c or not (c["up"] or c["gone"]):
        return None
    pts, quotes = [], []
    for r in c["up"]:
        pts.append(f"{r['topic']} came up {r['now']} times, against {r['was']:g} on average in the {c['before']} calls before.")
        quotes += [{"topic": r["topic"], "when": c["call"], **s} for s in r["say"]]
    for r in c["gone"]:
        pts.append(f"{r['topic']} came up {r['now']} time{'' if r['now'] == 1 else 's'}, against {r['was']:g} before. " + ("Ask why it went quiet." if r["now"] <= 1 else "It has slipped down the agenda."))
        quotes.append({"topic": f"{r['topic']}, last time it was discussed", **r["last"]})
    lead = c["up"][0] if c["up"] else c["gone"][0]
    line = f"On its {c['call']} call the subject that {'grew' if c['up'] else 'faded'} most was {lead['topic'].lower() if lead['topic'] not in ('GST', 'US tariffs') else lead['topic']}: {lead['now']} mentions against {lead['was']:g} on a usual call."
    return {"id": "calls", "six": "ahead", "q": "What is management talking about now that it was not before?", "v": 0, "line": line, "points": pts, "quotes": quotes[:7], "charts": [{"t": "topics", "h": "Mentions a call, oldest to newest", "x": c["months"], "rows": [[r["topic"], r["line"]] for r in c["all"]]}],
            "src": [["The newest call", f"transcript filed with the exchange, {c['call']}", c["url"], "filed"]], "how": f"We counted 27 subjects in every sentence of its last {len(c['months'])} calls. Analysts' questions count too, because what they press on matters. A count shows attention, not good or bad news. Each quote opens the page it is on."}


# ---------- 7. costs and forces ----------
def weeks(con, i):
    d = {}
    for t, c in con.execute("SELECT date, max(adj_close) FROM price_daily WHERE entity = ? AND adj_close > 0 AND date >= '2022-06-01' GROUP BY date ORDER BY date", (i,)):
        d[D.H.week(t)] = c
    return d


def frame(con, s):
    """Weekly moves of the market, the group and each force on the same weeks; kept for every company of a group."""
    def build():
        F = {k: {D.H.week(r[0]): r[1] for r in D.series(con, k)} for k in ("nifty500", "brent", "usdinr", "aluminium", "copper")}
        sg = R.segments(con)
        G = {j: weeks(con, j) for j in accounts(con) if sg.get(j) == s}
        return F, {j: w for j, w in G.items() if len(w) > 100}
    return B.mem(("proofweeks", s, T.now().date().isoformat()), build)


def fit(y, X):
    X1 = np.column_stack([np.ones(len(y)), X])
    b, *_ = np.linalg.lstsq(X1, y, rcond=None)
    e = y - X1 @ b
    inv = np.linalg.pinv(X1.T @ X1)
    V = inv @ (X1.T * (e ** 2)) @ X1 @ inv * len(y) / (len(y) - X1.shape[1])
    return b[1:], np.sqrt(np.diag(V))[1:], 1 - e.var() / y.var()


def betas(con, i):
    s = R.segments(con).get(i)
    F, G = frame(con, s)
    me = G.get(i) or weeks(con, i)
    others = [G[j] for j in G if j != i]
    ks = sorted(set(me) & set(F["nifty500"]) & set(F["brent"]) & set(F["usdinr"]) & set(F["aluminium"]) & set(F["copper"]))[-157:]
    if len(ks) < 100:
        return None
    ch = lambda d: np.array([100 * (d[b] / d[a] - 1) if a in d and b in d else np.nan for a, b in zip(ks, ks[1:])])
    m = ch(F["nifty500"])
    names, cols = ["The market (Nifty 500)"], [m]
    if len(others) >= 3:
        g = np.nanmean(np.array([ch(o) for o in others]), axis=0) - m
        names.append("The rest of its group"); cols.append(g)
    for k, n in (("brent", "Crude oil"), ("usdinr", "The dollar against the rupee"), ("aluminium", "Aluminium"), ("copper", "Copper")):
        names.append(n); cols.append(ch(F[k]))
    y, X = ch(me), np.column_stack(cols)
    ok = ~np.isnan(X).any(axis=1) & ~np.isnan(y)
    y, X = y[ok], X[ok]
    if len(y) < 100:
        return None
    b, se, r2 = fit(y, X)
    h = len(y) // 2
    b1, b2 = fit(y[:h], X[:h])[0], fit(y[h:], X[h:])[0]
    z = 2.64                                                                   # six lines looked at: the band is widened so that all six hold together 95 times in 100
    rows = [{"n": n, "b": round(b[j], 2), "lo": round(b[j] - z * se[j], 2), "hi": round(b[j] + z * se[j], 2), "first": round(b1[j], 2), "last": round(b2[j], 2), "sure": bool(abs(b[j]) > z * se[j] and b1[j] * b2[j] > 0 and b1[j] * b[j] > 0)} for j, n in enumerate(names)]
    return {"n": len(y), "r2": round(100 * r2), "rows": rows}


LINES = {"BU.raw_material_share": ("Materials", "of every ₹100 of sales"), "BU.fuel_cost_share": ("Fuel and power", "of every ₹100 of sales"), "BU.operating_leverage": ("Staff", "of every ₹100 of sales"), "BU.fx_revenue_share": ("Earned in foreign currency", "for every ₹100 of the parent's sales"), "BU.fx_cost_share": ("Spent in foreign currency", "for every ₹100 of the parent's sales")}


def filed(con, i):
    out = {}
    for x, v, u, q, at in con.execute("SELECT exposure_id, estimate, source_url, data_quality, announced_at FROM exposure_estimate WHERE basis = 'bottom_up' AND isin_or_sector = ? AND verification = 'verified'", (i,)):
        if x in LINES and v is not None:
            p = re.search(r"\bp(\d+): ", q or "")
            out[x] = {"n": LINES[x][0], "of": LINES[x][1], "v": round(100 * v, 1), "url": f"{u}#page={p[1]}" if p and u else u, "page": p and int(p[1]), "low": "LOWER BOUND" in (q or "")}
    return out


def forces(con, i, A):
    f, b, a, s = filed(con, i), betas(con, i), A.get(i), R.segments(con).get(i)
    if not f and not b:
        return None
    pts, charts, tab, x = [], [], None, []
    line, v = None, 0
    ys = [k for k in a["y"] if a["y"][k].get("opm") is not None] if a else []
    m = a["y"][ys[-1]]["opm"] if ys and not a["lender"] else None
    if f:
        tab = {"h": ["Filed in the annual report", "₹", "Page"], "r": [[r["n"], f"{r['v']:.1f} {r['of']}", [f"page {r['page']}" if r["page"] else "open", r["url"]]] for r in f.values()]}
        mat = f.get("BU.raw_material_share") or f.get("BU.fuel_cost_share")
        if mat and m and m > 1:
            hit = .05 * mat["v"]
            line = f"{mat['n']} took {'at least ' if mat['low'] else ''}₹{mat['v']:.0f} of every ₹100 of sales last year. If they cost 5% more and the company could not raise prices, ₹{hit:.1f} of its ₹{m:.0f} of operating profit would go."
            pts.append(f"That would cut operating profit by {100 * hit / m:.0f}%. A 5% fall in the same costs, with prices held, would add as much.")
        e, c = f.get("BU.fx_revenue_share"), f.get("BU.fx_cost_share")
        if e and c:
            net = e["v"] - c["v"]
            pts.append(f"In foreign currency the parent earned ₹{e['v']:.0f} and spent ₹{c['v']:.0f} for every ₹100 of its sales. " + (f"A 5% weaker rupee would add about ₹{.05 * net:.1f} for every ₹100 of sales, before any cover it has taken." if net > 2 else f"A 5% weaker rupee would cost about ₹{-.05 * net:.1f} for every ₹100 of sales, before any cover it has taken." if net < -2 else "The two nearly cancel, so the rupee matters little."))
        x += [[r["n"], f"annual report to March 2026{', page %d' % r['page'] if r['page'] else ''}", r["url"], "filed"] for r in f.values()]
    if b:
        mk = b["rows"][0]
        t = f"When the Nifty 500 moved 1% in a week, the share moved {mk['b']:.1f}% the same way on average (between {mk['lo']:.1f} and {mk['hi']:.1f})."
        if line is None:
            line = t
        else:
            pts.append(t)
        r = [q for q in b["rows"][1:] if q["sure"]]
        for q in r:
            pts.append(f"{q['n']}: a 1% rise went with a {abs(q['b']):.1f}% {'rise' if q['b'] > 0 else 'fall'} in the share, after taking out the market. It held in both halves of the three years.")
        no = [q["n"] for q in b["rows"][1:] if not q["sure"]]
        if no:
            pts.append(f"No steady link was found with {', '.join('the dollar' if n.startswith('The dollar') else n[:1].lower() + n[1:] for n in no)}. A story that rests on one of these needs filed figures behind it, not the price chart.")
        pts.append(f"The market, its group and these prices explain {b['r2']}% of its weekly moves. The other {100 - b['r2']}% is the company's own news.")
        charts.append({"t": "range", "h": f"How far the share moved for a 1% rise in each, {b['n']} weeks", "rows": [[q["n"], q["lo"], q["b"], q["hi"], int(q["sure"])] for q in b["rows"]], "u": "%"})
        x.append(["Weekly prices", "NSE for the share and index; Yahoo Finance for oil, metals and the dollar", "https://finance.yahoo.com/commodities/", "outside"])
    o = [OUTLOOK[k] for k in FEEDS.get(s, [])]
    if o:
        g = [(n, 100 * (z / y - 1)) for n, _, _, y, z, _ in o]
        pts.append("The World Bank expects, for 2027 against 2026: " + ", ".join(f"{n.lower()} {c:+.0f}%" for n, c in g) + ". These are forecasts, made in October 2026.")
        charts.append({"t": "outlook", "h": "World Bank price forecasts, October 2026 (2026 onwards are assumed)", "x": ["2025", "2026", "2027", "2028"], "rows": [[n, un, *v4] for n, un, *v4 in o]})
        x.append(["Commodity forecasts", "World Bank Commodity Markets Outlook, October 2026", CMO, "outside"])
    return {"id": "forces", "six": "ahead", "q": "Which prices and markets decide its profit?", "v": v, "line": line, "points": pts, "charts": charts, "table": tab, "src": x,
            "how": "The filed shares are read from the annual report and each opens its page. The arithmetic assumes nothing is passed on to customers, which is the worst case. The market links are one regression of weekly moves on six things at once; the bands are widened because six were tried together. A link in prices is not proof of a cause."}


# ---------- 8. what brokers assume ----------
def outlook(con, i, A, ah):
    if not ah or not ah.get("rows"):
        return None
    must, br = ah.get("must") or [], ah.get("brokers") or []
    z = next((r for r in reversed(ah["rows"]) if r.get("eps")), None) or next((r for r in reversed(ah["rows"]) if r.get("sales")), None)      # the furthest year brokers put a figure on
    if not z:
        return None
    m = next((x for x in must if x["name"] == "Profit a share"), None)
    line = f"Brokers assume profit of ₹{z['eps']:,.0f} a share in {z['name']}" + (f", {m['why']} from the last filed year." if m else ".") if z.get("eps") else f"Brokers assume sales of {inr(z['sales'])} crore in {z['name']}."
    pts = [f"{x['name']}: {x['now']} now, {x['then']} assumed{' (' + x['why'] + ')' if x['why'] else ''}." for x in must]
    if z.get("low") and z.get("high") and z.get("eps"):
        pts.append(f"The lowest forecast is ₹{z['low']:,.0f} and the highest ₹{z['high']:,.0f}. " + ("They disagree widely, so the average means little." if (z["high"] - z["low"]) / z["eps"] > .5 else "They broadly agree, so a miss would surprise the market."))
    if ah.get("note"):
        pts.append(ah["note"])
    P0 = (ah.get("own") or {}).get("price") or (C.universe(con).get(i) or {}).get("price")
    rows = [[b.get("broker") or b.get("name"), b.get("target"), b.get("on") or b.get("at"), b.get("url")] for b in br if b.get("target")][:8]
    tab = {"h": ["Broker (estimate, assumed)", "Value a share, ₹", "Against today", "Date"], "r": [[[n, u], f"{t:,.0f}", f"{100 * (t / P0 - 1):+.0f}%" if P0 else "", d] for n, t, d, u in rows]} if rows else None
    return {"id": "outlook", "six": "ahead", "q": "What are brokers assuming about the next two years?", "v": 0, "line": line, "points": pts, "table": tab, "charts": [],
            "src": [["Average forecasts", "Yahoo Finance; assumed, not filed", f"https://finance.yahoo.com/quote/{A[i]['sym'] if i in A else ''}.NS/analysis", "outside"]], "how": "Forecasts are other people's assumptions. We list them so you can see what has to come true, and we never count them as evidence for or against."}


# ---------- 9. chart ----------
def chart(con, i):
    r = [x for x in ohlc.read(con, i, "2024-01-01") if x[4]][-250:]
    if len(r) < 120:
        return None
    c, lo, hi = r[-1][4], min(x[3] or x[4] for x in r), max(x[2] or x[4] for x in r)
    n, W = 24, (hi - lo) / 24 or 1
    bins, tot, val = [0.0] * n, 0.0, 0.0
    for _, o, h, l, k, v in r:
        t = (h + l + k) / 3 if h else k
        bins[min(n - 1, int((t - lo) / W))] += v or 0
        tot += v or 0; val += (v or 0) * t
    if not tot:
        return None
    avg = val / tot
    under = 100 * sum((v or 0) for _, o, h, l, k, v in r if ((h + l + k) / 3 if h else k) <= c) / tot
    top = max(range(n), key=lambda j: bins[j])
    a, z = lo + top * W, lo + (top + 1) * W
    line = f"Over the last year {'almost none' if under < 1 else 'almost all' if under > 99 else f'{under:.0f} of every 100'} {'of the shares traded' if under < 1 or under > 99 else 'shares traded'} changed hands at or below today's price of {inr(c)}. The average price paid was {inr(avg)}, so the usual recent buyer is {'up' if c >= avg else 'down'} {pct(100 * (c / avg - 1))}."
    pts = [f"The busiest price was between {inr(a)} and {inr(z)}, where {100 * bins[top] / tot:.0f}% of the year's shares traded. " + ("That lies above today's price: many owners there are waiting to get their money back, and may sell into a rise." if a > c else "That lies below today's price: those owners are in profit and have often defended their price." if z < c else "Today's price is inside it, so most of the argument about value is happening right here.")]
    cl = [x[4] for x in r]
    m200 = sum(cl[-200:]) / len(cl[-200:])
    pts.append(f"It is {pct(100 * (c / m200 - 1))} {'above' if c >= m200 else 'below'} its average price of the last 200 sessions, and {pct(100 * (c / hi - 1))} below its high of the year.")
    dv = [x[4] * (x[5] or 0) / 1e7 for x in r]
    f5, u60 = sum(dv[-5:]) / 5, med(dv[-65:-5])
    pts.append(f"{inr(f5)} crore changed hands a day over the last five sessions, against {inr(u60)} crore on a usual day in the three months before.")
    return {"id": "chart", "six": "chart", "q": "Who is sitting on a gain or a loss at this price?", "v": 1 if under >= 70 and c > m200 else -1 if under <= 35 and c < m200 else 0, "line": line, "points": pts,
            "charts": [{"t": "profile", "h": "The year's prices, and how many shares traded at each", "d": [x[0] for x in r], "c": [round(x, 2) for x in cl], "bins": [[round(lo + j * W, 1), round(100 * b / tot, 2)] for j, b in enumerate(bins)], "w": round(W, 2), "avg": round(avg, 1)}],
            "src": [["Every session's open, high, low, close and volume", "NSE daily price files", "https://www.nseindia.com/all-reports", "filed"]],
            "how": "Each session's volume is placed at the middle of its high, low and close. Shares bought and sold within a day are counted too, so this is where trading happened, not a list of owners. It describes; it has not been tested as a signal."}


# ---------- 10. rivals ----------
def owners(con, i, key):
    if key not in B.base(con)["schemes"]:
        return None
    v = R.versus(con, key)
    n = next((j for j, r in enumerate(v["rows"]) if r[3] == i), None)
    if n is None:
        return None
    px = {}
    for d, c in con.execute("SELECT date, max(close) FROM price_daily WHERE entity = ? AND close > 0 AND date >= '2025-03-01' GROUP BY date", (i,)):
        px.setdefault(d[:7], []).append(c)
    last = max(px) if px else None
    now = px[last][-1] if px else None
    rows, last = [], v["months"][-1]
    for f in v["funds"]:
        mv, k = v["mv"].get(f["key"]) or {}, f["key"]
        if not f["months"]:
            continue
        w = (v["w"][k].get(f["months"][-1]) or {}).get(n)
        got, cr, sold, when = 0.0, 0.0, 0.0, []
        for p in f["months"][-12:]:
            x = (mv.get(p) or {}).get("m", {}).get(n)
            if not x:
                continue
            if x[2] > 0:
                cr += x[2]
                got += x[2] / (sum(px[p]) / len(px[p])) if p in px else 0
                when.append(p)
            else:
                sold -= x[2]
        q = B.pos_of(con, k, f["months"][-1]).get(i, (0, 0, 0))[2]
        paid = cr / got if got else None
        rows.append({"name": f["name"], "me": f["me"], "who": ", ".join(x["name"] for x in f["who"][:2]), "sh": round(q), "w": rnd(w, 2) or 0, "buy": round(cr, 1), "sell": round(sold, 1), "paid": rnd(paid, 0), "gain": rnd(100 * (now / paid - 1)) if paid and now else None, "as": T.month(f["months"][-1]), "files": len(f["months"][-12:])})
    him, oth = next((r for r in rows if r["me"]), None), [r for r in rows if not r["me"]]
    bw = (v["b"].get(last) or {}).get(n) or 0
    if not oth:
        return None
    buy, sell = [r for r in oth if r["buy"] > r["sell"]], [r for r in oth if r["sell"] > r["buy"]]
    line = f"Over the last year {len(buy)} of the {len(oth)} rival funds in your category added to it on balance and {len(sell)} cut it. Your fund holds {him['w']:.1f}% against {bw:.1f}% in the benchmark." if him else ""
    pts = []
    top = max(oth, key=lambda r: r["w"])
    if top["w"]:
        pts.append(f"The largest rival position is {top['name']} at {top['w']:.1f}% of its fund ({ind(top['sh'])} shares, {top['who'] or 'manager not listed'}).")
    for r in sorted((r for r in oth if r["paid"] and r["buy"] >= 1), key=lambda r: -r["buy"])[:3]:
        pts.append(f"{r['name']} bought about {inr(r['buy'])} crore at around {inr(r['paid'])} a share, and is {'up' if r['gain'] >= 0 else 'down'} {pct(r['gain'])} on it.")
    for r in sorted((r for r in oth if r["sell"] >= 1), key=lambda r: -r["sell"])[:2]:
        pts.append(f"{r['name']} sold about {inr(r['sell'])} crore.")
    return {"id": "owners", "six": "managers", "q": "What did the funds you compete with do, and at what price?", "v": 1 if len(buy) >= len(sell) + 2 else -1 if len(sell) >= len(buy) + 2 else 0, "line": line, "points": pts, "charts": [],
            "table": {"h": ["Fund", "Shares held", "% of fund", "Bought, ₹ cr", "Sold, ₹ cr", "Price paid, about", "Gain on it"], "r": [[r["name"] + (" (you)" if r["me"] else ""), ind(r['sh']) if r["sh"] else "none", f"{r['w']:.2f}", f"{r['buy']:,.1f}" if r["buy"] else "", f"{r['sell']:,.1f}" if r["sell"] else "", inr(r["paid"]) if r["paid"] else "", f"{r['gain']:+.0f}%" if r["gain"] is not None else ""] for r in sorted(rows, key=lambda r: (not r["me"], -r["w"]))]},
            "src": [["Every holding and share count", "each fund house's own monthly portfolio file, up to the last twelve we have", "#/sources", "filed"]],
            "how": "Fund houses publish their shares once a month, not their trades. The price paid is estimated: the average close of each month in which the share count went up. Shares bought before the first file we hold have no known cost. Fund houses do not say why they traded."}


# ---------- 11. how much ----------
def costs():
    def build():
        return json.loads(COST.read_text(encoding="utf-8")) if COST.exists() else None
    return B.mem(("impactcost", COST.stat().st_mtime_ns if COST.exists() else 0), build)


def size(con, i):
    """The numbers behind the ceiling. The page works out other amounts from the same three figures."""
    r = [x for x in ohlc.read(con, i, "2025-06-01") if x[4]]
    j = costs()
    if len(r) < 61 or not j:
        return None
    ms = sorted(j["months"])
    row = next(([m, j["months"][m][i]] for m in reversed(ms) if i in j["months"][m]), None)
    if not row:
        return None
    c, dv = [x[4] for x in r], [x[4] * (x[5] or 0) / 1e7 for x in r]
    V = med(dv[-60:])
    sd = 100 * st.pstdev([c[k] / c[k - 1] - 1 for k in range(len(c) - 60, len(c))])
    if not V or not sd:
        return None
    c0 = row[1][3]
    most = lambda b: 0 if b <= c0 else V * ((b - c0) / (IMPACT * sd)) ** 2
    rows = [{"cost": b, "cr": round(most(b), 2), "sh": int(most(b) * 1e7 / c[-1]), "days": round(max(1, most(b) / (.1 * V)))} for b in (.1, .25, .5, 1.0)]
    return {"price": round(c[-1], 2), "on": T.day(r[-1][0]), "c0": c0, "month": T.month(row[0]), "group": row[1][2], "adv": round(V, 1), "sd": round(sd, 2), "y": IMPACT, "fees": FEES, "rows": rows, "past": [[T.month(m), j["months"][m][i][3]] for m in ms if i in j["months"][m]], "url": j["url"].format("DEC2026" if row[0] == "2026-12" else _tag(row[0])), "law": LAW, "root": ROOTLAW}


def _tag(m):
    return f"{[k for k, v in MON.items() if v == int(m[5:])][0].upper()}{m[:4]}"


def amount(con, i, key, own):
    z = size(con, i)
    if not z:
        return None
    b = next(r for r in z["rows"] if r["cost"] == .5)
    line = f"The most you can buy before the trade itself costs more than half a per cent is about {inr(b['cr'], 1 if b['cr'] < 100 else 0)} crore, or {ind(b['sh'])} shares. At a tenth of a usual day's trading that takes {b['days']} session{'' if b['days'] == 1 else 's'}."
    pts = [f"NSE measured the cost of a ₹1 lakh order at {z['c0']:.2f}% of the price ({z['month']} file). It takes four looks a day at the order book for six months and measures from the middle of the best bid and offer, so it is a true reading of the spread.",
           f"Bigger orders push the price. {inr(z['adv'], 1 if z['adv'] < 100 else 0)} crore changes hands on a usual day and the price moves {z['sd']:.1f}% a day; those two set how fast the cost climbs."]
    p = z["past"]
    if len(p) >= 6 and p[0][1] and abs(p[-1][1] / p[0][1] - 1) >= .25 and abs(p[-1][1] - p[0][1]) >= .02:
        pts.append(f"The measured cost was {p[0][1]:.2f}% in {p[0][0]}, so it has become {'dearer' if p[-1][1] > p[0][1] else 'cheaper'} to trade.")
    if own:
        d = own / (.1 * z["adv"])
        pts.append(f"Your fund's own holding is worth {inr(own)} crore. Selling all of it at a tenth of the usual trading would take {max(1, round(d))} sessions and cost about {z['c0'] + IMPACT * z['sd'] * math.sqrt(own / z['adv']):.1f}% of its value.")
    return {"id": "size", "six": "size", "q": "How much can you trade before the trade costs too much?", "v": 0, "line": line, "points": pts, "charts": [], "size": z, "own": own,
            "table": {"h": ["If you accept a cost of", "The most is", "Shares", "Sessions, at a tenth of the volume"], "r": [[f"{r['cost']:g}% one way", f"{inr(r['cr'], 1 if r['cr'] < 100 else 0)} crore", ind(r['sh']), f"{r['days']:,}"] for r in z["rows"]]},
            "src": [["Measured trading cost", f"NSE Clearing, Security Category Impact Cost file, {z['month']}", z["url"], "filed"], ["How it is measured", "SEBI, risk management for the cash market, page 7, paragraph 1.1.6", LAW, "filed"], ["Cost of large orders", "Toth and others (2011), the square-root law of price impact", ROOTLAW, "outside"], ["Volume and daily moves", "NSE daily price files, last 60 sessions", "https://www.nseindia.com/all-reports", "filed"]],
            "how": f"One-way cost = NSE's measured cost + daily move x square root of (order / usual day's trading). The square-root rule comes from studies of real orders; its constant is set to one, on the careful side. Brokerage, tax and stamp duty add about {FEES}% for buying and selling. This is a ceiling set by the market, not advice on how much to hold; your own limits come on top."}


# ---------- the page ----------
SIX = (("business", "Business"), ("price", "Price"), ("news", "News"), ("ahead", "What comes next"), ("chart", "Chart"), ("managers", "Other fund managers"), ("size", "How much"))


def page(con, key, i):
    B.fresh(con)
    fund = key if key in B.base(con)["schemes"] else None

    def build():
        A = accounts(con)
        u = C.universe(con).get(i) or {}
        f = B.facts(con).get(i) or {}
        sym = (A.get(i) or {}).get("sym") or f.get("symbol")
        if not sym and not f:
            return {"found": False}
        A = A if i in A else {**A, i: {"y": {}, "q": {}, "odd": set(), "lender": True, "name": N.person(i, con) or f.get("name"), "sym": sym, "url": None, "basis": "", "read": "2026-12-25"}}
        try:
            qf = S.QU / f"{sym}.json"
            fl = S.filed(sym, qf.stat().st_mtime_ns if qf.exists() else 0)
            ah = S.ahead(con, i, sym, fl)
        except Exception as e:                                                 # no forecast is an answer; a broken one must not hide the rest
            print("proof: forecasts", sym, repr(e)); ah = None
        own = None
        if fund:
            s = B.base(con)["schemes"][fund]
            own = B.pos_of(con, fund, s["last"]).get(i, (0, 0, 0))[1] or None
        parts = []
        for go in (lambda: growth(con, i, A), lambda: margin(con, i, A), lambda: cash(con, i, A), lambda: price(con, i, A, ah), lambda: results(con, i, A), lambda: calls(con, i), lambda: forces(con, i, A), lambda: outlook(con, i, A, ah), lambda: chart(con, i), lambda: owners(con, i, key), lambda: amount(con, i, key, own)):
            x = go()
            if x:
                parts.append(x)
        return {"found": bool(parts), "isin": i, "symbol": sym, "name": A[i]["name"], "seg": R.segments(con).get(i), "price": u.get("price") or next((p["size"]["price"] for p in parts if p["id"] == "size"), None), "parts": parts, "for": sum(p["v"] > 0 for p in parts), "against": sum(p["v"] < 0 for p in parts), "heads": SIX, "month": T.month(B.base(con)["schemes"][fund]["last"]) if fund else None}
    return B.mem(("proof", OWN, SD.VERSION, key, i, T.now().date().isoformat()), build)


def _selftest(con=None):
    assert key_of("Mar 2026") == ("2026-03", False) and key_of("Dec 2023 15m") == ("2023-12", True) and key_of("TTM") == (None, False)
    assert abs(cagr(100, 121, 2) - 10) < 1e-9 and cagr(-1, 5, 1) is None
    assert figure("1,050") == 1050 and figure("+17%") == 17 and figure("-3.5%") == -3.5 and figure("") is None
    t = tiers({"lender": False, "odd": set(), "y": {f"{y}-03": {"cfo": c, "op": 100, "roce": 25, "fcf": 1} for y, c in zip(range(2022, 2027), (50, 60, -10, 80, 90))}})
    assert t["pos"] == 4 and t["c"] == 2 and t["r"] == 1 and abs(t["conv"] - 54) < 1e-9
    rng = np.random.default_rng(1)
    X = rng.normal(size=(300, 2)); y = 1.5 * X[:, 0] + rng.normal(size=300) * .1
    b, se, r2 = fit(y, X)
    assert abs(b[0] - 1.5) < .03 and abs(b[1]) < .03 and r2 > .98
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    assert outlook(c, "x", {}, {"rows": [{"name": "This year", "eps": None, "sales": None}]}) is None and "sales of ₹1,200 crore in Next year" in outlook(c, "x", {}, {"rows": [{"name": "Next year", "eps": None, "sales": 1200.0}, {"name": "After", "eps": None, "sales": None}]})["line"]
    assert not agree({"now": {"margin": 7.7}, "was": {"margin": .1}}, 10, 11) and agree({"now": {"margin": 10.6}, "was": {"margin": 11.4}}, 10, 11)
    import reading
    for i, a in accounts(c).items():                                           # one page, two parts: the six answers and the proofs must give the same growth
        q, ks = ({}, []) if a["lender"] else (reading.quarter(c, i), [k for k in a["q"] if a["q"][k].get("sales")])
        if ks and q.get("sales") is not None and (a["q"].get(back(ks[-1])) or {}).get("sales"):
            assert abs(100 * (a["q"][ks[-1]]["sales"] / a["q"][back(ks[-1])]["sales"] - 1) - q["sales"]) < 1, a["sym"]
    z = size(c, "INE101A01026")
    for r in z["rows"]:                                                        # the ceiling and the cost formula agree
        if r["cr"]:
            assert abs(z["c0"] + z["y"] * z["sd"] * math.sqrt(r["cr"] / z["adv"]) - r["cost"]) < .01, r


if __name__ == "__main__":
    import time
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    print("saved figures", B.load(c))
    _selftest(c)
    print("proof self-test passed")
    for s in sys.argv[1:]:
        i = next((i for i, a in accounts(c).items() if a["sym"] == s), s)
        t = time.time()
        p = page(c, RD.HOME, i)
        print("=====", s, round(time.time() - t, 1), "s", len(json.dumps(p)), "bytes", "for", p.get("for"), "against", p.get("against"))
        for x in p.get("parts", []):
            print(f"[{x['v']:+d}] {x['q']}\n   {x['line']}")
            for y in x["points"]:
                print("   -", y)
