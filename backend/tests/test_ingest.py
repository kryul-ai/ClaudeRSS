"""Сервис сбора: сеть — respx, DNS — фейк, время — фиксированные часы."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
import respx
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from app.core.config import Settings
from app.core.defaults import INITIAL_BACKFILL_MAX_ITEMS
from app.db.engine import create_db_engine
from app.db.migrate import upgrade_to_head
from app.db.models import OWNER_USER_ID, Article, FetchRun, Rule, RuleHit, Source
from app.ingestion.http import FeedFetcher, create_http_client
from app.scoring.cheap import InterestProfile
from app.services.ingest import Ingestor, recover_interrupted_runs
from app.services.settings import set_interest_profile

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
FEED_A = "https://a.example.com/feed"
FEED_B = "https://b.example.com/feed"


async def fake_resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def rss(items: list[tuple[str, str, datetime]], title: str = "Feed") -> bytes:
    """items: (guid, link, published)."""
    body = "".join(
        f"<item><title>Post {guid}</title><link>{link}</link><guid>{guid}</guid>"
        f"<pubDate>{format_datetime(published)}</pubDate>"
        f"<description>Body of {guid}</description></item>"
        for guid, link, published in items
    )
    return (
        f'<?xml version="1.0"?><rss version="2.0"><channel><title>{title}</title>'
        f"{body}</channel></rss>"
    ).encode()


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    eng = create_db_engine(settings.database_url)
    upgrade_to_head(eng)
    yield eng
    eng.dispose()


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with create_http_client() as client:
        yield client


@pytest.fixture
def clock() -> Clock:
    return Clock(NOW)


@pytest.fixture
def ingestor(engine: Engine, http: httpx.AsyncClient, clock: Clock) -> Ingestor:
    return Ingestor(engine, FeedFetcher(http, resolver=fake_resolver), clock=clock)


def add_source(engine: Engine, url: str, **overrides: object) -> int:
    values: dict[str, object] = {
        "name": url,
        "url": url,
        "canonical_url": url,
        "category": "ai",
    }
    values.update(overrides)
    with Session(engine) as session:
        source = Source.model_validate(values)
        session.add(source)
        session.commit()
        assert source.id is not None
        return source.id


def articles(engine: Engine) -> list[Article]:
    with Session(engine) as session:
        return list(session.exec(select(Article).order_by(col(Article.id))).all())


def load_source(engine: Engine, source_id: int) -> Source:
    with Session(engine) as session:
        source = session.get(Source, source_id)
        assert source is not None
        return source


@pytest.mark.req("FR-001")
@respx.mock
async def test_first_fetch_stores_recent_entries(engine: Engine, ingestor: Ingestor) -> None:
    sid = add_source(engine, FEED_A)
    respx.get(FEED_A).respond(
        200,
        content=rss([("1", "https://a.example.com/p1", NOW - timedelta(hours=1))]),
        headers={"ETag": '"v1"'},
    )

    result = await ingestor.ingest_source(sid)

    assert (result.status, result.new_items) == ("success", 1)
    stored = articles(engine)
    assert [a.guid for a in stored] == ["1"]
    assert stored[0].category == "ai"
    source = load_source(engine, sid)
    assert source.etag == '"v1"'
    assert source.status == "ok"
    assert source.last_success_at == NOW
    assert source.next_fetch_at == NOW + timedelta(minutes=60)


@pytest.mark.req("FR-008")
@respx.mock
async def test_initial_backfill_limits_history(engine: Engine, ingestor: Ingestor) -> None:
    # TC-062: большая лента с историей → ≤ 30 записей не старше 3 дней
    items = [
        (str(i), f"https://a.example.com/p{i}", NOW - timedelta(hours=2 * i)) for i in range(200)
    ]
    sid = add_source(engine, FEED_A)
    respx.get(FEED_A).respond(200, content=rss(items))

    result = await ingestor.ingest_source(sid)

    stored = articles(engine)
    assert len(stored) == INITIAL_BACKFILL_MAX_ITEMS
    assert all(a.published_at >= NOW - timedelta(days=3) for a in stored)
    assert result.skipped_old == 200 - INITIAL_BACKFILL_MAX_ITEMS


@pytest.mark.req("FR-008")
@respx.mock
async def test_old_entries_are_not_added_later(
    engine: Engine, ingestor: Ingestor, clock: Clock
) -> None:
    sid = add_source(engine, FEED_A)
    old = ("old", "https://a.example.com/old", NOW - timedelta(days=10))
    fresh = ("new", "https://a.example.com/new", NOW - timedelta(hours=1))
    route = respx.get(FEED_A)
    route.respond(200, content=rss([fresh, old]))
    await ingestor.ingest_source(sid)

    clock.now = NOW + timedelta(hours=2)
    newer = ("newer", "https://a.example.com/newer", NOW + timedelta(hours=1))
    route.respond(200, content=rss([newer, fresh, old]))
    result = await ingestor.ingest_source(sid)

    assert result.new_items == 1
    assert sorted(a.guid for a in articles(engine)) == ["new", "newer"]


@pytest.mark.req("FR-001")
@respx.mock
async def test_refetch_is_idempotent(engine: Engine, ingestor: Ingestor) -> None:
    sid = add_source(engine, FEED_A)
    respx.get(FEED_A).respond(
        200, content=rss([("1", "https://a.example.com/p1", NOW - timedelta(hours=1))])
    )
    await ingestor.ingest_source(sid)
    result = await ingestor.ingest_source(sid)

    assert result.new_items == 0
    assert len(articles(engine)) == 1


@pytest.mark.req("FR-002")
@respx.mock
async def test_not_modified_resets_errors(engine: Engine, ingestor: Ingestor) -> None:
    sid = add_source(engine, FEED_A, etag='"v1"', error_count=2, last_success_at=NOW)
    route = respx.get(FEED_A).respond(304)

    result = await ingestor.ingest_source(sid)

    assert result.status == "not_modified"
    assert route.calls.last.request.headers["If-None-Match"] == '"v1"'
    assert load_source(engine, sid).error_count == 0


@pytest.mark.req("FR-003")
@respx.mock
async def test_failures_degrade_then_disable_source(engine: Engine, ingestor: Ingestor) -> None:
    sid = add_source(engine, FEED_A)
    respx.get(FEED_A).respond(500)

    for _ in range(3):
        result = await ingestor.ingest_source(sid)
    assert result.error_code == "http_error"
    source = load_source(engine, sid)
    assert (source.status, source.error_count) == ("degraded", 3)
    assert source.last_error is not None and "HTTP 500" in source.last_error

    for _ in range(7):
        await ingestor.ingest_source(sid)
    source = load_source(engine, sid)
    assert (source.status, source.next_fetch_at) == ("disabled", None)
    assert sid not in ingestor.due_source_ids()

    with Session(engine) as session:
        runs = session.exec(select(FetchRun).where(FetchRun.source_id == sid)).all()
    assert len(runs) == 10
    assert all(r.status == "error" and r.error_code == "http_error" for r in runs)


@pytest.mark.req("FR-010")
@respx.mock
async def test_same_url_from_two_sources_is_l1_duplicate(
    engine: Engine, ingestor: Ingestor, clock: Clock
) -> None:
    a = add_source(engine, FEED_A)
    b = add_source(engine, FEED_B)
    published = NOW - timedelta(hours=1)
    respx.get(FEED_A).respond(
        200, content=rss([("a1", "https://news.example.org/story?utm_source=a", published)])
    )
    respx.get(FEED_B).respond(
        200, content=rss([("b1", "https://NEWS.example.org/story/", published)])
    )

    await ingestor.ingest_source(a)
    clock.now = NOW + timedelta(minutes=5)
    result = await ingestor.ingest_source(b)

    original, duplicate = articles(engine)
    assert result.duplicates == 1
    assert duplicate.dedup_level == "L1"
    assert duplicate.duplicate_of_id == original.id
    assert original.duplicate_of_id is None


def rss_titled(items: list[tuple[str, str, str, datetime]]) -> bytes:
    """items: (guid, link, title, published)."""
    body = "".join(
        f"<item><title>{title}</title><link>{link}</link><guid>{guid}</guid>"
        f"<pubDate>{format_datetime(published)}</pubDate></item>"
        for guid, link, title, published in items
    )
    head = '<?xml version="1.0"?><rss version="2.0"><channel><title>F</title>'
    return f"{head}{body}</channel></rss>".encode()


@pytest.mark.req("FR-011")
@respx.mock
async def test_same_title_different_url_is_l2_duplicate(
    engine: Engine, ingestor: Ingestor, clock: Clock
) -> None:
    a = add_source(engine, FEED_A)
    b = add_source(engine, FEED_B)
    t = NOW - timedelta(hours=1)
    respx.get(FEED_A).respond(
        200,
        content=rss_titled(
            [("a1", "https://blog.test/cellgemma", "CellGemma: Predicting cell responses", t)]
        ),
    )
    respx.get(FEED_B).respond(
        200,
        content=rss_titled(
            [
                ("b1", "https://news.test/item?id=1", "CellGemma: predicting cell responses!", t),
                ("b2", "https://news.test/item?id=2", "Kubernetes 1.41 released", t),
            ]
        ),
    )

    await ingestor.ingest_source(a)
    clock.now = NOW + timedelta(minutes=5)
    result = await ingestor.ingest_source(b)

    by_guid = {x.guid: x for x in articles(engine)}
    assert result.duplicates == 1 and result.new_items == 1
    assert by_guid["b1"].dedup_level == "L2"
    assert by_guid["b1"].duplicate_of_id == by_guid["a1"].id
    assert by_guid["b2"].duplicate_of_id is None


@pytest.mark.req("FR-012")
@respx.mock
async def test_same_title_twice_in_one_feed_is_flagged(engine: Engine, ingestor: Ingestor) -> None:
    sid = add_source(engine, FEED_A)
    respx.get(FEED_A).respond(
        200,
        content=rss_titled(
            [
                (
                    "1",
                    "https://news.test/item?id=1",
                    "Michael Caine has died",
                    NOW - timedelta(hours=2),
                ),
                (
                    "2",
                    "https://news.test/item?id=2",
                    "Michael Caine has died",
                    NOW - timedelta(hours=1),
                ),
            ]
        ),
    )

    result = await ingestor.ingest_source(sid)

    first, second = articles(engine)
    assert (result.new_items, result.duplicates) == (1, 1)
    assert second.duplicate_of_id == first.id and second.dedup_level == "L2"
    with Session(engine) as session:
        run = session.exec(select(FetchRun)).one()
    assert run.warning is not None and "intra_source_duplicate: 1" in run.warning


@pytest.mark.req("FR-021")
@respx.mock
async def test_block_rule_hides_article_and_records_hit(engine: Engine, ingestor: Ingestor) -> None:
    sid = add_source(engine, FEED_A)
    with Session(engine) as session:
        rule = Rule(
            name="no webinars",
            type="block",
            conditions=[{"field": "title", "operator": "regex", "value": r"(?i)\bwebinar\b"}],
        )
        session.add(rule)
        session.commit()
        rule_id = rule.id
    t = NOW - timedelta(hours=1)
    respx.get(FEED_A).respond(
        200,
        content=rss_titled(
            [
                ("1", "https://a.example.com/1", "Join our Webinar on Kafka", t),
                ("2", "https://a.example.com/2", "Kafka internals explained", t),
            ]
        ),
    )

    result = await ingestor.ingest_source(sid)

    by_guid = {a.guid: a for a in articles(engine)}
    assert (result.new_items, result.blocked) == (1, 1)
    assert by_guid["1"].visibility == "blocked"
    assert (by_guid["1"].blocked_reason, by_guid["1"].blocked_by_rule_id) == ("rule", rule_id)
    assert by_guid["2"].visibility == "visible"
    with Session(engine) as session:
        hits = session.exec(select(RuleHit)).all()
        run = session.exec(select(FetchRun)).one()
    assert [(h.rule_id, h.article_id, h.action) for h in hits] == [
        (rule_id, by_guid["1"].id, "block")
    ]
    assert run.blocked == 1


@pytest.mark.req("FR-054")
@respx.mock
async def test_articles_are_scored_with_interest_profile(
    engine: Engine, ingestor: Ingestor
) -> None:
    sid = add_source(engine, FEED_A)
    with Session(engine) as session:
        set_interest_profile(session, OWNER_USER_ID, InterestProfile(keywords=["Claude"]), NOW)
        session.commit()
    t = NOW - timedelta(hours=1)
    respx.get(FEED_A).respond(
        200,
        content=rss_titled(
            [
                ("1", "https://a.example.com/1", "What's new in Claude", t),
                ("2", "https://a.example.com/2", "Gardening tips", t),
            ]
        ),
    )

    await ingestor.ingest_source(sid)

    by_guid = {a.guid: a for a in articles(engine)}
    assert by_guid["1"].base_score > by_guid["2"].base_score
    assert by_guid["1"].relevance_score == by_guid["1"].base_score


@pytest.mark.req("FR-004")
@respx.mock
async def test_concurrent_run_for_same_source_is_skipped(
    engine: Engine, ingestor: Ingestor
) -> None:
    sid = add_source(engine, FEED_A)
    with Session(engine) as session:
        session.add(FetchRun(source_id=sid, status="running", started_at=NOW))
        session.commit()

    result = await ingestor.ingest_source(sid)

    assert result.status == "skipped"
    assert recover_interrupted_runs(engine, NOW) == 1
    respx.get(FEED_A).respond(200, content=rss([]))
    assert (await ingestor.ingest_source(sid)).status == "success"


def test_due_sources_selection(engine: Engine, ingestor: Ingestor) -> None:
    due = add_source(engine, FEED_A)
    add_source(engine, FEED_B, next_fetch_at=NOW + timedelta(minutes=10))
    add_source(engine, "https://c.example.com/feed", enabled=False)
    add_source(engine, "https://d.example.com/feed", category="jobs")
    add_source(engine, "https://e.example.com/feed", status="disabled")
    add_source(engine, "https://f.example.com/feed", deleted_at=NOW)
    past = add_source(
        engine, "https://g.example.com/feed", next_fetch_at=NOW - timedelta(seconds=1)
    )

    assert sorted(ingestor.due_source_ids()) == sorted([due, past])
