"""Synthetic issuer pages only. No requests or external parser dependencies."""
import unittest
from urllib.parse import urlsplit

import guard
from engine import issuer_sites as ir


HOME = ir.SITES["INTU"]
RESULTS = HOME + "financial-information/financial-results"
DAY = HOME + "news-events/investor-day"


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
