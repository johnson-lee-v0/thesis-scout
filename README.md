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

Each ticker has three points on customer demand, competitive advantage and the financial payoff. For unrated companies these are questions to investigate. For reviewed companies, compare the conditions that could lift or reduce the multiple. When the data allow, Scout applies the trailing multiple to the forecast, then changes the multiple while holding the forecast and net claims fixed. This separates changes in the underlying metric from changes in what investors pay for it. Accounting adjustments can affect that comparison. The last four prior observation dates give historical reference points where available.

[Uber in London](https://johnson-lee-v0.github.io/thesis-scout/#review-UBER) shows how to investigate a development. Check the customer need, competing offers, local feedback and paid repeat usage. Count only incremental demand, estimate how much reaches shareholders and state what would change the assessment. The London calculation measures scale per percentage point of trip share. It makes no prediction about share gains.

Keep the three points in theses.json dated to the underlying review or research lead. Include both multiple arguments for each reviewed stock. Add a sourced assessment to studies.json using the exact lead ID and assessment date in cases.json. Daily collection updates signals and valuation comparisons. It cannot promote an unreviewed headline to evidence or rewrite an investment decision.

The compact card leads with the dated close, price target, reconsideration price, blind estimate and current and exit multiples. Expand it for the forecast calculation, the business case behind the exit, comparable companies, historical charts, risk, primary links and prior decisions. The 12-month target period starts at the review date. The latest available dated close is compared with that fixed target.

Daily US closes come from [AYUSHKHAIRE’s dataset](https://huggingface.co/datasets/AYUSHKHAIRE/all-stock-market-data-daily-updates) and Taiwan closes from [TWSE](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL). Canadian listings retain the dated review price and provide a link to TMX. The site shows the actual price date. A stale quote or failed check never advances that date.

P/E uses earnings per share, with the supporting method shown beside the financial inputs. P/S and P/B scale with the price. EV/EBITDA holds net debt and other claims constant and needs EBITDA per share to update. Where no comparable trailing denominator exists, both prices use the same forecast. A change within 5% is stable. Larger moves are expansion or contraction.

The return comparison subtracts 3.75% from USD target price upside, before dividends. It informs judgment and cannot veto a rating. A separate filter highlights discounts of at least 15% to both historical and peer medians. Historical and peer standard deviations use separate samples. The history chart identifies sparse observations and the peer calculation excludes the subject. Estimates, rating changes, challenge findings and price alerts are reconciled in checks.json. Price alerts prompt a fresh review when crossed.

P/FCF uses trailing free cash flow. Earnings, cash flow, enterprise value and sales forecasts each require a documented exit thesis.

Watch requires a price, operating evidence or both. Maintain the reason and specific missing test in watch.json alongside each review. When the displayed close exceeds the research target, an evidence-only Watch is displayed under both conditions. A price alert requests a new review. It never changes a decision automatically.

The signals panel separates candidate headlines from reviewed thesis checks. Record the prior test, report, independent evidence, mechanism, open question and dated assessment in cases.json. Append checks with distinct report IDs. Preserve earlier dates and decisions even after the rolling feed drops the item. A same-day comparison cannot establish the sequence of a forecast and an event. Check corporate actions before retaining an active listing. Remove acquired issuers from coverage, preserve the closing evidence and route ongoing coverage to the surviving company.

The navigation tree in themes.json covers every detailed theme. Each level combines companies and news across its children. Each company appears once per view even when it belongs to multiple subthemes. Unrated companies remain searchable with links to evidence. The AI framework follows [Jensen Huang’s five layers](https://blogs.nvidia.com/blog/ai-5-layer-cake/).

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
