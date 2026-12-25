import json
from datetime import datetime, timezone, date
from pathlib import Path
import unittest
from unittest.mock import patch

import guard
from engine import market
from engine import monitor
from engine import publish
from engine import valuation as v


class CompanyValue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(Path("research/notebook/reviews.json").read_bytes())
        cls.companies = {r["ticker"]: r for r in cls.rows}
        cls.models = v.load("assumptions.json")
        cls.facts = v.load("fundamentals.json")
        cls.directory = v.load("themes.json")

    def test_all_listings_in_themes_and_models(self):
        v.validate_inputs(self.rows, self.directory, self.facts, self.models)
        joined = {row["name"] for row in self.directory["themes"] if "CLS" in row["tickers"]}
        self.assertTrue({"Fibre optics", "AI racks · TPU & GPU"} <= joined)
        self.assertEqual(set(monitor.NEWS_TERMS) - set(monitor.INDEX_TERMS), set(self.companies) | {p["ticker"] for p in self.directory["prospects"]})

    def test_navigation_and_public_references(self):
        groups = self.directory["navigation"]
        self.assertEqual(len(groups), 6)
        ai = next(t for t in groups if t["name"] == "AI")
        self.assertEqual([x["name"] for x in ai["children"]],
                         ["Energy", "Chips", "Infrastructure", "Models", "Applications"])
        self.assertIn("Fibre optics", ai["children"][2]["children"])
        symbols = set(self.directory["queries"])
        v.validate_directory(self.directory)
        for bad in [groups[1:], groups+[groups[0]], [dict(name="Extra",children=["Unknown"])]+groups]:
            with self.assertRaises(ValueError):
                v.validate_directory(dict(self.directory,navigation=bad))

    def test_dated_checks_and_watch_reasons(self):
        cases, watch = v.load("cases.json"), v.load("watch.json")
        asof = date(2026, 12, 23)
        v.validate_checks(self.rows, watch, cases, asof)
        self.assertNotIn("IRDM", self.directory["queries"])
        self.assertNotIn("citations", self.directory)
        for invalid in [dict(watch, IRDM=watch["UBER"]), {}, dict(watch, UBER=dict(reason="fast", why="x"))]:
            with self.assertRaises(ValueError):
                v.validate_checks(self.rows, invalid, cases, asof)
        for patch in [dict(verdict="Confirmed"), dict(baseline="2026-12-29"), dict(reviewed="2026-12-25"),
                      dict(lead=dict(cases[0]["lead"], firstSeen="2026-12-12T10:20:00Z")),
                      dict(follow="IRDM"), dict(decision="Retired"), dict(target=-1)]:
            with self.assertRaises(ValueError):
                v.validate_checks(self.rows, watch, [dict(cases[0], **patch)], asof)
        with self.assertRaises(ValueError):
            v.validate_checks(self.rows, watch, cases + cases, asof)

    def test_unrated_issuers_keep_a_source_and_theme(self):
        names = {t["name"] for t in self.directory["themes"]}
        for r in self.directory["prospects"]:
            self.assertTrue(r["theme"] in names and r["url"].startswith("https://"))
            self.assertNotIn(r["ticker"],self.companies)
            self.assertNotIn("decision", r)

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

    def test_offline_full_edition(self):
        now = datetime(2026,12,23,17,tzinfo=timezone.utc)  # Noon in Toronto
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
