"""Общие зависимости FastAPI."""

import secrets
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine
from sqlmodel import Session

from app.core.config import Settings
from app.core.errors import ApiError
from app.db.models import OWNER_USER_ID


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def get_session(engine: Annotated[Engine, Depends(get_engine)]) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def current_user_id() -> int:
    """A-01: в 1.0 один владелец без аутентификации. Сервисы получают user_id только отсюда,
    чтобы переход к нескольким пользователям менял одну функцию, а не доменный код."""
    return OWNER_USER_ID


def require_api_token(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> None:
    """NFR-024: Bearer-токен, если задан API_AUTH_TOKEN (в production задан всегда)."""
    if settings.api_auth_token is None:
        return
    expected = settings.api_auth_token.get_secret_value()
    header = request.headers.get("Authorization", "")
    scheme, _, provided = header.partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    ):
        raise ApiError(
            401,
            "unauthorized",
            "Missing or invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[Session, Depends(get_session)]
UserIdDep = Annotated[int, Depends(current_user_id)]
