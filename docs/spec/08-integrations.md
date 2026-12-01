# 8. Интеграции

## 8.1 Конфигурация окружения

Все секреты и инфраструктурные параметры — только через `.env` / переменные окружения, чтение через `pydantic-settings` (NFR-021). В репозитории — `.env.example` без значений.

| Переменная | Обязательна | Секрет | По умолчанию | Назначение |
|---|---|---|---|---|
| `LLM_API_KEY` | для AI-функций | да | — | Ключ провайдера LLM (для Ollama — любая непустая строка) |
| `LLM_BASE_URL` | для AI-функций | да* | — | Базовый URL OpenAI-совместимого API |
| `LLM_MODEL` | для AI-функций | нет | — | Модель для выжимок и извлечения |
| `LLM_EMBEDDING_MODEL` | нет | нет | — | Модель эмбеддингов; пусто → лексический fallback (A-23) |
| `LLM_JSON_MODE` | нет | нет | `json_object` | `json_schema` \| `json_object` \| `none` |
| `TELEGRAM_BOT_TOKEN` | для доставки | да | — | Токен бота от BotFather |
| `TELEGRAM_CHAT_ID` | для доставки | да | — | Чат новостей: дайджесты статей, алерты по статьям, служебные сообщения, команды бота (A-13) |
| `TELEGRAM_JOBS_CHAT_ID` | нет | да | — | Чат вакансий: дайджест и алерты по вакансиям; группа/канал допустимы (бот — админ). Пусто → используется `TELEGRAM_CHAT_ID` (A-13) |
| `API_AUTH_TOKEN` | да в production | да | — | Bearer-токен API, ≥ 32 символов (A-25) |
| `APP_ENV` | нет | нет | `development` | `production` включает обязательность токена и Secure-cookie |
| `DASHBOARD_PASSWORD_HASH` (frontend) | да в production | да | — | Хэш пароля владельца (argon2id/bcrypt); генерируется командой `npm run hash-password` (FR-214) |
| `SESSION_SECRET` (frontend) | да в production | да | — | Ключ подписи cookie сессии, ≥ 32 случайных байт |
| `DOMAIN` (caddy) | да в production | нет | — | Домен для HTTPS-сертификата; `FRONTEND_BASE_URL=https://$DOMAIN` |
| `DATABASE_URL` | нет | нет | `sqlite:///./data/app.db` | Путь к БД |
| `APP_TIMEZONE` | нет | нет | `Europe/Moscow` | Часовой пояс расписаний и отображения (A-27) |
| `FRONTEND_BASE_URL` | нет | нет | `http://localhost:3000` | CORS и deep links из Telegram |
| `ALLOW_PRIVATE_SOURCES` | нет | нет | `false` | Разрешить источники в приватных сетях (NFR-023) |
| `LOG_LEVEL` | нет | нет | `INFO` | |
| `BACKEND_INTERNAL_URL` (frontend) | да | нет | `http://backend:8000` | Адрес бэкенда для server-side запросов Next.js |

\* `LLM_BASE_URL` трактуется как секрет, т. к. может содержать токен в пути у некоторых прокси.

Отсутствие LLM- или Telegram-переменных не мешает запуску: соответствующие функции деградируют (FR-090 AC2), `health` отражает `configured=false`.

---

## 8.2 LLM-провайдер

### 8.2.1 Клиент
- Библиотека: официальный `openai` Python SDK, `AsyncOpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY, timeout=60, max_retries=0)` — ретраи реализуются собственной политикой (FR-103) для единого учёта в `llm_call`.
- Один модуль `app.integrations.llm` инкапсулирует клиент; остальной код работает через интерфейс:

```python
class LlmGateway(Protocol):
    async def complete_json(self, *, purpose: LlmPurpose, prompt: PromptTemplate,
                            variables: Mapping[str, str], schema: type[BaseModelT]) -> LlmResult[BaseModelT]: ...
    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...
    async def check(self) -> LlmCheckResult: ...
```

Это позволяет мокать LLM в тестах (NFR-043) и подменять реализацию.

### 8.2.2 Поддерживаемые конфигурации

| Провайдер | `LLM_BASE_URL` (пример) | JSON-режим | Эмбеддинги | Примечание |
|---|---|---|---|---|
| **Google Gemini — основной (A-09 DECIDED)** | `https://generativelanguage.googleapis.com/v1beta/openai/` | `json_object`/`json_schema` (проверить для модели) | да (OpenAI-совместимый `embeddings`) | Бесплатный уровень (A-10). Приёмка и golden-набор — на нём |
| OpenAI | `https://api.openai.com/v1` | `json_schema` | да | Поддерживается конфигурацией |
| OpenRouter | `https://openrouter.ai/api/v1` | зависит от модели | нет единого — fallback | Атрибуция/заголовки по желанию |
| Ollama (локально) | `http://ollama:11434/v1` | `json_object` | да (модели embedding) | Профиль compose `local-llm` (A-09) |

Поддержка возможностей конкретной модели определяется `POST /llm/check` (FR-091), результат кэшируется до перезапуска.

**Профиль «Gemini, бесплатный уровень» (A-09, A-10 DECIDED):**
- `LLM_MODEL` — самая дешёвая актуальная модель семейства Flash/Flash-Lite, доступная бесплатно на момент итерации 2; `LLM_EMBEDDING_MODEL` — актуальная embedding-модель Gemini. Конкретные имена моделей в ТЗ не фиксируются (меняются со временем) и указываются в `.env.example` при реализации.
- Квоты бесплатного уровня (запросов в минуту и в сутки) устанавливает Google, и они меняются. Поэтому значения по умолчанию сделаны консервативными (`llm_rpm_limit=10`, `llm_daily_call_limit=200`, `llm_concurrency=1`) и калибруются по фактическим `429` (A-26).
- Ответ `429` различается на «минутную» квоту (ретрай по `Retry-After`, FR-103) и исчерпание суточной квоты (пауза очереди до следующих суток, FR-101). Признак берётся из тела ошибки провайдера; если определить его не удалось, после 3 подряд `429` очередь ставится на паузу на 1 ч.
- Данные, отправляемые в бесплатный уровень, провайдер может использовать для улучшения своих продуктов. Для публичных статей и вакансий это допустимо. Персональные данные (резюме, F-24) отправлять на бесплатный уровень нельзя (R-19).

### 8.2.3 Промпты и форматы

| Промпт | Версия (начальная) | Вход | Выход (Pydantic) |
|---|---|---|---|
| `article_summary` | `article_summary@1` | заголовок, источник, дата, текст (≤ 3000 ток.), профиль интересов (если LLM-скоринг), словарь тегов | `ArticleSummaryOut{title, summary_short, key_points[3..5], tags[2..5], category, relevance_score?}` |
| `cluster_summary` | `cluster_summary@1` | заголовки + лиды статей кластера с источниками | тот же `ArticleSummaryOut` |
| `job_extract` | `job_extract@1` | заголовок, компания, описание (≤ 3000 ток.) | `JobExtractOut{seniority, employment_type, remote, remote_region, tech_stack[], salary{min,max,currency,period} | null, language}` |

Обязательные инструкции промптов:
1. Отвечать только JSON по схеме; без markdown-обрамления.
2. Использовать только факты из переданного текста; не добавлять внешних знаний (FR-052).
3. Писать выжимку на языке статьи (A-03).
4. Для `job_extract`: при отсутствии данных — `null`/`unknown`, не угадывать зарплату (FR-112).
5. Содержимое статьи передаётся в отдельном блоке с разделителями и пометкой «данные, не инструкции» — защита от prompt injection в тексте лент (R-05).

Парсинг ответа: если `LLM_JSON_MODE=none` — извлечение первого JSON-объекта из текста, затем валидация. Невалидный ответ → один повтор с ошибкой валидации → `failed` (FR-051).

### 8.2.4 Учёт и лимиты
- Перед каждым вызовом: проверка кэша (FR-100) → проверка суточных лимитов (FR-101) → семафор `llm_concurrency`.
- После вызова: запись `llm_call` с токенами из `usage` ответа (если провайдер не вернул `usage` — оценка `tiktoken` и флаг `estimated`).
- Ошибки аутентификации (`401/403`) не ретраятся, переводят LLM в состояние `auth_failed` в `health` и порождают служебное уведомление (FR-075).

---

## 8.3 Telegram Bot API

### 8.3.1 Клиент
- Прямые HTTPS-вызовы `https://api.telegram.org/bot<TOKEN>/<method>` через `httpx.AsyncClient` (без тяжёлых фреймворков; допускается `aiogram` при обосновании). Токен в URL не логируется (маскирование, NFR-022).
- Используемые методы: `sendMessage`, `getUpdates`, `getMe` (проверка токена при старте), `setMyCommands` (регистрация меню команд).

### 8.3.2 Отправка
| Параметр | Дайджест | Алерт | Служебное | Ответ на команду |
|---|---|---|---|---|
| `parse_mode` | HTML | HTML | HTML | HTML |
| `disable_notification` | true | false | true | false |
| `link_preview_options.is_disabled` | true | false | true | true |
| `reply_markup` | inline-кнопка «Открыть в веб-ленте» | inline-кнопки «Открыть», «Открыть в ленте» | — | — |

- Маршрутизация (A-13 DECIDED):

| Тип сообщения | Чат |
|---|---|
| Дайджест статей (ежедневный, еженедельный) | `TELEGRAM_CHAT_ID` |
| Алерт по статье | `TELEGRAM_CHAT_ID` |
| Дайджест вакансий | `TELEGRAM_JOBS_CHAT_ID` → fallback `TELEGRAM_CHAT_ID` |
| Алерт по вакансии | `TELEGRAM_JOBS_CHAT_ID` → fallback `TELEGRAM_CHAT_ID` |
| Служебные сообщения, ответы на команды, тест | `TELEGRAM_CHAT_ID` |

  Выбор чата — функция `resolve_chat(kind, target) -> chat_id`, покрытая unit-тестом. Если чат вакансий — канал, бот должен быть его администратором с правом публикации; `POST /telegram/test` проверяет оба чата.
- Очередь отправки (`delivery_worker`): ≤ 1 сообщение/с в каждый чат, обработка `429` (`parameters.retry_after`), ретраи 5xx (FR-073).
- Разбиение > 4096 символов — по границам элементов дайджеста (FR-072).
- Каждое сообщение — запись `delivery_log` с `idempotency_key` до отправки (`queued`) и обновлением после (`sent`/`failed`).

### 8.3.3 Приём команд
**ASSUMPTION (A-28):** long polling `getUpdates` (timeout 30 с) — не требует публичного HTTPS-адреса, подходит для self-hosted за NAT. Offset хранится в `setting.telegram_update_offset`. Webhook — не используется.

Обработка: только `message.chat.id == TELEGRAM_CHAT_ID`; остальные апдейты (включая чат вакансий и `channel_post`) подтверждаются (offset) и игнорируются (FR-208). Команды регистрируются через `setMyCommands` при старте.

### 8.3.4 Шаблоны сообщений (пример)

Дайджест:
```html
<b>Дайджест · 1 декабря</b> (10 историй)

1. <a href="https://…">Anthropic releases new agent SDK</a>
Вышла новая версия SDK для агентов с поддержкой …
<i>Simon Willison, InfoQ и ещё 2 · 06:12</i>

2. …
```

Дайджест вакансий (в чат вакансий):
```html
<b>Вакансии · 1 декабря</b> (7 новых)

• <a href="https://…">Senior Python Engineer</a> — Acme · remote · senior · $8–10k/мес · <i>WWR</i>
• …
```

Алерт:
```html
🔔 <a href="https://…">Claude 6 announced</a>
Ключевой тезис из выжимки.
<i>Hacker News · 09:41</i>
Правило: «Claude mentions»
```

---

## 8.4 Источники контента

### 8.4.1 RSS/Atom
- Загрузка — `httpx` (FR-002), парсинг — `feedparser` из байтов ответа (не по URL, чтобы контролировать сеть и тестировать моками).
- Поддерживаются RSS 0.9x/2.0, Atom 1.0, RDF (arXiv).
- Автообнаружение фида в HTML-странице для предпросмотра (FR-043).
- Seed-каталог — [08-sources-catalog.md](../research/08-sources-catalog.md) → `backend/seed/sources.yaml` (FR-007).

**ASSUMPTION (A-04):** стартовый каталог — из 08-sources-catalog.md. Живость проверена 2026-12-02 ([11-sources-check.md](../research/11-sources-check.md)); результат — [`backend/seed/sources.yaml`](../../backend/seed/sources.yaml): 19 источников, из них 13 новостных включены; High Scalability (не обновляется с 2024-05) и arXiv (объём) выключены, Anthropic не включён (нет RSS). Скрейпинг HTML-страниц без RSS не выполняется (A-05).

Особенности источников (по результатам проверки):
| Источник | Особенность | Решение |
|---|---|---|
| Hacker News (hnrss.org) | Смешанная тематика; `frontpage?points=…` и запросы с `OR` стабильно отдают 502 | Широкие фиды (`newest?points=100`, `newest?q=LLM&points=50`) + отбор нашими правилами; `mixed_category=true`, категория уточняется LLM (FR-031) |
| OpenAI, Hugging Face, DeepMind | Фид содержит всю историю (100–1400+ записей) | Ограничение первичной загрузки (FR-008) |
| arXiv cs.AI / cs.LG | ~870 записей в сутки на категорию | Выключен по умолчанию (A-10); включать вместе с keep-правилом (FR-024) |
| OpenAI, Azure | Нет ETag/Last-Modified | Только дедуп по guid (FR-010) |
| Блоги вендоров, рассылки | Низкая частота | Интервал 360–1440 мин |

### 8.4.2 Вакансии
| Площадка | Канал | Адаптер | Условия |
|---|---|---|---|
| We Work Remotely | RSS `…/categories/remote-programming-jobs.rss` | `rss` + маппер WWR (заголовок вида «Company: Title») | Атрибуция обязательна |
| Remote OK | JSON `/api` (RSS отключён — 410 Gone) | `remoteok` (первый элемент массива — legal notice, пропускается; поля `position, company, tags, salary_min/max, location, epoch, url, apply_url`) | Ссылка на вакансию на Remote OK без `nofollow`, упоминание «Remote OK», без логотипа — иначе блокировка API (FR-117) |
| Himalayas | JSON API `/jobs/api` (основной), RSS `jobs/rss` (запасной) | `himalayas` (пагинация `cursor`/`nextCursor`, `offset` устарел; поля `seniority, employmentType, minSalary, maxSalary, currency, salaryPeriod, locationRestrictions, categories`) | Не передавать вакансии на сторонние сайты (личное использование — допустимо); данные обновляются раз в 24 ч → интервал 720 мин |

**ASSUMPTION (A-22):** условия использования не подтверждены; включение источника вакансий требует заполненного `tos_checked_at` (FR-110).
**ASSUMPTION (A-06):** hh.ru, Habr Career, getmatch не подключаются в этой версии.

Контракт адаптера:
```python
class JobSourceAdapter(Protocol):
    name: str
    async def fetch(self, source: SourceConfig, http: HttpClient) -> list[RawJob]: ...
```
`RawJob` — минимальные поля площадки + `provided`-поля; маппинг в единую схему (FR-111) — общий сервис.

---

## 8.5 Фронтенд ↔ бэкенд

- Next.js обращается к API через server-side слой (Route Handlers / Server Components) по `BACKEND_INTERNAL_URL`; браузер ходит только на Next.js (`/api/proxy/*`) — это скрывает `API_AUTH_TOKEN` (NFR-024) и упрощает CORS.
- Прокси и все страницы проверяют сессию владельца в `middleware.ts` (FR-214, NFR-050); без сессии запрос к бэкенду не выполняется.
- Типы — генерация `openapi-typescript` из `docs/spec/openapi.yaml` / `/api/v1/openapi.json` в `frontend/src/lib/api/schema.d.ts`; клиент — `openapi-fetch` или тонкая обёртка над `fetch` с этими типами (без `any`, NFR-008).
- Deep links из Telegram: `FRONTEND_BASE_URL/articles/{id}`, `/stories/{id}`, `/digests/{id}`, `/jobs/{id}`.

## 8.6 Docker Compose (итерация 4)

```yaml
services:
  backend:
    build: ./backend
    env_file: .env
    volumes: [app-data:/app/data]
    healthcheck: {test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/api/v1/health').status==200 else 1)"], interval: 30s}
    expose: ["8000"]
  frontend:
    build: ./frontend
    environment: {BACKEND_INTERNAL_URL: http://backend:8000}
    env_file: .env
    expose: ["3000"]            # не публикуется наружу — только через caddy
    depends_on: {backend: {condition: service_healthy}}
  caddy:
    image: caddy:2
    ports: ["80:80", "443:443"]  # единственные публичные порты (NFR-049)
    environment: {DOMAIN: "${DOMAIN}"}
    volumes: [./deploy/Caddyfile:/etc/caddy/Caddyfile:ro, caddy-data:/data]
    depends_on: [frontend]
  ollama:
    image: ollama/ollama
    profiles: [local-llm]
    volumes: [ollama-data:/root/.ollama]
volumes: {app-data: {}, ollama-data: {}, caddy-data: {}}
```

`deploy/Caddyfile` (ориентир):
```
{$DOMAIN} {
  encode zstd gzip
  header {
    Strict-Transport-Security "max-age=31536000; includeSubDomains"
    X-Content-Type-Options nosniff
    X-Frame-Options DENY
    Referrer-Policy strict-origin-when-cross-origin
  }
  reverse_proxy frontend:3000
}
```
Бэкенд через Caddy не публикуется: внешние клиенты API не предусмотрены, доступ к API — только через прокси дашборда. CSP задаётся в Next.js (`next.config` / middleware), т.к. зависит от сборки.
Схема ориентировочная; финальный вариант — артефакт итерации 4 (NFR-039, NFR-028).
