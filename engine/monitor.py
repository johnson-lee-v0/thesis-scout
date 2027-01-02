"""Daily public headlines. count is unique accepted items from this run, including
repeats. Retained items from previous runs never inflate that count.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
import hashlib
import html
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo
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
    if source=="news" and parts.netloc in DIRECT:
        return bool(re.fullmatch(DIRECT[parts.netloc],parts.path,re.ASCII))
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


# Only the pre-approved query map can create network requests. Company notes,
# reviewer text, prior snapshots and matched headlines never enter a search.
_VENUES = {"V":"TSXV","TO":"TSX","TW":"TWSE","TWO":"TPEX","HK":"HKEX",
           "KS":"KRX","SH":"SSE","T":"TSE","ST":"STO","PA":"EPA","BR":"EBR","DE":"ETR","AX":"ASX","L":"LON"}

def _public_queries(body, name="themes.json"):
    guard.inspect(name, body)
    terms = json.loads(body)["queries"]
    if not isinstance(terms, dict) or not terms or len(terms) > 500:
        raise ValueError
    for ticker, name in terms.items():
        if (not re.fullmatch(r"[A-Z0-9]{1,8}(?:\.(?:V|TW|TO|B|TWO|HK|KS|SH|T|ST|PA|BR|DE|AX|L))?", ticker)
                or not isinstance(name, str) or name != name.strip()
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '&-]{1,59}", name)
                or re.search(r"\b(?:OR|AND|NOT|NEAR)\b", name)
                or "  " in name):
            raise ValueError
    if len({v.casefold() for v in terms.values()}) != len(terms):
        raise ValueError
    return terms


NEWS_TERMS = _public_queries((Path(__file__).resolve().parents[1]/"research/universe/themes.json").read_bytes())


INDEX_TERMS = _public_queries((Path(__file__).resolve().parents[1]/"research/universe/indexqueries.json").read_bytes(), "indexqueries.json")
# Isolated allowlist. The decision text and agent output cannot create search queries.
INDUSTRY_TERMS = _public_queries((Path(__file__).resolve().parents[1]/"research/universe/industryqueries.json").read_bytes(), "industryqueries.json")
if INDUSTRY_TERMS.keys() & INDEX_TERMS.keys():
    raise ValueError("Duplicate issuer")
INDEX_TERMS.update(INDUSTRY_TERMS)
if INDEX_TERMS.keys() & NEWS_TERMS.keys():
    raise ValueError("Duplicate issuer")
NEWS_TERMS.update(INDEX_TERMS)


FOCUS=frozenset(json.loads((Path(__file__).resolve().parents[1]/"research/universe/industryqueries.json").read_bytes())["active"])
if not FOCUS <= NEWS_TERMS.keys():
    raise ValueError("Review issuer membership before changing the screen")


def _news_url(terms, days=7):
    phrases = " OR ".join(json.dumps(term) for term in terms)
    query = urlencode({"q": f"({phrases}) when:{days}d", "hl": "en-US",
                       "gl": "US", "ceid": "US:en"})
    return SOURCES["news"]["url"] + "?" + query


def _news_requests(symbols=NEWS_TERMS):
    # Interleave the sorted symbols so the monitored names fit into balanced
    # batches. Keep the precise server-side phrases quoted and URL encoded.
    tickers = sorted(symbols)
    count = (len(tickers) + 5) // 6
    for offset in range(count):
        group = tuple(tickers[offset::count])
        yield _news_url(NEWS_TERMS[s] for s in group), group


NEWS_BATCHES = dict(_news_requests())
FOCUS_BATCHES = dict(_news_requests(FOCUS))

# Google supplies an RSS publisher name and origin in addition to the title.
# Accept only these exact combinations. A press wire distributes a statement
# and does not independently verify it. No publisher URL is fetched here.
PUBLISHERS = {
    "cnbc.com": ("business", "CNBC", "CNBC.com"),
    "bnnbloomberg.ca": ("business", "BNN Bloomberg", "BNNBloomberg.ca"),
    "bloomberg.com": ("business", "Bloomberg", "Bloomberg.com", "Bloomberg News"),
    "reuters.com": ("wire", "Reuters", "Reuters News"),
    "apnews.com": ("wire", "Associated Press", "AP News", "AP", "The Associated Press"),
    "dowjones.com": ("wire", "Dow Jones", "Dow Jones Newswires"),
    "prnewswire.com": ("press", "PR Newswire", "PRNewswire", "PR Newswire UK"),
    "businesswire.com": ("press", "Business Wire", "BusinessWire"),
    "globenewswire.com": ("press", "GlobeNewswire", "GlobeNewswire News Room"),
    "newsfilecorp.com": ("press", "Newsfile", "Newsfile Corp.", "Newsfile Corp"),
    "gartner.com": ("industry", "Gartner"),
    "idc.com": ("industry", "IDC", "International Data Corporation"),
    "forrester.com": ("industry", "Forrester", "Forrester Research"),
    "canalys.com": ("industry", "Canalys"),
    "omdia.tech.informa.com": ("industry", "Omdia"),
    "spglobal.com": ("industry", "S&P Global", "S&P Global Market Intelligence"),
    "counterpointresearch.com": ("industry", "Counterpoint Research", "Counterpoint"),
    "trendforce.com": ("industry", "TrendForce"),
    "cybersecuritydive.com": ("trade", "Cybersecurity Dive"),
    "darkreading.com": ("trade", "Dark Reading"),
    "securityweek.com": ("trade", "SecurityWeek", "SecurityWeek.com"),
    "therecord.media": ("trade", "The Record", "The Record from Recorded Future News", "Recorded Future News"),
    "bleepingcomputer.com": ("trade", "BleepingComputer", "Bleeping Computer"),
    "crn.com": ("trade", "CRN", "CRN Magazine"),
    "techtarget.com": ("trade", "TechTarget", "Search Security"),
    "scworld.com": ("trade", "SC Media"),
    "computerworld.com": ("trade", "Computerworld"),
    "csoonline.com": ("trade", "CSO Online", "CSO"),
    "networkworld.com": ("trade", "Network World"),
}
ISSUER_SITES = {
    "CRWD": ("crowdstrike.com", "ir.crowdstrike.com"),
    "FTNT": ("fortinet.com", "investor.fortinet.com"),
    "OKTA": ("okta.com", "investor.okta.com"),
    "PANW": ("paloaltonetworks.com", "investors.paloaltonetworks.com"),
    "RBRK": ("rubrik.com", "ir.rubrik.com"),
    "SAIL": ("sailpoint.com", "investor.sailpoint.com"),
    "ZS": ("zscaler.com", "ir.zscaler.com"),
}
_ISSUER_HOST = {host:t for t,hosts in ISSUER_SITES.items() for host in hosts}
_ORIGINS = dict(PUBLISHERS)
for host, ticker in _ISSUER_HOST.items():
    phrase = NEWS_TERMS[ticker]
    _ORIGINS[host] = ("issuer", phrase, phrase + ", Inc.", phrase + " Inc.", phrase + " Investor Relations")
_TAGS = {f"{spec[1]} ({host})":host for host,spec in _ORIGINS.items()}


def _target_url(phrase, sites):
    domains = " OR ".join("site:" + site for site in sites)
    query = urlencode({"q": f"{phrase} ({domains}) when:7d", "hl":"en-US", "gl":"US", "ceid":"US:en"})
    return SOURCES["news"]["url"] + "?" + query


# The historical batch maps remain available to old callers. Scheduled
# requests can only name signed, reviewed issuers with an approved phrase.
REVIEWED_SEARCHES = {t:_target_url(json.dumps(NEWS_TERMS[t]), (*PUBLISHERS, sites[0]))
                     for t,sites in ISSUER_SITES.items()}
_TARGET = {url:t for t,url in REVIEWED_SEARCHES.items()}
SECTOR_SEARCH = _target_url('"cybersecurity" ("spending" OR "forecast" OR "outlook" OR "budgets")',
                            [host for host,spec in PUBLISHERS.items() if spec[0] == "industry"])
SECTOR_LIMIT = 3


def _discovery_requests(active, missed, sector):
    for key, row in SOURCES.items():
        if key != "news" and (key not in ISSUERS or ISSUERS[key] in active):
            yield key, row["url"]
    for ticker in sorted(active & REVIEWED_SEARCHES.keys(), key=lambda t: (t not in missed, t)):
        yield "news", REVIEWED_SEARCHES[ticker]
    if sector:
        yield "news", SECTOR_SEARCH


def _requests(focused=False):
    for key, row in SOURCES.items():
        if focused and key in ISSUERS and ISSUERS[key] not in FOCUS:
            continue
        if key != "news":
            yield key, row["url"]
        else:
            for url in (FOCUS_BATCHES if focused else NEWS_BATCHES):
                yield key, url


# The personal reader only fetches these RSS URLs. No article requests,
# user-supplied search strings, tracking parameters or redirects.
DIRECT = {
    "www.cnbc.com": r"/\d{4}/\d\d/\d\d/[a-z0-9-]{5,260}\.html",
    "www.bloomberg.com": r"/news/(?:articles|features)/\d{4}-\d\d-\d\d/[a-z0-9-]{5,260}",
    "www.securityweek.com": r"/[a-z0-9-]{8,220}/",
}
# Display name, exact RSS channel title and endpoint. A feed can fail independently.
PUBLISHER_FEEDS = {
    "CNBC Earnings": ("Earnings","https://www.cnbc.com/id/15839135/device/rss/rss.html"),
    "CNBC Business": ("Business News","https://www.cnbc.com/id/10001147/device/rss/rss.html"),
    "CNBC Tech": ("Tech","https://www.cnbc.com/id/19854910/device/rss/rss.html"),
    "Bloomberg Markets": ("Bloomberg Markets","https://www.bloomberg.com/feeds/markets/news.rss"),
    "SecurityWeek": ("SecurityWeek","https://www.securityweek.com/feed/"),
}

# A distinct market sample within the same morning reader. The fixed endpoint,
# XML channel, article pattern and freshness limit are independent checks.
MARKET_FEEDS={
    "bea": ("US Bureau of Economic Analysis","U.S. Bureau of Economic Analysis","https://apps.bea.gov/rss/rss.xml",
            "www.bea.gov",45),
    "eia": ("US Energy Information Administration","Today in Energy","https://www.eia.gov/rss/todayinenergy.xml",
            "www.eia.gov",21),
    "canada": ("Statistics Canada","Statistics Canada, The Daily","https://www150.statcan.gc.ca/n1/rss/dai-quo/0-eng.atom",
            "www.statcan.gc.ca",35),
    "taiwan": ("Taiwan national statistics","\u4e2d\u83ef\u6c11\u570b\u7d71\u8a08\u8cc7\u8a0a\u7db2_\u82f1\u6587All News",
            "https://eng.stat.gov.tw/OpenData.aspx?SN=F957B5714B42B4D2&isRssFeed=1",
            "eng.stat.gov.tw",45),
    "pjm": ("PJM Interconnection","PJM Inside Lines","https://insidelines.pjm.com/feed/",
            "insidelines.pjm.com",30),
    "grid": ("Utility Dive","Utility Dive - Latest News","https://www.utilitydive.com/feeds/news/",
            "www.utilitydive.com",14),
    "freight": ("FreightWaves","FreightWaves","https://www.freightwaves.com/feed",
            "www.freightwaves.com",14),
    "chips": ("DIGITIMES","DIGITIMES: News and Insight of the Global Supply Chain","https://www.digitimes.com/rss/daily.xml",
            "www.digitimes.com",10),
    "factory": ("Manufacturing Dive","Manufacturing Dive - Latest News","https://www.manufacturingdive.com/feeds/news/",
            "www.manufacturingdive.com",14),
    "robot": ("The Robot Report","The Robot Report","https://www.therobotreport.com/feed/",
            "www.therobotreport.com",14),
    "security": ("Cybersecurity Dive","Cybersecurity Dive - Latest News","https://www.cybersecuritydive.com/feeds/news/",
            "www.cybersecuritydive.com",14),
    "care": ("Healthcare Dive","Healthcare Dive - Latest News","https://www.healthcaredive.com/feeds/news/",
            "www.healthcaredive.com",14),
}
MARKET_NAMES={k:v[0] for k,v in MARKET_FEEDS.items()}
MARKET_NAMES.update(fed="Federal Reserve",boc="Bank of Canada",cnbc="CNBC",bloomberg="Bloomberg",securityweek="SecurityWeek")
MARKET_STATES=("checked","no-current-items","access","rate-limit","unavailable","invalid-feed")
_MARKET_CHANNELS={"www.cnbc.com":"cnbc","www.bloomberg.com":"bloomberg","www.securityweek.com":"securityweek"}
_MARKET_RULES={
    "grid":r"interconnect(?:ion|ions)?|grid|substation|power transformers?|electricity|power demand|power supply|capacity auction|megawatts?|transmission|switchgear|power shortage|power capacity|demand response",
    "memory":r"nand|dram|hbm|memory pric\w*|memory chips?|server drives?|enterprise ssds?",
    "compute":r"advanced packag\w*|wafers?|semiconductors?|chip(?:s|let|making)?|asics?|foundr(?:y|ies)|server racks?|ai servers?|data cent(?:er|re)s?|optical transceivers?|photonic\w*|substrates?",
    "freight":r"intermodal|rail (?:traffic|volume\w*)|freight|carloads?|trucking|truckload\w*|port (?:traffic|capacity|volume\w*)|container\w*|shipping (?:rates?|costs?)|inventor(?:y|ies)|terminals?",
    "energy":r"oil|lng|natural gas|pipeline\w*|diesel|export capacity|refiner\w*|electric power|energy storage|fuel price\w*|generation capacity|nuclear capacity",
    "automation":r"robot\w*|warehouse automation|industrial automation|machine vision|autonomous|actuators?|drones?|uncrewed|industrial sensors?",
    "security":r"cyber\w*|vulnerabilit\w*|security spend\w*|breach\w*|ransomware|data theft|security incidents?|network security",
    "health":r"medicare|medicaid|assisted living|nurs\w*|hospitals?|reimburse\w*|medical cost\w*|care facilities|patient volumes?|insurer\w*|drug prices?",
    "production":r"factory|factories|manufactur\w*|industrial|orders?|capacity utili\w*|shipments?|wholesale|exports?|imports?|trade in goods|gdp|gross domestic product|machinery|construction",
    "consumer":r"personal income|personal consumption|retail (?:trade|sales)|consumer (?:demand|spending|price\w*)|household\w*|manpower survey|earnings statistics|price indices|labour force|employment|housing|building permits?|unemployment",
    "credit":r"fomc|federal open market committee|mortgage\w*|delinquenc\w*|credit spread\w*|interest rates?|policy rate|monetary policy|lending standards?|corporate debt|borrowing costs?|federal funds|overnight rate",
}
_MARKET_PATTERNS={k:re.compile(r"\b(?:"+v+r")\b",re.I) for k,v in _MARKET_RULES.items()}
_MARKET_SKIP=re.compile(r"\b(?:paid content|op ed|editorial|podcast|commentary|most popular|webinar|interview|sponsor\w*|"
    r"speakers?|summit|registration|conference|roundup|opinions?|press kit|videos?|infographic|year in review|"
    r"appointments?|announces leadership|live updates?|stock market today|shares? (?:jump|fall|soar|tank)\w*)\b",re.I)


def market_link(feed,link):
    """Approve a bounded article path. Never expand the network request allowlist from a story."""
    if feed not in MARKET_NAMES or type(link) is not str or len(link)>450 or not link.isascii() or _promotional(link,"trade"):
        return False
    if feed in MARKET_FEEDS:
        _,_,_,host,_=MARKET_FEEDS[feed]
        pattern=guard.MARKET_PATHS[host]
        prefix="https://"+host
        return link.startswith(prefix) and bool(re.fullmatch(pattern,link[len(prefix):],re.ASCII))
    if feed in ("fed","boc"):
        return valid_event_url(feed,link) and (feed=="fed" or "/fad-press-release-" in link)
    return valid_event_url("news",link) and _MARKET_CHANNELS.get(urlsplit(link).netloc)==feed


def market_topic(title):
    text=re.sub(r"[\W_]+"," ",unicodedata.normalize("NFKC",html.unescape(title))).strip()
    if _promotional(text,"trade") or _MARKET_SKIP.search(text):
        return None
    return next((k for k,rule in _MARKET_PATTERNS.items() if rule.search(text)),None)


def market_key(url):
    return hashlib.sha256(("market|"+url).encode()).hexdigest()[:24]


def market_item(feed,title,link,published,now):
    if not feed or not market_link(feed,link) or not isinstance(title,str) or not 3<=len(title)<=360:
        return None
    text=" ".join(unicodedata.normalize("NFKC",html.unescape(title)).split())
    topic=market_topic(text)
    if not topic:
        return None
    cutoff=_time(published)
    days=MARKET_FEEDS[feed][-1] if feed in MARKET_FEEDS else 30 if feed in ("boc","fed") else 7
    if not now-timedelta(days=days)<=cutoff<=now or _reference_only(text,cutoff):
        return None
    version=hashlib.sha256((_stamp(cutoff)+"|"+text.casefold()).encode()).hexdigest()[:24]
    return dict(id=market_key(link),feed=feed,topic=topic,url=link,published=_stamp(cutoff),version=version)


def _market_rows(key,body):
    channel=MARKET_FEEDS[key][1]
    if key=="eia" and re.match(br'^<\?xml version="1[.]0" encoding="ISO-8859-1"\s*\?>',body,re.I):
        body=body.decode("iso-8859-1").encode("utf-8")
    if key!="canada":
        yield from _rss(body,channel)
        return
    if b"\x00" in body or re.search(br"<!\s*(?:DOCTYPE|ENTITY)",body,re.I):
        raise ValueError
    doc=ET.fromstring(body.decode("utf-8-sig"))
    atom="{http://www.w3.org/2005/Atom}"
    if doc.tag!=atom+"feed" or doc.findtext(atom+"title")!=channel:
        raise ValueError
    for row in doc.findall(atom+"entry"):
        title=row.find(atom+"title")
        link=row.find(atom+"link")
        if title is not None and link is not None:
            yield "".join(title.itertext()).strip(),link.get("href"),row.findtext(atom+"updated")


def _market_channel(key,now):
    try:
        raw=_fetch(MARKET_FEEDS[key][2])
        found,active={},False
        for i,(title,link,when) in enumerate(_market_rows(key,raw)):
            if i>=750:
                raise ValueError
            try:
                day=_time(when)
                if not market_link(key,link) or not now-timedelta(days=MARKET_FEEDS[key][-1])<=day<=now:
                    continue
                active=True
                item=market_item(key,title,link,day,now)
            except (ValueError,TypeError,OverflowError,IndexError):
                continue
            if item and day>=_time(found.get(item["id"],item)["published"]):
                found[item["id"]]=item
        return ("checked" if active else "no-current-items"),list(found.values())
    except HTTPError as exc:
        return ("rate-limit" if exc.code==429 else "access" if exc.code in (401,403) else "unavailable"),[]
    except (ET.ParseError,ValueError,UnicodeError,KeyError):
        return "invalid-feed",[]
    except (OSError,TypeError,IncompleteRead,OverflowError,subprocess.TimeoutExpired):
        return "unavailable",[]


def _market_pass(now,history,shared):
    """Use the morning collector once. Unrelated issuers, raw titles and search terms stay out."""
    status={}
    items={}
    def include(row):
        if row:
            items[row["id"]]=row
    # The endpoints are fixed, each on a different host. No nested issuer requests.
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={k:pool.submit(_market_channel,k,now) for k in MARKET_FEEDS}
        for key,job in jobs.items():
            state,rows=job.result()
            status[key]=state
            for row in rows:
                include(row)
    for row in history:
        if row["source"] in ("fed","boc"):
            include(market_item(row["source"],row["title"],row["url"],row["published"],now))
    for row in shared:
        include(row)
    # Count a duplicate wire story once regardless of section or syndication.
    unique={}
    for row in sorted(items.values(),key=lambda x:(x["published"],x["id"]),reverse=True):
        unique.setdefault(row["version"],row)
    return dict(through=_stamp(now),coverage=status,items=list(unique.values()))


RSS_SOURCE=_source("Direct publisher feeds","News",PUBLISHER_FEEDS["CNBC Business"][1])
_ALLOWED_REQUESTS = frozenset(url for _, url in _requests()).union(
    FOCUS_BATCHES, (SECTOR_SEARCH,), REVIEWED_SEARCHES.values(), (v[1] for v in PUBLISHER_FEEDS.values()),
    (v[2] for v in MARKET_FEEDS.values()))


def _rss(body, issuer=None, *, attribution=False):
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
        values = fields.get("title"), fields.get("link"), fields.get("pubDate") or fields.get("date")
        if attribution:
            sources = [child for child in node if local(child) == "source"]
            source = sources[0] if len(sources) == 1 and not len(sources[0]) else None
            values += ((source.get("url"), source.text) if source is not None else None,)
        yield values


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


# These aliases are only for matching public titles after ingestion. Restrict
# common words to financial or brand contexts. A bare CAT, ICE, NOW, IA, LOW,
# PL, BE, ANT, HAS or COST would otherwise catch many unrelated stories.
NAMES = {
    "2049.TW": r"HIWIN(?![ -]+(?:MIKRO|MICRO))|上銀科技",
    "2317.TW": r"Hon Hai(?: Precision)?",
    "2303.TW": r"UMC (?:foundry|shares|reports|revenue)",
    "2357.TW": r"ASUS",
    "2301.TW": r"Liteon Technology",
    "2887.TW": r"Taishin (?:Shin Kong|Financial)",
    "2884.TW": r"E[.]Sun Financial",
    "7769.TW": r"Hon[.] ?Precision",
    "IA": r"Innovative Solutions (?:and|&) Support",
    "BBW": r"Build[- ]A[- ]Bear",
    "LMND": r"Lemonade(?:,? (?:Inc|stock|earnings|insurance|shares|reports|investors))",
    "GLW": r"Corning(?:,? (?:Inc|glass|optical|stock|shares|earnings|reports))",
    "COHR": r"Coherent (?:Corporation|stock|shares|earnings|reports|optics)",
    "AMD": r"AMD", "AMZN": r"Amazon|AWS",
    "ANET": r"Arista", "ASTS": r"AST SpaceMobile",
    "BKNG": r"Booking\.com", "BMY": r"Bristol[- ]Myers Squibb",
    "CALX": r"Calix (?:Inc|shares|reports|earnings)",
    "CAT": r"Caterpillar(?:,? (?:Inc|shares|reports|earnings|equipment)|'s)",
    "CMI": r"Cummins(?:,? (?:Inc|shares|reports|earnings)|'s)",
    "CSCO": r"Cisco", "ETN": r"Eaton (?:Corporation|plc|stock|shares|earnings)",
    "GOOGL": r"Alphabet(?: Inc)?|Google|YouTube|Waymo",
    "HPE": r"HPE|Hewlett[- ]Packard Enterprise",
    "ISRG": r"da Vinci (?:surgical|robot)", "KLAC": r"KLA (?:Corporation|stock|shares|earnings)",
    "KR": r"Kroger", "LHX": r"L3[- ]?Harris",
    "LLY": r"Lilly (?:stock|shares|reports|earnings|cuts|raises)|Mounjaro|Zepbound",
    "LOW": r"Lowe's", "MCO": r"Moody's (?:Corporation|stock|earnings|shares)",
    "META": r"Meta(?:'s| (?:AI|stock|shares|earnings|reports|investors|cuts|raises|plans|launches))|Facebook|Instagram|WhatsApp",
    "MRK": r"Merck (?:& Co|shares|reports|earnings)|Keytruda",
    "MRVL": r"Marvell", "MTSI": r"MACOM",
    "MU": r"Micron(?![- ](?:thick|wide|diameter|size|layer|filter)s?\b)",
    "NVO": r"Ozempic|Wegovy", "NXPI": r"NXP", "ORCL": r"Oracle",
    "PRCT": r"PROCEPT", "RCAT": r"Red Cat (?:stock|shares|reports|earnings|drones)",
    "RTX": r"RTX|Raytheon|Pratt & Whitney",
    "STX": r"Seagate", "TGT": r"Target (?:Corp|Corporation|stores|shares|earnings)",
    "TSM": r"TSMC",
    "UNH": r"UnitedHealthcare|United Health Group", "XOM": r"Exxon(?: Mobil)?",
}
# Some market tickers also appear without exchange names in headline lists.
UNAMBIGUOUS = frozenset("""
AAOI ABBV AGLT AMAT AMZN ANET APLD ASTS AVAV AVGO BKNG CGNX CIEN COHR
CPRT CRDO CRWD CRWV CSCO CTSH EOG FNKO FTNT GNRC GOOGL GOOG HPE
ISRG KLAC KTOS LHX LITE LLY LMND LMT LRCX MRVL MSFT MTSI NOC NOVT
NFLX NTAP NTES NVDA NXPI ORCL PANW PRCT PWR QCOM RCAT RKLB SMWB SNDK SPCX
STX TRU UNH VRSK VRT WDC WMT XOM
""".split())


NAMES.update({"SMCI": r"Supermicro", "BKNG": r"Booking[.]com", "KO": r"Coca-Cola(?! Euro)",
              "BRK.B": r"Berkshire Hathaway", "P": r"Pure Storage", "MMM": r"3M (?:stock|shares|reports)"})

NAMES.update({"ELF":r"e[.]l[.]f[.] Beauty","SSP":r"E[.]W[.] Scripps","MANU":r"Manchester United (?:plc|reports|stock|earnings)",
              "AUTO.L":r"Autotrader Group","8299.TWO":r"Phison","LFTO":r"Liftoff (?:stock|shares|reports)"})

def _patterns(ticker, name):
    names = [re.escape(name) + (r"(?! Freight)" if ticker == "FDX" else "")]
    if ticker=="BLK":
        names[0]+=r"(?! Income Trust)"
    if ticker in NAMES:
        names.append(NAMES[ticker])
    company = re.compile(r"(?<!\w)(?:" + "|".join(names) + r")(?!\w)", re.I)
    symbol = re.escape(ticker)
    aliases = [r"(?:\$|\(|\b(?:NASDAQ|NYSE|AMEX|TSX|TSXV|TWSE):\s*)" + symbol]
    if ticker in UNAMBIGUOUS:
        aliases.append(r"\b" + symbol)
    if ticker in ("TSM", "ASX"):
        local = {"TSM": "2330", "ASX": "3711"}[ticker]
        aliases.append(r"\b(?:TWSE:\s*" + local + "|" + local + r"[.]TW)")
    if ticker == "GOOGL":
        aliases.append(r"\bGOOG")
    if "." in ticker and not ticker.endswith(".B"):
        exchange = _VENUES[ticker.rpartition(".")[2]]
        aliases.append(r"\b" + exchange + r":\s*" + re.escape(ticker.rsplit(".",1)[0]))
        if exchange not in ("TSXV","TSX"):
            aliases.append(r"\b" + symbol)
    return company, re.compile("(?:" + "|".join(aliases) + r")\b")


_MATCH = {ticker: _patterns(ticker, phrase) for ticker, phrase in NEWS_TERMS.items()}


def _news_title(title):
    # Google appends the publisher after the last separator.
    return title.rsplit(" - ", 1)[0].translate(str.maketrans("’‘“”–—‑", "''\"\"---"))


_UNRELATED = re.compile(
    r"\b(?:apple (?:trees?|orchards?|cultivars?)|hasbro children's hospital|"
    r"walmart heirs?|dollar general theft|uber driver (?:shot|hospitalized after passenger)|"
    r"deere obituary|(?:ot|overtime) thriller against trimble|trimble high school)\b", re.I)
_REFERENCE_PAGE = re.compile(
    r"(?:\bmarket cap - [A-Z0-9]+:[\w.-]+|stock price, news, quote (?:and|&) history|"
    r"stock historical prices & data|seasonal returns chart|\) options chain|"
    r"insider ownership & holdings|stock price and data)(?: - Yahoo Finance)?$", re.I)


def _reference_only(title, published):
    # Search indexes can assign today's date to a static stock profile or a
    # years-old transcript. Exclude them before they consume an issuer's slots.
    text = _news_title(title)
    if _REFERENCE_PAGE.search(text):
        return True
    old = re.match(r"Q[1-4] (20\d\d)\b.+earnings call transcript$", text, re.I)
    return bool(old and int(old[1]) < published.year - 1)


def _tickers(key, title, companies):
    # Drop Google's source suffix before comparing. An article published by a
    # tracked firm does not by itself establish that the story concerns it.
    match_title = title.translate(str.maketrans("’–—‑", "'---"))
    if key == "news":
        # Remove the unrelated phrase only, so a separate explicit stock
        # mention elsewhere in the headline remains eligible.
        match_title = _UNRELATED.sub(" ", _news_title(title))
    found = set()
    for company in companies:
        ticker = company["ticker"]
        if (ISSUERS.get(key) == ticker or
                any(pattern.search(match_title) for pattern in _MATCH.get(ticker, ()))):
            found.add(ticker)
    # Route subsidiary coverage to the parent once the standalone ticker
    # leaves the monitored universe. Iridium by itself is also a metal.
    if "IRDM" not in found and re.search(r"\bIridium (?:Communications|acquisition)\b", match_title, re.I):
        if any(c["ticker"] == "RKLB" for c in companies):
            found.add("RKLB")
    return sorted(found)


_PROMOTION = re.compile(
    r"\b(?:mo+tle?y ?fools?|fool com|benzinga|yahoo|seeking alpha|tipranks|marketbeat|zacks|sponsored|advertorial|"
    r"upgrades? (?:to )?(?:buy|hold|overweight|outperform|neutral)|downgrad(?:ed?|es|ing)|"
    r"ratings? (?:outlook|revision\w*|adjust\w*|initiated|reaffirmed|slashed|lowered|hiked|boosted|maintained)|"
    r"(?:raised|cut|lifted|reaffirmed|moved|upgraded|lowered) (?:\w+ ){0,5}(?:outperform|neutral|underperform|overweight|underweight|buy|sell|hold)|"
    r"upgrades? (?:by|from)|upgrades? at (?:morgan stanley|goldman|ubs|barclays|citi|rbc|bofa)|(?:analyst|broker|stock|equity|rating)s? (?:note|call|upgrade|action|downgrade|recommendation)s?|"
    r"(?:buy|sell|hold|outperform|overweight|underweight) (?:at|from|recommendations?)|"
    r"(?:analysts?|brokers?|banks?|wall street|citi|citigroup|barclays|ubs|jefferies|goldman(?: sachs)?|"
    r"jp ?morgan|morgan stanley|bofa|wells fargo|deutsche bank|rbc|td|bernstein|baird|wedbush) "
    r"(?:upgrad\w*|downgrad\w*|reiterat\w*|initiates?|maintain\w*|rate\w*|turns? bullish|turns? bearish)|"
    r"(?:initiat\w*|start\w*|resum\w*) (?:\w+ ){0,5}coverage (?:of|at|on|with)|"
    r"reiterat\w* (?:\w+ ){0,4}(?:hold|sell|buy|outperform)|rating (?:on|for|from|to)|"
    r"analyst(?:s)? (?:upgrad\w*|rais\w*|cut\w*|initiat\w*|reiterat\w*|maintain\w*|rating\w*)|"
    r"initiates? coverage|rating(?:s)? (?:change\w*|upgrad\w*|cut\w*|rais\w*|downgrad\w*|action\w*)|"
    r"(?:buy|hold|sell|neutral|investment|outperform|underperform|overweight|underweight|credit|stock|equity) ratings?|"
    r"(?:upgraded|downgraded) (?:by|at|to)|upgrades? (?:[a-z0-9]+ ){1,5}(?:shares?|stock|to (?:neutral|outperform|buy|hold|overweight))|"
    r"(?:raises?|cuts?|boosts?|lowers?|reiterates?) (?:[a-z0-9]+ ){0,5}(?:rating|target price)|"
    r"(?:rating|ratings|analyst) (?:watch|initiations?|boost|lift|hike|moves?|drop|increase|review)|"
    r"(?:broker|analyst)s? (?:views?|estimates?|predictions?|outlook|forecasts?|says?|sees?|expects?)|"
    r"paid post|partner content|opinion|commentary|guest column|"
    r"(?:stock|share)s? (?:picks?|to (?:buy|watch|own|sell|avoid|hold)|price predictions?)|"
    r"(?:top|best|hottest|unstoppable|undervalued|favorite) (?:\w+ ){0,3}stocks?|"
    r"should (?:you|i|investors) (?:buy|sell|own|invest)|better buy|buy (?:now|the dip)|"
    r"strong buy|buy sell or hold|is (?:\w+ ){1,5}a (?:good )?buy|"
    r"(?:millionaire|multibagger|bagger|moonshot)|price targets?|if you (?:had )?invested|"
    r"(?:can|could|will) (?:double|triple|soar|skyrocket)|"
    r"market (?:size|research report|to (?:hit|reach|exceed|surpass)|worth)|"
    r"cagr|compound annual growth rate|download (?:a )?(?:free )?sample|"
    r"(?:investor|shareholder|lawsuit|securities|class action) (?:alerts?|notices?|reminders?|deadlines?)|"
    r"law (?:firm|offices?)|lead plaintiff|reminds? (?:investors|shareholders)|"
    r"(?:investors|shareholders) (?:with losses|encouraged|urged)|recover (?:your )?losses)\b", re.I)


def _promotional(title, kind):
    words = re.sub(r"[\W_]+", " ", title.casefold())
    return bool(_PROMOTION.search(words) or (kind == "press" and re.search(
        r"\b(?:class action|securities litigation|investigates? claims|securities fraud)\b", words)))


def _outlook(headline, kind):
    return (kind == "industry"
            and re.search(r"\b(?:cyber[ -]?security|information security)\b", headline, re.I)
            and re.search(r"\b(?:spending|forecasts?|outlook|budgets?|projections?)\b", headline, re.I))


def _attributed_title(title, source):
    """Bind Google's display suffix and RSS publisher to one exact origin."""
    if not source or not isinstance(title, str) or len(title) > 600:
        return None
    url, label = source
    if not isinstance(url, str) or not isinstance(label, str):
        return None
    origin = urlsplit(url).hostname or ""
    host = origin.removeprefix("www.")
    if host not in _ORIGINS or url not in ("https://" + origin, "https://" + origin + "/"):
        return None
    _, publisher, *aliases = _ORIGINS[host]
    allowed = {s.casefold() for s in (publisher, host, "www." + host, *aliases)}
    headline, sep, suffix = title.rpartition(" - ")
    if not sep or len(headline.strip()) < 3 or any(
            s.strip().casefold() not in allowed for s in (label, suffix)):
        return None
    return f"{headline} - {publisher} ({host})"



# Public company names may match a fixed feed in memory. They must never
# become URL parameters or expand the historical document and decision roster.


@lru_cache(maxsize=1)
def _directory():
    from engine import evidence
    data = json.loads((Path(__file__).resolve().parents[1]/"snapshot.json").read_bytes())
    studies = data.get("issuerStudies")
    if not studies:
        return None, {}
    if (studies["resetAt"] != data["resetAt"] or
            int.from_bytes(hashlib.sha256(evidence.encode(studies)).digest(), "big") != evidence.STUDY_DIGEST):
        raise ValueError("Unsigned company directory")
    return data["resetAt"], {t:profile["name"] for t,profile in studies["profiles"].items()}


def directory(reset):
    when, names = _directory()
    return dict(names) if reset and reset == when else {}


# Exact security tags are always allowed. Require business context for
# ambiguous words such as a travel visa, a coherent argument or a cargo bill.
_BRAND = {
    "NOVT":r"Novanta(?: Motion)?|ATI Industrial Automation",
    "MP":r"MP Materials",
    "CW":r"Curtiss[-– ]Wright|Exlar(?: Actuators| Automation)?",
    "USAR":r"USA Rare Earth",
    "MOG.A":r"Moog(?:,? Inc\.?| (?:Aerospace|Aviation|Defense|Industrial|Space|Aircraft|Class A|Flight|Motion Control))",
    "NEO.TO":r"Neo Performance Materials|Magnequench",
    "BKSY":r"BlackSky|(?-i:BKSY)",
    "PL":r"Planet Labs",
    "2308.TW":r"Delta Electronics",
    "HPS.A.TO":r"Hammond Power(?: Solutions)?",
    "GEV":r"GE Vernova|(?-i:GEV)",
    "ETN":r"Eaton (?:Corporation|Corp|plc|Electric|reports?|announces|posts|raises|cuts|earnings|shares|stock|wins|expands|acquires|launches|introduces|opens|signs|invests|to acquire|data cent(?:er|re)|power management)",
    "TSLA":r"Tesla|(?-i:TSLA)",
    "NVTS":r"Navitas Semiconductor|(?-i:NVTS)",
    "WOLF":r"Wolfspeed",
    "ENPH":r"Enphase|(?-i:ENPH)",
    "PGR":r"Progressive (?:Corporation|Corp|Insurance|Casualty|claims|reports?|earnings|stock|shares|raises|policyholders|premiums|announces|insurer)",
    "RACE":r"Ferrari|Maranello (?:factory|plant|manufacturer)",
    "SONY":r"Sony|PlayStation",
    "TTWO":r"Take[- ]Two Interactive|Rockstar Games|Grand Theft Auto|(?-i:TTWO)|GTA (?:VI|6)",
    "LSCC":r"Lattice Semiconductor|(?-i:LSCC)",
    "SILC":r"Silicom",
    "HIG":r"The Hartford (?:Insurance|Financial|reports?|shares|earnings|stock|raises|announces|cuts|posts|buys)|Hartford (?:Insurance Group|Financial Services)",
    "STZ":r"Constellation Brands",
    "UMC":r"United Microelectronics|(?-i:UMC) (?:foundry|wafer|shares|reports?|earnings|stock|revenue|raises|fab|manufacturing)",
    "ADTN":r"Adtran",
    "BKNG":r"Booking Holdings|Booking[.]com",
    "QMCO":r"Quantum (?:Corporation|Corp|storage systems|tape library)|(?-i:QMCO)",
    "CVE.TO":r"Cenovus",
    "DECK":r"Deckers (?:Outdoor|Brands|reports?|shares|earnings|stock|raises|cuts|acquires|announces)|HOKA (?:sales|growth|shoes)|UGG (?:sales|boots)",
    "KGC":r"Kinross(?: Gold| reports?| shares| earnings| stock| raises| cuts| mine| production| announces| acquires)",
    "VRT":r"Vertiv",
    "ZTS":r"Zoetis",
    "ADBE":r"Adobe (?:Inc|Creative Cloud|Acrobat|Photoshop|Firefly|Illustrator|software|shares|reports?|earnings|stock|raises|launches|unveils|cuts|announces|CEO)|Photoshop|(?-i:ADBE)",
    "CI":r"Cigna|Evernorth",
    "FFIV":r"F5(?:,? Inc| Networks| BIG-IP| NGINX| Labs| shares| software| security| stock| reports?| earnings| raises| announces| cuts| wins| acquires| unveils| launches)|(?-i:FFIV)",
    "MA":r"Mastercard",
    "2330.TW":r"TSMC|Taiwan Semiconductor Manufacturing|台積電",
    "2454.TW":r"MediaTek|聯發科",
    "ALGN":r"Invisalign", "AMPX":r"Amprius", "BKD":r"Brookdale Senior Living",
    "BILL":r"Bill\.com",
    "CRDO":r"Credo (?:Technology|Semiconductor|shares|earnings|reports?|chips?|stock|raises|wins)",
    "TEM":r"Tempus (?:shares|earnings|reports?|stock|diagnostics|raises|wins)",
    "IDT":r"(?-i:IDT) (?:shares|telecom|earnings|reports?|wins?|raises|stock)",
    "S.TO":r"Sherritt", "NUAI":r"New Era Energy (?:(?:and|&) Digital|shares|data centers?|stock)",
    "CCL":r"Carnival (?:Cruise|Corporation|Corp|shares|earnings|reports)",
    "COHR":r"Coherent (?:Corp|Inc|stock|shares|earnings|reports|optics|lasers|wins|raises)",
    "GLW":r"Corning (?:Inc|glass|optical|stock|shares|earnings|reports|wins|raises)|Gorilla Glass",
    "HPQ":r"HP (?:Inc|PCs?|printers?|stock|shares|earnings|reports|wins|raises)",
    "KTOS":r"Kratos Defense", "MAA":r"Mid[- ]America Apartment",
    "META":r"Meta(?![- ](?:analysis|data|study|tag))", "MTCH":r"Match Group|Tinder|Hinge dating",
    "NBIS":r"Nebius", "NXST":r"Nexstar", "OUST":r"Ouster(?:,? Inc| shares| lidar| sensors| reports| launches| wins| raises)",
    "RTX":r"RTX (?:Corp|shares|earnings|reports|wins|defense|aerospace)|Raytheon|Pratt & Whitney",
    "SBGI":r"Sinclair (?:Broadcast|Inc|Media|shares|earnings|reports)",
    "SEB":r"Seaboard (?:Corp|shares|foods|earnings|reports)",
    "SKHY":r"SK[- ]?hynix", "TDY":r"Teledyne", "UBER":r"Uber",
    "V":r"Visa(?:,? Inc| cards?| payments?| stock| shares| earnings| reports?| raises| cuts| wins?| launches| and Mastercard)|Mastercard and Visa",
}
_CONTEXTUAL = frozenset(("MOG.A", "ETN", "PGR", "RACE", "HIG", "QMCO", "ADBE", "FFIV", "COHR", "GLW", "HPQ", "OUST", "RTX", "SBGI", "SEB", "V"))


@lru_cache(maxsize=1024)
def feed_patterns(t, name):
    # Reuse the checked symbols and brand aliases without constructing a query.
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,13}", t) or not name.strip():
        raise ValueError("Missing news identity")
    simple = re.sub(r"(?:,?\s+(?:Inc|Corporation|Corp|Ltd|plc|Limited)\.?)+$", "", name, flags=re.I).strip()
    exact = t.replace(".", r"\.").replace("-", r"\-")
    venue = {"TW": "TWSE", "TWO": "TPEX", "TO": "TSX", "V": "TSXV"}.get(t.rpartition(".")[2])
    tag = r"(?:\$|\(|\b(?:NASDAQ|NYSE|AMEX|TSX|TSXV|TWSE|TPEX):\s*)" + exact
    if venue:
        tag += r"|\b"+venue+r":\s*"+re.escape(t.rsplit(".",1)[0])+r"(?![.][A-Z])"
    if t in UNAMBIGUOUS or venue in ("TWSE", "TPEX"):
        tag += r"|\b"+exact
    tags = re.compile("(?:"+tag+r")\b")
    phrases = []
    if t not in _CONTEXTUAL:
        phrases.append(re.escape(name))
        if len(simple)>=5 and simple.casefold()!=name.casefold():
            phrases.append(re.escape(simple))
        if t in NAMES:
            phrases.append(NAMES[t])
    if t in _BRAND:
        phrases.append(_BRAND[t])
    # A single word that is also a short ticker must keep its case.
    if len(name)<=3 and name.upper()==t and re.escape(name) in phrases:
        phrases.remove(re.escape(name))
        phrases.append("(?-i:"+re.escape(name)+")")
    company = re.compile(r"(?<!\w)(?:"+"|".join(phrases)+r")(?!\w)", re.I)
    # Local issuer names also appear in Chinese headlines without word separators.
    local = {"2049.TW":"上銀科技","2308.TW":"台達電|臺達電","2330.TW":"台積電|臺積電","2454.TW":"聯發科"}.get(t)
    if local:
        company = re.compile(company.pattern+"|"+local, re.I)
    return company, tags


def feed_matches(title, names):
    text = _UNRELATED.sub(" ", title.translate(str.maketrans("’‘“”–—‑", "''\"\"---")))
    return sorted(t for t,name in names.items() if any(p.search(text) for p in feed_patterns(t, name)))


def _direct_label(t):
    return NEWS_TERMS[t] if t in REVIEWED_SEARCHES else _directory()[1][t]


def classify_event(event):
    """Shared display and triage policy. Old article links can replay without
    earning attribution or being carried into a publisher-filtered edition.
    """
    source = event.get("source")
    headline = event.get("title", "")
    if (source not in SOURCES or not isinstance(headline, str)
            or not valid_event_url(source, event.get("url"))):
        return None
    if source == "news":
        headline, _, tag = headline.rpartition(" - ")
        host = _TAGS.get(tag)
        tickers = event.get("tickers")
        origin=urlsplit(event["url"]).netloc
        if (not host or not isinstance(tickers, list) or not all(isinstance(t,str) for t in tickers)
                or tickers != sorted(set(tickers)) or not all(t in REVIEWED_SEARCHES or
                    (origin in DIRECT and t in _directory()[1]) for t in tickers)):
            return None
        kind, publisher = _ORIGINS[host][:2]
        if origin in DIRECT:
            if host!=origin.removeprefix("www."):return None
            if not tickers and headline==SECTOR_LABEL:
                kind="industry"
            elif not tickers or headline not in {_link_label(tickers,category) for category in TOPICS}:
                return None
        if not tickers:
            if not _outlook(headline, kind):
                return None
        elif origin not in DIRECT and (
                _tickers("news", event["title"], [{"ticker":t} for t in tickers]) != sorted(tickers)
                or (kind == "issuer" and _ISSUER_HOST[host] not in tickers)):
            return None
    else:
        kind = SOURCES[source]["kind"].lower()
        publisher = SOURCES[source]["name"]
    if len(headline.strip()) < 3 or _promotional(headline, kind):
        return None
    return dict(kind=kind, publisher=publisher, headline=headline)


def _event(key, title, url, published, seen, companies, now, reading=None, *, general=False, matched=None):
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
    if key == "news" and _reference_only(title, date):
        return None
    if key in WIRE and urlsplit(url).netloc == "www.newsfilecorp.com":
        # TMX release IDs are stable across headline and URL slug edits.
        url = "/".join(url.split("/")[:5])
    if matched is not None:
        if key != "news" or urlsplit(url).netloc not in DIRECT:
            raise ValueError("Only a validated direct feed can supply symbol tags")
        tickers = sorted(set(matched))
    else:
        tickers = _tickers(key, title, companies)
    if key == "news" and not tickers and not general:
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
    # Syndicated target headlines can reintroduce single-firm and expired estimates.
    if "moomoo" in json.dumps(row, ensure_ascii=False).casefold():
        return None
    guard.inspect("data.json", json.dumps(row, ensure_ascii=False).encode())
    return row


def _read(key, url, companies, now):
    body = _fetch(url)
    sector = key == "news" and url == SECTOR_SEARCH
    target = _TARGET.get(url) if key == "news" else None
    attributed = sector or target is not None
    if key == "pulse":
        rows = _pulse(body, now)
    elif key == "salt":
        rows = _atlas(body)
    elif key == "lmnd":
        rows = _lemonade(body)
    else:
        rows = _rss(body, WIRE.get(key), attribution=attributed)
    good = []
    rejects = 0
    for index, values in enumerate(rows):
        if index >= 500:
            rejects += 1
            break
        try:
            if key in WIRE and not str(values[1]).startswith("https://www.newsfilecorp.com/release/"):
                raise ValueError
            title = values[0]
            if attributed:
                title = _attributed_title(title, values[3])
                if not title:
                    continue
            row = _event(key, title, *values[1:3], now, companies, now,
                         values[3] if key == "pulse" and len(values) == 4 else None, general=sector)
            if row and attributed:
                meta = classify_event(row)
                if not meta or (target and target not in row["tickers"]):
                    continue
                if sector and not _outlook(meta["headline"], meta["kind"]):
                    continue
                if meta["kind"] == "issuer" and meta["publisher"] != NEWS_TERMS[target]:
                    continue
            if row:
                good.append(row)
        except (ValueError, TypeError, OverflowError, IndexError):
            rejects += 1
    if rejects and not good:
        raise ValueError
    if sector:
        stories, _ = _syndication({r["id"]:r for r in good}, set())
        good = sorted(stories.values(), key=lambda r:(r["published"],r["id"]), reverse=True)[:SECTOR_LIMIT]
    return good, bool(rejects)


SECTOR_LABEL="Cybersecurity spending outlook"
# Output only a controlled subject. Use the transient title and the validated
# article path for matching, never copy a headline, path fragment or description.
TOPICS = {
    "Gemini breach disclosure": r"^(?=.*\bgemini\b)(?=.*\bmaterial\b).*\b(?:hack|breach|incident)\b",
    "Reported theft of Gemini model code": r"^(?=.*\bgemini\b)(?=.*\bcode\b).*\b(?:stole|stolen|theft)\b",
    "Financing for OpenAI chips": r"^(?=.*\bopenai\b)(?=.*\bchips?\b).*\b(?:financing|funding)\b",
    "Claude Desktop fraud checks and privacy": r"^(?=.*\bclaude desktop\b)(?=.*\bfraud\b).*\bprivacy\b",
    "Privacy concerns about Claude": r"^(?=.*\bclaude\b)(?=.*\bprivacy\b).*\b(?:backlash|concerns?|criticism)\b",
    "Suspension of flights to Cuba": r"^(?=.*\bcuba\b)(?=.*\bflights?\b).*\b(?:suspend\w*|halts?|halted|pauses?|paused)\b",
    "Singapore charges involving Nvidia servers": r"^(?=.*\bsingapore\b)(?=.*\bnvidia\b)(?=.*\bservers?\b).*\bcharges\b",
    "Proposed acquisition of Terra Security": r"^(?=.*\bterra security\b).*\b(?:to acquire|proposed acquisition)\b",
    "Earnings and guidance": r"^(?=.*\b(?:earnings|results|revenue)\b).*\b(?:guidance|outlook|forecasts?)\b",
    "Earnings": r"\b(?:earnings|quarterly results|profits?|revenue)\b",
    "Guidance": r"\b(?:guidance|outlook|forecasts?)\b",
    "Acquisition": r"\b(?:acquires?|acquisition|merger|takeover|buyout)\b",
    "Security incident": r"\b(?:breach|incident|outage|ransomware|cyberattack|hack|hacked)\b",
    "Contract": r"\bcontracts?\b",
    "Product launch": r"\b(?:launch|launches|launched|unveils?|rolls out)\b",
    "Regulatory investigation": r"\b(?:antitrust|regulatory probe|regulator.{0,30}investigat\w*)\b",
    "Legal proceedings": r"\b(?:lawsuit|sues?|sued|ruling|settlement|charged|indictment)\b",
    "Management changes": r"\b(?:resigns?|steps down|succession|appoints?|new ceo|new cfo)\b",
    "Data privacy": r"\bprivacy\b",
    "Manufacturing capacity": r"\b(?:factory|factories|capacity|production line)\b",
    "Supply disruptions": r"\b(?:shortages?|supply disruption|production halt|recalls?)\b",
    "Export restrictions and tariffs": r"\b(?:tariffs?|export (?:controls?|restrictions?|ban))\b",
    "Funding and debt": r"\b(?:financing|funding|borrowing|bonds?|debt|refinanc\w+)\b",
    "Dividends and buybacks": r"\b(?:buybacks?|dividends?|repurchase\w*)\b",
    "Workforce changes": r"\b(?:layoffs?|job cuts?|headcount|staff cuts?)\b",
    "Pricing": r"\b(?:pricing|price (?:hikes?|cuts?|increases?|changes?))\b",
    "Partnership": r"\b(?:partner(?:s|ship)?|joint venture|collaboration)\b",
    "Data center investment": r"^(?=.*\bdata cent(?:er|re)s?\b).*\b(?:invest\w*|spending|funding|construction)\b",
    "Orders and demand": r"\b(?:orders?|backlog|demand|shipments?|bookings?)\b",
    "Company coverage": r".",
}
_SUBJECTS = tuple((label,re.compile(pattern,re.I)) for label,pattern in TOPICS.items())


def report_topic(link, title=""):
    """The same classifier can improve an earlier generic label at display time."""
    path=urlsplit(link).path.rstrip("/").rsplit("/",1)[-1].removesuffix(".html")
    words=re.sub(r"[\W_]+"," ",title+" "+path)
    for label,pattern in _SUBJECTS:
        if pattern.search(words):
            return label
    return "Company coverage"


def _link_label(tickers,category):
    names = ", ".join(_direct_label(t) for t in sorted(tickers))
    if len(names)>175:
        names = ", ".join(sorted(tickers))
    return names+" · "+category


def _reader(eligible,now,accepted,previous,*,sector=False,observe=None,market=None):
    """One RSS read per endpoint for all eligible public issuers. Never retain
    article text, descriptions or feed headlines. Publish a topic and link only.
    """
    names={t:_direct_label(t) for t in sorted(eligible)}
    companies=[dict(ticker=t) for t in names]
    status={}
    blocked=set()
    observed=set()
    for name,(channel,url) in PUBLISHER_FEEDS.items():
        host=urlsplit(url).netloc
        status[name]="unavailable"
        if host in blocked:
            status[name]="paused"
            continue
        try:
            raw=_fetch(url)
            current=False
            rows={}
            # Commit observer matches only after the entire channel parses.
            # A broken feed cannot contribute a private link via another feed.
            observations=[]
            shared=[]
            channel_keys=set()
            for i,(title,link,when) in enumerate(_rss(raw,channel)):
                if i>=500:raise ValueError
                if not isinstance(title,str) or not 3<=len(title)<=300 or not valid_event_url("news",link):
                    continue
                if urlsplit(link).netloc!=host:continue
                try:published=_time(when)
                except (TypeError,ValueError,OverflowError):continue
                if not now-timedelta(days=7)<=published<=now:continue
                current=True
                if _reference_only(title,published) or _promotional(title,"trade") or _promotional(link,"trade"):continue
                slug=host.removeprefix("www.")
                publisher=PUBLISHERS[slug][1]
                matches=feed_matches(title,names)
                category=report_topic(link,title)
                if observe is not None:
                    observations.append((title, link, _stamp(published), publisher, category))
                if market is not None:
                    entry=market_item(_MARKET_CHANNELS.get(host),title,link,published,now)
                    if entry:shared.append(entry)
                if not matches and not (sector and _outlook(title,"industry")):continue
                # An identical headline can occur in multiple sections.
                key=(tuple(matches)," ".join(title.casefold().split()),published.date())
                if key in observed or key in channel_keys:continue
                caption=(_link_label(matches,category) if matches else SECTOR_LABEL)+" - "+publisher+" ("+slug+")"
                try:
                    item=_event("news",caption,link,published,now,companies,now,general=sector,matched=matches)
                except (ValueError,guard.Blocked):
                    continue
                if not item or not classify_event(item) or item["tickers"]!=matches:continue
                seen=previous.get(item["id"])
                if seen and _time(seen["firstSeen"])>=published:
                    item["firstSeen"]=seen["firstSeen"]
                    # A label upgrade alone must not wake the research queue.
                    if (seen["published"]==item["published"] and seen["tickers"]==matches and
                            (seen["title"].startswith(_link_label(matches,"Company coverage")+" - ") or
                             (category==report_topic(link) and any(
                                 seen["title"].startswith(_link_label(matches,old)+" - ")
                                 for old in ("Security incident","Acquisition"))))):
                        item["title"]=seen["title"]
                channel_keys.add(key)
                rows[item["id"]]=item
            status[name]="checked" if current else "no-current-items"
            accepted.update(rows)
            observed.update(channel_keys)
        except HTTPError as exc:
            if exc.code in (401,403,429):
                blocked.add(host)
                status[name]="rate-limit" if exc.code==429 else "access"
        except (OSError,ValueError,TypeError,ET.ParseError,OverflowError,IncompleteRead,guard.Blocked):
            continue
        else:
            # Fail closed if local routing breaks. Do not mark a working feed down.
            if market is not None:
                market.extend(shared)
            for entry in observations:
                observe(*entry)
    return status


def _syndication(events, accepted):
    """Preserve a story's first observed URL/ID across copies and outages.

    Limit matches to the same issuers and normalized headline within two days.
    Numbers, signs and punctuation remain significant, and a later occurrence
    of a recurring headline can qualify as a fresh story.
    """
    retained, observed, stories = {}, set(), {}
    for row in sorted(events.values(), key=lambda r: (r["firstSeen"], r["published"], r["id"])):
        # Direct feed links share a generic display label. Only the URL identifies one.
        key = (tuple(row["tickers"]), row["url"] if urlsplit(row["url"]).netloc in DIRECT
               else _news_title(row["title"]).casefold())
        # Older copies may be indexed after a newer occurrence.
        published = _time(row["published"])
        matches = stories.setdefault(key, [])
        prior = next((event_id for date, event_id in matches
                      if abs(published - date) <= timedelta(days=2)), None)
        if prior is None:
            prior = row["id"]
            matches.append((published, prior))
            retained[prior] = row
        if row["id"] in accepted:
            observed.add(prior)
    return retained, observed


def collect(companies, previous, now=None, *, discovery=False, google=False, observe=None):
    """One feed pass for every approved public listing. Keep research scope separate.

    The default retains historical batch selection for older callers. Neither
    mode constructs queries from company descriptions or report content.
    """
    now = _time(now or datetime.now(UTC))
    companies = list(companies)
    active = {c["ticker"] for c in companies}
    direct = discovery and not google
    focused = not discovery and active == FOCUS
    sector = False
    if discovery:
        reviewed = previous.get("reviewLoop", {}).get("screened", [])
        if not active.issubset(reviewed) or not all(
                isinstance(t, str) and re.fullmatch(r"[A-Z0-9]{1,8}(?:[.][A-Z0-9]{1,5})?", t) for t in active):
            raise ValueError("Use only public reviewed symbols for targeted discovery.")
        eligible = active & REVIEWED_SEARCHES.keys()
        batches = {REVIEWED_SEARCHES[t]:(t,) for t in eligible}
        sector = any(previous.get("universe", {}).get(t, {}).get("theme") == "Cybersecurity"
                     for t in eligible)
    else:
        batches = FOCUS_BATCHES if focused else NEWS_BATCHES
        if active - NEWS_TERMS.keys():
            raise ValueError("A reviewed issuer needs an approved news phrase.")
    news_scope = active
    expanded = direct and previous.get("reviewLoop",{}).get("scope") in ("issuer","incremental") and (
        active == set(reviewed) and bool(directory(previous.get("resetAt"))))
    if expanded:
        eligible = eligible | directory(previous["resetAt"]).keys()
        news_scope = active | eligible
    checked = set()
    last = {}
    events = {key: {} for key in SOURCES}
    first_seen = {}
    for record in previous.get("sources", []):
        try:
            if discovery and record["id"] == "news" and news_scope != (
                    set(record.get("checkedTickers", [])) | set(record.get("missedTickers", []))):
                continue
            date = _time(record.get("lastSuccess"))
            if date <= now and record.get("url") == (RSS_SOURCE if direct and record["id"]=="news" else SOURCES[record["id"]])["url"]:
                last[record["id"]] = _stamp(date)
        except (AttributeError, TypeError, ValueError, KeyError, OverflowError):
            continue
    for record in previous.get("events", []):
        try:
            key = record["source"]
            if key in WIRE and urlsplit(record["url"]).netloc == EARLIER_HOSTS[key]:
                # An older source is never credited to a new publisher.
                continue
            if direct and key=="news" and urlsplit(record["url"]).netloc not in DIRECT:continue
            if discovery and (not classify_event(record)
                              or (record["tickers"] and not (news_scope if key=="news" else active).intersection(record["tickers"]))):
                continue
            seen = _time(record["firstSeen"])
            row = _event(key, record["title"], record["url"], record["published"],
                         seen, companies, now, record.get("pulseReview"), general=sector,
                         matched=record["tickers"] if key=="news" and direct else None)
            if direct and key=="news" and not set(record["tickers"])<=news_scope:
                continue
            if row:
                if discovery and not classify_event(row):
                    continue
                first_seen[row["id"]] = row["firstSeen"]
                events[key][row["id"]] = row
        except (TypeError, ValueError, KeyError, OverflowError, IndexError):
            continue

    accepted = {key: {} for key in SOURCES}
    failures, successes = set(), set()
    feeds=None
    local=now.astimezone(ZoneInfo("America/Toronto"))
    morning=expanded and getattr(observe,"market_enabled",False) is True and 4<=local.hour<17 and local.year<=2027
    shared=[] if morning else None
    if direct and eligible:
        feeds=_reader(eligible,now,accepted["news"],events["news"],sector=sector,observe=observe,market=shared)
        if "checked" in feeds.values():
            checked.update(eligible)
            successes.add("news")
        if set(feeds.values())!={"checked"}:failures.add("news")

    # Send one news query at a time. Respect an explicit limit for the rest of the check.
    stopped = None
    deadline = time.monotonic() + 660
    started = False

    def search(url):
        nonlocal stopped, started
        if stopped:
            return None
        if time.monotonic() >= deadline:
            stopped = "deadline"
            return None
        if started:
            time.sleep(1.5)
        started = True
        try:
            return _read("news", url, companies, now)
        except HTTPError as exc:
            if exc.code in (401, 403, 429):
                stopped = "rate-limit" if exc.code == 429 else "access"
            raise

    with ThreadPoolExecutor(max_workers=5) as pool, ThreadPoolExecutor(max_workers=1) as news:
        jobs = {}
        missed = {ticker for source in previous.get("sources", []) if source["id"] == "news"
                  for ticker in source.get("missedTickers", [])}
        if direct:
            requests = ((k,row["url"]) for k,row in SOURCES.items() if k!="news" and (k not in ISSUERS or ISSUERS[k] in active))
        elif discovery:
            requests = _discovery_requests(eligible, missed, sector)
        else:
            requests = sorted(_requests(True) if focused else _requests(), key=lambda pair:
                              -len(missed.intersection(batches.get(pair[1], ()))))
        for key, url in requests:
            op = (news.submit(search, url) if key == "news"
                  else pool.submit(_read, key, url, companies, now))
            jobs[op] = (key, url)
        for job in as_completed(jobs):
            key, url = jobs[job]
            try:
                result = job.result()
                if result is None:
                    failures.add(key)
                    continue
                rows, partial = result
            except Exception as error:
                # Never publish upstream errors, response bodies or request details.
                print(key, _category(error))
                failures.add(key)
                continue
            successes.add(key)
            if key == "news":
                checked.update(batches.get(url, ()))
            if partial:
                failures.add(key)
            for row in rows:
                if discovery and not classify_event(row):
                    continue
                seen = first_seen.get(row["id"])
                if seen and seen >= row["published"]:
                    row["firstSeen"] = seen
                current = accepted[key].get(row["id"])
                if not current or (row["published"], row["title"]) > (current["published"], current["title"]):
                    accepted[key][row["id"]] = row


    def order(item):
        return item["published"], item["id"]

    sources, history = [], []
    for key, source in SOURCES.items():
        if (focused or discovery) and key in ISSUERS and ISSUERS[key] not in active:
            continue
        events[key].update(accepted[key])
        if focused and key in ("news","resources","compounders","pulse"):
            events[key]={k:v for k,v in events[key].items() if v["tickers"]}
        observed = set(accepted[key])
        if key == "news":
            events[key], observed = _syndication(events[key], observed)
        # Prevent a high-volume ticker from crowding out smaller issuers.
        selected = []
        by_ticker = {}
        general_slots = SECTOR_LIMIT if sector else 0
        limit = len(news_scope) * NEWS_PER_COMPANY + general_slots if key == "news" else MAX_PER_SOURCE
        for item in sorted(events[key].values(), key=order, reverse=True):
            if key == "news":
                if not item["tickers"]:
                    if not general_slots:
                        continue
                    general_slots -= 1
                elif all(by_ticker.get(t, 0) >= NEWS_PER_COMPANY for t in item["tickers"]):
                    continue
            selected.append(item)
            for ticker in item["tickers"]:
                by_ticker[ticker] = by_ticker.get(ticker, 0) + 1
            if len(selected) >= limit:
                break
        history.extend(selected)
        count = sum(item["id"] in observed for item in selected)
        status = "failed" if key not in successes else "partial" if key in failures else "ok"
        coverage = {}
        if key == "news":
            coverage = dict(checkedTickers=sorted(news_scope & checked), missedTickers=sorted(news_scope - checked))
            if expanded:
                coverage["scope"]="companies"
            if discovery and stopped and coverage["missedTickers"]:
                coverage["searchStop"] = stopped
            if feeds:
                coverage["publisherFeeds"]=feeds
                source=RSS_SOURCE
            if coverage["missedTickers"] and status == "ok":
                status = "partial"
        sources.append(dict(source, id=key, status=status, count=count, **coverage,
                            lastSuccess=_stamp(now) if status == "ok" else last.get(key)))
    if morning:
        observe.accept_market(_market_pass(now,history,shared))
    return {"events": sorted(history, key=order, reverse=True), "sources": sources}
