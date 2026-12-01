"""Здоровье источника после цикла сбора (FR-003). Чистые функции."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core.defaults import MAX_BACKOFF, SOURCE_DEGRADED_AFTER, SOURCE_DISABLED_AFTER


@dataclass(frozen=True)
class HealthUpdate:
    status: str  # ok | degraded | disabled
    error_count: int
    next_fetch_at: datetime | None  # None — автоматический опрос остановлен
    disabled_reason: str | None


def after_success(now: datetime, interval_min: int) -> HealthUpdate:
    return HealthUpdate(
        status="ok",
        error_count=0,
        next_fetch_at=now + timedelta(minutes=interval_min),
        disabled_reason=None,
    )


def backoff_delay(error_count: int, interval_min: int) -> timedelta:
    """До порога — обычный интервал; с порога — interval × 2^(errors−2), не больше 24 ч."""
    interval = timedelta(minutes=interval_min)
    if error_count < SOURCE_DEGRADED_AFTER:
        return interval
    return min(interval * (1 << (error_count - 2)), MAX_BACKOFF)


def after_failure(now: datetime, previous_errors: int, interval_min: int) -> HealthUpdate:
    errors = previous_errors + 1
    if errors >= SOURCE_DISABLED_AFTER:
        return HealthUpdate(
            status="disabled", error_count=errors, next_fetch_at=None, disabled_reason="auto"
        )
    status = "degraded" if errors >= SOURCE_DEGRADED_AFTER else "ok"
    return HealthUpdate(
        status=status,
        error_count=errors,
        next_fetch_at=now + backoff_delay(errors, interval_min),
        disabled_reason=None,
    )
