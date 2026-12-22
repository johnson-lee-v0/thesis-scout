# Thesis Scout

[Daily brief](https://johnson-lee-v0.github.io/thesis-scout/) ·
[How it works](https://johnson-lee-v0.github.io/thesis-scout/#how) ·
[Check runs](https://github.com/johnson-lee-v0/thesis-scout/actions)

A public research notebook. Prices are dated reference closes. Investment calls and estimates are research opinions as of each review. They can be wrong. This site has no account or trading integration.

## What runs automatically

GitHub Actions checks the public sources in monitor.py at 22:37 UTC every day, on a push to main or by manual dispatch. Each edition includes a link to its run, source health, publication times and first sightings. A publication can be delayed. Check the date on the site.

Public research feeds, issuer releases, selected Pulse AI Market links, news searches and central bank announcements are checked without sign-in. Pulse entries must match their recorded reading review and lead to an approved publisher. Where available the dated Pulse interpretation appears beside the publisher link. Scout company reviews have their own sources and dates. Tantalus Systems and Radisson Mining use their company-specific TMX Newsfile feeds. Each channel must match the issuer. Search matches are leads. A company mention can be ambiguous. The source log distinguishes a failed check from a successful check with zero matching stories.

The job retains up to 30 days of headlines, capped at 100 per source and three news search hits per company, plus the latest 30 check summaries. Retained headlines can survive an outage. The first run starts a new record. Later runs require the last published edition to preserve history. A failed build leaves the last good site in place.

## How a call changes

A separate research review records the original idea, company evidence, valuation assumptions, blind check where available, risks and conditions for a new decision. A new headline alone cannot change an estimate. The public input is reviews.json. A dated update keeps the earlier call, target, reviewer and source links in the company timeline. Git history preserves the full rationale. Adding a company also requires reviewing name matches and news coverage in monitor.py.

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
