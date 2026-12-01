"""GET/PUT /api/v1/settings (FR-045). Пока — профиль интересов; остальные ключи §4.14 — позже."""

import logging

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.api.deps import SessionDep, UserIdDep
from app.db.models import utcnow
from app.scoring.cheap import InterestProfile
from app.services.settings import get_interest_profile, rescore_recent, set_interest_profile

logger = logging.getLogger(__name__)

router = APIRouter(tags=["settings"])


class Settings(BaseModel):
    interest_profile: InterestProfile


class SettingsUpdate(BaseModel):
    """Неизвестные/ещё не поддерживаемые ключи отклоняются (422), а не игнорируются молча."""

    model_config = ConfigDict(extra="forbid")

    interest_profile: InterestProfile | None = None


@router.get("/settings", response_model=Settings, summary="Настройки")
def get_settings(session: SessionDep, user_id: UserIdDep) -> Settings:
    return Settings(interest_profile=get_interest_profile(session, user_id))


@router.put(
    "/settings",
    response_model=Settings,
    summary="Обновить настройки (переданные ключи заменяются)",
)
def put_settings(body: SettingsUpdate, session: SessionDep, user_id: UserIdDep) -> Settings:
    now = utcnow()
    if body.interest_profile is not None:
        set_interest_profile(session, user_id, body.interest_profile, now)
        session.flush()
        rescored = rescore_recent(session, user_id, now)
        logger.info("interest profile updated", extra={"rescored_articles": rescored})
    session.commit()
    return Settings(interest_profile=get_interest_profile(session, user_id))
