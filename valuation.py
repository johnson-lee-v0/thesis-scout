"""Reprice dated company inputs. A screen cannot write a research decision."""
from datetime import date
import json
import math
from pathlib import Path
from statistics import median

import guard
import market

ROOT = Path(__file__).resolve().parent
RATIOS = ("ps", "pe", "ev", "pb")
MODELS = {"P/S": "ps", "P/E": "pe", "EV/adj. EBITDA": None, None: None}
CASH = .0375
STABLE = .05


def require(condition):
    if not condition:
        raise ValueError("invalid investment input")


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def load(name):
    raw = (ROOT / name).read_bytes()
    guard.inspect(name, raw)
    return json.loads(raw)


def validate_inputs(rows, themes, facts, assumptions):
    symbols = {r["ticker"] for r in rows}
    require(set(themes) == {"themes", "queries", "peers"})
    require(symbols == set(facts) == set(assumptions) == set(themes["queries"]))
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
        require(a["netDebtPerShare"] == 0 or a["metric"] == "EV/adj. EBITDA")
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
            require(set(obs) == set(RATIOS) | {"day"})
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
    implied = (price + a["netDebtPerShare"]) / forecast
    trailing = mark["ratios"].get(MODELS[a["metric"]])
    comparable = trailing or implied
    shift = exit_ratio / comparable - 1
    out.update(today=trailing, implied=implied, direction=direction(shift), shift=shift,
               growth=(forecast * trailing / price - 1) if trailing else None,
               comparison="trailing" if trailing else "forecast")
    return out


def relative(k, f, prices, peers):
    basket = next((p for p in peers if k in p["tickers"]), None)
    view = {}
    for m in RATIOS:
        dates = [row[m] for row in f["history"] if positive(row[m])]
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
    cash = min(target, blind)/(1 + CASH) if usd and target and blind else None
    strict = (min(.75*f["intrinsic"], f["stress"])
              if f["intrinsic"] and f["stress"] is not None else None)
    stale = (price["source"] == "stale" or (asof - date.fromisoformat(price["date"])).days > 5 or
             (asof - date.fromisoformat(company["reviewDate"])).days > 45)
    # A relative discount merits review even if DCF alone rejects a premium franchise.
    cheap = []
    for k, stats in comparisons["metrics"].items():
        ratio = price["ratios"][k]
        if ratio and stats["history"] and stats["peer"] and ratio <= .85 * min(stats["history"], stats["peer"]):
            cheap.append(k)
    positive_cash = positive(f["fcfMargin"])
    if stale:
        reason = "Refresh the quote or investment review before evaluating an entry."
    elif not target:
        reason = "No defensible price target. Check the missing inputs below."
    elif not usd:
        reason = "Compare local returns with USD cash after currency effects."
    elif not blind:
        reason = "The independent estimate was withheld or the issuer was identified."
    elif level >= cash:
        reason = "The lower of the two estimates does not beat the cash hurdle."
    elif not positive_cash:
        reason = "Positive trailing free cash flow has not been established."
    else:
        reason = ""
    active = not reason
    return dict(entry=cash, conservative=strict, reason=reason, passes=active,
                passesCashValue=bool(strict is not None and level <= strict and not stale),
                discount=cheap, stale=stale,
                upside=target / level - 1 if target else None)


def build(rows, quotes, now):
    directory = load("themes.json")
    facts, models = load("fundamentals.json"), load("assumptions.json")
    validate_inputs(rows, directory, facts, models)
    prices = {c["ticker"]: mark(c, quotes[c["ticker"]], facts[c["ticker"]]) for c in rows}
    output = {}
    for company in rows:
        k = company["ticker"]
        f, a, price = facts[k], models[k], prices[k]
        comparison = relative(k, f, prices, directory["peers"])
        output[k] = dict(price=price, inputs=f, model=a, relative=comparison, bridge=bridge(a, price),
                         screen=screen(company, f, price, comparison, now.date()))
    return dict(themes=directory["themes"], valuations=output, market=quotes)
