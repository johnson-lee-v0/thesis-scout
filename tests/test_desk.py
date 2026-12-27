"""Synthetic operating checks and independent financial review contracts."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest

from engine import desk, independent, publish


class NotebookTests(unittest.TestCase):
    def test_reporting_index_has_no_company_opinion(self):
        data = publish.reference_data()
        notes = data["notebook"]
        self.assertTrue(notes)
        self.assertLessEqual(notes.keys(), data["universe"].keys())
        for record in notes.values():
            self.assertLessEqual(record.keys(), {"cik", "annual", "latest"})
            self.assertGreater(record["cik"], 0)
            if "latest" in record:
                self.assertEqual(len(record["latest"]), 1)
            if "annual" in record:
                self.assertEqual(len(record["annual"]), 1)
                self.assertEqual(len(record["annual"][0]), 1)

    def test_business_view_has_no_price_or_rating(self):
        view = dict(view="Fleet managers renew more service contracts.",
                    signal="More workshops seek replacement parts.",
                    breaks="Buyers bring maintenance in house.", target=300, decision="Watch")
        objection = dict(challenge="Orders may cover only a scheduled shutdown.")
        case = desk.thesis(view, objection)
        self.assertEqual(case, dict(view=view["view"], contrary=objection["challenge"],
                                    early=view["signal"], falsifier=view["breaks"]))
        for key in ("view","signal","breaks"):
            with self.assertRaises(ValueError):
                desk.thesis(dict(view,**{key:""}), objection)
        with self.assertRaises(ValueError):
            desk.thesis(view, dict(challenge=""))

    def test_sparse_peers_and_missing_growth_use_industry_assumptions(self):
        sample = desk.sample([("a",1),("b",0),("c",None),("d",100)])
        self.assertEqual(sample["n"],2)
        record = dict(metric="P/E",base=10,facts=dict(trend=None,recent=None,margin=None,mid=None))
        model = desk.named("DEMO",record,(12,10,None),sample,desk.sample([]))
        self.assertEqual((model["forecast"],model["exit"],model["value"]),(11,12,132))
        self.assertFalse(model["direct"])

    def test_blind_cash_sensitivity_deducts_claims_once(self):
        record = dict(band=[100,110],price=90)
        basis = dict(base=10,claims=12)
        blind = dict(recognized=False,exit=10,growth=10)
        self.assertEqual(desk.economics(record,basis,blind),dict(sensitivity=98,belowAll=True))
        self.assertFalse(desk.economics(record,basis,dict(blind,recognized=True)))
        self.assertFalse(desk.economics(dict(record,band=None),basis,blind))

    def test_watch_threshold_is_separate_from_confirmation(self):
        for price,band,reason in ((91,[100,120],"Proof"),(100,[100,120],"Proof"),
                                  (101,[100,120],"Both"),(99,None,"Proof")):
            self.assertEqual(desk.watch_reason(price,band),reason)

    def test_require_blind_disclosure(self):
        for status in (True, None, "no"):
            with self.assertRaises(ValueError):
                independent.estimate({}, status)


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
