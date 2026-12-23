"""Assemble a self-contained, read-only daily research edition."""
import argparse
import hashlib
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import guard
import monitor
import market
import valuation
import outlook
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent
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


def validate(document, now):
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
    rich = set(document) in (version1, version2, version2 | {"navigation", "citations"}, version3, version4, version5, version6, version7)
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
    for key in ("events", "sources", "runs"):
        check(isinstance(document[key], list))
    sources = document["sources"]
    known = {s["id"] for s in sources}
    check(known and len(known) == len(sources))
    for s in sources:
        fields = set("id name kind url status count lastSuccess".split())
        if "checkedTickers" in s:
            check(s["id"] == "news")
            fields |= {"checkedTickers", "missedTickers"}
            check(sorted(s["checkedTickers"] + s["missedTickers"]) == sorted(symbols))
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
        check(isinstance(e["tickers"], list) and set(e["tickers"]) <= symbols)
        check(e["source"] in known and monitor.valid_event_url(e["source"], e["url"]))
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


def edition(companies, prior, now, run_url=None, *, research=False):
    validate_companies(companies, now)
    check_run(run_url)
    if prior:
        validate(prior, now)
        archive(companies, prior)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if research:
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(market.collect, companies, prior, now)
            result = monitor.collect(companies + valuation.load("themes.json")["prospects"], prior, now)
            extra = valuation.build(companies, job.result(), now)
    else:
        result = monitor.collect(companies, prior, now)
        extra = {}
    events, sources = result["events"], result["sources"]
    check({s["id"] for s in sources} == set(monitor.SOURCES))
    for s in sources:
        check(all(s[k] == v for k, v in monitor.SOURCES[s["id"]].items()))
    if not prior:
        check(events and any(s["status"] != "failed" for s in sources))
    old_ids = {e["id"] for e in prior.get("events", [])}
    run = dict(asOf=stamp, runUrl=run_url, newCount=sum(e["id"] not in old_ids for e in events),
               ok=sum(s["status"] == "ok" for s in sources), total=len(sources))
    runs = [run] + [r for r in prior.get("runs", []) if r["asOf"] != stamp][:29]
    doc = dict(asOf=stamp, runUrl=run_url, companies=companies, events=events, sources=sources, runs=runs, **extra)
    validate(doc, now)
    if research:
        outlook.require_revision(prior, doc)
    return doc


def stage_web(stage):
    # A fresh page must never pair new markup with old cached controls.
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "styles.css"):
        target = stage / name
        shutil.copyfile(ROOT / "web" / name, target)
        revision = hashlib.sha256(target.read_bytes()).hexdigest()[:12]
        original = f'"./{name}"'
        check(html.count(original) == 1)
        html = html.replace(original, f'"./{name}?v={revision}"')
    (stage / "index.html").write_text(html, encoding="utf-8")


def build(out, prior, run_url=None):
    out = out.resolve()
    check(not out.exists() and ROOT not in out.parents and ROOT != out)
    guard.scan(ROOT, "source")
    companies = load_json("reviews.json", (ROOT / "reviews.json").read_bytes())
    doc = edition(companies, prior, datetime.now(timezone.utc).replace(microsecond=0), run_url, research=True)
    payload = json.dumps(doc, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()
    guard.inspect("data.json", payload)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "site"
        stage.mkdir()
        stage_web(stage)
        (stage / "data.json").write_bytes(payload)
        guard.scan(stage, "site")
        stage.rename(out)
    print("Companies", len(companies), "headlines", len(doc["events"]), "new", doc["runs"][0]["newCount"])
    for status in ("ok", "partial", "failed"):
        print(status, ", ".join(s["id"] for s in doc["sources"] if s["status"] == status) or "none")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--previous", type=Path)
    mode.add_argument("--hosted", action="store_true")
    args = parser.parse_args()
    prior, url = {}, None
    if args.hosted:
        url = ACTIONS + os.environ["GITHUB_RUN_ID"]
        check_run(url)
        if os.environ.get("GITHUB_RUN_NUMBER") != "1":
            prior = hosted_previous()
            check(bool(prior))
    elif args.previous:
        prior = load_json("data.json", args.previous.read_bytes())
        check(bool(prior))
    build(args.output, prior, url)


if __name__ == "__main__":
    try:
        main()
    except guard.Blocked as exc:
        raise SystemExit("Publication blocked by preflight: " + str(exc)) from None
    except Exception as exc:
        raise SystemExit("No edition published. Check prior snapshot, feeds and schema (" +
                         type(exc).__name__ + ").") from None
