"""Three research views for the page: the world map of macro links, what calls reveal, and the long-term view.

Nothing here is a tested signal. The map redraws the stored link table; candor shows what the detectors already stored;
the long-term view applies fixed cut-offs (LT below, judgement, not fitted to returns) to today's restated vendor figures, so it must
never be used for a past date. Read-only.
"""
import json
import re
import statistics as st
import sys
from datetime import date
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import explore as E                                                            # noqa: E402
import today as T                                                              # noqa: E402

# ---------- world map ----------
FACTORS = {"conflict": ("Middle East conflict", ["geo_risk", "brent"], "Conflict worsens", "Conflict eases"), "brent": ("Crude oil", ["brent"], "Crude rises", "Crude falls"),
           "inr_usd": ("Dollar against rupee", ["inr_usd"], "Rupee weakens", "Rupee strengthens"), "us": ("US yields and risk mood", ["us10y", "global_risk_off"], "Yields and fear rise", "Yields and fear fall"),
           "china_export_curbs": ("China export curbs", ["china_export_curbs"], "Curbs tighten", "Curbs ease"), "tariffs": ("US tariffs", ["tariffs"], "Tariffs rise", "Tariffs fall"),
           "repo": ("RBI rates", ["repo"], "Rates rise", "Rates fall"), "monsoon": ("Monsoon", ["monsoon"], "Good rains", "Poor rains"),
           "govt_capex": ("Government spending", ["govt_capex"], "Spending rises", "Spending falls"), "gold": ("Gold", ["gold"], "Gold rises", "Gold falls")}
# written for this chart only: never read by the news linker, the forward set or any test
MAP_ONLY = {"tariffs": [{"driver": "tariffs", "sector": s, "direction": "negative", "magnitude": m, "channel": w, "disclosure": None, "speed": "slow"} for s, m, w in (
    ("textiles", 3, "Garments and home textiles sold to US buyers become dearer"), ("auto_components", 2, "Parts exported to US vehicle makers"), ("jewellery", 2, "Cut stones and jewellery exports"),
    ("chemicals", 1, "Specialty chemical exports"), ("metals", 1, "Steel and aluminium duties, and diverted supply"))]}
SIGN = {"positive": 1, "negative": -1}
MAX_DIRECT, MAX_LINKED, MAX_STOCKS = 6, 4, 7


def worldmap(con, key, way=1):
    name, drv, up, down = FACTORS[key]
    d, nm, mem = T.now().date().isoformat(), T.names(con), E.members(con)
    rl = T.rows(con, "SELECT driver, sector, direction, magnitude, channel, disclosure, speed FROM transmission_rule WHERE path = 'direct' AND sector NOT LIKE 'driver:%' ORDER BY magnitude DESC, driver")
    rl = [r for k in drv for r in (MAP_ONLY.get(k) or [x for x in rl if x["driver"] == k])]
    sec = lambda s: T.SECTORS.get(s, T.clean(s))
    tone = lambda v: "good" if v > 0 else "bad" if v < 0 else "mixed"
    nodes, edges, rows, by = [], [], [], {}
    for r in rl:
        by.setdefault(r["sector"], []).append(r)
    keep = sorted(by, key=lambda s: -sum(r["magnitude"] for r in by[s]))[:MAX_DIRECT]
    if len(drv) > 1:
        nodes.append({"id": "top", "col": 0, "name": name, "tone": "news", "word": up if way > 0 else down})
    label = {k: E.D[k][0] if k in E.D else name for k in drv}
    for k in drv:
        nodes.append({"id": "d:" + k, "col": 1, "name": label[k], "tone": "grey", "key": k if k in E.D else None, "word": "up" if way > 0 else "down"})
        if len(drv) > 1:
            edges.append({"a": "top", "b": "d:" + k, "sign": 0, "solid": False, "w": 1})
    net = {}
    for s in keep:
        net[s] = way * sum(SIGN.get(r["direction"], 0) * r["magnitude"] for r in by[s])
        nodes.append({"id": "s:" + s, "col": 2, "name": sec(s), "tone": tone(net[s]), "key": s})
        for r in by[s]:
            k, sg = r["driver"], way * SIGN.get(r["direction"], 0)
            edges.append({"a": "d:" + k, "b": "s:" + s, "sign": sg, "solid": bool(r["disclosure"]), "w": r["magnitude"]})
            past = search = None
            if k in E.SERIES and s in E.SECTOR_INDEX:
                x = E.history(con, k, s, way, d)["stats"][5]
                if x["n"] >= E.A["min_cases"]:
                    past = f"Beat the Nifty 50 in {x['up']} of {x['n']} past cases over five days; median {x['median']:+.1f}%"
                tr = E.trial(con, k, s, d)
                if tr:
                    search = "Stood out in the past search, not confirmed on new cases" if abs(tr["t"] or 0) > 3 and tr["q"] is not None and tr["q"] <= .05 and tr["stable"] else "Searched across past shocks: no reliable effect"
            rows.append({"from": label[k], "to": sec(s), "sector": s, "tone": tone(sg), "why": T.clean(r["channel"]), "filed": bool(r["disclosure"]),
                         "speed": {"fast": "Days", "slow": "Quarters"}.get(r["speed"], "Not known"), "past": past or "Too few past cases to count", "search": search or "Never tested"})
    linked = []
    for x in T.rows(con, "SELECT from_sector AS a, to_sector AS b, direction, channel FROM sector_link"):
        if x["a"] in keep and x["b"] not in keep and net[x["a"]] and (x["b"] in linked or len(linked) < MAX_LINKED):
            sg = SIGN.get(x["direction"], 0) * (1 if net[x["a"]] > 0 else -1)
            if x["b"] not in linked:
                linked.append(x["b"])
                net[x["b"]] = 0
                nodes.append({"id": "s:" + x["b"], "col": 3, "name": sec(x["b"]), "tone": "", "key": x["b"]})
            net[x["b"]] += sg
            edges.append({"a": "s:" + x["a"], "b": "s:" + x["b"], "sign": sg, "solid": False, "w": 1})
            rows.append({"from": sec(x["a"]), "to": sec(x["b"]), "sector": x["b"], "tone": tone(sg), "why": T.clean(x["channel"]), "filed": False, "speed": "Quarters", "past": "Second step: no past cases counted", "search": "Never tested"})
    for n in nodes:
        if n["col"] == 3:
            n["tone"] = tone(net[n["key"]])
    top = {}
    for k in drv:
        for e in E.exposed(con, "inr_usd" if k == "tariffs" else k, [r for r in rl if r["driver"] == k], nm, d):
            if k != "tariffs" or e["share"] > 0:
                top.setdefault(e["key"], []).append((e, k))
    stocks, used = [], set()
    for turn in (0, 1):                      # one company per sector first, then a second where filings name one
        for s in keep + linked:
            have = [x for x in top.get(s, []) if x[0]["isin"] not in used]
            big = sorted((i for i in mem.get(s, []) if i in nm and nm[i]["cr"] and i not in used), key=lambda i: -nm[i]["cr"])
            if len(stocks) >= MAX_STOCKS or not (have or (turn == 0 and big)):
                continue
            e, k = have[0] if have else (None, None)
            i = e["isin"] if e else big[0]
            used.add(i)
            v = way * (1 if e["share"] > 0 else -1) if e and k == "inr_usd" else net[s]      # for currency, the company's own net position decides
            stocks.append({"isin": i, "symbol": nm[i]["symbol"], "name": nm[i]["name"], "sector": sec(s), "tone": tone(v),
                           "why": (e["text"] + (f" ({e['note']})" if e["note"] else "")) if e else "Largest in its sector; no filing figure for this factor", "filed": bool(e)})
            nodes.append({"id": "k:" + i, "col": 4, "name": nm[i]["symbol"], "tone": tone(v), "key": i, "full": nm[i]["name"], "word": "filed exposure" if e else "largest"})
            edges.append({"a": "s:" + s, "b": "k:" + i, "sign": 0, "solid": bool(e), "w": 1})
    chain = [f"{T.clean(c)}: {E.D[t[7:]][0] if t[7:] in E.D else T.clean(t[7:])}" for k in drv for t, c in con.execute("SELECT sector, channel FROM transmission_rule WHERE driver = ? AND sector LIKE 'driver:%'", (k,)) if t[7:] not in drv]
    out = {"key": key, "name": name, "way": way, "up": up, "down": down, "factors": [{"key": k, "name": v[0]} for k, v in FACTORS.items()], "nodes": nodes, "edges": edges, "rows": rows, "stocks": stocks, "chain": chain,
           "more": len(by) - len(keep), "solid": sum(r["filed"] for r in rows),
           "note": "These tariff links were written for this chart. No stored rule, news tag or test uses them, and filings give foreign earnings as a whole, not US sales." if key == "tariffs" else None}
    T.assert_plain(out, skip=E.SKIP + ("a", "b"))
    return out


# ---------- what calls reveal ----------
WHAT = {"disappearance": "Stopped giving a figure", "moving_target": "Moved a target", "measure_switch": "Changed how a target is measured", "peer_asymmetry": "Leaves out a figure its peers give"}
MEASURE = [("answer_discipline", "Answers that gave the kind of figure asked for", "pct"), ("answer_deflection", "Answers that put the question off", "pct"), ("specificity", "Numbers given, per 1,000 words", "num"),
           ("hedging", "Careful words (may, could, expect), per 1,000 words", "num"), ("promo_ratio", "Promotional words for each number given", "num"), ("blame_ratio", "Explanations that point outside the company", "pct")]
VOICE = [("wpm", "Words a minute"), ("pauses_per_min", "Pauses a minute"), ("long_pause_2s", "Pauses over two seconds"), ("hesitation_per_100w", "Hesitations per 100 words"), ("f0_median_hz", "Voice pitch (Hz)"), ("jitter_local_pct", "Pitch wobble (%)"),
         ("stress_0_100", "Stress score, uncalibrated (0 to 100)")]
SCOPE = {"prepared": "Prepared remarks", "qa": "Questions and answers", "call": "Whole call"}
VERDICT = {"true_gap": "Real", "false_positive": "False alarm", "needs_context": "Undecided"}
CAVEAT = "Voice is a weak hint, never a lie detector. In our earlier work, longer pauses did not show which answers were evasive."


def age(p):
    """'Q2FY27' and '2026-10' on one monthly scale."""
    m = re.fullmatch(r"Q(\d)FY(\d\d)", p or "")
    return (2000 + int(m[2]) - 1) * 12 + int(m[1]) * 3 + 4 if m else int(p[:4]) * 12 + int(p[5:7]) if re.match(r"\d{4}-\d\d", p or "") else 0


def gap_rows(con, isin=None):
    lab = dict(con.execute("SELECT row_key, label FROM operator_label").fetchall())
    url = {(i, age(m)): u for i, m, u in con.execute("SELECT isin, call_month, coalesce(transcript_url, bse_pdf_url) FROM call_alignment")}
    out, seen = [], set()
    for g in T.rows(con, "SELECT gap_id, isin, rule, period_prev, period_curr, quote_prev, quote_curr, external_evidence FROM disclosure_gap" + (" WHERE isin = ?" if isin else "") + " ORDER BY gap_id", *([isin] if isin else [])):
        key = (g["isin"], g["rule"], g["period_prev"], g["period_curr"], g["external_evidence"], g["quote_curr"])
        v = VERDICT.get(lab.get(f"gap:{g['gap_id']}"))
        if key in seen and not v:            # the same finding stored twice
            continue
        seen.add(key)
        ev = g["external_evidence"] or ""
        metric = ev[8:].replace("_", " ").replace("ebitda", "EBITDA").replace("gnpa", "bad loans").replace("nim", "interest margin") if ev.startswith("metric: ") else ""
        out.append({"isin": g["isin"], "rule": g["rule"], "what": WHAT.get(g["rule"], T.clean(g["rule"])) + (f": {metric}" if metric else ""), "before": T.month(g["period_prev"]), "now": T.month(g["period_curr"]),
                    "quote": [T.clean(g["quote_prev"] or ""), T.clean(g["quote_curr"] or "")], "verdict": v or "Not checked", "url": next((url[k] for n in range(3) if (k := (g["isin"], age(g["period_curr"]) + n)) in url and (n == 0 or g["period_curr"][0] == "Q")), None), "at": g["period_curr"] or ""})
    out.sort(key=lambda g: ({"Real": 0, "False alarm": 2}.get(g["verdict"], 1), g["rule"] not in ("moving_target", "measure_switch"), -age(g["at"])))
    return out


def voice(con, isin):
    """One company's newest call against its own earlier calls, and its recordings."""
    by = {}
    for c, m, k, v in con.execute("SELECT call_id, call_month, metric, value FROM text_metric WHERE isin = ?", (isin,)):
        by.setdefault((m, c), {})[k] = v
    calls = sorted(by)
    flags = {(c, k) for c, k in con.execute("SELECT call_id, metric FROM text_flag WHERE isin = ?", (isin,))}
    meas = []
    if calls:
        new, old = calls[-1], [by[c] for c in calls[:-1]]
        for k, label, kind in MEASURE:
            v, prior = by[new].get(k), [o[k] for o in old if o.get(k) is not None]
            if v is not None:
                f = (lambda x: f"{x * 100:.0f}%") if kind == "pct" else (lambda x: f"{x:.2f}" if abs(x) < 2 else f"{x:.1f}")
                meas.append({"k": label, "v": f(v), "usual": f(st.median(prior)) if len(prior) >= 3 else None, "odd": (new[1], k) in flags})
    rec = {}
    for c, day, src, scope, k, v in con.execute("SELECT c.call_id, c.call_date, c.audio_url, m.scope, m.metric, m.value FROM audio_prosody_metric m JOIN concall c USING (call_id) WHERE c.isin = ? AND c.call_id NOT LIKE 'TEST%'", (isin,)):
        rec.setdefault(c, {"day": day, "url": src, "parts": {}})["parts"].setdefault(scope, {})[k] = v
    audio = None
    if rec:
        r = max(rec.values(), key=lambda r: r["day"])
        parts = [s for s in ("prepared", "qa") if s in r["parts"]] or ["call"]
        audio = {"when": T.month(r["day"]) if len(r["day"]) == 7 else T.day(r["day"]), "url": r["url"], "heads": [SCOPE[s] for s in parts],
                 "rows": [{"k": label, "v": [f"{r['parts'][s][k]:g}" if k in r["parts"][s] else "–" for s in parts]} for k, label in VOICE]}
    return {"calls": len(calls), "call": T.month(calls[-1][0]) if calls else None, "measures": meas, "audio": audio, "caveat": CAVEAT,
            "pending": None if audio else "Voice pending: no recording of this company has been processed yet." if calls else "No call transcript has been read, so there is nothing to show yet."}


def candor(con, q="", kind="", limit=40):
    nm = T.names(con)
    gs = [g for g in gap_rows(con) if g["isin"] in nm]
    w = q.strip().lower()
    hit = [g for g in gs if (not w or w in f"{nm[g['isin']]['name']} {nm[g['isin']]['symbol']} {nm[g['isin']]['sector']}".lower()) and (not kind or g["rule"] == kind)]
    name = {"gap.disappearance": "Stopped giving a figure (hotels)", "gap.disappearance_universe": "Stopped giving a figure (all sectors)", "gap.measure_switch": "Changed how a target is measured", "gap.moving_target": "Moved a target",
            "gap.peer_asymmetry_universe": "Leaves out a figure its peers give", "guidance.v1.1": "Management guidance reader"}
    det = [{"k": name.get(d, T.clean(d)), "n": n, "wrong": b, "open": o, "state": "Usable with spot checks" if s.startswith("usable") else "Every finding needs a human check"}
           for d, n, b, o, s in con.execute("SELECT detector, n_labelled, n_wrong, n_needs_context, status FROM detector_quality_operator ORDER BY n_labelled DESC")]
    heard = sorted({(nm[i]["symbol"], i) for (i,) in con.execute("SELECT DISTINCT c.isin FROM audio_prosody_metric m JOIN concall c USING (call_id) WHERE c.call_id NOT LIKE 'TEST%'") if i in nm})
    nt, nc = con.execute("SELECT count(DISTINCT isin), count(DISTINCT call_id) FROM text_metric").fetchone()
    nf = con.execute("SELECT count(*) FROM text_flag").fetchone()[0]
    out = {"total": len(gs), "found": len(hit), "gaps": [{**{k: v for k, v in g.items() if k not in ("rule", "at")}, "symbol": nm[g["isin"]]["symbol"], "name": nm[g["isin"]]["name"]} for g in hit[:limit]],
           "kinds": [{"key": k, "name": v} for k, v in WHAT.items()], "detectors": det, "heard": [{"symbol": s, "isin": i} for s, i in heard], "caveat": CAVEAT,
           "cover": f"{nc:,} calls of {nt} companies read. {len(heard)} companies have a recording processed; the rest show voice pending. {nf} readings were unusual for their company, no more than chance alone would give, so treat them as a reading list.",
           "labels": "You approved Claude's readings as your labels, so they are not an independent check.",
           "missing": ["How long a speaker waits before a hard question: recordings are not split by speaker.", "Whether the CEO hands number questions to the CFO: same reason.", "How often analysts ask again after a weak answer: not measured."],
           "engine": "Recordings are transcribed on this PC with Whisper and measured with Praat, at no cost. The exchange's computer-read audio clip is a test of the software and is never shown as management."}
    T.assert_plain(out, skip=E.SKIP)
    return out


# ---------- long-term view ----------
LT = {"roce": 15, "cash": 0.8, "cover": 5, "debt": 2.0, "margin_slip": 1.0, "pledge_ok": 1, "pledge_bad": 10, "near": 0.02, "far": 0.10, "pe": 1.25, "cap": 0.25}      # judgement, 19 Dec 2026. "cap" was added after the first run called a company needing 44% a year for ten years reasonable; no returns were looked at
LABEL = {"core": "Core long-term watch", "fair": "Fairly valued", "dear": "Expensive", "avoid": "Avoid", "none": "Insufficient data", "thin": "Outside the list"}
FIN = re.compile(r"bank|financ|insurance|capital markets", re.I)


def annual(con):
    """isin -> line -> [(year end, value)] from each company's newest vendor snapshot."""
    out = {}
    want = {"ROCE %": "roce", "OPM %": "opm", "Sales": "sales", "Net Profit": "pat", "Cash from Operating Activity": "cfo", "Equity Capital": "cap", "Reserves": "res", "Promoters": "prom"}
    for i, li, pe, v in con.execute(f"""SELECT v.isin, v.line_item, v.period_end, v.value FROM vendor_fundamentals_snapshot v JOIN (SELECT isin, max(snapshot_date) d FROM vendor_fundamentals_snapshot GROUP BY 1) n
                                        ON n.isin = v.isin AND n.d = v.snapshot_date WHERE v.statement IN ('ratios', 'profit-loss', 'cash-flow', 'balance-sheet', 'shareholding') AND v.period_label != 'TTM' AND v.period_end IS NOT NULL
                                        AND v.value IS NOT NULL AND v.line_item IN ({','.join('?' * len(want))}) ORDER BY v.period_end""", tuple(want)):
        out.setdefault(i, {}).setdefault(want[li], {})[pe] = v
    return {i: {k: sorted(x.items()) for k, x in d.items()} for i, d in out.items()}


def growth(x, years):
    """Yearly growth, only when the older year end is really that many years back."""
    if len(x) <= years or x[-1 - years][1] <= 0 or x[-1][1] <= 0 or abs((date.fromisoformat(x[-1][0]) - date.fromisoformat(x[-1 - years][0])).days / 365.25 - years) > 0.1:
        return None
    return (x[-1][1] / x[-1 - years][1]) ** (1 / years) - 1


def judge(f):
    """Facts of one company -> label key, quality checks, reasons, sales growth used. Pure, so it can be tested."""
    q = []
    add = lambda name, val, ok: q.append({"k": name, "v": val, "ok": ok})
    if f["fin"]:
        add("Return on equity, middle of five years", None if f["roe"] is None else f"{f['roe']:.0f}%", None if f["roe"] is None else f["roe"] >= LT["roce"])
    else:
        free = f["debt"] is not None and f["debt"] <= 0      # net of cash, and stored only when operating profit is positive
        add("Return on capital, middle of five years", None if f["roce"] is None else f"{f['roce']:.0f}%", None if f["roce"] is None else f["roce"] >= LT["roce"])
        add("Operating margin, last three years against the three before", None if f["m1"] is None else f"{f['m1']:.0f}% against {f['m0']:.0f}%", None if f["m1"] is None else f["m1"] >= f["m0"] - LT["margin_slip"])
        add("Profit that arrived as cash over five years", None if f["cash"] is None else f"{f['cash'] * 100:.0f}%", None if f["cash"] is None else f["cash"] >= LT["cash"])
        add("Times operating profit covers interest", "No net debt" if free else None if f["cover"] is None else f"{f['cover']:.1f}", True if free else None if f["cover"] is None else f["cover"] >= LT["cover"])
        add("Net debt in years of operating profit", None if f["debt"] is None else "None: more cash than debt" if f["debt"] < 0 else f"{f['debt']:.1f}", None if f["debt"] is None else f["debt"] <= LT["debt"])
    add("Profitable in each of five years", None if f["prof"] is None else "Yes" if f["prof"] else "No", f["prof"])
    bad = []
    if f["asm"]:
        bad.append("The exchange has it under extra surveillance")
    if f["pledge"] is not None and f["pledge"] >= LT["pledge_bad"]:
        bad.append(f"Promoters have pledged {f['pledge']:.0f}% of their shares")
    bad += f["real"]
    miss = [x["k"].lower() for x in q if x["ok"] is None]
    hist = min((g for g in (f["g5"], f["g3"]) if g is not None), default=None)
    if bad:
        return "avoid", q, bad, hist
    if f["fin"]:
        return "none", q, ["Lenders, insurers and brokers need bad-loan, capital or claims data that we do not hold, and the price-implied growth method does not fit them"], hist
    if f["implied"] is None:
        return "none", q, ["The growth in the price cannot be worked out: cash flow was negative on average, or figures are missing"], hist
    if hist is None or len(miss) > 1:
        return "none", q, ["Missing: " + (", ".join(miss) or "a clean sales history")], hist
    if f["implied"] > min(hist + LT["far"], LT["cap"]):
        return "dear", q, [f"The price needs {T.pct(f['implied'])} growth a year; sales managed {T.pct(hist)}"], hist
    hold = [x["k"] + (f": {x['v']}" if x["v"] else ": not known") for x in q if not x["ok"]]
    if f["implied"] > hist + LT["near"]:
        hold.append(f"The price needs {T.pct(f['implied'])} growth a year, above the {T.pct(hist)} sales managed")
    if f["pe"] and f["peer"] and f["pe"] > LT["pe"] * f["peer"]:
        hold.append(f"P/E {f['pe']:.0f} is well above its industry's {f['peer']:.0f}")
    if not f["pe"] or f["odd_pe"]:
        hold.append("Its P/E could not be confirmed against a second source")
    if f["pledge"] is None and f["prom"] >= 1:
        hold.append("Promoter pledging is not known")
    elif (f["pledge"] or 0) > LT["pledge_ok"]:
        hold.append(f"Promoters have pledged {f['pledge']:.1f}% of their shares")
    if hold:
        return "fair", q, hold, hist
    return ("core", q, ["Passes every quality, price and pledge check"], hist) if f["liquid"] else ("thin", q, ["Passes on quality and price, but too hard to trade for this list"], hist)


def _all(con):
    nm, an, out = T.names(con), annual(con), []
    vs = {r["isin"]: r for r in T.rows(con, "SELECT * FROM valuation_snapshot")}
    tier = {r["isin"]: r for r in T.rows(con, "SELECT isin, tier, asm_stage FROM universe_tier WHERE as_of = (SELECT max(as_of) FROM universe_tier)")}
    pl = dict(con.execute("SELECT isin, pct_promoter_shares_pledged FROM pledge_snapshot ORDER BY announced_at").fetchall())
    real = {}
    for g in gap_rows(con):
        if g["verdict"] == "Real":
            real.setdefault(g["isin"], []).append(f"{g['what']} between its {g['before']} and {g['now']} calls (checked)")
    for i, n in nm.items():
        a, v, t = an.get(i, {}), vs.get(i, {}), tier.get(i, {})
        last = lambda k, m: [x for _, x in a.get(k, [])][-m:]
        cap, res, pat, cfo, opm, roce, p5 = dict(a.get("cap", [])), dict(a.get("res", [])), dict(a.get("pat", [])), dict(a.get("cfo", [])), last("opm", 6), last("roce", 5), last("pat", 5)
        roe = [100 * pat[d] / (cap[d] + res[d]) for d in sorted(pat) if d in cap and d in res and cap[d] + res[d] > 0][-5:]
        both = [d for d in sorted(pat) if d in cfo][-5:]
        earned = sum(pat[d] for d in both)
        f = {"fin": bool(FIN.search(n["sector"] + " " + (v.get("basic_industry") or ""))) or (bool(a) and "opm" not in a), "roce": st.median(roce) if len(roce) == 5 else None, "roe": st.median(roe) if len(roe) == 5 else None,
             "m1": st.mean(opm[3:]) if len(opm) == 6 else None, "m0": st.mean(opm[:3]) if len(opm) == 6 else None, "cash": sum(cfo[d] for d in both) / earned if len(both) == 5 and earned > 0 else None,
             "cover": v.get("interest_cover"), "debt": v.get("netdebt_ebitda"), "prof": all(x > 0 for x in p5) if len(p5) == 5 else None, "asm": (t.get("asm_stage") or "none") != "none", "pledge": pl.get(i), "prom": (last("prom", 1) or [0])[0],
             "real": real.get(i, []), "g5": v.get("sales_cagr_5y"), "g3": growth(a.get("sales", []), 3), "implied": v.get("implied_g_12"), "pe": v.get("pe"), "peer": v.get("peer_pe"),
             "odd_pe": bool(v.get("pe_check") and abs(v["pe_check"]) > .25), "liquid": t.get("tier") in (1, 2)}
        lab, q, why, hist = judge(f)
        out.append({"isin": i, "symbol": n["symbol"], "name": n["name"], "sector": n["sector"], "cr": n["cr"], "label": lab, "good": sum(x["ok"] is True for x in q), "of": len(q), "checks": q, "why": why, "hist": hist, "span": 3 if hist is not None and hist == f["g3"] and hist != f["g5"] else 5, "pb": v.get("pb"),
                    **{k: f[k] for k in ("implied", "pe", "peer", "liquid", "fin")}})
    return out


def longterm(con, isin=None):
    rows = E.cached("longterm", 900, lambda: _all(con))
    if isin:
        r = next((x for x in rows if x["isin"] == isin), None)
        if not r:
            return None
        cat = T.catalysts(con, T.now().date()).get(isin, [])
        wrong = {"avoid": ["The reason above is withdrawn or reversed in a filing"], "none": []}.get(r["label"]) if r["label"] in ("avoid", "none") else [
            f"Return on capital falls below {LT['roce']}%", f"Sales growth stays below the {T.pct(r['implied'])} a year the price needs", "Promoters pledge shares, or a call confirms a cut in guidance"]
        price = [f"Growth the price needs: {T.pct(r['implied'])} a year for ten years" if r["implied"] is not None else "", f"Sales growth, the slower of three and five years: {T.pct(r['hist'])} a year" if r["hist"] is not None else "",
                 f"P/E {r['pe']:.0f} against {r['peer']:.0f} for its industry" if r["pe"] and r["peer"] else "", f"Price to book value {r['pb']:.1f}" if r["fin"] and r["pb"] else ""]
        out = {"label": LABEL[r["label"]], "tone": {"core": "good", "avoid": "bad", "dear": "mid"}.get(r["label"], ""), "good": r["good"], "of": r["of"], "why": r["why"], "checks": [{**c, "v": c["v"] or "Not known"} for c in r["checks"]],
               "price": [x for x in price if x], "wrong": wrong, "next": f"{T.cat_name(cat[0]['kind'])}, {T.dated(cat[0]['event_date'])}" if cat else "No dated event on file", "thin": not r["liquid"]}
        T.assert_plain(out, skip=E.SKIP)
        return out
    order = {k: n for n, k in enumerate(("core", "fair", "dear", "thin", "avoid", "none"))}
    table = [{**{k: r[k] for k in ("isin", "symbol", "name", "sector", "label", "good", "of", "liquid")}, "why": r["why"][0] + (f", and {len(r['why']) - 1} more" if len(r["why"]) > 1 else ""),
              **{k: None if r[k] is None else round(r[k] * 100) for k in ("implied", "hist")}, **{k: r[k] and round(r[k]) for k in ("pe", "peer")}}
             for r in sorted(rows, key=lambda r: (order[r["label"]], not r["liquid"], -r["good"] / r["of"], -r["cr"]))]
    n = {k: sum(r["label"] == k for r in table) for k in LABEL}
    out = {"rows": table, "labels": [{"key": k, "name": v, "n": n[k]} for k, v in LABEL.items()], "head": f"{n['core']} of {len(table)} companies pass every check today." if n["core"] else "No company passes every check today. That is a valid answer.",
           "rules": [f"Quality: return on capital of at least {LT['roce']}%, margins holding, at least {LT['cash'] * 100:.0f}% of profit arriving as cash, interest covered {LT['cover']} times, net debt under {LT['debt']:.0f} years of operating profit, and five profitable years.",
                     f"Price: the growth it needs may not exceed past sales growth by more than {LT['near'] * 100:.0f} points, and its P/E may not exceed the industry's by more than {(LT['pe'] - 1) * 100:.0f}%. More than {LT['far'] * 100:.0f} points above history, or over {LT['cap'] * 100:.0f}% a year at all, is called expensive.",
                     f"Avoid: promoters pledged {LT['pledge_bad']}% or more, extra exchange surveillance, or a disclosure gap checked as real.",
                     "These cut-offs are our judgement. They have not been tested against returns, so a label is no forecast.", "Figures are the vendor's restated numbers as of today, so this view says nothing about past dates."]}
    T.assert_plain(out, skip=E.SKIP)
    return out


def _selftest(con=None):
    base = dict(fin=False, roce=20, roe=None, m1=20, m0=20, cash=1.0, cover=9, debt=0.5, prof=True, asm=False, pledge=0, prom=50, real=[], g5=0.15, g3=0.12, implied=0.10, pe=20, peer=20, odd_pe=False, liquid=True)
    lab = lambda **k: judge({**base, **k})[0]
    assert lab() == "core" and lab(liquid=False) == "thin" and lab(implied=0.15) == "fair" and lab(implied=0.23) == "dear" and lab(implied=0.44, g5=0.5, g3=0.5) == "dear" and lab(roce=9) == "fair"
    assert lab(pledge=None) == "fair" and lab(pledge=None, prom=0) == "core" and lab(pledge=12) == "avoid" and lab(real=["x"]) == "avoid" and lab(asm=True) == "avoid"
    assert lab(implied=None) == "none" and lab(fin=True, roe=18) == "none" and lab(fin=True, roe=18, pledge=50) == "avoid" and lab(roce=None, cash=None) == "none" and lab(debt=-1, cover=None) == "core" and lab(debt=3) == "fair"
    assert growth([("2023-03-31", 100), ("2024-03-31", 1), ("2025-03-31", 1), ("2026-03-31", 133.1)], 3) and growth([("2020-03-31", 1), ("2024-03-31", 1), ("2025-03-31", 1), ("2026-03-31", 2)], 3) is None
    assert age("Q2FY27") == age("2026-10") and age("Q4FY26") == age("2026-04")
    if con is None:
        return
    for k in FACTORS:
        for w in (1, -1):
            m = worldmap(con, k, w)
            ids = {n["id"] for n in m["nodes"]}
            assert len(ids) == len(m["nodes"]) <= 20 and all(e["a"] in ids and e["b"] in ids for e in m["edges"]) and m["rows"], (k, len(m["nodes"]))
    assert not any(r["filed"] for r in worldmap(con, "tariffs")["rows"])
    assert "TEST" not in json.dumps(voice(con, "INE053A01029")) and candor(con)["total"] and longterm(con)["rows"]


if __name__ == "__main__":
    import sqlite3
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    c = sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    t = time.time()
    _selftest(c)
    print("views selftest ok", round(time.time() - t, 1), "s")
