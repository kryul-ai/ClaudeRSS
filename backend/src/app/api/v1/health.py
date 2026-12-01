"""GET /api/v1/health (FR-044). Секреты в ответ не попадают — только признаки «настроено»."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import col, select

from app.api.deps import SettingsDep, get_engine
from app.core.errors import problem_response
from app.db.engine import sqlite_file_path
from app.db.models import Source
from app.scheduler import scheduler_health
from app.schemas.health import (
    DbHealth,
    Health,
    LlmHealth,
    SourcesHealth,
    TelegramHealth,
)
from app.schemas.problem import Problem
from app.version import APP_VERSION

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=Health,
    summary="Состояние сервиса (без секретов)",
    responses={503: {"model": Problem, "description": "Service unavailable"}},
)
def get_health(
    request: Request,
    settings: SettingsDep,
    engine: Annotated[Engine, Depends(get_engine)],
) -> Health | JSONResponse:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("health: database unavailable")
        return problem_response(503, "unavailable", "Database unavailable")

    db_path = sqlite_file_path(settings.database_url)
    size_mb = (
        round(db_path.stat().st_size / 1_048_576, 2) if db_path and db_path.exists() else None
    )

    with engine.connect() as conn:
        counts = dict(
            conn.execute(
                select(Source.status, func.count())
                .where(col(Source.deleted_at).is_(None))
                .group_by(Source.status)
            ).all()
        )

    # Очередь LLM появится в итерации 2.
    return Health(
        status="ok",
        version=APP_VERSION,
        db=DbHealth(ok=True, size_mb=size_mb),
        scheduler=scheduler_health(request.app.state.scheduler),
        llm=LlmHealth(
            configured=settings.llm_configured,
            model=settings.llm_model,
            embedding_model=settings.llm_embedding_model,
        ),
        telegram=TelegramHealth(
            configured=settings.telegram_configured,
            jobs_chat_configured=settings.telegram_jobs_chat_id is not None,
        ),
        sources=SourcesHealth(
            ok=counts.get("ok", 0),
            degraded=counts.get("degraded", 0),
            disabled=counts.get("disabled", 0),
        ),
        summary_queue=0,
    )
