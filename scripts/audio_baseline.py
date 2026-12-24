"""Real-speaker baseline (earnings calls only; investor days and business updates excluded): each real call's prosody metric as a percentile of all real calls (management speech only).
Replaces the uncalibrated stress_0_100 for reading purposes. Caveats kept in the UI: recordings differ in codec and
bandwidth (8 kHz phone audio inflates jitter/shimmer), and whole-call scope mixes CEO, CFO and moderator. The 'prepared:' pool is management only (opening remarks, scripted); Q&A answers are not separated from analysts.
A percentile needs pool_n >= 5 to be shown. Usage: python scripts/audio_baseline.py"""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
METRICS = ("wpm", "pauses_per_min", "hesitation_per_100w", "f0_sd_hz", "jitter_local_pct", "shimmer_local_pct", "hnr_db", "max_pause_s")


def build(con):
    # two pools: 'call' (whole recording) and 'prepared' (management's opening remarks only, from the moderator seams);
    # prepared rows are stored as metric 'prepared:<name>'
    df = pd.read_sql("""SELECT m.call_id, CASE m.scope WHEN 'call' THEN m.metric ELSE m.scope || ':' || m.metric END AS metric, m.value, m.scope
                        FROM audio_prosody_metric m JOIN concall c USING (call_id)
                        WHERE m.scope IN ('call', 'prepared') AND c.call_id NOT LIKE 'TEST%' AND c.source LIKE 'company IR recording%' AND c.source NOT LIKE '%[other]%' AND c.source NOT LIKE '%[unknown]%'""", con)
    df = df[df.metric.str.split(":").str[-1].isin(METRICS)]
    now = datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat(timespec="seconds")
    rows = []
    for m, g in df.groupby("metric"):
        pct = g.value.rank(pct=True) * 100
        rows += [(r.call_id, m, r.value, len(g), float(g.value.median()), float(p) if len(g) >= 5 else None, now) for r, p in zip(g.itertuples(), pct)]
    con.execute("DELETE FROM audio_baseline")
    con.executemany("INSERT INTO audio_baseline VALUES (?,?,?,?,?,?,?)", rows)
    con.commit()
    return df.call_id.nunique()


if __name__ == "__main__":
    con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
    print("real calls in baseline pool:", build(con))
