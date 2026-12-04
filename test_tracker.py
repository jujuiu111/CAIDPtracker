import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tracker  # noqa: E402

GDELT_JSON = {"articles": [
    {"url": "https://www.wired.com/story/ai-rules/?utm_source=x", "title": "New AI rules draw fire",
     "seendate": "20261105T120000Z", "domain": "wired.com", "sourcecountry": "United States"},
    {"url": "https://www.theguardian.com/tech/ai-treaty", "title": "Nations weigh AI treaty",
     "seendate": "20261103T090000Z", "domain": "theguardian.com", "sourcecountry": "United Kingdom"},
    {"url": "https://localnews.example.com/farm", "title": "CAIDP grant boosts local farms",
     "seendate": "20261101T090000Z", "domain": "localnews.example.com", "sourcecountry": "United States"},
]}

GOOGLE_RSS = """<?xml version="1.0"?><rss><channel>
<item><title>New AI rules draw fire - WIRED</title>
<link>https://news.google.com/rss/articles/abc</link>
<pubDate>Wed, 05 Nov 2026 12:00:00 GMT</pubDate>
<source url="https://www.wired.com">WIRED</source></item>
<item><title>Index ranks 90 countries on AI - Tech Policy Press</title>
<link>https://news.google.com/rss/articles/def</link>
<pubDate>Mon, 03 Nov 2026 08:00:00 GMT</pubDate>
<source url="https://www.techpolicy.press">Tech Policy Press</source></item>
</channel></rss>"""


class FakeResp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass

    def json(self):
        return json.loads(self.text)


class FakeSession:
    def get(self, url, timeout=None):
        if "gdeltproject" in url:
            return FakeResp(json.dumps(GDELT_JSON))
        return FakeResp(GOOGLE_RSS)


def test_normalize_url_strips_tracking_and_www():
    assert tracker.normalize_url("https://www.wired.com/story/ai-rules/?utm_source=x") == \
        tracker.normalize_url("http://wired.com/story/ai-rules")


def test_google_title_drops_outlet_suffix():
    rows = tracker.parse_google_rss(GOOGLE_RSS, "acronym")
    assert rows[0]["headline"] == "New AI rules draw fire"
    assert rows[0]["web_address"] == "wired.com"
    assert rows[0]["date"] == "2026-11-05"


def test_classification_rules():
    outlets = tracker.load_outlets()
    m = lambda d, c="": {"web_address": d, "outlet": d, "outlet_country": c}
    assert tracker.classify(m("wired.com"), outlets)["outlet_type"] == "Tech trade"
    assert tracker.classify(m("edition.cnn.com"), outlets)["outlet_type"] == "Mainstream"
    # any non-U.S. outlet counts as International
    assert tracker.classify(m("bbc.co.uk"), outlets)["outlet_type"] == "International"
    assert tracker.classify(m("unknown-blog.com"), outlets)["outlet_type"] == "Unclassified"


def test_acronym_only_false_positive_flagged():
    m = {"headline": "CAIDP grant boosts local farms", "search_term": "acronym",
         "outlet_type": "Mainstream"}
    assert "acronym only" in tracker.flag_for_review(m)["needs_review"]
    m2 = {"headline": "CAIDP urges AI treaty", "search_term": "acronym", "outlet_type": "Policy"}
    assert tracker.flag_for_review(m2)["needs_review"] == ""


def use_tmp_files(tmp_path, monkeypatch, orgs):
    monkeypatch.setattr(tracker, "MENTIONS_FILE", str(tmp_path / "mentions.csv"))
    monkeypatch.setattr(tracker, "REVIEW_FILE", str(tmp_path / "review.csv"))
    monkeypatch.setattr(tracker, "EXCLUDED_FILE", str(tmp_path / "excluded.csv"))
    f = tmp_path / "orgs.csv"
    f.write_text("organization,label,query\n" + "".join(f"{o},{l},{q}\n" for o, l, q in orgs))
    monkeypatch.setattr(tracker, "ORGS_FILE", str(f))


CAIDP_ONLY = [("CAIDP", "full name", "Center for AI"), ("CAIDP", "acronym", "CAIDP")]


def test_full_run_dedupes_across_sources_and_repeat_runs(tmp_path, monkeypatch):
    use_tmp_files(tmp_path, monkeypatch, CAIDP_ONLY)
    first = tracker.run(days=30, session=FakeSession(), pause=0)
    # 3 GDELT + 2 Google stories, WIRED found by both -> 4 unique
    assert len(first) == 4
    wired = next(r for r in first if r["web_address"] == "wired.com")
    assert wired["found_by"] == "GDELT; Google News"
    assert "news.google.com" not in wired["link"]  # keeps the real article link
    # running again must not add duplicates
    second = tracker.run(days=30, session=FakeSession(), pause=0)
    assert len(second) == 4


def test_gdelt_retries_after_429(monkeypatch):
    monkeypatch.setattr(tracker.time, "sleep", lambda s: None)

    class Busy(FakeResp):
        status_code = 429

    class Session:
        calls = 0

        def get(self, url, timeout=None):
            Session.calls += 1
            return Busy("") if Session.calls < 3 else FakeResp(json.dumps(GDELT_JSON))

    now = datetime.now(timezone.utc)
    rows = tracker.fetch_gdelt("full name", '"x"', now, now, session=Session())
    assert len(rows) == 3 and Session.calls == 3


def test_social_posts_dropped_and_editions_searched():
    urls = []

    class Session:
        def get(self, url, timeout=None):
            urls.append(url)
            return FakeResp(GOOGLE_RSS.replace("https://www.techpolicy.press", "https://www.linkedin.com"))

    now = datetime.now(timezone.utc)
    rows = tracker.fetch_google_news("full name", '"x"', now, now, session=Session())
    assert len(urls) == len(tracker.GOOGLE_EDITIONS)
    assert all("after%3A" in u and "before%3A" in u for u in urls)
    assert all(r["web_address"] != "linkedin.com" for r in rows)


def test_ivory_coast_caidp_excluded():
    other = {"headline": "Six nouveaux commissaires de la CAIDP prêtent serment",
             "outlet": "AIP - Agence Ivoirienne de Presse", "web_address": "aip.ci",
             "search_term": "acronym"}
    ours = {"headline": "CAIDP urges AI treaty", "outlet": "Tech Policy Press",
            "web_address": "techpolicy.press", "search_term": "acronym"}
    assert tracker.is_unrelated(other)
    assert not tracker.is_unrelated(ours)


def test_ninety_days_split_into_three_windows():
    today = datetime(2026, 11, 30, tzinfo=timezone.utc)
    w = tracker.windows(90, today=today)
    assert len(w) == 3
    assert w[0][1] == today and w[-1][0] == datetime(2026, 9, 1, tzinfo=timezone.utc)
    # windows do not overlap
    assert all(w[i + 1][1] < w[i][0] for i in range(len(w) - 1))


def test_same_story_counts_once_per_organization(tmp_path, monkeypatch):
    # the fake source returns the same stories for every search, as if each
    # story named both organizations
    use_tmp_files(tmp_path, monkeypatch,
                  CAIDP_ONLY + [("EPIC", "full name", "Electronic Privacy Information Center")])
    rows = tracker.run(days=30, session=FakeSession(), pause=0)
    by_org = {}
    for r in rows:
        by_org[r["organization"]] = by_org.get(r["organization"], 0) + 1
    assert by_org == {"CAIDP": 4, "EPIC": 4}
    # peers are never moved to excluded or flagged as "acronym only"
    assert all(r["needs_review"] == "" or "acronym" not in r["needs_review"]
               for r in rows if r["organization"] == "EPIC")


def test_old_rows_default_to_caidp(tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("date,headline\n2026-11-01,Old story\n")
    assert tracker.read_mentions(str(f))[0]["organization"] == "CAIDP"


def test_orgs_filter():
    orgs = tracker.load_orgs(only=["epic"])
    assert orgs and all(o == "EPIC" for o, _, _ in orgs)
