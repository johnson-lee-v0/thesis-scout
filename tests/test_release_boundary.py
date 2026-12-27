"""Offline checks for public review receipts and private planning inputs."""
from datetime import timedelta
import unittest
from unittest.mock import patch
from tests.test_publish import generation_sources

import guard
import scout
from engine import evidence as ev


class ReleaseBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stamp = "2026-12-26T15:00:00Z"
        seed = scout.p.reset_seed("2026-12-26T14:00:00Z")
        with patch.object(scout.p.monitor, "collect", side_effect=generation_sources):
            doc = scout.p.collect_generation(seed, ev.when(stamp))
        plan = ev.plan(doc, seed)
        cases = sorted(ev.roster(doc))
        if set(cases) != set(plan["candidates"]):
            raise AssertionError("First review must cover every active issuer")
        def withheld(keys):
            return {k:dict(status="withheld") for k in keys}
        rows = {t:dict(analyst=withheld(ev.BUSINESS_DOCS), challenger=withheld(ev.BUSINESS_DOCS),
                       reconcile=withheld(ev.RESULT_DOCS)) for t in cases}
        materials = dict(version=3, rows=rows, checks={t:"checked" for t in cases})
        plan["closes"] = dict(requested=[], rows={})
        n = len(cases)
        old = ev.public_review(dict(plan, materials=materials, model=ev.MODEL, prompt=ev.digest(ev.PROMPTS),
             reviewed=stamp, screened=cases, gaps=[], receipt=dict(analyst=n,challenger=n,reconcile=n,verify=n),
             pending=[], records=[], open={}, verified=0, previous=seed["asOf"], marks=ev.empty_log()["marks"]))
        doc["reviewLoop"] = old
        doc["runs"] = ev.completed_history(doc, seed)
        doc["retrieval"] = dict(version=1, rows={t:dict(asOf=stamp, files=[], withheld=0) for t in cases})
        ev.require_parent(doc, seed)
        cls.doc = ev.replay(*ev.freeze(doc))
        private = {t:dict(reasons=["Private routing detail"]) for t in ev.reconciled(old)}
        cls.work = dict(old, candidates=private, prompt=ev.digest(ev.PROMPTS),
                        materials=dict(old["materials"], version=3,
                                       checks=old["materials"].get("checks",{t:"missing" for t in old["screened"]})),
                        drafts=["Unreleased analysis"], plan={"extra":"Local notes"})
        cls.log = ev.public_review(cls.work)

    def test_release_keeps_history_and_drops_the_plan(self):
        self.assertFalse({"candidates","drafts","plan"} & self.log.keys())
        self.assertNotIn(b"Private routing detail",ev.encode(self.log))
        for key in ("records","pending","open","gaps","receipt","closes"):
            self.assertEqual(self.log[key],self.doc["reviewLoop"][key])
        doc = dict(self.doc,reviewLoop=self.log)
        ev.validate(doc)
        self.assertEqual(ev.freeze(doc)[0]["result"],ev.digest(doc))
        self.assertTrue(set(self.log["pending"]) <= ev.plan(doc,doc)["candidates"].keys())
        with self.assertRaises(guard.Blocked):
            ev.freeze(dict(self.doc,reviewLoop=self.work))
        with self.assertRaises(ValueError):
            ev.public_review(dict(self.work,candidates={"unreviewed":{}}))

    def test_private_fields_and_schema_rollback_fail_closed(self):
        for name in ("review_log.json","snapshot.json","reports.json","data.json"):
            for key in ("plan","candidates","draft","close_evidence","annual_passage","dossier","investor_relations","source_guide"):
                with self.subTest(name=name,key=key),self.assertRaises(guard.Blocked):
                    guard.inspect(name,ev.encode({"reviewLoop":{"rows":[{key:"Unreleased analysis"}]}}))
        changed = dict(self.work,prompt=ev.V2_PROMPT,materials=dict(self.log["materials"],version=2))
        with self.assertRaises(guard.Blocked):
            guard.review_boundary("review_log.json",changed)
        count = self.log["receipt"]["reconcile"]
        for edit in (dict(candidates={}),dict(prompt=ev.V2_PROMPT),
                     dict(receipt=dict(self.log["receipt"],reconcile=count+1))):
            with self.assertRaises(ValueError):
                ev.validate(dict(self.doc,reviewLoop=dict(self.log,**edit)))

    def test_pending_context_is_rebuilt_from_public_sources(self):
        prior = dict(reviewLoop=dict(pending=["A"],records=[dict(reports=["used"])]),
                     events=[dict(id=k,tickers=["A"],title="New contract") for k in ("used","lead")],
                     indexScan=dict(rows=[dict(tickers=["A"],filings=[dict(form="8-K")])]))
        signal = ev.prior_signal(prior,"A")
        self.assertEqual(signal["reports"],["lead"])
        self.assertEqual(signal["filings"],[dict(form="8-K")])
        self.assertIsNone(ev.prior_signal(prior,"B"))

    def test_pending_review_cannot_also_be_a_new_verified_note(self):
        stamp = self.log["reviewed"]
        day = ev.when(stamp).astimezone(ev.TZ).date()
        t = sorted(ev.reconciled(self.log))[0]
        draft = dict(ticker=t,action=ev.CASE_REVIEW,judgment="Context",confidence="Low",
                     finding="A customer reported an update.",effect="No change to the original case.",
                     counter="The change may reverse.",prediction="Retention should be stable.",
                     next="Check the following quarter.",event=day.isoformat(),publication=day.isoformat(),
                     due=(day+timedelta(days=45)).isoformat(),reports=[],
                     sources=["https://www.sec.gov/Archives/one","https://www.sec.gov/Archives/two"])
        note = ev.record(self.doc,draft,stamp)
        overlap = dict(self.log,records=[note]+self.log["records"],pending=sorted(set(self.log["pending"])|{t}),
                       receipt=dict(self.log["receipt"],verify=self.log["receipt"]["verify"]+1),
                       verified=self.log["verified"]+1)
        with self.assertRaises(ValueError):
            ev.validate(dict(self.doc,reviewLoop=overlap))

    def test_scoped_issuer_notes_cannot_impersonate_a_daily_edition(self):
        stamp = self.log["reviewed"]
        seed = scout.p.reset_seed(self.doc["resetAt"])
        cyber = {"RBRK","SAIL","OKTA","CRWD","PANW","ZS","FTNT"}
        self.assertEqual(cyber,{t for t,r in seed["universe"].items() if "Cybersecurity" in r["groups"]})
        self.assertTrue(cyber <= set(scout.p.monitor.NEWS_TERMS))
        self.assertEqual(len(set(seed["notebook"][t]["cik"] for t in ("RBRK","SAIL","OKTA","ZS"))),4)
        ref = lambda url:dict(status="cited",period="2026-10-31",date="2026-12-01",
                              url="https://www.sec.gov/Archives/"+url,locator="page 1")
        fields={k:ref(k) for k in ev.BUSINESS_DOCS}
        fields["quarter_previous"]=dict(ref("prev"),period="2026-07-31",date="2026-09-01")
        fields["annual"]=dict(ref("annual"),period="2026-01-31",date="2026-03-01")
        for k in ev.OPTIONAL_CALLS:
            fields[k]=dict(status="optional")
        proof=dict(analyst=fields,challenger=fields,
                   reconcile=dict(promise=dict(ref("plan"),date="2026-09-01"),result=ref("actual")))
        docs=dict(version=3,rows={"RBRK":proof},checks={"RBRK":"checked"})
        note=dict(ticker="RBRK",action=ev.CASE_REVIEW,judgment="Context",confidence="Low",
                  event="2026-12-01",publication="2026-12-01",due="2027-07-31",reports=[],
                  sources=[ref("annual")["url"],ref("actual")["url"]],
                  finding="A customer reported a change.",effect="Revenue impact remains uncertain.",
                  counter="Customers can switch at renewal.",prediction="Renewal volume should increase.",
                  next="Measure paid license renewals.")
        receipt=dict(analyst=1,challenger=1,reconcile=1,verify=3)
        doc=ev.issuer_release(seed,stamp,[note],docs,receipt)
        self.assertEqual(doc,ev.replay(*ev.freeze(doc)))
        self.assertFalse(doc["runs"])
        self.assertIsNone(ev.completed_run(doc))
        with patch.object(scout.p.monitor,"collect",side_effect=generation_sources):
            current=scout.p.collect_generation(doc,ev.when(stamp)+timedelta(hours=1))
        self.assertEqual(set(current["baselines"]),{"RBRK"})
        self.assertEqual(set(ev.plan(current,doc)["candidates"]),set(seed["universe"]))
        for edit in (dict(screened=list(seed["universe"])),dict(pending=["RBRK"]),
                     dict(receipt=dict(receipt,verify=2)),dict(verified=2),
                     dict(records=doc["reviewLoop"]["records"]*2),
                     dict(materials=dict(docs,checks={"RBRK":"rejected"}))):
            with self.assertRaises(ValueError):
                ev.replay(*ev.freeze(dict(doc,reviewLoop=dict(doc["reviewLoop"],**edit))))
        with self.assertRaises(ValueError):
            ev.issuer_release(doc,stamp,[note],docs,receipt)

    def test_only_a_new_verified_review_becomes_a_baseline(self):
        stamp = self.log["reviewed"]
        row = dict(ticker="INTU", action=ev.CASE_REVIEW, judgment="Context", confidence="Low",
                   event="2026-12-23", publication="2026-12-24", due="2027-01-31", reports=[],
                   sources=["https://www.sec.gov/Archives/one", "https://www.sec.gov/Archives/two"],
                   finding="A customer reported an update.", effect="No change to the original case.",
                   counter="The change may reverse.", prediction="Retention should be stable.",
                   next="Check the following quarter.")
        note = ev.record(self.doc, row, stamp)
        with self.assertRaises(ValueError):
            ev.record(self.doc, dict(row, action="Monitor", judgment="Supports"), stamp)
        log = dict(self.log, records=[note], verified=1,
                   receipt=dict(self.log["receipt"], verify=self.log["receipt"]["verify"] + 1))
        doc = dict(self.doc, reviewLoop=log)
        doc["runs"] = ev.completed_history(doc, {})
        prior = ev.replay(*ev.freeze(doc))
        with patch.object(scout.p.monitor, "collect", side_effect=generation_sources):
            current = scout.p.collect_generation(prior, ev.when(stamp) + timedelta(hours=1))
        self.assertEqual(set(current["baselines"]), {"INTU"})
        self.assertFalse(ev.plan(current, prior)["candidates"])
        self.assertEqual(ev.baseline(current, "INTU")["prediction"], row["prediction"])
        self.assertEqual(ev.history(prior, "INTU")["previous"], [note])
        for patch_fields in (dict(baselines={}), dict(resetAt=stamp)):
            with self.assertRaises(ValueError):
                ev.require_parent(dict(current, **patch_fields), prior)

    def test_fingerprints_are_scoped_to_cited_reports(self):
        ref = dict(status="cited",date="2026-11-01",period="2026-09-30",
                   url="https://www.sec.gov/Archives/edgar/data/10/annual.htm",locator="p. 5",
                   fingerprint="a"*24)
        def check(name,entry,version=3):
            docs = {k:dict(status="withheld") for k in ev.BUSINESS_DOCS}
            docs[name] = entry
            rows = {"A":dict(analyst=docs,challenger=docs)}
            materials=dict(version=version,rows=rows)
            if version==3:materials["checks"]={"A":"checked"}
            log = dict(materials=materials,receipt=dict(analyst=1,reconcile=0,verify=1),gaps=[],pending=[])
            ev.validate_materials(log,{"A"},"2026-12-25")
        for name in ev.REPORT_DOCS:
            check(name,ref)
        for args in (("annual",ref,2),("customer",ref),("annual",dict(ref,fingerprint="z"*24)),
                     ("annual",dict(status="withheld",fingerprint="a"*24))):
            with self.assertRaises(ValueError):
                check(*args)

class CheckedHistory(unittest.TestCase):
    def setUp(self):
        self.log = dict(screened=["A"], pending=[], missing=[], gaps=[], receipt={"verify":1}, new=["e"],
                        previous="2026-12-25T12:00:00Z", materials=dict(version=3, checks={"A":"checked"}))
        self.doc = dict(asOf="2026-12-26T12:00:00Z", runUrl=None, sources=[{"status":"ok"}],
                        indexScan=dict(filingStatus="ok",filingDates=["2026-12-24"]),reviewLoop=self.log)

    def test_partial_collection_is_an_anchor_only(self):
        doc=self.doc
        clean=ev.completed_history(doc,{})
        self.assertEqual(len(clean),1)
        ev.validate_history(dict(doc,runs=clean))
        for patch in (dict(gaps=["A"]), dict(pending=["A"]), dict(missing=["A"]),
                      dict(materials=dict(version=3,checks={"A":"rejected"})),
                      dict(materials=dict(version=2)),dict(screened=[])):
            sample=dict(doc,reviewLoop=dict(self.log,**patch))
            self.assertEqual(ev.completed_history(sample,{}),[])
            with self.assertRaises(ValueError):
                ev.validate_history(dict(sample,runs=clean))
        for patch in (dict(sources=[]),dict(sources=[dict(status="partial")]),
                      dict(indexScan=dict(filingStatus="stale"))):
            self.assertEqual(ev.completed_history(dict(doc,**patch),{}),[])
        prior = dict(doc, runs=clean)
        missed = dict(doc, asOf="2026-12-27T12:00:00Z", sources=[dict(status="failed")],
                      reviewLoop=dict(self.log,previous=doc["asOf"]))
        missed["runs"]=ev.completed_history(missed,prior)
        ev.validate_history(missed)
        self.assertEqual(missed["runs"],clean)
        for bad in ([dict(clean[0],checked=2,issuers=2)],clean*2,[dict(clean[0],proof="0"*24)]):
            with self.assertRaises(ValueError):
                ev.validate_history(dict(missed,runs=bad))
        anchors=scout.p.collection_chain({"asOf":"2026-12-28T12:00:00Z"},missed)
        self.assertEqual(anchors[1]["asOf"],missed["asOf"])
        self.assertEqual(anchors[1]["ok"],0)
        self.assertNotIn("proof",anchors[1])
