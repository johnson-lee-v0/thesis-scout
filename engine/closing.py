"""Dated closing-price screen and independently reconciled issuer decisions."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from statistics import median, stdev
from urllib.parse import urlsplit

from engine import valuation


def check(ok):
    if not ok:
        raise ValueError("Invalid closing review")


def cash(a, m):
    return float((Decimal(str(a))*Decimal(str(m))).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def stats(pairs):
    vals = [x for _, x in pairs if x > 0]
    return dict(n=len(vals), median=round(median(vals),2) if vals else None,
                sd=round(stdev(vals),2) if len(vals)>1 else None)


def underwrite(t, packet, quote, old, day, book, active):
    n, b, v = packet["named"], packet["blind"], packet["review"]
    check(t in active and n["symbol"] == t and quote["kind"] in ("official","history","issuer"))
    check(quote["date"] == book["session"] and quote["currency"] == "USD" == n["currency"])
    check(quote["exchange"] in ("NYSE","Nasdaq") and quote["price"]>0 and quote["volume"]>0)
    check(n["latestPeriod"] <= n["filed"] <= book["session"] == n["asOf"] < n["horizon"])
    check(n["metric"] in ("P/E","P/FCF","P/NAV") and packet["base"]>0)
    check(all(isinstance(n.get(k),str) and len(n[k].strip())>10 for k in
              ("behavior","corporate","evidence","bridge","calc","multipleWhy","bear","exit","timing")))
    check(b["recognized"] is False and b["isolated"] is True and b["method"] and b["risk"])
    check(len(n["metricPeriod"])>=6 and b["metric"] == n["metric"] and b["period"] == n["metricPeriod"] == v["period"])
    check(b["unit"] == v["unit"] == "USD/share" and n["currency"] == "USD")
    check(len({x["reviewer"] for x in (n,b,v) if x.get("reviewer")}) == 3)
    check(v["listingChecked"] and v["basisChecked"] and v["actionsChecked"])
    check(all(isinstance(v.get(k),str) and len(v[k].strip())>20 for k in
              ("call","why","counter","condition","comparison","originalTest")))
    for collection in (n["sources"],v["sources"]):
        check(collection and all(s["url"].startswith("https://") and s["title"] and
                                 s["date"] <= book["session"] for s in collection))
    check(all(isfinite(x) and x>0 for x in (n["metricValue"],n["multiple"],n["bearMetric"],
              n["bearMultiple"],b["exit"],b["growth"]+100,v["alert"])))
    check(packet["peer"]==stats(packet["comparables"]) and packet["own"]==stats(packet["history"]))
    check(len(packet["history"])<=5 and len(dict(packet["comparables"]))==len(packet["comparables"]))
    check(all(symbol!=t and symbol in book["quotes"] for symbol,_ in packet["comparables"]))
    check(n["target"] == cash(n["metricValue"],n["multiple"]))
    check(n["bearValue"] == cash(n["bearMetric"],n["bearMultiple"]))
    check(b["forecast"] == round(packet["base"]*(1+b["growth"]/100),6))
    check(b["estimate"] == cash(b["forecast"],b["exit"]))
    check(n["target"]>0 and b["estimate"]>0 and n["bearValue"]<n["target"])
    band = sorted([n["target"],b["estimate"]])
    decision = v["decision"]
    check(decision in ("Buy","Watch","Skip"))
    wait = v.get("wait")
    check(wait in ("Both","Price","Proof") if decision=="Watch" else wait is None)
    if decision=="Watch" and quote["price"]>band[0]:
        check(wait in ("Price","Both"))
    result = dict(decision=decision, asOf=day, priceDate=quote["date"], currency="USD", price=quote["price"],
                  band=band, target=n["target"], alert=v["alert"], next=v["condition"], why=v["why"],
                  wait=wait, stress=n["bearValue"], sessionReview=True)
    if old is not None:
        check(old["asOf"]<=day and not old.get("sessionReview"))
        result["previous"] = old
    else:
        result["firstReview"] = True
    return result


def project(doc, book):
    """Recheck a dated mark without silently changing an investment opinion."""
    current = dict(doc["decisions"])
    active=set(doc["outlooks"]["reassessment"]["listing"]["listed"])
    rated = set(current)
    ndx = set(doc["outlooks"]["nasdaq100"]["cases"])
    for t,x in book.get("withheld",{}).items():
        check(t in ndx and t not in rated and t not in book["reviews"])
        check(x["symbol"]==t and x["target"] is None and x["sources"] and x["exit"])
    check(set(book["reviews"]) | set(book.get("withheld",{})) >= ndx)
    check(set(book["reviews"]) <= rated|ndx)
    check(set(book["quotes"]) <= (rated|ndx) & active)
    check(book["session"] == "2026-12-22" and book["reviewed"] >= book["session"])
    for t,q in book["quotes"].items():
        check(q["date"] == book["session"] and q["price"] > 0 and q["currency"]=="USD")
        check(q["volume"]>0 and q["kind"] in ("official","history","issuer","matched"))
        check(q["exchange"] in ("Nasdaq","NYSE","CBOE","TXSE"))
        check(q["sources"] and all(s["url"].startswith("https://") and s["label"] for s in q["sources"]))
        if q["kind"] in ("official","history"):
            path="/market-activity/stocks/"+t.lower()+"/historical"+("-nocp" if q["kind"]=="official" else "")
            check(any(urlsplit(s["url"]).hostname=="www.nasdaq.com" and
                  urlsplit(s["url"]).path==path for s in q["sources"]))
        if q["kind"]=="matched":
            check(q.get("sponsors") and q["price"]==q["dailyClose"] and
                  q["price"]==q["sponsorPrice"] and len(q["sources"])>=2)
        if t in book["reviews"]:
            current[t]=underwrite(t,book["reviews"][t],q,current.get(t),book["reviewed"],book,active)
    check(set(book["reviews"])<=book["quotes"].keys())
    return current


def apply(doc):
    book=valuation.load("closing.json")
    doc["decisions"]=project(doc,book)
    doc["outlooks"]["closing"]=book


def prior_document(doc,stamp):
    book=doc["outlooks"].get("closing")
    if not book:
        check(all(not x.get("sessionReview") for x in doc["decisions"].values()))
        return doc
    check(date.fromisoformat(book["reviewed"])<=stamp.date())
    earlier = {t:r.get("previous",r) if r.get("sessionReview") else r
               for t,r in doc["decisions"].items() if not r.get("firstReview")}
    prior=dict(doc,decisions=earlier)
    check(project(prior,book)==doc["decisions"])
    for t in book["reviews"].keys() & doc["notebook"].keys():
        check(book["reviews"][t]["base"] == doc["notebook"][t]["base"])
    return prior
