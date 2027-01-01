"""Offline publishing and audit trail regressions."""
import copy
import hashlib
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import guard
from engine import monitor
from engine import publish as p


def source_data(rows, prior, now):
    event = monitor._event("compounders", "XPEL review",
                           "https://www.undiscoveredcompounders.com/p/xpel-stock-analysis",
                           "2026-12-22T12:00:00Z", now, rows, now)
    sources = [dict(s, id=k, status="ok", lastSuccess=monitor._stamp(now),
                    count=int(k == "compounders")) for k, s in monitor.SOURCES.items()]
    return dict(events=[event], sources=sources)


def generation_sources(rows, prior, now, *, discovery=False):
    """Synthetic transport receipts for the complete active screen."""
    active = {r["ticker"] for r in rows}
    sources = []
    for k, source in monitor.SOURCES.items():
        if k in monitor.ISSUERS and monitor.ISSUERS[k] not in active:
            continue
        row = dict(source, id=k, status="ok", lastSuccess=monitor._stamp(now), count=0)
        if k == "news":
            row.update(checkedTickers=sorted(active), missedTickers=[])
        sources.append(row)
    return dict(events=[], sources=sources)



class MorningOutlook(unittest.TestCase):
    def setUp(self):
        self.at="2026-12-31T09:10:00Z"
        self.prev="2026-12-30T09:13:00Z"
        self.doc=dict(asOf=self.at, resetAt="2026-12-25T11:00:00Z",
                      events=[dict(id="a"*24, firstSeen="2026-12-30T22:15:00Z"),
                              dict(id="b"*24, firstSeen="2026-12-29T09:00:00Z")],
                      reviewLoop=dict(scan=dict(previous="2026-12-30T22:15:00Z",new=[])))
        self.inputs=dict(mix=[0,2,1,1], calls="1"*24, evidence="2"*24,
                         versions={"a"*24:"3"*24,"b"*24:"4"*24}, feeds=4,total=5,filings=False)
        self.old=dict(self.inputs,through=self.prev,versions={"b"*24:"4"*24})
        self.inputs_mock=self.enterContext(patch.object(p,"outlook_inputs",return_value=self.inputs))

    def test_evening_report_enters_next_morning_once(self):
        row=p.outlook_review(self.doc,{},self.old)
        self.assertEqual(row["added"],["a"*24])
        self.assertFalse(row["decisionsChanged"] or row["evidenceChanged"])
        self.assertEqual(row["since"],self.prev)
        p.validate_outlook(self.doc,row)
        for at in (self.at,"2026-12-31T22:14:42Z"):
            with self.assertRaises(ValueError):
                p.outlook_review(dict(self.doc,asOf=at),{},row)
        later=dict(self.doc,asOf="2027-01-01T09:12:00Z")
        self.assertFalse(p.outlook_review(later,{},row)["added"])
        self.inputs["versions"]["b"*24]="5"*24
        self.inputs["evidence"]="6"*24
        self.inputs["calls"]="7"*24
        self.inputs["mix"]=[1,2,0,1]
        revised=p.outlook_review(later,{},dict(row,versions={"a"*24:"3"*24,"b"*24:"4"*24}))
        self.assertEqual(revised["added"],["b"*24])
        self.assertTrue(revised["evidenceChanged"] and revised["decisionsChanged"])
        self.assertEqual(revised["before"],[0,2,1,1])

    def test_revision_and_missing_inputs_never_inherit_a_judgment(self):
        row=copy.deepcopy(p.outlook_review(self.doc,{},self.old))
        pick=dict(id="a"*24, factor="orders", signal="pressure")
        row.update(reviewed=True,selections=[pick])
        studies=dict(ratingReviews={"ABC":{}})
        self.assertEqual(p.outlook_view(self.doc,studies,row)["selections"],[pick])
        self.inputs["versions"]["a"*24]="7"*24
        with self.assertRaises(ValueError):
            p.outlook_view(self.doc,studies,row)
        evening=dict(self.doc,asOf="2026-12-31T22:25:00Z")
        view=p.outlook_view(evening,studies,row)
        self.assertEqual(view["through"],self.at)
        self.assertEqual(view["count"],1)
        self.assertFalse(view["selections"] or view["reports"])
        self.inputs.update(versions={},feeds=0)
        self.assertFalse(p.outlook_view(evening,studies,row)["selections"])

    def test_no_new_stock_call_or_arbitrary_prose(self):
        row=p.outlook_review(self.doc,{},self.old)
        key="a"*24
        pick=dict(id=key,factor="pricing",signal="question")
        for invalid in [dict(comment="private"),dict(through="2027-02-01T09:00:00Z"),
                        dict(feeds=True),dict(mix=[1,2,3]),dict(added=["d"*24]),dict(total=0),
                        dict(calls="private"),dict(selections=[pick]),dict(versions={"raw":"0"*24})]:
            with self.assertRaises(ValueError):
                p.validate_outlook(self.doc,dict(row,**invalid))
        for bad in [dict(pick,signal="Buy"),dict(pick,extra="copy"),dict(pick,id="b"*24),
                    dict(pick,factor="Other"),dict(pick,url="unapproved")]:
            with self.assertRaises(ValueError):
                p.validate_outlook(self.doc,dict(row,reviewed=True,selections=[bad]))
        with self.assertRaises(ValueError):
            p.validate_outlook(self.doc,dict(row,reviewed=True,selections=[pick,pick]))
        self.assertIsNone(p.edition_outlook(self.doc,{"ratingReviews":{"ABC":{}}}))


class PremiumTests(unittest.TestCase):
    def setUp(self):
        prefix = "USD millions, shares in millions. 2026-09-30 "
        self.pe = dict(label="P/E", value=16, calculation=prefix +
                       "common earnings 5 + (2) = 7 normalized. 2027-09-30 forecast 8 (change 1). "
                       "(8 × 4) / 2 = USD 16/share at month 12. Another 30× would be speculative.")
        self.ev = dict(label="EV/EBIT", value=1, calculation="12-month model target. " + prefix +
                       "EBIT 7 + (1) = 8 normalized. 30 debt + 4 leases + 2 minority + 4 other claims "
                       "- 2 cash/assets = 38 net claims. 2027-09-30 forecast 10 (change 2). "
                       "(10 × 4 - (38)) / 2 = USD 1/share at month 12.")
        self.call = dict(currency="USD", as_of="2026-12-01", checks=dict(p.evidence.STOCK_CHECKS),
                         methods=[self.pe, self.ev], low=1, high=16)
        self.shown = dict(marketNarratives={"ABC":{"story":"A current narrative"}},
                          ratingReviews={"ABC":{"rating":"Watch"}}, explanations={"ABC":{"kind":"verified"}},
                          stockCalls={"ABC":self.call}, profiles={})

    def result(self):
        return p._premium_tests({}, self.shown).get("ABC")

    def test_verified_enterprise_claims_once_with_a_floor_per_method(self):
        # Base equity is 32 + 2. Down is 28.8 + 0 and up is 35.2 + 6.
        legs = [dict(label=label, multiple=4, weight=50) for label in ("P/E", "EV/EBIT")]
        self.assertEqual(self.result(), dict(legs=legs, down=-15.29, up=21.18))
        # Net cash dilutes the equity effect of a change in enterprise value.
        self.ev.update(value=24, calculation=self.ev["calculation"].replace("2 cash", "48 cash")
                       .replace("38", "-8").replace("USD 1/", "USD 24/"))
        self.call.update(low=16, high=24)
        self.assertEqual(self.result(), dict(legs=legs, down=-9, up=9))

    def test_equity_methods_include_an_explicit_one_times_book_value(self):
        book = self.pe["calculation"].replace("common earnings", "common book equity")
        self.ev.update(label="P/B", value=4, calculation=book.replace("× 4", "× 1").replace("USD 16/", "USD 4/"))
        self.call["low"] = 4
        legs = [dict(label="P/E", multiple=4, weight=50), dict(label="P/B", multiple=1, weight=50)]
        self.assertEqual(self.result(), dict(legs=legs, down=-10, up=10))

    def test_bad_equation_or_conflicting_call_omits_the_entire_test(self):
        equation = self.ev["calculation"]
        for before, after in (("EBIT", "EBITDA"), ("30 debt", "31 debt"), ("(38)", "(37)"),
                              ("7 +", "8 +"), ("change 2", "change 1"), ("(10 ×", "(11 ×"),
                              ("× 4", "× 5"), ("× 4", "× 4.00000000001"),
                              ("USD 1/", "USD 2/"), ("USD 1/", "CAD 1/"),
                              ("2027-09", "2027-08"), ("2027-09", "2025-09"), ("/ 2", "/ 0")):
            with self.subTest(before=before, after=after), patch.dict(self.ev, calculation=equation.replace(before, after)):
                self.assertIsNone(self.result())
        for bad in ("Comment only. " + equation, equation + " " + equation, "Compare to peers at 10×."):
            with patch.dict(self.ev, calculation=bad):
                self.assertIsNone(self.result())
        # Internally consistent calculation with a different share basis.
        different = equation.replace("/ 2 = USD 1/", "/ 4 = USD 0.5/")
        with patch.dict(self.ev, calculation=different, value=0.5), patch.dict(self.call, low=0.5):
            self.assertIsNone(self.result())
        for bad in (dict(low=True), dict(low=0), dict(high=15), dict(currency="CAD"), dict(methods=[self.pe]),
                    dict(checks=dict(self.call["checks"], release=False))):
            with patch.dict(self.call, bad):
                self.assertIsNone(self.result())
        self.assertFalse(p._premium_tests({"stockCalls":{"ABC":self.call}}, self.shown))
        for section in ("marketNarratives", "explanations", "ratingReviews", "stockCalls"):
            with patch.dict(self.shown, {section:{}}):
                self.assertIsNone(self.result())

    def conditional(self):
        def row(label, driver, multiple, claims):
            return dict(label=label, driver=driver, multiple=multiple, claims=claims, shares=300)
        model = dict(currency="USD", weight=70, low=0.02, high=0.27, target=0.19, bear=0.01,
                     first=row("Discounted operating cash flows", 75, 1, -5),
                     second=row("Operating income", 10, 6, 55), stress=row("Adverse earnings", 1, 3, 0),
                     blend="Emphasize the cash flow test.", downside="Use the separate stress case.")
        self.shown.update(explanations={"ABC":{"kind":"conditional"}}, stockCalls={},
                          profiles={"ABC":dict(conditionalRating=dict(independent=True, valuation=model))})
        return model

    def test_conditional_uses_unrounded_blend_and_preserves_fixed_leg_and_weights(self):
        model = self.conditional()
        # The unrounded weighted equity is 57.5, falling to 56 or rising to 59.3.
        second = dict(label="Operating income", multiple=6, weight=30)
        self.assertEqual(self.result(), dict(legs=[second], down=-2.61, up=3.13))
        model["first"].update(label="Forward earnings", driver=37.5, multiple=2)
        first = dict(label="Forward earnings", multiple=2, weight=70)
        self.assertEqual(self.result(), dict(legs=[first, second], down=-11.74, up=12.26))

    def test_embedded_and_stress_multiples_never_create_an_explicit_leg(self):
        model = self.conditional()
        model["second"].update(label="Earnings and asset value at 6×", driver=60, multiple=1)
        self.assertEqual(self.result(), dict(legs=[], down=None, up=None))
        for data, bad in ((model["second"], dict(shares=301)), (model["second"], dict(multiple=True)),
                          (model, dict(target=0.2)), (model, dict(weight=100)),
                          (self.shown["profiles"]["ABC"]["conditionalRating"], dict(independent=False))):
            with patch.dict(data, bad):
                self.assertIsNone(self.result())

    def test_legacy_projection_without_market_narratives_is_unchanged(self):
        # Isolate the projection from the digest of the currently approved study.
        panels = dict(issuerStudies=dict(explanations={}, profiles={}, stockCalls={}))
        with patch.object(p, "public_panels", return_value=panels):
            output = p.bind_program("/*publication-index*/null", {}, panels=panels)
        self.assertEqual(json.loads(output)["issuerStudies"], panels["issuerStudies"])
        self.assertNotIn("premiumTests", output)

    def test_retained_multiples_require_comparable_normalized_drivers(self):
        carry={}
        p._premium_tests({},self.shown,carry=carry)
        self.assertEqual(carry,{"ABC":{"start":"2026-09-30","end":"2027-09-30","base":[3.5,4]}})
        # No price, implied premium, investment conclusion or source annotation in this map.
        methods=p._verified_methods(self.call)
        for m in [methods[0]._replace(periods=("2025-01-01","2027-09-30")),
                  methods[0]._replace(periods=("2027-03-31","2027-09-30")),
                  methods[0]._replace(normalized=0),methods[0]._replace(normalized=-1),
                  methods[0]._replace(normalized=1),methods[0]._replace(normalized=20)]:
            self.assertIsNone(p._carry_basis([m, methods[1]]))
        self.call["methods"][0]["value"]=23
        rejected={}
        self.assertFalse(p._premium_tests({},self.shown,carry=rejected))
        self.assertEqual(rejected,{})

    def test_only_accepted_equations_contribute_per_share_claims(self):
        claims={}
        self.assertEqual(set(p._premium_tests({}, self.shown, claims=claims)),{"ABC"})
        self.assertEqual(claims,{"ABC":[0,19]})
        self.call["methods"][1]["value"]=2
        rejected={}
        self.assertFalse(p._premium_tests({}, self.shown, claims=rejected))
        self.assertEqual(rejected,{})

    def test_binding_tracks_the_visible_signed_reviews_without_changing_inputs(self):
        snap = json.loads((p.ROOT / "snapshot.json").read_text(encoding="utf-8"))
        if "marketNarratives" not in snap.get("issuerStudies", {}):
            return
        panels = {k:snap[k] for k in ("issuerStudies", "fundActivity")}
        doc = {k:snap[k] for k in ("resetAt", "asOf", "stockCalls") if k in snap}
        original = copy.deepcopy((panels, doc))

        def display():
            return json.loads(p.bind_program("/*publication-index*/null", doc, panels=panels))["issuerStudies"]

        shown = display()
        tests = shown["premiumTests"]
        claims=shown["premiumClaims"]
        self.assertLessEqual(shown["premiumCarry"].keys(),claims.keys())
        for t, basis in shown["premiumCarry"].items():
            self.assertEqual(set(basis),{"base","start","end"})
            self.assertTrue(all(p.number(x) for x in basis["base"]))
            self.assertEqual(len(basis["base"]),2)
            self.assertTrue(340<=(p.day(basis["end"])-p.day(basis["start"])).days<=469)
        self.assertEqual(set(claims), {t for t in tests if shown["explanations"][t]["kind"]=="verified"})
        for t,row in claims.items():
            self.assertEqual(len(row),2)
            methods=(shown["stockCalls"].get(t) or doc["stockCalls"][t])["methods"]
            for m,value in zip(methods,row):
                if m["label"].startswith("P/"):
                    self.assertEqual(value,0)
        inputs=shown["premiumInputs"]
        self.assertEqual(set(inputs),tests.keys() & doc.get("stockCalls",{}).keys())
        for t,check in inputs.items():
            call=doc["stockCalls"][t]
            self.assertEqual(check[:4],[call["as_of"],call.get("revision"),call["currency"],call["rating"]])
            self.assertEqual(check[4],[[m["value"],m["calculation"].split("/share at month 12.")[0]]
                                      for m in call["methods"]])
        self.assertEqual((panels, doc), original)
        self.assertEqual(tests.keys(), shown["marketNarratives"].keys() &
                         shown["ratingReviews"].keys() & shown["explanations"].keys())
        for t, result in tests.items():
            self.assertEqual(set(result), {"legs", "down", "up"})
            if shown["explanations"][t]["kind"] == "conditional":
                v = shown["profiles"][t]["conditionalRating"]["valuation"]
                weights = [v["weight"], 100-v["weight"]]
                expected = [dict(label=v[k]["label"], multiple=v[k]["multiple"], weight=w)
                            for k,w in zip(("first", "second"), weights) if v[k]["multiple"] != 1]
                self.assertEqual(result["legs"], expected)
            else:
                call = shown["stockCalls"].get(t) or doc["stockCalls"][t]
                self.assertEqual([r["label"] for r in result["legs"]], [m["label"] for m in call["methods"]])
                self.assertEqual([r["weight"] for r in result["legs"]], [50, 50])
            for leg in result["legs"]:
                self.assertEqual(set(leg), {"label", "multiple", "weight"})
                self.assertGreater(leg["multiple"], 0)
            if result["legs"]:
                self.assertLessEqual(-100, result["down"])
                self.assertLessEqual(result["down"], 0)
                self.assertGreaterEqual(result["up"], 0)
            else:
                self.assertEqual((result["down"], result["up"]), (None, None))
        for t in doc.get("stockCalls", {}):
            if t in tests:
                # Even a same-day edit with unchanged rating and methods retires the test.
                with patch.dict(doc["stockCalls"][t], reason="Revised explanation."):
                    updated = display()
                    self.assertNotIn(t, updated["marketNarratives"])
                    self.assertNotIn(t,updated["premiumCarry"])
                    self.assertEqual(updated["premiumTests"], {k:v for k,v in tests.items() if k != t})
                break


class Generation(unittest.TestCase):
    def setUp(self):
        self.now = p.iso("2026-12-26T14:00:00Z")
        self.seed = p.reset_seed(self.now)

    def test_display_rejects_unapproved_extras_and_binds_coverage(self):
        doc=dict(asOf="2020-01-01T10:00:00Z",events=[])
        status=dict(asOf="2020-01-02T10:00:00Z",house=3,senate=2)
        good=dict(disclosureCoverage=status)
        source="/*publication-index*/null"
        data=json.loads(p.bind_program(source,doc,panels=good))
        self.assertEqual(data,dict(good,asOf=doc["asOf"],labels={}))
        for bad in (dict(good,observations=[]),dict(disclosureCoverage=dict(status,notes=[])),
                    dict(disclosureCoverage=dict(status,house=True))):
            with self.assertRaises(ValueError):p.bind_program(source,doc,panels=bad)

    def test_display_labels_require_verified_attribution_and_reviewed_scope(self):
        def item(ticker, headline, key):
            return dict(id=key*24, tickers=[ticker], source="news", title=headline,
                        url="https://news.google.com/rss/articles/"+"G"*22)
        sample=item("CRWD","CrowdStrike releases quarterly results - Reuters (reuters.com)","a")
        bad=[item("CRWD","CrowdStrike - The Motley Fool","b"),
             item("CRWD","Should you buy CrowdStrike - Reuters (reuters.com)","c"),
             item("CRWD","CrowdStrike - Benzinga","d"),
             item("FTNT","Fortinet signs new agreement - Reuters (reuters.com)","e")]
        doc=dict(asOf=self.seed["asOf"],reviewLoop=dict(screened=["CRWD"]),events=[sample,*bad])
        self.assertFalse(p.display_index(doc)["labels"])
        doc["indexScan"]=dict(mode="discovery")
        index=p.display_index(doc)
        self.assertEqual(index,dict(asOf=doc["asOf"],labels={"a"*24:["wire","Reuters"]}))
        rendered=p.bind_program("const labels=/*publication-index*/null",doc)
        self.assertIn("Reuters",rendered)
        self.assertNotIn("CrowdStrike",rendered)
        self.assertNotIn("Benzinga",rendered)
        with self.assertRaises(ValueError):p.bind_program("no label position",doc)

    def test_empty_replay_is_offline_and_has_no_review_credit(self):
        ev = p.evidence
        with patch.object(monitor, "collect", side_effect=AssertionError), \
             patch.object(p, "enrich", side_effect=AssertionError):
            doc = ev.replay(*ev.freeze(self.seed))
        self.assertEqual(doc, self.seed)
        self.assertEqual(set(ev.roster(doc)), monitor.FOCUS)
        self.assertEqual(doc["reviewLoop"], ev.empty_log())
        self.assertFalse(doc["runs"] or doc["events"] or doc["sources"] or doc["baselines"])
        self.assertFalse(doc["fund"]["cases"])
        for identity in ev.roster(doc).values():
            self.assertEqual(set(identity), {"name", "theme", "aliases"})
        for meta in doc["notebook"].values():
            self.assertLessEqual(set(meta), {"cik", "annual", "latest"})

    def test_reset_cannot_be_refilled_even_with_an_updated_digest(self):
        ev = p.evidence
        for mutate in (lambda d:d["reviewLoop"].update(screened=["A"]),
                       lambda d:d["fund"]["cases"].update(A={}),
                       lambda d:d["runs"].append({}),
                       lambda d:d["events"].append({}),
                       lambda d:d.update(decisions={})):
            doc = copy.deepcopy(self.seed)
            mutate(doc)
            with self.assertRaises(ValueError):
                ev.replay(*ev.freeze(doc))
        snap, events, log = ev.freeze(self.seed)
        with self.assertRaises(ValueError):
            ev.replay(dict(snap, generation="earlier"), events, log)
        with self.assertRaises(ValueError):
            ev.replay(dict(snap, result="0"*24), events, log)

    def test_collection_refuses_unrelated_or_transient_parents(self):
        with patch.object(monitor, "collect", side_effect=generation_sources) as collect:
            for parent in ({}, dict(self.seed, generation="earlier")):
                with self.assertRaises(ValueError):
                    p.collect_generation(parent, self.now + timedelta(seconds=5))
            collect.assert_not_called()
            doc = p.collect_generation(self.seed, self.now + timedelta(seconds=5))
            with self.assertRaises(ValueError):
                p.collect_generation(doc, self.now + timedelta(seconds=10))
            self.assertEqual(collect.call_count, 1)
            self.assertEqual(doc["runs"][1]["asOf"], self.seed["asOf"])
            for field in ("sources", "runs"):
                with self.assertRaises(ValueError):
                    p.validate(dict(doc, **{field:[]}), self.now + timedelta(seconds=10))


class Publication(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        source = dict(label="Fixture", url="https://www.sec.gov/Archives/")
        self.rows = [dict(ticker="XPEL", company="Example", theme="Fixture", decision="Watch",
                          reviewDate="2026-12-22", priceDate="2026-12-21", price=1.0, currency="USD",
                          target=None, blind=None, reviewer="Test", headline="Fixture", thesis="Fixture",
                          review="Fixture", risk="Fixture", trigger="Fixture", valuation="Fixture",
                          blindNote="Fixture", origin=source, evidence=[source], history=[])]
        self.next = self.now + timedelta(days=1)
        self.url = p.ACTIONS + "12345"
        patcher = patch.object(monitor, "collect", side_effect=source_data)
        self.collect = patcher.start()
        self.addCleanup(patcher.stop)

    def first(self):
        return p.edition(copy.deepcopy(self.rows), {}, self.now, self.url)

    def test_repeat_does_not_change_review_or_double_count(self):
        first = self.first()
        second = p.edition(self.rows, first, self.next)
        self.assertEqual([r["newCount"] for r in second["runs"]], [0, 1])
        self.assertEqual(first["companies"], second["companies"])

    def test_review_history_has_original_attribution(self):
        before = self.first()
        self.rows[0].update(reviewDate="2026-12-23", headline="New research", target=35)
        revised = p.edition(self.rows, before, self.next)
        snapshot = revised["companies"][0]["history"][0]
        for k in p.REVIEW:
            self.assertEqual(snapshot[k], before["companies"][0][k])
        self.assertEqual(snapshot["date"], "2026-12-22")
        with self.assertRaises(ValueError):
            p.edition(before["companies"], revised, self.next)

    def test_a_changed_test_preserves_original_threshold(self):
        before = self.first()
        self.rows[0]["trigger"] = "Compare the latest margin with the prior period."
        revised = p.edition(self.rows, before, self.next)
        snapshot = revised["companies"][0]["history"][0]
        for k in p.CONTEXT:
            self.assertEqual(snapshot[k], before["companies"][0][k])

    def test_same_day_revisions_keep_published_order_on_replay(self):
        row = self.rows[0]
        first = {key: row[key] for key in p.REVIEW}
        first.update(date=row["reviewDate"], headline="Earlier assessment")
        row["history"] = [first]
        before = self.first()
        row["trigger"] = "Check the disclosed annual operating margin."
        amended = p.edition(copy.deepcopy(self.rows), before, self.next)
        repeated = p.edition(copy.deepcopy(self.rows), amended, self.next)
        expected = amended["companies"][0]["history"]
        self.assertEqual(len(expected), 2)
        self.assertEqual(expected[0]["trigger"], before["companies"][0]["trigger"])
        self.assertEqual(repeated["companies"][0]["history"], expected)

    def test_hosted_history_and_urls(self):
        previous = self.first()
        p.validate(p.load_json("data.json", json.dumps(previous).encode()), self.now)
        for field in ["events", "sources", "companies", "runs"]:
            bad = copy.deepcopy(previous)
            bad[field][0]["extra"] = "hidden"
            with self.assertRaises(ValueError):
                p.edition(self.rows, bad, self.next)
        previous["events"][0]["url"] = "https://github.com/johnson-lee-v0/"
        with self.assertRaises(ValueError):
            p.edition(self.rows, previous, self.next)
        with self.assertRaises(ValueError):
            p.edition(self.rows, {}, self.now, self.url + "/redirect")

    def test_non_pulse_cannot_claim_a_pulse_review(self):
        doc = self.first()
        doc["events"][0]["pulseReview"] = {"at": doc["asOf"], "implication": "Another source"}
        with self.assertRaises(ValueError):
            p.validate(doc, self.now)

    def test_hosted_never_resets_on_missing_page(self):
        with patch.object(p, "build_opener") as fetch:
            fetch.return_value.open.side_effect = p.HTTPError(p.PREVIOUS, 404, "", {}, None)
            with self.assertRaises(p.HTTPError):
                p.hosted_previous()
            self.assertEqual(fetch.return_value.open.call_count, 1)

    def test_invalid_price_or_source(self):
        for edit in (dict(price=float("nan")), dict(target=-1), dict(evidence=[]),
                     dict(decision="Trade"), dict(priceDate="2026-12-25"), dict(extra=True)):
            with self.assertRaises(ValueError):
                p.edition([{**self.rows[0], **edit}], {}, self.now)

    def test_empty_initial_collection_stops(self):
        self.collect.side_effect = None
        self.collect.return_value = dict(events=[], sources=source_data(self.rows, {}, self.now)["sources"])
        with self.assertRaises(ValueError):
            self.first()

    def test_toronto_schedule(self):
        workflow = (p.ROOT / ".github/workflows/daily.yml").read_text()
        self.assertNotIn("cron:", workflow)
        self.assertNotIn("--hosted", workflow)
        self.assertIn("scout.py stage", workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("branches: [main]", workflow)

    def test_scheduled_editions_use_toronto_time(self):
        # 04:00 and 17:00 local, including both daylight saving transitions.
        for day, hours in [("2026-12-24", (9, 22)), ("2027-03-14", (8, 21)),
                           ("2027-11-07", (9, 22))]:
            for hour in hours:
                with self.subTest(day=day, hour=hour):
                    start = p.iso(f"{day}T{hour:02d}:00:00Z")
                    prev = start - timedelta(seconds=1)
                    stamp = monitor._stamp
                    self.assertFalse(p.scheduled_due(prev, stamp(prev)))
                    self.assertTrue(p.scheduled_due(start, stamp(prev)))
                    late = start + timedelta(hours=6)
                    self.assertTrue(p.scheduled_due(late, stamp(prev)))
                    self.assertFalse(p.scheduled_due(late, stamp(start)))
        with self.assertRaises(ValueError):
            p.scheduled_due(self.now, monitor._stamp(self.next))

    def test_permission_syntax_is_narrow(self):
        manifest = ".github/workflows/daily.yml"
        field = "persist-" + "credentials" + ": "
        guard.inspect(manifest, (field + "false").encode())
        with self.assertRaises(guard.Blocked):
            guard.inspect(manifest, (field + "true").encode())

    def test_build_isolated(self):
        with self.assertRaises(ValueError):
            p.build(p.ROOT / "edition", {})
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "site"
            seed = p.reset_seed("2026-12-26T01:00:00Z")
            self.collect.side_effect = generation_sources
            with patch.object(p.indexscan, "_refresh_filings", side_effect=OSError):
                p.build(out, seed)
            collected = json.loads((out / "data.json").read_bytes())
            self.assertEqual(collected["runs"][1]["asOf"], seed["asOf"])
            self.assertNotIn("reviewLoop", collected)
            self.assertEqual(collected["universe"], {})
            self.assertEqual(collected["indexScan"]["rows"], [])
            self.assertEqual(self.collect.call_args.args[0], [])
            self.assertTrue(self.collect.call_args.kwargs["discovery"])
            self.assertEqual(guard.scan(out, "site"), len(guard.SITE))
            page = (out / "index.html").read_text()
            for asset in ("app.js", "styles.css"):
                version = hashlib.sha256((out / asset).read_bytes()).hexdigest()[:12]
                self.assertIn(f'"./{asset}?v={version}"', page)
            with self.assertRaises(ValueError):
                p.build(out, {})


class CitedTrends(unittest.TestCase):
    def setUp(self):
        self.at="2026-12-31T09:15:00Z"
        self.earlier="2026-12-30T16:20:10Z"
        def fact(name,path,headline,measure,**kwargs):
            a=monitor.market_item(name,headline,"https://"+monitor.MARKET_FEEDS[name][3]+path,
                                  self.earlier,p.iso(self.at))
            return dict(article=a,measure=measure,**kwargs)
        self.facts=[
            fact("pjm","/grid-supply-update/","Grid capacity update","shortfall",
                 value=400,period="2029/2030",effect="supports"),
            fact("grid","/news/utility-grid-update/123456/","Grid service launched","supply",
                 value=None,period="",effect="pressure")]
        self.panel=dict(coverage={k:"checked" for k in monitor.MARKET_FEEDS},screened=2,fresh=2,
                   withdrawn=0,seen={r["article"]["id"]:r["article"]["version"]for r in self.facts},
                   ideas=[dict(topic="grid",since="2026-12-31",by="2027-01-27",facts=self.facts)])

    def test_conflicting_sources_have_individual_citations_without_tracking_keys(self):
        p.validate_market(self.panel,self.at,True)
        view=p.market_view(self.panel)
        self.assertNotIn("seen",view)
        self.assertEqual(view["ideas"][0]["direction"],"mixed")
        facts=view["ideas"][0]["facts"]
        self.assertEqual([f["primary"]for f in facts],[True,False])
        self.assertEqual([f["url"]for f in facts],[f["article"]["url"]for f in self.facts])
        self.assertEqual(facts[0]["unit"],"MW")
        self.assertNotIn("version",str(view))
        with self.assertRaises(ValueError):p.validate_market(self.panel,self.at,False)
        with self.assertRaises(ValueError):p.validate_market(self.panel,"2027-01-27T09:05:00Z",True)

    def test_unbound_or_non_independent_evidence_fails_closed(self):
        for patchset in (dict(id="b"*24),dict(feed="robot"),dict(url=self.facts[0]["article"]["url"]+"?x"),
                         dict(published="2026-12-31T09:16:00Z"),dict(version="c"*24),dict(topic="consumer"),
                         dict(published="2026-10-10T14:15:11Z"),dict(author="unapproved")):
            bad=copy.deepcopy(self.panel)
            bad["ideas"][0]["facts"][0]["article"].update(patchset)
            with self.assertRaises(ValueError):p.validate_market(bad,self.at,True)
        for edit in (dict(facts=self.facts[:1]),dict(facts=[self.facts[0]]*2),dict(topic="credit"),
                     dict(since="2027-01-02"),dict(by="2027-01-31"),dict(notes="free form")):
            bad=dict(self.panel,ideas=[dict(self.panel["ideas"][0],**edit)])
            with self.assertRaises(ValueError):p.validate_market(bad,self.at,True)
        for change in (dict(value=False),dict(value=float("inf")),dict(value=-1),dict(period="2029/2031"),
                       dict(period="20251231"),dict(measure="policy"),dict(measure="target"),dict(effect="Buy")):
            bad=copy.deepcopy(self.panel)
            bad["ideas"][0]["facts"][0].update(change)
            with self.assertRaises(ValueError):p.validate_market(bad,self.at,True)
        bad=copy.deepcopy(self.panel)
        lead=bad["ideas"][0]["facts"][0]
        lead.update(measure="delay",value=None,period="")
        for host,feed,path in [("www.utilitydive.com","grid","/news/second-article/122333/"),
                               ("www.manufacturingdive.com","factory","/news/second-article/122333/")]:
            a=monitor.market_item(feed,"Grid delivery delayed","https://"+host+path,self.earlier,p.iso(self.at))
            lead["article"]=a
            bad["seen"][a["id"]]=a["version"]
            with self.assertRaises(ValueError):p.validate_market(bad,self.at,True)

    def test_rating_changes_cannot_enter_morning_comparison(self):
        doc=dict(asOf=self.at,resetAt="2026-12-28T20:25:00Z",events=[],sources=[],indexScan={})
        previous=dict(through=self.earlier,versions={})
        with patch.object(p,"display_index",return_value={"labels":{}}), \
                patch.object(p,"outlook_inputs",side_effect=AssertionError("ratings accessed")):
            result=[]
            for rating in ["Buy","Skip",None]:
                studies={"ratingReviews":{"ABC":{"rating":rating}}}
                row=p.outlook_review(doc,studies,previous,market=True)
                row.update(market=self.panel,reviewed=True)
                result.append(p.outlook_view(doc,studies,row))
            self.assertEqual(result[0],result[1])
            self.assertEqual(result[1],result[2])
            self.assertFalse({"before","mix","calls","decisionsChanged","evidenceChanged"}&row.keys())
            with self.assertRaises(ValueError):p.validate_outlook(doc,dict(row,mix=[0,1,1,0]))


if __name__ == "__main__":
    unittest.main()
