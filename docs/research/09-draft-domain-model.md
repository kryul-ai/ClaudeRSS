# 09. Черновая доменная модель и API-ресурсы

Черновик для раздела «Данные» и «API» в ТЗ. Не финальная схема: типы и связи уточняются при составлении ТЗ.

## 9.1 Сущности

| Сущность | Ключевые поля | Связи |
|---|---|---|
| **Source** | id, name, url, kind (rss/api), category, language, enabled, status (ok/degraded/disabled), etag, last_modified, last_fetched_at, error_count, last_error | has many Article, Job |
| **Article** | id, source_id, guid, canonical_url, title, content_text, published_at (UTC), language, category, dedup_level, duplicate_of_id, cluster_id, status, created_at | belongs to Source; belongs to Cluster |
| **Cluster (Story)** | id, title, created_at, updated_at, article_count | has many Article |
| **Summary** | id, article_id или cluster_id, summary_short, key_points (JSON), tags, relevance_score, model, prompt_version, status (pending/done/failed), tokens_in, tokens_out, created_at | belongs to Article или Cluster |
| **Rule** | id, name, type (block/keep/alert), scope (global/source), source_id (nullable), field, operator, value, enabled, hits_7d | belongs to Source (optional) |
| **RuleHit** | id, rule_id, article_id, action, created_at | — (для объяснимости и статистики) |
| **Job** | id, source_id, external_id, title, company, location, remote, seniority, salary_min/max/currency/period, tech_stack, description_text, published_at, last_seen_at, status | belongs to Source; has many JobSource при мерже |
| **Digest** | id, type (daily/weekly/alert), period_start, period_end, content, sent_at, telegram_message_ids | has many Article или Cluster через DigestItem |
| **DeliveryLog** | id, channel (telegram), digest_id или article_id, status, error, sent_at | — (идемпотентность отправки) |
| **Setting** | key, value (JSON) | — (профиль интересов, пороги дедупа, расписание, лимиты LLM) |
| **FetchRun** | id, source_id, started_at, finished_at, status, new_items, error | belongs to Source (история сбора) |

## 9.2 Индексы и уникальности (предложение)

- `Article(source_id, guid)` — unique.
- `Article(canonical_url)` — index; L1-дедуп.
- `Article(published_at)` и `Article(category, published_at)` — для ленты.
- `Job(company_normalized, title_normalized, location)` — index для дедупа вакансий.
- `Summary(article_id)`, `Summary(cluster_id)` — index; кэш по `content_hash + prompt_version + model`.

## 9.3 Черновой список REST-ресурсов

Все ответы — JSON, схемы Pydantic v2, документ OpenAPI генерируется автоматически.

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/articles` | Лента: фильтры category, source_id, tag, is_read, has_summary, date_from/to, q; пагинация cursor |
| GET | `/api/articles/{id}` | Статья + выжимка + дубли |
| POST | `/api/articles/{id}/actions` | read / hide / prioritize (Could: feedback для скоринга) |
| GET | `/api/stories` | Кластеры (Should) |
| GET | `/api/stories/{id}` | Кластер + все статьи и источники |
| GET | `/api/sources` | Список источников с статусом |
| POST | `/api/sources` | Добавить (с предпросмотром через `/api/sources/preview`) |
| POST | `/api/sources/preview` | Проверить URL: парсинг и 5 последних записей |
| PATCH | `/api/sources/{id}` | Вкл/выкл, название, категория |
| DELETE | `/api/sources/{id}` | Удалить (мягко) |
| POST | `/api/sources/{id}/fetch` | Запустить сбор сейчас |
| GET | `/api/sources/{id}/runs` | История сборов |
| GET | `/api/rules` | Список правил |
| POST/PATCH/DELETE | `/api/rules/{id}` | CRUD правил |
| POST | `/api/rules/test` | Превью: сколько статей совпадёт за период |
| GET | `/api/jobs` | Вакансии с фильтрами |
| GET | `/api/jobs/{id}` | Карточка вакансии |
| GET | `/api/digests` | История дайджестов |
| POST | `/api/digests/send` | Отправить дайджест сейчас |
| GET | `/api/settings` / PUT `/api/settings` | Профиль интересов, пороги, расписание |
| GET | `/api/health` | Состояние сервиса, планировщика, LLM и Telegram (без секретов) |
| GET | `/api/stats/llm` | Расход токенов и стоимость по дням |

## 9.4 Фоновые задачи (APScheduler)

- `fetch_sources` — по интервалу на источник.
- `dedupe_and_cluster` — после сбора.
- `summarize_pending` — очередь LLM с лимитом.
- `send_digest_daily` / `send_digest_weekly` — по расписанию.
- `expire_jobs` — раз в сутки.
- `cleanup_old` — удаление старых статей по сроку хранения (параметр в настройках).

## 9.5 Вопросы к модели (уточнить в ТЗ)

- Нужны ли пользователи и аутентификация? В `initial_requirements` не указано — по умолчанию один владелец, без регистрации. Токен на API — опционально.
- Срок хранения статей и выжимок?
- Хранить ли полный текст статьи или только выжимку и метаданные (вопрос к авторским правам и объёму БД)?

## Источники
Черновик составлен на основе [01-competitors.md](01-competitors.md), [03-ingestion-and-dedup.md](03-ingestion-and-dedup.md), [04-ai-summarization.md](04-ai-summarization.md), [06-jobs-aggregation.md](06-jobs-aggregation.md) и `initial_requirements.txt`.
