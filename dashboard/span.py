"""The time slider in the left menu: which months it can show, and any page's figures cut to the months chosen.

The slider holds two things: how many months (0 = all we have) and the month they end in ('' = the latest). Pages that read the monthly portfolio files use `cut`;
pages that read prices use `dates`. Both rules are written once, here (and once in span.js for figures already in the browser). Descriptive only.
"""
import re
from bisect import bisect_right
from calendar import monthrange
from pathlib import Path

import boat as B
import notes as N
import rivals as R
import tech
import timeline
import today as T

OWN = N.mark(Path(__file__))


def ask(one):
    """What the slider says: (number of months, last month). Anything odd reads as 'the latest six'."""
    n, e = one("n") or "", one("e") or ""
    return min(120, int(n)) if re.fullmatch(r"\d{1,3}", n) else 6, e if re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", e) else ""


def cut(v, n, e=""):
    """The same rivals answer with only the chosen months in it. `all` keeps the full list for questions such as 'what did the share do in the three months after?'."""
    M = v["months"]
    z = max(1, bisect_right(M, e)) if e else len(M)
    a = max(0, z - n) if n else 0
    keep = set(M[a:z])
    return {**v, "months": M[a:z], "start": M[a - 1] if a else v["start"], "all": M, "late": z == len(M),
            "funds": [{**f, "months": [p for p in f["months"] if p in keep]} for f in v["funds"]]}


def dates(days, n, e=""):
    """First and last session of the window: from the close the window starts from to the close it ends on. `days` is the list of sessions."""
    if not e or e >= days[-1][:7]:
        j = tech.ago(days, n) if n else None
        return days[j if j is not None else 0], days[-1]
    z = bisect_right(days, f"{e}-{monthrange(int(e[:4]), int(e[5:]))[1]}") - 1
    y, m = divmod(int(e[:4]) * 12 + int(e[5:]) - 1 - (n or 999), 12)
    a = bisect_right(days, f"{y}-{m + 1:02d}-31") - 1
    return days[max(a, 0)], days[max(z, 0)]


def first(con, key):
    """Month-end before the first month of files, where the slider begins."""
    s = R.versus(con, key)
    return sessions_end(con, s["start"]) if s.get("months") else "2025-04-30"


def sessions_end(con, m):
    """The last session of month m. Before our first session, the last day of the month: never a date that does not exist (30 February stopped Rankings on 27 Dec 2026)."""
    return max((d for d in sessions(con) if d[:7] <= m), default=f"{m}-{monthrange(int(m[:4]), int(m[5:]))[1]}")


def sessions(con):
    return B.mem(("alldays",), lambda: [r[0] for r in con.execute("SELECT DISTINCT date FROM index_daily WHERE index_name = 'Nifty 500' AND date >= '2019-01-01' ORDER BY date")] or [r[0] for r in con.execute("SELECT DISTINCT date FROM index_daily WHERE date >= '2025-03-20' ORDER BY date")])


def level(con, name, a, z):
    r = [con.execute("SELECT close FROM index_daily WHERE lower(index_name) = lower(?) AND date <= ? ORDER BY date DESC LIMIT 1", (name, d)).fetchone() for d in (a, z)]
    return round(100 * (r[1][0] / r[0][0] - 1), 2) if all(r) and r[0][0] else None


def page(con, key, n, e):
    """The slider's own answer: the months on offer, the fund's result against its benchmark in each, and every share's return over the window."""
    B.fresh(con)
    if key not in B.base(con)["schemes"]:
        return {"found": False}
    v = R.versus(con, key)
    if not v.get("found", True) or not v["months"]:
        return {"found": False}

    def build():
        import front as F
        D, me = sessions(con), next(f for f in v["funds"] if f["me"])
        a, z = dates(D, n, e)
        w, px = cut(v, n, e), {}
        for i in {r[3] for r in v["rows"] if r[3]} | set(F.universe(con, key)):
            x = [con.execute("SELECT adj_close, date FROM price_daily WHERE entity = ? AND date <= ? AND adj_close > 0 ORDER BY date DESC LIMIT 1", (i, d)).fetchone() for d in (a, z)]
            if all(x) and x[0][0] and x[0][1] < x[1][1]:
                px[i] = round(100 * (x[1][0] / x[0][0] - 1), 1)
        gone = {r[3]: j for j, r in enumerate(v["rows"]) if r[3] and r[3] not in px}                 # small shares outside the Nifty 500 have a price file of their own
        if e and e < v["months"][-1]:
            for i, j in gone.items():
                r = [v["r"][p].get(j) for p in w["months"]]
                if None not in r:
                    px[i] = round(timeline.grown(r), 1)
        else:
            px.update({i: round(100 * x, 1) for i, x in R.ohlc_last(con, list(gone), a)[0].items()})
        bm = v["bench"]["name"]
        return {"found": True, "months": v["months"], "gap": [round(me["nav"][p] - v["bench"]["month"][p], 2) if p in me["nav"] and v["bench"]["month"].get(p) is not None else None for p in v["months"]], "fund": me["name"], "bench": bm,
                "files": [w["months"][0], w["months"][-1]], "from": a, "to": z, "say": f"{T.day(a)} to {T.day(z)}", "px": px, "bm": level(con, bm, a, z), "n500": level(con, "Nifty 500", a, z)}
    return B.mem(("span", OWN, key, n, e, sessions(con)[-1]), build)


def _selftest(con):
    v = R.versus(con, "s-uti-utitransportationandlogistics")
    c = cut(v, 3)
    assert c["months"] == v["months"][-3:] and c["start"] == v["months"][-4] and c["late"] and all(set(f["months"]) <= set(c["months"]) for f in c["funds"])
    c = cut(v, 2, v["months"][5])
    assert c["months"] == v["months"][4:6] and c["start"] == v["months"][3] and not c["late"] and cut(v, 0)["start"] == v["start"]
    assert sessions(con)[0] < "2019-02" or not con.execute("SELECT 1 FROM index_daily WHERE index_name = 'Nifty 500' AND date < '2019-02'").fetchone()      # the whole list of days, not the short fallback
    assert sessions_end(con, "2016-02") == "2016-02-29" and sessions_end(con, "2017-02") == "2017-02-28"
    D = ["2026-08-31", "2026-09-30", "2026-10-30", "2026-11-24", "2026-11-30", "2026-12-24"]
    assert dates(D, 1) == ("2026-11-24", "2026-12-24") and dates(D, 1, "2026-10") == ("2026-09-30", "2026-10-30") and dates(D, 2, "2026-10") == ("2026-08-31", "2026-10-30") and dates(D, 0) == (D[0], D[-1])
    one = lambda d: lambda k: d.get(k, "")
    assert ask(one({"n": "3", "e": "2026-08"})) == (3, "2026-08") and ask(one({"n": "3;x", "e": "2026-19"})) == (6, "")
    p = page(con, v["key"], 1, "2026-10")
    i = next(j for j, r in enumerate(v["rows"]) if r[3] == "INE742F01042")      # a whole calendar month gives the same return as the rivals page
    assert abs(p["px"]["INE742F01042"] - v["r"]["2026-10"][i]) < .1 and abs(p["bm"] - v["bench"]["month"]["2026-10"]) < .25 and len(p["gap"]) == len(p["months"])


if __name__ == "__main__":
    import sqlite3
    c = sqlite3.connect(f"file:{(Path(__file__).resolve().parents[1] / 'data/research.db').as_posix()}?mode=ro", uri=True)
    B.load(c)
    _selftest(c)
    x = page(c, "s-uti-utitransportationandlogistics", 3, "")
    print("span self-test passed", x["say"], x["files"], x["bm"], x["n500"], len(x["px"]), x["gap"])
