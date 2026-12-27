"""Synthetic per-share models, matched quote dates and economic comparisons."""
from datetime import date
import unittest

from engine import valuation as v


class CompanyValue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [dict(ticker="DEMO",target=120,price=100,priceDate="2026-12-22",
                         reviewDate="2026-12-23",decision="Watch",currency="USD",blind=110,
                         valuation="Multiple of forecast earnings")]
        cls.models = dict(DEMO=dict(metric="P/E",basis=8,basisLabel="Forward EPS",exit=15,
                                    netDebtPerShare=0,reason="Matched earnings",method="Peer multiple"))
        cls.facts = dict(DEMO=dict(asOf="2026-12-22",end="2026-09-30",url="https://www.sec.gov/Archives/",
                                   basePrice=100,ps=4,pe=20,ev=12,pb=2,ebitdaPerShare=10,fcfMargin=12,
                                   earnings=dict(eps=5,method="Reported EPS",url=None),
                                   intrinsic=110,stress=70,history=[],context="Reported quarter"))
        cls.directory = dict(themes=[dict(name="Tools",tickers=["DEMO"],thesis="Replacement cycle",
                                          watch="Check age of installed base")],
                             navigation=[dict(name="Industry",children=["Tools"])],peers=[],
                             queries=dict(DEMO="Demonstrator",NEW="Newco"),
                             prospects=[dict(ticker="NEW",company="Newco",fund="Broad",theme="Tools",
                                             reason="Relevant operator",url="https://www.sec.gov/Archives/",
                                             asOf="2026-12-22")])

    def test_all_listings_in_themes_and_models(self):
        v.validate_inputs(self.rows,self.directory,self.facts,self.models)
        for bad in (dict(queries={}),dict(navigation=[]),dict(themes=[]),
                    dict(prospects=[dict(self.directory["prospects"][0],decision="Buy")])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                v.validate_inputs(self.rows,dict(self.directory,**bad),self.facts,self.models)
        for wrong in ([],[dict(name="Industry",children=["Missing"])],
                      [dict(name="Industry",children=["Tools","Tools"])]):
            with self.assertRaises(ValueError):
                v.validate_directory(dict(self.directory,navigation=wrong))

    def test_dated_checks_and_watch_reasons(self):
        asof = date(2026,12,23)
        watch = {"DEMO":dict(reason="Proof",why="Check the next renewal cohort.")}
        lead = dict(id="a"*24,title="Renewal terms",published="2026-12-22T00:00:00Z",
                    firstSeen="2026-12-22T08:00:00Z")
        case = dict(ticker="DEMO",company="Demonstrator",follow="DEMO",baseline="2026-12-20",
                    record="https://github.com/johnson-lee-v0/thesis-scout/blob/123456789abc/reviews.json#L1",
                    prior="Watch",priorTarget=120,test="Check renewals",lead=lead,eventDate="2026-12-21",
                    source=dict(label="Filing",url="https://www.sec.gov/Archives/one"),
                    observed="Revenue held",verdict="Context",impact="Usage fell",outcome="Ambiguous",
                    next="Check usage",reviewed="2026-12-23",decision="Watch",target=120,
                    model=self.rows[0]["valuation"],blind=110,currency="USD")
        v.validate_checks(self.rows,watch,[case],asof)
        for invalid in ({},dict(DEMO=dict(reason="Fast",why="A price move"))):
            with self.assertRaises(ValueError):
                v.validate_checks(self.rows,invalid,[case],asof)
        for change in (dict(verdict="Confirmed"),dict(baseline="2026-12-29"),dict(reviewed="2026-12-25"),
                       dict(lead=dict(lead,firstSeen="2026-12-12T10:20:00Z")),dict(follow="UNKNOWN"),
                       dict(decision="Retired"),dict(target=-1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                v.validate_checks(self.rows,watch,[dict(case,**change)],asof)
        with self.assertRaises(ValueError):
            v.validate_checks(self.rows,watch,[case,case],asof)

    def test_bad_model_fails_closed(self):
        for change in (dict(exit=100),dict(basisLabel="Forecast sales"),dict(netDebtPerShare=20)):
            with self.assertRaises(ValueError):
                v.validate_inputs(self.rows,self.directory,self.facts,dict(DEMO=dict(self.models["DEMO"],**change)))

    def test_earnings_multiple_and_exit_basis(self):
        for change in (dict(pe=15.23),dict(basePrice=101),dict(end="2027-01-01"),dict(stress=121)):
            with self.assertRaises(ValueError):
                v.validate_inputs(self.rows,self.directory,dict(DEMO=dict(self.facts["DEMO"],**change)),self.models)

    def test_reprice_ev_and_equity_separately(self):
        old = self.facts["DEMO"]
        for move in (-10,10):
            quote = dict(price=old["basePrice"]+move,date=old["asOf"],status="ok")
            moved = v.mark(self.rows[0],quote,old)["ratios"]
            self.assertAlmostEqual(moved["ev"]-old["ev"],move/old["ebitdaPerShare"])
            self.assertAlmostEqual(moved["ps"]/old["ps"],quote["price"]/old["basePrice"])

    def test_stale_quote_keeps_price_and_date_together(self):
        for quote in (dict(price=80,date="2026-12-21"),dict(price=None,date="2026-12-23")):
            result = v.mark(self.rows[0],quote,self.facts["DEMO"])
            self.assertEqual((result["price"],result["date"],result["source"]),(100,"2026-12-22","review"))

    def test_growth_with_multiple_contraction(self):
        q = {"price": 100, "ratios":{"ps": 5}}
        a = {"basis": 30, "metric": "P/S", "exit": 4, "netDebtPerShare": 0}
        b = v.bridge(a, q)
        self.assertEqual(b["direction"], "Contraction")
        self.assertAlmostEqual(b["growth"], .50)
        self.assertAlmostEqual((1 + b["growth"]) * (1 + b["shift"]), 1.20)
        self.assertAlmostEqual(b["implied"], 100/30)

    def test_direction_and_missing_basis(self):
        self.assertEqual(v.direction(.05), "Stable")
        self.assertEqual(v.direction(-.05), "Stable")
        self.assertEqual(v.direction(.1), "Expansion")
        self.assertIsNone(v.bridge({"metric": None}, {})["shift"])

    def test_ev_adjustment(self):
        q = {"price": 40, "date": "2026-12-22", "status": "ok"}
        f = dict(ps=2, pb=3, pe=None, basePrice=20, ev=12, ebitdaPerShare=2)
        result = v.mark({"priceDate": "2026-12-21"}, q, f)
        self.assertEqual(result["ratios"]["ev"],22)
        self.assertEqual(result["ratios"]["ps"],4)
        f["ebitdaPerShare"] = None
        self.assertIsNone(v.mark({"priceDate":"2026-12-21"},q,f)["ratios"]["ev"])
        b = v.bridge(dict(basis=2,metric="EV/adj. EBITDA",exit=15,netDebtPerShare=6), result)
        self.assertEqual(b["implied"],23)
        self.assertEqual(b["comparison"],"forecast")

    def test_cash_and_dcf_are_comparisons_only(self):
        comp = dict(target=102,blind=None,decision="Buy",reviewDate="2026-12-21",currency="USD")
        facts = dict(intrinsic=79,stress=41,fcfMargin=-2)
        mark = dict(price=100,date="2026-12-21",source="ok")
        for rating in ("Buy","Watch","Skip"):
            comp["decision"]=rating
            result=v.screen(comp,facts,mark,dict(metrics={}),date(2026,12,22))
            self.assertAlmostEqual(result["cashSpread"],-.0175)
            self.assertNotIn("passes",result)
            self.assertEqual(comp["decision"],rating)
        comp.update(currency="CAD")
        self.assertIsNone(v.screen(comp,facts,mark,dict(metrics={}),date(2026,12,22))["cashSpread"])

    def test_enterprise_cash_and_equity_bases(self):
        a=dict(metric="EV/EBITDA",basis=10,exit=15,netDebtPerShare=20)
        b=v.bridge(a,{"price":100,"ratios":{"ev":15}})
        self.assertAlmostEqual(b["growth"],.25)
        self.assertAlmostEqual(b["implied"],12)
        self.assertEqual(b["direction"],"Stable")
        c = {"price":50,"priceDate":"2026-12-21"}
        f=dict(ps=2,pb=4,pe=15,ev=12,fcfMargin=10,basePrice=50)
        q = dict(price=50,date="2026-12-21",status="ok")
        self.assertEqual(v.mark(c,q,f)["ratios"]["pfcf"],20)
        f["fcfMargin"]=-1
        self.assertIsNone(v.mark(c,q,f)["ratios"]["pfcf"])
