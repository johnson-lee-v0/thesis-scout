"""Offline regression checks for the public discovery universe."""
from datetime import date, datetime, timezone
import json
import unittest
from unittest.mock import patch
from engine import indexscan as ix

NOW = date(2026, 12, 22)
NEXT = date(2026, 12, 23)


def _holdings(tickers):
    prefix = ("Fund Holdings as of,\"Dec 22, 2026\"\n"
              "Ticker,Type,Asset Class,Exchange\n"
              "HOLX,EQUITY,Equity,NO MARKET\n"
              "SKYD/WS US,WARRANT,Equity,NYSE\n"
              "SYY,EQUITY,Equity,NYSE\n")
    return (prefix + "".join(f"{s.replace('.', ' ')},EQUITY,Equity,NYSE\n"
                             for s in tickers)).encode()


def _filings():
    header = "CIK|Company Name|Form Type|Date Filed|File Name\n"
    events = ["320193|Example|8-K|20261223|edgar/data/320193/0000320193-26-000123.txt"] * 2
    events.append("320193|Example|8-K|20261217|edgar/data/320193/0000320193-26-000111.txt")
    events += [f"320193|Example|4|20261223|edgar/data/320193/0000320193-26-{n:06d}.txt"
               for n in range(45)]
    return (header + "\n".join(events)).encode()


class IndexTests(unittest.TestCase):
    def test_tracked_ciks_do_not_inherit_index_coverage(self):
        book = {"NEW":dict(cik=12345)}
        old = dict(rows=[], filingDates=["2026-12-22","2026-12-21","2026-12-18"],filingStatus="ok")
        def empty(_, day, eligible):
            self.assertEqual(set(eligible), {12345})
            return {}
        with patch.object(ix, "_get", return_value=b""), patch.object(ix, "_read_day", side_effect=empty) as read:
            first = ix.tracked(NOW, {"indexScan":old}, book, True)
            self.assertEqual(first["filingStatus"], "ok")
            self.assertEqual(read.call_count, 3)
            read.reset_mock()
            second = ix.tracked(NOW, {"indexScan":first}, book, True)
            self.assertEqual(second, first)
            self.assertEqual(read.call_count, 1)
        with patch.object(ix, "_get", side_effect=[b"",OSError(),b""]), patch.object(ix,"_read_day",side_effect=empty):
            self.assertEqual(ix.tracked(NOW, {"indexScan":old}, book, True)["filingStatus"], "partial")


    def setUp(self):
        self.doc = ix.build(NOW)
        self.rows = self.doc["rows"]
        self.symbols = {t: row for row in self.rows for t in row["tickers"]}

    def test_snapshot(self):
        self.assertLess(len(json.dumps(self.doc, ensure_ascii=False).encode()), 400000)
        self.assertEqual(len(self.symbols), 503)
        self.assertEqual(len({r["cik"] for r in self.rows}), 500)
        self.assertNotIn("-", self.symbols)
        for a, b in (("GOOG", "GOOGL"), ("NWS", "NWSA"), ("FOX", "FOXA")):
            self.assertIs(self.symbols[a], self.symbols[b])
        self.assertTrue({"BRK.B", "BF.B"} <= self.symbols.keys())
        self.assertAlmostEqual(self.symbols["GOOGL"]["weight"], 4.864879)
        self.assertEqual(sum(len(r["filings"]) for r in self.rows), 54)
        self.assertEqual(sum(r["url"] is not None for r in self.rows), 426)
        self.assertEqual(sum(r["growth"] is not None for r in self.rows), 370)

    def test_compatible_measures(self):
        for r in self.rows:
            if r["url"] is None:
                self.assertTrue(all(r[k] is None for k in ("end", "eps", "margin", "growth")))
                continue
            self.assertTrue(357 <= (ix._day(r["end"]) - ix._day(r["priorEnd"])).days <= 373)
            for key in ("Sales", "Eps", "Op", "Net"):
                self.assertEqual(r[key.lower()] is None, r["prior" + key] is None)
            if r["growth"] is not None:
                self.assertAlmostEqual(r["growth"], (r["sales"] / r["priorSales"] - 1)*100, delta=.0051)
            if r["margin"] is not None:
                self.assertAlmostEqual(r["margin"], r["op"]/r["sales"]*100, delta=.0051)
        self.assertEqual(self.symbols["META"]["sales"], 64601)
        self.assertEqual(self.symbols["META"]["margin"], 20.1)
        self.assertEqual(self.symbols["BRK.B"]["sales"], 105647)
        self.assertIsNone(self.symbols["CPT"]["sales"])
        self.assertIn("8-for-1", self.symbols["SNDK"]["note"])
        self.assertIn("Pizza Hut", self.symbols["YUM"]["note"])

    def test_rejects_invalid_data_and_future_dates(self):
        for key, value in (("sales", 0), ("url", "invalid"), ("tickers", ["BAD"])):
            with self.subTest(key=key):
                self.doc["rows"][0][key] = value
                with self.assertRaises(ValueError):
                    ix.validate(self.doc, NOW)
                self.doc = ix.build(NOW)
        self.doc["filingStatus"] = "ok"
        filing = next(r["filings"][0] for r in self.doc["rows"] if r["filings"])
        filing["url"] = "invalid"
        with self.assertRaises(ValueError):
            ix.validate(self.doc, NOW)
        with self.assertRaises(ValueError):
            ix.validate(ix.build(NOW), date(2026, 12, 21))
        self.assertEqual(ix._today(datetime(2026, 12, 23, 1, tzinfo=timezone.utc)), NOW)

    def test_refresh_preserves_financials_and_checks_drift(self):
        symbols = set(self.symbols) - {"AAPL"} | {"EXAM"}
        def fetch(url):
            if url == ix.HOLDINGS:
                return _holdings(symbols)
            if url == ix._daily(NEXT):
                return _filings()
            raise OSError
        with patch.object(ix, "_get", side_effect=fetch):
            updated = ix.build(NEXT, {"indexScan": self.doc}, online=True)
        self.assertEqual(updated["filingDates"], ["2026-12-23", "2026-12-22", "2026-12-21"])
        self.assertEqual(updated["filingStatus"], "partial")
        self.assertEqual(updated["added"], ["EXAM"])
        self.assertEqual(updated["missing"], ["AAPL"])
        self.assertEqual(updated["rosterStatus"], "changed")
        row = next(r for r in updated["rows"] if "AAPL" in r["tickers"])
        self.assertEqual([f["form"] for f in row["filings"]], ["8-K"])
        self.assertEqual(self.symbols["AAPL"]["filings"], [])
        self.assertEqual(row["sales"], self.symbols["AAPL"]["sales"])
        with patch.object(ix, "_get", return_value=b"Malformed response"):
            fallback = ix.build(NEXT, updated, online=True)
        self.assertEqual(fallback["filingStatus"], "stale")
        self.assertEqual(fallback["rosterStatus"], "unavailable")
        self.assertEqual(fallback["rows"], updated["rows"])
        self.assertEqual(fallback["missing"], ["AAPL"])

    def test_offline_and_failed_network(self):
        with patch.object(ix, "_get", side_effect=OSError) as reader:
            self.assertEqual(ix.build(NOW, self.doc), self.doc)
            reader.assert_not_called()
            unchanged = ix.build(NOW, None, online=True)
            self.assertEqual(unchanged["filingStatus"], "stale")
            self.assertEqual(unchanged["rosterStatus"], "unavailable")
            self.assertEqual(unchanged["rows"], self.rows)
            self.assertEqual(reader.call_count, 2)


if __name__ == "__main__":
    unittest.main()
