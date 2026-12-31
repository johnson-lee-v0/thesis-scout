"""Assemble a self-contained, read-only daily research edition."""
import argparse
import hashlib
from functools import lru_cache
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

import guard
from engine import evidence
from engine import indexscan
from engine import monitor
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = "https://johnson-lee-v0.github.io/thesis-scout/data.json"
ACTIONS = "https://github.com/johnson-lee-v0/thesis-scout/actions/runs/"
REVIEW = set("decision headline target reviewer origin evidence".split())
CONTEXT = {"trigger", "risk", "valuation"}
FIELDS = REVIEW | set(("ticker company theme price currency priceDate reviewDate blind thesis "
                       "review risk trigger valuation blindNote history").split())


def check(ok):
    if not ok:
        raise ValueError("invalid public record")


def iso(value):
    result = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    check(result.strftime("%Y-%m-%dT%H:%M:%SZ") == value)
    return result


def day(value):
    result = date.fromisoformat(value)
    check(result.isoformat() == value)
    return result


def number(n):
    return type(n) in (float, int) and math.isfinite(n) and n > 0


def text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 6000


def validate_review(row):
    check(row["decision"] in ("Buy", "Watch", "Skip"))
    check(row["target"] is None or number(row["target"]))
    check(text(row["reviewer"]) and text(row["headline"]))
    check(isinstance(row["evidence"], list) and row["evidence"])
    for link in [row["origin"], *row["evidence"]]:
        check(set(link) == {"label", "url"} and text(link["label"]))
        check(re.fullmatch(r"https[:]//[a-z0-9.-]+/[^<>\s?#]+(?:#page=[0-9]+)?", link["url"]))


def validate_companies(rows, asof):
    check(isinstance(rows, list) and rows and len({r["ticker"] for r in rows}) == len(rows))
    for row in rows:
        check(set(row) == FIELDS and re.fullmatch(r"[A-Z0-9.-]{1,14}", row["ticker"]))
        check(number(row["price"]) and row["currency"] in ("USD", "CAD", "TWD"))
        check(row["blind"] is None or number(row["blind"]))
        check(day(row["priceDate"]) <= day(row["reviewDate"]) <= asof.date())
        for key in ("company", "theme", "thesis", "review", "risk", "trigger", "valuation", "blindNote"):
            check(text(row[key]))
        validate_review(row)
        check(isinstance(row["history"], list))
        for old in row["history"]:
            check(set(old) in (REVIEW | {"date"}, REVIEW | CONTEXT | {"date"}) and day(old["date"]) <= day(row["reviewDate"]))
            check(all(text(old[k]) for k in CONTEXT if k in old))
            validate_review(old)


def check_run(url):
    check(url is None or re.fullmatch(re.escape(ACTIONS) + r"[1-9][0-9]{0,19}", url))


@lru_cache(maxsize=16)
def _review_reference(name, body):
    # Cache validation of immutable bytes only. Never share mutable parsed rows.
    guard.inspect(name, body)


def _read_reference(path):
    body = (ROOT / path).read_bytes()
    _review_reference(path, body)
    return json.loads(body, object_pairs_hook=guard._pairs)


def reference_data(members=None):
    """Only issuer identities and reporting-period coordinates enter the new book."""
    universe = _read_reference("research/register.json")
    check(isinstance(universe, dict))
    if members is not None:
        # The original register is an archive for reconstructing signed issuer identities.
        check(set(members) <= universe.keys())
        universe = {t:universe[t] for t in sorted(members)}
    for identity in universe.values():
        check(set(identity) == {"name", "theme", "aliases", "groups"})
        check(text(identity["name"]) and text(identity["theme"]))
        for key in ("aliases", "groups"):
            values = identity[key]
            check(type(values) is list and all(text(v) for v in values) and len(values) == len(set(values)))
    tw = _read_reference("research/universe/taiwan50.json")
    local = [dict(code=r["code"], ticker=r["ticker"]) for r in tw["rows"]]
    check(len(local) == len({r["ticker"] for r in local}) == len({r["code"] for r in local}) == 50)
    if members is not None:
        local = [r for r in local if r["ticker"] in universe]
    check(all(r["ticker"] in universe and re.fullmatch(r"[0-9]{4}", r["code"]) for r in local))
    book = {}
    for path in sorted(name for name in guard.SOURCE if name.startswith("research/coverage/")):
        rows = _read_reference(path)
        for t in universe.keys() & rows.keys():
            source = rows[t]
            if not source.get("cik"):
                continue
            check(t not in book and 0 < int(source["cik"]) < 10**10)
            meta = book[t] = dict(cik=int(source["cik"]))
            if source.get("annual"):
                meta["annual"] = [[day(source["annual"][-1][0]).isoformat()]]
            if source.get("latest"):
                meta["latest"] = [day(source["latest"][0]).isoformat()]
    # The document collector also covers Taiwan issuers outside the index.
    names = {t:dict(name=r["name"]) for t,r in universe.items()
             if re.fullmatch(r"[0-9]{4}[.]TWO?", t) and t not in {x["ticker"] for x in local}}
    return dict(universe=universe, notebook=book, fund=dict(cases={}),
                outlooks=dict(taiwan50=dict(rows=local), names=names))


def reset_seed(stamp):
    """An empty starting point. It earns no run, coverage, research or price credit."""
    stamp = monitor._stamp(monitor._time(stamp)) if isinstance(stamp, datetime) else stamp
    now = iso(stamp)
    return dict(generation=evidence.GENERATION, resetAt=stamp, asOf=stamp, runUrl=None,
                runs=[], sources=[], events=[], reviewLoop=evidence.empty_log(), baselines={},
                indexScan=indexscan.build(now), **reference_data())


def collect_generation(prior, now, run_url=None, *, online=False, observe=None):
    """Collect against exactly one approved parent, never a historical call sheet."""
    check(prior.get("generation") == evidence.GENERATION and "reviewLoop" in prior)
    now = monitor._time(now)
    validate(prior, now)
    stamp = monitor._stamp(now)
    check(stamp > prior["asOf"])
    check_run(run_url)
    # Only offline historical review fixtures use the superseded collection shape.
    scoped = prior["reviewLoop"].get("scope") in ("issuer","incremental")
    check(not online or scoped or prior["asOf"] == prior["resetAt"])
    discovery = online or scoped
    active = set(prior["reviewLoop"]["screened"]) if discovery else monitor.FOCUS
    refs = reference_data(active if discovery else None)
    rows = [dict(ticker=t) for t in sorted(active)]
    options = {"observe": observe} if observe is not None else {}
    result = (monitor.collect(rows, prior, now, discovery=True, **options) if discovery
              else monitor.collect(rows, prior, now))
    events, sources = result["events"], result["sources"]
    if online and scoped and monitor.directory(prior["resetAt"]):
        news = next(row for row in sources if row["id"]=="news")
        check(news.get("scope")=="companies" and set(news["checkedTickers"]+news["missedTickers"]) ==
              active | monitor.directory(prior["resetAt"]).keys())
    old = {e["id"] for e in prior["events"]}
    run = dict(asOf=stamp, runUrl=run_url, newCount=sum(e["id"] not in old for e in events),
               ok=sum(s["status"] == "ok" for s in sources), total=len(sources))
    doc = dict(generation=evidence.GENERATION, resetAt=prior["resetAt"], asOf=stamp,
               runUrl=run_url, runs=collection_chain(run, prior), events=events, sources=sources,
               indexScan=(indexscan.tracked(now, prior, refs["notebook"], online) if discovery
                          else indexscan.build(now, prior, online=online, active=active)),
               baselines=evidence.next_baselines(prior), **refs)
    validate(doc, now)
    evidence.require_parent(doc, prior)
    return doc


def validate_generation(doc, now):
    stamp = iso(doc["asOf"])
    check(doc["generation"] == evidence.GENERATION and iso(doc["resetAt"]) <= stamp <= now)
    check_run(doc["runUrl"])
    if doc["asOf"] == doc["resetAt"]:
        check(evidence.encode(doc) == evidence.encode(reset_seed(doc["asOf"])))
        return
    if doc.get("reviewLoop",{}).get("scope") == "issuer":
        return evidence.validate_issuers(doc)
    discovery = doc["indexScan"].get("mode") == "discovery"
    fixed = reference_data(doc["universe"] if discovery else None)
    check(all(doc[k] == v for k, v in fixed.items()))
    keys = set(fixed) | {"generation", "resetAt", "asOf", "runUrl", "runs", "events",
                         "sources", "indexScan", "baselines"}
    if discovery:
        indexscan.validate_tracked(doc["indexScan"], stamp, fixed["notebook"])
    else:
        indexscan.validate(doc["indexScan"], stamp)
    evidence.validate_baselines(doc)
    if "reviewLoop" in doc:
        from engine import documents
        check(set(doc)-{"stockCalls","valuationGaps"} == keys | {"reviewLoop", "retrieval"})
        evidence.validate(doc)
        check(iso(doc["reviewLoop"]["reviewed"]) <= now)
        documents.validate_retrieval(doc, now)
    else:
        # Only the collector uses the temporary run + parent anchor.
        check(set(doc) == keys and len(doc["runs"]) == 2)
        check(doc["resetAt"] <= doc["runs"][1]["asOf"] < doc["asOf"])
    validate_collection(doc, stamp, set(fixed["universe"]))


def validate(document, now):
    if "generation" in document:
        return validate_generation(document, now)
    # Historical formats are never inputs to collect_generation or evidence.replay.
    from engine import market, outlook, taiwan, valuation
    base = {"asOf", "runUrl", "companies", "events", "sources", "runs"}
    # Prior editions may predate the valuation layer. Only history, validated
    # quote records and filtered events are retained. All views are rebuilt.
    version1 = base | {"market", "valuations", "themes"}
    version2 = version1 | {"prospects"}
    version3 = version2 | {"navigation", "cases"}
    version4 = version3 | {"theses", "studies", "materiality"}
    version5 = version4 | {"forecasts"}
    version6 = version5 | {"briefs"}
    version7 = version6 | {"earlier", "research", "variants"}
    version8 = version7 | {"decisions", "impacts", "indexScan"}
    version9 = version8 | {"notebook", "outlooks"}
    if "reviewLoop" in document:
        from engine import evidence
        evidence.validate(document)
    if "fund" in document:
        from engine import fund
        fund.validate(document)
    rich = set(document) in (version9 | {"fund"}, version9 | {"fund","reviewLoop"}, version9 | {"reviewLoop"}, version1, version2, version2 | {"navigation", "citations"}, version3, version4, version5, version6, version7, version8, version9)
    if "retrieval" in document:
        from engine import documents
        check(set(document) == version9 | {"fund","reviewLoop","retrieval"})
        documents.validate_retrieval(document,now)
        rich = True
    check(rich or set(document) == base)
    stamp = iso(document["asOf"])
    check(stamp <= now)
    check_run(document["runUrl"])
    validate_companies(document["companies"], stamp)
    symbols = {c["ticker"] for c in document["companies"]}
    if rich:
        market.validate(document["market"], document["companies"], stamp, legacy="earlier" not in document)
        check(set(document["valuations"]) == symbols)
        check({k for g in document["themes"] for k in g["tickers"]} == symbols)
    if "prospects" in document:
        lead_ids = {v["ticker"] for v in document["prospects"]}
        check(not (lead_ids & symbols) and len(lead_ids) == len(document["prospects"]))
        check(all(day(v["asOf"]) <= stamp.date() for v in document["prospects"]))
        symbols |= lead_ids
        if "navigation" in document:
            valuation.validate_directory(document)
        if "cases" in document:
            watch = {k: v["watch"] for k, v in document["valuations"].items() if v.get("watch")}
            valuation.validate_checks(document["companies"], watch, document["cases"], stamp.date())
            check(all(iso(c["lead"]["firstSeen"]) <= stamp for c in document["cases"]))
            check(all(c["ticker"] not in lead_ids for c in document["cases"] if c["decision"] == "Retired"))
    if "briefs" in document:
        models = {k: item["model"] for k, item in document["valuations"].items()}
        outlook.validate_briefs(document["briefs"], document["companies"], models)
    if "earlier" in document:
        outlook.validate_research(document["research"], document["prospects"], stamp.date())
        outlook.validate_changes(document["earlier"], document["variants"], document["companies"], models, document["briefs"])
    if "forecasts" in document:
        outlook.validate_forecasts(document["forecasts"], symbols, stamp.date())
    if "theses" in document:
        outlook.validate(document["companies"],document["prospects"],document["cases"],
                         document["theses"],document["studies"],stamp.date())
        targets = {c["lead"]["id"]:c["target"] for c in document["cases"]}
        check(document["materiality"] == {key:outlook.london(s["scale"],targets[key])
                                          for key,s in document["studies"].items() if "scale" in s})
        for v in document["valuations"].values():
            check(v["willingness"] == outlook.willingness(v["model"],v["price"],v["bridge"],v["inputs"],v["dispersion"]))
    if "decisions" in document:
        validate_decisions(document, stamp)
        indexscan.validate(document["indexScan"], stamp)
        if "notebook" in document:
            symbols |= set(document["notebook"])
            symbols |= set(document["outlooks"].get("nasdaq100",{}).get("cases",{}))
            if "taiwan50" in document["outlooks"]:
                tw = document["outlooks"]["taiwan50"]
                existing = symbols | set(document["outlooks"]["names"])
                symbols |= taiwan.validate(tw, existing, stamp)
                # Preserve the exact coverage of the last historical receipt.
                check(symbols == monitor.NEWS_TERMS.keys() - monitor.INDUSTRY_TERMS.keys())
                if "fund" in document and fund.fresh(document):
                    symbols = set(monitor.FOCUS)
                    if "reviewLoop" in document:
                        check(symbols == set(evidence.roster(document)))
    validate_collection(document, stamp, symbols)


# Exact approved editions from before the publisher change can be replayed.
# A new collection cannot claim the old feed roster or carry one of its links.
_SIX_FEED_HISTORY = frozenset({
    "667ef912824a1625428e237c", "9cb3a1fdc82613f91a29c838", "060a864a288d52207118d7b9",
    "bed8253830aeb4b2e3014c5e", "388a51fc1879d008cc04173a", "7f30da151dedf0addcd38ce2",
    "746bc317d2e033d00187edfa",
    # Same December 30 evidence, with the nine source dispositions reconciled.
    "096b37ac08bc2acb6bb66f73",
})


def validate_collection(document, stamp, symbols):
    historical=False
    for key in ("events", "sources", "runs"):
        check(isinstance(document[key], list))
    sources = document["sources"]
    known = {s["id"] for s in sources}
    check(known and len(known) == len(sources))
    if "generation" in document or document.get("reviewLoop", {}).get("materials", {}).get("version") == 3:
        excluded = {k for k,t in monitor.ISSUERS.items() if t not in symbols}
        check(known == set(monitor.SOURCES) - excluded)
        for s in sources:
            expected=monitor.RSS_SOURCE if s["id"]=="news" and "publisherFeeds" in s else monitor.SOURCES[s["id"]]
            check(all(s[k] == v for k,v in expected.items()))
            check(s["status"] != "ok" or s["lastSuccess"] == document["asOf"])
    news_symbols = symbols
    for s in sources:
        fields = set("id name kind url status count lastSuccess".split())
        if "checkedTickers" in s:
            check(s["id"] == "news")
            fields |= {"checkedTickers", "missedTickers"}
            if "scope" in s:
                check(s["scope"]=="companies" and "publisherFeeds" in s and
                      document.get("indexScan",{}).get("mode")=="discovery")
                fields.add("scope")
                news_symbols=set(s["checkedTickers"] + s["missedTickers"])
                # Existing dated editions may predate a new company approval.
                approved=symbols | monitor.directory(document.get("resetAt")).keys()
                check(symbols<=news_symbols<=approved and ("reviewLoop" in document or news_symbols==approved))
            check(sorted(s["checkedTickers"] + s["missedTickers"]) == sorted(news_symbols))
            if "searchStop" in s:
                check(s["missedTickers"] and s["status"] in ("partial","failed") and
                      s["searchStop"] in ("rate-limit","access","deadline"))
                fields.add("searchStop")
            if "publisherFeeds" in s:
                feeds=s["publisherFeeds"]
                check(isinstance(feeds,dict))
                if "TechCrunch" in feeds:
                    historical=evidence.digest(document) in _SIX_FEED_HISTORY
                check(set(feeds)==set(monitor.PUBLISHER_FEEDS) | ({"TechCrunch"} if historical else set()))
                check(all(v in ("checked","no-current-items","unavailable","paused","rate-limit","access") for v in feeds.values()))
                check("searchStop" not in s)
                authorized = monitor.REVIEWED_SEARCHES.keys()
                if "scope" in s:
                    authorized = authorized | monitor.directory(document.get("resetAt")).keys()
                expected=sorted(set(news_symbols)&authorized) if "checked" in feeds.values() else []
                check(s["checkedTickers"]==expected)
                check(s["status"]==("failed" if not expected else "partial" if s["missedTickers"] or
                      set(feeds.values())!={"checked"} else "ok"))
                fields.add("publisherFeeds")
        check(set(s) == fields)
        check(s["status"] in ("ok", "partial", "failed"))
        check(type(s["count"]) is int and s["count"] >= 0)
        check(s["lastSuccess"] is None or iso(s["lastSuccess"]) <= stamp)
        check(text(s["name"]) and text(s["kind"]) and s["url"].startswith("https://"))
    ids = set()
    for e in document["events"]:
        fields = set("id source title url published tickers firstSeen".split())
        if "pulseReview" in e:
            fields.add("pulseReview")
            reading = e["pulseReview"]
            check(e["source"] == "pulse" and set(reading) == {"implication", "at"})
            check(text(reading["implication"]) and len(reading["implication"]) <= 360)
            check(iso(reading["at"]) <= stamp)
        check(set(e) == fields)
        check(e["id"] not in ids and re.fullmatch("[0-9a-f]{24}", e["id"]))
        ids.add(e["id"])
        check(text(e["title"]) and iso(e["published"]) <= iso(e["firstSeen"]) <= stamp)
        check(isinstance(e["tickers"], list) and set(e["tickers"]) <= (
            news_symbols if e["source"]=="news" else symbols))
        if historical and e["source"]=="news" and e["url"].startswith("https://techcrunch.com/"):
            # The entire immutable document, including this record, matched above.
            check(e["firstSeen"]>document["resetAt"])
            continue
        check(e["source"] in known and monitor.valid_event_url(e["source"], e["url"]))
        if document.get("indexScan",{}).get("mode") == "discovery" and e["source"] == "news":
            info = monitor.classify_event(e)
            check(info and (e["tickers"] or info["kind"] == "industry"))
            check(e["id"] == hashlib.sha256(("news|" + e["url"]).encode()).hexdigest()[:24])
        if "generation" in document:
            check(e["firstSeen"] > document["resetAt"])
    if "reviewLoop" in document:
        # Reviewed editions carry the proof-checked ledger validated above.
        for run in document["runs"]:
            check_run(run["runUrl"])
            check(iso(run["asOf"]) <= stamp)
        return
    check(1 <= len(document["runs"]) <= 30)
    for run in document["runs"]:
        check(set(run) == set("asOf runUrl newCount ok total".split()))
        check(iso(run["asOf"]) <= stamp)
        check_run(run["runUrl"])
        check(all(type(run[k]) is int and run[k] >= 0 for k in ("ok", "total", "newCount")))
        check(run["ok"] <= run["total"])
    check(document["runs"][0]["asOf"] == document["asOf"])


def load_json(name, body):
    guard.inspect(name, body)
    return json.loads(body)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def hosted_previous():
    request = Request(PREVIOUS, headers={"Cache-Control": "no-cache"})
    for attempt in range(2):
        try:
            with build_opener(NoRedirect).open(request, timeout=25) as response:
                check(response.status == 200 and response.geturl() == PREVIOUS)
                return load_json("data.json", response.read(guard.LIMIT + 1))
        except HTTPError as exc:
            exc.close()
            if attempt or exc.code not in (502, 503, 504):
                raise
        except (URLError, TimeoutError):
            if attempt:
                raise


def archive(companies, prior):
    old = {c["ticker"]: c for c in prior.get("companies", [])}
    for c in companies:
        before = old.get(c["ticker"])
        if not before:
            continue
        check(before["reviewDate"] <= c["reviewDate"] and c["currency"] == before["currency"])
        revision = {k: before[k] for k in sorted(REVIEW | CONTEXT)}
        revision["date"] = before["reviewDate"]
        # A repeated input can include an older revision from the same day.
        # Preserve the last published order for ties. Prepend a new revision once.
        entries = before["history"] + c["history"]
        if c["reviewDate"] != before["reviewDate"] or any(before[k] != c[k] for k in REVIEW | CONTEXT):
            entries = [revision] + entries
        c["history"] = []
        for row in sorted(entries, key=lambda r: r["date"], reverse=True):
            if row not in c["history"]:
                c["history"].append(row)


def decisions(document):
    from engine import valuation
    # Preserve previous editions and ETF origins. Use this map for current calls.
    calls = {}
    for c in document["companies"]:
        v = document["valuations"][c["ticker"]]
        calls[c["ticker"]] = dict(decision=c["decision"], asOf=c["reviewDate"], target=c["target"],
                                  currency=c["currency"], price=v["price"]["price"], priceDate=v["price"]["date"],
                                  alert=v["audit"]["alert"], next=c["trigger"], wait=(v.get("watch") or {}).get("reason"))
        if calls[c["ticker"]]["wait"] == "Proof" and (v["screen"]["upside"] or 0) < 0:
            calls[c["ticker"]]["wait"] = "Both"
    calls.update(valuation.load("models.json"))
    return calls


def validate_decisions(doc, stamp):
    calls = doc["decisions"]
    legacy = {c["ticker"]: c for c in doc["companies"]}
    leads = {c["ticker"] for c in doc["prospects"]}
    extra = {q["tickers"][0] for q in doc["indexScan"]["rows"]} - leads - set(legacy) if "notebook" in doc else set()
    first = {t for t,r in calls.items() if r.get("firstReview")}
    check(not first or "notebook" in doc)
    check(set(calls) == leads | set(legacy) | extra | first)
    if "notebook" in doc:
        from engine import desk
        desk.validate(doc, stamp)
    for ticker, r in calls.items():
        check(r["decision"] in ("Buy", "Watch", "Skip") and day(r["asOf"]) <= stamp.date())
        check((r["decision"] == "Watch") == (r["wait"] in ("Price", "Both", "Proof")))
        if r["decision"] == "Watch" and r["target"] and r["price"] > r["target"]:
            check(r["wait"] in ("Price", "Both"))
        if ticker in extra or ticker in first:
            continue
        r = r.get("previous",r)
        if "named" not in r:
            c = legacy.get(ticker)
            check(c and (r["decision"], r["asOf"], r["target"]) == (c["decision"], c["reviewDate"], c["target"]))
            continue
        n, b = r["named"], r["blind"]
        check(n["metric"] in ("P/FCF", "EV/EBITDA", "P/E", "P/S") and n["sources"])
        check(all(text(n[k]) for k in ("period", "forecast", "multiple", "financials", "risk", "listing")))
        check(n["metric"] == "EV/EBITDA" or n["claims"] == 0)
        check(all(number(n[k]) and n[k] > 0 for k in ("basis", "base", "exit", "bearBasis", "bearExit")))
        check(b["recognized"] is False and text(b["reason"]) and text(b["method"]))
        check(r["price"] > 0 and day(r["priceDate"]) <= day(r["asOf"]) and r["priceSources"])
        check(r["currency"] == ("CAD" if ticker.endswith(".TO") else "USD"))
        check(text(r["why"]) and text(r["next"]))
        check(r["reference"] == round(n["basis"] * n["exit"] - n["claims"], 2))
        check(b["estimate"] == round(n["base"] * (1 + b["growth"] / 100) * b["exit"] - n["claims"], 2))
        check(r["stress"] == round(n["bearBasis"] * n["bearExit"] - n["claims"], 2))
        check(r["target"] == (None if ticker == "ZS" else r["reference"]))
        check(ticker != "ZS" or (r["decision"] == "Watch" and r["alert"] is None))
    seen = set()
    for event in doc["impacts"]:
        check(set(event["tickers"]) <= set(calls) and event["sources"] and text(event["impact"]))
        check(day(event["publication"]) <= day(event["reviewed"]) <= stamp.date())
        for report in event["reports"]:
            check(report["id"] not in seen and iso(report["published"]) <= iso(report["firstSeen"]))
            seen.add(report["id"])


def enrich(doc, prior, now, online=False):
    from engine import desk, taiwan, valuation
    doc.update(decisions=decisions(doc), impacts=valuation.load("impacts.json"),
               indexScan=indexscan.build(now, prior, online=online, active=monitor.FOCUS))
    desk.extend(doc)
    taiwan.add(doc, now, online)
    from engine import fund
    if doc["asOf"] >= fund.register()["collection"]:
        doc["fund"]=fund.build(doc)


def collection_chain(run, prior):
    """Working data only. Preserve continuity even after an incomplete attempt."""
    if "reviewLoop" in prior:
        sources = prior["sources"]
        anchor = dict(asOf=prior["asOf"], runUrl=prior["runUrl"],
                      newCount=len(prior["reviewLoop"].get("scan",prior["reviewLoop"])["new"]), total=len(sources),
                      ok=sum(s["status"] == "ok" for s in sources))
        return [run, anchor]
    return [run] + [r for r in prior.get("runs", []) if r["asOf"] != run["asOf"]][:29]


def edition(companies, prior, now, run_url=None, *, research=False, online=False):
    validate_companies(companies, now)
    check_run(run_url)
    if prior:
        validate(prior, now)
        archive(companies, prior)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if research:
        with ThreadPoolExecutor(max_workers=1) as pool:
            from engine import fund, market, outlook, valuation
            focused=stamp>fund.register()["collection"]
            active=monitor.FOCUS if focused else monitor.NEWS_TERMS.keys()-monitor.INDUSTRY_TERMS.keys()
            job = pool.submit(market.collect, companies, prior, now, active=active)
            result = monitor.collect([dict(ticker=t) for t in sorted(active)], prior, now)
            extra = valuation.build(companies, job.result(), now)
    else:
        result = monitor.collect(companies, prior, now)
        extra = {}
    events, sources = result["events"], result["sources"]
    excluded={k for k,t in monitor.ISSUERS.items() if t not in monitor.FOCUS} if research and focused else set()
    check({s["id"] for s in sources} == set(monitor.SOURCES)-excluded)
    for s in sources:
        check(all(s[k] == v for k, v in monitor.SOURCES[s["id"]].items()))
    if not prior:
        check(events and any(s["status"] != "failed" for s in sources))
    old_ids = {e["id"] for e in prior.get("events", [])}
    run = dict(asOf=stamp, runUrl=run_url, newCount=sum(e["id"] not in old_ids for e in events),
               ok=sum(s["status"] == "ok" for s in sources), total=len(sources))
    runs = collection_chain(run, prior)
    doc = dict(asOf=stamp, runUrl=run_url, companies=companies, events=events, sources=sources, runs=runs, **extra)
    if research:
        enrich(doc, prior, now, online)
    validate(doc, now)
    if research:
        outlook.require_revision(prior, doc)
    return doc


def display_index(doc):
    """Give the browser only approved publisher categories bound to this edition."""
    log = doc.get("reviewLoop", {})
    active = set(log.get("screened", doc.get("universe", {})))
    for source in doc.get("sources",[]):
        if source["id"]=="news" and source.get("scope")=="companies":
            active.update(set(source["checkedTickers"]+source["missedTickers"]) &
                          monitor.directory(doc.get("resetAt")).keys())
    labels,subjects = {},{}
    for event in doc.get("events", []):
        # An old Google result lacks validated publisher provenance. The original
        # signed edition remains available for evidence replay without promotion.
        if event["source"] == "news" and doc.get("indexScan", {}).get("mode") != "discovery":
            continue
        info = monitor.classify_event(event)
        if not info or event["tickers"] and not active.intersection(event["tickers"]):
            continue
        kind, publisher = info["kind"], info["publisher"]
        check(kind in ("industry","wire","press","trade","business","issuer","research","macro"))
        check(re.fullmatch(r"[a-f0-9]{24}",event["id"]) and text(publisher) and len(publisher)<=120)
        if kind in ("wire","press","trade","business","issuer") and not event["tickers"]:
            continue
        labels[event["id"]] = [kind,publisher]
        if event["source"]=="news" and event["tickers"] and monitor.urlsplit(event["url"]).netloc in monitor.DIRECT:
            # Derive the topic from a verified link, including on existing editions.
            # A more specific title-derived category from intake takes precedence.
            category=info["headline"].rsplit(" · ",1)[-1]
            subject=monitor.report_topic(event["url"])
            if category in {"Company coverage","Security incident","Acquisition"} and subject!="Company coverage":
                category=subject
            if category in monitor.TOPICS:
                subjects[event["id"]]=category
    index=dict(asOf=doc.get("asOf"), labels=labels)
    if subjects:
        index["subjects"]=subjects
    for source in doc.get("sources",[]):
        if source["id"]=="news" and "publisherFeeds" in source:
            index["publisherFeeds"]={k:v for k,v in source["publisherFeeds"].items()
                                     if k in monitor.PUBLISHER_FEEDS}
    # Link the two outstanding checks from the original reading group to public
    # evidence. Never call them fresh matches or apply them to a new cycle.
    scan=log.get("scan",{})
    if scan.get("basis")=="9ee5d8d3b9ab06afe1a77fa2":
        context={
            "FTNT":dict(topic="Next DLP acquisition",detail="A December 2026 report revisited an older deal. Fortinet’s filing dates the purchase to August 5, 2024.",
                        publisher="SEC · Fortinet 10-Q",date="2024-08-08",
                        url="https://www.sec.gov/Archives/edgar/data/1262039/000126203924000037/ftnt-20240630.htm"),
            "PANW":dict(topic="Proposed acquisition of Terra Security",detail="Palo Alto Networks announced its intention to buy Terra Security. The announcement alone does not establish that the deal closed.",
                        publisher="Palo Alto Networks",date="2026-12-23",
                        url="https://www2.paloaltonetworks.com/company/press/2026/palo-alto-networks-to-acquire-terra-security--bringing-agentic-offensive-security-to-defenders"),
        }
        if scan.get("version")==3:
            index["priorChecks"]={r["ticker"]:dict(context[r["ticker"]],event=r["event"]) for r in scan["checks"]
                if r["ticker"] in context and r["kind"]=="news" and
                (r["event"],r["revision"],r["seen"])==evidence.SOURCE_ARCHIVE[r["ticker"]]}
        else:
            index["priorChecks"]={t:context[t] for t in context if t in scan.get("pending",[])}

    # This read-only diagnostic postdates the frozen edition. Binding to the
    # exact published bytes prevents any later search inheriting the recovery.
    if (doc.get("asOf")=="2026-12-27T22:01:38Z" and
            evidence.digest(doc)=="bf85a1d601a4df320394c7fb"):
        index["newsRetry"]=dict(checked="2026-12-28T01:22:21Z",stop="rate-limit",
                                completed=["CRWD","PANW","RBRK","SAIL","ZS"],
                                readerTest="2026-12-28T01:26:45Z",
                                current=["CNBC Business","CNBC Tech","Bloomberg Markets","SecurityWeek","TechCrunch"],
                                older=["CNBC Earnings"])
    return index



# A compact record of the morning comparison. The coordinator may select only
# a reviewed public event and predefined economic tests. Never ship reasoning,
# monitoring packets, raw headlines, private tickers, quotes or new decisions.
OUTLOOK_FACTORS = ("use", "collections", "pricing", "retention", "orders", "costs", "access")
OUTLOOK_SIGNALS = ("supports", "pressure", "question")
_OUTLOOK_START = "2026-12-30T22:15:57Z"


def outlook_inputs(doc, studies):
    """Take only the current approved decisions, evidence and direct publisher records."""
    cases = studies.get("briefs", {})
    forecasts = evidence.visible_forecasts(doc, studies)
    briefs = evidence.visible_briefs(doc, studies, forecasts)
    tests = evidence.visible_decision_tests(doc, studies, forecasts, briefs)
    ratings = evidence.visible_rating_reviews(studies, forecasts, briefs, tests)
    calls = {}
    for t in sorted(cases):
        fallback = forecasts.get(t, {}).get("rating")
        calls[t] = ratings.get(t, {}).get("rating", fallback)
    mix = [list(calls.values()).count(x) for x in ("Buy", "Watch", "Skip", None)]
    check(sum(mix) == len(cases))
    observations = {t:row.get("observed") for t,row in ratings.items()}
    index = display_index(doc)
    versions = {}
    for event in doc.get("events", []):
        k = event["id"]
        if event["source"] != "news" or k not in index["labels"]:
            continue
        industry = index["labels"][k][0] == "industry"
        if not industry and (k not in index.get("subjects", {}) or not set(event["tickers"]) & set(cases)):
            continue
        # Bind a selection to this publication and version, not just its URL.
        versions[k] = evidence.digest([event["published"], event["title"], sorted(event["tickers"])])
    feeds = index.get("publisherFeeds", {})
    return dict(mix=mix, calls=evidence.digest(calls), evidence=evidence.digest(observations),
                versions=versions, feeds=sum(v=="checked" for v in feeds.values()),
                total=len(monitor.PUBLISHER_FEEDS), filings=doc.get("indexScan",{}).get("filingStatus")=="ok")


def outlook_review(doc, studies, last=None, *, opening=False):
    """Compare against the prior morning so a new evening report is counted exactly once."""
    now = doc["asOf"]
    local = iso(now).astimezone(ZoneInfo("America/Toronto"))
    check((opening and now == _OUTLOOK_START and not last) or
          (not opening and 4 <= local.hour < 17 and local.year <= 2027))
    if last:
        check(last["through"] < now and iso(last["through"]).astimezone(local.tzinfo).date() < local.date())
    current = outlook_inputs(doc, studies)
    scan = doc.get("reviewLoop", {}).get("scan", {})
    since = last["through"] if last else scan.get("previous")
    if not since and len(doc.get("runs", []))>1:
        since = doc["runs"][1]["asOf"]
    check(since and iso(since) < iso(now))
    old = last["versions"] if last else {}
    added = []
    for e in doc["events"]:
        k = e["id"]
        if k not in current["versions"]:
            continue
        if k in old:
            changed = old[k] != current["versions"][k]
        else:
            changed = e["firstSeen"] > since or k in scan.get("new", [])
        if changed:
            added.append(k)
    return dict(through=now, since=since, **current, added=sorted(added),
                before=last["mix"] if last else [],
                decisionsChanged=bool(last and current["calls"]!=last["calls"]),
                evidenceChanged=bool(last and current["evidence"]!=last["evidence"]),
                reviewed=False, selections=[])


def validate_outlook(doc, row):
    """Strict non-prose interface, including when a later edition carries the morning unchanged."""
    check(type(row) is dict and set(row)==set(
        "through since mix calls evidence versions feeds total filings added before decisionsChanged evidenceChanged reviewed selections".split()))
    end = iso(row["through"])
    local = end.astimezone(ZoneInfo("America/Toronto"))
    check(iso(doc["resetAt"]) <= iso(row["since"]) < end <= iso(doc["asOf"]))
    check((4 <= local.hour < 17 and local.year <= 2027) or row["through"] == _OUTLOOK_START)
    check(type(row["feeds"]) is int and type(row["total"]) is int and
          0 <= row["feeds"] <= row["total"] <= 20 and row["total"] > 0)
    check(all(type(row[k]) is bool for k in ("filings","decisionsChanged","evidenceChanged","reviewed")))
    for k in ("mix", "before"):
        values = row[k]
        check(type(values) is list and (len(values)==4 or (k=="before" and not values))
              and all(type(n) is int and 0 <= n <= 10000 for n in values))
    check(sum(row["mix"]) > 0)
    def key(value):
        return type(value) is str and bool(re.fullmatch("[a-f0-9]{24}", value))
    versions, added = row["versions"], row["added"]
    check(key(row["calls"]) and key(row["evidence"]))
    check(type(versions) is dict and len(versions)<=3000 and all(key(k) and key(v) for k,v in versions.items()))
    check(type(added) is list and all(key(k) and k in versions for k in added) and added==sorted(set(added)))
    check(type(row["selections"]) is list and len(row["selections"])<=3)
    check(row["reviewed"] or not row["selections"])
    seen = set()
    for pick in row["selections"]:
        check(type(pick) is dict and set(pick)=={"id","factor","signal"})
        k = pick["id"]
        check(key(k) and k in added and k not in seen and
              pick["factor"] in OUTLOOK_FACTORS and pick["signal"] in OUTLOOK_SIGNALS)
        seen.add(k)


def edition_outlook(doc, studies, previous=None):
    # The first evening release is an opening assessment, never a backdated scheduled review.
    if previous is None and doc.get("asOf")==_OUTLOOK_START and studies.get("ratingReviews"):
        return outlook_review(doc, studies, opening=True)
    return previous


def outlook_view(doc, studies, row):
    """Hide references to revised or withdrawn stories, even during the same day."""
    check(isinstance(studies, dict) and bool(studies.get("ratingReviews")))
    validate_outlook(doc, row)
    live = outlook_inputs(doc, studies)
    if row["through"] == doc["asOf"]:
        check(all(row[k]==v for k,v in live.items() if k in ("feeds","total","filings","versions")))
    fresh = [k for k in row["added"] if live["versions"].get(k)==row["versions"][k]]
    return dict(through=row["through"], since=row["since"], opening=row["through"]==_OUTLOOK_START,
                reviewed=row["reviewed"], mix=row["mix"], before=row["before"], feeds=row["feeds"], total=row["total"],
                filings=row["filings"], reports=fresh, count=len(row["added"]),
                evidenceChanged=row["evidenceChanged"], decisionsChanged=row["decisionsChanged"],
                newer=any(row[k]!=live[k] for k in ("calls","evidence")),
                selections=[r for r in row["selections"] if r["id"] in fresh])


def public_panels(doc, snapshot):
    """Validate optional display data without modifying the scheduled review receipt."""
    fields = {}
    if "financialMetrics" in snapshot:
        evidence.validate_financial_metrics(doc, snapshot["financialMetrics"])
        fields["financialMetrics"] = snapshot["financialMetrics"]
    if "disclosureCoverage" in snapshot:
        evidence.validate_disclosure_coverage(snapshot["disclosureCoverage"])
        fields["disclosureCoverage"] = snapshot["disclosureCoverage"]
    if "issuerStudies" in snapshot:
        evidence.validate_issuer_studies(doc, snapshot["issuerStudies"])
        fields["issuerStudies"] = snapshot["issuerStudies"]
    if "fundScope" in fields.get("issuerStudies",{}):
        check("fundActivity" in snapshot)
    if "fundActivity" in snapshot:
        evidence.validate_fund_activity(doc,fields.get("issuerStudies"),snapshot["fundActivity"])
        fields["fundActivity"]=snapshot["fundActivity"]
    if "outlook2027" in snapshot:
        check(bool(fields.get("issuerStudies",{}).get("ratingReviews")))
        validate_outlook(doc,snapshot["outlook2027"])
        fields["outlook2027"]=snapshot["outlook2027"]
    return fields


def bind_program(script, doc, *, panels=None):
    marker = "/*publication-index*/null"
    check(script.count(marker) == 1)
    index = display_index(doc)
    if panels is not None:
        check(public_panels(doc,panels)==panels)
        index.update(panels)
        studies=panels.get("issuerStudies",{})
        morning=edition_outlook(doc,studies,panels.get("outlook2027"))
        if morning is not None:
            index["outlook2027"]=outlook_view(doc,studies,morning)
        if "explanations" in studies:
            visible=evidence.visible_forecasts(doc,studies)
            projected=dict(studies,explanations=visible)
            if "briefs" in studies:
                projected["briefs"]=evidence.visible_briefs(doc,studies,visible)
            if "decisionTests" in studies:
                projected["decisionTests"]=evidence.visible_decision_tests(doc,studies,visible,projected["briefs"])
            if "ratingReviews" in studies:
                projected["ratingReviews"]=evidence.visible_rating_reviews(
                    studies,visible,projected["briefs"],projected["decisionTests"])
            index["issuerStudies"]=projected
        if "fundActivity" in panels:
            index["fundActivity"]={k:v for k,v in panels["fundActivity"].items() if k!="panelRef"}
    payload = json.dumps(index, sort_keys=True, ensure_ascii=True, separators=(",",":"))
    return script.replace(marker, payload.replace("<",r"\u003c").replace(">",r"\u003e"))


def stage_web(stage, doc=None, *, panels=None):
    # A fresh page must never pair new markup with old cached controls.
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "styles.css"):
        target = stage / name
        source = ROOT / "web" / name
        if name == "app.js" and doc is not None:
            target.write_text(bind_program(source.read_text(encoding="utf-8"),doc,panels=panels), encoding="utf-8")
        else:
            shutil.copyfile(source, target)
        revision = hashlib.sha256(target.read_bytes()).hexdigest()[:12]
        original = f'"./{name}"'
        check(html.count(original) == 1)
        html = html.replace(original, f'"./{name}?v={revision}"')
    (stage / "index.html").write_text(html, encoding="utf-8")


def build(out, prior, run_url=None, *, observe=None):
    out = out.resolve()
    check(not out.exists() and ROOT not in out.parents and ROOT != out)
    guard.scan(ROOT, "source")
    doc = collect_generation(prior, datetime.now(timezone.utc).replace(microsecond=0), run_url, online=True, observe=observe)
    payload = json.dumps(doc, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()
    guard.inspect("data.json", payload)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "site"
        stage.mkdir()
        stage_web(stage, doc)
        (stage / "data.json").write_bytes(payload)
        guard.scan(stage, "site")
        stage.rename(out)
    print("Companies", len(doc["universe"]), "headlines", len(doc["events"]), "new", doc["runs"][0]["newCount"])
    for status in ("ok", "partial", "failed"):
        print(status, ", ".join(s["id"] for s in doc["sources"] if s["status"] == status) or "none")


def scheduled_due(now, as_of):
    """Use actual start time and the last live edition, even after a queued run."""
    local = now.astimezone(ZoneInfo("America/Toronto"))
    start = local.replace(hour=17 if local.hour >= 17 else 4, minute=0, second=0, microsecond=0)
    if local.hour < 4:
        start = (start - timedelta(days=1)).replace(hour=17)
    previous = iso(as_of)
    check(previous <= now)
    return previous < start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--previous", type=Path)
    mode.add_argument("--hosted", action="store_true")
    args = parser.parse_args()
    url = None
    if args.hosted:
        url = ACTIONS + os.environ["GITHUB_RUN_ID"]
        check_run(url)
        prior = hosted_previous()
    elif args.previous:
        prior = load_json("data.json", args.previous.read_bytes())
    else:
        prior = evidence.replay(*(load_json(k, (ROOT / k).read_bytes()) for k in evidence.PUBLIC))
    committed = load_json("snapshot.json", (ROOT / "snapshot.json").read_bytes())
    check(evidence.digest(prior) == committed["result"])
    build(args.output, prior, url)


if __name__ == "__main__":
    try:
        main()
    except guard.Blocked as exc:
        raise SystemExit("Publication blocked by preflight: " + str(exc)) from None
    except Exception as exc:
        raise SystemExit("No edition published. Check prior snapshot, feeds and schema (" +
                         type(exc).__name__ + ").") from None
