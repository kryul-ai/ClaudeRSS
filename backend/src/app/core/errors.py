"""Ошибки в формате application/problem+json (RFC 9457), раздел 7.1 ТЗ."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.problem import Problem, ProblemErrorItem

logger = logging.getLogger(__name__)

PROBLEM_MEDIA_TYPE = "application/problem+json"
ERROR_TYPE_BASE = "https://t-rss.local/errors/"

_DEFAULT_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "unavailable",
}


class ApiError(Exception):
    """Предметная ошибка API с машинным кодом (например, `fetch_in_progress`)."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail or code)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = headers


def problem_response(
    status: int,
    code: str | None = None,
    detail: str | None = None,
    errors: list[ProblemErrorItem] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    resolved_code = code or _DEFAULT_CODES.get(status, "error")
    body = Problem(
        type=f"{ERROR_TYPE_BASE}{resolved_code}",
        title=HTTPStatus(status).phrase,
        status=status,
        code=resolved_code,
        detail=detail,
        errors=errors or [],
    )
    return JSONResponse(
        status_code=status,
        content=body.model_dump(mode="json"),
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


async def _api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ApiError):
        raise exc
    return problem_response(exc.status, exc.code, exc.detail, headers=exc.headers)


async def _http_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    detail: str | None = exc.detail if isinstance(exc.detail, str) else None
    if detail == HTTPStatus(exc.status_code).phrase:
        detail = None
    headers = dict(exc.headers) if exc.headers else None
    return problem_response(exc.status_code, detail=detail, headers=headers)


async def _validation_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    items: list[ProblemErrorItem] = []
    for err in exc.errors():
        raw: dict[str, Any] = dict(err)
        items.append(
            ProblemErrorItem(
                loc=[p for p in raw.get("loc", ()) if isinstance(p, str | int)],
                msg=str(raw.get("msg", "")),
                type=str(raw.get("type", "")),
            )
        )
    return problem_response(422, detail="Request validation failed", errors=items)


async def _unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error", exc_info=exc)
    return problem_response(500)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
