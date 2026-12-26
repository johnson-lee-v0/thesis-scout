"""Offline integration of the source collector, local proof and public handoff."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import scout
from engine import documents, dossier, evidence as ev, issuer_sites, relations as ir
from tests import test_call_sources as calls

HOME = issuer_sites.SITES["INTU"]
RESULTS = HOME + "financial-information/financial-results"
DAY = HOME + "news-events/investor-day"
DECK = HOME + "deck.pdf"
SCRIPT = HOME + "Q1_Earnings_Script.pdf"
OTHER = HOME + "remarks.pdf"
BASE = calls.BASE.replace("/abc/", "/intu/")
CALL = BASE + "71-q1-2025/"
ANSWER = "Customers need recurring help with the monthly close."
SLIDE = "Independent owners select a payroll provider."


def fixtures():
    return {
        HOME:b'<a href="/news-events/investor-day">Investor Day</a>'
             b'<a href="/financial-information/financial-results">Financial results</a>'
             b'<a href="/copy/deck.pdf">Presentation</a>',
        DAY:b'<a href="/deck.pdf">Presentation</a>',
        RESULTS:b'<a href="/unrelated.pdf">Acquisition presentation</a>'
                b'<a href="/Q1_Earnings_Script.pdf">Transcript</a>'
                b'<a href="/remarks.pdf">Transcript</a>',
        DECK:b"deck", SCRIPT:b"script", OTHER:b"prior",
        BASE:calls.index(calls.LATEST).replace(b"/abc/", b"/intu/").replace(b'"ABC"', b'"INTU"'),
        CALL:calls.call(calls.PREPARED, calls.HANDOFF, calls.QUESTION,
                        calls.turn("Dana Gray", "CEO", [ANSWER])).replace(b"/abc/", b"/intu/")
    }


def pages(raw):
    return {b"deck":["Investor Day September 17, 2024", SLIDE],
            b"script":["November 19, 2024", "The operator will open the line."],
            b"prior":["Conference Call Remarks August 28, 2024", "Questions will follow."]}[raw]


class InvestorRelationsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.data = dict(asOf="2024-12-20T13:00:00Z", notebook={"INTU":dict(cik=896878)})
        self.cases = {"INTU":dict(name="Intuit", theme="Software", aliases=[])}
        self.web = fixtures()

    def prepare(self):
        def get(url):
            if url not in self.web:
                raise OSError()
            return self.web[url]
        with patch.object(documents._Reader,"get",side_effect=get) as fetch, patch.object(ir,"_pages",side_effect=pages):
            archive = documents.prepare(self.work,self.data,self.cases)
        self.assertEqual(archive,documents.load(self.work,self.data,self.cases))
        self.requests = [x.args[0] for x in fetch.call_args_list]
        return dossier.inputs(self.cases,archive)["INTU"]

    def test_primary_archive_first_and_no_automatic_receipt(self):
        case = self.prepare()
        leads = case["dossier"]["investor_relations"]
        self.assertEqual([v["url"] for v in leads],[DECK,SCRIPT,OTHER,CALL])
        self.assertEqual([v["form"] for v in leads],[ir.DECK,ir.SCRIPT,ir.SCRIPT,ir.EXTERNAL])
        self.assertEqual([v["count"] for v in leads],[2,2,2,3])
        self.assertNotIn(HOME+"copy/deck.pdf",self.requests)
        self.assertNotIn(HOME+"unrelated.pdf",self.requests)
        self.assertEqual(case["dossier"]["missing"],list(documents.SLOTS))
        for role in ("reader","analyst","challenger"):
            text = scout.prompt(role,{"INTU":case},self.data["asOf"])
            packet = json.loads(text.splitlines()[-1])["cases"]["INTU"]
            self.assertNotIn(ANSWER,text)
            self.assertNotIn(SLIDE,text)
            self.assertNotIn("sha256",text)
            self.assertEqual("investor_relations" in packet,role=="reader")
            if role=="reader":
                self.assertEqual(packet["issuer_site"],HOME)
                self.assertEqual(packet["investor_relations"][0]["event"],"2024-09-17")
            else:
                self.assertFalse(packet["ready"])
                self.assertNotIn(CALL,text)

    def check(self, case, key, url, passage, locator, end="2024-10-31", published="2024-11-19"):
        line = " | ".join((published,end,url,locator,"Customers rely on payroll."))
        row = dict(ticker="INTU",sources=[url])
        row[key], row[key+"_passage"] = line, passage
        checked = scout.checked_docs(row,"2024-12-20",scout.MATERIALS)
        result = dossier.check_reader(self.work,case,row,checked)
        self.assertIn("annual",result["missing"])
        return result["stored"].get(key)

    def test_verify_exact_slide_and_live_exchange(self):
        case = self.prepare()
        def call(u=CALL, text=ANSWER, at="Q&A Dana Gray paragraph 3", **kwargs):
            return self.check(case,"call_latest",u,text,at,**kwargs)
        self.assertEqual(len(call()),24)
        self.assertFalse(call(at="Q&A Dana Gray paragraph 2"))
        self.assertFalse(call(at="Q&A Morgan Lane paragraph 3"))
        self.assertFalse(call(text="Invented supporting statement."))
        self.assertFalse(call(end="2024-04-30"))
        self.assertFalse(call(published="2024-11-18"))
        self.assertFalse(call(u=SCRIPT))
        self.assertFalse(call(u=OTHER))
        self.assertFalse(call(u=BASE))
        self.assertFalse(call(u=calls.CALL))
        self.assertEqual(len(self.check(case,"presentation",DECK,SLIDE,"slide 2")),24)
        self.assertFalse(self.check(case,"presentation",DECK,SLIDE,"slide 1"))
        self.assertFalse(self.check(case,"presentation",DECK,SLIDE,"page 0"))

    def test_replay_rejects_modified_body_or_changed_issuer(self):
        case = self.prepare()
        folder = self.work/"documents"
        leads = case["dossier"]["investor_relations"]
        with self.assertRaises(ValueError):
            ir.validate("NVDA","Other",folder,leads,ev.when(self.data["asOf"]).date())
        source = ir._source("INTU","Intuit",leads[0])
        documents._store(folder,source,"Replaced text")
        with self.assertRaises(ValueError):
            documents.load(self.work,self.data,self.cases)

    def test_no_parser_or_transcript_is_a_lead_only(self):
        self.web[CALL] = b"<html>Access denied</html>"
        del self.web[DECK]
        case = self.prepare()
        leads = case["dossier"]["investor_relations"]
        self.assertNotIn("sha256",leads[0])
        self.assertNotIn("sha256",leads[-1])
        self.assertFalse(ir._pages(b"<html>error</html>"))
        with patch("subprocess.run",side_effect=subprocess.TimeoutExpired("pdf",1)):
            self.assertFalse(ir._pages(b"%PDF-test"))

    def test_cutoff_and_undated_landing_pages(self):
        self.data["asOf"] = "2024-10-01T10:00:00Z"
        leads = self.prepare()["dossier"]["investor_relations"]
        self.assertEqual([v["url"] for v in leads],[DECK,OTHER])
        self.assertEqual(ir._event("August 1, 2024 or November 15, 2024"),"")
        self.assertFalse(ir._current(dict(form=ir.DECK,event="2021-10-01"),ev.when(self.data["asOf"]).date()))

    def test_portal_links_separate_from_public_receipts(self):
        js = (ev.ROOT/"web/app.js").read_text()
        code = js[js.index("  const issuerPortals="):js.index("  function inspectDocuments(")]
        portals = json.JSONDecoder().raw_decode(code.split("=",1)[1])[0]
        self.assertEqual(portals,issuer_sites.SITES)
        if shutil.which("node"):
            values = subprocess.check_output(["node","-e",code+
                'console.log(JSON.stringify(["INTU","NVDA","unknown"].map(documentLinks)))'])
            intu, nvda, none = json.loads(values)
            self.assertEqual([r[1] for r in intu[:2]],[RESULTS,DAY])
            self.assertTrue(all(v[1].startswith(BASE) for v in intu[2:]))
            self.assertEqual(nvda[0][1],portals["NVDA"])
            self.assertEqual(none,[])
