# CAIDP Media Monitoring Tracker — Build Log

**Reporting date:** December 2, 2026  
**Status:** Tracker v1 completed; results provisional

## 1. Tracker implementation
Built a Python-based media monitoring workflow comparing CAIDP against five proposed peer organizations. The tracker retrieves article records, categorizes outlets, supports AI-assisted media-role classification, and generates reporting tables for Google Sheets.

## 2. Initial results
- 240 records processed
- 192 records successfully classified
- 48 records unresolved
- 138 provisionally eligible earned-media mentions
- Three dashboard datasets generated: share of voice, outlet mix, and media role / direct-quote analysis

## 3. Validation
Ten articles were reviewed manually. Agreement on comparable labels was 5/6 for media role, 7/7 for direct quotations, and 6/7 for coverage type.

## 4. Known limitations
- GDELT requests were rate-limited during the initial run.
- Six legacy CAIDP records in the provisional eligible count require relevance verification.
- Outlet classification remains incomplete.
- Some publisher article text is inaccessible to automated retrieval.
- Results should not be interpreted as comprehensive media coverage.

## 5. Monthly maintenance
1. Refresh the latest 30 days of coverage.
2. Resolve publisher URLs and classify new articles.
3. Review uncertain classifications, duplicates, and outlet categories.
4. Regenerate the reporting CSVs and update Google Sheets.
5. Record collection dates, unresolved records, and methodology changes.

## 6. Next improvements
- Complete the high-frequency outlet lookup.
- Improve article retrieval reliability.
- Make the rolling 30-day reporting filter explicit.
- Reduce manual Google News URL-decoding work.
- Confirm the peer organization set with CAIDP.

## 7. Tracker v2 update (December 3, 2026)
- `tracker.py` now reads the organizations and search terms from `organizations.csv` instead of the code. Organization names match `classify.py` and `summarize.py`.
- Added `--days 90` backfill (split into 30-day windows) and `--orgs` to run only some organizations. The pause between GDELT searches is now 20 seconds.
- `classify.py` now rechecks the 30-day window for stories labeled in earlier runs, so last month's stories drop out of the charts.
- README rewritten for CAIDP staff, with the full monthly workflow, troubleshooting and OpenAI costs.
- Combined the December 2 run (240 stories) with the 90-day backfill (492 stories, 99 of them from GDELT). After removing duplicates, `mentions.csv` has 591 stories. The 351 new stories still need `python3 classify.py --all` before the charts include them.
