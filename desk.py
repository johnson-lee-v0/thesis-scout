"""Build the dated issuer notebook. Never let a fund mark reset a recommendation."""
import math
from statistics import median, stdev
from datetime import date
from functools import lru_cache
from copy import deepcopy
import valuation
import independent

# Issuer adjustments replace the cohort estimates. See the evidence in outlooks.
FOCUS = {"EXPE": (18, 15), "DECK": (7.50, 12), "CVS": (7.40, 11)}


def check(ok):
    if not ok:
        raise ValueError("Invalid research record")


@lru_cache(maxsize=1)
def inputs():
    rows = {}
    for i in range(10):
        part = valuation.load(f"coverage-{i}.json")
        check(not rows.keys() & part.keys())
        rows.update(part)
    packets = valuation.load("ratios.json")
    check(set(packets) == {t for t, r in rows.items() if "second" in r})
    for t, packet in packets.items():
        reference = rows[t]["second"]
        rebuilt = independent.estimate(packet, reference["recognized"])
        check(all(reference[k] == v for k, v in rebuilt.items()))
    return rows, valuation.load("outlooks.json")


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def sample(values):
    vals = [v for _, v in values if v and v > 0]
    return dict(n=len(vals), mid=round(median(vals), 3) if vals else None,
                sd=round(stdev(vals), 3) if len(vals) > 1 else None)


def named(t, r, prior, peers, own):
    m, f = r["metric"], r["facts"]
    anchor, trend, _ = prior
    hist, near = [trend if f[k] is None else clamp(f[k], -25, 35) for k in ("trend", "recent")]
    growth = .50 * trend + .25 * hist + .25 * near
    if m == "P/B":
        roe = clamp(f["roe"] or 0, -20, 30)
        growth = roe * (.4 if roe > 0 else 1)
        # Book is worth more only where returns justify a premium.
        anchor = .35 * min(anchor, 1.5) + .65 * clamp((.65*roe + 3.5 - 3) / 7, .35, 3.5)
    elif m == "P/E" and f["margin"] is not None and f["mid"] is not None:
        growth += clamp(25 * (f["mid"]-f["margin"]) / max(abs(f["margin"]), 5), -22, 10)
    elif m == "P/FCF":
        anchor = min(anchor, 20)
        if f["cf"] is not None:
            growth += clamp(15*(1-f["cf"]), -18, 8)
    elif m == "P/OCF":
        anchor = min(anchor, 17)
    # Do not let a tiny peer sample or a near-zero historical denominator set the price.
    def observed(s):
        return clamp(s["mid"], anchor*.5, anchor*1.6) if s["n"] >= 3 else anchor
    exit_mult = round(.5*anchor + .25*observed(peers) + .25*observed(own), 3)
    forecast = round(r["base"]*(1+growth/100), 4)
    if t in FOCUS:
        forecast, exit_mult = FOCUS[t]
    return dict(forecast=forecast, exit=exit_mult, anchor=round(anchor, 3),
                growth=round(100*(forecast/r["base"]-1), 2), direct=t in FOCUS,
                value=round(forecast*exit_mult, 2))


def rate(r, low, high, target, *, early=True):
    # The first screen cannot issue a Buy. An independently reviewed case can, before the next results.
    f = r["facts"]
    declining = (f["recent"] or 0) < -5 and (f["trend"] or 0) < 1
    strained = (r["metric"] == "P/E" and (f["cf"] is not None and f["cf"] < .35)
                and (f["margin"] or 0) > (f["mid"] or 0))
    risk = r["confidence"] == "Low"
    if early and r.get("hold"):
        return "Watch", r["hold"]
    if early and r["model"]["direct"]:
        return "Watch", "The issuer forecast differs from the industry screen. Put the competing assumptions side by side before relying on the apparent discount."
    if r.get("hold"):
        return "Watch", "Reconcile the change in the business or accounting basis before relying on the old economics."
    if r["model"]["direct"]:
        return "Watch", "The industry comparison looks attractive. The case still needs the operating evidence described above."
    if (declining or strained) and risk:
        return "Skip", ("Sales are shrinking on a weak longer trend. I would revisit after a recovery in customer demand."
                        if declining else "Cash after capital spending trails profit even with above-normal margins. I need evidence the spending will earn a return.")
    if r["price"] > high * 1.20 and (risk or strained or declining or (f["recent"] or 0) < 5):
        return "Skip", "Both methods fall well short of the mark. Current growth or cash quality makes a sustained premium difficult to defend."
    if early:
        if r["price"] > high:
            return "Watch", "The mark exceeds both estimates. An early entry depends on better operating results or a more durable premium than either model assumes."
        if r["price"] < low:
            return "Watch", "Both estimates exceed the mark. The risk is that both overstate sustainable profit or cash. Test that shared assumption now."
        if target > r["price"]:
            return "Watch", "The named case has upside but the anonymous case does not. An early entry depends on how much growth the business can keep after reinvestment."
        return "Watch", "Only the more optimistic assumptions can justify this mark. The named case leaves little room for an operating setback."
    if r["price"] > high:
        return "Watch", "Both approaches need stronger economics at this price. The operating test would help justify a higher multiple."
    if r["price"] < low:
        return "Watch", "Both estimates exceed the fund mark. Verify a fresh close and whether the business can sustain the forecast before upgrading."
    if target > r["price"]:
        return "Watch", "The industry comparison points to a discount. The independent cash calculation questions how much of the forecast investors can keep."
    return "Watch", "The cash calculation is more generous. I would give more weight to the industry comparison until the operating test is met."


CLOSE_PEERS = {"EXPE": {"ABNB", "BKNG"}, "DECK": {"NKE", "LULU", "RL", "TPR"},
               "CVS": {"CI", "HUM", "UNH", "ELV", "CNC"}}


def watch_reason(price, band):
    # Crossing an alert directs attention. It never sets the required return.
    return "Both" if band and price > band[0] else "Proof"


def calc(doc, notes, sources):
    calls = doc["decisions"]
    tickers = {r["tickers"][0] for r in doc["indexScan"]["rows"]}
    check(notes.keys() == tickers | set(calls))
    for t in sources["pauses"]:
        check(t in notes and t in sources["events"])
        notes[t]["hold"] = "A material transaction is pending. Standalone amounts cannot value the combined company or establish closing proceeds."
    for t, r in notes.items():
        new = t not in calls
        if new:
            m = r["metric"]
            matches = [[k, a["spot"][1]] for k, a in notes.items() if k != t and (k in CLOSE_PEERS[t] if t in CLOSE_PEERS else a.get("group") == r["group"])
                       and a.get("spot") and a.get("ratio") == m and (not a.get("hold") or k in sources["pauses"])]
            r["peers"] = sorted(matches)
            r["peer"] = sample(matches)
            r["own"] = sample(r["history"])
            r["model"] = named(t, r, sources["groups"][r["group"]], r["peer"], r["own"])
            calls[t] = dict(price=r["price"], priceDate="2026-12-21", currency="USD", asOf=sources["date"],
                            target=None if r.get("hold") else r["model"]["value"], next=r["test"])
        c = calls[t]
        if "second" in r:
            b = r["second"]
            claims = 0 if new else doc["valuations"][t]["model"]["netDebtPerShare"]
            b["estimate"] = round(r["base"] * (1+b["growth"]/100)*b["exit"] - claims, 2)
            r["claims"] = claims
            if b["estimate"] <= 0:
                r["hold"] = "The independent enterprise estimate fails to cover senior claims. Equity is a residual option."
        else:
            b = c.get("blind")
        if not r.get("hold") and c["target"] and b:
            c["band"] = sorted([c["target"], b["estimate"]])
        else:
            c["band"] = None
        if new:
            a, z = c["band"] or (None, None)
            c["decision"], r["why"] = rate(r, a, z, c["target"], early="entry" in sources)
            c["alert"] = round(c["target"]/1.2, 2) if c["band"] else None
            c["wait"] = None if c["decision"] == "Skip" else watch_reason(c["price"], c["band"])
        elif c["decision"] == "Watch" and c["band"] and c["price"] > c["band"][0] and c["wait"] == "Proof":
            c["wait"] = "Both"
    doc.update(notebook=notes, outlooks=sources)


def extend(doc):
    calc(doc, *deepcopy(inputs()))


def validate_research(src, rated):
    """Keep a source mention distinct from Scout's own industry comparisons."""
    groups = {(i, j): group for i, row in enumerate(src["readings"][:-1])
              for j, group in enumerate(row["groups"])}
    subjects = set(src["names"])
    check(all(item.get("angle") for item in src["names"].values()))
    assigned = set()
    for key, group in groups.items():
        symbols = group["tickers"]
        check(group.get("industry") and len(symbols) == len(set(symbols)))
        check(set(symbols) <= rated | subjects)
        assigned.update((key, t) for t in symbols)
    check(subjects <= {t for _, t in assigned})
    for x in src["applications"]:
        key = x["reading"], x["group"]
        check(key in groups and x["why"] and x["tickers"])
        for t in x["tickers"]:
            check(t in rated and (key, t) not in assigned)
            assigned.add((key, t))
    check(set(groups) == {key for key, _ in assigned})


def validate_entry(entry, notes, calls, stamp):
    check(date.fromisoformat(entry["asOf"]) <= stamp.date())
    items, priority = entry["cases"], entry["priority"]
    check(set(items) == set(calls))
    check(priority and len(priority) == len(set(priority)) and set(priority) <= set(items))
    for t, item in items.items():
        check(all(isinstance(item.get(k), str) and item[k].strip()
                  for k in ("view", "signal", "breaks")))
        if t in priority:
            check(item.get("whyNow") and calls[t]["decision"] == "Watch")
        c = calls[t]
        if notes[t].get("model") and c["decision"] == "Watch":
            check(c["wait"] == watch_reason(c["price"], c.get("band")))


def validate(doc, stamp):
    notes, src = doc["notebook"], doc["outlooks"]
    if "entry" in src:  # Retain validation of older editions and their original explanations.
        validate_entry(src["entry"], notes, doc["decisions"], stamp)
    for t in src.get("pauses", []):
        check(t in src["events"] and notes[t].get("hold"))
    index = {q["tickers"][0] for q in doc["indexScan"]["rows"]}
    check(notes.keys() == doc["decisions"].keys() and index <= notes.keys())
    check(len(src["readings"]) == 6 and date.fromisoformat(src["date"]) <= stamp.date())
    leads = {t for row in src["readings"][0]["groups"] for t in row["tickers"]}
    check(len(leads) == 46 and set(src["names"]) == leads | {"ASX", "2454.TW"})
    if "applications" in src:  # Earlier editions predate the industry links.
        validate_research(src, set(notes))
    check(len(src["directory"]) == 54 and sum(bool(x["url"]) for x in src["directory"]) == 50)
    check(all(item["url"].startswith("https://") and item["label"] and item["view"] for item in src["names"].values()))
    check(all(len(records) == 5 and all(0 < a <= b and actual > 0 and u and v
              for _, a, b, actual, u, v in records) for records in src["guides"].values()))
    for t, r in notes.items():
        c = doc["decisions"][t]
        if t in index:
            check(all(r.get(k) for k in ("case", "view", "challenge", "test", "confidence", "latest", "filed")))
            check(r["group"] in src["groups"] and len(r["annual"]) <= 5)
            check(r["latest"][0] <= r["filed"] <= src["date"])
        if "second" in r:
            b = r["second"]
            check(b["recognized"] is False and b["reason"] and b["exit"] > 0)
            check(b["estimate"] == round(r["base"]*(1+b["growth"]/100)*b["exit"]-r["claims"], 2))
        if "model" in r:
            a = r["model"]
            check(r["price"] == c["price"] and c["currency"] == "USD" and c["priceDate"] <= c["asOf"])
            check(r["base"] > 0 and r["shares"] > 0 and r["price"] > 0 and r["why"])
            check(a["value"] == round(a["forecast"]*a["exit"], 2))
            check(r["own"] == sample(r["history"]) and r["peer"] == sample(r["peers"]))
            check(a == named(t, r, src["groups"][r["group"]], r["peer"], r["own"]))
            check(c["target"] == (None if r.get("hold") else a["value"]))
            check((c["decision"], r["why"]) == rate(r, *(c["band"] or [None,None]), c["target"], early="entry" in src))
        if r.get("hold"):
            check(c["band"] is None)
        else:
            b = r.get("second") or c["blind"]
            check(c["band"] == sorted([c["target"], b["estimate"]]) and all(
                math.isfinite(k) and k > 0 for k in c["band"]))
