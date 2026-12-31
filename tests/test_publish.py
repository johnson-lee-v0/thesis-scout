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
