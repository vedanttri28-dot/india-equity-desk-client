"""What each fund may own, read from the scheme summary document its fund house files with AMFI.

  python scripts/fund_mandates.py snapshot    copy the documents already in the operator's fund-house folder (gzip + sha256, read only)
  python scripts/fund_mandates.py load        read every snapshot, oldest first, into fund_mandate
  python scripts/fund_mandates.py refresh     both, only when a document changed
  python scripts/fund_mandates.py selftest

One row per scheme and document text. A changed document is a new row; nothing is overwritten. The exact allocation text is kept beside the
ranges read from it, so every limit on screen can be checked against its source. Ranges are read by rule, hence 'inferred'.
Point in time: a document counts as public from the day we first copied it. Descriptive only; no test, screen or call reads this table.
"""
import gzip
import hashlib
import html
import json
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fund_managers as FM
import fund_positions as FP

RAW = FM.ROOT / "data" / "raw" / "fund_mandates_source"
URL = "https://portal.amfiindia.com/spages/SSD_{}.xml"
SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_mandate (house TEXT NOT NULL, scheme TEXT NOT NULL, doc_id TEXT NOT NULL, text_sha TEXT NOT NULL, category TEXT, benchmark TEXT, allocation TEXT NOT NULL,
  lines TEXT NOT NULL, retrieved TEXT, announced_at TEXT NOT NULL, source TEXT NOT NULL, verification TEXT NOT NULL, PRIMARY KEY (house, scheme, text_sha));
"""
NUM = r"(\d{1,3}(?:\.\d+)?)"
RANGE = re.compile(rf"(?:min(?:imum)?\.?\s*:?\s*)?{NUM}\s*%?\s*(?:-|–|—|\bto\b|(?:and|,|/)?\s*max(?:imum)?\.?\s*:?)\s*(?:max(?:imum)?\.?\s*)?{NUM}\s*%|{NUM}\s*%\s*(?:-|–|to|\s)\s*{NUM}(?=\s*(?:%|,|;|$))|max(?:imum)?\s*{NUM}\s*%\s*,?\s*min(?:imum)?\s*{NUM}\s*%", re.I)
BARE = re.compile(rf"\b{NUM}\s*-\s*{NUM}\s*(?=[,;]|$)")                     # '65-80,' without any percent sign: used only when nothing else is found
FLOOR = re.compile(rf"\b(?:min(?:imum)?|at least)\.?\s*(?:of\s*)?{NUM}\s*%(?!\s*(?:-|–|to\b|(?:and\s*)?max))", re.I)
KEYS = (("equity", r"equit|\bshares?\b|stocks?\b"), ("debt", r"\bdebt|money market|\bcash\b|liquid|treps|government sec|g-?secs?|fixed income|securiti[sz]ed"), ("gold", r"\bgold\b|silver|commodit"),
        ("trusts", r"\breits?\b|invi?i?ts?\b"), ("funds", r"units of (?:domestic )?mutual|mutual funds?"), ("abroad", r"overseas|foreign|\badr"), ("futures", r"derivativ"))
OTHER = r"other than|\bother(?:s)?\s+(?:compan|equit|stock|sector)|\bother (?:listed )?equit|outside (?:the )?(?:theme|sector|above)|not (?:covered|forming|falling|part)|than (?:the )?above"


def kind_of(label):
    """What a line of the allocation is about: the first asset it names, and for shares which part of the market."""
    t = label.lower()
    at = sorted((m.start(), k) for k, rx in KEYS for m in [re.search(rx, t)] if m)
    k = at[0][1] if at else None
    size = [c for c in ("large", "mid", "small") if re.search(rf"\b{c}[\s-]*(?:cap|(?:&|and|/)\s*(?:mid|small))", t)]
    if k in ("equity", "abroad") or not k and size:
        if k == "abroad" and at[0][0] <= next((p for p, q in at if q == "equity"), 999):
            return "abroad"
        if re.search(OTHER, t):
            return "side"
        return size[0] if len(size) == 1 else "equity"
    return k


def parse(text):
    """allocation text -> [{kind, lo, hi, what}] in the order written. Footnotes after a line's range are not limits and are dropped."""
    t = re.sub(r"\s+", " ", html.unescape(html.unescape(str(text or "")))).replace("−", "-").strip()
    t = re.sub(r"\(\s*(?:very |low|medium|high|moderate)[^)]*\)", " ", t, flags=re.I)
    out, prev = [], 0
    hits = list(RANGE.finditer(t)) or list(BARE.finditer(t))
    for n, m in enumerate(hits):
        lab = t[prev:m.start()]
        prev = m.end()
        lab = re.sub(r"^[\s.,;:)(*#^@$•\-–=0-9a-z]{0,3}(?=[A-Z])", "", lab).strip(" .,;:()=-–•*#^@$")
        if not re.search(r"[A-Za-z]{4}", lab) and n == 0:                    # '80-100% in equity of ...': the words come after
            lab = t[m.end():hits[1].start() if len(hits) > 1 else None].strip(" .,;:()=-–•")
        lo, hi = sorted(float(g) for g in m.groups() if g)
        k = kind_of(lab[-260:] if re.search(r"[#^*]", lab) and len(lab) > 260 else lab)
        if k and 0 <= lo <= hi <= 100:
            out.append({"kind": k, "lo": lo, "hi": hi, "what": lab[-150:] if len(lab) > 150 else lab})
    seen = {o["kind"] for o in out}
    for m in FLOOR.finditer(t):                                                # 'a. Minimum 35% would be in ... large cap'
        tail = re.split(r"\b[a-e][.)]\s|;|:|\.\s", t[m.end():m.end() + 170])[0]
        k = kind_of(tail)
        if k and k not in seen and k != "side":
            seen.add(k)
            out.append({"kind": k, "lo": float(m[1]), "hi": 100.0, "what": tail.strip(" .,;:()")[:150]})
    return out


def fields(x):
    """(scheme name, category, benchmark, allocation text) of a document in any of the layouts houses use."""
    x = re.sub(r"(<\w+) type=\"\w+\">", r"\1>", x)
    clean = lambda s: re.sub(r"\s+", " ", html.unescape(html.unescape(re.sub(r"<[^>]+>", "", s)))).strip()
    tag = lambda n: next((clean(m[1]) for m in [re.search(rf"<{n}>(.*?)</{n}>", x, re.S)] if m), "")
    if "<Stated_Asset_Allocation1" in x:                                        # SBI: one item per line of the allocation table
        lines = [(clean(a), clean(b)) for a, b in re.findall(r"<Instruments>(.*?)</Instruments>\s*<IndicativeAllocation>(.*?)</IndicativeAllocation>", x, re.S)]
        return tag("Fund_Name"), tag("Category_as_Per_SEBI_Categorization_Circular"), tag("Benchmark_Tier_1"), "; ".join(f"{a}: {b}" for a, b in lines if a and b)
    if "<Stated_Asset_Allocation>" in x:
        return tag("Fund_Name"), tag("Category_as_Per_SEBI_Categorization_Circular"), tag("Benchmark_Tier_1"), tag("Stated_Asset_Allocation")
    rows = {}
    nk = lambda s: re.sub(r"[^a-z]", "", s.lower())
    for r in re.split(r"<(?:ss:)?Row\b", x)[1:]:
        c = [clean(p.split(">", 1)[-1]) for p in re.split(r"<(?:ss:)?Cell\b", re.split(r"</(?:ss:)?Row>", r, maxsplit=1)[0])[1:]]
        c = [v for v in c if v and not re.fullmatch(r"\d+(\.\d+)?", v)]
        if len(c) >= 2:
            rows.setdefault(nk(c[0]), c[1])
    for a, b in re.findall(r"<Class name='([^']+)'>\s*<data>(.*?)</data>", x, re.S):
        rows.setdefault(nk(a), clean(b))
    if not rows:
        for a, b in re.findall(r"<(?:Node1|SCHEME_x0020_SUMMARY_x0020_DOCUMENT)>([^<]+)</[^>]+>\s*<(?:Node2|F3)>([^<]*)</", x):
            rows.setdefault(nk(clean(a)), clean(b))
    get = lambda p: next((v for k, v in rows.items() if k.startswith(p)), "")
    return get("fundname"), get("categoryaspersebi"), get("benchmarktier"), get("statedassetalloc")


def snapshot(src=FM.SRC):
    """Copy the filed documents. The operator's folder is only ever read."""
    d = RAW / datetime.now().strftime("%Y-%m-%d")
    files = sorted((Path(src) / "data" / "amfi" / "ssd").glob("*.xml"))
    if not files:
        raise SystemExit("no scheme documents in the operator's folder")
    old = newest()
    had = json.loads((old / "manifest.json").read_text("utf8"))["files"] if old else {}
    man, changed = {}, 0
    for f in files:
        b = f.read_bytes()
        h = hashlib.sha256(b).hexdigest()
        man[f.stem] = {"sha256": h, "retrieved": datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat(timespec="seconds"), "in": d.name}
        if had.get(f.stem, {}).get("sha256") == h:
            man[f.stem] = had[f.stem]                                          # unchanged: stays in the snapshot that first held it
            continue
        changed += 1
        d.mkdir(parents=True, exist_ok=True)
        with gzip.GzipFile(d / f"{f.stem}.xml.gz", "wb", mtime=0) as g:
            g.write(b)
    if changed:
        (d / "manifest.json").write_text(json.dumps({"taken_at": datetime.now().astimezone().isoformat(timespec="seconds"), "source": "scheme summary documents filed with AMFI, as kept by the operator's fund-house folder", "url": URL.format("<id>"), "files": man}, indent=0), "utf8")
    print(f"{len(files)} documents, {changed} new or changed")
    return changed


def newest():
    L = sorted(p for p in RAW.glob("20*") if (p / "manifest.json").exists()) if RAW.exists() else []
    return L[-1] if L else None


def load(con):
    con.executescript(SCHEMA)
    names = defaultdict(set)                                                   # one scheme can be listed under an old and a new name
    for h, s, o in con.execute("SELECT house, scheme, official_scheme FROM scheme_benchmark"):
        for n in {s, o or s}:
            names[FP.norm(n)].add((h, s))
    before = con.execute("SELECT count(*) FROM fund_mandate").fetchone()[0]
    rows, lost = [], []
    for d in sorted(p for p in RAW.glob("20*") if (p / "manifest.json").exists()):
        man = json.loads((d / "manifest.json").read_text("utf8"))
        for doc, m in man["files"].items():
            if m["in"] != d.name:
                continue
            b = gzip.decompress((d / f"{doc}.xml.gz").read_bytes())
            assert hashlib.sha256(b).hexdigest() == m["sha256"], (d.name, doc, "stored file does not match its checksum")
            name, cat, bench, text = fields(b.decode("utf8", "replace"))
            hit = names.get(FP.norm(name))
            if not hit:
                lost.append(name)
                continue
            for hs in hit if text else ():
                rows.append((*hs, doc, hashlib.sha256(text.encode()).hexdigest()[:16], cat, bench, text, json.dumps(parse(text)), m["retrieved"], man["taken_at"], URL.format(doc), "inferred"))
    con.executemany("INSERT OR IGNORE INTO fund_mandate VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("UPDATE fund_mandate SET lines = ? WHERE house = ? AND scheme = ? AND text_sha = ? AND lines <> ?", [(r[7], r[0], r[1], r[3], r[7]) for r in rows])       # the reading rule may improve; the quote never changes
    n = con.execute("SELECT count(*) FROM fund_mandate").fetchone()[0]
    print(f"{n} mandates ({n - before} new), {len(lost)} documents belong to schemes not followed here (debt, index and closed funds)")
    return n


def refresh(con=None):
    if snapshot() or con is None:
        c = con or sqlite3.connect(FM.DB, timeout=60)
        with c:
            load(c)


def _selftest():
    g = lambda t: {o["kind"]: (o["lo"], o["hi"]) for o in reversed(parse(t))}
    a = g("Equity and equity related instruments of entities related to the healthcare services sector: 80% - 100% Money Market Instruments and other instruments permissible under residual portion: 0% - 20%")
    assert a == {"equity": (80, 100), "debt": (0, 20)}, a
    a = g("Equity &amp; equity related instruments of largecap, midcap and smallcap companies: Min. 65% Max. 100% Debt and Money Market Instruments: Min.0% Max. 35% Units issued by REITs and InvITs: Min.0% Max. 10%")
    assert a == {"equity": (65, 100), "debt": (0, 35), "trusts": (0, 10)}, a
    a = g("Equity and Equity Related Instruments of Small cap entities: Min. 65% Max. 100% Equity and Equity Related Instruments of companies other than Small cap entities: Min. 0% and Max. 35%. Money Market/ Other Liquid Instruments: Min. 0% and Max. 35%.")
    assert a == {"small": (65, 100), "side": (0, 35), "debt": (0, 35)}, a
    a = g("Equity and equity related instruments of which : a. Minimum 35% would be in equity and equity related instruments of large cap entities b. minimum 35% would be in equity and equity related instruments of mid cap entities: 70% - 100% Money Market Instruments and other instruments permissible under residual portion : 0% - 30%")
    assert a["large"] == (35, 100) and a["mid"][0] == 35 and a["debt"] == (0, 30), a
    a = g("Equity and equity related instruments : 75-100%, Large Cap Companies*: 25-50%; Mid Cap Companies*: 25-50%; Small Cap Companies*: 25-50%; Money market instruments, other liquid instruments, INVITs and mutual fund units including Gold/ Silver ETFs: 0 -25%.")
    assert a == {"equity": (75, 100), "large": (25, 50), "mid": (25, 50), "small": (25, 50), "debt": (0, 25)}, a
    a = g("Equity and Equity related securities* - 65% to 80% Debt, Money Market instruments, Cash and equivalent - 20% to 35% *The Scheme may invest upto a maximum of 50% of its net assets in Derivatives")
    assert a == {"equity": (65, 80), "debt": (20, 35)}, a
    a = g("Equity and Equity related instruments of companies engaged in Banking and Financial Services sector# or allied activities - 80% - 100%Equity and Equity Related securities of companies other than in Banking and Financial services sector# or allied activities - 0% - 20%Money market instruments* - 0% - 20%")
    assert a == {"equity": (80, 100), "side": (0, 20), "debt": (0, 20)}, a
    a = g("Equity &amp; Equity related instruments 65-80, Debt and money market instruments 10-25, Commodity ETFs 10-25")
    assert a == {"equity": (65, 80), "debt": (10, 25), "gold": (10, 25)}, a
    a = g("Debt and Money Market Instruments; Maximum 90%, Minimum 75%. Equities and Equity related Securities; Maximum 25%, Minimum 10%.")
    assert a == {"debt": (75, 90), "equity": (10, 25)}, a
    a = g("equity &amp; equity related securities of large cap stocks 80% 100%; Other equity 0% 20%; Investment in overseas securities 0% 20%")
    assert a == {"large": (80, 100), "side": (0, 20), "abroad": (0, 20)}, a
    assert parse("") == [] and parse("As per SEBI guidelines") == []
    print("fund_mandates self-test passed")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        _selftest()
    elif cmd == "snapshot":
        snapshot()
    elif cmd in ("load", "refresh"):
        _selftest()
        if cmd == "refresh" and not snapshot():
            raise SystemExit(0)
        with sqlite3.connect(FM.DB, timeout=60) as con:
            load(con)
    else:
        print(__doc__)
