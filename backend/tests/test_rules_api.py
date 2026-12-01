from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.db.models import OWNER_USER_ID, Article, Rule, RuleHit, Source, utcnow
from app.services.rules import seed_default_rules

BLOCK_SPONSORED: dict[str, Any] = {
    "name": "mute sponsored",
    "type": "block",
    "scope": "global",
    "match": "any",
    "conditions": [{"field": "title", "operator": "contains", "value": "sponsored"}],
}


def _engine(app: FastAPI) -> Engine:
    engine: Engine = app.state.engine
    return engine


def _add_source(app: FastAPI, url: str = "https://s.test/feed") -> int:
    with Session(_engine(app)) as session:
        source = Source(name="S", url=url, canonical_url=url, category="ai")
        session.add(source)
        session.commit()
        assert source.id is not None
        return source.id


def _add_article(app: FastAPI, source_id: int, guid: str, title: str, hours_ago: int = 1) -> int:
    now = utcnow()
    with Session(_engine(app)) as session:
        article = Article(
            source_id=source_id,
            guid=guid,
            url=f"https://x.test/{guid}",
            canonical_url=f"https://x.test/{guid}",
            title=title,
            title_normalized=title.lower(),
            excerpt="",
            content_hash=guid,
            simhash=0,
            category="ai",
            published_at=now - timedelta(hours=hours_ago),
            fetched_at=now,
        )
        session.add(article)
        session.commit()
        assert article.id is not None
        return article.id


@pytest.mark.req("FR-020")
def test_create_get_update_delete(client: TestClient) -> None:
    created = client.post("/api/v1/rules", json=BLOCK_SPONSORED)
    assert created.status_code == 201
    body = created.json()
    assert body["origin"] == "user" and body["hits_7d"] == 0 and body["enabled"] is True

    rule_id = body["id"]
    assert client.get(f"/api/v1/rules/{rule_id}").json()["name"] == "mute sponsored"

    patched = client.patch(f"/api/v1/rules/{rule_id}", json={"enabled": False, "name": "off"})
    assert patched.status_code == 200
    assert (patched.json()["enabled"], patched.json()["name"]) == (False, "off")
    assert patched.json()["conditions"] == BLOCK_SPONSORED["conditions"]

    assert client.delete(f"/api/v1/rules/{rule_id}").status_code == 204
    assert client.get(f"/api/v1/rules/{rule_id}").status_code == 404


@pytest.mark.req("FR-020")
@pytest.mark.parametrize(
    "overrides",
    [
        {"conditions": [{"field": "title", "operator": "gte", "value": 3}]},
        {"conditions": [{"field": "title", "operator": "regex", "value": "(bad"}]},
        {"scope": "source"},  # без source_id
        {"conditions": []},
        {"type": "mute"},
        {"unknown": 1},
    ],
)
def test_invalid_rules_are_422(client: TestClient, overrides: dict[str, Any]) -> None:
    resp = client.post("/api/v1/rules", json=BLOCK_SPONSORED | overrides)
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"


def test_source_scope_requires_existing_source(client: TestClient, app: FastAPI) -> None:
    payload = BLOCK_SPONSORED | {"scope": "source", "source_id": 999}
    assert client.post("/api/v1/rules", json=payload).status_code == 422
    sid = _add_source(app)
    assert client.post("/api/v1/rules", json=payload | {"source_id": sid}).status_code == 201


def test_patch_revalidates_merged_rule(client: TestClient) -> None:
    rule_id = client.post("/api/v1/rules", json=BLOCK_SPONSORED).json()["id"]
    resp = client.patch(
        f"/api/v1/rules/{rule_id}",
        json={"conditions": [{"field": "relevance_score", "operator": "contains", "value": "x"}]},
    )
    assert resp.status_code == 422


@pytest.mark.req("FR-023")
def test_hits_7d(client: TestClient, app: FastAPI) -> None:
    rule_id = client.post("/api/v1/rules", json=BLOCK_SPONSORED).json()["id"]
    sid = _add_source(app)
    with Session(_engine(app)) as session:
        for i, days_ago in enumerate((1, 2, 10)):
            aid = _add_article(app, sid, f"g{i}", "Sponsored")
            session.add(
                RuleHit(
                    rule_id=rule_id,
                    article_id=aid,
                    action="block",
                    created_at=utcnow() - timedelta(days=days_ago),
                )
            )
        session.commit()
    assert client.get("/api/v1/rules").json()["items"][0]["hits_7d"] == 2


@pytest.mark.req("FR-025")
def test_rule_preview_counts_matches_without_saving(client: TestClient, app: FastAPI) -> None:
    sid = _add_source(app)
    _add_article(app, sid, "a", "Sponsored: buy now", hours_ago=2)
    _add_article(app, sid, "b", "A sponsored webinar", hours_ago=30)
    _add_article(app, sid, "c", "Real engineering post", hours_ago=3)
    _add_article(app, sid, "d", "Old sponsored item", hours_ago=24 * 10)

    resp = client.post("/api/v1/rules/test", json={"rule": BLOCK_SPONSORED, "days": 7})

    assert resp.status_code == 200
    body = resp.json()
    assert body["match_count"] == 2
    assert [s["title"] for s in body["samples"]] == ["Sponsored: buy now", "A sponsored webinar"]
    assert client.get("/api/v1/rules").json()["items"] == []


@pytest.mark.req("FR-024")
def test_default_rules_are_seeded_once(app: FastAPI, client: TestClient) -> None:
    _add_source(app, "https://rss.arxiv.org/rss/cs.AI")
    now = datetime(2026, 12, 2, tzinfo=UTC)
    assert seed_default_rules(_engine(app), now) == 3
    assert seed_default_rules(_engine(app), now) == 0

    with Session(_engine(app)) as session:
        rules = session.exec(select(Rule)).all()
    by_type = {r.type: r for r in rules}
    assert by_type["block"].enabled is True
    assert by_type["keep"].enabled is False and by_type["keep"].scope == "source"
    assert by_type["alert"].enabled is False
    assert all(r.origin == "seed" and r.user_id == OWNER_USER_ID for r in rules)
    # правило из seed валидно и для API
    assert client.get("/api/v1/rules").status_code == 200
