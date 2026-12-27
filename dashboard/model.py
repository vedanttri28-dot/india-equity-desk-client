"""What our own research model says today, for the fund desk.

The model runs by itself in the worker: the weekly screen, the daily thesis checks, the paper scores and the weekly hedge run. This file only reads what it stored and never writes, so nothing
on a page can disturb it.

  mark(con)          changes when the model has written something new; recommendations are keyed on it
  views(con)         share -> what the model says about it now
  point(con, isin)   the same as a point for or against
  gate(con, isin)    the check that stops a purchase
  brief(con, key)    the model's week for one fund: lists, what changed, market warnings, its record, its hedge run

How it changes a recommendation (fixed rules, no new score): a share on the avoid list is never put forward as a purchase and comes first among the sales if the fund holds it; a share on the watch
list is always checked and comes first among the purchases if the evidence is at least level; the longer avoid list is a mild point. The rating is left alone, because the model's lists use the
same price and growth figures and adding them would count those twice.
"""
import statistics as st
from datetime import date, timedelta

import boat as B
import today as T

STALE = 10          # days; the screen runs weekly
LABEL = {"avoid": "Model: avoid", "watch": "Model: watching", "lean": "Model: mild caution", "paper": "Model: paper test"}
CHECK = {"results": "Its sales no longer support what the price needs", "price": "It fell to a 52-week low", "new_gap": "Our text reader found a figure it did not repeat, and nobody has checked it", "pledge": "Promoters have pledged shares", "filings": "It made a filing that needs reading"}


def mark(con):
    return tuple(con.execute("""SELECT (SELECT max(computed_at) FROM selective_long_screen), (SELECT max(rowid) FROM thesis), (SELECT max(rowid) FROM thesis_check), (SELECT max(computed_at) FROM policy_state),
                                (SELECT count(*) FROM exploratory_log), (SELECT max(scored_at) FROM paper_long), (SELECT max(scored_at) FROM shadow_avoid), (SELECT max(computed_at) FROM fund_hedge_q)""").fetchone())


def screens(con):
    """The newest screen and the one before it."""
    import json
    r = [json.loads(x) for (x,) in con.execute("SELECT body_json FROM selective_long_screen ORDER BY as_of DESC LIMIT 2")]
    return (r + [{}, {}])[:2]


def age(con):
    d = screens(con)[0].get("as_of")
    return None if not d else (T.now().date() - date.fromisoformat(d)).days


def flags(con, days=14):
    """Open theses whose newest check, inside two weeks, came out against them. isin -> [(item, day)]"""
    cut, out = (T.now().date() - timedelta(days)).isoformat(), {}
    for i, item, v, at in con.execute("""SELECT t.isin, c.item, c.verdict, max(c.checked_at) FROM thesis_check c JOIN thesis t USING (thesis_id)
            WHERE t.version = (SELECT max(version) FROM thesis u WHERE u.isin = t.isin AND u.side = t.side) AND t.status = 'open' GROUP BY t.isin, c.item""").fetchall():
        if v in ("breaks", "flag") and at[:10] >= cut and item in CHECK:
            out.setdefault(i, []).append((item, at[:10]))
    return out


def hearsay(x):
    """On the longer avoid list only for findings nobody has read. Screens up to 21 December 2026 counted those; since then they count for nothing."""
    return all("found by a text detector, needs your check" in r for r in x.get("reasons") or [""])


def views(con):
    def build():
        b, fl, out = screens(con)[0], flags(con), {}
        when = T.day(b["as_of"]) if b.get("as_of") else None
        price = lambda v: f"The price needs {100 * v['implied_g_12']:.0f}% growth a year; sales grew {100 * v['sales_cagr_5y']:.0f}% a year over five years." if v and v.get("implied_g_12") is not None and v.get("sales_cagr_5y") is not None else ""
        for x in b.get("watch") or []:
            out[x["isin"]] = {"view": "watch", "text": price(x.get("valuation")) or T.clean(x.get("evidence", "")), "sure": False}
        for x in b.get("capped_watch") or []:
            out.setdefault(x["isin"], {"view": "watch", "text": price(x.get("valuation")) or T.clean(x.get("evidence", "")), "sure": False})
        for x in b.get("avoid") or []:
            r = x.get("reasons") or [""]
            sure = r[0].startswith("Verified")
            out[x["isin"]] = {"view": "avoid", "text": T.clean(r[0].removeprefix("Verified: ")).split(";")[0].rstrip(".") + ".", "sure": sure}
        for x in b.get("capped_avoid") or []:
            if hearsay(x):
                continue
            out.setdefault(x["isin"], {"view": "lean", "text": f"Number {x['rank']} of {x['qualifying']} shares that meet its avoid rule.", "sure": False})
        for i, s in con.execute("SELECT isin, setup FROM exploratory_log ORDER BY logged_at"):
            out.setdefault(i, {"view": "paper", "text": "It is following this share on paper only, to see whether its rule works.", "sure": False})
        for i, v in out.items():
            v.update(label=LABEL[v["view"]], on=when, flags=[f"{CHECK[k]} ({T.day(d)})" for k, d in fl.get(i, [])])
        return out
    return B.mem(("model", mark(con)), build)


def point(con, isin):
    """(helps a buyer?, size, name, text) or None."""
    v = views(con).get(isin)
    if not v or v["view"] == "paper":
        return None
    broke = " " + ". ".join(v["flags"]) + "." if v["flags"] else ""
    if v["view"] == "watch":
        return True, 1 if v["flags"] else 2, "Our model is watching it", v["text"] + broke
    return False, 1 if v["view"] == "lean" else 3 if v["sure"] else 2, "Our model would avoid it" if v["view"] == "avoid" else "On our model's longer avoid list", v["text"] + broke


def gate(con, isin):
    n, v = age(con), views(con).get(isin)
    if n is None or n > STALE:
        return {"name": "Our model", "ok": None, "text": "It has not run for " + (f"{n} days" if n else "a while") + ", so its view is too old to rely on."}
    if v and v["view"] == "avoid":
        return {"name": "Our model", "ok": False, "text": "It is on the model's avoid list. " + v["text"]}
    return {"name": "Our model", "ok": True, "text": {"watch": "It is on the model's watch list.", "lean": "Not on the avoid list itself, but it meets the same rule. " + (v or {}).get("text", ""), "paper": "The model is testing it on paper."}[v["view"]] if v else "The model has nothing against it, and nothing for it."}


def moved(con):
    """What the newest screen changed against the one before."""
    a, b = screens(con)
    if not b:
        return []
    side = lambda s, k: {x["isin"]: x["symbol"] for x in s.get(k) or []}
    out = []
    for k, new, gone in (("avoid", "now avoids", "no longer has {} among its top avoids"), ("watch", "started watching", "stopped watching")):
        x, y = side(a, k), side(b, k)
        add, off = [x[i] for i in x if i not in y], [y[i] for i in y if i not in x]
        if add:
            out.append(f"It {new} {T.joined(add)}.")
        if off:
            out.append(f"It {gone.format(T.joined(off))}." if "{}" in gone else f"It {gone} {T.joined(off)}.")
    return out


def record(con):
    """How its earlier names did against the Nifty 500, only where 20 sessions have closed."""
    n, sc = con.execute("SELECT count(*), count(ex_20d_bp) FROM paper_long").fetchone()
    m, sm = con.execute("SELECT count(*), count(gap_20d_bp) FROM shadow_avoid").fetchone()
    if sc + sm < 10:
        return f"Unproven. It has {n} watched and {m} avoided names on paper, and {'none has' if not sc + sm else f'only {sc + sm} have'} finished the 20 sessions it is judged on."
    w, a = ([r[0] for r in con.execute(q)] for q in ("SELECT ex_20d_bp FROM paper_long WHERE ex_20d_bp IS NOT NULL", "SELECT gap_20d_bp FROM shadow_avoid WHERE gap_20d_bp IS NOT NULL"))
    say = lambda L, s: f"{s}: {len(L)} finished, middle result {st.median(L) / 100:+.1f} points against the Nifty 500 over 20 sessions." if L else ""
    return " ".join(x for x in (say(w, "Watched"), say(a, "Avoided")) if x).replace("-", "\u2212")


def cover(con, key):
    """The weekly run on falling and rising quarters: its newest line for one fund."""
    r = con.execute("SELECT as_of, quarters, fut, fut_w, fall_raw, fall_hedged, rise_raw, rise_hedged FROM fund_hedge_q WHERE key = ? ORDER BY as_of DESC LIMIT 1", (key,)).fetchone()
    if not r or r[2] is None or None in r[4:]:
        return None
    p = lambda v: f"{100 * v:+.1f}%".replace("-", "\u2212")
    return {"on": T.day(r[0]), "text": f"Over {r[1]} quarters, selling {r[2]} futures against the fund's whole market part would have moved its average falling quarter from {p(r[4])} to {p(r[5])}, and its average rising quarter from {p(r[6])} to {p(r[7])}."}


def warnings(con):
    f = (T.body(con, "policy_state").get("regime") or {}).get("flags") or {}
    return {"on": [k for k, v in f.items() if v.get("on")], "off": sum(v.get("on") is False for v in f.values()), "unknown": sum(v.get("on") is None for v in f.values()), "of": len(f)}


def brief(con, key, w, b, f):
    s, n, V, wn = screens(con)[0], age(con), views(con), warnings(con)
    row = lambda i: {"isin": i, "symbol": f[i]["symbol"], "w": round(w.get(i, 0), 2), "b": round(b.get(i, 0), 2), **{k: V[i][k] for k in ("view", "label", "text", "sure", "flags")}}
    mine = [row(i) for i in V if i in f and (i in w or i in b) and V[i]["view"] in ("avoid", "watch")]
    calls = s.get("calls") or 0
    calls = calls if isinstance(calls, int) else len(calls)
    warn = f"{T.joined(wn['on'])}." if wn["on"] else f"No market warning is on ({wn['off']} of {wn['of']} checked and quiet{', ' + str(wn['unknown']) + ' without enough data' if wn['unknown'] else ''})."
    return {"on": T.day(s["as_of"]) if s.get("as_of") else None, "old": n is None or n > STALE, "calls": calls,
            "head": ("It has no buy candidate." if not calls else f"It has {calls} buy candidate{'s' if calls > 1 else ''}.") + f" It is watching {len(s.get('watch') or [])} shares and would avoid {len(s.get('avoid') or [])}.",
            "moved": moved(con), "mine": sorted(mine, key=lambda r: (r["view"] != "avoid", -r["w"], -r["b"])), "warn": warn, "warned": bool(wn["on"]), "record": record(con), "cover": cover(con, key),
            "rule": "A share it would avoid is never put forward to buy. If you hold one, it comes first under sales. A share it is watching is always checked, and comes first if the evidence is at least level. The rating does not change, because the model uses the same price and growth figures."}


def _selftest(con):
    V = views(con)
    s = screens(con)[0]
    assert all(V[x["isin"]]["view"] == "avoid" and gate(con, x["isin"])["ok"] is not True for x in s.get("avoid") or [])
    assert all(V[x["isin"]]["view"] == "watch" for x in s.get("watch") or [] if x["isin"] not in {y["isin"] for y in s.get("avoid") or []})
    assert all(point(con, i) is None or point(con, i)[0] == (V[i]["view"] == "watch") for i in V)
    T.assert_plain([V, moved(con), record(con), warnings(con)], skip=B.SKIP + ("view",))
    return len(V)


if __name__ == "__main__":
    import sqlite3
    c = sqlite3.connect(f"file:{(T.ROOT / 'data' / 'research.db').as_posix()}?mode=ro", uri=True)
    B.fresh(c)
    print("model ok:", _selftest(c), "shares with a view")
    print(moved(c), record(c), warnings(c), flags(c), sep="\n")
    for i, v in list(views(c).items())[:18]:
        print(i, v["label"], "|", v["text"], v["flags"])
