from collections.abc import Iterator

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import require_api_token
from app.core.errors import ApiError
from app.main import create_app
from tests.conftest import SettingsFactory

TOKEN = "t" * 40


def _app_with_test_routes(app: FastAPI) -> FastAPI:
    router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_token)])

    @router.get("/_test/protected")
    def protected() -> dict[str, bool]:
        return {"ok": True}

    @router.get("/_test/typed")
    def typed(limit: int) -> dict[str, int]:
        return {"limit": limit}

    @router.get("/_test/conflict")
    def conflict() -> None:
        raise ApiError(409, "fetch_in_progress", "Fetch already running")

    @router.get("/_test/boom")
    def boom() -> None:
        raise RuntimeError("unexpected")

    app.include_router(router)
    return app


@pytest.fixture
def secured_client(make_settings: SettingsFactory) -> Iterator[TestClient]:
    app = _app_with_test_routes(create_app(make_settings(api_auth_token=TOKEN)))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.mark.req("NFR-024")
@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {TOKEN}"}],
)
def test_protected_route_rejects_missing_or_wrong_token(
    secured_client: TestClient, headers: dict[str, str]
) -> None:
    resp = secured_client.get("/api/v1/_test/protected", headers=headers)

    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.headers["WWW-Authenticate"] == "Bearer"
    assert resp.json()["code"] == "unauthorized"


@pytest.mark.req("NFR-024")
def test_protected_route_accepts_valid_token(
    secured_client: TestClient, auth: dict[str, str]
) -> None:
    assert secured_client.get("/api/v1/_test/protected", headers=auth).json() == {"ok": True}


@pytest.mark.req("NFR-024")
def test_no_token_configured_allows_access_in_development(make_settings: SettingsFactory) -> None:
    app = _app_with_test_routes(create_app(make_settings(app_env="development")))
    with TestClient(app) as client:
        assert client.get("/api/v1/_test/protected").status_code == 200


def test_not_found_is_problem_json(secured_client: TestClient) -> None:
    resp = secured_client.get("/api/v1/does-not-exist")

    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    assert body["code"] == "not_found"
    assert body["type"].endswith("/not_found")
    assert body["status"] == 404


def test_validation_error_format(secured_client: TestClient, auth: dict[str, str]) -> None:
    resp = secured_client.get("/api/v1/_test/typed?limit=abc", headers=auth)

    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "validation_error"
    assert body["errors"][0]["loc"] == ["query", "limit"]


def test_api_error_carries_domain_code(secured_client: TestClient, auth: dict[str, str]) -> None:
    resp = secured_client.get("/api/v1/_test/conflict", headers=auth)

    assert resp.status_code == 409
    assert resp.json()["code"] == "fetch_in_progress"
    assert resp.json()["detail"] == "Fetch already running"


def test_unhandled_error_hides_details(secured_client: TestClient, auth: dict[str, str]) -> None:
    resp = secured_client.get("/api/v1/_test/boom", headers=auth)

    assert resp.status_code == 500
    assert resp.json()["code"] == "internal_error"
    assert "unexpected" not in resp.text


@pytest.mark.req("NFR-025")
def test_cors_allows_only_frontend_origin(make_settings: SettingsFactory) -> None:
    app = create_app(make_settings(frontend_base_url="https://rss.example.test"))
    with TestClient(app) as client:
        ok = client.get("/api/v1/health", headers={"Origin": "https://rss.example.test"})
        evil = client.get("/api/v1/health", headers={"Origin": "https://evil.test"})

    assert ok.headers["access-control-allow-origin"] == "https://rss.example.test"
    assert "access-control-allow-origin" not in evil.headers
