import pytest
from alembic import command
from sqlalchemy import inspect, text

from app.core.config import Settings
from app.db.engine import create_db_engine
from app.db.migrate import alembic_config, upgrade_to_head
from app.db.models import OWNER_USER_ID


@pytest.mark.req("NFR-016")
def test_sqlite_pragmas(settings: Settings) -> None:
    engine = create_db_engine(settings.database_url)
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 5000
    engine.dispose()


@pytest.mark.req("NFR-017")
def test_migrations_create_owner_and_are_idempotent(settings: Settings) -> None:
    engine = create_db_engine(settings.database_url)
    upgrade_to_head(engine)
    upgrade_to_head(engine)  # повторный старт не ломается

    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, display_name FROM app_user")).all()
    assert [tuple(r) for r in rows] == [(OWNER_USER_ID, "owner")]
    engine.dispose()


@pytest.mark.req("NFR-017")
def test_migrations_downgrade_and_upgrade_again(settings: Settings) -> None:
    engine = create_db_engine(settings.database_url)
    upgrade_to_head(engine)

    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
    assert "app_user" not in inspect(engine).get_table_names()

    upgrade_to_head(engine)
    assert "app_user" in inspect(engine).get_table_names()
    engine.dispose()
