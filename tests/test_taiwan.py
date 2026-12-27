"""Issuer identity, local share classes and synthetic constituent disclosures."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from engine import evidence as ev, publish, taiwan, twrating


NOW=datetime(2026,12,23,17,tzinfo=timezone.utc)


class TaiwanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed=publish.reset_seed("2026-12-26T14:00:00Z")
        cls.rows=cls.seed["outlooks"]["taiwan50"]["rows"]
        cls.book=dict(asOf="2026-12-23", rows=[dict(r,weight=2,qty=100) for r in cls.rows])

    def test_universe(self):
        tickers={r["ticker"] for r in self.rows}
        self.assertEqual(len(tickers),50)
        self.assertTrue(tickers <= ev.roster(self.seed).keys())
        self.assertFalse(tickers & {"2330.TW","3711.TW","2449.TW"})
        self.assertTrue({"TSM","ASX","1301.TW"} <= tickers)
        self.assertEqual(len({r["code"] for r in self.rows}),50)
        for row in self.rows:
            code=row["code"]
            self.assertEqual(set(row),{"code","ticker"})
            self.assertEqual(row["ticker"],taiwan.ALIASES.get(code,code+".TW"))
            self.assertFalse(ev.listing(self.seed,row["ticker"]))

    def test_reject_changes(self):
        for field,value in (("ticker","2330.TW"),("weight",60.0),("decision","Buy"),("target",10)):
            changed=deepcopy(self.seed)
            row=next(r for r in changed["outlooks"]["taiwan50"]["rows"] if r["code"]=="2330")
            row[field]=value
            with self.assertRaises(ValueError):
                publish.validate(changed,ev.when(self.seed["asOf"]))

    def page(self, substitute=None):
        entries=[]
        for r in self.book["rows"]:
            code=substitute if r["code"]=="1301" and substitute else r["code"]
            entries.append('{code:"'+code+'",ym:a,name:b,ename:c,weights:'+str(r["weight"])+',qty:'+str(r["qty"])+'}')
        return ('0050 交易日期: <br>2026/12/23 window.__NUXT__=(function(a,b,c){StockWeights:['+
                ','.join(entries)+'],FutureWeights:[]}(null,1,2));</script>').encode()

    def test_live_checks_fail_closed(self):
        with patch.object(taiwan.monitor,"_fetch_once",return_value=self.page()):
            matched=taiwan.compare(self.book,NOW)
        self.assertEqual(matched["status"],"matched")
        for page in (b"empty",self.page("2330"),self.page("2449"),
                     self.page().replace(b"qty:100",b"qty:0",1),
                     self.page().replace(b"weights:2",b"weights:3"),
                     self.page().replace(b"2026/12/23",b"2026/12/25")):
            with patch.object(taiwan.monitor,"_fetch_once",return_value=page),self.assertRaises(ValueError):
                taiwan.compare(self.book,NOW)

    def test_change_is_flagged_without_rewriting_review(self):
        original=deepcopy(self.book)
        later=self.page("2449").replace(b"2026/12/23",b"2026/12/24")
        with patch.object(taiwan.monitor,"_fetch_once",return_value=later):
            delta=taiwan.compare(self.book,NOW)
        self.assertEqual((delta["status"],delta["added"],delta["removed"]),("changed",["2449"],["1301"]))
        self.assertEqual(original,self.book)

    def test_per_share_model_rejects_invalid_inputs(self):
        self.assertEqual(twrating.model(10,10,12),dict(forecast=11,value=132))
        for growth,multiple in ((-100,12),(5,0),(True,12),(5,float("nan"))):
            with self.assertRaises(ValueError):
                twrating.model(10,growth,multiple)

    def test_local_review_requires_independent_analysts_and_matching_share_basis(self):
        row=dict(code="0001",metric="P/E",close22=100,op=12,pb=2,pe=10,peers=[],
                 history=[("20251231",9)],test="Recheck output after qualification.")
        common=dict(metric="P/E",period="FY 2027")
        packet=dict(
            named=dict(common,symbol="0001.TW",reviewer="named",growth=10,exit=12,
                       stressGrowth=-20,stressExit=8,bridge="More shipments after qualification.",
                       multipleWhy="Historical cycle average.",stress="Lower plant utilization.",
                       exitRule="Watch for failed qualifications.",reason="Contracts are approaching renewal.",
                       sources=[dict(label="Fixture",date="2026-12-22",url="https://www.twse.com.tw/")]),
            blind=dict(common,reviewer="second",recognized=False,isolated=True,confidence="Low",
                       method="Flat output at current utilization.",risk="Capacity could go unused.",
                       growth=0,exit=10),
            audit=dict(common,reviewer="audit",symbol="0001.TW",currency="TWD",price=100,
                       priceDate="2026-12-22",asOf="2026-12-23",horizon="2027-12-22",
                       listingChecked=True,actionsChecked=True,basisChecked=True,
                       why="Customer approval remains open.",rule="Require evidence of approval.",
                       decision="Watch",wait="Proof",alert=90),
            financials=dict(assets=100,equity=50,parent=40,net=10,bv=50,nonop=0))
        result=twrating.underwrite(row,packet,{})
        self.assertEqual((result["band"],result["stress"]["value"]),([100,132],64))
        for role,key,value in (("blind","recognized",True),("blind","isolated",False),
                               ("blind","reviewer","named"),("audit","currency","USD"),
                               ("audit","symbol","0002.TW"),("audit","price",102),
                               ("audit","basisChecked",False),("blind","period","FY 2028")):
            changed=deepcopy(packet)
            changed[role][key]=value
            with self.subTest(role=role,key=key),self.assertRaises(ValueError):
                twrating.underwrite(row,changed,{})
