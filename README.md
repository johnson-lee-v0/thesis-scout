# Thesis Scout

[Daily brief](https://johnson-lee-v0.github.io/thesis-scout/) ·
[How it works](https://johnson-lee-v0.github.io/thesis-scout/#how) ·
[Check runs](https://github.com/johnson-lee-v0/thesis-scout/actions)

The public research notebook follows 137 companies across six broad themes. Prices are delayed closes or dated review prices. Investment calls and estimates are research opinions as of each review. They can be wrong. This site has no account or trading integration.

## What runs automatically

GitHub Actions checks the public sources in monitor.py at 22:37 UTC every day, on a push to main or by manual dispatch. Each edition includes a link to its run, source health, publication times and first sightings. A publication can be delayed. Check the date on the site.

Public research feeds, issuer releases, selected Pulse AI Market links, news searches and central bank announcements are checked without sign-in. Pulse entries must match their recorded reading review and lead to an approved publisher. Where available the dated Pulse interpretation appears beside the publisher link. Scout company reviews have their own sources and dates. Tantalus Systems and Radisson Mining use their company-specific TMX Newsfile feeds. Each channel must match the issuer. Search matches are leads. A company mention can be ambiguous. The source log distinguishes a failed check from a successful check with zero matching stories.

Searches cover all tickers in batches. The job retains up to 30 days of headlines and the latest 30 check summaries. Each check accepts up to 100 items per ordinary feed and limits company searches to three matches per name. A completed query does not guarantee relevant results. The source log distinguishes partial checks and missed names. Retained headlines can survive an outage. The first run starts a new record. Later runs require the last published edition to preserve history. A failed build leaves the last good site in place.

## How to read a company

The [company list](https://johnson-lee-v0.github.io/thesis-scout/) leads with the business question, why it matters to an investor, and the confidence and timeframe of the operating view. Open a case to follow the customer's decision, the company's advantage, cash generation, the valuation, an opposing view and the next test. The stock target covers 12 months from review. A business prediction can cover up to five years.

For example, [Nvidia](https://johnson-lee-v0.github.io/thesis-scout/#review-NVDA) asks whether cloud operators that design chips will keep ordering from an outside supplier. [Hasbro](https://johnson-lee-v0.github.io/thesis-scout/#review-HAS) connects repeat purchases to a cash margin after software spending and one-time refunds. [Vistra](https://johnson-lee-v0.github.io/thesis-scout/#review-VST) shows how a signed sale can displace existing sales. A case flagged for review keeps its original decision and target visible until a complete reassessment.

**Compare prices** shows the price, target, alert and multiples on the list. In a Buy, **Test the assumptions** changes one comparison at a time. The original case uses the published forecast and exit multiple. The same-multiple calculation holds the observed valuation ratio constant. The downside changes the operating result and the valuation. These are sensitivities with no assigned probabilities. Review the price date before using them. **Signals** separates new headlines from assessed events. Use **Filters** for sorting, business types, relative discounts and news since review.

The [five illustrations by Market Circus](https://x.com/marketcircushq/status/2134886197755588973) informed the format. Scout uses the six Peter Lynch categories as questions about the business. A category is an editorial judgment, independent of the investment rating. A tenfold return in five years would require about 58.5% annual compounding before distributions. That illustrates how demanding such a result would be. It is neither a forecast nor a screening threshold.

| Business type | What to investigate | What puts the case at risk |
| --- | --- | --- |
| Slow grower | Recurring demand and maintenance costs | Cash no longer covers essential spending |
| Stalwart | Retention, pricing power and repeat use | Buyers reduce usage or switch at renewal |
| Fast grower | Remaining customers, new sites and repeat economics | New groups cost more to reach and spend less |
| Cyclical | Replacement demand, capacity and midcycle profit | Inventory rises while orders and prices soften |
| Turnaround | Customer recovery and financing runway | Funding runs out before the recovery pays for itself |
| Asset play | Ownership, realistic buyers and claims on proceeds | Delays, debt or dilution consume the value |

## How to prepare a research update

1. **Act as the owner.** Give the business analyst an isolated brief with products, users and public operating evidence. Withhold share prices, valuation models, ratings and previous conclusions. Explain the problem, frequency of use, budget owner, switching costs and alternatives. Look for customer accounts, demonstrations, procurement records, reviews, competitor offers and observed payments. Separate anecdotes, pilots and waitlists from repeat paid use. For renewals, look at account retention, seats, usage, contract terms and spend separately.
2. **Write down the prediction.** Pick the period the decision needs, up to 60 months. Say what you expect, why, how confident you are and what would change your mind. Confidence applies to the operating forecast. Low means substantial reliance on inference, Medium means evidence for the mechanism with a material uncertainty, and High needs direct repeated observations. Confidence carries no implied probability. A negative or mixed view is valid.
3. **Challenge every issuer.** A separate agent gets the operating claim and supporting material without prices or ratings, including for Skips and ETF leads. Seek the strongest alternative explanation, customer substitute, relevant base rate or contrary observation. Check the entire ticker roster. Record a weak link or an unresolved question even when there is no credible reason to disagree. A challenge is a hypothesis unless verified. Reconcile changes against sources before publishing.
4. **Test economics.** Identify how much demand is genuinely new, who keeps the revenue and what capital, inventory, debt or extra shares are needed. Translate the outcome into profit and cash per share. For [Uber in London](https://johnson-lee-v0.github.io/thesis-scout/#review-UBER), one percentage point of trip share is a scale calculation. It does not predict adoption. Distinguish paid rides from replaced trips. Isolate the cash impact from the change in what investors pay for it.
5. **Value, then compare.** Use a business-appropriate measure and explain the exit multiple. PEG can help when comparable earnings growth is positive and sustainable. A checklist, PEG cutoff or assumed portfolio weight never sets a rating. Reconcile a full named valuation with a separate anonymous valuation, a recognition check and independent primary evidence before a new rating or target. A business challenger cannot substitute for the blind valuation. Preserve the existing dated decision when this work is incomplete.
6. **Revisit the claim.** Compare dated evidence with the original prediction using consistent periods and units. Check sooner when a catalyst arrives and at the end of the stated window. Identify costs of buying more, reasons to wait, and conditions for exit. Missing disclosure leaves the test unresolved. Keep the operating outcome separate from the subsequent return.

## Publishing contract

Each Buy needs a dated, sourced argument in [briefs.json](briefs.json). Other selected decisions can have one too. Keep the original rating and target in the review record. A brief must agree on symbol, decision, review date and price target, with a separate explanation when a valuation needs revisiting. Before writing, check for evidence already available when the forecast was made, including any dated Pulse interpretation. A signed contract cannot count as a later prediction.

1. Write a specific investment question and a direct answer. Explain why a customer chooses this product, what a competitor offers, who keeps the revenue and what drives profit per share. Use real purchase or usage evidence. Identify any missing proof.
2. Show what is incremental. Convert the claim into a unit sensitivity or hurdle and connect it to the company total. Compare the same periods, units and cash definitions. Quantify the effect of a lower multiple and explain why the risk is worth taking at the reviewed price.
3. Record the strongest objection, the next dated observation, a condition that would overturn the view and the consequence for the recommendation. Each step in the file has a title, body and one-based references to dated sources. The publisher checks the references, distinct steps and downside arithmetic. Editorial review still has to verify the claims and challenge the conclusion.
4. For a cash-flow normalization, reconcile trailing sales and cash from operations, less equipment, software and cash refunds on the same period in millions. The case uses the comparable margin against trailing sales per share. The history table keeps the original figures to make the difference inspectable. Published price returns use the displayed close and exclude dividends.

Maintain one record per active issuer in [forecasts.json](forecasts.json), including ETF discoveries. Each entry contains `asOf` (Toronto research date), `category`, `months` (integer 1–60), `confidence`, `prediction`, `why`, `challenge`, `disproof` and dated `sources` with a label and HTTPS URL. Use the optional `basis` for a specific observation and what it can establish. Sources support the business context. Forecasts and challenges are Scout’s interpretation. The displayed end month follows the research date, never the latest quote. Record a fresh date only on an actual reassessment. [Version history](https://github.com/johnson-lee-v0/thesis-scout/commits/main/forecasts.json) preserves prior forecasts.

The daily build validates roster coverage, allowed fields, sources, dates and horizons. It cannot verify an analyst’s independence or replace editorial judgment. The initial business forecasts were added separately to existing investment reviews. Their publication does not retroactively establish that earlier ratings used this method. A new forecast alone changes no target or rating.

Keep the three underlying points in theses.json dated to the review or research lead. Include both multiple arguments for each reviewed stock. Add a sourced event assessment to studies.json using the exact lead ID and assessment date in cases.json. Retain the original evidence and assumptions. Source checks never promote an unverified headline to evidence.

## How to read the numbers

Daily US closes come from [AYUSHKHAIRE’s dataset](https://huggingface.co/datasets/AYUSHKHAIRE/all-stock-market-data-daily-updates) and Taiwan closes from [TWSE](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL). Canadian listings retain the dated review price and provide a link to TMX. The site shows the actual price date. A stale quote or failed check never advances that date.

P/E uses earnings per share, with the supporting method shown beside the financial inputs. P/S and P/B scale with the price. EV/EBITDA holds net debt and other claims constant and needs EBITDA per share to update. Where no comparable trailing denominator exists, both prices use the same forecast. A change within 5% is stable. Larger moves are expansion or contraction.

The return comparison subtracts 3.75% from USD target price upside, before dividends. It informs judgment and cannot veto a rating. A separate filter highlights discounts of at least 15% to both historical and peer medians. Historical and peer standard deviations use separate samples. The history chart identifies sparse observations and the peer calculation excludes the subject. Estimates, rating changes, challenge findings and price alerts are reconciled in checks.json. Price alerts prompt a fresh review when crossed.

P/FCF uses trailing free cash flow. Earnings, cash flow, enterprise value and sales forecasts each require a documented exit thesis.

Watch requires a price, operating evidence or both. Maintain the reason and specific missing test in watch.json alongside each review. When the displayed close exceeds the research target, an evidence-only Watch is displayed under both conditions. A price alert requests a new review. It never changes a decision automatically.

The [Signals page](https://johnson-lee-v0.github.io/thesis-scout/#signals) separates candidate headlines from reviewed thesis checks. Record the prior test, report, independent evidence, mechanism, open question and dated assessment in cases.json. Append checks with distinct report IDs. Preserve earlier dates and decisions even after the rolling feed drops the item. A same-day comparison cannot establish the sequence of a forecast and an event. Check corporate actions before retaining an active listing. Remove acquired issuers from coverage, preserve the closing evidence and route ongoing coverage to the surviving company.

The navigation tree in themes.json covers every detailed theme. Each level combines companies and news across its children. Each company appears once per view even when it belongs to multiple subthemes. Unrated companies remain searchable with links to evidence. The AI framework follows [Jensen Huang’s five layers](https://blogs.nvidia.com/blog/ai-5-layer-cake/).

## How a call changes

A separate research review records the original idea, company evidence, valuation assumptions, blind check and its recognition status, risks and conditions for a new decision. A new headline alone cannot change an estimate. The public input is reviews.json. A dated update keeps the earlier call, target, reviewer and source links in the company timeline. Git history preserves the full rationale. Each ticker needs memberships, search terms and a peer assessment in themes.json, sourced financial data and dates in fundamentals.json, and the chosen denominator, exit and explanation in assumptions.json. Withhold an unsupported estimate. Confirm the target reconciles to the forecast times its multiple, less net debt per share for enterprise value. Historical studies sometimes restricted the available ratings. New reviews can record Buy, Watch or Skip.

## Reproduce an edition

Use Python 3.11 or later in a clean checkout. All dependencies are in the standard library. Build into a new directory outside the checkout.

~~~sh
python3 -B guard.py source .
python3 -B -m unittest discover -p 'test_*.py'
python3 -B publish.py ../edition
python3 -B guard.py site ../edition
python3 -B publish.py ../next-edition --previous ../edition/data.json
~~~

The preflight checks exact file lists, public URL hosts, private information, credential patterns and unsafe file types. Only index.html, styles.css, app.js and data.json go to Pages. The build can read repository contents. A separate job deploys the checked artifact. This repository is public too. Review all changes and scan the commit before pushing. Never import private workspace files or runtime settings.
