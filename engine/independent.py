"""Independent valuation on an indexed per-share basis. All rates are decimal internally."""
from math import isfinite


def bound(value, lo, hi):
    return max(lo, min(hi, value))


def default(value, fallback):
    return fallback if value is None else value


def pct(x):
    return f'{100*x:.1f}%'


def observed(row, key):
    raw = row[key]
    return None if raw is None else raw / 100


def annual_rates(row, data_count):
    """Set an investment hurdle independently of the return on new capital."""
    metric = row["metric"]
    enterprise = metric.startswith("EV/")
    book = metric == "P/B"
    hist, last, net, op, normal, roe, roc, cash = (
        observed(row, k) for k in ("salesGrowth", "lastSalesGrowth", "netMargin",
                                    "operatingMargin", "normalMargin", "returnOnEquity",
                                    "returnOnCapital", "cashMargin"))
    debt = row["debtRatio"]
    conversion = row["cashToIncome"]

    # None is distinct from zero. Missing growth receives no extrapolation.
    trend = .50*bound(default(hist, 0), -.20, .40) + .30*bound(default(last, 0), -.25, .45)
    if hist is not None or last is not None:
        trend += .20*.025
    trend = bound(trend, -.12, .30)
    spread = abs(last-hist) if last is not None and hist is not None else 0
    m_gap = 0 if net is None or normal is None else bound((normal-net)/max(.10, abs(net)), -.55, .55)
    # Liabilities include non-interest-bearing claims. Use as a risk proxy only.
    leverage = max(0, default(debt, .60) - (.80 if book else .60))
    profitability = default(op if enterprise else net, default(cash, .10))
    uncertainty = .021 if data_count < 3 else (.010 if data_count < 5 else 0)
    cyclical = min(.012, .032*spread) + min(.006, .011*abs(m_gap))
    distress = .015 if profitability < 0 else (.006 if profitability < .05 else 0)
    if book:
        distress = .015 if roe < 0 else (.006 if roe < .05 else 0)
    elif (cash is not None and cash < 0) or (conversion is not None and conversion < 0):
        distress += .007
    risk = (.080 if enterprise else .095) + (.016 if enterprise else .035)*leverage
    risk += uncertainty + cyclical + distress
    if metric == "P/S":
        risk += .010
    if profitability >= .20 and leverage == 0 and data_count >= 5 and spread < .12:
        risk -= .006
    risk = bound(risk, .074 if enterprise else .089, .16)

    # Mean reversion and caps reduce the impact of leverage and extreme returns.
    clean_roe = default(roe, .115)/(1+1.40*leverage)
    if enterprise:
        roi = .75*default(roc, .105) + .25*.105
    elif roc is not None and roe is not None:
        roi = .48*roc + .32*clean_roe + .20*.115
    elif roc is not None:
        roi = .72*roc + .28*.115
    elif roe is not None:
        roi = .64*clean_roe + .36*.115
    else:
        roi = .115
    roi = bound(roi, .045, .35)
    return trend, m_gap, risk, roi


def near_term(row, trend, gap):
    m = row["metric"]
    conversion = row["cashToIncome"]
    if m == "P/B":
        # Losses erode book in full. Retain 40% of normalized positive income.
        roe1 = bound(.85*observed(row,"returnOnEquity")*(1 + .20*gap) + .15*.10, -.18, .32)
        book_delta = roe1*(.40 if roe1 > 0 else 1)
        return book_delta, roe1
    if row["sharedForecast"]:
        return 0, None
    adjustment = {"P/E":.20, "P/FCF":.09, "P/OCF":.08,
                  "EV/EBITDA":.06, "EV/adj. EBITDA":.06, "P/S":0}[m] * gap
    if m == "P/FCF" and conversion is not None and conversion > 0:
        # Partial correction of unusually high or low current cash conversion.
        adjustment += .10*bound(1-conversion, -.85, .50)
    return bound((1+trend)*(1+adjustment)-1, -.24, .38), None


def steady_return(roi, risk):
    # Allow at most 3.5 points of excess return after year ten.
    return risk + bound(.25*(roi-risk), -.02, .035)


def stage_weight(year):
    return 1 if year <= 5 else (10-year)/5


def book_multiple(risk, start):
    """Finite-stage dividend discount under clean surplus on 1 of exit equity."""
    capital, value = 1., 0.
    terminal_return = steady_return(start, risk)
    for year in range(1, 11):
        weight = 1-(year-1)/9
        roe = terminal_return + weight*(start-terminal_return)
        profit = capital*roe
        retention = weight*.4 + (1-weight)*.0225/terminal_return
        dividend = max(0, profit*(1-retention))
        value += dividend/(1+risk)**year
        capital += profit-dividend
    value += capital*(terminal_return-.0225)/(risk-.0225)/(1+risk)**10
    return value, terminal_return


def ocf_distributable(row, roi, growth):
    cash_signal = bound(default(row["cashToIncome"], 1)-1, -1, 1)
    return bound(.65 + .09*cash_signal + .55*(roi-.115)-.55*max(growth-.025,0), .42, .80)


def ebitda_net(row):
    # Replacement expenditure assumed to equal depreciation. No interest charge.
    margin = observed(row, "cashMargin")
    weak_cash = (margin is not None and margin < 0) or default(row["cashToIncome"], 1) < 0
    replacement = .30 if weak_cash else .20
    authenticity = .90 if row["metric"] == "EV/adj. EBITDA" else 1.
    return (1-replacement)*(1-.24)*authenticity


def exit_dcf(row, risk, roi, trend, basis):
    """Discount post-exit flows against one unit of the exit-year metric."""
    terminal_g = .0225
    terminal_roi = steady_return(roi, risk)
    # Restrict spending-funded growth for low-return issuers. P/FCF and P/OCF
    # already reflect different portions of the spending required for growth.
    next_g = .75*trend + .25*terminal_g
    limit = (.90 if basis in ('P/FCF','P/OCF') else .78)*roi
    next_g = bound(next_g, -.055, min(.225,limit))
    conversion = row["cashToIncome"]
    capex_factor = ocf_distributable(row,roi,next_g) if basis=="P/OCF" else 1
    ebitda_factor = ebitda_net(row) if basis.startswith("EV/") else 1.
    balance, value = 1.,0.
    for year in range(1, 11):
        weight = stage_weight(year)
        growth = terminal_g + weight*(next_g-terminal_g)
        return_i = terminal_roi + weight*(roi-terminal_roi)
        balance *= 1+growth
        if basis == 'P/FCF':
            payout = 1.
        elif basis == 'P/OCF':
            payout = capex_factor
        else:
            payout = (1-max(0,growth)/return_i)*ebitda_factor
            if basis == 'P/E' and conversion is not None and year <= 3:
                # Treat after-capex cash as a second estimate of the same
                # distributable amount, never as another capital charge.
                mix = .25*(4-year)/3
                payout = (1-mix)*payout + mix*bound(conversion, -.5, 1.2)
        value += balance*payout/(1+risk)**year
    if basis == 'P/FCF':
        payout = 1.
    elif basis == 'P/OCF':
        payout = capex_factor
    else:
        payout = (1-terminal_g/terminal_roi)*ebitda_factor
    value += balance*(1+terminal_g)*payout/(risk-terminal_g)/(1+risk)**10
    return value, next_g, capex_factor, ebitda_factor


def sales_multiple(row, risk, roi, trend):
    """Three transition years followed by earnings-based capitalization."""
    cash = observed(row,'cashMargin')
    net = observed(row,'netMargin')
    normal = observed(row,'normalMargin')
    prior = .065 + .10*bound(default(cash,0),-.20,.25)
    margin = bound(.40*prior + .40*default(net,prior) + .20*default(normal,prior), .025, .16)
    mature_risk = max(.095, risk-.015)
    mature_multiple = exit_dcf(row,mature_risk,max(roi,.115),.0225,'P/E')[0]
    transition_g = bound(.50*trend,0,.12)
    pv_sales = ((1+transition_g)/(1+risk))**3
    # Assume half of present cash losses persist in year one and 25% in year two.
    burn = -min(0,default(cash,0))
    ratio = (1+transition_g)/(1+risk)
    interim = burn*(.5*ratio + .25*ratio**2)
    return margin*mature_multiple*pv_sales-interim, margin, mature_multiple, transition_g, interim


def estimate(row, identified):
    # Pass the actual reviewer disclosure. Repackage if the reviewer recognized it.
    if identified is not False:
        raise ValueError("Blind reviewer must confirm non-recognition")
    m = row["metric"]
    count = sum(v is not None for k,v in row.items() if k not in ('metric','sharedForecast'))
    trend,gap,risk,roi = annual_rates(row,count)
    growth, roe1 = near_term(row,trend,gap)
    if row["sharedForecast"]:
        near = 'Forecast base held fixed.'
    elif m == 'P/B':
        near = f'Year-one ROE {pct(roe1)}. ' + ('Retain 40% of profit.' if roe1>0 else 'Loss reduces book in full.')
    elif row['salesGrowth'] is None and row['lastSalesGrowth'] is None:
        near = 'Flat sales assumed without sales history.'
    else:
        sources = []
        if row["salesGrowth"] is not None:
            sources.append(f'{row["salesGrowth"]}% CAGR')
        if row["lastSalesGrowth"] is not None:
            sources.append(f'{row["lastSalesGrowth"]}% latest')
        near = 'Sales ' + ', '.join(sources) + f'. Model trend {pct(trend)}.'
        if abs(growth-trend) > .0004:
            driver = 'Cash adjustment' if m=='P/FCF' else 'Margin adjustment'
            near += f' {driver} {(growth-trend)*100:+.1f} pp.'
    if m == 'P/B':
        multiple, terminal = book_multiple(risk,roe1)
        why = f'ROE fades to {pct(terminal)} by year ten. Dividends discounted at {pct(risk)}.'
    elif m == 'P/S':
        multiple, margin, pe, interim_growth, loss = sales_multiple(row,risk,roi,trend)
        why = f'Year-three net margin {pct(margin)} at {pe:.2f}x earnings. Sales grow {pct(interim_growth)} yearly. Discount at {pct(risk)}.'
        if loss > 0:
            why += f' PV of cash losses {loss:.3f}x sales.'
    else:
        multiple, later_g, distributable, net_factor = exit_dcf(row,risk,roi,trend,m)
        if m.startswith("EV/"):
            why = f'Tax and replacement leave {pct(net_factor)} for growth and payout. Capital return {pct(roi)}, WACC {pct(risk)}.'
        elif m == 'P/OCF':
            why = f'Reserve {pct(1-distributable)} of operating cash for capex. Equity hurdle {pct(risk)}.'
        elif m == 'P/FCF':
            why = f'Discount after-capex cash at {pct(risk)}.'
        else:
            why = f'Investment return {pct(roi)}, equity hurdle {pct(risk)}.'
            if row["cashToIncome"] is not None:
                why += f' Cash conversion {row["cashToIncome"]:.2f}x informs payout.'
        why += f' Post-exit growth {pct(later_g)} for five years.'
    if count < 5:
        label = 'No numeric inputs. ' if count == 0 else 'Limited data. '
    else:
        label = ''
    reason = f'{label}{near} {why}'
    assert isfinite(multiple) and multiple > 0 and len(reason)<240, (row, multiple, reason,len(reason))
    return dict(growth=round(100*growth,2),exit=round(multiple,4),recognized=identified,reason=reason)
