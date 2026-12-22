"""Delayed public closes. A quote never revises a reviewed price, call or target.

The US input is AYUSHKHAIRE's CC0 daily CSV collection. Pin one publication for
all names. The last row can be intraday, so gate on the publisher timestamp.
TWSE publishes a daily closing report. Canadian names link to the exchange for
verification and retain the dated review until an open quote source is available.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import date, datetime, time, timedelta, timezone
import io
import json
import math
import re
from threading import Event, Lock
import time as clock
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

US = ZoneInfo("America/New_York")
TAIWAN = ZoneInfo("Asia/Taipei")
UTC = timezone.utc
REPO = "AYUSHKHAIRE/all-stock-market-data-daily-updates"
HF = "https://huggingface.co"
CATALOGUE = f"{HF}/api/datasets/{REPO}"
FILES = f"{HF}/datasets/{REPO}"
TWSE = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TMX = "https://money.tmx.com/en/quote/"
PRICE_SOURCE = "AYUSHKHAIRE · Hugging Face"
MAX_BYTES = 4_000_000
MAX_SECONDS = 360
# Published NYSE abbreviated sessions. Unknown future dates default to 4pm ET.
SHORT = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}
REASONS = {
    "late": "Older than two weekdays",
    "report": "No completed session since the reviewed close",
    "missing": "Symbol missing from public coverage",
    "unavailable": "Daily feed unavailable",
    "basis": "Price basis changed or unverified. Check splits and corporate actions.",
    "canada": "Check the listing on TMX. No automated Canadian quote.",
    "unverified": "Quote could not be validated",
    "cache": "Prior close retained after an incomplete refresh",
}


class Rejected(ValueError):
    pass


def _require(condition, reason="unverified"):
    if not condition:
        raise Rejected(reason)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 < value <= 10_000_000


def _listing(company):
    symbol, unit = company["ticker"], company["currency"]
    if unit == "USD" and re.fullmatch(r"[A-Z][A-Z0-9]{0,8}(?:[.-][A-Z])?", symbol):
        vendor = symbol.replace(".", "-")
        path = f"{vendor[0]}/{vendor}.csv"
        return PRICE_SOURCE, f"{FILES}/blob/main/{path}", path
    if unit == "TWD" and re.fullmatch(r"[0-9]{4}\.TW", symbol):
        return "Taiwan Stock Exchange", TWSE, symbol[:-3]
    if unit == "CAD" and re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}\.(?:TO|V)", symbol):
        return "TMX Money", TMX + symbol.split(".")[0], None
    raise Rejected("missing")


def _close_time(day, unit):
    if unit == "TWD":
        return datetime.combine(day, time(13, 30), TAIWAN)
    return datetime.combine(day, time(13 if day.isoformat() in SHORT else 16), US)


def _old(day, now, unit):
    # A freshness limit, not a holiday calendar. Always show the actual date.
    here = now.astimezone(TAIWAN if unit == "TWD" else US).date()
    if (here - day).days > 7:
        return True
    return sum(1 for n in range(1, (here - day).days + 1)
               if (d := day + timedelta(days=n)).weekday() < 5 and _close_time(d, unit) <= now) > 2


def _quote(company, status, reason="", day=None, price=None):
    vendor, url, _ = _listing(company)
    return dict(status=status, reason=REASONS.get(reason, ""), price=price,
                date=day.isoformat() if day else None, currency=company["currency"],
                provider=vendor, url=url)


def _checked(company, day, price, now):
    unit = company["currency"]
    _require(_number(price) and day.weekday() < 5 and now >= _close_time(day, unit))
    _require(_number(company["price"]), "basis")
    anchor = date.fromisoformat(company["priceDate"])
    _require(day >= anchor, "report")
    if day == anchor:
        _require(abs(company["price"] - price) <= 0.011, "basis")
    if _old(day, now, unit):
        return _quote(company, "stale", "late", day, price)
    return _quote(company, "ok", "", day, price)


def _validate_row(row, company, now):
    _require(isinstance(row, dict) and set(row) == {
        "price", "currency", "date", "status", "provider", "url", "reason"})
    provider, url, _ = _listing(company)
    _require(row["provider"] == provider and row["url"] == url and row["currency"] == company["currency"])
    if row["status"] == "failed":
        _require(row["price"] is None and row["date"] is None and row["reason"] in REASONS.values())
        return
    _require(company["currency"] != "CAD")
    day = date.fromisoformat(row["date"])
    normal = _checked(company, day, row["price"], now)
    if row["status"] == "stale" and row["reason"] == REASONS["cache"]:
        normal.update(status="stale", reason=REASONS["cache"])
    _require(row == normal)


def validate(quotes, companies, now):
    """Validate against the original snapshot timestamp, never the wall clock."""
    _require(isinstance(quotes, dict) and set(quotes) == {c["ticker"] for c in companies})
    for company in companies:
        _validate_row(quotes[company["ticker"]], company, now)
    return True


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _get(url):
    # No redirects. Requests are built only from a fixed catalogue or issuer code.
    allowed = url in (CATALOGUE, TWSE) or re.fullmatch(
        re.escape(f"{HF}/api/resolve-cache/datasets/{REPO}/")
        + r"[a-f0-9]{40}/[A-Z]%2F[A-Z][A-Z0-9-]{0,10}\.csv", url)
    _require(allowed)
    req = Request(url, headers={"User-Agent": "ThesisScout/1.0 (+https://github.com/johnson-lee-v0/thesis-scout)"})
    with build_opener(_NoRedirect).open(req, timeout=12) as response:
        _require(response.status == 200 and response.geturl() == url)
        body = response.read(MAX_BYTES + 1)
        _require(0 < len(body) <= MAX_BYTES)
        return body


def _snapshot(now):
    doc = json.loads(_get(CATALOGUE))
    _require(doc["id"] == REPO and doc["cardData"]["license"] == "cc0-1.0")
    stamp = datetime.fromisoformat(doc["lastModified"].replace("Z", "+00:00"))
    _require(stamp.tzinfo is not None and stamp <= now and re.fullmatch("[0-9a-f]{40}", doc["sha"]))
    files = {f["rfilename"] for f in doc["siblings"]}
    _require(files)
    return (doc["sha"], stamp, files)


def _us(company, payload, cutoff, now):
    # A truncated, unfinished or missing last session cannot replace a reviewed price.
    columns, *lines = payload.decode("utf-8-sig").splitlines()
    names = columns.split(",")
    _require(len(names) == 6 and set(names) == {"open", "high", "low", "close", "timestamp", "volume"})
    anchor = date.fromisoformat(company["priceDate"])
    _require(cutoff >= _close_time(anchor, "USD") + timedelta(minutes=30), "report")
    # Only recent history is needed. An old review must be rebased explicitly.
    rows = csv.DictReader(io.StringIO("\n".join([columns] + lines[-2048:])))
    closes = []
    for row in rows:
        _require(None not in row and re.fullmatch(r"[0-9]{9,10}", row["timestamp"] or ""))
        stamp = datetime.fromtimestamp(int(row["timestamp"]), US)
        day = stamp.date()
        if day < anchor:
            continue
        _require(day.weekday() < 5 and stamp.time() == time(9, 30))
        _require(stamp <= cutoff)
        if cutoff < _close_time(day, "USD") + timedelta(minutes=30):
            continue
        low, opening, close, high = [float(row[k]) for k in ("low", "open", "close", "high")]
        _require(all(_number(n) for n in (low, opening, close, high)))
        _require(low <= close <= high and low <= opening <= high and 0 < float(row["volume"]) < 1e13)
        if closes:
            previous, prior = closes[-1]
            _require(previous < day)
            _require(0.55 < close / prior < 1.8, "basis")
        else:
            # A split-adjusted history would not match the original reviewed close.
            _require(day == anchor and abs(close - company["price"]) <= 0.011, "basis")
        closes.append((day, close))
    _require(closes, "report")
    day, close = closes[-1]
    return _checked(company, day, round(close, 4), now)


def _tw(company, rows, now):
    code = _listing(company)[2]
    matching = [r for r in rows if r["Code"] == code]
    _require(len(matching) == 1, "missing")
    row = matching[0]
    raw = row["Date"]
    _require(re.fullmatch("[0-9]{7}", raw))
    day = date(int(raw[:3]) + 1911, int(raw[3:5]), int(raw[5:]))
    close = float(row["ClosingPrice"])
    _require(0 < float(row["LowestPrice"]) <= close <= float(row["HighestPrice"]) and int(row["TradeVolume"]) > 0)
    _require(0.55 < close / company["price"] < 1.8, "basis")
    return _checked(company, day, close, now)


def _retain(company, old, new, asof):
    if not old or not isinstance(asof, str) or new["reason"] == REASONS["basis"]:
        return new
    try:
        _validate_row(old, company, datetime.fromisoformat(asof.replace("Z", "+00:00")))
        if old["price"] is not None and (new["price"] is None or new["date"] < old["date"]):
            return _quote(company, "stale", "cache", date.fromisoformat(old["date"]), old["price"])
    except (ValueError, KeyError, TypeError, OverflowError):
        pass
    return new


def collect(companies, previous, now=None):
    """Return one verified or explicitly unavailable price observation per listing."""
    now = now or datetime.now(UTC)
    deadline = clock.monotonic() + MAX_SECONDS
    quotes = {}
    stop = Event()
    lock = Lock()
    last = [0.0]

    try:
        snapshot = _snapshot(now) if any(c["currency"] == "USD" for c in companies) else None
    except Exception:
        snapshot = None
    try:
        taiwan = json.loads(_get(TWSE)) if any(c["currency"] == "TWD" for c in companies) else None
    except Exception:
        taiwan = None

    def one(c):
        try:
            _, _, path = _listing(c)
            if c["currency"] == "CAD":
                return _quote(c, "failed", "canada")
            _require(_number(c["price"]), "basis")
            if c["currency"] == "TWD":
                _require(taiwan is not None, "unavailable")
                return _tw(c, taiwan, now)
            _require(snapshot, "unavailable")
            revision, cutoff, files = snapshot
            _require(path in files, "missing")
            _require(cutoff >= _close_time(date.fromisoformat(c["priceDate"]), "USD") + timedelta(minutes=30), "report")
            with lock:
                _require(not stop.is_set() and clock.monotonic() < deadline, "unavailable")
                delay = last[0] + 0.45 - clock.monotonic()
                if delay > 0:
                    clock.sleep(delay)
                last[0] = clock.monotonic()
            url = f"{HF}/api/resolve-cache/datasets/{REPO}/{revision}/" + path.replace("/", "%2F")
            return _us(c, _get(url), cutoff, now)
        except HTTPError as exc:
            if exc.code in (401, 403, 429):
                stop.set()
            exc.close()
            return _quote(c, "failed", "unavailable")
        except Rejected as exc:
            return _quote(c, "failed", str(exc))
        except Exception:
            return _quote(c, "failed", "unavailable")

    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(one, c): c for c in companies}
        for job in as_completed(jobs):
            c = jobs[job]
            symbol = c["ticker"]
            quotes[symbol] = _retain(c, previous.get("market", {}).get(symbol), job.result(), previous.get("asOf"))
    validate(quotes, companies, now)
    return quotes
