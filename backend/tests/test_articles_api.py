from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.db.models import OWNER_USER_ID, Article, ArticleState, Source
from app.main import create_app
from tests.conftest import SettingsFactory

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)

pytestmark = pytest.mark.req("FR-040")


def _engine(app: FastAPI) -> Engine:
    engine: Engine = app.state.engine
    return engine


def seed(app: FastAPI) -> dict[str, int]:
    """Две статьи ИИ, одна архитектуры, один L1-дубль, одна скрытая пользователем."""
    with Session(_engine(app)) as session:
        ai = Source(name="AI Blog", url="https://ai.test/feed", canonical_url="https://ai.test/feed",
                    category="ai")  # fmt: skip
        arch = Source(name="Arch Blog", url="https://ar.test/feed",
                      canonical_url="https://ar.test/feed", category="architecture")  # fmt: skip
        session.add_all([ai, arch])
        session.commit()
        assert ai.id is not None and arch.id is not None

        def art(guid: str, source_id: int, hours_ago: int, category: str) -> Article:
            return Article(
                source_id=source_id, guid=guid, url=f"https://x.test/{guid}",
                canonical_url=f"https://x.test/{guid}", title=f"Title {guid}",
                title_normalized=f"title {guid}", excerpt=f"Excerpt {guid}", content_hash=guid,
                simhash=0, category=category, published_at=NOW - timedelta(hours=hours_ago),
                fetched_at=NOW,
            )  # fmt: skip

        a1 = art("a1", ai.id, 1, "ai")
        a2 = art("a2", ai.id, 3, "ai")
        r1 = art("r1", arch.id, 2, "architecture")
        hidden = art("h1", ai.id, 4, "ai")
        session.add_all([a1, a2, r1, hidden])
        session.commit()
        assert a1.id is not None and hidden.id is not None
        dup = art("d1", arch.id, 1, "ai")
        dup.duplicate_of_id, dup.dedup_level = a1.id, "L1"
        session.add(dup)
        session.add(ArticleState(user_id=OWNER_USER_ID, article_id=hidden.id, is_hidden=True))
        session.commit()
        return {"ai": ai.id, "arch": arch.id, "a1": a1.id}


def test_feed_newest_first_without_duplicates_or_hidden(client: TestClient, app: FastAPI) -> None:
    ids = seed(app)

    body = client.get("/api/v1/articles").json()

    assert [i["title"] for i in body["items"]] == ["Title a1", "Title r1", "Title a2"]
    first = body["items"][0]
    assert first["duplicates_count"] == 1
    assert first["source"] == {"id": ids["ai"], "name": "AI Blog"}
    assert first["summary_status"] == "skipped"
    assert first["excerpt"] == "Excerpt a1"
    assert body["next_cursor"] is None


def test_category_and_source_filters(client: TestClient, app: FastAPI) -> None:
    ids = seed(app)

    by_category = client.get("/api/v1/articles?category=architecture").json()["items"]
    by_source = client.get(f"/api/v1/articles?source_id={ids['ai']}").json()["items"]

    assert [i["title"] for i in by_category] == ["Title r1"]
    assert [i["title"] for i in by_source] == ["Title a1", "Title a2"]


def test_include_duplicates(client: TestClient, app: FastAPI) -> None:
    seed(app)
    items = client.get("/api/v1/articles?include_duplicates=true").json()["items"]
    assert "Title d1" in [i["title"] for i in items]


def test_cursor_pagination_has_no_gaps_or_repeats(client: TestClient, app: FastAPI) -> None:
    seed(app)
    seen: list[str] = []
    cursor = None
    for _ in range(5):
        url = "/api/v1/articles?limit=1" + (f"&cursor={cursor}" if cursor else "")
        page = client.get(url).json()
        seen += [i["title"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == ["Title a1", "Title r1", "Title a2"]


@pytest.mark.parametrize("cursor", ["not-base64!", "e30", "eyJwIjoiMjAyNiIsImkiOjF9"])
def test_invalid_cursor_is_400(client: TestClient, cursor: str) -> None:
    resp = client.get(f"/api/v1/articles?cursor={cursor}")
    assert resp.status_code == 400
    assert resp.json()["code"] == "bad_request"


def test_limit_validation(client: TestClient) -> None:
    assert client.get("/api/v1/articles?limit=0").status_code == 422
    assert client.get("/api/v1/articles?limit=101").status_code == 422


@pytest.mark.req("NFR-024")
def test_articles_require_token_when_configured(make_settings: SettingsFactory) -> None:
    token = "t" * 40
    app = create_app(make_settings(api_auth_token=token))
    with TestClient(app) as client:
        assert client.get("/api/v1/articles").status_code == 401
        ok = client.get("/api/v1/articles", headers={"Authorization": f"Bearer {token}"})
        assert ok.status_code == 200


def _set_scores(app: FastAPI, scores: dict[str, int]) -> None:
    with Session(_engine(app)) as session:
        for article in session.exec(select(Article)).all():
            if article.guid in scores:
                article.base_score = article.relevance_score = scores[article.guid]
        session.commit()


@pytest.mark.req("FR-054")
def test_relevance_sort_with_cursor_and_min_score(client: TestClient, app: FastAPI) -> None:
    seed(app)
    _set_scores(app, {"a1": 40, "a2": 90, "r1": 40})

    seen: list[str] = []
    cursor = None
    for _ in range(5):
        url = "/api/v1/articles?sort=relevance_desc&limit=1" + (
            f"&cursor={cursor}" if cursor else ""
        )
        page = client.get(url).json()
        seen += [i["title"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    # 90 первым; при равной оценке — более свежая (a1 опубликована раньше r1 по времени ближе)
    assert seen == ["Title a2", "Title a1", "Title r1"]

    high = client.get("/api/v1/articles?min_score=50").json()["items"]
    assert [i["title"] for i in high] == ["Title a2"]


@pytest.mark.req("FR-023")
def test_visibility_filter_shows_blocked_and_hidden(client: TestClient, app: FastAPI) -> None:
    seed(app)
    with Session(_engine(app)) as session:
        art = session.exec(select(Article).where(Article.guid == "a2")).one()
        art.visibility, art.blocked_reason = "blocked", "no_keep_match"
        session.commit()

    visible = [i["title"] for i in client.get("/api/v1/articles").json()["items"]]
    blocked = client.get("/api/v1/articles?visibility=blocked").json()["items"]
    hidden = client.get("/api/v1/articles?visibility=hidden").json()["items"]
    every = client.get("/api/v1/articles?visibility=all").json()["items"]

    assert "Title a2" not in visible
    assert [(i["title"], i["visibility"]) for i in blocked] == [("Title a2", "blocked")]
    assert [(i["title"], i["visibility"]) for i in hidden] == [("Title h1", "hidden")]
    assert len(every) == 4
