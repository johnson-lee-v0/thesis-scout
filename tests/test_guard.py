"""Offline publication-boundary tests. No real keys or account data."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import guard


class PublicationTest(unittest.TestCase):
    def test_component_guide_links_are_exact_and_display_only(self):
        path=Path(guard.__file__).parent/"web"/"app.js"
        js=path.read_bytes()
        guard.inspect("web/app.js",js)
        for part in (b"Planetary roller screw",b"Frameless torque motor",
                     b"Harmonic reducer",b"Six-axis force sensor",b"Neodymium magnet"):
            self.assertIn(part,js)
        ref=b"https://www.hiwin.tw/news_content.aspx?newsID=25598"
        self.assertIn(ref,js)
        for other in (ref[:-1]+b"4",ref+b"&extra=1",ref.replace(b"hiwin.tw",b"example.org")):
            with self.assertRaises(guard.Blocked):
                guard.inspect("web/app.js",js.replace(ref,other))
        self.assertFalse(guard.research_link(ref.decode()))
        with self.assertRaises(guard.Blocked):
            guard.inspect("snapshot.json",b'["'+ref+b'"]')

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.site = self.root / "artifact"
        self.source = self.root / "checkout"
        for base, names in [(self.site, guard.SITE), (self.source, guard.SOURCE)]:
            for name in names:
                path = base / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text("{}" if path.suffix == ".json" else "Public")
        self.payload = self.site / "data.json"

    def test_expected_manifest(self):
        (self.source / ".git").mkdir()
        self.assertEqual(guard.scan(self.site, "site"), len(guard.SITE))
        self.assertEqual(guard.scan(self.source, "source"), len(guard.SOURCE))
        with self.assertRaises(guard.Blocked):
            guard.scan(self.source, "site")
        self.payload.unlink()
        with self.assertRaises(guard.Blocked):
            guard.scan(self.site, "site")

    def test_unexpected_paths_and_links(self):
        for base, mode in [(self.source, "source"), (self.site, "site")]:
            for name in [".env", "leak.log", ".secrets", "decisions.sqlite3", "a.zip", "index.html.map"]:
                path = base / name
                path.touch()
                with self.assertRaises(guard.Blocked):
                    guard.scan(base, mode)
                path.unlink()
        outside = self.root / "outside"
        outside.write_text("{}")
        self.payload.unlink()
        self.payload.symlink_to(outside)
        with self.assertRaises(guard.Blocked):
            guard.scan(self.site, "site")
        self.payload.unlink()
        os.link(outside, self.payload)
        with self.assertRaises(guard.Blocked):
            guard.scan(self.site, "site")
        (self.source / ".git").symlink_to(self.root)
        with self.assertRaises(guard.Blocked):
            guard.scan(self.source, "source")

    def test_widget_is_for_display_only(self):
        for url in guard._DISPLAY:
            guard.inspect("web/app.js", ("const example='"+url+"';").encode())
            with self.assertRaises(guard.Blocked):
                guard.inspect("data.json", ('{"source":"'+url+'"}').encode())
            for suffix in ("other/", "?tracking=yes"):
                with self.assertRaises(guard.Blocked):
                    guard.inspect("web/app.js", (url+suffix).encode())
        html=(guard.Path(guard.__file__).parent/"web/index.html").read_text()
        self.assertIn("script-src 'self'",html)
        self.assertIn("connect-src 'self'",html)
        self.assertIn("frame-src "+next(x for x in guard._DISPLAY if 'single-quote' in x)+";",html)
        js=(guard.Path(guard.__file__).parent/"web/app.js").read_text()
        for url in guard._DISPLAY:
            self.assertEqual(js.count(url),1)
        self.assertIn("if(!desk&&location.protocol==='https:')",js)
        self.assertIn("frame.referrerPolicy='no-referrer'",js)
        self.assertIn("frame.setAttribute('sandbox'",js)
        self.assertNotIn("frame.contentWindow",js)
        self.assertNotIn("frame.contentDocument",js)
        self.assertIn("12-month price target · Scout model",js)
        self.assertIn("box('review-title',heading(book[t].name,1),ratingBadge(s,t))",js)
        self.assertIn("box('case-id',ticker(t),company,ratingBadge(s,t))",js)
        self.assertIn("'stock-rating is-'",js)

    def test_list_reuses_the_checked_quote_and_current_source_notes(self):
        js=(guard.Path(guard.__file__).parent/"web/app.js").read_text()
        self.assertIn("marketQuote(t,true)",js)
        self.assertIn("const quote=marketQuote(t);",js)
        self.assertEqual(js.count("el('iframe')"),1)
        self.assertIn("frame.loading='lazy'",js)
        self.assertIn("data.notebook?.[t]?.cik!==listing[0]",js)
        self.assertIn("checks[t]!=='checked'",js)
        self.assertNotIn("Google News",js)
        self.assertNotIn("EV/EBITDA",js)

    def test_ai_and_companies_share_verified_decisions_and_rows(self):
        root = Path(guard.__file__).parent / "web"
        self.assertIn('href="#ai"', (root / "index.html").read_text())
        js = (root / "app.js").read_text()
        study = js.split("function aiLayers(){", 1)[1].split("function companies(", 1)[0]
        self.assertIn("page==='ai')aiLayers()", js)
        self.assertIn("caseList(names,studies.layers)", study)
        self.assertIn("else caseList(names,null,themes)", js)
        self.assertIn("const names=Object.keys(book).filter(inAI)",study)
        self.assertIn("if(companyTheme(t))company.append(el('span','company-layer event-role',study.role))",js)
        self.assertIn("updateDirectory=null",js)
        for group in ("cuba", "citrini"):
            self.assertNotIn('href="#'+group+'"',(root/"index.html").read_text().lower())
        self.assertEqual(js.count("box('case-id'"),1)
        self.assertIn("study.stage!=='reviewed'",js)
        self.assertIn("panel.resetAt===data.resetAt",js)
        self.assertIn("sourceList(row.sources)", js)
        self.assertIn("button.dataset.layer", js)
        for forbidden in ("stockCalls", "ratingBadge(", "innerHTML", "fetch(", "aiResearch"):
            self.assertNotIn(forbidden, study)

    def test_company_shortcuts_use_exact_membership_and_only_available_groups(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helpers=js[js.index("  let studies=null;"):js.index("  const studyFor=")]
        helpers+=js[js.index("  function directoryThemes("):js.index("  let updateDirectory=")]
        match=js.index("    function matches(")
        helpers+=js[match:js.index("    function draw(){",match)]
        subprocess.run(["node","-e",helpers+"""
            const assert=require("node:assert/strict");
            const data={universe:{}};
            const names=['A','IDT','C','D','E'];
            const links=()=>directoryThemes(names).map(t=>[t.hash,t.count]);
            assert.deepEqual(links(),[]);
            studies={layers:[{layer:'Compute'}],profiles:{
              A:{layer:'Compute',role:'Citrini'},IDT:{layer:'Cuba'},
            }};
            const aiLink=['#companies?theme=AI',1],cyberLink=['#companies?theme=Cybersecurity',1];
            assert.deepEqual(links(),[aiLink]);
            const globalLink=['#companies?theme=GlobalConflict',1];
            const idt={layer:'Cuba',ticker:'IDT',venue:'NYSE',symbol:'IDT',cik:1005731,readingVerified:true};
            studies.profiles.IDT=idt;
            assert.deepEqual(links(),[aiLink,globalLink]);
            for(const patch of [{layer:'Individual'},{ticker:'OTHER'},{venue:'OTHER'},{symbol:'IDTX'},{cik:1},{readingVerified:false}]){
              studies.profiles.IDT={...idt,...patch};
              assert.deepEqual(links(),[aiLink]);
            }
            studies.profiles.IDT=idt;
            data.universe={E:{theme:'Cybersecurity'},D:{theme:'Security'},F:{theme:'Cybersecurity'}};
            Object.assign(studies.profiles,{C:{layer:'Citrini'},D:{layer:'Citrini'}});
            assert.deepEqual(links(),[aiLink,cyberLink,globalLink,['#companies?theme=Citrini',2]]);
            const [ai,cyber,cuba,citrini]=directoryThemes(names);
            assert.deepEqual(names.filter(t=>matches(t,'ai',ai)),['A']);
            assert.deepEqual(names.filter(t=>matches(t,'cybersecurity',cyber)),['E']);
            assert.deepEqual(names.filter(t=>matches(t,'global conflict',cuba)),['IDT']);
            assert.equal(groupLabel('IDT'),'Global Conflict');
            assert.equal(exposures('IDT')[0].area,'cuba');
            assert.deepEqual(names.filter(t=>matches(t,'citrini',citrini)),['C','D']);
            assert.equal(groupLabel('C'),'Citrini');
            assert.equal(groupLabel('A'),'AI · Compute');
            names.push('F');
            studies.profiles.F={layer:'Individual',role:'Operator'};
            studies.layers.push({layer:'Citrini'},{layer:'Cuba'},{layer:'Individual'});
            assert.equal(groupLabel('F'),'Individual');
            assert.equal(companyTheme('F'),undefined);
            assert.deepEqual(names.filter(inAI),['A']);
            delete studies.profiles.IDT;
            assert.deepEqual(links(),[aiLink,cyberLink,['#companies?theme=Citrini',2]]);
        """],check=True)

    def test_ai_disclosure_precedes_research_even_without_scripts(self):
        root=Path(__file__).resolve().parents[1]
        readme=(root/"README.md").read_text(encoding="utf-8")
        html=(root/"web/index.html").read_text(encoding="utf-8")
        first="These opinions, ratings and valuations are generated by OpenAI’s GPT-6.3 Astra models."
        warning="They are not investment advice."
        self.assertIn("> [!WARNING]\n> **"+first+" "+warning+"**", readme.split("**Would",1)[0])
        self.assertEqual(html.count('class="ai-disclosure"'),1)
        banner=html.split('<aside class="ai-disclosure"',1)[1].split('</aside>',1)[0]
        self.assertIn(first+" <strong>"+warning+"</strong>",banner)
        self.assertLess(html.index(banner),html.index("<main "))

    def test_iran_filter_checks_the_specific_listing_and_keeps_other_conflicts(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        code=js[js.index("  let studies=null;"):js.index("  function exposureSources(")]
        subprocess.run(["node","-e",code+"""
            const assert=require('node:assert/strict');
            const location={hash:'#companies?theme=GlobalConflict&focus=iran'};
            assert.equal(selectedFocus(),'iran');
            assert.equal(directoryHash(),conflictHash);
            location.hash+='-other';
            assert.equal(selectedFocus(),'');
            studies={profiles:{}};
            for(const [ticker,[venue,cik,layer,symbol=ticker]] of Object.entries(conflictCases)){
              studies.profiles[ticker]={ticker,venue,cik,layer,symbol,readingVerified:true};
            }
            const names=key=>Object.keys(studies.profiles).filter(t=>exposures(t).some(x=>areaFor(x,key))).sort();
            const expected='2330.TW AAL AVAV CCL CF CME CVE.TO LHX LMT NOC PL RTX SPCX'.split(' ');
            assert.deepEqual(names('iran'),expected);
            assert.deepEqual(names('cuba'),'AAL CCL IDT LHX LMT RTX S.TO SEB'.split(' '));
            assert.deepEqual(names('israel'),['RTX']);
            assert.deepEqual(names('middle'),expected);
            assert.equal(names('all').length,22);
            assert.deepEqual(exposures('ORLY'),[]);
            for(const t of ['CF','CME']){
              assert.equal(studies.profiles[t].layer,'Individual');
              assert.equal(exposures(t)[0].sector,'civil');
              assert.equal(exposures(t)[0].refs[0][1],'iran'+t);
            }
            for(const t of expected){
              const row=studies.profiles[t];
              const links=exposures(t).filter(x=>x.area==='iran');
              assert.equal(links.length,1);
              assert.ok(links[0].refs.length>0);
              for(const [label,key] of links[0].refs)assert.ok(label&&Object.hasOwn(evidenceLinks,key));
              for(const change of [{cik:0},{symbol:'ADR'},{venue:'INVALID'},{ticker:'OTHER'},
                  {layer:'OTHER'},{readingVerified:false},{readingVerified:1}]){
                studies.profiles[t]={...row,...change};
                assert.deepEqual(exposures(t),[]);
              }
              studies.profiles[t]=row;
            }
            assert.deepEqual(exposures('TSM'),[]);
            assert.deepEqual(exposures('CVE'),[]);
        """],check=True)

    def test_conflict_source_keys_and_links_are_bound_even_on_existing_hosts(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        raw=js.split("const evidenceLinks=",1)[1].split(";",1)[0]
        links=json.loads(raw)
        parts=set('rrxs rrxm hwt delta novs novm mp mog cw usar neo cwpl neoNd usarQ'.split())
        gulf=set(('iranNews iranFlow iranRoute iranStocks iranMotor iranGulf iranOrder iranLaser '
                  'iranCost iranAir iranSea iranPrice iranWafer iranGrid iranNetwork iranAccess iranCF iranCME iranCF2 iranCME2 iranSafety iranInventory iranFuel iranFertilizer iranContracts').split())
        self.assertTrue((parts|gulf)<=links.keys())
        import hashlib
        rows=[links[k] for k in ('iranSafety','iranInventory')]
        self.assertEqual({int.from_bytes(hashlib.sha256(x.encode()).digest(),'big') for x in rows}, guard._THEME_NOTICES)
        self.assertLess(guard._THEME_NOTICES,guard._THEME_REFERENCES)
        for notice in rows:
            guard.inspect('web/app.js',notice.encode())
            with self.assertRaises(guard.Blocked):
                guard.inspect('data.json',json.dumps({'item':notice}).encode())
            for altered in (notice.split('?')[0],notice.split('=')[0]+'=3',notice+'-other',notice+'&v=1'):
                with self.assertRaises(guard.Blocked):
                    guard.inspect('web/app.js',altered.encode())
        self.assertEqual(len(links.keys()-parts-gulf),27)
        for key in parts|gulf:
            with self.assertRaises(guard.Blocked):
                guard.inspect("web/app.js",js.replace(links[key],links[key]+"-other").encode())
        self.assertEqual(len(set(links.values())),len(links))
        self.assertTrue(links["bksySec"].startswith("https://www.sec.gov/"))
        guard._context_links(js)
        for edit in (js.replace(raw,"{}"),js.replace("const evidenceLinks=",""),
                     js.replace(links["bksySec"],links["planetQ"]),js+js,
                     js.replace(links["star"],links["star"]+"?other")):
            with self.assertRaises(guard.Blocked):
                guard.inspect("web/app.js",edit.encode())

    def test_theme_references_are_exact_and_preserve_existing_data_permissions(self):
        import hashlib
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        found=set()
        for m in guard.URL.finditer(js):
            raw=m[0]
            key=int.from_bytes(hashlib.sha256(raw.encode()).digest(),"big")
            if key not in guard._THEME_REFERENCES:
                continue
            found.add(key)
            guard.inspect("web/app.js",raw.encode())
            # One issuer release already belongs to a study. Display approval
            # cannot add a source to the existing research citation set.
            if not guard.research_link(raw):
                with self.assertRaises(guard.Blocked):
                    guard.inspect("data.json",json.dumps({"item":raw}).encode())
            for change in (raw+"-other",raw+"?ref=new",raw.replace("https:","http:")):
                with self.assertRaises(guard.Blocked):
                    guard.inspect("web/app.js",change.encode())
        self.assertEqual(found,guard._THEME_REFERENCES)
        self.assertTrue(found)

    def test_approved_links_apply_to_one_verified_listing_without_altering_its_study(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helpers=js[js.index("  let studies=null;"):js.index("  const studyFor=")]
        subprocess.run(["node","-e",helpers+"""
            const assert=require('node:assert/strict'),data={universe:{}};
            assert.equal(hasPowerGuide(),false);
            const profiles={};
            studies={layers:['Chips','Infrastructure','Applications'].map(layer=>({layer})),profiles};
            for(const [ticker,item] of Object.entries(themeMap)){
              const {symbol,venue,cik}=item;
              const original=Object.freeze({ticker,layer:'Individual',symbol,venue,cik,readingVerified:true});
              profiles[ticker]=original;
              assert.equal(assignment(ticker),item);
              assert.equal(aiLayer(ticker),item.layer||'');
              assert.deepEqual(quickCategories.filter(g=>matchesCategory(ticker,g)).map(g=>g.layer),[item.theme]);
              assert.equal(groupLabel(ticker).includes('Secondary'),!!item.secondary);
              assert.equal(profiles[ticker],original);
              for(const patch of [{readingVerified:false},{symbol:'A'},{venue:'OTHER'},{ticker:'B'},{cik:0},{layer:'Cuba'}]){
                profiles[ticker]={...original,...patch};
                assert.equal(assignment(ticker),null);
              }
              profiles[ticker]=original;
            }
            assert.equal(hasPowerGuide(),true);
            assert.equal(supplyChain[supplyOrder('SONY')],'Vision');
            assert.equal(supplyChain[supplyOrder('UBER')],'Platforms');
            studies.layers=[];
            assert.equal(hasPowerGuide(),false);
            assert.equal(inAI('VRT'),false);
            assert.equal(inCybersecurity('FFIV'),true);
            studies=null;
            assert.equal(hasPowerGuide(),false);
        """],check=True)
        self.assertIn("hash==='ai-power'&&hasPowerGuide()",js)
        guide=js.split("  function powerGuide(){",1)[1].split("  function aiLayers(){",1)[0]
        self.assertIn("link('Vertiv study →','#review-VRT')",guide)
        for token in ("fetch(","innerHTML","validCall(","conditionalRating(","marketQuote(","ratingBadge("):
            self.assertNotIn(token,guide)

    def test_robotics_directory_uses_explicit_membership_and_chain_order(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helpers=js[js.index("  let studies=null;"):js.index("  const studyFor=")]
        helpers+=js[js.index("  function directoryThemes("):js.index("  let updateDirectory=")]
        pos=js.index("    function matches(")
        helpers+=js[pos:js.index("    function draw(){",pos)]
        subprocess.run(["node","-e",helpers+"""
            const assert=require('node:assert/strict');
            const data={universe:{}},names=['C','B','D','A','E','F'];
            studies={layers:[{layer:'Compute'}],profiles:{
              A:{layer:'Compute',role:'Robotics'},
              B:{layer:'Robotics',role:'Motion · Drives'},
              C:{layer:'Robotics',role:'Sensors · Lidar'},
              D:{layer:'Robotics',role:'Drones · Aircraft'},
              E:{layer:'Individual',role:'Robotics'},
              F:{layer:'Robotics',role:'Robots · Assembly'}
            }};
            const [ai,robots]=directoryThemes(names);
            assert.deepEqual([robots.hash,robots.title,robots.count],['#companies?theme=Robotics','Robotics & drones',4]);
            assert.deepEqual(names.filter(inAI),['A']);
            const group=names.filter(t=>matches(t,'robotics',robots));
            assert.deepEqual(group,['C','B','D','F']);
            assert.deepEqual(group.sort((a,b)=>supplyOrder(a)-supplyOrder(b)),['D','F','B','C']);
            assert.equal(companyTheme('A'),undefined);
            assert.equal(companyTheme('E'),undefined);
            assert.deepEqual(directoryThemes(['A','E']).map(a=>a.hash),[ai.hash]);
        """],check=True)

    def test_all_themes_and_active_shortcut_both_clear_combined_filters(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helpers=js[js.index("  const conflictHash="):js.index("  const association=")]
        helpers+=js[js.index("  function themeLinks("):js.index("  let updateDirectory=")]
        helpers+=js[js.index("    function clearFilters("):js.index("    function matches(")]
        subprocess.run(["node","-e",helpers+"""
            const assert=require("node:assert/strict");
            const link=(label,href,cls)=>({label,href,cls,getAttribute:key=>key==='href'?href:null});
            const themes=[{hash:'#companies?theme=AI',title:'AI',count:1},
                          {hash:conflictHash,title:'Global Conflict',count:13}];
            const [all,ai,global]=themeLinks(themes,clearFilters),location={};
            const input={},stage={},sort={},layer='';
            let rating,filter,order,draws=0;
            const draw=()=>draws++;
            const click=(link,extra={})=>{
              let prevented=false;
              link.onclick({...extra,preventDefault(){prevented=true}});
              return prevented;
            };
            assert.deepEqual([all.label,all.href,all.cls],['All themes','#companies','all-themes']);
            assert.deepEqual(themeLinks([],clearFilters),[]);
            for(const [target,hash] of [[all,ai.href],[ai,ai.href],[all,'#companies'],[global,linkToConflict('satellite')],[all,linkToConflict('cuba')]]){
              location.hash=hash;
              rating='buy';stage.value=filter='conditional';sort.value=order='alpha';input.value='example';
              assert.equal(click(target,{metaKey:true}),false);
              assert.equal(rating,'buy');
              assert.equal(click(target),true);
              assert.equal(location.hash,'#companies');
              assert.deepEqual([rating,filter,stage.value,order,sort.value,input.value],
                               ['all','all','all','priority','priority','']);
              assert.equal(ai.href,themes[0].hash);
              assert.equal(click(ai),false);
            }
            assert.equal(draws,1);
        """],check=True)

    def test_search_typed_after_reset_survives_the_pending_hash_change(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helper=js[js.index("  function directorySearch("):js.index("  let updateDirectory=")]
        subprocess.run(["node","-e",helper+"""
            const assert=require("node:assert/strict");
            const location={hash:'#companies?theme=AI'},input={value:'MSFT'};
            const states=[],refresh=directorySearch(input,()=>states.push(input.value));
            location.hash='#companies';
            input.value='UBER';
            input.oninput();
            refresh();
            assert.deepEqual(states,['UBER','UBER']);
            location.hash='#companies?theme=Cybersecurity';
            refresh();
            assert.equal(input.value,'');
            input.value='FTNT';
            input.oninput();
            location.hash='#companies?theme=AI';
            refresh();
            assert.deepEqual(states,['UBER','UBER','','FTNT','']);
        """],check=True)

    def test_rating_filters_keep_status_and_do_not_invent_new_calls(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helpers=js[js.index("  const entry=t=>"):js.index("  function ratingCounts(")]
        match=js.index("    function matches(")
        helpers+=js[match:js.index("    function draw(){",match)]
        subprocess.run(["node","-e",helpers+"""
            const assert=require("node:assert/strict");
            const tickers=['A','B','C','D','E','F','G','H'];
            const checked={A:{rating:'Buy'},B:{rating:'Watch'},C:{rating:'Skip'}};
            const assumed={D:{rating:'Buy'},E:{rating:'Watch'},F:{rating:'Skip'}};
            const validCall=t=>checked[t],conditionalRating=t=>assumed[t],candidate=t=>t==='H';
            const book=Object.fromEntries(tickers.map(t=>[t,{name:'Watch Systems',theme:'Buy'}]));
            const profile=t=>null;
            assert.deepEqual(tickers.map(ratingKey),['buy','watch','sell','buy','watch','sell','','']);
            assert.deepEqual(tickers.map(entry),['rated','rated','rated','conditional','conditional','conditional','unrated','candidate']);
            const find=q=>tickers.filter(t=>matches(t,q));
            assert.deepEqual(find('watch'),['B','E']);
            assert.deepEqual(find('buy'),['A','D']);
            assert.deepEqual(find('conditional buy'),['D']);
            assert.deepEqual(find('sell'),['C','F']);
            assert.deepEqual(find('verified sell'),['C']);
            assert.deepEqual(find('conditional skip'),['F']);
            assert.deepEqual(find('skip'),find('sell'));
            assert.equal(checked.C.rating,'Skip');
            assert.equal(assumed.F.rating,'Skip');
        """],check=True)

    def test_statement_fallback_for_unbound_previews_and_date_mismatch(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helper=js[js.index("  function statements("):js.index("  function appendStatements(")]
        subprocess.run(["node","-e",helper+"""
            const assert=require("node:assert/strict");
            const studyFor=()=>null, data={};
            let publicationIndex=null,desk=null;
            assert.equal(statements("ABC"),null);
            publicationIndex={financialMetrics:{ABC:{cik:5}}};
            assert.equal(statements("ABC"),null);
            data.asOf="2026-12-10T18:00:00Z";
            publicationIndex.asOf="2026-12-09T18:00:00Z";
            assert.equal(statements("ABC"),null);
            publicationIndex.asOf=data.asOf;
            assert.deepEqual(statements("ABC"),{cik:5});
            assert.equal(statements("OTHER"),null);
        """],check=True)

    def _run_company_ui(self, test):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        # Run the browser code against a tiny, offline DOM without starting a fetch.
        dom="""
            const assert=require("node:assert/strict");
            const document={getElementById(){return this.createElement('div')},createElement(tag){
              return {tag,children:[],dataset:{},append(...nodes){this.children.push(...nodes)},setAttribute(){},
                replaceChildren(...nodes){this.children=nodes},
                get lastElementChild(){return this.children.at(-1)},remove(){},
                insertBefore(node,before){this.children.splice(before?this.children.indexOf(before):this.children.length,0,node)},
                addEventListener(type,handler){this[type]=handler},
                querySelector(css){return all(this).find(n=>css.startsWith('.')?
                  n.className?.split(' ').includes(css.slice(1)):n.tag===css)}};
            }};
            const all=n=>[n,...(n.children||[]).flatMap(all)];
            const byClass=(n,name)=>all(n).filter(item=>item.className===name);
        """
        fixture="""
            const t='ABC', asOf='2026-12-21', url='https://www.sec.gov/Archives/edgar/data/1/000000000126000001/report.htm';
            const reason='More renewals support higher earnings.';
            const driver={label:'Renewals',start:'12',end:'14',why:'Two customers signed extensions.'};
            const row={ticker:t,asOf,rating:'Watch',kind:'verified',focus:'Renewals drive sales.',
              reported:'Twelve renewals were reported.',baseline:'Reported year',horizon:'Next year · Scout estimate',
              drivers:[driver],costs:'Service costs stay flat.',valuation:reason,check:'Track cancellations.',
              sources:[{label:'Annual report',url}]};
            const method={label:'Example',value:5,calculation:'Five units'};
            const call={ticker:t,rating:'Watch',as_of:asOf,due:'2027-01-21',currency:'USD',reason,edge:reason,
              risk:'business',counter:reason,trigger:reason,exit:reason,stress:reason,stress_low:2,low:4,high:6,
              methods:[method,method],sources:[url]};
            data={asOf,stockCalls:{ABC:call}};
            book={ABC:{name:'Example'}};latest=new Map();checks={ABC:'checked'};
            loop={materials:{rows:{}},pending:[],gaps:[],screened:[]};
            studies={asOf,profiles:{},stockCalls:{},layers:[],explanations:{ABC:row}};
            const input={label:'Sales',driver:4,multiple:1,claims:0,shares:1};
            const valuation={currency:'USD',target:5,low:4,high:6,bear:2,weight:50,first:input,
              second:{...input,label:'Profit',driver:6},stress:{...input,driver:2},blend:reason,downside:reason};
            const conditional={asOf,rating:'Watch',basis:'Most likely',priceDate:asOf,independent:true,
              reason,assumption:reason,trigger:reason,valuation};
        """
        script=dom+js[:js.index("  start().catch(")]+fixture+test+"})();"
        subprocess.run(["node"],input=script,text=True,check=True,timeout=10)

    def test_premium_never_uses_a_mixed_scheduled_edition_or_rounds_a_live_factor_to_one(self):
        self._run_company_ui("""
            call.currency='USD';call.revision='a';call.methods=[
              {label:'P/E',value:16,calculation:'(8 × 4) / 2 = USD 16/share at month 12. Notes'},
              {label:'EV/EBIT',value:1,calculation:'(10 × 4 - (38)) / 2 = USD 1/share at month 12.'}];
            studies.premiumTests={ABC:{legs:call.methods.map(m=>({label:m.label,weight:50,multiple:4})),
              down:-15.29,up:21.18}};
            studies.premiumInputs={ABC:[asOf,'a','USD','Watch',[
              [16,'(8 × 4) / 2 = USD 16'],[1,'(10 × 4 - (38)) / 2 = USD 1']]]};
            const ok=premiumFor(t,call);
            assert.equal(ok.methods.length,2);
            assert.equal(premiumTerms(t,call,{target:8.5}),null);
            studies.premiumClaims={ABC:[0,19]};
            assert.equal(premiumTerms(t,call,{target:8.5}).length,2);
            assert.equal(premiumTerms(t,call,{target:9}),null);
            studies.premiumClaims.ABC=[0,-19];
            assert.equal(premiumTerms(t,call,{target:8.5}),null);
            assert.equal(premiumFor(t,{...call,revision:'b'}),null);
            call.methods[0].calculation='(4 × 8) / 2 = USD 16/share at month 12.';
            assert.equal(premiumFor(t,call),null);
            call.methods[0].value=24;
            assert.equal(premiumFor(t,call),null);
            const root=box('sheet');
            appendPremium(root,t,call,{view:'implied'});
            assert.equal(byClass(root,'premium-up').length,0);
            assert.equal(byClass(root,'premium-test premium-unavailable').length,1);
            studies.stockCalls[t]=call;
            studies.premiumTests[t].legs[0].multiple=1.004;
            const scope=box('sheet');
            appendPremium(scope,t,call,{view:'implied'});
            assert.equal(byClass(scope,'premium-leg')[0].children[2].textContent,'1.004×');
            studies.premiumTests[t].up=-2;
            assert.equal(premiumFor(t,call),null);
            const pending=box('sheet');
            appendPremium(pending,t,null,{view:'gap'});
            assert.equal(byClass(pending,'premium-up').length,0);
            assert.equal(byClass(pending,'premium-test premium-gap').length,1);
        """)

    def test_entry_multiple_carry_uses_both_denominators_and_keeps_net_claims_fixed(self):
        self._run_company_ui("""
            const terms=[{weight:.5,gross:12,net:0,multiple:10},{weight:.5,gross:12.5,net:2.5,multiple:5}];
            const basis={start:'2026-09-30',end:'2027-09-30',base:[1,2]};
            const carry=retainedValues(terms,basis,10);
            assert.deepEqual(carry.multiples,[10,6.25]);
            assert.equal(carry.same,12.5625);
            assert.ok(Math.abs(carry.lower-11.18125)<1e-8);
            for(const bad of [null,{}, {...basis,start:'2025-09-30'}, {...basis,base:[1,0]},
                              {...basis,base:[1,10]}, {...basis,base:[1,1]}]){
              assert.equal(retainedValues(terms,bad,10),null);
            }
            assert.equal(retainedValues([terms[0],{...terms[1],net:-11}],basis,10),null);
            assert.equal(retainedValues([terms[0],{...terms[1],multiple:null}],basis,10),null);
        """)

    def test_reverse_multiples_keep_claims_floors_and_fixed_values_intact(self):
        self._run_company_ui("""
            const one={gross:16,net:0,multiple:4,weight:.5,label:'P/E'};
            const two={gross:20,net:19,multiple:4,weight:.5,label:'EV/EBIT'};
            const fixed={gross:3,net:-1,multiple:null,weight:.5,label:'Discounted cash flow'};
            const same=(a,b)=>assert.ok(Math.abs(a-b)<1e-10);
            same(multipleScale([one,two],8.5),1);
            same(multipleScale([one,two],4),.5);
            same(multipleScale([one,two],10.3),1.1);
            same(multipleScale([one,fixed],2),0);
            same(multipleScale([one,fixed],14),1.5);
            same(multipleScale([one,{...two,net:-3}],19.5),1);
            assert.equal(multipleScale([fixed],1),null);
            assert.equal(multipleScale([one,two],NaN),null);
            assert.equal(multipleScale([one,two],-1),null);
            const sample=premiumResult([one,fixed],100000n,100000n);
            assert.equal(byClass(sample,'entry-scale').length,2);
            assert.equal(byClass(premiumResult([one,two],85000n,0n),'entry-scale').length,1);
        """)

    def test_theme_examples_keep_the_qualification_of_the_selected_decision(self):
        self._run_company_ui("""
            const rows=['ABC'],theme={layer:'Sample',title:'Sample'};
            premiumThemes.Sample=['Question','Evidence',[t,'Evidence']];
            const current={rating:'Watch',reason:'A specific trigger remains open.'};
            ratingReviewFor=()=>current;
            marketStory=()=>({status:'context'});
            const example=()=>byClass(premiumBrief(theme,'',rows,{watch:1,sell:0,buy:0}),'premium-example')[0];
            conditionalRating=()=>conditional;
            assert.equal(example().children[0].textContent,'ABC · Conditional Watch · ');
            current.rating='Skip';
            assert.equal(example().children[0].textContent,'ABC · Conditional Skip · ');
            conditionalRating=()=>null;
            assert.equal(example().children[0].textContent,'ABC · Skip · ');
        """)

    def test_premium_brief_does_not_assign_a_verdict_to_an_empty_category(self):
        self._run_company_ui("""
            for(const theme of quickCategories){
              const counts={watch:2,sell:0,buy:0};
              assert.equal(premiumBrief(theme,'',[],counts),null);
              assert.equal(premiumBrief(theme,'',[t],{watch:0,sell:0,buy:0}),null);
              assert.match(premiumBrief(theme,'',[t],counts).children[0].textContent,/Why no Buys/);
              counts.buy=1;
              assert.doesNotMatch(premiumBrief(theme,'',[t],counts).children[0].textContent,/Why no Buys/);
            }
        """)

    def test_outlook_counts_conditional_once_and_keeps_questions_separate(self):
        self._run_company_ui("""
            const rows=[{key:'buy'},{key:'watch',conditional:true},{key:'sell'},{key:'open'}];
            assert.deepEqual(outlookMix(rows),[1,1,1,1]);
            const score=outlookScore(rows);
            assert.equal(byClass(score,'outlook-strip')[0].children.length,4);
            assert.match(byClass(score,'outlook-caption')[0].textContent,/3 rated, including 1 conditional/);
            assert.deepEqual(outlookMix([]),[0,0,0,0]);
            reports=['one','two','three'].map(id=>({id,source:'news',publisher:'Newsroom',
              url:'https://www.cnbc.com/2026/12/21/news-'+id+'.html',subject:'Financing',
              kind:'business',tickers:['ABC'],published:'2026-12-21T13:00:00Z'}));
            const comparison={reports:['one','two'],reviewed:false,selections:[]};
            const questions=outlookHighlights(comparison);
            assert.equal(questions.length,1);
            assert.equal(questions[0].signal,'question');
            const checked={...comparison,reviewed:true};
            assert.deepEqual(outlookHighlights(checked),[]);
            const selections=[{id:'two',factor:'use',signal:'pressure'},{id:'three',factor:'pricing',signal:'supports'}];
            const picks=outlookHighlights({...checked,selections});
            assert.deepEqual(picks.map(x=>[x.item.id,x.factor,x.signal]),[['two','use','pressure']]);
            assert.deepEqual(outlookHighlights({...checked,reports:[],selections}),[]);
        """)
        base=Path(guard.__file__).parent
        for path in ("web/index.html","README.md"):
            self.assertIn("#outlook",(base/path).read_text())

    def test_source_checks_preserve_unrelated_pending_work_when_news_is_fresh(self):
        self._run_company_ui("""
            const now='2026-12-21T13:00:00Z',next='2026-12-22';
            reports=[{id:'one',tickers:[t],source:'news',publisher:'Newsroom',url,
              subject:'Guidance',kind:'business',published:now,firstSeen:now}];
            const a={ticker:t,kind:'news',through:now,seen:now,event:'one',state:'context',next:null,reason:'unchanged'};
            scan={version:3,pending:[t],missing:[],checks:[a,{...a,event:'two',state:'monitor',next,reason:'terms'},
              {...a,event:'three',kind:'document',state:'gap',next,reason:'missing'}]};
            const text=node=>all(node).map(e=>e.textContent||'').join(' ');
            assert.match(scanState(t),/1 new or revised report · Source gap/);
            assert.equal(sourceSummary(assessed()),'3 source checks · 1 pending · 1 to monitor');
            const view=text(sourceHistory(assessed()));
            assert.match(view,/Monitoring/);
            assert.match(view,/Dec 22, 2026/);
            assert.match(view,/Source gap/);
            assert.match(view,/No change indicated/);
            assert.match(text(companyReports(t)),/Updated company document/);
            assert.equal(call.rating,'Watch');
        """)

    def test_updates_link_to_the_counted_reports_and_split_open_checks(self):
        self._run_company_ui("""
            book.XYZ={name:"Another company"};book.DEF={name:"Prior case"};
            scan={version:2,previous:'2026-12-20T09:00:00Z',pending:['DEF','ABC','REMOVED'],missing:[]};
            data.sources=[];data.indexScan={rows:[]};
            const makeReport=(id,tickers)=>({id,tickers,source:'news',publisher:'Newsroom',
              url:'https://www.cnbc.com/2026/12/21/news-'+id+'.html',subject:'Guidance',
              kind:'business',published:'2026-12-21T13:00:00Z',firstSeen:'2026-12-21T18:00:00Z'});
            reports=[makeReport('one',['ABC','XYZ']),makeReport('two',['ABC']),
              {...makeReport('macro',[]),kind:'macro'}];
            archive=[makeReport('previous',['XYZ'])];
            const strip=scanSummary();
            const links=all(strip).filter(n=>n.tag==='a');
            assert.deepEqual(links.map(n=>n.href),['#updates','#open-checks','#feed-status']);
            assert.equal(links[0].textContent,'2 new or revised reports · 2 companies →');
            assert.deepEqual(openChecks(),['DEF']);
            assert.equal(scanState('DEF'),'Open check');
            assert.equal(scanState('XYZ'),'1 new or revised report');
            const section=companyReports('ABC');
            assert.equal(byClass(section,'story report-story').length,2);
            assert.ok(!section.querySelector('details'));
            for(const cls of ['story-link','publisher-link']){
              const originals=byClass(section,cls);
              assert.deepEqual(originals.map(n=>n.href),reports.slice(0,2).map(r=>r.url));
              assert.ok(originals.every(n=>n.target==='_blank'&&n.rel.includes('noreferrer')));
            }
            assert.equal(byClass(companyReports('XYZ'),'story report-story').length,2);
            assert.equal(byClass(companyReports('DEF'),'follow-item').length,1);
            reports=[];scan.pending=[];
            assert.equal(updateCount(recentReports()),'No new reports');
            assert.equal(companyReports('ABC'),null);
            assert.equal(byClass(scanSummary(),'brief-link').length,1);
        """)

    def test_method_links_schedule_and_coverage_follow_the_public_edition(self):
        from engine.monitor import PUBLISHER_FEEDS
        root = Path(guard.__file__).parent
        guide = (root / "README.md").read_text()
        self._run_company_ui(r"""
            const guide="""+json.dumps(guide)+""";
            const feeds="""+json.dumps(list(PUBLISHER_FEEDS))+r""";
            const text=n=>all(n).map(item=>item.textContent||'').join(' ');
            // Only one company was in scope when this historical scan ran.
            book.XYZ={name:'Another example'};
            data.sources=[{id:'news',publisherFeeds:{first:'checked',second:'missing'},checkedTickers:['ABC','OLD']}];
            walkthrough();
            const jumps=byClass(main,'method-jumps')[0].children.map(a=>a.href);
            assert.deepEqual(jumps,Object.keys(methodSections).map(key=>'#'+key));
            for(const hash of jumps){
              assert.ok(guide.includes('/'+hash+')'));
              assert.equal(all(main).filter(node=>node.id===hash.slice(1)).length,1);
            }
            assert.equal(byClass(main,'step').length,7);
            assert.equal(byClass(main,'method-questions')[0].children.length,5);
            const times=byClass(main,'method-times')[0].children.map(li=>li.children[0].dateTime);
            assert.deepEqual(times,['04:05','12:05','17:05','20:05']);
            assert.deepEqual(guide.split('\n').filter(x=>/^\| [0-9]{2}:[0-9]{2} /.test(x)).map(x=>x.slice(2,7)),times);
            for(const name of feeds)assert.ok(guide.includes(name)&&text(main).includes(name));
            const scanBox=byClass(main,'method-scan')[0];
            assert.equal(scanBox.children[1].dateTime,asOf);
            assert.ok(text(scanBox).includes('1 of 2 publisher feeds'));
            assert.ok(text(scanBox).includes('1 of 2 companies'));
            assert.ok(all(main).some(n=>n.href==='#feed-status'));
            assert.ok(guide.includes('## Engineering setup'));
            assert.ok(all(main).some(n=>n.href?.endsWith('/thesis-scout#engineering-setup')));
            main.replaceChildren();delete data.sources;walkthrough();
            assert.ok(!text(byClass(main,'method-scan')[0]).includes('of 2'));
        """)

    def test_preview_instructions_create_a_fresh_destination_before_staging(self):
        guide=(Path(guard.__file__).parent/"README.md").read_text()
        commands=guide.split("```sh\n")[-1].split("```")[0].splitlines()
        self.assertEqual(commands[:5], [
            "python3 -B guard.py source .",
            "python3 -B -m unittest discover -p 'test_*.py'",
            'out="$(mktemp -d)/site"',
            'python3 -B scout.py stage "$out"',
            'python3 -B guard.py site "$out"',
        ])
        self.assertTrue(commands[5].endswith('--bind ::1 --directory "$out"'))

    def test_forecast_context_follows_the_displayed_call_in_both_views(self):
        self._run_company_ui("""
            function views(count){
              for(const view of [card(t,true),inspectDocuments(t)]){
                const sections=byClass(view,'forecast-context');
                assert.equal(sections.length,count);
                if(!count)continue;
                const nodes=all(sections[0]);
                for(const value of ['What drives the forecast',row.baseline,row.horizon,row.focus,row.reported,
                                    ...Object.values(driver),row.costs,row.valuation,row.check])
                  assert(nodes.some(item=>item.textContent===value),value);
                assert.equal(byClass(sections[0],'forecast-driver').length,1);
                assert.equal(nodes.find(item=>item.tag==='a').href,url);
              }
            }
            views(1);
            const detail=card(t,true);
            assert.equal(detail.children[0].className,'forecast-context');
            assert.equal(detail.children[1].className,'decision-detail');
            assert.equal(byClass(card(t,false),'forecast-context').length,0);
            const drivers=Array.from({length:6},(_,i)=>({...driver,label:'Product '+i}));
            for(const patch of [{ticker:'XYZ'},{asOf:'2026-12-20'},{rating:'Buy'},{kind:'conditional'},
                {drivers:[]},{drivers},{drivers:[driver,driver]},{drivers:[{...driver,why:' '}]},{costs:null},
                {baseline:row.horizon},{focus:'<em>Not plain text</em>'},{extra:'Unexpected field'},
                {sources:[]},{sources:row.sources.concat(row.sources)},
                {sources:[{label:'Incorrect',url:'https://example.org/report'}]}]){
              studies.explanations.ABC={...row,...patch};views(0);
              assert.equal(byClass(card(t,true),'decision-detail').length,1);
            }
            delete studies.explanations;views(0);
            studies.explanations={ABC:row};desk={stockCalls:{ABC:{...call,rating:'Skip'}}};views(0);
            call.checks={anonymous:true,named:true,recognition:'unrecognized',reconciled:true,verified:true,release:true};
            const local={...desk.stockCalls.ABC,rating:'Watch',close:8,methods:call.methods.map(m=>({...m,reverse:reason}))};
            desk.stockCalls.ABC=local;views(1);
            for(const patch of [{reason:'A new rationale.'},{low:3},{high:7},{stress_low:1},{stress:'Revised scenario'},
                {sources:[url+'x']},{sources:[url,url+'x']},{reviewPath:'identified_excluded'},
                {methods:[method,{...method,value:6}]},{methods:[{...method,calculation:'Revised'},method]}]){
              desk.stockCalls.ABC={...local,...patch};views(0);
              assert.equal(byClass(card(t,true),'decision-detail').length,1);
            }
            desk.stockCalls.ABC=local;data.stockCalls={};views(0);
            desk=null;views(0);
            studies.profiles.ABC={ticker:t,stage:'pending',readingVerified:true,asOf,conditionalRating:conditional,
              layer:'Software',role:'Supplier',proof:reason,test:reason,sources:row.sources,documents:{}};
            views(0);
            row.kind='conditional';views(1);
            const company=card(t,true),rationale=company.querySelector('.conditional-rationale');
            reviewLinks(t,company);
            const shortcuts=all(main).filter(n=>n.tag==='button');
            assert.deepEqual(shortcuts.map(n=>n.textContent),['Why Watch ↓','Target math ↓','Forecast ↓']);
            assert.equal(rationale.tabIndex,-1);
            assert.equal(rationale.querySelector('p').textContent,reason);
            const steps=[];
            rationale.focus=()=>steps.push('focus');
            rationale.scrollIntoView=options=>steps.push(options.block);
            shortcuts[0].click();assert.deepEqual(steps,['focus','start']);
            main.children=[];delete studies.explanations;
            reviewLinks(t,card(t,true));
            assert.deepEqual(all(main).filter(n=>n.tag==='button').map(n=>n.textContent),['Target math ↓']);
            studies.explanations={ABC:row};
            conditional.independent=false;views(0);
        """)

    def test_company_review_deadlines_survive_scans_and_keep_signed_milestones(self):
        self._run_company_ui("""
            const location={hash:'#companies'},history={state:{scoutList:1}};
            const RealDate=Date;
            let now='2027-03-21T03:59:59Z';
            globalThis.Date=class extends RealDate {
              constructor(...args){super(...(args.length?args:[now]))}
              static now(){return RealDate.parse(now)}
            };
            // A monitored stock and its separate operating test keep their own dates.
            latest.set(t,{due:'2027-01-02'});
            call.due='2027-07-01';
            call.checks={anonymous:true,named:true,recognition:'unrecognized',reconciled:true,verified:true,release:true};
            data.asOf='2026-12-28T12:00:00Z';
            studies.asOf='2026-12-28';
            const brief={business:reason,thesis:row.focus,entry:row.reported,risk:row.check};
            studies.briefs={ABC:brief};
            studies.decisionTests={ABC:{view:'model',driver:0,expectation:row.focus,evidence:row.reported,
              signal:driver.why,limit:row.check,payoff:reason}};
            // Later entry guidance changes the filter, without re-dating the underlying model.
            studies.ratingReviews={ABC:{asOf:'2026-12-27',priceDate:asOf,previous:'Watch',rating:'Skip',
              reason:row.costs,entry:brief.entry,risk:brief.risk}};
            const pending={stage:'pending',layer:'Individual',readingVerified:true,asOf,documents:{},sources:row.sources};
            studies.profiles={
              CON:{...pending,ticker:'CON',conditionalRating:{...conditional,due:'2027-01-15'}},
              GAP:{...pending,ticker:'GAP',asOf:'2026-12-22',readingVerified:false,blocker:'documents'},
              REV:{...pending,ticker:'REV',stage:'reviewed'}
            };
            studies.stockCalls.REV={...call,ticker:'REV',due:'2027-01-05'};
            for(const ticker in studies.profiles)book[ticker]={name:ticker};
            const signed=()=>JSON.stringify([data.stockCalls,studies,latest.get(t)]),before=signed();
            const dates=[['REV','2027-01-05'],['CON','2027-01-15'],['GAP','2027-01-21'],['ABC','2027-03-21']];
            const guide=ticker=>readerGuide(ticker,validCall(ticker),brief);
            const deadline=node=>node.querySelector('.review-deadline');
            function checkDates(){
              main.children=[];
              previousList={id:1,hash:location.hash,order:'due'};
              caseList(Object.keys(book));
              const rows=main.querySelector('.case-list').children.filter(n=>n.querySelector('.ticker'));
              assert.deepEqual(rows.map(n=>[n.querySelector('.ticker').textContent,deadline(n.querySelector('.due'))?.dateTime]),dates);
              for(const [ticker,day] of dates){
                const detail=guide(ticker);
                assert.equal(deadline(detail)?.dateTime,day,ticker);
                assert.equal(deadline(inspectDocuments(ticker))?.dateTime,day,ticker);
                assert.equal(detail.querySelector('.review-milestone')?.dateTime,ticker===t?call.due:undefined);
              }
              assert.equal(rows.at(-1).querySelector('.review-milestone').dateTime,call.due);
              assert.deepEqual(dates.map(([ticker])=>ratingKey(ticker)),['watch','watch','','sell']);
              assert.equal(signed(),before);
              return rows.at(-1);
            }
            checkDates();
            data.asOf='2027-02-01T12:00:00Z';
            scan={pending:[t],missing:[]};
            assert.equal(checkDates().querySelector('.status-link').textContent,'Open check');
            const policy=guide(t).querySelector('.review-policy').textContent;
            assert.match(policy,/material.*evidence/i);
            assert.match(policy,/independent review/i);
            // Toronto is still on the previous day for the first four hours of this UTC day.
            assert.match(deadline(guide(t)).textContent,/Review by/);
            now='2027-03-21T04:00:00Z';
            assert.match(deadline(guide(t)).textContent,/due today/i);
            now='2027-03-22T04:00:00Z';
            assert.match(deadline(guide(t)).textContent,/overdue/i);
            assert.equal(guide(t).querySelector('.review-followup').dateTime,'2027-03-22');
            assert.match(guide(t).querySelector('.review-followup').textContent,/due today/i);
            assert.equal(guide(t).querySelector('.milestone-followup').dateTime,'2027-07-02');
            assert.equal(guide('GAP').querySelector('.review-followup').dateTime,'2027-01-22');
            checkDates();
            // A newly approved model starts a new interval, including leap day.
            data.asOf='2028-01-05T12:00:00Z';
            studies.asOf='2028-01-05';
            studies.profiles.CON.asOf='2028-01-03';
            studies.profiles.CON.conditionalRating={...conditional,asOf:'2028-01-03',priceDate:'2027-12-31'};
            assert.equal(deadline(guide('CON')).dateTime,'2028-04-02');
            studies.profiles.CON.conditionalRating.due='2028-07-01';
            assert.equal(deadline(guide('CON')).dateTime,'2028-04-02');
            assert.equal(guide('CON').querySelector('.review-milestone').dateTime,'2028-07-01');
            assert.equal(guide('CON').querySelector('.review-followup').dateTime,'2028-04-03');
            assert.equal(guide('CON').querySelector('.milestone-followup').dateTime,'2028-07-02');
            studies.profiles.CON.conditionalRating.due='2028-02-28';
            assert.equal(guide('CON').querySelector('.review-followup').dateTime,'2028-02-29');
        """)

    def test_sensitive_content(self):
        values = [
            "user" + "@" + "domain.invalid", "user" + "%2540" + "domain.invalid",
            "/" + "Users" + "/example/foo", "file" + "://" + "/store",
            "gh" + "p_" + "A" * 32, "P" + "K" + "Z" * 18,
            "sk" + "-proj-" + "x" * 50, "github" + "_pat_" + "Z" * 40,
            "AK" + "IA" + "Z" * 16, "Bearer" + " " + "Z" * 32,
            "-----BEGIN " + "PRIVATE KEY-----", "X-Scout-" + "Token",
            "secret" + ": " + "test", "APCA_API_KEY_ID" + "=" + "test",
            "ey" + "J" + "Z" * 10 + "." + "Z" * 20 + "." + "Z" * 10,
            "ab" + chr(0x202E) + "cd", chr(0), "C" + "ODEX_HOME",
            "http" + "://host.invalid", "https" + "://127." + "0.0.1",
            "https" + "://unapproved.invalid", "https" + "://www.sec.gov.elsewhere.invalid",
            "https" + "://hidden" + "@" + "www.sec.gov", "https://www.sec.gov/?key" + "=opaque",
            "https://www.sec.gov/?" + "X-Amz-" + "Signature" + "=private",
            "https://www.sec.gov/a" + "?" + "tracking" + "=something",
            "https://www.sec.gov/a" + "%3F" + "sid" + "%3D" + "test",
            "https://www.sec.gov/" + "aB9" * 16,
        ]
        for idx, value in enumerate(values):
            with self.subTest(case=idx), self.assertRaises(guard.Blocked):
                guard.inspect("data.json", json.dumps({"title": value}).encode())
        escaped = '{"x":"user' + '\\u0040' + 'domain.invalid"}'
        with self.assertRaises(guard.Blocked):
            guard.inspect("data.json", escaped.encode())

    def test_brookdale_operating_links_are_exact_documents(self):
        host = "s26.q4cdn.com"
        self.assertNotIn(host, guard.HOSTS)
        root = "https" + "://" + host + "/858530099/files/"
        documents = (("doc_news", "2026", "Dec", "08", "November-2026-Occupancy.pdf"),
                     ("doc_presentations", "2026", "Nov", "06", "3Q2026InvestorPresentation.pdf"))
        links = {root + "/".join(parts) for parts in documents}
        for link in links:
            self.assertTrue(guard.research_link(link))
            for filename in ("app.js", "snapshot.json"):
                guard.inspect(filename, json.dumps({"source":link}).encode())
                for changed in (link+"?other=1", link+".other", link.replace("858530099", "858530098"),
                                link.replace("s26.", "other.s26."), link.replace("2026", "2025")):
                    self.assertFalse(guard.research_link(changed))
                    with self.assertRaises(guard.Blocked):
                        guard.inspect(filename, json.dumps({"source":changed}).encode())
            self.assertFalse(guard.research_link(link.replace("s26.", "s27.")))
        current=json.loads(Path(guard.__file__).with_name("snapshot.json").read_bytes())
        studies=current.get("issuerStudies")
        if studies and "BKD" in studies["profiles"]:
            self.assertEqual({x["url"] for x in studies["profiles"]["BKD"]["sources"]
                              if host in x["url"]},links)

    def test_robotics_citations_are_exact_addresses(self):
        from urllib.parse import urlsplit
        snapshot = json.loads(Path(guard.__file__).with_name("snapshot.json").read_bytes())
        calls = snapshot["issuerStudies"]["stockCalls"]
        expected = {"RRX":{"www.fool.com","s28.q4cdn.com"}, "TER":{"www.advantest.com"},
                    "AMBA":{"investor.ambarella.com"}}
        profile=snapshot["issuerStudies"]["profiles"]["AMPX"]
        links={item["url"] for item in profile["sources"]
               if urlsplit(item["url"]).netloc=="www.avinc.com"}
        self.assertEqual(len(links),1)
        self.assertNotIn("www.avinc.com",guard.HOSTS)
        for ticker, hosts in expected.items():
            cited = {m[0] for m in guard.URL.finditer(json.dumps(calls[ticker]))
                     if urlsplit(m[0]).netloc in hosts}
            self.assertEqual({urlsplit(url).netloc for url in cited},hosts)
            if ticker=="AMBA":
                self.assertEqual(len(cited),2)
            links.update(cited)
        for link in links:
            self.assertTrue(guard.research_link(link))
            for filename in ("app.js", "snapshot.json"):
                guard.inspect(filename, json.dumps({"source":link}).encode())
                for changed in (link + "?extra=1", link + ".other", link.replace("://", "://other."), link[:-1] + "x"):
                    self.assertFalse(guard.research_link(changed))
                    with self.assertRaises(guard.Blocked):
                        guard.inspect(filename, json.dumps({"source":changed}).encode())

    def test_public_sources(self):
        guard.inspect("data.json", json.dumps(dict(
            date="2026-12-22", price=0.97, neutral=None,
            url="https://www.sec.gov/Archives/edgar/data/00/000011222222233333/ex03.htm",
            link="https://news.google.com/rss/articles/" + "aB9" * 100,
            release="https://presscenter.iascorp.com/press-releases/news-details/2026/Innovative-Aerosystems-Reports-Fourth-Quarter-and-Full-Year-Fiscal-2026-Results/default.aspx",
            flow="Q4 operating cash +10%. Compare margin and backlog.",
        )).encode())
        guard.inspect(".github/workflows/daily.yml", b"token" + b": ${{ github.token }}")
        guard.inspect(".github/workflows/daily.yml", b"permissions:\n  id-token" + b": write\n")
        guard.inspect(".github/workflows/daily.yml", b"permissions: {pages: write, id-token" + b": write}")
        guard.inspect(".github/workflows/daily.yml", b"  - uses: actions/checkout@" + b"a" * 40)
        for name in ("guard.py", "test_guard.py"):
            guard.inspect(name, (Path(guard.__file__) if name=="guard.py" else Path(__file__)).read_bytes())

    def test_binary_invalid_and_duplicates(self):
        for body in (b"", b"{{", b'{"x":1,"x":2}', b"[]\x00", b"[NaN]", bytes([255])):
            with self.assertRaises(guard.Blocked):
                guard.inspect("data.json", body)

    def test_misdirected_static_links(self):
        for name in ("index.html", "styles.css", "web/app.js"):
            for prefix in ("https" + ":", ""):
                with self.assertRaises(guard.Blocked):
                    guard.inspect(name, (prefix + "//elsewhere.invalid/path").encode())

    def test_production_sources_reject_fixture_hosts_and_escaped_credentials(self):
        fixture = b"https" + b"://example.org/article"
        guard.inspect("test_monitor.py", fixture)
        for name in ("monitor.py", "README.md", ".github/workflows/daily.yml"):
            for raw in (fixture, b"info" + b"\\x40" + b"example.org", b"api" + b"Secret" + b"=value"):
                with self.assertRaises(guard.Blocked):
                    guard.inspect(name, raw)

    def test_cli_redacts_offending_data(self):
        marker = "never_echo_this_name"
        (self.site / marker).write_text("hidden")
        proc = subprocess.run([sys.executable, "-B", guard.__file__, "site", str(self.site)],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn(marker, proc.stdout + proc.stderr)
        self.assertNotIn(str(self.root), proc.stdout + proc.stderr)
        self.assertIn("Publication stopped", proc.stderr)


    def test_market_articles_use_publisher_paths_only(self):
        from engine import monitor
        paths=["https://www.eia.gov/todayinenergy/detail.php?id=78321",
               "https://eng.stat.gov.tw/News_Content.aspx?n=2317&s=123456",
               "https://www.utilitydive.com/news/checked-article/345678/"]
        for url in paths:
            guard.inspect("snapshot.json",json.dumps({"link":url}).encode())
            for change in (url+"#other",url+"&action=other",url+"?q",url.replace("://","://x.")):
                with self.assertRaises(guard.Blocked):
                    guard.inspect("snapshot.json",json.dumps({"link":change}).encode())
        for feed in monitor.MARKET_FEEDS.values():
            with self.assertRaises(guard.Blocked):
                guard.inspect("snapshot.json",json.dumps({"link":feed[2]}).encode())

    def test_research_cards_follow_facts_and_expire(self):
        self._run_company_ui("""
            const fact={publisher:'Newsroom',unit:'percent',value:6.3,period:'2026-12-26',label:'Weekly rail traffic',
              measure:'rail',url:'https://www.freightwaves.com/news/rail-activity-increases',
              published:'2026-12-28T15:00:00Z',primary:false,effect:'supports'};
            const second={...fact,measure:'spending',period:'2026-11',value:-0.2,effect:'pressure',primary:true};
            const idea={topic:'freight',direction:'mixed',since:'2026-12-30',by:'2099-01-01',facts:[fact,second]};
            const lead=box('outlook-lead');
            const panel=discoveryPanel({market:{ideas:[idea]}},lead);
            const text=all(panel).map(x=>x.textContent||'').join(' ');
            assert.match(text,/different directions/);
            assert(!text.includes('both rose'));
            assert(!text.includes('Buy threshold'));
            assert(text.includes('+6.3%')&&text.includes('-0.2%'));
            assert.equal(byClass(panel,'outlook-origin').length,2);
            assert.equal(byClass(panel,'outlook-origin')[0].href,fact.url);
            const expired=discoveryPanel({market:{ideas:[{...idea,by:'2002-01-01'}]}},box('outlook-lead'));
            assert.equal(byClass(expired,'outlook-origin').length,0);
            assert(all(expired).some(n=>n.textContent==='No active market theme'));
        """)


if __name__ == "__main__":
    unittest.main()
