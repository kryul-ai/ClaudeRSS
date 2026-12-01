"""core tables: source, fetch_run, article, rule, setting, job

Revision ID: 0002_core_tables
Revises: 0001_initial
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_core_tables"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:

    op.create_table(
        "setting",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "key"),
    )
    op.create_table(
        "source",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("canonical_url", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("adapter", sa.String(), nullable=True),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("mixed_category", sa.Boolean(), nullable=False),
        sa.Column("language", sa.String(), nullable=True),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("disabled_reason", sa.String(), nullable=True),
        sa.Column("fetch_interval_min", sa.Integer(), nullable=False),
        sa.Column("etag", sa.String(), nullable=True),
        sa.Column("last_modified", sa.String(), nullable=True),
        sa.Column("last_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_fetch_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tos_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("backfill_cutoff_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("api_cursor", sa.String(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "category IN ('architecture', 'ai', 'jobs', 'other')", name="ck_source_category"
        ),
        sa.CheckConstraint(
            "disabled_reason IS NULL OR disabled_reason IN ('manual', 'auto')",
            name="ck_source_disabled_reason",
        ),
        sa.CheckConstraint("kind = 'rss' OR adapter IS NOT NULL", name="ck_source_api_adapter"),
        sa.CheckConstraint("kind IN ('rss', 'api')", name="ck_source_kind"),
        sa.CheckConstraint("status IN ('ok', 'degraded', 'disabled')", name="ck_source_status"),
        sa.CheckConstraint(
            "fetch_interval_min >= 15 AND fetch_interval_min <= 1440", name="ck_source_interval"
        ),
        sa.CheckConstraint("weight >= 0 AND weight <= 1", name="ck_source_weight"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("source", schema=None) as batch_op:
        batch_op.create_index("ix_source_due", ["enabled", "status", "next_fetch_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_source_user_id"), ["user_id"], unique=False)
        batch_op.create_index(
            "ux_source_user_canonical_url",
            ["user_id", "canonical_url"],
            unique=True,
            sqlite_where=sa.text("deleted_at IS NULL"),
        )

    op.create_table(
        "fetch_run",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("trigger", sa.String(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("new_items", sa.Integer(), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.Column("blocked", sa.Integer(), nullable=False),
        sa.Column("skipped_old", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("warning", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'success', 'not_modified', 'error')", name="ck_fetch_run_status"
        ),
        sa.CheckConstraint("trigger IN ('schedule', 'manual')", name="ck_fetch_run_trigger"),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("fetch_run", schema=None) as batch_op:
        batch_op.create_index(
            "ix_fetch_run_source_started", ["source_id", "started_at"], unique=False
        )
        batch_op.create_index(
            "ux_fetch_run_running",
            ["source_id"],
            unique=True,
            sqlite_where=sa.text("status = 'running'"),
        )

    op.create_table(
        "rule",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("target", sa.String(), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("match", sa.String(), nullable=False),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("match IN ('all', 'any')", name="ck_rule_match"),
        sa.CheckConstraint(
            "origin IN ('user', 'seed', 'telegram_mute', 'ui_mute')", name="ck_rule_origin"
        ),
        sa.CheckConstraint(
            "scope = 'global' OR source_id IS NOT NULL", name="ck_rule_source_scope"
        ),
        sa.CheckConstraint("scope IN ('global', 'source')", name="ck_rule_scope"),
        sa.CheckConstraint("target IN ('article', 'job')", name="ck_rule_target"),
        sa.CheckConstraint("type IN ('block', 'keep', 'alert')", name="ck_rule_type"),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("rule", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_rule_user_id"), ["user_id"], unique=False)

    op.create_table(
        "article",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("guid", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("canonical_url", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("title_normalized", sa.String(), nullable=False),
        sa.Column("author", sa.String(), nullable=True),
        sa.Column("content_text", sa.Text(), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(), nullable=False),
        sa.Column("simhash", sa.BigInteger(), nullable=False),
        sa.Column("feed_tags", sa.JSON(), nullable=False),
        sa.Column("language", sa.String(), nullable=True),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_estimated", sa.Boolean(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dedup_level", sa.String(), nullable=True),
        sa.Column("duplicate_of_id", sa.Integer(), nullable=True),
        sa.Column("visibility", sa.String(), nullable=False),
        sa.Column("blocked_reason", sa.String(), nullable=True),
        sa.Column("blocked_by_rule_id", sa.Integer(), nullable=True),
        sa.Column("base_score", sa.Integer(), nullable=False),
        sa.Column("relevance_score", sa.Integer(), nullable=True),
        sa.Column("alert_deferred", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "blocked_reason IS NULL OR blocked_reason IN ('rule', 'no_keep_match')",
            name="ck_article_blocked_reason",
        ),
        sa.CheckConstraint("category IN ('architecture', 'ai', 'other')", name="ck_article_cat"),
        sa.CheckConstraint(
            "dedup_level IS NULL OR dedup_level IN ('L1', 'L2')", name="ck_article_dedup"
        ),
        sa.CheckConstraint("visibility IN ('visible', 'blocked')", name="ck_article_visibility"),
        sa.CheckConstraint("base_score >= 0 AND base_score <= 100", name="ck_article_base_score"),
        sa.CheckConstraint(
            "relevance_score IS NULL OR (relevance_score >= 0 AND relevance_score <= 100)",
            name="ck_article_relevance",
        ),
        sa.ForeignKeyConstraint(["blocked_by_rule_id"], ["rule.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["duplicate_of_id"], ["article.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("article", schema=None) as batch_op:
        batch_op.create_index("ix_article_canonical_url", ["canonical_url"], unique=False)
        batch_op.create_index("ix_article_content_hash", ["content_hash"], unique=False)
        batch_op.create_index("ix_article_duplicate_of", ["duplicate_of_id"], unique=False)
        batch_op.create_index(
            "ix_article_feed",
            ["visibility", "duplicate_of_id", "category", "published_at"],
            unique=False,
        )
        batch_op.create_index("ix_article_published", ["published_at"], unique=False)
        batch_op.create_index("ux_article_source_guid", ["source_id", "guid"], unique=True)

    op.create_table(
        "job",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dedup_key", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("title_normalized", sa.String(), nullable=False),
        sa.Column("company", sa.String(), nullable=False),
        sa.Column("company_normalized", sa.String(), nullable=False),
        sa.Column("description_text", sa.Text(), nullable=True),
        sa.Column("description_hash", sa.String(), nullable=False),
        sa.Column("location", sa.String(), nullable=True),
        sa.Column("location_normalized", sa.String(), nullable=True),
        sa.Column("remote", sa.String(), nullable=False),
        sa.Column("remote_region", sa.String(), nullable=True),
        sa.Column("employment_type", sa.String(), nullable=False),
        sa.Column("seniority", sa.String(), nullable=False),
        sa.Column("salary_min", sa.Float(), nullable=True),
        sa.Column("salary_max", sa.Float(), nullable=True),
        sa.Column("salary_currency", sa.String(), nullable=True),
        sa.Column("salary_period", sa.String(), nullable=True),
        sa.Column("salary_min_usd_month", sa.Float(), nullable=True),
        sa.Column("tech_stack", sa.JSON(), nullable=False),
        sa.Column("field_origin", sa.JSON(), nullable=False),
        sa.Column("extraction_status", sa.String(), nullable=False),
        sa.Column("language", sa.String(), nullable=True),
        sa.Column("apply_url", sa.String(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("visibility", sa.String(), nullable=False),
        sa.Column("blocked_by_rule_id", sa.Integer(), nullable=True),
        sa.Column("relevance_score", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "employment_type IN ('full_time', 'part_time', 'contract', 'internship', 'unknown')",
            name="ck_job_employment",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('not_needed', 'pending', 'done', 'failed', 'skipped')",
            name="ck_job_extraction",
        ),
        sa.CheckConstraint(
            "remote IN ('remote', 'hybrid', 'onsite', 'unknown')", name="ck_job_remote"
        ),
        sa.CheckConstraint(
            "salary_period IS NULL OR salary_period IN ('hour', 'month', 'year')",
            name="ck_job_salary_period",
        ),
        sa.CheckConstraint(
            "seniority IN ('intern', 'junior', 'middle', 'senior', 'lead', 'unknown')",
            name="ck_job_seniority",
        ),
        sa.CheckConstraint("status IN ('active', 'expired')", name="ck_job_status"),
        sa.CheckConstraint("visibility IN ('visible', 'blocked')", name="ck_job_visibility"),
        sa.ForeignKeyConstraint(["blocked_by_rule_id"], ["rule.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("job", schema=None) as batch_op:
        batch_op.create_index(
            "ix_job_dedup",
            ["company_normalized", "title_normalized", "location_normalized"],
            unique=False,
        )
        batch_op.create_index(batch_op.f("ix_job_dedup_key"), ["dedup_key"], unique=False)
        batch_op.create_index("ix_job_feed", ["status", "visibility", "published_at"], unique=False)
        batch_op.create_index("ix_job_salary", ["salary_min_usd_month"], unique=False)
        batch_op.create_index("ix_job_seniority", ["seniority"], unique=False)

    op.create_table(
        "article_state",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        sa.Column("is_priority", sa.Boolean(), nullable=False),
        sa.Column("is_hidden", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["article_id"], ["article.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "article_id"),
    )
    with op.batch_alter_table("article_state", schema=None) as batch_op:
        batch_op.create_index(
            "ix_article_state_user_flags", ["user_id", "is_read", "is_hidden"], unique=False
        )

    op.create_table(
        "job_source",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("job_source", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_job_source_job_id"), ["job_id"], unique=False)
        batch_op.create_index("ux_job_source_external", ["source_id", "external_id"], unique=True)

    op.create_table(
        "job_state",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("is_saved", sa.Boolean(), nullable=False),
        sa.Column("is_hidden", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "job_id"),
    )
    op.create_table(
        "rule_hit",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=True),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('block', 'keep', 'alert')", name="ck_rule_hit_action"),
        sa.CheckConstraint(
            "(article_id IS NULL) <> (job_id IS NULL)", name="ck_rule_hit_single_target"
        ),
        sa.ForeignKeyConstraint(["article_id"], ["article.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rule_id"], ["rule.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("rule_hit", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_rule_hit_article_id"), ["article_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_rule_hit_job_id"), ["job_id"], unique=False)
        batch_op.create_index("ix_rule_hit_rule_created", ["rule_id", "created_at"], unique=False)


def downgrade() -> None:

    with op.batch_alter_table("rule_hit", schema=None) as batch_op:
        batch_op.drop_index("ix_rule_hit_rule_created")
        batch_op.drop_index(batch_op.f("ix_rule_hit_job_id"))
        batch_op.drop_index(batch_op.f("ix_rule_hit_article_id"))

    op.drop_table("rule_hit")
    op.drop_table("job_state")
    with op.batch_alter_table("job_source", schema=None) as batch_op:
        batch_op.drop_index("ux_job_source_external")
        batch_op.drop_index(batch_op.f("ix_job_source_job_id"))

    op.drop_table("job_source")
    with op.batch_alter_table("article_state", schema=None) as batch_op:
        batch_op.drop_index("ix_article_state_user_flags")

    op.drop_table("article_state")
    with op.batch_alter_table("job", schema=None) as batch_op:
        batch_op.drop_index("ix_job_seniority")
        batch_op.drop_index("ix_job_salary")
        batch_op.drop_index("ix_job_feed")
        batch_op.drop_index(batch_op.f("ix_job_dedup_key"))
        batch_op.drop_index("ix_job_dedup")

    op.drop_table("job")
    with op.batch_alter_table("article", schema=None) as batch_op:
        batch_op.drop_index("ux_article_source_guid")
        batch_op.drop_index("ix_article_published")
        batch_op.drop_index("ix_article_feed")
        batch_op.drop_index("ix_article_duplicate_of")
        batch_op.drop_index("ix_article_content_hash")
        batch_op.drop_index("ix_article_canonical_url")

    op.drop_table("article")
    with op.batch_alter_table("rule", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_rule_user_id"))

    op.drop_table("rule")
    with op.batch_alter_table("fetch_run", schema=None) as batch_op:
        batch_op.drop_index("ux_fetch_run_running", sqlite_where=sa.text("status = 'running'"))
        batch_op.drop_index("ix_fetch_run_source_started")

    op.drop_table("fetch_run")
    with op.batch_alter_table("source", schema=None) as batch_op:
        batch_op.drop_index(
            "ux_source_user_canonical_url", sqlite_where=sa.text("deleted_at IS NULL")
        )
        batch_op.drop_index(batch_op.f("ix_source_user_id"))
        batch_op.drop_index("ix_source_due")

    op.drop_table("source")
    op.drop_table("setting")
