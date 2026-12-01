"""Защита от SSRF (NFR-023): только http/https и только публичные адреса после DNS-резолва.

Известное ограничение: между проверкой и подключением httpx резолвит имя заново (DNS rebinding).
Для self-hosted инструмента одного владельца риск принят; при необходимости — подключение по
проверенному IP через собственный транспорт.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from app.ingestion.errors import FetchError

Resolver = Callable[[str, int], Awaitable[list[str]]]
ALLOWED_SCHEMES = frozenset({"http", "https"})


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # отбросить scope id IPv6
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def ensure_url_allowed(
    url: str, *, allow_private: bool, resolver: Resolver = system_resolver
) -> None:
    parts = urlsplit(url)
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise FetchError("invalid_url", f"unsupported scheme: {parts.scheme or '<none>'}")
    host = parts.hostname
    if not host:
        raise FetchError("invalid_url", "URL has no host")
    if allow_private:
        return

    try:
        port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    except ValueError as exc:
        raise FetchError("invalid_url", f"bad port: {exc}") from exc

    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            addresses = await resolver(host, port)
        except OSError as exc:
            raise FetchError("dns_error", f"cannot resolve {host}: {exc}") from exc
    if not addresses:
        raise FetchError("dns_error", f"no addresses for {host}")

    blocked = [a for a in addresses if not is_public_ip(a)]
    if blocked:
        raise FetchError("forbidden_address", f"{host} resolves to non-public address {blocked[0]}")
