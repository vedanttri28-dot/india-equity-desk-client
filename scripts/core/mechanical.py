"""Mechanical corporate-action ex-dates (RULES §9): one wording rule, one window check, shared by every v2 scorer.

Sources: mechanical_event (NSE list, history to 2026-12-15) and catalyst_calendar 'ex_date:' rows (NSE, fetched daily).
Point in time: NSE gives no dissemination time for these lists, so announced_at stays NULL and an action counts as known on
its ex-date, never earlier. A window is checked only after it has closed, so every ex-date inside it is <= the scoring date.
EXCLUDE (confounded): demerger / spin-off / scheme of arrangement, split, consolidation, bonus, rights, buyback, capital reduction.
Not excluded: ordinary dividends and interest (the vendor's adjusted close already carries them) and meetings.
FLOW labels (named beside the event, never a reason to exclude): NIFTY 500 changes, disclosed block deals, monthly F&O expiry.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KINDS = (("demerger", r"de-?\s?merg|spin-?\s?off|scheme of arr?angement|hive-?\s?off"), ("split", r"split|sub-?\s?division"),
         ("consolidation", r"consolidat"), ("bonus", r"\bbonus"), ("rights", r"\brights?\b"), ("buyback", r"buy-?\s?back"),
         ("capital reduction", r"capital reduction|reduction (of|in) (share )?capital"))


def kind_of(detail):
    """Mechanical kind of an NSE corporate-action subject, None for dividends, interest and meetings.
    'Scheme Of Arrangement - Bonus Ncrps' hands out preference shares, not a business: bonus, not demerger."""
    s = re.sub(r"\|\s*record.*$", "", detail or "", flags=re.I)
    hits = [k for k, rx in KINDS if re.search(rx, s, re.I)]
    return "bonus" if "bonus" in hits and hits[0] == "demerger" else hits[0] if hits else None


def ex_dates(con):
    """{isin: {ex_date: kind}} from both tables."""
    out = {}
    for sql in ("SELECT isin, effective_at, detail FROM mechanical_event",
                "SELECT isin, event_date, description FROM catalyst_calendar WHERE kind LIKE 'ex_date:%'"):
        for isin, d, text in con.execute(sql):
            k = kind_of(text)
            if k:
                have = out.setdefault(isin, {}).get(d[:10])
                out[isin][d[:10]] = k if have in (None, k) else "+".join(sorted(set(have.split("+")) | {k}))
    return out


def in_window(table, isins, before, last):
    """Ex-dates after the close of `before` and up to the close of `last`: [(isin, date, kind)]. Dates are ISO strings."""
    return [(i, d, k) for i in isins for d, k in sorted(table.get(i, {}).items()) if before < d <= last]


def covered_to(con, raw=ROOT / "data/raw/catalysts"):
    """Latest date through which the action list is complete: NSE is asked daily for ex-dates from a few days back onward, so a
    fetch made on day D shows every ex-date up to D. Windows ending later stay pending (fail closed, never scored blind)."""
    d = [p.parent.name for p in Path(raw).glob("*/corporate_actions_*.json")]
    return max(d) if d else "0000-00-00"


def flows(con, isin, before, last):
    """Other mechanical flows in the window, as text labels only."""
    out = []
    newest = con.execute("SELECT max(to_date) FROM index_membership WHERE index_name = 'NIFTY 500'").fetchone()[0]   # still members on the newest list
    for f, t in con.execute("SELECT from_date, to_date FROM index_membership WHERE index_name = 'NIFTY 500' AND isin = ?", (isin,)):
        if before < (f or "") <= last:
            out.append(f"joined NIFTY 500 {f}")
        if t and t != newest and before < t < last:
            out.append(f"left NIFTY 500 after {t}")
    out += [f"block deal {d}" for (d,) in con.execute("SELECT DISTINCT deal_date FROM large_deal WHERE kind = 'block' AND isin = ? AND deal_date > ? AND deal_date <= ?",
                                                     (isin, before, last))]
    return out


RULE = ("If a demerger, spin-off, or other mechanical corporate-action ex-date falls inside the event's scoring window, the event is "
        "labelled confounded and excluded from scoring.")
RULE_TERMS = {"ex_dates": "demerger / spin-off / scheme of arrangement, split, consolidation, bonus, rights, buyback, capital reduction "
                          "(core/mechanical.py kind_of); ordinary dividends, interest and meetings do not confound",
              "window": "after the close the return starts from, up to and including the last close of the window",
              "known_by": "NSE gives no dissemination time for these lists, so an action counts as known on its ex-date; a window ending "
                          "after the newest corporate-action fetch stays pending, never scored blind",
              "flow_labels": "index changes and disclosed block deals in the window are named beside the event, not excluded",
              "v1": "v1 keeps running unchanged as the audit copy; from this declaration on only v2 can support a claim, so the two are one "
                    "hypothesis read once, not two chances"}


def _selftest():
    assert kind_of("Demerger | record 07-Sep-2026") == kind_of("De-Merger") == kind_of("Composite Scheme Of Arrangement") == "demerger"
    assert kind_of("Scheme Of Arrangement - Bonus Ncrps 4:1 | record 25-Aug-2025") == "bonus"
    assert kind_of("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share") == "split"
    assert kind_of("Rights 51:290 @ Premium Rs 73/-") == "rights" and kind_of("Buy Back") == kind_of("Buyback") == "buyback"
    assert kind_of("Annual General Meeting/Dividend Rs 0.50 Per Share") is None and kind_of("Interest Payment") is None
    t = {"A": {"2026-12-22": "demerger"}}
    assert in_window(t, ["A"], "2026-12-21", "2026-12-22") and in_window(t, ["A", "B"], "2026-12-18", "2026-12-28")
    assert not in_window(t, ["A"], "2026-12-22", "2026-12-28")       # entry at the ex-day close: the drop is already in the entry price
    assert not in_window(t, ["A"], "2026-12-15", "2026-12-21")


if __name__ == "__main__":
    import sqlite3
    from collections import Counter
    _selftest()
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    t = ex_dates(con)
    print(Counter(k for v in t.values() for k in v.values()), "| covered to", covered_to(con))
    sym = {i: s for s, i in con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'")}
    print("demergers:", sorted((d, sym.get(i, i)) for i, v in t.items() for d, k in v.items() if "demerger" in k))
