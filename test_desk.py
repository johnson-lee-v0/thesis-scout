"""Decision integrity checks for the issuer table and the reference marks."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest
import desk
import independent
import indexscan
import publish
import valuation


class NotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.when = datetime(2026, 12, 23, 6, tzinfo=timezone.utc)
        import market
        from unittest.mock import patch
        rows = valuation.load("reviews.json")
        with patch.object(market, "_get", side_effect=OSError):
            doc = valuation.build(rows, market.collect(rows, {}, cls.when), cls.when)
        doc.update(companies=rows, indexScan=indexscan.build(cls.when))
        doc.update(decisions=publish.decisions(doc))
        desk.extend(doc)
        cls.doc = doc

    def test_coverage(self):
        desk.validate(self.doc, self.when)
        notes = self.doc["notebook"]
        self.assertEqual(len(notes), 547)
        self.assertEqual(sum("latest" in r for r in notes.values()), 500)
        self.assertEqual(sum("model" in r for r in notes.values()), 410)
        self.assertEqual(sum("second" in r for r in notes.values()), 513)
        for t in ("ZS", "KMB", "VST", "FOXA", "LITE", "MRVL", "DASH", "AWK", "CHRW", "EQT"):
            self.assertIsNone(self.doc["decisions"][t]["band"])
        self.assertEqual(self.doc["decisions"]["TSM"]["band"], [413.42,465.68])
        self.assertEqual(self.doc["decisions"]["DECK"]["band"], [90,137.83])

    def test_industry_links(self):
        src = self.doc["outlooks"]
        rated = set(self.doc["decisions"])
        self.assertEqual(len(set(src["names"]) - rated), 44)
        self.assertEqual(len(set(src["names"]) | rated), 591)
        desk.validate_research(src, rated)
        for patch in ({"reading": -1}, {"group": 99}, {"tickers": ["UNKNOWN"]},
                      {"tickers": ["APP"]}, {"tickers": ["META", "META"]}, {"why": ""}):
            amended = deepcopy(src)
            amended["applications"][0].update(patch)
            with self.assertRaises(ValueError):
                desk.validate_research(amended, rated)

    def test_require_blind_disclosure(self):
        for status in (True, None, "no"):
            with self.assertRaises(ValueError):
                independent.estimate({}, status)

    def test_tamper(self):
        for name, key, value in (("model","forecast",99), ("second","recognized",True),
                                 ("second","estimate",100), ("own","n",25)):
            doc = deepcopy(self.doc)
            doc["notebook"]["DECK"][name][key] = value
            with self.assertRaises(ValueError):
                desk.validate(doc, self.when)
        for t in ("META","EXPE","ZS"):
            doc = deepcopy(self.doc)
            doc["decisions"][t]["band"] = [0,100]
            with self.assertRaises(ValueError):
                desk.validate(doc, self.when)
