"""Движок правил block/keep (FR-020…FR-023). Чистые функции без I/O.

Порядок (как в Miniflux): global block → source block → global keep → source keep.
- совпало block-правило → запись скрыта (blocked_reason=rule);
- есть применимые keep-правила и ни одно не совпало → скрыта (blocked_reason=no_keep_match).
Alert-правила обрабатываются отдельно (итерация 2, FR-080).

Регулярные выражения — RE2 (google-re2): линейное время, без катастрофического перебора (FR-022).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import re2

Operator = Literal["contains", "not_contains", "equals", "regex", "gte", "lte", "in"]
FieldKind = Literal["text", "list", "number"]

ARTICLE_FIELDS: dict[str, FieldKind] = {
    "title": "text",
    "url": "text",
    "content": "text",
    "author": "text",
    "category": "text",
    "source_name": "text",
    "language": "text",
    "tags": "list",
    "relevance_score": "number",
}
JOB_FIELDS: dict[str, FieldKind] = {
    "title": "text",
    "company": "text",
    "description": "text",
    "location": "text",
    "remote": "text",
    "seniority": "text",
    "language": "text",
    "tech_stack": "list",
    "salary_min_usd": "number",
}
FIELDS_BY_TARGET: dict[str, dict[str, FieldKind]] = {"article": ARTICLE_FIELDS, "job": JOB_FIELDS}

OPERATORS_BY_KIND: dict[FieldKind, frozenset[str]] = {
    "text": frozenset({"contains", "not_contains", "equals", "regex", "in"}),
    "list": frozenset({"contains", "not_contains", "equals", "regex", "in"}),
    "number": frozenset({"equals", "gte", "lte"}),
}

MAX_REGEX_LENGTH = 500
MAX_REGEX_INPUT = 20_000


class RuleValidationError(ValueError):
    """Ошибка в определении правила; `loc` — путь к полю для ответа 422."""

    def __init__(self, message: str, loc: tuple[str | int, ...] = ()) -> None:
        super().__init__(message)
        self.loc = loc


def _compile_regex(pattern: str) -> Any:
    options = re2.Options()
    options.log_errors = False
    return re2.compile(pattern, options)


@dataclass(frozen=True)
class CompiledCondition:
    field: str
    kind: FieldKind
    operator: str
    text: str | None = None
    values: tuple[str, ...] = ()
    number: float | None = None
    pattern: Any = None


@dataclass(frozen=True)
class CompiledRule:
    id: int
    name: str
    type: str  # block | keep | alert
    scope: str  # global | source
    source_id: int | None
    match: str  # all | any
    conditions: tuple[CompiledCondition, ...]


def compile_condition(
    raw: dict[str, Any], target: str = "article", index: int = 0
) -> CompiledCondition:
    """Проверяет совместимость поля, оператора и значения; компилирует regex."""
    loc_base: tuple[str | int, ...] = ("conditions", index)
    fields = FIELDS_BY_TARGET[target]
    field = raw.get("field")
    operator = raw.get("operator")
    value = raw.get("value")
    if field not in fields:
        raise RuleValidationError(f"unknown field {field!r} for {target}", (*loc_base, "field"))
    kind = fields[field]
    if operator not in OPERATORS_BY_KIND[kind]:
        allowed = ", ".join(sorted(OPERATORS_BY_KIND[kind]))
        raise RuleValidationError(
            f"operator {operator!r} is not allowed for field {field!r} (allowed: {allowed})",
            (*loc_base, "operator"),
        )
    value_loc = (*loc_base, "value")

    if operator in ("gte", "lte") or (kind == "number" and operator == "equals"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise RuleValidationError(f"operator {operator!r} requires a number", value_loc)
        return CompiledCondition(field, kind, operator, number=float(value))

    if operator == "in":
        if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
            raise RuleValidationError(
                "operator 'in' requires a non-empty list of strings", value_loc
            )
        return CompiledCondition(field, kind, operator, values=tuple(v.lower() for v in value))

    if not isinstance(value, str) or not value:
        raise RuleValidationError(f"operator {operator!r} requires a non-empty string", value_loc)

    if operator == "regex":
        if len(value) > MAX_REGEX_LENGTH:
            raise RuleValidationError(f"regex longer than {MAX_REGEX_LENGTH} chars", value_loc)
        try:
            pattern = _compile_regex(value)
        except Exception as exc:  # re2.error и др.
            raise RuleValidationError(f"invalid regex (RE2 syntax): {exc}", value_loc) from exc
        return CompiledCondition(field, kind, operator, text=value, pattern=pattern)

    return CompiledCondition(field, kind, operator, text=value.lower())


def compile_rule(
    *,
    rule_id: int,
    name: str,
    type: str,
    scope: str,
    source_id: int | None,
    match: str,
    conditions: Sequence[dict[str, Any]],
    target: str = "article",
) -> CompiledRule:
    if not conditions:
        raise RuleValidationError("rule needs at least one condition", ("conditions",))
    if scope == "source" and source_id is None:
        raise RuleValidationError("scope 'source' requires source_id", ("source_id",))
    compiled = tuple(compile_condition(c, target, i) for i, c in enumerate(conditions))
    return CompiledRule(rule_id, name, type, scope, source_id, match, compiled)


# ------------------------------------------------------------------------ вычисление


@dataclass(frozen=True)
class ArticleFacts:
    source_id: int
    title: str
    url: str
    content: str
    author: str | None
    category: str
    tags: tuple[str, ...]
    source_name: str
    language: str | None
    relevance_score: int

    def value(self, field: str) -> str | tuple[str, ...] | float:
        if field == "tags":
            return self.tags
        if field == "relevance_score":
            return float(self.relevance_score)
        raw = getattr(self, field)
        return raw if isinstance(raw, str) else ""


def _text_matches(condition: CompiledCondition, text: str) -> bool:
    lowered = text.lower()
    op = condition.operator
    if op == "contains":
        return condition.text is not None and condition.text in lowered
    if op == "not_contains":
        return condition.text is not None and condition.text not in lowered
    if op == "equals":
        return lowered.strip() == condition.text
    if op == "in":
        return lowered.strip() in condition.values
    if op == "regex":
        return condition.pattern.search(text[:MAX_REGEX_INPUT]) is not None
    return False


def condition_matches(condition: CompiledCondition, facts: ArticleFacts) -> bool:
    value = facts.value(condition.field)
    if condition.kind == "number":
        number = float(value) if isinstance(value, int | float) else 0.0
        target = condition.number if condition.number is not None else 0.0
        if condition.operator == "gte":
            return number >= target
        if condition.operator == "lte":
            return number <= target
        return number == target
    if condition.kind == "list":
        items = value if isinstance(value, tuple) else ()
        if condition.operator == "not_contains":
            return not any(condition.text and condition.text in i.lower() for i in items)
        if condition.operator == "regex":
            return _text_matches(condition, " ".join(items))
        return any(_text_matches(condition, i) for i in items)
    return _text_matches(condition, value if isinstance(value, str) else "")


def rule_matches(rule: CompiledRule, facts: ArticleFacts) -> bool:
    results = (condition_matches(c, facts) for c in rule.conditions)
    return all(results) if rule.match == "all" else any(results)


def rule_applies_to(rule: CompiledRule, source_id: int) -> bool:
    return rule.scope == "global" or rule.source_id == source_id


@dataclass(frozen=True)
class Decision:
    visibility: Literal["visible", "blocked"]
    blocked_reason: Literal["rule", "no_keep_match"] | None = None
    blocked_by_rule_id: int | None = None
    hits: tuple[tuple[int, str], ...] = ()  # (rule_id, action) — для rule_hit


def decide(facts: ArticleFacts, rules: Sequence[CompiledRule]) -> Decision:
    applicable = [r for r in rules if rule_applies_to(r, facts.source_id)]
    ordered_blocks = [r for r in applicable if r.type == "block" and r.scope == "global"] + [
        r for r in applicable if r.type == "block" and r.scope == "source"
    ]
    for rule in ordered_blocks:
        if rule_matches(rule, facts):
            return Decision("blocked", "rule", rule.id, ((rule.id, "block"),))

    keeps = [r for r in applicable if r.type == "keep" and r.scope == "global"] + [
        r for r in applicable if r.type == "keep" and r.scope == "source"
    ]
    if not keeps:
        return Decision("visible")
    matched = tuple((r.id, "keep") for r in keeps if rule_matches(r, facts))
    if matched:
        return Decision("visible", hits=matched)
    return Decision("blocked", "no_keep_match")
