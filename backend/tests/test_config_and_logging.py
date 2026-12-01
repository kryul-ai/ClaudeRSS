import json
import logging

import pytest
from pydantic import ValidationError

from app.core.config import MIN_API_TOKEN_LENGTH
from app.core.logging import MASK, JsonFormatter, SecretMasker
from app.core.request_id import request_id_var
from tests.conftest import SettingsFactory


@pytest.mark.req("NFR-024")
@pytest.mark.parametrize("token", [None, "short-token"])
def test_production_requires_long_api_token(
    make_settings: SettingsFactory, token: str | None
) -> None:
    with pytest.raises(ValidationError, match="API_AUTH_TOKEN"):
        make_settings(app_env="production", api_auth_token=token)


@pytest.mark.req("NFR-024")
def test_production_accepts_long_token(make_settings: SettingsFactory) -> None:
    settings = make_settings(app_env="production", api_auth_token="x" * MIN_API_TOKEN_LENGTH)
    assert settings.api_auth_token is not None


@pytest.mark.req("NFR-021")
def test_secrets_are_not_exposed_in_repr(make_settings: SettingsFactory) -> None:
    settings = make_settings(llm_api_key="sk-very-secret", telegram_bot_token="1:secret-bot")
    assert "sk-very-secret" not in repr(settings)
    assert "secret-bot" not in str(settings.model_dump())


def test_llm_configured_requires_key_url_and_model(make_settings: SettingsFactory) -> None:
    assert not make_settings(llm_api_key="k", llm_base_url="https://x.test").llm_configured
    assert make_settings(
        llm_api_key="k", llm_base_url="https://x.test", llm_model="m"
    ).llm_configured


def test_allowed_origins_default_to_frontend(make_settings: SettingsFactory) -> None:
    assert make_settings(frontend_base_url="https://a.test").allowed_origins == ["https://a.test"]


@pytest.mark.req("NFR-022")
def test_masker_hides_known_secrets_and_generic_patterns() -> None:
    masker = SecretMasker(["sk-known-secret-value"])
    text = masker.mask(
        "key=sk-known-secret-value "
        "url=https://api.telegram.org/bot123456:AAH-xyz_987/sendMessage "
        "Authorization: Bearer abc.def.ghi"
    )

    assert "sk-known-secret-value" not in text
    assert "AAH-xyz_987" not in text
    assert "abc.def.ghi" not in text
    assert text.count(MASK) == 3


@pytest.mark.req("NFR-029")
def test_json_formatter_outputs_structured_masked_record() -> None:
    formatter = JsonFormatter(SecretMasker(["s3cr3t-value"]))
    record = logging.makeLogRecord(
        {"name": "app.test", "levelname": "INFO", "msg": "token %s", "args": ("s3cr3t-value",)}
    )
    record.job = "fetch_due_sources"
    token = request_id_var.set("req-1")
    try:
        payload = json.loads(formatter.format(record))
    finally:
        request_id_var.reset(token)

    assert payload["msg"] == f"token {MASK}"
    assert payload["request_id"] == "req-1"
    assert payload["job"] == "fetch_due_sources"
    assert payload["ts"].endswith("Z")
