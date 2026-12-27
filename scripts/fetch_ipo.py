"""Final prospectuses filed with SEBI: where the money of each public issue goes (the business, its loans, or the people selling out).

  python scripts/fetch_ipo.py list            the list of final prospectuses, newest first, back to 2021 -> data/raw/ipo/list.json
  python scripts/fetch_ipo.py run             list, then download what is missing: the last 12 months, plus every issue of a company we follow
  python scripts/fetch_ipo.py build           read the stored files again -> data/processed/ipo.json
  python scripts/fetch_ipo.py live [all]      what is open, coming or just listed: price, demand by kind of buyer (NSE), grey market quotes (InvestorGain) -> data/processed/ipo_live.json
  python scripts/fetch_ipo.py daily           run, build and live, for the worker
  python scripts/fetch_ipo.py selftest

Source: https://www.sebi.gov.in, Filings, Public Issues, Final Offer Documents filed with ROC. Its robots.txt (read 26 Dec 2026) closes only /js and
/css. One request at a time with a pause.
Live data: the NSE's own web pages for offers, and InvestorGain for the grey market premium (its robots.txt, read the same day, allows search and AI input, not
training; its disclaimer sets no limit on quoting). The premium is an unofficial, unregulated quote: always shown with its source, its day and that warning. Figures come from the prospectus itself and are used only when they add up (see `read`).
"""
import hashlib, html, http.client, json, re, sqlite3, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data/raw/ipo", ROOT / "data/processed/ipo.json"
SITE = "https://www.sebi.gov.in"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) python-reader/1.0", "Referer": SITE + "/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=12"}
OLDEST = "2021-01-01"


def fetch(url, data=None, tries=8):
    got, tag = b"", None                                                       # SEBI's server often drops a long file: go on from the last byte, as long as the file has not changed
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers={**UA, **({"Range": f"bytes={len(got)}-"} if got else {})}), timeout=90) as r:
                now = r.headers.get("ETag") or r.headers.get("Last-Modified")
                if got and (r.status != 206 or now != tag):
                    got = b""
                tag = now
                try:
                    got += r.read()
                except http.client.IncompleteRead as e:
                    got += e.partial
                    raise
                time.sleep(1.1)
                return got
        except (OSError, http.client.HTTPException):
            if n == tries - 1:
                raise
            time.sleep(min(20, 3 * (n + 1)))


def listing():
    f = RAW / "list.json"
    old = {r["url"]: r for r in json.loads(f.read_text(encoding="utf-8"))} if f.exists() else {}
    rows, page = dict(old), 0
    while True:
        q = {"nextValue": 1, "next": "n", "search": "", "fromDate": "", "toDate": "", "fromYear": "", "toYear": "", "deptId": "", "sid": 3, "ssid": 15, "smid": 12, "ssidhidden": 15, "intmid": -1,
             "sText": "Filings", "ssText": "Public Issues", "smText": "Final Offer Documents filed with ROC", "doDirect": page}
        t = fetch(SITE + "/sebiweb/ajax/home/getnewslistinfo.jsp", urllib.parse.urlencode(q).encode()).decode("utf-8", "replace")
        got = re.findall(r"<td[^>]*>\s*([A-Z][a-z]{2} \d{2}, \d{4})\s*</td>.*?href=['\"]([^'\"]+/filings/public-issues/[^'\"]+)['\"][^>]*>(.*?)</a>", t, re.S)
        if not got:
            break
        new = 0
        for d, u, b in got:
            u = urllib.parse.urljoin(SITE, u)
            new += u not in rows
            rows.setdefault(u, {"url": u, "on": datetime.strptime(d, "%b %d, %Y").strftime("%Y-%m-%d"), "title": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", b))).strip()})
        last = min(datetime.strptime(d, "%b %d, %Y").strftime("%Y-%m-%d") for d, _, _ in got)
        page += 1
        if last < OLDEST or (old and not new):
            break
    out = sorted(rows.values(), key=lambda r: r["on"], reverse=True)
    RAW.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    return out


def plain(s):
    s = re.sub(r"\(.*?\)|\bformerly.*", " ", s.lower().replace("&", " and "))
    return " ".join(w for w in re.findall(r"[a-z0-9]+", s) if w not in ("limited", "ltd", "the", "india", "company", "prospectus", "final", "of", "and", "private", "rhp", "red", "herring"))


def followed():
    """Company name in short -> isin, for every company we hold a record of."""
    con = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    out = {plain(n): i for i, n in con.execute("SELECT isin, name_current FROM entity") if n}
    sys.path[:0] = [str(ROOT / "dashboard"), str(ROOT / "scripts"), str(ROOT / "scripts/core")]
    import boat, front, reading
    boat.load(con)
    for _, n, i, *_ in front.names(con, reading.HOME)["rows"]:
        out.setdefault(plain(n or ""), i)
    return {k: v for k, v in out.items() if k}


def name_of(title):
    title = re.sub(r"^\s*(final\s+)?prospectus\s*(of|[-–—:])\s*", "", title, flags=re.I)
    return re.sub(r"\s*[-–—:]+\s*(final\s+)?(prospectus|offer document|rhp).*$", "", title, flags=re.I).strip(" -–")


def wanted(rows):
    have, since = followed(), (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
    out = []
    for r in rows:
        if re.search(r"(?i)rights issue|debenture|\bncd\b|tranche|shelf|corrigend|addend|\bREIT\b|\bInvIT\b|infrastructure investment trust", r["title"]):
            continue
        i = have.get(plain(name_of(r["title"])))
        if r["on"] >= since or (i and r["on"] >= OLDEST):
            out.append(r | {"isin": i, "name": name_of(r["title"])})
    return out


def run():
    rows = wanted(listing())
    man = RAW / "manifest.json"
    M = json.loads(man.read_text(encoding="utf-8")) if man.exists() else {}
    (RAW / "pdf").mkdir(exist_ok=True)
    print(len(rows), "wanted,", len(M), "stored", flush=True)
    for r in rows:
        if r["url"] in M:
            continue
        try:
            t = fetch(r["url"]).decode("utf-8", "replace")
            u = re.search(r"file=(https://www\.sebi\.gov\.in/sebi_data/attachdocs/[^'\"&]+\.pdf)", t, re.I) or re.search(r"(https://www\.sebi\.gov\.in/sebi_data/attachdocs/[^'\"&]+\.pdf)", t, re.I)
            if not u:
                M[r["url"]] = {"why": "no file on the page"}
                continue
            b = fetch(u[1])
            if not b.startswith(b"%PDF") or b"%%EOF" not in b[-4096:]:
                print("not whole:", r["title"], flush=True)
                continue
            n = re.search(r"_(\d+)\.html", r["url"])[1] + ".pdf"
            (RAW / "pdf" / n).write_bytes(b)
            M[r["url"]] = {"file": n, "pdf": u[1], "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(), "at": datetime.now().isoformat(timespec="seconds")}
        except (OSError, http.client.HTTPException) as e:
            print("failed:", r["title"], type(e).__name__, str(e)[:80], flush=True)
        man.write_text(json.dumps(M, ensure_ascii=False, indent=0), encoding="utf-8")
    man.write_text(json.dumps(M, ensure_ascii=False, indent=0), encoding="utf-8")
    print("stored", sum("file" in m for m in M.values()))


# ---------- reading a prospectus ----------
N = r"(\d[\d,]*(?:\.\d+)?)"
UNIT = {"lakh": .01, "lac": .01, "million": .1, "mn": .1, "crore": 1}
MONEY = re.compile(N + r"\s*[*^#@$†]*\s*(lakh|lac|million|mn|crore)s?\b", re.I)
KINDS = [("loans", r"repay|pre-?pay|redemption|redeem|borrowing|indebtedness|debt\b"), ("open", r"general corporate|unidentified|inorganic"), ("working", r"working capital|inventor"),
         ("buy", r"acquisition of (?!.{0,40}(?:land|plant|machin|equipment|building|premis))|purchase consideration|acquiring|acquire (?:additional|equity|stake|shares)"), ("reach", r"marketing|brand|advertis|technolog|software|cloud|research|product development|customer acquisition|\bIT\b"),
         ("build", r"capital expenditure|capex|plant|machiner|equipment|set(?:ting)?[- ]?up|construct|expan|building|land\b|facilit|stores?\b|aircraft|vessel|hospital|centre|center|solar|project|civil|warehouse|vehicle|container"), ("group", r"subsidiar|invest")]
f2 = lambda x: float(x.replace(",", ""))


def crore(m):
    return round(f2(m[1]) * UNIT[re.sub("s$", "", m[2].lower())], 4)


def cover(t):
    """Fresh issue, sale by holders and total in Rs crore, from the box on the cover. Only when they add up."""
    k = re.search(r"DETAILS OF (?:THE )?(?:PUBLIC )?(?:OFFER|ISSUE)(?! FOR SALE)", t, re.I)
    if not k:
        return None
    b = re.sub(r"\s+", " ", t[k.start():])
    b = re.split(r"RISKS? IN RELATION|DETAILS OF (?:THE )?OFFER FOR SALE|DETAILS OF (?:THE )?(?:SELLING|OFS)|OFS:|The Offer for Sale", b, maxsplit=1)[0][:2600]
    A = [crore(m) for m in MONEY.finditer(b)]
    kind = re.sub(r"\s+", " ", b[:900]).lower()
    near = lambda x, y: abs(x - y) <= max(.02, .002 * y)
    for i in range(len(A) - 2):
        x, y, z = A[i:i + 3]
        if min(x, y) > 0 and near(x + y, z):
            return {"fresh": x, "sale": y, "total": z}
    nil = r"\bnil\b|not applicable|\bn\.? ?a\.?\b|\bna\b"
    if len(A) >= 2 and near(A[0], A[1]) or len(A) == 1:
        only = re.search(nil, kind)
        if only or len(A) >= 2:
            sale = re.search(r"eligib\w*.{0,400}?\b(offer for sale|fresh (?:issue|offer))\b", kind)
            before = kind[:kind.find(MONEY.search(kind)[0])] if MONEY.search(kind) else kind
            first = re.search(nil, before)                                     # "Fresh issue: not applicable" stands before the first amount
            if first or (sale and sale[1] == "offer for sale" and "entire" in kind):
                return {"fresh": 0, "sale": A[0], "total": A[0]}
            if only:
                return {"fresh": A[0], "sale": 0, "total": A[0]}
    return None


def sellers(t, sale):
    """Who sells: name, kind of holder, Rs crore, average cost a share. Kept only when it does not exceed the whole sale."""
    b = re.sub(r"\s+", " ", t)
    out = []
    for m in re.finditer(r"(?P<n>[A-Z][A-Za-z0-9&.,'’()\- ]{2,90}?)[*^#$]*\s+(?P<k>Promoter Group|Promoters?|Investors?|Other|Individual|Corporate)\s*(?:Group )?Selling ?Shareholders?\s+(?:Up ?to )?(?P<s>\d[\d,]{3,})[*^#$]*\s+Equity Shares.{0,90}?(?P<a>\d[\d,]*\.?\d*)\s*[*^#@$†]*\s*(?P<u>lakh|million|crore)s?[*^#$]*\s*(?P<c>Nil|N\.?A\.?|Negligible|₹? ?\d[\d,]*\.?\d*)?", b, re.I):
        name = re.sub(r"^.*(?:SHARE\)?\S*|ACQUISITION\S*|\(?in ₹\)?\S*|Nil|Negligible)\s+", "", m["n"]).strip(" ,.*#^")
        name = re.sub(r"^\d[\d.,]*[*^#$)]*\s*", "", name)
        c = m["c"] and re.sub(r"[₹ ,]", "", m["c"])
        out.append([name, m["k"].lower().rstrip("s"), round(f2(m["a"]) * UNIT[m["u"].lower()], 2), 0.0 if c and re.match(r"(?i)nil|negl", c) else float(c) if c and re.match(r"\d", c) else None, int(m["s"].replace(",", ""))])
    out = [r for r in out if 2 < len(r[0]) < 80]
    got = sum(r[2] for r in out)
    return (out, round(got / sale, 3)) if sale and out and got <= sale * 1.01 else ([], 0)


TAIL = re.compile(r"((?:(?:^|\s+|(?<=\)))₹?\s?(?:\d[\d,]*(?:\.\d+)?|-|–|—|nil)[*#^†]*(?:\s?\(\d\))?)+)$", re.I)
SKIP = re.compile(r"(?i)^[)\]*#^(\d]*\)?$|^(?:s(?:r|l)?\.?\s*no\.?|no\.?|particulars|estimated|amount|\(?(?:in )?₹|objects?$|from)")
FALSE = re.compile(r"(?i)receivable|revenue|litigation|excise|equity shares? (?:of|up)|outstanding as (?:of|on)|cash equivalent|gross proceeds|expenses in relation|bank guarantee|% of")


def uses(t, draft=False):
    """The table 'Utilisation of net proceeds': [what, Rs crore] lines that add up to the printed total, else None. One of them has to be the general purposes line, which nearly every issue has: other tables in the chapter do not."""
    nets = {f2(m[1]) for m in re.finditer(r"net\s*(?:issue |offer |fresh issue )?proceeds[^\d\n]{0,40}(?:\(\d\))?\s*(\d[\d,]*\.\d+)", t, re.I)}
    for k in re.finditer(r"(?:utili[sz]ation of (?:the )?net (?:issue |offer |fresh issue )?proceeds|proposed to be utili[sz]ed|proposes? to utili[sz]e the net proceeds|requirements? of funds?|utili[sz]ed in the following manner|objects of the (?:fresh )?(?:issue|offer)|\bparticulars\b)", t, re.I):
        b = t[max(0, k.start() - 90) if k[0].lower() == "particulars" else k.start():k.start() + 5200]
        u = re.search(r"(?:₹|Rs\.?|INR|`|amount)[^.;]{0,24}?\b(lakh|lac|million|mn|crore)s?\b|\bin (lakh|million|crore)s?\b", b, re.I)
        if not u:
            continue
        scale, rows, buf = UNIT[(u[1] or u[2]).lower()], [], ""
        for x in b[u.end():].split("\n"):
            x = re.sub(r"[\x00-\x1f\ufffe\uffff]", "", x).strip()
            x = re.sub(r"\s+\(?\d{1,3}(?:\.\d+)?\s?%\)?$", "", x)              # a last column with the share of the total
            if not x or SKIP.match(x) and not re.search(r"\d{2,}(?:,\d+)*\.\d+$", x):
                continue
            m = TAIL.search(x)
            nums = [f2(re.sub(r"[*#^†]+.*$|\(\d\)", "", v)) if v[:1].isdigit() else 0.0 for v in re.sub(r"[₹]\s?|(?<=\d)\s?\(\d\)", " ", m[1]).split() if re.match(r"\d|[-–—]|nil", v, re.I)] if m else []
            if not any(n >= 1 or 0 < n < 1 for n in nums) or len(nums) == 1 and (1990 <= nums[0] <= 2040 or nums[0] < 10 and "." not in m[1]):
                nums = []                                                      # a year or a plant number at the end of a line of text
            if re.match(r"(?i)^sub.?total", x):
                continue
            if not nums and re.match(r"(?i)^net\s*(?:issue |offer |fresh issue )?proceeds", x):
                buf = ""                                                       # the last words of a column heading
                continue
            if re.match(r"(?i)^(?:grand |sub)?\s?total|^net\s*(?:issue |offer |fresh issue )?proceeds|^aggregate", x):
                for c in range(len(nums)):
                    for R in (rows, [r for r in rows if not r[2]]):             # "(i), (ii)" under an item are parts of it
                        if R and nums[c] > 0 and all(len(r[1]) > c for r in R) and abs(sum(r[1][c] for r in R) - nums[c]) <= max(.06, nums[c] * .0005) and any(re.search(r"general (?:corporate|purpose)", r[0], re.I) for r in R) and not any(FALSE.search(r[0]) for r in R):
                            yield [[r[0], round(r[1][c] * scale, 2)] for r in R if r[1][c]]
                break
            if draft and rows and re.search(r"general (?:corporate|purpose).{0,60}\[?\s*●", f"{buf} {x}", re.I):       # a red herring prospectus leaves this one open until the price is fixed
                yield [[r[0], round(r[1][0] * scale, 2)] for r in rows if r[1][0] and not r[2]]
                break
            if nums:
                w = re.sub(r"\s+", " ", f"{buf} {x[:m.start()]}").strip()
                sub = bool(re.match(r"\s*(?:\((?:[ivx]+|[a-h])\)|[a-h]\.)\s", w))
                w = re.sub(r"^(?:sr?\.?\s*)?(?:no\.?\s*)?[(\[]?(?:\d{1,2}|[ivx]{1,4}|[a-h])[.)\]]*\s+", "", w, flags=re.I)
                if len(w) < 6 or len(rows) > 14 or re.match(r"(?i)gross proceeds|less\b", w):
                    break
                rows.append([re.sub(r"[*#^]+|\(\d\)?", "", w).strip(" ;,."), nums, sub])
                buf = ""
                if re.search(r"general (?:corporate|purpose)", w, re.I):          # a table without a total line: its sum has to be the net proceeds printed elsewhere on the page
                    for c in range(len(nums)):
                        if all(len(r[1]) > c for r in rows) and any(abs(sum(r[1][c] for r in rows) - v) <= .06 for v in nets) and len(rows) > 1 and not any(FALSE.search(r[0]) for r in rows):
                            yield [[r[0], round(r[1][c] * scale, 2)] for r in rows if r[1][c]]
            else:
                buf = f"{buf} {x}"[-420:]


def kind(w):
    return next((k for k, p in KINDS if re.search(p, w, re.I)), "other")


def read(path):
    import pypdfium2 as P
    d = P.PdfDocument(str(path))
    tx = lambda i: d[i].get_textpage().get_text_range().replace("\r", "")
    n = len(d)
    head = "\n".join(tx(i) for i in range(min(4, n)))
    c = cover(head) or cover("\n".join(tx(i) for i in range(4, min(10, n))))
    out = {"pages": n, "cover": c}
    if c and c["sale"]:
        out["sellers"], out["shown"] = sellers(head, c["sale"])
    p = re.search(r"(?:offer|issue) price (?:of|is|was)\s*(?:₹|Rs\.?|`)\s*" + N, re.sub(r"\s+", " ", head), re.I)
    out["price"] = p and f2(p[1])
    if c and c["fresh"]:
        for i in range(40, min(n, 330)):
            t = tx(i)
            if not re.search(r"net\s*(?:issue |offer |fresh issue )?proceeds", t, re.I) or not re.search(r"general corporate|repay|working capital|capital expenditure", t, re.I):
                continue
            r = next((r for r in uses(t + "\n" + (tx(i + 1) if i + 1 < n else "")) if c["fresh"] * .55 <= sum(x[1] for x in r) <= c["fresh"] * 1.002), None)
            if r:
                out |= {"uses": [[w, a, kind(w)] for w, a in r], "at": i + 1, "net": round(sum(x[1] for x in r), 2)}
                break
    return out


def offer(text, top):
    """Fresh money and sale by holders in Rs crore from the exchange's one-line description; share counts are taken at the top of the price band."""
    t = re.sub(r"\s+", " ", text or "")
    t = re.split(r"(?i)\(? ?\b(?:including|includes|anchor|employees? reservation)\b(?!.{0,60}(?:fresh|offer for sale))", t)[0]      # what is set aside for staff or anchors is part of the offer, never its size
    cut = re.search(r"offer (?:for|of) sale", t, re.I)
    parts = {"fresh": t[:cut.start()] if cut else t, "sale": t[cut.start():] if cut else ""}
    if not re.search(r"fresh", parts["fresh"], re.I) and not (cut and re.search(r"\d", parts["fresh"])):
        parts["fresh"] = ""
    out = {}
    for k, x in parts.items():
        m, n = MONEY.search(x), re.search(r"(\d[\d,]{5,})", x)
        out[k] = round(crore(m), 2) if m else round(f2(n[1]) * top / 1e7, 2) if n and top else 0.0 if not x else None
    return out | {"total": round(out["fresh"] + out["sale"], 2)} if None not in out.values() and out["fresh"] + out["sale"] > 0 else None


def second(r):
    """The size worked out another way: the shares on offer in the exchange's book, with the anchors' shares, at the price. Rs crore, or None."""
    n, top = ((r["bids"] or {}).get("total") or [0, 0, 0])[2], r["price"] or (r["band"] or [None])[-1]
    a = re.search(r"(?i)anchor[^.;]{0,60}?(\d[\d,]{5,})", r["size"] or "")
    return round((n + (int(a[1].replace(",", "")) if a else 0)) * top / 1e7, 1) if n and top else None


def draft(path, top, off):
    """What a red herring prospectus already fixes: who sells and which plans have a figure."""
    import pypdfium2 as P
    d = P.PdfDocument(str(path))
    tx = lambda i: d[i].get_textpage().get_text_range().replace("\r", "").replace("•", "●")
    out = {}
    head = re.sub(r"\s+", " ", "\n".join(tx(i) for i in range(min(4, len(d)))))
    S = []
    for m in re.finditer(r"([A-Z][A-Za-z0-9&.,'’()\- ]{2,90}?)[*^#$]*\s+(Promoter Group|Promoters?|Investors?|Other|Individual|Corporate)\s*(?:Group )?Selling ?Shareholders?\s+(?:Up ?to )?(\d[\d,]{3,})[*^#$]*\s+Equity Shares.{0,110}?(?:million|lakhs?|crore)\s*(Nil|N\.?A\.?|Negligible|₹? ?\d[\d,]*\.?\d*)?", head, re.I):
        name = re.sub(r"^.*(?:\(IN ₹\)\S*|SHARE\)?\S*|ACQUISITION\S*|Nil|Negligible)\s+", "", m[1]).strip(" ,.*#^")
        name = re.sub(r"^\d[\d.,]*[*^#$)]*\s*", "", name)
        c, n = m[4] and re.sub(r"[₹ ,]", "", m[4]), int(m[3].replace(",", ""))
        S.append([name, m[2].lower().rstrip("s"), round(n * top / 1e7, 2), 0.0 if c and re.match(r"(?i)nil|negl", c) else float(c) if c and re.match(r"\d", c) else None, n])
    if off and off["sale"] and S and sum(x[2] for x in S) <= off["sale"] * 1.02:
        out |= {"sellers": S, "shown": round(sum(x[2] for x in S) / off["sale"], 3)}
    if off and off["fresh"]:
        for i in range(40, min(len(d), 330)):
            t = tx(i)
            if "●" in t and re.search(r"net\s*(?:issue |offer |fresh issue )?proceeds", t, re.I) and re.search(r"general corporate", t, re.I):
                r = next((r for r in uses(t + "\n" + (tx(i + 1) if i + 1 < len(d) else ""), True) if 0 < sum(x[1] for x in r) <= off["fresh"]), None)
                if r:
                    return out | {"uses": [[w, a, kind(w)] for w, a in r], "at": i + 1, "open": round(off["fresh"] - sum(x[1] for x in r), 2)}
    return out


def one(a):
    u, f = a
    try:
        return u, read(f)
    except Exception as e:                                                      # one bad file must not stop the others: it is listed as unread
        return u, {"bad": f"{type(e).__name__}: {e}"[:120]}


def build(some=None):
    from concurrent.futures import ProcessPoolExecutor
    L, M = {r["url"]: r for r in wanted(json.loads((RAW / "list.json").read_text(encoding="utf-8")))}, json.loads((RAW / "manifest.json").read_text(encoding="utf-8"))
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    mark = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    keep = old.get("issues", {}) if old.get("mark") == mark else {}
    todo = [(u, RAW / "pdf" / M[u]["file"]) for u in L if "file" in M.get(u, {}) and u not in keep][:some]
    with ProcessPoolExecutor(4) as ex:
        for u, r in ex.map(one, todo):
            keep[u] = {k: L[u][k] for k in ("name", "on", "isin")} | {"pdf": M[u]["pdf"]} | r
    out = {"mark": mark, "made": datetime.now().isoformat(timespec="seconds"), "issues": keep}
    if some is None:
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    I = list(keep.values())
    print("prospectuses", len(I), "| offer read", sum(bool(x.get("cover")) for x in I), "| fresh money", sum(bool((x.get("cover") or {}).get("fresh")) for x in I), "| uses read", sum(bool(x.get("uses")) for x in I), "| sellers", sum(bool(x.get("sellers")) for x in I), "of", sum(bool((x.get("cover") or {}).get("sale")) for x in I), "| unreadable", sum("bad" in x for x in I))
    return keep


# ---------- live: what is open, coming or just listed ----------
NSE, GREY = "https://www.nseindia.com", "https://www.investorgain.com"
LIVE, BOOK = RAW / "live", ROOT / "data/processed/ipo_live.json"
WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BUYER = [("qib", r"^qualified inst"), ("fii", r"^foreign inst"), ("mf", r"^mutual fund"), ("nii", r"^non inst\w+ (?:investors?|bidders?)\s*$"), ("retail", r"^retail"), ("staff", r"^employee"), ("holders", r"^shareholder"), ("total", r"^total")]


def nse():
    """A session with the exchange's web pages: call it with a path."""
    import http.cookiejar
    o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def get(path, kind="application/json"):
        r = o.open(urllib.request.Request(NSE + path, headers={"User-Agent": WEB, "Accept": kind, "Accept-Language": "en-US,en;q=0.9", "Referer": NSE + "/market-data/all-upcoming-issues-ipo"}), timeout=30)
        b = r.read()
        time.sleep(1.1)
        return b
    get("/market-data/all-upcoming-issues-ipo", "text/html")
    return lambda path: json.loads(get(path))


def flat(url):
    """The data a page of InvestorGain is drawn from."""
    t = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]}), timeout=30).read().decode("utf-8", "replace")
    time.sleep(1.8)
    out = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', t, re.S):
        try:
            out.append(json.loads('"' + m[1] + '"'))
        except ValueError:
            pass
    return "".join(out)


def demand(rows):
    """Times bid for each kind of buyer, and the shares funds asked for."""
    out = {}
    for r in rows or []:
        k = next((k for k, p in BUYER if re.search(p, (r.get("category") or "").strip(), re.I)), None)
        n = lambda v: float(v) if v not in (None, "", "-") else None
        if k and k not in out:
            out[k] = [n(r.get("noOfTotalMeant") or r.get("noOfTime")), n(r.get("noOfSharesBid") or r.get("noOfsharesBid")), n(r.get("noOfShareOffered") or r.get("noOfSharesOffered"))]
    return out if (out.get("total") or [0])[0] else {}


def day(v):
    for f in ("%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime((v or "").strip().title(), f).strftime("%Y-%m-%d")
        except ValueError:
            pass


def live(everything=False):
    LIVE.mkdir(parents=True, exist_ok=True)
    (LIVE / "book").mkdir(exist_ok=True)
    (LIVE / "grey").mkdir(exist_ok=True)
    today, get = datetime.now().strftime("%Y-%m-%d"), nse()
    L = {n: get(p) for n, p in (("current", "/api/ipo-current-issue"), ("coming", "/api/all-upcoming-issues?category=ipo"), ("past", "/api/public-past-issues"))}
    (LIVE / f"lists_{today}.json").write_text(json.dumps(L, ensure_ascii=False), encoding="utf-8")
    since = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
    want = {r["symbol"]: None for r in [*L["current"], *L["coming"]] if (r.get("series") or "EQ").upper() in ("EQ", "EQUITY")}
    want |= {r["symbol"]: day(r["ipoEndDate"]) for r in L["past"] if r["securityType"] == "Equity" and (day(r["ipoEndDate"]) or "") >= since}
    for s, end in want.items():                                                # an offer that closed two days ago or more is final: asked for once
        f = LIVE / "book" / f"{s}.json"
        if f.exists() and json.loads(f.read_text(encoding="utf-8")).get("final"):
            continue
        q = urllib.parse.quote(s)
        try:
            d = {"detail": get(f"/api/ipo-detail?symbol={q}&series=EQ"), "all": get(f"/api/ipo-active-category?symbol={q}"), "at": datetime.now().isoformat(timespec="seconds"), "final": bool(end and end <= (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d"))}
            f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError) as e:
            print("failed:", s, type(e).__name__, str(e)[:80], flush=True)
    try:
        grey(everything, today)
    except (OSError, ValueError, KeyError) as e:
        print("grey market quotes not read:", type(e).__name__, str(e)[:80])
    assemble()


def drafts(rows):
    """Red herring prospectuses of offers without a final one: {symbol: {pdf, on, ...what it fixes}}."""
    f = LIVE / "drafts.json"
    D = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    need = [r for r in rows if not r["pros"] and r["sym"] not in D and (r["close"] or "9") >= (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")]
    for r in rows:                                                             # the size is read better than when the draft was: read the stored file again
        o, p = offer(r["size"], r["price"] or (r["band"] or [None])[-1]), RAW / "rhp" / f"{r['sym']}.pdf"
        if r["sym"] in D and not r["pros"] and D[r["sym"]].get("off") != o and p.exists():
            D[r["sym"]] = {k: D[r["sym"]][k] for k in ("pdf", "on", "sha256")} | {"off": o} | draft(p, r["price"] or (r["band"] or [None])[-1], o)
            f.write_text(json.dumps(D, ensure_ascii=False, indent=0), encoding="utf-8")
    if not need:
        return D
    q = {"nextValue": 1, "next": "n", "search": "", "fromDate": "", "toDate": "", "fromYear": "", "toYear": "", "deptId": "", "sid": 3, "ssid": 15, "smid": 11, "ssidhidden": 15, "intmid": -1, "sText": "Filings", "ssText": "Public Issues", "smText": "Red Herring Documents filed with ROC", "doDirect": 0}
    t = fetch(SITE + "/sebiweb/ajax/home/getnewslistinfo.jsp", urllib.parse.urlencode(q).encode()).decode("utf-8", "replace")
    L = {}
    for d, u, b in re.findall(r"<td>\s*([A-Z][a-z]{2} \d{2}, \d{4})\s*</td>.*?href=['\"]([^'\"]+/filings/public-issues/[^'\"]+)['\"][^>]*>(.*?)<", t, re.S):
        if not re.search(r"(?i)addend|corrigend", b):
            L.setdefault(plain(name_of(re.sub(r"\s+", " ", html.unescape(b)).strip())), (d, urllib.parse.urljoin(SITE, u)))
    (RAW / "rhp").mkdir(exist_ok=True)
    for r in need:
        k = plain(r["name"])
        hit = L.get(k) or next((v for n, v in L.items() if n and (n.startswith(k) or k.startswith(n))), None)
        if not hit:
            continue
        try:
            m = re.search(r"(https://www\.sebi\.gov\.in/sebi_data/attachdocs/[^'\"&]+\.pdf)", fetch(hit[1]).decode("utf-8", "replace"), re.I)
            b = fetch(m[1])
            p = RAW / "rhp" / f"{r['sym']}.pdf"
            p.write_bytes(b)
            top = r["price"] or (r["band"] or [None])[-1]
            D[r["sym"]] = {"pdf": m[1], "on": datetime.strptime(hit[0], "%b %d, %Y").strftime("%Y-%m-%d"), "sha256": hashlib.sha256(b).hexdigest(), "off": offer(r["size"], top)} | draft(p, top, offer(r["size"], top))
        except Exception as e:                                                  # one draft that cannot be read is left for the next run
            print("draft not read:", r["sym"], type(e).__name__, str(e)[:80])
    f.write_text(json.dumps(D, ensure_ascii=False, indent=0), encoding="utf-8")
    return D


def table(t):
    k = t.find('"~id":')
    return json.JSONDecoder().raw_decode(t[t.rfind("[{", 0, k):])[0] if k > 0 else []


def grey(everything, today):
    """Quotes day by day for every main-board offer on the live list; `all` also reads the last year's once."""
    A = table(flat(GREY + "/report/live-ipo-gmp/331/"))
    P = table(flat(GREY + "/report/ipo-gmp-performance-tracker/377/"))
    (LIVE / f"grey_{today}.json").write_text(json.dumps({"live": A, "past": P}, ensure_ascii=False), encoding="utf-8")
    rows = [(r["~id"], r["~urlrewrite_folder_name"], r["~Str_Listing"], True) for r in A if r["~IPO_Category"] == "IPO"]
    rows += [(r["~id"], r["~URLRewrite_Folder_Name"], day(re.sub(r"-(\d\d)$", r"-20\1", r["Listing Dt"])), False) for r in P if r["~IPO_Category"] == "IPO"] if everything else []
    seen = set()
    for i, path, listed, _ in rows:
        f = LIVE / "grey" / f"{i}.json"
        if i in seen or f.exists() and json.loads(f.read_text(encoding="utf-8")).get("final"):
            continue
        seen.add(i)
        try:
            t = flat(GREY + path.replace("/gmp/", "/ipo/"))
        except OSError as e:
            print("failed:", path, str(e)[:60], flush=True)
            continue
        k = t.find('"gmpData":')
        g = json.JSONDecoder().raw_decode(t[k + 10:].lstrip())[0] if k > 0 else []
        q = [[day(x["gmp_date"]), float(x["gmp"])] for x in g or [] if x.get("gmp") not in (None, "", "-", "--") and day(x["gmp_date"])]
        f.write_text(json.dumps({"id": i, "path": path, "listed": listed, "quotes": sorted({a: [a, b] for a, b in reversed(q)}.values()), "at": datetime.now().isoformat(timespec="seconds"), "final": bool(listed and listed < today)}, ensure_ascii=False), encoding="utf-8")


def prices(want):
    """Prices of each symbol from the exchange's daily files since it listed: {symbol: [first day, open, close, last day, close, gap]}. gap = the exchange's own
    'previous close' was reset on some day or the price jumped past the 20% daily limit (a split or bonus), so the first and the last price are not on one footing."""
    import csv, io, zipfile
    F = {re.search(r"_(20\d{6})_F_", p.name)[1]: p for p in (ROOT / "data/raw/bhavcopy_cm").glob("*/*_F_*.zip")}
    W = {s: d.replace("-", "") for s, d in want.items() if d}
    out, prev = {}, {}
    for d in sorted(F):
        if not W or d < min(W.values()):
            continue
        z = zipfile.ZipFile(F[d])
        for r in csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8", "replace"))):
            s = r["TckrSymb"]
            if s not in W or d < W[s] or r.get("SctySrs") not in ("EQ", "BE", "BZ"):
                continue
            c, iso = float(r["ClsPric"]), f"{d[:4]}-{d[4:6]}-{d[6:]}"
            if s not in out:
                if d == W[s]:
                    out[s] = [iso, float(r["OpnPric"]), c, iso, c, False]
            else:
                out[s][3:5] = [iso, c]
                out[s][5] |= abs(float(r["PrvsClsgPric"]) / prev[s] - 1) > .02 or not .78 < c / prev[s] < 1.22
            prev[s] = c
    return out


def assemble():
    """One row for every main-board offer of the last year, from the files on disk."""
    L = json.loads(max(LIVE.glob("lists_*.json"), key=lambda p: p.name).read_text(encoding="utf-8"))
    g = max(LIVE.glob("grey_*.json"), key=lambda p: p.name, default=None)
    G = json.loads(g.read_text(encoding="utf-8")) if g else {"live": [], "past": []}
    I = json.loads(OUT.read_text(encoding="utf-8"))["issues"]
    pros = {}
    for u, x in I.items():
        pros.setdefault(plain(x["name"]), u)
    info = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in (LIVE / "grey").glob("*.json")}
    idx = {plain(re.sub(r"<[^>]+>.*", "", r.get("~ipo_name") or r["IPO"])): r for r in [*G["past"], *G["live"]]}
    rows = {}
    for r in [*L["past"][::-1], *L["coming"], *L["current"]]:
        s = r["symbol"]
        f = LIVE / "book" / f"{s}.json"
        if not f.exists():
            continue
        b = json.loads(f.read_text(encoding="utf-8"))
        T = {(x.get("title") or "").strip().lower(): (x.get("value") or "").strip(' "') for x in (b["detail"].get("issueInfo") or {}).get("dataList", [])}
        band = [f2(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", (r.get("priceRange") or r.get("issuePrice") or "").replace("Rs.", ""))]
        price = f2(r["issuePrice"].strip()) if re.fullmatch(r"\s*\d[\d,.]*\s*", r.get("issuePrice") or "") else None
        name = r.get("company") or r.get("companyName")
        k = plain(name)
        q = idx.get(k) or next((v for n, v in idx.items() if n and (k.startswith(n + " ") or n.startswith(k + " "))), None)
        h = info.get(str(q["~id"])) if q else None
        rows[s] = {"sym": s, "name": name.strip(), "open": day(r.get("ipoStartDate") or r.get("issueStartDate")), "close": day(r.get("ipoEndDate") or r.get("issueEndDate")), "listed": day(r.get("listingDate")), "band": band[:2], "price": price,
                   "kind": r.get("issueType"), "size": T.get("issue size"), "lot": next((int(m[1].replace(",", "")) for v in [T.get("bid lot") or T.get("market lot") or ""] for m in [re.match(r"(\d[\d,]*)", v)] if m), None), "leads": T.get("book running lead managers"), "registrar": T.get("name of the registrar"),
                   "bids": demand(b["all"].get("dataList")) or demand(b["detail"].get("bidDetails")), "bids_at": b["at"], "final": b["final"], "grey": h["quotes"] if h else [], "grey_url": GREY + h["path"] if h else None, "pros": pros.get(k)}
    for s, p in prices({s: r["listed"] for s, r in rows.items() if r["listed"]}).items():
        rows[s]["first"] = p[1:3]
        rows[s]["last"] = None if p[5] else [p[4], p[3]]
    D = drafts(list(rows.values()))
    for s, r in rows.items():
        r["offer"] = offer(r["size"], r["price"] or (r["band"] or [None])[-1])
        r["second"] = second(r)
        if r["offer"] and r["second"] and r["final"] and r["close"] and not .8 < r["second"] / r["offer"]["total"] < 1.25:      # two readings of one offer disagree: show neither
            r["offer"], r["unclear"] = None, True
        r["draft"] = D.get(s) if not r["pros"] else None
    BOOK.write_text(json.dumps({"made": datetime.now().isoformat(timespec="seconds"), "rows": sorted(rows.values(), key=lambda r: r["open"] or "", reverse=True)}, ensure_ascii=False, indent=0), encoding="utf-8")
    R = list(rows.values())
    print("offers", len(R), "| demand", sum(bool(r["bids"]) for r in R), "| grey", sum(bool(r["grey"]) for r in R), "| prospectus", sum(bool(r["pros"]) for r in R), "| listing price", sum("first" in r for r in R))


def selftest():
    o = offer("Initial Public offer comprising of Fresh issue aggregating up to Rs. 3,000.00 million and Offer for Sale of up to 12,736,000 Equity shares (Anchor Allocation portion of 1,23,11,365 Equity Shares)", 106)
    want = (("Initial Public Offer comprising of Offer for Sale of upto 126,436,650 Equity Shares (including Employee Reservation Portion aggregating up to Rs. 700 million and Anchor Portion of 37,793,739 Equity Shares)", 1785, 0.0, 22568.94),
            ("Initial Public offer comprising of Fresh issue aggregating up to Rs. 4,250 million and Offer for Sale of up to 7,12,25,656 Equity Shares (Including Eligible Employee Reservation portion aggregating up to Rs. 40 million and Anchor reservation portion of 4,69,61,517 Equity Shares)", 100, 425.0, 712.26),
            ("Initial Public offering comprising of Fresh issue aggregating up to Rs. 12,000 million and Offer for sale aggregating up to Rs. 22,095 million (Including Eligible Employee Reservation portion aggregating up to Rs. 22.50 million)", 98, 1200.0, 2209.5),
            ("Initial public offering comprising of aggregating up to Rs. 7500 million and offer for sale up to 10,04,94,200 Equity Shares (including Anchor portion of 9,63,24,729 Equity Shares)", 34, 750.0, 341.68),
            ("Initial Public offer comprising of Fresh issue up to 9,897,000 and offer for sale up to 1,350,000 Equity Shares (including Anchor portion of 33,74,100 Equity Shares)", 100, 98.97, 13.5),
            ("Initial Public Offer comprising of Fresh Issue of up to 27,00,00,000 equity shares (including Employee Reservation Portion aggregating up to Rs. 5,000 million)", 1000, 27000.0, 0.0))
    for t, p, a, b in want:
        x = offer(t, p)
        assert (x["fresh"], x["sale"]) == (a, b), (x, t)
    assert o == {"fresh": 300.0, "sale": 135.0, "total": 435.0} and offer("Initial Public Offering comprising of Offer of sale up to 16,191,500 Equity Shares.", 337)["fresh"] == 0
    r = next(uses("Utilisation of Net Proceeds\n(₹ in million)\nParticulars Amount\nRepayment of borrowings 1,500.00\nFunding working capital 700.00\nGeneral corporate purposes(1) [●]\nNet Proceeds [●]\n", True))
    assert [x[1] for x in r] == [150.0, 70.0]
    t = "DETAILS OF THE OFFER TYPE FRESH ISSUE Fresh Issue and Offer for Sale 100 Equity Shares aggregating to ₹ 39,879.65 Lakhs 1,33 Equity Shares aggregating to ₹ 18,399.95 Lakhs 4,22 Equity aggregating to ₹ 58,279.60 Lakhs Eligib"
    assert cover(t) == {"fresh": 398.7965, "sale": 183.9995, "total": 582.796}
    assert cover("DETAILS OF THE ISSUE TYPE Fresh Issue up to ₹1415.70 million NIL Up to 14 ₹1415.70 million")["sale"] == 0
    r = next(uses("UTILISATION OF NET PROCEEDS\nin the following manner:\n(₹ in million)\nParticulars Amount\nRepayment and/or pre-payment, in full or part, of certain borrowings 800.00\nFunding of capital expenditure towards purchase of plant and\nmachineries 506.11\nGeneral Corporate Purposes(1) 0.26\nGrand Total(1) 1,306.37\n"))
    assert [x[1] for x in r] == [80.0, 50.61, .03] and [kind(x[0]) for x in r] == ["loans", "build", "open"]
    assert not list(uses("UTILISATION OF NET PROCEEDS\n(₹ in million)\nLoans repaid 700.00\nGeneral corporate purposes 100.00\nTotal 900.00\n"))                   # does not add up: nothing
    s, w = sellers("Yashpal Sharma Promoter Selling Shareholder 71,20,690 Equity Shares bearing face value of ₹ 10/- each aggregating to ₹ 9,826.55 Lakhs NIL Tarun Sharma Promoter Selling Shareholder 24,60,000 Equity Shares bearing face value of ₹ 10/- each aggregating to ₹ 3,394.80 Lakhs NIL", 132.2135)
    assert [x[0] for x in s] == ["Yashpal Sharma", "Tarun Sharma"] and w == 1 and s[0][3] == 0
    print("fetch_ipo selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:] or ["run"]
    if a[0] == "list":
        L = listing(); print(len(L), L[0]["on"], L[-1]["on"], len(wanted(L)))
    elif a[0] == "run":
        run()
    elif a[0] == "build":
        build(int(a[1]) if len(a) > 1 else None)
    elif a[0] == "live":
        live("all" in a)
    elif a[0] == "daily":                                                        # worker job: new prospectuses, then today's offers, bids and quotes
        run()
        build()
        live()
    elif a[0] == "assemble":
        assemble()
    elif a[0] == "selftest":
        selftest()
