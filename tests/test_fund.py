"""No network, identities and economic checks for the active book."""
import copy
from datetime import timedelta
import unittest
import guard
import scout
from engine import evidence as ev, fund


class ResearchBook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=ev.replay(*(scout.read(ev.ROOT/f) for f in ev.PUBLIC))
        cls.cases=cls.doc["fund"]["cases"]
        cls.future=dict(cls.doc,asOf=(ev.when(cls.doc["asOf"])+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def test_universe_and_separation(self):
        self.assertEqual(len(self.cases),150)
        self.assertEqual(len(set(x["symbol"] for x in self.cases.values())),150)
        self.assertEqual(self.cases["TSM"]["symbol"],"2330.TW")
        self.assertEqual(self.cases["ASX"]["symbol"],"3711.TW")
        self.assertNotIn("GOOG",self.cases)
        self.assertIn("GOOGL",self.cases)
        self.assertIsNone(ev.quote_request(self.future,"TSM"))
        self.assertEqual(ev.listing(self.future,"TSM")["currency"],"TWD")

    def test_evidence(self):
        for row in self.cases.values():
            self.assertIn(row["review"],("limited","verified"))
            if row["review"]=="verified":
                for k in ("date","counterDate","clue","url","challenge","counterUrl"):
                    self.assertTrue(row.get(k),row["symbol"])
            self.assertLessEqual(row["date"],self.doc["fund"]["date"])
            self.assertLessEqual(row["counterDate"],self.doc["fund"]["date"])

    def test_models(self):
        for t,row in self.cases.items():
            v=row["model"]
            band=ev.listing(self.future,t).get("band")
            if not band:
                self.assertIsNone(row["risk"])
                continue
            totals=sorted([v["basis"]*v["multiple"]-v["claims"],v["second"]*v["other"]-v["claims"]])
            for a,b in zip(band,totals):self.assertLess(abs(a-b),.04,t)
            shock=row["shock"]
            if row["risk"] is not None:
                self.assertAlmostEqual(row["risk"],max(0,v["base"]*shock["factor"]*shock["exit"]-v["claims"]),delta=.006)

    def test_operating_cash(self):
        f=self.cases["INTU"]["financials"]
        self.assertEqual(f["fcf"],[987,599])
        self.assertAlmostEqual(f["incremental"],334/469,places=4)
        self.assertEqual(f["periods"],["2026-10-31","2025-10-31"])
        for t,x in self.cases.items():
            if x["symbol"].endswith(".TW"):self.assertIsNone(x["financials"])

    def test_packet(self):
        active=ev.history(self.future,"INTU")
        self.assertEqual(active["activeCase"],self.cases["INTU"])
        base=active["original"]
        self.assertEqual(base["prediction"],self.cases["INTU"]["claim"])
        self.assertIn(self.cases["INTU"]["due"],base["test"])
        self.assertTrue(all(x["reviewed"]>=self.doc["fund"]["started"] for x in active["previous"]))
        self.assertIn("Price check",ev.plan(self.future,self.doc)["candidates"]["INTU"]["reasons"])
        self.assertNotIn("activeCase",ev.roster(self.future)["INTU"])

    def test_score(self):
        r=dict(action="Monitor",judgment="Resolves",ticker="INTU",sources=["https://www.sec.gov/"],
               event="2026-12-24",publication="2026-12-24",confidence="Medium",reports=[],
               due="2027-05-01",finding="A comparable outcome was reported.",effect="Confirmed. Matched period and unit.",
               next="Inspect the following quarter.",prediction="A new claim with a fresh date.",counter="A rival could win the renewal.")
        when="2026-12-28T14:00:00Z"
        with self.assertRaises(ValueError):ev.record(self.future,r,when)
        r.update(event="2026-12-27",publication="2026-12-27")
        x=ev.record(self.future,r,when)
        self.assertEqual(len(fund.scored(self.future,"INTU",x["original"],[x])),1)
        self.assertFalse(fund.scored(self.future,"INTU",dict(x["original"],test="different"),[x]))
        self.assertIsNone(fund.outcome(dict(x,judgment="Context")))
        self.assertIn(x,scout.retain([], [x],{}))

    def test_no_implicit_change(self):
        fake=dict(self.doc,fund=copy.deepcopy(self.doc["fund"]))
        fake["fund"]["cases"]["INTU"]["claim"]="Changed"
        with self.assertRaises(ValueError):fund.validate(fake)
        raw=self.cases["INTU"]["url"]
        with self.assertRaises(guard.Blocked):guard._content(raw+"?new=unrelated",True)
