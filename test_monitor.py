"""Offline checks. No test inputs are included in the website."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch, MagicMock

import monitor as m

NOW = datetime(2026, 12, 22, 18, tzinfo=timezone.utc)
COMPANIES = [{"ticker": "IA", "company": "Innovative Aerosystems"},
             {"ticker": "CPRT", "company": "Copart"}]
SITE = "https://www.undiscoveredcompounders.com/p/"
NEWS = "https://news.google.com/rss/articles/"
DATE = "Tue, 22 Dec 2026 08:00:00 GMT"


def item(title, url, date=DATE):
    return f"<item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate></item>"


def rss(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


def simulate(articles, previous=None, now=NOW):
    def request(url):
        for key, source in m.SOURCES.items():
            if url.split("?")[0] == source["url"] and key in articles:
                return articles[key]
        raise OSError("simulated connection failure")
    with patch.object(m, "_fetch", side_effect=request):
        snapshot = m.collect(COMPANIES, previous or {}, now=now)
    return snapshot, {s["id"]: s for s in snapshot["sources"]}


class MonitorTests(unittest.TestCase):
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
        rows = [item("Copart releases results", NEWS + "A" * 17 + str(i) + "?oc=5")
                for i in range(6)]
        rows += [item("IA state vote", NEWS + "B" * 18),
                 item("Innovative Aerosystems results", NEWS + "C" * 18)]
        result, records = simulate({"news": rss(*rows)})
        self.assertEqual(records["news"]["count"], m.NEWS_PER_COMPANY + 1)
        self.assertTrue(all(r["tickers"] and "?" not in r["url"] for r in result["events"]))
        self.assertEqual(sum("IA" in r["tickers"] for r in result["events"]), 1)

    def test_pulse_review_and_publication_validation(self):
        reviewed = "2026-12-22T17:45:00Z"
        row = {"title": "Copart reports", "published_at": "2026-12-21",
               "url": "https://www.sec.gov/Archives/edgar/data/123/report.htm",
               "reviewed_at": reviewed}
        row["reading_review"] = {"reviewed_at": reviewed, "content_hash": m._review_hash(row)}
        publication = {"repository_url": "https://github.com/johnson-lee-v0/ai-news",
                       "reviewed_at": reviewed, "draft": False}

        def run():
            data = {"publication": publication, "articles": [row]}
            return simulate({"pulse": json.dumps(data).encode()})[0]["events"]

        self.assertEqual(run()[0]["tickers"], ["CPRT"])
        publication["draft"] = True
        self.assertFalse(run())
        publication.update(draft=False, reviewed_at="2026-12-01")
        self.assertFalse(run())
        publication["reviewed_at"] = reviewed
        row["title"] = "Modified after review"
        self.assertFalse(run())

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


if __name__ == "__main__":
    unittest.main()
