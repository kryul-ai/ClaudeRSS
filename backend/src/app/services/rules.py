"""Правила пользователя: загрузка, правила по умолчанию (FR-024), статистика срабатываний."""

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, func
from sqlmodel import Session, col, select

from app.db.models import OWNER_USER_ID, Rule, RuleHit, Source
from app.ingestion.normalize import canonical_url
from app.rules.engine import CompiledRule, compile_rule

logger = logging.getLogger(__name__)

ARXIV_CS_AI_URL = "https://rss.arxiv.org/rss/cs.AI"


def compile_db_rule(rule: Rule) -> CompiledRule:
    if rule.id is None:
        raise ValueError("rule must be persisted before compiling")
    return compile_rule(
        rule_id=rule.id,
        name=rule.name,
        type=rule.type,
        scope=rule.scope,
        source_id=rule.source_id,
        match=rule.match,
        conditions=rule.conditions,
        target=rule.target,
    )


def load_active_rules(
    session: Session, user_id: int, target: str = "article"
) -> list[CompiledRule]:
    rules = session.exec(
        select(Rule).where(
            Rule.user_id == user_id,
            Rule.target == target,
            col(Rule.enabled).is_(True),
            col(Rule.type).in_(["block", "keep"]),
        )
    ).all()
    compiled: list[CompiledRule] = []
    for rule in rules:
        try:
            compiled.append(compile_db_rule(rule))
        except ValueError:  # не должно случаться: API валидирует; защищаемся от ручных правок БД
            logger.warning("invalid rule skipped", extra={"rule_id": rule.id})
    return compiled


def hits_last_7d(session: Session, rule_ids: list[int], now: datetime) -> dict[int, int]:
    if not rule_ids:
        return {}
    rows = session.exec(
        select(RuleHit.rule_id, func.count())
        .where(
            col(RuleHit.rule_id).in_(rule_ids), col(RuleHit.created_at) >= now - timedelta(days=7)
        )
        .group_by(col(RuleHit.rule_id))
    ).all()
    return {rule_id: int(count) for rule_id, count in rows}


def _default_rules(arxiv_source_id: int | None) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = [
        {
            "name": "Скрывать рекламу и вебинары",
            "type": "block",
            "scope": "global",
            "match": "all",
            "conditions": [
                {
                    "field": "title",
                    "operator": "regex",
                    "value": r"(?i)\b(sponsored|webinar|giveaway)\b",
                }
            ],
            "enabled": True,
        },
        {
            "name": "Высокая релевантность → алерт",
            "type": "alert",
            "scope": "global",
            "match": "all",
            "conditions": [{"field": "relevance_score", "operator": "gte", "value": 85}],
            "enabled": False,
        },
    ]
    if arxiv_source_id is not None:
        rules.insert(
            1,
            {
                "name": "arXiv cs.AI: только агенты, LLM, рассуждения",
                "type": "keep",
                "scope": "source",
                "source_id": arxiv_source_id,
                "match": "any",
                "conditions": [
                    {"field": "title", "operator": "contains", "value": v}
                    for v in ("agent", "LLM", "reasoning")
                ],
                "enabled": False,
            },
        )
    return rules


def seed_default_rules(engine: Engine, now: datetime, user_id: int = OWNER_USER_ID) -> int:
    """FR-024: правила-примеры при первом запуске (если у пользователя ещё нет правил)."""
    with Session(engine) as session:
        if (
            session.exec(select(Rule.id).where(Rule.user_id == user_id).limit(1)).first()
            is not None
        ):
            return 0
        arxiv_id = session.exec(
            select(Source.id).where(
                Source.user_id == user_id, Source.canonical_url == canonical_url(ARXIV_CS_AI_URL)
            )
        ).first()
        defaults = _default_rules(arxiv_id)
        for spec in defaults:
            # Валидируем тем же движком, что и правила из API: ошибка в seed видна сразу.
            compile_rule(
                rule_id=0,
                name=spec["name"],
                type=spec["type"],
                scope=spec["scope"],
                source_id=spec.get("source_id"),
                match=spec["match"],
                conditions=spec["conditions"],
            )
            session.add(
                Rule(user_id=user_id, origin="seed", created_at=now, updated_at=now, **spec)
            )
        session.commit()
    logger.info("default rules created", extra={"count": len(defaults)})
    return len(defaults)
