"""The clients' copy of the fund desk, inside Streamlit. Read-only: it answers questions from a packed database and stores nothing about the reader.

Logins live in the app's Secrets on Streamlit, never in this repository. With one login there, nobody sees anything before signing in; with none,
anyone with the link can read the desk:
    [users]
    "Fund house or person" = "a long password you made up"
    [admins]
    "Your name" = "another long password"

What people type is saved on the server, each person's lists apart from everybody else's, once a private GitHub repository is named as well. Without
it their lists stay in their own browser, and the page says so. Users see and change their own lists, admins can read everybody's:
    [ledger]
    repo = "owner/name-of-the-private-repository"
    token = "a GitHub key that can write to that one repository and nothing else"

The older parts [codes] and [writers] still work: [codes] is the same as [users]; [writers] on its own lets people save while looking stays open.
"""
import base64
import ctypes
import gc
import gzip
import hashlib
import hmac
import http.client
import json
import os
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")                              # one small machine: more threads only cost memory
try:
    from compression import zstd
except ImportError:                                                            # Python before 3.14
    from backports import zstd
import streamlit as st
from streamlit.components.v1 import declare_component

HERE = Path(__file__).resolve().parent
DAYS, KEEP = 14, 180                                                           # how long one sign-in lasts in a browser: for looking, for saving
EVERY = 900                                                                    # seconds between two looks for newer figures
SHORT = 10                                                                     # a code shorter than this is not accepted as set up
DAYLONG = {"lab", "labusual", "labpage", "labs", "mirror", "claims", "proof", "proofweeks", "whatif", "bonds", "bondfelt", "ffund", "hrisk", "hfield", "company_universe", "caps", "assume", "assumepe", "edge"}
shelf_ = {}
OWNER = {"sync", "method", "graduation", "blockers", "compliance"}                       # pages that are not in this copy
st.set_page_config(page_title="Fund desk", page_icon=str(HERE / "web/vendor/icon-192.png"), layout="wide", initial_sidebar_state="collapsed")


FRONT = "data/cache/front.json"
LATE = ("data/library.db", "data/ohlc.db", "data/statements.db", "data/long.db")          # opened behind the first page: the word search, chart bars, statements, prices before 2019


@st.cache_resource(show_spinner=False)
def shelf():
    return {"lock": threading.Lock(), "open": threading.Event(), "late": threading.Event(), "built": None, "code": None, "busy": False, "looked": 0, "tries": {}, "said": "", "done": 0, "all": 1}


def desk(patience=1.2):
    """The open desk, shared by every visitor, or None while its figures are still on the way: the page then shows how far they are and asks again.
    Figures come from the project's release page, or from db/ when they lie there. A look for newer ones follows every 15 minutes, behind everybody's back."""
    H, man = shelf(), json.loads((HERE / "db/manifest.json").read_text(encoding="utf-8"))
    with H["lock"]:
        new = H["code"] not in (None, man["code"])                             # a new version of the pages: its own figures have to come first
        if new and not H["busy"]:
            H["open"].clear()
        if not H["busy"] and (not H["open"].is_set() or time.time() - H["looked"] > EVERY) and time.time() - H["looked"] > 20:
            H.update(busy=True, looked=time.time())
            threading.Thread(target=bring, args=(H, man), daemon=True).start()
    return H if H["open"].wait(patience) else None


def bring(H, man):
    """Fetch, open, and only then let go of the old. From cold the first page does not wait for the big files it does not need."""
    try:
        cold = not H["open"].is_set()
        if cold:                                                               # nobody is shown the old figures any more: let go of them before the new ones are fetched, not after (27 Dec 2026: 500 MB less at the worst moment)
            shut(H)
        code = threading.Thread(target=lambda: (paths(), __import__("server")), daemon=True) if cold and "server" not in sys.modules else None
        if code:
            code.start()                                                       # numpy and the pages' code take seconds too: read them while the figures come in
        new = newest(man)
        if not new or not cold and new["built"] <= H["built"]:
            if cold:
                raise RuntimeError("there are no figures for this version of the pages yet")
            return
        first, late = [f for f in new["files"] if f not in LATE], [f for f in new["files"] if f in LATE]
        H.update(done=0, all=sum(new["files"][f]["bytes"] for f in (first if cold else new["files"]) if not there(new, f)) or 1)
        if cold and FRONT in first and not there(new, FRONT):                  # a small file with ready answers: the home page shows at once, the databases follow
            fetch(H, new, [FRONT])
            place(new, [FRONT])
        if cold and FRONT in first:
            H["front"] = json.loads((HERE / FRONT).read_text(encoding="utf-8"))
        fetch(H, new, first if cold else [*first, *late])
        if code:
            code.join()
        if cold:
            H["late"].clear()
        else:
            H["open"].clear()                                                  # a few seconds in which the page says that new figures are being opened
        shut(H)
        place(new, first if cold else [*first, *late])
        for f in late if cold else ():
            if not there(new, f):
                (HERE / f).unlink(missing_ok=True), (HERE / f).touch()         # it is on its way: whoever opens it waits for it (see connect in opened)
        H.update(answer=opened(H, man), pool=ThreadPoolExecutor(10), built=new["built"], code=man["code"], said="", front={})
        H["open"].set()
        if cold:
            fetch(H, new, late)
            place(new, late)
        H["late"].set()
    except Exception as e:                                                     # no connection, or an upload is under way: tried again in 20 seconds while nothing is open, else at the next look
        traceback.print_exc()
        H["said"] = "The figures could not be fetched just now. Trying again." if not H["open"].is_set() else ""
        print("figures not taken:", type(e).__name__, str(e)[:200], flush=True)
    finally:
        shutil.rmtree(HERE / "next", ignore_errors=True)
        give_back()
        H["busy"] = False


def shut(H):
    """Let go of the old figures and code, so that the two are never in memory together."""
    if not H.get("pool"):
        return
    H.pop("pool").shutdown(wait=True)
    H.pop("answer", None)
    for k, m in list(sys.modules.items()):
        if str(getattr(m, "__file__", None) or "").startswith((str(HERE / "dashboard"), str(HERE / "scripts"))):
            del sys.modules[k]
            m.__dict__.clear()                                                 # idle threads still point at the old code; without this every update kept 280 MB
    gc.unfreeze()                                                              # boat.load froze them: a frozen object is never collected
    gc.collect()
    give_back()


def give_back():
    """Linux keeps freed memory for the program itself. Handed back here, so that the new figures have room: on 27 Dec 2026 the app was stopped in the middle of an update for want of it."""
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):                                          # not Linux
        pass


def there(man, rel):
    """Is this very file already unpacked?"""
    dst = HERE / rel
    mark = dst.with_name(dst.name + ".from")
    return dst.exists() and dst.stat().st_size == man["files"][rel]["bytes"] and mark.exists() and mark.read_text() == man["built"]


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):                                            # GitHub answers with another address; the key must not travel there
        return None


def get(url, key=None, tries=5):
    """One file from GitHub. With a key the project may be private. A line that drops on the way is tried again; an answer of 'no such file' is not."""
    ask = urllib.request.Request(url, headers={"User-Agent": "fund-desk", **({"Authorization": f"Bearer {key}", "Accept": "application/octet-stream"} if key else {})})
    try:
        with (urllib.request.build_opener(Stay).open if key else urllib.request.urlopen)(ask, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if key and e.code in (301, 302, 307) and e.headers.get("Location", "").startswith("https://"):
            return get(e.headers["Location"])
        if e.code < 500 or tries < 2:
            raise
    except (OSError, http.client.HTTPException):
        if tries < 2:
            raise
    time.sleep(.4 * (6 - tries))
    return get(url, key, tries - 1)


def newest(man):
    """The list of the newest figures made for this version of the pages. Each file in it has its address and its check sum."""
    if all((HERE / "db" / p).exists() for f in man["files"].values() for p in f["parts"]) and man["files"]:
        return {**man, "at": {p: (HERE / "db" / p, None) for f in man["files"].values() for p in f["parts"]}}
    key = figures_key()
    if key:
        slug = re.search(r"github\.com/([^/]+/[^/]+)/", man["from"])[1]
        have = {a["name"]: a["url"] for a in json.loads(get_json(f"https://api.github.com/repos/{slug}/releases/tags/figures", key))["assets"]}
        at = lambda n: (have.get(n, ""), key)
    else:
        at = lambda n: (man["from"] + n, None)
    try:
        new = json.loads(get(*at(f"manifest.{man['code']}.json")))
    except (urllib.error.HTTPError, ValueError):
        return None
    if new["code"] != man["code"]:
        return None
    return {**new, "at": {p: at(new["tag"] + p) for f in new["files"].values() for p in f["parts"]}}


def get_json(url, key):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "fund-desk", "Authorization": f"Bearer {key}", "Accept": "application/vnd.github+json"}), timeout=30) as r:
        return r.read()


def figures_key():
    """Only for a private project: a GitHub key from the app's Secrets that can read this one repository. [figures] token, or else the one key of [ledger], which may cover both."""
    S = secret()
    return S["figures"].get("token") or S["ledger"].get("token") or None


def fetch(H, new, rels):
    """Download, check and unpack into next/, several parts side by side; each part knows its place in the file."""
    box, jobs = HERE / "next", []
    for rel in rels:
        if there(new, rel):
            continue
        dst = box / rel
        if box.resolve() not in dst.resolve().parents:
            raise ValueError(f"{rel} points outside the app")
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("wb") as f:
            f.truncate(new["files"][rel]["bytes"])
        jobs += [(dst, k * new["part"], p) for k, p in enumerate(new["files"][rel]["parts"])]

    def one(job):
        dst, at, p = job
        where, key = new["at"][p]
        b = where.read_bytes() if isinstance(where, Path) else get(where, key)
        if hashlib.sha256(b).hexdigest() != new["sha"][p]:
            raise ValueError(f"{p} did not arrive whole")
        b = zstd.decompress(b) if p.endswith(".zst") else b
        with dst.open("r+b") as f:
            f.seek(at)
            f.write(b)
        with H["lock"]:
            H["done"] += len(b)
    with ThreadPoolExecutor(2 if H.get("pool") else 4) as some:                # never more than four parts in memory, and two while the old figures are still open beside them
        list(some.map(one, jobs))


def place(new, rels):
    for rel in rels:
        dst, came = HERE / rel, HERE / "next" / rel
        if there(new, rel):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        mark = dst.with_name(dst.name + ".from")
        mark.unlink(missing_ok=True)
        came.replace(dst)
        if rel.endswith(".zip"):
            with zipfile.ZipFile(dst) as z:
                z.extractall(HERE)
        mark.write_text(new["built"])


def paths():
    sys.path[:0] = [p for p in (str(HERE / "dashboard"), str(HERE / "scripts")) if p not in sys.path]


def same(url):
    """One name for a question, whatever the order of its parts."""
    path, _, q = url.partition("?")
    return path + "?" + urlencode(sorted(parse_qsl(q)))


def opened(H, man):
    """Load the pages' own code on the figures in place, and switch off what only makes sense on the owner's PC."""
    for p in [*(HERE / "dashboard").glob("*.py"), *(HERE / "scripts").rglob("*.py"), *(HERE / "config").glob("*.json")]:      # all that boat.stamp counts
        os.utime(p, (man["stamp"], man["stamp"]))
    paths()
    import sqlite3
    if not hasattr(sqlite3, "real"):
        sqlite3.real = sqlite3.connect

        def connect(db, *a, **k):
            if str(db).split("?")[0].endswith(tuple(LATE)):
                shelf_.get("late").wait(240)
            return sqlite3.real(db, *a, **k)
        sqlite3.connect = connect
    shelf_.update(late=H["late"])
    import server
    import markets
    import statements
    import today
    built = (HERE / "data/research.db.from").read_text() if (HERE / "data/research.db.from").exists() else man["built"]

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
    H["ledger"] = None                                                         # new code: the store is opened again with it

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


PARTS = ("figures", "ledger", "users", "codes", "writers", "admins", "gemini")


def mind(C):
    """The Chatbot's AI key, from the app's Secrets. Only for people who signed in: on an open link anybody could spend the owner's money.
    free = true in [gemini] says that the key has no billing behind it; then an open link may use it too."""
    b = sys.modules.get("brain")
    if b:
        g = secret()["gemini"]
        b.WEB, b.KEY = True, (g.get("key") or None) if C or g.get("free", "").lower() == "true" else None
        b.A_DAY = int(g["a_day"]) if str(g.get("a_day", "")).isdigit() else 300


def secret():
    """The parts of the app's Secrets this app knows, each as name -> value. Empty parts when there are no Secrets at all."""
    try:
        return {k: {str(a): str(b).strip() for a, b in dict(st.secrets[k]).items()} if k in st.secrets else {} for k in PARTS}
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError, TypeError, ValueError):
        return {k: {} for k in PARTS}


def savers():
    """{"repo", "token", "codes": name -> code, "admins"} from Secrets, or None when saving online is not set up."""
    s = secret()
    C = {k: v for k, v in {**s["users"], **s["codes"], **s["writers"], **s["admins"]}.items() if len(v) >= SHORT}
    return {**s["ledger"], "codes": C, "admins": set(s["admins"])} if s["ledger"].get("repo") and s["ledger"].get("token") and C else None


def typed(what, body, S, D, name=None):
    """Save or read back what a person typed. name = who is signed in, checked on this very request; without a sign-in at the door the saving code is checked here."""
    try:
        import ledger
        ask = json.loads(body) if isinstance(body, str) and len(body) <= 400_000 else None
        if not isinstance(ask, dict):
            return pack(400, {"error": "Nothing to save, or too large to save."})
        if not S:
            return pack(200, {"on": False, "gate": name})
        if what == "join":
            new, say = enter(ask.get("code") or "", S["codes"], D, KEEP)
            return pack(200, {"on": True, "who": None, "pass": new, "say": say})
        with D["lock"]:
            if not D.get("ledger") or D["ledger"][0] != (S["repo"], S["token"]):
                D["ledger"] = ((S["repo"], S["token"]), ledger.Ledger(ledger.GitHub(S["repo"], S["token"])))
        door, name = name, name or who(str(ask.get("pass") or ""), S["codes"])
        code, out = ledger.answer(D["ledger"][1], what, ask, name, "admin" if name in S["admins"] else "contributor", "clients' app")
        return pack(code, {**out, "gate": door} if door else out)
    except Exception:
        traceback.print_exc()
        return pack(500, {"error": "Not saved online yet: the app had a fault. The change stays in this browser and is tried again."})


def codes():
    """name -> password of everyone who may come in. None when the Secrets hold no [users] (or [codes]): then the link alone is enough."""
    s = secret()
    if not s["users"] and not s["codes"]:
        return None
    return {k: v for k, v in {**s["users"], **s["codes"], **s["writers"], **s["admins"]}.items() if len(v) >= SHORT}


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


def enter(code, C, D, days=DAYS, name=None):
    """Check a typed password, and the name with it when one was typed. Ten wrong ones in ten minutes, from anyone, and the door rests. The answer never says which of the two was wrong."""
    now = time.time()
    with D["lock"]:
        D["tries"] = {t: 1 for t in D["tries"] if now - t < 600}
        if len(D["tries"]) >= 10:
            return None, "Too many wrong tries. Try again in ten minutes."
        same = lambda k: name is None or " ".join(str(name)[:200].split()).casefold() == " ".join(k.split()).casefold()
        hit = [k for k, v in C.items() if hmac.compare_digest(v.encode(), str(code)[:200].encode()) and same(k)]
        if not hit:
            D["tries"][now] = 1
    if not hit:
        time.sleep(.6)
        return None, "That code is not right." if name is None else "That name and password do not go together."
    return make_pass(hit[0], C[hit[0]], days=days), ""


def reply(v):
    C, n = codes(), v.get("n", 0)
    if C == {}:
        return {"ok": False, "n": n, "say": f"The passwords in the app's Secrets are too short. Each needs at least {SHORT} characters."}
    new, say = None, ""
    if C and v.get("code"):
        new, say = enter(v["code"], C, shelf(), name=str(v.get("name") or ""))      # shelf, not desk: a wrong password never makes the app unpack anything
        if not new:
            return {"ok": False, "n": n, "say": say}
    me = who(new or v.get("pass"), C) if C else None
    if C and not me:
        return {"ok": False, "n": n, "say": say}
    D, jobs = desk(), st.session_state.setdefault("jobs", {})
    if not D:
        H = shelf()
        front = H.get("front") or {}
        got = {str(a[0]): front[same(a[1])] for a in (v.get("ask") or [])[:80] if len(a) == 2 and isinstance(a[1], str) and same(a[1]) in front}
        return {"ok": True, "n": n, "pass": new, "who": me, "got": got, "left": 1, "wait": {"said": H["said"], "done": round(100 * min(1, H["done"] / H["all"]))}}
    mind(C)
    ask = {str(a[0]): a[1:] for a in (v.get("ask") or [])[:80] if len(a) > 1 and isinstance(a[1], str) and len(a[1]) < 20000}
    S = savers() if any(a[0].startswith("/api/ledger/") for a in ask.values()) else None
    for k in [k for k in jobs if k not in ask]:
        jobs.pop(k)                                                            # the page has it, or no longer wants it
    for k, (u, *body) in ask.items():
        if k not in jobs:
            jobs[k] = D["pool"].submit(typed, u[12:], body[0] if body else None, S, D, me) if u.startswith("/api/ledger/") else D["pool"].submit(D["answer"], u)
    if jobs:
        wait(jobs.values(), timeout=.12)                                       # answers that are ready travel together
        if not any(j.done() for j in jobs.values()):
            wait(jobs.values(), timeout=20, return_when=FIRST_COMPLETED)
    got = {k: j.result() for k, j in jobs.items() if j.done()}
    return {"ok": True, "n": n, "pass": new, "who": me, "got": got, "left": len(jobs) - len(got)}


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
