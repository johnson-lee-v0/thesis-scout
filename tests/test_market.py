"""Offline public data and quote isolation checks."""
from datetime import datetime, timezone
import json
import unittest
from unittest.mock import patch, MagicMock

from engine import market as m

NOW = datetime(2026, 12, 22, 22, 37, tzinfo=timezone.utc)
US = {"ticker": "CLS", "currency": "USD", "price": 230.11, "priceDate": "2026-12-16"}
CAD = {"ticker": "VUL.V", "currency": "CAD", "price": .50, "priceDate": "2026-12-21"}
TW = {"ticker": "2049.TW", "currency": "TWD", "price": 291.50, "priceDate": "2026-12-16"}


def report():
    return dict(Code="2049", Date="1151221", LowestPrice="350.00", HighestPrice="382.50",
                ClosingPrice="382.50", TradeVolume="25023666")


class MarketTests(unittest.TestCase):
    def test_public_scope(self):
        with patch.object(m, "_get", return_value=json.dumps([report()]).encode()) as get:
            quotes = m.collect([US, TW, CAD], {}, NOW)
        get.assert_called_once_with(m.TWSE)
        m.validate(quotes, [US, TW, CAD], NOW)
        self.assertIsNone(quotes["CLS"]["price"])
        self.assertEqual(quotes["CLS"]["status"], "review")
        self.assertEqual(quotes["2049.TW"]["price"], 382.5)
        self.assertEqual(quotes["2049.TW"]["date"], "2026-12-21")
        self.assertEqual(quotes["VUL.V"]["url"], m.TMX + "VUL")

    def test_no_us_collection_or_cache_in_publisher(self):
        old = {"market": {"CLS": m._checked(US, NOW.date(), 244, NOW)}, "asOf": NOW.isoformat()}
        with patch.object(m, "build_opener") as op:
            quotes = m.collect([US], old, NOW)
            op.assert_not_called()
        self.assertIsNone(quotes["CLS"]["price"])
        self.assertEqual(quotes["CLS"]["status"], "review")
        with self.assertRaises(ValueError):
            m.validate(old["market"], [US], NOW)

    def test_tw_basis(self):
        for change in [{"Date":"1151223"}, {"Code":"2330"}, {"ClosingPrice":"22"}, {"TradeVolume":"0"}]:
            with self.assertRaises(ValueError):
                m._tw(TW, [{**report(), **change}], NOW)

    def test_retained_quote_matches_source_and_basis(self):
        cached = m._tw(TW, [report()], NOW)
        older = dict(market={"2049.TW": cached}, asOf=NOW.isoformat())
        with patch.object(m, "_get", side_effect=OSError("no response")):
            row = m.collect([TW], older, NOW.replace(day=23))["2049.TW"]
            self.assertEqual(row["status"], "stale")
            self.assertEqual(row["price"], 382.5)
            self.assertNotIn("no response", str(row))
            self.assertIsNone(m.collect([TW], {"market": older["market"]}, NOW)["2049.TW"]["price"])
            cached["url"] = "https://example.com/quote"
            self.assertIsNone(m.collect([TW], older, NOW)["2049.TW"]["price"])
        self.assertEqual(m._retain(TW, cached, m._quote(TW, "failed", "basis"), NOW.isoformat())["status"], "failed")

    def test_bad_inputs_not_fetched(self):
        with patch.object(m, "build_opener") as op:
            for url in ("https://example.com/", m.TWSE + "?other", m.ALPACA_DOCS):
                with self.assertRaises(ValueError):
                    m._get(url)
            op.assert_not_called()
        for change in [dict(currency="CAD"), dict(ticker="CLS/other"), dict(ticker="CLS.TO")]:
            with self.assertRaises(ValueError):
                m._listing({**US, **change})
        self.assertIsNone(m._NoRedirect().redirect_request(None))

    def test_capture_size(self):
        result = MagicMock(status=200)
        result.geturl.return_value = m.TWSE
        result.read.return_value = b"x" * (m.MAX_BYTES + 1)
        with patch.object(m, "build_opener") as op:
            op.return_value.open.return_value.__enter__.return_value = result
            with self.assertRaises(ValueError):
                m._get(m.TWSE)

    def test_reject_public_schema_changes(self):
        row = m._tw(TW, [report()], NOW)
        for change in [dict(extra="no"), dict(currency="USD"), dict(price=float("inf")),
                       dict(date="2026-12-25"), dict(price=False), dict(status="fresh"),
                       dict(url=m.TMX + "CLS"), dict(reason="disallowed")]:
            with self.assertRaises(ValueError):
                m.validate({"2049.TW": {**row, **change}}, [TW], NOW)
        with self.assertRaises(ValueError):
            m.validate({}, [US], NOW)
