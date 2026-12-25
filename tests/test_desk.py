"""Decision integrity checks for the issuer table and the reference marks."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest
from engine import closing
from engine import desk
from engine import independent
from engine import indexscan
from engine import publish
from engine import valuation


class NotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.when = datetime(2026, 12, 23, 6, tzinfo=timezone.utc)
        from engine import market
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
        self.assertEqual(self.doc["decisions"]["DECK"]["previous"]["band"], [90,137.83])

    def test_all_companies_challenged(self):
        doc = self.doc
        src = doc["outlooks"]
        ndx, rerun = src["nasdaq100"],src["reassessment"]
        self.assertEqual(len(rerun["challenges"]),601)
        self.assertEqual(len(ndx["cases"]),10)
        self.assertEqual(sum(r["sp500"] for r in ndx["rows"]),85)
        self.assertEqual(len(rerun["packets"]),410)
        self.assertEqual(sum("sensitivity" in b["recheck"] for b in doc["notebook"].values()),373)
        self.assertEqual({t for t,r in doc["decisions"].items() if r.get("sessionReview")}, set(src["closing"]["reviews"]))
        bad = deepcopy(doc)
        bad["notebook"]["UBER"]["recheck"]["sensitivity"] += 1
        with self.assertRaises(ValueError):
            desk.validate_pass(bad,self.when)

    def test_closing_edition(self):
        doc = self.doc
        calls = doc["decisions"]
        self.assertEqual(len(calls),556)
        self.assertEqual(len(doc["outlooks"]["closing"]["quotes"]),550)
        self.assertEqual({t for t,r in calls.items() if r["decision"]=="Buy"},{"TSM","INTU","EXPE"})
        self.assertEqual(calls["INTU"]["band"],[408.78,506.94])
        self.assertEqual(calls["EXPE"]["price"],239.17)
        self.assertEqual(calls["CMCSA"]["decision"],"Skip")
        self.assertEqual(calls["MSTR"]["band"],[49.30,54.78])
        self.assertNotIn("NBIS",calls)
        self.assertEqual(calls["PYPL"]["price"],55.615)
        for key,val in (("recognized",True),("isolated",False),("estimate",100),("period","CY2026")):
            changed=deepcopy(doc)
            changed["outlooks"]["closing"]["reviews"]["INTU"]["blind"][key] = val
            with self.assertRaises(ValueError):
                closing.prior_document(changed,self.when)
        for key,val in (("price",100),("date","2026-12-21"),("kind","matched"),("currency","CAD")):
            changed=deepcopy(doc)
            changed["outlooks"]["closing"]["quotes"]["EXPE"][key] = val
            with self.assertRaises(ValueError):
                closing.prior_document(changed,self.when)

    def test_industry_links(self):
        src = self.doc["outlooks"]
        rated = set(self.doc["notebook"])
        self.assertEqual(len(set(src["names"]) - rated), 44)
        self.assertEqual(len(set(src["names"]) | rated), 591)
        desk.validate_research(src, rated)
        for patch in ({"reading": -1}, {"group": 99}, {"tickers": ["UNKNOWN"]},
                      {"tickers": ["APP"]}, {"tickers": ["META", "META"]}, {"why": ""}):
            amended = deepcopy(src)
            amended["applications"][0].update(patch)
            with self.assertRaises(ValueError):
                desk.validate_research(amended, rated)

    def test_entry_before_confirmation(self):
        doc = closing.prior_document(self.doc, self.when)
        entry = doc["outlooks"]["entry"]
        self.assertEqual(set(entry["cases"]), set(doc["decisions"]))
        self.assertEqual(desk.watch_reason(91, [100,120]), "Proof")
        self.assertEqual(desk.watch_reason(100, [100,120]), "Proof")
        self.assertEqual(desk.watch_reason(101, [100,120]), "Both")
        self.assertEqual(desk.watch_reason(99, None), "Proof")
        for t in ("DECK", "CVS", "EXPE"):
            c = doc["decisions"][t]
            self.assertGreater(c["price"], c["alert"])
            self.assertLess(c["price"], c["band"][0])
            self.assertEqual((c["decision"], c["wait"]), ("Watch", "Proof"))
        self.assertEqual(doc["decisions"]["BKNG"]["wait"], "Price")
        self.assertEqual(doc["decisions"]["TSM"]["decision"], "Buy")
        for bad in ("signal", "view", "breaks"):
            amended = deepcopy(entry)
            del amended["cases"]["NOW"][bad]
            with self.assertRaises(ValueError):
                desk.validate_entry(amended, doc["notebook"], doc["decisions"], self.when)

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


class ReviewPathTests(unittest.TestCase):
    def setUp(self):
        self.case = dict(view="Customers will replace shoes in stores.", falsifier="Reorders require heavy discounts.")
        self.when = datetime(2026,12,23,tzinfo=timezone.utc).date()
        self.prior = dict(asOf="2026-12-21", currency="USD", price=80, target=90, band=[90,100],
                          alert=75, decision="Watch", wait="Proof", next="Q1 2027 order test")
        src = "https://www.sec.gov/"
        basis = dict(period="FY27", unit="USD per diluted share", method="Normalized EPS",
                     claims=0, sources=[src])
        self.review = dict(asOf="2026-12-23",decision="Buy",
            close=dict(date="2026-12-22", price=81, regular=True, verified=True, tradable=True,
                       source=src, actions=src, currency="USD"),
            named=dict(basis, reviewer="first", forecast=7.5, exit=12),
            blind=dict(basis, reviewer="second", forecast=10, exit=10, recognized=False, isolated=True),
            reconciliation=dict(basis, **self.case, reviewer="third", latestSession="2026-12-22",
                basisChecked=True, actionsChecked=True, verified=True,
                whyNow="Replacement orders can protect full-price volume.",
                loss="A shift in mix could cost one dollar of earnings.",
                disagreement="The second view assigns a higher margin to stores.",
                exitRule="Exit if reorders require clearance prices."))

    def test_can_buy_above_alert_before_report(self):
        approved = desk.decide(self.prior,self.review,self.case,self.when)
        self.assertEqual(approved["decision"],"Buy")
        self.assertEqual(approved["previous"],self.prior)
        self.assertEqual(approved["next"],"Q1 2027 order test")
        self.assertGreater(approved["price"],approved["alert"])
        self.assertIs(desk.decide(self.prior,None,self.case,self.when),self.prior)

    def test_waiting_and_alert_only_are_not_evidence(self):
        for section, field, value in (("close","verified",False),("close","tradable",False),
                ("close","date","2026-12-18"),("close","currency","CAD"),
                ("reconciliation","actionsChecked",False),("named","forecast",8),
                ("blind","recognized",True),("blind","isolated",False),("blind","reviewer","first"),
                ("reconciliation","latestSession","2026-12-21"),("reconciliation","view","Changed forecast")):
            bad=deepcopy(self.review)
            bad[section][field]=value
            with self.assertRaises(ValueError):
                desk.decide(self.prior,bad,self.case,self.when)
        with self.assertRaises(ValueError):
            desk.thesis(dict(view="Wait for confirmation at the next release.", signal=self.case["view"],
                             breaks=self.case["falsifier"]), dict(challenge=self.case["view"]))
