"""CAIDP media tracker v2.

Pulls news mentions of CAIDP and its peer organizations from GDELT and
Google News RSS, tags each outlet using outlets.csv, removes duplicates, and
saves everything to one file, mentions.csv.

Who gets searched, and with which search terms, is set in organizations.csv.

Usage:
    python tracker.py                    # last 30 days, all organizations
    python tracker.py --days 90          # 90-day backfill
    python tracker.py --orgs CAIDP,EPIC  # only some organizations
"""

import argparse
import csv
import email.utils
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse, urlunparse

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUTLETS_FILE = os.path.join(HERE, "outlets.csv")
MENTIONS_FILE = os.path.join(HERE, "mentions.csv")
REVIEW_FILE = os.path.join(HERE, "unclassified_outlets.csv")
ORGS_FILE = os.path.join(HERE, "organizations.csv")

# Searches longer than this are split into windows of this many days, because
# GDELT returns at most 250 articles and Google News about 100 per search.
WINDOW_DAYS = 30

COLUMNS = [
    "organization", "date", "headline", "outlet", "web_address", "link", "outlet_country",
    "outlet_type", "found_by", "search_term", "needs_review", "first_seen",
]

# Words that suggest an "acronym only" hit is really about AI policy.
AI_WORDS = re.compile(
    r"\b(ai|artificial intelligence|digital|policy|privacy|tech|openai|algorithm|data)\b",
    re.I,
)

# Country by top-level domain, used when the source does not give one.
TLD_COUNTRY = {
    "uk": "United Kingdom", "ca": "Canada", "au": "Australia", "in": "India",
    "de": "Germany", "fr": "France", "kr": "South Korea", "jp": "Japan",
    "br": "Brazil", "za": "South Africa", "ie": "Ireland", "nz": "New Zealand",
    "eu": "European Union", "it": "Italy", "es": "Spain", "nl": "Netherlands",
    "be": "Belgium", "ch": "Switzerland", "sg": "Singapore", "mx": "Mexico",
    "ng": "Nigeria", "ke": "Kenya", "ph": "Philippines", "tr": "Turkey",
    "uy": "Uruguay", "cl": "Chile", "ar": "Argentina", "co": "Colombia", "pe": "Peru",
}

US_NAMES = {"united states", "us", "usa", ""}

# Acronym-only hits matching these are a different "CAIDP" and are moved to
# excluded_mentions.csv. Côte d'Ivoire's public-records commission is also
# called CAIDP. Add new patterns here as you find them.
EXCLUDE_PATTERNS = re.compile(
    r"c[oô]te d.ivoire|ivoirien|commissaire|acc[eè]s .{0,3}l.information|\baip\b",
    re.I,
)
EXCLUDED_FILE = os.path.join(HERE, "excluded_mentions.csv")


# ---------- helpers ----------

def domain_of(url):
    """Return the bare domain of a URL, e.g. 'www.wired.com/x' -> 'wired.com'."""
    if not url:
        return ""
    if "//" not in url:
        url = "//" + url
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def normalize_url(url):
    """Strip tracking parameters, scheme, www and trailing slash so the same
    article found twice gives the same key."""
    p = urlparse(url.strip())
    path = p.path.rstrip("/")
    return urlunparse(("", domain_of(url), path, "", "", "")).lstrip("/")


def normalize_title(title):
    t = title.lower()
    t = re.sub(r"\s+[-|–—]\s+[^-|–—]+$", "", t)  # drop " - Outlet" suffix
    t = re.sub(r"[^a-z0-9 ]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def country_from_domain(dom):
    tld = dom.rsplit(".", 1)[-1] if "." in dom else ""
    return TLD_COUNTRY.get(tld, "")


# ---------- outlet list ----------

def load_outlets(path=OUTLETS_FILE):
    """Return {domain: row} from outlets.csv (editable by CAIDP)."""
    outlets = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            d = row["domain"].strip().lower()
            if d:
                outlets[d] = row
    return outlets


def match_outlet(dom, outlets):
    """Match a domain, also allowing subdomains (e.g. edition.cnn.com -> cnn.com)."""
    parts = dom.split(".")
    for i in range(len(parts) - 1):
        cand = ".".join(parts[i:])
        if cand in outlets:
            return outlets[cand]
    return None


def classify(mention, outlets):
    """Fill outlet name, country and type from the lookup list.

    Rule: a listed outlet keeps its type, except any non-U.S. outlet counts
    as International. Unlisted outlets are Unclassified for review."""
    row = match_outlet(mention["web_address"], outlets)
    if row:
        mention["outlet"] = row["outlet"] or mention["outlet"]
        mention["outlet_country"] = row["country"] or mention["outlet_country"]
        mention["outlet_type"] = row["type"]
    else:
        mention["outlet_type"] = "Unclassified"
    if not mention["outlet_country"]:
        mention["outlet_country"] = country_from_domain(mention["web_address"])
    if mention["outlet_country"].strip().lower() not in US_NAMES:
        mention["outlet_type"] = "International"
    return mention


def is_unrelated(mention):
    """True for acronym-only hits that match a known other 'CAIDP'."""
    if mention.get("organization", "CAIDP") != "CAIDP":
        return False
    if "full name" in mention["search_term"]:
        return False
    text = f'{mention["headline"]} {mention["outlet"]} {mention["web_address"]}'
    return bool(EXCLUDE_PATTERNS.search(text)) or mention["web_address"].endswith(".ci")


def flag_for_review(mention):
    """Acronym-only hits whose headline shows no AI/policy context may be a
    different 'CAIDP' and are flagged for a human check."""
    notes = []
    if (mention.get("organization", "CAIDP") == "CAIDP" and mention["search_term"] == "acronym"
            and not AI_WORDS.search(mention["headline"])):
        notes.append("acronym only, check it is this CAIDP")
    if mention["outlet_type"] == "Unclassified":
        notes.append("outlet not in outlets.csv")
    mention["needs_review"] = "; ".join(notes)
    return mention


# ---------- sources ----------

def get_with_retry(session, url, tries=5, wait=15):
    """GDELT returns 429 when called too often. Wait and retry, doubling the
    wait each time (15s, 30s, 60s, 120s)."""
    for attempt in range(tries):
        r = session.get(url, timeout=30)
        if getattr(r, "status_code", 200) != 429:
            r.raise_for_status()
            return r
        if attempt < tries - 1:
            print(f"    GDELT busy (429), waiting {wait}s and retrying...")
            time.sleep(wait)
            wait *= 2
    r.raise_for_status()
    return r


def fetch_gdelt(term_label, query, start, end, session=requests):
    """GDELT DOC 2.0 API, article list mode, for one date window.
    GDELT keeps about 3 months of articles, so it can cover a 90-day backfill."""
    url = (
        "https://api.gdeltproject.org/api/v2/doc/doc?query="
        + quote(query)
        + "&mode=artlist&format=json&maxrecords=250&sort=datedesc"
        + f"&startdatetime={start:%Y%m%d}000000&enddatetime={end:%Y%m%d}235959"
    )
    r = get_with_retry(session, url)
    try:
        data = r.json() if r.text.strip() else {}
    except ValueError:  # GDELT sometimes answers with a plain-text error
        raise RuntimeError(r.text.strip()[:200])
    rows = [parse_gdelt_article(a, term_label) for a in data.get("articles", [])]
    return [m for m in rows if m["web_address"] not in SOCIAL_DOMAINS]


def parse_gdelt_article(a, term_label):
    seen = a.get("seendate", "")  # e.g. 20261110T143000Z
    try:
        date = datetime.strptime(seen, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%d")
    except ValueError:
        date = ""
    dom = domain_of(a.get("domain") or a.get("url", ""))
    return {
        "date": date,
        "headline": a.get("title", "").strip(),
        "outlet": dom,
        "web_address": dom,
        "link": a.get("url", ""),
        "outlet_country": a.get("sourcecountry", ""),
        "found_by": "GDELT",
        "search_term": term_label,
    }


# Google News editions to search. The U.S. English edition misses
# Spanish-language and other international coverage, so search several.
GOOGLE_EDITIONS = [
    ("en-US", "US", "US:en"),
    ("en-GB", "GB", "GB:en"),
    ("es-419", "MX", "MX:es-419"),
    ("fr", "FR", "FR:fr"),
]

# Social platforms are not news coverage and are dropped.
SOCIAL_DOMAINS = {"linkedin.com", "x.com", "twitter.com", "facebook.com",
                  "instagram.com", "youtube.com", "tiktok.com", "reddit.com"}


def fetch_google_news(term_label, query, start, end, session=requests):
    """Google News RSS search across several editions, for one date window.
    Uses after:/before: dates rather than when:Nd, which drops stories the
    outlet dated in the future. Google News mostly returns recent stories,
    so older windows may come back thin; GDELT covers those dates."""
    since = start.strftime("%Y-%m-%d")
    until = (end + timedelta(days=1)).strftime("%Y-%m-%d")
    rows = []
    for hl, gl, ceid in GOOGLE_EDITIONS:
        url = ("https://news.google.com/rss/search?q="
               + quote(f"{query} after:{since} before:{until}")
               + f"&hl={hl}&gl={gl}&ceid={ceid}")
        r = session.get(url, timeout=30)
        r.raise_for_status()
        rows.extend(parse_google_rss(r.text, term_label))
    return [m for m in rows if domain_of(m["web_address"]) not in SOCIAL_DOMAINS]


def parse_google_rss(xml_text, term_label):
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        src = item.find("source")
        outlet = (src.text or "").strip() if src is not None else ""
        src_url = src.get("url", "") if src is not None else ""
        if outlet and title.endswith(" - " + outlet):
            title = title[: -len(" - " + outlet)]
        try:
            date = email.utils.parsedate_to_datetime(item.findtext("pubDate")).strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            date = ""
        out.append({
            "date": date,
            "headline": title,
            "outlet": outlet,
            "web_address": domain_of(src_url),
            "link": item.findtext("link") or "",
            "outlet_country": "",
            "found_by": "Google News",
            "search_term": term_label,
        })
    return out


# ---------- dedupe ----------

def keys_for(m):
    """Two ways a mention can match another: same URL, or same headline at
    the same outlet (Google News links are redirects, so URLs differ)."""
    org = m.get("organization", "") + "|"
    keys = {org + "t:" + normalize_title(m["headline"]) + "|" + m["web_address"]}
    if m["link"] and "news.google.com" not in m["link"]:
        keys.add(org + "u:" + normalize_url(m["link"]))
    return keys


def merge(existing, new):
    """Combine two records of the same story, keeping the best data."""
    for field in ("found_by", "search_term"):
        vals = sorted(set(existing[field].split("; ")) | set(new[field].split("; ")) - {""})
        existing[field] = "; ".join(vals)
    if "news.google.com" in existing["link"] and "news.google.com" not in new["link"]:
        existing["link"] = new["link"]
    for field in ("outlet_country", "date"):
        if not existing[field]:
            existing[field] = new[field]
    return existing


def dedupe(mentions):
    by_key, result = {}, []
    for m in mentions:
        match = next((by_key[k] for k in keys_for(m) if k in by_key), None)
        if match is not None:
            merge(match, m)
        else:
            result.append(m)
            match = m
        for k in keys_for(match):
            by_key[k] = match
    return result


# ---------- run ----------

def read_mentions(path=None):
    path = path or MENTIONS_FILE
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:  # rows saved before v2 are all CAIDP
        if not r.get("organization"):
            r["organization"] = "CAIDP"
    return rows


def load_orgs(path=None, only=None):
    """Return [(organization, label, query)] from organizations.csv.
    `only` limits it to some organizations, e.g. {"CAIDP", "EPIC"}."""
    with open(path or ORGS_FILE, newline="", encoding="utf-8") as f:
        rows = [(r["organization"].strip(), r["label"].strip(), r["query"].strip())
                for r in csv.DictReader(f) if r.get("query", "").strip()]
    if only:
        wanted = {o.lower() for o in only}
        rows = [r for r in rows if r[0].lower() in wanted]
    return rows


def windows(days, size=WINDOW_DAYS, today=None):
    """Split the last `days` days into [(start, end)] windows, newest first."""
    end = today or datetime.now(timezone.utc)
    start_limit = end - timedelta(days=days)
    out = []
    while end > start_limit:
        start = max(end - timedelta(days=size), start_limit)
        out.append((start, end))
        end = start - timedelta(days=1)
    return out


def write_csv(path, rows, columns):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def run(days=30, session=requests, pause=20, only=None, today=None):
    outlets = load_outlets()
    pulled = []
    for org, label, query in load_orgs(only=only):
        print(f"{org} ({label})")
        for start, end in windows(days, today=today):
            span = f"{start:%b %d}-{end:%b %d}"
            for fetch in (fetch_gdelt, fetch_google_news):
                source = "GDELT" if fetch is fetch_gdelt else "Google News"
                try:
                    rows = fetch(label, query, start, end, session=session)
                    for r in rows:
                        r["organization"] = org
                    print(f"  {span:<15} {source:<12} {len(rows):>4} results")
                    pulled.extend(rows)
                except Exception as e:  # keep going if one source fails
                    print(f"  {span:<15} {source:<12} failed: {e}")
                if fetch is fetch_gdelt:
                    time.sleep(pause)  # GDELT rate-limits fast requests, so wait between searches

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for m in pulled:
        m["first_seen"] = today
        flag_for_review(classify(m, outlets))

    previous = read_mentions()
    before = len(previous)
    # Re-tag saved mentions so edits to outlets.csv apply to old rows too.
    for m in previous:
        if m.get("outlet_type") == "Unclassified":
            m["outlet_country"] = ""
        flag_for_review(classify(m, outlets))
    combined = dedupe(previous + pulled)
    excluded = [m for m in combined if is_unrelated(m)]
    combined = [m for m in combined if not is_unrelated(m)]
    combined.sort(key=lambda m: m["date"], reverse=True)
    write_csv(MENTIONS_FILE, combined, COLUMNS)
    old_excluded = read_mentions(EXCLUDED_FILE)
    write_csv(EXCLUDED_FILE, dedupe(old_excluded + excluded), COLUMNS)

    unclassified = sorted({(m["outlet"], m["web_address"]) for m in combined
                           if m["outlet_type"] == "Unclassified"})
    write_csv(REVIEW_FILE, [{"outlet": o, "domain": d} for o, d in unclassified],
              ["outlet", "domain"])

    print(f"\nPulled {len(pulled)} raw results; {len(combined)} total in mentions.csv")
    counts = {}
    for m in combined:
        counts[m["organization"]] = counts.get(m["organization"], 0) + 1
    for org, n in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {org:<26} {n:>4}")
    print(f"{len(excluded)} unrelated 'CAIDP' results moved to excluded_mentions.csv")
    print(f"{len(unclassified)} outlets need a type in outlets.csv (see unclassified_outlets.csv)")
    return combined


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30, help="how many days back to search")
    ap.add_argument("--orgs", default="", help="comma-separated organizations, e.g. CAIDP,EPIC")
    args = ap.parse_args()
    run(days=args.days, only=[o for o in args.orgs.split(",") if o.strip()] or None)
