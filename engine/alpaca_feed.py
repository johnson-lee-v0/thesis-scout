"""Read-only US market data for the private edition. Never imported by the publisher."""
from datetime import date, datetime, time, timedelta
import json
import math
import os
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from engine import market

_CALENDAR = ("https://paper-api.alpaca.markets/v2/calendar", "https://api.alpaca.markets/v2/calendar")
_ASSETS = ("https://paper-api.alpaca.markets/v2/assets", "https://api.alpaca.markets/v2/assets")
_ACTIONS = "https://data.alpaca.markets/v1/corporate-actions"
_BARS = "https://data.alpaca.markets/v2/stocks/bars"
_VENUES = {"NYSE", "NASDAQ", "AMEX", "ARCA", "BATS", "NYSEARCA", "NYSEAMERICAN", "IEX"}
_BATCH = 50


def _get(endpoint, params):
    """No arbitrary paths, account endpoints, redirects or credentials in query strings."""
    market._require(endpoint in (*_CALENDAR, *_ASSETS, _ACTIONS, _BARS))
    query = urlencode(params)
    for name in ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY"):
        value = os.environ.get(name)
        market._require(value and value.isascii() and value.isprintable()
                        and value not in query and all(value not in str(v) for v in params.values()))
    url = endpoint + "?" + query
    req = Request(url, method="GET", headers={"Accept": "application/json"})
    req.add_header("APCA-API-KEY-ID", os.environ["APCA_API_KEY_ID"])
    req.add_header("APCA-API-SECRET-KEY", os.environ["APCA_API_SECRET_KEY"])
    limit = 24_000_000 if endpoint in _ASSETS else market.MAX_BYTES
    with build_opener(market._NoRedirect).open(req, timeout=20) as response:
        market._require(response.status == 200 and response.geturl() == url)
        raw = response.read(limit + 1)
        market._require(0 < len(raw) <= limit)
        return json.loads(raw)


def _pages(endpoint, params, field):
    seen = set()
    for _ in range(100):
        page = _get(endpoint, params)
        market._require(isinstance(page, dict) and isinstance(page.get(field), dict))
        yield page[field]
        cursor = page.get("next_page_token")
        if cursor is None:
            return
        market._require(isinstance(cursor, str) and 0 < len(cursor) <= 2048 and cursor not in seen)
        seen.add(cursor)
        params = params.copy()
        params["page_token"] = cursor
    raise market.Rejected("unavailable")


def _session(now, live):
    today = now.date()
    start = today - timedelta(days=10)
    rows = _get(_CALENDAR[live], {"start": start.isoformat(), "end": today.isoformat()})
    market._require(isinstance(rows, list))
    closes = {}
    for row in rows:
        day = date.fromisoformat(row["date"])
        # 'close' is in Eastern time. 'session_close' includes extended trading.
        clock = time.fromisoformat(row["close"])
        market._require(start <= day <= today and day.weekday() < 5 and day not in closes
                        and time(9, 30) < clock <= time(16))
        closes[day] = datetime.combine(day, clock, market.US)
    complete = [stamp for stamp in closes.values() if stamp + timedelta(minutes=30) <= now]
    market._require(complete)
    return max(complete)


def _active(symbols, live):
    rows = _get(_ASSETS[live], {"asset_class": "us_equity", "status": "active"})
    market._require(isinstance(rows, list))
    allowed = set()
    seen = set()
    for row in rows:
        symbol = row["symbol"]
        if symbol not in symbols:
            continue
        if (symbol not in seen and row.get("class") == "us_equity"
                and row.get("status") == "active" and row.get("tradable") is True
                and row.get("exchange") in _VENUES):
            allowed.add(symbol)
        else:
            allowed.discard(symbol)
        seen.add(symbol)
    return allowed


def _changed(anchors, today):
    """Use process dates for coverage. The feed can lag corporate announcements."""
    params = {"symbols": ",".join(anchors), "start": min(anchors.values()).isoformat(),
              "end": today.isoformat(), "limit": 1000}
    changed = set()
    for groups in _pages(_ACTIONS, params, "corporate_actions"):
        for category, rows in groups.items():
            market._require(isinstance(rows, list))
            if category == "cash_dividends":
                continue
            for row in rows:
                symbols = {v for k, v in row.items() if k == "symbol" or k.endswith("_symbol")}
                # An event with no identifiable party cannot be safely attributed.
                market._require(any(symbols))
                dates = [date.fromisoformat(row[k]) for k in ("process_date", "effective_date", "ex_date")
                         if row.get(k)]
                for symbol in symbols.intersection(anchors):
                    if not dates or max(dates) >= anchors[symbol]:
                        changed.add(symbol)
    return changed


def _bar(company, rows, close, now):
    market._require(isinstance(rows, list) and rows, "missing")
    market._require(len(rows) == 1)
    bar = rows[0]
    stamp = datetime.fromisoformat(bar["t"].replace("Z", "+00:00"))
    market._require(stamp.utcoffset() is not None and
                    stamp.astimezone(market.US) == datetime.combine(close.date(), time.min, market.US))
    market._require(all(market._number(bar[k]) for k in ("o", "h", "l", "c"))
                    and bar["l"] <= bar["o"] <= bar["h"] and bar["l"] <= bar["c"] <= bar["h"]
                    and type(bar["v"]) in (int, float) and math.isfinite(bar["v"]) and bar["v"] > 0)
    if "price" in company:
        anchor = company["price"]
        market._require(market._number(anchor), "basis")
        market._require(0.55 < bar["c"] / anchor < 1.8, "basis")
        if close.date().isoformat() == company["priceDate"]:
            market._require(abs(bar["c"] - anchor) <= 0.011, "basis")
    if market._old(close.date(), now, "USD"):
        return market._quote(company, "stale", "late", close.date(), bar["c"])
    return market._quote(company, "ok", day=close.date(), price=bar["c"])


def _batch(symbols, companies, quotes, close, now):
    changed = _changed({s: date.fromisoformat(companies[s]["priceDate"]) for s in symbols}, now.date())
    for symbol in changed:
        quotes[symbol] = market._quote(companies[symbol], "failed", "action")
    wanted = [s for s in symbols if s not in changed]
    if not wanted:
        return
    # At least 30 minutes have elapsed. Request only the completed day,
    # keeping the end outside the latest 15 minutes even with delayed SIP.
    start = datetime.combine(close.date(), time.min, market.US)
    params = {"symbols": ",".join(wanted), "adjustment": "raw", "feed": "sip", "asof": "-",
              "timeframe": "1Day", "start": start.isoformat(), "end": close.isoformat(), "limit": 1000}
    bars = {s: [] for s in wanted}
    for page in _pages(_BARS, params, "bars"):
        for symbol, rows in page.items():
            market._require(symbol in bars and isinstance(rows, list))
            bars[symbol].extend(rows)
    for symbol in wanted:
        company = companies[symbol]
        try:
            quotes[symbol] = _bar(company, bars[symbol], close, now)
        except market.Rejected as exc:
            quotes[symbol] = market._quote(company, "failed", str(exc))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            quotes[symbol] = market._quote(company, "failed", "unverified")


def collect(companies, now, live=False):
    """Return only new observations or fixed failure records, with no account data."""
    by_symbol = {c["ticker"]: c for c in companies}
    market._require(type(live) is bool and now.utcoffset() is not None)
    market._require(all(c["currency"] == "USD" and market._listing(c)[2] == s
                        for s, c in by_symbol.items()))
    quotes = {s: market._quote(c, "failed", "unavailable") for s, c in by_symbol.items()}
    if not by_symbol:
        return quotes
    now = now.astimezone(market.US)
    try:
        close = _session(now, live)
        active = _active(by_symbol, live)
    except Exception:
        # Never propagate remote bodies, HTTP errors or request details to the UI.
        return quotes
    candidates = []
    for symbol, company in by_symbol.items():
        if symbol not in active:
            quotes[symbol] = market._quote(company, "failed", "listing")
        elif date.fromisoformat(company["priceDate"]) > close.date():
            quotes[symbol] = market._quote(company, "failed", "report")
        else:
            candidates.append(symbol)
    for index in range(0, len(candidates), _BATCH):
        try:
            _batch(candidates[index:index + _BATCH], by_symbol, quotes, close, now)
        except Exception:
            # Missing or malformed pages leave this batch unavailable.
            continue
    return quotes
