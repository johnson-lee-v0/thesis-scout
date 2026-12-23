"""Deterministic checks for local ordinary shares and ADR overlap."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import unittest
from unittest.mock import patch

import taiwan


NOW=datetime(2026,12,23,17,tzinfo=timezone.utc)


class TaiwanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d={"outlooks":{}}
        taiwan.add(d,NOW)
        cls.book=d["outlooks"]["taiwan50"]
        cls.existing={"TSM","2454.TW","ASX"}

    def test_universe(self):
        tickers=taiwan.validate(self.book,self.existing,NOW)
        self.assertEqual(len(tickers-self.existing),47)
        self.assertFalse(tickers & {"2330.TW","3711.TW","2449.TW"})
        self.assertIn("1301.TW",tickers)
        self.assertEqual([r["code"] for r in self.book["rows"][:5]],["2330","2454","2317","2308","3711"])

    def test_reject_changes(self):
        with self.assertRaises(ValueError):
            taiwan.validate(self.book,self.existing,NOW.replace(hour=0))  # Still December 22 in Toronto
        for key,value in (("ticker","2330.TW"),("weight",60.0),("qty",680000000),("volume22",0),
                          ("decision","Buy"),("close23",2145),("rival","")):
            changed=deepcopy(self.book)
            changed["rows"][0][key]=value
            with self.assertRaises(ValueError):
                taiwan.validate(changed,self.existing,NOW)

    def page(self, substitute=None):
        entries=[]
        for r in self.book["rows"]:
            code=substitute if r["code"]=="1301" and substitute else r["code"]
            entries.append('{code:"'+code+'",ym:a,name:b,ename:c,weights:'+str(r["weight"])+',qty:'+str(r["qty"])+'}')
        return ('0050 交易日期: <br>2026/12/23 window.__NUXT__=(function(a,b,c){StockWeights:['+
                ','.join(entries)+'],FutureWeights:[]}(null,1,2));</script>').encode()

    def test_live_checks_fail_closed(self):
        for page,state in [(self.page(),"matched"),(b"empty","unavailable"),
                            (self.page('2330'),"unavailable"),(self.page("2449"),"unavailable")]:
            with patch.object(taiwan.monitor,"_fetch_once",return_value=page):
                doc={"outlooks":{}}
                taiwan.add(doc,NOW,True)
                book=doc["outlooks"]["taiwan50"]
                taiwan.validate(book,self.existing,NOW)
                self.assertEqual(book["roster"]["status"],state)
                self.assertEqual(book["rows"],self.book["rows"])

    def test_change_is_flagged_without_rewriting_review(self):
        later=self.page("2449").replace(b"2026/12/23",b"2026/12/24")
        with patch.object(taiwan.monitor,"_fetch_once",return_value=later):
            delta=taiwan.compare(self.book,NOW)
        self.assertEqual((delta["status"],delta["added"],delta["removed"]),("changed",["2449"],["1301"]))
