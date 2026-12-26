"""The clients' copy of the fund desk, inside Streamlit. Read-only: it answers questions from a packed database and stores nothing about the reader.

Anyone with the link can read it. To make the app ask for a code, put codes into its Secrets on Streamlit, never in this repository:
    [codes]
    "Client name" = "a long code you made up"

What a reader types stays in their browser. To let people save it for good as well, add a private GitHub repository and one code a person. Looking
stays open to everyone; saving never is. Writers see and change their own lists, admins everybody's:
    [ledger]
    repo = "owner/name-of-the-private-repository"
    token = "a GitHub key that can write to that one repository and nothing else"
    [writers]
    "Client name" = "a long code"
    [admins]
    "Your name" = "another long code"
"""
import base64
import gc
import gzip
import hashlib
import hmac
import json
import lzma
import os
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.request
import zipfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")                              # one small machine: more threads only cost memory
import streamlit as st
from streamlit.components.v1 import declare_component

HERE = Path(__file__).resolve().parent
DAYS, KEEP = 14, 180                                                           # how long one sign-in lasts in a browser: for looking, for saving
EVERY = 900                                                                    # seconds between two looks for newer figures
SHORT = 10                                                                     # a code shorter than this is not accepted as set up
DAYLONG = {"lab", "labusual", "labpage", "labs", "mirror", "claims", "proof", "proofweeks", "whatif", "bonds", "bondfelt", "ffund", "hrisk", "hfield", "company_universe", "caps", "assume", "assumepe", "edge"}
OWNER = {"sync", "method", "graduation", "blockers", "compliance"}                       # pages that are not in this copy
st.set_page_config(page_title="Fund desk", page_icon=str(HERE / "web/vendor/icon-192.png"), layout="wide", initial_sidebar_state="collapsed")


@st.cache_resource(show_spinner=False)
def shelf():
    return {"lock": threading.Lock(), "built": None, "repo": None, "ready": None, "looking": False, "looked": 0, "tries": {}}


def desk():
    """The open desk, shared by every visitor. Newer figures replace it while the app keeps running: from a new upload of the project, or from its release page every night."""
    H, man = shelf(), json.loads((HERE / "db/manifest.json").read_text(encoding="utf-8"))
    if H["repo"] != man["built"]:                                              # the first visit after a start, or a new version of the project
        with st.spinner("Opening the desk. The first visit takes a minute or two."), H["lock"]:
            if H["repo"] != man["built"]:
                H.update(ready=None, looked=time.time())
                take(H, look(man), man)
                H["repo"] = man["built"]
    elif H["ready"]:
        with st.spinner("Loading tonight's figures. This takes a few seconds."), H["lock"]:
            if H["ready"]:
                new, H["ready"] = H["ready"], None
                take(H, new, man)
    elif time.time() - H["looked"] > EVERY and not H["looking"]:
        H.update(looking=True, looked=time.time())

        def later(now=H["man"], repo=man["built"]):
            try:
                new = look(now)
                if new and H["repo"] == repo:
                    H["ready"] = new
            finally:
                H.update(looking=False, looked=time.time())
        threading.Thread(target=later, daemon=True).start()
    return H


def take(H, new, man):
    """Open the newer figures; if they do not open, go back to the ones that came with the project."""
    if new:
        try:
            return swap(H, new)
        except Exception:
            traceback.print_exc()
    swap(H, man)


def swap(H, man):
    if H.get("pool"):                                                             # let go of the old figures and code first, so the two are never in memory together
        H.pop("pool").shutdown(wait=True)
        H.pop("answer", None)
        for k, m in list(sys.modules.items()):
            if str(getattr(m, "__file__", None) or "").startswith((str(HERE / "dashboard"), str(HERE / "scripts"))):
                del sys.modules[k]
                m.__dict__.clear()                                             # idle threads still point at the old code; without this every update kept 280 MB
        gc.collect()
    H.update(answer=opened(man), pool=ThreadPoolExecutor(4), built=man["built"], man=man)


def there(man, rel):
    """Is this very file already unpacked?"""
    dst = HERE / rel
    mark = dst.with_name(dst.name + ".from")
    return dst.exists() and dst.stat().st_size == man["files"][rel]["bytes"] and mark.exists() and mark.read_text() == man["built"]


def look(man):
    """Newer figures from the project's release page, downloaded, checked and unpacked beside the ones in use. None when there are none, when they
    belong to another version of the pages, or when anything about them is wrong: the desk then stays with what it has."""
    box = HERE / "next"
    try:
        def get(name):
            with urllib.request.urlopen(urllib.request.Request(man["from"] + name, headers={"User-Agent": "fund-desk"}), timeout=60) as r:
                return r.read()
        new = json.loads(get("manifest.json"))
        if new["code"] != man["code"] or new["built"] <= man["built"]:
            return None
        if all(there(new, rel) for rel in new["files"]):
            return new
        shutil.rmtree(box, ignore_errors=True)
        for rel, f in new["files"].items():
            dst = box / rel
            if box.resolve() not in dst.resolve().parents:
                raise ValueError(f"{rel} points outside the app")
            dst.parent.mkdir(parents=True, exist_ok=True)
            with dst.open("wb") as out:
                for p in f["parts"]:
                    b = get(new["tag"] + p)
                    if hashlib.sha256(b).hexdigest() != new["sha"][p]:
                        raise ValueError(f"{p} did not arrive whole")
                    out.write(lzma.decompress(b) if p.endswith(".xz") else b)
            if dst.stat().st_size != f["bytes"]:
                raise ValueError(f"{rel} has the wrong size")
        return new
    except Exception as e:                                                     # no connection, or an upload is under way: the next look settles it
        print("newer figures not taken:", type(e).__name__, str(e)[:200], flush=True)
        shutil.rmtree(box, ignore_errors=True)
        return None


def opened(man):
    """Put the figures in place, load the pages' own code, and switch off what only makes sense on the owner's PC."""
    with ThreadPoolExecutor(3) as three:
        for rel, f in man["files"].items():
            dst, came = HERE / rel, HERE / "next" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            mark = dst.with_name(dst.name + ".from")
            if there(man, rel):
                continue
            if man.get("tag"):                                                     # from the release page: unpacked already
                mark.unlink(missing_ok=True)
                came.replace(dst)
                if rel.endswith(".zip"):
                    with zipfile.ZipFile(dst) as z:
                        z.extractall(HERE)
                mark.write_text(man["built"])
                continue
            tmp = dst.with_name(dst.name + ".new")
            with tmp.open("wb") as out:
                for i in range(0, len(f["parts"]), 3):                             # three at a time: about twice as fast, and never more than three in memory
                    for b in three.map(lambda p: lzma.decompress((HERE / "db" / p).read_bytes()), f["parts"][i:i + 3]):
                        out.write(b)
            tmp.replace(dst)
            mark.write_text(man["built"])
    for p in [*(HERE / "dashboard").glob("*.py"), *(HERE / "scripts").rglob("*.py"), *(HERE / "config").glob("*.json")]:      # all that boat.stamp counts
        os.utime(p, (man["stamp"], man["stamp"]))
    sys.path[:0] = [p for p in (str(HERE / "dashboard"), str(HERE / "scripts")) if p not in sys.path]
    import sqlite3

    import server
    import markets
    import statements
    import today
    built = man["built"]

    def status(con, t):
        px = today.one(con, "SELECT max(date) FROM price_daily WHERE kind = 'stock'")
        old = not px or (t.date() - today.date.fromisoformat(px)).days > 5
        return {"ok": not old, "problems": [f"Prices in this copy stop at {today.day(px) if px else 'an unknown date'}."] if old else [], "updated": built, "prices": px and today.day(px, False)}
    today.status = status
    markets.BING = False                                                       # Bing's feed and Yahoo's live prices are for one person's own reading, so they stay on the owner's PC; publishers' own feeds are open to all
    markets.one_quote = markets.bars = lambda *a, **k: None
    markets.far = lambda *a, **k: []
    markets.lookup = lambda q: {"rows": [], "error": "Only the markets on this list are in this copy."}
    markets.LIVE.q, markets.LIVE.every, markets.LIVE.at = {}, 1e9, time.time()
    said = HERE / "data/statements.db"
    if said.exists():
        def books(con, isin, *a, **k):
            c = sqlite3.connect(f"file:{said.as_posix()}?mode=ro", uri=True)
            try:
                r = c.execute("SELECT body FROM books WHERE isin = ?", (isin,)).fetchone()
            finally:
                c.close()
            return json.loads(gzip.decompress(r[0])) if r else {"found": False}
        statements.books = books
    con = sqlite3.connect(f"file:{server.DB.as_posix()}?mode=ro", uri=True)
    try:
        server.boat.load(con), server.desk.load(con)
    finally:
        con.close()
    mem, made = server.boat.mem, next((k[1] for k in server.boat.STORE["now"] if isinstance(k, tuple) and k[0] == "company_universe"), "")

    def kept(key, fn):                                                         # these are filed under the day they were made; no new prices come after midnight, so they stay good until the next figures
        if made and isinstance(key, tuple) and key[0] in DAYLONG:
            now = today.now().date().isoformat()
            key = tuple(made if k == now else k for k in key)
        return mem(key, fn)
    server.boat.mem = kept
    names = set(server.PLAIN) - OWNER
    sys.setswitchinterval(0.002)
    shelf()["ledger"] = None                                                   # new code: the store is opened again with it

    def answer(url):
        path, _, q = url.partition("?")
        try:
            if path.startswith("/api/plain/") and path[11:] in names:
                code, out = server.plain_hot(path[11:], q)
                kind = "application/json"
            elif path.startswith("/api/sheet/") and path[11:].removesuffix(".csv") in markets.SHEETS:
                code, out, *t = server.sheet(path[11:].removesuffix(".csv"), server.parse_qs(q))
                kind = t[0] if t else "application/json"
            else:
                code, out, kind = 404, {"error": "This page is not part of this copy."}, "application/json"
        except KeyError:
            code, out, kind = 404, {"error": "Not found."}, "application/json"
        except Exception:
            traceback.print_exc()                                              # the reason goes to the app's log, not to the reader
            code, out, kind = 500, {"error": "That did not work. Try again in a minute."}, "application/json"
        return pack(code, out, kind)
    return answer


def pack(code, out, kind="application/json"):
    b = out if isinstance(out, bytes) else json.dumps(out, default=str).encode()
    z = len(b) > 2000
    return {"s": code, "t": kind, "z": z, "b": base64.b64encode(gzip.compress(b, 4)).decode() if z else b.decode()}


def savers():
    """{"repo", "token", "codes": name -> code, "admins"} from Secrets, or None when saving online is not set up."""
    try:
        s = {k: {str(a): str(b).strip() for a, b in dict(st.secrets[k]).items()} if k in st.secrets else {} for k in ("ledger", "writers", "admins")}
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError, TypeError, ValueError):
        return None
    C = {k: v for k, v in {**s["writers"], **s["admins"]}.items() if len(v) >= SHORT}
    return {**s["ledger"], "codes": C, "admins": set(s["admins"])} if s["ledger"].get("repo") and s["ledger"].get("token") and C else None


def typed(what, body, S, D):
    """Save or read back what a person typed. The code or sign-in is checked on every request, and the name on a save comes from it."""
    try:
        import ledger
        ask = json.loads(body) if isinstance(body, str) and len(body) <= 400_000 else None
        if not isinstance(ask, dict):
            return pack(400, {"error": "Nothing to save, or too large to save."})
        if not S:
            return pack(200, {"on": False})
        if what == "join":
            new, say = enter(ask.get("code") or "", S["codes"], D, KEEP)
            return pack(200, {"on": True, "who": None, "pass": new, "say": say})
        with D["lock"]:
            if not D.get("ledger") or D["ledger"][0] != (S["repo"], S["token"]):
                D["ledger"] = ((S["repo"], S["token"]), ledger.Ledger(ledger.GitHub(S["repo"], S["token"])))
        name = who(str(ask.get("pass") or ""), S["codes"])
        return pack(*ledger.answer(D["ledger"][1], what, ask, name, "admin" if name in S["admins"] else "contributor", "clients' app"))
    except Exception:
        traceback.print_exc()
        return pack(500, {"error": "Not saved online yet: the app had a fault. The change stays in this browser and is tried again."})


def codes():
    """name -> code, from the app's Secrets. None when there is no [codes] part: then the link alone is enough (the owner's choice, 24 Dec 2026)."""
    try:
        c = {str(k): str(v).strip() for k, v in dict(st.secrets["codes"]).items()}
    except (KeyError, FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return None
    return {k: v for k, v in c.items() if len(v) >= SHORT}


def sign(name, code, until):
    return hmac.new(hashlib.sha256(("fund desk " + code).encode()).digest(), f"{name}|{until}".encode(), hashlib.sha256).hexdigest()


def make_pass(name, code, now=None, days=DAYS):
    until = int((now or time.time()) + days * 86400)
    return f"{until}.{sign(name, code, until)}"


def who(token, C, now=None):
    """The client behind a sign-in, or None. Changing or deleting a code in Secrets ends its sign-ins at once."""
    m = re.fullmatch(r"(\d{9,11})\.([0-9a-f]{64})", token or "")
    if not m or int(m[1]) < (now or time.time()):
        return None
    return next((k for k, v in C.items() if hmac.compare_digest(sign(k, v, int(m[1])), m[2])), None)


def enter(code, C, D, days=DAYS):
    """Check a typed code. Ten wrong ones in ten minutes, from anyone, and the door rests."""
    now = time.time()
    with D["lock"]:
        D["tries"] = {t: 1 for t in D["tries"] if now - t < 600}
        if len(D["tries"]) >= 10:
            return None, "Too many wrong codes. Try again in ten minutes."
        hit = [k for k, v in C.items() if hmac.compare_digest(v.encode(), str(code)[:200].encode())]
        if not hit:
            D["tries"][now] = 1
    if not hit:
        time.sleep(.6)
        return None, "That code is not right."
    return make_pass(hit[0], C[hit[0]], days=days), ""


def reply(v):
    C, n = codes(), v.get("n", 0)
    if C == {}:
        return {"ok": False, "n": n, "say": f"The access codes in the app's Secrets are too short. Each needs at least {SHORT} characters."}
    new, say = None, ""
    if C and v.get("code"):
        new, say = enter(v["code"], C, desk())
        if not new:
            return {"ok": False, "n": n, "say": say}
    if C and not who(new or v.get("pass"), C):
        return {"ok": False, "n": n, "say": say}
    D, jobs = desk(), st.session_state.setdefault("jobs", {})
    ask = {str(a[0]): a[1:] for a in (v.get("ask") or [])[:80] if len(a) > 1 and isinstance(a[1], str) and len(a[1]) < 20000}
    S = savers() if any(a[0].startswith("/api/ledger/") for a in ask.values()) else None
    for k in [k for k in jobs if k not in ask]:
        jobs.pop(k)                                                            # the page has it, or no longer wants it
    for k, (u, *body) in ask.items():
        if k not in jobs:
            jobs[k] = D["pool"].submit(typed, u[12:], body[0] if body else None, S, D) if u.startswith("/api/ledger/") else D["pool"].submit(D["answer"], u)
    if jobs:
        wait(jobs.values(), timeout=.12)                                       # answers that are ready travel together
        if not any(j.done() for j in jobs.values()):
            wait(jobs.values(), timeout=20, return_when=FIRST_COMPLETED)
    got = {k: j.result() for k, j in jobs.items() if j.done()}
    return {"ok": True, "n": n, "pass": new, "got": got, "left": len(jobs) - len(got)}


def main():
    # Streamlit fades the whole page while an answer is on its way; data-stale switches that off
    st.html("""<style>header,footer,[data-testid="stToolbar"],[data-testid="stDecoration"],[data-testid="stStatusWidget"],[data-testid="stSidebar"]{display:none!important}
      html,body,.stApp{background:#F6F3EC;overflow:hidden}.stMainBlockContainer,.block-container{padding:0!important;max-width:none!important}
      [data-stale],[data-stale] *{opacity:1!important;transition:none!important}
      iframe[title*="fund_desk"]{position:fixed!important;inset:0;width:100vw!important;height:100vh!important;height:100dvh!important;border:0;z-index:10}</style>""")
    page = declare_component("fund_desk", path=str(HERE / "web"))
    page(reply=reply(st.session_state.get("desk") or {}), key="desk", default=None)


if __name__ == "__main__":
    main()
