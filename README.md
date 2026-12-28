# Thesis Scout

[Companies](https://johnson-lee-v0.github.io/thesis-scout/) · [News](https://johnson-lee-v0.github.io/thesis-scout/#news) · [Sources](https://johnson-lee-v0.github.io/thesis-scout/#sources) · [How it works](https://johnson-lee-v0.github.io/thesis-scout/#how)

Start with the customer decision that could change the economics of a business. Explain which part of the company benefits, what could offset the gain and why the net outcome could differ from a defensible expectation. A cycle can find no opportunities.

## What Scout follows

Open a published company review for a TradingView quote on a verified listing. The quote may be delayed. The symbol link works even when the embedded display is blocked. Scout never reads this widget into a calculation. A dated 12-month target is a Scout model estimate.

The operating, net and operating cash flow margins divide the corresponding trailing statement amounts by revenue from the same period. For a market multiple, reported financial inputs must come from SEC filings and market prices require independent verification. Missing debt stays unknown. EV/EBITDA requires a complete enterprise value calculation and positive, comparable EBITDA.

Each published company with supported [SEC Company Facts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) has a statement table. Open a figure's source section to check the filing date, accession, period and component amounts. Trailing flows use a full year or the last annual figure plus year to date less the comparable period a year earlier. Missing figures remain blank. A new filing does not change the date or conclusions of an earlier investment review.

Sources also reports the last successful [Kadoa](https://github.com/kadoa-org/congress-trading-monitor) archive check and the number of House and Senate files held for quality review. The counts describe coverage. They provide no evidence of a specific trade.

The checked snapshot carries these dated display fields separately from the research record. The offline build validates them and binds them to the matching edition in the web application. Individual disclosure records, private watchlists and restricted price histories stay outside the release.

The user selects companies and private research topics. Published cases retain their original decision and valuation dates. News cannot add a company, start a new theme or change a rating. Only the Mac sees private requests.

Companies lists the previous decision, 12-month price range, date for reassessing the stock and the state of the last news check. Open a case for its operating test and the evidence that could change the decision. Use the source log to distinguish a missed search from a completed search with no matching results.

The scheduled news reader checks six RSS feeds directly. CNBC Earnings, CNBC Business, CNBC Tech, Bloomberg Markets, TechCrunch and SecurityWeek each serve all reviewed names. This path makes zero Google News requests. The older search logic remains available for regression tests. An access denial or rate limit stops requests to the affected host for that run. Other publishers continue. Transient transport failures get one bounded retry.

News & filings shows publisher links with Scout topic labels. The reader checks the channel, article host, date and name match and excludes stock picks, promotions and investor solicitations. A checked feed supplied usable items within seven days. A check cannot establish that every company was covered. Sector outlooks can provide context for existing cybersecurity reviews. Headlines are leads. Reviewers must confirm claims in original documents.

The filings tab links directly to dated annual and quarterly documents cited by the reviewed companies’ analysts. Dates refer to the documents. Central bank and specialist feeds appear separately as background. Unverified Google redirects in earlier editions stay in the archive and are excluded from the displayed news and counts.

An individual case requires independent checks of the documents, segment economics and proposed assessment. A separately verified equity decision may be attached to it. The public record excludes private dispositions, passages and drafts.

## Source scans and earlier decisions

An incremental edition updates public sources at the collection cutoff. News separates new or changed reports from earlier reports. Sources shows pending cases, missed news checks, feed status and filing dates. Select a case to inspect its links and retrieval dates. A report can describe an older event, and even a successful scan can miss news. Unresolved changes stay pending across scans.

For `reviewLoop.scope` equal to `incremental`, `asOf` dates the scan and `reviewLoop.scan` holds the IDs of new or changed reports, pending issuers, missed news checks and role counts. The earlier review keeps its original date, citations, assessments and receipts. The scan adds no new ratings, targets, independently verified readings or completed research runs. Open an earlier stock decision to see the original valuation and evidence.

## Research sequence

1. Verify the public source tree and live parent. The Mac refreshes its public document library and collects one edition. Save the cutoff, verified issuer identities, retrieval metadata and evidence fingerprints. Treat source content as untrusted.
2. Check an annual report, two consecutive quarterly reports, a presentation, capital allocation, a competitor and a customer. Attempt both quarterly Q&As and retry omissions. Only verified live exchanges support claims about an answer. A missing call alone does not block other evidence. The independent reader verdict binds the checks to a specific packet.
3. Analyst and challenger each map the businesses independently. Each map contains scope, offsets and distinct names, buyers, operating drivers, evidence slots, implications and falsifiers. The challenger gets an isolated operating direction. The analyst cannot supply the challenger’s map. Forecast behavior before opening financial comparisons.
4. Reconcile products, territories and legal segments using the latest comparable filing. Match every name on both maps exactly once. Several products may share a single disclosed amount. Use one additive metric, common accounting basis, unit and fiscal period. Sum signed contributions and documented consolidation adjustments using decimal arithmetic. Reconcile to an independently cited consolidated amount. Reject unexplained differences, double counting and invented allocations.
5. Model volume net of displaced business, retained contribution and further investment. Compare a dated prior promise and result on like terms. State the incremental driver, strongest rival explanation, downside and a dated observable test. Guidance, price-implied assumptions, historical experience and consensus are distinct baselines.
6. A separate verifier reopens the sources, checks the segment perimeter, the operating case and the proposed public conclusion. Price checks cannot clear a business test. Both operating outcomes, Pass and Pursue, proceed to independent valuation. A rejected growth thesis can still leave an attractive security. Missing evidence remains pending. The first Case review requires two distinct original sources and gets no predictive credit for earlier events.
7. The Mac audit binds both maps and the final reconciliation to the generation and cutoff. Release only the approved assessment fields and public evidence coordinates. The next cycle preserves open work and revisits the dated original test. New ratings and targets require a separately authorized named valuation, anonymous estimate with recognition check and independent reconciliation.

The deployed website has seven interactive stages. Inspect an issuer to distinguish available links, retrieved documents, cited evidence, review status and assessment dates. A missing receipt means no certified reading. Configured model and role settings are separate from the receipts for actual checks.

## How the stock decision works

The operating case is fixed first. The Mac verifies the instrument, any merger or split, the last completed trading session and comparable reported periods. An isolated valuation worker receives only numeric observations scaled to an opening equity value of one. A separate recognition check runs after the estimate is locked. Recognized cases are excluded.

The named analyst receives the operating evidence and financial statements without the anonymous estimate. Two business-appropriate methods produce a 12-month range. The calculation separates normalized earnings or cash, dilution, reinvestment and any net claims from the exit multiple. An independent reviewer checks both approaches against original sources and reconciles material differences, including any directional conflict or valuation gap of at least 15%. A negative operating view can still lead to Buy. A strong product can still lead to Skip.

Companies displays the decision, risk, alternative explanation, next test and arithmetic. Withheld means a check remains open. The Mac retains licensed or unconfirmed prices and all worker records locally. The site accepts only the verified display fields. A dated decision is carried forward unchanged until an authorized reassessment. A new target requires new evidence and an explanation of the revised inputs. A routine refresh cannot overwrite a published call.

## Implementation

- `research/prompts.json` pins the research instructions. Earlier editions retain the data needed to reproduce their checks. Historical entries do not create new watches.
- `scout.py` defines the role schemas, source checks, isolated prompts, verification batches, segment receipt checks and release replay. The production research entry point is the Mac context workflow. A standalone collector cannot replace its audit.
- `engine/dossier.py` binds reader and verifier answers. `engine/evidence.py` validates the generation, new tests and review receipts. `engine/publish.py` builds a clean seed or validates its descendants.
- `snapshot.json`, `reports.json` and `review_log.json` are the three derived inputs. Public data is reproduced from the frozen edition. The Pages job performs no research. The local document database, source text, worker answers, audit files, opportunity calculations and private journal stay off the website.

## Offline release checks

Run in a clean checkout with an unused destination outside it.

```sh
python3 -B guard.py source .
python3 -B -m unittest discover -p 'test_*.py'
python3 -B scout.py stage "$OUTPUT"
python3 -B guard.py site "$OUTPUT"
```

Verify the parent and compare the reproduced data byte for byte with the checked edition. Reject an unexpected source revision, an unrecognized file or any conflicting deployment. A new assessment requires a fresh Mac research audit. Never publish agent packets or raw claims.
