"""Конфигурация приложения из окружения / .env (NFR-021, NFR-041).

Секреты — только здесь и только как SecretStr. Бизнес-параметры (пороги, лимиты, расписания)
хранятся в таблице `setting` и сюда не попадают.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[3]
_REPO_ROOT = _BACKEND_DIR.parent

MIN_API_TOKEN_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Корневой .env (как у docker compose), затем backend/.env — последний имеет приоритет.
        env_file=(_REPO_ROOT / ".env", _BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    app_timezone: str = "Europe/Moscow"

    database_url: str = f"sqlite:///{(_BACKEND_DIR / 'data' / 'app.db').as_posix()}"
    frontend_base_url: str = "http://localhost:3000"
    allow_private_sources: bool = False

    # Фоновые задачи и seed-каталог (в тестах выключаются).
    scheduler_enabled: bool = True
    seed_on_startup: bool = True
    seed_path: Path = _BACKEND_DIR / "seed" / "sources.yaml"

    api_auth_token: SecretStr | None = None

    llm_api_key: SecretStr | None = None
    llm_base_url: SecretStr | None = None
    llm_model: str | None = None
    llm_embedding_model: str | None = None
    llm_json_mode: Literal["json_schema", "json_object", "none"] = "json_object"

    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: SecretStr | None = None
    telegram_jobs_chat_id: SecretStr | None = None

    cors_allow_origins: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_production_requirements(self) -> "Settings":
        # NFR-024: в production токен API обязателен и достаточно длинный.
        if self.app_env == "production":
            token = self.api_auth_token.get_secret_value() if self.api_auth_token else ""
            if len(token) < MIN_API_TOKEN_LENGTH:
                raise ValueError(
                    f"API_AUTH_TOKEN обязателен в production и должен быть "
                    f"не короче {MIN_API_TOKEN_LENGTH} символов"
                )
        return self

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key and self.llm_base_url and self.llm_model)

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def allowed_origins(self) -> list[str]:
        return self.cors_allow_origins or [self.frontend_base_url]

    def secret_values(self) -> list[str]:
        """Значения секретов для маскирования в логах (NFR-022)."""
        secrets = (
            self.api_auth_token,
            self.llm_api_key,
            self.llm_base_url,
            self.telegram_bot_token,
            self.telegram_chat_id,
            self.telegram_jobs_chat_id,
        )
        return [s.get_secret_value() for s in secrets if s and s.get_secret_value()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
