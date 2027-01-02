"""Markets page: live world quotes, one word in and everything on it out, what moves together, and plain sheets for Excel.

Descriptive only. Nothing here is a test, a call or an input to any other code, and nothing is written to the database.
Outside requests: Yahoo Finance quotes (delayed), Bing News and the publishers' own RSS feeds. The only thing sent out is the typed word or ticker.
Rules:
- An Indian index is measured against NSE's own last close, never the vendor's "previous close": on 2026-12-23 Yahoo's was two sessions old for the Nifty 50 (-0.8% shown, +0.2% true).
- An overseas market that closes after Mumbai is paired with the next NSE session, so no Indian move is matched with something nobody could know yet.
- Correlations go through core.stats.corr_pair, always with n, a noise band and a check on both halves of the window.
"""
import csv, html, io, json, math, re, sqlite3, sys, threading, time
import urllib.request
import zlib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, wait as wait_for
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (str(ROOT / "scripts"), str(ROOT / "dashboard")) if p not in sys.path]
import numpy as np                                                              # noqa: E402
import desk                                                                     # noqa: E402
import explore as E                                                             # noqa: E402
import today as T                                                               # noqa: E402
from core.sessions import closed_on                                             # noqa: E402
from core.stats import corr_pair                                                # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
SAVED, TABLE = ROOT / "data/cache/markets.json", ROOT / "data/cache/market_table.npz"
LIB = ROOT / "data/library.db"
UA = {"User-Agent": "Mozilla/5.0"}
# key: ticker, name, group, search words, closes after Mumbai?, moves in points?, decimals
M = {"NIFTY50": ("^NSEI", "Nifty 50", "India", "india market index nse", 0, 0, 0), "SENSEX": ("^BSESN", "Sensex", "India", "bse index", 0, 0, 0), "NIFTY500": ("^CRSLDX", "Nifty 500", "India", "broad market index", 0, 0, 0),
     "NIFTYBANK": ("^NSEBANK", "Nifty Bank", "India", "banknifty banks", 0, 0, 0), "INDIAVIX": ("^INDIAVIX", "India VIX", "India", "volatility fear nerves", 0, 0, 2),
     "SP500": ("^GSPC", "S&P 500", "Americas", "us stocks wall street america", 1, 0, 0), "NASDAQ": ("^IXIC", "Nasdaq", "Americas", "us tech stocks", 1, 0, 0), "DOW": ("^DJI", "Dow Jones", "Americas", "us stocks", 1, 0, 0),
     "US_VIX": ("^VIX", "US VIX", "Americas", "volatility fear nerves", 1, 0, 2), "BOVESPA": ("^BVSP", "Brazil", "Americas", "brazil", 1, 0, 0),
     "FTSE100": ("^FTSE", "FTSE 100", "Europe", "uk britain london", 1, 0, 0), "DAX": ("^GDAXI", "DAX", "Europe", "germany", 1, 0, 0), "CAC40": ("^FCHI", "CAC 40", "Europe", "france paris", 1, 0, 0), "STOXX50": ("^STOXX50E", "Euro Stoxx 50", "Europe", "europe eurozone", 1, 0, 0),
     "NIKKEI": ("^N225", "Nikkei 225", "Asia", "japan tokyo", 0, 0, 0), "HANGSENG": ("^HSI", "Hang Seng", "Asia", "hong kong china", 0, 0, 0), "SHANGHAI": ("000001.SS", "Shanghai", "Asia", "china", 0, 0, 0),
     "KOSPI": ("^KS11", "Kospi", "Asia", "korea seoul", 0, 0, 0), "TAIWAN": ("^TWII", "Taiwan", "Asia", "taiex chips semiconductors", 0, 0, 0), "ASX200": ("^AXJO", "Australia 200", "Asia", "asx sydney", 0, 0, 0),
     "USDINR": ("INR=X", "Dollar in rupees", "Currencies", "usd inr rupee currency forex", 1, 0, 2), "EURINR": ("EURINR=X", "Euro in rupees", "Currencies", "eur inr rupee", 1, 0, 2), "GBPINR": ("GBPINR=X", "Pound in rupees", "Currencies", "gbp inr rupee", 1, 0, 2),
     "DXY": ("DX-Y.NYB", "Dollar index", "Currencies", "dxy usd dollar", 1, 0, 2), "EURUSD": ("EURUSD=X", "Euro in dollars", "Currencies", "eur usd", 1, 0, 4), "USDJPY": ("JPY=X", "Dollar in yen", "Currencies", "yen jpy carry trade japan", 1, 0, 2), "USDCNY": ("CNY=X", "Dollar in yuan", "Currencies", "yuan cny renminbi china", 1, 0, 3),
     "BRENT_FUT": ("BZ=F", "Brent crude", "Energy", "oil crude petrol opec", 1, 0, 2), "WTI_FUT": ("CL=F", "US crude", "Energy", "oil crude wti", 1, 0, 2), "NATGAS_FUT": ("NG=F", "Natural gas", "Energy", "lng gas", 1, 0, 2), "GASOLINE_FUT": ("RB=F", "Petrol (US)", "Energy", "gasoline petrol", 1, 0, 2), "HEATINGOIL_FUT": ("HO=F", "Diesel (US)", "Energy", "heating oil diesel", 1, 0, 2),
     "GOLD_FUT": ("GC=F", "Gold", "Metals", "bullion jewellery", 1, 0, 0), "SILVER_FUT": ("SI=F", "Silver", "Metals", "bullion", 1, 0, 2), "COPPER_FUT": ("HG=F", "Copper", "Metals", "metal wire", 1, 0, 2), "ALUMINIUM_FUT": ("ALI=F", "Aluminium", "Metals", "aluminum metal", 1, 0, 0), "PLATINUM": ("PL=F", "Platinum", "Metals", "bullion", 1, 0, 0),
     "WHEAT_FUT": ("ZW=F", "Wheat", "Crops", "grain food", 1, 0, 0), "CORN_FUT": ("ZC=F", "Corn", "Crops", "maize grain food", 1, 0, 0), "SUGAR_FUT": ("SB=F", "Sugar", "Crops", "ethanol", 1, 0, 2), "COTTON_FUT": ("CT=F", "Cotton", "Crops", "textile yarn", 1, 0, 2), "COFFEE_FUT": ("KC=F", "Coffee", "Crops", "beans", 1, 0, 0), "SOYOIL": ("ZL=F", "Soybean oil", "Crops", "edible oil palm", 1, 0, 2),
     "IN10Y_YIELD": (None, "India 10-year yield", "Rates", "bond government g-sec gsec gilt rbi interest rates", 0, 1, 2),      # Reserve Bank of India, scripts/fetch_gsec.py; no Yahoo ticker
     "US10Y_YIELD": ("^TNX", "US 10-year yield", "Rates", "bond treasury fed interest rates", 1, 1, 2), "US5Y": ("^FVX", "US 5-year yield", "Rates", "bond treasury fed interest rates", 1, 1, 2), "US30Y": ("^TYX", "US 30-year yield", "Rates", "bond treasury interest rates", 1, 1, 2),
     "BTC": ("BTC-USD", "Bitcoin", "Crypto", "crypto btc", 1, 0, 0), "ETH": ("ETH-USD", "Ethereum", "Crypto", "crypto eth ether", 1, 0, 0)}
GROUPS = ["India", "Rates", "Currencies", "Energy", "Metals", "Asia", "Americas", "Europe", "Crops", "Crypto"]      # what an Indian fund manager looks at first comes first
NSE_NAME = {"NIFTY50": "Nifty 50", "NIFTY500": "Nifty 500", "NIFTYBANK": "Nifty Bank", "INDIAVIX": "India VIX"}      # measured against NSE's own close
# word -> driver key, for words that have no price of their own
DRIVER = {"BRENT_FUT": "brent", "WTI_FUT": "brent", "USDINR": "inr_usd", "US10Y_YIELD": "us10y", "IN10Y_YIELD": "repo", "US_VIX": "global_risk_off", "DXY": "dxy", "GOLD_FUT": "gold", "NATGAS_FUT": "natgas", "COPPER_FUT": "copper", "ALUMINIUM_FUT": "aluminium"}
SECTORS = ["Nifty Bank", "Nifty Private Bank", "Nifty PSU Bank", "Nifty Financial Services", "Nifty NBFC", "Nifty Insurance", "Nifty Capital Markets", "Nifty IT", "Nifty Telecommunications", "Nifty Pharma", "Nifty Healthcare Index", "Nifty Hospitals",
           "Nifty Auto", "Nifty FMCG", "Nifty Consumer Durables", "Nifty Retail", "Nifty Media", "Nifty Metal", "Nifty Oil & Gas", "Nifty Energy", "Nifty Power", "Nifty Chemicals", "Nifty Cement", "Nifty Realty", "Nifty Construction",
           "Nifty Capital Goods", "Nifty India Defence", "Nifty India Railways PSU", "Nifty Transportation & Logistics", "Nifty India Tourism", "Nifty Commodities", "Nifty India Consumption", "Nifty India Manufacturing", "Nifty PSE"]
SIZES = ["Nifty 50", "Nifty Next 50", "Nifty Midcap 150", "Nifty Smallcap 250", "Nifty Microcap 250"]
KEY = re.compile(r"(?:m:[A-Z0-9_]{2,16}|x:[A-Za-z0-9&/ ().:%-]{3,60}|s:IN[A-Z0-9]{10}|y:[A-Z0-9.^=-]{1,20})")
FEEDS = {"Economic Times": ["https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms"],
         "Mint": ["https://www.livemint.com/rss/markets", "https://www.livemint.com/rss/economy", "https://www.livemint.com/rss/companies"],
         "BusinessLine": ["https://www.thehindubusinessline.com/markets/feeder/default.rss", "https://www.thehindubusinessline.com/economy/feeder/default.rss"],
         "Business Standard": ["https://www.business-standard.com/rss/markets-106.rss", "https://www.business-standard.com/rss/economy-102.rss", "https://www.business-standard.com/rss/companies-101.rss"],
         "CNBC-TV18": ["https://www.cnbctv18.com/commonfeeds/v1/cne/rss/market.xml"], "CNBC": ["https://www.cnbc.com/id/20910258/device/rss/rss.html"], "BBC": ["https://feeds.bbci.co.uk/news/business/rss.xml"],
         "The Guardian": ["https://www.theguardian.com/uk/business/rss"], "Al Jazeera": ["https://www.aljazeera.com/xml/rss/all.xml"], "MarketWatch": ["https://feeds.content.dowjones.io/public/rss/mw_topstories"],
         "OilPrice": ["https://oilprice.com/rss/main"], "Financial Times": ["https://www.ft.com/markets?format=rss"], "New York Times": ["https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"],
         "Investing.com": ["https://www.investing.com/rss/news_11.rss"], "US Federal Reserve": ["https://www.federalreserve.gov/feeds/press_all.xml"]}
_ET, _BL, _BS = "https://economictimes.indiatimes.com/", "https://www.thehindubusinessline.com/{}/feeder/default.rss", "https://www.business-standard.com/rss/{}.rss"
TRADE = {"ET Infra": ["https://infra.economictimes.indiatimes.com/rss/" + x for x in ("ports-shipping", "aviation", "railways", "roads-highways", "logistics")],      # read only when someone searches a word; each answered on 24 Dec 2026
         "ET EnergyWorld": ["https://energy.economictimes.indiatimes.com/rss/oil-and-gas"], "ET Retail": ["https://retail.economictimes.indiatimes.com/rss/e-commerce"],
         "Economic Times": [_ET + x for x in ("industry/rssfeeds/13352306.cms", "industry/auto/rssfeeds/64829342.cms", "news/company/rssfeeds/2143429.cms", "industry/energy/rssfeeds/13358350.cms")],
         "BusinessLine": [_BL.format(x) for x in ("companies", "economy/logistics", "markets/commodities", "markets/stock-markets", "news")],
         "Business Standard": [_BS.format(x) for x in ("industry/auto-21701", "industry/aviation-21703", "industry-217", "markets/commodities-10608", "world-news-221")],
         "Mint": ["https://www.livemint.com/rss/industry", "https://www.livemint.com/rss/news"], "The Hindu": ["https://www.thehindu.com/business/Industry/feeder/default.rss", "https://www.thehindu.com/business/feeder/default.rss"],
         "Autocar Professional": ["https://www.autocarpro.in/rssfeeds/all"], "Rushlane": ["https://www.rushlane.com/feed"], "Electrive": ["https://www.electrive.com/feed/"], "The Loadstar": ["https://theloadstar.com/feed/"],
         "gCaptain": ["https://gcaptain.com/feed/"], "Splash247": ["https://splash247.com/feed/"], "Hellenic Shipping News": ["https://www.hellenicshippingnews.com/feed/"]}
BING = True                                                                    # off in the clients' copy: that feed is for personal reading only
_mem, _lock, _busy = {}, threading.RLock(), {}
POOL = ThreadPoolExecutor(16, thread_name_prefix="feeds")


def memo(key, ttl, fn):
    """Small time-limited store for outside answers, so a page left open never hammers a source."""
    with _lock:
        hit = _mem.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        gate = _busy.setdefault(key, threading.Lock())
    with gate:
        hit = _mem.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        v = fn()
        with _lock:
            if len(_mem) > 400:
                for k in sorted(_mem, key=lambda k: _mem[k][0])[:150]:
                    _mem.pop(k), _busy.pop(k, None)
            _mem[key] = (time.time() + ttl, v)
        return v


# ---------- live quotes ----------
def one_quote(tk, days="5d"):
    """Last price, the close before it and the line of the last session, for one Yahoo ticker. None when it does not answer."""
    import yfinance as yf
    try:
        t = yf.Ticker(tk)
        h = t.history(period=days, interval="15m", auto_adjust=False)
        m = t.history_metadata or {}
        c = h["Close"].dropna()
        if len(c) < 2:
            return None
        last, at = float(m.get("regularMarketPrice") or c.iloc[-1]), c.index[-1]
        rt = m.get("regularMarketTime")
        at = rt if hasattr(rt, "tzinfo") else at
        round_clock = m.get("instrumentType") in ("FUTURE", "CURRENCY", "CRYPTOCURRENCY")
        if round_clock:
            day = c[c.index > c.index[-1] - timedelta(hours=24)]
            prev = float(m.get("previousClose") or c.iloc[0])
        else:
            days_ = c.index.date
            day = c[days_ == days_[-1]]
            bar = c[days_ < days_[-1]]
            bar = float(bar.iloc[-1]) if len(bar) else None
            prev = float(m.get("previousClose") or bar or c.iloc[0])
            if bar and abs(prev / bar - 1) > 0.004:                            # the vendor's previous close is stale: use the last bar of the session before
                prev = bar
        pts = [round(float(v), 6) for v in day]
        if m.get("instrumentType") == "FUTURE":
            # Yahoo's headline quote can belong to next month's contract while its daily closes still follow this month's (Brent 88.22 against 90.80, gas 3.12 against 3.44 on 2026-12-24).
            # Price, day change and our stored history must come from one contract, so all of them use the daily series, which is also the one the papers quote.
            d = t.history(period="8d", interval="1d", auto_adjust=False)["Close"].dropna()
            if len(d) < 2:
                return None
            last, prev = float(d.iloc[-1]), float(d.iloc[-2])
            if abs(pts[-1] / last - 1) > 0.01:
                pts = [round(float(v), 6) for v in d]
        step = max(1, math.ceil(len(pts) / 48))
        return {"last": last, "prev": prev, "at": at.astimezone(IST).isoformat(timespec="minutes"), "line": pts[::step] + ([last] if (len(pts) - 1) % step or pts[-1] != last else []), "name": m.get("longName") or m.get("shortName") or tk}
    except Exception:                                                          # one market that does not answer must not empty the board
        return None


class Live:
    """World quotes. A page asking for them starts a refresh in the background and gets the newest set we have at once."""
    every = 150

    def __init__(self):
        self.q, self.at, self.busy, self.lock = {}, 0.0, False, threading.Lock()
        try:
            s = json.loads(SAVED.read_text(encoding="utf-8"))
            self.q, self.at = s["q"] if s.get("v") == 2 else {}, 0.0            # 2: futures on one contract since 2026-12-25
        except (OSError, ValueError, KeyError):
            pass

    def pull(self):
        try:
            with ThreadPoolExecutor(8) as p:
                got = dict(zip(M, p.map(lambda k: one_quote(M[k][0]) if M[k][0] else None, M)))
            got = {k: v for k, v in got.items() if v}
            if len(got) > len(M) // 3:
                self.q = {**self.q, **got}
                SAVED.parent.mkdir(exist_ok=True)
                tmp = SAVED.with_suffix(".tmp")
                tmp.write_text(json.dumps({"v": 2, "q": self.q}), encoding="utf-8")
                tmp.replace(SAVED)
            self.at = time.time()
        finally:
            self.busy = False

    def get(self, wait=False):
        with self.lock:
            due = time.time() - self.at > self.every and not self.busy
            if due:
                self.busy = True
        if due:
            th = threading.Thread(target=self.pull, daemon=True)
            th.start()
            if wait or not self.q:
                th.join(12)
        return self.q


LIVE = Live()


class Shares:
    """NSE prices of the shares on the page while a session is running and our own close is not in yet. Owner's PC only (LIVE is switched off in the clients' copy)."""

    def __init__(self):
        self.q, self.at, self.busy = {}, 0.0, False

    def pull(self, want):
        try:
            import yfinance as yf
            px = yf.download([s + ".NS" for s in want.values()], period="1d", interval="5m", progress=False, auto_adjust=False, threads=8, timeout=10)["Close"]
            for i, s in want.items():
                c = px[s + ".NS"].dropna() if s + ".NS" in px else ()
                if len(c):
                    self.q[i] = (float(c.iloc[-1]), c.index[-1].tz_convert(IST).isoformat(timespec="minutes"))
        except Exception as e:                                                 # no quotes: the page keeps the last close and says so
            print("share quotes:", type(e).__name__, flush=True)
        finally:
            self.busy, self.at = False, time.time()

    def get(self, con, syms):
        t, last = T.now(), con.execute("SELECT max(date) FROM price_daily WHERE kind = 'stock'").fetchone()[0]
        day = t.date().isoformat()
        if LIVE.every > 1e8 or last >= day or t.weekday() > 4 or t.hour * 60 + t.minute < 555 or closed_on(day):
            return {}
        want = {i: s for i, s in syms.items() if re.fullmatch(r"[A-Z0-9&-]{2,20}", s or "")}
        if not self.busy and want and (time.time() - self.at > 150 or set(want) - set(self.q) and time.time() - self.at > 20):
            self.busy = True
            th = threading.Thread(target=self.pull, args=(dict(list(want.items())[:120]),), daemon=True)
            th.start()
            if not self.q:
                th.join(6)
        out = {}
        for i in want:
            p = con.execute("SELECT close FROM price_daily WHERE entity = ? AND close > 0 ORDER BY date DESC LIMIT 1", (i,)).fetchone()
            if i in self.q and p and self.q[i][1][:10] == day and abs(self.q[i][0] / p[0] - 1) < .18:      # a larger gap is more likely a split we have not adjusted for
                out[i] = {"last": self.q[i][0], "prev": p[0], "at": self.q[i][1]}
        return out


SHARE = Shares()
shares = SHARE.get


def official_prev(con, name, on):
    """NSE's close of the session before `on`."""
    r = con.execute("SELECT close FROM index_daily WHERE index_name = ? AND date < ? ORDER BY date DESC LIMIT 1", (name, on)).fetchone()
    return r and r[0]


def change(k, last, prev):
    return None if last is None or not prev else round((last - prev) * 100, 1) if M.get(k, (0,) * 7)[5] else round((last / prev - 1) * 100, 2)


def world(con, wait=False):
    q, out = LIVE.get(wait), []
    for k, (tk, name, grp, _, _, pts, dp) in M.items():
        v = q.get(k)
        if v:
            prev = v["prev"]
            if k in NSE_NAME:
                prev = official_prev(con, NSE_NAME[k], v["at"][:10]) or prev
            out.append({"key": "m:" + k, "name": name, "group": grp, "last": round(v["last"], max(dp, 2) if v["last"] < 1000 else dp), "chg": change(k, v["last"], prev), "pts": bool(pts), "dp": dp, "at": v["at"], "line": v["line"], "prev": round(prev, 4)})
        else:                                                                  # no live answer: the last close we stored
            r = con.execute("SELECT date, close FROM price_daily WHERE entity = ? ORDER BY date DESC LIMIT 30", (k,)).fetchall()
            if len(r) > 1:
                out.append({"key": "m:" + k, "name": name, "group": grp, "last": round(r[0][1], 2), "chg": change(k, r[0][1], r[1][1]), "pts": bool(pts), "dp": dp, "at": r[0][0], "line": [x[1] for x in r[::-1]], "prev": round(r[1][1], 4), "old": True})
    return {"groups": GROUPS, "rows": out, "at": max((r["at"] for r in out), default=None), "note": "Prices from Yahoo Finance, up to 15 minutes late. Indian indices are measured against NSE's own last close. Yields move in hundredths of a point."}


# ---------- one series, wherever it comes from ----------
def ecb(con):
    return con.execute("SELECT period, value FROM macro_series WHERE series_id = 'ECB_USDINR' AND value IS NOT NULL ORDER BY period").fetchall()


def closes(con, key):
    """(dates, values, facts) of any key: m: a world market, x: an NSE index, s: a stock, y: any Yahoo ticker."""
    kind, k = key.split(":", 1)
    if kind == "s":
        r = con.execute("SELECT date, close FROM price_daily WHERE entity = ? AND close > 0 ORDER BY date", (k,)).fetchall()
        n = con.execute("SELECT e.name_current, coalesce(c.symbol, '') FROM entity e LEFT JOIN company_classification c USING (isin) WHERE e.isin = ?", (k,)).fetchone()
        f = {"name": n[0] if n else k, "late": 0, "pts": 0, "src": "NSE close through Yahoo, checked every week against NSE's own files", "india": 1}
    elif kind == "x":
        r = con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date", (k,)).fetchall()
        f = {"name": k, "late": 0, "pts": 0, "src": "NSE's daily index file", "india": 1}
    elif kind == "m" and k in M:
        tk, name, grp, _, late, pts, _ = M[k]
        f = {"name": name, "late": late, "pts": pts, "src": "Yahoo Finance daily close", "india": grp == "India" or k == "IN10Y_YIELD"}
        if k in NSE_NAME:
            r, f["src"] = con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date", (NSE_NAME[k],)).fetchall(), "NSE's daily index file"
        elif k == "USDINR":
            r, f["src"] = ecb(con), "European Central Bank daily rate"
        else:
            r = con.execute("SELECT date, close FROM price_daily WHERE entity = ? AND close > 0 ORDER BY date", (k,)).fetchall() or (far(tk) if tk else [])
            if k == "IN10Y_YIELD":
                f["src"] = "Reserve Bank of India; days between its figures worked out from NSE's 10-year bond index"
    elif kind == "y":
        r, late = far(k), not re.search(r"\.(NS|BO|T|HK|SS|SZ|KS|TW|AX|SI)$", k)
        f = {"name": far_name(k), "late": int(late), "pts": 0, "src": "Yahoo Finance daily close", "india": bool(re.search(r"\.(NS|BO)$", k))}
    else:
        r, f = [], {"name": k, "late": 0, "pts": 0, "src": "", "india": 0}
    d = {}
    for day, v in r:
        d[day] = v
    return list(d), list(d.values()), f


def far(tk):
    """Six years of daily closes for a ticker we do not store."""
    def pull():
        import yfinance as yf
        h = yf.Ticker(tk).history(period="6y", interval="1d", auto_adjust=False)["Close"].dropna()
        return [(i.date().isoformat(), float(v)) for i, v in h.items() if v > 0]
    try:
        return memo(("far", tk), 3600, pull)
    except Exception:
        return []


def far_name(tk):
    q = memo(("quote", tk), 300, lambda: one_quote(tk))
    return (q or {}).get("name") or tk


def board(con, keys):
    """The reader's own list: any mix of markets, indices, stocks and Yahoo tickers."""
    w = {r["key"]: r for r in world(con)["rows"]} if any(k.startswith("m:") for k in keys) else {}
    def one(k):
        if k in w:
            return w[k]
        if k.startswith("y:"):
            v = memo(("quote", k[2:]), 300, lambda: one_quote(k[2:]))
            return v and {"key": k, "name": v["name"], "group": "Yahoo", "last": round(v["last"], 2), "chg": round((v["last"] / v["prev"] - 1) * 100, 2), "pts": False, "dp": 2, "at": v["at"], "line": v["line"], "prev": v["prev"]}
        d, v, f = closes(con, k)
        return len(v) > 1 and {"key": k, "name": f["name"], "group": "Stock" if k[0] == "s" else "NSE index", "last": round(v[-1], 2), "chg": round((v[-1] / v[-2] - 1) * 100, 2), "pts": False, "dp": 2, "at": d[-1], "line": v[-30:], "prev": v[-2]}
    out = [one(k) for k in keys]
    return {"rows": [r for r in out if r], "missing": [k for k, r in zip(keys, out) if not r]}


SPAN = {"1m": 31, "3m": 92, "6m": 183, "1y": 366, "3y": 1096, "5y": 1827, "all": 40000}


def chart(con, keys, span):
    """Lines for one to four series. One day comes from the live feed; everything longer from stored closes."""
    out = []
    for k in keys:
        if span in ("1d", "5d"):
            tk = M[k[2:]][0] if k[:2] == "m:" else k[2:] if k[:2] == "y:" else None
            if k[:2] == "s:":
                s = con.execute("SELECT ticker FROM price_daily WHERE entity = ? ORDER BY date DESC LIMIT 1", (k[2:],)).fetchone()
                tk = s and s[0]
            r = memo(("bars", tk, span), 120, lambda tk=tk: bars(tk, span)) if tk else None
            if r:
                nm = M[k[2:]][1] if k[:2] == "m:" else closes(con, k)[2]["name"]
                prev = r["prev"]
                if k[:2] == "m:" and k[2:] in NSE_NAME:
                    prev = official_prev(con, NSE_NAME[k[2:]], r["points"][-1][0][:10]) or prev
                out.append({"key": k, "name": nm, "points": r["points"], "prev": prev if span == "1d" else None, "src": "Yahoo Finance, up to 15 minutes late"})
                continue
            if span == "1d":
                continue
        d, v, f = closes(con, k)
        cut = (T.now().date() - timedelta(days=SPAN.get(span, 366))).isoformat()
        p = [[a, b] for a, b in zip(d, v) if a >= cut]
        if len(p) > 1:
            out.append({"key": k, "name": f["name"], "points": p[::max(1, len(p) // 700)] if len(p) > 1400 else p, "prev": None, "src": f["src"]})
    return {"span": span, "series": out, "missing": [k for k in keys if k not in {o["key"] for o in out}]}


def bars(tk, span):
    import yfinance as yf
    try:
        t = yf.Ticker(tk)
        c = t.history(period="1d" if span == "1d" else "5d", interval="5m" if span == "1d" else "15m", auto_adjust=False)["Close"].dropna()
        m = t.history_metadata or {}
        p, rt, px = [[i.astimezone(IST).isoformat(timespec="minutes"), round(float(v), 4)] for i, v in c.items()], m.get("regularMarketTime"), m.get("regularMarketPrice")
        if hasattr(rt, "tzinfo") and px and rt > c.index[-1]:                  # NSE's official close is an average of the last half hour, not the last bar
            p.append([rt.astimezone(IST).isoformat(timespec="minutes"), round(float(px), 4)])
        return {"points": p, "prev": m.get("previousClose") or m.get("chartPreviousClose")} if len(c) > 1 else None
    except Exception:
        return None


# ---------- the Nifty 500 in one table ----------
def stamp(con):
    d = con.execute("SELECT max(date) FROM index_daily WHERE index_name = 'Nifty 500'").fetchone()[0]
    return d, con.execute("SELECT count(*), max(fetched_at) FROM price_daily WHERE entity = 'INE009A01021' AND date >= ?", (d,)).fetchone()


_frame = {}


def frame(con, now=False):
    """Closes of every stock, index and world market on the last 510 NSE sessions. A new session is built in the background (about 20 s) while readers keep the last table."""
    s = stamp(con)
    with _lock:
        if _frame.get("stamp") == s:
            return _frame["v"]
        gate = _busy.setdefault("frame", threading.Lock())
        if "v" in _frame and not now:
            if not gate.locked():
                threading.Thread(target=rebuild, daemon=True).start()
            return _frame["v"]
    with gate:
        if _frame.get("stamp") == s:
            return _frame["v"]
        tag = json.dumps([s, sorted(M), SECTORS, SIZES])
        try:                                                                   # a restart on the same day reads the table back instead of building it again
            with np.load(TABLE, allow_pickle=False) as z:
                if str(z["tag"]) == tag:
                    _frame.update(stamp=s, v=([str(d) for d in z["days"]], dict(zip((str(k) for k in z["keys"]), z["px"]))))
                    return _frame["v"]
        except (OSError, KeyError, ValueError):
            pass
        import pandas as pd
        from factor_returns import without_demergers
        days = [r[0] for r in con.execute("SELECT date FROM index_daily WHERE index_name = 'Nifty 500' ORDER BY date DESC LIMIT 510")][::-1]
        at, n = {d: i for i, d in enumerate(days)}, len(days)
        v = {}
        for e, d, c in con.execute("SELECT entity, date, close FROM price_daily WHERE +kind = 'stock' AND date >= ?", (days[0],)):
            i = at.get(d)
            if i is not None and c and c > 0:
                a = v.get(e)
                if a is None:
                    a = v[e] = np.full(n, np.nan)
                a[i] = c
        px = without_demergers(con, pd.DataFrame(v, index=days))      # a demerger is not a loss, so its ex-day counts as zero
        v = {"s:" + c: px[c].to_numpy(float) for c in px.columns}
        for name in {*SECTORS, *SIZES, *NSE_NAME.values()}:
            a = v["x:" + name] = np.full(n, np.nan)
            for d, c in con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND date >= ?", (name, days[0])):
                if d in at and c and c > 0:
                    a[at[d]] = c
        for k in M:
            if con.execute("SELECT 1 FROM price_daily WHERE entity = ? LIMIT 1", (k,)).fetchone() or k in NSE_NAME:
                d, c, f = closes(con, "m:" + k)
                v["m:" + k] = on_sessions(days, d, c, f["late"])
        tmp = TABLE.with_name("market_table.tmp.npz")
        np.savez_compressed(tmp, tag=tag, days=np.array(days), keys=np.array(list(v)), px=np.array(list(v.values())))
        tmp.replace(TABLE)
        _frame.update(stamp=s, v=(days, v))
        return _frame["v"]


def rebuild():
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True, timeout=30)
    try:
        frame(con, now=True)
    finally:
        con.close()


def on_sessions(days, d, v, late):
    """What this market's close was, as known at each NSE close. A session with no new close gets no value, so a holiday never counts as a zero move."""
    out, j, was = np.full(len(days), np.nan), -1, -1
    for i, day in enumerate(days):
        while j + 1 < len(d) and (d[j + 1] < day if late else d[j + 1] <= day):
            j += 1
        if j >= 0 and j != was:
            out[i] = v[j]
            was = j
    return out


def moves(a, pts):
    """Session-to-session moves; the move after a gap runs from the last known value."""
    ok = np.flatnonzero(~np.isnan(a))
    out = np.full(len(a), np.nan)
    if len(ok) > 1:
        x = a[ok]
        out[ok[1:]] = np.diff(x) * 100 if pts else np.diff(np.log(x)) * 100
    return out


def names(con):
    def pull():
        sec = desk.sectors(con)
        return {i: {"symbol": n["symbol"], "name": n["name"], "sector": sec.get(i, "Not classified"), "mcap": n["cr"]} for i, n in T.names(con).items()}
    return E.cached("mk_names", 3600, pull)


def ret(a, k):
    ok = a[~np.isnan(a)]
    return None if len(ok) <= k or np.isnan(a[-1]) else round((ok[-1] / ok[-1 - k] - 1) * 100, 2)


def heat(con):
    """Every Nifty 500 stock: size, sector and move over four spans, for the map and the movers."""
    days, v = frame(con)
    nm, val = names(con), {r[0]: r[1:] for r in con.execute("SELECT isin, pe, roe FROM valuation_snapshot")}
    rows = []
    for k, a in v.items():
        if k[:2] != "s:" or k[2:] not in nm:
            continue
        i, n = k[2:], nm[k[2:]]
        pe, roe = val.get(i, (None, None))
        rows.append({"isin": i, "symbol": n["symbol"], "name": n["name"], "sector": n["sector"], "mcap": round(n["mcap"]), "d1": ret(a, 1), "w1": ret(a, 5), "m1": ret(a, 21), "y1": ret(a, 250),
                     "pe": pe and round(pe, 1), "roe": roe and round(roe, 1), "last": None if np.isnan(a[-1]) else round(float(a[-1]), 2)})
    rows.sort(key=lambda r: -r["mcap"])
    return {"asof": days[-1], "rows": rows}


def pulse(con):
    """How many stocks take part, foreign and domestic money, NSE sector indices and dates ahead."""
    days, v = frame(con)
    A = np.array([a for k, a in v.items() if k[:2] == "s:"])
    up, down, hi, lo, over = [], [], [], [], []
    for i in range(len(days) - 60, len(days)):
        d = A[:, i] - A[:, i - 1]
        w = A[:, max(0, i - 250):i + 1]
        ok = (~np.isnan(w)).sum(1) > 200
        with np.errstate(all="ignore"):
            up.append(int((d > 0).sum())), down.append(int((d < 0).sum()))
            hi.append(int((A[ok, i] >= np.nanmax(w[ok], 1)).sum())), lo.append(int((A[ok, i] <= np.nanmin(w[ok], 1)).sum()))
            m = np.nanmean(A[:, i - 49:i + 1], 1)
            over.append(round(100 * float((A[:, i] > m).sum()) / max(1, int((~np.isnan(A[:, i])).sum())), 1))
    flow = {}
    for sid, p, x in con.execute("SELECT series_id, period, value FROM macro_series WHERE series_id IN ('FII_NET_CASH', 'DII_NET_CASH') ORDER BY period"):
        flow.setdefault(p, {})[sid[:3]] = x
    live = {}
    snap = con.execute("SELECT max(nse_timestamp) FROM market_snapshot").fetchone()[0]
    if snap and snap[:10] > days[-1]:                                          # during the day NSE's own 5-minute file is newer than the last close
        live = {n.lower(): (l, c) for n, l, c in con.execute("SELECT index_name, last, pct_change FROM market_snapshot WHERE nse_timestamp = ?", (snap,))}
    pe = dict(con.execute("SELECT index_name, pe FROM index_daily WHERE date = ?", (days[-1],)))
    sec = []
    for n in SIZES + SECTORS:
        a = v.get("x:" + n)
        if a is None or np.isnan(a[-1]):
            continue
        l = live.get(n.lower())
        sec.append({"key": "x:" + n, "name": n.replace("Nifty India ", "").replace("Nifty ", "") if n in SECTORS else n, "size": n in SIZES, "last": l[0] if l else round(float(a[-1]), 1), "d1": l[1] if l else ret(a, 1), "w1": ret(a, 5), "m1": ret(a, 21), "y1": ret(a, 250), "pe": pe.get(n),
                    "line": [round(float(x), 1) for x in a[-30:] if not np.isnan(x)]})
    ahead = [{"on": d, "symbol": s, "text": T.clean(x or k)[:120], "isin": i} for d, s, k, x, i in con.execute(
        "SELECT event_date, symbol, kind, description, isin FROM catalyst_calendar WHERE event_date >= ? AND isin IN (SELECT isin FROM entity) GROUP BY event_date, symbol, kind ORDER BY event_date LIMIT 14", (T.now().date().isoformat(),))]
    return {"asof": days[-1], "live": snap if live else None, "days": days[-60:], "up": up, "down": down, "high": hi, "low": lo, "over50": over,
            "flows": [{"on": d, "fii": f.get("FII"), "dii": f.get("DII")} for d, f in list(flow.items())[-20:]], "sectors": sec, "ahead": ahead}


# ---------- what moves together ----------
def user_series(text):
    """'2026-01-02:101.5,2026-01-05:102' -> dates and values. From a file the reader imported; used for this answer and not stored."""
    out = {}
    for p in text.split(","):
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}):(-?\d{1,12}(?:\.\d{1,6})?)", p)
        if not m:
            raise ValueError("The imported column must be a date and a number on each row.")
        out[m[1]] = float(m[2])
    if not 60 <= len(out) <= 1500:
        raise ValueError("The imported column needs between 60 and 1,500 dated numbers.")
    return sorted(out), [out[d] for d in sorted(out)]


def tight(n, tests=1):
    """How large a correlation pure chance reaches 19 times in 20, for one pair or for the largest of many."""
    from statistics import NormalDist
    return round(math.tanh(NormalDist().inv_cdf(1 - 0.025 / tests) / math.sqrt(max(4, n) - 3)), 2)


def comove(con, key, win=250, net=False, user=None):
    days, v = frame(con)
    if user:
        d, c = user
        f = {"name": "Your column", "late": 0, "pts": int(min(c) <= 0), "india": 0, "src": "Imported file"}
        base = on_sessions(days, d, c, 0)
    else:
        d, c, f = closes(con, key)
        base = v.get(key) if key in v else on_sessions(days, d, c, f["late"])
    if len(c) < 60:
        return {"found": False, "error": "This one has too little price history to compare."}
    pts = lambda k: k[:2] == "m:" and M[k[2:]][5]
    x0 = moves(base, f["pts"])[-win:]
    mk = moves(v["x:Nifty 500"], 0)[-win:]
    e = np.zeros(win)

    def clean(y):
        """Take out the part that simply follows the Nifty 500."""
        ok = ~(np.isnan(y) | np.isnan(mk))
        if ok.sum() < 40:
            return y
        b = np.cov(y[ok], mk[ok])[0, 1] / np.var(mk[ok], ddof=1)
        return y - b * mk
    x = clean(x0) if net else x0
    own = {}
    if not user and not f["india"]:                                            # two overseas markets are compared on their own calendar, not Mumbai's
        i = {a: j for j, a in enumerate(d)}
        own = {"d": d[-win - 1:], "x": dict(zip(d[-win:], moves(np.array(c, float), f["pts"])[-win:])), "i": i}
    half, out = win // 2, {"stocks": [], "sectors": [], "world": []}
    nm, tests = names(con), 0
    for k, a in v.items():
        if k == key or k in ("x:" + NSE_NAME.get(key[2:], "-"),) and key[:2] == "m:":
            continue
        if k[:2] == "x:" and k[2:] not in SECTORS + SIZES:
            continue
        if k[:2] == "m:" and (k[2:] in NSE_NAME or k == "m:SENSEX"):
            continue
        grp = {"s": "stocks", "x": "sectors", "m": "world"}[k[0]]
        if grp == "world" and own:
            d2, c2, f2 = closes(con, k)
            y2 = dict(zip(d2, moves(np.array(c2, float), f2["pts"])))
            both = [t for t in own["x"] if t in y2]
            xx, y = np.array([own["x"][t] for t in both]), np.array([y2[t] for t in both])
            if len(both) < 60:
                continue
        else:
            xx, y = x, moves(a, pts(k))[-win:]
            if net:
                y = clean(y)
        r = corr_pair(y, xx, np.zeros(len(y)))
        if r["pooled"] is None or r["n_obs"] < 60:
            continue
        tests += 1
        h = len(y) // 2
        r1, r2 = (None, None) if abs(r["pooled"]) < tight(r["n_obs"]) else (corr_pair(y[s], xx[s], np.zeros(len(y[s])))["pooled"] for s in (slice(0, h), slice(h, None)))
        ok = ~(np.isnan(y) | np.isnan(xx))
        slope = r["pooled"] * float(np.std(y[ok]) / (np.std(xx[ok]) or 1))
        row = {"key": k, "name": nm[k[2:]]["name"] if grp == "stocks" and k[2:] in nm else M[k[2:]][1] if grp == "world" else k[2:], "r": round(r["pooled"], 2), "n": r["n_obs"], "first": None if r1 is None else round(r1, 2), "second": None if r2 is None else round(r2, 2), "move": round(slope, 2)}
        if grp == "stocks" and k[2:] in nm:
            row |= {"symbol": nm[k[2:]]["symbol"], "sector": nm[k[2:]]["sector"]}
        row["held"] = bool(r1 is not None and r2 is not None and r1 * r2 > 0 and min(abs(r1), abs(r2)) > tight(r["n_obs"] // 2))
        out[grp].append(row)
    for g in out:
        out[g].sort(key=lambda r: -r["r"])
    n = int((~np.isnan(x0)).sum())
    many = tight(n, max(1, tests))
    strong = sum(abs(r["r"]) >= many and r["held"] for g in out.values() for r in g)
    note = f"Daily moves over the last {n} matched sessions. Across {tests} comparisons, chance alone would reach about {many:.2f} somewhere, so read anything smaller as nothing. {strong} are larger than that and pointed the same way in both halves of the period."
    if f["late"] and not user:
        note += f" {f['name']} closes after Mumbai, so each Indian move is compared with the close known that morning."
    return {"found": True, "key": key, "name": f["name"], "net": net, "win": win, "n": n, "one": tight(n), "many": many, "tests": tests, "strong": strong, "note": note,
            "caution": "Moving together is not a cause and not a forecast. This is a description of the past, not one of our registered tests.", "unit": "0.01 point" if f["pts"] else "1%", **out}


def pair(con, a, b, span="1y"):
    """Two series from the same start, how closely they moved in each stretch of 60 sessions, and every matched day."""
    da, va, fa = closes(con, a)
    db, vb, fb = closes(con, b)
    if len(va) < 60 or len(vb) < 60:
        return {"found": False, "error": "One of the two has too little price history."}
    if fa["india"] != fb["india"]:                                             # put both on Mumbai's calendar
        days = [r[0] for r in con.execute("SELECT date FROM index_daily WHERE index_name = 'Nifty 500' ORDER BY date")]
        A, B = on_sessions(days, da, va, fa["late"]), on_sessions(days, db, vb, fb["late"])
    else:
        days = sorted(set(da) & set(db))
        ia, ib = dict(zip(da, va)), dict(zip(db, vb))
        A, B = np.array([ia[d] for d in days], float), np.array([ib[d] for d in days], float)
    cut = (T.now().date() - timedelta(days=SPAN.get(span, 366) + 90)).isoformat()
    s = next((i for i, d in enumerate(days) if d >= cut), 0)
    days, A, B = days[s:], A[s:], B[s:]
    ra, rb = moves(A, fa["pts"]), moves(B, fb["pts"])
    start = (T.now().date() - timedelta(days=SPAN.get(span, 366))).isoformat()
    step, roll = 1 if len(days) < 420 else 5, []
    for i in range(60, len(days), step):
        r = corr_pair(rb[i - 59:i + 1], ra[i - 59:i + 1], np.zeros(60))
        if r["pooled"] is not None and r["n_obs"] >= 40 and days[i] >= start:
            roll.append([days[i], round(r["pooled"], 2)])
    keep = [i for i, d in enumerate(days) if d >= start and not np.isnan(A[i]) and not np.isnan(B[i])]
    if len(keep) < 20:
        return {"found": False, "error": "The two share too few dates."}
    all_ = corr_pair(rb[keep], ra[keep], np.zeros(len(keep)))
    a0, b0 = A[keep[0]], B[keep[0]]
    thin = max(1, len(keep) // 700)
    dots = [[days[i], round(float(ra[i]), 2), round(float(rb[i]), 2)] for i in keep if not (np.isnan(ra[i]) or np.isnan(rb[i]))]
    return {"found": True, "a": {"key": a, "name": fa["name"]}, "b": {"key": b, "name": fb["name"]}, "span": span, "r": all_["pooled"] and round(all_["pooled"], 2), "n": all_["n_obs"], "noise": tight(all_["n_obs"]),
            "line": [[days[i], round(float(A[i] / a0 * 100), 2), round(float(B[i] / b0 * 100), 2)] for i in keep[::thin]], "roll": roll, "dots": dots[-500:], "pts": [bool(fa["pts"]), bool(fb["pts"])]}


# ---------- a word: what it matches, who writes about it, who talks about it ----------
def find(con, q):
    """Markets, indices, stocks and drivers that match the words, best first. `main` is the one whose price is charted."""
    s = " ".join(re.findall(r"[a-z0-9&.^=-]+", q.lower()))
    if not s:
        return {"q": q, "hits": [], "main": None, "driver": None}
    ws, hits = s.split(), []

    def rank(name, words="", sym=""):
        n, a = name.lower(), f"{name} {words}".lower()
        if s == n or sym and (q.strip() == sym or s == sym.lower() and s.startswith("^")):
            return 0
        if s == sym.lower():                                                   # 'oil' means crude before the company whose ticker is OIL; typed in capitals it means the company
            return 2.5
        if n.startswith(s) or sym and sym.lower().startswith(s) and len(s) > 2:
            return 1
        if s in words.lower().split():
            return 2
        toks = re.findall(r"[a-z0-9&]+", a) + a.split()                            # a.split() keeps '10-year' whole
        return 3 if all(any(t.startswith(w) for t in toks) for w in ws) else 9
    for k, (tk, name, grp, words, *_) in M.items():
        r = rank(name, words, tk or "")
        if r < 9:
            hits.append((r, 0, {"key": "m:" + k, "name": name, "kind": grp}))
    for n in SECTORS + SIZES:
        r = rank(n, n.replace("Nifty India ", "").replace("Nifty ", ""))
        if r < 9 and ("m:" + n.upper().replace(" ", "")) not in {h[2]["key"] for h in hits}:
            hits.append((max(r, 1), 1, {"key": "x:" + n, "name": n, "kind": "NSE index"}))
    for i, n in names(con).items():
        r = rank(n["name"], "", n["symbol"])
        if r < 9:
            hits.append((r + (0.5 if r else 0), 2 - min(1, n["mcap"] / 3e6), {"key": "s:" + i, "name": n["name"], "kind": n["symbol"], "isin": i}))
    hits.sort(key=lambda h: h[:2])
    drv = next((k for k, (n, w) in E.D.items() if s == n.lower() or s in w.split() or all(x in f"{n} {w}".lower().split() for x in ws)), None)
    top = [h[2] for h in hits[:14]]
    main = top[0] if top else None
    if main and main["key"][:2] == "m:":
        drv = DRIVER.get(main["key"][2:], drv)
    if drv and not (main and hits[0][0] <= 1):                                 # 'rbi', 'monsoon': a driver with no price of its own
        price = next((k for k, d in DRIVER.items() if d == drv), None)
        main = {"key": "m:" + price, "name": M[price][1], "kind": M[price][2]} if price else (main if hits and hits[0][0] <= 2 else None)
    return {"q": q, "hits": top, "main": main, "driver": drv and {"key": drv, "name": E.D[drv][0]}}


def lookup(q):
    """Any other ticker in the world, from Yahoo's own search."""
    def pull():
        import yfinance as yf
        r = yf.Search(q, max_results=8, news_count=0, enable_fuzzy_query=False)
        return [{"key": "y:" + x["symbol"], "name": x.get("longname") or x.get("shortname") or x["symbol"], "kind": f"{(x.get('typeDisp') or x.get('quoteType') or '').capitalize()}, {x.get('exchDisp') or x.get('exchange') or ''}".strip(", ")} for x in r.quotes if KEY.fullmatch("y:" + str(x.get("symbol", "")))]
    try:
        return {"rows": memo(("look", q.lower()), 3600, pull)}
    except Exception:
        return {"rows": [], "error": "Yahoo did not answer. Try again in a minute."}


def strip(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).split())


def when(s):
    try:
        t = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            t = datetime.fromisoformat(s.strip())
        except (AttributeError, ValueError):
            return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(IST).isoformat(timespec="minutes")


def named(s):
    """Is this from or about the one house this site leaves out?"""
    w = re.findall("[a-z]+", s.lower())
    t = "".join(w)
    return any(zlib.crc32(t[i:i + 9].encode()) in (2679495976, 1351163901) for i in range(len(t) - 8)) or any(zlib.crc32((a[-2:] + " " + b).encode()) in (543344563, 4226980048) for a, b in zip(w, w[1:]))


def feed(url, source=None, ttl=300):
    """One RSS feed as plain rows. A feed that fails gives nothing and is tried again later."""
    def pull():
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=8) as r:
            raw = r.read(3_000_000)
        out = []
        for i in ET.fromstring(raw).iter("item"):
            g = lambda t: next((c.text for c in i if c.tag.split("}")[-1].lower() == t), None)
            link = (g("link") or "").strip()
            u = urlparse(link)
            if u.netloc.endswith("bing.com") and "url" in parse_qs(u.query):   # Bing wraps the publisher's own link
                link = parse_qs(u.query)["url"][0]
            title = strip(g("title"))
            if title and re.match(r"https?://", link) and not named(f"{title} {link} {g('description') or ''} {g('source') or ''}"):      # no House Q calls, from any source
                out.append({"headline": title[:300], "url": link, "source": source or strip(g("source")) or urlparse(link).netloc.removeprefix("www."), "at": when(g("pubdate") or ""), "more": strip(g("description"))[:220]})
        return out
    try:
        return memo(("feed", url), ttl, pull)
    except Exception:
        with _lock:
            _mem[("feed", url)] = (time.time() + 60, [])
        return []


def wire(con, q):
    """Every article we can reach for the words, newest first: Bing News, the publishers' own feeds, and the filings and press we store."""
    ws = [w for w in re.findall(r"[a-z0-9&]+", q.lower()) if len(w) > 1] or [q.lower()]
    pats = [re.compile(rf"\b{re.escape(w)}" + (r"(e?s)?\b" if len(w) < 5 else ""), re.I) for w in ws]      # a short word must stand alone: "port" is not "portal"
    hit = lambda t: all(p.search(t) for p in pats)
    e = quote_plus(q)
    bing = [f"https://www.bing.com/news/search?q={e}&format=rss&mkt=en-IN", f"https://www.bing.com/news/search?q={e}&format=rss&mkt=en-IN&first=11", f"https://www.bing.com/news/search?q={e}&format=rss&mkt=en-US",
            f"https://www.bing.com/news/search?q={e}&format=rss&mkt=en-IN&qft=sortbydate%3d%221%22", f"https://www.bing.com/news/search?q={e}+india+stocks&format=rss&mkt=en-IN"] if BING else []
    jobs = [(u, None, 240) for u in bing] + [(u, n, 300) for n, us in FEEDS.items() for u in us] + [(u, n, 900) for n, us in TRADE.items() for u in us]
    todo, t0 = [POOL.submit(feed, *j) for j in jobs], time.time()               # they load while our own filings are read; a slow site finishes in the background and is there on the next call
    like = " AND ".join("' ' || n.headline LIKE ? ESCAPE '!'" for _ in ws)
    args = ["% " + re.sub(r"([%_!])", r"!\1", w) + "%" for w in ws]
    isin = next((h["isin"] for h in find(con, q)["hits"][:1] if h.get("isin")), None)
    since = (T.now() - timedelta(days=400)).isoformat()
    ours = con.execute(f"SELECT n.headline, n.source_url, n.source, n.announced_at, n.isin FROM news_item n WHERE n.announced_at >= ? AND NOT (n.source_type = 'press' AND (n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%')) AND ({like}{' OR n.isin = ?' if isin else ''}) ORDER BY n.announced_at DESC LIMIT 120", (since, *args, *([isin] if isin else []))).fetchall()
    nm = names(con)
    wait_for(todo, timeout=max(0.3, 2.6 - (time.time() - t0)))
    if sum(hit(r["headline"]) for f in todo if f.done() for r in f.result()) < 12:            # few articles so far: give the slower publishers their chance
        wait_for(todo, timeout=2.5)
    got = [f.result() if f.done() else [] for f in todo]
    late = sum(not f.done() for f in todo)
    rows = [{**r, "from": "World press"} for g in got[:len(bing)] for r in g] + [{**r, "from": "Publisher feed"} for g in got[len(bing):] for r in g if hit(f"{r['headline']} {r['more']}")]
    rows += [{"headline": strip(h)[:300], "url": u if re.match(r"https?://", u or "") else None, "source": (nm[i]["symbol"] + ", " if i in nm else "") + ("NSE filing" if s.startswith("NSE") else s), "at": a, "more": "", "from": "Filing" if s.startswith("NSE") else "Regulator" if s.startswith(("RBI", "SEBI")) else "Indian press", "isin": i} for h, u, s, a, i in ours if i == isin and i or hit(strip(h))]
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: (r["at"] or "", r["from"] == "World press"), reverse=True):
        k = re.sub(r"[^a-z0-9]+", "", r["headline"].lower())[:70] + (r.get("isin") or "" if r["from"] == "Filing" else "")
        if k not in seen:
            seen.add(k)
            out.append(r)
    for r in out:
        r["biz"] = r["from"] in ("Filing", "Regulator", "Indian press") or len(set(m.group(0).lower() for m in BIZ.finditer(r["headline"] + " " + r["more"])) - set(ws)) > 1
    answered = sum(bool(g) for g in got)
    return {"q": q, "rows": out[:260], "n": len(out), "biz": sum(r["biz"] for r in out), "answered": answered, "asked": len(jobs), "late": late, "at": T.now().isoformat(timespec="minutes"),
            "links": [["Google News", f"https://news.google.com/search?q={e}&hl=en-IN&gl=IN&ceid=IN:en"], ["Reuters", f"https://www.reuters.com/site-search/?query={e}"], ["X", f"https://x.com/search?q={e}&f=live"], ["YouTube", f"https://www.youtube.com/results?search_query={e}&sp=CAI%253D"]]}


BIZ = re.compile(r"price|market|stock|share|invest|broker|fund|trad(e|ing)|tariff|export|import|supply|demand|output|futures|commodit|metal|\bmin(e|es|er|ers|ing)\b|profit|revenue|earning|results|quarter|crore|lakh|billion|million|rupee|dollar|currenc|econom|inflation|\brate|yield|bond|\brbi\b|\bfed\b|central bank|\bbank|ipo\b|merger|acqui|stake|deal|order|plant|factory|project|rally|surge|slump|fall|rise|gain|drop|forecast|target|outlook|analyst|sensex|nifty|\bgst\b|budget|sebi|company|companies|industr|sector|smelter|refiner|shuts?\b|halt|strike|crisis|polic|reliance|minister|oil|gas|power|energy", re.I)
_lib = {}


def talk(con, q):
    """Which companies use the words in earnings calls and annual reports, and how that changed from quarter to quarter."""
    ws = re.findall(r"[a-z0-9]+", q.lower())
    if not ws or not LIB.exists():
        return {"found": False, "error": "The library of calls and reports is not built yet."}
    l = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True, timeout=10)
    try:
        ids = [r[0] for r in l.execute("SELECT rowid FROM page WHERE page MATCH ? LIMIT 9001", (" ".join(f'"{w}"' for w in ws),))]
        if len(ids) > 9000:
            return {"found": False, "error": "That word is on too many pages to tell companies apart. Try something narrower."}
        docs = {}
        m = _lib.get(LIB.stat().st_mtime_ns)
        if m:
            for i in ids:
                docs[m[i]] = docs.get(m[i], 0) + 1
        else:
            for s in range(0, len(ids), 500):
                b = ids[s:s + 500]
                for (d,) in l.execute(f"SELECT doc_id FROM page WHERE rowid IN ({','.join('?' * len(b))})", b):
                    docs[d] = docs.get(d, 0) + 1
        meta = {d: (i, s, k, a) for d, i, s, k, a in l.execute("SELECT doc_id, isin, symbol, kind, announced_at FROM doc")}
    finally:
        l.close()
    qtr = lambda a: f"{a[:4]}-Q{(int(a[5:7]) + 2) // 3}"
    co, hit, tot = {}, {}, {}
    for d, (i, s, k, a) in meta.items():
        n = docs.get(d, 0)
        if n and i:
            c = co.setdefault(i, {"isin": i, "symbol": s, "pages": 0, "last": ""})
            c["pages"] += n
            c["last"] = max(c["last"], (a or "")[:10])
        if k == "call" and a:
            tot[qtr(a)] = tot.get(qtr(a), 0) + 1
            hit[qtr(a)] = hit.get(qtr(a), 0) + bool(n)
    nm = names(con)
    top = sorted(co.values(), key=lambda c: -c["pages"])[:16]
    for c in top:
        c["name"] = nm.get(c["isin"], {}).get("name", c["symbol"])
    trend = [{"q": k, "share": round(100 * hit.get(k, 0) / tot[k], 1), "calls": tot[k]} for k in sorted(tot) if tot[k] >= 20][-10:]
    return {"found": bool(top), "error": None if top else "No call or annual report on file uses those words together on one page.", "companies": len(co), "pages": len(ids), "top": top, "trend": trend}


# ---------- sheets for Excel ----------
def sheet(con, name, key="", q=""):
    """Rows (header first) for the live links and the workbook. Every sheet says when its figures are from."""
    if name == "markets":
        return [["Market", "Group", "Last", "Change % (yields: hundredths of a point)", "Previous close", "Time (IST)"]] + [[r["name"], r["group"], r["last"], r["chg"], r["prev"], r["at"].replace("T", " ")[:16]] for r in world(con, wait=True)["rows"]]
    if name == "stocks":
        h = heat(con)
        return [["Symbol", "Name", "Sector", "Market value, crore", "Close", "1 day %", "1 week %", "1 month %", "1 year %", "P/E", "Return on equity %", "ISIN", "As of"]] + [[r["symbol"], r["name"], r["sector"], r["mcap"], r["last"], r["d1"], r["w1"], r["m1"], r["y1"], r["pe"], r["roe"], r["isin"], h["asof"]] for r in h["rows"]]
    if name == "sectors":
        p = pulse(con)
        return [["Index", "Last", "1 day %", "1 week %", "1 month %", "1 year %", "P/E", "As of"]] + [[r["name"], r["last"], r["d1"], r["w1"], r["m1"], r["y1"], r["pe"], p["live"] or p["asof"]] for r in p["sectors"]]
    if name == "flows":
        return [["Date", "Foreign funds, crore", "Domestic funds, crore"]] + [[f["on"], f["fii"], f["dii"]] for f in pulse(con)["flows"]]
    if name == "together":
        c = comove(con, key)
        if not c["found"]:
            raise ValueError(c["error"])
        return [["Moves with " + c["name"], "Kind", "Correlation", "First half", "Second half", "Same in both halves", "Sessions", f"Move for {c['unit']}"]] + [[r.get("symbol") or r["name"], g.capitalize(), r["r"], r["first"], r["second"], "Yes" if r["held"] else "No", r["n"], r["move"]] for g in ("sectors", "world", "stocks") for r in c[g]]
    if name == "history":
        d, v, f = closes(con, key)
        return [["Date", f["name"]]] + [[a, round(b, 4)] for a, b in zip(d, v)]
    if name == "news":
        return [["Time (IST)", "Headline", "Source", "Kind", "Link"]] + [[(r["at"] or "").replace("T", " ")[:16], r["headline"], r["source"], r["from"], r["url"] or ""] for r in wire(con, q)["rows"]]
    raise ValueError("There is no sheet with that name.")


def to_csv(rows):
    b = io.StringIO()
    safe = lambda v: "'" + v if isinstance(v, str) and re.match(r"[=@\t\r]|[+-](?![\d.])", v) else "" if v is None else v       # a cell must never run as a formula
    csv.writer(b).writerows([[safe(v) for v in r] for r in rows])
    return "\ufeff" + b.getvalue()


def warm(con):
    """The slow shared table, the page index of the library, before anyone asks."""
    frame(con, now=True)
    if LIB.exists() and LIB.stat().st_mtime_ns not in _lib:
        l = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            t = LIB.stat().st_mtime_ns
            ids = {}
            m = {r: sys.intern(d) for r, d in l.execute("SELECT rowid, doc_id FROM page")}
            _lib.clear()
            _lib[t] = m
        finally:
            l.close()


def answer(con, name, one):
    """Every request of the Markets pages, checked before anything runs. `one` reads one parameter as text."""
    keys = lambda p, most: [k for k in dict.fromkeys(one(p).split("|")) if k][:most]
    bad = lambda ks: next((k for k in ks if not KEY.fullmatch(k)), None)
    q = " ".join(one("q").split())[:80]
    try:
        if name == "world":
            return 200, world(con)
        if name == "heat":
            return 200, heat(con)
        if name == "pulse":
            return 200, pulse(con)
        if name in ("find", "wire", "talk", "lookup"):
            if not q:
                return 400, {"error": "Type a word first."}
            return 200, lookup(q) if name == "lookup" else {"find": find, "wire": wire, "talk": talk}[name](con, q)
        if name in ("board", "chart"):
            ks = keys("keys", 40 if name == "board" else 4)
            if not ks or bad(ks):
                return 400, {"error": "Unknown market."}
            if name == "chart" and one("span") not in ("1d", "5d", *SPAN):
                return 400, {"error": "Unknown period."}
            return 200, board(con, ks) if name == "board" else chart(con, ks, one("span"))
        if name == "comove":
            u = user_series(one("series")) if one("series") else None
            if not u and bad([one("key")]) is not None:
                return 400, {"error": "Unknown market."}
            win = {"6m": 125, "1y": 250, "2y": 500}.get(one("win") or "1y")
            if not win:
                return 400, {"error": "Unknown period."}
            if u:
                return 200, comove(con, "", win, one("net") == "1", u)
            return 200, memo(("comove", one("key"), win, one("net") == "1", stamp(con)), 3600, lambda: comove(con, one("key"), win, one("net") == "1"))
        if name == "pair":
            if bad([one("a"), one("b")]) is not None or one("a") == one("b") or one("span") not in SPAN:
                return 400, {"error": "Pick two different markets."}
            return 200, pair(con, one("a"), one("b"), one("span"))
    except ValueError as e:
        return 400, {"error": str(e)}
    return 404, {"error": "not found"}


NAMES = {"world", "heat", "pulse", "find", "wire", "talk", "lookup", "board", "chart", "comove", "pair"}
SHEETS = {"markets", "stocks", "sectors", "flows", "together", "history", "news"}


def _selftest(net=False):
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True, timeout=30)
    try:
        # calendar: a late market is known only at the next session, an early one the same day, and a holiday gives no value
        days = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]
        assert [None if np.isnan(x) else x for x in on_sessions(days, ["2026-01-02", "2026-01-05", "2026-01-07"], [1, 2, 3], 1)] == [1, 2, None, 3]
        assert [None if np.isnan(x) else x for x in on_sessions(days, ["2026-01-05", "2026-01-07"], [2, 3], 0)] == [2, None, 3, None]
        m = moves(np.array([100, np.nan, 110, 99.0]), 0)
        assert np.isnan(m[1]) and abs(m[2] - 9.531) < 1e-3 and m[3] < 0 and abs(moves(np.array([5.0, 5.01]), 1)[1] - 1) < 1e-9
        assert 0.12 <= tight(250) <= 0.13 and 0.22 <= tight(250, 560) <= 0.27
        # the bad 'previous close' of 2026-12-23: the change must come from NSE's own file
        assert official_prev(con, "Nifty 50", "2026-12-23") == 25465.2 and change("NIFTY50", 25526.0, 25465.2) == 0.24 and change("US10Y_YIELD", 5.03, 5.01) == 2.0
        # an index against itself through another door, and a stock against its own sector
        c = comove(con, "x:Nifty IT")
        s = {r["name"]: r for r in c["sectors"]}
        assert c["found"] and "Nifty IT" not in s and any(r.get("symbol") == "INFY" and r["r"] > 0.7 for r in c["stocks"]) and c["tests"] > 500 and all(-1 <= r["r"] <= 1 for g in ("stocks", "sectors", "world") for r in c[g])
        days_, v = frame(con)
        x = [f"{d}:{p:.4f}" for d, p in zip(days_, v["x:Nifty Metal"]) if not np.isnan(p)]
        u = comove(con, "", 250, False, user_series(",".join(x)))
        assert {r["name"]: r["r"] for r in u["sectors"]}["Nifty Metal"] == 1.0                     # an imported copy of an index must match it exactly
        n = comove(con, "x:Nifty Bank", net=True)
        assert abs({r["name"]: r["r"] for r in n["sectors"]}["Nifty Private Bank"]) > 0.5
        p = pair(con, "m:COPPER_FUT", "x:Nifty Metal", "1y")
        assert p["found"] and p["line"][0][1:] == [100, 100] and all(abs(r[1]) <= 1 for r in p["roll"])
        for w, want in (("copper", "m:COPPER_FUT"), ("INFY", "s:INE009A01021"), ("nikkei", "m:NIKKEI"), ("rupee", "m:USDINR"), ("oil", "m:BRENT_FUT"), ("bond", "m:IN10Y_YIELD"), ("bond yield", "m:IN10Y_YIELD"), ("gsec", "m:IN10Y_YIELD"), ("10-year", "m:IN10Y_YIELD"), ("us 10-year", "m:US10Y_YIELD")):
            assert find(con, w)["main"]["key"] == want, (w, find(con, w)["main"])
        assert find(con, "monsoon")["driver"]["key"] == "monsoon" and find(con, "zzqx")["main"] is None
        h = heat(con)
        assert len(h["rows"]) > 480 and h["rows"][0]["mcap"] > h["rows"][50]["mcap"] and pulse(con)["up"][-1] > 0
        assert to_csv([["=1+1", "-5", "-x", None]]) == "\ufeff'=1+1,-5,'-x,\r\n"
        for k in ("m:X;DROP", "s:123", "z:A", "y:a b", ""):
            assert not KEY.fullmatch(k), k
        for bad in ("2026-01-01:1", "x", "2026-01-01:1e9," * 70):
            try:
                user_series(bad)
                raise AssertionError("accepted " + bad[:20])
            except ValueError:
                pass
        assert strip("<b>A &amp;amp; B</b>") == "A & B" and when("Wed, 23 Dec 2026 10:00:00 GMT") == "2026-12-23T15:30+05:30"
        for o in (h, pulse(con), c, p, find(con, "copper"), talk(con, "copper")):
            T.assert_plain(o, skip=E.SKIP + ("a", "b"))
        if net:
            w = world(con, wait=True)
            assert sum(not r.get("old") for r in w["rows"]) > 30 and len(wire(con, "copper")["rows"]) > 20
    finally:
        con.close()


if __name__ == "__main__":
    _selftest("net" in sys.argv)
    print("markets self-test ok")
