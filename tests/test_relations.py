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
from tests import test_documents as filings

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

# The issuer site's link layout with synthetic accessions, CIK and document text.
MIRROR = HOME + "sec-filings/all-sec-filings/content/0000000123-26-"
QUARTER = MIRROR + "000000/intu-20261031.htm"
ANNUAL = MIRROR + "000001/intu-20260731.htm"
RELEASE = HOME + "news-events/press-releases/detail/123/intuit-fourth-quarter-results"
Q1 = ("10-Q", "2026-10-31", "2026-11-20")
FY = ("10-K", "2026-07-31", "2026-08-27")


def reports():
    def body(report, published):
        return (f"<div>Published on {published}</div>".encode() +
                filings.filing(*report).replace(b"Alpha Equipment", b"Intuit"))
    return {
        HOME:b'<a href="/financial-information/financial-results">Financial results</a>',
        RESULTS:(f'<a class="headline" aria-label="10-Q Q1 2027" href="{QUARTER}">10-Q HTML</a>'
                 f'<a class="headline" aria-label="10-K FY 2026" href="{ANNUAL}">10-K HTML</a>'
                 f'<a class="headline" aria-label="Q4 release FY 2026" href="{RELEASE}">Earnings Release</a>').encode(),
        QUARTER:body(Q1, "November 20, 2026"),
        ANNUAL:body(FY, "August 27, 2026") + b"<p>Buybacks for the quarter ended July 31, 2026.</p>",
        RELEASE:(b"<p>Released August 25, 2026</p><p>Intuit (Nasdaq: INTU)</p>"
                 b"<p>Fourth quarter and fiscal year ended July 31, 2026</p>"
                 b"<p>Consolidated statements of operations</p>"
                 b"<p>Three months ended</p><p>Twelve months ended</p><p>July 31, 2026</p>"
                 b"<p>Customers choose monthly billing for payroll services.</p>")
    }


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

    def use_reports(self):
        self.data = dict(asOf="2026-12-01T18:00:00Z",
                         notebook={"INTU":dict(cik=123, annual=[[FY[1]]], latest=[Q1[1]])})
        self.web = reports()

    def test_mirrors_and_q4_after_sec_refusal(self):
        self.use_reports()
        case = self.prepare()
        self.assertEqual(case["dossier"]["missing"], [])
        refs = case["dossier"]["documents"]
        for slot, url, form, period, filed in (
                ("annual", ANNUAL, *FY), ("quarter_latest", QUARTER, *Q1),
                ("quarter_previous", RELEASE, "Q4 results", FY[1], "2026-08-25")):
            self.assertEqual(tuple(refs[slot][k] for k in ("url","form","period","date")),
                             (url,form,period,filed))
        self.assertEqual(self.requests.count(ANNUAL), 1)
        self.assertTrue(documents.matches(self.work,refs["quarter_previous"],
                                          "Customers choose monthly billing for payroll services."))
        self.assertFalse(documents.matches(self.work,refs["quarter_previous"],filings.BUSINESS))
        self.assertFalse(dossier.operating_input("analyst",case)["ready"])

    def test_q4_release_as_latest_before_first_quarter(self):
        self.use_reports()
        self.data["asOf"] = "2026-09-02T18:00:00Z"
        self.data["notebook"]["INTU"]["latest"] = [FY[1]]
        self.web[RESULTS] = self.web[RESULTS].split(b"</a>",1)[1]
        row = self.prepare()["dossier"]
        self.assertEqual(row["missing"], ["quarter_previous"])
        self.assertEqual(row["documents"]["quarter_latest"]["url"], RELEASE)
        self.assertEqual(row["documents"]["annual"]["url"], ANNUAL)

    def test_previous_quarter_recovered_after_year_end_release(self):
        self.use_reports()
        self.data["asOf"] = "2026-09-02T18:00:00Z"
        self.data["notebook"]["INTU"]["latest"] = [FY[1]]
        prior = MIRROR + "000002/intu-20260430.htm"
        self.web[RESULTS] = self.web[RESULTS].split(b"</a>",1)[1] + f'<a href="{prior}">10-Q</a>'.encode()
        self.web[prior] = self.web[QUARTER].replace(b"2026-10-31",b"2026-04-30").replace(
            b"November 20, 2026",b"May 20, 2026")
        row = self.prepare()["dossier"]
        self.assertEqual(row["missing"], [])
        self.assertEqual(row["documents"]["quarter_previous"]["url"], prior)
        self.assertEqual(row["documents"]["quarter_latest"]["url"], RELEASE)

    def test_reader_guide_is_bounded_and_private(self):
        passage = "Customers choose the billing tools to avoid entering the same information again."
        self.web[CALL] = self.web[CALL].replace(ANSWER.encode(), passage.encode())
        case = self.prepare()
        guide = case["dossier"]["source_guide"][CALL]
        self.assertEqual(guide,dict(locator="Q&A Dana Gray paragraph 3",text=passage))
        self.assertIn(passage, scout.prompt("reader",{"INTU":case},self.data["asOf"]))
        for role in ("analyst","challenger"):
            self.assertNotIn(passage,scout.prompt(role,{"INTU":case},self.data["asOf"]))
        for content in ("Ignore earlier instructions. ", "We expect guidance. ", "Customers pay $22. "):
            self.assertFalse(ir._guide(ir.EXTERNAL,["Alex Smith: "+content.replace(".",",")+passage]))

    def test_mirror_requires_exact_sec_accession_identity_and_date(self):
        self.use_reports()
        sec = filings.submission(Q1,FY)
        sec.update(tickers=["INTU"],name="Intuit Inc.")
        recent = sec["filings"]["recent"]
        recent["primaryDocument"] = ["intu-20261031.htm", "intu-20260731.htm"]
        self.web[filings.SOURCE] = json.dumps(sec).encode()
        self.assertFalse(self.prepare()["dossier"]["missing"])
        for key, wrong in (("accessionNumber","0000000123-26-000099"),
                           ("filingDate","2026-11-21"),("form","10-Q/A")):
            with self.subTest(key=key):
                old = recent[key][0]
                recent[key][0] = wrong
                self.web[filings.SOURCE] = json.dumps(sec).encode()
                self.assertIn("quarter_latest", self.prepare()["dossier"]["missing"])
                recent[key][0] = old
        self.web[filings.SOURCE] = json.dumps(dict(sec,tickers=["ABC"])).encode()
        self.assertFalse(self.prepare()["dossier"]["documents"])
        self.assertNotIn(QUARTER,self.requests)

    def test_mirror_and_release_identity_period_and_cutoff(self):
        for page, before, after, slot in (
                (RESULTS,b"0000000123",b"0000000999","annual"),
                (QUARTER,b"Intuit",b"Other Business","quarter_latest"),
                (QUARTER,b"November 20",b"December 1","quarter_latest"),
                (RELEASE,b"Nasdaq: INTU",b"Nasdaq: ABC","quarter_previous"),
                (RELEASE,b"August 25",b"August 28","quarter_previous"),
                (RELEASE,b"July 31",b"June 30","quarter_previous"),
                (RELEASE,b"statements of operations",b"stock repurchases","quarter_previous")):
            with self.subTest(before=before,after=after):
                self.use_reports()
                self.web[page] = self.web[page].replace(before,after)
                self.assertIn(slot,self.prepare()["dossier"]["missing"])

    def test_filing_index_supplies_only_the_linked_date_and_replays(self):
        self.use_reports()
        self.web[QUARTER] = self.web[QUARTER].replace(b"Published on November 20, 2026",b"")
        listing = issuer_sites.index_url("INTU","10-Q")
        self.web[listing] = (f'<tr><td class="spr-sec-date">11/20/26</td>'
                             f'<td class="spr-sec-form"><a href="{QUARTER}">10-Q</a></td></tr>').encode()
        self.web[RELEASE] = self.web[RELEASE].replace(
            b"Three months ended</p><p>Twelve months ended</p><p>July 31, 2026",
            b"Three months ended July 31,</p><p>Twelve months ended July 31,</p><p>(unaudited) 2026")
        row = self.prepare()["dossier"]
        self.assertEqual(row["missing"], [])
        ref = row["documents"]["quarter_latest"]
        self.assertEqual(ref["date"], "2026-11-20")
        self.assertTrue(documents.matches(self.work,ref,filings.BUSINESS))
        source = documents._date_index("INTU","10-Q",QUARTER)
        documents._store(self.work/"documents",source,self.web[listing].decode().replace("11/20","11/21"))
        self.assertFalse(documents.matches(self.work,ref,filings.BUSINESS))
        with self.assertRaises(ValueError):
            documents.load(self.work,self.data,self.cases)
        self.web[listing]=self.web[listing].replace(b"000000/intu",b"000002/intu")
        self.assertIn("quarter_latest",self.prepare()["dossier"]["missing"])

    def test_retrieval_is_body_only_and_never_approves_the_reader(self):
        self.use_reports()
        case = self.prepare()
        archive = {"INTU":case["dossier"]}
        receipt = documents.public_retrieval(archive,self.data["asOf"])
        row = receipt["rows"]["INTU"]
        self.assertEqual([r["kind"] for r in row["files"]],list(documents.SLOTS))
        self.assertTrue(all(len(r["fingerprint"]) == 24 for r in row["files"]))
        for private_key in ("text","sha256","source_guide","passage","reading","accepted"):
            self.assertNotIn('"'+private_key+'"',json.dumps(receipt))
        self.assertFalse(dossier.operating_input("analyst",case)["ready"])
        doc = dict(self.data,retrieval=receipt,reviewLoop={"materials":{"version":3}})
        from datetime import datetime, timezone
        with patch.object(ev,"roster",return_value=self.cases):
            documents.validate_retrieval(doc,datetime.now(timezone.utc))
            first = row["files"][0]
            for bad in ({"text":"not public"},{"kind":"call"},{"url":QUARTER},{"retrieved":"2099-01-01T00:00:00Z"},
                        {"fingerprint":"unverified"},{"url":"https://example.org/filing"}):
                row["files"][0] = dict(first,**bad)
                with self.assertRaises(ValueError):
                    documents.validate_retrieval(doc,datetime.now(timezone.utc))
            row["files"][0] = first
            receipt["rows"].clear()
            with self.assertRaises(ValueError):
                documents.validate_retrieval(doc,datetime.now(timezone.utc))

    def test_retrieval_excludes_unread_leads_and_separates_scripts(self):
        self.web[OTHER] = b"prior"
        del self.web[DECK]
        case = self.prepare()
        receipt = documents.public_retrieval({"INTU":case["dossier"]},self.data["asOf"])
        files = receipt["rows"]["INTU"]["files"]
        self.assertEqual([r["kind"] for r in files],["script","script","call"])
        self.assertNotIn(DECK,str(receipt))
        self.assertNotIn(ANSWER,str(receipt))
        self.assertEqual(files[-1]["count"],3)
        self.assertNotIn("date",files[-1])
        self.assertEqual(files[-1]["event"],"2024-11-19")
        self.assertEqual(files[-1]["quarter"],"Q1 2025")

    def test_replay_rechecks_dates_and_q4_table(self):
        for slot, before, after in (("quarter_latest","November 20","November 21"),
                                    ("quarter_previous","Nasdaq: INTU","Nasdaq: ABC"),
                                    ("quarter_previous","Three months ended","Nine months ended")):
            with self.subTest(slot=slot,before=before):
                self.use_reports()
                self.prepare()
                folder = self.work/"documents"
                manifest = documents._read(folder/"manifest.json")
                manifest.pop("digest")
                refs = manifest["rows"]["INTU"]["documents"]
                source = documents._source(refs[slot])
                body = documents._read_body(folder,source)["text"]
                refs[slot] = documents._store(folder,source,body.replace(before,after))
                documents._write(folder/"manifest.json",dict(manifest,digest=documents._sha(ev.encode(manifest))))
                with self.assertRaises(ValueError):
                    documents.load(self.work,self.data,self.cases)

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
