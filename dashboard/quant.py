"""One share measured for one fund: how it has moved, what it adds to the fund's risk, and what it has to earn to deserve its weight.

  page(con, key, isin)   everything the Quant tab of a company draws; with no company, the map of the whole category
The formulas are those of the plugin quant-formulas-trading, copied unchanged into dashboard/quantdesk (SOURCE.txt there).

Six questions get a vote by fixed rules written in VOTES. A vote describes the past three years; none has been tested here as a forecast, and the page says so.
The lead a share "has to earn" is arithmetic, not a forecast: a fund that wants half a point of extra return for each point of tracking risk (IR below, a judgement)
needs each holding to pay for the tracking risk it adds. Prices are NSE closes adjusted for splits and bonuses, demergers taken out. Dividends are in the share
prices where our vendor adjusts for them and never in the index, which flatters every share by its dividend yield, about one point a year.
"""
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import boat as B
import front as F
import notes as N
import ohlc                                                                    # noqa: E402
import proof as P
import rivals as R
import today as T
from quantdesk import portfolio as QP
from quantdesk import risk as QR
from quantdesk import stat_arb as QS

ROOT = Path(__file__).resolve().parents[1]
OWN = N.mark(Path(__file__))
SPAN, LEAST, MONTH, YEAR = 756, 126, 21, 252
WIDE = 200                                                                  # a category with more companies than this gets a map of holdings, not of everything
IR, PART = .5, .10
REPO = "https://github.com/DipperPol/quant-formulas-trading"
VOTES = {"lead": ("Has it beaten the benchmark by more than noise?", "For when the chance that its true lead is above zero is 95% or more, against when it is 5% or less (probabilistic Sharpe ratio on its daily lead)."),
         "trend": ("Which way has it been going?", "For when it is up over twelve months and ahead of the benchmark, against when it is down and behind."),
         "month": ("How bad is a bad month?", "For when the average of its worst months costs at least a fifth less than the middle company of the category, against when it costs at least a quarter more."),
         "storm": ("Is it rougher than usual now?", "For when its swings now are below 0.8 of its own three-year usual, against when they are above 1.3 times."),
         "mix": ("Does it calm your fund or shake it?", "For when it moves less than 0.85 for each 1% your whole fund moves, against when it moves more than 1.2."),
         "exit": ("Could you get out quickly?", "For when your holding could be sold in 5 sessions at a tenth of the usual volume, against when it takes more than 20. A share you do not hold is measured at 2% of the fund.")}
ORDER = list(VOTES)
GUEST = {}
r1, r2 = (lambda x: None if x is None or x != x else round(float(x), 1)), (lambda x: None if x is None or x != x else round(float(x), 2))


def lines(con, isins):
    """Trading days of the last three years, the closes of each share on them (nan before it was listed) and its traded value, ₹ crore."""
    from factor_returns import without_demergers
    import pandas as pd
    days = [d for (d,) in con.execute("SELECT date FROM price_daily WHERE entity = 'NIFTY500' AND close > 0 ORDER BY date DESC LIMIT ?", (SPAN + 1,))][::-1]
    c, v = {}, {}
    for i in isins:
        r = ohlc.read(con, i, days[0])
        c[i], v[i] = {x[0]: x[4] for x in r if x[4]}, {x[0]: x[4] * (x[5] or 0) / 1e7 for x in r if x[4]}
    px = without_demergers(con, pd.DataFrame(c, index=days, dtype=float))
    return days, {i: px[i].ffill(limit=5).to_numpy() for i in isins}, {i: np.array([v[i].get(d, np.nan) for d in days]) for i in isins}


def spread(X, own=None):
    """Yearly covariances of daily returns on the days two shares share, pulled a fifth of the way to the average correlation and made consistent."""
    n = len(X)
    own = own or n
    ok = ~np.isnan(X)
    Z, K = np.where(ok, X, 0), ok.astype(float)
    N, M = K @ K.T, Z @ K.T                                                     # days shared, and the sum of a over the days it shares with b
    with np.errstate(divide="ignore", invalid="ignore"):
        S = np.where(N >= LEAST, (Z @ Z.T - M * M.T / N) / (N - 1) * YEAR, np.nan)
    sd = np.sqrt(np.diag(S))
    C = S / np.outer(sd, sd)
    m = np.nanmean(C[:own, :own][~np.eye(own, dtype=bool)])                    # a visitor from outside the category is measured against it and does not move it
    C = .8 * np.where(np.isnan(C), m, C) + .2 * m
    np.fill_diagonal(C, 1)
    w, V = np.linalg.eigh(C)
    C = V @ np.diag(np.maximum(w, 1e-4)) @ V.T
    d = np.sqrt(np.diag(C))
    return C / np.outer(d, d) * np.outer(sd, sd)


def book(con, key, guest=None):
    """Every share of the category and of the model's own list, measured once. A guest is one more company, asked for by name; the others keep their figures."""
    import shortlist
    sym = B.facts(con)
    more = {i: (sym.get(i) or {}).get("symbol") or i for i in [*sorted({r["isin"] for r in shortlist.names(con).values()}), *([guest] if guest else [])]}

    def build():
        v = R.versus(con, key)
        U = F.universe(con, key)
        last, me = v["months"][-1], v["funds"][0]
        name = v["bench"]["name"]
        days, C, V = lines(con, list(dict.fromkeys([*U, *more])))
        ix = dict(con.execute("SELECT date, close FROM index_daily WHERE lower(index_name) = lower(?)", (R.P.LEVEL.get(name, name),)))
        m = np.array([ix.get(d, np.nan) for d in days])
        if np.isnan(m).mean() > .05:
            return {"found": False, "why": "We do not hold daily figures for this fund's benchmark."}
        rm = m[1:] / m[:-1] - 1
        W = {v["rows"][j][3]: w / 100 for j, w in v["w"][key][last].items()} if v["w"][key].get(last) else {}
        Q = {v["rows"][j][3]: q for j, q in (v["q"][key].get(last) or {}).items()}
        Bn = {v["rows"][j][3]: w / 100 for j, w in v["b"][last].items()}
        ok = [i for i in C if (~np.isnan(C[i])).sum() > LEAST]
        X = np.array([C[i][1:] / C[i][:-1] - 1 for i in ok])
        S = spread(X, len(ok) - (guest in ok))
        w, b = np.array([W.get(i, 0) for i in ok]), np.array([Bn.get(i, 0) for i in ok])
        a = w / w.sum() - b                                                     # shares against shares: cash is left out, or it would make every share look too small
        TE = math.sqrt(a @ S @ a)
        need = QP.implied_returns(S, a, IR / TE) * 100
        share, bshare = QP.risk_contributions(w, S) * 100, QP.risk_contributions(a, S) * 100
        beta = S @ w / (w @ S @ w) * w.sum()                                    # how far a share goes for each 1% the shares of the fund go together
        sg = R.segments(con)
        size = me["size"] or 0
        out, D = {}, []
        for n, i in enumerate(ok):
            k = ~np.isnan(X[n]) & ~np.isnan(rm)
            r, e = X[n][k], X[n][k] - rm[k]
            y = len(r) / YEAR
            m21 = np.lib.stride_tricks.sliding_window_view(1 + r, MONTH).prod(axis=1) - 1
            sig = QR.ewma_vol(np.append(r, 0)) * math.sqrt(YEAR)
            c = C[i][~np.isnan(C[i])]
            up = [c[-1] / c[-1 - YEAR] - 1, np.prod(1 + rm[-YEAR:]) - 1] if len(c) > YEAR else [None, None]
            adv = float(np.nanmedian(V[i][-60:]))
            held = W.get(i, 0) * size or .02 * size
            D.append(e.mean() / e.std(ddof=1))
            out[i] = {"n": len(r), "years": round(y, 1), "own": 100 * (np.prod(1 + r) ** (1 / y) - 1), "ix": 100 * (np.prod(1 + rm[k]) ** (1 / y) - 1), "lead": 100 * e.mean() * YEAR, "te": 100 * e.std(ddof=1) * math.sqrt(YEAR),
                      "sure": 100 * QR.probabilistic_sharpe(e), "vol": 100 * r.std(ddof=1) * math.sqrt(YEAR), "now": 100 * sig[-1], "storm": sig[-1] / (r.std(ddof=1) * math.sqrt(YEAR)), "var": 100 * QR.var_historical(m21), "month": 100 * QR.cvar(m21), "best": 100 * m21.max(), "worst": 100 * m21.min(),
                      "mdd": 100 * QR.max_drawdown(r), "trend": None if up[0] is None else 100 * up[0], "trendix": None if up[1] is None else 100 * up[1], "mix": beta[n], "need": need[n], "share": share[n], "bshare": bshare[n], "w": 100 * w[n], "b": 100 * b[n],
                      "adv": adv, "cr": W.get(i, 0) * size, "exit": max(1, held / (PART * adv)) if adv else None, "shares": Q.get(i), "e": e, "seg": sg.get(i), "cat": i in U}
        full = [x for x, i in zip(D, ok) if out[i]["n"] > 400 and i in U]
        mid = float(np.median([out[i]["month"] for i in ok if i in U]))
        for i, x in out.items():
            x["luck"] = 100 * QR.deflated_sharpe(x.pop("e"), len(full), float(np.var(full)))
            x.update({f: float(y) for f, y in x.items() if isinstance(y, np.floating)})
            x["v"] = {"lead": (x["sure"] >= 95) - (x["sure"] <= 5), "trend": 0 if x["trend"] is None else (x["trend"] > 0 and x["trend"] > x["trendix"]) - (x["trend"] < 0 and x["trend"] < x["trendix"]),
                      "month": (x["month"] <= .8 * mid) - (x["month"] >= 1.25 * mid), "storm": (x["storm"] < .8) - (x["storm"] > 1.3), "mix": (x["mix"] < .85) - (x["mix"] > 1.2), "exit": 0 if x["exit"] is None else (x["exit"] <= 5) - (x["exit"] > 20)}
            x["net"] = sum(x["v"].values())
        return {"found": True, "listed": set(more), "days": days, "m": m, "C": {i: C[i] for i in ok}, "x": out, "ok": ok, "S": S, "TE": 100 * TE, "mid": mid, "w": w, "b": b, "size": size, "bench": name, "fund": me["full"], "month": T.month(last), "tried": len(full),
                "short": [[i, (U.get(i) or [N.person(i, con)])[0]] for i in C if i not in out], "names": {i: (U.get(i) or [N.person(i, con) or i, "", 0, 0, 0, more.get(i, "")]) for i in ok}, "cover": round(100 * w.sum() / max(1e-9, sum(W.values())), 1)}
    at = (OWN, key, F.last_day(con), tuple(sorted(more)))
    if guest:                                                                   # only the last one is kept: any of 500 companies can be asked for
        g = GUEST.get("last")
        if not g or g[0] != at:
            g = GUEST["last"] = (at, build())
        return g[1]
    return B.mem(("quant", *at), build)


def dial(q, n):
    """The four curves behind the weight slider, as polynomials of the weight x of share n (a fraction). The other holdings shrink or grow in step so the fund stays as invested as it is."""
    S, w, b = q["S"], q["w"], q["b"]
    rest = w.copy()
    rest[n] = 0
    W, z = w.sum(), rest.sum()
    p0, p1 = rest * W / z, -rest / z                                           # weights = p0 + x * p1
    p1[n] = 1
    a0, a1 = p0 / W - b, p1 / W
    f = lambda s, t: float(s @ S @ t)
    return {"track": [f(a0, a0), 2 * f(a0, a1), f(a1, a1)], "total": [f(p0, p0), 2 * f(p0, p1), f(p1, p1)], "need": [float(S[n] @ a0), float(S[n] @ a1)], "part": [float(S[n] @ p0), float(S[n] @ p1)], "ir": IR}


def story(x, q, nm):
    """One full sentence a vote, with the figures in it."""
    g, bn, mid = q["size"], q["bench"], q["mid"]
    held = x["w"] > .02
    yrs = f"{x['years']:.1f}".rstrip("0").rstrip(".") + (" year" if x["years"] == 1 else " years")
    s = {"lead": f"Over the last {yrs} it returned {x['own']:.1f}% a year and the benchmark {x['ix']:.1f}%. Day to day its lead swings so much ({x['te']:.0f}% a year) that " + (f"the usual statistics put the chance that its true lead is above zero at {min(99, x['sure']):.0f}%." + (f" With {q['tried']} companies to pick from, about {max(1, round(q['tried'] * (1 - x['sure'] / 100)))} would look this good by luck alone." if x["sure"] >= 90 else "") if x["sure"] >= 50 else f"the usual statistics put the chance that its true lead is below zero at {min(99, 100 - x['sure']):.0f}%."),
         "trend": f"It has been listed for less than a year, so there is no twelve-month trend yet." if x["trend"] is None else f"In twelve months it is {'up' if x['trend'] >= 0 else 'down'} {abs(x['trend']):.0f}% while the benchmark is {'up' if x['trendix'] >= 0 else 'down'} {abs(x['trendix']):.0f}%.",
         "month": f"In the worst 5% of all 21-session stretches it lost {x['month']:.0f}% on average; the middle company of your category lost {mid:.0f}%." + (f" At your weight that is {P.inr(x['month'] / 100 * x['cr'], 0)} crore, or {x['month'] * x['w'] / 100:.2f}% of the fund." if held and g else ""),
         "storm": f"It now swings at a rate of {x['now']:.0f}% a year. Its three-year usual is {x['vol']:.0f}%.",
         "mix": f"When the shares in your fund move 1% together, it has moved {x['mix']:.2f}% on average." + (f" It is {x['w']:.1f}% of the fund and carries {x['share']:.1f}% of its ups and downs." if held else ""),
         "exit": "We have no trading volume for it." if x["exit"] is None else (f"Your {P.ind(x['shares'])} shares, {P.inr(x['cr'], 0)} crore, " if held and x["shares"] else f"A 2% position, {P.inr(.02 * g, 0)} crore, ") + f"would take {x['exit']:.0f} session{'' if round(x['exit']) == 1 else 's'} to sell at a tenth of the usual {P.inr(x['adv'], 1 if x['adv'] < 100 else 0)} crore traded a day."}
    return s


def proofs(con, key, i):
    p = P.page(con, key, i)
    return [p["for"], p["against"]] if p["found"] else None


def row(con, key, q, i):
    x, e, n = q["x"][i], proofs(con, key, i), q["names"][i]
    return [i, n[5], n[0], n[1], r2(x["w"]), r2(x["b"]), e and e[0] - e[1], x["net"], [x["v"][k] for k in ORDER], x["cat"]]


def map_(con, key, q):
    """Every share of the category: the business evidence across, the mathematics up. A broad fund has 500 companies to choose from: its 40 largest holdings and the model's list."""
    L = q["ok"]
    if sum(q["x"][i]["cat"] for i in L) > WIDE:
        top = {i for i in sorted(L, key=lambda i: -q["x"][i]["w"])[:40] if q["x"][i]["w"] > .02}
        L = [i for i in L if i in top or i in q["listed"]]
    return B.mem(("quantmap", OWN, P.OWN, key, F.last_day(con)), lambda: [row(con, key, q, i) for i in L])


def verdict(net):
    return "for" if net >= 2 else "against" if net <= -2 else "split"


def page(con, key, i=None, chart=True):
    if key not in B.base(con)["schemes"]:
        return {"found": False, "why": "Choose a fund first."}
    q = book(con, key)
    if not q["found"]:
        return q
    on = T.day(q["days"][-1])
    src = [["Prices and volumes", f"NSE daily price files to {on}, adjusted for splits and bonuses, demergers taken out", "https://www.nseindia.com/all-reports", "filed"], ["Weights and share counts", f"the fund house's own portfolio file for {q['month']}"], ["Benchmark", f"{q['bench']}, NSE daily index file", "https://www.niftyindices.com/reports/historical-data", "filed"],
           ["Formulas", "quant-formulas-trading, version of 10 December 2026, open source (MIT)", REPO, "outside"]]
    wide = sum(x["cat"] for x in q["x"].values()) > WIDE
    head = {"found": True, "wide": wide, "nm": {j: q["names"][j][0] for j in q["ok"]} if wide and i else {}, "on": on, "month": q["month"], "bench": q["bench"], "fund": q["fund"], "te": r2(q["TE"]), "ir": IR, "src": src, "qs": [[k, *VOTES[k]] for k in ORDER], "map": map_(con, key, q) if chart else [], "short": [x for x in q["short"]][:60]}
    if not i:
        return head
    if i not in q["x"] and i not in [z[0] for z in q["short"]]:                 # outside the category: measured against it on request
        q = book(con, key, i)
        if chart and i in q["x"]:
            head["map"] = [*head["map"], row(con, key, q, i)]
    if i not in q["x"]:
        return {"found": False, "why": "This company has traded for less than six months, or we hold no prices for it. There is too little history to measure."}
    x, n = q["x"][i], q["ok"].index(i)
    c, m = q["C"][i], q["m"]
    k = np.where(~np.isnan(c))[0]
    k = k[k >= k[0]]
    c1, m1 = c[k] / c[k[0]] * 100, m[k] / m[k[0]] * 100
    fall = lambda s: 100 * (s / np.maximum.accumulate(s) - 1)
    vol = lambda s: 100 * QR.ewma_vol(np.append(s[1:] / s[:-1] - 1, 0)) * math.sqrt(YEAR)
    r = c1[1:] / c1[:-1] - 1
    m21 = 100 * np.array([np.prod(1 + r[j:j + MONTH]) - 1 for j in range(len(r) - MONTH + 1)])
    step = 2.5 if np.ptp(m21) < 60 else 5
    e0, e1 = math.floor(m21.min() / step) * step, math.ceil(m21.max() / step) * step
    h, edge = np.histogram(m21, np.arange(e0, e1 + step, step))
    peers = [j for j in q["ok"] if j != i and x["seg"] and q["x"][j]["seg"] == x["seg"] and q["x"][j]["cat"] and (~np.isnan(q["C"][j])).sum() > 400]
    gap = None
    if len(peers) >= 3 and len(k) > 400:
        L = lambda s: np.log(s)
        g = L(c[k]) - np.nanmean([L(q["C"][j][k] / q["C"][j][k][~np.isnan(q["C"][j][k])][0]) for j in peers], axis=0)
        z, life = QS.zscore(g, YEAR), QS.ou_half_life(g[-2 * YEAR:])
        gap = {"d": [q["days"][j] for j in k[YEAR - 1:]], "z": [r2(a) for a in z[YEAR - 1:]], "now": r1(z[-1]), "life": None if life > 400 else round(life), "peers": [q["names"][j][0] for j in peers][:12], "seg": x["seg"]}
    s = story(x, q, q["names"][i][0])
    sz = P.size(con, i)
    strips = {key_: [[j, r2(q["x"][j][f])] for j in q["ok"] if q["x"][j]["cat"] and q["x"][j][f] is not None] for key_, f in (("lead", "sure"), ("trend", "trend"), ("month", "month"), ("storm", "storm"), ("mix", "mix"), ("exit", "exit"))}
    rows = sorted(([j, q["names"][j][0], r1(q["x"][j]["need"]), r1(q["x"][j]["lead"]), r2(q["x"][j]["w"]), r2(q["x"][j]["b"])] for j in q["ok"] if q["x"][j]["w"] > .05 or j == i), key=lambda t: -t[2])
    top = sorted(rows, key=lambda t: -t[4])[:14]
    return {**head, "isin": i, "name": q["names"][i][0], "symbol": q["names"][i][5], "cat": x["cat"], "seg": x["seg"], "verdict": verdict(x["net"]), "net": x["net"], "ev": proofs(con, key, i),
            "votes": [[k_, x["v"][k_], s[k_], r2({"lead": x["sure"]}.get(k_, x[k_]))] for k_ in ORDER], "strips": strips, "mid": r1(q["mid"]),
            "x": {f: r2(x[f]) for f in ("own", "ix", "lead", "te", "sure", "luck", "vol", "now", "var", "month", "best", "worst", "mdd", "trend", "trendix", "mix", "need", "share", "bshare", "w", "b", "adv", "cr", "exit", "years")}, "tried": q["tried"],
            "line": {"d": [q["days"][j] for j in k], "a": [r1(v) for v in c1], "m": [r1(v) for v in m1], "fa": [r1(v) for v in fall(c1)], "fm": [r1(v) for v in fall(m1)], "va": [r1(v) for v in vol(c1)], "vm": [r1(v) for v in vol(m1)]},
            "hist": {"x": [float(v) for v in edge[:-1]], "w": step, "n": [int(v) for v in h], "all": len(m21)}, "dial": dial(q, n), "size": round(q["size"]), "gap": gap, "lot": sz and {"c0": sz["c0"], "adv": sz["adv"], "sd": sz["sd"], "y": sz["y"]},
            "needs": [t for t in rows if t in top or t[0] == i], "yours": x["w"] > .02}


def warm(con, key):
    page(con, key)


def _selftest(con=None):
    from quantdesk import sizing as QZ
    assert abs(QZ.kelly_binary(.6, 1) - .2) < 1e-12 and abs(QR.max_drawdown([.1, -.5, .2]) + .5) < 1e-12        # the copied formulas still answer as published
    rng = np.random.default_rng(1)
    X = rng.normal(0, .01, (4, 700)) + rng.normal(0, .01, 700)
    X[3, :500] = np.nan
    S = spread(X)
    assert np.linalg.eigvalsh(S).min() > 0 and .35 < S[0, 1] / math.sqrt(S[0, 0] * S[1, 1]) < .65 and abs(math.sqrt(S[0, 0]) - math.sqrt(2) * .01 * math.sqrt(YEAR)) < .03
    q = {"S": S, "w": np.array([.4, .3, .2, .05]), "b": np.array([.5, .2, .2, .1])}
    d = dial(q, 0)
    a = q["w"] / .95 - q["b"]
    p = lambda c, x: c[0] + c[1] * x + (c[2] * x * x if len(c) > 2 else 0)
    assert abs(p(d["track"], .4) - a @ S @ a) < 1e-12 and abs(p(d["need"], .4) - S[0] @ a) < 1e-12 and abs(p(d["total"], .4) - q["w"] @ S @ q["w"]) < 1e-12      # at today's weight the slider shows today's figures
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    import reading
    k = reading.HOME
    b = book(c, k)
    x = b["x"]
    held = [i for i in x if x[i]["w"] > .02]
    assert abs(sum(x[i]["share"] for i in held) - 100) < .5 and b["cover"] > 95
    W = sum(x[i]["w"] for i in x)
    lead = sum((x[i]["w"] / W - x[i]["b"] / 100) * x[i]["need"] for i in x)
    assert abs(lead - IR * b["TE"]) < .02                                       # what the holdings must earn adds up to what the fund asks for
    assert [N.person(j, c) for j in ("INE584A01023", "INE733E01010")] == ["NMDC", "NTPC"]      # initials stay in capitals
    s = book(c, k, "INE584A01023")                                              # NMDC is outside the category: measured in full, and nobody else moves
    assert s["ok"][-1] == "INE584A01023" and max(abs(s["x"][i][f] - x[i][f]) for i in x for f in ("need", "share", "mix", "sure")) < 1e-6 and page(c, k, "INE584A01023")["x"]["w"] == 0
    g = page(c, k, max(held, key=lambda i: x[i]["w"]))
    assert g["found"] and len(g["votes"]) == 6 and sum(g["hist"]["n"]) == g["hist"]["all"] and g["net"] == sum(v[1] for v in g["votes"]) and len(g["line"]["a"]) == len(g["line"]["va"]) == len(g["line"]["d"])
    assert all(-60 < 100 * r for i in x for r in np.diff(b["C"][i][~np.isnan(b["C"][i])]) / b["C"][i][~np.isnan(b["C"][i])][:-1])            # no demerger or split read as a crash
    print("quant selftest ok:", len(x), "companies,", len(b["short"]), "too new; tracking risk", r2(b["TE"]), "%")


if __name__ == "__main__":
    _selftest()
