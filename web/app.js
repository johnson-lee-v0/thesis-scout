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
  let data,book,loop,checks,latest,desk,scan,reports=[],archive=[];
  const scanTime=v=>new Date(v).toLocaleString('en-CA',{dateStyle:'medium',timeStyle:'short',timeZone:'America/Toronto'})+' Toronto';
  const retry=()=>publicationIndex&&publicationIndex.asOf===data.asOf?publicationIndex.newsRetry:null;
  const recovered=t=>retry()?.completed.includes(t);
  const publisherFeeds=()=>data.sources?.find(r=>r.id==='news')?.publisherFeeds;
  const scanState=t=>scan?[scan.pending.includes(t)?'Review pending':'',scan.missing.includes(t)&&!recovered(t)?
    (publisherFeeds()?'No current feeds':'Search incomplete'):''].filter(Boolean).join(' · '):'';
  function searchReason(){
    if(publisherFeeds())return 'Publisher feeds did not provide enough recent items to complete the check.';
    if(retry())return 'Follow-up check completed '+scanTime(retry().checked)+'.';
    return 'Some company checks were incomplete in this edition.';
  }
  function feedSummary(){
    const feeds=publisherFeeds();
    if(!feeds)return '';
    const states=Object.values(feeds);
    return states.filter(v=>v==='checked').length+' of '+states.length+' publisher feeds had recent items.';
  }
  const publicationIndex=/*publication-index*/null;
  const kindNames={wire:'News wire',business:'Business news',press:'Press release',industry:'Industry outlook',trade:'Trade press',issuer:'Company release',macro:'Central bank',research:'Research feed'};
  const showDate=day=>day?new Date(day+'T12:00:00Z').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'}):'Undated';
  const caseTickers=items=>items.filter(t=>Object.hasOwn(book,t));
  const relevant=r=>!['macro','research'].includes(r.kind);
  const sourcesByType=()=>({
    reports:[...reports,...archive].filter(relevant),
    filings:originals(),
    background:[...reports,...archive].filter(r=>!relevant(r))
  });
  function qualityRows(next){
    // The caller binds this small index to the exact staged edition. Never
    // use an unknown publisher or a mismatched edition as a fallback.
    if(!publicationIndex||publicationIndex.asOf!==next.asOf)return [];
    const rows=[];
    for(const item of next.events||[]){
      const info=publicationIndex.labels[item.id];
      if(!info||!Object.hasOwn(kindNames,info[0]))continue;
      const [kind,publisher]=info;
      const names=caseTickers(item.tickers);
      if(item.tickers.length&&!names.length)continue;
      const title=item.source==='news'?item.title.slice(0,item.title.lastIndexOf(' - ')):item.title;
      rows.push({...item,title,kind,publisher,tickers:names});
    }
    return rows.sort((a,b)=>b.published.localeCompare(a.published));
  }
  function originals(){
    const files=new Map();
    for(const t of Object.keys(book)){
      const rows=loop.materials.rows?.[t]||{};
      for(const role of Object.values(rows)){
        for(const slot of ['quarter_latest','quarter_previous','annual']){
          const f=role[slot];
          if(f?.status!=='cited'||!f.date||!f.url)continue;
          const host=new URL(f.url).hostname;
          const sec=host==='www.sec.gov'&&new URL(f.url).pathname.startsWith('/Archives/');
          const portal=issuerPortals[t];
          if(!sec&&!(portal&&new URL(portal).hostname===host))continue;
          const name=slot==='annual'?'Annual report':'Quarterly results';
          const row=files.get(f.url)||{title:book[t].name+' · '+name+(f.period?' · Period ended '+showDate(f.period):''),
            day:f.date,url:f.url,publisher:sec?'SEC EDGAR':host,kind:sec?'SEC filing':'Investor relations',tickers:[]};
          if(!row.tickers.includes(t))row.tickers.push(t);
          files.set(f.url,row);
        }
      }
    }
    return [...files.values()].sort((a,b)=>b.day.localeCompare(a.day));
  }
  function scanSummary(onSources=false){
    const gaps=data.sources.filter(r=>r.status!=='ok');
    const pending=caseTickers(scan.pending),missed=caseTickers(scan.missing).filter(t=>!recovered(t));
    const filing=data.indexScan?.filingStatus;
    const issues=[];
    if(missed.length)issues.push(missed.length+' missed '+(missed.length===1?'search':'searches'));
    if(gaps.length)issues.push(gaps.length+' incomplete '+(gaps.length===1?'feed':'feeds'));
    if(filing&&filing!=='ok')issues.push('SEC index '+filing);
    const review=pending.length?list(...pending.map(t=>link(t+' · Review pending','#evidence-'+t,'alert-link'))):
      el('span','','No pending case reviews');
    const n=reports.filter(relevant).length;
    const update=scan.version===1?'View cited filings':n?n+' new or revised '+(n===1?'report':'reports'):'No new qualifying reports';
    if(!onSources){
      const first=pending.length===1?link(pending[0]+' review pending →','#evidence-'+pending[0]):
        link(pending.length?pending.length+' reviews pending →':'No pending reviews','#sources');
      return box('scan-strip',first,link(issues.length?'Coverage gaps →':update+' →',issues.length?'#feed-status':'#news'),
        small(feedSummary()||(missed.length||retry()?searchReason():issues.join(' · ')||'Last checked '+scanTime(data.asOf))));
    }
    return box('briefing',
      box('',label('Latest scan'),review,small('Source check · '+scanTime(data.asOf))),
      box('',label('News and industry research'),link(update+' →','#news','brief-link'),small(scan.version===1?'Earlier headlines lack publisher checks':'Stock decisions unchanged')),
      box('',label('Source coverage'),link((issues.length?'Check gaps':'See sources')+' →',onSources?'#feed-status':'#sources','brief-link'),
        small(issues.join(' · ')||'All configured checks completed')));
  }
  function reportRow(item){
    const names=item.tickers.map(t=>link(t,'#evidence-'+t,'stock-link'));
    const row=box('story',box('byline',el('strong','',item.publisher),small(item.day?showDate(item.day):toronto(item.published))),
      box('story-text',link(item.title+' ↗',item.url,'story-link'),small(item.day?item.kind:
        kindNames[item.kind]+(item.kind==='press'?' · Distributed statement':item.kind==='industry'?' · Check methodology and sponsor':'')+
        (reports.includes(item)?' · New or changed':' · Previously seen'))),
      names.length?list(...names):small(item.kind==='industry'?'Sector context':'Background'));
    return row;
  }
  function news(){
    title('Evidence library','News & filings','Check the original filings and open the publisher’s report for context.');
    const groups=sourcesByType();
    const total=reports.filter(relevant).length;
    const old=scan?.version===1;
    if(scan){
      const partial=caseTickers(scan.missing).length||data.sources.some(r=>r.status!=='ok');
      const msg=old?'This edition predates publisher checks. Its unverified headlines are hidden.':
        total?total+' new or updated '+(total===1?'report':'reports')+' for this edition.':'No new reports passed the source filters.';
      main.append(box('notice',p([feedSummary(),msg].filter(Boolean).join(' ')),link((partial?'Coverage incomplete':'Source status')+' →','#feed-status','small')));
    }
    const tabs=box('tabs'),feed=box('news-feed'),rows=box('stories'),intro=box('story-intro');
    let selectedKind=groups.reports.length?'reports':'filings',filter='all',shown=8;
    const buttons=new Map();
    const toggle=el('button','load');
    const choices=[['all','All companies'],...Object.keys(book).sort().map(t=>[t,t+' · '+book[t].name])];
    const select=chooser('Filter reports by company',choices,'all',v=>{filter=v;shown=8;draw();});
    const draw=()=>{
      for(const [key,b] of buttons)b.setAttribute('aria-pressed',String(key===selectedKind));
      const pool=groups[selectedKind].filter(item=>filter==='all'||item.tickers.includes(filter));
      const text={reports:'Open a report for the publisher’s account. Confirm material claims in company filings.',
        filings:'Annual and quarterly documents cited in the last company reviews. Dates refer to the documents, not the latest scan.',
        background:'Central banks and specialist research feeds provide context. They cannot start a new company review.'};
      intro.replaceChildren(small(text[selectedKind]),select);
      rows.replaceChildren(...pool.slice(0,shown).map(reportRow));
      if(!pool.length)rows.append(box('empty',heading('No matching '+(selectedKind==='filings'?'documents':'reports'),3),
        p(filter!=='all'?'Try another company or select all companies.':selectedKind==='reports'?'No qualifying wire, company release, trade report or industry outlook is available. See filings for the underlying evidence.':'No sources in this category for this edition.','soft')));
      toggle.hidden=pool.length<=shown;
      toggle.textContent='Show more · '+Math.max(0,pool.length-shown)+' remaining';
    };
    for(const [key,name] of [['reports','News & outlooks'],['filings','Company filings'],['background','Background']]){
      const b=el('button','tab',name);b.append(el('span','tab-count',' · '+groups[key].length));
      b.onclick=()=>{selectedKind=key;filter='all';select.value='all';shown=8;draw();};
      buttons.set(key,b);tabs.append(b);
    }
    toggle.onclick=()=>{shown+=8;draw();};
    feed.append(tabs,intro,rows,toggle);main.append(feed);
    main.append(box('block',fold('How reports are selected',
      p('Scout checks the last seven days of publisher feeds for reports on reviewed companies and relevant industry outlooks. It excludes stock picks, price predictions and promotions.'),
      small('Scout supplies the topic labels. Press releases reflect the issuer’s view.'))));
    draw();
  }
  let selected,step=0;
  const stages=[
    ['Collector','Check the sources','What changed for a selected company?',
     'Start with a company or theme supplied privately. Verify the listing, look for original filings and check industry reports for evidence that could change the case.',
     ['News or suggestion','Issuer check','Source documents'],
     'The Mac saves public filings and releases with their source, reporting period and retrieval date. A headline is a lead. Several stories can refer to the same event.',
     'News feeds can miss events. News alone cannot add a company to your watchlist. Suggested names stay private unless a reviewed case is published.',
     'asOf · sources · events'],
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
      if(scan.pending.includes(t)&&!leads.length)node.append(small('A previous source change still needs review. No qualifying new headline is available to support it.'));
      if(leads.length)node.append(box('block',label('New or changed reports'),...leads.map(reportRow)));
      const filings=data.indexScan?.rows?.find(row=>row.tickers.includes(t))?.filings||[];
      if(filings.length)node.append(box('block',fold('Filing index · '+filings.length,
        list(...filings.map(f=>link(f.date+' · '+f.form+' ↗',f.url,'small'))))));
    }else if(loop.missing?.includes(t))node.append(p('The news check missed this company. Document checks are separate.','guard small'));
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
    const issuer={name:book[t].name,theme:book[t].theme};
    if(n===0&&loop.scope==='incremental')return {issuer,asOf:data.asOf,scope:'Source scan',pending:loop.scan.pending.includes(t),newsMissed:loop.scan.missing.includes(t),feeds:data.sources.map(x=>({id:x.id,status:x.status}))};
    if(n===0)return {issuer,asOf:data.asOf,scope:loop.scope==='issuer'?'Individual reviews':'Scheduled review',reports:Object.fromEntries(['annual','quarter_latest','quarter_previous'].filter(k=>docs.analyst?.[k]).map(k=>[k,docs.analyst[k]])),feeds:data.sources.map(x=>({id:x.id,status:x.status}))};
    if(n===1)return {check:checks[t]||null,citations:docs};
    if(n<5)return docs[['','','analyst','challenger','reconcile'][n]]||null;
    if(n===5)return {stockDecision:data.stockCalls?.[t]||null,valuationGap:data.valuationGaps?.[t]||null,receipt:loop.receipt||null,record:latest.get(t)||null,pending:loop.pending.includes(t)};
    return {generation:data.generation,resetAt:data.resetAt,completedRuns:data.runs.length,record:latest.get(t)||null};
  }
  function inspect(n){
    if(!selected)return small('No verified case is available to inspect yet.');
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
    root.append(chooser('Inspect reviewed case',Object.keys(book).sort().map(t=>[t,t+' · '+book[t].name]),selected,update),panel);update(selected);return root;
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
  function gapDetails(){
    const names=caseTickers(scan.missing).filter(t=>!recovered(t));
    return box('panel',heading('Coverage for reviewed companies',3),
      p(retry()?searchReason():names.length?'Incomplete coverage for '+names.join(', ')+'. '+searchReason():
        feedSummary()||'All company searches finished.','block'),
      p('SEC filing index · '+(data.indexScan?.filingStatus||'Unavailable')));
  }
  function proof(t){
    selected=t;
    title('Evidence log','Sources',scan?'Check the original documents for each reviewed case. The scan added no new assessments. Unresolved changes can carry over from earlier scans.':'Check the original document, reporting period and location used by each reviewer. A company link is a starting point. A reading receipt records what was checked.');
    if(scan){
      if(t&&scan.missing.includes(t))main.append(p(t+' · '+searchReason()+' No rating changed.','notice'));
      main.append(scanSummary(true));
      const gaps=box('block');
      for(const [title,tickers] of [['Cases pending review',scan.pending],['Incomplete news checks',scan.missing.filter(k=>!recovered(k))]]){
        const names=tickers.filter(t=>Object.hasOwn(book,t));
        if(names.length)gaps.append(fold(title+' · '+names.length,list(...names.map(k=>link(k,'#evidence-'+k,'small')))));
      }
      if(scan.version===1&&scan.missing.some(t=>!Object.hasOwn(book,t)))gaps.append(small('The earlier scan also missed news searches outside the published cases.'));
      main.append(gaps);
    }
    const coverage=!desk&&publicationIndex?.asOf===data.asOf&&publicationIndex?.disclosureCoverage;
    if(coverage&&Number.isFinite(Date.parse(coverage.asOf))&&[coverage.house,coverage.senate].every(n=>Number.isSafeInteger(n)&&n>=0)){
      const origin=link('Kadoa ↗','https://github.com/kadoa-org/congress-trading-monitor');
      const when=el('time','',scanTime(coverage.asOf));when.dateTime=coverage.asOf;when.title=coverage.asOf;
      const note=small('These unverified filing leads are for educational research. ');
      note.append('Files held for quality review · House '+coverage.house+' · Senate '+coverage.senate+'. Last successful ',origin,' sync · ',when);
      main.append(box('disclosure-coverage',label('Congressional disclosures'),note));
    }
    const panel=box('panel',heading('Company evidence',3),inspect(null));main.append(panel);
    const feeds=box('panel',heading('Collection status',3));feeds.id='feed-status';
    if(loop.scope==='issuer')feeds.append(p('Individual reviews use primary documents. News scans are recorded separately.','block soft'));
    else if(!data.sources.length)feeds.append(p('No collection has been recorded since the reset.','block soft'));
    else {
      feeds.append(small('Checked '+scanTime(data.asOf)));
      for(const r of data.sources){
        if(r.publisherFeeds){
          const names={checked:'Recent items','no-current-items':'No recent items',unavailable:'Unavailable',paused:'Paused','rate-limit':'Rate limited',access:'Access denied'};
          feeds.append(p('Publisher feeds · Last seven days','block'));
          for(const [name,code] of Object.entries(r.publisherFeeds))
            feeds.append(box('row',tag(names[code],code==='checked'?'':'warn'),el('strong','',name)));
          continue;
        }
        feeds.append(box('row',tag(r.status,r.status==='ok'?'':'warn'),link(r.name||r.id,r.url),small((r.count??0)+' raw items'),small(r.missedTickers?.length?'Searches missed':r.status!=='ok'&&r.lastSuccess?'Last success · '+toronto(r.lastSuccess):'')));
      }
    }
    if(location.hash==='#feed-status'){main.replaceChildren(heading('Source coverage',1));if(scan)main.append(gapDetails());main.append(feeds,link('Inspect company evidence →','#sources','go block'));}
    else main.append(feeds);
  }
  function validCall(t){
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
      return null;
    }
    return s;
  }
  // Called only for a validated stock decision. The offline view supplies its own panel.
  function appendStatements(panel,t){
    if(desk||!publicationIndex||publicationIndex.asOf!==data.asOf||!latest.has(t)||checks[t]!=='checked')return;
    const m=publicationIndex.financialMetrics?.[t];
    if(!m||!loop.screened.includes(t)||m.currency!==data.stockCalls[t].currency||
       !['quarter','annual','ttm','balance'].every(key=>m[key]?.period&&m[key]?.metrics))return;
    const ids=new Set((data.indexScan?.rows||[]).filter(r=>r.tickers.includes(t)).map(r=>r.cik));
    if(data.notebook?.[t])ids.add(data.notebook[t].cik);
    if(!Number.isSafeInteger(m.cik)||m.cik<=0||ids.size!==1||!ids.has(m.cik))return;
    const names={revenue:'Revenue',operating_income:'Operating income',net_income:'Net income',
      diluted_eps:'Diluted EPS',operating_cash_flow:'Operating cash flow',capex:'Asset purchases',
      diluted_shares:'Avg. diluted shares',cash:'Cash and equivalents',shares:'Shares outstanding',
      debt:'Total debt',long_term_debt:'Long-term debt'};
    const groups=[['quarter','Quarter'],['ttm','Trailing year'],['annual','Fiscal year']];
    const section=fold('Financial statements · SEC XBRL · '+m.quarter.period);
    section.className='financial-metrics sec-statements';
    const source=fold('Amounts, calculations and SEC filings');
    const exact=new Intl.NumberFormat('en-US',{maximumFractionDigits:15});
    const rounded=new Intl.NumberFormat('en-US',{maximumFractionDigits:2});
    function value(k,group,title){
      const row=m[group].metrics[k];
      if(!row?.amount||!Number.isFinite(Number(row.amount)))return '—';
      const parts=row.components?.length?row.components:[row];
      if(!parts.every(c=>/^\d{10}-\d{2}-\d{6}$/.test(c.accession)&&c.filed<=m.cutoff))return '—';
      const item=box('pe-row',label(title+' · '+names[k]),p(exact.format(row.amount)+' '+row.unit));
      for(const c of parts){
        const op=c.operation==='subtract'?'Subtract ':c.operation==='add'?'Add ':'';
        const url='https://www.sec.gov/Archives/edgar/data/'+m.cik+'/'+c.accession.replaceAll('-','')+'/'+c.accession+'-index.htm';
        item.append(small(op+exact.format(c.amount)+' '+c.unit+' · '+(c.start?c.start+' to ':'')+c.end+' · '+c.concept),
          link(c.form+' · Filed '+c.filed+' ↗',url,'small'));
      }
      source.append(item);
      return rounded.format(Number(row.amount)/(k==='diluted_eps'?1:1000000));
    }
    const table=el('table','statement'),head=el('tr'),thead=el('thead'),body=el('tbody');
    const caption=el('caption','small soft',m.currency+' and shares in millions, except per-share figures. A dash marks an unverified amount.');
    head.append(el('th','','Period ended'));
    for(const [key,title] of groups){
      const th=el('th','',title),date=el('time','',showDate(m[key].period));
      th.scope='col';date.dateTime=m[key].period;th.append(date);head.append(th);
    }
    thead.append(head);table.append(caption,thead,body);
    for(const k of ['revenue','operating_income','net_income','diluted_eps','operating_cash_flow','capex','diluted_shares']){
      const tr=el('tr'),th=el('th','',names[k]);
      th.scope='row';tr.append(th);
      for(const [group,title] of groups)tr.append(el('td','',value(k,group,title)));
      body.append(tr);
    }
    const balance=box('balance-data');
    for(const k of ['cash','shares','debt','long_term_debt']){
      if(k==='long_term_debt'&&!m.balance.metrics[k])continue;
      balance.append(block(names[k],value(k,'balance','Balance sheet')));
    }
    section.append(table,small('Balance sheet · '+showDate(m.balance.period)+' · millions'),balance);
    if(groups.some(([key])=>m[key].metrics.revenue?.concept==='us-gaap:Revenue including assessed tax'))
      section.append(small('Some reported revenue includes assessed taxes.'));
    if(groups.some(([key])=>m[key].metrics.capex?.concept.endsWith('ProductiveAssets')))
      section.append(small('Asset purchases may include productive assets beyond property and equipment.'));
    section.append(small('SEC Company Facts · Filings through '+showDate(m.cutoff)+'. Trailing EPS and average shares appear only when reported for the full period.'),source);
    panel.append(section);
  }
  function ratingBadge(s){
    const badge=el('span','stock-rating is-'+(s?s.rating.toLowerCase():'withheld'));
    badge.append(el('span','','Rating'),el('strong','',s?.rating||'Withheld'));
    if(s)badge.title='Last verified rating · '+showDate(s.as_of);
    return badge;
  }
  function reviewHeader(t){
    const s=validCall(t), state=scanState(t);
    const trail=box('line',link('← All companies','#companies','small'));
    if(state)trail.append(link(state+' →','#evidence-'+t,'status-link issue'));
    const name=box('review-title',heading(book[t].name,1),ratingBadge(s));
    const meta=list(ticker(t),small(book[t].theme));
    if(s){
      meta.append(small('Last rated '+showDate(s.as_of)));
    }
    main.append(trail,name,meta);
    if(scan?.missing.includes(t))main.append(p(recovered(t)?'News search recovered at '+scanTime(retry().checked)+'. The last rating stands.':searchReason(),'search-context'));
    if(s){
      const money=v=>v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2});
      const target=box('model-summary',label('12-month model target'),
        el('strong','',s.currency+' '+money(s.low)+'–'+money(s.high)),small('Review by '+showDate(s.due)));
      main.append(box('review-intro',box('',label('Why '+s.rating),p(s.reason)),target));
    }
  }
  function reviewLinks(t,c){
    const bar=box('review-links');
    for(const [name,css] of [['Valuation','.valuation-detail'],['SEC financials','.financial-metrics'],
        ['Price history','.history-view']]){
      const section=c.querySelector(css);
      if(!section)continue;
      const b=el('button','',name+' ↓');
      b.type='button';
      b.addEventListener('click',()=>{
        for(let n=section;n&&n!==c;n=n.parentElement)if(n.tagName==='DETAILS')n.open=true;
        section.querySelector('summary').focus({preventScroll:true});
        section.scrollIntoView({block:'start'});
      });
      bar.append(b);
    }
    bar.append(link('Evidence →','#evidence-'+t));
    main.append(bar);
  }
  // Exchange identifiers for checked public decisions only. Never infer the
  // venue of a private idea or a new listing from its ticker.
  const listings=new Map([
    ['CRWD',[1535527,'NASDAQ']],['FTNT',[1262039,'NASDAQ']],['OKTA',[1660134,'NASDAQ']],
    ['PANW',[1327567,'NASDAQ']],['RBRK',[1943896,'NYSE']],['SAIL',[2030781,'NASDAQ']],
    ['ZS',[1713683,'NASDAQ']]
  ]);
  function marketQuote(t,compact=false){
    const listing=listings.get(t);
    if(!listing||data.notebook?.[t]?.cik!==listing[0]||data.stockCalls?.[t]?.currency!=='USD'||
       data.indexScan?.rows?.some(r=>r.tickers?.includes(t)&&r.cik!==listing[0])||
       !latest.has(t)||checks[t]!=='checked'||!loop.screened.includes(t)||!validCall(t))return;
    const exchange=listing[1], symbol=exchange+':'+t;
    const quote=box('market-quote');
    if(!desk&&location.protocol==='https:'){
      const frame=el('iframe');
      if(compact)frame.loading='lazy';
      frame.title=t+' quote on TradingView';
      frame.referrerPolicy='no-referrer';
      frame.setAttribute('sandbox','allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox');
      const endpoint='https://www.tradingview-widget.com/embed-widget/single-quote/';
      frame.src=endpoint+'?locale=en#'+encodeURIComponent(JSON.stringify({
        symbol,width:'100%',height:compact?72:101,colorTheme:'light',isTransparent:false
      }));
      quote.append(frame);
    }
    const caption=box('quote-caption',link(t+' on TradingView ↗','https://www.tradingview.com/symbols/'+exchange+'-'+t+'/'));
    if(!compact&&!desk)caption.append(el('span','soft','Quote may be delayed'));
    quote.append(caption);
    return quote;
  }
  function appendMarket(t){
    const quote=marketQuote(t);
    if(!quote)return;
    const cik=listings.get(t)[0];
    const metrics=desk?desk.financialMetrics?.[t]:publicationIndex&&publicationIndex.asOf===data.asOf?
      publicationIndex.financialMetrics?.[t]:null;
    const year=metrics?.ttm, rows=year?.metrics;
    const card=box('market-panel');
    if(metrics?.cik===cik&&metrics.currency==='USD'&&year?.period&&rows?.revenue){
      const amount=k=>{
        const r=rows[k];
        if(!r||r.unit!=='USD'||r.end!==year.period||!r.start||r.start!==rows.revenue.start||
           !r.amount||!Number.isFinite(Number(r.amount)))return null;
        const parts=r.components?.length?r.components:[r];
        return parts.every(c=>/^\d{10}-\d{2}-\d{6}$/.test(c.accession)&&c.filed<=metrics.cutoff)?Number(r.amount):null;
      };
      const revenue=amount('revenue');
      const margin=(k,name)=>{
        const numerator=amount(k);
        const value=revenue>0&&numerator!==null?(numerator/revenue).toLocaleString('en-US',{
          style:'percent',minimumFractionDigits:1,maximumFractionDigits:1
        }):'—';
        return box('',el('span','small soft',name),el('strong','',value));
      };
      const detail=fold('How the margins are calculated',
        p('Each margin divides operating income, net income or operating cash flow by revenue for the same trailing year. The financial statements below link to the SEC filings.'));
      card.append(box('market-financials',label('SEC filings · Year ended '+showDate(year.period)),
        box('margin-values',margin('operating_income','Operating margin'),margin('net_income','Net margin'),
          margin('operating_cash_flow','Cash flow margin')),detail));
    }
    card.append(quote);
    main.append(card);
  }
  function stockDecision(t,focused=false){
    const s=validCall(t);
    const text=v=>typeof v==='string'&&v.trim().length>0;
    if(!s){
      const reasons={closing_price:'The latest close could not be independently confirmed on a dated issuer or exchange page.',
        transaction:'The proposed stock swap ties the outcome to the buyer’s shares. A standalone target would describe only the failed-deal case.',
        financials:'The financial inputs could not be matched to the same period and share basis.',
        verification:'The valuation has not cleared independent review.'};
      return p('Stock rating and price target withheld. '+(reasons[data.valuationGaps?.[t]]||'No verified valuation is available for this review.'),'block small soft');
    }
    const price=v=>v>0&&v<0.01?v.toPrecision(4):v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2});
    const money=v=>s.currency+' '+price(v);
    const summary=focused?list(heading('What could change the rating',2)):
      list(el('strong','','12-month price target · Scout model · '+money(s.low)+'–'+price(s.high)));
    if(text(s.confidence))summary.append(small(s.confidence+' confidence'));
    const reviewed=latest.get(t)?.reviewed;
    const day=v=>new Date(v).toLocaleDateString('sv-SE',{timeZone:'America/Toronto'});
    const stale=!!scan||loop.pending.includes(t)||loop.gaps.includes(t)||checks[t]!=='checked'||
      (reviewed&&day(reviewed)>s.as_of)||(loop.reviewed&&day(loop.reviewed)>=s.due);
    const panel=focused?box('decision-detail',summary):box('guard',label((stale?'Earlier stock decision · ':'Stock decision · ')+s.as_of),summary);
    if(Number.isFinite(s.close)&&text(s.close_date)){
      const move=Number.isFinite(s.upside_pct)?' · Midpoint vs. close '+s.upside_pct.toLocaleString('en-US',{signDisplay:'exceptZero',maximumFractionDigits:1})+'%':'';
      panel.append(small('Review close · '+money(s.close)+' on '+s.close_date+move));
    }
    const risk={price:'Price',business:'Business',both:'Price and business',none:'None identified'};
    if(!focused)panel.append(p(s.reason,'block'));
    panel.append(box('cols',block('Why the price may be wrong',s.edge),block('Main risk',risk[s.risk]||s.risk)),
      box('cols',block('Catalyst · '+s.due,s.trigger),block('What would change the decision',s.exit)));
    const methods=s.methods.map(m=>{
      const detail=block(m.label+' · '+money(m.value),m.calculation);
      if(text(m.reverse))detail.append(note('What the close implies',m.reverse));
      return detail;
    });
    const details=fold('Valuation, opposing evidence and sources',box('cols',...methods));
    details.className='valuation-detail';
    if(text(s.expectations))details.append(note('Market expectations',s.expectations));
    details.append(box('cols',block('Stress case · '+money(s.stress_low),s.stress),block('Evidence against the decision',s.counter)));
    for(const [name,value] of [['Comparison',s.comparison],['Cash',s.cash],['Cost of waiting',s.wait],
                              ['Revision',s.revision],['Reason for the change',s.change_reason]]){
      if(text(value))details.append(note(name,value));
    }
    details.append(box('block',label('Valuation sources'),list(...s.sources.map((u,i)=>
      link((i+1)+' · '+new URL(u).hostname.replace(/^www[.]/,'')+' ↗',u,'small')))));
    panel.append(box('block',details));
    appendStatements(panel,t);
    if(scan)return panel;
    if(stale)return box('block',small('A new valuation is needed before this decision can be used again.'),
      fold('Earlier valuation · '+s.as_of,panel));
    return panel;
  }
  function card(t,focused=false){
    const r=latest.get(t),local=desk?.ideas?.[t];
    const c=box('case');
    if(!focused)c.append(box('line',list(ticker(t),heading(book[t].name,3),ratingBadge(validCall(t))),small(book[t].theme)));
    c.append(stockDecision(t,focused));
    if(!focused&&scanState(t))c.append(box('block',link(scanState(t)+' →','#evidence-'+t,'small')));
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
  function caseList(names){
    const byDate=(a,b)=>(validCall(a)?.due||'9999').localeCompare(validCall(b)?.due||'9999')||a.localeCompare(b);
    const dataRows=box(desk?'case-list offline':'case-list with-quotes'),tools=box('case-tools');
    dataRows.setAttribute('aria-label','Reviewed companies');
    const input=el('input');input.type='search';input.placeholder='Find company or ticker';
    input.setAttribute('aria-label',input.placeholder);
    const number=el('span','total-count');
    number.setAttribute('aria-live','polite');
    let order='priority';
    const sort=chooser('Sort companies',[['priority','Pending first'],['due','Earliest deadline'],['alpha','Company A–Z']],order,v=>{order=v;draw();});
    const status=t=>scanState(t)||(publisherFeeds()?'Feeds scanned':scan?'Checked':'Reviewed');
    const row=t=>{
      const s=validCall(t),name=book[t].name;
      const cell=(cls,label,value)=>box(cls,el('span','cell-label',label),value);
      const company=link(name,'#review-'+t,'company-name');
      const money=v=>v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2});
      const span=s?s.currency+' '+money(s.low)+' – '+money(s.high):'Withheld';
      const date=s?.due||latest.get(t)?.due;
      const state=link(status(t),'#evidence-'+t,'status-link'+(scanState(t)?' issue':''));
      const open=link('View →','#review-'+t,'more-link');open.setAttribute('aria-label','Open '+name+' review');
      return box('case-line',box('case-id',ticker(t),company,ratingBadge(s)),
        marketQuote(t,true)||small('Quote unavailable'),
        cell('value-range','12-month model target',el('span','',span)),
        cell('due','Review by',el('span','',date?showDate(date):'No date')),
        cell('status','News check',state),open);
    };
    const columns=['Company & rating',desk?'TradingView':'Market quote','12-month model target','Review by','News check',''];
    const header=box('case-line col-head',...columns.map(k=>el('span','',k)));
    const empty=p('No matching company. Try a different name or ticker.','empty');
    const visible=new Map();
    dataRows.append(header);
    function draw(){
      const q=input.value.toLowerCase().trim();
      const matched=names.filter(t=>(t+' '+book[t].name+' '+book[t].theme).toLowerCase().includes(q));
      const priority=t=>Number(!!scan?.pending.includes(t));
      matched.sort((a,b)=>order==='alpha'?book[a].name.localeCompare(book[b].name):
        order==='due'?byDate(a,b):priority(b)-priority(a)||byDate(a,b));
      number.textContent=matched.length+' '+(matched.length===1?'company':'companies');
      // Leave matching widgets attached while typing. Preserve their browsing
      // contexts when sorting in browsers with state-preserving moves.
      const keep=new Set(matched);
      for(const [t,node] of visible)if(!keep.has(t)){node.remove();visible.delete(t);}
      empty.remove();
      let previous=header;
      for(const t of matched){
        if(!visible.has(t))visible.set(t,row(t));
        const node=visible.get(t), before=previous.nextSibling;
        if(node!==before){
          if(node.parentNode===dataRows&&dataRows.moveBefore)dataRows.moveBefore(node,before);
          else dataRows.insertBefore(node,before);
        }
        previous=node;
      }
      if(!matched.length)dataRows.append(empty);
    }
    input.oninput=draw;
    const guide=fold('What the ratings mean',p('Buy means the reviewed price justified entry. Watch means a specific change could make the stock attractive. Skip means the case fell short at that price. Withheld means the evidence was incomplete. A pending review keeps the last rating in place.'));
    guide.className='rating-guide';
    tools.append(box('case-meta',number,guide),box('search-tools',input,sort));
    main.append(tools,dataRows);
    draw();
  }
  // This dated, public study is independent of the scheduled edition.
  // A research status cannot create a stock call or a monitored company.
  const aiResearch = /* AI_PUBLIC_START */ [
  {
    "layer": "Energy",
    "question": "Can the site actually draw power?",
    "insight": "A contract can come years before electricity flows. Separate the return on existing generation from the cost of restarting or expanding a plant.",
    "sources": [
      {
        "label": "Constellation · SEC",
        "url": "https://www.sec.gov/Archives/edgar/data/1168165/000186827526000119/ceg-20260930.htm"
      },
      {
        "label": "Vistra · SEC",
        "url": "https://www.sec.gov/Archives/edgar/data/1692819/000169281926000025/vistra-20260930.htm"
      }
    ],
    "companies": [
      {
        "ticker": "CEG",
        "name": "Constellation Energy",
        "role": "Nuclear restart",
        "proof": "A 20-year Microsoft contract supports the Crane plant restart. Delivery depends on regulatory approvals.",
        "test": "Check licensing, the grid connection and the first power delivered against restart spending.",
        "status": "Candidate",
        "sources": [
          {
            "label": "Constellation · SEC",
            "url": "https://www.sec.gov/Archives/edgar/data/1168165/000186827526000119/ceg-20260930.htm"
          }
        ]
      },
      {
        "ticker": "VST",
        "name": "Vistra",
        "role": "Contracted power",
        "proof": "Vistra agreed to supply Meta with 2,609 MW under 20-year agreements. Of that, 433 MW depends on increasing output at three existing plants.",
        "test": "Track the extra 433 MW separately from existing output. Check construction costs and commercial start dates.",
        "status": "Candidate",
        "sources": [
          {
            "label": "Vistra · SEC",
            "url": "https://www.sec.gov/Archives/edgar/data/1692819/000169281926000025/vistra-20260930.htm"
          }
        ]
      }
    ]
  },
  {
    "layer": "Chips",
    "question": "Who benefits when a customer changes chip designs?",
    "insight": "A switch to a custom accelerator moves orders between suppliers. It can still require the same foundry, packaging and memory.",
    "sources": [
      {
        "label": "Broadcom · FY26 10-K",
        "url": "https://www.sec.gov/Archives/edgar/data/1730168/000173016826000094/avgo-20261101.htm"
      },
      {
        "label": "AMD · Q3 10-Q, segment note",
        "url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000191/amd-20260926.htm"
      }
    ],
    "companies": [
      {
        "ticker": "2330.TW",
        "name": "TSMC",
        "role": "Advanced foundry",
        "proof": "NVIDIA, AMD and Broadcom all source chips from TSMC. A switch between chip designs can still leave demand at the same foundry.",
        "test": "Check actual wafer deliveries and the profit on additional production. TSMC can refund or credit some deposits. Its overall margin cannot establish profitability for a single customer.",
        "status": "Unrated · wafer margins",
        "sources": [
          {
            "label": "TSMC · Q4 guidance",
            "url": "https://pr.tsmc.com/english/news/3346"
          },
          {
            "label": "TSMC · Capacity payments",
            "url": "https://www.sec.gov/Archives/edgar/data/1046179/000104617926000801/a2026q3consolidatedreport-.htm"
          },
          {
            "label": "AMD · Q3 10-Q, segment note",
            "url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000191/amd-20260926.htm"
          },
          {
            "label": "Broadcom · FY26 10-K",
            "url": "https://www.sec.gov/Archives/edgar/data/1730168/000173016826000094/avgo-20261101.htm"
          },
          {
            "label": "NVIDIA · FY26 10-K, manufacturing",
            "url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm"
          },
          {
            "label": "TSMC · Revenue recognition",
            "url": "https://www.sec.gov/Archives/edgar/data/1046179/000162828026025362/tsm-20251231.htm"
          }
        ]
      },
      {
        "ticker": "NVDA",
        "name": "NVIDIA",
        "role": "Accelerated systems",
        "proof": "Data Center supplied about 93% of third-quarter FY2027 sales. IREN reported its first Horizon phase in service for Microsoft in November and three others under construction.",
        "test": "Look for a new equipment order beyond the original four phases. IREN can buy hardware before securing a customer, and customer acceptance alone cannot prove a fresh NVIDIA sale.",
        "status": "Unrated · new orders",
        "sources": [
          {
            "label": "NVIDIA · Q3 10-Q, commitments & revenue",
            "url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm"
          },
          {
            "label": "IREN · November customer update",
            "url": "https://www.sec.gov/Archives/edgar/data/1878848/000187884826000065/irenreportsq1-fy27result.htm"
          },
          {
            "label": "IREN · Purchase timing",
            "url": "https://www.sec.gov/Archives/edgar/data/1878848/000187884826000052/iren-20260630.htm"
          }
        ]
      },
      {
        "ticker": "AMD",
        "name": "Advanced Micro Devices",
        "role": "Server processors and GPUs",
        "proof": "Data Center margin rose from 24.7% to 33.7% year over year in Q3. Both valuation models still require stronger economics to justify buying. The blind estimate was substantially lower.",
        "test": "Review by 2 Feb 2027. Look for at least $12.82B in quarterly Data Center sales, a 34% segment margin and over $554M in cash flow after capital spending. Recheck the entry price too.",
        "status": "Watch",
        "sources": [
          {
            "label": "AMD · Q3 10-Q, segment note",
            "url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000191/amd-20260926.htm"
          },
          {
            "label": "AMD · FY25 10-K",
            "url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000018/amd-20251227.htm"
          }
        ]
      },
      {
        "ticker": "AVGO",
        "name": "Broadcom",
        "role": "Custom chips and switches",
        "proof": "Broadcom reported $22.3 billion in Q4 FY2026 AI semiconductor sales. Its $26 billion next-quarter forecast implies about 17% sequential growth.",
        "test": "Track actual collections separately from the loan facility, swap guarantees and conditional financing for rent. No rent notes had been issued as of 1 Nov 2026.",
        "status": "Unrated · financing",
        "sources": [
          {
            "label": "Broadcom · Q4 results",
            "url": "https://www.sec.gov/Archives/edgar/data/1730168/000173016826000089/avgo-11012026x8kxex99.htm"
          },
          {
            "label": "Broadcom · FY26 10-K",
            "url": "https://www.sec.gov/Archives/edgar/data/1730168/000173016826000094/avgo-20261101.htm"
          }
        ]
      },
      {
        "ticker": "MU",
        "name": "Micron Technology",
        "role": "Memory and storage",
        "proof": "DRAM sales rose 17% sequentially in Q1 FY2027. Prices rose about 10% while bit shipments grew at a mid-single-digit rate.",
        "test": "Look for repeat HBM4E deliveries to a production customer. Purchase commitments across several products and years cannot establish the volume for one chip.",
        "status": "Unrated · repeat orders",
        "sources": [
          {
            "label": "Micron · Q1 10-Q, MD&A",
            "url": "https://www.sec.gov/Archives/edgar/data/723125/000072312526000044/mu-20261203.htm"
          }
        ]
      },
      {
        "ticker": "SKHY",
        "name": "SK hynix",
        "role": "High-bandwidth memory",
        "proof": "SK hynix reported contracts covering over half of total 2027–28 capacity across products. Prices can still change within agreed ranges.",
        "test": "Check whether customers accept more HBM4 than HBM3E in Q4. Aggregate contracts do not establish the mix of orders by generation.",
        "status": "Unrated · product mix",
        "sources": [
          {
            "label": "SK hynix · Q3 results",
            "url": "https://news.skhynix.com/en/q3-2026-business-results/"
          },
          {
            "label": "SK hynix · ADS terms",
            "url": "https://www.sec.gov/Archives/edgar/data/2120882/000119312526299963/d32785d424b4.htm"
          }
        ]
      }
    ]
  },
  {
    "layer": "Infrastructure",
    "question": "When does a new cluster earn money?",
    "insight": "Optical suppliers can book sales before a cloud operator starts billing. Avoid counting the same construction project as separate sources of final demand.",
    "sources": [
      {
        "label": "Coherent · Q1 segment table",
        "url": "https://www.sec.gov/Archives/edgar/data/820318/000082031826000023/R44.htm"
      },
      {
        "label": "Corning · Q3 10-Q, product sales",
        "url": "https://www.sec.gov/Archives/edgar/data/24741/000002474126000279/glw-20260930.htm"
      },
      {
        "label": "Nebius · Q3 filing, revenue & cash flow",
        "url": "https://www.sec.gov/Archives/edgar/data/1513845/000110465926126238/nbis-ex99d1.htm"
      }
    ],
    "companies": [
      {
        "ticker": "COHR",
        "name": "Coherent",
        "role": "Optical components",
        "proof": "Datacenter & Communications sales rose 79% year over year. Inventory absorbed $737M in the September quarter. Operating cash flow was negative, and the shares traded above both model estimates.",
        "test": "Review by 9 Feb 2027. Look for $2.65B in quarterly sales, including $2.20B in Datacenter & Communications, a 40% gross margin and positive operating cash flow excluding new advances. Recheck the entry price too.",
        "status": "Watch",
        "sources": [
          {
            "label": "Coherent · Q1 segment table",
            "url": "https://www.sec.gov/Archives/edgar/data/820318/000082031826000023/R44.htm"
          },
          {
            "label": "Coherent · Q1 results",
            "url": "https://ir.coherent.com/news-releases/news-release-details/coherent-corp-reports-first-quarter-fiscal-2027-results"
          },
          {
            "label": "Coherent · Q1 cash flow",
            "url": "https://www.sec.gov/Archives/edgar/data/820318/000082031826000023/iivi-20260930.htm"
          }
        ]
      },
      {
        "ticker": "GLW",
        "name": "Corning",
        "role": "Fibre and connectors",
        "proof": "Optical Communications products supplied $727 million of the $755 million increase in consolidated sales in Q3 2026. That includes carrier networks.",
        "test": "Look for Meta to accept repeat deliveries from Hickory. Construction alone leaves the volume that will come from the new lines unknown.",
        "status": "Unrated · shipments",
        "sources": [
          {
            "label": "Corning · Q3 10-Q, product sales",
            "url": "https://www.sec.gov/Archives/edgar/data/24741/000002474126000279/glw-20260930.htm"
          },
          {
            "label": "Corning · Hickory expansion",
            "url": "https://www.corning.com/worldwide/en/about-us/news-events/news-releases/2026/03/corning-and-meta-celebrate-start-of-construction-on-cable-manufacturing-expansion-in-north-carolina-to-support-ai-buildout.html"
          }
        ]
      },
      {
        "ticker": "NBIS",
        "name": "Nebius Group",
        "role": "AI cloud services",
        "proof": "Of $973.8 million in Q3 2026 AI cloud revenue, $325.1 million came from nonrecurring partnerships. The remaining $648.7 million can still include one-time sales.",
        "test": "Reconcile awards, warrants and convertible debt before valuing each share. The diluted loss per share excludes securities that would reduce the reported loss per share.",
        "status": "Unrated · dilution",
        "sources": [
          {
            "label": "Nebius · Q3 filing, revenue & cash flow",
            "url": "https://www.sec.gov/Archives/edgar/data/1513845/000110465926126238/nbis-ex99d1.htm"
          },
          {
            "label": "Nebius · Notes 2, 14 and 15",
            "url": "https://www.sec.gov/Archives/edgar/data/1513845/000110465926126238/nbis-ex99d2.htm"
          }
        ]
      }
    ]
  },
  {
    "layer": "Models",
    "question": "Will cheaper inference drive enough new work?",
    "insight": "If each job needs 30% less compute, paid volume must rise about 43% to keep usage flat. This illustrative calculation assumes the same task mix. Both companies also have other businesses.",
    "sources": [
      {
        "label": "Alphabet · SEC",
        "url": "https://www.sec.gov/Archives/edgar/data/1652044/000165204426000084/goog-20260930.htm"
      },
      {
        "label": "Meta results · SEC",
        "url": "https://www.sec.gov/Archives/edgar/data/1326801/000162828026066700/meta-09302026xexhibit991.htm"
      }
    ],
    "companies": [
      {
        "ticker": "GOOGL",
        "name": "Alphabet",
        "role": "Gemini models",
        "proof": "Google distributes Gemini through consumer subscriptions and enterprise cloud services. The accounts combine it with other offerings.",
        "test": "Look for paid Gemini consumption and incremental profit after inference costs, apart from infrastructure rentals.",
        "status": "Candidate",
        "sources": [
          {
            "label": "Alphabet · SEC",
            "url": "https://www.sec.gov/Archives/edgar/data/1652044/000165204426000084/goog-20260930.htm"
          }
        ]
      },
      {
        "ticker": "META",
        "name": "Meta Platforms",
        "role": "Model development and distribution",
        "proof": "Meta announced the launch of Muse and Muse Wonder in its Q3 2026 results. Its existing advertising business provides a way to monetize its own models.",
        "test": "Separate the incremental benefit to advertisers from higher total ad spending. Compare that benefit with computing costs.",
        "status": "Candidate",
        "sources": [
          {
            "label": "Meta results · SEC",
            "url": "https://www.sec.gov/Archives/edgar/data/1326801/000162828026066700/meta-09302026xexhibit991.htm"
          }
        ]
      }
    ]
  },
  {
    "layer": "Applications",
    "question": "Do customers keep paying after the pilot?",
    "insight": "Test renewal rates, spending per customer and the cost of correcting mistakes. Those figures can show whether workplace tools save enough to sustain paid demand.",
    "sources": [
      {
        "label": "Microsoft · SEC",
        "url": "https://www.sec.gov/Archives/edgar/data/789019/000119312526436133/msft-20260930.htm"
      },
      {
        "label": "Salesforce · SEC",
        "url": "https://www.sec.gov/Archives/edgar/data/1108524/000110852426000260/crm-20261031.htm"
      }
    ],
    "companies": [
      {
        "ticker": "MSFT",
        "name": "Microsoft",
        "role": "Workplace applications",
        "proof": "Microsoft includes Microsoft 365 Copilot and GitHub Copilot in broader cloud measures alongside other subscriptions and services.",
        "test": "Check paid renewals and usage per customer. A bundled subscription can grow without higher paid AI usage.",
        "status": "Candidate",
        "sources": [
          {
            "label": "Microsoft · SEC",
            "url": "https://www.sec.gov/Archives/edgar/data/789019/000119312526436133/msft-20260930.htm"
          }
        ]
      },
      {
        "ticker": "CRM",
        "name": "Salesforce",
        "role": "Enterprise agents",
        "proof": "Agentforce lets organizations deploy agents across sales, service, marketing and commerce inside existing workflows.",
        "test": "Look for expansion after pilots and lower cost per resolved request after errors and human review.",
        "status": "Candidate",
        "sources": [
          {
            "label": "Salesforce · SEC",
            "url": "https://www.sec.gov/Archives/edgar/data/1108524/000110852426000260/crm-20261031.htm"
          }
        ]
      }
    ]
  }
] /* AI_PUBLIC_END */;
  function aiLayers(){
    const sourceList=sources=>box('ai-sources',
      ...sources.map(s=>link(s.label+' ↗',s.url,'small')));
    function company(c){
      const item=el('article','ai-company');
      const name=heading(c.name,3);
      name.append(el('span','ai-status',c.status));
      if(['Watch','Buy','Skip'].includes(c.status)){
        name.lastElementChild.classList.add('stock-rating','is-'+c.status.toLowerCase());
        name.lastElementChild.setAttribute('aria-label',c.status+' rating as of 27 December 2026');
      }
      item.append(box('ai-identity',name,box('ai-role',ticker(c.ticker),el('span','',c.role))),
        box('ai-proof',label('Evidence'),p(c.proof),sourceList(c.sources)),
        block('Next test',c.test));
      return item;
    }
    title('Research · 27 Dec 2026','Five layers of AI',
      'Follow the cost of a single AI task from the power grid to the software a customer pays for. Two companies earned Watch ratings. The other seven reviews show what’s missing. Six more companies are candidates for future research.');
    const search=el('input');
    search.type='search';search.id='ai-search';
    search.placeholder='Company, ticker, role or status';
    search.setAttribute('aria-label','Search AI companies by name, ticker, role or status');
    const filters=box('ai-filters'),total=el('span','small soft');
    filters.setAttribute('role','group');filters.setAttribute('aria-label','Filter by layer');
    total.setAttribute('role','status');
    const results=box('ai-results');
    main.append(filters,box('ai-toolbar',box('ai-summary',total,
      link('How stock ratings work →','#how','small')),search),results);
    let selectedLayer='';
    const choices=[['',aiResearch.reduce((n,r)=>n+r.companies.length,0)],
      ...aiResearch.map(r=>[r.layer,r.companies.length])];
    for(const [layer,count] of choices){
      const button=el('button','ai-filter',layer||'All layers');
      button.type='button';button.dataset.layer=layer;
      button.append(el('span','',count));
      button.onclick=()=>{selectedLayer=layer;draw();};
      filters.append(button);
    }
    function draw(){
      for(const b of filters.children)b.setAttribute('aria-pressed',String(b.dataset.layer===selectedLayer));
      const query=search.value.trim().toLowerCase();
      results.replaceChildren();
      let found=0;
      aiResearch.forEach((entry,i)=>{
        if(selectedLayer&&entry.layer!==selectedLayer)return;
        const matches=entry.companies.filter(c=>
          [c.name,c.ticker,c.role,c.status].some(v=>v.toLowerCase().includes(query)));
        if(!matches.length&&query)return;
        found+=matches.length;
        const section=el('section','ai-layer'),name=heading(entry.layer);
        name.id='ai-layer-'+i;
        section.setAttribute('aria-labelledby',name.id);
        const overview=box('ai-overview',
          box('ai-name',el('span','mono',String(i+1).padStart(2,'0')),name),
          box('ai-insight',p(entry.question,'ai-question'),p(entry.insight),sourceList(entry.sources)));
        section.append(overview,...matches.map(company));
        results.append(section);
      });
      total.textContent=found+(found===1?' company':' companies')+' · '+(selectedLayer||'All layers');
      if(!results.childElementCount){
        const clear=el('button','','Show all companies');
        clear.type='button';
        clear.onclick=()=>{search.value='';selectedLayer='';draw();search.focus();};
        results.append(box('ai-empty',p('No matching companies in this selection.'),clear));
      }
    }
    search.oninput=draw;
    draw();
  }
  function companies(only='',recent=false){
    const all=Object.keys(book);
    if(only){
      reviewHeader(only);
      appendMarket(only);
    }else{
      main.append(box('case-overview',heading('Investment cases',1),
        link('Explore the five layers of AI →','#ai','ai-link')),p(desk?'Open a company for its valuation and evidence. TradingView links open online.':
        'TradingView quotes may be delayed. Ratings and model targets reflect the last review.','lead'));
      if(scan)main.append(p('Last reviewed '+toronto(loop.reviewed)+' · Latest scan '+scanTime(data.asOf),'scan-dates'));
      if(scan)main.append(scanSummary());
    }
    const names=all.filter(t=>(!only||t===only)&&(!recent||latest.get(t)?.reviewed===loop.reviewed));
    if(!all.length){
      main.append(box('panel hero',heading('No verified cases yet.'),p('Suggest a company privately on the Mac.'),box('block',list(link('How it works','#how','go')))));
    }else if(!names.length)main.append(p('No matching review in this edition.','guard'));
    else if(names.length===1){
      const c=card(names[0],!!only);
      if(only)reviewLinks(only,c);
      main.append(c);
    }
    else caseList(names);
  }
  function route(){
    const hash=location.hash.slice(1);
    const t=hash.replace(/^(evidence|review)-/,'');
    const valid=Object.hasOwn(book,t);
    const page=hash==='ai'?'ai':hash==='news'?'news':['how','how-it-works','workflow'].includes(hash)?'how':hash==='sources'||hash==='feed-status'||hash.startsWith('evidence-')?'sources':'companies';
    for(const a of document.querySelectorAll('nav a')){
      if(a.getAttribute('href')==='#'+page)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
    }
    main.replaceChildren();
    if(page==='how')walkthrough();
    else if(page==='ai')aiLayers();
    else if(page==='news')news();
    else if(page==='sources')proof(valid?t:selected);
    else companies(valid?t:'',!scan&&hash==='reviewed');
    document.title=main.querySelector('h1').textContent+' · Thesis Scout';
    window.scrollTo(0,0);
  }
  async function start(){
    const response=await fetch('./data.json',{cache:'no-store'});
    if(!response.ok)throw Error('Unavailable');
    const next=await response.json();
    if(next.generation!=='segments-v1'||!next.resetAt||!next.universe||!next.reviewLoop?.materials?.checks)throw Error('Edition mismatch');
    data=next;loop=data.reviewLoop;checks=loop.materials.checks;
    scan=loop.scope==='incremental'?loop.scan:null;
    if(loop.scope==='incremental'&&![1,2].includes(scan?.version))throw Error('Unknown scan version');
    const ids=new Set(scan?.new||[]);

    latest=new Map();
    for(const row of [...loop.records].sort((a,b)=>b.reviewed.localeCompare(a.reviewed))){
      const t=row.ticker;
      if(!Object.hasOwn(data.universe,t)||checks[t]!=='checked'||row.reviewed<=data.resetAt||row.action==='Price check'||latest.has(t))continue;
      if(row.reviewed===loop.reviewed&&(loop.gaps.includes(t)||loop.pending.includes(t)))continue;
      latest.set(t,row);
    }
    // Only checked records can open a case, even when replaying an older edition.
    const cases=new Set([...latest.keys(),...Object.keys(desk?.ideas||{})]);
    book=Object.fromEntries([...cases].filter(t=>checks[t]==='checked'&&Object.hasOwn(data.universe,t)).map(t=>[t,data.universe[t]]));
    for(const item of qualityRows(next))(ids.has(item.id)?reports:archive).push(item);
    selected=Object.keys(book)[0];
    edition.textContent=(desk?'Mac · ':'')+(scan?'Scanned '+toronto(data.asOf):loop.reviewed?'Reviewed '+toronto(loop.reviewed):'New cycle · '+toronto(data.resetAt));
    window.addEventListener('hashchange',route);route();
  }
  start().catch(()=>{
    edition.textContent='Edition unavailable';
    main.replaceChildren(heading('Research could not be loaded.',1),p('Refresh the page to check for a matching edition. Earlier results are hidden.'));
  });
})();
