"""Схемы ленты — соответствуют ArticleListItem / ArticlePage в docs/spec/openapi.yaml."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ArticleCategory = Literal["architecture", "ai", "other"]
SummaryStatus = Literal["pending", "processing", "done", "failed", "skipped"]


class SourceRef(BaseModel):
    id: int
    name: str


class StoryRef(BaseModel):
    id: int
    sources_count: int


class ArticleListItem(BaseModel):
    id: int
    title: str
    url: str
    source: SourceRef
    published_at: datetime
    category: ArticleCategory
    summary_status: SummaryStatus
    summary_short: str | None = None
    excerpt: str = Field(max_length=500)
    tags: list[str] = Field(default_factory=list)
    relevance_score: int | None = None
    needs_review: bool = False
    is_read: bool = False
    is_priority: bool = False
    visibility: Literal["visible", "blocked", "hidden"] = "visible"
    duplicates_count: int = 0
    story: StoryRef | None = None


class ArticlePage(BaseModel):
    items: list[ArticleListItem]
    next_cursor: str | None
