"""One switch for the paid version: config/build.json.

  "paid": false            the site as it is today
  "paid": true             the parts named in "hide_when_paid" are left out of every answer the server gives, chatbot included

screener      the Screener tab, the ten-year tables in Statements and the Business tab: they print Screener's figures as they are.
grey_market   the grey market premium on New listings, in the chatbot and in the points for and against.

Hiding is not the same as not using. Ratings, proofs, the accounts check, the sales sliders and the model's screen still calculate
from Screener's accounts. DATA_SOURCES.md lists them; they need a licensed source before the site is sold.
"""
import json
import os
from pathlib import Path

CFG = Path(__file__).resolve().parent.parent / "config/build.json"
PARTS = {"screener", "grey_market"}
OFF = {"f_screener": "screener", "numbers": "screener"}                        # whole answers that are left out
SAY = "This part needs a licensed source, so it is switched off in this version."


def hidden():
    try:
        c = json.loads(CFG.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return frozenset()
    if not (c.get("paid") or os.environ.get("DESK_PAID") == "1"):              # the environment value is for tests only
        return frozenset()
    h = frozenset(c.get("hide_when_paid") or ())
    assert h <= PARTS, f"config/build.json: unknown part {sorted(h - PARTS)}"
    return h


def hides(part):
    return part in hidden()


def off(name):
    """The answer to give instead of a part that is switched off, else None."""
    return {"found": False, "hidden": True, "error": SAY, "why": SAY} if OFF.get(name) in hidden() else None


def _selftest():
    c = json.loads(CFG.read_text(encoding="utf-8"))
    assert set(c["hide_when_paid"]) == PARTS and isinstance(c["paid"], bool)
    was = os.environ.pop("DESK_PAID", None)
    try:
        if not c["paid"]:
            assert not hidden() and off("f_screener") is None
        os.environ["DESK_PAID"] = "1"
        assert hides("screener") and hides("grey_market") and off("f_screener")["hidden"] and off("fund") is None
    finally:
        os.environ.pop("DESK_PAID", None)
        if was is not None:
            os.environ["DESK_PAID"] = was
    print("edition selftest ok")


if __name__ == "__main__":
    _selftest()
