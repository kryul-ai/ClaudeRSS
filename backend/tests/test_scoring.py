from datetime import UTC, datetime, timedelta

import pytest

from app.scoring.cheap import (
    InterestProfile,
    KeywordMatcher,
    ScoreInput,
    cheap_score,
    freshness_component,
    is_acronym,
    keyword_component,
    tag_component,
)

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
KEYWORDS = ["OOP", "AI", "SAP", "IT", "Claude", "ChatGPT", "Tesla", "Robot"]

pytestmark = pytest.mark.req("FR-054")


@pytest.mark.parametrize(
    ("keyword", "acronym"),
    [
        ("AI", True),
        ("IT", True),
        ("OOP", True),
        ("SAP", True),
        ("C++", True),
        ("Claude", False),
        ("ChatGPT", False),
        ("Robot", False),
        ("LLM agents", False),
    ],
)
def test_is_acronym(keyword: str, acronym: bool) -> None:
    assert is_acronym(keyword) is acronym


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("it is what it is", []),  # «IT» не совпадает с местоимением
        ("Our IT department", ["IT"]),
        ("OpenAI ships a model", []),  # «AI» не внутри слова
        ("Edge AI in wonderland", ["AI"]),
        ("AI-first teams", ["AI"]),
        ("SAP S/4HANA migration", ["SAP"]),
        ("sap flows in trees", []),
        ("Advances in robotics and robots", ["Robot"]),
        ("claude code tips", ["Claude"]),
        ("ChatGPT vs Claude", ["Claude", "ChatGPT"]),
        ("Teslas everywhere", ["Tesla"]),
    ],
)
def test_keyword_matching(text: str, expected: list[str]) -> None:
    assert sorted(KeywordMatcher.from_keywords(KEYWORDS).matches(text)) == sorted(expected)


def test_keyword_component_prefers_title() -> None:
    matcher = KeywordMatcher.from_keywords(KEYWORDS)
    assert keyword_component(matcher, "Claude release", "") == pytest.approx(0.6)
    assert keyword_component(matcher, "Release notes", "about Claude") == pytest.approx(0.2)
    assert keyword_component(matcher, "Claude and Tesla", "") == 1.0  # ограничено сверху
    # слово, найденное в заголовке, не считается повторно в тексте
    assert keyword_component(matcher, "Claude", "Claude again") == pytest.approx(0.6)


def test_tag_and_freshness_components() -> None:
    assert tag_component({"Kafka": 0.8}, ["kafka", "go"]) == pytest.approx(0.8)
    assert tag_component({}, ["kafka"]) == 0.0
    assert freshness_component(NOW, NOW) == 1.0
    assert freshness_component(NOW - timedelta(hours=36), NOW) == pytest.approx(0.5)
    assert freshness_component(NOW - timedelta(days=10), NOW) == 0.0


def _score(
    title: str, *, text: str = "", weight: float = 0.5, hours: int = 0, **profile: object
) -> int:
    p = InterestProfile.model_validate({"keywords": KEYWORDS} | profile)
    item = ScoreInput(title, text, (), weight, NOW - timedelta(hours=hours))
    return cheap_score(item, p, KeywordMatcher.from_keywords(p.keywords), NOW)


def test_scores_are_in_range_and_ordered() -> None:
    hit_two = _score("Claude vs ChatGPT")
    hit_one = _score("What's new in Claude")
    in_text = _score("Weekly notes", text="mentions Tesla once")
    miss = _score("Gardening tips")
    assert 0 <= miss < in_text < hit_one < hit_two <= 100
    assert hit_two == 50 + 10 + 10  # kw 1.0, weight 0.5, свежая


def test_empty_profile_still_scores() -> None:
    # FR-054 AC: пустой профиль → только свежесть и вес источника
    item = ScoreInput("Anything", "", (), 1.0, NOW)
    assert cheap_score(item, InterestProfile(), KeywordMatcher.from_keywords([]), NOW) == 30


def test_profile_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError):
        InterestProfile.model_validate({"keywords": [], "colour": "red"})
