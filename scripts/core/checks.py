"""Degeneracy sweep (RULES §1.4, §11.3): every input moved alone must move the output."""


def degeneracy_sweep(f, base: dict, bump=0.05, skip=()):
    """Return list of inputs the output does NOT respond to. Empty list = pass."""
    y0 = f(**base)
    dead = []
    for k, v in base.items():
        if k in skip or not isinstance(v, (int, float)):
            continue
        moved = dict(base, **{k: v * (1 + bump) if v else bump})
        if abs(f(**moved) - y0) < 1e-12 * max(1.0, abs(y0)):
            dead.append(k)
    return dead


def vendor_adjusted_before(con, isin, ex_date, tick=0.05, days=5, table="price_daily"):
    """True if the vendor close series is back-adjusted before ex_date: NSE prints on a 0.05 tick, so
    unadjusted pre-ex closes sit on the tick and adjusted ones do not. Needs >= 3 pre-ex rows."""
    kind = "stock_former" if table == "price_daily_former" else "stock"
    rows = [r[0] for r in con.execute(f"""SELECT close FROM {table} WHERE entity = ? AND kind = ?
        AND date < ? ORDER BY date DESC LIMIT ?""", (isin, kind, ex_date, days))]
    if len(rows) < 3:
        return None
    off = [abs(c / tick - round(c / tick)) > 1e-3 for c in rows]
    return sum(off) == len(off)


def ex_date_gap(con, isin, ex_date, market="NIFTY50", table="price_daily"):
    """Stock log return on the first session >= ex_date minus the market's. An unadjusted bonus/split shows as a
    gap of -log(ratio) (1:1 bonus -> -0.69); an adjusted series shows an ordinary day. None if prices are missing."""
    import math
    def two(entity, tbl):
        r = con.execute(f"""SELECT close FROM {tbl} WHERE entity = ? AND date < ? ORDER BY date DESC LIMIT 1""", (entity, ex_date)).fetchone()
        a = con.execute(f"""SELECT close FROM {tbl} WHERE entity = ? AND date >= ? ORDER BY date LIMIT 1""", (entity, ex_date)).fetchone()
        return None if not (r and a and r[0] and a[0]) else math.log(a[0] / r[0])
    assert table in ("price_daily", "price_daily_former")
    s, m = two(isin, table), two(market, "price_daily")
    return None if s is None or m is None else s - m


def adjustment_verdict(tick_ok, gap, big=0.10):
    """'adjusted' if the ex-date move is ordinary (|gap| < big) or the tick test passes; 'NOT adjusted' only when
    both point that way; 'unclear' when data is missing."""
    if gap is None and tick_ok is None:
        return "unclear"
    if (gap is not None and abs(gap) < big) or tick_ok is True:
        return "adjusted"
    if gap is not None and gap <= -big and tick_ok is False:
        return "NOT adjusted"
    return "unclear"


def _selftest():
    # the prototype's bug: growth == required return makes the exit multiple invariant
    def required_exit_multiple(price, eps, g, r):
        return price / eps * ((1 + r) / (1 + g)) ** 5
    assert degeneracy_sweep(required_exit_multiple, dict(price=900, eps=15, g=0.12, r=0.13)) == []
    assert degeneracy_sweep(lambda a, b: a * 2, dict(a=1.0, b=2.0)) == ["b"]
    assert adjustment_verdict(False, 0.011) == "adjusted"          # WIPRO 2019 bonus: tick test misfires, no gap
    assert adjustment_verdict(False, -0.69) == "NOT adjusted"      # unadjusted 1:1 bonus
    assert adjustment_verdict(None, None) == "unclear"


if __name__ == "__main__":
    _selftest(); print("checks selftest ok")
