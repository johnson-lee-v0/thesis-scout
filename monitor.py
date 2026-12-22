"""Daily public headlines. count is unique accepted items from this run, including
repeats. Retained items from previous runs never inflate that count.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html
from http.client import IncompleteRead
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

import guard

UTC = timezone.utc
MAX_BYTES = 3 * 1024 * 1024
MAX_PER_SOURCE = 100
NEWS_PER_COMPANY = 3
WINDOW = timedelta(days=30)


def _source(name, kind, url):
    return {"name": name, "kind": kind, "url": url}


SOURCES = {
    "compounders": _source("Undiscovered Compounders", "Research", "https://www.undiscoveredcompounders.com/feed"),
    "resources": _source("Undiscovered Resources", "Research", "https://www.undiscoveredresources.com/feed"),
    "pulse": _source("PulseAI · reviewed sources", "Research", "https://johnson-lee-v0.github.io/ai-news/data/dashboard.json"),
    "ia": _source("Innovative Aerosystems", "Issuer", "https://presscenter.iascorp.com/rss/PressRelease.aspx"),
    "xpel": _source("XPEL", "Issuer", "https://investor.xpel.com/rss/PressRelease.aspx"),
    "lmnd": _source("Lemonade", "Issuer", "https://www.lemonade.com/investor/news"),
    "grid": _source("Tantalus Systems · TMX Newsfile", "Issuer", "https://feeds.newsfilecorp.com/company/7752"),
    "cbr": _source("Cabral Gold", "Issuer", "https://cabralgold.com/feed/"),
    "rds": _source("Radisson Mining · TMX Newsfile", "Issuer", "https://feeds.newsfilecorp.com/company/10977"),
    "vul": _source("Vulcan Minerals", "Issuer", "https://vulcanminerals.ca/feed/"),
    "salt": _source("Atlas Salt", "Issuer", "https://www.atlassalt.com/news"),
    "fed": _source("Federal Reserve", "Macro", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    "boc": _source("Bank of Canada", "Macro", "https://www.bankofcanada.ca/content_type/press-releases/feed/"),
    "ecb": _source("European Central Bank", "Macro", "https://www.ecb.europa.eu/rss/press.html"),
    "news": _source("Google News · company headlines", "News", "https://news.google.com/rss/search"),
}
ISSUERS = {"ia": "IA", "xpel": "XPEL", "lmnd": "LMND", "grid": "GRID.TO",
           "cbr": "CBR.V", "rds": "RDS.V", "vul": "VUL.V", "salt": "SALT.V"}
WIRE = {"grid": "Tantalus Systems Holding Inc. News Releases",
        "rds": "Radisson Mining Resources News Releases"}
EARLIER_HOSTS = {"grid": "tantalus.com", "rds": "radissonmining.com"}
PATHS = {
    "compounders": r"/p/[\w-]+/?", "resources": r"/p/[\w-]+/?",
    "ia": r"/press-releases/news-details/\d{4}/[\w-]+/default\.aspx",
    "xpel": r"/news/news-details/\d{4}/[\w-]+/default\.aspx",
    "lmnd": r"/investor/news/[\w-]+/?", "grid": r"/\d{4}/\d\d/\d\d/[\w-]+/?",
    "cbr": r"/blog/\d{4}/\d\d/\d\d/[\w-]+/?", "rds": r"/press-releases/[\w-]+/?",
    "vul": r"/[\w-]+/", "salt": r"/news/[\w-]+",
    "fed": r"/newsevents/pressreleases/monetary\d{8}[a-z]\.htm",
    "boc": r"/\d{4}/\d\d/[\w-]+/?", "ecb": r"/press/[\w./~-]+\.(?:html|pdf)",
    "news": r"/rss/articles/[\w-]{15,1700}={0,2}",
}
PULSE_HOSTS = set("""www.sec.gov www.bls.gov www.bankofengland.co.uk www.boj.or.jp
www.ferc.gov www.ercot.com clerk.house.gov www.gov.uk iren.gcs-web.com
www.sivers-semiconductors.com newsroom.st.com www.digipowerx.com investors.terawulf.com
www.federalreserve.gov www.ecb.europa.eu www.bankofcanada.ca""".split())


def valid_event_url(source, url):
    """Only canonical public article URLs. Article links are never fetched."""
    if not isinstance(url, str) or len(url) > 1800 or not re.fullmatch(
            r"https[:]//[a-z0-9.-]+/[\w./~=-]+", url, re.ASCII):
        return False
    parts = urlsplit(url)
    if "//" in parts.path or {".", ".."}.intersection(parts.path.split("/")):
        return False
    if source in WIRE:
        if parts.netloc == "www.newsfilecorp.com":
            return bool(re.fullmatch(r"/release/[0-9]{4,10}(?:/[A-Za-z0-9_.-]+)?", parts.path))
        return parts.netloc == EARLIER_HOSTS[source] and bool(re.fullmatch(PATHS[source], parts.path))
    if source == "pulse":
        return parts.netloc in PULSE_HOSTS and (
            parts.netloc != "www.sec.gov" or parts.path.startswith("/Archives/edgar/data/"))
    return bool(source in PATHS and parts.netloc == urlsplit(SOURCES[source]["url"]).netloc
                and re.fullmatch(PATHS[source], parts.path, re.ASCII))


def valid_url(url):
    return any(url == row["url"] or valid_event_url(source, url)
               for source, row in SOURCES.items())


def _time(value):
    if isinstance(value, datetime):
        date = value
    else:
        if not isinstance(value, str) or not value or len(value) > 80:
            raise ValueError
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            date = parsedate_to_datetime(value)
    if date.tzinfo is None:
        date = date.replace(tzinfo=UTC)
    return date.astimezone(UTC).replace(microsecond=0)


def _stamp(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _category(error):
    """Fixed labels only. Neither server data nor exception text belongs in logs."""
    if isinstance(error, HTTPError):
        return {401: "unauthorized", 403: "forbidden", 404: "missing", 408: "timeout",
                429: "rate-limited", 500: "server-error", 502: "bad-gateway",
                503: "unavailable", 504: "gateway-timeout"}.get(
                    error.code, "redirect" if 300 <= error.code < 400 else "http-error")
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "certificate"
    if isinstance(reason, (TimeoutError, socket.timeout, subprocess.TimeoutExpired)):
        return "timeout"
    if isinstance(reason, (ConnectionResetError, IncompleteRead)):
        return "interrupted"
    if isinstance(reason, socket.gaierror):
        return "dns"
    if isinstance(reason, (ValueError, ET.ParseError, KeyError, IndexError)):
        return "invalid-feed"
    return "network" if isinstance(error, OSError) else "processing"


def _mac_ecb():
    """Only this fixed public feed may use Apple's normal certificate verification."""
    if sys.platform != "darwin":
        raise ValueError
    url = SOURCES["ecb"]["url"]
    # Preserve system HTTPS routing only for a bare proxy host and optional port.
    routing = {}
    for key in ("https_proxy", "HTTPS_PROXY"):
        value = os.environ.get(key, "")
        if re.fullmatch(r"https?[:]//[a-zA-Z0-9.-]+(?::\d{1,5})?/?", value):
            routing[key] = value
    response = subprocess.run([
        "/usr/bin/curl", "-q", "--silent", "--globoff", "--proto", "=https",
        "--max-redirs", "0", "--max-time", "22", "--max-filesize", str(MAX_BYTES),
        "--user-agent", "ThesisScout/1.0", "--write-out", "\n%{response_code}",
        "--url", url], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=routing, timeout=25)
    if response.returncode == 60:
        raise ssl.SSLCertVerificationError
    if response.returncode == 28:
        raise TimeoutError
    if response.returncode:
        raise OSError
    body, delimiter, status = response.stdout.rpartition(b"\n")
    if not delimiter or len(status) != 3 or not status.isdigit():
        raise ValueError
    if status != b"200":
        raise HTTPError(url, int(status), "", {}, None)
    if not 0 < len(body) <= MAX_BYTES:
        raise ValueError
    return body


def _fetch_once(url):
    request = Request(url, headers={
        "Accept": "application/rss+xml, application/xml, application/json, text/xml, */*;q=0.1",
        "User-Agent": "ThesisScout/1.0 (+https://github.com/johnson-lee-v0)",
    })
    with build_opener(_NoRedirect).open(request, timeout=10) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError
        body = response.read(MAX_BYTES + 1)
        if not body or len(body) > MAX_BYTES:
            raise ValueError
        return body


def _fetch(url):
    if url not in _ALLOWED_REQUESTS:
        raise ValueError
    # At most two requests per endpoint, including any Apple trust fallback.
    try:
        return _fetch_once(url)
    except (OSError, IncompleteRead) as error:
        reason = _category(error)
        if isinstance(error, HTTPError) and error.fp is not None:
            error.close()
        if reason == "certificate" and sys.platform == "darwin" and url == SOURCES["ecb"]["url"]:
            return _mac_ecb()
        if reason not in {"timeout", "interrupted", "bad-gateway", "unavailable", "gateway-timeout"}:
            raise
    time.sleep(1)
    return _fetch_once(url)


# Only public issuer names go into search requests, never free-form review text.
NEWS_GROUPS = (
    ("XPEL", "Innovative Aerosystems", "Copart"),
    ("Build-A-Bear", "Lemonade stock", "Lemonade insurance", "LMND"),
    ("Atlas Salt", "Radisson Mining", "Cabral Gold", "Vulcan Minerals", "Tantalus Systems"),
    ("Celestica", "Corning stock", "Ciena", "Fabrinet"),
    ("Lumentum", "Coherent Corp", "Applied Optoelectronics"),
    ("Broadcom", "Marvell Technology", "Arista Networks", "Cisco Systems"),
)


def _requests():
    for key, row in SOURCES.items():
        if key != "news":
            yield key, row["url"]
            continue
        for names in NEWS_GROUPS:
            query = "(" + " OR ".join('"' + x + '"' for x in names) + ") when:7d"
            yield key, row["url"] + "?" + urlencode(
                {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})


# Article links, redirects and review text cannot extend the network boundary.
_ALLOWED_REQUESTS = frozenset(url for _, url in _requests())


def _rss(body, issuer=None):
    if b"\x00" in body or re.search(br"<!\s*(?:DOCTYPE|ENTITY)", body, re.I):
        raise ValueError
    root = ET.fromstring(body.decode("utf-8-sig"))
    local = lambda node: node.tag.rsplit("}", 1)[-1]
    if local(root) not in ("rss", "RDF") or not any(local(n) == "channel" for n in root):
        raise ValueError
    if issuer and root.findtext("./channel/title") != issuer:
        raise ValueError
    for node in root.iter():
        if local(node) != "item":
            continue
        fields = {local(child): child.text for child in node if not len(child)}
        yield fields.get("title"), fields.get("link"), fields.get("pubDate") or fields.get("date")


def _atlas(body):
    count = 0
    for part in body.decode().split("</a>"):
        link = re.search(r'href="(/news/[\w-]{1,300}-(\d{4}-\d\d-\d\d)-[\w-]{1,120})"', part)
        if link:
            title = re.search(r"<h3\b[^>]*>([^<]+)</h3>", part[link.end():])
            if not title:  # Navigation only. Release cards always have a heading.
                continue
            count += 1
            yield title[1], "https://www.atlassalt.com" + link[1], link[2]
    if not count:
        raise ValueError


def _lemonade(body):
    page = body.decode().split('<script id="__NEXT_DATA__" type="application/json">', 1)[1]
    rows = json.loads(page.split("</script>", 1)[0])["props"]["pageProps"]["news"]
    if not isinstance(rows, list) or not rows:
        raise ValueError
    for row in rows:
        yield row["title"], SOURCES["lmnd"]["url"] + "/" + row["slug"], datetime.strptime(
            row["date"], "%B %d, %Y")


# Pulse's reading-review fingerprint binds these public fields to a specific review.
REVIEW_FIELDS = """title url published_at source_id observation summary implication uncertainty
highlights risks counterevidence confirms refutes beneficiaries report_period claim_type access_note
publication_note source_date_note event_date event_start event_end quote_as_of""".split()


def _review_hash(row):
    payload = {field: row.get(field) for field in REVIEW_FIELDS}
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _pulse(body, now):
    document = json.loads(body)
    publication = document["publication"]
    if (publication.get("draft") is not False
            or publication["repository_url"] != "https://github.com/johnson-lee-v0/ai-news"
            or not now - timedelta(days=7) <= _time(publication["reviewed_at"]) <= now
            or not isinstance(document["articles"], list)):
        raise ValueError
    for row in document["articles"]:
        review = row.get("reading_review") or {}
        if (not row.get("reviewed_at") or review.get("reviewed_at") != row["reviewed_at"]
                or review.get("content_hash") != _review_hash(row)
                or _time(row["reviewed_at"]) > now):
            yield None, None, None
            continue
        # The implication is part of the exact public content checked above.
        reading = {"at": _stamp(_time(row["reviewed_at"])), "implication": row.get("implication")}
        yield row["title"], row["url"], row["published_at"], reading


NAMES = {
    "XPEL": r"XPEL", "IA": r"Innovative Aerosystems|Innovative Solutions (?:and|&) Support",
    "CPRT": r"Copart|CPRT", "BBW": r"Build[- ]A[- ]Bear",
    "GRID.TO": r"Tantalus Systems|Tantalus", "RDS.V": r"Radisson Mining",
    "SALT.V": r"Atlas Salt", "VUL.V": r"Vulcan Minerals", "CBR.V": r"Cabral Gold",
    "LMND": r"LMND|Lemonade(?:,? (?:Inc|stock|earnings|insurance|shares|reports))",
    "GLW": r"GLW|Corning (?:Inc|stock|shares|earnings|reports)",
    "COHR": r"COHR|Coherent (?:Corp|stock|shares|earnings|reports)",
}


def _tickers(key, title, companies):
    found = []
    for company in companies:
        ticker = company["ticker"]
        pattern = NAMES.get(ticker) or re.escape(company["company"])
        if (ISSUERS.get(key) == ticker or re.search(r"\b(?:" + pattern + r")\b", title, re.I)
                or re.search(r"(?:\$|:\s*|\()" + re.escape(ticker) + r"\b", title)):
            found.append(ticker)
    return sorted(set(found))


def _event(key, title, url, published, seen, companies, now, reading=None):
    date = _time(published)
    if date < now - WINDOW:
        return None
    if not date <= seen <= now or not isinstance(title, str) or len(title) > 600:
        raise ValueError
    title = " ".join(unicodedata.normalize("NFKC", html.unescape(title)).split())
    if key == "news":
        title = re.sub(r" - www\.([a-z0-9.-]+)$", r" - \1", title, flags=re.I)
    if not 3 <= len(title) <= 300 or re.search(r"[<>@\\]|://|www\.", title, re.I):
        raise ValueError
    if key == "news" and isinstance(url, str):
        url = url.removesuffix("?oc=5")
    if key == "ecb" and isinstance(url, str):
        url = url.replace("www.ecb.europa.eu//press/", "www.ecb.europa.eu/press/")
    if key == "pulse" and isinstance(url, str) and re.fullmatch(
            r"https[:]//clerk\.house\.gov/Votes/\d+\?Page=\d+", url):
        url = url.split("?")[0]
    if not valid_event_url(key, url):
        raise ValueError
    if key in WIRE and urlsplit(url).netloc == "www.newsfilecorp.com":
        # TMX release IDs are stable across headline and URL slug edits.
        url = "/".join(url.split("/")[:5])
    tickers = _tickers(key, title, companies)
    if key == "news" and not tickers:
        return None
    digest = hashlib.sha256((key + "|" + url).encode()).hexdigest()[:24]
    row = dict(id=digest, source=key, title=title, url=url, published=_stamp(date),
               tickers=tickers, firstSeen=_stamp(seen))
    if key == "pulse" and reading and reading.get("implication"):
        implication = reading["implication"]
        if not isinstance(implication, str) or not 3 <= len(implication) <= 360:
            raise ValueError
        implication = " ".join(unicodedata.normalize("NFKC", html.unescape(implication)).split())
        checked = _time(reading["at"])
        if checked > now or re.search(r"[<>@\\]|://|www\.", implication, re.I):
            raise ValueError
        row["pulseReview"] = {"at": _stamp(checked), "implication": implication}
    guard.inspect("data.json", json.dumps(row, ensure_ascii=False).encode())
    return row


def _read(key, url, companies, now):
    body = _fetch(url)
    if key == "pulse":
        rows = _pulse(body, now)
    elif key == "salt":
        rows = _atlas(body)
    elif key == "lmnd":
        rows = _lemonade(body)
    else:
        rows = _rss(body, WIRE.get(key))
    good = []
    rejects = 0
    for index, values in enumerate(rows):
        if index >= 500:
            rejects += 1
            break
        try:
            if key in WIRE and not str(values[1]).startswith("https://www.newsfilecorp.com/release/"):
                raise ValueError
            row = _event(key, *values[:3], now, companies, now,
                         values[3] if key == "pulse" and len(values) == 4 else None)
            if row:
                good.append(row)
        except (ValueError, TypeError, OverflowError, IndexError):
            rejects += 1
    if rejects and not good:
        raise ValueError
    return good, bool(rejects)


def collect(companies, previous, now=None):
    """Public snapshots only. Keep last good rows during feed failures for 30 days."""
    now = _time(now or datetime.now(UTC))
    last = {}
    events = {key: {} for key in SOURCES}
    for record in previous.get("sources", []):
        try:
            date = _time(record.get("lastSuccess"))
            if date <= now and record.get("url") == SOURCES[record["id"]]["url"]:
                last[record["id"]] = _stamp(date)
        except (AttributeError, TypeError, ValueError, KeyError, OverflowError):
            continue
    for record in previous.get("events", []):
        try:
            key = record["source"]
            if key in WIRE and urlsplit(record["url"]).netloc == EARLIER_HOSTS[key]:
                # An older source is never credited to a new publisher.
                continue
            seen = _time(record["firstSeen"])
            row = _event(key, record["title"], record["url"], record["published"],
                         seen, companies, now, record.get("pulseReview"))
            if row:
                events[key][row["id"]] = row
        except (TypeError, ValueError, KeyError, OverflowError, IndexError):
            continue

    accepted = {key: {} for key in SOURCES}
    failures, successes = set(), set()
    # Send one news query at a time. Respect an explicit limit for the rest of the check.
    stopped = False
    started = False

    def search(url):
        nonlocal stopped, started
        if stopped:
            return None
        if started:
            time.sleep(1.5)
        started = True
        try:
            return _read("news", url, companies, now)
        except HTTPError as exc:
            if exc.code in (401, 403, 429):
                stopped = True
            raise

    with ThreadPoolExecutor(max_workers=5) as pool, ThreadPoolExecutor(max_workers=1) as news:
        jobs = {}
        for key, url in _requests():
            op = (news.submit(search, url) if key == "news"
                  else pool.submit(_read, key, url, companies, now))
            jobs[op] = key
        for job in as_completed(jobs):
            key = jobs[job]
            try:
                result = job.result()
                if result is None:
                    continue
                rows, partial = result
            except Exception as error:
                # Never publish upstream errors, response bodies or request details.
                print(key, _category(error))
                failures.add(key)
                continue
            successes.add(key)
            if partial:
                failures.add(key)
            for row in rows:
                prior = events[key].get(row["id"])
                if prior and prior["firstSeen"] >= row["published"]:
                    row["firstSeen"] = prior["firstSeen"]
                current = accepted[key].get(row["id"])
                if not current or (row["published"], row["title"]) > (current["published"], current["title"]):
                    accepted[key][row["id"]] = row

    def order(item):
        return item["published"], item["id"]

    sources, history = [], []
    for key, source in SOURCES.items():
        events[key].update(accepted[key])
        # Prevent a high-volume ticker from crowding out smaller issuers.
        selected = []
        by_ticker = {}
        for item in sorted(events[key].values(), key=order, reverse=True):
            if key == "news" and all(by_ticker.get(t, 0) >= NEWS_PER_COMPANY for t in item["tickers"]):
                continue
            selected.append(item)
            for ticker in item["tickers"]:
                by_ticker[ticker] = by_ticker.get(ticker, 0) + 1
            if len(selected) >= MAX_PER_SOURCE:
                break
        history.extend(selected)
        count = sum(item["id"] in accepted[key] for item in selected)
        status = "failed" if key not in successes else "partial" if key in failures else "ok"
        sources.append(dict(source, id=key, status=status, count=count,
                            lastSuccess=_stamp(now) if status == "ok" else last.get(key)))
    return {"events": sorted(history, key=order, reverse=True), "sources": sources}
