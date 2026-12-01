# T.RSS — AI News & Jobs Aggregator

Self-hosted платформа: собирает RSS по архитектуре ПО и ИИ и вакансии по программированию, убирает дубли, делает AI-выжимки (Gemini) и присылает дайджесты в Telegram; веб-дашборд для чтения и управления источниками.

- Техническое задание: [docs/spec/README.md](docs/spec/README.md)
- Исследование и проверка источников: [docs/research/README.md](docs/research/README.md)
- Текущая стадия: **итерация 0 — каркас** ([план](docs/spec/09-iteration-plan.md))

## Структура

| Папка | Стек |
|---|---|
| [backend/](backend/README.md) | Python 3.12, FastAPI, SQLite (SQLModel + Alembic), uv |
| [frontend/](frontend/README.md) | Next.js 16 (App Router), TypeScript, Tailwind CSS, Lucide |
| [docs/](docs/) | ТЗ, OpenAPI-контракт, исследования |

## Быстрый старт (разработка)

Нужны: Python 3.12+ и [uv](https://docs.astral.sh/uv/), Node.js 24+.

```bash
cp .env.example .env               # секреты не коммитятся

cd backend && uv sync && uv run uvicorn app.main:app --reload    # http://localhost:8000/api/v1/health
cd frontend && npm install && npm run dev                         # http://localhost:3000
```

## Проверки перед завершением любой задачи

```bash
cd backend && uv run ruff check --fix . && uv run mypy src
cd backend && uv run pytest
cd frontend && npm run lint && npm run build
```

API-контракт меняется сначала в [docs/spec/openapi.yaml](docs/spec/openapi.yaml), затем `cd frontend && npm run gen:api`. Контрактный тест бэкенда проверяет, что реализованные эндпоинты соответствуют спецификации.
