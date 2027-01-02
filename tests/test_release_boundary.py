"""Offline checks for public review receipts and private planning inputs."""
from copy import deepcopy
from datetime import timedelta
from urllib.parse import urlsplit
import hashlib
import json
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


class EventAssessments(unittest.TestCase):
    def setUp(self):
        self.story=dict(id="a"*24,source="news",title="Earlier transaction",published="2026-12-18T14:00:00Z",
                        tickers=["ABC","XYZ"],url="https://example.org/report")
        self.prior=dict(asOf="2026-12-20T10:00:00Z",reviewLoop=dict(scan=dict(version=3,checks=[])),
                        events=[],retrieval=dict(rows={"ABC":dict(files=[])}))
        self.d=dict(asOf="2026-12-21T10:00:00Z",resetAt="2026-12-15T00:00:00Z",universe={"ABC":{},"XYZ":{}},
                    events=[self.story])
        mocked=patch.object(scout.p,"display_index",return_value=dict(labels={self.story["id"]:["business","Publisher"]}))
        mocked.start()
        self.addCleanup(mocked.stop)

    def results(self,abc="context",xyz="monitor"):
        reasons=dict(context="historical",monitor="terms",research="forecast",gap="source")
        answers={}
        for row in ev.source_work(self.d,self.prior):
            state=abc if row["ticker"]=="ABC" else xyz
            answers[ev.source_key(row)]=dict(state=state,reason=reasons[state],
                                            next=None if state=="context" else "2026-12-22")
        return ev.reconcile_sources(self.d,self.prior,answers)

    def advance(self,rows,**kwargs):
        self.prior=dict(self.d,reviewLoop=dict(scan=dict(version=3,checks=rows)))
        self.d=dict(self.d,**dict({"asOf":"2026-12-21T23:00:00Z"},**kwargs))

    def test_backfilled_report_is_assessed_once_and_dated_in_toronto(self):
        rows=self.results()
        self.assertEqual({r["ticker"]:r["state"] for r in rows},{"ABC":"context","XYZ":"monitor"})
        self.advance(rows)
        self.assertEqual(ev.reconcile_sources(self.d,self.prior,None),rows)
        self.assertFalse(any(ev.source_due(r,"2026-12-22T04:59:59Z") for r in rows))
        self.assertEqual([r["ticker"] for r in rows if ev.source_due(r,"2026-12-22T05:00:00Z")],["XYZ"])
        self.d.update(asOf="2027-02-01T13:00:00Z",events=[])
        self.assertEqual([r["ticker"] for r in ev.source_work(self.d,self.prior)],["XYZ"])

    def test_source_changes_reopen_only_the_affected_version(self):
        rows=self.results()
        prior_answer=ev.source_updates(dict(checks=rows),self.d["asOf"])
        self.advance(rows,events=[dict(self.story,title="Correction",tickers=["ABC"])])
        reopened=ev.source_work(self.d,self.prior)
        self.assertEqual({(r["ticker"],r["kind"],r["state"]) for r in reopened},
                         {("ABC","news","open"),("XYZ","correction","open")})
        with self.assertRaises(ValueError):
            ev.reconcile_sources(self.d,self.prior,prior_answer)
        with self.assertRaises(ValueError):
            ev.validate_sources(self.d,rows)
        self.advance(reopened,asOf="2026-12-22T14:00:00Z",events=[self.story])
        self.assertEqual([r["kind"] for r in ev.source_work(self.d,self.prior)],["news","news"])

    def test_material_referral_survives_correction_or_ordinary_triage(self):
        rows=self.results("research","gap")
        self.advance(rows,asOf="2026-12-22T14:00:00Z")
        keys={r["ticker"]:ev.source_key(r) for r in rows}
        close=dict(state="context",reason="unchanged",next=None)
        with self.assertRaises(ValueError):
            ev.reconcile_sources(self.d,self.prior,{keys["ABC"]:close})
        self.assertEqual({r["state"] for r in ev.reconcile_sources(self.d,self.prior,{keys["XYZ"]:close})},
                         {"research","context"})
        self.d.update(events=[dict(self.story,title="Revised terms")])
        work=ev.source_work(self.d,self.prior)
        self.assertEqual(sorted(r["state"] for r in work),["open","open","research"])
        self.assertEqual(next(r["event"] for r in work if r["state"]=="research"),keys["ABC"])

    def test_changed_filings_documents_and_withdrawals_cannot_use_the_article_verdict(self):
        files=dict(kind="quarterly",url="https://example.org/accounts",fingerprint="b"*64)
        self.d.update(indexScan=dict(rows=[dict(tickers=["ABC"],filings=[dict(url=files["url"],form="10-Q")])]),
                      retrieval=dict(rows={"ABC":dict(files=[files])}))
        rows=ev.source_work(self.d,self.prior)
        self.assertCountEqual([r["kind"] for r in rows],["news","news","filing","document"])
        self.advance(rows,retrieval=dict(rows={"ABC":dict(files=[])}))
        revised=ev.source_work(self.d,self.prior)
        self.assertCountEqual([r["kind"] for r in revised],["news","news","filing","withdrawal"])

    def test_private_prose_impossible_calendar_and_ambiguous_result_are_rejected(self):
        rows=self.results()
        row=next(r for r in rows if r["ticker"]=="XYZ")
        for overrides in (dict(notes="draft"),dict(reason="unsupported"),dict(next="2026-12-21"),
                          dict(state="open"),dict(next="2026-12-29"),dict(through="2026-12-22T13:00:00Z")):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                ev.validate_sources(self.d,[dict(row,**overrides)])
        with self.assertRaises(ValueError):
            ev.validate_sources(self.d,[row,row])
        self.prior["reviewLoop"]["scan"]=dict(version=2,basis="previous",pending=["ABC"])
        self.assertEqual([r["state"] for r in ev.source_work(self.d,self.prior) if r["kind"]=="prior"],["open"])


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

    def test_content_scan_reuses_only_successful_identical_snapshot_bytes(self):
        block = {"notes": ["evidence " * 4000]}
        ev._checked_block.cache_clear()
        self.addCleanup(ev._checked_block.cache_clear)
        with patch.object(guard, "inspect", wraps=guard.inspect) as scan:
            ev._inspect_snapshot(block)
            ev._inspect_snapshot(deepcopy(block))
            self.assertEqual(scan.call_count, 1)
            block["notes"].append("changed")
            ev._inspect_snapshot(block)
            self.assertEqual(scan.call_count, 2)
            block["notes"].append({"internal_passage": "sensitive"})
            for _ in range(2):
                with self.assertRaises(guard.Blocked):
                    ev._inspect_snapshot(block)
            self.assertEqual(scan.call_count, 4)
        block["notes"].pop()
        with patch.object(guard, "inspect", wraps=guard.inspect) as other:
            ev._inspect_snapshot(block)
            self.assertEqual(other.call_count, 1)
            self.assertEqual(ev._checked_block.cache_info().currsize, 3)

    def test_content_scan_bounds_retained_bytes_and_evicts_old_entries(self):
        ev._checked_block.cache_clear()
        self.addCleanup(ev._checked_block.cache_clear)
        # No need to inspect generated text here. Check dispatch and retention.
        with patch.object(guard,"inspect") as scan:
            for value in ("short", "x" * (2 * 1024 * 1024)):
                ev._inspect_snapshot(value)
                ev._inspect_snapshot(value)
            self.assertEqual(scan.call_count,4)
            self.assertEqual(ev._checked_block.cache_info().currsize,0)
            for i in range(7):
                ev._inspect_snapshot({"id":i,"body":"x"*32768})
            self.assertEqual(ev._checked_block.cache_info().currsize,6)
            ev._inspect_snapshot({"body":"x"*32768,"id":6})
            self.assertEqual(scan.call_count,11)
            ev._inspect_snapshot({"body":"x"*32768,"id":0})
            self.assertEqual(scan.call_count,12)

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

    def issuer_study(self):
        doc,metrics=self.financial_case()
        cik=metrics["INTU"]["cik"]
        def source(n,issued,period):
            return dict(date=issued,period=period,status="cited",locator="Financial statements",
                        url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{cik:010d}26{n:06d}/report.htm")
        refs=dict(annual=source(1,"2026-08-31","2026-07-31"),
                  quarter_previous=source(3,"2026-08-30","2026-07-31"),
                  quarter_latest=source(2,"2026-11-21","2026-10-31"))
        call=dict(stock_call("INTU"),as_of="2026-12-27",
                  sources=[refs[k]["url"] for k in ("annual","quarter_latest")])
        return doc,dict(resetAt=doc["resetAt"],asOf="2026-12-27",layers=[{} for _ in range(5)],
                        profiles={"INTU":dict(ticker="INTU",venue="NASDAQ",symbol="INTU",stage="reviewed",documents=refs,cik=cik)},
                        stockCalls={"INTU":call},financialMetrics=metrics)

    def pin_study(self,row):
        return patch.object(ev,"STUDY_DIGEST",int.from_bytes(hashlib.sha256(ev.encode(row)).digest(), "big"))

    def conditional_study(self):
        doc,studies=self.issuer_study()
        row=dict(rating="Watch",basis="Conservative",asOf=studies["asOf"],priceDate="2026-12-24",
                 assumption="Hold renewal rates steady.",reason="Replacement sales only cover lost customers.",
                 trigger="Recheck when renewals rise by two points.",independent=True)
        profile=dict(ticker="ABC",venue="NYSE",symbol="ABC",stage="pending",documents={},asOf=studies["asOf"],
                     readingVerified=True,conditionalRating=row)
        studies["profiles"]["ABC"]=profile
        return doc,studies,profile,row

    def forecast(self):
        # Unrounded base values are 10.005 and 8.004. Their 60/40 blend is 9.2046.
        return dict(currency="USD",weight=60,target=9.20,low=8,high=10.01,bear=1.01,
                    first=dict(label="Operating earnings",driver=10.005,multiple=2,claims=0,shares=2),
                    second=dict(label="Net assets",driver=-1,multiple=1,claims=-17.008,shares=2),
                    stress=dict(label="Operating earnings",driver=1.005,multiple=4,claims=0,shares=4),
                    blend="Renewal demand gives earnings more weight than the asset sale.",
                    downside="A severe contraction forces the company to issue more shares.")

    def test_cash_and_stock_label_requires_a_released_scenario_model(self):
        doc,studies,p,c=self.conditional_study()
        p["targetBasis"]="cash_and_stock"
        with self.pin_study(studies),self.assertRaises(ValueError):
            ev.validate_issuer_studies(doc,studies)
        c.update(valuation=self.forecast(),basis="Most likely")
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        for invalid in ("",True,"deal","USD","cash_and_stock "):
            p["targetBasis"]=invalid
            with self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        del p["targetBasis"]
        studies["profiles"]["INTU"]["targetBasis"]="cash_and_stock"
        with self.pin_study(studies),self.assertRaises(ValueError):
            ev.validate_issuer_studies(doc,studies)

    def test_forecast_replay_keeps_pending_status_exclusion_and_reference(self):
        doc,studies,profile,row=self.conditional_study()
        profile.update(reviewPath="identified_excluded",
                       priceReference=dict(referenceDate="2026-12-23",latestSession="2026-12-24"))
        row.update(valuation=self.forecast(),basis="Most likely",priceDate="2026-12-23",due="2027-03-21")
        frozen,events,log=ev.freeze(doc)
        before=deepcopy(studies)
        with self.pin_study(studies):
            snap=dict(frozen,issuerStudies=studies)
            self.assertEqual(ev.replay(snap,events,log),doc)
            self.assertEqual(scout.p.public_panels(doc,snap)["issuerStudies"],before)
        self.assertEqual(studies,before)
        self.assertNotIn("ABC",studies["stockCalls"])
        for edit in (dict(independent=False),dict(basis="Conservative"),dict(priceDate="2026-12-24"),
                     dict(due=row["asOf"]),dict(due="2027-02-30"),dict(due="2026-11-12"),
                     dict(valuation=None),dict(valuation=dict(row["valuation"],target=9.21)),
                     dict(valuation=dict(row["valuation"],quote=1))):
            with self.subTest(edit=edit),patch.dict(row,edit),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        with patch.dict(profile,stage="reviewed"),self.pin_study(studies),self.assertRaises(ValueError):
            ev.validate_issuer_studies(doc,studies)

    def test_blend_uses_unrounded_bases_and_rounds_half_up(self):
        model=self.forecast()
        for weight,target in ((50,9.00),(60,9.20),(90,9.80)):
            ev._conditional_valuation("ABC",dict(model,weight=weight,target=target))
        # Rounding each base before blending would incorrectly give 9.21.
        for edit in (dict(target=9.21),dict(target=9.2046),dict(low=8.004),dict(high=10),
                     dict(bear=1),dict(weight=49),dict(weight=91),dict(weight=60.0),dict(weight=True)):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                ev._conditional_valuation("ABC",dict(model,**edit))
        # A tie at 10.005 rounds up even when the second method is higher.
        first=dict(model["first"],driver=10)
        second=dict(model["second"],driver=20.02,claims=0)
        ev._conditional_valuation("ABC",dict(model,first=first,second=second,low=10,weight=50,target=10.01))
        # Dividing by three gives two repeating fractions. Their equal blend is exactly 0.005.
        first.update(driver=0.005,multiple=1,shares=3)
        second.update(driver=0.025,shares=3)
        ev._conditional_valuation("ABC",dict(model,first=first,second=second,weight=50,low=0,high=0.01,
                                             target=0.01,stress=dict(model["stress"],driver=0),bear=0))

    def test_stress_cannot_change_the_target_or_define_the_base_range(self):
        model=self.forecast()
        for claims,bear in ((0,1.01),(2,0.51),(5,0)):
            revised=dict(model,stress=dict(model["stress"],claims=claims),bear=bear)
            ev._conditional_valuation("ABC",revised)
            with self.assertRaises(ValueError):
                ev._conditional_valuation("ABC",dict(revised,low=bear))
            with self.assertRaises(ValueError):
                ev._conditional_valuation("ABC",dict(revised,target=8.75))
        # The downside may be above the lower base method if still below the target.
        ev._conditional_valuation("ABC",dict(model,stress=dict(model["stress"],driver=8.01),bear=8.01))
        for driver,bear in ((9.20,9.20),(9.199,9.20),(10,10)):
            with self.subTest(bear=bear),self.assertRaises(ValueError):
                ev._conditional_valuation("ABC",dict(model,stress=dict(model["stress"],driver=driver),bear=bear))
        # Claims exceed the second base method's driver. Floor it before blending.
        zero=dict(model,second=dict(model["second"],claims=0),low=0,target=6)
        ev._conditional_valuation("ABC",zero)
        with self.assertRaises(ValueError):
            ev._conditional_valuation("ABC",dict(zero,first=dict(model["first"],driver=0),
                                       stress=dict(model["stress"],driver=0),target=0,high=0,bear=0))

    def test_forecast_uses_exact_fields_finite_amounts_and_matching_base_shares(self):
        model=self.forecast()
        for key in model:
            with self.subTest(missing=key),self.assertRaises(ValueError):
                ev._conditional_valuation("ABC",{k:v for k,v in model.items() if k!=key})
        for role in ("first","second","stress"):
            method=model[role]
            edits=[dict(shares=0),dict(shares=-1),dict(multiple=0),dict(multiple=-1),
                   dict(driver=-2,multiple=1.01),dict(private=1),dict(label="X"),dict(label="X"*91)]
            edits.extend({key:value} for key in ("driver","claims","multiple","shares")
                         for value in ("1",None,True,float("inf"),float("nan")))
            for edit in edits:
                with self.subTest(role=role,edit=edit),patch.dict(method,edit),self.assertRaises(ValueError):
                    ev._conditional_valuation("ABC",model)
        for key in ("target","low","high","bear"):
            for value in (str(model[key]),float("-inf"),float("nan"),True):
                with self.subTest(key=key,value=value),patch.dict(model,{key:value}),self.assertRaises(ValueError):
                    ev._conditional_valuation("ABC",model)
        # An offsetting change to the claims keeps the numerical value unchanged.
        for edit in (dict(shares=1,claims=-9.004),dict(label=" OPERATING   Earnings ")):
            with patch.dict(model["second"],edit),self.assertRaises(ValueError):
                ev._conditional_valuation("ABC",model)

    def test_forecast_currency_matches_listing(self):
        model=self.forecast()
        for ticker,unit in (("ABC","USD"),("ABC.TO","CAD"),("ABC.V","CAD"),("1234.TW","TWD"),("1234.TWO","TWD")):
            ev._conditional_valuation(ticker,dict(model,currency=unit))
            for other in {"USD","CAD","TWD","EUR"}-{unit}:
                with self.subTest(ticker=ticker,other=other),self.assertRaises(ValueError):
                    ev._conditional_valuation(ticker,dict(model,currency=other))

    def test_forecast_copy_excludes_market_sources_returns_and_private_reviews(self):
        _,_,profile,row=self.conditional_study()
        model=self.forecast()
        row.update(valuation=model,basis="Most likely")
        day=ev._statement_day(row["asOf"])
        fields=[(row,k) for k in ("assumption","reason","trigger")]
        fields.extend((model,k) for k in ("blend","downside"))
        fields.extend((model[k],"label") for k in ("first","second","stress"))
        for obj,key in fields:
            for text in ("Read https://www.sec.gov/Archives/one","The last close was $100.",
                         "The private reference was USD 45 per share.","Stock Analysis history",
                         "ChartExchange source","Implied return of 8%","Potential 5% upside",
                         "Shares trade at US$100.","The last trade was about 75.","Google Finance quotes",
                         "The implied gain is 5%.","worker_receipt_id","blind_estimate",
                         "The label\tcontains a tab.",
                         "The excluded estimate was higher.","Worker receipt is available.",
                         "DATED VERIFIED ABC","<b>unsafe formatting</b>"):
                with self.subTest(field=key,text=text),patch.dict(obj,{key:text}),self.assertRaises(ValueError):
                    ev._conditional_rating("ABC",profile,day)
        for key in ("blend","downside"):
            for text in (None,[],False,"  too short  ","Test. "*91+"End.."):
                with self.subTest(key=key,text=text),patch.dict(model,{key:text}),self.assertRaises(ValueError):
                    ev._conditional_rating("ABC",profile,day)

    def test_conditional_rating_is_a_separate_pending_study(self):
        doc,studies,profile,row=self.conditional_study()
        frozen,events,log=ev.freeze(doc)
        calls=deepcopy(studies["stockCalls"])
        for rating in ("Buy","Watch","Skip"):
            for basis in ("Conservative","Most likely"):
                with patch.dict(row,rating=rating,basis=basis),self.pin_study(studies):
                    ev.validate_issuer_studies(doc,studies)
        with self.pin_study(studies):
            snap=dict(frozen,issuerStudies=studies)
            self.assertEqual(ev.replay(snap,events,log),doc)
            self.assertEqual(scout.p.public_panels(doc,snap),{"issuerStudies":studies})
            with self.assertRaises(ValueError):
                ev.validate_issuer_studies(dict(doc,stockCalls={"ABC":stock_call("ABC")}),studies)
        self.assertEqual(studies["stockCalls"],calls)
        self.assertEqual(profile["stage"],"pending")
        with patch.dict(studies["stockCalls"],ABC=stock_call("ABC")),self.pin_study(studies),self.assertRaises(ValueError):
            ev.validate_issuer_studies(doc,studies)

    def test_conditional_rating_requires_exact_fields_and_approvals(self):
        doc,studies,profile,row=self.conditional_study()
        for key in row:
            reduced={k:v for k,v in row.items() if k!=key}
            with self.subTest(missing=key),patch.dict(profile,conditionalRating=reduced),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        for changes in (dict(stage="reviewed"),dict(stage="candidate"),dict(readingVerified=False),
                        dict(readingVerified=1),dict(conditionalRating=None),dict(conditionalRating=[])):
            with self.subTest(change=changes),patch.dict(profile,changes),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        for key in ("asOf","readingVerified"):
            with patch.dict(profile):
                del profile[key]
                with self.pin_study(studies),self.assertRaises(ValueError):
                    ev.validate_issuer_studies(doc,studies)
        for changes in (dict(independent=False),dict(independent=1),dict(rating="Hold"),dict(basis="Optimistic"),
                        dict(price=10),dict(target=15),dict(raw="Hidden"),dict(asOf="2026-12-26"),
                        dict(asOf="20261227"),dict(priceDate=None),dict(priceDate="20261224"),
                        dict(priceDate="2026-12-28"),dict(priceDate="2026-12-25"),dict(priceDate="2026-12-23")):
            with self.subTest(change=changes),patch.dict(row,changes),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)

    def test_conditional_rating_excludes_quotes_targets_and_private_text(self):
        doc,studies,_,row=self.conditional_study()
        with patch.dict(row,assumption="Stable use",reason="Test. "*91+"End.",
                        trigger="Recheck if investment exceeds $80 million."),self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        for field in ("assumption","reason","trigger"):
            for text in (None,[],False,"   too short    ","Test. "*91+"End..",
                         "See https://www.sec.gov/Archives/one", "See www.sec.gov for the filing.",
                         "DATED VERIFIED ABC", "NYSE-CLOSE details", "PRIVATE financial packet",
                         "Review sources_checked for the verification.", "The close was USD 34.",
                         "The price target is $85.", "The stock price was 72."):
                with self.subTest(field=field,text=text),patch.dict(row,{field:text}),self.pin_study(studies),self.assertRaises(ValueError):
                    ev.validate_issuer_studies(doc,studies)

    def test_conditional_rating_matches_the_reference_or_listing_calendar(self):
        doc,studies,profile,row=self.conditional_study()
        dates=dict(latestSession="2026-12-24",referenceDate="2026-12-23")
        with patch.dict(profile,priceReference=dates):
            with self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
            with patch.dict(row,priceDate=dates["referenceDate"]),self.pin_study(studies):
                ev.validate_issuer_studies(doc,studies)
        with patch.dict(profile,ticker="2330.TW",venue="TWSE",symbol="2330"),patch.dict(studies["profiles"]):
            studies["profiles"]["2330.TW"]=studies["profiles"].pop("ABC")
            with patch.dict(row,priceDate="2026-12-17"),self.pin_study(studies):
                ev.validate_issuer_studies(doc,studies)
            for day in ("2026-12-16","2026-12-26","2026-12-28"):
                with patch.dict(row,priceDate=day),self.pin_study(studies),self.assertRaises(ValueError):
                    ev.validate_issuer_studies(doc,studies)
        # Canada was closed on December 28. US listings had a new session.
        day=ev._statement_day("2026-12-28")
        profile["asOf"]=row["asOf"]=day.isoformat()
        for ticker,latest,other in (("ABC.TO","2026-12-24","2026-12-28"),("ABC","2026-12-28","2026-12-23")):
            profile.update(ticker=ticker,venue="TSX" if ticker.endswith(".TO") else "NYSE")
            row["priceDate"]=latest
            ev._study_profile(ticker,profile,day)
            with patch.dict(row,priceDate=other),self.assertRaises(ValueError):
                ev._study_profile(ticker,profile,day)

    def test_customer_cash_is_distinct_from_worker_receipts(self):
        ev._conditional_prose("The model assumes customer receipts will increase in 2027.",valuation=True)
        for line in ("Customer receipt 123 in the archive.", "Read the private receipts first.",
                     "Noncustomer receipts confirm funding.", "Customer receipts and worker receipts were filed.",
                     "Customer receipts at a share price of 10.00"):
            with self.subTest(line=line),self.assertRaises(ValueError):
                ev._conditional_prose(line,valuation=True)

    def test_conditional_morning_uses_the_last_completed_session(self):
        _,_,profile,row=self.conditional_study()
        profile["asOf"]=row["asOf"]="2026-12-28"
        day=ev._statement_day(profile["asOf"])
        row.update(basis="Most likely",valuation=self.forecast())
        for selected in ("2026-12-24","2026-12-28"):
            row["priceDate"]=selected
            ev._conditional_rating("ABC",profile,day)
        for invalid in ("2026-12-23","2026-12-25","2026-12-29"):
            with patch.dict(row,priceDate=invalid),self.assertRaises(ValueError):
                ev._conditional_rating("ABC",profile,day)

    def test_excluded_estimate_requires_all_remaining_checks(self):
        doc=self.operating_case()[0]
        checks=dict(ev.STOCK_CHECKS,anonymous=False,recognition="identified_excluded")
        call=dict(stock_call("INTU"),checks=checks)
        rated=dict(doc,stockCalls={"INTU":call})
        self.assertEqual(ev.replay(*ev.freeze(rated)),rated)
        for edit in (dict(anonymous=True),dict(anonymous=0),dict(recognition="unrecognized"),
                     dict(recognition="identified"),dict(named=False),dict(reconciled=False),
                     dict(verified=False),dict(release=False),dict(release=1),dict(extra=True)):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                ev._validate_call_fields({"INTU":dict(call,checks=dict(checks,**edit))})

    def test_company_references_are_exact_even_before_url_decoding(self):
        for url in ("https:"+"//ers.usda.gov/media/30538/ldp-m-390.pdf?v=79654#page=17",
                    "https:"+"//www.tsx.com/en/news/reviews-and-suspensions?id=833",
                    "https:"+"//webvids.miami-airport.com/webfids/webfids?action=showAllDepartures",
                    "https:"+"//geocables.com/outages/cu?lang=es",
                    "https:"+"//www.avionio.com/es/airport/HAV/arrivals",
                    "https:"+"//www.etecsa.cu/promocion/servicios-desde-exterior"):
            self.assertTrue(guard.research_link(url))
            # TSX is already a source for ordinary listing links. A different
            # path must never inherit the reviewed query or citation status.
            different=url.rsplit("/",1)[0]+"/other.pdf"
            self.assertFalse(guard.research_link(different))
            for name in ("snapshot.json","app.js"):
                guard.inspect(name,ev.encode([url]))
                for other in (url+"#x",url+"1",url+"&unapproved=1",url.split("/")[0]+"//invalid.test/x",
                              different+("?"+url.split("?",1)[1] if "?" in url else "")):
                    self.assertFalse(guard.research_link(other))
                    with self.subTest(url=url,other=other,name=name),self.assertRaises(guard.Blocked):
                        guard.inspect(name,ev.encode([other]))

    def test_citrini_release_has_one_status_per_listing_and_no_extra_quotes(self):
        # A reset clears the study panel. Ordinary scheduled exports keep it intact.
        snapshot=scout.read(scout.ROOT/"snapshot.json")
        studies=snapshot.get("issuerStudies")
        if not studies:
            self.assertNotIn("issuerStudies",snapshot)
            return
        profiles=studies["profiles"]
        group={t for t,p in profiles.items() if p.get("layer")=="Citrini"}
        reviewed=set("U HPQ V SMID CARG GME TSN VMC VRTX NVO SBGI NXST ELF YEXT".split())
        conditional=set("APP AAOI MAA CRSP ALGN GTN SSP MTCH DTM SMWB".split())
        unrated={"BILL","BKT","EBAY","MANU"}
        self.assertEqual(group,reviewed|conditional|unrated)
        self.assertFalse(group & snapshot["stockCalls"].keys())
        self.assertNotIn("Citrini",{layer["layer"] for layer in studies["layers"]})
        self.assertEqual(group & studies["stockCalls"].keys(),reviewed)
        self.assertEqual(group & studies["financialMetrics"].keys(),reviewed-{"NVO","YEXT"})
        self.assertEqual({t for t in group if "conditionalRating" in profiles[t]},conditional)
        self.assertEqual({t for t in group if "reviewPath" in profiles[t]},{"V","NXST"})
        self.assertEqual({t for t in group if not profiles[t]["readingVerified"]},{"MANU","BKT"})
        for t in group:
            row=profiles[t]
            self.assertEqual(row["stage"],"reviewed" if t in reviewed else "pending")
            self.assertTrue(row["sources"] and row["proof"] and row["test"])
            if t in unrated:
                self.assertTrue(row["holdReason"])
                self.assertFalse({"workingCase","priceReference","conditionalRating"} & row.keys())
                continue
            if t in conditional:
                rating=row["conditionalRating"]
                self.assertIs(rating["independent"],True)
                self.assertEqual(rating["basis"],"Most likely")
                self.assertLess(rating["valuation"]["bear"],rating["valuation"]["target"])
            else:
                call=studies["stockCalls"][t]
                self.assertFalse({"close","close_date","blind_ratio","market_record"} & call.keys())
                self.assertNotIn("](",str(call))
        hp=profiles["HPQ"]["documents"]
        self.assertEqual(hp["annual"]["period"],hp["quarter_latest"]["period"])
        self.assertNotEqual(hp["annual"]["url"],hp["quarter_latest"]["url"])
        self.assertIn(hp["quarter_latest"]["url"],studies["stockCalls"]["HPQ"]["sources"])
        self.assertIn("exhibit991",hp["quarter_latest"]["url"])
        changed=deepcopy(studies)
        del changed["profiles"]["MANU"]
        with self.assertRaises(ValueError):
            ev.validate_issuer_studies(snapshot,changed)

    def test_robotics_covers_products_and_components_without_changing_scheduled_coverage(self):
        snapshot=scout.read(scout.ROOT/"snapshot.json")
        if "issuerStudies" not in snapshot:
            return
        studies=snapshot["issuerStudies"]
        self.assertNotIn("Robotics",{item["layer"] for item in studies["layers"]})
        roles={"Drones":{"AVAV","RCAT","KTOS"},
               "Robots":{"SYM","TER"},
               "Motion":{"RRX","2049.TW","CW","MOG.A"},
               "Power":{"AMPX"},
               "Vision":{"CGNX"},
               "Sensors":{"TDY","OUST","NOVT"},
               "Compute":{"AMBA"},
               "Materials":{"MP","USAR","NEO.TO"}}
        group={t:p for t,p in studies["profiles"].items() if p["layer"]=="Robotics"}
        self.assertEqual(group.keys(),set().union(*roles.values()))
        self.assertFalse(set(group)&snapshot["stockCalls"].keys())
        for role,names in roles.items():
            self.assertEqual({t for t,p in group.items() if p["role"].startswith(role+" · ")},names)
        for ticker,p in group.items():
            venue=("TWSE" if ticker.endswith(".TW") else "TSX" if ticker.endswith(".TO") else
                   "NYSE" if ticker in {"AMPX","RRX","TDY","MP","CW","MOG.A"} else "NASDAQ")
            symbol=ticker.rsplit(".",1)[0] if venue in ("TSX","TWSE") else ticker
            self.assertEqual((p["venue"],p["symbol"]),(venue,symbol))
            self.assertTrue(p["proof"] and p["test"] and p["sources"] and all(p["scenario"].values()))
            regular=studies["stockCalls"].get(ticker)
            case=p.get("conditionalRating")
            self.assertFalse(regular and case)
            self.assertEqual(p["stage"],"reviewed" if regular else "pending")
            if not regular:
                self.assertTrue(p["holdReason"])
            decision=regular or case
            if not decision:
                self.assertNotIn(ticker,studies["explanations"])
                self.assertNotIn(ticker,studies["financialMetrics"])
                continue
            self.assertIs(p["readingVerified"],True)
            self.assertEqual(set(p["documents"]),{"annual","quarter_latest","quarter_previous"})
            self.assertFalse({"close","price","market_record","private_reference","blind_ratio"} & decision.keys())
            if case:
                self.assertIs(case["independent"],True)
                self.assertEqual(case["basis"],"Most likely")
            note=studies["explanations"][ticker]
            self.assertEqual(note["decisionRef"],ev.forecast_key(ticker,decision))
            self.assertEqual(note["asOf"],p["asOf"])
            self.assertTrue(note["drivers"] and note["costs"] and note["check"])
            if ticker=="2049.TW":
                self.assertEqual({v["url"] for v in note["sources"]},
                                 {url for period,url in ev._HIWIN_REPORTS.values()})
                self.assertEqual(case["valuation"]["currency"],"TWD")
            elif ticker in ev._REGIONAL_STUDIES:
                approved=ev._REGIONAL_STUDIES[ticker]
                self.assertEqual(case["valuation"]["currency"],approved["currency"])
                ev._regional_forecast(ticker,p,case,{v["url"] for v in note["sources"]})
            else:
                self.assertTrue(all(item["url"].startswith("https://www.sec.gov/Archives/edgar/data/")
                                    for item in note["sources"]))

    def test_taiwan_forecast_uses_the_ordinary_and_exact_home_report_pair(self):
        import copy
        snap=scout.read(scout.ROOT/"snapshot.json")
        if "issuerStudies" not in snap:return
        t="2049.TW"
        studies=snap["issuerStudies"]
        profile=studies["profiles"][t]
        self.assertNotIn("cik",profile)
        self.assertTrue(profile["readingVerified"])
        self.assertTrue(studies["profiles"]["AMPX"]["readingVerified"])
        self.assertIn("AMPX",studies["explanations"])
        self.assertIn(t,studies["explanations"])
        for field,value in [("symbol","2050"),("venue","NYSE"),("cik",2049),("readingVerified",False)]:
            other=copy.deepcopy(studies)
            other["profiles"][t][field]=value
            with self.assertRaises(ValueError):ev._forecast_explanations(snap,other)
        for field,value in [("url",profile["documents"]["quarter_previous"]["url"]),
                            ("period","2025-09-30"),("date","2027-01-10"),("status","invalid")]:
            other=copy.deepcopy(studies)
            other["profiles"][t]["documents"]["quarter_latest"][field]=value
            with self.assertRaises(ValueError):ev._forecast_explanations(snap,other)
        for who,source in [(t,"AMPX"),("AMPX",t)]:
            other=copy.deepcopy(studies)
            other["explanations"][who]["sources"]=other["explanations"][source]["sources"]
            with self.assertRaises(ValueError):ev._forecast_explanations(snap,other)
        other=copy.deepcopy(studies)
        other["explanations"][t]["sources"].pop()
        with self.assertRaises(ValueError):ev._forecast_explanations(snap,other)
        self.assertEqual(len(studies["profiles"][t]["documents"]),3)
        self.assertEqual(studies["profiles"][t]["conditionalRating"]["priceDate"],"2026-12-29")

    def test_december_31_issuer_evidence_and_listing_units(self):
        snap=scout.read(scout.ROOT/"snapshot.json")
        s=snap.get("issuerStudies")
        if not s:
            return
        panel=snap["fundActivity"]["rows"]
        expected={'ADBE': ('Buy', 'verified', '', [10, 10, 12]),
                  'CI': ('Buy', 'conditional', '', [8, 8, 9]),
                  'FFIV': ('Skip', 'conditional', '', [1, 2, 2]),
                  'MA': ('Watch', 'verified', 'identified_excluded', [22, 23, 24])}
        expected.update({'CVE.TO': ('Watch', 'verified', '', None),
                          'DECK': ('Watch', 'verified', '', [2, 2, 3]),
                          'KGC': ('Skip', 'verified', '', [2, 2, 2]),
                          'VRT': ('Buy', 'verified', '', [2, 3, 3]),
                          'ZTS': ('Watch', 'verified', '', [4, 5, 9])})
        expected.update({'ADTN': ('Skip', 'conditional', '', [1, 1, 0]),
                          'BKNG': ('Watch', 'verified', '', [6, 4, 5]),
                          'QMCO': ('Skip', 'verified', '', None)})
        expected.update({'HIG': ('Watch', 'verified', '', [1, 0, 1]),
                          'STZ': ('Watch', 'verified', '', [7, 4, 3]),
                          'UMC': ('Skip', 'verified', '', [0, 1, 0])})
        expected.update({'LSCC': ('Skip', 'verified', '', [0, 2, 2]), 'SILC': ('Skip', 'verified', '', [0, 0, 0])})
        expected.update({'PGR': ('Skip', 'verified', '', [7, 6, 7]),
                          'RACE': ('Skip', 'verified', 'identified_excluded', [3, 4, 5]),
                          'SONY': ('Skip', 'verified', '', [1, 1, 1]),
                          'TTWO': ('Skip', 'verified', '', [1, 2, 2])})
        for t,(rating,kind,path,counts) in expected.items():
            with self.subTest(issuer=t):
                note=s["explanations"][t]
                profile=s["profiles"][t]
                decision=s["stockCalls"].get(t) or profile["conditionalRating"]
                self.assertEqual((note["rating"],note["kind"]),(rating,kind))
                self.assertEqual(profile.get("reviewPath",""),path)
                self.assertEqual(decision["rating"],rating)
                self.assertEqual(note["asOf"],"2026-12-31")
                self.assertGreater(decision["due"],note["asOf"])
                self.assertEqual(s["ratingReviews"][t]["priceDate"],"2026-12-30")
                self.assertTrue(s["decisionTests"][t]["expectation"].startswith("Dec 30, 2026 · "))
                self.assertEqual(s["decisionTests"][t]["view"],"implied")
                self.assertEqual(s["ratingReviews"][t]["reviewRef"],ev.forecast_key(t,[note,s["briefs"][t],s["decisionTests"][t]]))
                self.assertEqual(len(note["sources"]),2)
                url=s["ratingReviews"][t]["observed"]["source"]
                self.assertTrue(guard.rating_citation(url))
                self.assertFalse(guard.rating_citation(url+"#unapproved"))
                self.assertNotIn("entryPrice",decision)
                self.assertNotIn("market_record",decision)
                if snap["fundActivity"]["period"]=="2026-09-30":
                    self.assertEqual(panel.get(t,{}).get("n"),counts)
                if kind=="conditional":
                    self.assertTrue(decision["independent"])
                    self.assertNotIn(t,s["stockCalls"])
                else:
                    self.assertTrue(decision["checks"]["release"])
                    self.assertEqual(decision["checks"]["anonymous"],not path)
                    self.assertEqual(decision["currency"],"CAD" if t.endswith(".TO") else "USD")

    def test_individual_decisions_retain_sources_and_model_limits(self):
        snap=scout.read(scout.ROOT/"snapshot.json")
        s=snap.get("issuerStudies")
        if not s:
            return
        tickers={"ANET","CRDO","LEN","NFLX","OLED","TEM"}
        profiles=s["profiles"]
        self.assertEqual(tickers & s["financialMetrics"].keys(),{"ANET","CRDO","NFLX","OLED"})
        self.assertEqual(profiles["ANET"]["reviewPath"],"identified_excluded")
        self.assertEqual(profiles["LEN"]["documents"]["quarter_latest"]["period"],"2026-11-30")
        self.assertIn("annual filing",profiles["LEN"]["periodReview"]["detail"])
        self.assertNotIn("TEM",s["stockCalls"])
        self.assertTrue(profiles["TEM"]["conditionalRating"]["independent"])
        for t in tickers:
            with self.subTest(ticker=t):
                review=s["ratingReviews"][t]
                self.assertEqual(review["priceDate"],"2026-12-29")
                self.assertTrue(s["decisionTests"][t]["expectation"].startswith("Dec 29, 2026 · "))
                self.assertEqual(review["asOf"],profiles[t]["asOf"])
                self.assertEqual(s["decisionTests"][t]["view"],"implied")
                self.assertEqual(s["explanations"][t]["kind"],"conditional" if t=="TEM" else "verified")
                url=review["observed"]["source"]
                parsed=urlsplit(url)
                self.assertFalse(parsed.query or parsed.fragment)
                self.assertTrue(guard.rating_citation(url))
                self.assertFalse(guard.rating_citation(url+"#other"))
                for source in s["stockCalls"].get(t,{}).get("sources",[]):
                    if guard.research_link(source):
                        self.assertFalse(guard.research_link(source+"?other"))

    def test_individual_reviews_stay_outside_themes_and_keep_their_own_evidence(self):
        snapshot=scout.read(scout.ROOT/"snapshot.json")
        if "issuerStudies" not in snapshot:
            return
        studies=snapshot["issuerStudies"]
        profiles=studies["profiles"]
        expected={"UBER":("NYSE",1543151),"GPRO":("NASDAQ",1500435),
                  "HDSN":("NASDAQ",925528),"BKD":("NYSE",1332349),
                  "UTI":("NYSE",1261654),"QXO":("NYSE",1236275),"SNDK":("NASDAQ",2023554),"2454.TW":("TWSE",None),
                  "ANET":("NYSE",1596532),"CRDO":("NASDAQ",1807794),"LEN":("NYSE",920760),
                  "NFLX":("NASDAQ",1065280),"OLED":("NASDAQ",1005284),"TEM":("NASDAQ",1717115)}
        december31={'ADBE': ('NASDAQ', 796343),
                     'CI': ('NYSE', 1739940),
                     'FFIV': ('NASDAQ', 1048695),
                     'MA': ('NYSE', 1141391)}
        december31.update({'CVE.TO': ('TSX', 1475260),
                           'DECK': ('NYSE', 910521),
                           'KGC': ('NYSE', 701818),
                           'VRT': ('NYSE', 1674101),
                           'ZTS': ('NYSE', 1555280)})
        december31.update({'ADTN': ('NASDAQ', 926282), 'BKNG': ('NASDAQ', 1075531), 'QMCO': ('NASDAQ', 709283)})
        december31.update({'HIG': ('NYSE', 874766), 'STZ': ('NYSE', 16918), 'UMC': ('NYSE', 1033767)})
        december31.update({'LSCC': ('NASDAQ', 855658), 'SILC': ('NASDAQ', 916793)})
        december31.update({'PGR': ('NYSE', 80661),
                           'RACE': ('NYSE', 1648416),
                           'SONY': ('NYSE', 313838),
                           'TTWO': ('NASDAQ', 946581)})
        january2={"CF":("NYSE",1324404),"CME":("NASDAQ",1156375),"ORLY":("NASDAQ",898173)}
        expected.update(january2)
        expected.update(december31)
        self.assertEqual({t for t,p in profiles.items() if p["layer"]=="Individual"},expected.keys())
        self.assertNotIn("Individual",{layer["layer"] for layer in studies["layers"]})
        for ticker,(venue,cik) in expected.items():
            item=profiles[ticker]
            self.assertEqual((item["venue"],item.get("cik")),(venue,cik))
            self.assertIs(item["readingVerified"],True)
            self.assertEqual(item["asOf"],"2027-01-02" if ticker in january2 else "2026-12-31" if ticker in december31 else "2026-12-30" if ticker in ("SNDK","ANET","CRDO","LEN","NFLX","OLED","TEM") else "2026-12-29")
            self.assertNotIn(ticker,snapshot["stockCalls"])
            self.assertEqual(set(item["documents"]),{"annual","quarter_latest","quarter_previous"})
            self.assertTrue(item["role"] and item["proof"] and item["test"])
            self.assertTrue(all(item["scenario"].values()))
            regular=studies["stockCalls"].get(ticker)
            conditional=item.get("conditionalRating")
            if ticker in january2:
                self.assertIsNone(conditional)
                self.assertEqual(item["stage"],"reviewed")
                self.assertFalse({"blocker","holdReason","priceReference"} & item.keys())
                self.assertTrue(regular and regular["checks"]["verified"] and regular["checks"]["release"])
                self.assertEqual((regular["rating"],regular["currency"]),("Watch","USD"))
                self.assertEqual(round((regular["low"]+regular["high"])/2,2),
                                 {"CF":96.00,"CME":308.03,"ORLY":88.99}[ticker])
                self.assertEqual(studies["ratingReviews"][ticker]["rating"],regular["rating"])
                self.assertEqual(studies["ratingReviews"][ticker]["priceDate"],"2026-12-31")
                row=studies["ratingReviews"][ticker]
                self.assertEqual(row.get("earlierReview"),None if ticker=="CME" else "2027-02-01")
                for invalid in ("2027-01-02",regular["due"],"2027-04-05"):
                    altered=dict(studies,ratingReviews=dict(studies["ratingReviews"]))
                    altered["ratingReviews"][ticker]=dict(row,earlierReview=invalid)
                    with self.assertRaises(ValueError):
                        ev._rating_reviews(altered)
                self.assertIn(ticker,studies["financialMetrics"])
                self.assertEqual(studies["decisionTests"][ticker]["view"],"implied")
                self.assertEqual(studies["marketNarratives"][ticker]["source"],item["documents"]["quarter_latest"]["url"])
                self.assertEqual(studies["briefs"][ticker]["caseRef"],ev.forecast_key(ticker,studies["explanations"][ticker]))
                self.assertTrue(all(row["url"].startswith(f"https://www.sec.gov/Archives/edgar/data/{cik}/") for row in item["documents"].values()))
            self.assertNotEqual(bool(regular),bool(conditional))
            self.assertEqual(item["stage"],"reviewed" if regular else "pending")
            decision=regular or conditional
            self.assertFalse({"close","close_date","market_record","private_reference","blind_ratio"} & decision.keys())
            note=studies["explanations"][ticker]
            self.assertEqual(note["decisionRef"],ev.forecast_key(ticker,decision))
            self.assertEqual(note["asOf"],item["asOf"])
            if ticker=="2454.TW":
                self.assertEqual(item["symbol"],"2454")
                self.assertNotIn("cik",item)
                self.assertEqual(conditional["valuation"]["currency"],"TWD")
                approved={url for _,url in ev._TAIWAN_FORECASTS[ticker].values()}
                self.assertEqual({src["url"] for src in note["sources"]},approved)
                with self.assertRaises(ValueError):
                    ev._taiwan_forecast(ticker,item,conditional,{url for _,url in ev._HIWIN_REPORTS.values()})
            else:
                self.assertTrue(all(src["url"].split("/")[6]==str(cik) for src in note["sources"]))
            if conditional:
                self.assertTrue(item["holdReason"])
                self.assertTrue(conditional["independent"])
                self.assertEqual(conditional["basis"],"Most likely")
                self.assertLess(conditional["valuation"]["bear"],conditional["valuation"]["target"])
        for issuer,filing in [("HDSN","hdsn-20260930x10q.htm"),("BKD","bkd-20260930.htm")]:
            self.assertTrue(any(x["url"].endswith("/"+filing) for x in studies["explanations"][issuer]["sources"]))
            self.assertNotIn(issuer,snapshot["baselines"])
        self.assertNotIn("targetBasis",profiles["UBER"])
        self.assertEqual(profiles["GPRO"]["targetBasis"],"cash_and_stock")
        proxy="a2026definitiveproxystatem.htm"
        self.assertTrue(any(x["url"].endswith("/"+proxy) for x in studies["explanations"]["GPRO"]["sources"]))
        self.assertTrue(any(x["url"].endswith("/uber-20260930.htm") for x in studies["explanations"]["UBER"]["sources"]))

    def test_summaries_match_the_decisions_and_expire_with_them(self):
        snap=scout.read(scout.ROOT/"snapshot.json")
        studies=snap.get("issuerStudies",{})
        if "briefs" not in studies:
            return  # A reset clears the entire directory.
        ev.validate_issuer_studies(snap,studies)
        raw=studies["briefs"]
        self.assertEqual(raw.keys(),studies["profiles"].keys()|studies["explanations"].keys())
        self.assertEqual(raw.keys(),studies["fundScope"].keys())
        shown=ev.visible_briefs(snap,studies,ev.visible_forecasts(snap,studies))
        self.assertEqual(set(shown["MSFT"]),{"business","thesis","entry","risk"})
        self.assertIn("Azure",shown["MSFT"]["thesis"])
        self.assertIn("BILL",shown)
        self.assertNotIn("BILL",studies["explanations"])
        self.assertNotIn("target",shown["BILL"])
        changed=deepcopy(snap)
        for t,call in snap.get("stockCalls",{}).items():
            if t in shown:
                changed["stockCalls"][t]["low"]+=1
                after=ev.visible_briefs(changed,studies,ev.visible_forecasts(changed,studies))
                self.assertEqual(set(shown)-set(after),{t})
                break
        for edit in (dict(caseRef="1"),dict(notes="Do not display"),dict(entry=""),dict(risk="</div>")):
            with self.subTest(edit=edit),patch.dict(raw["MSFT"],edit),self.assertRaises(ValueError):
                ev._reading_guide(studies)
        with patch.dict(studies["fundScope"]["2049.TW"],link=True),self.assertRaises(ValueError):
            ev._reading_guide(studies)
        with patch.dict(studies["fundScope"]["S.TO"],first="2026-03-31",gap=""),self.assertRaises(ValueError):
            ev._reading_guide(studies)

    def test_component_reviews_have_one_governing_listing_and_forecast_each(self):
        snapshot=scout.read(scout.ROOT/"snapshot.json")
        if "issuerStudies" not in snapshot:
            return
        studies=snapshot["issuerStudies"]
        expected={
            'NOVT': ('NASDAQ', 'NOVT', 1076930, 'Skip', 'USD', False),
            'MP': ('NYSE', 'MP', 1801368, 'Skip', 'USD', False),
            'CW': ('NYSE', 'CW', 26324, 'Watch', 'USD', False),
            'USAR': ('NASDAQ', 'USAR', 1970622, 'Skip', 'USD', True),
            'MOG.A': ('NYSE', 'MOG.A', 67887, 'Skip', 'USD', False),
            'NEO.TO': ('TSX', 'NEO', None, 'Skip', 'CAD', True)}
        for t,line in expected.items():
            with self.subTest(t=t):
                p=studies["profiles"][t]
                c=studies["stockCalls"].get(t) or p["conditionalRating"]
                self.assertEqual((p["venue"],p["symbol"],p.get("cik"),c["rating"],
                                  c.get("valuation",c)["currency"],"conditionalRating" in p),line)
                self.assertTrue(p["readingVerified"])
                self.assertEqual(p["layer"],"Robotics")
                self.assertEqual(studies["ratingReviews"][t]["rating"],c["rating"])
                self.assertEqual(studies["explanations"][t]["decisionRef"],ev.forecast_key(t,c))
                self.assertIn(t,studies["marketNarratives"])
                # The evidence belongs with the relevant business line, even when it is not the first row.
                rows=studies["explanations"][t]["drivers"]
                support=studies["decisionTests"][t]
                linked={"CW":"Naval and power","NOVT":"Medical sales","MP":"New magnet plant",
                        "MOG.A":"Commercial aircraft","NEO.TO":"Rare metals","USAR":"Brazilian mine"}
                if t in linked:
                    self.assertEqual(rows[support["driver"]]["label"],linked[t])
                self.assertEqual(len({row["url"] for row in p["documents"].values()}),3)
                if t in ev._REGIONAL_STUDIES:
                    cited={row["url"] for row in p["sources"]}
                    for change in ({"symbol":"OTHER"},{"venue":"NYSE"},{"ticker":"OTHER"}):
                        with self.assertRaises(ValueError):
                            ev._regional_forecast(t,dict(p,**change),c,cited)
                if t=="MOG.A":
                    a=p["documents"]["annual"]
                    q=p["documents"]["quarter_latest"]
                    self.assertEqual(a["period"],q["period"])
                    self.assertNotEqual(a["url"],q["url"])

    def test_conflict_cases_keep_the_approved_pair_and_listing_currency(self):
        studies=scout.read(scout.ROOT/"snapshot.json")["issuerStudies"]
        approved={"NOC":("NYSE",1133421,"Watch","USD",572.63,594.67,616.71),
                  "PL":("NYSE",1836833,"Skip","USD",2.38,2.76,3.14),
                  "BKSY":("NYSE",1753539,"Skip","USD",8.78,11.75,14.73),
                  "VSAT":("NASDAQ",797721,"Skip","USD",18.68,30.23,41.77),
                  "MDA.TO":("TSX",1857047,"Skip","CAD",27.62,30.38,33.15)}
        for t,(venue,cik,rating,currency,lo,point,hi) in approved.items():
            with self.subTest(ticker=t):
                p=studies["profiles"][t]
                self.assertEqual((p["layer"],p["venue"],p["symbol"],p["cik"]),
                                 ("GlobalConflict",venue,t.split(".")[0],cik))
                self.assertTrue(p["readingVerified"])
                self.assertEqual(len({d["url"] for d in p["documents"].values()}),3)
                c=studies["stockCalls"][t]
                self.assertEqual((c["currency"],c["rating"]),(currency,rating))
                self.assertEqual(c["checks"]["recognition"],"identified_excluded" if t=="NOC" else "unrecognized")
                self.assertEqual(studies["ratingReviews"][t]["priceDate"],"2026-12-31")
                self.assertEqual(studies["explanations"][t]["kind"],"verified")
                self.assertEqual([round(n,2) for n in (c["low"],(c["low"]+c["high"])/2,c["high"])],
                                 [lo,point,hi])
                self.assertEqual(studies["marketNarratives"][t]["source"],p["documents"]["quarter_latest"]["url"])

    def test_market_story_is_bound_to_its_source_date_and_underlying_review(self):
        snap=scout.read(scout.ROOT/"snapshot.json")
        studies=snap.get("issuerStudies",{})
        if "marketNarratives" not in studies:
            return
        rows=studies["marketNarratives"]
        self.assertTrue(rows)
        self.assertEqual(rows.keys(),studies["briefs"].keys())
        ev._market_narratives(studies)
        t=next(iter(studies["ratingReviews"]))
        review=studies["ratingReviews"][t]
        original=deepcopy(review)
        def project(key,ref):
            return {n:{k:v for k,v in r.items() if k!=ref} for n,r in studies[key].items()}
        current=project("decisionTests","basisRef")
        shown=project("ratingReviews","reviewRef")
        def visible():
            return ev.visible_market_narratives(studies,current,shown)
        self.assertEqual(visible().keys(),rows.keys())
        self.assertNotIn("basisRef",visible()[t])
        self.assertNotIn(t,ev.visible_market_narratives(studies,{},shown))
        self.assertNotIn(t,ev.visible_market_narratives(studies,current,{}))
        for data,field in ((current[t],"signal"),(shown[t],"reason"),(rows[t],"story"),(rows[t],"hinge")):
            with self.subTest(field=field),patch.dict(data,{field:data[field]+" Changed."}):
                self.assertNotIn(t,visible())
        for gap in set(rows)-set(shown):
            with patch.dict(shown,{gap:shown[t]}):
                self.assertNotIn(gap,visible())
        for which in ("briefs","decisionTests","ratingReviews"):
            with self.subTest(which=which),patch.dict(studies[which][t],{"replacement":True}):
                self.assertNotIn(t,visible())
                with self.assertRaises(ValueError):
                    ev._market_narratives(studies)
        other=next(u for u in rows if rows[u]["source"]!=rows[t]["source"])
        for field,value in (("source",rows[other]["source"]),("asOf","2099-01-01"),
                            ("basis","other"),("status","confirmed"),
                            ("story",rows[other]["story"]),("hinge","")):
            with self.subTest(field=field),patch.dict(rows[t],{field:value}),self.assertRaises(ValueError):
                ev._market_narratives(studies)
        with self.assertRaises(ValueError):
            ev._market_narratives(dict(studies,marketNarratives={}))
        self.assertEqual(review,original)
        self.assertEqual(snap.get("stockCalls",{}),scout.read(scout.ROOT/"snapshot.json").get("stockCalls",{}))

    def test_home_filings_bind_price_currency_class_and_exact_report_pair(self):
        studies=scout.read(scout.ROOT/"snapshot.json")["issuerStudies"]
        for t in ("HPS.A.TO","2308.TW"):
            p=studies["profiles"][t]
            call=p["conditionalRating"]
            proof={p["documents"][k]["url"] for k in ("annual","quarter_latest")}
            ev._regional_forecast(t,p,call,proof)
            with self.assertRaises(ValueError):
                ev._regional_forecast(t,p,call,{p["documents"]["annual"]["url"]})
            with self.assertRaises(ValueError):
                ev._regional_forecast(t,p,call,proof|{p["documents"]["quarter_previous"]["url"]})
            for obj,key,value in ((call["valuation"],"currency","USD"),(p,"cik",1),
                                  (p,"symbol","HPS"),(p,"venue","NASDAQ"),(p,"readingVerified",False),
                                  (p["documents"]["annual"],"date","2025-01-01"),
                                  (p["documents"]["quarter_previous"],"url",p["documents"]["quarter_latest"]["url"])):
                with self.subTest(t=t,key=key),patch.dict(obj,{key:value}),self.assertRaises(ValueError):
                    ev._regional_forecast(t,p,call,proof)

    def test_reported_positions_are_a_separate_presentation_layer(self):
        snap,events,log=(scout.read(scout.ROOT/k) for k in scout.PUBLIC)
        studies=snap.get("issuerStudies",{})
        if not studies.get("fundScope"):
            return
        doc=ev.replay(snap,events,log)
        activity=snap["fundActivity"]
        self.assertNotIn("fundActivity",doc)
        self.assertNotIn("quarterlyIdeas",doc)
        self.assertEqual(ev.digest(doc),snap["result"])
        self.assertEqual(scout.carry_panels(doc)["fundActivity"],activity)
        with self.assertRaises(ValueError):
            scout.p.public_panels(doc,{"issuerStudies":studies})
        with self.assertRaises(ValueError):
            scout.p.public_panels(doc,{"fundActivity":activity})
        baseline=scout.p.bind_program("/*publication-index*/null",doc,panels=scout.carry_panels(doc))
        for key in ("basisRef","caseRef","decisionRef","reviewRef","panelRef","quarterlyIdeas"):
            self.assertNotIn('"'+key+'":',baseline)
        displayed=json.loads(baseline)["issuerStudies"]
        if "decisionTests" in studies:
            self.assertEqual(studies["decisionTests"].keys(),studies["briefs"].keys())
            self.assertEqual(displayed["decisionTests"].keys(),displayed["briefs"].keys())
            for t,row in displayed["decisionTests"].items():
                self.assertEqual(row,{k:v for k,v in studies["decisionTests"][t].items() if k!="basisRef"})
                self.assertEqual(row["view"]=="gap",t not in displayed["explanations"])
        else:
            self.assertNotIn("decisionTests",displayed)
        if "ratingReviews" in studies:
            self.assertEqual(studies["ratingReviews"].keys(),studies["explanations"].keys())
            self.assertEqual(displayed["ratingReviews"].keys(),displayed["explanations"].keys())
            for t,row in displayed["ratingReviews"].items():
                self.assertEqual(row,{k:v for k,v in studies["ratingReviews"][t].items() if k!="reviewRef"})
                self.assertEqual(row["previous"],displayed["explanations"][t]["rating"])
        else:
            self.assertNotIn("ratingReviews",displayed)
        self.assertEqual(set(activity),{"selected","rosterDate","rows","period","through","panelRef","splits"})
        self.assertEqual(studies["fundScope"]["2049.TW"]["gap"],"local")
        self.assertFalse(studies["fundScope"]["2330.TW"]["link"])
        if activity["period"]=="2026-09-30":
            self.assertEqual(activity["through"],"2026-11-30")
            self.assertEqual((activity["selected"],activity["rosterDate"]),(83,"2026-12-29"))
            self.assertEqual(sum(item["link"] for item in studies["fundScope"].values()),112)
            self.assertEqual(set(studies["fundScope"])-set(activity["rows"]),
                             {'2049.TW','2330.TW','2454.TW','ANT','CVE.TO','HPS.A.TO','2308.TW','MDA.TO','NEO.TO','QMCO','S.TO'})
            self.assertEqual(activity["splits"],{'BKNG': [25, 1, 1], 'CRWD': [4, 4, 1]})
            self.assertEqual([activity["rows"][t]["nlarge"] for t in ("HDSN","BKD","MSFT","CRWD")],[0,0,2,0])
            rows=activity["rows"]
            self.assertEqual(len(rows),120)
            for t,history in {"CF":[0,0,1],"CME":[5,7,7],"ORLY":[3,3,4]}.items():
                self.assertEqual(rows[t]["n"],history)
                self.assertEqual(rows[t]["sample"],78)
                self.assertEqual(studies["fundScope"][t],dict(first="2026-03-31",link=True,gap=""))
            motion={'CW': [2, 2, 2], 'MOG.A': [0, 0, 0], 'MP': [1, 1, 1], 'NOVT': [0, 2, 1], 'USAR': [0, 0, 0]}
            self.assertEqual({t:rows[t]["n"] for t in motion},motion)
            self.assertEqual(studies["fundScope"]["MOG.A"],dict(first="2026-03-31",link=False,gap=""))
            self.assertEqual({t:rows[t]["n"] for t in ("BKSY","PL","NOC","VSAT")},
                             {"BKSY":[1,0,0],"PL":[1,1,0],"NOC":[3,3,4],"VSAT":[1,1,1]})
            self.assertEqual(studies["fundScope"]["MDA.TO"], dict(first=None,gap="local",link=False))
            self.assertEqual({t:rows[t]["n"] for t in ("ETN","GEV","TSLA","WOLF","NVTS","ENPH")},
                             {"ETN":[1,1,1],"GEV":[5,10,8],"TSLA":[6,6,5],"WOLF":[0,2,2],"NVTS":[0,0,0],"ENPH":[0,0,0]})
            self.assertEqual({t:rows[t]["n"] for t in ("ANET","CRDO","LEN","NFLX","OLED","TEM")}, {
                "ANET":[1,2,2],"CRDO":[1,2,3],"LEN":[4,4,5],"NFLX":[8,11,11],"OLED":[0,0,0],"TEM":[2,2,2]})
            self.assertEqual(rows["NFLX"]["shares"],[18299675,37355486,47195773])
            self.assertEqual(rows["LEN"]["shares"],[23259823,26919197,39859131])
            self.assertEqual(rows["SNDK"],dict(sample=78,n=[2,2,1],shares=[281703,768,1900],
                             moves=dict(new=0,up=1,down=0,gone=1),nlarge=0,restsh=[281703,768,1900]))
            self.assertEqual(studies["fundScope"]["2454.TW"],dict(first=None,gap="local",link=False))
            self.assertEqual(rows["UTI"],dict(sample=78,n=[0,0,0],shares=[0,0,0],
                             moves=dict(new=0,up=0,down=0,gone=0),nlarge=0,restsh=[0,0,0]))
            self.assertEqual(rows["QXO"],dict(sample=78,n=[3,2,2],shares=[10718891,12335070,18414107],
                             moves=dict(new=0,up=2,down=0,gone=0),nlarge=1,restsh=[6789081,7136669,10932468]))
            self.assertEqual(rows["GPRO"],dict(sample=78,n=[1,1,0],shares=[1693860,1693860,0],
                             moves=dict(new=0,up=0,down=0,gone=1),nlarge=0,restsh=[1693860,1693860,0]))
            self.assertEqual(rows["SPCX"],dict(sample=78,n=[5,7],shares=[1987120,5460927],
                             moves=dict(new=3,up=3,down=0,gone=1)))
            self.assertEqual(rows["CCL"]["n"],[2,2])
            self.assertEqual(rows["SKHY"],dict(sample=80,n=[3],shares=[1366019]))
            self.assertEqual(studies["fundScope"]["ANT"]["first"],"2026-12-31")
            self.assertEqual(sum("nlarge" in row for row in rows.values()),117)
            self.assertNotIn("managers",activity)

    def test_invalid_aggregate_cannot_be_approved_by_recomputing_a_stamp(self):
        snap=scout.read(scout.ROOT/"snapshot.json")
        if "fundActivity" not in snap:
            return
        studies,panel=snap["issuerStudies"],snap["fundActivity"]
        row=panel["rows"]["MSFT"]
        def invalid():
            bad=dict(panel,panelRef=ev.fund_stamp(panel))
            with self.assertRaises(ValueError):
                ev.validate_fund_activity(snap,studies,bad)
        for edit in (dict(nlarge=True),dict(nlarge=panel["selected"]+1),dict(sample=74),dict(sample=True),dict(n=[1,2]),
                     dict(n=[0,1,2]),dict(restsh=[1,-1,0]),dict(restsh=[0.0,1,2]),
                     dict(managers=[]),dict(shortlist="Confidential")):
            with self.subTest(edit=edit),patch.dict(row,edit):
                invalid()
        for edit in (dict(strict=0),dict(common=8205),dict(selected=8205),dict(rosterDate="2027-01-01"),
                     dict(through="2026-11-29"),dict(period="2026-08-31"),
                     dict(through="2100-01-01"),dict(scores={}),dict(splits={"CRWD":[1,1,4]})):
            with self.subTest(edit=edit),patch.dict(panel,edit):
                invalid()
        with patch.dict(panel["rows"],{"2330.TW":row}):
            invalid()
        with patch.dict(panel["rows"]):
            panel["rows"].pop("HDSN")
            invalid()
        with patch.dict(panel,panelRef="0"),self.assertRaises(ValueError):
            ev.validate_fund_activity(snap,studies,panel)
        if panel["period"]=="2026-09-30":
            with patch.dict(row,nlarge=3):
                invalid()  # Well-formed but different from the independent replay.
            with patch.dict(panel["rows"],MSFT=panel["rows"]["BKD"],BKD=row):
                invalid()
            with patch.dict(panel,splits={}):
                invalid()
        with self.assertRaises(ValueError):
            ev.validate_fund_activity(dict(snap,asOf=panel["period"]+"T18:00:00Z"),studies,panel)

    def test_new_quarter_requires_three_comparable_periods_on_the_same_line(self):
        snap=scout.read(scout.ROOT/"snapshot.json")
        if "fundActivity" not in snap or snap["fundActivity"]["period"]!="2026-09-30":
            return
        studies=snap["issuerStudies"]
        d=dict(snap,asOf="2027-03-01T12:00:00Z")
        row=dict(sample=78,n=[10,11,12],shares=[2300,2540,3050],nlarge=2,
                 restsh=[2000,2140,2550],moves=dict(new=2,gone=1,up=3,down=2))
        second=dict(sample=78,n=[11,12],shares=[2540,3050],moves=row["moves"])
        first=dict(sample=80,n=[2],shares=[3050])
        rows={t:row for t in snap["fundActivity"]["rows"]}
        nxt=dict(period="2026-12-31",through="2027-02-28",selected=83,rosterDate="2026-12-29",
                 rows=rows,splits={"CRWD":[4,1,1],"SNDK":[8,8,1]})
        def validate():
            return ev.validate_fund_activity(d,studies,dict(nxt,panelRef=ev.fund_stamp(nxt)))
        with self.assertRaises(ValueError):
            validate()
        rows["SKHY"]=second
        with self.assertRaises(ValueError):
            validate()  # New listing missing
        rows.update(ANT=first)
        validate()
        for ticker,bad in (("ANT",row),("ANT",dict(first,moves=row["moves"])),
                           ("ANT",dict(first,n=[0])),("ANT",dict(first,shares=[True])),
                           ("SKHY",row),("SKHY",first),("SKHY",dict(second,nlarge=0)),
                           ("SKHY",dict(second,moves=dict(row["moves"],gone=0))),
                           ("SPCX",second),("CCL",second),("MSFT",dict(row,sample=74)),
                           ("MSFT",dict(row,moves=dict(row["moves"],up=11))),
                           ("MSFT",dict(row,nlarge=4)),("MSFT",dict(row,restsh=row["shares"])),
                           ("MSFT",dict(row,shares=[0,2540,3050])),("MSFT",dict(row,managers=[]))):
            with self.subTest(ticker=ticker,bad=bad),patch.dict(rows,{ticker:bad}),self.assertRaises(ValueError):
                validate()
        with patch.dict(rows,ANT=dict(first,n=[0],shares=[0])):
            validate()  # A checked zero is valid even for a new listing.
        for bad in ({"CRWD":[4,1,1]}, {"CRWD":[4,1,1],"SNDK":[8,1,1]},
                    {"CRWD":[4,1,1],"SNDK":[8,8,8]}):
            with patch.dict(nxt,splits=bad),self.assertRaises(ValueError):
                validate()
        with patch.dict(nxt,splits={"CRWD":[4,4,1],"SNDK":[8,8,1]}),self.assertRaises(ValueError):
            validate()
        with patch.dict(d,asOf="2027-02-27T12:00:00Z"),self.assertRaises(ValueError):
            validate()


    def test_explanations_bind_operating_assumptions_to_released_decisions(self):
        snapshot=scout.read(scout.ROOT/"snapshot.json")
        if "issuerStudies" not in snapshot:
            return  # A generation reset clears the dated directory.
        studies=snapshot["issuerStudies"]
        notes=studies["explanations"]
        approved=set(studies["stockCalls"]) | {
            t for t,p in studies["profiles"].items() if "conditionalRating" in p}
        self.assertEqual(notes.keys() & studies["profiles"].keys(),approved)
        self.assertTrue(all(p.get("holdReason") or p["stage"]=="candidate"
                            for t,p in studies["profiles"].items() if t not in approved))
        ev.validate_issuer_studies(snapshot,studies)
        shown=ev.visible_forecasts(snapshot,studies)
        self.assertTrue(approved<=shown.keys())
        self.assertFalse(any("decisionRef" in row for row in shown.values()))
        row=shown["MSFT"]
        model=studies["profiles"]["MSFT"]["conditionalRating"]["valuation"]
        # Calendar 2026 includes an estimated December quarter. Compare it with
        # calendar 2027, then check operating costs and the two target methods.
        start=[124690,108767,128265]
        end=[178000,130000,131000]
        self.assertEqual([d["label"] for d in row["drivers"]],
                         ["Azure","Microsoft 365 cloud","Other revenue","Total revenue"])
        for line,a,b in zip(row["drivers"],start+[sum(start)],end+[sum(end)]):
            self.assertEqual(line["start"],f"${a/1000:.3f}B")
            self.assertEqual(line["end"],f"${b//1000}B · +{100*(b/a-1):.1f}%")
        profit=sum(end)-156000-82000
        for figure in ("$156B","$82B",f"${profit//1000}B",f"{100*profit/sum(end):.1f}%"):
            self.assertIn(figure,row["costs"])
        for key in ("low","high","target"):
            self.assertIn(f"${model[key]:.2f}",row["valuation"])
        self.assertIn("December",row["reported"])
        self.assertTrue(any("Note 16" in x["label"] for x in row["sources"]))

    def explained_study(self):
        doc,studies=self.issuer_study()
        call=studies["stockCalls"]["INTU"]
        line=dict(label="Retention",start="90%",end="94%",why="Early renewals improved.")
        link=dict(label="Annual filing",url=call["sources"][0])
        note=dict(ticker="INTU",kind="verified",rating=call["rating"],asOf=call["as_of"],
                  decisionRef=ev.forecast_key("INTU",call),focus="Renewals supply the growth.",
                  reported="The company reported 90% retention.",baseline="Prior year",horizon="Model year",
                  drivers=[line],costs="Expenses grew more slowly than sales.",
                  valuation="The model values earnings and cash flows.",check="Track the next renewal group.",
                  sources=[link])
        studies["explanations"]={"INTU":note}
        return doc,studies

    def test_explanation_requires_matching_proof_and_no_quote_or_extra_fields(self):
        doc,studies=self.explained_study()
        note=studies["explanations"]["INTU"]
        line,link=note["drivers"][0],note["sources"][0]
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        changes=[dict(ticker="AAPL"),dict(kind="conditional"),dict(asOf="2026-12-26"),
                 dict(rating="Buy"),dict(decisionRef="1234"),dict(quote=50),dict(costs="Close was $123"),
                 dict(focus="<b>Markup belongs outside the evidence.</b>"),
                 dict(drivers=[]),dict(drivers=[line,line]),dict(drivers=[dict(line,draft="no")]),
                 dict(drivers=[dict(line,why="")]),dict(check="Expected return is 14%"),
                 dict(sources=[link,link]),dict(sources=[dict(link,url=link["url"]+"?ref=1")]),
                 dict(sources=[dict(link,url=link["url"].replace("report.htm","unknown.htm"))])]
        for change in changes:
            revised=dict(studies,explanations={"INTU":dict(note,**change)})
            with self.subTest(fields=list(change)),self.pin_study(revised),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,revised)
        for notes in ({},{"INTU":note,"FAKE":dict(note,ticker="FAKE")}):
            revised=dict(studies,explanations=notes)
            with self.pin_study(revised),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,revised)

    def decision_study(self):
        doc,studies=self.explained_study()
        doc["stockCalls"]={}
        studies["profiles"]["ABC"]=dict(ticker="ABC",venue="NYSE",symbol="ABC",stage="pending",
            asOf=studies["asOf"],documents={},holdReason="No renewal disclosure.",test="Check the next filing.")
        studies.update(briefs={},fundScope={},decisionTests={})
        for t,profile in studies["profiles"].items():
            source=studies["explanations"].get(t) or profile
            brief=dict(caseRef=ev.forecast_key(t,source),business="Customers pay for subscriptions.",
                       thesis="Longer contracts reduce churn.",entry="Wait for paid renewals.",
                       risk="Lost customers reduce profits.")
            studies["briefs"][t]=brief
            studies["fundScope"][t]=dict(first="2026-12-31",link=False,gap="new")
            studies["decisionTests"][t]=dict(basisRef=ev.forecast_key(t,[source,brief]))
        studies["decisionTests"]["INTU"].update(view="implied",driver=0,
            expectation="Customers must renew at higher rates.",evidence="Retention reached 90% last year.",
            signal="Watch the number of paid renewals.",limit="Below 90%, growth would slow.",
            payoff="Waiting could miss a recovery in profit.")
        studies["decisionTests"]["ABC"].update(view="gap",driver=None,
            expectation="Renewal expectations remain unclear.",evidence="Only total sales were reported.",
            signal="Look for disclosed renewals.",limit="One year cannot show a trend.",
            payoff="Repeat sales are too uncertain to assess.")
        return doc,studies

    def test_decision_tests_require_complete_sets_exact_fields_and_real_drivers(self):
        doc,studies=self.decision_study()
        rows=studies["decisionTests"]
        rated,gap=rows["INTU"],rows["ABC"]
        for view in ("implied","model"):
            with patch.dict(rated,view=view),self.pin_study(studies):
                ev.validate_issuer_studies(doc,studies)
        prior={k:v for k,v in studies.items() if k!="decisionTests"}
        with self.pin_study(prior):
            ev.validate_issuer_studies(doc,prior)
        for bad in (None,[],{},{"INTU":rated},dict(rows,NEW=gap),dict(rows,INTU=None)):
            with self.subTest(keys=type(bad)),patch.dict(studies,decisionTests=bad),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        for field in list(rated):
            with self.subTest(missing=field),patch.dict(rated),self.assertRaises(ValueError):
                del rated[field]
                ev._decision_tests(studies)
        note=studies["explanations"]["INTU"]
        brief=studies["briefs"]["INTU"]
        wrong=ev.forecast_key("ABC",[note,brief])
        for edit in (dict(rating="Buy"),dict(price=10),dict(basisRef=wrong),dict(basisRef=gap["basisRef"]),
                     dict(view="gap",driver=None),dict(view="other"),dict(view=[]),dict(driver=-1),dict(driver=1),
                     dict(driver=False),dict(driver=0.0),dict(driver="0"),dict(driver=None)):
            with self.subTest(change=edit),patch.dict(rated,edit),self.assertRaises(ValueError):
                ev._decision_tests(studies)
        for edit in (dict(driver=0),dict(view="implied"),dict(view="model",driver=0),
                     dict(payoff="The unverified outcome is worth 42.")):
            with self.subTest(change=edit),patch.dict(gap,edit),self.assertRaises(ValueError):
                ev._decision_tests(studies)
        profile=studies["profiles"]["ABC"]
        for edit in (dict(stage="candidate"),dict(stage="reviewed"),dict(conditionalRating={}),dict(ticker="NEW")):
            with self.subTest(change=edit),patch.dict(profile,edit):
                ref=ev.forecast_key("ABC",[profile,studies["briefs"]["ABC"]])
                with patch.dict(gap,basisRef=ref),self.assertRaises(ValueError):
                    ev._decision_tests(studies)

    def test_decision_answers_are_distinct_public_prose_without_calls_or_quotes(self):
        doc,studies=self.decision_study()
        rated=studies["decisionTests"]["INTU"]
        for text in ("Watch orders","Customers buy 30% more when volume discounts apply.",
                     "The comparison quote implies $2 billion in profit.",
                     "A higher multiple requires faster growth.","A full year "*19+"New evidence"):
            with self.subTest(valid=text),patch.dict(rated,signal=text):
                ev._decision_tests(studies)
        for field in ("expectation","evidence","signal","limit","payoff"):
            for value in (None,[],True,"","x"*11,"x"*241," A padded sentence.","Bold <text> here.",
                          "One thing; another.", "Unsafe: hidden.", "See www.sec.gov for details.", "**Bold** emphasis.",
                          "This is a Buy.", "Conditional Skip remains.", "We recommend Sell now.",
                          "Sell this stock.", "Scout rates INTU Buy.", "The recommendation is Watch.",
                          "The close was $34.", "Shares were at $75.", "The quote came in at $15.",
                          "Shares now cost $90.", "Expected return is 8%.", "A 12% annual return.",
                          "The upside is about 8 percent.", "Worker estimate appears here.",
                          "Read the private research.", "Data from Yahoo Finance.", "Line one\nLine two."):
                with self.subTest(field=field,value=value),patch.dict(rated,{field:value}),self.assertRaises(ValueError):
                    ev._decision_tests(studies)
        for copy in (rated["signal"].upper().replace(" ","  "),studies["decisionTests"]["ABC"]["limit"]):
            with patch.dict(rated,payoff=copy),self.assertRaises(ValueError):
                ev._decision_tests(studies)
        with patch.dict(rated,signal="Read the file /"+"tmp/"+"record."),self.pin_study(studies),self.assertRaises(guard.Blocked):
            ev.validate_issuer_studies(doc,studies)

    def test_decision_tests_expire_on_changed_proof_new_calls_and_same_day_revisions(self):
        doc,studies=self.decision_study()
        def shown():
            forecasts=ev.visible_forecasts(doc,studies)
            briefs=ev.visible_briefs(doc,studies,forecasts)
            return ev.visible_decision_tests(doc,studies,forecasts,briefs)
        self.assertEqual(set(shown()),{"ABC","INTU"})
        self.assertEqual(set(shown()["INTU"]),{"view","driver","expectation","evidence","signal","limit","payoff"})
        self.assertIsNone(shown()["ABC"]["driver"])
        for t,row,edit in (("INTU",studies["briefs"]["INTU"],dict(risk="A recent increase in churn.")),
                           ("INTU",studies["explanations"]["INTU"],dict(asOf="2026-12-26")),
                           ("INTU",studies["explanations"]["INTU"]["drivers"][0],dict(end="95%")),
                           ("ABC",studies["profiles"]["ABC"],dict(asOf="2026-12-26"))):
            with self.subTest(ticker=t,edit=edit),patch.dict(row,edit):
                with self.assertRaises(ValueError):
                    ev._decision_tests(studies)
                self.assertEqual(set(shown()),{"ABC","INTU"}-{t})
        call=studies["stockCalls"]["INTU"]
        for edit in (dict(rating="Skip"),dict(low=74),dict(methods=[])):
            with patch.dict(call,edit):
                self.assertEqual(set(shown()),{"ABC"})
        with patch.dict(doc["stockCalls"],ABC=stock_call("ABC")):
            self.assertEqual(set(shown()),{"INTU"})
        self.assertIn("basisRef",studies["decisionTests"]["INTU"])

    def decision_panels(self,doc,studies):
        doc["asOf"]="2027-03-01T12:00:00Z"
        activity=dict(period="2026-12-31",through="2027-02-28",selected=83,rosterDate="2026-12-29",
                      splits={},rows={t:dict(sample=83,n=[1],shares=[50]) for t in studies["briefs"]})
        return dict(issuerStudies=studies,fundActivity=dict(activity,panelRef=ev.fund_stamp(activity)))

    def test_program_projects_only_current_decision_answers_and_keeps_the_original_panel(self):
        doc,studies=self.decision_study()
        panels=self.decision_panels(doc,studies)
        original=deepcopy(panels)
        def display():
            payload=scout.p.bind_program("/*publication-index*/null",doc,panels=panels)
            self.assertNotIn("basisRef",payload)
            result=json.loads(payload)["issuerStudies"]
            self.assertEqual(result["decisionTests"].keys(),result["briefs"].keys())
            return result["decisionTests"]
        with self.pin_study(studies):
            current=display()
            self.assertEqual(set(current),{"INTU","ABC"})
            doc["stockCalls"]["INTU"]=dict(studies["stockCalls"]["INTU"],rating="Skip")
            self.assertEqual(display(),{"ABC":current["ABC"]})
            doc["stockCalls"]["ABC"]=stock_call("ABC")
            self.assertEqual(display(),{})
            self.assertEqual(panels,original)

    def rating_study(self):
        # One individual case, one scheduled case and one unresolved profile.
        doc,studies=self.decision_study()
        studies["profiles"]["INTU"]["asOf"]=studies["asOf"]
        studies["asOf"]="2026-12-28"
        call=dict(studies["stockCalls"]["INTU"],ticker="XYZ")
        doc["stockCalls"]["XYZ"]=call
        doc["universe"]=dict(doc["universe"],XYZ={})
        note=dict(studies["explanations"]["INTU"],ticker="XYZ",decisionRef=ev.forecast_key("XYZ",call))
        brief=dict(studies["briefs"]["INTU"],caseRef=ev.forecast_key("XYZ",note))
        studies["explanations"]["XYZ"]=note
        studies["briefs"]["XYZ"]=brief
        studies["fundScope"]["XYZ"]=dict(studies["fundScope"]["INTU"])
        studies["decisionTests"]["XYZ"]=dict(basisRef=ev.forecast_key("XYZ",[note,brief]),view="model",driver=0,
            expectation="The model assumes stable renewal rates.",evidence="Most contracts were renewed.",
            signal="Look for longer terms.",limit="Shorter contracts reduce visibility.",
            payoff="A renewal cycle can take a year.")
        studies["ratingReviews"]={}
        for t,note in studies["explanations"].items():
            brief=studies["briefs"][t]
            ref=ev.forecast_key(t,[note,brief,studies["decisionTests"][t]])
            original=studies["stockCalls"].get(t) or studies["profiles"].get(t,{}).get("conditionalRating") or {}
            day=original.get("priceDate",original.get("referenceDate",note["asOf"]))
            studies["ratingReviews"][t]=dict(reviewRef=ref,asOf=studies["asOf"],priceDate=day,previous=note["rating"],
                rating=note["rating"],reason="Retention has yet to improve.",entry=brief["entry"],risk=brief["risk"])
        studies["ratingReviews"]["XYZ"].update(asOf=call["as_of"],rating="Skip",reason="Contracts are too short.")
        return doc,studies

    def test_rating_reviews_cover_only_rated_cases_and_require_exact_signed_fields(self):
        doc,studies=self.rating_study()
        reviews=studies["ratingReviews"]
        row=reviews["INTU"]
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
            with patch.dict(row,rating="Buy"),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        # Recomputing the digest cannot authorize missing tests, gaps or invalid rows.
        prior={k:v for k,v in studies.items() if k!="decisionTests"}
        with self.pin_study(prior),self.assertRaises(ValueError):
            ev.validate_issuer_studies(doc,prior)
        for bad in (None,[],{},{"INTU":row},dict(reviews,ABC=row),dict(reviews,INTU=None)):
            with self.subTest(bad=bad),patch.dict(studies,ratingReviews=bad),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
        for field in list(row):
            with self.subTest(missing=field),patch.dict(row):
                del row[field]
                with self.pin_study(studies),self.assertRaises(ValueError):
                    ev.validate_issuer_studies(doc,studies)
        basis=[studies[key]["INTU"] for key in ("explanations","briefs","decisionTests")]
        for edit in (dict(previous="Buy"),dict(rating="Sell"),dict(rating=[]),dict(price=75),
                     dict(priceDate="2027-01-01"),dict(priceDate=None),
                     dict(asOf="2026-12-26"),dict(asOf="2026-12-29"),dict(asOf="20261228"),dict(asOf=None),
                     dict(reviewRef=ev.forecast_key("XYZ",basis)),dict(reviewRef=ev.forecast_key("INTU",basis[:2])),
                     dict(reviewRef=reviews["XYZ"]["reviewRef"])):
            with self.subTest(edit=edit),patch.dict(row,edit),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)

    def test_dated_observation_requires_exact_reviewed_source_and_earlier_evidence(self):
        d,study=self.rating_study()
        row=study["ratingReviews"]["XYZ"]
        url="https://outside.example/economics"
        approved=int.from_bytes(hashlib.sha256(url.encode()).digest(),"big")
        text="A competing supplier reported shorter delivery times."
        observed=dict(asOf=study["explanations"]["XYZ"]["asOf"],source=url,text=text,publisher="A supplier")
        with patch.object(guard,"_RATING_LINKS",{approved}),patch.dict(row,observed=observed):
            ev._rating_reviews(study)
            self.assertIn(url,guard._rating_pages(study))
            for value in (study,dict(issuerStudies=study)):
                guard.inspect("snapshot.json",ev.encode(value))
            guard.inspect("app.js",ev.encode(dict(source=url)))
            # No permission to collect other links or reuse the exception as a news feed.
            self.assertFalse(guard.research_link(url))
            self.assertFalse(ev.link_ok(url))
            for file,payload in (("snapshot.json",dict(source=url)),("reports.json",study),
                                 ("index.html",dict(source=url)),("styles.css",dict(source=url)),
                                 ("app.js",dict(source=url+"-elsewhere"))):
                with self.subTest(file=file),self.assertRaises(guard.Blocked):
                    guard.inspect(file,ev.encode(payload))
            for edit in (dict(asOf="2026-12-31"),dict(source=url+"/other"),dict(source=""),
                         dict(source=None),dict(publisher="Source <test>"),dict(publisher=""),
                         dict(publisher=None),dict(text="Buy now"),dict(odds=0.8)):
                with self.subTest(edit=edit),patch.dict(observed,edit),self.assertRaises(ValueError):
                    ev._rating_reviews(study)

    def test_rating_review_prose_keeps_operating_evidence_and_excludes_private_material(self):
        doc,studies=self.rating_study()
        row=studies["ratingReviews"]["INTU"]
        with patch.dict(row,rating="Buy",reason="Watch orders",entry="Revenue rose 12% to $2 billion.",risk="x"*220):
            ev._rating_reviews(studies)
        for field in ("reason","entry","risk"):
            for text in (None,[],False,"x"*11,"x"*221," Padded sentence.","Two\nshort lines.","A hidden\u200b space.",
                         "A hidden\u034f mark.","A hidden\u202e command.","A hidden\ufe0f symbol.","<b>Trades now.</b>",
                         "A [link](hidden) here.","**Strong** emphasis.","Plain *emphasis*.","# Heading text",
                         "The close was $42.","The reference was $55.",
                         "Shares changed hands at $83.","The upside is −8%.","Our upside was 10%.","Returns were 8%.","The stock returned 12%.",
                         "A 15% gain on shares.","Buy up to $88.","The expected return is 7%.",
                         "See www.sec.gov for details.","The private research shows more.","Worker estimate included."):
                with self.subTest(field=field,text=text),patch.dict(row,{field:text}),self.assertRaises(ValueError):
                    ev._rating_reviews(studies)
        with patch.dict(row,reason="Read /"+"tmp/"+"record here."),self.pin_study(studies),self.assertRaises(guard.Blocked):
            ev.validate_issuer_studies(doc,studies)

    def test_rating_reviews_require_the_original_basis_even_after_supersession(self):
        doc,studies=self.rating_study()
        doc["stockCalls"]["XYZ"]["rating"]="Buy"
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        for key,edit in (("explanations",dict(check="Check more contract terms.")),
                         ("briefs",dict(entry="Check renewal volume first.")),
                         ("decisionTests",dict(signal="Check the next renewal cycle.")),
                         ("ratingReviews",dict(previous="Buy")),("ratingReviews",dict(extra=True))):
            changed=deepcopy(studies)
            changed[key]["XYZ"].update(edit)
            note,brief,tests=(changed[k]["XYZ"] for k in ("explanations","briefs","decisionTests"))
            brief["caseRef"]=ev.forecast_key("XYZ",note)
            tests["basisRef"]=ev.forecast_key("XYZ",[note,brief])
            # All earlier links are valid. Only the reassessment is stale.
            with self.subTest(edit=edit),self.pin_study(changed),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,changed)
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                ev._rating_reviews(changed)

    def test_rating_review_carry_retains_history_but_projects_only_current_cases(self):
        doc,studies=self.rating_study()
        panels=self.decision_panels(doc,studies)
        original=deepcopy(panels)
        def display():
            carried=scout.carry_panels(doc)
            self.assertEqual(carried,original)
            payload=scout.p.bind_program("/*publication-index*/null",doc,panels=carried)
            self.assertNotIn("reviewRef",payload)
            shown=json.loads(payload)["issuerStudies"]
            self.assertEqual(shown["ratingReviews"].keys(),shown["explanations"].keys())
            self.assertEqual(shown["stockCalls"],studies["stockCalls"])
            self.assertEqual(shown["decisionTests"]["ABC"]["view"],"gap")
            self.assertNotIn("ABC",shown["ratingReviews"])
            return shown
        with self.pin_study(studies),patch.object(scout,"read",return_value=dict(panels,resetAt=doc["resetAt"])):
            shown=display()
            current=shown["ratingReviews"]
            self.assertEqual(current,{t:{k:v for k,v in row.items() if k!="reviewRef"}
                                     for t,row in studies["ratingReviews"].items()})
            self.assertEqual(shown["explanations"]["XYZ"]["rating"],"Watch")
            self.assertEqual(current["XYZ"]["rating"],"Skip")
            for field in ("explanations","briefs","decisionTests"):
                with self.subTest(hidden=field),patch.dict(shown[field]):
                    del shown[field]["XYZ"]
                    visible=ev.visible_rating_reviews(studies,shown["explanations"],shown["briefs"],shown["decisionTests"])
                    self.assertEqual(visible,{"INTU":current["INTU"]})
            call=doc["stockCalls"]["XYZ"]
            for edit in (dict(rating="Skip"),dict(low=72),dict(methods=list(reversed(call["methods"])))):
                with self.subTest(edit=edit),patch.dict(call,edit):
                    self.assertEqual(display()["ratingReviews"],{"INTU":current["INTU"]})
            with patch.dict(doc["stockCalls"]):
                del doc["stockCalls"]["XYZ"]
                self.assertEqual(display()["ratingReviews"],{"INTU":current["INTU"]})
            with patch.dict(doc["stockCalls"],INTU=dict(studies["stockCalls"]["INTU"],rating="Buy")):
                self.assertEqual(display()["ratingReviews"],{"XYZ":current["XYZ"]})
            self.assertEqual(scout.carry_panels(dict(doc,resetAt="2026-12-29T00:00:00Z")),{})
            self.assertEqual(panels,original)

    def test_same_day_reprice_drops_only_the_obsolete_explanation(self):
        doc,studies=self.issuer_study()
        original=studies["stockCalls"]["INTU"]
        second=dict(original,ticker="ABC")
        notes={t:dict(ticker=t,decisionRef=ev.forecast_key(t,call))
               for t,call in (("ABC",second),("INTU",original))}
        studies["explanations"]=notes
        doc["stockCalls"]={"ABC":second}
        self.assertEqual(set(ev.visible_forecasts(doc,studies)),{"ABC","INTU"})
        for replacement in ({},{"ABC":dict(second,low=72)},{"ABC":dict(second,methods=[])}):
            doc["stockCalls"]=replacement
            self.assertEqual(ev.visible_forecasts(doc,studies),{"INTU":{"ticker":"INTU"}})
        self.assertIn("decisionRef",notes["ABC"])


    def test_sandisk_investor_deck_is_pinned_to_the_reviewed_page(self):
        studies=scout.read(scout.ROOT/"snapshot.json").get("issuerStudies",{})
        if not studies:
            return
        call=studies["stockCalls"]["SNDK"]
        url,=[u for u in call["sources"] if u.endswith("#page=11")]
        self.assertTrue(guard.research_link(url))
        ev._validate_call_fields({"SNDK":call})
        for other in (url[:-1]+"2",url+"0",url.replace("sandisk","example"),url+"?x=1"):
            self.assertFalse(guard.research_link(other))
            changed=dict(call,sources=[other if u==url else u for u in call["sources"]])
            with self.assertRaises(ValueError):
                ev._validate_call_fields({"SNDK":changed})

    def test_citrini_evidence_does_not_authorize_other_addresses(self):
        studies=scout.read(scout.ROOT/"snapshot.json").get("issuerStudies",{})
        if not studies:
            return
        refs={s["url"] for s in studies["profiles"]["EBAY"]["sources"]}
        for t in ("ELF","V","HPQ","VRTX","NXST"):
            refs.update(studies["stockCalls"][t]["sources"])
        pinned=[u for u in refs if guard.research_link(u)]
        self.assertGreaterEqual(len(pinned),8)
        for url in pinned:
            for name in ("snapshot.json","app.js"):
                guard.inspect(name,ev.encode([url]))
                for suffix in ("?extra=1","#extra","/other"):
                    other=url+suffix
                    self.assertFalse(guard.research_link(other))
                    if guard.urlsplit(url).hostname not in guard.HOSTS:
                        with self.subTest(url=url,name=name),self.assertRaises(guard.Blocked):
                            guard.inspect(name,ev.encode([other]))

    def test_only_reviewed_dart_address_is_eligible(self):
        url="https:"+"//dart.fss.or.kr/dsaf001/main.do?rcpNo=20261224800001"
        for name in ("app.js","snapshot.json"):
            guard.inspect(name,ev.encode([url]))
            for changed in (url+"1",url+"&x=1",url.replace("dart.","other."),url+"#extra"):
                with self.subTest(changed=changed,name=name),self.assertRaises(guard.Blocked):
                    guard.inspect(name,ev.encode([changed]))

    def test_earlier_dates_require_both_fields_and_the_listing_calendar(self):
        dates=dict(referenceDate="2026-12-23",latestSession="2026-12-24")
        for ticker,currency in (("INTU","USD"),("ABC.TO","CAD"),("ABC.V","CAD")):
            call=dict(stock_call(ticker),currency=currency,**dates)
            ev._validate_call_fields({ticker:call})
            for field in dates:
                with self.subTest(field=field),self.assertRaises(ValueError):
                    ev._validate_call_fields({ticker:{k:v for k,v in call.items() if k!=field}})
            for edit in (dict(latestSession="2026-12-23",referenceDate="2026-12-22"),
                         dict(latestSession="2026-12-25"),dict(latestSession="2026-12-28"),
                         dict(referenceDate="2026-12-24"),dict(referenceDate="2026-12-28"),
                         dict(referenceDate="20261223"),dict(referenceDate=None),
                         dict(currency="TWD"),dict(close=1),dict(extra=True)):
                with self.subTest(ticker=ticker,edit=edit),self.assertRaises(ValueError):
                    ev._validate_call_fields({ticker:dict(call,**edit)})
        # December 28 was a Canadian holiday. Count sessions across both holiday weekends.
        day=ev._statement_day("2027-01-05")
        for ticker,oldest in (("INTU","2026-12-28"),("ABC.TO","2026-12-24")):
            pair=dict(referenceDate=oldest,latestSession=day.isoformat())
            ev._price_reference(ticker,pair,day)
            for earlier in ("2026-12-23","2026-12-27","2027-01-01"):
                with self.subTest(ticker=ticker,earlier=earlier),self.assertRaises(ValueError):
                    ev._price_reference(ticker,dict(pair,referenceDate=earlier),day)
        with self.assertRaises(ValueError):
            ev._price_reference("ABC.TO",dict(referenceDate="2026-12-28",latestSession=day.isoformat()),day)

    def test_early_close_day_has_preclose_and_after_close_research(self):
        day=ev._statement_day("2026-12-24")
        for latest,earlier in (("2026-12-23","2026-12-22"),("2026-12-24","2026-12-23")):
            ev._price_reference("INTU",dict(referenceDate=earlier,latestSession=latest),day)
        with self.assertRaises(ValueError):
            ev._price_reference("INTU",dict(referenceDate="2026-12-21",latestSession="2026-12-22"),day)

    def test_profiles_and_calls_must_agree_on_review_path_and_price_dates(self):
        doc,studies=self.issuer_study()
        dates=dict(referenceDate="2026-12-22",latestSession="2026-12-24")
        checks=dict(ev.STOCK_CHECKS,anonymous=False,recognition="identified_excluded")
        studies["profiles"]["INTU"].update(reviewPath="identified_excluded",priceReference=dates)
        studies["stockCalls"]["INTU"].update(checks=checks,**dates)
        frozen,events,log=ev.freeze(doc)
        with self.pin_study(studies):
            self.assertEqual(ev.replay(dict(frozen,issuerStudies=studies),events,log),doc)
        for edit in ("missing path","ordinary checks","missing dates","ordinary close","different date"):
            bad=deepcopy(studies)
            profile=bad["profiles"]["INTU"]
            call=bad["stockCalls"]["INTU"]
            if edit=="missing path":del profile["reviewPath"]
            if edit=="ordinary checks":call["checks"]=dict(ev.STOCK_CHECKS)
            if edit=="missing dates":del profile["priceReference"]
            if edit=="ordinary close":
                for key in dates:del call[key]
            if edit=="different date":profile["priceReference"]["referenceDate"]="2026-12-23"
            with self.subTest(edit=edit),self.pin_study(bad),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,bad)

    def test_active_scope_is_by_listing_even_without_a_rating(self):
        doc,studies=self.issuer_study()
        def check(t,v,code,stage):
            row=dict(ticker=t,stage=stage,venue=v,symbol=code,documents={})
            with patch.dict(studies["profiles"],{t:row}),self.pin_study(studies):
                ev.validate_issuer_studies(doc,studies)
        for stage in ("pending","candidate"):
            for t,v,code in (("ASX","NYSE","ASX"),("SKHY","NASDAQ","SKHY"),
                             ("S.TO","TSX","S"),("ABC.V","TSXV","ABC"),
                             ("2330.TW","TWSE","2330"),("8299.TWO","TPEx","8299"),
                             ("SEB","AMEX","SEB"),("BRK.B","NYSE","BRK.B")):
                check(t,v,code,stage)
            for t,v,code in (("RI.PA","EURONEXT","RI"),("MAY.AX","ASX","MAY"),
                             ("ABC","ASX","ABC"),("ABC","OTC","ABC"),("ABC","","ABC"),
                             ("S.TO","NYSE","S"),("S.TO","TSX","S.TO"),("S.V","TSX","S"),
                             ("ABC.L","NYSE","ABC.L"),("ABC.TW","TWSE","ABC"),
                             ("2330.TW","TPEX","2330"),("2330.TW","TWSE","2331"),
                             ("ABC","NYSE","XYZ"),("RI.PA","NYSE","RI.PA")):
                with self.subTest(t=t,stage=stage,v=v,code=code),self.assertRaises(ValueError):
                    check(t,v,code,stage)
        for t in ("01810.HK","AUTO.L","REA.AX","042700.KS","OVH.PA","688008.SH"):
            with self.subTest(t=t),self.assertRaises(ValueError):
                ev._listing_market(t)

    def test_verified_study_must_match_the_listings_currency(self):
        doc,studies=self.issuer_study()
        base=studies["profiles"].pop("INTU")
        call=studies["stockCalls"].pop("INTU")
        studies["financialMetrics"]={}
        for t,v,code,unit in (("ABC.TO","TSX","ABC","CAD"),("ABC.V","TSXV","ABC","CAD"),
                              ("8299.TWO","TPEX","8299","TWD")):
            studies["profiles"]={t:dict(base,ticker=t,venue=v,symbol=code)}
            studies["stockCalls"]={t:dict(call,ticker=t,currency=unit)}
            with self.pin_study(studies):
                ev.validate_issuer_studies(doc,studies)
            with patch.dict(studies["stockCalls"][t],currency="USD"),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)

    def test_unrated_profile_accepts_only_the_public_explanations(self):
        doc,studies=self.issuer_study()
        pending=dict(ticker="ABC",venue="NYSE",symbol="ABC",stage="pending",documents={})
        studies["profiles"]["ABC"]=pending
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        dates=dict(referenceDate="2026-12-23",latestSession="2026-12-24")
        pending.update(reviewPath="identified_excluded",priceReference=dates,
                       workingCase=dict(assumption="Renewals are stable.",effect="Fewer replacement sales."),
                       periodReview=dict(heading="Comparable quarters",detail="Reported sales rose."))
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        edits=[dict(reviewPath=None),dict(reviewPath="unrecognized"),dict(unknown="Hidden"),
               dict(priceReference=None),dict(priceReference=dict(dates,price=1)),
               dict(priceReference=dict(dates,referenceDate="2026-12-25")),
               dict(priceReference=dict(latestSession=dates["latestSession"]))]
        for key in ("workingCase","periodReview"):
            obj=pending[key]
            edits.extend(({key:None},{key:dict(obj,raw="Other")},{key:{}}))
            for field in obj:
                for bad in ("", "   ", False, "Long "*111, "See https://www.sec.gov/Archives/one",
                            "See www.sec.gov", ["Unexpected"]):
                    edits.append({key:dict(obj,**{field:bad})})
        for change in edits:
            with self.subTest(edit=change),patch.dict(pending,change),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)

    def test_issuer_studies_use_the_same_release_checks_without_changing_the_scan(self):
        doc,studies=self.issuer_study()
        frozen,events,log=ev.freeze(doc)
        snap=dict(frozen,issuerStudies=studies)
        with self.pin_study(studies):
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
                (("profiles","INTU","stage"),"pending"),(("financialMetrics","OTHER"),{}),
                (("profiles","INTU","asOf"),"2026-12-28"),(("profiles","INTU","asOf"),"2026-12-26"),
                (("profiles","INTU","asOf"),"20261227"),(("profiles","INTU","asOf"),None),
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
            with self.subTest(path=path),self.pin_study(bad),self.assertRaises(ValueError):
                scout.p.public_panels(doc,{"issuerStudies":bad})

    def test_study_individual_dates_and_optional_metrics(self):
        doc,studies=self.issuer_study()
        profile=studies["profiles"]["INTU"]
        profile["asOf"]=studies["stockCalls"]["INTU"]["as_of"]="2026-12-26"
        local=deepcopy(profile)
        local.update(ticker="2330.TW",venue="TWSE",symbol="2330",asOf="2026-12-27",cik=1046179)
        for ref in local["documents"].values():
            ref["url"]=ref["url"].replace("/data/"+str(profile["cik"])+"/","/data/1046179/")
        studies["profiles"]["2330.TW"]=local
        studies["stockCalls"]["2330.TW"]=dict(stock_call("2330.TW"),as_of=local["asOf"],currency="TWD",
            sources=[local["documents"][k]["url"] for k in ("annual","quarter_latest")])
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
            with self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,dict(studies,financialMetrics={}))
        no_panels=dict(studies,financialMetrics={})
        with self.pin_study(no_panels):
            ev.validate_issuer_studies(doc,no_panels)

        # Re-approving the batch does not move individual cutoffs or excuse missing evidence.
        for path,value in [
                (("financialMetrics","INTU","cutoff"),"2026-12-26"),
                (("financialMetrics","2330.TW"),dict(studies["financialMetrics"]["INTU"],cik=1046179)),
                (("profiles","INTU","documents","quarter_latest","date"),"2026-12-27"),
                (("profiles","2330.TW","symbol"),"2331"),
                (("profiles","2330.TW","venue"),"NASDAQ"),
                (("profiles","2330.TW","documents","quarter_previous"),None),
                (("profiles","2330.TW","documents","annual","url"),profile["documents"]["annual"]["url"]),
                (("stockCalls","2330.TW","currency"),"USD"),
                (("stockCalls","2330.TW","sources"),stock_call("INTU")["sources"]),
                (("stockCalls","2330.TW","checks","anonymous"),False)]:
            bad=deepcopy(studies)
            row=bad
            for k in path[:-1]:row=row[k]
            row[path[-1]]=value
            with self.subTest(path=path),self.pin_study(bad),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,bad)

    def test_agent_accessions_require_the_exact_approved_study_filings(self):
        doc,studies=self.issuer_study()
        refs=studies["profiles"]["INTU"]["documents"]
        metrics=studies["financialMetrics"]
        row=metrics["INTU"]
        prefix=f"{row['cik']:010d}"
        agent="0001628280"
        self.assertNotEqual(prefix,agent)
        for ref in refs.values():
            ref["url"]=ref["url"].replace("/"+prefix+"26","/"+agent+"26")
        studies["stockCalls"]["INTU"]["sources"]=[refs[k]["url"] for k in ("annual","quarter_latest")]
        for group in ("annual","quarter","ttm","balance"):
            for fact in row[group]["metrics"].values():
                for part in [fact,*fact["components"]]:
                    part["accession"]=part["accession"].replace(prefix,agent)
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        # Even identical public references in a routine scan do not authorize a different prefix.
        issuer=doc["reviewLoop"]["materials"]["rows"]["INTU"]
        with patch.dict(issuer,analyst=refs),self.assertRaises(ValueError):
            ev.validate_financial_metrics(doc,metrics)
        current=refs["quarter_latest"]
        filing=current["url"]
        prior=row["ttm"]["metrics"]["revenue"]["components"][2]
        debt=row["balance"]["metrics"]["long_term_debt"]
        for target,field,value in [
                (current,"url",filing.replace("/data/"+str(row["cik"])+"/","/data/123/")),
                (current,"url",filing.replace("www.sec.gov","example.org")),
                (current,"url",filing.replace(agent+"26",agent+"25")),
                (current,"url",filing.replace("26000002","26000009")),
                (current,"date","2026-11-22"),
                (current,"period","2026-11-01"),
                (debt,"accession",agent+"-26-000999"),
                (prior,"accession",agent+"-26-000999"),
                (prior,"filed","2026-11-22"),
                (prior,"form","10-K")]:
            with self.subTest(field=field,value=value),patch.dict(target,{field:value}),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)

    def test_study_quarter_four_must_match_year_and_previous_quarter(self):
        doc,studies=self.issuer_study()
        refs=studies["profiles"]["INTU"]["documents"]
        row=studies["financialMetrics"]["INTU"]
        refs["quarter_latest"].update(period="2026-07-31",date="2026-08-31")
        refs["quarter_previous"].update(period="2026-04-30",date="2026-05-30")
        row["ttm"]=deepcopy(row["annual"])
        row["balance"]=dict(period="2026-07-31",metrics={})
        annual=row["annual"]["metrics"]["revenue"]
        quarter=dict(annual,amount="110",start="2026-05-01")
        row["quarter"]=dict(period="2026-07-31",metrics=dict(revenue=quarter))
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        year={k:v for k,v in annual.items() if k!="components"}
        ytd=dict(year,amount="290",end="2026-04-30",form="10-Q",filed="2026-05-30",
                 accession=f"{row['cik']:010d}-26-000003")
        quarter["components"]=[dict(year,operation="add"),dict(ytd,operation="subtract")]
        with self.pin_study(studies):
            ev.validate_issuer_studies(doc,studies)
        for target,key,value in [
                (refs["quarter_latest"],"url",refs["annual"]["url"]),
                (refs["quarter_previous"],"period","2026-05-01"),
                (quarter["components"][1],"accession",f"{row['cik']:010d}-26-000009"),
                (quarter,"amount","120")]:
            original=target[key]
            target[key]=value
            with self.subTest(key=key),self.pin_study(studies),self.assertRaises(ValueError):
                ev.validate_issuer_studies(doc,studies)
            target[key]=original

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
