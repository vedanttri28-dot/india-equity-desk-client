"""Pages that follow the chosen fund: its results season, its own news, every fund house on one wall, the skill map, and who else sits where on a share or sector.

Expected result dates are last year's filing date for the same quarter plus 364 days, and say so; an announced date always wins.
Descriptive only: no test, screen or call reads anything here.
"""
import json
import statistics as st
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import boat as B                                                               # noqa: E402
import company as C                                                            # noqa: E402
import explore as E                                                            # noqa: E402
import pm                                                                      # noqa: E402
import today as T                                                              # noqa: E402
from live_news import ROUTINE                                                  # noqa: E402
from thesis_tracker import TIER_HIGH, TIER_MED                                 # noqa: E402

SKIP = B.SKIP + ("headline", "url", "why", "kind", "client", "holder", "text")
r1, r2 = pm.r1, pm.r2
QUIET = ("copy of newspaper", "analysts/institutional investor meet", "trading window", "shareholders meeting", "record date")


def ours(con, u, floor=.3):
    """Shares that matter to this fund: held, or of size in the benchmark. isin -> (weight, benchmark weight)."""
    f = B.facts(con)
    w = pm.filed(u)
    return {i: (w.get(i, 0), u["b"].get(i, 0)) for i in set(w) | {i for i, x in u["b"].items() if x >= floor} if f.get(i, {}).get("ours")}


# ---------- results season ----------
def season(con, key, picks=None):
    u = pm.unit(con, key, picks)
    if not u:
        return {"found": False}
    f, d0, mine = B.facts(con), T.now().date(), ours(con, u)
    said = {}
    for d, i in con.execute("SELECT event_date, isin FROM catalyst_calendar WHERE kind = 'results' AND event_date >= ? ORDER BY event_date DESC", (d0.isoformat(),)):
        said[i] = d
    rows = []
    for i, (w, b) in mine.items():
        R = C.reactions(con, i)
        last = R[0] if R else None
        nx, sure = said.get(i), True
        if not nx:
            old = sorted(date.fromisoformat(r["at"]) + timedelta(days=364) for r in R[:6])
            nx, sure = next((d.isoformat() for d in old if d0 <= d <= d0 + timedelta(days=130)), None), False
        rows.append({"isin": i, "symbol": f[i]["symbol"], "sector": f[i]["sector"], "w": r2(w), "b": r2(b), "a": r2(w - b), "next": T.day(nx) if nx else None, "at": nx or "9999", "sure": sure if nx else None, "days": (date.fromisoformat(nx) - d0).days if nx else None,
                     **({"q": last["q"], "on": last["on"], "lat": last["at"], "yoy": last["yoy"], "d1": last["d1"], "d5": last["d5"], "big": last["big"]} if last else {"q": None, "on": None, "lat": "", "yoy": None, "d1": None, "d5": None, "big": False})})
    rows.sort(key=lambda r: (r["at"], -r["w"]))
    wk = defaultdict(lambda: [0.0, 0, 0])
    for r in rows:
        if r["days"] is not None and r["w"]:
            d = date.fromisoformat(r["at"])
            m = d - timedelta(days=d.weekday())
            wk[m][0] += r["w"]; wk[m][1] += 1; wk[m][2] += r["sure"]
    done = [r for r in rows if r["w"] and r["d5"] is not None and r["lat"] >= (d0 - timedelta(days=100)).isoformat()]
    good = sum(r["d5"] > 0 for r in done)
    say = []
    if done:
        pts = sum(r["w"] / 100 * r["d5"] for r in done)
        say.append(f"Last season {good} of your {len(done)} holdings beat their industry in the week after results. Weighted by size that was worth {pts:+.2f} points.")
    soon = [r for r in rows if r["days"] is not None and r["days"] <= 14 and r["w"]]
    if soon:
        say.append(f"{len(soon)} holdings worth {sum(r['w'] for r in soon):.0f}% of the fund report in the next two weeks, starting with {soon[0]['symbol']} on {soon[0]['next']}.")
    elif rows and rows[0]["days"] is not None:
        x = next((r for r in rows if r["w"] and r["days"] is not None), None)
        if x:
            say.append(f"The next holding to report is {x['symbol']}, {'on' if x['sure'] else 'expected around'} {x['next']}.")
    out = {"found": True, "name": u["name"], "say": say, "rows": [{k: v for k, v in r.items() if k not in ("at", "lat")} for r in rows], "weeks": [{"name": T.day(m.isoformat(), False), "w": r1(x[0]), "n": x[1], "sure": x[2]} for m, x in sorted(wk.items())][:14],
           "announced": sum(bool(r["sure"]) for r in rows), "expected": sum(r["sure"] is False for r in rows),
           "notes": ["Announced dates come from NSE's board meeting list. The others are expected: last year's filing date for the same quarter, moved to the same weekday this year.", "After results: points against the equal average of the other shares in its industry.", "Reported sales growth uses the figures as first filed."]}
    T.assert_plain(out, skip=SKIP)
    return out


# ---------- the fund's own news ----------
def news(con, key, picks=None, days=14):
    u = pm.unit(con, key, picks)
    if not u:
        return {"found": False}
    f, mine = B.facts(con), ours(con, u, .5)
    d0 = (T.now().date() - timedelta(days=days)).isoformat()
    out, seen = [], set()
    ids = list(mine)
    q = ",".join("?" * len(ids))
    def add(i, at, kind, text, url, src, size):
        k = (i, kind, text[:70].lower())
        if k in seen:
            return
        seen.add(k)
        w, b = mine[i]
        out.append({"isin": i, "symbol": f[i]["symbol"], "w": r2(w), "a": r2(w - b), "at": at[:16], "on": T.day(at[:10], False), "kind": kind, "text": text[:260], "url": url, "src": src, "size": size, "_s": size * 3 + min(6, w) + min(3, abs(w - b))})
    for i, at, et, h, url in con.execute(f"SELECT isin, announced_at, event_type, headline, source_url FROM news_item WHERE source = 'NSE corporate announcements' AND announced_at >= ? AND isin IN ({q}) ORDER BY announced_at DESC", (d0, *ids)):
        et, h = et or "", h or ""
        if ROUTINE.search(h) or ROUTINE.search(et) or any(x in et.lower() for x in QUIET):
            continue
        t = 3 if TIER_HIGH.search(et) else 2 if TIER_MED.search(et) else 1
        x = T.BOILER.sub("", h).strip(" '\".")
        add(i, at, "Filing", (x[:1].upper() + x[1:]) or et, url, et, t)
    for i, at, h, url, src in con.execute(f"SELECT DISTINCT l.isin, n.announced_at, n.headline, n.source_url, n.source FROM news_item n INDEXED BY news_item_when CROSS JOIN news_link l ON l.news_id = n.news_id WHERE l.link_type = 'company' AND n.source_type = 'press' AND NOT (n.source_type = 'press' AND (n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%')) AND n.announced_at >= ? AND l.isin IN ({q}) ORDER BY n.announced_at DESC", (d0, *ids)):
        add(i, at, "Press", h, url, src, 2)
    for i, at, br, ra, ac, tg, h, url, p in con.execute(f"SELECT isin, published_at, broker, rating, action, target, headline, url, publisher FROM broker_view WHERE (rating IS NOT NULL OR action IS NOT NULL OR target IS NOT NULL) AND broker NOT LIKE 'House Q%' AND headline NOT LIKE '%House Q%' AND headline NOT LIKE '%House Q%' AND headline NOT LIKE '%House Q%' AND published_at >= ? AND isin IN ({q}) ORDER BY published_at DESC", ((T.now().date() - timedelta(days=45)).isoformat(), *ids)):
        add(i, at, "Broker", f"{br}: {ra or ac or 'comment'}" + (f", target ₹{tg:,.0f}" if tg else "") + f". {h}", url, p, 3 if ra == "Sell" or "ut" in (ac or "") else 2)
    if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'holder_trade'"):
        for i, at, h, p, s, m, pc, af, url in con.execute(f"SELECT isin, announced_at, holder, promoter, side, mode, pct, after_pct, attachment FROM holder_trade WHERE announced_at >= ? AND isin IN ({q}) ORDER BY announced_at DESC", ((T.now().date() - timedelta(days=60)).isoformat(), *ids)):
            add(i, at, "Large trade", f"{h} ({'promoter' if p else 'large holder'}) {'bought' if s == 'buy' else 'sold' if s == 'sell' else 'traded'}" + (f" {pc:.2f}% of the company" if pc and pc <= 100 else "") + (f", now holds {af:.1f}%" if af is not None and af <= 100 else "") + ".", url, m or "Takeover-rule filing", 3 if p and s == "sell" and (pc or 0) >= .5 else 2)
    for d, k, c, s, n, p, sy in con.execute("SELECT deal_date, kind, client, side, sum(qty), max(price), symbol FROM large_deal WHERE kind IN ('bulk', 'block') AND deal_date >= ? GROUP BY deal_date, kind, client, side, symbol", (d0,)):
        i = next((i for i in ids if f[i]["symbol"] == sy), None)
        if i and n and p and n * p >= 2e8:
            add(i, d + "T18:00", "Large trade", f"{c} {'bought' if s == 'BUY' else 'sold'} ₹{n * p / 1e7:,.0f} crore in a {k} deal at ₹{p:,.0f}.", None, f"NSE {k} deals", 2)
    top = sorted(out, key=lambda r: (-r["_s"], r["at"]))[:8]
    pick = {id(r) for r in top}
    for r in out:
        r["top"] = id(r) in pick
        r.pop("_s")
    out.sort(key=lambda r: r["at"], reverse=True)
    res = {"found": True, "name": u["name"], "rows": out[:260], "of": len(out), "names": len({r["isin"] for r in out}), "watching": len(mine), "days": days,
           "notes": ["Filings are NSE's list without routine notices. Two companies, Abbott India and MCX, file nothing there, so silence on them is not good news.", "The first list ranks by kind of notice, how much you hold and how far that is from the benchmark. The ranking is our judgement."]}
    T.assert_plain(res, skip=SKIP + ("src",))
    return res


# ---------- every house, and who runs money well ----------
def active_all(con):
    """Active share of every live active scheme, newest month."""
    def build():
        out = {}
        for k, s in B.base(con)["schemes"].items():
            if s["live"] and not s["passive"] and s["kind"] == "Equity":
                w = B.book(con, [k], None)["w"]
                b = pm.bench_w(con, k, s["last"])
                if len(w) >= 10 and b:
                    out[k] = 100 - B.meet(w, b)
        return out
    return B.mem("mine_active", build)


def houses(con):
    """The wall of fund houses: size, funds, managers, months on file, and how many of its funds beat their benchmark."""
    def build():
        L, b, t = pm.desk_list(con), B.base(con)["schemes"], pm.tables(con)
        by, ppl = defaultdict(list), defaultdict(int)
        for s in L["schemes"]:
            by[s["house"]].append(s)
        for p in L["people"]:
            ppl[p["house"]] += 1
        months = defaultdict(set)
        for k, s in b.items():
            months[s["house"]] |= set(s["months"])
        new = B.base(con)["newest"]
        out = []
        for h in L["houses"]:
            S = by[h["key"]]
            act = [s for s in S if not s["passive"]]
            g = [(o["direct_3y"] - o["bench_3y"]) for s in act for o in [t["official"].get(s["key"])] if o and o["direct_3y"] is not None and o["bench_3y"] is not None]
            m = sorted(months[h["key"]])
            big = next((s for s in S if s["held"] and not s["passive"]), S[0])
            out.append({"key": h["key"], "name": h["name"], "size": h["size"], "funds": len(S), "held": h["held"], "managers": ppl[h["key"]], "months": len(m), "from": T.month(m[0]) if m else None, "to": T.month(m[-1]) if m else None, "fresh": bool(m) and m[-1] == new,
                        "ahead": sum(x > 0 for x in g), "judged": len(g), "mid": r1(st.median(g)) if g else None, "first": big["key"], "biggest": big["name"]})
        res = {"rows": out, "month": T.month(new), "schemes": len(L["schemes"]), "people": len(L["people"]), "first": L["first"], "note": L["cover"], "source": "Beating the benchmark: AMFI's published three-year returns, direct plan, after fund costs, to " + T.day(t["as_of"]) + "."}
        T.assert_plain(res, skip=SKIP + ("first",))
        return res
    return {**B.mem("mine_houses", build), "deals": house_deals(con)}


def house_deals(con, days=30):
    """Bulk and block deals in which the exchange names a mutual fund. One trade can be on both lists: it is counted once, as the block deal."""
    out = {}
    for d, k, c, s, sym, i, n, p in con.execute("""SELECT deal_date, kind, client, side, symbol, isin, sum(qty), sum(qty * price) / sum(qty) FROM large_deal WHERE kind IN ('block', 'bulk') AND client LIKE '%MUTUAL FUND%' AND deal_date >= ? AND qty > 0
                                                GROUP BY deal_date, kind, client, side, symbol ORDER BY deal_date DESC, kind""", ((T.now().date() - timedelta(days=days)).isoformat(),)):
        out.setdefault((d, c, s, sym), {"on": T.day(d), "house": " ".join(w if w in ("SBI", "HDFC", "UTI", "ICICI", "DSP", "HSBC", "LIC", "ITI", "PGIM", "NJ") else w.capitalize() for w in c.split()), "side": "Bought" if s == "BUY" else "Sold", "symbol": sym, "isin": i, "cr": round(n * p / 1e7), "price": round(p, 1), "kind": k.capitalize()})
    return sorted(out.values(), key=lambda r: -r["cr"])[:60]


SPOT = {(1, 1): "Stars", (0, 1): "Quiet winners", (1, 0): "Stubborn", (0, 0): "Passive and lagging"}


def skill(con):
    """Every active equity fund by how different it is and whether that paid: active share against the yearly lead over its benchmark."""
    def build():
        L, t, act = {s["key"]: s for s in pm.desk_list(con)["schemes"]}, pm.tables(con), active_all(con)
        nm = {p["key"]: p["name"] for p in pm.desk_list(con)["people"]}
        hs = {h["key"]: h["name"] for h in pm.desk_list(con)["houses"]}
        out = []
        for k, a in act.items():
            o, s = t["official"].get(k), L.get(k)
            if not o or not s or (t["bench"].get(k) or {}).get("kind") == "stand-in":
                continue
            y = 3 if o["direct_3y"] is not None and o["bench_3y"] is not None else 1 if o["direct_1y"] is not None and o["bench_1y"] is not None else None
            if y:
                at = {n: r1(o[f"direct_{n}y"] - o[f"bench_{n}y"]) for n in (1, 3, 5) if o[f"direct_{n}y"] is not None and o[f"bench_{n}y"] is not None}
                out.append({"at": at, "key": k, "name": s["name"], "house": hs[s["house"]], "who": ", ".join(nm[w] for w in s["who"][:2] if w in nm), "category": s["category"], "size": s["size"], "x": r1(a), "y": r1(o[f"direct_{y}y"] - o[f"bench_{y}y"]), "years": y})
        mid = st.median(r["x"] for r in out)
        for r in out:
            r["spot"] = SPOT[int(r["x"] >= mid), int(r["y"] > 0)]
            r["at"] = {n: [y, SPOT[int(r["x"] >= mid), int(y > 0)]] for n, y in r["at"].items()}
        out.sort(key=lambda r: -r["y"])
        n = defaultdict(int)
        for r in out:
            n[r["spot"]] += 1
        three = [r for r in out if r["years"] == 3]
        hi, lo = [r["y"] for r in three if r["x"] >= mid], [r["y"] for r in three if r["x"] < mid]
        to = date.fromisoformat(t["as_of"])
        span = {n: [T.day(to.replace(year=to.year - n, day=min(to.day, 28) if to.month == 2 else to.day).isoformat()), T.day(t["as_of"])] for n in (1, 3, 5)}
        res = {"rows": out, "span": span, "month": T.month(B.base(con)["newest"]), "split": r1(mid), "count": dict(n), "say": f"Over three years, {sum(r['y'] > 0 for r in three)} of {len(three)} active equity funds beat their benchmark after costs. Among the more different half the middle lead was {st.median(hi):+.1f} points a year; among the closer half, {st.median(lo):+.1f}.",
               "notes": [f"Different means more than {mid:.0f}% of the share money sits away from the benchmark, the middle of this group, in the newest portfolio. The lead is the yearly return of the direct plan less that of the benchmark, as AMFI publishes both, over the one, three or five years you choose. A fund too young for the period you choose is left out of it.", "Today's portfolio stands beside past returns, so this shows who has been lucky or good so far. It is not a forecast and does not say who will be ahead next.", "Funds compared with a stand-in benchmark are left out."]}
        T.assert_plain(res, skip=SKIP + ("spot", "count", "at"))
        return res
    return B.mem("mine_skill", build)


def sides(con, isin=None, sector=None):
    """Who sits above and below the benchmark on one share or one sector, across every active equity fund."""
    f, b = B.facts(con), B.base(con)["schemes"]
    hue = {s["house"]: s["house_name"] for s in b.values()}
    if isin:
        L = C.fund_view(con, isin)
        name = f.get(isin, {}).get("name") or "This share"
    else:
        name, L = sector, []
        for k, s in b.items():
            if not s["live"] or s["passive"] or s["kind"] != "Equity":
                continue
            z = B.book(con, [k], None)
            w = (1 - (z["cash"] or 0) / 100) * sum(x for i, x in z["w"].items() if f.get(i, {}).get("sector") == sector)
            bw = sum(x for i, x in pm.bench_w(con, k, s["last"]).items() if f.get(i, {}).get("sector") == sector)
            if w or bw:
                L.append({"key": k, "name": s["name"], "house": s["house_name"], "who": s["team"], "w": r2(w), "b": r2(bw), "a": r2(w - bw), "cr": round(w / 100 * (s["months"][s["last"]]["aum"] or 0)), "what": "", "net": None})
        if not L:
            return {"found": False, "error": "No fund holds this sector."}
        L.sort(key=lambda r: -abs(r["a"]))
    H = defaultdict(lambda: [0, 0, 0.0])
    for r in L:
        x = H[r["house"]]
        x[0] += r["a"] > pm.FLAT; x[1] += r["a"] < -pm.FLAT; x[2] += r["cr"]
    hs = sorted(({"name": h, "over": x[0], "under": x[1], "cr": round(x[2])} for h, x in H.items()), key=lambda r: -r["cr"])
    out = {"found": True, "name": name, "isin": isin, "rows": L[:200], "of": len(L), "over": sum(r["a"] > pm.FLAT for r in L), "under": sum(r["a"] < -pm.FLAT and r["w"] > 0 for r in L), "none": sum(not r["w"] for r in L), "houses": hs, "month": T.month(B.base(con)["newest"]),
           "sectors": sorted({x["sector"] for x in f.values() if x["ours"]}), "note": "Filed weights, shares of the whole fund at the end of its last published month, against each fund's own benchmark."}
    T.assert_plain(out, skip=SKIP + ("house",))
    return out


def heat(con, key, by="sector", months=12):
    """Weight against the benchmark month by month, by sector or by share, for one fund."""
    ks = pm.members(con, key)
    if not ks:
        return {"found": False}
    f = B.facts(con)
    ps = sorted({p for k in ks for p in B.base(con)["schemes"][k]["months"]})[-months:]
    cells, names = defaultdict(dict), {}
    for p in ps:
        u = pm.unit(con, key, None, p)
        if not u:
            continue
        sh = pm.filed(u)
        for i in set(sh) | set(u["b"]):
            g = f.get(i, {}).get("sector", "Not classified") if by == "sector" else i
            names[g] = g if by == "sector" else f.get(i, {}).get("symbol", i)
            cells[g][p] = cells[g].get(p, 0) + sh.get(i, 0) - u["b"].get(i, 0)
    rows = [{"name": names[g], "isin": None if by == "sector" else g, "v": [r1(c.get(p, 0)) for p in ps]} for g, c in cells.items()]
    rows.sort(key=lambda r: -max(abs(x) for x in r["v"]))
    out = {"found": True, "cols": [T.month(p) for p in ps], "rows": rows[:24 if by == "sector" else 45], "by": by}
    T.assert_plain(out, skip=SKIP)
    return out


def warm(con):
    first = pm.desk_list(con)["first"]["key"]
    for fn in (lambda: C.universe(con), lambda: houses(con), lambda: skill(con), lambda: season(con, first), lambda: news(con, first)):
        fn()


B.EXTRA.append(warm)


def _selftest(con=None):
    if con is None:
        return
    k = pm.desk_list(con)["first"]["key"]
    s, n, h, m = season(con, k), news(con, k), houses(con), skill(con)
    assert s["found"] and s["rows"] and all(r["days"] is None or r["days"] >= 0 for r in s["rows"]) and s["announced"] <= len(s["rows"])
    assert n["found"] and all("top" in r for r in n["rows"]) and sum(r["top"] for r in n["rows"]) <= 8
    assert len(h["rows"]) >= 40 and all(r["ahead"] <= r["judged"] for r in h["rows"])
    assert sum(m["count"].values()) == len(m["rows"]) and all((r["y"] > 0) == (r["spot"] in ("Stars", "Quiet winners")) for r in m["rows"])
    x = sides(con, sector="Automobiles")
    assert x["found"] and x["over"] + x["under"] <= x["of"]
    g = heat(con, k)
    assert g["found"] and all(len(r["v"]) == len(g["cols"]) for r in g["rows"])


if __name__ == "__main__":
    import sqlite3
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    con = sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    k = pm.desk_list(con)["first"]["key"]
    for nm, fn in (("season", lambda: season(con, k)), ("news", lambda: news(con, k)), ("houses", lambda: houses(con)), ("skill", lambda: skill(con)), ("sides", lambda: sides(con, "INE101A01026")), ("sector", lambda: sides(con, sector="Automobiles")), ("heat", lambda: heat(con, k))):
        t = time.time(); x = fn(); s = json.dumps(x, ensure_ascii=False)
        print(nm, round(time.time() - t, 2), "s", len(s), s[:420])
    _selftest(con)
    print("mine: ok")
