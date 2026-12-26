"""Optional quarterly call leads. A listing cannot establish Q&A coverage."""
from datetime import date, datetime
from html.parser import HTMLParser
from http.client import HTTPException
import re
from zoneinfo import ZoneInfo


ORIGIN = "https://stockanalysis.com"
SYMBOL = r"[a-z]{1,6}(?:[.][a-z])?"
SLUG = r"[1-9][0-9]{0,9}-q[1-4]-20[0-9]{2}"
ADDRESS = re.compile(re.escape(ORIGIN) + rf"/stocks/{SYMBOL}/transcripts/(?:{SLUG}/)?")
EVENT = re.compile(
    r'\{fiscalYear:(20[0-9]{2}),detailSlug:"(' + SLUG + r')",'
    r'eventDate:"(20[0-9]{2}-[0-9]{2}-[0-9]{2})",eventTitle:"(Q[1-4] 20[0-9]{2})",')
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def approved(url):
    return isinstance(url, str) and ADDRESS.fullmatch(url) is not None


class _Index(HTMLParser):
    """Cross-check event metadata with the rendered link and its date button."""
    def __init__(self):
        super().__init__()
        self.canonical = []
        self.labels = set()
        self.dates = {}
        self.events = None
        self.symbols = []
        self.tag = self.key = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "link" and props.get("rel") == "canonical":
            self.canonical.append(props.get("href"))
        if tag in ("a", "button", "script"):
            self.tag = tag
            self.key = props.get("href" if tag == "a" else "aria-controls")
            self.parts = []

    def handle_data(self, data):
        if self.tag:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != self.tag:
            return
        text = "".join(self.parts).strip()
        if tag == "a":
            self.labels.add((self.key, text))
        elif tag == "button" and self.key and self.key.startswith("transcript-panel-"):
            self.dates.setdefault(self.key, set()).add(text)
        elif tag == "script" and "data:{transcripts:[" in text:
            # Read only the four event fields. Never execute embedded scripts.
            if self.events is not None:
                raise ValueError("Ambiguous transcript index")
            header, _, rows = text.partition("data:{transcripts:[")
            self.symbols = re.findall(r'\btranscriptsLinkSymbol:"([^"]+)"', header)
            self.events = EVENT.findall(rows.partition("],transcriptMeta:")[0])
        self.tag = None
        self.parts = []


def discover(ticker, get):
    """Read one public index. The date is the call date, not a publication timestamp."""
    if not isinstance(ticker, str) or not re.fullmatch(SYMBOL, ticker, re.ASCII | re.I):
        return []
    path = f"/stocks/{ticker.lower()}/transcripts/"
    url = ORIGIN + path
    page = _Index()
    try:
        data = get(url)
        if not isinstance(data, bytes) or len(data) > 4_000_000:
            return []
        page.feed(data.decode("utf-8"))
        page.close()
    except (AssertionError, HTTPException, OSError, ValueError):
        return []
    if page.canonical != [url] or page.symbols != [ticker.upper()] or not page.events:
        return []

    today = datetime.now(ZoneInfo("America/Toronto")).date()
    calls = {}
    for year, slug, event_date, quarter in page.events:
        link = path + slug + "/"
        if (quarter != slug.split("-", 1)[1].replace("-", " ").upper()
                or year != quarter[-4:] or (link, "Earnings Call: " + quarter) not in page.labels):
            continue
        try:
            day = date.fromisoformat(event_date)
        except ValueError:
            continue
        label = f"{MONTHS[day.month - 1]} {day.day}, {day.year}"
        if (day > today or abs(day.year - int(year)) > 1
                or page.dates.get("transcript-panel-" + slug) != {label}):
            continue
        lead = dict(url=ORIGIN + link, date=event_date, quarter=quarter,
                    form="Third-party call transcript")
        if calls.setdefault(quarter, lead) != lead:
            return []
    return sorted(calls.values(), key=lambda call: call["date"], reverse=True)[:2]


def _require(ok):
    if not ok:
        raise ValueError("Unrecognized call page")


class _Transcript(HTMLParser):
    """Only the visible article supplies words. Never use summaries or script text."""
    def __init__(self):
        super().__init__()
        self.canonical = []
        self.headings = []
        self.heading = False
        self.article = False
        self.hidden = []
        self.stack = []
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        classes = (props.get("class") or "").split()
        hidden = ("hidden" in props or "hidden" in classes or props.get("aria-hidden") == "true"
                  or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", props.get("style") or "", re.I))
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.append(tag)
            return
        if not self.stack:
            if tag in ("template", "noscript") or hidden and tag in ("div", "section", "main", "article", "h1"):
                self.hidden.append(tag)
                return
            if tag == "link" and props.get("rel") == "canonical":
                _require(len(props) == len(attrs))
                self.canonical.append(props.get("href"))
            if tag == "h1":
                self.heading = True
            if not (tag == "div" and props.get("role") == "article"
                    and props.get("aria-label") == "Full transcript"):
                return
            _require(not self.article)
            self.article = True
        # Match the provider's speaker block explicitly. Never carry an old
        # speaker across a malformed block or include a hidden replacement.
        _require(len(props) == len(attrs) and not hidden and "style" not in props)
        depth = len(self.stack)
        if depth == 1:
            _require(tag == "div")
            self.name = self.role = ""
            self.start = len(self.paragraphs)
        elif depth == 2 and tag == "div":
            _require(self.start == len(self.paragraphs) and not self.role)
            _require(("italic" if self.name else "font-bold") in classes)
            self.text = []
        elif depth == 2:
            _require(tag == "p" and self.name)
            self.sentences = []
        elif depth >= 3:
            _require(depth == 3 and self.stack[-1] == "p" and tag == "span"
                     and "transcript-sentence" in classes)
            self.text = []
        self.stack.append(tag)

    def handle_data(self, data):
        if self.hidden:
            return
        if not self.stack:
            if self.heading:
                self.headings.append(data.strip())
        elif self.stack[-1] == "span" or self.stack == ["div", "div", "div"]:
            self.text.append(data)
        else:
            _require(not data.strip())

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if not self.stack:
            if tag == "h1":
                self.heading = False
            return
        _require(self.stack.pop() == tag)
        if tag == "p":
            _require(self.sentences)
            self.paragraphs.append((self.name, self.role, " ".join(self.sentences)))
        elif tag == "span" or len(self.stack) == 2:
            text = " ".join("".join(self.text).split())
            _require(text)
            if tag == "span":
                self.sentences.append(text)
            elif self.name:
                self.role = text
            else:
                self.name = text
        elif len(self.stack) == 1:
            _require(self.start < len(self.paragraphs))


def _named(name):
    return (len(name.split()) >= 2 and all(any(c.isalpha() for c in part) for part in name.split())
            and all(c.isalpha() or c in " .'’-" for c in name)
            and not re.search(r"\b(analyst|unknown|unidentified|operator|speaker)\b", name, re.I))


def exchange(url, raw):
    """Return one speaker-prefixed paragraph per Q&A paragraph, numbered from one."""
    if (not approved(url) or url.endswith("/transcripts/") or not isinstance(raw, bytes)
            or len(raw) > 4_000_000):
        return []
    quarter = url.split("/")[-2].split("-", 1)[1].replace("-", " ").upper()
    page = _Transcript()
    try:
        page.feed(raw.decode("utf-8"))
        page.close()
    except (AssertionError, ValueError):
        return []
    if page.canonical != [url] or page.headings != ["Earnings Call: " + quarter] or page.stack:
        return []
    rows = page.paragraphs
    for i, (name, _, text) in enumerate(rows):
        if (name != "Operator" or not i or i + 2 >= len(rows)
                or not re.search(r"\b(first question|go first|first up|question[- ]and[- ]answer|Q&A)\b",
                                 text, re.I)):
            continue
        start = i + 1
        analyst, position, _ = rows[start]
        if not position.startswith("Analyst") or not _named(analyst):
            continue
        end = start
        while end < len(rows) and rows[end][:2] == rows[start][:2]:
            end += 1
        if end == len(rows) or not any("?" in r[2] for r in rows[start:end]):
            return []
        respondent, job, answer = rows[end]
        if not (_named(respondent) and respondent != analyst and job and not job.startswith("Analyst")
                and any(c.isalpha() for c in answer)):
            return []
        # Keep subsequent operator transitions in order. Omit the final sign-off.
        stop = len(rows) - 1 if rows[-1][0] == "Operator" else len(rows)
        return [f"{who}: {words}" for who, _, words in rows[start:stop]]
    return []
