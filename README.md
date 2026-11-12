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
