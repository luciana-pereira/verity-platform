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
    # hide_input_in_errors: um DATABASE_URL inválido não pode vazar usuário e senha nas mensagens.
    model_config = SettingsConfigDict(env_file=None, extra="ignore", frozen=True,
                                      hide_input_in_errors=True)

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
    # P-TR-11: 30 verificações por minuto por IP. O contador é local ao processo (instância única).
    rate_limit_verification_per_minute: int = Field(default=30, ge=1, le=10_000)
    # Quantos proxies confiáveis estão à frente da aplicação. Com 0, o cabeçalho
    # X-Forwarded-For é ignorado, porque o cliente poderia forjá-lo para fugir do limite.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    # D-HTTP-2: cabeçalho com o endereço do cliente escrito pela borda (Render: Cloudflare,
    # `cf-connecting-ip`). Só use atrás de uma borda que sobrescreve o cabeçalho; sem ela, o
    # cliente o forjaria. Vazio: não usa cabeçalho de borda.
    client_ip_header: Literal["cf-connecting-ip", "true-client-ip"] | None = None
    # Security Assurance (D-10): diretório com os documentos `LAB-*.md` do laboratório isolado,
    # exibidos só leitura em /api/v1/security-assurance/findings. Ausente ou vazio: lista vazia,
    # nunca um erro (a rota pública nunca falha por falta desse conteúdo opcional).
    security_findings_path: Path | None = None
    # 128 KiB cobre o texto de 10 000 caracteres no pior caso (12 bytes por code point escapado).
    max_request_body_bytes: int = Field(default=131_072, ge=1_024, le=1_048_576)

    @field_validator("database_url")
    @classmethod
    def _supported_database(cls, value: str) -> str:
        return normalize_database_url(value)


_POSTGRES_PREFIXES = ("postgresql+psycopg://", "postgresql://", "postgres://")


def normalize_database_url(value: str) -> str:
    """SQLite (desenvolvimento) ou PostgreSQL (publicado), conforme ADR-0004 e ADR-0018.

    `postgres://` e `postgresql://` (formatos fornecidos pelo Render e por outros serviços)
    passam a usar o driver psycopg 3. A mensagem de erro nunca repete a URL recebida.
    """
    if value.startswith("sqlite:///"):
        return value
    for prefix in _POSTGRES_PREFIXES:
        if value.startswith(prefix) and len(value) > len(prefix):
            return "postgresql+psycopg://" + value[len(prefix):]
    raise ValueError("DATABASE_URL must use sqlite:/// or postgresql:// (ADR-0018)")
