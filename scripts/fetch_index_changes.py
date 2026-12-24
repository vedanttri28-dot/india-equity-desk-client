"""NIFTY 500 membership history from NSE Indices press releases (T017; SPEC build step 1, survivorship).

Source: NSE press-release listing (api/press-release-cms20, category NSE INDICES), one call per quarter since 2019, and the
PDF attached to each index notice (replacements, semi-annual reviews, ad hoc changes after mergers/demergers/suspensions).
Raw: data/raw/index_changes/<yyyy-mm>/<file>.pdf + listing.json (append-only by attachment URL) + manifest.json (bytes, sha256).
Parsed: one row per (effective_date, symbol, action) for the 'Nifty 500' section only -> data/processed/index_changes_nifty500.json.
announced_at = the notice's listing date (date only, NSE gives no time) -> 23:59 IST that day, conservative.
Membership is rebuilt BACKWARD from the dated snapshot (universe list 2026-12-15): members(D) = today - included_after(D) + excluded_after(D).
Never inferred: a notice whose PDF has no parsable Nifty 500 section contributes nothing and is listed under 'unparsed'.
Usage: python scripts/fetch_index_changes.py fetch | parse | build <snapshot_date>
"""
import hashlib, json, re, sqlite3, sys, time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
RAW = ROOT / "data/raw/index_changes"
OUT = ROOT / "data/processed/index_changes_nifty500.json"
SECTION = re.compile(r"^\s*(?:\d+|[A-Za-z])\s*[).]\s*nifty\s*500\s*$", re.I | re.M)      # 1) / A) / b) / c. Nifty 500
NEXT_SECTION = re.compile(r"^\s*(?:\d+|[A-Za-z])\s*\)\s*\S", re.M)
WEF = re.compile(r"w\.?\s*e\.?\s*f\.?\s*([A-Z][a-z]+\s+\d{1,2},?\s*\d{4})|effective\s+(?:from|on)\s+([A-Z][a-z]+\s+\d{1,2},?\s*\d{4})")   # dates may wrap lines
SKIP = re.compile(r"fixed income|g-?sec|debt|bond|sdl|bharat bond|t-?bill|target maturity", re.I)


def quarters():
    y, m = 2019, 1
    while (y, m) <= (date.today().year, date.today().month):
        end = {1: "31-03", 4: "30-06", 7: "30-09", 10: "31-12"}[m]
        yield f"01-{m:02d}-{y}", f"{end}-{y}"
        m += 3
        if m > 12:
            y, m = y + 1, 1


def fetch():
    from fetch_quarterly import session
    RAW.mkdir(parents=True, exist_ok=True)
    lp, mp = RAW / "listing.json", RAW / "manifest.json"
    listing = {x["url"]: x for x in json.loads(lp.read_text(encoding="utf-8"))} if lp.exists() else {}
    manifest = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    s = session()
    for a, b in quarters():
        try:
            j = s.get(f"https://www.nseindia.com/api/press-release-cms20?fromDate={a}&toDate={b}", timeout=60).json()
        except Exception as e:                                       # throttled: next run resumes (listing is append-only)
            print("listing failed", a, type(e).__name__); time.sleep(20); s = session(); continue
        for x in (y["content"] for y in j):
            body = re.sub(r"<[^>]+>|&nbsp;", " ", x.get("body") or "").strip()
            att = (x.get("field_file_attachement") or {}).get("url")
            if (x.get("title") or "").upper() != "NSE INDICES" or not att or SKIP.search(body) or not re.search(r"replace|inclusion|exclusion|change|review|reconstitut", body, re.I):
                continue
            listing.setdefault(att, {"url": att, "listed_on": x["field_date"], "subject": body, "first_seen": datetime.now().isoformat(timespec="seconds")})
        time.sleep(1)
    lp.write_text(json.dumps(list(listing.values()), indent=1), encoding="utf-8")
    new = 0
    for u, x in listing.items():
        if u in manifest:
            continue
        d = datetime.strptime(x["listed_on"], "%d-%b-%Y")
        f = RAW / d.strftime("%Y-%m") / re.sub(r"[^\w.,-]+", "_", u.rsplit("/", 1)[1])
        try:
            r = s.get(u, timeout=60)
        except Exception as e:
            print("pdf failed", u, type(e).__name__); time.sleep(10); continue
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            print("not a pdf", r.status_code, u); continue
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(r.content)
        manifest[u] = {"file": str(f.relative_to(ROOT)).replace("\\", "/"), "bytes": len(r.content), "sha256": hashlib.sha256(r.content).hexdigest(),
                       "fetched_at": datetime.now().isoformat(timespec="seconds")}
        new += 1; time.sleep(1)
        if new % 20 == 0:
            mp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    mp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"notices {len(listing)}, pdfs {len(manifest)} (+{new})")


def section_rows(text):
    """[(action, company, symbol)] from every 'n) Nifty 500' section; action from the nearest preceding excluded/included line."""
    out = []
    for m in SECTION.finditer(text):
        nxt = NEXT_SECTION.search(text, m.end())
        block = text[m.end(): nxt.start() if nxt else len(text)]
        action = None
        for line in block.splitlines():
            low = line.lower()
            if "being excluded" in low or "exclusion" in low:
                action = "exclude"; continue
            if "being included" in low or "inclusion" in low:
                action = "include"; continue
            mm = re.match(r"^\s*\d+\s+(.+?)\s+([A-Z0-9&\-]{2,20})\s*$", line)
            if action and mm and mm.group(2) != "Symbol":
                out.append((action, mm.group(1).strip(), mm.group(2)))
    # table layout (2024+): '1 Nifty 500' then rows 'Company SYMBOL Exclusion|Inclusion'; 'revoked' rows cancel an earlier
    # announcement and are skipped (under set semantics the stale announced row is harmless: see members_backward)
    for m in TABLE_SECTION.finditer(text):
        nxt = re.compile(r"^\s*\d+\s+\S", re.M).search(text, m.end())
        for line in text[m.end(): nxt.start() if nxt else len(text)].splitlines():
            mm = re.match(r"^\s*(.+?)\*?\s+([A-Z0-9&\-]{2,20})\s+(Exclusion|Inclusion)\s*$", line)
            if mm:
                out.append(("exclude" if mm.group(3) == "Exclusion" else "include", mm.group(1).strip().rstrip("*"), mm.group(2)))
    return out


TABLE_SECTION = re.compile(r"^\s*\d+\s+nifty\s*500\s*$", re.I | re.M)


def parse():
    import pdfplumber
    listing = {x["url"]: x for x in json.loads((RAW / "listing.json").read_text(encoding="utf-8"))}
    manifest = json.loads((RAW / "manifest.json").read_text(encoding="utf-8"))
    rows, unparsed, no_section = [], [], 0
    for u, m in manifest.items():
        x = listing[u]
        with pdfplumber.open(ROOT / m["file"]) as p:
            text = "\n".join(pg.extract_text() or "" for pg in p.pages)
        w = WEF.search(x["subject"]) or WEF.search(text)
        sec = section_rows(text)
        if not (SECTION.search(text) or TABLE_SECTION.search(text)):
            no_section += 1; continue
        if not w or not sec:
            unparsed.append({"url": u, "subject": x["subject"], "why": "no effective date" if not w else "Nifty 500 section without rows"}); continue
        eff = datetime.strptime(" ".join(re.sub(",", " ", w.group(1) or w.group(2)).split()), "%B %d %Y").date().isoformat()
        ann = datetime.strptime(x["listed_on"], "%d-%b-%Y").date().isoformat()
        rows += [{"effective_date": eff, "announced_at": f"{ann}T23:59:00+05:30", "action": a, "company": c, "symbol": s, "source_url": u,
                  "file": m["file"]} for a, c, s in sec]
    OUT.write_text(json.dumps({"built_at": datetime.now().isoformat(timespec="seconds"), "rows": rows, "unparsed": unparsed}, indent=1), encoding="utf-8")
    print(f"notices with a Nifty 500 section: {len({r['source_url'] for r in rows}) + len(unparsed)}; rows {len(rows)}; unparsed {len(unparsed)}; notices without the section {no_section}")
    return rows, unparsed


def members_backward(today, changes, d):
    """Members on date d (after close of d's previous session) from today's list and dated changes; effective_date > d is undone."""
    m = set(today)
    for r in sorted(changes, key=lambda r: r["effective_date"], reverse=True):
        if r["effective_date"] <= d:
            break
        (m.discard if r["action"] == "include" else m.add)(r["symbol"])
    return m


def _selftest():
    t = "1) Nifty 50\nThe following companies are being excluded:\n1 X Ltd. XX\n2) Nifty 500\nThe following companies are being excluded:\nSr. No. Company Name Symbol\n1 Old Co Ltd. OLDCO\nThe following companies are being included:\n1 New & Co. Ltd. NEW&CO\n2 B-Two Ltd. B-TWO\n3) Nifty Midcap 150\n1 Y Ltd. YY\n"
    t2 = "A) NIFTY 500\nThe following companies are being excluded:\n1 Z Ltd. ZZ\nB) NIFTY Midcap 150\n1 Q Ltd. QQ\n"
    assert section_rows(t2) == [("exclude", "Z Ltd.", "ZZ")], section_rows(t2)
    assert WEF.search("effective from\nMarch 31,\n2022 (close").group(2).split() == ["March", "31,", "2022"]
    t3 = "Sr. Index Name Security Name Symbol Remarks\n1 Nifty 500\nPrism Johnson Ltd. PRSMJOHNSN Exclusion\nVodafone Idea Ltd. IDEA Exclusion revoked\n2 Nifty Midcap 150\nCentral Bank of India CENTRALBK Inclusion revoked\n"
    assert section_rows(t3) == [("exclude", "Prism Johnson Ltd.", "PRSMJOHNSN")], section_rows(t3)
    assert section_rows(t) == [("exclude", "Old Co Ltd.", "OLDCO"), ("include", "New & Co. Ltd.", "NEW&CO"), ("include", "B-Two Ltd.", "B-TWO")], section_rows(t)
    ch = [{"effective_date": "2024-03-28", "action": "include", "symbol": "NEW"}, {"effective_date": "2024-03-28", "action": "exclude", "symbol": "OLD"}]
    assert members_backward({"NEW", "A"}, ch, "2024-03-27") == {"OLD", "A"} and members_backward({"NEW", "A"}, ch, "2024-03-28") == {"NEW", "A"}
    m = sqlite3.connect(":memory:")
    m.executescript("CREATE TABLE index_membership (symbol, isin); CREATE TABLE former_member (symbol, isin); INSERT INTO index_membership VALUES ('OLD', NULL), ('NOW', 'I1'), ('LOST', NULL); INSERT INTO former_member VALUES ('OLD', 'I9'), ('LOST', NULL), ('NOW', 'X')")
    fill_former(m)
    assert dict(m.execute("SELECT * FROM index_membership")) == {"OLD": "I9", "NOW": "I1", "LOST": None}


def canonical_map():
    """old symbol -> latest symbol, following chains (HITACHIHOM -> JCHAC -> BOSCH-HCIL), from NSE's symbolchange.csv."""
    import csv
    f = sorted((ROOT / "data/raw/universe/symbol_change").glob("symbolchange_*.csv"))[-1]
    step = {}
    with f.open(encoding="utf-8", errors="replace") as fh:
        for r in csv.reader(fh):
            if len(r) >= 3 and r[1].strip() and r[1].strip() != "OLD SYMBOL":
                step[r[1].strip()] = r[2].strip()
    def canon(s, seen=()):
        return canon(step[s], seen + (s,)) if s in step and s not in seen else s
    return canon


def build(snapshot):
    """Rebuild membership at each effective date; report the 500-count check and symbols that never resolve (renames)."""
    canon = canonical_map()
    rows = [dict(r, symbol=canon(r["symbol"])) for r in json.loads(OUT.read_text(encoding="utf-8"))["rows"]
            if r["effective_date"] <= snapshot]           # changes effective after the snapshot are not in today's list yet
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    today = {a for (a,) in con.execute("SELECT a.alias FROM entity_alias a JOIN entity e ON e.isin = a.isin WHERE a.alias_type = 'nse_symbol' AND e.isin LIKE 'IN%'")}
    lst = ROOT / f"data/raw/universe/ind_nifty500list_{snapshot}.csv"
    if lst.exists():
        import csv
        today = {r["Symbol"].strip() for r in csv.DictReader(lst.open(encoding="utf-8"))}
    dates = sorted({r["effective_date"] for r in rows})
    checks = []
    for d in dates:
        before = members_backward(today, rows, date.fromordinal(date.fromisoformat(d).toordinal() - 1).isoformat())
        checks.append((d, len(before)))
    incl = [r for r in rows if r["action"] == "include"]
    excl = [r for r in rows if r["action"] == "exclude"]
    print(f"changes {len(rows)} ({len(incl)} in, {len(excl)} out) over {len(dates)} effective dates {dates[0] if dates else '-'} .. {dates[-1] if dates else '-'}")
    print("members before each effective date (should be 500):", [c for c in checks if c[1] != 500][:20] or "all 500")
    print("today's list size", len(today))
    # membership intervals: a symbol is a member from an effective date (or the start of coverage) to the day before it leaves
    start = "2019-01-01"                                  # first parsed review is Sep 2019; Jan-Sep 2019 assumes no change (stated)
    bounds = [start] + dates + [date.fromordinal(date.fromisoformat(snapshot).toordinal() + 1).isoformat()]
    spans = {}
    for a, b in zip(bounds, bounds[1:]):
        for s in members_backward(today, rows, a if a != start else date.fromordinal(date.fromisoformat(dates[0]).toordinal() - 1).isoformat()):
            last = spans.setdefault(s, [])
            if last and last[-1][1] == a:
                last[-1][1] = b
            else:
                last.append([a, b])
    iv = [(s, a, date.fromordinal(date.fromisoformat(b).toordinal() - 1).isoformat()) for s, v in sorted(spans.items()) for a, b in v]
    (ROOT / "data/processed/nifty500_membership.json").write_text(json.dumps(
        {"built_at": datetime.now().isoformat(timespec="seconds"), "snapshot": snapshot, "coverage_start": start,
         "method": "backward from the dated NSE list; NSE Indices notices ('Nifty 500' sections), symbols mapped through NSE symbolchange.csv",
         "worst_count_error": max(abs(c[1] - 500) for c in checks) if checks else None,
         "intervals": [{"symbol": s, "from": a, "to": b} for s, a, b in iv]}, indent=0), encoding="utf-8")
    print(f"intervals {len(iv)} for {len(spans)} symbols -> data/processed/nifty500_membership.json")
    return checks


def load(con):
    """index_membership rows from data/processed/nifty500_membership.json (idempotent: replaces this index's rows)."""
    f = ROOT / "data/processed/nifty500_membership.json"
    if not f.exists():
        return 0
    j = json.loads(f.read_text(encoding="utf-8"))
    isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    con.execute("DELETE FROM index_membership WHERE index_name = 'NIFTY 500'")
    con.executemany("""INSERT INTO index_membership (index_name, symbol, isin, from_date, to_date, source, verification)
                       VALUES ('NIFTY 500', ?, ?, ?, ?, ?, 'inferred')""",
                    [(r["symbol"], isin.get(r["symbol"]), r["from"], r["to"],
                      f"NSE Indices notices, backward from the {j['snapshot']} list; worst count error {j['worst_count_error']}") for r in j["intervals"]])
    fill_former(con)
    con.commit()
    return len(j["intervals"])


def fill_former(con):
    """Names that left the index are not in entity_alias; their ISIN is in former_member. Without this every reload drops them from point-in-time tests."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'former_member'").fetchone():
        con.execute("""UPDATE index_membership SET isin = (SELECT isin FROM former_member f WHERE f.symbol = index_membership.symbol)
                       WHERE isin IS NULL AND symbol IN (SELECT symbol FROM former_member WHERE isin IS NOT NULL)""")


if __name__ == "__main__":
    _selftest()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if cmd == "fetch":
        fetch()
    elif cmd == "parse":
        parse()
    elif cmd == "build":
        build(sys.argv[2] if len(sys.argv) > 2 else "2026-12-15")
    elif cmd == "refresh":        # weekly (worker 'membership'): membership is known only up to the newest saved list
        import requests
        d = sys.argv[2]
        lst = ROOT / f"data/raw/universe/ind_nifty500list_{d}.csv"
        if not lst.exists():
            r = requests.get("https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv", timeout=60,
                             headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"})
            r.raise_for_status()
            n = sum(1 for _ in r.text.strip().splitlines()) - 1
            assert n == 500 and r.text.startswith("Company Name"), f"unexpected list ({n} rows)"
            lst.write_bytes(r.content)
        fetch(); parse(); build(d)
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
        print("index_membership rows", load(con), "known through", d)
    elif cmd == "load":
        con = sqlite3.connect(ROOT / "data/research.db", timeout=60)
        con.executescript((ROOT / "scripts/schema.sql").read_text(encoding="utf-8"))
        print("index_membership rows", load(con))
