"""SQLModel-модели. Схема — docs/spec/06-domain-model-and-db.md.

Итерация 0: только `app_user` (A-01 DECIDED: один владелец, схема готова к нескольким).
Остальные таблицы добавляются миграциями итерации 1.
"""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel

OWNER_USER_ID = 1


def utcnow() -> datetime:
    return datetime.now(UTC)


class AppUser(SQLModel, table=True):
    __tablename__ = "app_user"

    id: int | None = Field(default=None, primary_key=True)
    display_name: str = Field(default="owner", nullable=False)
    telegram_chat_id: str | None = Field(default=None)
    created_at: datetime = Field(
        default_factory=utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
