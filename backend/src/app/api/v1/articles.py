"""GET /api/v1/articles — лента (FR-040).

Реализованы фильтры category, source_id, include_duplicates, visibility, min_score, сортировки
published_desc / relevance_desc и курсорная пагинация. Остальные фильтры (tag, is_read, q, …) —
в T1.8.
"""

import base64
import binascii
import json
from datetime import datetime
from typing import Annotated, Any, Literal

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
SortOrder = Literal["published_desc", "relevance_desc"]
VisibilityFilter = Literal["visible", "blocked", "hidden", "all"]


def encode_cursor(published_at: datetime, article_id: int, score: int | None = None) -> str:
    data: dict[str, Any] = {"p": published_at.isoformat(), "i": article_id}
    if score is not None:
        data["s"] = score
    raw = json.dumps(data, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, *, with_score: bool) -> tuple[datetime, int, int | None]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        published = datetime.fromisoformat(data["p"])
        article_id = int(data["i"])
        score = int(data["s"]) if with_score else None
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ApiError(400, "bad_request", "Invalid cursor") from exc
    if published.tzinfo is None:
        raise ApiError(400, "bad_request", "Invalid cursor")
    return published, article_id, score


@router.get("/articles", response_model=ArticlePage, summary="Лента статей")
def list_articles(
    session: SessionDep,
    user_id: UserIdDep,
    category: ArticleCategory | None = None,
    source_id: Annotated[list[int] | None, Query()] = None,
    include_duplicates: bool = False,
    visibility: VisibilityFilter = "visible",
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    sort: SortOrder = "published_desc",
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
    score = func.coalesce(col(Article.relevance_score), col(Article.base_score))
    is_hidden = col(ArticleState.is_hidden).is_(True)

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
        .where(Source.user_id == user_id)
    )
    if visibility == "visible":
        stmt = stmt.where(
            Article.visibility == "visible", or_(~is_hidden, col(ArticleState.is_hidden).is_(None))
        )
    elif visibility == "blocked":
        stmt = stmt.where(Article.visibility == "blocked")
    elif visibility == "hidden":
        stmt = stmt.where(is_hidden)
    if not include_duplicates:
        stmt = stmt.where(col(Article.duplicate_of_id).is_(None))
    if category is not None:
        stmt = stmt.where(Article.category == category)
    if source_id:
        stmt = stmt.where(col(Article.source_id).in_(source_id))
    if min_score is not None:
        stmt = stmt.where(score >= min_score)

    by_relevance = sort == "relevance_desc"
    if cursor:
        published, last_id, last_score = decode_cursor(cursor, with_score=by_relevance)
        after_time = or_(
            col(Article.published_at) < published,
            and_(col(Article.published_at) == published, col(Article.id) < last_id),
        )
        if by_relevance:
            stmt = stmt.where(or_(score < last_score, and_(score == last_score, after_time)))
        else:
            stmt = stmt.where(after_time)
    if by_relevance:
        stmt = stmt.order_by(score.desc(), col(Article.published_at).desc(), col(Article.id).desc())
    else:
        stmt = stmt.order_by(col(Article.published_at).desc(), col(Article.id).desc())
    stmt = stmt.limit(limit + 1)

    rows = session.exec(stmt).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    items: list[ArticleListItem] = []
    for article, source_name, state, dup_count in rows:
        if article.id is None:
            continue
        hidden = bool(state and state.is_hidden)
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
                relevance_score=article.relevance_score,
                is_read=bool(state and state.is_read),
                is_priority=bool(state and state.is_priority),
                visibility="blocked"
                if article.visibility == "blocked"
                else ("hidden" if hidden else "visible"),
                duplicates_count=int(dup_count or 0),
            )
        )

    next_cursor = None
    if has_more and rows:
        last = rows[-1][0]
        if last.id is not None:
            last_score = None
            if by_relevance:
                last_score = (
                    last.relevance_score if last.relevance_score is not None else last.base_score
                )
            next_cursor = encode_cursor(last.published_at, last.id, last_score)
    return ArticlePage(items=items, next_cursor=next_cursor)
