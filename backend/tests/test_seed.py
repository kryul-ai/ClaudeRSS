from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.core.config import Settings
from app.db.engine import create_db_engine
from app.db.migrate import upgrade_to_head
from app.db.models import Source, utcnow
from app.services.seed import DEFAULT_SEED_PATH, import_seed_sources, load_seed

pytestmark = pytest.mark.req("FR-007")


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    eng = create_db_engine(settings.database_url)
    upgrade_to_head(eng)
    yield eng
    eng.dispose()


def test_repository_seed_file_is_valid() -> None:
    seeds = load_seed(DEFAULT_SEED_PATH)
    assert len(seeds) >= 15
    assert all(s.kind == "rss" or s.adapter for s in seeds)


def test_import_creates_sources_once_and_keeps_jobs_disabled(engine: Engine) -> None:
    added = import_seed_sources(engine, DEFAULT_SEED_PATH)

    with Session(engine) as session:
        sources = session.exec(select(Source)).all()
    assert added == len(sources) == len(load_seed(DEFAULT_SEED_PATH))
    assert not any(s.enabled for s in sources if s.category == "jobs")
    assert any(s.enabled for s in sources if s.category == "ai")
    # AC1: повторный импорт не создаёт дубликатов
    assert import_seed_sources(engine, DEFAULT_SEED_PATH) == 0


def test_soft_deleted_seed_source_is_not_resurrected(engine: Engine) -> None:
    import_seed_sources(engine, DEFAULT_SEED_PATH)
    with Session(engine) as session:
        for source in session.exec(select(Source)).all():
            source.deleted_at = utcnow()
        session.commit()

    assert import_seed_sources(engine, DEFAULT_SEED_PATH) == 0


def test_invalid_seed_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("sources:\n  - name: X\n    url: https://x.test\n    category: sports\n")
    with pytest.raises(ValidationError):
        load_seed(bad)
