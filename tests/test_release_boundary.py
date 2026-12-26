"""Offline checks for public review receipts and private planning inputs."""
from datetime import timedelta
import unittest

import guard
import scout
from engine import evidence as ev


class ReleaseBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = ev.replay(*(scout.read(ev.ROOT / name) for name in ev.PUBLIC))
        old = cls.doc["reviewLoop"]
        # Exercise the new format even when CI is replaying the earlier edition.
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
            for key in ("plan","candidates","draft","close_evidence","annual_passage","dossier","investor_relations"):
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
        draft = dict(ticker=t,action="Monitor",judgment="Context",confidence="Low",
                     finding="A customer reported an update.",effect="No change to the original case.",
                     counter="The change may reverse.",prediction="Retention should be stable.",
                     next="Check the following quarter.",event=day.isoformat(),publication=day.isoformat(),
                     due=(day+timedelta(days=45)).isoformat(),sources=["https://www.sec.gov/"],reports=[])
        note = ev.record(self.doc,draft,stamp)
        overlap = dict(self.log,records=[note]+self.log["records"],pending=sorted(set(self.log["pending"])|{t}),
                       receipt=dict(self.log["receipt"],verify=self.log["receipt"]["verify"]+1),
                       verified=self.log["verified"]+1)
        with self.assertRaises(ValueError):
            ev.validate(dict(self.doc,reviewLoop=overlap))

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
