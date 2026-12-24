"""Official benchmarks, published returns, index weights and manager roles for every equity and hybrid mutual fund scheme.

  python scripts/fund_benchmarks.py snapshot     copy the public-disclosure files from the operator's fund-house folder (gzip + sha256)
  python scripts/fund_benchmarks.py load         rebuild the tables from every snapshot, oldest first
  python scripts/fund_benchmarks.py refresh      both, only when a source file changed (called by fund_positions.py refresh)
  python scripts/fund_benchmarks.py selftest

What it holds
  scheme_official      AMFI's scheme performance page: first-tier benchmark, category, fund size, 1/3/5/10-year returns of scheme and benchmark
  scheme_benchmark     the benchmark each scheme is measured against, broken into indices whose weights we hold, and how good that yardstick is
  index_weight         month-end index weights: read from index funds and ETFs that track the index, or built from the index's own published rule
  fund_manager_role    who runs which scheme, since when, sole or joint

kind of a benchmark: exact (the index itself), near (its twin from the other exchange), equity leg (the share part of a stock-and-bond
benchmark), stand-in (weights not published anywhere we can read: the Nifty 500 is shown and a gap to it is not a verdict).
Parsing rules follow the operator's own site (benchmarks.py). Never copied: client contacts, call logs, House Q ratings, targets, notes.
Point in time: everything counts as public from the day we first copied it. Descriptive only; no test reads these tables.
"""
import csv
import gzip
import hashlib
import html
import io
import json
import re
import shutil
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fund_managers as FM
import fund_positions as FP

RAW = FM.ROOT / "data" / "raw" / "fund_benchmarks_source"
LISTS = FM.ROOT / "data" / "raw" / "universe" / "index_lists"
STAND_IN = "NIFTY 500"
ASSETS = ("amfi_performance.csv", "amfi_month_end.csv", "index_weights.csv", "index_sources.csv", "company_names.csv", "universe.csv", "official_managers.csv", "manager_history.csv")
PER_HOUSE = ("filed_benchmarks.json", "fund_managers.csv", "amfi_roster.csv")

SCHEMA = """
CREATE TABLE IF NOT EXISTS scheme_official (as_of TEXT NOT NULL, house TEXT NOT NULL, scheme TEXT NOT NULL, fund TEXT, category TEXT, benchmark TEXT, aum_cr REAL,
  ret_1y REAL, direct_1y REAL, bench_1y REAL, ret_3y REAL, direct_3y REAL, bench_3y REAL, ret_5y REAL, direct_5y REAL, bench_5y REAL, ret_10y REAL, direct_10y REAL, bench_10y REAL,
  source TEXT, announced_at TEXT, verification TEXT NOT NULL, PRIMARY KEY (as_of, house, scheme));
CREATE TABLE IF NOT EXISTS scheme_benchmark (house TEXT NOT NULL, scheme TEXT NOT NULL, name TEXT, legs TEXT NOT NULL, kind TEXT NOT NULL, note TEXT, source TEXT,
  category TEXT, official_scheme TEXT, announced_at TEXT, verification TEXT NOT NULL, PRIMARY KEY (house, scheme));
CREATE TABLE IF NOT EXISTS index_weight (index_name TEXT NOT NULL, period TEXT NOT NULL, isin TEXT NOT NULL, company TEXT, weight_pct REAL NOT NULL, basis TEXT NOT NULL,
  source TEXT, announced_at TEXT, verification TEXT NOT NULL, PRIMARY KEY (index_name, period, isin)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fund_manager_role (house TEXT NOT NULL, fund TEXT NOT NULL, manager TEXT NOT NULL, role TEXT, since TEXT, joint INTEGER, first_month TEXT, last_month TEXT,
  source TEXT, source_url TEXT, announced_at TEXT, verification TEXT NOT NULL, PRIMARY KEY (house, fund, manager));
"""

# every spelling (letters and digits only) -> the name the index carries here
NAMES = {
    "NIFTY 50": "nifty50 niftyfifty nse50 cnxnifty", "NIFTY NEXT 50": "niftynext50 niftyjunior", "NIFTY 100": "nifty100", "NIFTY 200": "nifty200",
    "NIFTY 500": "nifty500 cnx500", "NIFTY LargeMidcap 250": "niftylargemidcap250 niftylargeandmidcap250", "Nifty Midcap 150": "niftymidcap150", "Nifty Midcap 100": "niftymidcap100",
    "NIFTY MIDCAP 50": "niftymidcap50", "Nifty Smallcap 250": "niftysmallcap250 niftysmallcap100", "NIFTY SMALLCAP 50": "niftysmallcap50", "Nifty MidSmallcap 400": "niftymidsmallcap400 niftymidsmall400",
    "Nifty Total Market": "niftytotalmarket", "Nifty 500 Multicap 50:25:25": "nifty500multicap502525 niftymulticap502525", "S&P Bse Sensex": "bsesensex sensex bse30", "S&P Bse 100": "bse100",
    "S&P Bse 200": "bse200", "S&P Bse 500": "bse500", "BSE 1000": "bse1000", "S&P BSE 150 MidCap": "bsemidcap150 bse150midcap", "S&P BSE 250 SmallCap": "bse250smallcap bsesmallcap250",
    "BSE 250 LargeMidCap": "bse250largemidcap bselargemidcap250", "NIFTY BANK": "niftybank banknifty bsebankex",
    "Nifty Financial Services": "niftyfinancialservices niftyfinancialservice niftyfinservice bsefinancialservices", "Nifty Private Bank": "niftyprivatebank", "Nifty PSU Bank": "niftypsubank",
    "NIFTY IT": "niftyit", "BSE Teck": "bseteck bsetech", "NIFTY AUTO": "niftyauto bseauto", "NIFTY PHARMA": "niftypharma", "Nifty Healthcare": "niftyhealthcare", "BSE Healthcare": "bsehealthcare",
    "NIFTY FMCG": "niftyfmcg", "NIFTY METAL": "niftymetal", "NIFTY ENERGY": "niftyenergy", "NIFTY REALTY": "niftyrealty", "NIFTY MEDIA": "niftymedia",
    "Nifty Infrastructure": "niftyinfrastructure niftyinfra", "BSE India Infrastructure": "bseindiainfrastructure", "Nifty India Consumption": "niftyindiaconsumption niftyconsumption",
    "Nifty India Manufacturing": "niftyindiamanufacturing bseindiamanufacturing", "Nifty MNC": "niftymnc", "Nifty Services Sector": "niftyservicessector niftyservicesector", "Nifty PSE": "niftypse",
    "BSE PSU": "bsepsu", "Nifty Commodities": "niftycommodities", "BSE Housing": "bsehousing niftyhousing", "Nifty India Defence": "niftyindiadefence", "Nifty Capital Markets": "niftycapitalmarkets",
    "BSE Select Business Groups": "bseselectbusinessgroups niftyconglomerate50", "BSE Quality": "bsequality", "Nifty 200 Quality 30": "nifty200quality30", "NIFTY100 ESG": "nifty100esg",
    "Nifty 500 Shariah": "nifty500shariah bse500shariah", "Nifty 100 Equal Weight": "nifty100equalweight nifty100equalweighted", "Nifty Dividend Opportunities 50": "niftydividendopportunities50",
    "NIFTY500 Value 50": "nifty500value50", "Nifty Transportation & Logistics": "niftytransportationandlogistics niftytransportationlogistics",
}
ALIAS = {a: name for name, s in NAMES.items() for a in s.split()}
NEAR = {"bsebankex": "BSE Bankex", "bseauto": "BSE Auto", "bseindiamanufacturing": "BSE India Manufacturing", "bse500shariah": "BSE 500 Shariah", "bsefinancialservices": "BSE Financial Services",
        "niftyhousing": "Nifty Housing", "niftyconglomerate50": "Nifty Conglomerate 50", "niftysmallcap100": "Nifty Smallcap 100"}
LOOSE = {"niftyhousing", "niftyconglomerate50", "niftysmallcap100"}          # twins that drift 1-6 points a year: no verdicts
BLENDS = ((r"^crisilhybrid(\d\d)(\d\d)", "S&P Bse 200", "crisil"), (r"^crisilshorttermdebthybrid(\d\d)(\d\d)", "S&P Bse 200", "crisil"), (r"^nifty50hybridcompositedebt(\d\d)(\d\d)", "NIFTY 50", "first"),
          (r"^(nifty|crisil)(50)?equitysavings", "NIFTY 50", .35), (r"^crisilbalancedfundaggressive", "S&P Bse 200", .65))
# weights put together from the index's own published rule: member list on niftyindices.com, free-float shares of the Nifty 500, a cap set at each half-yearly review
BUILT = {"Nifty Transportation & Logistics": {"list": "ind_niftytransportationandlogistics_list.csv", "cap": None,
                                              "rule": "members on 24 Dec 2026, weighted by free-float value. The factsheet speaks of a 10% cap, yet its own weights for 30 Nov 2026 are uncapped (M&M 14.48%), so none is applied"}}


def plain(text):
    t = html.unescape(str(text or "")).lower().replace("&", " and ")
    t = re.sub(r"\bs\s+and\s+p\b|\btotal\s+returns?(\s+index)?\b|\bfree float\b|\b(tri|tr|index|indices|the|of|benchmark|moderate|aggressive|conservative)\b", " ", t)
    return re.sub(r"[^a-z0-9]", "", t)


def word(text):
    """The index a piece of text names in full, else None: 'Nifty 500 Quality 50' is not the Nifty 500."""
    n = plain(text)
    if n in ALIAS:
        return ALIAS[n]
    return ALIAS.get("nifty" + n) if re.fullmatch(r"(large|mid|small|largemid)cap(100|150|250)", n) else None


def parse(text):
    """official text -> dict(name, legs [(index, share)], kind, note)."""
    raw = re.sub(r"\s+", " ", html.unescape(str(text or ""))).strip(" .-:")
    raw = re.sub(r"^risk\W?o\W?meter\W*", "", raw, flags=re.I)
    name = re.sub(r"\s*\(?\b(TRI|Total Returns? Index|TR)\b\)?(\s*Index)?\s*$", "", re.sub(r"^S&P (?=BSE)", "", raw), flags=re.I).strip(" -") or None
    out = lambda legs, kind, note=None: {"name": name, "legs": legs, "kind": kind, "note": note}
    if not name or name.lower() in ("nan", "none", "na", "n/a"):
        name = None
        return out([(STAND_IN, 1.0)], "stand-in", "No benchmark is published for this fund, so the Nifty 500 is shown.")
    n, hit = plain(raw), word(raw)
    if hit:
        near = NEAR.get(n)
        if n in LOOSE:
            return out([(hit, 1.0)], "stand-in", f"Weights of the {near} are not published where we can read them. The {hit} is the nearest list we hold, so a gap to it is not a verdict.")
        return out([(hit, 1.0)], "near" if near else "exact", f"The {near}'s own weights are not on file; its closest twin, the {hit}, is used." if near else None)
    for pat, ix, how in BLENDS:
        m = re.search(pat, n)
        if m:
            if how == "crisil":                                                         # the name is debt+equity, except where the wording says otherwise
                a, b = int(m.group(1)), int(m.group(2))
                s = (min(a, b) if re.search("conservative", raw, re.I) else max(a, b) if re.search("aggressive", raw, re.I) else b) / 100
            else:
                s = int(m.group(1)) / 100 if how == "first" else how
            return out([(ix, s)], "equity leg", f"A stock-and-bond benchmark. Only its share part is compared here: {s:.0%} {ix}.")
    legs = []
    marked = re.sub(r"(\(\s*\d+(?:\.\d+)?\s*%\s*\))(?=\s*[A-Za-z])", r"\1 +", raw) if re.match(r"\s*[A-Za-z]", raw) else raw
    for part in re.split(r"\s*(?:\+|;|/|\band\b(?=\s*\(?\d)|&(?=\s*\(?\d))\s*", marked):
        pct = re.search(r"(\d+(?:\.\d+)?)\s*%", part)
        ix = word(re.sub(r"\(?\d+(?:\.\d+)?\s*%\)?\*?", " ", part)) if pct else None
        if ix:
            legs.append((ix, float(pct.group(1)) / 100))
    if legs:
        whole = sum(s for _, s in legs) > .985
        return out(legs, "exact" if whole else "equity leg", None if whole else "A mixed benchmark. Only its Indian share part is compared here: " + " and ".join(f"{s:.0%} {i}" for i, s in legs) + ".")
    return out([(STAND_IN, 1.0)], "stand-in", f"Weights of the {name} are not published where we can read them. The Nifty 500 is shown, so a gap to it is not a verdict.")


def choose(page, document, own):
    """AMFI's page wins, unless the filed scheme document and the house's own file agree with each other against it."""
    said = [(parse(t), src) for t, src in ((page, "AMFI scheme performance page"), (own, "the fund house's monthly file"), (document, "scheme summary document filed with AMFI")) if t and parse(t)["name"]]
    if len(said) == 3 and said[1][0]["legs"] == said[2][0]["legs"] != said[0][0]["legs"]:
        said = said[1:]
    return said[0] if said else (parse(None), "not published")


def snapshot(src=FM.SRC):
    """Copies what changed since the newest snapshot; returns how many files."""
    seen = {}
    for m in sorted(RAW.glob("*/manifest.json")):
        seen |= {f["source"]: f["sha256"] for f in json.loads(m.read_text(encoding="utf-8"))["files"]}
    want = [src / "assets" / n for n in ASSETS] + sorted(p for n in PER_HOUSE for p in (src / "data").glob(f"*/{n}"))
    out, files = RAW / datetime.now(FM.IST).date().isoformat(), []
    for p in want:
        rel = p.relative_to(src).as_posix()
        if not FM.public(rel, src):
            continue
        if not p.exists() or FM.sha(p) == seen.get(rel):
            continue
        out.mkdir(parents=True, exist_ok=True)
        dst = out / (rel.replace("/", "__") + ".gz")
        with open(p, "rb") as a, gzip.open(dst, "wb") as b:
            shutil.copyfileobj(a, b)
        files.append({"source": rel, "file": dst.name, "sha256": FM.sha(p), "bytes": p.stat().st_size, "copied_at": datetime.now(FM.IST).isoformat(timespec="seconds")})
    if files:
        m = out / "manifest.json"
        old = [f for f in (json.loads(m.read_text(encoding="utf-8"))["files"] if m.exists() else []) if f["source"] not in {x["source"] for x in files}]
        m.write_text(json.dumps({"source_dir": str(src), "files": old + files}, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(files)


def newest():
    """source path -> (file on disk, when we copied it), the newest copy of each."""
    out = {}
    for m in sorted(RAW.glob("*/manifest.json")):
        for f in json.loads(m.read_text(encoding="utf-8"))["files"]:
            out[f["source"]] = (m.parent / f["file"], f["copied_at"])
    return out


def table(files, name):
    return list(csv.DictReader(io.StringIO(gzip.open(files[name][0], "rt", encoding="utf-8-sig").read()))) if name in files else []


def num(x):
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def isin_of(con, files):
    """company spelling -> today's ISIN: the exchange symbol of the spelling, else an exact unique name. Never a guess."""
    cur = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'old_isin'"))
    sym = {r["symbol"]: cur.get(r["isin"], r["isin"]) for r in table(files, "assets/universe.csv")}
    sym |= dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    spell = {r["spelling"]: sym.get(r["symbol"]) for r in table(files, "assets/company_names.csv")}
    by_bb, by_name, _ = FM.isin_map(con, FM.newest())
    names = defaultdict(set)
    for i, n in con.execute("SELECT DISTINCT isin, name FROM fund_position WHERE superseded_by IS NULL AND name IS NOT NULL"):
        names[FM.norm(n)].add(cur.get(i, i))
    return lambda company, bb=None: (by_bb.get(bb) if bb else None) or spell.get(company) or by_name.get(FM.norm(company)) or (next(iter(names[FM.norm(company)])) if len(names.get(FM.norm(company), ())) == 1 else None)


def month_px(con, isins, since):
    """isin -> {month: last adjusted close}."""
    out = defaultdict(dict)
    marks = ",".join("?" * len(isins))
    for i, d, p in con.execute(f"SELECT entity, date, adj_close FROM price_daily WHERE entity IN ({marks}) AND date >= ? AND adj_close > 0 ORDER BY date", (*isins, since + "-01")):
        out[i][d[:7]] = p
    return out


def capped(w, cap):
    """Free-float shares -> weights with the cap applied and the excess spread over the rest."""
    t = sum(w.values())
    w = {i: 100 * v / t for i, v in w.items()}
    for _ in range(50):
        over = {i for i, v in w.items() if v > cap + 1e-9}
        if not over:
            return w
        full = {i for i, v in w.items() if v >= cap - 1e-9}
        rest = sum(v for i, v in w.items() if i not in full)
        room = 100 - cap * len(full)
        w = {i: cap if i in full else v * room / rest for i, v in w.items()}
    return w


def build_index(con, name, spec):
    """Weights of an index nobody tracks: today's members by their free-float weight in the Nifty 500 or Total Market; where a cap applies, it is set at each March and September review and then moves with prices.
    Returns the rows and how far the result strays from the index's own published monthly returns. Older months use today's member list, so they are weaker; the gap says how much."""
    p = LISTS / spec["list"]
    if not p.exists():
        return [], {"note": "member list missing"}
    with open(p, encoding="utf-8-sig", newline="") as f:
        ours = {a: i for a, i in con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'old_isin'")}     # a split can change a share's code
        mem = {ours.get(x := r["ISIN Code"].strip(), x): r["Company Name"].strip() for r in csv.DictReader(f)}
    ff = defaultdict(dict)
    for ix in ("NIFTY 500", "Nifty Total Market"):                                      # the wider list wins where we hold both
        for m, i, w in con.execute("SELECT period, isin, weight_pct FROM index_weight WHERE index_name = ?", (ix,)):
            if i in mem:
                ff[m][i] = w
    months = sorted(m for m, v in ff.items() if len(v) >= .8 * len(mem))
    if not months:
        return [], {"note": "too few members have a weight"}
    px, rows = month_px(con, list(mem), months[0]), []
    for m in months:
        r = m if spec["cap"] is None else max((x for x in months if x <= m and x[5:] in ("03", "09")), default=months[0])
        w = {i: v * px[i][m] / px[i][r] for i, v in (ff[r] if spec["cap"] is None else capped(ff[r], spec["cap"])).items() if m in px[i] and r in px[i]}
        t = sum(w.values())
        rows += [(name, m, i, mem[i], round(100 * v / t, 4), "built", spec["rule"]) for i, v in w.items()]
    own = {}
    for d, c in con.execute("SELECT date, close FROM index_daily WHERE lower(index_name) = lower(?) ORDER BY date", (name,)):
        own[d[:7]] = c
    gap, W = [], defaultdict(dict)
    for _, m, i, _, w, *_ in rows:
        W[m][i] = w
    nxt = lambda m: f"{int(m[:4]) + (m[5:] == '12')}-{int(m[5:]) % 12 + 1:02d}"
    for m, w in W.items():
        n = nxt(m)
        if n in own and m in own:
            k = {i: v for i, v in w.items() if n in px[i]}
            gap.append(sum(v * (px[i][n] / px[i][m] - 1) for i, v in k.items()) / sum(k.values()) * 100 - (own[n] / own[m] - 1) * 100)
    return rows, {"months": len(W), "compared": len(gap), "average gap a month, points": round(sum(map(abs, gap)) / len(gap), 2) if gap else None, "largest": round(max(map(abs, gap)), 2) if gap else None}


def load(con):
    files = newest()
    if not files:
        return {"note": "no snapshot"}
    con.executescript(SCHEMA)
    out = {}
    stamp = lambda k: files[k][1]
    # 1. AMFI's page: every copy we took is a dated row
    off = []
    for k in ("assets/amfi_month_end.csv", "assets/amfi_performance.csv"):
        for m in sorted(RAW.glob("*/manifest.json")):
            f = next((x for x in json.loads(m.read_text(encoding="utf-8"))["files"] if x["source"] == k), None)
            for r in csv.DictReader(io.StringIO(gzip.open(m.parent / f["file"], "rt", encoding="utf-8-sig").read())) if f else ():
                off.append((datetime.strptime(r["as_of"], "%d-%b-%Y").date().isoformat(), r["house"] or "other", r["scheme"], r["fund"], r["category"], r["benchmark"], num(r["aum_cr"]),
                            *(num(r[f"{a}_{y}y"]) for y in (1, 3, 5, 10) for a in ("ret", "direct", "bench")), "AMFI scheme performance page", f["copied_at"], "unverified"))
    # 2. weights: median of the index funds that track each index
    find, W, lost = isin_of(con, files), [], Counter()
    how = {r["Index"]: (r["Method"], r["Source"]) for r in table(files, "assets/index_sources.csv")}
    agg = defaultdict(float)
    label = {}
    for r in table(files, "assets/index_weights.csv"):
        i, w = find(r["Company"], r["BB code"] or None), num(r["Weight"])
        if w is None:
            continue
        if i:
            agg[r["Index"], r["Month"], i] += w
            label[i] = r["Company"]
        else:
            lost[r["Index"], r["Month"]] += w
    for (ix, m, i), w in agg.items():
        W.append((ix, m, i, label[i], round(w, 4), *how.get(ix, ("tracked", None))))
    at = stamp("assets/index_weights.csv")
    # 3. who runs what
    role = {}
    for k in sorted(x for x in files if x.endswith("/fund_managers.csv")):
        h = k.split("/")[1]
        for r in table(files, k):
            key = (h, r["Fund"], re.sub(r"\s+", " ", r["Manager"]).strip())
            if not key[2]:
                continue
            o = role.get(key)
            role[key] = (r["Role"] or None, r["Managing_since"] or (o[1] if o else None), int(r["Joint"] == "True"), min(o[3], r["Month"]) if o else r["Month"], max(o[4], r["Month"]) if o else r["Month"],
                         r["Source"], r["Source_url"], stamp(k)) if not o or r["Month"] >= o[4] else (*o[:3], min(o[3], r["Month"]), *o[4:])
    for k in sorted(x for x in files if x.endswith("/amfi_roster.csv")):
        h = k.split("/")[1]
        for r in table(files, k):
            for name in FM.people(r["Managers"]):
                since = re.search(re.escape(name) + r": (\d{4}(?:-\d\d)?)", r.get("Since") or "")
                role.setdefault((h, r["Fund"], name), (None, since and since[1], int(len(FM.people(r["Managers"])) > 1), None, None, "AMFI scheme summary document", None, stamp(k)))
    # 4. benchmark of every scheme: ours first, then the schemes AMFI lists that we hold no portfolio for
    have = {r[0] for r in con.execute("SELECT DISTINCT index_name FROM index_weight")} | {w[0] for w in W} | set(BUILT)
    latest = {}
    for r in sorted(off):
        latest[r[1], FP.norm(r[2])] = r
    doc = {}
    for k in (x for x in files if x.endswith("/filed_benchmarks.json")):
        doc |= {(k.split("/")[1], FP.norm(f)): t for f, t in json.loads(gzip.open(files[k][0], "rt", encoding="utf-8").read()).items()}
    rows, used = [], set()
    for h, scheme, fund, own in con.execute("SELECT house, scheme, fund, benchmark FROM (SELECT *, row_number() OVER (PARTITION BY house, scheme ORDER BY period DESC) rn FROM fund_scheme_month) WHERE rn = 1").fetchall():
        o = latest.get((h, FP.norm(scheme))) or next((v for (a, _), v in latest.items() if a == h and FP.norm(v[3]) == FP.norm(fund)), None)
        if o:
            used.add((h, o[2]))
        if not own:
            own = next((r[0] for r in con.execute("SELECT benchmark FROM fund_manager_fund WHERE house = ? AND fund = ? AND benchmark_basis = 'printed'", (h, fund))), None)
        p, src = choose(o and o[5], doc.get((h, FP.norm(fund))), own)
        if any(i not in have for i, _ in p["legs"]):
            p = {**p, "legs": [(STAND_IN, 1.0)], "kind": "stand-in", "note": f"Weights of the {p['name']} are not published where we can read them. The Nifty 500 is shown, so a gap to it is not a verdict."}
        rows.append((h, scheme, p["name"], json.dumps(p["legs"]), p["kind"], p["note"], src, o and o[4], o and o[2], o[20] if o else at, "unverified"))
    for (h, _), o in latest.items():
        if (h, o[2]) not in used:
            p = parse(o[5])
            rows.append((h, o[2], p["name"], json.dumps(p["legs"]), p["kind"], p["note"], "AMFI scheme performance page", o[4], o[2], o[20], "unverified"))
    with con:                                                                          # short write: everything above only read
        con.executemany(f"INSERT OR IGNORE INTO scheme_official VALUES ({','.join('?' * 22)})", off)
        con.execute("DELETE FROM index_weight")
        con.executemany("INSERT INTO index_weight VALUES (?,?,?,?,?,?,?,?,?)", [(*w, at, "inferred") for w in W])
        con.execute("DELETE FROM fund_manager_role")
        con.executemany("INSERT INTO fund_manager_role VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [(*k, *v, "unverified") for k, v in role.items()])
        con.execute("DELETE FROM scheme_benchmark")
        con.executemany("INSERT OR IGNORE INTO scheme_benchmark VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    for name, spec in BUILT.items():
        L, why = build_index(con, name, spec)
        with con:
            con.executemany("INSERT INTO index_weight VALUES (?,?,?,?,?,?,?,?,?)", [(*r, at, "inferred") for r in L])
        out[name] = {"rows": len(L), **(why or {})}
    out |= {"official rows": len(off), "schemes": len(rows), "kinds": dict(Counter(r[4] for r in rows)), "index months": len({(w[0], w[1]) for w in W}), "roles": len(role),
            "worst unmatched weight": sorted(((round(v, 2), *k) for k, v in lost.items()), reverse=True)[:5]}
    return out


def refresh(con, force=False, src=None):
    src = src or FM.SRC
    n = snapshot(src) if src.exists() else 0
    stale = not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'scheme_benchmark'").fetchone()
    return {"copied": n, **(load(con) if n or force or stale else {})}


def _selftest():
    assert parse("Nifty 500 TRI")["legs"] == [("NIFTY 500", 1.0)] and parse("BSE 100 TRI")["legs"] == [("S&P Bse 100", 1.0)]
    assert parse("Nifty 500 Quality 50 TRI")["kind"] == "stand-in" and parse("")["name"] is None
    assert parse("CRISIL Hybrid 35+65 - Aggressive Index")["legs"] == [("S&P Bse 200", .65)] and parse("NIFTY 50 Hybrid Composite Debt 50:50 Index")["legs"] == [("NIFTY 50", .5)]
    assert parse("65% BSE 200 TRI + 25% CRISIL Composite Bond Index + 7% Domestic Price of Gold")["legs"] == [("S&P Bse 200", .65)]
    assert parse("Nifty Transportation & Logistics TRI")["legs"] == [("Nifty Transportation & Logistics", 1.0)]
    assert choose("BSE 500 TRI", "Nifty 500 TRI", "NIFTY 500")[0]["legs"] == [("NIFTY 500", 1.0)]
    w = capped({"a": 50, "b": 30, "c": 10, "d": 5, "e": 5, **{f"x{i}": 2 for i in range(20)}}, 10)
    assert abs(sum(w.values()) - 100) < 1e-6 and max(w.values()) <= 10 + 1e-6 and w["a"] == w["b"] == 10
    print("fund_benchmarks selftest ok")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "snapshot":
        print("files copied", snapshot())
    elif cmd in ("load", "refresh"):
        c = sqlite3.connect(FM.DB, timeout=120)
        print(json.dumps(load(c) if cmd == "load" else refresh(c), ensure_ascii=False, indent=1))
    elif cmd == "selftest":
        _selftest()
    else:
        sys.exit(__doc__)
