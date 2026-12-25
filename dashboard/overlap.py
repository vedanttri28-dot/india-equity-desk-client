"""Overlap check for paper picks: which of them rest on the same risk, and how much stays in cash under the written policy.

Limits are the ones in SELECTIVE_CALL_POLICY.md section D and H; nothing here sets a limit, clears a name, places or sizes a trade.
Cash does not cancel a risk, it only makes the position smaller. Read-only, descriptive: no trial, no forecast.
"""
import math
import re
import sys
from itertools import combinations
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import explore as E                                                            # noqa: E402
import today as T                                                              # noqa: E402
from core.stats import corr_pair                                               # noqa: E402

NAME, SECTOR, RHO, DAYS = 0.03, 0.05, 0.7, 250                                  # policy section D; the self-test fails if the policy text stops saying so
NET_FX, SHARE, FLOAT, MIN_DAYS = 0.10, 0.10, 0.25, 200                          # judgement: when a filed share is big enough to count
MAX = 12
COST = {"brent": "Crude oil", "natgas": "Natural gas", "gold": "Gold", "repo": "Interest rates"}


def allowed(sectors, conflicts, gross):
    """Most that may be held at once: no two names in conflict, NAME each, SECTOR per sector, gross cap. Returns (weight, number of names)."""
    best = (0.0, 0)
    for k in range(1, len(sectors) + 1):
        for c in combinations(range(len(sectors)), k):
            if any(p in conflicts for p in combinations(c, 2)):
                continue
            by = {}
            for i in c:
                by[sectors[i]] = by.get(sectors[i], 0) + NAME
            w = min(sum(min(v, SECTOR) for v in by.values()), gross)
            if w > best[0] + 1e-9:
                best = (w, k)
    return best


def default_picks(con):
    nm, d = T.names(con), T.now().date()
    ids = [c["isin"] for c in T.cards(con, T.body(con, "selective_long_screen"), T.body(con, "exploratory_screen"), nm, {}, d)]
    ids += [i for (i,) in con.execute("SELECT isin FROM paper_long WHERE ex_20d_bp IS NULL ORDER BY logged_on DESC")]
    ids += [i for (i,) in con.execute("SELECT isin FROM exploratory_log ORDER BY 1 DESC")]
    return [i for i in dict.fromkeys(ids) if i in nm][:MAX]


def exposures(con, ids):
    """Per stock: {(driver, direction): (counts as firm, reader text, evidence label)} and what is not known."""
    iso, rl, mem, nm = T.now().date().isoformat(), T.rules(con), E.members(con), T.names(con)
    ex, out = E.latest(con, iso), {}
    tag = lambda *r: "Verified" if all(x["ver"] == "verified" for x in r) else "Not verified"
    for i in ids:
        secs, found, gaps = [s for s, m in mem.items() if i in m], {}, []
        a, b = ex.get((i, "BU.fx_revenue_share")), ex.get((i, "BU.fx_cost_share"))
        if a and b:
            net = a["v"] - b["v"]
            if abs(net) >= NET_FX:
                found["inr_usd", 1 if net > 0 else -1] = (True, f"earns {T.pct(a['v'])} and spends {T.pct(b['v'])} of the parent's revenue in foreign currency", tag(a, b))
        else:
            gaps.append("currency")
        for r in rl:
            k = r["driver"]
            if k not in COST or r["sector"] not in secs:
                continue
            text, firm, ver = "sector link only, no filed figure", False, "Hypothesis"
            for e, kind, _ in E.lines(k, r["sector"]):
                if (i, e) in ex:
                    v = ex[i, e]["v"]
                    firm = v >= (FLOAT if e == "BU.floating_debt_share" else SHARE) and (kind == "Direct" or bool(r["disclosure"]))
                    ver = tag(ex[i, e]) if firm else "Hypothesis"
                    text = T.exposure_text(e, v)
                    text = text[:1].lower() + text[1:] + ("" if firm or kind == "Direct" else ", of which only part follows this driver")
                    break
            key = (k, {"positive": 1, "negative": -1}.get(r["direction"], 0))
            if key not in found or firm and not found[key][0]:
                found[key] = (firm, text, ver)
        if not secs:
            gaps.append("sector links")
        out[i] = {"risks": found, "gaps": gaps, "sector": T.SECTORS.get(secs[0], T.clean(secs[0])) if secs else nm[i]["sector"]}
    return out


def rho(con, i, j):
    """Correlation of daily returns over the sessions both traded; None when there are too few."""
    a, b = (dict(T.closes(con, x, DAYS + 1)) for x in (i, j))
    d = sorted(set(a) & set(b))
    if len(d) <= MIN_DAYS:
        return None
    ra, rb = ([math.log(s[y] / s[x]) for x, y in zip(d, d[1:])] for s in (a, b))
    return corr_pair(ra, rb, [0] * len(ra))["pooled"]


def check(con, ids=None):
    nm = T.names(con)
    ids = [i for i in dict.fromkeys(ids if ids is not None else default_picks(con)) if i in nm][:MAX]
    pol = T.body(con, "policy_state").get("regime", {})
    gross = pol.get("satellite_gross_cap", 0.0)                                 # no policy state -> no room, never a guess
    exp = exposures(con, ids)
    sym = lambda i: nm[i]["symbol"]
    groups, conflicts = {}, set()
    avoid = [i for (i,) in con.execute("SELECT DISTINCT isin FROM shadow_avoid WHERE logged_on = (SELECT max(logged_on) FROM shadow_avoid) OR gap_20d_bp IS NULL") if i in nm and i not in ids]
    aexp = exposures(con, avoid)
    for i in ids:
        for (k, way), v in exp[i]["risks"].items():
            groups.setdefault((k, way), []).append((i, *v))
    say = {1: "rise helps", -1: "rise hurts", 0: "effect goes both ways"}
    risks = []
    for (k, way), m in groups.items():
        firm = [x for x in m if x[1]]
        for x, y in combinations(sorted(ids.index(x[0]) for x in firm), 2):
            conflicts.add((x, y))
        if len(m) > 1:
            name = ("Weak rupee helps" if way > 0 else "Weak rupee hurts") if k == "inr_usd" else f"{COST[k]}: a {say[way]}" if way else f"{COST[k]}: {say[way]}"
            risks.append({"name": name, "firm": len(firm) > 1, "level": "High" if len(firm) > 1 else "Medium", "driver": k, "share": f"{len(m)} of {len(ids)} picks",
                          "cash": f"All {len(firm)} at the 3% ceiling would be {len(firm) * NAME * 100:.0f}% of capital. Your policy allows one position per shared driver, so {(len(firm) - 1) * NAME * 100:.0f}% would stay in cash." if len(firm) > 1 else None,
                          "avoid": [sym(i) for i in avoid if aexp[i]["risks"].get((k, way), (False,))[0]], "members": [{"isin": i, "symbol": sym(i), "text": t, "firm": f, "ver": v} for i, f, t, v in m]})
    pairs, blind = [], []
    for x, y in combinations(range(len(ids)), 2):
        r = rho(con, ids[x], ids[y])
        if r is None:
            blind.append(f"{sym(ids[x])} and {sym(ids[y])}")
            continue
        pairs.append({"a": sym(ids[x]), "b": sym(ids[y]), "rho": round(r, 2), "over": abs(r) >= RHO})
        if abs(r) >= RHO:
            conflicts.add((x, y))
    pairs.sort(key=lambda p: -abs(p["rho"]))
    by = {}
    for i in ids:
        by.setdefault(exp[i]["sector"], []).append(sym(i))
    crowded = [{"name": s, "members": v, "held": round(len(v) * NAME * 100, 1)} for s, v in by.items() if len(v) * NAME > SECTOR]
    w, n = allowed([exp[i]["sector"] for i in ids], conflicts, gross)
    full = len(ids) * NAME
    level = "None" if len(ids) < 2 else "High" if conflicts or crowded else "Medium" if any(not r["firm"] for r in risks) else "Low"
    helps, hurts = ([sym(i) for i, *_ in groups.get(("inr_usd", s), [])] for s in (1, -1))
    unknown = [{"isin": i, "symbol": sym(i), "text": " and ".join(exp[i]["gaps"])} for i in ids if exp[i]["gaps"]]
    head = {"None": "Pick at least two companies to compare.", "Low": "No shared risk found in what we can see.", "Medium": "Possible overlap, but filings do not settle it.",
            "High": f"{len(ids)} picks, but the policy lets you count only {n} of them at once." if n < len(ids) else "These picks crowd one sector."}[level]
    out = {"picks": [{"isin": i, "symbol": sym(i), "name": nm[i]["name"], "sector": exp[i]["sector"]} for i in ids], "level": level, "head": head, "risks": sorted(risks, key=lambda r: (not r["firm"], -len(r["members"]))),
           "crowded": crowded, "pairs": pairs[:5], "over": sum(p["over"] for p in pairs), "unknown": unknown, "blind": blind, "full": round(full * 100, 1), "room": round(w * 100, 1), "cash": round((full - w) * 100, 1), "count": n, "gross": round(gross * 100, 1),
           "throttled": bool(pol.get("flags_on")), "gauges": sum(f.get("on") is None for f in (pol.get("flags") or {}).values()),
           "offset": f"The rupee pulls {T.joined(helps)} one way and {T.joined(hurts)} the other. That softens the currency risk between them, but how much is not measured, so it earns no extra room here." if helps and hurts else None,
           "short": f"{len(ids)} paper picks, but at most {n} separate bets under your policy." if level == "High" else head, "max": MAX}
    T.assert_plain(out, skip=E.SKIP)
    return out


def write(r, on):
    """Save today's check as JSON and a readable summary; returns both paths."""
    import json
    L = [f"# Shared risks among paper picks, {on}", "", "Paper only and descriptive. No trade, no position size, no derivatives. Ceilings come from SELECTIVE_CALL_POLICY.md.", "", f"**{r['level']}.** {r['head']}", "",
         f"- Every pick at the 3% ceiling: {r['full']}% of capital", f"- Most the policy allows at once: {r['room']}%", f"- Stays in cash or a liquid fund: {r['cash']}%", "", "Cash makes the exposure smaller. It does not cancel it.", ""]
    for x in r["risks"]:
        L += [f"## {x['name']} ({x['level']}, {x['share']})", ""] + [f"- {m['symbol']}: {m['text']} [{m['ver']}]" for m in x["members"]] + ([f"- {x['cash']}"] if x["cash"] else []) + ([f"- On the avoid list with the same risk, for reference: {T.joined(x['avoid'])}"] if x["avoid"] else []) + [""]
    L += ["## Other limits", ""] + [f"- Same sector, {c['name']}: {T.joined(c['members'])} would take {c['held']}% against a 5% limit" for c in r["crowded"]] + [f"- {p['a']} and {p['b']}: price correlation {p['rho']} against a 0.7 limit" for p in r["pairs"] if p["over"]]
    L += ["", "## Not known", ""] + [f"- {u['symbol']}: {u['text']} exposure pending" for u in r["unknown"]] + [f"- {b}: too few shared trading days" for b in r["blind"]] + ["- Currency and commodity cover bought by the companies, costs passed to customers, and home sales priced off dollar rates are not in these figures."]
    out = [E.ROOT / "outputs" / f"overlap_check_{on}.{x}" for x in ("json", "md")]
    out[0].write_text(json.dumps({"as_of": on, **r}, ensure_ascii=False, indent=1), encoding="utf-8")
    out[1].write_text("\n".join(L) + "\n", encoding="utf-8")
    return out


def _selftest(con=None):
    text = re.sub(r"\s+", " ", (E.ROOT / "SELECTIVE_CALL_POLICY.md").read_text(encoding="utf-8"))
    assert "At most 3% per name. At most 5% per sector." in text and "At most one position per correlated thesis (same driver or |rho| >= 0.7 over 250 sessions)" in text, "policy limits changed: update overlap.py"
    near = lambda a, b: abs(a[0] - b[0]) < 1e-9 and a[1] == b[1]
    assert near(allowed(["a", "b", "c"], set(), .15), (.09, 3)) and near(allowed(["a", "b", "c"], {(0, 1)}, .15), (.06, 2)) and near(allowed(["a", "a"], set(), .15), (.05, 2))
    assert near(allowed(["a", "b", "c"], {(0, 1), (1, 2)}, .15), (.06, 2)) and allowed(["a", "b"], set(), 0.0) == (0.0, 0) and near(allowed(list("abcdef"), set(), .15), (.15, 5)) and allowed([], set(), .15) == (0.0, 0)
    if con is None:
        return
    r = check(con)
    assert abs(r["full"] - r["room"] - r["cash"]) < 0.11 and r["room"] <= r["gross"] + 1e-9 and len(r["picks"]) <= MAX
    two = check(con, ["INE009A01021", "INE467B01029"])                           # INFY and TCS: both net earners of foreign currency
    assert two["level"] == "High" and two["count"] == 1 and two["cash"] == 3.0 and two["risks"][0]["name"] == "Weak rupee helps", two
    assert check(con, [])["level"] == "None" and check(con, ["INE009A01021"])["cash"] == 0.0


if __name__ == "__main__":
    import json
    import sqlite3
    sys.stdout.reconfigure(encoding="utf-8")
    c = sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    _selftest(c)
    print("overlap selftest ok")
    if sys.argv[1:] == ["write"]:
        print(*write(check(c), T.now().date().isoformat()), sep="\n")
    elif sys.argv[1:]:
        sys.exit("usage: overlap.py [write]")
    else:
        print(json.dumps(check(c), ensure_ascii=False, indent=1))
