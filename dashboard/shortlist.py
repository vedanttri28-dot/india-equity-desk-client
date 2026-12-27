"""The background model's own list, kept alive: every share it liked and every share it would avoid, since the day each one was put down.

The model runs by itself in the worker (screen every Monday 19:47, a check of every reason each evening at 20:10, paper scores after each close). This file only reads what it stored and never writes.
Names come and go by themselves: a share that enters the screen appears here with its date, one that leaves stays with the day it left and how it did.

  page(con, key)    both lists, what the mutual funds hold and traded in each name, the running record beside the Nifty 500, and a diary of what changed

Fund figures are shown beside a name. They do not feed the model's screen, its paper scores or any test: the fund files became public to us on 22 December 2026 and have no earlier history.
Every return is measured between two closes, before costs. "Growth the price needs" is the ten-year yearly growth in free cash flow at which a buyer asking 12% a year breaks even at today's price.
"""
import json
import re
from datetime import date, timedelta
from pathlib import Path

import boat as B
import model as M
import notes as N
import today as T
from core import findings, sessions

OWN = N.mark(Path(__file__))
METRIC = {"capex": "spending on plant and equipment", "ebitda margin": "operating margin", "net debt": "net debt", "order book": "order book", "utilisation": "how full its plants are", "market share": "market share", "working capital days": "days of working capital",
          "revenue growth": "sales growth", "volume growth": "volume growth", "gnpa": "bad loans", "nim": "interest margin", "credit cost": "credit cost", "loan growth": "loan growth"}
MISSING = {"Dated catalyst": "No date is set for its next results, so there is no day on which the idea would be proved right or wrong.",
           "Promoter pledge": "The exchange returns no pledge record for it, which is not the same as no pledge.",
           "Valuation reconciled": "The five-year sales growth comes from restated accounts and has not been checked line by line against the original filings.",
           "Liquid, not on ASM": "Too few shares change hands, or the exchange has put it on a watch list.",
           "Cleared by your compliance list": "It is not on the cleared list.",
           "Expected move beats cost and the index": "Buying shares for this reason alone has not been shown to beat the index after costs."}


def who(i, sym, nm, con):
    n = N.person(i, con) or nm.get(i, {}).get("name") or sym
    return sym if n.upper() == sym and not re.search("[AEIOU]", sym) else n          # NMDC, not Nmdc


def last(con):
    return con.execute("SELECT max(date) FROM price_daily WHERE kind = 'stock'").fetchone()[0]


def pct(v):
    return None if v is None else round(100 * v, 1)


def past(con, isins, since):
    """Daily closes on today's share count, dividends in, demerger days neutralised: isin -> {day: close}. And the Nifty 500."""
    import pandas as pd
    from factor_returns import without_demergers
    q = ",".join("?" * len(isins))
    d = pd.read_sql(f"SELECT entity, date, adj_close FROM price_daily WHERE entity IN ({q}) AND date >= ? AND adj_close > 0", con, params=[*isins, since]).pivot_table(index="date", columns="entity", values="adj_close")
    d = without_demergers(con, d)
    return {i: {k: float(v) for k, v in d[i].items() if v == v} for i in d.columns}, dict(con.execute("SELECT date, close FROM price_daily WHERE entity = 'NIFTY500' AND date >= ? AND close > 0", (since,)))


def names(con):
    """Every name the model ever put down, first day first. side, isin -> what it said then."""
    out = {}
    for i, s, side, v, st, at, on, a, wrong in con.execute("SELECT isin, symbol, side, version, status, opened_at, screen_as_of, assumptions_json, invalidate FROM thesis ORDER BY side, isin, version"):
        r = out.setdefault((side, i), {"isin": i, "sym": s, "side": side, "from": at[:10], "then": json.loads(a or "{}"), "left": None})
        r["left"] = at[:10] if st == "closed" else None
        if st != "closed":
            r["wrong"] = wrong
    for sym, side, on, day, px, a1, a5, a20 in con.execute("""SELECT symbol, 'watch', logged_on, entry_ref_date, entry_ref_close, ex_1d_bp, ex_5d_bp, ex_20d_bp FROM paper_long
                                                          UNION ALL SELECT symbol, 'avoid', logged_on, entry_ref_date, entry_ref_close, gap_1d_bp, gap_5d_bp, gap_20d_bp FROM shadow_avoid ORDER BY 3 DESC"""):
        for r in out.values():
            if r["sym"] == sym and r["side"] == side:
                r.update(ref=day, paper=[None if x is None else round(x / (100 if side == "watch" else -100), 1) for x in (a1, a5, a20)])          # share less index on both sides; ends on the first logging, the list is read newest first
    return out


def said(x):
    """What the company said then and now, with both transcripts to open. Findings a person has read and dismissed, or read and found harmless, are left out."""
    L, seen = [], set()
    for e in x.get("evidence") or []:
        if not isinstance(e, dict) or e.get("label") == "false_positive" or "not an adverse" in (e.get("why") or "") or "same capex sentence" in (e.get("why") or ""):
            continue
        m, a, z = METRIC.get((e.get("metric") or "").replace("_", " "), (e.get("metric") or "").replace("_", " ")), e.get("before") or {}, e.get("now") or {}
        turn = e["kind"] == "stated target changed"
        if (m, e["kind"]) in seen or not m and not turn:
            continue
        seen.add((m, e["kind"]))

        def call(q):
            k, words = q.get("call") or {}, (q.get("quote") or "").strip()
            on = T.day(k["call_date"]) if k.get("call_date") else T.month(q["period"]) if re.fullmatch(r"\d{4}-\d\d", q.get("period") or "") else q.get("period")
            return {"on": on, "url": k.get("url"), "quote": words if words and not words.startswith("[") and 20 < len(words) < 420 else None}
        if e.get("label") != "verified":                                    # found by the text reader and never checked by a person: counted, not shown as a reason
            continue
        L.append({"text": "It changed a target it had given." if turn else f"Others in its industry gave a figure for {m} that quarter and it did not." if e["kind"].startswith("peers") else f"It used to give a figure for {m} and did not on this call.",
                  "sure": e.get("label") == "verified", "a": call(a), "z": call(z), "note": T.clean(e["why"]).split(";")[0].rstrip(".") + "." if e.get("label") == "verified" and e.get("why") else None})
    L.sort(key=lambda y: not y["sure"])
    return L[:3]


def held(con, i):
    """Every active equity scheme: who holds it, the five largest by money, and what they did month by month."""
    b, fl = B.base(con), B.flows(con)
    top = []
    for k, s in b["schemes"].items():
        if s["kind"] != "Equity" or s["passive"] or not s["live"]:
            continue
        x = B.positions(con, s["last"]).get(k, {}).get(i)
        if x and x[1]:
            m = (B.moves(con, k) or {}).get(i)
            top.append([s["name"], k, round(x[0], 2), round(x[1]), m[0] if m else None, None if not m or m[1] is None else round(100 * m[1])])
    top.sort(key=lambda r: -r[3])
    r = fl["rows"].get(i, {})
    return {"n": fl["own"].get(i, 0), "of": fl["schemes"], "cr": round(fl["val"].get(i, 0)), "buy": r.get("buy", 0), "sell": r.get("sell", 0), "new": r.get("new", 0), "gone": r.get("gone", 0), "net": round(r.get("net", 0)), "top": top[:5], "months": trend(con).get(i, [])}


def trend(con, n=6):
    """isin -> [month, funds that bought, funds that sold, net crore] for the last months that can be compared with the month before."""
    def build():
        b, out, got = B.base(con), {}, 0
        p = b["newest"]
        for _ in range(12):
            q, used, row = B.back(p), 0, {}
            for k, s in b["schemes"].items():
                if s["kind"] != "Equity" or s["passive"] or p not in s["months"] or q not in s["months"]:
                    continue
                used += 1
                for i, (what, ch, cr) in (B.moves(con, k, p) or {}).items():
                    r = row.setdefault(i, [0, 0, 0.0])
                    r[0] += what in ("New", "Added")
                    r[1] += what in ("Exited", "Trimmed")
                    r[2] += cr
            if used >= 300:                                                   # a month in which most files are missing says nothing
                got += 1
                for i, r in row.items():
                    out.setdefault(i, []).append([p, r[0], r[1], round(r[2])])
            if got == n:
                break
            p = q
        return {i: v[::-1] for i, v in out.items()}
    return B.mem(("listtrend", OWN), build)


def status(r, now, S):
    """Where a name stands on the newest screen."""
    i, k = r["isin"], r["side"]
    a, c = {x["isin"]: x for x in S.get(k) or []}, {x["isin"]: x for x in S.get(f"capped_{k}") or []}
    if i in a:
        return "on", f"On the list, number {a[i]['rank']} of {a[i]['qualifying']} that qualify" if a[i].get("rank") else "On the list"
    if i in c:
        return "below", f"Still qualifies, number {c[i]['rank']} of {c[i]['qualifying']}. The list shows the first {len(a)}"
    other = next((x for x in (S.get("avoid" if k == "watch" else "watch") or []) + (S.get("capped_avoid" if k == "watch" else "capped_watch") or []) if x["isin"] == i), None)
    gone = f"Left the list on {T.day(r['left'])}" if r["left"] else "No longer qualifies"
    if other and k == "watch":
        gone += f". It now meets the rule for shares to avoid, number {other['rank']} of {other['qualifying']}"
    return "left", gone


def unread(i, F, V):
    """The text reader's findings on one share as the page shows them, each with what a person has said about it."""
    out = []
    for e in F.get(i) or []:
        v = V.get(e["id"])
        what = METRIC.get(e["metric"] or "", e["metric"])

        def call(q):
            k, w = q.get("call") or {}, (q.get("quote") or "").strip()
            on = T.day(k["call_date"]) if k.get("call_date") else T.month(q["period"]) if re.fullmatch(r"\d{4}-\d\d", q.get("period") or "") else q.get("period")
            return {"on": on, "url": k.get("url"), "quote": None if not w or w.startswith("[") else w[:417] + ("…" if len(w) > 417 else "")}
        out.append({"id": e["id"], "what": what, "text": "A target it had given may have changed." if e["kind"] == "target" else f"Others in its industry gave a figure for {what} that quarter. The reader found none here." if e["kind"] == "peers" else f"It gave a figure for {what} before. The reader found none on this call.",
                    "a": call(e["before"]), "z": call(e["now"]), "mark": [v[0], T.day(v[1]), v[2]] if v else None})
    return out


def reason(r, x, v, S):
    """The model's own reason, in full sentences, on today's figures where there are any."""
    need, grew, like, L = v.get("need"), v.get("grew"), r["side"] == "watch", []
    if not like and x and (x.get("reasons") or [""])[0].startswith("Verified"):
        L.append("The company changed a target it had given: " + T.clean(x["reasons"][0].removeprefix("Verified: ")).split(";")[0].rstrip(".") + ".")
    if need is not None and grew is not None:
        if like:
            L.append(f"The price asks for less than the company has already done. A buyer at today's price breaks even if free cash flow grows {need:.0f}% a year for ten years; sales grew {grew:.0f}% a year over the last five." if need < grew
                     else f"The price now asks for as much as the company has done, or more: {need:.0f}% a year for ten years, against sales growth of {grew:.0f}% a year over the last five.")
        elif need > grew:
            L.append(f"The price asks for more than the company has managed. A buyer at today's price needs free cash flow to grow {need:.0f}% a year for ten years; sales grew {grew:.0f}% a year over the last five.")
        else:
            L.append(f"The price is not the reason: it needs {need:.0f}% a year for ten years, and sales grew {grew:.0f}% a year over the last five.")
    if v.get("pe") and v.get("peer") and abs(v["pe"] - v["peer"]) > .05:
        L.append(f"It costs {v['pe']:.1f} times last year's profit, against {v['peer']:.1f} for the middle company in its industry.")
    elif v.get("pe"):
        L.append(f"It costs {v['pe']:.1f} times last year's profit, which is the middle of its industry.")
    if like and not x:
        o = next((y for y in (S.get("avoid") or []) + (S.get("capped_avoid") or []) if y["isin"] == r["isin"]), None)
        if o:
            k = re.match(r"(?:Low weight, needs your check: )?(\d+)", (o.get("reasons") or [""])[-1])
            L.insert(0, f"Our text reader found {k[1] if k else 'some'} figures it used to give and did not repeat on its last calls. Nobody has checked them, so they do not count against it. The price still looks low: it needs {need:.0f}% growth a year, and sales grew {grew:.0f}%.")
            L[1:] = []
    return L or ["The model stored no reason."]


def first(t):
    """The first full sentence of a filing's headline."""
    m = re.match(r".{40,}?[.](?=\s+[A-Z]|$)", t)
    return m[0] if m else t[:200].rsplit(" ", 1)[0]


def diary(con, rows):
    """What changed, newest first: arrivals, departures, and any reason that stopped holding."""
    out = []
    for r in rows:
        like = r["side"] == "watch"
        out.append([r["from"], r["isin"], r["name"], "was put on the list of shares it likes" if like else "was put on the list of shares to avoid", 1 if like else -1, None])
        if r.get("back"):
            out.append(["2026-12-27", r["isin"], r["name"], "is back on the list of shares it likes. A finding that nobody has checked no longer takes a share off", 0, None])
        if r["left"] or r.get("gone"):
            out.append([r["left"] or r["gone"], r["isin"], r["name"], "left the list of shares it likes" if like else "left the list of shares to avoid", 0, None])
    nm = {(r["side"], r["isin"]): r["name"] for r in rows}
    for side, i, item, seen, at in con.execute("SELECT t.side, t.isin, k.item, k.observed, min(k.checked_at) FROM thesis_check k JOIN thesis t USING (thesis_id) WHERE k.verdict IN ('breaks', 'flag') AND k.item != 'new_gap' GROUP BY t.side, t.isin, k.item, k.observed"):
        if (side, i) in nm and item in M.CHECK:
            what, f = re.sub(r"^\d+ non-routine filing\(s\), \d+ high: ", "", seen or ""), None
            if item == "filings":
                f = con.execute("SELECT headline, source_url FROM news_item WHERE isin = ? AND announced_at >= date(?, '-10 days') AND substr(headline, 1, 40) = ? ORDER BY announced_at DESC", (i, at[:10], what[:40])).fetchone()
            out.append([at[:10], i, nm[side, i], (M.CHECK[item][:1].lower() + M.CHECK[item][1:]).replace("it made a filing", "made a filing") + (f": {first(T.clean(f[0] if f else what))}" if item == "filings" else ""), 0, f and f[1]])
    for i, d, k, t, u in con.execute(f"SELECT isin, event_date, kind, description, source_url FROM catalyst_calendar WHERE isin IN ({','.join('?' * len(rows))}) AND kind IN ('split', 'bonus', 'demerger', 'rights', 'buyback', 'results') AND event_date BETWEEN ? AND ? GROUP BY isin, event_date, kind", [*(r["isin"] for r in rows), min(r["from"] for r in rows), T.now().date().isoformat()]):
        out.append([d, i, next(r["name"] for r in rows if r["isin"] == i), {"results": "reported its quarter"}.get(k, f"went ex-{k}. Prices here are on the new share count"), 0, u])
    out.sort(key=lambda x: x[0], reverse=True)
    return [[T.day(a), *x] for a, *x in out[:40]]


def may(con, key, i, mandate):
    """What the fund's own rules say about the share: (yes, side, no or ask; the sentence)."""
    try:
        s, x = mandate.may(con, key, i)[:2]
        return [s, x]
    except Exception:                                                          # a draft or a fund without a rulebook
        return None


def ahead(day):
    """The next Monday the screen runs."""
    d = day + timedelta((0 - day.weekday()) % 7)
    return d if d > day or T.now().hour < 20 else d + timedelta(7)


def record(con):
    """The dated record of every change (scripts/list_log.py): rows are only ever added, so the count is enough to see something new."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'list_change'").fetchone():
        return []
    return [list(r) for r in con.execute("SELECT screen_as_of, isin, symbol, was, now, price, price_on, written_at, basis, sha FROM list_change ORDER BY id DESC")]


def page(con, key):
    return B.mem(("shortlist", OWN, M.mark(con), len(record(con)), tuple(sorted(findings.marks(con).items())), key), lambda: _page(con, key))


def _page(con, key):
    import front as F
    import mandate
    import reading
    import rivals
    L, S, nm, E, end = names(con), M.screens(con)[0], T.names(con), reading.every(con), last(con)
    if not L:
        return {"found": False, "why": "The model has not stored a list yet."}
    wait_in = S.get("waiting") or []                                           # new names that meet the rule but have findings nobody has read
    isins = sorted({r["isin"] for r in L.values()} | {x["isin"] for x in wait_in})
    FND, SAID = findings.listing(con, isins, S["as_of"]), findings.said(con) | {int(k): (*v, "checked by the desk's owner") for k, v in (S.get("marks") or {}).items()}
    q = ",".join("?" * len(isins))
    val = {r[0]: {"pe": r[1], "peer": r[2], "need": pct(r[3]), "grew": pct(r[4]), "check": r[5]} for r in con.execute(f"SELECT isin, pe, peer_pe, implied_g_12, sales_cagr_5y, pe_check FROM valuation_snapshot WHERE isin IN ({q})", isins)}
    px, ix = past(con, isins, (date.fromisoformat(min(r.get("ref") or r["from"] for r in L.values())) - timedelta(10)).isoformat())
    days = sorted(d for d in ix if d <= end)
    when = {}
    for i, d, t, u in con.execute(f"SELECT isin, event_date, description, source_url FROM catalyst_calendar WHERE isin IN ({q}) AND kind = 'results' AND event_date >= ? ORDER BY event_date DESC", [*isins, T.now().date().isoformat()]):
        when[i] = {"on": T.day(d), "url": u}
    pledge = {i: (a, d) for i, a, d in con.execute(f"SELECT isin, pct_promoter_shares_pledged, shp_quarter FROM pledge_snapshot WHERE isin IN ({q}) ORDER BY announced_at", isins)}
    unit = con.execute(f"SELECT entity, close FROM price_daily WHERE entity IN ({q}) AND date = ?", [*isins, end]).fetchall()
    now = dict(unit)
    try:
        v = rivals.versus(con, key)
        U, riv = F.universe(con, key), sum(1 for f in v["funds"] if f["files"] and not f["me"])
    except Exception:                                                          # a fund without a readable file still gets the list
        U, riv = {}, 0
    seen = {x["isin"]: x for k in ("watch", "avoid", "capped_watch", "capped_avoid") for x in S.get(k) or []}
    out = []
    for (side, i), r in L.items():
        ref = r.get("ref") or max(d for d in days if d < r["from"])
        a, z = px.get(i, {}).get(ref), px.get(i, {}).get(end)
        r["gone"], x = r["left"], seen.get(i)
        if x and not (x in (S.get(side) or []) or x in (S.get(f"capped_{side}") or [])):
            x = None
        st, stt = status(r, now, S)
        vl = val.get(i, {})
        ck = unread(i, FND, SAID)
        todo = sum(1 for e in ck if not e["mark"])
        if st != "left" and r["left"]:                                         # it dropped below the shown names for a while and never stopped qualifying
            r["left"], r["back"] = None, bool(ck)
        if side == "watch" and st == "left" and ck and not any(e["mark"] and e["mark"][0] == "true" for e in ck) and None not in (vl.get("need"), vl.get("grew"), vl.get("pe"), vl.get("peer")) and vl["need"] < vl["grew"] and vl["pe"] < vl["peer"]:
            st, r["left"], r["back"] = "below", None, True                     # it still meets the price rule, and only findings nobody has marked true took it off: since 27 December 2026 that is not enough
            stt = "Stays on the list while its findings wait to be checked" if todo else "Its findings were checked and turned out false, so it stays"
        ch, ic = (100 * (z / a - 1) if a and z else None), (100 * (ix[end] / ix[ref] - 1) if ref in ix and end in ix else None)
        rd = E.get(i) or {}
        raw = dict(con.execute("SELECT date, close FROM price_daily WHERE entity = ? AND date IN (?, ?)", (i, ref, end)))
        row = {"isin": i, "sym": r["sym"], "name": who(i, r["sym"], nm, con), "sector": nm.get(i, {}).get("sector") or "", "side": side, "from": r["from"], "left": r["left"], "since": T.day(ref), "st": st, "status": stt, "back": r.get("back"), "gone": r["gone"],
               "p0": raw.get(ref), "p1": raw.get(end), "ch": None if ch is None else round(ch, 1), "ix": None if ic is None else round(ic, 1), "gap": None if ch is None or ic is None else round(ch - ic, 1), "paper": r.get("paper") or [None] * 3,
               "need": vl.get("need"), "need0": pct(r["then"].get("implied_growth")), "grew": vl.get("grew"), "pe": vl.get("pe") and round(vl["pe"], 1), "peer": vl.get("peer") and round(vl["peer"], 1),
               "why": reason(r, x, vl, S), "checks": ck, "todo": todo, "said": said(x) if x and side == "avoid" else [], "may": may(con, key, i, mandate), "miss": [MISSING[c["item"]] for c in (x or {}).get("checks") or [] if c.get("ok") is False and c["item"] in MISSING],
               "wrong": ("It would be wrong if the next results grow slower than the price needs, or if the share closes below its lowest point of the year." if side == "watch" else "It would be wrong if the next results grow as fast as the price needs."),
               "next": when.get(i), "pledge": [round(pledge[i][0], 2), T.month(pledge[i][1][:7])] if i in pledge and pledge[i][0] is not None else None,
               "read": [rd.get("case"), rd.get("word"), rd.get("line"), rd.get("yes"), rd.get("no")] if rd.get("case") else None, "against": [s["text"] for s in rd.get("six") or [] if s["v"] == (-1 if side == "watch" else 1)][:3],
               "funds": held(con, i), "me": [round(U[i][3], 2), round(U[i][2], 2)] if i in U else None}
        out.append(row)
    order = {"on": 0, "below": 1, "left": 2}
    rank = lambda r: (order[r["st"]], next((x.get("rank") or 99 for k in (r["side"], f"capped_{r['side']}") for x in S.get(k) or [] if x["isin"] == r["isin"]), 99))
    out.sort(key=rank)
    start = min(days.index(max(d for d in days if d <= (L[r["side"], r["isin"]].get("ref") or r["from"]))) for r in out)
    xs, line = days[start:], {"watch": [100.0], "avoid": [100.0], "ix": [100.0]}
    for d0, d1 in zip(xs, xs[1:]):                                             # each group: the plain average of the names that were already down the evening before
        line["ix"].append(line["ix"][-1] * ix[d1] / ix[d0])
        for g in ("watch", "avoid"):
            m = [px[r["isin"]][d1] / px[r["isin"]][d0] for r in out if r["side"] == g and (L[g, r["isin"]].get("ref") or r["from"]) <= d0 and (not r["left"] or d0 < r["left"]) and d0 in px.get(r["isin"], {}) and d1 in px[r["isin"]]]
            line[g].append(line[g][-1] * (sum(m) / len(m) if m else 1))
    waiting = [{"isin": x["isin"], "name": who(x["isin"], x["symbol"], nm, con), "checks": unread(x["isin"], FND, SAID)} for x in wait_in]
    nxt = [{"isin": x["isin"], "name": who(x["isin"], x["symbol"], nm, con), "side": k, "rank": x["rank"], "of": x["qualifying"]} for k in ("watch", "avoid") for x in [x for x in S.get(f"capped_{k}") or [] if k == "watch" or not M.hearsay(x)][:12] if (k, x["isin"]) not in L]
    done = sum(r["paper"][2] is not None for r in out)
    wait = sorted(sessions.add_sessions(L[r["side"], r["isin"]]["ref"], 20).isoformat() for r in out if r["paper"][2] is None and L[r["side"], r["isin"]].get("ref"))
    loose = sum(1 for x in seen.values() for e in x.get("evidence") or [] if isinstance(e, dict) and e.get("label") == "needs_human_confirmation")
    fl = B.flows(con)
    run = date.fromisoformat(S["as_of"])
    due = ahead(T.now().date())
    res = {"found": True, "rows": out, "on": T.day(S["as_of"]), "old": (T.now().date() - run).days > M.STALE, "checked": T.day((con.execute("SELECT max(checked_at) FROM thesis_check").fetchone()[0] or S["as_of"])[:10]), "prices": T.day(end), "due": T.day(due.isoformat()), "month": T.month(fl["month"]), "schemes": fl["schemes"],
           "line": {"x": xs, **{k: [round(v, 2) for v in y] for k, y in line.items()}}, "done": done, "first": wait and T.day(wait[0]), "loose": loose, "since": T.day(min(r["from"] for r in out)), "diary": diary(con, out), "next": nxt[:10], "rivals": riv, "waiting": waiting,
           "moved": M.moved(con), "warn": M.warnings(con), "log": record(con),
           "src": [["The two lists", f"Our own model's weekly screen of the Nifty 500, last run {T.day(S['as_of'])}", "ours"], ["Growth the price needs, and price to profit", "Yearly accounts as collected by Screener, restated, with the latest close", "https://www.screener.in", "outside"],
                   ["What companies said", "Results-call transcripts filed with the NSE, linked beside each line", "filed"], ["Prices", f"NSE closing prices to {T.day(end)}, dividends in the shares and not in the index", "https://www.nseindia.com/all-reports", "filed"],
                   ["What mutual funds hold and traded", f"Each fund house's monthly portfolio file, {T.month(fl['month'])}, {fl['schemes']} active equity schemes", "filed"], ["Result dates and pledges", "NSE board-meeting and pledge disclosures", "https://www.nseindia.com/companies-listing/corporate-filings-board-meetings", "filed"]]}
    T.assert_plain(res, skip=B.SKIP + ("sym", "quote", "gone", "mark", "id", "note", "may", "side", "st", "from", "left", "x", "text", "why", "src", "diary", "next", "log"))
    return res


def _selftest(con=None):
    import sqlite3
    c = con or sqlite3.connect(f"file:{(T.ROOT / 'data' / 'research.db').as_posix()}?mode=ro", uri=True)
    p = page(c, "s-uti-utitransportationandlogistics")
    R = p["rows"]
    like, bad = [r for r in R if r["side"] == "watch"], [r for r in R if r["side"] == "avoid"]
    assert p["found"] and len(like) >= 6 and len(bad) >= 11
    want = {i for i, in c.execute("SELECT DISTINCT isin FROM thesis")}
    assert {r["isin"] for r in R} == want                                      # nothing the model ever put down is dropped
    S = M.screens(c)[0]
    for k in ("watch", "avoid"):
        assert {x["isin"] for x in S[k]} <= {r["isin"] for r in R if r["side"] == k and r["st"] == "on"} | {x["isin"] for x in S[k] if x["isin"] not in want}
    for r in R:
        assert r["why"] and all(s.endswith(".") for s in r["why"]) and r["funds"]["of"] > 300
        assert r["gap"] is None or abs(r["gap"] - (r["ch"] - r["ix"])) < .11
    b = next((r for r in R if r["sym"] == "BOSCHLTD"), None)                   # split and bonus of 23 December 2026: 20 new shares for one
    assert b is None or (b["p0"] < 5000 and b["ch"] > -40)
    for r in R:                                                                # a finding nobody has read never takes a share off the liked list by itself
        assert r["todo"] == sum(1 for e in r["checks"] if not e["mark"]) and not (r["back"] and any((e["mark"] or [0])[0] == "true" for e in r["checks"]))
    t = next((r for r in R if r["sym"] == "TCS" and r["side"] == "watch"), None)
    assert t is None or t["st"] != "left" or not t["todo"] or t["need"] >= t["grew"] or t["pe"] >= t["peer"]
    n = len(p["line"]["x"])
    assert n == len(p["line"]["watch"]) == len(p["line"]["avoid"]) == len(p["line"]["ix"]) and p["line"]["ix"][0] == 100
    return len(like), len(bad)


if __name__ == "__main__":
    import sqlite3
    import time
    c = sqlite3.connect(f"file:{(T.ROOT / 'data' / 'research.db').as_posix()}?mode=ro", uri=True)
    print("saved figures", B.load(c))
    t = time.time()
    p = page(c, "s-uti-utitransportationandlogistics")
    print(round(time.time() - t, 1), "s", len(json.dumps(p)), "bytes")
    for r in p["rows"]:
        print(r["side"], "|", r["name"], "|", r["status"], "|", r["since"], r["p0"], r["p1"], r["ch"], r["ix"], r["gap"], r["paper"], "|", " ".join(r["why"]), "|", [(s["text"], s["sure"], s["a"]["on"], s["z"]["on"]) for s in r["said"]], "|", r["miss"], "|", {k: v for k, v in r["funds"].items() if k != "top"}, r["funds"]["top"][:2], r["me"], r["next"], r["read"])
    print(p["line"], p["next"], p["diary"], p["moved"], p["due"], sep="\n")
    print("shortlist ok:", _selftest(c))
