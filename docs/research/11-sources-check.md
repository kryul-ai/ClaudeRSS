# 11. Проверка живости источников

Дата проверки: 2026-12-02. Метод: HTTP GET с `User-Agent: T.RSS-Aggregator/0.1`, таймаут 20 с, разбор формата (RSS/Atom/RDF/JSON), подсчёт записей и даты последней записи. Проблемные URL проверены повторно. Результат перенесён в [`backend/seed/sources.yaml`](../../backend/seed/sources.yaml).

## Итог

| Источник | URL | Статус | Записей | Последняя запись | ETag / LM | Решение |
|---|---|---|---|---|---|---|
| Martin Fowler | martinfowler.com/feed.atom | ✅ Atom | 30 | 2026-11-20 | да / да | Включён |
| InfoQ — Architecture | feed.infoq.com/architecture-design/ | ✅ RSS | 15 | 2026-12-01 | да / да | Включён |
| The Pragmatic Engineer | newsletter.pragmaticengineer.com/feed | ✅ RSS | 20 | 2026-12-01 | да / нет | Включён |
| High Scalability | highscalability.com/feed/ → /rss/ | ⚠️ RSS, не обновляется | 15 | **2024-05-09** | да / нет | Выключен (неактивен) |
| AWS Architecture Blog | aws.amazon.com/blogs/architecture/feed/ | ✅ RSS | 20 | 2026-11-20 | нет / да | Включён |
| Azure Architecture Blog | techcommunity.microsoft.com/…AzureArchitectureBlog | ✅ RSS (найден) | 20 | 2026-12-01 | нет / нет | Включён |
| HN front page 50+ | hnrss.org/frontpage?points=50 | ❌ 502 (стабильно) | — | — | — | Заменён на `hnrss.org/newest?points=100` ✅ |
| HN (ИИ по ключевым словам) | hnrss.org/newest?q=AI+OR+LLM+OR+GPT&points=50 | ❌ 502 (стабильно) | — | — | — | Заменён на `hnrss.org/newest?q=LLM&points=50` ✅ |
| Anthropic News | anthropic.com/{rss.xml, news/rss.xml, feed.xml, news/feed} | ❌ 404; на /news, /research, /engineering нет `<link rel=alternate>` | — | — | — | Не включён (RSS нет, скрейпинг — Won't) |
| OpenAI News | openai.com/news/rss.xml | ✅ RSS (найден) | **1434** | 2026-12-01 | нет / нет | Включён; нужна FR-008 |
| Google DeepMind | deepmind.google/blog/rss.xml | ✅ RSS (найден) | 100 | 2026-12-01 | да / нет | Включён |
| Hugging Face Blog | huggingface.co/blog/feed.xml | ✅ RSS | **922** | 2026-12-01 | да / нет | Включён; нужна FR-008 |
| The Gradient | thegradient.pub/rss/ | ✅ RSS (найден), редкие публикации | 15 | 2026-02-18 | да / нет | Включён, интервал 24 ч |
| arXiv cs.AI | rss.arxiv.org/rss/cs.AI | ✅ RSS | **872/сутки** | 2026-12-01 | да / нет | Выключен (объём vs. бесплатный LLM) |
| arXiv cs.LG | rss.arxiv.org/rss/cs.LG | ✅ RSS | **860/сутки** | 2026-12-01 | да / нет | Выключен |
| Simon Willison | simonwillison.net/atom/everything/ | ✅ Atom | 30 | 2026-12-01 | нет / да | Включён |
| Import AI | importai.substack.com/feed | ✅ RSS (найден) | 20 | 2026-11-30 | да / нет | Включён |
| WWR — Programming | weworkremotely.com/categories/remote-programming-jobs.rss | ✅ RSS | 25 | 2026-11-11 | да / нет | Выключен до ToS |
| WWR — все | weworkremotely.com/remote-jobs.rss | ✅ RSS | 100 | 2026-12-01 | да / нет | Не включён (не только программирование) |
| RemoteOK RSS | remoteok.com/remote-jobs.rss | ❌ **410 Gone** | — | — | — | Только JSON API |
| RemoteOK API | remoteok.com/api | ✅ JSON | 101 | 2026-11-30 | нет / нет | Выключен до ToS |
| Himalayas RSS | himalayas.app/jobs/rss | ✅ RSS | 100 | 2026-12-01 | нет / да | Запасной вариант |
| Himalayas API | himalayas.app/jobs/api | ✅ JSON | 20/стр. | 2026-12-01 | нет / да | Основной канал, выключен до ToS |

## Находки, влияющие на ТЗ

1. **Большие фиды с полной историей** (OpenAI — 1434 записи, Hugging Face — 922, DeepMind — 100). Без ограничения первый сбор создаст тысячи статей и выберет дневную квоту LLM. → Новое требование **FR-008** «Ограничение первичной загрузки».
2. **arXiv — ~1700 записей в сутки** на две категории. Это несовместимо с бесплатным уровнем LLM (200 вызовов в сутки, A-10). → arXiv выключен в seed; включать только вместе с keep-правилом.
3. **hnrss.org нестабилен для части запросов**: `frontpage?points=…` и запросы с `OR` стабильно отдают 502, простые запросы работают. → Брать широкие фиды HN и фильтровать своими правилами, а не запросами hnrss.
4. **RemoteOK RSS отключён (410)** — только JSON API. Условия API: ссылка на вакансию на Remote OK **без `nofollow`**, упоминание Remote OK как источника, логотип не использовать. Это расходится с FR-205: там для внешних ссылок требуется `rel="noopener noreferrer"`, а `noreferrer` скрывает переход от площадки. → Для ссылок на вакансии — `rel="noopener"`.
5. **Himalayas API: пагинация через `offset` устарела** (с 2026-08), нужно использовать `cursor`/`nextCursor`. API отдаёт структурированные `seniority`, `employmentType`, зарплату — меньше LLM-извлечения (важно при A-10). → Обновить FR-110.
6. **Anthropic не публикует RSS.** Источник не включён; вернуться, если появится официальный фид.
7. **High Scalability не обновляется с 2024-05** — выключен.
8. Conditional GET (ETag или Last-Modified) поддерживают 16 из 19 измеренных живых источников; у OpenAI, Azure и RemoteOK — нет, для них работает только дедуп по guid (FR-010).

## Как повторить

Скрипт проверки не входит в репозиторий. В итерации 1 проверку выполняет сам бэкенд: `POST /api/v1/sources/preview` для каждого URL seed-файла (задача T1.10).
