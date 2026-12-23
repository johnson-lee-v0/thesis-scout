"""Independent anonymous valuation assumptions. Run with python -B, no web or price inputs."""
recognized=set()
# Extra examination of challenges and counterarguments, BEFORE looking at any implied values.
reviews={
'X0009':('A 50% net margin in both periods supports profitability. ROE of 10% limits the return from reinvestment.', 'Without capex or operating cash margins, the fraction of OCF available to owners is uncertain.'),
'X0103':('A stable 20% net margin and 20% capital return support continued growth despite slower recent sales.', 'Cash conversion of 2.0 may be temporary. No recurring premium for the excess is assumed.'),
'X0124':('At 10% ROE, retained profit can grow book value modestly even with mixed sales trends.', 'Net margin trails normal by five points. The debt ratio of 0.8 increases sensitivity to asset losses.'),
'X0157':('Sales grew at double-digit rates in both observations. A 20% cash margin far exceeds the 5% net margin.', 'Allow for partial reversal of the cash surplus. No evidence separates working capital from recurring cash.'),
'X0188':('The two 5% growth rates and unchanged 15% net margin support steady earnings growth.', 'A debt ratio of 0.8 could amplify the 25% ROE. Returns on capital are unavailable.'),
'X0196':('Both growth readings are 20%, yet the 30% cash margin is three times the net margin and ROE is 10%.', 'A modest cash margin reversal could absorb much of the revenue gain. Investment requirements are unclear.'),
'X0310':('The 35% operating margin supports profitability, but the latest sales growth slowed to 5%.', 'Debt ratio is 1.0 and neither return measure is present. Cash margin may fall toward the 25% net margin.'),
'X0318':('A 30% ROE and 1.0 cash conversion offer support for a partial recovery toward the 15% normal margin.', 'A recent 5% sales contraction makes a recovery less reliable. Capital returns are unavailable.'),
'X0319':('A 45% capital return confirms strong economics despite potential distortion of 50% ROE.', 'Net margin of 15% is triple normal. Recent sales growth alone cannot justify holding the full gain.'),
'X0327':('Two flat sales observations leave a small margin recovery as the main earnings driver.', 'Cash conversion of 1.75 may be episodic. A 10% ROE limits the case for reinvesting aggressively.'),
'X0342':('Both sales observations are 5%, cash and net margins are 10%, and capital earns 20%.', 'The 0.3 debt ratio helps, but a single cash conversion observation cannot establish durability.'),
'X0351':('Stable 20% margins and full cash conversion support growth despite the latest slowdown to 5%.', 'Neither leverage nor capital return is supplied. A 45% ROE alone cannot establish investment efficiency.')
}
def clip(x,low,high): return min(high,max(low,x))
def fallback(x,val): return val if x is None else x

def value(i,d):
    metric=d['metric']
    s,l,o,n,h,c,f,e,r,z=[d[k] for k in ('salesGrowth','lastSalesGrowth','operatingMargin','netMargin','normalMargin','cashMargin','cashToIncome','returnOnEquity','returnOnCapital','debtRatio')]
    shared=d['sharedForecast']
    result=dict(metric=metric,growth=None,exit=None,recognized=i in recognized,confidence='none',reason='',caveat='',additionalReview=i in reviews,sharedForecast=shared)
    def withhold(reason):
        return dict(result,reason=reason,caveat='No estimate. More evidence is needed to support this denominator.')
    if result['recognized']: return withhold('Recognition exclusion.')
    if s is None and l is None: return withhold('Both sales growth observations are missing.')
    if metric=='P/B' and fallback(e,0)<=0: return withhold('Nonpositive ROE with no basis for estimating a turnaround or asset impairment.')
    if metric=='P/E' and fallback(n,0)<=0 and (fallback(e,0)<=0 or (fallback(o,0)<=0 and fallback(h,0)<=0 and fallback(r,0)<=0)):
        return withhold('Rounded earnings margin and profitability evidence cannot support positive recurring earnings.')
    if metric=='P/FCF' and not shared and fallback(c,0)<=0 and not (fallback(f,0)>0 and fallback(n,0)>0):
        return withhold('No positive cash margin or reliable positive earnings-to-cash bridge.')
    if metric=='P/S' and (fallback(n,0)<=0 or fallback(o,0)<=0):
        return withhold('No positive operating or net margin to capitalize on sales.')
    if metric=='EV/EBITDA' and fallback(o,0)<=0 and fallback(c,0)<=0:
        return withhold('Insufficient operating profit and cash evidence for an EBITDA-to-cash bridge.')
    if metric=='P/OCF' and f is not None and f<=0 and c is None and e is None:
        return withhold('Weak cash conversion and no direct cash margin or equity return to anchor the OCF bridge.')

    one=s is None or l is None
    s,l=fallback(s,l),fallback(l,s)
    spread=abs(l-s)
    # No precision below the coarse bands is assumed in the raw data.
    signal=0.45*clip(s,-18,28)+0.55*clip(l,-18,28)
    weight=0.60 if one else 0.86 if spread<=10 else 0.68 if spread<=20 else 0.50
    sales=4+weight*(signal-4)
    debt=fallback(z,0.6)
    # Capital return proxy used for growth persistence, with ROE trimmed for leverage.
    adjE=clip(fallback(e,14),4,35)*(1-0.45*max(0,debt-0.6))
    if r is not None: ret=0.75*clip(r,4,36)+0.25*adjE
    else: ret=0.55*adjE+0.45*14
    gap=0 if n is None or h is None else h-n
    # Current positive margins above normal partially revert. Require more for recovery.
    margin_effect=clip((0.20 if gap<0 else 0.10)*gap/max(12,fallback(n,0)),-0.16,0.06)
    # Revert a quarter of excess cash margin above a 3-point allowance.
    cash_effect=0 if c is None or n is None or c<=0 else -min(0.18,0.25*max(0,c-n-3)/c)
    effects={'P/E':margin_effect,'P/FCF':cash_effect+0.35*margin_effect,'P/OCF':0.30*margin_effect,
             'EV/EBITDA':0.45*margin_effect,'P/B':0,'P/S':0}
    growth=100*((1+sales/100)*(1+effects[metric])-1)
    if shared: growth=0
    # Nominal required return and 7 explicit years at the exit date.
    enterprise=metric=='EV/EBITDA'
    weak=f is not None and f<0.75
    uncertain=one or spread>20 or abs(gap)>=15
    k=(0.081 if enterprise else 0.095)+0.020*max(0,debt-0.60)+0.007*weak+0.004*uncertain+0.003*(z is None)
    if metric=='P/B':
        k=0.103+0.025*max(0,debt-0.8)+0.005*uncertain
        # Sustainable ROE shrunk toward cost of equity, modest margin correction.
        steady=0.7*min(25,e)+0.3*(100*k)+clip(0.10*gap,-1,1)
        growth=min(10,0.40*e)
        multiple=(steady/100-0.025)/(k-0.025)
        reason=f'ROE of {e}% supports a {growth:.1f}% increase in book at assumed retention. Sustainable ROE is {steady:.1f}%.'
        caveat='Distributions, issuance and asset impairment are unobserved.'
    else:
        terminal=0.0275
        g=clip(0.72*sales+0.28*100*terminal,0,min(18,0.75*ret))/100
        # Translation from each unit of denominator to post-investment owner or firm cash flow.
        if metric=='P/OCF': bridge=0.62+clip((ret-14)*0.006,-0.05,0.05)-0.08*weak
        elif enterprise: bridge=0.50+clip((ret-14)*0.005,-0.04,0.06)-0.12*weak
        elif metric=='P/S': bridge=min(n,o, fallback(c,n))/100
        else: bridge=1.0
        def payout(u):
            if metric in ('P/E','P/S'):
                return (1-u/(ret/100))*(0.86 if weak else 1)
            return 1
        multiple=0.0
        units=1.0
        for year in range(1,8):
            gy=terminal+(g-terminal)*min(1,(7-year)/4)
            units*=(1+gy)/(1+k)
            multiple+=units*bridge*payout(gy)
        multiple+=units*bridge*(1+terminal)*payout(terminal)/(k-terminal)
        # No multiple adjustment based on market levels or other dossiers.
        if shared: first='Supplied forecast held fixed.'
        else: first=f'Sales scenario {sales:.1f}%.'
        if metric=='P/E': reason=f'{first} Margin reversion changes the earnings base by {margin_effect*100:+.1f}%. Return proxy {ret:.0f}%.'
        elif metric=='P/FCF': reason=f'{first} Post-exit cash growth starts at {100*g:.1f}% and fades to 2.75%.'
        else: reason=f'{first} Assumed cash or earnings bridge {bridge*100:.0f}% per unit of the denominator.'
        if metric=='P/OCF': caveat='Operating cash is before investment. Actual maintenance capex is missing.'
        elif enterprise: caveat='Cash taxes, depreciation and maintenance investment are unobserved.'
        elif metric=='P/S': caveat='The change from negative normal margins makes positive profitability fragile.'
        elif weak: caveat='Cash conversion below 0.75 weakens support for reported earnings.'
        elif metric=='P/FCF': caveat='Cash generation can shift with working capital and capital spending.'
        elif one: caveat='Only one sales growth observation is available.'
        elif spread>=15: caveat=f'The two sales growth rates differ by {spread} points.'
        elif abs(gap)>=10: caveat='Current and normal margins differ materially. The pace of recovery or reversal is uncertain.'
        elif debt>=0.8: caveat='The high debt ratio may magnify equity returns and downside risk.'
        elif n is None or n<=5: caveat='Rounded or missing margins obscure the sensitivity of earnings to sales.'
        elif f is None: caveat='Cash conversion is unobserved.'
        elif r is None: caveat='Capital returns are unavailable. ROE may reflect financing choices.'
        else: caveat='Persistence of capital returns and reinvestment opportunities is unverified.'
    low=uncertain or weak or (metric in ('P/OCF','EV/EBITDA','P/S')) or (metric=='P/FCF' and (c is None or cash_effect<-.05)) or (metric=='P/E' and (fallback(n,0)<=5 or (e is None and r is None) or abs(gap)>=10)) or (r is None and z is None) or debt>=0.9 or shared
    if i in reviews: reason,caveat=reviews[i]
    return dict(result,growth=round(growth,1),exit=round(multiple,2),confidence='low' if low else 'medium',reason=reason,caveat=caveat)
