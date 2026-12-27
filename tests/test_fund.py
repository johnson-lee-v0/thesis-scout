"""Two offline research cycles and synthetic owner-cash comparisons."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import scout
from engine import evidence as ev, fund, publish


def collect(prior, stamp):
    """No network. Model a full roster with no new stories or issuer filings."""
    monitor=publish.monitor
    ids=sorted(monitor.FOCUS)
    feeds=[dict(spec,id=k,status="ok",count=0,lastSuccess=stamp)
           for k,spec in monitor.SOURCES.items()
           if k not in monitor.ISSUERS or monitor.ISSUERS[k] in ids]
    next(r for r in feeds if r["id"]=="news").update(checkedTickers=ids,missedTickers=[])
    with patch.object(monitor,"collect",return_value=dict(events=[],sources=feeds)):
        return publish.collect_generation(prior,ev.when(stamp))


def reviewed(doc, prior, note):
    """Build the public projection from independently checked fixture receipts."""
    stamp=doc["asOf"]
    plan=ev.plan(doc,prior)
    names=sorted(plan["versions"])
    def refs(keys):
        return {k:dict(status="withheld") for k in keys}
    rows={t:dict(analyst=refs(ev.BUSINESS_DOCS),challenger=refs(ev.BUSINESS_DOCS)) for t in names}
    for t in plan["candidates"]:
        rows[t]["reconcile"]=refs(ev.RESULT_DOCS)
    receipt=dict(analyst=len(names),challenger=len(names),reconcile=len(plan["candidates"]),verify=len(names)+1)
    materials=dict(version=3,rows=rows,checks=dict.fromkeys(names,"checked"))
    record=ev.record(doc,note,stamp)
    records=scout.retain([record],prior["reviewLoop"]["records"],{})
    log=ev.public_review(dict(plan,materials=materials,model=ev.MODEL,prompt=ev.digest(ev.PROMPTS),
        reviewed=stamp,screened=names,gaps=[],receipt=receipt,pending=[],records=records,open={},
        verified=1,previous=prior["asOf"],marks=ev.empty_log()["marks"],closes=dict(requested=[],rows={})))
    retrieval=dict(version=1,rows={t:dict(asOf=stamp,files=[],withheld=0) for t in names})
    result=dict(doc,reviewLoop=log,retrieval=retrieval)
    result["runs"]=ev.completed_history(result,prior)
    publish.validate(result,ev.when(stamp))
    ev.require_parent(result,prior)
    return result


class ResearchBook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed=publish.reset_seed("2026-12-26T14:00:00Z")
        cls.first=collect(cls.seed,"2026-12-26T16:00:00Z")
        cls.note=dict(action=ev.CASE_REVIEW,judgment="Context",ticker="INTU",
                      sources=["https://www.sec.gov/Archives/one","https://www.sec.gov/Archives/two"],
                      event="2026-12-20",publication="2026-12-21",confidence="Medium",reports=[],
                      due="2026-12-27",finding="Synthetic customers renewed the payroll product.",
                      effect="Higher usage may be offset by service costs.",
                      next="Measure paid renewals in the same cohort.",
                      prediction="The next cohort will renew more paid seats.",
                      counter="Temporary waivers could explain continued use.")
        cls.current=reviewed(cls.first,cls.seed,cls.note)
        cls.follow=collect(cls.current,"2026-12-27T06:00:00Z")

    def test_universe_and_separation(self):
        self.assertEqual(set(ev.roster(self.seed)),publish.monitor.FOCUS)
        self.assertFalse(self.seed["reviewLoop"]["records"])
        self.assertEqual(scout.published_views(self.first),{})
        self.assertEqual(set(scout.published_views(self.follow)),{"INTU"})
        self.assertEqual(ev.next_baselines(self.current),self.follow["baselines"])
        self.assertEqual(self.follow["baselines"]["INTU"],dict(date="2026-12-26",decision="Discovery",
                         prediction=self.note["prediction"],test=self.note["next"]))
        self.assertEqual(ev.replay(*ev.freeze(self.current)),self.current)

    def test_published_views_in_reconciliation_only(self):
        plan=ev.plan(self.follow,self.current)
        self.assertEqual(set(plan["candidates"]),{"INTU"})
        self.assertEqual(plan["candidates"]["INTU"]["reasons"],["Due"])
        before_due=dict(self.follow,asOf="2026-12-26T23:00:00Z")
        self.assertNotIn("INTU",ev.plan(before_due,self.current)["candidates"])
        ids=ev.roster(self.follow)
        row=dict(ids["INTU"],publishedView=self.follow["baselines"]["INTU"],
                 claim="Customers will increase paid usage")
        for role in ("reader","analyst","challenger"):
            prompt=scout.prompt(role,{"INTU":row},self.follow["asOf"])
            self.assertNotIn(self.note["prediction"],prompt)
            self.assertNotIn("publishedView",json.loads(prompt.splitlines()[-1])["cases"]["INTU"])
        cases={"INTU":{}}
        packet=scout.packets(self.follow,self.current,plan,cases,cases)["INTU"]
        self.assertEqual(packet["publishedView"]["test"],self.note["next"])
        self.assertEqual(packet["current"]["original"]["prediction"],self.note["prediction"])
        self.assertNotIn("activeCase",packet["current"])
        self.assertIsNone(packet["quoteRequest"])

    def test_no_implicit_change(self):
        old=self.current
        for changes in (dict(generation="other"),dict(resetAt="2026-12-25T00:00:00Z"),
                        dict(asOf=old["asOf"]),dict(baselines={}),
                        dict(baselines={"INTU":dict(self.follow["baselines"]["INTU"],test="Changed test.")})):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                ev.require_parent(dict(self.follow,**changes),old)
        with self.assertRaises(ValueError):
            ev.next_baselines(dict(old,generation="archive"))

    def test_score_requires_later_evidence_and_preserves_original(self):
        row=dict(self.note,action="Closed",judgment="Resolves",event="2026-12-27",publication="2026-12-27",
                 due="2027-05-01",
                 effect="Confirmed. Same population and number of seats.",
                 sources=["https://www.sec.gov/Archives/result"])
        for bad in (dict(event="2026-12-26"),dict(effect="No matching conclusion."),
                    dict(publication="2026-12-28"),dict(action="Price check")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                ev.record(self.follow,dict(row,**bad),self.follow["asOf"])
        closed=reviewed(self.follow,self.current,row)
        result,original=closed["reviewLoop"]["records"]
        self.assertEqual(result["original"]["test"],original["next"])
        self.assertIsNone(fund.outcome(original))
        self.assertEqual(fund.outcome(result),"Confirmed")
        self.assertNotIn("INTU",ev.next_baselines(closed))
        self.assertEqual(ev.replay(*ev.freeze(closed)),closed)

    def test_price_update_and_old_records_cannot_establish_a_test(self):
        item=self.current["reviewLoop"]["records"][0]
        for change in (dict(action="Price check"),dict(action="Monitor"),dict(action="Reopen"),
                       dict(reviewed=self.seed["asOf"])):
            log=dict(self.current["reviewLoop"],records=[dict(item,**change)])
            self.assertFalse(ev.next_baselines(dict(self.current,reviewLoop=log)))

    def test_first_thesis_requires_an_independent_case_review(self):
        source=self.note["sources"][:1]
        for change in (dict(action="Monitor"),dict(action="Reopen"),dict(action="Closed"),
                       dict(action="Reopen",sources=source),dict(sources=source),dict(sources=source*2)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                ev.record(self.first,dict(self.note,**change),self.first["asOf"])
        quote=ev.record(self.first,dict(self.note,action="Price check",sources=source),self.first["asOf"])
        self.assertIsNone(quote["original"]["date"])
        reopening=dict(self.note,action="Reopen",judgment="Challenges",event="2026-12-27",
                       publication="2026-12-27",due="2027-05-01",sources=source)
        follow=ev.record(self.follow,reopening,self.follow["asOf"])
        self.assertEqual(follow["original"]["prediction"],self.note["prediction"])

    def test_replay_rejects_an_invented_reopening_in_retained_history(self):
        row=dict(self.note,action="Monitor",event="2026-12-27",publication="2026-12-27",
                 due="2027-05-01",sources=["https://www.sec.gov/Archives/follow"])
        doc=deepcopy(reviewed(self.follow,self.current,row))
        history=doc["reviewLoop"]["records"][-1]
        history.update(action="Reopen",sources=self.note["sources"][:1])
        history["key"]=ev.review_key(history)
        with self.assertRaises(ValueError):
            ev.validate(doc)

    def test_completed_history_requires_verified_intake(self):
        doc=deepcopy(self.current)
        doc["indexScan"]["filingStatus"]="ok"
        row=ev.completed_run(doc)
        self.assertEqual(row["checked"],len(ev.roster(doc)))
        self.assertEqual(row["issuers"],row["checked"])
        for key in ("missing","pending","gaps"):
            self.assertIsNone(ev.completed_run(dict(doc,reviewLoop=dict(doc["reviewLoop"],**{key:["INTU"]}))))
        for status in ("rejected","missing"):
            blocked=deepcopy(doc)
            blocked["reviewLoop"]["materials"]["checks"]["INTU"]=status
            self.assertIsNone(ev.completed_run(blocked))
        doc["sources"][0]["status"]="partial"
        self.assertIsNone(ev.completed_run(doc))

    def test_missing_role_or_old_prompt_cannot_pass_as_current(self):
        for remove in ("analyst","challenger","reconcile"):
            changed=deepcopy(self.current)
            del changed["reviewLoop"]["materials"]["rows"]["INTU"][remove]
            with self.assertRaises(ValueError):
                ev.validate(changed)
        changed=deepcopy(self.current)
        changed["reviewLoop"]["prompt"]=ev.V3_PROMPT
        with self.assertRaises(ValueError):
            ev.validate(changed)


class OperatingCashTests(unittest.TestCase):
    def test_matched_cash_after_reinvestment(self):
        matched=dict(start="2026-07-01",priorStart="2025-07-01",priorEnd="2025-09-30",
                     revenue=[120,100],op=[26,20],earnings=[20,16],cashflow=[31,22],capex=[9,4])
        note=dict(latest=["2026-09-30",None],matched=matched)
        cash=fund.period_values(note)
        self.assertEqual(cash["periods"],["2026-09-30","2025-09-30"])
        self.assertEqual(cash["fcf"],[22,18])
        self.assertEqual(cash["conversion"],[1.1,1.125])
        self.assertEqual((cash["incremental"],cash["cashIncrement"]),(.3,.2))
        for revenue in ([100,100],[99,100],[None,100]):
            flat=fund.period_values(dict(note,matched=dict(matched,revenue=revenue)))
            self.assertIsNone(flat["incremental"])
            self.assertIsNone(flat["cashIncrement"])

    def test_annual_comparison_never_combines_an_interim_and_full_year(self):
        periods=[["2024-12-31",None,80,8,6,9,2],["2025-12-31",None,100,10,8,12,3]]
        note=dict(latest=["2026-09-30",None],annual=periods)
        self.assertEqual(fund.period_values(note)["fcf"],[9,7])
        periods[0][0]="2025-06-30"
        self.assertIsNone(fund.period_values(note))

    def test_named_and_independent_values_share_the_same_claims(self):
        call=dict(named=dict(metric="EV/EBITDA",basis=12,exit=10,claims=10,base=10),
                  blind=dict(growth=10,exit=9),band=[89,110])
        doc=dict(outlooks=dict(closing=dict(reviews={},quotes={})),notebook={},valuations={},
                 decisions=dict(DEMO=call))
        row=fund.valuation_check(doc,"DEMO","DEMO")
        self.assertEqual(row["basis"]*row["multiple"]-row["claims"],110)
        self.assertEqual(row["second"]*row["other"]-row["claims"],89)
        call["band"]=[99,120]
        with self.assertRaises(ValueError):
            fund.valuation_check(doc,"DEMO","DEMO")

    def test_cash_factor_has_an_explicit_horizon_and_terminal_limit(self):
        value,tail=fund.cash_factor(.025,.10)
        self.assertAlmostEqual(value,1/(.10-.025))
        self.assertTrue(0<tail<1)
        self.assertLess(fund.cash_factor(.025,.12)[0],value)
        for growth,rate in ((.1,.025),(.1,.02),(-1,.1)):
            with self.assertRaises(ValueError):
                fund.cash_factor(growth,rate)
