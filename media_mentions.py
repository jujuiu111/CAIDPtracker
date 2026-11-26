cat << 'EOF' > media_mentions.py
import csv
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from google import genai
from google.genai import types
from google.genai.errors import APIError

CACHE_FILE = "raw_mentions_cache.json"
PARTIAL_FILE = "tagged_mentions_partial.json"
MODEL_NAME = "gemini-3.8-flash"

ORGS = [
    {
        "org": "CAIDP",
        "gdelt_query": '("Center for AI and Digital Policy" OR "Center for AI & Digital Policy" OR "CAIDP") -domain:caidp.org',
        "rss_query": '("Center for AI and Digital Policy" OR "Center for AI & Digital Policy" OR "CAIDP") -site:caidp.org when:30d',
        "exclude_domains": {"caidp.org", "www.caidp.org"},
    },
    {
        "org": "EPIC",
        "gdelt_query": '("Electronic Privacy Information Center" OR ("EPIC" AND ("AI" OR "privacy" OR "FTC"))) -domain:epic.org',
        "rss_query": '("Electronic Privacy Information Center" OR ("EPIC" AND ("AI" OR "privacy" OR "FTC"))) -site:epic.org when:30d',
        "exclude_domains": {"epic.org", "www.epic.org"},
    },
    {
        "org": "AI Now Institute",
        "gdelt_query": '("AI Now Institute" OR ("AI Now" AND "artificial intelligence")) -domain:ainowinstitute.org',
        "rss_query": '("AI Now Institute" OR ("AI Now" AND "artificial intelligence")) -site:ainowinstitute.org when:30d',
        "exclude_domains": {"ainowinstitute.org", "www.ainowinstitute.org"},
    },
    {
        "org": "Stanford HAI",
        "gdelt_query": '("Stanford HAI" OR "Stanford Institute for Human-Centered AI" OR "Human-Centered Artificial Intelligence") -domain:hai.stanford.edu',
        "rss_query": '("Stanford HAI" OR "Stanford Institute for Human-Centered AI") -site:hai.stanford.edu when:30d',
        "exclude_domains": {"hai.stanford.edu"},
    },
    {
        "org": "Future of Life Institute",
        "gdelt_query": '("Future of Life Institute" OR ("FLI" AND "artificial intelligence")) -domain:futureoflife.org',
        "rss_query": '("Future of Life Institute" OR ("FLI" AND "artificial intelligence")) -site:futureoflife.org when:30d',
        "exclude_domains": {"futureoflife.org", "www.futureoflife.org"},
    },
    {
        "org": "Data & Society",
        "gdelt_query": '("Data & Society" OR "Data and Society") -domain:datasociety.net',
        "rss_query": '("Data & Society" OR "Data and Society") -site:datasociety.net when:30d',
        "exclude_domains": {"datasociety.net", "www.datasociety.net"},
    },
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, application/xml, text/xml, */*",
}

def ascii_safe(text):
    return (text or "").encode("ascii", "ignore").decode("ascii")

def is_excluded(domain, exclude_set):
    d = (domain or "").lower().strip()
    return any(d == ex or d.endswith("." + ex) for ex in exclude_set)

def fetch_gdelt_once(org_cfg):
    safe_q = ascii_safe(org_cfg["gdelt_query"])
    url = (
        "https://api.gdeltproject.org/api/v2/doc/doc?"
        f"query={urllib.parse.quote(safe_q, safe='()*\"')}"
        "&mode=artlist×pan=30d&maxrecords=250&sort=DateDesc&format=json"
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    seen_urls = set()
    cleaned = []
    for item in data.get("articles", []):
        domain = (item.get("domain") or "").lower().strip()
        art_url = (item.get("url") or "").strip()
        if not art_url or art_url in seen_urls or is_excluded(domain, org_cfg["exclude_domains"]):
            continue
        seen_urls.add(art_url)
        cleaned.append({
            "organization": org_cfg["org"],
            "seendate": item.get("seendate", ""),
            "title": (item.get("title") or "").strip(),
            "domain": domain,
            "sourcecountry": item.get("sourcecountry", ""),
            "language": item.get("language", ""),
            "url": art_url,
        })
    return cleaned

def fetch_google_news_rss_with_backoff(org_cfg, max_retries=3):
    safe_q = ascii_safe(org_cfg["rss_query"])
    rss_url = (
        "https://news.google.com/rss/search?"
        f"q={urllib.parse.quote(safe_q)}&hl=en-US&gl=US&ceid=US:en"
    )
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(rss_url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                xml_bytes = resp.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < max_retries:
                wait_s = 25 * (attempt + 1)
                print(f"  RSS 429 on {org_cfg['org']}; sleeping {wait_s}s...")
                time.sleep(wait_s)
            else:
                raise

    root = ET.fromstring(xml_bytes)
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    seen_titles = set()
    cleaned = []

    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date_raw = (item.findtext("pubDate") or "").strip()
        source_el = item.find("source")
        source_url = source_el.attrib.get("url", "") if source_el is not None else ""
        domain = urllib.parse.urlparse(source_url).netloc.lower().replace("www.", "")

        if not title or title in seen_titles or is_excluded(domain, org_cfg["exclude_domains"]):
            continue

        seendate_str = pub_date_raw
        if pub_date_raw:
            try:
                dt = parsedate_to_datetime(pub_date_raw)
                if dt < cutoff:
                    continue
                seendate_str = dt.strftime("%Y-%m-%d")
            except Exception:
                pass

        seen_titles.add(title)
        cleaned.append({
            "organization": org_cfg["org"],
            "seendate": seendate_str,
            "title": title,
            "domain": domain or (source_el.text.strip() if source_el is not None else ""),
            "sourcecountry": "United States",
            "language": "English",
            "url": link,
        })
    return cleaned

cached_by_org = {}
if os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, "r", encoding="utf-8") as f:
        cached_by_org = json.load(f)

all_articles = []
use_rss_only = False

for cfg in ORGS:
    org_name = cfg["org"]
    if cached_by_org.get(org_name):
        rows = cached_by_org[org_name]
        print(f"[Cached] {org_name}: {len(rows)} external mentions")
        all_articles.extend(rows)
        continue

    if not use_rss_only:
        try:
            rows = fetch_gdelt_once(cfg)
            print(f"[GDELT] {org_name}: {len(rows)} external mentions")
            cached_by_org[org_name] = rows
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(cached_by_org, f, indent=2)
            all_articles.extend(rows)
            time.sleep(8)
            continue
        except Exception as e:
            print(f"[GDELT unavailable -> RSS] {org_name}: {e}")
            use_rss_only = True

    rows = fetch_google_news_rss_with_backoff(cfg)
    print(f"[Google News RSS] {org_name}: {len(rows)} external mentions")
    cached_by_org[org_name] = rows
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cached_by_org, f, indent=2)
    all_articles.extend(rows)
    time.sleep(10)

print(f"\nTotal raw external mentions fetched: {len(all_articles)}")

client = genai.Client()

def classify_batch_with_retry(batch, max_attempts=5):
    compact = [
        {"idx": i, "organization": a["organization"], "title": a["title"], "domain": a["domain"]}
        for i, a in enumerate(batch)
    ]
    prompt = f"""
Classify each external news mention of the target organization.
1. "role_tag": Choose strictly ONE of:
   - "expert source" (staff/leaders quoted or interviewed for expertise/commentary)
   - "cited research" (organization's report, index, study, or data cited)
   - "advocate" (organization's petition, amicus brief, policy letter, or campaign covered)
   - "criticized" (organization or its positions critiqued or challenged)
   - "false positive" (unrelated acronym or wrong entity)
2. "staff_oped": Boolean (true if the piece is an op-ed, guest essay, or bylined commentary authored by the organization's staff; false otherwise).
3. "outlet_tier": Choose ONE of ["Major National / Global", "Tech & Policy Trade", "Academic / Institutional", "Regional / Syndicated / Other"].

Return a JSON array with keys: idx, role_tag, staff_oped, outlet_tier, rationale (1 short sentence).

Articles:
{json.dumps(compact)}
"""
    for attempt in range(1, max_attempts + 1):
        try:
            resp = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            return json.loads(resp.text)
        except APIError as e:
            if e.code in (503, 429, 500) and attempt < max_attempts:
                wait_s = 10 * attempt
                print(f"  Gemini {e.code} on batch; retrying in {wait_s}s (attempt {attempt}/{max_attempts})...")
                time.sleep(wait_s)
            else:
                raise

tagged_rows = []
BATCH_SIZE = 25
total_batches = (len(all_articles) + BATCH_SIZE - 1) // BATCH_SIZE

for b_num, start in enumerate(range(0, len(all_articles), BATCH_SIZE), start=1):
    batch = all_articles[start : start + BATCH_SIZE]
    print(f"Classifying batch {b_num}/{total_batches} ({len(batch)} items)...")
    preds = {p["idx"]: p for p in classify_batch_with_retry(batch)}
    for idx, art in enumerate(batch):
        p = preds.get(idx, {})
        if p.get("role_tag") == "false positive":
            continue
        tagged_rows.append({
            **art,
            "role_tag": p.get("role_tag", "advocate"),
            "staff_oped": "Yes" if p.get("staff_oped") else "No",
            "outlet_tier": p.get("outlet_tier", "Regional / Syndicated / Other"),
            "rationale": p.get("rationale", ""),
        })
    with open(PARTIAL_FILE, "w", encoding="utf-8") as f:
        json.dump(tagged_rows, f)
    time.sleep(2)

fieldnames = ["organization", "seendate", "title", "domain", "outlet_tier", "sourcecountry", "language", "role_tag", "staff_oped", "url", "rationale"]
with open("mentions_all_6.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(tagged_rows)

sample_10 = random.sample(tagged_rows, min(10, len(tagged_rows)))
with open("tag_audit_10.csv", "w", newline="", encoding="utf-8") as f:
    audit_fields = ["organization", "title", "domain", "url", "role_tag", "staff_oped", "human_verified_role", "human_verified_oped", "is_correct_1_or_0"]
    writer = csv.DictWriter(f, fieldnames=audit_fields)
    writer.writeheader()
    for row in sample_10:
        writer.writerow({
            "organization": row["organization"],
            "title": row["title"],
            "domain": row["domain"],
            "url": row["url"],
            "role_tag": row["role_tag"],
            "staff_oped": row["staff_oped"],
            "human_verified_role": "",
            "human_verified_oped": "",
            "is_correct_1_or_0": "",
        })

print(f"Done! Kept {len(tagged_rows)} mentions. Saved mentions_all_6.csv and tag_audit_10.csv.")
EOF
python3 -u media_mentions.py
