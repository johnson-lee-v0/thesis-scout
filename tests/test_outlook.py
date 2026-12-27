"""Offline checks for dated theses, evidence links and valuation arithmetic."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import unittest
from unittest.mock import patch

from engine import outlook, publish, valuation as v


class ForwardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        day="2026-12-23"
        cls.now=datetime(2026,12,23,17,tzinfo=timezone.utc)
        cls.rows=[dict(ticker="UBER",reviewDate=day,decision="Buy",target=100,currency="USD",
                       trigger="Check trips after promotion expiry.",price=80,priceDate="2026-12-22")]
        cls.leads=[dict(ticker="DEMO",asOf=day)]
        cls.key="a"*24
        cls.uber=dict(ticker="UBER",currency="USD",reviewed=day,target=100,lead=dict(id=cls.key))
        cls.cases=[cls.uber]
        cls.sources=[dict(label="Synthetic source "+str(i)+" 2026-12-22",
                          url="https://www.sec.gov/Archives/fixture"+str(i)) for i in range(2)]
        cls.theses=dict(UBER=dict(asOf=day,more="Higher utilization",less="Merchant discounts",
                                  points=["Trip demand","Driver availability","Service mix"]),
                        DEMO=dict(asOf=day,points=["Fleet size","Contract term","Renewal terms"]))
        scale=dict(tripsMillions=100,fares={"Route One":20,"Route Two":10},usdPerPound=1.25,
                   fxDay="2026-12-22",mobilityQuarterMillions=100,dilutedSharesMillions=200,
                   fcfMillions=[70,10,20],reserveMillions=[8,2,4],sources=cls.sources,exit=20,basis=5)
        cls.study=dict(ticker="UBER",asOf=day,question="Who captures incremental trips?",
                       finding="Incentives lower retained fees.",next="Check driver retention.",scale=scale,
                       tests=[dict(label=k,evidence="Synthetic observations",reading="Check repeated use",
                                   sources=cls.sources) for k in ("Trips","Pricing","Competition")])
        cls.studies={cls.key:cls.study}
        cls.models=dict(UBER=dict(metric="P/FCF",basis=5,exit=20,netDebtPerShare=0))
        cls.earlier=dict(UBER=dict(decision="Watch",reviewDate="2026-12-22",priceDate="2026-12-21",
                         price=75,currency="USD",target=80,margin=25,trigger="Compare renewal terms.",
                         testNote="Customer behavior was inconclusive.",
                         model=dict(metric="P/S",basis=20,exit=4,netDebtPerShare=0)))
        cls.story=dict(heading="Synthetic trip case",hook="Check utilization",sources=cls.sources,
                       reviewDate=day,asOf=day,decision="Buy",target=100,recheck=None,
                       stress=dict(basis=4,multiple=15,method="Lower utilization"),
                       comparable=dict(period="2026-09-30",sales=200,operating=60,equipment=10,software=5,refund=2),
                       judgment="Compare paid trips after discounts.",judgmentRefs=[1],
                       **{k:dict(title="Review "+k,body="Evidence for "+k,refs=[2]) for k in outlook.STEPS})

    def validate(self, theses=None, studies=None, day=None):
        outlook.validate(self.rows, self.leads, self.cases,
                         self.theses if theses is None else theses,
                         self.studies if studies is None else studies, day or self.now.date())

    def test_complete_book(self):
        self.validate()
        self.assertEqual(len(self.theses), len(self.rows) + len(self.leads))
        for row in self.rows + self.leads:
            t = self.theses[row["ticker"]]
            self.assertEqual(len(set(t["points"])), 3)
            self.assertEqual(t["asOf"], row.get("reviewDate", row.get("asOf")))
            self.assertEqual("more" in t and "less" in t, "reviewDate" in row)

    def test_reject_missing_duplicate_future_and_unsupported(self):
        with self.assertRaises(ValueError):
            self.validate(day=self.now.date() - timedelta(days=2))
        for ticker in ["UBER", self.leads[0]["ticker"]]:
            other = dict(self.theses)
            t = other.pop(ticker)
            with self.assertRaises(ValueError):
                self.validate(theses=other)
            for change in [dict(points=t["points"][:2]), dict(points=t["points"][:1]*3),
                           dict(asOf="2026-12-19"), dict(points=["x"*151]+t["points"][1:]),
                           dict(more=t["points"][0])]:
                with self.subTest(ticker=ticker, field=next(iter(change))), self.assertRaises(ValueError):
                    self.validate(theses={**other, ticker:dict(t, **change)})

    def test_study_needs_the_right_case_and_sources(self):
        study = self.study
        scale = study["scale"]
        for change in [dict(ticker="IRDM"), dict(asOf="2026-12-11"), dict(tests=study["tests"][:2]),
                       dict(scale=dict(scale, fxDay="2026-12-25")), dict(scale=dict(scale, sources=[]))]:
            with self.assertRaises(ValueError):
                self.validate(studies={self.key:dict(study, **change)})
        with self.assertRaises(ValueError):
            self.validate(studies={"missing":study})
        for sources in [[], [dict(label="Source", url="missing")],
                        [dict(label="Source", url="https://example.org/test?q=1")]]:
            edited = deepcopy(study)
            edited["tests"][0]["sources"] = sources
            with self.assertRaises(ValueError):
                self.validate(studies={self.key:edited})
        for value in self.studies.values():
            for test in value["tests"]:
                self.assertTrue(test["sources"])
                self.assertTrue(all(s["url"].startswith("https://") for s in test["sources"]))

    def test_one_point_of_london_market_is_gross_rider_spend(self):
        scale = self.study["scale"]
        result = outlook.london(scale, self.uber["target"])
        self.assertEqual(result["tripsMillions"],1)
        self.assertEqual(result["annualizedMillions"],400)
        self.assertEqual(result["routes"]["Route One"]["spendMillions"],25)
        self.assertAlmostEqual(result["routes"]["Route Two"]["share"],12.5/400)
        self.assertEqual(result["cashPerDollarMillions"],10)
        self.assertEqual(result["cashPerTrip"],10)
        self.assertEqual((result["reported"],result["reserve"],result["adjusted"]),(80,10,70))
        for change in [dict(reserveMillions=scale["fcfMillions"]), dict(fcfMillions=[1, 2]),
                       dict(usdPerPound=0), dict(fares={"Test":1}), dict(exit=17),
                       dict(tripsMillions=True), dict(dilutedSharesMillions=float("nan"))]:
            with self.assertRaises(ValueError):
                outlook.london(dict(scale, **change), self.uber["target"])

    def test_enterprise_claims_deducted_once(self):
        for claims in (20, -10):
            model = dict(metric="EV/EBITDA", exit=9, basis=12, netDebtPerShare=claims)
            price = dict(price=80-claims, date="2026-12-22", ratios={"ev":8})
            b = v.bridge(model, price)
            w = outlook.willingness(model, price, b, {"history":[]}, {"ev":{"fromDate":"2021-12-22"}})
            self.assertEqual(w["hold"], 96-claims)
            self.assertEqual((w["operations"], w["repricing"], w["perTurn"]), (16, 12, 12))
            self.assertEqual(price["price"]+w["operations"]+w["repricing"], 108-claims)
            self.assertEqual(w["required"], 13.5)

    def test_missing_comparison_and_nonpositive_equity(self):
        self.assertIsNone(outlook.willingness({"metric":None}, {}, {}, {}, {}))
        model = dict(metric="EV/adj. EBITDA", exit=12, basis=10, netDebtPerShare=90)
        price = dict(price=20, ratios={"ev":8})
        b = v.bridge(model, price)
        self.assertEqual(b["comparison"], "forecast")
        self.assertEqual(b["implied"], 11)
        for bridge in (b, dict(today=8)):
            w = outlook.willingness(model, price, bridge, {}, {})
            self.assertEqual(w["perTurn"], 10)
            for key in ("hold", "operations", "repricing", "required"):
                self.assertIsNone(w[key])

    def test_price_precedes_forecast_and_excludes_later_observations(self):
        model = dict(metric="P/E", exit=15, basis=6, netDebtPerShare=0)
        price = dict(price=100, date="2026-12-21", ratios={"pe":20})
        observations = [dict(day=f"2026-12-{n}", pe=n if n!=19 else None) for n in range(14, 24)]
        w = outlook.willingness(model, price, v.bridge(model, price),
                                {"history":observations}, {"pe":{"fromDate":"2026-12-15"}})
        self.assertEqual((w["hold"], w["operations"], w["repricing"]), (120, 20, -30))
        self.assertEqual([o["value"] for o in w["last"]], [17, 18, None, 20])
        self.assertTrue(all(o["day"] < price["date"] for o in w["last"]))

    def test_operating_views_require_full_coverage_and_valid_inputs(self):
        universe = {c["ticker"] for c in self.rows + self.leads}
        views = {t:dict(asOf="2026-12-23",category="Cyclical",months=12,confidence="Low",
                        prediction="Paid usage will increase.",why="New regions are open.",
                        challenge="Discounts may drive usage.",disproof="Check unpromoted renewals.",
                        sources=self.sources) for t in universe}
        self.assertEqual(set(views), universe)
        outlook.validate_forecasts(views, universe, self.now.date())
        for key in ("UBER", self.leads[0]["ticker"]):
            missing = views.copy()
            del missing[key]
            with self.assertRaises(ValueError):
                outlook.validate_forecasts(missing, universe, self.now.date())
            for change in (dict(months=0), dict(months=61), dict(months=True),
                           dict(asOf="2030-01-01"), dict(confidence="Buy"), dict(category="Buy"),
                           dict(challenge=""), dict(sources=[]), dict(price=42),
                           dict(disproof=views[key]["prediction"]),
                           dict(sources=[dict(label="Unsafe", url="missing")])):
                with self.subTest(key=key, change=change), self.assertRaises(ValueError):
                    bad = {**views, key:dict(views[key], **change)}
                    outlook.validate_forecasts(bad, universe, self.now.date())

    def test_buy_requires_claims_and_traceable_evidence(self):
        stories, models = {"UBER":self.story}, self.models
        validate = lambda book: outlook.validate_briefs(book, self.rows, models)
        validate(stories)
        name = next(r["ticker"] for r in self.rows if r["decision"] == "Buy")
        item = stories[name]
        with self.assertRaises(ValueError):
            validate({k: story for k, story in stories.items() if k != name})
        for change in (dict(decision="Watch"), dict(target=5), dict(reviewDate="2025-12-01"),
                       dict(stress=None), dict(stress=dict(item["stress"], multiple=1e6)),
                       dict(edge=dict(item["edge"], refs=[0])), dict(payoff=dict(item["payoff"], refs=[])),
                       dict(test=item["need"]), dict(sources=[])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate({**stories, name:dict(item, **change)})

    def test_comparable_cash_and_stress(self):
        h=self.story["comparable"]
        self.assertEqual(h["operating"]-h["equipment"]-h["software"]-h["refund"],43)
        for change in (dict(software=-1),dict(sales=0),dict(period="2027-01-01"),dict(refund=60)):
            changed=dict(self.story,comparable=dict(h,**change))
            with self.assertRaises(ValueError):
                outlook.validate_briefs({"UBER":changed},self.rows,self.models)

    def test_issuer_studies_cannot_assign_prices_or_ratings(self):
        key="DEMO"
        item=dict(heading="Customer behavior",months=12,confidence="Medium",asOf="2026-12-23",
                  view="More paid renewals",need="Contract service",evidence="Active workshops",
                  economics="Assume 10 more contracts",challenge="Vendor switching",
                  surprise="Longer service intervals",test="Check volume in 2027",sources=self.sources)
        research={key:item}
        outlook.validate_research(research, self.leads, self.now.date())
        for edit in [dict(target=200), dict(decision="Buy"), dict(months=61),
                     dict(test="Next results"), dict(sources=item["sources"][:1]),
                     dict(asOf="2027-01-01"), dict(surprise=item["evidence"])]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                outlook.validate_research({**research, key:dict(item, **edit)}, self.leads, self.now.date())

    def test_cash_multiple_matches_previous_sales_basis(self):
        validate=lambda previous: outlook.validate_changes({"UBER":previous},{},self.rows,self.models,
                                                          {"UBER":self.story})
        old=self.earlier["UBER"]
        validate(old)
        for edit in (dict(target=500),dict(margin=30),dict(currency="CAD"),dict(trigger="")):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                validate(dict(old,**edit))

    def test_no_silent_rewrite_of_original_trigger(self):
        prior = dict(earlier=self.earlier,companies=self.rows,
                     valuations={k:dict(model=a) for k,a in self.models.items()})
        outlook.require_revision(prior, deepcopy(prior))
        for field, value in [("decision", "Skip"), ("trigger", "Drop this test."), ("target", 10)]:
            new = deepcopy(prior)
            c = new["companies"][0]
            c[field] = value
            with self.assertRaises(ValueError):
                outlook.require_revision(prior, new)

    def test_quotes_move_independently_of_all_dated_calls(self):
        us = dict(asOf="2026-12-23",price=50,target=70,band=[60,70],named=dict(basis=7))
        local = dict(symbol="2330.TW", currency="TWD", price=100, asOf="2026-12-23",
                     band=[120, 140], target=120, named=dict(exit=12), blind=dict(exit=14))
        book = dict(blind=dict(exit=10))
        call = dict(asOf="2026-12-23", price=278.02, target=408.78, band=[408.78,506.94],
                    previous=dict(target=592.71, band=[319.75,592.71]), sessionReview=True)
        prior = dict(asOf="2026-12-24T19:00:00Z",
                     decisions=dict(TSM=us,INTU=call,A=dict(target=None,band=None)),
                     notebook=dict(A=dict(base=20, model=dict(exit=10), second=dict(growth=4))),
                     outlooks=dict(taiwan50=dict(decisions={"2330":local}), closing=dict(reviews=dict(INTU=book))))
        new = deepcopy(prior)
        new["decisions"]["TSM"].update(price=501, priceDate="2026-12-24", wait="Both")
        new["outlooks"]["taiwan50"]["decisions"]["2330"].update(price=99, current=15)
        new["notebook"]["A"].update(price=99, spot=["2026-12-24",11])
        outlook.require_revision(prior, new)
        for path in ("decisions TSM band", "decisions INTU previous band", "decisions A band",
                     "decisions TSM named basis", "notebook A base", "notebook A model exit",
                     "notebook A second growth", "outlooks closing reviews INTU blind exit",
                     "outlooks taiwan50 decisions 2330 band", "outlooks taiwan50 decisions 2330 named exit",
                     "outlooks taiwan50 decisions 2330"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                changed = deepcopy(new)
                part = changed
                *fields, final = path.split()
                for f in fields:
                    part = part[f]
                if final=="2330":
                    del part[final]
                else:
                    part[final] = [50,90] if final=="band" else 99
                outlook.require_revision(prior, changed)

    def test_rebuild_needs_prior_basis_and_later_evidence(self):
        old = dict(asOf="2026-12-21", currency="USD", target=100, band=[90,100], next="Track orders.")
        prior = dict(decisions=dict(A=old), notebook=dict(A=dict(base=10)))
        updated = dict(old, previous=deepcopy(old), target=120, band=[90,120], asOf="2026-12-23",
                       named=dict(reviewer="one", forecast=12, exit=10, sources=[dict(date="2026-12-22",url="https://issuer.example/results")]),
                       blind=dict(reviewer="two", forecast=9, exit=10, recognized=False, isolated=True),
                       reconciliation=dict(reviewer="three", previousBasis=outlook._valuation_basis(prior,"A"),
                           actionsChecked=True, basisChecked=True, whyNow="New orders lift unit sales.", originalTest=old["next"]))
        new = dict(asOf="2026-12-24T19:00:00Z", decisions=dict(A=updated), notebook=dict(A=dict(base=12)))
        outlook.require_revision(prior, new)
        for field in ("previous","basis","evidence","future","blind","math"):
            bad = deepcopy(new)
            row = bad["decisions"]["A"]
            if field=="previous": row["previous"]["band"][0]=85
            if field=="basis": row["reconciliation"]["previousBasis"]["notebook"]["base"]=11
            if field=="evidence": row["named"]["sources"][0]["date"]="2026-12-21"
            if field=="future": row["named"]["sources"][0]["date"]="2026-12-24"
            if field=="blind": row["blind"]["recognized"]=True
            if field=="math": row["blind"]["forecast"]=11
            with self.subTest(field=field), self.assertRaises(ValueError):
                outlook.require_revision(prior,bad)

    def test_private_prices_never_cross_publication_boundary(self):
        import personal
        doc=publish.reset_seed("2026-12-26T14:00:00Z")
        before=deepcopy(doc)
        now=datetime(2026,12,26,16,tzinfo=timezone.utc)
        with patch.object(personal.alpaca_feed,"collect") as feed:
            self.assertEqual(personal.overlay(doc,now),before)
            feed.assert_not_called()
        self.assertEqual(doc,before)
        for key in ("market","indexPrices","discoveryPrices"):
            with self.assertRaises(ValueError):
                publish.validate(dict(doc,**{key:{"DEMO":123}}),now)
