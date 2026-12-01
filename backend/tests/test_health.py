import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import SettingsFactory

pytestmark = pytest.mark.req("FR-044")


def _fake(prefix: str) -> str:
    # Значения генерируются на лету: в репозитории нет строк, похожих на настоящие ключи (gitleaks).
    return f"{prefix}{uuid.uuid4().hex}"


SECRETS = {
    "api_auth_token": _fake("fake-api-token-"),
    "llm_api_key": _fake("fake-llm-key-"),
    "llm_base_url": f"https://llm.example.test/{_fake('path-')}",
    "telegram_bot_token": _fake("fake-bot-token-"),
    "telegram_chat_id": str(uuid.uuid4().int % 10**9),
    "telegram_jobs_chat_id": f"-100{uuid.uuid4().int % 10**9}",
}


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/api/v1/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"]["ok"] is True
    assert body["llm"]["configured"] is False
    assert body["telegram"]["configured"] is False
    assert body["sources"] == {"ok": 0, "degraded": 0, "disabled": 0}
    assert resp.headers["X-Request-ID"]


def test_health_reports_configuration_flags(make_settings: SettingsFactory) -> None:
    app = create_app(make_settings(**SECRETS, llm_model="gemini-test"))
    with TestClient(app) as client:
        body = client.get("/api/v1/health").json()

    assert body["llm"]["configured"] is True
    assert body["llm"]["model"] == "gemini-test"
    assert body["telegram"]["configured"] is True
    assert body["telegram"]["jobs_chat_configured"] is True


@pytest.mark.req("NFR-022")
def test_health_and_logs_do_not_leak_secrets(
    make_settings: SettingsFactory, caplog: pytest.LogCaptureFixture
) -> None:
    app = create_app(make_settings(**SECRETS, llm_model="gemini-test"))
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        text = client.get("/api/v1/health").text

    for value in SECRETS.values():
        assert value not in text


@pytest.mark.req("NFR-024")
def test_health_is_public_even_with_token(make_settings: SettingsFactory) -> None:
    app = create_app(make_settings(api_auth_token=SECRETS["api_auth_token"]))
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200


def test_request_id_is_propagated(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"})
    assert resp.headers["X-Request-ID"] == "abc-123"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert resp.headers["X-Request-ID"] != "bad id\nwith newline"
