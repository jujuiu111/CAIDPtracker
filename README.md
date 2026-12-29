# CAIDP Media Tracker

> **Dashboard:** [Looker Studio Dashboard]([url](https://datastudio.google.com/reporting/fd9e1c40-4573-4bf8-a4b8-63aaf152c3c9))
>
> **Owner at CAIDP:** [CAIDP staff member, to confirm]

The tracker finds news stories that mention CAIDP and five peer organizations, sorts each story by the kind of outlet that ran it, uses AI to label how each organization appears in the story, and produces three chart files for the dashboard. It runs once a month and takes about 45 minutes, start to finish.

---

## 1. What it tracks, and what it doesn't

Each month the tracker searches two free news sources, GDELT and Google News, for every organization listed in `organizations.csv`: CAIDP plus five proposed peers (EPIC, AI Now, Stanford HAI, FLI and Data & Society). The peer set still needs CAIDP's approval.

For each story it records the date, headline, outlet, link and outlet country, and tags the outlet as **Mainstream**, **Tech trade**, **Policy** or **International**, using the editable list in `outlets.csv`. It removes duplicates, so the same story found twice counts once (a story that names two organizations counts once for each). It also sets aside results about a different "CAIDP": Côte d'Ivoire's public-records commission uses the same acronym.

An AI model then reads each article and labels:

| Label | Options |
|---|---|
| **Role** | Expert source, Cited research, Advocate, Criticized, Other |
| **Direct quote** | Whether someone from the organization is quoted |
| **Coverage type** | Earned media, Staff-authored (op-eds), Owned media (the organization's own site), Excluded |

Only **earned media from the last 30 days** counts toward the dashboard.

It does **not** track social media, TV or radio, podcasts, or paywalled article text. It also can't read every site: some publishers block automated reading, and those stories are marked Unknown for a person to check.

---

## 2. One-time setup (first run only)

1. Install Python from [python.org/downloads](https://www.python.org/downloads/). On the first installer screen, tick **"Add Python to PATH"** (Windows only).
2. Download this folder from GitHub: green **Code** button → **Download ZIP**, then unzip it into your Downloads folder.
3. Open **Terminal** (Mac: press Cmd + Space and type "Terminal") and paste these two lines, one at a time:
   ```
   cd ~/Downloads/CAIDPtracker
   pip3 install -r requirements.txt
   ```
4. Get an **OpenAI API key** from [platform.openai.com/api-keys](https://platform.openai.com/api-keys), signed in with the CAIDP account (see section 6). Save it in a password manager.

*[Screenshot: Terminal after the install finishes]*

---

## 3. Run it every month (about 45 minutes)

| Step | What to do | Time |
|---|---|---|
| 1 | Open Terminal and go to the folder: `cd ~/Downloads/CAIDPtracker` | 1 min |
| 2 | Find new stories: `python3 tracker.py` (searches the last 30 days) | 15 min |
| 3 | Open `unclassified_outlets.csv`. For each outlet listed, add a row to `outlets.csv` (see section 4), then run step 2 again | 5 min |
| 4 | Open `excluded_mentions.csv` and skim it. These are results set aside as a different "CAIDP". Move anything wrongly excluded back into `mentions.csv` by hand | 3 min |
| 5 | Turn on the AI labels by pasting `read -s OPENAI_API_KEY`, pressing Enter, pasting your key (nothing will show as you paste), pressing Enter, then pasting `export OPENAI_API_KEY` | 1 min |
| 6 | Label the stories: `python3 classify.py --all`. Stories already labeled last month are skipped | 10 min |
| 7 | Open `classified_mentions.csv` and filter `llm_status` for **unknown**. Read the note in `llm_notes`. If it says the Google News link didn't resolve, paste the real article link into the `link` column of `mentions.csv` and run step 6 again. Check a few labeled rows by hand too | 10 min |
| 8 | Make the chart files: `python3 summarize.py` | 1 min |
| 9 | Import `chart1_share_of_voice.csv`, `chart2_outlet_mix.csv` and `chart3_roles_quote_rate.csv` into the matching tabs of the tracker Google Sheet: **File → Import → Upload → Replace current sheet**. The dashboard updates on its own | 5 min |
| 10 | Write down the reporting dates, anything left unresolved, and any changes you made, at the bottom of `CAIDP_build_log.md` | 3 min |

*[Screenshot: Terminal at the end of step 2, showing the count for each organization]*

*[Screenshot: the Google Sheet Import window with "Replace current sheet" selected]*

**What a normal run looks like:** in step 2, the tracker prints each organization and date window with a result count. It waits about 20 seconds between GDELT searches so GDELT doesn't block it. In step 6, it prints one line per story, like `12/240 CAIDP: classified / Earned media`.

**The charts only count the last 30 days.** `mentions.csv` keeps every story from every run. `classify.py` marks which stories fall in the 30 days before the day you run it, and `summarize.py` counts only those, so run steps 6 and 8 on the same day.

**Filling in history (backfill):** to search further back, run `python3 tracker.py --days 90`. The tracker splits this into three 30-day windows, because each search returns a limited number of results.

| Source | Dates it covers |
|---|---|
| GDELT | The full 90 days (it keeps about 3 months of articles) |
| Google News | Mostly the last few weeks; older windows come back thin |

The `found_by` column shows which source found each story.

---

## 4. Add or remove an organization, or tag a new outlet

These changes are made in a spreadsheet file. Open the file in Excel or Google Sheets, edit it, and save it as **CSV**.

### Add or remove a peer: `organizations.csv`

| organization | label | query |
|---|---|---|
| CAIDP | full name | "Center for AI and Digital Policy" |
| EPIC | full name | "Electronic Privacy Information Center" |

- **To add a peer,** add a row: the organization's name, a label (usually `full name`), and the search with the name in double quotes.
- **To remove a peer,** delete its rows.
- An organization can have more than one row (Stanford HAI has a full-name row and a short-name row). Its results are combined.
- **Search by full name, not acronym.** Short acronyms like EPIC or FLI match many unrelated stories. CAIDP is the only acronym searched, and the tracker filters its false positives.
- **Changing the peer set also needs a small code edit.** The organization names are listed in the `ORGS` line near the top of `classify.py` and `summarize.py`, and the names there must match `organizations.csv` exactly. Ask whoever maintains the code to update both lines.

To run only some organizations, for example to test a new peer: `python3 tracker.py --orgs EPIC`

### Tag a new outlet: `outlets.csv`

After each run, `unclassified_outlets.csv` lists outlets the tracker doesn't recognize. Add each one as a row in `outlets.csv`:

| outlet | domain | type | country | source |
|---|---|---|---|---|
| WION | wionews.com | International | India | Tracker run (Nov 12) |

- **domain:** the web address without `www.`, for example `nytimes.com`
- **type:** one of `Mainstream`, `Tech trade`, `Policy`, `International`
- **country:** where the outlet is based. Any outlet outside the U.S. is counted as International automatically.

The next run applies the new tags to old rows too.

---

## 5. When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| `GDELT busy (429), waiting…` | GDELT is limiting requests | Nothing. The tracker waits and retries. If it keeps failing, wait an hour, or try a different Wi-Fi network (campus networks hit this limit often) |
| `GDELT … failed` or `Google News … failed` | One source is down | The run continues with the other source. Run again later to fill the gap; duplicates are removed automatically |
| `OPENAI_API_KEY missing` | Step 5 was skipped, or Terminal was closed and reopened | Repeat step 5. The key has to be entered again in every new Terminal window |
| `API HTTP 401` | The API key is wrong or expired | Make a new key at platform.openai.com and repeat step 5 |
| `API HTTP 429` | The OpenAI account is out of credit or hit its limit | Add credit to the CAIDP OpenAI account, then run step 6 again. Finished stories are skipped |
| `fetch failed: 403` or `not enough accessible article text` in `llm_notes` | The publisher blocks automated reading | Open the link, read it, and fill in the role and coverage type by hand |
| `No module named …` | Setup step was missed | Run `pip3 install -r requirements.txt` |
| `No such file or directory` | Terminal is in the wrong folder | Run `cd ~/Downloads/CAIDPtracker` (or wherever you saved it) |
| `command not found: python3` | Python isn't installed | Repeat the one-time setup |
| A clearly wrong story appears | A new kind of false positive (for example, the journal *Big Data & Society* matching Data & Society) | Mark it in the Sheet, and send the headline to whoever maintains the code so a filter rule can be added |

### Fallback if the tracker stops working: Google Alerts

If the tracker can't be run for a month, set up free email alerts instead and log stories by hand:

1. Go to [google.com/alerts](https://www.google.com/alerts).
2. Paste `"Center for AI and Digital Policy"` into the search box.
3. Click **Show options** and set **How often: At most once a day**, **Sources: News**, **How many: All results**.
4. Click **Create Alert**, then repeat for each peer's full name.
5. Each week, copy new stories from the alert emails into the tracker Google Sheet: date, headline, outlet, link.

Alerts only show new stories from the day they're created, so they can't fill in past months.

---

## 6. Costs and accounts

| Item | Cost | Owner |
|---|---|---|
| GDELT and Google News | Free, no account needed | — |
| Google Sheet + dashboard | Free with a Google account | [CAIDP staff member, to confirm] |
| AI labels (OpenAI, `gpt-4.1-mini`) | About $1 a month or less (see below) | API key owner: [CAIDP staff member, to confirm] |

**AI cost estimate:** each story sends up to about 5,000 tokens of article text and instructions, and gets back a short answer. At gpt-4.1-mini's listed price ($0.40 per million input tokens, $1.60 per million output tokens), that is about $0.0025 per story, or roughly $0.60 for the 240 stories in the December test run. Later months cost less, because stories already labeled are skipped. Check current pricing at [openai.com/api/pricing](https://openai.com/api/pricing).

**API key:** the key should belong to a CAIDP account, not a student's, so the labels keep working after December. Store it in a password manager, never in this folder or on GitHub. Set a monthly spending limit of $5 in the OpenAI account settings as a safeguard.

---

## 7. December 2026 test run

| Measure | Result |
|---|---|
| Stories found | 240 |
| Labeled by AI | 192 |
| Unknown (site blocked or link didn't resolve) | 48 |
| Earned-media stories counted for the dashboard | 138 (provisional) |
| Hand-checked sample | 10 stories |
| AI agreement with hand labels | Role 5 of 6, direct quote 7 of 7, coverage type 6 of 7 |

These figures are provisional, not complete media coverage totals.

**Known limitations**

- GDELT was rate-limited during the December 2 run, so most stories came from Google News.
- Six older CAIDP records need a person to confirm they are relevant.
- Many outlets are still Unclassified in `outlets.csv`, which skews the outlet-mix chart.
- Some publisher websites block automated reading.
- The five peer organizations are proposed and need CAIDP's approval.
- Earlier baselines of 22, 93 and 323 mentions used different scopes and should not be combined with these results.

---

## Reference

### Files

| File | What it is | Edit it? |
|---|---|---|
| `tracker.py` | Finds stories | No |
| `classify.py` | Adds the AI labels | No |
| `summarize.py` | Makes the chart files | No |
| `organizations.csv` | Who to search for, and how | Yes |
| `outlets.csv` | Outlet types and countries | Yes |
| `mentions.csv` | All saved stories (created by the tracker) | Only to fix mistakes or paste real links |
| `classified_mentions.csv` | Stories with AI labels | Only to correct labels by hand |
| `chart1_share_of_voice.csv`, `chart2_outlet_mix.csv`, `chart3_roles_quote_rate.csv` | Dashboard data | No |
| `audit_summary.csv` | Counts of labeled, unknown and counted stories | No |
| `validation_sample.csv`, `validation_predictions.csv` | Hand-checked sample and AI answers for it | No |
| `excluded_mentions.csv` | Results about a different "CAIDP" | No |
| `unclassified_outlets.csv` | Outlets to add to `outlets.csv` | No |
| `CAIDP_build_log.md` | Notes from each run | Yes, add a line each month |

### Columns in `mentions.csv`

| Column | Meaning |
|---|---|
| organization | CAIDP or the peer the story mentions |
| date | Publication date (YYYY-MM-DD) |
| headline | Article headline |
| outlet / web_address | Outlet name and web address |
| link | Link to the article |
| outlet_country | Country of the outlet |
| outlet_type | Mainstream / Tech trade / Policy / International / Unclassified |
| found_by | GDELT, Google News, or both |
| search_term | Which search found it (full name, acronym, short name) |
| needs_review | Why a person should check this row |
| first_seen | Date the tracker first found the story |

`classified_mentions.csv` adds the AI columns: `llm_role`, `llm_direct_quote`, `llm_coverage_type`, `llm_relevant`, `llm_evidence_excerpt` (a sentence copied from the article), `llm_status`, `llm_notes`, `in_30_day_window` and `report_eligible`.

### For developers

```bash
python3 tracker.py --days 90            # backfill
python3 tracker.py --orgs CAIDP,EPIC    # some organizations only
python3 classify.py --validate          # check the AI against validation_sample.csv
python3 classify.py --all --limit 20    # label only the first 20 stories (testing)
python3 summarize.py                    # chart files
python3 -m pytest                       # run the tests (12)
```

The model can be changed with the `OPENAI_MODEL` environment variable (default `gpt-4.1-mini`).
