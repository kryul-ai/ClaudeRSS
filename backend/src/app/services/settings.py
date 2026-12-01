"""Пользовательские настройки (таблица `setting`, FR-045).

Сейчас поддерживается `interest_profile`; остальные ключи §4.14 будут добавлены сюда же.
"""

from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app.db.models import Article, Setting, Source
from app.scoring.cheap import InterestProfile, KeywordMatcher, ScoreInput, cheap_score

INTEREST_PROFILE_KEY = "interest_profile"
RESCORE_WINDOW = timedelta(days=7)


def get_interest_profile(session: Session, user_id: int) -> InterestProfile:
    row = session.get(Setting, (user_id, INTEREST_PROFILE_KEY))
    if row is None:
        return InterestProfile()
    return InterestProfile.model_validate(row.value)


def set_interest_profile(
    session: Session, user_id: int, profile: InterestProfile, now: datetime
) -> None:
    row = session.get(Setting, (user_id, INTEREST_PROFILE_KEY))
    value = profile.model_dump()
    if row is None:
        session.add(Setting(user_id=user_id, key=INTEREST_PROFILE_KEY, value=value, updated_at=now))
    else:
        row.value = value
        row.updated_at = now


def rescore_recent(session: Session, user_id: int, now: datetime) -> int:
    """Пересчёт дешёвого скоринга за последние 7 дней — после смены профиля интересов."""
    profile = get_interest_profile(session, user_id)
    matcher = KeywordMatcher.from_keywords(profile.keywords)
    rows = session.exec(
        select(Article, Source.weight)
        .join(Source, col(Source.id) == col(Article.source_id))
        .where(Source.user_id == user_id, col(Article.published_at) >= now - RESCORE_WINDOW)
    ).all()
    for article, weight in rows:
        score = cheap_score(
            ScoreInput(
                title=article.title,
                text=article.content_text or "",
                tags=article.feed_tags,
                source_weight=weight,
                published_at=article.published_at,
            ),
            profile,
            matcher,
            now,
        )
        article.base_score = score
        article.relevance_score = score  # до LLM-скоринга (итерация 2) итог = дешёвый
        article.updated_at = now
    return len(rows)
