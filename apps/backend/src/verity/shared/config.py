"""Configuração tipada lida do ambiente.

A chave privada do registro nunca é lida pelo backend (ADR-0013): não existe campo para
ela, e variáveis desconhecidas são ignoradas (`extra="ignore"`).
"""

import re
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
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
    # Pacote público da base derivada CVM/BCB (ODbL 4.6): balde próprio, separado das
    # verificações, para que um download não consuma a franquia de consultas e vice-versa.
    rate_limit_odbl_export_per_minute: int = Field(default=20, ge=1, le=10_000)
    # Revisão do código, registrada no manifesto da base derivada. VERITY_GIT_COMMIT tem
    # precedência; RENDER_GIT_COMMIT é lido se a plataforma o fornecer. Sem nenhum dos dois, ou
    # com valor que não é um hash Git, o manifesto diz "unknown".
    verity_git_commit: str | None = None
    render_git_commit: str | None = None
    # Quantos proxies confiáveis estão à frente da aplicação. Com 0, o cabeçalho
    # X-Forwarded-For é ignorado, porque o cliente poderia forjá-lo para fugir do limite.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    # D-HTTP-2: cabeçalho com o endereço do cliente escrito pela borda (Render: Cloudflare,
    # `cf-connecting-ip`). Só use atrás de uma borda que sobrescreve o cabeçalho; sem ela, o
    # cliente o forjaria. Vazio: não usa cabeçalho de borda.
    client_ip_header: Literal["cf-connecting-ip", "true-client-ip"] | None = None
    # Security Assurance (D-10): diretório com os documentos `LAB-*.md` do laboratório isolado,
    # servidos só leitura em /api/v1/security-assurance/findings. Diretório ausente ou vazio:
    # lista vazia, nunca um erro.
    # Separação PRD x laboratório (2026-12-03): a rota só é montada com este campo definido, e
    # nunca em `demo-public`. O laboratório roda no GitHub Actions (`security-lab.yml`), fora do
    # produto; a imagem publicada não leva `lab/`.
    security_findings_path: Path | None = None
    # Incident Response: API administrativa em /api/v1/admin/incidents. O projeto ainda não tem
    # autenticação, sessões nem papéis (ADR-0011 planejado), então a API só é montada quando este
    # campo é ligado de propósito, e nunca em `demo-public`. Ligá-lo NÃO a torna protegida.
    incident_admin_api_enabled: bool = False
    # ADR-0025 (Proposed): modo público de Incident Response. As consultas (GET) ficam abertas
    # e as escritas (POST) exigem `Authorization: Bearer <token>` cujo SHA-256 seja
    # INCIDENT_ADMIN_TOKEN_SHA256. Sem o hash, a escrita responde 503; token ausente ou errado, 403.
    # Isto NÃO implementa o ADR-0011 (sem sessão, CSRF, MFA nem papéis).
    incident_public_read_enabled: bool = False
    incident_admin_token_sha256: str | None = None
    # Despachante da outbox em processo (ADR-0015). Desligado por padrão: com ele ligado, os
    # eventos `IncidentDeclared` e `IncidentClosed` alimentam a projeção de Trust (ADR-0017).
    # Instância única; o intervalo é em segundos.
    outbox_dispatcher_enabled: bool = False
    outbox_dispatch_interval_seconds: int = Field(default=5, ge=1, le=3600)
    # Base cadastral regulatória (ADR-0022): idade, em dias, a partir da qual os dados são
    # sinalizados como desatualizados. A última versão válida continua em uso.
    regulatory_stale_after_days: int = Field(default=3, ge=1, le=60)
    # Simulador EVM isolado (ADR-0024): origem https liberada no `connect-src` da CSP do
    # frontend servido pelo backend. Vazio: o frontend não conecta a nenhuma origem externa.
    # É só a origem (esquema, host e porta), usada pela CSP.
    evm_simulator_origin: str | None = None
    # ADR-0024, emenda de 2026-12-06 (D-TX-5): o backend chama o simulador isolado quando a
    # análise pede simulação. Origem https na porta 443, sem caminho (http só no loopback, em
    # local-dev e test). Vazia ou inválida: a simulação responde SIMULATOR_NOT_CONFIGURED e a
    # análise estática continua; o valor nunca vai ao log.
    evm_simulator_api_url: str | None = None
    evm_simulator_timeout_seconds: int = Field(default=15, ge=2, le=30)
    # Leitura de redes públicas (ADR-0005 emenda D3; ADR-0020). Somente leitura. Cada rede tem um
    # RPC primário e um secundário opcional; sem primário, a rede fica "não configurada" e a
    # consulta responde RPC_NOT_CONFIGURED. As URLs podem conter chave do provedor: são segredos,
    # nunca vão ao frontend nem ao log. Todo host precisa estar em EVM_RPC_ALLOWED_HOSTS
    # (lista separada por vírgula).
    evm_rpc_allowed_hosts: str = ""
    # ADR-0026: chain IDs que podem receber consultas, separados por vírgula. Ausente ou vazia,
    # vale o padrão (Ethereum, Polygon e Base). BNB Smart Chain (56) e Arbitrum One (42161) só
    # leem quando listadas, mesmo com RPC definido. Formato inválido ou rede fora da D3 impede a
    # aplicação de subir.
    evm_rpc_enabled_chains: str = "1,137,8453"
    # Resumo explicativo opcional por IA (ADR-0008, emenda de 2026-12-04): Gemini API, só no
    # backend, desligado por padrão. A chave é segredo (variável de ambiente ou secret do
    # serviço), nunca vai ao frontend, ao log nem ao Git. Não há modelo padrão: o modelo precisa
    # ser informado e ter acesso efetivo na conta. Valores inválidos ou incompletos nunca impedem
    # a aplicação de subir: o resumo fica indisponível (MISCONFIGURED) e a verificação segue igual.
    # ABI complementar do Sourcify v2 (ADR-0021): só para decodificação auxiliar das transações
    # consultadas em redes públicas. Desligado por padrão: sem SOURCIFY_ENABLED=true, nenhuma
    # consulta sai para o Sourcify. Envia só rede e endereço públicos; não há segredo.
    sourcify_enabled: bool = False
    sourcify_cache_ttl_seconds: int = Field(default=21_600, ge=60, le=604_800)
    gemini_api_enabled: bool = False
    # Lina conversacional (ADR-0027): além do Gemini configurado, exige esta opção, porque a
    # conversa envia texto livre (sem os dados pessoais detectados) ao provedor. Desligada por
    # padrão; valor inválido também deixa desligada.
    lina_chat_ai_enabled: bool = False
    # Roteador Unificado de Entidades (ADR-0028): o veredito do registro é sempre local. Só com
    # esta opção as evidências gratuitas são coletadas (RDAP, DNS sobre HTTPS, feed local, RPC
    # já configurado e Sourcify se ligado). Desligada por padrão; valor inválido também desliga.
    identification_evidence_enabled: bool = False
    # Base local CVM/BCB (ODbL) como corroboração do roteador. Desligada até a decisão sobre
    # share-alike e publicação (B-3, docs/compliance/license-audit.md).
    regulatory_corroboration_enabled: bool = False
    # Idade máxima do feed local de ameaça; acima disso, a fonte fica indisponível.
    threat_feed_max_age_hours: int = Field(default=48, ge=1, le=720)
    # Prazo interno da coleta e timeout por fonte, em segundos (ADR-0020). Os tetos mantêm a
    # resposta inteira abaixo dos 10 s do cliente web.
    identification_deadline_seconds: float = Field(default=7.5, ge=1.0, le=9.0)
    identification_source_timeout_seconds: float = Field(default=2.5, ge=0.5, le=3.0)
    # Feed comunitário de ameaça já baixado pela operação (uma URL ou domínio por linha).
    threat_feed_path: Path | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_timeout_seconds: str = "2"
    gemini_cache_ttl_seconds: str = "600"
    evm_rpc_ethereum_primary: SecretStr | None = None
    evm_rpc_ethereum_secondary: SecretStr | None = None
    evm_rpc_polygon_primary: SecretStr | None = None
    evm_rpc_polygon_secondary: SecretStr | None = None
    evm_rpc_bsc_primary: SecretStr | None = None
    evm_rpc_bsc_secondary: SecretStr | None = None
    evm_rpc_arbitrum_primary: SecretStr | None = None
    evm_rpc_arbitrum_secondary: SecretStr | None = None
    evm_rpc_base_primary: SecretStr | None = None
    evm_rpc_base_secondary: SecretStr | None = None
    # 128 KiB cobre o texto de 10 000 caracteres no pior caso (12 bytes por code point escapado).
    max_request_body_bytes: int = Field(default=131_072, ge=1_024, le=1_048_576)

    @model_validator(mode="after")
    def _admin_api_never_public(self) -> Self:
        if self.app_env == "demo-public" and self.incident_admin_api_enabled:
            raise ValueError("the incident admin API has no authentication yet (ADR-0011) and "
                             "cannot be enabled when APP_ENV=demo-public")
        if self.app_env == "demo-public" and self.security_findings_path is not None:
            raise ValueError("security lab findings are not part of the published product and "
                             "cannot be served when APP_ENV=demo-public")
        return self

    @field_validator("gemini_api_enabled", "lina_chat_ai_enabled",
                     "identification_evidence_enabled", "regulatory_corroboration_enabled",
                     mode="before")
    @classmethod
    def _gemini_flag(cls, value: object) -> bool:
        # Só "true" (ou True/1) liga; qualquer outro valor, inclusive inválido, deixa desligado
        # em vez de impedir a aplicação de subir.
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"true", "1"}

    def evm_rpc_urls(self) -> dict[str, tuple[str | None, str | None]]:
        """Chave da rede -> (primário, secundário), com os valores revelados só aqui."""
        def reveal(value: SecretStr | None) -> str | None:
            return value.get_secret_value().strip() or None if value is not None else None
        return {
            key.upper(): (reveal(getattr(self, f"evm_rpc_{key}_primary")),
                          reveal(getattr(self, f"evm_rpc_{key}_secondary")))
            for key in ("ethereum", "polygon", "bsc", "arbitrum", "base")
        }

    @field_validator("evm_rpc_enabled_chains")
    @classmethod
    def _enabled_chains(cls, value: str) -> str:
        items = [item.strip() for item in value.split(",") if item.strip()]
        if not items:
            return "1,137,8453"
        if not all(re.fullmatch(r"[1-9][0-9]{0,9}", item) for item in items):
            # A pertinência à D3 é conferida ao montar os leitores (build_chain_reader).
            raise ValueError("EVM_RPC_ENABLED_CHAINS must be a comma-separated list of chain IDs")
        return ",".join(items)

    def evm_rpc_enabled_chain_set(self) -> frozenset[int]:
        return frozenset(int(item) for item in self.evm_rpc_enabled_chains.split(","))

    def evm_rpc_allowed_host_set(self) -> frozenset[str]:
        return frozenset(h.strip().lower() for h in self.evm_rpc_allowed_hosts.split(",")
                         if h.strip())

    @field_validator("incident_admin_token_sha256")
    @classmethod
    def _token_digest(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not re.fullmatch(r"[0-9a-fA-F]{64}", value.strip()):
            # A mensagem nunca repete o valor recebido.
            raise ValueError("INCIDENT_ADMIN_TOKEN_SHA256 must be a 64-character hex SHA-256")
        return value.strip().lower()

    @field_validator("evm_simulator_origin")
    @classmethod
    def _simulator_origin(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not _HTTPS_ORIGIN.fullmatch(value.strip()):
            raise ValueError("EVM_SIMULATOR_ORIGIN must be an https origin (scheme and host only)")
        return value.strip().lower()

    @field_validator("database_url")
    @classmethod
    def _supported_database(cls, value: str) -> str:
        return normalize_database_url(value)


_HTTPS_ORIGIN = re.compile(r"https://[a-z0-9.-]+(:[0-9]{1,5})?", re.IGNORECASE)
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
