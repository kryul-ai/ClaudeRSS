# T.RSS backend

FastAPI + SQLite (SQLModel/Alembic) + APScheduler. Только JSON REST API (`/api/v1`). Требования — [`docs/spec`](../docs/spec/README.md).

## Запуск (разработка)

```bash
cd backend
uv sync
cp ../.env.example ../.env        # заполнить при необходимости
uv run uvicorn app.main:app --reload
```

- API: http://localhost:8000/api/v1/health
- OpenAPI: http://localhost:8000/api/v1/openapi.json, Swagger UI (только `APP_ENV=development`): http://localhost:8000/api/v1/docs

Миграции применяются автоматически при старте. Вручную: `uv run alembic upgrade head` (конфиг — `alembic.ini`).

## Проверки (обязательны перед завершением задачи)

```bash
uv run ruff check --fix . && uv run mypy src
uv run pytest
```

## Структура

```
src/app/
  main.py            # create_app(): middleware, обработчики ошибок, роутеры, lifespan
  core/              # config (pydantic-settings), logging (JSON, маскирование секретов), errors (RFC 9457), request_id
  db/                # engine (SQLite WAL), модели SQLModel, migrations (Alembic)
  api/               # deps (current_user, токен API), v1/* роутеры
  schemas/           # Pydantic-схемы запросов/ответов
seed/sources.yaml    # стартовый каталог источников (FR-007)
tests/               # pytest; внешняя сеть запрещена (pytest-socket)
```
