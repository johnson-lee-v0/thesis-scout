# Thesis Scout

[Daily brief](https://johnson-lee-v0.github.io/thesis-scout/) ·
[How it works](https://johnson-lee-v0.github.io/thesis-scout/#how) ·
[Check runs](https://github.com/johnson-lee-v0/thesis-scout/actions)

The public research notebook covers 547 distinct companies, including 137 across six broad themes and 500 in the S&P 500 snapshot. The public edition uses historical review prices for US and Canadian companies. The personal edition can refresh US prices through Alpaca. Investment calls and estimates are research opinions as of each review. They can be wrong. This site has no account or trading integration.

## Start with the business

Read the [investment philosophy](https://johnson-lee-v0.github.io/thesis-scout/#philosophy), then the [company decisions](https://johnson-lee-v0.github.io/thesis-scout/#brief) and [evidence review](https://johnson-lee-v0.github.io/thesis-scout/#signals). Predict a concrete customer decision before looking at the stock. Explain the alternative they could choose, why that option might win and the profit or cash left per share. Forecast the next unreported result and give a dated way to disprove it. One serious opposing check is required per company. A contrarian conclusion is optional.

[Leopold Aschenbrenner](https://situational-awareness.ai/racing-to-the-trillion-dollar-cluster/) informs the questions about scarce capacity. [AI 2027](https://ai-2027.com/) and its [timelines](https://ai-2027.com/research/timelines-forecast) inform a fast research-automation scenario. [Warren Buffett](https://www.berkshirehathaway.com/letters/1992.html) informs the reinvestment test. [Howard Marks](https://www.oaktreecapital.com/insights/memo/is-it-a-bubble) informs the distinction between a promising technology and the return to its financiers. Use the authors’ own words and dated issuer evidence. Never infer an endorsement from a repost or a separate prediction.

## Deciding before results

The next earnings report scores a prediction. A buyer who waits for that report can miss the return. Start with the first customer or competitor decision that can change the economics. Explain how it could reach profit or cash, how reliable the clue is and why someone else might interpret it differently. A widely known order or a falling share price alone offers no such advantage.

[Early review](https://johnson-lee-v0.github.io/thesis-scout/#early) is a short editorial list within Companies. Prioritize cases where operating research could change a decision ahead of the catalyst. Explain the ranking, include counterexamples, remove resolved names and date each review. No mechanical screen sets conviction. A new Buy can precede a published result when the named valuation, independent anonymous pass with recognition check, primary evidence and independent reconciliation justify acting early. Keep the old forecast open until a comparable dated observation settles it.

For example, a high software renewal rate could coexist with cuts in purchased seats. Look for expansion into a second paid department, spending after concessions and whether the buyer can obtain a substitute in an existing bundle. Specify how these observations would change the forecast. A missing observation stays unknown. Distinguish business conviction from confidence in the price.

- Each rated case has a timing view, a leading indicator to seek, a counterargument and the original dated test. Use the issuer links and original review to distinguish the operating forecast from the later timing judgment. An analyst can revisit an old call without claiming the old forecast succeeded.
- At a usable dated price, compare the return to the lower estimate with the return if the price rose 10% before entry. Both use the original exit date. The price rise is an illustration, with no assigned probability. This comparison excludes dividends, taxes and cash interest during the delay. Keep the separate one-year 3.75% USD cash comparison in the valuation.
- A stress case tests being wrong. Use the issuer’s explicit bear inputs when available, otherwise reduce the forecast by 15% and the multiple by 20%, keep net claims fixed and floor equity at zero. The result can exceed the other model’s estimate or the market price. It cannot bound the loss. Withhold timing arithmetic for a missing range.
- In outlooks.json, entry.cases is keyed by rated ticker. Keep view, signal and breaks populated, with a dated read when a new factual observation matters. The screen flag leads with the early operating check. entry.priority lists selected Watches in research order and requires a whyNow judgment. Review that list when a call changes. A filter applies no new rating or target.

## Reading the daily edition

Use the [published JSON](https://johnson-lee-v0.github.io/thesis-scout/data.json) as follows.

- **decisions** is the current ticker map. It covers 547 issuers, including all 23 ETF discoveries. Use band for the displayed interval and target for the original named reference. Use the current call for decision, date, review alert, currency, price date, waiting condition and next test. Historical company documents can contain superseded decisions. The original 114 company records are retained for reproducible historical comparisons. The 23 prospects retain their fund origins even after full research.
- **models.json** holds 23 initial valuations and two newer reviews. The history includes earlier Nvidia and Hasbro Buys. The subsequent Watch decisions explicitly reopen their old tests. A dated replacement needs a full named case, an anonymous estimate, a negative recognition check and a separate reconciliation against the issuer evidence. Three recognition flags required fresh packets with wider bands and a different reviewer. Retain the issuer-level rationale, downside, financial basis, price provenance, operating prediction and conditions. A failed-deal sensitivity for ZS is never a pending-deal price target.
- **impacts** records a manually checked event group once. It separates event and publication dates, first observation if available, source, Pulse interpretation, review date and independent judgment. New raw feed entries remain unassessed until reviewed. Record the period and units of the original test, the result and what is still open. A new market quote can activate research but cannot change the decision. A same-day result is never credited as a forecast.
- **indexScan** powers the [S&P 500 screen](https://johnson-lee-v0.github.io/thesis-scout/#sp500). The December 21, 2026 holdings baseline groups 503 share classes by 500 SEC identifiers. Ninety issuers overlap company coverage. The other 410 have first investment screens. The notebook contains the opposing case, financial statements and method comparison. SPY and IVV serve as public index proxies, reconciled to the [December constituent change notice](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20261204-1485929/1485929_shuffle546-december2026.pdf#page=1). On roster drift, check the announcement, effective date, surviving listing and share class before replacing the snapshot.
- **Filing coverage** updates separately from the curated financial snapshot. [indexscan.py](indexscan.py) follows recent SEC master indexes and checks the IVV roster. A failure retains dated records and reports status. CY2026Q3 and CY2025Q3 SEC frames supply comparable reported quarters for 426 issuers and matched sales for 370. Missing facts stay missing. Refresh both periods together after checking tags, durations, split bases and one-time items. Fund marks used for the new models are dated observations, never a live US feed. The private Alpaca viewer also requests the US index roster. Its prices stay in memory.

## Reading an index decision

Companies opens with expandable case cards. Only the S&P 500 screen uses the compact list of rows. [Recent research](https://johnson-lee-v0.github.io/thesis-scout/#research) filters Companies to show direct coverage and separately labeled Scout comparisons. The December 23 readings supply individual notes on 48 names. Four attach to existing cases and 44 add research cards without a price or investment decision. These appear in All and New companies. Buy, Watch and Skip count only reviewed issuers. Search by ticker, company, topic or author. Sources retains the bibliography and Method explains the workflow.

The [company cards](https://johnson-lee-v0.github.io/thesis-scout/#brief) and [index table](https://johnson-lee-v0.github.io/thesis-scout/#sp500) load every matching issuer. The December 23 pass adds one operating view and an independent skeptical check per index issuer. These are hypotheses for the next 12–24 months. Research depth varies. [Deckers](https://johnson-lee-v0.github.io/thesis-scout/#review-DECK), [Expedia](https://johnson-lee-v0.github.io/thesis-scout/#review-EXPE) and [CVS](https://johnson-lee-v0.github.io/thesis-scout/#review-CVS) have additional issuer-specific adjustments. The other additions use systematic first reviews. A screen alone cannot promote an issuer to Buy.

- **Buy** requires a reconciled case. **Watch** identifies the price risk, business risk or valuation gap that still outweighs the advantage of acting early. **Skip** identifies a risk or valuation gap that makes the case unattractive. Open questions sit beside the decision. A blank range has a written explanation.
- **The 12-month range** runs between the named forecast and an independently derived valuation. Keep the original review date and comparison date separate. Either method can produce the lower endpoint. The spread measures disagreement. Stress and upside cases are separate sensitivities. Cash at 3.75% is a USD comparison excluding taxes and distributions.
- **A review alert** asks for another look. New index screens divide the named estimate by 1.20. The 20% upside convention sets no required investment return. Older calls retain dated conditions. A new price cannot close a prior operating test.

### Evidence and repeatability

1. **Reconstruct the statements.** Use SEC Companyfacts, the original 10-K, 10-Q and subsequent 8-K filings. Keep currencies, period ends, filing dates and accessions. The ten coverage files hold up to five fiscal years and the latest trailing or explicitly marked interim period. Financial row fields are period end, accession, revenue, operating profit, net income, cash from operations, fixed investment, stock pay, dividends, book, debt, cash and estimated ROIC. Amounts are USD millions except percentage ROIC. Use comparable tags for the annual plus current interim less prior interim bridge. Recheck continuing operations, preferred and minority claims, split basis and post-transaction diluted shares.
2. **Value the issuer.** [desk.py](desk.py) uses business group assumptions, issuer trends and eligible same-metric peer and historical medians. Only positive ratios count. A sample below three observations gets no weight. Check business assumptions against the financials. Report investment and the cost of future growth. Separate multiple changes from operating changes. Fiscal endpoints and daily observations need separate samples.
3. **Run the blind pass.** A separate reviewer receives randomized packets of rounded ratios with names, prices and calls removed. Require an explicit recognition disclosure. Discard and repack any recognized issuer. The 513 new calculations use [independent.py](independent.py) and the retained results in the coverage files. [ratios.json](ratios.json) maps inputs back to issuers **after** review for reproducibility. Never show that mapping to the blind analyst. Five packets hold the supplied forecast fixed to isolate the multiple. A formula cannot verify reviewer independence. The 25 other named cases retain their earlier blind work.
4. **Reconcile.** Check the original filing, consider contradicting evidence and compare methods on one share and claims basis. Withhold a band for an unsupported denominator, a material unmatched event or a thin blind packet. Flag any remaining gap. Dated fund observations give context. A fresh price decision requires independent close and corporate action verification.
5. **Revisit.** Treat [the related company cases](https://johnson-lee-v0.github.io/thesis-scout/#research) as public leads. The workflow adapts [Slava’s questions](https://x.com/slava_invests/status/2135276401179890036) to issuer filings, the operating thesis, guidance, reverse valuation, a skeptical challenge, exposure overlap and a written test. Five annual Q2 forecasts for Q3 revenue have matched results for TSM, META and NVDA. Extend this one issuer at a time, recording changed explanations, use of capital and missing releases. Missing observations establish no management score. Industry counts cover the public universe only.
6. **Refresh deliberately.** News, filing dates and the fund roster refresh twice daily when sources are available. Financials, projections, decisions and blind inputs require editorial review. Preserve older decisions and record how the original test turned out. Treat new index entrants and names in shared research as leads until assessed. [indexqueries.json](indexqueries.json) supplies approved phrases for the 410 additions. A four-minute news budget and a stop on rate limits protect against prolonged outages. The source log reports missed searches.

## What runs automatically

GitHub Actions checks the public sources in monitor.py at 6 AM and 8 PM every day in Toronto (America/Toronto, including daylight saving time), on a push to main or by manual dispatch. Each edition includes a link to its run, source health, publication times and first sightings. A publication can be delayed. Check the date on the site.

Public research feeds, issuer releases, selected Pulse AI Market links, news searches and central bank announcements are checked without sign-in. Pulse entries must match their recorded reading review and lead to an approved publisher. Where available the dated Pulse interpretation appears beside the publisher link. Scout company reviews have their own sources and dates. Tantalus Systems and Radisson Mining use their company-specific TMX Newsfile feeds. Each channel must match the issuer. Search matches are leads. A company mention can be ambiguous. The source log distinguishes a failed check from a successful check with zero matching stories.

Searches cover all tickers in batches. The job retains up to 30 days of headlines and the latest 30 check summaries. Each check accepts up to 100 items per ordinary feed and limits company searches to three matches per name. A completed query does not guarantee relevant results. The source log distinguishes partial checks and missed names. Retained headlines can survive an outage. The first run starts a new record. Later runs require the last published edition to preserve history. A failed build leaves the last good site in place.

## How to read a company

The [company list](https://johnson-lee-v0.github.io/thesis-scout/) leads with the business question, why it matters to an investor, and the confidence and timeframe of the operating view. Open a case to follow the customer's decision, the company's advantage, cash generation, the valuation, an opposing view and the next test. The stock target covers 12 months from review. A business prediction can cover up to five years.

For example, [Nvidia](https://johnson-lee-v0.github.io/thesis-scout/#review-NVDA) asks whether cloud operators that design chips will keep ordering from an outside supplier. [Hasbro](https://johnson-lee-v0.github.io/thesis-scout/#review-HAS) connects repeat purchases to a cash margin after software spending and one-time refunds. [Vistra](https://johnson-lee-v0.github.io/thesis-scout/#review-VST) shows how a signed sale can displace existing sales. A case flagged for review keeps its original decision and target visible until a complete reassessment.

**Compare prices** compares price returns at both endpoints. In a Buy, **Test the assumptions** changes one comparison at a time. The original case uses the published forecast and exit multiple. The same-multiple calculation holds the observed valuation ratio constant. The downside changes the operating result and the valuation. These are sensitivities with no assigned probabilities. Review the price date before using them. **Signals** separates new headlines from assessed events. Use **Filters** for sorting, business types, relative discounts and news since review.

The [five illustrations by Market Circus](https://x.com/marketcircushq/status/2134886197755588973) informed the format. Scout uses the six Peter Lynch categories as questions about the business. A category is an editorial judgment, independent of the investment rating. A tenfold return in five years would require about 58.5% annual compounding before distributions. That illustrates how demanding such a result would be. It is neither a forecast nor a screening threshold.

| Business type | What to investigate | What puts the case at risk |
| --- | --- | --- |
| Slow grower | Recurring demand and maintenance costs | Cash no longer covers essential spending |
| Stalwart | Retention, pricing power and repeat use | Buyers reduce usage or switch at renewal |
| Fast grower | Remaining customers, new sites and repeat economics | New groups cost more to reach and spend less |
| Cyclical | Replacement demand, capacity and midcycle profit | Inventory rises while orders and prices soften |
| Turnaround | Customer recovery and financing runway | Funding runs out before the recovery pays for itself |
| Asset play | Ownership, realistic buyers and claims on proceeds | Delays, debt or dilution consume the value |

## What could surprise investors

The operating forecast starts with a result that has yet to be published. Keep already-announced orders, guidance and deployments in the evidence. Show who pays next, which cost or cash receipt can change and how much it matters. Give a time window, confidence, the strongest rival explanation and a result that would overturn the call. Use public evidence only. Never seek confidential information.

A useful comparison can be the last reported rate, the midpoint of guidance, observed comparable behaviour or a defensible consensus estimate dated before the forecast. Name that comparison. A valuation hurdle is conditional on the assumed exit multiple. A hurdle alone cannot establish consensus or demonstrate mispricing.

- [Nvidia](https://johnson-lee-v0.github.io/thesis-scout/#review-NVDA) compares receipts to new invoices, adjusts for a longer quarter and predicts a cash margin. The announced deployment supplies background.
- [Meta](https://johnson-lee-v0.github.io/thesis-scout/#review-META) tests a profit recovery and a separate cash shortfall. Reconcile capital spending, lease principal and one-time costs before comparing margins.
- [Deere](https://johnson-lee-v0.github.io/thesis-scout/#review-DE) tests whether an annual licence lets the busiest farmers use the system more while paying less per acre. We do not know the mix of contracts sold.

The 23 ETF discoveries now have separate issuer studies in [research.json](research.json) with observations, predictions, rival checks, unit economics and dated tests. The ETF and the initial forecast remain available as provenance. Read the new decision and valuation alongside that study. The other companies use [briefs.json](briefs.json) or an incremental operating hypothesis in [variants.json](variants.json), tied to their forecast horizon, confidence, sources and disproof. Neither a study nor a new forecast grants a rating.

## Why a target changed

[Earlier inputs](earlier.json) reconstruct the [first issuer model](https://github.com/johnson-lee-v0/thesis-scout/blob/e0e4a0a6bd/assumptions.json) and [earlier test](https://github.com/johnson-lee-v0/thesis-scout/blob/e0e4a0a6bd/reviews.json) before the [December 22 revision](https://github.com/johnson-lee-v0/thesis-scout/blob/b2c14f0c7a/assumptions.json). File timestamps establish the order of changes. They do not establish when information first became available to investors. Of the 114 continuing issuers, 62 targets and 34 decisions changed at identical review prices. Any earlier imported target without its calculation remains unexplained.

Before revising a decision, target, model or trigger, carry the outgoing price, dates, rating, target, trigger and model into earlier.json. Write a fresh testNote explaining whether a dated outcome met, challenged or left the old condition open. Explain any replacement of an entry test or change in risk tolerance. Record dates, units and sources. Only populate margin for a verified conversion from unchanged per-share sales to profit, cash or EBITDA. The builder checks the prior edition, the old calculation and the conversion. Additional evidence is required to mark a prior concern resolved. The original record remains in review history and Git.

## How to prepare a research update

1. **Act as the owner.** Give the business analyst an isolated brief with products, users and public operating evidence. Withhold share prices, valuation models, ratings and previous conclusions. Explain the problem, frequency of use, budget owner, switching costs and alternatives. Look for customer accounts, demonstrations, procurement records, reviews, competitor offers and observed payments. Separate anecdotes, pilots and waitlists from repeat paid use. For renewals, look at account retention, seats, usage, contract terms and spend separately.
2. **Write down the prediction.** Pick the period the decision needs, up to 60 months. Say what you expect, why, how confident you are and what would change your mind. Confidence applies to the operating forecast. Low means substantial reliance on inference, Medium means evidence for the mechanism with a material uncertainty, and High needs direct repeated observations. Confidence carries no implied probability. A negative or mixed view is valid.
3. **Challenge every issuer.** A separate agent gets the operating claim and supporting material without prices or ratings, including for Skips and ETF leads. Seek the strongest alternative explanation, customer substitute, relevant base rate or contrary observation. Check the entire ticker roster. Record a weak link or an unresolved question even when there is no credible reason to disagree. A challenge is a hypothesis unless verified. Reconcile changes against sources before publishing.
4. **Test economics.** Identify how much demand is genuinely new, who keeps the revenue and what capital, inventory, debt or extra shares are needed. Translate the outcome into profit and cash per share. For [Uber in London](https://johnson-lee-v0.github.io/thesis-scout/#review-UBER), one percentage point of trip share is a scale calculation. It does not predict adoption. Distinguish paid rides from replaced trips. Isolate the cash impact from the change in what investors pay for it.
5. **Value, then compare.** Use a business-appropriate measure and explain the exit multiple. PEG can help when comparable earnings growth is positive and sustainable. A checklist, PEG cutoff or assumed portfolio weight never sets a rating. Reconcile a full named valuation with a separate anonymous valuation, a recognition check and independent primary evidence before a new rating or target. A business challenger cannot substitute for the blind valuation. Preserve the existing dated decision when this work is incomplete.
6. **Revisit the claim.** Decide if acting before confirmation is justified, what advantage waiting could forfeit and what loss an early mistake could cause. Never use a pending report alone as the reason for Watch. Compare dated evidence with the original prediction using consistent periods and units. Check sooner when a catalyst arrives and at the end of the stated window. Identify costs of buying more, reasons to wait, and conditions for exit. Missing disclosure leaves the test unresolved. Keep the operating outcome separate from the subsequent return.

## Publishing contract

Each Buy needs a dated, sourced argument. The original records use [briefs.json](briefs.json). Fund discoveries use [research.json](research.json) with [models.json](models.json). Other selected decisions can have one too. Keep the original rating and target in the review record. A brief must agree on symbol, decision, review date and price target, with a separate explanation when a valuation needs revisiting. Before writing, check for evidence already available when the forecast was made, including any dated Pulse interpretation. A signed contract cannot count as a later prediction.

1. Write a specific investment question and a direct answer. Explain why a customer chooses this product, what a competitor offers, who keeps the revenue and what drives profit per share. Use real purchase or usage evidence. Identify any missing proof.
2. Show what is incremental. Convert the claim into a unit sensitivity or hurdle and connect it to the company total. Compare the same periods, units and cash definitions. Quantify the effect of a lower multiple and explain why the risk is worth taking at the reviewed price.
3. Record the strongest objection, the next dated observation, a condition that would overturn the view and the consequence for the recommendation. Each step in the file has a title, body and one-based references to dated sources. The publisher checks the references, distinct steps and downside arithmetic. Editorial review still has to verify the claims and challenge the conclusion.
4. For a cash-flow normalization, reconcile trailing sales and cash from operations, less equipment, software and cash refunds on the same period in millions. The case uses the comparable margin against trailing sales per share. The history table keeps the original figures to make the difference inspectable. Published price returns use the displayed close and exclude dividends.

Maintain one record per original thematic issuer in [forecasts.json](forecasts.json), including ETF discoveries. Each entry contains `asOf` (Toronto research date), `category`, `months` (integer 1–60), `confidence`, `prediction`, `why`, `challenge`, `disproof` and dated `sources` with a label and HTTPS URL. Use the optional `basis` for a specific observation and what it can establish. Sources support the business context. Forecasts and challenges are Scout’s interpretation. The displayed end month follows the research date, never the latest quote. Record a fresh date only on an actual reassessment. [Version history](https://github.com/johnson-lee-v0/thesis-scout/commits/main/forecasts.json) preserves prior forecasts.

The daily build validates roster coverage, allowed fields, sources, dates and horizons. It cannot verify an analyst’s independence or replace editorial judgment. The initial business forecasts were added separately to existing investment reviews. Their publication does not retroactively establish that earlier ratings used this method. A new forecast alone changes no target or rating.

Keep the three underlying points in theses.json dated to the review or research lead. Include both multiple arguments for each reviewed stock. Add a sourced event assessment to studies.json using the exact lead ID and assessment date in cases.json. Retain the original evidence and assumptions. Source checks never promote an unverified headline to evidence.

## How to read the numbers

US public cards use frozen review snapshots with the original dates, including any older price embedded in that review. A historical quote never triggers a fresh price alert. A price change is separate from a change in a forecast. Taiwan uses [TWSE](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL) and Canadian listings link to TMX. The public build does not read credentials or fetch US prices from a third-party repository.

## Personal Alpaca view

Run from a current checkout with Python 3.11 or later. Supply APCA_API_KEY_ID and APCA_API_SECRET_KEY to the process using your own environment manager. Never put values in the repository, browser, URLs, screenshots or messages. The command defaults to the paper API catalogue. Add `--live` only for credentials issued for the live catalogue. Both modes make read-only market and instrument requests. They never access balances, positions or orders.

```sh
python3 -B personal.py
```

The command opens a private in-memory view on the same machine. Stop with Ctrl+C. Run it again for a new snapshot. The app reads the published research, checks it against the checkout, then uses the [Alpaca SIP daily bars API](https://docs.alpaca.markets/us/reference/stockbars) for the last completed US session after a 30-minute buffer. The calendar covers early closes. Listing status, exchange, tradability, [corporate actions](https://docs.alpaca.markets/us/reference/corporateactions-1), date, currency, volume and bar consistency are checked before use. Corporate action reporting can lag. Confirm the issuer’s official terms and rebase the affected review before using a changed listing. A missing, blocked or questionable bar cannot trigger a fresh alert. No substitute feed or IEX-only trade replaces a SIP close.

The public edition never includes these personal results. [Alpaca restricts redistribution](https://alpaca.markets/support/redistribute-alpaca-api). If a user has no market data access the hosted research remains readable. A local refresh recalculates multiples, comparisons and alert eligibility while retaining the original dated decisions and review history.

## Valuation comparisons

P/E uses earnings per share, with the supporting method shown beside the financial inputs. P/S and P/B scale with the price. EV/EBITDA holds net debt and other claims constant and needs EBITDA per share to update. Where no comparable trailing denominator exists, both prices use the same forecast. A change within 5% is stable. Larger moves are expansion or contraction.

The return comparison subtracts 3.75% from USD target price upside, before dividends. It informs judgment and cannot veto a rating. A separate filter highlights discounts of at least 15% to both historical and peer medians. Historical and peer standard deviations use separate samples. The history chart identifies sparse observations and the peer calculation excludes the subject. Estimates, rating changes, challenge findings and price alerts are reconciled in checks.json. Price alerts prompt a fresh review when crossed.

P/FCF uses trailing free cash flow. Earnings, cash flow, enterprise value and sales forecasts each require a documented exit thesis.

Watch records the unresolved price or business risk, or both. Separate a missing valuation input from an operating forecast that can be scored later. Index screens flag price above the lower estimate, never just because the mark exceeds the review alert. Preserve explicit issuer price conditions. Maintain the reason and specific missing test in watch.json alongside each review. When the displayed close exceeds the research target, an evidence-only Watch is displayed under both conditions. A price alert requests a new review. It never changes a decision automatically.

The [Signals page](https://johnson-lee-v0.github.io/thesis-scout/#signals) separates candidate headlines from reviewed thesis checks. Record the prior test, report, independent evidence, mechanism, open question and dated assessment in cases.json. Append checks with distinct report IDs. Preserve earlier dates and decisions even after the rolling feed drops the item. A same-day comparison cannot establish the sequence of a forecast and an event. Check corporate actions before retaining an active listing. Remove acquired issuers from coverage, preserve the closing evidence and route ongoing coverage to the surviving company.

The navigation tree in themes.json covers every detailed theme. Each level combines companies and news across its children. Each company appears once per view even when it belongs to multiple subthemes. The ETF filter preserves discovery provenance. The AI framework follows [Jensen Huang’s five layers](https://blogs.nvidia.com/blog/ai-5-layer-cake/).

## How a call changes

A separate research review records the original idea, company evidence, valuation assumptions, blind check and its recognition status, risks and conditions for a new decision. A new headline alone cannot change an estimate. The original reviews live in reviews.json. The current decisions also incorporate models.json. A dated update keeps the earlier call, target, reviewer and source links in the company timeline. Git history preserves the full rationale. Each thematic ticker needs memberships, search terms and a peer assessment in themes.json, sourced financial data and dates in fundamentals.json, and the chosen denominator, exit and explanation in assumptions.json. Withhold an unsupported estimate. Confirm the target reconciles to the forecast times its multiple, less net debt per share for enterprise value. Historical studies sometimes restricted the available ratings. New reviews can record Buy, Watch or Skip.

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
