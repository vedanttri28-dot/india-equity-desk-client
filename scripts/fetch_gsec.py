"""India's government bond yields, from the Reserve Bank's own pages.

  history  RBI's Weekly Statistical Supplement, table 'Ratios and Rates': the 10-year yield, repo and Treasury bill rates for the last five weeks of each Friday's issue.
           Every issue is on RBI's own index page; one in five is enough, since each prints five weeks. Kept gzipped in data/raw/macro/rbi_wss/<id>.html.gz.
  daily    the 'Current Rates' box on RBI's front page: yields of the traded bonds (3, 5, 10, 15 and 30 years), repo, the overnight range. RBI is about a day late.
  load     both into macro_series, then the daily line IN10Y_YIELD into price_daily.

RBI allows its material to be reproduced with acknowledgement (rbi.org.in, Disclaimer). CCIL's site is NOT used: its terms forbid automated collection.

The daily line. RBI prints one yield a week, NSE prints the price index of the 10-year government bond every session (Nifty 10 yr Benchmark G-Sec, clean price). A bond that pays
its market rate loses about D per cent when its yield rises by one point, D being its duration, so a day between two RBI figures is worked out from that index and then bent, evenly
over the days, to meet the next RBI figure. RBI's own figures are 'verified' and never changed; the days in between, and the days after RBI's last one, are 'inferred'.
`check` prints how far the method would have been off at each next weekly figure had it not been bent.

Usage: python scripts/fetch_gsec.py history | daily | load | check
"""
import gzip, hashlib, html, json, math, re, sqlite3, statistics, sys, time
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/macro"
WSS, HOME = RAW / "rbi_wss", RAW / "rbi_rates"
SITE = "https://www.rbi.org.in/"
LIST, VIEW = SITE + "Scripts/WSSViewDetail.aspx?TYPE=Section&PARAM1=4", SITE + "Scripts/WSSView.aspx?Id={}"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
IST = timezone(timedelta(hours=5, minutes=30))
FIRST = "2012-12-01"                                                            # the table has no 10-year line before December 2012
MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
ROWS = {r"^10[-–]? ?year (g[-–]?sec|government sec)": "IN10Y_WEEK", r"^policy repo rate|^repo rate$": "IN_REPO_WEEK", r"^91[-–]day treasury bill \(primary\)": "IN91D_WEEK", r"^364[-–]day treasury bill \(primary\)": "IN364D_WEEK"}
INDEX, ENT = "Nifty 10 yr Benchmark G-Sec (Clean Price)", "IN10Y_YIELD"
SPAN = {2: 2, 3: 3, 4: 5, 5: 5, 6: 5, 9: 10, 10: 10, 11: 10, 14: 15, 15: 15, 16: 15, 29: 30, 30: 30, 31: 30}                  # years to maturity -> the point of the curve it stands for
words = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def get(s, url):
    for k in range(3):
        try:
            r = s.get(url, timeout=60)
            if r.status_code == 200 and "nauthorised Access" not in r.text[:400]:
                return r.text
            if r.status_code in (403, 429) or "nauthorised Access" in r.text[:400]:
                raise SystemExit(f"RBI refused {url}: stopped, not worked around")
        except requests.RequestException:
            pass
        time.sleep(3 * (k + 1))
    raise SystemExit(f"no answer from {url}")


def issues(page):
    """[(date of the issue, id)], newest first, from RBI's index of the table."""
    out, d = [], None
    for m in re.finditer(r"(?is)<th[^>]*>\s*(\d{1,2} \w{3} \d{4})\s*</th>|WSSView\.aspx\?Id=(\d+)", page):
        if m.group(1):
            d = datetime.strptime(m.group(1), "%d %b %Y").date().isoformat()
        elif d:
            out.append((d, int(m.group(2))))
    return sorted(set(out), reverse=True)


def table(page, issued):
    """{series: {week ended: value}} for the five weeks one issue prints. The year of a week is the last one on or before the issue; the first column is the year before."""
    out, weeks = {}, None
    y0 = date.fromisoformat(issued)
    for tr in re.findall(r"(?is)<tr[^>]*>.*?</tr>", page):
        c = [words(x) for x in re.findall(r"(?is)<t[hd][^>]*>.*?</t[hd]>", tr)]
        if len(c) > 5 and c[0].startswith("Item"):                              # since January 2026 the dates stand in the same line as the title
            c = c[1:]
        md = [re.match(r"^([A-Z][a-z]{2})[a-z]*\.? ?(\d{1,2})$", x) for x in c]
        if len(c) >= 5 and all(md):
            days = []
            for k, m in enumerate(md):
                d = date(y0.year, MON[m[1].lower()], 1).replace(day=int(m[2])) if not (m[1] == "Feb" and m[2] == "29") else date(y0.year if y0.year % 4 == 0 else y0.year - 1, 2, 29)
                if d > y0:
                    d = d.replace(year=d.year - 1)
                if k == 0:
                    d = d.replace(year=d.year - 1) if not (d.month == 2 and d.day == 29) else d.replace(year=d.year - 1, day=28)
                days.append(d)
            weeks = [d.isoformat() for d in days] if all(a < b for a, b in zip(days[1:], days[2:])) and days[0] < days[1] else None
        elif weeks and len(c) == len(weeks) + 1:
            for rx, sid in ROWS.items():
                if re.search(rx, c[0], re.I):
                    for w, v in zip(weeks, c[1:]):
                        if re.fullmatch(r"\d{1,2}\.\d{1,4}", v):
                            out.setdefault(sid, {})[w] = float(v)
    return out


def saved():
    return {int(p.name.split(".")[0]): p for p in WSS.glob("*.html.gz")}


def history(s=None, wait=.8):
    """Fetch the issues still needed so that every week since FIRST is printed in one we hold."""
    s = s or session()
    WSS.mkdir(parents=True, exist_ok=True)
    L = [x for x in issues(get(s, LIST)) if x[0] >= FIRST]
    if len(L) < 650:
        raise SystemExit(f"RBI's index lists only {len(L)} issues: its page has changed")
    (WSS / "issues.json").write_text(json.dumps(L), encoding="utf-8")
    cover, got = {w for v in weekly().values() for w in v}, 0
    near = lambda w: any((date.fromisoformat(w) + timedelta(k)).isoformat() in cover for k in range(-3, 4))
    for d, i in L:                                                              # newest first; an issue is read only when no issue we hold prints its newest week, a week before its own date
        if near((date.fromisoformat(d) - timedelta(7)).isoformat()) or (WSS / f"{i}.html.gz").exists():
            continue
        page = get(s, VIEW.format(i))
        (WSS / f"{i}.html.gz").write_bytes(gzip.compress(page.encode("utf-8"), mtime=0))
        cover |= {w for v in table(page, d).values() for w in v}
        got += 1
        time.sleep(wait)
    return got


def session():
    s = requests.Session()
    s.headers.update(UA)
    return s


def box(page):
    """The 'Current Rates' box of RBI's front page as {what: value}, with the day each belongs to."""
    t = words(re.sub(r"(?is)<script.*?</script>|<style.*?</style>", " ", page))
    m = re.search(r"Policy Repo Rate : .{200,2500}?# as on (\w+ \d{1,2}, \d{4})", t)
    if not m:
        raise SystemExit("RBI's front page no longer has the rates box in the form we know")
    b, on = m.group(0), datetime.strptime(m.group(1), "%B %d, %Y").date()
    n = lambda rx: (lambda q: float(q.group(1)) if q else None)(re.search(rx, b))
    call = re.search(r"Call Rates : ([\d.]+)% - ([\d.]+)%", b)
    return {"on": on.isoformat(), "text": b, "repo": n(r"Policy Repo Rate : ([\d.]+)%"), "sdf": n(r"Standing Deposit Facility Rate : ([\d.]+)%"), "crr": n(r"CRR : ([\d.]+)%"), "tbill91": n(r"91 day T-bills : ([\d.]+)%"),
            "call": [float(call[1]), float(call[2])] if call else None, "bonds": [[c, int(y), float(v)] for c, y, v in re.findall(r"([\d.]+)% GS (\d{4}) : ([\d.]+)% ?#", b)]}


def daily(s=None):
    page = get(s or session(), SITE)
    x = {**box(page), "seen": datetime.now(IST).isoformat(timespec="seconds"), "url": SITE, "sha256": hashlib.sha256(page.encode("utf-8")).hexdigest()}
    if len(x["bonds"]) < 3 or not all(2 < v < 15 for _, _, v in x["bonds"]):
        raise SystemExit(f"the bond figures do not look like yields: {x['bonds']}")
    HOME.mkdir(parents=True, exist_ok=True)
    f = HOME / f"{x['on']}.json"
    if not f.exists():                                                          # first print stands; a later change to the same day is kept beside it
        f.write_text(json.dumps(x, ensure_ascii=False, indent=1), encoding="utf-8")
    elif json.loads(f.read_text(encoding="utf-8"))["bonds"] != x["bonds"]:
        (HOME / f"{x['on']}_{x['seen'][:19].replace(':', '')}.json").write_text(json.dumps(x, ensure_ascii=False, indent=1), encoding="utf-8")
    return x


def weekly():
    """{series: {week: (value, issue date it was first public, url)}}. A later issue may revise a week; the first print stands."""
    L = json.loads((WSS / "issues.json").read_text(encoding="utf-8")) if (WSS / "issues.json").exists() else []
    at, have, out = {i: d for d, i in L}, saved(), {}
    dates = sorted(d for d, _ in L)
    for i in sorted((i for i in have if i in at), key=lambda i: at[i]):
        for sid, v in table(gzip.decompress(have[i].read_bytes()).decode("utf-8"), at[i]).items():
            for w, x in v.items():
                j = bisect_right(dates, w)                                      # the first issue after that week closed carried it; the one we hold may be a later one
                out.setdefault(sid, {}).setdefault(w, (x, dates[j] if j < len(dates) else at[i], VIEW.format(i)))
    return out


def fronts():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(HOME.glob("????-??-??.json"))]


def rows(now):
    out = []
    add = lambda sid, p, v, src, url, ann: out.append((sid, p, v, "% a year", "A", "regulator", src, url, p, ann, now, "verified"))
    for sid, W in weekly().items():
        for w, (v, pub, url) in W.items():
            add(sid, w, v, "RBI Weekly Statistical Supplement, Ratios and Rates", url, pub + "T23:59:00+05:30")                          # RBI gives the day, not the hour
    for x in fronts():
        y = int(x["on"][:4])
        for c, m, v in x["bonds"]:
            if (t := SPAN.get(m - y)):
                add(f"INGS_{t}Y", x["on"], v, f"RBI front page, {c}% GS {m}", x["url"], x["seen"])
        for k, sid in (("repo", "IN_REPO"), ("tbill91", "IN91D"), ("sdf", "IN_SDF"), ("crr", "IN_CRR")):
            if x[k] is not None:
                add(sid, x["on"], x[k], "RBI front page", x["url"], x["seen"])
    return out


def duration(y, years=9.6):
    """Modified duration of a bond that pays its market rate, twice a year."""
    return (1 - (1 + y / 200) ** (-2 * years)) / (y / 100)


def line(con):
    """[(day, yield, 'verified' | 'inferred', known since)] every session since 2019, by the method in the docstring. A day bent to meet RBI's next figure could only be known
    once that figure was out, and carries its date."""
    P = con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date", (INDEX,)).fetchall()
    ds, px = [d for d, _ in P], [c for _, c in P]
    A, G = ({p: (v, a) for p, v, a in con.execute("SELECT period, value, announced_at FROM macro_series WHERE series_id = ? AND period >= '2012' ORDER BY period", (s,))} for s in ("IN10Y_WEEK", "INGS_10Y"))
    if not ds or not A:
        return []
    marks = sorted((w, *x) for w, x in {**A, **G}.items())
    out = {w: (v, "verified", a) for w, v, a in marks if w < ds[0]}
    at = lambda d: bisect_right(ds, d) - 1                                      # the last session on or before that day
    M = [(at(w), v, a) for w, v, a in marks if w >= ds[0]]
    for k, (j, v, a) in enumerate(M):
        out[ds[j]] = (v, "verified", a)
        e, nxt, a1 = M[k + 1] if k + 1 < len(M) else (len(ds) - 1, None, None)
        if e <= j:
            continue
        raw = [v - 100 * math.log(px[i] / px[j]) / duration(v) for i in range(j, e + 1)]
        gap = nxt - raw[-1] if nxt is not None else 0
        for n, i in enumerate(range(j + 1, e + (nxt is None))):
            out[ds[i]] = (round(raw[n + 1] + gap * (n + 1) / (e - j), 4), "inferred", a1 or ds[i] + "T23:59:00+05:30")
    return [(d, *x) for d, x in sorted(out.items())]


def check(con):
    """How far the bond index alone would have missed RBI's next weekly figure, in hundredths of a point."""
    P = con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date", (INDEX,)).fetchall()
    ds, px = [d for d, _ in P], [c for _, c in P]
    A = [(bisect_right(ds, w) - 1, v, w) for w, v in con.execute("SELECT period, value FROM macro_series WHERE series_id = 'IN10Y_WEEK' ORDER BY period") if ds and ds[0] <= w <= ds[-1]]
    miss = [(round(100 * (b[1] - (a[1] - 100 * math.log(px[b[0]] / px[a[0]]) / duration(a[1]))), 1), b[2]) for a, b in zip(A, A[1:]) if b[0] > a[0] and b[0] - a[0] < 8]
    x = sorted(abs(m) for m, _ in miss)
    return {"weeks": len(x), "median_bp": statistics.median(x), "p90_bp": x[int(.9 * len(x))], "worst": sorted(miss, key=lambda m: -abs(m[0]))[:4]}


def load(con):
    now = datetime.now(IST).isoformat(timespec="seconds")
    R = rows(now)
    if not R:
        return 0, 0
    have = set(con.execute("SELECT series_id, period FROM macro_series WHERE series_id LIKE 'IN%'"))
    new = [r for r in R if (r[0], r[1]) not in have]                            # first print stands
    con.executemany("""INSERT INTO macro_series (series_id, period, value, unit, layer, source_type, source, source_url, as_of, announced_at, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", new)
    L = line(con)
    old = {d: (c, v) for d, c, v in con.execute("SELECT date, close, verification FROM price_daily WHERE entity = ?", (ENT,))}
    put = [dict(entity=ENT, ticker="RBI", kind="rate", date=d, close=y, adj_close=y, volume=None, source_type="regulator" if v == "verified" else "estimated", source="RBI" if v == "verified" else "worked out from NSE's 10-year bond index between two RBI figures",
                source_url=LIST, announced_at=a, fetched_at=now, vendor_vintage="rbi|v1", verification=v) for d, y, v, a in L if old.get(d) != (y, v)]
    if put:                                                                     # a worked-out day is replaced when RBI prints the next figure; RBI's own prints stay in macro_series as they came
        con.executemany("DELETE FROM price_daily WHERE entity = ? AND date = ?", [(ENT, r["date"]) for r in put])
        con.executemany(f"INSERT INTO price_daily ({','.join(put[0])}) VALUES ({','.join('?' * len(put[0]))})", [list(r.values()) for r in put])
    con.commit()
    return len(new), len(put)


def _selftest():
    page = "<table><tr><th>Item/Week Ended</th><th>2025</th><th>2026</th></tr><tr><td>Jan. 2</td><td>Dec. 4</td><td>Dec. 11</td><td>Dec. 18</td><td>Dec. 25</td><td>Jan. 1</td></tr><tr><td>10-Year G-Sec Par Yield (FBIL)</td><td>6.67</td><td>7.28</td><td>7.32</td><td>7.34</td><td>7.20</td><td>7.21</td></tr></table>"
    assert table(page, "2027-01-08")["IN10Y_WEEK"] == {"2026-01-02": 6.67, "2026-12-04": 7.28, "2026-12-11": 7.32, "2026-12-18": 7.34, "2026-12-25": 7.2, "2027-01-01": 7.21}      # a table that crosses the new year
    one = "<table><tr><td>Item/Week Ended</td><td>Jan. 24</td><td>Dec. 26</td><td>Jan. 02</td><td>Jan.09</td><td>Jan. 16</td><td>Jan. 23</td></tr><tr><td>10-Year G-Sec Par Yield (FBIL)</td><td>6.75</td><td>6.65</td><td>6.69</td><td>6.71</td><td>6.75</td><td>6.74</td></tr></table>"
    assert list(table(one, "2026-01-30")["IN10Y_WEEK"].items())[:3] == [("2025-01-24", 6.75), ("2025-12-26", 6.65), ("2026-01-02", 6.69)]
    assert 6.6 < duration(7.25) < 7 and issues("<th colspan=4>25 Dec 2026</th><a href=WSSView.aspx?Id=5>x</a>") == [("2026-12-25", 5)]
    b = box("Policy Repo Rate : 6.00% Standing Deposit Facility Rate : 5.75% " + "x " * 60 + "CRR : 3.00% Money Market Call Rates : 4.80% - 6.30% * 6.94% GS 2036 : 7.2472% # 7.63% GS 2056 : 7.7813% # 91 day T-bills : 6.1077%* # as on December 23, 2026 Capital")
    assert b["on"] == "2026-12-23" and b["repo"] == 6 and b["bonds"][0] == ["6.94", 2036, 7.2472] and b["call"] == [4.8, 6.3] and b["tbill91"] == 6.1077
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE index_daily (date, index_name, close)"); con.execute("CREATE TABLE macro_series (series_id, period, value, announced_at)")
    con.executemany("INSERT INTO index_daily VALUES (?,?,?)", [("2026-12-18", INDEX, 100), ("2026-12-21", INDEX, 99.3), ("2026-12-22", INDEX, 99.3), ("2026-12-23", INDEX, 98.6)])
    con.executemany("INSERT INTO macro_series VALUES (?,?,?,?)", [("IN10Y_WEEK", "2026-12-18", 7.2, "2026-12-25")])
    L = line(con)
    assert L[0] == ("2026-12-18", 7.2, "verified", "2026-12-25") and 7.28 < L[1][1] < 7.32 and L[1][2] == "inferred" and L[3][1] > L[2][1]                                    # price down, yield up
    con.execute("INSERT INTO macro_series VALUES ('INGS_10Y', '2026-12-23', 7.5, '2026-12-24')")
    L = line(con)
    assert L[-1][:3] == ("2026-12-23", 7.5, "verified") and L[1][3] == "2026-12-24"      # a bent day was not known before the figure it was bent to
    print("fetch_gsec selftest ok")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "selftest":
        _selftest()
    elif what in ("history", "daily", "load", "check"):
        if what == "history":
            print("issues fetched:", history())
        if what == "daily":
            s = session()
            x = daily(s)
            print(x["on"], x["bonds"], "repo", x["repo"], "| new weekly issues:", history(s))
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        if what == "daily":                                                     # NSE adds its bond indices to the day's file hours after the share indices
            import refresh_daily
            print("NSE index rows added:", refresh_daily.refresh_indices(con))
        if what != "check":
            print("new RBI figures, days of the daily line written:", load(con))
        print("method against RBI's next weekly figure:", check(con))
        con.close()
    else:
        sys.exit(__doc__)
