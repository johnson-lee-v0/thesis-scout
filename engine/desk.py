"""Build the dated issuer notebook. Never let a fund mark reset a recommendation."""
import math
from statistics import median, stdev
from datetime import date
from functools import lru_cache
from copy import deepcopy
from engine import valuation
from engine import independent
from engine import closing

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



def thesis(x, challenge):
    """Business first. No quote, target, rating or subsequent outcome enters this pass."""
    import re
    for text in (x["view"], x["signal"], x["breaks"], challenge["challenge"]):
        check(isinstance(text, str) and len(text.strip()) > 24)
    check(not re.search(r"\b(wait (?:until|for (?:proof|confirmation|evidence))|revisit (?:if|once|when)|need confirmation)\b", x["view"], re.I))
    return dict(view=x["view"], contrary=challenge["challenge"], early=x["signal"], falsifier=x["breaks"])


def economics(c, b, blind):
    """Separate per-share growth from repricing. Use historical marks only."""
    out = {}
    if not c.get("band") or not c.get("price"):
        return out
    if blind and blind["exit"] is not None and not blind["recognized"]:
        est = round(b["base"] * (1 + blind["growth"]/100) * blind["exit"] - b["claims"], 2)
        out["sensitivity"] = est
        out["belowAll"] = c["price"] < min(c["band"][0], est)
    return out


def decide(prior, record, case, stamp):
    """Retain a screen unless a complete independent issuer review supersedes it.

    Neither crossing the alert nor reporting the forecast outcome is a prerequisite.
    A new target requires a separate rebuild of the underlying valuations.
    """
    if record is None:
        return prior
    n, b, v, q = (record[k] for k in ("named", "blind", "reconciliation", "close"))
    day = date.fromisoformat(record["asOf"])
    check(date.fromisoformat(prior["asOf"]) <= day <= stamp)
    check(date.fromisoformat(q["date"]) <= day and q["date"] == v["latestSession"])
    check(q["currency"] == prior["currency"] and q["price"] > 0 and math.isfinite(q["price"]))
    check(q["regular"] is True and q["verified"] is True and q["tradable"] is True)
    check(q["source"].startswith("https://") and q["actions"].startswith("https://"))
    check(len({k["reviewer"] for k in (n,b,v) if k["reviewer"]}) == 3)
    check(b["recognized"] is False and b["isolated"] is True and prior.get("band"))
    check(n["period"] == b["period"] == v["period"] and v["period"])
    check(n["unit"] == b["unit"] == v["unit"] and v["unit"])
    for side in (n,b):
        check(side["forecast"] > 0 and side["exit"] > 0 and side["method"].strip())
    check(n["sources"] and v["sources"] and all(u.startswith("https://") for u in n["sources"]+v["sources"]))
    named, anon = [round(k["forecast"] * k["exit"] - k["claims"], 2) for k in (n,b)]
    check(named == prior["target"] and sorted([named, anon]) == prior["band"])
    check(v["verified"] is True and v["actionsChecked"] is True and v["basisChecked"] is True)
    check(all(isinstance(v[k], str) and len(v[k].strip()) > 24 for k in ("whyNow","loss","disagreement","exitRule")))
    check(v["view"] == case["view"] and v["falsifier"] == case["falsifier"])
    rating = record["decision"]
    check(rating in ("Buy","Watch","Skip"))
    wait = record.get("wait")
    check(wait in ("Both","Price","Proof") if rating == "Watch" else wait is None)
    if rating == "Watch" and q["price"] > prior["band"][0]:
        check(wait in ("Both","Price"))
    return dict(prior, previous=prior, decision=rating, asOf=record["asOf"], wait=wait,
                price=q["price"], priceDate=q["date"], why=v["whyNow"], priceSources=[dict(label="Official close",url=q["source"]),
                    dict(label="Listing and corporate actions",url=q["actions"])])


def run_cases(src):
    # Build and challenge the operating forecasts before consulting the valuation.
    checks = src["reassessment"]["challenges"]
    items = {**src["entry"]["cases"], **src["nasdaq100"]["cases"]}
    return {t:thesis(x, checks[t]) for t,x in items.items()}


def review_all(doc, cases):
    from engine import recheck
    src = doc["outlooks"]
    rerun = src["reassessment"]
    ratios = valuation.load("ratios.json")
    for t, c in doc["decisions"].items():
        b = doc["notebook"][t]
        i = rerun["packets"].get(t)
        blind = recheck.value(i,ratios[t]) if i else None
        b["recheck"] = dict(economics(c,b,blind), blind=blind)
        doc["decisions"][t] = decide(c,rerun["signed"].get(t),cases[t],date.fromisoformat(rerun["date"]))


def validate_pass(doc, stamp):
    from engine import recheck
    src = doc["outlooks"]
    ndx, run = src["nasdaq100"], src["reassessment"]
    calls = doc["decisions"]
    rows = ndx["rows"]
    issuers = {r["ticker"] for r in rows}
    symbols = [s for r in rows for s in r["tickers"]]
    check(len(issuers) == len({r["cik"] for r in rows}) == len(rows) == 100)
    check(len(set(symbols)) == len(symbols) == ndx["shareCount"])
    check(all(r["ticker"] in r["tickers"] for r in rows))
    check(set(ndx["cases"]) == issuers - set(calls) - set(src["names"]))
    check(ndx["announcement"] <= ndx["effective"] <= ndx["date"] <= run["date"])
    check(date.fromisoformat(run["date"]) <= stamp.date() and run["date"] == src["entry"]["asOf"])
    check(set(run["signed"]) <= set(calls))
    check(set(run["challenges"]) == issuers | set(src["names"]) | set(calls))
    check(all(len(x["challenge"].strip()) > 24 for x in run["challenges"].values()))
    for t, x in ndx["cases"].items():
        check(0 < x["months"] <= 60 and x["read"] and x["confidence"] and x["sources"])
        check(all(s["url"].startswith("https://") and s["label"] for s in x["sources"]))
    cases = run_cases(src)
    ratios = valuation.load("ratios.json")
    codes = run["packets"]
    check(set(codes.values()) == {f"X{i:04d}" for i in range(1,len(codes)+1)})
    check(set(codes) <= set(calls) & set(ratios))
    for t, c in calls.items():
        b = doc["notebook"][t]
        prior = c.get("previous",c)
        check("previous" not in prior)
        blind = recheck.value(codes[t],ratios[t]) if t in codes else None
        check(b["recheck"] == dict(economics(prior,b,blind), blind=blind))
        check(c == decide(prior,run["signed"].get(t),cases[t],date.fromisoformat(run["date"])))


def calc(doc, notes, sources):
    cases = run_cases(sources) if "reassessment" in sources else None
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
    if cases:
        review_all(doc, cases)


def extend(doc):
    calc(doc, *deepcopy(inputs()))
    closing.apply(doc)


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
            check(item.get("whyNow"))
        c = calls[t]
        if "previous" not in c and notes[t].get("model") and c["decision"] == "Watch":
            check(c["wait"] == watch_reason(c["price"], c.get("band")))


def validate(doc, stamp):
    doc = closing.prior_document(doc, stamp)
    notes, src = doc["notebook"], doc["outlooks"]
    if "reassessment" in src:
        validate_pass(doc, stamp)
    else:
        check(all("previous" not in c for c in doc["decisions"].values()))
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
        c = c.get("previous", c)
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
