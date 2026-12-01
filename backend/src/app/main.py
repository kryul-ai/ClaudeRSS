"""Точка входа: `uv run uvicorn app.main:app`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import API_V1_PREFIX, api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.request_id import REQUEST_ID_HEADER, RequestIdMiddleware
from app.db.engine import create_db_engine
from app.db.migrate import upgrade_to_head
from app.db.models import utcnow
from app.ingestion.http import FeedFetcher, create_http_client
from app.scheduler import create_scheduler
from app.services.ingest import Ingestor, recover_interrupted_runs
from app.services.rules import seed_default_rules
from app.services.seed import import_seed_sources
from app.version import APP_VERSION

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.secret_values())
    engine = create_db_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        upgrade_to_head(engine)
        interrupted = recover_interrupted_runs(engine, utcnow())
        if interrupted:
            logger.warning("interrupted fetch runs closed", extra={"count": interrupted})
        if settings.seed_on_startup and settings.seed_path.exists():
            import_seed_sources(engine, settings.seed_path)
            seed_default_rules(engine, utcnow())  # FR-024 — после источников (arXiv keep-правило)

        http_client = create_http_client()
        fetcher = FeedFetcher(http_client, allow_private=settings.allow_private_sources)
        app.state.ingestor = Ingestor(engine, fetcher)
        if settings.scheduler_enabled:
            app.state.scheduler = create_scheduler(app.state.ingestor)
            app.state.scheduler.start()

        logger.info("startup complete", extra={"env": settings.app_env, "version": APP_VERSION})
        try:
            yield
        finally:
            if app.state.scheduler is not None:
                app.state.scheduler.shutdown(wait=False)
            await http_client.aclose()
            engine.dispose()

    is_dev = settings.app_env == "development"
    app = FastAPI(
        title="T.RSS — AI News & Jobs Aggregator API",
        version=APP_VERSION,
        lifespan=lifespan,
        openapi_url=f"{API_V1_PREFIX}/openapi.json",
        docs_url=f"{API_V1_PREFIX}/docs" if is_dev else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.scheduler = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(api_v1_router)
    return app


def __getattr__(name: str) -> FastAPI:
    # Ленивое создание `app`, чтобы импорт модуля в тестах не читал .env и не трогал БД.
    if name == "app":
        return create_app()
    raise AttributeError(name)
