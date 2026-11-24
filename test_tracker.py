import json
import os
import sys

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



def test_full_run_dedupes_across_sources_and_repeat_runs(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        tracker, "MENTIONS_FILE", str(tmp_path / "mentions.csv")
    )
    monkeypatch.setattr(
        tracker, "REVIEW_FILE", str(tmp_path / "review.csv")
    )
    monkeypatch.setattr(
        tracker, "EXCLUDED_FILE", str(tmp_path / "excluded.csv")
    )

    # Test one organization using the current Google News setup
    monkeypatch.setattr(
        tracker,
        "ORGANIZATIONS",
        {"CAIDP": ['"Center for AI and Digital Policy"']}
    )

    first = tracker.run(
        days=30, session=FakeSession(), pause=0
    )

    # Google News returns 2 unique stories across 4 editions
    assert len(first) == 2
    assert all(r["organization"] == "CAIDP" for r in first)

    # Running again should not create duplicates
    second = tracker.run(
        days=30, session=FakeSession(), pause=0
    )

    assert len(second) == 2



def test_gdelt_retries_after_429(monkeypatch):
    monkeypatch.setattr(tracker.time, "sleep", lambda s: None)

    class Busy(FakeResp):
        status_code = 429

    class Session:
        calls = 0

        def get(self, url, timeout=None):
            Session.calls += 1
            return Busy("") if Session.calls < 3 else FakeResp(json.dumps(GDELT_JSON))

    rows = tracker.fetch_gdelt("full name", '"x"', 30, session=Session())
    assert len(rows) == 3 and Session.calls == 3


def test_social_posts_dropped_and_editions_searched():
    urls = []

    class Session:
        def get(self, url, timeout=None):
            urls.append(url)
            return FakeResp(GOOGLE_RSS.replace("https://www.techpolicy.press", "https://www.linkedin.com"))

    rows = tracker.fetch_google_news("full name", '"x"', 30, session=Session())
    assert len(urls) == len(tracker.GOOGLE_EDITIONS)
    assert all("after%3A" in u for u in urls)
    assert all(r["web_address"] != "linkedin.com" for r in rows)


def test_ivory_coast_caidp_excluded():
    other = {"headline": "Six nouveaux commissaires de la CAIDP prêtent serment",
             "outlet": "AIP - Agence Ivoirienne de Presse", "web_address": "aip.ci",
             "search_term": "acronym"}
    ours = {"headline": "CAIDP urges AI treaty", "outlet": "Tech Policy Press",
            "web_address": "techpolicy.press", "search_term": "acronym"}
    assert tracker.is_unrelated(other)
    assert not tracker.is_unrelated(ours)
