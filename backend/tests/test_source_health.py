from datetime import UTC, datetime, timedelta

import pytest

from app.services.source_health import after_failure, after_success, backoff_delay

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)

pytestmark = pytest.mark.req("FR-003")


def test_success_resets_errors_and_schedules_next_fetch() -> None:
    health = after_success(NOW, 60)
    assert (health.status, health.error_count) == ("ok", 0)
    assert health.next_fetch_at == NOW + timedelta(minutes=60)


@pytest.mark.parametrize(
    ("previous", "status", "errors"),
    [(0, "ok", 1), (1, "ok", 2), (2, "degraded", 3), (8, "degraded", 9), (9, "disabled", 10)],
)
def test_failure_thresholds(previous: int, status: str, errors: int) -> None:
    health = after_failure(NOW, previous, 60)
    assert (health.status, health.error_count) == (status, errors)


def test_disabled_stops_automatic_polling() -> None:
    health = after_failure(NOW, 9, 60)
    assert health.next_fetch_at is None
    assert health.disabled_reason == "auto"


@pytest.mark.parametrize(
    ("errors", "expected"),
    [
        (1, timedelta(minutes=60)),
        (2, timedelta(minutes=60)),
        (3, timedelta(minutes=120)),  # 60 × 2^(3−2)
        (4, timedelta(minutes=240)),
        (9, timedelta(hours=24)),  # 60 × 2^7 = 128 ч → ограничено 24 ч
    ],
)
def test_backoff_formula_capped_at_24h(errors: int, expected: timedelta) -> None:
    assert backoff_delay(errors, 60) == expected
