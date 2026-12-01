# 6. Доменная модель и схема БД

Основа — черновик [09-draft-domain-model.md](../research/09-draft-domain-model.md), уточнённый под требования раздела 4.

## 6.1 Общие соглашения

- СУБД: SQLite 3.40+ в режиме WAL (NFR-016); ORM — SQLAlchemy 2 / SQLModel; миграции — Alembic (NFR-017).
- Первичные ключи — `INTEGER PRIMARY KEY AUTOINCREMENT` (внутренние); во внешнем API — те же целые id.
- Время — хранится в UTC как `TEXT` ISO-8601 (`2026-12-01T07:00:00Z`) через тип `DateTime(timezone=True)`; в API — ISO-8601 с `Z`.
- JSON-поля — `TEXT` с JSON (тип `JSON` SQLAlchemy); валидация структуры — Pydantic на уровне сервисов.
- Перечисления — `TEXT` с `CHECK (col IN (...))`.
- Булевы — `INTEGER 0/1`.
- Мягкое удаление только у `source` (`deleted_at`); прочие сущности удаляются физически задачей `cleanup_old` (FR-120).
- Все таблицы имеют `created_at`; изменяемые — `updated_at`.
- **Готовность к нескольким пользователям (A-01 DECIDED).** В 1.0 существует ровно один пользователь (`app_user.id = 1`, создаётся миграцией), аутентификации нет. Однако:
  - владельческие данные содержат `user_id NOT NULL DEFAULT 1 → app_user.id`: `source`, `rule`, `setting`, `digest`, `delivery_log`;
  - пользовательское состояние записей вынесено из `article`/`job` в `article_state` и `job_state` (`user_id`, id записи);
  - общие данные (статьи, кластеры, выжимки, вакансии, эмбеддинги) пользователю не принадлежат — их можно разделять между пользователями.
  - Сервисный слой получает `user_id` из контекста запроса (в 1.0 — константа `1` из зависимости FastAPI `current_user()`), а не из глобальной переменной.
  - Ограничение 1.0: блокировка правилами (`article.visibility=blocked`) хранится на уровне записи, т.к. пользователь один. При переходе к нескольким пользователям её нужно перенести в `article_state` (зафиксировано в R-14).

## 6.2 Доменная модель (сущности и агрегаты)

| Агрегат | Сущности | Ответственность |
|---|---|---|
| **Source** | Source, FetchRun | Конфигурация источника, здоровье, история сборов |
| **Article** | Article, ArticleEmbedding | Нормализованная запись, состояние чтения/видимости, дедуп |
| **Story** | Cluster | Группа статей об одном событии |
| **Summary** | Summary | AI-выжимка статьи или кластера, статус обработки |
| **Rule** | Rule, RuleHit | Правила block/keep/alert и журнал срабатываний |
| **Job** | Job, JobSource | Вакансия в единой схеме, площадки, где она найдена |
| **Delivery** | Digest, DigestItem, DeliveryLog | Дайджесты, алерты, журнал отправки |
| **Ops** | Setting, LlmCall | Настройки, учёт вызовов LLM |
| **User** | AppUser, ArticleState, JobState | Владелец и его состояние записей (прочитано, приоритет, скрыто, сохранено) |

## 6.3 ER-диаграмма

```mermaid
erDiagram
  SOURCE ||--o{ FETCH_RUN : has
  SOURCE ||--o{ ARTICLE : produces
  SOURCE ||--o{ JOB_SOURCE : lists
  SOURCE ||--o{ RULE : "scoped (optional)"
  CLUSTER ||--o{ ARTICLE : groups
  ARTICLE ||--o{ ARTICLE : "duplicate_of"
  ARTICLE ||--o| ARTICLE_EMBEDDING : has
  ARTICLE ||--o| SUMMARY : "has (single)"
  CLUSTER ||--o| SUMMARY : "has (story)"
  RULE ||--o{ RULE_HIT : records
  ARTICLE ||--o{ RULE_HIT : matched
  JOB ||--o{ RULE_HIT : matched
  JOB ||--|{ JOB_SOURCE : "found on"
  DIGEST ||--o{ DIGEST_ITEM : contains
  DIGEST_ITEM }o--o| CLUSTER : refers
  DIGEST_ITEM }o--o| ARTICLE : refers
  DIGEST_ITEM }o--o| JOB : refers
  DIGEST ||--o{ DELIVERY_LOG : "sent as"
  ARTICLE ||--o{ DELIVERY_LOG : "alert"
  JOB ||--o{ DELIVERY_LOG : "alert"
  APP_USER ||--o{ SOURCE : owns
  APP_USER ||--o{ RULE : owns
  APP_USER ||--o{ SETTING : owns
  APP_USER ||--o{ DIGEST : receives
  APP_USER ||--o{ ARTICLE_STATE : has
  APP_USER ||--o{ JOB_STATE : has
  ARTICLE ||--o{ ARTICLE_STATE : "per user"
  JOB ||--o{ JOB_STATE : "per user"
```

## 6.4 Жизненные циклы

### Article
```mermaid
stateDiagram-v2
  [*] --> fetched
  fetched --> duplicate: L1/L2 совпадение
  fetched --> blocked: block-правило / no_keep_match
  fetched --> visible: прошла правила
  visible --> hidden: действие hide
  hidden --> visible: unhide
  duplicate --> visible: not_duplicate
  visible --> [*]: cleanup (retention)
  blocked --> [*]: cleanup (14 дн.)
```
Хранение: `article.visibility ∈ {visible, blocked}` (решение конвейера) + `article_state.is_hidden` (решение пользователя) + `duplicate_of_id` (дубль — признак, не состояние видимости; лента по умолчанию фильтрует `duplicate_of_id IS NULL`). Значение `visibility=hidden` в API вычисляется: `visible` и `is_hidden=1`.

### Summary
`pending → processing → done | failed | skipped`; `failed → pending` (повтор при `attempts < 3`); `done → pending` (resummarize / перегенерация кластера).

### Source
`ok ⇄ degraded → disabled`; `disabled → ok` (ручное включение / успешный ручной сбор).

### Job
`active → expired` (не встречалась `job_expire_days`); `expired → active` (снова появилась в ленте).

## 6.5 Схема таблиц

### `app_user`
| Колонка | Тип | Ограничения | Описание |
|---|---|---|---|
| id | INTEGER | PK | В 1.0 — одна запись `id=1` |
| display_name | TEXT | NOT NULL, DEFAULT `owner` | |
| telegram_chat_id | TEXT | NULL | Резерв на будущее; в 1.0 чаты берутся из `.env` |
| created_at | DATETIME | | |

### `article_state`
| Колонка | Тип | Ограничения |
|---|---|---|
| user_id | INTEGER | PK (составной), FK → app_user.id ON DELETE CASCADE |
| article_id | INTEGER | PK (составной), FK → article.id ON DELETE CASCADE |
| is_read | INTEGER | DEFAULT 0 |
| is_priority | INTEGER | DEFAULT 0 |
| is_hidden | INTEGER | DEFAULT 0 |
| updated_at | DATETIME | |

Строка создаётся лениво при первом действии; отсутствие строки = все флаги 0. Индекс: `ix_article_state_user_flags (user_id, is_read, is_hidden)`.

### `job_state`
| Колонка | Тип | Ограничения |
|---|---|---|
| user_id | INTEGER | PK (составной), FK → app_user.id ON DELETE CASCADE |
| job_id | INTEGER | PK (составной), FK → job.id ON DELETE CASCADE |
| is_saved | INTEGER | DEFAULT 0 |
| is_hidden | INTEGER | DEFAULT 0 |
| updated_at | DATETIME | |

### `source`
| Колонка | Тип | Ограничения | Описание |
|---|---|---|---|
| id | INTEGER | PK | |
| user_id | INTEGER | NOT NULL, DEFAULT 1, FK → app_user.id | Владелец |
| name | TEXT | NOT NULL | |
| url | TEXT | NOT NULL | Исходный URL |
| canonical_url | TEXT | NOT NULL; UNIQUE `(user_id, canonical_url)` где `deleted_at IS NULL` | |
| kind | TEXT | CHECK IN (`rss`,`api`) | |
| adapter | TEXT | NULL | Имя API-адаптера (`himalayas`, `remoteok`) для `kind=api` |
| category | TEXT | CHECK IN (`architecture`,`ai`,`jobs`,`other`) | |
| mixed_category | INTEGER | DEFAULT 0 | Агрегатор смешанной тематики (FR-031) |
| language | TEXT | NULL | ISO 639-1 |
| weight | REAL | DEFAULT 0.5, CHECK 0..1 | Вес для скоринга |
| enabled | INTEGER | DEFAULT 1 | |
| status | TEXT | CHECK IN (`ok`,`degraded`,`disabled`), DEFAULT `ok` | |
| disabled_reason | TEXT | NULL, CHECK IN (`manual`,`auto`) | |
| fetch_interval_min | INTEGER | DEFAULT 60, CHECK 15..1440 | |
| etag | TEXT | NULL | |
| last_modified | TEXT | NULL | |
| last_fetched_at | DATETIME | NULL | Последняя попытка |
| last_success_at | DATETIME | NULL | |
| next_fetch_at | DATETIME | NULL | С учётом бэк-оффа |
| error_count | INTEGER | DEFAULT 0 | Ошибок подряд |
| last_error | TEXT | NULL | |
| last_error_at | DATETIME | NULL | |
| tos_checked_at | DATETIME | NULL | Для `category=jobs` (FR-110) |
| backfill_cutoff_at | DATETIME | NULL | Граница первичной загрузки (FR-008) |
| api_cursor | TEXT | NULL | Курсор пагинации API-адаптера (Himalayas) |
| notes | TEXT | NULL | |
| created_at, updated_at, deleted_at | DATETIME | | |

Индексы: `ix_source_enabled_next (enabled, status, next_fetch_at)`.

### `fetch_run`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| source_id | INTEGER | FK → source.id ON DELETE CASCADE |
| trigger | TEXT | CHECK IN (`schedule`,`manual`) |
| started_at, finished_at | DATETIME | |
| status | TEXT | CHECK IN (`running`,`success`,`not_modified`,`error`) |
| http_status | INTEGER | NULL |
| new_items, duplicates, blocked, skipped_old | INTEGER | DEFAULT 0 |
| duration_ms | INTEGER | NULL |
| error_code | TEXT | NULL (`timeout`, `http_error`, `parse_error`, `response_too_large`, `too_many_redirects`, `forbidden_address`, `adapter_error`) |
| error | TEXT | NULL |
| warning | TEXT | NULL |

Индексы: `ix_fetch_run_source_started (source_id, started_at DESC)`; частичный уникальный `ux_fetch_run_running (source_id) WHERE status='running'` (FR-004 п.2).

### `cluster`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| title | TEXT | NOT NULL |
| category | TEXT | CHECK IN (`architecture`,`ai`,`other`) |
| first_published_at, last_published_at | DATETIME | |
| article_count | INTEGER | DEFAULT 1 |
| sources_count | INTEGER | DEFAULT 1 |
| resummarize_count | INTEGER | DEFAULT 0 |
| relevance_score | INTEGER | NULL (макс. по статьям или из выжимки) |
| created_at, updated_at | DATETIME | |

Индексы: `ix_cluster_last_published (last_published_at DESC)`.

### `article`
| Колонка | Тип | Ограничения | Описание |
|---|---|---|---|
| id | INTEGER | PK | |
| source_id | INTEGER | FK → source.id | |
| guid | TEXT | NOT NULL | |
| url | TEXT | NOT NULL | |
| canonical_url | TEXT | NOT NULL | |
| title | TEXT | NOT NULL | |
| title_normalized | TEXT | NOT NULL | Для L2 |
| author | TEXT | NULL | |
| content_text | TEXT | NULL | Очищенный текст, ≤ 100 000 символов; обнуляется при очистке |
| excerpt | TEXT | NOT NULL | Первые 500 символов |
| content_hash | TEXT | NOT NULL | sha256 нормализованного текста |
| simhash | INTEGER | NOT NULL | 64-битный SimHash |
| feed_tags | JSON | DEFAULT `[]` | Категории из ленты |
| language | TEXT | NULL | |
| category | TEXT | CHECK IN (`architecture`,`ai`,`other`) | |
| published_at | DATETIME | NOT NULL | UTC |
| published_estimated | INTEGER | DEFAULT 0 | |
| fetched_at | DATETIME | NOT NULL | |
| dedup_level | TEXT | NULL, CHECK IN (`L1`,`L2`) | |
| duplicate_of_id | INTEGER | NULL, FK → article.id ON DELETE SET NULL | |
| cluster_id | INTEGER | NULL, FK → cluster.id ON DELETE SET NULL | |
| visibility | TEXT | CHECK IN (`visible`,`blocked`), DEFAULT `visible` | Решение конвейера; пользовательское скрытие — `article_state.is_hidden` |
| blocked_reason | TEXT | NULL, CHECK IN (`rule`,`no_keep_match`) | |
| blocked_by_rule_id | INTEGER | NULL, FK → rule.id ON DELETE SET NULL | |
| base_score | INTEGER | DEFAULT 0, CHECK 0..100 | Дешёвый скоринг |
| relevance_score | INTEGER | NULL, CHECK 0..100 | Итоговый |
| alert_deferred | INTEGER | DEFAULT 0 | FR-081 |
| created_at, updated_at | DATETIME | | |

Индексы и уникальности:
- `ux_article_source_guid UNIQUE (source_id, guid)` — идемпотентность;
- `ix_article_canonical_url (canonical_url)` — L1;
- `ix_article_published (published_at DESC)`;
- `ix_article_feed (visibility, duplicate_of_id, category, published_at DESC)` — основная выборка ленты;
- `ix_article_cluster (cluster_id)`; `ix_article_duplicate_of (duplicate_of_id)`;
- `ix_article_content_hash (content_hash)`;
- FTS5-таблица `article_fts(title, summary_short)` с триггерами синхронизации — поиск `q` (FR-040, FR-201).

### `article_embedding`
| Колонка | Тип | Ограничения |
|---|---|---|
| article_id | INTEGER | PK, FK → article.id ON DELETE CASCADE |
| model | TEXT | NOT NULL (`lexical-tfidf` для fallback) |
| content_hash | TEXT | NOT NULL |
| dim | INTEGER | NOT NULL |
| vector | BLOB | NOT NULL (float32, нормированный) |
| created_at | DATETIME | |

Индекс: `ix_embedding_hash_model (content_hash, model)` — кэш эмбеддингов. Поиск близких выполняется в памяти по статьям окна `cluster_window_h` (≤ нескольких тысяч векторов — достаточно для SQLite; см. R-07).

### `summary`
| Колонка | Тип | Ограничения | Описание |
|---|---|---|---|
| id | INTEGER | PK | |
| article_id | INTEGER | NULL, FK → article.id ON DELETE CASCADE, UNIQUE | |
| cluster_id | INTEGER | NULL, FK → cluster.id ON DELETE CASCADE, UNIQUE | |
| status | TEXT | CHECK IN (`pending`,`processing`,`done`,`failed`,`skipped`) | |
| title | TEXT | NULL | |
| summary_short | TEXT | NULL | |
| key_points | JSON | NULL | `string[]` 3–5 |
| tags | JSON | NULL | `string[]` 2–5 |
| category | TEXT | NULL | |
| relevance_score | INTEGER | NULL, CHECK 0..100 | |
| needs_review | INTEGER | DEFAULT 0 | |
| model | TEXT | NULL | |
| prompt_version | TEXT | NULL | |
| cache_key | TEXT | NULL | `sha256|prompt_version|model` |
| cache_hit | INTEGER | DEFAULT 0 | |
| tokens_in, tokens_out | INTEGER | DEFAULT 0 | |
| latency_ms | INTEGER | NULL | |
| attempts | INTEGER | DEFAULT 0 | |
| priority | INTEGER | DEFAULT 0 | = base_score; порядок очереди |
| error | TEXT | NULL | |
| next_attempt_at | DATETIME | NULL | |
| created_at, updated_at | DATETIME | | |

Ограничение: `CHECK ((article_id IS NULL) <> (cluster_id IS NULL))` — ровно одна цель.
Индексы: `ix_summary_queue (status, next_attempt_at, priority DESC)`; `ix_summary_cache (cache_key) WHERE status='done'`.

### `rule`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| user_id | INTEGER | NOT NULL, DEFAULT 1, FK → app_user.id |
| name | TEXT | NOT NULL |
| type | TEXT | CHECK IN (`block`,`keep`,`alert`) |
| target | TEXT | CHECK IN (`article`,`job`), DEFAULT `article` |
| scope | TEXT | CHECK IN (`global`,`source`) |
| source_id | INTEGER | NULL, FK → source.id ON DELETE CASCADE; `CHECK (scope='global' OR source_id IS NOT NULL)` |
| match | TEXT | CHECK IN (`all`,`any`), DEFAULT `all` |
| conditions | JSON | NOT NULL — `[{field, operator, value}]`, ≥ 1 |
| enabled | INTEGER | DEFAULT 1 |
| origin | TEXT | CHECK IN (`user`,`seed`,`telegram_mute`,`ui_mute`) |
| created_at, updated_at | DATETIME | |

`hits_7d` — вычисляемое (COUNT по `rule_hit` за 7 дней), не хранится.

### `rule_hit`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| rule_id | INTEGER | FK → rule.id ON DELETE CASCADE |
| article_id | INTEGER | NULL, FK → article.id ON DELETE CASCADE |
| job_id | INTEGER | NULL, FK → job.id ON DELETE CASCADE |
| action | TEXT | CHECK IN (`block`,`keep`,`alert`) |
| created_at | DATETIME | |

`CHECK ((article_id IS NULL) <> (job_id IS NULL))`. Индексы: `ix_rule_hit_rule_created (rule_id, created_at)`, `ix_rule_hit_article (article_id)`, `ix_rule_hit_job (job_id)`.

### `job`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| dedup_key | TEXT | NOT NULL, INDEX |
| title, title_normalized | TEXT | NOT NULL |
| company, company_normalized | TEXT | NOT NULL |
| description_text | TEXT | NULL |
| description_hash | TEXT | NOT NULL |
| location, location_normalized | TEXT | NULL |
| remote | TEXT | CHECK IN (`remote`,`hybrid`,`onsite`,`unknown`) |
| remote_region | TEXT | NULL |
| employment_type | TEXT | CHECK IN (`full_time`,`part_time`,`contract`,`internship`,`unknown`) |
| seniority | TEXT | CHECK IN (`intern`,`junior`,`middle`,`senior`,`lead`,`unknown`) |
| salary_min, salary_max | REAL | NULL |
| salary_currency | TEXT | NULL (ISO 4217) |
| salary_period | TEXT | NULL, CHECK IN (`hour`,`month`,`year`) |
| salary_min_usd_month | REAL | NULL — для фильтра |
| tech_stack | JSON | DEFAULT `[]` |
| field_origin | JSON | `{field: "provided" | "extracted"}` |
| extraction_status | TEXT | CHECK IN (`not_needed`,`pending`,`done`,`failed`,`skipped`) |
| language | TEXT | NULL |
| apply_url | TEXT | NULL |
| published_at | DATETIME | NOT NULL |
| first_seen_at, last_seen_at | DATETIME | NOT NULL |
| status | TEXT | CHECK IN (`active`,`expired`) |
| visibility | TEXT | CHECK IN (`visible`,`blocked`) — пользовательские `is_saved`/`is_hidden` в `job_state` |
| blocked_by_rule_id | INTEGER | NULL, FK → rule.id |
| relevance_score | INTEGER | NULL |
| created_at, updated_at | DATETIME | |

Индексы: `ix_job_dedup (company_normalized, title_normalized, location_normalized)`, `ix_job_feed (status, visibility, published_at DESC)`, `ix_job_salary (salary_min_usd_month)`, `ix_job_seniority (seniority)`; FTS5 `job_fts(title, company, description_text)`.

### `job_source`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| job_id | INTEGER | FK → job.id ON DELETE CASCADE |
| source_id | INTEGER | FK → source.id |
| external_id | TEXT | NOT NULL |
| url | TEXT | NOT NULL |
| first_seen_at, last_seen_at | DATETIME | |

`UNIQUE (source_id, external_id)`.

### `digest`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| user_id | INTEGER | NOT NULL, DEFAULT 1, FK → app_user.id |
| type | TEXT | CHECK IN (`daily`,`weekly`,`manual`) |
| channel | TEXT | CHECK IN (`news`,`jobs`), DEFAULT `news` — A-13 |
| chat_id | TEXT | NOT NULL — фактический чат назначения |
| period_start, period_end | DATETIME | |
| status | TEXT | CHECK IN (`building`,`ready`,`sending`,`sent`,`partially_sent`,`failed`,`dry_run`) |
| content_parts | JSON | Сформированные HTML-части сообщения |
| item_count | INTEGER | |
| sent_at | DATETIME | NULL |
| created_at | DATETIME | |

`UNIQUE (user_id, channel, type, period_start) WHERE type IN ('daily','weekly')` — один плановый дайджест на канал и период.

### `digest_item`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| digest_id | INTEGER | FK → digest.id ON DELETE CASCADE |
| position | INTEGER | NOT NULL |
| section | TEXT | CHECK IN (`stories`,`jobs`,`deferred_alerts`) |
| cluster_id | INTEGER | NULL, FK → cluster.id ON DELETE SET NULL |
| article_id | INTEGER | NULL, FK → article.id ON DELETE SET NULL |
| job_id | INTEGER | NULL, FK → job.id ON DELETE SET NULL |

Индексы: `ix_digest_item_cluster (cluster_id)`, `ix_digest_item_article (article_id)` — исключение уже отправленного (FR-070 п.2).

### `delivery_log`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| user_id | INTEGER | NOT NULL, DEFAULT 1, FK → app_user.id |
| channel | TEXT | CHECK IN (`telegram`) |
| chat_id | TEXT | NOT NULL — `TELEGRAM_CHAT_ID` или `TELEGRAM_JOBS_CHAT_ID` |
| kind | TEXT | CHECK IN (`digest`,`alert`,`service`,`command_reply`,`test`) |
| idempotency_key | TEXT | NOT NULL |
| digest_id | INTEGER | NULL, FK → digest.id |
| article_id | INTEGER | NULL, FK → article.id ON DELETE SET NULL |
| job_id | INTEGER | NULL, FK → job.id ON DELETE SET NULL |
| rule_ids | JSON | NULL — правила алерта |
| part | INTEGER | NULL |
| status | TEXT | CHECK IN (`queued`,`sent`,`failed`) |
| attempts | INTEGER | DEFAULT 0 |
| telegram_message_id | INTEGER | NULL |
| error | TEXT | NULL |
| created_at, sent_at | DATETIME | |

`UNIQUE (idempotency_key)`; `ix_delivery_alert_time (chat_id, kind, sent_at)` — квота алертов отдельно на каждый чат.

### `setting`
| Колонка | Тип | Ограничения |
|---|---|---|
| user_id | INTEGER | PK (составной), DEFAULT 1, FK → app_user.id |
| key | TEXT | PK (составной) |
| value | JSON | NOT NULL |
| updated_at | DATETIME | |

Ключи — §4.14 ФТ, плюс `interest_profile` (`{keywords: string[], tags: {name: weight}, description: string}`), `tag_vocabulary`, `fx_rates_usd`, `llm_price_per_1m_in/out`, `telegram_update_offset`. Значения по умолчанию задаются в коде (Pydantic-модель `AppSettings`) и записываются при отсутствии ключа.

### `llm_call`
| Колонка | Тип | Ограничения |
|---|---|---|
| id | INTEGER | PK |
| purpose | TEXT | CHECK IN (`article_summary`,`cluster_summary`,`job_extract`,`embedding`,`check`) |
| model | TEXT | NOT NULL |
| prompt_version | TEXT | NULL |
| summary_id | INTEGER | NULL, FK → summary.id ON DELETE SET NULL |
| job_id | INTEGER | NULL, FK → job.id ON DELETE SET NULL |
| status | TEXT | CHECK IN (`ok`,`error`,`invalid_output`) |
| http_status | INTEGER | NULL |
| tokens_in, tokens_out | INTEGER | DEFAULT 0 |
| cost_usd | REAL | DEFAULT 0 |
| latency_ms | INTEGER | |
| cache_hit | INTEGER | DEFAULT 0 |
| created_at | DATETIME | INDEX |

## 6.6 Оценка объёма

При 100 источниках × ~20 записей/сутки ≈ 2 000 статей/сутки → 180 000 за 90 дней. Средний размер строки `article` с текстом ≈ 8 КБ → ≈ 1.5 ГБ + индексы/FTS ≈ 2–2.5 ГБ. Это приемлемо для SQLite; при превышении 5 ГБ рекомендуется сократить `retention_articles_days` или хранить только excerpt (R-08).

## 6.7 Фоновые задачи (APScheduler)

| Задача | Триггер | Действие | Требования |
|---|---|---|---|
| `fetch_due_sources` | каждую минуту | Опрашивает источники с `next_fetch_at ≤ now` | FR-001…FR-003 |
| `process_new_items` | после каждого сбора (в том же пайплайне) | Нормализация → L1/L2 → правила → скоринг | FR-006, FR-010…FR-021, FR-054 |
| `cluster_pending` | каждые 5 мин | Эмбеддинги, L3, создание задач выжимок | FR-060, FR-061 |
| `summarize_pending` | каждую минуту, `max_instances=1` | Обработка очереди `summary` и извлечения вакансий с лимитами | FR-050…FR-053, FR-100…FR-103, FR-112 |
| `evaluate_alerts` | после сбора и после `summarize_pending` | Проверка alert-правил, отправка/откладывание | FR-080…FR-082 |
| `send_digest_daily` | cron `daily_digest_time` | Новостной дайджест → `TELEGRAM_CHAT_ID`; дайджест вакансий → `TELEGRAM_JOBS_CHAT_ID` (независимо) | FR-070, FR-072, FR-073, FR-116 |
| `send_digest_weekly` | cron `weekly_digest_cron` | Дайджест | FR-071 |
| `delivery_worker` | постоянно (очередь) | Отправка сообщений ≤ 1/с | FR-073 |
| `telegram_poll` | постоянно (long polling) | Приём команд | FR-208 |
| `service_notifications` | каждые 15 мин | Сводка проблем | FR-075 |
| `expire_jobs` | ежедневно 02:30 | Устаревание вакансий | FR-114 |
| `cleanup_old` | ежедневно 03:00 | Очистка по срокам хранения | FR-120, FR-005 |

Все задачи — `coalesce=true`, `max_instances=1`; задачи дайджестов — `misfire_grace_time=6 ч` (NFR-019). Хранилище задач — в памяти (расписание восстанавливается из `setting` при старте); состояние выполнения — в БД (идемпотентность через `digest`/`delivery_log`).
