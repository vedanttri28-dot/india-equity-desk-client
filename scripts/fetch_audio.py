"""Real concall recordings for tier-1 names (direct media links from Screener's document index, hosted by the companies).

Bounded: newest recording per name, at most N names per run, 150 MB cap, audio/video content types only, own directory per
symbol under data/audio/. Each file gets bytes + sha256 + source URL in data/audio/manifest.json, then local prosody
(faster-whisper + parselmouth via audio_prosody.py). call_date is the Screener period month; the exact call date is
unverified until matched to a transcript. Free: no transcription credits are used.
Usage: python scripts/fetch_audio.py [N=10]
"""
import hashlib, json, re, sqlite3, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
MAN = ROOT / "data/audio/manifest.json"
CAP = 150 * 2 ** 20


OTHER = re.compile(r"investor.?day|business.?upd|busnupdt|agm|annual.?general|analyst.?meet|site.?visit|capital.?markets.?day", re.I)
EARN = re.compile(r"q[1-4]|earning|result|concall|con-call|conference.?call|analyst.?call|investor.?call|quarter", re.I)
QMONTHS = {1: (7, 8), 2: (10, 11), 3: (1, 2), 4: (4, 5)}      # fiscal quarter -> months its results call usually falls in
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
DATE_RX = [re.compile(r"(?:held on|dated|call on|conference call on|on)\s+(?:\w+day,?\s+)?(" + MONTHS + r")\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)", re.I),
           re.compile(r"(?:held on|dated|call on|conference call on|on)\s+(?:\w+day,?\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(" + MONTHS + r"),?\s+(20\d\d)", re.I)]


def kind(url):
    u = url.split("/")[-1] + " " + url
    return "other" if OTHER.search(u) else "earnings" if EARN.search(url.split("/")[-1]) else "unknown"


def call_date(sym, url):
    """Exact call date from the matching quarter's transcript first page (data/processed/transcript_text/<SYM>).
    Returns (YYYY-MM-DD, source) or (None, reason)."""
    f = re.search(r"(" + MONTHS + r")[\s_-]*(\d{1,2})[\s_,-]*(20\d\d)", url.split("/")[-1], re.I)
    if f:
        return datetime.strptime(f"{f.group(1)[:3].title()} {int(f.group(2))} {f.group(3)}", "%b %d %Y").date().isoformat(), "date in the recording's file name"
    m = re.search(r"q([1-4])[\s_-]*fy[\s'_-]*(\d{2})", url, re.I)
    if not m:
        return None, "no quarter in file name"
    q, fy = int(m.group(1)), 2000 + int(m.group(2))
    months = QMONTHS[q]
    year = fy - 1 if q in (1, 2) else fy
    d = ROOT / "data/processed/transcript_text" / sym
    for f in sorted(d.glob("*.txt")) if d.exists() else []:
        try:
            mon = datetime.strptime("_".join(f.stem.split("_")[:2]), "%b_%Y")
        except ValueError:
            continue
        if mon.year == year and mon.month in months:
            head = f.read_text(encoding="utf-8")[:4000]
            for rx in DATE_RX:
                h = rx.search(head)
                if h:
                    a, b, y = h.groups()
                    mo, dd = (a, b) if a.isalpha() else (b, a)
                    dt = datetime.strptime(f"{mo[:3].title()} {int(dd)} {y}", "%b %d %Y").date()
                    if dt.year == year and dt.month in months + (months[-1] + 1,):
                        return dt.isoformat(), f"BSE transcript {f.name} p1: '{h.group(0)[:80]}'"
    return None, f"no Q{q}FY{fy % 100} transcript with a readable date"


def candidates(con, n, have):
    rows = con.execute("""SELECT a.alias, d.period_label, d.url FROM company_document d
                          JOIN entity_alias a ON a.isin = d.isin AND a.alias_type = 'nse_symbol'
                          JOIN universe_tier u ON u.isin = d.isin
                          WHERE d.doc_type = 'recording' AND u.in_fno = 1 AND u.as_of = (SELECT max(as_of) FROM universe_tier v WHERE v.isin = u.isin)
                            AND (lower(d.url) LIKE '%.mp3' OR lower(d.url) LIKE '%.m4a' OR lower(d.url) LIKE '%.mp4')""").fetchall()
    best = {}
    for sym, per, url in rows:
        if kind(url) != "earnings":
            continue                                      # investor days / business updates are not results calls
        try:
            p = datetime.strptime(per, "%b %Y")
        except ValueError:
            continue
        if sym not in best or p > best[sym][0]:
            best[sym] = (p, per, url)
    out = sorted(((p, s, per, u) for s, (p, per, u) in best.items() if s not in have), reverse=True)
    return out[:n]


def download(url, dst):
    with requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, stream=True, timeout=60) as r:
        r.raise_for_status()
        ct = r.headers.get("content-type", "")
        if not re.match(r"(audio|video)/|application/octet-stream|binary/octet-stream", ct):
            raise ValueError(f"not audio: {ct}")
        h, n = hashlib.sha256(), 0
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("wb") as f:
            for chunk in r.iter_content(1 << 20):
                n += len(chunk)
                if n > CAP:
                    raise ValueError("over 150 MB cap")
                f.write(chunk); h.update(chunk)
    return n, h.hexdigest(), ct


def load_audio(con, checked):
    """Prosody JSONs -> concall + audio_prosody_metric. Real calls are the manifest entries; anything else is a TEST clip
    (exchange-generated synthetic voice), kept apart by its source and verification. Idempotent."""
    real = {k: v for k, v in json.loads(MAN.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    isin = dict(con.execute("SELECT alias, isin FROM entity_alias WHERE alias_type = 'nse_symbol'"))
    n = 0
    for p in (ROOT / "data/processed/audio").glob("*.json"):
        a = json.loads(p.read_text(encoding="utf-8"))
        m = real.get(a["call_id"])
        if m:
            exact = "unverified" not in m["date_source"]
            row = (a["call_id"], isin.get(m["symbol"]), m["call_date"], m.get("fiscal_quarter"), m.get("transcript_path"), a["audio_path"],
                   m["audio_url"], "filing", f"company IR recording [{m.get('kind', 'earnings')}]; " + m["date_source"], "verified" if exact else "unverified")
        else:
            sym = next((s for s in sorted(isin, key=len, reverse=True) if s in a["call_id"]), None)
            row = (a["call_id"], isin.get(sym), "2026-12-15", "TEST: synthetic NSE summary voice; call_date = fetch date (announcement date not captured)",
                   None, a["audio_path"], None, "exchange", "NSE announcement voiceUrl", "unverified")
        con.execute("""INSERT OR IGNORE INTO concall (call_id, isin, call_date, fiscal_quarter, transcript_path, audio_path, audio_url,
                       source_type, source, verification) VALUES (?,?,?,?,?,?,?,?,?,?)""", row)
        con.executemany("INSERT OR REPLACE INTO audio_prosody_metric VALUES (?,?,?,?,?,?,?,?,?)",
                        [(a["call_id"], scope, k, float(v), None, None, a["pipeline"], checked, a["verification"])
                         for scope, mm in a["scope"].items() for k, v in mm.items()])
        n += 1
    con.commit()
    return n


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    man = json.loads(MAN.read_text(encoding="utf-8"))
    have = {v["symbol"] for k, v in man.items() if not k.startswith("_")}
    con = sqlite3.connect(f"file:{ROOT / 'data/research.db'}?mode=ro", uri=True)
    for p, sym, per, url in candidates(con, n, have):
        cid = f"{sym}_{p:%Y%m}"
        ext = Path(url.split("?")[0]).suffix.lower()
        dst = ROOT / "data/audio" / sym / f"{cid}{ext}"
        try:
            size, sha, ct = download(url, dst)
        except Exception as e:                       # dead link / not audio / too big: log and move on
            print(f"{sym}: skipped ({type(e).__name__}: {str(e)[:80]})")
            dst.unlink(missing_ok=True)
            continue
        cd, src = call_date(sym, url)
        man[cid] = {"symbol": sym, "call_date": cd or p.strftime("%Y-%m"), "kind": kind(url), "fiscal_quarter": None, "audio_url": url, "found_via": "screener.in concalls (REC link)",
                    "date_source": src if cd else f"Screener period label (month only; unverified): {src}", "bytes": size, "sha256": sha, "content_type": ct,
                    "fetched_at": datetime.now(IST).isoformat(timespec="seconds"), "local_path": str(dst.relative_to(ROOT)).replace("\\", "/")}
        MAN.write_text(json.dumps(man, indent=1), encoding="utf-8")
        t0 = time.time()
        r = subprocess.run([sys.executable, "-X", "utf8", "scripts/audio_prosody.py", str(dst), cid, "--device", "cuda"], cwd=ROOT,
                           capture_output=True, text=True, timeout=3 * 3600)
        if r.returncode == 0:
            import audio_prosody                         # prepared-remarks / Q&A scopes from the moderator seams
            wav = next(dst.parent.glob(dst.stem + "*.16k.wav"), None)
            if wav:
                audio_prosody.add_scopes(cid, wav)
        wcon = sqlite3.connect(ROOT / "data/research.db", timeout=60); load_audio(wcon, datetime.now(IST).isoformat(timespec="seconds")); wcon.close()
        print(f"{sym}: {size / 2**20:.1f} MB, prosody {'ok' if r.returncode == 0 else 'FAILED ' + (r.stderr.strip().splitlines() or ['?'])[-1][:120]} in {time.time() - t0:.0f}s", flush=True)
    import audio_baseline                               # refresh the real-call pool percentiles
    wcon = sqlite3.connect(ROOT / "data/research.db", timeout=60)
    print("baseline pool:", audio_baseline.build(wcon))
