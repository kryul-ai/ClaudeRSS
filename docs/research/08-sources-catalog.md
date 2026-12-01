# 08. Стартовый каталог RSS-источников

Seed-данные для первого запуска. **Перед включением все URL нужно проверить** (доступность, наличие RSS, частота обновлений) — в этом ресерче фиды не проверялись на живость.

Категории из `initial_requirements.txt`: архитектура ПО, ИИ, вакансии по программированию.

## 8.1 Архитектура ПО

| Название | Тип | URL (проверить) | Примечание |
|---|---|---|---|
| Martin Fowler — blog | блог | https://martinfowler.com/feed.atom | Архитектура, паттерны |
| InfoQ — Architecture | новости | https://feed.infoq.com/architecture-design/ | Доклады и статьи |
| The Pragmatic Engineer | блог | https://newsletter.pragmaticengineer.com/feed | Инженерные практики |
| High Scalability | блог | https://highscalability.com/feed/ | Кейсы масштабирования |
| AWS Architecture Blog | блог вендора | https://aws.amazon.com/blogs/architecture/feed/ | Облачная архитектура |
| Microsoft Azure Architecture | блог вендора | проверить | — |
| Hacker News (front page 50+) | агрегатор | https://hnrss.org/frontpage?points=50 | Фильтр по очкам |

## 8.2 ИИ

| Название | Тип | URL (проверить) | Примечание |
|---|---|---|---|
| Anthropic News | вендор | проверить наличие RSS | Может не быть фида — тогда скрейпинг запрещён без проверки; использовать страницу-список |
| OpenAI Blog | вендор | проверить наличие RSS | Аналогично |
| Google DeepMind Blog | вендор | проверить | — |
| Hugging Face Blog | блог | https://huggingface.co/blog/feed.xml | Модели и инструменты |
| The Gradient | блог | проверить | Исследования |
| arXiv cs.AI / cs.LG | препринты | https://rss.arxiv.org/rss/cs.AI | Высокий объём → нужен фильтр |
| Simon Willison's Weblog | блог | https://simonwillison.net/atom/everything/ | Практика LLM |
| Import AI (Jack Clark) | рассылка | проверить | — |
| Hacker News (ИИ по ключевым словам) | агрегатор | через фильтр по hnrss | Фильтр «AI/LLM» |

## 8.3 Вакансии по программированию

| Название | Тип | URL (проверить) | Примечание |
|---|---|---|---|
| We Work Remotely — programming | доска | https://weworkremotely.com/categories/remote-programming-jobs.rss | Атрибуция обязательна |
| We Work Remotely — все | доска | https://weworkremotely.com/remote-jobs.rss | — |
| RemoteOK (фильтр по тегам) | доска | https://remoteok.com/remote-jobs.rss | Фильтр по тегам python, backend и т.д. |
| Himalayas | доска | https://himalayas.app/jobs/rss | Также JSON API — см. [06-jobs-aggregation.md](06-jobs-aggregation.md) |

Российские доски (hh.ru, Habr Career) — не включены: условия доступа не проверены.

## 8.4 Правила ведения каталога

- Каждый источник: `name`, `url`, `category`, `type` (feed / api), `language`, `enabled`, `check_interval`, `notes`.
- Каталог — seed-файл (JSON или YAML) в репозитории, не секреты; импорт при первом запуске.
- Источники с нерабочим фидом помечаются `degraded` автоматически (см. [03-ingestion-and-dedup.md](03-ingestion-and-dedup.md)).

## Источники
Адреса взяты из общих знаний о сайтах и должны быть проверены. Для вакансий см. ссылки в [06-jobs-aggregation.md](06-jobs-aggregation.md).
