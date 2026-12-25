"""Public pricing. US quotes are reserved for the personal Alpaca view.

A public build never reads credentials or republishes a private quote.
Review prices retain the original dates. TWSE reports stay independent.
"""
from datetime import date, datetime, time, timedelta, timezone
import json
import math
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

US = ZoneInfo("America/New_York")
TAIWAN = ZoneInfo("Asia/Taipei")
UTC = timezone.utc
ALPACA_DOCS = "https://docs.alpaca.markets/us/reference/stockbars"
TWSE = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TMX = "https://money.tmx.com/en/quote/"
PRICE_SOURCE = "Alpaca · private SIP close"
MAX_BYTES = 4_000_000
# Published NYSE abbreviated sessions. Unknown future dates default to 4pm ET.
SHORT = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}
REASONS = {
    "personal": "Historical review only. US closes refresh privately through Alpaca.",
    "listing": "No active tradable US listing confirmed. Check the successor before using a quote.",
    "action": "Corporate action requires a fresh listing and share basis check.",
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
        return PRICE_SOURCE, ALPACA_DOCS, symbol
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


def _review_only(company):
    # Price and date remain solely in the immutable company review.
    _listing(company)
    return dict(status="review", reason=REASONS["personal"], price=None, date=None,
                currency="USD", provider="Archived review",
                url="https://github.com/johnson-lee-v0/thesis-scout/blob/main/reviews.json")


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


def validate(quotes, companies, now, *, legacy=False):
    """Validate against the original snapshot timestamp, never the wall clock."""
    _require(isinstance(quotes, dict) and set(quotes) == {c["ticker"] for c in companies})
    for company in companies:
        row = quotes[company["ticker"]]
        if company["currency"] == "USD":
            if legacy and row.get("status") != "review":
                # Accept only old-format US metadata on migration. No old US bar
                # is EVER copied into the next edition or used to refresh a price.
                _require(set(row) == set(_quote(company, "failed", "personal")) and row["currency"] == "USD")
                _require(row["status"] in ("ok", "stale", "failed"))
                _require(row["price"] is None if row["status"] == "failed" else _number(row["price"]))
                continue
            _require(row == _review_only(company))
            continue
        _validate_row(row, company, now)
    return True


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _get(url):
    _require(url == TWSE)
    req = Request(url, headers={"User-Agent": "ThesisScout/1.0 (+https://github.com/johnson-lee-v0/thesis-scout)"})
    with build_opener(_NoRedirect).open(req, timeout=12) as response:
        _require(response.status == 200 and response.geturl() == url)
        body = response.read(MAX_BYTES + 1)
        _require(0 < len(body) <= MAX_BYTES)
        return body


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


def collect(companies, previous, now=None, *, active=None):
    """Return one verified or explicitly unavailable price observation per listing."""
    now = now or datetime.now(UTC)
    quotes = {}
    try:
        taiwan = json.loads(_get(TWSE)) if any(c["currency"] == "TWD" and (active is None or c["ticker"] in active) for c in companies) else None
    except Exception:
        taiwan = None
    for company in companies:
        symbol = company["ticker"]
        if company["currency"] == "USD":
            quotes[symbol] = _review_only(company)
        elif company["currency"] == "CAD":
            quotes[symbol] = _quote(company, "failed", "canada")
        else:
            try:
                _require(taiwan is not None and (active is None or symbol in active), "unavailable")
                result = _tw(company, taiwan, now)
            except Rejected as exc:
                result = _quote(company, "failed", str(exc))
            except Exception:
                result = _quote(company, "failed", "unavailable")
            quotes[symbol] = _retain(company, previous.get("market", {}).get(symbol), result, previous.get("asOf"))
    validate(quotes, companies, now)
    return quotes
