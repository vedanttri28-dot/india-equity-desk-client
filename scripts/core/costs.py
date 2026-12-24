"""Round-trip cost model and publication gate (SPEC §8). Nothing is reported gross.

Rates: SPEC §8, from a discount broker's published schedule retrieved 2026-12-15 (operator's arithmetic).
Futures STT 0.05% is UNVERIFIED against a Finance Act / CBDT notification.
Impact cost for mid/small caps is unmeasured in public data: returned as None, never invented (SPEC §2).
"""

ROUND_TRIP_BP = {
    "delivery": {"bp": 22.2, "verification": "unverified", "note": "zero brokerage; 20bp of it is STT"},
    "intraday": {"bp": 4.0,  "verification": "unverified", "note": "operator figure 2026-12-17 (~3.5-4 bp statutory, same-day cash exit); brokerage and spread excluded"},
    "futures":  {"bp": 5.6,  "verification": "unverified", "note": "on notional; STT 0.05% not confirmed vs CBDT"},
}
NIFTY50_IMPACT_BP_MAX = 50  # NSE: impact cost <= 0.50% for a 10 cr basket, Nifty 50 constituents only


def round_trip_bp(instrument, nifty50_member=False):
    c = ROUND_TRIP_BP[instrument]
    impact = None  # unmeasured outside Nifty 50; bound only inside it
    return {"instrument": instrument, "explicit_bp": c["bp"], "impact_bp_upper": NIFTY50_IMPACT_BP_MAX if nifty50_member else None,
            "impact_known": nifty50_member, "verification": c["verification"], "note": c["note"]}


def cost_hurdle(expected_edge_bp, legs):
    """legs: list of instruments ('delivery' / 'futures'), one round trip each.
    Passes only if expected edge > explicit cost; impact unknown is stated, not assumed zero."""
    if expected_edge_bp is None:
        return {"passes": False, "reason": "expected edge not measured", "cost_bp": None}
    costs = [round_trip_bp(l) for l in legs]
    total = sum(c["explicit_bp"] for c in costs)
    return {"passes": expected_edge_bp > total, "expected_edge_bp": expected_edge_bp, "cost_bp": round(total, 2),
            "impact": "unmeasured (excluded; true hurdle is higher)", "rates_verification": "unverified",
            "reason": None if expected_edge_bp > total else f"edge {expected_edge_bp}bp <= cost {total:.1f}bp"}


def _selftest():
    assert cost_hurdle(30, ["delivery"])["passes"]
    assert not cost_hurdle(20, ["delivery"])["passes"]
    assert not cost_hurdle(10, ["futures", "futures"])["passes"]       # pair: 11.2bp
    assert not cost_hurdle(None, ["delivery"])["passes"]


if __name__ == "__main__":
    _selftest(); print("costs selftest ok")
