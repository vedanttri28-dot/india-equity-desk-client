"""The committee: six desks look at one share, the strongest case for it meets the strongest case against it, and a fixed rule decides.

The way of working is taken from three open projects the operator asked for: TradingAgents (separate analysts, then a bull against a bear, then a risk desk), ai-hedge-fund (one row a share, one column a desk)
and dexter (check your own evidence before you answer). None of their code runs here: each needs a paid AI key and mostly US company data. Every line below comes from our own pages, with the page it can be checked on.

  page(con, key)          every name of the model's list, desk by desk
  page(con, key, isin)    one share argued out

It only reads. The model's own screen, its paper scores and its tests know nothing of it.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "scripts"),) if p not in sys.path]
import boat as B
import model as M
import notes as N
import proof as P
import quant
import reading as X
import shortlist
import today as T

OWN = N.mark(Path(__file__))
DESKS = [["business", "Business desk", "Sales against competitors, margin, cash and return on capital"], ["value", "Valuation desk", "The growth today's price needs, beside what companies really managed"], ["news", "News desk", "Results, filings and what management said on its calls"],
         ["forces", "Outside forces desk", "Oil, the rupee, metals, rates and analysts' forecasts"], ["price", "Price desk", "Six measurements of how the share behaves"], ["owners", "Owners desk", "What the funds you compete with, and all other funds, did"]]
PARTS = {"business": ("growth", "margin", "cash"), "value": ("price",), "news": ("results", "calls"), "forces": ("forces",), "price": ("chart",), "owners": ("owners",)}
TIES = {"business": "business", "news": "news", "forces": "ahead", "value": "price", "owners": "managers"}      # the desk's second opinion: the daily reading
PROJECTS = [["TradingAgents", "separate analysts, a bull and a bear, then a risk desk", "https://github.com/TauricResearch/TradingAgents"], ["ai-hedge-fund", "one row for each share, one column for each analyst", "https://github.com/virattt/ai-hedge-fund"], ["dexter", "checks its own evidence before it answers", "https://github.com/virattt/dexter"]]


def desk(d, p, six, q):
    """One desk's vote and its lines. A line is [side, sentence, where to check, weight]."""
    L = []
    for x in p.get("parts") or []:
        if x["id"] in PARTS[d]:
            L.append([x["v"], x["line"], f"proof/{x['id']}", 2])
    if TIES.get(d) in six:
        s = six[TIES[d]]
        if s.get("text"):
            L.append([s["v"] or 0, s["text"], "why", 1])
    if d == "price" and q and q.get("found"):
        names = {a: b for a, b, _ in q["qs"]}
        L += [[v, f"{names[k]} {t}", "quant", 1] for k, v, t, _ in q["votes"] if v]
    if not L:
        return None, []
    if d == "price" and q and q.get("found"):
        t = q["net"] + next((x[0] for x in L if x[2] == "proof/chart"), 0)
        v = 1 if t >= 2 else -1 if t <= -2 else 0
    else:
        t = sum(x[0] * x[3] for x in L)
        v = 1 if t >= 2 else -1 if t <= -2 else 0
    return v, L


def risk(q, own):
    """What the risk desk would object to, whatever the others say."""
    if not q or not q.get("found"):
        return ["There is too little trading history to measure how it behaves in a bad month."]
    x, v, out = q["x"], {k: b for k, b, *_ in q["votes"]}, []
    if v["storm"] < 0:
        out.append(f"It swings at a rate of {x['now']:.0f}% a year now, against its usual {x['vol']:.0f}%.")
    if v["month"] < 0:
        out.append(f"In its worst months it lost {x['month']:.0f}% on average, well above the {q['mid']:.0f}% of the middle company of your category.")
    if v["exit"] < 0:
        out.append(f"{'Your holding' if q['yours'] else 'A 2% position'} would take {x['exit']:.0f} sessions to sell at a tenth of the usual volume.")
    if v["mix"] < 0:
        out.append(f"It moves {x['mix']:.2f}% for each 1% your fund moves, so it adds to the swings you already have.")
    return out


def judge(V, stop):
    """The fixed rule. Desks that do not know do not vote."""
    yes, no = [d for d, v in V.items() if v == 1], [d for d, v in V.items() if v == -1]
    if len(yes) - len(no) >= 2 and not {"business", "value"} & set(no):
        return ("wait", "Good case, wrong moment") if len(stop) >= 2 else ("for", "The case for it wins")
    if len(no) - len(yes) >= 2:
        return "against", "The case against it wins"
    return "split", "The desks do not agree"


def member(con, key, i, sym=None):
    p = P.page(con, key, i)
    if not p["found"]:
        return None
    r = X.every(con).get(i) or {}
    six = {s["key"] if "key" in s else k: s for k, s in zip(X.Q, r.get("six") or [])}
    q = quant.page(con, key, i, chart=False)
    V, L = {}, []
    for d, *_ in DESKS:
        V[d], got = desk(d, p, six, q)
        L += [{"d": d, "v": a, "t": t, "at": w, "w": n} for a, t, w, n in got]
    stop = risk(q, False)
    c, w = judge(V, stop)
    side = lambda s: [{k: x[k] for k in ("d", "t", "at")} for x in sorted((x for x in L if x["v"] == s), key=lambda x: (-x["w"], [d[0] for d in DESKS].index(x["d"])))]
    bull, bear = side(1), side(-1)
    return {"isin": i, "name": p["name"], "seg": p["seg"], "votes": [V[d[0]] for d in DESKS], "yes": sum(v == 1 for v in V.values()), "no": sum(v == -1 for v in V.values()), "blank": [d[1] for d in DESKS if V[d[0]] is None], "case": c, "word": w, "stop": stop, "bull": bull, "bear": bear,
            "change": (r.get("change") or [])[:3], "w": q["x"]["w"] if q.get("found") else None, "b": q["x"]["b"] if q.get("found") else None}


def agrees(side, c):
    if side is None:
        return None
    return "Agrees with the model" if (side, c) in {("watch", "for"), ("watch", "wait"), ("avoid", "against")} else "Disagrees with the model" if (side, c) in {("watch", "against"), ("avoid", "for")} else "Undecided"


def page(con, key, i=None):
    if key not in B.base(con)["schemes"]:
        return {"found": False, "why": "Choose a fund first."}

    def build():
        S = shortlist.page(con, key)
        out = []
        for r in S.get("rows") or []:
            m = member(con, key, r["isin"])
            if not m:
                out.append({"isin": r["isin"], "name": r["name"], "side": r["side"], "st": r["st"], "none": True})
                continue
            brief = {k: m[k] for k in ("isin", "seg", "votes", "yes", "no", "case", "word", "stop", "w", "b")}
            out.append({**brief, "name": r["name"], "side": r["side"], "st": r["st"], "gap": r["gap"], "since": r["since"], "agree": agrees(r["side"], m["case"]), "top": [(m["bull"] or [{"t": None}])[0]["t"], (m["bear"] or [{"t": None}])[0]["t"]]})
        return {"found": bool(out), "rows": out, "on": S.get("prices"), "why": S.get("why")}

    d = B.mem(("team", OWN, P.OWN, quant.OWN, M.mark(con), key, X.last_day(con)), build)
    if not d["found"]:
        return d
    head = {**d, "desks": DESKS, "projects": PROJECTS, "src": [["Every line", "Opens on the company page it came from, with the filing or price behind it", None, "ours"], *[[n, f"open source; we follow its method: {w}", u, "outside"] for n, w, u in PROJECTS]]}
    if not i:
        return head
    m = B.mem(("teamone", OWN, P.OWN, quant.OWN, key, i, X.last_day(con)), lambda: member(con, key, i))
    if not m:
        return {**head, "one": None, "miss": "We do not hold enough accounts and prices for this company to argue it out."}
    r = next((x for x in d["rows"] if x["isin"] == i), None)
    return {**head, "one": {**m, "name": r["name"] if r else m["name"], "side": r and r["side"], "agree": agrees(r["side"], m["case"]) if r else None, "since": r and r.get("since"), "gap": r and r.get("gap")}}


def _selftest(con=None):
    import collections
    import sqlite3
    con = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    d = page(con, X.HOME)
    R = [r for r in d["rows"] if not r.get("none")]
    assert len(R) >= 12 and all(len(r["votes"]) == 6 for r in R)
    assert judge({"business": -1, "value": 1, "news": 1, "forces": 1, "price": 0, "owners": 0}, [])[0] == "split" and judge({"business": 1, "value": 0, "news": 1}, ["a", "b"])[0] == "wait"
    o = page(con, X.HOME, "INE323A01026")["one"]
    assert o["bull"] and o["bear"] and all(x["t"] and x["at"] for x in o["bull"] + o["bear"])
    other = next(k for k in B.base(con)["schemes"] if k.startswith("s-hdfc-") and "flexi" in k)      # a fund that holds none of a name: a renamed field broke this page for every fund but the first on 26 Dec 2026
    assert member(con, other, R[0]["isin"])["name"]
    T.assert_plain({"rows": R, "one": o}, skip=("isin", "side", "st", "case", "d", "at"))
    print("committee selftest ok:", collections.Counter(r["case"] for r in R), collections.Counter(r["agree"] for r in R))
    if "-v" in sys.argv:
        for r in R:
            print(r["side"], r["name"], r["votes"], r["word"], r["agree"], r["gap"], len(r["stop"]))
        print(o)


if __name__ == "__main__":
    _selftest()
