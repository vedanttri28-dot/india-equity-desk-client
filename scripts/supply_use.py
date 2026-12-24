"""Who sells to whom in India, from the government's own accounts. No network, no database write.

    supply_use.py            read the workbook, check it, write data/processed/supply_use_2023-24.json
    supply_use.py check      the same checks without writing

Source: MoSPI, Supply and Use Tables 2023-24 (base 2022-23), published 15 May 2026, revised 31 Aug 2026, corrected 20 Nov 2026
(crude petroleum and natural gas had swapped names). Raw file and note: data/raw/macro/mospi_supply_use/, with sha256 in manifest.json.

What a flow is: rupees crore of product group A used by the industries of group B in the year, at purchasers' prices. So it includes
imported goods of that kind, trade and transport margins and product taxes. It is a flow between kinds of goods and industries, not
between named companies. The grouping of 155 products and 67 industries into 34 sectors, and of NSE industries onto them, is ours (inferred).
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/macro/mospi_supply_use"
OUT = ROOT / "data/processed/supply_use_2023-24.json"
STAGE = ["From the ground", "Energy and materials", "Parts and machines", "Finished goods", "Building and services", "Final buyers"]
R = lambda *a: [n for x in a for n in (range(x[0], x[1] + 1) if isinstance(x, tuple) else [x])]
# key: name, stage, product numbers, industry columns (0 = first column of the sheet), NSE basic industries
G = {
    "farm": ("Farming and fishing", 0, R((1, 41)), R((2, 5)), ["Other Agricultural Products"]),
    "coal": ("Coal", 0, [42], [6], ["Coal"]),
    "oilgas": ("Crude oil and gas", 0, [43, 44], [7, 8], ["Oil Exploration & Production"]),
    "ores": ("Ores and minerals", 0, R((45, 51)), [9, 10, 11], ["Industrial Minerals", "Trading - Minerals"]),
    "fuels": ("Petrol, diesel, fuels", 1, [85, 86], [31], ["Refineries & Marketing", "Lubricants"]),
    "power": ("Electricity", 1, [128], [43], ["Power Generation", "Power Distribution", "Integrated Power Utilities", "Power - Transmission"]),
    "gaswater": ("Gas, water and waste", 1, [129, 130, 131], [44, 45, 46], ["LPG/CNG/PNG/LNG Supplier", "Trading - Gas", "Gas Transmission/Marketing"]),
    "steel": ("Steel", 1, [98, 99, 100], [21], ["Iron & Steel", "Iron & Steel Products", "Castings & Forgings"]),
    "metals": ("Aluminium, copper, gold", 1, [101], [22], ["Aluminium", "Copper", "Zinc", "Diversified Metals"]),
    "cement": ("Cement and glass", 1, [96, 97], [35], ["Cement & Cement Products", "Ceramics", "Electrodes & Refractories"]),
    "chemicals": ("Chemicals, fertilisers", 1, R((87, 91), 93, 94, 95), [32], ["Specialty Chemicals", "Commodity Chemicals", "Carbon Black", "Industrial Gases", "Explosives", "Petrochemicals", "Fertilizers", "Pesticides & Agrochemicals", "Paints", "Personal Care"]),
    "paper": ("Paper, wood, furniture", 1, R((79, 82)), R((36, 39)), []),
    "metalgoods": ("Metal goods", 2, [102, 103], [23], []),
    "rubber": ("Tyres and plastics", 2, [83, 84], [34], ["Tyres & Rubber Products", "Plastic Products - Industrial"]),
    "machines": ("Machinery, tractors", 2, R((104, 108)), [29, 41], ["Compressors, Pumps & Diesel Engines", "Abrasives & Bearings", "Industrial Products", "Other Industrial Products", "Construction Vehicles", "Tractors"]),
    "electrical": ("Electrical equipment", 2, R((109, 112), 114), [28], ["Heavy Electrical Equipment", "Other Electrical Equipment", "Cables - Electricals", "Household Appliances"]),
    "electronics": ("Electronics, phones", 2, [113, 115, 116, 117], R((24, 27)), ["Consumer Electronics", "Telecom -  Equipment & Accessories", "Medical Equipment & Supplies"]),
    "food": ("Food, drink, tobacco", 3, R((52, 69)), R((12, 17)), ["Edible Oil", "Sugar", "Tea & Coffee", "Animal Feed", "Packaged Foods", "Other Food Products", "Breweries & Distilleries", "Other Beverages", "Cigarettes & Tobacco Products", "Diversified FMCG"]),
    "textiles": ("Clothes and textiles", 3, R((70, 78)), [18, 19, 20], ["Other Textile Products", "Garments & Apparels", "Footwear"]),
    "medicines": ("Medicines", 3, [92], [33], ["Pharmaceuticals", "Biotechnology"]),
    "vehicles": ("Cars, ships, aircraft", 3, R((118, 124)), [30], ["2/3 Wheelers", "Passenger Cars & Utility Vehicles", "Commercial Vehicles", "Auto Components & Equipments", "Ship Building & Allied Services", "Railway Wagons", "Aerospace & Defense"]),
    "jewellery": ("Gems and jewellery", 3, [125], [40], ["Gems, Jewellery And Watches", "Stationary"]),
    "other": ("Other factory goods", 3, [126], [], []),         # the table's own catch-all: nearly every industry makes some, so no single buyer industry belongs here
    "construction": ("Construction", 4, [127], [42], ["Civil Construction"]),
    "trade": ("Shops and wholesale", 4, [132, 133], [54], ["Diversified Retail", "E-Retail/ E-Commerce", "Internet & Catalogue Retail", "Speciality Retail", "Trading & Distributors"]),
    "transport": ("Transport and storage", 4, R((135, 140)), R((47, 52)), ["Logistics Solution Provider", "Shipping", "Airline", "Port & Port services", "Airport & Airport services", "Oil Storage & Transportation"]),
    "hotels": ("Hotels and restaurants", 4, [134], [55], ["Hotels & Resorts", "Restaurants"]),
    "telecom": ("Telecom", 4, [141], [53], ["Telecom - Cellular & Fixed line services", "Telecom - Infrastructure", "Other Telecom Services"]),
    "finance": ("Banks and finance", 4, [142], [56], ["Private Sector Bank", "Public Sector Bank", "Other Bank", "Housing Finance Company", "Investment Company", "Non Banking Financial Company (NBFC)", "Holding Company", "Other Financial Services", "Microfinance Institutions", "Financial Institution", "Financial Technology (Fintech)", "Stockbroking & Allied", "Asset Management Company", "Financial Products Distributor", "Exchange and Data Platform", "Depositories, Clearing Houses and Other Intermediaries"]),
    "insurance": ("Insurance", 4, [143], [57], ["General Insurance", "Life Insurance"]),
    "property": ("Property", 4, [144, 145], [58, 64], ["Residential, Commercial Projects", "Real Estate Investment Trusts (REITs)"]),
    "software": ("IT services", 4, [150], [61], ["Computers - Software & Consulting", "Software Products", "IT Enabled Services"]),
    "business": ("Business services", 4, R((146, 149)), [62, 63, 65], ["Business Process Outsourcing (BPO)/ Knowledge Process Outsourcing (KPO)", "Diversified Commercial Services", "Tour, Travel Related Services"]),
    "health": ("Hospitals and clinics", 4, [153], [60], ["Hospital", "Healthcare Service Provider", "Healthcare Research, Analytics & Technology"]),
    "public": ("Public services, media", 4, [151, 152, 154, 155], [59, 66, 67, 68], ["Film Production, Distribution & Exhibition", "Media & Entertainment", "TV Broadcasting & Software Production", "E-Learning"]),
}
FINAL = {"homes": ("Households", [70]), "state": ("Government", [71]), "assets": ("New plant, buildings", [72, 73, 74]), "exports": ("Exports", [75])}
NOT_PLACED = {"Diversified"}


def num(x):
    return float(x) if isinstance(x, (int, float)) else 0.0


def read():
    import openpyxl
    w = openpyxl.load_workbook(RAW / "sut_2023_24.xlsx", data_only=True, read_only=True)
    grid = lambda n: [list(r) + [None] * (81 - len(r)) for r in w[n].iter_rows(values_only=True)]
    use, sup = grid("Use Table 2023-24"), grid("Supply Table 2023-24")
    assert "Rs. Crore" in " ".join(str(c) for c in sup[0] if c) and "Rs. Crore" in " ".join(str(c) for c in use[0] if c), "unit is not Rs crore"
    assert [use[1][i] for i in (69, 70, 71, 72, 73, 74, 75, 76)] == ["Intermediate Consumption", "PFCE", "GFCE", "GFCF", "CII", "Net Acquisition of Valuables", "Export", "Total Use at PP"], use[1][69:77]
    assert (sup[1][69], sup[1][72], sup[1][77]) == ("Supply at BP", "Imports after cif adjustment", "Supply at PP")
    P = lambda g: {int(r[0]): r for r in g[2:] if isinstance(r[0], (int, float)) or str(r[0]).isdigit()}
    foot = {str(r[1]).strip(): r for r in use if r[0] is None and r[1]}
    return P(use), P(sup), foot


def build():
    use, sup, foot = read()
    prod, ind = [p for g in G.values() for p in g[2]], [c for g in G.values() for c in g[3]]
    assert sorted(prod) == list(range(1, 156)) == sorted(use) == sorted(sup), "every product must sit in exactly one sector"
    assert sorted(ind) == list(range(2, 69)), "every industry must sit in exactly one sector"
    for p, r in use.items():                                    # rows and columns must equal the ministry's printed totals
        assert abs(sum(num(r[c]) for c in range(2, 69)) - num(r[69])) < 1.5, (p, "row total")      # the source itself is out by 1 crore on product 126
        assert abs(num(r[69]) + sum(num(r[c]) for c in range(70, 76)) - num(r[76])) < 1.5, (p, "total use")
        assert abs(num(r[76]) - num(sup[p][77])) < max(2, 1e-4 * num(r[76])), (p, "use is not supply", num(r[76]), num(sup[p][77]))
    for c in range(2, 70):
        assert abs(sum(num(r[c]) for r in use.values()) - num(foot["Total Use"][c])) < 2, (c, "column total")
    flow, neg = [], 0
    ends = {**{k: g[3] for k, g in G.items()}, **{k: f[1] for k, f in FINAL.items()}}
    for a, g in G.items():
        for b, cols in ends.items():
            v = sum(num(use[p][c]) for p in g[2] for c in cols)
            if v < -.5:
                neg += 1
            if v >= 1:
                flow.append([a, b, round(v)])
    nodes = {}
    for k, (name, stage, ps, cs, basic) in G.items():
        home, imp = sum(num(sup[p][69]) for p in ps), sum(num(sup[p][72]) for p in ps)
        # total use, not supply: the two agree, and use is what the arrows add up to
        nodes[k] = {"name": name, "stage": stage, "total": round(sum(num(use[p][76]) for p in ps)), "imported": round(100 * imp / (home + imp), 1), "buys": round(sum(num(foot["Total Use"][c]) for c in cs)),
                    "makes": [str(use[p][1]).strip() for p in sorted(ps, key=lambda p: -num(use[p][76]))[:4]], "basic": basic}
    for k, (name, cs) in FINAL.items():
        nodes[k] = {"name": name, "stage": 5, "buys": round(sum(num(r[c]) for r in use.values() for c in cs)), "total": 0, "basic": []}
    inter = sum(v for a, b, v in flow if b in G)
    assert abs(inter - num(foot["Total Use"][69])) < 400, (inter, num(foot["Total Use"][69]))
    return {"source": "Ministry of Statistics, Supply and Use Tables 2023-24, base 2022-23", "period": "2023-24", "published": "2026-05-15", "revised": "2026-11-20", "url": "https://www.mospi.gov.in/publications-reports/innerpage/847",
            "unit": "Rs crore, purchasers' prices", "verification": "verified against the printed row and column totals; grouping into sectors inferred", "sha256": hashlib.sha256((RAW / "sut_2023_24.xlsx").read_bytes()).hexdigest(),
            "between_industries": round(num(foot["Total Use"][69])), "negative_groups_left_out": neg, "stages": STAGE, "nodes": nodes, "flows": flow}


if __name__ == "__main__":
    d = build()
    v = {(a, b): x for a, b, x in d["flows"]}
    top = lambda b: sorted(((x, a) for (a, q), x in v.items() if q == b and a != b), reverse=True)[:4]
    print(len(d["flows"]), "flows;", d["between_industries"], "crore between industries;", d["negative_groups_left_out"], "negative groups left out")
    for k in ("construction", "vehicles", "power", "steel", "fuels", "hotels"):
        print(k, top(k), "imported", d["nodes"][k]["imported"])
    assert top("fuels")[0][1] == "oilgas" and top("steel")[0][1] in ("ores", "steel", "coal", "metals") and v["steel", "construction"] > v["steel", "food"]
    if sys.argv[1:] != ["check"]:
        OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print("written", OUT)
