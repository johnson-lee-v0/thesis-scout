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
  let data, publishers, selected = 'All', visible = size;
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
  function external(label, raw) {
    try {
      const url = new URL(raw);
      if (url.protocol === 'https:' && !url.username && !url.password && !url.port &&
          /^[a-z0-9.-]+\.[a-z]{2,}$/i.test(url.hostname) && !url.hostname.endsWith('.local')) {
        const a = make('a', 'external', label);
        a.href = url.href;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        return a;
      }
    } catch { /* Leave the attribution as plain text when the URL is invalid. */ }
    return make('span', '', label);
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
      value.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  }
  function note(heading, value) {
    const block = make('div', 'note');
    block.append(make('h4', '', heading), make('p', '', value));
    return block;
  }
  const watchNames={Price:'Price',Proof:'Business evidence',Both:'Price and evidence'};
  const whyWait=v=>v?.watch?.reason==='Proof' && v.screen.upside<0 ? 'Both' : v?.watch?.reason;
  const watchMatches=c=>selected!=='Watch'||!el('watch-filter').value||whyWait(factsFor(c))===el('watch-filter').value;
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
    const f=data.forecasts[c.ticker];
    const after=v.price.date>c.reviewDate;
    const level=v.audit.alert, reports=recent(c).length;
    const cue=!level?'No numeric alert':!after?'Awaiting later close':v.screen.stale?'Verify dated close':
      alertReached(c,v)?'Review price reached':'Outside alert';
    item.append(make('summary','',c.ticker+' · '+cue+' · '+reports+' '+(reports===1?'report':'reports')),
      make('p','meta','Business forecast · '+stamp(f.asOf)+' to '+forecastWindow(f)),
      make('p','',f.prediction),make('p','','Disproof · '+f.disproof),
      make('p','meta',c.decision+' · '+stamp(c.reviewDate)),make('p','',c.trigger));
    if(level)item.append(make('p','','Close '+money(v.price.price,c.currency)+' on '+stamp(v.price.date)+
      '. Review '+(c.decision==='Buy'?'above ':'at or below ')+money(level,c.currency)+'.'));
    item.append(make('p','meta','Business outcome pending verification. A closing price only tests the price condition.'),
      anchor('See '+c.ticker+' evidence →','#review-'+c.ticker));
    return item;
  }
  function explainReport(event,node,tags) {
    const linked=data.cases.find(c=>c.lead.id===event.id && c.lead.title===event.title &&
      c.lead.published===event.published && event.tickers.includes(c.follow));
    if(linked){
      const study=data.studies[linked.lead.id];
      if(study)node.append(make('p','signal-reading',study.finding));
      node.append(anchor(linked.ticker+' · '+linked.verdict+' · See thesis check →',caseHash(linked)));
    }
    const targets=event.tickers.map(t=>data.companies.find(c=>c.ticker===t))
      .filter(c=>c && c.ticker!==linked?.ticker);
    if(targets.length){
      const details=make('details','report-test');
      details.append(make('summary','',tags?'What to check · Unassessed':'Compare with the test'));
      for(const c of targets){
        const t=data.theses[c.ticker];
        details.append(make('p','meta',c.ticker+' · '+timing(c,event)+' · '+stamp(c.reviewDate)),make('p','',c.trigger),
          make('p','','Stronger case · '+t.more),make('p','','Weaker case · '+t.less));
      }
      node.append(details);
    }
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
        if(!universe.some(c=>c.ticker===symbol))continue;
        const a = make('a', 'ticker-link', symbol);
        a.href = '#review-' + encodeURIComponent(symbol);
        links.append(a);
      }
      if (links.children.length) node.append(links);
    }
    return node;
  }
  function recent(c) {
    if(!c.reviewDate)return [];
    return data.events.filter(e => {
      if (!e.tickers.includes(c.ticker) || !e.published) return false;
      return reportDay(e)>=c.reviewDate;
    });
  }
  function history(c) {
    const revisions = make('ol', 'timeline');
    const records = [c, ...(c.history || []).slice().sort((a,b) => Date.parse(b.date) - Date.parse(a.date))];
    const dates = new Set();
    for (const h of records) {
      const date = h.date || h.reviewDate;
      const key = [date, h.headline, h.decision, h.target, h.trigger, h.risk, h.valuation].join('|');
      if (dates.has(key)) continue;
      dates.add(key);
      const row = make('li');
      row.append(make('p', 'meta', stamp(date) + ' · ' + h.reviewer));
      const signal = make('p', 'revision');
      signal.append(badge(h.decision), h.headline);
      row.append(signal, make('p', 'meta', '12-month target ' + money(h.target, c.currency)));
      if (h !== c && h.trigger)row.append(note('Then watching',h.trigger),note('Risk at review',h.risk),note('Valuation at review',h.valuation));
      if (h !== c) row.append(listLinks([h.origin, ...(h.evidence || [])].filter(Boolean)));
      revisions.append(row);
    }
    const section = make('details', 'revisions');
    section.append(make('summary', '', 'Review history (' + dates.size + ')'), revisions);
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
  function forecastSummary(c) {
    const f=data.forecasts[c.ticker], wrap=make('span','forecast');
    const meta=make('span','forecast-meta');
    meta.append(make('strong','kind',f.category),make('span','',f.months+' months · to '+forecastWindow(f)),
      make('span','confidence',f.confidence+' confidence'));
    wrap.append(meta,make('strong','prediction',f.prediction),make('span','reasoning',f.why));
    return wrap;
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
          cell('Scout target',cash(c.target),signed(w.repricing)+' from multiple'));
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

  function detail(c,v,updates) {
    const {price:p,model:a,inputs:f,bridge:b,screen:s}=v;
    const body=make('div','dossier'), cash=n=>money(n,c.currency);
    const close=make('div','source-line meta');
    const market=data.market[c.ticker];
    close.append('Close '+p.date+' · '+(p.source==='review'?'Dated review':p.source==='stale'?'Older quote':'Delayed quote'));
    if (p.source!=='review' && !market.privateMark) close.append(' · ',external(market.provider,market.url));
    if(market.privateMark)close.append(' · Private consolidated close');
    if(market.reason)close.append(' · '+(market.reason.startsWith('No completed')?'Daily feed has no newer verified close':market.reason));
    if (market.currency==='CAD')close.append(' · ',external('TMX Money',market.url));
    close.append(' · Financials '+(f.end?'through '+f.end:'as reviewed '+c.reviewDate)+'.');
    body.append(close);
    const related=data.cases.filter(check=>check.follow===c.ticker).sort((a,b)=>b.reviewed.localeCompare(a.reviewed));
    body.append(priceTest(c,v));
    for(const check of related){
      if(data.studies[check.lead.id]){
        const study=studyView(check);
        study.append(make('p','meta',check.observed),external(check.source.label,check.source.url),anchor('Walk through this event →',caseHash(check)));
        body.append(study);
      }else body.append(thesisCheck(check));
    }
    for(const type of ['After review','Review day']){
      const reports=updates.filter(e=>timing(c,e)===type);
      if(!reports.length)continue;
      const stream=make('ol','substream');
      for(const item of reports)stream.append(signalLine(item,false));
      body.append(panel(type+' · '+reports.length+' '+(reports.length===1?'report':'reports'),stream));
    }
    const institutional=window.privateQuotes?.detail(c.ticker,c.currency,c.target);
    if(institutional)body.append(institutional);
    body.append(multiples(v));
    if(a.metric){
      const line=make('div','math');
      const label=a.basisLabel+' · '+cash(a.basis)+' × '+mul(a.exit)+(a.netDebtPerShare?(a.netDebtPerShare>0?' less ':' plus ')+cash(Math.abs(a.netDebtPerShare))+(a.netDebtPerShare>0?' net claims/share':' net cash/share'):'')+' ≈ '+cash(c.target);
      line.append(make('h4','',label),make('p','',a.method));
      const metric=({'P/E':'Earnings','P/FCF':'Free cash flow','P/S':'Sales','EV/EBITDA':'EBITDA'}[a.metric]||'Adjusted EBITDA')+' per share';
      if(b.today)line.append(make('p','',metric+' '+pct(b.growth)+' and '+a.metric+' '+pct(b.shift)+' versus trailing figures. The close implies '+mul(b.implied)+' on the forecast.'));
      else line.append(make('p','','The comparison uses the same forecast at both prices. The current price implies '+mul(b.implied)+'.'));
      line.append(make('p','meta','12-month target set '+c.reviewDate+' · Values use the displayed close. Figures are rounded.'));
      body.append(line);
    }
    if(f.context)body.append(make('p','context',f.context));
    const test=make('div','assessment');
    test.append(make('h4','',c.decision+' · What would change the call'),make('p','',c.trigger));
    const levels=make('div','levels');
    if(v.audit.alert)levels.append(cell(c.decision==='Buy'?'Review above':'Review below',cash(v.audit.alert),'Research alert'));
    if(f.intrinsic)levels.append(cell('Intrinsic value',cash(f.intrinsic),'Dated cash-flow model'));
    if(s.cashSpread!=null) levels.append(cell('vs USD cash',(s.cashSpread>0?'+':'')+(s.cashSpread*100).toFixed(1)+' pp','Target return less 3.75%'));
    test.append(levels,make('p','meta',v.audit.alertNote));
    if(s.reason)test.append(make('p','meta',s.reason));
    if(f.fcfMargin!=null)test.append(make('p','meta','Trailing free cash flow margin '+f.fcfMargin.toFixed(1)+'%.'));
    body.append(test,note('Decision rationale',c.review),note('Main risk',c.risk));
    if(v.audit.change)body.append(note('What changed',v.audit.change));
    const source=note('Business and investment thesis',c.thesis);
    source.append(listLinks([c.origin]));
    const evidence=note('Dated evidence','Open the issuer reports and original sources.');
    evidence.append(listLinks(c.evidence));
    body.append(panel('Business, evidence and sources',source,evidence),
      panel('Independent checks'+(v.audit.material?' · disagreement reviewed':''),note('Target calculation',c.valuation),
        note('Blind estimate · '+(c.blind?cash(c.blind):'Withheld'),c.blindNote),
        note('Independent challenge · '+v.audit.independent,v.audit.challenge),
        note('Final assessment',v.audit.investigation||c.review)),
      history(c));
    const all=make('div','links');
    namesFor(c).forEach(g=>{const a=make('a','ticker-link',g.name);a.href='#theme-'+encodeURIComponent(g.name);all.append(a);});
    const permalink=make('a','permalink','Link to '+c.ticker+' review');
    permalink.href='#review-'+encodeURIComponent(c.ticker);
    body.append(all,make('p','meta','Idea · '+c.origin.label+'   /   Review · '+c.reviewer+' · '+c.reviewDate),permalink);
    return body;
  }
  function alertReached(c,v) {
    const level=v.audit.alert;
    return level>0 && (c.decision==='Buy'?v.price.price>level:v.price.price<=level);
  }
  function card(c) {
    const v=factsFor(c), {model:a,price:p,screen:s,bridge:b}=v;
    const box=make('details','review');
    box.id='review-'+c.ticker;
    const summary=make('summary','card-top');
    const names=make('span','names'), updates=recent(c);
    names.append(make('strong','symbol',c.ticker));
    if(c.company!==c.ticker)names.append(make('span','company',c.company));
    if(updates.length)names.append(make('span','flag',updates.length+(updates.length===1?' report':' reports')));
    names.append(badge(c.decision));
    const stats=make('span','main-metrics');
    const reached=alertReached(c,v);
    const message=reached?(s.stale?'Verify close':'Review now'):(c.decision==='Buy'?'Buy ceiling':'Price alert');
    const dateLabel=(p.source==='review'?'Review close':p.source==='stale'?'Older close':'Close')+' · '+compactDay(p.date);
    stats.append(cell(dateLabel,money(p.price,c.currency),null),
      cell('Scout 12m PT',money(c.target,c.currency),pct(s.upside),s.upside>0?'gain':''),
      cell(c.decision==='Buy'?'Review above':'Reconsider at',money(v.audit.alert,c.currency),v.audit.alert?message:'Needs evidence',reached?'review-price reached':'review-price'));
    if(a.metric){
      stats.append(cell((b.today?'Current ':'Implied ')+a.metric,mul(b.today||b.implied),b.today?'Trailing':'On forecast'),
        cell('Exit '+a.metric,mul(a.exit),b.direction+' '+pct(b.shift),'exit'));
    }else{
      const withheld=make('span','not-modeled');
      withheld.append(make('span','meta','Valuation basis'),make('strong','',a.method));
      stats.append(withheld);
    }
    const line=forecastSummary(c);
    const footer=make('span','quick');
    const relevant=Object.entries(ratioNames).filter(([key,name])=>p.ratios[key] && name!==a.metric);
    relevant.forEach(([key,name])=>footer.append(make('span','',name+' '+mul(p.ratios[key]))));
    if(!relevant.length&&!a.metric)footer.append(make('span','',v.inputs.context||c.headline));
    if(c.blind)footer.append(make('span','','Blind '+money(c.blind,c.currency)));
    const benchmark=v.dispersion[Object.keys(ratioNames).find(k=>ratioNames[k]===a.metric)];
    function std(x){return (x>0?'+':'')+x.toFixed(2)+'σ';}
    if(Number.isFinite(benchmark?.own.z))footer.append(make('span','history-z',(benchmark.own.sparse?'Partial history ':'Own 5y ')+std(benchmark.own.z)));
    if(benchmark?.peer.median){
      const {n,z,median}=benchmark.peer;
      const peerValue=n>=4 && Number.isFinite(z)?std(z):mul(median)+' median';
      footer.append(make('span','peer-z',n+' peers · '+peerValue));
    }
    if(s.discount.length)footer.append(make('span','signal-kind','Discount · '+s.discount.map(k=>ratioNames[k]).join(', ')));
    const link=make('span','open-label','Challenge, evidence & valuation');
    const arrow=make('span','chevron');arrow.setAttribute('aria-hidden','true');
    summary.append(names,line,arrow,link);
    const numbers=make('span','valuation-preview');
    numbers.append(make('span','meta','Investment review · '+stamp(c.reviewDate)),stats);
    const consensus=window.privateQuotes?.summary(c.ticker,c.currency,c.target);
    if(consensus)numbers.append(consensus);
    if(v.willingness?.hold!=null){
      const same=make('span','flat-cue','Same multiple '+money(v.willingness.hold,c.currency));
      footer.insertBefore(same,footer.firstChild);
    }
    numbers.append(footer);
    if(v.watch){
      const reason=make('span','why watch-reason');
      reason.append(make('strong','','Watch · '+watchNames[whyWait(v)]+'  '),v.watch.why);
      if(v.watch.reason==='Proof' && whyWait(v)==='Both')reason.append(' The displayed close also exceeds Scout’s target.');
      numbers.append(reason);
    }
    if(c.decision==='Skip'){
      const risk=make('span','why');
      risk.append(make('strong','','Why skip  '),c.headline);
      numbers.append(risk);
    }
    if(c.decision==='Buy'){
      const next=make('span','why');
      next.append(make('strong','','Risk check  '),c.trigger);
      numbers.append(next);
    }
    summary.append(numbers);
    box.append(summary);
    box.addEventListener('toggle',()=>{
      if(box.open && box.children.length===1){
        const body=detail(c,v,updates);
        body.prepend(evidenceFirst(c),threePoints(c),numbers);
        box.append(body);
      }else if(box.open){
        box.querySelector('.dossier .three-points').after(numbers);
      }else{
        summary.append(numbers);
      }
      if(!box.open && box.isConnected && location.hash==='#review-'+encodeURIComponent(c.ticker))window.history.replaceState(null,'',themeHash(active?.id));
    });
    return box;
  }
  let universe=[], groups=[], byTheme=new Map(), active=null;
  const themeHash=name=>name?'#theme-'+encodeURIComponent(name):'#brief';
  const covered=c=>!!data.valuations[c.ticker];
  const isDiscount=c=>covered(c) && factsFor(c).screen.discount.length>0;
  function directory(){
    const current=active?.id;
    universe=data.companies.concat(data.prospects.map(c=>({...c,currency:c.ticker.endsWith('.TO')?'CAD':'USD'})));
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
    const all={name:'',tickers:universe};
    el('shortcuts').replaceChildren(...[all,...groups].map(g=>themeButton(g,g.name||'All themes')));
    el('branches').replaceChildren();
    window.privateQuotes?.load(data);
  }
  function themeButton(g,label){
    const b=make('button','',label);
    b.type='button'; b.value=g.id||g.name;
    if(g.name)b.append(make('span','theme-count',g.tickers.length));
    b.addEventListener('click',()=>setTheme(b.value));
    return b;
  }
  function themeView(){
    const path=[];
    for(let g=active;g;g=g.parent)path.unshift(g);
    for(const b of el('shortcuts').children)b.setAttribute('aria-pressed',String((path[0]?.id||'')===b.value));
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
        menu.addEventListener('change',()=>setTheme(menu.value));
        compact.append(menu);
      }
      menu.value=path[i]?.id||g?.id||'';
    });
    while(compact.children.length>levels.length)compact.lastChild.remove();
    const container=el('branches');
    container.hidden=!active;
    let depth=0;
    for(const g of path){
      if(!g.children.length || g.children.length===1)break;
      let row=container.children[depth];
      if(!row||row.dataset.parent!==g.name){
        if(row)while(container.children.length>depth)container.lastChild.remove();
        row=make('div','branch-row');
        row.dataset.parent=g.name;
        row.setAttribute('role','group');
        row.setAttribute('aria-label',g.name==='AI'?'Five layers of AI':g.name+' subthemes');
        row.append(themeButton(g,g.name==='AI'?'All AI':'All'));
        g.children.forEach((n,i)=>{
          const title=g.name==='AI'?(i+1)+' · '+n.name:n.name;
          row.append(themeButton(n,title));
        });
        container.append(row);
      }
      const picked=path[depth+1]?.id||g.id;
      for(const b of row.children)b.setAttribute('aria-pressed',String(b.value===picked));
      depth++;
    }
    while(container.children.length>depth)container.lastChild.remove();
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
  function setTheme(name,write=true){
    active=byTheme.get(name)||null;
    updatesOnly=false;focusFilter='';selected='All';visible=size;
    el('business-type').value='';el('search').value='';el('source-filter').value='';el('watch-filter').value='';mode='all';
    if(write && location.hash!==themeHash(name))window.history.pushState(null,'',themeHash(name));
    renderMatches();
  }
  function coverage(){
    const rows=data.companies, news=publishers.get('news');
    const verified=rows.filter(c=>data.market[c.ticker].status==='ok').length;
    const newer=rows.filter(c=>factsFor(c).price.date>c.reviewDate).length;
    const checked=news?.checkedTickers?.length||0, total=universe.length;
    el('overview').textContent=total+' companies across '+groups.length+' themes. Start with what customers will do. Open a forecast to challenge it and see the valuation.';
    el('buy-explainer').textContent='Scout weighs business quality, price, downside and prospective returns. USD cash at 3.75% is one comparison.';
    el('coverage').textContent=verified+' delayed quotes verified. '+newer+' closes are from after the review day. Other prices may predate the review. '+checked+' of '+total+' names checked for news. '+(news?.missedTickers?.length?'Missed searches · '+news.missedTickers.join(', '):'');
    const missing=make('p','meta');
    missing.textContent='Review prices or older quotes · '+rows.filter(c=>data.market[c.ticker].status!=='ok').map(c=>c.ticker).join(', ');
    el('price-gaps').replaceChildren(missing);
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
    visible = size;
    renderMatches();
  }
  function clear() {
    setTheme('');
  }
  function matches(c, filter) {
    const f=data.forecasts[c.ticker];
    return !filter||[c.ticker,c.company,c.theme,c.headline,c.origin?.label,c.fund,f.category,f.prediction,f.why,f.challenge,f.disproof,
      ...[...byTheme.values()].filter(g=>g.tickers.includes(c.ticker)).map(g=>g.name)]
      .some(x=>x && x.toLowerCase().includes(filter));
  }
  const categoryMatch=c=>!el('business-type').value||data.forecasts[c.ticker].category===el('business-type').value;
  function inScope(c){
    return categoryMatch(c) && (!active || active.tickers.includes(c.ticker)) && (!focusFilter || isDiscount(c));
  }
  let mode='all';
  function renderStream() {
    const macro=mode==='macro';
    for(const b of el('signal-mode').children)b.setAttribute('aria-pressed',String(mode===b.value));
    el('source-label').hidden=mode!=='all';
    const source = el('source-filter').value;
    const filter = query();
    const restrict = selected !== 'All' || el('business-type').value || active || focusFilter || updatesOnly;
    const eligible = universe.filter(c => inScope(c) && watchMatches(c) && (selected === 'All' || selected === c.decision));
    const symbols = new Set(eligible.map(c => c.ticker));
    const matching = new Set(eligible.filter(c => matches(c, filter)).map(c => c.ticker));
    const later = updatesOnly ? new Set(eligible.flatMap(c => recent(c).map(e => e.id))) : null;
    if(mode==='checks'){
      const checks=data.cases.filter(c=>symbols.has(c.follow) &&
        (!filter||matching.has(c.follow)||[c.ticker,c.company,c.lead.title,c.observed].some(x=>x.toLowerCase().includes(filter)))&&
        (!updatesOnly||reportDay(c.lead)>=universe.find(row=>row.ticker===c.follow).reviewDate));
      const pending=eligible.filter(c=>covered(c)&&matching.has(c.ticker)&&(!updatesOnly||recent(c).length));
      pending.sort((a,b)=>Number(alertReached(b,factsFor(b)))-Number(alertReached(a,factsFor(a)))||a.ticker.localeCompare(b.ticker));
      el('signals-summary').textContent=checks.length+' reviewed '+(checks.length===1?'event':'events')+' · '+pending.length+' current '+(pending.length===1?'test':'tests');
      el('stream').replaceChildren(...checks.map(thesisCheck));
      if(!checks.length)el('stream').append(make('p','meta','No published event assessment matches this selection.'));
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
    const events = data.events.filter(e => {
      if(macro)return publishers.get(e.source)?.kind==='Macro';
      if (later && !later.has(e.id)) return false;
      if (source && source !== e.source) return false;
      if (restrict && !e.tickers.some(t => symbols.has(t))) return false;
      return !filter || e.title.toLowerCase().includes(filter) || e.tickers.some(t => matching.has(t)) ||
        publishers.get(e.source)?.name.toLowerCase().includes(filter);
    });
    const latest=data.runs.find(run=>run.asOf===data.asOf);
    const filtered=restrict||source||filter;
    el('signals-summary').textContent = (filtered ? events.length+' matching '+(events.length===1?'signal':'signals')+'. ' :
      (latest?latest.newCount+(latest.newCount===1?' new item':' new items')+' in the last check.':''));
    if(macro)el('signals-summary').textContent='Across all companies and filters · Check how rates, currencies and demand could change margins or financing costs.';
    else el('signals-summary').textContent+=' Matches need verification.';
    const list = make('ol', 'stream');
    for (const event of events.slice(0, visible)) list.append(signalLine(event, true));
    el('stream').replaceChildren(list);
    if (!events.length) {
      const text = data.events.length ? 'No signals match these filters.' :
        'No public signals in this edition. The dated reviews and their evidence are still available.';
      el('stream').append(empty(text, data.events.length > 0));
    }
    el('more').hidden = visible >= events.length;
    el('more').textContent = 'Show more signals (' + Math.max(0, events.length - visible) + ')';
  }
  function trackedCard(c){
    const box=make('details','review tracked');
    box.id='review-'+c.ticker;
    const summary=make('summary','card-top');
    const names=make('span','names');
    names.append(make('strong','symbol',c.ticker),make('span','company',c.company),
      make('span','badge tracked-label','Unrated'));
    summary.append(names,forecastSummary(c));
    const reference=window.privateQuotes?.summary(c.ticker,c.currency,null);
    if(reference)summary.append(reference);
    const signals=data.events.filter(e=>e.tickers.includes(c.ticker));
    const footer=make('span','quick');
    footer.append(make('span','theme',c.theme),make('span','expander',signals.length?'Evidence & news':'Evidence'));
    summary.append(footer,make('span','chevron'));
    box.append(summary);
    box.addEventListener('toggle',()=>{
      if(!box.open && box.isConnected && location.hash==='#review-'+encodeURIComponent(c.ticker))
        window.history.replaceState(null,'',themeHash(active?.id));
      if(!box.open||box.children.length>1)return;
      const body=make('div','dossier');
      const source=make('div','links'), a=make('a','ticker-link',c.theme);
      a.href=themeHash(c.theme);
      source.append(a,external(c.fund+' holdings · '+stamp(c.asOf),c.url));
      body.append(evidenceFirst(c),threePoints(c),note("Research lead · awaiting issuer review",c.reason),source);
      const view=window.privateQuotes?.detail(c.ticker,c.currency,null);
      if(view)body.append(view);
      if(signals.length){
        const stream=make('ol','substream');
        for(const e of signals)stream.append(signalLine(e,false));
        body.append(stream);
      }
      box.append(body);
    });
    return box;
  }
  function renderMatches() {
    const filter=query();
    themeView();
    const scope=universe.filter(c=>categoryMatch(c) && (!active||active.tickers.includes(c.ticker)) && matches(c,filter));
    const eligible=scope.filter(inScope);
    el('discount-filter').textContent='Discount to both '+scope.filter(isDiscount).length;
    const affected = eligible.filter(c => recent(c).length);
    const toggle = el('changes');
    if (!affected.length) updatesOnly = false;
    toggle.hidden = !affected.length;
    toggle.setAttribute('aria-pressed', String(updatesOnly));
    toggle.textContent = 'Review-day & later · '+affected.length;
    el('discount-filter').setAttribute('aria-pressed',String(focusFilter==='discount'));
    const found=updatesOnly?affected:eligible;
    el('watch-filter').hidden=selected!=='Watch';
    const displayed=found.filter(c=>watchMatches(c)&&(selected==='All'||c.decision===selected));
    function rank(c){
      const v=factsFor(c),u=v?.screen.upside??-200;
      if(el('sort').value==='upside')return u;
      if(el('sort').value==='news')return data.events.filter(e=>e.tickers.includes(c.ticker)).length;
      if(!v)return 250;
      const alert=alertReached(c,v);
      return (c.decision==='Buy'?1000:c.decision==='Watch'?500:0)+(alert?4:0)+
        (v.screen.discount.length?2:0)+Math.max(-100,Math.min(100,100*u));
    }
    displayed.sort((a,b)=>el('sort').value==='ticker'?a.ticker.localeCompare(b.ticker):rank(b)-rank(a));
    for (const button of el('decisions').children) {
      const value = button.value;
      const count = value === 'All' ? found.length : found.filter(c => c.decision === value).length;
      button.setAttribute('aria-pressed', String(value === selected));
      button.replaceChildren(value, make('span', '', count));
    }
    el('matched').textContent = displayed.length + ' of ' + (active?active.tickers.length:universe.length);
    const cards = el('cards');
    const expanded = new Set(Array.from(cards.children).filter(n => n.open).map(n => n.id));
    const items = displayed.map(c => {
      const node = covered(c)?card(c):trackedCard(c);
      node.open = expanded.has(node.id);
      return node;
    });
    cards.replaceChildren(...items);
    if (!items.length) {
      cards.append(empty('No companies match these filters.',true));
    }
    renderStream();
  }
  function isStale(when) {
    const instant = Date.parse(when);
    return !Number.isFinite(instant) || Date.now() - instant > 36 * 3600000;
  }
  function renderSources() {
    const checks = data.sources;
    const good = checks.filter(s => s.status === 'ok').length;
    const stale = isStale(data.asOf);
    const total = checks.length;
    const status = total ? good + ' of ' + total + ' sources complete' : 'No feed checks published';
    el('health').textContent = status;
    el('health').classList.toggle('issue', stale || good !== total || !total);
    el('source-total').textContent = status;
    el('updated').textContent = 'Last check · ' + stamp(data.asOf);
    el('warning').hidden = !stale && total > 0 && !checks.some(s=>s.status==='failed');
    el('warning').textContent = stale ? 'The daily check is overdue. Treat this as an older edition.' :
      total === 0 ? 'Daily checks have yet to report. Showing the latest published reviews.' :
        'Some feeds returned incomplete results. Check the source log for coverage gaps.';
    el('method-stamp').replaceChildren(
      make('strong', '', 'Daily at 22:37 UTC'),
      make('span', 'meta', 'Latest check · ' + stamp(data.asOf)));
    if (data.runUrl) el('method-stamp').append(external('View workflow run', data.runUrl));
    const filter = el('source-filter');
    const prior = filter.value;
    filter.replaceChildren(new Option('All sources', ''));
    const list = el('source-list');
    list.replaceChildren();
    for (const item of checks) {
      filter.add(new Option(item.name, item.id));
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
    if (publishers.has(prior)) filter.value = prior;
    if (!total) list.append(empty('The first source report is pending.'));
    const runs = el('runs');
    runs.replaceChildren();
    for (const run of data.runs.slice().sort((a, b) => Date.parse(b.asOf) - Date.parse(a.asOf)).slice(0, 14)) {
      const row = make('div', 'run');
      row.append(external(stamp(run.asOf), run.runUrl),
        make('span', 'meta', run.ok + '/' + run.total + ' sources · ' + run.newCount + ' new'));
      runs.append(row);
    }
    if (!data.runs.length) runs.append(empty('No earlier runs recorded.'));
  }
  function render() {
    directory();
    coverage();
    renderSources();
    caseMenu();
    renderMatches();
  }
  function route() {
    const hash = location.hash;
    const example=data.cases.find(c=>hash===caseHash(c)||hash==='#case-'+c.ticker||(c.decision==='Retired'&&hash==='#review-'+c.ticker));
    const how = !!example || hash === '#how' || hash === '#how-it-works' || hash === '#sources';
    el('how').hidden = !how;
    el('brief').hidden = how;
    el(how ? 'how-tab' : 'brief-tab').setAttribute('aria-current', 'page');
    el(how ? 'brief-tab' : 'how-tab').removeAttribute('aria-current');
    document.title = (how ? 'How it works' : 'Daily brief') + ' · Thesis Scout';
    if(example){
      el('case-choice').value=caseHash(example);
      opinion='';showStep(hash==='#review-'+example.ticker?3:1);
      el('lab').scrollIntoView({block:'start'});
      return;
    }
    if(hash.startsWith('#theme-')){
      const group=[...byTheme.keys()].find(name=>themeHash(name)===hash);
      if(group)setTheme(group,false);
    }else if(hash==='#brief'||!hash)setTheme('',false);
    if (hash.startsWith('#review-')) {
      const company = universe.find(c => '#review-' + encodeURIComponent(c.ticker) === hash);
      if (company) {
        const id = 'review-' + company.ticker;
        if (!el(id)) setTheme('',false);
        el(id).open = true;
        el(id).querySelector('summary').focus({preventScroll: true});
        el(id).scrollIntoView({block:'start'});
        return;
      }
    }
    if(hash==='#checks'){
      mode='checks';renderStream();el('signals').scrollIntoView({block:'start'});return;
    }
    if (hash === '#sources' || hash === '#signals' || hash === '#content') {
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
      if(!next.forecasts || !next.theses || !next.studies || !next.materiality)throw new Error();
      const first = !data;
      data = next;
      data.events.sort((a, b) => Date.parse(b.published || b.firstSeen) - Date.parse(a.published || a.firstSeen));
      publishers = new Map(data.sources.map(s => [s.id, s]));
      render();
      notice.hidden = true;
      if (first) route();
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
  for(const b of el('signal-mode').children)b.addEventListener('click',()=>{mode=b.value;visible=size;renderStream();});
  el('watch-filter').addEventListener('change',()=>{visible=size;renderMatches();});
  el('changes').addEventListener('click',()=>{ updatesOnly=!updatesOnly; selected='All';visible=size; renderMatches(); });
  for(const view of ['discount']) el(view+'-filter').addEventListener('click',()=>{
    focusFilter=focusFilter===view?'':view;
    selected='All';updatesOnly=false;visible=size;renderMatches();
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
