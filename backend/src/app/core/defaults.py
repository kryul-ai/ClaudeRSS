"""Значения по умолчанию бизнес-параметров (§4.14 ТЗ, A-26).

Сейчас — константы; в части 4 итерации 1 станут значениями по умолчанию для таблицы `setting`
(редактируемы через PUT /api/v1/settings).
"""

from datetime import timedelta

FETCH_CONCURRENCY = 5
SOURCE_DEGRADED_AFTER = 3
SOURCE_DISABLED_AFTER = 10
MAX_BACKOFF = timedelta(hours=24)

INITIAL_BACKFILL_DAYS = 3
INITIAL_BACKFILL_MAX_ITEMS = 30

DEDUP_L1_WINDOW_DAYS = 30

FETCH_RUNS_KEPT_PER_SOURCE = 100
SCHEDULER_TICK_SECONDS = 60
