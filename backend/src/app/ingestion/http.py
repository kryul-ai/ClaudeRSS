"""Загрузка лент (FR-002): conditional GET, таймаут, лимит размера и редиректов, SSRF-проверка."""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin

import httpx

from app.ingestion.errors import FetchError
from app.ingestion.ssrf import Resolver, ensure_url_allowed, system_resolver
from app.version import APP_VERSION

logger = logging.getLogger(__name__)

USER_AGENT = f"T.RSS-Aggregator/{APP_VERSION} (self-hosted feed reader)"
FEED_ACCEPT = (
    "application/rss+xml, application/atom+xml, application/rdf+xml, "
    "application/xml;q=0.9, text/xml;q=0.9, application/json;q=0.8, */*;q=0.5"
)
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True)
class FetchLimits:
    timeout_s: float = 20.0
    max_bytes: int = 5 * 1024 * 1024
    max_redirects: int = 5


@dataclass(frozen=True)
class FetchResult:
    status: Literal["ok", "not_modified"]
    url: str
    final_url: str
    http_status: int
    content: bytes
    content_type: str | None
    etag: str | None
    last_modified: str | None
    duration_ms: int


def create_http_client() -> httpx.AsyncClient:
    """Один клиент на процесс: пул соединений. Редиректы обрабатывает FeedFetcher сам."""
    return httpx.AsyncClient(
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
        timeout=httpx.Timeout(20.0),
    )


class FeedFetcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        limits: FetchLimits | None = None,
        allow_private: bool = False,
        resolver: Resolver = system_resolver,
    ) -> None:
        self._client = client
        self._limits = limits or FetchLimits()
        self._allow_private = allow_private
        self._resolver = resolver

    async def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        accept: str = FEED_ACCEPT,
    ) -> FetchResult:
        started = time.monotonic()
        headers = {"Accept": accept}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        try:
            async with asyncio.timeout(self._limits.timeout_s):
                result = await self._fetch_following_redirects(url, headers, started)
        except TimeoutError as exc:
            message = f"no complete response in {self._limits.timeout_s}s"
            raise FetchError("timeout", message) from exc
        except httpx.TimeoutException as exc:
            raise FetchError("timeout", str(exc) or type(exc).__name__) from exc
        except httpx.HTTPError as exc:
            raise FetchError("network_error", str(exc) or type(exc).__name__) from exc

        logger.info(
            "feed fetched",
            extra={
                "url": url,
                "final_url": result.final_url,
                "http_status": result.http_status,
                "bytes": len(result.content),
                "duration_ms": result.duration_ms,
            },
        )
        return result

    async def _fetch_following_redirects(
        self, url: str, headers: dict[str, str], started: float
    ) -> FetchResult:
        current = url
        for _ in range(self._limits.max_redirects + 1):
            await ensure_url_allowed(
                current, allow_private=self._allow_private, resolver=self._resolver
            )
            async with self._client.stream("GET", current, headers=headers) as response:
                if response.status_code in REDIRECT_STATUSES:
                    location = response.headers.get("Location")
                    if not location:
                        raise FetchError(
                            "http_error", "redirect without Location", response.status_code
                        )
                    current = urljoin(current, location)
                    continue

                duration_ms = int((time.monotonic() - started) * 1000)
                if response.status_code == 304:
                    return self._result(url, current, response, b"", "not_modified", duration_ms)
                if response.status_code >= 400:
                    raise FetchError(
                        "http_error", f"HTTP {response.status_code}", response.status_code
                    )
                content = await self._read_limited(response)
                duration_ms = int((time.monotonic() - started) * 1000)
                return self._result(url, current, response, content, "ok", duration_ms)

        raise FetchError("too_many_redirects", f"more than {self._limits.max_redirects} redirects")

    async def _read_limited(self, response: httpx.Response) -> bytes:
        limit = self._limits.max_bytes
        declared = response.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > limit:
            raise FetchError("response_too_large", f"Content-Length {declared} > {limit}")
        chunks: list[bytes] = []
        total = 0
        # aiter_bytes отдаёт уже распакованные данные: лимит защищает и от gzip-бомб.
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > limit:
                raise FetchError("response_too_large", f"body exceeds {limit} bytes")
            chunks.append(chunk)
        return b"".join(chunks)

    @staticmethod
    def _result(
        url: str,
        final_url: str,
        response: httpx.Response,
        content: bytes,
        status: Literal["ok", "not_modified"],
        duration_ms: int,
    ) -> FetchResult:
        return FetchResult(
            status=status,
            url=url,
            final_url=final_url,
            http_status=response.status_code,
            content=content,
            content_type=response.headers.get("Content-Type"),
            etag=response.headers.get("ETag"),
            last_modified=response.headers.get("Last-Modified"),
            duration_ms=duration_ms,
        )
