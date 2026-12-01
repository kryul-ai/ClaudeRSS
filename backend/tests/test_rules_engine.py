import time
from typing import Any

import pytest

from app.rules.engine import (
    ArticleFacts,
    CompiledRule,
    RuleValidationError,
    compile_condition,
    compile_rule,
    condition_matches,
    decide,
)

pytestmark = pytest.mark.req("FR-021")

SOURCE = 7
OTHER_SOURCE = 8


def facts(title: str = "Kafka in production", **overrides: Any) -> ArticleFacts:
    values: dict[str, Any] = {
        "source_id": SOURCE,
        "title": title,
        "url": "https://blog.test/kafka",
        "content": "Event streaming at scale",
        "author": "Jane",
        "category": "architecture",
        "tags": ("streaming", "Kafka"),
        "source_name": "Example Blog",
        "language": "en",
        "relevance_score": 40,
    }
    values.update(overrides)
    return ArticleFacts(**values)


def rule(
    rule_id: int,
    type: str,
    value: str,
    *,
    scope: str = "global",
    source_id: int | None = None,
    field: str = "title",
    operator: str = "contains",
) -> CompiledRule:
    return compile_rule(
        rule_id=rule_id,
        name=f"r{rule_id}",
        type=type,
        scope=scope,
        source_id=source_id,
        match="all",
        conditions=[{"field": field, "operator": operator, "value": value}],
    )


# --- таблица решений block/keep × global/source (TC-011) ------------------------------------


@pytest.mark.parametrize(
    ("rules", "expected", "reason", "by"),
    [
        ([], "visible", None, None),
        ([rule(1, "block", "kafka")], "blocked", "rule", 1),
        ([rule(1, "block", "rust")], "visible", None, None),
        ([rule(1, "block", "kafka", scope="source", source_id=SOURCE)], "blocked", "rule", 1),
        (
            [rule(1, "block", "kafka", scope="source", source_id=OTHER_SOURCE)],
            "visible",
            None,
            None,
        ),
        ([rule(1, "keep", "kafka")], "visible", None, None),
        ([rule(1, "keep", "rust")], "blocked", "no_keep_match", None),
        ([rule(1, "keep", "rust", scope="source", source_id=OTHER_SOURCE)], "visible", None, None),
        (
            [rule(1, "keep", "rust", scope="source", source_id=SOURCE)],
            "blocked",
            "no_keep_match",
            None,
        ),
        # block важнее keep
        ([rule(1, "keep", "kafka"), rule(2, "block", "production")], "blocked", "rule", 2),
        # global block проверяется раньше source block
        (
            [
                rule(1, "block", "kafka", scope="source", source_id=SOURCE),
                rule(2, "block", "kafka"),
            ],
            "blocked",
            "rule",
            2,
        ),
        # достаточно одного совпавшего keep (глобального или источника)
        (
            [rule(1, "keep", "rust"), rule(2, "keep", "kafka", scope="source", source_id=SOURCE)],
            "visible",
            None,
            None,
        ),
        # alert-правила на видимость не влияют
        ([rule(1, "alert", "rust")], "visible", None, None),
    ],
)
def test_decision_table(
    rules: list[CompiledRule], expected: str, reason: str | None, by: int | None
) -> None:
    decision = decide(facts(), rules)
    assert (decision.visibility, decision.blocked_reason, decision.blocked_by_rule_id) == (
        expected,
        reason,
        by,
    )


@pytest.mark.req("FR-023")
def test_hits_are_recorded_for_block_and_matched_keeps() -> None:
    blocked = decide(facts(), [rule(1, "block", "kafka")])
    kept = decide(
        facts(), [rule(2, "keep", "kafka"), rule(3, "keep", "streaming", field="content")]
    )
    assert blocked.hits == ((1, "block"),)
    assert kept.hits == ((2, "keep"), (3, "keep"))


# --- операторы ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        ({"field": "title", "operator": "contains", "value": "KAFKA"}, True),
        ({"field": "title", "operator": "not_contains", "value": "kafka"}, False),
        ({"field": "category", "operator": "equals", "value": "Architecture"}, True),
        ({"field": "language", "operator": "in", "value": ["ru", "EN"]}, True),
        ({"field": "title", "operator": "regex", "value": r"(?i)\bkafka\b"}, True),
        ({"field": "title", "operator": "regex", "value": r"\bkafka\b"}, False),  # регистр
        ({"field": "tags", "operator": "equals", "value": "kafka"}, True),
        ({"field": "tags", "operator": "contains", "value": "stream"}, True),
        ({"field": "tags", "operator": "not_contains", "value": "rust"}, True),
        ({"field": "tags", "operator": "in", "value": ["rust", "streaming"]}, True),
        ({"field": "relevance_score", "operator": "gte", "value": 40}, True),
        ({"field": "relevance_score", "operator": "lte", "value": 39}, False),
        ({"field": "author", "operator": "contains", "value": "jan"}, True),
        ({"field": "source_name", "operator": "contains", "value": "example"}, True),
    ],
)
def test_operators(condition: dict[str, Any], expected: bool) -> None:
    assert condition_matches(compile_condition(condition), facts()) is expected


def test_match_any_and_all() -> None:
    conditions = [
        {"field": "title", "operator": "contains", "value": "rust"},
        {"field": "title", "operator": "contains", "value": "kafka"},
    ]
    any_rule = compile_rule(
        rule_id=1,
        name="a",
        type="block",
        scope="global",
        source_id=None,
        match="any",
        conditions=conditions,
    )
    all_rule = compile_rule(
        rule_id=2,
        name="b",
        type="block",
        scope="global",
        source_id=None,
        match="all",
        conditions=conditions,
    )
    assert decide(facts(), [any_rule]).visibility == "blocked"
    assert decide(facts(), [all_rule]).visibility == "visible"


# --- валидация (FR-020 AC1) и безопасность regex (FR-022) -------------------------------------


@pytest.mark.parametrize(
    "condition",
    [
        {"field": "title", "operator": "gte", "value": 5},  # число на тексте
        {"field": "relevance_score", "operator": "contains", "value": "x"},
        {"field": "title", "operator": "contains", "value": ""},
        {"field": "title", "operator": "in", "value": "not-a-list"},
        {"field": "relevance_score", "operator": "gte", "value": "high"},
        {"field": "company", "operator": "contains", "value": "x"},  # поле вакансий для статьи
        {"field": "title", "operator": "regex", "value": "(unclosed"},
        {"field": "title", "operator": "regex", "value": "(?<=x)y"},  # не поддерживается RE2
        {"field": "title", "operator": "regex", "value": "a" * 501},
    ],
)
def test_invalid_conditions_are_rejected(condition: dict[str, Any]) -> None:
    with pytest.raises(RuleValidationError):
        compile_condition(condition)


def test_source_scope_requires_source_id() -> None:
    with pytest.raises(RuleValidationError, match="source_id"):
        rule(1, "block", "x", scope="source", source_id=None)


@pytest.mark.req("FR-022")
def test_catastrophic_regex_runs_in_linear_time() -> None:
    # TC-013: (a+)+$ на 50 000 символов — < 100 мс
    condition = compile_condition({"field": "content", "operator": "regex", "value": "(a+)+$"})
    started = time.perf_counter()
    condition_matches(condition, facts(content="a" * 50_000 + "b"))
    assert time.perf_counter() - started < 0.1


@pytest.mark.req("FR-022")
def test_regex_input_is_truncated() -> None:
    condition = compile_condition({"field": "content", "operator": "regex", "value": "needle"})
    assert condition_matches(condition, facts(content="x" * 30_000 + "needle")) is False
