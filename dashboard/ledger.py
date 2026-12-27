"""What people type (their holdings, model portfolios, journal, screens, follows), kept for good.

Every save is one new file that is never changed or removed: events/<first two letters of its id>/<id>.json. An edit is a new version that points to
the one before it, a removal is a version marked deleted with a reason, and the newest version is the one in use. The id is made in the browser before
the first try, so sending the same save twice gives one file.

Two places can hold the files. Folder: data/ledger on the owner's PC. GitHub: a private repository, for the clients' app, whose own disk is wiped at
every restart. scripts/ledger_sync.py keeps the two the same. A save counts as saved only when the place it went to has confirmed the exact bytes.

These are private notes, not public disclosures: the disclosure date is always 'pending', so no as_of() reader and no test ever sees them."""
import base64
import hashlib
import io
import json
import os
import re
import tarfile
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

SCHEMA = 1
IST = timezone(timedelta(hours=5, minutes=30))
KINDS = {"books": dict, "follow": list, "journal": list, "screens": list, "ideaViews": dict, "votes": dict, "checks": dict,      # kept whole, as the page has them
         "desk": dict, "tries": dict, "folds": dict}                                                                  # the fund they look at, weights they are trying out, blocks they keep open
DOC = re.compile(r"holdings/s-[a-z0-9-]{2,140}|" + "|".join(KINDS))
ISIN = re.compile(r"IN[A-Z0-9]{10}")
ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ACTIONS = ("save", "aside", "delete")                                          # aside: kept because it was replaced on another device, never the one in use
MOST, MANY = 300_000, 60                                                       # bytes in one save; saves by one person in ten minutes
PENDING = "pending: typed by a person, never published"


class Refused(ValueError):
    """The save itself is wrong; sending it again will not help."""


class Away(RuntimeError):
    """The store did not confirm. The browser keeps the save and tries again."""


def text(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(payload):
    return hashlib.sha256(text(payload).encode()).hexdigest()


def path(eid):
    return f"events/{eid[:2]}/{eid}.json"


def holdings(p):
    """One fund as its manager typed it: weights in percent of the whole fund, by ISIN."""
    if not isinstance(p, dict) or not isinstance(p.get("w"), dict) or not 1 <= len(p["w"]) <= 300:
        raise Refused("A holdings list needs between 1 and 300 companies.")
    w = {}
    for i, x in p["w"].items():
        if not ISIN.fullmatch(str(i)) or isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 < x <= 100:
            raise Refused("One line of the list has a company code or weight we cannot use.")
        w[i] = round(float(x), 4)
    if sum(w.values()) > 150:
        raise Refused("The weights add up to more than 150%.")
    try:
        on = date.fromisoformat(str(p.get("on")))
    except ValueError:
        raise Refused("The list has no valid date.") from None
    if not date(2020, 1, 1) <= on <= datetime.now(IST).date() + timedelta(days=1):
        raise Refused("The date of the list is not possible.")
    crore = p.get("crore") or 0
    if isinstance(crore, bool) or not isinstance(crore, (int, float)) or not 0 <= crore <= 9_999_999:
        raise Refused("The fund size is not possible.")
    return {"w": w, "on": on.isoformat(), "crore": crore, "base": str(p.get("base") or "")[:20]}


def record(ask, actor, role, source, now=None):
    """A checked event from what the browser sent. Who and when come from the server, never from the browser."""
    if not isinstance(ask, dict):
        raise Refused("Nothing to save.")
    eid, doc, act, up, owner = (str(ask.get(k) or "") for k in ("id", "doc", "action", "parent", "owner"))
    owner = owner or actor
    if not ID.fullmatch(eid) or up and not ID.fullmatch(up) or act not in ACTIONS or not DOC.fullmatch(doc):
        raise Refused("This save is not in a form we know.")
    if owner != actor and role != "admin":
        raise Refused("You can only change your own lists.")
    p = None if act == "delete" else ask.get("payload")
    if act != "delete":
        try:
            size = len(text(p).encode())
        except (TypeError, ValueError):
            raise Refused("The save holds something that is not a number or text.") from None
        if size > MOST:
            raise Refused("This is too large to save.")
        if doc.startswith("holdings/"):
            p = holdings(p)
        elif not isinstance(p, KINDS[doc]):
            raise Refused("This save is not in a form we know.")
    now = now or datetime.now(timezone.utc)
    why = re.sub(r"\s+", " ", str(ask.get("reason") or "")).strip()[:200]
    return {"event_id": eid, "schema_version": SCHEMA, "at_utc": now.astimezone(timezone.utc).isoformat(timespec="milliseconds"), "at_ist": now.astimezone(IST).isoformat(timespec="seconds"),
            "actor": actor, "role": role, "owner": owner, "source": source, "doc": doc, "action": act, "deleted": act == "delete", "reason": why or ("Removed on the page" if act == "delete" else ""),
            "parent_event_id": up or None, "disclosure_date": None, "disclosure": PENDING, "verification": "unverified", "payload": p, "sha256": digest(p)}


def sound(ev):
    """Is a stored event whole? One damaged file must not take the rest down with it."""
    return isinstance(ev, dict) and ID.fullmatch(str(ev.get("event_id"))) and DOC.fullmatch(str(ev.get("doc"))) and ev.get("action") in ACTIONS and isinstance(ev.get("at_utc"), str) \
        and isinstance(ev.get("owner"), str) and ev.get("sha256") == digest(ev.get("payload"))


class Folder:
    """Events as files on this PC. A file is written aside, flushed to disk and moved into place; an existing one is never replaced."""
    where = "this PC"

    def __init__(self, root):
        self.root, self.seen = Path(root), {}

    def put(self, ev):
        dst = self.root / path(ev["event_id"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f".{ev['event_id']}.{os.getpid()}.{threading.get_ident()}")
        with open(tmp, "wb") as f:
            f.write(text(ev).encode())
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, dst)                                                  # fails when the file is there; a plain move would replace it on some systems
        except FileExistsError:
            pass
        finally:
            tmp.unlink(missing_ok=True)
        return json.loads(dst.read_text(encoding="utf-8"))

    def load(self):
        """(events by id, number of damaged files). Files never change, so each is read once."""
        bad = 0
        for p in self.root.glob("events/*/*.json"):
            if p.stem not in self.seen:
                try:
                    ev = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    ev = None
                if not sound(ev) or ev["event_id"] != p.stem:
                    bad += 1
                    continue
                self.seen[p.stem] = ev
        return self.seen, bad

    def copied(self):
        try:
            return json.loads((self.root / "copied.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}


class GitHub:
    """Events as files in a private repository. Creating a file that is there already is refused by GitHub itself, so nothing can be replaced."""
    where = "the private online store"
    API = "https://api.github.com"

    def __init__(self, repo, token):
        self.repo, self.token, self.head, self.events, self.bad, self.mark = repo, token, None, {}, 0, {}

    def call(self, method, url, body=None, accept="application/vnd.github+json"):
        q = urllib.request.Request(f"{self.API}/repos/{self.repo}{url}", method=method, data=json.dumps(body).encode() if body is not None else None,
                                   headers={"Authorization": f"Bearer {self.token}", "Accept": accept, "User-Agent": "fund-desk", "X-GitHub-Api-Version": "2022-11-28"})
        with urllib.request.urlopen(q, timeout=25) as r:
            return r.read()

    def put(self, ev):
        raw, why = text(ev).encode(), ""
        blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
        for i in range(3):                                                     # the browser goes on trying afterwards
            if i:
                time.sleep(.4 * 2 ** i)
            try:
                r = json.loads(self.call("PUT", f"/contents/{path(ev['event_id'])}", {"message": f"{ev['action']} {ev['event_id'][:8]}", "content": base64.b64encode(raw).decode()}))
            except urllib.error.HTTPError as e:
                if e.code == 422:                                              # there already: an earlier try got through
                    return json.loads(self.call("GET", f"/contents/{path(ev['event_id'])}", accept="application/vnd.github.raw+json"))
                if e.code in (401, 403, 404) and "rate limit" not in str(e.reason).lower():
                    raise Away("the store does not accept the app's key") from None
                why = f"the store answered {e.code}"                           # 409: somebody saved at the same moment; 5xx: GitHub is busy
                continue
            except (OSError, ValueError) as e:
                why = f"no answer from the store ({type(e).__name__})"
                continue
            if r["content"]["sha"] != blob:
                raise Away("the store kept something else than what was sent")
            if [p["sha"] for p in r["commit"].get("parents", [])] == [self.head]:
                self.head = r["commit"]["sha"]                                 # our own save: no need to fetch everything again
            self.events[ev["event_id"]] = ev
            return ev
        raise Away(why)

    def load(self):
        try:
            head = self.call("GET", "/commits/HEAD", accept="application/vnd.github.sha").decode()
            if head != self.head:
                got, bad, mark = {}, 0, {}
                with tarfile.open(fileobj=io.BytesIO(self.call("GET", f"/tarball/{head}")), mode="r:gz") as t:
                    for m in t:
                        rel = m.name.partition("/")[2]
                        if m.isfile() and rel == "copied.json":
                            mark = json.loads(t.extractfile(m).read())
                        elif m.isfile() and re.fullmatch(r"events/../[0-9a-f-]{36}\.json", rel):
                            try:
                                ev = json.loads(t.extractfile(m).read())
                            except ValueError:
                                ev = None
                            if sound(ev):
                                got[ev["event_id"]] = ev
                            else:
                                bad += 1
                self.events, self.bad, self.mark, self.head = got, bad, mark, head
        except urllib.error.HTTPError as e:
            raise Away("the store does not accept the app's key" if e.code in (401, 403, 404) else f"the store answered {e.code}") from None
        except (OSError, ValueError, tarfile.TarError) as e:
            raise Away(f"no answer from the store ({type(e).__name__})") from None
        return self.events, self.bad

    def copied(self):
        return self.mark


class Ledger:
    def __init__(self, store, fresh=30):
        self.store, self.fresh, self.at, self.lock, self.events, self.bad, self.hits = store, fresh, 0, threading.RLock(), {}, 0, {}

    def all(self, now=False):
        with self.lock:
            if now or time.time() - self.at > self.fresh:
                e, self.bad = self.store.load()
                self.events, self.at = dict(e), time.time()
            return self.events

    def save(self, ask, actor, role, source):
        ev = record(ask, actor, role, source)
        with self.lock:
            old = self.events.get(ev["event_id"])
            if not old:
                t = time.time()
                self.hits[actor] = [x for x in self.hits.get(actor, []) if t - x < 600]
                if len(self.hits[actor]) >= MANY:
                    raise Away("many saves in a short time; the next one goes in a few minutes")
                self.hits[actor].append(t)
                old = self.store.put(ev)
            if (old["sha256"], old["owner"], old["doc"]) != (ev["sha256"], ev["owner"], ev["doc"]):
                raise Refused("Another save already has this number.")
            self.events[old["event_id"]] = old
            return old

    def line(self, owner, doc=None):
        """One person's versions, oldest first."""
        return sorted((e for e in self.events.values() if e["owner"] == owner and doc in (None, e["doc"])), key=lambda e: (e["at_utc"], e["event_id"]))

    def docs(self, owner):
        out = {}
        for e in self.line(owner):
            d = out.setdefault(e["doc"], {"n": 0})
            d["n"] += 1
            if e["action"] != "aside":
                d.update(id=e["event_id"], at=e["at_ist"], deleted=e["deleted"], payload=e["payload"])
        return {k: d for k, d in out.items() if "id" in d}

    def history(self, owner, doc):
        """Newest first. 'split': it was written without knowing the version before it, on another device or in another window."""
        out, head = [], None
        for e in self.line(owner, doc):
            out.append({k: e[k] for k in ("event_id", "at_ist", "actor", "source", "action", "reason", "payload", "sha256")} | {"split": bool(head) and e["parent_event_id"] != head})
            if e["action"] != "aside":
                head = e["event_id"]
        return out[::-1]

    def people(self):
        n, last = Counter(), {}
        for e in self.events.values():
            n[e["owner"]] += 1
            last[e["owner"]] = max(last.get(e["owner"], ""), e["at_ist"])
        return [{"name": k, "n": c, "last": last[k]} for k, c in sorted(n.items())]


def answer(led, what, ask, actor, role, source):
    """(status, reply) for the page. led None: nothing is set up, so lists stay in the browser and the page says so."""
    if led is None:
        return 200, {"on": False}
    if not actor:
        return 200, {"on": True, "who": None}
    try:
        owner = str(ask.get("owner") or actor)
        if owner != actor and role != "admin":
            raise Refused("You can only open your own lists.")
        if what == "save":
            ev = led.save(ask, actor, role, source)
            return 200, {"ok": True, "id": ev["event_id"], "at": ev["at_ist"], "sha": ev["sha256"], "where": led.store.where}
        led.all(now=what == "check")
        if what == "history":
            return 200, {"rows": led.history(owner, str(ask.get("doc")))[:200]}
        if what == "all":                                                      # an admin gets everybody's, others their own
            rows = sorted((e for e in led.events.values() if role == "admin" or e["owner"] == actor), key=lambda e: (e["at_utc"], e["event_id"]))
            return 200, {"made_at": datetime.now(IST).isoformat(timespec="seconds"), "events": rows, "sha256": digest([[e["event_id"], e["sha256"]] for e in rows])}
        if what in ("saved", "check"):
            mine = led.line(actor)
            return 200, {"on": True, "who": actor, "role": role, "where": led.store.where, "docs": led.docs(actor), "n": len(mine), "total": len(led.events) if role == "admin" else None, "bad": led.bad,
                         "copied": led.store.copied(), "people": led.people() if role == "admin" else []}
        return 404, {"error": "Not found."}
    except Refused as e:
        return 400, {"error": str(e)}
    except Away as e:
        return 503, {"error": f"Not saved online yet: {e}." if what == "save" else f"The store cannot be read now: {e}."}


def _selftest():
    import tempfile
    import uuid
    from concurrent.futures import ThreadPoolExecutor
    new = lambda: str(uuid.uuid4())
    day = datetime.now(IST).date().isoformat()
    ask = lambda **k: {"id": new(), "doc": "holdings/s-uti-x", "action": "save", "payload": {"w": {"INE101A01026": 12.5}, "on": day, "crore": 100, "base": "Nov 2026"}, **k}
    with tempfile.TemporaryDirectory() as d:
        L = Ledger(Folder(d), fresh=0)
        a = ask()
        with ThreadPoolExecutor(8) as ex:                                      # the same save pressed eight times: one file
            ids = {r["sha256"] for r in ex.map(lambda _: L.save(a, "Asha", "contributor", "t"), range(8))}
        assert len(ids) == 1 and len(list(Path(d).glob("events/*/*.json"))) == 1 and not list(Path(d).glob("events/*/.*"))
        b = ask(parent=a["id"], payload={**a["payload"], "w": {"INE101A01026": 9}})
        c = ask(parent=a["id"], action="aside")                                # another device, which did not know b
        L.save(b, "Asha", "contributor", "t"), L.save(c, "Asha", "contributor", "t")
        L.save(ask(payload={**a["payload"], "w": {"INE585B01010": 5}}), "Ravi", "contributor", "t")
        L = Ledger(Folder(d), fresh=0)                                         # the app restarted: everything comes from the store
        L.all()
        h = L.history("Asha", "holdings/s-uti-x")
        assert [x["split"] for x in h] == [True, False, False] and L.docs("Asha")["holdings/s-uti-x"]["id"] == b["id"] and L.docs("Asha")["holdings/s-uti-x"]["n"] == 3
        L.save(ask(parent=b["id"], action="delete", payload=None, reason="  sold \n out "), "Asha", "contributor", "t")
        x = L.docs("Asha")["holdings/s-uti-x"]
        assert x["deleted"] and x["payload"] is None and L.history("Asha", "holdings/s-uti-x")[0]["reason"] == "sold out" and L.history("Asha", "holdings/s-uti-x")[1]["payload"]
        for bad in (ask(doc="x"), ask(id="1"), ask(action="drop"), ask(owner="Ravi"), ask(payload={**a["payload"], "w": {}}), ask(payload={**a["payload"], "w": {"X": 1}}), ask(payload={**a["payload"], "w": {"INE101A01026": float("nan")}}),
                    ask(payload={**a["payload"], "on": "2031-01-01"}), ask(doc="books", payload=[]), ask(doc="books", payload={"a": "x" * MOST}), {**a, "payload": {**a["payload"], "crore": 7}}):
            try:
                L.save(bad, "Asha", "contributor", "t")
                raise AssertionError(f"accepted {str(bad)[:90]}")
            except Refused:
                pass
        assert answer(L, "history", {"owner": "Ravi", "doc": "holdings/s-uti-x"}, "Asha", "contributor", "t")[0] == 400 and answer(L, "history", {"owner": "Ravi", "doc": "holdings/s-uti-x"}, "Me", "admin", "t")[1]["rows"]
        assert {e["owner"] for e in answer(L, "all", {}, "Asha", "contributor", "t")[1]["events"]} == {"Asha"} and len(answer(L, "all", {}, "Me", "admin", "t")[1]["events"]) == 5
        assert answer(L, "save", ask(), None, None, "t")[1] == {"on": True, "who": None} and answer(None, "saved", {}, None, None, "t")[1] == {"on": False} and len(L.all()) == 5
        f = next(Path(d).glob(f"events/*/{b['id']}.json"))
        e = json.loads(f.read_text(encoding="utf-8")); e["payload"]["crore"] += 1; f.write_text(text(e), encoding="utf-8")          # a damaged file is counted, never shown
        L = Ledger(Folder(d))
        assert len(L.all()) == 4 and L.bad == 1
        L.hits["Asha"] = [time.time()] * MANY
        assert answer(L, "save", ask(), "Asha", "contributor", "t")[0] == 503
    e = record(ask(), "Asha", "contributor", "t")
    assert e["disclosure_date"] is None and e["at_ist"].endswith("+05:30") and sound(json.loads(text(e)))


if __name__ == "__main__":
    _selftest()
    print("ledger selftest ok")
