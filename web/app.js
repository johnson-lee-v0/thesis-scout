(() => {
  'use strict';
  const el = (tag, cls, value) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (value != null) node.textContent = String(value);
    return node;
  };
  const box = (cls,...nodes) => { const n=el('div',cls);n.append(...nodes);return n; };
  const p=(value,cls='')=>el('p',cls,value), small=v=>p(v,'small soft');
  const label=v=>el('span','label',v), tag=(v,style='')=>el('span','pill '+style,v);
  const heading=(v,level=2)=>el('h'+level,'',v);
  const link=(name,url,cls='')=>{
    const a=el('a',cls,name);
    if (url.startsWith('#')) a.href=url;
    else {
      try {
        const u=new URL(url);
        if(u.protocol!=='https:'||u.username||u.password)return el('span','',name);
        a.href=u.href;a.target='_blank';a.rel='noreferrer noopener';
      } catch {return el('span','',name);}
    }
    return a;
  };
  const fold=(title,...nodes)=>{
    const d=el('details');d.append(el('summary','',title),...nodes);return d;
  };
  const note=(title,body)=>box('note',label(title),p(body));
  const block=(title,body)=>box('',label(title),p(body));
  const chooser=(name,choices,value,change)=>{
    const select=el('select');select.setAttribute('aria-label',name);
    for(const [k,v] of choices){
      const opt=el('option','',v);opt.value=k;opt.selected=k===value;select.append(opt);
    }
    select.onchange=()=>change(select.value);return select;
  };
  const toronto=v=>new Date(v).toLocaleDateString('en-CA',{year:'numeric',month:'short',day:'numeric',timeZone:'America/Toronto'});
  const main=document.getElementById('content'), edition=document.getElementById('edition');
  const stats=(...pairs)=>box('stats',...pairs.map(([v,k])=>box('stat',el('span','',v),el('small','',k))));
  const title=(head,what,why)=>main.append(p(head,'kicker'),heading(what,1),p(why,'lead'));
  const ticker=t=>el('span','ticker',t);
  const list=(...items)=>box('chips',...items);
  const divider=()=>el('hr');
  let data,book,loop,checks,roster,latest,desk,scan,reports;
  const scanTime=v=>new Date(v).toLocaleString('en-CA',{dateStyle:'medium',timeStyle:'short',timeZone:'America/Toronto'})+' Toronto';
  const scanState=t=>scan?[scan.pending.includes(t)?'Review pending':'',scan.missing.includes(t)?'News check missed':''].filter(Boolean).join(' · '):'';
  function scanSummary(onSources=false){
    const ok=data.sources.filter(r=>r.status==='ok').length;
    const index=data.indexScan;
    return box('block',box('line',heading('Source scan · '+scanTime(data.asOf),3),
      tag(ok+' of '+data.sources.length+' feeds complete',ok===data.sources.length?'':'warn')),
      stats([reports.length,'New or changed reports'],[scan.pending.length,'Issuers pending review'],[scan.missing.length,'News checks missed']),
      box('block',list(tag('Filing index · '+index.filingStatus,index.filingStatus==='ok'?'':'warn'),
        tag('Roster check · '+index.rosterStatus,index.rosterStatus==='ok'?'':'warn'),
        onSources?small('Previous edition · '+scanTime(scan.previous)):link('Inspect sources and gaps →','#sources','small'))));
  }
  function reportRow(item){
    const source=data.sources.find(r=>r.id===item.source);
    return box('row',small(toronto(item.published)),link(item.title+' ↗',item.url),small(source?.name||item.source),
      list(...item.tickers.filter(t=>Object.hasOwn(book,t)).map(t=>link(t,'#evidence-'+t,'small'))));
  }
  function reportList(){
    const rows=box('table'),more=el('button','block small');
    const panel=box('panel',heading('New or changed reports',3),small('Publication dates can precede the scan. Each item still needs assessment.'),rows,more);
    let shown=0;
    const append=count=>{
      const next=reports.slice(shown,shown+count);
      rows.append(...next.map(reportRow));
      shown+=next.length;
      more.hidden=shown===reports.length;
      more.textContent='Show more reports · '+(reports.length-shown)+' remaining';
    };
    more.onclick=()=>append(10);
    append(4);
    return panel;
  }
  let selected='INTU',step=0,group='',query='';
  const stages=[
    ['Collector','Freeze the evidence','What was available at the cutoff?',
     'The Mac refreshes its document library and collects public filings, company releases and news once. Share classes and overlapping lists resolve to one issuer. Stories that repeat the same event are leads for a single check.',
     ['Public sources','Issuer index','Frozen inputs'],
     'The index ties issuer, reporting period, publication date and document location to a fixed cutoff. A headline can suggest where to look. It earns no credit as a document read.',
     'A changed parent, an untrusted source tree or a different library snapshot blocks reuse. An index addition creates a research candidate.',
     'universe · asOf · sources'],
    ['Reader + verifier','Check the originals','Is the evidence strong enough to start?',
     'A reader locates the annual report, two quarterly reports, a presentation, capital allocation evidence, a competitor and a customer. A separate verifier reopens the originals and checks issuer, period, dates, amendments and page or slide.',
     ['9 source slots','Retry gaps','7 required'],
     'The two live Q&As are optional after retry. An actual answer needs a transcript location or recording timestamp. Prepared remarks and replay links alone cannot establish what was said.',
     'Missing required evidence keeps that issuer pending. A claim that depends on an unheard answer stays out. Other issuers can proceed.',
     'reviewLoop.materials.checks · materials.rows'],
    ['Analyst','Map each business','Who actually makes the purchase?',
     'Starting with operating evidence, the analyst separates the businesses inside the ticker. For each one, identify the user, budget holder, recurring job, substitute, technical constraint and the change in paid use that would matter.',
     ['Buyer & constraint','Usage change','Operating test'],
     'Each business needs its own cited driver, consequence and dated way to be wrong. Distinguish product lines from reported segments. A renewal can conceal fewer seats, lower prices or reduced consumption.',
     'No price, financial model or previous opinion enters the initial forecast. Duplicate explanations, unsupported sources and invented divisions fail the check.',
     'materials.rows → analyst'],
    ['Challenger','Find the offset','What could reverse the conclusion?',
     'A fresh challenger gets the identity, reading status and isolated direction of the claim. It builds its own business map. It can flag a missing division, a cheaper substitute or a gain in one product that takes demand from another.',
     ['Isolated claim','Rival explanation','Falsifier'],
     'Both maps are retained separately. A disagreement triggers a check of the original source. The analyst can revise the operating view on credible evidence before the financial comparison.',
     'Every operating review includes an independent challenge. A weak objection earns no automatic veto. Unsupported comparisons stay marked as gaps.',
     'materials.rows → challenger'],
    ['Reconciler','Rebuild the total','Can one division move the whole company?',
     'Reconcile the two maps to the filing. A product may span several geographies. Assign each mapped name once and use each reported amount once. Group products when the company discloses only their combined result.',
     ['Segment values','Adjustments','Group total'],
     'Use the same period, currency, unit and accounting basis. The Mac checks signed decimal amounts against a separately cited group total. A nonzero adjustment needs a source. Then estimate incremental contribution after displaced sales, shared costs and reinvestment.',
     'The verifier checks the segment note for omissions even if the arithmetic works. An unexplained difference or a material unknown prevents clearance. An unavailable split is never filled with a guessed weight.',
     'materials.rows → reconcile'],
    ['Independent review','Test the opportunity','What would have to surprise investors?',
     'Compare a dated forecast with the outcome for the same metric and period. Then identify a customer decision that could beat or miss a credible reference point. Separate management guidance, market expectations, base rates and what a verified price implies.',
     ['Benchmark','Variant & stress','Decision'],
     'Stress the strongest assumption, quantify the cash consequence and name the next dated test. Independent reviewers check the evidence behind the assessment. Quote checks are separate. A move in price cannot settle an operating question.',
     'No defensible edge can be a pass. Unresolved evidence stays pending. A research shortlist is separate from Buy, Watch or Skip. A new investment call needs a named valuation, a blind valuation with a recognition check and independent reconciliation.',
     'reviewLoop.receipt · records · pending'],
    ['Publisher','Release and revisit','Which claims reach the reader?',
     'Only accepted assessments and permitted citation details reach the company view. The Mac checks its release against the previous edition. The site reproduces the output from three public files without collecting again.',
     ['Verified rows','Offline replay','Next test'],
     'Snapshot, reports and review log travel together. A public record preserves the operating prediction, contrary evidence, source dates, next test and due date. A later review checks the original prediction. Only a complete intake earns a completed-run receipt.',
     'Drafts, private calculations and the local document library stay on the Mac. A mismatch in the parent, approved fields, source files or reproduced bytes blocks release. The reset itself earns no review credit.',
     'generation · resetAt · reviewLoop.records · runs']
  ];
  const issuerPortals={"CRWD":"https://ir.crowdstrike.com/","PANW":"https://investors.paloaltonetworks.com/","FTNT":"https://investor.fortinet.com/","RBRK":"https://ir.rubrik.com/","SAIL":"https://investor.sailpoint.com/","ZS":"https://ir.zscaler.com/","OKTA":"https://investor.okta.com/","01810.HK":"https://ir.mi.com/","2344.TW":"https://www.winbond.com/hq/about-winbond/investor/investor-conference/","2360.TW":"https://www.chromaate.com/en/investors/financial_reports","ADI":"https://investor.analog.com/","ALAB":"https://ir.asteralabs.com/","AMAT":"https://ir.appliedmaterials.com/","ANT":"https://investor.anthropic.com/","ARM":"https://investors.arm.com/","ASML":"https://investor.asml.com/","CARG":"https://investors.cargurus.com/","CDNS":"https://investor.cadence.com/","CECO":"https://investors.cecoenviro.com/","CEG":"https://investors.constellationenergy.com/","CMCSA":"https://www.cmcsa.com/","INTU":"https://investors.intuit.com/","ISRG":"https://isrg.intuitive.com/","KLAC":"https://ir.kla.com/","LITE":"https://investor.lumentum.com/","MANU":"https://ir.manutd.com/","MDLN":"https://ir.medline.com/","META":"https://investor.atmeta.com/","MRVL":"https://investor.marvell.com/","MU":"https://investors.micron.com/","NVDA":"https://investor.nvidia.com/","NXPI":"https://investors.nxp.com/","OSPN":"https://investors.onespan.com/","RKLB":"https://investors.rocketlabcorp.com/","RMBS":"https://investor.rambus.com/","SMWB":"https://ir.similarweb.com/","SNDK":"https://investor.sandisk.com/","SSP":"https://ir.scripps.com/","TER":"https://investors.teradyne.com/","TXN":"https://investor.ti.com/","U":"https://investors.unity.com/","YEXT":"https://investors.yext.com/","YOU":"https://ir.clearme.com/"};
  function documentLinks(t){
    if(t==='2344.TW')return [
      ['Investor conference archive',issuerPortals[t]],
      ['Q2 2026 replay · Aug 6 · source lead','https://wms.gridow.com/ir/winbond/winbond_26Q2.html']
    ];
    if(t==='INTU')return [
      ['Quarterly results and prepared remarks','https://investors.intuit.com/financial-information/financial-results'],
      ['Investor Day presentations','https://investors.intuit.com/news-events/investor-day'],
      ['Q1 FY2027 questions and answers · Quartr via Stock Analysis','https://stockanalysis.com/stocks/intu/transcripts/738751-q1-2027/'],
      ['Q4 FY2026 questions and answers · Quartr via Stock Analysis','https://stockanalysis.com/stocks/intu/transcripts/676137-q4-2026/']
    ];
    return Object.hasOwn(issuerPortals,t)?[['Investor relations',issuerPortals[t]]]:[];
  }
  function inspectDocuments(t) {
    const node=box('block');
    const refs=loop.materials.rows[t];
    const status=checks[t];
    node.append(box('line',list(ticker(t),heading(book[t].name,3)),tag(status?(scan?'Earlier reading · ':'')+status:'No reading receipt',status==='checked'?'':'muted')));
    const slots={annual:'Annual report',quarter_latest:'Latest quarter',quarter_previous:'Previous quarter',presentation:'Investor presentation',capital_allocation:'Capital allocation',competitor:'Competitor',customer:'Customer',call_latest:'Latest live Q&A',call_previous:'Previous live Q&A',promise:'Prior guidance',result:'Reported result'};
    if(scan){
      if(scanState(t))node.append(p(scanState(t),'guard small'));
      const leads=reports.filter(r=>r.tickers.includes(t));
      if(leads.length)node.append(box('block',label('New or changed reports'),...leads.map(reportRow)));
      const filings=data.indexScan.rows.find(row=>row.tickers.includes(t))?.filings||[];
      if(filings.length)node.append(box('block',fold('Filing index · '+filings.length,
        list(...filings.map(f=>link(f.date+' · '+f.form+' ↗',f.url,'small'))))));
    }else if(loop.missing.includes(t))node.append(p('News coverage missed this issuer. Document checks are separate.','guard small'));
    const retrieved=data.retrieval?.rows?.[t];
    if(retrieved){
      const items=retrieved.files.map(f=>box('row',small(f.period||f.event||f.date||'Undated'),
        link(f.form,f.url),small(f.locator||f.kind),small('Retrieved '+toronto(f.retrieved))));
      node.append(box('block',fold('Retrieved documents · '+items.length,
        small('Retrieval alone establishes no reading. '+retrieved.withheld+' source references withheld.'),...items)));
    }
    if(scan&&refs)node.append(box('block',label('Earlier citations · '+toronto(loop.reviewed))));
    if(!refs)node.append(p('No documents have been certified for this company in the current workflow.','block soft'));
    else for(const [key,title] of Object.entries(slots)){
      const entries=new Map();
      for(const [role,fields] of Object.entries(refs)){
        const r=fields[key]; if(!r)continue;
        const id=JSON.stringify(r);
        if(!entries.has(id))entries.set(id,{ref:r,roles:[]});
        entries.get(id).roles.push(role);
      }
      for(const {ref:r,roles} of entries.values()){
        const stamp=r.status==='cited'?r.date:r.status==='optional'?'Optional · omitted':r.status;
        const target=r.url?link(r.locator,r.url):small('No public citation');
        node.append(box('row',el('span','mono',stamp),el('strong','',title),target,small(roles.join(' + ')+(r.period?' · period '+r.period:''))));
      }
    }
    const links=documentLinks(t);
    if(links.length)node.append(box('block',label('Where to look · source leads only'),list(...links.map(([k,u])=>link(k+' ↗',u,'small')))));
    if(desk?.counts?.[t])node.append(p(desk.counts[t]+' documents indexed locally. Reading is checked separately.','block small soft'));
    return node;
  }
  function fieldValue(t,n){
    const docs={};
    const allowed=['status','date','period','url','locator'];
    if(loop.materials.version===3)allowed.push('fingerprint');
    for(const [role,slots] of Object.entries(loop.materials.rows[t]||{})){
      if(!['analyst','challenger','reconcile'].includes(role))continue;
      docs[role]=Object.fromEntries(Object.entries(slots).map(([k,ref])=>[k,
        Object.fromEntries(allowed.filter(key=>Object.hasOwn(ref,key)).map(key=>[key,ref[key]]))]));
    }
    if(n===0&&loop.scope==='incremental')return {issuer:book[t],asOf:data.asOf,scope:'Source scan',pending:loop.scan.pending.includes(t),newsMissed:loop.scan.missing.includes(t),feeds:data.sources.map(x=>({id:x.id,status:x.status}))};
    if(n===0)return {issuer:book[t],asOf:data.asOf,scope:loop.scope==='issuer'?'Individual reviews':'Scheduled coverage',reports:Object.fromEntries(['annual','quarter_latest','quarter_previous'].filter(k=>docs.analyst?.[k]).map(k=>[k,docs.analyst[k]])),feeds:data.sources.map(x=>({id:x.id,status:x.status}))};
    if(n===1)return {check:checks[t]||null,citations:docs};
    if(n<5)return docs[['','','analyst','challenger','reconcile'][n]]||null;
    if(n===5)return {stockDecision:data.stockCalls?.[t]||null,valuationGap:data.valuationGaps?.[t]||null,receipt:loop.receipt||null,record:latest.get(t)||null,pending:loop.pending.includes(t)};
    return {generation:data.generation,resetAt:data.resetAt,completedRuns:data.runs.length,record:latest.get(t)||null};
  }
  function inspect(n){
    const root=box('block');root.id='inspector';
    const panel=box('block');panel.id='receipt';
    const update=t=>{
      selected=t;
      if(n===null)panel.replaceChildren(inspectDocuments(t));
      else{
        const fields=fieldValue(t,n);
        panel.replaceChildren(small((scan&&n>0?'Earlier review · '+toronto(loop.reviewed)+' · ':'')+stages[n][7]),fields?el('pre','',JSON.stringify(fields,null,2)):p('No published receipt for this stage and issuer.','guard small'));
        panel.append(link('Inspect all source slots ↗','#evidence-'+t,'small'));
      }
    };
    root.append(chooser('Inspect company',roster.map(t=>[t,t+' · '+book[t].name]),selected,update),panel);update(selected);return root;
  }
  function walkthrough(){
    title('Research method','How it works','Follow a customer decision from one business unit to the whole company. Select a stage to see who has the evidence, what they test and when they stop.');
    const rail=box('rail'),panel=box('panel');
    rail.setAttribute('role','tablist');rail.setAttribute('aria-label','Research stages');
    panel.id='stage';panel.setAttribute('role','tabpanel');panel.tabIndex=0;
    const buttons=stages.map(([role,name],i)=>{
      const b=el('button','step');b.id='step-'+i;b.setAttribute('role','tab');b.setAttribute('aria-controls','stage');
      b.append(el('i','',String(i+1).padStart(2,'0')),box('',el('small','',role),el('strong','',name)));
      b.onclick=()=>show(i);
      b.onkeydown=e=>{
        const k=e.key;let j=i;
        if(['ArrowDown','ArrowRight'].includes(k))j=(i+1)%stages.length;
        else if(['ArrowUp','ArrowLeft'].includes(k))j=(i+stages.length-1)%stages.length;
        else if(k==='Home')j=0;else if(k==='End')j=stages.length-1;else return;
        e.preventDefault();show(j);buttons[j].focus();
      };
      rail.append(b);return b;
    });
    function show(i){
      step=i;
      const [role,,question,why,flow,how,stop]=stages[i];
      buttons.forEach((b,j)=>{b.setAttribute('aria-selected',String(i===j));b.tabIndex=i===j?0:-1;});
      panel.setAttribute('aria-labelledby','step-'+i);
      const path=box('pipe');
      flow.forEach((name,j)=>{if(j)path.append(el('span','','→'));path.append(el('b','',name));});
      panel.replaceChildren(p('Step '+(i+1)+' of '+stages.length+' · '+role,'kicker'),heading(question),p(why),path);
      if(i===4){
        panel.append(box('math',p('Sum of reported segments + signed adjustments = consolidated result')));
        const explain=box('block');
        const rules=[
          ['Internal sales','A component sold to another division appears in divisional sales. Subtract the internal sale once to reach outside revenue.'],
          ['Shared costs','A profit measure can exclude central expenses. Reconcile them to group profit before interpreting a division’s margin.'],
          ['Cannibalization','A customer upgrading from one product may stop paying for another. Subtract lost contribution and incremental investment when forecasting cash. This is a forecast adjustment, separate from the accounting reconciliation.']
        ];
        explain.append(chooser('Explore adjustments',rules.map(([name],j)=>[String(j),name]),'0',v=>{explain.lastChild.textContent=rules[Number(v)][1];}),p(rules[0][1],'block small soft'));
        panel.append(explain);
      }
      if(i===5)panel.append(box('block',heading('From an operating test to a stock decision',3),
        p('Pass means the operating idea lacks a demonstrated edge. Both Pass and Pursue go to valuation. An ordinary business outcome can still be attractive at a low enough price.','block'),
        p('A worker sees only normalized figures and cannot search. Its estimate is locked before a separate identity check. A named analyst uses the filings to build two valuations. An independent reviewer reopens the evidence and investigates mismatched decisions or a gap of 15% or more.'),
        p('The 12-month target spans two named estimates of the price per share and excludes dividends. The anonymous result tests the assumptions and never sets the range. Work backward from the close to the assumptions it requires, then stress the strongest assumption. Check the opposing evidence and name the event that could change the decision.'),
        p('Buy means the case justifies entry. Watch means wait for a specific change. Skip means the case falls short. Without a verified valuation, the company keeps its operating review alone.','soft')));
      panel.append(box('block',block('How the check works',how)),box('guard',block('Decision rule',stop)),divider(),fold('Inspect public fields',inspect(i)));
    }
    main.append(box('flow',rail,panel));show(step);
    const setup=box('panel',heading('How the agents stay independent',3),box('cols',
      block('Research','Separate contexts for the reader, analyst, challenger and reconciler. The Mac retrieves issuer-specific material for each role. The challenger builds its own map before seeing the analyst’s reasoning.'),
      block('Verification','Configured for GPT-6.3 Astra with high reasoning for research and persistent reasoning for independent checks. Packet identifiers bind verdicts to the exact inputs. A configuration alone proves no work.')));
    if(loop.scope==='issuer')setup.append(p('This batch began with individual issuer requests. Each published case received three checks covering source documents, business economics and the final assessment. The daily news screen has its own record.','block soft'));
    if(scan)setup.append(p('The latest scan updated public sources only. It added no assessments, ratings or targets.','block soft'),
      small('Latest scan · '+Object.entries(scan.receipt).map(([k,v])=>k+' '+v).join(' · ')));
    setup.append(divider(),small(loop.receipt?(scan?'Earlier review · '+toronto(loop.reviewed):'Published role counts')+' · '+Object.entries(loop.receipt).map(([k,v])=>k+' '+v).join(' · '):'No completed research receipts have been published since the reset.'));
    main.append(setup,box('panel',heading('Investment philosophy',3),p('A good company can be a poor opportunity. Start with how a customer’s behavior could change. Ask what the strongest competing explanation predicts, how much cash reaches owners and what the price already requires. If that difference cannot justify the risk, pass.','block'),p('Conviction can come before the next report. Name the leading clue, the cost of waiting, the downside if wrong and the date to revisit the claim.','soft')));
  }
  function proof(t){
    selected=t;
    title('Evidence log','Sources',scan?'Reports and retrieved files are leads. The scan added no verified assessments. Pending reviews can include unresolved changes from earlier scans.':'Check the original document, reporting period and location used by each reviewer. A company link is a starting point. A reading receipt records what was checked.');
    if(scan){
      main.append(scanSummary(true));
      const gaps=box('block');
      for(const [title,names] of [['Issuers pending review',scan.pending],['News checks missed',scan.missing]]){
        if(names.length)gaps.append(fold(title+' · '+names.length,list(...names.map(k=>link(k,'#evidence-'+k,'small')))));
      }
      main.append(gaps);
      if(reports.length&&location.hash==='#sources')main.append(reportList());
    }else main.append(stats([roster.length,'Issuers'],[Object.values(checks).filter(v=>v==='checked').length,'Document sets verified'],[loop.gaps.length,'Evidence gaps']));
    const panel=box('panel',heading('Company evidence',3),inspect(null));main.append(panel);
    const feeds=box('panel',heading('Collection status',3));
    if(loop.scope==='issuer')feeds.append(p('Individual company reviews use primary documents. The first scheduled screen will cover all '+roster.length+' issuers.','block soft'));
    else if(!data.sources.length)feeds.append(p('No collection has been recorded since the reset.','block soft'));
    else {
      feeds.append(small('Cutoff · '+data.asOf+' · Coverage is separate from investment analysis.'));
      for(const r of data.sources){
        feeds.append(box('row',tag(r.status,r.status==='ok'?'':'warn'),link(r.name||r.id,r.url),small((r.count??0)+' items'),small(r.missedTickers?.length?r.missedTickers.length+' missed':r.status!=='ok'&&r.lastSuccess?'Last complete · '+toronto(r.lastSuccess):'')));
      }
    }
    main.append(feeds);
  }
  function stockDecision(t){
    const s=desk?.stockCalls?.[t]??data.stockCalls?.[t];
    const text=v=>typeof v==='string'&&v.trim().length>0;
    const validSource=url=>{
      try{
        const u=new URL(url);
        return u.protocol==='https:'&&!u.username&&!u.password;
      }catch{return false;}
    };
    if(!s||(s.ticker&&s.ticker!==t)||
       !['Buy','Watch','Skip'].includes(s.rating)||![s.as_of,s.currency,s.reason,s.edge,s.risk,s.counter,s.trigger,s.exit,s.due].every(text)||
       ![s.low,s.high,s.stress_low].every(Number.isFinite)||s.low<=0||s.low>s.high||
       !Array.isArray(s.methods)||s.methods.length!==2||!s.methods.every(m=>text(m?.label)&&Number.isFinite(m.value)&&text(m.calculation))||
       !Array.isArray(s.sources)||!s.sources.length||!s.sources.every(validSource)){
      const reasons={closing_price:'The latest close could not be independently confirmed on a dated issuer or exchange page.',
        transaction:'The proposed stock swap ties the outcome to the buyer’s shares. A standalone target would describe only the failed-deal case.',
        financials:'The financial inputs could not be matched to the same period and share basis.',
        verification:'The valuation has not cleared independent review.'};
      return p('Stock rating and price target withheld. '+(reasons[data.valuationGaps?.[t]]||'No verified valuation is available for this review.'),'block small soft');
    }
    const price=v=>v>0&&v<0.01?v.toPrecision(4):v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2});
    const money=v=>s.currency+' '+price(v);
    const summary=list(tag(s.rating,s.rating==='Buy'?'':s.rating==='Watch'?'warn':'muted'),
      el('strong','','12-month price target · '+money(s.low)+'–'+price(s.high)));
    if(text(s.confidence))summary.append(small(s.confidence+' confidence'));
    const reviewed=latest.get(t)?.reviewed;
    const day=v=>new Date(v).toLocaleDateString('sv-SE',{timeZone:'America/Toronto'});
    const stale=!!scan||loop.pending.includes(t)||loop.gaps.includes(t)||checks[t]!=='checked'||
      (reviewed&&day(reviewed)>s.as_of)||(loop.reviewed&&day(loop.reviewed)>=s.due);
    const panel=box('guard',label((stale?'Earlier stock decision · ':'Stock decision · ')+s.as_of),summary);
    if(Number.isFinite(s.close)&&text(s.close_date)){
      const move=Number.isFinite(s.upside_pct)?' · Midpoint vs. close '+s.upside_pct.toLocaleString('en-US',{signDisplay:'exceptZero',maximumFractionDigits:1})+'%':'';
      panel.append(small('Close · '+money(s.close)+' on '+s.close_date+move));
    }
    const risk={price:'Price',business:'Business',both:'Price and business',none:'None identified'};
    panel.append(p(s.reason,'block'),box('cols',block('Why the price may be wrong',s.edge),block('Main risk',risk[s.risk]||s.risk)),
      box('cols',block('Catalyst · '+s.due,s.trigger),block('What would change the decision',s.exit)));
    const methods=s.methods.map(m=>{
      const detail=block(m.label+' · '+money(m.value),m.calculation);
      if(text(m.reverse))detail.append(note('What the close implies',m.reverse));
      return detail;
    });
    const details=fold('Valuation, opposing evidence and sources',box('cols',...methods));
    if(text(s.expectations))details.append(note('Market expectations',s.expectations));
    details.append(box('cols',block('Stress case · '+money(s.stress_low),s.stress),block('Evidence against the decision',s.counter)));
    for(const [name,value] of [['Comparison',s.comparison],['Cash',s.cash],['Cost of waiting',s.wait],
                              ['Revision',s.revision],['Reason for the change',s.change_reason]]){
      if(text(value))details.append(note(name,value));
    }
    details.append(box('block',label('Valuation sources'),list(...s.sources.map((u,i)=>
      link((i+1)+' · '+new URL(u).hostname.replace(/^www[.]/,'')+' ↗',u,'small')))));
    panel.append(box('block',details));
    if(scan)return box('block',fold('Earlier stock decision · '+s.rating+' · '+s.as_of,panel));
    if(stale)return box('block',small('A new valuation is needed before this decision can be used again.'),
      fold('Earlier valuation · '+s.as_of,panel));
    return panel;
  }
  function card(t){
    const r=latest.get(t),local=desk?.ideas?.[t];
    const hdr=list(ticker(t),heading(book[t].name,3));
    const c=box('case',box('line',hdr,small(book[t].theme)),stockDecision(t));
    if(scanState(t))c.append(box('block',link(scanState(t)+' →','#evidence-'+t,'small')));
    if(r){
      const when=toronto(r.reviewed);
      c.append(box('block',label(scan?'Earlier operating review':'Operating review'),list(tag(r.action),r.action==='Case review'?'':tag(r.judgment,'muted'),tag(r.confidence+' confidence','muted'),small(when+' · Toronto'))));
      const resolved=r.judgment==='Resolves';
      if(r.reviewed!==loop.reviewed&&(loop.pending.includes(t)||loop.gaps.includes(t)||checks[t]!=='checked')){
        c.append(p('Last verified assessment · the latest evidence check is incomplete.','guard'));
      }
      if(loop.open[t])c.append(p('Reopened · the original question is still outstanding.','guard small'));
      if(resolved)c.append(p(r.original.prediction,'prediction'),note('Result',r.effect),p(r.finding,'block'),note('Remaining uncertainty',r.counter));
      else c.append(p(r.prediction,'prediction'),p(r.finding),box('cols',block('Company impact',r.effect),block('Strongest challenge',r.counter)));
      if(r.original?.date)c.append(note('Original test · '+r.original.date,r.original.test));
      if(!resolved)c.append(note('Next test · '+r.due,r.next));
      const sources=r.sources.map((u,i)=>link((i+1)+' · '+new URL(u).hostname.replace(/^www[.]/,'')+' ↗',u,'small'));
      c.append(divider(),list(...sources,link('Current evidence log →','#evidence-'+t,'small')),p('Event '+r.event+' · Published '+r.publication+' · First seen '+toronto(r.firstSeen)+' · Reviewed '+when,'small soft block'));
    }
    if(local){
      const d=box('block',label('Local operating assessment'),list(tag(local.status==='pursue'?'Pursue':'Pass','muted')),p(local.reason,'block'));
      if(!r&&local.claim)d.append(p(local.claim,'prediction'));
      if(!r&&local.test_date)d.append(small('Operating test due '+local.test_date));
      if(local.variant)d.append(note('What could surprise',local.variant));
      d.append(note('Reference point',local.benchmark),note('Risk',local.contrary),note('Reopen if',local.reopen));
      if(local.stress)d.append(note('Downside test',local.stress));
      const lines=local.segments.map(x=>box('block',heading(x.name+' · '+x.contribution,3),p(x.mechanism),p(x.economics,'soft')));
      d.append(divider(),fold('Segment calculation · '+local.bridge_metric+' · '+local.bridge_period,...lines,note('Signed adjustment · '+local.bridge_adjustment,local.consolidation),note('Reported total · '+local.bridge_total,local.economics)));
      c.append(d);
    }
    return c;
  }
  function companies(only='',recent=false){
    title('Company research','Investment cases',scan?'The latest scan updated sources only. These earlier cases, ratings and targets retain their original dates.':'Start with what customers could do differently. Follow the effect through each business to the cash that reaches shareholders.');
    if(scan)main.append(scanSummary());
    const all=[...new Set([...latest.keys(),...Object.keys(desk?.ideas||{})])];
    const callFor=t=>desk?.stockCalls?.[t]??data.stockCalls?.[t];
    const activeRating=t=>{
      const s=callFor(t);
      if(!s)return 'withheld';
      if(scan)return 'earlier';
      const day=v=>new Date(v).toLocaleDateString('sv-SE',{timeZone:'America/Toronto'});
      if(loop.pending.includes(t)||loop.gaps.includes(t)||checks[t]!=='checked'||
         (latest.get(t)?.reviewed&&day(latest.get(t).reviewed)>s.as_of)||
         (loop.reviewed&&day(loop.reviewed)>=s.due))return 'earlier';
      return s.rating;
    };
    all.sort((a,b)=>Number(!!callFor(b))-Number(!!callFor(a)));
    const names=all.filter(t=>(!only||t===only)&&(!recent||latest.get(t)?.reviewed===loop.reviewed));
    if(loop.scope==='issuer')main.append(p('Individual reviews · '+loop.verified+' verified operating cases · '+all.filter(t=>['Buy','Watch','Skip'].includes(activeRating(t))).length+' current stock ratings. Withheld means a check is incomplete.','block soft'));
    if(!all.length){
      main.append(box('panel hero',p('New research cycle','kicker'),heading('No verified cases yet.'),p('The coverage list is ready. Cases appear here once the evidence, segment economics and independent challenge have been checked. A company can be screened without qualifying.'),box('block',list(link('Explore the workflow →','#how','go'),link('Browse coverage','#coverage')))));
    }else{
      if(only||recent)main.append(link('← All cases','#companies'));
      else if(scan)main.append(box('block',list(tag(all.length+' earlier cases','muted'),link('Browse all issuers','#coverage','small'))));
      else main.append(list(tag(all.length+' companies'),link('Reviewed this edition','#reviewed')));
      if(!names.length)main.append(p('No matching review in this edition.','guard'));
      const results=box('');
      let rating='all';
      const draw=q=>{
        const hit=names.filter(t=>(rating==='all'||activeRating(t)===rating)&&(t+' '+book[t].name+' '+book[t].theme).toLowerCase().includes(q.toLowerCase().trim()));
        results.replaceChildren(...hit.map(card));
        if(!hit.length&&names.length)results.append(p('No matching cases.','guard'));
      };
      if(names.length>1){const input=el('input');input.type='search';input.placeholder='Find a verified case';input.setAttribute('aria-label',input.placeholder);input.oninput=()=>draw(input.value);
        const ratings=scan?['withheld','earlier']:['Buy','Watch','Skip','withheld','earlier'];
        const options=[['all','All decisions'],...ratings.map(k=>[k,(k==='withheld'?'Valuation withheld':k==='earlier'?'Earlier decisions':k)+' · '+names.filter(t=>activeRating(t)===k).length])];
        main.append(box('tools',input,chooser('Filter stock decisions',options,'all',v=>{rating=v;draw(input.value);})));}
      draw('');main.append(results);
    }
    const pane=box('panel');pane.id='coverage';
    const text=el('input');text.type='search';text.placeholder='Search ticker, company or industry';text.setAttribute('aria-label',text.placeholder);text.value=query;
    const groups=[...new Set(roster.flatMap(t=>book[t].groups))].sort();
    const count=el('span','mono');count.setAttribute('role','status');
    const rows=box('table');
    const draw=()=>{
      const filtered=roster.filter(t=>{
        const x=book[t];return (!group||x.groups.includes(group))&&[t,x.name,x.theme,...x.aliases].join(' ').toLowerCase().includes(query.trim().toLowerCase());
      });
      count.textContent=filtered.length+' of '+roster.length+' issuers';
      rows.replaceChildren(...filtered.map(t=>{
        const x=book[t];return box('row',ticker(t),link(x.name,all.includes(t)?'#review-'+t:'#evidence-'+t),small(x.theme),scanState(t)?link(scanState(t),'#evidence-'+t,'small'):small(x.groups.join(' · ')));
      }));
      if(!filtered.length)rows.append(p('No matching companies. Change the search or list.','guard'));
    };
    text.oninput=()=>{query=text.value;draw();};
    const groupSelect=chooser('Coverage list',[['','All lists'],...groups.map(g=>[g,g+' · '+roster.filter(t=>book[t].groups.includes(g)).length])],group,v=>{group=v;draw();});
    pane.append(box('line',heading('Coverage',3),count),small('One listing per issuer. Select a company to see the latest research or check its sources.'),box('tools',text,groupSelect),rows);draw();main.append(pane);
  }
  function route(){
    const hash=location.hash.slice(1);
    const t=hash.replace(/^(evidence|review)-/,'');
    const valid=Object.hasOwn(book,t);
    const page=['how','how-it-works','workflow'].includes(hash)?'how':hash==='sources'||hash.startsWith('evidence-')?'sources':'companies';
    for(const a of document.querySelectorAll('nav a')){
      if(a.getAttribute('href')==='#'+page)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
    }
    main.replaceChildren();
    if(page==='how')walkthrough();
    else if(page==='sources')proof(valid?t:selected);
    else if(valid&&!latest.has(t)&&!desk?.ideas?.[t]){proof(t);for(const a of document.querySelectorAll('nav a')){if(a.getAttribute('href')==='#sources')a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');}}
    else companies(valid?t:'',!scan&&hash==='reviewed');
    document.title=main.querySelector('h1').textContent+' · Thesis Scout';
    if(hash==='coverage')document.getElementById('coverage').scrollIntoView();else window.scrollTo(0,0);
  }
  async function start(){
    const response=await fetch('./data.json',{cache:'no-store'});
    if(!response.ok)throw Error('Unavailable');
    const next=await response.json();
    if(next.generation!=='segments-v1'||!next.resetAt||!next.universe||!next.reviewLoop?.materials?.checks)throw Error('Edition mismatch');
    data=next;book=data.universe;loop=data.reviewLoop;checks=loop.materials.checks;roster=Object.keys(book).sort();
    scan=loop.scope==='incremental'?loop.scan:null;
    if(loop.scope==='incremental'&&scan?.version!==1)throw Error('Unknown scan version');
    if(scan){
      const ids=new Set(scan.new);
      reports=data.events.filter(r=>ids.has(r.id));
    }
    if(!Object.hasOwn(book,selected))selected=roster[0];
    latest=new Map();
    for(const row of [...loop.records].sort((a,b)=>b.reviewed.localeCompare(a.reviewed))){
      const t=row.ticker;
      if(!Object.hasOwn(book,t)||row.reviewed<=data.resetAt||row.action==='Price check'||latest.has(t))continue;
      if(row.reviewed===loop.reviewed&&(checks[t]!=='checked'||loop.gaps.includes(t)||loop.pending.includes(t)))continue;
      latest.set(t,row);
    }
    if(latest.size&&!latest.has(selected))selected=latest.keys().next().value;
    edition.textContent=(desk?'Mac · ':'')+(scan?'Scanned '+toronto(data.asOf):loop.reviewed?'Reviewed '+toronto(loop.reviewed):'New cycle · '+toronto(data.resetAt));
    window.addEventListener('hashchange',route);route();
  }
  start().catch(()=>{
    edition.textContent='Edition unavailable';
    main.replaceChildren(heading('Research could not be loaded.',1),p('Refresh the page to check for a matching edition. Earlier results are hidden.'));
  });
})();
