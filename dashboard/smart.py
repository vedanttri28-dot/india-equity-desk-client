"""Smart money: what fund houses hold, from their public monthly portfolios (scripts/fund_managers.py). Descriptive only.

Nothing here is a test, a call or an input to other code. Counts use each scheme's newest portfolio that was public by today
(announced_at <= now). Overweight / underweight count only schemes measured against the benchmark they print; schemes where
the source substituted NIFTY 500 are counted as holders but not as over or under.
"""
import json
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "scripts")]
import today as T
import explore as E

SKIP = {"isin", "hid", "list", "who", "over", "under", "fund", "house", "name", "symbol"}   # codes the page needs, and names as the files spell them

KIND = {"watch": "On our watch list", "avoid": "On our avoid list", "capped_watch": "Watch, below the list cap", "capped_avoid": "Avoid, below the list cap",
        "paper": "Paper idea"}


def tables(con):
    return con.execute("SELECT 1 FROM sqlite_master WHERE name = 'fund_manager_holding'").fetchone() is not None


def lists(con):
    b = T.body(con, "selective_long_screen") or {}
    out = {}
    for k in ("watch", "avoid", "capped_watch", "capped_avoid"):
        for x in b.get(k) or []:
            out.setdefault(x["isin"], k)
    for (i,) in con.execute("SELECT isin FROM exploratory_log"):
        out.setdefault(i, "paper")
    return out


def latest(con, now):
    """Each scheme's newest public portfolio: (house, fund) -> period, plus the period three months before it when present."""
    rows = con.execute("""SELECT house, fund, max(period) FROM fund_manager_holding NOT INDEXED WHERE superseded_by IS NULL AND announced_at <= ?
                          GROUP BY house, fund""", (now,)).fetchall()
    return {(h, f): p for h, f, p in rows}


def back(p, n=3):
    y, m = map(int, p.split("-"))
    m -= n
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}"


def bench_lists(con):
    """index -> period -> {isin: weight} from the benchmark constituent lists inside the source files."""
    out = {}
    for ix, p, i, w in con.execute("SELECT index_name, period, isin, weight_pct FROM fund_benchmark_weight WHERE isin IS NOT NULL"):
        out.setdefault(ix, {}).setdefault(p, {})[i] = w or 0.0
    return out


def scheme_view(con, now, which):
    """For one portfolio per scheme (which: 0 = newest public, 3 = three months before it): holdings, and over/under per benchmark stock.
    Over/under is counted only for stocks inside the scheme's printed benchmark; a benchmark stock the scheme does not hold is underweight."""
    cur = latest(con, now)
    want = {k: (p if which == 0 else back(p, which)) for k, p in cur.items()}
    bl = bench_lists(con)
    held, meta = {}, {}
    for h, hn, f, mg, p, i, c, w, bm, bb in con.execute("""SELECT house, house_name, fund, managers, period, isin, company, weight_pct, benchmark, benchmark_basis
                                                          FROM fund_manager_holding WHERE superseded_by IS NULL AND announced_at <= ? AND period IN (SELECT value FROM json_each(?))""", (now, json.dumps(sorted(set(want.values()))))):
        if want.get((h, f)) != p:
            continue
        meta[(h, f)] = (hn, mg, bm, bb, p)
        if i:
            held.setdefault((h, f), {})[i] = (held.get((h, f), {}).get(i, (0,))[0] + (w or 0), c)
    pos = {}                                                   # isin -> list of (house, house_name, fund, managers, weight or None, active or None, company)
    for k, (hn, mg, bm, bb, p) in meta.items():
        hs = held.get(k, {})
        bw = {}
        if bb == "printed" and bm in bl:
            ps = [x for x in bl[bm] if back(p, 3) <= x <= p]
            bw = bl[bm][max(ps)] if ps else {}
        for i, (w, c) in hs.items():
            pos.setdefault(i, []).append((k[0], hn, k[1], mg, w, round(w - bw[i], 4) if i in bw else None, c))
        for i, b in bw.items():
            if i not in hs and b > 0:
                pos.setdefault(i, []).append((k[0], hn, k[1], mg, None, -b, None))
    return pos


def stock_rows(con, now):
    if now < (T.now() - timedelta(minutes=5)).isoformat(timespec="seconds"):              # a look at an earlier date is worked out by itself
        return scheme_view(con, now, 0), scheme_view(con, now, 3)
    return tuple(E.cached(k, 1500, lambda n=n: scheme_view(con, now, n)) for k, n in (("smart_now", 0), ("smart_3m", 3)))


def summary(con, now=None):
    now = now or T.now().isoformat(timespec="seconds")
    nm = T.names(con)
    by, prev = stock_rows(con, now)
    lst = lists(con)
    out = []
    for i, rs in by.items():
        hold = [r for r in rs if r[4] is not None]
        if not hold and i not in nm:
            continue
        ow = sum(1 for r in rs if r[5] is not None and r[5] > 0)
        uw = sum(1 for r in rs if r[5] is not None and r[5] < 0)
        pv = [r[5] for r in prev.get(i, []) if r[5] is not None]
        pow_ = (100 * sum(a > 0 for a in pv) / len(pv)) if len(pv) >= 5 else None
        share = (100 * ow / (ow + uw)) if ow + uw else None
        mgr = {}
        for r in rs:
            if r[5] is not None:
                for p in [x.strip() for x in str(r[3] or "").replace(",", "&").split("&") if x.strip()]:
                    mgr.setdefault(p, [0, 0])[0 if r[5] > 0 else 1] += 1
        n = nm.get(i) or {}
        name = n.get("name") or next((r[6] for r in hold if r[6]), i)
        out.append({"isin": i, "symbol": n.get("symbol") or name, "name": name, "holders": len(hold), "houses": len({r[0] for r in hold}), "ow": ow, "uw": uw,
                    "share": None if share is None else round(share), "change": None if share is None or pow_ is None else round(share - pow_),
                    "avg_wt": round(sum(r[4] for r in hold) / len(hold), 2) if hold else None, "list": lst.get(i), "list_name": KIND.get(lst.get(i)),
                    "over": sorted([k for k, v in mgr.items() if v[0] > v[1]])[:8], "under": sorted([k for k, v in mgr.items() if v[1] > v[0]])[:8]})
    return out


def flags(rows):
    """Where the funds' positioning disagrees with our own lists. Information for the reader, never a change to any list."""
    f = []
    for r in rows:
        if r["share"] is None or r["ow"] + r["uw"] < 5 or not r["list"]:
            continue
        if r["list"] == "avoid" and r["share"] >= 60:
            f.append({**r, "why": f"{r['share']}% of measured schemes are overweight a name on our avoid list"})
        elif r["list"] in ("watch", "paper") and r["share"] <= 40:
            f.append({**r, "why": f"Only {r['share']}% of measured schemes are overweight a name we are watching"})
    return f


def managers(con, q=""):
    out = E.cached("smart_team", 900, lambda: teams(con))
    if q:
        ql = q.lower()
        out = [r for r in out if ql in (r["who"] or "").lower() or ql in r["house"].lower()]
    return out


def teams(con):
    rows = con.execute("""SELECT managers, house, count(DISTINCT fund), count(*), sum(verdict = 'Hit'), avg(rel_ret), min(period), max(period)
                          FROM fund_manager_performance WHERE verdict IS NOT NULL AND benchmark_basis = 'printed' GROUP BY managers, house""").fetchall()
    from fund_managers import NAMES
    hn = {**dict(con.execute("SELECT house, max(house_name) FROM fund_manager_holding GROUP BY house")), **NAMES}
    out = [{"who": T.person(m), "hid": h, "house": hn.get(h) or h, "funds": nf, "months": n, "hits": hits, "rate": round(100 * hits / n), "rel": round(100 * rel, 2) if rel is not None else None,
            "from": T.month(a) if hasattr(T, "month") else a, "to": T.month(b) if hasattr(T, "month") else b}
           for m, h, nf, n, hits, rel, a, b in rows if n >= 6 and "not parsed" not in m]
    return sorted(out, key=lambda r: (-r["rate"], -r["months"]))


def cover(con):
    n, s, f, mn, mx, h = con.execute("""SELECT count(*), count(DISTINCT house || fund), max(fetched_at), min(period), max(period), count(DISTINCT house)
                                       FROM fund_manager_holding WHERE superseded_by IS NULL""").fetchone()
    first = con.execute("SELECT min(announced_at) FROM fund_manager_holding").fetchone()[0]
    return (f"{n:,} holdings from {s:,} schemes at {h} fund houses, portfolios {mn} to {mx}. Read {str(f)[:10]} from each house's public monthly portfolio file. "
            f"Weights are as read and not checked by hand (unverified). "
            f"The files give no publication time, so every row counts as public from when it was first seen ({str(first)[:10]}): views of earlier dates show none of it.")


def smart(con, q="", isin=None):
    if not tables(con):
        return {"ready": False, "cover": "No fund-house data is loaded yet. Run scripts/fund_managers.py snapshot, then load."}
    now = T.now().isoformat(timespec="seconds")
    rows = E.cached("smart_rows", 900, lambda: summary(con, now))
    if isin:
        r = next((x for x in rows if x["isin"] == isin), None)
        if not r:
            return {"ready": True, "found": False}
        by = E.cached("smart_now", 900, lambda: scheme_view(con, now, 0))
        held = sorted([x for x in by.get(isin, []) if x[4] is not None], key=lambda r: -r[4])
        out = {"ready": True, "found": True, **{k: r[k] for k in ("symbol", "name", "holders", "houses", "ow", "uw", "share", "change", "list_name")},
               "funds": [{"house": h, "fund": f, "who": T.person(mg), "weight": w, "active": None if a is None else round(a, 2)} for h, hn, f, mg, w, a, c in held[:60]]}
        T.assert_plain(out, skip=SKIP)
        return out
    ql = q.lower().strip()
    pick = [r for r in rows if not ql or ql in r["symbol"].lower() or ql in r["name"].lower() or any(ql in m.lower() for m in r["over"] + r["under"])]
    pick.sort(key=lambda r: (-(r["ow"] + r["uw"]), -r["holders"]))
    out = {"ready": True, "cover": E.cached("smart_cover", 900, lambda: cover(con)), "found": len(pick), "stocks": pick[:60], "flags": flags(rows), "managers": managers(con, q)[:60],
           "notes": ["Overweight means the scheme holds more of the stock than its own benchmark index does; a benchmark stock it does not hold at all is "
                     "underweight. Only stocks inside a scheme's benchmark are counted, and only for schemes whose printed benchmark list is in the files: "
                     "where the source used the Nifty 500 in place of a benchmark it could not find, the scheme counts as a holder only.",
                     "Change compares the overweight share with the same schemes' portfolios three months earlier (shown when at least five were measured then).",
                     "Hit rate follows the source dashboard's rule: each month, the scheme's largest overweight; a hit if it beat the benchmark index by the next "
                     "portfolio date. Recomputed from our prices, before fees, six months or more only. It describes the past and was never tested as a signal.",
                     "Nothing here changes a list, a call, a test or the graduation check. Fund positioning is shown next to our lists for reading only."]}
    T.assert_plain(out, skip=SKIP)
    return out


def _selftest(con=None):
    assert back("2026-02") == "2025-11" and back("2026-11") == "2026-08"
    r = [{"share": 80, "ow": 8, "uw": 2, "list": "avoid"}, {"share": 30, "ow": 3, "uw": 7, "list": "watch"}, {"share": 90, "ow": 2, "uw": 0, "list": "avoid"},
         {"share": 50, "ow": 5, "uw": 5, "list": "watch"}]
    assert [x["list"] for x in flags(r)] == ["avoid", "watch"], "fewer than 5 measured schemes or a split view must not flag"
    if con is not None and tables(con):
        s = smart(con)
        assert s["ready"] and all(x["ow"] <= x["holders"] and (x["share"] is None) == (x["ow"] + x["uw"] == 0) for x in s["stocks"])
        assert con.execute("SELECT count(*) FROM fund_manager_holding WHERE announced_at IS NULL").fetchone()[0] == 0
    print("smart selftest ok")


if __name__ == "__main__":
    _selftest(sqlite3.connect("file:" + str(Path(__file__).parents[1] / "data/research.db") + "?mode=ro", uri=True))
