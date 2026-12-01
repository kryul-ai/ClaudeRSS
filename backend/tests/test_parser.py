from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.ingestion.errors import FetchError
from app.ingestion.parser import parse_feed

FEEDS = Path(__file__).parent / "fixtures" / "feeds"

pytestmark = pytest.mark.req("FR-006")


def _load(name: str) -> bytes:
    return (FEEDS / name).read_bytes()


def test_rss2_entries_and_metadata() -> None:
    feed = parse_feed(_load("rss2.xml"))

    assert feed.format == "rss20"
    assert feed.title == "Example Architecture Blog"
    assert feed.language == "en-us"
    assert feed.warning is None
    first, second = feed.entries
    assert first.guid == "post-1001"
    assert first.author == "Jane Doe"
    assert first.tags == ("architecture", "events")
    # +0300 → UTC (AC FR-006 п.2)
    assert first.published == datetime(2026, 12, 1, 7, 0, tzinfo=UTC)
    # content:encoded полнее description и выбирается как контент
    assert first.content_html is not None and "decouple" in first.content_html
    assert second.guid is None
    assert second.published == datetime(2026, 11, 30, 8, 30, tzinfo=UTC)


def test_atom_resolves_relative_links_against_base_url() -> None:
    feed = parse_feed(_load("atom.xml"), base_url="https://atom.example.org/feed.atom")

    assert feed.format == "atom10"
    entry = feed.entries[0]
    assert entry.link == "https://atom.example.org/2026/12/router"
    assert entry.author == "Alex Smith"
    assert entry.published == datetime(2026, 12, 1, 8, 15, tzinfo=UTC)


@pytest.mark.req("FR-003")
@pytest.mark.parametrize("content_type", [None, "application/rss+xml; charset=utf-8"])
def test_valid_feed_with_base_url_has_no_spurious_warning(content_type: str | None) -> None:
    # Регрессия: заголовки без Content-Type давали bozo=NonXMLContentType на любой ленте.
    feed = parse_feed(
        _load("rss2.xml"), base_url="https://blog.example.com/feed", content_type=content_type
    )
    assert feed.warning is None


def test_base_url_does_not_rewrite_non_url_guid() -> None:
    # Регрессия: с content-location feedparser превращал guid "post-1001" в абсолютный URL.
    feed = parse_feed(_load("rss2.xml"), base_url="https://blog.example.com/feed")
    assert feed.entries[0].guid == "post-1001"


def test_rdf_feed_like_arxiv() -> None:
    feed = parse_feed(_load("rdf.xml"))

    assert feed.format == "rss10"
    entry = feed.entries[0]
    assert entry.link == "http://arxiv.org/abs/2612.00001"
    assert entry.published == datetime(2026, 12, 1, 5, 0, tzinfo=UTC)


def test_entries_without_dates_have_none() -> None:
    feed = parse_feed(_load("no_dates.xml"))
    assert [e.published for e in feed.entries] == [None, None]


@pytest.mark.req("FR-003")
def test_bozo_with_entries_is_a_warning_not_an_error() -> None:
    feed = parse_feed(_load("broken_with_items.xml"))

    assert feed.warning is not None
    assert [e.title for e in feed.entries] == ["Still parsable"]


@pytest.mark.req("FR-003")
def test_broken_feed_without_entries_is_parse_error() -> None:
    with pytest.raises(FetchError) as info:
        parse_feed(_load("broken.xml"))
    assert info.value.code == "parse_error"


def test_html_page_is_not_a_feed() -> None:
    with pytest.raises(FetchError) as info:
        parse_feed(_load("html_page.html"))
    assert info.value.code in {"not_a_feed", "parse_error"}


def test_valid_empty_feed_is_ok() -> None:
    feed = parse_feed(_load("empty.xml"))
    assert feed.entries == []
    assert feed.title == "Empty feed"
