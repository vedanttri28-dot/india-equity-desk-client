"""Future NSE sessions. Closed weekdays come from config/nse_holidays.json (NSE's list, one calendar year at a time)."""
import json
from datetime import date, timedelta
from pathlib import Path

try:
    _H = json.loads((Path(__file__).resolve().parents[2] / "config/nse_holidays.json").read_text(encoding="utf-8"))
    CLOSED, YEARS = set(_H["closed"]), set(_H["years"])
except (OSError, KeyError, ValueError):
    CLOSED, YEARS = set(), set()


def add_sessions(iso, k):
    """The k-th session after iso. shortcut: a holiday missing from the file counts as a session; add NSE's 2027 list when it is published."""
    d = date.fromisoformat(iso)
    while k:
        d += timedelta(days=1)
        k -= d.weekday() < 5 and d.isoformat() not in CLOSED
    return d


def shift_risk(iso):
    """Caveat for a date in a year whose NSE holiday list is not on file. None when the list is there."""
    y = int(iso[:4])
    return None if y in YEARS else f"session shift risk: {y} holiday calendar not yet published"


def closed_on(iso):
    """Why the exchange is shut that day, as far as is known. Never guesses a holiday."""
    d = date.fromisoformat(iso[:10])
    return f"a {d:%A}" if d.weekday() > 4 else "an exchange holiday" if iso[:10] in CLOSED else None


def date_note(iso):
    """Everything a reader should know about a future date, or None."""
    c = closed_on(iso)
    return "; ".join(x for x in (c and f"{c}, so prices react at the next session", shift_risk(iso)) if x) or None


def _selftest():
    assert closed_on("2027-01-16") == "a Saturday" and closed_on("2026-12-25") == "an exchange holiday" and closed_on("2026-12-24") is None
    assert shift_risk("2026-12-30") is None and (2099 in YEARS or "2099" in shift_risk("2099-01-04"))
    assert date_note("2026-12-24") is None and date_note("2099-01-03").startswith("a Saturday")
