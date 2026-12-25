"""Dated TWD ordinary-share reviews. Equity fund weights do not enter a valuation."""
from datetime import date
from math import isfinite
from urllib.parse import urlsplit

from engine.closing import cash, stats
from engine import valuation


def check(ok):
    if not ok:
        raise ValueError("Invalid local review")


def model(base, growth, multiple):
    check(all(type(v) in (int, float) and isfinite(v) for v in (growth, multiple)))
    check(growth > -100 and multiple > 0)
    forecast = cash(base, 1 + growth / 100)
    check(forecast > 0)
    return dict(forecast=forecast, value=cash(forecast, multiple))


def underwrite(row, packet, rows):
    n, b, a, f = (packet[k] for k in ("named", "blind", "audit", "financials"))
    check(set(packet) == {"named", "blind", "audit", "financials"})
    check(len({v["reviewer"] for v in (n, b, a) if v.get("reviewer")}) == 3)
    check(b["recognized"] is False and b["isolated"] is True and b["confidence"] in ("Low", "Medium"))
    fin = row["metric"] == "P/B"
    key = "pb" if fin else "pe"
    for v in (n, b, a):
        check(v["metric"] == row["metric"] and v["period"] == ("Dec 2027" if fin else "FY 2027"))
    check(a["symbol"] == n["symbol"] == row["code"]+".TW" and a["currency"] == "TWD")
    check(a["price"] == row["close22"] and a["priceDate"] == "2026-12-22")
    check(a["asOf"] == "2026-12-23" and a["horizon"] == "2027-12-22")
    check(a["listingChecked"] and a["actionsChecked"] and a["basisChecked"])
    check(f["assets"] > f["equity"] > 0 and f["parent"] > 0 and f["net"] > 0)
    check(abs(f["bv"] * row["pb"] - a["price"]) <= .0051 * f["bv"] + .0051 * row["pb"])
    check(f["income"] > 0 if fin else row["op"] + f["nonop"] > 0)
    for part, fields in ((n, ("bridge","multipleWhy","stress","exitRule","reason")),
                         (b, ("method","risk")), (a, ("why","rule"))):
        check(all(isinstance(part[x], str) and len(part[x].strip()) > 15 for x in fields))
    for source in n["sources"]:
        parsed = urlsplit(source["url"])
        check(parsed.scheme == "https" and parsed.hostname and source["label"])
        check(date.fromisoformat(source["date"]) <= date.fromisoformat(a["asOf"]))
    current = row[key]
    base = f["bv"] if fin else a["price"]/current
    named = model(base, n["growth"], n["exit"])
    blind = model(base, b["growth"], b["exit"])
    stress = model(base, n["stressGrowth"], n["stressExit"])
    other = blind
    if "alternative" in a:
        alt = a["alternative"]
        check(alt["case"] in ("named","blind") and len(alt["reason"]) > 30)
        other = model(base, packet[alt["case"]]["growth"], alt["exit"])
    band = sorted([named["value"], other["value"]])
    check(0 < stress["value"] < named["value"] and band[0] > 0)
    check(a["decision"] in ("Buy","Watch","Skip"))
    check((a["wait"] in ("Both","Price","Proof")) if a["decision"]=="Watch" else a["wait"] is None)
    check(a["decision"]!="Watch" or a["price"] <= band[0] or a["wait"] != "Proof")
    check(a["alert"] > 0 and (a["alert"] > a["price"] if a["decision"]=="Buy" else a["alert"] <= a["price"]))
    same = cash(named["forecast"], current)
    return dict(**a, named={**n, **named}, blind={**b, **blind}, financials=f,
                stress=stress, second=other, base=round(base, 4), current=current, unchanged=same,
                band=band, target=named["value"], next=row["test"],
                peer=stats([(k,rows[k][key]) for k in row["peers"]]), own=stats(row["history"]))


def build(book):
    research = valuation.load("twreviews.json")
    rows = {r["code"]:r for r in book["rows"]}
    check(len(rows) == 50 and rows.keys() == research.keys())
    for name, field in (("named","bridge"),("blind","method"),("audit","why"),("audit","rule")):
        check(len({packet[name][field] for packet in research.values()}) == 50)
    return {k:underwrite(r, research[k], rows) for k,r in rows.items()}
