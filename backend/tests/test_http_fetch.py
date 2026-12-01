"""FeedFetcher: сеть замокана respx, DNS — фейковым резолвером (NFR-043)."""

from collections.abc import AsyncIterator

import httpx
import pytest
import respx

from app.ingestion.errors import FetchError
from app.ingestion.http import USER_AGENT, FeedFetcher, FetchLimits, create_http_client
from app.ingestion.ssrf import ensure_url_allowed, is_public_ip

PUBLIC_IP = "93.184.216.34"
FEED_URL = "https://feeds.example.com/rss"
RSS = b"<?xml version='1.0'?><rss version='2.0'><channel><title>t</title></channel></rss>"

DNS = {
    "feeds.example.com": [PUBLIC_IP],
    "mirror.example.com": [PUBLIC_IP],
    "internal.example.com": ["10.0.0.5"],
    "metadata.example.com": ["169.254.169.254"],
    "mixed.example.com": [PUBLIC_IP, "127.0.0.1"],
}


async def fake_resolver(host: str, port: int) -> list[str]:
    if host not in DNS:
        raise OSError("Name or service not known")
    return DNS[host]


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with create_http_client() as c:
        yield c


def _fetcher(client: httpx.AsyncClient, **kwargs: object) -> FeedFetcher:
    return FeedFetcher(client, resolver=fake_resolver, **kwargs)  # type: ignore[arg-type]


@pytest.mark.req("FR-002")
@respx.mock
async def test_ok_response_returns_content_and_validators(client: httpx.AsyncClient) -> None:
    route = respx.get(FEED_URL).respond(
        200, content=RSS, headers={"ETag": '"v1"', "Last-Modified": "Tue, 01 Dec 2026 10:00:00 GMT"}
    )

    result = await _fetcher(client).fetch(FEED_URL)

    assert result.status == "ok"
    assert result.content == RSS
    assert result.etag == '"v1"'
    assert result.last_modified == "Tue, 01 Dec 2026 10:00:00 GMT"
    request = route.calls.last.request
    assert request.headers["User-Agent"] == USER_AGENT
    assert "If-None-Match" not in request.headers


@pytest.mark.req("FR-002")
@respx.mock
async def test_conditional_headers_and_304(client: httpx.AsyncClient) -> None:
    route = respx.get(FEED_URL).respond(304)

    result = await _fetcher(client).fetch(FEED_URL, etag='"v1"', last_modified="Tue, 01 Dec")

    assert result.status == "not_modified"
    assert result.content == b""
    request = route.calls.last.request
    assert request.headers["If-None-Match"] == '"v1"'
    assert request.headers["If-Modified-Since"] == "Tue, 01 Dec"


@pytest.mark.req("FR-003")
@respx.mock
async def test_http_error_status(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).respond(503)
    with pytest.raises(FetchError) as info:
        await _fetcher(client).fetch(FEED_URL)
    assert info.value.code == "http_error"
    assert info.value.http_status == 503


@pytest.mark.req("FR-002")
@respx.mock
async def test_declared_content_length_over_limit(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).respond(200, content=b"x" * 10, headers={"Content-Length": "999999"})
    with pytest.raises(FetchError) as info:
        await _fetcher(client, limits=FetchLimits(max_bytes=1000)).fetch(FEED_URL)
    assert info.value.code == "response_too_large"


@pytest.mark.req("FR-002")
@respx.mock
async def test_streamed_body_over_limit_without_content_length(client: httpx.AsyncClient) -> None:
    async def body() -> AsyncIterator[bytes]:
        for _ in range(20):
            yield b"x" * 100

    respx.get(FEED_URL).respond(200, stream=body())  # type: ignore[arg-type]
    with pytest.raises(FetchError) as info:
        await _fetcher(client, limits=FetchLimits(max_bytes=1000)).fetch(FEED_URL)
    assert info.value.code == "response_too_large"


@pytest.mark.req("FR-002")
@respx.mock
async def test_redirects_are_followed_and_final_url_reported(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).respond(301, headers={"Location": "https://mirror.example.com/rss"})
    respx.get("https://mirror.example.com/rss").respond(200, content=RSS)

    result = await _fetcher(client).fetch(FEED_URL)

    assert result.final_url == "https://mirror.example.com/rss"
    assert result.url == FEED_URL


@pytest.mark.req("FR-002")
@respx.mock
async def test_relative_redirect(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).respond(302, headers={"Location": "/feed.xml"})
    respx.get("https://feeds.example.com/feed.xml").respond(200, content=RSS)

    result = await _fetcher(client).fetch(FEED_URL)
    assert result.final_url == "https://feeds.example.com/feed.xml"


@pytest.mark.req("FR-002")
@respx.mock
async def test_too_many_redirects(client: httpx.AsyncClient) -> None:
    for i in range(10):
        respx.get(f"https://feeds.example.com/r{i}").respond(
            302, headers={"Location": f"/r{i + 1}"}
        )
    with pytest.raises(FetchError) as info:
        await _fetcher(client, limits=FetchLimits(max_redirects=5)).fetch(
            "https://feeds.example.com/r0"
        )
    assert info.value.code == "too_many_redirects"


@pytest.mark.req("NFR-023")
@respx.mock
async def test_redirect_to_private_address_is_blocked(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).respond(302, headers={"Location": "http://metadata.example.com/latest"})
    internal = respx.get("http://metadata.example.com/latest").respond(200)

    with pytest.raises(FetchError) as info:
        await _fetcher(client).fetch(FEED_URL)

    assert info.value.code == "forbidden_address"
    assert not internal.called


@pytest.mark.req("NFR-023")
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/feed",
        "http://10.1.2.3/feed",
        "http://[::1]/feed",
        "http://internal.example.com/feed",
        "http://mixed.example.com/feed",
    ],
)
async def test_private_targets_are_blocked(url: str) -> None:
    with pytest.raises(FetchError) as info:
        await ensure_url_allowed(url, allow_private=False, resolver=fake_resolver)
    assert info.value.code == "forbidden_address"


@pytest.mark.req("NFR-023")
async def test_allow_private_sources_flag() -> None:
    await ensure_url_allowed("http://10.1.2.3/feed", allow_private=True, resolver=fake_resolver)


@pytest.mark.parametrize("url", ["ftp://example.com/feed", "file:///etc/passwd", "/relative"])
async def test_unsupported_urls(url: str) -> None:
    with pytest.raises(FetchError) as info:
        await ensure_url_allowed(url, allow_private=False, resolver=fake_resolver)
    assert info.value.code == "invalid_url"


async def test_unresolvable_host() -> None:
    with pytest.raises(FetchError) as info:
        await ensure_url_allowed(
            "https://nope.invalid/feed", allow_private=False, resolver=fake_resolver
        )
    assert info.value.code == "dns_error"


@pytest.mark.req("FR-002")
@respx.mock
async def test_timeout(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(FetchError) as info:
        await _fetcher(client).fetch(FEED_URL)
    assert info.value.code == "timeout"


@respx.mock
async def test_network_error(client: httpx.AsyncClient) -> None:
    respx.get(FEED_URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(FetchError) as info:
        await _fetcher(client).fetch(FEED_URL)
    assert info.value.code == "network_error"


@pytest.mark.req("NFR-023")
@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.216.34", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.5.4", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),  # noqa: S104
        ("224.0.0.1", False),
        ("::1", False),
        ("fc00::1", False),
        ("fe80::1%eth0", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:93.184.216.34", True),
    ],
)
def test_is_public_ip(address: str, public: bool) -> None:
    assert is_public_ip(address) is public
