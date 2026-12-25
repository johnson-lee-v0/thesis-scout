"""Yuanta 0050. Compare daily constituents against a dated research snapshot."""
from datetime import date
import json
import re
from zoneinfo import ZoneInfo

from engine import monitor
from engine import twrating
from engine import valuation


ISSUER = "https://www.yuantaetfs.com/product/detail/0050/ratio"
ALIASES = {"2330": "TSM", "3711": "ASX"}
SHARED = {"TSM", "ASX", "2454.TW"}


def check(condition):
    if not condition:
        raise ValueError("Invalid Taiwan 50 data")


def parse(page):
    """Read literal stock records in Yuanta's public page. Never evaluate page code."""
    text = page.decode("utf-8")
    days = set(re.findall(r'交易日期:\s*(?:<br[^>]*>)?\s*(\d{4}/\d{2}/\d{2})', text))
    check(len(days) == 1 and "0050" in text)
    day = date.fromisoformat(days.pop().replace("/", "-"))
    payload = text.partition("window.__NUXT__=(function(")[2].partition("</script>")[0]
    keys = payload.partition("){")[0].split(",")
    raw = payload.rpartition("}(")[2]
    check(raw.endswith("));") and len(keys) == len(set(keys)))
    vals = re.findall(r'"(?:[^"\\]|\\.)*"|[^,"]+', raw[:-3])
    check(len(keys) == len(vals) and all(re.fullmatch(r'[a-zA-Z_$][a-zA-Z_$0-9]*', k) for k in keys))
    fields = dict(zip(keys, vals))
    stocks = payload.partition("StockWeights:[")[2].partition("],FutureWeights:")[0]
    check(0 < len(stocks) < 15000)
    rows = {}
    for item in stocks.split("},{"):
        match = re.fullmatch(r'code:([^,]+),ym:[^,]+,name:[^,]+,ename:[^,]+,weights:([^,]+),qty:([^,]+)', item.strip("{}"))
        check(match)
        code, weight, shares = (fields.get(k, k) for k in match.groups())
        check(re.fullmatch(r'"[0-9]{4}"',code) and code[1:-1] not in rows)
        check(re.fullmatch(r'[0-9]{1,12}', shares) and int(shares)>0)
        check(re.fullmatch(r'[0-9]{0,2}(?:[.][0-9]{1,4})?',weight) and 0 < float(weight) < 100)
        rows[code[1:-1]] = float(weight)
    check(len(rows)==50 and 95 <= sum(rows.values()) <= 100.5)
    return day, rows


def compare(book, now):
    day, live = parse(monitor._fetch_once(ISSUER))
    check(date.fromisoformat(book["asOf"]) <= day <= now.astimezone(ZoneInfo("Asia/Taipei")).date())
    base = {r["code"]:r["weight"] for r in book["rows"]}
    added = sorted(live.keys()-base.keys())
    removed = sorted(base.keys()-live.keys())
    check(len(added)<=10)
    if day.isoformat()==book["asOf"]:
        check(base==live)
    return dict(date=day.isoformat(), status="changed" if added else "matched",
                added=added, removed=removed, weights=live)


def add(doc, now, online=False):
    book = valuation.load("taiwan50.json")
    book["decisions"] = twrating.build(book)
    book["roster"] = dict(status="snapshot", date=book["asOf"], added=[], removed=[], weights={})
    if online:
        try:
            book["roster"] = compare(book, now)
        except Exception:
            # A vendor failure must not remove companies or advance the baseline.
            book["roster"]["status"] = "unavailable"
    doc["outlooks"]["taiwan50"] = book


def validate(book, previous, now):
    """Keep issuer identifiers distinct from listing-specific decisions."""
    check(book["fund"]=="0050" and book["currency"]=="TWD" and book["sources"][0]["url"]==ISSUER)
    check(book["priceDate"]=="2026-12-22" and book["asOf"]==book["reviewed"]=="2026-12-23")
    check(date.fromisoformat(book["reviewed"]) <= now.astimezone(ZoneInfo("America/Toronto")).date())
    rows = book["rows"]
    codes = {r["code"] for r in rows}
    tickers = {r["ticker"] for r in rows}
    check(len(rows)==len(codes)==len(tickers)==50 and tickers & previous == SHARED)
    check(tickers <= monitor.NEWS_TERMS.keys() and len({r["view"] for r in rows})==50)
    check(book["equity"]==2344072893335 and book["futures"]==12605150400 and book["nav"]==2361393478562)
    check(abs(sum(r["qty"]*r["close23"] for r in rows)-book["equity"])<25)
    for r in rows:
        k=r["code"]
        check(re.fullmatch('[0-9]{4}',k) and r["ticker"]==ALIASES.get(k,k+".TW"))
        check(all(type(r[v]) in (int,float) and r[v]>0 for v in
                  ("qty","weight","close22","close23","volume22","volume23","pe","pb","novPrior","ytdPrior")))
        check(round(100*r["qty"]*r["close23"]/(book["equity"]+book["futures"]),2)==r["weight"])
        check(r["metric"] in ("P/E","P/B") and len(r["history"])<=5)
        check([d for d,v in r["history"]]==sorted({d for d,v in r["history"]}))
        for d,v in r["history"]:
            check(d in {"20211230","20221230","20231229","20241231","20251231"} and v>0)
        check(set(r["peers"]) <= codes-{k} and len(set(r["peers"]))==len(r["peers"]))
        check(all(isinstance(r[f],str) and len(r[f].strip())>30 for f in ("need","view","rival","fact","test")))
        check(r["confidence"] in ("Low","Medium") and not {"decision","target","alert","band"}.intersection(r))
        for src in [r["source"]]+r.get("more",[]):
            check(src["url"].startswith("https://") and src["label"] and date.fromisoformat(src["date"])<=date.fromisoformat(book["reviewed"]))
    status=book["roster"]
    check(book["asOf"] <= status["date"] <= now.astimezone(ZoneInfo("Asia/Taipei")).date().isoformat())
    live=status["weights"]
    if status["status"] in ("snapshot","unavailable"):
        check(not live and not status["added"] and not status["removed"] and status["date"]==book["asOf"])
    else:
        check(len(live)==50 and 95<=sum(live.values())<=100.5 and len(status["added"])<=10)
        check(all(re.fullmatch('[0-9]{4}',k) and 0<w<100 for k,w in live.items()))
        check(status["added"]==sorted(live.keys()-codes) and status["removed"]==sorted(codes-live.keys()))
        check(status["status"]==("changed" if status["added"] else "matched"))
        if status["date"]==book["asOf"]:
            check(live=={r["code"]:r["weight"] for r in rows})
    # The prior Pages edition may predate local valuations.
    if "decisions" in book:
        check(book["decisions"] == twrating.build(book))
    return tickers
