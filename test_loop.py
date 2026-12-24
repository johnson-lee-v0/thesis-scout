"""Offline tests for prepared public evidence and isolated research roles."""
import copy
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import evidence as ev
import guard
import scout


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = [scout.read(ev.ROOT/k) for k in ev.PUBLIC]
        cls.doc = ev.replay(*cls.bundle)
        cls.log = cls.doc["reviewLoop"]

    def test_issuer_and_listing_boundaries(self):
        everyone = ev.roster(self.doc)
        self.assertEqual(set(everyone),set(self.log["screened"]))
        self.assertIn("GOOG",everyone["GOOGL"]["aliases"])
        self.assertNotIn("GOOG",everyone)
        self.assertEqual(ev.listing(self.doc,"TSM")["currency"],"USD")
        self.assertEqual(ev.listing(self.doc,"ASX")["currency"],"TWD")
        self.assertEqual(ev.listing(self.doc,"2301.TW")["currency"],"TWD")
        self.assertTrue(set(self.doc["decisions"])<=set(everyone))
        self.assertTrue(set(self.doc["outlooks"]["names"])<=set(everyone))

    def test_versioned_comparison_and_isolation(self):
        identity = ev.roster(self.doc)["NKE"]
        self.assertEqual(set(identity),{"name","theme","aliases"})
        text = scout.prompt("analyst",{"NKE":identity},self.doc["asOf"])
        prior = ev.baseline(self.doc,"NKE")
        self.assertNotIn(prior["test"],text)
        self.assertIn(prior["test"],json.dumps(ev.history(self.doc,"NKE")))
        self.assertEqual(ev.PROMPTS["model"],"gpt-6.3-astra")
        self.assertNotEqual(scout.prompt("challenger",{},self.doc["asOf"]),text)
        self.assertEqual(ev.digest(self.doc),self.bundle[0]["result"])

    def test_altered_evidence_is_not_publishable(self):
        for edit in (dict(model="unknown"),dict(screened=[]),dict(versions={}),dict(verified=-1)):
            with self.assertRaises(ValueError):
                ev.validate(dict(self.doc,reviewLoop=dict(self.log,**edit)))
        changed = copy.deepcopy(self.bundle)
        changed[1][0]["title"]="Changed after analysis"
        with self.assertRaises(ValueError):
            ev.replay(*changed)

    def test_no_prediction_credit_or_price_only_resolution(self):
        t="2301.TW"
        x=dict(ticker=t, finding="A same-day announcement.",effect="Nothing is established.",
               counter="It could be immaterial.",prediction="Expect unchanged orders.",
               next="Check the next quarter.",confidence="Low",action="Price check",reports=[],
               sources=["https://www.twse.com.tw/"],event="2026-12-23",publication="2026-12-23",
               judgment="Context",due="2027-03-31")
        now="2026-12-24T15:00:00Z"
        r=ev.record(self.doc,x,now)
        self.assertEqual(r["original"]["date"],x["event"])
        for edit in [dict(judgment="Resolves"),dict(judgment="Supports",action="Monitor"),
                     dict(due="2026-12-23"),dict(sources=[]),dict(reports=["0"*24]),
                     dict(decision="Buy"),dict(next=""),dict(publication="2026-12-22")]:
            with self.assertRaises(ValueError):
                ev.record(self.doc,dict(x,**edit),now)

    def test_limit_issuer_query_to_public_fields(self):
        prefix="https://mopsov.twse.com.tw/mops/web/ajax_t05sr01_1"
        suffix="?firstin=true&stp=1&step=1&SEQ_NO=1&SPOKE_TIME=153940&SPOKE_DATE=20261223&COMPANY_ID=2301"
        self.assertTrue(ev.link_ok(prefix+suffix))
        self.assertFalse(ev.link_ok(prefix+suffix+"&tracking=abc"))
        self.assertFalse(ev.link_ok(prefix+"?file=x"))

    def test_fresh_edition_does_not_reopen_all_old_links(self):
        plan=ev.plan(self.doc,self.doc)
        self.assertFalse(plan["new"])
        for t,row in plan["candidates"].items():
            if row["filings"] or row["reports"]:
                self.assertIn(t,self.log["pending"])
                self.assertIn("Prior lead",row["reasons"])
        self.assertTrue(set(self.log["open"])<=set(plan["candidates"]))
        self.assertTrue(set(self.log["pending"])<=set(plan["candidates"]))
        dummy = {k:None for k in plan["candidates"]}
        packets=scout.packets(self.doc,self.doc,plan,dummy,dummy)
        for t in self.log["pending"]:
            self.assertEqual(packets[t]["priorSignal"],self.log["candidates"][t])

    def test_recent_monitor_keeps_priority_over_older_open_record(self):
        rows = [{"key":str(k),"reviewed":k} for k in range(402,0,-1)]
        kept = scout.retain([],rows,{"NKE":"1"})
        self.assertEqual(len(kept),400)
        self.assertEqual(kept[0],rows[0])
        self.assertEqual(kept[-1],rows[-1])

    def test_model_failure_stops_before_publication(self):
        with patch("scout.subprocess.run",return_value=subprocess.CompletedProcess([],1)) as run:
            with self.assertRaises(ValueError):
                scout.invoke("analyst",{"NKE":{}},self.doc["asOf"])
            cmd = run.call_args.args[0]
            self.assertIn("gpt-6.3-astra",cmd)
            self.assertIn("read-only",cmd)
            self.assertIn("features.shell_tool=false",cmd)
            self.assertTrue(set(run.call_args.kwargs["env"])<=set(("HOME","TMPDIR","LANG","PATH")))
