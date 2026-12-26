"""Synthetic issuer pages only. No requests or external parser dependencies."""
import unittest
from urllib.parse import urlsplit

import guard
from engine import issuer_sites as ir


HOME = ir.SITES["INTU"]
RESULTS = HOME + "financial-information/financial-results"
DAY = HOME + "news-events/investor-day"


class FilingIndexDateTest(unittest.TestCase):
    path = "/sec-filings/all-sec-filings/content/0000319201-26-000027/klac-20260630.htm"
    url = ir.SITES["KLAC"].rstrip("/") + path

    def row(self, day="08/06/26", form="10-K", href=None):
        return (f'<tr><td class="spr-sec-date">{day}</td><td class="spr-sec-form">'
                f'<a href="{href or self.path}" class="fancybox fancybox.iframe">{form}</a></td></tr>')

    def lookup(self, rows, ticker="KLAC", form="10-K", url=None):
        return ir.index_date(ticker,form,url or self.url,"<table>"+rows+"</table>")

    def test_exact_filing_in_a_table_of_other_accessions(self):
        other = self.path.replace("000027","000028")
        quarter = self.path.replace("000027","000031").replace("20260630","20260930")
        rows = self.row("08/07/26",href=other) + self.row() + self.row("11/04/26","10-Q",quarter)
        self.assertEqual(self.lookup(rows), "2026-08-06")
        self.assertEqual(self.lookup(rows,form="10-Q",url=ir.SITES["KLAC"].rstrip("/")+quarter),
                         "2026-11-04")
        self.assertEqual(self.lookup(self.row(href=self.url)), "2026-08-06")

    def test_issuer_form_and_mirror_path_must_match(self):
        self.assertEqual(self.lookup(self.row(),ticker="INTU"), "")
        self.assertEqual(self.lookup(self.row(),form="10-Q"), "")
        for form in ("10-K/A", "10-Q", "10-K and 10-Q", "8-K"):
            with self.subTest(form=form):
                self.assertEqual(self.lookup(self.row(form=form)), "")
        for path in (self.path.replace("000027","000026"), self.path.replace("20260630","20260331"),
                     self.path.replace("klac-","intu-"), self.path+"?page=1", HOME.rstrip("/")+self.path):
            with self.subTest(path=path):
                self.assertEqual(self.lookup(self.row(href=path)), "")
        for url in (self.url.replace("klac-","intu-"), self.url+"?page=1", HOME.rstrip("/")+self.path):
            with self.subTest(url=url):
                self.assertEqual(self.lookup(self.row(href=url),url=url), "")

    def test_ambiguous_dates_and_neighbouring_rows(self):
        for bad in ("", "02/30/26", "13/06/26", "08/06/26 08/07/26"):
            with self.subTest(day=bad):
                self.assertEqual(self.lookup(self.row(day=bad)), "")
        self.assertEqual(self.lookup(self.row()+self.row("08/07/26")), "")
        extra = '<td class="spr-sec-date">08/07/26</td>'
        self.assertEqual(self.lookup(self.row().replace("<tr>","<tr>"+extra)), "")
        split = self.row().replace("</td><td", "</td></tr><tr><td")
        self.assertEqual(self.lookup(split), "")
        self.assertEqual(self.lookup(self.row().replace("spr-sec-date","period-end")), "")

    def test_script_and_hidden_rows_never_supply_dates(self):
        other = self.row("08/07/26")
        for hidden in ("<script>"+other+"</script>", "<template>"+other+"</template>",
                       other.replace("<tr>","<tr hidden>"),
                       other.replace("<tr>",'<tr aria-hidden="true">'),
                       other.replace("<tr>",'<tr style="display: none">')):
            with self.subTest(markup=hidden):
                self.assertEqual(self.lookup(hidden), "")
                self.assertEqual(self.lookup(hidden+self.row()), "2026-08-06")


class IssuerSitesTest(unittest.TestCase):
    def test_home_is_explicit_and_issuer_specific(self):
        self.assertEqual(HOME, "https://investors.intuit.com/")
        for ticker, url in ir.SITES.items():
            with self.subTest(ticker=ticker):
                self.assertIn(urlsplit(url).netloc, guard.HOSTS)
                self.assertTrue(ir.approved(ticker, url))
        self.assertFalse(ir.approved("INTU", ir.SITES["NVDA"]))
        self.assertFalse(ir.approved("OTHER", HOME))
        self.assertFalse(ir.approved("INTU", None))

    def test_navigation_is_one_hop_with_stable_order(self):
        page = b"""
            <a href="/news-events/ir-calendar">IR Calendar</a>
            <a href="news-events/investor-day"><span>Investor</span> Day</a>
            <a href="/news-events/presentations">View all presentations</a>
            <a href="./financial-information/financial-results" aria-label="Financial Results"></a>
            <a href="news-events/investor-day">View All Investor Day Events</a>
            <a href="/sec-filings/quarterly-reports">Quarterly Reports</a>
            <a href="/news-events/ir-calendar/detail/meeting">Annual Meeting</a>
            <a href="/news-events/presentations/rss">RSS</a>
            <a href="/news-events/press-releases/detail/a">Quarterly results</a>
        """
        self.assertEqual(ir.links("INTU", HOME, page), [
            dict(kind="events", url=HOME+"news-events/ir-calendar"),
            dict(kind="investor_day", url=DAY),
            dict(kind="presentations", url=HOME+"news-events/presentations"),
            dict(kind="results", url=RESULTS),
        ])
        self.assertEqual(ir.links("INTU", RESULTS, page), [])
        self.assertEqual(ir.links("META", HOME, page), [])

    def test_transcript_label_is_a_candidate_even_with_script_filename(self):
        page = b"""
            <a href="/files/Q1_FY27_Earnings_Script.pdf"
               aria-label="PDF transcript of earnings release dated Q1 2027">PDF</a>
            <a href="../files/Q4+FY26+Earnings+Script.pdf"><span>Transcript</span></a>
            <a href="q3%20transcript%20%281%29.PDF#page=8">Download</a>
            <a href="q3%20transcript%20%281%29.PDF">Transcript</a>
            <a href="Q4+FY26+Earnings+Script.pdf">Script</a>
            <a href="prepared_remarks.pdf">Call Transcript</a>
            <a href="preparedScript.pdf">Call Transcript</a>
            <a href="document.pdf">Transcript of prepared remarks</a>
            <a href="webcast.html">Transcript</a>
        """
        self.assertEqual(ir.links("INTU", RESULTS, page), [
            dict(url=HOME+"files/Q1_FY27_Earnings_Script.pdf", kind="transcript"),
            dict(url=HOME+"files/Q4+FY26+Earnings+Script.pdf", kind="transcript"),
            dict(url=HOME+"financial-information/q3%20transcript%20%281%29.PDF", kind="transcript"),
        ])

    def test_deck_selection_uses_anchor_or_file_and_excludes_other_pdfs(self):
        page = b"""
            <a href="fact.pdf">Investor Day Fact Sheet</a>
            <a href="Investor+Day+Fact+Sheet.pdf">Presentation</a>
            <a href="/files/ID_FY27_PRINT_FINAL-rev2.pdf" aria-label="Presentation PDF">PDF</a>
            <a href="quarterly-slides.pdf">PDF</a>
            <a href="annual_report.pdf">Investor Day</a>
            <a href="meeting.pdf">Annual Stockholder Meeting Presentation</a>
            <a href="10-Q.pdf">Presentation</a>
            <a href="opaque.pdf"><img alt="Investor presentation"></a>
            <a href="document.pdf">Download</a>
        """
        self.assertEqual(ir.links("INTU", DAY, page), [
            dict(url=HOME+"files/ID_FY27_PRINT_FINAL-rev2.pdf", kind="deck"),
            dict(url=HOME+"news-events/quarterly-slides.pdf", kind="deck"),
            dict(url=HOME+"news-events/opaque.pdf", kind="deck"),
        ])

    def test_document_endpoints_and_inert_markup(self):
        page = b"""
            <a href="/node/100/pdf" title="Q2 call transcript">Download</a>
            <a href="/static-files/12345678-1234-1234-1234-123456789012">Investor deck</a>
            <a href="/node/101/pdf">Unknown document</a>
            <a href="inert.pdf"><script>Transcript</script></a>
            <template><a href="/template.pdf">Transcript</a></template>
            <a href="one.pdf" href="two.pdf">Transcript</a>
            <a hidden href="hidden.pdf">Transcript</a>
        """
        root = ir.SITES["NXPI"]
        self.assertEqual(ir.links("NXPI", root, page), [
            dict(url=root+"node/100/pdf", kind="transcript"),
            dict(url=root+"static-files/12345678-1234-1234-1234-123456789012", kind="deck"),
        ])

    def test_bad_links_never_leave_the_issuer_or_carry_parameters(self):
        host = urlsplit(HOME).netloc
        unsafe = [HOME.replace("https", "http"), "//"+host+"/", "https:"+host+"/",
                  HOME.replace(host, host+".example"), HOME.replace(host, "user@"+host),
                  HOME.replace(host, host+":443"), HOME.replace(host, "other."+host),
                  HOME+"%2e%2e/", HOME+"%252f", HOME+"%5C", HOME+"%"+format(0, "02x"), HOME+"%0a",
                  HOME+"ab\\cd/", HOME+"?page=", HOME+"#other", HOME+"bad path/",
                  HOME+"\n", HOME+"%gg", HOME+"a//b/", HOME+"/", HOME+"a?x=1&b="]
        for prefix in unsafe:
            with self.subTest(prefix=prefix):
                url = prefix+"deck.pdf"
                self.assertFalse(ir.approved("INTU", url))
                page = ('<a href="'+url+'">Presentation</a>').encode()
                self.assertEqual(ir.links("INTU", HOME, page), [])
        self.assertFalse(ir.approved("INTU", HOME+"a/../deck.pdf"))


if __name__ == "__main__":
    unittest.main()
