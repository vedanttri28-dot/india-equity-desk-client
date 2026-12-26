"""Other websites worth a fund manager's time: one company's own page on each of them, and the public sites that publish transport, money and credit figures.

Links only. A figure that this desk reads from one of them is named on the Sources page with its date.
Every address was opened on 26 Dec 2026. Google Finance, NPCI and the Railways turn programs away and open only in a browser, so nothing is ever read from them.
"""
import json
import re
import sqlite3
import zlib
from pathlib import Path
from urllib.parse import quote

import boat as B
import notes as N

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "data/screener.db"
OWN = N.mark(Path(__file__))
q = lambda s: quote(s, safe="")
# name, address, what you get there that this desk does not show, or shows only in part
COMPANY = [
    ("Screener", lambda s, b: f"https://www.screener.in/company/{q(s)}/", "Ten years of accounts, ratios, shareholding and every filed document on one page."),
    ("NSE", lambda s, b: f"https://www.nseindia.com/get-quotes/equity?symbol={q(s)}", "The live price with buyers and sellers waiting, and every filing the hour it arrives."),
    ("BSE", lambda s, b: f"https://www.bseindia.com/stock-share-price/x/y/{b}/" if b else None, "The other exchange's filings. Useful when a report on the NSE is cut short, and for older papers."),
    ("Zerodha Markets", lambda s, b: f"https://zerodha.com/markets/stocks/NSE/{q(s)}/", "Sales split by product and by place, and a list of accounting checks passed and failed."),
    ("Trendlyne", lambda s, b: f"https://trendlyne.com/equity/{q(s)}/stock-page/", "The Piotroski score, and the quarter's return beside the Nifty 50 and beside its sector."),
    ("TradingView", lambda s, b: f"https://www.tradingview.com/symbols/NSE-{re.sub('[^A-Z0-9&]', '_', s)}/", "A full charting tool, the next results date, month-by-month habits and which funds that follow an index hold it."),
    ("Yahoo Finance", lambda s, b: f"https://finance.yahoo.com/quote/{q(s)}.NS/", "What analysts expect for sales and profit, and how past quarters came in against that. Brokers' estimates, not facts."),
    ("Chartink", lambda s, b: f"https://chartink.com/stocks/{q(s.lower())}.html", "A daily chart, and a screener where you write your own chart rule."),
    ("Google Finance", lambda s, b: f"https://www.google.com/finance/quote/{q(s)}:NSE", "A quick price chart with today's headlines, for a look on the phone."),
]
# group, [name, address, what it answers, how often it is refreshed]
OUTSIDE = [
    ("Vehicles sold", [
        ("VAHAN dashboard", "https://vahan.parivahan.gov.in/vahan4dashboard/", "Vehicles registered, by maker, state, fuel and month. The first place a gain or loss of market share shows.", "Daily"),
        ("FADA, the dealers' body", "https://www.fada.in/press-release-list.php", "Retail sales by kind of vehicle and by maker, with what dealers say about stock and enquiries.", "Early each month"),
        ("SIAM, the makers' body", "https://www.siam.in/statistics.aspx?mpgid=8&pgidtrail=9", "What factories sent to dealers. Set it beside FADA: when factories send more than dealers sell, stock is piling up.", "Monthly"),
        ("ACEA, European car makers", "https://www.acea.auto/nav/?content=press-releases", "New car registrations in Europe. It matters for parts exporters such as Motherson, Sona Comstar and Bharat Forge.", "Monthly")]),
    ("Freight, air, ports and roads", [
        ("E-way bills, GST statistics", "https://www.gst.gov.in/download/gststatistics", "How many goods movements were billed. A plain count of road freight, ahead of truckers' results.", "Monthly"),
        ("FASTag, NPCI", "https://www.npci.org.in/what-we-do/netc-fastag/product-statistics", "Toll payments by number and value. It opens in a browser only.", "Monthly"),
        ("Aviation regulator, DGCA", "https://www.dgca.gov.in/digigov-portal/", "Passengers carried, share of each airline, seats filled and flights on time. Look under Data and Statistics.", "Monthly"),
        ("Airports Authority", "https://aai.aero.in/traffic-news", "Passengers, flights and cargo at each airport, for GMR Airports and Adani Enterprises.", "Monthly"),
        ("Ministry of Ports and Shipping", "https://shipmin.gov.in/", "Cargo handled at the major ports, for Adani Ports, JSW Infrastructure and Container Corporation.", "Monthly"),
        ("Drewry World Container Index", "https://www.drewry.co.uk/supply-chain-advisors/world-container-index-assessed-by-drewry", "What it costs to ship a 40-foot container on eight main routes.", "Every Thursday")]),
    ("Fuel and materials", [
        ("Petroleum Planning and Analysis Cell", "https://ppac.gov.in/consumption/products-wise", "Diesel, petrol and jet fuel used in India. Diesel follows trucks; jet fuel follows flights.", "Monthly"),
        ("Rubber Board", "https://rubberboard.gov.in/public", "The day's price of natural rubber at Kottayam and Kochi, a large part of a tyre maker's cost.", "Daily"),
        ("Office of the Economic Adviser", "https://eaindustry.nic.in/", "Wholesale prices of single goods: steel, tyres, batteries, commercial vehicles.", "Monthly"),
        ("TRADESTAT, Commerce Ministry", "https://tradestat.commerce.gov.in/", "Exports and imports of any product by country, for example auto parts to the United States.", "Monthly")]),
    ("Who is buying and selling", [
        ("NSDL, foreign investors by sector", "https://www.fpi.nsdl.co.in/web/Reports/ReportsListing.aspx", "Money foreign funds put into and took out of each sector.", "Twice a month"),
        ("AMFI monthly report", "https://www.amfiindia.com/research-information/amfi-monthly", "New money into every kind of mutual fund, sector funds included.", "Monthly"),
        ("Insider trades, NSE", "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading", "What promoters and directors bought and sold in their own company.", "Daily"),
        ("Portfolio managers, SEBI", "https://www.sebi.gov.in/sebiweb/other/OtherAction.do?doPmr=yes", "Returns and size of every portfolio management house, for a look beyond mutual funds.", "Monthly")]),
    ("Rates, credit and the economy", [
        ("Reserve Bank data", "https://data.rbi.org.in/", "Rates, bank credit by industry, vehicle loans and the money supply, over decades.", "Weekly and monthly"),
        ("Crisil Ratings", "https://www.crisilratings.com/en/home/our-business/ratings/credit-ratings-list.html", "The reasons behind a credit rating. They often name customers, plans and debt due that a results call leaves out.", "When a rating is reviewed"),
        ("ICRA", "https://www.icra.in/", "Rating reasons, and monthly notes on tolls, airlines and vehicles.", "When a rating is reviewed"),
        ("CARE Ratings", "https://www.careratings.com/", "Rating reasons, strongest on smaller companies.", "When a rating is reviewed"),
        ("Press Information Bureau", "https://www.pib.gov.in/allRel.aspx", "Every ministry's own announcement, before the papers rewrite it.", "Daily")]),
]


def book(isin):
    """BSE code and own website, as printed on the company's Screener page."""
    if not BOOK.exists():
        return {}
    o = sqlite3.connect(f"file:{BOOK.as_posix()}?mode=ro", uri=True)
    r = o.execute("SELECT sym, url, body FROM book WHERE isin = ?", (isin,)).fetchone()
    o.close()
    return {**json.loads(zlib.decompress(r[2])), "sym": r[0], "url": r[1]} if r else {}


def company(con, isin):
    """One company's page on every site: name, address, what it is good for."""
    b = book(isin)
    s = b.get("sym") or (con.execute("SELECT alias FROM entity_alias WHERE isin = ? AND alias_type = 'nse_symbol'", (isin,)).fetchone() or [None])[0]
    if not s:
        return []
    out = [[n, b["url"] if n == "Screener" and b.get("url") else u(s, b.get("bse")), w] for n, u, w in COMPANY]
    if b.get("site"):
        out.append(["The company's own site", b["site"], "Presentations, plant lists and product news, often before the exchange has them."])
    return [x for x in out if x[1]]


def page(con, isin=None):
    return {"found": True, "groups": [[g, L] for g, L in OUTSIDE], "isin": isin, "name": N.person(isin, con) if isin else None, "links": company(con, isin) if isin else []}


def _selftest(con=None):
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    L = {n: u for n, u, _ in company(c, "INE101A01026")}
    assert L["NSE"].endswith("symbol=M%26M") and L["Chartink"].endswith("/m%26m.html") and L["TradingView"].endswith("NSE-M&M/") and L["BSE"].endswith("/500520/"), L
    assert company(c, "INE000000000") == [] and all(u.startswith("https://") for _, G in OUTSIDE for _, u, _, _ in G)


if __name__ == "__main__":
    _selftest()
    print("sites self-test passed")
