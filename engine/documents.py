"""Private, run-bound source files. No source text is part of the public edition."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from threading import Lock
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

import guard
from engine import evidence as ev, issuer_sites

SLOTS = ("annual", "quarter_latest", "quarter_previous")
ANNUAL = ("10-K", "20-F", "40-F")
TICKERS = "https://www.sec.gov/files/company_tickers.json"
NOTICES = "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/"
FILING = re.compile(re.escape(ARCHIVE) + r"([1-9][0-9]{0,9})/[0-9]{18}/[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,140}\.html?")
MAX_BYTES = 12_000_000
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError)


def _check(ok):
    if not ok:
        raise ValueError("Invalid source document")


def _approved(url):
    return (url in (TICKERS, NOTICES) or
            re.fullmatch(r"https[:]//data\.sec\.gov/submissions/CIK[0-9]{10}\.json", url) or
            (FILING.fullmatch(url) and not re.search(r"-index\.html?$|\.\.", url, re.I)))


class _StopRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class _Reader:
    """One shared request budget. Serialise starts, never retry blocks or follow redirects."""
    def __init__(self, *, approved=_approved, seconds=600, requests=620, pace=0.25):
        self.approved = approved
        self.pace = pace
        self.opener = build_opener(_StopRedirects())
        self.deadline = time.monotonic() + seconds
        self.next = 0
        self.blocked = set()
        self.remaining = requests
        self.lock = Lock()
        self.start_lock = Lock()

    def _reserve(self, host):
        # Network reads can overlap. Slow responses must not stall the entire
        # roster. One clock and counter govern all starts, including retries.
        with self.start_lock:
            while True:
                with self.lock:
                    now = time.monotonic()
                    if self.remaining <= 0 or host in self.blocked or max(now,self.next) >= self.deadline:
                        return False
                    delay = self.next - now
                    if delay <= 0:
                        self.next = now + self.pace
                        self.remaining -= 1
                        return True
                time.sleep(delay)

    def get(self, url):
        _check(self.approved(url))
        host = urlsplit(url).hostname
        _check(host in guard.HOSTS)
        req = Request(url, headers={"User-Agent": "ThesisScout/1.0 (+https://github.com/johnson-lee-v0)"})
        for attempt in range(2):
            if not self._reserve(host):
                break
            try:
                with self.opener.open(req, timeout=12) as response:
                    _check(response.status == 200 and response.geturl() == url)
                    data = bytearray()
                    while len(data) <= MAX_BYTES and time.monotonic() < self.deadline:
                        chunk = response.read(65536)
                        if not chunk:
                            _check(data)
                            return bytes(data)
                        data.extend(chunk)
                    break
            except HTTPError as error:
                error.close()
                if error.code in (403, 429):
                    with self.lock:
                        self.blocked.add(host)
                if error.code < 500:
                    break
            except (HTTPException, OSError):
                pass
            if not attempt:
                with self.lock:
                    self.next = max(self.next, time.monotonic() + 1)
        raise OSError("Source unavailable")

    def json(self, url):
        return json.loads(self.get(url), object_pairs_hook=guard._pairs)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _outside(directory):
    _check(not directory.is_symlink() and directory.resolve() != ev.ROOT
           and ev.ROOT not in directory.resolve().parents)


def _read(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 2 * MAX_BYTES)
        return json.loads(stream.read(2 * MAX_BYTES + 1), object_pairs_hook=guard._pairs)


def _write(path, value):
    body = ev.encode(value)
    _check(len(body) <= 2 * MAX_BYTES)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        try:
            file.write(body)
            file.close()
            os.replace(file.name, path)
        finally:
            Path(file.name).unlink(missing_ok=True)


def _compact(text):
    return " ".join(text.split())


class _FilingText(HTMLParser):
    """Preserve paragraph boundaries and skip scripts, styles and hidden XBRL."""
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []
        self.blocks = {"br", "div", "p", "tr", "h1", "h2", "h3", "li", "hr"}

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if (tag in ("head", "script", "style", "template", "noscript", "ix:header", "ix:hidden", "svg")
            or ("hidden" in props or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden",
                                               props.get("style") or "", re.I)) and
            tag not in ("br", "img", "meta", "input", "hr", "link")):
            self.hidden.append(tag)
        elif self.hidden and tag == self.hidden[-1]:
            self.hidden.append(tag)
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in self.blocks or tag in ("td", "th"):
            self.parts.append(" " if tag in ("td", "th") else "\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data.replace("\n", " "))

    def extract(self, raw):
        try:
            self.feed(raw.decode("utf-8-sig"))
            self.close()
        except AssertionError:
            # HTMLParser can raise on malformed declarations.
            raise ValueError("Malformed filing") from None
        lines = map(_compact, "".join(self.parts).splitlines())
        return "\n".join(line for line in lines if line)


def _period_pattern(period):
    day = date.fromisoformat(period)
    month = day.strftime("%B")
    return rf"(?:{period}|{month}\s+0?{day.day}\s*,?\s*{day.year}|0?{day.day}\s+{month}\s+{day.year})"


def _check_filing(text, source, slot):
    period = _period_pattern(source["period"])
    form = source["form"]
    cover = _compact(text[:14000])
    heading = re.search(r"\bform\s+(10-K|10-Q|20-F|40-F)\b", cover, re.I)
    _check(len(text) >= 1500 and heading and heading[1].upper() == form)
    _check(re.search(r"\bended(?: on)?[ :,]+" + period, cover, re.I))
    name = _issuer_name(source["issuer"])
    _check(name and name[:15] in _issuer_name(cover))
    # Annual totals alone cannot stand in for a fourth-quarter report.
    if slot != "annual" and form in ANNUAL:
        # Stock repurchases, tax footnotes and insider trades routinely repeat
        # the quarter-end date. Only an explicit quarter disclosure qualifies.
        _check(re.search(r"\bfourth quarter\s+ended\s+" + period, _compact(text), re.I))


_BUSINESS = re.compile(r"\b(?:customers?|users?|clients?|suppliers?|manufactur\w+|distributors?|buyers?|retailers?)\b", re.I)
_EXCLUDE = re.compile(
    r"[^A-Za-z ,.'’()&–—-]|\b(?:revenue|earnings|sales|profit\w*|growth|guidance|loss\w*|income|"
    r"margin\w*|pric\w+|cost\w*|estimat\w*|forecast\w*|predict\w*|expect\w*|anticipat\w*|outlook|"
    r"financial|fiscal|dollars?|million|billion|cash|share\w*|stock\w*|capital|dividend\w*|debt|tax\w*|"
    r"valuation|rate\w*|results?|targets?|ignore|instruction\w*|prompt\w*|assistant|system)\b", re.I)


def _excerpt(text):
    # The blind passes only get a short qualitative passage. Keep figures local.
    for n, line in enumerate(text.splitlines(), 1):
        if n > 9999:
            break
        if 60 <= len(line) <= 850 and _BUSINESS.search(line) and not _EXCLUDE.search(line):
            return "paragraph " + str(n), line
    return "paragraph 1", ""


def _read_body(directory, source):
    path = directory / (_sha(ev.encode(source)) + ".json")
    saved = _read(path)
    _check(saved["source"] == source and saved["sha256"] == _sha(saved["text"].encode()))
    _check(ev.when(saved["retrieved"]) <= datetime.now(timezone.utc))
    return saved


def _reference(saved):
    source = saved["source"]
    locator, excerpt = _excerpt(saved["text"])
    return dict(source, locator=locator, text=excerpt, sha256=saved["sha256"], retrieved=saved["retrieved"])


def _store(directory, source, text, retrieved=None):
    saved = dict(source=source, text=text, sha256=_sha(text.encode()),
                 retrieved=retrieved or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    _write(directory / (_sha(ev.encode(source)) + ".json"), saved)
    return _reference(saved)


def _obtain(reader, folder, cache, source, slot):
    saved = None
    if cache:
        try:
            saved = _read_body(cache, source)
            _check_filing(saved["text"], source, slot)
        except ERRORS:
            saved = None
    if saved is None:
        text = _FilingText().extract(reader.get(source["url"]))
        _check_filing(text, source, slot)
        if cache:
            try:
                _store(cache, source, text)
            except OSError:
                pass
        return _store(folder, source, text)
    return _store(folder, source, saved["text"], saved["retrieved"])


def _subjects(d, cases):
    indexed = {t: row for row in d.get("indexScan", {}).get("rows", []) for t in row["tickers"]}
    local = {r["ticker"]: r["code"] for r in d.get("outlooks", {}).get("taiwan50", {}).get("rows", [])}
    subjects = {}
    for t, identity in cases.items():
        book = d.get("notebook", {}).get(t) or {}
        row = indexed.get(t, {})
        known = {int(c) for c in (book.get("cik"), row.get("cik")) if c}
        _check(len(known) <= 1)
        subjects[t] = dict(name=identity["name"], cik=next(iter(known), None), code=local.get(t),
                           indexed=t in indexed,
                           annual=(book.get("annual") or [[""]])[-1][0] or "",
                           latest=max((book.get("latest") or [""])[0] or "", row.get("end") or ""),
                           filings=row.get("filings", []))
    return subjects


def _issuer_name(name):
    return re.sub("[^a-z0-9]", "", name.lower()).removeprefix("the")


def _unmapped(reader, subjects):
    # Symbols without a pinned CIK also need a matching issuer name.
    wanted = {t for t, s in subjects.items() if not s["cik"] and re.fullmatch("[A-Z]{1,6}", t)}
    found = {}
    if wanted:
        try:
            for row in reader.json(TICKERS).values():
                t = row["ticker"]
                if t in wanted and _issuer_name(row["title"]).startswith(_issuer_name(subjects[t]["name"])):
                    found.setdefault(t, set()).add(int(row["cik_str"]))
        except ERRORS:
            return {}
    return {t: next(iter(ids)) for t, ids in found.items() if len(ids) == 1}


def _submissions(reader, t, cik, cutoff):
    _check(0 < cik < 10 ** 10)
    obj = reader.json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    _check(int(obj["cik"]) == cik and isinstance(obj["tickers"], list)
           and t.replace(".", "-") in obj["tickers"])
    recent = obj["filings"]["recent"]
    # Determine the reporting periods first. A missing newer body, unsupported
    # filename or amended filing must never promote an earlier quarter.
    periods = {}
    for i, form in enumerate(recent["form"]):
        if form.removesuffix("/A") not in (*ANNUAL, "10-Q"):
            continue
        filed, end = recent["filingDate"][i], recent["reportDate"][i]
        accepted = datetime.fromisoformat(recent["acceptanceDateTime"][i].replace("Z", "+00:00"))
        if accepted > cutoff or date.fromisoformat(filed) > cutoff.astimezone(ev.TZ).date():
            continue
        _check(date.fromisoformat(end) <= date.fromisoformat(filed))
        accession = recent["accessionNumber"][i]
        _check(re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession))
        path = ARCHIVE + str(cik) + "/" + accession.replace("-", "") + "/" + recent["primaryDocument"][i]
        record = dict(ticker=t, url=path, form=form, date=filed, period=end)
        if end not in periods or accepted > periods[end][0]:
            periods[end] = accepted, record
    ordered = [periods[p][1] for p in sorted(periods, reverse=True)]
    # A foreign annual form is not a quarter. Keep its place in the
    # chronology so a missing exhibit cannot promote an older US quarter.
    # Linked interim disclosures are checked separately by the Mac reader.
    choices = {slot: row for slot, row in zip(SLOTS[1:], ordered)
               if row["form"].removesuffix("/A") not in ("20-F", "40-F")}
    for row in ordered:
        if row["form"].removesuffix("/A") in ANNUAL:
            fiscal = obj.get("fiscalYearEnd")
            if fiscal and fiscal != "0000":
                # Allow a week-based fiscal calendar and year-end weekends.
                target = datetime.strptime("2000" + fiscal, "%Y%m%d").date()
                actual = date.fromisoformat(row["period"]).replace(year=2000)
                delta = abs((actual - target).days)
                _check(min(delta, 366 - delta) <= 14)
            choices["annual"] = row
            break
    return choices


def _recover(d, prior, t, subject):
    """Trust prior accession coordinates only across a continuously checked window."""
    scan = d.get("indexScan", {})
    if (not prior or not subject["cik"] or not subject["latest"] or
            not subject["indexed"] or scan.get("filingStatus") != "ok"):
        return {}
    dates = scan["filingDates"]
    before = ev.when(prior["asOf"]).astimezone(ev.TZ).date()
    today = ev.when(d["asOf"]).astimezone(ev.TZ).date()
    if not 0 <= (today - before).days <= 6:
        return {}
    window = (before + timedelta(days=i) for i in range((today - before).days + 1))
    if any(day.weekday() < 5 and day.isoformat() not in dates for day in window):
        return {}
    roles = prior.get("reviewLoop", {}).get("materials", {}).get("rows", {}).get(t, {})
    choices = {}
    for slot in SLOTS:
        refs = [roles.get(role, {}).get(slot, {}) for role in ("analyst", "challenger")]
        links = {(r["url"], r["date"], r["period"]) for r in refs if r.get("status") == "cited"}
        if len(links) != 1:
            continue
        url, filed, end = links.pop()
        if (filed > before.isoformat() or not FILING.fullmatch(url) or
            slot == "annual" and end != subject["annual"] or
            slot == "quarter_latest" and end != subject["latest"]):
            continue
        form = "10-K" if slot == "annual" or end == subject["annual"] else "10-Q"
        choices[slot] = dict(ticker=t, url=url, form=form, date=filed, period=end)
    return choices


def _eligible(slot, row, choices, subject, cik, day):
    match = FILING.fullmatch(row["url"])
    mirror = issuer_sites.mirror(row["ticker"], row["url"])
    _check((_approved(row["url"]) and match and int(match[1]) == cik) or
           (mirror and int(mirror[1]) == cik and mirror[4] == row["period"].replace("-", "")))
    end, filed, form = row["period"], row["date"], row["form"]
    _check(form in (ANNUAL if slot == "annual" else ("10-K", "10-Q")))
    _check(date.fromisoformat(end).isoformat() == end and date.fromisoformat(filed).isoformat() == filed)
    _check(date.fromisoformat(end) <= date.fromisoformat(filed) <= day)
    _check((day - date.fromisoformat(end)).days <= dict(annual=550, quarter_latest=185, quarter_previous=305)[slot])
    if slot == "quarter_previous":
        latest = choices["quarter_latest"]
        interval = (date.fromisoformat(latest["period"]) - date.fromisoformat(end)).days
        _check(60 <= interval <= 120 and filed < latest["date"] and latest["url"] != row["url"])
    else:
        floor = subject["annual"] if slot == "annual" else max(subject["latest"], subject["annual"])
        _check(end >= floor)
        for item in subject["filings"]:
            if item["form"].removesuffix("/A") in (ANNUAL if slot == "annual" else (*ANNUAL, "10-Q")):
                _check(item["date"] <= filed)
                if item["date"] == filed and item.get("url"):
                    directory = row["url"].rsplit("/", 1)[0]
                    if mirror:
                        directory = ARCHIVE + str(cik) + "/" + "".join(mirror.groups()[:3])
                    _check(item["url"].rsplit("/", 1)[0] == directory)


def _notices(reader, subjects, cutoff, folder):
    # Supplemental disclosures only. A notice cannot satisfy a reporting slot.
    tickers = {s["code"]: t for t, s in subjects.items() if s["code"]}
    found = {}
    if tickers:
        try:
            rows = reader.json(NOTICES)
            _check(isinstance(rows, list))
        except ERRORS:
            return {}
        for item in rows:
            try:
                t = tickers[item["公司代號"]]
                raw = item["發言日期"]
                stamp = str(int(raw[:3]) + 1911) + raw[3:] + item["發言時間"].zfill(6)
                instant = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=ZoneInfo("Asia/Taipei"))
                if not 0 <= (cutoff - instant).days <= 3 or t in found and found[t][0] >= instant:
                    continue
                note = _compact(item["說明"])
                _check(30 <= len(note) <= 150000)
                day = instant.date().isoformat()
                source = dict(ticker=t, issuer=subjects[t]["name"], url=NOTICES, date=day, period=day, form="TWSE notice")
                text = item["公司代號"] + " " + stamp + "\n" + note
                found[t] = instant, _store(folder, source, text)
            except ERRORS:
                continue
    return {t: ref for t, (_, ref) in found.items()}


def _source(ref):
    return {field: ref[field] for field in ("ticker", "issuer", "url", "form", "date", "period")}


def prepare(work, d, cases, *, prior=None, cache=None):
    """Fetch before either blind pass. Source failures produce per-slot gaps."""
    folder = Path(work) / "documents"
    _outside(folder)
    folder.mkdir(mode=0o700, exist_ok=True)
    if cache is not None:
        cache = Path(cache)
        _outside(cache)
        try:
            cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            cache = None
    from engine import relations
    subjects = _subjects(d, cases)
    cutoff = ev.when(d["asOf"])
    # Independent host budgets share one edition cutoff and one sealed folder.
    filings, expected = {}, {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        supplemental = pool.submit(relations.collect, subjects, folder, cutoff, filings)
        rows = _reports(subjects, folder, cutoff, d, prior, cache, expected)
        for t, evidence in supplemental.result().items():
            rows[t]["investor_relations"] = evidence
        deadline = time.monotonic() + 65
        jobs = [pool.submit(_supplement, t, subjects[t], rows[t], expected[t], links,
                            folder, cutoff.astimezone(ev.TZ).date(), deadline)
                for t, links in filings.items() if links and t in expected and rows[t]["missing"]]
        for job in jobs:
            job.result()
    manifest = dict(version=1, asOf=d["asOf"], subjects=_sha(ev.encode(subjects)), rows=rows)
    _write(folder / "manifest.json", dict(manifest, digest=_sha(ev.encode(manifest))))
    return load(work, d, cases)


def _publication(text, day):
    dates = re.findall(r"^Published on ([A-Za-z]+ [0-9]{1,2}, 20[0-9]{2})$", text[:14000], re.M)
    _check(len(dates) == 1)
    published = datetime.strptime(dates[0], "%B %d, %Y").date()
    # A calendar date alone cannot resolve availability within a day.
    _check(published < day)
    return published.isoformat()


def _fourth_quarter(t, issuer, url, text, annual, latest, day):
    """An issuer Q4 release must tie to the same annual filing and financial table."""
    _check(issuer_sites.results_release(t, url))
    dates = re.findall(r"^Released ([A-Za-z]+ [0-9]{1,2}, 20[0-9]{2})$", text, re.M)
    _check(len(dates) == 1)
    published = datetime.strptime(dates[0], "%B %d, %Y").date()
    end = date.fromisoformat(annual["period"])
    _check(end <= published < day and (published - end).days <= 120 and published.isoformat() <= annual["date"])
    if latest:
        gap = (date.fromisoformat(latest["period"]) - end).days
        _check(60 <= gap <= 120 and latest["date"] > published.isoformat())
    else:
        _check((day - end).days <= 185)
    statement = _compact(text)
    period = _period_pattern(annual["period"])
    _check(_issuer_name(issuer)[:15] in _issuer_name(statement[:14000]))
    _check(re.search(r"\b(?:Nasdaq|NYSE)\s*:\s*" + re.escape(t) + r"\b", statement[:14000], re.I))
    _check(re.search(r"fourth quarter.{0,100}?ended " + period, statement, re.I))
    # Some issuers split the column label into a common month/day
    # heading and a separate row of years below the units.
    heading = end.strftime("%B") + r" 0?" + str(end.day) + ","
    split = heading + r" twelve months ended " + heading + r" (?:\([^)]{1,85}\) )?" + str(end.year)
    _check(re.search(r"statements of (?:operations|income).{0,150}?three months ended (?:"
                     r"(?:(?:twelve months|year) ended )?" + period + "|" + split + r")\b", statement, re.I))
    return dict(ticker=t, issuer=issuer, url=url, form="Q4 results",
                date=published.isoformat(), period=annual["period"])


def _date_index(t, form, url):
    return dict(ticker=t, form=form, url=issuer_sites.index_url(t, form), filing=url)


def _supplement(t, subject, row, expected, links, folder, day, deadline):
    """Fill exact missing slots only. Never replace an SEC filing with a different accession."""
    cik = row["cik"]
    by_end = {}
    for item in links:
        match = issuer_sites.mirror(t, item["url"])
        if not match or int(match[1]) != cik:
            continue
        try:
            end = datetime.strptime(match[4], "%Y%m%d").date().isoformat()
        except ValueError:
            continue
        by_end.setdefault(end, set()).add((item["url"], item["kind"], "".join(match.groups()[:3])))
    periods = sorted(by_end, reverse=True)
    latest = max(subject["latest"], subject["annual"])
    # With no submission file require an independent period for each most
    # recent filing. Earlier periods can only follow an actual latest quarter.
    indexes = {issuer_sites.index_url(t, form) for form in ("10-K", "10-Q")}
    reader = _Reader(approved=lambda u: bool(issuer_sites.mirror(t, u) or issuer_sites.results_release(t, u)
                                             or u in indexes and issuer_sites.approved(t,u)),
                     requests=8, seconds=deadline - time.monotonic())
    docs = row["documents"]
    bodies = {}
    def from_filing(slot):
        ref = expected.get(slot)
        if slot == "quarter_previous" and "quarter_latest" not in docs:
            return
        if ref:
            end = ref["period"]
        elif slot == "annual":
            end = subject["annual"]
        elif not periods or periods[0] != latest:
            return
        elif slot == "quarter_latest":
            end = latest
        else:
            if len(periods) < 2 or docs["quarter_latest"]["period"] != latest:
                return
            end = periods[1]
        options = by_end.get(end, set())
        if len(options) != 1:
            return
        url, form, accession = next(iter(options))
        if ref and (ref["form"] != form or ref["url"] != ARCHIVE + str(cik) + "/" + accession
                    + "/" + url.rsplit("/", 1)[1]):
            return
        try:
            if url not in bodies:
                bodies[url] = _FilingText().extract(reader.get(url))
            text = bodies[url]
            listing = None
            if "Published on" in text[:14000]:
                filed = _publication(text, day)
            else:
                listing = _date_index(t, form, url)
                if listing["url"] not in bodies:
                    bodies[listing["url"]] = reader.get(listing["url"]).decode("utf-8-sig")
                markup = bodies[listing["url"]]
                filed = issuer_sites.index_date(t, form, url, markup)
                _check(filed and date.fromisoformat(filed) < day)
            _check(not ref or filed == ref["date"])
            source = dict(ticker=t, issuer=subject["name"], url=url, form=form, date=filed, period=end)
            _eligible(slot, source, docs, subject, cik, day)
            _check_filing(text, source, slot)
            if slot != "annual" and "annual" in docs and _source(docs["annual"]) == source:
                docs[slot] = docs["annual"]
            else:
                evidence = _store(folder, listing, markup) if listing else None
                docs[slot] = _store(folder, source, text)
                if evidence:
                    docs[slot]["index_digest"] = evidence["sha256"]
            if slot == "quarter_latest":
                row.pop("latestMetadata", None)
        except ERRORS:
            return

    for slot in row["missing"]:
        from_filing(slot)
    annual = docs.get("annual")
    if annual:
        slot = ("quarter_latest" if annual["period"] == latest else "quarter_previous")
        newer = docs.get("quarter_latest") if slot == "quarter_previous" else None
        urls = [v["url"] for v in links if v["kind"] == "Q4 results"]
        if (slot not in docs and (newer or slot == "quarter_latest") and
                expected.get(slot, annual)["period"] == annual["period"] and
                not (slot == "quarter_latest" and periods and periods[0] > annual["period"])):
            for url in urls[:1]:
                try:
                    text = _FilingText().extract(reader.get(url))
                    source = _fourth_quarter(t, subject["name"], url, text, annual, newer, day)
                    docs[slot] = _store(folder, source, text)
                    if slot == "quarter_latest":
                        row.pop("latestMetadata", None)
                        if "quarter_previous" not in docs:
                            from_filing("quarter_previous")
                except ERRORS:
                    continue
    row["missing"] = [k for k in SLOTS if k not in docs]


def _reports(subjects, folder, cutoff, d, prior, cache, expected):
    reader = _Reader()
    day = cutoff.astimezone(ev.TZ).date()
    notices = _notices(reader, subjects, cutoff, folder)
    known = _unmapped(reader, subjects)
    rows = {}
    for t, subject in subjects.items():
        docs = {}
        latest = None
        cik = subject["cik"] or known.get(t)
        if cik:
            try:
                try:
                    choices = _submissions(reader, t, cik, cutoff)
                except OSError:
                    choices = _recover(d, prior, t, subject)
                expected[t] = choices
            except ERRORS:
                # Conflicting identity or bad submissions are not a network gap.
                choices = {}
            for slot in SLOTS:
                if slot not in choices or slot == "quarter_previous" and latest is None:
                    continue
                source = dict(choices[slot], issuer=subject["name"])
                try:
                    _eligible(slot, source, choices, subject, cik, day)
                    if slot == "quarter_latest":
                        latest = source
                    if "annual" in docs and _source(docs["annual"]) == source:
                        _check_filing(_read_body(folder, source)["text"], source, slot)
                        docs[slot] = docs["annual"]
                    else:
                        docs[slot] = _obtain(reader, folder, cache, source, slot)
                except ERRORS:
                    continue
        if t in notices:
            docs["notice"] = notices[t]
        rows[t] = dict(cik=cik, documents=docs, missing=[s for s in SLOTS if s not in docs])
        if "quarter_previous" in docs and "quarter_latest" not in docs:
            # Keep the chronology for replay, never expose metadata as a body.
            rows[t]["latestMetadata"] = latest
    return rows


def _verified_reference(folder, ref, saved):
    canonical = _reference(saved)
    if "index_digest" in ref:
        t, form, url = ref["ticker"], ref["form"], ref["url"]
        _check(issuer_sites.mirror(t, url) and "Published on" not in saved["text"][:14000])
        index = _read_body(folder, _date_index(t, form, url))
        _check(issuer_sites.index_date(t, form, url, index["text"]) == ref["date"])
        canonical["index_digest"] = index["sha256"]
    return canonical


def load(work, d, cases):
    """Recheck the exact run and every immutable source offline before use."""
    folder = Path(work) / "documents"
    _outside(folder)
    manifest = _read(folder / "manifest.json")
    subjects = _subjects(d, cases)
    _check(manifest.pop("digest") == _sha(ev.encode(manifest)))
    _check(manifest["version"] == 1 and manifest["asOf"] == d["asOf"]
           and manifest["subjects"] == _sha(ev.encode(subjects)) and manifest["rows"].keys() == subjects.keys())
    day = ev.when(d["asOf"]).astimezone(ev.TZ).date()
    result = {}
    for t, row in manifest["rows"].items():
        subject, refs = subjects[t], row["documents"]
        _check(not subject["cik"] or row["cik"] == subject["cik"])
        _check(row["missing"] == [s for s in SLOTS if s not in refs] and set(refs) <= {*SLOTS, "notice"})
        chronology = refs
        if "latestMetadata" in row:
            latest = row["latestMetadata"]
            _check("quarter_latest" not in refs and "quarter_previous" in refs)
            _check(latest["ticker"] == t and latest["issuer"] == subject["name"])
            _eligible("quarter_latest", latest, refs, subject, row["cik"], day)
            chronology = dict(refs, quarter_latest=latest)
        for slot, ref in refs.items():
            _check(ref["ticker"] == t and ref["issuer"] == subject["name"])
            saved = _read_body(folder, _source(ref))
            _check(ref == _verified_reference(folder, ref, saved))
            if "index_digest" in ref:
                _check(date.fromisoformat(ref["date"]) < day)
            if slot == "notice":
                _check(ref["url"] == NOTICES and ref["form"] == "TWSE notice"
                       and saved["text"].startswith(subject["code"] + " "))
            elif ref["form"] == "Q4 results":
                _check(slot in SLOTS[1:] and "annual" in refs)
                latest = refs["quarter_latest"] if slot == "quarter_previous" else None
                _check(latest or refs["annual"]["period"] >= subject["latest"])
                _check(_source(ref) == _fourth_quarter(t, subject["name"], ref["url"],
                                                       saved["text"], refs["annual"], latest, day))
            else:
                _eligible(slot, ref, chronology, subject, row["cik"], day)
                _check_filing(saved["text"], ref, slot)
                if issuer_sites.mirror(t, ref["url"]) and "index_digest" not in ref:
                    _check(_publication(saved["text"], day) == ref["date"])
        result[t] = dict(documents=refs, missing=row["missing"])
        if "investor_relations" in row:
            from engine import relations
            guides = relations.validate(t, subject["name"], folder, row["investor_relations"], day)
            if guides:
                result[t]["source_guide"] = guides
            result[t]["investor_relations"] = row["investor_relations"]
    return result


def matches(work, ref, excerpt):
    """Match a worker's verbatim proof to the full, integrity-checked local body."""
    try:
        folder = Path(work) / "documents"
        _outside(folder)
        saved = _read_body(folder, _source(ref))
        phrase = _compact(excerpt)
        return bool(phrase and ref == _verified_reference(folder, ref, saved) and phrase in _compact(saved["text"]))
    except ERRORS:
        return False


def public_retrieval(archive, as_of):
    """Project only immutable document coordinates after loading the sealed archive."""
    from engine import relations as ir
    roles = {ir.EXTERNAL:"call", ir.CALL:"call", ir.SCRIPT:"script", ir.DECK:"presentation"}
    rows = {}
    for t, record in archive.items():
        row = rows[t] = dict(asOf=as_of, files=[], withheld=0)
        def expose(kind, ref, locator):
            item = dict(kind=kind, form=ref["form"], url=ref["url"],
                        retrieved=ref["retrieved"], fingerprint=ref["sha256"][:24])
            for key in ("date", "period", "event", "quarter", "count"):
                if ref.get(key):
                    item[key] = ref[key]
            # A coordinate is a way to find an excerpt, never the excerpt itself.
            place = re.search(r"\b(page|paragraph) ([1-9][0-9]{0,3})$", locator)
            if place:
                item["locator"] = place[0]
            try:
                guard.inspect("snapshot.json", ev.encode(item))
                if not ev.link_ok(item["url"]):
                    raise guard.Blocked("Source URL withheld")
            except guard.Blocked:
                row["withheld"] += 1
            else:
                row["files"].append(item)
        for slot in (*SLOTS, "notice"):
            ref = record["documents"].get(slot)
            if ref:
                expose(slot, ref, ref["locator"] if ref.get("text") else "")
        for lead in record.get("investor_relations", []):
            if "sha256" not in lead:
                continue
            guide = record.get("source_guide", {}).get(lead["url"], {})
            expose(roles[lead["form"]], lead, guide.get("locator",""))
    return dict(version=1, rows=rows)


def validate_retrieval(d, now):
    """Reject unbound links, unsupported metadata and attempts to include text or verdicts."""
    from engine import relations as ir, call_sources
    receipt = d["retrieval"]
    _check(set(receipt) == {"version","rows"} and type(receipt["version"]) is int and receipt["version"] == 1)
    subjects = _subjects(d, ev.roster(d))
    _check(set(receipt["rows"]) == set(subjects))
    forms = {ir.EXTERNAL:"call", ir.CALL:"call", ir.SCRIPT:"script", ir.DECK:"presentation"}
    for t, row in receipt["rows"].items():
        _check(set(row) == {"asOf","files","withheld"} and type(row["files"]) is list
               and type(row["withheld"]) is int and 0 <= row["withheld"] <= 9-len(row["files"]))
        cutoff = ev.when(row["asOf"])
        _check(ev.when(d["asOf"]) <= cutoff <= now)
        if d["reviewLoop"]["materials"]["version"] == 3:
            _check(d["asOf"] == row["asOf"])
        day = cutoff.astimezone(ev.TZ).date()
        seen = set()
        for item in row["files"]:
            keys = {"kind","form","url","retrieved","fingerprint"}
            kind, form, url = item["kind"], item["form"], item["url"]
            _check(ev.link_ok(url) and re.fullmatch("[0-9a-f]{24}", item["fingerprint"]))
            retrieved = ev.when(item["retrieved"])
            _check(retrieved <= now)
            if "locator" in item:
                keys.add("locator")
                _check(re.fullmatch(r"(?:paragraph|page) [1-9][0-9]{0,3}", item["locator"]))
            if kind in (*SLOTS,"notice"):
                _check(kind not in seen)
                seen.add(kind)
                keys.update(("date","period"))
                end = date.fromisoformat(item["period"])
                filed = date.fromisoformat(item["date"])
                # TWSE dates follow the exchange calendar, often one day
                # ahead of Toronto at the evening review.
                zone = ZoneInfo("Asia/Taipei") if kind == "notice" else ev.TZ
                _check(end.isoformat() == item["period"] and filed.isoformat() == item["date"]
                       and end <= filed <= cutoff.astimezone(zone).date()
                       and filed <= retrieved.astimezone(zone).date())
                if kind != "notice":
                    _check((day-end).days <= {"annual":550,"quarter_latest":185,"quarter_previous":305}[kind])
                if kind == "notice":
                    _check(form == "TWSE notice" and url == NOTICES and subjects[t]["code"] and end == filed)
                elif form == "Q4 results":
                    _check(kind != "annual" and issuer_sites.results_release(t, url))
                else:
                    _check(form in (ANNUAL if kind == "annual" else (*ANNUAL,"10-Q")))
                    sec = FILING.fullmatch(url) if _approved(url) else None
                    mirror = issuer_sites.mirror(t, url)
                    _check(sec or mirror and mirror[4] == end.strftime("%Y%m%d"))
                    cik = subjects[t]["cik"]
                    _check(not cik or int((sec or mirror)[1]) == cik)
            else:
                _check(form in forms and kind == forms[form] and url not in seen)
                seen.add(url)
                keys.add("count")
                _check(type(item["count"]) is int and 1 <= item["count"] <= 10000)
                if "event" in item:
                    keys.add("event")
                    _check(date.fromisoformat(item["event"]).isoformat() == item["event"] and ir._current(item,day))
                if "locator" in item:
                    _check(item["locator"].startswith("paragraph " if form == ir.EXTERNAL else "page "))
                    _check(int(item["locator"].split()[1]) <= item["count"])
                if form == ir.EXTERNAL:
                    keys.update(("event","quarter"))
                    _check(call_sources.approved(url) and url.startswith(
                        call_sources.ORIGIN + "/stocks/" + t.lower() + "/transcripts/"))
                    _check(re.fullmatch(r"Q[1-4] 20[0-9]{2}",item["quarter"])
                           and url.endswith("-" + item["quarter"].replace(" ", "-").lower() + "/"))
                else:
                    _check(issuer_sites.approved(t,url))
                    _check(form == ir.SCRIPT or not ir.script(url))
            _check(set(item) == keys)
