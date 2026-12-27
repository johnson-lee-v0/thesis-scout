"""S&P 500 discovery using dated SPY holdings, IVV and SEC data.

The reviewed roster and historical comparison are pinned. Daily runs can
advance the public filing window and flag a changed ETF roster. A changed
fund does not automatically appoint or remove index members.
"""
import csv
from datetime import date, datetime, timedelta
from functools import lru_cache
import io
import json
from pathlib import Path
from http.client import HTTPException
import re
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

EDGAR = "https://www.sec.gov/Archives/"
IVV = "https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf"
HOLDINGS = IVV + "/latest-holdings.csv"
FORMS = frozenset(("8-K", "6-K", "10-Q", "10-K", "20-F", "40-F", "DEFM14A", "S-4",
                   "F-4", "25", "25-NSE", "15-12B", "15-12G", "15-15D", "SC TO-T", "SC 14D9"))
SYMBOL = re.compile(r"[A-Z]{1,6}(?:[.][A-Z])?")
ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
LIMIT = 5_000_000


def _check(ok):
    if not ok:
        raise ValueError("Invalid index screen")


def _today(now):
    if isinstance(now, datetime):
        return now.astimezone(ZoneInfo("America/Toronto")).date() if now.tzinfo else now.date()
    _check(isinstance(now, date))
    return now


def _day(s):
    _check(isinstance(s, str))
    d = date.fromisoformat(s)
    _check(d.isoformat() == s)
    return d


def _link(cik, accession):
    _check(ACCESSION.fullmatch(accession))
    return EDGAR + f"edgar/data/{cik}/{accession.replace('-', '')}/{accession}-index.htm"


def _daily(d):
    return EDGAR + f"edgar/daily-index/{d.year}/QTR{(d.month - 1) // 3 + 1}/master.{d:%Y%m%d}.idx"


def _get(url):
    req = Request(url, headers={"User-Agent": "ThesisScout/1.0 (+https://github.com/johnson-lee-v0)"})
    with urlopen(req, timeout=20) as response:
        _check(response.geturl().split("/")[2] == url.split("/")[2])
        payload = response.read(LIMIT + 1)
    _check(0 < len(payload) <= LIMIT)
    return payload


def _read_day(data, d, eligible):
    """Match filing dates, not redistributions of older filings in this feed."""
    lines = data.decode("latin-1").splitlines()
    _check(any(line == "CIK|Company Name|Form Type|Date Filed|File Name" for line in lines[:10]))
    stamp = d.strftime("%Y%m%d")
    found, count = {}, 0
    for line in lines:
        if not line[:1].isdigit():
            continue
        parts = line.split("|")
        _check(len(parts) == 5)
        raw_cik, _, form, filed, path = parts
        if filed != stamp:
            continue
        count += 1
        cik = int(raw_cik)
        if cik not in eligible or form.removesuffix("/A") not in FORMS:
            continue
        accession = path.rsplit("/", 1)[-1].removesuffix(".txt")
        _check(path == f"edgar/data/{cik}/{accession}.txt")
        url = _link(cik, accession)
        found[cik, url] = {"date": d.isoformat(), "form": form, "url": url}
    _check(count >= 25)
    return found


def _ivv(data):
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    stamp = next(row[1] for row in rows[:12] if len(row) > 1 and row[0] == "Fund Holdings as of")
    asof = datetime.strptime(stamp, "%b %d, %Y").date()
    header = next(i for i, r in enumerate(rows[:20]) if r and r[0] == "Ticker")
    found = set()
    for values in rows[header + 1:]:
        r = dict(zip(rows[header], values))
        if r.get("Asset Class") != "Equity" or r.get("Type") != "EQUITY":
            continue
        if r["Exchange"].startswith("NO MARKET"):
            continue
        symbol = r["Ticker"].strip().replace(" ", ".")
        _check(SYMBOL.fullmatch(symbol))
        found.add(symbol)
    _check(480 <= len(found) <= 530)
    return asof, found


def _order(f):
    return (f["date"], f["form"], f["url"])


def _refresh_filings(obj, today, active=None):
    rows = {r["cik"]: r for r in obj["rows"]}
    eligible = {k:v for k,v in rows.items() if active is None or v["tickers"][0] in active}
    dates = set(obj["filingDates"])
    # A former index window may omit a now-tracked issuer. Recheck all
    # three filing dates until a complete tracked window has been observed.
    rebuild = obj.get("mode") == "discovery" and obj["filingStatus"] != "ok"
    newest = _day(min(dates) if rebuild else max(dates))
    obj["filingStatus"] = "stale"
    failures = set()
    loaded = {}
    for i in range(10):
        d = today - timedelta(days=i)
        if d.weekday() >= 5:
            continue
        if d < newest or len(loaded) == 3:
            break
        try:
            loaded[d.isoformat()] = _read_day(_get(_daily(d)), d, eligible)
        except (OSError, ValueError, HTTPException):
            failures.add(d.isoformat())
    if not loaded:
        return
    dates = sorted(dates.union(loaded), reverse=True)[:3]
    obj["filingDates"] = dates
    missing = (rebuild and not set(dates) <= loaded.keys()) or any(day >= dates[-1] for day in failures)
    obj["filingStatus"] = "partial" if missing else "ok"
    for row in rows.values():
        row["filings"] = [f for f in row["filings"] if f["date"] in dates and f["date"] not in loaded]
    for records in loaded.values():
        for (cik, _), filing in records.items():
            rows[cik]["filings"].append(filing)
    for row in rows.values():
        row["filings"].sort(key=_order, reverse=True)


def _refresh_roster(obj, today):
    symbols = {s for row in obj["rows"] for s in row["tickers"]}
    asof, check = _ivv(_get(HOLDINGS))
    _check(_day(obj["ivvDate"]) <= asof <= today)
    missing, added = sorted(symbols - check), sorted(check - symbols)
    _check(len(missing) + len(added) <= 60)
    obj.update(ivvDate=asof.isoformat(), missing=missing, added=added,
               rosterStatus="changed" if added or missing else "ok")


@lru_cache(maxsize=1)
def _snapshot():
    return json.loads((Path(__file__).resolve().parents[1]/"research/universe/sp500.json").read_text(encoding="utf-8"))


def _validate(obj, today):
    seed = _snapshot()
    _check(isinstance(obj, dict) and obj.keys() == seed.keys())
    for k in ("asOf", "financialAsOf", "frame", "sources", "shareCount"):
        _check(obj[k] == seed[k])
    _check(_day(obj["asOf"]) <= _day(obj["financialAsOf"]) <= today)
    _check(_day(obj["asOf"]) <= _day(obj["ivvDate"]) <= today)
    _check(obj["filingStatus"] in ("snapshot", "ok", "partial", "stale"))
    _check(obj["rosterStatus"] in ("snapshot", "ok", "changed", "unavailable"))
    dates = obj["filingDates"]
    _check(isinstance(dates, list) and len(dates) == 3 and dates == sorted(set(dates), reverse=True))
    _check(all(_day(s) <= today and _day(s).weekday() < 5 for s in dates))
    _check(dates[0] >= seed["filingDates"][0])
    _check(isinstance(obj["rows"], list) and len(obj["rows"]) == 500)
    seen, links = set(), set()
    for row, expected in zip(obj["rows"], seed["rows"]):
        _check(isinstance(row, dict) and row.keys() == expected.keys())
        _check(all(type(v) is type(expected[k]) and v == expected[k]
                   for k, v in row.items() if k != "filings"))
        seen.update(row["tickers"])
        events = row["filings"]
        _check(isinstance(events, list) and len(events) <= 50)
        for item in events:
            _check(isinstance(item, dict) and set(item) == {"date", "form", "url"})
            _check(item["date"] in dates and item["form"].removesuffix("/A") in FORMS)
            url = item["url"]
            acc = url.rsplit("/", 1)[-1].removesuffix("-index.htm")
            _check(url == _link(row["cik"], acc) and url not in links)
            links.add(url)
        _check(events == sorted(events, key=_order, reverse=True))
    _check(len(seen) == obj["shareCount"] == 503)
    for k in ("missing", "added"):
        entries = obj[k]
        _check(isinstance(entries, list) and entries == sorted(set(entries)))
        _check(all(SYMBOL.fullmatch(s) and (s in seen) == (k == "missing") for s in entries))
    changes = len(obj["missing"]) + len(obj["added"])
    _check(changes <= 60)
    _check(obj["rosterStatus"] == "unavailable" or bool(changes) == (obj["rosterStatus"] == "changed"))
    if obj["filingStatus"] == "snapshot":
        _check(dates == seed["filingDates"] and obj["rows"] == seed["rows"])
    if obj["rosterStatus"] == "snapshot":
        _check(obj["ivvDate"] == obj["asOf"])


def validate(obj, now):
    """Check the reviewed universe and figures against the immutable local baseline."""
    try:
        _validate(obj, _today(now))
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Invalid index screen") from exc


def build(now, prior=None, online=False, *, active=None):
    from copy import deepcopy
    today = _today(now)
    obj = _snapshot()
    if isinstance(prior, dict):
        previous = prior.get("indexScan", prior.get("index", prior))
        try:
            validate(previous, now)
        except ValueError:
            pass
        else:
            obj = previous
    obj = deepcopy(obj)
    if online:
        for refresh, key, failure in ((_refresh_filings, "filingStatus", "stale"),
                                      (_refresh_roster, "rosterStatus", "unavailable")):
            if active is not None and key=="rosterStatus":
                obj[key]="unavailable"
                continue
            candidate = deepcopy(obj)
            try:
                if active is None:
                    refresh(candidate, today)
                else:
                    _refresh_filings(candidate, today, active)
                validate(candidate, now)
            except (OSError, ValueError, StopIteration, csv.Error, KeyError, IndexError, HTTPException):
                obj[key] = failure
            else:
                obj = candidate
    validate(obj, now)
    return obj


def _tracked_rows(book):
    return [dict(tickers=[t], cik=row["cik"], filings=[]) for t,row in sorted(book.items())]


def validate_tracked(obj, now, book):
    """A rolling SEC window for checked issuer CIKs, independent of ETF membership."""
    _check(set(obj) == {"mode", "filingStatus", "filingDates", "rows"} and obj["mode"] == "discovery")
    _check(obj["filingStatus"] in ("stale", "partial", "ok"))
    dates = obj["filingDates"]
    _check(isinstance(dates, list) and len(dates) == 3 and dates == sorted(set(dates), reverse=True))
    _check(all(_day(d) <= _today(now) and _day(d).weekday() < 5 for d in dates))
    expected = _tracked_rows(book)
    _check(type(obj["rows"]) is list and len(obj["rows"]) == len(expected))
    links = set()
    for row, identity in zip(obj["rows"], expected):
        _check(set(row) == set(identity) and type(row["cik"]) is int and row["cik"] == identity["cik"]
               and row["tickers"] == identity["tickers"])
        events = row["filings"]
        _check(type(events) is list and len(events) <= 50)
        for item in events:
            _check(set(item) == {"date","form","url"} and item["date"] in dates
                   and item["form"].removesuffix("/A") in FORMS)
            url = item["url"]
            accession = url.rsplit("/", 1)[-1].removesuffix("-index.htm")
            _check(url == _link(row["cik"], accession) and url not in links)
            links.add(url)
        _check(events == sorted(events, key=_order, reverse=True))


def tracked(now, prior, book, online):
    from copy import deepcopy
    old = prior["indexScan"]
    by_cik = {r["cik"]:r["filings"] for r in old["rows"]}
    obj = dict(mode="discovery", filingStatus="stale", filingDates=list(old["filingDates"]),
               rows=_tracked_rows(book))
    for row in obj["rows"]:
        row["filings"] = deepcopy(by_cik.get(row["cik"], []))
    validate_tracked(obj, now, book)
    if online and book:
        candidate = deepcopy(obj)
        if old.get("mode") == "discovery" and set(by_cik) == {r["cik"] for r in obj["rows"]}:
            candidate["filingStatus"] = old["filingStatus"]
        try:
            _refresh_filings(candidate, _today(now))
            validate_tracked(candidate, now, book)
        except (OSError, ValueError, StopIteration, csv.Error, KeyError, IndexError, HTTPException):
            return obj
        return candidate
    return obj
