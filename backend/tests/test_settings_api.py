from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.db.models import Article, Source, utcnow

pytestmark = pytest.mark.req("FR-045")


def _engine(app: FastAPI) -> Engine:
    engine: Engine = app.state.engine
    return engine


def test_default_profile_is_empty(client: TestClient) -> None:
    assert client.get("/api/v1/settings").json() == {
        "interest_profile": {"keywords": [], "tags": {}, "description": ""}
    }


@pytest.mark.req("FR-054")
def test_updating_profile_rescores_recent_articles(client: TestClient, app: FastAPI) -> None:
    now = utcnow()
    with Session(_engine(app)) as session:
        source = Source(
            name="S",
            url="https://s.test",
            canonical_url="https://s.test",
            category="ai",
            weight=0.5,
        )
        session.add(source)
        session.commit()
        assert source.id is not None
        for guid, title, age in [
            ("1", "Claude update", 1),
            ("2", "Gardening", 1),
            ("3", "Claude old", 24 * 10),
        ]:
            session.add(
                Article(
                    source_id=source.id,
                    guid=guid,
                    url=f"https://x/{guid}",
                    canonical_url=f"https://x/{guid}",
                    title=title,
                    title_normalized=title,
                    excerpt="",
                    content_hash=guid,
                    simhash=0,
                    category="ai",
                    published_at=now - timedelta(hours=age),
                    fetched_at=now,
                )
            )
        session.commit()

    resp = client.put("/api/v1/settings", json={"interest_profile": {"keywords": ["Claude"]}})

    assert resp.status_code == 200
    assert resp.json()["interest_profile"]["keywords"] == ["Claude"]
    with Session(_engine(app)) as session:
        scores = {a.guid: a.base_score for a in session.exec(select(Article)).all()}
    assert scores["1"] > scores["2"] > 0
    assert scores["3"] == 0  # за пределами окна пересчёта (7 дней)

    items = client.get("/api/v1/articles?sort=relevance_desc").json()["items"]
    assert items[0]["title"] == "Claude update"
    assert items[0]["relevance_score"] == scores["1"]


def test_unknown_settings_keys_are_rejected(client: TestClient) -> None:
    resp = client.put("/api/v1/settings", json={"fetch_interval_min": 30})
    assert resp.status_code == 422
