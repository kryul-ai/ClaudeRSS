"""SQLModel-модели. Нормативная схема — docs/spec/06-domain-model-and-db.md (§6.5).

Итерация 1 (часть 1): пользователь, источники, сборы, статьи, правила, настройки, вакансии.
Кластеры, выжимки, дайджесты и доставка — итерация 2. Полнотекстовый поиск (FTS5) — вместе с API
поиска в части 4 итерации 1.

Соглашения:
- перечисления — TEXT + CHECK (значения в Literal-алиасах ниже);
- время — UTCDateTime (aware UTC);
- `user_id` у владельческих данных, пользовательское состояние — в *_state (A-01).
"""

from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlmodel import Field, SQLModel

from app.db.types import UTCDateTime

OWNER_USER_ID = 1

SourceKind = Literal["rss", "api"]
SourceCategory = Literal["architecture", "ai", "jobs", "other"]
ArticleCategory = Literal["architecture", "ai", "other"]
SourceStatus = Literal["ok", "degraded", "disabled"]
DisabledReason = Literal["manual", "auto"]
FetchTrigger = Literal["schedule", "manual"]
FetchStatus = Literal["running", "success", "not_modified", "error"]
DedupLevel = Literal["L1", "L2"]
Visibility = Literal["visible", "blocked"]
BlockedReason = Literal["rule", "no_keep_match"]
RuleType = Literal["block", "keep", "alert"]
RuleTarget = Literal["article", "job"]
RuleScope = Literal["global", "source"]
RuleMatch = Literal["all", "any"]
RuleOrigin = Literal["user", "seed", "telegram_mute", "ui_mute"]
RemoteMode = Literal["remote", "hybrid", "onsite", "unknown"]
EmploymentType = Literal["full_time", "part_time", "contract", "internship", "unknown"]
Seniority = Literal["intern", "junior", "middle", "senior", "lead", "unknown"]
SalaryPeriod = Literal["hour", "month", "year"]
ExtractionStatus = Literal["not_needed", "pending", "done", "failed", "skipped"]
JobStatus = Literal["active", "expired"]


def utcnow() -> datetime:
    return datetime.now(UTC)


def _in(column: str, values: tuple[str, ...], *, nullable: bool = False) -> str:
    listed = ", ".join(f"'{v}'" for v in values)
    expr = f"{column} IN ({listed})"
    return f"{column} IS NULL OR {expr}" if nullable else expr


def _ts(*, nullable: bool = False, index: bool = False) -> Any:
    """Колонка времени. Функция, а не общий Column: Column нельзя переиспользовать."""
    return Field(default=None, sa_column=Column(UTCDateTime(), nullable=nullable, index=index))


def _created() -> Any:
    return Field(default_factory=utcnow, sa_column=Column(UTCDateTime(), nullable=False))


def _user_fk() -> Any:
    return Field(
        default=OWNER_USER_ID,
        sa_column=Column(Integer, ForeignKey("app_user.id"), nullable=False, index=True),
    )


def _json(default_factory: Any) -> Any:
    return Field(default_factory=default_factory, sa_column=Column(JSON, nullable=False))


# --------------------------------------------------------------------------- пользователь


class AppUser(SQLModel, table=True):
    __tablename__ = "app_user"

    id: int | None = Field(default=None, primary_key=True)
    display_name: str = Field(default="owner", nullable=False)
    telegram_chat_id: str | None = Field(default=None)
    created_at: datetime = _created()


# --------------------------------------------------------------------------- источники


class Source(SQLModel, table=True):
    __tablename__ = "source"
    __table_args__ = (
        CheckConstraint(_in("kind", ("rss", "api")), name="ck_source_kind"),
        CheckConstraint(
            _in("category", ("architecture", "ai", "jobs", "other")), name="ck_source_category"
        ),
        CheckConstraint(_in("status", ("ok", "degraded", "disabled")), name="ck_source_status"),
        CheckConstraint(
            _in("disabled_reason", ("manual", "auto"), nullable=True),
            name="ck_source_disabled_reason",
        ),
        CheckConstraint("weight >= 0 AND weight <= 1", name="ck_source_weight"),
        CheckConstraint(
            "fetch_interval_min >= 15 AND fetch_interval_min <= 1440", name="ck_source_interval"
        ),
        CheckConstraint("kind = 'rss' OR adapter IS NOT NULL", name="ck_source_api_adapter"),
        Index(
            "ux_source_user_canonical_url",
            "user_id",
            "canonical_url",
            unique=True,
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index("ix_source_due", "enabled", "status", "next_fetch_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = _user_fk()
    name: str
    url: str
    canonical_url: str
    kind: str = Field(default="rss")
    adapter: str | None = None
    category: str
    mixed_category: bool = False
    language: str | None = None
    weight: float = Field(default=0.5, sa_column=Column(Float, nullable=False))
    enabled: bool = True
    status: str = Field(default="ok")
    disabled_reason: str | None = None
    fetch_interval_min: int = 60
    etag: str | None = None
    last_modified: str | None = None
    last_fetched_at: datetime | None = _ts(nullable=True)
    last_success_at: datetime | None = _ts(nullable=True)
    next_fetch_at: datetime | None = _ts(nullable=True)
    error_count: int = 0
    last_error: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    last_error_at: datetime | None = _ts(nullable=True)
    tos_checked_at: datetime | None = _ts(nullable=True)
    backfill_cutoff_at: datetime | None = _ts(nullable=True)
    api_cursor: str | None = None
    notes: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = _created()
    updated_at: datetime = _created()
    deleted_at: datetime | None = _ts(nullable=True)


class FetchRun(SQLModel, table=True):
    __tablename__ = "fetch_run"
    __table_args__ = (
        CheckConstraint(_in("trigger", ("schedule", "manual")), name="ck_fetch_run_trigger"),
        CheckConstraint(
            _in("status", ("running", "success", "not_modified", "error")),
            name="ck_fetch_run_status",
        ),
        Index("ix_fetch_run_source_started", "source_id", "started_at"),
        # FR-004 AC2: одновременно не более одного идущего сбора на источник.
        Index(
            "ux_fetch_run_running",
            "source_id",
            unique=True,
            sqlite_where=text("status = 'running'"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    source_id: int = Field(
        sa_column=Column(Integer, ForeignKey("source.id", ondelete="CASCADE"), nullable=False)
    )
    trigger: str = Field(default="schedule")
    started_at: datetime = _created()
    finished_at: datetime | None = _ts(nullable=True)
    status: str = Field(default="running")
    http_status: int | None = None
    new_items: int = 0
    duplicates: int = 0
    blocked: int = 0
    skipped_old: int = 0
    duration_ms: int | None = None
    error_code: str | None = None
    error: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    warning: str | None = Field(default=None, sa_column=Column(Text, nullable=True))


# --------------------------------------------------------------------------- правила


class Rule(SQLModel, table=True):
    __tablename__ = "rule"
    __table_args__ = (
        CheckConstraint(_in("type", ("block", "keep", "alert")), name="ck_rule_type"),
        CheckConstraint(_in("target", ("article", "job")), name="ck_rule_target"),
        CheckConstraint(_in("scope", ("global", "source")), name="ck_rule_scope"),
        CheckConstraint(_in("match", ("all", "any")), name="ck_rule_match"),
        CheckConstraint(
            _in("origin", ("user", "seed", "telegram_mute", "ui_mute")), name="ck_rule_origin"
        ),
        CheckConstraint("scope = 'global' OR source_id IS NOT NULL", name="ck_rule_source_scope"),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = _user_fk()
    name: str
    type: str
    target: str = Field(default="article")
    scope: str = Field(default="global")
    source_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("source.id", ondelete="CASCADE"), nullable=True),
    )
    match: str = Field(default="all")
    conditions: list[dict[str, Any]] = _json(list)
    enabled: bool = True
    origin: str = Field(default="user")
    created_at: datetime = _created()
    updated_at: datetime = _created()


# --------------------------------------------------------------------------- статьи


class Article(SQLModel, table=True):
    __tablename__ = "article"
    __table_args__ = (
        CheckConstraint(_in("category", ("architecture", "ai", "other")), name="ck_article_cat"),
        CheckConstraint(_in("dedup_level", ("L1", "L2"), nullable=True), name="ck_article_dedup"),
        CheckConstraint(_in("visibility", ("visible", "blocked")), name="ck_article_visibility"),
        CheckConstraint(
            _in("blocked_reason", ("rule", "no_keep_match"), nullable=True),
            name="ck_article_blocked_reason",
        ),
        CheckConstraint("base_score >= 0 AND base_score <= 100", name="ck_article_base_score"),
        CheckConstraint(
            "relevance_score IS NULL OR (relevance_score >= 0 AND relevance_score <= 100)",
            name="ck_article_relevance",
        ),
        Index("ux_article_source_guid", "source_id", "guid", unique=True),
        Index("ix_article_canonical_url", "canonical_url"),
        Index("ix_article_published", "published_at"),
        Index("ix_article_content_hash", "content_hash"),
        Index("ix_article_duplicate_of", "duplicate_of_id"),
        Index("ix_article_feed", "visibility", "duplicate_of_id", "category", "published_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    source_id: int = Field(
        sa_column=Column(Integer, ForeignKey("source.id", ondelete="CASCADE"), nullable=False)
    )
    guid: str
    url: str
    canonical_url: str
    title: str
    title_normalized: str
    author: str | None = None
    content_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    excerpt: str = Field(sa_column=Column(Text, nullable=False))
    content_hash: str
    simhash: int = Field(sa_column=Column(BigInteger, nullable=False))
    feed_tags: list[str] = _json(list)
    language: str | None = None
    category: str
    published_at: datetime = Field(sa_column=Column(UTCDateTime(), nullable=False))
    published_estimated: bool = False
    fetched_at: datetime = Field(sa_column=Column(UTCDateTime(), nullable=False))
    dedup_level: str | None = None
    duplicate_of_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("article.id", ondelete="SET NULL"), nullable=True),
    )
    visibility: str = Field(default="visible")
    blocked_reason: str | None = None
    blocked_by_rule_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("rule.id", ondelete="SET NULL"), nullable=True),
    )
    base_score: int = 0
    relevance_score: int | None = None
    alert_deferred: bool = False
    created_at: datetime = _created()
    updated_at: datetime = _created()


class ArticleState(SQLModel, table=True):
    """Пользовательское состояние статьи (A-01). Нет строки = все флаги false."""

    __tablename__ = "article_state"
    __table_args__ = (Index("ix_article_state_user_flags", "user_id", "is_read", "is_hidden"),)

    user_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
        )
    )
    article_id: int = Field(
        sa_column=Column(Integer, ForeignKey("article.id", ondelete="CASCADE"), primary_key=True)
    )
    is_read: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    is_priority: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    is_hidden: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    updated_at: datetime = _created()


# --------------------------------------------------------------------------- вакансии


class Job(SQLModel, table=True):
    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint(
            _in("remote", ("remote", "hybrid", "onsite", "unknown")), name="ck_job_remote"
        ),
        CheckConstraint(
            _in("employment_type", ("full_time", "part_time", "contract", "internship", "unknown")),
            name="ck_job_employment",
        ),
        CheckConstraint(
            _in("seniority", ("intern", "junior", "middle", "senior", "lead", "unknown")),
            name="ck_job_seniority",
        ),
        CheckConstraint(
            _in("salary_period", ("hour", "month", "year"), nullable=True),
            name="ck_job_salary_period",
        ),
        CheckConstraint(
            _in("extraction_status", ("not_needed", "pending", "done", "failed", "skipped")),
            name="ck_job_extraction",
        ),
        CheckConstraint(_in("status", ("active", "expired")), name="ck_job_status"),
        CheckConstraint(_in("visibility", ("visible", "blocked")), name="ck_job_visibility"),
        Index("ix_job_dedup", "company_normalized", "title_normalized", "location_normalized"),
        Index("ix_job_feed", "status", "visibility", "published_at"),
        Index("ix_job_salary", "salary_min_usd_month"),
        Index("ix_job_seniority", "seniority"),
    )

    id: int | None = Field(default=None, primary_key=True)
    dedup_key: str = Field(sa_column=Column(String, nullable=False, index=True))
    title: str
    title_normalized: str
    company: str
    company_normalized: str
    description_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    description_hash: str
    location: str | None = None
    location_normalized: str | None = None
    remote: str = Field(default="unknown")
    remote_region: str | None = None
    employment_type: str = Field(default="unknown")
    seniority: str = Field(default="unknown")
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_min_usd_month: float | None = None
    tech_stack: list[str] = _json(list)
    field_origin: dict[str, str] = _json(dict)
    extraction_status: str = Field(default="not_needed")
    language: str | None = None
    apply_url: str | None = None
    published_at: datetime = Field(sa_column=Column(UTCDateTime(), nullable=False))
    first_seen_at: datetime = Field(sa_column=Column(UTCDateTime(), nullable=False))
    last_seen_at: datetime = Field(sa_column=Column(UTCDateTime(), nullable=False))
    status: str = Field(default="active")
    visibility: str = Field(default="visible")
    blocked_by_rule_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("rule.id", ondelete="SET NULL"), nullable=True),
    )
    relevance_score: int | None = None
    created_at: datetime = _created()
    updated_at: datetime = _created()


class JobSource(SQLModel, table=True):
    __tablename__ = "job_source"
    __table_args__ = (Index("ux_job_source_external", "source_id", "external_id", unique=True),)

    id: int | None = Field(default=None, primary_key=True)
    job_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("job.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    source_id: int = Field(
        sa_column=Column(Integer, ForeignKey("source.id", ondelete="CASCADE"), nullable=False)
    )
    external_id: str
    url: str
    first_seen_at: datetime = _created()
    last_seen_at: datetime = _created()


class JobState(SQLModel, table=True):
    __tablename__ = "job_state"

    user_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
        )
    )
    job_id: int = Field(
        sa_column=Column(Integer, ForeignKey("job.id", ondelete="CASCADE"), primary_key=True)
    )
    is_saved: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    is_hidden: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    updated_at: datetime = _created()


class RuleHit(SQLModel, table=True):
    __tablename__ = "rule_hit"
    __table_args__ = (
        CheckConstraint(_in("action", ("block", "keep", "alert")), name="ck_rule_hit_action"),
        CheckConstraint(
            "(article_id IS NULL) <> (job_id IS NULL)", name="ck_rule_hit_single_target"
        ),
        Index("ix_rule_hit_rule_created", "rule_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    rule_id: int = Field(
        sa_column=Column(Integer, ForeignKey("rule.id", ondelete="CASCADE"), nullable=False)
    )
    article_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("article.id", ondelete="CASCADE"), nullable=True, index=True
        ),
    )
    job_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("job.id", ondelete="CASCADE"), nullable=True, index=True
        ),
    )
    action: str
    created_at: datetime = _created()


# --------------------------------------------------------------------------- настройки


class Setting(SQLModel, table=True):
    __tablename__ = "setting"

    user_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
        )
    )
    key: str = Field(sa_column=Column(String, primary_key=True))
    value: Any = Field(sa_column=Column(JSON, nullable=False))
    updated_at: datetime = _created()
