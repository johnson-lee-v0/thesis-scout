"""Offline fixtures for private market data, with no real credentials or network."""
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from engine import alpaca_feed as feed
from engine import market

NOW = datetime(2026, 12, 24, 18, 30, tzinfo=timezone.utc)
A = dict(ticker="ABC", priceDate="2026-12-21", currency="USD", price=23)
B = dict(ticker="DEF", priceDate="2026-12-22", currency="USD")
CAL = [dict(date="2026-12-23", close="16:00"), dict(date="2026-12-24", close="13:00")]
DAY = dict(t="2026-12-24T05:00:00Z", o=23.1, h=25, l=22, c=24, v=500.0)
EMPTY = dict(corporate_actions={})


def listed(c):
    return {"symbol": c["ticker"], "exchange": "NYSE", "status": "active",
            "tradable": True, "class": "us_equity"}


def more(page):
    page["next_page_token"] = "another"
    return page


class AlpacaTests(unittest.TestCase):
    def test_calendar_early_close_pagination_and_unpriced_lead(self):
        pages = [CAL, [listed(A), listed(B)], more(dict(EMPTY)), EMPTY,
                 more(dict(bars={"ABC": [DAY]})), dict(bars={"DEF": [DAY]})]
        with patch.object(feed, "_get", side_effect=pages) as get:
            quotes = feed.collect([A, B], NOW)
        self.assertEqual(quotes["ABC"]["price"], 24)
        self.assertEqual(quotes["DEF"]["status"], "ok")
        calls = get.call_args_list
        self.assertEqual([call.args[0] for call in calls], [feed._CALENDAR[0], feed._ASSETS[0],
                         feed._ACTIONS, feed._ACTIONS, feed._BARS, feed._BARS])
        self.assertEqual(calls[2].args[1]["start"], A["priceDate"])
        self.assertEqual(calls[3].args[1]["page_token"], "another")
        params = calls[-1].args[1]
        self.assertEqual(params["page_token"], "another")
        self.assertEqual(params["symbols"], "ABC,DEF")
        self.assertEqual(params["timeframe"], "1Day")
        self.assertEqual(params["adjustment"], "raw")
        self.assertEqual(params["feed"], "sip")
        self.assertEqual(params["asof"], "-")
        self.assertEqual(params["end"], "2026-12-24T13:00:00-05:00")

    def test_no_partial_day_holiday_or_old_fallback(self):
        for now in (NOW.replace(minute=29), NOW.replace(day=25)):
            pages = [CAL, [listed(A)], EMPTY, dict(bars={})]
            with patch.object(feed, "_get", side_effect=pages) as get:
                row = feed.collect([A], now, live=True)["ABC"]
            self.assertIsNone(row["price"])
            self.assertEqual(get.call_args_list[0].args[0], feed._CALENDAR[1])
            self.assertEqual(get.call_args_list[1].args[0], feed._ASSETS[1])
            self.assertEqual(get.call_args_list[-1].args[1]["end"][:10],
                             "2026-12-23" if now.day == 24 else "2026-12-24")

    def test_reject_untradable_or_ambiguous_securities_before_bars(self):
        for updates in [dict(status="inactive"), dict(exchange="OTC"),
                        dict(tradable=False), {"class": "crypto"}, dict(symbol="MISS")]:
            with patch.object(feed, "_get", side_effect=[CAL, [{**listed(A), **updates}]]) as get:
                row = feed.collect([A], NOW)["ABC"]
            self.assertEqual(get.call_count, 2)
            self.assertEqual(row["reason"], market.REASONS["listing"])

    def test_actions_on_either_party_late_page_and_other_unaffected(self):
        for kind, action in [("forward_splits", dict(symbol="ABC")),
                             ("name_changes", dict(old_symbol="ABC", new_symbol="NEW")),
                             ("stock_mergers", dict(acquiree_symbol="ABC", acquirer_symbol="QRS"))]:
            groups = {kind: [action], "cash_dividends": [dict(symbol="DEF")]}
            pages = [CAL, [listed(A), listed(B)], more(dict(EMPTY)),
                     dict(corporate_actions=groups), dict(bars={"DEF": [DAY]})]
            with patch.object(feed, "_get", side_effect=pages) as get:
                quotes = feed.collect([A, B], NOW)
            self.assertEqual(quotes["ABC"]["reason"], market.REASONS["action"])
            self.assertIsNone(quotes["ABC"]["price"])
            self.assertEqual(quotes["DEF"]["status"], "ok")
            self.assertEqual(get.call_args_list[-1].args[1]["symbols"], "DEF")

    def test_pagination_fails_closed_without_publishing_partial_result(self):
        for tail in [[more(dict(EMPTY)), more(dict(EMPTY))],
                     [EMPTY, more(dict(bars={"ABC": [DAY]})), OSError("discard")],
                     [dict(corporate_actions={"stock_mergers": [{}]})]]:
            with patch.object(feed, "_get", side_effect=[CAL, [listed(A)], *tail]):
                record = feed.collect([A], NOW)
            self.assertIsNone(record["ABC"]["price"])
            self.assertNotIn("discard", str(record))

    def test_batches_are_isolated(self):
        with patch.object(feed, "_BATCH", 1), patch.object(feed, "_get", side_effect=[
                CAL, [listed(A), listed(B)], OSError(), EMPTY, dict(bars={"DEF": [DAY]})]):
            quotes = feed.collect([A, B], NOW)
        self.assertIsNone(quotes["ABC"]["price"])
        self.assertEqual(quotes["DEF"]["price"], 24)

    def test_price_basis_and_complete_day_required(self):
        for bars in [[{**DAY, "v": 0}], [{**DAY, "c": False}], [{**DAY, "c": 26}],
                     [{**DAY, "t": "2026-12-23T05:00:00Z"}], [DAY, DAY], [DAY]]:
            with patch.object(feed, "_get", side_effect=[
                    CAL, [listed(A)], EMPTY, dict(bars={"ABC": bars})]):
                row = feed.collect([{**A, "priceDate": "2026-12-24"}], NOW)["ABC"]
            self.assertIsNone(row["price"])

    def test_request_boundary_and_no_credential_echo(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(feed, "build_opener") as build:
            self.assertIsNone(feed.collect([A], NOW)["ABC"]["price"])
            build.assert_not_called()
            os.environ["APCA_API_KEY_ID"] = "fixture-id"
            os.environ["APCA_API_SECRET_KEY"] = "fixture-value"
            for wrong in [feed._ASSETS[0] + "/other", "https://example.com/"]:
                with self.assertRaises(ValueError):
                    feed._get(wrong, {})
            build.assert_not_called()
            build.return_value.open.side_effect = OSError("fixture-value")
            result = feed.collect([A], NOW)
            self.assertNotIn("fixture", str(result))
            req = build.return_value.open.call_args.args[0]
            self.assertEqual(req.get_method(), "GET")
            self.assertNotIn("fixture", req.full_url)
            self.assertEqual(req.get_header("Apca-api-secret-key"), "fixture-value")
            self.assertEqual(req.get_header("Apca-api-key-id"), "fixture-id")
            build.assert_called_once_with(market._NoRedirect)
