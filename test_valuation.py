import json
from datetime import datetime, timezone, date
from pathlib import Path
import unittest
from unittest.mock import patch

import guard
import market
import monitor
import publish
import valuation as v


class CompanyValue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(Path("reviews.json").read_bytes())
        cls.companies = {r["ticker"]: r for r in cls.rows}
        cls.models = v.load("assumptions.json")
        cls.facts = v.load("fundamentals.json")
        cls.directory = v.load("themes.json")

    def test_all_listings_in_themes_and_models(self):
        v.validate_inputs(self.rows, self.directory, self.facts, self.models)
        joined = {row["name"] for row in self.directory["themes"] if "CLS" in row["tickers"]}
        self.assertTrue({"Fibre optics", "AI racks · TPU & GPU"} <= joined)
        self.assertEqual(set(monitor.NEWS_TERMS), set(self.companies))

    def test_bad_model_fails_closed(self):
        bad = {**self.models, "CRM": dict(self.models["CRM"], exit=100)}
        with self.assertRaises(ValueError):
            v.validate_inputs(self.rows, self.directory, self.facts, bad)

    def test_earnings_multiple_and_exit_basis(self):
        facts = {**self.facts, "FDS":dict(self.facts["FDS"], pe=15.23)}
        with self.assertRaises(ValueError):
            v.validate_inputs(self.rows, self.directory, facts, self.models)
        bad = {**self.models, "FDS": dict(self.models["FDS"], basisLabel="Forecast sales")}
        with self.assertRaises(ValueError):
            v.validate_inputs(self.rows, self.directory, self.facts, bad)

    def test_reprice_ev_and_equity_separately(self):
        for ticker in ("CLS", "GLW"):
            old = self.facts[ticker]
            quote = dict(price=old["basePrice"]+10, date=old["asOf"], status="ok")
            moved = v.mark(self.companies[ticker], quote, old)["ratios"]
            self.assertAlmostEqual(moved["ev"]-old["ev"],10/old["ebitdaPerShare"])
            self.assertAlmostEqual(moved["ps"]/old["ps"],quote["price"]/old["basePrice"])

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

    def test_cash_screen_does_not_set_the_call(self):
        comp = dict(target=135,blind=125,decision="Watch",reviewDate="2026-12-21",currency="USD")
        f = dict(intrinsic=145, stress=102, fcfMargin=8)
        q = dict(price=100,date="2026-12-21",source="ok")
        def result():
            return v.screen(comp,f,q,dict(metrics={}),date(2026,12,22))
        self.assertTrue(result()["passes"] and result()["passesCashValue"])
        self.assertEqual(comp["decision"],"Watch")
        for field, val in (("blind",None),("target",None),("currency","CAD")):
            with patch.dict(comp,{field:val}):
                self.assertFalse(result()["passes"])
        q["source"]="stale"
        self.assertFalse(result()["passes"])
        q.update(source="ok",date="2026-11-01")
        self.assertFalse(result()["passes"])

    def test_offline_full_edition(self):
        now = datetime(2026,12,23,tzinfo=timezone.utc)
        example = monitor._event("compounders", "XPEL review", "https://www.undiscoveredcompounders.com/p/xpel",
                                 "2026-12-22T12:00:00Z", now, self.rows, now)
        sources = [dict(s, id=k, status="ok", count=int(k=="compounders"), lastSuccess=monitor._stamp(now))
                   for k,s in monitor.SOURCES.items()]
        with patch.object(market,"_get",side_effect=OSError), patch.object(monitor,"collect",return_value=dict(events=[example],sources=sources)):
            doc = publish.edition(self.rows,{},now,research=True)
            publish.validate(doc,now)
            self.assertEqual(len(doc["valuations"]),len(self.rows))
            guard.inspect("data.json",json.dumps(doc,ensure_ascii=False).encode())
            self.assertEqual(doc["valuations"]["CRM"]["price"]["source"], "review")
            doc["sources"][-1].update(checkedTickers=["CRM"],missedTickers=[])
            with self.assertRaises(ValueError):
                publish.validate(doc,now)
