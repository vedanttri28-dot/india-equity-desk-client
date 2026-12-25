"""How the great investors would look at transport shares, and what India's best long-run managers actually own in it.

Part one: thirteen published styles, each turned into a few checks on the accounts and the chart. The thresholds are in the books and letters named beside them; where a book gives a principle and no number, the number is ours and says so.
It is our reading of rules they published. It is not their opinion on any share, and passing is not a recommendation.
Part two: every diversified Indian equity fund with a ten-year record, ranked by how far it beat its own benchmark (AMFI, direct plan, after costs), and what the best twenty hold and changed in transport.
"""
import json
import math
import re
import sqlite3
import statistics as st
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import charts as H                                                             # noqa: E402
import company as C                                                            # noqa: E402
import pm as P                                                                 # noqa: E402
import rivals as V                                                             # noqa: E402
import tech as X                                                               # noqa: E402
import today as T                                                              # noqa: E402
import why as W                                                                # noqa: E402

BOOK = "Book"
L = {
    "buffett": {"name": "Warren Buffett", "kind": "Quality", "line": "A fine business at a fair price, then patience.", "record": "19.7% a year from 1965 to 2025, against 10.5% for the S&P 500", "rec_src": ["Berkshire Hathaway shareholder letter, reported by Morningstar", "https://www.morningstar.com"], "rec_ok": True,
                "idea": "He looks for a business that earns a high return on owners' money without much debt, keeps doing it, and turns profit into cash. Carmakers rarely pass: they need new factories all the time.", "src": ["Berkshire Hathaway letters to shareholders", "https://www.berkshirehathaway.com/letters/letters.html"]},
    "smith": {"name": "Terry Smith", "kind": "Quality", "line": "Buy good companies, don't overpay, do nothing.", "record": "13.8% a year from November 2010 to December 2025, against 12.1% for the MSCI World", "rec_src": ["Fundsmith Equity Fund 2025 annual letter", "https://www.fundsmith.co.uk"], "rec_ok": True,
              "idea": "He wants a return on capital far above the cost of money, profits that arrive as cash, and little debt. He would rather own nothing in a cyclical industry than own an average company in it.", "src": ["Fundsmith owner's manual and annual letters", "https://www.fundsmith.co.uk"]},
    "agrawal": {"name": "Raamdeo Agrawal", "kind": "Growth", "line": "Quality, growth and longevity at a reasonable price.", "record": None, "idea": "His QGLP test asks for a high return on equity, profit growing faster than the economy for years, and a price-to-growth ratio close to one. It suits parts makers winning more content per vehicle.", "src": ["Motilal Oswal, QGLP booklet and Wealth Creation Studies", "https://www.motilaloswalmf.com"]},
    "lynch": {"name": "Peter Lynch", "kind": "Growth", "line": "Pay less than the growth rate, and know which kind of company you own.", "record": "29.2% a year at Fidelity Magellan, 1977 to 1990", "rec_src": ["Wikipedia, Peter Lynch", "https://en.wikipedia.org/wiki/Peter_Lynch"], "rec_ok": False,
              "idea": "A fairly priced company has a P/E equal to its growth rate. He also warned that a cyclical share looks cheapest at the top, when profits peak, so a low P/E on a truck maker is not good news by itself.", "src": ["One Up on Wall Street; CFA Institute on his PEG rule", "https://blogs.cfainstitute.org/blog/2012/08/16/is-it-overvalued-look-at-the-peg-ratio/"]},
    "fisher": {"name": "Philip Fisher", "kind": "Growth", "line": "Find the few that can grow for years, and ask everyone who deals with them.", "record": None, "idea": "Fifteen points, nearly all about people and products. His 'scuttlebutt' means asking customers, suppliers and rivals, which is what our cross-reading of supplier and carmaker calls does. Only his growth and margin points can be checked with numbers.", "src": ["Common Stocks and Uncommon Profits, chapter 3", "https://novelinvestor.com/philip-fishers-15-points/"]},
    "sleep": {"name": "Nick Sleep", "kind": "Quality", "line": "Companies that hand their savings back to customers.", "record": "921% in all from 2001 to 2013, against 117% for the MSCI World", "rec_src": ["Morningstar Australia on the Nomad letters", "https://www.morningstar.com.au"], "rec_ok": False,
              "idea": "He looked for firms that grow, get cheaper to run and give the gain away in lower prices, so rivals cannot follow. In transport: sales growing fast while margins stay deliberately flat and capital works harder.", "src": ["Nomad Investment Partnership letters", "https://www.suredividend.com"]},
    "graham": {"name": "Benjamin Graham", "kind": "Value", "line": "A margin of safety you can count.", "record": None, "idea": "The defensive investor buys large, steadily profitable, dividend-paying companies at no more than 15 times average earnings and 1.5 times net worth, or a product of the two under 22.5. Very few Indian shares pass today.", "src": ["The Intelligent Investor, chapter 14", "https://www.stockopedia.com/content/benjamin-graham-defensive-investor-screen-how-does-it-work-56297"]},
    "greenblatt": {"name": "Joel Greenblatt", "kind": "Value", "line": "Good companies at cheap prices, ranked without emotion.", "record": "30.8% a year in his own back-test, 1988 to 2004, against 12.4% for the S&P 500", "rec_src": ["The Little Book That Beats the Market, as reported by Kiplinger", "https://www.kiplinger.com"], "rec_ok": False,
                   "idea": "Rank every share on return on capital, rank again on profit yield against the whole price of the business, add the two ranks. The formula is a back-test, not a fund's record.", "src": ["The Little Book That Beats the Market", "https://en.wikipedia.org/wiki/Magic_formula_investing"]},
    "templeton": {"name": "John Templeton", "kind": "Value", "line": "Buy at the point of greatest pessimism.", "record": "About 14.5% to 15% a year at Templeton Growth, 1954 to 1992", "rec_src": ["Financial Advisor magazine; interactive investor", "https://www.fa-mag.com"], "rec_ok": False,
                  "idea": "He looked for shares everyone had given up on that were still making money, and held about five years. The checks are a deep fall, a price below the share's own usual P/E, and profits that have not gone.", "src": ["Interactive investor, how to invest like the best", "https://www.ii.co.uk"]},
    "marks": {"name": "Howard Marks", "kind": "Cycle", "line": "You can't predict. You can prepare.", "record": None, "idea": "Know where we stand in the cycle. High margins, high prices and easy optimism together mean the odds are poor, even when the company is fine. He says he never knows when it will turn.", "src": ["Oaktree memo, 'You Can't Predict. You Can Prepare', November 2001", "https://www.oaktreecapital.com/insights/memos"]},
    "naren": {"name": "S Naren", "kind": "Cycle", "line": "Buy the sector nobody wants, and sell when it is loved.", "record": None, "idea": "Runs money against the crowd: buys an industry when margins and prices are both low, and trims when both are high. Autos and transport are the kind of cyclical sectors he has written about.", "src": ["Morningstar India and Zerodha Varsity interviews", "https://www.morningstar.in"]},
    "oneil": {"name": "William O'Neil", "kind": "Trend", "line": "The biggest winners had fast earnings and a strong chart before they ran.", "record": None, "idea": "CAN SLIM: latest quarter's earnings up at least 25%, yearly earnings up 25% for three years, near a new high, among the strongest fifth of the market.", "src": ["How to Make Money in Stocks; AAII on CAN SLIM", "https://www.aaii.com"]},
    "minervini": {"name": "Mark Minervini", "kind": "Trend", "line": "Only own a share in a confirmed rising trend.", "record": None, "idea": "His trend template needs the price above its 50, 150 and 200-day averages, stacked in that order, the 200-day rising, and the price within 25% of its high and well above its low.", "src": ["Trade Like a Stock Market Wizard; ChartMill's guide to the template", "https://www.chartmill.com/documentation/stock-screener/technical-analysis-trading-strategies/496-Mark-Minervini-Trend-Template-A-Step-by-Step-Guide-for-Beginners"]},
    "druckenmiller": {"name": "Stanley Druckenmiller", "kind": "Trend", "line": "Look eighteen months ahead, and bet big when you are right.", "record": "About 30% a year, 1981 to 2010", "rec_src": ["The Motley Fool and others; the fund never published audited figures", "https://www.fool.com"], "rec_ok": False,
                      "idea": "Never invest in the present: he asks what will change over the next year and a half, and whether the chart agrees. The checks are sales speeding up, analysts raising their forecasts, and a rising trend.", "src": ["Interviews; The New Market Wizards", "https://www.fool.com"]},
}
ORDER = ["buffett", "smith", "sleep", "agrawal", "lynch", "fisher", "graham", "greenblatt", "templeton", "marks", "naren", "oneil", "minervini", "druckenmiller"]


def p0(x, n=0):
    return f"{x:,.{n}f}%"


def pad(xs):
    return [x for x in xs if x is not None]


def measures(con, isin, U, est):
    """Everything the checks need for one share. None means not known; nothing is guessed."""
    s, o, _, basis = C.pages(con, isin)
    pl, bs, cf, ra, qt = (s.get(k, {}) for k in ("profit-loss", "balance-sheet", "cash-flow", "ratios", "quarters"))
    ys = [y for y in o.get("profit-loss", []) if re.match(r"[A-Z][a-z]{2} \d{4}$", y)]
    if not ys:                                                                 # one year is enough to start: every longer comparison below stays None. Until 25 Dec 2026 three were asked for, and Tata Motors' truck company had no reading
        return None
    u, f = U.get(isin) or {}, B.facts(con).get(isin) or {}
    arm = f.get("symbol") in C.ARM or "Consumer Finance" in str(u.get("industry"))
    g = lambda t, k, y: (t.get(k) or {}).get(y)
    np_, eq = [g(pl, "Net Profit", y) for y in ys], [None if g(bs, "Reserves", y) is None else g(bs, "Reserves", y) + (g(bs, "Equity Capital", y) or 0) for y in ys]
    roe = [100 * a / b if a is not None and b and b > 0 else None for a, b in zip(np_, eq)]
    op = [g(pl, "Operating Profit", y) for y in ys]
    sl = [g(pl, "Sales", y) for y in ys]
    eps = [g(pl, "EPS in Rs", y) for y in ys]
    fcf, cfo = [g(cf, "Free Cash Flow", y) for y in ys], [g(cf, "Cash from Operating Activity", y) for y in ys]
    roce = [g(ra, "ROCE %", y) for y in ys]
    opm = [g(pl, "OPM %", y) for y in ys]
    M = {"arm": arm, "years": len(ys), "last": ys[-1], "size": f.get("size"), "price": u.get("price"), "pe": u.get("pe"), "pb": u.get("pb"), "ev": u.get("ev"), "rank": u.get("rank"), "off": u.get("high"), "above": u.get("above")}
    five = lambda x: pad(x[-5:]) if len(pad(x[-5:])) >= 4 else None
    M["roe5"], M["roemin"] = (st.mean(five(roe)), min(five(roe))) if five(roe) else (None, None)
    M["roce5"], M["roce"] = st.mean(five(roce)) if five(roce) else None, pad(roce)[-1] if pad(roce) else None
    M["roce_was"] = pad(roce)[-4] if len(pad(roce)) >= 4 else None
    e = eq[-1]
    M["de"] = None if arm or not e or e <= 0 or g(bs, "Borrowings", ys[-1]) is None else g(bs, "Borrowings", ys[-1]) / e
    M["cash"] = 100 * sum(five(cfo)) / sum(pad(np_[-5:])) if five(cfo) and five(np_) and sum(pad(np_[-5:])) > 0 and not arm else None
    M["fcf"] = 100 * sum(five(fcf)) / sum(pad(np_[-5:])) if five(fcf) and five(np_) and sum(pad(np_[-5:])) > 0 and not arm else None
    M["eps5"] = C.grow(eps[-6], eps[-1], 5) if len(eps) >= 6 else None
    M["eps3"] = C.grow(eps[-4], eps[-1], 3) if len(eps) >= 4 else None
    M["eps10"] = 100 * (eps[-1] / eps[0] - 1) if len(eps) >= 9 and eps[0] and eps[0] > 0 and eps[-1] else None
    M["loss"] = sum(x is not None and x < 0 for x in np_[-10:]) if len(ys) >= 7 else None
    M["div"] = sum((g(pl, "Dividend Payout %", y) or 0) > 0 for y in ys[-10:]) if len(ys) >= 7 else None
    M["sales5"], M["sales3"] = C.grow(sl[-6], sl[-1], 5) if len(sl) >= 6 else None, C.grow(sl[-4], sl[-1], 3) if len(sl) >= 4 else None
    M["opm"], M["opm5"] = pad(opm)[-1] if pad(opm) else None, st.mean(five(opm)) if five(opm) else None
    M["opm_hi"] = None if len(pad(opm)) < 6 else 100 * sum(x <= pad(opm)[-1] for x in pad(opm)) / len(pad(opm))
    y12 = g(pl, "Net Profit", "TTM")
    M["np"], M["np_when"] = (y12, "over the last four quarters") if y12 is not None else (np_[-1], f"in the year to {ys[-1]}")
    dep = g(pl, "Depreciation", ys[-1])
    M["ey"] = 100 * (1 - dep / op[-1]) / u["ev"] if u.get("ev") and op[-1] and op[-1] > 0 and dep is not None else None
    M["peg"] = u["pe"] / M["eps5"] if u.get("pe") and M["eps5"] and M["eps5"] > 0 else None
    qs = o.get("quarters", [])
    qy = lambda k, j: C.grow(g(qt, k, C.year_before(qs[-1 - j])), g(qt, k, qs[-1 - j])) if len(qs) > j else None
    M["q"], M["qeps"], M["qsales"], M["qsales1"] = qs[-1] if qs else None, qy("Net Profit", 0), qy("Sales", 0), qy("Sales", 1)
    # own P/E at each March since 2019, on today's share count
    ttm = g(pl, "EPS in Rs", "TTM")
    k = 1.0
    if ttm and ttm > 0 and u.get("pe") and u.get("price"):
        k = u["price"] / u["pe"] / ttm
        k = 1.0 if 0.8 < k < 1.25 else k
    hist = []
    for y, x in zip(ys, eps):
        if y[:3] == "Mar" and int(y[4:]) >= 2019 and x and x > 0:
            c = con.execute("SELECT close FROM price_daily WHERE entity = ? AND date BETWEEN ? AND ? ORDER BY date DESC LIMIT 1", (isin, f"{y[4:]}-03-15", f"{y[4:]}-03-31")).fetchone()
            if c and 0 < c[0] / (x * k) < 400:
                hist.append(c[0] / (x * k))
    M["pe_usual"] = st.median(hist) if len(hist) >= 5 else None
    M["pe_n"] = len(hist)
    r = W.bars(con, isin, 260)
    if len(r) >= 205:
        c = np.array([x[4] for x in r], float)
        a = {n: X.sma(c, n) for n in (50, 150, 200)}
        M["stack"] = bool(c[-1] > a[50][-1] > a[150][-1] > a[200][-1])
        M["rise200"] = bool(a[200][-1] > a[200][-min(22, len(c) - 199)])
        M["offhi"], M["offlo"] = 100 * (c[-1] / max(x[2] for x in r[-252:]) - 1), 100 * (c[-1] / min(x[3] for x in r[-252:]) - 1)
        M["over200"] = 100 * (c[-1] / a[200][-1] - 1)
    n = next((x for x in est.get(f.get("symbol"), []) if x["name"] == "This year"), None)
    M["up"], M["dn"], M["an"] = (n["up"], n["down"], n["n"]) if n else (None, None, None)
    return M


def t(v, ok, text):
    """One answer: True, False or None (not known), and the figure behind it."""
    return (None, "Not known") if v is None else (bool(ok(v)), text(v))


R1 = lambda x: f"{x:.1f}"
RULES = {
    "buffett": [("Earned at least 15% on owners' money, average of five years", "ours", lambda m: t(m["roe5"], lambda v: v >= 15, p0)), ("And never less than 10% in any of the five", "ours", lambda m: t(m["roemin"], lambda v: v >= 10, lambda v: f"Lowest {v:.0f}%")), ("Debt below half of net worth", "ours", lambda m: t(m["de"], lambda v: v < .5, lambda v: f"{v:.2f} times")),
                ("Five years of profit turned into free cash, at least 60%", "ours", lambda m: t(m["fcf"], lambda v: v >= 60, p0)), ("P/E no higher than the share's own usual", "ours", lambda m: t(m["pe_usual"] and m["pe"] and m["pe"] / m["pe_usual"], lambda v: v <= 1.05, lambda v: f"{m['pe']:.0f} against {m['pe_usual']:.0f}"))],
    "smith": [("Return on capital above 20%, average of five years", "ours", lambda m: (None, "Group owns a lender") if m["arm"] else t(m["roce5"], lambda v: v >= 20, p0)), ("Profit arrives as cash: at least 90% over five years", "ours", lambda m: t(m["cash"], lambda v: v >= 90, p0)), ("Debt below a third of net worth", "ours", lambda m: t(m["de"], lambda v: v < .33, lambda v: f"{v:.2f} times")),
              ("Operating margin at or above its five-year average", "ours", lambda m: t(m["opm5"] and m["opm"], lambda v: v >= m["opm5"] - .25, lambda v: f"{v:.0f}% against {m['opm5']:.1f}%")), ("Sales growing at 10% a year or more over five years", "ours", lambda m: t(m["sales5"], lambda v: v >= 10, p0))],
    "sleep": [("Sales growing at 15% a year or more over five years", "ours", lambda m: t(m["sales5"], lambda v: v >= 15, p0)), ("Margin held flat, within 2 points of its average, not pushed up", "ours", lambda m: t(m["opm5"] and m["opm"], lambda v: abs(v - m["opm5"]) <= 2, lambda v: f"{v:.0f}% against {m['opm5']:.1f}%")),
              ("Return on capital higher than three years ago", "ours", lambda m: t(m["roce_was"] and m["roce"], lambda v: v > m["roce_was"], lambda v: f"{v:.0f}%, was {m['roce_was']:.0f}%")), ("Debt below half of net worth", "ours", lambda m: t(m["de"], lambda v: v < .5, lambda v: f"{v:.2f} times"))],
    "agrawal": [("Return on equity above 15%, average of five years", "ours", lambda m: t(m["roe5"], lambda v: v >= 15, p0)), ("Profit a share growing at 15% a year over five years", "ours", lambda m: t(m["eps5"], lambda v: v >= 15, p0)), ("Still growing at 15% in the last quarter", "ours", lambda m: t(m["qeps"], lambda v: v >= 15, p0)), ("P/E no more than 1.5 times that growth", "book", lambda m: t(m["peg"], lambda v: v <= 1.5, R1)),
                ("No loss-making year in ten", "ours", lambda m: t(m["loss"], lambda v: v == 0, lambda v: "None" if v == 0 else f"{v} years"))],
    "lynch": [("P/E no higher than yearly profit growth", "book", lambda m: t(m["peg"], lambda v: v <= 1, R1)), ("Growing between 10% and 30% a year: fast, but believable", "ours", lambda m: t(m["eps5"], lambda v: 10 <= v <= 30, p0)), ("Debt below a third of net worth", "ours", lambda m: t(m["de"], lambda v: v < .33, lambda v: f"{v:.2f} times")),
              ("Margin not at its ten-year peak, the cyclical trap", "ours", lambda m: t(m["opm_hi"], lambda v: v < 90, lambda v: f"Higher than {v:.0f}% of past years"))],
    "fisher": [("Sales growing at 12% a year or more over five years", "ours", lambda m: t(m["sales5"], lambda v: v >= 12, p0)), ("Still growing at that pace in the last three", "ours", lambda m: t(m["sales3"], lambda v: v >= 12, p0)), ("Margin worth having: 12% or more", "ours", lambda m: t(m["opm"], lambda v: v >= 12, p0)), ("Margin kept or improved against its average", "ours", lambda m: t(m["opm5"] and m["opm"], lambda v: v >= m["opm5"] - .25, lambda v: f"{v:.0f}% against {m['opm5']:.1f}%"))],
    "graham": [("A large company", "book", lambda m: t(m["size"], lambda v: v == "Large", str)), ("Debt below net worth", "ours", lambda m: t(m["de"], lambda v: v < 1, lambda v: f"{v:.2f} times")), ("No loss in ten years", "book", lambda m: t(m["loss"], lambda v: v == 0, lambda v: "None" if v == 0 else f"{v} years")), ("A dividend every year", "book", lambda m: t(m["div"], lambda v: v >= min(10, m["years"]), lambda v: f"{v} of the last {min(10, m['years'])}")),
               ("Profit a share up by a third over ten years", "book", lambda m: t(m["eps10"], lambda v: v >= 33, p0)), ("P/E of 15 or less", "book", lambda m: t(m["pe"], lambda v: v <= 15, R1)), ("P/E times price-to-book under 22.5", "book", lambda m: t(m["pe"] and m["pb"] and m["pe"] * m["pb"], lambda v: v <= 22.5, lambda v: f"{v:,.0f}"))],
    "greenblatt": [("In the better half of transport shares on return on capital", "book", lambda m: (None, "Group owns a lender") if m["arm"] else t(m.get("rk_roce"), lambda v: v >= 50, lambda v: f"{m['roce']:.0f}%, better than {v:.0f}%")), ("In the better half on profit yield", "book", lambda m: (None, "Group owns a lender") if m["arm"] else t(m.get("rk_ey"), lambda v: v >= 50, lambda v: f"{m['ey']:.1f}%, better than {v:.0f}%")),
                   ("In the top quarter on both ranks added", "book", lambda m: (None, "Group owns a lender") if m["arm"] else t(m.get("rk_both"), lambda v: v >= 75, lambda v: f"Better than {v:.0f}%"))],
    "templeton": [("Down at least 30% from its high of the year", "ours", lambda m: t(m.get("offhi"), lambda v: v <= -30, p0)), ("P/E at least a quarter below its own usual", "ours", lambda m: t(m["pe_usual"] and m["pe"] and m["pe"] / m["pe_usual"], lambda v: v <= .75, lambda v: f"{m['pe']:.0f} against {m['pe_usual']:.0f}")), ("Still profitable, no loss in ten years", "ours", lambda m: t(m["loss"], lambda v: v == 0, lambda v: "None" if v == 0 else f"{v} years")),
                  ("Debt it can survive: below net worth", "ours", lambda m: t(m["de"], lambda v: v < 1, lambda v: f"{v:.2f} times"))],
    "marks": [("Margin not near its ten-year high", "ours", lambda m: t(m["opm_hi"], lambda v: v < 80, lambda v: f"Higher than {v:.0f}% of past years")), ("P/E below its own usual", "ours", lambda m: t(m["pe_usual"] and m["pe"] and m["pe"] / m["pe_usual"], lambda v: v <= 1, lambda v: f"{m['pe']:.0f} against {m['pe_usual']:.0f}")), ("Price not stretched: under 20% above its 200-day average", "ours", lambda m: t(m.get("over200"), lambda v: v < 20, lambda v: f"{v:+.0f}%")),
              ("Debt it can survive a bad year with", "ours", lambda m: t(m["de"], lambda v: v < .7, lambda v: f"{v:.2f} times"))],
    "naren": [("Margin below its own average: the industry is having a bad time", "ours", lambda m: t(m["opm5"] and m["opm"], lambda v: v < m["opm5"], lambda v: f"{v:.0f}% against {m['opm5']:.1f}%")), ("P/E below its own usual", "ours", lambda m: t(m["pe_usual"] and m["pe"] and m["pe"] / m["pe_usual"], lambda v: v < 1, lambda v: f"{m['pe']:.0f} against {m['pe_usual']:.0f}")), ("Out of favour: in the weaker half of the market over a year", "ours", lambda m: t(m["rank"], lambda v: v < 50, lambda v: f"Stronger than {v:.0f}%")),
              ("Debt below net worth", "ours", lambda m: t(m["de"], lambda v: v < 1, lambda v: f"{v:.2f} times"))],
    "oneil": [("Last quarter's profit up 25% or more on a year before", "book", lambda m: t(m["qeps"], lambda v: v >= 25, p0)), ("Yearly profit a share up 25% a year for three years", "book", lambda m: t(m["eps3"], lambda v: v >= 25, p0)), ("Return on equity of 17% or more", "book", lambda m: t(m["roe5"], lambda v: v >= 17, p0)), ("Within 15% of its high of the year", "book", lambda m: t(m.get("offhi"), lambda v: v >= -15, p0)), ("Stronger than 80% of the market over a year", "book", lambda m: t(m["rank"], lambda v: v >= 80, lambda v: f"Stronger than {v:.0f}%"))],
    "minervini": [("Price above its 50, 150 and 200-day averages, in that order", "book", lambda m: t(m.get("stack"), lambda v: v, lambda v: "Yes" if v else "No")), ("200-day average rising for a month", "book", lambda m: t(m.get("rise200"), lambda v: v, lambda v: "Yes" if v else "No")), ("At least 30% above its low of the year", "book", lambda m: t(m.get("offlo"), lambda v: v >= 30, lambda v: f"{v:+.0f}%")), ("Within 25% of its high of the year", "book", lambda m: t(m.get("offhi"), lambda v: v >= -25, p0)),
                  ("Stronger than 70% of the market over a year", "book", lambda m: t(m["rank"], lambda v: v >= 70, lambda v: f"Stronger than {v:.0f}%"))],
    "druckenmiller": [("Sales growth speeding up from the quarter before", "ours", lambda m: t(m["qsales"] if m["qsales1"] is not None else None, lambda v: v > m["qsales1"], lambda v: f"{v:.0f}%, was {m['qsales1']:.0f}%")), ("More analysts raising this year's forecast than cutting it", "ours", lambda m: t(m["up"], lambda v: v > m["dn"], lambda v: f"{v} up, {m['dn']} down in 30 days")), ("Price above a rising 200-day average", "ours", lambda m: t(m.get("rise200"), lambda v: v and m["above"], lambda v: "Yes" if v and m["above"] else "No")),
                      ("Ahead of most of the market over a year", "ours", lambda m: t(m["rank"], lambda v: v >= 60, lambda v: f"Stronger than {v:.0f}%"))],
}


def pool(con, key):
    """Transport shares: everything the funds or their benchmark hold, plus every Nifty 500 company NSE files under a transport trade."""
    v = V.versus(con, key)
    ids = [r[3] for r in v["rows"]]
    names = set(V.SEG.values()) if re.search("transport", (v.get("bench") or {}).get("name") or "", re.I) else set()
    return ids + [i for i, s in V.segments(con).items() if s in names and i not in set(ids) and i in B.facts(con)]


def rank_of(d):
    """Percent of the group each one beats."""
    v = sorted(d.values())
    return {k: 100 * sum(y < x for y in v) / max(1, len(v) - 1) for k, x in d.items()}


def measure_all(con, ids):
    """isin -> measures, with each share's place among them all."""
    U, est = C.universe(con), {}
    for i in ids:
        s = (B.facts(con).get(i) or {}).get("symbol")
        if s:
            est[s] = (C.estimates(s) or {}).get("rows") or []
    M = {i: m for i in ids if (m := measures(con, i, U, est))}
    a, b = rank_of({i: m["roce"] for i, m in M.items() if m["roce"] is not None and not m["arm"]}), rank_of({i: m["ey"] for i, m in M.items() if m["ey"] is not None and not m["arm"]})
    both = rank_of({i: a[i] + b[i] for i in a if i in b})
    for i, m in M.items():
        m["rk_roce"], m["rk_ey"], m["rk_both"] = a.get(i), b.get(i), both.get(i)
    return M


def scores(con, key):
    def build():
        M = measure_all(con, pool(con, key))
        out = {}
        for i, m in M.items():
            d = {}
            for k in ORDER:
                r = [f(m) for _, _, f in RULES[k]]
                n, ok = sum(x[0] is not None for x in r), sum(x[0] is True for x in r)
                d[k] = [ok, n, r] if n >= math.ceil(.6 * len(r)) else [None, n, r]
            out[i] = d
        return out, M
    return B.mem(("lenses", key), build)


def styles(con, key):
    """The page: each investor, how every transport share does on the checks, and which fund's holdings look most like the style."""
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}

    def build():
        S, M = scores(con, key)
        v, f, sg = V.versus(con, key), B.facts(con), V.segments(con)
        ix = {r[3]: n for n, r in enumerate(v["rows"])}
        last = v["months"][-1]
        bw, mw = v["b"].get(last) or {}, v["w"][key].get(last) or {}
        rows = [{"isin": i, "symbol": (f.get(i) or {}).get("symbol"), "name": (f.get(i) or {}).get("name"), "seg": sg.get(i, "Other"), "b": round(bw.get(ix.get(i), 0), 2), "me": round(mw.get(ix.get(i), 0), 2), "last": M[i]["last"], "q": M[i]["q"], "s": {k: [d[0], d[1]] for k, d in S[i].items()}, "d": {k: [[a, b] for a, b in d[2]] for k, d in S[i].items()}} for i in S]
        rows.sort(key=lambda r: -(r["b"] or 0) - (r["me"] or 0) / 100)
        fit = {}
        for x in v["funds"]:
            if x["files"]:
                w = v["w"][x["key"]].get(last) or {}
                fit[x["key"]] = {k: mean_fit([(w.get(ix[i], 0), S[i][k]) for i in S if i in ix]) for k in ORDER}
        fit["b"] = {k: mean_fit([(bw.get(ix[i], 0), S[i][k]) for i in S if i in ix]) for k in ORDER}
        return {"found": True, "lenses": [{"id": k, **{a: L[k].get(a) for a in ("name", "kind", "line", "record", "rec_src", "rec_ok", "idea", "src")}, "rules": [[n, w] for n, w, _ in RULES[k]]} for k in ORDER], "rows": rows, "fit": fit, "month": T.month(last), "funds": [[x["key"], x["name"], x["me"]] for x in v["funds"] if x["files"]],
                "missing": len(pool(con, key)) - len(S), "src": [["Company accounts", "Screener tables, up to twelve years, restated by the company since", "outside"], ["Prices and averages", "NSE daily files", "filed"], ["Forecast changes", "Yahoo Finance analyst counts, last 30 days", "outside"], ["Rules", "Thresholds marked 'book' are the investor's own number. The others put our number on his principle", "ours"]]}
    return B.mem(("styles", key), build)


def mean_fit(rows):
    """Weighted share of checks passed by what a fund holds, over the part we can score. None when that part is under half."""
    a = [(w, d[0] / d[1]) for w, d in rows if d[0] is not None and w > 0]
    tot = sum(w for w, _ in a)
    return round(100 * sum(w * x for w, x in a) / tot) if tot >= 50 else None


WIDE = {"Flexi Cap", "Large & Mid Cap", "Mid Cap", "Small Cap", "Multi Cap", "Focused", "Value", "Contra", "ELSS", "Large Cap", "Dividend Yield"}


def best(con, key, n=20):
    """India's best diversified funds over ten years against their own benchmark, and what they own and changed in transport."""
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}

    def build():
        tb, b = P.tables(con), B.base(con)["schemes"]
        c = [(k, o) for k, o in tb["official"].items() if o.get("category") in WIDE and o.get("direct_10y") is not None and o.get("bench_10y") is not None and k in b and b[k]["live"] and not b[k]["passive"]]
        c.sort(key=lambda x: x[1]["bench_10y"] - x[1]["direct_10y"])
        top = c[:n]
        ids, f, sg, v = set(pool(con, key)), B.facts(con), V.segments(con), V.versus(con, key)
        ix = {r[3]: j for j, r in enumerate(v["rows"])}
        last = v["months"][-1]
        mine, bw = v["w"][key].get(last) or {}, v["b"].get(last) or {}
        F, who = [], {}
        for k, o in top:
            p1 = b[k]["last"]
            back = [p for p in sorted(b[k]["months"]) if p <= B.back(p1, 3)]
            p0_ = back[-1] if back else None
            pos, was = B.pos_of(con, k, p1) or {}, (B.pos_of(con, k, p0_) or {}) if p0_ else {}
            sf = B.split_factor(con, p0_, p1) if p0_ else {}
            hold = []
            for i in set(pos) | set(was):
                if i not in ids:
                    continue
                q0, q1 = was.get(i, (0, 0, 0))[2] * sf.get(i, 1), pos.get(i, (0, 0, 0))[2]
                if not q0 and not q1:
                    continue
                ch = None if not p0_ else "New" if not q0 else "Sold out" if not q1 else "Added" if q1 / q0 - 1 > .03 else "Cut" if q1 / q0 - 1 < -.03 else "Held"
                hold.append([i, round(pos.get(i, (0, 0, 0))[0], 2), ch])
                if ch or q1:
                    x = who.setdefault(i, {"own": 0, "New": 0, "Added": 0, "Cut": 0, "Sold out": 0, "Held": 0, "f": []})
                    x["own"] += bool(q1)
                    x[ch or "Held"] += 1
                    x["f"].append([len(F), round(pos.get(i, (0, 0, 0))[0], 2), ch])
            hold.sort(key=lambda x: -x[1])
            m = (tb["who"].get(k) or [])[:2]
            F.append({"key": k, "name": b[k]["name"], "house": b[k].get("house_name") or P.house_name(con, k.split("-")[1]), "cat": P.CAT(o["category"]), "r10": round(o["direct_10y"], 1), "b10": round(o["bench_10y"], 1), "r5": rnd(o.get("direct_5y")), "b5": rnd(o.get("bench_5y")), "size": round(o.get("aum_cr") or 0) or None, "who": [[w["name"], w["since"]] for w in m],
                      "month": T.month(p1), "from": T.month(p0_) if p0_ else None, "transport": round(sum(x[1] for x in hold), 1), "hold": [[f[i]["symbol"], f[i]["name"], w, c_, i] for i, w, c_ in hold[:12]]})
        rows = [{"isin": i, "symbol": f[i]["symbol"], "name": f[i]["name"], "seg": sg.get(i), "own": x["own"], "in": x["New"] + x["Added"], "out": x["Cut"] + x["Sold out"], "new": x["New"], "gone": x["Sold out"], "me": round(mine.get(ix.get(i), 0), 2), "b": round(bw.get(ix.get(i), 0), 2), "f": sorted(x["f"], key=lambda z: -z[1])} for i, x in who.items() if i in f]
        rows.sort(key=lambda r: (-r["own"], -r["in"]))
        o0 = next(iter(tb["official"].values()))
        return {"found": True, "funds": F, "rows": rows, "of": len(c), "on": T.day(o0["as_of"]), "n": len(F), "src": [["Ten-year returns", f"AMFI, direct plan, after costs, to {T.day(o0['as_of'])}, against the benchmark each fund prints", "filed"], ["Holdings and changes", "Each fund house's monthly portfolio file; share counts adjusted for splits, changes over three months", "filed"], ["Who runs it", "AMFI scheme documents. A manager who joined recently did not make the whole ten-year record", "filed"], ["Limit", "Funds that closed or merged in the ten years are not in AMFI's list, which flatters the average", "ours"]]}
    return B.mem(("bestfunds", key, n), build)


def rnd(x, n=1):
    return None if x is None else round(x, n)


def _selftest(con=None):
    assert set(ORDER) == set(L) == set(RULES) and t(None, None, None) == (None, "Not known") and rank_of({"a": 1, "b": 2, "c": 3}) == {"a": 0, "b": 50, "c": 100}
    con = con or sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    k = "s-uti-utitransportationandlogistics"
    s = styles(con, k)
    assert len(s["rows"]) >= 45 and all(r["s"][q][0] is None or 0 <= r["s"][q][0] <= r["s"][q][1] for r in s["rows"] for q in ORDER), len(s["rows"])
    b = best(con, k)
    assert b["n"] == 20 and all(x["r10"] > x["b10"] for x in b["funds"][:5]) and len(json.dumps(s)) < 500_000


if __name__ == "__main__":
    _selftest()
    print("investors self-test passed")
