"""Структурированные JSON-логи в stdout с маскированием секретов (NFR-022, NFR-029)."""

import io
import json
import logging
import re
import sys
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from app.core.request_id import request_id_var

MASK = "***"
# Bearer-токены и токен бота в URL Telegram маскируются даже без знания значения.
_GENERIC_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s\"']+"),
    re.compile(r"(/bot)\d+:[A-Za-z0-9_-]+"),
)
_STANDARD_ATTRS = frozenset(vars(logging.makeLogRecord({})).keys()) | {
    "message",
    "asctime",
    "color_message",  # uvicorn: дубль msg с ANSI-кодами
}


class SecretMasker:
    def __init__(self, secrets: Iterable[str] = ()) -> None:
        # Длинные значения первыми, чтобы не оставлять «хвосты» при вложенных совпадениях.
        self._secrets = sorted({s for s in secrets if len(s) >= 4}, key=len, reverse=True)

    def mask(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, MASK)
        for pattern in _GENERIC_PATTERNS:
            text = pattern.sub(rf"\g<1>{MASK}", text)
        return text


class JsonFormatter(logging.Formatter):
    def __init__(self, masker: SecretMasker) -> None:
        super().__init__()
        self._masker = masker

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return self._masker.mask(json.dumps(payload, ensure_ascii=False, default=str))


def configure_logging(level: str, secrets: Iterable[str]) -> None:
    # Логи — всегда UTF-8 JSON. На Windows stdout при перенаправлении по умолчанию в cp1251.
    if isinstance(sys.stdout, io.TextIOWrapper) and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(SecretMasker(secrets)))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers[:] = []
        uv_logger.propagate = True
