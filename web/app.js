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
  function signalLine(event, tags) {
    const node = make('li', 'event');
    const source = publishers.get(event.source);
    const meta = make('div', 'event-meta');
    meta.append(make('span', 'signal-kind', source?.kind || 'Publication'),
      make('span', 'meta', stamp(event.published || event.firstSeen)));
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
    if (tags && event.tickers.length) {
      const links = make('div', 'tickers');
      for (const symbol of event.tickers) {
        if (!data.companies.some(c => c.ticker === symbol)){
          const lead=data.prospects.find(c=>c.ticker===symbol);
          if(lead)links.append(leadButton(lead));
          continue;
        }
        const a = make('a', 'ticker-link', symbol);
        a.href = '#review-' + encodeURIComponent(symbol);
        links.append(a);
      }
      if (links.children.length) node.append(links);
    }
    return node;
  }
  function recent(c) {
    return data.events.filter(e => {
      if (!e.tickers.includes(c.ticker) || !e.published) return false;
      const date = new Date(e.published);
      if (!Number.isFinite(date.getTime())) return false;
      const key = isDay(e.published) ? e.published : isoDay.format(date);
      return key > c.reviewDate;
    });
  }
  function history(c) {
    const revisions = make('ol', 'timeline');
    const records = [c, ...(c.history || []).slice().sort((a,b) => Date.parse(b.date) - Date.parse(a.date))];
    const dates = new Set();
    for (const h of records) {
      const date = h.date || h.reviewDate;
      const key = [date, h.headline, h.decision, h.target].join('|');
      if (dates.has(key)) continue;
      dates.add(key);
      const row = make('li');
      row.append(make('p', 'meta', stamp(date) + ' · ' + h.reviewer));
      const signal = make('p', 'revision');
      signal.append(badge(h.decision), h.headline);
      row.append(signal, make('p', 'meta', '12-month target ' + money(h.target, c.currency)));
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
    const institutional=window.ScoutConsensus.detail(c.ticker,c.currency,c.target);
    if(institutional)body.append(institutional);
    body.append(multiples(v));
    if(a.metric){
      const line=make('div','math');
      const label=a.basisLabel+' · '+cash(a.basis)+' × '+mul(a.exit)+(a.netDebtPerShare?(a.netDebtPerShare>0?' less ':' plus ')+cash(Math.abs(a.netDebtPerShare))+(a.netDebtPerShare>0?' net claims/share':' net cash/share'):'')+' ≈ '+cash(c.target);
      line.append(make('h4','',label),make('p','',a.method));
      const metric=({'P/E':'Earnings','P/FCF':'Free cash flow','P/S':'Sales','EV/EBITDA':'EBITDA'}[a.metric]||'Adjusted EBITDA')+' per share';
      if(b.today)line.append(make('p','',metric+' '+pct(b.growth)+' and '+a.metric+' '+pct(b.shift)+' imply '+pct(s.upside)+' price return. The current price is '+mul(b.implied)+' on the forecast.'));
      else line.append(make('p','','The comparison uses the same forecast at both prices. The current price implies '+mul(b.implied)+'.'));
      line.append(make('p','meta','12-month target set '+c.reviewDate+' · Values use the displayed close. Figures are rounded.'));
      body.append(line);
    } else body.append(note('Why there is no target',a.reason));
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
    if(updates.length){
      const stream=make('ol','substream');
      for(const event of updates)stream.append(signalLine(event,false));
      body.append(panel('News since review ('+updates.length+')',stream));
    }
    const all=make('div','links');
    namesFor(c).forEach(g=>{const a=make('a','ticker-link',g.name);a.href='#theme-'+encodeURIComponent(g.name);all.append(a);});
    const anchor=make('a','permalink','Link to '+c.ticker+' review');
    anchor.href='#review-'+encodeURIComponent(c.ticker);
    body.append(all,make('p','meta','Idea · '+c.origin.label+'   /   Review · '+c.reviewer+' · '+c.reviewDate),anchor);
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
    if(updates.length)names.append(make('span','flag',updates.length+' new'));
    names.append(badge(c.decision));
    const stats=make('span','main-metrics');
    const reached=alertReached(c,v);
    const message=reached?(s.stale?'Verify close':'Review now'):(c.decision==='Buy'?'Buy ceiling':'Price alert');
    const dateLabel=(p.source==='review'?'Review close':p.source==='stale'?'Older close':'Close')+' · '+compactDay(p.date);
    stats.append(cell(dateLabel,money(p.price,c.currency),null),
      cell('12m target',money(c.target,c.currency),pct(s.upside),s.upside>0?'gain':''),
      cell(c.decision==='Buy'?'Review above':'Reconsider at',money(v.audit.alert,c.currency),v.audit.alert?message:'Needs evidence',reached?'review-price reached':'review-price'));
    if(a.metric){
      stats.append(cell((b.today?'Current ':'Implied ')+a.metric,mul(b.today||b.implied),b.today?'Trailing':'On forecast'),
        cell('Exit '+a.metric,mul(a.exit),b.direction+' '+pct(b.shift),'exit'));
    }else{
      const withheld=make('span','not-modeled');
      withheld.append(make('span','meta','Valuation basis'),make('strong','',a.method));
      stats.append(withheld);
    }
    const line=make('span','why');
    line.append(make('strong','',a.metric?'Why '+mul(a.exit)+'  ':'Why wait  '),a.reason);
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
    const link=make('span','expander','Evidence & risks');
    footer.append(link);
    const arrow=make('span','chevron');arrow.setAttribute('aria-hidden','true');
    summary.append(names,stats);
    const consensus=window.ScoutConsensus.summary(c.ticker,c.currency,c.target);
    if(consensus)summary.append(consensus);
    summary.append(footer);
    summary.append(line,arrow);
    if(c.decision==='Buy'){
      const next=make('span','why');
      next.append(make('strong','','Risk check  '),c.trigger);
      summary.append(next);
    }
    box.append(summary);
    box.addEventListener('toggle',()=>{
      if(box.open && box.children.length===1)box.append(detail(c,v,updates));
      if(!box.open && box.isConnected && location.hash==='#review-'+encodeURIComponent(c.ticker))window.history.replaceState(null,'','#brief');
    });
    return box;
  }
  function selectedTheme() {
    return data.themes.find(g=>g.name===el('theme-filter').value);
  }
  function qualifies(c) {
    const theme=selectedTheme(), s=factsFor(c).screen;
    return (!theme||theme.tickers.includes(c.ticker)) && (!updatesOnly||recent(c).length) &&
      (!focusFilter || s.discount.length>0);
  }
  function themeView(){
    const theme=selectedTheme(), box=el('theme-view');
    box.replaceChildren();
    box.hidden=!theme;
    for (const btn of el('shortcuts').children)btn.setAttribute('aria-pressed',String((theme?.name||'')===btn.value));
    if(!theme)return;
    const names=make('div','tickers');
    for (const ticker of theme.tickers){
      const link=make('a','ticker-link',ticker);
      link.href='#review-'+encodeURIComponent(ticker);
      names.append(link);
    }
    const risk=make('p','theme-risk');
    risk.append(make('strong','','Watch for '),theme.watch[0].toLowerCase()+theme.watch.slice(1));
    box.append(make('h2','',theme.name),make('p','',theme.thesis),risk,names);
  }
  function setTheme(name) {
    el('theme-filter').value=name;
    updatesOnly=false;focusFilter='';selected='All';visible=size;
    el('search').value='';el('source-filter').value='';
    window.history.replaceState(null,'',name?'#theme-'+encodeURIComponent(name):'#brief');
    renderMatches();
  }
  function coverage(){
    const rows=data.companies, n=rows.length, news=publishers.get('news');
    const verified=rows.filter(c=>data.market[c.ticker].status==='ok').length;
    const newer=rows.filter(c=>factsFor(c).price.date>c.priceDate).length;
    const checked=news?.checkedTickers?.length||0;
    const total=n+data.prospects.length;
    el('overview').textContent=data.themes.length+' themes · '+n+' reviewed · '+data.prospects.length+' ETF additions · '+checked+' news checks';
    el('why-label').textContent='How decisions work';
    el('buy-explainer').textContent='All three decisions are available. We weigh business quality, the price, downside, evidence and prospective returns. Cash at 3.75% is one comparison, never a cutoff.';
    el('coverage').textContent=verified+' delayed quotes verified, including '+newer+' closes newer than the reviews. Other rows show dated review or older prices. '+checked+' of '+total+' names checked for news. '+(news?.missedTickers?.length?'Missed searches · '+news.missedTickers.join(', '):'');
    const missing=make('p','meta');
    missing.textContent='Review prices or older quotes · '+rows.filter(c=>data.market[c.ticker].status!=='ok').map(c=>c.ticker).join(', ');
    el('price-gaps').replaceChildren(missing);
    const prior=el('theme-filter').value;
    const filter=el('theme-filter');
    filter.replaceChildren(new Option('All '+data.themes.length+' themes',''));
    for(const g of [...data.themes].sort((a,b)=>a.name.localeCompare(b.name)))filter.add(new Option(g.name+' ('+g.tickers.length+')',g.name));
    filter.value=prior;
    const tray=el('shortcuts');
    tray.replaceChildren();
    for(const g of [{name:'',tickers:rows},...data.themes.slice(0,9)]){
      const btn=make('button','',g.name.split(' · ')[0]||'All themes');
      btn.type='button';btn.value=g.name;btn.addEventListener('click',()=>setTheme(g.name));tray.append(btn);
    }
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
    selected = value;
    visible = size;
    renderMatches();
  }
  function clear() {
    updatesOnly = false; focusFilter='';
    el('search').value = '';
    el('theme-filter').value = '';
    el('source-filter').value = '';
    if(location.hash.startsWith('#theme-'))window.history.replaceState(null,'','#brief');
    choose('All');
  }
  function matches(c, filter) {
    return [c.ticker, c.company, c.theme, c.headline, c.origin.label,...namesFor(c).map(g=>g.name)].some(field => field.toLowerCase().includes(filter));
  }
  function renderStream() {
    const source = el('source-filter').value;
    const filter = query();
    const theme = el('theme-filter').value;
    const restrict = selected !== 'All' || theme || focusFilter || updatesOnly;
    const eligible = data.companies.filter(c => qualifies(c) && (selected === 'All' || selected === c.decision));
    const symbols = new Set(eligible.map(c => c.ticker));
    const matching = new Set(eligible.filter(c => matches(c, filter)).map(c => c.ticker));
    if(selected==='All'&&!updatesOnly&&!focusFilter)for(const lead of data.prospects){
      if(theme && theme!==lead.theme)continue;
      symbols.add(lead.ticker);
      if(leadMatches(lead,filter))matching.add(lead.ticker);
    }
    const later = updatesOnly ? new Set(eligible.flatMap(c => recent(c).map(e => e.id))) : null;
    const events = data.events.filter(e => {
      if (later && !later.has(e.id)) return false;
      if (source && source !== e.source) return false;
      if (restrict && !e.tickers.some(t => symbols.has(t))) return false;
      return !filter || e.title.toLowerCase().includes(filter) || e.tickers.some(t => matching.has(t)) ||
        publishers.get(e.source)?.name.toLowerCase().includes(filter);
    });
    const latest=data.runs.find(run=>run.asOf===data.asOf);
    const filtered=restrict||source||filter;
    el('signals-summary').textContent = (filtered ? events.length+' matching '+(events.length===1?'signal':'signals')+'. ' :
      (latest?latest.newCount+(latest.newCount===1?' new item':' new items')+' in the last check. ':''))+
      'New headlines do not automatically change a decision.';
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
  function leadMatches(lead,filter) {
    return [lead.ticker,lead.company,lead.theme,lead.fund].some(x=>x.toLowerCase().includes(filter));
  }
  function leadButton(lead) {
    const b=make('button','ticker-link',lead.ticker);
    b.type='button';
    b.addEventListener('click',()=>{
      setTheme(lead.theme);el('search').value=lead.ticker;renderMatches();
      el('lead-list').scrollIntoView({block:'start'});
    });
    return b;
  }
  function leads(group,filter){
    const host=el('lead-list');
    const rows=data.prospects.filter(l=>(!group||l.theme===group.name) && leadMatches(l,filter));
    host.hidden=selected!=='All'||updatesOnly||!!focusFilter||!rows.length;
    host.replaceChildren();
    if(host.hidden)return;
    const wrap=make('details','leads');
    wrap.open=!!filter||!!group;
    wrap.append(make('summary','',rows.length+' ETF '+(rows.length===1?'addition':'additions')+' · Daily news, awaiting company review'));
    const grid=make('div','leads-grid');
    for(const l of rows){
      const row=make('div','lead');
      row.append(leadButton(l),make('strong','',l.company),make('p','',l.reason),external(l.fund+' · '+l.asOf,l.url));
      grid.append(row);
    }
    wrap.append(grid);host.append(wrap);
  }
  function renderMatches() {
    const filter = query();
    themeView();
    const group=selectedTheme();
    const scope=data.companies.filter(c=>(!group||group.tickers.includes(c.ticker)) && matches(c,filter));
    const eligible=scope.filter(c=>!focusFilter || factsFor(c).screen.discount.length);
    el('discount-filter').textContent='Discount to both '+scope.filter(c=>factsFor(c).screen.discount.length).length;
    const affected = eligible.filter(c => recent(c).length);
    const toggle = el('changes');
    if (!affected.length) updatesOnly = false;
    toggle.hidden = !affected.length;
    toggle.setAttribute('aria-pressed', String(updatesOnly));
    toggle.textContent = 'Later news '+affected.length;
    el('discount-filter').setAttribute('aria-pressed',String(focusFilter==='discount'));
    const found=updatesOnly?affected:eligible;
    const displayed=found.filter(c=>selected==='All'||c.decision===selected);
    function rank(c){
      const v=factsFor(c),u=v.screen.upside??-200;
      if(el('sort').value==='upside')return u;
      if(el('sort').value==='news')return recent(c).length;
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
    el('matched').textContent = displayed.length + ' of ' + (group?group.tickers.length:data.companies.length);
    leads(group,filter);
    const cards = el('cards');
    const expanded = new Set(Array.from(cards.children).filter(n => n.open).map(n => n.id));
    const items = displayed.map(c => {
      const node = card(c);
      node.open = expanded.has(node.id);
      return node;
    });
    cards.replaceChildren(...items);
    if (!items.length) {
      const text = !data.companies.length ? 'No published reviews yet.' :
        query() || el('theme-filter').value ? 'No company reviews match these filters.' : 'No ' + selected + ' decisions in this edition.';
      cards.append(empty(selected==='Buy'?'No current Buy in this selection. Clear the filters to see all decisions.':text, data.companies.length > 0));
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
    const status = total ? good + ' of ' + total + ' sources checked successfully' : 'No feed checks published';
    el('health').textContent = status;
    el('health').classList.toggle('issue', stale || good !== total || !total);
    el('source-total').textContent = status;
    el('updated').textContent = 'Last check · ' + stamp(data.asOf);
    el('warning').hidden = !stale && total > 0 && total === good;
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
    coverage();
    renderSources();
    renderMatches();
  }
  function route() {
    const hash = location.hash;
    const how = hash === '#how' || hash === '#how-it-works' || hash === '#sources';
    el('how').hidden = !how;
    el('brief').hidden = how;
    el(how ? 'how-tab' : 'brief-tab').setAttribute('aria-current', 'page');
    el(how ? 'brief-tab' : 'how-tab').removeAttribute('aria-current');
    document.title = (how ? 'How it works' : 'Daily brief') + ' · Thesis Scout';
    if(hash.startsWith('#theme-')){
      const group=data.themes.find(g=>'#theme-'+encodeURIComponent(g.name)===hash);
      if(group) setTheme(group.name);
    }
    if (hash.startsWith('#review-')) {
      const company = data.companies.find(c => '#review-' + encodeURIComponent(c.ticker) === hash);
      if (company) {
        const id = 'review-' + company.ticker;
        if (!el(id)) clear();
        el(id).open = true;
        el(id).querySelector('summary').focus({preventScroll: true});
        el(id).scrollIntoView({block:'start'});
        return;
      }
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
      if (![next.companies, next.sources, next.events, next.runs].every(Array.isArray)) throw new Error();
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
  el('changes').addEventListener('click',()=>{ updatesOnly=!updatesOnly; selected='All';visible=size; renderMatches(); });
  for(const view of ['discount']) el(view+'-filter').addEventListener('click',()=>{
    focusFilter=focusFilter===view?'':view;
    selected='All';updatesOnly=false;visible=size;renderMatches();
  });
  el('sort').addEventListener('change',renderMatches);
  el('search').addEventListener('input',()=>{visible=size;renderMatches();});
  el('theme-filter').addEventListener('change',()=>setTheme(el('theme-filter').value));
  el('source-filter').addEventListener('change', () => { visible = size; renderStream(); });
  el('more').addEventListener('click', () => {
    const first = visible;
    visible += size;
    renderStream();
    el('stream').querySelectorAll('.event-link')[first]?.focus({preventScroll: true});
  });
  window.ScoutConsensus.init(()=>{if(data)renderMatches()},()=>data?.companies.map(c=>c.ticker));
  el('refresh').addEventListener('click', load);
  window.addEventListener('hashchange', () => { if (data) route(); });
  setInterval(()=>{if(!document.hidden)load();}, 15*60*1000);
  load();
})();
