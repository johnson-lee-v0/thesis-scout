from datetime import date, datetime, timezone
import unittest

from engine import dispersion


class MultipleDistance(unittest.TestCase):
    def sample(self, values=(2, 3, 4), current=5, peers=(4, 5, 6), metric="ps"):
        now = datetime(2026, 12, 22, tzinfo=timezone.utc)
        close = "2026-12-18"
        history = [dict(day=f"{2021+i}-12-18", **{metric: x}) for i, x in enumerate(values)]
        history = [dict(day="2021-12-17", **{metric: 500})] + history + [
            dict(day=close, **{metric: 400}), dict(day="2026-12-19", **{metric: 300})]
        prices = {"XYZ": dict(date=close, ratios={metric: current}),
                  "OTHER": dict(date="2026-12-17", ratios={metric: 1000})}
        prices.update({str(i): dict(date=close, ratios={metric: x}) for i, x in enumerate(peers)})
        return dispersion.build([dict(ticker="XYZ")], prices, {"XYZ": dict(history=history)},
                                [dict(tickers=list(prices))], now)["XYZ"][metric]

    def test_history_excludes_today_and_future_and_uses_close(self):
        stats = self.sample()
        self.assertEqual(stats["fromDate"], "2021-12-18")
        own = stats["own"]
        self.assertEqual((own["start"], own["end"], own["n"]), ("2021-12-18", "2023-12-18", 3))
        self.assertEqual((own["mean"], own["median"], own["sd"], own["z"]), (3, 3, 1, 2))
        self.assertTrue(own["sparse"])

    def test_sample_deviation_excludes_issuer_and_different_dates(self):
        stats = self.sample(current=3, metric="pfcf")
        peer = stats["peer"]
        self.assertEqual((peer["mean"], peer["n"], peer["z"]), (5, 3, -2))
        self.assertEqual(stats["own"]["z"], 0)
        self.assertAlmostEqual(self.sample(peers=(4, 6), current=4)["peer"]["z"], -(0.5**0.5))

    def test_unsupported_ratios_and_flat_series(self):
        for key in dispersion.METRICS:
            stats = self.sample((None, 2, 0, -4, 3), peers=(5, None, -1), metric=key)
            self.assertEqual((stats["own"]["n"], stats["peer"]["n"]), (2, 1))
            self.assertIsNone(stats["own"]["z"])
            self.assertIsNone(stats["peer"]["z"])
        flat = self.sample((4, 4, 4), peers=(3, 3), current=5)
        self.assertEqual(flat["own"]["sd"], 0)
        self.assertIsNone(flat["own"]["z"])
        self.assertIsNone(flat["peer"]["z"])
        self.assertIsNone(self.sample(current=None)["own"]["z"])

    def test_leap_day_and_future_price(self):
        self.assertEqual(dispersion.cutoff(date(2024, 2, 29)), date(2019, 2, 28))
        with self.assertRaises(ValueError):
            dispersion.build([dict(ticker="XYZ")], {"XYZ": dict(date="2026-12-22")},
                             {}, [], date(2026, 12, 21))

    def test_quarterly_coverage(self):
        past = [dict(day=f"{year}-{month:02}-15", ev=year-2000) for year in range(2022, 2027)
                for month in (3, 6, 9, 12)]
        quote = {"XYZ": dict(date="2026-12-18", ratios={"ev": 25})}
        case = dispersion.build([dict(ticker="XYZ")], quote, {"XYZ": dict(history=past)},
                                [], date(2026, 12, 22))["XYZ"]["ev"]
        self.assertFalse(case["own"]["sparse"])
        self.assertIsNone(case["peer"]["z"])
