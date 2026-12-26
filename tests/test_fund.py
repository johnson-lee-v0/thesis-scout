"""No network, identities and economic checks for the active book."""
import copy
from datetime import timedelta
import unittest
import guard
import scout
from engine import evidence as ev, fund


class ResearchBook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=ev.replay(*(scout.read(ev.ROOT/f) for f in ev.PUBLIC))
        cls.cases=cls.doc["fund"]["cases"]
        cls.future=dict(cls.doc,asOf=(ev.when(cls.doc["asOf"])+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def test_concern_tags_match_reviewed_universe(self):
        import json
        script=(ev.ROOT/"web/app.js").read_text()
        labels=json.JSONDecoder().raw_decode(script.split("const concernLabels=",1)[1])[0]
        coverage=self.doc["fund"]["coverage"]
        for t in set(self.cases)|set(coverage["picks"]):
            symbol=self.cases.get(t,{}).get("symbol","")
            call=coverage["rows"].get(t) or (self.doc["outlooks"]["taiwan50"]["decisions"][symbol[:4]]
                if symbol.endswith(".TW") else self.doc["decisions"][t])
            if call["decision"] in ("Watch","Skip"):
                self.assertTrue(4<=len(labels[t])<=42,t)
        self.assertIn('id="belief-updates"',(ev.ROOT/"web/index.html").read_text())
        self.assertIn("r.event>r.original.date",script)

    def test_research_comparisons(self):
        import json
        script=(ev.ROOT/"web/app.js").read_text()
        def section(name):
            return json.JSONDecoder().raw_decode(script.split("const "+name+"=",1)[1])[0]
        views, forecasts, reasons=map(section,("commentary","guidanceCases","decisionContext"))
        coverage=self.doc["fund"]["coverage"]
        self.assertEqual(set(views),set(self.cases)|set(coverage["picks"])|{"CRWV","ORCL"})
        self.assertTrue(set(forecasts)<=set(views))
        self.assertTrue(set(reasons)<=set(views))
        for t,r in views.items():
            self.assertTrue(r["basis"] and len(r["angle"])>90,t)
            self.assertIn(r["kind"],("Guidance","Reported","Scenario"))
            self.assertTrue(r["date"]<="2026-12-25",t)
            self.assertTrue(r.get("source") or r.get("ref"),t)
        for t,r in forecasts.items():
            self.assertTrue(all(r[k] for k in ("metric","benchmark","view","bridge","fail","date")),t)
            self.assertTrue(r.get("source") or r.get("ref"),t)
        self.assertIn("13.5%",forecasts["INTU"]["benchmark"])
        self.assertIn("$48 million",forecasts["INTU"]["bridge"])
        self.assertIn("$39.1 billion",forecasts["AVGO"]["bridge"])
        self.assertIn("Never label a guidance difference",scout.prompt("reconcile",{},self.doc["asOf"]))

    def test_published_views_in_reconciliation_only(self):
        import json
        early=dict(self.doc,asOf="2026-12-26T03:30:00Z")
        self.assertEqual(scout.published_views(early),{})
        later=dict(self.doc,asOf="2026-12-26T06:00:00Z")
        views=scout.published_views(later)
        self.assertEqual(len(views),195)
        self.assertNotIn("ORCL",views)
        self.assertNotIn("CRWV",views)
        plan={"candidates":{"INTU":{"reports":[]}}}
        dummy={"INTU":{}}
        packets=scout.packets(later,self.doc,plan,dummy,dummy)
        self.assertIn("13.5%",packets["INTU"]["publishedView"]["comparison"]["benchmark"])
        for role in ("analyst","challenger"):
            sample=dict(name="Intuit",claim="Customers keep processing invoices",publishedView=views["INTU"])
            prompt=scout.prompt(role,{"INTU":sample},later["asOf"])
            self.assertNotIn("publishedView",json.loads(prompt.splitlines()[-1])["cases"]["INTU"])

    def test_agent_security_research_is_separate(self):
        import json
        script=(ev.ROOT/"web/app.js").read_text()
        study=json.JSONDecoder().raw_decode(script.split("const cyberStudy=",1)[1])[0]
        rows={**study["cases"],**study["related"]}
        self.assertEqual(len(rows),10)
        self.assertEqual(set(study["cases"]),{"RBRK","OKTA","SAIL","NTSK","PANW"})
        for t,row in rows.items():
            decision=row.get("initial") or self.doc["decisions"][t]
            self.assertIn(decision["decision"],{"Buy","Watch","Skip"})
            self.assertTrue(decision["next"] and row["risk"] and row["claim"] and row["test"] and row["links"])
            if t in study["cases"]:
                self.assertEqual(len(row["filings"]),5)
                self.assertTrue(row["challenge"] and row["confidence"])
        self.assertEqual([round(sum(x[2]),2) for x in study["funds"]],[17.35,11.97,10.08,20.52])
        views=scout.published_views(dict(self.doc,asOf="2026-12-26T05:00:00Z"))
        self.assertEqual({t for t,v in views.items() if 'agentSecurity' in v},{"PANW","CRWD"})
        self.assertEqual(views["PANW"]["agentSecurity"]["test"],rows["PANW"]["test"])
        self.assertNotIn("RBRK",views)
        self.assertFalse(scout.published_views(dict(self.doc,asOf="2026-12-26T04:59:59Z")))
        for role in ("analyst","challenger"):
            sample={"name":"Palo Alto Networks","claim":"Buyers expand","publishedView":views["PANW"]}
            self.assertNotIn(rows["PANW"]["claim"],scout.prompt(role,{"PANW":sample},self.doc["asOf"]))
        probe=next(url for row in rows.values() for _,url in row["links"]
                   if int.from_bytes(guard.hashlib.sha256(url.encode()).digest(),"big") in guard._STUDY_LINKS)
        guard.inspect("web/app.js",probe.encode())
        with self.assertRaises(guard.Blocked):
            guard.inspect("web/app.js",(probe+"1").encode())

    def test_agent_security_sensitivities(self):
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("Interactive study needs Node")
        script=(ev.ROOT/"web/app.js").read_text()
        data=script[script.index("  const cyberStudy="):script.index("  const commentaryDate=")]
        helpers=script[script.index("  function cyberCapacity("):script.index("  function cyberLinks(")]
        helpers+=script[script.index("  function cyberQuote("):script.index("  function cyberListRow(")]
        helpers+=script[script.index("  function money(value,"):script.index("  function note(heading,")]
        import json
        decisions={t:self.doc["decisions"][t] for t in ["SAIL","OKTA","ZS","NTSK","PANW","CRWD","V","MA","NET"]}
        helpers+='const decisions='+json.dumps(decisions)+';'
        checks="""
const assert=require('node:assert/strict');
assert.equal(cyberCapacity(10000,60000,5).pack,0);
assert.equal(cyberCapacity(10000,60001,5).pack,15000);
assert.equal(cyberCapacity(10000,65000,5).pack,15000);
assert.equal(cyberCapacity(10000,65001,5).pack,20000);
assert.equal(cyberCapacity(10000,24000,2).pack,0);
const vals=recoveryValues(cyberStudy.model,cyberStudy.cases.RBRK.flow[0]);
assert.deepEqual(vals.map(x=>x.perShare.toFixed(2)),['59.12','21.05','132.50','48.91']);
assert.equal(vals[0].exit.toFixed(1),'24.9');
const all={...cyberStudy.cases,...cyberStudy.related};
const quotes=Object.fromEntries(Object.entries(all).map(([t,c])=>[t,cyberQuote(t,c,decisions,cyberStudy)]));
assert.equal(Object.keys(quotes).length,10);
for(const [ticker,q] of Object.entries(quotes)){
  assert.ok(['Buy','Watch','Skip'].includes(q.call.decision));
  assert.ok(q.call.asOf);
  if(ticker!=='ZS')assert.match(q.amount,/US[$].* – US[$]/);
}
assert.equal(quotes.SAIL.amount,'US$6.04 – US$16.36');
assert.equal(quotes.RBRK.amount,'US$48.91 – US$59.12');
assert.equal(quotes.ZS.kind,'PT withheld');
assert.equal(quotes.ZS.amount,'Pending acquisition');
const r=cyberStudy.sailReview;
const renewal=sailRenewal(r.contract);
assert.equal(renewal.before.pack,0);
assert.equal(renewal.after.pack,15000);
assert.equal(renewal.after.limit,54000);
assert.equal((100*renewal.breakEven).toFixed(2),'6.67');
const view=sailForecast(r.outlook);
assert.equal(view.total.toFixed(1),'1394.8');
assert.equal(view.software.toFixed(2),'1003.83');
assert.equal(view.meanCase.toFixed(2),'998.16');
assert.equal((view.shareNeeded*100).toFixed(1),'93.2');
assert.equal((r.cash.prior+r.cash.items.reduce((a,b)=>a+b)).toFixed(1),'118.8');
for(const {refs} of r.sections)for(const key of refs)assert.ok(r.sources[key]||['terms','suites','register','quarterQA','deck','ucsf','microsoft'].includes(key));
"""
        subprocess.run(["node","-"],input=data+helpers+checks,check=True,text=True)


    def test_transcript_links_are_exact_and_static_only(self):
        import json
        script=(ev.ROOT/"web/app.js").read_text()
        forecasts=json.JSONDecoder().raw_decode(script.split("const guidanceCases=",1)[1])[0]
        for ticker in ("ADBE","DDOG"):
            link=forecasts[ticker]["source"]
            guard.inspect("web/app.js",link.encode())
            with self.assertRaises(guard.Blocked):
                guard.inspect("web/app.js",(link+"1").encode())
            with self.assertRaises(guard.Blocked):
                guard.inspect("data.json",json.dumps({"url":link}).encode())

    def test_collector_distinguishes_feed_from_selection(self):
        import shutil
        import subprocess
        node=shutil.which("node")
        if not node:
            self.skipTest("The collection inspector test uses Node")
        script=(ev.ROOT/"web/app.js").read_text()
        helper=script[script.index("  function collectionInputs("):script.index("  function inspectCollection(")]
        checks="""
const assert=require('node:assert/strict');
const doc={
  sources:[{id:'news',checkedTickers:['A'],missedTickers:['B']}],
  indexScan:{rows:[{tickers:['A','A2']}]},
  events:[{id:'one',tickers:['A','A2']},{id:'two',tickers:['A2']},{id:'one',tickers:['A']},
          {id:'three',tickers:['1234.TW']}],
  reviewLoop:{screened:['A','B','C','OLD'],new:['one'],candidates:{
    A:{reasons:['Research lead'],reports:[],filings:[]},
    B:{reasons:['Prior lead'],reports:['three'],filings:[{form:'TWSE notice'}]},
    C:{reasons:['Open review'],reports:[],filings:[]}
  }}
};
const a=collectionInputs(doc,'A','A').fields;
assert.equal(a.news_search,'Checked');
assert.deepEqual(a.report_ids,['one','two']);
assert.deepEqual(a.report_counts,{retained:2,new:1,selected:0});
const b=collectionInputs(doc,'B','1234.TW').fields;
assert.equal(b.news_search,'Missed');
assert.deepEqual(b.selected_report_ids,['three']);
assert.equal(b.filing_lead_count,1);
const c=collectionInputs(doc,'C','C').fields;
assert.equal(c.news_search,'Not listed');
assert.match(c.report_status,/no retained/i);
assert.deepEqual(c.review_reasons,['Open review']);
const absent=collectionInputs(doc,'D','D').fields;
assert.match(absent.screen_status,/absent/);
assert.equal(absent.report_counts.selected,undefined);
"""
        subprocess.run([node,"-e",helper+checks],check=True,timeout=15)

    def test_completed_history_requires_verified_intake(self):
        import shutil
        import subprocess
        node=shutil.which("node")
        if not node:
            self.skipTest("The history view test uses Node")
        script=(ev.ROOT/"web/app.js").read_text()
        helpers=script[script.index("  const operatingDocuments="):script.index("  function archivedMaterials(")]
        helpers+=script[script.index("  function intakeStatus("):script.index("  function renderSources(")]
        checks="""
const assert=require('node:assert/strict');
const publicUrl=s=>new URL(s),isDay=s=>true;
const ref={status:'cited',date:'2026-05-02',period:'2026-03-31',locator:'Item 1',
  url:'https://www.sec.gov/Archives/'};
const docs=()=>Object.fromEntries(Object.keys(operatingDocuments).map(k=>[k,ref]));
const roles={analyst:docs(),challenger:docs(),reconcile:{promise:ref,result:ref}};
roles.challenger.competitor={status:'withheld'};
const log={screened:['A'],new:[],gaps:[],pending:[],missing:[],open:{A:'earlier'},
  materials:{version:3,checks:{A:'checked'},rows:{A:roles}},
  receipt:{analyst:1,challenger:1,reconcile:1,verify:1}};
const asOf='2026-12-25T10:00:00Z';
const row={asOf,runUrl:null,newCount:0,total:1,ok:1,checked:1,issuers:1,proof:'a'.repeat(24)};
const prior={...row,asOf:'2026-12-24T10:00:00Z'};
const doc={asOf,sources:[{id:'news',status:'ok',checkedTickers:['A'],missedTickers:[]}],
  indexScan:{filingStatus:'ok'},reviewLoop:log,runs:[prior,row]};
const state=intakeStatus(doc);
assert.equal(state.complete,true);
assert.deepEqual(state.runs,[row,prior]);
assert.deepEqual(doc.runs,[prior,row]);
assert.equal(state.counts.withheld,1);
assert.equal(state.issuers.get('A').cited,19);
for(const edit of [
  d=>d.reviewLoop.materials.version=2,d=>d.reviewLoop.materials.checks.A='rejected',
  d=>d.reviewLoop.materials.checks.A='missing',d=>d.reviewLoop.gaps.push('A'),
  d=>d.reviewLoop.pending.push('A'),d=>d.reviewLoop.missing.push('A'),
  d=>d.sources[0].status='partial',d=>d.sources[0].missedTickers.push('A'),
  d=>d.indexScan.filingStatus='partial',d=>d.reviewLoop.receipt.verify=0,
  d=>delete d.reviewLoop.materials.rows.A.challenger.customer,
  d=>d.reviewLoop.materials.rows.A.analyst.call_latest={status:'invalid'},
  d=>d.reviewLoop.materials.rows.A.reconcile.promise={status:'missing'}
]){
  const copy=JSON.parse(JSON.stringify(doc));edit(copy);
  assert.deepEqual(intakeStatus(copy).runs,[prior]);
}
const legacy={asOf:prior.asOf,ok:15,total:15,newCount:0,runUrl:null};
const bad=[legacy,{...prior,checked:0},{...prior,total:0,ok:0},{...prior,proof:'bad'},
  {...prior,ok:0},{...prior,asOf:'2026-12-26T10:00:00Z'}];
assert.deepEqual(intakeStatus({...doc,runs:bad}).runs,[]);
assert.equal(intakeStatus({...doc,runs:[]}).complete,false);
const partial=intakeStatus({...doc,sources:[{id:'news',status:'partial'},{id:'pulse',status:'failed'}],
  indexScan:{filingStatus:'partial'}});
assert.match(partial.summary,/0 of 2 feeds complete · 1 partial · 1 failed · SEC index partial/);
assert.deepEqual(partial.runs,[prior]);
"""
        subprocess.run([node,"-"],input=helpers+checks,check=True,text=True,timeout=15)

    def test_retrieved_files_and_role_citations_stay_separate(self):
        import json
        import shutil
        import subprocess
        node=shutil.which("node")
        if not node:
            self.skipTest("The document inspector uses Node")
        script=(ev.ROOT/"web/app.js").read_text()
        helpers=script[script.index("  function publicUrl("):script.index("  function listLinks(")]
        helpers+=script[script.index("  const operatingDocuments="):script.index("  function archivedMaterials(")]
        helpers+=script[script.index("  const retrievalKinds="):script.index("  const issuerPortals=")]
        checks="""
const assert=require('node:assert/strict');
const stamp=s=>s,isDay=s=>typeof s==='string'&&s.length===10;
function make(tag,cls,text=''){
  return {tag,cls,text,kids:[],append(...kids){this.kids.push(...kids)},
    all(){return [this,...this.kids.flatMap(k=>k.all())]}};
}
const asOf='2026-12-26T15:30:00Z',earlier='2026-12-25T09:34:05Z';
const files=[
  ['annual','10-K'],['quarter_latest','10-Q'],['quarter_previous','Q4 results'],
  ['presentation','Issuer presentation'],['script','Prepared remarks only'],
  ['call','Third-party call transcript','Q1 2027'],['call','Third-party call transcript','Q4 2026']
].map(([kind,form,quarter],i)=>({kind,form,quarter,count:10,retrieved:asOf,
  fingerprint:'a'.repeat(24),url:'https://www.sec.gov/Archives/'+i,text:'unpublished'}));
files[3].event='2026-09-17';
files[3].retrieved='2026-12-26T12:00:00Z';
const retrieval={version:1,rows:{INTU:{files,asOf,withheld:1},ABC:{files:[],asOf}}};
const record=retrievalRecord(retrieval,'INTU'),review=documentReview({version:2,rows:{}},'INTU');
assert.equal(retrievalRecord(undefined,'INTU'),undefined);
assert.equal(retrievalRecord(retrieval,'OTHER'),undefined);
assert.equal(retrievalRecord({...retrieval,version:2},'INTU'),undefined);
assert.equal(record.files[0].text,undefined);
assert.equal(record.withheld,1);
assert.equal(retrievedDocument('ABC',record.files[3]).title,'Issuer presentation');
assert.equal(retrievedDocument('INTU',{...record.files[4],url:'https://investors.intuit.com/Q4+FY26+Earnings+Script.pdf'}).title,'Prepared remarks · Q4 FY2026');
assert.equal(retrievedDocument('INTU',{...record.files[4],url:'https://investors.intuit.com/Q1_FY2027.pdf'}).title,'Prepared remarks · Q1 FY2027');
assert.equal(retrievedDocument('INTU',{...record.files[3],event:'2026-11-19'}).title,'Issuer presentation');
assert.equal(retrievedDocument('MRVL',{...record.files[3],event:'2025-12-02'}).title,'Celestial AI acquisition presentation');
assert.ok(retrievedDocument('INTU',record.files[3]).detail.includes('Retrieved '+files[3].retrieved));
assert.equal(retrievedDocument('ABC',{...record.files[5],form:'Issuer transcript candidate'}).exchange,false);
const display=(row,cutoff,check)=>{
  const root=make('div');
  showRetrieval(root,'INTU','Intuit',row,cutoff,check,review);
  return {text:root.all().map(k=>k.text).join(' '),links:root.all().filter(k=>k.tag==='a')};
};
const panel=display(record,earlier);
assert.equal(panel.links.length,files.length);
assert.deepEqual(panel.links.map(k=>k.href).sort(),files.map(f=>f.url).sort());
for(const expected of [asOf,'Annual report','Latest quarter','Previous quarter · Q4 results','Investor Day',
  'Earnings call Q&A · Q1 FY2027','Earnings call Q&A · Q4 FY2026','excluded from Q&A',
  'independent review','Independent customer evidence','Competitor evidence','Capital allocation','withheld']){
  assert.ok(panel.text.includes(expected),expected);
}
assert.doesNotMatch(panel.text,/undefined|unpublished/);
assert.equal(review.analyst.presentation.status,'unrecorded');
assert.match(display(record,asOf,'checked').text,/source check passed/);
assert.match(display(record,asOf,'rejected').text,/verification remains open/);
assert.match(display(retrievalRecord(retrieval,'ABC'),earlier).text,/No document text was recovered/);
assert.doesNotMatch(display({...record,files:[]},earlier).text,/No document text was recovered/);
for(const [ticker,row] of Object.entries(published.rows)){
  const projected=retrievalRecord(published,ticker);
  assert.deepEqual(projected,row,ticker);
  const root=make('div');
  showRetrieval(root,ticker,ticker,projected,earlier,undefined,review);
  const nodes=root.all(),links=nodes.filter(n=>n.tag==='a');
  assert.deepEqual(links.map(k=>k.href).sort(),row.files.map(f=>new URL(f.url).href).sort(),ticker);
  assert.doesNotMatch(nodes.map(n=>n.text).join(' '),/undefined|NaN/,ticker);
}
"""
        published=self.doc.get("retrieval",{"version":1,"rows":{}})
        subprocess.run([node,"-"],input="const published="+json.dumps(published)+";"+helpers+checks,
                       check=True,text=True,timeout=15)

    def test_research_walkthrough(self):
        from html.parser import HTMLParser
        ids=[]
        class Tags(HTMLParser):
            def handle_starttag(self,tag,attrs):
                value=dict(attrs).get("id")
                if value:
                    ids.append(value)
        page=(ev.ROOT/"web/index.html").read_text()
        Tags().feed(page)
        for key in ("how","agent-tour","tour-home","tour-sources","tour-route","outcome-choices","sources","pricing"):
            self.assertEqual(ids.count(key),1,key)
        self.assertIn("blob/main/research/prompts.json",page)
        self.assertNotIn("blob/main/prompts.json",page)

    def test_universe_and_separation(self):
        self.assertEqual(len(self.cases),150)
        self.assertEqual(len(set(x["symbol"] for x in self.cases.values())),150)
        self.assertEqual(self.cases["TSM"]["symbol"],"2330.TW")
        self.assertEqual(self.cases["ASX"]["symbol"],"3711.TW")
        self.assertNotIn("GOOG",self.cases)
        self.assertIn("GOOGL",self.cases)
        self.assertIsNone(ev.quote_request(self.future,"TSM"))
        self.assertEqual(ev.listing(self.future,"TSM")["currency"],"TWD")

    def test_company_standard(self):
        book=self.doc["fund"]["coverage"]
        self.assertEqual(len(book["picks"]),46)
        self.assertEqual(book["picks"]["8299.TWO"]["side"],"Short")
        self.assertEqual(book["picks"]["YEXT"]["side"],"Study")
        self.assertNotIn("BILL",ev.roster(self.future))
        self.assertEqual(len(ev.roster(self.future)),195)
        from engine import monitor
        self.assertEqual(set(ev.roster(self.future)),monitor.FOCUS)
        self.assertEqual(set(self.cases)|set(book["picks"]),monitor.FOCUS)
        self.assertEqual({t for group in monitor.FOCUS_BATCHES.values() for t in group},monitor.FOCUS)
        self.assertTrue(all(url in monitor._ALLOWED_REQUESTS and key not in monitor.ISSUERS for key,url in monitor._requests(True)))
        self.assertEqual(set(book["rows"])-{"NBIS"},monitor.INDUSTRY_TERMS.keys())
        self.assertIn("coverageReview",ev.history(self.future,"NBIS"))
        self.assertNotIn("decision",ev.roster(self.future)["U"])
        for t in ev.roster(self.future):
            call=ev.listing(self.future,t)
            self.assertIn(call["decision"],("Buy","Watch","Skip"),t)
            self.assertTrue(call["next"].strip(),t)
        for t,r in book["rows"].items():
            original=ev.baseline(self.future,t)
            self.assertEqual(original["date"],r["asOf"])
            self.assertEqual(original["prediction"],r["claim"])
            self.assertIn(r["due"],original["test"])
        r=book["rows"]["NBIS"]
        for broken in [dict(r,why=" "),dict(r,decision="Pending"),dict(r,blind=dict(r["blind"],recognized=True)),dict(r,value=-1)]:
            with self.assertRaises(ValueError):fund.check_recommendation(broken)

    def test_evidence(self):
        for row in self.cases.values():
            self.assertIn(row["review"],("limited","verified"))
            if row["review"]=="verified":
                for k in ("date","counterDate","clue","url","challenge","counterUrl"):
                    self.assertTrue(row.get(k),row["symbol"])
            self.assertLessEqual(row["date"],self.doc["fund"]["date"])
            self.assertLessEqual(row["counterDate"],self.doc["fund"]["date"])

    def test_industry_review(self):
        f=self.doc["fund"]
        self.assertEqual([r["id"] for r in f["ideas"]["rows"]],list(range(1,28)))
        self.assertEqual([x["id"] for x in ev.history(self.doc,"GTN")["industryIdeas"]],[18,19])
        for r in f["ideas"]["rows"]:
            for k in ("url","counterUrl","url2"):
                if k in r:self.assertTrue(guard.research_link(r[k]))
        html=(ev.ROOT/"web/index.html").read_text()
        self.assertNotIn('href="#sp500"',html)
        self.assertNotIn('id="sp500"',html)
        self.assertTrue(self.doc["indexScan"]["rows"])

    def test_distinct_valuation_checks(self):
        cases=self.doc["fund"]["crosschecks"]
        self.assertEqual(set(cases),set(self.cases))
        self.assertEqual(cases["2881.TW"]["method"],"Residual income on book equity")
        self.assertEqual(cases["AEP"]["method"],"Dividend discount")
        self.assertEqual(cases["MSTR"]["method"],"Look through to bitcoin")
        for t,r in cases.items():
            call=ev.listing(self.future,t)
            if t=="INTU":continue
            values=r["values"]
            self.assertEqual(len(values),2 if call.get("band") else 0,t)
            self.assertEqual(values,sorted(values),t)
        c=cases["INTU"]
        self.assertEqual(c["normalized"],5283)
        self.assertAlmostEqual(c["loss"],506.92,places=2)
        self.assertEqual([x["value"] for x in c["scenarios"]],[237.92,331.09,468.86])
        self.assertLess(c["lending"],c["scenarios"][1]["value"])
        for p,g in zip(ev.listing(self.future,"INTU")["band"],c["required"]):
            self.assertAlmostEqual(c["core"]*(1+g)**2*fund.cash_factor(g,.10)[0],p,delta=.04)

    def test_models(self):
        for t,row in self.cases.items():
            v=row["model"]
            band=ev.listing(self.future,t).get("band")
            if not band:
                self.assertIsNone(row["risk"])
                continue
            totals=sorted([v["basis"]*v["multiple"]-v["claims"],v["second"]*v["other"]-v["claims"]])
            for a,b in zip(band,totals):self.assertLess(abs(a-b),.04,t)
            shock=row["shock"]
            if row["risk"] is not None:
                self.assertAlmostEqual(row["risk"],max(0,v["base"]*shock["factor"]*shock["exit"]-v["claims"]),delta=.006)

    def test_operating_cash(self):
        f=self.cases["INTU"]["financials"]
        self.assertEqual(f["fcf"],[987,599])
        self.assertAlmostEqual(f["incremental"],334/469,places=4)
        self.assertEqual(f["periods"],["2026-10-31","2025-10-31"])
        for t,x in self.cases.items():
            if x["symbol"].endswith(".TW"):self.assertIsNone(x["financials"])

    def test_packet(self):
        active=ev.history(self.future,"INTU")
        self.assertEqual(active["activeCase"],self.cases["INTU"])
        base=active["original"]
        self.assertEqual(base["prediction"],self.cases["INTU"]["claim"])
        self.assertIn(self.cases["INTU"]["due"],base["test"])
        self.assertTrue(all(x["reviewed"]>=self.doc["fund"]["started"] for x in active["previous"]))
        self.assertIn("Price check",ev.plan(self.future,self.doc)["candidates"]["INTU"]["reasons"])
        self.assertNotIn("activeCase",ev.roster(self.future)["INTU"])

    def test_score(self):
        r=dict(action="Monitor",judgment="Resolves",ticker="INTU",sources=["https://www.sec.gov/"],
               event="2026-12-24",publication="2026-12-24",confidence="Medium",reports=[],
               due="2027-05-01",finding="A comparable outcome was reported.",effect="Confirmed. Matched period and unit.",
               next="Inspect the following quarter.",prediction="A new claim with a fresh date.",counter="A rival could win the renewal.")
        when="2026-12-28T14:00:00Z"
        with self.assertRaises(ValueError):ev.record(self.future,r,when)
        r.update(event="2026-12-27",publication="2026-12-27")
        x=ev.record(self.future,r,when)
        self.assertEqual(len(fund.scored(self.future,"INTU",x["original"],[x])),1)
        self.assertFalse(fund.scored(self.future,"INTU",dict(x["original"],test="different"),[x]))
        self.assertIsNone(fund.outcome(dict(x,judgment="Context")))
        self.assertIn(x,scout.retain([], [x],{}))

    def test_no_implicit_change(self):
        fake=dict(self.doc,fund=copy.deepcopy(self.doc["fund"]))
        fake["fund"]["cases"]["INTU"]["claim"]="Changed"
        with self.assertRaises(ValueError):fund.validate(fake)
        raw=self.cases["INTU"]["url"]
        with self.assertRaises(guard.Blocked):guard._content(raw+"?new=unrelated",True)
