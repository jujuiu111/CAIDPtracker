# CAIDP Media Tracker

> **Dashboard:** [link to be added: Looker Studio dashboard]
>
> **How to read the dashboard:** [to be added once the dashboard is final]

The tracker finds news stories that mention CAIDP and five peer organizations, sorts each story by the kind of outlet that ran it, and saves everything to one spreadsheet file. It runs once a month and takes about 30 minutes, start to finish.

---

## 1. What it tracks, and what it doesn't

Each month the tracker searches two free news sources, GDELT and Google News, for every organization listed in `organizations.csv`: CAIDP plus five proposed peers (EPIC, AI Now Institute, Stanford HAI, Future of Life Institute and Data & Society). For each story it records the date, headline, outlet, link and outlet country, then tags the outlet as **Mainstream**, **Tech trade**, **Policy** or **International**, using the editable list in `outlets.csv`. It removes duplicates, so the same story found twice counts once (a story that names two organizations counts once for each). It also sets aside results about a different "CAIDP": Côte d'Ivoire's public-records commission uses the same acronym. It does **not** track social media, TV or radio, podcasts, paywalled article text, or whether coverage is positive or negative. It also only sees headlines and summaries, so an organization mentioned only deep inside an article can be missed.

---

## 2. Run it every month (about 30 minutes)

### One-time setup (first run only)

1. Install Python from [python.org/downloads](https://www.python.org/downloads/). On the first installer screen, tick **"Add Python to PATH"** (Windows only).
2. Download this folder from GitHub: green **Code** button → **Download ZIP**, then unzip it into your Downloads folder.
3. Open **Terminal** (Mac: press Cmd + Space and type "Terminal") and paste these two lines, one at a time:
   ```
   cd ~/Downloads/CAIDPtracker
   pip3 install -r requirements.txt
   ```

   *[Screenshot: Terminal after the install finishes]*

### Each month

| Step | What to do | Time |
|---|---|---|
| 1 | Open Terminal and go to the folder: `cd ~/Downloads/CAIDPtracker` | 1 min |
| 2 | Run the tracker: `python3 tracker.py` (searches the last 30 days) | 10 min |
| 3 | Open `unclassified_outlets.csv`. For each outlet listed, add a row to `outlets.csv` (see section 3), then run step 2 again | 5 min |
| 4 | Open `excluded_mentions.csv` and skim it. These are results set aside as a different "CAIDP". Move anything wrongly excluded back into `mentions.csv` by hand | 3 min |
| 5 | Open `mentions.csv` and check any rows with a note in the `needs_review` column | 5 min |
| 6 | Upload `mentions.csv` to the tracker Google Sheet: **File → Import → Upload → Replace current sheet**. The dashboard updates on its own | 3 min |
| 7 | Run role tagging on the new rows (see section 5) | 3 min |

*[Screenshot: Terminal at the end of a run, showing the count for each organization]*

*[Screenshot: the Google Sheet Import window with "Replace current sheet" selected]*

**What a normal run looks like:** the tracker prints each organization and date window with a result count, then a summary like `CAIDP 14`, `EPIC 62`. It pauses about 10 seconds between GDELT searches so GDELT doesn't block it, so a full run takes several minutes.

**The first 90 days (backfill):** to fill in history, run `python3 tracker.py --days 90`. The tracker splits this into three 30-day windows, because each search returns a limited number of results.

| Source | Dates it covers |
|---|---|
| GDELT | The full 90 days (it keeps about 3 months of articles) |
| Google News | Mostly the last few weeks; older windows come back thin |

So results more than about a month old come mostly from GDELT. The `found_by` column shows which source found each story.

---

## 3. Add or remove an organization, or tag a new outlet

All three changes are made in a spreadsheet file, with no code changes. Open the file in Excel or Google Sheets, edit it, and save it as **CSV**.

### Add or remove a peer: `organizations.csv`

| organization | label | query |
|---|---|---|
| CAIDP | full name | "Center for AI and Digital Policy" |
| EPIC | full name | "Electronic Privacy Information Center" |

- **To add a peer,** add a row: the organization's name, a label (usually `full name`), and the search with the name in double quotes.
- **To remove a peer,** delete its rows.
- An organization can have more than one row (Stanford HAI has a full-name row and a short-name row). Its results are combined.
- **Search by full name, not acronym.** Short acronyms like EPIC or FLI match many unrelated stories. CAIDP is the only acronym searched, and the tracker filters its false positives (see section 4).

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

## 4. When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| `GDELT busy (429), waiting…` | GDELT is limiting requests | Nothing. The tracker waits and retries. If it keeps failing, wait an hour, or try a different Wi-Fi network (campus networks hit this limit often) |
| `GDELT … failed` or `Google News … failed` | One source is down | The run continues with the other source. Run again later to fill the gap; duplicates are removed automatically |
| `No module named requests` | Setup step was missed | Run `pip3 install -r requirements.txt` |
| `No such file or directory` | Terminal is in the wrong folder | Run `cd ~/Downloads/CAIDPtracker` (or wherever you saved it) |
| `command not found: python3` | Python isn't installed | Repeat the one-time setup |
| A clearly wrong story about "CAIDP" appears | A new kind of false positive | Delete the row, and send the headline to whoever maintains the code so a filter rule can be added (the `EXCLUDE_PATTERNS` line in `tracker.py`) |

### Fallback if the tracker stops working: Google Alerts

If the tracker can't be run for a month, set up free email alerts instead and log stories by hand:

1. Go to [google.com/alerts](https://www.google.com/alerts).
2. Paste `"Center for AI and Digital Policy"` into the search box.
3. Click **Show options** and set **How often: At most once a day**, **Sources: News**, **How many: All results**.
4. Click **Create Alert**, then repeat for each peer's full name.
5. Each week, copy new stories from the alert emails into the tracker Google Sheet: date, headline, outlet, link.

Alerts only show new stories from the day they're created, so they can't fill in past months.

---

## 5. Costs and accounts

| Item | Cost | Owner |
|---|---|---|
| GDELT and Google News | Free, no account needed | — |
| Google Sheet + Looker Studio dashboard | Free with a Google account | [CAIDP staff member, to confirm] |
| Role tagging with an AI model (expert source / cited research / advocate / criticized) | Estimated under $1 a month (see below) | API key owner: [CAIDP staff member, to confirm] |

**Role tagging cost estimate:** each story takes about 1,500 tokens of input (roughly 1,100 words) and a few words of output. At Claude Haiku 4.5 pricing ($1 per million input tokens, $5 per million output tokens), that is about $0.002 per story, or under $1 a month for a few hundred stories across all six organizations. Check current pricing at [anthropic.com/pricing](https://www.anthropic.com/pricing).

**API key:** the key should belong to a CAIDP account, not a student's, so the tagging keeps working after December. Store it in a password manager, never in this folder or on GitHub.

*[Role-tagging steps to be added by the team member who built the tagging]*

---

## Reference

### Files

| File | What it is | Edit it? |
|---|---|---|
| `tracker.py` | The tracker itself | No |
| `organizations.csv` | Who to search for, and how | Yes |
| `outlets.csv` | Outlet types and countries | Yes |
| `mentions.csv` | All saved stories (created by the tracker) | Only to fix mistakes |
| `excluded_mentions.csv` | Results about a different "CAIDP" | No |
| `unclassified_outlets.csv` | Outlets to add to `outlets.csv` | No |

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

### For developers

```bash
python3 tracker.py --days 90            # backfill
python3 tracker.py --orgs CAIDP,EPIC    # some organizations only
python3 -m pytest                       # run the tests (12)
```
