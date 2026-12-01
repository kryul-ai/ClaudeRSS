"""Фоновые задачи (APScheduler 3.x, AsyncIOScheduler).

A-29: в итерации 1 — только сбор источников; остальные задачи §6.7 — в итерации 4.
"""

from datetime import UTC, datetime
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.defaults import SCHEDULER_TICK_SECONDS
from app.schemas.health import SchedulerHealth, SchedulerJobHealth
from app.services.ingest import Ingestor

FETCH_JOB_ID = "fetch_due_sources"


def create_scheduler(ingestor: Ingestor) -> Any:
    scheduler = AsyncIOScheduler(timezone=UTC)
    scheduler.add_job(
        ingestor.ingest_due,
        "interval",
        seconds=SCHEDULER_TICK_SECONDS,
        id=FETCH_JOB_ID,
        next_run_time=datetime.now(UTC),  # первый цикл сразу после старта
        coalesce=True,
        max_instances=1,
        misfire_grace_time=SCHEDULER_TICK_SECONDS,
    )
    return scheduler


def scheduler_health(scheduler: Any | None) -> SchedulerHealth:
    if scheduler is None:
        return SchedulerHealth(running=False)
    jobs = [
        SchedulerJobHealth(id=str(job.id), next_run_at=job.next_run_time)
        for job in scheduler.get_jobs()
    ]
    return SchedulerHealth(running=bool(scheduler.running), jobs=jobs)
