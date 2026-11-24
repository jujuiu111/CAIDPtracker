"""CAIDP media tracker v1.

Pulls the last N days of CAIDP news mentions from GDELT and Google News RSS,
tags each outlet using outlets.csv, removes duplicates, and appends new rows
to mentions.csv.

Usage:
    python tracker.py            # last 30 days
    python tracker.py --days 7   # last 7 days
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

ORGANIZATIONS = {
    "CAIDP": [
        '"Center for AI and Digital Policy"',
        "CAIDP",
    ],
    "EPIC": [
        '"Electronic Privacy Information Center"',
    ],
    "AI Now": [
        '"AI Now Institute"',
    ],
    "Stanford HAI": [
        '"Stanford Institute for Human-Centered Artificial Intelligence"',
        '"Stanford HAI"',
    ],
    "FLI": [
        '"Future of Life Institute"',
    ],
    "Data & Society": [
        '"Data & Society Research Institute"',
        '"Data & Society"',
    ],
}

COLUMNS = [
    "organization",
    "date",
    "headline",
    "outlet",
    "web_address",
    "link",
    "outlet_country",
    "outlet_type",
    "found_by",
    "search_term",
    "needs_review",
    "first_seen",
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
    if mention.get("organization") not in (None, "CAIDP"):
        return False
    if "full name" in mention["search_term"]:
        return False
    text = f'{mention["headline"]} {mention["outlet"]} {mention["web_address"]}'
    return bool(EXCLUDE_PATTERNS.search(text)) or mention["web_address"].endswith(".ci")


def flag_for_review(mention):
    """Acronym-only hits whose headline shows no AI/policy context may be a
    different 'CAIDP' and are flagged for a human check."""
    notes = []
    if mention["search_term"] == "acronym" and not AI_WORDS.search(mention["headline"]):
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


def fetch_gdelt(term_label, query, days, session=requests):
    """GDELT DOC 2.0 API, article list mode."""
    url = (
        "https://api.gdeltproject.org/api/v2/doc/doc?query="
        + quote(query)
        + f"&mode=artlist&format=json&maxrecords=250&timespan={days}d&sort=datedesc"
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


def fetch_google_news(term_label, query, days, session=requests):
    """Google News RSS search across several editions. Uses an after: date
    rather than when:Nd, which drops stories the outlet dated in the future."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = []
    for hl, gl, ceid in GOOGLE_EDITIONS:
        url = ("https://news.google.com/rss/search?q=" + quote(f"{query} after:{since}")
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
    org = m.get("organization") or "CAIDP"

    keys = {
        "t:" + org + "|" +
        normalize_title(m["headline"]) +
        "|" + m["web_address"]
    }

    if m["link"] and "news.google.com" not in m["link"]:
        keys.add(
            "u:" + org + "|" + normalize_url(m["link"])
        )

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
    if path is None:
        path = MENTIONS_FILE

    if not os.path.exists(path):
        return []

    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, columns):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)



def run(days=30, session=requests, pause=20):
    outlets = load_outlets()
    pulled = []

    for organization, queries in ORGANIZATIONS.items():
        for query in queries:
            label = (
                "acronym"
                if organization == "CAIDP" and query == "CAIDP"
                else "full name"
            )

            for fetch in (fetch_google_news,):
                try:
                    rows = fetch(label, query, days, session=session)

                    for row in rows:
                        row["organization"] = organization

                    print(
                        f"{organization}: {fetch.__name__}: "
                        f"{len(rows)} results"
                    )

                    pulled.extend(rows)

                except Exception as e:
                    print(
                        f"{organization}: {fetch.__name__} failed: {e}"
                    )

                time.sleep(pause)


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
    print(f"{len(excluded)} unrelated 'CAIDP' results moved to excluded_mentions.csv")
    print(f"{len(unclassified)} outlets need a type in outlets.csv (see unclassified_outlets.csv)")
    return combined


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    run(days=ap.parse_args().days)
