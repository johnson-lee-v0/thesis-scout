"""Optional issuer evidence collected once, before reading. No link is a verdict."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import unquote_plus, urlsplit

from engine import call_sources, documents as doc, issuer_sites
from engine.evidence import TZ

DECK = "Issuer presentation"
SCRIPT = "Prepared remarks only"
CALL = "Issuer transcript candidate"
EXTERNAL = "Third-party call transcript"
LABELS = {DECK, SCRIPT, CALL, EXTERNAL}
# Keep malformed or oversized PDF work out of the process running the edition.
# No shell, filesystem inputs, inherited secrets, URLs or optional auto-install.
_PDF = """
from io import BytesIO
import json, resource, sys
resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
if sys.platform.startswith("linux"):
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2, 768 * 1024**2))
from pypdf import PdfReader
book = PdfReader(BytesIO(sys.stdin.buffer.read()))
if book.is_encrypted or not 1 <= len(book.pages) <= 350:
    raise ValueError
pages = []
size = 0
for page in book.pages:
    text = " ".join(page.extract_text().split())
    size += len(text)
    if size > 1500000:
        raise ValueError
    pages.append(text)
print(json.dumps(pages))
"""


def _pages(raw):
    if not raw.startswith(b"%PDF-") or len(raw) > doc.MAX_BYTES:
        return []
    try:
        result = subprocess.run([sys.executable, "-I", "-B", "-c", _PDF], input=raw,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={},
                                timeout=18, check=True)
        pages = json.loads(result.stdout)
        return pages if sum(map(len, pages)) >= 400 else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _event(page):
    """First-page event date is a lead. Never use it to infer a fiscal end."""
    found = set()
    for token in re.findall(r"\b[A-Za-z]{3,9} \d{1,2}, 20\d{2}\b|\b20\d{2}-\d\d-\d\d\b", page):
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
            try:
                found.add(datetime.strptime(token, fmt).date().isoformat())
            except ValueError:
                continue
    return found.pop() if len(found) == 1 else ""


def filename(url):
    return unquote_plus(urlsplit(url).path.split("/")[-1]).lower()


def script(url, cover=""):
    name = re.sub(r"[^a-z]+", " ", filename(url))
    return bool(re.search(r"\b(?:earnings script|prepared (?:remarks|script)|conference call remarks)\b",
                          name + " " + cover[:260], re.I))


def _current(lead, day):
    if not lead["event"]:
        return lead["form"] != EXTERNAL
    age = day - date.fromisoformat(lead["event"])
    return 0 <= age.days <= (550 if lead["form"] == DECK else 305)


def _source(t, name, lead):
    # These are event coordinates, not filed reports.
    return dict(ticker=t, issuer=name, form=lead["form"], url=lead["url"], event=lead["event"])


def _save(t, name, folder, lead, parts):
    if parts:
        text = "\n".join(doc._compact(p) for p in parts)
        source = _source(t, name, lead)
        saved = doc._store(folder, source, text)
        lead.update(sha256=saved["sha256"], retrieved=saved["retrieved"], count=len(parts))
    return lead


def _issuer(t, name, folder, day, deadline):
    start = issuer_sites.SITES[t]
    reader = doc._Reader(approved=lambda u: issuer_sites.approved(t, u),
                         seconds=min(90, deadline - time.monotonic()), requests=12)
    def page(url):
        try:
            return issuer_sites.links(t, url, reader.get(url))
        except doc.ERRORS:
            return []
    home = page(start)
    groups = {}
    for kind in ("investor_day", "results", "presentations", "events"):
        target = next((v["url"] for v in home if v["kind"] == kind), None)
        deck_found = any(item["kind"] == "deck" for k, group in groups.items()
                         if k != "results" for item in group)
        if target and not (kind in ("events", "presentations") and deck_found):
            groups[kind] = page(target)
    # Prefer the dedicated event and results archives to rotating home-page assets.
    groups["home"] = home
    out = []
    seen = set()
    for kind, limit in (("deck", 1), ("transcript", 2)):
        order = (("investor_day", "presentations", "home", "events", "results") if kind == "deck" else
                 ("results", "home", "events", "presentations", "investor_day"))
        candidates = [v["url"] for group in order for v in groups.get(group, []) if v["kind"] == kind]
        count = 0
        for url in dict.fromkeys(candidates):
            if count >= limit or time.monotonic() >= deadline:
                break
            key = filename(url)
            if key in seen:
                continue
            try:
                pages = _pages(reader.get(url))
            except doc.ERRORS:
                pages = []
            form = SCRIPT if script(url, pages[0] if pages else "") else DECK if kind == "deck" else CALL
            lead = dict(url=url, form=form, event=_event(pages[0]) if pages else "")
            if not _current(lead, day):
                continue
            if pages:
                digest = doc._sha("\n".join(pages).encode())
                if digest in seen:
                    continue
                seen.add(digest)
                if key.endswith(".pdf"):
                    seen.add(key)
            out.append(_save(t, name, folder, lead, pages))
            count += 1
    return out


def _calls(tickers, subjects, folder, day, deadline):
    reader = doc._Reader(approved=call_sources.approved, seconds=deadline-time.monotonic(),
                         requests=320, pace=0.5)
    out = {}
    for t in tickers:
        if reader.blocked or not reader.remaining or time.monotonic() >= deadline:
            break
        for record in call_sources.discover(t, reader.get):
            lead = dict(record)
            lead["event"] = lead.pop("date")
            if not _current(lead, day):
                continue
            try:
                paragraphs = call_sources.exchange(lead["url"], reader.get(lead["url"]))
            except doc.ERRORS:
                paragraphs = []
            out.setdefault(t, []).append(_save(t, subjects[t]["name"], folder, lead, paragraphs))
    return out


def collect(subjects, folder, cutoff):
    """One bounded pass. One paced reader per host. Leave gaps to the web reader."""
    day = cutoff.astimezone(TZ).date()
    deadline = time.monotonic() + 360
    issuers = sorted(set(subjects) & issuer_sites.SITES.keys())
    tickers = [t for t, s in subjects.items() if (s["indexed"] or t in issuers)
               and re.fullmatch(r"[A-Z]{1,6}(?:[.][A-Z])?", t)]
    if not (issuers or tickers):
        return {}
    # Vary the starting point to avoid permanent starvation on slow networks.
    def rotate(names):
        order = sorted(names)
        offset = int(cutoff.timestamp() // 3600) % (len(order) or 1)
        return order[offset:] + order[:offset]
    with ThreadPoolExecutor(max_workers=4) as pool:
        calls = pool.submit(_calls, rotate(tickers), subjects, folder, day, deadline)
        jobs = {t: pool.submit(_issuer, t, subjects[t]["name"], folder, day, deadline)
                for t in rotate(issuers)}
        results = {t: job.result() for t, job in jobs.items()}
        for t, leads in calls.result().items():
            results.setdefault(t, []).extend(leads)
    return {t: results[t] for t in sorted(results) if results[t]}


def validate(t, name, folder, leads, day):
    """Bind every stored page and transcript to the issuer in the sealed archive."""
    doc._check(isinstance(leads, list) and 1 <= len(leads) <= 5)
    seen = set()
    for lead in leads:
        url, form = lead["url"], lead["form"]
        fields = {"url", "form", "event"}
        doc._check(form in LABELS and url not in seen and _current(lead, day))
        seen.add(url)
        if form == EXTERNAL:
            fields.add("quarter")
            doc._check(call_sources.approved(url) and url.startswith(
                call_sources.ORIGIN + "/stocks/" + t.lower() + "/transcripts/"))
            doc._check(re.fullmatch(r"Q[1-4] 20\d\d", lead["quarter"])
                       and url.endswith("-" + lead["quarter"].replace(" ", "-").lower() + "/"))
        else:
            doc._check(issuer_sites.approved(t, url))
        if "sha256" in lead:
            fields.update(("sha256", "retrieved", "count"))
            saved = doc._read_body(folder, _source(t, name, lead))
            parts = saved["text"].split("\n")
            doc._check(all(saved[k] == lead[k] for k in ("sha256", "retrieved"))
                       and len(parts) == lead["count"])
            if form != EXTERNAL:
                doc._check(_event(parts[0]) == lead["event"] and (form == SCRIPT) == script(url, parts[0]))
        doc._check(set(lead) == fields)


def hints(leads):
    return [dict({k: lead[k] for k in ("url", "form", "event", "quarter", "count") if k in lead},
                 archived="sha256" in lead) for lead in leads]


def proof(work, case, slot, entry, passage, locator):
    """Return None for an independent web source, False for a mismatched stored source."""
    url = entry["url"]
    call = slot.startswith("call_")
    if script(url):
        return False
    for lead in case["dossier"].get("investor_relations", []):
        direct = url.split("#")[0] == lead["url"]
        if not direct and not (filename(url).endswith(".pdf") and filename(url) == filename(lead["url"])
                               and urlsplit(url).hostname == urlsplit(lead["url"]).hostname):
            continue
        if (call and lead["form"] in (DECK, SCRIPT)) or (not call and lead["form"] != DECK):
            return False
        if call and lead["event"]:
            lag = date.fromisoformat(lead["event"]) - date.fromisoformat(entry["period"])
            if not 0 <= lag.days <= 120 or lead["event"] > entry["date"]:
                return False
        if "sha256" not in lead:
            return None
        try:
            folder = Path(work) / "documents"
            doc._outside(folder)
            saved = doc._read_body(folder, _source(case["ticker"], case["name"], lead))
            doc._check(saved["sha256"] == lead["sha256"])
            secondary = lead["form"] == EXTERNAL
            pattern = r"\b(?:para|paragraph)" if secondary else r"\b(?:p|page|slide)"
            match = re.search(pattern + r"\.?\s*([1-9]\d{0,3})\b", entry["locator"], re.I)
            if not match:
                return False
            part = saved["text"].split("\n")[int(match[1])-1]
            if secondary:
                speaker, sep, part = part.partition(": ")
                if not sep or speaker.lower() == "operator" or speaker.casefold() not in locator.casefold():
                    return False
            return saved["sha256"][:24] if doc._compact(passage) in part else False
        except doc.ERRORS:
            return False
    return None
