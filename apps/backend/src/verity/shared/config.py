"""Configuração tipada lida do ambiente (Steering 10-backend).

A chave privada do registro nunca é lida pelo backend (ADR-0013): variáveis como
ED25519_PRIVATE_KEY_PATH são ignoradas por `extra="ignore"` e não têm campo aqui.
"""

from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["local-dev", "test", "demo-public"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", frozen=True)

    app_env: AppEnv = "local-dev"
    database_url: str = "sqlite:///./data/verity.db"
    log_level: LogLevel = "INFO"

    @field_validator("database_url")
    @classmethod
    def _sqlite_only(cls, value: str) -> str:
        # ADR-0004: SQLite no MVP; PostgreSQL exige ADR próprio.
        if not value.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must use sqlite:/// in the MVP (ADR-0004)")
        return value
