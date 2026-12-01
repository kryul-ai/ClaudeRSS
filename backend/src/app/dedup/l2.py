"""Дедупликация L2 — «почти точные» дубли (FR-011). Чистые функции без I/O.

Две публикации считаются дублями, если они в одном окне времени и выполнено одно из условий:
- Jaccard по словам нормализованного заголовка (без стоп-слов) ≥ порога;
- у обеих достаточно текста и SimHash(заголовок + начало текста) отличается ≤ N бит;
- у обеих достаточно текста и он совпадает после нормализации (content_hash).

Защита от ложных срабатываний: если в заголовках разные числа («Kubernetes 1.40» / «1.41»,
«Import AI 482» / «483») — это разные публикации, какой бы ни была похожесть остального.

Пересказы одного события разными словами — не L2, а кластеризация L3 (FR-060, итерация 2).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.ingestion.normalize import hamming_distance

_STOP_WORDS_TEXT = (
    # en
    "a an the of to in on for and or nor but with without by at from as is are was were be been "
    "being it its this that these those how why what when who whom which new your you we our us "
    "my i me he she they them their his her vs via into onto about over under after before up "
    "down out off than then so not no do does did can could will would should may might just "
    # ru
    "и в во на с со по к ко о об от до для из у за что как это не ни но а же ли бы то так "
    "его ее её их он она они мы вы я"
)
STOP_WORDS = frozenset(_STOP_WORDS_TEXT.split())


@dataclass(frozen=True)
class L2Config:
    window: timedelta = timedelta(hours=72)
    title_threshold: float = 0.8
    simhash_distance: int = 3
    min_text_chars: int = 200  # SimHash/хэш текста — только для статей с осмысленным текстом


@dataclass(frozen=True)
class DedupItem:
    key: int  # id статьи (или временный ключ для записей текущей пачки)
    source_id: int
    title_normalized: str
    simhash: int
    content_hash: str
    text_chars: int
    published_at: datetime


def title_tokens(title_normalized: str) -> frozenset[str]:
    return frozenset(t for t in title_normalized.split() if t not in STOP_WORDS)


def _numbers(tokens: frozenset[str]) -> frozenset[str]:
    return frozenset(t for t in tokens if any(c.isdigit() for c in t))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def match_reason(a: DedupItem, b: DedupItem, config: L2Config) -> str | None:
    """Причина совпадения ('title', 'simhash', 'content') или None."""
    if abs(a.published_at - b.published_at) > config.window:
        return None
    tokens_a, tokens_b = title_tokens(a.title_normalized), title_tokens(b.title_normalized)
    if _numbers(tokens_a) != _numbers(tokens_b):
        return None
    if len(tokens_a) >= 2 and jaccard(tokens_a, tokens_b) >= config.title_threshold:
        return "title"
    if a.text_chars >= config.min_text_chars and b.text_chars >= config.min_text_chars:
        if a.content_hash == b.content_hash:
            return "content"
        if hamming_distance(a.simhash, b.simhash) <= config.simhash_distance:
            return "simhash"
    return None


def find_original(
    item: DedupItem, pool: Iterable[DedupItem], config: L2Config
) -> tuple[DedupItem, str] | None:
    """Первая (в порядке пула — от ранних к поздним) публикация, дублем которой является item."""
    for candidate in pool:
        if candidate.key == item.key:
            continue
        reason = match_reason(item, candidate, config)
        if reason is not None:
            return candidate, reason
    return None
