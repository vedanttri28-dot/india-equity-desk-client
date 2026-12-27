"""One company in depth, the way a terminal shows it: its numbers, its rivals on price, who owns it, and how it behaves around results.

numbers   yearly and quarterly statements (Screener's restated tables as last read, so never for past dates), growth and margins in plain words
peers     the same industry side by side, with this company's place in each column
owners    promoters, foreign and Indian institutions quarter by quarter, disclosed large trades, bulk deals, and every fund against its own benchmark
results   what the share did after each results filing against its rivals, what analysts expect and how that has changed, the next date
Descriptive only. Nothing here is a test, and no test, screen or call reads it.
"""
import json
import re
import statistics as st
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import explore as E                                                            # noqa: E402
import ohlc                                                                    # noqa: E402
import pm                                                                      # noqa: E402
import today as T                                                              # noqa: E402

EST = E.ROOT / "data/raw/estimates"
SKIP = B.SKIP + ("holder", "client", "url", "text", "sub", "fund")
r1, r2 = pm.r1, pm.r2
YEARS = [("Sales", "Sales"), ("Operating Profit", "Operating profit"), ("OPM %", "Operating margin"), ("Net Profit", "Net profit"), ("EPS in Rs", "Earnings a share"), ("Dividend Payout %", "Paid out as dividends")]
CASH = [("cash-flow", "Cash from Operating Activity", "Cash from operations"), ("cash-flow", "Free Cash Flow", "Free cash flow"), ("balance-sheet", "Borrowings", "Borrowings"), ("ratios", "ROCE %", "Return on capital"), ("ratios", "Working Capital Days", "Working capital, days"), ("ratios", "Debtor Days", "Days to collect"), ("ratios", "Inventory Days", "Days of stock")]
PCT = {"OPM %", "ROCE %", "Dividend Payout %"}


ARM = {"M&M": "a lender, Mahindra Finance", "LT": "a lender, L&T Finance", "TVSMOTOR": "a lender, TVS Credit", "BAJAJ-AUTO": "a lender, Bajaj Auto Credit", "ASHOKLEY": "a lender, Hinduja Leyland Finance", "GRASIM": "a lender, Aditya Birla Capital"}      # groups that consolidate a lending company


def span_of(label):
    """'Mar 2016 (S) 15m' -> (2016-03, 15, True): when the column ends, how many months it covers, and whether it is the company alone.
    The store dates only plain labels, so an undated 15-month year used to sort last and was read as the newest one (EICHERMOT, 2026-12-24)."""
    m = re.match(r"([A-Z][a-z]{2}) (\d{4})", label or "")
    if not m:
        return ("9999-99", 12, False)
    n = re.search(r"(\d+)m\b", label)
    return (f"{m[2]}-{'JanFebMarAprMayJunJulAugSepOctNovDec'.index(m[1]) // 3 + 1:02d}", int(n[1]) if n else 12, "(S)" in label)


def heading(label):
    """The same label for a reader."""
    if label == "TTM":
        return "Last 12 months"
    _, n, alone = span_of(label)
    return " ".join(label.split()[:2]) + (f", {n} months" if n != 12 else "") + (", company alone" if alone else "")


def back(cols, k):
    """The column exactly k years before the newest one, or None. Both must cover 12 months and the same accounts, or a growth rate means nothing."""
    if not cols:
        return None
    e, n, alone = span_of(cols[-1])
    want = (f"{int(e[:4]) - k}{e[4:]}", 12, alone)
    return next((c for c in cols if span_of(c) == want), None) if n == 12 else None


def pages(con, isin):
    """statement -> line -> {period label: value}, newest snapshot of this name; plus the labels in order."""
    d = T.one(con, "SELECT max(snapshot_date) FROM vendor_fundamentals_snapshot WHERE isin = ?", isin)
    out, order, basis = defaultdict(lambda: defaultdict(dict)), defaultdict(dict), None
    for s, l, p, e, v, b in con.execute("SELECT statement, line_item, period_label, period_end, value, basis FROM vendor_fundamentals_snapshot WHERE isin = ? AND snapshot_date = ?", (isin, d)):
        out[s][l][p] = v
        order[s][p] = span_of(p)
        basis = b
    return out, {s: sorted(o, key=lambda p: o[p]) for s, o in order.items()}, d, basis


def year_before(label):
    """'Sep 2026' -> 'Sep 2025'. Counting back five quarters is wrong when a quarter is missing: on 25 Dec 2026 Ather's sales read as up 127% for a true 63%."""
    return f"{label[:4]}{int(label[4:8]) - 1}"


def grow(a, b, n=1):
    return None if a is None or b is None or a <= 0 or b <= 0 else 100 * ((b / a) ** (1 / n) - 1)


def numbers(con, isin):
    B.fresh(con)
    f = B.facts(con).get(isin)
    P, O, on, basis = pages(con, isin)
    if not f or not P:
        return {"found": False, "error": "No statements on file for this company."}
    yr, q = [p for p in O["profit-loss"] if p != "TTM"], O["quarters"][-9:]
    ttm = "TTM" in O["profit-loss"]
    cols = yr[-10:] + (["TTM"] if ttm else [])
    pl, qt = P["profit-loss"], P["quarters"]
    lender = "Financing Profit" in pl or "Revenue" in pl
    names = [("Revenue", "Revenue"), ("Financing Profit", "Profit before provisions"), ("Financing Margin %", "Margin"), *YEARS[3:]] if lender else YEARS
    line = lambda src, k, nm, cs, unit="": {"name": nm, "unit": "%" if "%" in k else unit, "v": [src[k].get(c) for c in cs]} if k in src else None
    years = [x for x in (line(pl, k, n, cols) for k, n in names) if x]
    for s, k, n in CASH:
        if k in P[s] and not (lender and k in ("Free Cash Flow", "Working Capital Days", "Debtor Days", "Inventory Days")):
            years.append({"name": n, "unit": "%" if "%" in k else "", "v": [P[s][k].get(c) if c != "TTM" else None for c in cols]})
    quarters = [x for x in (line(qt, k, n, q) for k, n in names if k != "Dividend Payout %") if x]
    # a split or bonus after the vendor's page was read: put earnings a share on today's share count, as the price is
    ex = [d for d, x in con.execute("SELECT event_date, description FROM catalyst_calendar WHERE isin = ? AND kind LIKE 'ex_date:%' AND event_date > ? AND event_date <= (SELECT max(date) FROM price_daily WHERE entity = ?)", (isin, on, isin)) if re.search(r"split|sub-?division|bonus", x or "", re.I)]
    v, eps = con.execute("SELECT price, pe FROM valuation_snapshot WHERE isin = ?", (isin,)).fetchone() if ex else None, pl.get("EPS in Rs", {}).get("TTM")
    if v and v[0] and v[1] and eps and eps > 0:
        for x in years + quarters:
            if x["name"] == "Earnings a share":
                x["v"] = [None if e is None else round(e * v[0] / v[1] / eps, 1) for e in x["v"]]
                x["name"] = "Earnings a share, split adjusted"
    top = "Revenue" if lender else "Sales"
    S, N = pl.get(top, {}), pl.get("Net Profit", {})
    qs, qn = qt.get(top, {}), qt.get("Net Profit", {})
    yoy = lambda src, c: grow(src.get(back(q[:q.index(c) + 1], 1)), src.get(c)) if c in q and back(q[:q.index(c) + 1], 1) else None
    say = []
    span = next((k for k in (5, 4, 3, 2) if back(yr, k)), 0)
    old = back(yr, span) if span else None
    g5, p5 = (grow(S.get(old), S.get(yr[-1]), span), grow(N.get(old), N.get(yr[-1]), span)) if old else (None, None)
    if g5 is not None:
        say.append(f"Sales {'grew' if g5 >= 0 else 'fell'} {abs(g5):.0f}% a year over the last {span} years" + (f" and net profit {'grew' if p5 >= 0 else 'fell'} {abs(p5):.0f}% a year" if p5 is not None else "") + "." + (f" Profit has grown faster than sales, so it now keeps more of each rupee." if p5 is not None and p5 > g5 + 4 else " Profit has grown slower than sales, so it keeps less of each rupee." if p5 is not None and p5 < g5 - 4 else ""))
    c = q[-1] if q else None
    if c:
        a, b = yoy(qs, c), yoy(qn, c)
        if a is not None:
            say.append(f"In the quarter to {c}, sales were {abs(a):.0f}% {'above' if a >= 0 else 'below'} a year before" + (f" and net profit {abs(b):.0f}% {'above' if b >= 0 else 'below'}." if b is not None else "."))
        m = qt.get("OPM %" if not lender else "Financing Margin %", {})
        y0 = back(q, 1)
        if y0 and m.get(c) is not None and m.get(y0) is not None and abs(m[c] - m[y0]) >= 1:
            say.append(f"The margin went from {m[y0]:.0f}% to {m[c]:.0f}% over the year.")
    cf, ops = P["cash-flow"].get("Cash from Operating Activity", {}), pl.get("Operating Profit", {})
    cy = [y for y in yr[-3:] if cf.get(y) is not None and ops.get(y)]
    if not lender and len(cy) == 3 and back(yr, 2) == cy[0]:
        r = sum(cf[y] for y in cy) / sum(ops[y] for y in cy)
        say.append(f"Over three years, ₹{100 * r:.0f} of every ₹100 of operating profit arrived as cash." + (" That is low: ask where the rest went." if r < .6 else "" if r < .95 else " That is healthy."))
    bo = P["balance-sheet"].get("Borrowings", {})
    y3 = back(yr, 3)
    if not lender and y3 and bo.get(yr[-1]) is not None and bo.get(y3):
        x = 100 * (bo[yr[-1]] / bo[y3] - 1)
        if abs(x) >= 20:
            say.append(f"Borrowings {'rose' if x > 0 else 'fell'} {abs(x):.0f}% in three years, to ₹{bo[yr[-1]]:,.0f} crore.")
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "say": say, "years": {"cols": [heading(c) for c in cols], "rows": years}, "quarters": {"cols": [heading(c) for c in q], "rows": quarters},
           "growth": [{"name": heading(p), "sales": r1(yoy(qs, p)), "profit": r1(yoy(qn, p))} for p in q if q.index(p) >= 4],
           "chart": [{"name": heading(p), "sales": S.get(p), "profit": N.get(p)} for p in yr[-10:]], "unit": "₹ crore unless marked", "on": T.day(on), "basis": "group accounts" if basis == "consolidated" else "the company alone",
           "notes": [f"From Screener's tables as read on {T.day(on)}, {'group accounts' if basis == 'consolidated' else 'the company alone'}. Past years are restated, so they are not what was known at the time.", "Growth from a loss or a zero base is left blank, and so is growth between years of different length or different accounts."]
           + (["Growth over five years starts from the year to March 2021, which Covid held down for many companies, so the pace can look better than usual."] if yr and back(yr, 5) and "2021" in str(back(yr, 5)) else [])
           + ([f"The group accounts include {ARM[f['symbol']]}, whose borrowing is its raw material. Debt here says little about the main business."] if basis == "consolidated" and f["symbol"] in ARM else [])}
    T.assert_plain(out, skip=SKIP)
    return out


COLS = [("pe", "P/E", 0, "Price for ₹1 of yearly profit. Lower is cheaper."), ("pb", "P/B", 0, "Price for ₹1 of net worth. Lower is cheaper."), ("ev", "EV/EBITDA", 0, "Whole business against yearly operating profit. Lower is cheaper."), ("roce", "Return on capital", 1, "Higher is better."), ("g5", "Sales, 5 years", 1, "Growth a year. Higher is better."),
        ("yoy", "Sales, last quarter", 1, "Against the same quarter a year before."), ("m6", "6 months", 1, "Price move over six months."), ("y1", "1 year", 1, "Price move over a year."), ("debt", "Debt / profit", 0, "Borrowings against yearly operating profit. Lower is safer.")]


def universe(con):
    """One row a share for the Nifty 500 and the hotel names: price, size, value, growth, trend, ownership. Feeds the peers table and the screener."""
    B.fresh(con)

    def build():
        import markets as M
        f, fl = B.facts(con), B.flows(con)
        heat = {r["isin"]: r for r in M.heat(con)["rows"]}
        px = pm.daily(con)
        ind = dict(con.execute("SELECT isin, basic_industry FROM company_classification"))
        val = {r["isin"]: r for r in T.rows(con, "SELECT * FROM valuation_snapshot")}
        ple = dict(con.execute("SELECT isin, pct_promoter_shares_pledged FROM pledge_snapshot GROUP BY isin HAVING announced_at = max(announced_at)"))
        q = defaultdict(lambda: defaultdict(dict))
        for i, b, li, pe, v in con.execute("SELECT isin, basis, line_item, period_end, value FROM company_financials WHERE line_item IN ('revenue', 'interest_earned') AND period_type = 'Q' AND superseded_by IS NULL"):
            q[i][b, li][pe] = v
        vq, new = defaultdict(dict), {}                  # Screener's quarter table, for names whose own filing we could not read or that filed later
        for i, e, v in con.execute("SELECT v.isin, v.period_end, v.value FROM vendor_fundamentals_snapshot v JOIN (SELECT isin i, max(snapshot_date) d FROM vendor_fundamentals_snapshot GROUP BY isin) m ON m.i = v.isin AND m.d = v.snapshot_date WHERE v.statement = 'quarters' AND v.line_item IN ('Sales', 'Revenue') AND v.period_end IS NOT NULL AND v.value > 0"):
            vq[i][e[:7]] = v
        for i, s in vq.items():
            p = max(s)
            y = s.get(f"{int(p[:4]) - 1}{p[4:]}")
            if y:
                new[i] = (100 * (s[p] / y - 1), p)
        def yoy(i):
            for b in ("consolidated", "standalone"):
                for li in ("revenue", "interest_earned"):
                    s = q.get(i, {}).get((b, li))
                    if s:
                        p = max(s)
                        y = s.get(f"{int(p[:4]) - 1}{p[4:]}")
                        if y and y > 0 and p >= new.get(i, (None, ""))[1][:7]:
                            return 100 * (s[p] / y - 1), p, False
            return (*new[i], True) if i in new else (None, None, None)
        own = own_change(con)
        rk = px.iloc[-1] / px.iloc[-253] - 1 if len(px) > 253 else None
        out = {}
        for i, h in heat.items():
            v, x = val.get(i, {}), px[i].dropna() if i in px.columns else None
            n = 0 if x is None else len(x)
            g, p, vend = yoy(i)
            hi = float(x.iloc[-250:].max()) if n > 60 else None
            fr = fl["rows"].get(i, {})
            m = (lambda k: r1(100 * (x.iloc[-1] / x.iloc[-1 - k] - 1)) if n > k else None)
            w = own.get(i, {})
            out[i] = {"isin": i, "symbol": h["symbol"], "name": h["name"], "sector": h["sector"], "industry": ind.get(i) or "Not classified", "size": f.get(i, {}).get("size"), "price": h["last"], "mcap": h["mcap"], "cr": r1(f.get(i, {}).get("delivery")),
                      "pe": r1(v.get("pe")) if (v.get("pe") or 0) > 0 else None, "pb": r1(v.get("pb")) if (v.get("pb") or 0) > 0 else None, "ev": r1(v.get("ev_ebitda")) if (v.get("ev_ebitda") or 0) > 0 else None, "roce": r1(v.get("roce")), "g5": r1(100 * v["sales_cagr_5y"]) if v.get("sales_cagr_5y") is not None else None,
                      "need": r1(100 * v["implied_g_12"]) if v.get("implied_g_12") is not None else None, "debt": r1(v.get("netdebt_ebitda")), "fcf": r1(100 * v["fcf_yield"]) if v.get("fcf_yield") is not None else None, "rel": r2(v["pe"] / v["peer_pe"]) if (v.get("pe") or 0) > 0 and (v.get("peer_pe") or 0) > 0 else None,
                      "yoy": r1(g), "q": T.month(p[:7]) if p else None, "vend": bool(vend), "d1": h["d1"], "m1": m(21), "m3": m(63), "m6": m(126), "y1": m(250), "high": r1(100 * (x.iloc[-1] / hi - 1)) if hi else None, "above": bool(x.iloc[-1] > x.iloc[-200:].mean()) if n >= 200 else None,
                      "rank": round(100 * float((rk < rk[i]).mean())) if rk is not None and i in rk.index and rk[i] == rk[i] else None, "own": r1(100 * fl["own"].get(i, 0) / (fl["schemes"] or 1)), "net": round(fr.get("net") or 0), "buy": fr.get("buy", 0), "sell": fr.get("sell", 0),
                      "pledge": r1(ple.get(i)), "promoter": w.get("Promoters"), "fii": w.get("FIIs"), "dii": w.get("DIIs"), "fiich": w.get("dFIIs"), "diich": w.get("dDIIs"), "proch": w.get("dPromoters")}
        return out
    return B.mem(("company_universe", T.now().date().isoformat()), build)


def own_change(con):
    """Newest shareholding and its change over four quarters, from each name's newest page."""
    d = dict(con.execute("SELECT isin, max(snapshot_date) FROM vendor_fundamentals_snapshot GROUP BY isin"))
    s = defaultdict(lambda: defaultdict(dict))
    for i, l, e, v, sd in con.execute("SELECT isin, line_item, period_end, value, snapshot_date FROM vendor_fundamentals_snapshot WHERE statement = 'shareholding' AND line_item IN ('Promoters', 'FIIs', 'DIIs')"):
        if d[i] == sd and e and v is not None:
            s[i][l][e] = v
    out = {}
    for i, L in s.items():
        o = out[i] = {}
        for l, x in L.items():
            p = sorted(x)
            o[l] = r1(x[p[-1]])
            y = f"{int(p[-1][:4]) - 1}{p[-1][4:]}"
            o["d" + l] = r1(x[p[-1]] - x[y]) if y in x else None
    return out


def peers(con, isin):
    u = universe(con)
    me = u.get(isin)
    if not me:
        return {"found": False, "error": "This company is outside the Nifty 500, so we hold no comparison for it."}
    L = [r for r in u.values() if r["industry"] == me["industry"]]
    wide = len(L) < 4
    if wide:
        L = [r for r in u.values() if r["sector"] == me["sector"]]
    L = sorted(L, key=lambda r: -r["mcap"])[:16]
    if me not in L:
        L = L[:15] + [me]
    mid, place = {}, {}
    for k, _, up, _ in COLS:
        v = [r[k] for r in L if r[k] is not None]
        mid[k] = r1(st.median(v)) if len(v) >= 3 else None
        if me[k] is not None and len(v) >= 3:
            place[k] = {"n": 1 + int(sum((x > me[k]) if up else (x < me[k]) for x in v)), "of": len(v)}
    say = []
    if me["pe"] and mid["pe"]:
        x = me["pe"] / mid["pe"] - 1
        say.append(f"At {me['pe']:.0f} times earnings it is priced {'about the same as' if abs(x) < .1 else f'{abs(100 * x):.0f}% {chr(97) + chr(98) + chr(111) + chr(118) + chr(101) if x > 0 else chr(98) + chr(101) + chr(108) + chr(111) + chr(119)}'} the middle company here.")
    if me["roce"] is not None and mid["roce"] is not None and me["yoy"] is not None and mid["yoy"] is not None:
        a, b = me["roce"] >= mid["roce"], me["yoy"] >= mid["yoy"]
        say.append({(1, 1): "It earns more on its capital and is growing faster than the middle company, which can justify a richer price.", (1, 0): "It earns more on its capital but is growing slower than the middle company.", (0, 1): "It is growing faster but earns less on its capital than the middle company.", (0, 0): "It earns less on its capital and is growing slower than the middle company, so a richer price needs another reason."}[int(a), int(b)])
    if me["pe"] and mid["pe"] and me["g5"] and mid["g5"] and me["g5"] > 0 and mid["g5"] > 0:
        say.append(f"It costs {me['pe'] / me['g5']:.1f} times earnings for each point of yearly sales growth, against {mid['pe'] / mid['g5']:.1f} for the middle company.")
    keep = ("isin", "symbol", "name", "mcap", *[c[0] for c in COLS])
    out = {"found": True, "isin": isin, "symbol": me["symbol"], "group": me["sector"] if wide else me["industry"], "wide": wide, "say": say, "cols": [{"key": k, "name": n, "up": up, "tip": t} for k, n, up, t in COLS], "rows": [{k: r[k] for k in keep} for r in L], "mid": mid, "place": place,
           "dots": [{"name": r["symbol"], "x": r["roce"], "y": r["pe"], "me": r["isin"] == isin, "isin": r["isin"]} for r in L if r["roce"] is not None and r["pe"] and r["pe"] < 200],
           "notes": ["Peers are NSE's own industry group, largest first, Nifty 500 only." + (" This industry has fewer than four names here, so the wider sector is shown." if wide else ""), "Profits and book values are as restated on Screener. A one-off gain makes P/E look low, a one-off loss makes it look high."]}
    T.assert_plain(out, skip=SKIP + ("group",))
    return out


def fund_view(con, isin, n=60):
    """Every active equity scheme that holds the share or whose benchmark does: weight, benchmark weight, gap, last trade."""
    b, t, out = B.base(con)["schemes"], pm.tables(con), []
    for k, s in b.items():
        if not s["live"] or s["passive"] or s["kind"] != "Equity":
            continue
        x = B.positions(con, s["last"]).get(k, {}).get(isin)
        bw = pm.bench_w(con, k, s["last"]) or {}
        bw = bw.get(isin, 0) if isinstance(bw, dict) else 0
        w = x[0] if x else 0
        if not w and bw < .3:
            continue
        m = (B.moves(con, k) or {}).get(isin) if s["last"] == B.base(con)["newest"] else None
        n, dn = B.counts(con, [k]).get(isin, (0, 0))
        out.append({"key": k, "n": n, "dn": dn, "name": s["name"], "house": s["house_name"], "who": s["team"], "w": r2(w), "b": r2(bw), "a": r2(w - bw), "cr": round(x[1]) if x else 0, "what": m[0] if m else "", "net": round(m[2]) if m else None})
    out.sort(key=lambda r: -abs(r["a"]))
    return out


def deals(con, isin, f):
    """Disclosed trades: takeover-rule filings since 2025 and bulk or block deals since December 2026."""
    big = []
    if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'holder_trade'"):
        for h, p, s, m, sh, pc, af, at, url in con.execute("SELECT holder, promoter, side, mode, shares, pct, after_pct, announced_at, attachment FROM holder_trade WHERE isin = ? ORDER BY announced_at DESC LIMIT 40", (isin,)):
            big.append({"holder": h, "who": "Promoter" if p else "Large holder", "side": {"buy": "Bought", "sell": "Sold", "both": "Bought and sold"}.get(s, "Not stated"), "mode": m if m != "Others" else "Other route", "pct": pc if pc and pc <= 100 else None, "after": af if af is not None and af <= 100 else None, "on": T.day(at[:10]), "at": at[:10], "url": url})
    blk = [{"client": c, "side": "Bought" if s == "BUY" else "Sold", "kind": {"bulk": "Bulk deal", "block": "Block deal"}[k], "cr": r1(q * p / 1e7) if q and p else None, "price": p, "on": T.day(d)} for d, k, c, s, q, p in
           con.execute("SELECT deal_date, kind, client, side, qty, price FROM large_deal WHERE symbol = ? AND kind IN ('bulk', 'block') ORDER BY deal_date DESC, qty * price DESC LIMIT 30", (f["symbol"],))]
    return big, blk


def owners(con, isin):
    B.fresh(con)
    f = B.facts(con).get(isin)
    if not f:
        return {"found": False, "error": "Unknown company."}
    P, O, on, _ = pages(con, isin)
    sh, cols = P.get("shareholding", {}), O.get("shareholding", [])
    names = [("Promoters", "Promoters"), ("FIIs", "Foreign institutions"), ("DIIs", "Indian institutions"), ("Government", "Government"), ("Public", "Everyone else"), ("Others", "Other")]
    rows = [{"name": n, "v": [sh[k].get(c) for c in cols]} for k, n in names if k in sh and any((sh[k].get(c) or 0) >= .05 for c in cols)]
    for r in rows:
        v = [x for x in r["v"][-5:] if x is not None]
        r["ch"] = r1(v[-1] - v[0]) if len(v) == 5 else None
    big, blk = deals(con, isin, f)
    fv, fl = fund_view(con, isin), B.flows(con)
    say = []
    ch = {r["name"]: r["ch"] for r in rows if r["ch"] is not None}
    mv = sorted(((v, k) for k, v in ch.items() if abs(v) >= 1 and k != "Everyone else"), key=lambda x: -abs(x[0]))
    if mv:
        say.append(f"Over the last year, {T.joined([f'{k[:1].lower() + k[1:] if not k.startswith('Indian') else k} {chr(43) if v > 0 else chr(8722)}{abs(v):.1f} points' for v, k in mv[:3]])}." )
    yr = (T.now().date() - timedelta(days=365)).isoformat()
    op = [x for x in big if x["mode"] == "Open Market" and x["at"] >= yr]
    pb, ps = sum(x["side"] == "Bought" and x["who"] == "Promoter" for x in op), sum(x["side"] == "Sold" and x["who"] == "Promoter" for x in op)
    if pb or ps:
        say.append(f"Promoters filed {pb} open-market purchase{'s' if pb != 1 else ''} and {ps} sale{'s' if ps != 1 else ''} in the last twelve months.")
    ov, un, no = [r for r in fv if r["a"] >= .1], [r for r in fv if r["w"] and r["a"] <= -.1], [r for r in fv if not r["w"]]
    if fv:
        say.append(f"Against their own benchmarks, {len(ov)} active funds hold more of it, {len(un)} hold less and {len(no)} with it in the benchmark own none.")
    p = con.execute("SELECT pct_promoter_shares_pledged, promoter_holding_pct, shp_quarter FROM pledge_snapshot WHERE isin = ? ORDER BY announced_at DESC LIMIT 1", (isin,)).fetchone()
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "say": say, "cols": cols, "rows": rows, "on": T.day(on) if on else None, "funds": fv[:140], "more": len(fv), "month": T.month(fl["month"]), "over": len(ov), "under": len(un), "none": len(no),
           "trades": [{k: v for k, v in x.items() if k != "at"} for x in big], "deals": blk, "pledge": {"pct": r1(p[0]), "holding": r1(p[1]), "when": T.month(p[2][:7])} if p and p[0] is not None else None,
           "notes": ["Shareholding is what the company files each quarter, up to three weeks after quarter end.", "Large trades: promoters and holders above 5% must tell the exchange within two working days. An empty list only means nobody filed.", "Bulk and block deals are NSE's daily lists, which we have kept since 15 December 2026.", "Funds: last published month-end portfolio. A fund can have traded since."]}
    T.assert_plain(out, skip=SKIP + ("mode",))
    return out


def estimates(sym):
    """Yahoo's analyst averages from our own dated copies: profit a share and sales, this year and next, and how they moved."""
    days = sorted(p.name for p in EST.glob("20??-??-??") if (p / f"{sym}.json").exists())
    if not days:
        return None
    read = lambda d: json.loads((EST / d / f"{sym}.json").read_text(encoding="utf-8"))
    a, z = read(days[0]), read(days[-1])
    cut = ohlc.resplits(days[0], days[-1], "symbol").get(sym, (1, []))[0]            # an older profit a share is on the older share count
    out = []
    for k, nm in (("0q", "This quarter"), ("+1q", "Next quarter"), ("0y", "This year"), ("+1y", "Next year")):
        e, r, rv, tr = ((z.get(x) or {}).get(k) or {} for x in ("earnings_estimate", "revenue_estimate", "eps_revisions", "eps_trend"))
        e0 = ((a.get("earnings_estimate") or {}).get(k) or {}).get("avg")
        e0 = e0 / cut if e0 else e0
        if e.get("avg") is None and r.get("avg") is None:
            continue
        old = tr.get("90daysAgo")
        out.append({"name": nm, "eps": r2(e.get("avg")), "low": r2(e.get("low")), "high": r2(e.get("high")), "n": e.get("numberOfAnalysts"), "was": r2(old) if old else None, "ch": r1(100 * (e["avg"] / old - 1)) if old and e.get("avg") and old > 0 else None, "since": r1(100 * (e["avg"] / e0 - 1)) if e0 and e.get("avg") and e0 > 0 and len(days) > 1 else None,
                    "sales": round(r["avg"] / 1e7) if r.get("avg") else None, "sn": r.get("numberOfAnalysts"), "grow": r1(100 * r["growth"]) if r.get("growth") is not None else None, "up": rv.get("upLast30days"), "down": rv.get("downLast30days")})
    return {"rows": out, "on": T.day(days[-1]), "first": T.day(days[0])} if out else None


def reactions(con, isin):
    """Each results filing: revenue against a year before, and the share against its industry after 1, 5 and 20 sessions."""
    def build():
        E1, R1 = defaultdict(list), defaultdict(list)
        for i, *r in con.execute("""SELECT r.isin_or_sector, e.announced_at, e.effective_at, r.window, r.raw_return, r.peer_adj, r.z_peer_adj, r.confounded_by FROM event_reaction r JOIN event e USING (event_id)
                WHERE r.run_id LIKE 'event_study_universe%' AND e.event_type = 'results' ORDER BY e.announced_at"""):
            E1[i].append(tuple(r))
        for i, *r in con.execute("SELECT isin, basis, line_item, period_end, value, announced_at FROM company_financials WHERE line_item IN ('revenue', 'interest_earned') AND period_type = 'Q' AND superseded_by IS NULL"):
            R1[i].append(tuple(r))
        return dict(E1), dict(R1)
    E1, R1 = B.mem("reactions_all", build)
    ev = defaultdict(dict)
    for at, t0, w, raw, adj, z, c in E1.get(isin, []):
        ev[at[:10], t0][w] = (raw, adj, z, c)
    rev = {}
    for b, li, pe, v, a in R1.get(isin, []):
        rev.setdefault((b, li), {})[pe] = (v, a)
    s = next((rev[k] for k in (("consolidated", "revenue"), ("standalone", "revenue"), ("consolidated", "interest_earned"), ("standalone", "interest_earned")) if k in rev), {})
    by = {}
    for pe, (v, a) in s.items():
        y = s.get(f"{int(pe[:4]) - 1}{pe[4:]}")
        if a:
            by[a[:10]] = (pe, 100 * (v / y[0] - 1) if y and y[0] and y[0] > 0 else None)
    out = []
    p = lambda x, j: r1(100 * x[j]) if x and x[j] is not None else None
    for (d, t0), w in ev.items():
        q = by.get(d)
        out.append({"on": T.day(d), "at": d, "q": T.month(q[0][:7]) if q else None, "yoy": r1(q[1]) if q else None, "raw1": p(w.get("1d"), 0), "d1": p(w.get("1d"), 1), "d5": p(w.get("5d"), 1), "d20": p(w.get("20d"), 1), "big": bool(w.get("5d") and w["5d"][2] is not None and abs(w["5d"][2]) >= 2), "mixed": any(x[3] for x in w.values())})
    return out[::-1]


def results(con, isin):
    B.fresh(con)
    f = B.facts(con).get(isin)
    if not f:
        return {"found": False, "error": "Unknown company."}
    L = reactions(con, isin)
    v5, v1 = [r["d5"] for r in L if r["d5"] is not None], [r["raw1"] for r in L if r["raw1"] is not None]
    up = [r["d5"] for r in L if r["d5"] is not None and (r["yoy"] or 0) >= 15]
    dn = [r["d5"] for r in L if r["d5"] is not None and r["yoy"] is not None and r["yoy"] < 5]
    say = []
    if len(v1) >= 6:
        say.append(f"On results day it has moved {st.median(map(abs, v1)):.1f}% either way in the middle case, over {len(v1)} filings.")
    if len(v5) >= 6:
        say.append(f"Five sessions later it was ahead of its industry {sum(x > 0 for x in v5)} times out of {len(v5)}, middle result {st.median(v5):+.1f} points.")
    if len(up) >= 4 and len(dn) >= 4:
        say.append(f"After quarters with sales up 15% or more the middle result was {st.median(up):+.1f} points ({len(up)} cases); after sales growth under 5% it was {st.median(dn):+.1f} ({len(dn)} cases). Too few cases to lean on.")
    est = estimates(f["symbol"])
    if est:
        y = next((r for r in est["rows"] if r["name"] == "This year"), None)
        if y and y["ch"] is not None and abs(y["ch"]) >= 1:
            say.append(f"Analysts have {'raised' if y['ch'] > 0 else 'cut'} this year's profit estimate by {abs(y['ch']):.0f}% in three months.")
    nx = con.execute("SELECT event_date, kind, description FROM catalyst_calendar WHERE isin = ? AND event_date >= ? AND kind = 'results' ORDER BY event_date LIMIT 1", (isin, T.now().date().isoformat())).fetchone()
    out = {"found": True, "isin": isin, "symbol": f["symbol"], "say": say, "next": {"on": T.day(nx[0]), "days": (date.fromisoformat(nx[0]) - T.now().date()).days} if nx else None, "rows": L[:36], "of": len(L), "est": est, "move": r1(st.median(map(abs, v1))) if len(v1) >= 6 else None,
           "notes": ["The industry line is the equal average of the other shares in its NSE group, leaving out any that reported in the same days.", "Bold marks a move at least twice its normal size.", "Sales growth uses the figures as first filed. We hold them from 2022, and only where the filing could be read.", "Analyst averages come from Yahoo and are not checked against each broker."]}
    T.assert_plain(out, skip=SKIP + ("at",))
    return out


def _selftest(con=None):
    yrs = sorted(["Mar 2026", "Mar 2016 15m", "Mar 2021", "Mar 2020\n   \n (S)"], key=span_of)
    assert yrs[0] == "Mar 2016 15m" and yrs[-1] == "Mar 2026" and back(yrs, 5) == "Mar 2021" and back(yrs, 10) is None and back(yrs, 6) is None
    assert heading("Mar 2016 15m") == "Mar 2016, 15 months" and heading(yrs[1]) == "Mar 2020, company alone" and span_of("TTM")[0] == "9999-99"
    assert round(grow(100, 121, 2)) == 10 and grow(-1, 5) is None and grow(None, 5) is None
    if con is None:
        return
    i = "INE101A01026"
    n, p, o, r = numbers(con, i), peers(con, i), owners(con, i), results(con, i)
    assert n["found"] and len(n["years"]["cols"]) >= 8 and all(len(x["v"]) == len(n["years"]["cols"]) for x in n["years"]["rows"])
    assert p["found"] and any(x["isin"] == i for x in p["rows"]) and p["place"]["pe"]["n"] <= p["place"]["pe"]["of"]
    assert o["found"] and abs(sum(x["v"][-1] or 0 for x in o["rows"]) - 100) < 1.5, "shareholding should add to 100"
    assert all(abs(x["a"] - (x["w"] - x["b"])) < .011 for x in o["funds"])
    assert r["found"] and r["rows"] and r["rows"][0]["at"] >= r["rows"][-1]["at"]


if __name__ == "__main__":
    import sqlite3
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    con = sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    t = time.time()
    _selftest(con)
    print("company: ok", round(time.time() - t, 1), "s")
    for fn in (numbers, peers, owners, results):
        for i in ("INE101A01026", "INE040A01034", "INE467B01029"):
            t = time.time(); x = fn(con, i); print(fn.__name__, x.get("symbol"), round(time.time() - t, 2), x.get("say"))
