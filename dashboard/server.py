"""Read-only local dashboard. Stdlib only (http.server + sqlite3), binds 127.0.0.1.
Reads data/research.db (opened mode=ro) through a fixed set of SELECTs, and outputs/*.csv. Never writes.
Run: python dashboard/server.py [port]   -> http://127.0.0.1:8765
"""
import csv, gzip, json, os, re, sqlite3, subprocess, sys, threading, time, traceback, zlib
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")                              # numpy and scipy each set memory aside for every core: 2.2 GB for this program instead of 0.7 (26 Dec 2026)
ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "research.db"
OUT = ROOT / "outputs"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import explore, today
import boat                                                                # noqa: E402
import desk                                                                # noqa: E402
import overlap                                                                # noqa: E402
import views                                                                  # noqa: E402
import smart                                                                  # noqa: E402
import markets                                                                # noqa: E402
import supply                                                                 # noqa: E402
import brokers, company, factors, mine, openings, pm, tech, trade                            # noqa: E402
import edition
import hedge
import ledger
import mandate
import statements
import front                                                                   # noqa: E402  the new pages, since 24 Dec 2026

# name -> (sql, takes_isin). Fixed whitelist: the browser can never send SQL.
Q = {
    "surprise_test": ("""SELECT run_at, test_id, declared_at, json_extract(result, '$.n_events') AS n_events, json_extract(result, '$.n_scored') AS n_scored,
                         json_extract(result, '$.n_beat_liquid') AS n_beat_liquid, json_extract(result, '$.n_confounded') AS n_confounded, json_extract(result, '$.status') AS status,
                         json_extract(result, '$.stats') AS stats_json, json_extract(result, '$.excluded') AS excluded_json
                         FROM test_registry WHERE name = 'results_revenue_surprise_drift_forward_v2' AND result IS NOT NULL""", False),
    "thesis_latest": ("""SELECT t.thesis_id, t.symbol, t.side, t.version, t.opened_at, t.statement, t.invalidate, c.item, c.expected, c.observed, c.verdict, c.checked_at
                         FROM thesis t JOIN thesis_check c ON c.thesis_id = t.thesis_id
                         WHERE t.status = 'open' AND t.version = (SELECT max(version) FROM thesis u WHERE u.symbol = t.symbol AND u.side = t.side)
                           AND c.checked_at = (SELECT max(checked_at) FROM thesis_check d WHERE d.thesis_id = c.thesis_id AND d.item = c.item)
                         ORDER BY t.side DESC, t.symbol, c.item""", False),
    "agent_reviews": ("SELECT checked_at, role, symbol, as_of, verdict, n_claims, n_quotes, body FROM agent_review WHERE status = 'passed' ORDER BY checked_at DESC LIMIT 50", False),
    "publishable": ("SELECT * FROM publishable_candidate ORDER BY rank", False),
    "blocked": ("SELECT * FROM blocked_candidate ORDER BY created_at DESC", False),
    "layers": ("SELECT layer, name, status, note, checked_at FROM layer_status ORDER BY layer", False),
    "tiers": ("""SELECT u.isin, e.name_current, u.tier, u.in_fno, u.asm_stage, u.liquidity_ok, u.basis, u.as_of
                 FROM universe_tier u JOIN entity e USING (isin)
                 WHERE u.as_of = (SELECT max(as_of) FROM universe_tier v WHERE v.isin = u.isin)""", False),
    "runs": ("SELECT run_id, script, primary_window, n_hypotheses_tested, checks, started_at FROM analysis_run", False),
    "modules": ("""SELECT m.module, m.exposure_id, m.max_rho, m.breadth_gain, m.decision, m.test_id, t.name, t.declared_at, m.run_at
                   FROM module_admission m LEFT JOIN test_registry t ON t.test_id = m.test_id ORDER BY m.module, m.exposure_id""", False),
    "trial_pbo": ("SELECT count(pbo) AS n, max(pbo) AS worst, count(*) AS trials FROM hypothesis_trial", False),
    "registry": ("SELECT * FROM exposure_registry ORDER BY kind, exposure_id", False),
    "rules": ("SELECT *, is_hypothesis FROM transmission_rule ORDER BY driver, sector", False),
    "macro": ("""SELECT series_id, period, value, unit, source_type, source, source_url, announced_at, verification FROM (
                 SELECT *, ROW_NUMBER() OVER (PARTITION BY series_id ORDER BY period DESC) rn FROM macro_series WHERE superseded_by IS NULL)
                 WHERE rn = 1 ORDER BY series_id""", False),          # latest print per series only (25k+ rows in all)
    "news": ("""SELECT n.*, (SELECT alias FROM entity_alias a WHERE a.isin = n.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol,
                (SELECT group_concat(rule_sector, ' ') FROM sector_member m WHERE m.isin = n.isin) AS rule_sectors
                FROM news_item n WHERE NOT (n.source_type = 'press' AND (n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%')) ORDER BY announced_at DESC LIMIT 400""", False),
    "live": ("""SELECT n.news_id, n.announced_at, n.source, n.source_type, n.headline, n.source_url, n.isin, n.verification,
                (SELECT alias FROM entity_alias a WHERE a.isin = n.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol,
                (SELECT group_concat(DISTINCT driver) FROM news_link l WHERE l.news_id = n.news_id) AS drivers,
                (SELECT group_concat(DISTINCT rule_sector) FROM news_link l WHERE l.news_id = n.news_id) AS sectors,
                (SELECT count(DISTINCT m.isin) FROM news_link l JOIN sector_member m ON m.rule_sector = l.rule_sector
                 WHERE l.news_id = n.news_id) AS n_stocks
                FROM news_item n WHERE NOT (n.source_type = 'press' AND (n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%')) ORDER BY n.announced_at DESC LIMIT 200""", False),
    # takes a news_id through the generic key parameter
    "news_stocks": ("""SELECT DISTINCT l.driver, l.rule_sector, l.direction, l.magnitude, l.matched_on, l.link_type,
                       COALESCE(m.isin, l.isin) AS isin, e.name_current,
                       (SELECT alias FROM entity_alias a WHERE a.isin = COALESCE(m.isin, l.isin) AND alias_type = 'nse_symbol' LIMIT 1) AS symbol
                       FROM news_link l LEFT JOIN sector_member m ON m.rule_sector = l.rule_sector
                       LEFT JOIN entity e ON e.isin = COALESCE(m.isin, l.isin)
                       WHERE l.news_id = ? ORDER BY l.magnitude DESC, l.driver, e.name_current""", True),
    # markets & sectors (all current-snapshot or close-of-day facts)
    "market_px": ("""SELECT entity, kind, ticker, date, adj_close, r1, r5, r20, r250 FROM (
        SELECT entity, kind, ticker, date, adj_close,
               adj_close / LAG(adj_close, 1) OVER w - 1 AS r1, adj_close / LAG(adj_close, 5) OVER w - 1 AS r5,
               adj_close / LAG(adj_close, 20) OVER w - 1 AS r20, adj_close / LAG(adj_close, 250) OVER w - 1 AS r250,
               ROW_NUMBER() OVER (PARTITION BY entity ORDER BY date DESC) rn
        FROM price_daily WHERE kind != 'stock' WINDOW w AS (PARTITION BY entity ORDER BY date)) WHERE rn = 1 ORDER BY kind, entity""", False),
    "sector_heat": ("""SELECT index_name, date, close, pe, pb, div_yield, r1, r5, r20, r250, pe_pct5y FROM (
        SELECT *, close / LAG(close, 1) OVER w - 1 AS r1, close / LAG(close, 5) OVER w - 1 AS r5,
               close / LAG(close, 20) OVER w - 1 AS r20, close / LAG(close, 250) OVER w - 1 AS r250,
               PERCENT_RANK() OVER (PARTITION BY index_name ORDER BY pe) AS pe_pct5y,
               ROW_NUMBER() OVER (PARTITION BY index_name ORDER BY date DESC) rn
        FROM index_daily WHERE date >= date((SELECT max(date) FROM index_daily), '-5 years') AND close IS NOT NULL
        WINDOW w AS (PARTITION BY index_name ORDER BY date)) WHERE rn = 1 ORDER BY index_name""", False),
    "universe": ("""SELECT e.isin, e.name_current, e.sector,
                    (SELECT alias FROM entity_alias a WHERE a.isin = e.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol,
                    c.broad_industry, c.basic_industry, u.tier, u.in_fno,
                    (SELECT group_concat(rule_sector, ' ') FROM sector_member m WHERE m.isin = e.isin) AS rule_sectors
                    FROM entity e LEFT JOIN company_classification c USING (isin)
                    LEFT JOIN universe_tier u ON u.isin = e.isin AND u.as_of = (SELECT max(as_of) FROM universe_tier v WHERE v.isin = e.isin)
                    WHERE e.isin LIKE 'IN%' ORDER BY e.name_current""", False),
    "members": ("""SELECT m.rule_sector, m.isin, m.matched_on, e.name_current,
                   (SELECT alias FROM entity_alias a WHERE a.isin = m.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol
                   FROM sector_member m JOIN entity e USING (isin) ORDER BY m.rule_sector, e.name_current""", False),
    "events": ("SELECT *, (SELECT count(*) FROM event) AS n_all FROM event ORDER BY announced_at DESC LIMIT 15", False),
    "reactions": ("""SELECT *, count(*) OVER () AS n_all FROM event_reaction WHERE is_primary_window = 1
                     ORDER BY abs(z_peer_adj) DESC LIMIT 200""", False),
    "entities": ("""SELECT e.isin, e.name_current, e.sector,
                    (SELECT alias FROM entity_alias a WHERE a.isin = e.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol
                    FROM entity e WHERE e.sector = 'hotels' ORDER BY e.name_current""", False),
    "pending_counts": ("""SELECT
        (SELECT count(*) FROM transmission_rule WHERE is_hypothesis = 1) AS rules_hypothesis,
        (SELECT count(*) FROM transmission_rule) AS rules_total,
        (SELECT count(*) FROM exposure_registry WHERE admitted = 1) AS registry_admitted,
        (SELECT round(sum(breadth_gain), 2) FROM exposure_registry WHERE admitted = 1) AS breadth,
        (SELECT count(*) FROM exposure_registry) AS registry_total,
        (SELECT count(*) FROM company_financials) AS financial_rows,
        (SELECT count(*) FROM event) AS events,
        (SELECT count(*) FROM disclosure_gap) AS gaps,
        (SELECT count(*) FROM mechanical_event) AS mechanical_events,
        (SELECT count(*) FROM candidate) AS candidates,
        (SELECT count(*) FROM assumption_diff WHERE status = 'pending') AS diffs_pending""", False),
    # per-company
    "prices": ("""SELECT date, adj_close FROM price_daily
                  WHERE entity = ? AND +kind = 'stock' ORDER BY date""", True),
    "financials": ("SELECT * FROM company_financials WHERE isin = ? AND superseded_by IS NULL ORDER BY period_end", True),
    "exposures": ("""SELECT x.exposure_id, r.kind, x.term, x.basis, x.estimate, x.ci_lo, x.ci_hi, x.t_stat, x.p_bh,
                     x.oos_r2, x.oos_stability, x.label, x.lag, x.n_obs, x.window_start, x.window_end, x.vif_max,
                     x.condition_number, x.data_quality, x.source_url, x.announced_at, x.verification, x.run_id
                     FROM exposure_estimate x JOIN exposure_registry r USING (exposure_id)
                     WHERE x.isin_or_sector = ? ORDER BY x.basis, r.kind, x.exposure_id, x.term""", True),
    "concalls": ("SELECT * FROM concall WHERE isin = ? ORDER BY call_date", True),
    "audio": ("""SELECT m.* FROM audio_prosody_metric m JOIN concall c USING (call_id)
                 WHERE c.isin = ? ORDER BY m.call_id, m.metric""", True),
    "text_metrics": ("""SELECT m.* FROM concall_text_metric m JOIN concall c USING (call_id) WHERE c.isin = ?""", True),
    "gaps": ("SELECT * FROM disclosure_gap WHERE isin = ?", True),
    "company_news": ("SELECT * FROM news_item n WHERE isin = ? AND NOT (n.source_type = 'press' AND (n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%' OR n.headline LIKE '%House Q%')) ORDER BY announced_at DESC LIMIT 200", True),
    "company_snapshot": ("""SELECT statement, line_item, period_label, value, unit, basis, snapshot_date
                            FROM vendor_fundamentals_snapshot v WHERE isin = ?
                            AND snapshot_date = (SELECT max(snapshot_date) FROM vendor_fundamentals_snapshot WHERE isin = v.isin) ORDER BY statement, line_item, period_end""", True),
    "company_docs": ("SELECT doc_type, period_label, url, found_via FROM company_document WHERE isin = ?", True),
    "company_rules": ("""SELECT r.driver, r.sector, r.direction, r.magnitude, r.speed, r.channel, r.disclosure, r.verification
                         FROM sector_member m JOIN transmission_rule r ON r.sector = m.rule_sector WHERE m.isin = ?
                         ORDER BY r.magnitude DESC, r.driver""", True),
    "beat": ("SELECT pid, beat_at, current_job, job_started FROM worker_beat", False),
    "corrections": ("SELECT made_at, tbl, action, n_rows, reason, backup FROM data_correction ORDER BY made_at DESC LIMIT 200", False),
    "job_schedule": ("SELECT job, expected_at, timeout_s, (SELECT min(registered_at) FROM forward_prediction) AS engine_since FROM job_schedule", False),
    "jobs": ("SELECT job, last_start, last_end, last_ok, fails, message, next_due FROM worker_status ORDER BY job", False),
    "freshness": ("""SELECT (SELECT max(date) FROM price_daily WHERE kind = 'stock') AS stock_prices,
                     (SELECT max(date) FROM price_daily WHERE entity = 'BRENT_FUT') AS global_prices,
                     (SELECT max(date) FROM index_daily) AS sector_indices, (SELECT max(announced_at) FROM news_item) AS news,
                     (SELECT max(nse_timestamp) FROM market_snapshot) AS live_snapshot,
                     (SELECT max(period) FROM macro_series WHERE series_id = 'FII_NET_CASH') AS fii_dii""", False),
    "backtest_harness": ("SELECT setup, slice, split, n, vs_index_mean_bp, vs_index_offset_mean_bp, vs_index_median_bp, t, hit_rate, worst_bp, vs_liquid_mean_bp FROM backtest_harness WHERE as_of = (SELECT max(as_of) FROM backtest_harness) ORDER BY setup, slice = 'all' DESC, slice, split DESC", False),
    "policy": ("SELECT as_of, computed_at, body_json FROM policy_state ORDER BY as_of DESC LIMIT 1", False),
    "catalysts": ("SELECT event_date, symbol, kind, description, announced_at, source_url, verification FROM catalyst_calendar WHERE event_date >= date('now', '+330 minutes') ORDER BY event_date LIMIT 60", False),
    "surprise_summary": ("SELECT layer, event_type, n, n_measured, label, note FROM surprise_summary ORDER BY layer, n DESC", False),
    "detector_quality": ("SELECT q.detector, q.n_labelled, q.n_wrong, q.fpr, q.status, q.labeller, q.note, o.n_labelled AS op_n, o.fpr AS op_fpr, coalesce(o.status, 'needs_human_confirmation') AS op_status FROM detector_quality q LEFT JOIN detector_quality_operator o ON o.detector = q.detector ORDER BY q.detector", False),
    "paper_attribution": ("SELECT symbol, kind, setup, sector, liquidity, regime_flags_on, hold, stock_bp, market_bp, sector_bp, idio_bp, net_after_tax_bp, vs_liquid_bp, status, style_legs, style_tilt_bp FROM paper_attribution WHERE as_of = (SELECT max(as_of) FROM paper_attribution) ORDER BY hold, symbol", False),
    "slippage_assumption": ("SELECT bucket, min_delivery_cr, slippage_bp, basis, measured_bp, measured_n, note FROM slippage_assumption ORDER BY min_delivery_cr DESC", False),
    "guidance_measured": ("SELECT c.symbol, g.fy, g.metric, g.value_text, g.actual, g.surprise_pp, g.surprise_status, g.hand_label, g.quote, g.announced_at, g.source_url FROM guidance g LEFT JOIN company_classification c ON c.isin = g.isin WHERE g.surprise_status = 'measured' OR g.hand_label IS NOT NULL ORDER BY c.symbol, g.fy", False),
    "exploratory": ("SELECT as_of, iso_week, computed_at, body_json FROM exploratory_screen ORDER BY as_of DESC LIMIT 1", False),
    "exploratory_log": ("""SELECT l.*, max(CASE WHEN o.hold = 1 THEN o.net_after_tax_bp END) AS net_1d, max(CASE WHEN o.hold = 5 THEN o.net_after_tax_bp END) AS net_5d,
        max(CASE WHEN o.hold = 20 THEN o.net_after_tax_bp END) AS net_20d, max(CASE WHEN o.hold = 20 THEN o.vs_liquid_bp END) AS liquid_20d, max(o.confounded) AS confounded
        FROM exploratory_log l LEFT JOIN exploratory_outcome o ON o.idea_id = l.idea_id GROUP BY l.idea_id ORDER BY l.logged_at DESC LIMIT 60""", False),
    "exploratory_outcome": ("""SELECT l.symbol, l.setup, o.hold, o.exit_date, o.stock_bp, o.market_bp, o.sector_bp, o.idio_bp, o.net_after_tax_bp, o.vs_liquid_bp, o.confounded,
        o.sector, o.liquidity, o.regime_flags_on, o.style_legs, o.style_tilt_bp
        FROM exploratory_outcome o JOIN exploratory_log l ON l.idea_id = o.idea_id ORDER BY o.exit_date DESC, l.symbol LIMIT 60""", False),
    "one_step": ("SELECT as_of, body_json FROM one_step_away ORDER BY as_of DESC LIMIT 1", False),
    "selective": ("SELECT as_of, computed_at, body_json FROM selective_long_screen ORDER BY as_of DESC LIMIT 1", False),
    "paper_long": ("SELECT logged_on, logged_at, symbol, kind, status, trigger, holding_mode, horizon, entry_ref_date, entry_ref_close, cost_bp, catalyst, invalidate FROM paper_long ORDER BY logged_on DESC, kind", False),
    "briefing": ("SELECT briefing_id, kind, generated_at, body_json FROM briefing ORDER BY generated_at DESC LIMIT 1", False),
    "scorecard": ("""SELECT source, driver, horizon_d, count(*) AS registered, count(actual_abn) AS evaluated,
                     sum(expected_sign != 0) AS signed, avg(hit) AS hit_rate, avg(net_of_cost_bp) AS mean_net_bp,
                     min(net_of_cost_bp) AS worst_net_bp, count(DISTINCT CASE WHEN actual_abn IS NOT NULL THEN start_date END) AS sessions
                     FROM forward_prediction WHERE suppressed_reason IS NULL GROUP BY 1, 2, 3 ORDER BY 1, 2, 3""", False),
    "forward_recent": ("""SELECT pred_id, source, trigger_id, registered_at, driver, target, expected_sign, start_date, horizon_d,
                          actual_abn, net_of_cost_bp, hit, suppressed_reason FROM forward_prediction ORDER BY registered_at DESC, pred_id LIMIT 300""", False),
    "trials": ("""SELECT trial_id, driver_series, target, lag, window, regime, n_train, mean_train_bp, t_train, p_bh, n_hold, mean_hold_bp,
                  t_hold, mechanism, pbo, admitted, reasons FROM hypothesis_trial ORDER BY p_train LIMIT 200""", False),
    "trial_counts": ("""SELECT run_id, count(*) AS n, sum(admitted) AS admitted, sum(reasons LIKE 'FORWARD_WATCH%') AS forward_watch,
                        sum(abs(t_train) > 3) AS t_over_3, sum(p_bh < 0.05) AS bh_pass FROM hypothesis_trial GROUP BY run_id""", False),
    "text_flags": ("""SELECT f.*, (SELECT alias FROM entity_alias a WHERE a.isin = f.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol
                      FROM text_flag f ORDER BY abs(z) DESC LIMIT 300""", False),
    "company_text": ("SELECT call_id, call_month, metric, value, source_url FROM text_metric WHERE isin = ? ORDER BY call_month, metric", True),
    "valuation": ("SELECT * FROM valuation_snapshot WHERE isin = ?", True),
    "sensitivity": ("""SELECT driver_series, target, n_train, mean_train_bp, t_train FROM hypothesis_trial
                       WHERE run_id LIKE 'hypothesis_search_%' AND lag = 0 AND window = 5 AND regime = 'all'""", False),
    "standing": ("""SELECT (SELECT count(*) FROM hypothesis_trial) AS trials, (SELECT sum(admitted) FROM hypothesis_trial) AS admitted,
                    (SELECT count(*) FROM forward_watch) AS watching,
                    (SELECT count(*) FROM forward_prediction WHERE actual_abn IS NOT NULL AND suppressed_reason IS NULL) AS forward_scored,
                    (SELECT count(*) FROM publishable_candidate) AS publishable""", False),
    "watchlist": ("""SELECT w.target, w.driver, w.expected_sign, w.origin, w.registered_on,
                     count(p.pred_id) AS registered, count(p.actual_abn) AS scored, avg(p.hit) AS hit_rate,
                     avg(p.net_of_cost_bp) AS mean_net_bp, min(p.net_of_cost_bp) AS worst_net_bp,
                     (SELECT json_extract(t.result, '$."' || w.target || '|' || w.driver || '".status') FROM test_registry t WHERE t.name = 'forward_hypotheses_protocol_v2') AS decision,
                     (SELECT json_extract(t.result, '$."' || w.target || '|' || w.driver || '".n') FROM test_registry t WHERE t.name = 'forward_hypotheses_protocol_v2') AS decision_n,
                     (SELECT json_extract(t.result, '$."' || w.target || '|' || w.driver || '".note') FROM test_registry t WHERE t.name = 'forward_hypotheses_protocol_v2') AS decision_note
                     FROM forward_watch w LEFT JOIN forward_prediction p ON p.source = 'post_hoc' AND p.target = w.target AND p.suppressed_reason IS NULL
                     GROUP BY w.target ORDER BY w.registered_on""", False),
    "said_coverage": ("""SELECT sm.rule_sector AS sector, count(DISTINCT d.isin) AS names, count(*) AS figures,
                         sum(d.metric LIKE '%export%') AS export_share, sum(d.metric LIKE '%floating%') AS floating,
                         sum(d.metric LIKE '%raw%' OR d.metric LIKE '%material%') AS raw_material
                         FROM exposure_disclosure d JOIN sector_member sm ON sm.isin = d.isin
                         WHERE d.extractor = (SELECT max(extractor) FROM exposure_disclosure)
                         GROUP BY sm.rule_sector ORDER BY names DESC, figures DESC""", False),
    "storage": ("SELECT path, files, bytes, measured_at FROM storage_usage ORDER BY bytes DESC", False),
    "label_backlog": ("SELECT family, rows, labelled, rows - labelled AS open, decides, file, label_column, updated_at FROM label_backlog ORDER BY rows - labelled DESC", False),
    "test_registry": ("SELECT test_id, name, declared_at, run_at, n, verdict, declaration, result FROM test_registry ORDER BY test_id", False),
    "alignment_counts": ("SELECT status, count(*) AS n, sum(call_date IS NOT NULL) AS with_call_date FROM call_alignment GROUP BY status", False),
    "text_flag_rate": ("""SELECT (SELECT count(*) FROM text_flag) AS flags,
                                 (SELECT sum(max(n - 3, 0)) FROM (SELECT count(*) n FROM text_metric WHERE metric != 'words' GROUP BY isin, metric)) AS tests""", False),
    "analog_driver": ("""SELECT driver_series, rule_driver, sign, size_bucket, vix_regime, sector_index, n, mean_bp, median_bp, band_lo_bp, band_hi_bp, pct_up, worst_bp, through_date, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 1) AS m1, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 2) AS m2, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 10) AS m10, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 20) AS m20 FROM analog_summary a WHERE a.k = 5 AND rule_driver = ? AND n >= 8 ORDER BY n DESC, abs(mean_bp) DESC LIMIT 12""", True),
    "analog_sector": ("""SELECT driver_series, rule_driver, sign, size_bucket, vix_regime, sector_index, n, mean_bp, median_bp, band_lo_bp, band_hi_bp, pct_up, worst_bp, through_date, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 1) AS m1, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 2) AS m2, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 10) AS m10, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 20) AS m20 FROM analog_summary a WHERE a.k = 5 AND ',' || rule_sectors || ',' LIKE '%,' || ? || ',%' AND n >= 8 ORDER BY n DESC, abs(mean_bp) DESC LIMIT 12""", True),
    "analog_stock": ("""SELECT driver_series, rule_driver, sign, size_bucket, vix_regime, sector_index, n, mean_bp, median_bp, band_lo_bp, band_hi_bp, pct_up, worst_bp, through_date, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 1) AS m1, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 2) AS m2, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 10) AS m10, (SELECT b.mean_bp FROM analog_summary b WHERE b.driver_series = a.driver_series AND b.sign = a.sign AND b.size_bucket = a.size_bucket AND b.vix_regime = a.vix_regime AND b.sector_index = a.sector_index AND b.k = 20) AS m20 FROM analog_summary a WHERE a.k = 5 AND n >= 8 AND EXISTS (SELECT 1 FROM sector_member m WHERE m.isin = ?
                        AND ',' || a.rule_sectors || ',' LIKE '%,' || m.rule_sector || ',%') ORDER BY n DESC, abs(mean_bp) DESC LIMIT 12""", True),
    "company_said": ("""SELECT metric, value_pct, quote, call_month, announced_at, source_url, verification FROM exposure_disclosure
                        WHERE isin = ? AND extractor = (SELECT max(extractor) FROM exposure_disclosure) ORDER BY metric, call_month DESC""", True),
    "company_ugaps": ("""SELECT period_prev, period_curr, external_evidence AS metric, quote_prev, quote_curr, status FROM disclosure_gap
                         WHERE isin = ? AND detector_id = 'gap.disappearance_universe' ORDER BY period_curr DESC""", True),
    "factor_summary": ("SELECT factor, period, n_days, ann_mean, ann_sd, t, run_at FROM factor_summary WHERE version = (SELECT max(version) FROM factor_summary) AND period IN ('all', 'last_252', 'last_63')", False),
    "company_factors": ("SELECT rebalance_date, factor, leg FROM factor_leg WHERE isin = ? AND version = (SELECT max(version) FROM factor_leg) AND rebalance_date = (SELECT max(rebalance_date) FROM factor_leg)", True),
    "company_pledge": ("SELECT shp_quarter, pct_promoter_shares_pledged, pct_total_shares_pledged, promoter_holding_pct, announced_at FROM pledge_snapshot WHERE isin = ? ORDER BY announced_at DESC, shp_quarter DESC LIMIT 8", True),
    "company_deals": ("SELECT deal_date, kind, side, client, qty, price FROM large_deal WHERE isin = ? ORDER BY deal_date DESC LIMIT 100", True),
    "sector_links": ("SELECT from_sector, to_sector, direction, speed, channel, disclosure, verification FROM sector_link ORDER BY 1, 2", False),
    "driver_events": ("""SELECT event_id, driver, event_type, description, effective_at, magnitude, magnitude_unit, duration_class, regime, verification
                         FROM event WHERE event_type IN ('driver_shock', 'policy_rate', 'union_budget', 'gst_council_meeting', 'monsoon_forecast', 'monsoon_season_actual', 'export_control') ORDER BY effective_at DESC""", False),
    "audio_base": ("""SELECT b.call_id, b.metric, b.value, b.pool_n, b.pool_median, b.pctile, c.call_date, c.verification
                      FROM audio_baseline b JOIN concall c USING (call_id) WHERE c.isin = ? ORDER BY b.call_id, b.metric""", True),
    "members_val": ("""SELECT m.rule_sector, m.isin, e.name_current, v.pe, v.peer_pe, v.ev_ebitda, v.roce, v.mcap_cr,
                       (SELECT alias FROM entity_alias a WHERE a.isin = m.isin AND alias_type = 'nse_symbol' LIMIT 1) AS symbol,
                       (SELECT tier FROM universe_tier u WHERE u.isin = m.isin ORDER BY as_of DESC LIMIT 1) AS tier
                       FROM sector_member m JOIN entity e USING (isin) LEFT JOIN valuation_snapshot v USING (isin)""", False),
    "analog_match": ("SELECT driver_series, sign, size_bucket, vix_regime, sector_index, k, n, mean_bp, median_bp, band_lo_bp, band_hi_bp, pct_up, worst_bp, through_date FROM analog_summary WHERE rule_driver = ? OR lower(replace(driver_series, '_FUT', '')) = ?1 ORDER BY sector_index, k", True),
    "exposure_plain": ("""SELECT exposure_id, term, estimate, basis, verification FROM exposure_estimate WHERE isin_or_sector = ? AND basis = 'bottom_up'""", True),
}


def query(name, isin=None):
    sql, takes = Q[name]
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        rs = [dict(r) for r in con.execute(sql, (isin,) if takes else ())]
        return [{**r, "date_note": today.date_note(r["event_date"])} for r in rs] if name == "catalysts" else rs
    finally:
        con.close()


KINDS = {"", "call", "annual_report"}


def lib_search(qs):
    """/api/search: point-in-time full-text search over data/library.db (read-only). Returns (status, body).
    Every parameter is validated here; research_library.fts_query quotes each word, so no FTS syntax reaches SQLite."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import research_library as rl
    g = lambda k: (qs.get(k, [""])[0] or "").strip()
    q, as_of, sym, kind = g("q"), g("as_of"), g("sym").upper(), g("kind")
    if not 2 <= len(q) <= 200:
        return 400, {"error": "query must be 2-200 characters"}
    if as_of and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
        return 400, {"error": "as_of must be YYYY-MM-DD"}
    if sym and not re.fullmatch(r"[A-Z0-9&-]{1,20}", sym):
        return 400, {"error": "bad symbol"}
    if kind not in KINDS:
        return 400, {"error": "bad kind"}
    if not rl.LIB.exists():
        return 503, {"error": "library not built: run python scripts/research_library.py build"}
    try:
        rows = rl.search(q, as_of or None, sym or None, kind or None, 30, mark=("\x02", "\x03"))
    except ValueError as e:
        return 400, {"error": str(e)}
    cols = ("symbol", "kind", "period", "announced_at", "page", "url", "snippet", "score")
    return 200, [dict(zip(cols, r)) for r in rows]


OWN = {"books", "cover", "homes", "numbers", "peers", "owners", "results", "season", "fnews", "houses", "skill", "sides", "bets", "screen", "shares"}      # company.py and mine.py
SYNC = ROOT / "data/raw/fund_managers_source/_sync.json"


def copies():
    """Where the lists people typed are kept, from the last run of scripts/ledger_sync.py. None in the clients' app, which has no such file."""
    try:
        s = json.loads((ROOT / "data/ledger/status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    m, new = s.get("mirrors") or {}, s.get("last_new") or {}
    row = lambda k, name: {"name": name, "at": (m.get(k) or {}).get("at"), "n": (m.get(k) or {}).get("versions"), "say": "whole copy, every past version"}
    return {"at": s.get("at"), "wrong": s.get("mismatch") or 0, "faults": len(s.get("faults") or []), "new": new.get("at"), "rows": [
        {"name": "This PC", "at": s.get("at"), "n": s.get("total"), "say": "typed lists, one file a version"}, {"name": "Private online store", "at": s.get("online_at"), "n": s.get("online"), "say": "the same files on GitHub"},
        {"name": "Database", "at": s.get("at"), "n": s.get("database"), "say": "the same versions, with check sums"}, row("pl-final", "fund-house files"), row("pl-dashboard-vault", "fund-house files, private part")]}


def sync():
    """When the fund portfolios were last checked against the fund-house files, and what that brought in."""
    try:
        s = json.loads(SYNC.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"found": False}
    ev = [{"at": e["at"], "files": e.get("files"), "houses": len(e.get("houses") or []), "rows": e.get("rows"), "months": e.get("months"), "newest": today.month(e["newest_period"]) if e.get("newest_period") else None} for e in (s.get("events") or [])][-12:]
    r = s.get("remote") or {}
    return {"found": True, "checked": s.get("checked_at"), "loaded": s.get("loaded_at"), "same": bool(r.get("folder")) and r.get("folder") == r.get("github"), "ahead": bool(r.get("ahead")), "waiting": len(r.get("files") or []), "error": s.get("error"), "events": ev, "typed": copies()}


def fund_desk(con, name, one):
    """The manager's own pages: one fund, manager, house or the reader's list ('me'), and one share seen from it."""
    if not boat.ready(con):
        return 200, {"found": False, "error": "No fund portfolios are loaded yet. Run scripts/fund_positions.py refresh."}
    if name == "desks":
        return 200, {**pm.desk_list(con), "hide": sorted(edition.hidden())}
    if name == "fgrid":
        return 200, factors.grid(con)
    if name in ("houses", "skill"):
        return 200, getattr(mine, name)(con)
    if name == "shares":                                                       # every listed share in the fund files, so a typed list can hold small companies too
        return 200, [[i, x["symbol"], x["name"], x["sector"]] for i, x in boat.facts(con).items()]
    if name == "screen":
        r = [x for x in company.universe(con).values() if x["price"]]
        cols = [c for c in r[0] if c not in ("vend", "buy", "sell", "above")] if r else []
        return 200, {"cols": cols, "rows": [[x[c] for c in cols] for x in r]}       # names once: a third of the size
    key, isin = one("key"), re.compile(r"IN[A-Z0-9]{10}")
    if key and not pm.KEY.fullmatch(key):
        return 400, {"error": "Unknown fund."}
    try:
        picks = desk.parse(one("p"))
        pct = float(one("pct") or 1)
        if not .05 <= pct <= 15:
            raise ValueError("The size must be between 0.05% and 15% of the fund.")
        if name == "outcome":
            items = [x.split(":") for x in one("j").split(",") if x][:60]
            for x in items:
                if len(x) != 3 or not isin.fullmatch(x[0]) or x[2] not in ("buy", "sell") or not re.fullmatch(r"20\d\d-\d\d-\d\d", x[1]):
                    raise ValueError("One of the notes has a date or share we cannot read.")
    except ValueError as e:
        return 400, {"error": str(e) if "float" not in str(e) else "One of the numbers is not valid."}
    if name == "outcome":
        return 200, trade.outcome(con, items)
    if name in ("fund", "ship", "next", "ffactors", "season", "fnews", "bets", "cover"):
        if not key:
            return 400, {"error": "Pick a fund first."}
        return 200, {"fund": pm.fund, "cover": hedge.risk, "ship": lambda c, k, p: pm.ship(c, k), "next": openings.nxt, "ffactors": factors.fund, "season": mine.season, "fnews": mine.news, "bets": lambda c, k, p: mine.heat(c, k, "share" if one("by") == "share" else "sector", 24 if one("months") == "24" else 12)}[name](con, key, picks)
    if name == "sides":
        if one("isin") and isin.fullmatch(one("isin")):
            return 200, mine.sides(con, one("isin"))
        return (200, mine.sides(con, sector=one("sector")[:60])) if one("sector") else (400, {"error": "Pick a share or a sector."})
    if name == "versus":
        if not isin.fullmatch(one("a")) or not isin.fullmatch(one("b")):
            return 400, {"error": "Pick two shares."}
        return 200, trade.compare(con, one("a"), one("b"), key or None, picks, pct)
    if not isin.fullmatch(one("isin")):
        return 400, {"error": "Unknown company."}
    if name == "homes":
        return 200, {"rows": mandate.homes(con, key, one("isin")) if key.startswith("s-") else []}
    if name == "trade":
        return (200, trade.trade(con, one("isin"), one("side"), key or None, picks, pct)) if one("side") in ("buy", "sell") else (400, {"error": "Say whether it is a buy or a sell."})
    return 200, {"tech": tech.tech, "factors": factors.stock, "brokers": brokers.brokers, "numbers": company.numbers, "books": statements.books, "peers": company.peers, "owners": company.owners, "results": company.results}[name](con, one("isin"))


def plain(name, qs):
    """Plain-English payloads for the one-page view (dashboard/today.py)."""
    one = lambda k: (qs.get(k) or [""])[0].strip()
    if name == "sync":
        return 200, sync()
    if (no := edition.off(name)):
        return 200, no
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        if name in front.NAMES:
            return front.route(con, name, one)
        if name in ("desks", "fund", "ship", "next", "ffactors", "trade", "versus", "outcome", "tech", "factors", "fgrid", "brokers") or name in OWN:
            return fund_desk(con, name, one)
        if name == "supply":
            return (200, supply.supply(con, one("key") or None)) if re.fullmatch(r"[A-Za-z0-9]{0,12}", one("key")) else (400, {"error": "unknown sector"})
        if name in markets.NAMES:
            return markets.answer(con, name, one)
        if name == "names":
            return 200, sorted(({k: n[k] for k in ("isin", "symbol", "name", "sector", "mcap", "cr")} for n in today.names(con).values()), key=lambda n: n["name"].lower())
        if name == "ask":
            words, sym = today.ask(one("q")[:200], today.names(con))
            code, hits = lib_search({"q": [words or one("q")], "as_of": [one("as_of")], **({"sym": [sym]} if sym else {})})
            if code == 200:
                by = {n["symbol"]: n for n in today.names(con).values()}
                hits = [{**h, "isin": by[h["symbol"]]["isin"], "name": by[h["symbol"]]["name"]} if h["symbol"] in by else h for h in hits]
            return code, hits if code != 200 else {"words": words, "symbol": sym, "hits": hits}
        if name == "stock" and not re.fullmatch(r"IN[A-Z0-9]{10}", one("isin")):
            return 400, {"error": "isin required"}
        if name == "blockers":
            p = ROOT / "state" / "blockers.md"
            return 200, {"text": p.read_text(encoding="utf-8") if p.exists() else "", **waiting()}
        if name == "driver":
            try:
                as_of, move, pt = one("as_of"), one("move"), one("pt")
                as_of = as_of and date.fromisoformat(as_of).isoformat()
                move, pt = (float(x) if x else None for x in (move, pt))
            except ValueError:
                return 400, {"error": "The date or number is not valid."}
            if move is not None and not -90 <= move <= 200 or pt is not None and not 0 <= pt <= 1.5:
                return 400, {"error": "Move must be between -90 and 200, pass-through between 0 and 1.5."}
            key = one("key")
            if move is not None and not (key in explore.SERIES and explore.SERIES[key][1] == "diff"):
                move /= 100
            return 200, explore.driver(con, key, as_of or None, move, pt)
        if name == "sectors":
            return 200, explore.sectors(con, one("span") if one("span") in ("week", "month") else "today")
        if name == "map":
            return (200, views.worldmap(con, one("key"), -1 if one("way") == "-1" else 1)) if one("key") in views.FACTORS else (400, {"error": "unknown factor"})
        if name == "overlap":
            ids = [x for x in one("ids").split(",") if x]
            if any(not re.fullmatch(r"IN[A-Z0-9]{10}", x) for x in ids) or len(ids) > overlap.MAX:
                return 400, {"error": f"Give up to {overlap.MAX} companies."}
            return 200, overlap.check(con, ids if ids or one("none") else None)
        if name == "smart":
            i = one("isin")
            if i and not re.fullmatch(r"IN[A-Z0-9]{10}", i):
                return 400, {"error": "Unknown company."}
            return 200, smart.smart(con, one("q")[:60], i or None)
        if name in ("boats", "tape", "fundstock", "boat", "xray", "combine"):
            if not boat.ready(con):
                return 200, {"found": False, "error": "No share counts are loaded yet. Run scripts/fund_positions.py refresh."}
            if name in ("boats", "tape"):
                return 200, {"boats": boat.directory, "tape": boat.tape}[name](con)
            if name == "fundstock":
                return (200, boat.stock(con, one("isin"))) if re.fullmatch(r"IN[A-Z0-9]{10}", one("isin")) else (400, {"error": "Unknown company."})
            keys = [k for k in one("keys" if name == "combine" else "key").split(",") if k]
            try:
                picks = desk.parse(one("p"))
            except ValueError as e:
                return 400, {"error": str(e)}
            if not all(boat.KEY.fullmatch(k) for k in keys) or not (2 <= len(set(keys)) <= 5 if name == "combine" else len(keys) == 1):
                return 400, {"error": "Pick two to five portfolios." if name == "combine" else "Unknown fund."}
            if name == "combine":
                return 200, boat.combine(con, list(dict.fromkeys(keys)), picks)
            if name == "xray":
                return 200, boat.xray(con, keys[0])
            if one("peers") == "mine":                                         # funds of the reader's own category, nobody else
                k = keys[0] if keys[0] in boat.base(con)["schemes"] else front.solo(con, one("f") or keys[0])
                return 200, boat.boat(con, k, picks if keys[0] == "me" else None, "scheme", set(front.R.rivals(con, k)[0]))
            return 200, boat.boat(con, keys[0], picks, one("peers") if one("peers") in ("manager", "scheme", "house") else "manager")
        if name in ("portfolio", "alerts", "brief"):
            try:
                picks, u = desk.parse(one("p")), None
                if one("key"):
                    if not pm.KEY.fullmatch(one("key")):
                        raise ValueError("Unknown fund.")
                    u = pm.unit(con, one("key"), picks or None) if one("key") != "me" else None
                    picks = (u["w"] if name == "portfolio" else dict(sorted(u["w"].items(), key=lambda x: -x[1])[:25])) if u else picks      # alerts: the 25 largest, so the rest does not drown them
                shock = {}
                for k, (_, _, _, low, high) in desk.SHOCK.items():
                    if one(k):
                        shock[k] = float(one(k))
                        if not low <= shock[k] <= high:
                            raise ValueError(f"{desk.SHOCK[k][0]} must be between {low} and {high}.")
                crore = float(one("crore") or 0)
                if not 0 <= crore <= 1e6:
                    raise ValueError("Fund size must be between 0 and 10,00,000 crore.")
            except ValueError as e:
                return 400, {"error": str(e) if "float" not in str(e) else "One of the numbers is not valid."}
            if name == "portfolio":
                return 200, desk.portfolio(con, picks, shock, crore, u)
            if name == "alerts":
                return 200, desk.alerts(con, picks, [k for k in one("follow").split(",") if boat.KEY.fullmatch(k)][:12], u)
            return (200, desk.brief(con, one("kind"), picks, u)) if one("kind") in desk.KINDS else (400, {"error": "unknown brief"})
        if name == "manager":
            return 200, desk.manager(con, one("who")[:300], one("house")[:60])
        if name in ("ideas", "crowd", "compliance", "starter", "saved"):
            return 200, getattr(desk, name)(con)
        if name == "candor":
            return 200, views.candor(con, one("q")[:60], one("kind"), 400 if one("all") else 40)
        if name == "longterm":
            return 200, views.longterm(con)
        if name == "stock":
            sh = today.stock(con, one("isin"))
            return 200, {**sh, **explore.stock_extra(con, one("isin"), sh), "voice": views.voice(con, one("isin")), "long": views.longterm(con, one("isin")), "gaps": views.gap_rows(con, one("isin"))[:12]}
        return 200, {"page": lambda: today.today(con), "sector": lambda: explore.sector(con, one("key")), "graduation": lambda: today.graduation(con),
                     "drivers": lambda: explore.drivers(con), "flow": lambda: explore.flow(con, one("id")), "method": lambda: explore.method(con)}[name]()
    finally:
        con.close()


def sheet(name, qs):
    """One table as CSV, for Excel's Data > From Web and for the workbook on the Excel page."""
    one = lambda k: (qs.get(k) or [""])[0].strip()
    if one("key") and not markets.KEY.fullmatch(one("key")) or name in ("together", "history") and not one("key") or name == "news" and not one("q"):
        return 400, {"error": "Unknown market."}
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=30)
    try:
        return 200, markets.to_csv(markets.sheet(con, name, one("key"), one("q")[:80])).encode("utf-8"), "text/csv"
    except ValueError as e:
        return 400, {"error": str(e)}
    finally:
        con.close()


def csv_files():
    return sorted(p.name for p in OUT.glob("*.csv"))


def read_csv(name):
    if name not in csv_files():          # only files actually in outputs/, no paths
        raise KeyError(name)
    with open(OUT / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def waiting(confirm=None, queue=None, now=None):
    """What is open: unticked boxes of operator_confirmations.md (with their commands), tasks deferred to a date, tasks blocked on a source."""
    read = lambda p: p.read_text(encoding="utf-8") if p.exists() else ""
    confirm = read(ROOT / "outputs/operator_confirmations.md") if confirm is None else confirm
    queue = read(ROOT / "state/queue.jsonl") if queue is None else queue
    now, yours, cur = now or datetime.now().astimezone().isoformat(), [], None
    for l in confirm.splitlines():
        m = re.match(r"- \[( |x|X)\] \(\w+\) (.+)", l)
        if m:
            cur = {"title": m[2], "lines": []} if m[1] == " " else None
            if cur:
                yours.append(cur)
        elif l.startswith("#") or not l.strip():
            cur = None
        elif cur:
            cur["lines"].append(l.strip())
    tasks = [json.loads(l) for l in queue.splitlines() if l.strip()]
    later = sorted(({"on": t["not_before"][:10], "title": t["title"]} for t in tasks if t["status"] == "open" and (t.get("not_before") or "") > now), key=lambda t: t["on"])
    return {"yours": yours, "later": later, "source": [{"title": t["title"]} for t in tasks if t["status"] == "blocked"]}


PLAIN = front.NAMES | markets.NAMES | OWN | {"sync", "desks", "fund", "ship", "next", "trade", "versus", "outcome", "tech", "factors", "ffactors", "fgrid", "brokers", "supply", "boats", "tape", "fundstock", "boat", "xray", "combine", "portfolio", "alerts", "brief", "manager", "ideas", "crowd", "compliance", "starter", "saved", "smart", "overlap", "map", "candor", "longterm", "page", "names", "ask", "stock", "sector", "graduation", "drivers", "driver", "sectors", "flow", "method", "blockers"}
HOSTS = re.compile(r"(127\.0\.0\.1|localhost|\[::1\]|[a-z0-9-]+\.[a-z0-9-]+\.ts\.net)(:\d+)?$", re.I)      # this PC, and its private Tailscale name
ASSETS = {"app.js": "text/javascript", "keep.js": "text/javascript", "deep.js": "text/javascript", "deep.css": "text/css", "desk.js": "text/javascript", "desk.css": "text/css", "term.js": "text/javascript", "supply.js": "text/javascript", "pm.js": "text/javascript", "update.js": "text/javascript", "own.js": "text/javascript", "home.js": "text/javascript", "books.js": "text/javascript", "pm.css": "text/css", "term.css": "text/css", "calm.css": "text/css", "phone.css": "text/css",
          "insight.css": "text/css", "insight.js": "text/javascript", "india.js": "text/javascript", "india.css": "text/css", "case.css": "text/css", "case.js": "text/javascript", "times.js": "text/javascript", "ahead.js": "text/javascript",
          "quant.js": "text/javascript", "quant.css": "text/css", "desks.js": "text/javascript", "assume.js": "text/javascript", "reveal.js": "text/javascript", "ipo.js": "text/javascript", "ranks.js": "text/javascript", "ranks.css": "text/css", "trades.js": "text/javascript", "trades.css": "text/css", "span.js": "text/javascript", "span.css": "text/css", "guide.css": "text/css", "guide.js": "text/javascript"}
FONTS = ("fraunces", "plus-jakarta-sans", "ibm-plex-mono-400", "ibm-plex-mono-500", "ibm-plex-sans", "overpass", "overpass-mono")
VENDOR = {"alpine-3.14.9.min.js": "text/javascript", "app.webmanifest": "application/manifest+json", **{f"icon-{s}.png": "image/png" for s in (180, 192, 512)}, **{f"{n}-{s}.woff2": "font/woff2" for n in FONTS for s in ("latin", "latin-ext")}}   # nothing else is served from disk


ZIPPED = {}


def packed(tag, b):
    """gzip, remembered for the files that do not change between requests."""
    if tag and tag in ZIPPED:
        return ZIPPED[tag]
    z = gzip.compress(b, 5, mtime=0)
    if tag:
        if len(ZIPPED) > 60:
            ZIPPED.clear()
        ZIPPED[tag] = z
    return z


KEPT = ledger.Ledger(ledger.Folder(ROOT / "data/ledger"), fresh=5)              # what is typed on this desk; the database itself stays read-only here
ME = "Desk owner"


def kept(what, ask):
    """Saving on the owner's own desk: no code is asked, because only this PC and the owner's private network reach this server."""
    if what == "sync":
        done = ROOT / "data/ledger/status.json"
        if not KEPT.store.root.exists() or time.time() - (done.stat().st_mtime if done.exists() else 0) < 20:
            return 200, {"say": "The copy was made a moment ago."}
        subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "scripts/ledger_sync.py"), "run"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return 200, {"say": "Copying between this PC and the online store. It takes about 20 seconds."}
    return ledger.answer(KEPT, what, ask, ME, "admin", "desk on this PC")


class H(BaseHTTPRequestHandler):
    # Known limit: under heavy parallel loopback load this PC drops part of large replies. Bare sockets with none of this code lose them too (2026-12-19), so it is not a server fault; pages retry.
    protocol_version = "HTTP/1.1"   # keep-alive + Content-Length: large replies were reset when the socket closed right after the write (Windows)
    def _send(self, code, body, ctype="application/json", keep=None):
        b = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        tag = f'"{zlib.crc32(b):x}-{len(b)}"' if keep else None                    # pages and scripts: asked again every time, sent again only when they changed; fonts and icons are kept a month
        if tag and self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        text = not ctype.startswith(("font/", "image/"))
        if text and len(b) > 1400 and "gzip" in (self.headers.get("Accept-Encoding") or ""):      # a phone gets about a sixth of the bytes
            b = packed(tag, b)
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if text else ""))
        self.send_header("Cache-Control", keep or "no-store")
        if tag:
            self.send_header("ETag", tag)
        if text:
            self.send_header("Vary", "Accept-Encoding")
        if b[:2] == b"\x1f\x8b":
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        """Only for saving what is typed, and only from our own page: another site cannot send JSON here without the browser saying where it comes from."""
        try:
            n, host, origin = int(self.headers.get("Content-Length") or 0), self.headers.get("Host") or "", self.headers.get("Origin")
            body = self.rfile.read(n) if 0 < n <= 400_000 else b""                   # read first: an answer with the question still unread cuts the connection
            if not HOSTS.match(host) or not origin or urlparse(origin).netloc != host or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin" or self.headers.get("Content-Type") != "application/json":
                self.close_connection = True
                return self._send(403, {"error": "Open the dashboard itself."})
            if not self.path.startswith("/api/ledger/") or not 0 < n <= 400_000:
                self.close_connection = True
                return self._send(404 if n <= 400_000 else 413, {"error": "Not found." if n <= 400_000 else "This is too large to save."})
            try:
                ask = json.loads(body)
            except ValueError:
                ask = None
            return self._send(*(kept(self.path[12:], ask) if isinstance(ask, dict) else (400, {"error": "Nothing to save."})))
        except ConnectionError:
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            return self._send(500, {"error": "The desk could not write to its disk. The change stays in this browser and is tried again."})

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        try:
            if not HOSTS.match(self.headers.get("Host") or "localhost"):      # another site can point its own name at this PC; only our names are answered
                return self._send(403, b"This address is not served here.", "text/plain")
            if u.path.startswith("/api/") and self.headers.get("Sec-Fetch-Site") == "cross-site":      # another website must not make this page search or fetch for it
                return self._send(403, {"error": "Open the dashboard itself."})
            if u.path in ("/", "/index.html", "/classic"):                          # one site; the sign pages of 24 Dec 2026 were rejected and are linked from nowhere
                return self._send(200, (HERE / "index.html").read_bytes(), "text/html", "no-cache")
            if u.path in ("/advanced", "/advanced.html"):
                return self._send(200, (HERE / "advanced.html").read_bytes(), "text/html")
            if u.path.startswith("/assets/") and u.path[8:] in ASSETS:
                return self._send(200, (HERE / u.path[8:]).read_bytes(), ASSETS[u.path[8:]], "no-cache")
            if u.path.startswith("/vendor/") and u.path[8:] in VENDOR:
                return self._send(200, (HERE / "vendor" / u.path[8:]).read_bytes(), VENDOR[u.path[8:]], "public, max-age=2592000")
            if u.path.startswith("/api/plain/") and u.path[11:] in PLAIN:
                return self._send(*plain_hot(u.path[11:], u.query))
            if u.path.startswith("/api/sheet/") and u.path[11:].removesuffix(".csv") in markets.SHEETS:
                return self._send(*sheet(u.path[11:].removesuffix(".csv"), qs))
            if u.path == "/api/search":
                return self._send(*lib_search(qs))
            if u.path == "/api/csv":
                n = qs.get("name", [None])[0]
                return self._send(200, csv_files() if n is None else read_csv(n))
            if u.path.startswith("/api/"):
                name = u.path[5:]
                if name not in Q:
                    return self._send(404, {"error": f"unknown view {name}"})
                isin = qs.get("isin", [None])[0]
                if Q[name][1] and not isin:
                    return self._send(400, {"error": "isin required"})
                return self._send(200, query(name, isin))
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(404, {"error": f"not found: {e}"})
        except ConnectionError:                              # the reader closed the page; nobody is left to answer
            self.close_connection = True
        except Exception as e:                               # any other fault gets an answer too, and its traceback goes to outputs/dashboard_stderr.log
            traceback.print_exc()
            return self._send(500, {"error": f"db: {e}" if isinstance(e, sqlite3.Error) else f"{type(e).__name__}: {e}", "path": u.path})

    def log_message(self, *a):
        pass


def _selftest(full=True):
    import contextlib, io, urllib.error, urllib.request
    srv, good = ExclusiveServer(("127.0.0.1", 0), H), globals()["query"]          # any fault in a view answers 500 with a reason, never a dropped connection
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        for head, code in (({}, 403), ({"Origin": "http://evil.example"}, 403), ({"Origin": f"http://127.0.0.1:{srv.server_port}", "Sec-Fetch-Site": "cross-site"}, 403), ({"Origin": f"http://127.0.0.1:{srv.server_port}"}, 404)):
            try:                                                                   # nothing is saved for another site, and nothing but the store takes a POST
                urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/plain/page", b"{}", {"Content-Type": "application/json", **head}), timeout=10)
                raise AssertionError("a foreign POST was answered")
            except urllib.error.HTTPError as e:
                assert e.code == code, (head, e.code)
        globals()["query"] = lambda *a: 1 / 0
        with contextlib.redirect_stderr(io.StringIO()) as log:
            urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/api/rules", timeout=10)
        raise AssertionError("a broken view answered 200")
    except urllib.error.HTTPError as e:
        assert e.code == 500 and json.loads(e.read())["path"] == "/api/rules" and "ZeroDivisionError" in log.getvalue()
    finally:
        globals()["query"] = good
        srv.shutdown(); srv.server_close()
    w = waiting("# T\n- [ ] (a) Do `x`\n  run `y`\n\n- [x] (b) done\n  hidden\n", '{"title":"L","status":"open","not_before":"2030-01-01T00:00:00+05:30"}\n{"title":"S","status":"blocked"}', "2029-01-01")
    assert w == {"yours": [{"title": "Do `x`", "lines": ["run `y`"]}], "later": [{"on": "2030-01-01", "title": "L"}], "source": [{"title": "S"}]}, w
    for name, (sql, takes) in Q.items():   # every whitelisted query must run against the live schema
        query(name, "INE053A01029" if takes else None)
    try:
        read_csv("../data/research.db"); raise AssertionError("path escape allowed")
    except KeyError:
        pass
    assert lib_search({"q": ["x"]})[0] == 400 and lib_search({"q": ["abc"], "as_of": ["2026-1-1"]})[0] == 400
    assert lib_search({"q": ["abc"], "sym": ["a b"]})[0] == 400 and lib_search({"q": ["abc"], "kind": ["x"]})[0] == 400
    assert lib_search({"q": ['"; DROP TABLE doc; --']})[0] in (200, 503)      # quoted as words, never executed as SQL
    today._selftest()
    assert all((HERE / "vendor" / f).is_file() for f in VENDOR) and plain("page", {})[1]["hero"]["title"] and len(plain("names", {})[1]) > 400
    assert plain("stock", {"isin": ["x' OR 1"]})[0] == 400
    if full:
        assert plain("stock", {"isin": ["INE009A01021"]})[1]["symbol"] == "INFY" and plain("sector", {"key": ["banks"]})[1]["links"] and plain("driver", {"key": ["brent"], "move": ["10"]})[1]["sectors"]
    assert plain("driver", {"key": ["brent"], "move": ["abc"]})[0] == 400 and all((HERE / f).is_file() for f in ASSETS)
    assert plain("f_names", {})[1]["found"] and not plain("f_what", {"isin": ["x' OR 1"]})[1]["found"] and plain("f_day", {"f": ["nobody"]})[0] == 404
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    if full:
        explore._selftest(con)
        views._selftest(con)
        overlap._selftest(con)
        smart._selftest(con)
        desk._selftest(con)
        boat._selftest(con)
        __import__("model")._selftest(con)
        __import__("macro")._selftest(con)
        markets._selftest()
        supply._selftest(con)
        for m in (front, front.R, front.W, front.H, front.F, front.X, front.X.I):
            m._selftest(con)
        assert sheet("stocks", {})[0] == 200 and sheet("history", {"key": ["x:Nifty 50"]})[1].startswith("\ufeffDate,Nifty 50".encode()) and sheet("history", {"key": ["a'b"]})[0] == 400 and plain("comove", {"key": ["m:NOPE;"]})[0] == 400
        assert plain("boat", {"key": ["s-x' OR 1"]})[0] == 400 and plain("combine", {"keys": ["h-ppfas"]})[0] == 400 and plain("fundstock", {"isin": ["x"]})[0] == 400
        assert plain("portfolio", {"p": ["INE009A01021:3"], "rupee": ["99"]})[0] == 400 and plain("portfolio", {"p": ["x"]})[0] == 400 and plain("portfolio", {"p": ["INE009A01021:3"], "crude": ["abc"]})[0] == 400 and plain("brief", {"kind": ["../x"]})[0] == 400
    try:
        con.execute("CREATE TABLE x (a)"); raise AssertionError("db writable")
    except sqlite3.OperationalError:
        pass


def warm_loop():
    """Every ten minutes, and at once when new portfolios were loaded: if the data behind the slow figures moved, have prepare.py redo them, then swap them in."""
    quiet = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    while True:
        seen = SYNC.stat().st_mtime_ns if SYNC.exists() else 0
        try:
            con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=30)
            try:
                if not all([boat.load(con), desk.load(con)]):
                    with (HERE.parent / "outputs/dashboard_stderr.log").open("a", encoding="utf-8") as err:
                        subprocess.run([sys.executable, "-X", "utf8", str(HERE / "prepare.py")], cwd=HERE.parent, creationflags=quiet, stdout=subprocess.DEVNULL, stderr=err, timeout=900)
                    boat.load(con), desk.load(con)
                    HOT.clear()
                markets.warm(con)
            finally:
                con.close()
        except Exception:                                # a busy database only means the first reader waits a little
            traceback.print_exc()
        for _ in range(60):
            time.sleep(10)
            if SYNC.exists() and SYNC.stat().st_mtime_ns != seen:
                break


# ---------- answers kept for a moment ----------
HOT, HOTL, AGE = {}, threading.Lock(), {"page": 30, "pulse": 20, "alerts": 60, "fnews": 60, "sync": 0, "f_guide": 0, "f_ask": 0, "f_day": 60, "f_news": 60, "f_macro": 60}      # seconds an answer counts as new; others 120
LIVE = {"board", "chart", "find", "wire", "talk", "lookup", "comove", "world", "heat"}                        # markets.py keeps its own


def plain_hot(name, query):
    """The same question again gets the last answer at once; when it is no longer new, a fresh one is worked out behind it. Nothing older than ten minutes is shown."""
    ttl = AGE.get(name, 120)
    if not ttl or name in LIVE or len(query) > 8000:
        return plain(name, parse_qs(query))
    k, now = (name, query), time.time()
    hit = HOT.get(k)

    def work():
        code, out = plain(name, parse_qs(query))
        body = json.dumps(out, default=str).encode()
        if code == 200:
            with HOTL:
                if len(HOT) > 400:
                    for q in sorted(HOT, key=lambda q: HOT[q][0])[:200]:
                        HOT.pop(q, None)
                HOT[k] = [time.time(), body, False]
        return code, body
    if hit and now - hit[0] < ttl:
        return 200, hit[1]
    if hit and now - hit[0] < (150 if name in ("page", "pulse") else 600):      # the front page prints its own time, so it may lag less
        with HOTL:
            go, hit[2] = not hit[2], True
        if go:
            def later():
                try:
                    work()
                except Exception:
                    hit[2] = False
                    traceback.print_exc()
            threading.Thread(target=later, daemon=True).start()
        return 200, hit[1]
    return work()


class ExclusiveServer(ThreadingHTTPServer):
    request_queue_size = 128         # the default of 5 refuses connections when a page opens many requests at once
    allow_reuse_address = False      # on Windows SO_REUSEADDR lets a second server bind an occupied port silently

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):      # a closed browser tab is not a fault
            super().handle_error(request, client_address)


if __name__ == "__main__":
    if not DB.exists():
        sys.exit("data/research.db missing: run python scripts/init_db.py first")
    if sys.argv[1:] == ["check"]:                        # the engine checks read years of prices: run them with the other self-tests, not at start
        _selftest(full=False)
        sys.exit(0)
    want = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8765
    for port in range(want, want + 10):                 # port taken by something else -> next free one
        try:
            srv = ExclusiveServer(("127.0.0.1", port), H)
            break
        except OSError:
            continue
    else:
        sys.exit(f"no free port in {want}-{want + 9}")
    url = f"http://127.0.0.1:{port}"
    (DB.parent / "dashboard_url.txt").write_text(url, encoding="utf-8")   # watchdog and launcher read the live URL here
    print(f"dashboard (read-only): {url}", flush=True)
    def check():                                         # the port opens first: this took 40 s on a cold start, and the watchdog started a second copy meanwhile
        quiet = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with (HERE.parent / "outputs/dashboard_stderr.log").open("a", encoding="utf-8") as err:      # in a process of its own, so that it does not slow the first pages
            bad = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "server.py"), "check"], cwd=HERE.parent, creationflags=quiet, stdout=subprocess.DEVNULL, stderr=err).returncode
        if bad:
            os._exit(1)                                  # a server that fails its own check does not stay up
    threading.Thread(target=check, daemon=True).start()
    def warm():                                          # the first look at a driver reads years of prices; do it before anyone asks
        time.sleep(4)                                    # the reader who is already waiting goes first
        try:
            plain_hot("page", "")
        except Exception as e:
            print(f"warm-up page: {e}", file=sys.stderr)
        try:
            plain_hot("f_macro", "f=" + front.HOME)      # page 1 reads a week of headlines once
        except Exception as e:
            print(f"warm-up page 1: {e}", file=sys.stderr)
        for k in ("brent", "inr_usd"):
            try:
                plain("driver", {"key": [k]})
            except Exception as e:
                print(f"warm-up {k}: {e}", file=sys.stderr)
    threading.Thread(target=warm_loop, daemon=True).start()
    threading.Thread(target=warm, daemon=True).start()
    sys.setswitchinterval(0.001)                         # the warm-up is heavy Python: let a waiting page in between
    srv.serve_forever()
