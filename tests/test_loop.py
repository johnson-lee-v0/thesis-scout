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
        return dict(ticker="TEST",finding="Procurement narrowed the renewal scope.",
                    gap=False,investigate=False,sources=[self.url],
                    claim="Renewing customers will retain fewer seats",
                    **{k:f"{self.day} | {self.url} | {k} section | Buyers removed optional seats."
                       for k in scout.MATERIALS})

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
        for bad in ["Shares trade at 45", "The rating is Watch", "Consensus expects lower earnings"]:
            self.assertEqual(scout.direction(dict(claim=bad)),"")

    def test_material_retry_and_absence(self):
        base=self.sample()
        self.assertEqual(scout.material_check(base,self.day),([],[]))
        for broken in ["",base["filing"].replace(self.day,"2026-12-25"),
                       base["filing"].replace(self.url,"https://www.sec.gov/other")]:
            self.assertEqual(scout.material_check(dict(base,filing=broken),self.day)[1],["filing"])
        absent=f"{self.day} | {self.url} | Unavailable | No public call in the archive."
        row=dict(base,earnings_call=absent)
        self.assertEqual(scout.material_check(row,self.day),(["earnings_call"],[]))
        with patch("scout.batches",side_effect=[{"TEST":row},{"TEST":base}]) as batches:
            self.assertEqual(scout.business_pass("analyst",{"TEST":self.identity},self.cutoff)["TEST"],base)
            self.assertEqual(batches.call_args.args[1]["TEST"],dict(self.identity,retry_materials=["earnings_call"]))
        none=dict(base,**{k:absent for k in scout.MATERIALS})
        with patch("scout.batches",return_value={"TEST":none}) as batches:
            self.assertTrue(scout.business_pass("analyst",{"TEST":self.identity},self.cutoff)["TEST"]["gap"])
            self.assertEqual(batches.call_count,2)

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
        cls.bundle = [scout.read(ev.ROOT/k) for k in ev.PUBLIC]
        cls.doc = ev.replay(*cls.bundle)
        cls.log = cls.doc["reviewLoop"]

    def test_issuer_and_listing_boundaries(self):
        everyone = ev.roster(self.doc)
        self.assertEqual(set(everyone),set(self.log["screened"]))
        self.assertIn("GOOG",everyone["GOOGL"]["aliases"])
        self.assertNotIn("GOOG",everyone)
        self.assertEqual(self.doc["decisions"]["TSM"]["currency"],"USD")
        self.assertEqual(ev.listing(self.doc,"TSM")["currency"],
                         "TWD" if ev.fund.fresh(self.doc) else "USD")
        self.assertEqual(ev.listing(self.doc,"ASX")["currency"],"TWD")
        self.assertEqual(ev.listing(self.doc,"2301.TW")["currency"],"TWD")
        if ev.fund.fresh(self.doc):
            self.assertEqual(set(everyone),set(self.doc["fund"]["cases"])|set(self.doc["fund"]["coverage"]["picks"]))
        else:
            self.assertTrue(set(self.doc["decisions"])<=set(everyone))
        self.assertTrue(set(self.doc["outlooks"]["names"])<=set(everyone))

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
        x.update(event=ev.baseline(self.doc,t)["date"],publication=ev.baseline(self.doc,t)["date"])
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

    def test_reopened_case_has_original_note_even_outside_recent_history(self):
        plan=ev.plan(self.doc,self.doc)
        dummy={t:{} for t in plan["candidates"]}
        pack=scout.packets(self.doc,self.doc,plan,dummy,dummy)
        for t,k in self.log["open"].items():
            self.assertEqual(pack[t]["openReview"]["key"],k)
        self.assertEqual(scout.novel_records([{"key":"past"},{"key":"fresh"},{"key":"fresh"}],
                                             [{"key":"past"}]),[{"key":"fresh"}])

    def test_independent_exchange_close_gate(self):
        self.assertEqual(ev.close_session("2026-12-24T17:59:59Z","USD"),"2026-12-23")
        self.assertEqual(ev.close_session("2026-12-24T18:00:00Z","USD"),"2026-12-24")
        self.assertEqual(ev.close_session("2026-12-28T13:00:00Z","USD"),"2026-12-24")
        self.assertEqual(ev.close_session("2026-12-28T22:00:00Z","CAD"),"2026-12-24")
        sample=dict(self.doc,asOf="2026-12-24T22:00:00Z")
        symbol="INTU"
        plan={"candidates":{symbol:{}}}
        original=copy.deepcopy(sample["decisions"][symbol])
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
        self.assertEqual(original,sample["decisions"][symbol])

    def test_external_closing_handoff_and_verification_receipt(self):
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
