# 06. Агрегация вакансий по программированию

Вакансии — отдельный конвейер, отдельные таблицы и UI-раздел (см. [03-ingestion-and-dedup.md](03-ingestion-and-dedup.md), раздел 3.6).

## 6.1 Источники

Проверено в ресерче (статус доступа и условия — проверить перед запуском):

| Источник | Доступ | Что известно | Условия |
|---|---|---|---|
| **Himalayas** | Бесплатный JSON API без ключа; RSS `himalayas.app/jobs/rss`; OpenAPI `himalayas.app/docs/openapi.json` | Browse: параметры `offset`, `limit` (макс. 20); поиск `/jobs/api/search` с keyword и сортировкой; данные обновляются раз в 24 ч | Не передавать вакансии на сторонние сайты |
| **RemoteOK** | JSON `/api`, RSS `/remote-jobs.rss`, фильтр по тегам | Бесплатно | Проверить правила использования |
| **We Work Remotely** | RSS `weworkremotely.com/remote-jobs.rss`, категории (в т.ч. programming) | Публичный RSS | Указывать ссылку на WWR (атрибуция) |
| **Jobicy / Only New** | через агрегаторы-акторы (Apify) | Есть в сторонних обзорах | Проверить напрямую |

Российский рынок (hh.ru, getmatch, Habr Career) в ресерче **не проверен на доступ к API** — требуется отдельная проверка условий, возможно потребуется только RSS-подход или ручной список.

## 6.2 Единая схема вакансии

Поля, которые нужны независимо от источника:

- `id`, `source`, `source_url`, `external_id`
- `title`, `company`, `description_text`
- `location`, `remote` (bool / region)
- `employment_type` (full/part/contract), `seniority` (junior/middle/senior/lead — извлекается)
- `salary_min`, `salary_max`, `salary_currency`, `salary_period` — если указано
- `tech_stack` (список тегов), `language` (язык описания)
- `published_at`, `last_seen_at`, `status` (active / expired)

## 6.3 Извлечение полей через LLM

- Многие источники отдают описание без структуры — `seniority`, `tech_stack`, зарплата извлекаются LLM по схеме (см. [04-ai-summarization.md](04-ai-summarization.md), раздел 4.2).
- Извлечённые поля помечаются источником: `extracted` vs `provided`.
- Зарплата: если не распознана — `null`, не выдумывать.

## 6.4 Дедупликация вакансий

- Ключ: `(company_normalized, title_normalized, location_normalized)` + L2-сходство описания.
- Одна вакансия может прийти с нескольких площадок — хранить список `sources`.
- Вакансия «expired», если не встречается в фиде N дней.

## 6.5 Фильтры и подписки

Минимальный набор (как в Hirify/getmatch):
- ключевые слова, стек (теги), грейд, удалёнка/локация, язык описания;
- зарплата от N (**только если поле заполнено**; иначе фильтр «не учитывать вакансии без зарплаты» — переключатель);
- исключение компаний и слов.

Примечание: зарплатный фильтр в найденных продуктах не подтверждён — в ТЗ зафиксировать как требование продукта, а не как «как у аналогов».

## 6.6 Уведомления

- Мгновенный алерт в Telegram по сохранённому поиску (Should).
- Дайджест новых вакансий по расписанию (Must, если вакансии в первой версии).

## 6.7 Персонализация (Could)

- Загрузка резюме (PDF/текст) → извлечение навыков → матчинг с вакансиями (Helly, LazyJumys). Требует отдельного решения по хранению персональных данных — см. [10-open-questions.md](10-open-questions.md).

## 6.8 Юридические и этические ограничения

- Соблюдать `robots.txt` и условия API каждого источника; не скрейпить там, где запрещено.
- Не хранить персональные данные рекрутеров сверх публичной информации вакансии.
- Атрибуция источника в каждой карточке.

## Источники
- Himalayas API: https://himalayas.app/docs/remote-jobs-api ; https://himalayas.app/api
- RemoteOK: https://remoteok.featurebase.app/help/articles/3140840-is-there-an-api-or-rssjson-feed-of-remote-jobs
- We Work Remotely: https://weworkremotely.com/remote-job-rss-feed
- Hirify: https://hirify.me ; getmatch: https://habr.com/en/companies/getmatch/profile ; Helly: https://www.producthunt.com/p/helly
