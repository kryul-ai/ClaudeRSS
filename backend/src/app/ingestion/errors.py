"""Ошибки сбора. Код (`code`) сохраняется в fetch_run.error_code (§6.5)."""

from typing import Literal

FetchErrorCode = Literal[
    "invalid_url",
    "forbidden_address",
    "dns_error",
    "timeout",
    "network_error",
    "too_many_redirects",
    "response_too_large",
    "http_error",
    "parse_error",
    "not_a_feed",
]


class FetchError(Exception):
    def __init__(self, code: FetchErrorCode, message: str, http_status: int | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code: FetchErrorCode = code
        self.message = message
        self.http_status = http_status
