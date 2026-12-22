# Thesis Scout

[Daily brief](https://johnson-lee-v0.github.io/thesis-scout/) ·
[How it works](https://johnson-lee-v0.github.io/thesis-scout/#how) ·
[Check runs](https://github.com/johnson-lee-v0/thesis-scout/actions)

The public research notebook follows 115 companies across 29 overlapping investment themes. Prices are delayed closes or dated review prices. Investment calls and estimates are research opinions as of each review. They can be wrong. This site has no account or trading integration.

## What runs automatically

GitHub Actions checks the public sources in monitor.py at 22:37 UTC every day, on a push to main or by manual dispatch. Each edition includes a link to its run, source health, publication times and first sightings. A publication can be delayed. Check the date on the site.

Public research feeds, issuer releases, selected Pulse AI Market links, news searches and central bank announcements are checked without sign-in. Pulse entries must match their recorded reading review and lead to an approved publisher. Where available the dated Pulse interpretation appears beside the publisher link. Scout company reviews have their own sources and dates. Tantalus Systems and Radisson Mining use their company-specific TMX Newsfile feeds. Each channel must match the issuer. Search matches are leads. A company mention can be ambiguous. The source log distinguishes a failed check from a successful check with zero matching stories.

Searches cover all reviewed tickers in batches. The job retains up to 30 days of headlines and the latest 30 check summaries. Each check accepts up to 100 items per ordinary feed and limits company searches to three matches per name. A completed query does not guarantee relevant results. The source log distinguishes partial checks and missed names. Retained headlines can survive an outage. The first run starts a new record. Later runs require the last published edition to preserve history. A failed build leaves the last good site in place.

## How to read a company

The compact card leads with the dated close, price target, blind estimate and current and exit multiples. Expand it for the forecast calculation, the business case behind the exit, comparable companies, historical charts, risk, primary links and prior decisions. The 12-month target period starts at the review date. Today's close is compared with that fixed target.

Daily US closes come from [AYUSHKHAIRE’s dataset](https://huggingface.co/datasets/AYUSHKHAIRE/all-stock-market-data-daily-updates) and Taiwan closes from [TWSE](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL). Canadian listings retain the dated review price and provide a link to TMX. The site shows the actual price date. A stale quote or failed check never advances that date.

P/E uses earnings per share, with the supporting method shown beside the financial inputs. P/S and P/B scale with the price. EV/EBITDA holds net debt and other claims constant and needs EBITDA per share to update. Where no comparable trailing denominator exists, both prices use the same forecast. A change within 5% is stable. Larger moves are expansion or contraction.

The cash screen requires both estimates to exceed the 3.75% USD hurdle, positive trailing free cash flow, a close at most five days old and research at most 45 days old. The discount screen identifies a multiple at least 15% below both its own historical median and the same-date peer median. It can flag a premium business above a conservative cash-flow appraisal. Both screens help prioritize research. The strict entry comparison is the lower of stressed value or 75% of the base cash-flow estimate when available.

## How a call changes

A separate research review records the original idea, company evidence, valuation assumptions, blind check where available, risks and conditions for a new decision. A new headline alone cannot change an estimate. The public input is reviews.json. A dated update keeps the earlier call, target, reviewer and source links in the company timeline. Git history preserves the full rationale. Each ticker needs memberships, search terms and a peer assessment in themes.json, sourced financial data and dates in fundamentals.json, and the chosen denominator, exit and explanation in assumptions.json. Withhold an unsupported estimate. Confirm the target reconciles to the forecast times its multiple, less net debt per share for enterprise value. Historical studies sometimes restricted the available ratings. New reviews can record Buy, Watch or Skip.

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
