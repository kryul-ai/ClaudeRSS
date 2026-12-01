"""Alembic environment.

Подключение берётся из config.attributes["connection"] (запуск из приложения)
или из Settings.database_url (CLI: `uv run alembic upgrade head`).
"""

from typing import Any, Literal

from alembic import context
from alembic.autogenerate.api import AutogenContext
from sqlalchemy import Connection
from sqlmodel import SQLModel
from sqlmodel.sql.sqltypes import AutoString

import app.db.models  # noqa: F401  # регистрирует таблицы в metadata
from app.core.config import get_settings
from app.db.engine import create_db_engine
from app.db.types import UTCDateTime

target_metadata = SQLModel.metadata


def _render_item(
    type_: str, obj: Any, autogen_context: AutogenContext
) -> str | Literal[False]:
    """Автоген пишет стандартные типы SQLAlchemy: миграции не зависят от кода приложения."""
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    if type_ == "type" and isinstance(obj, AutoString):
        return "sa.String()"
    return False


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # ALTER TABLE в SQLite
        compare_type=True,
        render_item=_render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if isinstance(connection, Connection):
        _run(connection)
        return
    engine = create_db_engine(get_settings().database_url)
    with engine.begin() as conn:
        _run(conn)
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline-режим миграций не поддерживается")
run_migrations_online()
