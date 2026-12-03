# CAIDPtracker

## What we're building

A media coverage tracker that automatically searches for news mentions of the Center for AI and Digital Policy (CAIDP), organizing and helping categorize the coverage.

## How it works

1. **Search.** Queries GDELT and Google News RSS for `"Center for AI and Digital Policy"` and for `CAIDP`, over the last 30 days.
2. **Tag outlets.** Looks up each outlet in `outlets.csv` and tags it Mainstream, Tech trade, Policy, or International. Any non-U.S. outlet counts as International. Outlets not on the list are marked **Unclassified** and listed in `unclassified_outlets.csv` for review.
3. **Flag possible false positives.** Results found only by the acronym, with no AI or policy words in the headline, are flagged in `needs_review`, since "CAIDP" can mean other things.
4. **Remove duplicates.** Merges the same story found by both sources (matching on URL, or headline plus outlet) and skips stories already saved from earlier runs.
5. **Save.** Appends new mentions to `mentions.csv`.

## Output columns (`mentions.csv`)

| Column | Meaning |
|---|---|
| date | Publication date (YYYY-MM-DD) |
| headline | Article headline |
| outlet | Outlet name |
| web_address | Outlet domain, e.g. `wired.com` |
| link | Link to the article |
| outlet_country | Country of the outlet |
| outlet_type | Mainstream / Tech trade / Policy / International / Unclassified |
| found_by | GDELT, Google News, or both |
| search_term | Full name, acronym, or both |
| needs_review | Why a row should be checked by a person |
| first_seen | Date the tracker first found the mention |

## Run it

```bash
pip install -r requirements.txt
python tracker.py            # last 30 days
python tracker.py --days 7   # last 7 days
python -m pytest             # run the tests
```

## Editing the outlet list

Open `outlets.csv` in Excel or Google Sheets and add a row for any outlet in `unclassified_outlets.csv`: name, domain (e.g. `nytimes.com`), type, and country. The next run picks it up.

## Data sources

Both sources are free and need no API key.
- **GDELT DOC 2.0 API**: global news monitoring, gives outlet country. Allows about one request every 5 seconds, so the tracker pauses between searches.
- **Google News RSS**: broader U.S. coverage, but links are Google redirects and it gives no country.

## Peer benchmarking and AI classification

The tracker compares CAIDP with five proposed peers:
- Electronic Privacy Information Center (EPIC)
- AI Now Institute
- Stanford Institute for Human-Centered AI (HAI)
- Future of Life Institute (FLI)
- Data & Society

The peer set is proposed and requires CAIDP approval.

### Classify articles

Set the `OPENAI_API_KEY` environment variable before running the classifier. Never commit API keys to GitHub.

```bash
python classify.py --validate
python classify.py --all

python summarize.py
This creates four reporting files:
- chart1_share_of_voice.csv
- chart2_outlet_mix.csv
- chart3_roles_quote_rate.csv
- audit_summary.csv

Import the three chart CSV files into Google Sheets to update the dashboard.

## December 2026 test run

- Total records: 240
- Successfully classified: 192
- Unknown: 48
- Provisional eligible earned-media mentions: 138
- Manual validation sample: 10 articles

Agreement on comparable manual labels:
- Media roles: 5/6
- Direct quotations: 7/7
- Coverage types: 6/7

These figures are provisional, not comprehensive media coverage totals.

## Known limitations

- GDELT was rate-limited during the December 2 run.
- Six legacy CAIDP records require manual relevance verification.
- Some publisher websites restrict automated article retrieval.
- Outlet classifications remain incomplete.
- The five peer organizations are proposed pending CAIDP approval.
- Historical baselines of 22, 93, and 323 mentions used different scopes and should not be combined.

## Monthly update workflow

1. Run python tracker.py --days 30 to retrieve recent articles.
2. Resolve Google News links, run python classify.py --all, and manually review uncertain classifications.
3. Run python summarize.py and import the updated CSV files into Google Sheets.
4. Document the reporting period, unresolved records, exclusions, and any methodological changes.

IMPORTANT: The tracker appends records across runs, so reporting must be restricted to the intended 30-day window. Current outputs require human quality checks before publication.
