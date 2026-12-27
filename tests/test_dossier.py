"""No network or live worker calls. Demonstrate the reading barrier on fixture filings."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import scout
from engine import documents, dossier, evidence as ev
from tests import test_documents as source


class ReadingGate(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.d = dict(asOf="2026-08-06T18:00:00Z", notebook={"ABC": dict(cik=123)})
        self.ids = {"ABC": dict(name="Alpha Equipment", aliases=[], theme="Tools")}
        roster = patch.object(ev, "roster", return_value=self.ids)
        roster.start()
        self.addCleanup(roster.stop)
        filings = (source.Q2, source.Q1, source.ANNUAL)
        pages = {source.SOURCE: json.dumps(source.submission(*filings)).encode()}
        pages.update({source.link(i): source.filing(*args) for i, args in enumerate(filings)})
        with patch.object(documents._Reader, "get", side_effect=pages.__getitem__):
            archive = documents.prepare(self.work, self.d, self.ids)
        scout.write(self.work/"identities.json", dossier.inputs(self.ids, archive))
        self.rows = {"ticker":"ABC", "sources":[]}
        for key in ev.BUSINESS_DOCS:
            ref = archive["ABC"]["documents"].get(key)
            if ref:
                day, period, link = (ref[k] for k in ("date","period","url"))
                locator = ref["form"]+" Item 1"
            else:
                _, period, day = source.Q1 if key == "call_previous" else source.Q2
                link = "https://"+key.replace("_","-")+".example/reading"
                locator = "Q&A Lee p. 2" if key.startswith("call_") else "slide 4"
            self.rows[key] = f"{day} | {period} | {link} | {locator} | Distributors service the installed base."
            self.rows[key+"_passage"] = source.BUSINESS if ref else "Equipment requires regular maintenance."
            self.rows["sources"].append(link)
        self.calls = []

    def ask(self, role, cases):
        self.calls.append(role)
        self.assertEqual(set(cases), {"ABC"})
        if role == "reader":
            return {"ABC": self.rows}
        self.assertEqual(role, "verify")
        self.assertNotIn("claim", cases["ABC"]["documentReview"])
        return {"ABC":dict(ticker="ABC", accepted=True, reason="Checked all fixture passages.")}

    def analyst(self, inputs):
        raw = {k:v for k,v in self.rows.items() if not k.endswith("_passage")}
        return dict(raw, gap=False,investigate=False,receipt=inputs["ABC"]["reading"]["receipt"],
                    claim="Equipment owners will renew service agreements",
                    score_by="2027-06-30",finding="Distributors have distinct repair contracts.",
                    scope_basis="Annual Item 1 describes a single equipment business.",
                    offsets="Longer replacement intervals could increase repair demand.",
                    segments=[dict(name="Equipment",buyer="Plant operators buy through distributors.",
                        driver="Service schedules in the annual filing imply repeat repairs.",
                        evidence_slot="annual",implication="The installed base supports recurring contracts.",
                        test="Compare contract renewals after the next annual shutdown.")],
                    **{k:"Factory purchasing managers choose the service plan." for k in scout.BUSINESS_FIELDS})

    def test_unavailable_calls_retried_omitted_and_verified_without_transcript(self):
        original=self.analyst({"ABC":{"reading":{"receipt":"initial"}}})
        for k in ev.OPTIONAL_CALLS:
            self.rows["sources"].remove(self.rows[k].split("|")[2].strip())
            self.rows[k]="2026-08-06 | unknown | https://issuer.example/archive | Unavailable | Recording could not be heard."
            self.rows[k+"_passage"]=""
        sealed=scout.read_materials(self.work,self.d,self.ask)
        self.assertEqual(self.calls, ["reader","reader","verify"])
        read=sealed["ABC"]["reading"]
        self.assertTrue(read["ready"])
        self.assertEqual(set(read["omitted_calls"]),ev.OPTIONAL_CALLS)
        self.assertEqual(set(read["index"]),set(ev.BUSINESS_DOCS)-ev.OPTIONAL_CALLS)
        self.assertEqual(scout.read(self.work/"reading-audit.json")["recovered"],0)
        packet=scout.read(self.work/"reading-packets.json")
        self.assertEqual(set(packet["cases"]["ABC"]["omitted_calls"]),ev.OPTIONAL_CALLS)
        self.assertEqual(scout.read_materials(self.work,self.d,replay=True),sealed)
        analyst=self.analyst(sealed)
        self.assertFalse(scout.validate_pass(self.work,"analyst",sealed,{"ABC":analyst}))
        original["receipt"]=read["receipt"]
        original["sources"]=[original[k].split("|")[2].strip() for k in ev.BUSINESS_DOCS]
        self.assertEqual(scout.validate_pass(self.work,"analyst",sealed,{"ABC":original}),{"ABC"})
        self.assertFalse(original["claim"])

    def test_webcast_has_a_checkable_timestamp_and_no_signed_destination(self):
        url=scout.guard.WINBOND_REPLAY
        case={"2344.TW":dict(name="Winbond",theme="Memory",aliases=[])}
        payload=json.loads(scout.prompt("reader",case,self.d["asOf"]).splitlines()[-1])
        self.assertEqual(payload["cases"]["2344.TW"]["replay_lead"]["url"],url)
        self.assertNotIn("audio",payload["cases"]["2344.TW"]["replay_lead"])
        lead=scout.replay_lead("2344.TW","2026-12-26T19:00:00Z")
        self.assertTrue(lead["audio"].endswith(".mp3"))
        self.assertFalse(scout.guard.research_link(lead["audio"]))
        self.assertIsNone(scout.replay_lead("2345.TW","2026-12-26T19:00:00Z"))
        self.assertTrue(scout.guard.research_link(url))
        self.assertFalse(scout.guard.research_link(url+"?other=1"))
        field="2026-08-06 | 2026-06-30 | "+url+" | Q&A recording James Chen 1:03:27 | A phased installation depends on commitments."
        row=dict(self.rows,call_latest=field,sources=self.rows["sources"]+[url])
        def parse(value):
            return scout.checked_docs(dict(row,call_latest=value),"2026-08-06",scout.MATERIALS)["call_latest"]
        ref=parse(field)
        self.assertEqual(ref["locator"],"Q&A · 1:03:27")
        self.assertTrue(ev.disclosable(ref))
        self.assertEqual(parse(field.replace("James Chen ",""))["status"],"invalid")
        for bad in ("slide 3","01:89:12","player"):
            self.assertEqual(parse(field.replace("1:03:27",bad))["status"],"invalid")
        signed=url+"?"+"to"+"ken"+"=fixture"
        self.assertEqual(scout.checked_docs(dict(row,sources=[signed],call_latest=field.replace(url,signed)),
                         "2026-08-06",scout.MATERIALS)["call_latest"]["status"],"invalid")

    def test_read_then_check_then_forecast(self):
        sealed = scout.read_materials(self.work,self.d,self.ask)
        self.assertEqual(self.calls, ["reader","verify"])
        self.assertEqual(scout.read_materials(self.work,self.d,replay=True), sealed)
        self.assertEqual(len(sealed["ABC"]["reading"]["stored"]), 3)
        a = self.analyst(sealed)
        self.assertEqual(scout.validate_pass(self.work,"analyst",sealed,{"ABC":a}),set())
        for role in ("analyst","challenger"):
            payload = dict(sealed["ABC"],claim=a["claim"],history="Do not forward")
            packet = json.loads(scout.prompt(role,{"ABC":payload},self.d["asOf"]).splitlines()[-1])
            identity = packet["cases"]["ABC"]
            self.assertNotIn("history",identity)
            self.assertNotIn(source.FINANCE, str(packet))
            self.assertNotIn(source.BUSINESS, str(packet))
            self.assertTrue(identity["ready"])
            self.assertEqual("document_index" in identity, role=="analyst")
            self.assertEqual("claim" in identity, role=="challenger")
        a["annual"] = a["annual"].replace(source.link(2),source.link(0))
        self.assertEqual(scout.validate_pass(self.work,"analyst",sealed,{"ABC":a}),{"ABC"})
        self.assertEqual(a["claim"],"")
        self.assertEqual(a["segments"],[])

    def test_segment_evidence_must_be_present_in_the_reviewed_materials(self):
        sealed=scout.read_materials(self.work,self.d,self.ask)
        a=self.analyst(sealed)
        a["segments"][0]["evidence_slot"]="uncited"
        self.assertEqual(scout.validate_pass(self.work,"analyst",sealed,{"ABC":a}),{"ABC"})
        self.assertTrue(a["gap"])
        self.assertEqual((a["claim"],a["segments"],a["offsets"],a["scope_basis"]),("",[],"",""))

    def test_unmatched_document_retries_then_blocks_forecast(self):
        self.rows["annual_passage"]="A made up passage in a real filing."
        sealed=scout.read_materials(self.work,self.d,self.ask)
        self.assertEqual(self.calls,["reader","reader"])
        self.assertEqual(sealed["ABC"]["reading"]["missing"],["annual"])
        self.assertEqual(scout.reading_checks(self.work),0)
        a=self.analyst(sealed)
        self.assertEqual(scout.validate_pass(self.work,"analyst",sealed,{"ABC":a}),{"ABC"})
        self.assertTrue(a["gap"])
        self.assertFalse(a["claim"])

    def test_complementary_retry_rechecks_and_seals_exact_combination(self):
        first=copy.deepcopy(self.rows)
        url=first["call_previous"].split("|")[2].strip()
        first["sources"].remove(url)
        first["call_previous_passage"]=""
        retry=dict(self.rows,sources=[url,url],customer_passage="")
        def ask(role,cases):
            if role=="reader":
                if "retry_materials" in cases["ABC"]:
                    self.assertEqual(cases["ABC"]["retry_materials"],["call_previous"])
                    return {"ABC":retry}
                return {"ABC":first}
            self.assertEqual(cases["ABC"]["documentReview"],self.rows)
            return self.ask(role,cases)
        sealed=scout.read_materials(self.work,self.d,ask)
        self.assertEqual(self.calls,["verify"])
        audit=scout.read(self.work/"reading-audit.json")
        self.assertEqual(audit["before"]["call_previous"],1)
        self.assertEqual((audit["after"]["call_previous"],audit["recovered"],audit["ready"]),(0,1,1))
        self.assertTrue(sealed["ABC"]["reading"]["ready"])
        self.assertEqual(scout.read_materials(self.work,self.d,replay=True),sealed)
        retry["call_previous_passage"]="Changed after independent verification."
        scout.write(self.work/"reader-retry.json",{"ABC":retry})
        with self.assertRaises(ValueError):
            scout.read_materials(self.work,self.d,replay=True)

    def test_retry_cannot_displace_valid_call_or_mismatch_fiscal_period(self):
        first=dict(self.rows,call_previous_passage="")
        scout.write(self.work/"reader.json",{"ABC":first})
        for field in (self.rows["call_previous"].replace("call-previous","call-latest"),
                      self.rows["call_previous"].replace("2026-03-31","2026-03-30")):
            with self.subTest(field=field):
                retry=dict(self.rows,call_previous=field,sources=[field.split("|")[2].strip()],
                           call_latest="",quarter_previous="")
                scout.write(self.work/"reader-retry.json",{"ABC":retry})
                # No accepted verdict exists. The unsupported answer is removed,
                # and the intact latest call still goes to independent review.
                self.assertIsNone(scout.read_materials(self.work,self.d))
                packet=scout.read(self.work/"reading-packets.json")["cases"]["ABC"]
                self.assertEqual(packet["omitted_calls"],["call_previous"])
                self.assertEqual(packet["documentReview"]["call_previous"],"")
                self.assertEqual(packet["documentReview"]["call_previous_passage"],"")
                self.assertEqual(packet["documentReview"]["call_latest"],self.rows["call_latest"])
                self.assertFalse((self.work/"business-inputs.json").exists())

    def test_retry_cannot_supply_a_missing_source_for_another_passage(self):
        first=copy.deepcopy(self.rows)
        url=first["presentation"].split("|")[2].strip()
        first["sources"].remove(url)
        first["capital_allocation"]=first["presentation"]
        retry=dict(self.rows,sources=[url],capital_allocation_passage="")
        scout.write(self.work/"reader.json",{"ABC":first})
        scout.write(self.work/"reader-retry.json",{"ABC":retry})
        sealed=scout.read_materials(self.work,self.d)
        self.assertEqual(sealed["ABC"]["reading"]["missing"],["capital_allocation"])
        self.assertFalse(sealed["ABC"]["reading"]["ready"])
        self.assertEqual(scout.reading_checks(self.work),0)

    def test_combined_sources_still_need_independent_acceptance(self):
        scout.write(self.work/"reader.json",{"ABC":dict(self.rows,customer_passage="")})
        scout.write(self.work/"reader-retry.json",{"ABC":dict(self.rows,annual_passage="")})
        scout.read_materials(self.work,self.d)
        self.assertFalse((self.work/"business-inputs.json").exists())
        packet=scout.read(self.work/"reading-packets.json")
        self.assertEqual(packet["cases"]["ABC"]["documentReview"],self.rows)
        rejected=dict(ticker="ABC",accepted=False,reason="Customer could not be confirmed.")
        scout.write(self.work/"reading-verdicts.json",dict(batch=packet["batch"],rows=[rejected]))
        sealed=scout.read_materials(self.work,self.d)
        self.assertEqual(sealed["ABC"]["reading"]["missing"],[])
        self.assertFalse(sealed["ABC"]["reading"]["ready"])

    def test_malformed_retry_never_reaches_verifier(self):
        scout.write(self.work/"reader.json",{"ABC":dict(self.rows,annual_passage="")})
        for bad in (dict(sources=" ".join(self.rows["sources"])),dict(sources=[{}]),dict(customer=None)):
            with self.subTest(bad=bad):
                scout.write(self.work/"reader-retry.json",{"ABC":dict(self.rows,**bad)})
                with self.assertRaises(ValueError):
                    scout.read_materials(self.work,self.d)
                self.assertFalse((self.work/"reading-packets.json").exists())

    def test_missing_reader_and_fabricated_receipt_fail(self):
        with self.assertRaises(FileNotFoundError):
            scout.read_materials(self.work,self.d,replay=True)
        sealed=scout.read_materials(self.work,self.d,self.ask)
        a=dict(self.analyst(sealed),receipt="wrong")
        self.assertEqual(scout.validate_pass(self.work,"analyst",sealed,{"ABC":a}),{"ABC"})
        self.assertEqual(a["claim"],"")
        self.rows["customer_passage"]="Different after the independent check."
        scout.write(self.work/"reader.json",{"ABC":self.rows})
        with self.assertRaises(ValueError):
            scout.read_materials(self.work,self.d,replay=True)

    def test_external_order_and_negative_verdict(self):
        scout.write(self.work/"reader.json",{"rows":[self.rows]})
        scout.read_materials(self.work,self.d)
        self.assertFalse((self.work/"business-inputs.json").exists())
        packet=scout.read(self.work/"reading-packets.json")
        rejected=dict(ticker="ABC",accepted=False,reason="A source was not independently accessible.")
        scout.write(self.work/"reading-verdicts.json",dict(batch=packet["batch"],rows=[rejected]))
        sealed=scout.read_materials(self.work,self.d)
        self.assertFalse(sealed["ABC"]["reading"]["ready"])
        scout.write(self.work/"analyst.json",{})
        with self.assertRaises(ValueError):
            scout.read_materials(self.work,self.d,self.ask)

    def test_note_changes_require_new_verification(self):
        a={"ABC":self.analyst({"ABC":{"reading":{"receipt":"checked"}}})}
        row=dict.fromkeys(ev.FIELDS,"")
        row.update(ticker="ABC",action="Monitor",disposition="proposal",promise="Original promise",result="Result",
                   reason="Equipment and repairs form one consolidated business.")
        def packet():
            with patch.object(ev,"baseline",return_value=dict(test="Original test")):
                return scout.verification_packet(self.d,{},a,{},{"ABC":row})
        # A missing independent challenger cannot reach the verifier.
        with self.assertRaises(KeyError):
            packet()
        c={"ABC":dict(a["ABC"],finding="Challenging evidence.",
                      countertest="Check how many factories brought service in house.")}
        c["ABC"].pop("claim")
        with patch.object(ev,"baseline",return_value=dict(test="Original test")):
            first=scout.verification_packet(self.d,{},a,c,{"ABC":row})
            verdict=dict(ticker="ABC",accepted=True,reason="Checked primary sources.")
            scout.save_verdicts(self.work,"verify",first,{"ABC":verdict})
            self.assertTrue(scout.verified_rows(self.work,"verify",first)["ABC"]["accepted"])
            self.assertEqual(first["cases"]["ABC"]["reconciliation"],row["reason"])
            self.assertNotIn("reconciliation",first["cases"]["ABC"]["proposed"])
            for key in ("result","finding","promise","reason"):
                changed=scout.verification_packet(self.d,{},a,c,{"ABC":dict(row,**{key:"Changed"})})
                with self.assertRaises(ValueError):
                    scout.verified_rows(self.work,"verify",changed)
            for k in (0,1):
                passes=copy.deepcopy([a,c])
                passes[k]["ABC"]["segments"][0]["driver"]="Revised after the original review."
                changed=scout.verification_packet(self.d,{},*passes,{"ABC":row})
                with self.assertRaises(ValueError):
                    scout.verified_rows(self.work,"verify",changed)
            for answers in ([],[verdict,verdict],[dict(verdict,accepted=1)],[dict(verdict,reason="")]):
                with self.assertRaises(ValueError):
                    dossier.decisions(first,dict(batch=first["batch"],rows=answers))

    def test_new_public_shape_in_collection_inspector(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node is required for browser logic")
        js=(ev.ROOT/"web/app.js").read_text()
        helper=js[js.index("  function fieldValue("):js.index("  function inspect(n)")]
        script="""
const assert=require("node:assert/strict");
const ref={status:"cited",date:"2026-05-02",period:"2026-03-31",locator:"Item 1",
  url:"https://www.sec.gov/Archives/",fingerprint:"a".repeat(24),draft:"private"};
const rows={ABC:{analyst:{annual:ref},draft:{},challenger:{call_latest:{status:"optional"}}}};
const loop={materials:{version:3,rows},pending:[]};
const book={ABC:{name:"Company"}}, data={sources:[],asOf:"2026-05-31"}, checks={ABC:"checked"};
assert.deepEqual(fieldValue("ABC",0).feeds,[]);
assert.equal(fieldValue("ABC",1).check,"checked");
assert.equal(fieldValue("ABC",1).citations.draft,undefined);
assert.equal(fieldValue("ABC",2).annual.fingerprint,ref.fingerprint);
assert.equal(fieldValue("ABC",2).annual.draft,undefined);
assert.equal(fieldValue("ABC",3).call_latest.status,"optional");
assert.equal(fieldValue("ABC",4),null);
loop.materials.version=2;
assert.equal(fieldValue("ABC",2).annual.fingerprint,undefined);
"""
        subprocess.run([node,"-e",helper+script],check=True,timeout=10)
