"""Нормализация записей ленты (FR-006): URL, дата, текст, язык, guid, хэши.

Только чистые функции без I/O (NFR-004). Время «сейчас» передаётся явно.
"""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser
from itertools import pairwise
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.ingestion.parser import RawEntry

MAX_CONTENT_CHARS = 100_000
EXCERPT_CHARS = 500
MAX_TITLE_CHARS = 500
MAX_AUTHOR_CHARS = 200
FUTURE_TOLERANCE = timedelta(hours=1)
SIMHASH_TEXT_CHARS = 300

# ---------------------------------------------------------------------------- URL

_TRACKING_PARAMS = frozenset(
    {
        "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "twclid",
        "igshid", "ref", "ref_src", "ref_url", "_hsenc", "_hsmi", "mkt_tok", "spm",
    }
)  # fmt: skip
_TRACKING_PREFIXES = ("utm_", "mc_", "pk_")
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _is_tracking(param: str) -> bool:
    lowered = param.lower()
    return lowered in _TRACKING_PARAMS or lowered.startswith(_TRACKING_PREFIXES)


def canonical_url(url: str) -> str:
    """Каноническая форма для L1-дедупа: схема/хост в нижнем регистре, без трекинга, фрагмента,
    порта по умолчанию и завершающего «/» (кроме корня); параметры отсортированы."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    netloc = host if port in (None, _DEFAULT_PORTS.get(scheme)) else f"{host}:{port}"

    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"

    params = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k)
    ]
    query = urlencode(sorted(params))
    return urlunsplit((scheme, netloc, path, query, ""))


# ---------------------------------------------------------------------------- текст

_SKIP_TAGS = frozenset({"script", "style", "noscript", "template", "head", "svg", "iframe"})
_BLOCK_TAGS = frozenset(
    {
        "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table",
        "section", "article", "blockquote", "pre", "hr", "figure", "figcaption", "header",
        "footer", "dd", "dt",
    }
)  # fmt: skip


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._pre_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag == "pre":
            self._pre_depth += 1
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        # В HTML перевод строки в тексте — обычный пробел; значим только внутри <pre>.
        self.parts.append(data if self._pre_depth else data.replace("\r", " ").replace("\n", " "))


def html_to_text(html: str, *, max_chars: int = MAX_CONTENT_CHARS) -> str:
    """HTML → текст: без скриптов/стилей, абзацы — переводы строк, пробелы схлопнуты."""
    extractor = _TextExtractor()
    extractor.feed(html)
    extractor.close()
    lines = (" ".join(line.split()) for line in "".join(extractor.parts).split("\n"))
    text = "\n".join(line for line in lines if line)
    return text[:max_chars]


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    cut = flat[: limit - 1]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,.;:—-") + "…"


_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_TITLE_PREFIX = re.compile(
    r"^\s*(?:\[(?:video|pdf|audio|podcast)\]|\((?:video|pdf)\)|(?:show|ask|launch|tell)\s+hn\s*:)\s*",
    re.IGNORECASE,
)
_TITLE_SUFFIX = re.compile(r"\s*[\[(](?:video|pdf|audio|\d{4})[\])]\s*$", re.IGNORECASE)


def normalize_text(text: str) -> str:
    """Для хэшей и сравнения: нижний регистр, без пунктуации, схлопнутые пробелы."""
    return " ".join(_NON_WORD.sub(" ", text.lower()).replace("_", " ").split())


def normalize_title(title: str) -> str:
    previous = None
    while previous != title:  # префиксы бывают составными: "[Video] Show HN: ..."
        previous = title
        title = _TITLE_PREFIX.sub("", title)
        title = _TITLE_SUFFIX.sub("", title)
    return normalize_text(title)


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------- SimHash

_MASK64 = (1 << 64) - 1


def _feature_hash(feature: str) -> int:
    return int.from_bytes(hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest(), "big")


def simhash64(text: str) -> int:
    """64-битный SimHash по словам и биграммам. Возвращает знаковое int64 (колонка SQLite)."""
    words = normalize_text(text).split()
    features = Counter(words)
    features.update(f"{a} {b}" for a, b in pairwise(words))
    if not features:
        return 0
    vector = [0] * 64
    for feature, weight in features.items():
        h = _feature_hash(feature)
        for bit in range(64):
            vector[bit] += weight if (h >> bit) & 1 else -weight
    value = sum(1 << bit for bit in range(64) if vector[bit] > 0)
    return value - (1 << 64) if value >= 1 << 63 else value


def hamming_distance(a: int, b: int) -> int:
    return ((a & _MASK64) ^ (b & _MASK64)).bit_count()


# ---------------------------------------------------------------------------- язык


def normalize_language(code: str | None) -> str | None:
    if not code:
        return None
    primary = code.strip().lower().replace("_", "-").split("-", 1)[0]
    return primary if primary.isalpha() and 2 <= len(primary) <= 3 else None


def detect_language(text: str, fallback: str | None) -> str | None:
    """Эвристика по письменности для RU/EN (A-03). Латиница не различает языки, поэтому
    для латиницы берётся язык ленты/источника, если он не русский; иначе — en."""
    letters = [c for c in text[:3000] if c.isalpha()]
    if len(letters) < 20:
        return fallback
    cyrillic = sum("Ѐ" <= c <= "ӿ" for c in letters) / len(letters)
    if cyrillic > 0.3:
        return "ru"
    latin = sum(c.isascii() for c in letters) / len(letters)
    if latin > 0.6:
        return fallback if fallback and fallback != "ru" else "en"
    return fallback


# ---------------------------------------------------------------------------- запись


@dataclass(frozen=True)
class NormalizedEntry:
    guid: str
    url: str
    canonical_url: str
    title: str
    title_normalized: str
    author: str | None
    content_text: str
    excerpt: str
    content_hash: str
    simhash: int
    feed_tags: list[str]
    language: str | None
    published_at: datetime
    published_estimated: bool


def _looks_like_url(value: str | None) -> bool:
    return bool(value) and urlsplit(value or "").scheme in ("http", "https")


def normalize_entry(
    raw: RawEntry,
    *,
    fetched_at: datetime,
    feed_language: str | None = None,
    source_language: str | None = None,
) -> NormalizedEntry | None:
    """None — для записи без URL: её нельзя показать и дедуплицировать."""
    link = raw.link if _looks_like_url(raw.link) else None
    if link is None and _looks_like_url(raw.guid):
        link = raw.guid
    if link is None:
        return None
    canon = canonical_url(link)

    html = raw.content_html or raw.summary_html or ""
    text = html_to_text(html) if html else ""
    title = " ".join((raw.title or "").split())[:MAX_TITLE_CHARS] or (
        excerpt(text, 120) if text else canon
    )

    published, estimated = raw.published, False
    if published is None or published > fetched_at + FUTURE_TOLERANCE:
        published, estimated = fetched_at, True

    if raw.guid:
        guid = raw.guid
    else:
        guid = canon or hashlib.sha256(f"{title}|{published.isoformat()}".encode()).hexdigest()

    fallback_lang = normalize_language(feed_language) or normalize_language(source_language)
    return NormalizedEntry(
        guid=guid,
        url=link,
        canonical_url=canon,
        title=title,
        title_normalized=normalize_title(title),
        author=raw.author[:MAX_AUTHOR_CHARS] if raw.author else None,
        content_text=text,
        excerpt=excerpt(text) if text else "",
        content_hash=content_hash(text or title),
        simhash=simhash64(f"{title} {text[:SIMHASH_TEXT_CHARS]}"),
        feed_tags=list(raw.tags),
        language=detect_language(text or title, fallback_lang),
        published_at=published,
        published_estimated=estimated,
    )
