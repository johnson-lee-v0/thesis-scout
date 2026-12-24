"""Offline publishing and audit trail regressions."""
import copy
import hashlib
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import guard
import monitor
import publish as p


def source_data(rows, prior, now):
    event = monitor._event("compounders", "XPEL review",
                           "https://www.undiscoveredcompounders.com/p/xpel-stock-analysis",
                           "2026-12-22T12:00:00Z", now, rows, now)
    sources = [dict(s, id=k, status="ok", lastSuccess=monitor._stamp(now),
                    count=int(k == "compounders")) for k, s in monitor.SOURCES.items()]
    return dict(events=[event], sources=sources)


class Publication(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((p.ROOT / "reviews.json").read_bytes())
        self.now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.rows = [next(row for row in self.rows if row["ticker"] == "XPEL")]
        self.rows[0]["reviewDate"] = "2026-12-22"
        self.rows[0]["priceDate"] = "2026-12-21"
        self.next = self.now + timedelta(days=1)
        self.url = p.ACTIONS + "12345"
        patcher = patch.object(monitor, "collect", side_effect=source_data)
        self.collect = patcher.start()
        self.addCleanup(patcher.stop)

    def first(self):
        return p.edition(copy.deepcopy(self.rows), {}, self.now, self.url)

    def test_repeat_does_not_change_review_or_double_count(self):
        first = self.first()
        second = p.edition(self.rows, first, self.next)
        self.assertEqual([r["newCount"] for r in second["runs"]], [0, 1])
        self.assertEqual(first["companies"], second["companies"])

    def test_review_history_has_original_attribution(self):
        before = self.first()
        self.rows[0].update(reviewDate="2026-12-23", headline="New research", target=35)
        revised = p.edition(self.rows, before, self.next)
        snapshot = revised["companies"][0]["history"][0]
        for k in p.REVIEW:
            self.assertEqual(snapshot[k], before["companies"][0][k])
        self.assertEqual(snapshot["date"], "2026-12-22")
        with self.assertRaises(ValueError):
            p.edition(before["companies"], revised, self.next)

    def test_a_changed_test_preserves_original_threshold(self):
        before = self.first()
        self.rows[0]["trigger"] = "Compare the latest margin with the prior period."
        revised = p.edition(self.rows, before, self.next)
        snapshot = revised["companies"][0]["history"][0]
        for k in p.CONTEXT:
            self.assertEqual(snapshot[k], before["companies"][0][k])

    def test_same_day_revisions_keep_published_order_on_replay(self):
        row = self.rows[0]
        first = {key: row[key] for key in p.REVIEW}
        first.update(date=row["reviewDate"], headline="Earlier assessment")
        row["history"] = [first]
        before = self.first()
        row["trigger"] = "Check the disclosed annual operating margin."
        amended = p.edition(copy.deepcopy(self.rows), before, self.next)
        repeated = p.edition(copy.deepcopy(self.rows), amended, self.next)
        expected = amended["companies"][0]["history"]
        self.assertEqual(len(expected), 2)
        self.assertEqual(expected[0]["trigger"], before["companies"][0]["trigger"])
        self.assertEqual(repeated["companies"][0]["history"], expected)

    def test_hosted_history_and_urls(self):
        previous = self.first()
        p.validate(p.load_json("data.json", json.dumps(previous).encode()), self.now)
        for field in ["events", "sources", "companies", "runs"]:
            bad = copy.deepcopy(previous)
            bad[field][0]["extra"] = "hidden"
            with self.assertRaises(ValueError):
                p.edition(self.rows, bad, self.next)
        previous["events"][0]["url"] = "https://github.com/johnson-lee-v0/"
        with self.assertRaises(ValueError):
            p.edition(self.rows, previous, self.next)
        with self.assertRaises(ValueError):
            p.edition(self.rows, {}, self.now, self.url + "/redirect")

    def test_non_pulse_cannot_claim_a_pulse_review(self):
        doc = self.first()
        doc["events"][0]["pulseReview"] = {"at": doc["asOf"], "implication": "Another source"}
        with self.assertRaises(ValueError):
            p.validate(doc, self.now)

    def test_hosted_never_resets_on_missing_page(self):
        with patch.object(p, "build_opener") as fetch:
            fetch.return_value.open.side_effect = p.HTTPError(p.PREVIOUS, 404, "", {}, None)
            with self.assertRaises(p.HTTPError):
                p.hosted_previous()
            self.assertEqual(fetch.return_value.open.call_count, 1)

    def test_invalid_price_or_source(self):
        for edit in (dict(price=float("nan")), dict(target=-1), dict(evidence=[]),
                     dict(decision="Trade"), dict(priceDate="2026-12-25"), dict(extra=True)):
            with self.assertRaises(ValueError):
                p.edition([{**self.rows[0], **edit}], {}, self.now)

    def test_empty_initial_collection_stops(self):
        self.collect.side_effect = None
        self.collect.return_value = dict(events=[], sources=source_data(self.rows, {}, self.now)["sources"])
        with self.assertRaises(ValueError):
            self.first()

    def test_toronto_schedule(self):
        workflow = (p.ROOT / ".github/workflows/daily.yml").read_text()
        self.assertEqual(workflow.count("cron:"), 1)
        self.assertIn("    - cron: '17 0-6,12-19,23 * * *'\n      timezone: 'America/Toronto'", workflow)
        self.assertIn("publish.refresh_due()", workflow)
        self.assertEqual(workflow.count("if: steps.window.outputs.due == 'true'"), 3)
        self.assertIn("if: needs.build.outputs.due == 'true'", workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("branches: [main]", workflow)

    def test_scheduled_editions_use_toronto_time(self):
        # 04:00 and 17:00 local, including both daylight saving transitions.
        for day, hours in [("2026-12-24", (9, 22)), ("2027-03-14", (8, 21)),
                           ("2027-11-07", (9, 22))]:
            for hour in hours:
                with self.subTest(day=day, hour=hour):
                    start = p.iso(f"{day}T{hour:02d}:00:00Z")
                    prev = start - timedelta(seconds=1)
                    stamp = monitor._stamp
                    self.assertFalse(p.scheduled_due(prev, stamp(prev)))
                    self.assertTrue(p.scheduled_due(start, stamp(prev)))
                    late = start + timedelta(hours=6)
                    self.assertTrue(p.scheduled_due(late, stamp(prev)))
                    self.assertFalse(p.scheduled_due(late, stamp(start)))
        with self.assertRaises(ValueError):
            p.scheduled_due(self.now, monitor._stamp(self.next))

    def test_only_scheduled_runs_skip_a_live_edition(self):
        for event, run, expected in [("schedule", "10", False), ("schedule", "1", True),
                                     ("push", "10", True), ("workflow_dispatch", "10", True)]:
            with self.subTest(event=event, run=run), \
                    patch.dict(p.os.environ, GITHUB_RUN_NUMBER=run, GITHUB_EVENT_NAME=event), \
                    patch.object(p, "hosted_previous", return_value=self.first()) as fetch, \
                    patch.object(p, "scheduled_due", return_value=False):
                self.assertEqual(p.refresh_due(), expected)
                self.assertEqual(fetch.called, not expected)

    def test_permission_syntax_is_narrow(self):
        manifest = ".github/workflows/daily.yml"
        field = "persist-" + "credentials" + ": "
        guard.inspect(manifest, (field + "false").encode())
        with self.assertRaises(guard.Blocked):
            guard.inspect(manifest, (field + "true").encode())

    def test_build_isolated(self):
        with self.assertRaises(ValueError):
            p.build(p.ROOT / "edition", {})
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "site"
            with patch.object(p, "edition", return_value=self.first()):
                p.build(out, {})
            self.assertEqual(guard.scan(out, "site"), len(guard.SITE))
            page = (out / "index.html").read_text()
            for asset in ("app.js", "styles.css"):
                version = hashlib.sha256((out / asset).read_bytes()).hexdigest()[:12]
                self.assertIn(f'"./{asset}?v={version}"', page)
            with self.assertRaises(ValueError):
                p.build(out, {})


if __name__ == "__main__":
    unittest.main()
