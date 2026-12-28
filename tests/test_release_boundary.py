"""Offline checks for public review receipts and private planning inputs."""
from copy import deepcopy
from datetime import timedelta
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tests.test_publish import generation_sources

import guard
import scout
from engine import evidence as ev


def stock_call(ticker):
    return dict(ticker=ticker,rating="Watch",reason="Wait for renewal evidence.",
                risk="both",edge="Lower switching costs",counter="Renewal orders fell.",
                trigger="Check reported retention.",exit="Retention below the threshold.",
                due="2027-03-01",revision="First valuation",currency="USD",as_of="2026-12-26",
                low=75,high=85,stress_low=60,confidence="Medium",expectations="Steady demand",
                stress="Lower renewal volume",comparison="Historical margins",wait="Missed upside",
                change_reason="",checks=dict(ev.STOCK_CHECKS),
                methods=[dict(label="Earnings",value=75,calculation="5 × 15"),
                         dict(label="Cash flow",value=85,calculation="5 × 17")],
                sources=["https://www.sec.gov/Archives/one","https://www.sec.gov/Archives/two"])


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
        gap=dict(doc,valuationGaps={"RBRK":"closing_price"})
        self.assertEqual(gap,ev.replay(*ev.freeze(gap)))
        for bad in [{"SAIL":"financials"},{"RBRK":"Skip"},{"RBRK":"personal note"}]:
            with self.assertRaises(ValueError):ev.freeze(dict(doc,valuationGaps=bad))
        rated=dict(doc,stockCalls={"RBRK":stock_call("RBRK")})
        with self.assertRaises(ValueError):ev.freeze(dict(rated,valuationGaps=gap["valuationGaps"]))
        self.assertEqual(rated,ev.replay(*ev.freeze(rated)))
        with self.assertRaises(ValueError):
            ev.freeze(dict(doc,stockCalls={"SAIL":stock_call("SAIL")}))
        self.assertFalse(doc["runs"])
        self.assertIsNone(ev.completed_run(doc))
        with patch.object(scout.p.monitor,"collect",side_effect=generation_sources):
            current=scout.p.collect_generation(doc,ev.when(stamp)+timedelta(hours=1))
        self.assertEqual(set(current["baselines"]),{"RBRK"})
        self.assertEqual(set(ev.plan(current,doc)["candidates"]),{"RBRK"})
        self.check_incremental_carry(rated)
        for edit in (dict(screened=list(seed["universe"])),dict(pending=["RBRK"]),
                     dict(receipt=dict(receipt,verify=2)),dict(verified=2),
                     dict(records=doc["reviewLoop"]["records"]*2),
                     dict(materials=dict(docs,checks={"RBRK":"rejected"}))):
            with self.assertRaises(ValueError):
                ev.replay(*ev.freeze(dict(doc,reviewLoop=dict(doc["reviewLoop"],**edit))))
        with self.assertRaises(ValueError):
            ev.issuer_release(doc,stamp,[note],docs,receipt)

    def check_incremental_carry(self, origin):
        from copy import deepcopy
        prior = origin
        for i in (1,2):
            with patch.object(scout.p.monitor,"collect",side_effect=generation_sources):
                current=scout.p.collect_generation(prior,ev.when(origin["asOf"])+timedelta(hours=i))
            self.assertEqual(ev.plan(current,prior,changes_only=True)["candidates"],{})
            retrieval=dict(version=1,rows={t:dict(asOf=current["asOf"],files=[],withheld=0)
                                           for t in ev.roster(current)})
            child=ev.incremental(current,prior,retrieval)
            self.assertEqual(ev.replay(*ev.freeze(child)),child)
            self.assertEqual(ev.research_basis(child),origin)
            self.assertEqual(child["stockCalls"],origin["stockCalls"])
            self.assertIsNone(ev.completed_run(child))
            self.assertEqual(child["runs"],[])
            scan=child["reviewLoop"]["scan"]
            self.assertEqual(scan["version"],2)
            self.assertEqual(set(child["universe"]),set(origin["reviewLoop"]["screened"]))
            self.assertEqual(set(child["retrieval"]["rows"]),{"RBRK"})
            self.assertEqual(set(child["indexScan"]),{"mode","filingStatus","filingDates","rows"})
            self.assertEqual([r["tickers"] for r in child["indexScan"]["rows"]],[["RBRK"]])
            self.assertFalse(scan["new"] or scan["pending"] or any(scan["receipt"].values()))
            for mutate in (lambda d:d["stockCalls"]["RBRK"].update(rating="Skip"),
                           lambda d:d["indexScan"]["rows"][0].update(cik=1),
                           lambda d:d["reviewLoop"]["scan"].update(version=1),
                           lambda d:d["universe"].update(OTHER=origin["universe"]["RBRK"]),
                           lambda d:d["reviewLoop"]["scan"].update(parent="b"*24),
                           lambda d:d["reviewLoop"]["scan"].update(previous=d["asOf"]),
                           lambda d:d["reviewLoop"]["scan"].update(missing=["RBRK"]),
                           lambda d:d["reviewLoop"]["scan"]["receipt"].update(analyst=1),
                           lambda d:d["reviewLoop"]["scan"].update(pending=["UNKNOWN"]),
                           lambda d:d["reviewLoop"]["scan"].update(new=["a"*24]),
                           lambda d:d["reviewLoop"]["scan"].update(extra="detail"),
                           lambda d:d["reviewLoop"]["records"][0].update(prediction="A different view."),
                           lambda d:d["reviewLoop"]["materials"]["checks"].update(RBRK="missing")):
                bad=deepcopy(child)
                mutate(bad)
                with self.assertRaises(ValueError):
                    ev.require_parent(bad,prior)
                    ev.replay(*ev.freeze(bad))
            prior=child

    def test_same_url_edited_headline_is_an_update(self):
        event=dict(id="a"*24, title="Old", firstSeen="2026-12-26T10:00:00Z",tickers=["RBRK"])
        parent=dict(events=[event])
        self.assertEqual(ev.changed_reports(dict(events=[dict(event,firstSeen="later")]),parent),[])
        self.assertEqual(ev.changed_reports(dict(events=[dict(event,title="Changed")]),parent),[event["id"]])

    def operating_case(self):
        stamp = self.log["reviewed"]
        row = dict(ticker="INTU", action=ev.CASE_REVIEW, judgment="Context", confidence="Low",
                   event="2026-12-23", publication="2026-12-24", due="2027-01-31", reports=[],
                   sources=["https://www.sec.gov/Archives/one", "https://www.sec.gov/Archives/two"],
                   finding="A customer reported an update.", effect="No change to the original case.",
                   counter="The change may reverse.", prediction="Retention should be stable.",
                   next="Check the following quarter.")
        note = ev.record(self.doc, row, stamp)
        log = dict(self.log, records=[note], verified=1,
                   receipt=dict(self.log["receipt"], verify=self.log["receipt"]["verify"] + 1))
        doc = dict(self.doc, reviewLoop=log)
        doc["runs"] = ev.completed_history(doc, {})
        return doc, row, note

    def financial_case(self):
        doc=dict(self.operating_case()[0],stockCalls={"INTU":stock_call("INTU")})
        cik=doc["notebook"]["INTU"]["cik"]
        quarter=dict(amount="120",unit="USD",start="2026-08-01",end="2026-10-31",filed="2026-11-21",
                     accession=f"{cik:010d}-26-000002",form="10-Q",components=[],
                     concept="us-gaap:Revenue excluding assessed tax")
        annual=dict(quarter,amount="400",start="2025-08-01",end="2026-07-31",filed="2026-08-31",
                    accession=f"{cik:010d}-26-000001",form="10-K")
        def part(x,op="add",**fields):
            return dict({k:v for k,v in x.items() if k!="components"},operation=op,**fields)
        prior=part(quarter,"subtract",amount="100",start="2025-08-01",end="2025-10-31")
        trailing=dict(quarter,amount="420",start="2025-11-01",components=[part(annual),part(quarter),prior])
        debt=dict(quarter,amount="50",start="",concept="derived:debt")
        debt["components"]=[part(debt,amount="15",concept="us-gaap:LongTermDebtCurrent"),
                            part(debt,amount="35",concept="us-gaap:LongTermDebtNoncurrent")]
        group=lambda metric,x:dict(period=x["end"],metrics={metric:x})
        fields=dict(cik=cik,currency="USD",cutoff="2026-12-24",annual=group("revenue",annual),
                    quarter=group("revenue",quarter),ttm=group("revenue",trailing),balance=group("long_term_debt",debt))
        return doc,{"INTU":fields}

    def test_optional_display_data_preserves_research_digest_and_replay(self):
        doc,metrics=self.financial_case()
        frozen,events,log=ev.freeze(doc)
        coverage=dict(asOf="2026-12-27T23:53:53Z",house=29,senate=15)
        for fields in ({},dict(financialMetrics=metrics),dict(disclosureCoverage=coverage),
                       dict(financialMetrics=metrics,disclosureCoverage=coverage)):
            snap=dict(frozen,**fields)
            original=deepcopy(snap)
            replay=ev.replay(snap,events,log)
            self.assertEqual(doc,replay)
            self.assertEqual(ev.digest(replay),frozen["result"])
            self.assertEqual(original,snap)
        ev.validate_financial_metrics(doc,{})
        gap=deepcopy(metrics)
        gap["INTU"]["balance"]["metrics"].clear()
        ev.validate_financial_metrics(doc,gap)
        for bad in (None,[],{},dict(coverage,house=True),dict(coverage,senate=-1),dict(coverage,house=10001),
                    dict(coverage,asOf="2026-1-01T20:00:00Z"),dict(coverage,asOf="9999-12-31T12:00:00Z"),
                    dict(coverage,draft="note")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                ev.replay(dict(frozen,disclosureCoverage=bad),events,log)
        with self.assertRaises(ValueError):
            ev.replay(dict(frozen,financialMetrics=None),events,log)
        with self.assertRaises(ValueError):
            ev.replay(dict(frozen,financialMetrics=metrics,result="0"*24),events,log)

    def test_issuer_studies_use_the_same_release_checks_without_changing_the_scan(self):
        doc,metrics=self.financial_case()
        frozen,events,log=ev.freeze(doc)
        cik=metrics["INTU"]["cik"]
        def source(n,issued,period):
            return dict(date=issued,period=period,status="cited",locator="Financial statements",
                        url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{cik:010d}26{n:06d}/report.htm")
        refs=dict(annual=source(1,"2026-08-31","2026-07-31"),
                  quarter_previous=source(3,"2026-08-30","2026-07-31"),
                  quarter_latest=source(2,"2026-11-21","2026-10-31"))
        studies=dict(resetAt=doc["resetAt"],asOf="2026-12-27",layers=[{} for _ in range(5)],
                     profiles={"INTU":dict(ticker="INTU",stage="reviewed",documents=refs,cik=cik)},
                     stockCalls={"INTU":dict(stock_call("INTU"),as_of="2026-12-27")},financialMetrics=metrics)
        def pin(row):
            return patch.object(ev,"STUDY_DIGEST",int.from_bytes(hashlib.sha256(ev.encode(row)).digest(), "big"))
        snap=dict(frozen,issuerStudies=studies)
        with pin(studies):
            self.assertEqual(ev.replay(snap,events,log),doc)
            self.assertEqual(scout.p.public_panels(doc,snap),{"issuerStudies":studies})
            with patch.object(scout,"read",return_value=snap):
                self.assertEqual(scout.carry_panels(doc),{"issuerStudies":studies})
                self.assertEqual(scout.carry_panels(dict(doc,resetAt="2026-12-28T00:00:00Z")),{})
            edited=deepcopy(studies)
            edited["stockCalls"]["INTU"]["rating"]="Buy"
            with self.assertRaises(ValueError):
                scout.p.public_panels(doc,{"issuerStudies":edited})
        # Even a new digest cannot bypass independent case, statement or date checks.
        for path,value in [
                (("resetAt",),"2026-12-25T00:00:00Z"),(("asOf",),"9999-01-01"),
                (("profiles","INTU","stage"),"pending"),(("financialMetrics",),{}),
                (("financialMetrics","INTU","cik"),123), (("stockCalls","INTU","as_of"),"2026-12-26"),
                (("stockCalls","INTU","checks","verified"),False), (("stockCalls","INTU","low"),1),
                (("profiles","INTU","documents","annual","url"),"https://www.sec.gov/Archives/other"),
                (("profiles","INTU","documents","quarter_previous"),None),
                (("financialMetrics","INTU","ttm","metrics","revenue","amount"),"500")]:
            bad=deepcopy(studies)
            row=bad
            for key in path[:-1]:
                row=row[key]
            row[path[-1]]=value
            with self.subTest(path=path),pin(bad),self.assertRaises(ValueError):
                scout.p.public_panels(doc,{"issuerStudies":bad})

    def test_only_matching_public_metrics_pass(self):
        doc,metrics=self.financial_case()
        row=metrics["INTU"]
        annual=row["annual"]["metrics"]["revenue"]
        quarter=row["quarter"]["metrics"]["revenue"]
        trailing=row["ttm"]["metrics"]["revenue"]
        debt=row["balance"]["metrics"]["long_term_debt"]
        for source,edits in ((row,dict(gap="reason",cik=1,currency="EUR",cutoff="2026-12-26")),
                             (row["annual"],dict(period="2026-07-32",note="draft")),
                             (row["quarter"]["metrics"],dict(rating=quarter)),
                             (annual,dict(form="10-Q",unit="shares",amount="wrong",start="2026-03-15")),
                             (quarter,dict(source="report.txt",amount=True,unit="USD/shares",
                                           accession="0000000123-26-000002",filed="2026-12-25",
                                           concept="us-gaap:Unlisted",components={})),
                             (trailing,dict(amount="419",start="2025-11-03",components=[])),
                             (trailing["components"][1],dict(concept="us-gaap:Revenues",amount="121",extra=1)),
                             (trailing["components"][2],dict(operation="add",end="2025-10-29",components=[])),
                             (debt,dict(amount="51",components=[])),
                             (debt["components"][0],dict(operation="subtract",concept="us-gaap:LongTermDebtNoncurrent"))):
            for key,value in edits.items():
                with self.subTest(key=key,value=value),patch.dict(source,{key:value}),self.assertRaises(ValueError):
                    ev.validate_financial_metrics(doc,metrics)
        for change in (dict(stockCalls={}),dict(stockCalls={"INTU":dict(stock_call("INTU"),currency="CAD")}),
                       dict(reviewLoop=dict(doc["reviewLoop"],screened=[])),dict(notebook={"INTU":{"cik":1}})):
            with self.assertRaises(ValueError):ev.validate_financial_metrics(dict(doc,**change),metrics)

    def test_only_a_new_verified_review_becomes_a_baseline(self):
        stamp = self.log["reviewed"]
        doc, row, note = self.operating_case()
        with self.assertRaises(ValueError):
            ev.record(self.doc, dict(row, action="Monitor", judgment="Supports"), stamp)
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

    def test_stock_calls_only_in_frozen_snapshot(self):
        doc=self.operating_case()[0]
        before=ev.freeze(doc)
        self.assertNotIn("stockCalls",before[0])
        call=stock_call("INTU")
        rated=dict(doc,stockCalls={"INTU":call})
        frozen=ev.freeze(rated)
        self.assertEqual(before[1:],frozen[1:])
        self.assertEqual(frozen[0]["stockCalls"],rated["stockCalls"])
        self.assertEqual(ev.replay(*frozen),rated)
        self.assertEqual(ev.next_baselines(doc),ev.next_baselines(rated))
        self.assertEqual(ev.history(rated,"INTU"),ev.history(doc,"INTU"))
        self.assertEqual(ev.freeze(doc),before)
        with self.assertRaises(ValueError):
            ev.freeze(dict(self.doc,stockCalls=rated["stockCalls"]))
        methods=call["methods"]
        edits=[dict(ticker="RBRK"),dict(rating="Pass"),dict(risk="unknown"),dict(confidence="Certain"),
               dict(currency="EUR"),dict(as_of="2026-12-25"),dict(as_of="9999-01-01"),
               dict(due=call["as_of"]),dict(reason=" "),dict(checks=dict(call["checks"],release=1)),
               dict(checks=dict(call["checks"],recognition="recognized")),dict(checks=dict(call["checks"],verified=False)),
               dict(low=55),dict(high=99),dict(stress_low=90),dict(stress_low=False),
               dict(methods=methods[:1]),dict(methods=[dict(methods[0],reverse="Hidden"),methods[1]]),
               dict(sources=call["sources"][:1]),dict(sources=call["sources"][:1]*2),
               dict(sources=[call["sources"][0],"https://example.org/blocked"])]
        edits.extend({key:1} for key in ("close","close_date","upside_pct","cash","reverse","notes"))
        for edit in edits:
            with self.subTest(edit=edit):
                bad=dict(doc,stockCalls={"INTU":dict(call,**edit)})
                with self.assertRaises(ValueError):
                    ev.freeze(bad)
                with self.assertRaises(ValueError):
                    ev.validate(bad)
                with self.assertRaises(ValueError):
                    ev.replay(dict(frozen[0],stockCalls=bad["stockCalls"],result=ev.digest(bad)),*frozen[1:])

    def test_daily_finish_carries_prior_call_through_a_gap(self):
        prior=dict(self.operating_case()[0],stockCalls={"INTU":stock_call("INTU")})
        now=ev.when(prior["asOf"])+timedelta(hours=1)
        with patch.object(scout.p.monitor,"collect",side_effect=generation_sources):
            d=scout.p.collect_generation(prior,now)
        self.assertNotIn("stockCalls",d)
        with self.assertRaises(ValueError):
            scout.p.validate(dict(d,stockCalls=prior["stockCalls"]),now)
        plan=ev.plan(d,prior)
        plan["candidates"]["INTU"]={}
        plan["closes"]=dict(requested=[],rows={})
        names=sorted(plan["versions"])
        materials=self.log["materials"]
        rows={t:{k:v for k,v in roles.items() if k!="reconcile" or t in plan["candidates"]}
              for t,roles in materials["rows"].items()}
        materials=dict(materials,rows=rows,checks=dict(materials["checks"],INTU="missing"))
        retrieval=dict(version=1,rows={t:dict(asOf=d["asOf"],files=[],withheld=0) for t in names})
        result=dict(screened=names,gaps=["INTU"],unchanged=[],assessments=[],
                    receipt=dict(self.log["receipt"],reconcile=len(plan["candidates"])))
        with tempfile.TemporaryDirectory() as tmp,patch.object(scout,"ROOT",Path(tmp)/"source"), \
                patch.object(scout,"read_materials",return_value={}), \
                patch.object(scout,"review_materials",return_value=materials), \
                patch.object(scout,"finish_closes"),patch.object(scout.documents,"public_retrieval",return_value=retrieval):
            scout.ROOT.mkdir()
            work=Path(tmp)/"work"
            work.mkdir()
            scout.write(scout.ROOT/"snapshot.json",ev.freeze(prior)[0])
            scout.write(work/"plan.json",plan)
            scout.write(work/"marks.json",ev.empty_log()["marks"])
            with self.assertRaises(ValueError):
                scout.finish(work,d,prior,dict(result,stockCalls={}))
            with self.assertRaises(ValueError):
                scout.finish(work,dict(d,stockCalls={}),prior,result)
            scout.finish(work,d,prior,result)
            verified=scout.read(work/"verified"/"data.json")
        self.assertNotIn("stockCalls",d)
        self.assertEqual(ev.encode(verified["stockCalls"]),ev.encode(prior["stockCalls"]))
        self.assertIn("INTU",verified["reviewLoop"]["gaps"])
        with self.assertRaises(ValueError):
            ev.require_parent(dict(verified,stockCalls={"INTU":dict(stock_call("INTU"),rating="Buy")}),prior)

    def test_retention_keeps_dated_basis_and_newer_operating_evidence(self):
        basis=self.operating_case()[2]
        later=dict(basis,key="later",action="Monitor",reviewed="2026-12-27T15:00:00Z")
        other=[dict(later,key=str(i),ticker="OTHER") for i in range(400)]
        kept=scout.retain([],other+[later,basis],{},{"INTU":stock_call("INTU")})
        self.assertEqual(len(kept),400)
        self.assertIn(basis,kept)
        self.assertIn(later,kept)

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
