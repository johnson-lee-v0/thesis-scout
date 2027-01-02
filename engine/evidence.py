"""Immutable evidence snapshots and a listing-aware research queue."""
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal, localcontext
from fractions import Fraction
from functools import lru_cache
from zoneinfo import ZoneInfo
import hashlib
import json
from pathlib import Path
import re
from sys import float_info
from unicodedata import normalize
from urllib.parse import urlsplit

import guard
from engine import fund

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("America/Toronto")
GENERATION = "segments-v1"
MODEL = "gpt-6.3-astra"
PUBLIC = ("snapshot.json", "reports.json", "review_log.json")
PROMPTS = json.loads((ROOT / "research/prompts.json").read_bytes())


def require(ok):
    if not ok:
        raise ValueError("Inconsistent thesis review")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


@lru_cache(maxsize=6)
def _checked_block(inspect, body):
    # Only a successful scan of these exact immutable bytes can be reused.
    inspect("snapshot.json", body)


def _inspect_snapshot(value):
    """Reuse expensive content checks across replay, carry and rendering.

    Always repeat structural, date and release checks. The standalone source
    and site scans still read and check each file, including its raw encoding.
    """
    body = encode(value)
    if 32768 <= len(body) <= 2 * 1024 * 1024:
        _checked_block(guard.inspect, body)
    else:
        guard.inspect("snapshot.json", body)


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()[:24]


def when(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def empty_log():
    """Absence of a review is distinct from an attempted or completed intake."""
    return dict(records=[], open={}, screened=[], new=[], pending=[], gaps=[], missing=[],
                versions={}, verified=0, marks=dict(rows={}, status="unavailable", date=None, previous=None),
                materials=dict(version=3, rows={}, checks={}), closes=dict(requested=[], rows={}))


def next_baselines(prior):
    """Only reviewed notes published in this generation may seed future comparisons."""
    require(prior.get("generation") == GENERATION)
    result = dict(prior["baselines"])
    log = prior["reviewLoop"]
    for row in log["records"]:
        if row["reviewed"] != log["reviewed"] or row["action"] == "Price check":
            continue
        t = row["ticker"]
        if row["judgment"] == "Resolves":
            result.pop(t, None)
        elif row["action"] == CASE_REVIEW:
            result[t] = dict(date=when(row["reviewed"]).astimezone(TZ).date().isoformat(),
                             decision="Discovery", prediction=row["prediction"], test=row["next"])
    return result


def research_basis(d):
    """Reconstruct the original issuer edition and check all of its receipts."""
    from engine import publish
    log = d["reviewLoop"]
    if log.get("scope") != "incremental":
        require(log.get("scope") == "issuer")
        validate_issuers(d)
        return d
    history = dict(log, scope="issuer")
    scan = history.pop("scan")
    origin = dict(publish.reset_seed(d["resetAt"]), asOf=history["reviewed"], reviewLoop=history)
    for field in ("stockCalls", "valuationGaps"):
        if field in d:
            origin[field] = d[field]
    require(digest(origin) == scan["basis"])
    validate_issuers(origin)
    return origin


def changed_reports(d, prior):
    # An edited title, issuer mapping or publication can keep the same source URL.
    def body(event):
        return {k:v for k,v in event.items() if k != "firstSeen"}
    old = {e["id"]:body(e) for e in prior["events"]}
    return sorted(e["id"] for e in d["events"] if old.get(e["id"]) != body(e))


# A report belongs to one issuer and one published version. A later article,
# changed filing or continuing investment test must never inherit its result.
SOURCE_REASONS = {
    "open": ("pending",),
    "context": ("historical", "duplicate", "unchanged", "thirdParty", "limitedScope"),
    "monitor": ("terms", "duration", "confirmation", "conversion", "cashTiming"),
    "research": ("forecast", "demand", "costs", "financing", "risk"),
    "gap": ("source", "conflict", "missing"),
}
SOURCE_PENDING = ("open", "gap", "research")
SOURCE_KINDS = ("news", "correction", "filing", "document", "withdrawal", "prior")
SOURCE_BASE = "2026-12-30T22:15:57Z"
# These two older articles created the unresolved issuer flags at migration.
# Bind their exact public revisions. An edited story cannot use the old finding.
SOURCE_ARCHIVE = {
    "FTNT": ("f9c2ddd5688db29ea0bd7135", "922a7e55434e413b243c3599", "2026-12-27T22:01:38Z"),
    "PANW": ("28d3c77458200051da78984b", "ff18d4c6d0f5599e65168d30", "2026-12-28T01:39:35Z"),
}


def report_version(event):
    return digest([event["source"],event["published"],event["title"],sorted(event["tickers"])])


def source_key(row):
    return digest([row[k] for k in ("ticker","kind","event","revision","seen")])


def source_day(at):
    return when(at).astimezone(TZ).date().isoformat()


def source_due(row, at):
    return row["state"]=="open" or bool(row["next"] and row["next"] <= source_day(at))


def source_work(d, prior):
    """Compute the exact set of checks before any interpretation. No source reads."""
    from engine import monitor, publish
    before=prior["reviewLoop"].get("scan",{})
    at=d["asOf"]
    allowed=set(d["universe"]) | set(monitor.directory(d.get("resetAt")))
    rows={}
    def supersede(key):
        # A correction must not cancel an independent review already in progress.
        old=rows.pop(key,None)
        if old and old["state"]=="research":
            ref=source_key(old)
            rows[old["ticker"],"prior",ref]=dict(old,kind="prior",event=ref)
    def add(t,kind,event,revision,seen=None):
        if t not in allowed:
            return
        key=(t,kind,event)
        if key in rows and rows[key]["revision"]==revision:
            return
        supersede(key)
        rows[key]=dict(ticker=t,kind=kind,event=event,revision=revision,seen=seen or at,
                       state="open",reason="pending",through=None,next=None)
    for item in before.get("checks",[]):
        t=item["ticker"]
        if t in allowed:
            rows[t,item["kind"],item["event"]]=item
    if before.get("version")!=3:
        migrated=at==SOURCE_BASE and digest(prior)=="7f30da151dedf0addcd38ce2"
        for t in before.get("pending",[]):
            if migrated and t in SOURCE_ARCHIVE:
                event,revision,seen=SOURCE_ARCHIVE[t]
                add(t,"news",event,revision,seen)
            else:
                # An unidentified historical source remains open for explicit review.
                add(t,"prior",digest([t,before["basis"]]),digest(before),prior["asOf"])
    index=publish.display_index(d)
    changed=set(changed_reports(d,prior))
    for e in d["events"]:
        if e["id"] not in changed or e["source"]!="news":
            continue
        key=e["id"]
        active=set(e["tickers"]) if key in index.get("labels",{}) else set()
        previous={t for t,kind,event in rows if kind in ("news","correction") and event==key}
        for t in previous-active:
            supersede((t,"news",key))
            add(t,"correction",key,report_version(e))
        for t in active:
            supersede((t,"correction",key))
            add(t,"news",key,report_version(e))
    def filings(document):
        return {(r["tickers"][0],f["url"]):f for r in document.get("indexScan",{}).get("rows",[])
                for f in r["filings"]}
    old=filings(prior)
    for (t,url),item in filings(d).items():
        if item!=old.get((t,url)):
            add(t,"filing",digest(url),digest(item))
    past=prior.get("retrieval",{}).get("rows",{})
    for t,r in d.get("retrieval",{}).get("rows",{}).items():
        def inventory(row):
            return {(f["kind"],f["url"]):f["fingerprint"] for f in row.get("files",[])}
        left,right=inventory(past.get(t,{})),inventory(r)
        for (kind,url),fp in right.items():
            if (t in past or kind=="notice") and left.get((kind,url))!=fp:
                event=digest([kind,url])
                supersede((t,"withdrawal",event))
                add(t,"document",event,digest(fp))
        for kind,url in left.keys()-right.keys():
            event=digest([kind,url])
            supersede((t,"document",event))
            add(t,"withdrawal",event,digest(left[kind,url]))
    # Keep unresolved evidence even when its article has left the feed.
    live={e["id"] for e in d["events"]}
    return sorted((r for r in rows.values() if r["state"]!="context" or r["event"] in live or
                   when(at)-when(r["through"])<=timedelta(days=30)),key=source_key)


def validate_sources(d, rows):
    from engine import monitor
    require(type(rows) is list and len(rows)<=5000)
    allowed=set(d["universe"]) | set(monitor.directory(d.get("resetAt")))
    live={e["id"]:e for e in d["events"]}
    keys=set()
    for r in rows:
        require(type(r) is dict and set(r)==set("ticker kind event revision seen state reason through next".split()))
        require(all(type(r[k]) is str for k in ("ticker","kind","event","revision","seen","state","reason")))
        t,kind,k=r["ticker"],r["kind"],r["event"]
        require(t in allowed and kind in SOURCE_KINDS and (t,kind,k) not in keys)
        keys.add((t,kind,k))
        require(all(re.fullmatch("[a-f0-9]{24}",r[f]) for f in ("event","revision")))
        require(when(d["resetAt"])<=when(r["seen"])<=when(d["asOf"]))
        require(when(r["seen"]).strftime("%Y-%m-%dT%H:%M:%SZ")==r["seen"])
        if kind in ("news","correction") and k in live:
            require(r["revision"]==report_version(live[k]))
            if kind=="news":
                require(t in live[k]["tickers"])
        state=r["state"]
        require(state in SOURCE_REASONS and r["reason"] in SOURCE_REASONS[state])
        if state=="open":
            require(r["through"] is None and r["next"] is None)
            continue
        require(type(r["through"]) is str and when(r["seen"])<=when(r["through"])<=when(d["asOf"]))
        if state=="context":
            require(r["next"] is None)
        else:
            require(type(r["next"]) is str and valid_source_date(r["next"],r["through"],state))
    require(rows==sorted(rows,key=source_key))


def valid_source_date(due,through,state):
    day=date.fromisoformat(source_day(through))
    delta=(date.fromisoformat(due)-day).days
    return date.fromisoformat(due).isoformat()==due and (1<=delta<=7 if state=="monitor" else delta==1)


def reconcile_sources(d,prior,updates):
    """Join the reviewed outcomes with the detected versions. No ticker-wide clearance."""
    outstanding=source_work(d,prior)
    updates={} if updates is None else updates
    require(type(updates) is dict)
    remaining=set(updates)
    final=[]
    for r in outstanding:
        key=source_key(r)
        if key in updates:
            change=updates[key]
            require(source_due(r,d["asOf"]) and type(change) is dict and set(change)=={"state","reason","next"})
            require(type(change["state"]) is str and change["state"]!="open")
            # A material handoff survives a coverage gap or an ordinary triage note.
            if r["state"]=="research":
                require(change["state"]=="research")
            r=dict(r,through=d["asOf"],**change)
            remaining.remove(key)
        final.append(r)
    require(not remaining)
    validate_sources(d,final)
    return final


def source_updates(scan, cutoff):
    return {source_key(r):{k:r[k] for k in ("state","reason","next")}
            for r in scan.get("checks",[]) if r["through"]==cutoff}


def scan_log(d, prior, *, outcomes=None):
    """Only disclose leads traceable to this public collection. No private routing data."""
    origin = research_basis(prior)
    changed = changed_reports(d, prior)
    roster_keys = set(roster(d))
    if outcomes is not None or prior["reviewLoop"].get("scan",{}).get("version")==3:
        require(d.get("indexScan",{}).get("mode")=="discovery")
        rows=reconcile_sources(d,prior,outcomes)
        news=next(s for s in d["sources"] if s["id"]=="news")
        return dict(version=3,previous=prior["asOf"],parent=digest(prior),basis=digest(origin),
                    new=changed,checks=rows,pending=sorted({r["ticker"] for r in rows if r["state"] in SOURCE_PENDING}),
                    missing=sorted(news["missedTickers"]),receipt=dict(analyst=0,challenger=0,reconcile=0,verify=0))
    # Signed editions from before event-level review retain their historical receipts.
    pending = set(prior["reviewLoop"].get("scan", {}).get("pending", []))
    for e in d["events"]:
        if e["id"] in changed and STORY.search(e["title"]):
            pending.update(e["tickers"])
    def filings(doc):
        return {r["tickers"][0]:r["filings"] for r in doc["indexScan"]["rows"]}
    old = filings(prior)
    for symbol, rows in filings(d).items():
        if rows != old.get(symbol, []):
            pending.add(symbol)
    old_docs = prior.get("retrieval", {}).get("rows", {})
    for symbol, row in d["retrieval"]["rows"].items():
        def coordinates(files):
            return {(item["kind"],item["url"],item["fingerprint"]) for item in files}
        latest = coordinates(row["files"])
        previous = coordinates(old_docs.get(symbol,{}).get("files",[]))
        if (symbol in old_docs and latest != previous) or any(k=="notice" for k,_,_ in latest-previous):
            pending.add(symbol)
    news = next(s for s in d["sources"] if s["id"] == "news")
    version = 2 if d["indexScan"].get("mode") == "discovery" else 1
    return dict(version=version, previous=prior["asOf"], parent=digest(prior), basis=digest(origin),
                new=changed, pending=sorted(pending & roster_keys), missing=sorted(news["missedTickers"]),
                receipt=dict(analyst=0, challenger=0, reconcile=0, verify=0))


def incremental(d, prior, retrieval, *, outcomes=None):
    """A collection can update sources only. An opinion requires a different release."""
    require_parent(d,prior)
    require("reviewLoop" not in d and "stockCalls" not in d and "valuationGaps" not in d)
    result = dict(d, retrieval=retrieval, runs=prior["runs"])
    for key in ("stockCalls","valuationGaps"):
        if key in prior:
            result[key] = prior[key]
    result["reviewLoop"] = dict(prior["reviewLoop"], scope="incremental", scan=scan_log(result,prior,outcomes=outcomes))
    require_parent(result,prior)
    validate_incremental(result)
    return result


def validate_incremental(d):
    log = d["reviewLoop"]
    scan = log["scan"]
    require(type(scan) is dict and type(scan.get("version")) is int)
    current=scan["version"]==3
    fields={"version","previous","parent","basis","new","pending","missing","receipt"}
    require(set(scan)==(fields|{"checks"} if current else fields))
    discovery = d["indexScan"].get("mode") == "discovery"
    require(scan["version"] in ((2,3) if discovery else (1,)))
    if current:
        validate_sources(d,scan["checks"])
        require(scan["pending"]==sorted({r["ticker"] for r in scan["checks"] if r["state"] in SOURCE_PENDING}))
    require(encode(scan["receipt"]) == encode(dict(analyst=0,challenger=0,reconcile=0,verify=0)))
    require(isinstance(scan["parent"], str) and re.fullmatch("[a-f0-9]{24}",scan["parent"]))
    origin = research_basis(d)
    require(when(origin["asOf"]) <= when(scan["previous"]) < when(d["asOf"]))
    if scan["previous"] == origin["asOf"]:
        require(scan["parent"] == digest(origin) and scan == scan_log(d,origin,outcomes=source_updates(scan,d["asOf"]) if current else None))
    require(d["baselines"] == next_baselines(origin) and d["runs"] == origin["runs"])
    for field in ("universe", "notebook"):
        original = origin[field]
        expected = {t:original[t] for t in log["screened"] if t in original} if discovery else original
        require(d[field] == expected)
    if not current:
        require(scan["pending"] == sorted(set(scan["pending"])) and set(scan["pending"]) <= roster(d).keys())
    require(scan["new"] == sorted(set(scan["new"])) and set(scan["new"]) <= {r["id"] for r in d["events"]})
    require(scan["missing"] == sorted(next(s["missedTickers"] for s in d["sources"] if s["id"]=="news")))
    if current:
        from engine import publish
        labels=publish.display_index(d)["labels"]
        refs={(r["ticker"],r["event"],r["revision"]) for r in scan["checks"] if r["kind"]=="news"}
        require(all((t,e["id"],report_version(e)) in refs for e in d["events"]
                    if e["source"]=="news" and e["id"] in labels and e["id"] in scan["new"] for t in e["tickers"]))
    else:
        require(all(set(e["tickers"]) & roster(d).keys() <= set(scan["pending"]) for e in d["events"]
                    if e["id"] in scan["new"] and STORY.search(e["title"])))
    require(completed_run(d) is None)
    guard.review_boundary("data.json",d)


def require_parent(d, prior):
    require(d.get("generation") == prior.get("generation") == GENERATION)
    require(d["resetAt"] == prior["resetAt"] and d["asOf"] > prior["asOf"])
    require(d["baselines"] == next_baselines(prior))
    if d.get("indexScan",{}).get("mode") == "discovery":
        require(prior["reviewLoop"].get("scope") in ("issuer","incremental")
                or prior["asOf"] == prior["resetAt"] and not prior["reviewLoop"]["screened"])
        require(set(d["universe"]) == set(prior["reviewLoop"]["screened"]))
    elif prior.get("indexScan",{}).get("mode") == "discovery":
        raise ValueError("Cannot restore a retired screen")
    if "reviewLoop" in d:
        log=d["reviewLoop"]
        if log.get("scope") == "incremental":
            require(encode(research_basis(d)) == encode(research_basis(prior)))
            scan=log["scan"]
            if scan.get("version")==3:
                validate_sources(d,scan["checks"])
            changes=source_updates(scan,d["asOf"]) if scan.get("version")==3 else None
            require(encode(scan) == encode(scan_log(d,prior,outcomes=changes)))
            require(d["runs"] == prior["runs"])
        else:
            require(log["previous"] == prior["asOf"])
        # A scheduled review may only carry forward the accepted public calls.
        require(encode(d.get("stockCalls")) == encode(prior.get("stockCalls")))
    else:
        require("stockCalls" not in d)
        require(d["runs"][1]["asOf"] == prior["asOf"])


def validate_baselines(d):
    baselines = d["baselines"]
    require(type(baselines) is dict and baselines.keys() <= d["universe"].keys())
    start = when(d["resetAt"]).astimezone(TZ).date()
    end = when(d["asOf"]).astimezone(TZ).date()
    for row in baselines.values():
        require(set(row) == {"date", "decision", "prediction", "test"} and row["decision"] == "Discovery")
        require(start <= date.fromisoformat(row["date"]) <= end)
        require(all(isinstance(row[k], str) and 16 <= len(row[k]) <= 700 for k in ("prediction", "test")))


def roster(d):
    """One research subject per issuer. Keep legal share classes and local lines."""
    if d.get("generation") == GENERATION:
        return {t:{k:identity[k] for k in ("name", "theme", "aliases")}
                for t,identity in d["universe"].items()}
    o = d["outlooks"]
    rows = {}
    def put(t, name, group):
        rows.setdefault(t, dict(name=name, theme=group, aliases=[]))
    for c in d["companies"] + d["prospects"]:
        put(c["ticker"], c["company"], c["theme"])
    for r in d["indexScan"]["rows"]:
        t = r["tickers"][0]
        put(t, r["company"], r["sector"])
        rows[t]["aliases"] = r["tickers"][1:]
    for r in o["nasdaq100"]["rows"]:
        put(r["ticker"], r["name"], "Nasdaq 100")
    for r in o["taiwan50"]["rows"]:
        put(r["ticker"], r["ename"], r["industry"])
    for t, x in o["names"].items():
        put(t, x["name"], "Discovery")
    # Never backfill a historical screen with companies discovered later.
    if fund.fresh(d):
        active=set(d["fund"]["cases"])|set(d["fund"]["coverage"]["picks"])
        require(active<=rows.keys())
        return {t:r for t,r in rows.items() if t in active}
    return rows


def listing(d, t):
    if d.get("generation") == GENERATION:
        # Eligibility for research does not confer a rating, price or target.
        return {}
    tw = d["outlooks"]["taiwan50"]
    review=fund.recommendation(d,t) if fund.fresh(d) else None
    if review:
        return dict(decision=review["decision"],asOf=review["asOf"],next=review["test"],
                    wait=review.get("wait"),currency=review["currency"])
    if fund.applicable(d,t) and t=="TSM":
        return tw["decisions"]["2330"]
    if t=="ASX":
        return tw["decisions"]["3711"]
    if t.endswith(".TW") and t[:-3] in tw["decisions"]:
        return tw["decisions"][t[:-3]]
    return d["decisions"].get(t, {})


def baseline(d, t):
    if d.get("generation") == GENERATION:
        return d["baselines"].get(t, dict(date=None, decision="Discovery",
            prediction="No published prediction", test="Establish a dated operating test."))
    call = listing(d, t)
    active=fund.applicable(d,t)
    if active:
        return dict(date=active.get("asOf",d["fund"]["date"]),decision=call.get("decision","Discovery"),
                    prediction=active["claim"],test=active["test"]+" By "+active["due"])
    entry = d["outlooks"]["entry"]["cases"].get(t, {})
    name = d["outlooks"]["names"].get(t, {})
    prediction = d["forecasts"].get(t, {}).get("prediction") or entry.get("view") or name.get("angle")
    if t=="ASX" or (t.endswith(".TW") and t[:-3] in d["outlooks"]["taiwan50"]["decisions"]):
        prediction = next(r["view"] for r in d["outlooks"]["taiwan50"]["rows"] if r["ticker"] == t)
    return dict(date=call.get("asOf"), decision=call.get("decision", "Discovery"),
                prediction=prediction or "No published prediction",
                test=call.get("next") or entry.get("signal") or "Establish a dated operating test.")


def history(d, t):
    if d.get("generation") == GENERATION:
        prior = d.get("reviewLoop", {}).get("records", [])
        return dict(original=baseline(d, t), previous=[r for r in prior if r["ticker"] == t][:4])
    company = next((c for c in d["companies"] if c["ticker"] == t), {})
    prior = d.get("reviewLoop", {}).get("records", [])
    current=fund.case(d,t)
    if current:
        prior=[x for x in prior if x["reviewed"]>=d["fund"]["started"]]
    return dict(activeCase=current,coverageReview=fund.recommendation(d,t),industryIdeas=fund.linked(d,t),
                valuationCheck=d.get("fund",{}).get("crosschecks",{}).get(t),original=baseline(d, t), company=company, earlier=d["earlier"].get(t),
                forecast=d["forecasts"].get(t), thesis=d["theses"].get(t),
                notebook=d["notebook"].get(t), decision=listing(d, t),
                comparison=d["valuations"].get(t, {}).get("willingness"),
                studies=[d["studies"].get(x["lead"]["id"]) for x in d["cases"] if x["ticker"] == t],
                entry=d["outlooks"]["entry"]["cases"].get(t),
                impacts=[x for x in d["impacts"] if t in x["tickers"]],
                previous=[x for x in prior if x["ticker"] == t][:4])


STORY = re.compile(r"\b(contract|acquir\w+|merger|guidance|recall|restat\w+|terminated|delist\w+|halt\w*|split|clear\w*|approv\w+|acquisition|launch\w*|capacity|bankrupt\w*|trial|suspend\w*|incident|orders?|shipped|shipments|customer|renew\w+|liquidat\w+|revers\w+|forecast|breach|regulator|ruling|settlement|lawsuit|debt|refinanc\w+|cash flow|earnings|outage|shortage)\b", re.I)


def prior_signal(prior, t):
    """Rebuild pending context from public sources without storing the work queue."""
    log = prior.get("reviewLoop", {})
    if "candidates" in log:
        return log["candidates"].get(t)
    if t not in log.get("pending", []):
        return None
    used = {r["id"] for impact in prior.get("impacts", []) for r in impact["reports"]}
    used.update(k for note in log.get("records", []) for k in note["reports"])
    reports = [e["id"] for e in prior.get("events", [])
               if t in e["tickers"] and e["id"] not in used and STORY.search(e["title"])]
    filings = next((row["filings"] for row in prior.get("indexScan", {}).get("rows", [])
                    if row["tickers"][0] == t), [])
    return dict(reasons=["Prior lead"], reports=reports, filings=filings)


def plan(d, prior, *, changes_only=False):
    fresh = d.get("generation") == GENERATION
    if fresh:
        require(prior.get("generation") == GENERATION and d["resetAt"] == prior["resetAt"])
    updates = {}
    cutoff = when(d["asOf"])
    today = cutoff.astimezone(TZ).date()
    since = when(prior["asOf"]) if prior.get("reviewLoop") else cutoff - timedelta(days=1)
    previous = prior.get("reviewLoop", {})
    already = {e["id"] for e in prior.get("events", [])} if previous else set()
    used = {report["id"] for impact in d.get("impacts", []) for report in impact["reports"]}
    used.update(k for row in previous.get("records", []) for k in row["reports"])
    old_filings = {f["url"] for r in prior.get("indexScan", {}).get("rows", []) for f in r["filings"]} if previous else set()
    filings = {r["tickers"][0]: [f for f in r["filings"] if f["url"] not in old_filings]
               for r in d["indexScan"]["rows"]}
    active = [e for e in d["events"] if e["id"] not in (already|used) and (previous or when(e["firstSeen"]) >= since)]
    if changes_only:
        require(fresh and previous.get("scope") in ("issuer","incremental"))
        changed = set(changed_reports(d,prior))
        active = [e for e in d["events"] if e["id"] in changed and e["id"] not in used]
    missing = set(next((s.get("missedTickers", []) for s in d["sources"] if s["id"] == "news"), []))
    retained = {e["id"] for e in d["events"]} - used
    for t in roster(d):
        a = baseline(d, t)
        reasons = []
        # The first complete business review is an issuer check, not a new investment call.
        if not changes_only and (fresh or fund.fresh(d)) and (previous.get("scope")=="issuer" or
                                        t not in previous.get("materials",{}).get("rows",{})):
            reasons.append("Business review")
        covered=None if fresh else fund.applicable(d,t)
        resolved=covered and fund.scored(d,t,a,previous.get("records",[]))
        if (a.get("decision")=="Buy" or covered) and quote_request(d,t):
            reasons.append("Price check")
        if t in previous.get("open", {}):
            reasons.append("Open review")
        if filings.get(t):
            reasons.append("Filing")
        leads = [e["id"] for e in active if t in e["tickers"] and STORY.search(e["title"])]
        if leads:
            reasons.append("News lead")
        if not resolved and re.search(r"20\d\d-\d\d-\d\d", a["test"]):
            for value in re.findall(r"20\d\d-\d\d-\d\d", a["test"]):
                if (a["date"] or "") < value <= today.isoformat():
                    reasons.append("Dated test")
                    break
        most_recent = next((r for r in previous.get("records", []) if r["ticker"] == t), None)
        if most_recent and (not covered or most_recent["reviewed"]>=d["fund"]["started"]) and most_recent["due"] <= today.isoformat() and not fund.outcome(most_recent):
            reasons.append("Due")
        # Rolling a newly checked prediction forward is not a second event.
        if not fresh and previous.get("versions") and previous["versions"].get(t) != digest(a) and not (covered and not fund.fresh(prior)):
            reasons.append("Revised thesis")
        if t in previous.get("pending", []):
            last = prior_signal(prior, t)
            carry = [k for k in last["reports"] if k in retained and k not in leads]
            carried_filings = [v for v in last["filings"] if v not in filings.get(t, [])]
            reasons.append("Prior lead")
            leads.extend(carry)
            filings.setdefault(t, []).extend(carried_filings)
        if reasons:
            updates[t] = dict(reasons=reasons, reports=leads, filings=filings.get(t, []))
    return dict(candidates=updates, missing=sorted(missing), new=[e["id"] for e in active],
                versions={t:digest(baseline(d,t)) for t in roster(d)})


def link_ok(url):
    u = urlsplit(url)
    return (u.scheme == "https" and u.netloc in guard.HOSTS and u.path.startswith("/")
            and (not u.query or guard.issuer_notice(url)) and not u.fragment and len(url) < 400 and not re.search(r"[<>\s]",url))


FIELDS = {"ticker","event","publication","sources","finding","effect","counter","prediction","confidence",
          "next","due","judgment","action","reports"}
LABELS = ("Context", "Supports", "Challenges", "Resolves")
CASE_REVIEW = "Case review"
ACTIONS = ("Reopen", "Price check", "Monitor", "Closed", CASE_REVIEW)


def review_key(row):
    # A comparison of the same references is one review, never a second event.
    base=[row["ticker"],row["event"],sorted(row["sources"])]
    if row["action"]==CASE_REVIEW:
        base.insert(0,CASE_REVIEW)
    return digest(base)


def check_row(x, asof):
    require(x["judgment"] in LABELS and x["action"] in ACTIONS and x["confidence"] in ("Low","Medium","High"))
    require(all(isinstance(x[k],str) and 16 <= len(x[k]) <= 700 and "<" not in x[k] and ">" not in x[k]
                for k in ("finding","effect","counter","prediction","next")))
    sources=x["sources"]
    require(isinstance(sources,list) and all(isinstance(u,str) for u in sources))
    if x["action"]==CASE_REVIEW:
        require(x["judgment"]=="Context" and x["reports"]==[])
        require(2<=len(sources)==len(set(sources))<=5)
        require(all(link_ok(u) or guard.research_link(u) for u in sources))
    else:
        require(1 <= len(sources) <= 5 and all(link_ok(url) for url in sources))
    require(isinstance(x["reports"],list) and len(x["reports"]) == len(set(x["reports"])) <= 25)
    require(all(re.fullmatch("[0-9a-f]{24}", v) for v in x["reports"]))
    require(date.fromisoformat(x["event"]) <= date.fromisoformat(x["publication"]) <= asof)
    require(asof < date.fromisoformat(x["due"]) <= asof + timedelta(days=1827))
    require(x["action"] != "Price check" or x["judgment"] == "Context")


def _check_first_review(row, original):
    """Only a two-source case review can start a thesis. Quotes stay contextual."""
    if not original["date"]:
        require(row["action"] in (CASE_REVIEW, "Price check") and row["judgment"] == "Context")


def record(d, draft, reviewed):
    require(set(draft) == FIELDS)
    t = draft["ticker"]
    require(t in roster(d))
    check_row(draft, when(reviewed).astimezone(TZ).date())
    reports = {e["id"]:e for e in d["events"] if t in e["tickers"]}
    require(all(k in reports for k in draft["reports"]))
    a = baseline(d,t)
    if a["date"] and draft["event"] <= a["date"]:
        require(draft["judgment"] == "Context")
    if d.get("generation") == GENERATION:
        require(draft["publication"] <= when(d["asOf"]).astimezone(TZ).date().isoformat())
        _check_first_review(draft, a)
        if draft["judgment"] == "Resolves":
            require(fund.outcome(draft) and draft["event"] > a["date"] and draft["publication"] > a["date"])
    elif fund.applicable(d,t) and draft["judgment"]=="Resolves":
        require(fund.outcome(draft) and draft["event"]>a["date"] and draft["publication"]>a["date"])
    require(draft["action"] != "Closed" or draft["judgment"] == "Resolves")
    return dict(draft, original=a, reviewed=reviewed, firstSeen=min(
        (reports[k]["firstSeen"] for k in draft["reports"]),default=reviewed),
        key=review_key(draft))


def close_session(stamp, unit):
    """Latest completed regular session. Unsupported calendars withhold prices."""
    require(unit in ("USD","CAD"))
    when_local=when(stamp).astimezone(TZ)
    day=when_local.date()
    holidays={
        "USD":{"2026-12-25","2027-01-01","2027-01-18","2027-02-15","2027-03-26",
               "2027-05-31","2027-06-18","2027-07-05","2027-09-06","2027-11-25","2027-12-24"},
        "CAD":{"2026-12-25","2026-12-28","2027-01-01","2027-02-15","2027-03-26",
               "2027-05-24","2027-07-01","2027-08-02","2027-09-06","2027-10-11","2027-12-27","2027-12-28"}}
    early=day.isoformat()=="2026-12-24" or (unit=="USD" and day.isoformat()=="2027-11-26")
    if when_local.hour < (13 if early else 16):
        day-=timedelta(days=1)
    while day.weekday()>=5 or day.isoformat() in holidays[unit]:
        day-=timedelta(days=1)
    return day.isoformat() if "2026-12-21"<=day.isoformat()<="2027-12-31" else None


def quote_request(d,t):
    call=listing(d,t)
    unit=call.get("currency")
    if not call.get("decision") or unit not in ("USD","CAD"):
        return None
    day=close_session(d["asOf"],unit)
    if not day or day<(call.get("priceDate") or call.get("asOf","")):
        return None
    if unit=="CAD":
        if not t.endswith((".TO",".V")):return None
        url="https://money.tmx.com/en/quote/"+t.split(".")[0]
        links=[url]
    else:
        if not re.fullmatch(r"[A-Z]{1,6}([.-][A-Z])?",t):return None
        url="https://www.nasdaq.com/market-activity/stocks/"+t.lower().replace(".","-")+"/historical"
        links=[url,url+"-nocp","https://www.nyse.com/quote/XNYS:"+t]
    return dict(symbol=t,date=day,currency=unit,history=links,decisionBasis=call.get("priceDate") or call.get("asOf"))


def validate_close(d,t,q):
    req=quote_request(d,t)
    require(req and set(q)=={"currency","date","price","url","source","listing","actions"})
    require(q["date"]==req["date"] and q["currency"]==req["currency"])
    require(q["url"] in req["history"] and link_ok(q["url"]))
    names={"www.nasdaq.com":"Nasdaq","www.nyse.com":"NYSE","money.tmx.com":"TMX"}
    require(q["source"]==names[urlsplit(q["url"]).hostname])
    require(type(q["price"]) in (int,float) and 0<q["price"]<10000000)
    for k in ("listing","actions"):
        require(link_ok(q[k]) and urlsplit(q[k]).hostname in
                ({"www.nasdaqtrader.com","www.nasdaq.com","www.nyse.com","www.sec.gov"} if q["currency"]=="USD" else
                 {"www.tsx.com","money.tmx.com"}))
    require(q["actions"]!=q["listing"])
    ref=listing(d,t)
    if ref.get("priceDate")==q["date"]:
        require(abs(q["price"]-ref["price"])<0.011)


BUSINESS_DOCS=("annual","quarter_latest","quarter_previous","call_latest","call_previous",
               "presentation","capital_allocation","competitor","customer")
OPTIONAL_CALLS=frozenset(("call_latest","call_previous"))
RESULT_DOCS=("promise","result")
REPORT_DOCS=("annual","quarter_latest","quarter_previous","presentation","call_latest","call_previous")
# Historical prompt receipts remain tied to their original material schema.
LEGACY_PROMPT="9fc7bad0bdc9494885ea1599"
V2_PROMPT="f8b1e22701b81aa6af1d24a6"
V3_PROMPT="c649ea1f7802b62915221e6e"
PUBLIC_REVIEW = frozenset(("model","prompt","reviewed","versions","records","open","missing",
                           "new","screened","gaps","verified","previous","marks","receipt","pending",
                           "materials","closes"))


def reconciled(log):
    """Infer the reviewed set from receipts without publishing the work queue."""
    if "materials" not in log:
        return set(log["candidates"])
    return {t for t,roles in log["materials"]["rows"].items() if "reconcile" in roles}


def public_review(log):
    """Only explicit public fields can cross from a private plan to a new edition."""
    require(PUBLIC_REVIEW <= log.keys() and "candidates" in log)
    require(log["materials"]["version"] == 3 and set(log["candidates"]) == reconciled(log))
    public = {k:log[k] for k in PUBLIC_REVIEW}
    guard.review_boundary("review_log.json", public)
    return public


def disclosable(ref):
    try:
        if set(ref)-{"fingerprint"}!={"status","date","period","url","locator"} or ref["status"]!="cited":
            return False
        if "fingerprint" in ref and not re.fullmatch("[0-9a-f]{24}",ref["fingerprint"]):
            return False
        locator=ref["locator"]
        place=r"(?:(?:item|p|page|slide|section|para|paragraph|part)\.?\s*\d{1,4}[a-z]?|\d{1,2}:\d{2}(?::\d{2})?)"
        if len(locator)>80 or not re.fullmatch(r"(?:Q&A · )?"+place+r"(?: · "+place+r"){0,2}",locator,re.I):
            return False
        url=ref["url"]
        if not (link_ok(url) or guard.research_link(url)):
            return False
        if len(url)>360 or not urlsplit(url).path.strip("/"):return False
        guard.inspect("review_log.json",encode(ref))
        return True
    except (guard.Blocked,ValueError,TypeError,KeyError,AttributeError):
        return False


def validate_materials(log,members,day):
    refs=log["materials"]
    keys={"version","rows","checks"} if refs["version"]==3 else {"version","rows"}
    require(set(refs)==keys and type(refs["version"]) is int
            and refs["version"] in (2,3) and set(refs["rows"])==members)
    reviewed = reconciled(log)
    if refs["version"]==3:
        require(set(refs["checks"])==members)
        require(all(state in ("checked","missing","rejected") for state in refs["checks"].values()))
        unready={t for t,state in refs["checks"].items() if state!="checked"}
        require(unready<=set(log["gaps"]) and unready<=set(log["pending"]))
        require(log["receipt"]["verify"]>=sum(state!="missing" for state in refs["checks"].values())
                + log.get("verified",0) + len(log.get("closes",{}).get("rows",{})))
    if "candidates" in log:
        require(set(log["candidates"]) == reviewed)
    for t,roles in refs["rows"].items():
        expected={"analyst","challenger"}
        if t in reviewed:expected.add("reconcile")
        require(set(roles)==expected)
        for role,docs in roles.items():
            require(set(docs)==set(RESULT_DOCS if role=="reconcile" else BUSINESS_DOCS))
            for name,ref in docs.items():
                if ref.get("status")=="optional":
                    require(name in OPTIONAL_CALLS and refs["version"]==3 and set(ref)=={"status"}
                            and log.get("prompt")==digest(PROMPTS))
                    continue
                if ref.get("status") in ("missing","invalid","withheld"):
                    require(set(ref)=={"status"})
                    if ref["status"]!="withheld":require(t in log["gaps"] and t in log["pending"])
                    continue
                require("fingerprint" not in ref or (refs["version"]==3 and name in REPORT_DOCS))
                require(disclosable(ref))
                for field in ("date","period"):
                    require(date.fromisoformat(ref[field]).isoformat()==ref[field]<=day)
                require(ref["date"]<=ref["period"] if name=="promise" else ref["period"]<=ref["date"])
    require(log["receipt"]["analyst"]==len(members))
    require(log["receipt"]["reconcile"]==len(reviewed))


def completed_run(d):
    """Only a complete, independently checked intake earns a history row."""
    log = d["reviewLoop"]
    if log.get("scope") == "incremental":
        return None
    refs = log.get("materials", {})
    checks = refs.get("checks", {})
    members = set(log["screened"])
    sources = d["sources"]
    if (refs.get("version") != 3 or not members or set(checks) != members
            or set(checks.values()) != {"checked"} or log["gaps"] or log["pending"]
            or log["missing"] or not sources or any(s["status"] != "ok" for s in sources)
            or d.get("indexScan", {}).get("filingStatus") != "ok"):
        return None
    # Verified withheld links still count. Price requests and open hypotheses
    # have their own tests and are never cleared by document completion.
    row = dict(asOf=d["asOf"], runUrl=d["runUrl"], newCount=len(log["new"]),
               total=len(sources), ok=len(sources), checked=len(checks), issuers=len(members),
               evidence=digest([d["asOf"], sources, d["indexScan"]["filingDates"], log["receipt"], refs]))
    return dict(row, proof=digest(row))


def completed_history(d, prior):
    """Rebuild from the checked parent. Never copy transient collector rows."""
    row = completed_run(d)
    previous = prior.get("runs", []) if prior.get("reviewLoop") else []
    return (([row] if row else []) + previous)[:30]


def validate_history(d):
    rows = d["runs"]
    require(type(rows) is list and len(rows) <= 30)
    expected = completed_run(d)
    limit = d["reviewLoop"]["previous"]
    if expected:
        require(rows and rows[0] == expected)
    for i, row in enumerate(rows):
        require(set(row) == {"asOf", "runUrl", "newCount", "ok", "total", "checked", "issuers", "evidence", "proof"})
        require(all(type(row[k]) is int for k in ("ok","total","checked","issuers","newCount")))
        require(row["newCount"] >= 0 and row["total"] == row["ok"] > 0
                and row["checked"] == row["issuers"] > 0
                and isinstance(row["evidence"], str) and re.fullmatch("[0-9a-f]{24}", row["evidence"])
                and row["proof"] == digest({k:v for k,v in row.items() if k != "proof"}))
        if i or not expected:
            require(when(row["asOf"]) <= when(limit))
        if i:
            require(when(row["asOf"]) < when(rows[i-1]["asOf"]))



# Listing scope applies to active securities, never the domicile of the
# issuer, the source of a filing, or the archived register used for replay.
_US_VENUES = frozenset({"NASDAQ","NYSE","AMEX","NYSEARCA","BATS","IEX","TXSE","NYSETEXAS"})
_LOCAL_VENUES = {"TO":"TSX","V":"TSXV","TW":"TWSE","TWO":"TPEX"}


def _listing_market(t):
    require(type(t) is str)
    code, _, suffix = t.rpartition(".")
    if suffix in _LOCAL_VENUES and code:
        if suffix in ("TW","TWO"):
            require(re.fullmatch(r"[0-9]{4}",code))
        else:
            require(re.fullmatch(r"[A-Z][A-Z0-9]{0,8}(?:[.-][ABC]|-UN)?",code))
        return code, {_LOCAL_VENUES[suffix]}
    require(re.fullmatch(r"[A-Z][A-Z0-9]{0,8}(?:[.-][ABC])?",t))
    return t, _US_VENUES


def issuer_release(seed, stamp, notes, materials, receipt):
    """Publish a first set of individually verified cases without claiming a daily collection."""
    from engine import publish
    require(encode(seed)==encode(publish.reset_seed(seed["resetAt"])))
    require(when(seed["asOf"]) < when(stamp))
    d = dict(seed, asOf=stamp)
    records = [record(d, x, stamp) for x in notes]
    members = {r["ticker"] for r in records}
    n = len(members)
    require(0 < n == len(records) < len(seed["universe"]))
    for t in members:
        _listing_market(t)
    require(all(r["action"] == CASE_REVIEW for r in records))
    require(materials["version"] == 3 and materials["checks"] == {t:"checked" for t in members})
    require(all(type(v) is int for v in receipt.values()) and
            receipt == dict(analyst=n, challenger=n, reconcile=n, verify=3*n))
    log = dict(empty_log(), scope="issuer", previous=seed["asOf"], reviewed=stamp,
               versions={t:digest(baseline(d,t)) for t in members},
               prompt=digest(PROMPTS), model=MODEL, records=records, verified=n,
               receipt=receipt, materials=materials, screened=sorted(members))
    require(reconciled(log) == members)
    validate_materials(log, members, when(stamp).astimezone(TZ).date().isoformat())
    for roles in materials["rows"].values():
        for role, slots in roles.items():
            require(all(r["status"] in ("cited", "withheld", "optional") for r in slots.values()))
            if role != "reconcile":
                require(all(slots[k]["status"] == "cited" for k in
                            ("annual","quarter_previous","quarter_latest")))
        for k in ("annual","quarter_previous","quarter_latest"):
            require(roles["analyst"][k]["period"] == roles["challenger"][k]["period"])
    guard.review_boundary("review_log.json",log)
    return dict(d,reviewLoop=log)


def validate_issuers(d):
    from engine import publish
    log=d["reviewLoop"]
    notes=[{k:r[k] for k in FIELDS} for r in log["records"]]
    rebuilt=issuer_release(publish.reset_seed(d["resetAt"]),d["asOf"],notes,
                           log["materials"],log["receipt"])
    require(encode({k:v for k,v in d.items() if k not in ("stockCalls","valuationGaps")})==encode(rebuilt))
    validate_stock_calls(d)


STOCK_FIELDS = frozenset(("ticker rating reason edge risk counter trigger exit due revision currency "
                          "as_of low high stress_low methods sources confidence expectations stress "
                          "comparison wait change_reason checks").split())
STOCK_CHECKS = dict(named=True, anonymous=True, recognition="unrecognized",
                    reconciled=True, verified=True, release=True)
_IDENTIFIED_CHECKS = dict(STOCK_CHECKS, anonymous=False, recognition="identified_excluded")
_PRICE_DATES = frozenset(("referenceDate", "latestSession"))


def _price_reference(ticker, pair, day, currency=None):
    """Rebuild the five eligible earlier sessions using the listing's calendar."""
    require(type(pair) is dict and pair.keys()==_PRICE_DATES)
    require(type(ticker) is str and not ticker.endswith((".TW", ".TWO")))
    unit="CAD" if ticker.endswith((".TO", ".V")) else "USD"
    require(currency is None or currency==unit)
    reference=_statement_day(pair["referenceDate"])
    latest=_statement_day(pair["latestSession"])
    # Private receipts bind the exact timestamp. A public Toronto date can
    # describe a review before or after the regular close on a trading day.
    def session(end):
        return _statement_day(close_session(end.isoformat()+"T23:59:59Z",unit))
    require(reference<latest and (latest==session(day) or
            latest.isoformat()==close_session(day.isoformat()+"T12:00:00Z",unit)))
    for _ in range(5):
        latest=session(latest-timedelta(days=1))
        if latest<=reference:
            break
    require(latest==reference)


def validate_stock_calls(d):
    """Check a dated release against its recorded operating case, never a quote alone."""
    if "valuationGaps" in d:
        gaps=d["valuationGaps"]
        require(type(gaps) is dict and bool(gaps) and gaps.keys()<=set(d["reviewLoop"]["screened"]))
        require(not gaps.keys() & d.get("stockCalls",{}).keys())
        require(all(k in d["universe"] and v in ("closing_price","transaction","financials","verification")
                    for k,v in gaps.items()))
    if "stockCalls" not in d:
        return
    calls, log = d["stockCalls"], d["reviewLoop"]
    require(d.get("generation")==GENERATION and type(calls) is dict and calls)
    require(calls.keys() <= d["universe"].keys() and calls.keys() <= set(log["screened"]))
    _validate_call_fields(calls)
    for t,call in calls.items():
        as_of = date.fromisoformat(call["as_of"])
        # Older cases can remain in history through a later gap or reassessment.
        # A new case must pass this edition's operating and evidence checks.
        require(any(r["ticker"]==t and r["action"]==CASE_REVIEW and
                    when(r["reviewed"]).astimezone(TZ).date()<=as_of for r in log["records"]))
        if t in log["pending"] or t in log["gaps"] or log["materials"]["checks"].get(t)!="checked":
            require(as_of<=when(log["reviewed"]).astimezone(TZ).date())
            require(any(r["ticker"]==t and r["action"]==CASE_REVIEW and r["reviewed"]<log["reviewed"]
                        for r in log["records"]))


def _validate_call_fields(calls):
    """Apply the same release checks to both scheduled and individual stock calls."""
    require(type(calls) is dict and calls)
    today = datetime.now(TZ).date()
    text_keys = STOCK_FIELDS - {"checks","low","high","stress_low","methods","sources"}
    def text(value, *, optional=False):
        return type(value) is str and len(value)<=6000 and (optional or bool(value.strip()))
    def amount(value):
        return type(value) in (int,float) and 0 <= value <= float_info.max
    for t, call in calls.items():
        require(type(call) is dict and set(call) in (STOCK_FIELDS, STOCK_FIELDS | _PRICE_DATES))
        require(all(text(call[k], optional=k=="change_reason") for k in text_keys))
        require(call["ticker"]==t and call["rating"] in ("Buy","Watch","Skip"))
        require(call["risk"] in ("price","business","both","none"))
        require(call["confidence"] in ("High","Medium","Low") and call["currency"] in ("USD","CAD","TWD"))
        require(encode(call["checks"]) in (encode(STOCK_CHECKS), encode(_IDENTIFIED_CHECKS)))
        as_of, due = (date.fromisoformat(call[k]) for k in ("as_of","due"))
        require(as_of.isoformat()==call["as_of"] and due.isoformat()==call["due"] and as_of<=today and as_of<due)
        if "referenceDate" in call:
            _price_reference(t,{k:call[k] for k in _PRICE_DATES},as_of,call["currency"])
        methods, sources = call["methods"], call["sources"]
        require(type(methods) is list and len(methods)==2)
        for m in methods:
            require(type(m) is dict and set(m)=={"label","value","calculation"})
            require(text(m["label"]) and text(m["calculation"]) and amount(m["value"]) and m["value"]>0)
        require(len({m["label"].strip().casefold() for m in methods})==2)
        require(all(amount(call[k]) for k in ("low","high","stress_low")))
        require([call["low"],call["high"]]==sorted(m["value"] for m in methods)
                and call["stress_low"]<=call["low"])
        require(type(sources) is list and all(text(u) and u.startswith("https://") and
                (link_ok(u) or guard.research_link(u)) and urlsplit(u).path.strip("/") for u in sources))
        require(2<=len(set(sources))==len(sources))
    _inspect_snapshot(calls)


def validate(d):
    log = d["reviewLoop"]
    fresh = d.get("generation") == GENERATION
    if fresh:
        if log.get("scope") == "issuer":
            return validate_issuers(d)
        if log.get("scope") == "incremental":
            return validate_incremental(d)
        if d["asOf"] == d["resetAt"]:
            from engine import publish
            require(encode(d) == encode(publish.reset_seed(d["resetAt"])))
            return
        require(PROMPTS["version"] == 5 and log.get("materials", {}).get("version") == 3
                and log.get("prompt") == digest(PROMPTS))
        require(when(d["resetAt"]) <= when(log["previous"]))
        require(all(when(row["asOf"]) > when(d["resetAt"]) for row in d["runs"]))
        validate_baselines(d)
    version = log.get("materials",{}).get("version",1)
    if version == 3:
        require(set(log)==PUBLIC_REVIEW)
        if not fresh:
            require(log["prompt"] in (V3_PROMPT,digest(PROMPTS)))
    else:
        require(set(log)-{"closes","materials"} == (PUBLIC_REVIEW-{"closes","materials"})|{"candidates"})
        require(log["prompt"]==(V2_PROMPT if "materials" in log else LEGACY_PROMPT))
        guard.review_boundary("data.json",d)
    reviewed = reconciled(log)
    if "closes" in log:
        closes=log["closes"]
        require(set(closes)=={"requested","rows"} and type(closes["rows"]) is dict)
        require(closes["requested"]==sorted(t for t in reviewed if quote_request(d,t)))
        require(set(closes["rows"])<=set(closes["requested"]))
        for symbol,q in closes["rows"].items():
            validate_close(d,symbol,q)
    require(log["model"] == MODEL)
    require(when(log["reviewed"]) >= when(d["asOf"]))
    members = set(roster(d))
    require(log["versions"] == {t:digest(baseline(d,t)) for t in members})
    require(all(isinstance(log[k],list) for k in ("screened","pending","gaps","missing","new","records")))
    require(set(log["screened"]) == members and len(log["screened"]) == len(members))
    if "materials" in log:
        validate_materials(log,members,when(d["asOf"]).astimezone(TZ).date().isoformat())
    require(set(log["gaps"]) <= members and set(log["open"]) <= members and reviewed <= members)
    require(set(log["pending"]) <= reviewed and len(set(log["pending"])) == len(log["pending"]))
    if version==3:
        require(set(log["gaps"])<=set(log["pending"]))
    require(set(log["receipt"]) == {"analyst","challenger","reconcile","verify"})
    require(all(type(x) is int and x>=0 for x in log["receipt"].values()))
    require(type(log["verified"]) is int and log["verified"]>=0)
    require(log["receipt"]["challenger"]==len(members))
    require(log["receipt"]["reconcile"]>=log["verified"] and log["receipt"]["verify"]>=log["verified"])
    require(when(log["previous"]) < when(d["asOf"]))
    validate_history(d)
    require(set(log["missing"]) == set(next(x for x in d["sources"] if x["id"]=="news")["missedTickers"]))
    marks=log["marks"]
    require(set(marks)=={"date","previous","rows","status"} and marks["status"] in ("ok","partial","unavailable"))
    require(len(marks["rows"])==50 if marks["status"]=="ok" else len(marks["rows"])<50)
    if marks["rows"]:
        require(date.fromisoformat(marks["previous"]) < date.fromisoformat(marks["date"])
                <= when(d["asOf"]).astimezone(ZoneInfo("Asia/Taipei")).date())
    for t,q in marks["rows"].items():
        require(t.endswith(".TW") and t[:-3] in {r["code"] for r in d["outlooks"]["taiwan50"]["rows"]})
        require(set(q)=={"close","prior"} and all(type(v) in (int,float) and 0<v<10000000 for v in q.values()))
    for t,item in log.get("candidates",{}).items():
        require(set(item) in ({"reasons","reports","filings"},{"reasons","reports","filings","localQuote"}))
        require(set(item["reasons"]) <= {"Open review","Filing","News lead","Dated test","Due","Revised thesis","Price check","Issuer notice","Prior lead","Research lead","Business review"})
        require(set(item["reports"])<={e["id"] for e in d["events"] if t in e["tickers"]})
        if "localQuote" in item:
            q=item["localQuote"]
            require(q==dict(marks["rows"][q["symbol"]],symbol=q["symbol"],date=marks["date"],
                           priorDate=marks["previous"],currency="TWD"))
        for f in item["filings"]:
            require(set(f)=={"form","date","url"} and link_ok(f["url"]))
            require(f["url"].startswith(("https://www.sec.gov/Archives/","https://openapi.twse.com.tw/v1/opendata/")))

    require(set(log["new"]) <= {e["id"] for e in d["events"]})
    require(len(log["records"]) <= 400)
    seen = set()
    for x in log["records"]:
        require(set(x)==FIELDS|{"original","reviewed","firstSeen","key"})
        require(x["key"] == review_key(x) and x["key"] not in seen)
        seen.add(x["key"])
        require(when(x["firstSeen"]) <= when(x["reviewed"]) <= when(log["reviewed"]))
        check_row(x,when(x["reviewed"]).astimezone(TZ).date())
        if fresh:
            require(x["ticker"] in members and when(x["firstSeen"]) > when(d["resetAt"]))
            require(x["reviewed"] == log["reviewed"] or when(x["reviewed"]) <= when(d["asOf"]))
            require(x["original"]["decision"] == "Discovery")
        a = x["original"]
        require(set(a)=={"date","decision","prediction","test"})
        if fresh:
            _check_first_review(x, a)
        require(x["judgment"]=="Context" or not a["date"] or a["date"] < x["event"])
        if x["reviewed"]==log["reviewed"]:
            if version==3:
                require(x["ticker"] in reviewed and x["ticker"] not in log["pending"])
            if x["action"]==CASE_REVIEW:
                require(version==3 and log["materials"]["checks"][x["ticker"]]=="checked")
                require(x["publication"]<=when(d["asOf"]).astimezone(TZ).date().isoformat())
            require(record(d, {k:x[k] for k in FIELDS}, x["reviewed"])==x)
    require(log["verified"] == sum(x["reviewed"]==log["reviewed"] for x in log["records"]))
    if not fresh and fund.fresh(d):
        for t in set(d["fund"]["cases"])|set(d["fund"].get("coverage",{}).get("rows",{})):
            require(len(fund.scored(d,t,baseline(d,t),log["records"]))<=1)
    for t, key in log["open"].items():
        require(any(x["ticker"]==t and x["key"]==key and x["action"]=="Reopen" for x in log["records"]))
    validate_stock_calls(d)


SNAPSHOT_FIELDS = {"generation", "resetAt", "asOf", "runUrl", "runs", "sources", "indexScan", "baselines"}


def freeze(d):
    """The snapshot contains changing facts. Identities are rebuilt only from the clean roster."""
    guard.review_boundary("data.json", d)
    require(d.get("generation") == GENERATION and "reviewLoop" in d)
    snap = {k:d[k] for k in SNAPSHOT_FIELDS}
    if "retrieval" in d:
        snap["retrieval"] = d["retrieval"]
    if "valuationGaps" in d:
        validate_stock_calls(d)
        snap["valuationGaps"]=d["valuationGaps"]
    if "stockCalls" in d:
        validate(d)
        snap["stockCalls"] = d["stockCalls"]
    snap["result"] = digest(d)
    return snap, d["events"], d["reviewLoop"]


def validate_disclosure_coverage(row):
    require(type(row) is dict and set(row)=={"asOf","house","senate"} and type(row["asOf"]) is str)
    stamp=when(row["asOf"])
    require(stamp.strftime("%Y-%m-%dT%H:%M:%SZ")==row["asOf"] and stamp<=datetime.now(timezone.utc))
    require(all(type(row[k]) is int and 0<=row[k]<=10000 for k in ("house","senate")))


# Public statement observations only. Source links are reconstructed from checked coordinates.
_FLOW = {
    "revenue":("Revenues","SalesRevenueNet","Revenue excluding assessed tax","Revenue including assessed tax"),
    "operating_income":("OperatingIncomeLoss",), "net_income":("NetIncomeLoss",),
    "operating_cash_flow":("NetCashProvidedByUsedInOperatingActivities",),
    "capex":("PaymentsToAcquirePropertyPlantAndEquipment","PaymentsToAcquireProductiveAssets"),
    "diluted_eps":("EarningsPerShareDiluted",), "diluted_shares":("WeightedAverageNumberOfDilutedSharesOutstanding",)
}
_BALANCE = {"cash":("CashAndCashEquivalentsAtCarryingValue",), "debt":("Debt",),
            "long_term_debt":("LongTermDebt",), "shares":("CommonStockSharesOutstanding",)}
_LONG = ("LongTermDebtCurrent","LongTermDebtNoncurrent")
_DEBT_PARTS = {"long_term_debt":(_LONG,), "debt":(
    ("DebtCurrent","LongTermDebtNoncurrent"), ("ShortTermBorrowingsAndCurrentPortionOfLongTermDebt","LongTermDebtNoncurrent"),
    ("ShortTermBorrowings","LongTermDebt"), ("ShortTermBorrowings",*_LONG))}
_METRIC_FIELDS = frozenset("amount unit start end filed accession concept form".split())


def _statement_day(raw):
    require(type(raw) is str and date.fromisoformat(raw).isoformat()==raw)
    return date.fromisoformat(raw)


def _financial_rows(row, day, refs, *, study_accessions=None):
    groups=("annual","quarter","ttm","balance")
    require(type(row) is dict and set(row)=={"cik","cutoff","currency",*groups} and row["currency"]=="USD")
    cutoff=_statement_day(row["cutoff"])
    periods={}
    for group in groups:
        g=row[group]
        require(type(g) is dict and set(g)=={"period","metrics"} and type(g["metrics"]) is dict)
        periods[group]=_statement_day(g["period"])
    require(periods["annual"]<=periods["quarter"]==periods["balance"]==periods["ttm"]<=cutoff<day)
    known={}
    for key in ("annual","quarter_latest","quarter_previous"):
        ref=refs.get(key,{})
        match=re.search(r"/edgar/data/[0-9]+/([0-9]{18})/",ref.get("url",""),re.I)
        if match:known[match[1]]=(ref["date"],ref["period"])
    filings,observations={},{}

    def line(x,component):
        require(type(x) is dict and set(x)==_METRIC_FIELDS|{"operation" if component else "components"}
                and all(type(x[k]) is str for k in _METRIC_FIELDS))
        require(re.fullmatch(r"-?(?:0|[1-9][0-9]{0,24})(?:\.[0-9]{1,15})?",x["amount"]))
        amount=Decimal(x["amount"])
        require(x["unit"]==unit and (not point or amount>=0) and (unit!="shares" or amount>0))
        end,filed=_statement_day(x["end"]),_statement_day(x["filed"])
        require(end<=filed<=cutoff and x["form"] in ("10-K","10-Q","10-K/A","10-Q/A"))
        accession=x["accession"]
        require(re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",accession) and
                int(accession[:10]) and accession[11:13]==x["filed"][2:4] and int(accession[-6:]))
        version=accession.replace("-","")
        if int(accession[:10])!=row["cik"]:
            # A filing agent may own the accession prefix. Only individually approved
            # studies bind the exact EDGAR issuer path and version via _study_filings.
            require(study_accessions and version in study_accessions.values() and version in known)
            reported=known[version][1]
            comparative=(component and group=="ttm" and x["operation"]=="subtract"
                         and version==study_accessions["quarter_latest"]
                         and reported==row["quarter"]["period"])
            require(x["end"]==reported or comparative)
            require(x["form"].startswith("10-K" if version==study_accessions["annual"] else "10-Q"))
        if version in known:
            published,period=known[version]
            require(x["filed"]==published and x["end"]<=period)
        signature=(filed,x["form"])
        require(filings.setdefault(accession,signature)==signature)
        if component or not x["components"]:
            key=(x["concept"],x["start"],end)
            require(observations.setdefault(key,(amount,accession))==(amount,accession))
        if point:
            require(x["start"]=="" and end==periods[group])
            return 0
        span=(end-_statement_day(x["start"])).days+1
        for i,(lo,hi) in enumerate(((77,105),(168,196),(259,287),(350,378)),1):
            if lo<=span<=hi:return i
        raise ValueError("Unmatched statement interval")

    for group in groups:
        point=group=="balance"
        concepts=_BALANCE if point else _FLOW
        values=row[group]["metrics"]
        require(values.keys()<=concepts.keys())
        starts=set()
        for name,x in values.items():
            unit="shares" if name in ("shares","diluted_shares") else "USD/shares" if name=="diluted_eps" else "USD"
            require(line(x,False)==(0 if point else 1 if group=="quarter" else 4))
            starts.add(x["start"])
            require(len(starts)==1)
            require(x["end"]==row[group]["period"] and (group!="annual" or x["form"].startswith("10-K")))
            parts=x["components"]
            require(type(parts) is list and len(parts)<=3)
            if group=="ttm":
                require(bool(parts)==(periods["ttm"]!=periods["annual"]))
                base=row["annual"]["metrics"].get(name)
                if not parts and base:require(x==base)
            if not (point and parts):
                require(x["concept"] in {"us-gaap:"+c for c in concepts[name]})
            if not parts:continue
            lengths=[line(p,True) for p in parts]
            ops=[p["operation"] for p in parts]
            last=max(parts,key=lambda p:(p["filed"],p["end"],p["accession"]))
            require(all(x[k]==last[k] for k in ("accession","filed","form")))
            if point:
                require(x["concept"]=="derived:debt" and ops==["add"]*len(parts)
                        and all(p["accession"]==x["accession"] for p in parts)
                        and tuple(p["concept"] for p in parts) in
                        [tuple("us-gaap:"+tag for tag in tags) for tags in _DEBT_PARTS.get(name,())])
            else:
                require(name not in ("diluted_eps","diluted_shares") and all(p["concept"]==x["concept"] for p in parts))
                if group=="quarter":
                    require(ops==["add","subtract"] and lengths[0]==lengths[1]+1 and parts[0]["start"]==parts[1]["start"])
                else:
                    require(group=="ttm" and ops==["add","add","subtract"] and lengths[0]==4
                            and lengths[1]==lengths[2]<4 and parts[0]["form"].startswith("10-K")
                            and parts[0]["end"]==row["annual"]["period"] and parts[0]["start"]==parts[2]["start"]
                            and (_statement_day(parts[1]["start"])-periods["annual"]).days==1
                            and (periods[group]-_statement_day(parts[2]["end"])).days in (364,365,366,371))
                    if base:require(all(parts[0][k]==base[k] for k in _METRIC_FIELDS))
                require(parts[-2]["end"]==x["end"] and (_statement_day(x["start"])-_statement_day(parts[-1]["end"])).days==1)
            with localcontext() as context:
                context.prec=50
                require(Decimal(x["amount"])==sum(Decimal(p["amount"])*(1 if p["operation"]=="add" else -1) for p in parts))


def validate_financial_metrics(d, metrics):
    """Validate optional display data separately from the original research receipt."""
    calls=d.get("stockCalls",{})
    require(type(metrics) is dict and metrics.keys()<=calls.keys() & set(d["reviewLoop"]["screened"]))
    day=when(d["asOf"]).astimezone(TZ).date()
    for t,row in metrics.items():
        ciks={x["cik"] for x in d["indexScan"]["rows"] if t in x["tickers"]}
        if t in d["notebook"]:ciks.add(d["notebook"][t]["cik"])
        require(type(row) is dict and calls[t]["currency"]=="USD" and type(row.get("cik")) is int
                and 0<row["cik"]<10**10 and ciks=={row["cik"]})
        refs=d["reviewLoop"].get("materials",{}).get("rows",{}).get(t,{}).get("analyst",{})
        _financial_rows(row,day,refs)
    _inspect_snapshot(metrics)


STUDY_DIGEST = 73623752168892910729149637617393452654603485686656114119739795627917275919382


def _study_filings(refs, cik, day):
    """A missing display panel never substitutes for a checked filing."""
    accessions={}
    for slot in ("annual","quarter_latest","quarter_previous"):
        ref=refs.get(slot)
        require(type(ref) is dict and set(ref)=={"date","period","url","locator","status"}
                and ref["status"]=="cited" and type(ref["locator"]) is str and ref["locator"].strip())
        require(_statement_day(ref["period"])<=_statement_day(ref["date"])<=day)
        require(type(ref["url"]) is str and link_ok(ref["url"]))
        url=urlsplit(ref["url"])
        require(url.netloc=="www.sec.gov" and not url.query)
        match=re.fullmatch(rf"/Archives/edgar/data/{cik}/([0-9]{{18}})/[A-Za-z0-9][A-Za-z0-9_.-]*",url.path)
        require(match and match[1][10:12]==ref["date"][2:4])
        accessions[slot]=match[1]
    latest=refs["quarter_latest"]["period"]
    require(refs["quarter_previous"]["period"]<latest and refs["annual"]["period"]<=latest)
    # Even when the year and Q4 end together, keep the separate quarterly evidence.
    require(len({refs[k]["url"] for k in accessions})==3)
    return accessions


def _study_statements(row, day, refs, accessions):
    _financial_rows(row,day,refs,study_accessions=accessions)
    annual=row["annual"]["metrics"].get("revenue")
    quarter=row["quarter"]["metrics"].get("revenue")
    require(annual and quarter and row["annual"]["period"]==refs["annual"]["period"]
            and row["quarter"]["period"]==refs["quarter_latest"]["period"]
            and annual["accession"].replace("-","")==accessions["annual"])
    if quarter["accession"].replace("-","")==accessions["quarter_latest"]:
        return
    # SEC Company Facts may tag Q4 in the checked 10-K instead of the Q4 exhibit.
    # Accept only the exact year-end accession, period and verified Q3 boundary.
    require(quarter["accession"]==annual["accession"] and quarter["end"]==annual["end"]
            and _statement_day(quarter["start"])==_statement_day(refs["quarter_previous"]["period"])+timedelta(days=1))
    if quarter["components"]:
        year,ytd=quarter["components"]
        require(all(year[k]==annual[k] for k in _METRIC_FIELDS)
                and ytd["accession"].replace("-","")==accessions["quarter_previous"])


_PROFILE_TEXT = frozenset("name layer venue symbol role proof gap test blocker holdReason".split())
_PROFILE_FIELDS = _PROFILE_TEXT | {
    "ticker","stage","documents","asOf","cik","readingVerified","scenario","sources",
    "workingCase","periodReview","reviewPath","priceReference","conditionalRating","targetBasis"}


def _profile_prose(text, minimum=1):
    require(type(text) is str and minimum<=len(text.strip()) and len(text)<=550 and
            not guard.URL.search(text) and not re.search(r"(?i)//|\bmailto:|\b[a-z0-9-]+[.][a-z]{2,}\b",text))


def _conditional_prose(text, *, valuation=False, label=False):
    _profile_prose(text,2 if label else 10)
    require(not label or len(text)<=90)
    require(not re.search(r"(?im)\b(?:DATED\s+VERIFIED|NASDAQ-UTP|NYSE-CLOSE|DIRECT-UNAVAILABLE|"
                          r"sources_checked|reported_id)\b|^\s*(?:VERIFIED|PRIVATE|CONFIDENTIAL)\b",text))
    # Targets appear in the checked numeric fields. Keep quotes out of the commentary.
    require(not re.search(r"(?i)\b(?:price target|target price|(?:share|stock|market|closing) price|"
                          r"close[ds]?|quote|target|price)\b\s*(?:(?:is|was|of|at|:|=)\s*)?"
                          r"(?:(?:USD|CAD|TWD|NT|US|C)\s*)?[$₩€£]?\s*\d",text))
    if valuation:
        require(not re.search(r"(?i)[\x00-\x1f\x7f]|<[/!a-z][^>]*>|\b(?:stock\s*analysis|chart\s*exchange|"
                              r"market\s*screener|trading\s*view|bloomberg|yahoo\s*finance|morningstar|"
                              r"reuters|factset|google\s*finance|blind|anonymous|identified excluded|"
                              r"excluded\s+estimates?|workers?|receipt|(?<!\bcustomer )receipts|"
                              r"(?:implied|expected|potential)\s+(?:gain|loss|upside|downside)|"
                              r"private (?:reference|quote|price)|(?:implied|price|total|expected) returns?)\b|"
                              r"\b(?:last\s+trade|trades?|trading|closed?|quote|price)\s+"
                              r"(?:(?:is|was|of|at|near|about|around|approximately)\s+){0,2}"
                              r"(?:(?:USD|CAD|TWD|NT|US|C)\s*)?[$₩€£]?\s*\d|"
                              r"\b(?:upside|downside|return)\s*(?:of|is|:|=)?\s*[+-]?\d+(?:\.\d+)?\s*%|"
                              r"\d\s*%\s*(?:potential\s+)?(?:upside|downside|returns?)\b|"
                              r"(?:[$₩€£]|(?:USD|TWD|CAD)\s*)\d[\d.,]*\s*(?:per|/)\s*(?:ADS|share|unit)\b",
                              text.replace("_"," ")))


def _conditional_valuation(t, model):
    """Check the two base methods and a separate downside against the public inputs."""
    require(type(model) is dict and set(model)=={
        "currency","target","low","high","bear","weight","first","second","stress","blend","downside"})
    currency="TWD" if t.endswith((".TW",".TWO")) else "CAD" if t.endswith((".TO",".V")) else "USD"
    weight=model["weight"]
    require(model["currency"]==currency and type(weight) is int and 50<=weight<=90)
    for key in ("blend","downside"):
        _conditional_prose(model[key],valuation=True)

    def number(value):
        require(type(value) in (int,float) and abs(value)<=float_info.max)
        # Preserve the JSON decimal through division, including repeating fractions.
        return Fraction(str(value))

    def method(row):
        require(type(row) is dict and set(row)=={"label","driver","multiple","claims","shares"})
        _conditional_prose(row["label"],valuation=True,label=True)
        driver,multiple,claims,shares=(number(row[k]) for k in ("driver","multiple","claims","shares"))
        require(multiple>0 and shares>0 and (driver>=0 or multiple==1))
        return max(0,driver*multiple-claims)/shares

    first,second,stress=(method(model[k]) for k in ("first","second","stress"))
    require(model["first"]["shares"]==model["second"]["shares"])
    require(len({" ".join(model[k]["label"].casefold().split()) for k in ("first","second")})==2)
    target=(first*weight+second*(100-weight))/100
    # All outputs are nonnegative. Round once, half up, after the base-only blend.
    for key,value in (("low",min(first,second)),("high",max(first,second)),
                      ("target",target),("bear",stress)):
        require(number(model[key])*100==int(value*100+Fraction(1,2)))
    require(0<=model["bear"]<model["target"])


def _conditional_rating(t, profile, day):
    """Validate the public assumption separately from a released stock call."""
    row=profile["conditionalRating"]
    require(type(t) is str and t and profile["stage"]=="pending" and profile.get("readingVerified") is True)
    fields={"rating","basis","assumption","reason","trigger","asOf","priceDate","independent"}
    require(type(row) is dict and set(row) in (fields,fields|{"valuation"},fields|{"valuation","due"}))
    if "due" in row:
        require(_statement_day(row["due"])>day)
    require(row["independent"] is True and row["rating"] in ("Buy","Watch","Skip")
            and row["basis"] in ("Conservative","Most likely"))
    require(row["asOf"]==profile.get("asOf")==day.isoformat())
    price_day=_statement_day(row["priceDate"])
    require(0<=(day-price_day).days<=10 and price_day.weekday()<5)
    if "priceReference" in profile:
        require(row["priceDate"]==profile["priceReference"]["referenceDate"])
    elif not t.endswith((".TW",".TWO")):
        unit="CAD" if t.endswith((".TO",".V")) else "USD"
        # Before today's close the last completed regular session can be yesterday's.
        # The private comparison is checked against the exact cutoff, including half days.
        sessions={close_session(day.isoformat()+at,unit) for at in ("T12:00:00Z","T23:59:59Z")}
        require(row["priceDate"] in sessions)
    if "valuation" in row:
        require(row["basis"]=="Most likely")
        _conditional_valuation(t,row["valuation"])
    for key in ("assumption","reason","trigger"):
        _conditional_prose(row[key],valuation="valuation" in row)


def _study_profile(t, profile, day):
    """Keep private records out of the profile, including profiles without a call."""
    require(profile.keys()<=_PROFILE_FIELDS)
    code, venues = _listing_market(t)
    require(profile.get("symbol")==code and type(profile.get("venue")) is str
            and profile["venue"].upper() in venues)
    require(all(type(profile[k]) is str for k in profile.keys() & _PROFILE_TEXT))
    if "cik" in profile:
        require(type(profile["cik"]) is int and 0<profile["cik"]<10**10)
    if "readingVerified" in profile:
        require(type(profile["readingVerified"]) is bool)
    if "scenario" in profile:
        scenario=profile["scenario"]
        require(type(scenario) is dict and set(scenario)=={"question","base","upside","downside"}
                and all(type(v) is str for v in scenario.values()))
    if "sources" in profile:
        require(type(profile["sources"]) is list)
        for source in profile["sources"]:
            require(type(source) is dict and set(source)=={"label","url"} and
                    all(type(v) is str for v in source.values()))
    require(profile["documents"].keys()<=set(BUSINESS_DOCS))
    for ref in profile["documents"].values():
        require(type(ref) is dict and set(ref)=={"date","period","url","locator","status"}
                and all(type(v) is str for v in ref.values()))
    for key,fields in (("workingCase",{"assumption","effect"}),("periodReview",{"heading","detail"})):
        if key not in profile:
            continue
        item=profile[key]
        require(type(item) is dict and set(item)==fields)
        for text in item.values():
            _profile_prose(text)
    if "reviewPath" in profile:
        require(profile["reviewPath"]=="identified_excluded")
    if "priceReference" in profile:
        require(not t.endswith((".TW",".TWO")))
        _price_reference(t,profile["priceReference"],day)
    if "conditionalRating" in profile:
        _conditional_rating(t,profile,day)
    if "targetBasis" in profile:
        # A cash distribution and a continuing share are a combined value per original share.
        require(profile["targetBasis"]=="cash_and_stock" and
                "valuation" in profile.get("conditionalRating",{}))


def forecast_key(ticker, decision):
    """Bind the text to one exact public release, including methods and timing."""
    return str(int(digest([ticker,decision]),16))


# Each Taiwan report pair is scoped to its ordinary share and fiscal period.
# All other forecast notes retain the SEC filing checks.
_HIWIN_REPORTS = {
    "annual": ("2025-12-31", "https://www.hiwin.tw/uploadfiles/file/finance_report/202504_2049_A02_cht.pdf"),
    "quarter_latest": ("2026-09-30", "https://www.hiwin.tw/uploadfiles/file/finance_report/202603_2049_A02_cht.pdf"),
}
_TAIWAN_FORECASTS = {
    "2049.TW": _HIWIN_REPORTS,
    "2454.TW": {
        "annual": ("2025-12-31", "https://www.mediatek.com/hubfs/MediaTek%20Assets/Pdfs/Financial%20Reports/2025/%E7%AC%AC4%E5%AD%A3%20%E5%90%88%E4%BD%B5%E8%B2%A1%E5%8B%99%E5%A0%B1%E5%91%8A.pdf"),
        "quarter_latest": ("2026-09-30", "https://www.mediatek.com/hubfs/MediaTek-Assets/Pdfs/Financial%20Reports/2026/%E7%AC%AC3%E5%AD%A3%20%E5%90%88%E4%BD%B5%E8%B2%A1%E5%8B%99%E5%A0%B1%E5%91%8A.pdf"),
    },
}


def _taiwan_forecast(t, profile, decision, cited):
    require(t in _TAIWAN_FORECASTS and profile.get("ticker")==t and profile.get("venue")=="TWSE"
            and profile.get("symbol")==t.split(".")[0] and "cik" not in profile
            and profile.get("readingVerified") is True and profile.get("stage")=="pending"
            and decision and decision==profile.get("conditionalRating")
            and decision.get("independent") is True and decision.get("basis")=="Most likely"
            and decision.get("valuation",{}).get("currency")=="TWD")
    require(cited=={url for period,url in _TAIWAN_FORECASTS[t].values()})
    for k,(period,url) in _TAIWAN_FORECASTS[t].items():
        ref=profile["documents"].get(k,{})
        require(ref.get("period")==period and ref.get("url")==url and ref.get("status")=="cited"
                and period<=ref.get("date","")<=decision["priceDate"] and link_ok(url))


# Additional home listings. Each valuation is tied to the two approved reports.
# Check the previous interim as well so a later release cannot change the series.
_REGIONAL_STUDIES = {
    "NEO.TO": {
        "documents": {
            "annual": [
                "2025-12-31",
                "2026-03-19",
                42334072901827609578572327835935475572083933959681119662874335299355514356976
            ],
            "quarter_latest": [
                "2026-09-30",
                "2026-11-09",
                101126829970586453358531437108298844689581683180951163839750782768822440866597
            ],
            "quarter_previous": [
                "2026-06-30",
                "2026-08-11",
                4325977478388919634885161193655198505120996348141419397588560151457373149228
            ]
        },
        "venue": "TSX",
        "symbol": "NEO",
        "currency": "CAD"
    },
    "2308.TW": {
        "documents": {
            "annual": [
                "2025-12-31",
                "2026-02-25",
                94952847113192483611707555333045183679804070856484000159692048123998571598528
            ],
            "quarter_latest": [
                "2026-09-30",
                "2026-10-29",
                84262648222929800718021336078078754259370870875569617023635572798782191670653
            ],
            "quarter_previous": [
                "2026-06-30",
                "2026-07-29",
                17665909741599019131787173060109102017784595239051134428508355743721399455720
            ]
        },
        "venue": "TWSE",
        "symbol": "2308",
        "currency": "TWD"
    },
    "HPS.A.TO": {
        "documents": {
            "annual": [
                "2025-12-31",
                "2026-03-20",
                38252549716403120764098363170315246555172910623706935173911066849599029322601
            ],
            "quarter_latest": [
                "2026-09-26",
                "2026-10-29",
                31199544892236090523533886464893142464730136551607995756817666324543576934240
            ],
            "quarter_previous": [
                "2026-06-27",
                "2026-07-30",
                59780346405517506655889173011293238657592886593619955550614630811856461380749
            ]
        },
        "venue": "TSX",
        "symbol": "HPS.A",
        "currency": "CAD"
    }
}


def _regional_forecast(t,profile,decision,cited):
    item=_REGIONAL_STUDIES[t]
    require(profile.get("ticker")==t and profile.get("symbol")==item["symbol"]
            and profile.get("venue")==item["venue"] and "cik" not in profile
            and profile.get("readingVerified") is True and profile.get("stage")=="pending"
            and decision and decision==profile.get("conditionalRating")
            and decision.get("independent") is True and decision.get("basis")=="Most likely"
            and decision.get("valuation",{}).get("currency")==item["currency"])
    refs=item["documents"]
    require(len(cited)==2 and {int.from_bytes(hashlib.sha256(u.encode()).digest(),"big") for u in cited}==
            {refs[k][2] for k in ("annual","quarter_latest")})
    for key,(period,day,pin) in refs.items():
        row=profile["documents"].get(key,{})
        url=row.get("url","")
        require(int.from_bytes(hashlib.sha256(url.encode()).digest(),"big")==pin and row.get("status")=="cited" and row.get("period")==period
                and row.get("date")==day and row.get("url")==url and row.get("locator","").strip()
                and period<=day<=decision["priceDate"] and url.startswith("https://") and guard.research_link(url))


def _forecast_explanations(d, studies):
    """Allow only curated, issuer-specific explanations of released decisions."""
    notes=studies["explanations"]
    profiles=studies["profiles"]
    calls=studies["stockCalls"]
    pending={t:p["conditionalRating"] for t,p in profiles.items() if "conditionalRating" in p}
    require(type(notes) is dict and (calls.keys() | pending.keys()) <= notes.keys())
    for t,note in notes.items():
        require(type(t) is str and type(note) is dict and set(note)=={
            "ticker","asOf","kind","rating","decisionRef","focus","reported","baseline",
            "horizon","drivers","costs","valuation","check","sources"})
        require(note["ticker"]==t and note["kind"]==("conditional" if t in pending else "verified"))
        require(note["rating"] in ("Buy","Watch","Skip") and type(note["decisionRef"]) is str
                and re.fullmatch(r"[0-9]{1,29}",note["decisionRef"]))
        _listing_market(t)
        require(_statement_day(note["asOf"])<=_statement_day(studies["asOf"]))
        for k in ("focus","reported","baseline","horizon","costs","valuation","check"):
            _conditional_prose(note[k],valuation=True,label=k in ("baseline","horizon"))
        require(note["baseline"]!=note["horizon"])
        rows=note["drivers"]
        require(type(rows) is list and 1<=len(rows)<=5)
        for row in rows:
            require(type(row) is dict and set(row)=={"label","start","end","why"})
            for key in row:
                _conditional_prose(row[key],valuation=True,label=key!="why")
        require(len({row["label"].strip().casefold() for row in rows})==len(rows))
        sources=note["sources"]
        require(type(sources) is list and 1<=len(sources)<=5)
        for item in sources:
            require(type(item) is dict and set(item)=={"label","url"})
            _conditional_prose(item["label"],valuation=True,label=True)
            url=item["url"]
            require(type(url) is str)
            if t in _TAIWAN_FORECASTS or t in _REGIONAL_STUDIES:
                continue  # The complete pair is checked below.
            root="https://www.sec.gov/Archives/edgar/data/"
            require(url.startswith(root) and link_ok(url) and re.fullmatch(
                r"[0-9]{1,10}/[0-9]{18}/[a-zA-Z0-9_.-]+",url[len(root):]))
        cited={item["url"] for item in sources}
        require(len(cited)==len(sources))
        if t in _TAIWAN_FORECASTS:
            _taiwan_forecast(t,profiles.get(t,{}),pending.get(t),cited)
        if t in _REGIONAL_STUDIES:
            _regional_forecast(t,profiles.get(t,{}),pending.get(t),cited)
        if t in profiles:
            profile=profiles[t]
            decision=calls.get(t) or pending.get(t)
            require(decision and note["decisionRef"]==forecast_key(t,decision))
            approved={item["url"] for item in profile["documents"].values()}
            approved.update(item["url"] for item in profile.get("sources",[]))
            if t in _TAIWAN_FORECASTS or t in _REGIONAL_STUDIES:
                cik=None
            else:
                require("cik" in profile)
                cik=profile["cik"]
        else:
            # A later scheduled call can replace one original decision independently.
            # Preserve its signed history but never display stale text with a new call.
            decision=d.get("stockCalls",{}).get(t)
            cik=(d.get("notebook",{}).get(t,{}).get("cik") or
                 d.get("financialMetrics",{}).get(t,{}).get("cik"))
            require(decision or t in d.get("universe",{}) or cik)
            if not decision or note["decisionRef"]!=forecast_key(t,decision):
                continue
            approved=set()
        require(note["rating"]==decision["rating"] and note["asOf"]==decision.get("as_of",decision.get("asOf")))
        approved.update(decision.get("sources",[]))
        require(cited<=approved)
        if cik is not None:
            require(all(url.split("/")[6]==str(cik) for url in cited))


def visible_forecasts(d, studies):
    """Never place a historical explanation on a revised decision, even on the same date."""
    current={}
    for t,note in studies["explanations"].items():
        if t in studies["profiles"]:
            if t in d.get("stockCalls",{}):
                continue
            decision=studies["stockCalls"].get(t) or studies["profiles"][t].get("conditionalRating")
        else:
            decision=d.get("stockCalls",{}).get(t)
        if decision and note["decisionRef"]==forecast_key(t,decision):
            current[t]={k:v for k,v in note.items() if k!="decisionRef"}
    return current


def _reading_guide(studies):
    """One reviewed set of summaries and listing matches, separate from holdings."""
    notes,profiles=studies["explanations"],studies["profiles"]
    briefs,scope=studies["briefs"],studies["fundScope"]
    require(type(briefs) is dict and type(scope) is dict and
            briefs.keys()==scope.keys()==(profiles.keys()|notes.keys()))
    for t,brief in briefs.items():
        require(type(brief) is dict and set(brief)=={"caseRef","business","thesis","entry","risk"})
        # The investor summary and the longer explanation must change together.
        source=notes[t] if t in notes else profiles[t]
        require(brief["caseRef"]==forecast_key(t,source))
        for k in ("business","thesis","entry","risk"):
            _conditional_prose(brief[k],valuation=True)
            require(20<=len(brief[k])<=220 and not re.search(r"[:;<>]",brief[k]))
        mapping=scope[t]
        require(type(mapping) is dict and set(mapping)=={"first","link","gap"})
        require(type(mapping["link"]) is bool and (not mapping["link"] or re.fullmatch("[A-Z]{1,6}",t)))
        reason=mapping["gap"]
        if mapping["first"] is None:
            require(reason in ("unmatched","local","unseasoned") and not mapping["link"])
        else:
            _fund_quarter(mapping["first"])
            require(reason in ("","changed","adr","new"))
            require(not t.endswith((".TW",".TWO",".TO",".V")))


def visible_briefs(d,studies,forecasts):
    """A same-day revision also retires the short explanation of the old call."""
    result={}
    for t,brief in studies.get("briefs",{}).items():
        open_item=(t in studies["profiles"] and t not in studies["explanations"]
                   and t not in d.get("stockCalls",{}))
        if t in forecasts or open_item:
            result[t]={k:v for k,v in brief.items() if k!="caseRef"}
    return result


_DECISION_TEXT = ("expectation","evidence","signal","limit","payoff")
_DECISION_FIELDS = {"basisRef","view","driver",*_DECISION_TEXT}
# Keep operating figures and business verbs such as "customers buy" or "watch
# renewals". Only the released decision itself can carry a recommendation.
_DECISION_DISCLOSURE = re.compile(
    r"\b(?:verified|conditional|strong|a)\s+(?:buy|watch|skip|sell|hold)\b|"
    r"\b(?:recommend(?:s|ed|ation)?|(?:up|down)graded?|rated?|rating|call|scout)"
    r"(?:\s+[\w-]+){0,4}\s+(?:buy|watch|skip|sell|hold)\b|"
    r"\b(?:buy|watch|skip|sell|hold)\s+(?:now|rating|recommendation|(?:this|these|the)\s+(?:stock|shares?))\b|"
    r"\b(?:buy|sell)\s+(?:up to|at|under|below|above|over|near)\s*[$₩€£]?\s*\d|"
    r"\b(?:quotes?|quoted|reference|shares?|stock|traded|trades?|changed hands|close[ds]?|price)\s+"
    r"(?:(?:at|is|was|were|are|around|near|about|for|of|last|worth|stood|now|costs?|came|in|hit)\s+){1,4}"
    r"(?:(?:USD|CAD|TWD|NT|US|C)\s*)?[$₩€£]?\s*\d|"
    r"\b(?:quoted|reference)\s*(?:(?:USD|CAD|TWD|NT|US|C)\s*)?[$₩€£]?\s*\d|"
    r"\b(?:returns?|returned|upside|downside)\s+(?:(?:is|was|were|of|about|around|near|roughly)\s+){0,3}"
    r"[+-]?\d+(?:\.\d+)?\s*(?:%|percent)|"
    r"\d\s*(?:%|percent)\s*(?:(?:annual(?:ized)?|potential|projected)\s+)?"
    r"(?:upside|downside|returns?|(?:gain|loss) on (?:shares?|stock))\b|"
    r"\b(?:confidential|packets?|(?:private|internal|unpublished) (?:reviews?|notes?|records?|research|holdings?|drafts?))\b",
    re.I)


def _decision_test_matches(t, row, studies):
    """A driver belongs to one dated explanation and its exact reading guide."""
    if type(row) is not dict or set(row)!=_DECISION_FIELDS:
        return False
    note=studies["explanations"].get(t)
    source=note or studies["profiles"].get(t)
    brief=studies["briefs"].get(t)
    if not source or source.get("ticker")!=t or not brief or row["basisRef"]!=forecast_key(t,[source,brief]):
        return False
    if note:
        return (row["view"] in ("implied","model") and type(row["driver"]) is int
                and 0<=row["driver"]<len(note["drivers"]))
    return (row["view"]=="gap" and row["driver"] is None and source.get("stage")=="pending"
            and "conditionalRating" not in source and t not in studies["stockCalls"])


def _decision_prose(text,limit):
    """Apply the same plain-text and disclosure checks to all decision commentary."""
    require(type(text) is str and 12<=len(text)<=limit and text.strip()==text and text.isprintable())
    line=normalize("NFKC",text).replace("−","-")
    # Some filler characters and variation selectors are printable to Python.
    require(not re.search(r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\ufe00-\ufe0f\U000e0100-\U000e01ef]",line))
    _conditional_prose(line,valuation=True)
    require(not re.search(r"[:;<>\\`]|^#{1,6}\s|\]\s*[(\[]|\*.*\*|_.*_|~~|%[0-9a-fA-F]{2}",line)
            and not _DECISION_DISCLOSURE.search(line.replace("_"," ")))
    return line


def _decision_tests(studies):
    """These answers explain an existing decision. They cannot issue a new call."""
    rows=studies["decisionTests"]
    require(type(rows) is dict and rows.keys()==studies["briefs"].keys())
    seen=set()
    for t,row in rows.items():
        require(_decision_test_matches(t,row,studies))
        for k in _DECISION_TEXT:
            line=_decision_prose(row[k],240)
            key=" ".join(line.casefold().split())
            require(key not in seen)
            seen.add(key)
        if row["view"]=="gap":
            require(not any(c.isdigit() for c in row["payoff"]))


def visible_decision_tests(d,studies,forecasts,briefs):
    """Drop superseded tests with their summaries, including newly rated gaps."""
    current={}
    for t,row in studies.get("decisionTests",{}).items():
        if t not in briefs or not _decision_test_matches(t,row,studies):
            continue
        if row["view"]=="gap":
            if t in forecasts or t in d.get("stockCalls",{}):
                continue
        elif t not in forecasts:
            continue
        current[t]={k:row[k] for k in ("view","driver",*_DECISION_TEXT)}
    return current


_REVIEW_TEXT=("reason","entry","risk")
_REVIEW_FIELDS={"reviewRef","asOf","priceDate","previous","rating",*_REVIEW_TEXT}


def _rating_review_matches(t,row,studies):
    note=studies["explanations"].get(t)
    brief=studies["briefs"].get(t)
    tests=studies["decisionTests"].get(t)
    return (type(row) is dict and _REVIEW_FIELDS <= row.keys() <= _REVIEW_FIELDS | {"observed","earlierReview"} and note and brief and tests
            and note["ticker"]==t and row["previous"]==note["rating"]
            and row["rating"] in ("Buy","Watch","Skip")
            and row["reviewRef"]==forecast_key(t,[note,brief,tests]))


def _rating_reviews(studies):
    """Validate every original case, including any later superseded by the scan."""
    reviews=studies["ratingReviews"]
    require(type(reviews) is dict and reviews.keys()==studies["explanations"].keys())
    last=_statement_day(studies["asOf"])
    for t,row in reviews.items():
        require(_rating_review_matches(t,row,studies))
        model_day=_statement_day(studies["explanations"][t]["asOf"])
        require(_statement_day(row["priceDate"])<=model_day<=_statement_day(row["asOf"])<=last)
        profile=studies["profiles"].get(t,{})
        original=studies["stockCalls"].get(t) or profile.get("conditionalRating") or {}
        require(original.get("priceDate",original.get("referenceDate",row["priceDate"]))==row["priceDate"])
        if "earlierReview" in row:
            require(t in studies["stockCalls"])
            earlier=_statement_day(row["earlierReview"])
            require(model_day < earlier < min(_statement_day(original["due"]),model_day+timedelta(days=90)))
        for k in _REVIEW_TEXT:
            _decision_prose(row[k],220)
        if "observed" in row:
            item=row["observed"]
            require(type(item) is dict and set(item)=={"asOf","text","source","publisher"})
            require(_statement_day(item["asOf"])<=_statement_day(studies["explanations"][t]["asOf"]))
            require(type(item["publisher"]) is str and
                    re.fullmatch(r"[A-Za-z0-9][A-Za-z .&'’0-9-]{1,39}",item["publisher"]))
            require(guard.rating_citation(item["source"]))
            _decision_prose(item["text"],180)


def visible_rating_reviews(studies,forecasts,briefs,tests):
    """Show a review only alongside all three parts of its approved basis."""
    return {t:{k:v for k,v in row.items() if k!="reviewRef"}
            for t,row in studies.get("ratingReviews",{}).items()
            if t in forecasts and t in briefs and t in tests and _rating_review_matches(t,row,studies)}


_STORY_FIELDS={"basisRef","basis","asOf","source","story","hinge","status"}


def _story_matches(t,row,studies):
    if type(row) is not dict or set(row)!=_STORY_FIELDS:
        return False
    basis=[studies["briefs"].get(t),studies["decisionTests"].get(t),studies["ratingReviews"].get(t)]
    link=[row[k] for k in ("asOf","source","basis","status","story","hinge")]
    return bool(basis[0] and basis[1] and row["basisRef"]==forecast_key(t,[*basis,link]))


def _market_narratives(studies):
    """Context for the reader only. Bind it to the original test and any independent decision."""
    rows=studies["marketNarratives"]
    require(type(rows) is dict and rows.keys()==studies["briefs"].keys())
    last=_statement_day(studies["asOf"])
    seen=set()
    for t,row in rows.items():
        require(_story_matches(t,row,studies))
        day=_statement_day(row["asOf"])
        require(day<=last and row["basis"] in ("call","filing","issuer","outside"))
        require(guard.narrative_citation(row["source"]))
        require(row["status"] in ("context","timing"))
        if row["status"]=="timing":
            require(row["basis"]=="filing" and t in studies["ratingReviews"]
                    and _statement_day(studies["ratingReviews"][t]["asOf"])<day)
        for k in ("story","hinge"):
            text=_decision_prose(row[k],240)
            key=" ".join(text.casefold().split())
            require(len(key)>=45 and key not in seen)
            seen.add(key)


def visible_market_narratives(studies,tests,reviews):
    """A replacement decision, even with the same rating, retires the old interpretation."""
    def current(t):
        for section,ref,visible in (("decisionTests","basisRef",tests),("ratingReviews","reviewRef",reviews)):
            prior=studies[section].get(t)
            if prior is None:
                if t in visible or section=="decisionTests":
                    return False
            elif visible.get(t)!={k:v for k,v in prior.items() if k!=ref}:
                return False
        return True
    return {t:{k:v for k,v in row.items() if k!="basisRef"}
            for t,row in studies.get("marketNarratives",{}).items()
            if current(t) and _story_matches(t,row,studies)}


def _fund_quarter(day):
    period=_statement_day(day)
    require((period.month,period.day) in ((3,31),(6,30),(9,30),(12,31)))
    return period.year*4+period.month//3


def fund_stamp(panel):
    return str(int(digest({k:v for k,v in panel.items() if k!="panelRef"}),16))


def _holding_row(row, depth, total):
    """Observed periods only. Missing time is never a synthetic zero holding."""
    fields = {"sample", "n", "shares"}
    if depth > 1:
        fields.add("moves")
    if depth == 3:
        fields.update(("nlarge", "restsh"))
    require(type(row) is dict and set(row) == fields)
    sample = row["sample"]
    require(type(sample) is int and 10*sample >= 9*total and sample <= total)

    def vector(values, maximum):
        return (type(values) is list and len(values) == depth and
                all(type(n) is int and 0 <= n <= maximum for n in values))

    n, shares = row["n"], row["shares"]
    require(vector(n, sample) and vector(shares, 10**14))
    require(all(x >= count and bool(x) == bool(count) for count, x in zip(n, shares)))
    if depth > 1:
        moves = row["moves"]
        require(type(moves) is dict and set(moves) == {"new", "up", "down", "gone"})
        require(all(type(v) is int and 0 <= v <= sample for v in moves.values()))
        prior, now = n[-2:]
        new, gone, up, down = (moves[k] for k in ("new", "gone", "up", "down"))
        require(prior+new == now+gone and prior+new <= sample and up+down <= now-new)
        require(gone <= prior and new <= now)
        change = shares[-1]-shares[-2]
        if not up+new:
            require(change <= -down-gone)
        if not down+gone:
            require(change >= up+new)
    if depth == 3:
        large, other = row["nlarge"], row["restsh"]
        require(type(large) is int and 0 <= large <= min(n[1], row["moves"]["up"]))
        require(vector(other, 10**14))
        require(all(max(0, holders-large) <= rest <= x for holders, rest, x in zip(n, other, shares)))
        a, b, c = [x-rest for x, rest in zip(shares, other)]
        if large:
            require(b >= a+large and c >= b+large and 10*b >= 11*a and 10*c >= 11*b)
            require(all(bool(oi) == (ni > large) for oi, ni in zip(other[1:], n[1:])))
        else:
            require(other == shares)


def validate_fund_activity(d,studies,panel):
    """SEC reporting managers only. No personal records, portfolio lists or vendor holdings."""
    require(type(studies) is dict and type(studies.get("fundScope")) is dict)
    require(type(panel) is dict and set(panel)=={
        "period","through","selected","rosterDate","splits","rows","panelRef"})
    period=panel["period"]
    current=_fund_quarter(period)
    end=_statement_day(period)
    cutoff=_statement_day(panel["through"])
    require(end>=date(2026,9,30) and end+timedelta(days=45)<=cutoff<=when(d["asOf"]).date())
    require(cutoff==date(end.year+int(end.month==12),end.month % 12+3,1)-timedelta(days=1))
    # A changed membership requires a separately reviewed release.
    require(type(panel["selected"]) is int and panel["selected"]==83 and
            panel["rosterDate"]=="2026-12-29" and _statement_day(panel["rosterDate"])<=when(d["asOf"]).date())
    rows,splits=panel["rows"],panel["splits"]
    require(type(rows) is dict and type(splits) is dict and splits.keys()<=rows.keys())
    depth={t:min(3,1+current-_fund_quarter(entry["first"])) for t,entry in studies["fundScope"].items()
           if entry["first"] and entry["first"]<=period}
    require(depth and rows.keys()==depth.keys())
    # Sandisk's eight-for-one split was effective after the November 19, 2026 close.
    # Only periods spanning that split need adjustments to prior share counts.
    # Booking Holdings split 25 for 1 on April 2, 2026. Only March predates the split.
    adjustments={"2026-09-30":{"CRWD":[4,4,1],"BKNG":[25,1,1]},
                 "2026-12-31":{"CRWD":[4,1,1],"SNDK":[8,8,1]},
                 "2027-03-31":{"SNDK":[8,1,1]}}.get(period,{})
    require(encode(splits)==encode({t:v for t,v in adjustments.items() if t in rows}))
    for t,row in rows.items():
        _holding_row(row,depth[t],panel["selected"])
    require(panel["panelRef"]==fund_stamp(panel))
    if period=="2026-09-30":
        # All classes independently recomputed from the SEC filing tables.
        require(panel["panelRef"]=="5893290071718105185183419751")
    _inspect_snapshot(panel)




def validate_issuer_studies(d, studies):
    """Bind separately approved issuer work to this reset, outside the scan receipt."""
    fields={"resetAt","asOf","layers","profiles","stockCalls","financialMetrics"}
    guide=fields|{"explanations","briefs","fundScope"}
    require(type(studies) is dict and set(studies) in (fields,fields|{"explanations"},
            guide,guide|{"decisionTests"},guide|{"decisionTests","ratingReviews"},
            guide|{"decisionTests","ratingReviews","marketNarratives"}))
    require(int.from_bytes(hashlib.sha256(encode(studies)).digest(), "big")==STUDY_DIGEST)
    first=when(d["resetAt"]).astimezone(TZ).date()
    last=_statement_day(studies["asOf"])
    require(studies["resetAt"]==d["resetAt"] and first<=last<=datetime.now(TZ).date())
    layers=studies["layers"]
    require(type(layers) is list and len(layers)==5 and all(type(r) is dict for r in layers))
    profiles,calls,metrics=(studies[k] for k in ("profiles","stockCalls","financialMetrics"))
    require(all(type(x) is dict for x in (profiles,calls,metrics)))
    dates={}
    for t,profile in profiles.items():
        require(type(profile) is dict and profile.get("ticker")==t and
                profile.get("stage") in ("candidate","pending","reviewed") and
                type(profile.get("documents")) is dict)
        dates[t]=_statement_day(profile.get("asOf",studies["asOf"]))
        require(first<=dates[t]<=last)
        _study_profile(t,profile,dates[t])
        if "conditionalRating" in profile:
            require(t not in calls and t not in d.get("stockCalls",{}))
    reviewed={t for t,r in profiles.items() if r["stage"]=="reviewed"}
    require(reviewed==calls.keys() and metrics.keys()<=reviewed)
    _validate_call_fields(calls)
    for t,call in calls.items():
        profile,day=profiles[t],dates[t]
        refs,cik=profile["documents"],profile.get("cik")
        require(call["as_of"]==day.isoformat() and type(cik) is int and 0<cik<10**10)
        require(("reviewPath" in profile)==(call["checks"]["recognition"]=="identified_excluded"))
        require(("priceReference" in profile)==("referenceDate" in call))
        if "priceReference" in profile:
            require(profile["priceReference"]=={k:call[k] for k in _PRICE_DATES})
        currency="TWD" if t.endswith((".TW",".TWO")) else "CAD" if t.endswith((".TO",".V")) else "USD"
        require(call["currency"]==currency)
        accessions=_study_filings(refs,cik,day)
        if t in metrics:
            row=metrics[t]
            require(type(row) is dict and type(row.get("cik")) is int and row["cik"]==cik
                    and call["currency"]=="USD")
            _study_statements(row,day,refs,accessions)
        else:
            require(all(refs[k]["url"] in call["sources"] for k in ("annual","quarter_latest")))
    if "explanations" in studies:
        _forecast_explanations(d,studies)
    if "briefs" in studies:
        _reading_guide(studies)
    if "decisionTests" in studies:
        _decision_tests(studies)
    if "ratingReviews" in studies:
        _rating_reviews(studies)
    if "marketNarratives" in studies:
        _market_narratives(studies)
    _inspect_snapshot(studies)


def replay(snap, events, log):
    """Only an empty reset or its verified descendants can be staged."""
    from engine import publish as p
    require(snap.get("generation") == GENERATION)
    extra=snap
    snap={k:v for k,v in snap.items() if k not in ("financialMetrics","disclosureCoverage","issuerStudies","fundActivity","outlook2027")}
    keys = SNAPSHOT_FIELDS | {"result"}
    require(set(snap)-{"retrieval","stockCalls","valuationGaps"} == keys)
    d = {k:v for k,v in snap.items() if k != "result"}
    members = log["screened"] if d["indexScan"].get("mode") == "discovery" else None
    d.update(events=events, reviewLoop=log, **p.reference_data(members))
    require(freeze(d)[0] == snap)
    p.validate(d, datetime.now(timezone.utc))
    p.public_panels(d,extra)
    return d


def taiwan_marks(d):
    """Use two official closes with live trading and corporate action checks."""
    from engine import monitor
    from datetime import time
    here = when(d["asOf"]).astimezone(ZoneInfo("Asia/Taipei"))
    day = here.date() - timedelta(days=int(here.time() < time(14,30)))
    def get(path):
        return json.loads(monitor._fetch_once("https://www.twse.com.tw/rwd/zh/"+path))
    def registry(path):
        return json.loads(monitor._fetch_once("https://openapi.twse.com.tw/v1/"+path))
    try:
        sessions = []
        for offset in range(10):
            dt = day - timedelta(days=offset)
            if dt.weekday() > 4:
                continue
            payload = get(f"afterTrading/MI_INDEX?date={dt:%Y%m%d}&type=ALLBUT0999&response=json")
            if payload.get("stat")!="OK":
                continue
            require(payload["date"]==dt.strftime("%Y%m%d"))
            tbl = next(x for x in payload["tables"] if "收盤價" in x.get("fields",[]))
            lookup = {row[0]:dict(zip(tbl["fields"],row)) for row in tbl["data"]}
            sessions.append((dt,lookup))
            if len(sessions)==2:
                break
        (now, current),(before, previous) = sessions
        require((day-now).days<=4)
        live = {r["公司代號"] for r in registry("opendata/t187ap03_L")}
        halted = {x["Code"] for x in registry("exchangeReport/TWTAWU")}
        actions = get(f"exRight/TWT49U?startDate={before:%Y%m%d}&endDate={now:%Y%m%d}&response=json")
        require(actions["stat"]=="OK" and "data" in actions)
        excluded = halted | {r[1] for r in actions["data"]}
        rows = {}
        for row in d["outlooks"]["taiwan50"]["rows"]:
            code = row["code"]
            if code not in live or code in excluded or code not in current or code not in previous:
                continue
            def number(r, col):
                return float(r[code][col].replace(",",""))
            if min(number(tab,"成交股數") for tab in (previous,current))<=0:
                continue
            try:
                close,prior = [number(r,"收盤價") for r in (current,previous)]
                # Reference-price resets, splits and ambiguous adjustments stay out.
                if min(close,prior)<=0 or abs(abs(close-prior)-number(current,"漲跌價差"))>.001:
                    continue
            except ValueError:
                continue
            rows[code+".TW"] = dict(close=close,prior=prior)
        return dict(rows=rows,date=now.isoformat(),previous=before.isoformat(),
                    status="ok" if len(rows)==50 else "partial")
    except (OSError,ValueError,KeyError,TypeError,IndexError,StopIteration):
        return dict(status="unavailable",rows={},date=None,previous=None)


def add_marks(plan,d,marks,prior):
    if not marks.get("rows"):
        return
    last = prior.get("reviewLoop",{}).get("marks",{}).get("date")
    if last and marks["date"]<=last:
        return
    for row in d["outlooks"]["taiwan50"]["rows"]:
        code = row["code"]
        q = marks["rows"].get(code+".TW")
        if not q:
            continue
        a = d["outlooks"]["taiwan50"].get("decisions", {}).get(code, {})
        levels = [a.get("alert")] + (a.get("band") or [])
        if any(level and (q["prior"]<=level)!=(q["close"]<=level) for level in levels) or abs(q["close"]/q["prior"]-1)>=.08:
            item=plan["candidates"].setdefault(row["ticker"],dict(reasons=[],reports=[],filings=[]))
            item["reasons"].append("Price check")
            item["localQuote"]=dict(q,symbol=code+".TW",date=marks["date"],currency="TWD",priorDate=marks["previous"])


def notices(plan,d):
    """Route issuer notices to review without treating descriptions as verified results."""
    from engine import monitor
    aliases={r["code"]:r["ticker"] for r in d["outlooks"]["taiwan50"]["rows"]}
    try:
        rows=json.loads(monitor._fetch_once("https://openapi.twse.com.tw/v1/opendata/t187ap04_L"))
        for r in rows:
            code=r["公司代號"]
            if code not in aliases:
                continue
            value=r["發言日期"]
            day=datetime.strptime(str(int(value[:3])+1911)+value[3:],"%Y%m%d").date()
            if not 0 <= (when(d["asOf"]).astimezone(ZoneInfo("Asia/Taipei")).date()-day).days <= 3:
                continue
            item=plan["candidates"].setdefault(aliases[code],dict(reasons=[],reports=[],filings=[]))
            if "Issuer notice" not in item["reasons"]:
                item["reasons"].append("Issuer notice")
            filing=dict(form="TWSE notice",date=day.isoformat(),
                        url="https://openapi.twse.com.tw/v1/opendata/t187ap04_L")
            if filing not in item["filings"]:
                item["filings"].append(filing)
    except (KeyError,ValueError,TypeError,OSError):
        print("Taiwan notice feed unavailable")
