"""Alembic environment.

Подключение берётся из config.attributes["connection"] (запуск из приложения)
или из Settings.database_url (CLI: `uv run alembic upgrade head`).
"""

from alembic import context
from sqlalchemy import Connection
from sqlmodel import SQLModel

import app.db.models  # noqa: F401  # регистрирует таблицы в metadata
from app.core.config import get_settings
from app.db.engine import create_db_engine

target_metadata = SQLModel.metadata


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # ALTER TABLE в SQLite
        compare_type=True,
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
