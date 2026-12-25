"""Regression tests for current decisions, prior editions and research boundaries."""
import unittest
from datetime import datetime, timezone
from copy import deepcopy
from engine import publish
from engine import valuation


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = dict(companies=[], prospects=[dict(ticker=t) for t in valuation.load("models.json")],
                       impacts=[], decisions=valuation.load("models.json"))
        cls.stamp = datetime(2026, 12, 23, tzinfo=timezone.utc)

    def test_current_calls(self):
        publish.validate_decisions(self.doc, self.stamp)
        leads = {r["ticker"] for r in valuation.load("themes.json")["prospects"]}
        self.assertEqual(set(self.doc["decisions"]), leads | {"NVDA", "HAS"})
        self.assertIsNone(self.doc["decisions"]["ZS"]["target"])
        self.assertEqual(self.doc["decisions"]["MDA.TO"]["currency"], "CAD")

    def test_reject_incomplete_or_misleading_call(self):
        for symbol, field, value in (("HAS", "priceDate", "2029-12-21"), ("TSM", "target", 600),
                                     ("ZS", "target", 218.93), ("AAPL", "wait", "Proof"),
                                     ("TRMB", "stress", 1), ("ADI", "why", "")):
            doc = deepcopy(self.doc)
            doc["decisions"][symbol][field] = value
            with self.assertRaises(ValueError):
                publish.validate_decisions(doc, self.stamp)
        for field, value in (("recognized", True), ("estimate", 1000)):
            doc = deepcopy(self.doc)
            doc["decisions"]["TSM"]["blind"][field] = value
            with self.assertRaises(ValueError):
                publish.validate_decisions(doc, self.stamp)
