"""Load broad macro files into macro_series (called by init_db).

Sources (all free, raw files under data/raw):
  mospi/iip_2022-23_monthly_<y>.json   MoSPI API, IIP base 2022-23 (general, sectoral, use-based, 2-digit NIC)
  rbih/*.json                          RBIH mirror of RBI DBIE (https://dbie.rbihub.in/data/<slug>.json)
  macro/frankfurter_USD_2019_2026.json ECB reference rates via frankfurter.dev
  macro/gpr_daily_recent.xls           Caldara-Iacoviello daily GPR (GPRD), file fetched 2026-12-15: CURRENT vintage, so values for
                                       past days may differ from what was published then; announced_at NULL, verification unverified.
                                       Used for the IPS regime flag 'today' (95th pct of the prior 250), never in a historical test.
announced_at policy (no hindsight): set only where the value is a market fact public that day (T-bill auction
cut-offs, call-money range, ECB reference rate). Everything else (IIP, WPI, M3, credit, reserves) keeps
announced_at NULL because the release timestamp was not captured, so pit.as_of() excludes it from tests.
All MoSPI/RBI figures are CURRENT published (revised) values, not first prints.
"""
import json, re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                       "September", "October", "November", "December"], 1)}


def slug(s):
    return re.sub(r"[^A-Z0-9]+", "_", s.upper()).strip("_")[:40]


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _rbih(name):
    j = json.loads((RAW / f"rbih/{name}.json").read_text(encoding="utf-8"))
    j = j.get("data", j)
    return j.get("data", j) if isinstance(j, dict) and "data" in j else j


def _ym(s):
    for f in ("%b-%Y", "%b %Y", "%B  %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), f)
        except ValueError:
            pass
    return None


def rows(fetched):
    out = []  # (series_id, period, value, unit, layer, source_type, source, url, as_of, announced_at, fetched_at, verification)
    add = lambda sid, p, v, unit, src, url, ann=None, st="regulator", ver="unverified", layer="A": \
        out.append((sid, p, v, unit, layer, st, src, url, p, ann, fetched, ver)) if v is not None else None

    from mospi_releases import lookup                   # actual IIP release dates from MoSPI's ARC (FY2026-27 only)
    rel = lookup()
    for f in sorted((RAW / "mospi").glob("iip_2022-23_monthly_*.json")):
        for r in json.loads(f.read_text(encoding="utf-8"))["rows"]:
            sid = "IIP22." + slug(r["category"] + ("." + r["sub_category"] if r.get("sub_category") else ""))
            p = f"{r['year']}-{MONTHS[r['month']]:02d}"
            add(sid, p, _num(r["index"]), "index 2022-23=100", "MoSPI IIP", "https://api.mospi.gov.in/api/iip/getIipData", ann=rel.get(("IIP", p)), ver="verified")
            add(sid + "_YOY", p, _num(r["growth_rate"]), "% yoy", "MoSPI IIP", "https://api.mospi.gov.in/api/iip/getIipData", ann=rel.get(("IIP", p)), ver="verified")

    url = "https://dbie.rbihub.in/data/{}.json"
    for r in _rbih("treasury-bill-auctions"):
        d = _ym(r["auction_date"])
        if d and d.year >= 2019:
            ds = d.strftime("%Y-%m-%d")
            add(f"TBILL_{r['tenor'].split('-')[0]}D_CUTOFF_YIELD", ds, _num(r["implicit_yield"]), "% pa",
                "RBI T-bill auction (RBIH mirror)", url.format("treasury-bill-auctions"), ann=ds)
    for r in _rbih("daily-call-money-rates"):
        if r["date"] >= "2019":
            add("CALLMONEY_MIN", r["date"], _num(r["minRate"]), "% pa", "RBI call money (RBIH mirror)", url.format("daily-call-money-rates"), ann=r["date"])
            add("CALLMONEY_MAX", r["date"], _num(r["maxRate"]), "% pa", "RBI call money (RBIH mirror)", url.format("daily-call-money-rates"), ann=r["date"])
    for r in _rbih("forex-reserves-weekly"):
        d = _ym(r["weekEnded"])
        if d and d.year >= 2019:
            for k in ("totalReservesUSD", "foreignCurrencyUSD", "goldUSD"):
                add("FXRES_" + slug(k), d.strftime("%Y-%m-%d"), _num(r.get(k)), "USD mn", "RBI WSS (RBIH mirror)", url.format("forex-reserves-weekly"))
    for r in _rbih("money-stock-measures"):
        if r["date"] >= "2019":
            add("M3", r["date"], _num(r["values"].get("m3")), "INR cr", "RBI money stock (RBIH mirror)", url.format("money-stock-measures"))
    w = _rbih("wholesale-price-index")["bases"][0]          # base 2011-12; rows = months, cols = commodities
    keep = [i for i, c in enumerate(w["commodities"]) if c["code"].count(".") <= 1]
    for mi, m in enumerate(w["months"]):
        d = _ym(m)
        if d and d.year >= 2019:
            for i in keep:
                add("WPI11." + slug(w["commodities"][i]["label"]), d.strftime("%Y-%m"), _num(w["values"][mi][i]),
                    "index 2011-12=100", "RBI Bulletin T22 (RBIH mirror)", url.format("wholesale-price-index"))
    c = _rbih("bank-credit-by-sector")
    for it in c["items"]:
        for p, v in zip(c["periods"], it["values"]):
            d = _ym(p)
            if d:
                add("CREDIT." + slug(it["code"] + "_" + re.sub(r"[¹²³⁴]", "", it["label"])), d.strftime("%Y-%m-%d"), _num(v),
                    "INR cr", "RBI Bulletin T15 (RBIH mirror)", url.format("bank-credit-by-sector"))

    fx = json.loads((RAW / "macro/frankfurter_USD_2019_2026.json").read_text(encoding="utf-8"))
    for d, rates in fx["rates"].items():
        for ccy, v in rates.items():
            add(f"ECB_USD{ccy}", d, v, f"{ccy} per USD", "ECB reference rate via frankfurter.dev",
                "https://api.frankfurter.dev/v1/", ann=d, ver="verified", layer="E")
    return out


def load_gpr(con, fetched="2026-12-15"):
    """GPRD from the xls for days not already in GPR_DAILY (the 7 MCP rows stay as they are)."""
    import pandas as pd
    f = RAW / "macro/gpr_daily_recent.xls"
    if not f.exists():
        return 0
    g = pd.read_excel(f)
    g = g[pd.to_numeric(g["DAY"], errors="coerce").notna() & pd.to_numeric(g["GPRD"], errors="coerce").notna()]
    have = {p for (p,) in con.execute("SELECT period FROM macro_series WHERE series_id = 'GPR_DAILY'")}
    r = [("GPR_DAILY", d, float(v), "index", "F", "vendor_reported", "Caldara-Iacoviello daily GPR xls (current vintage, fetched 2026-12-15)",
          "https://www.matteoiacoviello.com/gpr.htm", d, None, fetched, "unverified")
         for d, v in ((f"{int(x)}"[:4] + "-" + f"{int(x)}"[4:6] + "-" + f"{int(x)}"[6:], y) for x, y in zip(g["DAY"], g["GPRD"])) if d not in have]
    con.executemany("""INSERT INTO macro_series (series_id, period, value, unit, layer, source_type, source, source_url,
                       as_of, announced_at, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", r)
    return len(r)


def load_db(con, fetched="2026-12-15"):
    load_gpr(con, fetched)
    r = rows(fetched)
    con.executemany("""INSERT INTO macro_series (series_id, period, value, unit, layer, source_type, source, source_url,
                       as_of, announced_at, fetched_at, verification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", r)
    return len(r)


if __name__ == "__main__":
    r = rows("2026-12-15")
    ids = {x[0] for x in r}
    assert any(x[0] == "IIP22.GENERAL" and x[1] == "2026-10" and x[2] == 126.3 for x in r)   # MoSPI Oct-2026 print
    assert any(x[0] == "TBILL_91D_CUTOFF_YIELD" and x[1] == "2026-10-28" and x[2] == 5.9337 for x in r)
    assert all(x[9] is None for x in r if x[0].startswith(("WPI11", "M3", "CREDIT", "FXRES")))
    assert all(x[9] is None or x[1] >= "2026-03" for x in r if x[0].startswith("IIP22"))       # dated only where the ARC says 'Released on' 
    print(len(r), "rows,", len(ids), "series")
