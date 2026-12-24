"""The clients' copy of the fund desk, inside Streamlit. Read-only: it answers questions from a packed database and stores nothing about the reader.

Anyone with the link can read it. To make the app ask for a code, put codes into its Secrets on Streamlit, never in this repository:
    [codes]
    "Client name" = "a long code you made up"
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
import sys
import threading
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")                              # one small machine: more threads only cost memory
import streamlit as st
from streamlit.components.v1 import declare_component

HERE = Path(__file__).resolve().parent
DAYS = 14                                                                      # how long one sign-in lasts in a browser
SHORT = 10                                                                     # a code shorter than this is not accepted as set up
OWNER = {"sync", "method", "graduation", "blockers", "compliance"}                       # pages that are not in this copy
st.set_page_config(page_title="Fund desk", page_icon=str(HERE / "web/vendor/icon-192.png"), layout="wide", initial_sidebar_state="collapsed")


@st.cache_resource(show_spinner=False)
def shelf():
    return {"lock": threading.Lock(), "built": None, "tries": {}}


def desk():
    """The open desk, shared by every visitor. A newer upload of the figures replaces it while the app keeps running."""
    H, man = shelf(), json.loads((HERE / "db/manifest.json").read_text(encoding="utf-8"))
    if H["built"] != man["built"]:
        with st.spinner("Opening the desk. The first visit takes a minute or two."), H["lock"]:
            if H["built"] != man["built"]:
                if H["built"]:                                                 # let go of the old figures and code first, so the two are never in memory together
                    H.pop("pool").shutdown(wait=True)
                    H.pop("answer")
                    for k, m in list(sys.modules.items()):
                        if str(getattr(m, "__file__", None) or "").startswith((str(HERE / "dashboard"), str(HERE / "scripts"))):
                            del sys.modules[k]
                            m.__dict__.clear()                                 # idle threads still point at the old code; without this every update kept 280 MB
                    gc.collect()
                H.update(answer=opened(man), pool=ThreadPoolExecutor(4), built=man["built"])
    return H


def opened(man):
    """Unpack the figures once, load the pages' own code, and switch off what only makes sense on the owner's PC."""
    for rel, f in man["files"].items():
        dst = HERE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        mark = dst.with_name(dst.name + ".from")
        if dst.exists() and dst.stat().st_size == f["bytes"] and mark.exists() and mark.read_text() == man["built"]:
            continue
        tmp = dst.with_name(dst.name + ".new")
        with tmp.open("wb") as out:
            for p in f["parts"]:
                out.write(lzma.decompress((HERE / "db" / p).read_bytes()))
        tmp.replace(dst)
        mark.write_text(man["built"])
    for p in [*(HERE / "dashboard").glob("*.py"), *(HERE / "scripts").rglob("*.py")]:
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
    markets.feed = lambda *a, **k: []                                           # Bing's feed and Yahoo's live prices are for one person's own reading, so they stay on the owner's PC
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
    names = set(server.PLAIN) - OWNER
    sys.setswitchinterval(0.002)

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
        b = out if isinstance(out, bytes) else json.dumps(out, default=str).encode()
        z = len(b) > 2000
        return {"s": code, "t": kind, "z": z, "b": base64.b64encode(gzip.compress(b, 4)).decode() if z else b.decode()}
    return answer


def codes():
    """name -> code, from the app's Secrets. None when there is no [codes] part: then the link alone is enough (the owner's choice, 24 Dec 2026)."""
    try:
        c = {str(k): str(v).strip() for k, v in dict(st.secrets["codes"]).items()}
    except (KeyError, FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return None
    return {k: v for k, v in c.items() if len(v) >= SHORT}


def sign(name, code, until):
    return hmac.new(hashlib.sha256(("fund desk " + code).encode()).digest(), f"{name}|{until}".encode(), hashlib.sha256).hexdigest()


def make_pass(name, code, now=None):
    until = int((now or time.time()) + DAYS * 86400)
    return f"{until}.{sign(name, code, until)}"


def who(token, C, now=None):
    """The client behind a sign-in, or None. Changing or deleting a code in Secrets ends its sign-ins at once."""
    m = re.fullmatch(r"(\d{9,11})\.([0-9a-f]{64})", token or "")
    if not m or int(m[1]) < (now or time.time()):
        return None
    return next((k for k, v in C.items() if hmac.compare_digest(sign(k, v, int(m[1])), m[2])), None)


def enter(code, C, D):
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
    return make_pass(hit[0], C[hit[0]]), ""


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
    ask = {str(k): u for k, u in (v.get("ask") or [])[:80] if isinstance(u, str) and len(u) < 20000}
    for k in [k for k in jobs if k not in ask]:
        jobs.pop(k)                                                            # the page has it, or no longer wants it
    for k, u in ask.items():
        if k not in jobs:
            jobs[k] = D["pool"].submit(D["answer"], u)
    if jobs:
        wait(jobs.values(), timeout=.12)                                       # answers that are ready travel together
        if not any(j.done() for j in jobs.values()):
            wait(jobs.values(), timeout=20, return_when=FIRST_COMPLETED)
    got = {k: j.result() for k, j in jobs.items() if j.done()}
    return {"ok": True, "n": n, "pass": new, "got": got, "left": len(jobs) - len(got)}


def main():
    st.html("""<style>header,footer,[data-testid="stToolbar"],[data-testid="stDecoration"],[data-testid="stStatusWidget"],[data-testid="stSidebar"]{display:none!important}
      html,body,.stApp{background:#F6F3EC;overflow:hidden}.stMainBlockContainer,.block-container{padding:0!important;max-width:none!important}
      iframe[title*="fund_desk"]{position:fixed!important;inset:0;width:100vw!important;height:100vh!important;height:100dvh!important;border:0;z-index:10}</style>""")
    page = declare_component("fund_desk", path=str(HERE / "web"))
    page(reply=reply(st.session_state.get("desk") or {}), key="desk", default=None)


if __name__ == "__main__":
    main()
