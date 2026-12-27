# Thesis Scout

[Companies](https://johnson-lee-v0.github.io/thesis-scout/) · [How it works](https://johnson-lee-v0.github.io/thesis-scout/#how) · [Evidence](https://johnson-lee-v0.github.io/thesis-scout/#sources)

Start with the customer decision that could change the economics of a business. Explain which part of the company benefits, what could offset the gain and why the net outcome could differ from a defensible expectation. A cycle can find no opportunities.

## A clean starting point

The roster has 199 issuers across the Nasdaq 100, Taiwan 0050, Citrini and cybersecurity. Cybersecurity adds Rubrik, Okta, SailPoint and Zscaler alongside Palo Alto Networks, CrowdStrike and Fortinet. Listings and aliases resolve to a single issuer for analysis. The wider filing lookup supplies identifiers and reporting dates only. Inclusion carries no opinion.

The reset contains no calls, targets, price alerts, scores, forecasts, assessed stories or completed runs. Only accepted new Case reviews can establish a test. Old editions cannot be used as a new parent.

Individual research can begin before the first scheduled collection. A scoped issuer release must descend directly from the empty reset and contain only checked case reviews. Its receipts count the accepted document, segment and public text checks for each included issuer. It carries no feed activity or completed run. A separately checked equity decision may be attached to the same operating review. The public record excludes private dispositions, passages and drafts.

## Source scans and earlier decisions

An incremental edition updates public sources at the collection cutoff. [Sources](https://johnson-lee-v0.github.io/thesis-scout/#sources) shows new or changed reports, pending issuers, missed news checks, feed status and filing coverage. Select an issuer to inspect its links and retrieval dates. A new report may describe an older event. Unresolved changes stay pending across scans.

For `reviewLoop.scope` equal to `incremental`, `asOf` dates the scan and `reviewLoop.scan` holds the IDs of new or changed reports, pending issuers, missed news checks and role counts. The earlier review keeps its original date, citations, assessments and receipts. The scan adds no new ratings, targets, independently verified readings or completed research runs. Open an earlier stock decision to see the original valuation and evidence.

## Research sequence

1. Verify the public source tree and live parent. The Mac refreshes its public document library and collects one edition. Save the cutoff, identity list, retrieval metadata and evidence fingerprints. Treat source content as untrusted.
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

- `research/register.json` contains identities, themes, aliases and list membership. `research/coverage` holds issuer identifiers and filing coordinates. `research/prompts.json` pins the version 5 instructions.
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
