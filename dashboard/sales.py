"""Vehicles sold to customers, by maker: who is taking market share, and how much of them the fund owns beside its rivals.

  page(con, key)        every kind of vehicle, every maker, the fund's holding in the listed ones
  company(con, isin)    one listed maker, in sentences, for its company page

Source: FADA's monthly releases, read by scripts/fetch_fada.py. A maker's share = its registrations / all registrations of that kind of vehicle.
Diwali fell in October in 2025 and in November in 2026, so one month alone misleads. The page leads with three months added together, against the same three a year before.
Descriptive: no test stands behind it and no rating reads it.
"""
import json
import re
import sqlite3
import statistics as st
from functools import lru_cache
from pathlib import Path

import notes as N
import rivals as R
import today as T

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data/processed/vehicle_sales.json"
OWN = N.mark(Path(__file__))
KIND = {"PV": ["Cars and SUVs", "cars and SUVs"], "2W": ["Two-wheelers", "two-wheelers"], "CV": ["Trucks, vans and buses", "trucks, vans and buses"], "3W": ["Three-wheelers", "three-wheelers"], "TRAC": ["Tractors", "tractors"], "CE": ["Construction machines", "construction machines"]}
# printed name -> name shown, ISIN of the listed company that owns it (None: not listed, or outside the shares this desk covers)
WHO = [(r"^MARUTI", "Maruti Suzuki", "INE585B01010"), (r"^MAHINDRA", "Mahindra & Mahindra", "INE101A01026"), (r"^HYUNDAI MOTOR", "Hyundai", "INE0V6F01027"), (r"^FORCE MOTORS", "Force Motors", "INE451A01017"),
       (r"^HERO MOTOCORP", "Hero MotoCorp", "INE158A01026"), (r"^TVS", "TVS Motor", "INE494B01023"), (r"^BAJAJ AUTO", "Bajaj Auto", "INE917I01010"), (r"^ROYAL.ENFIELD", "Royal Enfield, of Eicher Motors", "INE066A01021"),
       (r"^ATHER", "Ather Energy", "INE0LEZ01016"), (r"^OLA ELECTRIC", "Ola Electric", "INE0LXG01040"), (r"^ASHOK LEYLAND", "Ashok Leyland", "INE208A01029"), (r"^VE COMMERCIAL", "VE Commercial Vehicles, Eicher's venture with Volvo", "INE066A01021"),
       (r"^ACTION CONS", "Action Construction Equipment", "INE731H01025"), (r"^ESCORTS", "Escorts Kubota", "INE042A01014"), (r"^HONDA MOTORCYCLE", "Honda", None), (r"^SUZUKI MOTOR", "Suzuki Motorcycle", None), (r"^INDIA YAMAHA", "Yamaha", None),
       (r"^GREAVES", "Greaves Electric", None), (r"^RIVER", "River", None), (r"^CLASSIC LEG", "Classic Legends (Jawa, Yezdi)", None), (r"^BGAUSS", "BGauss", None), (r"^PIAGGIO", "Piaggio", None), (r"^TOYOTA", "Toyota Kirloskar", None), (r"^KIA", "Kia", None),
       (r"^SKODA", "Skoda and Volkswagen", None), (r"^JSW MG", "JSW MG Motor", None), (r"^HONDA CARS", "Honda Cars", None), (r"^RENAULT", "Renault", None), (r"^NISSAN", "Nissan", None), (r"^VINFAST", "VinFast", None), (r"^BMW", "BMW", None), (r"^MERCEDES", "Mercedes-Benz", None),
       (r"^STELLANTIS", "Stellantis (Jeep, Citroen)", None), (r"^BYD", "BYD", None), (r"^JAGUAR", "Jaguar Land Rover", None), (r"^SML", "SML Mahindra", None), (r"^DAIMLER", "Daimler (BharatBenz)", None), (r"^ATUL", "Atul Auto", None), (r"^JCB", "JCB", None),
       (r"^AJAX", "Ajax Engineering", None), (r"^BULL", "Bull Machines", None), (r"^TATA HITACHI", "Tata Hitachi", None), (r"^CATERPILLAR", "Caterpillar", None), (r"^CASE NEW", "Case New Holland", None), (r"^CNH", "New Holland", None), (r"^INTERNATIONAL TRACT", "Sonalika", None),
       (r"^TAFE", "TAFE", None), (r"^EICHER TRACT", "Eicher Tractors, of TAFE", None), (r"^JOHN DEERE", "John Deere", None), (r"^OTHERS", "All others", None)]
TATA = {"PV": ("Tata Motors, cars", "INE155A01022"), "CV": ("Tata Motors, trucks", "INE1TAE01010")}


def ind(x):
    """4,73,673: lakhs and thousands, as the release prints them."""
    s = str(int(x))
    return s if len(s) < 4 else re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", s[:-3]) + "," + s[-3:]


def who(raw, kind):
    if raw.startswith("TATA MOTORS"):
        return TATA.get(kind, ("Tata Motors", None))
    return next(((n, i) for rx, n, i in WHO if re.match(rx, raw, re.I)), (re.sub(r"\b(PVT|PRIVATE|LTD|LIMITED|INDIA|\(P\)|P|L)\b\.?", "", raw).replace("()", "").strip(" .()").title(), None))


def load():
    return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {"rows": {}}


def table():
    return _table(FILE.stat().st_mtime_ns if FILE.exists() else 0)


@lru_cache(maxsize=1)
def _table(mark):
    """{kind: {maker: {isin, m: {month: [sold, a year before]}}}} and each month's totals."""
    out = {k: {} for k in KIND}
    for p, r in load()["rows"].items():
        for k, L in r["makers"].items():
            for raw, a, b in L:
                n, i = who(raw, k)
                x = out[k].setdefault(n, {"isin": i, "m": {}})["m"].setdefault(p, [0, 0])
                x[0] += a; x[1] += b
    return out


def rows(kind, D, last3):
    """Every maker of one kind over three months: sold, a year before, growth, share now, share then, months in which its share was higher than a year before."""
    ms = sorted({p for x in D.values() for p in x["m"]})
    tot = {p: [sum(x["m"].get(p, [0, 0])[c] for x in D.values()) for c in (0, 1)] for p in ms}
    s = lambda x, c: sum(x["m"].get(p, [0, 0])[c] for p in last3)
    A = [sum(tot[p][c] for p in last3) for c in (0, 1)]
    out = []
    for n, x in D.items():
        a, b = s(x, 0), s(x, 1)
        if n == "All others" or not a or any(p not in x["m"] for p in last3):       # a maker that slipped under FADA's cut-off in one month cannot be added up
            continue
        by = [[p, x["m"][p][0], x["m"][p][1], round(100 * x["m"][p][0] / tot[p][0], 2), round(100 * x["m"][p][1] / tot[p][1], 2)] for p in ms if p in x["m"]]
        out.append({"name": n, "isin": x["isin"], "sold": a, "was": b, "grew": round(100 * (a / b - 1), 5) if b else None, "share": round(100 * a / A[0], 5), "before": round(100 * b / A[1], 5), "d": round(100 * a / A[0] - 100 * b / A[1], 5), "up": sum(y[3] > y[4] for y in by if y[0] in last3), "by": by})
    return sorted(out, key=lambda r: -r["sold"]), [A, round(100 * (A[0] / A[1] - 1), 5)]


def page(con, key, n=3, e=""):
    """`n` months up to `e`, as chosen with the slider; each month is set against the same month a year before."""
    F = load()["rows"]
    if len(F) < 3:
        return {"found": False}
    ms = sorted(F)
    till = [p for p in ms if not e or p <= e]
    if not till:
        return {"found": True, "before": T.month(ms[0]), "to": T.month(ms[-1])}
    last3 = till[-n:] if n else till
    short = len(last3) < n
    z = last3[-1]
    D = table()
    v = R.versus(con, key)
    own, avg = {}, {}
    if v.get("found"):
        at = {r[3]: j for j, r in enumerate(v["rows"])}
        new = {f["key"]: v["w"][f["key"]].get(f["months"][-1]) or {} for f in v["funds"] if f["files"] and f["months"]}
        for i, j in at.items():
            own[i] = round(new.get(key, {}).get(j, 0), 2)
            o = [w.get(j, 0) for k, w in new.items() if k != key]
            avg[i] = round(st.mean(o), 2) if o else None
    kinds = []
    for k, (n, low) in KIND.items():
        L, (A, g) = rows(k, D[k], last3)
        for r in L:
            r["w"], r["peer"] = (own.get(r["isin"], 0), avg.get(r["isin"])) if r["isin"] else (None, None)
        now, then = F[z]["total"][k]
        kinds.append({"k": k, "name": n, "low": low, "rows": L, "sold": A[0], "was": A[1], "grew": g, "last": [now, then, round(100 * (now / then - 1), 1)], "page": F[z]["page"].get(k), "by": [[p, *F[p]["total"][k]] for p in ms]})
    return {"found": True, "span": [T.month(last3[0]), T.month(z)], "month": T.month(z), "months": [T.month(p) for p in last3], "keys": last3, "short": short, "first": T.month(ms[0]), "out": T.day(F[z]["out"]), "url": F[z]["url"], "kinds": kinds, "stock": [[T.month(p), *F[p]["stock"]] for p in ms if F[p].get("stock")],
            "all": F[z]["total"]["Total"], "funds": sum(1 for f in v.get("funds", []) if f["files"] and f["months"]) - 1 if v.get("found") else 0,
            "src": [["Vehicles sold to customers", f"FADA release of {T.day(F[z]['out'])}, counted from vehicle registrations", F[z]["url"], "outside"], ["Earlier months", f"FADA releases for {T.month(ms[0])} to {T.month(ms[-2])}", "https://www.fada.in/press-release-list.php", "outside"]]}


def company(con, isin):
    """[[sentence, page link]] for one listed maker, newest three months; [] when it makes no vehicles FADA counts."""
    F = load()["rows"]
    if len(F) < 3:
        return []
    ms, D, out = sorted(F), table(), []
    for k, (_, low) in KIND.items():
        L, (_, g) = rows(k, D[k], ms[-3:])
        for r in L:
            if r["isin"] == isin and r["share"] >= .5:
                n = r["name"].split(",")[0]
                move = "held steady at" if abs(r["d"]) < .1 else f"{'rose' if r['d'] > 0 else 'fell'} from {r['before']:.1f}% to"
                out.append([f"Dealers sold {ind(r['sold'])} {n} {low} in the three months to {T.month(ms[-1])}, {'about as many as' if abs(r['grew']) < 1 else format(abs(r['grew']), '.0f') + ('% more than' if r['grew'] > 0 else '% fewer than')} a year before. All makers together sold {abs(g):.0f}% {'more' if g >= 0 else 'fewer'}. "
                            f"Its share of {low} {move} {r['share']:.1f}%. The share was higher than a year before in {sum(y[3] > y[4] for y in r['by'])} of the {len(r['by'])} months from {T.month(ms[0])}.", F[ms[-1]]["url"] + f"#page={F[ms[-1]]['page'].get(k, 1)}", T.day(F[ms[-1]]["out"])])
    return out


def _selftest(con=None):
    c = con or sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    F, D = load()["rows"], table()
    for k in KIND:
        assert sum(x["m"].get(p, [0, 0])[0] for x in D[k].values() for p in F) == sum(r["total"][k][0] for r in F.values()), k
    for rx, n, i in [*WHO, *((0, *v) for v in TATA.values())]:                                  # every ISIN is the company it is said to be
        if i:
            assert (e := c.execute("SELECT name_current FROM entity WHERE isin = ?", (i,)).fetchone()) and (n.split()[0] if "Enfield" not in n and "VE " not in n else "Eicher").lower() in e[0].lower(), (n, e)
    if "2026-11" in F:
        x = next(r for r in rows("PV", D["PV"], ["2026-11"])[0] if r["isin"] == "INE585B01010")
        assert (round(x["share"], 2), round(x["before"], 2)) == (40.22, 38.49), x                                   # as FADA prints them
        y = next(r for r in rows("2W", D["2W"], ["2026-09", "2026-10", "2026-11"])[0] if r["isin"] == "INE494B01023")
        assert f"{y['share']:.1f}" == "19.2", y                                                 # 19.246: rounding to 19.25 first would print 19.3
    s = company(c, "INE585B01010")
    assert s and "Maruti Suzuki cars and SUVs" in s[0][0] and company(c, "INE009A01021") == []


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest()
    c = sqlite3.connect(f"file:{(ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    for i in ("INE585B01010", "INE066A01021", "INE101A01026", "INE158A01026"):
        for s in company(c, i):
            print(s)
    print("sales self-test passed")
