"""Offline contract, provenance, session and price-basis checks."""
from datetime import datetime, timezone, date, time
import json
import unittest
from unittest.mock import patch, MagicMock

import market as m

NOW = datetime(2026, 12, 22, 22, 37, tzinfo=timezone.utc)
US = {"ticker": "CLS", "currency": "USD", "price": 230.11, "priceDate": "2026-12-16"}
CAD = {"ticker": "VUL.V", "currency": "CAD", "price": .50, "priceDate": "2026-12-21"}
TW = {"ticker": "2049.TW", "currency": "TWD", "price": 291.50, "priceDate": "2026-12-16"}
REV = "b" * 40
FILE = "C/CLS.csv"
CUTOFF = datetime(2026, 12, 21, 20, 25, tzinfo=timezone.utc)
TAPE = [(16, 230.11), (17, 239.36), (18, 243.80), (21, 242.77)]


def data(pairs=None):
    lines = ["low,high,close,open,volume,timestamp"]
    for day, price in pairs or TAPE:
        stamp = int(datetime.combine(date(2026, 12, day), time(9, 30), m.US).timestamp())
        lines.append(f"{price - 1},{price + 1},{price},{price},10000,{stamp}")
    return "\n".join(lines).encode()


def snapshot():
    return dict(id=m.REPO, cardData={"license": "cc0-1.0"}, sha=REV,
                lastModified=CUTOFF.isoformat(), siblings=[{"rfilename": FILE}])


def report():
    return dict(Code="2049", Date="1151221", LowestPrice="350.00", HighestPrice="382.50",
                ClosingPrice="382.50", TradeVolume="25023666")


def fixture(url):
    if url == m.CATALOGUE:
        return json.dumps(snapshot()).encode()
    if url == m.TWSE:
        return json.dumps([report()]).encode()
    if url.endswith(REV + "/C%2FCLS.csv"):
        return data()
    raise AssertionError("Unexpected request")


class MarketTests(unittest.TestCase):
    def test_delayed_closes_and_explicit_unavailability(self):
        with patch.object(m, "_get", side_effect=fixture) as get:
            quotes = m.collect([US, TW, CAD], {}, NOW)
        self.assertEqual(get.call_count, 3)
        m.validate(quotes, [US, TW, CAD], NOW)
        self.assertEqual(quotes["CLS"]["date"], "2026-12-18")
        self.assertEqual(quotes["CLS"]["status"], "ok")
        self.assertEqual(quotes["CLS"]["price"], 243.8)
        self.assertEqual(quotes["2049.TW"]["price"], 382.5)
        self.assertEqual(quotes["2049.TW"]["date"], "2026-12-21")
        self.assertEqual(quotes["VUL.V"]["status"], "failed")
        self.assertIsNone(quotes["VUL.V"]["price"])
        self.assertEqual(quotes["VUL.V"]["url"], m.TMX + "VUL")

    def test_no_partial_or_regressive_quote(self):
        later = {**US, "priceDate": "2026-12-21", "price": 240}
        with patch.object(m, "_get", side_effect=fixture) as get:
            row = m.collect([later], {}, NOW)["CLS"]
        self.assertEqual(get.call_count, 1)
        self.assertEqual(row["reason"], m.REASONS["report"])
        self.assertIsNone(row["date"])
        self.assertEqual(m._us(US, data(), NOW, NOW)["date"], "2026-12-21")
        old = m._us(US, data(), CUTOFF, NOW.replace(day=23))
        self.assertEqual(old["status"], "stale")

    def test_short_session_buffer(self):
        bars = data([(16, 230.11), (24, 235)])
        after = NOW.replace(day=24, hour=18, minute=31)
        self.assertEqual(m._us(US, bars, after, after)["date"], "2026-12-24")
        self.assertEqual(m._us(US, bars, after.replace(minute=29), after)["date"], "2026-12-16")

    def test_reject_split_basis_and_impossible_prices(self):
        for tape in ([(16, 115.05), (17, 125)], [(16, 230.11), (17, 115.06)],
                     [(16, 230.11), (17, -50)], [(16, 230.11), (16, 230.11)],
                     [(16, 230.11), (19, 235)], [(16, 230.11), (17, float("nan"))]):
            with self.assertRaises(ValueError):
                m._us(US, data(tape), CUTOFF, NOW)
        with self.assertRaises(ValueError):
            m._us(US, data().replace(b"close", b"adjusted"), CUTOFF, NOW)
        with self.assertRaises(ValueError):
            m._tw(TW, [{**report(), "Date": "1151223"}], NOW)
        with self.assertRaises(ValueError):
            m._tw(TW, [{**report(), "Code": "2330"}], NOW)

    def test_cached_quote_only_with_matching_guarded_fields(self):
        cached = m._us(US, data(), CUTOFF, NOW)
        older = dict(market={"CLS": cached}, asOf=NOW.isoformat())
        with patch.object(m, "_get", side_effect=OSError("no response")):
            row = m.collect([US], older, NOW.replace(day=23))["CLS"]
            self.assertEqual(row["status"], "stale")
            self.assertEqual(row["price"], 243.8)
            self.assertNotIn("no response", str(row))
            self.assertIsNone(m.collect([US], {"market": {"CLS": cached}}, NOW)["CLS"]["price"])
            cached["url"] = "https://example.com/quote"
            self.assertIsNone(m.collect([US], older, NOW)["CLS"]["price"])
        self.assertEqual(m._retain(US, cached, m._quote(US, "failed", "basis"),
                                   NOW.isoformat())["status"], "failed")

    def test_bad_inputs_not_fetched(self):
        with patch.object(m, "build_opener") as open_call:
            for url in ("https://example.com/", m.TWSE + "?other", m.CATALOGUE + "/other"):
                with self.assertRaises(ValueError):
                    m._get(url)
            open_call.assert_not_called()
        for change in (dict(currency="CAD"), dict(ticker="CLS/other"), dict(ticker="CLS.TO")):
            with self.assertRaises(ValueError):
                m._listing({**US, **change})
        self.assertIsNone(m._NoRedirect().redirect_request(None))

    def test_capture_size_and_licence(self):
        result = MagicMock(status=200)
        result.geturl.return_value = m.TWSE
        result.read.return_value = b"x" * (m.MAX_BYTES + 1)
        with patch.object(m, "build_opener") as op:
            op.return_value.open.return_value.__enter__.return_value = result
            with self.assertRaises(ValueError):
                m._get(m.TWSE)
        with patch.object(m, "_get", return_value=json.dumps({**snapshot(), "cardData": {"license": "other"}})):
            self.assertIsNone(m.collect([US], {}, NOW)["CLS"]["price"])

    def test_reject_public_schema_changes(self):
        row = m._us(US, data(), CUTOFF, NOW)
        for change in [dict(extra="no"), dict(currency="TWD"), dict(price=float("inf")),
                       dict(date="2026-12-25"), dict(price=False), dict(status="fresh"),
                       dict(url=m.TMX + "CLS"), dict(reason="disallowed")]:
            with self.assertRaises(ValueError):
                m.validate({"CLS": {**row, **change}}, [US], NOW)
        with self.assertRaises(ValueError):
            m.validate({}, [US], NOW)


if __name__ == "__main__":
    unittest.main()
