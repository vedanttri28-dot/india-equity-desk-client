"""Build data/research.db from schema.sql, registries and raw smoke-test pulls.
Deterministic: deletes and rebuilds the DB each run. Run: python scripts/init_db.py
"""
import csv, json, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "research.db"
CHECKED = "2026-12-15T13:20:00+05:30"
LAYERS_CHECKED = "2026-12-19T22:00:00+05:30"

LAYERS = [
    ("A", "Macro & policy", "partial", "Inflation, factory output and 2026 RBI decisions load. Older RBI decisions are not reachable, and there is no source of economists' forecasts."),
    ("B", "Market & sector", "partial", "Daily index, price and FII/DII data load. No intraday prices or fills without a broker API; the Tapetide token has expired."),
    ("C", "Company fundamentals", "partial", "Quarterly results as filed since FY2023, still loading nightly. No as-filed balance sheets. Filings from before the index we have need a source you approve."),
    ("D", "Transcripts & MD&A", "ok", "Call transcripts and annual reports load and are searchable."),
    ("E", "Commodities & FX", "partial", "Currency rates and commodity futures load. Spot Brent needs a FRED key, and the CommodityPriceAPI key is not valid."),
    ("F", "Geopolitical", "ok", "The daily geopolitical risk index loads. GDELT, a second source, limits requests."),
    ("G", "Audio / voice", "ok", "Recordings are read on this computer. Telling speakers apart needs a HuggingFace token."),
    ("H", "Live news", "partial", "NSE, RBI, SEBI, ET and Mint feeds run. Accuracy of the news links is not measured, and Abbott India and MCX have no filings feed."),
]
SIGN = {1: "positive", -1: "negative", 0: "mixed"}
ISIN = {"INDHOTEL": "INE053A01029", "ITCHOTELS": "INE379A01028", "LEMONTREE": "INE970X01018",
        "EIHOTEL": "INE230A01023", "THELEELA": "INE0AQ201015", "CHALET": "INE427F01016"}


# Live tables written by the worker / declared once and NOT reproducible from raw files: carried over from the old DB on every
# rebuild (INSERT OR IGNORE by primary key; tables without a PK only when the rebuilt table is empty). Everything else is rebuilt
# from raw. A full copy of the old DB is kept in data/backups/ first (never deleted by this script).
PRESERVE = ("forward_prediction", "forward_decision", "forward_watch", "test_registry", "hypothesis_trial", "large_deal",
            "market_snapshot", "briefing", "news_item", "news_link", "worker_status", "worker_beat", "analysis_run",
            "text_flag", "gap_identity", "surprise_decision", "data_correction",
            # append-only records no script can recreate (2026-12-18: a rebuild would have dropped them)
            "thesis", "thesis_check", "paper_long", "shadow_avoid", "selective_long_screen", "policy_state", "surprise_event",
            "module_admission", "agent_review", "operator_label",
            "exploratory_screen", "exploratory_log", "exploratory_outcome", "job_first_seen", "periodic_review", "graduation_state",
            "broker_view", "broker_check", "fund_hedge", "fund_hedge_score", "fund_hedge_q", "fund_hedge_q_score",      # what brokers published on the day we looked; the records of tests 59 and 60
            "portfolio", "portfolio_holding", "portfolio_snapshot", "app_event", "app_event_conflict", "app_sync_log",
            "learner_week", "learner_call", "council_week", "council_vote", "trade_idea", "index_weight_official", "list_change")   # gap_identity: stable cross-sector gap ids (gap_ids.py). price_daily_former is NOT carried: init_db reloads Yahoo + bhavcopy rows from raw (vintage is in the PK)


def backup(db_path):
    """sqlite online backup of the current DB -> data/backups/research_pre_rebuild_<ts>.db; returns the path or None."""
    if not db_path.exists():
        return None
    from datetime import datetime
    out = ROOT / "data" / "backups" / f"research_pre_rebuild_{datetime.now():%Y%m%d_%H%M%S}.db"
    out.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(out)
    src.backup(dst); dst.close(); src.close()
    return out


def carry_over(con, old_path):
    """Copy PRESERVE tables' rows from the backup into the rebuilt DB; returns {table: rows added}."""
    con.execute("ATTACH DATABASE ? AS old", (str(old_path),))   # read only by use: SELECTs from old.* only
    added = {}
    for t in PRESERVE:
        if not con.execute("SELECT 1 FROM old.sqlite_master WHERE type = 'table' AND name = ?", (t,)).fetchone():
            continue
        if not con.execute("SELECT 1 FROM main.sqlite_master WHERE type = 'table' AND name = ?", (t,)).fetchone():
            sql = con.execute("SELECT sql FROM old.sqlite_master WHERE type = 'table' AND name = ?", (t,)).fetchone()[0]
            con.execute(sql)                                # table created by a later script, not schema.sql
        cols_new = [r[1] for r in con.execute(f"PRAGMA main.table_info({t})")]
        cols_old = [r[1] for r in con.execute(f"PRAGMA old.table_info({t})")]
        cols = [c for c in cols_new if c in cols_old]
        has_pk = any(r[5] for r in con.execute(f"PRAGMA main.table_info({t})"))
        before = con.execute(f"SELECT count(*) FROM main.{t}").fetchone()[0]
        if not has_pk and before:
            added[t] = 0; continue
        cl = ", ".join(f'"{c}"' for c in cols)
        con.execute(f"INSERT OR IGNORE INTO main.{t} ({cl}) SELECT {cl} FROM old.{t}")
        added[t] = con.execute(f"SELECT count(*) FROM main.{t}").fetchone()[0] - before
        have = {r[0] for r in con.execute("SELECT name FROM main.sqlite_master WHERE type = 'trigger'")}
        for name, sql in con.execute("SELECT name, sql FROM old.sqlite_master WHERE type = 'trigger' AND tbl_name = ?", (t,)).fetchall():
            if name not in have:                            # a record that may not be edited stays that way after a rebuild
                con.execute(sql)
    con.commit()
    con.execute("DETACH DATABASE old")
    return added


def load_exposure_record(con, f):
    """One quote-verified AR exposure file -> exposure_estimate rows (replaces that symbol's rows from the same file)."""
    from extract_ar import load_record
    rec, rows = load_record(f)
    isin = ISIN.get(rec["symbol"]) or con.execute("SELECT isin FROM entity_alias WHERE alias_type = 'nse_symbol' AND alias = ?", (rec["symbol"],)).fetchone()[0]
    con.execute("DELETE FROM exposure_estimate WHERE isin_or_sector = ? AND basis = 'bottom_up' AND source_type = 'filing' AND source_url = ?",
                (isin, rec["source_url"]))
    # automatic statement-line records: the quote is proven to be on the page, but only a human page read proves it is the right line
    ver = "unverified" if "extract_ar_lines" in rec.get("extracted_by", "") and not rec.get("hand_checked") else "verified"
    con.executemany(f"""INSERT INTO exposure_estimate (exposure_id, term, isin_or_sector, entity_type, basis, source_type,
        source_url, announced_at, estimate, n_obs, window_start, window_end, frequency, data_quality, n_hypotheses_tested, label, computed_at, verification)
        VALUES (?,?,?,'company','bottom_up','filing',?,?,?,1,?,?,'annual',?,0,'exploratory',?,'{ver}')""",
        [(eid, it["scope"] + (f"; shock {it['shock']}" if it.get("shock") else ""), isin, rec["source_url"], rec["announced_at"], est, rec["period_start"], rec["period_end"],
          f"{rec['fy']} AR; {it['note']}; quotes: " + " | ".join(f"p{pg}: {q}" for pg, q in it["quotes"]), CHECKED)
         for eid, est, it in rows])
    con.executemany("UPDATE exposure_registry SET has_bottom_up_estimate = 1 WHERE exposure_id = ?", [(r[0],) for r in rows])
    return len(rows)


def build(db_path=DB, preserve_from=None):
    """preserve_from: an existing DB to carry PRESERVE tables from (default: a backup of db_path taken before it is deleted)."""
    old = preserve_from or backup(db_path)
    if db_path.exists() and old is None:
        raise SystemExit("refusing to delete the DB without a backup")
    db_path.unlink(missing_ok=True)
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")   # live_news.py writes while the dashboard reads
    con.executescript((ROOT / "scripts" / "schema.sql").read_text(encoding="utf-8"))
    con.executemany("INSERT INTO layer_status VALUES (?,?,?,?,?)", [(*l, LAYERS_CHECKED) for l in LAYERS])

    # entities + aliases (rename recorded per RULES §2; date pending a filing check)
    con.executemany("INSERT INTO entity VALUES (?,?,?)", [(i, s, "hotels") for s, i in ISIN.items()])
    con.executemany("INSERT INTO entity_alias (isin, alias_type, alias, reason) VALUES (?,?,?,?)",
                    [(i, "nse_symbol", s, None) for s, i in ISIN.items()] +
                    [(ISIN["THELEELA"], "name", "Schloss Bangalore Limited", "renamed to Leela Palaces Hotels & Resorts; valid_to pending filing check")])

    # NSE 500 snapshot (scripts/fetch_universe.py): today's list, NOT membership history -> never used for past-dated tests
    U = RAW / "universe"
    n500 = [{k.strip(): v.strip() for k, v in r.items()} for r in csv.DictReader((U / "ind_nifty500list_2026-12-15.csv").open(encoding="utf-8"))]
    UNIV = dict(ISIN) | {r["Symbol"]: r["ISIN Code"] for r in n500}
    con.executemany("INSERT INTO entity VALUES (?,?,?)", [(r["ISIN Code"], r["Company Name"], r["Industry"]) for r in n500 if r["ISIN Code"] not in ISIN.values()])
    con.executemany("INSERT INTO entity_alias (isin, alias_type, alias, reason, source_url) VALUES (?,?,?,?,?)",
                    [(r["ISIN Code"], "nse_symbol", r["Symbol"], "NIFTY 500 list 2026-12-15", "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv")
                     for r in n500 if r["ISIN Code"] not in ISIN.values()])

    m = json.loads((ROOT / "scripts" / "exposure_map.json").read_text(encoding="utf-8"))
    con.executemany("INSERT OR REPLACE INTO sector_link VALUES (?,?,?,?,?,?,?)",
                    [(l["from"], l["to"], l["sign"], l["speed"], l["channel"], l["disclosure"], "unverified") for l in m.get("sector_links", {}).get("links", [])])
    # every seed row is a HYPOTHESIS until a disclosure is named (SPEC §3): disclosure NULL, confidence low
    con.executemany("""INSERT INTO transmission_rule (driver, sector, channel, direction, magnitude, lag_trading_days,
                       pnl_lag_q, disclosure, confidence, verification, evidence, path, speed) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [(l["driver"], l["sector"], l["channel"], SIGN[l["sign"]], l["mag"], None, l["lag_q"], l.get("disclosure"),
          "low", l["status"], "seed rule from sector economics; untested", l["path"], l["speed"]) for l in m["links"]])

    reg = json.loads((ROOT / "models" / "exposure_registry.json").read_text(encoding="utf-8"))
    con.executemany("INSERT INTO exposure_registry (exposure_id, kind, name, mechanism, disclosure) VALUES (?,?,?,?,?)",
        [(e["id"], e["kind"], e["name"], e["mechanism"], e["disclosure"]) for e in reg["entries"]])


    dag = json.loads((ROOT / "models" / "model_dag.json").read_text(encoding="utf-8"))
    con.executemany("INSERT INTO dag_node VALUES (?,?,?,?,?)",
                    [(n["id"], n["layer"], n["desc"], json.dumps(n["models"]), n["status"]) for n in dag["nodes"]])
    con.executemany("INSERT INTO dag_edge VALUES (?,?)", dag["edges"])
    # assumptions with no approved value are NOT inserted: they need a human approval (assumption table requires approved_by)
    con.executemany("INSERT INTO assumption VALUES (?,?,?,?,?,?,?,?,?)",
        [(a["id"], a["value"], a["unit"], a["anchor"], None, "2026-12-15", "user-spec", CHECKED, a["feeds"])
         for a in dag["assumptions"] if a["value"] is not None])

    s1 = json.loads((RAW / "smoke_test_2026-12-15.json").read_text(encoding="utf-8"))
    s2 = json.loads((RAW / "smoke_layers_2026-12-15.json").read_text(encoding="utf-8"))
    f = s2["fetched_at_ist"]
    rows = []  # (series, period, value, unit, layer, source_type, source, url, as_of, announced_at, verification)
    cpi = s1["cpi_all_india_combined_base2024"]
    from mospi_releases import lookup as _rel          # actual CPI release dates (MoSPI ARC FY2026-27); else NULL
    _r = _rel()
    rows += [("CPI_ALLINDIA_COMBINED_YOY", r["month"], r["yoy_pct"], "pct", "A", "regulator", cpi["source"],
              "https://mcp.mospi.gov.in/", r["month"], _r.get(("CPI", r["month"])), "verified") for r in cpi["series"]]
    mpc = json.loads((ROOT / "data/raw/rbi_mpc/mpc_decisions_2026-12-15.json").read_text(encoding="utf-8"))["rows"]
    rows += [("REPO", m["decision_date"], m["repo_after"], "pct", "A", "regulator", "RBI MPC resolution", m["url"], m["decision_date"],
              m["decision_date"], "verified") for m in mpc]          # announced the decision day (time of day not captured)
    x = s2["fii_dii_cash_net_cr"]
    rows += [(sid, d, v, "INR cr", "B", "vendor_reported", x["source"], None, d, None, "verified")
             for d, fii, dii in x["rows"] for sid, v in (("FII_NET_CASH", fii), ("DII_NET_CASH", dii))]
    g = s2["gpr_daily"]
    rows += [("GPR_DAILY", d, v, "index", "F", "vendor_reported", g["source"], "https://www.matteoiacoviello.com/gpr.htm", d, None, "verified") for d, v in g["rows"]]
    rows.append(("USDINR", s2["usdinr"]["period"], s2["usdinr"]["value"], "INR per USD", "E", "regulator",
                 s2["usdinr"]["source"], "https://www.ecb.europa.eu", s2["usdinr"]["period"], s2["usdinr"]["period"], "verified"))
    rows.append(("WTI_PROXY", s2["wti"]["period"], s2["wti"]["value"], "USD/bbl", "E", "vendor_reported",
                 s2["wti"]["source"], None, s2["wti"]["period"], s2["wti"]["period"], "unverified"))
    # announced_at left NULL where the release timestamp was not captured: as_of() then excludes the row (no hindsight)
    con.executemany("""INSERT INTO macro_series (series_id, period, value, unit, layer, source_type, source, source_url,
                       as_of, announced_at, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [(*r[:9], r[9], f, r[10]) for r in rows])
    from load_macro import load_db as load_macro   # MoSPI IIP, RBI (RBIH mirror) T-bills/call/M3/WPI/credit/reserves, ECB FX
    n_macro = load_macro(con, f)

    n = s2["nse_announcements"]
    con.executemany("""INSERT INTO news_item (news_id, announced_at, source_type, source, source_url, headline, isin,
                       event_type, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        [(f"nse:{i}", t, "exchange", "NSE announcements", u, h, ISIN.get(sym), typ, f, n["verification"])
         for i, t, sym, typ, h, u in n["rows"]])

    c = s2["concall"]
    con.execute("""INSERT INTO concall (call_id, isin, call_date, transcript_path, transcript_url, announced_at,
                   source_type, source, verification) VALUES (?,?,?,?,?,?,?,?,?)""",
                (c["call_id"], ISIN[c["symbol"]], c["call_date"], c["transcript_path"], c["transcript_url"],
                 c["published_at_ist"], "exchange", c["source"], c["verification"]))

    # corporate actions (NSE) -> mechanical_event; announcement time not provided by NSE feed -> announced_at NULL
    import re
    from datetime import datetime as _dt
    ca = json.loads((RAW / "nse_corporate_actions_2026-12-15.json").read_text(encoding="utf-8"))
    def kind(subj):
        s = subj.lower()
        return next((k for k, w in (("demerger", "demerger"), ("rights", "rights"), ("bonus", "bonus"), ("split", "split"), ("dividend", "dividend")) if w in s), "agm")
    con.executemany("""INSERT INTO mechanical_event (isin, kind, announced_at, effective_at, detail, source_type, source_url)
                       VALUES (?,?,?,?,?,?,?)""",
        [(isin, kind(subj), None, _dt.strptime(ex, "%d-%b-%Y").date().isoformat(),
          subj.strip() + ("" if rec == "-" else f" | record {rec}"), "exchange",
          "https://www.nseindia.com/companies-listing/corporate-filings-actions")
         for sym, isin, ex, rec, subj in ca["rows"]])

    ca_all = json.loads((U / "nse_corporate_actions_all_2026-12-15.json").read_text(encoding="utf-8"))
    others = set(UNIV.values()) - set(ISIN.values())
    con.executemany("""INSERT INTO mechanical_event (isin, kind, announced_at, effective_at, detail, source_type, source_url)
                       VALUES (?,?,?,?,?,?,?)""",
        [(isin, kind(subj), None, _dt.strptime(ex, "%d-%b-%Y").date().isoformat(), subj.strip() + ("" if rec in ("-", None) else f" | record {rec}"),
          "exchange", "https://www.nseindia.com/api/corporates-corporateActions")
         for sym, isin, ex, rec, subj, series in ((r[0], UNIV.get(r[0]), *r[2:]) for r in ca_all["rows"])
         if isin in others and ex not in ("-", None, "")])
    # ISINs change on face-value splits: match actions by symbol, keep each superseded ISIN as an alias (RULES §2)
    con.executemany("INSERT OR IGNORE INTO entity_alias (isin, alias_type, alias, reason, source_url) VALUES (?,?,?,?,?)",
                    sorted({(UNIV[r[0]], "old_isin", r[1], "ISIN on an NSE corporate action before a face-value change",
                             "https://www.nseindia.com/api/corporates-corporateActions")
                            for r in ca_all["rows"] if r[0] in UNIV and UNIV[r[0]] in others and r[1] and r[1] != UNIV[r[0]]}))

    # tiering (SPEC §2): F&O lot list + ASM report + 6-month delivery value; one row per (isin, snapshot date), never back-filled
    import fetch_tier_inputs as FT
    with (U / "fo_mktlots_2026-12-15.csv").open(encoding="utf-8") as f:
        fo_list = {r[1].strip(): r[2].strip() for r in list(csv.reader(f))[1:] if len(r) > 2 and r[1].strip()}
    assert fo_list.get("INDHOTEL") and not any(fo_list.get(h) for h in ISIN if h != "INDHOTEL")   # agrees with the earlier MCP snapshot
    con.execute("DELETE FROM universe_tier")
    snaps = FT.snapshots()
    assert "2026-12-15" in snaps, snaps
    for d in snaps:
        FT.store(con, d, UNIV)
    print("tier snapshots:", snaps)

    # bottom-up exposures from annual reports: quote-verified against the cached page text (SPEC §5)
    for f in sorted((ROOT / "data" / "processed" / "exposures").glob("*.json")):
        load_exposure_record(con, f)

    # quarterly results (NSE XBRL, earliest consolidated original per quarter) -> company_financials, and the
    # BU.seasonality_h2_share estimate: FY2026 H2 (Oct-Mar) share of hotel revenue, dated to the Q4 filing (RULES §6)
    qr = json.loads((ROOT / "data/processed/quarterly_results_2026-12-15.json").read_text(encoding="utf-8"))
    for r in qr["rows"]:
        at = r["filed_at_ist"] + "+05:30"
        for item, v, ver in (("revenue", r["revenue"], "verified"), ("other_income", r["other_income"], "verified"),
                             ("revenue_hotels", r["hotel_revenue"], "verified"), ("ebitda", r["ebitda"], "inferred")):
            if v is not None:
                con.execute("""INSERT INTO company_financials (isin, period_end, period_type, basis, line_item, value, unit, source_type,
                               source, source_url, announced_at, fetched_at, verification) VALUES (?,?,'Q','consolidated',?,?,'INR cr','filing',?,?,?,?,?)""",
                            (ISIN[r["symbol"]], r["quarter_end"], item, v,
                             "NSE XBRL" + ("; hotel " + r["hotel_revenue_basis"] if item == "revenue_hotels" else "")
                             + ("; = PBT pre-exceptional + finance cost + D&A - other income" if item == "ebitda" else ""),
                             r["xbrl"], at, qr["fetched_at"], ver))
    # NSE 500 as-filed quarterlies (fetch_quarterly.py --universe, nightly chunks); same rule as the hotels
    sys.path.insert(0, str(ROOT / "scripts")); import fetch_quarterly
    fetch_quarterly.load_universe(con)
    import fetch_index_changes                       # NIFTY 500 membership history (point in time, reconstructed: 'inferred')
    fetch_index_changes.load(con)
    import fetch_gsec                                # India's government bond yields from RBI's own pages, and the daily line between them
    fetch_gsec.load(con)
    import fetch_former_members                      # past members outside today's universe -> former_member + price_daily_former
    fetch_former_members.load(con)
    def h2(sym, fy):
        q = {x["quarter_end"]: x for x in qr["rows"] if x["symbol"] == sym}
        ks = [f"{fy-1}-06-30", f"{fy-1}-09-30", f"{fy-1}-12-31", f"{fy}-03-31"]
        if not all(k in q and q[k]["hotel_revenue"] for k in ks):
            return None, None
        v = [q[k]["hotel_revenue"] for k in ks]
        return (v[2] + v[3]) / sum(v), q[ks[3]]
    for sym, isin in ISIN.items():
        share, q4 = h2(sym, 2026)
        if share is None:
            continue
        hist = "; ".join(f"FY{fy} {h:.3f}" for fy in (2024, 2025) for h, _ in [h2(sym, fy)] if h is not None)
        con.execute("""INSERT INTO exposure_estimate (exposure_id, term, isin_or_sector, entity_type, basis, source_type, source_url, announced_at,
                       estimate, n_obs, window_start, window_end, frequency, data_quality, n_hypotheses_tested, label, computed_at, verification)
                       VALUES ('BU.seasonality_h2_share', 'hotel revenue, Q3+Q4 / FY', ?, 'company', 'bottom_up', 'filing', ?, ?, ?, 4,
                               '2025-04-01', '2026-03-31', 'quarterly', ?, 0, 'exploratory', ?, 'verified')""",
                    (isin, q4["xbrl"], q4["filed_at_ist"] + "+05:30", share,
                     f"FY2026 quarterly XBRL, hotel basis {q4['hotel_revenue_basis']}; earlier years {hist or 'n/a (listed 2025)'}", CHECKED))
    con.execute("UPDATE exposure_registry SET has_bottom_up_estimate = 1 WHERE exposure_id = 'BU.seasonality_h2_share'")

    con.commit()
    fp = RAW / "prices" / "_fetched_at.txt"
    if fp.exists():  # prices reload from raw CSVs, never re-downloaded here
        sys.path.insert(0, str(ROOT / "scripts"))
        from fetch_prices import load_db
        load_db(con, fp.read_text(encoding="utf-8").strip())
    from fetch_universe import load_db as load_universe
    load_universe(con, "2026-12-15")
    from refresh_daily import load_increments            # daily worker batches, appended after the base snapshot
    print("daily price increments:", load_increments(con))
    from fetch_audio import load_audio                    # real calls (manifest) + TEST synthetic clips, after aliases exist
    print("audio calls:", load_audio(con, CHECKED))
    from fetch_announcements import load_db as load_ann   # NSE 500 exchange announcements 2019+ (IST dissemination time)
    print("announcements:", load_ann(con, UNIV, "2026-12-15"))
    ix = ROOT / "data/processed/nse_index_daily.csv"
    if ix.exists():   # every NSE index since 2019 with PE/PB/DY (scripts/fetch_index_history.py)
        f_ix = lambda v: float(v) if v not in ("", None) else None
        with ix.open(encoding="utf-8") as fh:
            con.executemany("INSERT OR REPLACE INTO index_daily VALUES (?,?,?,?,?,?,?,?,?)",
                            [(r["date"], r["index"], f_ix(r["close"]), f_ix(r["pe"]), f_ix(r["pb"]), f_ix(r["div_yield"]),
                              f_ix(r["turnover_cr"]), r["source_file"], "2026-12-15") for r in csv.DictReader(fh)])
        from refresh_daily import fill_index_gaps
        print("index closes filled from NSE:", fill_index_gaps(con))
    for _sf in sorted((ROOT / "data/processed").glob("screener_20*.json")):   # restated snapshots, oldest first + classification + doc links
        from load_screener import load_db as load_screener
        rep = load_screener(con, _sf.stem[-10:], UNIV)
        print("screener:", {k: (v if not isinstance(v, list) else len(v)) for k, v in rep.items()},
              "unmatched sector names:", rep["unmatched_names"])
    import price_audit
    print("new ISINs:", price_audit.link_new_isins(con))
    import fund_managers                                  # fund-house holdings, every snapshot oldest first (first-seen time kept by INSERT OR IGNORE)
    for _snap in sorted(p for p in fund_managers.RAW.glob("20??-??-??*") if (p / "manifest.json").exists()):
        print("fund managers:", fund_managers.load(con, _snap))
    import fund_positions                                 # share counts, fund sizes and AMFI NAVs from the files on disk (no network here)
    print("fund positions:", fund_positions.load(con), fund_positions.nav(con, fetch=False))
    import fund_benchmarks, fund_mandates, holder_trades   # each scheme's benchmark with its weights, what it may own, large holders' trades: all from files on disk
    print("benchmarks:", fund_benchmarks.load(con)); fund_mandates.load(con); print("holder trades:", holder_trades.load(con))
    con.commit()   # selftest rejects() rolls back: everything loaded above must be committed first
    from core import estimates_basis                   # which names may ever get a consensus surprise (fail closed)
    print("estimate basis:", estimates_basis.load(con))
    import fetch_pledge                              # promoter pledge snapshots from data/raw/pledge (first-seen PIT)
    print("pledge snapshot rows:", fetch_pledge.load(con))
    import label_backlog                               # counts only; the sheets are never written
    label_backlog.store(con)
    import refresh_daily                               # NSE FII/DII responses saved by the 18:45 job
    print("fii/dii rows from raw:", refresh_daily.load_fii_dii_raw(con)); con.commit()
    import fetch_bhavcopy_former                       # exchange closes for delisted past members (raw zips on disk)
    fetch_bhavcopy_former.load(con); con.commit()
    if old:
        print("carried over from", old, carry_over(con, old))
    return con


def _selftest(con):
    q = lambda s: con.execute(s).fetchone()[0]
    assert q("SELECT COUNT(*) FROM layer_status") == 8
    assert q("SELECT COUNT(*) FROM exposure_registry WHERE admitted = 1") == 0          # nothing admitted without bottom-up
    named = sorted((l["driver"], l["sector"]) for l in json.loads((ROOT / "scripts" / "exposure_map.json").read_text(encoding="utf-8"))["links"] if l.get("disclosure"))
    assert con.execute("SELECT driver, sector FROM transmission_rule WHERE is_hypothesis = 0 ORDER BY 1, 2").fetchall() == named      # rule_disclosures.py decides which
    assert q("SELECT COUNT(*) FROM exposure_estimate WHERE basis = 'bottom_up'") >= 30   # 6 ARs, quote-verified
    assert q("SELECT COUNT(*) FROM exposure_estimate WHERE exposure_id = 'BU.seasonality_h2_share'") == 6
    assert q("SELECT COUNT(*) FROM company_financials WHERE line_item NOT IN ('revenue','other_income','revenue_hotels','ebitda')") == 0
    assert q("SELECT COUNT(*) FROM universe_tier WHERE tier < 3 AND (asm_stage IS NULL OR liquidity_ok IS NULL)") == 0   # unknown -> T3
    assert q("SELECT COUNT(*) FROM universe_tier WHERE tier = 1 AND in_fno = 0") == 0     # pairs/hedges need F&O
    assert q("SELECT COUNT(*) FROM universe_tier WHERE as_of = '2026-12-15'") >= 500
    assert q("SELECT group_concat(tier, '') FROM (SELECT u.tier FROM universe_tier u JOIN entity_alias a ON a.isin = u.isin AND a.alias_type = 'nse_symbol' "
             "WHERE u.as_of = '2026-12-15' AND a.alias IN ('INDHOTEL','ITCHOTELS','THELEELA','LEMONTREE','CHALET','EIHOTEL') ORDER BY a.alias)") == "331233"   # hotel tiers unchanged
    assert q("SELECT COUNT(*) FROM mechanical_event JOIN entity USING (isin) WHERE entity.sector = 'hotels' AND kind = 'rights'") == 2
    assert q("SELECT value FROM macro_series WHERE series_id='CPI_ALLINDIA_COMBINED_YOY' AND period='2026-11'") == 6.17
    assert q("SELECT value FROM macro_series WHERE series_id='IIP22.GENERAL' AND period='2026-10'") == 126.3
    assert q("SELECT COUNT(*) FROM macro_series WHERE series_id LIKE 'WPI11.%' AND announced_at IS NOT NULL") == 0

    def rejects(sql):
        try:
            con.execute(sql); return False
        except sqlite3.IntegrityError:
            return True
    assert rejects("INSERT INTO macro_series (series_id,period,value,unit,layer,source_type,source,fetched_at,verification) VALUES ('X','p',1,'u','A','blog','s','t','verified')")
    assert rejects("INSERT INTO exposure_registry (exposure_id,kind,name,mechanism) VALUES ('X','bottom_up','n','')")       # gate 1
    assert rejects("INSERT INTO exposure_registry (exposure_id,kind,name,mechanism,admitted) VALUES ('Y','bottom_up','n','m',1)")  # gate 2/3
    assert rejects("INSERT INTO universe_tier (isin,as_of,in_fno,asm_stage,liquidity_ok,tier,basis) VALUES ('i','d',NULL,NULL,NULL,1,'b')")
    assert rejects("INSERT INTO event_reaction (event_id,isin_or_sector,window,peer_basket,is_primary_window,computed_at,verification) VALUES ('e','i','30m','[]',1,'t','inferred')")
    cols = ("candidate_id,created_at,structure,legs,event,transmission,catalyst,exposure_basis,exposure_crosscheck,"
            "expected_direction,n_comparable_events,n_trials,observed_reaction,divergence,cost_hurdle,cost_passes,"
            "universe_tier,mechanical_check,asm_status,valuation_impact,competing_explanations,what_would_invalidate,"
            "confidence,label,unverified_items")
    def cand(**kw):
        v = dict(structure="long_candidate", catalyst="2027-01-15 Q3 results", ce='["demand miss","the market is right"]',
                 wi="x", cost=1, tier=2, label="candidate")
        v.update(kw)
        return (f"INSERT INTO candidate ({cols}) VALUES ('c','t','{v['structure']}','[]','e','t','{v['catalyst']}','x','x','d',0,1,"
                f"'o','v','h',{v['cost']},{v['tier']},'none','none','iv','{v['ce']}','{v['wi']}','low','{v['label']}','[]')")
    assert rejects(cand(ce='["demand miss","valuation"]'))                 # must include "the market is right"
    assert rejects(cand(wi=""))                                            # needs a falsifier
    assert rejects(cand(catalyst="none"))                                  # no catalyst -> cannot be a candidate
    assert not rejects(cand(catalyst="none", label="watch_item")); con.execute("DELETE FROM candidate")
    assert rejects(cand(cost=0))                                           # fails cost hurdle
    assert rejects(cand(structure="relative_value"))                       # pairs only in tier 1
    assert not rejects(cand())
    assert q("SELECT restricted FROM candidate") == 1                      # fail closed by default
    assert q("SELECT COUNT(*) FROM publishable_candidate") == 0            # restricted -> never displayed
    con.execute("DELETE FROM candidate")
    con.execute("INSERT INTO detector (detector_id, version, description) VALUES ('d','1','x')")
    assert q("SELECT needs_human_confirmation FROM detector") == 1         # unmeasured FPR -> human check
    assert rejects("INSERT INTO disclosure_gap (isin,rule,period_prev,period_curr,quote_prev,quote_curr,detector_id,detector_version,status) VALUES ('i','disappearance','a','b','','q','d','1','needs_human_confirmation')")
    con.rollback()
    sys.path.insert(0, str(ROOT / "scripts"))
    from core.pit import as_of
    from core.checks import vendor_adjusted_before, ex_date_gap, adjustment_verdict
    # vendor must back-adjust for every capital-changing action, else returns carry a fake ex-date gap.
    # Hotels: strict (build fails). Universe: audited to outputs/, flagged names listed, build continues.
    audit = []
    for isin, ex, k, sector in con.execute("""SELECT m.isin, m.effective_at, m.kind, e.sector FROM mechanical_event m JOIN entity e USING (isin)
                                              WHERE kind IN ('rights','split','bonus')""").fetchall():
        tick, gap = vendor_adjusted_before(con, isin, ex), ex_date_gap(con, isin, ex)
        v = adjustment_verdict(tick, gap)
        audit.append((isin, ex, k, tick, None if gap is None else round(gap, 4), v))
        if sector == "hotels":
            assert tick is not False, f"vendor close NOT adjusted before {k} ex-date {ex} for {isin}"
    import csv as _csv
    with (ROOT / "outputs" / "vendor_adjustment_audit_2026-12-15.csv").open("w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f); w.writerow(["isin", "ex_date", "kind", "tick_test", "ex_gap_vs_nifty", "verdict"]); w.writerows(audit)
    # CPI is knowable only from its MoSPI ARC release date (23:59 IST): Mar-2026 print released 2026-04-13
    assert len(as_of(con, "macro_series", "2026-04-13T12:00:00+05:30", "series_id = 'CPI_ALLINDIA_COMBINED_YOY'")) == 0
    assert len(as_of(con, "macro_series", "2026-04-14T00:00:00+05:30", "series_id = 'CPI_ALLINDIA_COMBINED_YOY'")) == 1
    assert len(as_of(con, "macro_series", "2026-12-31", "series_id = 'CPI_ALLINDIA_COMBINED_YOY'")) == 8   # undated months stay invisible
    assert len(as_of(con, "macro_series", "2026-12-31", "series_id = 'USDINR'")) == 1


if __name__ == "__main__":
    if "--exposure" in sys.argv:                       # add/refresh one symbol's AR record in the live DB, no rebuild
        con = sqlite3.connect(DB, timeout=60)
        for sym in sys.argv[sys.argv.index("--exposure") + 1:]:
            print(sym, load_exposure_record(con, ROOT / "data/processed/exposures" / f"{sym}_FY2026.json"), "rows")
        con.commit(); sys.exit(0)
    con = build()
    _selftest(con)
    for t in ("layer_status", "entity", "transmission_rule", "exposure_registry", "universe_tier", "dag_node",
              "assumption", "macro_series", "price_daily", "news_item", "concall"):
        print(f"{t:<18} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")
    print("registry:", dict(con.execute("SELECT kind, COUNT(*) FROM exposure_registry GROUP BY kind").fetchall()))
