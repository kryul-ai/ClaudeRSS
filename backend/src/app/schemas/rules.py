"""Схемы правил — соответствуют RuleCondition / RuleBase / Rule / RuleTest* в openapi.yaml."""

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.rules.engine import RuleValidationError, compile_rule

RuleType = Literal["block", "keep", "alert"]
RuleTarget = Literal["article", "job"]
RuleScope = Literal["global", "source"]
RuleMatch = Literal["all", "any"]
RuleOrigin = Literal["user", "seed", "telegram_mute", "ui_mute"]
ConditionField = Literal[
    "title", "url", "content", "author", "category", "tags", "source_name", "language",
    "relevance_score", "company", "description", "location", "remote", "seniority",
    "tech_stack", "salary_min_usd",
]  # fmt: skip
Operator = Literal["contains", "not_contains", "equals", "regex", "gte", "lte", "in"]
ConditionValue = str | float | bool | list[str]


class RuleCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: ConditionField
    operator: Operator
    value: ConditionValue


def _validate(
    *,
    name: str,
    type: str,
    target: str,
    scope: str,
    source_id: int | None,
    match: str,
    conditions: list[RuleCondition],
) -> None:
    """Проверка тем же движком, что применяет правила: что сохранилось — то и сработает."""
    try:
        compile_rule(
            rule_id=0,
            name=name,
            type=type,
            scope=scope,
            source_id=source_id,
            match=match,
            conditions=[c.model_dump() for c in conditions],
            target=target,
        )
    except RuleValidationError as exc:
        raise ValueError(f"{'.'.join(str(p) for p in exc.loc) or 'rule'}: {exc}") from exc


class RuleBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    type: RuleType
    target: RuleTarget = "article"
    scope: RuleScope = "global"
    source_id: int | None = None
    match: RuleMatch = "all"
    conditions: list[RuleCondition] = Field(min_length=1, max_length=20)
    enabled: bool = True

    @model_validator(mode="after")
    def _check(self) -> Self:
        _validate(
            name=self.name,
            type=self.type,
            target=self.target,
            scope=self.scope,
            source_id=self.source_id,
            match=self.match,
            conditions=self.conditions,
        )
        return self


class RuleCreate(RuleBase):
    pass


class RuleUpdate(BaseModel):
    """Частичное обновление; итоговое правило валидируется после слияния с текущим."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: RuleType | None = None
    scope: RuleScope | None = None
    source_id: int | None = None
    match: RuleMatch | None = None
    conditions: list[RuleCondition] | None = Field(default=None, min_length=1, max_length=20)
    enabled: bool | None = None


class Rule(RuleBase):
    id: int
    origin: RuleOrigin
    hits_7d: int
    created_at: datetime
    updated_at: datetime


class RuleList(BaseModel):
    items: list[Rule]


class RuleTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: RuleBase
    days: int = Field(default=7, ge=1, le=30)


class RuleTestSample(BaseModel):
    id: int
    kind: Literal["article", "job"] = "article"
    title: str
    source_name: str
    published_at: datetime


class RuleTestResponse(BaseModel):
    match_count: int
    samples: list[RuleTestSample]
