"""Правила фильтрации (FR-020, FR-023, FR-025)."""

from datetime import timedelta

from fastapi import APIRouter, Response
from pydantic import ValidationError
from sqlmodel import col, select

from app.api.deps import SessionDep, UserIdDep
from app.core.errors import ApiError
from app.db.models import Article, Source, utcnow
from app.db.models import Rule as RuleRow
from app.rules.engine import ArticleFacts, rule_applies_to, rule_matches
from app.schemas.rules import (
    Rule,
    RuleBase,
    RuleCreate,
    RuleList,
    RuleTarget,
    RuleTestRequest,
    RuleTestResponse,
    RuleTestSample,
    RuleType,
    RuleUpdate,
)
from app.services.rules import compile_db_rule, hits_last_7d

router = APIRouter(tags=["rules"])

MAX_SAMPLES = 20


def _to_schema(row: RuleRow, hits: int) -> Rule:
    if row.id is None:
        raise ApiError(500, "internal_error")
    return Rule.model_validate(
        {
            "id": row.id,
            "name": row.name,
            "type": row.type,
            "target": row.target,
            "scope": row.scope,
            "source_id": row.source_id,
            "match": row.match,
            "conditions": row.conditions,
            "enabled": row.enabled,
            "origin": row.origin,
            "hits_7d": hits,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
    )


def _get_owned(session: SessionDep, user_id: int, rule_id: int) -> RuleRow:
    row = session.get(RuleRow, rule_id)
    if row is None or row.user_id != user_id:
        raise ApiError(404, "not_found", "Rule not found")
    return row


def _check_source(session: SessionDep, user_id: int, source_id: int | None) -> None:
    if source_id is None:
        return
    source = session.get(Source, source_id)
    if source is None or source.user_id != user_id or source.deleted_at is not None:
        raise ApiError(422, "validation_error", f"source_id {source_id} does not exist")


@router.get("/rules", response_model=RuleList, summary="Правила с числом срабатываний за 7 дней")
def list_rules(
    session: SessionDep,
    user_id: UserIdDep,
    type: RuleType | None = None,
    target: RuleTarget | None = None,
) -> RuleList:
    stmt = select(RuleRow).where(RuleRow.user_id == user_id).order_by(col(RuleRow.id))
    if type is not None:
        stmt = stmt.where(RuleRow.type == type)
    if target is not None:
        stmt = stmt.where(RuleRow.target == target)
    rows = session.exec(stmt).all()
    hits = hits_last_7d(session, [r.id for r in rows if r.id is not None], utcnow())
    return RuleList(items=[_to_schema(r, hits.get(r.id or 0, 0)) for r in rows])


@router.post("/rules", response_model=Rule, status_code=201, summary="Создать правило")
def create_rule(body: RuleCreate, session: SessionDep, user_id: UserIdDep) -> Rule:
    _check_source(session, user_id, body.source_id)
    now = utcnow()
    row = RuleRow(
        user_id=user_id,
        origin="user",
        created_at=now,
        updated_at=now,
        **body.model_dump(mode="json"),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return _to_schema(row, 0)


@router.get("/rules/{id}", response_model=Rule)
def get_rule(id: int, session: SessionDep, user_id: UserIdDep) -> Rule:
    row = _get_owned(session, user_id, id)
    return _to_schema(row, hits_last_7d(session, [id], utcnow()).get(id, 0))


@router.patch("/rules/{id}", response_model=Rule)
def update_rule(id: int, body: RuleUpdate, session: SessionDep, user_id: UserIdDep) -> Rule:
    row = _get_owned(session, user_id, id)
    changes = body.model_dump(mode="json", exclude_unset=True)
    merged = {
        "name": row.name,
        "type": row.type,
        "target": row.target,
        "scope": row.scope,
        "source_id": row.source_id,
        "match": row.match,
        "conditions": row.conditions,
        "enabled": row.enabled,
    } | changes
    if merged["scope"] == "global":
        merged["source_id"] = None
    try:
        validated = RuleBase.model_validate(merged)
    except ValidationError as exc:
        raise ApiError(422, "validation_error", str(exc.errors()[0]["msg"])) from exc
    _check_source(session, user_id, validated.source_id)
    for key, value in validated.model_dump(mode="json").items():
        setattr(row, key, value)
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return _to_schema(row, hits_last_7d(session, [id], utcnow()).get(id, 0))


@router.delete("/rules/{id}", status_code=204)
def delete_rule(id: int, session: SessionDep, user_id: UserIdDep) -> Response:
    row = _get_owned(session, user_id, id)
    session.delete(row)
    session.commit()
    return Response(status_code=204)


@router.post(
    "/rules/test",
    response_model=RuleTestResponse,
    summary="Превью правила на исторических данных (без сохранения)",
)
def test_rule(body: RuleTestRequest, session: SessionDep, user_id: UserIdDep) -> RuleTestResponse:
    """FR-025: сколько статей за `days` дней совпало бы с правилом (каноничные, без дублей)."""
    rule = body.rule
    _check_source(session, user_id, rule.source_id)
    compiled = compile_db_rule(
        RuleRow(id=0, **rule.model_dump(mode="json"))  # не сохраняется
    )
    since = utcnow() - timedelta(days=body.days)
    rows = session.exec(
        select(Article, Source.name)
        .join(Source, col(Source.id) == col(Article.source_id))
        .where(
            Source.user_id == user_id,
            col(Article.duplicate_of_id).is_(None),
            col(Article.published_at) >= since,
        )
        .order_by(col(Article.published_at).desc())
    ).all()

    count = 0
    samples: list[RuleTestSample] = []
    for article, source_name in rows:
        if not rule_applies_to(compiled, article.source_id):
            continue
        facts = ArticleFacts(
            source_id=article.source_id,
            title=article.title,
            url=article.url,
            content=article.content_text or "",
            author=article.author,
            category=article.category,
            tags=tuple(article.feed_tags),
            source_name=source_name,
            language=article.language,
            relevance_score=article.base_score,
        )
        if rule_matches(compiled, facts):
            count += 1
            if len(samples) < MAX_SAMPLES and article.id is not None:
                samples.append(
                    RuleTestSample(
                        id=article.id,
                        title=article.title,
                        source_name=source_name,
                        published_at=article.published_at,
                    )
                )
    return RuleTestResponse(match_count=count, samples=samples)
