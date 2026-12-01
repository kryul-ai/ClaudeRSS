"""Схема ответа GET /api/v1/health.

Соответствует components.schemas.Health в docs/spec/openapi.yaml (контрактный тест).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DbHealth(BaseModel):
    ok: bool
    size_mb: float | None = None


class SchedulerJobHealth(BaseModel):
    id: str
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_status: str | None = None


class SchedulerHealth(BaseModel):
    running: bool
    jobs: list[SchedulerJobHealth] = Field(default_factory=list)


class LlmHealth(BaseModel):
    configured: bool
    model: str | None = None
    embedding_model: str | None = None
    embeddings_fallback: bool = False
    daily_limit_reached: bool = False
    provider_quota_exhausted_until: datetime | None = None
    calls_today: int = 0
    last_error: str | None = None


class TelegramHealth(BaseModel):
    configured: bool
    jobs_chat_configured: bool = False
    last_sent_at: datetime | None = None
    last_error: str | None = None


class SourcesHealth(BaseModel):
    ok: int = 0
    degraded: int = 0
    disabled: int = 0


class Health(BaseModel):
    status: Literal["ok", "degraded", "error"]
    version: str
    db: DbHealth
    scheduler: SchedulerHealth
    llm: LlmHealth
    telegram: TelegramHealth
    sources: SourcesHealth
    summary_queue: int = 0
