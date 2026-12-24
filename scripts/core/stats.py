"""The only sanctioned way to get correlations and multiple-testing adjustments (RULES §1.1, §1.2).
Do not call numpy.corrcoef / pandas .corr() in analysis code; call corr_pair.
"""
import numpy as np


def corr_pair(y, x, entity):
    """Pooled and within-entity (entity-demeaned) Pearson correlation.
    Returns dict(pooled, within, n_entities, n_obs, fixed_effect_flag).
    Rows with a missing y or x are dropped (and counted); missing is never filled.
    """
    y, x, e = np.asarray(y, float), np.asarray(x, float), np.asarray(entity)
    ok = ~(np.isnan(y) | np.isnan(x))
    y, x, e = y[ok], x[ok], e[ok]
    n = len(y)
    ents = np.unique(e)

    def r(a, b):
        if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
            return None
        return float(np.corrcoef(a, b)[0, 1])

    yd, xd = y.copy(), x.copy()
    for k in ents:
        m = e == k
        yd[m] -= y[m].mean()
        xd[m] -= x[m].mean()
    pooled, within = r(y, x), (r(yd, xd) if len(ents) < n else None)
    # fixed effect: pooled looks material but within collapses toward zero
    fe = pooled is not None and within is not None and abs(pooled) >= 0.3 and abs(within) < 0.5 * abs(pooled)
    return {"pooled": pooled, "within": within, "n_entities": int(len(ents)), "n_obs": int(n),
            "n_dropped_missing": int((~ok).sum()), "fixed_effect_flag": bool(fe)}


def bh_adjust(pvals):
    """Benjamini-Hochberg adjusted p-values, same order as input. None stays None."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    out = [None] * len(pvals)
    if not m:
        return out
    order = sorted(idx, key=lambda i: pvals[i])
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, pvals[i] * m / rank)
        out[i] = prev
    return out


def base_rate_compare(hits, n, base_rate):
    """'X coincides with Y' check (RULES §1.3): observed rate vs base rate, one-sided binomial p."""
    from scipy.stats import binom      # exact sum overflowed floats at n in the thousands
    rate = hits / n if n else None
    p_ge = float(binom.sf(hits - 1, n, base_rate)) if n else None
    return {"observed_rate": rate, "base_rate": base_rate, "n": n,
            "verdict": None if rate is None else ("below_base: evidence against" if rate < base_rate else "at_or_above_base"),
            "p_one_sided": p_ge}


T_BAR = 3.0  # Harvey-Liu-Zhu (SPEC §6); 1.96 is not a bar
EULER = 0.5772156649


def effective_breadth(n, rho):
    """BR = N / (1 + (N-1) rho)  (SPEC §0, §5)."""
    return n / (1 + (n - 1) * rho)


def effective_breadth_from_corr(C):
    """Breadth of a registry from its correlation matrix, using the mean off-diagonal correlation."""
    C = np.asarray(C, float)
    n = len(C)
    if n < 2:
        return float(n), None
    rho = (C.sum() - np.trace(C)) / (n * (n - 1))
    return effective_breadth(n, rho), float(rho)


def expected_max_sharpe(n_trials):
    """E[max SR] of N independent zero-skill trials, unit-variance Sharpe (Bailey, Borwein, Lopez de Prado, Zhu)."""
    from statistics import NormalDist
    if n_trials < 2:
        return 0.0
    z = NormalDist().inv_cdf
    return (1 - EULER) * z(1 - 1 / n_trials) + EULER * z(1 - 1 / (n_trials * np.e))


def min_backtest_years(n_trials, sharpe=1.0):
    """Years of data needed so that N trials can't produce an annual Sharpe of `sharpe` by luck alone."""
    return (expected_max_sharpe(n_trials) / sharpe) ** 2


def max_configs(years, sharpe=1.0):
    """Largest N whose min_backtest_years <= years (SPEC §6: ~45 at 5y, ~7 at 2y)."""
    n = 1
    while min_backtest_years(n + 1, sharpe) <= years:
        n += 1
    return n


def pbo_cscv(M, S=16):
    """Probability of backtest overfitting via combinatorially symmetric cross-validation.
    M: T x N matrix of per-period returns for N trial configurations. Reject if PBO > 0.05 (SPEC §6)."""
    from itertools import combinations
    M = np.asarray(M, float)
    T, N = M.shape
    blocks = np.array_split(np.arange(T - T % S), S)
    sr = lambda X: X.mean(0) / X.std(0, ddof=1)
    logits = []
    for c in combinations(range(S), S // 2):
        tr = np.concatenate([blocks[i] for i in c])
        te = np.concatenate([blocks[i] for i in range(S) if i not in c])
        best = int(np.argmax(sr(M[tr])))
        oos = sr(M[te])
        w = (oos < oos[best]).sum() / (N + 1) + 0.5 / (N + 1)  # relative rank in (0,1)
        logits.append(np.log(w / (1 - w)))
    logits = np.array(logits)
    return {"pbo": float((logits <= 0).mean()), "n_splits": len(logits), "S": S, "n_trials": N}


def passes_bar(t_stat, n_trials, years, pbo=None, oos_ok=None):
    """All SPEC §6 conditions; returns (ok, reasons). Missing inputs fail (never assumed)."""
    reasons = []
    if t_stat is None or abs(t_stat) <= T_BAR:
        reasons.append(f"|t| <= {T_BAR}")
    if n_trials is None:
        reasons.append("n_trials not recorded")
    elif n_trials > max_configs(years):
        reasons.append(f"{n_trials} trials > {max_configs(years)} supported by {years:.1f}y")
    if pbo is None or pbo > 0.05:
        reasons.append("PBO missing or > 0.05")
    if oos_ok is not True:
        reasons.append("no pre-declared out-of-sample pass")
    return (not reasons), reasons


def _selftest():
    # SPEC §0 quotes ~1.01 (N=50) and ~1.04 (N=330) at rho=0.23, but its own formula gives 4.07 and 4.30
    # (asymptote 1/rho = 4.35). We implement the formula as written; the conclusion (count stops mattering) holds.
    assert abs(effective_breadth(50, 0.23) - 4.075) < 0.01 and abs(effective_breadth(330, 0.23) - 4.30) < 0.01
    assert effective_breadth(1000, 0.23) < 1 / 0.23
    assert abs(max_configs(5) - 45) <= 2 and abs(max_configs(2) - 7) <= 1, (max_configs(5), max_configs(2))
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 0.01, size=(800, 20))
    assert 0.2 < pbo_cscv(noise)["pbo"] < 0.8                      # pure noise: overfit ~ coin flip
    skill = noise.copy(); skill[:, 0] += 0.004
    assert pbo_cscv(skill)["pbo"] < 0.05                           # one real edge: selection holds OOS
    ok, why = passes_bar(2.5, 10, 5, 0.01, True)
    assert not ok and why == ["|t| <= 3.0"]
    # The prototype trap: one entity high on both x and y drives a pooled correlation.
    rng = np.random.default_rng(0)
    ent = np.repeat(list("ABCDEF"), 4)
    x = rng.normal(size=24); y = rng.normal(size=24)
    x[ent == "A"] += 4; y[ent == "A"] += 4
    r = corr_pair(y, x, ent)
    assert r["pooled"] > 0.6 and abs(r["within"]) < 0.3 and r["fixed_effect_flag"], r
    assert corr_pair([1, 2, np.nan, 4], [1, 2, 3, 4], ["a"] * 4)["n_dropped_missing"] == 1
    adj = bh_adjust([0.01, 0.04, None, 0.03])
    assert adj[2] is None and abs(adj[0] - 0.03) < 1e-12 and abs(adj[1] - 0.04) < 1e-12
    # prototype: 25% of long silences on deflection turns vs 32% base -> evidence against
    assert base_rate_compare(1, 4, 0.32)["verdict"].startswith("below_base")


if __name__ == "__main__":
    _selftest(); print("stats selftest ok")
