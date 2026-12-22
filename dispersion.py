"""Show trailing valuation against the company's own past and same-close peers."""
from datetime import date, datetime
from math import isfinite
from statistics import fmean, median, stdev

METRICS = ("ps", "pe", "ev", "pb", "pfcf")


def positive(n):
    return type(n) in (int, float) and isfinite(n) and n > 0


def cutoff(day):
    """Include the five-year anniversary. Adjust leap-day closes to February 28."""
    try:
        return day.replace(year=day.year - 5)
    except ValueError:
        return day.replace(year=day.year - 5, day=28)


def summarize(values, current, minimum):
    """The subject being compared never adds a point to its own reference sample."""
    n = len(values)
    center = fmean(values) if n else None
    sd = stdev(values) if n >= minimum else None
    z = (current - center) / sd if positive(current) and positive(sd) else None
    return dict(n=n, mean=center, sd=sd, z=z,
                median=median(values) if n >= minimum else None)


def build(rows, prices, facts, peers, now):
    """Use the date of the actual price even if the latest feed arrived much later."""
    asof = now.date() if isinstance(now, datetime) else now
    result = {}
    for company in rows:
        symbol = company["ticker"]
        mark = prices[symbol]
        close = date.fromisoformat(mark["date"])
        if close > asof:
            raise ValueError("valuation date is in the future")
        start = cutoff(close)
        group = next((p["tickers"] for p in peers if symbol in p["tickers"]), ())
        others = [prices[s]["ratios"] for s in dict.fromkeys(group)
                  if s != symbol and s in prices and prices[s]["date"] == mark["date"]]
        history = [(date.fromisoformat(r["day"]), r) for r in facts[symbol]["history"]
                   if start.isoformat() <= r["day"] < mark["date"]]
        result[symbol] = {}
        for key in METRICS:
            current = mark["ratios"].get(key)
            points = [(day, r[key]) for day, r in history if positive(r.get(key))]
            own = summarize([x for _, x in points], current, 3)
            sample = [x[key] for x in others if positive(x.get(key))]
            peer = summarize(sample, current, 2)
            dates = [start] + [day for day, _ in points] + [close]
            # Fewer than 16 quarterly marks or a gap beyond two quarters merits a caveat.
            sparse = len(points) < 16 or any((b-a).days > 186 for a, b in zip(dates, dates[1:]))
            own.update(start=points[0][0].isoformat() if points else None,
                       end=points[-1][0].isoformat() if points else None, sparse=sparse)
            result[symbol][key] = dict(own=own, peer=peer, fromDate=start.isoformat())
    return result
