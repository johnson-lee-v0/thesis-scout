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
  const ticker=t=>{
    const symbol=el('span','ticker',t);
    // Let the company notes wrap while keeping the listing symbol together.
    if(symbol.style)symbol.style.flexShrink='0';
    return symbol;
  };
  const list=(...items)=>box('chips',...items);
  const divider=()=>el('hr');
  let data,book,loop,checks,latest,desk,scan,reports=[],archive=[];
  const scanTime=v=>new Date(v).toLocaleString('en-CA',{dateStyle:'medium',timeStyle:'short',timeZone:'America/Toronto'})+' Toronto';
  const retry=()=>publicationIndex&&publicationIndex.asOf===data.asOf?publicationIndex.newsRetry:null;
  const recovered=t=>retry()?.completed.includes(t);
  const publisherFeeds=()=>publicationIndex?.asOf===data.asOf&&publicationIndex?.publisherFeeds
    ?publicationIndex.publisherFeeds:data.sources?.find(r=>r.id==='news')?.publisherFeeds;
  // Count an article once even when several companies share it. An open check
  // can outlive the article and must never create a fresh-news badge.
  const recentReports=()=>reports.filter(relevant);
  const reportsFor=(rows,t)=>rows.filter(r=>relevant(r)&&r.tickers.includes(t));
  const newReportsFor=t=>reportsFor(reports,t);
  const openChecks=()=>scan?caseTickers(scan.pending).filter(t=>!newReportsFor(t).length):[];
  const companyCount=n=>n+' '+(n===1?'company':'companies');
  const checkCount=n=>n+' open '+(n===1?'check':'checks');
  function updateCount(items){
    const count=new Set(items.flatMap(r=>r.tickers)).size;
    return (items.length?items.length+' new or revised '+(items.length===1?'report':'reports'):'No new reports')+
      (count?' · '+companyCount(count):'');
  }
  function scanState(t){
    if(!scan)return '';
    const n=newReportsFor(t).length;
    const rows=byCompany(t),urgent=rows.find(sourceWait),watch=rows.find(r=>r.state==='monitor');
    const status=urgent?sourceNames[urgent.state]:watch?'Monitoring · '+checkDate(watch):
      rows.length?'Source reviewed':scan.pending.includes(t)?'Open check':'';
    return [n?n+' new or revised '+(n===1?'report':'reports'):'',status,
      scan.missing.includes(t)&&!recovered(t)?(publisherFeeds()?'No current feeds':'Search incomplete'):''].filter(Boolean).join(' · ');
  }
  function searchReason(){
    if(publisherFeeds())return 'Publisher feeds did not provide enough recent items to complete the check.';
    if(retry())return 'Follow-up check completed '+scanTime(retry().checked)+'.';
    return 'Some company checks were incomplete in this edition.';
  }
  function feedSummary(){
    const feeds=publisherFeeds();
    if(!feeds)return '';
    const states=Object.values(feeds),source=data.sources.find(r=>r.id==='news');
    const checked=caseTickers(source.checkedTickers||[]).length,total=Object.keys(book).length;
    return states.filter(v=>v==='checked').length+' of '+states.length+' publisher feeds had recent items. '+
      'Scout checked those items against '+checked+' of '+total+' companies.';
  }
  function companyFeedStatus(t){
    const r=data.sources?.find(row=>row.id==='news');
    if(!r?.publisherFeeds||!t||t==='all')return '';
    if(r.missedTickers?.includes(t))return 'No current feed was available to check '+t+'.';
    if(!r.checkedTickers?.includes(t))return t+' was outside the scope of this dated scan.';
    return r.status==='ok'?'No report matched '+t+' in the checked feeds.':
      'No report matched '+t+' in the available feeds. Some feeds had no current items.';
  }
  function companyReports(t){
    const fresh=newReportsFor(t),earlier=reportsFor(archive,t);
    const open=scan?.version!==3&&scan?.pending.includes(t)&&!fresh.length;
    const assessments=byCompany(t).filter(r=>!fresh.some(e=>r.event===e.id));
    if(!fresh.length&&!earlier.length&&!open&&!assessments.length)return null;
    const area=box('block company-reports');
    if(fresh.length){
      area.append(box('line',heading('Latest reports · '+fresh.length,3),link('All updates →','#updates','small')),
        ...fresh.map(reportRow));
    }
    if(open)area.append(openCheckRow(t,true));
    const focus=assessments.filter(r=>r.state!=='context'||r.through===data.asOf);
    const older=assessments.filter(r=>!focus.includes(r));
    for(const r of focus)area.append(sourceAssessment(r,true));
    if(older.length)area.append(fold('Earlier source checks · '+older.length,...older.map(r=>sourceAssessment(r,true))));
    const rest=earlier.filter(e=>!assessments.some(r=>r.event===e.id));
    if(rest.length)area.append(fold('Earlier publisher reports · '+rest.length,...rest.map(reportRow)));
    return area;
  }
  const publicationIndex=/*publication-index*/null;
  // A layer is a filter over the company directory, never a source of ratings.
  let studies=null;
  const profile=t=>studies&&Object.hasOwn(studies.profiles,t)?studies.profiles[t]:null;
  // An exposure is a relationship. It cannot create a review or change a rating.
  const conflictHash='#companies?theme=GlobalConflict';
  const evidenceLinks={
    "star": "https://mod.gov.ua/en/news/starlink-and-starshield-speed-restored-in-ukraine",
    "lmc": "https://mod.gov.ua/en/news/ukraine-f-16-and-pac-3-talks-with-lockheed-martin",
    "pat": "https://www.rtx.com/news/news-center/2026/04/14/rtxs-raytheon-to-deliver-patriot-interceptors-to-ukraine",
    "lhc": "https://www.l3harris.com/newsroom/press-release/2023/12/l3harris-vampire-system-helps-us-navy-fill-ukraines-counter-uas-gap",
    "avc": "https://www.avinc.com/2024/04/12/switchblades-success-in-ukraine/",
    "tdc": "https://www.teledyne.com/en-us/news/Pages/teledyne-flir-to-supply-canadian-government-more-than-800-drones-worth-cad95-million-for-ukraine.aspx",
    "kt2": "https://www.kratosdefense.com/newsroom/airbus-u740-valkyrie-uncrewed-combat-aircraft-takes-off-for-first-european-test-flight",
    "rcc": "https://ir.redcatholdings.com/news-events/press-releases/detail/215/red-cat-announces-strategic-partnership-with-ukraines-spetstechnoexport-to-advance-multi-domain-uncrewed-systems-collaboration",
    "mda": "https://mda.space/article/mda-to-provide-satellite-imagery-for-international-efforts-ukraine",
    "iron": "https://www.rtx.com/news/news-center/2026/10/09/r2s-delivers-first-us-produced-tamir-interceptors",
    "iron2": "https://www.rtx.com/news/news-center/2025/11/21/r2s-receives-1-25-billion-tamir-production-contract-for-facility-in-camden-arka",
    "vsat": "https://www.gov.uk/government/news/russia-behind-cyber-attack-with-europe-wide-impact-an-hour-before-ukraine-invasion",
    "iso": "https://missilethreat.csis.org/defsys/iron-dome/",
    "irx": "https://www.airandspaceforces.com/3-americans-killed-operation-epic-fury-iran-us-b-2-bombers/",
    "b2issuer": "https://www.northropgrumman.com/what-we-do/aircraft/b-2-stealth-bomber",
    "bkuk": "https://blacksky.com/press-releases/blacksky-signs-gen-3-early-access-agreement-with-current-gen-2-customer-in-support-of-ukraine/",
    "planetReuters": "https://www.investing.com/news/world-news/satellite-firm-planet-labs-to-indefinitely-withhold-iran-war-images-4597571",
    "cflow2": "https://www.etfcentral.com/news/cybersecurity-etfs-ride-the-dark-side-of-the-ai-boom",
    "gur": "https://www.gartner.com/en/newsroom/press-releases/2026-08-26-gartner-forecasts-the-market-for-securing-ai-will-reach-almost-5-billion-in-2027",
    "deNato": "https://www.bundesregierung.de/breg-en/news/chancellor-welcomes-rutte-2462370",
    "chorus": "https://mda.space/article/mda-space-successfully-launches-satellites-for-mda-chorus-constellation",
    "bksySec": "https://www.sec.gov/Archives/edgar/data/1753539/000175353926000161/bksy-20260930.htm",
    "mdDeal": "https://mda.space/article/mda-space-secures-international-multi-year-contract-for-mda-chorus-data",
    "vspace": "https://investors.viasat.com/news-releases/news-release-details/viasat-selected-us-space-force-deliver-dual-band-satellite",
    "planetQ": "https://www.sec.gov/Archives/edgar/data/1836833/000119312526493236/pl-20261031.htm",
    "b2Delivery": "https://www.usaspending.gov/award/CONT_AWD_FA861626FB008_9700_FA861624DB001_9700",
    "danaProForma": "https://www.sec.gov/Archives/edgar/data/26780/000119312526482014/d192234dex993.htm",
    "rrxs": "https://www.thomsonlinear.com/downloads/screws/Precision_Screw_Assemblies_cten.pdf#page=146",
    "rrxm": "https://www.kollmorgen.com/en-us/products/motors/direct-drive/tbm2g-series-frameless",
    "hwt": "https://www.hiwin.tw/news_content.aspx?newsID=25598",
    "delta": "https://www.deltaww.com/en-US/landing/delta-logistics-solutions",
    "novs": "https://ati.novanta.com/product/varo-force-torque-sensor/",
    "novm": "https://novanta.com/robotics-automation/application/humanoid/",
    "mp": "https://mpmaterials.com/product/ndfeb-magnets",
    "mog": "https://www.moog.com/products/screws/planetary-roller-screws.html",
    "cw": "https://actuation.curtisswright.com/en-gb/products/integrated-motor-actuators/gsx-series-integrated-motor-actuator",
    "usar": "https://www.usare.com/operations/",
    "neo": "https://www.neomaterials.com/neo-performance-materials-reports-third-quarter-2026-results/",
    "cwpl": "https://actuation.curtisswright.com/sites/default/files/Industrial-Exlar/Exlar-Products/Exlar-Legacy-Product-Support/I-Series/27667_I-Series-Manual-Rev-V.pdf#page=5",
    "neoNd": "https://www.neomaterials.com/wp-content/uploads/2026/03/NPM-Q425-MDA.pdf#page=6",
    "usarQ": "https://www.sec.gov/Archives/edgar/data/1970622/000197062226000066/exhibit991-earningsrelease.htm",
    "iranNews": "https://apnews.com/article/3a8d6e7932bd765ac519cd7775c17223",
    "iranFlow": "https://www.iea.org/reports/oil-market-report-december-2026",
    "iranRoute": "https://www.ttnews.com/articles/gulf-oil-transfers-shifts",
    "iranStocks": "https://www.csis.org/analysis/munition-inventories-update-amid-renewed-war-risk",
    "iranMotor": "https://www.l3harris.com/newsroom/press-release/2026/09/l3harris-receives-pac-3-mse-propulsion-arsenal-of-freedom",
    "iranGulf": "https://www.rtx.com/who-we-are/global-presence/uae",
    "iranOrder": "https://www.sec.gov/Archives/edgar/data/936468/000162828026066780/ex991q32026.htm",
    "iranLaser": "https://www.army.mil/article/295045/army_awards_production_contract_for_enduring_high_energy_laser_system",
    "iranCost": "https://breakingdefense.com/2026/09/army-awards-first-ever-laser-production-contract-to-av-with-465m-value/",
    "iranAir": "https://www.sec.gov/Archives/edgar/data/6201/000000620126000065/aal-20260930.htm",
    "iranSea": "https://www.sec.gov/Archives/edgar/data/815097/000081509726000121/a20264qearningsrelease8-k.htm",
    "iranPrice": "https://www.sec.gov/Archives/edgar/data/1475260/000147526026000041/q32026managementsdiscussio.htm",
    "iranWafer": "https://investor.tsmc.com/english/encrypt/files/encrypt_file/reports/2026-04/3cef85204275f94fd111485cfdf4adb3c0263c45/TSMC%201Q26%20Transcript.pdf",
    "iranGrid": "https://focustaiwan.tw/business/202609180019",
    "iranNetwork": "https://www.investing.com/news/world-news/exclusiveus-has-for-years-asked-musk-to-alter-starlink-service-in-ukraine-middle-east-sources-say-4970529",
    "iranAccess": "https://apnews.com/article/9c153cf164959ddd99e4d0f0d4ebd544",
    "iranCF": "https://www.sec.gov/Archives/edgar/data/1324404/000132440426000025/cf-20260930.htm",
    "iranCME": "https://www.sec.gov/Archives/edgar/data/1156375/000115637526000068/cme-20260930.htm",
    "iranCF2": "https://www.sec.gov/Archives/edgar/data/1324404/000132440426000019/cf-20260630.htm",
    "iranCME2": "https://www.sec.gov/Archives/edgar/data/1156375/000115637526000047/cme-20260630.htm",
    "iranSafety": "https://www.ukmto.org/-/media/ukmto/products/20270102-ukmto_advisory_1-003_27.pdf?rev=71b4e0d574a64f0b9e7d06acbb3c5759#page=1",
    "iranFuel": "https://www.cna.com.tw/news/ahel/202612310250.aspx",
    "iranInventory": "https://www.moea.gov.tw/Mns/populace/news/News.aspx?kind=1&menu_id=40&news_id=124672",
    "iranFertilizer": "https://blogs.worldbank.org/en/opendata/fertilizer-prices-retreat-as-urea-supplies-recover--but-phosphat",
    "iranContracts": "https://www.cmegroup.com/media-room/press-releases/2026/12/02/cme-group-hits-recordnovemberadvof395millioncontractsup19yearove"
};
  const sourcesFor=rows=>sourceList(rows.map(([label,key])=>({label,url:evidenceLinks[key]})));
  // Match venue, SEC identifier, original study layer and any local symbol.
  const conflictCases={
    CF:['NYSE',1324404,'Individual'],CME:['NASDAQ',1156375,'Individual'],
    'CVE.TO':['TSX',1475260,'Individual','CVE'],'2330.TW':['TWSE',1046179,'Chips','2330'],
    'S.TO':['TSX',null,'Cuba','S'],IDT:['NYSE',1005731,'Cuba'],SEB:['AMEX',88121,'Cuba'],
    AAL:['NASDAQ',6201,'Cuba'],CCL:['NYSE',815097,'Cuba'],LMT:['NYSE',936468,'Cuba'],
    LHX:['NYSE',202058,'Cuba'],RTX:['NYSE',101829,'Cuba'],SPCX:['NASDAQ',1181412,'Models'],
    TDY:['NYSE',1094285,'Robotics'],AVAV:['NASDAQ',1368622,'Robotics'],
    RCAT:['NASDAQ',748268,'Robotics'],KTOS:['NASDAQ',1069258,'Robotics'],
    'MDA.TO':['TSX',1857047,'GlobalConflict','MDA'],BKSY:['NYSE',1753539,'GlobalConflict'],
    VSAT:['NASDAQ',797721,'GlobalConflict'],PL:['NYSE',1836833,'GlobalConflict'],NOC:['NYSE',1133421,'GlobalConflict']
  };
  const theaters={cuba:'US–Cuba',ukraine:'Russia–Ukraine',israel:'Israel–Gaza',iran:'US–Iran'};
  const focusChoices={all:'All links',iran:'US–Iran',cuba:'US–Cuba',ukraine:'Russia–Ukraine',middle:'Middle East',satellite:'Satellite',defense:'Defense'};
  const areaFor=(item,focus)=>focus==='all'||item.area===focus||item.sector===focus||
    (focus==='middle'&&['israel','iran'].includes(item.area));
  const linkToConflict=focus=>conflictHash+(focus&&focus!=='all'?'&focus='+focus:'');
  const selectedFocus=()=>Object.keys(focusChoices).find(k=>location.hash===linkToConflict(k))||'';
  const directoryHash=()=>selectedFocus()?conflictHash:location.hash;
  const association=(area,sector,type,description,refs,priority=2)=>({area,sector,type,description,refs,priority});
  const throughCuba=(type,detail,index,priority=2)=>association('cuba','civil',type,detail,index,priority);
  const defenseRead=association('cuba','defense','Indirect demand',
    'The US strike suggests a question about replenishment. No incremental order for Cuba is built into this case.',0,1);
  const conflictLedger={
    CF:[association('iran','civil','Fertilizer exports',
      'CF estimates that the Middle East supplies 35–40% of the urea traded worldwide. CF received $593 per ton of granular urea in Q2 and $423 in Q3. The World Bank expected 2027 urea prices to fall 16% before the renewed strikes. Check export arrivals and profit per ton after gas costs.',
      [['CF Industries · Q3 2026','iranCF'],['CF Industries · Q2 2026','iranCF2'],['World Bank · Dec 9, 2026','iranFertilizer']],3)],
    CME:[association('iran','civil','Demand for hedging',
      'CME earns fees as companies hedge swings in either direction. Daily WTI trading rose 32% from a year earlier in Q3, yet fell from 1.465 million contracts in Q2 to 1.338 million. In November overall volume grew 19% year over year and energy volume rose 1%. Check what each trade pays.',
      [['CME Group · Q3 2026','iranCME'],['CME Group · Q2 2026','iranCME2'],['CME Group · Nov volume','iranContracts']],3)],
    '2330.TW':[association('iran','civil','Power and materials',
      'TSMC flagged higher prices for some chemicals and gases in April. Multiple suppliers and safety stocks help. Taiwan held October electricity rates steady. Before the new strikes, supplier CPC expected enough oil and gas through Lunar New Year and kept January industrial gas prices flat. Check deliveries and factory margins.',
      [['TSMC · Apr 16, 2026','iranWafer'],['Taiwan electricity · Sep 18, 2026','iranGrid'],['CPC · Nov 24, 2026','iranInventory'],['CNA · Dec 31, 2026','iranFuel']],2)],
    'CVE.TO':[association('iran','civil','Crude prices',
      'When Gulf shipments fall, Canadian oil can fetch more. Cenovus also refines crude. A wider discount on heavy oil or weak returns from refining can erase the advantage. Check what it earns per barrel after transport.',
      [['Cenovus · Q3 2026','iranPrice'],['IEA · Dec 2026','iranFlow']],4)],
    IDT:[throughCuba('Existing service','Families overseas can pay for Cuban mobile credit. Check completed top-ups and service availability. IDT does not report Cuban sales separately.',0,4)],
    SEB:[throughCuba('Shipping route','Mariel appears in the port service guide. A route needs paying shippers, working refrigeration and a viable return trip.',1,4)],
    'S.TO':[throughCuba('Operating assets','The Moa mine and Cuban power operations face direct disruption. Look for funded restarts and collections before assuming that metal prices help shareholders.',0,4)],
    AAL:[throughCuba('Flight access','Restrictions can displace passenger flights. Follow tickets actually sold and the profit on replacement routes. Regional sales cover far more than Cuba.',1),
      association('iran','civil','Jet fuel costs',
      'American Airlines put the yearly cost of an extra cent per gallon at about $45 million at its forecast 2026 fuel use. Recheck volumes, hedges and fare increases before applying that figure to 2027.',
      [['American · Q3 2026','iranAir'],['Gulf shipping · Dec 2026','iranRoute']],4)],
    CCL:[throughCuba('Caribbean alternatives','Caribbean bookings can move between ports. Look at cancellations and net fares. Carnival’s regional capacity is much larger than any single itinerary.',0),
      association('iran','civil','Marine fuel costs',
      'Carnival estimates that a 10% rise in fuel cost per tonne, excluding emissions allowances, would cut 2027 adjusted net income by $206 million if other assumptions hold. Higher fares could absorb some of the cost.',
      [['Carnival · Dec 2026','iranSea'],['Gulf shipping · Dec 2026','iranRoute']],4)],
    SPCX:[association('ukraine','satellite','Service in use',
      'Ukraine’s defense ministry reported Starlink and Starshield service speeds recovering. That confirms reliance on the network. The value to SpaceX depends on who pays for uninterrupted service and on what terms.',
      [['Ukraine MoD · Oct 24, 2026','star']],4),
      association('iran','satellite','Internet access',
      'Reuters reported US requests for Starlink access in Iran. Some users got free service in January 2026. A surge in use may cost SpaceX money unless a government or subscriber pays. Check who funds service and equipment.',
      [['Reuters · Oct 2026','iranNetwork'],['AP · Jan 2026','iranAccess']],2)],
    LMT:[association('ukraine','defense','Customer confirmation',
      'Ukraine confirmed use of F-16 aircraft, HIMARS and PAC-3 missiles. Talks about future supply leave quantities open. Watch funded deliveries, repair work and customer advances.',
      [['Ukraine MoD · Oct 21, 2026','lmc']],4),defenseRead,
      association('iran','defense','Interceptor orders',
      'Missile use can create a need for replacements. Lockheed Martin already counted $52.5 billion for PAC-3 interceptors in its September backlog. Watch for additional funded orders and cash from deliveries. Counting the same award again would overstate demand.',
      [['Lockheed Martin · Q3 2026','iranOrder'],['CSIS inventory estimates · Nov 2026','iranStocks']],3)],
    RTX:[association('ukraine','defense','Signed supply contract',
      'Raytheon announced a $3.7 billion Patriot GEM-T interceptor contract for Ukraine. Profit depends on delivery dates and manufacturing costs. The headline covers the whole contract.',
      [['RTX · Apr 14, 2026','pat']],5),
      association('israel','defense','Replenishment',
      'Israel has used Iron Dome against rockets from Gaza. The Raytheon–Rafael venture secured a Tamir supply contract for Israel and began US deliveries. The venture serves several threats. Individual shipments cannot be traced to one front.',
      [['CSIS · Jul 2021','iso'],['Contract · Nov 2025','iron2'],['First US production · Oct 2026','iron']],4),defenseRead,
      association('iran','defense','Gulf air defense',
      'RTX maintains and upgrades Patriot systems in the United Arab Emirates. More use could bring more service work. Look for funded parts and repair orders before assuming a profit increase from the latest attacks.',
      [['RTX · UAE business','iranGulf'],['CSIS inventory estimates · Nov 2026','iranStocks']],3)],
    LHX:[association('ukraine','defense','Counter-drone deliveries',
      'L3Harris reported VAMPIRE systems in Ukrainian use. The evidence is historical. Check for funded replacements, deliveries and payment terms before projecting another order.',
      [['L3Harris · Dec 11, 2023','lhc']],3),defenseRead,
      association('iran','defense','Rocket motors',
      'L3Harris supplies the motors for Lockheed Martin’s PAC-3 interceptor. Its seven-year, $4.7 billion award still had open terms when announced in September. The two companies share one supply chain. Look for better terms or additional paid volume.',
      [['L3Harris · Sep 8, 2026','iranMotor'],['CSIS inventory estimates · Nov 2026','iranStocks']],3)],
    AVAV:[association('ukraine','defense','Manufacturer report',
      'AeroVironment reported Switchblade use in Ukraine. Future demand depends on system performance, funded reorders and the cost of manufacturing at scale.',
      [['AeroVironment · Apr 12, 2024','avc']],3),
      association('iran','defense','Counter-drone costs',
      'Frequent drone attacks make cheaper defenses more attractive. The US Army agreed to produce a laser system with AeroVironment in September. Its use against Iran is unconfirmed. Watch for field acceptance and paid repeat orders.',
      [['US Army · Sep 2026','iranLaser'],['Breaking Defense · Sep 2026','iranCost']],1)],
    TDY:[association('ukraine','defense','Drones and sensors',
      'Teledyne described Black Hornet use in Ukraine and Canada’s SkyRanger program. Look for follow-on sensor and service sales. Donations do not establish recurring orders.',
      [['Teledyne FLIR · Feb 20, 2024','tdc']],3)],
    RCAT:[association('ukraine','defense','Cooperation agreement',
      'Red Cat signed a memorandum with Ukraine’s Spetstechnoexport. This agreement establishes cooperation. Check for an awarded quantity, accepted units and a payment schedule.',
      [['Red Cat · Mar 30, 2026','rcc']],2)],
    KTOS:[association('ukraine','defense','Indirect · Germany',
      'Germany links its push to strengthen European defense to Russia’s invasion. Kratos and Airbus flew a Valkyrie test aircraft in Europe. That links the case to German procurement, with no inference of Ukrainian deployment.',
      [['Flight · Oct 12, 2026','kt2'],['German government · Nov 23, 2026','deNato']],1)],
    'MDA.TO':[association('ukraine','satellite','Radar imagery',
      'Canada authorized radar imaging for Ukraine in 2022. MDA launched two CHORUS satellites in December. A separate multiyear data contract is with an unnamed customer in India. Watch for commercial service in 2027 and further signed contracts.',
      [['Ukraine authorization · Mar 2022','mda'],['Launch · Dec 4, 2026','chorus'],['Indian customer · Dec 17','mdDeal']])],
    BKSY:[association('ukraine','satellite','Contract renewal',
      'A customer supporting Ukraine renewed monitoring service and added higher resolution images. The buyer’s name and contract value are undisclosed. Watch for another renewal and check whether service revenue grows faster than satellite costs.',
      [['Ukraine renewal · Jul 2025','bkuk'],['September 2026 filing','bksySec']])],
    VSAT:[association('ukraine','satellite','Network disruption',
      'The UK attributed a 2022 attack on Viasat’s network to Russia. The US Space Force separately ordered a protected communications satellite. Check delivery costs and follow-on orders. The disruption itself can raise costs for the operator.',
      [['UK government · May 2022','vsat'],['US Space Force order · Jun 2026','vspace']])],
    PL:[association('iran','satellite','Access restrictions',
      'Reuters reported that Planet withheld Iran imagery in April at US request. Across the business, existing customers reached 115% of starting contract value by October. Check if renewals hold when access is restricted.',
      [['Reuters · Apr 4, 2026','planetReuters'],['Planet · quarter to Oct 2026','planetQ']])],
    NOC:[association('iran','defense','Fleet support',
      'The US used B-2 bombers against Iran in March 2026. A separate September Air Force order covers upgrades and support. By Dec 9 it had $16.1 million committed against $325.6 million in contract value. Track further funding. The award identifies no link to that mission.',
      [['Air & Space Forces · Mar 1, 2026','irx'],['Northrop · B-2 program','b2issuer'],['US spending · Sep 2026 order','b2Delivery']])]
  };
  function exposures(t){
    const r=profile(t);
    if(!Object.hasOwn(conflictCases,t)||r?.ticker!==t)return [];
    const [venue,cik,layer,symbol=t]=conflictCases[t];
    if(r.venue!==venue||r.symbol!==symbol||(r.cik??null)!==cik||r.layer!==layer||
       (t!=='S.TO'&&r.readingVerified!==true))return [];
    return conflictLedger[t]||[];
  }
  function exposureText(item){
    return theaters[item.area]+' · '+item.type;
  }
  function exposureSources(t,item){
    if(Array.isArray(item.refs))return sourcesFor(item.refs);
    const source=profile(t)?.sources?.[item.refs];
    return source?sourceList([source]):box('');
  }
  function exposureDetail(t){
    const rows=exposures(t);
    if(!rows.length)return null;
    const items=rows.map(item=>box('exposure-line',link(exposureText(item),linkToConflict(item.area==='israel'?'middle':item.area)),
      p(item.description),exposureSources(t,item)));
    const detail=fold('Global Conflict · '+rows.map(x=>theaters[x.area]).join(' / '),...items);
    detail.className='exposure-detail';
    return detail;
  }
  function iranBrief(key){
    if(key!=='iran'){
      return box('iran-jump',label('Jan 2, 2027'),link('US–Iran · Follow the oil, fuel and defense effects →',linkToConflict('iran')));
    }
    const paths=box('iran-paths',
      block('Cargoes recover','If more oil reaches buyers and insurance costs fall, fuel pressure should ease. Recheck airline fares and cruise bookings before expecting profits to recover.'),
      block('Delays persist','If deliveries hold up but freight stays costly, compare jet fuel and diesel prices with crude. A refinery and an airline can experience the same shock very differently.'),
      block('Supply falls','If fewer barrels arrive for two weeks and inventories fall, revisit fuel costs, Taiwan power bills and the cost of borrowing. Check actual order funding before raising defense sales.'));
    const details=fold('Three paths and what to check',
      p('In November, the IEA measured 11.8 million barrels a day through Hormuz and 6 million on routes around it. Both were already in use. Tankers changed transfer locations in December. On January 2, UK Maritime Trade Operations warned that interference could disrupt vessel tracking. Missing signals alone cannot establish a drop in deliveries.'),
      paths,
      p('First check · Jan 4–8. Compare delivered volumes, war insurance, freight and fuel prices with the week before the strikes. Revisit the assessment if conditions change.','small soft'),
      sourcesFor([['AP · renewed strikes','iranNews'],['IEA · November flows','iranFlow'],['Bloomberg · December shipping','iranRoute'],['UKMTO · Jan 2 advisory','iranSafety'],['CSIS · interceptor supply','iranStocks']]));
    return box('iran-brief',label('Scout scenario · Jan 2, 2027'),
      el('h2','','How much oil still reaches buyers?'),
      p('The US and Israel renewed strikes on Iran. Iran responded with missiles. Over the next one to four weeks, we expect intermittent delays and higher shipping costs as carriers adapt. A sustained halt through the Strait of Hormuz remains a risk.'),
      details);
  }
  function conflictPanel(tickers,oldBrief){
    const summary=box('conflict-panel');
    const controls=box('focus-choices');
    controls.setAttribute('role','group');
    controls.setAttribute('aria-label','Filter by conflict or industry');
    for(const [key,name] of Object.entries(focusChoices)){
      const a=link(name,linkToConflict(key),'conflict-choice');
      controls.append(a);
    }
    const guide=box('conflict-guide');
    summary.append(controls,guide);
    const mount=key=>{
      if(!key){summary.hidden=true;return;}
      summary.hidden=false;
      for(const item of controls.children){
        if(item.getAttribute('href')===linkToConflict(key))item.setAttribute('aria-current','true');
        else item.removeAttribute('aria-current');
      }
      if(guide.dataset.focus===key)return;
      guide.dataset.focus=key;
      guide.replaceChildren();
      if(key==='cuba')guide.append(oldBrief);
      else if(key==='all')guide.append(fold('US–Cuba · trade, travel and supply',oldBrief));
      const rowsWithContext=tickers.filter(t=>exposures(t).some(item=>areaFor(item,key)));
      const articles=box('connection-list');
      for(const t of rowsWithContext){
        for(const item of exposures(t).filter(v=>areaFor(v,key))){
          articles.append(box('exposure-line',link(t+' · '+exposureText(item),'#review-'+t),p(item.description),
            exposureSources(t,item)));
        }
      }
      if(articles.childElementCount){
        const areas=[...new Set(rowsWithContext.flatMap(t=>exposures(t).filter(v=>areaFor(v,key)).map(v=>theaters[v.area])))];
        const note=fold('Evidence for reviewed companies'+(key==='all'?'':' · '+areas.join(' / ')),articles);
        guide.prepend(note);
        if(['iran','all','middle'].includes(key)&&rowsWithContext.some(t=>exposures(t).some(v=>v.area==='iran'))){
          guide.prepend(iranBrief(key));
        }
      }
    };
    return {summary,mount};
  }


  const companyThemes=[
    {layer:'GlobalConflict',title:'Global Conflict',hash:conflictHash,
      note:'An event can raise costs or create demand. Check who pays, how much and when. Each rating covers the whole business.'},
    {layer:'Citrini',title:'Citrini themes',hash:'#companies?theme=Citrini',short:'Citrini',
      note:'Scout independently reviewed companies linked to themes associated with Citrini. All ratings and targets are Scout’s own.'},
    {layer:'Robotics',title:'Robotics & drones',hash:'#companies?theme=Robotics',
      note:'Start with finished systems, then follow the components that move, power and guide them. Each rating covers the whole company.'}
  ];
  // Material and product links never confer a stock call or name a buyer.
  const componentListings={
    "RRX":["NYSE", "RRX", 82811, "Robotics"],
    "2049.TW":["TWSE", "2049", null, "Robotics"],
    "2308.TW":["TWSE", "2308", null, "Infrastructure"],
    "NOVT":["NASDAQ", "NOVT", 1076930, "Robotics"],
    "MP":["NYSE", "MP", 1801368, "Robotics"],
    "CW":["NYSE", "CW", 26324, "Robotics"],
    "USAR":["NASDAQ", "USAR", 1970622, "Robotics"],
    "MOG.A":["NYSE", "MOG.A", 67887, "Robotics"],
    "NEO.TO":["TSX", "NEO", null, "Robotics"]
  };
  const robotParts=[
    ['Planetary roller screw','Converts rotation into a straight push. A leg can use it to carry a load.','linear actuation planetary roller screws linear motion',[
      ['2049.TW','Robot demonstration','HIWIN built planetary roller screws into its own humanoid. Check whether other builders place repeat orders.','hwt'],
      ['RRX','Catalog product','Regal’s Thomson business sells the NRS planetary roller screw. Check whether robot builders choose it over a ball screw or a rotary joint.','rrxs'],
      ['MOG.A','Catalog product','Moog makes planetary roller screws for demanding applications. A lower-cost robot design may use a different mechanism.','mog'],
      ['CW','Related design','Exlar documented a planetary screw in its older I Series. The GSX uses an inverted roller screw. Count these as industrial experience.','cwpl','cw']
    ]],
    ['Frameless torque motor','Turns a joint without a separate motor housing. Building the motor into the joint saves space.','frameless torque motors frameless motors rotor stator robot joints',[
      ['NOVT','Humanoid product','Novanta offers the Omni+ motor for humanoid joints. Look for repeat production orders, then check how much profit each motor adds.','novm'],
      ['RRX','Catalog product','Regal’s Kollmorgen business offers TBM2G motors for compact joints. A design win still needs production volume.','rrxm'],
      ['2308.TW','Related supplier · AI','Delta offers a frameless torque motor for automation. Its main Scout coverage remains AI infrastructure.','delta']
    ]],
    ['Harmonic reducer','This compact gear slows a fast motor and increases turning force, helping a joint move precisely.','harmonic reducers strain wave gears strain-wave gearing gearbox',[
      ['2049.TW','Robot demonstration','HIWIN integrated harmonic reducers into its own humanoid. Look for sales to other robot builders and the profit on each unit.','hwt']
    ]],
    ['Six-axis force sensor','Measures pushes and twists in three directions each. A hand can use that feedback to adjust its grip.','six axis force sensor six-axis force sensors six-axis force torque sensing force-torque sensors 6 axis 6-axis',[
      ['NOVT','Catalog product','ATI’s Varo measures force and torque on six axes. Check whether builders pay for a separate sensor or use motor signals to estimate loads.','novs']
    ]],
    ['Neodymium magnet','A motor can deliver the same turning force in less space. Different designs use different amounts of magnet material.','ndfeb neodymium magnets rare earth magnets magnetic materials',[
      ['MP','Magnet manufacturer','MP Materials makes neodymium-iron-boron magnets. Track shipments customers accept and the cost of producing each tonne.','mp'],
      ['USAR','Magnet facility','Stillwater sold sintered magnet blocks in the third quarter of 2026. Watch for repeat orders for finished magnets.','usar','usarQ'],
      ['NEO.TO','Automotive shipments','Neo shipped sintered magnets to an electric vehicle motor customer. A robotics customer would require separate evidence.','neo','neoNd']
    ]]
  ];
  function componentListing(t){
    const r=profile(t);
    if(!Object.hasOwn(componentListings,t)||!r||r.ticker!==t||r.readingVerified!==true)return false;
    const [venue,symbol,cik,layer]=componentListings[t];
    return r.venue===venue&&r.symbol===symbol&&(r.cik??null)===cik&&r.layer===layer;
  }
  function partTerms(t){
    if(!componentListing(t))return '';
    return robotParts.filter(row=>row[3].some(a=>a[0]===t)).map(
      ([part,,terms])=>['humanoid robots',part,terms].join(' ')).join(' ');
  }
  function robotPartMap(t=null){
    if(t&&!componentListing(t))return null;
    const rows=[];
    for(const [part,description,,firms] of robotParts){
      const group=box('part-makers');
      for(const [ticker,what,meaning,source,extra] of firms){
        if((t&&t!==ticker)||!componentListing(ticker))continue;
        const line=box('part-evidence');
        if(!t){
          const current=conditionalRating(ticker,'current'),call=current||validCall(ticker,'current');
          const name=link(profile(ticker).name,'#review-'+ticker);
          const symbol=el('span','part-symbol',ticker);
          const state=el('span','part-state',call?(current?'Conditional ':'')+call.rating:'Unrated');
          if(call)state.classList.add('is-'+call.rating.toLowerCase());
          name.append(symbol,state);
          if(call){
            const day=call.asOf||call.as_of;
            const date=el('time','small soft',showDate(day));
            date.dateTime=day;
            name.append(date);
          }
          line.append(name);
        }
        const proof=link(what,evidenceLinks[source]);
        const refs=box('part-refs',proof);
        proof.setAttribute('aria-label',ticker+' · '+part+' · '+what+' source');
        if(extra)refs.append(link(ticker==='CW'?'GSX product':ticker==='NEO.TO'?'Magnet materials':ticker==='USAR'?'Q3 sales':'Motor range',evidenceLinks[extra]));
        line.append(refs);
        group.append(box('part-supplier',line,p(meaning)));
      }
      if(group.childElementCount)rows.push(box('part-group',box('part-function',heading(part,3),p(description)),group));
    }
    if(!rows.length)return null;
    const map=fold(t?'Where the business fits in a humanoid robot':'Inside a humanoid robot · Parts and suppliers',
      p('Each rating covers the whole company. A demonstration or product listing cannot tell us who won a production order, how many parts a robot uses or what the supplier earns.'),
      ...rows);
    map.className='part-map';
    return map;
  }

  // The first part of each Robotics role identifies its step in the chain.
  const supplyChain=['Drones','Robots','Motion','Power','Materials','Vision','Sensors','Compute','Platforms'];
  function supplyOrder(t){
    const n=supplyChain.indexOf(assignment(t)?.focus||profile(t)?.role?.split(' · ')[0]);
    return n<0?supplyChain.length:n;
  }
  function chainGuide(names){
    const companies=names.filter(t=>companyTheme(t)?.layer==='Robotics');
    if(!companies.length)return null;
    const steps=[
      ['Finished systems',['Drones','Robots'],'Who actually pays? Look for funded orders, accepted installations and repeat purchases. Treat a contract ceiling as a limit on possible sales.'],
      ['Motion and power',['Motion','Power','Materials'],'Motors and screws move the machine. Magnets help drive the motors. Batteries power mobile equipment. Check whether orders cover factory costs and warranty claims.'],
      ['Vision and sensing',['Vision','Sensors'],'Cameras inspect work, thermal sensors detect heat and lidar measures distance. Separate repeat shipments from trials. Check whether lower unit prices absorb the volume gains.'],
      ['Onboard computing',['Compute'],'Processors turn sensor data into decisions on the device. Engineering fees can arrive well before production. Check whether the design leads to recurring chip sales.'],
      ['Delivery platforms',['Platforms'],'A delivery service can match a customer with a robot. Compare the cost per trip with a human courier and check how long each robot sits idle.']
    ];
    const guide=fold('Explore the supply chain',
      p('These links group companies by what they sell. A shared application alone does not establish a customer relationship.'),
      box('cols',...steps.map(([name,roles,why])=>{
        const tickers=companies.filter(t=>roles.includes(supplyChain[supplyOrder(t)]));
        if(!tickers.length)return null;
        const item=block(name,why);
        item.append(list(...tickers.sort().map(t=>{
          const open=link(t,'#review-'+t);
          open.title=profile(t).name+' · '+profile(t).role;
          open.setAttribute('aria-label',t+' · '+open.title);
          return open;
        })));
        return item;
      }).filter(Boolean)));
    guide.className='chain-guide';
    return guide;
  }
  // Display links only. A study keeps its original cohort, evidence, rating and dates.
  // Require the verified security, including its exchange and SEC identifier where available.
  const themeMap={
    '2454.TW':{venue:'TWSE',symbol:'2454',theme:'AI',layer:'Chips',focus:'Custom silicon',
      why:'MediaTek supplies custom AI accelerators alongside its mobile chips. Look for repeat shipments and cash collected from data center customers.',
      source:['MediaTek call', 'https://www.mediatek.com/hubfs/MediaTek-Assets/Pdfs/Quarterly%20Earnings%20Release/2026/Quarterly%20Earnings%20Release-2026Q3/Transcript.pdf#page=2']},
    LSCC:{venue:'NASDAQ',symbol:'LSCC',cik:855658,theme:'AI',layer:'Chips',focus:'Server control',
      why:'Lattice sells programmable chips and firmware that manage servers. Its opportunity depends on how many control chips each system uses.',
      source:['Lattice server chips', 'https://www.latticesemi.com/Solutions/Data-Center-Solutions']},
    SNDK:{venue:'NASDAQ',symbol:'SNDK',cik:2023554,theme:'AI',layer:'Chips',focus:'NAND flash storage',
      why:'Sandisk sells flash memory and drives to data centers. These products also serve other workloads, so AI explains only part of demand.',
      source:['Sandisk, p. 7', 'https://investor.sandisk.com/static-files/4ca97b6e-7da4-4d52-b4ac-0e80f462716f#page=7']},
    ANET:{venue:'NYSE',symbol:'ANET',cik:1596532,theme:'AI',layer:'Infrastructure',focus:'Cluster networking',
      why:'Arista switches move data between the servers that train AI models. Network upgrades can follow each new cluster of processors.',
      source:['Arista switches', 'https://www.arista.com/company/news/press-release/24102-pr-20260609']},
    CRDO:{venue:'NASDAQ',symbol:'CRDO',cik:1807794,theme:'AI',layer:'Infrastructure',focus:'High-speed cables',
      why:'Credo supplies high-speed connections between processors and switches. Its work with TensorWave ties those products to a specific AI cluster.',
      source:['TensorWave project', 'https://investors.credosemi.com/news-events/news/news-details/2026/TensorWave-Partners-with-Credo-to-Power-Next-Generation-AMD-Based-AI-Clusters/']},
    VRT:{venue:'NYSE',symbol:'VRT',cik:1674101,theme:'AI',layer:'Infrastructure',focus:'Power conversion and distribution',
      why:'Vertiv powers and cools data centers. It can supply both solid-state transformers and equipment that works with an existing power room.',
      source:['Vertiv’s three designs', 'https://www.vertiv.com/en-us/about/news-and-events/corporate-news/2026/vertiv-advances-800-vdc-power-architectures-to-support-growing-ai-data-center-demands/']},
    ADBE:{venue:'NASDAQ',symbol:'ADBE',cik:796343,theme:'AI',layer:'Applications',focus:'Creative software',
      why:'Adobe sells AI tools to creative teams. Watch whether customers pay for those tools and renew their subscriptions.',
      source:['Adobe results', 'https://www.sec.gov/Archives/edgar/data/796343/000079634326000177/adbeex991q426.htm']},
    FFIV:{venue:'NASDAQ',symbol:'FFIV',cik:1048695,theme:'Cybersecurity',focus:'Application and API protection',
      why:'F5 protects websites and the interfaces that let applications exchange data. Customers also pay F5 to manage traffic and support those systems.',
      source:['F5 protection', 'https://www.f5.com/solutions/web-app-and-api-protection']},
    UMC:{venue:'NYSE',symbol:'UMC',cik:1033767,theme:'AI',layer:'Chips',secondary:true,focus:'Chip packaging',
      why:'UMC and Silicon Box demonstrated a way to package AI chips. Until production scales up, wafer prices and factory use matter more to UMC.',
      source:['UMC and Silicon Box', 'https://www.umc.com/en/News/press_release/Content/technology_related/20261216']},
    SILC:{venue:'NASDAQ',symbol:'SILC',cik:916793,theme:'AI',layer:'Infrastructure',secondary:true,focus:'Inference hardware',
      why:'Silicom received an initial production order for hardware that runs AI models. Check whether repeat orders lead to profitable shipments.',
      source:['Silicom order', 'https://www.sec.gov/Archives/edgar/data/916793/000117891326003662/exhibit_99-1.htm']},
    ADTN:{venue:'NASDAQ',symbol:'ADTN',cik:926282,theme:'AI',layer:'Infrastructure',secondary:true,focus:'Fiber networks',
      why:'ADTRAN connects large data centers. Those links also carry other traffic, and telecom networks still drive much of the business.',
      source:['ADTRAN filing', 'https://www.sec.gov/Archives/edgar/data/926282/000119312526444397/adtn-ex99_2.htm']},
    QMCO:{venue:'NASDAQ',symbol:'QMCO',cik:709283,theme:'AI',layer:'Infrastructure',secondary:true,focus:'Archive storage',
      why:'Quantum reported a large tape storage order from a cloud provider. The share of that order tied to AI remains unclear.',
      source:['Quantum results', 'https://investors.quantum.com/financial-information/sec-filings/content/0001628280-26-072188/fy27q2ex991pressrelease.htm']},
    TEM:{venue:'NASDAQ',symbol:'TEM',cik:1717115,theme:'AI',layer:'Applications',secondary:true,focus:'Clinical software',
      why:'Tempus sells data and applications to healthcare customers alongside diagnostic tests. The reported software and data sales include products beyond AI.',
      source:['Tempus results', 'https://investors.tempus.com/news/news-details/2026/Tempus-Reports-Third-Quarter-2026-Results/default.aspx']},
    MA:{venue:'NYSE',symbol:'MA',cik:1141391,theme:'Cybersecurity',secondary:true,focus:'Threat intelligence',
      why:'Mastercard sells threat intelligence through Recorded Future. Card spending and payment services still drive the wider business.',
      source:['Recorded Future', 'https://www.mastercard.com/us/en/business/cybersecurity-fraud-prevention/cybersecurity/recorded-future.html']},
    SONY:{venue:'NYSE',symbol:'SONY',cik:313838,theme:'Robotics',secondary:true,focus:'Vision',
      why:'Sony markets its IMX900 image sensor for robotic picking and mobile robots. The business also depends on games, music and other sensor markets.',
      source:['Sony IMX900', 'https://www.sony-semicon.com/en/products/is/industry/gs/imx900.html']},
    UBER:{venue:'NYSE',symbol:'UBER',cik:1543151,theme:'Robotics',secondary:true,focus:'Platforms',
      why:'Uber Eats dispatches delivery robots in selected cities. Uber provides the marketplace. Check how often each robot works and how much a delivery costs.',
      source:['Uber Eats deliveries', 'https://www.uber.com/us/en/blog/robot-deliveries-a-new-way-to-keep-your-orders-moving/']}
  };
  const individual=t=>profile(t)?.layer==='Individual';
  function assignment(t){
    if(!individual(t)||!Object.hasOwn(themeMap,t))return null;
    const r=profile(t),item=themeMap[t];
    if(r.readingVerified!==true||r.ticker!==t||r.venue!==item.venue||
       r.symbol!==item.symbol||r.cik!==item.cik)return null;
    if(item.layer&&!studies.layers.some(a=>a.layer===item.layer))return null;
    return item;
  }
  const companyTheme=t=>companyThemes.find(item=>(profile(t)?.layer==='Cuba'?'GlobalConflict':
    assignment(t)?.theme||profile(t)?.layer)===item.layer);
  function aiLayer(t){
    if(individual(t))return assignment(t)?.layer||'';
    const key=profile(t)?.layer;
    return key&&!companyTheme(t)&&studies.layers.some(item=>item.layer===key)?key:'';
  }
  const inAI=t=>!!aiLayer(t);
  const powerNames=['2308.TW','ETN','VRT','GEV','TSLA','ENPH','WOLF','NVTS','HPS.A.TO'];
  const hasPowerGuide=()=>!!assignment('VRT');
  const powerLink=()=>link('Solid-state transformers and AI power →','#ai-power','outlook-start');
  const quickCategories=[
    {layer:'AI',title:'AI',hash:'#companies?theme=AI'},
    {layer:'Cybersecurity',title:'Cybersecurity',hash:'#companies?theme=Cybersecurity'},
    ...companyThemes
  ];
  const inCybersecurity=t=>individual(t)?assignment(t)?.theme==='Cybersecurity':data?.universe?.[t]?.theme==='Cybersecurity';
  const matchesCategory=(t,item)=>item.layer==='AI'?inAI(t):
    item.layer==='Cybersecurity'?inCybersecurity(t):item.layer==='GlobalConflict'?
    exposures(t).length>0:companyTheme(t)?.layer===item.layer;
  function groupLabel(t){
    const item=assignment(t);
    if(!item)return companyTheme(t)?.layer==='GlobalConflict'?'Global Conflict':(inAI(t)?'AI · ':'')+profile(t).layer;
    const title=item.layer?'AI · '+item.layer:companyTheme(t)?.title||item.theme;
    return (item.secondary?'Individual · Secondary · ':'')+title;
  }
  const studyFor=t=>latest.has(t)||desk?.ideas?.[t]?null:profile(t);
  const candidate=t=>studyFor(t)?.stage==='candidate';
  const studyDate=study=>study.asOf||studies.asOf;
  const holds=new Map([
    ['publication',['Research only','This study covers the business. No rating or valuation has been published.']],
    ['documents',['Check documents','The independent document check is incomplete.']],
    ['shares',['Check shares','The fully diluted share count needs verification before a per-share estimate is possible.']],
    ['history',['Check periods','Both annual comparison periods need support from the filed statements.']],
    ['price',['Check close','The closing price for this listing and trading session needs independent verification.']],
    ['valuation',['Check valuation','The valuation still needs independent verification.']],
    ['thesis',['Check assumptions','The review needs to separate the existing business from assumptions about future demand.']],
    ['evidence',['Check evidence','The evidence needed for a rating is incomplete.']]
  ]);
  const businessOnly=study=>study?.stage==='pending'&&study.blocker==='publication'&&
    study.readingVerified===true&&!study.conditionalRating;
  function studyHold(study){
    if(study.stage==='candidate')return ['Research lead',study.holdReason||'This company is a lead for further research.'];
    const cause=study.blocker||(study.gap==='dilution'?'shares':study.readingVerified===false?'documents':'evidence');
    const [title,reason]=holds.get(cause)||holds.get('evidence');
    return [title,study.holdReason||(!study.blocker&&study.gap&&cause==='evidence'?
      'The review still needs evidence on '+study.gap+'.':reason)];
  }
  const sourceList=sources=>box('ai-sources',...sources.map(s=>link(s.label+' ↗',s.url,'small')));
  const hasProse=(row,keys)=>keys.every(k=>typeof row?.[k]==='string'&&row[k].trim());
  function studyContext(t,openTest=null){
    const row=profile(t),{scenario,periodReview,workingCase}=row;
    const proof=block(row.readingVerified===true?'Evidence':'What the sources say',row.proof);
    const next=block('Next test',row.test);
    if(openTest){
      proof.append(testLine(openTest,'evidence',null,businessOnly(row)),testLine(openTest,'expectation'));
      next.append(testLine(openTest,'signal'),testLine(openTest,'limit'),testLine(openTest,'payoff',null,businessOnly(row)));
    }
    const context=box('block',list(label(groupLabel(t)),small(row.role+' · As of '+showDate(studyDate(row)))),
      box('cols',proof,next),sourceList(row.sources));
    const item=assignment(t);
    if(item){
      const [title,url]=item.source;
      const connection=box('theme-explanation',label((item.secondary?'Secondary':'Primary')+' link · '+item.focus),
        p(item.why),link(title+' ↗',url,'small'));
      context.firstElementChild.after(connection);
    }
    if(hasProse(periodReview,['heading','detail'])){
      context.append(note(periodReview.heading,periodReview.detail));
    }
    if(hasProse(workingCase,['assumption','effect'])){
      context.append(divider(),list(heading('Working assumption',3),tag('Illustrative only','muted')),
        box('cols',block('Assumption',workingCase.assumption),block('Effect',workingCase.effect)),
        p('This example shows how one assumption affects the estimate. It cannot establish a rating on its own.','block small soft'));
    }
    if(hasProse(scenario,['base','upside','downside','question'])){
      const forecast=conditionalRating(t)?.valuation, event=row.layer==='Cuba';
      context.append(divider(),heading(event?'How Cuba could affect this company':forecast?'What moves current earnings':'How the business could develop',3),
        note(event?'Likely operating case':forecast?'Reported baseline':'Base case · existing business',scenario.base),
        box('cols',block(forecast?'What could help':'Upside',scenario.upside),block(forecast?'What could hurt':'Downside',scenario.downside)),
        note(event?'What would be a surprise?':'Open question',scenario.question));
    }
    return context;
  }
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
      const subject=publicationIndex.subjects?.[item.id];
      rows.push({...item,title,kind,publisher,subject,tickers:names});
    }
    return rows.sort((a,b)=>b.published.localeCompare(a.published));
  }
  // The operating archive also includes the previous interim. A forecast
  // uses the specific annual and latest interim approved for its own listing.
  const regionalReports={
    "NEO.TO": {
      "annual": "https://www.neomaterials.com/wp-content/uploads/2026/03/NPM-2025YE-FS.pdf",
      "quarter_latest": "https://www.neomaterials.com/wp-content/uploads/2026/11/Q326-FS-11-09-vF.pdf",
      "quarter_previous": "https://www.neomaterials.com/wp-content/uploads/2026/08/NPM-Q226-MDA-Final.pdf"
    },
    "2308.TW": {
      "annual": "https://filecenter.deltaww.com/ir/download/financial_report/Q4%202025_chi_%20Consolidated%20Financial%20Report.pdf",
      "quarter_latest": "https://filecenter.deltaww.com/ir/download/financial_report/Q32026_chi_Consolidated%20Financial%20Report.pdf",
      "quarter_previous": "https://filecenter.deltaww.com/ir/download/financial_report/Q22026_chi_Consolidated%20Financial%20Report.pdf"
    },
    "HPS.A.TO": {
      "annual": "https://www.hammondpowersolutions.com/-/media/Project/HPS/shared/Investor-Relations/2025-Annual-Report-and-Q4-2024-PR/2025-HPS-Annual-Report-031926-FP.pdf",
      "quarter_latest": "https://americas.hammondpowersolutions.com/-/media/Project/HPS/shared/Investor-Relations/2026-YEAR-ITEMS/HPS-Q3-2026-Report.pdf",
      "quarter_previous": "https://americas.hammondpowersolutions.com/-/media/Project/HPS/shared/Investor-Relations/2026-YEAR-ITEMS/Q2-2026/2026-HPS-Q2-Report_FINAL.pdf"
    },
    "2049.TW": {
      "annual": "https://www.hiwin.tw/uploadfiles/file/finance_report/202504_2049_A02_cht.pdf",
      "quarter_latest": "https://www.hiwin.tw/uploadfiles/file/finance_report/202603_2049_A02_cht.pdf",
      "quarter_previous": "https://www.hiwin.tw/uploadfiles/file/finance_report/202602_2049_A02_cht.pdf"
    },
    "2454.TW": {
      "annual": "https://www.mediatek.com/hubfs/MediaTek%20Assets/Pdfs/Financial%20Reports/2025/%E7%AC%AC4%E5%AD%A3%20%E5%90%88%E4%BD%B5%E8%B2%A1%E5%8B%99%E5%A0%B1%E5%91%8A.pdf",
      "quarter_latest": "https://www.mediatek.com/hubfs/MediaTek-Assets/Pdfs/Financial%20Reports/2026/%E7%AC%AC3%E5%AD%A3%20%E5%90%88%E4%BD%B5%E8%B2%A1%E5%8B%99%E5%A0%B1%E5%91%8A.pdf",
      "quarter_previous": "https://www.mediatek.com/hubfs/MediaTek%20Assets/Pdfs/Financial%20Reports/2026/%E7%AC%AC2%E5%AD%A3%20%E5%90%88%E4%BD%B5%E8%B2%A1%E5%8B%99%E5%A0%B1%E5%91%8A.pdf"
    }
  };
  function originals(){
    const files=new Map();
    for(const t of Object.keys(book)){
      const study=studyFor(t);
      const rows=study?(study.readingVerified===true?{verified:study.documents}:{}):loop.materials.rows?.[t]||{};
      for(const role of Object.values(rows)){
        for(const slot of ['quarter_latest','quarter_previous','annual']){
          const f=role[slot];
          if(f?.status!=='cited'||!f.date||!f.url)continue;
          const host=new URL(f.url).hostname;
          const sec=host==='www.sec.gov'&&new URL(f.url).pathname.startsWith('/Archives/');
          const portal=issuerPortals[t];
          const approvedLocal=Object.hasOwn(regionalReports,t)&&regionalReports[t][slot]===f.url;
          if(sec&&study&&(!study.cik||!f.url.startsWith('https://www.sec.gov/Archives/edgar/data/'+study.cik+'/')))continue;
          if(!sec&&!approvedLocal&&!(portal&&new URL(portal).hostname===host))continue;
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
    const missed=caseTickers(scan.missing).filter(t=>!recovered(t));
    const filing=data.indexScan?.filingStatus,issues=[];
    if(missed.length)issues.push(missed.length+' missed '+(missed.length===1?'search':'searches'));
    if(gaps.length)issues.push(gaps.length+' incomplete '+(gaps.length===1?'feed':'feeds'));
    if(filing&&filing!=='ok')issues.push('SEC index '+filing);
    const fresh=recentReports(),open=openChecks();
    const latest=link(updateCount(fresh)+' →','#updates','alert-link');
    const reviews=assessed();
    const follow=link((reviews.length?sourceSummary(reviews):checkCount(open.length))+' →','#open-checks','brief-link');
    const coverage=link((issues.length?'Coverage gaps':'Source coverage')+' →','#feed-status','brief-link');
    if(!onSources){
      const line=box('scan-strip',latest);
      if(reviews.length||open.length)line.append(follow);
      line.append(coverage);
      line.title='Latest scan · '+scanTime(data.asOf)+' · '+(feedSummary()||'Open Sources for collection details.');
      return line;
    }
    return box('briefing',
      box('',label('Latest scan'),latest,small(scanTime(data.asOf))),
      box('',label('Source checks'),reviews.length||open.length?follow:p('No pending source checks'),small('Company tests and coverage gaps are tracked separately')),
      box('',label('Source coverage'),coverage,small(issues.join(' · ')||'All configured checks completed')));
  }
  // Source assessments are separate from operating milestones and company decisions.
  const assessed=()=>scan?.version===3?scan.checks.filter(r=>Object.hasOwn(book,r.ticker)):[];
  const byCompany=t=>assessed().filter(r=>r.ticker===t);
  const sourceNames={context:'Reviewed',monitor:'Monitoring',research:'Independent review',gap:'Source gap',open:'Awaiting review'};
  const sourceReasons={
    pending:'Scout still needs to check the original evidence.',
    historical:'The transaction was already complete before this report appeared.',
    duplicate:'This is another account of an event we already considered.',
    unchanged:'The available disclosure does not establish a change to the forecast.',
    thirdParty:'The report concerns another party. A financial effect on this company has yet to be established.',
    limitedScope:'The reported issue was limited in scope. A wider effect on sales or renewals has yet to be established.',
    terms:'Check the final terms and the effect on cash flow before changing the model.',
    duration:'The financial impact depends on how long the disruption lasts.',
    confirmation:'The proposed arrangement needs confirmation from the parties and evidence of actual payments.',
    conversion:'Check whether the announcement leads to paid orders or renewals.',
    cashTiming:'Check when the customer pays and how much cash the supplier must advance.',
    forecast:'New evidence may change the forecast. Check the assumptions independently.',
    demand:'Demand may have shifted enough to change expected sales.',
    costs:'Higher or lower costs may change how much cash the business generates.',
    financing:'Financing terms may change the expected value per share.',
    risk:'The downside case needs an independent reassessment.',
    source:'The original source could not be verified. The question remains open.',
    conflict:'The sources disagree. Scout needs a separate check.',
    missing:'The required disclosure has yet to be located.'
  };
  const sourceEffects={
    context:'No change indicated to the thesis, valuation or rating.',
    monitor:'The thesis still needs testing. The valuation and rating remain as published.',
    research:'Recheck the thesis, valuation and rating. The current decision stays in place during review.',
    open:'Impact on the thesis, valuation and rating is unknown.',
    gap:'Impact on the thesis, valuation and rating is unknown.'
  };
  const sourceWait=r=>['open','gap','research'].includes(r.state);
  const sourceSummary=rows=>{
    const count=rows.length,waiting=rows.filter(sourceWait).length,watch=rows.filter(r=>r.state==='monitor').length;
    return count+' source '+(count===1?'check':'checks')+(waiting?' · '+waiting+' pending':'')+
      (watch?' · '+watch+' to monitor':'');
  };
  const checkDate=r=>r.next?'Next check '+showDate(r.next):'';
  function sourceAssessment(r,inline=false){
    const t=r.ticker;
    const note=publicationIndex?.asOf===data.asOf&&publicationIndex?.priorChecks?.[t];
    const historic=note?.event===r.event?note:null;
    const item=[...reports,...archive].find(e=>e.id===r.event&&e.tickers.includes(t));
    const title=historic?.topic||item?.subject||
      ({news:'Earlier report',correction:'Company match changed',filing:'Filing change',document:'Updated company document',
        withdrawal:'Document unavailable',prior:'Earlier source check'})[r.kind];
    const row=box('follow-item assessment-row '+r.state),body=box('follow-body');
    const identity=inline?label('Source check · '+t):box('follow-id',link(t,'#review-'+t,'ticker'),small(book[t].name));
    const caption=box('line',heading(title,3),el('span','impact-badge '+r.state,sourceNames[r.state]));
    const stamp=r.through?'Evidence through '+toronto(r.through):'First matched '+toronto(r.seen);
    body.append(caption,p(historic&&r.reason==='historical'?historic.detail:(historic?historic.detail+' ':'')+sourceReasons[r.reason]),
      p(sourceEffects[r.state],'impact-effect'),small(stamp+(r.next?' · '+checkDate(r):'')));
    const links=box('source-links');
    if(historic)links.append(link(historic.publisher+' · '+showDate(historic.date)+' ↗',historic.url));
    if(item)links.append(link(item.publisher+' · '+toronto(item.published)+' ↗',item.url));
    if(!inline)links.append(link('Company evidence →','#evidence-'+t));
    if(links.childElementCount)body.append(links);
    row.append(identity,body);
    return row;
  }
  function sourceHistory(rows){
    const area=el('section','follow-list assessment-list');
    const h=heading('Source assessments');h.id='open-checks';
    const open=rows.filter(sourceWait),watch=rows.filter(r=>r.state==='monitor'),done=rows.filter(r=>r.state==='context');
    area.append(h,p('Each check covers one company and one version of a report or filing. A completed check can leave a longer-term investment question open.','soft'),
      box('impact-totals',...[[done,'No change'],[watch,'Monitoring'],[open,'Pending']].map(([group,name])=>box('',el('strong','',group.length),small(name)))));
    const order=(a,b)=>(a.next||'').localeCompare(b.next||'')||(b.through||b.seen).localeCompare(a.through||a.seen)||a.ticker.localeCompare(b.ticker);
    for(const [group,title] of [[open,'Needs a decision or more evidence'],[watch,'Reviewed with a follow-up'],[done,'Reviewed with no change']]){
      if(!group.length)continue;
      const body=box('follow-rows'),sorted=group.sort(order);
      let shown=0;
      const next=el('button','load','Show more checks');
      next.type='button';
      const draw=()=>{
        for(const r of sorted.slice(shown,shown+10))body.append(sourceAssessment(r));
        shown+=10;next.hidden=shown>=sorted.length;
      };
      draw();next.onclick=draw;
      area.append(heading(title,3),body,next);
    }
    area.append(box('impact-coverage',link('Check feed and filing coverage →','#feed-status'),
      small('An access problem can affect other evidence even when an individual report has been checked.')));
    return area;
  }
  function openCheckRow(t,inline=false){
    const note=publicationIndex?.asOf===data.asOf&&publicationIndex?.priorChecks?.[t];
    const row=box('follow-item'),body=box('follow-body');
    const identity=inline?label('Open check · '+t):box('follow-id',link(t,'#review-'+t,'ticker'),small(book[t].name));
    row.append(identity,body);
    if(note){
      body.append(heading(note.topic,3),p(note.detail));
      const links=box('source-links',link(note.publisher+' · '+showDate(note.date)+' ↗',note.url));
      for(const item of reportsFor(archive,t)){
        if(item.subject===note.topic&&item.url!==note.url)
          links.append(link(item.publisher+' · '+toronto(item.published)+' ↗',item.url));
      }
      body.append(links);
    }else{
      // A public pending flag alone does not identify the report that caused it.
      const filings=data.indexScan?.rows?.find(r=>r.tickers.includes(t))?.filings||[];
      body.append(heading('Source review still open',3),
        p('No new publisher report matched this check. The scan does not identify a specific article as its cause.'));
      if(filings.length)body.append(box('source-links',...filings.map(f=>link('SEC · '+f.form+' · '+f.date+' ↗',f.url))));
    }
    if(!inline)row.append(link('Evidence →','#evidence-'+t,'small'));
    return row;
  }
  function openCheckList(tickers){
    const area=el('section','follow-list');
    const title=heading('Open checks · '+tickers.length);title.id='open-checks';
    area.append(title,p('These companies still have a source to check. They have no new report in this scan.','soft'),
      box('follow-rows',...tickers.map(t=>openCheckRow(t))));
    return area;
  }
  function publisherRow(item){
    const recent=reports.includes(item);
    const names=box('report-company');
    for(const t of item.tickers)names.append(link(t,'#review-'+t,'ticker'),small(book[t].name));
    const subject=item.subject==='Company coverage'?'Company news':item.subject;
    const topic=box('story-text',link(subject+'\u00a0↗',item.url,'story-link'));
    const status=recent?(item.firstSeen<=scan?.previous?'Revised':'New to Scout'):'Earlier report';
    const matches=assessed().filter(r=>r.kind==='news'&&r.event===item.id&&item.tickers.includes(r.ticker));
    const legacy=scan?.version!==3&&item.tickers.some(t=>scan?.pending.includes(t));
    topic.append(small(status+' · First seen '+toronto(item.firstSeen)+(legacy?' · Review open':'')));
    for(const r of matches){
      const tag=(matches.length>1?r.ticker+' · ':'')+sourceNames[r.state];
      const line=box('impact-brief',el('span','impact-badge '+r.state,tag),small(checkDate(r)));
      const details=fold('What it means',p(sourceReasons[r.reason]),p(sourceEffects[r.state]));
      details.className='impact-detail';
      topic.append(line,details);
    }
    const source=link(item.publisher+' ↗',item.url,'publisher-link');
    source.setAttribute('aria-label','Read '+subject+' at '+item.publisher);
    const when=el('time','','Published '+toronto(item.published));
    when.dateTime=item.published;when.title='Published · '+scanTime(item.published);
    return box('story report-story',names,topic,box('report-origin',source,when));
  }
  function reportRow(item){
    if(item.subject)return publisherRow(item);
    const names=item.tickers.map(t=>link(t,'#evidence-'+t,'stock-link'));
    const row=box('story',box('byline',el('strong','',item.publisher),small(item.day?showDate(item.day):toronto(item.published))),
      box('story-text',link(item.title+' ↗',item.url,'story-link'),small(item.day?item.kind:
        kindNames[item.kind]+(item.kind==='press'?' · Distributed statement':item.kind==='industry'?' · Check methodology and sponsor':'')+
        (reports.includes(item)?' · New or changed':' · Previously seen'))),
      names.length?list(...names):small(item.kind==='industry'?'Sector context':'Background'));
    return row;
  }
  function news(){
    const groups=sourcesByType(),open=openChecks();
    const hasScan=[2,3].includes(scan?.version);
    const fresh=recentReports();
    if(hasScan)groups.latest=fresh;
    const requested=['#updates','#open-checks'].includes(location.hash);
    let selectedKind=hasScan&&requested?'latest':groups.reports.length?'reports':'filings',filter='all',shown=8;
    const head=box('case-overview',heading('News & filings',1));
    if(scan)head.append(scanSummary());
    main.append(head);
    if(scan){
      const at=el('time','',scanTime(data.asOf));at.dateTime=data.asOf;
      const stamp=p('Checked ','scan-dates');stamp.append(at);
      main.append(stamp,small(hasScan?feedSummary()||'See Sources for publisher coverage.':'This edition predates publisher checks. Unverified headlines are hidden.'));
    }else main.append(p('Choose a company to see publisher reports and the filings behind its review.','lead'));
    const tabs=box('tabs'),feed=box('news-feed'),rows=box('stories'),intro=box('story-intro');
    const buttons=new Map(),toggle=el('button','load');
    const choices=[['all','All companies'],...Object.keys(book).sort().map(t=>[t,t+' · '+book[t].name])];
    const select=chooser('Filter reports by company',choices,'all',v=>{filter=v;shown=8;draw();});
    const history=assessed();
    const follow=history.length?sourceHistory(history):open.length?openCheckList(open):null;
    const draw=()=>{
      for(const [key,b] of buttons)b.setAttribute('aria-pressed',String(key===selectedKind));
      const pool=groups[selectedKind].filter(item=>filter==='all'||item.tickers.includes(filter));
      const text={latest:'Added or changed since '+(scan?.previous?scanTime(scan.previous):'the last scan')+'. Open a Scout topic or publisher for the original.',
        reports:'All recent reports, including earlier matches. Topics are Scout labels. Each link opens the publisher.',
        filings:'Annual and quarterly documents from checked reviews. Dates show when each document was issued.',
        background:'Central banks and specialist research feeds provide context. They cannot start a new company review.'};
      const members=new Set(groups[selectedKind].flatMap(row=>row.tickers));
      for(const option of select.options)option.hidden=selectedKind!=='reports'&&option.value!=='all'&&!members.has(option.value);
      intro.replaceChildren(small(text[selectedKind]),select);
      select.hidden=selectedKind!=='reports'&&!members.size;
      const latest=selectedKind==='latest';
      if(follow)follow.hidden=!latest||filter!=='all';
      rows.replaceChildren(...(latest?pool:pool.slice(0,shown)).map(reportRow));
      if(!pool.length)rows.append(box('empty',heading(latest?'No new reports':'No matching '+(selectedKind==='filings'?'documents':'reports'),3),
        p(latest?'News & outlooks includes earlier matches. The scan does not change a rating.':
          filter!=='all'?(selectedKind==='reports'&&companyFeedStatus(filter)||'Try another company or select all companies.'):
          selectedKind==='reports'?'No qualifying publisher report was available. Check the company filings.':'No sources in this category for this edition.','soft')));
      toggle.hidden=latest||pool.length<=shown;
      toggle.textContent='Show more · '+Math.max(0,pool.length-shown)+' remaining';
    };
    const kinds=[['reports','News & outlooks'],['filings','Company filings'],['background','Background']];
    if(hasScan)kinds.unshift(['latest','Latest reports']);
    for(const [key,name] of kinds){
      const b=el('button','tab',name);b.append(el('span','tab-count',' ('+groups[key].length+')'));
      b.onclick=()=>{selectedKind=key;filter='all';select.value='all';shown=8;draw();};
      buttons.set(key,b);tabs.append(b);
    }
    // A second click on the same fragment does not fire hashchange. Restore
    // the requested view after a reader switches categories or sets a filter.
    for(const a of head.querySelectorAll('a[href="#updates"],a[href="#open-checks"]')){
      a.addEventListener('click',e=>{
        if(!hasScan||a.hash!==location.hash||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
        e.preventDefault();buttons.get('latest').click();
        if(a.hash==='#open-checks'&&follow)openAt(follow.querySelector('h2'));
      });
    }
    toggle.onclick=()=>{shown+=8;draw();};
    feed.append(tabs,intro,rows,toggle);main.append(feed);
    if(follow)main.append(follow);
    main.append(box('block',fold('How reports are selected',
      p('Scout checks the last seven days of publisher feeds for reports on reviewed companies and relevant industry outlooks. It excludes stock picks, price predictions and promotions.'),
      small('Scout supplies the topic labels. The publisher date and the date Scout first saw a report can differ. A source match does not change a rating. Press releases reflect the issuer’s view.'))));
    draw();
  }
  let selected,step=0;
  const stages=[
    ['Collector','Check the sources','What changed for a selected company?',
     'Start with a company selected after a private tip or a market theme. Verify the listing, look for original filings and check industry reports for evidence that could change the case.',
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
     'A fresh challenger sees the company, the reading status and a narrow operating claim. It builds its own business map. It can flag a missing division, a cheaper substitute or a gain in one product that takes demand from another.',
     ['Isolated claim','Rival explanation','Falsifier'],
     'Both maps are retained separately. A disagreement triggers a check of the original source. The analyst can revise the operating view on credible evidence before the financial comparison.',
     'Every operating review includes an independent challenge. A weak objection earns no automatic veto. Unsupported comparisons stay marked as gaps.',
     'materials.rows → challenger'],
    ['Reconciler','Rebuild the total','Can one division move the whole company?',
     'Reconcile the two maps to the filing. A product may span several geographies. Assign each mapped name once and use each reported amount once. Group products when the company discloses only their combined result.',
     ['Segment values','Adjustments','Group total'],
     'Use the same period, currency, unit and accounting basis. The Mac checks signed decimal amounts against a separately cited group total. A nonzero adjustment needs a source. Then estimate incremental contribution after displaced sales, shared costs and reinvestment.',
     'The verifier checks the segment note for omissions even if the arithmetic works. An unexplained difference in reported amounts blocks valuation. Uncertain future sales can be tested separately. Never assume an undisclosed split.',
     'materials.rows → reconcile'],
    ['Independent review','Test the opportunity','What would have to surprise investors?',
     'Compare a dated forecast with the outcome for the same metric and period. Then identify a customer decision that could beat or miss a credible reference point. Separate management guidance, market expectations, base rates and what a verified price implies.',
     ['Expectation','Stress test','Decision'],
     'Stress the strongest assumption, quantify the cash consequence and name the next dated test. Independent reviewers check the evidence behind the assessment. Quote checks are separate. A move in price cannot settle an operating question.',
     'A verified rating needs checked financials, share counts and a dated price. When an assumption remains open, only a separately checked scenario can support a conditional rating. If neither case is defensible, the company stays unrated.',
     'reviewLoop.receipt · records · pending'],
    ['Publisher','Release and revisit','Which claims reach the reader?',
     'Only accepted assessments and permitted citation details reach the company view. The Mac checks its release against the previous edition. The site reproduces the output from three public files without collecting again.',
     ['Verified rows','Offline replay','Next test'],
     'Snapshot, reports and review log travel together. A public record preserves the operating prediction, contrary evidence, source dates, next test and due date. A later review checks the original prediction. Only a complete intake earns a completed-run receipt.',
     'Drafts, private calculations and the local document library stay on the Mac. A mismatch in the parent, approved fields, source files or reproduced bytes blocks release. A source refresh alone earns no review credit.',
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
    const study=studyFor(t);
    const read=study?.readingVerified===true;
    const refs=study?{[read?'Document review':'Source lead']:study.documents}:loop.materials.rows[t];
    const status=study?(candidate(t)?'Candidate':read?'Documents checked':'Reading unconfirmed'):checks[t];
    node.append(box('line',list(ticker(t),heading(book[t].name,3)),tag(status?(!study&&scan?'Earlier reading · ':'')+status:'No reading receipt',status==='checked'?'':'muted')));
    const slots={annual:study?'Annual financials':'Annual report',quarter_latest:'Latest quarter',quarter_previous:'Previous quarter',presentation:'Investor presentation',capital_allocation:'Capital allocation',competitor:'Competitor',customer:'Customer',call_latest:'Latest live Q&A',call_previous:'Previous live Q&A',promise:'Prior guidance',result:'Reported result'};
    const s=validCall(t),review=ratingReviewFor(t,s);
    const related=companyReports(t);
    if(related)node.append(related);
    if(review){
      const dates=list(ratingBadge(s,t,review),reviewStamp(review),modelDate(t));
      const priceDate=review.priceDate;
      if(priceDate)dates.append(dated('Price comparison · ',priceDate,'small soft'));
      node.append(dates,reviewReason(review,!s),reviewConditions(review));
    }
    const schedule=reviewSchedule(t,s);
    if(schedule)node.append(reviewDates(schedule));
    if(study)appendReviewNotes(node,t,s);
    const deep=box('source-context');
    appendForecast(deep,t,s,3);
    node.append(link('Open company →','#review-'+t,'small return-study'));
    if(study){
      if(!s)deep.append(pendingReview(t));
      deep.append(studyContext(t,!s&&!study.conditionalRating?decisionFor(t,s):null));
      if(!Object.keys(study.documents).length){node.append(deep);return node;}
      node.append(p(read?'Selected public documents from the independent reading check.':
        'These links are available for review. Independent reading has yet to be confirmed.','block soft'));
    }else if(scan){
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
    if(!study&&scan&&refs)node.append(box('block',label('Earlier citations · '+toronto(loop.reviewed))));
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
    node.append(deep);
    if(desk?.counts?.[t])node.append(p(desk.counts[t]+' documents indexed locally. Reading is checked separately.','block small soft'));
    return node;
  }
  // The research inspector retains the dated model and its original label.
  // Keep the current explanation and entry instructions in the review alone.
  function originalModel(t,s){
    const call=s||conditionalRating(t);
    const fields=s?['ticker','rating','as_of','due','referenceDate','latestSession','currency','low','high',
      'stress_low','stress','methods','sources','checks']:
      ['rating','asOf','priceDate','due','independent','basis','assumption','valuation'];
    return Object.fromEntries(fields.filter(k=>Object.hasOwn(call,k)).map(k=>[k,call[k]]));
  }
  function fieldValue(t,n,study=null){
    if(study){
      const asOf=studyDate(study);
      if(n===0)return {issuer:study.name,asOf,layer:study.layer,stage:study.stage,sources:study.sources};
      if(n===1&&!candidate(t))return {asOf,check:study.readingVerified===true?'checked':'unconfirmed',citations:study.documents};
      if(n===5){
        const stockDecision=validCall(t),ratingReview=ratingReviewFor(t,stockDecision);
        const {stage,scenario,periodReview,workingCase,reviewPath,priceReference}=study;
        if(ratingReview)return {ratingReview,originalModel:originalModel(t,stockDecision),
          valuationGap:stockDecision?null:studyHold(study)[1],stage,scenario,periodReview,workingCase,reviewPath,priceReference};
        return {asOf,stockDecision,valuationGap:stockDecision?null:studyHold(study)[1],stage,scenario,
          conditionalRating:conditionalRating(t)||undefined,periodReview,workingCase,reviewPath,priceReference};
      }
      return null;
    }
    const docs={};
    const allowed=['status','date','period','url','locator'];
    if(loop.materials.version===3)allowed.push('fingerprint');
    for(const [role,slots] of Object.entries(loop.materials.rows[t]||{})){
      if(!['analyst','challenger','reconcile'].includes(role))continue;
      docs[role]=Object.fromEntries(Object.entries(slots).map(([k,ref])=>[k,
        Object.fromEntries(allowed.filter(key=>Object.hasOwn(ref,key)).map(key=>[key,ref[key]]))]));
    }
    const issuer={name:book[t].name,theme:book[t].theme};
    if(n===0&&loop.scope==='incremental')return {issuer,asOf:data.asOf,scope:'Source scan',sourceChecks:byCompany(t).map(r=>({state:r.state,through:r.through,next:r.next})),pending:loop.scan.pending.includes(t),newsMissed:loop.scan.missing.includes(t),feeds:data.sources.map(x=>({id:x.id,status:x.status}))};
    if(n===0)return {issuer,asOf:data.asOf,scope:loop.scope==='issuer'?'Individual reviews':'Scheduled review',reports:Object.fromEntries(['annual','quarter_latest','quarter_previous'].filter(k=>docs.analyst?.[k]).map(k=>[k,docs.analyst[k]])),feeds:data.sources.map(x=>({id:x.id,status:x.status}))};
    if(n===1)return {check:checks[t]||null,citations:docs};
    if(n<5)return docs[['','','analyst','challenger','reconcile'][n]]||null;
    if(n===5){
      const ratingReview=ratingReviewFor(t),stockDecision=data.stockCalls?.[t]||null;
      return {...(ratingReview?{ratingReview,originalModel:originalModel(t,stockDecision)}:{stockDecision}),
        valuationGap:data.valuationGaps?.[t]||null,receipt:loop.receipt||null,record:latest.get(t)||null,pending:loop.pending.includes(t)};
    }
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
        const fields=fieldValue(t,n,studyFor(t));
        panel.replaceChildren(small((!studyFor(t)&&scan&&n>0?'Earlier review · '+toronto(loop.reviewed)+' · ':'')+stages[n][7]),fields?el('pre','',JSON.stringify(fields,null,2)):p('No published receipt for this stage and issuer.','guard small'));
        panel.append(link('Inspect all source slots ↗','#evidence-'+t,'small'));
      }
    };
    root.append(chooser('Inspect reviewed case',Object.keys(book).sort().map(t=>[t,t+' · '+book[t].name]),selected,update),panel);update(selected);return root;
  }
  // Keep section links stable when the reader opens a tab or expands an example.
  const methodSections={
    'how-valuation':'Ratings and valuation',
    'how-daily':'Daily checks',
    'how-research':'Research steps',
    'how-engineering':'Engineering setup'
  };
  function methodSection(id,description,...content){
    const section=el('section','method-section'),h=heading(methodSections[id]);
    h.id=id;
    section.setAttribute('aria-labelledby',id);
    section.append(h,p(description,'method-intro'),...content);
    return section;
  }
  function methodFold(name,...nodes){
    const guide=fold(name,...nodes);
    guide.className='method-more';
    return guide;
  }
  function ratingGuide(){
    const questions=el('ol','method-questions');
    for(const text of [
      'How much growth or profit would justify the reviewed price?',
      'Where do Scout’s estimates of volume, pricing and costs differ from that expectation?',
      'What does a buyer, rival or supplier tell us beyond the orders already signed?',
      'How far can the key assumption slip before the investment stops working?',
      'Does the likely gain justify the downside and the cost of waiting for better evidence?'
    ])questions.append(el('li','',text));
    const comparison=methodFold('How to read the target, downside and quote');
    const example=Object.hasOwn(book,'MSFT')&&ratingReviewFor('MSFT');
    if(example){
      const exampleLine=p('For its '+showDate(example.asOf)+' review of ');
      exampleLine.append(link(book.MSFT.name,'#review-MSFT'),', Scout used the '+showDate(example.priceDate)+' close. The quote has its own timestamp.');
      comparison.append(exampleLine);
    }
    comparison.append(
      box('cols',
        block('12-month target','Two estimates per listed share set the range. A verified target uses their midpoint. A new conditional target weights the two estimates under the most likely scenario. Earlier models keep their original assumptions.'),
        block('Downside','The bear case asks what a severe setback could cost. It has zero weight in the target. Check what would invalidate the case and the date of the next test before comparing potential gain with loss.')),
      box('cols',
        block('Dated comparison','Scout checks the latest completed regular session, including early closes. After two failed checks, it can use a close from the prior five sessions if two independent histories agree and the filings were public then. Both dates appear on the case.'),
        block('Current quote','TradingView has its own timestamp and may be delayed. Taiwan listings link to the local share. A price move can prompt a new review. Only a checked decision can change the rating.')));
    return methodSection('how-valuation','Start with the decision at the reviewed price. Then look at who pays the company, what could change and how much cash would reach each shareholder.',
      box('method-ratings',
        block('Buy','The potential gain justified the risk at that price.'),
        block('Watch','Wait for a stated piece of evidence or a better price.'),
        block('Skip','The case fell short for a new purchase. The Sell filter groups these decisions.')),
      p('A verified rating passed the full checks. A conditional rating uses an independently checked assumption and names the open issue. Unrated means there is no approved public decision. A study marked Research only covers the business without a published rating or valuation.','method-status'),
      comparison,
      methodFold('When a premium is worth paying',
        p('A multiple is the price investors pay for a unit of profit, book value or cash flow. Compare the same period and accounting basis for the company and its peers. Scarce capacity or durable renewals may justify paying more if the business can turn that advantage into cash per share.'),
        p('First hold the operating forecast still. In each market narrative Scout tests multiples 10% lower and higher. It keeps debt, cash, shares, method weights and separately valued cash flows fixed. A 10% move in an enterprise multiple can have a larger effect on equity when debt is high.'),
        p('Open “Test an entry price” to see which multiples would match your input or an alternative return. The calculation runs on the page when there is a separate multiple to test.'),
        p('Then challenge the business forecast separately. A stock can need stronger earnings even at a premium. The sensitivity shows changes in model value. It makes no prediction about returns and never changes a rating. Look for an explicit analyst survey before treating a figure as consensus.')),
      methodFold('Five questions behind the decision',questions,
        note('Example · Repeat orders','A supplier can sell out this year and still face falling prices next year. Check what customers will pay when contracts renew, how much capacity rivals are adding and what happens to profit if the next order is smaller.')));
  }
  function dailyGuide(){
    const times=el('ol','method-times');
    for(const [time,name,detail] of [
      ['04:05','Morning edition','Collect news, check filings and review the 2027 outlook. Normally the first check after Taiwan closes.'],
      ['12:05','Midday review','Check new evidence, due reviews and unresolved questions.'],
      ['17:05','Evening edition','Collect news and check filings again. Normally the first check after US and Canadian markets close.'],
      ['20:05','Late review','Check late disclosures and follow up on gaps from earlier runs.']
    ]){
      const item=el('li'),clock=el('time','',time);
      clock.dateTime=time;
      item.append(clock,heading(name,3),p(detail));times.append(item);
    }
    return methodSection('how-daily','Four scheduled checks in Toronto time. All four revisit open questions. Two collect a new source edition. A scan can update the news while a company keeps its earlier rating.',times,
      box('cols method-triggers',
        block('When a review is due','New evidence can bring a check forward. Rated cases return by the stated deadline or 90 calendar days after the model date, whichever comes first. Unrated studies return within 30 days. Scout checks the originals on the due date and again the next Toronto calendar day, even on weekends and holidays.'),
        block('When a price moves','Scout screens each listing once per completed session. A move of at least 5% in a day or 10% over five sessions prompts a review. Crossing below the low estimate or newly reaching 20% upside to the target also prompts a check. Scout examines splits, company news, entry conditions and downside before judging the move.')),
      methodFold('What news is checked for each company?',
        p('CNBC Earnings, CNBC Business, CNBC Tech, Bloomberg Markets and SecurityWeek supply the five direct feeds. Scout groups duplicates, filters promotions and matches the last seven days of items to every approved company. A new listing joins the next scan.'),
        p('At 4:05 a.m. Toronto, Scout also checks 12 economic and industry feeds. It can find a change in demand, supply or financing before any company in the directory makes news. Each public theme links to at least two independent sources and has a review date.'),
        p('Filings, industry outlooks and economic releases give context. Scout checks claims against original sources. Stock tips, rating changes and price targets cannot drive the outlook. A missed feed remains a gap.'),
        p('Scout checks each affected company against the original evidence. A report can leave the investment case unchanged, set a date to check again or prompt an independent review. Missing evidence stays visible. A correction reopens the affected check. Ratings and targets require separate verification.'),
        box('actions',link('See the news →','#news'),link('Source assessments →','#open-checks'),link('Check coverage →','#feed-status'),link('2027 Outlook →','#outlook'))),
      methodFold('What happens if a check fails?',
        p('The Mac logs each attempt and its evidence. The next inspection flags missing starts after 30 minutes and unfinished work after 45 minutes. Missing prices get up to two automatic attempts in separate windows. A blocked item keeps its next action and original deadline.'),
        p('Scout reuses unchanged records and checks affected questions again. A missed disclosure stays open until it can be verified. The public scan time describes the published sources. Private run logs track the remaining work.')));
  }
  function engineeringGuide(){
    const steps=el('ol','method-build');
    for(const [name,detail] of [
      ['Research on the Mac mini','One coordinator runs the schedule. Python and SQLite keep documents, versions, checks and progress. Separate GPT-6.3 Astra workers examine only their assignments. Persistent handles independent verification.'],
      ['Approve the release','Scout checks the previous edition and releases only approved fields. Routine updates change snapshot.json, reports.json and review_log.json. Private documents, worker drafts, watchlists and restricted prices stay off GitHub.'],
      ['Reproduce on GitHub','GitHub Actions runs offline tests and rebuilds the checked edition. GitHub Pages serves HTML, CSS, JavaScript and data.json. Opening the site reads that edition without running research or collecting news.']
    ]){
      const item=el('li');
      item.append(heading(name,3),p(detail));steps.append(item);
    }
    const guide=methodSection('how-engineering','Follow a company from the private research library to the public website. You can reproduce the site with Python and Node.js without a model account.',steps,
      methodFold('How does Scout avoid repeating work?',
        p('Scout checks each document’s identity and contents. It reuses unchanged evidence and assigns each open request once. Independent workers can run in parallel within memory and storage limits. If a run stops, the next pass can resume the unfinished work.'),
        p('Each verification belongs to the exact inputs that were checked. A changed filing can reopen the affected question. An independent reviewer still checks the original evidence before a decision is published.')));
    if(scan?.receipt||loop.receipt){
      const history=methodFold('Inspect published review counts',
        p('A source scan records what was checked for changes. Earlier role counts apply to the original research group. Individual studies have their own evidence and review dates.'));
      const roles={analyst:'Analyst',challenger:'Challenger',reconcile:'Reconciliation',verify:'Verification'};
      const counts=receipt=>Object.entries(receipt).map(([k,v])=>(roles[k]||k)+' '+v).join(' · ');
      if(scan?.receipt)history.append(block('Source scan · '+toronto(data.asOf),counts(scan.receipt)));
      if(loop.receipt)history.append(block('Research'+(loop.reviewed?' · '+toronto(loop.reviewed):''),counts(loop.receipt)));
      guide.append(history);
    }
    guide.append(box('method-end',link('Setup guide on GitHub ↗','https://github.com/johnson-lee-v0/thesis-scout#engineering-setup','go'),link('Back to top ↑','#how')));
    return guide;
  }
  function walkthrough(){
    const when=el('time','',scanTime(data.asOf));when.dateTime=data.asOf;
    const jumps=box('method-jumps');
    for(const [id,name] of Object.entries(methodSections))jumps.append(link(name,'#'+id));
    main.append(box('method-head',
      box('',p('Research method','kicker'),heading('How it works',1),
        p('Would a new purchase make sense at the price Scout reviewed? Each company shows what would justify buying, what could go wrong and when to check again.','lead'),
        link('Explore companies →','#companies')),
      box('method-scan',label('Latest published scan'),when,
        p(feedSummary()||'Open Sources to see which checks are available for this edition.'),link('See feed status →','#feed-status'))),
      jumps,ratingGuide(),dailyGuide());
    const research=methodSection('how-research','Scout finds market themes in the morning news. The user can also suggest ideas and chooses which companies to research. Scout checks each listing in the US, Canada or Taiwan and follows the same seven steps. Select a step to inspect the evidence.',
      methodFold('How a company fits a theme',
        p('A primary link means the company sells a product central to the theme. A secondary link means a smaller or less certain exposure. Open Evidence and next tests to see the source for each newly linked company.'),
        p('Search for “secondary” to see those links or “individual” for studies without a theme. Each company keeps one rating, target and review date across views.')),
      methodFold('How fund activity can suggest an idea',
        p('Scout calculates positions from SEC filings for a selected group of managers matched to Dataroma’s Superinvestors. Reports can lag by 45 days. The company shows the comparable quarters available. A measured zero is different from a missing filing.'),
        p('After each new quarter a private shortlist can identify a reason to investigate, a risk and a deadline. The user chooses which ideas advance. Fund activity stays separate from the forecast and rating. Congressional tracking through Kadoa is paused.')));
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
      panel.replaceChildren(p('Step '+(i+1)+' of '+stages.length+' · '+role,'kicker'),heading(question,3),p(why),path);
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
      if(i===5)panel.append(box('block',heading('From a forecast to a stock decision',4),
        p('Both Pass and Pursue can go to valuation. An ordinary business can be attractive at the right price. Scout can value existing operations while a future order remains uncertain.','block'),
        p('Financial inputs come from filings, including SEC data where comparable. Scout checks share counts, currency and home-market terms. For a recent listing it compares matching periods and leaves missing history blank.'),
        p('A tool-free reviewer sees only normalized figures. Scout locks the estimate before checking whether the reviewer identified the company. Recognition excludes that estimate and is disclosed. The anonymous check carries no weight in the target.'),
        p('A named analyst values the shares two ways. An independent reviewer reconstructs the case and investigates conflicting decisions or a gap of 15% or more. A new assessment can change a rating even when the model stays the same.'),
        link('See how to read a valuation ↑','#how-valuation')));
      panel.append(box('block',block('How the check works',how)),box('guard',block('Decision rule',stop)),divider(),fold('Inspect public fields',inspect(i)));
    }
    research.append(box('flow',rail,panel));
    main.append(research,engineeringGuide());
    show(step);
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
    title('Evidence log','Sources','Choose a company to check the documents behind its review. The latest news scan and the last investment decision can have different dates.');
    const evidence=box('panel evidence-panel',heading('Company evidence',2),inspect(null));
    if(location.hash.startsWith('#evidence-'))main.append(evidence);
    if(scan){
      if(t&&scan.missing.includes(t))main.append(p(t+' · '+searchReason()+' This scan did not change the rating.','notice'));
      main.append(scanSummary(true));
      const gaps=box('block');
      const missing=caseTickers(scan.missing.filter(k=>!recovered(k)));
      if(missing.length)gaps.append(fold('Incomplete news checks · '+missing.length,list(...missing.map(k=>link(k,'#evidence-'+k,'small')))));
      if(scan.version===1&&scan.missing.some(t=>!Object.hasOwn(book,t)))gaps.append(small('The earlier scan also missed news searches outside the published cases.'));
      main.append(gaps);
    }
    const coverage=!desk&&publicationIndex?.asOf===data.asOf&&publicationIndex?.disclosureCoverage;
    if(coverage&&Number.isFinite(Date.parse(coverage.asOf))&&[coverage.house,coverage.senate].every(n=>Number.isSafeInteger(n)&&n>=0)){
      const origin=link('Kadoa ↗','https://github.com/kadoa-org/congress-trading-monitor');
      const when=el('time','',scanTime(coverage.asOf));when.dateTime=coverage.asOf;when.title=coverage.asOf;
      const note=small('Collection paused. This archived check has no effect on ratings. ');
      note.append('Files held for quality review · House '+coverage.house+' · Senate '+coverage.senate+'. Last successful ',origin,' sync · ',when);
      main.append(box('disclosure-coverage',label('Congressional disclosures · Paused'),note));
    }
    if(!evidence.isConnected)main.append(evidence);
    const feeds=box('panel',heading('Collection status',3));feeds.id='feed-status';
    if(loop.scope==='issuer')feeds.append(p('Individual reviews use primary documents. News scans are recorded separately.','block soft'));
    else if(!data.sources.length)feeds.append(p('No collection has been recorded since the reset.','block soft'));
    else {
      feeds.append(small('Checked '+scanTime(data.asOf)));
      for(const r of data.sources){
        if(r.publisherFeeds){
          const names={checked:'Recent items','no-current-items':'No recent items',unavailable:'Unavailable',paused:'Paused','rate-limit':'Rate limited',access:'Access denied'};
          feeds.append(p('Publisher feeds · Last seven days','block'),small(feedSummary()));
          for(const [name,code] of Object.entries(publisherFeeds()))
            feeds.append(box('row',tag(names[code],code==='checked'?'':'warn'),el('strong','',name)));
          continue;
        }
        feeds.append(box('row',tag(r.status,r.status==='ok'?'':'warn'),link(r.name||r.id,r.url),small((r.count??0)+' raw items'),small(r.missedTickers?.length?'Searches missed':r.status!=='ok'&&r.lastSuccess?'Last success · '+toronto(r.lastSuccess):'')));
      }
    }
    if(location.hash==='#feed-status'){main.replaceChildren(heading('Source coverage',1));if(scan)main.append(gapDetails());main.append(feeds,link('Inspect company evidence →','#sources','go block'));}
    else main.append(feeds);
  }
  const excluded='identified_excluded';
  function checkedPath(checks){
    if(!checks||Object.keys(checks).length!==6||
       !['named','reconciled','verified','release'].every(k=>checks[k]===true))return false;
    return (checks.recognition==='unrecognized'&&checks.anonymous===true)||
      (checks.recognition===excluded&&checks.anonymous===false);
  }
  const isoDay=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&
    Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  function earlierClose(ref,asOf){
    return ref&&isoDay(ref.referenceDate)&&isoDay(ref.latestSession)&&isoDay(asOf)&&
      ref.referenceDate<ref.latestSession&&ref.latestSession<=asOf;
  }
  // Request "current" for directory labels and search. The default always
  // returns the original signed inputs used by forecast and model checks.
  // Conditional judgments never enter validCall or replace a verified decision.
  function conditionalProse(v,min=10,max=550){
    return typeof v==='string'&&v.trim().length>=min&&v.length<=max&&
      !/\/\/|\bmailto:|\b[a-z0-9-]+\.[a-z]{2,}\b/i.test(v)&&
      !/\b(?:DATED\s+VERIFIED|NASDAQ-UTP|NYSE-CLOSE|DIRECT-UNAVAILABLE|sources_checked|reported_id)\b|^\s*(?:VERIFIED|PRIVATE|CONFIDENTIAL)\b/im.test(v)&&
      !/\b(?:close[ds]?|quote|target|price)\b\s*(?:(?:is|was|of|at|:|=)\s*)?(?:(?:USD|CAD|TWD|NT|US|C)\s*)?[$₩€£]?\s*\d/i.test(v);
  }
  function modelProse(v,label=false){
    if(!(label?conditionalProse(v,2,90):conditionalProse(v)))return false;
    v=v.replaceAll('_',' ');
    return ![...v].some(ch=>ch.charCodeAt(0)<32||ch.charCodeAt(0)===127)&&
      !/<[\/!a-z][^>]*>|\b(?:stock\s*analysis|chart\s*exchange|market\s*screener|trading\s*view|bloomberg|yahoo\s*finance|morningstar|reuters|factset|google\s*finance)\b/i.test(v)&&
      !/\b(?:blind|anonymous|identified excluded|excluded\s+estimates?|workers?|receipt|(?<!\bcustomer )receipts|private (?:reference|quote|price)|(?:implied|price|total|expected) returns?)\b/i.test(v)&&
      !/\b(?:implied|expected|potential)\s+(?:gain|loss|upside|downside)\b/i.test(v)&&
      !/\b(?:last\s+trade|trades?|trading|closed?|quote|price)\s+(?:(?:is|was|of|at|near|about|around|approximately)\s+){0,2}(?:(?:USD|CAD|TWD|NT|US|C)\s*)?[$₩€£]?\s*\d/i.test(v)&&
      !/\b(?:upside|downside|return)\s*(?:of|is|:|=)?\s*[+-]?\d+(?:\.\d+)?\s*%|\d\s*%\s*(?:potential\s+)?(?:upside|downside|returns?)\b/i.test(v)&&
      !/(?:[$₩€£]|(?:USD|TWD|CAD)\s*)\d[\d.,]*\s*(?:per|\/)\s*(?:ADS|share|unit)\b/i.test(v);
  }
  // Keep decimal inputs as exact fractions through the blend. In particular,
  // a half-cent boundary must not depend on binary floating point or on
  // multiplying rounded values from the two base methods.
  function fraction(value){
    const [mantissa,exponent='0']=String(value).split('e');
    const [whole,places='']=mantissa.split('.');
    const scale=places.length-Number(exponent),digits=BigInt(whole+places);
    return scale<0?[digits*10n**BigInt(-scale),1n]:[digits,10n**BigInt(scale)];
  }
  function methodValue(method){
    const [driver,d]=fraction(method.driver),[multiple,m]=fraction(method.multiple);
    const [claims,c]=fraction(method.claims),[shares,s]=fraction(method.shares);
    const equity=driver*multiple*c-claims*d*m;
    return [equity>0n?equity*s:0n,d*m*c*shares];
  }
  const cents=([n,d])=>(200n*n+d)/(2n*d);
  const exactFields=(row,keys)=>row&&typeof row==='object'&&!Array.isArray(row)&&
    Object.keys(row).length===keys.length&&keys.every(key=>Object.hasOwn(row,key));
  function validMethod(m){
    return exactFields(m,['label','driver','multiple','claims','shares'])&&modelProse(m.label,true)&&
      [m.driver,m.multiple,m.claims,m.shares].every(Number.isFinite)&&
      m.shares>0&&m.multiple>0&&(m.driver>=0||m.multiple===1);
  }
  const listingCurrency=t=>/\.(TW|TWO)$/.test(t)?'TWD':/\.(TO|V)$/.test(t)?'CAD':'USD';
  function validValuation(t,v){
    if(!exactFields(v,['currency','target','low','high','bear','weight','first','second','stress','blend','downside'])||
       v.currency!==listingCurrency(t)||!Number.isInteger(v.weight)||v.weight<50||v.weight>90||
       ![v.first,v.second,v.stress].every(validMethod)||v.first.shares!==v.second.shares||
       !modelProse(v.blend)||!modelProse(v.downside)||
       ![v.target,v.low,v.high,v.bear].every(Number.isFinite)||v.target<=0||v.bear<0||v.bear>=v.target)return false;
    const key=m=>m.label.trim().replace(/\s+/g,' ').toLowerCase();
    if(key(v.first)===key(v.second))return false;
    const first=methodValue(v.first),second=methodValue(v.second),w=BigInt(v.weight);
    const [a,b]=first,[c,d]=second;
    const point=cents([w*a*d+(100n-w)*c*b,100n*b*d]);
    const x=cents(first),y=cents(second);
    const matches=(value,amount)=>{
      const [numerator,denominator]=fraction(value);
      return numerator*100n===amount*denominator;
    };
    return matches(v.target,point)&&matches(v.low,x<y?x:y)&&matches(v.high,x>y?x:y)&&
      matches(v.bear,cents(methodValue(v.stress)));
  }
  function conditionalRating(t,view){
    const study=studyFor(t),c=study?.conditionalRating;
    if(!c||typeof c!=='object'||Array.isArray(c)||Object.keys(c).length!==('valuation' in c?('due' in c?10:9):8)||
       ('due' in c&&(!('valuation' in c)||!isoDay(c.due)||c.due<=c.asOf))||
       study.ticker!==t||study.stage!=='pending'||study.readingVerified!==true||
       Object.hasOwn(studies.stockCalls,t)||Object.hasOwn(data.stockCalls||{},t)||desk?.stockCalls?.[t]||
       c.independent!==true||!['Buy','Watch','Skip'].includes(c.rating)||
       !['Conservative','Most likely'].includes(c.basis)||
       ![c.assumption,c.reason,c.trigger].every(v=>'valuation' in c?modelProse(v):conditionalProse(v))||
       !isoDay(c.asOf)||c.asOf!==study.asOf||c.asOf>studies.asOf||
       !isoDay(c.priceDate)||c.priceDate>c.asOf||Date.parse(c.asOf)-Date.parse(c.priceDate)>10*86400000||
       [0,6].includes(new Date(c.priceDate).getUTCDay()))return null;
    const ref=study.priceReference;
    if('priceReference' in study&&(!earlierClose(ref,c.asOf)||ref.referenceDate!==c.priceDate))return null;
    if('valuation' in c&&(c.basis!=='Most likely'||!validValuation(t,c.valuation)))return null;
    if(view==='current'){
      const review=ratingReviewFor(t,null);
      if(review)return {...review,basis:c.basis};
    }
    return c;
  }
  const perShare=new Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
  const displayedAmount=n=>n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:n<1?4:2});
  function regularTarget(s){
    // The verified stock model already uses the midpoint of its two unrounded methods.
    const [a,b]=fraction(s.low),[c,d]=fraction(s.high);
    return {currency:s.currency,target:Number(cents([a*d+b*c,2n*b*d]))/100,
      low:s.low,high:s.high,bear:s.stress_low};
  }
  const targetCaption=basis=>basis==='cash_and_stock'?'12-month cash + stock':'12-month model target';
  function conditionalTarget(v,verified=false,basis){
    const stat=(title,cls,value)=>box('',label(title),el('strong',cls,v.currency+' '+value));
    return box(verified?'price-target regular-target':'price-target conditional-target',
      stat(targetCaption(basis),'target-point',perShare.format(v.target)),
      stat('Base range','target-range',perShare.format(v.low)+'–'+perShare.format(v.high)),
      stat('Bear case','target-bear',perShare.format(v.bear)));
  }
  function conditionalMath(v,basis){
    const method=(id,title,m)=>{
      const term=x=>x<0?'('+x+')':String(x);
      const value=cents(methodValue(m)),amount=(value/100n).toLocaleString('en-US')+'.'+String(value % 100n).padStart(2,'0');
      const formula='max(0, '+term(m.driver)+' × '+m.multiple+' − '+term(m.claims)+') ÷ '+m.shares;
      return box('method-'+id,label(title),el('strong','',m.label),
        p(formula+' = '+v.currency+' '+amount,'method-formula'));
    };
    const math=fold('How the target is calculated',
      p('Amounts are in millions of '+v.currency+' and shares in millions. Each method multiplies its driver by a multiple, subtracts net claims and divides any positive balance by shares. Negative claims add to equity value.','small soft'),
      box('cols',method('first','First method · '+v.weight+'%',v.first),method('second','Second method · '+(100-v.weight)+'%',v.second)),
      box('method-blend guard',label(targetCaption(basis)),
        p(v.weight+'% × first method + '+(100-v.weight)+'% × second method = '+v.currency+' '+perShare.format(v.target),'method-formula'),
        small('The blend uses unrounded values. The two methods set the base range. Displayed values round to the nearest cent, with half cents rounded up.')),
      method('stress','Bear case · zero weight in the target',v.stress));
    math.className='conditional-math block';
    return math;
  }
  function pendingReview(t,includeTarget=true){
    const c=conditionalRating(t),gap=studyHold(studyFor(t))[1];
    if(!c)return box('guard',block(candidate(t)?'Research status':'Why it is unrated',gap));
    const v=c.valuation,review=ratingReviewFor(t,null),call=review||c;
    const panel=box('conditional-case block',
      list(heading('Conditional '+call.rating,3),small((review?'Model · ':'As of ')+showDate(c.asOf)+' · Price reference · '+showDate(c.priceDate))));
    if(v&&includeTarget)panel.append(conditionalTarget(v,false,studyFor(t).targetBasis));
    panel.append(note(c.basis+' assumption',c.assumption));
    if(!review)panel.append(box('cols',reviewReason(c,true),block('What would change it',c.trigger)));
    if(v)panel.append(box('cols',block('Why these weights',v.blend),block('Bear case · downside risk',v.downside)),
      conditionalMath(v,studyFor(t).targetBasis));
    if(v&&call.reason.includes('3.75%'))panel.append(small('The 3.75% annual cash return is a comparison assumption.'));
    if(review&&!includeTarget)panel.append(small('Verified rating pending'));
    else panel.append(box('guard',block('Verified rating pending',gap),
      small(v?'The independent check covers this scenario. The most likely case sets the target.':
        'An independent reviewer checked this scenario. This earlier assessment did not publish a target.')));
    return panel;
  }
  function validCall(t,view){
    const study=studyFor(t);
    const s=study?studies.stockCalls[t]:desk?.stockCalls?.[t]??data.stockCalls?.[t];
    if(!s||typeof s!=='object')return null;
    if((study||'checks' in s)&&!checkedPath(s.checks))return null;
    const dated='referenceDate' in s||'latestSession' in s;
    if(dated&&!earlierClose(s,s.as_of))return null;
    if(study){
      if(study.stage!=='reviewed'||study.readingVerified===false||s.ticker!==t||s.as_of!==studyDate(study))return null;
      const ref=study.priceReference;
      if((study.reviewPath===excluded)!==(s.checks.recognition===excluded)||Boolean(ref)!==dated||
         (ref&&(ref.referenceDate!==s.referenceDate||ref.latestSession!==s.latestSession)))return null;
    }
    const text=v=>typeof v==='string'&&v.trim().length>0;
    const validSource=url=>{
      try{
        const u=new URL(url);
        return u.protocol==='https:'&&!u.username&&!u.password;
      }catch{return false;}
    };
    if((s.ticker&&s.ticker!==t)||
       !['Buy','Watch','Skip'].includes(s.rating)||![s.as_of,s.currency,s.reason,s.edge,s.risk,s.counter,s.trigger,s.exit,s.due].every(text)||
       ![s.low,s.high,s.stress_low].every(Number.isFinite)||s.low<=0||s.low>s.high||
       !Array.isArray(s.methods)||s.methods.length!==2||!s.methods.every(m=>text(m?.label)&&Number.isFinite(m.value)&&text(m.calculation))||
       !Array.isArray(s.sources)||!s.sources.length||!s.sources.every(validSource)){
      return null;
    }
    return view==='current'?ratingReviewFor(t,s)||s:s;
  }
  function reviewNotes(t,s){
    const study=studyFor(t),notes=[];
    const privatePath=s&&desk?.stockCalls?.[t]===s?s.reviewPath:null;
    if((s?s.checks?.recognition??privatePath:study?.reviewPath)===excluded){
      notes.push({title:'Recognized · blind estimate excluded',showInList:true,
                  detail:'Named valuation + independent review'+(s?'':' required')});
    }
    const ref=s?.referenceDate?s:study?.priceReference;
    if(ref&&earlierClose(ref,s?.as_of||studyDate(study))){
      notes.push({title:'Earlier close · '+showDate(ref.referenceDate),detail:
        'Two checks could not confirm the latest close on '+showDate(ref.latestSession)+'. Two price histories agreed on the earlier close.'});
    }
    return notes;
  }
  function appendReviewNotes(parent,t,s){
    for(const {title,detail} of reviewNotes(t,s)){
      parent.append(box('chips block',tag(title,'warn'),small(detail)));
    }
  }
  // The Mac adds private fields and represents the public checks with a review path.
  // Compare only the released decision, including both ordered methods and sources.
  function matchesRelease(local,release){
    if(!release||!Array.isArray(release.methods)||!Array.isArray(release.sources)||
       (release.checks&&!checkedPath(release.checks))||
       (release.checks?.recognition===excluded)!==((local.checks?.recognition??local.reviewPath)===excluded)||
       local.referenceDate!==release.referenceDate||local.latestSession!==release.latestSession)return false;
    return Object.keys(release).every(k=>['checks','methods','sources'].includes(k)||release[k]===local[k])&&
      release.sources.length===local.sources.length&&release.sources.every((url,i)=>url===local.sources[i])&&
      release.methods.length===local.methods.length&&release.methods.every((m,i)=>
        ['label','value','calculation'].every(k=>m?.[k]===local.methods[i][k]));
  }
  function forecastFor(t,s){
    const rows=studies?.explanations;
    if(!rows||!Object.hasOwn(rows,t))return null;
    const row=rows[t],copy=['focus','reported','costs','valuation','check'];
    const caption=v=>modelProse(v,true);
    if(!exactFields(row,['ticker','kind','rating','asOf','drivers','sources','baseline','horizon',...copy])||
       row.ticker!==t||!isoDay(row.asOf)||!copy.every(k=>modelProse(row[k]))||
       !caption(row.baseline)||!caption(row.horizon)||row.baseline===row.horizon)return null;
    if(s){
      if(row.kind!=='verified'||row.rating!==s.rating||row.asOf!==s.as_of)return null;
      if(desk?.stockCalls?.[t]===s&&!matchesRelease(s,data.stockCalls?.[t]))return null;
    }else{
      const c=conditionalRating(t);
      if(!c?.valuation||row.kind!=='conditional'||row.rating!==c.rating||row.asOf!==c.asOf)return null;
    }
    const validList=(items,valid,key)=>Array.isArray(items)&&items.length>0&&items.length<=5&&
      items.every(valid)&&new Set(items.map(key)).size===items.length;
    const driver=d=>exactFields(d,['label','start','end','why'])&&
      [d.label,d.start,d.end].every(caption)&&modelProse(d.why);
    const root='https://www.sec.gov/Archives/edgar/data/';
    const local=Object.hasOwn(regionalReports,t);
    const reports=local?[regionalReports[t].annual,regionalReports[t].quarter_latest]:null;
    if(local&&(s||profile(t)?.venue!==(t.endsWith('.TO')?'TSX':'TWSE')||
       profile(t)?.symbol!==t.replace(/\.(?:TW|TO)$/,'')||row.sources?.length!==reports.length))return null;
    const source=r=>exactFields(r,['label','url'])&&caption(r.label)&&typeof r.url==='string'&&
      (local?reports.includes(r.url):r.url.startsWith(root)&&/^\d+\/\d+\/(?:[\w-]+\/)*[\w-]+(?:\.[\w-]+)+$/.test(r.url.slice(root.length)));
    if(!validList(row.drivers,driver,d=>d.label.trim().toLowerCase())||
       !validList(row.sources,source,r=>r.url))return null;
    return row;
  }
  function appendForecast(parent,t,s,level=2){
    const row=forecastFor(t,s);
    if(!row)return;
    const test=decisionFor(t,s,row),receipt=level===3&&test;
    const section=el('section','forecast-context'),title=heading('What drives the forecast',level);
    title.id='forecast-title';section.setAttribute('aria-labelledby',title.id);
    const date=el('time','small soft',(s?'Scout model':'Conditional case')+' · '+showDate(row.asOf));
    date.dateTime=row.asOf;
    const passage=(name,key)=>box('',label(name),p(row[key],'forecast-'+key));
    section.append(box('line',title,date),p(row.focus,'forecast-focus'));
    if(receipt)section.append(testLine(test,'expectation'));
    section.append(box('forecast-results',passage('Reported results','reported'),sourceList(row.sources)));

    const table=el('table','forecast-drivers'),head=el('thead'),columns=el('tr'),body=el('tbody');
    table.setAttribute('aria-label','Forecast drivers');
    for(const name of ['Driver',row.baseline,row.horizon,'Why this estimate']){
      const th=el('th','',name);th.scope='col';columns.append(th);
    }
    head.append(columns);table.append(head,body);
    const value=(period,key,amount)=>{
      const cell=el('td'),caption=el('span','forecast-period',period);
      // Narrow screens repeat the period above each value. The table headers still name the cells.
      caption.setAttribute('aria-hidden','true');
      cell.append(caption,el('span','forecast-'+key,amount));
      return cell;
    };
    for(const [i,driver] of row.drivers.entries()){
      const tr=el('tr','forecast-driver'),name=el('th','forecast-label',driver.label);
      name.scope='row';
      const reason=i===test?.driver?el('td'):el('td','forecast-why',driver.why);
      if(i===test?.driver)reason.append(el('span','forecast-why',driver.why),testLine(test,'evidence'));
      tr.append(name,value(row.baseline,'start',driver.start),value(row.horizon,'end',driver.end),reason);
      body.append(tr);
    }
    const valuation=passage('How Scout sets the target','valuation'),watch=passage('What to watch','check');
    if(receipt){
      valuation.append(testLine(test,'payoff'));
      watch.append(testLine(test,'signal',ratingReviewFor(t,s)),testLine(test,'limit'));
    }
    section.append(table,box('cols',passage('Costs and earnings','costs'),valuation),box('note',watch));
    parent.append(section);
  }
  function statements(t){
    if(studyFor(t))return validCall(t)?studies.financialMetrics[t]:null;
    if(desk)return desk.financialMetrics?.[t];
    if(!publicationIndex||!data.asOf||publicationIndex.asOf!==data.asOf)return null;
    return publicationIndex.financialMetrics?.[t]??null;
  }
  function appendStatements(panel,t){
    const study=studyFor(t);
    if(!study&&(desk||!latest.has(t)||checks[t]!=='checked'||!loop.screened.includes(t)))return;
    const m=statements(t);
    if(!m||m.currency!==validCall(t)?.currency||
       !['quarter','annual','ttm','balance'].every(key=>m[key]?.period&&m[key]?.metrics))return;
    const ids=new Set((data.indexScan?.rows||[]).filter(r=>r.tickers.includes(t)).map(r=>r.cik));
    if(data.notebook?.[t])ids.add(data.notebook[t].cik);
    if(study)ids.add(study.cik);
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
    if(study&&t==='COHR')section.append(small('Preferred dividends of $1.623 million reduce trailing net income of $963.322 million to $961.699 million for common shares. The SEC feed lacks a comparable operating income line. The model reconciles EBIT from the filings.'));
    if(study&&t==='AMD')section.append(small('Trailing asset purchases exclude $8 million from discontinued operations.'));
    section.append(small('SEC Company Facts · Filings through '+showDate(m.cutoff)+'. Trailing EPS and average shares appear only when reported for the full period.'),source);
    panel.append(section);
  }
  function ratingBadge(s,t,review=ratingReviewFor(t,s)){
    const c=conditionalRating(t),rating=(review||s||c)?.rating;
    if(c){
      const badge=el('span','stock-rating is-conditional'),kind=el('span','','CONDITIONAL');
      badge.append(kind,el('strong','',rating));
      badge.title=c.basis+' assumption · Price reference · '+showDate(c.priceDate);
      badge.setAttribute('aria-label','Conditional '+rating);
      return badge;
    }
    const badge=el('span','stock-rating is-'+(s?rating.toLowerCase():'withheld'));
    badge.append(el('span','',s?'Verified':'Status'),el('strong','',rating||(candidate(t)?'Candidate':studyFor(t)?'Unrated':'Withheld')));
    if(s)badge.title='Last verified rating · '+showDate(review?.asOf||s.as_of);
    return badge;
  }
  // Keep short copy tied to the same checked release as the detailed forecast.
  function briefFor(t,s,forecast){
    const b=studies?.briefs?.[t],keys=['business','thesis','entry','risk'];
    if(!exactFields(b,keys)||!keys.every(k=>modelProse(b[k])&&b[k].length<=220))return null;
    if(s||conditionalRating(t))return (forecast||forecastFor(t,s))?b:null;
    const row=studyFor(t);
    return row&&row.stage==='pending'&&!row.conditionalRating&&!studies.explanations?.[t]?b:null;
  }
  // Share the publisher's plain-text and disclosure checks across the five
  // answers and any subsequent decision. Only the rating field sets a call.
  function decisionCopy(copy,max){
    const seen=new Set();
    for(const text of copy){
      if(typeof text!=='string'||text.trim()!==text||[...text].length<12||[...text].length>max||
         /[\p{C}\p{Z}]/u.test(text.replaceAll(' ','')))return false;
      const line=text.normalize('NFKC').replaceAll('−','-');
      if(!modelProse(line)||/[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\ufe00-\ufe0f\u{e0100}-\u{e01ef}]/u.test(line)||
         /[:;<>\\\x60]|^#{1,6}\s|\]\s*[(\[]|\*.*\*|_.*_|~~|%[\da-f]{2}/i.test(line))return false;
      const key=line.toLowerCase().replace(/_/g,' ').replace(/\s+/g,' ');
      if(seen.has(key)||/\b(?:verified|conditional|strong|a) (?:buy|watch|skip|sell|hold)\b/.test(key)||
         /\b(?:recommend(?:s|ed|ation)?|(?:up|down)graded?|rated?|rating|call|scout)(?: [\w-]+){0,4} (?:buy|watch|skip|sell|hold)\b/.test(key)||
         /\b(?:buy|watch|skip|sell|hold) (?:now|rating|recommendation|(?:this|these|the) (?:stock|shares?))\b/.test(key)||
         /\b(?:buy|sell) (?:up to|at|under|below|above|over|near)\s*[$₩€£]?\s*\d/.test(key)||
         /\b(?:quotes?|quoted|reference|shares?|stock|traded|trades?|changed hands|close[ds]?|price) (?:(?:at|is|was|were|are|around|near|about|for|of|last|worth|stood|now|costs?|came|in|hit) ){1,4}(?:(?:usd|cad|twd|nt|us|c)\s*)?[$₩€£]?\s*\d/.test(key)||
         /\b(?:quoted|reference)\s*(?:(?:usd|cad|twd|nt|us|c)\s*)?[$₩€£]?\s*\d/.test(key)||
         /\b(?:returns?|returned|upside|downside) (?:(?:is|was|were|of|about|around|near|roughly) ){0,3}[+-]?\d+(?:\.\d+)?\s*(?:%|percent)/.test(key)||
         /\d\s*(?:%|percent)\s*(?:(?:annual(?:ized)?|potential|projected) )?(?:upside|downside|returns?|(?:gain|loss) on (?:shares?|stock))\b/.test(key)||
         /\b(?:confidential|packets?|(?:private|internal|unpublished) (?:reviews?|notes?|records?|research|holdings?|drafts?))\b/.test(key))return false;
      seen.add(key);
    }
    return true;
  }
  // The publisher omits any row whose decision, forecast or brief changed.
  // Recheck the displayed case here too, including the Mac's local override.
  function decisionFor(t,s,forecast){
    const tests=studies?.decisionTests;
    if(!tests||Array.isArray(tests)||!Object.hasOwn(tests,t))return null;
    const test=tests[t],keys=['expectation','evidence','signal','limit','payoff'];
    if(!exactFields(test,['view','driver',...keys])||!briefFor(t,s,forecast))return null;
    if(!decisionCopy(keys.map(k=>test[k]),240))return null;
    const study=studyFor(t);
    if(study&&(study.ticker!==t||study.symbol!==t.replace(/\.(?:TW|TWO|TO|V)$/,'')||!isoDay(studyDate(study))||
       studyDate(study)>studies.asOf||Object.hasOwn(data.stockCalls||{},t)||desk?.stockCalls?.[t]))return null;
    if(test.view==='gap')return !s&&study?.stage==='pending'&&!study.conditionalRating&&
      !Object.hasOwn(studies.stockCalls,t)&&hasProse(study,['proof','test','holdReason'])&&
      test.driver===null&&!/\p{N}/u.test(test.payoff)?test:null;
    const model=forecast||forecastFor(t,s);
    if(!model||!['implied','model'].includes(test.view)||!Number.isInteger(test.driver)||
       test.driver<0||test.driver>=model.drivers.length)return null;
    const v=s?regularTarget(s):conditionalRating(t)?.valuation;
    return v?.currency===listingCurrency(t)&&v.target>0&&v.bear>=0&&v.bear<=v.target?test:null;
  }
  // A reassessment changes the entry decision only. The signed call still
  // identifies the valuation, including a matching copy on the offline Mac.
  function ratingReviewFor(t,s=validCall(t)){
    const rows=studies?.ratingReviews;
    if(!rows||Array.isArray(rows)||!Object.hasOwn(rows,t))return null;
    const review=rows[t],keys=['reason','entry','risk'];
    const more=review&&Object.hasOwn(review,'observed')?['observed']:[];
    const earlier=review&&Object.hasOwn(review,'earlierReview');
    if(earlier)more.push('earlierReview');
    if(!exactFields(review,['asOf','priceDate','previous','rating',...keys,...more])||
       !isoDay(studies.asOf)||!isoDay(review.asOf)||review.asOf>studies.asOf||
       !['Buy','Watch','Skip'].includes(review.rating))return null;
    if(s){
      const study=studyFor(t),signed=study?studies.stockCalls[t]:data.stockCalls?.[t];
      if((study&&study.readingVerified!==true)||signed?.ticker!==t||!checkedPath(signed.checks)||s!==validCall(t))return null;
    }
    const model=forecastFor(t,s);
    const datedClose=s?.referenceDate||conditionalRating(t)?.priceDate;
    if(!model||review.previous!==model.rating||review.asOf<model.asOf||
       !isoDay(review.priceDate)||review.priceDate>model.asOf||(datedClose&&datedClose!==review.priceDate)||
       !decisionFor(t,s,model)||!decisionCopy(keys.map(k=>review[k]),220))return null;
    if(earlier){
      const limit=s?.due;
      if(!s||!isoDay(limit)||!isoDay(review.earlierReview)||review.earlierReview<=s.as_of||
         review.earlierReview>=limit||review.earlierReview>=daysAfter(s.as_of,90))return null;
    }
    if(Object.hasOwn(review,'observed')){
      const item=review.observed;
      if(!exactFields(item,['asOf','source','text','publisher'])||!isoDay(item.asOf)||item.asOf>model.asOf||
         typeof item.publisher!=='string'||!/^[A-Za-z0-9][A-Za-z .&'’0-9-]{1,39}$/.test(item.publisher)||
         typeof item.source!=='string'||item.source.length>=400||
         !decisionCopy([item.text],180))return null;
      try{
        const url=new URL(item.source);
        if(url.protocol!=='https:'||url.username||url.password||url.port||url.search||url.hash||
           url.pathname.startsWith('//')||url.href!==item.source)return null;
      }catch{return null;}
    }
    return review;
  }
  const modelDate=t=>dated('Model · ',studies.explanations[t].asOf,'small soft model-date');
  function reviewStamp(review){
    const {previous,rating,asOf}=review,kept=previous===rating;
    const stamp=el('span','rating-review');
    stamp.append(el('strong','',kept?rating+' confirmed':previous+' → '+rating),
      dated(kept?' · ':' · Reassessed ',asOf));
    return stamp;
  }
  function reviewReason(call,conditional){
    const title='Why '+call.rating,rationale=block(title,call.reason);
    rationale.className=conditional?'conditional-rationale':'signed-reason';
    rationale.tabIndex=-1;
    rationale.setAttribute('role','group');
    rationale.setAttribute('aria-label',title);
    return rationale;
  }
  const entryHeading=rating=>rating==='Buy'?'What the Buy depends on':rating==='Watch'?'Before considering entry':
    rating==='Skip'?'What could reopen the case':'Evidence still needed';
  function reviewConditions(review){
    return box('cols',block(entryHeading(review.rating),review.entry),block('What could go wrong',review.risk));
  }
  function testLine(test,key,review,operating=false){
    const open=test.view==='gap';
    const titles={
      expectation:open?'Open question':test.view==='implied'?'At the reviewed price':'Scout’s model only',
      evidence:operating?'Reported results':open?'What to verify':'What supports it',
      signal:'Early sign to check',limit:open?'When to reassess':'Room for error',payoff:operating?'What is at stake':open?'Why wait':'Risk and reward'
    };
    const item=box('decision-line',el('strong','',titles[key]+' · '),el('span','decision-'+key,test[key]));
    if(key==='signal'&&review?.observed){
      const fact=review.observed;
      const source=link(fact.publisher+' · '+showDate(fact.asOf)+' ↗',fact.source,'outside-source');
      item.prepend(box('observed-signal',el('span','observed-text',fact.text),document.createTextNode(' '),source));
    }
    if(key==='expectation'&&test.view==='implied')item.append(el('span','decision-basis',
      'Scout works back from the dated price with other inputs fixed. Live quotes and analyst forecasts are separate.'));
    return item;
  }
  // Keep all comparisons exact, including equality at either displayed amount.
  // One year at 100% is 1,000,000 four-decimal percentage units.
  function entryUnits(value){
    if(!/^[+-]?(?:(?:\d{1,9}|\d{1,3}(?:,\d{3}){1,2})(?:\.\d{0,4})?|\.\d{1,4})$/.test(value))return null;
    const [n,d]=fraction(value.replaceAll(',',''));
    return n*10000n/d;
  }
  function entryComparison(price,rate,point,bear){
    const scale=1000000n,goal=price*(scale+rate),base=point*scale,stress=bear*scale;
    const decimal=(n,places)=>{
      const value=String(n).padStart(places+1,'0');
      return BigInt(value.slice(0,-places)).toLocaleString('en-US')+'.'+value.slice(-places).replace(/(\d\d.*?)0+$/,'$1');
    };
    const percent=(n,d,sign='')=>{
      if(n===0n)return '0%';
      if(n===d)return sign+'100%';
      const p=cents([n*100n,d]);
      const direction=sign==='+'?' gain':sign?' loss':'';
      if(p===0n)return '<0.01%'+direction;
      if(p===10000n)return (n<d?'>99.99%':'<100.01%')+direction;
      return sign+decimal(p,2)+'%';
    };
    const move=n=>n>=price?percent(n-price,price,'+'):percent(price-n,price,'−');
    let chance;
    if(goal>base)chance='Even the model point falls short of your alternative.';
    else if(base===stress)chance=goal===base?'Both outcomes match your alternative.':'Both outcomes beat your alternative.';
    else if(goal<=stress)chance='0% needed. The bear case alone '+(goal===stress?'matches':'beats')+' your alternative.';
    else if(goal===base)chance='100% needed. Only the model point matches your alternative.';
    else chance='Minimum chance of the model point needed to match your alternative · '+percent(goal-stress,base-stress);
    const margin=goal===base?'Any drop in the point would fall short.':
      goal<base?'The point could fall '+percent(base-goal,base)+' before falling short.':
        'The point would need to rise '+percent(goal-base,base)+' to match.';
    const alternative=(rate<0n?'−':rate>0n?'+':'')+decimal(rate<0n?-rate:rate,4)+'%';
    return {goal:decimal(goal,10),alternative,point:move(point),bear:move(bear),chance,margin};
  }
  // User-entered comparison only. No network request, saved input or rating.
  function premiumTerms(t,s,v){
    const row=premiumFor(t,s);
    if(!row||!row.legs.length)return null;
    const claims=studies?.premiumClaims?.[t];
    if(s&&(!Array.isArray(claims)||claims.length!==2||!claims.every(Number.isFinite)))return null;
    const terms=row.methods.map(({weight,multiple,label},i)=>{
      const item=s?s.methods[i]:[v.first,v.second][i];
      const net=s?claims[i]:item.claims/item.shares;
      const gross=s?item.value+net:item.driver*item.multiple/item.shares;
      return {weight:weight/100,multiple,label,net,gross};
    });
    if(terms.some(a=>!Number.isFinite(a.net)||!Number.isFinite(a.gross)||
      (a.multiple!==null&&a.gross<=0)||(s&&a.label.startsWith('P/')&&a.net!==0)))return null;
    // Cross-check the two published shocks as well as the center.
    const base=scaledValue(terms,1);
    if(!Number.isFinite(base)||base<=0||Math.abs(base-v.target)>0.00501)return null;
    for(const [scale,delta] of [[0.9,row.down],[1.1,row.up]]){
      if(Math.abs(100*(scaledValue(terms,scale)/base-1)-delta)>0.00501)return null;
    }
    return terms;
  }
  function scaledValue(terms,scale){
    return terms.reduce((price,m)=>price+m.weight*Math.max(0,m.gross*(m.multiple===null?1:scale)-m.net),0);
  }
  function multipleScale(terms,goal){
    // Each leg floors at zero. Search on the monotone blended value, including
    // a separate DCF or assets that might cover the entire amount on their own.
    if(!terms?.some(m=>m.multiple!==null&&m.gross>0)||!Number.isFinite(goal)||goal<0)return null;
    if(scaledValue(terms,0)>=goal)return 0;
    let lo=0,hi=1;
    while(hi<Number.MAX_SAFE_INTEGER&&scaledValue(terms,hi)<goal)hi*=2;
    if(!Number.isSafeInteger(hi))return null;
    for(let i=0;i<64;i++){
      const mid=(lo+hi)/2;
      if(scaledValue(terms,mid)<goal)lo=mid;else hi=mid;
    }
    return hi;
  }
  function formatFactor(n){
    const nearUnit=n!==1&&Math.abs(n-1)<0.005;
    const digits=nearUnit||n<0.1?6:2;
    return (n>0&&n<0.0000005?'<0.000001':n.toLocaleString('en-US',{maximumFractionDigits:digits}))+'×';
  }
  function premiumResult(terms,paid,rate){
    const cost=Number(paid)/10000,goal=cost*(1+Number(rate)/1000000);
    const rows=[['Match entry',multipleScale(terms,cost)]];
    if(rate!==0n)rows.push(['Match alternative',multipleScale(terms,goal)]);
    if(rows.some(([,scale])=>scale===null))return null;
    const box=el('span','entry-multiples'),active=terms.filter(m=>m.multiple!==null);
    const model=active.map(x=>x.label+' '+formatFactor(x.multiple)).join(' · ');
    box.append(el('strong','entry-need','What the price requires'),el('span','','Model · '+model));
    for(const [name,scale] of rows){
      const mark=el('span','entry-scale');
      const shift=(scale-1)*100;
      const pct=Math.abs(shift).toLocaleString('en-US',{maximumFractionDigits:1});
      const change=Math.abs(shift)<0.05?'about unchanged':pct+'% '+(shift>0?'higher':'lower');
      const text=scale===0?'Covered even at zero multiples':
        active.map(x=>formatFactor(x.multiple*scale)).join(' / ')+' ('+change+')';
      mark.append(el('strong','',name+' · '),text);
      box.append(mark);
    }
    box.append(el('span','entry-explain',(active.length===1?'Only this multiple changes.':'Both multiples move by the same percentage.')+
      ' The forecast stays fixed. This is one possible explanation of the price. Estimates use unrounded inputs.'));
    return box;
  }
  function retainedValues(terms,basis,cost){
    if(!Array.isArray(terms)||terms.length!==2||!(cost>0)||!Number.isFinite(cost)||
      !exactFields(basis,['start','end','base'])||!isoDay(basis.start)||!isoDay(basis.end)||
      !Array.isArray(basis.base)||basis.base.length!==2)return null;
    const days=(Date.parse(basis.end)-Date.parse(basis.start))/86400000;
    if(days<340||days>469)return null;
    const multiples=[],held=[];
    for(const [i,m] of terms.entries()){
      const base=basis.base[i];
      if(!Number.isFinite(base)||base<=0||!(m.multiple>0)||!Number.isFinite(m.multiple)||
        m.weight!==.5||cost+m.net<=0)return null;
      const driver=m.gross/m.multiple,turns=(cost+m.net)/base;
      if(!Number.isFinite(turns)||!Number.isFinite(driver)||driver/base<.499999999||driver/base>2.000000001)return null;
      multiples.push(turns);
      held.push({...m,gross:driver*turns});
    }
    const same=scaledValue(held,1),lower=scaledValue(held,.9);
    return Number.isFinite(same)&&Number.isFinite(lower)?{same,lower,multiples}:null;
  }
  function appendRetained(box,terms,basis,cost,currency){
    if(!basis)return;
    const result=retainedValues(terms,basis,cost);
    if(!result)return;
    const row=el('span','entry-multiples entry-retained');
    row.append(el('strong','entry-need','If your entry multiples hold'));
    row.append(el('span','',terms.map((m,i)=>m.label+' '+formatFactor(result.multiples[i])).join(' · ')));
    const example=(label,n)=>{
      const pct=(n/cost-1)*100;
      const rate=(pct<-.05?'−':pct>=.05?'+':'')+Math.abs(pct).toLocaleString('en-US',{maximumFractionDigits:1})+'%';
      const line=el('span','entry-kept');
      line.append(el('strong','',label+' · '),currency+' '+perShare.format(n)+' ('+rate+')');
      row.append(line);
    };
    example('Unchanged',result.same);
    example('10% lower',result.lower);
    row.append(el('span','entry-explain','Each ratio uses your entry price and adjusted figures through '+
      showDate(basis.start)+'. Apply those ratios to Scout’s '+showDate(basis.end)+
      ' forecast with the same shares and claims. Small starting profits can make this look too generous. These scenarios do not measure analyst expectations.'));
    box.append(row);
  }
  function entryCalculator(t,v,verified){
    const deal=profile(t)?.targetBasis==='cash_and_stock';
    const unit=deal?'current share':v.currency==='TWD'?'Taiwan ordinary share':
      ['SKHY','NVO'].includes(t)?'US depositary share (ADS)':t==='SNDK'?'post-split share':'listed share';
    const point=perShare.format(v.target),bear=verified?displayedAmount(v.bear):perShare.format(v.bear);
    const signed=verified?validCall(t):null;
    const terms=(!verified||signed)&&marketStory(t,signed)?.status==='context'?premiumTerms(t,signed,v):null;
    const field=(key,caption,value)=>{
      const input=el('input','entry-'+key);
      input.type='text';
      input.value=value;
      input.autocomplete='off';
      input.spellcheck=false;
      input.setAttribute('autocorrect','off');
      input.setAttribute('aria-describedby','entry-basis');
      if(key==='price')input.inputMode='decimal';
      const label=el('label');
      label.append(el('span','',caption),input);
      return {input,label};
    };
    const price=field('price','Entry price · '+v.currency,''),alternative=field('alternative','Alternative (%)','0');
    const basis=small('Enter '+v.currency+' per '+t+' '+unit+'. '+(deal?'Cash plus stock assumes no reinvestment. ':'')+
      'Compare it with a one-year return elsewhere. At 0%, cash earns no interest.');
    basis.id='entry-basis';
    const output=el('output','entry-result');
    output.setAttribute('aria-live','polite');
    output.setAttribute('aria-atomic','true');
    const show=()=>{
      const value=price.input.value.trim(),paid=entryUnits(value);
      const rate=entryUnits(alternative.input.value.trim().replace(/^−/,'-').replace(/\s*%$/,''));
      const invalid=value!==''&&(paid===null||paid<=0n),badRate=rate===null||rate< -1000000n;
      price.input.setAttribute('aria-invalid',String(invalid));
      alternative.input.setAttribute('aria-invalid',String(badRate));
      if(invalid||badRate){
        const message=invalid?'Enter a price above zero.':'Enter an alternative return of −100% or more.';
        output.replaceChildren(el('span','entry-error',message+' Use up to nine whole digits and four decimal places.'));
        return;
      }
      if(paid===null){output.replaceChildren();return;}
      const result=entryComparison(paid,rate,entryUnits(point),entryUnits(bear));
      const outcome=(name,value,change)=>{
        const line=el('span','entry-outcome');
        line.append(el('span','',name),el('span','',v.currency+' '+value),el('strong','',change));
        return line;
      };
      output.replaceChildren(outcome('Model point',point,result.point),outcome('Bear case',bear,result.bear),
        outcome('Alternative',result.goal,result.alternative),el('strong','entry-chance',result.chance),el('span','entry-margin',result.margin));
      if(terms){
        const line=premiumResult(terms,paid,rate);
        if(line){
          output.append(line);
          if(signed)appendRetained(output,terms,studies.premiumCarry?.[t],Number(paid)/10000,v.currency);
        }
      }
    };
    price.input.addEventListener('input',show);
    alternative.input.addEventListener('input',show);
    const inputs=box('',basis,box('entry-fields',price.label,alternative.label),
      small((terms?'See which multiples would match your price and alternative. ':'')+'Inputs stay on this page.'));
    const results=box('',output,small('This one-year comparison assigns no probabilities. Price changes exclude dividends, fees and taxes.'));
    const panel=fold('Test an entry price',box('entry-body',inputs,results));
    panel.className='entry-calculator';
    return panel;
  }
  const dated=(text,value,cls='')=>{
    const n=el('time',cls,text+showDate(value));n.dateTime=value;return n;
  };
  // Count calendar days from the model or unresolved study. Neither a news
  // scan nor a later decision on the same model restarts the clock.
  const torontoDay=()=>new Date().toLocaleDateString('sv-SE',{timeZone:'America/Toronto'});
  function daysAfter(day,count){
    const date=new Date(day+'T00:00:00Z');
    date.setUTCDate(date.getUTCDate()+count);
    return date.toISOString().slice(0,10);
  }
  function reviewSchedule(t,s=validCall(t)){
    const study=studyFor(t),c=s?null:conditionalRating(t);
    if(!s&&!c&&(study?.stage!=='pending'||study.conditionalRating||studies.stockCalls[t]))return null;
    const start=s?s.as_of:c?c.asOf:study.asOf,original=(s||c)?.due;
    if(!isoDay(start)||(original!==undefined&&!isoDay(original)))return null;
    const earlier=s&&studies?.ratingReviews?.[t]?.earlierReview?ratingReviewFor(t,s)?.earlierReview:null;
    const limit=earlier||daysAfter(start,s||c?90:30);
    return {due:original&&original<limit?original:limit,milestone:original>limit?original:null};
  }
  function nextCheck(due,cls='review-deadline',today=torontoDay()){
    const recheck=cls.includes('followup');
    const title=recheck?(today===due?'Publication recheck due today · ':'Publication recheck due '):
      today>due?'Review overdue · ':today===due?'Review due today · ':'Review by ';
    return dated(title,due,cls+(today===due||!recheck&&today>due?' attention':''));
  }
  // A tab can remain open across Toronto midnight. Refresh only date labels,
  // leaving the edition, open sections, user inputs and quote frames in place.
  function keepReviewDatesCurrent(){
    let day=torontoDay();
    function refresh(){
      const today=torontoDay();
      if(day===today)return;
      day=today;
      for(const node of main.querySelectorAll('time.review-deadline,time.review-followup,time.milestone-followup')){
        node.classList.remove('attention');
        node.replaceWith(nextCheck(node.dateTime,node.className,today));
      }
    }
    function onHour(){
      refresh();
      window.setTimeout?.(onHour,3600000-Date.now()%3600000);
    }
    window.addEventListener('focus',refresh);
    window.addEventListener('pageshow',refresh);
    onHour();
  }
  function reviewDates({due,milestone},compact=false){
    const today=torontoDay();
    const deadline=nextCheck(due,compact?'review-deadline':'review-deadline next-trigger',today);
    if(compact){
      const cell=box('due',deadline);
      if(milestone)cell.append(dated('Milestone · ',milestone,'review-milestone'));
      return cell;
    }
    const dates=box('review-dates',box('',deadline,nextCheck(daysAfter(due,1),'review-followup',today)));
    if(milestone)dates.append(box('',dated('Original milestone · ',milestone,'review-milestone'),
      nextCheck(daysAfter(milestone,1),'milestone-followup',today)));
    return dates;
  }
  function appendReviewPlan(parent,t,s){
    const schedule=reviewSchedule(t,s);
    if(schedule)parent.append(reviewDates(schedule),
      p('Late evidence keeps the case open until it is checked. Material new evidence prompts an earlier independent review. A price move or a deadline never changes a rating automatically.','review-policy'));
  }
  // Narrative follows the released case. It never enters the valuation or the rating.
  const storySources={call:'Investor Q&A',filing:'Filing',issuer:'Company disclosure',outside:'Outside evidence'};
  function marketStory(t,s,review=ratingReviewFor(t,s)){
    const rows=studies?.marketNarratives;
    if(!rows||Array.isArray(rows)||!Object.hasOwn(rows,t))return null;
    const item=rows[t],test=decisionFor(t,s);
    if(!test||(test.view!=='gap'&&!review)||
       !exactFields(item,['asOf','source','basis','story','hinge','status'])||
       !isoDay(item.asOf)||item.asOf>studies.asOf||!Object.hasOwn(storySources,item.basis)||
       !['context','timing'].includes(item.status)||
       (item.status==='timing'&&(!review||item.asOf<=review.asOf||item.basis!=='filing'))||
       !decisionCopy([item.story,item.hinge],240)||typeof item.source!=='string'||item.source.length>360)return null;
    try{
      const url=new URL(item.source);
      if(url.protocol!=='https:'||url.username||url.password||url.port||url.search||url.hash||
         url.pathname.startsWith('//')||url.href!==item.source)return null;
    }catch{return null;}
    return item;
  }
  // The publisher binds the sensitivity to the released model. Check the
  // displayed methods too, without extracting numbers from calculation prose.
  function premiumFor(t,s){
    const rows=studies?.premiumTests;
    if(!rows||Array.isArray(rows)||!Object.hasOwn(rows,t))return null;
    const test=rows[t];
    if(!exactFields(test,['legs','down','up'])||!Array.isArray(test.legs)||test.legs.length>2)return null;
    const {legs,down,up}=test,v=s?null:conditionalRating(t)?.valuation;
    if(!s&&!v)return null;
    if(s&&!Object.hasOwn(studies.stockCalls,t)){
      const bound=studies.premiumInputs?.[t];
      const current=[s.as_of,s.revision??null,s.currency,s.rating,
        s.methods.map(m=>[m.value,m.calculation.split('/share at month 12.')[0]])];
      if(!bound||JSON.stringify(bound)!==JSON.stringify(current))return null;
    }
    const methods=[];
    let index=0;
    for(const [i,method] of (s?s.methods:[v.first,v.second]).entries()){
      const weight=s?50:i===0?v.weight:100-v.weight;
      // A unit factor carries a fixed conditional estimate. A verified 1×
      // multiple (for example price to book) is still a real multiple.
      if(v&&method.multiple===1){
        methods.push({label:method.label,multiple:null,weight});
        continue;
      }
      const leg=legs[index++];
      if(!exactFields(leg,['label','multiple','weight'])||leg.label!==method.label||leg.weight!==weight||
         !Number.isFinite(leg.multiple)||leg.multiple<=0||(v&&leg.multiple!==method.multiple))return null;
      methods.push(leg);
    }
    if(index!==legs.length)return null;
    const change=n=>Number.isFinite(n)&&Number.isSafeInteger(Math.round(n*100))&&Number(n.toFixed(2))===n;
    if(legs.length?(!change(down)||!change(up)||down< -100||down>0||up<0):(down!==null||up!==null))return null;
    return {legs,down,up,methods};
  }
  const multipleUnits={
    'P/E':'earnings','P/B':'book value','P/FCFE':'free cash flow to shareholders'
  };
  function appendPremium(section,t,s,test){
    if(test.view==='gap'){
      if(businessOnly(studyFor(t))){
        section.append(p('A premium test needs a published valuation. Compare the operating results with the conditions above.','premium-test premium-gap'));
        return;
      }
      section.append(p('Scout needs the missing evidence before it can value the shares or test a premium.','premium-test premium-gap'));
      return;
    }
    const row=premiumFor(t,s);
    if(!row){
      if(studies?.premiumTests)section.append(p('No matching multiple test is available for this valuation.','premium-test premium-unavailable'));
      return;
    }
    const {legs,down,up,methods}=row,one=legs.length===1;
    const line=p('','premium-impact'),list=el('ul','premium-methods');
    list.setAttribute('role','list');
    const details=fold(legs.length?'Model multiples and weights':'Methods and weights',list);
    details.className='premium-details';
    for(const {label,multiple,weight} of methods){
      const fixed=multiple===null;
      const amount=fixed?(one?'Unchanged':'No multiple'):
        multiple.toLocaleString('en-US',multiple<0.01||Math.abs(multiple-1)<0.005?{maximumSignificantDigits:10}:{maximumFractionDigits:2})+'×';
      const item=el('li',fixed?'premium-constant':'premium-leg');
      item.append(el('span','',label),' ',el('strong','',amount),' ',el('span','',weight+'% weight'));
      list.append(item);
    }
    if(legs.length){
      const change=n=>(n<0?'−':n>0?'+':'')+Math.abs(n).toLocaleString('en-US',{maximumFractionDigits:Math.abs(n)<0.1?2:1})+'%';
      line.append('Scout’s equity estimate · ',el('strong','premium-down',change(down)),
        one?' if the multiple falls 10%, ':' if multiples fall 10%, ',el('strong','premium-up',change(up)),
        one?' if it rises 10%.':' if they rise 10%.');
      const name=legs[0].label;
      const definition=Object.hasOwn(multipleUnits,name)?
        'The '+name+' multiple gives the value per unit of '+multipleUnits[name]+'.':
        name.startsWith('EV/')?'An enterprise multiple values the operations. The model then deducts debt and other claims and adds cash to get the value for shareholders.':
        'A multiple is the value investors assign to each unit of a measure such as earnings.';
      const effect=up>10||down< -10?' Fixed claims can magnify the change in value left for shareholders.':'';
      details.append(p(definition+' Faster growth or more reliable cash flow can justify a premium over peers.'),
        p((one?'The other method stays fixed.':'Both multiples move together.')+
          ' Scout keeps the earnings forecast, cash, debt, other claims and share count unchanged.'+effect));
    }else{
      line.textContent='Neither method has a separate multiple to vary. Revisit the cash flows, asset values or costs behind each estimate.';
    }
    const jump=el('button','premium-jump','See how Scout sets the target ↓');
    jump.type='button';
    jump.addEventListener('click',()=>openAt(main.querySelector('.forecast-valuation')));
    if(legs.length&&studies.marketNarratives?.[t]?.status==='context'){
      const entry=el('button','premium-jump premium-entry','Test an entry price');
      entry.type='button';
      entry.addEventListener('click',()=>{
        const panel=main.querySelector('.entry-calculator');
        if(panel)openAt(panel);
      });
      const action=p();
      action.append(entry,' to see the multiples your price requires.'+
        (s&&studies.premiumCarry?.[t]?' You can also see what happens if those entry multiples hold.':''));
      details.append(action);
    }
    details.append(jump);
    section.append(box(legs.length?'premium-test':'premium-test premium-fixed',line,details));
  }
  function explainStory(t,item,review,s,test){
    const section=box('market-story');
    const origin=link(storySources[item.basis]+' · '+showDate(item.asOf)+' ↗',item.source,'story-source');
    const head=box('story-line',el('strong','',item.status==='timing'?'What changed':'The market narrative'),origin);
    const check=p('','story-test');
    check.append(el('strong','','How to test it · '),el('span','',item.hinge));
    section.append(head,p(item.story,'story-idea'),check);
    appendPremium(section,t,s,test);
    const info=box('story-foot',el('span','','Scout’s reading of the evidence. Only a cited analyst survey measures consensus.'));
    if(inCybersecurity(t))info.append(link('See the sector trend →','#companies?theme=Cybersecurity'));
    if(t==='ETN'&&profile(t)?.cik===1551182&&review?.asOf==='2027-01-01')
      info.append(link('Mobility transaction · Dana filing, note 3 ↗',evidenceLinks.danaProForma,'story-source'));
    if(t==='TSLA'&&profile(t)?.cik===1318605&&review?.asOf==='2027-01-01'){
      const survey=studies.stockCalls[t]?.sources?.find(x=>x==='https://ir.tesla.com/press-release/delivery-consensus-fourth-quarter-2026');
      if(survey)info.append(link('Tesla’s analyst survey · Dec 29, 2026 ↗',survey,'story-source'));
    }
    section.append(info);
    return section;
  }
  // Interpret the theme as a business question, never as a stock signal.
  // Show only examples backed by a current, linked company narrative.
  const premiumThemes={
    GlobalConflict:['Can orders justify a richer valuation?',
      'Longer military orders can keep factories full. On a fixed-price job, the supplier can still pay for delays. Satellite operators also need renewals that cover replacement launches.',
      ['LHX','Factory qualification'],['NOC','Contract margins'],['PL','Repeat bookings']],
    defense:['What could justify a defense premium?',
      'A qualified factory can be hard to replace. Check which orders have funding, who pays to expand the plant and how much cash remains after deliveries.',
      ['LHX','Qualified production'],['NOC','Program costs'],['LMT','Expansion costs']],
    satellite:['Can recurring demand cover the fleet?',
      'Serving another customer from a satellite already in orbit can be profitable. Measure the recurring fees left after replacing the fleet and paying lenders.',
      ['PL','Reserved capacity'],['BKSY','Fleet costs'],['MDA.TO','Profit per share']],
    cuba:['Can a reopening turn into paid sales?',
      'A change in access can lift demand before it lifts profit. Look for operating permits, payment terms and cash collection before paying for a recovery.',
      ['IDT','Repeat fees'],['AAL','Fuel and fares'],['S.TO','Restart conditions']],
    ukraine:['Which orders can outlast the conflict?',
      'Governments may replenish stocks for years. Check funded production, profitable exports and renewal of commercial demand if emergency orders slow.',
      ['LHX','Missile output'],['TDY','Imaging margins'],['AVAV','Cash collection']],
    iran:['Whose cash flow changes first?',
      'An oil shock can change fuel bills and hedging demand within days. Fertilizer producers need to capture higher prices on shipments. Defense suppliers need funding, spare capacity and time to deliver.',
      ['CVE.TO','Oil margins'],['CF','Fertilizer prices'],['CME','Trading fees']],
    middle:['What can keep a premium in place?',
      'A rush for equipment or imagery can be temporary. A longer production run only helps shareholders if customers renew and suppliers keep enough of each sale.',
      ['NOC','Program margins'],['PL','Repeat demand'],['RTX','Service costs']],
    AI:['Can customers earn enough to keep spending?',
      'Power and chips can be scarce today. Follow the cost of a working data center through to the cash a customer pays to use it. Test the case again when supply catches up.',
      ['ETN','Power equipment'],['NVDA','Cash collection'],['MSFT','Capacity in use']],
    Cybersecurity:['How much is a renewal worth?',
      'A platform can replace several tools. Measure what customers pay after discounts expire and how much cash remains per share after issuing stock to employees.',
      ['FTNT','Service renewals'],['PANW','Integration costs'],['MA','Payment network']],
    Robotics:['Does a design win turn into repeat orders?',
      'A customer may test a component for years before ordering it in volume. Check production yields, repeat orders and cash earned after tooling and inventory.',
      ['TDY','Imaging margins'],['RRX','Factory demand'],['TER','Test equipment']],
    Citrini:['Which businesses can keep the benefits?',
      'These are different investment ideas. Test whether customers keep paying, how defensible the price is and whether more volume brings more cash to each shareholder.',
      ['APP','Advertiser returns'],['V','Bank incentives'],['AAOI','Customer acceptance']]
  };
  function premiumBrief(theme,focus,rows,counts){
    const choice=(focus&&focus!=='all')?focus:theme.layer;
    if(!rows.length||!Object.hasOwn(premiumThemes,choice))return null;
    const [title,body,...examples]=premiumThemes[choice];
    const links=box('premium-links');
    for(const [t,topic] of examples){
      if(rows.includes(t)&&marketStory(t,validCall(t)))links.append(link(t+' · '+topic,'#review-'+t));
    }
    const any=counts.buy+counts.watch+counts.sell;
    if(!any)return null;
    const part=fold(!counts.buy?(focus&&focus!=='all'?'Why no Buys in this group?':'Why no Buys in '+theme.title+'?'):title,p(body));
    part.className='premium-brief';
    if(!counts.buy){
      // The reason belongs to the latest visible review, never to the theme.
      const current=examples.map(([t])=>[t,rows.includes(t)&&ratingReviewFor(t,validCall(t))])
        .filter(([t,item])=>item&&marketStory(t,validCall(t),item)?.status==='context');
      const sample=current.find(([,item])=>item.rating==='Watch')||current[0];
      if(sample){
        const [t,item]=sample,line=p('','premium-example');
        const decision=(conditionalRating(t)?'Conditional ':'')+item.rating;
        line.append(el('strong','',t+' · '+decision+' · '),item.reason);
        part.append(line);
      }else part.append(p('The reviewed prices leave too little potential gain for the risks. Open a company for the specific evidence that could change its rating.'));
    }
    if(links.childElementCount)part.append(links);
    part.append(p('Open a company’s market narrative to see what could support the premium and how much its valuation depends on it.','small soft'));
    return part;
  }

  function sectorContext(){
    const story=box('sector-context',
      label('Cybersecurity · December 2026'),
      heading('Why the sector can rally while Scout waits',2),
      p('Trackinsight recorded $6.83 billion flowing into cybersecurity funds since July. Gartner forecasts almost $4.8 billion of spending specifically to secure AI in 2027. The first measures investor interest. The second forecasts customer demand.'),
      p('If companies replace several tools with one platform, the winner could grow quickly. Look for larger paid renewals after free credits expire and cash growth per share. Several suppliers can be competing for the same budget.'),
      sourcesFor([['Fund flows · ETF Central, Dec 24','cflow2'],['AI security forecast · Gartner, Aug 26','gur']]));
    return story;
  }


  function readerGuide(t,s,b,review=ratingReviewFor(t,s)){
    const call=s||conditionalRating(t),role=review?.rating||call?.rating;
    const test=decisionFor(t,s);
    const lead=el('section','reader-guide');
    lead.setAttribute('aria-label','Investment case in brief');
    const guidance=review||b,story=marketStory(t,s,review),operating=!call&&businessOnly(studyFor(t));
    const piece=(title,copy,key)=>{
      const part=box('reader-part reader-'+key,heading(title,2),p(copy));
      if(!test)return part;
      if(key==='business'&&!call)part.append(testLine(test,'evidence',null,operating));
      if(key==='thesis'){
        if(story)part.append(explainStory(t,story,review,s,test));
        part.append(testLine(test,'expectation'),testLine(test,'payoff',null,operating));
      }
      if(key==='entry')part.append(testLine(test,'signal',review));
      if(key==='risk')part.append(testLine(test,'limit'));
      return part;
    };
    const action=box('reader-action',piece(operating?'What to check next':story?.status==='timing'?'Original entry conditions':entryHeading(role),guidance.entry,'entry'),
      piece('What could go wrong',guidance.risk,'risk'));
    appendReviewPlan(action,t,s);
    lead.append(box('reader-overview',
      piece('How it makes money',b.business,'business'),piece('Why this case matters',b.thesis,'thesis')),action);
    if(call){
      if(test)lead.append(entryCalculator(t,s?regularTarget(s):call.valuation,!!s));
      const trigger=review?null:s?.exit||forecastFor(t,s)?.check;
      if(review||trigger){
        const rule=review?el('button','reader-test','What would change this view ↓'):
          fold('What would change this view',p(trigger));
        if(review){
          rule.type='button';
          rule.addEventListener('click',()=>openAt(main.querySelector('.forecast-check')));
        }else rule.className='reader-test';
        lead.querySelector('.reader-risk').append(rule);
      }
    }
    return lead;
  }
  function marketHeader(t,s,quote,review){
    const c=conditionalRating(t),v=c?.valuation;
    const schedule=reviewSchedule(t,s);
    const strip=box('review-prices');
    if(s||v){
      const target=conditionalTarget(s?regularTarget(s):v,!!s,profile(t)?.targetBasis);
      if(s){
        target.classList.add('model-summary');
        for(const k of ['range','bear']){
          const n=target.querySelector('.target-'+k);
          const amount=k==='range'?displayedAmount(s.low)+'–'+displayedAmount(s.high):displayedAmount(s.stress_low);
          n.replaceWith(el('span',n.className,s.currency+' '+amount));
        }
      }
      const note=box('model-caption');
      const priceDate=review?.priceDate||c?.priceDate||s?.referenceDate;
      if(priceDate)note.append(dated('Price comparison · ',priceDate));
      if(!note.childElementCount)note.append(el('span','','Two valuation methods · Equal weights'));
      if(schedule)note.append(nextCheck(schedule.due));
      target.append(note);
      strip.append(target);
    }else{
      const row=studyFor(t);
      const reason=row?studyHold(row)[1]:'A checked valuation is unavailable.';
      const gap=box('no-valuation',label(row?'Why it is unrated':'No published target'),p(reason));
      if(schedule)gap.append(box('model-caption',nextCheck(schedule.due)));
      strip.append(gap);
    }
    if(quote)strip.append(quote);
    main.append(strip);
    if(v&&profile(t)?.targetBasis==='cash_and_stock')
      main.append(p('Each amount combines estimated cash at closing with the value of the remaining stake at month 12, per current share. The cash payment depends on the deal closing.','small soft payout-note'));
    if(c||s){
      const base=c?'An independent reviewer checked this scenario.':
        'Verified · The valuation passed the full review on the model date.';
      const rating=(review||s||c).rating;
      const meaning=rating==='Skip'?'Skip applies to a new purchase.':rating==='Buy'?
        'The Buy applies at the reviewed price.':'Watch means waiting for evidence or a better price.';
      const status=box('read-status',p(base),p(meaning));
      if(c&&profile(t)?.holdReason){
        const gap=fold('Why conditional?',p(profile(t).holdReason));
        gap.className='conditional-gap';
        status.append(gap);
      }
      if(review)status.append(reviewReason(review,!!c));
      main.append(status);
    }
  }
  function openAt(section){
    for(let n=section;n&&n!==main;n=n.parentElement)if(n.tagName==='DETAILS')n.open=true;
    const anchor=section.tagName==='DETAILS'?section.querySelector('summary'):section;
    if(anchor.tagName!=='SUMMARY')anchor.tabIndex=-1;
    anchor.focus({preventScroll:true});
    anchor.scrollIntoView({block:'start'});
  }
  // The roster was checked separately. Only aggregate SEC disclosures reach the page.
  function fundActivity(t){
    const scope=studies?.fundScope?.[t],panel=publicationIndex?.fundActivity;
    if(!scope||!panel||!data.asOf||publicationIndex.asOf!==data.asOf||
       !isoDay(panel.period)||!isoDay(panel.through)||panel.through>data.asOf.slice(0,10)||
       !isoDay(panel.rosterDate)||panel.rosterDate>data.asOf.slice(0,10)||
       !Number.isSafeInteger(panel.selected)||panel.selected<=0)return null;
    const row=panel.rows?.[t],end=new Date(panel.period+'T12:00:00Z');
    const area=el('section','fund-activity');
    area.setAttribute('aria-label','Fund activity');
    const stamp=box('fund-date',dated('Positions on ',panel.period),dated('Filings through ',panel.through));
    const source=link('SEC Form 13F ↗','https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets','fund-source');
    area.append(box('line',box('fund-heading',heading('Fund activity',2),source),stamp));
    const num=x=>x.toLocaleString('en-US');
    const roster='Scout matched '+num(panel.selected)+' managers to Dataroma’s Superinvestors on '+showDate(panel.rosterDate)+'.';
    const quarters=[-6,-3,0].map(offset=>new Date(Date.UTC(end.getUTCFullYear(),end.getUTCMonth()+offset+1,0,12)));
    const dates=quarters.filter(q=>scope.first&&q.toISOString().slice(0,10)>=scope.first);
    const length=dates.length;
    if(!row){
      if(length)return null;
      const before=scope.first&&scope.first>panel.period;
      const reason=before?'This listing began after the latest reporting date. Its first possible quarter ends '+showDate(scope.first)+'.':
        scope.gap==='local'?'This page covers the Taiwan ordinary shares. A US depositary receipt would be a different security.':
        scope.gap==='unmatched'?'The Toronto shares have no verified match in the selected US filings.':
        'A matching security has yet to be confirmed in these filings.';
      area.append(p(before?'First filing period pending':'No matching 13F history','fund-title'),
        p(reason,'fund-context'),p(roster+' Missing coverage cannot establish zero ownership.','fund-note'));
    }else{
      const fields=['sample','n','shares'];
      if(length>1)fields.push('moves');
      if(length===3)fields.push('nlarge','restsh');
      const {sample,n,shares,moves,nlarge:k,restsh}=row;
      const valid=(x,max)=>Number.isSafeInteger(x)&&x>=0&&x<=max;
      const vector=(v,max)=>Array.isArray(v)&&v.length===length&&v.every(x=>valid(x,max));
      if(!length||!exactFields(row,fields)||!valid(sample,panel.selected)||10*sample<9*panel.selected||
         !vector(n,sample)||!vector(shares,1e14)||shares.some((s,i)=>s<n[i]||!!s!==!!n[i]))return null;
      const last=length-1,now=n[last],prior=n[last-1],base=shares[last-1],total=shares[last];
      if(length>1&&(!exactFields(moves,['new','up','down','gone'])||!Object.values(moves).every(x=>valid(x,sample))||
         prior+moves.new!==now+moves.gone||prior+moves.new>sample||moves.up+moves.down>now-moves.new))return null;
      if(length===3&&(!valid(k,Math.min(n[1],moves.up))||!vector(restsh,1e14)||
         restsh.some((r,i)=>r>shares[i]||(!k&&r!==shares[i]))))return null;
      const headline=now?num(now)+' of '+num(sample)+' managers reported '+t+' shares':
        'None of the '+num(sample)+' managers reported '+t+' shares';
      const detail=length===1?'First available quarter':now===prior?'Holder count unchanged':
        (now>prior?'Up from ':'Down from ')+num(prior)+' last quarter';
      area.append(p(headline+'. '+detail+'.','fund-title'),
        p(roster+(sample<panel.selected?' Scout excluded '+num(panel.selected-sample)+
          ' with incomplete or inconsistent filings.':' All have comparable filings.'),'fund-context'));
      const month=date=>date.toLocaleDateString('en-US',{month:'short',year:'numeric',timeZone:'UTC'});
      const series=box('fund-series');
      series.append(box('fund-cols',label('Quarter'),label('Managers'),label('Shares')));
      dates.forEach((date,i)=>{
        const bar=el('meter');bar.min=0;bar.max=Math.max(...n,1);bar.value=n[i];
        bar.setAttribute('aria-label',month(date)+' · '+num(n[i])+' reporting managers');
        const time=el('time','',month(date));time.dateTime=date.toISOString().slice(0,10);
        series.append(box('fund-count',time,box('fund-meter',bar,el('b','',num(n[i]))),el('span','fund-shares',num(shares[i]))));
      });
      const stat=(text,value,note,kind)=>box('fund-stat '+kind,label(text),el('strong','',value),p(note));
      const trend=box('fund-chart',series);
      const percent=v=>v&&Math.abs(v)<.0005?(v>0?'+':'−')+'<0.1%':
        v.toLocaleString('en-US',{style:'percent',signDisplay:'exceptZero',minimumFractionDigits:1,maximumFractionDigits:1});
      const history=length===1?num(total):base?percent((total-base)/base):total?'New holdings':'No holdings';
      const change=stat(length===1?'Shares reported':'Change in shares',history,
        length===1?'A second report will allow a comparison.':base?
          (total===base?'Same share count as last quarter.':num(Math.abs(total-base))+(total>base?' more':' fewer')+' than in '+month(dates[last-1])+'.'):
          total?'The prior quarter had no reported shares.':'No shares reported in either quarter.',
        'fund-change'+(base?'':' fund-short'));
      const screen=length===3?stat('Passed Scout’s screen',num(k),
        'Opened or added at least 10%, then added at least 10% again to reach 0.5% of a $100M+ portfolio.','fund-screen'):
        stat('Repeat increases',length+' of 3 quarters',length===2?'One more quarter needed for the screen.':'Two more quarters needed for the screen.','fund-screen fund-short');
      area.append(box('fund-strip',trend,change,screen));
      if(moves){
        const unchanged=now-moves.new-moves.up-moves.down;
        const compares=box('fund-moves',label('Since '+month(dates[last-1])));
        for(const [text,value] of [['Newly reported',moves.new],['Increased',moves.up],['Unchanged',unchanged],
                                 ['Reduced',moves.down],['No longer reported',moves.gone]]){
          compares.append(box('fund-move',el('b','',num(value)),el('span','',text)));
        }
        area.append(compares);
      }
      if(length<3){
        const text={new:'The first observation follows the listing. Earlier quarters have no comparable public shares.',
          adr:'Only the US depositary receipt is shown. Its history starts after the US listing.',
          changed:'The share identifier changed. Only quarters using the current identifier are shown.'};
        area.append(p(text[scope.gap]||'Only available quarters are shown.','fund-history'));
      }
      if(panel.splits?.[t])area.append(link('Earlier share counts reflect the July 2026 four-for-one split ↗',
        'https://www.sec.gov/Archives/edgar/data/1535527/000153552726000038/crwd-20261031.htm','small split-note'));
      if(t==='NUAI')area.append(small('New share issuance can lift reported positions without a comparable rise in investor demand.'));
      const rules=fold('How Scout counted',
        p('Scout counts each selected reporting manager once, using the same managers across the quarters shown. The comparison excludes outside managers, options, warrants, incomplete filings, overlapping amendments and unresolved unit differences.'),
        p('A filing can combine multiple strategies, including passive holdings. A single large position can drive the total. A change in disclosed shares cannot prove a trade, an active decision or a current position.'),
        p('To pass the three-quarter screen, a manager must open a position or add at least 10%, then add at least 10% again. The holding must reach 0.5% of a reported portfolio worth at least US$100 million.'),
        link('SEC reporting rules ↗','https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f','small'));
      if(k)rules.append(p('Shares held by the remaining managers in date order · '+restsh.map(num).join(' → ')+'.'));
      rules.className='fund-rules';
      area.append(rules);
    }
    const footer=box('fund-footer',p('Filings can lag by 45 days and omit short positions. Holdings do not change the rating.','fund-note'));
    if(scope.link===true&&/^[A-Z]{1,6}$/.test(t)){
      const url=new URL('https://www.dataroma.com/m/activity.php');
      url.searchParams.set('sym',t);url.searchParams.set('typ','a');
      footer.append(link('Compare '+t+' on Dataroma ↗',url.href,'fund-link'));
    }
    area.append(footer);
    return area;
  }

  function organizeReview(t,c){
    const s=validCall(t),b=briefFor(t,s),funds=fundActivity(t);
    const metrics=marginSummary(t);
    const rating=ratingReviewFor(t,s)||s||conditionalRating(t);
    if(!b||!rating){
      if(b&&!rating&&c.firstElementChild?.classList.contains('guard'))c.firstElementChild.remove();
      if(metrics)c.append(metrics);
      if(funds)c.append(funds);
      return;
    }
    const forecast=c.querySelector('.forecast-context');
    const panel=c.querySelector('.conditional-case,.decision-detail');
    if(!panel||!forecast||panel.parentElement!==c){
      if(funds)c.append(funds);
      return;
    }
    const more=(title,id,...items)=>{
      const node=fold(title,...items);
      node.className='review-chapter chapter-'+id;
      return node;
    };
    const section=more('Why '+rating.rating+' · Full decision and risks','decision',panel);
    const model=more('Sales, costs and valuation assumptions','model',forecast);
    if(metrics)model.append(metrics);
    const context=more('Evidence and next tests','context',...c.children);
    c.classList.add('review-book');
    c.replaceChildren(section,model);
    if(context.childElementCount>1)c.append(context);
    if(funds)c.append(funds);
  }
  function reviewHeader(t){
    const s=validCall(t),review=ratingReviewFor(t,s),state=scanState(t);
    const trail=box('line review-back',link('← All companies','#companies','small'));
    const theme=companyTheme(t);
    if(theme)trail.append(link(theme.title+' →',theme.hash,'small'));
    if(inCybersecurity(t))trail.append(link('Cybersecurity →','#companies?theme=Cybersecurity','small'));
    if(inAI(t))trail.append(link('Five layers of AI →','#ai','small'));
    if(exposures(t).length&&theme?.layer!=='GlobalConflict')trail.append(link('Global Conflict →',conflictHash,'small'));
    if(powerNames.includes(t)&&inAI(t)&&hasPowerGuide())trail.append(powerLink());
    if(state)trail.append(link(state+' →','#evidence-'+t,'status-link issue'));
    const name=box('review-title',heading(book[t].name,1),ratingBadge(s,t));
    const meta=list(ticker(t),small(book[t].theme));
    meta.classList.add('review-byline');
    if(review){
      meta.append(reviewStamp(review),modelDate(t));
    }else if(s){
      meta.append(small('Last rated '+showDate(s.as_of)));
    }else if(studyFor(t)){
      meta.append(small('As of '+showDate(studyDate(profile(t)))));
    }
    main.append(trail,name,meta);
    const quote=marketQuote(t);
    marketHeader(t,s,quote,review);
    appendReviewNotes(main,t,s);
    const story=marketStory(t,s,review);
    if(story?.status==='timing')main.append(box('timing-update',
      el('strong','','Timing changed · '),el('span','','The target uses an earlier timetable. Treat it as historical pending a fresh review. '),
      link('New filing · '+showDate(story.asOf)+' ↗',story.source)));
    if(scan?.missing.includes(t))main.append(p(recovered(t)?'News search recovered at '+scanTime(retry().checked)+'. The last rating stands.':searchReason(),'search-context'));
    const b=briefFor(t,s);
    if(b)main.append(readerGuide(t,s,b,review));
    else appendReviewPlan(main,t,s);
    const robot=robotPartMap(t);
    if(robot)main.append(robot);
    const tie=exposureDetail(t);
    if(tie)main.append(tie);
    const related=companyReports(t);
    if(related)main.append(related);
  }
  function reviewLinks(t,c){
    const bar=box('review-links');
    const shortcuts=[['Target math','.conditional-math'],['Valuation','.valuation-detail'],
      ['Forecast','.forecast-context'],['Fund activity','.fund-activity'],
      ['SEC financials','.financial-metrics'],['Price history','.history-view']];
    const conditional=c.querySelector('.forecast-context')&&conditionalRating(t,'current');
    if(conditional)shortcuts.unshift(['Why '+conditional.rating,'.conditional-rationale']);
    for(const [name,css] of shortcuts){
      const section=c.querySelector(css)||(css==='.conditional-rationale'&&main.querySelector(css));
      if(!section)continue;
      const b=el('button','',name+(section.closest?.('.read-status')?' ↑':' ↓'));
      b.type='button';
      b.addEventListener('click',()=>openAt(section));
      bar.append(b);
    }
    bar.append(link('Evidence →','#evidence-'+t));
    main.append(bar);
  }
  // Approved venues only. A listing never confers research or rating status.
  const listings=new Map([
    ['CRWD',[1535527,'NASDAQ']],['FTNT',[1262039,'NASDAQ']],['OKTA',[1660134,'NASDAQ']],
    ['PANW',[1327567,'NASDAQ']],['RBRK',[1943896,'NYSE']],['SAIL',[2030781,'NASDAQ']],
    ['ZS',[1713683,'NASDAQ']]
  ]);
  function marketQuote(t,compact=false){
    const listing=listings.get(t),study=studyFor(t);
    if(study){
      if(study.ticker!==t||!study.symbol||!study.venue||
         (data.notebook?.[t]?.cik&&data.notebook[t].cik!==study.cik)||
         data.indexScan?.rows?.some(r=>r.tickers?.includes(t)&&r.cik!==study.cik))return;
    }else if(!listing||data.notebook?.[t]?.cik!==listing[0]||data.stockCalls?.[t]?.currency!=='USD'||
       data.indexScan?.rows?.some(r=>r.tickers?.includes(t)&&r.cik!==listing[0])||
       !latest.has(t)||checks[t]!=='checked'||!loop.screened.includes(t)||!validCall(t))return;
    const exchange=study?.venue||listing[1],code=study?.symbol||t,symbol=exchange+':'+code;
    const quote=box('market-quote');
    // TWSE listings are available on the provider's own pages only.
    // Keep the exact exchange and ordinary share in the destination.
    const direct=exchange==='TWSE';
    const caption=box('quote-caption',link(direct?'View '+t+' quote on TradingView ↗':t+' on TradingView ↗',
      'https://www.tradingview.com/symbols/'+exchange+'-'+code+'/'));
    if(!desk&&location.protocol==='https:'){
      if(direct){
        if(!compact)caption.append(el('span','soft','TWSE quotes open on the provider’s site.'));
      }else{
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
        if(!compact)caption.append(el('span','soft','Quote may be delayed'));
      }
    }
    quote.append(caption);
    return quote;
  }
  function marginSummary(t){
    const cik=studyFor(t)?.cik||listings.get(t)?.[0];
    const metrics=statements(t);
    const year=metrics?.ttm, rows=year?.metrics;
    const card=box('market-panel');
    if(cik&&metrics?.cik===cik&&metrics.currency==='USD'&&year?.period&&rows?.revenue){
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
    return card.childElementCount?card:null;
  }
  function stockDecision(t,focused=false){
    const s=validCall(t),review=ratingReviewFor(t,s);
    const text=v=>typeof v==='string'&&v.trim().length>0;
    if(!s){
      const study=studyFor(t);
      if(study)return pendingReview(t,!focused);
      const reasons={closing_price:'The latest close could not be independently confirmed on a dated issuer or exchange page.',
        transaction:'The proposed stock swap ties the outcome to the buyer’s shares. A standalone target would describe only the failed-deal case.',
        financials:'The financial inputs could not be matched to the same period and share basis.',
        verification:'The valuation has not cleared independent review.'};
      return p('Stock rating and price target withheld. '+(reasons[data.valuationGaps?.[t]]||'No verified valuation is available for this review.'),'block small soft');
    }
    const price=v=>v>0&&v<0.01?v.toPrecision(4):v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2});
    const money=v=>s.currency+' '+price(v);
    const summary=focused?list(heading(review?'Valuation behind the rating':'What could change the rating',2)):
      list(el('strong','','12-month price target · Scout model · '+money(s.low)+'–'+price(s.high)));
    if(!review&&text(s.confidence))summary.append(small(s.confidence+' confidence'));
    const reviewed=latest.get(t)?.reviewed;
    const day=v=>new Date(v).toLocaleDateString('sv-SE',{timeZone:'America/Toronto'});
    const stale=studyFor(t)?day(data.asOf)>=s.due:!!scan||loop.pending.includes(t)||loop.gaps.includes(t)||checks[t]!=='checked'||
      (reviewed&&day(reviewed)>s.as_of)||(loop.reviewed&&day(loop.reviewed)>=s.due);
    const panel=focused?box('decision-detail',summary):box('guard',label((review?'Model · ':stale?'Earlier stock decision · ':'Stock decision · ')+s.as_of),summary);
    if(Number.isFinite(s.close)&&text(s.close_date)){
      const move=Number.isFinite(s.upside_pct)?' · Midpoint vs. close '+s.upside_pct.toLocaleString('en-US',{signDisplay:'exceptZero',maximumFractionDigits:1})+'%':'';
      panel.append(small('Review close · '+money(s.close)+' on '+s.close_date+move));
    }
    if(!review){
      const risk={price:'Price',business:'Business',both:'Price and business',none:'None identified'};
      panel.append(focused?reviewReason(s,false):p(s.reason,'block'),
        box('cols',block('Why the price may be wrong',s.edge),block('Main risk',risk[s.risk]||s.risk)),
        box('cols',block('Catalyst · '+s.due,s.trigger),block('What would change the decision',s.exit)));
    }
    const methods=s.methods.map(m=>{
      const detail=block(m.label+' · '+money(m.value),m.calculation);
      if(!review&&text(m.reverse))detail.append(note('What the close implies',m.reverse));
      return detail;
    });
    const details=fold(review?'Valuation, stress case and sources':'Valuation, opposing evidence and sources',box('cols',...methods));
    details.className='valuation-detail';
    details.append(note('12-month point estimate',money(regularTarget(s).target)+' gives the two base methods equal weight before rounding. The lower stress result shows downside separately.'));
    const stress=block('Stress case · '+money(s.stress_low),s.stress);
    if(review)details.append(box('block',stress));
    else{
      if(text(s.expectations))details.append(note('Market expectations',s.expectations));
      details.append(box('cols',stress,block('Evidence against the decision',s.counter)));
      for(const [name,value] of [['Comparison',s.comparison],['Cash',s.cash],['Cost of waiting',s.wait],
                                ['Revision',s.revision],['Reason for the change',s.change_reason]]){
        if(text(value))details.append(note(name,value));
      }
    }
    details.append(box('block',label('Valuation sources'),list(...s.sources.map((u,i)=>
      link((i+1)+' · '+new URL(u).hostname.replace(/^www[.]/,'')+' ↗',u,'small')))));
    panel.append(box('block',details));
    appendStatements(panel,t);
    if(scan&&!studyFor(t))return panel;
    if(stale)return box('block',small('A new valuation is needed before this decision can be used again.'),
      fold('Earlier valuation · '+s.as_of,panel));
    return panel;
  }
  function card(t,focused=false){
    const r=latest.get(t),local=desk?.ideas?.[t];
    const c=box('case');
    if(!focused){
      const s=validCall(t),review=ratingReviewFor(t,s);
      c.append(box('line',list(ticker(t),heading(book[t].name,3),ratingBadge(s,t,review)),small(book[t].theme)));
      if(review)c.append(reviewStamp(review),reviewReason(review,!s),reviewConditions(review));
      appendReviewNotes(c,t,s);
      appendReviewPlan(c,t,s);
    }
    if(focused)appendForecast(c,t,validCall(t));
    c.append(stockDecision(t,focused));
    if(profile(t))c.append(studyContext(t));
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
  const entry=t=>validCall(t)?'rated':conditionalRating(t)?'conditional':candidate(t)?'candidate':'unrated';
  // Only validated decisions can enter a rating filter. Skip stays the published call.
  function ratingKey(t){
    const rating=(validCall(t,'current')||conditionalRating(t,'current'))?.rating;
    return rating==='Buy'?'buy':rating==='Watch'?'watch':rating==='Skip'?'sell':'';
  }
  function ratingCounts(names){
    const counts={rated:0,conditional:0,unrated:0,candidate:0};
    for(const t of names)counts[entry(t)]++;
    return counts.rated+' verified · '+counts.conditional+' conditional · '+counts.unrated+' unrated · '+
      counts.candidate+(counts.candidate===1?' candidate':' candidates');
  }
  function directoryThemes(names){
    return quickCategories.map(theme=>({...theme,count:names.filter(t=>matchesCategory(t,theme)).length}))
      .filter(theme=>theme.count);
  }
  function themeLinks(themes,clearFilters){
    if(!themes.length)return [];
    const all=link('All themes','#companies','all-themes');
    const links=[all,...themes.map(theme=>link((theme.short||theme.title)+' · '+theme.count,theme.hash,'theme-shortcut'))];
    // Keep the original href for sharing and modified clicks. Activating the current theme clears it.
    for(const a of links)a.onclick=event=>{
      if(event.defaultPrevented||event.button>0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||
         (a!==all&&a.getAttribute('href')!==directoryHash()))return;
      event.preventDefault();
      clearFilters();
    };
    return links;
  }
  function directorySearch(input,draw){
    // A keystroke can arrive after the URL changes but before hashchange fires.
    // The older navigation must not clear a query typed for the new category.
    let typedAt=location.hash;
    input.oninput=()=>{typedAt=location.hash;draw();};
    return ()=>{
      if(typedAt!==location.hash)input.value='';
      typedAt=location.hash;
      draw();
    };
  }
  let updateDirectory=null,previousList=null,visit=0;
  function caseList(names,layers=null,themes=[]){
    // Back from a case should restore this tab's last list, including the search.
    // Only an opaque visit number goes in history. Reloads and shared links start clean.
    const saved=previousList&&history.state?.scoutList===previousList.id&&previousList.hash===location.hash?previousList:null;
    previousList=null;
    let layer='',filter=saved?.filter||'all',rating=saved?.rating||'all';
    const decisions=new Map(names.map(t=>[t,ratingKey(t)]));
    const ratings=box('rating-filters');
    ratings.setAttribute('role','group');ratings.setAttribute('aria-label','Filter companies by rating');
    const sellNote=p('Sell shows Scout’s Skip ratings. Skip means passing on a new purchase at the reviewed price. It gives no instruction to sell an existing holding.','sell-note');
    sellNote.id='sell-note';
    for(const title of ['All','Buy','Watch','Sell']){
      const key=title.toLowerCase(),button=el('button','rating-filter',title);
      button.type='button';button.dataset.rating=key;
      if(key==='sell'){
        button.title='Show Skip ratings for new purchases';
        button.setAttribute('aria-describedby',sellNote.id);
      }
      button.append(el('span'));
      button.onclick=()=>{rating=key;draw();};
      ratings.append(button);
    }
    if(layers){
      const filters=box('ai-filters'),context=box('layer-context');
      filters.setAttribute('role','group');filters.setAttribute('aria-label','Filter by layer');
      for(const item of [null,...layers]){
        const key=item?.layer||'';
        const button=el('button','ai-filter',key||'All layers');
        button.type='button';button.dataset.layer=key;
        button.setAttribute('aria-pressed',String(!key));
        button.append(el('span','',String(names.filter(t=>!key||aiLayer(t)===key).length)));
        button.onclick=()=>{
          layer=key;
          for(const b of filters.children)b.setAttribute('aria-pressed',String(b===button));
          context.replaceChildren();
          if(item)context.append(heading(item.question,2),p(item.insight),sourceList(item.sources));
          draw();
        };
        filters.append(button);
      }
      main.append(filters,context);
    }
    const schedules=new Map(names.map(t=>[t,reviewSchedule(t)]));
    const due=t=>schedules.get(t)?.due||latest.get(t)?.due;
    const byDate=(a,b)=>(due(a)||'9999').localeCompare(due(b)||'9999')||a.localeCompare(b);
    const dataRows=box(desk?'case-list offline':'case-list with-quotes'),tools=box('case-tools');
    const models=names.some(t=>validCall(t)||conditionalRating(t)?.valuation);
    if(models)dataRows.className+=' with-models';
    const marketColumns=(quote,target)=>models?[target,quote]:[quote,target];
    dataRows.setAttribute('aria-label','Companies');
    if(Object.keys(themeMap).some(assignment))dataRows.dataset.themeMap='2026-12-31';
    const input=el('input');input.type='search';
    if(layers)input.id='ai-search';
    input.placeholder='Search companies, tickers or ratings';
    input.setAttribute('aria-label','Find a company by name, ticker, theme, role or rating');
    const number=el('span','total-count'),basis=el('span','filter-basis'),meta=box('case-meta',number,basis);
    basis.setAttribute('aria-live','polite');
    const clear=el('button',themes.length?'clear-filters':'reset-rating','Clear filters');
    const shortcuts=themeLinks(themes,clearFilters);
    number.setAttribute('aria-live','polite');
    const directoryIntro=themes.length?Array.from(main.children||[]):[];
    const eventTitle=themes.length?box('event-title'):null;
    const chain=themes.length?chainGuide(names):null;
    const parts=chain?robotPartMap():null;
    const eventBrief=themes.some(theme=>theme.layer==='GlobalConflict')?box('event-brief',
      label('Cuba · December 28, 2026'),
      heading('Who could get paid first?',2),
      p('The US announced a strike on Cuba on December 28. The original eight cases assume no new sales from the strike.'),
      p('Relatives abroad can already pay for phone credit. Food orders need financing. A mine restart takes capital and permits. Companies with direct ties appear first.'),
      fold('How resources and demand could change',
        p('The original Cuba review predates the first US close after the announcement. A stock’s reaction could change the case for buying. The base case assumes existing trade restrictions continue.'),
        box('cols',
          block('Phone credit and food','A working network lets relatives abroad pay for service. At an assumed $0.75 contribution per recharge, IDT needs about 165,300 extra purchases a month to equal 1% of quarterly group operating income. Seaboard needs paid cargo, working cold storage and enough margin to cover the return trip.'),
          block('Energy and agriculture','Cuba produces oil yet imports much of its energy. Fuel shortages can increase demand for food imports while making delivery harder. Reliable power could help sugar mills displace imports before exports grow.')),
        block('Nickel and cobalt','Moa was already disrupted. A funded restart would add supply, potentially weighing on metal prices. Sherritt estimates a restart needs over C$500 million. How much ownership would current shareholders keep?'),
        sourceList([{label:'Initial report',url:'https://apnews.com/article/31f06da8fbbb543007301cf1b18bf8d1'},{label:'US restrictions',url:'https://ofac.treasury.gov/sanctions-programs-and-country-information/cuba-sanctions'},{label:'US trade data',url:'https://www.census.gov/foreign-trade/balance/c2390.html'},{label:'IDT segment results',url:'https://www.sec.gov/Archives/edgar/data/1005731/000143774926039359/idt20261031_10q.htm'},{label:'Cuba energy balance',url:'https://www.olacde.org/wp-content/uploads/2026/12/Panorama-2025-2026_final.pdf'},{label:'Sugar imports',url:'https://wits.worldbank.org/trade/comtrade/en/country/All/year/2025/tradeflow/Exports/partner/CUB/product/170199'},{label:'Moa financing',url:'https://sherritt.com/sherritt-completes-interim-financing-with-ad-hoc-group-of-sherritt-noteholders-and-provides-updates-on-operations-and-financial-position/'}]))):null;
    const conflict=eventBrief?conflictPanel(names,eventBrief):null;
    const cyber=themes.some(theme=>theme.layer==='Cybersecurity')?sectorContext():null;
    let order=saved?.order||'priority';
    const sort=chooser('Sort companies',[['priority',layers?'Verified first':'Pending first'],['due','Earliest deadline'],['alpha','Company A–Z']],order,v=>{order=v;draw();});
    const stage=chooser('Filter companies by status',[['all','All statuses'],['rated','Verified'],['conditional','Conditional'],['unrated','Unrated'],['candidate','Candidates']],filter,v=>{filter=v;draw();});
    const status=t=>scanState(t)||(studyFor(t)?(validCall(t)?'Verified':businessOnly(studyFor(t))?'Filings checked':studyHold(studyFor(t))[0]):publisherFeeds()?'Feeds scanned':scan?'Checked':'Reviewed');
    const row=t=>{
      const s=validCall(t),c=conditionalRating(t),review=ratingReviewFor(t,s),name=book[t].name;
      const cell=(cls,label,value)=>box(cls,el('span','cell-label',label),value);
      const company=link(name,'#review-'+t,'company-name');
      const study=profile(t);
      if(study)company.append(el('span','company-layer',groupLabel(t)+' · '+showDate(studyDate(study))));
      if(individual(t))company.append(el('span','company-layer individual-role'+(companyTheme(t)?' event-role':''),study.role));
      else if(companyTheme(t))company.append(el('span','company-layer event-role',study.role));
      if(c)company.append(el('span','company-layer',c.basis+(study.priceReference?'':' · Price '+showDate(c.priceDate))));
      if(review)company.append(dated('Rating · ',review.asOf,'company-layer rating-date'));
      const ties=exposures(t);
      if(ties.length)company.append(el('span','company-layer conflict-label'));
      if(marketStory(t,s,review)?.status==='timing')company.append(el('span','company-layer timing-label','Timing changed · Recheck target'));
      const money=v=>v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2});
      const span=s?s.currency+' '+money(s.low)+' – '+money(s.high):candidate(t)?'Not valued':
        !c&&study?.holdReason?.includes('domestic trucking, rail and affiliate baking')?'Check how trucking, rail and bakery investments affect earnings':
        !c&&study?.holdReason?.includes('lacked a complete reading record')?'Filing review incomplete. Current SEC figures unverified.':
        study&&!c?studyHold(study)[0]:'Withheld';
      const schedule=schedules.get(t),date=due(t);
      const deadline=schedule?reviewDates(schedule,true):
        box('due',date?dated('Operating test · ',date):el('span','','—'));
      const state=link(status(t),'#evidence-'+t,'status-link'+(scanState(t)||c||(entry(t)==='unrated'&&!businessOnly(study))?' issue':''));
      const evidence=cell('status','Evidence',state);
      if(s?.reason.startsWith('The 12-month range assumes conversion into CrowdStrike shares.'))
        evidence.append(el('span','company-layer','Assumes the CrowdStrike deal closes'));
      for(const {title,detail,showInList} of reviewNotes(t,s)){
        company.append(el('span','company-layer',title));
        if(showInList)evidence.append(el('span','company-layer',detail));
      }
      if(!s&&studyFor(t))state.title=studyHold(study)[1];
      const open=link('View →','#review-'+t,'more-link');open.setAttribute('aria-label','Open '+name+' review');
      const target=s?box('value-range',conditionalTarget(regularTarget(s),true)):
        c?.valuation?box('value-range',conditionalTarget(c.valuation,false,study.targetBasis)):
        cell('value-range',entry(t)==='unrated'?'Why unrated':'12-month model target',el('span','',span));
      return box('case-line'+(s||c?.valuation?' modeled':''),box('case-id',ticker(t),company,ratingBadge(s,t)),
        ...marketColumns(marketQuote(t,true)||small('Quote unavailable'),target),
        deadline,evidence,open);
    };
    const columns=['Company & rating',...marketColumns(desk?'TradingView':'Market quote','12-month model target'),'Next review','Evidence',''];
    const header=box('case-line col-head',...columns.map(k=>el('span','',k)));
    const empty=p('No matches. Choose All, change the filters or clear them to start over.','empty case-empty');
    const visible=new Map();
    dataRows.append(header);
    clear.type='button';
    input.value=saved?.query||'';
    dataRows.onclick=event=>{
      if(event.defaultPrevented||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||
        !event.target.closest('a[href^="#review-"],a[href^="#evidence-"]'))return;
      const id=++visit;
      history.replaceState({scoutList:id},'');
      previousList={id,hash:location.hash,query:input.value,layer,filter,rating,order};
    };
    const refreshSearch=directorySearch(input,draw);
    if(themes.length)updateDirectory=refreshSearch;
    clear.onclick=clearFilters;
    function clearFilters(){
      rating='all';stage.value=filter='all';sort.value=order='priority';input.value='';
      if(layer){main.querySelector('.ai-filter').click();return;}
      if(themes.length&&location.hash!=='#companies')location.hash='#companies';
      else draw();
    }
    function matches(t,q,exact){
      if(exact)return matchesCategory(t,exact);
      if(!q)return true;
      // A full symbol wins over fragments in other company names and roles.
      // Use the directory so filtering the symbol out cannot expose a false match.
      const symbol=q.toUpperCase();
      if(Object.hasOwn(book,symbol))return t===symbol;
      const status=entry(t);
      if(['rated','verified','conditional','unrated','candidate'].includes(q))return status===(q==='verified'?'rated':q);
      const c=conditionalRating(t,'current'),decision=c?.rating||validCall(t,'current')?.rating;
      const kind=status==='rated'?'verified':status;
      if(/^(?:(?:conditional|verified) )?(?:buy|watch|skip|sell)$/.test(q)){
        const requested=q.replace(/sell$/,'skip');
        return requested===decision?.toLowerCase()||requested===(kind+' '+decision).toLowerCase();
      }
      if(q==='individual')return book[t].unthemed===true;
      if(q==='secondary')return book[t].secondary===true;
      const ties=exposures(t);
      const more=ties.map(item=>[exposureText(item),item.sector,areaFor(item,'middle')?'Middle East':''].join(' '));
      if(more.length)more.push('Global Conflict');
      if(ties.some(item=>item.area==='iran')){
        more.push('US Iran US-Iran');
        if(ties.some(item=>item.area==='iran'&&item.sector==='civil'))more.push('Strait of Hormuz');
      }
      if(powerNames.includes(t)&&inAI(t))more.push('solid-state transformers solid state transformers SST power conversion 800 V');
      more.push(partTerms(t));
      return [t,book[t].name,book[t].theme,book[t].focus,profile(t)?.role,kind,...more,
        decision,c?.basis].join(' ').toLowerCase().includes(q);
    }
    function draw(){
      const q=input.value.toLowerCase().trim();
      const theme=themes.find(item=>item.hash===directoryHash()),robotics=theme?.layer==='Robotics';
      const focus=theme?.layer==='GlobalConflict'?selectedFocus():'';
      const relevant=t=>exposures(t).filter(item=>areaFor(item,focus));
      const exact=themes.find(item=>item.layer.toLowerCase()===q||item.title.toLowerCase()===q);
      const available=names.filter(t=>(!theme||matchesCategory(t,theme))&&(!focus||relevant(t).length)&&(!layer||aiLayer(t)===layer)&&
        (filter==='all'||entry(t)===filter)&&matches(t,q,exact));
      const counts={all:available.length,buy:0,watch:0,sell:0};
      for(const t of available)if(decisions.get(t))counts[decisions.get(t)]++;
      for(const button of ratings.children){
        const key=button.dataset.rating;
        button.setAttribute('aria-pressed',String(key===rating));
        button.lastElementChild.textContent=String(counts[key]);
      }
      const matched=rating==='all'?available:available.filter(t=>decisions.get(t)===rating);
      const conditionalBuys=available.filter(t=>decisions.get(t)==='buy'&&entry(t)==='conditional').length;
      basis.textContent=(!counts.buy||!conditionalBuys||!['all','buy'].includes(rating))?'':
        conditionalBuys===counts.buy?(counts.buy===1?'The Buy is conditional':'All '+counts.buy+' Buys are conditional'):
          conditionalBuys+' of '+counts.buy+' Buys are conditional';
      sellNote.hidden=rating!=='sell';
      clear.hidden=!theme&&!layer&&!input.value&&filter==='all'&&rating==='all'&&order==='priority';
      if(themes.length){
        document.title=(theme?.title||main.querySelector('h1').textContent)+' · Thesis Scout';
        for(const node of directoryIntro)node.hidden=!!theme;
        eventTitle.hidden=!theme;
        if(theme){
          const summary=ratingCounts(matched).split(' · ').filter(part=>!part.startsWith('0 ')).join(' · ')||'No matches';
          eventTitle.replaceChildren(heading(theme.title,1),p(summary,'scan-dates'));
          if(theme.note)eventTitle.append(p(theme.note,'theme-note small soft'));
          if(theme.layer==='AI'&&hasPowerGuide())eventTitle.append(powerLink());
          if(!q&&filter==='all'&&['all','buy'].includes(rating)){
            const guide=premiumBrief(theme,focus,available,counts);
            if(guide)eventTitle.append(guide);
          }
        }
        if(conflict)conflict.mount(focus);
        if(cyber)cyber.hidden=theme?.layer!=='Cybersecurity';
        if(chain){
          chain.hidden=!robotics||!!q||filter!=='all'||rating!=='all';
          if(chain.hidden)chain.open=false;
          if(parts){
            parts.hidden=chain.hidden;
            if(parts.hidden)parts.open=false;
          }
        }
        sort.options[0].textContent=focus?'Direct links first':robotics?'Supply chain':'Pending first';
        for(const link of shortcuts){
          if(link.getAttribute('href')===(theme?.hash||'#companies'))link.setAttribute('aria-current','true');
          else link.removeAttribute('aria-current');
        }
      }
      // Surface operating links before broader read-throughs on this filter only.
      const priority=t=>focus?Math.max(0,...relevant(t).map(item=>item.priority)):
        layers&&validCall(t)?3:scan?.pending.includes(t)?2:conditionalRating(t)?1:candidate(t)?-1:0;
      matched.sort((a,b)=>order==='alpha'?book[a].name.localeCompare(book[b].name):
        order==='due'?byDate(a,b):robotics?supplyOrder(a)-supplyOrder(b)||byDate(a,b):
        priority(b)-priority(a)||byDate(a,b));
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
        const context=node.querySelector('.conflict-label');
        if(context&&context.dataset.focus!==(focus||'all')){
          context.dataset.focus=focus||'all';
          context.textContent=(focus?relevant(t):exposures(t)).map(exposureText).join(' / ');
        }
        if(node!==before){
          if(node.parentNode===dataRows&&dataRows.moveBefore)dataRows.moveBefore(node,before);
          else dataRows.insertBefore(node,before);
        }
        previous=node;
      }
      if(!matched.length){
        empty.textContent=rating==='buy'&&studies?.ratingReviews&&available.length&&
          ![...decisions.values()].includes('buy')?
          'No matches. None of the reviewed companies in this directory currently qualifies for Buy. Choose Watch to see what could change a decision.':
          rating==='buy'&&theme&&!q&&filter==='all'&&available.length&&!counts.buy&&counts.watch?
          'No matches. No Buy in this selection. Open a Watch to see the evidence that could change the rating.':
          rating==='buy'&&filter==='rated'?'No matches. There are no verified Buys in this selection. Choose All statuses to include conditional cases.':
          'No matches. Choose All, change the filters or clear them to start over.';
        const reset=el('button','empty-reset','Clear filters');
        reset.type='button';reset.onclick=()=>{clearFilters();input.focus();};
        empty.append(reset);dataRows.append(empty);
      }
    }
    const guide=fold('Rating guide',
      p('Buy means the reviewed price justified entry. Watch means a specific change could make the stock attractive. Skip means the case fell short at that price. The Sell filter groups Skip decisions. These assess new purchases only.'),
      p('Verified means the valuation passed the full review. Conditional means an independent reviewer checked a specific scenario while a requirement for the full rating remains open. A later rating review can change the entry decision using the same dated model and price comparison.'),
      p('A review is required by the original deadline or 90 calendar days after the model date, whichever comes first. If a study already promised an earlier check, that date stays in place when its rating is published. Unrated studies require review within 30 days of the study date. A later milestone remains a separate test. Check for new publications the day after each deadline. Dates use Toronto time.'),
      p('The model target is the estimated price per share in 12 months. Cash + stock shows total value per original share, including merger cash and the estimated value of any remaining shares. Two estimates set the range. Verified targets use the midpoint. Conditional targets use a weighted average of two estimates for the most likely outcome. The bear case has zero weight in the target. Its downside helps judge whether the potential gain is worth the risk.'),
      p('The market narrative explains why investors might pay a different price. Scout links a dated discussion or source and gives a way to test it. It is separate from the valuation, the fund sample and the rating.'),
      p('Test an entry price works in your browser. Where both methods have comparable positive starting figures, it also shows what happens if the multiples implied by your entry hold or fall 10%. The two periods must be about a year apart, within 340 to 469 days. Scout omits this comparison if a forecast is less than half or more than twice its starting figure.'),
      p('The premium test holds the business forecast fixed and moves only the valuation multiples by 10% each way. A higher result shows how sensitive the estimate is. It cannot establish that the stock merits a higher rating.'),
      p('Unrated means there is too little verified evidence for either decision. Open the company to see what is missing. Candidates are research leads. New evidence means a source update needs review. The last dated rating still stands.'));
    guide.className='rating-guide';
    meta.append(clear,guide,el('span','skip-hint','Sell shows Skip ratings.'));
    if(themes.length){
      const shortcutsRow=box('theme-actions',...shortcuts);
      shortcutsRow.setAttribute('role','group');shortcutsRow.setAttribute('aria-label','Quick access by category');
      tools.append(shortcutsRow);
    }
    tools.append(box('case-filters',ratings,box('search-tools',input,stage,sort)),sellNote,meta);
    if(eventTitle)main.append(eventTitle);
    main.append(tools);
    if(conflict)main.append(conflict.summary);
    if(cyber)main.append(cyber);
    if(parts)main.append(parts);
    if(chain)main.append(chain);
    main.append(dataRows);
    const priorLayer=layers&&saved?.layer&&Array.from(main.querySelectorAll('.ai-filter'))
      .find(button=>button.dataset.layer===saved.layer);
    if(priorLayer)priorLayer.click();
    else draw();
  }
  function powerGuide(){
    const guide=el('section','power-guide');
    guide.append(
      box('line',el('span','kicker','AI infrastructure · Dec 31, 2026'),
        box('chips',link('Five layers of AI','#ai'),link('AI companies →','#companies?theme=AI'))),
      heading('Power for AI data centers',1),
      el('p','lead','The grid supplies alternating current (AC). Server chips use direct current (DC). Three designs can deliver 800 volts DC to a server rack. Only one needs a solid-state transformer (SST).')
    );

    const designs=[
      ['sst','Solid-state','Utility supply','Medium-voltage AC','Solid-state transformer','Changes voltage and converts AC to DC',
        'Fast electronic switches let an SST use a smaller transformer. Combining several steps can save floor space. Operators need to know how often the unit fails and how long repairs take.'],
      ['conventional','Conventional','Utility supply','Medium-voltage AC','Transformer and rectifier','Two components share the work',
        'A conventional transformer lowers the AC voltage. A rectifier then converts AC to DC. Operators can keep familiar equipment, but need to compare the space and energy both components use.'],
      ['retrofit','Existing site','Existing power room','480 V AC supply','Rack-side converter','Converts AC to DC beside the servers',
        'An operator can reuse the building’s electrical system and add converters one rack at a time. This requires spare power capacity in the building and space beside the racks.']
    ];
    const modes=box('power-modes'),scene=box('power-scene');
    modes.setAttribute('role','group');
    modes.setAttribute('aria-label','Compare three ways to deliver 800 volts');
    scene.setAttribute('aria-live','polite');
    scene.setAttribute('aria-atomic','true');
    const step=(name,detail)=>box('power-step',el('strong','',name),el('span','',detail));
    const arrow=()=>{
      const mark=el('span','power-arrow','→');
      mark.setAttribute('aria-hidden','true');
      return mark;
    };
    const buttons=designs.map(([key,title],index)=>{
      const button=el('button','',title);
      button.type='button';
      button.dataset.powerMode=key;
      button.addEventListener('click',()=>showDesign(index));
      return button;
    });
    function showDesign(index){
      const [,,supply,input,unit,action,tradeoff]=designs[index];
      buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(index===i)));
      scene.replaceChildren(
        box('power-path',step(supply,input),arrow(),step(unit,action),arrow(),step('800 V DC','The rack lowers the voltage for the chips')),
        el('p','',tradeoff));
    }
    modes.append(...buttons);
    showDesign(0);
    const math=fold('How can doubling the voltage cut heat loss in a cable by 75%?',
      el('p','','Delivering one megawatt of DC power takes 2,500 amps at 400 volts or 1,250 amps at 800 volts. Heat loss equals current squared times resistance. With the same cable resistance, halving the current leaves a quarter of the heat loss.'),
      el('p','','This calculation covers only that cable. All three designs can benefit from the higher voltage. Compare total energy use, installation costs and uptime at the same load.'));
    guide.append(box('panel power-compare',modes,scene,math,
      box('ai-sources',
        link('US Department of Energy, PDF p. 23','https://www.energy.gov/sites/prod/files/2020/07/f76/2020%20Solid%20State%20Power%20Substation%20Technology%20Roadmap.pdf#page=23'),
        link('NVIDIA engineering','https://developer.nvidia.com/blog/building-the-800-vdc-ecosystem-for-efficient-scalable-ai-factories/'),
        link('AEG design, p. 3','https://documents.hammondpowersolutions.com/Documents/Product%20Info/Technical_Articles/HPSTA21-800Vdc-Power-Architecture-for-AI-Factories.pdf#page=3'),
        link('Vertiv rack conversion','https://www.vertiv.com/en-us/about/news-and-events/corporate-news/2026/vertiv-advances-800-vdc-power-architectures-to-support-growing-ai-data-center-demands/'))));

    const companies=box('power-companies');
    function company(symbol,name,exchange,stage,date,evidence,test,...sources){
      const row=el('article','power-company');
      row.dataset.powerSymbol=symbol;
      row.append(
        box('power-name',heading(name,3),box('chips',el('span','ticker',symbol),el('span','small soft',exchange))),
        box('power-evidence',box('chips',el('strong','',stage),el('span','small soft',date)),el('p','',evidence),box('ai-sources',...sources)),
        box('power-test',el('strong','','What to test'),el('p','',test)));
      const t=symbol==='HPS.A'?'HPS.A.TO':symbol;
      if(t!=='VRT'&&profile(t)?.readingVerified===true&&inAI(t)){
        row.firstElementChild.append(link('Open '+symbol+' study →','#review-'+t,'study-jump'));
      }
      companies.append(row);
    }
    company('2308.TW','Delta Electronics','TWSE','Operating site','Jul 2, 2026',
      'Chindata reported commercial operation after 34 tests. Delta helped develop the system that converts 10,000 V AC to 800 V DC.',
      'Does an operator confirm a second site with Delta’s system? How many units did customers pay for?',
      link('Chindata site report','https://www.chindatagroup.com/media/news/533.html'));
    company('ETN','Eaton','NYSE','Customer pilots','Dec 16, 2026',
      'Eaton launched its 15,000 V NeoCore SST with UL certification and reported several customer pilots. A 35,000 V version was still in development.',
      'Does a pilot customer place a repeat production order? Which voltage does the order cover?',
      link('Eaton launch','https://www.eaton.com/us/en-us/company/news-insights/news-releases/2026/eaton-ul-certified-solid-state-transformer-launch.html'),
      link('UL certification','https://ir.ul.com/news/news-details/2026/UL-Solutions-Certifies-First-Medium-Voltage-Solid-State-Transformer-Under-AI-Data-Center-Power-Program/default.aspx'));
    company('VRT','Vertiv','NYSE','Two routes to 800 V','Nov 17, 2026',
      'Vertiv described its 5-megawatt PowerNexus SST and a PowerDirect converter that works with an existing building’s 480 V AC supply.',
      'How many customers order each design? Do SST orders add profit after accounting for other equipment they replace?',
      link('Vertiv designs','https://www.vertiv.com/en-us/about/news-and-events/corporate-news/2026/vertiv-advances-800-vdc-power-architectures-to-support-growing-ai-data-center-demands/'),
      link('Vertiv study →','#review-VRT'));
    company('GEV','GE Vernova','NYSE','Award notice','Oct 28, 2026',
      'GE Vernova said a customer selected its 6-megawatt outdoor SST and contract talks would follow. A separate signed order covered backup power.',
      'At the January 27, 2027 results, does GE Vernova confirm a signed SST contract, completed tests and a delivery date?',
      link('GE Vernova transcript, p. 9','https://www.gevernova.com/sites/default/files/gev_webcast_transcript_10282026.pdf#page=9'),
      link('Results calendar','https://www.gevernova.com/investors/events'));
    company('TSLA','Tesla','Nasdaq','Platform announcement','Nov 30, 2026',
      'Network World reported that Tesla’s Powercore combines an SST, an inverter and circuit protection. Tesla is targeting battery storage, solar projects and data centers.',
      'Does an independent data center order Powercore? How reliably does it operate under a sustained computing load?',
      link('Network World on Powercore','https://www.networkworld.com/article/4254643/tesla-targets-data-center-power-market-with-powercore.html'));
    company('ENPH','Enphase Energy','Nasdaq','Reduced-power test','Dec 10, 2026',
      'Enphase demonstrated conversion from 34,500 V AC to 800 V DC at reduced power. It plans customer pilots in 2027 and expects commercial shipments in 2028.',
      'Can the system sustain a full megawatt? Which customer will test it on site?',
      link('Enphase demonstration','https://www.globenewswire.com/news-release/2026/12/10/3419032/20176/en/enphase-energy-demonstrates-iq-solid-state-transformer-technology-converting-34-5-kv-ac-to-800-vdc-for-ai-data-centers.html'),
      link('Enphase filing','https://www.sec.gov/Archives/edgar/data/1463101/000146310126000101/a2026q3exx991pressrelease.htm'));
    company('WOLF','Wolfspeed','NYSE','Component supplier','May 21, 2026',
      'Wolfspeed described how Amperesand uses its 3,300 V silicon carbide modules to switch power inside an SST.',
      'Does Amperesand order more modules? How much does Wolfspeed supply per installed megawatt?',
      link('Wolfspeed case study','https://www.wolfspeed.com/knowledge-center/article/amperesand-case-study/'));
    company('NVTS','Navitas Semiconductor','Nasdaq','Research prototype','May 5, 2026',
      'Navitas reported that it and EPFL demonstrated a 250-kilowatt SST built with Navitas silicon carbide chips.',
      'Does an equipment maker select these chips for a production model and announce a shipment schedule?',
      link('Navitas results','https://ir.navitassemi.com/news-releases/news-release-details/navitas-semiconductor-announces-first-quarter-2026-financial'));
    company('HPS.A','Hammond Power Solutions','TSX · Class A','Conventional design','Jun 29, 2026',
      'Hammond acquired AEG Power Solutions. AEG pairs a conventional transformer with a rectifier to deliver 800 V DC.',
      'Does a customer order AEG’s 800 V system? How do installation costs and uptime compare with an SST at a similar site?',
      link('Hammond acquisition','https://asia.hammondpowersolutions.com/news/2026/june/hps-completes-acquisition-of-aeg-power-solutions'),
      link('AEG design, p. 3','https://documents.hammondpowersolutions.com/Documents/Product%20Info/Technical_Articles/HPSTA21-800Vdc-Power-Architecture-for-AI-Factories.pdf#page=3'));
    const count=powerNames.filter(t=>profile(t)?.readingVerified===true&&inAI(t)).length;
    guide.append(heading('Nine companies behind the equipment'),
      el('p','soft',(count===9?'All nine have a company study. ':count+' of nine have a company study. ')+
        'Each rating covers the whole business. A prototype, a part and a conventional alternative have different exposure. Look for repeat orders after months at full power.'),companies);
    main.append(guide);
  }
  function aiLayers(){
    const names=Object.keys(book).filter(inAI);
    if(!names.length){
      main.append(heading('Five layers of AI',1),p('No approved companies in this edition.'),link('All companies →','#companies'));return;
    }
    const asOf=names.map(t=>profile(t).asOf).filter(Boolean).sort().at(-1)||studies.asOf;
    const latestReview=names.map(t=>ratingReviewFor(t)?.asOf).filter(Boolean).sort().at(-1);
    main.append(box('case-overview',heading('Five layers of AI',1),link('All companies →','#companies','ai-link')),
      p('Research through '+showDate(asOf)+(latestReview?' · Latest rating review '+showDate(latestReview):'')+' · '+ratingCounts(names),'scan-dates'),
      p('Choose a layer to see how customers spend. Secondary means a smaller or less certain link to AI.','layer-intro'));
    if(hasPowerGuide())main.append(powerLink());
    caseList(names,studies.layers);
  }
  // Use the same visible decisions as Companies. Each listing contributes once,
  // even when it is linked from more than one investment theme below.
  const outlookKeys=['buy','watch','sell','open'];
  const outlookNames=['Buy','Watch','Skip','Unrated'];
  function outlookBook(){
    return Object.keys(book).sort().map(t=>{
      const review=ratingReviewFor(t),call=validCall(t),scenario=!call&&conditionalRating(t);
      return {t,review,key:ratingKey(t)||'open',conditional:!!scenario,
        day:review?.asOf||call?.asOf||call?.as_of||scenario?.asOf,
        price:review?.priceDate||call?.referenceDate||scenario?.priceDate};
    });
  }
  const outlookMix=rows=>outlookKeys.map(k=>rows.filter(r=>r.key===k).length);
  function outlookSpan(values){
    const ds=values.filter(isoDay).sort();
    if(!ds.length)return 'unavailable';
    return showDate(ds[0])+(ds.at(-1)!==ds[0]?' – '+showDate(ds.at(-1)):'');
  }
  function outlookScore(rows){
    const mix=outlookMix(rows),rated=rows.length-mix[3],conditions=rows.filter(r=>r.conditional&&r.key!=='open').length;
    const panel=box('outlook-score',box('line',heading('Decisions at reviewed prices',3),label(rows.length+' listings')));
    const strip=box('outlook-strip');
    strip.setAttribute('aria-hidden','true');
    const keys=box('outlook-counts');
    mix.forEach((n,i)=>{
      for(let j=0;j<n;j++)strip.append(el('span',outlookKeys[i]));
      keys.append(box(outlookKeys[i],el('strong','',n),el('span','',outlookNames[i])));
    });
    panel.append(strip,keys,p(rated+' rated, including '+conditions+' conditional decisions. Each mark represents one listing.','outlook-caption'));
    const latest=rows.filter(r=>r.key!=='open');
    const dates=box('outlook-dates',p('Decisions · '+outlookSpan(latest.map(r=>r.day))),
      p('Reference prices · '+outlookSpan(latest.map(r=>r.price))));
    panel.append(dates);
    return panel;
  }
  function outlookDirectory(rows){
    const all=rows.length,group=el('section','outlook-book');
    group.append(heading('Where the ratings come from'),
      p('These are selected companies in the US, Canada and Taiwan. Each listing counts once. This sample cannot predict an index return.','soft'));
    const body=box('outlook-groups');
    const draw=(name,subset,destination)=>{
      const mix=outlookMix(subset);
      const item=fold('',box('outlook-list'));
      item.className='outlook-drill';
      const summary=item.querySelector('summary'),list=item.querySelector('.outlook-list');
      summary.append(el('strong','',name),...mix.map((count,i)=>{
        const v=el('span',outlookKeys[i],count);v.setAttribute('aria-label',count+' '+outlookNames[i]);return v;
      }));
      item.addEventListener('toggle',()=>{
        if(!item.open||list.childElementCount)return;
        const cap=box('line',small(subset.length+' of '+all+' listings'));
        if(destination)cap.append(link('Open in Companies →',destination));
        list.append(cap);
        for(const [i,key] of outlookKeys.entries()){
          if(!mix[i])continue;
          const links=box('outlook-listings');
          for(const r of subset.filter(x=>x.key===key)){
            const a=link(r.t+(r.conditional?' · Conditional':''),'#review-'+r.t);
            a.title=book[r.t].name;
            links.append(a);
          }
          list.append(box('outlook-subgroup',label(outlookNames[i]+' · '+mix[i]),links));
        }
      });
      body.append(item);
    };
    body.append(box('outlook-columns',el('span','','Research group'),...outlookNames.map(k=>el('span','',k))));
    draw('All companies',rows,'#companies');
    const assigned=new Set();
    for(const group of quickCategories){
      const subset=rows.filter(r=>!assigned.has(r.t)&&matchesCategory(r.t,group));
      subset.forEach(r=>assigned.add(r.t));
      if(subset.length)draw(group.title,subset,group.hash);
    }
    const other=rows.filter(r=>!assigned.has(r.t));
    if(other.length)draw('Individual studies',other);
    group.append(body,small('A Watch needs more evidence or a better price. Skip means passing on a new purchase. Conditional flags an assumption that still needs testing. Unrated means the evidence is incomplete.'));
    return group;
  }

  const outlookFactors={
    use:['Paid usage','More customers using installed capacity would spread equipment costs over more sales.',
      'Idle capacity would leave operators paying for servers before they earn revenue.',
      'Are customers paying for the new capacity yet?'],
    collections:['Customer financing','Quicker payment would free cash to fill the next order.',
      'Longer payment terms would tie up more of the supplier’s cash.',
      'How much cash does the supplier receive when it ships, and how much must it finance?'],
    pricing:['Pricing power','Firm renewal prices would help protect profit as orders grow.',
      'Discounts at renewal could absorb the gains from selling more units.',
      'Will buyers renew at the same price once their current contracts expire?'],
    retention:['Customer trust','More customers renewing would make recurring revenue easier to forecast.',
      'Lost renewals or expensive safeguards could reduce the profit from each account.',
      'Will customers change what they buy, or will the provider absorb higher security costs?'],
    orders:['Repeat orders','Repeat purchases would make the sales forecast less dependent on a single project.',
      'Postponed orders could leave new production lines underused.',
      'Has a buyer committed to another paid order beyond the initial deployment?'],
    costs:['Operating costs','Lower costs could leave more profit from each sale if the savings last.',
      'Rising costs could consume the benefit of higher sales.',
      'After wages, maintenance and investment, how much of each extra sale is left?'],
    access:['Market access','Restored access could bring customers back onto existing capacity.',
      'Restrictions could leave staff and equipment idle while the bills continue.',
      'Can the company redirect its capacity without cutting prices or losing customers?']
  };
  function reportFactor(item){
    const topic=item.subject||item.title||'';
    if(/financing|funding|debt/i.test(topic))return 'collections';
    if(/privacy|breach|fraud|theft|security/i.test(topic))return 'retention';
    if(/flight|export|tariff|charges|regulatory/i.test(topic))return 'access';
    if(/pric|memory|shortage/i.test(topic))return 'pricing';
    if(/labor|workforce|margin/i.test(topic))return 'costs';
    if(/capacity|data center/i.test(topic))return 'use';
    return 'orders';
  }
  function outlookHighlights(row){
    const matches=[...reports,...archive].filter(e=>row.reports.includes(e.id)&&relevant(e));
    const picks=[],used=new Set();
    function add(item,factor,signal){
      if(!item||picks.length===3||used.has(item.id))return;
      picks.push({item,factor,signal});used.add(item.id);
    }
    for(const pick of row.selections)add(matches.find(e=>e.id===pick.id),pick.factor,pick.signal);
    if(!row.reviewed||row.opening){
      // One example per economic question. A topic match alone is never directional.
      const unique=new Set();
      for(const item of matches){
        const factor=reportFactor(item);
        if(!unique.has(factor))add(item,factor,'question');
        unique.add(factor);
      }
    }
    return picks;
  }

  // Each reading is a hypothesis to investigate. Company decisions and price
  // moves never enter the choice, direction or ordering of these questions.
  const discoveryTopics={
    grid:['Grid access','Who can connect large customers sooner?',
      'A large user may pay to get power sooner if it can reduce demand during busy hours. Look for equipment and controls that make those limits enforceable.',
      'Look for repeat paid installations and check how much capacity actually came online.',
      'Customers stay in trials, or new supply makes the service unnecessary.'],
    freight:['Freight','Can existing terminals handle more freight?',
      'Moving more goods through the same terminal could spread rent and equipment costs over more loads. The benefit disappears if every extra load needs another shift.',
      'Compare several weeks of traffic with the cost per shipment at existing terminals.',
      'Traffic reverses, inventories pile up or overtime absorbs the extra revenue.'],
    credit:['Financing','Who can grow without borrowing again?',
      'Examine businesses that must replace debt before customers pay. Higher interest expense could absorb the cash from otherwise profitable growth.',
      'Compare debt due in the next year with cash on hand, customer payments and the cost of new loans.',
      'Funding costs fall, or customers pay up front and eliminate the refinancing need.'],
    compute:['Computing','Who earns money once a site goes live?',
      'Follow the money from installed servers to billable hours. Testing and maintenance suppliers may earn repeat fees if equipment is in daily use.',
      'Compare new installations with paid usage, service orders and collections.',
      'Sites open late or idle capacity keeps service orders low.'],
    memory:['Memory','Can suppliers hold prices after contracts expire?',
      'Look for storage customers ordering again on comparable terms as supply changes. Backlog alone tells us little about the next selling price.',
      'Compare renewed orders, delivered volume and unsold inventory.',
      'Shipments rise only after discounts, or stock builds at distributors.'],
    production:['Factories','Can existing lines take more orders?',
      'Factories with spare capacity can spread fixed costs across more units. Look for shipments to paying customers before assuming orders will raise profits.',
      'Compare repeat orders, production and inventories across at least two releases.',
      'Inventory grows faster than shipments or buyers cancel orders.'],
    energy:['Energy','Where could limited supply create a paying customer?',
      'Trace the cost of moving fuel from production to the user. Storage and transport operators may benefit if customers book capacity for longer.',
      'Check new transport commitments, delivered volumes and the cash required to expand.',
      'Unused capacity rises or expansion costs exceed the fees customers will pay.'],
    consumer:['Households','Do buyers keep coming back?',
      'Look for repeat spending after inflation and for businesses selling more units without deeper discounts.',
      'Compare sales volumes, discounts and collections over another reporting period.',
      'Prices explain the sales growth or customers need more credit to keep buying.'],
    automation:['Automation','Can a trial turn into repeat installations?',
      'Follow the buyer’s cost per completed task. Equipment makers and sensor suppliers could win repeat business if savings survive maintenance and downtime.',
      'Find paid orders at a second site and compare actual operating costs.',
      'Extra technicians or downtime consume the promised savings.'],
    health:['Healthcare','Can care providers serve more patients profitably?',
      'Compare the amount a provider collects for a visit with the cost of staffing it. Extra demand helps only if there are people available to deliver care.',
      'Check staffed capacity, wage growth and payment per visit at the same facilities.',
      'Reimbursement falls or contract labour costs absorb the increase in visits.'],
    security:['Security','Does a new risk lead to a recurring budget?',
      'Look for customers moving from a one-time response to a paid service they renew. Spending can shift to an existing provider even when attacks rise.',
      'Check signed renewals, paid usage and the share of accounts buying additional protection.',
      'Protection is bundled for free or customers stop paying after the initial response.']
  };
  // When the next question depends on the mechanism rather than the industry,
  // let the reviewed operating evidence choose the test and its failure condition.
  const discoveryTests={
    bottleneck:['Will buyers pay to shorten a delay?',
      'Follow the supplier that can bring a project into service earlier. Its customer must save more by starting sooner than the supplier charges.',
      'Compare promised and actual start dates, paid fees and a second installation.',
      'The delay clears on its own, or buyers accept a longer wait instead of paying.'],
    utilization:['Can the same assets earn more?',
      'A company with spare capacity can spread fixed costs over more units. Look for higher volume without a matching increase in people or equipment.',
      'Compare volume, unit costs and spending on new capacity at existing sites.',
      'Overtime or new equipment consumes the added revenue.'],
    renewals:['Will the next order be as profitable?',
      'A new contract can pull demand forward. Follow customers placing repeat orders at prices that still cover service and replacement costs.',
      'Compare renewal prices, order sizes and the cost of fulfilling them.',
      'Customers require deep discounts or buy less after their first order.'],
    adoption:['Does the first installation lead to a second?',
      'A working trial can still be a poor business. Look for customers rolling out the same product at several locations and paying for support.',
      'Verify a follow-on order, cash collected and the cost of installation.',
      'Trials keep expanding without payment or every site needs costly custom work.'],
    costs:['Who can pass rising costs to customers?',
      'Check who absorbs a change in the cost of a key input. Shorter contracts can help a supplier change prices before the cost eats into profits.',
      'Compare the next selling price with the new cost per unit and volumes sold.',
      'Buyers switch suppliers or cancel orders after a price increase.'],
    orders:['Are shipments reaching the final buyer?',
      'A distributor can fill a warehouse long before customers need the product. Follow end sales and compare them with replacement orders.',
      'Check buyer inventories, retail volume and the next round of orders.',
      'Stock keeps building while shipments to customers slow.'],
    cash:['Who is financing the customer?',
      'Growth can tie up cash when a supplier needs to pay workers before the customer pays the invoice. Look for advance payments or faster collections.',
      'Compare customer deposits and overdue invoices with new debt and cash collected.',
      'Customers stretch payments and the supplier has to borrow more to keep growing.'],
    regulation:['Will a new rule create recurring demand?',
      'Identify the buyer with a real deadline and budget. A rule may support repeat spending if the customer must keep proving compliance.',
      'Verify the effective date, signed purchase orders and whether fees recur.',
      'The rule is delayed, customers qualify for an exemption or one purchase is enough.']
  };
  function discoveryReading(idea){
    const [name,question,why,next,risk]=discoveryTopics[idea.topic];
    if(idea.test){
      const [question,why,next,risk]=discoveryTests[idea.test];
      return {name,question,why:idea.direction==='mixed'?'The evidence points in different directions. '+why:why,next,risk};
    }
    const measures=new Set(idea.facts.map(f=>f.measure));
    const specific=idea.direction==='mixed'?'The evidence points in different directions. '+why:
      idea.topic==='grid'&&idea.facts.some(f=>f.measure==='shortfall'&&f.value===16313&&f.period==='2029/2030')&&idea.facts.some(f=>f.measure==='flexible'&&f.url.includes('/ppl-camus-energy-partner-on-flexible-interconnection-for-data-centers/886730/'))?
      'Grid operator PJM sees a future reserve gap. Utility PPL plans to use Camus Energy’s controls to connect data centres sooner by limiting their power use at busy times. We would look for suppliers paid to measure and control that demand.':
      idea.topic==='freight'&&measures.has('rail')&&measures.has('spending')&&idea.facts.every(f=>f.value>0&&['rail','spending'].includes(f.measure))&&idea.facts.some(f=>f.period==='2026-12-26')?
      'Household spending and rail traffic both rose over different periods. A holiday week can mislead. If traffic holds, existing terminals could move more goods without buying more equipment.':
      idea.topic==='credit'&&idea.facts.every(f=>f.measure==='policy'&&f.value>0)?
      'The US and Canadian central banks raised rates. A business that borrows to fill orders may spend more on interest before the customer pays. We would look first for suppliers that get paid up front.':why;
    return {name,question,why:specific,next,risk};
  }
  function discoveryFact(fact){
    const panel=box('discovery-fact');
    const support=fact.effect==='supports';
    const wording=support?'Supporting evidence':'Pressure';
    panel.append(label((fact.primary?'Original release':'Reporting')+' · '+wording));
    const period=fact.period;
    if(fact.unit==='event'){
      panel.append(p(fact.label));
    }else{
      const n=fact.value,plus=n>0&&fact.unit!=='MW'&&fact.measure!=='jobs'?'+':'';
      const unit=fact.unit==='percent'?'%':fact.unit==='bp'?' basis points':' MW';
      const when=period.length===10?showDate(period):period.length===7&&period[5]!=='Q'?
        new Date(period+'-01T12:00:00Z').toLocaleDateString('en-US',{month:'long',year:'numeric',timeZone:'UTC'}):period;
      const detail=fact.measure==='rail'?'week ended '+when:fact.unit==='MW'?'delivery year '+when:when;
      panel.append(el('strong','discovery-number',plus+n.toLocaleString('en-US')+unit),
        p(fact.label+' · '+detail));
      if(fact.measure==='shortfall')panel.append(small('This is a projected gap against a reliability requirement.'+(fact.period==='2029/2030'&&fact.value===16313?' PJM expects to meet demand under normal conditions.':'')));
      if(fact.unit==='bp')panel.append(small('100 basis points equal one percentage point.'));
    }
    const a=link(fact.publisher+' · '+toronto(fact.published)+' ↗',fact.url,'outlook-origin');
    panel.append(a);
    return panel;
  }
  function discoveryPanel(row,lead){
    const market=row?.market;
    const ideas=(market?.ideas||[]).filter(idea=>idea.by>torontoDay());
    const active=ideas.map(discoveryReading);
    const panel=el('section','discovery');
    if(!ideas.length){
      lead.append(p('We look for customers paying to solve an expensive problem. The next step is to check whether the supplier can keep the cash after funding growth.','outlook-intro'));
      panel.append(heading('No active market theme',2),p(market?.ideas?.length?
        'The review dates have passed. Wait for fresh evidence before relying on these leads.':
        'A new lead needs two independent sources, including an official release or grid operator. Check the coverage below.'));
      return panel;
    }
    const credit=ideas.find(i=>i.topic==='credit');
    const grid=ideas.find(i=>i.topic==='grid');
    const combined=credit?.direction==='pressure'&&grid?.direction==='supports'&&
      credit.facts.every(f=>f.measure==='policy'&&f.value>0)&&grid.facts.some(f=>f.measure==='shortfall');
    const opening=combined?'In 2027 we favor businesses that help customers get more out of existing equipment. Power constraints make faster grid connections valuable, while higher borrowing costs make expensive expansion harder to justify.':
      (ideas[0].direction==='pressure'?'Our first concern is ':ideas[0].direction==='mixed'?'The evidence is divided on ':'We’re looking first at ')+
      active[0].name.toLowerCase()+'. '+active[0].next;
    lead.append(p(opening,'outlook-intro'));
    const picker=box('discovery-picker'),body=box('discovery-card');
    picker.setAttribute('role','group');picker.setAttribute('aria-label','Research themes from market evidence');
    body.id='discovery-evidence';body.setAttribute('aria-live','polite');
    const buttons=[];
    const draw=i=>{
      const idea=ideas[i],reading=active[i];
      buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
      const status={supports:'Opportunity to test',mixed:'Conflicting evidence',pressure:'Risk to test'}[idea.direction];
      const left=box('discovery-reason',box('line',label(status),small('Since '+showDate(idea.since))),
        heading(reading.question,2),p(reading.why,'discovery-why'),
        block('Check by '+showDate(idea.by),reading.next),block('What would change our view',reading.risk));
      const right=box('discovery-evidence',...idea.facts.map(discoveryFact));
      body.replaceChildren(left,right);
    };
    for(const [i,reading] of active.entries()){
      const b=el('button','',reading.name);
      b.type='button';b.setAttribute('aria-controls',body.id);b.onclick=()=>draw(i);
      buttons.push(b);picker.append(b);
    }
    draw(0);
    panel.append(picker,body);
    return panel;
  }
  function discoveryCoverage(row){
    const m=row.market;
    const sources=Object.entries(m.coverage),count=sources.filter(([,v])=>v==='checked').length;
    const status={checked:'Current',access:'Access denied','rate-limit':'Rate limited','no-current-items':'No current items',
      unavailable:'Unavailable','invalid-feed':'Invalid response'};
    const results=box('discovery-sources');
    for(const [k,v] of sources)results.append(box('line',p(k),small(status[v])));
    const headline=count+' of '+sources.length+' market feeds current · '+m.screened+' eligible links';
    const copy=row.opening?'The opening research used articles available by the edition cutoff. The feed check was separate from the scheduled run.':
      m.fresh+' links were new, revised or awaiting review. The shortlist favors corrections and a mix of publishers. Only cited articles support the themes.';
    const explanation='The morning scan also reuses company and central bank news. Link counts measure screening. A theme needs two independent sources, including an agency, central bank or grid operator. Stock tips, rating changes and price targets are excluded.';
    const item=fold(headline,p(copy),p(explanation),results);
    item.className='discovery-coverage';
    return item;
  }

  function outlookMorning(){
    const row=publicationIndex?.asOf===data.asOf&&publicationIndex?.outlook2027;
    const area=el('section','outlook-morning');
    if(!row){
      area.append(heading('Morning review unavailable',2),p('This edition has no completed outlook comparison. The company decisions retain their own dates.'),
        link('Check source coverage →','#feed-status'));
      return area;
    }
    const time=el('time','',scanTime(row.through));time.dateTime=row.through;
    const headline=row.opening?'Opening assessment':row.reviewed?'Morning review':'Automatic morning comparison';
    area.append(box('line',heading(headline,2),time));
    const highlights=outlookHighlights(row);
    if(row.market){
      const m=row.market;
      const n=m.ideas.filter(t=>t.since===new Date(row.through).toLocaleDateString('sv-SE',{timeZone:'America/Toronto'})).length;
      const change=!row.reviewed?'No fresh interpretation was submitted. Unreviewed leads remain open.':
        row.opening?'Research started with '+n+' market themes.':
        n?n+' market '+(n===1?'theme was':'themes were')+' added or revised.':
        'No new market theme met the evidence test.';
      const old=m.withdrawn?' '+m.withdrawn+' earlier '+(m.withdrawn===1?'idea was':'ideas were')+' withdrawn or reached the review date.':'';
      area.append(p(change+old,'outlook-take'),discoveryCoverage(row));
    }
    const pieces=[];
    if(row.count)pieces.push(row.count+' new or revised company '+(row.count===1?'report':'reports')+' since '+scanTime(row.since)+'.');
    else pieces.push('No new company reports matched the available feeds.');
    if(highlights.length)pieces.push('These reports guide the next company checks.');
    area.append(small(pieces.join(' ')));
    if(highlights.length){
      const items=box('outlook-highlights');
      for(const {item,factor,signal} of highlights){
        const test=outlookFactors[factor],direction=signal==='supports'?'Supports':signal==='pressure'?'Risk':'Question';
        const subject=item.subject&&item.subject!=='Company coverage'?item.subject:item.kind==='industry'?'Industry outlook':'Company report';
        const story=box('outlook-story',label(test[0]+' · '+direction),
          p(test[signal==='supports'?1:signal==='pressure'?2:3]));
        const source=link(subject+' ↗',item.url,'outlook-origin');
        const meta=small((item.tickers.join(', ')||'Industry')+' · '+item.publisher+' · '+toronto(item.published));
        story.append(source,meta);items.append(story);
      }
      area.append(items);
    }
    const gaps=row.feeds+' of '+row.total+' company feeds had current items.'+(row.filings?'':' SEC index coverage was incomplete.');
    area.append(box('outlook-note',small(gaps),link('Review news →','#news'),link('Source coverage →','#feed-status')));
    if(row.count>row.reports.length)area.append(small('One or more earlier stories changed or expired. Their old interpretations are hidden.'));
    if(row.through!==data.asOf){
      const sameDay=toronto(data.asOf)===toronto(row.through);
      area.append(small('Latest source scan · '+scanTime(data.asOf)+'. '+(sameDay?
        'The evening scan preserves the morning view.':'A newer morning assessment is still outstanding.')));
    }
    area.append(small('The 4:05 a.m. Toronto run reviews the outlook daily. A report can change what we investigate. A rating change needs an independent review.'));
    return area;
  }

  // The industry observations come from the dated sources in the signed reviews.
  // If a citation changes, use the updated observation instead of reusing old figures.
  const outlookCases=[
    {key:'NVDA',date:'2026-11-05',source:'IREN',title:'AI capacity',label:'Will new servers earn their keep?',
      call:'We expect more AI sites to open in 2027. The best evidence for suppliers will be customers paying for the machines and using them soon after delivery.',
      fact:'IREN’s first Horizon site began serving Microsoft. A design change and supplier timing delayed its goal for bringing more capacity online.',
      risk:'If bills take longer to collect while inventory grows, accounting profit can rise faster than cash. That would weaken our view of equipment suppliers.',
      tickers:['NVDA','MSFT','AVGO','2330.TW']},
    {key:'TER',date:'2026-12-09',source:'SEMI',title:'Chip testing',label:'Who gets paid whichever chip wins?',
      call:'More complex chips take longer to test. We see a way to benefit from that bottleneck without having to pick the winning chip designer.',
      fact:'SEMI forecasts 33% growth in worldwide semiconductor test equipment sales in 2027. Teradyne still has to win those orders.',
      risk:'Factories may run existing testers for more hours or buy from a rival. Repeat orders at healthy margins would make new equipment spending more convincing.',
      tickers:['TER','NVDA','AMD','AVGO']},
    {key:'SNDK',date:'2026-12-29',source:'TrendForce',title:'Memory',label:'What happens when contracts reset?',
      call:'We expect storage volumes to grow, with less confidence in the price earned per gigabyte. A supplier can ship many more drives and still miss its profit target.',
      fact:'For early 2027, TrendForce expects overall NAND flash contract prices to fall 3% to 8% from the prior quarter, while prices for enterprise drives hold steady.',
      risk:'Stable prices on the next round of large orders would improve our view. A fall in server drive prices would put more pressure on manufacturers with large fixed costs.',
      tickers:['SNDK','MU','SKHY']},
    {key:'FTNT',date:'2026-12-08',source:'Dell’Oro',title:'Cybersecurity',label:'Will upgrades become renewals?',
      call:'We expect companies to keep paying for protection. The investment case improves when customers renew support and add tools without demanding steep discounts.',
      fact:'Dell’Oro measured a 19% rise in worldwide firewall revenue from a year earlier in the third quarter of 2026.',
      risk:'A burst of hardware sales can flatter growth. If support renewals lag, investors may be paying for recurring profit that never arrives.',
      tickers:['FTNT','PANW','CRWD']},
    {key:'AVAV',date:'2026-07-24',source:'US Army',title:'Drones & robotics',label:'Will trials lead to repeat orders?',
      call:'As more systems enter service, we expect some buyers to spend again on sensors, replacements and maintenance. Follow the component maker as well as the company selling the finished machine.',
      fact:'A US Army unit described using AeroVironment’s Switchblade in training. That gives us a customer observation, with no guarantee of a follow-on order.',
      risk:'A large contract ceiling can mask small purchases. We want deliveries and collections to rise together, without inventory using up the cash.',
      tickers:['AVAV','TDY','AMBA','2049.TW']},
    {key:'BKD',date:'2026-10-01',source:'NIC',title:'Senior housing',label:'Can existing rooms earn more?',
      call:'We expect limited construction to help operators fill existing rooms. An occupied room can contribute more to profit when the building and core staff are already in place.',
      fact:'In the markets NIC tracks, assisted living occupancy rose from 88.3% to 89.1% in the third quarter of 2026. These figures describe the market as a whole.',
      risk:'Staffing, repairs and debt costs could absorb the extra fees. We would want to see higher occupancy and a better operating margin at the same properties.',
      tickers:['BKD']}
  ];

  function outlookThemes(rows){
    const area=el('section','outlook-themes');
    area.append(heading('Company examples'),p('These dated reviews show how we test demand, costs and pricing at individual businesses. Choose one to see the original evidence.','soft'));
    const lookup=new Map(rows.map(r=>[r.t,r])),choices=outlookCases.filter(spec=>lookup.get(spec.key)?.review?.observed);
    if(!choices.length)return null;
    const picker=box('outlook-picker'),body=box('outlook-body');
    picker.setAttribute('role','group');picker.setAttribute('aria-label','Explore the 2027 outlook');
    body.id='outlook-view';body.setAttribute('aria-live','polite');
    const buttons=[];
    const draw=spec=>{
      buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(choices[i]===spec)));
      const r=lookup.get(spec.key),evidence=r.review.observed;
      const fact=evidence.asOf===spec.date&&evidence.publisher===spec.source?spec.fact:evidence.text;
      const source=link(evidence.publisher+' · '+showDate(evidence.asOf)+' ↗',evidence.source,'outlook-origin');
      const evidenceBox=box('outlook-evidence',label('What we know'),p(fact),source);
      const cases=box('outlook-tickers');
      for(const t of spec.tickers){
        const member=lookup.get(t);
        if(!member)continue;
        const a=link('','#review-'+t,'outlook-ticker');
        const rating=outlookNames[outlookKeys.indexOf(member.key)];
        a.title=book[t].name;
        a.append(el('strong','',t),el('span','',(member.conditional?'Conditional ':'')+rating+' →'));
        cases.append(a);
      }
      const trigger=box('outlook-test',label('Scout’s test · '+book[spec.key].name),
        p(r.review.entry),link('Read the company review →','#review-'+spec.key));
      const view=box('outlook-view',heading(spec.label,3),p(spec.call),
        box('outlook-risk',label('What could go wrong'),p(spec.risk)),cases);
      body.replaceChildren(view,box('outlook-proof',evidenceBox,trigger));
    };
    for(const choice of choices){
      const b=el('button','',choice.title);
      b.type='button';b.setAttribute('aria-controls',body.id);
      b.onclick=()=>draw(choice);
      buttons.push(b);picker.append(b);
    }
    draw(choices[0]);
    area.append(picker,body);return area;
  }
  function outlookPrinciples(){
    const section=el('section','outlook-principles');
    section.append(heading('How we decide what is worth owning'));
    const items=[
      ['Start with a paying customer','Follow a customer’s budget from the end product to the parts, equipment and services behind it. Check the story with a buyer, a rival or a filing.'],
      ['Work out what the price assumes','Estimate the most likely cash per share after investment and dilution. Have another reviewer challenge it. Then ask how much growth the reviewed price already assumes.'],
      ['Pay a premium only when it can last','A premium can make sense when customers keep coming back and new sales earn more than the next round of investment costs. We still need a worthwhile gain if growth comes in a little lower.']
    ];
    section.append(box('outlook-steps',...items.map(([title,why],i)=>box('',label('0'+(i+1)),heading(title,3),p(why)))));
    const scenarios=fold('What would make us more optimistic or defensive?',
      box('outlook-paths',
        block('More optimistic','Repeat orders arrive at similar prices, customers pay on time and cash per share grows faster than investment. The case for paying up improves if the share price has not already moved ahead.'),
        block('More defensive','New sites open late, buyers stretch payments and suppliers discount renewals. If cash per share falls as sales grow, we would reduce our estimates and retest the downside.')));
    section.append(scenarios,box('outlook-nav',link('See how research is checked →','#how-research'),link('Explore all companies →','#companies')));
    return section;
  }
  function outlook(){
    const rows=outlookBook(),mix=outlookMix(rows);
    const row=publicationIndex?.asOf===data.asOf&&publicationIndex?.outlook2027;
    const lead=box('outlook-lead',p('Thesis Scout · Investment view','kicker'),heading('2027 Outlook',1));
    const signals=discoveryPanel(row,lead);
    const themes=outlookThemes(rows),ideas=outlookPrinciples(),directory=rows.length?outlookDirectory(rows):null;
    const shortcuts=box('outlook-jump');
    for(const [name,section] of [['Examples',themes],['Philosophy',ideas],['Ratings',directory]]){
      if(!section)continue;
      const jump=el('button','',name+' ↓');jump.type='button';
      jump.addEventListener('click',()=>openAt(section.querySelector('h2')));
      shortcuts.append(jump);
    }
    lead.append(shortcuts);
    main.append(box('outlook-hero',lead),signals,outlookMorning());
    if(themes)main.append(themes);
    main.append(ideas);
    if(directory){
      const verdict=mix[0]===0?'None of the '+(rows.length-mix[3])+' rated companies cleared our Buy threshold at the prices reviewed.':
        mix[0]+' of '+(rows.length-mix[3])+' rated companies cleared our Buy threshold at the prices reviewed.';
      directory.querySelector('.outlook-groups').before(p(verdict+' Each decision comes from a separate company review.','outlook-verdict'),outlookScore(rows));
      main.append(directory);
    }
  }

  function companies(only='',recent=false){
    const all=Object.keys(book);
    if(only){
      reviewHeader(only);
    }else{
      const head=box('case-overview',heading('Investment cases',1));
      if(scan)head.append(scanSummary());
      main.append(head);
      const status=box('directory-status');
      if(studies)status.append(p('US, Canada and Taiwan listings · '+ratingCounts(all),'scan-dates'));
      status.append(small(desk?'Quotes open on TradingView.':'TradingView quotes may be delayed.'));
      if(studies?.ratingReviews)status.append(link('New here? Read the 2027 outlook →','#outlook','outlook-start'));
      if(hasPowerGuide())status.append(powerLink());
      main.append(status);
    }
    const names=all.filter(t=>(!only||t===only)&&(!recent||latest.get(t)?.reviewed===loop.reviewed));
    const themes=only||recent?[]:directoryThemes(names);
    if(!all.length){
      main.append(box('panel hero',heading('No verified cases yet.'),p('Suggest a company privately on the Mac.'),box('block',list(link('How it works','#how','go')))));
    }else if(!names.length)main.append(p('No matching review in this edition.','guard'));
    else if(names.length===1&&!themes.length){
      const c=card(names[0],!!only);
      if(only){organizeReview(only,c);reviewLinks(only,c);}
      main.append(c);
    }
    else caseList(names,null,themes);
  }
  function route(){
    // Keep older links to the original eight studies useful.
    if(location.hash==='#companies?theme=Cuba')history.replaceState(history.state,'',linkToConflict('cuba'));
    if(location.hash==='#companies?theme=Global%20Conflict')history.replaceState(history.state,'',conflictHash);
    // Reuse matching rows and their quote frames on shortcut, clear and Back.
    if(updateDirectory&&(['','#companies'].includes(location.hash)||quickCategories.some(theme=>theme.hash===directoryHash()))){
      updateDirectory();
      return;
    }
    updateDirectory=null;
    const hash=location.hash.slice(1);
    const t=hash.replace(/^(evidence|review)-/,'');
    const valid=Object.hasOwn(book,t);
    const section=Object.hasOwn(methodSections,hash);
    const method=section||['how','how-it-works','workflow'].includes(hash);
    if(method&&main.dataset.page==='how'){
      if(section)openAt(document.getElementById(hash));
      else{main.focus({preventScroll:true});window.scrollTo(0,0);}
      return;
    }
    const power=hash==='ai-power'&&hasPowerGuide();
    const page=hash==='outlook'?'outlook':hash==='ai'||power?'ai':['news','updates','open-checks'].includes(hash)?'news':method?'how':hash==='sources'||hash==='feed-status'||hash.startsWith('evidence-')?'sources':'companies';
    for(const a of document.querySelectorAll('nav a')){
      if(a.getAttribute('href')==='#'+page)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
    }
    main.replaceChildren();
    main.dataset.page=valid&&page==='companies'?'review':page;
    if(!valid&&/^(evidence|review)-/.test(hash)){
      main.append(heading('Listing unavailable',1),
        p('This listing is outside the current directory. Scout covers US, Canadian and Taiwanese listings.'),
        link('View all companies →','#companies','ai-link'));
    }else if(page==='outlook')outlook();
    else if(page==='how')walkthrough();
    else if(power)powerGuide();
    else if(page==='ai')aiLayers();
    else if(page==='news')news();
    else if(page==='sources')proof(valid?t:selected);
    else companies(valid?t:'',!scan&&hash==='reviewed');
    if(!updateDirectory)document.title=main.querySelector('h1').textContent+' · Thesis Scout';
    const target=section||hash==='open-checks'?document.getElementById(hash):null;
    if(target)openAt(target);
    else window.scrollTo(0,0);
  }
  async function start(){
    const response=await fetch('./data.json',{cache:'no-store'});
    if(!response.ok)throw Error('Unavailable');
    const next=await response.json();
    if(next.generation!=='segments-v1'||!next.resetAt||!next.universe||!next.reviewLoop?.materials?.checks)throw Error('Edition mismatch');
    data=next;loop=data.reviewLoop;checks=loop.materials.checks;
    scan=loop.scope==='incremental'?loop.scan:null;
    if(loop.scope==='incremental'&&![1,2,3].includes(scan?.version))throw Error('Unknown scan version');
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
    const panel=publicationIndex?.issuerStudies;
    if(panel&&publicationIndex.asOf===data.asOf&&panel.resetAt===data.resetAt){
      studies=panel;
      for(const [t,r] of Object.entries(studies.profiles)){
        if(!Object.hasOwn(book,t)&&r.ticker===t){
          const item=assignment(t);
          const focus=(item?.focus||'')+(t==='VRT'&&item?' SST solid-state transformers solid state transformers 800 V DC':'');
          book[t]={name:r.name,theme:groupLabel(t)+' · '+r.role,focus,
            unthemed:individual(t)&&!item,secondary:!!item?.secondary};
        }
      }
    }
    for(const item of qualityRows(next))(ids.has(item.id)?reports:archive).push(item);
    selected=Object.keys(book)[0];
    edition.textContent=(desk?'Mac · ':'')+(scan?'Scanned '+toronto(data.asOf):loop.reviewed?'Reviewed '+toronto(loop.reviewed):'New cycle · '+toronto(data.resetAt));
    document.querySelector('.skip')?.addEventListener('click',event=>{
      event.preventDefault();main.focus();main.scrollIntoView({block:'start'});
    });
    window.addEventListener('hashchange',route);route();
    keepReviewDatesCurrent();
  }
  start().catch(()=>{
    edition.textContent='Edition unavailable';
    main.replaceChildren(heading('Research could not be loaded.',1),p('Refresh the page to check for a matching edition. Earlier results are hidden.'));
  });
})();
