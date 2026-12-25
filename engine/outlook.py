"""Keep editorial forecasts separate from evidence and purely arithmetic price sensitivities."""
from datetime import date, datetime
import math
import re
from zoneinfo import ZoneInfo


def require(ok):
    if not ok:
        raise ValueError("invalid outlook")


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


def sentence(s, maximum=420):
    return isinstance(s, str) and 3 <= len(s.strip()) <= maximum and s == s.strip() and '\n' not in s


def links(sources):
    require(isinstance(sources, list) and 1 <= len(sources) <= 10)
    for s in sources:
        require(set(s) == {"label","url"} and sentence(s["label"],100))
        require(re.fullmatch(r"https[:]//[a-z0-9.-]+/[^<>\s?#]+(?:#page=[0-9]+)?", s["url"]))


def validate(rows, prospects, cases, theses, studies, asof):
    reviewed = {c["ticker"]: c["reviewDate"] for c in rows}
    leads = {p["ticker"]: p["asOf"] for p in prospects}
    require(set(theses) == set(reviewed) | set(leads))
    for ticker, t in theses.items():
        require(set(t) == ({"points","asOf","more","less"} if ticker in reviewed else {"points","asOf"}))
        require(t["asOf"] == reviewed.get(ticker,leads.get(ticker)) and date.fromisoformat(t["asOf"]) <= asof)
        points = t["points"]
        require(isinstance(points,list) and len(points) == 3 and all(sentence(p,150) for p in points))
        if ticker in reviewed:
            require(sentence(t["more"],150) and sentence(t["less"],150))
            points = points + [t["more"],t["less"]]
        require(len(set(points)) == len(points))
    by_id = {c["lead"]["id"]: c for c in cases}
    require(isinstance(studies, dict) and set(studies) <= set(by_id))
    for key, s in studies.items():
        c = by_id[key]
        require(s["ticker"] == c["ticker"] and s["asOf"] == c["reviewed"])
        require(set(s) == {"ticker","asOf","question","finding","tests","next"} | ({"scale"} if "scale" in s else set()))
        require(all(sentence(s[k]) for k in ("question","finding","next")))
        require(isinstance(s["tests"],list) and 3 <= len(s["tests"]) <= 12)
        for t in s["tests"]:
            require(set(t) == {"label","evidence","reading","sources"})
            require(sentence(t["label"],80) and sentence(t["evidence"]) and sentence(t["reading"]))
            links(t["sources"])
        if "scale" in s:
            require(s["ticker"] == "UBER" and c["currency"] == "USD" and positive(c["target"]))
            require(date.fromisoformat(s["scale"]["fxDay"]) <= date.fromisoformat(s["asOf"]))
            links(s["scale"]["sources"])
            london(s["scale"],c["target"])


def london(scale, target):
    """One percentage point of *incremental* trips. No take rate or conversion assumption."""
    require(set(scale) == {"tripsMillions","fares","usdPerPound","fxDay","mobilityQuarterMillions",
                           "dilutedSharesMillions","fcfMillions","reserveMillions","sources","exit","basis"})
    require(all(positive(scale[k]) for k in ("tripsMillions","usdPerPound","mobilityQuarterMillions",
                                            "dilutedSharesMillions","exit","basis")))
    require(abs(scale["basis"]*scale["exit"] - target) <= .0051)
    require(isinstance(scale["fares"],dict) and 2 <= len(scale["fares"]) <= 10)
    require(all(sentence(k,50) and positive(v) for k,v in scale["fares"].items()))
    def trailing(values):
        require(isinstance(values,list) and len(values)==3 and all(positive(x) for x in values))
        return values[0] - values[1] + values[2]
    reported = trailing(scale["fcfMillions"])
    reserve = trailing(scale["reserveMillions"])
    require(0 < reserve < reported)
    incremental = scale["tripsMillions"]/100
    cash = scale["dilutedSharesMillions"]/scale["exit"]
    annualized = scale["mobilityQuarterMillions"]*4
    routes = {}
    for name, fare in scale["fares"].items():
        gross = incremental*fare*scale["usdPerPound"]
        routes[name] = dict(spendMillions=gross, share=gross/annualized)
    return dict(tripsMillions=incremental,annualizedMillions=annualized,routes=routes,
                cashPerDollarMillions=cash, cashPerTrip=cash/incremental,reported=reported,
                reserve=reserve, adjusted=reported-reserve)


def willingness(model, price, bridge, inputs, stats):
    """Price the forecast at the observed ratio, then change only the ratio.

    This is an arithmetic comparison. It does not predict that an observed
    multiple will persist. Keep net claims fixed and use per-share units.
    """
    if not model["metric"]:
        return None
    forecast = model["basis"]
    exit_ratio = model["exit"]
    claims = model["netDebtPerShare"]
    today = bridge["today"]
    current = price["price"]
    out = dict(perTurn=forecast, hold=None, operations=None, repricing=None, required=None, last=[])
    if not today:
        return out
    require(all(positive(v) for v in (current,forecast,today,exit_ratio)))
    hold = forecast*today - claims
    # No floor for enterprise models. A non-positive residual cannot be
    # represented as an investable share price.
    if hold > 0:
        out.update(hold=hold,operations=hold-current,repricing=forecast*(exit_ratio-today),
                   required=forecast*exit_ratio/today)
    name = {"P/S":"ps","P/FCF":"pfcf","P/E":"pe","EV/EBITDA":"ev"}.get(model["metric"])
    if name:
        start = stats[name]["fromDate"]
        observations = [r for r in inputs["history"] if start <= r["day"] < price["date"]][-4:]
        out["last"] = [dict(day=r["day"],value=r.get(name) if positive(r.get(name)) else None)
                       for r in observations]
    return out


# These describe the business economics. They never set an equity rating.
CATEGORIES = {"Slow grower", "Stalwart", "Fast grower", "Cyclical", "Turnaround", "Asset play"}


def validate_forecasts(forecasts, tickers, asof):
    """Require a dated, sourced, independently challenged view for each issuer."""
    require(isinstance(forecasts, dict) and set(forecasts) == set(tickers))
    for view in forecasts.values():
        require(isinstance(view, dict) and set(view) == {
            "asOf", "category", "months", "confidence", "prediction", "why",
            "challenge", "disproof", "sources"
        } | ({"basis"} if "basis" in view else set()))
        if "basis" in view:
            require(sentence(view["basis"], 320))
        require(sentence(view["asOf"], 10))
        start = date.fromisoformat(view["asOf"])
        require(start.isoformat() == view["asOf"] and start <= asof)
        require(type(view["months"]) is int and 1 <= view["months"] <= 60)
        require(view["category"] in CATEGORIES and view["confidence"] in {"Low", "Medium", "High"})
        fields = [view[key] for key in ("prediction", "why", "challenge", "disproof")]
        require(all(sentence(x, 280) for x in fields) and len(set(fields)) == 4)
        links(view["sources"])
        require(len({s["url"] for s in view["sources"]}) == len(view["sources"]))


STEPS = ("need", "edge", "payoff", "price", "downside", "test")


def validate_briefs(briefs, rows, models):
    """Tie every featured argument to a dated decision, sources and model."""
    active = {c["ticker"]: c for c in rows}
    buys = {k for k, c in active.items() if c["decision"] == "Buy"}
    require(isinstance(briefs, dict) and buys <= set(briefs) <= set(active))
    for symbol, story in briefs.items():
        row, model = active[symbol], models[symbol]
        require(set(story) == set(STEPS) | {"heading", "hook", "sources", "reviewDate",
                                          "decision", "target", "recheck", "stress", "comparable",
                                           "asOf", "judgment", "judgmentRefs"})
        require(all(story[k] == row[k] for k in ("reviewDate", "decision", "target")))
        require(sentence(story["hook"], 200) and sentence(story["heading"], 95))
        require(story["recheck"] is None or sentence(story["recheck"], 350))
        sources = story["sources"]
        links(sources)
        require(len({s["url"] for s in sources}) == len(sources) >= 2)
        require(all(re.search(r"20[0-9]{2}", src["label"]) for src in sources))
        require(story["asOf"] == row["reviewDate"] and sentence(story["judgment"], 410))
        refs = story["judgmentRefs"]
        require(isinstance(refs, list) and refs and all(type(n) is int and 1 <= n <= len(sources) for n in refs))
        used = set(refs)
        for key in STEPS:
            item = story[key]
            require(set(item) == {"title", "body", "refs"})
            require(sentence(item["title"], 90) and sentence(item["body"], 550))
            refs = item["refs"]
            require(isinstance(refs, list) and all(type(n) is int and 1 <= n <= len(sources) for n in refs))
            require(len(refs) == len(set(refs)))
            if key in ("edge", "payoff"):
                require(refs)
            used.update(refs)
        require(used == set(range(1, len(sources) + 1)))
        require(len({story[key]["body"] for key in STEPS}) == len(STEPS))
        comparable = story["comparable"]
        if comparable is not None:
            fields = {"sales", "operating", "equipment", "software", "refund"}
            require(set(comparable) == fields | {"period"} and model["metric"] == "P/FCF")
            require(date.fromisoformat(comparable["period"]) <= date.fromisoformat(row["reviewDate"]))
            require(all(positive(comparable[key]) for key in fields))
            require(0 < comparable["operating"] - sum(comparable[key] for key in
                    ("equipment", "software", "refund")) < comparable["sales"])
        stress = story["stress"]
        if stress is None:
            require(symbol not in buys)
            continue
        # Each stress is an illustration, with the same metric and claims as the review.
        require(set(stress) == {"basis", "multiple", "method"})
        require(positive(stress["basis"]) and positive(stress["multiple"]) and sentence(stress["method"], 220))
        require(model["metric"] and positive(story["target"]))
        residual = stress["basis"] * stress["multiple"] - model["netDebtPerShare"]
        require(0 < residual < story["target"])


def validate_research(research, prospects, asof):
    """Keep operating studies independent of the separately reconciled decision."""
    leads = {p["ticker"]: p["asOf"] for p in prospects}
    require(isinstance(research, dict) and set(research) == set(leads))
    fields = {"view", "need", "evidence", "economics", "challenge", "surprise", "test"}
    for k, x in research.items():
        require(set(x) == fields | {"asOf", "heading", "months", "confidence", "sources"})
        require(sentence(x["heading"], 125) and type(x["months"]) is int and 1 <= x["months"] <= 60)
        require(x["confidence"] in {"Low", "Medium", "High"})
        require(date.fromisoformat(leads[k]) <= date.fromisoformat(x["asOf"]) <= asof)
        require(all(sentence(x[f], 620) for f in fields) and len(set(x[f] for f in fields)) == len(fields))
        require(re.search(r"20[0-9]{2}", x["test"]) and re.search(r"[0-9]", x["economics"]))
        links(x["sources"])
        require(2 <= len(x["sources"]) == len({s["url"] for s in x["sources"]}))
        for s in x["sources"]:
            require(re.search(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}$", s["label"]))
            require(date.fromisoformat(s["label"][-10:]) <= date.fromisoformat(x["asOf"]))


def validate_changes(earlier, variants, rows, models, briefs):
    require(isinstance(earlier, dict) and isinstance(variants, dict))
    require(set(earlier) == {c["ticker"] for c in rows})
    require(set(variants) == set(earlier) - set(briefs))
    require(all(sentence(x, 330) for x in variants.values()) and len(set(variants.values())) == len(variants))
    for c in rows:
        k = c["ticker"]
        old = earlier[k]
        require(set(old) == {"decision", "reviewDate", "priceDate", "price", "currency", "target",
                             "model", "margin", "trigger", "testNote"})
        require(old["decision"] in ("Buy", "Watch", "Skip") and old["currency"] == c["currency"])
        require(date.fromisoformat(old["priceDate"]) <= date.fromisoformat(old["reviewDate"])
                <= date.fromisoformat(c["reviewDate"]))
        require(sentence(old["trigger"], 1200) and positive(old["price"]))
        require(old["testNote"] is None or sentence(old["testNote"], 650))
        a, b = old["model"], models[k]
        require(set(a) == {"metric", "basis", "exit", "netDebtPerShare"})
        if a["metric"] is not None:
            require(a["metric"] in ("P/S", "P/FCF", "P/E", "EV/EBITDA", "EV/adj. EBITDA"))
            require(positive(a["basis"]) and positive(a["exit"]) and positive(old["target"]))
            require(abs(a["basis"] * a["exit"] - a["netDebtPerShare"] - old["target"]) <= .0051)
        else:
            require(old["target"] is None)
        if old["margin"] is not None:
            require(a["metric"] == "P/S" and b["metric"] in {"P/FCF", "P/E", "EV/EBITDA"})
            require(positive(old["margin"]) and old["margin"] <= 100)
            require(abs(a["basis"]*old["margin"]/100 - b["basis"]) < .00005)


def _valuation_basis(doc, ticker, taiwan=False):
    """Inputs held outside the dated call. Exclude quotes and price sensitivities."""
    if taiwan:
        return {}  # The complete valuation travels with this listing's decision.
    note = doc.get("notebook", {}).get(ticker, {})
    closing = doc.get("outlooks", {}).get("closing", {}).get("reviews", {}).get(ticker, {})
    return dict(model=doc.get("valuations", {}).get(ticker, {}).get("model"),
                notebook={k: note[k] for k in ("base", "claims", "metric", "ratio", "period",
                          "shares", "shareType", "model", "second", "hold") if k in note},
                blind=note.get("recheck", {}).get("blind"),
                closing={k: closing[k] for k in ("base", "named", "blind", "review") if k in closing})


def _revised_value(side):
    amount = side.get("metricValue", side.get("basis", side.get("forecast")))
    multiple = side.get("multiple", side.get("exit"))
    claims = side.get("claims", 0)
    require(positive(amount) and positive(multiple) and type(claims) in (float, int) and math.isfinite(claims))
    return amount * multiple - claims


def _check_calls(prior, current, taiwan=False):
    def calls(doc):
        if taiwan:
            return doc.get("outlooks", {}).get("taiwan50", {}).get("decisions", {})
        return doc.get("decisions", {})

    old, new = calls(prior), calls(current)
    # Do not fold the local TSMC line into its ADR. A missing old listing
    # requires explicit retirement outside the quote-refresh path.
    require(old.keys() <= new.keys())
    for key, before in old.items():
        now = new[key]
        ticker = key + ".TW" if taiwan else key
        basis = _valuation_basis(prior, ticker, taiwan)
        fields = ("symbol", "asOf", "currency", "decision", "target", "band", "alert",
                  "next", "reference", "stress", "period", "horizon", "metric", "base",
                  "financials", "named", "blind", "second", "alternative", "unchanged")
        moved = (any(before.get(f) != now.get(f) for f in fields)
                 or basis != _valuation_basis(current, ticker, taiwan))
        if not moved:
            require(before.get("previous") == now.get("previous"))
            continue
        # A changed quote, a new timestamp or a review note alone provides
        # no permission to roll the model forward. Preserve the full chain.
        require(now.get("previous") == before and now.get("currency") == before.get("currency"))
        day = date.fromisoformat(now["asOf"])
        then = date.fromisoformat(before["asOf"])
        stamp = datetime.fromisoformat(current["asOf"].replace("Z", "+00:00"))
        require(stamp.tzinfo and then < day <= stamp.astimezone(ZoneInfo("America/Toronto")).date())
        outlooks = current.get("outlooks", {})
        packet = outlooks.get("closing", {}).get("reviews", {}).get(ticker) if now.get("sessionReview") else None
        packet = packet or outlooks.get("reassessment", {}).get("signed", {}).get(ticker) or now
        review = packet.get("reconciliation") or packet.get("review") or {}
        named, blind = packet.get("named", {}), packet.get("blind", {})
        require(not basis or review.get("previousBasis") == basis)
        require(blind.get("recognized") is False and blind.get("isolated") is True)
        require(len({r.get("reviewer") for r in (named, blind, review) if r.get("reviewer")}) == 3)
        require(review.get("basisChecked") is True and review.get("actionsChecked") is True)
        if now.get("target") is not None:
            values = [_revised_value(named), _revised_value(blind)]
            require(positive(now["target"]) and abs(values[0] - now["target"]) <= .0051)
            band = now.get("band")
            require(isinstance(band, list) and len(band) == 2 and
                    all(positive(p) and abs(p-v) <= .0051 for p,v in zip(band,sorted(values))))
        else:
            require(now.get("band") is None)
        require(sentence(review.get("whyNow") or review.get("why"), 1200))
        require(review.get("originalTest") == before.get("next") and before.get("next"))
        require(any(isinstance(s, dict) and re.fullmatch(r"https[:]//[a-zA-Z0-9.-]+/\S+", s.get("url", ""))
                    and s.get("date") and then < date.fromisoformat(s["date"]) <= day
                    for s in named.get("sources", [])))


def require_revision(prior, current):
    """Keep every dated call and its underwriting intact across refreshes."""
    _check_calls(prior, current)
    _check_calls(prior, current, taiwan=True)
    if "earlier" not in prior:
        return
    past = {c["ticker"]: c for c in prior["companies"]}
    for c in current["companies"]:
        k = c["ticker"]
        if k not in past:
            continue
        before = past[k]
        model = prior["valuations"][k]["model"]
        new = current["valuations"][k]["model"]
        fields = ("decision", "target", "trigger")
        moved = any(c[key] != before[key] for key in fields) or model != new
        rec = current["earlier"][k]
        if moved:
            require(rec["testNote"] and rec["testNote"] != prior["earlier"][k]["testNote"])
            require(all(before[f] == rec[f] for f in fields + ("reviewDate", "price", "priceDate", "currency")))
            require(all(model[f] == rec["model"][f] for f in rec["model"]))
        else:
            require(all(rec[f] == prior["earlier"][k][f] for f in rec if f != "testNote"))
