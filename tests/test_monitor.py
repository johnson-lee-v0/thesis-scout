"""Offline checks. No test inputs are included in the website."""
from datetime import datetime, timedelta, timezone
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
import unittest
from unittest.mock import patch, MagicMock

from engine import monitor as m

NOW = datetime(2026, 12, 22, 18, tzinfo=timezone.utc)
COMPANIES = [{"ticker": "IA", "company": "Innovative Aerosystems"},
             {"ticker": "CPRT", "company": "Copart"}]
SITE = "https://www.undiscoveredcompounders.com/p/"
NEWS = "https://news.google.com/rss/articles/"
DATE = "Tue, 22 Dec 2026 08:00:00 GMT"


def item(title, url, date=DATE):
    title = title.replace("&", "&amp;")
    return f"<item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate></item>"


def rss(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


def simulate(articles, previous=None, now=NOW):
    def request(url):
        for key, source in m.SOURCES.items():
            if url.split("?")[0] == source["url"] and key in articles:
                return articles[key]
        raise OSError("simulated connection failure")
    with patch.object(m, "_fetch", side_effect=request), patch("builtins.print"), patch.object(m.time, "sleep"):
        snapshot = m.collect(COMPANIES, previous or {}, now=now)
    return snapshot, {s["id"]: s for s in snapshot["sources"]}


def attributed(headline, code="A", publisher="Reuters", host="www.reuters.com", *, label=None, origin=None):
    row = item(headline + " - " + publisher, NEWS + code*18)
    source = '<source url="' + (origin or "https://" + host) + '">' + m.html.escape(label or publisher) + "</source>"
    return row.replace("</item>", source + "</item>")


def discover(feeds, names=("CRWD", "FTNT"), previous=None, now=NOW, theme="Cybersecurity", direct=False):
    """Inspect actual allowlisted requests with transport replaced."""
    def request(url):
        reply = feeds.get(url, rss())
        if isinstance(reply, Exception):
            raise reply
        return reply
    prior = dict(reviewLoop=dict(screened=list(names)), universe={t:dict(theme=theme) for t in names})
    prior.update(previous or {})
    companies = [dict(ticker=t, company="untrusted words", review="caller text") for t in names]
    with patch.object(m, "_requests", side_effect=AssertionError("legacy news batches")), \
            patch.object(m, "_fetch_once", side_effect=request) as fetch, \
            patch("builtins.print"), patch.object(m.time, "sleep"):
        snapshot = m.collect(companies, prior, now, discovery=True, **({} if direct else {"google":True}))
    return snapshot, {s["id"]:s for s in snapshot["sources"]}, [c.args[0] for c in fetch.call_args_list]


class MonitorTests(unittest.TestCase):
    def test_component_suppliers_keep_issuer_and_share_class_separate(self):
        names={
            "NOVT": "Novanta Inc.",
            "MP": "MP Materials Corp.",
            "CW": "Curtiss-Wright Corporation",
            "USAR": "USA Rare Earth, Inc.",
            "MOG.A": "Moog Inc.",
            "NEO.TO": "Neo Performance Materials Inc.",
            "2049.TW": "HIWIN Technologies",
        }
        for title,expected in (
                ("ATI Industrial Automation introduces a force sensor", ["NOVT"]),
                ("Exlar and Moog Inc. expand US factories", ["CW", "MOG.A"]),
                ("MP Materials signs with USA Rare Earth", ["MP", "USAR"]),
                ("Moog Aerospace makes gear for pilots", ["MOG.A"]),
                ("The MP has a vote on the CW network", []),
                ("Moog Muse synthesizer returns to the market", []),
                ("NYSE:MOG.A and TSX:NEO issue statements", ["MOG.A", "NEO.TO"]),
                ("NYSE:MOG.B and TSX:NEO.A issue statements", []),
                ("Magnet shipments at Magnequench", ["NEO.TO"]),
                ("Neo Performance Materials updates its outlook", ["NEO.TO"]),
                ("Neo Financial launches new account", []),
                ("How to usar a service for USAR deployments", []),
                ("NYSE:CW and NASDAQ:USAR to host meetings", ["CW", "USAR"]),
                ("HIWIN launches new systems", ["2049.TW"]),
                ("上銀科技單月營收增加", ["2049.TW"]),
                ("HIWIN Mikrosystem issues a report", [])):
            with self.subTest(title=title):
                self.assertEqual(m.feed_matches(title,names),expected)

    def test_conflict_companies_match_brands_without_broad_acronyms(self):
        names={"BKSY":"BlackSky Technology Inc.", "NOC":"Northrop Grumman Corporation",
               "PL":"Planet Labs PBC", "VSAT":"Viasat, Inc.", "MDA.TO":"MDA Space Ltd."}
        for title, expected in (
                ("BlackSky and Planet Labs report sales", ["BKSY","PL"]),
                ("Northrop Grumman and Viasat win work", ["NOC","VSAT"]),
                ("MDA Space releases quarterly statement", ["MDA.TO"]),
                ("TSX: MDA signs agreement with NYSE:PL", ["MDA.TO","PL"]),
                ("$VSAT and BKSY issue statements", ["BKSY","VSAT"]),
                ("PL match rescheduled on a distant planet", []),
                ("VSAT terminals sold to an MDA office", []),
                ("TSX:MDA.B issues statement", []),
                ("Black sky over the Northrop campus", [])):
            with self.subTest(title=title):
                self.assertEqual(m.feed_matches(title,names),expected)

    def test_power_equipment_aliases_keep_the_listed_class_and_disambiguate_headlines(self):
        names={"2308.TW":"Delta Electronics, Inc.","HPS.A.TO":"Hammond Power Solutions Inc.",
               "TSLA":"Tesla, Inc.","GEV":"GE Vernova Inc.","ETN":"Eaton Corporation plc",
               "ENPH":"Enphase Energy, Inc.","NVTS":"Navitas Semiconductor Corporation","WOLF":"Wolfspeed, Inc."}
        for title,expected in (
                ("Eaton reports a new agreement with GE Vernova",["ETN","GEV"]),
                ("NYSE:ETN to supply Tesla",["ETN","TSLA"]),
                ("Wolfspeed and Navitas Semiconductor report",["NVTS","WOLF"]),
                ("New product at Enphase",["ENPH"]),
                ("Delta Electronics lifts sales",["2308.TW"]),("本月台達電營收",["2308.TW"]),
                ("TSX: HPS.A signs contract",["HPS.A.TO"]),("Hammond Power Solutions reports",["HPS.A.TO"]),
                ("New ETN linked to energy prices",[]),("Crews respond to Eaton fire",[]),
                ("A lone wolf near Delta",[]),("TSX: HPS.B results",[]),("TSX: HPS releases results",[]),
                ("Hammond organ maker to expand",[]),("Navitas education division",[])):
            with self.subTest(title=title):
                self.assertEqual(m.feed_matches(title,names),expected)

    def test_company_directory_reaches_the_feeds_without_widening_search_terms(self):
        from engine import publish
        reset,names=m._directory()
        previous=dict(reviewLoop=dict(scope="incremental",screened=sorted(m.REVIEWED_SEARCHES)),resetAt=reset)
        complete=set(previous["reviewLoop"]["screened"]) | names.keys()
        raw=""
        for i,t in enumerate(sorted(complete)):
            link=f"https://www.cnbc.com/2026/12/22/coverage-{i:03d}.html"
            raw+=item("(%s) releases an operating update"%t,link)
        inputs={url:rss("<title>"+title+"</title>",raw) for title,url in m.PUBLISHER_FEEDS.values() if title=="Tech"}
        result,rows,urls=discover(inputs,names=sorted(m.REVIEWED_SEARCHES),previous=previous,direct=True)
        self.assertTrue(names)
        self.assertEqual(rows["news"]["scope"],"companies")
        self.assertEqual(rows["news"]["checkedTickers"],sorted(complete))
        self.assertEqual({t for row in result["events"] for t in row["tickers"]},complete)
        self.assertTrue(all(m.classify_event(row) for row in result["events"]))
        self.assertNotIn("operating update",json.dumps(result))
        self.assertTrue(all(urls.count(url)==1 for _,url in m.PUBLISHER_FEEDS.values()))
        self.assertFalse(any("google" in u for u in urls))
        d=dict(previous,**result,indexScan=dict(mode="discovery"))
        self.assertEqual(len(publish.display_index(d)["labels"]),len(complete))
        later,late,_=discover({},names=sorted(m.REVIEWED_SEARCHES),previous=d,direct=True,now=NOW+timedelta(hours=1))
        self.assertEqual(late["news"]["missedTickers"],sorted(complete))
        self.assertEqual(result["events"],later["events"])
        self.assertFalse(late["news"]["checkedTickers"])

    def test_feed_matches_new_public_name_and_rejects_collisions(self):
        names=m._directory()[1]
        lookup=dict(names, XNQT="Example Machines Inc.")
        for title,expected in [
            ("Example Machines wins contract",["XNQT"]),
            ('Progressive Insurance raises rates', ['PGR']),
            ('Ferrari reports stable deliveries', ['RACE']),
            ('Sony announces new sensors', ['SONY']),
            ('Take-Two Interactive posts bookings', ['TTWO']),
            ('NYSE:PGR reports results', ['PGR']),
            ('NYSE:RACE reports results', ['RACE']),
            ('NYSE:SONY reports results', ['SONY']),
            ('NASDAQ:TTWO reports results', ['TTWO']),
            ('Booking flights online, quantum computing and a census in Hartford', []),
            ('Regulators study the gold standard in Asia', []),
            ('The world is in a race for energy efficiency', []),
            ('THE RACE TO BUILD AN ELECTRIC CAR', []),
            ('Take two devices with you', []),
            ('PlayStation and Rockstar Games agree on distribution', ['SONY', 'TTWO']),
            ('Lattice Semiconductor announces results', ['LSCC']),
            ('Silicom reports new orders', ['SILC']),
            ('NASDAQ:LSCC reports results', ['LSCC']),
            ('NASDAQ:SILC reports results', ['SILC']),
            ('Booking flights online, quantum computing and a census in Hartford', []),
            ('Regulators study the gold standard in Asia', []),
            ('The Hartford reports higher earnings', ['HIG']),
            ('Constellation Brands reports earnings', ['STZ']),
            ('UMC reports new orders', ['UMC']),
            ('NYSE:HIG reports results', ['HIG']),
            ('NYSE:STZ reports results', ['STZ']),
            ('NYSE:UMC reports results', ['UMC']),
            ('Booking flights online, quantum computing and a census in Hartford', []),
            ('Regulators study the gold standard in Asia', []),
            ('Adtran announces new network', ['ADTN']),
            ('Booking.com reports higher spending', ['BKNG']),
            ('Quantum Corporation reports weaker orders', ['QMCO']),
            ('NASDAQ:ADTN reports results', ['ADTN']),
            ('NASDAQ:BKNG reports results', ['BKNG']),
            ('NASDAQ:QMCO reports results', ['QMCO']),
            ('Booking flights online, quantum computing and a census in Hartford', []),
            ('Regulators study the gold standard in Asia', []),
            ('Cenovus expands production', ['CVE.TO']),
            ('Deckers Brands expands', ['DECK']),
            ('Kinross reports first-quarter gold shipments', ['KGC']),
            ('Vertiv builds another plant', ['VRT']),
            ('Zoetis sells more pet treatments', ['ZTS']),
            ('TSX:CVE reports results', ['CVE.TO']),
            ('NYSE:DECK reports results', ['DECK']),
            ('NYSE:KGC reports results', ['KGC']),
            ('NYSE:VRT reports results', ['VRT']),
            ('NYSE:ZTS reports results', ['ZTS']),
            ('Booking flights online, quantum computing and a census in Hartford', []),
            ('Regulators study the gold standard in Asia', []),
            ('Adobe launches a design tool', ['ADBE']),
            ('Cigna raises its health outlook', ['CI']),
            ('F5 reports software growth', ['FFIV']),
            ('Mastercard sees higher card spending', ['MA']),
            ('NASDAQ:ADBE reports results', ['ADBE']),
            ('NYSE:CI reports results', ['CI']),
            ('NASDAQ:FFIV reports results', ['FFIV']),
            ('NYSE:MA reports results', ['MA']),
            ('A progressive tax on adobe houses in Hartford, MA', []),
            ('Press F5 for CI pipelines, quantum computing and a weekend booking', []),
            ('Visa and Mastercard process card transactions', ['MA', 'V']),
            ("Arista, Credo Technology and Netflix report earnings",["ANET","CRDO","NFLX"]),
            ("Lennar and Tempus AI announce results",["LEN","TEM"]),
            ("Universal Display extends its license",["OLED"]),
            ("Credo shares rise while NFLX and CRDO trade",["CRDO","NFLX"]),
            ("NASDAQ:OLED and NASDAQ:TEM",["OLED","TEM"]),
            ("OLED televisions, a new credo for screen design and a TEM microscope",[]),
            ("TSMC and MediaTek announce shipments",["2330.TW","2454.TW"]),
            ("Microsoft and Nvidia invest in Anthropic",["ANT","MSFT","NVDA"]),
            ("Sherritt and Visa win a contract",["S.TO","V"]),
            ("Visa wins a payments contract",["V"]),
            ("GoPro and IDT report earnings",["GPRO","IDT"]),
            ("Bill.com and Invisalign announce earnings",["ALGN","BILL"]),
            ("GoPro launches camera",["GPRO"]), ("Sherritt International releases guidance",["S.TO"]),
            ("Brookdale Senior Living reports occupancy",["BKD"]),
            ("A coherent bill to simplify travel visa processing after an ouster",[]),
            ("the RTX 5090 and HP Enterprise data centers",[]),
            ("An app for ant sightings",[])]:
            with self.subTest(title=title):
                self.assertEqual(m.feed_matches(title,lookup),expected)
        self.assertNotIn("XNQT",m.REVIEWED_SEARCHES)
        self.assertFalse(m.directory("another-cycle"))

    def test_observer_only_sees_eligible_originals_and_cannot_expand_public_tags(self):
        seen=[]
        channel,url=m.PUBLISHER_FEEDS["CNBC Tech"]
        link="https://www.cnbc.com/2026/12/22/"
        body=rss("<title>Tech</title>",item("New Example ships machines",link+"other-news.html"),
             item("Fortinet to buy now stock picks",link+"promotion.html"), item("Report on Example","https://example.org/bad"),
             item("Fortinet contract",link+"contract.html"))
        with patch.object(m,"_fetch",side_effect=lambda x:body if x==url else rss()):
            good={}
            m._reader({"FTNT"},NOW,good,{},observe=lambda *args:seen.append(args))
        self.assertEqual([r[0] for r in seen],["New Example ships machines","Fortinet contract"])
        self.assertEqual([r["tickers"] for r in good.values()],[["FTNT"]])
        self.assertNotIn("Example",json.dumps(good))
        fake=dict(next(iter(good.values())),tickers=["XNQT"])
        self.assertIsNone(m.classify_event(fake))

    def test_retired_feed_is_neither_requested_nor_carried_through_an_outage(self):
        from engine import publish
        expected={"CNBC Earnings","CNBC Business","CNBC Tech","Bloomberg Markets","SecurityWeek"}
        self.assertEqual(set(m.PUBLISHER_FEEDS),expected)
        self.assertNotIn("techcrunch.com",m.DIRECT)
        self.assertNotIn("techcrunch.com",m.PUBLISHERS)
        retired="https://techcrunch.com/"
        self.assertFalse(any("techcrunch.com" in url for url in m._ALLOWED_REQUESTS))
        with patch.object(m,"_fetch_once",side_effect=AssertionError),self.assertRaises(ValueError):
            m._fetch(retired+"feed/")
        old=retired+"2026/12/22/old-story/"
        import hashlib
        row=dict(id=hashlib.sha256(("news|"+old).encode()).hexdigest()[:24],
                 title="Fortinet · Company coverage - TechCrunch (techcrunch.com)",
                 tickers=["FTNT"],source="news",url=old,published="2026-12-22T12:00:00Z",
                 firstSeen="2026-12-22T12:00:00Z")
        self.assertIsNone(m.classify_event(row))
        result,status,requests=discover({},previous=dict(events=[row]),direct=True)
        self.assertEqual(set(status["news"]["publisherFeeds"]),expected)
        self.assertFalse(any(x.startswith(retired) for x in requests))
        self.assertFalse(result["events"])
        sample=dict(asOf=m._stamp(NOW),indexScan=dict(mode="discovery"),
                    reviewLoop=dict(screened=["FTNT"]),events=[row])
        self.assertFalse(publish.display_index(sample)["labels"])

    def test_topics_preserve_unchanged_reports_and_never_export_feed_prose(self):
        from engine import publish
        channel,url=m.PUBLISHER_FEEDS["CNBC Tech"]
        article="https://www.cnbc.com/2026/12/22/customer-data-privacy.html"
        body=rss("<title>"+channel+"</title>",item("Fortinet answers a customer data privacy question",article))
        result,_,_=discover({url:body},direct=True)
        row,=result["events"]
        self.assertNotIn("answers a customer",str(result))
        self.assertIn("Data privacy",row["title"])
        old=dict(row,title="Fortinet · Company coverage - CNBC (cnbc.com)")
        later,_,_=discover({url:body},previous={"events":[old]},now=NOW+timedelta(hours=1),direct=True)
        self.assertEqual(later["events"],[old])
        display=publish.display_index(dict(later,indexScan=dict(mode="discovery"),
                                           reviewLoop=dict(screened=["FTNT"])))
        self.assertEqual(display["subjects"],{old["id"]:"Data privacy"})
        legacy=dict(row,title="Fortinet · Security incident - CNBC (cnbc.com)")
        migrated,_,_=discover({url:body},previous={"events":[legacy]},now=NOW+timedelta(hours=1),direct=True)
        self.assertEqual(migrated["events"],[legacy])
        updated=body.replace(b"08:00:00",b"09:00:00")
        revised,_,_=discover({url:updated},previous={"events":[legacy]},now=NOW+timedelta(hours=1),direct=True)
        self.assertNotEqual(revised["events"][0]["published"],row["published"])
        self.assertIn("Data privacy",revised["events"][0]["title"])
        self.assertEqual(len(display["publisherFeeds"]),5)
        self.assertIsNone(m.classify_event(dict(old,title="Fortinet · copied words - CNBC (cnbc.com)")))
        self.assertEqual(m.report_topic(article.replace("customer-data-privacy","joint-factory-investment")),
                         "Manufacturing capacity")

    def test_publisher_reader_needs_no_google_and_keeps_only_links(self):
        c="https://www.cnbc.com/2026/12/22/"
        include=item("CrowdStrike announces quarterly earnings",c+"new-results.html")
        raw=include+item("Fortinet shares to buy now",c+"stock-picks.html")
        raw+=item("Fortinet contract","https://example.org/leak")
        raw+=item("Cisco signs a contract",c+"other-news.html")
        raw+=item("Fortinet launches a product",c+"old-launch.html","Tue, 01 Dec 2026 08:00:00 GMT")
        def feed(name,body):
            channel,url=m.PUBLISHER_FEEDS[name]
            return url,rss("<title>"+channel+"</title>"+body)
        inputs=dict([feed("CNBC Earnings",raw),feed("CNBC Tech",include),feed("CNBC Business",include),
                     feed("Bloomberg Markets",item("Fortinet contract","https://www.bloomberg.com/news/articles/2026-12-22/contract-signed"))])
        snapshot,rows,urls=discover(inputs,direct=True)
        self.assertFalse(any("google" in u for u in urls))
        self.assertEqual(len(urls),len(set(urls)))
        self.assertTrue(all(v[1] in urls for v in m.PUBLISHER_FEEDS.values()))
        self.assertEqual(rows["news"]["checkedTickers"],["CRWD","FTNT"])
        self.assertEqual(rows["news"]["publisherFeeds"]["CNBC Tech"],"checked")
        self.assertEqual({m.classify_event(e)["publisher"] for e in snapshot["events"]},{"CNBC","Bloomberg"})
        self.assertEqual(len(snapshot["events"]),2)
        self.assertNotIn("announces quarterly",json.dumps(snapshot))
        later,_,_=discover(inputs,previous=snapshot,direct=True,now=NOW+timedelta(hours=1))
        self.assertEqual(later["events"],snapshot["events"])
        bad=dict(snapshot["events"][0],title="Fortinet · Contract - Reuters (reuters.com)")
        self.assertIsNone(m.classify_event(bad))

    def test_one_publisher_limit_and_stale_feeds_do_not_claim_complete_searches(self):
        u=m.PUBLISHER_FEEDS["CNBC Earnings"][1]
        url=m.PUBLISHER_FEEDS["SecurityWeek"][1]
        first={u:m.HTTPError(u,429,"",{},None),url:rss("<title>SecurityWeek</title>",
            item("CrowdStrike security incident","https://www.securityweek.com/incident-example/"))}
        result,records,urls=discover(first,direct=True)
        news=records["news"]
        self.assertEqual(urls.count(u),1)
        self.assertFalse(any("google" in x or "10001147" in x or "19854910" in x for x in urls))
        self.assertEqual(news["publisherFeeds"]["CNBC Business"],"paused")
        self.assertEqual(news["publisherFeeds"]["SecurityWeek"],"checked")
        self.assertEqual(news["status"],"partial")
        self.assertEqual(len(result["events"]),1)
        outage,rows,_=discover(first,direct=True,now=NOW+timedelta(days=9))
        self.assertEqual(rows["news"]["publisherFeeds"]["SecurityWeek"],"no-current-items")
        self.assertEqual(rows["news"]["status"],"failed")
        self.assertEqual(rows["news"]["missedTickers"],["CRWD","FTNT"])
        self.assertFalse(outage["events"])

    def test_only_reviewed_names_and_their_signed_sector_can_be_queried(self):
        names = ["CRWD", "FTNT", "OKTA", "PANW", "RBRK", "SAIL", "ZS"]
        previous = dict(sources=[dict(id="news", missedTickers=["NVDA", "ZS"])])
        result, sources, urls = discover({}, names, previous)
        self.assertFalse(result["events"])
        self.assertEqual(set(sources), set(m.SOURCES)-m.ISSUERS.keys())
        self.assertEqual({u for u in urls if "?" not in u},
                         {m.SOURCES[k]["url"] for k in sources if k != "news"})
        requests = [u for u in urls if "?" in u]
        self.assertEqual(set(m.REVIEWED_SEARCHES), set(names))
        self.assertEqual(requests, [m.REVIEWED_SEARCHES[t] for t in ["ZS", *names[:-1]]] + [m.SECTOR_SEARCH])
        self.assertFalse(set(requests) & (m.NEWS_BATCHES.keys() | m.FOCUS_BATCHES.keys()))
        self.assertTrue(set(urls) <= m._ALLOWED_REQUESTS)
        for t in names:
            url = m.REVIEWED_SEARCHES[t]
            q = parse_qs(urlsplit(url).query)["q"][0]
            self.assertTrue(q.startswith(json.dumps(m.NEWS_TERMS[t]) + " ("))
            self.assertTrue(q.endswith(" when:7d"))
            self.assertIn("site:reuters.com", q)
            self.assertIn("site:businesswire.com", q)
            self.assertIn("site:gartner.com", q)
            self.assertIn("site:securityweek.com", q)
            self.assertIn("site:" + m.ISSUER_SITES[t][0], q)
        self.assertEqual(sources["news"]["checkedTickers"], names)
        self.assertEqual(sources["news"]["missedTickers"], [])
        self.assertEqual(sources["news"]["status"], "ok")
        self.assertNotIn("caller text", json.dumps(result))
        self.assertFalse(any("untrusted" in u or "caller" in u for u in urls))
        self.assertNotIn(m.SECTOR_SEARCH, discover({}, theme="Unapproved input")[2])
        with patch.object(m, "_fetch") as fetch:
            for extra in ("NVDA", "BAD symbol", "ZS"):
                with self.assertRaises(ValueError):
                    m.collect([dict(ticker=extra)], dict(reviewLoop={"screened":["CRWD"]}), NOW, discovery=True)
            fetch.assert_not_called()
        _, missing, requests = discover({}, ["ZZZZ.TEST"])
        self.assertEqual(missing["news"]["missedTickers"], ["ZZZZ.TEST"])
        self.assertFalse(any("?" in u for u in requests))

    def test_no_reviewed_names_preserves_separate_research_and_macro_only(self):
        research = item("New uses for a component", SITE + "component")
        macro = item("Policy announcement", "https://www.bankofcanada.ca/2026/12/announcement/")
        reviewed = "2026-12-22T17:45:00Z"
        row = dict(title="Power demand changes", published_at="2026-12-21", implication="Demand shifted.",
                   url="https://www.sec.gov/Archives/edgar/data/123/report.htm", reviewed_at=reviewed)
        row["reading_review"] = dict(reviewed_at=reviewed, content_hash=m._review_hash(row))
        publication = dict(repository_url="https://github.com/johnson-lee-v0/ai-news",
                           reviewed_at=reviewed, draft=False)
        feeds = {m.SOURCES["compounders"]["url"]:rss(research), m.SOURCES["boc"]["url"]:rss(macro),
                 m.SOURCES["pulse"]["url"]:json.dumps(dict(publication=publication, articles=[row])).encode()}
        snapshot, sources, urls = discover(feeds, [])
        self.assertEqual({r["source"]:m.classify_event(r)["kind"] for r in snapshot["events"]},
                         {"compounders":"research", "boc":"macro", "pulse":"research"})
        self.assertTrue(all(r["tickers"] == [] for r in snapshot["events"]))
        self.assertEqual(sources["news"]["checkedTickers"], [])
        self.assertEqual(sources["news"]["missedTickers"], [])
        self.assertFalse(any("?" in url for url in urls))
        self.assertFalse(set(sources) & m.ISSUERS.keys())

    def test_named_sources_require_their_exact_rss_origin(self):
        for host, (kind, publisher, *aliases) in m._ORIGINS.items():
            with self.subTest(host=host):
                ticker = m._ISSUER_HOST.get(host, "CRWD")
                headline = m.NEWS_TERMS[ticker] + " publishes quarterly results"
                article = attributed(headline, publisher=publisher, host=host)
                with patch.object(m, "_fetch_once", return_value=rss(article)):
                    rows, partial = m._read("news", m.REVIEWED_SEARCHES[ticker], [dict(ticker=ticker)], NOW)
                self.assertFalse(partial)
                self.assertEqual(len(rows), 1)
                self.assertEqual(m.classify_event(rows[0]), dict(kind=kind, publisher=publisher, headline=headline))
                self.assertEqual(rows[0]["tickers"], [ticker])
                self.assertTrue(rows[0]["title"].endswith(f" - {publisher} ({host})"))

    def test_no_anonymous_spoofed_or_unmatched_news(self):
        title = "CrowdStrike publishes annual report"
        bad = [item(title + " - Reuters", NEWS+"Q"*18),
               item(title + " - Reuters (reuters.com)", NEWS+"R"*18),
               attributed(title, label="Benzinga"), attributed(title, publisher="Benzinga", label="Reuters"),
               attributed(title, publisher="Yahoo Finance", host="finance.yahoo.com"),
               attributed(title, publisher="The Motley Fool", host="fool.com"),
               attributed(title, publisher="Benzinga", host="benzinga.com"),
               attributed(title, publisher="Unknown source", host="unknown.example.com"),
               attributed("Fortinet reports quarterly earnings"),
               attributed("Untracked manufacturer reports quarterly earnings"),
               attributed(title, publisher="Fortinet", host="fortinet.com"),
               attributed(title).replace("</item>", "<source>Reuters</source></item>")]
        wire = "https://www.reuters.com"
        bad += [attributed(title, origin=value) for value in (
            wire.replace("https", "http"), wire + ".example", wire + "@" + "other.example", wire + "/redirect")]
        valid = attributed("CrowdStrike to buy a network security provider", "Z", "AP News", "apnews.com")
        result, sources, _ = discover({m.REVIEWED_SEARCHES["CRWD"]:rss(*bad, valid)})
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(m.classify_event(result["events"][0])["publisher"], "Associated Press")
        self.assertEqual(sources["news"]["count"], 1)

    def test_promotion_litigation_and_market_report_ads_are_filtered_before_quota(self):
        bad = ("CrowdStrike stock picks", "Should you buy CrowdStrike stock now?",
               "CrowdStrike is one of three stocks to buy", "Best cybersecurity stocks including CrowdStrike",
               "CrowdStrike price target raised", "CrowdStrike investor alert",
               "CrowdStrike securities class action announced", "CrowdStrike shareholder deadline reminder",
               "CrowdStrike and cybersecurity market size 2030", "CrowdStrike market grows at 14% CAGR",
               "CrowdStrike buy, sell or hold?", "CrowdStrike opinion by Yahoo Finance",
               "CrowdStrike sponsored research")
        articles = [attributed(v, chr(65+i), "PRNewswire", "prnewswire.com") for i,v in enumerate(bad)]
        articles += [attributed("CrowdStrike reports quarterly results " + str(i), chr(75+i),
                                "Business Wire", "businesswire.com") for i in range(6)]
        result, sources, _ = discover({m.REVIEWED_SEARCHES["CRWD"]:rss(*articles)})
        self.assertEqual(sources["news"]["count"], m.NEWS_PER_COMPANY)
        self.assertTrue(all("quarterly results" in r["title"] for r in result["events"]))
        self.assertTrue(all(m.classify_event(r)["kind"] == "press" for r in result["events"]))

    def test_sector_query_requires_real_outlook_and_never_earns_issuer_coverage(self):
        rows = [attributed("Cybersecurity spending forecast " + str(i), chr(65+i), "Gartner", "gartner.com")
                for i in range(6)]
        rows.extend([attributed("Manufacturing spending forecast", "H", "Gartner", "gartner.com"),
                     attributed("New cybersecurity products", "I", "IDC", "idc.com"),
                     attributed("Cybersecurity budgets rise", "J", "Business Wire", "businesswire.com"),
                     attributed("Cybersecurity market size forecast", "K", "IDC", "idc.com")])
        result, sources, urls = discover({m.SECTOR_SEARCH:rss(*rows), m.REVIEWED_SEARCHES["CRWD"]:b"<bad/>"})
        self.assertEqual(urls.count(m.SECTOR_SEARCH), 1)
        self.assertEqual(sources["news"]["count"], m.SECTOR_LIMIT)
        self.assertEqual(sources["news"]["checkedTickers"], ["FTNT"])
        self.assertEqual(sources["news"]["missedTickers"], ["CRWD"])
        self.assertEqual(sources["news"]["status"], "partial")
        self.assertTrue(all(not r["tickers"] and m.classify_event(r)["kind"] == "industry"
                            and "spending forecast" in r["title"] for r in result["events"]))

    def test_empty_and_filtered_feeds_are_distinct_from_outages(self):
        empty, sources, _ = discover({m.REVIEWED_SEARCHES["CRWD"]:rss(attributed("CrowdStrike top stocks to buy"))})
        self.assertFalse(empty["events"])
        self.assertEqual(sources["news"]["status"], "ok")
        self.assertEqual(sources["news"]["count"], 0)
        self.assertEqual(sources["news"]["lastSuccess"], m._stamp(NOW))
        _, partial, _ = discover({m.SECTOR_SEARCH:b"<broken/>"}, previous=empty, now=NOW+timedelta(days=1))
        self.assertEqual(partial["news"]["status"], "partial")
        self.assertEqual(partial["news"]["checkedTickers"], ["CRWD", "FTNT"])
        self.assertEqual(partial["news"]["missedTickers"], [])
        self.assertEqual(partial["news"]["lastSuccess"], m._stamp(NOW))

    def test_only_verified_target_history_survives_outage(self):
        url = m.REVIEWED_SEARCHES["CRWD"]
        body = "CrowdStrike reports results"
        current, records, _ = discover({url:rss(attributed(body))})
        legacy = m._event("news", body + " - Reuters", NEWS+"L"*18, DATE, NOW, [dict(ticker="CRWD")], NOW)
        self.assertTrue(m.valid_event_url("news", legacy["url"]))
        self.assertIsNone(m.classify_event(legacy))
        prior = dict(current, events=current["events"]+[legacy])
        limited = {url:m.HTTPError(url, 429, "", {}, None)}
        outage, failed, urls = discover(limited, previous=prior, now=NOW+timedelta(days=1))
        self.assertEqual([u for u in urls if "?" in u], [url])
        self.assertEqual(outage["events"], current["events"])
        self.assertEqual(failed["news"]["status"], "failed")
        self.assertEqual(failed["news"]["missedTickers"], ["CRWD","FTNT"])
        self.assertEqual(failed["news"]["searchStop"], "rate-limit")
        self.assertNotIn("searchStop", records["news"])
        self.assertEqual(failed["news"]["count"], 0)
        self.assertEqual(failed["news"]["lastSuccess"], records["news"]["lastSuccess"])
        expired, _, _ = discover(limited, previous=prior, now=NOW+timedelta(days=31))
        self.assertEqual(expired["events"], [])


    @patch.object(m.time, "sleep")
    def test_retry_once_on_temporary_failure(self, sleep):
        url = m.SOURCES["grid"]["url"]
        for error in (m.URLError(m.socket.timeout()), TimeoutError(), ConnectionResetError(),
                      *(m.HTTPError(url, code, "", {}, None) for code in (408, 502, 503, 504))):
            with patch.object(m, "_fetch_once", side_effect=[error, b"ok"]) as attempt:
                self.assertEqual(m._fetch(url), b"ok")
                self.assertEqual(attempt.call_count, 2)
        with patch.object(m, "_fetch_once", side_effect=TimeoutError()) as attempt:
            with self.assertRaises(TimeoutError):
                m._fetch(url)
            self.assertEqual(attempt.call_count, 2)

    @patch.object(m.sys, "platform", "darwin")
    @patch.object(m.subprocess, "run")
    def test_no_retry_for_permission_or_redirect(self, run):
        url = m.SOURCES["ecb"]["url"]
        for code in (301, 401, 403, 404, 429):
            with patch.object(m, "_fetch_once", side_effect=m.HTTPError(url, code, "", {}, None)) as attempt:
                with self.assertRaises(m.HTTPError):
                    m._fetch(url)
                attempt.assert_called_once()
        run.assert_not_called()

    @patch.dict(m.os.environ, {"HTTPS_PROXY": SITE + "path", "OTHER": "ignored"}, clear=True)
    @patch.object(m.subprocess, "run")
    @patch.object(m, "_fetch_once", side_effect=m.URLError(m.ssl.SSLCertVerificationError()))
    def test_mac_trust_fallback_is_ecb_only(self, attempt, run):
        ecb = m.SOURCES["ecb"]["url"]
        with patch.object(m.sys, "platform", "linux"), self.assertRaises(m.URLError):
            m._fetch(ecb)
        with patch.object(m.sys, "platform", "darwin"):
            with self.assertRaises(m.URLError):
                m._fetch(m.SOURCES["rds"]["url"])
            run.assert_not_called()
            run.return_value = m.subprocess.CompletedProcess([], 0, b"body\n200")
            self.assertEqual(m._fetch(ecb), b"body")
            args = run.call_args.args[0]
            self.assertEqual(args[:2], ["/usr/bin/curl", "-q"])
            self.assertEqual(args[-2:], ["--url", ecb])
            self.assertEqual(run.call_args.kwargs["env"], {})
            self.assertFalse(set(args) & {"--location", "-L", "-k", "--insecure"})
            run.return_value.stdout = b"body\n302"
            with self.assertRaises(m.HTTPError):
                m._fetch(ecb)
            run.return_value.returncode = 60
            with self.assertRaises(m.ssl.SSLCertVerificationError):
                m._fetch(ecb)

    def test_safe_failure_logs(self):
        url = m.SOURCES["rds"]["url"]
        error = m.HTTPError(url, 403, "sensitive message", {}, None)
        with patch.object(m, "_requests", return_value=[("rds", url)]), \
                patch.object(m, "_fetch", side_effect=error), patch("builtins.print") as output:
            m.collect(COMPANIES, {}, NOW)
        output.assert_called_once_with("rds", "forbidden")

    def test_news_batches_cover_the_whole_public_book(self):
        root = Path(__file__).resolve().parents[1]
        approved = json.loads((root / "research/universe/themes.json").read_text())["queries"]
        issuers=json.loads((root / "research/register.json").read_text())
        self.assertEqual(m.FOCUS, set(issuers))
        approved.update(json.loads((root / "research/universe/indexqueries.json").read_text())["queries"])
        approved.update(json.loads((root / "research/universe/industryqueries.json").read_text())["queries"])
        self.assertEqual(len(approved),len(m.NEWS_TERMS))
        actual = []
        for key, url in m._requests():
            if key != "news":
                continue
            link = urlsplit(url)
            self.assertEqual(link.scheme, "https")
            self.assertEqual(link.netloc, "news.google.com")
            self.assertIn(url, m._ALLOWED_REQUESTS)
            request = parse_qs(link.query)
            self.assertEqual(set(request), {"q", "hl", "gl", "ceid"})
            query, = request["q"]
            terms = re.findall(r'"([^"]+)"', query)
            self.assertIn(len(terms), (5, 6))
            self.assertEqual(query, "(" + " OR ".join(json.dumps(term) for term in terms) + ") when:7d")
            self.assertEqual(terms, [approved[t] for t in m.NEWS_BATCHES[url]])
            actual.extend(terms)
        self.assertEqual(Counter(actual), Counter(approved.values()))

    def test_searches_are_only_from_approved_phrases(self):
        for term in ('A" OR "B', "A site:outside", "A\nB", "A &q=override", "A OR B", ""):
            with self.assertRaises(ValueError):
                m._public_queries(json.dumps({"queries": {"IA": term}}).encode())
        other = [{"ticker":"IA", "company":"Other text", "review":"An untrusted story"}]
        with patch.object(m, "_read", return_value=([], False)) as read, patch.object(m.time, "sleep"):
            result = m.collect(other, {}, NOW)
        self.assertTrue(all(call.args[1] in m._ALLOWED_REQUESTS for call in read.call_args_list))
        self.assertTrue(all("untrusted" not in call.args[1] for call in read.call_args_list))
        news = next(s for s in result["sources"] if s["id"] == "news")
        self.assertEqual(news["checkedTickers"], ["IA"])
        self.assertEqual(news["missedTickers"], [])
        self.assertEqual(news["count"], 0)
        self.assertEqual(m._tickers("news", "Other text", other), [])
        with patch.object(m, "_fetch") as fetch, self.assertRaises(ValueError):
            m.collect([{"ticker":"ZZZZ.TEST"}], {}, NOW)
        fetch.assert_not_called()

    def test_issuer_aliases_and_ambiguous_tickers(self):
        stocks = [{"ticker":s} for s in m.NEWS_TERMS]
        for symbol, phrase in m.NEWS_TERMS.items():
            self.assertEqual(m._tickers("news", phrase + " reports Q4 earnings - News", stocks), [symbol])
        cases = {
            "TPEX:8299 reports and 01810.HK announces results": ["01810.HK","8299.TWO"],
            "E.W. Scripps reports earnings": ["SSP"],
            "Google and Nvidia invest in Anthropic": ["ANT", "GOOGL", "NVDA"],
            "Lowe’s outlook and Home Depot results - Stock News": ["HD","LOW"],
            "Earnings at TSX:GRID, TWSE:2049 and TSXV:RDS": ["2049.TW", "GRID.TO", "RDS.V"],
            "Broker raises price target on $NVDA and $META": ["META", "NVDA"],
            "Taiwan TWSE:2330 and TWSE:3711 with 2454.TW": ["2454.TW","ASX","TSM"],
            "The latest HIWIN sales release": ["2049.TW"],
            "Marvell and Cisco expand optical connectivity": ["CSCO", "MRVL"],
            "AWS partners with AMD on AI chips": ["AMD", "AMZN"],
            "IA vote HAS LOW COST NOW amid ICE storm - Microsoft": [],
            "Target prices improve for memory suppliers": [],
            "Supermicro's newest server ships": ["SMCI"],
            "Housing market update - Microsoft": [],
            "How Bacteria Hijack Apple Trees’ Natural Defenses - University of New Hampshire": [],
            "Kathleen Ann Deere Obituary (2026) - Tecumseh, OK - Legacy": [],
            "Mr. and Mrs. Potato Head statues moving to Hasbro Children’s Hospital - WPRI.com": [],
            "Belpre comes out on top in double OT thriller against Trimble - WTAP": [],
            "Team owned by Walmart heir - News": [],
            "Local Uber driver shot by passenger - News": [],
            "Uber driver shot as Uber faces new lawsuit - News": ["UBER"],
            "New litigation against Trimble - News": ["TRMB"],
            "Hasbro announces a grant to Hasbro Children’s Hospital - News": ["HAS"],
            "TSMC and Apple announce a chip supply agreement - News": ["AAPL", "TSM"],
        }
        for title, expected in cases.items():
            self.assertEqual(m._tickers("news", title, stocks), expected, title)

    def test_stale_syndicated_target_and_retired_company(self):
        headline = "Copart reports a new broker target - Moomoo"
        self.assertIsNone(m._event("news", headline, NEWS+"A"*18, DATE, NOW, COMPANIES, NOW))
        self.assertEqual(m._tickers("news", "Iridium Communications acquisition", [{"ticker":"RKLB"}]), ["RKLB"])

    def test_per_name_news_retention_above_shared_cap_and_outage(self):
        book = [{"ticker":s} for s in m.NEWS_TERMS]
        def request(url):
            return rss(*(item(m.NEWS_TERMS[t] + " results " + str(i), NEWS + "A"*16 + str(index) + str(i))
                         for index, t in enumerate(m.NEWS_TERMS) if t in m.NEWS_BATCHES[url]
                         for i in range(5)))
        with patch.object(m, "_requests", side_effect=lambda: [("news", url) for url in m.NEWS_BATCHES]), \
                patch.object(m.time, "sleep"), patch("builtins.print"), patch.object(m, "_fetch", side_effect=request):
            data = m.collect(book, {}, NOW)
        counts = Counter(t for e in data["events"] for t in e["tickers"])
        self.assertEqual(counts, Counter({s:m.NEWS_PER_COMPANY for s in m.NEWS_TERMS}))
        self.assertGreater(len(data["events"]), m.MAX_PER_SOURCE)
        news = next(s for s in data["sources"] if s["id"] == "news")
        self.assertEqual(news["checkedTickers"], sorted(m.NEWS_TERMS))
        self.assertEqual(news["missedTickers"], [])
        self.assertEqual(news["count"], len(data["events"]))
        with patch.object(m, "_fetch", side_effect=TimeoutError()), patch.object(m.time, "sleep"), patch("builtins.print"):
            failed = m.collect(book, data, NOW + timedelta(days=4))
            expired = m.collect(book, data, NOW + timedelta(days=31))
        self.assertEqual(failed["events"], data["events"])
        outage = next(s for s in failed["sources"] if s["id"] == "news")
        self.assertEqual(outage["status"], "failed")
        self.assertEqual(outage["count"], 0)
        self.assertEqual(outage["checkedTickers"], [])
        self.assertEqual(outage["missedTickers"], sorted(m.NEWS_TERMS))
        self.assertEqual(outage["lastSuccess"], news["lastSuccess"])
        self.assertFalse(expired["events"])

    def test_rocket_lab_subsidiary_matching(self):
        stocks = [{"ticker":"RKLB"}]
        for title in ["Iridium Communications wins a contract", "Iridium acquisition closes",
                      "Rocket Lab completes Iridium Communications acquisition"]:
            self.assertEqual(m._tickers("news", title, stocks), ["RKLB"])
        self.assertEqual(m._tickers("news", "Iridium metal prices rebound", stocks), [])

    def test_news_pauses_after_rate_limit(self):
        queries = [q for q in m._requests() if q[0] == "news"]
        limited = m.HTTPError(queries[1][1], 429, "", {}, None)
        book = [{"ticker":s} for s in m.NEWS_TERMS]
        with patch.object(m, "_requests", return_value=queries), patch("builtins.print"), \
                patch.object(m.time, "sleep") as pause, patch.object(m, "_read", side_effect=[([], False), limited]) as read:
            data = m.collect(book, {}, NOW)
        self.assertEqual(read.call_count, 2)
        pause.assert_called_once_with(1.5)
        news = next(row for row in data["sources"] if row["id"] == "news")
        self.assertEqual(news["status"], "partial")
        self.assertIsNone(news["lastSuccess"])
        self.assertEqual(news["checkedTickers"], sorted(m.NEWS_BATCHES[queries[0][1]]))
        self.assertEqual(news["missedTickers"], sorted(set(m.NEWS_TERMS) - set(news["checkedTickers"])))

    def test_sources_allowlist(self):
        self.assertTrue(all(m.valid_url(s["url"]) for s in m.SOURCES.values()))
        self.assertTrue(m.valid_event_url("compounders", SITE + "earnings"))
        self.assertFalse(m.valid_event_url("resources", SITE + "earnings"))
        for url in (SITE + "a?x=y", SITE + "../b", SITE + "%2fa", SITE + "a#b",
                    SITE.replace("https", "http"), SITE + "/a", SITE + "a\n",
                    SITE.replace(".com", ".com.example.com"),
                    SITE.replace(".com", ".com:443"), SITE.replace("//", "//a@")):
            self.assertFalse(m.valid_url(url))

    def test_redirects_and_size(self):
        self.assertIsNone(m._NoRedirect().redirect_request(None))
        url = m.SOURCES["resources"]["url"]
        response = MagicMock()
        response.geturl.return_value = url
        response.status = 200
        response.read.return_value = b"a" * (m.MAX_BYTES + 1)
        with patch.object(m, "build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value = response
            with self.assertRaises(ValueError):
                m._fetch(url)
            response.read.assert_called_once_with(m.MAX_BYTES + 1)

    def test_forbid_article_and_unapproved_queries_before_network(self):
        with patch.object(m, "build_opener") as opener:
            for url in (SITE + "article", m.SOURCES["news"]["url"] + "?q=other",
                        m.SOURCES["ia"]["url"] + "#fragment"):
                with self.assertRaises(ValueError):
                    m._fetch(url)
            opener.assert_not_called()

    def test_reject_redirected_response_before_read(self):
        response = MagicMock()
        response.geturl.return_value = SITE + "different"
        response.status = 200
        with patch.object(m, "build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value = response
            with self.assertRaises(ValueError):
                m._fetch(m.SOURCES["compounders"]["url"])
            response.read.assert_not_called()

    def test_dedup_retention_and_failures(self):
        sample = item("Innovative Aerosystems outlook", SITE + "outlook")
        feeds = {"compounders": rss(sample, sample)}
        first, records = simulate(feeds)
        self.assertEqual(records["compounders"]["count"], 1)
        self.assertEqual(records["compounders"]["status"], "ok")
        self.assertEqual(first["events"][0]["tickers"], ["IA"])
        self.assertEqual(first["events"][0]["published"], "2026-12-22T08:00:00Z")
        self.assertNotIn("connection failure", json.dumps(first))
        repeat, records = simulate(feeds, first, NOW + timedelta(days=1))
        self.assertEqual(repeat["events"], first["events"])
        last, records = simulate({}, repeat, NOW + timedelta(days=2))
        self.assertEqual(last["events"], first["events"])
        self.assertEqual(records["compounders"]["lastSuccess"], "2026-12-23T18:00:00Z")
        self.assertEqual(records["compounders"]["status"], "failed")
        self.assertEqual(records["compounders"]["count"], 0)
        self.assertFalse(simulate({}, last, NOW + timedelta(days=31))[0]["events"])

    def test_incomplete_feeds_and_revalidated_history(self):
        body = rss(item("Quarterly report", SITE + "report"),
                   item("&lt;b&gt;HTML&lt;/b&gt;", SITE + "hidden"),
                   item("Offsite", "https://example.com/"),
                   item("Future date", SITE + "future", "2030-01-01"))
        snapshot, records = simulate({"compounders": body, "resources": b"<html/>",
                                      "boc": b"<!DOCTYPE rss><rss><channel/></rss>"})
        self.assertEqual(len(snapshot["events"]), 1)
        self.assertEqual(records["compounders"]["status"], "partial")
        self.assertEqual(records["resources"]["status"], "failed")
        self.assertEqual(records["boc"]["status"], "failed")
        snapshot["events"][0]["url"] = "https://example.com/"
        self.assertFalse(simulate({}, snapshot)[0]["events"])

    def test_news_targets_and_caps(self):
        rows = [item("Copart releases results " + str(i), NEWS + "A" * 17 + str(i) + "?oc=5")
                for i in range(6)]
        rows += [item("IA state vote", NEWS + "B" * 18),
                 item("Innovative Aerosystems results", NEWS + "C" * 18)]
        result, records = simulate({"news": rss(*rows)})
        self.assertEqual(records["news"]["count"], m.NEWS_PER_COMPANY + 1)
        self.assertTrue(all(r["tickers"] and "?" not in r["url"] for r in result["events"]))
        self.assertEqual(sum("IA" in r["tickers"] for r in result["events"]), 1)

    def test_reference_pages_do_not_consume_news_slots_or_degrade_health(self):
        junk = [
            "Copart, Inc. Market Cap – FWB:CO6 - TradingView",
            "Copart (CPRT) Stock Price, News, Quote &amp; History - Yahoo! Finance",
            "Copart (CPRT) Options Chain - Yahoo Finance - Yahoo! Finance Canada",
            "Q1 2021 Copart Earnings Call Transcript - GuruFocus",
        ]
        fresh = ["Copart sees record market cap - News", "Q4 2026 Copart Earnings Call Transcript - News",
                 "Unusual activity in Copart options chain - News"]
        rows = [item(s, NEWS + "D"*16 + str(i)) for i,s in enumerate(junk + fresh)]
        result, sources = simulate({"news": rss(*rows)})
        self.assertEqual({r["title"] for r in result["events"]}, set(fresh))
        self.assertEqual(sources["news"]["status"], "ok")
        self.assertEqual(sources["news"]["count"], 3)

    def test_syndicated_articles_keep_identity_and_first_seen(self):
        original = item("Copart’s quarterly update - News", NEWS + "A"*18)
        first,_ = simulate({"news":rss(original)})
        copy = item("COPART'S quarterly update - Agency", NEWS + "B"*18, "2026-12-23T02:00:00Z")
        second,sources = simulate({"news":rss(copy)},first,NOW+timedelta(days=1))
        self.assertEqual(second["events"], first["events"])
        self.assertEqual(sources["news"]["count"], 1)
        outage,health = simulate({},second,NOW+timedelta(days=2))
        self.assertEqual(outage["events"], first["events"])
        self.assertEqual(health["news"]["count"], 0)
        later = item("Copart’s quarterly update - News", NEWS + "C"*18, "2026-12-25T02:00:00Z")
        third,_ = simulate({"news":rss(later)},second,NOW+timedelta(days=3))
        self.assertEqual(len(third["events"]), 2)
        delay = item("Copart’s quarterly update - Late", NEWS + "D"*18, "2026-12-22T02:00:00Z")
        fourth,_ = simulate({"news":rss(delay)},third,NOW+timedelta(days=4))
        self.assertEqual(fourth["events"], third["events"])

    def test_syndication_before_quota_preserves_distinct_figures(self):
        rows = [item("Copart’s new CFO - " + str(i), NEWS+"A"*17+str(i)) for i in range(4)]
        rows.extend(item("Copart moves " + sign + "2% - News", NEWS + key*18,
                         "2026-12-21T14:00:00Z") for sign,key in [("+","B"),("-","C")])
        snapshot, health = simulate({"news":rss(*rows)})
        self.assertEqual(health["news"]["count"],3)
        self.assertEqual({r["title"].split(" - ")[0] for r in snapshot["events"]},
                         {"Copart’s new CFO","Copart moves +2%","Copart moves -2%"})

    def test_pulse_review_and_publication_validation(self):
        reviewed = "2026-12-22T17:45:00Z"
        row = {"title": "Copart reports", "published_at": "2026-12-21",
               "implication": "A review from the publisher.",
               "url": "https://www.sec.gov/Archives/edgar/data/123/report.htm",
               "reviewed_at": reviewed}
        row["reading_review"] = {"reviewed_at": reviewed, "content_hash": m._review_hash(row)}
        publication = {"repository_url": "https://github.com/johnson-lee-v0/ai-news",
                       "reviewed_at": reviewed, "draft": False}

        def run():
            data = {"publication": publication, "articles": [row]}
            return simulate({"pulse": json.dumps(data).encode()})[0]["events"]

        accepted = run()
        self.assertEqual(accepted[0]["tickers"], ["CPRT"])
        self.assertEqual(accepted[0]["pulseReview"], {"at": reviewed, "implication": row["implication"]})
        retained = simulate({}, {"events": accepted}, NOW + timedelta(days=1))[0]["events"]
        self.assertEqual(retained, accepted)
        row["implication"] = "Updated without a matching review"
        self.assertFalse(run())
        row["implication"] = "A review from the publisher."
        publication["draft"] = True
        self.assertFalse(run())
        publication.update(draft=False, reviewed_at="2026-12-01")
        self.assertFalse(run())
        publication["reviewed_at"] = reviewed
        row["title"] = "Modified after review"
        self.assertFalse(run())

    def test_issuer_release_feed_identity(self):
        title = "<title>" + m.WIRE["grid"] + "</title>"
        story = item("Utility selects Tantalus", "https://www.newsfilecorp.com/release/328707/Utility-Selects-Tantalus")
        response = rss(title, story)
        data, sources = simulate({"grid": response, "rds": response})
        self.assertEqual([e["source"] for e in data["events"]], ["grid"])
        self.assertEqual(data["events"][0]["url"], "https://www.newsfilecorp.com/release/328707")
        self.assertEqual(sources["rds"]["status"], "failed")
        self.assertFalse(m.valid_event_url("grid", "https://www.newsfilecorp.com/login"))
        self.assertFalse(m.valid_event_url("rds", "https://www.newsfilecorp.com/release/abc"))

    def test_direct_issuer_and_rdf(self):
        ia = "https://presscenter.iascorp.com/press-releases/news-details/2026/Q4/default.aspx"
        boc = (b'<RDF xmlns:dc="http://purl.org/dc/elements/1.1/"><channel/>'
               b'<item><title>Policy announcement</title><dc:date>2026-12-21</dc:date>'
               b'<link>https://www.bankofcanada.ca/2026/12/announcement/</link></item></RDF>')
        result, _ = simulate({"ia": rss(item("Fiscal results", ia)), "boc": boc})
        self.assertEqual([row["tickers"] for row in result["events"]], [["IA"], []])

    def test_public_news_pages(self):
        page = {"props": {"pageProps": {"news": [
            {"date": "December 20, 2026", "slug": "earnings", "title": "Full year earnings"}]}}}
        lemonade = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps(page) + '</script>'
        atlas = '<a href="/news/release-2026-12-21-abc"><h3>Financing update</h3></a>'
        result, _ = simulate({"lmnd": lemonade.encode(), "salt": atlas.encode()})
        self.assertEqual([row["source"] for row in result["events"]], ["salt", "lmnd"])


class MarketReading(unittest.TestCase):
    def test_no_stock_advice_or_rating_even_without_company_match(self):
        bad=["Motley Fool", "The Mootley Fools", "Mootly Fool", "Benzinga", "Fool.com",
             "Morgan Stanley upgrades its recommendation","analyst raises rating","downgraded to neutral",
             "credit ratings cut","stock upgrades","broker changes its price target","raised to outperform",
             "initiates coverage of power supplier", "rating change","analyst estimates","investment rating",
             "paid post", "sponsored analysis", "top stocks to buy"]
        for term in bad:
            with self.subTest(term=term):
                self.assertIsNone(m.market_topic("Grid investment grows · "+term))
        self.assertEqual(m.market_topic("Equipment upgrades at electricity substations"),"grid")
        self.assertEqual(m.market_topic("Federal Reserve issues FOMC statement"),"credit")
        self.assertIsNone(m.market_topic("Sponsored hospital capacity report"))
        self.assertFalse(m.market_link("grid","https://www.utilitydive.com/news/grid-price-target/654321/"))
        self.assertFalse(m.market_link("pjm","https://insidelines.pjm.com/grid-motley-fool/"))
        self.assertFalse(m.market_link("freight","https://www.freightwaves.com/news/analyst-upgrades-rail-traffic"))
        self.assertFalse(m.market_link(None,"https://www.cnbc.com/2026/12/22/friday.html"))

    def test_eia_encoding_and_canada_atom_have_strict_channel_and_article(self):
        link="https://www.eia.gov/todayinenergy/detail.php?id=78921"
        sample=(b'<?xml version="1.0" encoding="ISO-8859-1"?>'+rss('<title>Today in Energy</title>',
            item("Natural gas deliveries",link),item("Different host","https://www.bea.gov/news/2026/supply"),
            item("Crude oil demand","https://www.eia.gov/todayinenergy/detail.php?id=71451","2026-12-23")))
        sample=sample.replace(b"Natural gas",b"Natural gas \xb7")
        url="https://www.statcan.gc.ca/daily-quotidien/261222/dq261222a-eng.htm"
        atom=('<feed xmlns="http://www.w3.org/2005/Atom"><title>Statistics Canada, The Daily</title>'
              '<entry><title>Retail sales</title><link href="'+url+'"/><updated>2026-12-22T10:00:00Z</updated>'
              '</entry></feed>').encode()
        for name,good,topic in [("eia",sample,"energy"),("canada",atom,"consumer")]:
            with patch.object(m,"_fetch",return_value=good):
                status,rows=m._market_channel(name,NOW)
                self.assertEqual((status,len(rows),rows[0]["topic"]),("checked",1,topic))
                self.assertEqual(set(rows[0]),{"id","url","feed","version","published","topic"})
            for bad in (good.replace(b"<title>",b"<title>wrong-",1),b"<!DOCTYPE x>"+good,b"<html>"):
                with patch.object(m,"_fetch",return_value=bad):
                    self.assertEqual(m._market_channel(name,NOW),("invalid-feed",[]))
        self.assertFalse(m.market_link("eia",link+"&next=invalid"))
        self.assertFalse(m.market_link("canada",url+"?a=b"))
        self.assertFalse(m.market_link("canada",url.replace("/daily-","/../daily-")))
        self.assertFalse(m.market_link("canada",url.replace(".gc.ca",".gc.ca.example")))

    def test_reuse_company_rss_without_ticker_and_keep_outages_separate(self):
        name="CNBC Business"
        channel,endpoint=m.PUBLISHER_FEEDS[name]
        url="https://www.cnbc.com/2026/12/22/automation-factory.html"
        body=rss("<title>"+channel+"</title>",item("Warehouse automation expands",url))
        shared=[]
        seen={}
        def fixture(link):
            if link==endpoint:return body
            if link==m.MARKET_FEEDS["bea"][2]:raise m.HTTPError(link,429,"",{},None)
            raise OSError
        with patch.object(m,"_fetch",side_effect=fixture)as fetch:
            status=m._reader({"FTNT"},NOW,seen,{},market=shared)
            self.assertFalse(seen)
            self.assertEqual(status[name],"checked")
            self.assertEqual(len(shared),1)
            data=m._market_pass(NOW,[],shared*2)
            self.assertEqual(data["items"],shared)
            self.assertEqual(data["coverage"]["bea"],"rate-limit")
            self.assertEqual(len(data["coverage"]),12)
            self.assertEqual(list(data["coverage"].values()).count("unavailable"),11)
            self.assertEqual(fetch.call_count,len(m.PUBLISHER_FEEDS)+len(m.MARKET_FEEDS))
            self.assertNotIn("Warehouse automation",str(data))
            self.assertNotIn("FTNT",str(data))
        self.assertNotIn(url,m._ALLOWED_REQUESTS)
        self.assertTrue(all(r[2] in m._ALLOWED_REQUESTS for r in m.MARKET_FEEDS.values()))

    def test_existing_url_with_a_revision_changes_version_only(self):
        url="https://insidelines.pjm.com/grid-capacity-update/"
        def fact(title,when=NOW):
            return m.market_item("pjm",title,url,when,NOW)
        first= fact("Updated grid capacity")
        self.assertEqual(first,fact("  UPDATED  grid CAPACITY "))
        correction=fact("Grid capacity 12% lower")
        self.assertEqual(first["id"],correction["id"])
        self.assertNotEqual(first["version"],correction["version"])
        self.assertIsNone(fact("Grid capacity",NOW+timedelta(seconds=1)))
        self.assertIsNone(fact("Grid capacity",NOW-timedelta(days=31)))


if __name__ == "__main__":
    unittest.main()
