"""GET /api/v1/articles — лента (FR-040, сквозной срез).

Реализованы фильтры category, source_id, include_duplicates и курсорная пагинация.
Остальные фильтры спецификации (tag, is_read, q, …) — в части 4 итерации 1.
"""

import base64
import binascii
import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import aliased
from sqlmodel import col, select

from app.api.deps import SessionDep, UserIdDep
from app.core.errors import ApiError
from app.db.models import Article, ArticleState, Source
from app.schemas.articles import ArticleCategory, ArticleListItem, ArticlePage, SourceRef

router = APIRouter(tags=["articles"])

DEFAULT_LIMIT = 30
MAX_LIMIT = 100


def encode_cursor(published_at: datetime, article_id: int) -> str:
    raw = json.dumps({"p": published_at.isoformat(), "i": article_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        published = datetime.fromisoformat(data["p"])
        article_id = int(data["i"])
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ApiError(400, "bad_request", "Invalid cursor") from exc
    if published.tzinfo is None:
        raise ApiError(400, "bad_request", "Invalid cursor")
    return published, article_id


@router.get("/articles", response_model=ArticlePage, summary="Лента статей")
def list_articles(
    session: SessionDep,
    user_id: UserIdDep,
    category: ArticleCategory | None = None,
    source_id: Annotated[list[int] | None, Query()] = None,
    include_duplicates: bool = False,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> ArticlePage:
    duplicate = aliased(Article)
    duplicates_count = (
        select(func.count())
        .select_from(duplicate)
        .where(duplicate.duplicate_of_id == Article.id)
        .correlate(Article)
        .scalar_subquery()
    )
    stmt = (
        select(Article, Source.name, ArticleState, duplicates_count)
        .join(Source, col(Source.id) == col(Article.source_id))
        .outerjoin(
            ArticleState,
            and_(
                col(ArticleState.article_id) == col(Article.id),
                col(ArticleState.user_id) == user_id,
            ),
        )
        .where(
            Source.user_id == user_id,
            Article.visibility == "visible",
            or_(col(ArticleState.is_hidden).is_(None), col(ArticleState.is_hidden).is_(False)),
        )
    )
    if not include_duplicates:
        stmt = stmt.where(col(Article.duplicate_of_id).is_(None))
    if category is not None:
        stmt = stmt.where(Article.category == category)
    if source_id:
        stmt = stmt.where(col(Article.source_id).in_(source_id))
    if cursor:
        published, last_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                col(Article.published_at) < published,
                and_(col(Article.published_at) == published, col(Article.id) < last_id),
            )
        )
    stmt = stmt.order_by(col(Article.published_at).desc(), col(Article.id).desc()).limit(limit + 1)

    rows = session.exec(stmt).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    items: list[ArticleListItem] = []
    for article, source_name, state, dup_count in rows:
        if article.id is None:
            continue
        items.append(
            ArticleListItem(
                id=article.id,
                title=article.title,
                url=article.url,
                source=SourceRef(id=article.source_id, name=source_name),
                published_at=article.published_at,
                category=article.category,  # type: ignore[arg-type]  # CHECK в БД
                # Выжимки появятся в итерации 2 (FR-050); до этого — исходный excerpt.
                summary_status="skipped",
                excerpt=article.excerpt,
                is_read=bool(state and state.is_read),
                is_priority=bool(state and state.is_priority),
                duplicates_count=int(dup_count or 0),
            )
        )

    next_cursor = None
    if has_more and items:
        last = rows[-1][0]
        if last.id is not None:
            next_cursor = encode_cursor(last.published_at, last.id)
    return ArticlePage(items=items, next_cursor=next_cursor)
