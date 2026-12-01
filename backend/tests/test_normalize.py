from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.ingestion.normalize import (
    canonical_url,
    content_hash,
    detect_language,
    excerpt,
    hamming_distance,
    html_to_text,
    normalize_entry,
    normalize_language,
    normalize_title,
    simhash64,
)
from app.ingestion.parser import RawEntry, parse_feed

FEEDS = Path(__file__).parent / "fixtures" / "feeds"
FETCHED_AT = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)

pytestmark = pytest.mark.req("FR-006")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # AC FR-006 п.1
        ("https://Example.com/a/?utm_source=x&b=2&a=1#top", "https://example.com/a?a=1&b=2"),
        ("HTTPS://EXAMPLE.COM/Path/Case", "https://example.com/Path/Case"),
        ("https://example.com", "https://example.com/"),
        ("https://example.com/", "https://example.com/"),
        ("https://example.com:443/a", "https://example.com/a"),
        ("http://example.com:80/a", "http://example.com/a"),
        ("https://example.com:8443/a", "https://example.com:8443/a"),
        ("https://example.com/a//", "https://example.com/a"),
        ("https://example.com/a?fbclid=1&gclid=2", "https://example.com/a"),
        ("https://example.com/a?ref=hn&id=5", "https://example.com/a?id=5"),
        ("https://example.com/a?UTM_Campaign=z&q=1", "https://example.com/a?q=1"),
        ("https://example.com/a?mc_cid=1&mc_eid=2", "https://example.com/a"),
        ("https://example.com/a?b=&a=", "https://example.com/a?a=&b="),
        ("https://example.com/a#section", "https://example.com/a"),
        ("  https://example.com/a  ", "https://example.com/a"),
        ("https://user:pw@example.com/a", "https://example.com/a"),
    ],
)
def test_canonical_url(raw: str, expected: str) -> None:
    assert canonical_url(raw) == expected


def test_html_to_text_acceptance_case() -> None:
    # AC FR-006 п.4
    assert html_to_text("<p>Hello&nbsp;<b>world</b></p><script>x()</script>") == "Hello world"


def test_html_to_text_keeps_paragraphs_and_drops_junk() -> None:
    html = (
        "<div><h2>Title</h2><p>First   line\n continues</p><style>.a{}</style>"
        "<ul><li>One</li><li>Two &amp; three</li></ul><br/>Tail</div>"
    )
    assert html_to_text(html) == "Title\nFirst line continues\nOne\nTwo & three\nTail"


def test_html_to_text_preserves_newlines_in_pre() -> None:
    assert html_to_text("<p>Code:</p><pre>a = 1\nb = 2</pre>") == "Code:\na = 1\nb = 2"


def test_html_to_text_limits_length() -> None:
    assert len(html_to_text("<p>" + "a" * 200_000 + "</p>")) == 100_000


def test_excerpt_cuts_on_word_boundary() -> None:
    text = "word " * 200
    result = excerpt(text, 50)
    assert len(result) <= 50
    assert result.endswith("…")
    assert not result.rstrip("…").endswith(" wor")


def test_content_hash_ignores_case_punctuation_and_spacing() -> None:
    assert content_hash("Hello, World!") == content_hash("hello   world")
    assert content_hash("Hello world") != content_hash("Hello there")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Show HN: A tiny LLM router", "a tiny llm router"),
        ("[Video] Show HN: Kafka in 2026", "kafka in 2026"),
        ("OpenAI Releases GPT-6!", "openai releases gpt 6"),
        ("Scaling Postgres (2026)", "scaling postgres"),
        ("Ask HN: Who is hiring?", "who is hiring"),
    ],
)
def test_normalize_title(title: str, expected: str) -> None:
    assert normalize_title(title) == expected


def test_simhash_close_for_near_duplicates_and_far_for_different() -> None:
    a = simhash64("OpenAI releases GPT-6 with better reasoning and longer context window")
    b = simhash64("OpenAI Releases GPT-6, with better reasoning and longer context window!")
    c = simhash64("Kubernetes 1.40 brings sidecar containers and faster scheduling")

    assert hamming_distance(a, b) <= 3
    assert hamming_distance(a, c) > 10
    assert -(2**63) <= a < 2**63  # влезает в SQLite INTEGER


def test_simhash_of_empty_text_is_zero() -> None:
    assert simhash64("") == 0


@pytest.mark.parametrize(
    ("code", "expected"),
    [("en-us", "en"), ("EN_GB", "en"), ("ru", "ru"), ("", None), (None, None), ("x1", None)],
)
def test_normalize_language(code: str | None, expected: str | None) -> None:
    assert normalize_language(code) == expected


def test_detect_language() -> None:
    russian = "Архитектура событийно-ориентированных систем и масштабирование сервисов"
    english = "Event-driven architecture and scaling services in production systems"
    assert detect_language(russian, fallback="en") == "ru"
    assert detect_language(english, fallback=None) == "en"
    assert detect_language(english, fallback="de") == "de"
    assert detect_language(english, fallback="ru") == "en"
    assert detect_language("short", fallback="fr") == "fr"


def _raw(**overrides: object) -> RawEntry:
    values: dict[str, object] = {
        "guid": "id-1",
        "link": "https://example.com/post?utm_source=rss",
        "title": "  Hello   World ",
        "summary_html": "<p>Summary</p>",
        "content_html": None,
        "author": "Author",
        "published": FETCHED_AT - timedelta(hours=2),
        "tags": ("a", "b"),
    }
    values.update(overrides)
    return RawEntry(**values)  # type: ignore[arg-type]


def test_normalize_entry_from_rss_fixture() -> None:
    feed = parse_feed((FEEDS / "rss2.xml").read_bytes())
    entry = normalize_entry(feed.entries[0], fetched_at=FETCHED_AT, feed_language=feed.language)

    assert entry is not None
    assert entry.guid == "post-1001"
    assert entry.canonical_url == "https://blog.example.com/posts/eda"
    assert entry.url.startswith("https://blog.example.com/posts/eda/?utm_source=rss")
    assert entry.content_text == "Event-driven systems decouple producers.\nSecond paragraph."
    assert "track()" not in entry.content_text
    assert entry.published_at == datetime(2026, 12, 1, 7, 0, tzinfo=UTC)
    assert entry.published_estimated is False
    assert entry.language == "en"
    assert entry.feed_tags == ["architecture", "events"]


def test_missing_date_uses_fetch_time_and_is_flagged() -> None:
    # AC FR-006 п.3
    entry = normalize_entry(_raw(published=None), fetched_at=FETCHED_AT)
    assert entry is not None
    assert entry.published_at == FETCHED_AT
    assert entry.published_estimated is True


def test_date_far_in_future_is_replaced() -> None:
    entry = normalize_entry(_raw(published=FETCHED_AT + timedelta(days=2)), fetched_at=FETCHED_AT)
    assert entry is not None
    assert entry.published_at == FETCHED_AT
    assert entry.published_estimated is True


def test_slightly_future_date_is_kept() -> None:
    published = FETCHED_AT + timedelta(minutes=30)
    entry = normalize_entry(_raw(published=published), fetched_at=FETCHED_AT)
    assert entry is not None
    assert entry.published_at == published
    assert entry.published_estimated is False


def test_guid_falls_back_to_canonical_url() -> None:
    entry = normalize_entry(_raw(guid=None), fetched_at=FETCHED_AT)
    assert entry is not None
    assert entry.guid == "https://example.com/post"


def test_link_falls_back_to_url_like_guid() -> None:
    entry = normalize_entry(
        _raw(link=None, guid="https://example.com/from-guid"), fetched_at=FETCHED_AT
    )
    assert entry is not None
    assert entry.url == "https://example.com/from-guid"


def test_entry_without_any_url_is_skipped() -> None:
    feed = parse_feed((FEEDS / "no_dates.xml").read_bytes())
    results = [normalize_entry(e, fetched_at=FETCHED_AT) for e in feed.entries]
    assert results[0] is not None
    assert results[1] is None


def test_title_is_collapsed_and_falls_back_to_text() -> None:
    entry = normalize_entry(_raw(), fetched_at=FETCHED_AT)
    assert entry is not None and entry.title == "Hello World"

    untitled = normalize_entry(_raw(title=None), fetched_at=FETCHED_AT)
    assert untitled is not None and untitled.title == "Summary"


def test_hash_uses_title_when_no_text() -> None:
    entry = normalize_entry(_raw(summary_html=None), fetched_at=FETCHED_AT)
    assert entry is not None
    assert entry.content_text == ""
    assert entry.excerpt == ""
    assert entry.content_hash == content_hash("Hello World")
