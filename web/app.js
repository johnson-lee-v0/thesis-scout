'use strict';
(() => {
  const el = id => document.getElementById(id);
  const tz = 'America/Toronto';
  const day = new Intl.DateTimeFormat('en-US', {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: tz
  });
  const hour = new Intl.DateTimeFormat('en-US', {hour: 'numeric', minute: '2-digit', timeZone: tz});
  const isoDay = new Intl.DateTimeFormat('sv-SE', {
    year: 'numeric', month: '2-digit', day: '2-digit', timeZone: tz
  });
  const states = ['All', 'Buy', 'Watch', 'Skip'];
  const size = 8;
  let updatesOnly = false, focusFilter = '';
  let data, intake, publishers, selected = 'All', visible = size;
  const isDay = value => /^\d{4}-\d{2}-\d{2}$/.test(value);
  function stamp(value) {
    if (!value) return 'Date unavailable';
    const date = new Date(isDay(value) ? value + 'T12:00:00Z' : value);
    if (Number.isNaN(date.getTime())) return 'Date unavailable';
    return day.format(date) + (isDay(value) ? '' : ' · ' + hour.format(date));
  }
  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function publicUrl(raw) {
    if(typeof raw!=='string'||/[\\\r\n\t]/.test(raw))return;
    try {
      const url = new URL(raw);
      if (url.protocol === 'https:' && !url.username && !url.password && !url.port &&
          /^[a-z0-9.-]+\.[a-z]{2,}$/i.test(url.hostname) && !/\.(local(host)?|internal|lan)$/.test(url.hostname))
        return url;
    } catch { /* Leave the attribution as plain text when the URL is invalid. */ }
  }
  function external(label, raw) {
    const url=publicUrl(raw);
    if(!url)return make('span', '', label);
    const a = make('a', 'external', label);
    a.href = url.href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }
  function listLinks(items) {
    const box = make('div', 'links');
    for (const item of items || []) box.append(external(item.label, item.url));
    if (!box.children.length) box.append(make('span', 'meta', 'No source attached'));
    return box;
  }
  function badge(value) {
    const text = states.slice(1).includes(value) ? value : 'Review';
    return make('span', 'badge ' + text.toLowerCase(), text);
  }
  function money(value, currency) {
    if (!Number.isFinite(value)) return '—';
    return (currency === 'TWD' ? 'NT$' : currency === 'CAD' ? 'C$' : currency === 'USD' ? 'US$' : currency + ' ') +
      value.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: Number.isInteger(value*1000)&&Math.abs(value*100-Math.round(value*100))>.001?3:2});
  }
  function note(heading, value) {
    const block = make('div', 'note');
    block.append(make('h4', '', heading), make('p', '', value));
    return block;
  }
  const watchNames={Price:'Price',Proof:'Business risk',Both:'Price and business risk'};
  const entryFor=t=>data.outlooks?.entry?.cases?.[t];
  const priorities=()=>data.outlooks?.entry?.priority||[];
  function watchLabel(r){
    if(!r?.wait)return '';
    if(!r.band)return r.wait==='Proof'?'Valuation inputs':'Price and valuation inputs';
    return watchNames[r.wait];
  }
  function constantMultiple(t){
    const r=record(t).previous||record(t),b=data.notebook[t];
    const m=b.model||r.named||data.valuations[t]?.model;
    const base=r.named?.base??b.base, forecast=b.model?.forecast??m?.basis;
    const claims=r.named?.claims??b.claims??0;
    const mark=(r.previous||r).price;
    if(!(base>0&&mark>0&&forecast>0))return null;
    return (forecast*(mark+claims)/base-claims)/mark-1;
  }
  function entryRisk(t,r,b){
    if(!r.band||!(r.price>0)){
      const reason=make('div','entry-hold');
      reason.append(make('strong','','Why the price comparison is missing'),make('p','',b.hold||'There is no usable dated price.'));
      return reason;
    }
    const mark=r.price,cash=x=>money(x,r.currency),lo=r.band[0];
    const model=b.model||r.named||data.valuations[t]?.model;
    const basis=b.model?.forecast??model?.basis;
    const claims=r.named?.claims??b.claims??0;
    const downside=r.named?r.stress:(basis*.85)*(model.exit*.8)-claims;
    const from=p=>pct(lo/p-1);
    const result=make('div','entry-risk');
    result.append(make('h4','','What could waiting cost?'));
    const rows=make('div','entry-values');
    rows.append(cell('At '+cash(mark),from(mark),'To the lower estimate'),
      cell('If the price rises 10% first',from(mark*1.1),'From '+cash(mark*1.1)+' to the same estimate'),
      cell('Named case under stress',pct(Math.max(0,downside)/mark-1),'Stress value '+cash(Math.max(0,downside))));
    const detail=make('p','meta','Lower 12-month estimate '+cash(lo)+'. The 10% rise is illustrative. Same exit date, excluding dividends, taxes and interest while waiting. '+
      (r.named?'Stress uses the issuer’s downside assumptions.':'Stress cuts the named operating forecast by 15% and the exit multiple by 20%, with fixed net claims and a zero equity floor.')+
      ' Stress can still show a gain. Actual losses could be larger.');
    const margin=lo/mark-1;
    const above=mark>r.band[1];
    const base=r.named?.base??b.base;
    const keep=base>0?basis*(mark+claims)/base-claims:null;
    let message='';
    if(r.decision==='Skip'){
      message='I would pass at the dated mark. '+(above?'Even the higher estimate is '+pct(r.band[1]/mark-1)+' from that price.':'The business risk can overwhelm the apparent upside.');
    }else if(above){
      message='I would need a stronger forecast to justify this price. Even the higher estimate is '+pct(r.band[1]/mark-1)+' from the mark.';
    }else if(margin>0){
      message='A '+(margin*100).toFixed(1)+'% rise would use up the upside to the lower estimate. ';
      if(Number.isFinite(keep)){
        message+=b.shared?'Both methods use the same operating forecast, so agreement on value offers little protection against a forecast error.':
          keep<=mark?'The named forecast at an unchanged multiple gives '+cash(keep)+'. The upside depends on investors paying more per dollar of '+({'P/E':'earnings','P/FCF':'free cash flow','P/B':'book value','P/OCF':'operating cash','P/S':'sales','EV/EBITDA':'EBITDA'})[b.metric||model.metric]+'.':
          'With the starting multiple unchanged, the named forecast implies '+cash(keep)+' ('+pct(keep/mark-1)+').';
      }
    }else{
      message='The mark falls within the valuation range. One values the business at '+cash(lo)+' and the other at '+cash(r.band[1])+'.';
    }
    result.append(make('p','entry-judgment',message),rows,detail);
    return result;
  }
  function opposingView(t){
    const z=data.outlooks.reassessment?.challenges?.[t];
    if(!z)return null;
    const box=note('The strongest objection',z.challenge);
    if(z.url)box.append(external(z.label,z.url));
    return box;
  }
  function repeatCheck(t,r,b){
    const check=b.recheck,k=check?.blind;
    if(!k)return null;
    const label='Independent valuation check · '+stamp(data.outlooks.reassessment.date);
    const result=panel(label);
    if(Number.isFinite(check.sensitivity)){
      const forecast=b.base*(1+k.growth/100);
      const old=record(t).previous||record(t);
      result.append(make('p','',k.metric+' · '+money(forecast,r.currency)+' per share × '+figure(k.exit)+'×'+(b.claims?' less '+money(b.claims,r.currency)+' in net claims per share':'')+' = '+money(check.sensitivity,r.currency)+'. '+(check.belowAll?'The mark was below all three estimates.':'The three estimates did not all exceed the mark.')),
        make('p','meta','Compared with '+money(old.price,old.currency)+' on '+stamp(old.priceDate)+'. '+k.confidence+' confidence. '+(k.sharedForecast?'The operating forecast is shared. Only the multiple varies. ':'')+'This sensitivity leaves the original range intact.'));
    }else result.append(make('p','','The independent analyst withheld an estimate.'));
    result.append(make('p','',k.reason),make('p','',k.caveat),make('p','meta','The analyst saw rounded business ratios without identifiers, prior calls or prices and reported no recognition. '+(k.additionalReview?'This case received an additional individual check.':'This was a systematic comparison.')));
    return result;
  }
  function entryCase(c,inIndex=false){
    const t=c.ticker,r=effective(c),b=data.notebook[t],x=entryFor(t);
    if(r?.sessionReview)return freshCase(c);
    if(!x)return null;
    const area=make('section','entry-case');
    const f=data.research[t]||data.forecasts[t];
    const horizon=({NVDA:'January 2027',HAS:'Q4 2026',META:'Q4 2026'})[t]||(f?'Through '+forecastWindow(f):'12–24 months');
    const level=(({NVDA:'medium',HAS:'low',META:'low'})[t]||f?.confidence||b.confidence||'Unspecified').toLowerCase();
    area.append(make('div','eyebrow','Before the next report · '+stamp(data.outlooks.entry.asOf)),
      make('h3','',x.view),make('p','meta',horizon+' · '+level+' confidence in the business forecast'));
    if(x.read)area.append(make('p','entry-read',x.read));
    const columns=make('div','entry-signals');
    const opposite=opposingView(t);
    columns.append(opposite||note('What could break the case',x.breaks),note('Early operating test',x.signal));
    area.append(columns);
    if(opposite)area.append(note('What would change my mind',x.breaks));
    if(x.whyNow&&(inIndex||!priorities().includes(t)||topicFilter()==='crosscheck'))area.append(make('p','entry-reason',x.whyNow));
    area.append(entryRisk(t,r,b));
    const check=repeatCheck(t,r,b);
    if(check)area.append(check);
    if(r.previous){
      const signoff=data.outlooks.reassessment.signed[t],v=signoff.reconciliation;
      area.append(note('Why the rating changed',v.whyNow),note('Downside',v.loss),note('Why the models differ',v.disagreement),note('Exit test',v.exitRule),
        listLinks([...r.priceSources,...signoff.named.sources.map(url=>({label:'Named valuation source',url})),...v.sources.map(url=>({label:'Independent check',url}))]));
    }
    const refs=make('div','links');
    if(b.latest?.[1]&&b.cik){
      const acc=b.latest[1];
      refs.append(external('Filing · '+stamp(b.filed),'https://www.sec.gov/Archives/edgar/data/'+b.cik+'/'+acc.replaceAll('-','')+'/'+acc+'-index.htm'));
    }
    const sources=data.outlooks.focus[t]?.sources||f?.sources||r.named?.sources||[];
    const known=new Set();
    for(const z of [...(x.sources||[]),...sources.slice(0,2)])if(!known.has(z.url)){
      refs.append(external(z.label,z.url));known.add(z.url);
    }
    const original=panel('Original test and sources · '+stamp((r.previous||r).asOf),
      make('p','',r.next),make('p','meta','The early signal is something to investigate. Only a matched result can settle the original test. A price alert alone prompts a review.'),refs);
    const q=data.outlooks.closing?.quotes?.[t],prior=record(t);
    if(q&&r.atClose){
      area.append(make('p','meta','December 22 price comparison only. The rating and assumptions remain dated '+stamp(prior.asOf)+'. The earlier record used '+money(prior.price,prior.currency)+' on '+stamp(prior.priceDate)+'.'),closingSources(q));
    }
    area.append(original);
    return area;
  }
  const whyWait=v=>v?.watch?.reason==='Proof' && v.screen.upside<0 ? 'Both' : v?.watch?.reason;
  const watchMatches=c=>selected!=='Watch'||!el('watch-filter').value||(recommendations()[c.ticker]?.wait||effective(c)?.wait||whyWait(factsFor(c)))===el('watch-filter').value;
  const publication=e=>e.source==='pulse' && e.published?.endsWith('T00:00:00Z') ? e.published.slice(0,10) : e.published;
  const reportDay=e=>isDay(publication(e))?publication(e):isoDay.format(new Date(publication(e)));
  const timing=(c,e)=>!e.published?'Undated':reportDay(e)===c.reviewDate?'Review day':reportDay(e)>c.reviewDate?'After review':'Before review';
  const anchor=(label,hash)=>{
    const a=make('a','case-link',label);
    a.href=hash;
    return a;
  };
  const caseHash=c=>'#case-'+c.ticker+'-'+c.lead.id;
  function thesisCheck(c){
    const box=make('article','evidence'), study=data.studies[c.lead.id];
    box.append(make('p','meta',c.ticker+' · '+stamp(c.eventDate)+' · Checked '+stamp(c.reviewed)),
      make('h3','',c.observed),make('p','',c.verdict+' · '+(study?.finding||c.outcome)),
      external(c.source.label,c.source.url),anchor('Review the evidence →',caseHash(c)));
    return box;
  }
  function openTest(c){
    const v=factsFor(c), item=make('details','open-test');
    const x=data.research[c.ticker];
    if(useLocal(c)){
      const d=localCall(c);
      item.append(make('summary','',d.symbol+' · '+d.decision+' · Operating test'),
        make('p','meta',stamp(d.asOf)),make('p','',d.next),anchor('See '+d.symbol+' analysis →','#review-'+d.symbol));
      return item;
    }
    if(c.indexOnly||record(c.ticker)?.sessionReview){
      item.append(make('summary','',c.ticker+' · '+c.decision+' · Operating test'),
        make('p','meta',stamp(c.reviewDate)),make('p','',c.trigger),anchor('See '+c.ticker+' analysis →','#review-'+c.ticker));
      return item;
    }
    if(effective(c)?.named){
      const r=effective(c);
      item.append(make('summary','',c.ticker+' · '+r.decision+(alertReached(c,v)?' · Review alert reached':' · Operating test')),
        make('p','meta',stamp(r.asOf)),make('p','',x?.view||data.briefs[c.ticker].judgment),make('p','',r.next),
        anchor('See '+c.ticker+' evidence →','#review-'+c.ticker));
      return item;
    }
    if(x){
      item.append(make('summary','',c.ticker+' · Operating test'),
        make('p','meta',stamp(x.asOf)+' to '+forecastWindow(x)),make('p','',x.view),make('p','',x.test),
        anchor('See '+c.ticker+' evidence →','#review-'+c.ticker));
      return item;
    }
    const f=data.forecasts[c.ticker];
    const mark=effective(c),after=mark.entryClose&&mark.priceDate>mark.asOf;
    const level=mark.alert??v.audit.alert, reports=recent(c).length;
    const cue=!level?'No numeric alert':!after?'Awaiting verified close':
      alertReached(c,v)?'Review price reached':'Outside alert';
    item.append(make('summary','',c.ticker+' · '+cue+' · '+reports+' '+(reports===1?'report':'reports')),
      make('p','meta','Business forecast · '+stamp(f.asOf)+' to '+forecastWindow(f)),
      make('p','',f.prediction),make('p','','Disproof · '+f.disproof),
      make('p','meta',c.decision+' · '+stamp(c.reviewDate)),make('p','',c.trigger));
    if(data.briefs[c.ticker]){
      const b=data.briefs[c.ticker];
      item.append(note('Near-term prediction',b.judgment),note('What to test',b.test.body));
    }
    if(data.variants[c.ticker])item.append(make('p','',data.variants[c.ticker]));
    if(data.earlier[c.ticker].testNote)item.append(make('p','unresolved',data.earlier[c.ticker].testNote));
    if(level)item.append(make('p','',displayedPrice(mark)+
      '. Review '+(c.decision==='Buy'?'above ':'at or below ')+money(level,c.currency)+'.'));
    item.append(make('p','meta','A closing price only tests the price condition.'),
      anchor('See '+c.ticker+' evidence →','#review-'+c.ticker));
    return item;
  }
  const inBook=t=>!!(data.fund?.cases?.[t]||data.fund?.coverage?.picks?.[t]);
  const publicRows=()=>(data.reviewLoop?.records||[]).filter(r=>!data.fund||inBook(r.ticker)&&r.reviewed>=data.fund.started);
  // A second operating question never changes the status of the signed test.
  const isCaseReview=r=>r.action==='Case review'&&r.judgment==='Context';
  const reviewRows=()=>publicRows().filter(r=>!isCaseReview(r));
  const caseReviews=t=>publicRows().filter(r=>r.ticker===t&&isCaseReview(r)).sort((a,b)=>b.reviewed.localeCompare(a.reviewed));
  const currentReview=t=>caseReviews(t).find(r=>r.reviewed===data.reviewLoop.reviewed);
  const reviewDay=stampValue=>stamp(isoDay.format(new Date(stampValue)));
  const reviewLocal=t=>({TSM:'2330.TW',ASX:'3711.TW'})[t]||t;
  const reviewActive=r=>!!r.key&&data.reviewLoop?.open?.[r.ticker]===r.key;
  const reviewOrder=(a,b)=>Number(reviewActive(b))-Number(reviewActive(a))||
    (b.reviewed||'').localeCompare(a.reviewed||'')||Number(b.action==='Reopen')-Number(a.action==='Reopen')||
    (b.event||'').localeCompare(a.event||'')||a.ticker.localeCompare(b.ticker);
  function reviewMark(t){
    const marks=data.reviewLoop?.marks,symbol=reviewLocal(t),row=marks?.rows?.[symbol];
    if(!row||!Number.isFinite(row.close))return null;
    const cash=n=>money(n,symbol.endsWith('.TW')?'TWD':record(t)?.currency||'USD');
    return make('p','loop-mark',symbol+' · '+stamp(marks.date)+' close '+cash(row.close)+
      (Number.isFinite(row.prior)?' · '+stamp(marks.previous)+' close '+cash(row.prior):'')+
      ' · Price comparison only');
  }
  function reviewNote(r,withLink=true){
    const item=make('details','loop-note'+(reviewActive(r)?' loop-active':''));
    const summary=make('summary'),title=make('span','loop-line'),a=r.original||{};
    const action=reviewActive(r)?'Reopen case':r.action==='Reopen'?'Reopening requested':r.action;
    title.append(make('strong','',r.ticker),make('span','loop-action',action),
      make('span','meta',({Supports:'Supports the case',Challenges:'Challenges the case',Resolves:'Test resolved',Context:'Context'})[r.judgment]||r.judgment),
      make('span','meta',stamp(r.event)));
    summary.append(title,make('span','loop-preview',secondLook[r.key]?.[0]||r.effect));
    item.append(summary);
    // Build the full comparison only when the reader opens an assessment.
    item.addEventListener('toggle',()=>{
      if(!item.open||item.children.length>1)return;
      const content=make('div','loop-body');
      if(secondLook[r.key])content.append(note('Scout interpretation · Dec 24, 2026',secondLook[r.key][1]));
      content.append(note('Original test'+(a.date?' · '+stamp(a.date):''),(a.decision?a.decision+' · ':'')+(a.test||'No dated test recorded.')));
      if(a.prediction&&a.prediction!==r.prediction)content.append(note('Original prediction',a.prediction));
      if(a.date&&r.event<=a.date)content.append(make('p','loop-warning',r.event===a.date?
        'The event and original review share a date. Their order is uncertain, so this counts only as context.':
        'The event predates the original review. Later publication cannot confirm the prediction.'));
      content.append(note('What happened · '+stamp(r.event),r.finding),
        make('p','meta','Published '+stamp(r.publication)+' · First seen '+stamp(r.firstSeen)+' · Reviewed '+stamp(r.reviewed)+' · Toronto time'),
        note('Effect on the case',r.effect),note('What could point the other way',r.counter),
        note('Operating prediction · '+(r.confidence||'Unspecified')+' confidence',r.prediction),
        note('Next check · '+stamp(r.due),r.next));
      const mark=reviewMark(r.ticker);
      if(mark)content.append(mark);
      if(r.key==='99516145fffe47d3267e2455')content.append(external('LITEON Q3 call · Oct 30, page 3','https://www.liteon.com/upload/media/ir/conference/2026/Presentation/2301-TW_Transcript_2026-10-30.pdf'));
      const sources=(r.sources||[]).map((url,i)=>{
        const link=external('',url);
        return {label:(i+1)+' · '+(link.hostname?.replace(/^www\./,'')||'Source'),url};
      });
      content.append(listLinks(sources));
      if(withLink&&directoryByTicker.has(r.ticker))content.append(anchor('Open '+r.ticker+' case →','#review-'+encodeURIComponent(r.ticker)));
      item.append(content);
    });
    return item;
  }
  function reviewQueue(){
    return make('p','meta','A follow-up is pending. The last published assessment still applies.');
  }
  function reviewStream(matching,restrict,filter,source,later){
    const root=el('review-loop'),log=data.reviewLoop;
    root.replaceChildren();
    root.hidden=!log||mode==='macro'||el('signals').hidden;
    if(root.hidden)return;
    const exact=filter&&aliases.get(filter.toUpperCase());
    const included=t=>exact?t===exact&&(!restrict||matching.has(t)):
      matching.has(t)||(!restrict&&(!filter||t.toLowerCase().includes(filter)));
    const selectedReports=r=>(!later&&!source)||reportsFor(r.ticker).some(e=>
      (!source||e.source===source)&&(!later||later.get(r.ticker)?.has(e.id))&&r.reports?.includes(e.id));
    const rows=reviewRows().filter(r=>included(r.ticker)&&selectedReports(r)).sort(reviewOrder);
    const receipt=log.receipt||{},gaps=log.gaps||[],missing=log.missing||[];
    const top=make('div','loop-top');
    top.append(make('h3','','Evidence review'),make('span','meta',intake.label+' · '+stamp(data.asOf)+' · Toronto'));
    root.append(top,make('p','loop-counts',(log.screened?.length||0)+' issuers screened · '+(log.verified??0)+
      ' new verified notes · '+Object.keys(log.open||{}).length+' cases to reopen'),
      make('p','meta','Feed snapshot '+stamp(data.asOf)+' · Toronto. These research checks leave published ratings unchanged.'));
    const audit=panel('Coverage and sources · '+gaps.length+' evidence gaps · '+missing.length+' missed searches',
      make('p','meta','Research task model · '+(log.model||'Unavailable')),
      make('p','','Initial analysis '+(receipt.analyst??0)+' · Independent challenges '+(receipt.challenger??0)+
        ' · Reconciliations '+(receipt.reconcile??0)+' · Verification checks '+(receipt.verify??0)),
      make('p','meta','Coverage counts span the full screen. Only notes with cited evidence count as verified. Times use Toronto. A first observation can coincide with the review when there is no linked report.'));
    if(gaps.length)audit.append(note('Evidence gaps',gaps.join(', ')));
    if(missing.length)audit.append(note('Missed searches',missing.join(', ')));
    if(log.closes)audit.append(make('p','meta','North American closes verified · '+Object.keys(log.closes.rows).length+' of '+log.closes.requested.length+' requested.'));
    if(log.marks?.status)audit.append(make('p','meta','Taiwan price check · '+log.marks.status+' · '+Object.keys(log.marks.rows||{}).length+' listings'));
    root.append(audit,make('h4','loop-label','Verified notes in this selection · '+rows.length));
    const featured=rows.filter(r=>reviewActive(r)||r.judgment!=='Context').slice(0,4);
    const archive=rows.filter(r=>!featured.includes(r));
    for(const r of featured)root.append(reviewNote(r));
    if(archive.length)root.append(panel('Other verified assessments ('+archive.length+')',...archive.map(r=>reviewNote(r))));
    if(!rows.length)root.append(make('p','meta','No verified notes match these filters.'));
  }
  // Editorial interpretations use only the linked case's evidence. They expire on
  // supersession. These do not count as new releases, scored forecasts or decisions.
  const secondLook={
    '9613d74a614e798858f599df':['A better margin could hide fewer purchases by plumbers.',
      'Moving BrassCraft out changes which sales count. I would give the remaining business credit for stronger pricing only if comparable plumbing sales also hold up. The risk is that Behr needs more shelf space and promotions just to replace the profit that left.'],
    '6981d07766464f95e1d86d3c':['Marathon can report busier refineries while selling less fuel.',
      'Local buyers can keep using the same plants after the sale. A smaller capacity denominator could raise utilization without winning back a single barrel. I would compare output and margin at the retained sites before assuming the sale improved operating performance.'],
    '04777690c5a183d64fa7928d':['The first sign of trouble could come before a satellite flies.',
      'Viasat may have to pay a supplier ahead of its own customer milestones. A timing gap can raise borrowing even on profitable work. For each 10% of the $591 million bus order due before customer cash arrives, the temporary funding need would be about $59 million before offsets. The payment schedule is unknown.'],
    '99516145fffe47d3267e2455':['Power bundles could win orders and still consume cash.',
      'Qualifying backup power with the rack makes a second supplier harder to introduce. It also puts more inventory on Lite-On’s balance sheet if customers delay acceptance. Inventory rose NT$11 billion in Q3 and short-term bank loans rose NT$10.5 billion. I would check whether the next shipment releases that cash. Shares transferred to employees can return to circulation.'],
    'f106dd6c0040a3f737d9aee0':['Nike needs retailers to buy the second shipment at full price.',
      'A store can clear old shoes at a discount without placing another order. Inventory fell more slowly than sales in the later quarter. I would trust a recovery in full-price footwear reorders more than a small gross-margin gain from changes in product mix.'],
    '926e18b1ce3503b38234c20a':['NRG could earn less even after winning a higher price.',
      'The smaller contracted volume more than offsets the higher capacity rate. The question is how much replacement power the retail business will have to buy. Hedges could soften the effect, and these future auction receipts cannot settle the near-term household retention test.'],
    'f1c02c53b92523d0b8619eb6':['A new line starts costing money before it qualifies for production.',
      'If customers run qualification in stages, idle equipment can absorb cash between orders. A milder seasonal sales drop would be encouraging only if cash after equipment purchases also improves. A higher lending ceiling alone tells us little about actual spending.'],
    '86a250e98f473dbde7b8f06b':['An acquired spare-parts catalogue can mask slowing repeat orders.',
      'A grounded plane makes a fast, approved replacement valuable. The advantage weakens if shops repair parts instead. I would compare aftermarket sales per flight excluding the acquired lines before attributing growth to pricing power.'],
    '54ba9da54a535e9d4033c268':['The installer’s van matters more than the reported group margin.',
      'A homeowner replacing a broken tank usually takes what the installer can source quickly. I would look for North American sales outgrowing industry shipments without a margin concession. Removing China from the comparison could make the group look stronger even if installers switch brands.'],
    'cfe20deb94b6bb51c26c5ec7':['An employer can renew payroll and still spend less with Paychex.',
      'Payroll is hard to interrupt. Benefits, hiring tools and additional paid services are easier to defer. If the customer count holds while paid services per employer stall, apparent retention will overstate the durability of growth.']
  };
  const editorialCases={
    INTU:{
      title:'QuickBooks can earn more fees per customer. How much will Intuit keep?',
      original:'Changing an AI assistant is easy. Moving payroll, bank rules and the accountant’s workflow is costly. The Buy case assumed payroll and payment growth without relying on free users converting.',
      takeaway:'Higher payment volume added fees, but rising costs absorbed most of the increase. Payroll remains the stronger reason to own the business.',
      claim:'Through July 2027, I expect more firms to take payments inside QuickBooks to avoid matching invoices to bank deposits by hand. That can lift fee revenue even with slow subscriber growth. A rival could take the payment and send QuickBooks the completed entry.',
      clue:'In the quarter ended October 2026, payments revenue rose US$62m year over year and online payments costs rose US$55m. The difference was US$7m. In the October 2025 quarter it was US$48m, from increases of US$58m and US$10m. These differences exclude other costs.',
      economics:'The original model already included fees. Extra upside needs more profit from each customer than that model assumed. The 2026 quarter gives me more conviction in payroll, where revenue grew US$76m and online payroll costs rose US$23m. Higher prices and mix also helped.',
      test:'By July 2027, look for more payment customers, higher volume per customer and a wider gap between revenue growth and cost growth in dollars. If costs keep absorbing the extra fees, I would drop the payment upside. Track paid payroll adoption separately from price increases.',
      prior:'Paid online tax return volume during filing season remains unresolved. Payment activity cannot answer that question.',
      hurdle:'At the US$278.02 close used in the review, holding the 18× exit multiple fixed gives US$15.45 of earnings per share at the same price. Scout modeled US$22.71 for FY2028. That calculation cannot tell us how investors value transaction fees separately.',
      confidence:'Medium',through:'2027-07-31'
    },
    EXPE:{
      original:'Banks can sell travel rewards through Expedia more cheaply than building their own network. The Buy case needs enough new travelers to outweigh the cost of moving existing ones to partner channels.',
      takeaway:'Partner bookings are growing, but each additional revenue dollar is contributing less than the previous average.',
      title:'Expedia may buy the same traveler twice.',
      claim:'Through June 2027, I expect bank rewards bookings to expand faster than the profit Expedia keeps. A traveler who used to book direct can switch to a points portal and still reserve the same hotel.',
      clue:'In Q3 2026, partner revenue rose from $1,392 million to $1,708 million. Adjusted segment EBITDA rose from $402 million to $470 million. Just 22 cents of each extra revenue dollar reached this measure of profit, below the previous 29-cent average.',
      economics:'The original Buy case relies on lower advertising costs. It works best for travelers Expedia would have paid to acquire. A returning guest who switches channels can cost Expedia a partner commission instead. The filing does not separate those groups.',
      test:'I would reverse this concern if partner profit keeps pace with revenue for two quarters through June 2027 while consumer bookings hold up. The past margin change alone cannot establish switching.',
      confidence:'Medium',through:'2027-06-30'
    },
    TSM:{
      original:'Combining wafer fabrication and assembly can reduce the risk of a missed product launch. That gives customers a reason to keep both steps with TSMC.',
      title:'The scarce product may be a reliable launch date.',
      claim:'Through June 2027, I expect some chip designers to keep assembly with TSMC as well as wafer production. Every extra handoff makes it harder to diagnose defects before a launch.',
      clue:'Other products rose from 13.0% to 18.4% of sales in Q3 2026. That category includes more than packaging. The December 23 filing also groups packaging with other capacity, so it cannot establish how much assembly work customers have booked.',
      economics:'A wafer-only forecast misses a second sale on the same design. That advantage shrinks if a specialist can package the next generation just as reliably, or if early production defects consume the extra fee.',
      test:'By June 2027 look for repeat designs using both steps and stable margins as capacity fills. Wafer wins accompanied by assembly moving elsewhere would weaken the case.',
      confidence:'Medium',through:'2027-06-30'
    },
    '2360.TW':{
      title:'Chroma’s next sale depends on factory bottlenecks.',
      claim:'By June 2027 I expect some buyers to add test stations where waiting for a shared machine delays shipments. I have low confidence because a lab installation says little about production use.',
      clue:'Chroma describes one 1,080 kW lab installation. Its Q3 presentation also shows strong semiconductor and photonics demand. Group sales therefore cannot tell us how quickly factories are adopting power tests. September trade receivables from unrelated customers rose faster than nine-month sales, which makes collections worth watching.',
      economics:'Test-equipment revenue depends on minutes spent testing each unit as well as the number shipped. Chroma’s cabinets work in parallel. A buyer could add one module or run tests overnight instead of ordering another full station.',
      test:'Look for a second production order, then check whether cash collections keep pace with equipment sales. More demonstrations without repeat orders would weaken the case.',
      confidence:'Low',through:'2027-06-30'
    },
    '2368.TW':{
      title:'The extra profit could come from fewer boards going in the bin.',
      claim:'Through June 2027 I expect repeat board designs to reduce scrap. A customer facing shipment delays has a reason to keep a qualified supplier even if a rival offers a lower unit price.',
      economics:'For every 100 boards started, moving from 90 to 93 usable boards would add three shippable units before new equipment. That is an illustration. Neither the actual yield nor the split between yield and a richer product mix is disclosed here.',
      test:'Compare first-half gross margin with the year before. Inventory growing faster than sales together with weaker margin would undermine this argument.',
      confidence:'Medium',through:'2027-06-30'
    }
  };
  const priorIntuitQuarter='https://www.sec.gov/Archives/edgar/data/896878/000089687825000048/intu-20251031.htm';
  function editorialView(c,rows){
    const t=c.ticker,activeRow=rows.find(reviewActive);
    const latest=rows.slice().sort((a,b)=>b.reviewed.localeCompare(a.reviewed))[0];
    const newer=activeRow&&latest.reviewed>activeRow.reviewed?latest:null;
    if(activeRow){
      const r=newer||activeRow,opinion=secondLook[r.key];
      return {title:opinion?.[0]||r.prediction,claim:opinion?.[1]||r.effect,clue:r.finding,
        economics:r.counter,test:r.next,through:r.due,confidence:r.confidence,open:true,
        when:opinion?'2026-12-24':r.reviewed,prior:activeRow.original?.test,
        sources:[...r.sources.map((url,i)=>({url,label:'Evidence '+(i+1)+' · '+stamp(r.publication)})),
          ...(r.key==='99516145fffe47d3267e2455'?[{url:'https://www.liteon.com/upload/media/ir/conference/2026/Presentation/2301-TW_Transcript_2026-10-30.pdf',label:'LITEON Q3 call · Oct 30, page 3'}]:[])]};
    }
    if(latest&&latest.reviewed===data.reviewLoop.reviewed&&latest.judgment!=='Context'&&latest.action!=='Price check'){
      return {title:latest.prediction,claim:latest.effect,clue:latest.finding,economics:latest.counter,
        test:latest.next,confidence:latest.confidence,through:latest.due,when:latest.reviewed,
        sources:latest.sources.map((url,i)=>({url,label:'Evidence '+(i+1)+' · '+stamp(latest.publication)}))};
    }
    const x=editorialCases[t];
    if(!x||(!record(t)&&!c.tw)||data.asOf.slice(0,10)>x.through||
       (latest&&latest.reviewed.slice(0,10)>'2026-12-24')||effective(c)?.asOf>'2026-12-24')return null;
    const filing=data.outlooks.closing?.reviews[t]?.review?.sources;
    const sources=t==='TSM'?[...data.research.TSM.sources.slice(0,3),
      {label:'6-K · Dec 23, 2026',url:'https://www.sec.gov/Archives/edgar/data/1046179/000104617926000884/tsm-monthend6kx20261223.htm'}]:
      filing?filing.map(s=>({label:s.title+' · '+stamp(s.date),url:s.url})):c.tw?.source?[c.tw.source]:[];
    if(t==='INTU')sources.push({label:'Prior October quarter · 10-Q, Item 2',url:priorIntuitQuarter});
    if(t==='2360.TW')sources.push(
      {label:'Chroma Q3 deck · p. 9',url:'https://www.chromaate.com/downloads/investors/pdf/quarterly_reports/2026/20261029_Q3_quarterly_reports_presentation_en.pdf'},
      {label:'Q3 accounts · pp. 5–9',url:'https://www.chromaate.com/downloads/investors/pdf/financial_reports/2026/2026Q3_consolidated_financial_report_en.pdf'});
    if(!sources.length)return null;
    return {...x,interpretation:true,when:'2026-12-24',clue:x.clue||c.tw?.fact,sources};
  }
  function thesisOrigin(c,x,rows,preview){
    const r=effective(c),opening=rows.find(reviewActive)?.original||rows[0]?.original;
    const dated=opening?.date||r?.asOf,decision=opening?.decision||r?.decision;
    const basis=x.original||opening?.prediction||r?.why||preview?.querySelector('.prediction')?.textContent;
    if(!basis||[x.title,x.claim].includes(basis.trim()))return null;
    return {label:'Original '+(decision?decision+' ':'')+'case'+(dated?' · '+stamp(dated):''),basis};
  }
  function point(label,body){
    const row=make('span','case-point');
    row.append(make('strong','',label),make('span','',body));
    return row;
  }
  function thesisPath(x,origin){
    const path=make('section','case-path');
    const kind=x.interpretation?'Interpretation of prior evidence':x.open?'Reopened case':'Evidence update';
    path.append(make('p','eyebrow',kind+'  /  '+stamp(x.when)+'  ·  '+x.confidence+' confidence'));
    if(origin)path.append(note(origin.label,origin.basis));
    path.append(make('h3','',x.interpretation?'What investors may miss':'How this affects the case'),make('p','case-claim',x.claim));
    const steps=make('div','case-steps');
    steps.append(note('What the evidence shows',x.clue),note(x.open?'The strongest challenge':'What changes the economics',x.economics),
      note('What to check by '+stamp(x.through),x.test));
    path.append(steps);
    if(x.hurdle)path.append(note('What the original price implied at a fixed multiple',x.hurdle));
    if(x.prior)path.append(make('p','meta','Original test still open · '+x.prior));
    path.append(listLinks(x.sources));
    return path;
  }
  function companyReviews(c,box){
    const log=data.reviewLoop,t=c.ticker;
    const studies=studyLinks(t);
    if(studies)box.addEventListener('toggle',()=>{
      if(box.open&&!studies.parentElement)(box.querySelector(':scope > .dossier')||box).prepend(studies);
    });
    if(!log)return box;
    const rows=reviewRows().filter(r=>r.ticker===t).sort(reviewOrder);
    const insight=editorialView(c,rows);
    const preview=box.querySelector('.forecast');
    const origin=insight&&thesisOrigin(c,insight,rows,preview);
    if(insight){
      if(preview){
        preview.replaceChildren(make('strong','prediction',insight.title));
        if(origin)preview.append(point(origin.label,origin.basis));
        const label=insight.interpretation?'Scout view':insight.open?'Reopened':'Update';
        preview.append(point(label+' · '+stamp(insight.when),insight.takeaway||insight.claim));
      }
      box.dataset.featured=insight.open?'reopened':'case';
    }
    box.addEventListener('toggle',()=>{
      const body=box.querySelector(':scope > .dossier');
      if(!box.open||!body||body.querySelector(':scope > .loop-company'))return;
      const mark=reviewMark(t),area=make('section','loop-company');
      const queued=log.pending?.includes(t);
      if(!rows.length&&!insight)return;
      area.append(make('h3','','Evidence review · '+t));
      if(mark&&!rows.length)area.append(mark);
      if(queued)area.append(reviewQueue());
      if(rows.length&&!rows.some(r=>r.reviewed===log.reviewed)&&rows.some(reviewActive))
        area.append(make('p','meta','Carried forward from '+stamp(rows[0].reviewed)+'. The original test remains open.'));
      if(log.gaps?.includes(t)||log.missing?.includes(t))area.append(make('p','loop-warning','Source coverage is incomplete for this issuer.'));
      for(const r of rows)area.append(reviewNote(r,false));
      if(rows.length)body.prepend(area);
      if(insight&&!body.querySelector(':scope > .case-path'))body.prepend(thesisPath(insight,origin));
    });
    return box;
  }
  // A mention is not an assessment. Keep the original feed for source auditing
  // and build a separate view containing only reviewed (report, issuer) pairs.
  let assessedReports=[], issuerReports=new Map();
  const reportsFor=t=>issuerReports.get(t)||[];
  const matchedStudy=(e,t)=>data.cases.find(c=>c.follow===t&&c.lead.id===e.id&&
    c.lead.title===e.title&&c.lead.published===e.published);
  const matchedCorrection=(e,t)=>data.briefs[t]?.recheck&&data.briefs[t].sources.some(s=>s.url===e.url);
  const matchedImpact=(e,t)=>data.impacts.find(x=>x.tickers.includes(t)&&x.reports.some(report=>report.id===e.id));
  function indexAssessedReports(){
    const notes=new Map();
    for(const r of reviewRows()){
      if(!notes.has(r.ticker))notes.set(r.ticker,new Set());
      for(const id of r.reports||[])notes.get(r.ticker).add(id);
    }
    assessedReports=[];
    issuerReports=new Map();
    for(const e of data.events){
      const tickers=e.tickers.filter(t=>notes.get(t)?.has(e.id)||matchedStudy(e,t)||matchedCorrection(e,t)||matchedImpact(e,t));
      if(!tickers.length)continue;
      assessedReports.push({...e,tickers});
      for(const t of tickers){
        if(!issuerReports.has(t))issuerReports.set(t,[]);
        issuerReports.get(t).push({...e,tickers:[t]});
      }
    }
  }
  function explainReport(event,node,tags) {
    const assessments=reviewRows().filter(r=>r.reports?.includes(event.id)&&event.tickers.includes(r.ticker)).sort(reviewOrder);
    if(assessments.length){
      node.append(make('p','loop-label','Scout · Verified evidence'),...assessments.map(r=>reviewNote(r,tags)));
    }
    for(const amended of event.tickers.filter(t=>matchedCorrection(event,t))){
      node.append(make('p','signal-reading',data.briefs[amended].recheck),anchor(amended+' · Read the corrected case →','#review-'+amended));
    }
    for(const linked of new Set(event.tickers.map(t=>matchedStudy(event,t)).filter(Boolean))){
      const study=data.studies[linked.lead.id];
      if(study)node.append(make('p','signal-reading',study.finding));
      node.append(anchor(linked.ticker+' · '+linked.verdict+' · See thesis check →',caseHash(linked)));
    }
    for(const checked of new Set(event.tickers.map(t=>matchedImpact(event,t)).filter(Boolean)))node.append(impactView(checked));
  }
  let step=0, opinion='';
  const pick=()=>data.cases.find(c=>caseHash(c)===el('case-choice').value)||data.cases[0];
  function caseMenu() {
    const select=el('case-choice'), last=select.value;
    select.replaceChildren();
    for(const c of data.cases)select.add(new Option(c.ticker+' · '+c.company+' · '+compactDay(c.eventDate),caseHash(c)));
    const previous=data.cases.find(c=>caseHash(c)===last);
    const example=previous||data.cases.find(c=>data.studies[c.lead.id]?.scale);
    if(example)select.value=caseHash(example);
    showStep(step);
  }
  function showStep(index,focus=false){
    step=index;
    const c=pick(), body=el('case-content');
    if(!c)return;
    const controls=[...el('case-steps').children];
    controls.forEach((button,i)=>button.setAttribute('aria-pressed',String(i===step)));
    const short=(d,t)=>d+(t?' · '+money(t,c.currency)+' target':'');
    const headline=make('h3'), left=make('div'), right=make('div','case-side'), foot=make('div','case-actions');
    const main=make('div','case-main');
    const action=(label,handler,cls='')=>{
      const b=make('button',cls,label);
      b.type='button';b.addEventListener('click',handler);return b;
    };
    left.append(headline);
    main.append(left,right);
    if(step===0){
      headline.textContent=c.company+' · '+short(c.prior,c.priorTarget);
      left.append(make('p','',c.test),external('Original review · '+stamp(c.baseline),c.record));
      right.append(make('h4','','Start with the original condition'),
        make('p','','Decide what evidence would change the call before looking at the headline. A price alert asks for a fresh review.'));
      if(c.baseline===c.eventDate)right.append(make('p','meta','The review and event share a date. This example cannot establish that the review came first.'));
    }else if(step===1){
      headline.textContent=c.lead.title;
      left.append(make('p','',c.observed), external(c.source.label,c.source.url));
      for(const [label,date] of [['Event',c.eventDate],['Reported',c.lead.published],['First seen',c.lead.firstSeen]]){
        right.append(make('strong','',label),make('p','',stamp(date)));
      }
      right.append(make('p','meta','Times shown in Toronto'));
    }else if(step===2){
      headline.textContent='What does the evidence tell you?';
      left.append(make('p','',c.observed),make('p','meta',c.test));
      const group=make('div','answers');
      const feedback=make('div','reading');
      feedback.setAttribute('aria-live','polite');
      function answer(value){
        opinion=value;
        for(const b of group.children)b.setAttribute('aria-pressed',String(value===b.textContent));
        feedback.replaceChildren();
        if(value)feedback.append(make('strong','','Scout’s reading · '+c.verdict),make('p','',c.outcome));
      }
      for(const value of ['Supports','Challenges','Context','Resolved'])group.append(action(value,()=>answer(value)));
      left.append(group,feedback);
      answer(opinion);
      right.append(make('h4','','How it could affect the price'), make('p','',c.impact),
        make('p','meta','Choose a reading to compare it with Scout’s. Your choice stays on this page.'));
    }else{
      headline.textContent=c.prior+' → '+short(c.decision,c.target);
      left.append(make('p','meta','Reviewed '+stamp(c.reviewed)+' · '+c.verdict),
        make('p','',c.outcome));
      if(c.model)left.append(make('p','',c.model),
        make('p','meta','Blind estimate · '+(c.blind?money(c.blind,c.currency):'Withheld at review')));
      left.append(external(c.source.label,c.source.url));
      right.append(make('h4','','What to check next'),make('p','',c.next),
        anchor('Open '+c.follow+' review →','#review-'+c.follow));
    }
    if(step>0)foot.append(action('Back',()=>showStep(step-1,true)));
    foot.append(action(['See the report →','Assess the evidence →','See the decision →','Start again'][step],()=>{
      if(step===3)opinion='';
      showStep((step+1)%4,true);
    },'advance'));
    body.replaceChildren(main,foot);
    if(data.studies[c.lead.id] && (step===1 || step===2)){
      body.append(studyView(c));
    }
    if(focus){headline.tabIndex=-1;headline.focus({preventScroll:true});if(el('case-steps').getBoundingClientRect().top<0)el('case-steps').scrollIntoView();}
  }
  function signalLine(event, tags) {
    const node = make('li', 'event');
    const source = publishers.get(event.source);
    const meta = make('div', 'event-meta');
    meta.append(make('span', 'signal-kind', source?.kind || 'Publication'),
      make('span', 'meta', stamp(publication(event) || event.firstSeen)));
    const title = external(event.title, event.url);
    title.classList.add('event-link');
    const host = title.hostname?.replace(/^www\./, '');
    const via = host && event.source === 'pulse' ? host + ' via ' : '';
    const provenance = make('p', 'meta', via + (source?.name || event.source) +
      ' · First seen ' + stamp(event.firstSeen));
    if (!event.published) provenance.append(' · Publication time unknown');
    node.append(meta, title, provenance);
    if (event.source === 'pulse' && event.pulseReview) {
      const insight = make('p', 'pulse-reading', event.pulseReview.implication);
      const credit = make('span', 'meta');
      credit.append(external('Pulse AI Market', 'https://johnson-lee-v0.github.io/ai-news/'),
        ' · Reviewed ' + stamp(event.pulseReview.at));
      insight.append(credit);
      node.append(insight);
    }
    explainReport(event,node,tags);
    if (tags && event.tickers.length) {
      const links = make('div', 'tickers');
      for (const symbol of event.tickers) {
        if(!directoryByTicker.has(symbol))continue;
        const a = make('a', 'ticker-link', symbol);
        a.href = '#review-' + encodeURIComponent(symbol);
        links.append(a);
      }
      if (links.children.length) node.append(links);
    }
    return node;
  }
  function recent(c) {
    const reviewed=useLocal(c)?localCall(c).asOf:c.reviewDate||data.research[c.ticker]?.asOf;
    if(!reviewed)return [];
    return reportsFor(c.ticker).filter(e => {
      if (!e.published) return false;
      return reportDay(e)>=reviewed;
    });
  }
  function revisionSummary(c,v,expanded=false){
    const before=data.earlier[c.ticker], now=v.model, a=before.model;
    const box=make('section','change-note');
    const cash=x=>money(x,c.currency);
    const moved=c.target!==before.target, rerated=c.decision!==before.decision;
    const sameQuote=before.priceDate===c.priceDate && before.price===c.price;
    const title=moved?'Why the target changed':rerated?'Why the rating changed':'What the review changed';
    const decision=rerated?before.decision+' → '+c.decision:c.decision+' unchanged';
    const price=moved?'Target '+cash(before.target)+' → '+cash(c.target):c.target?'Target '+cash(c.target)+' unchanged':'No target';
    box.append(make('h4','',title),make('p','change-line',decision+'   ·   '+price));
    const when=sameQuote?'Both reviews used '+cash(c.price)+' from '+stamp(c.priceDate)+'.':
      'The review prices were '+cash(before.price)+' and '+cash(c.price)+'.';
    let why;
    if(before.margin!=null){
      const unit={'P/E':'net profit','P/FCF':'free cash flow','EV/EBITDA':'EBITDA'}[now.metric];
      const equiv=before.margin/100*now.exit;
      const change=c.target-before.target;
      const impact=Math.abs(change)<0.005?'The method changed with no change in the target.':
        'The revised assumptions '+(change>0?'added ':'removed ')+cash(Math.abs(change))+' per share.';
      why='Forecast sales stayed at '+cash(a.basis)+' per share. The old model used '+mul(a.exit)+' sales. '+
        'The new model assumes a '+before.margin+'% '+unit+' margin and '+mul(now.exit)+' '+now.metric+
        ', equivalent to '+mul(equiv)+(now.metric==='EV/EBITDA'?' enterprise value to sales':' sales')+
        (now.netDebtPerShare?(' before '+cash(Math.abs(now.netDebtPerShare))+(now.netDebtPerShare>0?' of net claims':' of net cash')):'')+'. '+impact;
    }else if(!moved && rerated){
      why='Scout changed its judgment without changing the target. The earlier test still needs its own evidence.';
    }else if(moved){
      why='Compare the original assumptions with the revised estimate below. The difference is a forecast revision.';
    }else why='Neither the decision nor the target changed in this comparison.';
    box.append(make('p','',when+' '+why));
    if(before.testNote && expanded)box.append(make('p','unresolved',before.testNote));
    else if(!before.testNote && (moved || rerated || before.trigger!==c.trigger))box.append(make('p','unresolved',
      'No pass of the earlier test was documented in this change. A new assumption leaves the old test open.'));
    const detail=expanded?box:panel('See the earlier condition and review records');
    detail.append(note('Earlier test · '+stamp(before.reviewDate),before.trigger));
    if(c.trigger!==before.trigger)detail.append(note('Revised test · '+stamp(c.reviewDate),c.trigger));
    if(c.reviewDate===before.reviewDate){
      detail.append(make('p','meta','Same review date. The order comes from the published versions. There is no intervening observation here that establishes a successful prediction.'));
    }
    if(c.reviewDate==='2026-12-22'){
      const root='https://github.com/johnson-lee-v0/thesis-scout/blob/';
      detail.append(listLinks([{label:'Earlier review · Dec 22, 4:38 pm Toronto',url:root+'e0e4a0a6bd/reviews.json'},
        {label:'Revised model · Dec 22, 5:03 pm Toronto',url:root+'b2c14f0c7a/assumptions.json'}]));
    }
    if(!expanded)box.append(detail);
    return box;
  }
  function priceHurdle(c,v) {
    const a=v.model;
    if(!a.metric || !a.exit || !a.basis)return null;
    const required=(v.price.price+a.netDebtPerShare)/a.exit;
    if(!(required>0))return null;
    const measure={'P/E':'earnings','P/FCF':'free cash flow','P/S':'sales','EV/EBITDA':'EBITDA','EV/adj. EBITDA':'adjusted EBITDA'}[a.metric];
    const diff=a.basis/required-1;
    const extra=a.netDebtPerShare?' after accounting for net claims':'';
    const cash=x=>money(x,c.currency);
    const box=make('div','price-test');
    box.append(make('h4','','What the price requires'),
      make('p','','At Scout’s '+mul(a.exit)+' exit multiple, '+cash(v.price.price)+' on '+stamp(v.price.date)+
        ' requires '+cash(required)+' of '+measure+' per share'+extra+'. The 12-month forecast is '+cash(a.basis)+
        ' ('+pct(diff)+' versus that hurdle).'),
      make('p','meta','This holds the multiple fixed. The market may be assuming a different multiple or a different outcome.'));
    return box;
  }
  function history(c) {
    const revisions = make('ol', 'timeline');
    const records = [c, ...(c.history || []).slice().sort((a,b) => Date.parse(b.date) - Date.parse(a.date))];
    const dates = new Set();
    for (const h of records) {
      const date = h.date || h.reviewDate;
      const key = [date, h.headline, h.decision, h.target, h.trigger, h.valuation].join('|');
      if (dates.has(key)) continue;
      dates.add(key);
      const row = make('li');
      row.append(make('p', 'meta', stamp(date) + ' · ' + h.reviewer));
      const signal = make('p', 'revision');
      signal.append(badge(h.decision), h.headline);
      row.append(signal, make('p', 'meta', '12-month target ' + money(h.target, c.currency)));
      if(h!==c && !h.valuation){
        const prev=data.earlier[c.ticker];
        if(h.date===prev.reviewDate && h.target===prev.target && prev.decision===h.decision)
          row.append(note('Earlier condition',prev.trigger));
        else row.append(make('p','meta','No valuation inputs were saved with this entry. The reason for any shift from here is unverified.'));
      }
      if (h !== c && h.trigger)row.append(note('Then watching',h.trigger),note('Risk at review',h.risk),note('Valuation at review',h.valuation));
      if (h !== c) row.append(listLinks([h.origin, ...(h.evidence || [])].filter(Boolean)));
      revisions.append(row);
    }
    const section = make('details', 'revisions');
    section.append(make('summary', '', 'Review history (' + dates.size + ')'), revisionSummary(c,factsFor(c),true),make('p','meta','Targets are dated research estimates. Repeated wording edits are grouped. Share prices have a separate date.'), revisions);
    return section;
  }
  const namesFor = c => data.themes.filter(g => g.tickers.includes(c.ticker));
  const factsFor = c => data.valuations[c.ticker];
  const ratioNames = {ps:'P/S', pe:'P/E', pfcf:'P/FCF', ev:'EV/EBITDA', pb:'P/B'};
  const mul = n => Number.isFinite(n) ? n.toFixed(2) + '×' : '—';
  const pct = n => Number.isFinite(n) ? (n > 0 ? '+' : '') + (100*n).toFixed(1) + '%' : '—';
  const compactDay = s => new Intl.DateTimeFormat('en-US', {month:'short',day:'numeric',timeZone:tz}).format(new Date(s+'T12:00:00Z'));
  function cell(name, value, detail, cls='') {
    const node = make('span','number '+cls);
    node.append(make('span','meta',name), make('strong','',value));
    if (detail) node.append(make('span','mini',detail));
    return node;
  }
  function panel(label, ...items) {
    const node = make('details','revisions');
    node.append(make('summary','',label),...items);
    return node;
  }
  function chart(v,key) {
    const stats = v.dispersion[key], {own,peer}=stats;
    const now = v.price.ratios[key], date = v.price.date;
    const points = v.inputs.history
      .filter(o=>o.day>=stats.fromDate && o.day<date && Number.isFinite(o[key]) && o[key]>0)
      .map(o=>[o.day,o[key]]);
    if (!points.length || !now) return null;
    points.push([date,now]);
    const name=ratioNames[key];
    const holder=make('div','ratio-figure');
    const legend=make('div','ratio-legend');
    legend.append(make('strong','own-key','● '+name+' '+mul(now)));
    if (own.sd!=null) legend.append(make('span','own-key','┄ Own mean '+mul(own.mean)+' ±1σ'));
    if (peer.median) legend.append(make('span','peer-key','◆ Peer median '+mul(peer.median)+' · n = '+peer.n));
    const ns=document.querySelector('svg').namespaceURI;
    function svg(tag,props,text){
      const node=document.createElementNS(ns,tag);
      for (const [k,n] of Object.entries(props)) node.setAttribute(k,String(n));
      if(text!=null)node.textContent=text;
      return node;
    }
    const graph=svg('svg',{viewBox:'0 0 490 176',role:'img',
      'aria-label':name+' history from '+stats.fromDate+' to '+date+'. '+
        points.map(([d,x])=>d+' '+mul(x)).join(', ')+(peer.median?'. Same-date peer median '+mul(peer.median):'')});
    const start=Date.parse(stats.fromDate), finish=Date.parse(date);
    const x=d=>68+(Date.parse(d)-start)/(finish-start)*395;
    const extent=points.map(p=>p[1]);
    if(peer.median)extent.push(peer.median);
    if(own.sd!=null)extent.push(Math.max(0,own.mean-own.sd),own.mean+own.sd);
    const low=Math.min(...extent), high=Math.max(...extent);
    const stepGuess=(high-low || high*0.4)/4;
    const factor=10**Math.floor(Math.log10(stepGuess));
    const step=[1,2,2.5,5,10].find(m=>m*factor>=stepGuess)*factor;
    const floor=Math.max(0,Math.floor(low/step)-(low===high?2:0));
    const ceil=Math.ceil(high/step)+(low===high?2:0);
    const y=value=>144-(value/step-floor)/(ceil-floor)*128;
    if(own.sd>0){
      const top=y(own.mean+own.sd);
      graph.append(svg('rect',{x:x(own.start),width:x(own.end)-x(own.start),y:top,
        height:y(Math.max(0,own.mean-own.sd))-top,fill:'#dcf0e8'}));
    }
    for(let i=floor;i<=ceil;i++){
      const pos=y(i*step);
      const value=i*step;
      const label=value>=10000?+(value/1000).toFixed(1)+'k':String(+value.toPrecision(5));
      graph.append(svg('line',{x1:63,x2:472,y1:pos,y2:pos,stroke:'#ccd9d4'}),
        svg('text',{x:57,y:pos+4,'text-anchor':'end'},label+'×'));
    }
    graph.append(svg('path',{d:'M68 16V144H472',stroke:'#6b817b',fill:'none'}));
    const year=d=>new Date(d).toLocaleDateString('en-US',{month:'short',year:'numeric',timeZone:'UTC'});
    graph.append(svg('text',{x:68,y:168},year(start)),
      svg('text',{x:266,y:168,'text-anchor':'middle'},year((start+finish)/2)),
      svg('text',{x:472,y:168,'text-anchor':'end'},year(finish)));
    if(own.sd!=null) graph.append(svg('line',{x1:x(own.start),x2:x(own.end),y1:y(own.mean),y2:y(own.mean),
      'stroke-dasharray':'6 4',stroke:'#46867c','stroke-width':1.8}));
    for(let i=1;i<points.length;i++){
      const [d,a]=points[i-1], [e,b]=points[i];
      const gap=(Date.parse(e)-Date.parse(d))/86400000>186;
      graph.append(svg('line',{x1:x(d),y1:y(a),x2:x(e),y2:y(b),stroke:'#00665e','stroke-width':2.6,
        'stroke-dasharray':gap?'3 5':'none'}));
    }
    if(peer.median){
      const marker=svg('path',{d:'M0 -6L6 0L0 6L-6 0Z',fill:'#643f91',transform:'translate(478 '+y(peer.median)+')'});
      marker.append(svg('title',{},'Peer median on '+date+' · '+mul(peer.median)));
      graph.append(marker);
    }
    points.forEach(([d,n],i)=>{
      const dot=svg('circle',{cx:x(d),cy:y(n),r:i===points.length-1?5:3.3,
        fill:'#00665e',stroke:'#fff','stroke-width':1});
      dot.append(svg('title',{},d+' · '+mul(n)));
      graph.append(dot);
    });
    holder.append(legend,graph);
    return holder;
  }
  function multiples(v) {
    const block=make('div','compares');
    const table=make('table','marks dispersion');
    table.setAttribute('aria-label','Valuation multiples, historical and peer comparisons');
    const head=table.createTHead().insertRow();
    ['Multiple','Now','Exit','Own · 5Y','Peers'].forEach((label,i)=>{
      const th=make('th',i===3?'own-key':i===4?'peer-key':'',label);
      th.scope='col';head.append(th);
    });
    const body=table.createTBody(), picker=make('div','ratio-picker'), plot=make('div','ratio-plot');
    const samples=make('div','ratio-samples');
    picker.setAttribute('role','group');picker.setAttribute('aria-label','Choose a multiple to chart');
    plot.setAttribute('aria-live','polite');
    const metrics=Object.entries(ratioNames).filter(([k])=>v.dispersion[k]);
    metrics.sort((a,b)=>Number(b[1]===v.model.metric)-Number(a[1]===v.model.metric));
    const zText=z=>Number.isFinite(z)?(z>0?'+':'')+z.toFixed(2)+'σ':'—';
    let sparse=false,small=false;
    function showChart(k){
      for (const button of picker.children)button.setAttribute('aria-pressed',String(button.value===k));
      plot.replaceChildren(chart(v,k));
    }
    for(const [k,name] of metrics){
      const active=v.model.metric===name;
      const mark=v.price.ratios[k], {own,peer}=v.dispersion[k];
      if(!mark&&!active&&!own.n&&!peer.n) continue;
      const tr=body.insertRow();
      if(active)tr.className='used';
      const th=make('th','',name);
      th.scope='row';tr.append(th);
      tr.insertCell().append(mul(mark));
      tr.insertCell().append(mul(active?v.model.exit:null));
      function comparison(stats,type,caution){
        const td=tr.insertCell();
        td.className=type+'-key';
        const valid=Number.isFinite(stats.z);
        const hint=caution && valid?'*':'';
        const delta=mark && stats.median?pct(mark/stats.median-1):'';
        const title=type==='own'?'Own history':'Same-date peers';
        const sample=type==='own' && stats.n?' · '+stats.start+' to '+stats.end:'';
        td.append(make('strong','',zText(stats.z)+hint));
        td.append(make('small','',stats.median?mul(stats.median):'n = '+stats.n));
        if(delta)td.append(make('small','',delta));
        td.title=title+' · n = '+stats.n+sample+' · Mean '+mul(stats.mean)+' · Standard deviation '+mul(stats.sd)+
          ' · Median '+mul(stats.median)+(valid?' · '+zText(stats.z):'');
      }
      comparison(own,'own',own.sparse);
      comparison(peer,'peer',peer.n<4);
      sparse ||= own.sparse && Number.isFinite(own.z);
      small ||= peer.n<4 && Number.isFinite(peer.z);
      const record=make('div','sample-record');
      const peers=Object.entries(v.relative.metrics[k]?.members||{}).map(([s,m])=>s+' '+mul(m));
      const dates=v.inputs.history.filter(o=>o.day>=v.dispersion[k].fromDate&&o.day<v.price.date&&o[k]>0)
        .map(o=>o.day+' '+mul(o[k]));
      record.append(make('strong','',name),
        make('div','own-key','Own · '+own.n+' observations · Mean '+mul(own.mean)+' · SD '+mul(own.sd)),
        make('div','meta',dates.join(' · ')||'No positive historical multiples in this window.'),
        make('div','peer-key','Peers · '+peer.n+' on '+v.price.date+' · Mean '+mul(peer.mean)+' · SD '+mul(peer.sd)),
        make('div','meta',peers.join(' · ')||'No matching peer multiples.'));
      samples.append(record);
      if(mark&&own.n){
        const button=make('button','',name);
        button.type='button';button.value=k;
        button.addEventListener('click',()=>showChart(k));
        picker.append(button);
      }
    }
    if(body.rows.length){
      block.append(table,make('p','meta','σ shows how many standard deviations the current multiple sits above (+) or below (−) the mean. Each cell also shows the median and the percentage difference from it.'));
      if(sparse||small)block.append(make('p','sample-alert','* '+[sparse?'Sparse or partial five-year history':'',small?'Fewer than four peers. A tight range can exaggerate the σ reading':''].filter(Boolean).join(' · ')+'. Treat these comparisons cautiously.'));
    } else block.append(make('p','meta','No comparable positive trailing multiples are available.'));
    if(v.inputs.ev && !v.price.ratios.ev) block.append(make('p','meta','Last EV/EBITDA was '+mul(v.inputs.ev)+' on '+v.inputs.asOf+'. Debt and share data are insufficient to reprice it.'));
    if(picker.children.length){
      const figure=make('div','ratio-frame');
      if(picker.children.length>1)figure.append(picker);
      figure.append(plot);
      showChart(picker.firstElementChild.value);
      block.append(figure);
    }
    if(body.rows.length){
      const info=make('p','meta','Each multiple uses positive trailing values only. Own history excludes the current close and needs three earlier dates. Peers exclude the company and need two other names at the same close. σ uses the sample standard deviation. A dash indicates an unused or unavailable value, too few observations or zero variation. The shaded band spans one standard deviation either side of the historical mean. Dotted segments bridge gaps longer than six months.');
      const group=make('p','meta',v.relative.basket?v.relative.basket+' · '+v.relative.caveat:'No defined peer group.');
      block.append(panel('Dates, peer companies and calculation',info,group,samples));
    }
    if(v.inputs.url)block.append(external('Source for financial inputs',v.inputs.url));
    if(v.inputs.earnings){
      const line=make('p','meta',v.inputs.earnings.method+' ');
      if(v.inputs.earnings.url)line.append(external('Earnings source',v.inputs.earnings.url));
      block.append(line);
    }
    return block;
  }
  function forecastWindow(view) {
    const end = new Date(view.asOf+'T12:00:00Z');
    end.setUTCDate(1);
    end.setUTCMonth(end.getUTCMonth()+view.months);
    return new Intl.DateTimeFormat('en-US',{month:'short',year:'numeric',timeZone:tz}).format(end);
  }
  function evidenceFirst(c) {
    const f=data.forecasts[c.ticker], block=make('section','business-test');
    const confidence={
      Low:'The behaviour is plausible, but direct evidence is limited.',
      Medium:'The business evidence supports the mechanism. The outcome still depends on customer decisions.',
      High:'Repeated observations support the behaviour. Check whether the conditions that produced it persist.'
    };
    block.append(make('p','eyebrow',(covered(c)?'Business forecast':'Discovery hypothesis')+' · '+stamp(f.asOf)),
      ...(f.basis ? [note('What the evidence shows',f.basis)] : []),
      note('Independent challenge',f.challenge),
      note('What would change our mind by '+forecastWindow(f),f.disproof),
      ...(!f.basis ? [make('p','meta',f.confidence+' confidence · '+confidence[f.confidence])] : []),
      make('h4','','Evidence behind the view'),listLinks(f.sources),
      make('p','meta','Sources describe the business. The forecast and challenge are Scout’s opinions. Missing data leave a test open.'));
    return block;
  }

  function threePoints(c) {
    const ideas=data.theses[c.ticker], wrap=make('span','three-points');
    wrap.setAttribute('role','list');
    wrap.setAttribute('aria-label',covered(c)?'Investment thesis':'Research questions');
    const labels=covered(c)?['Demand','Position','Payoff']:['Demand','Possible edge','Verify'];
    ideas.points.forEach((point,i)=>{
      const row=make('span','point');
      row.setAttribute('role','listitem');
      row.append(make('strong','',labels[i]),make('span','',point));
      wrap.append(row);
    });
    return wrap;
  }

  function priceTest(c,v){
    const b=v.bridge, a=v.model, w=v.willingness, price=v.price;
    const thesis=data.theses[c.ticker], cash=x=>money(x,c.currency);
    const block=make('section','price-test');
    const signed=x=>(x<0?'−':'+')+cash(Math.abs(x));
    block.append(make('h3','',a.metric?'What would investors pay?':'What would make the business easier to value?'));
    if(w){
      const result=make('div','attribution');
      const gap=make('p','price-reading');
      if(w.hold!=null){
        result.append(cell('Close · '+compactDay(price.date),cash(price.price),mul(b.today)+' trailing'),
          cell('Same multiple',cash(w.hold),signed(w.operations)+' on forecast'),
          cell('Named estimate',cash(c.target),signed(w.repricing)+' from multiple'));
        const headline=c.target>price.price && w.hold<=price.price?'On reported figures, the upside depends on a higher multiple. ':
          c.target>price.price && w.hold>=c.target?'The forecast supports the target even without a higher multiple. ':
          b.shift>0?'The target requires a higher multiple. ':
          b.shift<0?'The target allows for a lower multiple. ':'The multiple is unchanged. ';
        gap.append(make('strong','',headline),a.basisLabel+' of '+cash(w.perTurn)+' at '+mul(b.today)+
          ' gives '+cash(w.hold)+'. Each 1× change moves the estimate by '+cash(w.perTurn)+' per share.');
        if(a.netDebtPerShare)gap.append(' Net claims per share stay fixed.');
        if(b.shift>0.05)gap.append(' At the same multiple, the target would require '+cash(w.required)+' per share on this measure.');
      }else{
        result.append(cell('Close · '+compactDay(price.date),cash(price.price),'Dated quote'),
          cell('Implied '+a.metric,mul(b.implied),'On Scout forecast'),
          cell('Scout exit',mul(a.exit),cash(c.target)+' target'));
        gap.textContent='The close implies '+mul(b.implied)+' on the forecast. A reliable trailing comparison is unavailable. Each 1× moves the estimate by '+cash(w.perTurn)+' per share.';
      }
      block.append(result,gap);
      if(w.hold!=null){
        const idx=Object.keys(ratioNames).find(k=>ratioNames[k]===a.metric);
        const d=v.dispersion[idx];
        const info=make('p','meta');
        const recent=w.last.filter(i=>i.value!=null);
        info.textContent='Own '+(d.own.sparse?'partial history':'five-year median')+' · '+mul(d.own.median)+' ('+d.own.n+' observations)   /   '+
          (d.peer.median?'Peer median · '+mul(d.peer.median)+' ('+d.peer.n+' peers)':'Too few same-date peers');
        block.append(info);
        if(recent.length){
          const compare=make('details','past-prices');
          const list=make('div','past-choices'), reading=make('p','past-result');
          compare.append(make('summary','','Apply past '+a.metric+' multiples to this forecast'),
            make('p','meta','Each observation uses trailing financials from its own date. Profitability, mix and risk can change. These comparisons are not price targets.'),list,reading);
          reading.setAttribute('aria-live','polite');
          const buttons=[];
          function apply(i){
            const value=recent[i].value*a.basis-a.netDebtPerShare;
            buttons.forEach((btn,j)=>btn.setAttribute('aria-pressed',String(i===j)));
            reading.textContent=stamp(recent[i].day)+' · '+(value<=0?'No positive equity value after net claims.':
              mul(recent[i].value)+' on the forecast gives '+cash(value)+' per share, '+pct(value/price.price-1)+' versus the displayed close.');
          }
          for(const [i,o] of recent.entries()){
            const button=make('button','',o.day.slice(0,7)+' · '+mul(o.value));
            button.type='button';
            button.addEventListener('click',()=>apply(i));
            buttons.push(button);
            list.append(button);
          }
          apply(recent.length-1);
          block.append(compare);
        }
      }
    }
    const argumentsBox=make('div','multiple-conditions');
    for(const [title,reason] of [
      [w?'Pay more':'Stronger case',thesis.more],
      [w?'Pay less':'Weaker case',thesis.less]]){
      const item=make('div');item.append(make('h4','',title),make('p','',reason));argumentsBox.append(item);
    }
    block.append(argumentsBox,note(w?'Why Scout uses '+mul(a.exit)+' '+a.metric:'What is missing',a.reason));
    return block;
  }

  function marketSize(study,metrics){
    const s=study.scale, node=make('section','market-size');
    const fare=make('select'), result=make('div','market-result');
    fare.setAttribute('aria-label','London UberX destination fare');
    result.setAttribute('aria-live','polite');
    for(const [station,amount] of Object.entries(s.fares).sort((a,b)=>a[1]-b[1])){
      fare.add(new Option(station+' · £'+amount,station));
    }
    fare.value='Waterloo';
    const recalc=()=>{
      const r=metrics.routes[fare.value];
      result.replaceChildren(cell('Annual trips',metrics.tripsMillions.toFixed(1)+'M','1 percentage point'),
        cell('Annual rider spend','US$'+r.spendMillions.toFixed(1)+'M','Before partner payments'),
        cell('Of Mobility bookings',(100*r.share).toFixed(3)+'%','Q3 2026 × 4'));
    };
    fare.addEventListener('change',recalc);
    recalc();
    node.append(make('h4','','How much would one point of London trip share matter?'),
      make('p','','Reuters estimates nearly 150 million annual taxi and private-hire trips. Choose a published UberX destination fare to check the scale of one percentage point of net new trips.'),
      fare,result,
      make('p','','To add US$1 per share at '+mul(s.exit)+', Uber would need US$'+metrics.cashPerDollarMillions.toFixed(1)+'M of recurring annual free cash flow. That is US$'+metrics.cashPerTrip.toFixed(2)+' of cash per extra trip at this volume, more than the entire fare in every example.'),
      make('p','meta','Scale comparison only. Current WeRide share, fleet capacity, fares, revenue split and trip costs are unknown. A ride replacing a standard Uber adds no trip share. Only the change in cash per ride counts.'),
      panel('Inputs and calculation',
        note('Market size','1% × approximately '+s.tripsMillions+'M trips × the chosen UberX fare × '+s.usdPerPound+' USD per GBP on '+s.fxDay+'. The five destinations are fare references, not a citywide average. Compare with US$'+(metrics.annualizedMillions/1000).toFixed(3)+'B of annualized Mobility bookings.'),
        note('Cash required',s.dilutedSharesMillions.toLocaleString('en-US')+'M diluted Q3 shares × US$1 ÷ '+mul(s.exit)+' P/FCF. This holds the multiple and share count fixed.'),
        listLinks(s.sources)));
    return node;
  }

  function studyView(c){
    const key=c.lead.id,s=data.studies[key], wrapper=make('article','study');
    const m=data.materiality[key];
    wrapper.append(make('p','eyebrow','Assumption check · '+stamp(s.asOf)),make('h3','',s.question),make('p','finding',s.finding));
    if(m){
      const v=data.valuations[c.ticker];
      const fcf=v?.price.ratios.pfcf;
      if(fcf && v.inputs.end==='2026-09-30' && v.model.metric==='P/FCF' && v.model.basis===s.scale.basis){
        const adjusted=fcf*m.reported/m.adjusted;
        wrapper.append(note('Does the target need a premium?',
          'Removing reserve growth raises trailing P/FCF from '+mul(fcf)+' to about '+mul(adjusted)+'. At that adjusted multiple, Scout’s forecast gives '+money(adjusted*s.scale.basis,'USD')+
          '. The '+mul(s.scale.exit)+' exit still requires '+pct(s.scale.exit/adjusted-1)+' versus that benchmark.'),
          panel('How the insurance adjustment works',
            make('p','','US$ millions through September 2026. Full year 2025 less nine months 2025 plus nine months 2026.'),
            make('p','','Free cash flow · '+s.scale.fcfMillions.join(' / ')+' → '+m.reported+'. Accrued insurance reserves · '+s.scale.reserveMillions.join(' / ')+' → '+m.reserve+'.'),
            make('p','','Adjusted cash flow · '+m.reported+' − '+m.reserve+' = '+m.adjusted+'. Multiply the trailing ratio by '+m.reported+' ÷ '+m.adjusted+'. This is a conservative adjustment to operating cash, not a forecast of future claims.'),
            listLinks(s.scale.sources.slice(-2))));
      }
    }
    const tests=make('div','study-tests');
    for(const t of s.tests){
      const row=make('section','study-item');
      row.append(make('h4','',t.label),make('p','',t.evidence),make('p','inference',t.reading),listLinks(t.sources));
      tests.append(row);
    }
    if(m)wrapper.append(marketSize(s,m));
    const fold=panel('Inspect '+s.tests.length+' evidence checks and sources',tests);
    wrapper.append(fold,note('What would change the assessment',s.next));
    return wrapper;
  }

  // A company story and the quote snapshot have separate clocks.
  function reviewSummary(c,v) {
    const study=data.research[c.ticker], f=study||data.forecasts[c.ticker], essay=data.briefs[c.ticker];
    const summary=make('summary','card-top'+(essay||c.ticker==='TSM'?' feature':''));
    const names=make('span','names'), view=make('span','forecast');
    const state=badge(c.decision);
    if(effective(c)?.named||effective(c)?.previous){const wait=effective(c).wait;if(wait)state.textContent='Watch · '+watchLabel(effective(c));}
    else if(c.decision==='Buy' && data.earlier[c.ticker].testNote)state.textContent='Buy · earlier test open';
    else if(v?.watch)state.textContent='Watch · '+watchLabel(effective(c));
    names.append(make('strong','symbol',c.ticker),make('span','company',c.company),state);
    const gist=make('span','reasoning');
    if(essay)gist.textContent=essay.hook;
    else if(study)gist.textContent=study.view;
    else if(v?.watch){
      gist.append(entryFor(c.ticker)?.view||f.why);
    } else if(v)gist.append(make('strong','','Why skip · '),c.headline);
    else gist.textContent=f.why;
    view.append(make('strong','prediction',essay?.heading||study?.heading||f.prediction),gist);
    const byline=make('span','forecast-meta');
    const openLabel=make('span','open-label',essay?'Read the case':v?'See reasoning':'Read the research');
    byline.append(openLabel,make('span','shut-label','Close'),make('span','',({NVDA:'Jan 2027 · medium confidence',HAS:'Q4 2026 · low confidence',META:'Q4 2026 · low confidence'})[c.ticker]||f.months+' months · '+f.confidence.toLowerCase()+' confidence'),
      make('span','review-day','Reviewed '+stamp(study?.asOf||c.reviewDate||c.asOf)));
    if(effective(c)?.named){
      const r=effective(c);
      const take=make('span','call-short',r.why.match(/^.*?[.!?](?= |$)/)?.[0]||r.why);
      if(c.ticker==='TSM'){
        take.textContent='At '+money(r.price,r.currency)+' ('+compactDay(r.priceDate)+'), earnings can grow even if investors pay less per dollar of profit. The key risk is customers moving assembly elsewhere.';
        view.append(take);
      }else if(!['NVDA','HAS'].includes(c.ticker))view.append(take);
      else gist.textContent=entryFor(c.ticker)?.view||f.why;
    }
    summary.append(names,view,byline);
    if(essay||c.ticker==='TSM'){
      const template=el('art-'+c.ticker);
      if(template)summary.append(template.content.cloneNode(true));
      else summary.classList.remove('feature');
    }
    return summary;
  }
  function chapter(n,role,title,body,links=[]){
    const block=make('section','chapter');
    const label=make('div','chapter-label');
    label.append(make('span','index',String(n).padStart(2,'0')),make('span','',role));
    const text=make('div','chapter-copy');
    text.append(make('h3','',title));
    if(body){
      const paragraph=make('p','',body);
      for(const ref of links){
        const a=external('['+ref.n+']',ref.url);
        a.title=ref.label;
        a.setAttribute('aria-label','Source '+ref.n+' · '+ref.label);
        a.className='cite';
        paragraph.append(' ',a);
      }
      text.append(paragraph);
    }
    block.append(label,text);
    return block;
  }
  function authoredStep(article,k,n,role) {
    const step=article[k];
    return chapter(n,role,step.title,step.body,step.refs.map(i=>({...article.sources[i-1],n:i})));
  }
  function modelFormula(v, cash){
    const a=v.model;
    const claims=a.netDebtPerShare;
    return (a.basisLabel+' · '+cash(a.basis)+' × '+mul(a.exit)+
      (claims?(claims>0?' − ':' + ')+cash(Math.abs(claims))+(claims>0?' net claims':' net cash'):''));
  }
  function normalizedMargin(item) {
    return (item.operating-item.equipment-item.software-item.refund)/item.sales;
  }
  function referenceMultiple(v,story){
    const adj=story?.comparable;
    if(!adj)return v.bridge.today;
    return adj.period===v.inputs.end && v.price.ratios.ps ? v.price.ratios.ps/normalizedMargin(adj) : null;
  }
  function economics(c,v,story){
    const {price:p,model:a,screen:s}=v, cash=x=>money(x,c.currency);
    const box=make('div','economics');
    const date=(p.source==='review'?'Review price':p.source==='stale'?'Older close':'Close')+' · '+stamp(p.date);
    const baseline=make('div','baseline');
    baseline.append(cell(date,cash(p.price)),cell(story?.recheck?'Prior 12m target':'Named estimate',cash(c.target)),
      cell('Price return',pct(s.upside),null,s.upside>0?'positive':'negative'));
    box.append(baseline);
    if(data.personalAsOf && c.currency==='USD'){
      box.append(make('p','meta',p.source==='review'?data.market[c.ticker].reason:'US close · Alpaca SIP · '+stamp(p.date)));
    }
    if(isEarlierQuote(v,c)){
      box.append(make('p','quote-caution',s.stale?'Dated inputs. Verify the quote and review before relying on this comparison.':
        'This comparison uses an earlier close. It can differ from the latest market price.'));
    }
    if(!a.metric){
      box.replaceChildren(make('p','',a.method),make('p','meta','Dated close · '+cash(p.price)+' on '+stamp(p.date)+'. No numerical target.'));
      return box;
    }
    const ratio=referenceMultiple(v,story), priorLabel=story?.comparable?'normalized':'trailing';
    const adj=story?.comparable;
    if(adj && ratio){
      const margin=normalizedMargin(adj);
      const base=p.price/ratio;
      box.append(make('p','basis-note','Using the same cash definition, the forecast moves from '+cash(base)+' to '+cash(a.basis)+
        ' per share ('+pct(a.basis/base-1)+'). This uses a '+(100*margin).toFixed(1)+'% adjusted trailing margin. The historical table uses '+v.inputs.fcfMargin.toFixed(1)+'% before adjustments.'));
    }
    if(!story)box.append(make('p','basis-note',a.method));
    const flat=ratio?a.basis*ratio-a.netDebtPerShare:null;
    if(flat>0){
      const held=make('div','path-explainer');
      const operating=flat-p.price, pricing=c.target-flat;
      const signed=x=>(x<0?'−':'+')+cash(Math.abs(x));
      const drivers=make('div','drivers');
      drivers.append(cell('Forecast effect',signed(operating)),cell('Exit multiple effect',signed(pricing)));
      const unit={'P/FCF':'free cash flow','P/E':'earnings','P/S':'sales'}[a.metric]||'operating earnings';
      const heldText=make('p','', 'At the '+priorLabel+' '+mul(ratio)+' '+a.metric+', the forecast gives '+cash(flat)+' per share. '+
        (c.target>p.price&&flat<=p.price?'The upside requires a higher multiple.':
        Math.abs(pricing)<0.01?'The target keeps the multiple unchanged.':
        pricing>0?'The target assumes investors pay more per dollar of '+unit+'.':
        c.target>p.price?'The target allows investors to pay a lower multiple.':'The target assumes a lower multiple.'));
      held.append(drivers,heldText);
      if(story?.stress && c.target>p.price && operating>0 && pricing>0){
        const share=100*pricing/(c.target-p.price);
        held.append(make('p','return-share',Math.round(share)+'% of the projected gain comes from investors paying a higher multiple.'));
      }
      box.append(held);
    }
    const formula=make('p','basis-note',modelFormula(v,cash)+' ≈ '+cash(c.target)+'.');
    box.append(formula);
    if(story?.stress){
      const spec=story.stress;
      const choices=[['Scout case',c.target,a.method+' Exit at '+mul(a.exit)+' '+a.metric+'.']];
      if(flat>0)choices.push(['Same multiple',flat,'Keep forecast cash of '+cash(a.basis)+' per share. Investors continue paying '+mul(ratio)+' '+priorLabel+' cash flow.']);
      choices.push(['Downside',spec.basis*spec.multiple-a.netDebtPerShare,spec.method]);
      const simulator=make('div','scenario');
      const buttons=make('div','scenario-actions');
      buttons.setAttribute('role','group');
      buttons.setAttribute('aria-label','Compare '+c.ticker+' outcomes');
      const output=make('div','scenario-readout');
      output.setAttribute('aria-live','polite');
      function show(i){
        [...buttons.children].forEach((button,j)=>button.setAttribute('aria-pressed',String(i===j)));
        const [,value,why]=choices[i];
        output.replaceChildren(make('strong','',cash(value)+'  ·  '+pct(value/p.price-1)),make('p','',why));
      }
      choices.forEach(([name],i)=>{
        const button=make('button','',name);
        button.type='button';button.addEventListener('click',()=>show(i));
        buttons.append(button);
      });
      show(0);
      const bear=choices[choices.length-1][1];
      simulator.append(make('h4','','Test the assumptions'),buttons,output,
        make('p','meta','Downside case · '+cash(bear)+' ('+pct(bear/p.price-1)+'). These are illustrations with no probabilities assigned.'));
      box.append(simulator);
    }
    if(s.cashSpread!=null){
      box.append(make('p','meta','Target return vs 3.75% USD cash · '+(s.cashSpread>0?'+':'')+(s.cashSpread*100).toFixed(1)+' percentage points. Price only, before dividends and costs.'));
    }
    return box;
  }
  function isEarlierQuote(v,c){
    return v.screen.stale || v.price.date<c.reviewDate || v.price.source==='review';
  }
  function stepList(c,v,story){
    const f=data.forecasts[c.ticker], idea=data.theses[c.ticker];
    const wrap=make('div','reading-path');
    const cash=x=>money(x,c.currency);
    const context=make('div','statement');
    const intro=make('div','forecast-note');
    const recheck=story?.recheck;
    if(recheck)wrap.append(note('Why this case is open',story.recheck));
    context.append(make('span','kind',f.category),make('span','','Operating view to '+forecastWindow(f)+' · '+f.confidence.toLowerCase()+' confidence'));
    intro.append(context);
    if(story)intro.append(make('p','',f.prediction));
    else intro.append(make('p','',f.why));
    if(story?.recheck && f.basis)intro.append(make('p','meta',f.basis));
    if(story){
      const entry=make('section','decision-note');
      entry.append(make('h3','',story.recheck?'What needs another look':'What could surprise investors'));
      const verdict=make('p','',story.judgment);
      for(const i of story.judgmentRefs){
        const src=story.sources[i-1], ref=external('['+i+']',src.url);
        ref.setAttribute('aria-label','Source '+i+' · '+src.label);
        ref.title=src.label;ref.className='cite';
        verdict.append(' ',ref);
      }
      entry.append(verdict);
      const multiple=referenceMultiple(v,story);
      if(!story.recheck && multiple && c.target && c.decision==='Buy'){
        const held=multiple*v.model.basis-v.model.netDebtPerShare;
        const delta=c.target-held;
        const a=make('p','return-line');
        a.append(make('strong','','12-month case · '),
          'At the same price per dollar of '+(story.comparable?'normalized ':'')+
          (v.model.metric==='P/FCF'?'free cash flow':v.model.metric)+', the forecast implies '+pct(held/v.price.price-1)+
          ' from the '+stamp(v.price.date)+' close. '+(Math.abs(delta)<.01?'The target keeps that multiple.':
          'The target assumes a '+(delta>0?'higher':'lower')+' multiple for a '+pct(v.screen.upside)+' price return.'));
        if(isEarlierQuote(v,c))a.append(' These figures use a dated close.');
        entry.append(a);
      }
      if(data.earlier[c.ticker].testNote)entry.append(make('p','review-flag',data.earlier[c.ticker].testNote));
      wrap.append(entry);
      const need=authoredStep(story,'need',1,'The customer');
      const edge=authoredStep(story,'edge',2,'The advantage');
      const result=authoredStep(story,'payoff',3,'The economics');
      result.lastChild.append(intro);
      wrap.append(need,edge,result);
    }else{
      const view=make('section','decision-note');
      view.append(make('h3','','What could surprise investors'),make('p','',data.variants[c.ticker]),
        make('p','return-line',stamp(f.asOf)+' to '+forecastWindow(f)+' · '+f.confidence.toLowerCase()+' confidence'));
      if(data.earlier[c.ticker].testNote)view.append(make('p','review-flag',data.earlier[c.ticker].testNote));
      wrap.append(view);
      const wait=v.watch?'Original Watch rationale':'Why Scout passed';
      const rationale=c.review.startsWith(c.headline+' ')?c.review.slice(c.headline.length+1):c.review;
      if(![c.headline,v.watch?.why,f.prediction,f.why].includes(rationale))view.append(panel(wait+' · '+stamp(c.reviewDate),make('p','',rationale)));
      const need=chapter(1,'The customer','Who pays and why',idea.points[0]);
      const edge=chapter(2,'The advantage','Why the customer might stay',idea.points[1]);
      edge.lastChild.append(intro);
      const result=chapter(3,'The economics','How the business earns money',idea.points[2]);
      if(f.basis)result.lastChild.append(note('What we know',f.basis));
      const checks=data.cases.filter(x=>x.follow===c.ticker && data.studies[x.lead.id]);
      if(checks.length){
        const latest=checks.slice().sort((a,b)=>b.reviewed.localeCompare(a.reviewed))[0];
        result.lastChild.append(note('Evidence · '+stamp(latest.reviewed),data.studies[latest.lead.id].finding),
          anchor('Inspect the study →',caseHash(latest)));
      }
      wrap.append(need,edge,result);
    }
    const price=story?authoredStep(story,'price',4,'The valuation'):
      chapter(4,'The valuation',v.model.metric?'What justifies '+mul(v.model.exit)+' '+v.model.metric+'?':'Why the target is open',v.model.reason);
    const hurdle=priceHurdle(c,v);
    if(hurdle && !story?.recheck && !['NVDA','META'].includes(c.ticker))price.lastChild.append(hurdle);
    price.lastChild.append(economics(c,v,story));
    const old=data.earlier[c.ticker];
    if(old.target!==c.target||old.decision!==c.decision||old.testNote)price.lastChild.append(revisionSummary(c,v));
    const risk=story?authoredStep(story,'downside',5,c.decision==='Buy'?'The downside':'The other side'):
      chapter(5,'The other side','What could overturn the case',f.challenge);
    if(!story && c.risk!==f.challenge)risk.lastChild.append(make('p','',c.risk));
    const test=story?authoredStep(story,'test',6,'The next test'):
      chapter(6,'The next test',v.watch?'Original test · '+watchLabel(effective(c)):c.decision==='Skip'?'When to reconsider':'What changes the call',c.trigger);
    const outcome=make('div','next-check');
    outcome.append(make('strong','','Forecast fails if'),make('p','',f.disproof));
    if(story?.stress)outcome.append(make('p','',c.trigger),make('p','meta','The price level calls for another review. It does not change the rating automatically.'));
    if(v.audit.alert && !story?.stress){
      const reached=alertReached(c,v);
      const alert=make('p','');
      alert.append(make('strong','','Price review '),c.decision==='Buy'?'above ':'at or below ',cash(v.audit.alert),
        reached?(v.screen.stale?' · Check the date of this close.':' · The displayed close meets this condition.'):' · A price alert prompts research only.');
      outcome.append(alert);
    }
    test.lastChild.append(outcome);
    wrap.append(price,risk,test);
    return wrap;
  }
  function support(c,v,updates,story){
    const cash=x=>money(x,c.currency), f=data.forecasts[c.ticker];
    const refs=make('div','support');
    const origin=make('div','references');
    const seen=new Set();
    for(const [i,src] of (story?.sources||[]).entries()){
      origin.append(external('['+(i+1)+']  '+src.label,src.url));seen.add(src.url);
    }
    for(const src of [...f.sources,c.origin,...c.evidence]){
      if(seen.has(src.url))continue;
      origin.append(external(src.label,src.url));seen.add(src.url);
    }
    refs.append(panel('Sources and filings ('+seen.size+')',origin));
    const valuation=panel('Valuation math, peers and five-year history');
    const market=data.market[c.ticker], p=v.price;
    const quote=make('p','meta',stamp(p.date)+' · '+(p.source==='review'?'Price from the original review':p.source==='stale'?'Older price':'Delayed price'));
    if(p.source!=='review' || market.currency==='CAD')quote.append(' · ',external(market.provider,market.url));
    if(market.reason)quote.append(' · '+market.reason);
    quote.append(' · Financials '+(v.inputs.end?'through '+v.inputs.end:'as reviewed '+c.reviewDate)+'.');
    valuation.append(quote,note('Original assumptions',v.model.method));
    if(story?.comparable)valuation.append(make('p','quote-caution','This comparison uses cash after spending on property and equipment. The case above also subtracts software spending and one-time tariff cash. That difference changes the starting multiple.'));
    if(story?.recheck)valuation.append(make('p','quote-caution','Earlier valuation. The new evidence has yet to settle these assumptions.'));
    valuation.append(priceTest(c,v),multiples(v));
    if(v.inputs.context)valuation.append(make('p','context',v.inputs.context));
    if(v.inputs.intrinsic)valuation.append(make('p','meta','Separate cash-flow model at review · '+cash(v.inputs.intrinsic)));
    if(v.audit.alertNote)valuation.append(make('p','meta',v.audit.alertNote));
    refs.append(valuation);

    const checks=data.cases.filter(x=>x.follow===c.ticker).sort((a,b)=>b.reviewed.localeCompare(a.reviewed));
    if(checks.length){
      const tests=panel('Thesis checks and supporting studies ('+checks.length+')');
      for(const check of checks){
        if(data.studies[check.lead.id]){
          const study=studyView(check);
          study.append(make('p','meta',check.observed),external(check.source.label,check.source.url),anchor('Walk through this event →',caseHash(check)));
          tests.append(study);
        }else tests.append(thesisCheck(check));
      }
      refs.append(tests);
    }
    const original=panel('Original review and independent checks',
      note('Original '+c.decision+' · '+stamp(c.reviewDate),c.review),
      note('At review',c.thesis),note('Original test',c.trigger),note('Original downside',c.risk),
      note('Target calculation',c.valuation),
      note('Anonymous estimate · '+(c.blind?cash(c.blind):'Withheld'),c.blindNote),
      note('Independent challenge · '+v.audit.independent,v.audit.challenge));
    if(story)original.append(note('Challenge to the operating forecast',f.challenge));
    if(v.audit.investigation)original.append(note('Reconciliation',v.audit.investigation));
    if(v.audit.change)original.append(note('Change from previous review',v.audit.change));
    original.append(make('p','meta',c.reviewer+' · '+stamp(c.reviewDate)));
    refs.append(original,history(c));
    for(const type of ['After review','Review day']){
      const reports=updates.filter(e=>timing(c,e)===type);
      if(!reports.length)continue;
      const stream=make('ol','substream');
      for(const item of reports)stream.append(signalLine(item,false));
      refs.append(panel(type+' · '+reports.length+' '+(reports.length===1?'report':'reports'),stream));
    }
    return refs;
  }
  function detail(c,v,updates){
    const body=make('div','dossier'), story=data.briefs[c.ticker];
    body.append(forCompany(c.ticker),stepList(c,v,story),support(c,v,updates,story));
    const links=make('div','links');
    namesFor(c).forEach(g=>links.append(anchor(g.name,themeHash(g.name))));
    links.append(anchor('Link to '+c.ticker+' case','#review-'+encodeURIComponent(c.ticker)));
    const back=make('button','text-button','Close case ↑');
    back.type='button';
    back.addEventListener('click',()=>{
      const parent=body.closest('.review');
      parent.open=false;
      parent.querySelector('summary').focus({preventScroll:true});
      parent.scrollIntoView({block:'start'});
    });
    links.append(back);
    body.append(links);
    return body;
  }
  function alertReached(c,v) {
    const r=effective(c);
    const level=r?.alert??v?.audit?.alert;
    return !!(r?.entryClose && level>0 && r.priceDate>r.asOf &&
      (r.decision==='Buy'?r.price>level:r.price<=level));
  }
  function card(c) {
    const v=factsFor(c), {model:a,price:p,screen:s,bridge:b}=v;
    const box=make('details','review');
    box.id='review-'+c.ticker;
    const summary=reviewSummary(c,v), updates=recent(c);
    const stats=make('span','main-metrics');
    const reached=alertReached(c,v);
    const message=isEarlierQuote(v,c)?'Verify close':reached?(s.stale?'Verify close':'Review now'):(c.decision==='Buy'?'Research alert':'Price alert');
    const dateLabel=(p.source==='review'?'Review price':p.source==='stale'?'Older close':'Close')+' · '+compactDay(p.date);
    stats.append(cell(dateLabel,money(p.price,c.currency),null),
      cell('Named estimate',money(c.target,c.currency),pct(s.upside),s.upside>0?'gain':''),
      cell(c.decision==='Buy'?'Review above':'Reconsider at',money(v.audit.alert,c.currency),v.audit.alert?message:'Needs evidence',reached?'review-price reached':'review-price'));
    if(a.metric){
      const current=referenceMultiple(v,data.briefs[c.ticker]);
      const normalized=!!data.briefs[c.ticker]?.comparable;
      const shift=normalized&&current?a.exit/current-1:b.shift;
      const direction=normalized&&current?(Math.abs(shift)<=0.05?'Stable':shift>0?'Expansion':'Contraction'):b.direction;
      stats.append(cell((current?(p.source==='review'?'Review ':'Current '):'Implied ')+a.metric,mul(current||b.implied),current?(normalized?'Normalized':'Trailing'):'On forecast'),
        cell('Exit '+a.metric,mul(a.exit),direction+' '+pct(shift),'exit'));
    }else{
      const withheld=make('span','not-modeled');
      withheld.append(make('span','meta','Valuation basis'),make('strong','',a.method));
      stats.append(withheld);
    }
    const footer=make('span','quick');
    const relevant=Object.entries(ratioNames).filter(([key,name])=>p.ratios[key] && name!==a.metric);
    relevant.forEach(([key,name])=>footer.append(make('span','',name+' '+mul(p.ratios[key]))));
    if(!relevant.length&&!a.metric)footer.append(make('span','',v.inputs.context||c.headline));
    if(c.blind)footer.append(make('span','','Blind '+money(c.blind,c.currency)));
    const benchmark=v.dispersion[Object.keys(ratioNames).find(k=>ratioNames[k]===a.metric)];
    function std(x){return (x>0?'+':'')+x.toFixed(2)+'σ';}
    if(data.briefs[c.ticker]?.comparable)footer.append(make('span','','History and peer figures use unadjusted multiples'));
    if(Number.isFinite(benchmark?.own.z))footer.append(make('span','history-z',(benchmark.own.sparse?'Partial history ':'Own 5y ')+std(benchmark.own.z)));
    if(benchmark?.peer.median){
      const {n,z,median}=benchmark.peer;
      const peerValue=n>=4 && Number.isFinite(z)?std(z):mul(median)+' median';
      footer.append(make('span','peer-z',n+' peers · '+peerValue));
    }
    if(s.discount.length)footer.append(make('span','signal-kind','Discount · '+s.discount.map(k=>ratioNames[k]).join(', ')));
    const numbers=make('span','valuation-preview');
    numbers.append(make('span','meta','Investment review · '+stamp(c.reviewDate)),stats);
    const ratio=referenceMultiple(v,data.briefs[c.ticker]);
    if(v.willingness?.hold!=null && ratio){
      const same=make('span','flat-cue','Same multiple '+money(ratio*a.basis-a.netDebtPerShare,c.currency));
      footer.insertBefore(same,footer.firstChild);
    }
    numbers.append(footer);

    summary.append(numbers);
    box.append(summary);
    box.addEventListener('toggle',()=>{
      if(box.open && box.children.length===1){
        box.append(detail(c,v,updates));
      }
      if(!box.open && box.isConnected && location.hash==='#review-'+encodeURIComponent(c.ticker))window.history.replaceState(null,'',themeHash(active?.id));
    });
    return box;
  }
  let universe=[], directoryByTicker=new Map(), groups=[], byTheme=new Map(), active=null;
  const themeHash=name=>name?'#theme-'+encodeURIComponent(name):'#universe';
  const covered=c=>!!data.valuations[c.ticker];
  function isDiscount(c){
    if(useLocal(c)){
      const d=localCall(c);
      return d.peer.n>=3&&d.own.n>=3&&d.current<=.85*Math.min(d.peer.median,d.own.median);
    }
    const fresh=data.outlooks.closing?.reviews?.[c.ticker];
    if(fresh)return fresh.peer.n>=3&&fresh.own.n>=3&&record(c.ticker).price/fresh.base<=.85*Math.min(fresh.peer.median,fresh.own.median);
    const b=data.notebook[c.ticker];
    if(b?.model){
      const ratio=effective(c).price/b.base;
      return !b.hold && b.peer.n>=3 && b.own.n>=3 && ratio<=.85*Math.min(b.peer.mid,b.own.mid);
    }
    return covered(c) && !record(c.ticker).named && factsFor(c).screen.discount.length>0;
  }
  function directory(){
    const current=active?.id;
    universe=data.companies.concat(data.prospects).map(c=>{
      const r=effective(c);
      return r.named||r.previous?{...c,decision:r.decision,target:r.target,reviewDate:r.asOf,trigger:r.next,currency:r.currency}:c;
    });
    directoryByTicker=new Map(universe.map(c=>[c.ticker,c]));
    for(const row of data.indexScan.rows){
      const ticker=row.tickers[0],r=record(ticker);
      const c=directoryByTicker.get(ticker)||{ticker,company:row.company,theme:row.sector,indexOnly:true,
        decision:r.decision,reviewDate:r.asOf,trigger:r.next,currency:r.currency};
      directoryByTicker.set(ticker,{...c,indexRow:row});
    }
    universe=[...directoryByTicker.values()];
    industrySetup();
    byTheme=new Map();
    const leaves=new Map(data.themes.map(t=>[t.name,{...t,tickers:[...t.tickers]}]));
    for(const c of data.prospects)leaves.get(c.theme).tickers.push(c.ticker);
    function resolve(item,parent){
      const leaf=typeof item==='string';
      const branch={...(leaf?leaves.get(item):item),parent,children:[]};
      if(!leaf){
        branch.children=item.children.map(n=>resolve(n,branch));
        branch.tickers=[...new Set(branch.children.flatMap(n=>n.tickers))];
      }
      branch.id=byTheme.has(branch.name)?parent.name+' / '+branch.name:branch.name;
      byTheme.set(branch.id,branch);
      return branch;
    }
    groups=data.navigation.map(n=>resolve(n,null));

    active=byTheme.get(current)||null;
  }
  function themeView(){
    const path=[];
    for(let g=active;g;g=g.parent)path.unshift(g);
    const compact=el('compact-themes');
    const levels=[null,...path.filter(g=>g.children.length>1)];
    levels.forEach((g,i)=>{
      let menu=compact.children[i];
      const context=g?.id||'root';
      if(!menu||menu.dataset.parent!==context){
        while(compact.children.length>i)compact.lastChild.remove();
        menu=make('select');
        menu.dataset.parent=context;
        menu.setAttribute('aria-label',g?.name==='AI'?'AI layer':g?g.name+' subtheme':'Main theme');
        menu.add(new Option(!g?'All themes':g.name==='AI'?'All layers':'All subthemes',g?.id||''));
        (g?g.children:groups).forEach((node,j)=>{
          const label=g?.name==='AI'?(j+1)+' · '+node.name:node.name;
          menu.add(new Option(label,node.id));
        });
        menu.addEventListener('change',()=>{
          active=byTheme.get(menu.value)||null;
          visible=size;
          if(el('signals').hidden)window.history.pushState(null,'',themeHash(active?.id));
          renderMatches();
        });
        compact.append(menu);
      }
      menu.value=path[i]?.id||g?.id||'';
    });
    while(compact.children.length>levels.length)compact.lastChild.remove();
    const box=el('theme-view');
    if(box.dataset.current===(active?.id||''))return;
    box.dataset.current=active?.id||'';
    box.replaceChildren();
    const theme=active?.children.length===1?active.children[0]:active;
    box.hidden=!theme?.thesis;
    if(box.hidden)return;
    const names=make('div','tickers');
    for(const ticker of theme.tickers){
      const a=make('a','ticker-link',ticker);
      a.href='#review-'+encodeURIComponent(ticker);names.append(a);
    }
    const risk=make('p','theme-risk');
    risk.append(make('strong','','Watch for '),theme.watch[0].toLowerCase()+theme.watch.slice(1));
    const thesis=make('details','theme-context');
    const title=make('summary','',theme.name);
    title.append(make('span','meta','Thesis & risks'));
    thesis.append(title,make('p','',theme.thesis),risk,names);
    box.append(thesis);
  }
  function setTheme(name,write=true,topic=''){
    el('industry-filter').value=topic;
    active=byTheme.get(name)||null;etfOnly=false;el('tw-sector').value='';
    updatesOnly=false;focusFilter='';selected='All';visible=size;
    el('business-type').value='';el('search').value='';el('source-filter').value='';el('watch-filter').value='';mode='all';
    if(write && location.hash!==themeHash(name))window.history.pushState(null,'',themeHash(name));
    renderMatches();
  }
  const newsCases=()=>companies.filter(c=>!c.leadOnly||c.discovery||c.tw);
  function coverage(){
    const news=publishers.get('news');
    const checked=news?.checkedTickers?.length||0, total=companies.filter(c=>!c.leadOnly).length;
    el('edition-date').textContent=intake.label+'  /  '+stamp(isoDay.format(new Date(data.asOf)));
    el('overview').dataset.general='Which customer decision could change profit more than expected? Start with a case below or search all '+companies.length+' companies.';
    el('quote-mode').textContent=data.personalAsOf?'Private view · Alpaca SIP check '+stamp(data.personalAsOf):'Dated closes and historical prices · Price sources →';
    el('buy-explainer').textContent='Scout weighs business quality, price, downside and prospective returns. USD cash at 3.75% is one comparison.';
    const missed=new Set(news?.missedTickers||[]),searched=new Set([...(news?.checkedTickers||[]),...missed]);
    el('coverage').textContent=Object.keys(data.outlooks.closing.quotes).length+' US December 22 comparison prices. The Taiwan 50 has its own TWD ratings. '+checked+' of '+searched.size+' planned ticker searches completed.';
    const missing=make('p','meta');
    const totals=['USD','CAD','TWD'].map(unit=>{
      const rows=[...Object.entries(data.decisions),...Object.entries(data.outlooks.taiwan50.decisions).map(([t,r])=>[t+'.TW',r])].filter(([,r])=>r.currency===unit);
      const valid=rows.filter(([t,r])=>closingView(t,r).entryClose);
      return unit+' '+valid.length+' of '+rows.length+(valid.length?' on '+stamp(sessionDate(unit)):'');
    });
    const usBuys=Object.entries(data.decisions).filter(([,r])=>r.currency==='USD'&&r.decision==='Buy');
    const liveBuys=usBuys.filter(([t,r])=>closingView(t,r)?.entryClose).length;
    if(usBuys.length)el('quote-mode').textContent='Verified US Buy closes · '+liveBuys+' of '+usBuys.length+' for '+stamp(sessionDate('USD'))+' · Price sources →';
    missing.textContent='Verified closes for rated listings · '+totals.join(' · ')+'. Historical comparisons do not trigger price alerts.';
    el('price-gaps').replaceChildren(missing);
    if(news?.missedTickers?.length)el('price-gaps').append(panel('Missed searches · '+news.missedTickers.length,make('p','meta',news.missedTickers.join(', '))));
  }
  function empty(text, reset) {
    const node = make('div', 'empty');
    node.append(make('p', '', text));
    if (reset) {
      const button = make('button', 'text-button', 'Clear filters');
      button.type = 'button';
      button.addEventListener('click', clear);
      node.append(button);
    }
    return node;
  }
  function query() {
    return el('search').value.trim().toLowerCase().replace(/^\$/, '');
  }
  function choose(value) {
    if(value!=='Watch')el('watch-filter').value='';
    selected = value;
    if(topicFilter()==='0050'&&el('signals').hidden)
      window.history.replaceState(null,'',value==='All'?'#0050':'#0050-'+value.toLowerCase());
    visible = size;
    renderMatches();
  }
  function clear() {
    showDirectory=false;
    el('sort').value='priority';
    setTheme('',false);
    if(!el('signals').hidden)return;
    window.history.replaceState(null,'','#universe');
  }
  function matches(c, filter) {
    if(!filter)return true;
    if(el('signals').hidden && Object.values(editorialCases[c.ticker]||{}).some(x=>String(x).toLowerCase().includes(filter)))return true;
    if(isExact(c.ticker,filter)||c.topics?.includes(filter))return true;
    if(c.leadOnly||c.discovery||useLocal(c))return [c.ticker,c.company,c.theme,c.trigger].some(x=>x?.toLowerCase().includes(filter));
    if(c.indexRow && [...c.indexRow.tickers,c.indexRow.sector,c.indexRow.company].some(s=>s.toLowerCase().includes(filter)))return true;
    if(c.indexOnly)return [c.trigger,...Object.values(data.notebook?.[c.ticker]||{})].some(x=>typeof x==='string'&&x.toLowerCase().includes(filter));
    const f=data.forecasts[c.ticker];
    const essay=data.briefs?.[c.ticker];
    const detail=data.research[c.ticker]||{};
    const story=essay?[essay.heading,essay.hook,essay.judgment,...Object.values(essay).flatMap(x=>x?.body?[x.title,x.body]:[])]:[];
    return !filter||[c.ticker,c.company,c.theme,c.headline,c.origin?.label,c.fund,f.category,f.prediction,f.why,f.challenge,f.disproof,
      ...data.theses[c.ticker].points,...story,data.variants[c.ticker],...Object.values(detail).filter(x=>typeof x==='string'),
      ...[...byTheme.values()].filter(g=>g.tickers.includes(c.ticker)).map(g=>g.name)]
      .some(x=>x && x.toLowerCase().includes(filter));
  }
  const categoryMatch=c=>!el('business-type').value||data.forecasts[c.ticker]?.category===el('business-type').value;
  function inScope(c){
    if(el('signals').hidden&&topicFilter()==='0050'&&el('tw-sector').value&&c.tw?.sector!==el('tw-sector').value)return false;
    return topicMatch(c) && (!etfOnly || !!data.research[c.ticker] || !!c.tw) && categoryMatch(c) && (!active || active.tickers.includes(c.ticker)) && (!focusFilter || isDiscount(c));
  }
  let mode='all';
  function renderStream() {
    const hasMacro=assessedReports.some(e=>publishers.get(e.source)?.kind==='Macro');
    if(mode==='macro'&&!hasMacro)mode='all';
    const macro=mode==='macro';
    for(const b of el('signal-mode').children){
      b.hidden=b.value==='macro'&&!hasMacro;
      b.setAttribute('aria-pressed',String(mode===b.value));
    }
    el('source-label').hidden=mode!=='all';
    const source = mode==='all'?el('source-filter').value:'';
    const filter = query();
    const restrict = etfOnly || selected !== 'All' || el('business-type').value || active || focusFilter || updatesOnly || topicFilter();
    const eligible = newsCases().filter(c => inScope(c) && watchMatches(c) && (selected === 'All' || selected === decisionFor(c)));
    const symbols = new Set(eligible.map(c => c.ticker));
    const matching = new Set(eligible.filter(c => matches(c, filter)).map(c => c.ticker));
    const later = updatesOnly ? new Map(eligible.map(c=>[c.ticker,new Set(recent(c).map(e=>e.id))])) : null;
    reviewStream(matching,restrict,filter,source,later);
    const desk=el('decisions-log');
    let showDesk=false;
    [...desk.children].filter(a=>a.classList.contains('impact')).forEach((a,j)=>{
      const x=data.impacts[j];
      a.hidden=!x.tickers.some(t=>matching.has(t)&&((!source&&!later)||reportsFor(t).some(e=>
        (!source||e.source===source)&&(!later||later.get(t)?.has(e.id))&&x.reports.some(report=>report.id===e.id))));
      if(!a.hidden)showDesk=true;
    });
    desk.hidden=mode!=='all'||!showDesk;
    if(mode==='checks'){
      const checks=data.cases.filter(c=>symbols.has(c.follow) &&
        (!filter||matching.has(c.follow)||[c.ticker,c.company,c.lead.title,c.observed].some(x=>x.toLowerCase().includes(filter)))&&
        (!updatesOnly||reportDay(c.lead)>=universe.find(row=>row.ticker===c.follow).reviewDate));
      const pending=eligible.filter(c=>!c.leadOnly&&matching.has(c.ticker)&&(!updatesOnly||recent(c).length));
      pending.sort((a,b)=>Number(alertReached(b,factsFor(b)))-Number(alertReached(a,factsFor(a)))||a.ticker.localeCompare(b.ticker));
      el('signals-summary').textContent=checks.length+' earlier '+(checks.length===1?'case study':'case studies')+' · '+pending.length+' current '+(pending.length===1?'test':'tests');
      el('stream').replaceChildren(...checks.map(thesisCheck));
      if(!checks.length)el('stream').append(make('p','meta','No earlier case studies match this selection.'));
      if(pending.length){
        const tests=make('details','test-list');
        tests.open=pending.length<=5;
        tests.append(make('summary','','Current tests ('+pending.length+')'),make('p','meta','Select a ticker to compare the dated close with its alert and inspect the operating test.'));
        for(const c of pending)tests.append(openTest(c));
        el('stream').append(tests);
      }
      el('more').hidden=true;
      return;
    }
    const events=[];
    const exact=filter&&aliases.get(filter.toUpperCase());
    for(const e of assessedReports){
      const publisher=publishers.get(e.source);
      if(macro?publisher?.kind!=='Macro':source&&source!==e.source)continue;
      const matchesText=!filter||(!exact&&(e.title.toLowerCase().includes(filter)||publisher?.name.toLowerCase().includes(filter)));
      const tickers=e.tickers.filter(t=>(!restrict||symbols.has(t))&&(!later||later.get(t)?.has(e.id))&&
        (exact?t===exact:matchesText||matching.has(t)));
      if(tickers.length)events.push({...e,tickers});
    }
    el('signals-summary').textContent=events.length+' assessed '+(macro?'macro ':'')+(events.length===1?'report':'reports')+
      ' · Only issuers with a published assessment are tagged.';
    const list = make('ol', 'stream');
    for (const event of events.slice(0, visible)) list.append(signalLine(event, true));
    el('stream').replaceChildren(list);
    if (!events.length) {
      const text=macro?'No macro report has an issuer assessment in this selection.':
        'No assessed reports match this selection. Some reviews use primary sources directly.';
      el('stream').append(empty(text,!!(restrict||filter||(!macro&&source))));
    }
    el('more').hidden = visible >= events.length;
    el('more').textContent = 'Show more signals (' + Math.max(0, events.length - visible) + ')';
  }
  let etfOnly=false;
  const record=t=>data.decisions[t];
  // A display mark is never a revision to the signed investment case.
  const marketClock=zone=>new Intl.DateTimeFormat('sv-SE',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const northClock=marketClock(tz),taipeiClock=marketClock('Asia/Taipei');
  const closeCalendar=new Map();
  function sessionDate(unit){
    // As-of verification is done upstream. Expire alerts if a cached page outlives a session.
    const taiwan=unit==='TWD',minute=Math.floor(Date.now()/60000),last=closeCalendar.get(unit);
    if(last?.minute===minute)return last.date;
    const instant=Math.max(Date.now(),Date.parse(data.asOf));
    const clock=(taiwan?taipeiClock:northClock).format(new Date(instant));
    let date=clock.slice(0,10);
    const early=date==='2026-12-24'||(unit==='USD'&&date==='2027-11-26');
    const close=taiwan?'13:30':early?'13:00':'16:00';
    const back=()=>{date=new Date(Date.parse(date+'T00:00:00Z')-86400000).toISOString().slice(0,10)};
    if(clock.slice(-5)<close)back();
    const closed=unit==='USD'?['2027-01-18','2027-02-15','2027-03-26','2027-05-31','2027-06-18','2027-07-05','2027-09-06','2027-11-25','2027-12-24']:
      unit==='CAD'?['2026-12-28','2027-02-15','2027-03-26','2027-05-24','2027-07-01','2027-08-02','2027-09-06','2027-10-11','2027-12-27','2027-12-28']:[];
    while([0,6].includes(new Date(date+'T00:00:00Z').getUTCDay()) ||
          ['2026-12-25','2027-01-01',...closed].includes(date))back();
    closeCalendar.set(unit,{minute,date});
    return date;
  }
  function exchangeLink(symbol,currency){
    if(currency==='TWD'&&/^\d{4}\.TW$/.test(symbol))
      return 'https://www.twse.com.tw/en/trading/historical/stock-day.html';
    if(currency==='CAD')return 'https://money.tmx.com/en/quote/'+encodeURIComponent(symbol.split('.')[0]);
    if(currency==='USD')return 'https://www.nasdaq.com/market-activity/stocks/'+encodeURIComponent(symbol.toLowerCase().replace('.','-'))+'/historical';
    return '';
  }
  function closingView(symbol,r){
    if(!r)return r;
    const unit=r.currency,loop=data.reviewLoop;
    const tw=unit==='TWD'&&loop?.marks?.rows?.[symbol];
    const pub=tw?{price:tw.close,date:loop.marks.date,currency:'TWD',source:'TWSE',url:exchangeLink(symbol,unit)}:
      loop?.closes?.rows?.[symbol];
    const local=data.personalAsOf && (data.indexPrices?.[symbol]||data.discoveryPrices?.[symbol]);
    const other=unit==='TWD'&&data.market[symbol];
    const q=[pub,local?.status==='ok'&&{...local,source:'Alpaca SIP',personal:true},
      other?.status==='ok'&&{...other,source:'TWSE'}].find(x=>x && x.currency===unit &&
      Number.isFinite(x.price) && x.price>0 && isDay(x.date) && x.date>=r.priceDate && x.date===sessionDate(unit));
    if(!q)return r;
    return {...r,price:q.price,priceDate:q.date,entryClose:q,personal:!!q.personal,
      wait:r.wait==='Proof'&&q.price>(r.band?.[0]??r.target)&&r.target?'Both':r.wait};
  }
  function displayedPrice(r){
    return r.price>0?(r.entryClose?'Close ':'Historical ')+money(r.price,r.currency)+' · '+compactDay(r.priceDate):'Price unavailable';
  }
  function closeEvidence(c){
    const r=effective(c),symbol=useLocal(c)?r?.symbol:c.ticker;
    const prior=useLocal(c)?data.outlooks.taiwan50.decisions[c.tw.code]:record(symbol);
    const currency=r?.currency||c.currency||(!symbol.includes('.')?'USD':'');
    const q=r?.entryClose,url=q?.url||exchangeLink(symbol,currency);
    if(!url)return null;
    const note=make('div','meta close-evidence');
    const source=q?.source||({USD:'Nasdaq',CAD:'TMX',TWD:'TWSE'})[currency];
    note.append(external(symbol+' · '+source+' history ↗',url));
    if(!q&&currency==='USD'&&/^[A-Z]{1,6}([.-][A-Z])?$/.test(symbol)){
      const alt='https://stockanalysis.com/stocks/'+symbol.toLowerCase().replace('.','-')+'/history/';
      note.append(' · ',external('Check daily close ↗',alt));
      const requested=data.reviewLoop?.closes?.requested;
      note.append(' · '+(!requested?'This edition has no exchange verification record':
        !requested.includes(symbol)?'Outside this edition’s price checks':
        data.reviewLoop.closes.rows?.[symbol]?'The verified session is no longer current':'No eligible close passed verification'));
    }
    note.append(q?' · '+money(r.price,currency)+' at the '+stamp(q.date)+' close. ':
      ' · Latest close unverified. Historical prices cannot trigger an entry review. ');
    if(prior)note.append('Decision dated '+stamp(prior.asOf)+' using '+money(prior.price,currency)+' on '+stamp(prior.priceDate)+'.');
    if(q&&r.band)note.append(' Price return to the unchanged range is '+r.band.map(v=>pct(v/r.price-1)).join(' to ')+'.');
    if(q&&alertReached(c))note.append(' Review level reached. Reassess the case before acting.');
    if(prior){
      const recordLine=v=>stamp(v.asOf)+' · '+v.decision+' · '+(v.band?rangeText(v):'Range withheld')+
        (v.alert?' · Review at '+money(v.alert,v.currency):'');
      const trail=panel('12-month valuation history',make('p','',recordLine(prior)));
      if(!prior.band&&prior.target>0)trail.append(make('p','meta','Single historical estimate '+money(prior.target,currency)+'. A second defensible estimate is missing.'));
      if(prior.next)trail.append(make('p','',prior.next));
      for(let v=prior.previous;v;v=v.previous)trail.append(make('p','meta',recordLine(v)));
      trail.append(make('p','meta','A new quote changes the return calculation. A new range requires a dated change in the business or valuation assumptions.'));
      note.append(trail);
    }
    if(!q && prior && (currency==='USD'||currency==='CAD')){
      const compare=make('details','close-compare');
      const label=make('label','',symbol+' price per share ('+currency+')');
      const field=make('input'),clear=make('button','text-button','Clear');
      field.type='text';field.inputMode='decimal';field.autocomplete='off';
      field.maxLength=16;field.placeholder='0.00';
      clear.type='button';
      const result=make('output');
      result.setAttribute('aria-live','polite');
      function calculate(){
        const raw=field.value.trim();
        if(!raw){result.textContent='';field.setAttribute('aria-invalid','false');return;}
        const amount=Number(raw.replaceAll(',',''));
        const valid=/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,3})?$|^\.\d{1,3}$/.test(raw) &&
          amount>0 && amount<=10000000;
        field.setAttribute('aria-invalid',String(!valid));
        if(!valid){result.textContent='Enter a positive price with up to three decimal places.';return;}
        const lines=[];
        if(r.band)lines.push('To the original range '+r.band.map(v=>pct(v/amount-1)).join(' to '));
        else lines.push('No published range');
        if(r.alert>0)lines.push('Review level '+money(r.alert,currency)+' ('+pct(r.alert/amount-1)+' from your price)');
        if(prior.price>0)lines.push(pct(amount/prior.price-1)+' versus the original review price');
        result.textContent=lines.join(' · ');
      }
      field.addEventListener('input',calculate);
      clear.addEventListener('click',()=>{field.value='';calculate();field.focus();});
      label.append(field);
      const controls=make('div','compare-controls');
      controls.append(label,clear);
      compare.append(make('summary','','Compare your own '+symbol+' price'),controls,result,
        make('small','','Illustration only. Scout does not save or send your input, trigger alerts or change the rating.'));
      note.append(compare);
    }
    return note;
  }
  const effective=c=>{
    if(useLocal(c))return localCall(c);
    const r=closingView(c.ticker,record(c.ticker));
    if(r?.entryClose||r?.sessionReview||r?.previous)return r;
    const close=data.outlooks.closing?.quotes?.[c.ticker];
    if(r&&close&&!data.personalAsOf)return {...r,price:close.price,priceDate:close.date,atClose:true,
      wait:r.wait==='Proof'&&close.price>(r.band?.[0]??r.target)&&r.target?'Both':r.wait};
    if(!r?.named&&!c.indexOnly){
      const p=data.valuations[c.ticker]?.price;
      return p && r?{...r,price:p.price,priceDate:p.date,wait:r.wait==='Proof' && (whyWait(data.valuations[c.ticker])==='Both'||p.price>r.band?.[0])?'Both':r.wait}:r;
    }
    return r;
  };
  function priceTag(r){
    return (r.entryClose?r.entryClose.source+' close':'Historical')+' · '+compactDay(r.priceDate);
  }
  const tradeoff=r=>r.target ? r.target/r.price-1 : null;
  const priceRatio=r=>(r.price+r.named.claims)/r.named.base;
  function quickModel(c){
    const r=effective(c),n=r.named,cash=x=>money(x,r.currency);
    const stats=make('span','main-metrics'), current=priceRatio(r);
    stats.append(cell(priceTag(r),cash(r.price)),cell(!r.target?'Deal pending':c.ticker==='TRMB'?'If sales close':'Named estimate',cash(r.target),pct(tradeoff(r))),
      cell(r.decision==='Buy'?'Review above':'Reconsider at',cash(r.alert),alertReached(c,factsFor(c))?'Review now':r.alert?'Review only':'Await terms'),
      cell(n.metric+(r.target?'':' · standalone'),mul(current),'Model basis'),cell('Exit '+n.metric,mul(n.exit),pct(n.exit/current-1)));
    const box=make('span','valuation-preview');
    box.append(stats,make('span','meta','Blind '+cash(r.blind.estimate)+'  ·  Stress '+cash(r.stress)+(r.target?'':'  ·  Broken-deal scenarios only')));
    return box;
  }
  function benchmarks(t,r){
    const peers=[],own=[],references=[];
    for(const item of r.comparisons){
      const mine=item.ticker===t, xs=mine?own:peers;
      for(const [date,multiple] of item.samples)xs.push(multiple);
      references.push(external(item.ticker+' · '+item.samples.map(x=>x[0]+' '+mul(x[1])).join(' / '),item.url));
    }
    const block=make('div','benchmarks');
    const describe=(label,x)=>{
      if(!x.length)return note(label,'No comparable series on this basis.');
      const n=x.length, mean=x.reduce((a,b)=>a+b,0)/n;
      x.sort((a,b)=>a-b);
      const median=(x[Math.floor((n-1)/2)]+x[Math.floor(n/2)])/2;
      const sd=n>1?Math.sqrt(x.reduce((a,b)=>a+(b-mean)**2,0)/(n-1)):null;
      return note(label+' · n = '+n,mul(median)+' median · '+mul(mean)+' mean'+(sd?' · '+mul(sd)+' sample standard deviation':' · Insufficient observations for dispersion'));
    };
    block.append(describe('Own five years · fiscal year ends',own),describe('Other issuers · Dec 2026',peers),
      make('p','meta','Reported ratios from Stock Analysis. The business mix, accounting period, exchange rate and definition of cash can differ from our model. Small samples and peaks distort averages. These observations do not set the target.'));
    if(references.length)block.append(panel('Dates, multiples and comparison sources',...references));
    return block;
  }
  function valuationPath(c,number=6){
    const t=c.ticker,r=effective(c),n=r.named,b=r.blind,cash=x=>money(x,r.currency),current=priceRatio(r);
    const title=!r.target?'If the transaction fails':t==='TRMB'?'Assuming both divestitures close':'What I would pay in twelve months';
    const node=chapter(number,'The stock',title,r.why);
    const body=node.lastChild, retained=current*n.basis-n.claims;
    const formula=(basis,mult,value)=>cash(basis)+' per share × '+mul(mult)+(n.claims>0?' less '+cash(n.claims)+' of net claims':n.claims<0?' plus '+cash(-n.claims)+' of net cash':'')+' = '+cash(value);
    body.append(make('p','return-line',r.decision+' · '+stamp(r.asOf)+'  /  '+priceTag(r)+'  '+cash(r.price)+(r.wait?'  /  '+watchLabel(r):'')),
      note('Starting point · '+n.period,n.financials),note('Operating forecast',n.forecast),
      note('Named valuation · '+n.metric,formula(n.basis,n.exit,r.reference)+'. Rounded for display. '+n.multiple));
    const direction=n.exit/current-1;
    const cashCase=r.currency==='USD'?' For comparison, 3.75% in USD cash would reach '+cash(r.price*1.0375)+'.':' The USD cash return needs a currency assumption for comparison.';
    body.append(note('Operations versus the price investors pay',
      'Holding the '+mul(current)+' reference multiple constant gives '+cash(retained)+' on forecast results ('+pct(retained/r.price-1)+'). '+
      'Moving to '+mul(n.exit)+' means '+(Math.abs(direction)<.005?'a stable multiple':direction>0?'expansion':'contraction')+' of '+pct(direction)+'. '+
      (r.target?'Combined price change '+pct(tradeoff(r))+' before dividends, fees and taxes.'+cashCase:'Standalone values exclude the pending consideration.')),
      benchmarks(t,r),
      note('Independent blind estimate · '+cash(b.estimate),formula(n.base*(1+b.growth/100),b.exit,b.estimate)+'. '+b.reason),
      panel('Anonymity check and calculation',make('p','',b.method),make('p','','Risk band · '+b.risk+'. The independent estimate uses the same per-share unit and claims. The analyst received no name, share price or proposed target.')),
      note('If the thesis fails · '+cash(r.stress),formula(n.bearBasis,n.bearExit,r.stress)+'. '+n.risk),
      note((alertReached(c,factsFor(c))?'Price alert reached. Recheck the business':'Decision rule')+(r.alert?' · Review '+(r.decision==='Buy'?'above ':'near ')+cash(r.alert):''),r.next),
      make('p','meta',r.entryClose?'Original decision used '+cash(record(t).price)+' on '+stamp(record(t).priceDate)+'.':'Historical reference only. Verify the latest official close and listing before acting.'),
      panel('Listing, financial statements and price sources',make('p','',n.listing),make('p','meta','Fund links roll forward. Review marks are from the December 21 file.'),listLinks([...r.priceSources,...n.sources])));
    return node;
  }
  function impactView(x,inside=false){
    const a=make('details','impact'),summary=make('summary');
    summary.append(make('span','eyebrow',x.tickers.join(' · ')+'   /   '+x.verdict),make('strong','',x.heading));
    a.append(summary,make('p','meta','Event · '+x.eventDate+'   /   Published · '+x.publication+'   /   Reviewed · '+x.reviewed+' Toronto'));
    for(const t of x.tickers){
      const c=universe.find(z=>z.ticker===t), r=effective(c),v=factsFor(c);
      const prior=data.companies.find(z=>z.ticker===t);
      a.append(make('p','impact-stats',c.theme+' · '+t+' · '+(prior?prior.decision+' ('+prior.reviewDate+')':'ETF discovery')+' → '+r.decision+
        ' · '+money(r.price,r.currency)+' ('+r.priceDate+') · Estimate '+money(r.target,r.currency)+' · Review '+money(r.alert,r.currency)+
        ' · '+(r.named?mul(priceRatio(r))+' '+r.named.metric:mul(referenceMultiple(v,data.briefs[t]))+' '+v.model.metric)));
      const n=r.named||v.model, cash=z=>money(z,r.currency);
      const current=r.named?priceRatio(r):referenceMultiple(v,data.briefs[t]);
      const direction=!current?'No comparable multiple':Math.abs(n.exit/current-1)<=.05?'Broadly stable':n.exit>current?'Expansion':'Contraction';
      const claims=r.named?n.claims:n.netDebtPerShare;
      const formula=cash(n.basis)+' per share × '+mul(n.exit)+(claims?' '+(claims>0?'−':'+')+' '+cash(Math.abs(claims)):'')+' = '+cash(r.target);
      const compare=panel(t+' · Price, multiple and earlier test',
        make('p','',direction+' · '+formula+'. Price change '+pct(tradeoff(r))+' vs 3.75% USD cash over 12 months. The benchmark is one input.'),
        note('Condition before this review',data.earlier[t]?.trigger||data.research[t].test));
      if(r.named)compare.append(benchmarks(t,r));
      else{
        const k=Object.keys(ratioNames).find(key=>ratioNames[key]===n.metric),g=v.dispersion[k];
        for(const [label,stats] of [['Own five-year window',g.own],['Peers',g.peer]]){
          compare.append(note(label+' · n = '+stats.n,stats.median?mul(stats.median)+' median · '+mul(stats.sd)+' sample standard deviation'+(stats.n<4?' · Small sample':''):'Insufficient comparable observations.'));
        }
      }
      a.append(compare);
    }
    a.append(note('Original evidence',x.check),note('Scout’s assessment',x.impact),note('Next evidence',x.next));
    const chronology=make('div','chronology');
    for(const e of x.reports){
      const pub=e.pulse&&e.published.endsWith('T00:00:00Z')?e.published.slice(0,10):e.published;
      chronology.append(make('p','',e.title),make('p','meta','Published '+stamp(pub)+' · First seen by Scout '+stamp(e.firstSeen)+' Toronto'));
      if(e.pulse)chronology.append(note('Pulse AI Market · '+stamp(e.pulse.at),e.pulse.implication));
    }
    if(!x.reports.length)chronology.append(make('p','meta','First recorded in this analysis on '+x.reviewed+'. No earlier feed timestamp attributed.'));
    chronology.append(make('p','meta','Dates on the same day may not establish order. Earlier disclosures and review-day evidence receive no prediction credit. No share return is attributed to an operating event.'));
    a.append(panel('Publication history and Pulse interpretation',chronology),listLinks(x.sources));
    if(!inside)for(const t of x.tickers)a.append(anchor('Open '+t+' research →','#review-'+t));
    return a;
  }
  function forCompany(t){
    const a=make('div','in-case');
    for(const x of data.impacts.filter(x=>x.tickers.includes(t)))a.append(impactView(x,true));
    return a;
  }
  function digest(){
    const log=el('decisions-log');
    log.replaceChildren(make('p','eyebrow','Review desk  /  '+stamp(data.impacts[0].reviewed)),make('h2','','What changed the investment case?'),
      make('p','meta','Related reports are grouped by investment case. The source log tracks collection coverage.'),
      ...data.impacts.map(x=>impactView(x)));
    const highlights=el('spotlight');
    highlights.replaceChildren();
    highlights.append(anchor('Taiwan 50 →','#0050'),anchor('Nasdaq-100 →','#nasdaq100'),
      anchor('Industry research →','#research'),anchor('Previous reviews →','#rerated'));
  }

  function filingView(r){
    const dollars=n=>n==null?'—':'$'+n.toLocaleString('en-US',{maximumFractionDigits:2})+'M';
    const detail=make('div','filing-data');
    if(r.end){
      detail.append(make('p','meta',r.start+' to '+r.end+' vs '+r.priorStart+' to '+r.priorEnd+' · USD millions'),
        make('p','','Sales '+dollars(r.sales)+' vs '+dollars(r.priorSales)+' · Operating profit '+dollars(r.op)+' vs '+dollars(r.priorOp)+' · Net income '+dollars(r.net)+' vs '+dollars(r.priorNet)));
      if(r.tag)detail.append(make('p','meta',r.tag));
      if(r.url)detail.append(external('Source filing',r.url));
    }else detail.append(make('p','meta','No matched quarterly pair in the selected SEC frames.'));
    if(r.note)detail.append(make('p','quote-caution',r.note));
    for(const f of r.filings)detail.append(external(f.form+' · Filed '+f.date,f.url));
    const cik=String(r.cik).padStart(10,'0');
    detail.append(external('All SEC filings','https://www.sec.gov/edgar/browse/'+'?CIK='+cik));
    for(const t of r.tickers){
      const p=data.indexPrices?.[t];
      if(p?.status==='ok')detail.append(make('p','',t+' · Private Alpaca SIP · '+money(p.price,'USD')+' on '+stamp(p.date)));
    }
    return panel('Quarterly comparison and recent filings · '+r.sector+' · '+r.weight.toFixed(3)+'% weight',detail);
  }
  el('origins').addEventListener('click',()=>{etfOnly=!etfOnly;selected='All';renderMatches();});

  // Preserve the previous dated valuation and chart intact inside the archive.
  function reassessment(c){
    const t=c.ticker,prior=data.companies.find(r=>r.ticker===t);
    const box=make('details','review'),story=data.briefs[t],summary=reviewSummary(c,factsFor(c));
    box.id='review-'+t;
    summary.append(quickModel(c));box.append(summary);
    box.addEventListener('toggle',()=>{
      if(!box.open && box.isConnected && location.hash==='#review-'+t)window.history.replaceState(null,'',themeHash(active?.id));
      if(!box.open||box.children.length>1)return;
      const body=make('div','dossier'),flow=make('div','reading-path'),intro=make('section','decision-note');
      intro.append(make('h3','','What could surprise investors'),make('p','',story.judgment),
        make('p','review-flag','Earlier '+prior.decision+' → '+c.decision+' · '+data.earlier[t].testNote));
      flow.append(intro,authoredStep(story,'need',1,'The customer'),authoredStep(story,'edge',2,'The advantage'),
        authoredStep(story,'payoff',3,'The economics'),authoredStep(story,'downside',4,'What could go wrong'),
        authoredStep(story,'test',5,'The next test'),valuationPath(c));
      const old=panel('Previous Buy · superseded on '+stamp(c.reviewDate),make('p','quote-caution','Historical analysis follows, including earlier price alerts and assumptions. The current decision is Watch.'),stepList(prior,factsFor(c),story),support(prior,factsFor(c),recent(c),story));
      const refs=make('div','support');refs.append(panel('Business evidence',listLinks(story.sources)),old);
      const links=make('div','links'),close=make('button','text-button','Close case ↑');
      close.type='button';close.addEventListener('click',()=>{box.open=false;summary.focus();});
      links.append(anchor('Link to '+t+' case','#review-'+t),close);
      body.append(forCompany(t),flow,refs,links);box.append(body);
    });
    return box;
  }
  function trackedCard(c){
    const box=make('details','review tracked');
    box.id='review-'+c.ticker;
    const x=data.research[c.ticker], summary=reviewSummary(c,null);
    summary.append(quickModel(c));
    const signals=reportsFor(c.ticker);
    const quote=data.discoveryPrices?.[c.ticker];
    if(quote?.status==='ok' && !effective(c).personal)summary.append(make('span','meta personal-price',
      money(quote.price,c.currency)+' · '+stamp(quote.date)+' · Private Alpaca SIP'));
    box.append(summary);
    box.addEventListener('toggle',()=>{
      if(!box.open && box.isConnected && location.hash==='#review-'+encodeURIComponent(c.ticker))
        window.history.replaceState(null,'',themeHash(active?.id));
      if(!box.open||box.children.length>1)return;
      const body=make('div','dossier'), flow=make('div','reading-path');
      const question=make('section','decision-note');
      question.append(make('h3','','What could surprise investors'),make('p','',x.surprise),
        make('p','return-line','Operating forecast · '+stamp(x.asOf)+' to '+forecastWindow(x)+' · '+x.confidence.toLowerCase()+' confidence'));
      if(c.ticker==='TSM')question.append(note('What would justify owning it',
        'At the $358.04 review mark, repeating the current multiple on my earnings forecast would give about $489. My $466 estimate allows the multiple to fall. If assembly moves away and margins shrink, I get $247. That is why I would review the case above $375.'));
      if(quote && quote.status!=='ok')question.append(make('p','quote-caution',quote.reason));
      flow.append(question, chapter(1,'The customer','Why a customer would pay',x.need),
        chapter(2,'The evidence','What has already happened',x.evidence),
        chapter(3,'The economics','What reaches the business',x.economics),
        chapter(4,'The other side','What could overturn the forecast',x.challenge),
        chapter(5,'The next test','How to score the prediction',x.test));
      const refs=make('div','support');
      const source=make('div','references');
      x.sources.forEach(s=>source.append(external(s.label,s.url)));
      refs.append(panel('Sources and filings ('+x.sources.length+')',source),
        panel('Original ETF discovery · '+stamp(c.asOf),note(c.fund+' · '+c.theme,c.reason),external(c.fund+' holdings',c.url),
          note('Initial hypothesis',data.forecasts[c.ticker].prediction),evidenceFirst(c)));
      if(signals.length){
        const stream=make('ol','substream');
        for(const e of signals)stream.append(signalLine(e,false));
        refs.append(panel('Assessed reports ('+signals.length+')',stream));
      }
      flow.append(valuationPath(c));
      body.append(forCompany(c.ticker),flow,refs);
      const links=make('div','links'), close=make('button','text-button','Close case ↑');
      close.type='button';
      close.addEventListener('click',()=>{box.open=false;summary.focus({preventScroll:true});box.scrollIntoView({block:'start'});});
      links.append(anchor(c.theme,themeHash(c.theme)),anchor('Link to '+c.ticker+' case','#review-'+encodeURIComponent(c.ticker)),close);
      body.append(links);
      box.append(body);
    });
    return box;
  }
  // A research mention can supply evidence without authorizing a stock decision.
  let companies=[], researchByTicker=new Map(), aliases=new Map();
  const topicFilter=()=>el('industry-filter').value;
  const refsFor=t=>researchByTicker.get(t)||[];
  const isExact=(t,q)=>aliases.get(q.toUpperCase())===t;
  // Keep the local listing, portfolio weight and any U.S. research on one issuer card.
  const localCall=c=>c.tw&&closingView(c.tw.code+'.TW',data.outlooks.taiwan50.decisions?.[c.tw.code]);
  const useLocal=c=>!!localCall(c)&&(c.ticker!=='TSM'||topicFilter()==='0050'||/^(twse:)?2330(\.tw)?$/i.test(query()));
  const decisionFor=c=>useLocal(c)?localCall(c).decision:c.decision;
  function localCase(c){
    const r=c.tw,d=data.outlooks.taiwan50.decisions[c.tw.code],n=d.named,b=d.blind,f=d.financials;
    const area=make('section','entry-case'),cash=x=>money(x,'TWD'),px=d.price,lo=d.band[0];
    const fin=d.metric==='P/B',basis=fin?'book value':'earnings',unit=x=>'NT$'+figure(x/1e6)+'bn';
    const direction=Math.abs(n.exit/d.current-1)<.02?'roughly stable':n.exit>d.current?'higher':'lower';
    const formula=x=>cash(x.forecast)+' × '+mul(x.exit)+' = '+cash(x.value);
    const signals=make('div','entry-signals');
    signals.append(note('How I expect customers to respond',r.view),note('How a rival could win',r.rival));
    area.append(make('div','eyebrow',d.symbol+' · First rating · '+stamp(d.asOf)),
      make('h3','',d.decision+(d.wait?' · '+watchLabel(d):'')+' at '+cash(px)),
      signals,note('What the company reported',r.fact),
      note('My operating assumption',n.reason),note('Why the estimates differ',d.rule));
    if(d.cashReview)area.append(note('Cash conversion · January–September 2026 vs 2025',d.cashReview));
    const values=make('div','entry-values');
    values.append(cell('At the Dec 22 close',pct(lo/px-1),'To the lower estimate'),
      cell('If the stock rises 10% first',pct(lo/(px*1.1)-1),'To the lower estimate'),
      cell('Downside case',pct(d.stress.value/px-1),cash(d.stress.value)+' per share'));
    area.append(make('h4','','12-month target range · '+rangeText(d)+' by '+stamp(d.horizon)),values,
      make('p','meta','Price changes exclude dividends and fees. Losses can exceed the downside case. At the lower estimate, the change in the USD value of NT$1 that would tie 3.75% USD cash is '+pct(1.0375*px/lo-1)+'. This calculation holds the stock estimate fixed.'),
      note('Named estimate · '+formula(n),n.bridge),
      note('Why pay '+mul(n.exit)+' '+d.metric+'?',n.multipleWhy),
      note('Independent blind estimate · '+formula(b),b.method),
      ...(d.alternative?[note('Reconciled second estimate · '+formula({...d.second,exit:d.alternative.exit}),d.alternative.reason)]:[]),
      note('Operating growth versus the multiple','With '+basis+' per share moving from '+cash(d.base)+' to '+cash(n.forecast)+' ('+pct(n.growth/100)+'), keeping the starting '+mul(d.current)+' gives '+cash(d.unchanged)+' ('+pct(d.unchanged/px-1)+'). A '+direction+' multiple of '+mul(n.exit)+' changes that by '+cash(n.value-d.unchanged)+' per share.'),
      note('Downside · '+cash(d.stress.forecast)+' × '+mul(n.stressExit)+' = '+cash(d.stress.value),n.stress),
      note(d.decision==='Buy'?'When to exit or reassess':'When to reconsider',n.exitRule),
      note('Next operating test',r.test),
      make('p','meta','Review '+(d.decision==='Buy'?'above ':'at or below ')+cash(d.alert)+'. Crossing this level only triggers a review.'));
    const inputs=panel('Check the model inputs and sources',
      note(fin?'September 2026 book per share':'Trailing earnings through September 2026',
        (fin?'Reported book per ordinary share of '+cash(f.bv)+' reconciles to the rounded TWSE P/B.':'Approximate four-quarter EPS of '+cash(d.base)+' comes from '+cash(px)+' divided by the rounded TWSE P/E of '+mul(r.pe)+'. Nine-month reported EPS was '+cash(r.eps)+'.')+' Growth to '+d.period+' covers a 15-month shift in period ends. The price horizon is one year.'),
      note('Nine months ended September 2026','Parent earnings '+unit(f.parent)+' of '+unit(f.net)+' consolidated profit. '+(fin?'Group net revenue '+unit(f.income)+' and parent comprehensive income '+unit(f.comp)+'.':'Operating profit '+unit(r.op)+' and non-operating income '+unit(f.nonop)+'.')),
      note('Blind review · '+b.confidence+' confidence','The reviewer saw rounded operating and balance-sheet ratios scaled to 100 per share, with the name, quote and named estimates withheld. No recognition was reported. After restoring the units, the model assumes '+pct(b.growth/100)+' growth in '+basis+' per share. '+b.risk),
      make('p','meta',(d.alternative?'The target range uses the named and reconciled estimates. The raw blind figure is shown for comparison.':'The range spans the named and blind estimates.')+' A wide range signals uncertainty. Fund membership has no role in the decision.'),
      listLinks([...new Map([r.source,...(r.more||[]),...n.sources].map(s=>[s.url,{label:s.label+' · '+stamp(s.date),url:s.url}])).values(),
      ...['06','07'].map((k,i)=>({label:'TWSE · Q3 '+(i?'balance sheets':'income statements'),url:'https://openapi.twse.com.tw/v1/opendata/t187ap'+k+'_L_'+(fin?'fh':'ci')}))]));
    area.append(inputs);
    if(c.ticker==='TSM')area.append(anchor('See the separate TSM U.S. ADR decision →','#review-TSM'));
    return area;
  }
  function localCard(c){
    const d=localCall(c),r=c.tw,cash=x=>money(x,'TWD');
    const box=make('details','review index-case local-rated'),summary=make('summary','card-top');
    box.id='review-'+c.ticker;
    const names=make('span','names'),view=make('span','forecast'),meta=make('span','forecast-meta'),tag=badge(d.decision);
    if(d.wait)tag.textContent='Watch · '+watchLabel(d);
    names.append(make('strong','symbol',d.symbol),make('span','company',r.name+' · '+r.short),tag,
      make('span','case-sector',r.industry),make('span','tw-weight','0050 · '+r.weight.toFixed(2)+'%'));
    view.append(make('strong','prediction',d.why),make('span','reasoning',r.need));
    const quote=make('span','case-quote');
    quote.append(make('span','',displayedPrice(d)),make('span','','12m range '+rangeText(d)));
    meta.append(make('span','open-label','Read the case'),make('span','shut-label','Close'),make('span','','12–24 months · '+r.confidence.toLowerCase()+' confidence'),
      make('span','review-day','Rated '+stamp(d.asOf)),quote);
    const preview=make('span','valuation-preview'),stats=make('span','main-metrics');
    stats.append(cell(d.entryClose?'TWSE close':'Historical',cash(d.price),stamp(d.priceDate)),cell('12-month range',rangeText(d),d.entryClose?d.band.map(x=>pct(x/d.price-1)).join(' to '):'Verify close','card-range'),
      cell(d.decision==='Buy'?'Review above':'Reconsider at',cash(d.alert),alertReached(c)?'Review now':'Review only'),
      cell('Starting '+d.metric,mul(d.entryClose&&d.base>0?d.price/d.base:d.current),d.metric==='P/E'?'Trailing':'September book'),cell('Exit '+d.metric,mul(d.named.exit),'Named estimate'));
    preview.append(stats);summary.append(names,view,meta,preview);box.append(summary);
    box.addEventListener('toggle',()=>{
      if(!box.open){
        if(box.isConnected&&['#review-'+c.ticker,'#review-'+d.symbol].includes(location.hash))
          window.history.replaceState(null,'',topicFilter()==='0050'?'#0050':themeHash(active?.id));
        return;
      }
      if(box.children.length>1)return;
      const body=make('div','dossier'),links=make('div','links'),close=make('button','text-button','Close case ↑');
      body.append(localCase(c),evidenceFor(c));
      if(recent(c).length)body.append(panel('Assessed reports',...recent(c).map(e=>signalLine(e,false))));
      close.type='button';
      close.addEventListener('click',()=>{box.open=false;summary.focus({preventScroll:true});box.scrollIntoView({block:'start'});});
      links.append(anchor('Link to '+d.symbol+' case','#review-'+d.symbol),close);body.append(links);box.append(body);
    });
    return box;
  }
  function addTaiwan(tw){
    const sectors=new Map();
    for(const [i,r] of tw.rows.entries()){
      let c=directoryByTicker.get(r.ticker);
      if(!c){
        c={ticker:r.ticker,company:r.name,reviewDate:tw.reviewed,leadOnly:true};
        companies.push(c);
        directoryByTicker.set(r.ticker,c);
      }
      c.tw=r;
      c.twRank=i;
      if(c.leadOnly){
        c.trigger=r.test;c.reviewDate=tw.reviewed;
        const d=localCall(c);
        if(d)Object.assign(c,{leadOnly:false,theme:r.industry,decision:d.decision,target:d.target,currency:'TWD'});
      }
      for(const code of [r.code,r.code+'.TW','TWSE:'+r.code])aliases.set(code,r.ticker);
      sectors.set(r.sector,(sectors.get(r.sector)||0)+1);
    }
    const selector=el('tw-sector'),prior=selector.value;
    selector.replaceChildren(new Option('All industries · 50',''),...[...sectors].map(([g,n])=>new Option(g+' · '+n,g)));
    if(sectors.has(prior))selector.value=prior;
    const sum=n=>tw.rows.slice(0,n).reduce((acc,r)=>acc+r.weight,0);
    const intro=el('tw-overview'),chart=make('div','tw-chart');
    const bands=[['TSMC',sum(1)],['Next four',sum(5)-sum(1)],['Other stocks',sum(50)-sum(5)],['Futures',100-sum(50)]];
    const ns=document.querySelector('svg').namespaceURI;
    const bar=document.createElementNS(ns,'svg');
    bar.setAttribute('viewBox','0 0 1000 10');bar.setAttribute('preserveAspectRatio','none');bar.setAttribute('aria-hidden','true');
    let start=0;
    for(const [label,w] of bands){
      const rect=document.createElementNS(ns,'rect');
      rect.setAttribute('x',start);rect.setAttribute('y',0);rect.setAttribute('width',w*10);rect.setAttribute('height',10);
      bar.append(rect);start+=w*10;
      if(label!=='Futures')chart.append(make('span','',label+' '+w.toFixed(2)+'%'));
    }
    chart.prepend(bar);
    const line=make('p','tw-title');
    line.append(make('strong','',tw.name),make('span','meta','Holdings · '+stamp(tw.asOf)));
    const stock=code=>tw.rows.find(r=>r.code===code);
    const thesis=make('p','');
    thesis.append('The five largest holdings account for '+sum(5).toFixed(2)+'%. My first comparison is ',
      anchor('Elite Material ('+mul(stock('2383').pe)+' earnings)','#review-2383.TW'),' against ',anchor('Accton ('+mul(stock('2345').pe)+')','#review-2345.TW'),
      '. A customer risks a board redesign when changing materials. It can move assembly to a different supplier more easily. I expect Elite to keep more pricing power, but its higher multiple leaves less room for error.');
    const calls=Object.values(tw.decisions||{});

    const picks=make('div','links');
    picks.append(anchor('Only Buys →','#0050-buy'));
    for(const r of tw.rows)if(tw.decisions?.[r.code]?.decision==='Buy')picks.append(anchor(r.name,'#review-'+r.code+'.TW'));
    intro.replaceChildren(line,picks);
    if(!calls.length)intro.replaceChildren(line);
    const audit=tw.roster;
    const status=audit.status==='matched'?'Yuanta membership matched on '+stamp(audit.date)+'.':
      audit.status==='changed'?'Yuanta’s '+stamp(audit.date)+' file differs. Added '+audit.added.join(', ')+'. Removed '+audit.removed.join(', ')+'. The reviewed list remains dated '+stamp(tw.asOf)+'.':
      audit.status==='unavailable'?'Latest Yuanta check unavailable. The dated holdings below are retained.':'Dated holdings snapshot.';
    const details=panel('Portfolio concentration, dates and sources',chart,thesis,
      make('p','',status+' The December index change added Formosa Plastics (1301) and removed King Yuan Electronics (2449).'),
      make('p','','47 issuers are new to Scout. TSMC, MediaTek and ASE already had cases. The Taiwan ratings are independent of the fund weights. The TSM U.S. depositary share has its own USD valuation.'),
      make('p','','Weights come from Yuanta and are rounded. Two January 2027 futures contracts are excluded from the stock list. The 50 positions at December 23 local closes reconcile to the reported equity value within NT$4. The chart’s unlabelled remainder includes futures and rounding.'),
      make('p','','Local price comparisons use December 22 to match the rest of Scout. The December 23 portfolio was known later. This is a research snapshot, not a historical trade. Select the stated date on the exchange pages.'),
      listLinks(tw.sources));
    if(['changed','unavailable'].includes(audit.status))intro.append(make('p','quote-caution',status));
    intro.append(details);
    el('tw-source').replaceChildren(anchor('0050 · Taiwan 50 →','#0050'),make('p','meta',status),listLinks(tw.sources.slice(0,4)));
  }
  function twStats(values){
    if(!values.length)return 'No comparable sample';
    const sorted=values.slice().sort((a,b)=>a-b),n=values.length;
    const middle=(sorted[Math.floor(n/2)]+sorted[Math.floor((n-1)/2)])/2;
    const mean=values.reduce((a,b)=>a+b,0)/n;
    const sd=n>1?Math.sqrt(values.reduce((a,v)=>a+(v-mean)**2,0)/(n-1)):null;
    return mul(middle)+' median · n = '+n+' · sample SD '+(sd===null?'unavailable':mul(sd));
  }
  function taiwanEvidence(c){
    const r=c.tw,tw=data.outlooks.taiwan50,box=make('section','company-evidence taiwan-case');
    const cash=n=>money(n,'TWD'),unit=n=>'NT$'+(n/1e6).toLocaleString('en-US',{maximumFractionDigits:2})+'bn';
    const id=r.code+'.TW · '+r.short+' · '+r.industry;
    const peers=r.peers.map(code=>tw.rows.find(x=>x.code===code)),key=r.metric==='P/B'?'pb':'pe';
    const moves=make('div','entry-signals');
    moves.append(note('What the customer needs',r.need),note('What could prove me wrong',r.rival));
    const origin=make('p','meta','0050 · '+r.weight.toFixed(2)+'% · '+figure(r.qty)+' ordinary shares on '+stamp(tw.asOf)+'. Holdings are a research lead.');
    box.append(make('div','eyebrow',id),origin);
    if(!useLocal(c)){
      const d=localCall(c);
      if(d)box.append(anchor(d.symbol+' · '+d.decision+' · '+rangeText(d)+' · Local case →','#review-'+d.symbol));
      box.append(make('h3','',r.view),make('p','meta',r.confidence+' confidence · 12–24 months from '+stamp(tw.reviewed)),moves,
        note('What the issuer reported',r.fact),listLinks([r.source,...(r.more||[])].map(s=>({label:s.label+' · '+stamp(s.date),url:s.url}))),
        note('Next operating test',r.test));
    }
    const figures=make('div','tw-values');
    figures.append(cell('TWSE · Dec 22',cash(r.close22),'Local ordinary share'),cell('Trailing P/E',mul(r.pe),'Four quarters'),
      cell('Price to book',mul(r.pb),'Q3 2026 book'),cell('Nov revenue',pct(r.nov/r.novPrior-1),'Year over year'));
    box.append(figures);
    const observations=r.history.map(([,v])=>v).sort((a,b)=>a-b);
    if(observations.length>=3){
      const n=observations.length,median=(observations[Math.floor(n/2)]+observations[Math.floor((n-1)/2)])/2;
      const change=r[key]/median-1,unit=r.metric==='P/E'?'earnings':'book value';
      const msg=change>=0?'would have to rise '+pct(change).slice(1):'could fall '+pct(change).slice(1);
      box.append(note('What the multiple implies', 'At '+mul(r[key])+' '+r.metric+', the shares trade '+pct(Math.abs(change)).slice(1)+(change>=0?' above ':' below ')+'their '+mul(median)+' median across '+n+' available year ends. If that median returned, '+unit+' per share '+msg+' for the price to stay flat. This sensitivity assumes no change in share structure.'));
    }
    const history=r.history.map(([day,v])=>day.slice(0,4)+' '+mul(v)).join(' · ');
    const comparison=panel('Is the price unusual? · '+r.metric,
      note('Own history · up to five year ends',twStats(r.history.map(([,v])=>v))+(history?'. '+history:'')),
      note('0050 peers · '+(r.peerGroup||'no close match'),twStats(peers.map(p=>p[key]))),
      make('p','meta','Positive TWSE multiples at the last trading day of 2021–25, where available. Peer observations use the December 22, 2026 close. Business mix, accounting changes and small samples limit the comparison. A discount alone does not justify a Buy.'));
    if(peers.length){
      const links=make('div','links');
      for(const p of peers)links.append(anchor(p.name+' '+mul(p[key]),'#review-'+p.code+'.TW'));
      comparison.insertBefore(links,comparison.lastChild);
    }
    const latest=tw.roster.weights[r.code];
    const audit=panel('Sales, profits and share checks',
      note('November 2026',unit(r.nov)+' versus '+unit(r.novPrior)+' a year earlier. January–November '+unit(r.ytd)+' versus '+unit(r.ytdPrior)+' ('+pct(r.ytd/r.ytdPrior-1)+').'),
      note('January–September 2026','Reported revenue '+unit(r.nineSales)+'. '+(r.op==null?'For financial groups, funding, underwriting and investment gains can dominate reported revenue.':'Operating profit '+unit(r.op)+' ('+(r.op/r.nineSales*100).toFixed(1)+'% margin).')+' Basic EPS '+cash(r.eps)+'. The exchange P/E uses four reported quarters.'),
      note('Local market · TWD','December 22 close '+cash(r.close22)+' on '+figure(r.volume22)+' shares. December 23 close '+cash(r.close23)+' on '+figure(r.volume23)+' shares. Both sessions showed trading. '+(r.action||'The two trading dates do not establish the full corporate action history.')),
      make('p','meta','TWSE figures use the November revenue file dated December 17 and the September financial statements available December 23. Source pages may advance to a later period.'),
      listLinks(tw.sources.slice(0,9)));
    if(latest&&tw.roster.date>tw.asOf)audit.append(make('p','meta','Latest weight · '+latest.toFixed(2)+'% on '+stamp(tw.roster.date)));
    box.append(comparison,audit,anchor('All 0050 holdings →','#0050'));
    return box;
  }
  function industrySetup(){
    const src=data.outlooks, menu=el('industry-filter'), previous=menu.value;
    const topics=new Set(),nd=src.nasdaq100;
    const roster=new Map((nd?.rows||[]).map(row=>[row.ticker,row]));
    researchByTicker=new Map();
    aliases=new Map();
    companies=[...universe];
    for(const [ticker,x] of Object.entries(src.names)){
      if(!x.angle)continue;
      if(!directoryByTicker.has(ticker)){
        const c={ticker,company:x.name,leadOnly:true};
        companies.push(c);directoryByTicker.set(ticker,c);
      }
    }
    if(nd){
      for(const [ticker,x] of Object.entries(nd.cases)){
        const r=record(ticker);
        const c={ticker,company:roster.get(ticker).name,leadOnly:!r,discovery:x,reviewDate:r?.asOf||nd.date,theme:'Nasdaq-100',decision:r?.decision,trigger:r?.next,currency:'USD'};
        companies.push(c);directoryByTicker.set(ticker,c);
      }
      const compared=Object.keys(data.notebook).filter(t=>data.notebook[t].recheck?.belowAll);
      const gaining=compared.filter(t=>constantMultiple(t)>0).length;
      el('check-intro').replaceChildren(make('strong','',compared.length+' dated marks below all three estimates. '),
        document.createTextNode('At the original multiple, the named forecasts imply gains for '+gaining+' companies. The other '+(compared.length-gaining)+' need investors to pay more per dollar of business performance or the business to beat the forecast. The default order shows the highest returns at a flat multiple first. These are historical comparisons, excluding dividends. '),anchor('How the estimates work →','#how'));
      const listed=src.reassessment.listing;
      el('listing-check').replaceChildren(panel('Listing and price checks · '+stamp(listed.date),
        make('p','',listed.listed.length+' U.S. share classes matched the symbol directory and showed no halt at 11:32 a.m. Toronto. This snapshot cannot establish split history, current trading status or an official close.'),
        listLinks([{label:'Nasdaq Trader directory',url:listed.sources.listing.url},{label:'SEC identifiers',url:listed.sources.issuer.url},
          {label:'Nasdaq Trader · halts',url:listed.sources.halts[0].url},{label:'NYSE · halts',url:listed.sources.halts[1].url}])));
      el('roster-intro').replaceChildren(make('strong','','Nasdaq-100 · '+stamp(nd.date)+' '),
        document.createTextNode(nd.rows.length+' companies across '+nd.shareCount+' share classes. '+Object.keys(nd.cases).length+' new business forecasts appear under All. The rating filters show only companies with a dated investment decision.'),
        panel('Membership and sources',make('p','','Matched Nasdaq’s list with the prior day’s QQQ holdings. Alphabet appears once. Changes effective '+stamp(nd.effective)+' added '+nd.added.join(', ')+' and removed '+nd.removed.join(', ')+'.'),listLinks(nd.sources)));
    }
    if(src.taiwan50)addTaiwan(src.taiwan50);
    for(const [ticker,r] of Object.entries(recommendations())){
      if(!directoryByTicker.has(ticker)){
        const c={ticker,company:r.name,leadOnly:true};
        companies.push(c);directoryByTicker.set(ticker,c);
      }
      Object.assign(directoryByTicker.get(ticker),{decision:r.decision,trigger:r.test});
    }
    for(const c of companies){
      c.ndx=roster.has(c.ticker);
      for(const symbol of roster.get(c.ticker)?.tickers||[])aliases.set(symbol,c.ticker);
      for(const symbol of c.indexRow?.tickers||[c.ticker])aliases.set(symbol,c.ticker);
      if(/^0\d+[.]HK$/.test(c.ticker))aliases.set(c.ticker.slice(1),c.ticker);
    }
    const add=(ticker,ref)=>{
      if(!directoryByTicker.has(ticker))return;
      const refs=refsFor(ticker);
      refs.push(ref);
      researchByTicker.set(ticker,refs);
    };
    src.readings.forEach((item,i)=>item.groups.forEach((g,j)=>{
      if(!g.industry)return;
      topics.add(g.industry);
      for(const t of g.tickers)add(t,{item,g});
      for(const x of src.applications||[]){
        if(x.reading===i&&x.group===j)for(const t of x.tickers)add(t,{item,g,why:x.why});
      }
    }));
    for(const c of companies){
      if(c.leadOnly)c.theme=c.tw?c.tw.industry:c.discovery?'Nasdaq-100':refsFor(c.ticker)[0]?.g.industry||'Industry research';
      const single=src.names[c.ticker]||recommendations()[c.ticker];
      const local=c.tw?['0050','Taiwan 50',c.tw.name,c.tw.short,c.tw.ename,c.tw.sector,c.tw.industry,c.tw.view,c.tw.need,c.tw.rival,c.tw.test]:[];
      c.topics=[...local,recommendations()[c.ticker]?.why,...Object.values(entryFor(c.ticker)||c.discovery||{}),single?.name,single?.angle,single?.view,...refsFor(c.ticker).flatMap(({item,g,why})=>
        [item.author,g.industry,g.topic,why||g.view])].filter(Boolean).join(' ').toLowerCase();
    }
    menu.replaceChildren(new Option('All topics',''),new Option('0050 · Taiwan 50','0050'),new Option('Dec 22 reviews','rerated'),new Option('Early review','early'),new Option('Nasdaq-100','nasdaq100'),new Option('Earlier comparison','crosscheck'),new Option('Recent research','research'),
      new Option('New companies','leads'),...Array.from(topics).sort().map(v=>new Option(v,v)));
    if([...menu.options].some(o=>o.value===previous))menu.value=previous;
  }
  function topicMatch(c){
    const topic=topicFilter();
    if(!topic)return true;
    if(topic==='0050')return !!c.tw;
    if(topic==='nasdaq100')return c.ndx;
    if(topic==='rerated')return !!record(c.ticker)?.sessionReview;
    if(topic==='crosscheck')return !!data.notebook[c.ticker]?.recheck?.belowAll;
    if(topic==='early')return priorities().includes(c.ticker);
    if(topic==='leads')return !!c.leadOnly;
    return refsFor(c.ticker).some(({g})=>topic==='research'||topic===g.industry);
  }
  function evidenceFor(c){
    const t=c.ticker,src=data.outlooks,single=src.names[t];
    const refs=[...refsFor(t)].sort((a,b)=>Number(a.g.industry!==topicFilter())-Number(b.g.industry!==topicFilter())||Number(!!a.why)-Number(!!b.why));
    const x=c.discovery;
    if(!refs.length&&!x&&!c.tw)return null;
    const area=c.tw?taiwanEvidence(c):make('section','company-evidence');
    if(c.tw&&!refs.length)return area;
    if(x){
      area.append(make('div','eyebrow','Business forecast · '+x.months+' months · '+x.confidence.toLowerCase()+' confidence'),
        note('What we know',x.read),opposingView(t),note('Test the forecast',x.signal),note('What would change my mind',x.breaks),
        listLinks(x.sources),make('p','meta','The operating test is separate from the dated stock decision.'));
      return area;
    }
    if(c.leadOnly&&opposingView(t))area.append(opposingView(t));
    if(single){
      area.append(make('div','eyebrow','Scout’s company assessment · '+stamp(src.date)),
        make('p','',single.view),external(single.label,single.url));
    }
    for(const [i,{item,g,why}] of refs.entries()){
      const block=make('div','topic-copy');
      block.append(make('div','meta',g.industry+' · '+(why?'Scout’s industry comparison':'Named in the source · Scout’s assessment')),
        make('h4','',g.topic),make('p','',why||g.view));
      const context=make('div','source-context');
      context.append(note('What the source says',item.idea),make('p','meta',item.verified));
      const latest=item===src.readings[0]&&studyLinks(t);
      if(latest)context.append(latest);
      else if(why)context.append(note('Scout’s industry test',g.view));
      const other=g.tickers.filter(k=>k!==t&&directoryByTicker.has(k));
      if(other.length){
        const links=make('div','links');
        for(const id of other)links.append(anchor(id,'#review-'+encodeURIComponent(id)));
        block.append(make('p','meta','Compare with'),links);
      }
      const sources=item===src.readings[0]?item.sources.slice(0,2):item.sources;
      const related=sources.filter(x=>x.url!==single?.url);
      if(related.length)context.append(listLinks(related));
      block.append(external(item.author+' · '+stamp(item.date),item.url),
        panel('Source details and limits',context));
      if(!i)area.append(block);
      else area.append(panel(g.industry+' · '+item.author,block));
    }
    if(c.leadOnly&&!c.tw)area.append(make('p','meta','Industry research only. A financial review and independent valuation are still needed for an investment decision.'));
    return area;
  }
  function researchSources(){
    const host=el('research-sources'),src=data.outlooks;
    const method=src.readings.at(-1);
    el('research-method').replaceChildren(panel('Seven checks for a company case',
      external(method.author+' · '+stamp(method.date),method.url),
      make('p','',method.idea),make('p','meta',method.verified),
      ...method.groups.map(g=>note(g.topic,g.view)),listLinks(method.sources)));
    const refs=make('div','research-list');
    for(const item of src.readings){
      const noteBox=make('div','research-citation');
      noteBox.append(external(item.author+' · '+stamp(item.date),item.url),make('p','meta',item.verified),listLinks(item.sources));
      refs.append(noteBox);
    }
    const bibliography=make('div','links');
    for(const x of src.directory)bibliography.append(x.url?external(x.label,x.url):make('span','meta',x.label+' · access limited'));
    refs.append(panel('Kavrak’s directory · 54 institutional outlooks',make('p','meta','The industry comparison covers the five featured reports. Four of the 54 links had access limits.'),bibliography));
    host.replaceChildren(panel('Industry research sources · '+stamp(src.date),
      make('p','','The original authors are credited separately from Scout’s analysis. No Pulse interpretation was used for these posts.'),anchor('See the companies →','#industry-companies'),refs));
  }
  function pricePreview(c){
    const r=effective(c),b=data.notebook[c.ticker],n=r.named,m=b.model||n||factsFor(c)?.model;
    const box=make('span','valuation-preview'),stats=make('span','main-metrics');
    const metric=b.metric||m?.metric,base=n?.base||b.base,net=n?.claims??b.claims??0;
    const initial=base&&r.price>0?(r.price+net)/base:null;
    const quoted=r.price>0;
    const mark=r.entryClose?(r.personal?'Alpaca SIP':'Close'):'Historical';
    stats.append(cell(mark,quoted?money(r.price,r.currency):'—',quoted?stamp(r.priceDate):'No verified price'),
      cell('12-month range',r.band?rangeText(r):'Withheld',r.band&&quoted?(r.entryClose?r.band.map(x=>pct(x/r.price-1)).join(' to '):'Verify close'):'See the case','card-range'));
    if(r.band){
      stats.append(cell(r.decision==='Buy'?'Review above':'Reconsider at',money(r.alert,r.currency),
        alertReached(c,factsFor(c))?'Review now':'Review only'));
      if(metric && initial){
        stats.append(cell('Starting '+metric,mul(initial),b.shared?'Forecast basis':'Model basis'),
          cell('Exit '+metric,mul(m.exit),'Named model'));
      }
    }else stats.append(make('span','range-gap',b.hold));
    box.append(stats);
    return box;
  }
  function newCase(c){
    const t=c.ticker,b=data.notebook[t],single=data.outlooks.names[t],r=effective(c);
    const box=make('details','review'+(c.leadOnly?' lead-case':' index-case'));
    box.id='review-'+t;
    const summary=make('summary','card-top'),names=make('span','names'),view=make('span','forecast'),meta=make('span','forecast-meta');
    names.append(make('strong','symbol',t),make('span','company',c.company));
    if(r){
      const state=badge(r.decision);
      if(r.wait)state.textContent='Watch · '+watchLabel(r);
      names.append(state);
    }
    const group=c.leadOnly?c.theme:b.group;
    names.append(make('span','case-sector',group));
    view.append(make('strong','prediction',c.leadOnly?(c.tw?.view||c.discovery?.view||single.angle):b.case));
    if(!c.leadOnly)view.append(make('span','reasoning',entryFor(t)?.view||data.outlooks.focus[t]?.view||b.view));
    meta.append(make('span','open-label',c.leadOnly?'Read the evidence':'Read the case'),make('span','shut-label','Close'),
      make('span','',c.tw?'12–24 months · '+c.tw.confidence.toLowerCase()+' confidence':c.discovery?c.discovery.months+' months · '+c.discovery.confidence.toLowerCase()+' confidence':c.leadOnly?'Industry research':'12–24 months · '+b.confidence.toLowerCase()+' confidence'),
      make('span','review-day','Reviewed '+stamp(r?.asOf||c.reviewDate||data.outlooks.date)));
    summary.append(names,view,meta);box.append(summary);
    box.addEventListener('toggle',()=>{
      if(!box.open){
        if(box.isConnected && location.hash==='#review-'+t)window.history.replaceState(null,'',themeHash(active?.id));
        return;
      }
      if(box.children.length>1)return;
      const body=make('div','dossier');
      if(c.leadOnly){
        body.append(evidenceFor(c));
        if(c.discovery||c.tw){
          const w=data.outlooks.closing?.withheld?.[t],q=data.outlooks.closing?.quotes?.[t];
          if(w)body.append(panel('Why there is no rating · '+money(q.price,'USD')+' on '+stamp(q.date),note('Current business',w.evidence),
            note('What the customer funds',w.calc),note('Claims against equity',w.bridge),note('Next check',w.timing+' '+w.exit),
            listLinks(w.sources.map(s=>({label:s.title+' · '+s.date,url:s.url}))),closingSources(q)));
          const items=recent(c);
          if(items.length)body.append(panel('Assessed reports',...items.map(e=>signalLine(e,false))));
        }
      }
      else body.append(notebook(c,true),filingView(c.indexRow));
      const links=make('div','links'), close=make('button','text-button','Close case ↑');
      close.type='button';
      close.addEventListener('click',()=>{box.open=false;summary.focus({preventScroll:true});box.scrollIntoView({block:'start'});});
      links.append(anchor('Link to '+t+' case','#review-'+encodeURIComponent(t)),close);
      body.append(links);box.append(body);
    });
    return box;
  }
  function closingSources(q){
    return panel('Closing price · '+stamp(q.date),make('p','meta',q.note||'The daily trading record matched a dated fund holding. This is a screen price. Holdings links roll forward. Select December 22, 2026 where available.'),listLinks(q.sources));
  }
  function freshCase(c){
    const t=c.ticker,r=record(t),old=r.previous,book=data.outlooks.closing,q=book.quotes[t];
    const p=book.reviews[t],{named:n,blind:b,review:v,base}=p;
    const area=make('section','entry-case'),cash=x=>money(x,'USD'),px=q.price,lo=r.band[0],start=px/base;
    const label=n.metric==='P/E'?'earnings':n.metric==='P/FCF'?'free cash flow':'net assets';
    const fixed=n.metricValue*start;
    const direction=Math.abs(n.multiple/start-1)<.02?'roughly stable':n.multiple>start?'higher':'lower';
    const summary=(old?old.decision+' → '+r.decision:'First rating · '+r.decision)+(r.wait?' · '+watchLabel(r):'');
    area.append(make('div','eyebrow',summary+' · '+stamp(r.asOf)),make('h3','',v.call),
      make('p','entry-read',v.why),make('p','meta','Through '+stamp(n.horizon)+' · Confidence · '+n.confidence));
    const cols=make('div','entry-signals');
    cols.append(note('How the customer decides',n.behavior),note('Who keeps the value',n.edge));
    area.append(cols,note('What is already known',n.evidence),note('What changed since the last test',v.originalTest),
      note('Where the independent estimates disagree',v.counter));
    const risk=make('div','entry-risk'),rows=make('div','entry-values');
    risk.append(make('h4','','12-month range · '+rangeText(r)+' from '+cash(px)+' on '+stamp(q.date)));
    rows.append(cell('At the close',pct(lo/px-1),'To the lower estimate'),
      cell('If the price rises 10% first',pct(lo/(px*1.1)-1),'To the same estimate'),
      cell('Downside case',pct(n.bearValue/px-1),cash(n.bearValue)+' per share'));
    risk.append(rows,make('p','meta','Price change only. The 10% move is illustrative. The two estimates are separate judgments, not a probability interval. USD cash at 3.75% is a comparison over the same year. Losses can exceed the downside case.'));
    area.append(risk,note('Business performance and valuation', 'At the closing '+n.metric+' of '+mul(start)+', the change in '+label+' per share from '+cash(base)+' to '+cash(n.metricValue)+' implies '+cash(fixed)+' ('+pct(fixed/px-1)+'). The named case uses a '+direction+' multiple of '+mul(n.multiple)+' for '+cash(n.target)+' ('+pct(n.target/px-1)+').'),
      note('When to reconsider · '+cash(r.alert),v.condition+' A price alert starts a review only.'),note('What could go wrong',n.bear),
      note('Next check',n.timing),note('What would change my mind',n.exit));
    const formula=(m,x,y)=>m.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:6})+' × '+mul(x)+' = '+cash(y);
    area.append(panel('How both valuations work · '+n.metric,
      make('p','meta',n.metricPeriod+' · USD per share · '+label+'. Calculations use unrounded inputs where available.'),
      note('Named estimate · '+formula(n.metricValue,n.multiple,n.target),n.calc),
      note('From the accounts to each share',n.bridge),note('Why this multiple',n.multipleWhy),
      note('Anonymous estimate · '+formula(b.forecast,b.exit,b.estimate),b.method),
      note('Blind analyst’s objection',b.risk+' The analyst reported no recognition and did not receive the company name, quote or prior rating.'),
      note('Downside · '+formula(n.bearMetric,n.bearMultiple,n.bearValue),n.bearCalc||n.bear),
      note('Listing and corporate actions',n.corporate)));
    const sample=(s,arr)=>s.n?'Median '+mul(s.median)+' · sample SD '+(s.n>1?mul(s.sd):'unavailable')+' · n = '+s.n+'. '+arr.filter(([,x])=>x>0).map(([k,x])=>k+' '+mul(x)).join(' · '):'No comparable observations. ';
    area.append(panel('Peers and five-year history · '+n.metric,
      note('Peers at the December 22 close',sample(p.peer,p.comparables)),make('p','',v.comparison),
      note('Own fiscal year ends',sample(p.own,p.history)),make('p','',n.history),
      make('p','meta','Positive observations only. The samples use available financial periods. Different fiscal dates, growth, leverage and accounting limit comparisons. A small sample cannot establish fair value.')));
    if(old)area.append(panel('Previous decision · '+stamp(old.asOf),
      note(old.decision+' at '+money(old.price,old.currency)+' on '+stamp(old.priceDate),'Previous range '+rangeText(old)+'. Review level '+money(old.alert,old.currency)+'. '+old.next),
      make('p','meta','The latest review uses December 22 market data and was recorded December 23 Toronto time. Earlier releases and same-day checks without a verified sequence are context. A changed estimate is an assumption, not a reported result.')));
    const src=new Map([...n.sources,...v.sources].map(s=>[s.url,{label:s.title+' · '+s.date,url:s.url}]));
    if(p.historySource)src.set(p.historySource.url,p.historySource);
    area.append(panel('Financial evidence and filings',make('p','meta','Period through '+stamp(n.latestPeriod)+' · Filed '+stamp(n.filed)),listLinks([...src.values()])),closingSources(q));
    return area;
  }
  function freshCard(c){
    const t=c.ticker,r=effective(c),p=data.outlooks.closing.reviews[t],n=p.named;
    const box=make('details','review index-case renewed'),summary=make('summary','card-top');
    box.id='review-'+t;
    const names=make('span','names'),view=make('span','forecast'),meta=make('span','forecast-meta'),tag=badge(r.decision);
    if(r.wait)tag.textContent='Watch · '+watchLabel(r);
    names.append(make('strong','symbol',t),make('span','company',c.company),tag,make('span','case-sector',data.notebook[t]?.group||c.theme));
    view.append(make('strong','prediction',p.review.call),make('span','reasoning',p.review.why));
    if(topicFilter()==='crosscheck')view.append(make('span','call-short timing-preview','Archived model at its original multiple · '+pct(constantMultiple(t))));
    const quote=make('span','case-quote');
    quote.append(make('span','',displayedPrice(r)),make('span','','12m range '+rangeText(r)));
    meta.append(make('span','open-label','Read the case'),make('span','shut-label','Close'),make('span','',r.previous?'Previously '+r.previous.decision:'First rating'),
      make('span','review-day','Rating · '+stamp(r.asOf)),quote);
    const preview=make('span','valuation-preview'),stats=make('span','main-metrics');
    stats.append(cell(r.entryClose?'Close':'Historical',money(r.price,'USD'),stamp(r.priceDate)),cell('12-month range',rangeText(r),r.entryClose?r.band.map(y=>pct(y/r.price-1)).join(' to '):'Verify close','card-range'),
      cell(r.decision==='Buy'?'Review above':'Reconsider at',money(r.alert,'USD'),alertReached(c)?'Review now':'Review only'),
      cell('Starting '+n.metric,mul(r.price/p.base),'Model basis'),cell('Exit '+n.metric,mul(n.multiple),'Named estimate'));
    preview.append(stats);summary.append(names,view,meta,preview);box.append(summary);
    box.addEventListener('toggle',()=>{
      if(!box.open){
        if(box.isConnected&&location.hash==='#review-'+t)window.history.replaceState(null,'',themeHash(active?.id));
        return;
      }
      if(box.children.length>1)return;
      const body=make('div','dossier'),links=make('div','links'),close=make('button','text-button','Close case ↑');
      body.append(freshCase(c));
      if(c.indexRow)body.append(filingView(c.indexRow));
      if(recent(c).length)body.append(panel('Assessed reports',...recent(c).map(e=>signalLine(e,false))));
      close.type='button';
      close.addEventListener('click',()=>{box.open=false;summary.focus({preventScroll:true});box.scrollIntoView({block:'start'});});
      links.append(anchor('Link to '+t+' case','#review-'+t),close);body.append(links);box.append(body);
    });
    return box;
  }
  function companyCard(c){
    if(recommendations()[c.ticker]){
      const card=coverageCard(coverageCase(c.ticker));
      card.id='review-'+c.ticker;
      return card;
    }
    return companyReviews(c,baseCompanyCard(c));
  }
  function baseCompanyCard(c){
    const card=caseWithPrice(c);
    card.addEventListener('toggle',()=>{
      const body=card.querySelector(':scope > .dossier');
      if(!card.open||!body||body.querySelector(':scope > .close-evidence'))return;
      const source=closeEvidence(c);
      if(source)body.prepend(source);
      if(!body.querySelector(':scope > .f-quote')){
        const quote=quotePanel(useLocal(c)?c.tw.code+'.TW':c.ticker);
        if(quote)body.prepend(quote);
      }
    });
    return card;
  }
  function caseWithPrice(c){
    if(useLocal(c))return localCard(c);
    if(record(c.ticker)?.sessionReview&&!c.tw)return freshCard(c);
    const t=c.ticker;
    const prior=!c.indexOnly&&!c.leadOnly;
    if(record(t)?.sessionReview){
      const adr=freshCard(c);
      adr.firstElementChild.querySelector('.badge').textContent=record(t).decision+' · US ADR';
      adr.addEventListener('toggle',()=>{
        const body=adr.querySelector('.dossier');
        if(adr.open&&body&&!body.querySelector('.taiwan-case'))body.append(taiwanEvidence(c));
      });
      return adr;
    }
    const box=prior?(data.research[t]?trackedCard(c):record(t).named?reassessment(c):card(c)):newCase(c);
    const summary=box.firstElementChild;
    if(c.tw){
      const r=c.tw,meta=summary.querySelector('.forecast-meta');
      const tag=make('span','tw-weight','0050 · '+r.weight.toFixed(2)+'%');
      summary.querySelector('.names').append(tag);
      const label=r.code+'.TW · '+r.short;
      if(c.ticker==='TSM'){
        const state=summary.querySelector('.badge');
        if(state)state.textContent=record('TSM').decision+' · US ADR';
        meta.append(make('span','tw-local',label+' · '+displayedPrice(localCall(c))+' · '+(localCall(c)?.decision||'Discovery')));
      }else{
        if(c.ticker==='ASX')summary.querySelector('.symbol').textContent='3711.TW';
        const local=make('span','tw-local',r.short+' · '+money(r.close22,'TWD')+' on Dec 22 · '+mul(r.metric==='P/B'?r.pb:r.pe)+' '+r.metric+' · Discovery');
        meta.append(local);
        const figures=make('span','tw-screen');
        figures.append(cell('Dec 22 · TWD',money(r.close22,'TWD')),cell('P/E',mul(r.pe)),cell('P/B',mul(r.pb)),cell('Nov revenue YoY',pct(r.nov/r.novPrior-1)));
        summary.append(figures);
      }
    }
    if(prior){
      box.addEventListener('toggle',()=>{
        const body=box.querySelector(':scope > .dossier');
        if(!body||!box.open||body.dataset.updated)return;
        body.dataset.updated='true';
        const more=notebook(c,true),evidence=more.querySelector('.company-evidence');
        if(evidence)body.prepend(evidence);
        const first=more.querySelector('.study-lead');
        if(first && data.notebook[t].test){
          first.prepend(make('h3','',data.notebook[t].case),make('p','',data.notebook[t].view));
          const rival=panel('Rival test · '+stamp(data.outlooks.date),first);
          more.prepend(rival);
        }else if(first)first.remove();
        const flow=body.querySelector('.reading-path');
        if(more.children.length){
          if(c.indexRow)more.append(filingView(c.indexRow));
          if(flow)flow.after(more);else body.append(more);
        }
      });
    }
    if(!c.leadOnly){
      const info=entryFor(t);
      if(info){
        const forecast=summary.querySelector('.forecast');
        if(topicFilter()==='crosscheck'){
          const change=constantMultiple(t);
          const text='Same starting multiple · '+pct(change)+' modeled price return. '+(change>0?'Growth per share supports some upside.':'A gain requires a higher multiple or a better operating result.');
          forecast.querySelector('.call-short')?.remove();
          forecast.append(make('span','call-short timing-preview',text));
        }else if(priorities().includes(t)){
          const take=make('span','call-short timing-preview',info.whyNow);
          forecast.querySelector('.call-short')?.remove();
          forecast.append(take);
        }
        box.addEventListener('toggle',()=>{
          const body=box.querySelector(':scope > .dossier');
          if(body&&box.open&&!body.querySelector(':scope > .entry-case'))body.prepend(entryCase(c));
        });
      }
      const r=effective(c),line=make('span','case-quote');
      const reviewed=summary.querySelector('.review-day');
      if(reviewed)reviewed.textContent='Rating · '+stamp(r.asOf);
      line.append(make('span','',displayedPrice(r)),
        make('span','',r.band?'12m range '+rangeText(r):'Range withheld'));
      summary.querySelector('.forecast-meta').append(line);
      const old=summary.querySelector('.valuation-preview');
      const preview=pricePreview(c), other=old?.querySelector('.quick');
      if(other&&r.band&&!r.entryClose)preview.append(other);
      if(old)old.remove();
      summary.append(preview);
    }
    return box;
  }
  let showDirectory=false;
  function drawCards(shown){
    const root=el('cards');
    const existing=new Map([...root.children].map(node=>[node.id,node]));
    const nodes=shown.map(c=>{
      const old=existing.get('review-'+c.ticker);
      if(old && old._snapshot===data && old._topic===topicFilter()&&!!old._local===useLocal(c))return old;
      const node=companyCard(c);node._snapshot=data;node._topic=topicFilter();node._local=useLocal(c);node.open=!!old?.open;
      return node;
    });
    const browse=el('case-selection');
    const basic=!active&&!topicFilter()&&!etfOnly&&!focusFilter&&!updatesOnly&&!query()&&
      selected==='All'&&!el('business-type').value&&el('sort').value==='priority'&&shown.length===companies.length;
    const examined=nodes.filter(n=>n.dataset.featured);
    const useSelection=basic&&examined.length>0&&examined.length<nodes.length;
    browse.hidden=!useSelection;
    browse.replaceChildren();
    if(useSelection){
      const toggle=make('button','',showDirectory?'Show selected cases':'Browse all '+nodes.length+' companies');
      toggle.type='button';
      toggle.setAttribute('aria-controls','cards');
      toggle.addEventListener('click',()=>{showDirectory=!showDirectory;renderMatches();});
      browse.append(make('h2','',showDirectory?'All companies':'Selected cases'),
        make('span','meta',showDirectory?'Showing the full research history':examined.length+' cases with a specific assumption to test'),toggle);
    }
    for(const node of nodes)node.hidden=!!(useSelection&&!showDirectory&&!node.dataset.featured&&location.hash!=='#'+node.id);
    root.replaceChildren(...(nodes.length?nodes:[empty('No companies match these filters.',true)]));
  }
  const figure=x=>Number.isFinite(x)?x.toLocaleString('en-US',{maximumFractionDigits:2}):'—';
  function ledger(headers,rows){
    const wrap=make('div','ledger'),table=make('table');
    const tr=table.createTHead().insertRow();
    for(const h of headers){const th=make('th','',h);th.scope='col';tr.append(th);}
    const body=table.createTBody();
    for(const values of rows){
      const line=body.insertRow();
      for(const a of values){
        const td=line.insertCell();
        td.append(a instanceof Node?a:String(a??'—'));
      }
    }
    wrap.append(table);return wrap;
  }
  function track(t,rows){
    const above=rows.filter(([,a,b,c])=>c>b).length,below=rows.filter(([,a,b,c])=>c<a).length;
    const table=ledger(['Q3 fiscal year','Original guidance','Revenue','Vs midpoint','Outcome'],rows.map(([y,a,b,c,u,v])=>[
      y,external(a+'–'+b,u),external(String(c),v),pct(2*c/(a+b)-1),c>b?'Above':c<a?'Below':'Inside'
    ]));
    return panel('Management record · '+above+' above, '+(rows.length-above-below)+' inside, '+below+' below',
      make('p','','Five annual observations, Q3 revenue in USD billions. Open the range for the Q2 forecast and the result for the Q3 release. '+(t==='NVDA'?'Nvidia’s fiscal year ends the following January. ':'')+'These comparisons cover revenue alone. Consistently clearing a range could reflect cautious guidance. It says little about cash returns.'),
      table);
  }
  function records(t,b){
    const link=(d,acc)=>acc?external(d,'https://www.sec.gov/Archives/edgar/data/'+b.cik+'/'+acc.replaceAll('-','')+'/'+acc+'-index.htm'):d;
    const rows=b.annual.filter(a=>a[0]!==b.latest[0]).map(a=>['FY',a]);
    rows.push([b.annual.at(-1)?.[0]===b.latest[0]?'FY':b.period,b.latest]);
    const parts=rows.map(([kind,a])=>{
      const [d,acc,s,o,earn,op,cap,stock,div,book,debt,cash,roic]=a;
      return [link(kind+' '+d,acc),figure(s),figure(o),s&&o!=null?(100*o/s).toFixed(1)+'%':'—',figure(earn),figure(op),figure(cap),op!=null&&cap!=null?figure(op-cap):'—',figure(stock),figure(div),figure(book),figure(debt),figure(cash),roic!=null?roic+'%':'—'];
    });
    const file=panel('Financial history · '+b.annual.length+' fiscal years · latest filing '+b.filed,
      make('p','meta','USD millions · Year and period links open the relevant SEC filing index. Income statement, cash flow statement and balance sheet. A dash means no matched tag. Scroll across for reinvestment, funding and capital returns.'),
      ledger(['Period end','Sales','Op. profit','Op. margin','Income','Operating cash','Capex','Free cash','Stock pay','Dividends','Book','Debt¹','Cash','ROIC¹'],parts));
    const z=b.matched;
    if(z.start){
      const matched=[];
      for(const [k,label] of [['revenue','Sales'],['op','Operating profit'],['earnings','Income'],['cashflow','Operating cash'],['capex','Capital spending']]){
        if(z[k])matched.push([label,figure(z[k][0]),figure(z[k][1]),z[k][1]>0?pct(z[k][0]/z[k][1]-1):'—']);
      }
      if(z.cashflow&&z.capex){
        const [x,y]=z.cashflow.map((v,i)=>v-z.capex[i]);
        matched.push(['Cash after capex',figure(x),figure(y),y>0?pct(x/y-1):'—']);
      }
      file.append(make('p','meta','Matched fiscal periods · '+z.start+' to '+b.latest[0]+' and '+z.priorStart+' to '+z.priorEnd),
        ledger(['Reported line','Current','Prior','Change'],matched));
    }
    file.append(make('p','meta','TTM means last full fiscal year plus the latest interim period less the same period a year earlier, using comparable tags. Comparative restatements may differ from the original filing. Free cash deducts fixed investment only. Separate leases, acquisitions, dilution and customer funding before relying on it. Bank lending and insurer float need a different cash test.'),
      make('p','meta','¹ Debt uses available borrowing tags and can omit obligations. Screening ROIC applies a 21% tax assumption to operating profit and divides by average book equity plus debt less cash. Suppressed for finance, property, nonpositive capital and unsupported observations.'),
      external('Machine-readable filing history','https://data.sec.gov/api/xbrl/companyfacts/CIK'+String(b.cik).padStart(10,'0')+'.json'));
    return file;
  }
  function comparisons(t,b,q){
    const fmt=s=>s.n?mul(s.mid)+' median · '+s.n+' observations · sample SD '+mul(s.sd):'No comparable sample';
    const peerLinks=make('div','links');
    for(const [id,x] of b.peers)peerLinks.append(anchor(id+' '+mul(x),'#review-'+id));
    const frame=panel('Compare '+b.metric+' · peers '+mul(b.peer.mid)+' · own history '+mul(b.own.mid),
      note('Other operators',fmt(b.peer)),peerLinks,note('Previous fiscal year ends',fmt(b.own)),
      make('p','',b.history.map(([d,x])=>d+' · '+mul(x)).join('  /  ')||'No comparable positive observations.'),
      make('p','meta','Secondary ratios from December 16–22, 2026 and up to five fiscal year ends. Peers are other index members with usable observations, excluding open accounting exceptions. Pending acquirers retain the pre-combination ratios observed at review. Fiscal calendars, share classes and reported profit definitions can differ. Small samples and omission of losses can distort both comparisons.'));
    if(b.spot)frame.append(make('p','meta','Provider '+mul(b.spot[1])+' on '+b.spot[0]+' · Scout computes '+mul(q)+' from its separate price and financial basis.'));
    const urls=listLinks([t,...b.peers.map(x=>x[0])].map(id=>({label:id+' ratios',url:'https://stockanalysis.com/stocks/'+id.toLowerCase().replace('.','-')+'/financials/ratios/'})));
    frame.append(urls);return frame;
  }
  function valuationPage(t,r,b){
    const box=make('div','paper-model'),old=data.valuations[t]?.model;
    const m=b.model,n=r.named,second=b.second||r.blind,cash=x=>money(x,r.currency);
    const method=m?b.metric:n?.metric||old?.metric,forecast=m?.forecast??n?.basis??old?.basis;
    const exit=m?.exit??n?.exit??old?.exit,claims=n?.claims??b.claims??0,base=n?.base??b.base;
    if(!r.band){
      box.append(note('Why the range is withheld',b.hold));
      if(b.model)box.append(make('p','meta','Both calculations use an uncertain starting point. Neither sets a target or price alert. Check the latest filing and the accounting basis below.'));
      if(r.target)box.append(make('p','meta','Original named estimate '+cash(r.target)+' · '+stamp(r.asOf)+'. Historical comparison only. Any earlier alert still requires a fresh review.'));
      return box;
    }
    const ratio=(r.price+claims)/base,above=exit>ratio*1.02,under=exit<ratio*.98;
    const fold=(x,y)=>cash(x)+' × '+mul(y)+(claims?' less '+cash(claims)+' net claims':'');
    const middle=cash(r.target),other=cash(second.estimate);
    const why=m?data.outlooks.groups[b.group][2]:n?.multiple||old?.reason;
    box.append(make('p','eyebrow','12-month method range · '+stamp(data.outlooks.date)),make('h3','',rangeText(r)),
      make('p','','Named '+middle+' · Anonymous '+other+' · '+pct(r.band[0]/r.price-1)+' to '+pct(r.band[1]/r.price-1)+' from '+cash(r.price)+' on '+stamp(r.priceDate)+'.'+(r.currency==='USD'?' At 3.75% the same cash becomes '+cash(r.price*1.0375)+' in one year. This comparison excludes dividends and taxes.':'')),
      make('p','meta','The two models can disagree. This span shows their estimates, with no probabilities attached. A review price alone cannot trigger a Buy.'));
    if(r.band[1]>r.band[0]*2)box.append(make('p','quote-caution','The higher estimate exceeds twice the lower one. Reconcile the sustainable margin and cash available after reinvestment before relying on either.'));
    const result=panel('How the two methods differ · '+method,
      note('Named forecast',fold(forecast,exit)+' = '+middle+' using unrounded inputs. '+why),
      note('Anonymous check',fold(base*(1+second.growth/100),second.exit)+' = '+other+'. '+second.reason),
      make('p','meta','The anonymous reviewer reported no recognition on the retained pass. '+(b.second?'The reviewer saw rounded operating ratios and the valuation unit, without a ticker, price or rating. '+(b.shared?'Both models start from the same forecast. ':'')+b.second.inputs+' numeric inputs. '+(b.second.inputs<5?'Sparse evidence increases reliance on assumptions. ':''):'')+(second.method||'')));
    if(b.second)result.append(make('p','meta',data.outlooks.approach.all+' '+data.outlooks.approach[method]));
    if(m){
      const f=b.facts,prior=data.outlooks.groups[b.group];
      result.append(note('Reported starting point',cash(base)+' per share on '+figure(b.shares)+' million shares ('+b.shareType+'). '+({ 'P/E':'Reported income divided by the latest share basis. Option dilution and one-time gains can change it.', 'P/B':'Book equity less identified preferred claims. Returns on that equity determine how much of a premium it merits.', 'P/OCF':'Operating cash before property reinvestment. Deduct upkeep and reconcile partner units before treating this as distributable.', 'P/FCF':'Operating cash less capital spending. Temporary changes in customer or supplier payments can distort one year.'})[method]),
        note('How I set the assumptions',m.direct?'The issuer-specific adjustments above replace the industry formula.':
          (method==='P/B'?'Return on equity of '+figure(f.roe)+'% informs book growth. Retain 40% of positive income and charge losses in full. The normalized return is compared with a 10% hurdle and 3% growth.':
          'I start with '+prior[1]+'% for '+b.group.toLowerCase()+', then give a quarter each to the recent growth rate ('+figure(f.recent)+'%) and multi-year trend ('+figure(f.trend)+'%). Missing trends use the group rate. I cap extreme growth and adjust for unusual margins or cash conversion.')+
          ' The resulting per-share change is '+pct(m.growth/100)+'. I weight the '+mul(m.anchor)+' industry assumption by half and give peers and history a quarter each. Each observed multiple is bounded at 50% to 160% of the assumption. Fewer than three observations revert to the assumption.'));
    }
    const keep=forecast*ratio-claims,threshold=(r.price+claims)/exit;
    const stress=n?r.stress:(forecast*.85)*(exit*.8)-claims;
    result.append(note('What the price requires',cash(threshold)+' per share at the named exit multiple covers the '+stamp(r.priceDate)+' price. That requires '+pct(threshold/base-1)+' versus the model base. Holding the starting multiple of '+mul(ratio)+' gives '+cash(keep)+'. '+(above?'Expansion':under?'Contraction':'A broadly stable multiple')+' to '+mul(exit)+' then changes the value by '+cash(r.target-keep)+'. These are conditional calculations, not a measured consensus.'),
      ledger(['Sensitivity','Per share','Exit','Equity value'],[
        ['Downside',cash(n?.bearBasis??forecast*.85),mul(n?.bearExit??exit*.8),cash(stress)],
        ['Named',cash(forecast),mul(exit),middle],
        ['Upside',cash(forecast*1.10),mul(exit*1.10),cash(forecast*exit*1.21-claims)]
      ]),make('p','meta',(n?n.risk:'Stress reduces the forecast 15% and the multiple 20%.')+' Upside lifts both 10%. Claims are unchanged. These shocks sit outside the target calculation.'));
    box.append(result);
    if(m)box.append(comparisons(t,b,ratio));
    return box;
  }
  function notebook(c,inCard=false){
    const t=c.ticker,r=effective(c),b=data.notebook[t],src=data.outlooks,focus=src.focus[t],f=data.forecasts[t];
    const box=make('div','issuer-study');
    const old=data.research[t];
    const frame=b.group?'12–24 months':(old?.months||f?.months||12)+' months';
    const open=make('div','study-lead');
    if(b.group){
      if(!inCard)open.append(make('p','eyebrow',b.group+' · '+frame+' · '+b.confidence+' confidence in the business view'),make('h3','',b.case),make('p','',focus?.view||b.view));
    }else if(old||f){
      open.append(make('p','eyebrow',c.theme+' · '+frame+' · Original operating view'),
        make('h3','',old?.view||f.prediction),make('p','',old?.need||f.why));
    }
    const opposing=b.challenge||f?.challenge;
    const proof=focus?.trigger||b.test||r.next;
    if(opposing&&opposing!==entryFor(t)?.breaks)open.append(note('How a rival could win',opposing));
    open.append(note(b.test&&!focus?'What would weaken that objection':'The next decision',proof));
    if(b.test&&!focus)open.append(make('p','meta','Check the next two results against the same periods one year earlier. First checkpoint by March 31, 2027. Reopen the thesis if this test fails. Missing disclosure leaves it open.'));
    if(focus)open.append(note('What the headline hides',focus.math),note('What could go wrong',focus.risk),listLinks(focus.sources));
    if(b.model&&!focus&&!b.hold){
      const [d,,sales,,income,operating,investment]=b.latest,amount=x=>money(x,r.currency);
      const support=b.metric==='P/B'?'Book earns '+figure(b.facts.roe)+'% on the reported equity base. One point of extra return would generate '+amount(b.base*.01)+' a share before payouts.':
        sales>0&&b.metric!=='P/OCF'?'One percentage point of '+(b.metric==='P/E'?'net':'free cash')+' margin on '+figure(sales)+' million dollars of sales is '+amount(sales*.01/b.shares)+' a share, or '+amount(sales*.01*b.model.exit/b.shares)+' of value at '+mul(b.model.exit)+'.':
        'A 10% change in '+b.metric.slice(2)+' per share would move the named value by '+amount(b.model.value*.10)+' at a constant multiple.';
      const context=operating!=null&&investment!=null&&income>0&&b.metric!=='P/B'?' Cash after fixed investment was '+figure(operating-investment)+' million dollars against '+figure(income)+' million in profit.':'';
      open.append(note('How much this can matter',support+context+' Based on the period ended '+d+'. This isolates one change with a fixed share count.'));
    }
    if(b.why&&(!entryFor(t)||r.decision==='Skip'))open.append(note('Why '+r.decision,b.why));
    if(!b.model&&b.test)open.append(note('Original decision condition · '+stamp(r.asOf),r.next+' This is separate from the new rival test.'));
    box.append(open);
    const evidence=evidenceFor(c);
    if(evidence)box.append(evidence);
    if(src.events?.[t]){
      const [d,impact,url]=src.events[t];
      const event=note('Corporate filing · '+stamp(d),impact);
      event.append(external('Read the original filing',url));box.append(event);
    }
    const notices=make('div','links');
    if(src.evidence[t])notices.append(external('Accounting or transaction evidence',src.evidence[t]));
    for(const [date,items,acc] of b.notices||[])notices.append(external('8-K · '+date+' · '+items,'https://www.sec.gov/Archives/edgar/data/'+b.cik+'/'+acc.replaceAll('-','')+'/'+acc+'-index.htm'));
    if(notices.children.length)box.append(notices);
    if(src.guides[t])box.append(track(t,src.guides[t]));
    box.append(valuationPage(t,r,b));
    if(b.latest){
      const other=Object.keys(data.notebook).filter(s=>s!==t&&data.notebook[s].group===b.group);
      const basket=make('div','links');
      for(const id of other)basket.append(anchor(id,'#review-'+id));
      box.append(records(t,b));
      const checks=panel('Five questions before committing · '+other.length+' related companies',
        note('Will the buyer stay?',b.challenge),note('What would count as proof?',b.test),
        note('Can management deliver?',src.guides[t]?'Check the same-period guidance record above, then compare investment with subsequent cash.':'No five-year series of original guidance and matched results here. Find the original commitment and review the use of retained cash.'),
        note('Could the gain disappear?',src.groups[b.group][2]+' Check whether dilution and new obligations consume the incremental profit.'),
        note('Would the same shock hit another name?',b.group+' includes these other index members. This count measures common industry exposure only. It cannot establish customer overlap, holdings or market correlation.'),basket);
      if(b.model)checks.append(make('p','meta','Screen dated '+src.date+' · Public mark from the December 21 IVV holdings file. Verify the latest completed session, listing and corporate actions before using a price alert. The alert divides the named estimate by 1.20. It prompts a review and sets no minimum return.'),
        listLinks([{label:'iShares · IVV holdings',url:'https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf'},{label:'Nasdaq listings',url:'https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt'},{label:'Other listed securities',url:'https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt'}]));
      box.append(checks);
    }
    return box;
  }

  const rangeText=r=>r.band?r.band.map(n=>money(n,r.currency)).join(' – '):'Range withheld';
  function renderMatches() {
    const filter=query();
    el('origins').setAttribute('aria-pressed',String(etfOnly));
    themeView();
    const local=topicFilter()==='0050'&&el('signals').hidden;
    if(el('signals').hidden){
      el('brief-title').textContent=local?'0050 · Taiwan 50':'Investment cases';
      el('overview').textContent=local?'50 local ratings · December 23, 2026 · Targets in NT$ based on the December 22 close.':el('overview').dataset.general;
    }
    const listing=(el('signals').hidden?companies:newsCases()).filter(c=>!data.fund||inBook(c.ticker));
    const scope=listing.filter(c=>topicMatch(c)&&categoryMatch(c) && (!active||active.tickers.includes(c.ticker)) && matches(c,filter));
    const eligible=scope.filter(inScope);
    el('discount-filter').textContent='Below peers & history · '+scope.filter(isDiscount).length;
    const affected = eligible.filter(c => recent(c).length);
    const toggle = el('changes');
    if (!affected.length) updatesOnly = false;
    toggle.hidden = !affected.length;
    toggle.setAttribute('aria-pressed', String(updatesOnly));
    toggle.textContent = 'Assessed reports since review · '+affected.length;
    el('discount-filter').setAttribute('aria-pressed',String(focusFilter==='discount'));
    const found=updatesOnly?affected:eligible;
    el('watch-filter').hidden=selected!=='Watch';
    el('tw-intro').hidden=!local;
    if(topicFilter()==='0050'){
      el('tw-industry').hidden=!el('signals').hidden;
      el('tw-caption').textContent=el('sort').value==='priority'?'By fund weight · 12-month targets':'Custom order · 12-month targets';
    }
    el('roster-intro').hidden=topicFilter()!=='nasdaq100'||!el('signals').hidden;
    el('check-intro').hidden=topicFilter()!=='crosscheck'||!el('signals').hidden;
    el('entry-intro').hidden=topicFilter()!=='early'||!el('signals').hidden;
    const displayed=found.filter(c=>watchMatches(c)&&(selected==='All'||decisionFor(c)===selected));
    function rank(c){
      if(topicFilter()==='0050'&&el('sort').value==='priority')return -c.twRank;
      if(useLocal(c)){
        const d=localCall(c);
        if(el('sort').value==='upside')return d.entryClose?d.band[0]/d.price-1:-Infinity;
        if(el('sort').value==='news')return reportsFor(c.ticker).length;
        return (d.decision==='Buy'?2000:d.decision==='Watch'?550:0)-c.twRank/100;
      }
      if(c.leadOnly){
        if(el('sort').value==='upside')return -Infinity;
        if(el('sort').value==='news')return reportsFor(c.ticker).length;
        return topicFilter()?700:395;
      }
      const v=factsFor(c),r=effective(c),u=(r?.named?tradeoff(r):v?.screen.upside)??-200;
      if(el('sort').value==='upside')return r.band&&r.entryClose?r.band[0]/r.price-1:-Infinity;
      if(el('sort').value==='news')return reportsFor(c.ticker).length;
      if(topicFilter()==='crosscheck')return constantMultiple(c.ticker);
      if(topicFilter()==='early')return -priorities().indexOf(c.ticker);
      if(c.decision==='Buy')return c.ticker==='INTU'?2200:c.ticker==='EXPE'?2100:2000;
      if(r?.sessionReview)return r.decision==='Watch'?950:-10;
      if(priorities().includes(c.ticker))return 920-priorities().indexOf(c.ticker);
      if(c.indexOnly)return (r.decision==='Buy'?1050:r.decision==='Watch'?410:-100)+c.indexRow.weight;
      if(r?.named)return (r.decision==='Buy'?1100:['NVDA','HAS'].includes(c.ticker)?900:r.decision==='Watch'?550:0)+(u===-200?0:Math.max(-95,Math.min(95,100*u)));
      if(data.briefs?.[c.ticker]?.recheck)return 750;
      const alert=alertReached(c,v);
      return (c.decision==='Buy'?1000:c.decision==='Watch'?500:0)+(alert?4:0)+
        (v.screen.discount.length?2:0)+Math.max(-100,Math.min(100,100*u));
    }
    displayed.sort((a,b)=>el('sort').value==='ticker'?a.ticker.localeCompare(b.ticker):rank(b)-rank(a));
    if(filter){
      const exact=c=>isExact(c.ticker,filter);
      displayed.sort((a,b)=>Number(exact(b))-Number(exact(a)));
    }
    for (const button of el('decisions').children) {
      const value = button.value;
      const count = value === 'All' ? found.length : found.filter(c => decisionFor(c) === value).length;
      button.setAttribute('aria-pressed', String(value === selected));
      button.replaceChildren(value, make('span', '', count));
    }
    el('matched').textContent = displayed.length + ' of ' + (topicFilter()?listing.filter(topicMatch).length:active?active.tickers.length:listing.length);
    const extra=[etfOnly,focusFilter,updatesOnly,el('business-type').value,el('sort').value!=='priority'].filter(Boolean).length;
    el('refine').querySelector('span').textContent=extra?'Filters ('+extra+')':'Filters';
    el('matched').parentElement.hidden=!(filter||active||extra||topicFilter()||selected!=='All');
    if(el('signals').hidden)drawCards(displayed);
    renderStream();
  }
  function isStale(when) {
    const instant = Date.parse(when);
    return !Number.isFinite(instant) || Date.now() - instant > 36 * 3600000;
  }
  // Historical receipts carry the publisher's evidence digest. For the latest
  // collection we can also compare the receipt with the actual public records.
  function intakeStatus(doc){
    const log=doc.reviewLoop||{},materials=log.materials;
    const members=log.screened||[],total=members.length,feeds=doc.sources.length;
    const good=doc.sources.filter(s=>s.status==='ok').length;
    const news=doc.sources.find(s=>s.id==='news'),searched=new Set(news?.checkedTickers);
    const counts={cited:0,missing:0,invalid:0,withheld:0,unrecorded:0,optional:0};
    const issuers=new Map();
    let ready=0,compared=0;
    for(const ticker of members){
      const roles=materials?.rows?.[ticker],review=documentReview(materials,ticker);
      const missing=new Set();
      let cited=0,withheld=0,required=0;
      if(roles?.reconcile)compared++;
      for(const [role,,slots] of documentRoles){
        if(role==='reconcile'&&!roles?.reconcile)continue;
        for(const [key,title] of Object.entries(slots)){
          const status=review[role][key].status;
          counts[status]++;
          if(status==='optional')continue;
          required++;
          if(status==='cited')cited++;
          else if(status==='withheld')withheld++;
          else missing.add(title);
        }
      }
      const checked=materials?.version===3&&materials.checks?.[ticker]==='checked'&&!missing.size;
      if(checked)ready++;
      issuers.set(ticker,{checked,missing:[...missing],cited,withheld,required});
    }
    const receipt=log.receipt;
    const active=new Set([...Object.keys(doc.fund?.cases||{}),...Object.keys(doc.fund?.coverage?.picks||{})]);
    const current=total>0&&issuers.size===total&&ready===total&&
      (!doc.fund||(active.size===total&&members.every(t=>active.has(t))))&&
      Object.keys(materials.rows).length===total&&Object.keys(materials.checks).length===total&&
      receipt?.analyst===total&&receipt.challenger===total&&receipt.reconcile===compared&&receipt.verify>=total&&
      log.gaps?.length===0&&log.pending?.length===0&&log.missing?.length===0&&
      doc.indexScan?.filingStatus==='ok'&&good===feeds&&news?.missedTickers?.length===0&&
      news.checkedTickers?.length===total&&searched.size===total&&
      members.every(t=>searched.has(t));
    const seen=new Set(),runs=[];
    for(const r of doc.runs){
      if(!r||!Number.isInteger(r.total)||r.total<=0||r.ok!==r.total||
         !Number.isInteger(r.issuers)||r.issuers<=0||r.checked!==r.issuers||
         !Number.isInteger(r.newCount)||r.newCount<0||typeof r.proof!=='string'||!/^[a-f0-9]{24}$/.test(r.proof)||
         !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(r.asOf)||!Number.isFinite(Date.parse(r.asOf))||
         new Date(r.asOf).toISOString().replace('.000Z','Z')!==r.asOf||
         r.asOf>doc.asOf||seen.has(r.asOf))continue;
      if(r.asOf===doc.asOf&&(!current||r.issuers!==total||r.total!==feeds||r.newCount!==log.new?.length))continue;
      seen.add(r.asOf);
      runs.push(r);
    }
    runs.sort((a,b)=>b.asOf.localeCompare(a.asOf));
    const complete=seen.has(doc.asOf);
    const label=complete?'Completed edition':'Incomplete intake';
    const partial=doc.sources.filter(s=>s.status==='partial').length;
    const summary=good+' of '+feeds+' feeds complete'+(good<feeds?' · '+partial+' partial · '+(feeds-good-partial)+' failed':'')+
      ' · SEC index '+(doc.indexScan?.filingStatus||'unavailable')+' · '+ready+' of '+total+' issuers with verified source sets';
    return {runs,complete,label,summary,counts,issuers};
  }
  function renderSources() {
    const checks = data.sources;
    const audit=data.indexScan;
    el('index-check').replaceChildren(anchor('Browse current cases →','#brief'),make('span','meta',
      (audit.filingDates[0]?'SEC index through '+stamp(audit.filingDates[0]):'No SEC index date verified')+' · Filing matches cover only issuers with mapped identifiers.'));
    const stale = isStale(data.asOf);
    const total = checks.length;
    const log=data.reviewLoop;
    const {complete,label,summary,counts:docs}=intake;
    el('health').textContent = label;
    el('health').classList.toggle('issue', stale || !complete);
    el('source-total').textContent = stamp(data.asOf)+' Toronto';
    const section=el('intake-summary');
    const retrievals=Object.keys(data.retrieval?.rows||{}).map(t=>[t,retrievalRecord(data.retrieval,t)]).filter(([,r])=>r);
    el('sources-title').textContent=retrievals.length?'Feed and review coverage':'Latest collection';
    section.replaceChildren(make('strong',complete?'health-label':'health-label issue',label),make('p','',summary));
    const latest=retrievals.map(([,r])=>r.asOf).sort().at(-1);
    if(latest){
      const linked=retrievals.filter(([,r])=>r.files.length);
      const box=make('details','f-breakdown'),links=make('div','links');
      box.append(make('summary','','Document retrieval · '+stamp(latest)+' Toronto · '+linked.length+' of '+retrievals.length+' issuers with public links'),
        make('p','subline','Choose an issuer to inspect the files. Collecting a document does not change the signed review or count as independent verification.'));
      for(const [t,row] of retrievals){
        if(inBook(t))links.append(anchor(t+' · '+row.files.length+' linked'+(row.withheld?' · '+row.withheld+' withheld':''),'#evidence-'+t));
      }
      box.append(links);section.append(box);
    }
    const failed=checks.filter(s=>s.status!=='ok').map(s=>s.name+' ('+s.status+')');
    if(failed.length)section.append(make('p','tour-rule','Feeds to retry · '+failed.join(' · ')));
    if(!complete)section.append(make('p','','This collection is excluded from completed editions. Signed decisions and targets keep their original dates.'));
    if(stale)section.append(make('p','tour-rule','The latest collection is overdue. Check observation dates before using these records.'));
    if(log){
      const news=checks.find(s=>s.id==='news'),searched=news?.checkedTickers?.length||0;
      section.append(make('p','subline',searched+' of '+(searched+log.missing.length)+' ticker searches returned · '+
        log.missing.length+' missed · '+log.gaps.length+' issuers with evidence gaps · '+log.pending.length+' pending reviews.'));
      if(log.materials){
        const stats=docs.cited+' cited · '+docs.missing+' missing · '+docs.invalid+' invalid · '+docs.withheld+' withheld'+
          (docs.unrecorded?' · '+docs.unrecorded+' unrecorded':'');
        section.append(make('p','subline','Document references across review roles'+(log.reviewed?' · '+stamp(log.reviewed)+' Toronto':'')+' · '+stats+
          '. A source can appear in more than one role. Withheld links are omitted from public view.'+
          (log.materials.version===3?'':' This collection predates independent source checks.')));
      }
      section.append(anchor('Inspect a company’s documents and gaps →','#how'));
    }
    const fresh=new Set(data.reviewLoop?.new||[]);
    const linked=assessedReports.filter(e=>fresh.has(e.id)).length;
    el('assessment-coverage').textContent=data.events.length+' reports retained · '+assessedReports.length+
      ' linked to an issuer assessment. Of '+fresh.size+' new reports, '+linked+' have a linked assessment. '+
      'A single assessment can cover several reports or cite a primary source directly.';
    const counts=log?.receipt;
    const details=el('agent-coverage');
    details.replaceChildren();
    if(log?.screened?.length){
      if(log.records.some(r=>isCaseReview(r)&&r.reviewed===log.reviewed))details.append(anchor('Read the new case reviews →','#reviewed'));
      if(log.closes)details.append(make('p','meta','North American closes verified · '+Object.keys(log.closes.rows).length+' of '+log.closes.requested.length+' requested. A historical comparison retains its original date.'));
      if(log.marks?.date)details.append(make('p','meta','Taiwan · '+Object.keys(log.marks.rows||{}).length+' listing checks · '+stamp(log.marks.date)));
      const gaps=log.gaps||[], pending=log.pending||[];
      for(const [label,tickers,inspect] of [['Inspect evidence gaps',gaps,true],['Pending checks',pending],['Open reviews',Object.keys(log.open||{})]]){
        if(!tickers.length)continue;
        const group=make('details','f-breakdown'),links=make('div','links');
        group.append(make('summary','',label+' · '+tickers.length));
        for(const t of [...tickers].sort())links.append(inBook(t)?anchor(t,(inspect?'#evidence-':'#review-')+t):make('span','meta',t));
        group.append(links);details.append(group);
      }
    }
    el('agent-counts').textContent=counts?
      log.model+' · '+counts.analyst+' analyst responses · '+counts.challenger+' challenges · '+
      counts.reconcile+' comparisons · '+counts.verify+' verification checks. Checks include rejected items.':'No research activity recorded.';
    const verified=(log?.records||[]).filter(r=>r.reviewed===log.reviewed);
    const unchanged=verified.filter(isCaseReview).length;
    const context=verified.filter(r=>r.judgment==='Context'&&!isCaseReview(r)).length;
    const delta=verified.length-context-unchanged;
    el('updated').textContent = 'Collected '+stamp(data.asOf)+(log?.reviewed?' · Activity logged '+stamp(log.reviewed):'');
    if(log)el('assessment-coverage').textContent+=' '+unchanged+' case reviews with ratings unchanged, '+context+' new context notes and '+delta+' other new assessments. A context note does not resolve a business test.';
    if(log){
      if(log.screened.length!==195)el('assessment-coverage').textContent+=' This receipt predates the change to 195 issuers.';
      const cases=Object.values(data.fund?.cases||{});
      const old=cases.filter(r=>!r.date||Date.parse(data.asOf.slice(0,10))-Date.parse(r.date)>90*86400000).length;
      el('assessment-coverage').textContent+=' Of the '+cases.length+' index cases, '+old+
        ' have a starting source older than 90 days or no date.';
    }
    el('warning').hidden = !stale && complete;
    el('warning').textContent = (stale?'The source check is overdue. ':'')+
      (complete?'Check the dates on all evidence.':summary+'. See the source log for coverage gaps.');
    el('method-stamp').replaceChildren(
      make('strong', '', 'Edition targets · By 7 AM and 8 PM Toronto time'),
      make('span', 'meta', latest?'Document retrieval · '+stamp(latest)+' Toronto':'Feed snapshot · '+stamp(data.asOf)+' Toronto'));
    if (data.runUrl) el('method-stamp').append(external('View workflow run', data.runUrl));
    const filter = el('source-filter');
    const prior = filter.value;
    filter.replaceChildren(new Option('All assessed sources', ''));
    const sourcesWithReports=new Set(assessedReports.map(e=>e.source));
    const list = el('source-list');
    list.replaceChildren();
    for (const item of checks) {
      if(sourcesWithReports.has(item.id))filter.add(new Option(item.name, item.id));
      const row = make('div', 'source');
      const name = make('div', 'source-name');
      name.append(external(item.name, item.url), make('span', 'meta', item.kind));
      const state = item.status === 'ok' ? 'Success' : item.status === 'partial' ? 'Partial' : 'Failed';
      const mark = make('span', 'health-label', state);
      mark.classList.toggle('issue', state !== 'Success');
      const success = item.lastSuccess ? stamp(item.lastSuccess) : 'None recorded';
      row.append(name, mark, make('span', 'meta', item.count + (item.count === 1 ? ' item' : ' items')),
        make('span', 'meta success', 'Last success · ' + success));
      list.append(row);
    }
    if (sourcesWithReports.has(prior)) filter.value = prior;
    if (!total) list.append(empty('The first source report is pending.'));
    const runs = el('runs');
    runs.replaceChildren();
    for (const run of intake.runs) {
      const row = make('div', 'run');
      row.append(external(stamp(run.asOf), run.runUrl),
        make('span', 'meta', run.ok + '/' + run.total + ' feeds · '+run.checked+' issuers verified · ' + run.newCount + ' new reports'));
      runs.append(row);
    }
    if (!intake.runs.length) runs.append(make('p','meta','No completed editions on record yet.'));
  }
  function render() {
    intake=intakeStatus(data);
    indexAssessedReports();
    directory();
    digest();
    researchSources();
    coverage();
    renderSources();
    beliefUpdates();
    caseMenu();
    renderMatches();
  }
  const fp=x=>Number.isFinite(x)?(x>0?'+':'')+(x*100).toFixed(1)+'%':'—';
  const fx=x=>Number.isFinite(x)?Number(x.toFixed(2)).toLocaleString('en-US'):'—';
  const fchange=(x,y)=>Number.isFinite(x)&&y>0?x/y-1:null;
  const bookState={concern:'',term:'',call:'All',sort:'Decision first',group:'',basket:new Set(),scope:'',page:'#brief'};
  function researchCase([t,r]){
    const tw=r.symbol.endsWith('.TW'),symbol=r.symbol,m=r.model;
    const prior=tw?data.outlooks.taiwan50.decisions[symbol.slice(0,4)]:decisionAt(t);
    const unit=tw?'TWD':'USD',cost=v=>money(v,unit);
    const q=closingView(symbol,{...prior,currency:unit,price:m.historicalPrice,priceDate:m.historicalDay||''});
    const fresh=!!q.entryClose,price=q.price,day=q.priceDate;
    const marks=data.reviewLoop?.marks,dayMove=tw&&fresh&&day===marks?.date?fchange(price,marks.rows[symbol]?.prior):null;
    const updates=reviewRows().filter(x=>x.ticker===t);
    const settled=updates.find(x=>x.judgment==='Resolves'&&x.original?.prediction===r.claim&&x.original?.date===data.fund.date);
    const score=settled?.effect.split('.')[0]||'Open',due=score==='Open'&&r.due<=isoDay.format(new Date());
    const call=prior.decision,band=prior.band;
    const basis=isDay(day)&&q.currency===unit&&Number.isFinite(price)&&price>0?price:null;
    const low=fchange(band?.[0],basis),high=fchange(band?.[1],basis),stress=fchange(r.risk,basis);
    const f=r.financials;
    const challenged=updates[0]?.judgment==='Challenges';
    const weak=f&&((f.operating[0]!=null&&f.operating[1]!=null&&f.operating[0]<f.operating[1])||
      (f.fcf[0]!=null&&f.fcf[1]!=null&&f.fcf[0]<f.fcf[1]));
    const flag=challenged?'Thesis challenged':weak?'Profit or cash declined':f?'Check matched figures':tw?'Sales test only':'Cash comparison missing';
    const rank=fresh&&low!=null&&stress!=null&&r.review==='verified'&&stress<0&&prior.asOf&&
      (Date.parse(day)-Date.parse(prior.asOf))<=366*86400000?
        low-Math.max(0,-stress):null;
    const text=[t,symbol,r.name,r.short,r.exposure,r.claim,r.need,r.mechanism,t==='GOOGL'?'GOOG':''].join(' ').toLowerCase();
    return {t,r,symbol,m,tw,q,prior,cost,price,day,fresh,dayMove,updates,score,due,call,band,low,high,stress,flag,rank,text};
  }
  function caseQuote(x){
    return x.price&&isDay(x.day)?(x.fresh?'Close · ':'Historical close · ')+stamp(x.day):'Close unavailable';
  }
  function caseRange(x){
    return x.band?x.band.map(x.cost).join(' – '):'Range withheld';
  }
  function caseCash(x){
    const {r,tw,t}=x,f=r.financials;
    const area=panel('What reached shareholders?');
    if(tw){
      const a=data.outlooks.taiwan50.rows.find(v=>v.ticker===t);
      if(x.prior.cashReview)area.append(note('Original cash review',x.prior.cashReview));
      area.append(note('November 2026 sales · TWSE',fp(fchange(a.nov,a.novPrior))+' year over year. January through November '+fp(fchange(a.ytd,a.ytdPrior))+'.'),
        note('Nine months to September 2026','Reported EPS NT$'+fx(a.eps)+'. Monthly sales do not establish cash conversion. Check retained margin and reinvestment separately.'),
        external('Company sales ↗',a.source.url),external('Earnings ↗','https://openapi.twse.com.tw/v1/opendata/t187ap14_L'));
    }else if(f){
      area.append(make('p','meta',f.kind+' · USD millions · '+(f.starts[0]?stamp(f.starts[0])+' to ':'')+stamp(f.periods[0])+' vs '+(f.starts[1]?stamp(f.starts[1])+' to ':'')+stamp(f.periods[1])));
      const grid=make('div','f-ledger');
      for(const row of [['Reported','Later','Earlier'],['Sales',...f.sales],['Operating profit',...f.operating],['Net income',...f.net],['Operating cash',...f.cash],['Capital spending',...f.capex],['Free cash flow',...f.fcf],['Free cash / profit',...f.conversion.map(z=>z==null?'—':fx(z)+'×')]]){
        for(const v of row)grid.append(make('span','',typeof v==='string'?v:fx(v)));
      }
      area.append(grid,note('Per additional dollar of sales',f.incremental==null&&f.cashIncrement==null?'No comparable positive sales increase.':
        'Change in operating profit '+fp(f.incremental)+' · Change in free cash flow '+fp(f.cashIncrement)+'. Company totals can include acquisitions, working capital and cost cuts. The driver above may explain only a fraction.'),
        make('p','meta','Free cash = operating cash less capital spending, before share dilution. Conversion requires positive net income.'));
      if(f.source)area.append(external('SEC filing · '+stamp(f.filed)+' ↗',f.source));
    }else area.append(make('p','','Comparable periods unavailable. Check the reporting currency, share count and cash-flow statement before relying on the margin.'));
    return area;
  }
  function methodCheck(x){
    const {t,band,cost}=x, c=data.fund.crosschecks?.[t];
    if(!c)return null;
    const toPct=v=>fx(100*v)+'%';
    const n=make('section','method-check');
    n.append(make('p','eyebrow','Separate valuation check · '+c.method));
    if(t!=='INTU'||!c.scenarios){
      n.append(make('p','',c.why));
      if(band&&c.values.length){
        const text=c.values.map(v=>c.unit==='percent'?toPct(v):cost(v));
        n.append(make('strong','','At the low end '+text[0]+' · At the high end '+text[1]));
      }
      n.append(make('p','meta',c.detail));
      return n;
    }
    n.append(make('h3','','How much cash would justify the range?'),
      make('p','','Both signed estimates use earnings. The cash test is tougher. QuickBooks can grow payments while credit absorbs cash and tax timing makes reported cash generation look stronger.'),
      make('p','', 'At a 10% required return, cash per share would need to grow '+toPct(c.required[0])+' annually for the lower target and '+toPct(c.required[1])+' for the upper target, before sale proceeds. I’d give the upper estimate little weight until growth in payment fees survives funding costs and credit losses.'));
    const grid=make('div','dcf-grid');
    for(const [i,item] of c.scenarios.entries()){
      const col=make('div');
      col.append(make('span','meta',['Slower adoption','Steady adoption','Faster adoption'][i]),
        make('strong','',cost(item.value)),make('span','',toPct(item.growth)+' growth · '+toPct(item.rate)+' return'),
        make('span','meta',toPct(item.tail)+' from terminal value'));
      grid.append(col);
    }
    n.append(grid,make('p','meta','Illustrative values per share in 12 months. These scenarios use the December 2026 review date. The signed targets are unchanged. More than two thirds of each value depends on cash beyond the explicit forecast.'),
      make('p','','The middle case uses 8% growth, between the original 4% consumer and 11% business segment sales assumptions. It requires recurring fees to cover service costs. The higher case needs margin gains as well. A return to fiscal 2026 net lending of $292m cuts the middle value to '+cost(c.lending)+'.'));
    const math=panel('Rebuild the cash valuation',
      note('What owners keep · USD millions','Year through October 2026. Operating cash 9,263 less equipment 212, estimated software 46, equity compensation 2,008 and net lending 53 gives 6,944. Software uses the last fiscal year. Net lending is 7,256 originated less 2,778 sold and 4,425 collected. We assume no new net debt. Interest and lease payments stay in costs.'),
      note('Remove temporary benefits','Remove 1,273 of deferred tax and 388 of positive working capital movement excluding leases. That leaves '+fx(c.normalized)+' with Mailchimp. The company expected roughly $2bn of FY2027 cash taxes. Deducting the increase again would count it twice.'),
      note('Test the sale separately','Mailchimp’s $667m trailing segment profit at a 24% tax rate implies about $'+fx(c.loss)+'m of annual cash at risk if overhead remains. Using '+c.shares+'m diluted shares gives '+cost(c.core)+' of annual cash per share before any sale proceeds. At signing the conditional cash and stock consideration was '+cost(c.gross)+' per share gross, before tax and adjustments. If retained instead, the middle scenario including Mailchimp gives '+cost(c.retained)+' with no proceeds.'),
      note('How the calculation works','Grow current owner cash to month 12. Discount the next five annual payments back to that date, then add the discounted continuing value using 2.5% perpetual growth. Equity cash already reflects interest, so there is no second debt deduction. The 10% central return is a rounded sensitivity near the independent estimate’s 9.5% return. The outer cases move it one point either way. Neither growth nor discount rates are observed facts. There is no interim dividend credit.'),
      note('What would change this view','At the January 2027 quarter check net loan investment and payment revenue per active business. At July year end, rebuild trailing cash with the actual tax bill, dilution and sale terms. Falling net fees or faster credit losses would weaken the case even if reported EPS rises.'));
    for(const [i,url] of c.sources.entries())math.append(external(['FY2026 annual filing','October 2026 quarter','Mailchimp segment recast'][i],url));
    n.append(math);
    return n;
  }

  function caseValuation(x){
    const {m,r,cost,prior,band,price,tw,low,high,stress}=x;
    const check=data.fund.crosschecks?.[x.t];
    const area=panel('Valuation and downside · '+caseRange(x)+(x.t==='INTU'&&check?.scenarios?' · P/E and cash flow':''));
    if(x.t==='INTU')area.open=true;
    const show=(a,b)=>fx(a)+' × '+fx(b)+'×'+(m.claims?' less net claims of '+cost(m.claims):'')+' = '+cost(a*b-m.claims);
    const ratio=m.base>0&&price>0?(price+m.claims)/m.base:null;
    const comp=z=>z?.n?'Median '+fx(z.median??z.mid)+'× · SD '+fx(z.sd)+' · '+z.n+' observations':'No comparable sample';
    area.append(note('Prior decision · '+(prior.asOf?stamp(prior.asOf):'No signed decision'),(prior.decision||'Discovery')+' · '+caseQuote(x)+'. Reconsider at '+(prior.alert?cost(prior.alert):'a business change')+'.'));
    if(prior.why)area.append(note('Original reasoning',prior.why));
    if(band){
      area.append(note('Original 12-month range · '+(m.metric||'Per share'),caseRange(x)+' · '+fp(low)+' to '+fp(high)+' from the dated close.'+(x.fresh?'':' Historical comparison only.')+(tw?'':' Compare with 3.75% annual USD cash over a full year.')),
        note('Named case',show(m.basis,m.multiple)),note(m.substitute?'Reconciled second case':'Second estimate',show(m.second,m.other)));
      if(m.period)area.append(make('p','meta',String(m.period)));
      if(m.substitute)area.append(note('Why the range differs','Original blind value '+cost(m.rawBlind)+'. '+(m.reason||'The signed range uses a reconciled second estimate.')));
      if(m.assumptions||m.alternative)area.append(panel('Model inputs and differences',note('Named assumptions',m.assumptions||'No separate bridge.'),note('Independent assumptions',m.alternative||'No separate narrative.')));
      if(ratio>0&&m.multiple>0){
        const implied=(price+m.claims)/m.multiple;
        area.append(note('What the price requires','At '+fx(m.multiple)+'×, the dated close requires '+fx(implied)+' per share, '+fp(fchange(implied,m.base))+' versus the model base of '+fx(m.base)+'. This is a sensitivity, not a consensus estimate.'),
          note('Growth versus rerating','Named operating change '+fp(fchange(m.basis,m.base))+'. Exit multiple '+fx(m.multiple)+'× versus '+fx(ratio)+'× on the base. At a flat multiple the forecast is worth '+cost(m.basis*ratio-m.claims)+'.'));
      }
    }else area.append(note('Why the range is withheld',m.gap||prior.next||'No reconciled pair of valuations. Inclusion is discovery only.'));
    const method=methodCheck(x);
    if(method)area.append(method);
    if(m.metric)area.append(note(m.metric+' · dated close on model base',ratio>0?fx(ratio)+'×':'Unavailable'),
      note('Own history · up to five years',comp(m.own)),note('Peer sample',comp(m.peers)),
      make('p','meta','Sparse or uneven periods and peer composition can distort comparisons. SD measures dispersion in multiple points.'));
    if(r.risk!=null)area.append(note('Independent downside · one-year sensitivity',show(m.base*r.shock.factor,r.shock.exit)+' · '+fp(stress)+' from the dated close. '+r.shock.reason),
      make('p','meta','Anonymous financial ratios only. The scenario is neither a target nor a floor. Net claims are held constant.'));
    else area.append(note('Downside withheld','Insufficient comparable inputs for a separate anonymous stress case.'));
    if(r.risk!=null&&stress>=0&&price>0)area.append(note('This stress still assumes a recovery','The independent multiple offsets the operating decline. At the lower of the current and stress multiples, the same stress gives '+cost(Math.max(0,m.base*r.shock.factor*Math.min(r.shock.exit,ratio)-m.claims))+'. Excluded from the return ranking.'));
    if(m.stress!=null)area.append(note('Original model stress',cost(m.stress)));
    if(prior.next)area.append(note('Original reconsideration test',prior.next));
    area.append(external('Exchange history ↗',exchangeLink(x.symbol,tw?'TWD':'USD')));
    return area;
  }
  function caseReviewPanel(y){
    const box=make('section','case-reading');
    const when=reviewDay(y.reviewed);
    box.append(make('p','eyebrow','Reviewed '+when+' · Rating unchanged'),make('h3','',y.finding),
      make('p','case-reason',y.effect));
    const pair=make('div','f-pair');
    pair.append(note('What could go the other way',y.counter),
      note('Operating outlook · '+y.confidence.toLowerCase()+' confidence',y.prediction));
    box.append(pair,note('Recheck by '+stamp(y.due),y.next));
    const links=y.sources.map((url,i)=>{
      const u=publicUrl(url);
      if(!u)return;
      const sec=u.hostname==='www.sec.gov';
      const name=sec?u.pathname.split('/').pop().replace(/\.[^.]*$/,''):u.hostname.replace(/^www\./,'');
      return {label:(sec?'SEC · ':'')+name+' ↗',url};
    }).filter(Boolean);
    box.append(make('p','meta','Evidence date '+stamp(y.event)+' · Published '+stamp(y.publication)+' · Reviewed in Toronto'),
      listLinks(links));
    return box;
  }
  function attachCaseReview(parent,t){
    const [latest,...others]=caseReviews(t);
    if(!latest)return;
    parent.append(caseReviewPanel(latest));
    if(others.length)parent.append(panel('Earlier case reviews',...others.map(caseReviewPanel)));
    parent.append(make('p','eyebrow','Original investment case'));
  }
  function caseReviewLine(story,x){
    const latest=caseReviews(x.t)[0];
    if(latest)story.append(make('span','f-highlight','Reviewed '+reviewDay(latest.reviewed)+' · '+latest.finding));
    else if(x.updates.length)story.append(make('span','f-highlight',x.updates[0].judgment+' · '+x.updates[0].finding));
  }
  function bookUpdate(y){
    const block=make('div','f-update');
    block.append(make('p','eyebrow',y.ticker+' · '+y.judgment+' · '+y.action),make('h3','',y.finding),
      note('Why it matters',y.effect),note('Strongest objection',y.counter),
      note('Next test · '+stamp(y.due),y.next),
      make('p','meta','Event '+stamp(y.event)+' · Published '+stamp(y.publication)+' · First seen '+stamp(y.firstSeen)+' · Reviewed '+stamp(y.reviewed)+' Toronto'),
      listLinks(y.sources.map((url,i)=>({label:'Source '+(i+1)+' ↗',url}))));
    return block;
  }
  function caseStory(x){
    const {t,r,tw,m,score,dayMove,prior,price,updates}=x;
    const root=make('div','f-body');
    attachCaseReview(root,t);
    root.append(variantPanel(t,prior));
    const studies=studyLinks(t);
    if(studies)root.append(studies);
    if(updates.length)root.append(bookUpdate(updates[0]));
    const origin=editorialCases[t];
    if(origin){
      const memo=note('Original driver · December 24',origin.original||origin.title);
      memo.append(note('What was already known',origin.clue),note('Cash consequence',origin.economics),note('Separate test',origin.test));
      if(t==='INTU')memo.append(external('October 2025 filing ↗',priorIntuitQuarter),external('October 2026 filing ↗','https://www.sec.gov/Archives/edgar/data/896878/000089687826000045/intu-20261031.htm'));
      root.append(memo);
    }
    const lead=make('div','f-pair');
    lead.append(note('Who pays and why',r.need),note('What could change',r.mechanism));
    root.append(lead);
    if(r.clue){
      const clue=note('Leading evidence',r.clue);
      clue.append(external('Source · '+(r.date?stamp(r.date):'Publication undated')+' ↗',r.url));
      root.append(clue);
    }
    if(r.challenge){
      const oppose=note(r.indirect?'Counterargument · indirect comparison':'Counterargument',r.challenge);
      oppose.append(external('Counterevidence · '+stamp(r.counterDate)+' ↗',r.counterUrl));
      root.append(oppose);
    }
    const test=note('Original operating test · '+score+' · by '+stamp(r.due),r.claim+' '+r.test);
    test.classList.add('f-test');
    root.append(test,note('Evidence limits · '+r.confidence.toLowerCase()+' confidence',[r.reason,r.gap,r.counterGap].filter(Boolean).join(' ')));
    if(r.bridge)root.append(note('What would reach profit',r.bridge));
    const priceFlag=x.fresh&&prior.alert&&(prior.decision==='Buy'?price>prior.alert:price<=prior.alert);
    const move=x.fresh&&x.day>m.historicalDay?fchange(price,m.historicalPrice):null;
    const alert=(dayMove!=null?'One session '+fp(dayMove)+'. ':'')+(move!=null?'Unadjusted price change since '+stamp(m.historicalDay)+' '+fp(move)+'. ':'');
    const check=priceFlag?'Reconsideration level reached. Verify the operating case before acting. ':!x.fresh?'A verified current close is missing. ':'';
    root.append(note('Price risk · '+x.flag,alert+check+(r.path||'A cheaper share does not repair falling profit or cash. Check the business separately.')));
    if(prior.decision==='Watch'){
      const risk=watchNames[concernKind(x)];
      root.append(note('Watch · '+(risk||'Business risk'),prior.next||r.test));
    }
    root.append(marketRead(x),caseCash(x),caseValuation(x));
    if(updates.length>1)root.append(panel('Earlier checks in this cycle',...updates.slice(1).map(bookUpdate)));
    const related=Object.values(data.fund.cases).filter(y=>y.exposure===r.exposure&&y!==r);
    if(related.length){
      const group=make('div','f-row');
      group.append(make('span','meta','Also exposed to '+r.exposure.toLowerCase()));
      for(const y of related)group.append(anchor(y.symbol,'#review-'+y.symbol));
      root.append(group);
    }
    if(typeof deskIndex!=='undefined'){
      const local=deskIndex.get(t);
      if(local&&(local.notes.length||local.cards.length||local.scores.length))root.append(deskPrivate(local));
    }
    root.append(anchor('Link to this case ↗','#review-'+r.symbol));
    return root;
  }
  // The frame only presents a quote. It never provides inputs to Scout.
  const singleQuote='https://www.tradingview-widget.com/embed-widget/single-quote/';
  const symbolPage='https://www.tradingview.com/symbols/';
  function quotePanel(symbol){
    const local=/^\d{4}\.TW$/.test(symbol);
    const exchange=local?'TWSE':data.outlooks?.closing?.quotes?.[symbol]?.exchange?.toUpperCase();
    const code=local?symbol.slice(0,4):symbol;
    if(!/^[A-Z0-9]{1,7}(?:\.[A-Z])?$/.test(code)||!['NASDAQ','NYSE','TWSE'].includes(exchange))return null;
    const id=exchange+':'+code;
    const box=make('div','f-quote');
    const credit=make('div','tradingview-widget-copyright');
    const url=symbolPage+exchange+'-'+code.replace('.','-')+'/';
    credit.append(external(id+' stock price ↗',url),make('span','',' by TradingView'));
    const online=location.protocol==='https:'&&!data.localDesk;
    if(!local&&online){
      const frame=make('iframe','f-widget');
      const options={symbol:id,width:'100%',colorTheme:'light',isTransparent:false};
      frame.title='TradingView · '+id+' · delayed quote';
      frame.loading='lazy';
      frame.referrerPolicy='no-referrer';
      frame.setAttribute('sandbox','allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox');
      frame.src=singleQuote+'?locale=en#'+encodeURIComponent(JSON.stringify(options));
      box.append(frame);
    }
    box.append(credit);
    if(local)box.append(make('p','meta','Taiwan ordinary share · TWD. Open TradingView for this listing.'));
    else box.append(make('p','meta',online?'Delayed quote. The widget shows the session move. Scout uses the dated close for target returns.':'Open the quote online. The offline copy keeps the dated calculation.'));
    return box;
  }
  const callOrder=['Buy','Watch','Skip'];
  const callName=call=>call;
  const decisionPill=call=>badge(call);
  // Summarize the economic question in each signed review. Never infer a new call here.
  const concernLabels={
  "01810.HK": "Test drives to orders",
  "02577.HK": "Chip qualification",
  "042700.KS": "Deferred equipment orders",
  "1216.TW": "Food waste",
  "1301.TW": "Plant losses",
  "1303.TW": "Materials mix",
  "2059.TW": "Repeat rack orders",
  "2303.TW": "Wafer pricing",
  "2308.TW": "System margins",
  "2317.TW": "Assembly margins",
  "2327.TW": "Component premium",
  "2344.TW": "Memory cycle",
  "2345.TW": "Share dilution",
  "2357.TW": "Server margins",
  "2379.TW": "Rival chip designs",
  "2382.TW": "Parts financing",
  "2383.TW": "Laminate pricing",
  "2395.TW": "Design reuse",
  "2408.TW": "Memory cycle",
  "2412.TW": "Slow cash growth",
  "2454.TW": "Accelerator margins",
  "2603.TW": "Freight rates",
  "2880.TW": "Credit losses",
  "2881.TW": "Insurance returns",
  "2882.TW": "Policy commissions",
  "2883.TW": "Fee retention",
  "2884.TW": "Integration cost",
  "2885.TW": "Fee compression",
  "2886.TW": "Corporate lending",
  "2887.TW": "Branch savings",
  "2890.TW": "Deposit valuation",
  "2891.TW": "Deposit valuation",
  "2892.TW": "Export credit",
  "3008.TW": "Lens volumes",
  "3017.TW": "Cooling substitution",
  "3037.TW": "Panel yields",
  "3045.TW": "Service adoption",
  "3081.TWO": "Export concentration",
  "3231.TW": "Assembly margins",
  "3443.TW": "Wafer pass-through",
  "3653.TW": "Cooling substitution",
  "3665.TW": "Wiring margins",
  "3778.T": "GPU rental costs",
  "4904.TW": "Handset subsidies",
  "4958.TW": "Factory utilization",
  "5880.TW": "Funding costs",
  "6446.TW": "Prescriber uptake",
  "6505.TW": "Working capital",
  "6669.TW": "Rack margins",
  "688008.SH": "Rival chipsets",
  "6976.T": "Component mix",
  "7769.TW": "Test equipment orders",
  "8046.TW": "Panel yields",
  "8299.TWO": "Inventory days",
  "9432.T": "Plan upgrades",
  "AAOI": "Factory spending",
  "AAPL": "Service profit per device",
  "ABNB": "Booking growth",
  "ADBE": "Paid upgrades",
  "ADI": "Distributor inventory",
  "ADP": "Client retention",
  "ADSK": "Contract backlog",
  "AEP": "Construction funding",
  "ALAB": "Design retention",
  "AMAT": "Equipment premium",
  "AMD": "Cash vs sales multiple",
  "AMGN": "Drug substitution",
  "AMZN": "Cash after investment",
  "ANT": "Dilution and cash burn",
  "APP": "Incremental ad sales",
  "ARM": "Royalty displacement",
  "ASML": "Upgrade demand",
  "ASX": "Testing margins",
  "AUTO.L": "Dealer retention",
  "AVGO": "Cash conversion",
  "AXON": "Software bookings",
  "BKNG": "Acquisition cost",
  "BKR": "Order margins",
  "CARG": "Leads to sales",
  "CCEP": "Volume after price hikes",
  "CDNS": "Recurring revenue mix",
  "CECO": "Backlog conversion",
  "CEG": "Restart cost",
  "CMCSA": "Debt and retention",
  "COST": "Membership premium",
  "CPRT": "Insurance volumes",
  "CRWD": "Cash after stock pay",
  "CSCO": "Cash conversion",
  "CSX": "Freight pricing",
  "CTAS": "Route margins",
  "DASH": "Delivery margins",
  "DDOG": "Customer spending",
  "DTM": "Pipeline premium",
  "EXC": "Usage per account",
  "FANG": "Well productivity",
  "FAST": "Site profitability",
  "FER": "Cash distributions",
  "FRMI": "Tenant commitment",
  "FRVO": "Drilling costs",
  "FTNT": "Service growth",
  "G24.DE": "Marketplace premium",
  "GEHC": "Imaging orders",
  "GILD": "HIV market share",
  "GM": "Pickup margins",
  "GOOGL": "Cash after investment",
  "GTN": "Debt repayment",
  "HEM.ST": "Paid listings",
  "HLT": "Room additions",
  "HON": "Automation margins",
  "HONA": "Aftermarket sales",
  "HPQ": "Component savings",
  "IDXX": "Tests per visit",
  "INTC": "Server chip margins",
  "ISRG": "Procedure premium",
  "KDP": "Pod demand",
  "KLAC": "Inspection margins",
  "KMB": "Volume and margins",
  "LFTO": "Ad budget retention",
  "LIN": "Contract margins",
  "LITE": "Merger terms",
  "LRCX": "Equipment premium",
  "MANU": "Wages and debt",
  "MAR": "Room additions",
  "MDLN": "Product mix",
  "MDLZ": "Volume after price hikes",
  "MELI": "Credit losses",
  "META": "Cash after investment",
  "MITK": "Check volumes",
  "MNST": "Pricing per case",
  "MPWR": "Module margins",
  "MRNA": "Vaccine uptake",
  "MRVL": "Cash conversion",
  "MSFT": "Cloud investment",
  "MSTR": "Senior claims per share",
  "MTZ": "Grid spending premium",
  "MU": "Memory pricing",
  "NBIS": "Funding dilution",
  "NFLX": "Content spending",
  "NVDA": "Cash collections",
  "NXPI": "Channel inventory",
  "NXST": "Acquired revenue mix",
  "ORA": "Plant availability",
  "ORLY": "Parts margins",
  "OSPN": "Passkey substitution",
  "OVH.PA": "Paid plan upgrades",
  "PANW": "Subscription margins",
  "PAYX": "Client retention",
  "PCAR": "Truck margins",
  "PDD": "Merchant ad returns",
  "PEP": "Snack volumes",
  "PLTR": "Spending per customer",
  "PROX.BR": "Cash after fiber build",
  "PYPL": "Checkout margins",
  "QCOM": "Cash conversion",
  "RBLX": "Paying player mix",
  "REA.AX": "Listing premium",
  "REGN": "Drug switching",
  "RKLB": "Launch funding",
  "RMBS": "Chip royalty premium",
  "ROP": "Software margins",
  "ROST": "Merchandise margins",
  "SBGI": "Debt and cord cutting",
  "SBUX": "Traffic recovery",
  "SHOP": "Profit per sale",
  "SIVE.ST": "Qualification costs",
  "SMID": "Rental utilization",
  "SMWB": "Search substitution",
  "SNDK": "Memory margins",
  "SNPS": "Cash after stock pay",
  "SONO": "Repeat purchases",
  "SPCX": "Fleet financing",
  "SPXC": "Cooling premium",
  "SSP": "Debt repayment",
  "STX": "Drive margins",
  "TER": "Test equipment cash flow",
  "TMUS": "Subscriber churn",
  "TRI": "Paid expansion",
  "TSLA": "Profit per paid mile",
  "TTWO": "Repeat spending",
  "TXN": "Factory utilization",
  "U": "Ad budget retention",
  "VRTX": "Drug substitution",
  "WAY": "Billing software premium",
  "WDAY": "Subscription backlog",
  "WDC": "Cash conversion",
  "WMT": "Cash after investment",
  "XEL": "Usage per account",
  "YEXT": "Listing demand",
  "YOU": "Cheaper alternatives",
  "ZETA": "Integration risk"
};
  const researchExceptions={
    'PROX.BR':'Both earnings cases look attractive. Does lower fiber spending translate into more cash per share?',
    'AUTO.L':'Can dealers keep paying more without cutting how many cars they advertise?',
    'HEM.ST':'Are deferred fees merely late, or are sellers switching to free listings?',
    FRMI:'Check the December 31 tenant condition. Who bears construction risk if lease talks fail?'
  };
  function priorityReason(x){
    if(x.call==='Buy')return '';
    if(data.reviewLoop?.open?.[x.t])return 'An earlier review is still open.';
    if(x.due)return 'The operating test is due.';
    if(x.score==='Open'&&x.prior.asOf==='2026-12-25'&&isoDay.format(new Date())<='2027-03-31')
      return researchExceptions[x.t]||'';
    return '';
  }
  function concernKind(x){
    if(x.call!=='Watch')return x.call;
    return x.prior.wait==='Proof'&&x.price>(x.band?.[0]??x.prior.target??Infinity)?'Both':x.prior.wait;
  }
  const concerns=[['Priority','Priority review'],['Proof','Watch · Business only'],['Price','Watch · Price only'],
    ['Both','Watch · Both'],['Skip','Skip · Revisit the risk']];
  function matchesConcern(x,k){
    return !k||(k==='Priority'?!!priorityReason(x):concernKind(x)===k);
  }
  function concernSelect(){
    const select=make('select');
    select.setAttribute('aria-label','Review priority or concern');
    select.append(new Option('All concerns',''));
    for(const [key,title] of concerns)select.append(new Option(title,key));
    return select;
  }
  function riskTag(x,name,story){
    if(x.call==='Buy')return;
    const kind=concernKind(x),reason=priorityReason(x);
    const category=({Proof:'Business',Price:'Price',Both:'Price + business'})[kind];
    const tag=make('span','f-concern',(category?category+' · ':'')+(concernLabels[x.t]||'Check the original test'));
    name.append(tag);
    if(reason)story.append(make('span','f-priority','Priority review · '+reason));
  }
  const tourState={ticker:'INTU',stage:0};
  function tourIssuer(t){
    const f=data.fund,base=f.cases[t],rec=recommendations()[t],r=rec||base||{};
    const legacy=data.outlooks.names[t]||{},prior=base?.symbol.endsWith('.TW')&&!rec?
      data.outlooks.taiwan50.decisions[base.symbol.slice(0,4)]:decisionAt(t);
    const symbol=base?.symbol||t;
    const note=reviewRows().filter(x=>x.ticker===t&&x.action!=='Price check').sort((a,b)=>b.reviewed.localeCompare(a.reviewed))[0];
    const groups=[base?(symbol.endsWith('.TW')?'Taiwan 0050':'Nasdaq 100'):'',pickFor(t)?'Citrini via TechFlow':''].filter(Boolean);
    return {t,symbol,name:r.name||legacy.name||t,groups,prior,record:r,note,
      url:r.source||r.url||legacy.url,prediction:r.claim||legacy.angle,test:r.test||prior.next};
  }
  // A retained ticker match, a selected lead and a verified note are separate facts.
  function collectionInputs(doc,t,symbol){
    const log=doc.reviewLoop||{},news=doc.sources.find(s=>s.id==='news');
    const classes=doc.indexScan?.rows?.find(row=>row.tickers[0]===t)?.tickers||[];
    const keys=new Set([t,symbol,...classes]);
    const key=[...keys].find(k=>log.screened?.includes(k));
    const lead=key?log.candidates?.[key]:undefined;
    const search=[...keys].find(k=>news?.checkedTickers?.includes(k)||news?.missedTickers?.includes(k));
    const check=!search?'Not listed':news.checkedTickers?.includes(search)?'Checked':'Missed';
    const fresh=new Set(log.new),selected=new Set(lead?.reports),filings=lead?.filings||[];
    const reports=new Map();
    for(const e of doc.events){
      if(e.tickers.some(k=>keys.has(k))&&!reports.has(e.id))reports.set(e.id,e);
    }
    const rows=[...reports.values()].sort((a,b)=>Number(selected.has(b.id))-Number(selected.has(a.id))||
      Number(fresh.has(b.id))-Number(fresh.has(a.id))||b.firstSeen.localeCompare(a.firstSeen));
    const counts={retained:rows.length,new:rows.filter(e=>fresh.has(e.id)).length};
    if(key&&log.candidates)counts.selected=selected.size;
    const empty=check==='Missed'?'News search missed. No retained feed matches.':
      check==='Checked'?'Search completed. No retained feed matches.':'No search recorded and no retained feed matches.';
    const fields={news_search:check,report_counts:counts};
    if(rows.length)fields.report_ids=rows.map(e=>e.id);
    else fields.report_status=empty;
    if(!key)fields.screen_status='Issuer absent from the published screen';
    if(selected.size)fields.selected_report_ids=[...selected];
    if(lead?.reasons?.length)fields.review_reasons=lead.reasons;
    if(key&&log.candidates)fields.filing_lead_count=filings.length;
    if(filings.length)fields.filings=filings;
    return {key,lead,rows,selected,fresh,filings,fields};
  }
  function inspectCollection(host,inputs){
    const {rows,selected,fresh,filings,fields}=inputs;
    const sources=make('div','tour-reports');
    if(rows.length){
      sources.append(make('strong','','Feed matches · Toronto time'),
        make('p','meta','A ticker match can be incidental. Selected means sent for review. Neither confirms a business change.'));
      const list=make('ol','tour-report-list');
      for(const e of rows){
        const item=make('li'),source=publishers.get(e.source)?.name||e.source;
        const outlet=e.source==='news'&&e.title.includes(' - ')?e.title.split(' - ').at(-1):'';
        const label=outlet?outlet+' via Google News':source;
        const state=[fresh.has(e.id)?'New to collection':'Retained',selected.has(e.id)?'Selected for review':''].filter(Boolean);
        item.append(external(label+' ↗',e.url),make('span','tour-feed-state',state.join(' · ')),
          make('span','meta',e.published?'Published '+stamp(e.published):'Publication time unknown'),
          make('span','meta','First seen '+stamp(e.firstSeen)),make('code','',e.id));
        list.append(item);
      }
      sources.append(list);
    }else sources.append(make('p','meta',fields.report_status));
    for(const f of filings)sources.append(external(f.form+' · '+stamp(f.date)+' ↗',f.url));
    host.append(sources);
  }
  const operatingDocuments={
    annual:'Annual report',quarter_latest:'Quarterly report at review',quarter_previous:'Previous quarterly report',
    call_latest:'Earnings call with Q&A at review',call_previous:'Previous earnings call with Q&A',
    presentation:'Investor presentation',capital_allocation:'Capital allocation',
    competitor:'Competitor evidence',customer:'Independent customer evidence'
  };
  const documentRoles=[
    ['analyst','Analyst',operatingDocuments],['challenger','Challenger',operatingDocuments],
    ['reconcile','Reconciliation',{promise:'Prior management promise',result:'Reported result for the same period'}]
  ];
  // Project only the public fields. An earlier edition without receipts cannot establish what anyone read.
  function documentReview(materials,t){
    const record=[2,3].includes(materials?.version)?materials.rows?.[t]:undefined;
    const review={};
    for(const [role,,slots] of documentRoles){
      review[role]={};
      for(const key of Object.keys(slots)){
        const item=record?.[role]?.[key];
        const status=!item?'unrecorded':materials.version===3&&key.startsWith('call_')&&item.status==='optional'&&Object.keys(item).length===1
          ?'optional':['missing','withheld'].includes(item.status)?item.status:'invalid';
        const url=item?.status==='cited'&&publicUrl(item.url);
        if(url&&typeof item.date==='string'&&isDay(item.date)&&typeof item.period==='string'&&isDay(item.period)&&
           typeof item.locator==='string'&&item.locator.trim()&&item.locator.length<=80&&
           !/https?:|[<>\r\n]/i.test(item.locator)){
          review[role][key]={status:'cited',date:item.date,period:item.period,url:url.href,locator:item.locator};
          if(materials.version===3&&/^[0-9a-f]{24}$/.test(item.fingerprint||''))review[role][key].fingerprint=item.fingerprint;
        }else review[role][key]={status};
      }
    }
    return review;
  }
  // Existing case and model references are separate from receipts for the selected run.
  function archivedMaterials(t,symbol,r,note){
    const out=data.outlooks,book=data.notebook?.[t],seen=new Map();
    const add=(title,raw,date,period,locator)=>{
      const url=publicUrl(raw);
      if(!url)return;
      const item=seen.get(url.href)||{title,url:url.href};
      if(isDay(date)&&!item.date)item.date=date;
      if(isDay(period)&&!item.period)item.period=period;
      const page=url.hash.match(/^#page=(\d+)/i);
      if(page)item.locator='Page '+page[1];
      else if(locator&&!item.locator)item.locator=locator;
      seen.set(url.href,item);
    };
    const legacy=out.names[t],f=r.financials,guide=guidanceCases[t],view=commentary[t];
    add('Separate case source · Operating evidence',r.source||r.url,r.date);
    add('Additional case evidence',r.source2,r.date2);
    add('Counterpoint'+(r.indirect?' · Indirect comparison':''),r.counterUrl,r.counterDate);
    add('Later development',r.changeUrl,r.changeDate);
    if(legacy)add((seen.size?'Earlier case · ':'Separate case source · ')+legacy.label,legacy.url);
    const annual=book?.annual?.at(-1);
    if(annual?.[1]&&book.cik){
      const [period,accession]=annual;
      const index='https://www.sec.gov/Archives/edgar/data/'+book.cik+'/'+accession.replaceAll('-','')+'/'+accession+'-index.htm';
      const primary=data.fund.crosschecks?.[t]?.sources?.find(url=>url.includes('/'+accession.replaceAll('-','')+'/'));
      add(t==='INTU'?'10-K · Annual financial inputs':'Annual financial inputs',primary||index,
        book.latest?.[1]===accession?book.filed:undefined,period,'SEC accession '+accession);
    }
    const tw=symbol.endsWith('.TW')?out.taiwan50.decisions[symbol.slice(0,4)]:undefined;
    const closing=out.closing?.reviews?.[t];
    if(f)add('Financial inputs · '+f.kind,f.source,f.filed,f.periods?.[0]);
    if(t==='INTU')add('10-Q · Prior-year comparison',priorIntuitQuarter,undefined,'2025-10-31','Item 2');
    if(guide)add(t==='INTU'?'Q1 FY2027 prepared remarks · Guidance':'Management guidance · '+guide.metric,articleSource(t,guide),guide.date);
    for(const s of (tw||closing)?.named?.sources||[]){
      add(s.title||s.label||'Valuation source',s.url,s.date,s.title==='10-Q'?closing?.named.latestPeriod:undefined);
    }
    if(view)add('Scout view · Supporting evidence',articleSource(t,view),view.date);
    const challenge=out.reassessment?.challenges?.[t];
    if(challenge?.url)add(challenge.label||'Earlier counterpoint',challenge.url);
    for(const s of data.research?.[t]?.sources||[])add(s.label||'Research source',s.url,s.date);
    for(const [year,low,high,actual,promise,result] of (out.guides?.[t]||[]).slice().reverse()){
      const metric='FY'+year+' Q3 revenue';
      add('Management forecast',promise,undefined,undefined,metric+' guidance · US$'+low+'–'+high+'bn');
      add('Reported revenue',result,undefined,undefined,metric+' result · US$'+actual+'bn');
    }
    for(const url of note?.sources||[])add('Published assessment',url,note.publication);
    return [...seen.values()];
  }
  // A stored document is evidence for a reader to check. Keep this projection
  // separate from the analyst and challenger receipts, even in the same cycle.
  const retrievalKinds=['annual','quarter_latest','quarter_previous','presentation','call','notice','script'];
  function retrievalRecord(retrieval,t){
    const row=retrieval?.version===1?retrieval.rows?.[t]:null;
    const timestamp=s=>typeof s==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(s)&&Number.isFinite(Date.parse(s));
    if(!timestamp(row?.asOf)||!Array.isArray(row.files))return;
    const files=[];
    for(const f of row.files){
      if(!retrievalKinds.includes(f?.kind)||!publicUrl(f.url)||!timestamp(f.retrieved)||
         !/^[a-f0-9]{24}$/.test(f.fingerprint)||typeof f.form!=='string'||!f.form.trim())return;
      const item={kind:f.kind,form:f.form,url:f.url,retrieved:f.retrieved,fingerprint:f.fingerprint};
      for(const key of ['date','period','event'])if(isDay(f[key]))item[key]=f[key];
      if(/^Q[1-4] \d{4}$/.test(f.quarter))item.quarter=f.quarter;
      if(Number.isInteger(f.count)&&f.count>0)item.count=f.count;
      if(/^(page|paragraph) \d+$/i.test(f.locator))item.locator=f.locator;
      files.push(item);
    }
    const withheld=Number.isInteger(row.withheld)&&row.withheld>0?row.withheld:0;
    return {asOf:row.asOf,files,withheld};
  }
  function retrievedDocument(t,file){
    const {kind,form,quarter,event,period,date,count}=file;
    const exchange=kind==='call'&&form==='Third-party call transcript';
    const deck=t==='INTU'&&event==='2026-09-17'?'Investor Day presentation':
      t==='MRVL'&&event==='2025-12-02'?'Celestial AI acquisition presentation':'Issuer presentation';
    const label={
      annual:'Annual report · '+form,quarter_latest:'Latest quarter · '+form,quarter_previous:'Previous quarter · '+form,
      presentation:deck,
      call:exchange?'Earnings call Q&A':'Issuer transcript candidate',notice:'Issuer notice · '+form,script:'Prepared remarks'
    }[kind];
    const script=kind==='script'&&file.url.match(/(?:\/|[+_-])(Q[1-4])[+_-]FY(20)?(\d{2})(?=[+_.-])/i);
    const fiscal=quarter?quarter.replace(' ',' FY'):script?script[1].toUpperCase()+' FY20'+script[3]:'';
    const title=label+(fiscal?' · '+fiscal:'');
    const details=[];
    if(period)details.push('Period ended '+stamp(period));
    if(date)details.push('Published '+stamp(date));
    if(event&&event!==date)details.push('Event '+stamp(event));
    if(count)details.push(count+(exchange?' Q&A paragraph':' page')+(count===1?'':'s'));
    if(file.locator)details.push(file.locator);
    const host=publicUrl(file.url).hostname.replace(/^www\./,'');
    details.push(exchange?'Third-party transcript · '+host:host);
    details.push('Retrieved '+stamp(file.retrieved)+' Toronto');
    return {title,detail:details.join(' · '),exchange};
  }
  function showRetrieval(host,t,name,row,screenedAt,check,review){
    host.append(make('p','eyebrow',t+' · Source retrieval · '+stamp(row.asOf)+' Toronto'),
      make('h2','',name+' · '+row.files.length+(row.files.length===1?' linked document':' linked documents')));
    const list=make('ul','tour-retrieved');
    let exchanges=0,scripts=0;
    const files=row.files.slice().sort((a,b)=>retrievalKinds.indexOf(a.kind)-retrievalKinds.indexOf(b.kind)||
      (b.event||b.date||'').localeCompare(a.event||a.date||''));
    for(const file of files){
      const {title,detail,exchange}=retrievedDocument(t,file);
      if(exchange)exchanges++;
      if(file.kind==='script')scripts++;
      const item=make('li',file.kind==='script'?'tour-script':'');
      item.append(external(title+' ↗',file.url),make('span','meta',detail));
      list.append(item);
    }
    if(files.length)host.append(list);
    else if(!row.withheld)host.append(make('p','','No document text was recovered in this automated collection. Some sources may still be available directly.'));
    if(row.withheld)host.append(make('p','meta',row.withheld+(row.withheld===1?' retrieved file has a withheld link.':' retrieved files have withheld links.')));
    if(scripts)host.append(make('p','tour-rule','Prepared remarks are excluded from Q&A. They cover the scripted portion of a call.'));
    const newer=row.asOf>screenedAt;
    if(newer||check!=='checked'){
      const gaps=['capital_allocation','competitor','customer'].filter(k=>
        ['analyst','challenger'].some(role=>!['cited','withheld'].includes(review[role][k].status)));
      const message=newer&&(files.length||row.withheld)?'The new files still need independent review.':'Independent source verification remains open.';
      host.append(make('p','tour-rule',message+(exchanges?' Check the Q&A against an issuer webcast or another full transcript.':'')+
        (gaps.length?' Still to check · '+gaps.map(k=>operatingDocuments[k]).join(' · '):'')));
    }else host.append(make('p','meta','The independent source check passed for this review. The operating conclusion is checked separately.'));
  }
  // Public navigation only. Opening a source never changes a historical receipt.
  const issuerPortals={"01810.HK":"https://ir.mi.com/","2344.TW":"https://www.winbond.com/hq/about-winbond/investor/investor-conference/","2360.TW":"https://www.chromaate.com/en/investors/financial_reports","ADI":"https://investor.analog.com/","ALAB":"https://ir.asteralabs.com/","AMAT":"https://ir.appliedmaterials.com/","ANT":"https://investor.anthropic.com/","ARM":"https://investors.arm.com/","ASML":"https://investor.asml.com/","CARG":"https://investors.cargurus.com/","CDNS":"https://investor.cadence.com/","CECO":"https://investors.cecoenviro.com/","CEG":"https://investors.constellationenergy.com/","CMCSA":"https://www.cmcsa.com/","INTU":"https://investors.intuit.com/","ISRG":"https://isrg.intuitive.com/","KLAC":"https://ir.kla.com/","LITE":"https://investor.lumentum.com/","MANU":"https://ir.manutd.com/","MDLN":"https://ir.medline.com/","META":"https://investor.atmeta.com/","MRVL":"https://investor.marvell.com/","MU":"https://investors.micron.com/","NVDA":"https://investor.nvidia.com/","NXPI":"https://investors.nxp.com/","OSPN":"https://investors.onespan.com/","RKLB":"https://investors.rocketlabcorp.com/","RMBS":"https://investor.rambus.com/","SMWB":"https://ir.similarweb.com/","SNDK":"https://investor.sandisk.com/","SSP":"https://ir.scripps.com/","TER":"https://investors.teradyne.com/","TXN":"https://investor.ti.com/","U":"https://investors.unity.com/","YEXT":"https://investors.yext.com/","YOU":"https://ir.clearme.com/"};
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
  function inspectDocuments(host,fields,previous,lead){
    const review=fields.document_review,archive=fields.archived_materials;
    const section=make('section','tour-documents');
    const disclosure=(key,title)=>{
      const cls='tour-doc-'+key,box=make('details',cls);
      box.open=!!previous.querySelector('.'+cls)?.open;
      box.append(make('summary','',title));section.append(box);
      return box;
    };
    function sourceLine(li,item){
      const link=publicUrl(item.url);
      const dates=[item.date?(item.status?'Published ':'')+stamp(item.date):'',item.period?'Period ending '+stamp(item.period):''].filter(Boolean);
      li.append(external(link.hostname.replace(/^www\./,'')+' ↗',link.href));
      if(dates.length)li.append(make('span','meta',dates.join(' · ')));
      if(item.locator)li.append(make('span','tour-locator',item.locator));
      if(item.fingerprint)li.append(make('code','',item.fingerprint));
    }
    const missing={optional:'Optional Q&A · unused',unrecorded:'No record',missing:'Missing',withheld:'Source withheld',invalid:'Invalid citation'};
    const logged=Object.values(review).some(role=>Object.values(role).some(v=>v.status!=='unrecorded'));
    section.append(make('strong','','Role citations'+(fields.reviewed_at?' · '+stamp(fields.reviewed_at)+' Toronto':'')));
    const outcome={checked:'Independent source check passed before analysis. The business conclusion needs a separate review.',
      missing:'A required source was missing after a second search. No new thesis was eligible.',
      rejected:'The independent reviewer could not confirm the source set. No new thesis was eligible.'};
    if(outcome[fields.source_check])section.append(make('p','meta',outcome[fields.source_check]));
    if(!logged){
      section.append(make('p','meta','No review receipts for this company. What the analyst, challenger and reconciler read is unknown.'));
      const box=disclosure('scope','Which documents are unconfirmed?');
      box.append(make('strong','','Analyst and challenger'),
        make('p','meta',Object.values(operatingDocuments).join(' · ')),
        make('strong','','Reconciliation'),make('p','meta','Prior management promise and reported result for the same period.'));
    }else{
      section.append(make('p','meta','A citation identifies a source. A matched passage also has a fingerprint of the source text stored locally. Neither proves a full reading.'));
      for(const [role,label,slots] of documentRoles){
        const rows=Object.entries(slots),cited=rows.filter(([k])=>review[role][k].status==='cited').length;
        if(role==='reconcile'&&!lead&&rows.every(([k])=>review[role][k].status==='unrecorded')){
          section.append(make('p','meta','No reconciliation requested for this company.'));
          continue;
        }
        const unused=rows.filter(([k])=>review[role][k].status==='optional').length;
        const box=disclosure(role,label+' · '+cited+' of '+(rows.length-unused)+' cited'+(unused?' · '+unused+' optional unused':''));
        const list=make('ul','tour-doc-list');
        for(const [key,title] of rows){
          const li=make('li'),item=review[role][key];
          li.append(make('strong','',title));
          if(item.status==='cited'){
            li.append(make('span','tour-feed-state',item.fingerprint?'Passage matched locally':role==='analyst'&&fields.source_check==='checked'?'Checked against public source':'Source cited'));
            sourceLine(li,item);
          }else li.append(make('span','tour-doc-gap',missing[item.status]));
          list.append(li);
        }
        box.append(list);
      }
    }
    const links=documentLinks(fields.issuer).filter(([,url])=>!fields.source_retrieval?.files.some(f=>f.url===url));
    if(links.length){
      const box=disclosure('lookup','Find the original documents');
      const note=fields.issuer==='INTU'
        ? 'Intuit’s Q4 FY2026 and Q1 FY2027 scripts end before analysts ask questions. Check the exchanges in the separate call records.'
        : 'Look under quarterly results, events and investor presentations for the original materials.';
      box.append(make('p','meta',note+' These links are for your own checks. They do not change the review above.'));
      const list=make('ul','tour-doc-list');
      for(const [title,url] of links){
        const li=make('li');li.append(external(title+' ↗',url));list.append(li);
      }
      box.append(list);
    }
    if(archive?.length){
      const box=disclosure('archive','Archived case sources · '+archive.length);
      box.append(make('p','meta','These links come from the signed case and financial models. They are separate from the retrieval and review records.'));
      const list=make('ol','tour-doc-list');
      for(const item of archive){
        const li=make('li');li.append(make('strong','',item.title));sourceLine(li,item);list.append(li);
      }
      box.append(list);
    }
    host.append(section);
  }
  function researchTour(inspect){
    const root=el('agent-tour');
    if(!root||!data.fund)return;
    const pool=[...new Set([...Object.keys(data.fund.cases),...Object.keys(data.fund.coverage?.picks||{})])].sort();
    const log=data.reviewLoop||{},counts=log.receipt||{};
    const current=pool.length===log.screened?.length&&pool.every(t=>log.screened.includes(t));
    if(inspect)Object.assign(tourState,{ticker:inspect,stage:0});
    const picker=make('select'),bar=make('div','tour-bar'),label=make('label','','Follow a company');
    picker.id='tour-company';label.setAttribute('for',picker.id);
    if(!pool.includes(tourState.ticker))tourState.ticker=pool[0];
    for(const t of pool){
      const base=data.fund.cases[t],name=base?.name||recommendations()[t]?.name||data.outlooks.names[t]?.name||t;
      picker.append(new Option((base?.symbol||t)+' · '+name,t));
    }
    picker.value=tourState.ticker;
    const banner=make('div','links');
    banner.append(make('strong',intake.complete?'health-label':'health-label issue',intake.label+' · '+stamp(data.asOf)+' Toronto'),
      make('span','',intake.summary),anchor('See source coverage →','#sources'));
    bar.append(label,picker);
    if(!current)bar.append(make('span','meta','Earlier review roster'));
    const rail=make('div','tour-rail'),body=make('section','tour-body');
    rail.setAttribute('role','group');rail.setAttribute('aria-label','Select a research step');
    body.setAttribute('aria-live','polite');
    const stages=[
      ['Collect','Document review',(log.new||[]).length+' new links'],
      ['Analyst','Operating view',counts.analyst+' responses'],
      ['Challenger','Opposing case',counts.challenger+' challenges'],
      ['Reconcile','Compare evidence',counts.reconcile+' cases'],
      ['Verify','Independent check',counts.verify+' items checked'],
      ['Publish','Review history',log.verified+' notes added']
    ];
    const buttons=stages.map(([title,caption,total],i)=>{
      const b=make('button','tour-step');b.type='button';
      b.setAttribute('aria-controls','tour-inspector');
      b.append(make('span','tour-number','0'+(i+1)),make('strong','',title),make('span','',intake.complete?total:caption));
      b.onclick=()=>{tourState.stage=i;draw();};rail.append(b);return b;
    });
    body.id='tour-inspector';
    const controls=make('div','tour-actions'),back=make('button','','← Back'),forward=make('button','tour-next'),counter=make('span','meta');
    back.type=forward.type='button';
    back.onclick=()=>{if(tourState.stage>0)tourState.stage--;draw();};
    forward.onclick=()=>{tourState.stage=(tourState.stage+1)%stages.length;draw();};
    controls.append(back,counter,forward);
    function draw(){
      const i=tourState.stage,{t,symbol,name,groups,prior,record:r,note:n,url,prediction,test}=tourIssuer(tourState.ticker);
      const inputs=collectionInputs(data,t,symbol),{key,lead,fields:collection}=inputs;
      const counts=collection.report_counts;
      const status=key?[log.open?.[key]?'Open review':'',log.pending?.includes(key)?'Pending check':'',log.gaps?.includes(key)?'Evidence gap':''].filter(Boolean):[];
      const reviewed=!!log.materials?.rows?.[key]?.reconcile;
      const why=lead?lead.reasons.join(' · '):reviewed?'Reconciliation recorded':key?'No reconciliation requested':'Issuer absent from the published screen';
      const summary=counts.retained?counts.retained+' feed '+(counts.retained===1?'match':'matches')+' · '+counts.new+' new to this collection':collection.report_status;
      const selected=key&&counts.selected===undefined?why:key?counts.selected+' selected for review · '+inputs.filings.length+' filing '+(inputs.filings.length===1?'lead':'leads'):collection.screen_status;
      const retrieval=i===0?retrievalRecord(data.retrieval,t):undefined;
      const review=i===0?documentReview(log.materials,t):undefined;
      const check=log.materials?.version===3?log.materials.checks?.[t]:undefined;
      const reviewedAt=log.reviewed||log.asOf;
      const disputed=r.challenge||(typeof r.counterGap==='string'?r.counterGap:'')||'No independent counterexample is attached to this public case.';
      const sourceTitle=r.date?'Starting evidence · '+stamp(r.date):'Original research';
      const pub=n?.sources?.[0];
      const steps=[
        ['What evidence is ready for review?',
          'Collector and document reader','Company filings, earnings calls, investor materials, rival and customer sources. News feeds help locate changes.',
          'Start with the annual report, two quarterly reports, investor deck and capital allocation. Check the case against a competitor and an independent customer. Look for both calls. A reviewer can check a management answer directly in a recording using the timestamp.',
          'A second reviewer checks all seven required categories and any cited Q&A. A transcript is optional. An unheard answer cannot support a claim.',
          'A missing required source blocks a new thesis. Older reviews retain the checks used on their original date.',
          reviewedAt?'Research review · '+stamp(reviewedAt)+' Toronto':'Research review',name+' · '+groups.join(' + '),summary+' · '+selected,
          {symbol,issuer:t,universe:groups,feed_as_of:data.asOf,...collection},'Source log','#sources'],
        ['What will the customer do next?',
          'Analyst · High','Issuer identity and a checked document index. The analyst reads product descriptions, risks, contracts and evidence of customer use.',
          'Identify the buyer, budget, alternatives and recurring need. Predict one observable choice and name an early warning.',
          'A directional claim, evidence locators, confidence, time horizon and a dated test. Gaps get a second search.',
          'No prior ratings, models, prices, financial results or earlier conclusions.',
          'Published operating claim',prediction||'No separate operating claim published.',r.clue||r.driver||'See the original case for its assumptions.',
          {case:symbol,source_date:r.date,operating_prediction:prediction,confidence:r.confidence,test_by:r.due},sourceTitle,url],
        ['What else could explain the same observation?',
          'Challenger · High','A separate worker receives identity and the directional claim. It searches for rivals, customer complaints, lower usage, substitution and switching.',
          'Test the weakest premise in either direction. Distinguish a direct counterexample from a comparison with another business.',
          'A sourced objection or an explicit evidence gap. Both can coexist with an unchanged decision.',
          'The first worker’s reasoning, confidence, numbers and prior rating stay out of this handoff.',
          'Published counterexample',disputed,r.indirect?'This is an indirect comparison.':'A plausible alternative is a reason to check the evidence again.',
          {case:symbol,counterpoint:disputed,source_date:r.counterDate,comparison:r.indirect?'indirect':undefined},'Counterpoint · '+stamp(r.counterDate),r.counterUrl],
        ['Does the evidence change the original case?',
          'Reconciler · High','Selected cases bring together both operating views, original tests, prior decisions, valuation work, pending checks and matched reports.',
          'Compare the same period, units and currency. Estimate incremental volume, substitution, reinvestment and the cash the owner keeps.',
          'Propose a note, affirm no change or keep the case pending. A new lead from either worker can enter here.',
          'A price crossing only requests review. Earlier facts cannot count as a successful forecast.',
          'Original test',test||'No separate test published.',why,
          {case:symbol,review_reasons:lead?.reasons||[why],prior_call:prior.decision,call_date:prior.asOf,original_test:test,check_by:r.due},'Open the case','#review-'+t],
        ['Can a fresh reviewer reproduce the claim?',
          'Verifier · Persistent','Each proposed note comes with its original test, open issue and issuer evidence. A separate check handles any proposed exchange close.',
          'Reopen primary documents, verify dates and arithmetic, and reject a mismatch. A disputed note gets one repair attempt and a fresh check.',
          'A supported note may enter the log. An unresolved claim stays out. A failed model or release check stops publication.',
          'Document checks, note reviews and price checks have separate purposes. The total is a count of checks, not approved claims.',
          n?'Last published assessment · '+stamp(n.reviewed):'Verification status',n?.finding||'No verified business note since the reset for this issuer.',
          n?n.judgment+' · '+n.effect:'The public record does not identify a private rejection or its reason.',
          {case:symbol,latest_public_note:n?.judgment,note_status:n?undefined:'No verified business note since the reset',event:n?.event,publication:n?.publication,first_seen:n?.firstSeen,reviewed:n?.reviewed,sources:n?.sources},pub?'Check primary evidence':'See coverage',pub||'#sources'],
        ['What carries into the next edition?',
          'Local checks → GitHub Pages','The publisher checks the finished snapshot, report history and public review log. Private working files stay outside the release.',
          'Run the tests and rebuild the same data from the three files. Check the Git parent, publish together and compare the live data with the checked copy.',
          'Only collections with complete feeds, filing coverage and verified issuer evidence enter completed history. Outstanding reviews carry forward.',
          'The website deploys a checked result. It does not launch another collection.',
          'Retained decision',prior.decision+' · '+stamp(prior.asOf),n?.next||test||'No additional dated business test is published.',
          {case:symbol,decision:prior.decision,decision_date:prior.asOf,check_by:n?.due||r.due,coverage:key?(status.length?status:['Screened with no open flags']):[collection.screen_status],documents:['snapshot.json','reports.json','review_log.json']},'See the published case','#review-'+t]
      ];
      const [question,role,input,task,output,limit,tag,example,detail,fields,link,href]=steps[i];
      buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
      const main=make('div','tour-main'),aside=make('aside','tour-example');
      if(retrieval)showRetrieval(main,t,name,retrieval,log.asOf||data.asOf,check,review);
      const method=retrieval?make('details','tour-fields'):main;
      if(retrieval){
        method.append(make('summary','','How the source check works'));
        main.append(method);
      }
      method.append(make('p','eyebrow',role),make('h2','',question));
      for(const [key,value] of [['Input',input],['Work',task],['Output',output]]){
        const row=make('div','tour-pair');row.append(make('strong','',key),make('span','',value));method.append(row);
      }
      method.append(make('p','tour-rule',limit));
      aside.append(make('p','eyebrow',symbol+(i===0?' · Recorded evidence':' · Public example')),make('h3','',tag),make('p','tour-sample',example),make('p','',detail));
      const evidence=intake.issuers.get(key);
      if(i===0&&evidence){
        aside.append(make('p','meta',evidence.cited+' of '+evidence.required+' references cited across roles · '+evidence.withheld+' withheld.'));
        if(evidence.missing.length)aside.append(make('p','tour-rule','Missing or invalid at this review · '+evidence.missing.join(' · ')));
        else if(!evidence.checked&&!retrieval)aside.append(make('p','tour-rule','Independent source verification is outstanding.'));
        if(retrieval&&retrieval.asOf>(log.asOf||data.asOf))aside.append(make('p','meta','Later retrievals leave these role citations and the signed decision unchanged.'));
      }
      if(i===0&&lead?.reasons?.length)aside.append(make('p','meta','Review reason · '+why));
      if(i===5&&status.length)aside.append(make('p','tour-rule','Issuer status · '+status.join(' · ')));
      if(href)aside.append(href.startsWith('#')?anchor(link+' →',href):external(link+' ↗',href));
      const more=make('details','tour-fields tour-public');
      more.append(make('summary','','Inspect public fields'));
      if(i===0){
        if(retrieval)fields.source_retrieval=retrieval;
        if(reviewedAt)fields.reviewed_at=reviewedAt;
        fields.document_review=review;
        if(check)fields.source_check=check;
        const archive=archivedMaterials(t,symbol,r,n);
        if(archive.length)fields.archived_materials=archive;
        const raw=make('details','tour-doc-json');
        raw.open=!!body.querySelector('.tour-doc-json')?.open;
        raw.append(make('summary','','Public fields as JSON'),make('pre','',JSON.stringify(fields,null,2)));
        more.append(raw);
        inspectDocuments(more,fields,body,lead);
        inspectCollection(more,inputs);
      }else more.append(make('pre','',JSON.stringify(fields,null,2)));
      more.open=!!body.querySelector('.tour-public')?.open||!!(inspect&&i===0&&t===inspect);
      aside.append(more);
      body.replaceChildren(main,aside);
      counter.textContent='Step '+(i+1)+' of '+steps.length;
      back.disabled=i===0;forward.textContent=i===5?'Start again ↺':'Next · '+stages[i+1][0]+' →';
    }
    picker.onchange=()=>{
      tourState.ticker=picker.value;
      if(inspect)window.history.replaceState(null,'','#evidence-'+tourState.ticker);
      draw();
    };
    const outcomes=[
      ['Verified change','Verify → Record → Revisit','A supported change gets a dated note and next test. Only a later result matching the original condition can settle it. The next collection compares against this record.'],
      ['Missing evidence','Search again → Keep pending','The worker tries another issuer or regulator archive. If critical evidence is still missing, the gap remains visible. No new business result is inferred.'],
      ['Rejected claim','Verify → Repair once → Verify again','A reconciler receives the failed check. An independent verifier checks the repaired proposal. If the evidence still falls short, the claim stays out of the public notes.'],
      ['Price only','Check listing → Verify close → Review price','A verified regular close can trigger a price review. The original business prediction stays open and a price move cannot reset the target.'],
      ['New rating','Named and blind valuations → Independent reconciliation','This is a separate decision process. A masked reviewer checks for recognition. A reviewer then reconciles both estimates against primary evidence. The daily evidence loop preserves the existing call.']
    ];
    const options=el('outcome-choices'),route=el('tour-route');
    const variants=outcomes.map(([label,path,description],i)=>{
      const b=make('button','',label);b.type='button';b.setAttribute('aria-controls','tour-route');
      b.onclick=()=>{variants.forEach((button,j)=>button.setAttribute('aria-pressed',String(i===j)));
        route.replaceChildren(make('b','',path),make('br'),document.createTextNode(description));};
      return b;
    });
    options.replaceChildren(make('strong','','What if the evidence changes?'),...variants);
    variants[0].onclick();
    root.replaceChildren(bar,rail,body,controls,banner);
    draw();
  }
  function beliefUpdates(){
    const host=el('belief-updates');
    if(!host)return;
    host.replaceChildren();
    const tests=reviewRows().filter(r=>r.action!=='Price check'&&r.judgment!=='Context'&&r.original?.prediction&&
      r.event>r.original.date&&r.publication>r.original.date&&r.sources?.length)
      .sort((a,b)=>b.reviewed.localeCompare(a.reviewed));
    const seen=new Set();
    for(const r of tests){
      if(seen.has(r.ticker))continue;
      seen.add(r.ticker);
      const card=make('article');
      const meaning={Supports:'More confidence',Challenges:'Less confidence',Resolves:'Test settled'};
      card.append(make('div','meta',stamp(r.reviewed)+' Toronto · '+meaning[r.judgment]),
        make('h3','',r.ticker+' · '+r.original.prediction),make('p','',r.finding),make('p','',r.effect),
        make('p','',r.counter),make('p','','Next check · '+stamp(r.due)+' · '+r.next),
        anchor('Read the case →','#review-'+r.ticker),listLinks(r.sources.map((url,i)=>({label:'Evidence '+(i+1)+' · '+stamp(r.publication),url}))));
      host.append(card);
      if(seen.size===3)break;
    }
    if(!seen.size)host.append(make('p','','As of '+stamp(data.asOf)+' Toronto, no later verified result has changed these starting assumptions. Earlier disclosures stay with the company cases.'));
  }
  function longBreakdown(reading){
    const longs=Object.keys(reading.picks).filter(t=>reading.picks[t].side==='Long').map(decisionAt);
    const count=k=>longs.filter(r=>r.decision===k).length;
    const byRisk=k=>longs.filter(r=>r.decision==='Watch'&&r.wait===k).length;
    const box=make('details','f-breakdown');
    box.append(make('summary','','Why these calls? '+longs.length+' longs · '+callOrder.map(k=>count(k)+' '+k).join(' · ')),
      make('p','','Of the Watches, '+byRisk('Price')+' depend on price alone, '+byRisk('Proof')+' on the business alone and '+byRisk('Both')+' on both. Short ideas and companies to study are excluded.'),
      make('p','','December 25, 2026 · Proximus and Auto Trader looked inexpensive under both earnings estimates. Network spending could absorb the first company’s profits. Smaller dealers cutting listings could erase the second company’s pricing gains. Fermi has a different risk. A possible tenant can still walk away before committing capital.'),
      make('p','','Use Priority review to find open reviews, due tests and selected exceptions worth revisiting. Priority never changes the rating.'));
    const links=make('div','f-row');
    for(const [label,t] of [['Proximus','PROX.BR'],['Auto Trader','AUTO.L'],['Fermi','FRMI']])links.append(anchor(label+' →','#review-'+t));
    links.append(anchor('How this changed my thinking →','#philosophy'));box.append(links);return box;
  }
  function targetReturn(x){
    if(!x.band||x.low==null||x.high==null)return null;
    const tone=x.low>0?'positive':x.high<0?'negative':'mixed';
    const result=make('strong','f-return '+tone,fp(x.low)+' to '+fp(x.high));
    result.setAttribute('aria-label','Price return to the 12-month target range, '+result.textContent);
    return result;
  }
  function marketRead(x){
    const area=make('div','f-market'),left=make('div','f-terms');
    const change=targetReturn(x);
    left.append(make('span','eyebrow','12-month target · '+(x.prior.asOf?stamp(x.prior.asOf):'No issued rating')),
      make('strong','f-price-target',caseRange(x)));
    if(change)left.append(change,make('span','meta','Price return · '+caseQuote(x)));
    else left.append(make('span','meta',x.band?'Close unavailable':'No percentage without a signed range.'));
    if(x.prior.alert)left.append(make('span','meta','Reconsider at '+x.cost(x.prior.alert)+' · Review only'));
    if(x.band&&x.low!=null){
      const scenario=panel('Try a different entry price');
      const label=make('label','f-entry',x.tw?'Entry price in TWD':'Entry price in USD');
      const field=make('input');
      field.inputMode='decimal';field.type='text';field.autocomplete='off';field.placeholder='Your price';
      const output=make('output','f-scenario','');
      output.setAttribute('aria-live','polite');
      field.oninput=()=>{
        const raw=field.value.trim();
        const p=/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,6})?$/.test(raw)?Number(raw.replace(/,/g,'')):0;
        output.textContent=!raw?'':p>0&&p<1e9?'At your price · '+fp(x.band[0]/p-1)+' to '+fp(x.band[1]/p-1):'Enter a positive price.';
      };
      label.append(field);
      scenario.append(label,output,make('span','meta','Only in this tab. This scenario leaves ratings and targets unchanged.'));
      left.append(scenario);
    }
    area.append(left);
    const widget=quotePanel(x.symbol);
    if(widget)area.append(widget);
    return area;
  }
  function caseCard(x,opened=false){
    if(x.extra)return coverageCard(x,opened);
    const {r,call}=x;
    const card=make('details','f-card'),head=make('summary','f-head');
    const name=make('div','f-name'),story=make('div','f-story'),value=make('div','f-val');
    const first=make('div','f-identity');
    first.append(decisionPill(call),make('strong','',r.symbol));
    name.append(first,make('span','f-company',r.name+(r.short?' · '+r.short:'')));
    if(pickFor(x.t))name.append(make('span','meta','TechFlow · '+pickFor(x.t).side));
    if(x.prior.asOf)name.append(make('span','meta',stamp(x.prior.asOf)));
    story.append(make('strong','',viewHeadline(x.t,r.claim)),make('span','meta',guidanceCases[x.t]?.metric||r.exposure+' · Original test by '+stamp(r.due)+' · '+r.confidence+' confidence'));
    riskTag(x,name,story);
    caseReviewLine(story,x);
    const warnings=[r.review!=='verified'?'Evidence limited':'',!r.date||Date.parse(data.asOf.slice(0,10))-Date.parse(r.date)>90*86400000?'Older starting evidence':'',x.flag.startsWith('Profit')||x.flag==='Thesis challenged'?x.flag:''].filter(Boolean);
    if(warnings.length)story.append(make('span','f-limit',warnings.join(' · ')));
    const ret=targetReturn(x);
    if(ret)value.append(ret);
    value.append(make('span','f-band',x.band?'12 mo · '+caseRange(x):'Target range withheld'));
    const check=data.fund.crosschecks?.[x.t];
    if(x.band&&check){
      const short=check.scenarios?'Cash test · '+x.cost(check.scenarios[1].value)+' middle scenario':check.method;
      value.append(make('span',check.scenarios?'f-limit':'meta',(r.model.metric||'Model')+'  /  '+short));
    }
    if(ret)value.append(make('span','meta',caseQuote(x)));
    else value.append(make('span','meta',x.band?'Close unavailable':'Return unavailable'));
    const plus=make('span','f-chevron','+');
    plus.setAttribute('aria-hidden','true');
    head.append(name,story,value,plus);
    card.append(head);
    const expand=()=>{
      if(card.open&&card.childElementCount===1)card.append(caseStory(x));
      else if(!card.open&&card.childElementCount>1)card.lastElementChild.remove();
    };
    card.addEventListener('toggle',expand);
    if(opened){card.open=true;expand();}
    return card;
  }
  const recommendations=()=>data.fund?.coverage?.rows||{};
  const pickFor=t=>data.fund?.coverage?.picks?.[t];
  const decisionAt=t=>recommendations()[t]||data.decisions[t]||data.outlooks.taiwan50.decisions[
    ({TSM:'2330',ASX:'3711'})[t]||t.replace(/\.TW$/,'')];
  const opinionAt=t=>recommendations()[t]?.why||data.fund.coverage.priorNotes[t]||
    data.fund.cases[t]?.claim||decisionAt(t)?.next;
  function coverageCase(t){
    const prior=decisionAt(t),pick=pickFor(t),review=recommendations()[t],old=data.outlooks.names[t];
    const exposure=pick?.theme||data.fund.cases[t]?.exposure||ideaRows().find(i=>i.symbols.includes(t))?.group||'Industry research';
    const r={symbol:t,name:review?.name||old.name,exposure,claim:review?.claim||old.angle,due:review?.due||''};
    const updates=reviewRows().filter(y=>y.ticker===t&&y.reviewed.slice(0,10)>=prior.asOf);
    const settled=updates.find(y=>y.judgment==='Resolves'&&y.original?.prediction===r.claim&&y.original?.date===prior.asOf);
    const score=settled?.effect.split('.')[0]||'Open';
    return {t,symbol:t,r,prior,call:prior.decision,extra:true,score,tw:false,flag:'',updates,
      due:!!r.due&&score==='Open'&&r.due<=isoDay.format(new Date()),
      text:[t,r.name,r.claim,opinionAt(t),exposure,review?.driver].join(' ').toLowerCase()};
  }
  function valuationReview(r){
    const section=make('div','f-box');
    section.append(make('h3','','What the business could support'),make('p','meta',
      r.period+' · '+r.metric+' · '+r.currency+' per share · 12-month sensitivities'));
    const base=note('Starting point',r.evidence);
    const links=make('div','f-row');
    links.append(external('Company evidence · '+stamp(r.date),r.source));
    if(r.source2)links.append(external('Additional evidence · '+stamp(r.date2),r.source2));
    base.append(links);section.append(base);
    if(r.change){
      const change=note('What changed',r.change);
      change.append(external('Disclosure · '+stamp(r.changeDate),r.changeUrl));section.append(change);
    }
    const pair=make('div','f-pair');
    for(const [label,v] of [['Company case',r],['Blind check',r.blind]]){
      const f=x=>Number(x.toFixed(3)).toLocaleString('en-US',{maximumFractionDigits:3});
      const formula=f(r.base)+' × '+f(1+v.growth)+' × '+v.multiple+(r.claims?' − '+f(r.claims)+' net claims':'');
      const box=note(label+' · '+money(v.value,r.currency),v.reason||r.rationale);
      box.append(make('p','meta',formula+(r.claims&&v.value===0?' · equity floored at zero':'')));
      pair.append(box);
    }
    section.append(pair,make('p','meta','Two judgments on the same financial base. The second used a masked profile. Neither is a signed target. No target return is shown.'));
    if(r.referenceUrl)section.append(external('Market reference · '+stamp(r.referenceDate)+' · link may roll forward',r.referenceUrl));
    else section.append(make('p','meta','No matching close verified. No price signal.'));
    if(['MANU','01810.HK','02577.HK'].includes(r.ticker))section.append(make('p','meta','Models use reporting currency. The listing trades in '+(r.ticker==='MANU'?'USD':'HKD')+'.'));
    return section;
  }
  function coverageCard(x,opened=false){
    const {t,r,call,prior}=x,review=recommendations()[t],pick=pickFor(t);
    const card=make('details','f-card coverage-card'),head=make('summary','f-head');
    const name=make('div','f-name'),id=make('div','f-identity'),story=make('div','f-story'),value=make('div','f-val');
    id.append(badge(call),make('strong','',t));name.append(id,make('span','f-company',r.name),make('span','meta',stamp(prior.asOf)));
    story.append(make('strong','',viewHeadline(t,opinionAt(t))),make('span','meta',r.exposure+(review?' · Original test by '+stamp(review.due)+' · '+review.confidence+' confidence':' · 12-month view')));
    riskTag(x,name,story);
    caseReviewLine(story,x);
    if(pick)value.append(make('span','meta','TechFlow · '+pick.side));

    value.append(make('span','meta',prior.band?'Original range · '+prior.band.map(v=>money(v,prior.currency)).join(' – '):'Target range withheld'));
    head.append(name,story,value,make('span','f-chevron','+'));card.append(head);
    function expand(){
      if(!card.open||card.childElementCount!==1)return;
      const body=make('div','f-body dossier');
      attachCaseReview(body,t);
      body.append(variantPanel(t,prior),note('Why '+call+' · '+stamp(prior.asOf),opinionAt(t)));
      if(review){
        body.append(note('Original operating test',review.claim),note('Why customers might act',review.driver));
        const pair=make('div','f-pair'),counter=note('What could prove me wrong',review.challenge);
        counter.append(external('Counterpoint · '+stamp(review.counterDate),review.counterUrl));
        pair.append(counter,note('Check by '+stamp(review.due),review.test));body.append(pair);
        if(data.fund.cases[t]){
          const original=data.fund.cases[t];
          body.append(panel('Earlier operating test · '+stamp(data.fund.date),note(original.claim,original.test)));
        }
        body.append(valuationReview(review));
      }else{
        const old=data.outlooks.names[t];
        body.append(note('Operating case',old.view),external(old.label,old.url),note('What would change the call',prior.next));
        const c=directoryByTicker.get(t);
        if(c)body.append(panel('Original review and valuation',companyCard(c)));
      }
      for(const u of x.updates)body.append(bookUpdate(u));
      const links=studyLinks(t);if(links)body.append(links);
      const quote=quotePanel(t);if(quote)body.append(quote);
      body.append(anchor('Link to this case ↗','#review-'+t));card.append(body);
    }
    card.addEventListener('toggle',expand);
    if(opened){card.open=true;expand();}
    return card;
  }
  // Outlook subjects and Scout comparisons are editorial context, never roster additions.
  const reportsByKey={
    goldman:{i:1,label:'Goldman Sachs',title:'Who can pay for the next server order?',
      thesis:'Goldman shows roughly $800 billion in 2026 capital spending and $1.2 trillion in 2027 for five cloud companies, using consensus estimates. I expect collections and financing terms to separate their returns before the servers themselves do.',
      check:'In the next two quarters compare billed usage and operating cash with capital spending, leases and customer advances. If paid usage catches up without new financing, my preference for businesses that fund their own growth weakens.',
      attribution:'The seven companies appear in the coverage. A chart label is not an investment recommendation.',
      groups:[['Cloud buyers','Chart subject',['AMZN','META','GOOGL','MSFT','ORCL']],['Funding and equipment','Chart subject',['CRWV','NVDA']],['Chip orders','Scout comparison',['AVGO','MRVL']],['Oil supply and hiring','Scout comparison',['FANG','PAYX','ADP']]],
      links:[0,1],extra:['Original capex chart · p. 31','https://www.goldmansachs.com/pdfs/insights/goldman-sachs-research/2026-three-themes-in-charts/TOM-2026-Summary-Redacted.pdf#page=31']},
    ubs:{i:2,label:'UBS',title:'A cheaper AI task can shrink the bill for software',
      thesis:'UBS separates rising investment from returns on that investment. My 2027 view is that software tied to completed payments and transactions can capture more of the productivity gain than tools sold by the seat. A company can renew and buy less.',
      check:'Compare transaction fees per customer, paid seats and account expansion with power costs and depreciation. If seat-based vendors increase spending per retained account without deeper discounts, the distinction matters less.',
      attribution:'The reviewed UBS pages describe a framework. These are Scout’s applications, with no stock recommendations attributed to UBS.',
      groups:[['Software and advertising','Scout comparison',['INTU','ADBE','WDAY','GOOGL','META','AMZN']],['Power and hardware','Scout comparison',['CEG','AEP','CRWV','ORCL','AMD','NVDA']],['Labor and customer concentration','Scout comparison',['WMT','COST','SBUX','AVGO','MRVL']]],links:[0,1,2]},
    jefferies:{i:3,label:'Jefferies',title:'Packaging capacity and pricing can move in opposite directions',
      thesis:'The shared Jefferies summary models 70–75% use of advanced packaging capacity at $1.44 trillion of cloud spending in 2028 and full use at $2.10 trillion. These are scenarios from a secondary source. My view is that extra testing steps can still earn money when factories have spare assembly capacity.',
      check:'Compare shipments, package yields, test time and gross margin through 2028. More capacity without repeat customer orders weakens the thesis. If suppliers cut testing time per chip, even rising shipments may not help ASE.',
      attribution:'Three picks are identified in the shared summary. Other subjects and Scout comparisons are labeled separately. The complete proprietary report was unavailable.',
      groups:[['Names highlighted in the summary','Reported pick',['TSM','2454.TW','ASX']],['Customers, suppliers and rivals','Report subject',['INTC','GOOGL','NVDA']],['Other ways to test the thesis','Scout comparison',['AMAT','KLAC','LRCX','ASML','AVGO','MRVL']]],links:[0,1,2,5]},
    macro:{i:4,label:'Macro outlooks',title:'Does investment spread beyond construction?',
      thesis:'BlackRock sees roughly 2% US growth in 2027. Vanguard sees about 3%. I lean toward the lower path if new orders concentrate in a handful of server hubs. I would expect the difference to show up in freight and everyday factory orders before it reaches the annual GDP figure.',
      check:'My early test is a broad increase in fastener sales and merchandise carloads through mid-2027. If industrial customers outside data centers start reordering, I would move closer to Vanguard’s view.',
      attribution:'Oktay Kavrak compiled the directory. Scout selected the companies below to test the five highlighted outlooks. They are not picks attributed to the authors.',
      groups:[['Cloud demand and adoption','Scout comparison',['MSFT','AMZN','GOOGL','ORCL','DDOG']],['Breadth of the recovery','Scout comparison',['FAST','CSX']],['Shared investment risk','Scout comparison',['CRWV','MU','TSM','NVDA']]],links:[1,2,3,4,5]}
  };
  const cyberStudy={
    "date": "2026-12-25",
    "author": "Jaya Gupta",
    "articleDate": "2026-12-23",
    "article": "https://x.com/JayaGup10/status/2135850590294970526",
    "read": "https://www.techtwitter.com/articles/cyber-is-the-new-compute-2135850590294970526",
    "title": "Who gets paid when an AI agent acts?",
    "premise": "Gupta argues that cheaper verification lets companies delegate work they would otherwise pay a human to supervise. Scout selected these companies and funds independently.",
    "view": "I expect security budgets to follow the authority an agent gets. A bot that reads an invoice can make a mistake. A bot that pays it needs a spending limit, an owner and a way to undo errors. The second job can justify a separate purchase even if both bots cost the same to run.",
    "edge": "My first research priority is Okta for evidence of paid adoption. SailPoint has the clearest contract mechanism for charging more. Rubrik has the most interesting recovery product and the toughest valuation hurdle. I would give little credit for agents counted, prompts scanned or credits assigned at checkout.",
    "falsifier": "By the end of 2027 I expect mixed software environments to pay for independent access controls before most buyers pay separately for routine traffic checks. Medium confidence. I would reverse that ordering if Microsoft covers competing systems in production at no extra charge, or if gateway vendors disclose rising paid usage on renewal while identity vendors only report migrations.",
    "cases": {
      "OKTA": {
        "name": "Okta",
        "topic": "Access approvals",
        "risk": "Price + paid adoption",
        "claim": "By January 2028, I expect large employers to buy agent controls even when another vendor handles employee sign-in.",
        "confidence": "Medium",
        "why": "A bank can keep Microsoft for employee logins and still need one place to revoke a bot’s access across payroll, sales and cloud systems. The identity team can use its existing approval process. That gives Okta a way into a new account without replacing every login.",
        "clue": "In August management counted dozens of agent deals among thousands of transactions. On Dec 1 it described an expansion with a multimillion-dollar agent component and a win outside its own sign-in base. These selected wins show willingness to pay. They do not establish a typical order size.",
        "challenge": "Agent SSO comes with core sign-in. The paid package is licensed by user, so a hundred new agents for one person need not lift the bill. Microsoft is testing discovery across competing platforms. A single-cloud employer has little reason to buy twice.",
        "economics": "Existing-customer retention by contract value rose from 106% a year earlier and 107% in July to 109% in October. That still falls short of the original test above 110%. On an unchanged $100 of starting contracts, the next two points require $2 of net expansion. Hiring or other products could supply it. The $137m Permiso acquisition bought cloud detection capabilities.",
        "test": "By Jun 30, 2027 look for a second unrelated buyer paying for governance without Okta sign-in. By Jan 31, 2028 check retention above 110% without rising discounts or stock awards. If only bundled sign-in grows, withdraw the expansion case. No separate renewal rate was disclosed.",
        "links": [
          [
            "Aug 24 · included sign-in",
            "https://www.okta.com/newsroom/press-releases/okta-brings-first-class-identity-to-ai-agents-with-agent-sso/"
          ],
          [
            "Service terms §4.1",
            "https://www.okta.com/content/dam/okta---digital/en_us/legal/okta-service-specific-terms-11-05-2026.pdf"
          ],
          [
            "Aug 26 · call Q&A",
            "https://stockanalysis.com/stocks/okta/transcripts/682009-q2-2027/"
          ],
          [
            "Dec 1 · issuer call",
            "https://s205.q4cdn.com/566291348/files/content_files/Okta-Q3-FY27-Earnings-Call_Transcript.pdf"
          ],
          [
            "Issuer slides · Q3 FY27",
            "https://investor.okta.com/financials/quarterly-results/default.aspx"
          ],
          [
            "Michigan · campus rollout only",
            "https://its.umich.edu/projects/wolverine-identity-program/successes"
          ],
          [
            "Microsoft · preview",
            "https://learn.microsoft.com/en-ca/entra/agent-id/discovered-agents"
          ]
        ],
        "flow": [
          3165,
          999,
          24,
          476,
          895
        ],
        "filings": [
          [
            "FY26 annual report",
            "https://www.sec.gov/Archives/edgar/data/1660134/000166013426000020/okta-20260131.htm"
          ],
          [
            "Jul 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/1660134/000166013426000069/okta-20260731.htm"
          ],
          [
            "Oct 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/1660134/000166013426000087/okta-20261031.htm"
          ],
          [
            "Dec 1 results & guidance",
            "https://www.sec.gov/Archives/edgar/data/1660134/000166013426000086/okta-10312026_ex991.htm"
          ],
          [
            "Oct 2025 comparison",
            "https://www.sec.gov/Archives/edgar/data/1660134/000166013425000171/okta-20251031.htm"
          ]
        ]
      },
      "SAIL": {
        "name": "SailPoint",
        "topic": "Machine identities",
        "risk": "Migrations vs new spend",
        "claim": "I expect the first extra orders to come from permanent service accounts, while short-lived agents generate little additional spend through January 2028.",
        "confidence": "Medium on the mechanism, low on volume",
        "why": "An auditor needs to know who owns every credential that can move money. A bank can delete a forgotten account cheaply. It is harder to remove the accounts that keep payroll and settlement running. Once those identities exceed the suite allowance, buying more capacity can be safer than interrupting a live process.",
        "clue": "For qualifying orders starting Nov 11, agents, machine accounts and credentials can count separately. Short-lived session tokens are excluded. An initial discovery period and a chance to reduce usage defer the purchase decision. The first new subscriptions under those terms can reach review in February 2027. Renewals do not restart the clock.",
        "challenge": "An inventory exercise may shrink the bill. Administrators can retire unused access, move workloads to temporary tokens or resize at renewal. UCSF’s service-account work shows the operational need, without proving a separate purchase. Suite migrations can also make AI sales look larger.",
        "economics": "Oct 31 annual recurring revenue was $1.30bn including over $120m attributed to AI. The period ended before the new terms. A $100 renewal reclassified at $130 adds only $30. Management also reported over 30% SaaS growth excluding converted recurring revenue. The missing piece is what extra machine identities contributed. Net retention slipped to 113% from 114% a year earlier. Prior cash flow included IPO costs. Neither cash improvement nor the AI label settles the migration question.",
        "test": "By Jun 30, 2027 look for a customer choosing extra paid capacity over cleanup. By Jan 31, 2028 test for a disclosed expansion excluding migrations and currency changes. Repeated renewals inside the included allowance would weaken the case. No observed pack price or customer overage is assumed.",
        "links": [
          [
            "Nov 11 · usage limits and true-up",
            "https://documentation.sailpoint.com/main_landing_page/customer_agreements.html"
          ],
          [
            "Included allowances",
            "https://www.sailpoint.com/suites"
          ],
          [
            "Sep 9 · Q&A",
            "https://stockanalysis.com/stocks/sail/transcripts/688248-q2-2027/"
          ],
          [
            "Dec 8 · Q&A",
            "https://stockanalysis.com/stocks/sail/transcripts/748017-q3-2027/"
          ],
          [
            "Dec 8 · results deck",
            "https://investor.sailpoint.com/static-files/804c1d0a-ed36-4002-9ad0-051aac251a68"
          ],
          [
            "UCSF · phased adoption",
            "https://it.ucsf.edu/identity-and-access-management-iam-modernization/iam-frequently-asked-questions"
          ],
          [
            "Microsoft · alternative",
            "https://learn.microsoft.com/en-us/entra/workload-id/workload-identities-faqs"
          ],
          [
            "Dec 8 · CFO on conversions",
            "https://www.fool.com/earnings/call-transcripts/2026/12/08/sailpoint-sail-q3-2027-earnings-call-transcript/"
          ]
        ],
        "flow": [
          1212.156,
          200.87,
          26.689,
          259.051,
          6.112
        ],
        "filings": [
          [
            "FY26 annual report",
            "https://www.sec.gov/Archives/edgar/data/2030781/000203078126000003/sail-20260131.htm"
          ],
          [
            "Jul 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/2030781/000203078126000021/sail-20260731.htm"
          ],
          [
            "Oct 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/2030781/000203078126000023/sail-20261031.htm"
          ],
          [
            "Dec 8 results & guidance",
            "https://www.sec.gov/Archives/edgar/data/2030781/000162828026077803/sailpointinc-20261031x991x.htm"
          ],
          [
            "Oct 2025 comparison",
            "https://www.sec.gov/Archives/edgar/data/2030781/000203078125000051/sail-20251031.htm"
          ]
        ]
      },
      "PANW": {
        "name": "Palo Alto Networks",
        "topic": "Network enforcement",
        "risk": "Credit use + margins",
        "claim": "Through July 2027, I expect existing customers to activate AI protection faster than they increase total security spending.",
        "confidence": "Medium",
        "why": "A security chief can route an agent’s actions through an existing firewall policy and connect them to privileged access controls acquired with CyberArk. That saves a procurement cycle. It also lets a buyer redirect money already committed to the vendor.",
        "clue": "Prisma AIRS rose from about $120m of annual recurring revenue and over 800 customers in July to about $170m and over 1,100 in October. Both decks count credits assigned on booked quotes. Buyers can spend those credits on other eligible firewall services. Even repeat use could displace a different firewall product.",
        "challenge": "A buyer that uses up credits faster may renew early at a higher total price. A common identity and network policy could displace a rival outright. Placer County’s approved Prisma Access contract shows a distribution channel only. The separate SaaS Agent Security feature is already included in some licenses.",
        "economics": "Oct 31 Network & AI Security revenue grew 20% to $2.28bn. Subscription and support gross margin fell to 68.5% from 73.1%, partly from acquired intangible amortization and cloud costs. Growth cleared 18% in the baseline. Margin missed 70%. The $50m allocation increase is just 0.5% of $9.73bn in next-generation security recurring revenue, even before substitution.",
        "test": "By May 31, 2027 seek actual use and bigger renewed budgets for the same customers. By Jul 31 compare segment growth and gross margin together. If both recover with higher total spend, the credit substitution concern weakens. A larger quoted allocation alone leaves it open.",
        "links": [
          [
            "Sep 1 · p9 and footnotes",
            "https://investors.paloaltonetworks.com/static-files/8864c425-7c5d-4471-85c9-cdbf9072cfe5"
          ],
          [
            "Nov 18 · p12 and footnotes",
            "https://investors.paloaltonetworks.com/static-files/633a3ac1-9b2a-4ab6-b12e-ae2ad9e74006"
          ],
          [
            "Sep 1 · Q&A",
            "https://www.fool.com/earnings/call-transcripts/2026/09/08/palo-alto-networks-panw-q4-2026-earnings-call-transcript/"
          ],
          [
            "Nov 18 · Q&A",
            "https://www.fool.com/earnings/call-transcripts/2026/11/19/palo-alto-panw-q1-2027-earnings-call-transcript/"
          ],
          [
            "SaaS licenses",
            "https://docs.paloaltonetworks.com/saas-agent-security/activation-and-onboarding/saas-agent-security-licenses"
          ],
          [
            "Feb 17 · Placer County item 5A",
            "https://www.placer.ca.gov/DocumentCenter/View/102885/2026-021726-FINAL-Summary"
          ],
          [
            "CyberArk completion",
            "https://investors.paloaltonetworks.com/news-releases/news-release-details/palo-alto-networks-completes-acquisition-cyberark-secure--ai-era"
          ]
        ],
        "flow": [
          12451,
          4711,
          443,
          2000,
          3690
        ],
        "filings": [
          [
            "FY26 annual report",
            "https://www.sec.gov/Archives/edgar/data/1327567/000132756726000023/panw-20260731.htm"
          ],
          [
            "Jul 2026 results",
            "https://www.sec.gov/Archives/edgar/data/1327567/000132756726000019/ex991q426earningsrelease.htm"
          ],
          [
            "Oct 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/1327567/000132756726000033/panw-20261031.htm"
          ],
          [
            "Nov 18 results & guidance",
            "https://www.sec.gov/Archives/edgar/data/1327567/000132756726000030/ex991q127earningsrelease.htm"
          ],
          [
            "Oct 2025 comparison",
            "https://www.sec.gov/Archives/edgar/data/1327567/000132756725000035/panw-20251031.htm"
          ]
        ]
      },
      "NTSK": {
        "name": "Netskope",
        "topic": "Actions and data",
        "risk": "Trial conversion + equipment",
        "claim": "By January 2028 I expect more trials than paid expansions as buyers confine expensive checks to sensitive workflows.",
        "confidence": "Medium on adoption, low on conversion",
        "why": "A legal team might let an agent summarize documents but require a check before it sends client records outside the firm. Netskope already sees web traffic, so a security team can start a trial quickly. Production use needs a second decision about how many checks to pay for.",
        "clue": "Management said about one fifth of its top 100 deals included Skylight. One customer added five products including Agent Action Control. That supports some paid adoption, but the selected sample cannot tell us the price of that one module. Existing network controls are available, while the Dec 9 release distinguished available endpoint discovery from action controls in private preview. A local demo cannot establish renewal demand.",
        "challenge": "Monthly packs can run out. A business that depends on uninterrupted checks may buy a larger allowance. But a buyer can limit coverage or switch to Zscaler. LACERA described moving away from Netskope in 2025, an example of switching in the broader market only.",
        "economics": "Net retention held at 114% from July to October, down from 118% a year earlier. Nine-month free cash flow was −$61.9m despite a positive $25.1m quarter. Around 2% for the year on $900m of revenue requires roughly $80m in Q4 versus $4m a year ago. Billing timing matters. Collection alone cannot prove a new module sold.",
        "test": "Use the Jan 31, 2027 year-end cash statement to check the $80m hurdle. By Jul 31 seek separately purchased packs and repeat usage. By Jan 31, 2028 reverse my caution if renewals expand while cash improves after equipment and software investment. No conversion denominator is public in the reviewed material.",
        "links": [
          [
            "Sep 2 · Q&A",
            "https://www.fool.com/earnings/call-transcripts/2026/09/09/netskope-ntsk-q2-2027-earnings-call-transcript/"
          ],
          [
            "Dec 2 · Q&A",
            "https://www.nasdaq.com/articles/netskope-ntsk-q3-2027-earnings-call-transcript"
          ],
          [
            "Dec 2 · slides p19",
            "https://investors.netskope.com/static-files/dd9b8985-f918-49fb-9303-549338f9dd05"
          ],
          [
            "Dec 9 · endpoint availability",
            "https://www.netskope.com/press-releases/netskope-announces-skylight-agent-action-control-for-endpoint-to-control-ai-agents-running-locally-on-devices"
          ],
          [
            "Pack terms",
            "https://docs.netskope.com/en/agent-action-control-licensing-terms"
          ],
          [
            "Jun 18 · Zscaler",
            "https://ir.zscaler.com/news-releases/news-release-details/how-zscaler-secures-agentic-ai-era-zero-trust"
          ],
          [
            "Aug 2025 · LACERA p15",
            "https://www.lacera.gov/sites/default/files/assets/documents/board/2025/BOR/OOC/2025-08-06-ooc-agenda.pdf"
          ]
        ],
        "flow": [
          851.811,
          -17.476,
          40.453,
          285.847,
          12.448
        ],
        "filings": [
          [
            "FY26 annual report",
            "https://www.sec.gov/Archives/edgar/data/2063196/000119312526135011/ck0002063196-20260131.htm"
          ],
          [
            "Jul 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/2063196/000119312526380428/ntsk-20260731.htm"
          ],
          [
            "Oct 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/2063196/000119312526485434/ntsk-20261031.htm"
          ],
          [
            "Dec 2 results & guidance",
            "https://www.sec.gov/Archives/edgar/data/2063196/000119312526485197/ntsk-ex99_1.htm"
          ],
          [
            "Oct 2025 comparison",
            "https://www.sec.gov/Archives/edgar/data/2063196/000119312525315967/ck0002063196-ex99_1.htm"
          ]
        ]
      },
      "RBRK": {
        "name": "Rubrik",
        "topic": "Recovery",
        "risk": "Price + unproven renewals",
        "claim": "Through January 2028 I expect existing backup customers to buy selective recovery first. A small number of large deals will struggle to justify the stock’s premium.",
        "confidence": "Medium on cross-selling, low on scale",
        "why": "If an agent changes the wrong sales records overnight, restoring yesterday’s entire database can destroy legitimate edits. A backup team already entrusts Rubrik with copies of those records. The security lead and application owner can pay to undo specific changes while keeping everyone else’s work.",
        "clue": "In August management reported more than 15 paying Agent Cloud customers. In November it described a US airline adding the product alongside GitHub protection. The CFO still described a minimal contribution to recurring revenue. Even 100 incremental contracts at a hypothetical $100,000 each would add $10m, about 0.56% of the $1.779bn subscription base.",
        "challenge": "That scenario assumes the whole contract stays with Rubrik and replaces no existing spend. Veeam also offers recovery for Microsoft 365. Rubrik’s Agent Cloud is generally available, but updated Rewind began in early access, Salesforce still needs an approver and a municipal backup renewal proves only the original need. Product interest could outrun willingness to pay.",
        "economics": "Customers at or above $100,000 of recurring subscription revenue rose from 3,084 to 3,206 in one quarter. Average retention was about 119%, down from over 120% a year earlier. FY27 free cash flow guidance of $332m–342m includes all products. Growing prepaid contracts can lift cash before the cost of staff awards is visible.",
        "test": "By Jun 30, 2027 look for a new buyer paying separately for recovery, renewals, production restores and adoption beyond bundled backup. By Jan 31, 2028 test for over 1% of subscription recurring revenue from Agent Cloud and rising cash after compensation. Disclosed expansion below that level weakens the scale case. No breakdown leaves it unresolved.",
        "links": [
          [
            "Aug 27 · call Q&A",
            "https://www.fool.com/earnings/call-transcripts/2026/08/31/rubrik-rbrk-q2-2027-earnings-call-transcript/"
          ],
          [
            "Nov 30 · call Q&A",
            "https://www.fool.com/earnings/call-transcripts/2026/12/01/rubrik-rbrk-q3-2027-earnings-call-transcript/"
          ],
          [
            "Nov 30 · slides p24",
            "https://s203.q4cdn.com/667520861/files/doc_financials/2027/q3/RBRK-Q3-FY27-Investor-Presentation-FINAL.pdf"
          ],
          [
            "Nov 18 · Rewind",
            "https://www.rubrik.com/blog/company/26/11/agent-rewind-undo-agent-action-keep-everyones-work"
          ],
          [
            "Dec 10 · approval process",
            "https://www.rubrik.com/blog/technology/26/12/ai-resilience-for-salesforce-say-yes-to-ai-agents"
          ],
          [
            "Oct 14 · Veeam",
            "https://helpcenter.veeam.com/wn/veeam_iresops_ms365_1_152_whats_new.html"
          ],
          [
            "Oct 20 · Webster item 15",
            "https://webstertx.gov/AgendaCenter/ViewFile/Minutes/_10202026-618"
          ],
          [
            "NYSE trading hours",
            "https://www.nyse.com/trade/hours-calendars"
          ],
          [
            "Issuer quote history",
            "https://ir.rubrik.com/stock-info/default.aspx"
          ],
          [
            "Feb 18 · product launch",
            "https://www.rubrik.com/blog/company/26/2/introducing-rubrik-agent-cloud-control-your-agents-with-ai"
          ]
        ],
        "flow": [
          1653.526,
          363.868,
          58.253,
          365.968,
          242.968
        ],
        "filings": [
          [
            "FY26 annual report",
            "https://www.sec.gov/Archives/edgar/data/1943896/000194389626000013/rbrk-20260131.htm"
          ],
          [
            "Jul 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/1943896/000194389626000060/rbrk-20260731.htm"
          ],
          [
            "Oct 2026 quarterly report",
            "https://www.sec.gov/Archives/edgar/data/1943896/000194389626000068/rbrk-20261031.htm"
          ],
          [
            "Nov 30 results & guidance",
            "https://www.sec.gov/Archives/edgar/data/1943896/000194389626000063/rubrikinc-991pressrelease1.htm"
          ],
          [
            "Oct 2025 comparison",
            "https://www.sec.gov/Archives/edgar/data/1943896/000194389625000050/rubrikinc-991pressrelease1.htm"
          ]
        ],
        "initial": {
          "asOf": "2026-12-25",
          "decision": "Skip",
          "next": "Reopen near the central valuation range if cash after staff costs improves, or sooner if new paid recovery contracts support faster durable growth. A lower quote alone earns a review. Abandon the recovery premium if bundled alternatives cover the same applications at renewal."
        }
      }
    },
    "related": {
      "CRWD": {
        "name": "CrowdStrike",
        "risk": "Organic growth + staff cost",
        "claim": "Large customers can switch on monitoring before the Zscaler deal closes. KPMG described a rollout across more than 50,000 devices. That makes an early sale plausible but leaves incremental spending unknown.",
        "test": "By Jul 31, 2027 seek paid renewals and stand-alone organic growth. Until then, extra monitored devices cannot clear the cash test.",
        "links": [
          [
            "KPMG · vendor-hosted account",
            "https://www.crowdstrike.com/en-us/resources/customer-stories/kpmg/"
          ],
          [
            "Nov 23 · proposed combination",
            "https://ir.crowdstrike.com/news-releases/news-release-details/crowdstrike-acquire-zscaler-bringing-network-security-and-zero"
          ]
        ]
      },
      "ZS": {
        "name": "Zscaler",
        "risk": "Price + pending transaction",
        "claim": "PayPal describes activating AI Guard on its existing network. I expect deployment to run ahead of separate orders. Shareholder and regulatory approvals remain relevant to the proposed CrowdStrike transaction.",
        "test": "Check the vote and clearance status by Jun 30, 2027 or at an earlier filing. Count one successor only after completion. Do not treat a standalone estimate as deal consideration.",
        "links": [
          [
            "Dec 23 · PayPal account",
            "https://www.zscaler.com/blogs/product-insights/securing-ai-scale-paypal-anthropic-zscaler"
          ],
          [
            "Dec 16 · transaction filing",
            "https://www.sec.gov/Archives/edgar/data/1713683/000171368326000286/zscrwdcustomerwebinar121626.htm"
          ],
          [
            "Nov 23 · merger terms and issuance cap",
            "https://www.sec.gov/Archives/edgar/data/1713683/000119312526471217/d115803d425.htm"
          ]
        ]
      },
      "NET": {
        "name": "Cloudflare",
        "risk": "Pricing + equipment",
        "claim": "Free gateway analytics and rate limits make traffic growth a weak signal. I would expect buyers to pay for enforcing a policy across services before paying for every log. Portals bundle authentication, data controls and session oversight.",
        "test": "By Jun 30, 2027 seek a paid renewal with larger contract receipts after equipment costs. Guardrails can carry charges even where basic checks are free.",
        "links": [
          [
            "Gateway pricing",
            "https://developers.cloudflare.com/ai-gateway/reference/pricing/"
          ],
          [
            "Sep 24 · portals",
            "https://developers.cloudflare.com/changelog/post/2026-09-24-mcp-portals-ga/"
          ]
        ]
      },
      "V": {
        "name": "Visa",
        "risk": "Price + new volume",
        "claim": "An agent buying the same flight shifts who clicks. I expect little incremental volume from that switch. A machine paying for an individual software request could move new purchases onto cards instead of a monthly invoice.",
        "test": "By Sep 30, 2027 look for recurring machine payments that replaced invoices, net of ordinary checkout and other networks. A technical specification cannot establish that mix.",
        "links": [
          [
            "Mar 18 · machine payments",
            "https://corporate.visa.com/en/sites/visa-perspectives/innovation/visa-card-specification-sdk-for-machine-payments-protocol.html"
          ],
          [
            "FY26 shareholder letter",
            "https://www.sec.gov/Archives/edgar/data/1403161/000130817926000455/v015762-ars.pdf"
          ]
        ]
      },
      "MA": {
        "name": "Mastercard",
        "risk": "Price + retained fees",
        "claim": "Machine purchases can route over cards, bank accounts or stablecoins. I expect Mastercard to capture less than the headline payment volume suggests unless merchants pay separately for verification. Early Cloudflare pilots are a useful counterexample to simple substitution.",
        "test": "By Dec 31, 2027 test repeat paid usage and revenue retained after customer incentives. If fees per dollar fall, more transactions could still leave the economics unchanged.",
        "links": [
          [
            "Oct 20 · early access",
            "https://www.mastercard.com/au/en/news-and-trends/press/2026/october/Mastercard-Agent-Pay-for-Machines-in-action.html"
          ],
          [
            "Settlement options",
            "https://investor.mastercard.com/investor-news/investor-news-details/2026/Mastercard-Launches-Agent-Pay-for-Machines-to-Unlock-Super-Fast-Always-On-Payments/default.aspx"
          ]
        ]
      }
    },
    "model": {
      "date": "2026-12-24",
      "name": "Rubrik",
      "paths": [
        [
          [
            28,
            24,
            21,
            18,
            15,
            12,
            10,
            8,
            6,
            4
          ],
          [
            -2,
            3,
            8,
            12,
            16,
            19,
            21,
            22,
            23,
            24
          ],
          0.105,
          0.03
        ],
        [
          [
            20,
            17,
            15,
            12,
            10,
            8,
            6,
            5,
            4,
            3
          ],
          [
            -6,
            -2,
            2,
            5,
            8,
            11,
            13,
            15,
            16,
            17
          ],
          0.12,
          0.02
        ],
        [
          [
            34,
            32,
            28,
            24,
            20,
            17,
            14,
            11,
            8,
            5
          ],
          [
            0,
            5,
            10,
            15,
            20,
            23,
            26,
            28,
            29,
            30
          ],
          0.095,
          0.035
        ]
      ],
      "labels": [
        "Named",
        "Stress",
        "High adoption"
      ],
      "liquid": 1775.839,
      "principal": 1150,
      "shares": 222.998,
      "blind": [
        28,
        -3.6,
        20,
        11,
        3
      ],
      "hurdle": 65.28
    },
    "funds": [
      [
        "BUG",
        "Dec 24",
        [
          6.76,
          5.73,
          4.86
        ],
        "0.50%",
        "https://www.globalxetfs.com/funds/bug"
      ],
      [
        "CIBR",
        "Dec 24",
        [
          8.39,
          3.58,
          0
        ],
        "0.58%",
        "https://www.ftportfolios.com/ETF/CIBR"
      ],
      [
        "IHAK",
        "Dec 24",
        [
          4.05,
          3.81,
          2.22
        ],
        "0.47%",
        "https://www.ishares.com/us/products/307352/ishares-cybersecurity-and-tech-etf/latest-holdings.csv"
      ],
      [
        "CYBR / CYBR.B",
        "Nov 30",
        [
          7.25,
          7.39,
          5.88
        ],
        "0.60% / 0.62% MER",
        "https://evolve-cdn.tor1.cdn.digitaloceanspaces.com/wp-content/uploads/2026/12/CYBR_Overview_EN_2026-11.pdf"
      ]
    ],
    "fundLinks": [
      [
        "Evolve · fee disclosure",
        "https://evolve-cdn.tor1.cdn.digitaloceanspaces.com/wp-content/uploads/2026/08/CYBR-ETF-Facts-EN-2026-07-16.pdf"
      ],
      [
        "iShares · fund details",
        "https://www.ishares.com/us/products/307352/ishares-cybersecurity-and-tech-etf"
      ]
    ],
    "sailReview": {
      "reviewed": "2026-12-26",
      "cutoff": "2026-12-25",
      "original": "2026-12-25",
      "company": "SAIL",
      "brief": "The first check is who owns an account that can still run payroll after its creator leaves. Once a bank has mapped the account to an approver across several systems, changing vendors means rebuilding those controls and proving they still work. A Microsoft-only employer has less reason to pay a second provider.",
      "lead": "I expect upgrades to existing contracts to generate more new spending than extra machine-identity packs through January 2028. A shrinking workforce could trigger extra capacity purchases while the customer’s total bill falls.",
      "score": "By Oct 31, 2027 I expect at least 300 customers above $1m of annual recurring revenue, consistent with the Dec 22 test. That would establish larger accounts. To justify paying more I also want repeat spending after a customer has cleaned up its accounts and cash generation that improves after commissions.",
      "confidence": "Medium on the order of purchases, low on the size of the benefit",
      "sources": {
        "investor": [
          "Jun 16 · Investor Day pp. 79–85",
          "https://investor.sailpoint.com/static-files/22fa8251-6915-4925-b439-4ed4a32b1e46"
        ],
        "investorQA": [
          "Jun 16 · CFO on the full contract",
          "https://stockanalysis.com/stocks/sail/transcripts/669261-investor-day-2026/"
        ],
        "second": [
          "Sep 9 · Q2 slides pp. 5, 13–14",
          "https://investor.sailpoint.com/static-files/f59937f5-30d4-45d1-b216-f9c7b4a5ca38"
        ],
        "barclays": [
          "Dec 9 · Barclays Q&A on pricing",
          "https://stockanalysis.com/stocks/sail/transcripts/827170-barclays-24th-annual-global-technology-conference/"
        ],
        "government": [
          "US Treasury · FY27 plan pp. 17–19",
          "https://m.treasury.gov/system/files/266/FY-2027-Departmental-Offices-Salaries-and-Expenses-Capital-Investment-Plan.pdf"
        ],
        "college": [
          "UT Austin · October 2026 CIO update",
          "https://tech.utexas.edu/news/october-2026-cio-updates/"
        ],
        "reviews": [
          "SailPoint · evidence reports",
          "https://documentation.sailpoint.com/saas/help/agentic_fabric/audit_compliance.html"
        ],
        "agent": [
          "Microsoft · sponsorship and expiry",
          "https://learn.microsoft.com/en-us/entra/id-governance/agent-id-governance-overview"
        ],
        "qiddiya": [
          "Qiddiya · SailPoint case study",
          "https://www.sailpoint.com/customers/qiddiya"
        ],
        "sponsor": [
          "Dec 8 · sponsor sale, Form 4",
          "https://www.sec.gov/Archives/edgar/data/2030781/000119312526493681/xslF345X03/ownership.xml"
        ],
        "register": [
          "SailPoint · agent registry",
          "https://documentation.sailpoint.com/saas/help/agentic_fabric/nhi/agent_registry.html"
        ],
        "rival": [
          "Saviynt · Zuma governance",
          "https://saviynt.com/blog/introducing-zuma-the-enterprise-ai-identity-security-platform"
        ],
        "ratio": [
          "Original historical comparison",
          "https://stockanalysis.com/stocks/sail/financials/ratios/"
        ],
        "nsw": [
          "NSW · 2026 award CAN-123720",
          "https://buy.nsw.gov.au/notices/64A7E804-A395-4D5C-BE5990D1E170AA6B"
        ],
        "nswOld": [
          "NSW · 2023 award CSD/20871",
          "https://buy.nsw.gov.au/notices/4551ADC5-FD42-2976-6C1E7540064D15BA"
        ]
      },
      "contract": {
        "baseSeats": 10000,
        "newSeats": 9000,
        "peak": 58000,
        "ratio": 5
      },
      "outlook": {
        "base": 1299.2,
        "cloud": 915.4,
        "quarter": 73.5,
        "pairs": [
          [
            49.7,
            52.6
          ],
          [
            45.9,
            68.8
          ],
          [
            58,
            80.1
          ]
        ],
        "guide": [
          1385,
          1395
        ],
        "mix": [
          0.9,
          0.95
        ]
      },
      "cash": {
        "reported": 116.731,
        "prior": -5.7,
        "items": [
          78.5,
          36.7,
          9.3
        ],
        "guide": 200,
        "tax": 25
      },
      "sections": [
        {
          "title": "One rollout can involve three separate purchases",
          "text": "An employer may upgrade its access software, buy Agentic Fabric on its own, or buy more capacity after that. The security director can fund the first two from a modernization budget. The third requires proving that disabling or deleting accounts would disrupt real work. The buyer can approve the rollout and decline that last order.",
          "refs": [
            "terms",
            "suites",
            "register"
          ]
        },
        {
          "title": "The best evidence for faster adoption",
          "text": "Management described a pharmaceutical buyer purchasing Fabric without its governance software and a hotel group buying before a cloud move. These examples weaken the idea that all spending depends on migrations. The insurer in the slides planned coverage of up to 200,000 non-human identities. Neither a planned limit nor these two unnamed deals establish a paid capacity renewal.",
          "refs": [
            "quarterQA",
            "deck",
            "barclays"
          ]
        },
        {
          "title": "What customers corroborate",
          "text": "Treasury reports a completed integration with the IRS. It separately plans to consolidate four installations and bring more service accounts under management. UCSF lists service-account governance in a later phase. Qiddiya describes a deployment across 20 entities in a vendor case study. None reports a paid pack after a usage review.",
          "refs": [
            "government",
            "ucsf",
            "qiddiya"
          ]
        },
        {
          "title": "When switching costs work against SailPoint",
          "text": "UT Austin moved identity processing to midPoint in June 2026 and retired IdentityIQ. It cited the complexity of customizations. This was the older product. Microsoft also supports expiring access and sponsor transfers for agents under eligible licenses. Saviynt competes for governance work. I expect SailPoint’s advantage to be largest when several systems need the same audit trail.",
          "refs": [
            "college",
            "agent",
            "rival",
            "microsoft"
          ]
        },
        {
          "title": "What would falsify this view",
          "text": "By Jun 30, 2027 look for a paid pack after the first discovery cycle, reporting both total contract value and coverage retained. By Jan 31, 2028 I would reverse the ordering if comparable customers add more annual spending from packs than upgrades. If customers remove records or consolidate onto existing tools, the expansion case weakens. Missing disclosure leaves the test open.",
          "refs": [
            "reviews",
            "terms",
            "barclays"
          ]
        },
        {
          "title": "One customer returned with a larger budget",
          "text": "New South Wales’ Department of Customer Service selected Baidam for successive three-year SailPoint contracts. The public estimates including tax rose from A$5.78m in 2023 to A$8.86m after a November 2026 variation, up 53%. The earlier notice describes access reviews and a planned migration. The later award includes support. The indexed notices show repeat procurement. They cannot tell us how much came from price, added seats, service work or machine identities. Baidam receives the contract payments. SailPoint’s share is undisclosed.",
          "refs": [
            "nswOld",
            "nsw"
          ]
        }
      ]
    }
  };
  const commentaryDate="2026-12-25";
  const decisionContext={
  "2454.TW": "An accelerator buyer can keep the architecture in-house and press MediaTek on price. The shares need enough profit per design to fund the next chip. A shipment beat with a weaker margin would leave both Watch concerns intact.",
  "ADBE": "The market for simple design work can weaken before subscriptions expire. An extra week and prepaid contracts can support the quarter even if casual users leave. I need better paid conversion for the longer-term case.",
  "ADP": "A hiring slowdown reaches payroll fees before employers cancel software contracts. I want higher worker counts at existing clients and new bookings before paying for both sources of growth.",
  "AEP": "A utility can finish its side of the connection before a tenant is ready. The decisive question is who pays for idle capacity. I would require an allowance for the financing gap and proof that customers absorb it.",
  "AMAT": "Customers trying to stretch existing factories may buy process upgrades ahead of a new production line. That protects service demand. My Watch is about price because a useful upgrade still earns less than a complete new tool sale.",
  "AMD": "A cloud operator benefits from qualifying a second supplier even if it uses that supplier mainly to negotiate lower prices. I would pass at the reviewed valuation until repeat paid use supports the cost of maintaining another software stack.",
  "AMZN": "I prefer a business that can sell more work on servers already installed. Amazon also funds warehouses and fast delivery. A cloud revenue beat can disappear in those two budgets, which limits what I would pay.",
  "ASML": "A shortage of advanced assembly capacity can delay a scanner order even when demand for the finished chip is strong. Paid field upgrades could cushion the delay. I would watch service receipts and new orders together.",
  "ASX": "A more expensive chip makes a missed defect costlier. That can justify extra paid testing even if packaging lines run below capacity. I would watch the testing margin after equipment costs before paying for the volume increase.",
  "AVGO": "A sales beat would help, but I would still pass at the reviewed price. One large buyer delaying an accelerator can hit custom chips and networking at once. I want to see extra sales turn into cash after the cost of supporting both products.",
  "CEG": "Scarce electricity gives a working plant an advantage. A restart still needs permission to deliver power. I would pass because delays can consume cash before a premium contract produces billable output.",
  "COST": "A membership lets Costco collect some of the savings shoppers find by buying in bulk. That makes it more resilient to weak hiring than many retailers. The Watch is about the price paid for that resilience.",
  "CRWV": "Deposits reduce borrowing needs today. They also bring forward money that will be unavailable when equipment needs replacing. I would pass while a delayed customer start can interrupt receipts without interrupting interest costs.",
  "CSX": "More intermodal freight may simply reflect a shortage of trucks. Higher merchandise carloads alongside stable prices would make me more confident that orders are spreading beyond a few construction projects.",
  "DDOG": "Software use is a better test of broad adoption than the amount spent on buildings. A large customer exceeding minimum spend could lift the quarter while smaller customers still cut usage. I need a broader base of paid expansion to justify a premium.",
  "FANG": "This is an oil supply comparison. If Gulf exports recover, lower realized prices can cost Diamondback more per barrel than longer wells save. I would pass unless the wells produce more oil per dollar of drilling.",
  "FAST": "A factory has to refill bins when actual production rises. More vending machines alone can divide the same orders among more locations. Higher daily sales per active site would push me toward the stronger growth scenario.",
  "GOOGL": "A longer AI conversation can replace several paid searches. I want to see bookings that advertisers will pay for rise faster than the cost of answering those questions. Owning the chips helps costs but cannot force the merchant to buy an ad.",
  "INTC": "Winning packaging work is useful only if repeat batches cover the cost of the line. Customers can keep wafer fabrication elsewhere. I would pass while a packaging win could leave the most expensive factories underused.",
  "INTU": "The existing Buy rests on earning more from clients who already use the ledger. Transaction fees can rise even if automation reduces the number of paid seats. A shift to cheaper payment rails or rising credit losses would make the original valuation less convincing.",
  "KLAC": "Inspection can be worth buying even when capacity is ample. Scrapping a defective chip before stacking saves the value of the other layers. If yields improve without extra inspections, the customer can keep those savings and skip the tool.",
  "LRCX": "A memory producer can add etch steps without adding a new production line. That creates repeat equipment demand even in a spending slowdown. The question is how much of that advantage the entry price already requires.",
  "META": "A retailer will bid more for a completed sale. If a shopping assistant intercepts the purchase before an ad is shown, Meta may need more computing power to sell fewer clicks. I would pay more only if the ad gain survives that spending.",
  "MRVL": "A single rack order can support several suppliers’ forecasts. I would pass because a buyer can specify a rival cable or redesign the rack before Marvell recovers development costs. Repeat production orders would matter more than another design announcement.",
  "MSFT": "Selling more Azure hours on each installed server can lift cash sooner than building another site. If lower costs instead flow straight to customers through discounts, growth may require another round of leases. That makes price and free cash flow matter together.",
  "MU": "Cloud customers can lock in high-bandwidth memory while phone and storage buyers postpone orders. I would watch both price and the breadth of demand. A strong server cycle alone may not cover the cash cost of adding capacity across the business.",
  "NVDA": "Cloud buyers can borrow to keep placing orders while taking longer to pay. That would make reported demand look safer than cash collection. The Watch needs both better collections and a price that allows for a costly product transition.",
  "ORCL": "A contract does not tell me when cash arrives. A customer-funded building is worth more to Oracle than the same booked demand financed with debt. The Watch needs better underlying cash generation and room in the price for a delay.",
  "PAYX": "Outsourcing benefits can expand even when small companies stop hiring. The key is whether the same employers keep paying payroll fees. Insurance sales can rise with premiums alone, so a segment beat would leave the core retention and valuation risks open.",
  "SBUX": "A faster queue can lift sales during the morning rush. If weaker households cut the afternoon visit, extra staffed hours could consume the morning gain. I would pass until store profit improves alongside transactions.",
  "TSM": "The Taiwan Buy rests on collecting fabrication revenue whichever chip design wins. A packaging rival could take some assembly work without taking the wafer order. Persistent idle capacity would be more damaging than one quarter of start-up costs.",
  "WDAY": "A recruiting assistant can shorten a search and reduce the number of paid recruiter seats. I would pay for the add-on only if the total renewal bill grows after that reduction. A high renewal rate cannot answer this.",
  "WMT": "Faster fulfillment could absorb the savings from automation if households make smaller, more frequent orders. I would pass unless denser routes lift cash per delivery after the additional picking and handling."
};
  const commentary={
  "01810.HK": {
    "angle": "I expect connected features to sell some second family cars, where pairing and charging convenience matter. But a larger phone audience can mask lower conversion. If BYD forces a matching discount, Xiaomi could meet its delivery test without earning more per car.",
    "basis": "More devices in use vs fewer cars delivered in Q3.",
    "date": "2026-11-24",
    "kind": "Scenario",
    "ref": "counter"
  },
  "02577.HK": {
    "angle": "I expect compact chargers to generate repeat orders sooner than server power systems. Server buyers have more to lose from a failure. Counting evaluation units alongside production orders overstates how quickly higher-value designs can cover factory costs.",
    "basis": "AI chip shipments vs power designs qualified for volume production.",
    "date": "2026-08-28",
    "kind": "Scenario",
    "ref": "counter"
  },
  "042700.KS": {
    "angle": "I would bet against a smooth equipment recovery. A memory producer can upgrade the busiest part of a line while deferring a new tool. Higher output can therefore coexist with weaker orders and poor factory cost absorption.",
    "basis": "New orders vs producers reusing installed bonding equipment.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "counter"
  },
  "1216.TW": {
    "angle": "Uni-President can reach offices too small for staffed convenience stores by adding vending machines. The savings on wages look attractive until drivers have to refill scattered sites where sales barely cover each trip, leaving more locations but little extra profit.",
    "basis": "Compare the October 2027 Taiwan network with 8,341 outlets, including stores and smart vending machines.",
    "date": "2026-11-10",
    "kind": "Scenario",
    "ref": "case"
  },
  "1301.TW": {
    "angle": "Formosa Plastics already buys packaging back from converters. If they keep the blend unchanged, higher bag and pallet orders may increase total recycling while leaving virgin material costs per package unchanged at constant resin prices.",
    "basis": "Compare the 2027 recycled share with 15.2% in the same 2025 report table.",
    "date": "2026-08-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "1303.TW": {
    "angle": "Nan Ya Plastics could benefit from Nittobo even if cloth deliveries stay flat. Reliable specialty yarn could reduce interruptions in Nan Ya’s own laminate plants, while the real test of additional weaving income is how much finished cloth Nittobo accepts.",
    "basis": "Compare accepted 2027 cloth volume with 2026, excluding qualification samples.",
    "date": "2025-11-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "2059.TW": {
    "angle": "King Slide could keep rail orders if rack builders reuse mountings already tested under heavy loads. A change in tray dimensions would force fresh testing, giving competitors an opening and raising engineering costs even if King Slide ultimately wins.",
    "basis": "Compare confirmed rail deliveries after Vera Rubin with supply across current NVIDIA platforms.",
    "date": "2026-05-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "2301.TW": {
    "angle": "LiteOn could spread engineering costs over more racks if QCT orders the 110 kW shelf it demonstrated with LiteOn. Should QCT choose a rival, LiteOn could still meet its wider production forecast without earning another dollar from that collaboration.",
    "basis": "Management expected fourth-quarter volume production of 110 kW solutions without specifying a QCT production order.",
    "date": "2026-10-30",
    "kind": "Scenario",
    "source": "https://www.liteon.com/en/news/press-center/content/quarterly-third-eps-2026"
  },
  "2303.TW": {
    "angle": "UMC’s qualified embedded flash gives controller designers a shortcut through automotive reliability testing. A supplier that uses it in a shipping controller could bring UMC years of wafer orders. Customers sticking with an existing chip family leave that capacity earning less.",
    "basis": "Compare a named commercial controller with the jointly qualified UMC and SST reference platform.",
    "date": "2026-01-16",
    "kind": "Scenario",
    "ref": "case"
  },
  "2308.TW": {
    "angle": "Delta could earn more per installation if data center operators buy cooling and power together to simplify fault repairs. An operator that already has a preferred cooling supplier could buy the high voltage rack alone, leaving Delta with a smaller order.",
    "basis": "Compare a named site running both Delta’s 800 volt rack and coolant distribution unit with the summit display.",
    "date": "2026-10-15",
    "kind": "Scenario",
    "ref": "case"
  },
  "2317.TW": {
    "angle": "Hon Hai could earn a better cash return by filling Visionbay’s existing Taiwan cluster before building another. Customers booking spare computing hours would help cover equipment costs immediately, while a second cluster would require cash before its first paying workload.",
    "basis": "Compare commissioned commercial capacity with the initial five megawatts, excluding signed contracts for existing machines.",
    "date": "2026-07-31",
    "kind": "Scenario",
    "ref": "case"
  },
  "2327.TW": {
    "angle": "Yageo’s KEMET could sell more flexible capacitors to automotive engineers who want to prevent cracking as boards bend. Extending an already qualified family could reduce selling costs per order, unless new variants merely displace existing parts and add inventory.",
    "basis": "Compare distinct VW80808 compliant high voltage X7R parts with April 2026, excluding packaging changes.",
    "date": "2026-04-24",
    "kind": "Scenario",
    "ref": "case"
  },
  "2344.TW": {
    "angle": "Winbond can help device makers add memory without redesigning boards. But distributors that stock several new LPDDR4 versions could split the same orders across more parts, making the catalogue look healthier. Slow distributor sales could delay repeat orders and leave Winbond holding finished stock.",
    "basis": "Compare distinct stocked 16 nanometer LPDDR4 configurations with December 2026, excluding packaging duplicates.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "case"
  },
  "2345.TW": {
    "angle": "Accton could win switch orders from operators who want field technicians to replace a failed optical module without replacing the switch. If removable modules require expensive cooling, operators may choose integrated optics and leave Accton unable to recover development costs.",
    "basis": "Compare a shipping 102.4 terabit switch with removable 1.6 terabit modules against the engineering design.",
    "date": "2026-03-09",
    "kind": "Scenario",
    "ref": "case"
  },
  "2357.TW": {
    "angle": "ASUS has a cost advantage if it can reuse the Zenbook A16 chassis for another Snapdragon generation. That advantage could evaporate in markdowns if US shoppers choose a similarly sized AMD laptop to keep their existing applications running.",
    "basis": "Look for a newer Snapdragon model on sale in the US, excluding leftover A16 inventory.",
    "date": "2026-04-07",
    "kind": "Scenario",
    "ref": "case"
  },
  "2360.TW": {
    "angle": "Chroma’s modular 61860HF lets labs handle heavier loads without replacing a test bench. That could earn repeat orders for additional power sources, yet leave Chroma with less gross profit than selling a whole new automated system.",
    "basis": "Compare documented automated configurations supporting the source with December 2026, excluding standalone demonstrations.",
    "date": "2026-08-03",
    "kind": "Scenario",
    "ref": "case"
  },
  "2368.TW": {
    "angle": "Gold Circuit could earn more by reducing scrap on existing boards than by pushing beyond 56 layers. Server designers may pay extra for denser routing, but one alignment error late in production can waste every layer already built.",
    "basis": "The November capability chart stops at 56 layers, so additional machines alone leave the technical ceiling unchanged.",
    "date": "2026-11-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "2379.TW": {
    "angle": "I expect the cheaper end of the router market to adopt faster Wi-Fi once manufacturers can reuse an existing board design. Realtek benefits only on the designs it retains. Early competing samples could shift the gain to router makers through lower chip prices.",
    "basis": "Wireless upgrade cycle vs rival suppliers winning the same routers.",
    "date": "2026-03-02",
    "kind": "Scenario",
    "ref": "counter"
  },
  "2382.TW": {
    "angle": "Quanta’s QCT could save operators time by reusing NVIDIA rack assembly and testing procedures. Yet several builders already serve Vera Rubin, giving buyers room to demand lower assembly fees even if Quanta retains a production role on the next platform.",
    "basis": "Compare confirmed QCT production on the successor platform with the existing Vera Rubin supplier list.",
    "date": "2026-05-31",
    "kind": "Scenario",
    "ref": "case"
  },
  "2383.TW": {
    "angle": "Elite Material’s mixed layers could make its premium resins affordable to more board makers. Yet engineers can reserve the expensive material for just the fastest signal paths, cutting profit per board compared with an all-premium design even as the catalogue expands.",
    "basis": "Compare resin families explicitly approved for mixed layers with December 2026.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "2395.TW": {
    "angle": "Advantech could cut installation costs if a second manufacturer adopts the automatic machine setup it built for Career Technology. If every buyer needs custom software to connect existing equipment, engineering hours could swallow much of the profit from each sale.",
    "basis": "Compare a second named manufacturer running WISE on a production line with the existing Career deployment.",
    "date": "2026-11-10",
    "kind": "Scenario",
    "ref": "case"
  },
  "2408.TW": {
    "angle": "Nanya’s new memory process could lower the cost of each DDR5 chip if module makers approve routine deliveries. A long qualification would keep factory costs running while sample wafers generate little cash, even if the first samples arrive on time.",
    "basis": "Nanya outlined early 2027 sampling, leaving commercial 1C DDR5 shipments as a separate milestone.",
    "date": "2026-10-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "2412.TW": {
    "angle": "If Chunghwa keeps premium access bundled after June 2027, it could attract regular standalone network users without collecting higher fees if existing premium subscribers dominate usage. Customers on cheaper plans who keep renewing paid passes may contribute more incremental cash than customers who already qualify for bundled access.",
    "basis": "Check December 2027 plan terms before comparing bundled users with buyers who paid for passes in consecutive months. The original promotion ran through June.",
    "date": "2026-12-21",
    "kind": "Scenario",
    "ref": "case"
  },
  "2454.TW": {
    "angle": "Vivo has a reason to keep Dimensity in the next X series. Reusing camera and power tuning could shorten launches and spread MediaTek’s engineering costs over more chips. A rival winning the most popular variant could still take much of that profit.",
    "basis": "The X500 used Dimensity 9600 Pro, so look for a commercially available successor carrying MediaTek silicon.",
    "date": "2026-11-10",
    "kind": "Scenario",
    "ref": "case"
  },
  "2603.TW": {
    "angle": "Evergreen could preserve all 41 Ocean Alliance services and still earn less per voyage. Exporters choosing weekly departures give carriers a reason to share ships, but sailing with empty space can cost more than suspending a lightly booked route.",
    "basis": "Compare the 2027 schedule with the Day Ten network using consistent route definitions.",
    "date": "2026-01-20",
    "kind": "Scenario",
    "ref": "case"
  },
  "2880.TW": {
    "angle": "Hua Nan’s biggest payroll saving may come from departments already running bots. If managers give trained staff another repetitive task to automate, the bank can avoid overtime even if the share of departments using bots stays flat through December 2027.",
    "basis": "Most departments already use automation, so compare coverage with December 2026.",
    "date": "2026-01-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "2881.TW": {
    "angle": "Fubon Life could save agents a return visit when applicants sign documents with a mobile verification code. But customers already signing digitally may be the main beneficiaries of simpler verification, leaving the cost of chasing paper applications largely unchanged.",
    "basis": "Compare the share of eligible applications signed on mobile devices in 2027 and 2026.",
    "date": "2026-05-25",
    "kind": "Scenario",
    "ref": "case"
  },
  "2882.TW": {
    "angle": "Cathay risks paying FitBack rewards to policyholders who would have renewed anyway. Agents can use anniversary points to start a conversation about coverage, but adding eligible policies could raise costs faster than it prevents cancellations.",
    "basis": "Compare distinct policies offering FitBack points with December 2026, excluding renamed products.",
    "date": "2026-09-24",
    "kind": "Scenario",
    "ref": "case"
  },
  "2883.TW": {
    "angle": "KGI’s Asian stock screener could send more trades to its own brokerage if customers screen stocks repeatedly and place orders there. Investors who open the app just to check rankings cost money to serve while generating little extra commission.",
    "basis": "Compare consecutive months of screener use in late 2027 with late 2026, excluding general app visits.",
    "date": "2026-09-02",
    "kind": "Scenario",
    "ref": "case"
  },
  "2884.TW": {
    "angle": "E.SUN gives shopkeepers a reason to route TWQR and Alipay payments through one bank. A single settlement statement cuts reconciliation work. If merchants keep choosing E.SUN every month in the final quarter of 2027, it could earn more processing fees from the same storefronts.",
    "basis": "Compare repeat settlement outlets with the final quarter of 2026, holding QR acceptance constant.",
    "date": "2025-12-16",
    "kind": "Scenario",
    "ref": "case"
  },
  "2885.TW": {
    "angle": "Yuanta’s recurring purchase option could make commission income steadier if investors authorize automatic debits. But customers who simply replace manual orders with scheduled ones could lift the 2027 account count without paying Yuanta an extra dollar in fees.",
    "basis": "Compare scheduled debit accounts in the same annual disclosure for 2027 and 2026.",
    "date": "2026-12-18",
    "kind": "Scenario",
    "ref": "case"
  },
  "2886.TW": {
    "angle": "Mega could collect more trust fees on larger balances without signing another employer. Payroll teams can add new hires to existing share plans more easily than they can move employee records to a rival. That would lift contributions while leaving the December 2027 employer count flat.",
    "basis": "Compare employers actually remitting contributions with December 2026, excluding headcount changes within each plan.",
    "date": "2026-12-23",
    "kind": "Scenario",
    "ref": "case"
  },
  "2887.TW": {
    "angle": "Taishin may end up paying richer rewards on purchases it already handled. If regular Richart users simply switch categories, reward costs could rise without a lift in the share of cards in active use by November 2027.",
    "basis": "Compare active cards as a share of issued cards with November 2026 on the same merged basis.",
    "date": "2026-12-23",
    "kind": "Scenario",
    "ref": "case"
  },
  "2890.TW": {
    "angle": "SinoPac’s automatic currency conversion could earn more foreign exchange income before it adds another destination. Families who previously exchanged money elsewhere can now let the bank handle both steps, even if its direct transfer network stays at eight countries through 2027.",
    "basis": "The launch covered eight destinations, excluding conventional wire transfers.",
    "date": "2026-03-11",
    "kind": "Scenario",
    "ref": "case"
  },
  "2891.TW": {
    "angle": "CTBC’s stored payees give existing customers a reason to keep transferring money through its app. That could cut branch processing costs even if the shared transfer app captures new users and CTBC’s digital customer count stalls through 2027.",
    "basis": "Compare year-end digital users with 2026 under the same definition, separating repeat transactions from registrations.",
    "date": "2026-01-18",
    "kind": "Scenario",
    "ref": "case"
  },
  "2892.TW": {
    "angle": "First Bank can save teller time when shift workers activate labor benefits on an existing card through iLEO. Those savings could disappoint if customers still apply at branches and open the app afterward only to check their records.",
    "basis": "Compare completed online activations with branch activations in the second half of 2027.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "case"
  },
  "3008.TW": {
    "angle": "Largan could earn more from the same alignment equipment if phone makers order autofocus lenses for additional sensor resolutions. If buyers improve focusing through the sensor alone, Largan may get no additional lens orders from a camera upgrade.",
    "basis": "Compare autofocus resolutions above 23 megapixels in the 2027 and 2025 development lists.",
    "date": "2026-08-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "3017.TW": {
    "angle": "AVC could earn more per rack if builders ask it to test cold plates and coolant distribution together before installation. But taking responsibility for leaks across the entire circuit could absorb the extra profit in warranty work.",
    "basis": "Compare a named production rack containing both AVC components with separate product offerings.",
    "date": "2026-08-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "3037.TW": {
    "angle": "AMD can keep Unimicron on today’s packages and give the next processor to Nan Ya PCB. Reusing Unimicron’s thermal qualification could save development time, but only repeat selection would spread new tooling costs over another generation of orders.",
    "basis": "AMD named both partners in May, leaving the successor platform allocation open.",
    "date": "2026-05-21",
    "kind": "Scenario",
    "ref": "case"
  },
  "3045.TW": {
    "angle": "Taiwan Mobile risks losing the second trip. Travelers who used roaming once may keep their usual number for calls but buy a separate data plan abroad, taking the next trip’s data fees elsewhere despite keeping their domestic subscription.",
    "basis": "The November application increase leaves repeat travelers to be counted separately in 2027 and 2026.",
    "date": "2025-12-30",
    "kind": "Scenario",
    "ref": "case"
  },
  "3081.TWO": {
    "angle": "I expect a few US customers to carry most of the optical recovery. Another cloud buyer qualifying the same component would spread engineering costs. Without that second buyer, a single delayed order could erase the operating leverage.",
    "basis": "US orders vs the decline in domestic sales.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "counter"
  },
  "3231.TW": {
    "angle": "Wistron has a chance to sell BlueField storage alongside servers if cloud operators want to reuse cached data instead of repeating calculations. Buyers who add that capability through their existing storage vendor could leave Wistron paying for integration work without the additional hardware profit.",
    "basis": "Compare a commercial system attributed to Wistron with the joint Wiwynn display.",
    "date": "2026-10-13",
    "kind": "Scenario",
    "ref": "case"
  },
  "3443.TW": {
    "angle": "Global Unichip’s risk is a second trip through fabrication. If its HBM4E interface misses timing targets on real chips, customers could defer follow-on designs while engineers redo work, delaying cash from projects that appeared secured at selection.",
    "basis": "The measured results cover HBM4, while HBM4E requires a separate hardware demonstration on the announced process.",
    "date": "2026-09-22",
    "kind": "Scenario",
    "ref": "case"
  },
  "3653.TW": {
    "angle": "Jentech could earn more per accelerator by putting cooling channels inside the lid it supplies. If chip designers instead route coolant through silicon, Jentech could spend money validating seals without gaining the additional cooling sale.",
    "basis": "Compare customer-approved commercial shipments of integrated lids with existing production of separate heat spreaders and cooling products.",
    "date": "2026-08-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "3665.TW": {
    "angle": "BizLink risks losing the next cable order before its current designs wear out. If server engineers qualify a rival’s faster assembly first, keeping familiar connectors may save too little redesign work to protect BizLink’s repeat sales.",
    "basis": "Compare an orderable successor with the Gen6 assemblies BizLink showcased, excluding demonstrations.",
    "date": "2026-10-07",
    "kind": "Scenario",
    "ref": "case"
  },
  "3778.T": {
    "angle": "Government buyers may accept a local hosting premium for sensitive workloads. I expect backup, storage and repeat application use to produce more durable cash than GPU rentals. A rental surge alone would leave replacement costs with Sakura.",
    "basis": "Domestic cloud adoption vs separately reported GPU rentals.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "counter"
  },
  "4904.TW": {
    "angle": "Far EasTone could lower support costs per consultation if hospitals add specialties at existing clinics. Expanding to another township may do less for profit if connecting a new clinic costs more than the fees from its first appointments.",
    "basis": "Compare townships completing consultations with the reported 64, excluding inactive agreements.",
    "date": "2026-11-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "4958.TW": {
    "angle": "Zhen Ding’s Thai plant gives board buyers another manufacturing location without a supplier change. If an existing customer moves orders to Thailand for the first time, Thai factory costs spread over more units while idle equipment elsewhere limits the group’s profit gain.",
    "basis": "Compare customers taking volume deliveries from Thailand with the November 2026 group, excluding qualifications in progress.",
    "date": "2026-11-10",
    "kind": "Scenario",
    "ref": "case"
  },
  "5880.TW": {
    "angle": "Taiwan Cooperative may take on more work for the same trust fee. Families can add pet care instructions to an existing elder care arrangement, leaving the bank responsible for oversight without necessarily attracting fresh assets by December 2027.",
    "basis": "Compare funded pet care mandates with December 2026 and exclude consultations.",
    "date": "2026-08-10",
    "kind": "Scenario",
    "ref": "case"
  },
  "6446.TW": {
    "angle": "Provincial drug plans hold the key to repeat Canadian BESREMi sales. Routine coverage could let clinics start eligible patients without seeking individual exceptions. If plans keep deciding case by case, PharmaEssentia may see little extra cash from national authorization.",
    "basis": "Compare provincial listings for the authorized indication with December 2026, excluding individual exceptions.",
    "date": "2026-07-06",
    "kind": "Scenario",
    "ref": "case"
  },
  "6505.TW": {
    "angle": "Formosa Petrochemical could earn more from its certified fuel if EVA adds another freight customer to existing airport deliveries. But allocating the same fuel across more shippers could add a corporate name without generating another barrel of refining profit.",
    "basis": "Compare deliveries for a new named shipper with the AIT and Microsoft arrangement.",
    "date": "2026-08-25",
    "kind": "Scenario",
    "ref": "case"
  },
  "6669.TW": {
    "angle": "Wiwynn’s optical rack could reduce cabling work for cloud operators, but a failed optical engine may be harder to replace near the processor. Operators that balk at repair costs could leave Wiwynn funding more engineering without a commercial order.",
    "basis": "The summit demonstrated a working link, while a customer trial requires a named operator running live workloads.",
    "date": "2026-10-20",
    "kind": "Scenario",
    "ref": "case"
  },
  "688008.SH": {
    "angle": "I expect faster memory to add parts per server before it lifts margins. A rival selling the entire interface as one validated set gives buyers leverage to demand a bundle discount. Compare product sales with profit on the added parts.",
    "basis": "More interface chips per server vs lower supplier share.",
    "date": "2026-07-08",
    "kind": "Scenario",
    "ref": "counter"
  },
  "6976.T": {
    "angle": "My concern with the short is that higher power density could raise the capacitor count even if customers build fewer devices. I would look for more units per design at constant exchange rates before treating yen sales growth as pricing power.",
    "basis": "Component content per device vs yen translation.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "counter"
  },
  "7769.TW": {
    "angle": "Hon Precision’s ATC5.5 temperature controls could save chipmakers the cost of repeat tests. But test houses that choose liquid cooling inside a rival rack may have little reason to pay for separate controls, limiting Hon’s profit per installation.",
    "basis": "Compare system test models expressly supporting active temperature control with the December 2026 catalogue.",
    "date": "2026-07-14",
    "kind": "Scenario",
    "ref": "case"
  },
  "8046.TW": {
    "angle": "Nan Ya PCB may tie up more cash in samples if server chip designers qualify their larger packages elsewhere. Reusing reliability data could shorten approval, but every design stuck in trials leaves less paid production to cover tooling costs.",
    "basis": "Compare distinct server substrate designs in production in 2027 and 2026, excluding customer samples.",
    "date": "2026-11-27",
    "kind": "Scenario",
    "ref": "case"
  },
  "8299.TWO": {
    "angle": "I expect the cost of older memory to fall more slowly than selling prices. Enterprise drives can keep factories busy while gross profit falls. Faster inventory turnover alongside higher gross profit would make the short argument much less convincing.",
    "basis": "A memory price decline vs the cost already carried in inventory.",
    "date": "2026-11-06",
    "kind": "Scenario",
    "ref": "counter"
  },
  "9432.T": {
    "angle": "I expect heavier users to trade up, but cheaper plans could pull down the bill for households with several lines. The gain to NTT depends on service revenue after discounts across the whole household, even when every line renews.",
    "basis": "Plan upgrades vs the recent decline in Docomo service revenue.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "counter"
  },
  "AAOI": {
    "angle": "A buyer can reserve scarce optical equipment and still delay acceptance until power is available. I expect the factory to consume cash first. If deposits and deliveries cover the ramp sooner, the economics could be better than the Skip suggests.",
    "basis": "A customer reservation vs a powered rack ready for installation.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "case"
  },
  "AAPL": {
    "angle": "I expect more merchants to accept payments on iPhone in 2027 because staff can leave card readers behind. That could protect future handset sales when businesses replace devices, but Android acceptance gives merchants little reason to switch platforms.",
    "basis": "Compare active merchants with Apple’s previously reported acceptance count, excluding phones merely enabled for checkout.",
    "date": "2026-01-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "ABNB": {
    "angle": "Travelers who entered stay dates and a destination have little work left to book a rental car. That should lift Airbnb car reservations next September and earn extra fees per stay unless travelers prefer Uber’s car delivery enough to book separately.",
    "basis": "Compare car reservations with the September 2026 quarter, when the service was newly available.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "case"
  },
  "ADBE": {
    "angle": "Adobe’s strongest sales pitch is avoiding another round of rejected creative work. If brand managers reuse approval feedback on live campaigns by September 2028, they may renew paid production tools even when Canva handles cheaper first drafts.",
    "basis": "Compare published campaigns using past approvals with pilots limited to generating drafts.",
    "date": "2026-04-20",
    "kind": "Scenario",
    "ref": "case"
  },
  "ADI": {
    "angle": "I favor ADI in vehicle refreshes where engineers can add microphones without replacing the wiring harness. A production launch by late 2028 would generate chip sales on each car, while a clean-sheet Ethernet design could displace ADI’s dedicated audio bus.",
    "basis": "ADI ships compatible A2B parts, but parts availability alone earns no credit for a vehicle launch.",
    "date": "2026-04-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "ADP": {
    "angle": "ADP could add covered workers without winning many new employers if existing professional employer clients hire again. Those workers should generate extra service fees at little acquisition cost, but heavier benefits claims could absorb the profit by September 2027.",
    "basis": "Compare average worksite employees with September 2026 under a flat client count.",
    "date": "2026-10-30",
    "kind": "Scenario",
    "ref": "case"
  },
  "ADSK": {
    "angle": "The person estimating the next bid can steer software spending even when architects already use Autodesk. If estimators keep revising quantities in Forma through mid-2028, contractors have a reason to renew estimating seats that could otherwise go to Procore.",
    "basis": "Compare recurring shared estimates across bids with exporting Autodesk models to a rival.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "case"
  },
  "AEP": {
    "angle": "The customer’s own connection could delay cash from Lyka even if AEP Ohio finishes the substation on time. If the customer postpones its link beyond late 2028, AEP may be funding new capacity before it can bill for electricity delivery.",
    "basis": "AEP Ohio says the customer will fund the separate connection between Lyka and its facility.",
    "date": "2026-04-21",
    "kind": "Reported",
    "ref": "case"
  },
  "ALAB": {
    "angle": "Server builders can connect Leo memory controllers directly to processors, leaving Astera with just one chip sale. If a production customer needs to share memory across processors by September 2028, adding Scorpio switches could raise Astera’s gross profit per server.",
    "basis": "Compare a system using both chips with a direct connection that needs no switch.",
    "date": "2026-11-03",
    "kind": "Scenario",
    "ref": "case"
  },
  "AMAT": {
    "angle": "Micron’s factory engineers could hand Applied Materials an advantage by testing a jointly developed memory process on a production line by late 2028. Reusing that work across factories could lower selling costs per tool, though qualification still leaves purchase orders uncertain.",
    "basis": "Compare factory trials with research confined to the EPIC center and Boise laboratories.",
    "date": "2026-03-10",
    "kind": "Scenario",
    "ref": "case"
  },
  "AMD": {
    "angle": "Oracle already supports successive Instinct chips. I expect its engineers can reuse enough deployment work to offer another generation by September 2028, giving AMD repeat hardware orders. Customers consolidating graphics and AI on Blackwell could leave those orders with NVIDIA.",
    "basis": "Compare a new commercial launch with Oracle stopping at MI355X.",
    "date": "2025-10-14",
    "kind": "Scenario",
    "ref": "case"
  },
  "AMGN": {
    "angle": "European clinics familiar with Repatha could start more newly eligible patients by mid-2028. Those prescriptions may lead to recurring sales, but a cumulative headcount can keep rising even when patients switch to a pill and refill revenue disappears.",
    "basis": "Compare cumulative worldwide use with Amgen’s roughly nine million patients, separately from current prescriptions.",
    "date": "2026-11-09",
    "kind": "Scenario",
    "ref": "case"
  },
  "AMZN": {
    "angle": "Amazon can afford to bring fresh delivery to more towns in 2027 if families add household goods to grocery orders. Sharing a stop cuts cost per item. The economics look worse if Walmart keeps the weekly shop and Amazon gets only occasional top-ups.",
    "basis": "Amazon disclosed more than 3,000 communities in December, so a later count of 3,500 alone may not establish expansion.",
    "date": "2026-12-08",
    "kind": "Scenario",
    "ref": "case"
  },
  "ANT": {
    "angle": "I expect engineering managers to reuse Claude Code instructions across software upgrades by mid-2028. Each repeat job requires less setup and could earn Anthropic another round of usage fees, unless teams already have equivalent rules working in Amazon Q.",
    "basis": "Compare repeat production migrations at additional teams with Salesforce’s reported project.",
    "date": "2026-11-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "APP": {
    "angle": "Game ads can reach shoppers before they search, giving retailers a reason to renew AppLovin campaigns through mid-2028. I’d look for first-time buyers to drive most extra purchases and for the profit on those orders to cover retailers’ advertising costs.",
    "basis": "Haus found a new-buyer majority in incremental impact, but the follow-up must measure purchases separately from revenue.",
    "date": "2026-06-18",
    "kind": "Scenario",
    "ref": "case"
  },
  "ARM": {
    "angle": "AWS customers already running Graviton face less work upgrading than teams switching from AMD. That installed base makes a successor in multiple regions plausible by late 2028, with extra royalties for Arm only if AWS deploys additional processors.",
    "basis": "Compare a new Graviton generation with expanding the existing Graviton5 lineup.",
    "date": "2026-06-30",
    "kind": "Scenario",
    "ref": "case"
  },
  "ASML": {
    "angle": "The strongest reason for a second foundry to adopt High NA lithography by late 2028 is the cost of repeatedly exposing the same layer. If existing scanners remain cheaper per usable chip, ASML could wait longer to recover development spending through new tool sales.",
    "basis": "Compare volume production outside Intel with continued use of multiple exposures on existing equipment.",
    "date": "2026-09-08",
    "kind": "Scenario",
    "ref": "case"
  },
  "ASX": {
    "angle": "ASE could start its panel line and still lose money on early orders. Accelerator designers may keep repeat batches on wafers if warped panels spoil too many packages, leaving fewer good units to cover equipment costs.",
    "basis": "Compare the automated panel demonstration with commercial production in consecutive quarters.",
    "date": "2026-05-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "AUTO.L": {
    "angle": "I expect a recovery in used-car inventory to restore paid slots faster than a simple price increase would. Small dealers have more reason to pay for visibility on slow-moving cars. If cheaper franchise accounts take those slots instead, revenue per dealer could disappoint again.",
    "basis": "The September half saw monthly revenue per retailer rise only 1%.",
    "date": "2026-11-05",
    "kind": "Reported",
    "ref": "counter"
  },
  "AVGO": {
    "angle": "Switch makers can pitch Tomahawk 6 to buyers who want to keep familiar Ethernet management tools. That should win Broadcom more switch customers in 2027 and chip orders with each production run, though NVIDIA Spectrum offers similar convenience.",
    "basis": "Compare purchasable systems beyond Edgecore with Broadcom’s existing production shipments.",
    "date": "2026-03-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "AXON": {
    "angle": "Fort Collins officers may already use Draft One on the easiest calls. If noisy patrol recordings keep its share of 2027 reports near a quarter, supervisors will have little reason to buy more licenses and Axon could face extra support costs.",
    "basis": "Fort Collins used Draft One on roughly a quarter of reports through October 15, 2026.",
    "date": "2026-10-15",
    "kind": "Reported",
    "ref": "case"
  },
  "BKNG": {
    "angle": "Travelers managing reservations in Booking’s app may return there for their next trip, saving search advertising costs by next September. Direct share could also rise for a worse reason if Marriott wins guests who previously found Booking through ads.",
    "basis": "Compare the direct share of consumer room nights over four quarters with the previous mid-60% range.",
    "date": "2026-11-03",
    "kind": "Scenario",
    "ref": "case"
  },
  "BKR": {
    "angle": "I expect another LNG operator to favor Baker Hughes for expansion by mid-2028 because crews can reuse spares and maintenance routines. Repeat equipment orders could bring years of service work unless the engineering contractor selects a competing compressor.",
    "basis": "Compare a second operator’s repeat award with LNG Canada remaining the only example here.",
    "date": "2026-11-30",
    "kind": "Scenario",
    "ref": "case"
  },
  "CARG": {
    "angle": "I expect dealers to pay more for shoppers who have already compared financing. A smaller audience can still generate better sales leads. If dealers cannot trace more completed sales to CarGurus, they will cut package sizes before cancelling outright.",
    "basis": "Lead quality vs the Q3 decline in monthly US visitors.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "counter"
  },
  "CCEP": {
    "angle": "Grigny’s glass line could cut French freight bills even if restaurants order the same number of bottles. I’d look for hospitality groups clustering regular returns by September 2028, since sparse pickups and lost bottles could erase the savings from local filling.",
    "basis": "Compare denser return routes with shifting existing deposit volumes between bottling plants.",
    "date": "2025-05-22",
    "kind": "Scenario",
    "ref": "case"
  },
  "CDNS": {
    "angle": "Software teams could become a second source of demand for Cadence emulators. If more edge chip designers follow Skymizer by September 2028, developers testing drivers before fabrication could compete with hardware teams for machine time and prompt extra purchases.",
    "basis": "Compare wider developer adoption with existing hardware teams simply sharing spare Palladium capacity.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "CECO": {
    "angle": "I expect industrial customers to order adjacent equipment during a planned shutdown because another shutdown is expensive. That could keep bookings ahead of shipments. If the backlog runs off faster than customers add work, apparent demand will leave little repeat cash.",
    "basis": "New orders vs revenue recognized from the existing backlog.",
    "date": "2026-11-09",
    "kind": "Scenario",
    "ref": "counter"
  },
  "CEG": {
    "angle": "Microsoft has committed to buy Crane’s output, but nuclear regulators still control when sales can start. If approvals slip past late 2028, Constellation could carry restart costs for longer without power receipts despite securing the grid connection rights.",
    "basis": "Constellation reported transferring Eddystone’s grid rights while listing regulatory approvals as a condition for power delivery.",
    "date": "2026-11-09",
    "kind": "Reported",
    "ref": "case"
  },
  "CMCSA": {
    "angle": "The free year makes it cheap to try Xfinity Mobile as a spare line. Broadband households may keep it for simpler billing in 2027, but a cancellation when charges begin leaves Comcast with acquisition costs and little recurring revenue.",
    "basis": "Compare paid conversions with the nearly 18% broadband penetration figure. A higher line count alone cannot establish paid retention.",
    "date": "2026-10-22",
    "kind": "Scenario",
    "ref": "case"
  },
  "COST": {
    "angle": "I expect frequent Costco shoppers to keep upgrading as rewards accumulate. Executive fees bring in cash upfront, but the next fiscal first quarter could disappoint if earlier shopping hours already persuaded most interested households and the remaining members rarely visit.",
    "basis": "Compare Executive members as a share of paid memberships with the latest quarter’s roughly 51.4%.",
    "date": "2026-12-16",
    "kind": "Scenario",
    "ref": "case"
  },
  "CPRT": {
    "angle": "Specialist bids could persuade insurers to send Copart more unusual wrecks next October. Higher international volume would spread yard costs over more auctions, though an insurer choosing IAA, as in British Columbia, puts those cars beyond Copart’s reach.",
    "basis": "Compare international service units with October 2026, when volume helped lift service revenue.",
    "date": "2026-12-09",
    "kind": "Scenario",
    "ref": "case"
  },
  "CRWD": {
    "angle": "Security chiefs can now choose Falcon monitoring at renewal without replacing Defender across every laptop. I expect some to switch by September 2028, adding subscription revenue for CrowdStrike even if Microsoft keeps the endpoint contract. Sentinel remains the easiest way to stay with one supplier.",
    "basis": "Compare named deployments retaining Defender with technical support alone.",
    "date": "2026-03-23",
    "kind": "Scenario",
    "ref": "case"
  },
  "CRWV": {
    "angle": "I would still pass. Buyers may reserve scarce computing time today, then press for lower rates as new chips arrive in 2027. CoreWeave owes the financing payments even if older equipment becomes harder to rent.",
    "basis": "CoreWeave expected more than $10.5 billion in customer prepayments and deposits over the three months following the Q3 earnings call. That was an expectation for receipts.",
    "date": "2026-12-07",
    "kind": "Reported",
    "source": "https://investors.coreweave.com/news/news-details/2026/CoreWeave-Advances-Financing-Strategy-to-Fund-Existing-Backlog-Through-2027/"
  },
  "CSCO": {
    "angle": "Cisco’s best opening is with cloud operators mixing hardware suppliers who want to replace optics independently. I expect some to put G300 switches into service by mid-2028, but bundling network purchases with NVIDIA accelerators could deny Cisco repeat orders.",
    "basis": "Compare live G300 networks with initial shipments, keeping older P200 deployments separate.",
    "date": "2026-10-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "CSX": {
    "angle": "I’d discount CSX’s intermodal lead until trucking capacity eases. If shippers stay with rail through September 2027, fuller trains could spread crew costs across more containers. A return to trucking would leave that saving short-lived.",
    "basis": "CSX reported faster intermodal than total volume growth during a period of tight trucking capacity.",
    "date": "2026-10-21",
    "kind": "Reported",
    "ref": "case"
  },
  "CTAS": {
    "angle": "Cintas has a cheap route to repeat safety sales if plant managers add protective equipment dispensers along an existing first-aid route. A second customer expanding by mid-2028 would make it easier to see refill profit covering machine and delivery costs.",
    "basis": "Test whether Modula’s second machine reflects repeatable demand or a one-off factory expansion.",
    "date": "2026-12-21",
    "kind": "Scenario",
    "ref": "case"
  },
  "DASH": {
    "angle": "I expect longtime DoorDash shoppers to order groceries more often next September as more stores can fill a complete list. Repeat baskets spread acquisition costs over more orders. Instacart could capture the weekly shop by rebuilding familiar carts automatically.",
    "basis": "Compare orders per established customer with the same groups a year earlier, excluding gains from new signups.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "DDOG": {
    "angle": "A dashboard showing idle chips may be the limit of Datadog’s role. Unless cloud operators use its data to reassign work by September 2028, they could leave that job to NVIDIA and trim paid monitoring to save money.",
    "basis": "Compare Hyperbolic’s documented monitoring with customers actually moving workloads based on those readings.",
    "date": "2026-04-22",
    "kind": "Scenario",
    "ref": "case"
  },
  "DTM": {
    "angle": "I expect producers to reserve routes before new wells start flowing. That can raise fees even with flat throughput, but added compressor and maintenance costs will absorb some of the benefit. I would pay for contracted capacity only after those costs.",
    "basis": "Contracted transport fees vs higher operating and maintenance costs.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "counter"
  },
  "EXC": {
    "angle": "Solar developers accepting limits on grid exports could help ComEd connect more capacity by late 2028 without costly upgrades. That could conserve cash upfront while leaving Exelon with fewer new assets on which regulators might allow a return.",
    "basis": "Compare faster connections under output limits with projects waiting for network upgrades.",
    "date": "2025-04-22",
    "kind": "Scenario",
    "ref": "counter"
  },
  "FANG": {
    "angle": "Diamondback’s drilling teams can spread surface costs over more rock by extending horizontal wells. I’d expect modest savings through September 2027 only if crews drill longer wells in comparable fields. A shift toward easier acreage could flatter the average.",
    "basis": "Compare nine-month completed lengths with the prior nine-month average, below the unusually long September quarter.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "case"
  },
  "FAST": {
    "angle": "Fastenal can install more machines and still earn less per stop if factories simply divide the same supplies among more dispensers. I’d favor sites where purchasing managers transfer replenishment from competing vendors, adding orders to existing routes through September 2027.",
    "basis": "Compare the next installations with a scenario where total purchases per facility stay flat.",
    "date": "2026-10-14",
    "kind": "Scenario",
    "ref": "case"
  },
  "FER": {
    "angle": "Drivers choosing free lanes could force Ferrovial to spend cash sooner at Golden Triangle. Sustained congestion by late 2028 could trigger construction well ahead of the deadline, while extra toll income still depends on drivers choosing the paid alternative.",
    "basis": "The concession must complete the ramps by January 2035 even if the speed trigger never fires. Construction alone cannot establish why work began.",
    "date": "2026-05-08",
    "kind": "Reported",
    "ref": "case"
  },
  "FRMI": {
    "angle": "A buyer short of power may sign early to reserve the site. I still expect the tenant to push delay costs back onto Fermi. A binding commitment with deposits at risk would be worth far more than another increase in proposed megawatts.",
    "basis": "A prospective tenant vs the earlier TensorWave termination.",
    "date": "2026-11-12",
    "kind": "Scenario",
    "ref": "counter"
  },
  "FRVO": {
    "angle": "I think the first wells will prove technically useful before shareholders earn an adequate return. Missing approvals can keep an otherwise viable plant from billing customers while drilling costs continue. Earlier permission to operate would change that timing.",
    "basis": "Generating capacity installed vs capacity cleared for commercial use.",
    "date": "2026-11-10",
    "kind": "Scenario",
    "ref": "counter"
  },
  "FTNT": {
    "angle": "Branch operators already using Fortinet switches have a reason to try its centrally managed security by September 2028. Avoiding technician visits helps customers, but Fortinet needs recurring service profit to offset any hardware profit lost where Fortinet would have supplied the firewall.",
    "basis": "Compare a working network of firewall-free branches with the FortiLink SASE launch announcement.",
    "date": "2026-10-27",
    "kind": "Scenario",
    "ref": "case"
  },
  "G24.DE": {
    "angle": "I expect agents with hard-to-sell listings to keep paying for promotion. But a shift toward larger developers can raise average spend even if the same agency downgrades. Repeat package upgrades at smaller agencies would justify paying a premium.",
    "basis": "German professional revenue per customer vs a changing developer mix.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "counter"
  },
  "GEHC": {
    "angle": "Hospital buyers can study Essen’s staffing and scheduling before committing to StarGuide GX by mid-2028. Evidence that the scanner fits an existing shift could help GE win equipment sales and later service contracts before rivals secure replacement budgets.",
    "basis": "Compare completed installations at additional hospitals with Essen as the first reference site.",
    "date": "2026-07-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "GILD": {
    "angle": "Clinicians moving patients from Genvoya to Biktarvy in 2027 could protect Gilead’s prescription base. The profit gain is limited to the difference between the two treatments unless the alternative was losing the patient to a competitor.",
    "basis": "Compare subsequent reports of internal switches with the September filing, distinguishing transfers from new patients.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "GM": {
    "angle": "Commuting routes should decide whether Super Cruise retains weekly users in 2027. Drivers who can use it most mornings have a reason to pay for renewal, while occasional highway use could sustain monthly figures without much subscription income.",
    "basis": "Compare weekly use with the prior majority of drivers, keeping the driver population consistent.",
    "date": "2026-04-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "GOOGL": {
    "angle": "I expect planning to gain share within AI Mode in 2027 because travelers can refine an itinerary without reentering dates. Google benefits if hotels pay for those visits. Extra follow-up questions alone could raise computing costs without selling another click.",
    "basis": "Google previously reported that planning searches outpaced all AI Mode searches over six months.",
    "date": "2026-05-19",
    "kind": "Scenario",
    "ref": "case"
  },
  "GTN": {
    "angle": "I expect close local races to matter more than national campaign budgets. When two campaigns need the same time slot, Gray can charge more with little extra cost. If spending moves to streaming, lenders may absorb most of the remaining gain.",
    "basis": "The 2024 presidential cycle earned less political revenue than the 2022 midterms.",
    "date": "2026-11-06",
    "kind": "Reported",
    "ref": "counter"
  },
  "HEM.ST": {
    "angle": "I expect delayed fees to bring some revenue back when homes sell. But sellers with the least chance of closing may be the ones choosing deferred payment. That selection effect could leave cash below what the headline price per listing suggests.",
    "basis": "November revenue per paid listing rose 11% as net sales fell 26%.",
    "date": "2026-12-14",
    "kind": "Reported",
    "source": "https://www.hemnetgroup.se/en/media/press-releases/2026/net-sales-and-listing-volumes-for-november-2026/"
  },
  "HLT": {
    "angle": "I expect more Spark hotels to open in 2027 because owners can reach Hilton loyalty members without staffing a full-service property. Each conversion starts generating franchise fees, though owners choosing IHG’s Garner deny Hilton that revenue.",
    "basis": "Measure open hotels against 300 operating locations, excluding projects under development.",
    "date": "2026-12-08",
    "kind": "Scenario",
    "ref": "case"
  },
  "HON": {
    "angle": "Honeywell could earn more per synthetic fuel plant if developers buy modular engineering alongside carbon capture equipment. A second selection by mid-2028 would matter most if the developer funds design work early, bringing cash in before full construction begins.",
    "basis": "Compare a funded engineering package with a technology selection that never progresses beyond a study.",
    "date": "2026-11-18",
    "kind": "Scenario",
    "ref": "case"
  },
  "HONA": {
    "angle": "An airline replacing a whole fleet can simplify maintenance by choosing Honeywell for both cockpit systems and auxiliary power. A repeat of IndiGo’s joint selection by mid-2028 could give Honeywell two streams of spare parts sales on each aircraft.",
    "basis": "Compare joint awards with airlines buying avionics and power units separately.",
    "date": "2026-08-05",
    "kind": "Scenario",
    "ref": "case"
  },
  "HPQ": {
    "angle": "My best case is a brief margin recovery while retailers sell through old stock. Once competitors reset prices, buyers should capture most of the saving. Printing supplies would have to stabilize for HP to retain a lasting gain.",
    "basis": "Lower memory cost vs rival PC makers passing savings to buyers.",
    "date": "2026-11-24",
    "kind": "Scenario",
    "ref": "case"
  },
  "IDXX": {
    "angle": "A second inVue in a busy practice could split the same sample volume across two machines. I’d give more weight to vets bringing smear tests in-house for the first time by late 2027, since fresh consumable orders can repay installation and training costs.",
    "basis": "Compare placements at new practices with extra instruments serving existing patients.",
    "date": "2026-11-02",
    "kind": "Scenario",
    "ref": "case"
  },
  "INTC": {
    "angle": "Dell could keep Intel in premium XPS laptops yet steer graphics buyers to NVIDIA. I’d look for a large successor using integrated Arc alone by mid-2028, where avoiding a separate graphics chip could let Intel defend processor pricing.",
    "basis": "Compare a large integrated-only XPS configuration with Dell moving high-end graphics workloads to a rival platform.",
    "date": "2026-01-06",
    "kind": "Scenario",
    "ref": "case"
  },
  "INTU": {
    "angle": "I expect accountants to steer more clients with several entities toward Enterprise Suite through mid-2028. The upside depends on those firms also moving payments. A discounted upgrade that leaves processing elsewhere protects retention but earns few extra fees.",
    "basis": "Q1 segment revenue rose from $2,674 million to $3,083 million. Payments revenue increased $62 million. Management cited higher volume per customer as one contributor. That increase is already in Q1.",
    "date": "2026-11-19",
    "kind": "Reported",
    "source": "https://www.sec.gov/Archives/edgar/data/896878/000089687826000045/intu-20261031.htm"
  },
  "ISRG": {
    "angle": "Pulmonologists can fill unused Ion procedure slots by routing more lung biopsies to existing machines. If procedures outpace fleet additions through September 2027, Intuitive could sell more disposable supplies per robot without paying to install another system.",
    "basis": "Compare increasing cases per Ion with hospitals adding robots while splitting referrals with Monarch.",
    "date": "2026-10-21",
    "kind": "Scenario",
    "ref": "case"
  },
  "KDP": {
    "angle": "Alta owners can finish their K-Cups before trying pressed coffee rounds. That flexibility should attract more roasters in 2027, but it also lets households postpone switching, delaying the recurring sales Keurig needs to recover launch costs.",
    "basis": "Compare brands actually shipping rounds with the launch catalog, leaving existing K-Cup choices out.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "KLAC": {
    "angle": "Package makers have a reason to pay KLA for an extra inspection before stacking expensive chips. Catching defects earlier could justify another tool and years of service fees by September 2028, unless Onto wins that specific production step.",
    "basis": "Compare an additional paid factory checkpoint with customers simply running more packages through existing tools.",
    "date": "2026-08-06",
    "kind": "Scenario",
    "ref": "case"
  },
  "KMB": {
    "angle": "Kimberly-Clark’s best chance to gain professional share by next September comes when facilities managers replace dispensers across buildings. Winning the installation can secure years of refill orders, while existing Tork systems make individual accounts expensive to dislodge.",
    "basis": "Compare North American professional share with the previous September quarter, when Kimberly-Clark reported gains.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "case"
  },
  "LFTO": {
    "angle": "I expect game publishers to move budgets toward placements that attract players who pay again. A reporting change could make this harder to verify. Rising sales without returning publisher budgets would be weak evidence of a lasting gain.",
    "basis": "Reported advertising growth vs repeat budgets from existing publishers.",
    "date": "2026-11-12",
    "kind": "Scenario",
    "ref": "counter"
  },
  "LIN": {
    "angle": "Linde can keep selling gas in Phoenix while earning little on its expansion. If the chipmaker postpones opening new fabrication lines, Linde may still be funding equipment by late 2028 without the additional gas deliveries needed to repay that investment.",
    "basis": "Compare one newly operating air separation unit with continued supply from the original three.",
    "date": "2026-07-31",
    "kind": "Scenario",
    "ref": "case"
  },
  "LITE": {
    "angle": "Once cloud engineers validate control software for Lumentum’s R300, they can reuse it across clusters. Power savings could justify repeat switch purchases by September 2028, but operators upgrading individual links may leave existing switches in place.",
    "basis": "Compare repeat production deployments at one operator with samples distributed across several operators.",
    "date": "2025-03-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "LRCX": {
    "angle": "A memory producer adding Akara on a familiar production line could be more profitable for Lam than a first installation elsewhere. By mid-2028, repeat installations could spread existing qualification work across more tools and add service revenue at the same site.",
    "basis": "Compare installed memory tools with repeat orders still awaiting delivery or acceptance.",
    "date": "2026-10-21",
    "kind": "Scenario",
    "ref": "case"
  },
  "MANU": {
    "angle": "I expect sponsors to value year-round access to fans even if match results fluctuate. A larger contract may still leave little for owners if wages and financing costs rise at renewal. The club needs repeat deals without a matching increase in payroll.",
    "basis": "Sponsor renewals vs the latest quarterly sponsorship decline.",
    "date": "2026-11-19",
    "kind": "Scenario",
    "ref": "counter"
  },
  "MAR": {
    "angle": "Owners renovating existing hotels can reach Marriott loyalty members sooner by switching brands than by building another property. That should keep conversions prominent through next September and bring forward fee income for Marriott unless Hilton wins the owner.",
    "basis": "Conversions supplied over two fifths of recent openings, and a weaker construction pipeline alone could raise that share.",
    "date": "2026-11-02",
    "kind": "Scenario",
    "ref": "case"
  },
  "MDLN": {
    "angle": "Hospital purchasing teams can put lab supplies on trucks Medline already sends to their wards. Repeating the CoxHealth expansion by September 2028 could raise profit per delivery, unless outside laboratory managers take control of ordering and keep specialist distributors.",
    "basis": "Compare adding laboratory orders at existing hospitals with retaining only general supply contracts.",
    "date": "2026-07-31",
    "kind": "Scenario",
    "ref": "case"
  },
  "MDLZ": {
    "angle": "Oreo offers studios a way to reach fans in familiar grocery aisles, making another international promotion plausible in 2027. Mondelez can spread design costs across markets, but replacing ordinary packs with licensed ones could leave less profit after royalties.",
    "basis": "Compare a new release across several markets with the BTS campaign remaining a one-off.",
    "date": "2026-09-15",
    "kind": "Scenario",
    "ref": "case"
  },
  "MELI": {
    "angle": "Brazilian sellers choosing to stock nearby Metro warehouses could put more parcels within two days of buyers in early 2028 and cut delivery cost per stop. I’d watch for shoppers choosing slower free shipping, which can fill routes without improving speed.",
    "basis": "MercadoLibre reported record shipments per route alongside improving economics for slower free deliveries in Brazil.",
    "date": "2026-11-04",
    "kind": "Reported",
    "ref": "case"
  },
  "META": {
    "angle": "I expect small merchants to choose Meta’s Business Agent in 2027 when overnight replies turn inquiries into orders. Better conversion could justify spending more on ads that start chats. Merchants using Intercom on WhatsApp could achieve the same result without adopting Meta’s agent.",
    "basis": "Compare businesses using Meta’s own agent on WhatsApp and Messenger with the million-plus reported in June.",
    "date": "2026-06-03",
    "kind": "Scenario",
    "ref": "case"
  },
  "MITK": {
    "angle": "I expect banks to add fraud checks as losses become more concentrated in the remaining checks. That can raise revenue per bank even as transaction counts shrink. I would discount the earlier pace if banks instead bundle controls with existing software.",
    "basis": "Fraud and Identity subscription revenue rose 18% in the September quarter versus 24% for the full year.",
    "date": "2026-12-10",
    "kind": "Reported",
    "ref": "counter"
  },
  "MNST": {
    "angle": "I expect unit shipments across Monster’s energy drinks segment to rise by September 2027 if repeat orders keep coolers stocked. An extra shelf position could prevent lost sales without adding delivery stops, unless buyers reserve it for Alani Nu launches.",
    "basis": "Compare segment case volume with the prior September quarter, holding price changes out of the test.",
    "date": "2026-11-06",
    "kind": "Scenario",
    "ref": "case"
  },
  "MPWR": {
    "angle": "Crowded accelerator boards favor power modules beneath the processor. I’m less convinced that Monolithic captures the orders by late 2028. A designer choosing Infineon before freezing the board layout could lock Monolithic out of every production unit.",
    "basis": "Management described broader module adoption, which need not produce another named Monolithic board win.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "MRNA": {
    "angle": "Pharmacy buyers could list mFLUSIVA nationally yet keep it on special order locally. Unless chains routinely stock it for walk-ins next flu season, Moderna may sell too few doses to cover launch discounts and the cost of unused inventory.",
    "basis": "Compare routine availability at two national chains with appointment listings that still require special orders.",
    "date": "2026-11-06",
    "kind": "Scenario",
    "ref": "case"
  },
  "MRVL": {
    "angle": "Cable makers can keep copper economical on short rack connections by using Marvell chips to preserve signal quality. I expect a commercial cable by mid-2028, unless cloud buyers specify Credo directly and shut Marvell out of repeat orders on those designs.",
    "basis": "Compare a shipping cable containing the newer Alaska A chip with today’s engineering samples.",
    "date": "2026-10-13",
    "kind": "Scenario",
    "ref": "case"
  },
  "MSFT": {
    "angle": "Recurring tasks moving beyond trials should lead more employers to spend Copilot credits over the next two reported quarters. The catch is billing. Teams can automate eligible work under existing licenses, adding computing costs without paying Microsoft another dollar.",
    "basis": "Compare customers consuming credits each quarter with the preceding quarter, without extrapolating September’s sharp increase.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "MSTR": {
    "angle": "Corporate data teams could pay for Mosaic while keeping their existing dashboards, giving Strategy subscription income beyond its own reporting software. Even several deployments by late 2028 would tell me little about group earnings while changes in bitcoin value dominate the accounts.",
    "basis": "Strategy’s reported third-quarter digital asset gain roughly equaled its entire operating income.",
    "date": "2026-10-29",
    "kind": "Reported",
    "source": "https://www.sec.gov/Archives/edgar/data/1050446/000105044626000047/mstr-20261029x8kxex9912.htm"
  },
  "MTZ": {
    "angle": "I expect utilities to bring forward work on shared lines even if an individual data center slips. MasTec can keep crews busy across customers. A rising backlog would mean less if the new awards let customers defer work without paying.",
    "basis": "Firm construction orders vs service agreements without minimum purchases.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "counter"
  },
  "MU": {
    "angle": "Accelerator designers could favor faster memory at today’s capacity if denser stacks run too hot. Even if Micron ships higher capacity stacks by mid-2028, the price premium must cover the cost of discarding more chips when an assembled stack fails.",
    "basis": "Micron identified 36GB HBM4 as its volume production baseline for Vera Rubin.",
    "date": "2026-03-16",
    "kind": "Reported",
    "ref": "case"
  },
  "NBIS": {
    "angle": "Microsoft has already chosen Nebius, but the shift to fuel cells in New Jersey still threatens rental income. If the site operator misses its revised schedule, a further delay beyond Q2 could push billing into the second half of 2027.",
    "basis": "Nebius scheduled the remaining Microsoft capacity in New Jersey for the second quarter of 2027.",
    "date": "2026-11-12",
    "kind": "Guidance",
    "page": 10,
    "ref": "case"
  },
  "NFLX": {
    "angle": "Returning series should keep most ad-plan members watching weekly through 2027. Advertisers can reach the same viewers between premieres, giving Netflix more chances to sell ads against shows it has already paid to produce.",
    "basis": "Compare weekly participation with the prior 80% threshold, since estimated monthly reach can rise on occasional viewing.",
    "date": "2026-05-13",
    "kind": "Scenario",
    "ref": "case"
  },
  "NVDA": {
    "angle": "Cloud providers risk losing customers who want to run existing software on Rubin without changing vendors. That pressure should draw more providers into selling Rubin access in 2027, creating hardware orders for NVIDIA unless providers steer customers toward their own chips.",
    "basis": "AWS and Oracle already offer Rubin, so the test requires two other providers to open orders after December 24.",
    "date": "2026-12-01",
    "kind": "Scenario",
    "ref": "case"
  },
  "NXPI": {
    "angle": "Volkswagen’s choice of controller for each vehicle zone matters more to NXP than the first design win. Reusing one chip family across several zones by late 2028 could lift revenue per car while spreading engineering costs over more units.",
    "basis": "Compare production use in two distinct zones with a single placement in the same car.",
    "date": "2026-10-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "NXST": {
    "angle": "I expect Nexstar to protect distribution fees by negotiating several local markets together. Acquired stations can make that leverage look stronger than it is. Subscriber losses or higher programming fees could still consume the gain on the original stations.",
    "basis": "Distribution growth from acquired stations vs the same stations a year earlier.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "counter"
  },
  "ORA": {
    "angle": "I expect batteries to earn from short price spikes that a steady-output plant cannot fully capture. The recovery of generation at Puna raises the comparison. If competing storage reduces peak spreads, the extra battery investment may earn little.",
    "basis": "Battery storage growth vs generation recovering after the Puna outage.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "counter"
  },
  "ORCL": {
    "angle": "The Watch reflects how much of the build Oracle must fund itself. Advance payments can close a financing gap in FY2027 while leaving less cash to collect during service. I would want receipts from live capacity to cover more of the next installation.",
    "basis": "Oracle reported a $24.4 billion Q2 cash deficit after capital expenditure. Its approximately $40 billion of contracted customer advances extends through the second half of FY2028.",
    "date": "2026-12-14",
    "kind": "Reported",
    "source": "https://www.oracle.com/news/announcement/q2fy27-earnings-release-2026-12-14/"
  },
  "ORLY": {
    "angle": "Repair shops lose money when a car occupies a bay waiting for parts. That favors more O’Reilly locations through September 2027, though a nearby AutoZone can erase the delivery advantage and leave O’Reilly with cash tied up in duplicate inventories.",
    "basis": "Compare net openings through September 2027 with the previous nine months through September 2026.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "OSPN": {
    "angle": "I think banks will keep older authentication systems for regulated transactions while routing new logins to passkeys. The installed base can renew even as expansion slows. Broader paid fraud tools on the same accounts would weaken my reason to pass.",
    "basis": "September net retention of 105% vs the cost of replacing customers who leave.",
    "date": "2026-10-29",
    "kind": "Reported",
    "ref": "counter"
  },
  "OVH.PA": {
    "angle": "I expect European buyers to put regulated records with a local provider before moving everyday workloads. Attaching backups and recovery services could produce more recurring cash than the initial server rental. A second provider kept for compliance alone may stay small.",
    "basis": "Locally hosted production workloads vs low-cost trial accounts.",
    "date": "2026-10-20",
    "kind": "Scenario",
    "ref": "counter"
  },
  "PANW": {
    "angle": "Government buyers may move response rules into Cortex XSIAM yet leave old monitoring contracts running. I’d look for agencies to cancel those contracts by late 2028 before assuming Palo Alto can capture the freed budget at renewal.",
    "basis": "Compare documented retirements with authorization or migration alone, since neither establishes displacement.",
    "date": "2024-12-19",
    "kind": "Scenario",
    "ref": "case"
  },
  "PAYX": {
    "angle": "Higher insurance premiums could help Paychex meet its sales forecast with little change in covered workers. I’d look for payroll clients adding HR administration by May 2027, since those customers could bring recurring fees with less exposure to insurance claims.",
    "basis": "Paychex raised fiscal 2027 PEO and Insurance Solutions revenue guidance while keeping adjusted operating margin guidance unchanged.",
    "date": "2026-12-22",
    "kind": "Guidance",
    "source": "https://www.sec.gov/Archives/edgar/data/723531/000072353126000011/payx-ex99_1.htm"
  },
  "PCAR": {
    "angle": "Another TRP outlet could drain a nearby dealer’s parts counter while tying up cash in duplicate inventory. PACCAR stands to gain more by mid-2028 where independent repair shops switch their routine orders to TRP and existing distribution centers can supply them.",
    "basis": "Compare new customers with existing dealer sales moving to another storefront.",
    "date": "2026-10-27",
    "kind": "Scenario",
    "ref": "case"
  },
  "PDD": {
    "angle": "European makers can list existing stock on Temu without producing another unit. I’d give more weight to sellers adding shifts for repeat orders by late 2028, since reliable local supply could bring shoppers back and reduce promotional spending per purchase.",
    "basis": "Compare factories expanding output for Temu with merchants redirecting sales from other channels.",
    "date": "2026-10-14",
    "kind": "Scenario",
    "ref": "case"
  },
  "PEP": {
    "angle": "I’m skeptical that sugar-free drinks alone can restore North American beverage volume by September 2027. Shoppers trading one PepsiCo bottle for another leave delivery routes no fuller. Winning extra hydration purchases would spread truck costs across more cases.",
    "basis": "The recent trend improved, but volume still fell in both carbonated and noncarbonated drinks.",
    "date": "2026-10-08",
    "kind": "Scenario",
    "ref": "case"
  },
  "PLTR": {
    "angle": "Hospital managers can coordinate beds and nurses by putting schedulers in one room. Palantir earns a stronger renewal case if other hospitals use its software to reassign staff as beds open by late 2028, saving enough overtime to fund recurring fees.",
    "basis": "Compare Cleveland Clinic’s combined view with coordination through the hospital’s existing capacity system.",
    "date": "2024-02-14",
    "kind": "Scenario",
    "ref": "case"
  },
  "PROX.BR": {
    "angle": "I expect migration from copper to do more for cash than new household wins, but only once old equipment can be retired. If competition keeps plans cheap and Proximus runs both networks for longer, even rapid fiber adoption will disappoint owners.",
    "basis": "In Q3 fiber lines rose by 38,000 while total domestic internet lines rose by 5,000.",
    "date": "2026-10-30",
    "kind": "Reported",
    "ref": "counter"
  },
  "PYPL": {
    "angle": "Returning diners can skip card entry, giving restaurant chains a reason to add Venmo checkout in 2027. PayPal earns incremental fees if those orders move from outside processors, but shifting customers from its own checkout adds little.",
    "basis": "Compare newly verified wallet integrations with existing restaurant partners, excluding ordinary card acceptance.",
    "date": "2026-04-15",
    "kind": "Scenario",
    "ref": "case"
  },
  "QCOM": {
    "angle": "BMW can reuse validated driving software to shorten testing on another model by September 2028. I’d expect that to help Qualcomm sell both hardware and software on the next model, but a local choice like Momenta could leave Qualcomm selling only the processor.",
    "basis": "Compare full Ride Pilot adoption beyond the 2026 range with another hardware-only selection.",
    "date": "2026-07-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "RBLX": {
    "angle": "I expect a smaller group of older players to spend more on persistent games. That could lift bookings per user while the cost of serving free players keeps rising. More repeat payers would be much stronger evidence than a few larger purchases.",
    "basis": "Bookings per user vs the year-over-year decline in daily paying accounts.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "counter"
  },
  "REA.AX": {
    "angle": "I expect sellers to pay for prominence where competing homes take longer to sell. But fewer listings in higher-priced cities can erase that gain in the national average. Compare the same upgrade in the same city before paying for pricing power.",
    "basis": "Revenue per listing vs the change in listings across Australian cities.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "counter"
  },
  "REGN": {
    "angle": "Dermatologists switching patients off Dupixent could erase much of the benefit of new eczema prescriptions. I’d focus on whether repeat treatment across other diseases expands the active patient base by late 2027 and adds refill profit for Regeneron.",
    "basis": "Regeneron reported over 1.5 million people on treatment across nine diseases in the third quarter.",
    "date": "2026-10-30",
    "kind": "Reported",
    "ref": "case"
  },
  "RKLB": {
    "angle": "Synspective may pay Rocket Lab for precise orbital placement when a shared launch would leave a gap in radar coverage. Repeated Electron deliveries through September 2028 could spread launch crew costs over more flights, even if SpaceX carries less urgent satellites.",
    "basis": "Compare dedicated Electron deliveries with constellation expansion using shared flights.",
    "date": "2026-11-27",
    "kind": "Scenario",
    "ref": "case"
  },
  "RMBS": {
    "angle": "I expect memory makers to buy more interface components per server as speeds rise. A delayed customer qualification would leave more cash in unfinished inventory. Reorders after acceptance would make this worth more than the initial inventory build.",
    "basis": "Growth in work in progress vs accepted chips shipped to memory customers.",
    "date": "2026-10-26",
    "kind": "Scenario",
    "ref": "counter"
  },
  "ROP": {
    "angle": "Acquisitions can cost Roper a Costpoint customer when the buyer chooses one ledger for the combined business. By September 2028 I’d look for contractors moving acquired teams onto Costpoint, adding paid users without the cost of landing a new customer.",
    "basis": "Compare Peraton’s decision to keep Costpoint with a buyer standardizing on Unanet.",
    "date": "2022-10-17",
    "kind": "Scenario",
    "ref": "case"
  },
  "ROST": {
    "angle": "I expect management to favor Ross over dd’s for new leases through the next fiscal third quarter. A wider apparel range could attract enough households to cover rent sooner, but expansion into new regions could explain the choice by itself.",
    "basis": "Compare gross openings by banner, since Ross’s prior lead establishes deployment preferences without establishing superior store profits.",
    "date": "2026-12-07",
    "kind": "Scenario",
    "ref": "case"
  },
  "SBGI": {
    "angle": "I expect sports to protect carriage fees while households keep cancelling bundles. If leagues capture higher rates at renewal, the stations could retain revenue without gaining the cash needed to reduce debt. I would pass until that split improves.",
    "basis": "Higher rates per subscriber vs fewer households paying for local stations.",
    "date": "2026-11-04",
    "kind": "Scenario",
    "ref": "counter"
  },
  "SBUX": {
    "angle": "I expect shorter, predictable waits to bring commuters back to Starbucks in most of the next four quarters. Extra orders during a staffed shift can lift profit, but customers displaced by nearby closures could make surviving stores look busier without increasing total sales.",
    "basis": "Compare US transaction gains with last quarter’s improvement, allowing for transfers between stores.",
    "date": "2026-10-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "SHOP": {
    "angle": "Shopify earns more from a physical expansion when online merchants replace their registers and route card payments through Shopify. By mid-2028, retailers keeping Square and syncing inventory separately could leave Shopify with little extra profit from in-store sales.",
    "basis": "Compare paid Shopify checkout across stores with inventory synchronization alone.",
    "date": "2026-11-30",
    "kind": "Scenario",
    "ref": "case"
  },
  "SIVE.ST": {
    "angle": "I expect some customers to reach production, but the supplier has to fund engineering work before those customers place repeat orders. The longer qualification takes, the more of the eventual upside could go to whoever finances the gap.",
    "basis": "Volume production vs the recent decline in photonics sales.",
    "date": "2026-11-30",
    "kind": "Scenario",
    "ref": "counter"
  },
  "SMID": {
    "angle": "I expect the best returns when barriers move directly from one nearby highway job to another. A contract win far away can lift revenue while transport and idle time reduce profit. Repeat rentals from the same yard would change my confidence.",
    "basis": "Rental days per barrier vs one strong quarter of project deliveries.",
    "date": "2026-11-16",
    "kind": "Scenario",
    "ref": "counter"
  },
  "SMWB": {
    "angle": "I expect customers to keep historical web data while testing cheaper tools for AI searches. That can preserve renewals yet reduce what teams spend on new seats. A paid AI product expanding existing contracts without more selling expense would challenge my Skip.",
    "basis": "Overall net retention reached 104% in Q3. Expansion alone is already in the base.",
    "date": "2026-11-17",
    "kind": "Reported",
    "ref": "case"
  },
  "SNDK": {
    "angle": "Server makers may stick with proven drives if checking endurance on Sandisk’s denser UltraQLC models delays a product launch. Winning production approval by mid-2028 could open recurring flash orders, but price cuts per terabyte could consume the profit from greater density.",
    "basis": "Compare server approval of denser UltraQLC drives with a demonstration that brings no orders.",
    "date": "2025-08-05",
    "kind": "Scenario",
    "ref": "case"
  },
  "SNPS": {
    "angle": "Intel’s certification cuts redesign risk, but outside chip teams may stick with Cadence. I’d want a designer to finish a 14A design using Synopsys by late 2028 before counting on repeat verification licenses for follow-on chips.",
    "basis": "The starting point is a certified workflow without evidence here of an external customer completing a design.",
    "date": "2026-07-27",
    "kind": "Scenario",
    "ref": "case"
  },
  "SONO": {
    "angle": "I expect some owners to add another room because their existing speakers work together. But that is a slower replacement cycle than a launch quarter suggests. More units per week without discounts would make repeat demand look more profitable.",
    "basis": "Fiscal 2026 included an extra week. Compare speakers sold per week.",
    "date": "2026-11-17",
    "kind": "Reported",
    "ref": "counter"
  },
  "SPCX": {
    "angle": "United could equip most of its fleet while leaving Starlink off long-haul aircraft. If maintenance planners prioritize smaller planes through mid-2028, SpaceX could collect fewer widebody service fees and take longer to recover the cost of adapting equipment for those aircraft.",
    "basis": "Compare widebody installations separately from the regional and narrowbody aircraft which make up most of United’s equipped fleet. The tracker updates over time.",
    "date": "2026-12-24",
    "kind": "Scenario",
    "ref": "counter"
  },
  "SPXC": {
    "angle": "I expect urgent cooling replacements to earn more per job than new installations because downtime is expensive. A shift toward lower-margin projects can still overwhelm that gain. Check how much equipment growth turns into service and replacement orders.",
    "basis": "HVAC margin fell from 24.4% to 23% despite strong sales growth in Q3.",
    "date": "2026-10-29",
    "kind": "Reported",
    "ref": "counter"
  },
  "SSP": {
    "angle": "I expect better audience measurement to soften the decline in local advertising. Advertisers may pay for reach only if it brings incremental customers. If new viewing figures simply relabel existing audiences, sports rights and debt service will consume the benefit.",
    "basis": "More measured viewers vs higher ad rates paid by advertisers.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "counter"
  },
  "STX": {
    "angle": "Server vendors can give Seagate a cheaper route beyond custom cloud installations by approving shingled Mozaic drives in standard systems. If each buyer still needs custom software work by September 2028, support costs could swallow the profit on smaller deployments.",
    "basis": "Compare complete server approvals with the existing Broadcom adapter listing.",
    "date": "2026-10-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "TER": {
    "angle": "Memory producers could avoid duplicating engineering work by carrying Magnum E2 test programs from engineering into factory production. Teradyne could earn repeat equipment sales by September 2028 if those savings outweigh any advantage Advantest offers on cost per chip tested.",
    "basis": "Compare factory orders for new memory interfaces with sales of engineering units alone.",
    "date": "2026-09-29",
    "kind": "Scenario",
    "ref": "case"
  },
  "TMUS": {
    "angle": "I favor further broadband additions over the next four quarters because movers can install T-Mobile without waiting for cable appointments. An extra subscriber can generate cash from spare tower capacity, but congested neighborhoods may be closed to orders altogether.",
    "basis": "Compare cumulative net additions with zero, following a positive third quarter.",
    "date": "2026-10-28",
    "kind": "Scenario",
    "ref": "case"
  },
  "TRI": {
    "angle": "A firmwide CoCounsel license could be vulnerable at renewal if partners send drafting work to Harvey. I’d look for lawyers carrying research directly into client documents by mid-2028, making it harder for procurement teams to cut Thomson Reuters seats.",
    "basis": "Compare routine use on active matters with a firmwide announcement of access.",
    "date": "2026-08-26",
    "kind": "Scenario",
    "ref": "case"
  },
  "TSLA": {
    "angle": "Tesla’s active FSD count could rise through September 2027 even if drivers seldom renew monthly plans. Upfront buyers count too, so I’d put more weight on drivers paying again after the first month when judging recurring software cash flow.",
    "basis": "Tesla’s reported 1.74 million active subscriptions included upfront purchases and excluded trials.",
    "date": "2026-10-21",
    "kind": "Reported",
    "ref": "case"
  },
  "TSM": {
    "angle": "TSMC’s N2 rollout already weighed on gross margin. Chip designers can avoid launch delays by reusing validated designs, but adding processor families in 2027 may do little to offset factory depreciation if each new design ships in small volumes.",
    "basis": "Compare N2 families actually shipping at year-end 2027 with year-end 2026, holding existing family volumes flat.",
    "date": "2026-10-15",
    "kind": "Scenario",
    "page": 3,
    "ref": "case"
  },
  "TTWO": {
    "angle": "Friends organizing games could draw late buyers into Grand Theft Auto VI between March and September 2027. Those copies should earn attractive profit against development costs already incurred, though launch bundles may have exhausted much of the console audience.",
    "basis": "Compare September cumulative sales with March sales of the same title, excluding the initial launch surge from the difference.",
    "date": "2026-11-20",
    "kind": "Scenario",
    "ref": "case"
  },
  "TXN": {
    "angle": "Flex can pitch automakers a charger with fewer conversion components. If that saving wins a vehicle program by late 2028, changing TI controllers would mean revalidating the software, helping TI retain chip sales through the production run.",
    "basis": "Compare a production award with the existing Flex demonstration remaining a prototype.",
    "date": "2026-12-15",
    "kind": "Scenario",
    "ref": "case"
  },
  "U": {
    "angle": "I expect studios to shift more money to Unity if its placement tools find players who make repeat purchases. Early growth could simply move old spending between products. Retaining larger budgets after the migration would be more valuable than the initial jump.",
    "basis": "Genuinely new ad budgets vs spending transferred from the discontinued network.",
    "date": "2026-11-05",
    "kind": "Scenario",
    "ref": "counter"
  },
  "VRTX": {
    "angle": "The bottleneck for Casgevy could move from collecting cells to booking infusions. If treatment centers schedule patients already waiting, Vertex could collect cash on more completed treatments in April through September 2027 even with flat new referrals.",
    "basis": "Compare completed infusions in those six months with October 2026 through March 2027, allowing for the delay after collection.",
    "date": "2026-11-02",
    "kind": "Scenario",
    "ref": "case"
  },
  "WAY": {
    "angle": "I expect hospitals to buy another denial-management tool before replacing a billing system. Shared claim histories reduce setup work and make an add-on attractive. If hospitals automate the same task internally, retention can stay high while expansion disappoints.",
    "basis": "Trailing net retention fell from 113.1% to 107.6% through September.",
    "date": "2026-11-02",
    "kind": "Reported",
    "ref": "counter"
  },
  "WDAY": {
    "angle": "Workday’s recruiting add-on looks vulnerable where hiring managers take days to define a job. If HiredScore users can show faster hiring through September 2028 under the same intake process, HR directors have a stronger reason to renew paid automation.",
    "basis": "Compare Capita’s faster hiring with employers removing delays through separate intake tools.",
    "date": "2026-02-12",
    "kind": "Scenario",
    "ref": "case"
  },
  "WDC": {
    "angle": "A cloud operator could buy fewer drives for the same storage once WD’s 40TB UltraSMR clears testing. Multiple customers ordering by mid-2028 would help spread launch costs, but WD needs higher profit per drive to offset the lost units.",
    "basis": "Compare replacing 32TB drives at fixed storage demand with customers adding fresh capacity.",
    "date": "2026-06-15",
    "kind": "Scenario",
    "ref": "case"
  },
  "WMT": {
    "angle": "Walmart’s best prospects for expanding half-hour delivery in 2027 are households near stores that can handle urgent purchases. A short drive can preserve profit on small baskets. Three-hour coverage alone says little about what a faster delivery would cost.",
    "basis": "Compare US household coverage with the roughly 60% already eligible for half-hour delivery.",
    "date": "2026-12-01",
    "kind": "Scenario",
    "ref": "case"
  },
  "XEL": {
    "angle": "Elbert County’s challenge to the Colorado Power Pathway route could delay service on the final sections beyond September 2028. If local approvals stall, Xcel could keep financing construction while it waits for regulators to allow recovery of that spending through rates.",
    "basis": "Compare both segments entering service with work proceeding only where permits are in place.",
    "date": "2026-06-10",
    "kind": "Scenario",
    "ref": "counter"
  },
  "YEXT": {
    "angle": "I expect chains to keep basic listing management while questioning how many locations need paid extras. Signing a few large customers can hide contraction in existing accounts. Renewals that expand across more locations would make me reconsider.",
    "basis": "Revenue retention was 98% in October for customers spending at least $50,000 a year.",
    "date": "2026-12-08",
    "kind": "Reported",
    "ref": "counter"
  },
  "YOU": {
    "angle": "I expect a long airport line to convert travelers more easily than it persuades them to renew. Faster government lanes could reduce repeat payments while enrollment costs persist. I would look at renewals after the first busy travel season.",
    "basis": "Net additions slowed from 551,000 in March to 145,000 in September quarters.",
    "date": "2026-11-04",
    "kind": "Reported",
    "ref": "counter"
  },
  "ZETA": {
    "angle": "I expect marketers to consolidate data and campaign tools when they can cut duplicate spending. That helps Zeta only if the combined bill grows. Customers acquired with another company can raise the count of large accounts without any genuine expansion.",
    "basis": "Purchased customer accounts vs expansion among existing marketing clients.",
    "date": "2026-11-09",
    "kind": "Scenario",
    "ref": "counter"
  }
};
  const guidanceCases={
  "2301.TW": {
    "benchmark": "LiteOn expects more than 40% in 2027. This is a threshold with no published midpoint.",
    "bridge": "Illustrative sensitivity. For every NT$100 of other revenue, LiteOn needs about NT$66.67 of AI sales to clear 40%. NT$70 gives a 41.2% share, while NT$60 gives 37.5%.",
    "date": "2026-10-30",
    "fail": "An FY2027 AI share at or below 40% would invalidate the view. Separate sourcing of backup batteries or faster sales outside AI could keep the share below the threshold.",
    "metric": "FY2027 AI-related revenue as a percentage of consolidated revenue",
    "source": "https://www.liteon.com/en/download/investor-conference/index/2026",
    "view": "I lean above 40%, in line with management. Cloud buyers adding battery backup alongside 110 kW power shelves could raise LiteOn’s sales per rack even if new power converters contribute only late in 2027."
  },
  "2454.TW": {
    "benchmark": "MediaTek guided to 45% plus or minus 1.5 percentage points, down from 46.3% in Q3.",
    "bridge": "Illustrative sensitivity. At NT$31.7 per US dollar, the US$2.5 billion accelerator forecast represents 36.7% of the NT$215.95 billion sales midpoint. Each extra percentage point of accelerator margin lost cuts group margin by 0.37 points, holding sales fixed.",
    "date": "2026-10-30",
    "fail": "A Q4 gross margin of 45% or higher would disprove this view. Prompt recovery of supplier costs through customer pricing could protect the midpoint.",
    "metric": "Q4 2026 consolidated gross margin (%)",
    "source": "https://www.mediatek.com/hubfs/MediaTek-Assets/Pdfs/Quarterly%20Earnings%20Release/2026/Quarterly%20Earnings%20Release-2026Q3/Transcript.pdf#page=4",
    "view": "I lean below 45%. MediaTek secured several substrate suppliers, but data center chips earn a lower gross margin than the group. If customers take extra shipments before price increases cover component costs, a successful launch could dilute margin more than planned."
  },
  "ADBE": {
    "benchmark": "Adobe guides to $7.30 billion–$7.35 billion, centered on $7.325 billion.",
    "bridge": "Adobe estimates the extra week adds $520 million. Subtract it once from the midpoint to get $6.805 billion against $6.87 billion in Q4. Illustratively, even a $40 million underlying drop gives $7.35 billion.",
    "date": "2026-12-09",
    "fail": "At Adobe’s estimated calendar benefit, a $65 million or larger underlying decline puts revenue at or below the midpoint.",
    "metric": "Fiscal Q1 2027 total revenue in US dollars",
    "source": "https://www.adobe.com/cc-shared/assets/investor-relations/pdfs/adbe-q4fy26-transcript.pdf#page=8",
    "view": "I lean above $7.325 billion. Adobe reported weaker conversion among individuals, but recurring Acrobat and creative subscriptions could keep sales close to Q4’s pace. The midpoint already allows a sequential decline once the extra week is stripped out."
  },
  "AMZN": {
    "benchmark": "Management guided to $28.5–$33.5 billion, a $31.0 billion midpoint, on net sales of $240–$247 billion.",
    "bridge": "Illustrative downside only. On last holiday quarter’s $31.492 billion shipping bill, one extra percentage point of shipping cost growth beyond plan costs about $315 million, taking operating income to roughly $30.69 billion if all else holds.",
    "date": "2026-10-29",
    "fail": "Q4 operating income at or above $31.0 billion rules out a net miss, even if shipping costs rise.",
    "metric": "Q4 2026 operating income (US$ billions)",
    "source": "https://www.sec.gov/Archives/edgar/data/1018724/000101872426000038/amzn-20260930xex991.htm",
    "view": "I lean slightly below $31 billion. Faster delivery makes it easier for households to split baskets. Amazon Now item volume rose, but if delivery stops grow faster than paid items, the extra handling erodes holiday profit. Combining nearby orders could offset that cost."
  },
  "ASX": {
    "benchmark": "ASE guided to a 100–200 basis point increase. The midpoint adds 150 basis points to the reported 30.6% Q3 margin, implying about 32.1%.",
    "bridge": "Illustrative sensitivity at the guided 12% ATM sales growth midpoint. Repeating the Q2 to Q3 gain of NT$0.47 in gross profit per additional NT$1 of sales gives a 32.4% margin. NT$0.40 gives 31.6%.",
    "date": "2026-10-29",
    "fail": "A Q4 ATM gross margin increase of 150 basis points or less would disprove the call. New machines sitting idle would erode the gain.",
    "metric": "Q4 2026 assembly, testing and materials (ATM) gross margin change from Q3, in basis points",
    "source": "https://mopsov.twse.com.tw/nas/STR/371120261029E001.pdf#page=13",
    "view": "I lean above a 150 basis point gain. Computing rose from 30% to 34% of ATM sales in Q3. More orders on equipment already in use could keep gross profit on each additional sales dollar close to Q3 levels."
  },
  "AVGO": {
    "benchmark": "Management expects about $38.7 billion of total revenue, including $26.0 billion of AI semiconductor sales.",
    "bridge": "Illustrative flat-sales case outside AI chips. Q4’s $35.4 billion less $22.3 billion leaves about $13.1 billion, versus $12.7 billion implied for Q1. Add $26 billion of AI chips to $13.1 billion and total sales reach $39.1 billion.",
    "date": "2026-12-09",
    "fail": "Q1 revenue at or below $38.7 billion rejects the upside case. Sales outside AI chips at or below $12.7 billion would rule out that source of upside.",
    "metric": "Q1 FY2027 consolidated revenue (US$ billions)",
    "source": "https://www.sec.gov/Archives/edgar/data/1730168/000173016826000089/avgo-11012026x8kxex99.htm",
    "view": "I lean above $38.7 billion if enterprise customers renew infrastructure software sooner to avoid a costly migration. The potential surprise is a smaller decline outside AI chips. A seasonal drop in conventional chips could still erase the gain."
  },
  "CRWV": {
    "benchmark": "CoreWeave guides to $37–39 billion of investment and $13.0–13.3 billion of revenue. At the midpoints it spends $2.89 per dollar of sales.",
    "bridge": "At $38 billion of investment, moving $150 million of sales from the $13.15 billion midpoint into next year raises the ratio to 2.92 times. Investment serves several years of demand, so the ratio alone cannot establish a loss.",
    "date": "2026-12-07",
    "fail": "FY2026 revenue above $13.3 billion accompanied by better interest coverage would challenge the delay case. In 2027 compare cash from operations excluding new advances with equipment purchases.",
    "metric": "FY2026 capital expenditure versus revenue (US dollars)",
    "source": "https://investors.coreweave.com/news/news-details/2026/CoreWeave-Advances-Financing-Strategy-to-Fund-Existing-Backlog-Through-2027/",
    "view": "I see no basis for a sales beat from customer deposits. I expect them to ease financing pressure before they improve operating returns. A delayed connection can postpone billable hours while interest accrues."
  },
  "DDOG": {
    "benchmark": "Datadog guides to $1.19 billion–$1.20 billion, centered on $1.195 billion.",
    "bridge": "Illustration only. Each $1 million of extra recognized usage adds $1 million to revenue, all else equal. An extra $5 million would take the midpoint to the top of the range.",
    "date": "2026-11-04",
    "fail": "A return to minimum spending removes the main upside driver. Revenue of $1.195 billion or less defeats the call.",
    "metric": "Q4 2026 revenue in US dollars",
    "source": "https://investors.datadoghq.com/static-files/5a9f8cad-20c9-4b7c-9758-8f243e417d61#page=8",
    "view": "I lean above $1.195 billion. Datadog assumes its largest customer spends only the contract minimum. That customer cut usage in Q3 and still spent well above the minimum. Continued excess usage could outweigh lower prices granted on early renewals elsewhere."
  },
  "INTU": {
    "benchmark": "Intuit guides to 13%–14% growth versus the recast FY2026 segment, excluding Mailchimp. The midpoint is 13.5%.",
    "bridge": "At 13.5% growth, last year’s $2,674 million first quarter would become $3,035 million. Actual sales of $3,083 million put the segment $48 million ahead. Even if the next nine months fall $30 million short of growing 13.5%, the annual result still clears the midpoint by $18 million.",
    "date": "2026-11-19",
    "fail": "A stall in payments per customer would weaken the case. Actual full-year growth at or below 13.5% defeats it.",
    "metric": "FY2027 Global Business Solutions revenue growth versus FY2026",
    "source": "https://investors.intuit.com/_assets/_0f7bb91008d58372a404e91e1efb6871/intuit/db/946/10425/webcast_transcript/Q1_FY27_Earnings_Script.pdf#page=26",
    "view": "I lean above the 13.5% midpoint for Global Business Solutions. When a business routes more invoices through QuickBooks, Intuit collects transaction fees without selling another subscription. The risk is that promotions attract customers who leave their payments with another provider."
  },
  "META": {
    "benchmark": "Management guided to $73–$76 billion, a $74.5 billion midpoint, assuming currency reduces year-over-year growth by about one percentage point.",
    "bridge": "Illustration only. Hold non-ad revenue at Q3’s $1.54 billion. The midpoint then requires $72.96 billion of ads. A 1% higher price at unchanged volume adds about $730 million, taking total revenue to $75.23 billion.",
    "date": "2026-10-21",
    "fail": "Q4 revenue at or below $74.5 billion rejects the upside case. A beat from non-ad sales alone would leave the pricing thesis unproven.",
    "metric": "Q4 2026 total revenue (US$ billions)",
    "source": "https://www.sec.gov/Archives/edgar/data/1326801/000162828026066700/meta-09302026xexhibit991.htm",
    "view": "I lean above $74.5 billion on stronger ad pricing. In Q3, average price rose faster than impressions. If better targeting earns retailers more sales per ad, they can bid more without Meta showing users extra ads."
  },
  "MSFT": {
    "benchmark": "Management guided to $96.0–$97.1 billion, a $96.55 billion midpoint, including $80.1–$80.7 billion from Agents and Infra.",
    "bridge": "Illustrative segment mix. Agents and Infra at $80.70 billion, the top of its range, plus Devices and Consumer at its $16.15 billion midpoint yields $96.85 billion, $300 million above the company midpoint.",
    "date": "2026-10-28",
    "fail": "Total revenue at or below $96.55 billion rejects the upside case. Agents and Infra at or below $80.4 billion would also undercut the explanation.",
    "metric": "Q2 FY2027 total revenue (US$ billions)",
    "ref": "case",
    "view": "I’d lean above $96.55 billion if engineers again find spare server capacity to sell to Azure customers. Management already allows for efficiency gains, so the upside requires more usable computing time than planned while leased GPUs are delayed."
  },
  "MU": {
    "benchmark": "Micron guides to $66.5 billion–$69.5 billion, centered on $68 billion.",
    "bridge": "Illustration using Q1 sales of $63.61 billion. Add 10% to $46.5 billion of DRAM sales and hold other sales flat for $68.26 billion. A 2% drop in $16.6 billion of NAND sales then cuts that to about $67.93 billion.",
    "date": "2026-12-17",
    "fail": "Flat NAND sales with 10% DRAM growth would overturn this miss. Revenue at or above $68 billion falsifies the call.",
    "metric": "Fiscal Q2 2027 revenue in US dollars",
    "source": "https://s25.q4cdn.com/621799436/files/doc_financials/2027/q1/Q1-27-Earnings-Deck.pdf#page=29",
    "view": "I lean just below $68 billion. Micron has already fixed 2027 high-bandwidth memory prices and volumes. Storage buyers could delay orders after last quarter’s sharp price increases, when NAND bit shipments fell. Micron sees near-term demand risks concentrated in NAND."
  },
  "NVDA": {
    "benchmark": "Management guided to 71.0%–72.0%, a 71.5% midpoint, on revenue of $130.0 billion plus or minus 3% in a quarter with an extra week.",
    "bridge": "At management’s $130 billion revenue midpoint, an illustrative 71.25% margin earns $325 million less gross profit than 71.5%. The midpoint already allows for a drop from Q3’s 74.8%.",
    "date": "2026-11-17",
    "fail": "A reported Q4 GAAP gross margin of 71.5% or higher rejects the downside case.",
    "metric": "Q4 FY2027 GAAP gross margin (%)",
    "source": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000088/q3fy27cfocommentary.htm",
    "view": "I expect margin below the 71.5% midpoint. The first Rubin shipments already trimmed margin. If cloud buyers switch from Blackwell Ultra faster than unit production costs fall, higher unit sales could leave less gross profit per dollar."
  },
  "ORCL": {
    "benchmark": "Oracle expects roughly $5 billion of cash outflow in the second half, helped by customer advances.",
    "bridge": "If $1 billion of receipts assumed in the outlook arrives after year-end while cash spending stays on schedule, the outflow rises to $6 billion.",
    "date": "2026-12-14",
    "fail": "An outflow of $5 billion or less would disprove the miss. Compare the result before advances as well, to separate customer financing from recurring cash.",
    "metric": "Second half FY2027 free cash flow (US dollars)",
    "source": "https://www.oracle.com/news/announcement/q2fy27-earnings-release-2026-12-14/",
    "view": "I lean toward a larger outflow than $5 billion. A customer can want the computing capacity and still negotiate to pay on delivery. A late handover can defer the receipt even when Oracle has paid for the equipment."
  },
  "PAYX": {
    "benchmark": "Paychex guides to 8.5%–9.5% growth for the year ending May 2027, centered on 9%.",
    "bridge": "First-half revenue was $742.1 million versus $666 million. That is $16.16 million ahead of a 9% increase. Illustratively, a $10 million second-half shortfall against 9% growth would leave $6.16 million above the annual midpoint.",
    "date": "2026-12-22",
    "fail": "The call fails if second-half revenue falls at least $16.16 million short of 109% of the prior-year second half.",
    "metric": "FY2027 PEO and Insurance Solutions revenue growth versus FY2026",
    "source": "https://www.sec.gov/Archives/edgar/data/723531/000072353126000011/payx-ex99_1.htm",
    "view": "I lean above 9%. Employers renewing outsourced HR and insurance contracts need only sustain part of the first-half momentum. Segment sales grew at double-digit rates in both quarters, giving Paychex room for slower renewals. Higher insurance sales alone would say little about profit."
  },
  "TSM": {
    "benchmark": "TSMC guided to 65%–67%, a 66% midpoint at NT$31.8 per US dollar. Q3 was 66.4%.",
    "bridge": "Illustrative sensitivity at the US$53.3 billion revenue midpoint. If half the Q3 margin decline recurs, gross margin lands at 65.75%, reducing gross profit by about US$133 million versus 66%.",
    "date": "2026-10-15",
    "fail": "A Q4 gross margin of 66% or higher would overturn this view. Faster conversion of 5 nm tools to 3 nm production could offset N2 costs.",
    "metric": "Q4 2026 consolidated gross margin (%)",
    "page": 3,
    "ref": "case",
    "view": "I lean just below 66%. The midpoint allows only a 40 basis point decline after a 130 basis point drop in Q3. Converting older tools at Tainan may take longer to deliver savings than the new N2 lines take to add costs."
  }
};
  const reportKeys=t=>Object.keys(reportsByKey).filter(k=>reportsByKey[k].groups.some(x=>x[2].includes(t)));
  const articleSource=(t,x)=>{
    const r=data.fund.cases[t]||recommendations()[t]||data.outlooks.names[t]||{};
    if(x.ref==='case'){const url=r.url||r.source;return x.page&&url?url.split('#')[0]+'#page='+x.page:url;}
    if(x.ref==='counter')return r.counterUrl;
    if(x.ref==='filing')return r.financials?.source;
    return x.source;
  };
  function viewHeadline(t,other){
    const g=guidanceCases[t],m=commentary[t];
    return (g?g.view:m?.angle)||other;
  }
  function variantPanel(t,prior){
    const m=commentary[t],g=guidanceCases[t],box=make('section','f-box scout-view');
    if(!m)return box;
    const addSource=(node,r,label)=>{
      const url=articleSource(t,r);
      if(url)node.append(external(label+' · '+(r.date?stamp(r.date):'Undated')+' ↗',url));
    };
    box.append(make('p','eyebrow','Scout view · '+stamp(commentaryDate)));
    if(g){
      const b=note(g.metric,g.benchmark);
      addSource(b,g,'Management guidance');
      box.append(b,note('Where the result could differ',g.view),note('Sensitivity · illustrative',g.bridge),
        note('What would change my mind',g.fail),make('p','meta','Management’s outlook is the comparison. A difference from guidance does not establish what investors expect or what the shares imply.'));
    }
    if(decisionContext[t])box.append(note('Why '+prior.decision+' · Call dated '+stamp(prior.asOf),decisionContext[t]));
    const driver=note(g?'Customer behavior to watch':'What could be overlooked',m.angle);
    const b=note(({Scenario:'Alternative case',Reported:'Reported comparison',Guidance:'Management outlook'})[m.kind]||'Starting point',m.basis);
    addSource(b,m,['AXON','SPCX'].includes(t)?'Observation cutoff':'Supporting evidence');
    box.append(driver,b);
    if(!g)box.append(make('p','meta','Operating hypothesis · No matching consensus verified.'));
    if(Date.parse(commentaryDate)-Date.parse(m.date)>365*86400000)
      box.append(make('p','f-limit','Older source · Illustrates how the product works. Current adoption remains unverified.'));
    const links=make('div','links');
    if(cyberStudy.cases[t]||cyberStudy.related[t])links.append(anchor('Agent security →','#cyber-'+t));
    for(const k of reportKeys(t))links.append(anchor(reportsByKey[k].label+' →','#'+k));
    if(pickFor(t))links.append(anchor('Citrini →','#research'));
    if(links.children.length)box.append(links);
    return box;
  }
  function cyberCapacity(people,peak,ratio){
    const included=people*ratio,limit=included*1.2;
    return {included,limit,pack:peak>limit?5000*Math.ceil((peak-included)/5000):0};
  }
  function recoveryValues(model,sales){
    const [first,start,end,discount,terminal]=model.blind;
    const linear=(from,to,n)=>Array.from({length:10},(_,i)=>from+(to-from)*Math.min(1,(i+1)/n));
    const hidden=[Array.from({length:10},(_,i)=>first+(terminal-first)*i/9),linear(start,end,8),discount/100,terminal/100];
    return [...model.paths,hidden].map(([growth,margins,r,g])=>{
      let revenue=sales,cash=0,value=0,early=0,yearFive=0;
      for(let i=0;i<10;i++){
        revenue*=1+growth[i]/100;
        cash=revenue*margins[i]/100;
        value+=cash/(1+r)**i;
        if(i===4){early=value;yearFive=cash;}
      }
      value+=cash*(1+g)/(r-g)/(1+r)**9;
      return {value,perShare:(value+model.liquid-model.principal)/model.shares,
        yearFive,exit:(value-early)*(1+r)**4/yearFive};
    });
  }
  function cyberLinks(rows){
    const links=make('div','links');
    for(const [label,url] of rows)links.append(external(label,url));
    return links;
  }
  function cyberQuote(t,c,decisions,study){
    const call=c.initial||decisions[t];
    let range=call.band,kind=range?'12-month PT':'PT withheld';
    if(t==='RBRK'&&c.initial){
      const [named,,,anonymous]=recoveryValues(study.model,c.flow[0]);
      range=[anonymous.perShare,named.perShare].sort((a,b)=>a-b);
      kind='12-month model range';
    }
    return {call,kind,amount:range?range.map(v=>money(v,'USD')).join(' – '):
      t==='ZS'?'Pending acquisition':'See the original test'};
  }
  function sailForecast(inputs){
    const {base,cloud,quarter,pairs,guide,mix}=inputs;
    const lifts=pairs.map(([before,after])=>after-before).sort((a,b)=>a-b);
    const share=(mix[0]+mix[1])/2,mid=(guide[0]+guide[1])/2;
    const net=quarter+lifts[1],average=quarter+lifts.reduce((a,b)=>a+b,0)/lifts.length;
    return {mid,net,total:base+net,software:cloud+net*share,shareNeeded:(1000-cloud)/(mid-base),
      meanCase:cloud+average*share};
  }
  function sailRenewal(x){
    const before=cyberCapacity(x.baseSeats,x.peak,x.ratio),after=cyberCapacity(x.newSeats,x.peak,x.ratio);
    return {before,after,breakEven:after.pack>before.pack?(x.baseSeats-x.newSeats)/(after.pack-before.pack):null};
  }
  function cyberListRow(t,c){
    const {call,kind,amount}=cyberQuote(t,c,data.decisions,cyberStudy);
    const row=anchor('','#cyber-'+t);
    row.className='cyber-row';
    const who=make('span','f-name'),price=make('span','cyber-price'),rating=make('span','cyber-rating');
    who.append(make('strong','',t),make('span','meta',c.name));
    rating.append(badge(call.decision),make('span','meta',stamp(call.asOf)));
    price.append(make('span','meta',kind),make('strong','',amount));
    row.append(who,rating,price,make('span','cyber-risk',c.risk+' →'));
    return row;
  }
  function cyberDirectory(all){
    const box=make('section','cyber-directory'),controls=make('div','f-row'),list=make('div','cyber-list');
    box.append(make('h3','','Ratings and 12-month price targets'),
      make('p','meta','USD per share · Dates belong to the original stock calls. The Rubrik range compares two models. Zscaler has a pending transaction. Funds are compared separately.'));
    const buttons=[];
    function select(value){
      for(const [call,button] of buttons)button.setAttribute('aria-pressed',String(value===call));
      const rows=Object.entries(all).filter(([t,c])=>value==='All'||cyberQuote(t,c,data.decisions,cyberStudy).call.decision===value);
      list.replaceChildren();
      for(const [label,group] of [['Core businesses',cyberStudy.cases],['Related exposures',cyberStudy.related]]){
        const visible=rows.filter(([t])=>Object.hasOwn(group,t));
        if(visible.length)list.append(make('p','eyebrow',label),...visible.map(([t,c])=>cyberCard(t,c,false)));
      }
      if(!rows.length)list.append(make('p','meta','No '+value+' ratings in this study.'));
    }
    for(const call of ['All',...callOrder]){
      const n=Object.entries(all).filter(([t,c])=>call==='All'||cyberQuote(t,c,data.decisions,cyberStudy).call.decision===call).length;
      const btn=make('button','',call+' · '+n);btn.type='button';btn.onclick=()=>select(call);
      buttons.push([call,btn]);controls.append(btn);
    }
    list.setAttribute('aria-live','polite');
    select('All');box.append(controls,list);
    return box;
  }
  function sailDossier(c,d){
    const r=cyberStudy.sailReview,area=make('section','sail-review');
    const [terms,suites,secondQA,quarterQA,deck,ucsf,microsoft,mirror]=c.links;
    const [annual,july,oct,release,comparison]=c.filings;
    const refs={terms,suites,secondQA,quarterQA,deck,ucsf,microsoft,mirror,annual,july,oct,release,comparison,...r.sources};
    const cite=(...keys)=>cyberLinks(keys.map(key=>refs[key]));
    const blocks=r.sections.map(x=>[note(x.title,x.text),cite(...x.refs)]);
    const {before,after,breakEven}=sailRenewal(r.contract);
    const qty=n=>n.toLocaleString('en-US');
    const forecast=sailForecast(r.outlook);
    const cash=r.cash,normalized=cash.prior+cash.items.reduce((a,b)=>a+b,0);
    const f=v=>v.toLocaleString('en-US',{minimumFractionDigits:1,maximumFractionDigits:1});
    area.append(make('p','eyebrow','SailPoint · Evidence through '+stamp(r.cutoff)+' · Follow-up '+stamp(r.reviewed)+' Toronto'),
      note('What could surprise investors',r.brief),
      note('My operating call · '+r.confidence,r.lead),
      note('Why the stock remains a Skip','The buyer can spend more on controls and less on seats at the same renewal. Even a good quarter for cloud contracts would leave the central question open. How much cash survives the cost of winning and servicing those contracts?'),
      panel('Which sources supported the original call?',
        note('Dec 22 · stock decision','The annual filing supported the audit and switching thesis. The October 10-Q and Dec 8 results supplied the cash and contract figures. The original comparison used a historical ratios page and iShares ITOT and IWV holdings as context. Those marks cannot establish a current close.'),
        cite('annual','oct','release','ratio'),
        note('Dec 25 · first security study','The study cited five filing or results documents, the current contract rules, the suite comparison, two earnings calls, slides, a buyer program and a competing product. Both December transcripts describe one call. The operating study was separate from the scheduled daily evidence record.'),
        cyberLinks([...c.filings,...c.links]),
        note('What the follow-up adds','The June Investor Day, the Dec 9 pricing explanation, public customer documents and alternatives appear next to the claims they inform. The stock decision predates this follow-up. No older result is scored as a prediction.')),
      ...blocks[0],...blocks[5],...blocks[1],
      panel('Buyer records and the strongest counterexample',...blocks[2],...blocks[3]),
      make('h3','','Can fewer employees trigger a larger order?'),
      make('p','','Imagine a Business customer renewing with 9,000 licensed people instead of 10,000. Assume the order resets its allowance to five identities per person. A staff reduction alone does not reset an existing contract. Hold the 90-day average of daily peaks at 58,000 recorded non-human identities.'),
      note('Before renewal',qty(before.included)+' included. The notice threshold is above '+qty(before.limit)+'. The customer exceeds the nominal allowance but is below that threshold.'),
      note('If the order resets',qty(after.included)+' included. A review could trigger notice above '+qty(after.limit)+'. Within 30 days the buyer can reduce its daily peak to that level or add '+qty(after.pack)+' identities using 10,000 and 5,000 packs. The additional capacity is priced prospectively for the remaining term.'),
      note('The break-even price','Assume unchanged seat rates, no add-ons and a full year. The extra packs have to earn '+(breakEven*100).toFixed(2)+'% of one human seat’s annual price per identity just to replace the lost 1,000 seats. No verified price per pack was available. No pack revenue is assumed.'),
      cite('terms','suites'),capacityDemo(),
      panel('Which identities count and when?',
        note('Inventory drives the test','A recorded agent, machine account, app identity, credential and eligible browser profile can each count. A rotated credential continues to count until its old record is deleted. A short job can leave a long-lived record. Short-lived session tokens are excluded. Invocation volume cannot substitute for the average of concurrent daily peaks.'),
        note('Which customers qualify','Check the actual order. Earlier contracts keep prior terms through renewal. The rules cover qualifying starts from Nov 11, 2026. The initial 90 days of discovery do not restart at renewal. The earliest new subscriptions enter the review window in February 2027, after fiscal Q4. Upfront purchases can happen sooner.'),
        cite('terms','register')),
      make('h3','','How much growth is actually new?'),
      note('A $130 contract can add only $30','The CFO described about 30% higher pricing for a comparable upgrade. If a $100 annual contract becomes a qualifying $130 suite, AI-classified recurring revenue rises $130 and total recurring revenue rises $30. The rest moved categories. A separate add-on would have different economics.'),
      note('The strongest evidence in favor','Management reported over 30% cloud recurring growth even after excluding transferred contracts. Spending among AI adopters rose over 50%, including quantity and product changes. In contrast, company-wide net retention fell from 114% to 113% year over year. That measure averages four quarters. It includes contractions and cannot isolate the new product.'),
      cite('investor','investorQA','quarterQA','barclays','oct'),
      note('Forecast · Jan 31, 2027 · Low confidence','I expect $'+f(forecast.total)+'m of annual recurring revenue (ARR), $'+f(forecast.total-forecast.mid)+'m over the $'+f(forecast.mid)+'m guidance midpoint and inside the company range. I expect $'+f(forecast.software)+'m from cloud subscriptions. A renewal-heavy quarter and expanded enterprise contracts can get there before the first new accounts face mandatory capacity purchases.'),
      panel('Rebuild the $1 billion cloud test',
        note('Keep exchange rates comparable','The December deck restates the Oct 31 starting point at transaction-date exchange rates. That gives $1,299.2m total ARR and $915.4m cloud ARR. The old period-end basis gave $1,299.5m and $916.3m. The guidance range uses the new method.'),
        note('Small sample · three fiscal year ends','Q4 net additions exceeded Q3 by $2.9m, $22.9m and $22.1m in FY24–26. Add the median to $73.5m in Q3 FY27 and the result is $'+f(forecast.net)+'m. Use the midpoint of management’s 90–95% cloud share of net additions. Using the mean seasonal increase instead yields $'+f(forecast.meanCase)+'m in cloud ARR.'),
        note('A close call','At the total ARR guidance midpoint, cloud subscriptions need '+(forecast.shareNeeded*100).toFixed(1)+'% of additions to reach $1bn. A small mix change can flip the headline. The midpoint moved up $10m after Q3 beat the prior midpoint by about $9.5m on the old basis. The change in the currency method also matters.'),
        cite('second','deck','release')),
      note('Existing October 2027 test',r.score+' The latest dated deck reported about 255 such accounts, versus 195 a year earlier. Reaching 300 needs 45 net additions, compared with 60 in the previous year.'),
      cite('deck','second','annual'),
      make('h3','','Cash and the share price'),
      note('Nine months through October','Free cash flow rose from −$5.7m to $116.7m. The earlier period included $78.5m in IPO-related settlements and taxes, $36.7m of interest on former debt and $9.3m in sponsor fees. Excluding all three gives $'+f(normalized)+'m in the prior period. Current cash is '+(100*(1-cash.reported/normalized)).toFixed(1)+'% lower on that comparison.'),
      note('Why the adjustment matters','This is a sensitivity. Those payments were real, particularly compensation. The cash outflow for acquiring contracts rose from $45.7m to $121.0m. Those commissions can support future renewals but consume cash today. Cash spent on acquisitions is separate from free cash flow.'),
      cite('oct','comparison'),
      note('The next cash test','Management’s $200m FY27 forecast before an IP-transfer tax of up to $25m becomes about $175m reported. That requires roughly $'+f(cash.guide-cash.tax-cash.reported)+'m in Q4. Check the actual payment before attributing any shortfall to customer demand. The $400m FY29 goal would require roughly 51% annual growth from $175m.'),
      cite('deck','mirror','release'),
      note('What the longer-term cash goal would buy','At exactly $400m of FY29 free cash flow and a fixed 590m shares, annual cash would be about $0.68 per share. A 40× multiple implies $27.12 and a 30× multiple $20.34 at that later date, before discounting. These are sensitivities to the price investors pay for the same business outcome. They do not change the 12-month PT. Further dilution would reduce both.'),
      cite('release','investor'));
    if(d.asOf==='2026-12-22'&&d.named&&d.blind){
      area.append(note('Two routes to the original 12-month PT','The named forecast uses $1,212.156m in trailing sales × 1.18 growth factor × 15% cash margin ÷ 590m shares. That gives $0.36365 per share × 45 = $16.36. The anonymous estimate assumes 14% growth per share. $0.302754 × 1.14 × 17.5 gives $6.04. The difference mainly comes from the multiple each model permits.'),
        panel('What justifies a premium?',
          note('Why the estimates diverge','The named case pays a premium for continued audits and cross-selling. The anonymous model discounts five years of cash distributions at 14%, with 12% annual growth and a 15× terminal multiple. This produces an effective 17.5× next-year multiple. A large shift toward recurring cash would favor the higher case. Heavy ongoing commissions favor the lower one.'),
          note('Relative value · Dec 22 comparison','The original sample recorded 39.77× cash for Okta and 54.24× for Zscaler. Cash definitions can differ across these dated ratios. Zscaler also has deal risk. SailPoint returned to the market in February 2025. One comparable January observation cannot support a five-year average or standard deviation.'),
          note('Stress and dilution','At 10% sales growth, 9% cash margin, 590m shares and 29× cash, the old stress case gives $5.90. A Dec 8 sale of about 26m shares by existing holders changed ownership. It did not issue shares or fund operations. The forecast already allows for share dilution.'),
          cite('sponsor','annual','oct','ratio')),
        note('Reconsideration · US$14.55','This is a review level at 40× forecast cash. For a Buy I would also want a credible return after dilution, expansion outside migrations and two quarters of better cash conversion. Reopen sooner if verified renewals change cash per share. A lower price alone leaves the operating test open.'));
    }
    area.append(...blocks[4]);return area;
  }
  function capacityDemo(){
    const box=make('section','cyber-demo');
    box.append(make('h3','','Would the customer have to buy more?'),
      make('p','meta','Try the terms on a new suite after the initial 90 days, with no extra packs already owned. These are illustrative inputs.'));
    const controls=make('div','f-row'),result=make('p','cyber-result');
    result.setAttribute('aria-live','polite');
    const field=(label,element)=>{
      const wrap=make('label','',label);wrap.append(element);controls.append(wrap);
      element.oninput=update;return element;
    };
    function number(label,value){
      const n=make('input');n.type='number';n.min='1';n.max='100000000';n.step='1';n.value=String(value);n.required=true;
      return field(label,n);
    }
    const plan=field('Suite',make('select'));
    plan.append(new Option('Business · 5 per person','5'),new Option('Standard · 2 per person','2'));
    const users=number('Licensed people',10000),peak=number('90-day mean of daily peaks',65000);
    function update(){
      if(!users.checkValidity()||!peak.checkValidity()){
        result.textContent='Enter whole numbers from 1 to 100 million.';return;
      }
      const {included,limit,pack}=cyberCapacity(Number(users.value),Number(peak.value),Number(plan.value));
      const fmt=n=>n.toLocaleString('en-US');
      result.textContent=fmt(included)+' included. Notice applies above '+fmt(limit)+'. '+(pack?
        'After notice, reduce the daily peak to '+fmt(limit)+' or less within 30 days or add at least '+fmt(pack)+' identities in packs. The full excess counts.':
        'No excess-use notice at this average. Crossing the included allowance alone does not trigger one.');
    }
    update();
    box.append(controls,result,make('p','meta','Reviews can occur at most quarterly. Packs can combine in 5,000-unit increments. Existing Protect subscribers must increase that add-on by the same quantity. Contract pricing applies prospectively. No back billing.'));
    return box;
  }
  function recoveryModel(){
    const m=cyberStudy.model,[base,low,high,blind]=recoveryValues(m,cyberStudy.cases.RBRK.flow[0]);
    const usd=v=>money(v.perShare,'USD');
    const box=make('div','cyber-model');
    box.append(note('What the stock asks you to believe · Dec 24, 2026',
      'At the US early close, the implied operating value was about 18.9× trailing sales on the diluted proxy. Holding my first five years of cash flows fixed, that price needs '+m.hurdle.toFixed(1)+'× year-five cash versus '+base.exit.toFixed(1)+'× in my model. I would skip the shares even though faster recovery has value.'),
      note('Independent estimates · 12 months',
      'The named case gives '+usd(base)+' per share. An analyst given only normalized financial ratios reported no recognition and reached '+usd(blind)+'. These are valuation scenarios. No target has been entered in the daily book. Both are well below the Dec 24 comparison and a 3.75% one-year USD cash alternative.'),
      note('Why the estimates differ',
      'I give Rubrik more credit for selling to existing recovery customers. Both start at 28% growth, below 32% subscription growth. In my case, renewal and distribution savings eventually leave 24 cents of every dollar after investment and replacement pay. The anonymous case keeps 20 cents and discounts at 11% versus 10.5%. These differences more than offset slower cumulative sales growth in the named case. Even Okta, the stronger cash generator here, currently retains about 16 cents after stock compensation. Both paths assume substantial improvement.'),
      note('How I could be wrong',
      'Slower renewals give '+usd(low)+'. Broad adoption and a 30% mature margin give '+usd(high)+'. Lowering that scenario’s discount rate from 9.5% to 9% raises it to about US$147. Waiting could miss a rapid repricing. About 68% of the named value comes after year ten, which makes small changes consequential.'),
      panel('Reproduce the cash flows and capital structure',...m.paths.map(([growth,margin,r,g],i)=>
        note(m.labels[i]+' · years 1–10','Annual sales growth (%) '+growth.join(', ')+'. Cash margins after compensation (%) '+margin.join(', ')+'. Discount '+(100*r).toFixed(1)+'%, perpetual growth '+(100*g).toFixed(1)+'%.')),
        note('Calculation','Start with $1,653.526m in sales. Compound growth each year and multiply sales by the cash margin. Carry year-one cash to the 12-month horizon and discount years two to ten back to that date. Capitalize year-eleven cash at the discount rate less perpetual growth and discount nine years. In the named case, year-five cash of $'+base.yearFive.toFixed(1)+'m × '+base.exit.toFixed(1)+' plus earlier cash, discounted, gives $'+(base.value/1000).toFixed(2)+'bn of operating value.'),
        note('Anonymous cross-check','Growth fades evenly from 28% in year one to 3% in year ten. The margin moves from −3.6% in year zero to 20% in year eight. Discount at 11% with 3% perpetual growth. That gives '+(blind.value/1653.526).toFixed(2)+'× starting sales. The blind inputs include interest. This is a less conservative starting margin than a pure operating measure. Both models use discounted cash flow, so their errors can overlap.'),
        note('Net claims','Add $1,775.839m in cash and investments less $1,150m note principal. Divide by 222.998m shares, a quarterly proxy using 232.216m adjusted diluted less 9.218m assumed conversion shares. This keeps the notes as debt. Full conversion without the capped call would give about $61.72 in the named case. The strike and cap were initially $124.76 and $175.10.'),
        note('Limits','Deducting the $65.456m of gross interest income and expensed stock awards from trailing free cash gives about −$125.8m. Another $12.8m of software-related awards were capitalized. Future margins already include the cost of keeping employees. The model does not deduct the same grants twice. No comparable five-year public trading history or matched peer multiple series was established.')));
    return box;
  }
  function cyberCard(t,c,expanded){
    const {call:d,kind,amount}=cyberQuote(t,c,data.decisions,cyberStudy),prior=data.forecasts[t];
    const card=make('details','f-card coverage-card cyber-card'),head=make('summary','f-head');
    const identity=make('div','f-name'),line=make('div','f-identity'),story=make('div','f-story');
    const body=make('div','f-body dossier'),meta=make('div','f-val');
    card.id='cyber-'+t;card.open=expanded;
    line.append(badge(d.decision),make('strong','',t));
    identity.append(line,make('span','f-company',c.name),make('span','f-concern',c.risk));
    const storyView=t==='SAIL'?cyberStudy.sailReview:null;
    story.append(make('strong','',storyView?.lead||c.claim),make('span','meta',c.topic?c.topic+' · '+(storyView?.confidence||c.confidence)+' confidence':'Related exposure · Low confidence'));
    identity.append(make('span','meta','Rated '+stamp(d.asOf)));
    meta.append(make('span','meta',kind),make('strong','f-band',amount));
    if(d.alert)meta.append(make('span','meta','Review near '+money(d.alert,'USD')));
    if(c.initial)meta.append(make('span','meta','Two estimates · No signed PT'));
    head.append(identity,story,meta,make('span','f-chevron','+'));
    if(t==='SAIL')body.append(sailDossier(c,d));
    else if(c.flow){
      const pair=make('div','f-pair');
      pair.append(note('What the buyer needs',c.why),note('What the evidence shows',c.clue));
      body.append(pair,note('Strongest challenge',c.challenge));
      body.append(note('What reaches the business',c.economics));
      if(t==='RBRK')body.append(recoveryModel());
    }
    if(t==='ZS'&&!d.band)body.append(note('Why there is no standalone price target',
      'The pending offer is 1.135 CrowdStrike shares per Zscaler share. An issuance limit can replace part of the consideration with cash. Shareholder approval and clearance still matter. The agreement provides a conditional exchange value. Applying the ratio to a pre-deal CrowdStrike estimate would ignore the new shares and the combined business.'));
    if(t!=='SAIL'&&c.test)body.append(note('What would change my view',c.test));
    if(d.next)body.append(note(c.initial?'When to reconsider':'Original test · '+stamp(d.asOf),d.next));
    if(!c.initial&&(prior?.prediction||d.why))body.append(panel('Earlier reasoning',
      ...[prior?.prediction,d.why].filter(Boolean).map(v=>make('p','',v))));
    if(c.flow){
      const [sales,cfo,capex,sbc,previous]=c.flow,fcf=cfo-capex;
      const cash=n=>(n<0?'−':'')+'$'+Math.abs(n).toLocaleString('en-US',{maximumFractionDigits:2})+'m';
      body.append(panel('Cash bridge and filings · 12 months to Oct 31, 2026',
        note('Consolidated figures in USD','On '+cash(sales)+' of sales, '+cash(cfo)+' of operating cash less '+cash(capex)+' of equipment and software investment left '+cash(fcf)+' of free cash flow, versus '+cash(previous)+' a year earlier. Deducting '+cash(sbc)+' in expensed stock compensation leaves '+cash(fcf-sbc)+' ('+((fcf-sbc)*100/sales).toFixed(1)+'% of revenue).'),
        make('p','meta','Fiscal year plus current year to date less the prior comparable period. Palo Alto includes other asset purchases in capital spending. Stock compensation uses the cash-flow statement add-back as a proxy for the cost of retaining staff. Acquisitions are outside this measure.'),
        cyberLinks(c.filings)));
    }
    if(t!=='SAIL')body.append(cyberLinks(c.links));
    const nav=make('div','links');nav.append(anchor('Link to this research','#cyber-'+t));
    if(data.fund.cases[t])nav.append(anchor('Daily case →','#review-'+t));
    body.append(nav);card.append(head,body);return card;
  }
  function cyberLibrary(host,selected){
    const d=cyberStudy,intro=make('section','idea-intro');
    intro.append(make('p','eyebrow','Agent security · Reviewed '+stamp(d.date)+' Toronto'),
      make('h2','',d.title),make('p','',d.view),make('p','',d.edge),
      panel('The original argument and what would disprove it',
        note(d.author+' · '+stamp(d.articleDate),d.premise),cyberLinks([['Original post',d.article],['Readable copy',d.read]]),
        note('Scout’s prediction',d.falsifier)),
      make('p','meta','SailPoint follow-up · '+stamp(d.sailReview.reviewed)+' · A focused study outside the daily count. Earlier decisions retain their own dates. Evidence already available when a call was made earns no prediction credit. Management examples may be selective. Transcript mirrors describe the same calls.'));
    const all={...d.cases,...d.related};
    if(selected){
      host.append(anchor('← Compare all ten companies','#cyber'),cyberCard(selected,all[selected],true));
      return;
    }
    host.append(intro,cyberDirectory(all));
    const funds=make('section','f-box');
    funds.append(make('h3','','Which fund owns more of these businesses?'),
      make('p','','Among the three US funds, BUG held the most across Palo Alto, Okta and SailPoint on Dec 24. These weights measure exposure to three companies. Only a fraction of their revenue comes from AI agents.'));
    const table=make('table','cyber-table'),thead=make('thead'),labels=make('tr'),body=make('tbody');
    for(const label of ['Fund','Date','PANW','OKTA','SAIL','Together','Annual cost'])labels.append(make('th','',label));
    thead.append(labels);
    for(const [symbol,date,weights,fee,url] of d.funds){
      const row=make('tr'),ticker=make('th');ticker.scope='row';ticker.append(external(symbol,url));row.append(ticker);
      for(const item of [date,...[...weights,weights.reduce((a,b)=>a+b)].map(v=>v.toFixed(2)+'%'),fee])row.append(make('td','',item));
      body.append(row);
    }
    table.append(thead,body);
    const scroll=make('div','cyber-scroll');scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label','Fund holdings in 2026');scroll.append(table);
    funds.append(scroll,make('p','meta','All dates in 2026. The Canadian fund has an earlier holdings date. CYBR is CAD hedged and CYBR.B is unhedged. Their management expense ratios follow that order. US funds show expense ratios. IHAK links to a holdings download. Holdings change. No fund rating.'),cyberLinks(d.fundLinks));
    host.append(funds);
  }
  function researchMenu(host,key){
    const menu=make('nav','f-row f-tabs outlook-menu');
    menu.setAttribute('aria-label','Choose an outlook');
    for(const [route,label] of [['research','Citrini'],['cyber','Agent security'],...Object.entries(reportsByKey).map(([k,r])=>[k,r.label])]){
      const link=anchor(label,'#'+route);
      if(key===route)link.setAttribute('aria-current','page');
      menu.append(link);
    }
    host.append(menu);
  }
  function outsideCard(t){
    const d=data.decisions[t],f=data.forecasts[t],oracle=t==='ORCL',name=oracle?'Oracle':'CoreWeave';
    const card=make('details','f-card coverage-card'),head=make('summary','f-head'),identity=make('div','f-name');
    const line=make('div','f-identity');line.append(badge(d.decision),make('strong','',t));
    identity.append(line,make('span','f-company',name),make('span','f-concern',oracle?'Price + business · Customer advances':'Equipment financing'));
    const story=make('div','f-story');
    story.append(make('strong','',viewHeadline(t,'')),make('span','meta',guidanceCases[t].metric+' · Outside the daily universe'));
    head.append(identity,story,make('span','meta','Prior call · '+stamp(d.asOf)),make('span','f-chevron','+'));
    const body=make('div','f-body dossier');
    body.append(variantPanel(t,d),note('Original prediction · '+stamp(f.asOf)+' · '+f.months+' months',f.prediction),
      note('Contrary case',f.challenge),note('Reconsider if the economics change',d.next),listLinks(f.sources));
    card.append(head,body);return card;
  }
  function reportLibrary(host,key,all){
    const info=reportsByKey[key],original=data.outlooks.readings[info.i],lookup=new Map(all.map(x=>[x.t,x]));
    const intro=make('div','idea-intro'),source=make('div','f-row idea-menu');
    intro.append(make('p','eyebrow',original.author+' · '+stamp(original.date)),make('h2','',info.title),
      make('p','',info.thesis),make('p','',info.check),make('p','meta',info.attribution));
    source.append(external('Original post',original.url));
    if(info.extra)source.append(external(...info.extra));
    for(const j of info.links){const l=original.sources[j];source.append(external(l.label,l.url));}
    const context=panel('Report scope and earlier Scout notes',make('p','meta',original.verified));
    for(const group of original.groups)context.append(note(group.topic,group.view));
    intro.append(source,context);host.append(intro);
    const controls=make('div','f-controls'),term=make('input'),rating=make('select'),group=make('select'),risk=concernSelect(),clear=make('button','','Reset');
    term.placeholder='Company or ticker';term.type='search';term.setAttribute('aria-label','Find a company');
    rating.setAttribute('aria-label','Scout decision');group.setAttribute('aria-label','Outlook theme');
    rating.append(new Option('All decisions',''));group.append(new Option('All themes',''));
    for(const call of callOrder)rating.append(new Option(call,call));
    for(const [title] of info.groups)group.append(new Option(title,title));
    const counts=make('p','meta'),rows=make('div','f-cards');
    counts.setAttribute('aria-live','polite');
    function draw(){
      const tally=[],seen=new Set();rows.replaceChildren();
      for(const [topic,origin,ts] of info.groups){
        if(group.value&&group.value!==topic)continue;
        const items=[];
        for(const t of ts){
          if(seen.has(t))continue;
          const x=lookup.get(t),d=x?.prior||data.decisions[t],call=d.decision;
          const item=x||{call,prior:d,t,updates:[]};
          if((rating.value&&call!==rating.value)||!matchesConcern(item,risk.value))continue;
          const name=x?.r.name||(t==='ORCL'?'Oracle':'CoreWeave');
          if(![name,t,x?.symbol,commentary[t]?.angle,guidanceCases[t]?.view,decisionContext[t],concernLabels[t]].join(' ').toLowerCase().includes(term.value.trim().toLowerCase()))continue;
          seen.add(t);tally.push(call);items.push(x?caseCard(x):outsideCard(t));
        }
        if(items.length)rows.append(make('h3','outlook-heading',topic+' · '+origin),...items);
      }
      counts.textContent=tally.length+' companies · '+callOrder.map(k=>tally.filter(c=>c===k).length+' '+k).join(' · ');
      if(!tally.length)rows.append(make('p','meta','No matching cases. Try another filter.'));
    }
    term.oninput=group.onchange=rating.onchange=risk.onchange=draw;
    clear.onclick=()=>{term.value=group.value=rating.value=risk.value='';draw();};
    controls.append(term,rating,group,risk,clear);
    host.append(controls,counts,rows);draw();
  }

  function pickLibrary(host){
    const origin=data.outlooks.readings[0],reading=data.fund.coverage;
    const intro=make('div','idea-intro'),links=make('div','f-row idea-menu');
    links.append(anchor('Explore all 27 themes →','#citrini'),external('TechFlow on X',origin.url),
      external('Public copy · '+stamp(origin.date),origin.sources[0].url),external('Citrini preview',data.fund.ideas.sources[0].url));
    intro.append(make('h2','','46 companies in TechFlow’s summary of Citrini'),
      make('p','','TechFlow identified 36 longs, eight shorts and two companies to study. Each badge gives Scout’s own decision. A Skip means pass on the shares, with no recommendation to short.'),links);
    intro.append(longBreakdown(reading));
    const tools=make('div','f-controls'),input=make('input'),side=make('select'),call=make('select'),concern=concernSelect(),clear=make('button','','Reset');
    input.type='search';input.placeholder='Ticker, company or industry';input.setAttribute('aria-label',input.placeholder);
    for(const [select,title,options] of [[call,'Scout decision',callOrder],[side,'TechFlow view',['Long','Short','Study']]]){
      select.setAttribute('aria-label',title);
      select.append(new Option('All · '+title,''));
      for(const key of options)select.append(new Option(key,key));
    }
    const count=make('p','meta'),list=make('div','f-cards');
    count.setAttribute('aria-live','polite');
    function draw(){
      const found=origin.groups.flatMap(g=>g.tickers).map(coverageCase).filter(x=>
        matchesConcern(x,concern.value)&&(!side.value||reading.picks[x.t].side===side.value)&&(!call.value||x.call===call.value)&&
        (x.text+' '+[viewHeadline(x.t,''),decisionContext[x.t],concernLabels[x.t]].join(' ').toLowerCase()).includes((input.value||'').trim().toLowerCase()));
      count.textContent=found.length+' of 46 · '+callOrder.map(k=>found.filter(x=>x.call===k).length+' '+k).join(' · ');
      list.replaceChildren(...found.map(x=>coverageCard(x)));
    }
    input.oninput=side.onchange=call.onchange=concern.onchange=draw;clear.onclick=()=>{input.value=side.value=call.value=concern.value='';draw();};
    tools.append(input,call,side,concern,clear);host.append(intro,tools,count,list);draw();
  }
  const ideaRows=()=>data.fund?.ideas?.rows||[];
  function studyLinks(t){
    const symbol=data.fund?.cases?.[t]?.symbol||t;
    const related=ideaRows().filter(r=>[...r.symbols,...r.related].some(k=>k===symbol||k===t));
    if(!related.length)return null;
    const group=make('div','f-row study-links');
    group.append(make('strong','','Industry research'));
    for(const r of related)group.append(anchor(r.title,'#citrini-'+r.id));
    return group;
  }
  function studyCard(r){
    const box=make('details','idea-card'),summary=make('summary');
    const name=make('span','f-story');
    name.append(make('span','eyebrow',r.group+'  /  '+(r.symbols.filter(inBook).join(' · ')||'Macro')),
      make('strong','',r.title),make('span','idea-claim',r.claim));
    const status=make('span','idea-status');
    status.append(make('b','',r.confidence+' confidence'),make('span','meta','By '+stamp(r.due)));
    summary.append(make('span','idea-num',String(r.id).padStart(2,'0')),name,status,make('span','idea-toggle','+'));
    box.append(summary);
    const inner=make('div','idea-body');
    inner.append(note(r.symbols.some(inBook)?'Who pays and why':'Who changes behavior',r.need),note('Where the economics land',r.mechanism));
    const pair=make('div','f-pair');
    const fact=note('Starting evidence',r.fact);
    fact.append(external('Evidence · '+stamp(r.date),r.url));
    if(r.url2)fact.append(external('Additional source · '+stamp(r.date2),r.url2));
    const challenge=note(r.counterUrl===r.url?'Counterpoint from the same source':'Strongest challenge',r.challenge);
    challenge.append(external((r.counterLabel||'Check · '+stamp(r.counterDate)),r.counterUrl));
    pair.append(fact,challenge);
    const verdict=note('Scout’s judgment · '+r.confidence.toLowerCase()+' confidence',r.take);
    verdict.append(make('p','meta',r.gap));
    const test=note('How to score it · '+stamp(r.due),r.test);
    test.classList.add('f-test');
    inner.append(pair,verdict,test);
    for(const [heading,arr] of [['Scout examples',r.symbols],['Also in the public summary',r.related]]){
      if(!arr.some(inBook))continue;
      const tickers=make('div','f-row idea-tickers');
      tickers.append(make('strong','',heading));
      for(const t of arr){
        if(!inBook(t))continue;
        const line=make('div','study-company');
        line.append(anchor(t,'#review-'+t),badge(decisionAt(t).decision),make('span','',viewHeadline(t,opinionAt(t))));
        tickers.append(line);
      }
      inner.append(tickers);
    }
    const origin=make('div','idea-credit');
    origin.append(make('span','meta',r.origin+' '),external('Public source',data.fund.ideas.sources[r.source].url),anchor('Link to idea '+r.id,'#citrini-'+r.id));
    inner.append(origin);
    box.append(inner);
    return box;
  }
  function industryLibrary(host,selected){
    const study=data.fund.ideas,rows=study.rows;
    const intro=make('div','idea-intro');
    intro.append(make('h2','','Citrini’s 27 trades for 2027'),
      make('p','','Scout’s operating forecasts as of '+stamp(study.cutoff)+'. Each has a counterargument and a dated test. Company ratings and target ranges stay separate.'));
    const sources=make('div','f-row');
    for(const s of study.sources)sources.append(external(s.label,s.url));
    const info=panel('About the sources and what Scout added',make('p','meta',study.scope),sources);
    const menu=make('div','f-row idea-menu');
    menu.append(anchor('46 picks and ratings →','#research'));
    intro.append(info,menu);
    const picked=rows.find(r=>r.id===selected);
    if(picked){
      const only=studyCard(picked);only.open=true;
      host.append(anchor('← All 27 ideas','#citrini'),only,intro);
      document.title=picked.title+' · Thesis Scout';
      return;
    }
    const picks=make('div','idea-picks');
    for(const r of rows.filter(x=>x.focus)){
      const jump=anchor('','#citrini-'+r.id);
      jump.append(make('strong','',r.focus),make('span','',r.take));picks.append(jump);
    }
    host.append(intro,make('h3','','Where I’d start'),picks);
    const bar=make('div','idea-filter');
    const search=make('input'),group=make('select'),reset=make('button','','Reset');
    search.type='search';search.placeholder='Search ideas or tickers';search.setAttribute('aria-label',search.placeholder);
    group.setAttribute('aria-label','Filter by theme');
    group.add(new Option('All themes',''));
    for(const key of new Set(rows.map(r=>r.group)))group.add(new Option(key,key));
    const count=make('p','meta');count.setAttribute('aria-live','polite');
    const list=make('div','idea-list');
    function update(){
      const raw=search.value.trim().toUpperCase().replace(/^\$/,'');
      const exact=raw&&rows.some(r=>r.symbols.includes(raw)||r.related.includes(raw));
      const keep=rows.filter(r=>(!group.value||r.group===group.value)&&
        (exact?[...r.symbols,...r.related].includes(raw):[r.id,r.title,r.group,r.claim,r.take,r.need,r.mechanism,r.fact,...r.symbols,...r.related].join(' ').toUpperCase().includes(raw)));
      count.textContent=keep.length?keep.length+' of '+rows.length+' ideas · Open a question for evidence and the next test.':'No matches. Clear the filters to see all 27 ideas.';
      list.replaceChildren(...keep.map(studyCard));
    }
    search.oninput=group.onchange=update;
    reset.type='button';reset.onclick=()=>{search.value=group.value='';update();};
    bar.append(search,group,reset);
    host.append(bar,count,list);
    update();
  }

  function drawFund(){
    const host=el('fund');
    if(!host)return false;
    host.hidden=true;
    if(!data.fund)return false;
    const h=location.hash||'#brief',direct=h.startsWith('#review-')?h.slice(8).toUpperCase():'';
    const reviewRoute=/^#(?:(0050|nasdaq100)-)?reviewed(?:-(buy|watch|skip))?$/.exec(h);
    const ratingRoute=reviewRoute||/^#(?:(0050|nasdaq100)-)?(buy|watch|skip)$/.exec(h);
    const selectedIdea=/^#citrini-([1-9]|1[0-9]|2[0-7])$/.exec(h);
    const topic=h.startsWith('#cyber-')?h.slice(7).toUpperCase():'';
    const cyberTicker=Object.hasOwn(cyberStudy.cases,topic)||Object.hasOwn(cyberStudy.related,topic)?topic:'';
    const reportKey=cyberTicker?'cyber':h.slice(1),isReport=reportKey==='cyber'||Object.hasOwn(reportsByKey,reportKey);
    const industry=data.fund.ideas&&(isReport||h==='#research'||h==='#citrini'||!!selectedIdea);
    const known=industry||!!ratingRoute||/^#(brief|nasdaq100|0050|signals|checks|scorecard)$/.test(h);
    if(!known&&!direct)return false;
    const extra=new Set(Object.keys(data.fund.coverage?.picks||{}));
    const all=Object.entries(data.fund.cases).map(pair=>{
      const t=pair[0];
      return recommendations()[t]&&h!=='#scorecard'?coverageCase(t):researchCase(pair);
    });
    for(const t of extra)if(!data.fund.cases[t]&&(h!=='#scorecard'||recommendations()[t]))all.push(coverageCase(t));
    const single=direct&&all.find(x=>x.t===direct||x.symbol===direct||x.symbol===direct+'.TW'||(direct==='GOOG'&&x.t==='GOOGL'));
    if(!known&&!single){
      const inStudy=Object.hasOwn(cyberStudy.cases,direct)||Object.hasOwn(cyberStudy.related,direct);
      window.history.replaceState(null,'',inStudy?'#cyber-'+direct:'#brief');return drawFund();
    }
    for(const id of ['philosophy','how','brief','signals'])el(id).hidden=true;
    host.hidden=false;host.replaceChildren();
    const signal=h==='#signals'||h==='#checks',score=h==='#scorecard';
    const tab=signal?'signals-tab':'brief-tab';
    for(const link of document.querySelectorAll('.mast nav a')){
      if(link.id===tab)link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    }
    document.title=(single?single.symbol:signal?'Verified changes':score?'Predictions':'Investment cases')+' · Thesis Scout';
    const head=make('div','f-top');
    head.append(make('p','eyebrow','Index baseline · '+stamp(data.fund.date)+'  /  '+intake.label+' · '+stamp(data.asOf)+' Toronto  /  Starting commentary · '+stamp(commentaryDate)));
    if(single){
      host.append(head,anchor('← All cases',bookState.page),caseCard(single,true));
      window.scrollTo(0,0);return true;
    }
    const scope=h.startsWith('#0050')?'0050':h.startsWith('#nasdaq100')?'Nasdaq 100':'';
    const rows=all.filter(x=>!scope||data.fund.cases[x.t]&&(scope==='0050')===x.tw);
    if(!signal&&!score&&!industry){
      if(bookState.scope!==scope)Object.assign(bookState,{term:'',group:'',concern:'',call:'All',scope});
      bookState.page=h;
      bookState.call=ratingRoute?.[2]?callOrder.find(k=>callName(k).toLowerCase()===ratingRoute[2]):'All';
    }
    const settled=rows.filter(x=>x.score!=='Open'),hits=rows.filter(x=>x.score==='Confirmed').length,misses=rows.filter(x=>x.score==='Disproved').length;
    const title=industry?'Industry research':signal?'What changed?':score?'Prediction record':scope||'Investment cases';
    head.append(make('h1','',title));
    const links=make('div','f-row f-tabs');
    for(const [label,key] of [['All 195','brief'],['Nasdaq 100','nasdaq100'],['Taiwan 0050','0050'],...(data.fund.ideas?[['Research','research']]:[]),['Scorecard','scorecard'],['Sources','sources']]){
      const a=anchor(label,'#'+key);if(h==='#'+key||key==='research'&&industry||key==='0050'&&scope==='0050'||key==='nasdaq100'&&scope==='Nasdaq 100'||key==='brief'&&ratingRoute&&!scope)a.setAttribute('aria-current','page');links.append(a);
    }
    head.append(links);host.append(head);
    if(h==='#brief'||h==='#research')host.append(anchor('Agent security · Who gets paid when an AI agent acts? →','#cyber'));
    if(industry){
      document.title='Industry research · Thesis Scout';
      researchMenu(host,isReport?reportKey:'research');
      if(reportKey==='cyber'){
        document.title=(cyberTicker?cyberTicker+' · ':'')+'Agent security · Thesis Scout';
        cyberLibrary(host,cyberTicker);
      }else if(isReport)reportLibrary(host,reportKey,all);
      else if(h==='#research'&&data.fund.coverage)pickLibrary(host);
      else industryLibrary(host,Number(selectedIdea?.[1]));
      window.scrollTo(0,0);return true;
    }
    if(signal){
      const updates=reviewRows().filter(y=>y.action!=='Price check');
      const count=all.filter(x=>currentReview(x.t)).length;
      if(count)host.append(anchor('Read '+count+' case reviews with unchanged ratings →','#reviewed'));
      if(updates.length&&updates.every(y=>y.judgment==='Context'))host.append(make('p','meta','Background only. These notes explain the existing cases. No operating prediction has been settled or rating changed by these notes.'));
      if(!updates.length)host.append(note('No new assessments since the reset','Only independently checked business changes appear here. Earlier research is preserved in the repository.'));
      for(const row of updates){
        const box=bookUpdate(row);
        box.append(anchor('Read the original case →','#review-'+row.ticker));host.append(box);
      }
      window.scrollTo(0,0);return true;
    }
    if(score){
      host.append(make('p','meta','One operating test per issuer. Where a later rating adds a second test, the original index prediction stays here.'));
      host.append(note(hits+' confirmed · '+misses+' disproved · '+(settled.length-hits-misses)+' inconclusive · '+(rows.length-settled.length)+' open',
        'Only independently matched outcomes after the baseline count. Price returns are separate. '+(hits+misses?'Hit rate '+(100*hits/(hits+misses)).toFixed(1)+'%':'No scored predictions yet.')));
      rows.sort((a,b)=>Number(b.due)-Number(a.due)||(a.r.due||'9999').localeCompare(b.r.due||'9999'));
      for(const x of rows){
        const b=make('div','f-line');
        const identity=make('div','f-identity');
        identity.append(decisionPill(x.call),anchor(x.symbol,'#review-'+x.symbol));
        b.append(identity,make('span','',x.r.claim),make('span','meta',stamp(x.r.due)+' · '+(x.due?'Due':x.score)));
        host.append(b);
      }
      window.scrollTo(0,0);return true;
    }
    let reviewedOnly=!!reviewRoute;
    const reviewedCount=rows.filter(x=>currentReview(x.t)).length;
    const controls=make('div','f-controls'),input=make('input');
    input.type='search';input.placeholder='Find a company, risk or product';input.value=bookState.term;input.setAttribute('aria-label',input.placeholder);
    const result=make('p','meta'),list=make('div','f-cards');
    result.setAttribute('aria-live','polite');
    function refresh(){
      const s=bookState;
      const eligible=rows.filter(x=>(!reviewedOnly||currentReview(x.t))&&matchesConcern(x,s.concern)&&(!s.term||(x.text+' '+[viewHeadline(x.t,''),decisionContext[x.t],concernLabels[x.t]].join(' ').toLowerCase()).includes(s.term.toLowerCase().trim()))&&(!s.group||x.r.exposure===s.group));
      for(const [call,pill] of pills){
        const n=call==='All'?eligible.length:eligible.filter(x=>x.call===call).length;
        pill.lastElementChild.textContent=String(n);
        pill.setAttribute('aria-pressed',String(call===s.call));
      }
      const found=eligible.filter(x=>s.call==='All'||x.call===s.call);
      const order=s.sort;
      const rank=x=>x.rank??-Infinity;
      found.sort((a,b)=>{
        if(order==='Decision first'&&a.call!==b.call)return callOrder.indexOf(a.call)-callOrder.indexOf(b.call);
        if(order==='Target return'){
          const tier=x=>x.low==null?0:x.fresh?2:1;
          return tier(b)-tier(a)||(b.low??0)-(a.low??0)||a.symbol.localeCompare(b.symbol);
        }
        if(order==='Next test')return (a.r.due||'9999').localeCompare(b.r.due||'9999');
        if(order==='Cash deterioration')return Number(b.flag.startsWith('Profit'))-Number(a.flag.startsWith('Profit'))||a.symbol.localeCompare(b.symbol);
        if(order==='Downside first')return (a.fresh?a.stress??Infinity:Infinity)-(b.fresh?b.stress??Infinity:Infinity)||a.symbol.localeCompare(b.symbol);
        if(order==='Research priority'&&!!priorityReason(a)!==!!priorityReason(b))return Number(!!priorityReason(b))-Number(!!priorityReason(a));
        if(order==='Decision first'||order==='Research priority')return Number(b.due)-Number(a.due)||b.updates.length-a.updates.length||rank(b)-rank(a)||(a.r.due||'9999').localeCompare(b.r.due||'9999')||a.symbol.localeCompare(b.symbol);
        return a.symbol.localeCompare(b.symbol);
      });
      result.textContent=found.length?found.length+' of '+rows.length+' companies · Price return to the 12-month target range · '+found.filter(x=>x.fresh).length+' current closes':'No matches. Clear a filter or try another name.';
      list.replaceChildren(...found.map(x=>caseCard(x)));
      const query=s.term.trim().toLowerCase();
      if(!scope&&!reviewedOnly&&query&&!s.group&&!s.concern){
        const matches=Object.entries({...cyberStudy.cases,...cyberStudy.related}).filter(([t,c])=>
          (s.call==='All'||(c.initial||data.decisions[t]).decision===s.call)&&
          (t.toLowerCase()===query||query.length>=3&&(c.name+' '+(c.topic||'')+' agent security cybersecurity').toLowerCase().includes(query)));
        if(matches.length){
          if(!found.length)result.textContent='Matches in industry research outside the filtered daily list';
          const related=make('div','cyber-found');
          related.append(make('p','eyebrow','Agent security · Industry research'));
          for(const [t,c] of matches)related.append(cyberListRow(t,c));
          list.prepend(related);
        }
      }
    }
    input.oninput=()=>{bookState.term=input.value;refresh();};controls.append(input);
    function choices(title,key,options){
      const sel=make('select');sel.setAttribute('aria-label',title);
      for(const v of options)sel.append(new Option(v||(key==='group'?'All exposures':title),v));
      sel.value=bookState[key];sel.onchange=()=>{bookState[key]=sel.value;refresh();};
      controls.append(sel);return sel;
    }
    const callBar=make('div','f-calls'),pills=new Map();
    callBar.setAttribute('role','group');
    callBar.setAttribute('aria-label','Investment decision');
    const baseHash=scope==='0050'?'#0050':scope?'#nasdaq100':'#brief';
    function selectCall(next){
      bookState.call=next;
      const prefix=scope?baseHash+'-':'#';
      const rating=next==='All'?'':callName(next).toLowerCase();
      const nextHash=reviewedOnly?prefix+'reviewed'+(rating?'-'+rating:''):rating?prefix+rating:baseHash;
      reviewedFilter.setAttribute('aria-pressed',String(reviewedOnly));
      bookState.page=nextHash;
      window.history.replaceState(null,'',nextHash);
      refresh();
    }
    for(const call of ['All',...callOrder]){
      const pill=make('button','f-action '+call.toLowerCase());
      pill.type='button';
      pill.append(make('span','',callName(call)),make('b'));
      pill.onclick=()=>selectCall(call);
      pills.set(call,pill);callBar.append(pill);
    }
    const reviewedFilter=make('button','f-action review-filter','Reviewed this edition');
    reviewedFilter.type='button';
    reviewedFilter.append(make('b','',String(reviewedCount)));
    reviewedFilter.setAttribute('aria-pressed',String(reviewedOnly));
    reviewedFilter.onclick=()=>{reviewedOnly=!reviewedOnly;selectCall(bookState.call);};
    if(reviewedCount||reviewedOnly)callBar.append(reviewedFilter);
    const concern=concernSelect();concern.value=bookState.concern;
    concern.onchange=()=>{bookState.concern=concern.value;refresh();};
    controls.append(concern);
    const group=choices('Exposure','group',['',...new Set(rows.map(x=>x.r.exposure).sort())]);
    const sort=choices('Sort cases','sort',['Decision first','Target return','Research priority','Downside first','Cash deterioration','Next test','Ticker']);
    const reset=make('button','','Reset');
    reset.onclick=()=>{
      bookState.term=input.value='';bookState.group=group.value='';bookState.concern=concern.value='';
      reviewedOnly=false;bookState.sort=sort.value='Decision first';selectCall('All');
    };
    controls.append(reset);
    const hints=panel('How decisions and percentages work',
      make('p','','Buy, Watch and Skip are the most recent signed decisions. Watch identifies a business risk, an unattractive entry price or both. An open test follows the business independently. A withheld target means Scout has no signed 12-month price range.'),
      make('p','','Each percentage equals a target endpoint divided by the dated closing price, less one. The range excludes dividends, tax, fees and currency changes. Historical comparisons stay dated and never trigger a current alert.'),
      make('p','','The default order groups decisions. Within each group, due tests and verified changes come first. Priority review highlights open reviews, due operating tests and selected exceptions on Watch or Skip. Research priority puts those cases first and compares the lower-end return less a separate downside loss where current inputs exist. Target return sorts by the lower endpoint, with current comparisons first.'),
      make('p','','Alphabet has one test for both share classes. TSMC and ASE use domestic shares and NT dollars.'),
      make('p','meta',data.fund.limits));
    host.append(callBar,controls,result,list,hints);
    refresh();window.scrollTo(0,0);return true;
  }

  function route() {
    if(['#overlap','#unrated','#nasdaq100-unrated','#0050-unrated'].includes(location.hash))window.history.replaceState(null,'','#brief');
    if(['#sp500','#universe','#industry-companies','#rerated','#crosscheck','#early'].includes(location.hash))window.history.replaceState(null,'',location.hash==='#industry-companies'?'#research':'#brief');
    if(location.hash==='#outlooks')window.history.replaceState(null,'','#research');
    if(drawFund())return;
    const rating=/^#0050-(buy|watch|skip)$/.exec(location.hash)?.[1];
    const hash=rating?'#0050':location.hash==='#industry-companies'?'#research':location.hash;
    const example=data.cases.find(c=>hash===caseHash(c)||hash==='#case-'+c.ticker||(c.decision==='Retired'&&hash==='#review-'+c.ticker));
    const inspect=hash.startsWith('#evidence-')&&inBook(hash.slice(10))?hash.slice(10):null;
    const how = !!inspect || !!example || hash === '#how' || hash === '#pricing' || hash === '#how-it-works' || hash === '#sources';
    const philosophy=hash==='#philosophy';
    el('philosophy').hidden=!philosophy;
    el('how').hidden = !how;
    const logView=hash==='#sources'||hash==='#pricing';
    el('tour-home').hidden=!!example||logView;
    el('tour-sources').hidden=!logView;
    el('lab').hidden=!example;
    if(how&&!logView&&!example)researchTour(inspect);
    el('brief').hidden = how||philosophy;
    const signals=hash==='#signals'||hash==='#checks';
    const switched=el('signals').hidden===signals;
    el('signals').hidden=!signals;
    el('industry-filter').querySelector('[value=leads]').disabled=signals;
    if(signals&&topicFilter()==='leads')el('industry-filter').value='';
    if(switched)renderMatches();
    for(const k of ['invitation','spotlight'])el(k).hidden=signals;

    document.querySelector('.reviews').hidden=signals;
    el('compare-prices').hidden=signals;
    el('brief-title').textContent=signals?'Research signals':'Investment cases';
    el('overview').hidden=signals;el('quote-mode').hidden=signals;
    const tab=philosophy?'philosophy-tab':how?'how-tab':signals?'signals-tab':'brief-tab';
    for(const link of document.querySelectorAll('.mast nav a')){
      if(link.id===tab)link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    }
    document.title = (philosophy?'Investment philosophy':how ? 'How it works' : el('brief-title').textContent) + ' · Thesis Scout';
    if(example){
      el('case-choice').value=caseHash(example);
      opinion='';showStep(hash==='#review-'+example.ticker?3:1);
      el('lab').scrollIntoView({block:'start'});
      return;
    }
    if(hash==='#universe'){setTheme('',false,'');}
    else if(hash.startsWith('#theme-')){
      const group=[...byTheme.keys()].find(name=>themeHash(name)===hash);
      if(group)setTheme(group,false);
    }else if(hash==='#brief'||hash==='#research'||hash==='#early'||hash==='#nasdaq100'||hash==='#crosscheck'||hash==='#rerated'||hash==='#0050'||(!hash&&(topicFilter()||active))){
      if(hash==='#0050')el('sort').value='priority';
      setTheme('',false,['#early','#research','#nasdaq100','#crosscheck','#rerated','#0050'].includes(hash)?hash.slice(1):'');
    }
    if(rating)choose(rating[0].toUpperCase()+rating.slice(1));
    if(hash.startsWith('#review-')){
      const symbol=aliases.get(hash.slice(8).toUpperCase());
      if(symbol){
        const tw=directoryByTicker.get(symbol)?.tw;
        const local=tw&&hash.slice(8).toUpperCase()!==symbol;
        const id='review-'+symbol,canonical='#review-'+(local?tw.code+'.TW':encodeURIComponent(symbol));
        if(hash!==canonical)window.history.replaceState(null,'',canonical);
        if(local&&topicFilter()!=='0050')setTheme('',false,'0050');
        if(symbol==='TSM'&&!local&&useLocal(directoryByTicker.get(symbol)))setTheme('',false);
        if(!el(id))setTheme('',false,tw&&(local||symbol!=='TSM')?'0050':'');
        const card=el(id);
        card.hidden=false;
        card.open=true;
        card.querySelector('summary').focus({preventScroll:true});
        card.scrollIntoView({block:'start'});
        return;
      }
    }
    if(hash==='#checks'){
      mode='checks';renderStream();window.scrollTo(0,0);return;
    }
    if(signals){mode='all';renderStream();}
    if (hash === '#sources' || hash === '#pricing' || hash === '#content') {
      el(hash.slice(1)).scrollIntoView({block:'start'});
    } else {
      window.scrollTo(0, 0);
    }
  }
  async function load() {
    if (el('refresh').disabled) return;
    el('refresh').disabled = true;
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 18000);
    const notice = el('notice');
    try {
      const response = await fetch('./data.json', {
        mode: 'same-origin', cache: 'no-store', redirect: 'error', signal: abort.signal
      });
      if (!response.ok) throw new Error();
      const next = await response.json();
      if (![next.companies, next.sources, next.events, next.runs, next.cases].every(Array.isArray)) throw new Error();
      if(!next.notebook||!next.outlooks||!next.indexScan||!next.decisions||!next.impacts||!next.research||!next.earlier||!next.variants||!next.briefs||!next.forecasts || !next.theses || !next.studies || !next.materiality)throw new Error();
      const first = !data;
      data = next;
      data.events.sort((a, b) => Date.parse(b.published || b.firstSeen) - Date.parse(a.published || a.firstSeen));
      publishers = new Map(data.sources.map(s => [s.id, s]));
      render();
      notice.hidden = true;
      if (first||data.fund) route();
      else if(location.hash==='#signals'||location.hash==='#checks')el('compare-prices').hidden=true;
    } catch {
      notice.hidden = false;
      notice.textContent = data ? 'Reload failed. The earlier edition is still on screen.' :
        'The latest edition could not be loaded. Check the connection and select Reload.';
    } finally {
      clearTimeout(timeout);
      el('refresh').disabled = false;
    }
  }
  for (const value of states) {
    const button = make('button');
    button.type = 'button';
    button.value = value;
    button.addEventListener('click', () => choose(value));
    el('decisions').append(button);
  }
  el('case-choice').addEventListener('change',()=>{
    opinion='';showStep(0);
    window.history.replaceState(null,'',caseHash(pick()));
  });
  [...el('case-steps').children].forEach((b,i)=>b.addEventListener('click',()=>showStep(i)));
  for(const b of el('signal-mode').children)b.addEventListener('click',()=>{mode=b.value;visible=size;window.history.replaceState(null,'',mode==='checks'?'#checks':'#signals');renderStream();});
  el('tw-sector').addEventListener('change',()=>{choose('All');});
  el('industry-filter').addEventListener('change',()=>{
    el('tw-sector').value='';
    if(topicFilter()==='0050'){el('sort').value='priority';el('search').value='';}
    visible=size;
    if(['early','leads','0050'].includes(topicFilter())){
      selected='All';etfOnly=false;focusFilter='';updatesOnly=false;
      active=null;el('business-type').value='';el('watch-filter').value='';
    }
    if(el('signals').hidden)window.history.replaceState(null,'',topicFilter()==='research'?'#industry-companies':['early','nasdaq100','crosscheck','rerated','0050'].includes(topicFilter())?'#'+topicFilter():themeHash(active?.id));
    renderMatches();
  });
  el('watch-filter').addEventListener('change',()=>{visible=size;renderMatches();});
  el('changes').addEventListener('click',()=>{ updatesOnly=!updatesOnly; selected='All';visible=size; renderMatches(); });
  for(const view of ['discount']) el(view+'-filter').addEventListener('click',()=>{
    focusFilter=focusFilter===view?'':view;
    selected='All';updatesOnly=false;visible=size;renderMatches();
  });
  el('reset').addEventListener('click',clear);
  el('refine').addEventListener('click',()=>{
    const filters=el('filters');
    filters.hidden=!filters.hidden;
    el('refine').setAttribute('aria-expanded', String(!filters.hidden));
  });
  el('business-type').addEventListener('change',()=>{visible=size;renderMatches();});
  el('compare-prices').addEventListener('click',()=>{
    const on=el('cards').classList.toggle('compare-prices');
    el('compare-prices').setAttribute('aria-pressed',String(on));
  });
  el('sort').addEventListener('change',renderMatches);
  el('search').addEventListener('input',()=>{visible=size;renderMatches();});
  el('source-filter').addEventListener('change', () => { visible = size; renderStream(); });
  el('more').addEventListener('click', () => {
    const first = visible;
    visible += size;
    renderStream();
    el('stream').querySelectorAll('.event-link')[first]?.focus({preventScroll: true});
  });
  el('refresh').addEventListener('click', load);
  window.addEventListener('hashchange', () => { if (data) route(); });
  setInterval(()=>{if(!document.hidden)load();}, 15*60*1000);
  load();
})();
