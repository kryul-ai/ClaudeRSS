"""Разбор RSS 0.9x/1.0 (RDF)/2.0 и Atom через feedparser в типизированные записи (§8.4.1).

feedparser получает байты ответа (а не URL): сеть контролирует FeedFetcher.
"""

import calendar
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import feedparser

from app.ingestion.errors import FetchError

MAX_TAGS = 20


@dataclass(frozen=True)
class RawEntry:
    guid: str | None
    link: str | None
    title: str | None
    summary_html: str | None
    content_html: str | None
    author: str | None
    published: datetime | None
    tags: tuple[str, ...]


@dataclass(frozen=True)
class ParsedFeed:
    format: str  # "rss20", "atom10", "rss10", ...
    title: str | None
    link: str | None
    language: str | None
    entries: list[RawEntry]
    warning: str | None  # bozo при наличии записей — не ошибка (FR-003)


def _str(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


def _datetime(value: Any) -> datetime | None:
    if isinstance(value, time.struct_time):
        try:
            return datetime.fromtimestamp(calendar.timegm(value), tz=UTC)
        except (OverflowError, ValueError, OSError):
            return None
    return None


def _entry(entry: Any, base_url: str | None) -> RawEntry:
    content_html = None
    contents = entry.get("content")
    if isinstance(contents, list) and contents:
        # Самый длинный вариант: content:encoded обычно полнее description.
        values = [_str(c.get("value")) for c in contents if hasattr(c, "get")]
        content_html = max((v for v in values if v), key=len, default=None)

    tags: list[str] = []
    for tag in entry.get("tags") or []:
        term = _str(tag.get("term")) if hasattr(tag, "get") else None
        if term and term not in tags:
            tags.append(term)

    link = _str(entry.get("link"))
    if link and base_url:
        link = urljoin(base_url, link)

    return RawEntry(
        guid=_str(entry.get("id")),
        link=link,
        title=_str(entry.get("title")),
        summary_html=_str(entry.get("summary")),
        content_html=content_html,
        author=_str(entry.get("author")),
        published=_datetime(entry.get("published_parsed"))
        or _datetime(entry.get("updated_parsed")),
        tags=tuple(tags[:MAX_TAGS]),
    )


def parse_feed(
    content: bytes, *, base_url: str | None = None, content_type: str | None = None
) -> ParsedFeed:
    """`base_url` — итоговый URL ответа (для относительных ссылок), `content_type` — из ответа.

    base_url намеренно не передаётся в feedparser (content-location): тогда он «резолвит» и
    <guid> как относительную ссылку («post-1001» → «https://site/post-1001»), искажая guid.
    Относительные `link` резолвятся здесь через urljoin.

    Без Content-Type feedparser ставит bozo=NonXMLContentType на любую корректную ленту,
    поэтому при отсутствии типа подставляется application/xml.
    """
    headers = {"content-type": content_type or "application/xml"}
    parsed: Any = feedparser.parse(content, response_headers=headers)

    entries = [_entry(e, base_url) for e in parsed.get("entries", [])]
    version = _str(parsed.get("version"))
    bozo_exc = parsed.get("bozo_exception") if parsed.get("bozo") else None
    bozo_text = f"{type(bozo_exc).__name__}: {bozo_exc}" if bozo_exc else None

    if not entries:
        # feedparser определяет версию и у обрезанного XML, поэтому bozo без записей — ошибка,
        # а «пустая лента» — только корректный XML без записей.
        if bozo_text:
            raise FetchError("parse_error", bozo_text)
        if not version:
            raise FetchError("not_a_feed", "response is not an RSS/Atom feed")

    feed: Any = parsed.get("feed", {})
    return ParsedFeed(
        format=version or "unknown",
        title=_str(feed.get("title")),
        link=_str(feed.get("link")),
        language=_str(feed.get("language")),
        entries=entries,
        warning=bozo_text,
    )
