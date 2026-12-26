"""Small offline fixtures of the public call index. No transcript content."""
import unittest
from unittest.mock import Mock

from engine import call_sources as calls


BASE = "https://stockanalysis.com/stocks/abc/transcripts/"
LATEST = ("71-q1-2025", "Q1 2025", "2024-11-19", "Nov 19, 2024")
PRIOR = ("64-q4-2024", "Q4 2024", "2024-08-28", "Aug 28, 2024")


def index(*events):
    cards, metadata = [], []
    for slug, title, day, label in events:
        cards.append(f'<li><a href="/stocks/abc/transcripts/{slug}/">Earnings Call: {title}</a>'
                     f'<button aria-controls="transcript-panel-{slug}"><span>{label}</span>'
                     '<span><svg></svg></span></button></li>')
        metadata.append(f'{{fiscalYear:{title[-4:]},detailSlug:"{slug}",'
                        f'eventDate:"{day}",eventTitle:"{title}",files:[]}}')
    return (f'<link rel="canonical" href="{BASE}"><ul>' + "".join(cards)
            + '</ul><script>{transcriptsLinkSymbol:"ABC",data:{transcripts:[' + ",".join(metadata)
            + '],transcriptMeta:{lastUpdated:"2024-12-22"}}}</script>').encode()


CALL = BASE + "71-q1-2025/"


def turn(name, role, *paragraphs):
    position = f'<div class="italic">{role}</div>' if role else ""
    body = "".join('<p>' + "".join(f'<span class="transcript-sentence">{sentence}</span>'
                                   for sentence in paragraph) + '</p>' for paragraph in paragraphs)
    return f'<div><div class="font-bold">{name}</div>{position}{body}</div>'


PREPARED = turn("Dana Gray", "CEO, ABC", ["Quarterly highlights.", "Over to questions."])
HANDOFF = turn("Operator", "", ["Our first question is from Morgan Lane."])
QUESTION = turn("Morgan Lane", "Analyst, Bank", ["Thank you."], ["What moved   revenue?"])
ANSWER = turn("Dana Gray", "CEO, ABC", ["Demand grew.", "Units &amp; prices rose."], ["We added capacity."])


def call(*turns):
    return (f'<link rel="canonical" href="{CALL}"><h1>Earnings Call: Q1 2025</h1>'
            '<p><span class="transcript-sentence">Summary only.</span></p>'
            '<div role="article" aria-label="Full transcript">' + "".join(turns) + "</div>").encode()


class CallSourcesTest(unittest.TestCase):
    def test_only_canonical_indices_and_quarterly_detail_paths(self):
        for url in (BASE, BASE + "71-q1-2025/", BASE.replace("/abc/", "/abc.b/")):
            self.assertTrue(calls.approved(url))
        for url in (None, BASE[:-1], BASE.upper(), BASE.replace("https", "http"),
                    BASE.replace("stockanalysis.com", "example.org"),
                    BASE.replace("/abc/", "/1234.tw/"), BASE.replace("/abc/", "/abc/../abc/"),
                    BASE + "123-agm-2024/", BASE + "123-q5-2024/", BASE + "0-q4-2024/",
                    BASE + "71-q1-2025/?ref=a", BASE + "#extra", BASE + "71-q1-2025/extra/"):
            self.assertFalse(calls.approved(url))

    def test_one_request_newest_distinct_quarters_by_event_date(self):
        older = ("59-q3-2024", "Q3 2024", "2024-05-20", "May 20, 2024")
        meeting = ("92-investor-day-2024", "Investor Day 2024", "2024-12-02", "Dec 2, 2024")
        get = Mock(return_value=index(older, PRIOR, meeting, LATEST, LATEST))
        self.assertEqual(calls.discover("ABC", get), [
            dict(url=BASE + "71-q1-2025/", date="2024-11-19", quarter="Q1 2025",
                 form="Third-party call transcript"),
            dict(url=BASE + "64-q4-2024/", date="2024-08-28", quarter="Q4 2024",
                 form="Third-party call transcript")])
        get.assert_called_once_with(BASE)

    def test_unmatched_or_ambiguous_metadata(self):
        raw = index(LATEST)
        for before, after in ((b"abc/transcripts/", b"xyz/transcripts/"),
                              (b'"ABC"', b'"XYZ"'),
                              (b"abc/transcripts/71", b"xyz/transcripts/71"),
                              (b"Earnings Call: Q1", b"Conference: Q1"),
                              (b"eventTitle:\"Q1", b"eventTitle:\"Q2"),
                              (b"fiscalYear:2025", b"fiscalYear:2024"),
                              (b"panel-71", b"panel-61"), (b"Nov 19", b"Nov 20"),
                              (b"2024-11-19", b"2024-11-31"), (b"eventDate", b"published")):
            with self.subTest(before=before):
                self.assertEqual(calls.discover("ABC", Mock(return_value=raw.replace(before, after))), [])
        clash = ("72-q1-2025", *LATEST[1:])
        self.assertEqual(calls.discover("ABC", Mock(return_value=index(LATEST, clash))), [])

    def test_unavailable_or_invalid_index(self):
        for data in (None, b"", bytes([255]), b"<html>Access denied</html>",
                     index(("82-q2-2099", "Q2 2099", "2099-04-05", "Apr 5, 2099"))):
            self.assertEqual(calls.discover("ABC", Mock(return_value=data)), [])
        self.assertEqual(calls.discover("ABC", Mock(side_effect=OSError)), [])

    def test_invalid_symbol_never_requested(self):
        get = Mock()
        for ticker in ("", "ABC/123", "2330.TW", "ABC..A", "ABC?test", None):
            self.assertEqual(calls.discover(ticker, get), [])
        get.assert_not_called()

    def test_number_visible_qa_paragraphs_only(self):
        next_call = turn("Operator", "", ["Next question."])
        close = turn("Operator", "", ["This concludes the call."])
        raw = call(PREPARED, HANDOFF, QUESTION, ANSWER, next_call, QUESTION, ANSWER, close)
        pair = ["Morgan Lane: Thank you.", "Morgan Lane: What moved revenue?",
                "Dana Gray: Demand grew. Units & prices rose.", "Dana Gray: We added capacity."]
        self.assertEqual(calls.exchange(CALL, raw), pair + ["Operator: Next question."] + pair)

    def test_exchange_requires_named_analyst_and_distinct_response(self):
        for turns in ((PREPARED,), (PREPARED, HANDOFF), (PREPARED, QUESTION, ANSWER),
                      (PREPARED, HANDOFF, QUESTION),
                      (PREPARED, HANDOFF, QUESTION.replace("?", "."), ANSWER),
                      (PREPARED, HANDOFF, QUESTION.replace("Morgan Lane", "Unknown Analyst"), ANSWER),
                      (PREPARED, HANDOFF, QUESTION, ANSWER.replace("Dana Gray", "Morgan Lane")),
                      (PREPARED, HANDOFF, QUESTION, ANSWER.replace("Dana Gray", "Unknown Speaker")),
                      (PREPARED, HANDOFF, QUESTION, ANSWER.replace("CEO", "Analyst"))):
            self.assertEqual(calls.exchange(CALL, call(*turns)), [])

    def test_exchange_requires_matching_detail_identity_and_intact_markup(self):
        raw = call(PREPARED, HANDOFF, QUESTION, ANSWER)
        for url in (BASE, CALL.replace("abc", "xyz"), CALL.replace("q1", "q2"), CALL + "?extra"):
            self.assertEqual(calls.exchange(url, raw), [])
        for data in (None, raw[:-8], raw.replace(b"Q1 2025", b"Q1 2024"),
                     raw.replace(b'<span class=', b'<span hidden class='),
                     raw.replace(b'<div role=', b'<div hidden><div role=') + b'</div>',
                     raw.replace(b'<div role=', b'<template><div role=') + b'</template>',
                     raw.replace(b'transcript-sentence', b'other'),
                     raw.replace(b'</p>', b''), raw.replace(b'Full transcript', b'Summary')):
            self.assertEqual(calls.exchange(CALL, data), [])
