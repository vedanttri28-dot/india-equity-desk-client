"""Policy engine for SELECTIVE_CALL_POLICY.md v1 (2026-12-17). Deterministic; no orders, no sizes as instructions.

  python scripts/policy_engine.py <date>      recompute policy state (hurdles, regime flags, kill switch, paper scoring,
                                              shadow avoid book, setup scorecard) -> table policy_state + outputs JSON
  python scripts/policy_engine.py override "<rule>" "<reason>" [who]   append to state/override_log.jsonl

Numbers below are the policy's; the self-test fails if they drift from SELECTIVE_CALL_POLICY.md v1.
"""
import json, re, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from core.costs import round_trip_bp
from factor_returns import without_demergers                                   # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
POLICY = {"version": "v1 2026-12-17", "liquid_fund_yield": 0.065, "stcg": 0.20, "ltcg": 0.125,
          "max_new_calls_week": 2, "max_name": 0.03, "max_sector": 0.05, "max_gross": 0.15, "kelly_fraction": 0.25,
          "stop_pct": 0.08, "stop_sigma": 2.0, "time_stop_sessions": 20, "kill_drawdown": -0.10,
          "override_rate_max": 0.2, "kill_min_outcomes": 20,
          "regime": {"vix": 20.0, "dma": 200, "fii_20d_cr": -20000.0, "gpr_pct": 0.95},
          "regime_caps": {0: (0.15, 1.0), 1: (0.075, 1.5), 2: (0.0, None)}}
_IN = ROOT / "config/operator_inputs.json"      # written only by the operator: scripts/graduation_check.py set-yield
if _IN.exists():
    POLICY["liquid_fund_yield"] = float(json.loads(_IN.read_text(encoding="utf-8"))["liquid_fund_yield"])
    assert 0.03 <= POLICY["liquid_fund_yield"] <= 0.10, "liquid_fund_yield in config/operator_inputs.json is outside 3% to 10%"
SLIP = [(500, 5), (100, 10), (35, 20)]          # (min avg daily delivery Rs cr, slippage bp): ASSUMPTION until measured
HORIZONS = {"same_day": 0, "5d": 5, "20d": 20}
OVERRIDES = ROOT / "state/override_log.jsonl"
KILL = ROOT / "state/kill_switch.json"


def slippage_bp(deliv_cr):
    """Assumed slippage by liquidity bucket; None = below the floor (not eligible)."""
    if deliv_cr is None:
        return None
    return next((bp for floor, bp in SLIP if deliv_cr >= floor), None)


def index_mean_bp(con, k):
    if k == 0:
        return 0.0
    s = pd.Series(dict(con.execute("SELECT date, adj_close FROM price_daily WHERE entity = 'NIFTY500' ORDER BY date"))).astype(float)
    return float((s.shift(-k) / s - 1).dropna().mean() * 1e4)


def hurdle(k, slip_bp, idx_bp=0.0):
    """Required gross move (bp) for a hold of k sessions: cost + slippage + opportunity grossed up for STCG."""
    cost = round_trip_bp("intraday" if k == 0 else "delivery")["explicit_bp"]
    liquid = POLICY["liquid_fund_yield"] * k / 250 * 1e4
    opp = max(liquid, idx_bp)
    return {"sessions": k, "cost_bp": cost, "slippage_bp": slip_bp, "liquid_fund_bp": round(liquid, 1), "index_mean_bp": round(idx_bp, 1),
            "opportunity_bp": round(opp, 1), "tax": POLICY["stcg"], "required_gross_bp": round(cost + slip_bp + opp / (1 - POLICY["stcg"]), 1)}


def after_tax_edge(gross_bp, h):
    """After-tax net edge vs the hurdle (bp); a loss is not taxed (no offset assumed)."""
    pre = gross_bp - h["cost_bp"] - h["slippage_bp"]
    return round((pre * (1 - POLICY["stcg"]) if pre > 0 else pre) - h["opportunity_bp"], 1)


def envelope(mu, sigma, used_sector=0.0, used_gross=0.0, gross_cap=None):
    """Research allocation envelope (fraction of capital), never an instruction. 0 without a measured edge."""
    if mu is None or sigma is None or mu <= 0 or sigma <= 0:
        return 0.0
    w = POLICY["kelly_fraction"] * mu / sigma ** 2
    cap = POLICY["max_gross"] if gross_cap is None else gross_cap
    return round(max(0.0, min(w, POLICY["max_name"], POLICY["max_sector"] - used_sector, cap - used_gross)), 4)


def stop_level(entry, daily_sd, sessions):
    """The tighter of -8% and -2 sigma over the sessions held."""
    return round(entry * (1 - min(POLICY["stop_pct"], POLICY["stop_sigma"] * daily_sd * np.sqrt(max(sessions, 1)))), 2)


def regime_flags(con, asof):
    R, out = POLICY["regime"], {}
    vix = con.execute("SELECT date, adj_close FROM price_daily WHERE entity = 'INDIAVIX' AND date <= ? ORDER BY date DESC LIMIT 1", (asof,)).fetchone()
    out["India VIX above 20"] = {"on": bool(vix and vix[1] > R["vix"]), "value": vix and round(vix[1], 2), "as_of": vix and vix[0]}
    n5 = [r[0] for r in con.execute("SELECT adj_close FROM price_daily WHERE entity = 'NIFTY500' AND date <= ? ORDER BY date DESC LIMIT ?", (asof, R["dma"]))]
    last_d = con.execute("SELECT max(date) FROM price_daily WHERE entity = 'NIFTY500' AND date <= ?", (asof,)).fetchone()[0]
    out["Nifty 500 below 200-day average"] = ({"on": n5[0] < np.mean(n5), "value": round(n5[0] / np.mean(n5) - 1, 4), "as_of": last_d}
                                              if len(n5) == R["dma"] else {"on": None, "value": None, "as_of": None, "note": "not enough data"})
    fii = [r[0] for r in con.execute("SELECT value FROM macro_series WHERE series_id = 'FII_NET_CASH' AND period <= ? ORDER BY period DESC LIMIT 20", (asof,))]
    out["FII 20-day net selling above Rs 20,000 cr"] = ({"on": sum(fii) < R["fii_20d_cr"], "value": round(sum(fii)), "as_of": asof} if len(fii) == 20
                                                       else {"on": None, "value": round(sum(fii)) if fii else None, "note": f"not enough data ({len(fii)} of 20 sessions stored)"})
    gpr = [r[0] for r in con.execute("SELECT value FROM macro_series WHERE series_id = 'GPR_DAILY' AND period <= ? ORDER BY period DESC LIMIT 251", (asof,))]
    out["Geopolitical risk spike"] = ({"on": gpr[0] > np.quantile(gpr[1:], R["gpr_pct"]), "value": gpr[0]} if len(gpr) == 251
                                      else {"on": None, "value": gpr[0] if gpr else None, "note": f"not enough data ({len(gpr)} of 251 observations stored)"})
    n_on = sum(1 for f in out.values() if f["on"])
    cap, mult = POLICY["regime_caps"][min(n_on, 2)]
    return {"flags": out, "flags_on": n_on, "flags_unavailable": sum(1 for f in out.values() if f["on"] is None),
            "satellite_gross_cap": cap, "edge_multiplier": mult}


def score_paper(con, asof):
    """Fill 1/5/20-session outcomes for paper rows whose windows have closed: stock minus NIFTY 500, net of delivery
    cost and assumed slippage, after STCG on gains. Watch rows are scored the same way, labelled 'watch'."""
    cols = [r[1] for r in con.execute("PRAGMA table_info(paper_long)")]
    for c in ("setup", "ex_1d_bp", "ex_5d_bp", "ex_20d_bp", "net_20d_after_tax_bp", "scored_at"):
        if c not in cols:
            con.execute(f"ALTER TABLE paper_long ADD COLUMN {c} {'TEXT' if c in ('setup', 'scored_at') else 'REAL'}")
    px = pd.read_sql("SELECT entity, date, adj_close FROM price_daily WHERE kind IN ('stock', 'index') AND date <= ?", con, params=(asof,)) \
        .pivot_table(index="date", columns="entity", values="adj_close")
    px = without_demergers(con, px)                    # holders receive the demerged company's shares: the ex-day drop is not a loss
    rows = con.execute("SELECT rowid, isin, entry_ref_date FROM paper_long").fetchall()
    for rid, isin, d0 in rows:
        if isin not in px or d0 not in px.index:
            continue
        i = px.index.get_loc(d0)
        res = {}
        for k in (1, 5, 20):
            if i + k < len(px.index) and not px[[isin, "NIFTY500"]].iloc[[i, i + k]].isna().any().any():
                a, b = px.index[i], px.index[i + k]
                res[k] = ((px.at[b, isin] / px.at[a, isin]) - (px.at[b, "NIFTY500"] / px.at[a, "NIFTY500"])) * 1e4 - round_trip_bp("delivery")["explicit_bp"]
        if res:
            n20 = res.get(20)
            con.execute("UPDATE paper_long SET ex_1d_bp = ?, ex_5d_bp = ?, ex_20d_bp = ?, net_20d_after_tax_bp = ?, scored_at = ? WHERE rowid = ?",
                        (res.get(1), res.get(5), n20, None if n20 is None else (n20 * (1 - POLICY["stcg"]) if n20 > 0 else n20),
                         datetime.now(IST).isoformat(timespec="seconds"), rid))


def shadow_avoid(con, asof, avoid, upto=None):
    """Avoid names tracked AS IF short, research only (no trades): Nifty 500 minus stock over 1/5/20 sessions.
    asof = the screen that listed them; upto = prices used for scoring, so a window is scored on the day it closes, not at the next weekly screen."""
    con.execute("""CREATE TABLE IF NOT EXISTS shadow_avoid (logged_on TEXT, isin TEXT, symbol TEXT, reason TEXT, verified INTEGER,
                   entry_ref_date TEXT, entry_ref_close REAL, gap_1d_bp REAL, gap_5d_bp REAL, gap_20d_bp REAL, scored_at TEXT,
                   PRIMARY KEY (logged_on, isin))""")
    for a in avoid:
        if con.execute("SELECT 1 FROM shadow_avoid WHERE isin = ? AND logged_on < ? AND gap_20d_bp IS NULL", (a["isin"], asof)).fetchone():
            continue                                     # still inside an open window: the weekly screen would count it twice
        r = con.execute("SELECT date, adj_close FROM price_daily WHERE entity = ? AND date <= ? ORDER BY date DESC LIMIT 1", (a["isin"], asof)).fetchone()
        con.execute("INSERT OR IGNORE INTO shadow_avoid (logged_on, isin, symbol, reason, verified, entry_ref_date, entry_ref_close) VALUES (?,?,?,?,?,?,?)",
                    (asof, a["isin"], a["symbol"], "; ".join(a["reasons"])[:400], int(a.get("severity", 1) >= 2), r and r[0], r and r[1]))
    px = pd.read_sql("SELECT entity, date, adj_close FROM price_daily WHERE kind IN ('stock', 'index') AND date <= ?", con, params=(upto or asof,)) \
        .pivot_table(index="date", columns="entity", values="adj_close")
    px = without_demergers(con, px)                    # holders receive the demerged company's shares: the ex-day drop is not a loss
    for logged, isin, d0 in con.execute("SELECT logged_on, isin, entry_ref_date FROM shadow_avoid").fetchall():
        if isin not in px or d0 not in px.index:
            continue
        i, v = px.index.get_loc(d0), {}
        for k in (1, 5, 20):
            if i + k < len(px.index) and not px[[isin, "NIFTY500"]].iloc[[i, i + k]].isna().any().any():
                a, b = px.index[i], px.index[i + k]
                v[k] = ((px.at[b, "NIFTY500"] / px.at[a, "NIFTY500"]) - (px.at[b, isin] / px.at[a, isin])) * 1e4
        if v:
            con.execute("UPDATE shadow_avoid SET gap_1d_bp = ?, gap_5d_bp = ?, gap_20d_bp = ?, scored_at = ? WHERE logged_on = ? AND isin = ?",
                        (v.get(1), v.get(5), v.get(20), datetime.now(IST).isoformat(timespec="seconds"), logged, isin))


def setup_scorecard(con):
    """Hit rate and mean/median net 20-session result per setup and kind; n is always shown (no pruning below 20)."""
    d = pd.read_sql("SELECT coalesce(setup, trigger) AS setup, kind, ex_5d_bp, ex_20d_bp, net_20d_after_tax_bp FROM paper_long", con)
    out = []
    for (s, k), g in d.groupby(["setup", "kind"]):
        done = g.dropna(subset=["ex_20d_bp"])
        out.append({"setup": s, "kind": k, "logged": len(g), "scored_20d": len(done),
                    "hit_rate": round(float((done.net_20d_after_tax_bp > 0).mean()), 2) if len(done) else None,
                    "mean_net_after_tax_bp": round(float(done.net_20d_after_tax_bp.mean()), 1) if len(done) else None,
                    "median_net_after_tax_bp": round(float(done.net_20d_after_tax_bp.median()), 1) if len(done) else None,
                    "worst_bp": round(float(done.net_20d_after_tax_bp.min()), 1) if len(done) else None,
                    "verdict": "too few outcomes to judge" if len(done) < POLICY["kill_min_outcomes"] else "judge against kill criteria"})
    return out


def kill_switch(con):
    """Satellite drawdown from closed CALL outcomes (watch rows excluded), equal weight; and the override rate."""
    calls = [r[0] for r in con.execute("SELECT net_20d_after_tax_bp FROM paper_long WHERE kind = 'call' AND net_20d_after_tax_bp IS NOT NULL ORDER BY entry_ref_date")]
    eq = np.cumprod([1 + x / 1e4 for x in calls]) if calls else np.array([1.0])
    dd = float(eq[-1] / np.maximum.accumulate(eq).max() - 1) if calls else 0.0
    ov = sum(1 for _ in open(OVERRIDES, encoding="utf-8")) if OVERRIDES.exists() else 0
    n_calls = con.execute("SELECT count(*) FROM paper_long WHERE kind = 'call'").fetchone()[0]
    st = {"drawdown": round(dd, 4), "limit": POLICY["kill_drawdown"], "tripped": dd <= POLICY["kill_drawdown"],
          "closed_call_outcomes": len(calls), "overrides": ov, "override_rate": round(ov / n_calls, 2) if n_calls else None,
          "project_kill_check": f"{len(calls)} of {POLICY['kill_min_outcomes']}-30 outcomes needed before the 6-month review"}
    KILL.write_text(json.dumps({**st, "updated_at": datetime.now(IST).isoformat(timespec="seconds")}, indent=1), encoding="utf-8")
    return st


def log_override(rule, reason, who="operator"):
    with open(OVERRIDES, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": datetime.now(IST).isoformat(timespec="seconds"), "rule": rule, "reason": reason, "who": who}) + "\n")


def main(asof):
    con = sqlite3.connect(ROOT / "data/research.db")
    hz = {}
    for b, slip in (("Rs 500 cr+ a day", 5), ("Rs 100-500 cr", 10), ("Rs 35-100 cr", 20)):
        hz[b] = {name: hurdle(k, slip, index_mean_bp(con, k)) for name, k in HORIZONS.items()}
    reg = regime_flags(con, asof)
    score_paper(con, asof)
    scr = con.execute("SELECT body_json FROM selective_long_screen WHERE as_of = ?", (asof,)).fetchone() \
        or con.execute("SELECT body_json FROM selective_long_screen ORDER BY as_of DESC LIMIT 1").fetchone()
    screen = json.loads(scr[0]) if scr else {"calls": [], "watch": [], "avoid": []}
    shadow_avoid(con, screen.get("as_of", asof), screen.get("avoid", []), asof)
    calls = screen.get("calls", [])
    port = {"calls": len(calls), "gross": 0.0, "cap": reg["satellite_gross_cap"], "sectors": {},
            "note": "no calls this week: satellite stays in the liquid fund; nothing to size"} if not calls else {"calls": len(calls)}
    state = {"as_of": asof, "computed_at": datetime.now(IST).isoformat(timespec="seconds"), "policy": POLICY["version"],
             "hurdles": hz, "slippage_note": "assumed by liquidity bucket until measured from fills", "regime": reg,
             "kill_switch": kill_switch(con), "portfolio": port, "scorecard": setup_scorecard(con),
             "shadow_avoid": [dict(zip(("symbol", "verified", "entry_ref_date", "entry_ref_close", "gap_1d_bp", "gap_5d_bp", "gap_20d_bp"), r))
                              for r in con.execute("SELECT symbol, verified, entry_ref_date, entry_ref_close, gap_1d_bp, gap_5d_bp, gap_20d_bp FROM shadow_avoid ORDER BY verified DESC, symbol")]}
    state["regime"]["flags"] = {k: {kk: (bool(vv) if isinstance(vv, np.bool_) else vv) for kk, vv in v.items()} for k, v in reg["flags"].items()}
    # the slippage figures every hurdle uses, stored where the dashboard and later measured fills can sit beside them
    con.execute("""CREATE TABLE IF NOT EXISTS slippage_assumption (bucket TEXT PRIMARY KEY, min_delivery_cr REAL, slippage_bp REAL,
                   basis TEXT, measured_bp REAL, measured_n INTEGER, note TEXT)""")
    for (floor, bp), lab in zip(SLIP, ("Rs 500 cr+ a day", "Rs 100-500 cr", "Rs 35-100 cr")):
        con.execute("""INSERT INTO slippage_assumption (bucket, min_delivery_cr, slippage_bp, basis, note) VALUES (?,?,?,?,?)
                       ON CONFLICT(bucket) DO UPDATE SET min_delivery_cr = excluded.min_delivery_cr, slippage_bp = excluded.slippage_bp""",
                    (lab, floor, bp, "assumption (IPS v1)", "delivery-value history starts 2026-12-15; backtests use traded value, which is larger, so "
                     "they assign slippage on the low side; measured_bp stays empty until broker fills or paper execution exist"))
    con.execute("CREATE TABLE IF NOT EXISTS policy_state (as_of TEXT PRIMARY KEY, computed_at TEXT, body_json TEXT)")
    con.execute("INSERT OR REPLACE INTO policy_state VALUES (?,?,?)", (asof, state["computed_at"], json.dumps(state, default=float)))
    con.commit()
    (ROOT / f"outputs/policy_state_{asof}.json").write_text(json.dumps(state, indent=1, default=float), encoding="utf-8")
    return state


def _selftest():
    assert (POLICY["max_name"], POLICY["max_sector"], POLICY["max_gross"], POLICY["stop_pct"], POLICY["kill_drawdown"]) == (0.03, 0.05, 0.15, 0.08, -0.10)
    assert slippage_bp(745) == 5 and slippage_bp(158) == 10 and slippage_bp(35.4) == 20 and slippage_bp(20) is None
    h = hurdle(20, 5, 115.0)
    assert h["opportunity_bp"] == 115.0 and abs(h["required_gross_bp"] - (22.2 + 5 + 115 / 0.8)) < 0.11
    assert hurdle(0, 5)["cost_bp"] == 4.0 and hurdle(0, 5)["opportunity_bp"] == 0.0
    assert after_tax_edge(h["required_gross_bp"], h) > -0.2 and after_tax_edge(100, h) < 0
    assert envelope(None, 0.3) == 0.0 and envelope(0.10, 0.30) == 0.03 and envelope(0.10, 0.30, used_sector=0.04) == 0.01
    assert stop_level(100, 0.01, 1) == 98.0 and stop_level(100, 0.03, 4) == 92.0      # 2 sigma vs -8%, tighter wins


if __name__ == "__main__":
    _selftest()
    if len(sys.argv) > 2 and sys.argv[1] == "override":
        log_override(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "", sys.argv[4] if len(sys.argv) > 4 else "operator")
        print("override logged"); sys.exit()
    s = main(sys.argv[1] if len(sys.argv) > 1 else datetime.now(IST).date().isoformat())
    print(json.dumps({k: s[k] for k in ("regime", "kill_switch", "portfolio")}, indent=1, default=float))
    print(json.dumps(s["hurdles"]["Rs 500 cr+ a day"], indent=1))
    print(s["scorecard"]); print(s["shadow_avoid"])
