"""Offline tests for prepared public evidence and isolated research roles."""
import copy
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from engine import evidence as ev
import guard
import scout


class IssuerMaterialTests(unittest.TestCase):
    day="2026-12-24"
    cutoff="2026-12-25T02:00:00Z"
    url="https://www.sec.gov/Archives/"
    identity={"name":"Example","theme":"Software","aliases":[]}

    def sample(self):
        sample=dict(ticker="TEST",finding="Employers narrowed the scope at renewal.",
                    gap=False,investigate=False,sources=[],
                    claim="Renewing customers will retain fewer seats",score_by="2027-11-30",
                    scope_basis="Annual Item 1 reports a single team software business.",
                    offsets="Fewer paid users may be offset by more usage per retained seat.",
                    segments=[dict(name="Team software",buyer="IT managers renew collaboration licenses.",
                        driver="The quarterly filing shows automation displacing occasional seats.",
                        evidence_slot="quarter_latest",implication="Seat losses affect the only product.",
                        test="Check active seats for the same cohort at the next renewal.")],
                    **{k:"An observable customer choice." for k in scout.BUSINESS_FIELDS})
        for k in scout.MATERIALS:
            quarter=k.startswith(("call_","quarter_"))
            period="2026-06-30" if k.endswith("_previous") else "2026-09-30" if quarter else "2026-07-31"
            day="2026-08-20" if k.endswith("_previous") else "2026-11-01"
            locator=("10-K Item 1 p. 5" if k=="annual" else "10-Q p. 4" if k.startswith("quarter_")
                     else "Q&A Smith p. 5" if k.startswith("call_") else "slide 5")
            link=self.url+"edgar/data/10/"+k+".htm"
            sample[k]=f"{day} | {period} | {link} | {locator} | Buyers removed optional seats."
            sample["sources"].append(link)
        return sample

    def comparison(self):
        return dict(ticker="TEST",disposition="clear",action="No change",reason="The original buyer retained the contract.",
                    promise=f"2026-08-10 | 2026-09-30 | {self.url}prior.htm | p. 4 | Orders (units) = 120",
                    result=f"2026-10-10 | 2026-09-30 | {self.url}latest.htm | p. 3 | Orders (units) = 100")

    def test_direction_only_and_independent_source_checks(self):
        for role in ("analyst","challenger"):
            source=dict(self.identity,**self.sample(),prior="Private test",price=123)
            text=scout.prompt(role,{"TEST":source},self.cutoff)
            case=json.loads(text.splitlines()[-1])["cases"]["TEST"]
            expected=dict(self.identity)
            if role=="challenger":
                expected["claim"]=source["claim"]
            self.assertEqual(case,expected)
            self.assertIn("qualitative clue",text)
            keys=scout.schema(role)["properties"]["rows"]["items"]["required"]
            self.assertTrue(set(scout.MATERIALS)<=set(keys))
            self.assertTrue({"segments","offsets","scope_basis"}<=set(keys))
            part=scout.schema(role)["properties"]["rows"]["items"]["properties"]["segments"]["items"]
            self.assertFalse(part["additionalProperties"])
            self.assertEqual(set(part["required"]),set(scout.SEGMENT_FIELDS))
            self.assertEqual(set(part["properties"]["evidence_slot"]["enum"]),set(scout.MATERIALS))
            self.assertNotIn(source["segments"][0]["driver"],text)
        for bad in ["Shares trade at 45", "The rating is Watch", "Consensus expects lower earnings"]:
            self.assertEqual(scout.direction(dict(claim=bad)),"")
        self.assertFalse(scout.direction(dict(self.sample(),gap=True)))

    def test_segment_maps_require_distinct_business_tests_and_cited_evidence(self):
        a=self.sample()
        core=a["segments"][0]
        second=dict(name="Infrastructure",buyer="Engineers procure computing time.",
                    driver="The annual report links new workloads to capacity availability.",
                    evidence_slot="annual",implication="Spare capacity could cushion the loss of seats.",
                    test="Check workloads on newly commissioned capacity next quarter.")
        a.update(scope_basis="Annual Item 1 separates team software from infrastructure.",
                 offsets="Internal workloads must be excluded from incremental use.",
                 segments=[core,second])
        c=dict(a,countertest="Examine outside purchases at renewal.",
               segments=[dict(core,driver="Rival migration work could keep seats active."),
                         dict(second,driver="Unused reservations could mask falling use.")])
        c.pop("claim")
        for row in (a,c):
            self.assertTrue(scout.business_complete(row,self.day))
            for change in [dict(segments=[]),dict(segments="draft"),dict(scope_basis=""),
                           dict(offsets="not applicable"),dict(segments=[None]),
                           dict(segments=[core,dict(second,name="  TEAM  software ")]),
                           dict(segments=[core,dict(core,name="Infrastructure")]),
                           dict(segments=[dict(core,test="")]),dict(segments=[dict(core,buyer=None)]),
                           dict(segments=[dict(core,extra="unexpected")]),
                           dict(segments=[dict(core,evidence_slot="promise")]),
                           dict(segments=[dict(core,evidence_slot="call_previous")],
                                call_previous=f"{self.day} | unknown | {self.url} | Unavailable | No accessible answer.")]:
                with self.subTest(role="claim" in row,change=change):
                    self.assertFalse(scout.business_complete(dict(row,**change),self.day))

    def test_reconciliation_receives_both_maps_without_exporting_working_fields(self):
        a=self.sample()
        c=dict(a,countertest="Procurement may still pay for spare capacity.",
               segments=[dict(a["segments"][0],name="Collaboration tools")])
        c.pop("claim")
        packet=dict(analyst=a,challenger=c)
        prompt=scout.prompt("reconcile",{"TEST":packet},self.cutoff)
        self.assertEqual(json.loads(prompt.splitlines()[-1])["cases"]["TEST"],packet)
        self.assertIn("unresolved material differences",prompt)
        self.assertIn("segments-v1",prompt)
        self.assertIn("no inherited rating",prompt)
        self.assertTrue({"segments","scope_basis","offsets"}.isdisjoint(ev.FIELDS))

    def test_material_retry_and_absence(self):
        base=self.sample()
        self.assertEqual(scout.material_check(base,self.day),([],[]))
        self.assertTrue(scout.business_complete(base,self.day))
        for broken in ["",base["annual"].replace("2026-11-01","2026-12-25"),
                       base["annual"].replace(self.url,"https://www.sec.gov/other"),
                       base["annual"].replace("10-K","TWSE notice")]:
            self.assertIn("annual",scout.material_check(dict(base,annual=broken),self.day)[1])
        absent=f"{self.day} | unknown | {self.url} | Unavailable | No public call in the archive."
        row=dict(base,customer=absent)
        self.assertEqual(scout.material_check(row,self.day),(["customer"],[]))
        with patch("scout.batches",side_effect=[{"TEST":row},{"TEST":base}]) as batches:
            self.assertEqual(scout.business_pass("analyst",{"TEST":self.identity},self.cutoff)["TEST"],base)
            self.assertEqual(batches.call_args.args[1]["TEST"],dict(self.identity,retry_materials=["customer"]))
        with patch("scout.batches",return_value={"TEST":row}) as batches:
            self.assertTrue(scout.business_pass("analyst",{"TEST":self.identity},self.cutoff)["TEST"]["gap"])
            self.assertEqual(batches.call_count,2)

    def test_optional_calls_are_explicit_and_do_not_weaken_comparisons(self):
        sample=self.sample()
        blank=f"{self.day} | unknown | {self.url} | Unavailable | Player does not expose the audio."
        row=dict(sample,call_latest=blank,call_previous=blank)
        self.assertTrue(scout.business_complete(row,self.day))
        self.assertEqual(scout.material_check(row,self.day),([],[]))
        for bad in ("",blank.replace("unknown","2026-09-30"),blank.replace("https://","file "+" URL ")):
            self.assertFalse(scout.business_complete(dict(row,call_latest=bad),self.day))
        self.assertFalse(scout.comparison_complete(dict(self.comparison(),result=blank),self.day))
        self.assertFalse(scout.business_complete(dict(row,presentation=blank),self.day))
        trial=scout.public_docs(scout.checked_docs(row,self.day,scout.MATERIALS))
        for name in ev.OPTIONAL_CALLS:self.assertEqual(trial[name],dict(status="optional"))
        with patch("scout.batches",return_value={"TEST":row}) as run:
            self.assertFalse(scout.business_pass("analyst",{"TEST":self.identity},self.cutoff)["TEST"]["gap"])
            self.assertEqual(run.call_count,1)

    def test_call_and_quarter_boundaries(self):
        r=self.sample()
        for change in [dict(quarter_previous=r["quarter_latest"]),dict(call_latest=r["call_previous"]),
                       dict(call_latest=r["call_latest"].replace("Q&A","Prepared remarks")),
                       dict(call_latest=r["call_latest"].replace("2026-09-30","2026-09-29")),
                       dict(quarter_latest=r["annual"]),dict(customer=r["presentation"]),
                       dict(competitor=r["customer"]),dict(score_by="2032-01-01"),dict(buyer=""),
                       dict(annual=r["annual"].replace("10-K","8-K notice"))]:
            self.assertFalse(scout.business_complete(dict(r,**change),self.day),change.keys())

    def test_notice_age_issuer_and_newer_known_filing(self):
        r=self.sample()
        stale=dict(r,annual=r["annual"].replace("2026-07-31","2023-07-31"))
        self.assertFalse(scout.business_complete(stale,self.day))
        for example in (dict(cik=999),dict(annual=[["2026-08-31"]]),dict(latest=["2026-10-31"])):
            a,c=dict(TEST=self.sample()),dict(TEST=self.sample())
            d=dict(asOf=self.cutoff,notebook=dict(TEST=example))
            self.assertEqual(scout.check_reporting_periods(d,a,c),{"TEST"})
            self.assertTrue(a["TEST"]["gap"] and c["TEST"]["gap"])
        a,c=dict(TEST=self.sample()),dict(TEST=self.sample())
        d=dict(asOf=self.cutoff,indexScan={"rows":[dict(tickers=["TEST"],filings=[dict(form="10-Q",date="2026-12-01")])]})
        self.assertEqual(scout.check_reporting_periods(d,a,c),{"TEST"})
        self.assertEqual(c["TEST"]["filing_mismatch"],["quarter_latest"])

    def test_aggregators_issuer_notices_and_disagreeing_periods(self):
        for link in ("https://news.google.com/articles/lead",
                     "https://mopsov.twse.com.tw/mops/web/ajax_t05sr01_1"):
            row=self.sample()
            row["annual"]=row["annual"].replace(row["sources"][0],link)
            row["sources"][0]=link
            self.assertIn("annual",scout.material_check(row,self.day)[1])
        a,c=dict(TEST=self.sample()),dict(TEST=self.sample())
        for key in ("quarter_latest","call_latest"):
            c["TEST"][key]=c["TEST"][key].replace("2026-09-30","2026-09-27")
        self.assertTrue(scout.business_complete(c["TEST"],self.day))
        self.assertEqual(scout.check_reporting_periods(dict(asOf=self.cutoff),a,c),{"TEST"})
        for row in (a["TEST"],c["TEST"]):
            self.assertTrue(row["gap"])
            self.assertEqual(row["filing_mismatch"],["quarter_latest"])

    def test_management_comparison(self):
        r=self.comparison()
        self.assertTrue(scout.comparison_complete(r,self.day))
        for before,after in [("units","dollars"),("Orders","Shipments"),("2026-09-30","2026-06-30"),
                             ("latest","prior"),("2026-10-10","2026-08-09"),("2026-10-10","2027-01-02")]:
            self.assertFalse(scout.comparison_complete(dict(r,result=r["result"].replace(before,after)),self.day))

    def test_finish_receipts_have_no_worker_text(self):
        a=self.sample()
        c=dict(a,countertest="An existing rival offers the same tool.")
        c.pop("claim")
        r=self.comparison()
        plan=dict(versions={"TEST":"v"},candidates={"TEST":{}})
        result=dict(screened=["TEST"],unchanged=["TEST"],gaps=[],assessments=[],
                    receipt=dict(analyst=1,challenger=1,reconcile=1,verify=1))
        with tempfile.TemporaryDirectory() as scratch:
            folder=Path(scratch)
            d=dict(asOf=self.cutoff)
            a["receipt"]=c["receipt"]="test"
            scout.write(folder/"reading-packets.json",dict(cutoff=self.cutoff))
            scout.write(folder/"reading-verdicts.json",dict(rows=[{"ticker":"TEST","accepted":True,"reason":"Fixture check"}]))
            ix={k:v for k,v in scout.checked_docs(a,self.day,scout.MATERIALS).items() if k in ev.OPTIONAL_CALLS}
            sealed={"TEST":dict(reading=dict(ready=True,receipt="test",missing=[],index=ix,stored={}))}
            def material_result(value):
                return scout.review_materials(folder,d,plan,value,inputs=sealed,prior={})
            scout.save_business_passes(folder,{"TEST":a},{"TEST":c})
            scout.save_comparisons(folder,{"TEST":r})
            materials=material_result(result)
            cited=materials["rows"]["TEST"]["analyst"]["annual"]
            self.assertEqual(cited["status"],"cited")
            self.assertEqual(cited["period"],"2026-07-31")
            self.assertNotIn("Buyers removed",json.dumps(materials))
            self.assertNotIn("Orders (units)",json.dumps(materials))
            self.assertNotIn("Smith",json.dumps(materials))
            self.assertNotIn("claim",json.dumps(materials))
            self.assertNotIn("segments",json.dumps(materials))
            self.assertNotIn(a["offsets"],json.dumps(materials))
            log=dict(materials=materials,receipt=result["receipt"],gaps=[],pending=[],candidates=plan["candidates"])
            ev.validate_materials(log,{"TEST"},self.day)
            old=dict(log,prompt=ev.V3_PROMPT)
            current=dict(log,prompt=ev.digest(ev.PROMPTS))
            other=materials["rows"]["TEST"]["challenger"]
            other["call_previous"]=dict(status="optional")
            ev.validate_materials(current,{"TEST"},self.day)
            with self.assertRaises(ValueError):ev.validate_materials(old,{"TEST"},self.day)
            other["call_previous"]["url"]=self.url
            with self.assertRaises(ValueError):ev.validate_materials(current,{"TEST"},self.day)
            other["call_previous"]=dict(status="optional")
            other["customer"]=dict(status="optional")
            with self.assertRaises(ValueError):ev.validate_materials(current,{"TEST"},self.day)
            other["customer"]=materials["rows"]["TEST"]["analyst"]["customer"]
            cited["draft"]="Not a public field"
            with self.assertRaises(ValueError):ev.validate_materials(log,{"TEST"},self.day)
            c["annual"]=""
            scout.save_business_passes(folder,{"TEST":a},{"TEST":c})
            with self.assertRaises(ValueError):material_result(result)
            result["unchanged"]=[]
            materials=material_result(result)
            self.assertEqual(result["gaps"],["TEST"])
            self.assertEqual(materials["rows"]["TEST"]["challenger"]["annual"],{"status":"invalid"})
            with self.assertRaises(ValueError):
                material_result(dict(result,assessments=[dict(ticker="TEST")]))

    def test_unapproved_reference_is_withheld(self):
        src={"date":"2026-10-01","period":"2026-09-30","status":"cited",
             "locator":"p. 1","url":"https://evidence.example/statement"}
        self.assertEqual(scout.public_docs({"annual":src}),{"annual":{"status":"withheld"}})

    def test_private_audit_binds_every_role_and_preserves_pending(self):
        doc=dict(generation=ev.GENERATION,resetAt="2026-12-23T02:00:00Z",asOf=self.cutoff)
        r={"TEST":dict(self.comparison(),op_status="pass"),
           "P":dict(ticker="P",disposition="pending"),
           "Q":dict(ticker="Q",disposition="proposal",action="Price check",judgment="Context",op_status="pending")}
        a={t:dict(self.sample(),ticker=t) for t in r}
        c={t:dict(a[t],countertest="Recheck product adoption.") for t in r}
        outcomes=dict(TEST="pass",P="pending",Q="pending")
        proof=scout.segment_receipt(doc,a,c,r,outcomes)
        self.assertEqual(set(proof),{"cutoff","covered","digest"})
        self.assertEqual(proof["covered"],{"TEST":"pass"})
        self.assertNotIn("adoption",json.dumps(proof))
        for invalid in (dict(outcomes,TEST="pending"),dict(outcomes,TEST="pursue"),
                        dict(outcomes,P="pass"),dict(outcomes,Q="pass"),{}):
            with self.assertRaises(ValueError):
                scout.segment_receipt(doc,a,c,r,invalid)
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            def check():
                scout.check_segment_receipt(folder,doc,a,c,r)
            with self.assertRaisesRegex(ValueError,"Mac segment audit"):check()
            scout.write(folder/scout.BRIDGE_FILE,proof)
            check()
            for row,key in ((a["TEST"],"finding"),(c["Q"],"countertest"),(r["TEST"],"reason"),
                            (r["P"],"disposition"),(doc,"asOf"),(doc,"resetAt")):
                with patch.dict(row,{key:"Changed"}),self.assertRaises(ValueError):
                    check()
            scout.write(folder/scout.BRIDGE_FILE,dict(proof,covered={}))
            with self.assertRaises(ValueError):check()
            with self.assertRaisesRegex(ValueError,"Mac workflow"):scout.research(folder,doc,{})

    def test_finish_requires_local_audit_before_public_output(self):
        doc=dict(generation=ev.GENERATION,resetAt="2026-12-23T02:00:00Z",asOf=self.cutoff)
        prior=dict(asOf=doc["resetAt"])
        result=dict(assessments=[],unchanged=[],receipt={},screened=[],gaps=[])
        with tempfile.TemporaryDirectory() as directory,patch.object(ev,"require_parent"),\
             patch.object(ev,"roster",return_value={}),patch.object(ev,"plan",return_value=dict(candidates={})),\
             patch.object(scout,"read_materials",return_value={}):
            folder=Path(directory)
            scout.write(folder/"snapshot.json",dict(result=ev.digest(prior)))
            scout.write(folder/"plan.json",dict(versions={},candidates={}))
            scout.save_business_passes(folder,{},{})
            scout.save_comparisons(folder,{})
            with patch.object(scout,"ROOT",folder),self.assertRaisesRegex(ValueError,"Mac segment audit"):
                scout.finish(folder,doc,prior,result,external=True)
            self.assertFalse((folder/"public").exists())

    def test_open_coverage_cannot_be_silently_cleared(self):
        clear=dict(action="No change",disposition="clear",reason="Current filing still describes the same customer mix.")
        self.assertTrue(scout.cleared(clear,self.sample(),self.sample()))
        for row in (dict(clear,disposition="pending"),dict(clear,reason="")):
            self.assertFalse(scout.cleared(row,self.sample(),self.sample()))
        self.assertFalse(scout.cleared(clear,self.sample(),dict(self.sample(),gap=True)))
        draft={k:"" for k in ev.FIELDS}
        draft.update(disposition="proposal",action="Reopen",reason="Customer terms changed.")
        self.assertEqual(set(scout.proposals_only({"A":draft,"B":clear})["A"]),ev.FIELDS)
        self.assertEqual(scout.proposals_only({"B":clear}),{})


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed=scout.p.reset_seed("2026-12-26T14:00:00Z")
        cls.bundle=ev.freeze(seed)
        cls.doc=ev.replay(*cls.bundle)
        cls.log=cls.doc["reviewLoop"]
        monitor=scout.p.monitor
        sources=[dict(id=k,**spec,status="failed",count=0,lastSuccess=None)
                 for k,spec in monitor.SOURCES.items()
                 if k not in monitor.ISSUERS or monitor.ISSUERS[k] in monitor.FOCUS]
        with patch.object(monitor,"collect",return_value=dict(events=[],sources=sources)):
            cls.collected=scout.p.collect_generation(cls.doc,ev.when("2026-12-26T21:00:00Z"))

    def test_issuer_and_listing_boundaries(self):
        everyone=ev.roster(self.doc)
        self.assertEqual(set(everyone),scout.p.monitor.FOCUS)
        self.assertIn("GOOG",everyone["GOOGL"]["aliases"])
        self.assertNotIn("GOOG",everyone)
        self.assertFalse(self.log["screened"])
        for ticker in everyone:
            self.assertEqual(ev.listing(self.doc,ticker),{})
            self.assertIsNone(ev.quote_request(self.collected,ticker))
            self.assertIsNone(ev.baseline(self.collected,ticker)["date"])
        self.assertFalse(self.collected["baselines"])
        self.assertFalse(scout.published_views(self.collected))

    def test_initial_reviews_are_separate_dated_evidence(self):
        row=dict(ticker="INTU", action=ev.CASE_REVIEW, judgment="Context", reports=[],
                 confidence="Medium", event="2026-09-30", publication="2026-10-20", due="2027-11-30",
                 sources=["https://www.sec.gov/Archives/one","https://www.sec.gov/Archives/two"],
                 finding="The customer faces switching costs.",effect="Renewal alone leaves spending uncertain.",
                 counter="A competing product could charge less.",prediction="Existing customers will renew.",
                 next="Check repeat spending in the same cohort.")
        stamp="2026-12-27T02:00:00Z"
        item=ev.record(self.doc,row,stamp)
        same=ev.record(self.doc,dict(row,sources=list(reversed(row["sources"]))),stamp)
        event=dict(key=ev.review_key(dict(row,action="Monitor")))
        self.assertFalse(scout.novel_records([same],[item]))
        self.assertNotEqual(event["key"],item["key"])
        self.assertFalse(ev.fund.outcome(item))
        self.assertIn(ev.CASE_REVIEW,scout.schema("reconcile")["properties"]["rows"]["items"]["properties"]["action"]["enum"])
        self.assertIn("Case review",scout.prompt("reconcile",{},stamp))
        self.assertIn("independently",scout.prompt("verify",{"INTU":{"proposed":row}},stamp))
        for wrong in (dict(judgment="Resolves"),dict(reports=["0"*24]),dict(sources=row["sources"][:1]),
                      dict(sources=[row["sources"][0]]*2),dict(sources=row["sources"]+["https://invalid.invalid/draft"])):
            with self.assertRaises(ValueError):
                ev.record(self.doc,dict(row,**wrong),stamp)

    def test_versioned_comparison_and_isolation(self):
        identity = ev.roster(self.doc)["INTU"]
        self.assertEqual(set(identity),{"name","theme","aliases"})
        text = scout.prompt("analyst",{"INTU":identity},self.doc["asOf"])
        prior = ev.baseline(self.doc,"INTU")
        self.assertNotIn(prior["test"],text)
        self.assertIn(prior["test"],json.dumps(ev.history(self.doc,"INTU")))
        self.assertEqual(ev.PROMPTS["model"],"gpt-6.3-astra")
        self.assertNotEqual(scout.prompt("challenger",{},self.doc["asOf"]),text)
        self.assertEqual(ev.digest(self.doc),self.bundle[0]["result"])

    def test_first_material_cycle_covers_all_active_cases(self):
        new=self.collected
        prior=copy.deepcopy(self.doc)
        plan=ev.plan(new,prior)
        self.assertEqual(set(plan["candidates"]),set(ev.roster(new)))
        self.assertEqual(len(plan["candidates"]),199)
        self.assertTrue(all("Business review" in r["reasons"] for r in plan["candidates"].values()))
        prior["reviewLoop"]["materials"]["rows"]={t:{} for t in plan["versions"]}
        again=ev.plan(new,prior)
        self.assertFalse(any("Business review" in r["reasons"] for r in again["candidates"].values()))

    def test_altered_evidence_is_not_publishable(self):
        for edit in (dict(model="unknown"),dict(screened=["INTU"]),dict(versions={"INTU":"old"}),dict(verified=-1)):
            with self.assertRaises(ValueError):
                ev.validate(dict(self.doc,reviewLoop=dict(self.log,**edit)))
        changed = copy.deepcopy(self.bundle)
        changed[1].append(dict(title="Changed after analysis"))
        with self.assertRaises(ValueError):
            ev.replay(*changed)

    def test_no_prediction_credit_or_price_only_resolution(self):
        t="2301.TW"
        x=dict(ticker=t, finding="A same-day announcement.",effect="Nothing is established.",
               counter="It could be immaterial.",prediction="Expect unchanged orders.",
               next="Check the next quarter.",confidence="Low",action="Price check",reports=[],
               sources=["https://www.twse.com.tw/"],event="2026-12-23",publication="2026-12-23",
               judgment="Context",due="2027-03-31")
        now="2026-12-26T23:00:00Z"
        x.update(event="2026-12-26",publication="2026-12-26")
        date=x["event"]
        sample=dict(self.collected,baselines={t:dict(date=date,decision="Discovery",
                    prediction="Orders will rise in the next quarter.",test="Check new orders next quarter.")})
        r=ev.record(sample,x,now)
        self.assertEqual(r["original"]["date"],x["event"])
        for edit in [dict(judgment="Resolves"),dict(judgment="Supports",action="Monitor"),
                     dict(due="2026-12-23"),dict(sources=[]),dict(reports=["0"*24]),
                     dict(decision="Buy"),dict(next=""),dict(publication="2026-12-22")]:
            with self.assertRaises(ValueError):
                ev.record(sample,dict(x,**edit),now)

    def test_limit_issuer_query_to_public_fields(self):
        prefix="https://mopsov.twse.com.tw/mops/web/ajax_t05sr01_1"
        suffix="?firstin=true&stp=1&step=1&SEQ_NO=1&SPOKE_TIME=153940&SPOKE_DATE=20261223&COMPANY_ID=2301"
        self.assertTrue(ev.link_ok(prefix+suffix))
        self.assertFalse(ev.link_ok(prefix+suffix+"&tracking=abc"))
        self.assertFalse(ev.link_ok(prefix+"?file=x"))

    def test_fresh_edition_does_not_reopen_all_old_links(self):
        previous=copy.deepcopy(self.doc)
        log=previous["reviewLoop"]
        log["materials"]["rows"]={t:{} for t in ev.roster(previous)}
        log["pending"]=["INTU"]
        plan=ev.plan(self.collected,previous)
        self.assertFalse(plan["new"])
        self.assertEqual(set(plan["candidates"]),{"INTU"})
        self.assertIn("Prior lead",plan["candidates"]["INTU"]["reasons"])
        dummy={"INTU":{}}
        packet=scout.packets(self.collected,previous,plan,dummy,dummy)["INTU"]
        self.assertEqual(packet["priorSignal"],ev.prior_signal(previous,"INTU"))
        self.assertIsNone(packet["publishedView"])

    def test_recent_monitor_keeps_priority_over_older_open_record(self):
        rows = [{"key":str(k),"reviewed":k} for k in range(402,0,-1)]
        kept = scout.retain([],rows,{"NKE":"1"})
        self.assertEqual(len(kept),400)
        self.assertEqual(kept[0],rows[0])
        self.assertEqual(kept[-1],rows[-1])

    def test_reopened_case_has_original_note_even_outside_recent_history(self):
        prior=copy.deepcopy(self.doc)
        log=prior["reviewLoop"]
        log["open"]={"INTU":"original"}
        log["versions"]={"INTU":ev.digest(ev.baseline(prior,"INTU"))}
        log["records"]=[dict(ticker="INTU",key=str(i),due="2027-03-01",reports=[]) for i in range(6)]
        log["records"][-1]["key"]="original"
        plan=ev.plan(self.collected,prior)
        dummy={t:{} for t in plan["candidates"]}
        packet=scout.packets(self.collected,prior,plan,dummy,dummy)["INTU"]
        self.assertEqual(packet["openReview"]["key"],"original")
        self.assertNotIn("original",[x["key"] for x in packet["previous"]["previous"]])
        self.assertEqual(scout.novel_records([{"key":"past"},{"key":"fresh"},{"key":"fresh"}],
                                             [{"key":"past"}]),[{"key":"fresh"}])

    # Exchange transport remains testable on a synthetic eligible listing. The
    # reset roster itself deliberately carries no quote or rating.
    @patch.object(ev,"listing",return_value=dict(decision="Watch",currency="USD",asOf="2026-12-20"))
    def test_independent_exchange_close_gate(self,listing):
        self.assertEqual(ev.close_session("2026-12-24T17:59:59Z","USD"),"2026-12-23")
        self.assertEqual(ev.close_session("2026-12-24T18:00:00Z","USD"),"2026-12-24")
        self.assertEqual(ev.close_session("2026-12-28T13:00:00Z","USD"),"2026-12-24")
        self.assertEqual(ev.close_session("2026-12-28T22:00:00Z","CAD"),"2026-12-24")
        sample=dict(self.doc,asOf="2026-12-24T22:00:00Z")
        symbol="INTU"
        plan={"candidates":{symbol:{}}}
        original=copy.deepcopy(listing.return_value)
        items=["2026-12-24","USD",symbol,"123.45","https://www.nasdaq.com/market-activity/stocks/intu/historical-nocp",
               "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt","https://www.sec.gov/Archives/"]
        def collect(values,ok):
            scout.verify_closes(sample,plan,{symbol:{"close_evidence":" | ".join(values)}},
                                lambda checks:{symbol:dict(accepted=ok,reason="Fixture cross-check")})
            return plan["closes"]["rows"]
        self.assertFalse(collect(items,False))
        for i,v in enumerate(["2026-12-23","TWD","TSM","-10","https://www.nasdaq.com/market-activity/stocks/expe/historical",
                              "https://foo.example/","https://example.org/"]):
            self.assertFalse(collect(items[:i]+[v]+items[i+1:],True))
        self.assertEqual(collect(items,True)[symbol]["price"],123.45)
        self.assertEqual(original,listing.return_value)

    @patch.object(ev,"listing",return_value=dict(decision="Watch",currency="USD",asOf="2026-12-20"))
    def test_external_closing_handoff_and_verification_receipt(self,listing):
        sample=dict(self.doc,asOf="2026-12-24T22:00:00Z")
        plan={"candidates":{"INTU":{},"EXPE":{}}}
        row=dict(ticker="INTU",finding="Draft rationale",close_evidence=(
            "2026-12-24 | USD | INTU | 123.45 | https://www.nasdaq.com/market-activity/stocks/intu/historical-nocp"
            " | https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt | https://www.sec.gov/Archives/"))
        result=dict(assessments=[{}],receipt=dict(verify=2,reconcile=2))
        verdict=dict(ticker="INTU",accepted=True,reason="Fixture exchange check")
        with tempfile.TemporaryDirectory() as temp:
            work=Path(temp)
            def finish(external=True):
                scout.finish_closes(work,sample,plan,result,external=external)
                return plan["closes"]["rows"]
            self.assertEqual(finish(),{})
            self.assertEqual(plan["closes"]["requested"],["EXPE","INTU"])
            scout.write(work/"reconcile.json",dict(rows=[row]))
            scout.export_close_packets(work,sample,plan)
            packet=scout.read(work/"close-packets.json")
            self.assertNotIn("Draft rationale",json.dumps(packet))
            self.assertEqual(set(packet["cases"]),{"INTU"})
            self.assertEqual(finish(),{})
            def answer(rows,batch=packet["batch"]):
                scout.write(work/"close-verdicts.json",dict(batch=batch,rows=rows))
            answer([dict(verdict,accepted=False)])
            self.assertEqual(finish(),{})
            answer([verdict])
            self.assertEqual(finish()["INTU"]["price"],123.45)
            result["receipt"]["verify"]=1
            with self.assertRaises(ValueError):
                finish()
            result["receipt"]["verify"]=2
            for rows in [[verdict,verdict],[dict(verdict,ticker="EXPE")],[dict(verdict,accepted="true")]]:
                answer(rows)
                with self.assertRaises(ValueError):
                    finish()
            answer([verdict],"other")
            with self.assertRaises(ValueError):
                finish()
            answer([verdict])
            self.assertIn("INTU",finish())
            scout.write(work/"reconcile.json",dict(rows=[dict(row,close_evidence=row["close_evidence"].replace("123.45","234.56"))]))
            with self.assertRaises(ValueError):
                finish()
            self.assertEqual(finish(external=False)["INTU"]["price"],123.45)
            scout.write(work/"reconcile.json",dict(rows=[]))
            with self.assertRaises(ValueError):
                finish()
            (work/"close-verdicts.json").unlink()
            self.assertEqual(finish(),{})
            scout.export_close_packets(work,sample,plan)
            answer([],scout.read(work/"close-packets.json")["batch"])
            self.assertEqual(finish(),{})

    def test_independent_verifier_effort(self):
        for role in ("analyst","challenger","reconcile","verify"):
            with self.subTest(role=role), patch("scout.subprocess.run",return_value=subprocess.CompletedProcess([],1)) as run:
                with self.assertRaises(ValueError):
                    scout.invoke(role,{"INTU":{}},self.doc["asOf"])
                cmd=run.call_args.args[0]
                expected="persistent" if role=="verify" else "high"
                self.assertIn('model_reasoning_effort="'+expected+'"',cmd)
                self.assertIn("gpt-6.3-astra",cmd)
                self.assertEqual(run.call_count,1)

    def test_model_failure_stops_before_publication(self):
        with patch("scout.subprocess.run",return_value=subprocess.CompletedProcess([],1)) as run:
            with self.assertRaises(ValueError):
                scout.invoke("analyst",{"NKE":{}},self.doc["asOf"])
            cmd = run.call_args.args[0]
            self.assertIn("gpt-6.3-astra",cmd)
            self.assertIn("read-only",cmd)
            self.assertIn("features.shell_tool=false",cmd)
            self.assertTrue(set(run.call_args.kwargs["env"])<=set(("HOME","TMPDIR","LANG","PATH")))
