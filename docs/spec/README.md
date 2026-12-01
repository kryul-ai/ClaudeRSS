# Техническое задание: AI News & Jobs Aggregator

| Параметр | Значение |
|---|---|
| Версия ТЗ | 0.4 (черновик для согласования; приняты решения A-01, A-09, A-10, A-13, A-14, A-18, A-25) |
| Дата | 2026-12-01 |
| Основание | [`initial_requirements.txt`](../../initial_requirements.txt), пакет ресерча [`docs/research/`](../research/README.md) |
| Статус | Draft. Открытые вопросы зафиксированы как `ASSUMPTION`, см. [13-assumptions.md](13-assumptions.md) |

## Состав документа

| № | Раздел | Файл |
|---|---|---|
| 1 | Обзор и цели | [01-overview.md](01-overview.md) |
| 2 | Глоссарий | [02-glossary.md](02-glossary.md) |
| 3 | Роли и сценарии | [03-roles-and-scenarios.md](03-roles-and-scenarios.md) |
| 4 | Функциональные требования (FR-xxx) | [04-functional-requirements.md](04-functional-requirements.md) |
| 5 | Нефункциональные требования (NFR-xxx) | [05-non-functional-requirements.md](05-non-functional-requirements.md) |
| 6 | Доменная модель и схема БД | [06-domain-model-and-db.md](06-domain-model-and-db.md) |
| 7 | REST API контракт | [07-api-contract.md](07-api-contract.md) + [openapi.yaml](openapi.yaml) |
| 8 | Интеграции (LLM, Telegram, источники) | [08-integrations.md](08-integrations.md) |
| 9 | План итераций | [09-iteration-plan.md](09-iteration-plan.md) |
| 10 | Тест-план | [10-test-plan.md](10-test-plan.md) |
| 11 | Риски | [11-risks.md](11-risks.md) |
| — | Backlog (Could / Won't) | [12-backlog.md](12-backlog.md) |
| — | Допущения и решения (ASSUMPTION) | [13-assumptions.md](13-assumptions.md) |

## История изменений

| Версия | Дата | Изменения |
|---|---|---|
| 0.1 | 2026-12-01 | Первая редакция по research pack |
| 0.2 | 2026-12-01 | Решения владельца: схема готова к нескольким пользователям (A-01); Gemini, бесплатный уровень, лимиты и отбор в LLM (A-09, A-10); два Telegram-чата — новости и вакансии (A-13). Затронуты FR-050, FR-060, FR-080, FR-090, FR-101, FR-103, FR-116, FR-208, §6, §8, OpenAPI, тесты TC-051…056, риски R-02, R-14, R-19 |
| 0.3 | 2026-12-02 | Решения владельца: дайджест 08:00, топ-10 (A-14); VPS с доступом из интернета (A-18). Следствие (A-25): обязательный API-токен, вход в дашборд по паролю (новое FR-214), HTTPS через Caddy (NFR-049, NFR-050), тесты TC-057…061, риск R-20 |
| 0.4 | 2026-12-02 | Проверка живости источников ([11-sources-check.md](../research/11-sources-check.md)), seed `backend/seed/sources.yaml`. Новое FR-008 (ограничение первичной загрузки); FR-110 — курсор Himalayas, RemoteOK только API; FR-117 — условия Remote OK (`rel="noopener"`); тесты TC-062…064 |

## Условные обозначения

- **FR-xxx** — функциональное требование; **NFR-xxx** — нефункциональное; **A-xx** — допущение; **R-xx** — риск; **F-xx** — фича из [02-feature-matrix.md](../research/02-feature-matrix.md) (обеспечивает трассировку).
- Приоритеты по MoSCoW: **Must** — обязательно для релиза; **Should** — входит в релиз, может быть упрощено; **Could** — в [Backlog](12-backlog.md).
- `ASSUMPTION (A-xx)` — решение принято по умолчанию без ответа заказчика; подлежит пересмотру. Полный реестр — [13-assumptions.md](13-assumptions.md).
- Ключевые слова «должен», «обязан» означают обязательность; «рекомендуется» — желательность.

## Трассировка фич → требований

| Фича | Приоритет | Требования | Итерация |
|---|---|---|---|
| F-01 Регулярный сбор RSS | Must | FR-001…FR-008 | 1 (расписание финализируется в 4) |
| F-02 Дедупликация L1/L2 | Must | FR-010…FR-014 | 1 |
| F-03 Фильтры block/keep | Must | FR-020…FR-025 | 1 |
| F-04 Категории | Must | FR-030, FR-031 | 1 / 2 |
| F-05 REST API | Must | FR-040…FR-047 | 1 |
| F-06 AI-выжимка | Must | FR-050…FR-055 | 2 |
| F-07 Кластеры «истории» | Must | FR-060…FR-063 | 2 |
| F-08 Дайджест в Telegram | Must | FR-070…FR-075 | 2 |
| F-09 Мгновенные алерты | Must | FR-080…FR-082 | 2 |
| F-10 Выбор LLM-провайдера | Must | FR-090, FR-091 | 2 |
| F-11 Кэш и контроль стоимости | Must | FR-100…FR-104 | 2 |
| F-12 Вакансии | Must | FR-110…FR-117 | 1–2 |
| — Хранение и очистка данных | Must | FR-120 | 1 |
| F-13 Веб-лента | Should | FR-200…FR-202 | 3 |
| F-14 Быстрые действия в карточке | Should | FR-203 | 3 |
| F-15 Управление источниками в UI | Should | FR-204 | 3 |
| F-16 Раздел «Истории» | Should | FR-205 | 3 |
| F-17 Фильтры вакансий | Should | FR-206 | 3 |
| F-18 Редактор правил с превью | Should | FR-207 | 3 |
| F-19 Команды Telegram-бота | Should | FR-208 | 3 |
| F-20 Тёмная тема, адаптивность | Should | FR-209 | 3 |
| — Состояния UI, настройки, статистика LLM | Should | FR-210…FR-213 | 3 |
| — Вход в дашборд (следствие A-18) | Must | FR-214 | 3 |
| F-21…F-28 | Could | → [Backlog](12-backlog.md) | после релиза |
