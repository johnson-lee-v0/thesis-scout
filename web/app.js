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
        if (!data.companies.some(c => c.ticker === symbol)) continue;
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
  const ratioNames = {ps:'P/S', pe:'P/E', ev:'EV/EBITDA', pb:'P/B'};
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
    const points = v.inputs.history.filter(o => Number.isFinite(o[key]) && o[key] > 0).map(o => [o.day,o[key]]);
    if (points.length < 3 || !v.price.ratios[key]) return null;
    points.push([v.price.date,v.price.ratios[key]]);
    const ns = document.querySelector('svg').namespaceURI;
    const svg = (tag,props) => {
      const el = document.createElementNS(ns,tag);
      for (const [k,n] of Object.entries(props)) el.setAttribute(k,String(n));
      return el;
    };
    const graph = svg('svg',{viewBox:'0 0 294 55',role:'img','aria-label':ratioNames[key]+' history, '+points.map(a=>a[0]+' '+mul(a[1])).join(', ')});
    const lo = Math.min(...points.map(p=>p[1])), hi = Math.max(...points.map(p=>p[1]));
    const coords = points.map(([d,n],i)=>[5+i*284/(points.length-1),49-42*(n-lo)/(hi-lo || 1)]);
    graph.append(svg('polyline',{points:coords.map(x=>x.join(',')).join(' '),fill:'none',stroke:'#007164','stroke-width':2.25}));
    coords.forEach(([cx,cy],i)=>{
      const dot = svg('circle',{cx,cy,r:i===points.length-1?4:2.4,fill:i===points.length-1?'#ab641a':'#007164'});
      const title = svg('title',{});
      title.textContent = points[i][0]+' · '+mul(points[i][1]);
      dot.append(title);
      graph.append(dot);
    });
    const holder = make('div','spark');
    holder.append(make('strong','',ratioNames[key]+' · '+mul(points.at(-1)[1])),graph,
      make('span','meta',points[0][0]+' to '+v.price.date+' · '+mul(lo)+' – '+mul(hi)));
    return holder;
  }
  function multiples(v) {
    const table=make('table','marks');
    const head=table.createTHead().insertRow();
    ['Multiple','Now','Exit','Own median','Peer median'].forEach(label=>head.append(make('th','',label)));
    const body=table.createTBody();
    const charts=make('div','charts');
    const notes=[];
    for(const [k,name] of Object.entries(ratioNames)){
      const r=v.relative.metrics[k], mark=v.price.ratios[k];
      const active=v.model.metric===name;
      const tr=body.insertRow();
      if(active) tr.className='used';
      function metric(n,compare){
        const td=tr.insertCell();
        td.append(mul(n));
        if(n&&compare&&mark) td.append(make('small','',pct(mark/n-1)));
      }
      tr.append(make('th','',name));
      metric(mark); metric(active?v.model.exit:null); metric(r.history,true); metric(r.peer,true);
      const visual=chart(v,k);
      if(visual)charts.append(visual);
      if(r.peer)notes.push(name+' · '+Object.keys(r.members).join(', '));
    }
    const block=make('div','compares');
    block.append(table,make('p','meta','Percentages compare the current multiple with the median. A dash means unavailable, not meaningful or unused.'));
    if (v.inputs.ev && !v.price.ratios.ev) block.append(make('p','meta','Last EV/EBITDA was '+mul(v.inputs.ev)+' on '+v.inputs.asOf+'. Debt and share data are insufficient to reprice it.'));
    if(charts.children.length)block.append(charts);
    if(notes.length) block.append(make('p','meta',v.relative.basket+' · '+v.relative.caveat+' '+notes.join(' · ')));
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
    if (p.source!=='review') close.append(' · ',external(market.provider,market.url));
    if(market.reason)close.append(' · '+market.reason);
    if (market.currency==='CAD')close.append(' · ',external('TMX Money',market.url));
    close.append(' · Financials '+(f.end?'through '+f.end:'as reviewed '+c.reviewDate)+'.');
    body.append(close,multiples(v));
    if(a.metric){
      const line=make('div','math');
      const label=a.basisLabel+' · '+cash(a.basis)+' × '+mul(a.exit)+(a.netDebtPerShare?' less '+cash(a.netDebtPerShare)+' net debt per share':'')+' ≈ '+cash(c.target);
      line.append(make('h4','',label),make('p','',a.method));
      const metric=a.metric==='P/S'?'Sales per share':'Earnings per share';
      if(b.today)line.append(make('p','',metric+' '+pct(b.growth)+' and '+a.metric+' '+pct(b.shift)+' imply '+pct(s.upside)+' price return. The current price is '+mul(b.implied)+' on the forecast.'));
      else line.append(make('p','','The comparison uses the same forecast at both prices. The current price implies '+mul(b.implied)+'.'));
      line.append(make('p','meta','12-month target set '+c.reviewDate+' · Original close '+cash(c.price)+' on '+c.priceDate+'. Figures are rounded.'));
      body.append(line);
    } else body.append(note('Why there is no target',a.reason));
    if(f.context)body.append(make('p','context',f.context));
    const test=make('div','assessment');
    test.append(make('h4','',c.decision+(s.passes&&c.decision!=='Buy'?' · Why wait?':' · What would change the call')));
    if(!s.passes || c.decision==='Buy') test.append(make('p','',c.trigger));
    else test.append(make('p','',c.headline));
    if(f.intrinsic || s.entry){
      const levels=make('div','levels');
      if(s.entry)levels.append(cell('Cash break-even',cash(s.entry),'Lower target ÷ 1.0375'));
      if(f.intrinsic)levels.append(cell('Intrinsic value',cash(f.intrinsic),'Dated cash-flow model'));
      if(s.conservative!=null)levels.append(cell('Strict entry test',cash(s.conservative),'Lower of stress or 75% of value'));
      test.append(levels);
    }
    test.append(make('p','meta',s.reason || 'Both targets beat 3.75% USD cash at this close and trailing free cash flow is positive. Confirm the operating trigger and risk before a new decision.'));
    if(f.fcfMargin!=null)test.append(make('p','meta','Trailing free cash flow margin '+f.fcfMargin.toFixed(1)+'%.'));
    body.append(test,note('Main risk',c.risk));
    const source=note('Business and investment thesis',c.thesis);
    source.append(listLinks([c.origin]));
    const evidence=note('What the evidence shows',c.review);
    evidence.append(listLinks(c.evidence));
    body.append(panel('Business, evidence and sources',source,evidence),
      panel('Valuation and independent check',note('Original target assumptions',c.valuation),
        note('Blind estimate · '+(c.blind?cash(c.blind):'Withheld'),c.blindNote)),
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
    const dateLabel=(p.source==='review'?'Review close':p.source==='stale'?'Older close':'Close')+' · '+compactDay(p.date);
    stats.append(cell(dateLabel,money(p.price,c.currency),null),
      cell('12m target',money(c.target,c.currency),pct(s.upside),s.upside>0?'gain':''),
      cell('Blind estimate',money(c.blind,c.currency),null));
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
    if(s.passes)footer.append(make('span','signal-kind','Clears cash'));
    if(s.discount.length)footer.append(make('span','signal-kind','Discount · '+s.discount.map(k=>ratioNames[k]).join(', ')));
    const link=make('span','expander','Evidence & risks');
    footer.append(link);
    const arrow=make('span','chevron');arrow.setAttribute('aria-hidden','true');
    summary.append(names,stats);
    summary.append(footer);
    summary.append(line,arrow);
    if(s.passes && c.decision!=='Buy'){
      const next=make('span','why');
      next.append(make('strong','','To reconsider  '),c.trigger);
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
      (!focusFilter || (focusFilter==='cash'?s.passes:s.discount.length>0));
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
    const shares=rows.filter(c=>factsFor(c).screen.passes);
    const cases=rows.filter(c=>factsFor(c).screen.conservative!=null);
    const reached=cases.filter(c=>factsFor(c).screen.passesCashValue);
    const verified=rows.filter(c=>data.market[c.ticker].status==='ok').length;
    const newer=rows.filter(c=>factsFor(c).price.date>c.priceDate).length;
    const checked=news?.checkedTickers?.length||0;
    el('overview').textContent=data.themes.length+' themes · '+n+' companies · '+checked+' included in completed news searches.';
    const text=rows.some(c=>c.decision==='Buy')?'How decisions work':'Why no Buys?';
    el('why-label').textContent=text;
    el('buy-explainer').textContent='Across all themes, '+shares.length+' companies clear the cash screen. '+reached.length+' of '+cases.length+' with cash-flow models pass the stricter price test. Some original studies only allowed Watch or Skip. A new Buy needs a separate review of the business, risk and entry price. The screen can flag candidates even when they trade above intrinsic value.';
    el('coverage').textContent=verified+' delayed quotes verified, including '+newer+' closes newer than the reviews. Other rows show dated review or older prices. '+checked+' of '+n+' names checked for news. '+(news?.missedTickers?.length?'Missed searches · '+news.missedTickers.join(', '):'');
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
  function renderMatches() {
    const filter = query();
    themeView();
    const group=selectedTheme();
    const scope=data.companies.filter(c=>(!group||group.tickers.includes(c.ticker)) && matches(c,filter));
    const eligible=scope.filter(c=>!focusFilter || (focusFilter==='cash'?factsFor(c).screen.passes:factsFor(c).screen.discount.length));
    el('cash-filter').textContent='Clears cash '+scope.filter(c=>factsFor(c).screen.passes).length;
    el('discount-filter').textContent='Discount to both '+scope.filter(c=>factsFor(c).screen.discount.length).length;
    const affected = eligible.filter(c => recent(c).length);
    const toggle = el('changes');
    if (!affected.length) updatesOnly = false;
    toggle.hidden = !affected.length;
    toggle.setAttribute('aria-pressed', String(updatesOnly));
    toggle.textContent = 'Later news '+affected.length;
    el('cash-filter').setAttribute('aria-pressed',String(focusFilter==='cash'));
    el('discount-filter').setAttribute('aria-pressed',String(focusFilter==='discount'));
    const found=updatesOnly?affected:eligible;
    const displayed=found.filter(c=>selected==='All'||c.decision===selected);
    function rank(c){
      const v=factsFor(c),u=v.screen.upside??-200;
      if(el('sort').value==='upside')return u;
      if(el('sort').value==='news')return recent(c).length;
      return (c.decision==='Buy'?1000:0)+(v.screen.passes?300:0)+
        (v.screen.passes&&v.screen.discount.length?100:0)+(c.decision==='Watch'?50:0)+Math.max(-45,Math.min(45,u));
    }
    displayed.sort((a,b)=>el('sort').value==='ticker'?a.ticker.localeCompare(b.ticker):rank(b)-rank(a));
    for (const button of el('decisions').children) {
      const value = button.value;
      const count = value === 'All' ? found.length : found.filter(c => c.decision === value).length;
      button.setAttribute('aria-pressed', String(value === selected));
      button.replaceChildren(value, make('span', '', count));
    }
    el('matched').textContent = displayed.length + ' of ' + (group?group.tickers.length:data.companies.length);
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
      cards.append(empty(selected==='Buy'?'No reviewed Buy in this selection. Use Clears cash to inspect the names above the return hurdle, then check the conditions for an upgrade.':text, data.companies.length > 0));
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
  for(const view of ['cash','discount']) el(view+'-filter').addEventListener('click',()=>{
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
  el('refresh').addEventListener('click', load);
  window.addEventListener('hashchange', () => { if (data) route(); });
  setInterval(()=>{if(!document.hidden)load();}, 15*60*1000);
  load();
})();
