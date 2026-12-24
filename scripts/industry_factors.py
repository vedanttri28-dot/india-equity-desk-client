"""Per-industry factor library: DECLARED, NOT BUILT (2026-12-19). `python scripts/industry_factors.py` prints the declaration.

Nothing here computes a number, and nothing is registered in test_registry: declare each module there, with its window and pass rule,
BEFORE its first run. Point in time throughout: members from index_membership on the date, figures by their filing time.

History we can honestly expect (not 40 to 50 years): macro series 30 to 45 years, stock prices 15 to 25, annual reports 15 to 20 reliable,
earnings-call transcripts 10 to 15. On disk today: prices and indices from 2019, one annual report per company, calls mostly from 2024.
"""
MODULES = [
    {"what": "Cost and currency profile from annual reports", "state": "Running for the industries listed above",
     "how": "breadth_audit.py --module=<industry>", "needs": None},
    {"what": "Price factors inside each industry: momentum, low volatility, reversal, hard-to-trade, size", "state": "Declared, not built. Size needs a dated share count we do not have.",
     "how": "factor_returns.py legs, ranked inside the industry; only industries with 10 or more members on the date", "needs": "a dated share count, for size only"},
    {"what": "Macro regression as a cross-check only", "state": "Declared, not built",
     "how": "one multivariate regression per industry on its declared drivers, beside the filed figures and never replacing them (SPEC section 5)", "needs": None},
    {"what": "Wording of earnings calls inside an industry", "state": "Declared, waiting for more calls",
     "how": "text_metrics.py measures against industry peers; 8 or more calls for each of 5 or more companies", "needs": "older transcripts (blocked task)"},
    {"what": "Which factor matters most in this industry", "state": "Declared. Needs the lines above first.",
     "how": "share of explained variation over all orderings (as beta_attribution.py), with its change across windows shown; description, not a choice of winner", "needs": "the modules above"},
]


def _selftest():
    assert all(m["what"] and m["state"] and m["how"] for m in MODULES) and len({m["what"] for m in MODULES}) == len(MODULES)


if __name__ == "__main__":
    _selftest()
    for m in MODULES:
        print(f"- {m['what']}\n    state: {m['state']}\n    how:   {m['how']}\n    needs: {m['needs'] or 'nothing further'}")
