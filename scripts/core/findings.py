"""What a person has said about a finding of the text reader (disclosure_gap): true, false, or nothing yet.

The desk's owner marks findings on the page 'The model's list'. Each mark is saved like everything typed on the site (dashboard/ledger.py: one file a
version, never changed), and reaches this table through scripts/ledger_sync.py. Only the owner's own marks count; what a client types never moves the model.
Before the page existed, the findings on the avoid list were read by hand against the filed documents: LABEL below. The owner's mark wins over those."""
import json

import pandas as pd

# read by hand from the stored quotes, 2026-12-17
LABEL = {
    20: ("verified", "60-plus openings (Q4FY26 call) became 50 (Q2FY27 call); confirmed against the investor presentation of 2026-10-21 (p5), verification_2026-12-15.md; the same October call raised the FY27 revenue growth guidance of 12-14% by 300 bp"),
    18: ("needs_human_confirmation", "no capex figure this call, but management says H1 capex already exceeds a past full year: not an adverse silence"),
    392: ("needs_human_confirmation", "same capex sentence as gap 18 (universe detector)"),
    442: ("false_positive", "the new quote is about government capex, not UltraTech's own"),
    465: ("false_positive", "same government-capex sentence used as the company's capex answer"),
    375: ("needs_human_confirmation", "utilisation 80-85% given in Aug 2026, no figure in Nov 2026 call"),
    480: ("needs_human_confirmation", "margin discussed qualitatively ('similar as last year'), peers quote a number"),
    251: ("false_positive", "growth guidance still given: '15-plus percent'"),
    433: ("needs_human_confirmation", "Rs 12,000 cr capex programme cited in Sep, not in Nov call"),
    455: ("needs_human_confirmation", "margin improvement described without a figure"),
    456: ("false_positive", "the matched sentence is about RBI's GDP forecast, not capex"),
    458: ("needs_human_confirmation", "no net-debt figure; may simply be irrelevant for a cash-rich balance sheet"),
    261: ("needs_human_confirmation", "utilisation 60-65% given Feb 2026, absent Aug 2026"),
    262: ("needs_human_confirmation", "growth-capex fundraise cited Aug, no capex figure in Nov"),
    164: ("needs_human_confirmation", "management states why it gives no cable volume figure (product mix): a reasoned refusal"),
    165: ("needs_human_confirmation", "Rs 1,500 cr FY27 capex plan (Jun) became 'a fair amount of capex' (Jul)"),
    166: ("needs_human_confirmation", "conductor utilisation 90-95% (Jun), absent Jul"),
    167: ("needs_human_confirmation", "volume growth 21% (Feb), absent Jul"),
    # read 2026-12-19
    1209: ("false_positive", "both sentences are about capital efficiency, not capacity utilisation"),
    891: ("needs_human_confirmation", "27.2% became 'in line with the mid-20s': less exact, not silent"),
    892: ("needs_human_confirmation", "38% growth (Aug) became 'remained strong' (Nov), no figure in the matched sentence")}
Q2M = {"Q4FY26": ("2026-04", "2026-05"), "Q1FY27": ("2026-07", "2026-08"), "Q2FY27": ("2026-10", "2026-11")}


def call_url(con, isin, period):
    months = Q2M.get(period, (period,))
    r = con.execute(f"SELECT call_date, transcript_url FROM call_alignment WHERE isin = ? AND call_month IN ({','.join('?' * len(months))}) ORDER BY call_month DESC LIMIT 1",
                    (isin, *months)).fetchone()
    return {"call_date": r[0], "url": r[1]} if r else None


def recent_periods(asof):
    """Labels of calls held in the month of `asof` or the five before it: call months, and fiscal quarters reported in them."""
    end = pd.Period(asof[:7], "M")
    out = {str(end - k) for k in range(6)}
    for k in range(9):                                   # a quarter's calls come one or two months after it ends
        q = end - k
        if q.month % 3 == 0 and {str(q + 1), str(q + 2)} & out and q < end:
            out.add(f"Q{(q.month // 3 - 2) % 4 + 1}FY{(q.year + (q.month > 3)) % 100:02d}")
    return out


def marks(con):
    """{gap_id: ("true" | "false", ISO date)}: the newest saved version of every administrator, the later one winning where two marked the same finding."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'app_event'").fetchone():
        return {}
    new = {}
    for who, p in con.execute("SELECT owner, payload_json FROM app_event WHERE doc = 'checks' AND owner = actor AND role = 'admin' AND action != 'aside' ORDER BY at_utc"):
        new.pop(who, None)
        new[who] = json.loads(p) if p else {}
    return {int(k): (v["v"], str(v.get("on") or "")[:10]) for p in new.values() for k, v in p.items() if str(k).isdigit() and isinstance(v, dict) and v.get("v") in ("true", "false")}


def said(con):
    """{gap_id: (verdict, date, who)}: the owner's marks over the readings made by hand in December 2026."""
    old = {k: ({"verified": "true", "false_positive": "false"}[v[0]], "2026-12-17", "read by hand against the filings") for k, v in LABEL.items() if v[0] in ("verified", "false_positive")}
    return old | {k: (*v, "marked by you") for k, v in marks(con).items()}


def listing(con, isins, asof):
    """The findings of the last six months on these shares, with both quotes and transcripts: isin -> [{id, kind, metric, before, now}]."""
    out, per = {}, recent_periods(asof)
    if not isins:
        return out
    for gid, i, det, pp, pc, qp, qc, ext in con.execute(f"""SELECT gap_id, isin, detector_id, period_prev, period_curr, quote_prev, quote_curr, external_evidence FROM disclosure_gap
                                                            WHERE detector_id != 'gap.measure_switch' AND isin IN ({','.join('?' * len(isins))}) ORDER BY period_curr DESC, gap_id""", list(isins)):
        if pc in per:
            peer = qp.startswith("[")
            out.setdefault(i, []).append({"id": gid, "kind": {"gap.moving_target": "target", "gap.peer_asymmetry_universe": "peers"}.get(det, "missing"),
                                          "metric": (ext or "").split(";")[0].replace("metric: ", "").replace("_", " ") or None,
                                          "before": {"period": pp, "quote": qp, "call": None if peer else call_url(con, i, pp)}, "now": {"period": pc, "quote": qc, "call": call_url(con, i, pc)}})
    return out


def _selftest():
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE app_event (doc, owner, actor, role, action, at_utc, payload_json)")
    row = lambda who, at, p: con.execute("INSERT INTO app_event VALUES ('checks', ?, ?, ?, 'save', ?, ?)", (who, who, "admin" if who == "Desk owner" else "contributor", at, json.dumps(p)))
    row("Desk owner", "1", {"7": {"v": "true", "on": "2026-12-27"}})
    row("Desk owner", "2", {"7": {"v": "false", "on": "2026-12-28"}, "8": {"v": "maybe"}, "x": {"v": "true"}})
    row("A client", "3", {"7": {"v": "true", "on": "2026-12-29"}})
    assert marks(con) == {7: ("false", "2026-12-28")}, marks(con)
    assert said(con)[20][0] == "true" and said(con)[7] == ("false", "2026-12-28", "marked by you")
    assert "2026-10" in recent_periods("2026-12-27") and "2026-04" not in recent_periods("2026-12-27")
    print("findings selftest ok")


if __name__ == "__main__":
    _selftest()
