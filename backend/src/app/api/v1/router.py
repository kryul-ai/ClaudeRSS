from fastapi import APIRouter, Depends

from app.api.deps import require_api_token
from app.api.v1 import articles, health, rules, settings

API_V1_PREFIX = "/api/v1"

# /health открыт без токена (healthcheck Docker, NFR-031).
public_router = APIRouter()
public_router.include_router(health.router)

# Все остальные ресурсы — только с токеном (NFR-024). Роутеры итерации 1 подключаются сюда.
protected_router = APIRouter(dependencies=[Depends(require_api_token)])
protected_router.include_router(articles.router)
protected_router.include_router(rules.router)
protected_router.include_router(settings.router)

api_v1_router = APIRouter(prefix=API_V1_PREFIX)
api_v1_router.include_router(public_router)
api_v1_router.include_router(protected_router)
