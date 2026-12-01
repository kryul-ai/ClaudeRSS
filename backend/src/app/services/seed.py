"""Импорт seed-каталога источников (FR-007): при первом запуске, без дубликатов."""

import logging
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.db.models import OWNER_USER_ID, Source
from app.ingestion.normalize import canonical_url

logger = logging.getLogger(__name__)

DEFAULT_SEED_PATH = Path(__file__).resolve().parents[3] / "seed" / "sources.yaml"


class SeedSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    url: str
    kind: Literal["rss", "api"] = "rss"
    adapter: str | None = None
    category: Literal["architecture", "ai", "jobs", "other"]
    mixed_category: bool = False
    language: str | None = None
    weight: float = Field(default=0.5, ge=0, le=1)
    enabled: bool = True
    fetch_interval_min: int = Field(default=60, ge=15, le=1440)
    notes: str | None = None


class SeedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[SeedSource]


def load_seed(path: Path) -> list[SeedSource]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return SeedFile.model_validate(raw).sources


def import_seed_sources(engine: Engine, path: Path, user_id: int = OWNER_USER_ID) -> int:
    """Импорт при первом запуске: только если у пользователя нет ни одного источника, включая
    удалённые (иначе мягко удалённый seed-источник «воскресал» бы при каждом рестарте).
    Повторы по canonical_url внутри файла пропускаются. Возвращает число добавленных.

    Источники вакансий импортируются выключенными: включение требует отметки о ToS (FR-110).
    """
    seeds = load_seed(path)
    with Session(engine) as session:
        has_any = session.exec(select(Source.id).where(Source.user_id == user_id).limit(1)).first()
        if has_any is not None:
            return 0
        existing: set[str] = set()
        added = 0
        for seed in seeds:
            canon = canonical_url(seed.url)
            if canon in existing:
                continue
            existing.add(canon)
            session.add(
                Source(
                    user_id=user_id,
                    name=seed.name,
                    url=seed.url,
                    canonical_url=canon,
                    kind=seed.kind,
                    adapter=seed.adapter,
                    category=seed.category,
                    mixed_category=seed.mixed_category,
                    language=seed.language,
                    weight=seed.weight,
                    enabled=seed.enabled and seed.category != "jobs",
                    fetch_interval_min=seed.fetch_interval_min,
                    notes=seed.notes,
                )
            )
            added += 1
        session.commit()
    if added:
        logger.info("seed sources imported", extra={"added": added, "path": str(path)})
    return added
