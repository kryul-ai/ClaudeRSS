"""Схема БД: миграции ≡ модели, ограничения §6.5, UTC-время."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError, StatementError
from sqlmodel import Session, SQLModel, select

from app.core.config import Settings
from app.db.engine import create_db_engine
from app.db.migrate import upgrade_to_head
from app.db.models import (
    OWNER_USER_ID,
    Article,
    ArticleState,
    FetchRun,
    Rule,
    RuleHit,
    Source,
)

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    eng = create_db_engine(settings.database_url)
    upgrade_to_head(eng)
    yield eng
    eng.dispose()


def _source(**overrides: object) -> Source:
    values: dict[str, object] = {
        "name": "Example",
        "url": "https://example.com/feed",
        "canonical_url": "https://example.com/feed",
        "category": "ai",
    }
    values.update(overrides)
    return Source.model_validate(values)


def _article(source_id: int, **overrides: object) -> Article:
    values: dict[str, object] = {
        "source_id": source_id,
        "guid": "g-1",
        "url": "https://example.com/a",
        "canonical_url": "https://example.com/a",
        "title": "Title",
        "title_normalized": "title",
        "excerpt": "text",
        "content_hash": "h",
        "simhash": -1,
        "category": "ai",
        "published_at": NOW,
        "fetched_at": NOW,
    }
    values.update(overrides)
    return Article.model_validate(values)


@pytest.mark.req("NFR-017")
def test_migrations_match_models(engine: Engine) -> None:
    with engine.connect() as conn:
        diff = compare_metadata(
            MigrationContext.configure(conn, opts={"compare_type": True}), SQLModel.metadata
        )
    assert diff == []


def test_utc_datetime_roundtrip_is_aware(engine: Engine) -> None:
    moscow = timezone(timedelta(hours=3))
    with Session(engine) as session:
        src = _source(last_success_at=datetime(2026, 12, 2, 13, 0, tzinfo=moscow))
        session.add(src)
        session.commit()
        session.expire_all()
        loaded = session.exec(select(Source)).one()

    assert loaded.last_success_at == datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    assert loaded.last_success_at is not None and loaded.last_success_at.tzinfo is UTC
    assert loaded.user_id == OWNER_USER_ID


def test_naive_datetime_is_rejected(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(_source(last_success_at=datetime(2026, 12, 2, 10, 0)))
        with pytest.raises(StatementError, match="naive datetime"):
            session.commit()


@pytest.mark.parametrize(
    "overrides",
    [
        {"category": "sports"},
        {"kind": "scrape"},
        {"weight": 1.5},
        {"fetch_interval_min": 5},
        {"kind": "api", "adapter": None},
    ],
)
def test_source_check_constraints(engine: Engine, overrides: dict[str, object]) -> None:
    with Session(engine) as session:
        session.add(_source(**overrides))
        with pytest.raises(IntegrityError):
            session.commit()


def test_source_canonical_url_unique_only_among_not_deleted(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(_source(deleted_at=NOW))
        session.add(_source())
        session.commit()  # удалённый мягко источник не мешает
        session.add(_source())
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.req("FR-001")
def test_article_unique_per_source_guid(engine: Engine) -> None:
    with Session(engine) as session:
        src = _source()
        session.add(src)
        session.commit()
        assert src.id is not None
        session.add(_article(src.id))
        session.commit()
        session.add(_article(src.id, url="https://example.com/other"))
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.req("FR-004")
def test_only_one_running_fetch_per_source(engine: Engine) -> None:
    with Session(engine) as session:
        src = _source()
        session.add(src)
        session.commit()
        assert src.id is not None
        session.add(FetchRun(source_id=src.id, status="success"))
        session.add(FetchRun(source_id=src.id, status="running"))
        session.commit()
        session.add(FetchRun(source_id=src.id, status="running"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_rule_source_scope_requires_source(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(Rule(name="r", type="block", scope="source", source_id=None))
        with pytest.raises(IntegrityError):
            session.commit()


def test_rule_hit_requires_exactly_one_target(engine: Engine) -> None:
    with Session(engine) as session:
        rule = Rule(name="r", type="block")
        session.add(rule)
        session.commit()
        assert rule.id is not None
        session.add(RuleHit(rule_id=rule.id, action="block"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_deleting_article_cascades_to_state(engine: Engine) -> None:
    with Session(engine) as session:
        src = _source()
        session.add(src)
        session.commit()
        assert src.id is not None
        art = _article(src.id)
        session.add(art)
        session.commit()
        assert art.id is not None
        session.add(ArticleState(user_id=OWNER_USER_ID, article_id=art.id, is_read=True))
        session.commit()

        session.delete(art)
        session.commit()
        assert session.exec(select(ArticleState)).all() == []
