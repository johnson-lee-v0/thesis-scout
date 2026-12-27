"""Discover candidate IR documents. A link is never proof of its contents."""
from datetime import datetime
from html.parser import HTMLParser
import re
from urllib.parse import unquote, urljoin, urlsplit

import guard


# Issuer-specific investor sites cited in the public research and review log.
# Never build a domain from a ticker, search result or worker URL.
SITES = {
    "01810.HK": "https://ir.mi.com/",
    "2344.TW": "https://www.winbond.com/hq/about-winbond/investor/investor-conference/",
    "2360.TW": "https://www.chromaate.com/en/investors/financial_reports",
    "ADI": "https://investor.analog.com/",
    "ALAB": "https://ir.asteralabs.com/",
    "AMAT": "https://ir.appliedmaterials.com/",
    "ANT": "https://investor.anthropic.com/",
    "ARM": "https://investors.arm.com/",
    "ASML": "https://investor.asml.com/",
    "CARG": "https://investors.cargurus.com/",
    "CDNS": "https://investor.cadence.com/",
    "CECO": "https://investors.cecoenviro.com/",
    "CEG": "https://investors.constellationenergy.com/",
    "CMCSA": "https://www.cmcsa.com/",
    "CRWD": "https://ir.crowdstrike.com/",
    "FTNT": "https://investor.fortinet.com/",
    "INTU": "https://investors.intuit.com/",
    "ISRG": "https://isrg.intuitive.com/",
    "KLAC": "https://ir.kla.com/",
    "LITE": "https://investor.lumentum.com/",
    "MANU": "https://ir.manutd.com/",
    "MDLN": "https://ir.medline.com/",
    "META": "https://investor.atmeta.com/",
    "MRVL": "https://investor.marvell.com/",
    "MU": "https://investors.micron.com/",
    "NVDA": "https://investor.nvidia.com/",
    "NXPI": "https://investors.nxp.com/",
    "OKTA": "https://investor.okta.com/",
    "OSPN": "https://investors.onespan.com/",
    "PANW": "https://investors.paloaltonetworks.com/",
    "RBRK": "https://ir.rubrik.com/",
    "RKLB": "https://investors.rocketlabcorp.com/",
    "RMBS": "https://investor.rambus.com/",
    "SAIL": "https://investor.sailpoint.com/",
    "SMWB": "https://ir.similarweb.com/",
    "SNDK": "https://investor.sandisk.com/",
    "SSP": "https://ir.scripps.com/",
    "TER": "https://investors.teradyne.com/",
    "TXN": "https://investor.ti.com/",
    "U": "https://investors.unity.com/",
    "YEXT": "https://investors.yext.com/",
    "YOU": "https://ir.clearme.com/",
    "ZS": "https://ir.zscaler.com/"
}


# Reviewed same-host landing pages. Do not enable automatic redirects.
_LANDINGS = {
    "RBRK": "overview/default.aspx", "OKTA": "overview/default.aspx",
    "ANT": "overview/default.aspx", "CDNS": "overview/default.aspx",
    "LITE": "overview/default.aspx", "MU": "overview/default.aspx",
    "U": "overview/default.aspx", "META": "home/default.aspx",
    "NVDA": "home/default.aspx", "RMBS": "investor-home/default.aspx",
}


def landing(ticker):
    return SITES[ticker] + _LANDINGS.get(ticker, "")


def approved(ticker, url):
    """Accept only canonical HTTPS URLs on this issuer's exact, reviewed host."""
    if not isinstance(ticker, str) or ticker not in SITES or not isinstance(url, str):
        return False
    host = urlsplit(SITES[ticker]).netloc
    origin = "https://" + host
    if host not in guard.HOSTS or not url.startswith(origin + "/") or len(url) > 360:
        return False
    path = url[len(origin):]
    # Allow literal plus and encoded spaces/parentheses in asset names. Do
    # not permit encoded separators, double escapes, queries or credentials.
    if not re.fullmatch(r"(?:[a-zA-Z0-9_./+()~-]|%2[089Bb])+", path):
        return False
    return ("//" not in path and not {".", ".."}.intersection(path.split("/"))
            and not guard.PRIVATE.search(url) and not guard.SENSITIVE.search(url))


def _resolve(ticker, parent, href):
    if not href or len(href) > 370 or href.startswith("//") or re.search(r"[\s\\?\x00-\x1f\x7f]", href):
        return None
    # Store the document URL. Page coordinates belong in the citation locator.
    href = re.sub(r"#page=[1-9][0-9]{0,3}$", "", href, flags=re.I)
    if not href or "#" in href:
        return None
    url = href if ":" in href else urljoin(parent, href)
    if url != parent and approved(ticker, url):
        return url
    return None


def _words(text):
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def mirror(t, url):
    """Issuer-hosted EDGAR HTML, identified by issuer, accession and period."""
    if not approved(t, url):
        return None
    return re.fullmatch(r"/sec-filings/all-sec-filings/content/([0-9]{10})-([0-9]{2})-([0-9]{6})/"
                        + re.escape(t.lower()) + r"-(20[0-9]{6})[.]html?", urlsplit(url).path, re.I)


def index_url(ticker, form):
    section = {"10-K":"annual-reports", "10-Q":"quarterly-reports"}[form]
    return urljoin(SITES[ticker], "/sec-filings/" + section)


class _FilingDates(HTMLParser):
    """Accept a date and original filing anchor from the very same visible row."""
    def __init__(self, url, form):
        super().__init__()
        self.url, self.form = url, form
        self.matches = []
        self.inside = self.invalid = False
        self.cell = self.link = None
        self.skip = []

    def handle_starttag(self, tag, attrs):
        attrs_map = dict(attrs)
        if self.skip or tag in ("script", "style", "template", "noscript") or "hidden" in attrs_map or (
                attrs_map.get("aria-hidden") == "true" or
                re.search(r"display\s*:\s*none|visibility\s*:\s*hidden",attrs_map.get("style") or "",re.I)):
            if tag not in ("br","img","meta","input","link","hr","source","wbr"):
                self.skip.append(tag)
            return
        if tag == "tr":
            self.invalid = self.inside
            self.inside = True
            self.dates, self.anchors = [], []
            self.cell = self.link = None
        if not self.inside:
            return
        if tag == "td":
            self.invalid |= self.cell is not None
            self.cell = (attrs_map.get("class") or "").split()
            self.parts = []
        if tag == "a" and self.cell and "spr-sec-form" in self.cell:
            href = attrs_map.get("href")
            if len(attrs_map) != len(attrs) or href not in (self.url, urlsplit(self.url).path):
                self.invalid = True
            self.link = []

    def handle_data(self, data):
        if self.inside and not self.skip:
            if self.cell and "spr-sec-date" in self.cell:
                self.parts.append(data)
            if self.link is not None:
                self.link.append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
            return
        if not self.inside:
            return
        if tag == "a" and self.link is not None:
            self.anchors.append("".join(self.link).strip())
            self.link = None
        elif tag == "td":
            if self.cell and "spr-sec-date" in self.cell:
                self.dates.append("".join(self.parts).strip())
            self.cell = None
        elif tag == "tr":
            if not self.invalid and self.anchors == [self.form] and self.cell is None:
                self.matches.append(self.dates)
            self.inside = False


def index_date(ticker, form, url, markup):
    if not mirror(ticker, url) or form not in ("10-Q", "10-K") or not isinstance(markup, str):
        return ""
    parser = _FilingDates(url, form)
    try:
        parser.feed(markup)
        parser.close()
        ((stamp,),) = parser.matches
        if re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{2}", stamp):
            return datetime.strptime(stamp, "%m/%d/%y").date().isoformat()
    except (ValueError, AssertionError):
        pass
    return ""


def results_release(t, url):
    return approved(t, url) and re.fullmatch(
        r"/news-events/press-releases/detail/[0-9]{1,9}/[a-z0-9-]*(?:fourth-quarter|q4)[a-z0-9-]*",
        urlsplit(url).path, re.I)


def _kind(url, label, home):
    path = unquote(urlsplit(url).path).lower().rstrip("/")
    title = _words(label)
    filename = _words(path.rsplit("/", 1)[-1])
    # Investor sites also serve documents via Drupal nodes and static file IDs.
    if path.endswith(".pdf") or re.search(r"/node/\d+/pdf$|/static-files/[0-9a-f]{8}"
                                          r"(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", path):
        description = title + " " + filename
        if re.search(r"\b(?:fact ?sheets?|annual ?reports?|10 ?[kq]|20 ?f|40 ?f|proxy|"
                     r"prepared ?(?:remarks?|comments?|scripts?)|(?:share|stock)holders? meeting)\b",
                     description):
            return None
        # Intuit labels its Earnings_Script assets as Transcript. Only an
        # explicit label qualifies a script for inspection for live Q&A.
        if re.search(r"\btranscripts?\b", title):
            return "transcript"
        if re.search(r"\bscripts?\b", description):
            return None
        if re.search(r"\btranscripts?\b", filename):
            return "transcript"
        if re.search(r"\b(?:presentations?|slides?|decks?|investor ?day)\b", description):
            return "deck"
        return None
    if not home or re.search(r"/(?:sec-filings|press-releases?|detail|rss)(?:/|$)", path):
        return None
    leaf = re.sub(r"/(?:default|index)\.(?:aspx?|html?)$", "", path).rsplit("/", 1)[-1]
    if "." in leaf and not re.search(r"\.(?:aspx?|html?)$", leaf):
        return None
    for value in (title, _words(leaf.split(".")[0])):
        if re.search(r"\b(?:investor|analyst|capital markets) days?\b", value):
            return "investor_day"
        if value in ("results", "earnings") or re.search(
                r"\b(?:(?:financial|quarterly|earnings) results|quarterly earnings|"
                r"earnings (?:calls|releases)|(?:quarterly|financial) reports)\b", value):
            return "results"
        if re.search(r"\bpresentations\b", value):
            return "presentations"
        if re.fullmatch(r"(?:view all |ir |investor |upcoming |past )?(?:events|calendar|events calendar)", value):
            return "events"
    return None


class _Anchors(HTMLParser):
    def __init__(self, ticker, parent):
        super().__init__()
        self.ticker = ticker
        self.parent = parent
        self.url = None
        self.found = {}
        self.skip = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript"):
            self.skip.append(tag)
        if self.skip:
            return
        if tag == "a":
            fields = dict(attrs)
            self.url = None
            if "hidden" not in fields and sum(k == "href" for k, _ in attrs) == 1:
                self.url = _resolve(self.ticker, self.parent, fields.get("href"))
            self.label = [fields.get("aria-label") or "", fields.get("title") or ""]
        elif self.url and tag == "img":
            self.label.append(dict(attrs).get("alt") or "")

    def handle_data(self, data):
        if self.url and not self.skip:
            self.label.append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
            return
        if tag == "a" and self.url:
            label = " ".join(self.label).strip()
            kind = _kind(self.url, label, self.parent in (SITES[self.ticker], landing(self.ticker)))
            if mirror(self.ticker, self.url):
                forms = set(re.findall(r"\b10-[KQ](?:/A)?\b", label))
                kind = forms.pop() if len(forms) == 1 and forms <= {"10-K", "10-Q"} else None
            if results_release(self.ticker, self.url.rstrip("/")) and "earnings release" in _words(label):
                self.url = self.url.rstrip("/")
                kind = "Q4 results"
            if kind:
                self.found.setdefault(self.url, kind)
            self.url = None


def links(ticker, parent_url, html_bytes):
    """Return distinct candidates in source order. Only homes emit landing pages."""
    if not approved(ticker, parent_url) or not isinstance(html_bytes, bytes):
        return []
    parser = _Anchors(ticker, parent_url)
    try:
        parser.feed(html_bytes.decode("utf-8-sig", errors="replace"))
        parser.close()
    except (AssertionError, ValueError):
        return []
    return [dict(url=url, kind=kind) for url, kind in parser.found.items()]
