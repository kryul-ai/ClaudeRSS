"""Дешёвый скоринг релевантности без LLM (FR-054 п.1). Чистые функции.

score = 100 × clamp(0.5·keyword_match + 0.2·tag_match + 0.2·source_weight + 0.1·freshness)

Ключевые слова профиля:
- аббревиатуры (≤ 4 символов, без строчных букв: «AI», «IT», «OOP», «SAP») — с учётом регистра и
  только целым словом, иначе «IT» совпадает с английским «it» почти в каждом тексте;
- остальные — без учёта регистра, с окончаниями («Robot» → robots, robotics).
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

FRESHNESS_HORIZON = timedelta(hours=72)
TITLE_HIT_WEIGHT = 0.6
TEXT_HIT_WEIGHT = 0.2
TEXT_SCAN_CHARS = 5_000


class InterestProfile(BaseModel):
    """Профиль интересов (setting `interest_profile`, схема InterestProfile в openapi.yaml)."""

    model_config = ConfigDict(extra="forbid")

    keywords: list[str] = Field(default_factory=list, max_length=200)
    tags: dict[str, float] = Field(default_factory=dict)
    description: str = Field(default="", max_length=2000)


def is_acronym(keyword: str) -> bool:
    letters = [c for c in keyword if c.isalpha()]
    return 0 < len(keyword) <= 4 and bool(letters) and not any(c.islower() for c in letters)


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword.strip())
    if is_acronym(keyword):
        return re.compile(rf"(?<!\w){escaped}(?!\w)")
    return re.compile(rf"(?<!\w){escaped}\w*", re.IGNORECASE)


@dataclass(frozen=True)
class KeywordMatcher:
    keywords: tuple[str, ...]
    patterns: tuple[re.Pattern[str], ...] = field(default=(), compare=False)

    @classmethod
    def from_keywords(cls, keywords: Iterable[str]) -> "KeywordMatcher":
        cleaned = tuple(dict.fromkeys(k.strip() for k in keywords if k.strip()))
        return cls(cleaned, tuple(_keyword_pattern(k) for k in cleaned))

    def matches(self, text: str) -> list[str]:
        return [k for k, p in zip(self.keywords, self.patterns, strict=True) if p.search(text)]


@dataclass(frozen=True)
class ScoreInput:
    title: str
    text: str
    tags: Sequence[str]
    source_weight: float
    published_at: datetime


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def keyword_component(matcher: KeywordMatcher, title: str, text: str) -> float:
    in_title = set(matcher.matches(title))
    in_text = set(matcher.matches(text[:TEXT_SCAN_CHARS])) - in_title
    return _clamp(TITLE_HIT_WEIGHT * len(in_title) + TEXT_HIT_WEIGHT * len(in_text))


def tag_component(profile_tags: dict[str, float], tags: Sequence[str]) -> float:
    if not profile_tags or not tags:
        return 0.0
    weights = {k.lower(): _clamp(v) for k, v in profile_tags.items()}
    return max((weights.get(t.lower(), 0.0) for t in tags), default=0.0)


def freshness_component(published_at: datetime, now: datetime) -> float:
    age = now - published_at
    return _clamp(1 - age / FRESHNESS_HORIZON)


def cheap_score(
    item: ScoreInput, profile: InterestProfile, matcher: KeywordMatcher, now: datetime
) -> int:
    value = (
        0.5 * keyword_component(matcher, item.title, item.text)
        + 0.2 * tag_component(profile.tags, item.tags)
        + 0.2 * _clamp(item.source_weight)
        + 0.1 * freshness_component(item.published_at, now)
    )
    return round(100 * _clamp(value))
