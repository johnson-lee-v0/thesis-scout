"""One clean operating book. Signed valuations, research updates and price returns have separate clocks."""
from math import isfinite
from datetime import date
from functools import lru_cache
from statistics import median, stdev
from engine import valuation

def require(ok):
    if not ok:
        raise ValueError("Invalid research baseline")

@lru_cache(maxsize=1)
def register():
    return valuation.load("register.json")

def identities(d):
    sources=d["outlooks"]
    us={x["ticker"]:x["ticker"] for x in sources["nasdaq100"]["rows"]}
    local={x["ticker"]:x["code"]+".TW" for x in sources["taiwan50"]["rows"]}
    require(len(us)==100 and len(local)==50 and not us.keys() & local.keys())
    return {**us,**local}

def fresh(d):
    return bool(d.get("fund",{}).get("collection")) and d["asOf"]>d["fund"]["collection"]

def case(d,t):
    return d.get("fund",{}).get("cases",{}).get(t)

def sample(xs):
    a=[x for x in xs if type(x) in (float,int) and x>0]
    return dict(n=len(a),median=round(median(a),3) if a else None,sd=round(stdev(a),3) if len(a)>1 else None)

def period_values(note):
    """Operating comparison uses two like periods, never an interim quarter vs a trailing year."""
    item=note.get("latest")
    if not item:return None
    m=note.get("matched") or {}
    pair=("revenue","op","earnings","cashflow","capex")
    if m.get("start") and m.get("priorEnd"):
        labels=[item[0],m["priorEnd"]]
        values=[m.get(k) or [None,None] for k in pair]
        kind="Matched fiscal periods"
        starts=[m["start"],m["priorStart"]]
    else:
        annual=note.get("annual") or []
        if len(annual)<2:return None
        a,b=annual[-1],annual[-2]
        if not 350<=(date.fromisoformat(a[0])-date.fromisoformat(b[0])).days<=380:return None
        labels=[a[0],b[0]]
        values=[[a[k],b[k]] for k in range(2,7)]
        kind="Fiscal years"
        starts=[]
    if not all(len(seq)==2 and all(v is None or type(v) in (int,float) for v in seq) for seq in values):return None
    sales,op,net,ocf,cap=values
    delta=lambda z:round(z[0]-z[1],3) if None not in z else None
    ratio=lambda a,b:round(a/b,4) if None not in (a,b) and b>0 else None
    fcf=[round(x-y,3) if None not in (x,y) else None for x,y in zip(ocf,cap)]
    conversion=[ratio(x,y) for x,y in zip(fcf,net)]
    inc=ratio(delta(op),delta(sales))
    cash=ratio(delta(fcf),delta(sales))
    url=None
    if item[1] and note.get("cik"):
        url=f'https://www.sec.gov/Archives/edgar/data/{int(note["cik"])}/{item[1].replace("-","")}/{item[1]}-index.htm'
    return dict(periods=labels,starts=starts,kind=kind,source=url,filed=note.get("filed"),sales=sales,operating=op,net=net,
                cash=ocf,capex=cap,fcf=fcf,conversion=conversion,incremental=inc,cashIncrement=cash)

def valuation_check(d,t,symbol):
    """Original signed range stays immutable. Recompute only diagnostic sensitivities."""
    o=d["outlooks"]
    local=symbol.endswith(".TW")
    a=o["taiwan50"]["decisions"][symbol[:4]] if local else d["decisions"].get(t,{})
    book={} if local else d["notebook"].get(t,{})
    closing={} if local else o["closing"]["reviews"].get(t,{})
    v={} if local else d['valuations'].get(t,{})
    n=closing.get("named") or a.get("named") or book.get("model") or v.get("model") or {}
    b=closing.get("blind") or a.get("blind") or book.get("second") or {}
    metric=n.get("metric") or book.get("metric") or book.get("ratio")
    base=closing.get("base") or n.get("base") or a.get("base") or book.get("base")
    claims=n.get("netDebtPerShare",n.get("claims",book.get("claims",0)))
    unit=n.get("metricValue", n.get("basis", n.get("forecast")))
    mult=n.get("exit") if type(n.get("exit")) in (float,int) else n.get("multiple")
    bu=b.get("forecast") or (base*(1+b["growth"]/100) if base and "growth" in b else None)
    bm=b.get("exit")
    second=a.get("second",{})
    substitute=bool(local and second.get("value")!=b.get("value"))
    if substitute:
        bu=second["forecast"]
        bm=second["value"]/bu
    band=a.get("band")
    if band:
        require(metric and all(type(x) in (int,float) and isfinite(x) for x in [unit,mult,bu,bm,claims,base]))
        require(all(abs(x-y)<.04 for x,y in zip(sorted([unit*mult-claims,bu*bm-claims]),band)))
    tagged=v.get("dispersion",{}).get({"P/E":"pe","P/B":"pb","EV/EBITDA":"ev","P/FCF":"pfcf"}.get(metric),{})
    if closing or local:
        own=(closing or a).get("own")
        peers=(closing or a).get("peer")
    elif a.get("comparisons"):
        comps=a["comparisons"]
        own=sample([x[1] for c in comps if c["ticker"]==t for x in c["samples"]])
        peers=sample([c["samples"][0][1] for c in comps if c["ticker"]!=t and c["samples"]])
    else:
        own=tagged.get("own") or book.get("own")
        peers=tagged.get("peer") or book.get("peer")
    price=o["closing"]["quotes"].get(symbol,{})
    stress=a.get("stress")
    stress=stress.get("value") if isinstance(stress,dict) else stress
    return dict(metric=metric,base=base,claims=claims,basis=unit if band else None,multiple=mult if band else None,
                second=bu if band else None,other=bm if band else None,substitute=substitute,
                rawBlind=b.get("value") if substitute else None,reason=a.get("rule") if substitute else None,
                alternative=b.get("method") or b.get("reason"),assumptions=n.get("bridge") or n.get("financials") or n.get("method"),
                gap=book.get("hold") if not band else None,own=own,peers=peers,stress=stress,period=n.get("metricPeriod") or n.get("period") or n.get("basisLabel") or a.get("period"),
                historicalPrice=price.get("price",a.get("price")),historicalDay=price.get("date",a.get("priceDate")))

@lru_cache(maxsize=1)
def industry():
    book=valuation.load("citrini.json")
    cutoff=date.fromisoformat(book["cutoff"])
    require([r["id"] for r in book["rows"]]==list(range(1,28)))
    require(len(book["sources"])==3 and sum(bool(r.get("focus")) for r in book["rows"])==3)
    for r in book["rows"]:
        require(all(r.get(k) for k in ("need","claim","mechanism","take","fact","test","gap","challenge","title","origin","group")))
        require(r["confidence"] in ("Low","Medium","High") and r["source"] in range(3))
        require(cutoff < date.fromisoformat(r["due"]) <= cutoff.replace(year=cutoff.year+5))
        require(len(set(r["symbols"]+r["related"]))==len(r["symbols"]+r["related"]))
        for url,day in [("url","date"),("counterUrl","counterDate")]+([("url2","date2")] if "url2" in r else []):
            require(date.fromisoformat(r[day])<=cutoff and r[url].startswith("https://"))
    return book

def linked(d,t):
    f=d.get("fund",{})
    symbol=f.get("cases",{}).get(t,{}).get("symbol",t)
    return [r for r in f.get("ideas",{}).get("rows",[])
            if {t,symbol}.intersection(r["symbols"]+r["related"])]

def cash_factor(growth,rate,terminal=.025):
    """Value at the measurement date per dollar of first forward annual equity cash."""
    require(rate>terminal and growth>-1)
    pv=sum((1+growth)**(n-1)/(1+rate)**n for n in range(1,6))
    tail=(1+growth)**4*(1+terminal)/(rate-terminal)/(1+rate)**5
    return pv+tail,tail/(pv+tail)

def crosscheck(d,t,r):
    # The former, issuer-specific assumptions are retired. New estimates
    # require a separate valuation session with independent evidence.
    raise ValueError("No active signed valuation in this research generation")

def check_recommendation(r):
    decision=r["decision"]
    require(decision in ("Buy","Watch","Skip") and len(r["why"].strip())>45)
    require(r.get("wait") in (("Proof","Price","Both") if decision=="Watch" else (None,)))
    day=date.fromisoformat(r["asOf"])
    require(day < date.fromisoformat(r["due"]) <= day.replace(year=day.year+5))
    require(all(r.get(k) for k in ("claim","test","driver","challenge","evidence","rationale","name","currency","period","metric")))
    require(r["confidence"] in ("Low","Medium","High"))
    for k in ("source","counterUrl","source2","referenceUrl","changeUrl"):
        if k in r:
            stamp=dict(source="date",counterUrl="counterDate",source2="date2",referenceUrl="referenceDate",changeUrl="changeDate")[k]
            require(valuation.guard.research_link(r[k]) and date.fromisoformat(r[stamp])<=day)
    require(r["source"] and r["counterUrl"] and r["base"]>0 and isfinite(r["claims"]))
    require(r["blind"]["recognized"] is False and r["blind"]["reason"].strip())
    for v in (r,r["blind"]):
        require(isfinite(v["growth"]) and -1<v["growth"] and 0<v["multiple"]<500)
        require(v["value"]==max(0,round(r["base"]*(1+v["growth"])*v["multiple"]-r["claims"],2)))
    require(not {"price","target","band"}.intersection(r))

def coverage(d):
    book=valuation.load("recommendations.json")
    extra=book["rows"]
    for t,r in extra.items():
        require(t not in d["decisions"] and r["ticker"]==t)
        check_recommendation(r)
    groups=d["outlooks"]["readings"][0]["groups"]
    picks={}
    # Preserve the public summary's direction separately from Scout's call.
    for g in groups:
        for t in g["tickers"]:
            require(t not in picks)
            picks[t]=dict(theme=g["industry"],side=book["directions"][t])
    require(set(picks)==set(book["directions"]))
    require([sum(p["side"]==k for p in picks.values()) for k in ("Long","Short","Study")]==[36,8,2])
    require(len(picks)==46 and set(book["priorNotes"])==set(picks)-set(extra))
    issuers=set(identities(d)) | set(picks)
    from engine import monitor
    require(issuers==monitor.FOCUS and set(extra)<=issuers)
    tw=d["outlooks"]["taiwan50"]["decisions"]
    for t in issuers-set(extra):
        symbol={"ASX":"3711","TSM":"2330"}.get(t,t.removesuffix(".TW"))
        call=tw.get(symbol) or d["decisions"].get(t,{})
        require(call.get("decision") in ("Buy","Watch","Skip") and call.get("asOf") and call.get("next","").strip())
    require(all(len(x.strip())>45 for x in book["priorNotes"].values()))
    return dict(rows=extra,priorNotes=book["priorNotes"],picks=picks)

def build(d):
    book=register()
    index=identities(d)
    require(set(book["cases"])==set(index.values()))
    entries={}
    for t,symbol in index.items():
        e=book["cases"][symbol]
        require(e["symbol"]==symbol and e["confidence"] in ("Low","Medium","High"))
        require(e["due"]>book["date"] and date.fromisoformat(e["due"]).year<=2031)
        require(all(e.get(x) for x in ("claim","test","need","exposure","mechanism","review")))
        v=valuation_check(d,t,symbol)
        driver=e["shock"]
        risk=None
        if driver and v["base"] and v["base"]>0 and v["basis"] and v["metric"]==driver["metric"]:
            require(0<driver["factor"]<=1.0 and 0<driver["exit"]<500)
            risk=round(max(0,v["base"]*driver["factor"]*driver["exit"]-v["claims"]),2)
        fin=None if symbol.endswith(".TW") else period_values(d["notebook"].get(t,{}))
        entries[t]=dict(e,model=v,risk=risk,financials=fin)
    return dict(book,cases=entries,coverage=coverage(d),ideas=industry(),crosschecks={t:crosscheck(d,t,r) for t,r in entries.items()})

def validate(d):
    require(d["fund"]==build(d))

def applicable(d,t):
    return (recommendation(d,t) or case(d,t)) if fresh(d) else None

def recommendation(d,t):
    return d.get("fund",{}).get("coverage",{}).get("rows",{}).get(t)

def outcome(row):
    if row.get("judgment")!="Resolves":return None
    word=row.get("effect","").split(".",1)[0]
    return word if word in ("Confirmed","Disproved","Inconclusive") else None

def scored(d,t,original,records):
    return [r for r in records if r["ticker"]==t and r["reviewed"]>=d["fund"]["started"]
            and r["original"]==original and outcome(r)]
