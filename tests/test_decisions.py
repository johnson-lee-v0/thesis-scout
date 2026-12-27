"""A new research generation must begin without inherited stock decisions."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest

from engine import evidence as ev, publish


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stamp = datetime(2026, 12, 26, 14, tzinfo=timezone.utc)
        cls.seed = publish.reset_seed(cls.stamp)

    def test_discovery_does_not_set_a_rating_or_target(self):
        publish.validate(self.seed, self.stamp)
        self.assertEqual(self.seed["generation"], "segments-v1")
        self.assertFalse(self.seed["baselines"])
        for ticker in ev.roster(self.seed):
            basis = ev.baseline(self.seed, ticker)
            self.assertIsNone(basis["date"])
            self.assertEqual(basis["decision"], "Discovery")
            self.assertFalse(ev.listing(self.seed, ticker))
            self.assertIsNone(ev.quote_request(self.seed, ticker))

    def test_reject_imported_decisions_even_with_the_right_issuer(self):
        t = next(iter(ev.roster(self.seed)))
        for key in ("decisions", "forecasts", "valuations", "baselines"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                publish.validate(dict(self.seed, **{key:{t:dict(decision="Watch")}}), self.stamp)
        for section in ("universe","notebook"):
            doc = deepcopy(self.seed)
            next(iter(doc[section].values()))["target"] = 123
            with self.assertRaises(ValueError):
                publish.validate(doc, self.stamp)

    def test_prior_baselines_are_dated_tests_only(self):
        t = next(iter(ev.roster(self.seed)))
        row = dict(date="2026-12-27", decision="Discovery", prediction="Repeat orders will rise.",
                   test="Compare volume for the same cohort.")
        doc = dict(self.seed, asOf="2026-12-28T14:00:00Z", baselines={t:row})
        ev.validate_baselines(doc)
        for change in (dict(date="2026-12-25"), dict(date="2026-12-29"), dict(decision="Buy"),
                       dict(target=50), dict(test=""), dict(prediction="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ev.validate_baselines(dict(doc, baselines={t:dict(row,**change)}))
        with self.assertRaises(ValueError):
            ev.validate_baselines(dict(doc, baselines={"INVALID":row}))


class DecisionArithmetic(unittest.TestCase):
    def test_independent_estimate_and_dated_quote(self):
        stamp = datetime(2026,12,26,tzinfo=timezone.utc)
        named = dict(metric="EV/EBITDA",period="FY27",forecast="Renewal volume",multiple="Peer median",
                     financials="Net obligations",risk="Utilization",listing="Common shares",sources=["Filing"],
                     base=10,basis=12,exit=10,claims=10,bearBasis=9,bearExit=8)
        blind = dict(recognized=False,reason="No identity",method="Cash hurdle",growth=10,exit=9,estimate=89)
        call = dict(named=named,blind=blind,decision="Watch",wait="Proof",price=80,currency="USD",
                    priceDate="2026-12-23",asOf="2026-12-24",priceSources=["Exchange"],target=110,
                    stress=62,reference=110,why="Compare orders",next="Next renewal cohort")
        def check(record):
            publish.validate_decisions(dict(companies=[],prospects=[dict(ticker="DEMO")],
                                       impacts=[],decisions={"DEMO":record}),stamp)
        check(call)
        for edit in (dict(priceDate="2026-12-25"),dict(currency="CAD"),dict(target=111),
                     dict(stress=65),dict(why=""),dict(blind=dict(blind,recognized=True)),
                     dict(blind=dict(blind,estimate=91)),dict(named=dict(named,claims=0))):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                check(dict(call,**edit))
