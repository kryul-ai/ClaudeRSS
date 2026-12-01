# 7. REST API контракт

Машиночитаемое описание: [openapi.yaml](openapi.yaml) (OpenAPI 3.1). Этот файл — нормативный контракт для итераций 1–3; реализация на FastAPI генерирует собственный `/api/v1/openapi.json`, который **должен совпадать** с `openapi.yaml` по путям, параметрам и схемам (проверяется контрактным тестом, см. [10-test-plan.md](10-test-plan.md)). Расхождение устраняется изменением ТЗ или кода, но не игнорируется.

## 7.1 Общие соглашения

| Аспект | Решение |
|---|---|
| Базовый путь | `/api/v1` (**ASSUMPTION A-24**: версионирование через префикс пути) |
| Формат | `application/json; charset=utf-8`; ошибки — `application/problem+json` (RFC 9457) |
| Именование | `snake_case` в JSON; пути во множественном числе |
| Время | ISO-8601 UTC с `Z` (`2026-12-01T07:00:00Z`) |
| Идентификаторы | Целые положительные числа |
| Аутентификация | `Authorization: Bearer <API_AUTH_TOKEN>` для всех путей, кроме `GET /health`; обязательна в production (NFR-024, A-25). Бэкенд не публикуется в интернет — единственный клиент API это server-side прокси дашборда, который сам требует входа владельца (FR-214) |
| CORS | Только `FRONTEND_BASE_URL` (NFR-025) |
| Пагинация | Курсорная: `?limit=30&cursor=<opaque>` → `{items: [...], next_cursor: string | null}`. Курсор — base64url от `(sort_key, id)`; клиент не интерпретирует его |
| Массивы в query | Повтор параметра: `?source_id=1&source_id=2` |
| Частичное обновление | `PATCH` с JSON Merge Patch семантикой (только переданные поля) |
| Асинхронные операции | `202 Accepted` + идентификатор для опроса (`fetch_run_id`) |
| Идемпотентность | Действия (`/actions`) идемпотентны; `POST /sources` — по `canonical_url` (`409` при повторе) |
| Типизация | Все запросы/ответы описаны Pydantic v2 моделями; фронтенд генерирует TS-типы из OpenAPI (`openapi-typescript`) |

### Формат ошибки

```json
{
  "type": "https://t-rss.local/errors/validation_error",
  "title": "Validation error",
  "status": 422,
  "code": "validation_error",
  "detail": "dedup_l2_title_threshold must be <= 1",
  "errors": [{"loc": ["body", "dedup_l2_title_threshold"], "msg": "Input should be less than or equal to 1", "type": "less_than_equal"}]
}
```

| HTTP | `code` | Когда |
|---|---|---|
| 400 | `bad_request` | Некорректный курсор, несовместимые параметры |
| 401 | `unauthorized` | Задан `API_AUTH_TOKEN`, токен отсутствует/неверен |
| 404 | `not_found` | Сущность не найдена или мягко удалена |
| 409 | `conflict`, `fetch_in_progress`, `source_exists` | Конфликт состояния |
| 422 | `validation_error`, `forbidden_address`, `tos_not_confirmed`, `invalid_regex`, `feed_unreachable`, `feed_invalid` | Ошибка валидации / предметная ошибка |
| 429 | `rate_limited` | Превышен лимит ручных запусков (≤ 10/мин на `/fetch`, `/digests/send`, `/llm/check`) |
| 503 | `unavailable` | БД недоступна, LLM/Telegram не сконфигурированы для запрошенной операции |

## 7.2 Перечень ресурсов

| Метод | Путь | Назначение | FR | Итерация |
|---|---|---|---|---|
| GET | `/health` | Состояние компонентов | FR-044 | 1 |
| GET | `/articles` | Лента с фильтрами и пагинацией | FR-040 | 1 |
| GET | `/articles/facets` | Счётчики для фильтров | FR-202 | 3 |
| GET | `/articles/{id}` | Статья + выжимка + дубли + алерты | FR-013, FR-055, FR-082 | 1 |
| POST | `/articles/{id}/actions` | read/unread/hide/unhide/prioritize/unprioritize/not_duplicate/resummarize/detach | FR-041, FR-014, FR-063 | 1 |
| POST | `/articles/actions` | Пакетное действие | FR-041 | 1 |
| GET | `/stories` | Список историй | FR-062 | 2 |
| GET | `/stories/{id}` | История со статьями и источниками | FR-062 | 2 |
| GET | `/sources` | Источники со статусами | FR-042 | 1 |
| POST | `/sources` | Создать источник | FR-042 | 1 |
| POST | `/sources/preview` | Предпросмотр фида | FR-043 | 1 |
| GET | `/sources/{id}` | Источник | FR-042 | 1 |
| PATCH | `/sources/{id}` | Изменить | FR-042 | 1 |
| DELETE | `/sources/{id}` | Мягко удалить | FR-042 | 1 |
| POST | `/sources/{id}/fetch` | Запустить сбор | FR-004 | 1 |
| POST | `/sources/fetch-all` | Сбор всех включённых | FR-004 | 1 |
| GET | `/sources/{id}/runs` | История сборов | FR-005 | 1 |
| GET | `/fetch-runs/{id}` | Статус конкретного сбора | FR-004 | 1 |
| GET | `/rules` | Правила с `hits_7d` | FR-020, FR-023 | 1 |
| POST | `/rules` | Создать правило | FR-020 | 1 |
| GET/PATCH/DELETE | `/rules/{id}` | CRUD | FR-020 | 1 |
| POST | `/rules/test` | Превью правила | FR-025 | 1 |
| GET | `/jobs` | Вакансии с фильтрами | FR-115 | 2 |
| GET | `/jobs/{id}` | Карточка вакансии | FR-115 | 2 |
| POST | `/jobs/{id}/actions` | hide/unhide/save/unsave | FR-115 | 2 |
| GET | `/digests` | История дайджестов | FR-074 | 2 |
| GET | `/digests/{id}` | Дайджест с элементами и доставкой | FR-074 | 2 |
| POST | `/digests/send` | Отправить / dry run | FR-074 | 2 |
| GET | `/settings` | Настройки | FR-045 | 1 |
| PUT | `/settings` | Обновить настройки | FR-045 | 1 |
| POST | `/llm/check` | Проверка LLM | FR-091 | 2 |
| GET | `/stats/llm` | Статистика токенов/стоимости | FR-104 | 2 |
| POST | `/telegram/test` | Тестовое сообщение | FR-212 | 2 |

## 7.3 Ключевые схемы (сводка)

Полные определения — `components.schemas` в [openapi.yaml](openapi.yaml).

| Схема | Назначение | Ключевые поля |
|---|---|---|
| `ArticleListItem` | Карточка ленты | `id, title, url, source{id,name}, published_at, category, summary_short, tags, relevance_score, is_read, is_priority, visibility, duplicates_count, story{id, sources_count}, summary_status, needs_review` |
| `ArticleDetail` | Страница статьи | `ArticleListItem` + `excerpt, author, language, published_estimated, dedup_level, duplicate_of_id, duplicates[], summary, blocked_by, blocked_reason, alerts[]` |
| `Summary` | Выжимка | `status, title, summary_short, key_points[], tags[], category, relevance_score, needs_review, model, prompt_version, sources[], created_at, error` |
| `StoryListItem` / `StoryDetail` | История | `id, title, category, summary, article_count, sources_count, first/last_published_at, articles[]` |
| `Source`, `SourceCreate`, `SourceUpdate` | Источник | `id, name, url, kind, adapter, category, mixed_category, language, weight, enabled, status, fetch_interval_min, last_success_at, error_count, last_error, tos_checked_at` |
| `FeedPreview` | Предпросмотр | `feed_url, title, kind, detected_language, suggested_category, items[5], warnings[]` |
| `FetchRun` | Сбор | `id, source_id, trigger, status, http_status, new_items, duplicates, blocked, duration_ms, error_code, error, warning` |
| `Rule`, `RuleCreate`, `RuleUpdate`, `RuleCondition` | Правило | `name, type, target, scope, source_id, match, conditions[{field, operator, value}], enabled, origin, hits_7d` |
| `RuleTestRequest/Response` | Превью | `rule, days` → `match_count, samples[]` |
| `JobListItem`, `JobDetail` | Вакансия | `title, company, location, remote, seniority, employment_type, salary{min,max,currency,period,min_usd_month}, tech_stack, field_origin, sources[], status, is_saved` |
| `Digest`, `DigestSendRequest` | Дайджест | `type, period_start/end, status, items[], parts[], deliveries[]` |
| `Settings` | Настройки | все ключи §4.14 ФТ + `interest_profile`, `tag_vocabulary`, `fx_rates_usd`, флаги |
| `Health` | Состояние | `status, version, db, scheduler{jobs[]}, llm{configured, model, daily_limit_reached, last_error}, telegram{configured, last_sent_at}, sources{ok, degraded, disabled}, summary_queue` |
| `LlmStatsDay` | Статистика | `date, calls, tokens_in, tokens_out, cost_usd, cache_hits, errors` |
| `Problem` | Ошибка | RFC 9457 + `code`, `errors[]` |

## 7.4 Примеры

### Лента
```http
GET /api/v1/articles?category=ai&is_read=false&min_score=60&limit=2
```
```json
{
  "items": [
    {
      "id": 1042,
      "title": "Anthropic releases new agent SDK",
      "url": "https://example.com/post",
      "source": {"id": 7, "name": "Simon Willison's Weblog"},
      "published_at": "2026-12-01T06:12:00Z",
      "category": "ai",
      "summary_status": "done",
      "summary_short": "Вышла новая версия SDK для агентов с поддержкой ...",
      "tags": ["llm", "agents"],
      "relevance_score": 88,
      "needs_review": false,
      "is_read": false,
      "is_priority": false,
      "visibility": "visible",
      "duplicates_count": 2,
      "story": {"id": 311, "sources_count": 4}
    }
  ],
  "next_cursor": "eyJrIjoiMjAyNi0xMi0wMVQwNjoxMjowMFoiLCJpZCI6MTA0Mn0"
}
```

### Предпросмотр источника
```http
POST /api/v1/sources/preview
{"url": "https://martinfowler.com"}
```
```json
{
  "feed_url": "https://martinfowler.com/feed.atom",
  "title": "Martin Fowler",
  "kind": "rss",
  "detected_language": "en",
  "suggested_category": "architecture",
  "items": [{"title": "...", "url": "https://martinfowler.com/...", "published_at": "2026-11-28T10:00:00Z"}],
  "warnings": []
}
```

### Правило с превью
```http
POST /api/v1/rules/test
{
  "rule": {
    "name": "mute crypto", "type": "block", "target": "article", "scope": "global", "match": "any",
    "conditions": [{"field": "title", "operator": "contains", "value": "crypto"},
                   {"field": "tags", "operator": "in", "value": ["blockchain", "web3"]}]
  },
  "days": 7
}
```
```json
{"match_count": 42, "samples": [{"id": 998, "title": "Crypto exchange ...", "source_name": "Hacker News", "published_at": "2026-11-29T12:00:00Z"}]}
```

### Ручной сбор
```http
POST /api/v1/sources/7/fetch
→ 202 {"fetch_run_id": 5531, "status": "running"}
GET /api/v1/fetch-runs/5531
→ 200 {"id": 5531, "status": "success", "new_items": 3, "duplicates": 1, "blocked": 0, ...}
```

## 7.5 Правила эволюции контракта

1. Добавление необязательных полей ответа и необязательных параметров — без смены версии.
2. Удаление/переименование полей, изменение типов и семантики — только с новой версией префикса (`/api/v2`) или после согласования (пока у API один клиент — фронтенд из того же репозитория, допускается синхронное изменение в одном PR с регенерацией типов).
3. Любое изменение контракта сопровождается обновлением `openapi.yaml` и регенерацией TS-типов фронтенда.
