# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Проект

T.RSS — self-hosted агрегатор: собирает RSS (архитектура ПО, ИИ) и вакансии, убирает дубли, делает AI-выжимки (Gemini) и шлёт дайджесты в Telegram; веб-дашборд для чтения и управления источниками. Монорепозиторий: `backend/` (Python 3.12, FastAPI, SQLite через SQLModel + Alembic, APScheduler, uv), `frontend/` (Next.js 16 App Router, TypeScript strict, Tailwind 4), `docs/` (ТЗ и исследования, на русском).

ТЗ — источник истины: [docs/spec/README.md](docs/spec/README.md). Код и тесты ссылаются на требования по ID (`FR-xxx`, `NFR-xxx`, допущения `A-xx`); тесты помечаются `@pytest.mark.req("FR-011")`. Текущая итерация и Definition of Done — [docs/spec/09-iteration-plan.md](docs/spec/09-iteration-plan.md).

## Команды

```bash
cp .env.example .env                                   # секреты не коммитятся

# backend (из backend/)
uv sync
uv run uvicorn app.main:app --reload                   # http://localhost:8000/api/v1/health, Swagger: /api/v1/docs (только APP_ENV=development)
uv run ruff check --fix . && uv run mypy src           # mypy --strict
uv run pytest                                          # все тесты
uv run pytest tests/test_dedup_l2.py -k near_identical  # один тест
uv run alembic upgrade head                            # миграции вручную (обычно применяются при старте)

# frontend (из frontend/)
npm install && npm run dev                             # http://localhost:3000
npm run lint && npm run typecheck && npm run build
npm run gen:api                                        # перегенерировать типы API из openapi.yaml
```

Перед завершением любой задачи должны быть зелёными: ruff + mypy + pytest для бэкенда, lint + typecheck + build для фронтенда. CI (`.github/workflows/ci.yml`) дополнительно запускает gitleaks и проверяет, что `frontend/src/lib/api/schema.d.ts` совпадает с результатом `gen:api`.

## Contract-first API

1. Сначала меняется [docs/spec/openapi.yaml](docs/spec/openapi.yaml), потом код.
2. `backend/tests/test_contract.py` проверяет, что реализованный API — подмножество спецификации: путь и метод есть в спецификации, обязательные поля ответа присутствуют, лишних («тайных») полей нет. Пути с префиксом `/_test` исключены.
3. Фронтенд: после правки спецификации запустить `npm run gen:api`; `schema.d.ts` руками не править.

## Архитектура бэкенда (`backend/src/app`)

- **`main.py`: `create_app(settings)`** собирает приложение. Модульный `app` создаётся лениво через `__getattr__`, поэтому импорт в тестах не читает `.env` и не трогает БД. В lifespan выполняется по порядку: миграции Alembic до head → закрытие «зависших» `FetchRun` со статусом `running` (иначе unique-индекс навсегда заблокирует источник) → импорт `seed/sources.yaml` → создание `Ingestor` и `AsyncIOScheduler`. Engine, settings, ingestor и scheduler лежат в `app.state` и достаются через зависимости в `api/deps.py`.
- **Конвейер сбора** (`services/ingest.py`, `Ingestor`):
  1. `ingest_due` выбирает источники, у которых подошёл срок; категория `jobs` исключена, у вакансий отдельный конвейер.
  2. Фетч с ETag/Last-Modified (`ingestion/http.py`, SSRF-guard в `ingestion/ssrf.py`).
  3. Парсинг (`parser.py`) → нормализация (`normalize.py`) → backfill-фильтр.
  4. Дедупликация L1 по `canonical_url`, затем L2 (`dedup/l2.py`).
  5. Обновление здоровья источника (`services/source_health.py`, backoff).

  Сеть асинхронная, а работа с SQLite и CPU — через `asyncio.to_thread`, чтобы не блокировать event loop. Сохраняйте это разделение.
- **Дедупликация L2** (`dedup/l2.py`) — чистые функции без I/O: Jaccard по заголовку, SimHash и content_hash в окне времени. Разные числа в заголовках («1.40» и «1.41») означают разные публикации. Пересказы одного события — это L3-кластеризация, не L2.
- **Ошибки API** — только RFC 9457 `application/problem+json`: `raise ApiError(status, "machine_code", detail)` из `core/errors.py`.
- **Пользователь:** в 1.0 один владелец (A-01). Сервисы получают `user_id` только через зависимость `current_user_id()` / `UserIdDep`, не хардкодят его.
- **Авторизация:** Bearer-токен `API_AUTH_TOKEN` проверяется в `require_api_token`, если токен задан.
- **БД:** SQLite в режиме WAL, `foreign_keys=ON` (`db/engine.py`). Схема меняется только новой миграцией в `db/migrations/versions/` с нумерацией `000N_*.py`. Числовые константы конвейера — в `core/defaults.py`.
- **Логи:** JSON, секреты из настроек маскируются (`core/logging.py`). Поля передавайте через `extra={...}`.

## Тесты

- Внешняя сеть запрещена (`pytest-socket`, разрешён только localhost); HTTP мокается через `respx`. Фикстуры фидов лежат в `tests/fixtures/feeds/`.
- `conftest.py`: фабрика `make_settings(**overrides)` создаёт временную SQLite, не читает `.env` и отключает scheduler и seed. Фикстура `client` поднимает `TestClient` с lifespan, поэтому миграции применяются.
- `asyncio_mode = "auto"`: async-тесты не требуют декоратора.

## Фронтенд

- **Next.js 16 отличается от того, что ты знаешь:** перед правками читай [frontend/AGENTS.md](frontend/AGENTS.md) и документацию в `frontend/node_modules/next/dist/docs/`. Блок в `AGENTS.md` перезаписывается командой `next dev`, его нужно коммитить как есть.
- Бэкенд вызывается только с сервера через `src/lib/api/server.ts` (`import "server-only"`, `openapi-fetch`), чтобы `API_AUTH_TOKEN` не попал в браузер. Переменные `BACKEND_INTERNAL_URL` и `API_AUTH_TOKEN` задаются в `frontend/.env.local`.
- Cache Components: данные на запрос загружаются в async Server Component внутри `<Suspense>` с `await connection()`.
- ESLint запрещает `any` и `dangerouslySetInnerHTML`.
