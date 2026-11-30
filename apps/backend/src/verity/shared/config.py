"""Configuração tipada lida do ambiente.

A chave privada do registro nunca é lida pelo backend (ADR-0013): não existe campo para
ela, e variáveis desconhecidas são ignoradas (`extra="ignore"`).
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["local-dev", "test", "demo-public"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", frozen=True)

    app_env: AppEnv = "local-dev"
    database_url: str = "sqlite:///./data/verity.db"
    log_level: LogLevel = "INFO"

    # Trust (D-F2-3): arquivos somente leitura; ausentes => UNABLE_TO_CONFIRM.
    trust_anchors_path: Path | None = None
    registry_document_path: Path | None = None
    # D-FE-2: build do frontend (`apps/frontend/dist`) servido na mesma origem da API.
    # Ausente => só a API é servida.
    frontend_dist_path: Path | None = None
    # P-TR-01 a P-TR-03 (Q-TR-2, Q-TM-2). Configuráveis só para baixo do valor decidido.
    registry_max_validity_hours: int = Field(default=24, ge=1, le=24)
    trust_cache_ttl_seconds: int = Field(default=300, ge=1, le=300)
    trust_clock_skew_seconds: int = Field(default=60, ge=0, le=60)

    @field_validator("database_url")
    @classmethod
    def _sqlite_only(cls, value: str) -> str:
        # ADR-0004: SQLite no MVP; PostgreSQL exige ADR próprio.
        if not value.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must use sqlite:/// in the MVP (ADR-0004)")
        return value
