"""Reprice dated company inputs. A screen cannot write a research decision."""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
import json
import math
import re
from pathlib import Path
from statistics import median

import guard
from engine import outlook
from engine import dispersion
from engine import market

ROOT = Path(__file__).resolve().parents[1]
RATIOS = ("ps", "pe", "ev", "pb")
MODELS = {"EV/EBITDA": "ev", "P/FCF": "pfcf", "P/S": "ps", "P/E": "pe", "EV/adj. EBITDA": None, None: None}
CASH = .0375
STABLE = .05


def require(condition):
    if not condition:
        raise ValueError("invalid investment input")


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def load(name):
    raw = (ROOT / guard.data_path(name)).read_bytes()
    guard.inspect(name, raw)
    return json.loads(raw)


def validate_directory(directory):
    leaves = {t["name"] for t in directory["themes"]}
    used, parents = set(), set()

    def branch(item, depth):
        if isinstance(item, str):
            require(item in leaves and 0 < depth <= 2)
            used.add(item)
            return item
        require(depth < 2 and type(item) is dict and set(item) == {"name", "children"})
        name = item["name"]
        require(isinstance(name, str) and name.strip() and name not in parents | leaves)
        parents.add(name)
        children = item["children"]
        require(isinstance(children, list) and children)
        require(len({branch(v, depth+1) for v in children}) == len(children))
        return name

    for root in directory["navigation"]:
        branch(root, 0)
    require(used == leaves)


def validate_checks(rows, watch, cases, asof):
    active = {r["ticker"]: r for r in rows}
    require(set(watch) == {k for k, r in active.items() if r["decision"] == "Watch"})
    for reason in watch.values():
        require(set(reason) == {"reason", "why"} and reason["reason"] in {"Price", "Proof", "Both"})
        require(isinstance(reason["why"], str) and reason["why"].strip())
    require(isinstance(cases, list) and cases)
    seen = set()
    for c in cases:
        require(set(c) == set(("ticker company record follow baseline prior priorTarget test lead eventDate source "
                               "observed verdict impact outcome next reviewed decision target model blind currency").split()))
        require(all(isinstance(c[k], str) and c[k].strip() for k in
                    "ticker company test observed impact outcome next".split()))
        require(c["verdict"] in {"Supports", "Challenges", "Context", "Resolved"})
        require(c["prior"] in {"Buy", "Watch", "Skip"} and c["decision"] in {"Buy", "Watch", "Skip", "Retired"})
        require(c["currency"] in {"CAD", "TWD", "USD"})
        require(all(c[k] is None or positive(c[k]) for k in ("target", "priorTarget", "blind")))
        require(c["follow"] in active)
        if c["decision"] == "Retired":
            require(c["ticker"] not in active and c["target"] is None and c["verdict"] == "Resolved")
        else:
            require(c["ticker"] == c["follow"] and c["model"])
            r = active[c["ticker"]]
            require(c["currency"] == r["currency"])
            if c["reviewed"] == r["reviewDate"]:
                require(all(c[k] == r[k] for k in ("decision", "target", "blind")))
                require(c["model"] == r["valuation"])
        require(re.fullmatch(r"https[:]//github[.]com/johnson-lee-v0/thesis-scout/blob/[0-9a-f]{12}/reviews[.]json#L[0-9]+", c["record"]))
        start, event, checked = (date.fromisoformat(c[k]) for k in ("baseline", "eventDate", "reviewed"))
        require(start <= event <= checked <= asof)
        require(set(c["source"]) == {"label", "url"} and c["source"]["label"])
        require(re.fullmatch(r"https[:]//[a-z0-9.-]+/[^<>\s?#]+", c["source"]["url"]))
        lead = c["lead"]
        require(set(lead) == {"id", "title", "published", "firstSeen"} and lead["title"])
        require(re.fullmatch("[0-9a-f]{24}", lead["id"]) and lead["id"] not in seen)
        seen.add(lead["id"])
        published, received = (datetime.strptime(lead[k], "%Y-%m-%dT%H:%M:%SZ")
                               for k in ("published", "firstSeen"))
        require(published <= received and received.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/Toronto")).date() <= checked)


def validate_inputs(rows, themes, facts, assumptions):
    symbols = {r["ticker"] for r in rows}
    require(set(themes) == {"themes", "queries", "peers", "prospects", "navigation"})
    leads = themes["prospects"]
    extra = {row["ticker"] for row in leads}
    require(not extra & symbols and len(extra)==len(leads))
    validate_directory(themes)
    require(symbols == set(facts) == set(assumptions))
    require(set(themes["queries"]) == symbols | extra)
    for lead in leads:
        require(set(lead)==set("ticker company fund theme reason url asOf".split()))
        require(lead["theme"] in {g["name"] for g in themes["themes"]})
        require(lead["company"] == themes["queries"][lead["ticker"]] and lead["reason"] and lead["fund"])
        require(lead["url"].startswith("https://") and date.fromisoformat(lead["asOf"]))
    for group in ("themes", "peers"):
        seen = set()
        for block in themes[group]:
            fields = {"thesis", "watch"} if group == "themes" else {"caveat"}
            require(set(block) == fields | {"name", "tickers"} and block["name"] not in seen)
            seen.add(block["name"])
            members = block["tickers"]
            require(members and set(members) <= symbols and len(members) == len(set(members)))
            require(all(isinstance(block[k], str) and block[k].strip() for k in fields | {"name"}))
    require({k for row in themes["themes"] for k in row["tickers"]} == symbols)
    for r in rows:
        key = r["ticker"]
        a, f = assumptions[key], facts[key]
        require(set(a) == {"metric", "basis", "basisLabel", "exit", "netDebtPerShare", "reason", "method"})
        require(a["metric"] in MODELS and all(isinstance(a[k], str) and a[k].strip()
                                             for k in ("reason", "method", "basisLabel")))
        require(a["netDebtPerShare"] == 0 or a["metric"] in ("EV/adj. EBITDA","EV/EBITDA"))
        if r["target"] is not None:
            require(a["metric"] and positive(a["basis"]) and positive(a["exit"]))
            require(abs(a["basis"] * a["exit"] - a["netDebtPerShare"] - r["target"]) <= .0051)
        else:
            require(a["metric"] is a["basis"] is a["exit"] is None)
        require(set(f) == set("asOf end url basePrice ps pe ev pb earnings ebitdaPerShare fcfMargin intrinsic stress history context".split()))
        require(f["asOf"] == r["priceDate"] and f["basePrice"] == r["price"])
        require(f["url"].startswith("https://") and isinstance(f["context"], str))
        require(not f["end"] or date.fromisoformat(f["end"]) <= date.fromisoformat(f["asOf"]))
        require(all(f[k] is None or positive(f[k]) for k in RATIOS))
        earnings = f["earnings"]
        if f["pe"] is not None:
            require(isinstance(earnings, dict) and set(earnings) == {"eps", "method", "url"})
            require(positive(earnings["eps"]) and isinstance(earnings["method"], str) and earnings["method"].strip())
            require(earnings["url"] is None or earnings["url"].startswith("https://"))
            require(math.isclose(f["basePrice"] / earnings["eps"], f["pe"], rel_tol=1e-6))
        else:
            require(earnings is None)
        if a["metric"] in ("P/E", "P/S"):
            basis = "eps" if a["metric"] == "P/E" else "sales"
            require(basis in a["basisLabel"].lower())
        require(all(f[k] is None or (type(f[k]) in (int, float) and math.isfinite(f[k]))
                    for k in ("fcfMargin", "ebitdaPerShare", "intrinsic", "stress")))
        require(not f["stress"] or (f["intrinsic"] and 0 <= f["stress"] <= f["intrinsic"]))
        prev = ""
        for obs in f["history"]:
            require(all(obs[k] is None or (type(obs[k]) in (int, float) and math.isfinite(obs[k])) for k in RATIOS))
            require(set(obs) == set(RATIOS) | {"day","pfcf"})
            require(obs["pfcf"] is None or positive(obs["pfcf"]))
            require(prev < obs["day"] < f["asOf"] and date.fromisoformat(obs["day"]))
            prev = obs["day"]


def mark(company, quote, f):
    # Keep price and as-of date together, including on outages.
    valid = quote["price"] is not None and quote["date"] >= company["priceDate"]
    price = quote["price"] if valid else company["price"]
    day = quote["date"] if valid else company["priceDate"]
    ratios = {}
    for k in ("ps", "pb", "pe"):
        ratios[k] = f[k] * price / f["basePrice"] if f[k] else None
    ratios["pfcf"] = (100 * ratios["ps"] / f["fcfMargin"]
                      if positive(f.get("fcfMargin")) and positive(ratios["ps"]) else None)
    ev = f["ev"]
    if ev and price != f["basePrice"]:
        # Debt, cash, minority interests and preferred stock remain fixed.
        ev = ev + (price - f["basePrice"]) / f["ebitdaPerShare"] if positive(f["ebitdaPerShare"]) else None
    ratios["ev"] = ev if positive(ev) else None
    return dict(price=price, date=day, ratios=ratios, source=quote["status"] if valid else "review")


def direction(delta):
    if delta is None:
        return "No comparison"
    return "Expansion" if delta > STABLE + 1e-9 else "Contraction" if delta < -STABLE - 1e-9 else "Stable"


def bridge(a, mark):
    """Decompose the target on matching bases. Never label forward yield as historical."""
    out = dict(today=None, implied=None, direction="Withheld", shift=None, growth=None, comparison=None)
    if not a["metric"]:
        return out
    price, forecast, exit_ratio = mark["price"], a["basis"], a["exit"]
    market_base = price + a["netDebtPerShare"]
    require(positive(market_base))
    implied = market_base / forecast
    trailing = mark["ratios"].get(MODELS[a["metric"]])
    comparable = trailing or implied
    shift = exit_ratio / comparable - 1
    out.update(today=trailing, implied=implied, direction=direction(shift), shift=shift,
               growth=(forecast * trailing / market_base - 1) if trailing else None,
               comparison="trailing" if trailing else "forecast")
    return out


def relative(k, f, prices, peers):
    basket = next((p for p in peers if k in p["tickers"]), None)
    view = {}
    for m in dispersion.METRICS:
        start = dispersion.cutoff(date.fromisoformat(prices[k]["date"])).isoformat()
        dates = [row[m] for row in f["history"] if start <= row["day"] < prices[k]["date"] and positive(row[m])]
        values = {s: prices[s]["ratios"][m] for s in (basket or {}).get("tickers", [])
                  if s != k and prices[s]["date"] == prices[k]["date"] and positive(prices[s]["ratios"][m])}
        view[m] = dict(history=median(dates) if len(dates) >= 3 else None, n=len(dates),
                       peer=median(values.values()) if len(values) >= 2 else None, members=values)
    return dict(basket=basket["name"] if basket else None, caveat=basket["caveat"] if basket else None,
                metrics=view)


def screen(company, f, price, comparisons, asof):
    """The watch queue is deliberately independent of what the original reviewer decided."""
    target, blind = company["target"], company["blind"]
    level = price["price"]
    usd = company["currency"] == "USD"
    # Price-only USD opportunity cost reference. Neither this nor the blind view
    # determines the analyst decision or the research order.
    spread = (target/level - 1 - CASH) if target and usd else None
    stale = (price["source"] == "stale" or (asof - date.fromisoformat(price["date"])).days > 5 or
             (asof - date.fromisoformat(company["reviewDate"])).days > 45)
    # A relative discount merits review even if DCF alone rejects a premium franchise.
    cheap = []
    for k, stats in comparisons["metrics"].items():
        ratio = price["ratios"][k]
        if ratio and stats["history"] and stats["peer"] and ratio <= .85 * min(stats["history"], stats["peer"]):
            cheap.append(k)
    if stale:
        reason = "Price or research is dated. Confirm the latest close and filings."
    elif target is None:
        reason = "The evidence does not support a numerical target."
    elif not usd:
        reason = "Local currency. A USD cash comparison needs an FX assumption."
    else:
        reason = ""
    return dict(cashSpread=spread, reason=reason, discount=cheap, stale=stale,
                upside=target / level - 1 if target else None)


def build(rows, quotes, now):
    directory = load("themes.json")
    facts, models = load("fundamentals.json"), load("assumptions.json")
    validate_inputs(rows, directory, facts, models)
    watch, cases = load("watch.json"), load("cases.json")
    validate_checks(rows, watch, cases, now.date())
    theses, studies = load("theses.json"), load("studies.json")
    outlook.validate(rows, directory["prospects"], cases, theses, studies, now.date())
    forecasts = load("forecasts.json")
    outlook.validate_forecasts(forecasts, theses, now.date())
    briefs = load("briefs.json")
    outlook.validate_briefs(briefs, rows, models)
    research, earlier, variants = (load(name + ".json") for name in ("research", "earlier", "variants"))
    outlook.validate_research(research, directory["prospects"], now.date())
    outlook.validate_changes(earlier, variants, rows, models, briefs)
    reviews = load("checks.json")
    require(set(reviews) == set(facts))
    for c in rows:
        audit = reviews[c["ticker"]]
        require(set(audit) == set("alert alertNote independent challenge material gap investigation change from reviewMethod".split()))
        require(audit["independent"] in ("Buy", "Watch", "Skip") and audit["from"] in ("Buy", "Watch", "Skip"))
        require(positive(audit["alert"]) if c["target"] else audit["alert"] is None)
        require(not audit["material"] or audit["investigation"])
        require(c["decision"] != "Buy" or (positive(c["target"]) and audit["challenge"] and c["trigger"]))
    prices = {c["ticker"]: mark(c, quotes[c["ticker"]], facts[c["ticker"]]) for c in rows}
    stats = dispersion.build(rows,prices,facts,directory["peers"],now)
    output = {}
    for company in rows:
        k = company["ticker"]
        f, a, price = facts[k], models[k], prices[k]
        comparison = relative(k, f, prices, directory["peers"])
        b = bridge(a,price)
        output[k] = dict(willingness=outlook.willingness(a, price, b, f, stats[k]),
                         audit=reviews[k], watch=watch.get(k), price=price, inputs=f, model=a, dispersion=stats[k], relative=comparison, bridge=b,
                         screen=screen(company, f, price, comparison, now.date()))
    return dict(research=research, earlier=earlier, variants=variants, themes=directory["themes"], prospects=directory["prospects"], valuations=output, market=quotes,
                navigation=directory["navigation"], cases=cases, theses=theses, studies=studies, forecasts=forecasts, briefs=briefs,
                materiality={key:outlook.london(s["scale"],next(c["target"] for c in cases if c["lead"]["id"]==key))
                             for key,s in studies.items() if "scale" in s})
