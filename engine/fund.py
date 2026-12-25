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
    return "fund" in d and d["asOf"]>d["fund"]["collection"]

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

def owner_cash():
    # FY to July 2026 plus October 2026 quarter less October 2025 quarter, USD millions.
    ocf=8838+1062-637
    capex=175+75-38
    stock=2056+495-543
    loans=(6755-2210-4253)+(1798-781-1048)-(1297-213-876)
    deferred=1279+52-58
    wc=(-4-349+636)-(-93-35+23)
    # Hold the FY software investment constant. Keep lease payments and interest.
    adjusted=ocf-capex-46-stock-loans-deferred-wc
    lost=(604+202-139)*.76
    return adjusted,lost

def intuit_check(band):
    adjusted,lost=owner_cash()
    shares=268
    core=(adjusted-lost)/shares
    # Each value is at month 12. The next payment is at month 24.
    def scenario(g,k,base=core):
        factor,share=cash_factor(g,k)
        return dict(growth=g,rate=k,value=round(base*(1+g)**2*factor,2),tail=round(share,4))
    scenarios=[scenario(.04,.11),scenario(.08,.10),scenario(.12,.09)]
    def solve(target):
        lo,hi=-.5,1.
        for _ in range(60):
            mid=(lo+hi)/2
            if core*(1+mid)**2*cash_factor(mid,.10)[0]<target:lo=mid
            else:hi=mid
        return round(hi,5)
    return dict(method="Discounted cash to shareholders",normalized=adjusted,loss=round(lost,2),shares=shares,
        core=round(core,3),scenarios=scenarios,required=[solve(p) for p in band],
        retained=scenario(.08,.10,adjusted/shares)["value"],lending=scenario(.08,.10,core-(292-53)/shares)["value"],
        gross=round((3310+368)/shares,2),
        sources=["https://www.sec.gov/Archives/edgar/data/896878/000089687826000037/intu-20260731.htm",
                 "https://www.sec.gov/Archives/edgar/data/896878/000089687826000045/intu-20261031.htm",
                 "https://www.sec.gov/Archives/edgar/data/896878/000089687826000047/intu-20261119_d2.htm"])

def crosscheck(d,t,r):
    """Reverse the original endpoints independently. These are diagnostics, never ratings."""
    m=r['model']
    tw=r["symbol"].endswith(".TW")
    a=d["outlooks"]["taiwan50"]["decisions"][r['symbol'][:4]] if tw else d["decisions"].get(t,{})
    band=a.get('band')
    metric=m['metric']
    def check(method,why,detail,values=(),unit='money'):
        return dict(method=method,why=why,detail=detail,values=[round(x,5) for x in values],unit=unit)
    if not band:
        method={"MRNA":"Pipeline value and cash runway","NBIS":"Contracted capacity and project cash flow","ANT":"Cash flow after dilution"}.get(t,"Normalized cash flow")
        return check(method,"The original range is withheld. A second calculation would need comparable inputs.",m.get("gap") or a.get("next") or r['gap'] or r["test"])
    if t=="INTU":
        return intuit_check(band)
    if t=="MSTR":
        return check("Look through to bitcoin","Funding costs and senior claims can move common equity independently of the assets.",
            "Implied dollars per bitcoin at each endpoint using the December 22 balance sheet, 855,000 coins, 454.681m shares and $13,257.575m net senior claims. Assumes no premium or further issuance.",
            [(p*454.681+13257.575)/.855 for p in band])
    if tw:
        bv=a["financials"]["bv"]
        if bv and bv>0:
            finance=metric=="P/B"
            k,g=(.10,.03) if finance else (.10,.04)
            duration=10 if finance else 7
            annuity=sum(((1+g)**(n-1))/(1+k)**n for n in range(1,duration+1))
            return check("Residual income on book equity",
                "Capital requirements tie distributions to returns on equity." if finance else "Test how much profit the company must earn on the capital it retains. Cyclical profits may fade before the model assumes.",
                f"Required annual return on equity for {duration} years after the target date. September book of NT${bv:,.2f} per share grows {g:.0%} for one year and during the test. Excess returns then fall to zero. Illustrative cost of equity {k:.0%}.",
                [k+(p/(bv*(1+g))-1)/annuity for p in band],"percent")
    if metric=="P/S":
        # Match the maturity date in each existing case, then price terminal cash independently.
        years,g,k,margin={"CRWD":(3,.20,.11,.15),"RKLB":(4,.18,.12,.16),"SPCX":(4,.30,.13,.18)}[t]
        return check("Required mature cash margin",
            "Sales only create value after paying for growth and dilution.",
            f"Cash margin needed after {years} years if sales per share start at ${m['basis']:.2f} and grow {g:.0%} annually. Compare with the original {margin:.0%} assumption. Discount at {k:.0%} and allow 2.5% growth thereafter. No interim distributions.",
            [p*(1+k)**years*(k-.025)/(m['basis']*(1+g)**years*1.025) for p in band],"percent")
    if t in ("AEP","XEL","EXC"):
        return check("Dividend discount",
            "Regulated utilities need new capital for grid spending. Earnings can rise faster than distributions.",
            "Annual dividend required immediately after the target year at a 9% equity return and 4% perpetual dividend growth. Test against approved rate recovery and cash left after financing.",
            [p*(.09-.04) for p in band])
    exposure=r['exposure']
    cyclical=exposure in ("Memory and storage pricing","Chip manufacturing investment","Freight volumes","Industrial production","Oil and refinery economics","Vehicle cycle")
    g,k=(.03,.11) if cyclical else (.05,.10)
    factor,share=cash_factor(g,k)
    why={
        "EV/EBITDA":"Depreciation understates the cost of replacing some assets. Test cash left after capital spending, interest and other senior claims.",
        "P/FCF":"A single year of cash flow can reflect temporary working capital or spending cuts. Test a stream of sustainable distributions without an exit multiple.",
        "P/E":"Accounting earnings can outrun distributable cash. Deduct recurring reinvestment and the economic cost of equity awards."
    }[metric]
    if cyclical:why="Use through-cycle cash rather than peak orders. "+why
    if exposure in ("Drug access and reimbursement","Clinical procedures and equipment"):
        why="Patent expiry can end excess returns. Require replacement-product spending before counting cash available to equity."
    if exposure in ("Business software renewals","Payroll and workforce budgets","Cybersecurity consolidation"):
        why="Subscription prepayments and share awards can inflate reported cash. Normalize collections and charge for compensation before comparing."
    if exposure=="Data center investment":
        why="Capacity commitments can consume profit before a customer pays. Deduct construction, inventory and financing needs before comparing."
    note=(f"Annual equity cash per share required in the first year after the target date. Five annual payments growing {g:.0%}, then 2.5% in perpetuity, discounted at {k:.0%}. The terminal period contributes {share:.0%}. These are sensitivity assumptions.")
    if metric=="P/FCF":
        note+=f" Compare with the named model’s ${m['basis']:.2f} cash forecast, allowing for different periods."
    return check("Reverse discounted cash flow",why,note,[p/factor for p in band])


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
