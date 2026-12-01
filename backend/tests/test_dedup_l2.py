from datetime import UTC, datetime, timedelta

import pytest

from app.dedup.l2 import DedupItem, L2Config, find_original, jaccard, match_reason, title_tokens
from app.ingestion.normalize import content_hash, normalize_title, simhash64

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
CONFIG = L2Config()
LONG_TEXT = (
    "The new release improves scheduling latency, adds sidecar containers as a stable feature, "
    "and introduces dynamic resource allocation for accelerators. Operators can now upgrade "
    "clusters with fewer disruptions thanks to improved node draining behaviour."
)

pytestmark = pytest.mark.req("FR-011")


def item(
    key: int,
    title: str,
    *,
    text: str = "",
    source_id: int = 1,
    hours: float = 0,
) -> DedupItem:
    return DedupItem(
        key=key,
        source_id=source_id,
        title_normalized=normalize_title(title),
        simhash=simhash64(f"{title} {text[:300]}"),
        content_hash=content_hash(text or title),
        text_chars=len(text),
        published_at=NOW + timedelta(hours=hours),
    )


@pytest.mark.parametrize(
    ("a", "b"),
    [
        # AC1: регистр и пунктуация
        ("OpenAI releases GPT-6", "OpenAI Releases GPT-6!"),
        # HN-префиксы и суффиксы не мешают
        ("Show HN: A tiny LLM router", "A tiny LLM router"),
        ("Scaling Postgres to 10M users (2026)", "Scaling Postgres to 10M users"),
        # стоп-слова не влияют
        ("The anatomy of a distributed cache", "Anatomy of distributed cache"),
    ],
)
def test_near_identical_titles_are_duplicates(a: str, b: str) -> None:
    assert match_reason(item(1, a), item(2, b, source_id=2), CONFIG) == "title"


@pytest.mark.parametrize(
    ("a", "b"),
    [
        # AC2: разные версии — разные публикации
        ("Kubernetes 1.40 released", "Kubernetes 1.41 released"),
        ("Import AI 482: robots and datacenters", "Import AI 483: robots and datacenters"),
        ("Fragments: November 20", "Fragments: November 21"),
        # пересказ одного события разными словами — это L3, не L2
        (
            "Amazon Ergo: A fast, cost-effective open-weights model",
            "Amazon releases its first open-weight model, Ergo",
        ),
    ],
)
def test_different_publications_are_not_duplicates(a: str, b: str) -> None:
    assert match_reason(item(1, a), item(2, b, source_id=2), CONFIG) is None


def test_version_guard_applies_to_text_similarity_too() -> None:
    a = item(1, "Kubernetes 1.40 released", text=LONG_TEXT)
    b = item(2, "Kubernetes 1.41 released", text=LONG_TEXT)
    assert match_reason(a, b, CONFIG) is None


def test_identical_long_text_with_different_titles_is_duplicate() -> None:
    a = item(1, "Kubernetes release brings sidecars", text=LONG_TEXT)
    b = item(2, "What's new for cluster operators", text=LONG_TEXT)
    assert match_reason(a, b, CONFIG) == "content"


def test_similar_long_text_matches_by_simhash() -> None:
    a = item(1, "Kubernetes release brings sidecars", text=LONG_TEXT)
    b = item(
        2, "Kubernetes release brings sidecars!", text=LONG_TEXT.replace("latency", "latency!")
    )
    assert match_reason(a, b, CONFIG) in {"title", "simhash"}


def test_short_texts_do_not_use_text_similarity() -> None:
    a = item(1, "Weekly links", text="Links.")
    b = item(2, "Interesting reads", text="Links.")
    assert match_reason(a, b, CONFIG) is None


def test_single_token_titles_are_not_matched_by_title() -> None:
    assert match_reason(item(1, "Changelog"), item(2, "Changelog!"), CONFIG) is None


def test_window_limit() -> None:
    # AC3: за пределами окна 72 ч не сравниваются
    a = item(1, "OpenAI releases GPT-6")
    b = item(2, "OpenAI releases GPT-6", hours=73)
    assert match_reason(a, b, CONFIG) is None
    assert match_reason(a, item(3, "OpenAI releases GPT-6", hours=71), CONFIG) == "title"


def test_thresholds_are_configurable() -> None:
    # AC4 (через параметры; API настроек — в T1.8)
    a = item(1, "DoorDash cuts LLM search costs by 98%")
    b = item(2, "DoorDash reduced LLM search costs by 98% without losing accuracy")
    assert match_reason(a, b, CONFIG) is None
    assert match_reason(a, b, L2Config(title_threshold=0.4)) == "title"


def test_find_original_returns_earliest_in_pool_order() -> None:
    first, second = item(10, "OpenAI releases GPT-6"), item(11, "OpenAI releases GPT-6.")
    found = find_original(item(12, "OpenAI Releases GPT-6!"), [first, second], CONFIG)
    assert found is not None and found[0].key == 10


def test_find_original_skips_itself() -> None:
    same = item(1, "OpenAI releases GPT-6")
    assert find_original(same, [same], CONFIG) is None


def test_title_tokens_and_jaccard() -> None:
    a = title_tokens(normalize_title("The new Postgres planner"))
    assert a == frozenset({"postgres", "planner"})
    assert jaccard(a, frozenset({"postgres", "planner", "explained"})) == pytest.approx(2 / 3)
    assert jaccard(frozenset(), a) == 0.0
