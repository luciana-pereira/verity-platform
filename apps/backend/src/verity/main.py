"""Composição da aplicação FastAPI (raiz de composição).

Execução local, em `apps/backend`:
`PYTHONPATH=src:../../packages/trust-core/src uv run uvicorn verity.main:create_app --factory`.
"""

import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session, sessionmaker
from starlette.types import Scope

from verity import __version__
from verity.incident_response.application.commands import CreateIncident, TransitionIncident
from verity.incident_response.application.queries import (
    GetIncident,
    GetIncidentSummary,
    ListIncidentEvents,
    ListIncidents,
)
from verity.incident_response.infrastructure.repository import SqlIncidentRepository
from verity.incident_response.presentation.api import (
    IncidentResponseApi,
    register_incident_error_handlers,
)
from verity.incident_response.presentation.api import router as incident_router
from verity.lina_chat.application.analysis_context import AnalysisContextStore
from verity.lina_chat.application.conversation import ConverseWithLina
from verity.lina_chat.presentation.api import LinaChatApi
from verity.lina_chat.presentation.api import router as lina_chat_router
from verity.security_assurance.application.findings import ListFindings
from verity.security_assurance.infrastructure.markdown_findings import MarkdownFindingSource
from verity.security_assurance.presentation.api import SecurityAssuranceApi
from verity.security_assurance.presentation.api import router as security_assurance_router
from verity.shared.config import Settings
from verity.shared.infrastructure.admin_credential import AdminCredential, CredentialCheck
from verity.shared.infrastructure.db import create_db_engine, session_factory
from verity.shared.infrastructure.http_security import (
    BodySizeLimitMiddleware,
    RateLimitMiddleware,
    RateLimitRule,
    SecurityHeadersMiddleware,
    unhandled_error_handler_for,
)
from verity.shared.infrastructure.logging import configure_logging, request_id_var
from verity.shared.infrastructure.outbox import OutboxDispatcher
from verity.shared.infrastructure.outbox_runner import OutboxRunner
from verity.shared.infrastructure.rate_limit import SlidingWindowRateLimiter
from verity.shared.kernel.clock import ClockPort, SystemClock
from verity.shared.kernel.ids import new_id
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.application.chain_reading import LookupTransaction
from verity.transaction_intelligence.application.external_abi import ExternalAbiDecoder
from verity.transaction_intelligence.application.ports import ChainReaderPort, SimulationPort
from verity.transaction_intelligence.application.recognition import TrustRecognitionAdapter
from verity.transaction_intelligence.domain.validation import to_checksum
from verity.transaction_intelligence.infrastructure.evm_rpc import build_chain_reader
from verity.transaction_intelligence.infrastructure.keccak import keccak256
from verity.transaction_intelligence.infrastructure.simulator_client import build_simulator
from verity.transaction_intelligence.infrastructure.sourcify import SourcifyClient
from verity.transaction_intelligence.presentation.api import TransactionApi
from verity.transaction_intelligence.presentation.api import router as transactions_router
from verity.trust.application.entity_router import VerifyEntities
from verity.trust.application.evidence_summary import (
    PROVIDER_TIMEOUT_S,
    SummarizeEvidence,
    SummaryOutcome,
)
from verity.trust.application.message import VerifyMessage
from verity.trust.application.odbl_export import GENERATOR_SOURCES, ExportDerivedDatabase
from verity.trust.application.recognition import RecognitionQuery
from verity.trust.application.registry_state import TrustRegistryState
from verity.trust.application.regulatory import LookupRegulatory
from verity.trust.application.regulatory_model import GeneratorInfo
from verity.trust.application.verification import PublicRegistry, VerifyIdentifier
from verity.trust.domain.phishing import PhishingAnalyzer
from verity.trust.domain.validation import ValidationParams
from verity.trust.infrastructure.adapters import (
    SqlLatencyRecorder,
    SqlVerificationCounter,
    verify_signature,
)
from verity.trust.infrastructure.file_sources import (
    FileRegistryDocumentSource,
    FileTrustAnchorSource,
)
from verity.trust.infrastructure.gemini_summary import (
    GeminiSummaryAdapter,
    valid_api_key,
    valid_model_name,
)
from verity.trust.infrastructure.identification.doh import DohAdapter
from verity.trust.infrastructure.identification.evm_evidence import EvmEvidenceAdapter
from verity.trust.infrastructure.identification.rdap import RdapAdapter
from verity.trust.infrastructure.identification.threat_feed import LocalThreatFeed
from verity.trust.infrastructure.incident_events import (
    REQUIRED_EVENT_TYPES,
    incident_lifecycle_handlers,
)
from verity.trust.infrastructure.regulatory.generator_identity import code_fingerprint
from verity.trust.infrastructure.regulatory.store import SqlRegulatoryStore
from verity.trust.infrastructure.sql_trust_state import SqlTrustStateStore
from verity.trust.infrastructure.unicode_security import shared_unicode_security
from verity.trust.infrastructure.url_parser import AdaUrlParser
from verity.trust.presentation.api import TrustApi
from verity.trust.presentation.api import router as trust_router
from verity.trust.presentation.entity_api import router as entity_router
from verity.trust.presentation.summary_api import EvidenceSummaryApi
from verity.trust.presentation.summary_api import router as evidence_summary_router

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")

_SAFE_LOC_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")

# Política do frontend servido (D-FE-2): só recursos da própria origem, sem scripts ou
# estilos inline, sem incorporação em outros sites.
def frontend_security_headers(evm_simulator_origin: str | None = None) -> dict[str, str]:
    """CSP do frontend. `connect-src` só ganha a origem do simulador EVM quando ela é
    configurada (EVM_SIMULATOR_ORIGIN, ADR-0024); nenhuma outra origem externa é liberada."""
    connect = "'self'" + (f" {evm_simulator_origin}" if evm_simulator_origin else "")
    return {
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            f"connect-src {connect}; font-src 'self'; object-src 'none'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }


FRONTEND_SECURITY_HEADERS = frontend_security_headers()
# P-TR-11: as duas rotas públicas de verificação dividem o mesmo limite por cliente.
VERIFICATION_RATE_RULES = (
    RateLimitRule("POST", "/api/v1/verifications", "verification"),
    RateLimitRule("POST", "/api/v1/verifications/message", "verification"),
    RateLimitRule("POST", "/api/v1/verifications/entities", "verification"),
    RateLimitRule("POST", "/api/v1/regulatory/lookups", "verification"),
)
# Pacote ODbL da base derivada (4.6): balde próprio, para que downloads e verificações não
# consumam a franquia um do outro. O pacote é servido do cache por versão.
ODBL_EXPORT_RATE_RULES = (
    RateLimitRule("GET", "/api/v1/regulatory/derived-database", "odbl_export"),
    RateLimitRule("GET", "/api/v1/regulatory/derived-database/package.zip", "odbl_export"),
)
# P-TX-10: análise de transação com balde próprio, no mesmo limite por cliente.
TRANSACTION_RATE_RULES = (
    RateLimitRule("POST", "/api/v1/transactions/analyses", "transaction"),
    # ADR-0020: cada consulta pública gera até 5 chamadas RPC de saída; mesmo balde por cliente.
    RateLimitRule("POST", "/api/v1/transactions/lookups", "transaction"),
)
# Incident Response (API administrativa): as duas rotas de escrita dividem um balde próprio. Sem
# autenticação nesta versão, o limite por cliente é a única barreira contra uso abusivo.
INCIDENT_RATE_RULES = (
    RateLimitRule("POST", "/api/v1/admin/incidents", "incident"),
    RateLimitRule("POST", "/api/v1/admin/incidents/{incident_id}/transitions", "incident"),
)
# Chat da Lina: balde próprio, mesmo limite por cliente das demais rotas públicas.
LINA_CHAT_RATE_RULES = (RateLimitRule("POST", "/api/v1/lina-chat/messages", "lina_chat"),)
# Resumo opcional por IA: balde próprio por cliente; o limite global de chamadas ao provedor
# fica no caso de uso (PROVIDER_CALLS_PER_MINUTE).
EVIDENCE_SUMMARY_RATE_RULES = (
    RateLimitRule("POST", "/api/v1/lina/evidence-summaries", "evidence_summary"),)
health_router = APIRouter(prefix="/api/v1", tags=["health"])


def _safe_loc(part: object) -> object:
    if isinstance(part, int) or (isinstance(part, str) and _SAFE_LOC_PART.fullmatch(part)):
        return part
    return "<redacted>"


async def validation_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """422 sem eco do conteúdo enviado (I-TR-17, T-20).

    Mantém o formato `{"detail": [{"type", "loc", "msg"}]}` do FastAPI, mas remove
    `input`, `ctx` e `url`, e troca por `<redacted>` partes de `loc` que não sejam nomes
    simples de campo (uma chave extra escolhida pelo cliente pode conter o texto).
    """
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    detail = [{"type": error.get("type", "value_error"),
               "loc": [_safe_loc(part) for part in error.get("loc", ())],
               "msg": "Invalid request."} for error in errors]
    return JSONResponse({"detail": detail}, status_code=422,
                        headers={"Cache-Control": "no-store"})


@health_router.get("/health")
def health() -> dict[str, str]:
    # Não expõe versão, ambiente nem detalhes internos.
    return {"status": "ok"}


def _build_incident_response(
    sessions: sessionmaker[Session], clock: ClockPort
) -> IncidentResponseApi:
    repository = SqlIncidentRepository(sessions, clock)
    return IncidentResponseApi(
        create_incident=CreateIncident(repository, clock),
        get_incident=GetIncident(repository),
        list_incidents=ListIncidents(repository),
        transition_incident=TransitionIncident(repository, clock),
        list_events=ListIncidentEvents(repository),
        get_summary=GetIncidentSummary(repository),
    )


def _build_outbox_runner(
    settings: Settings, clock: ClockPort, sessions: sessionmaker[Session]
) -> OutboxRunner | None:
    """Despachante da outbox, só quando habilitado (ADR-0015).

    O escopo é fixo nos tipos que Trust consome (`REQUIRED_EVENT_TYPES`). `OutboxDispatcher`
    recusa ser construído sem handler para cada um, então a aplicação não sobe com um tipo
    obrigatório sem consumidor, e eventos de outros tipos nunca são marcados como entregues.
    """
    if not settings.outbox_dispatcher_enabled:
        return None
    dispatcher = OutboxDispatcher(
        sessions, incident_lifecycle_handlers(clock), clock, scope=REQUIRED_EVENT_TYPES)
    return OutboxRunner(dispatcher, settings.outbox_dispatch_interval_seconds)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    runner: OutboxRunner | None = app.state.outbox_runner
    if runner is not None:
        runner.start()
    try:
        yield
    finally:
        if runner is not None:
            runner.stop()
        app.state.evidence_summary.summarize.close()
        app.state.lina_chat.converse.close()
        if app.state.trust.entities is not None:
            app.state.trust.entities.close()


_summary_log = logging.getLogger("verity.trust.evidence_summary")


def _gemini_number(raw: str, low: float, high: float) -> float | None:
    try:
        value = float(raw.strip())
    except ValueError:
        return None
    return value if low <= value <= high else None


@dataclass(frozen=True)
class _GeminiSetup:
    adapter: GeminiSummaryAdapter | None
    unavailable: SummaryOutcome
    model: str = ""
    timeout_s: float = PROVIDER_TIMEOUT_S
    cache_ttl_s: float = 600


def _gemini_setup(settings: Settings, feature: str) -> _GeminiSetup:
    """Um único adaptador Gemini por recurso, com a mesma configuração (`GEMINI_*`). Desligado
    por padrão; configuração inválida deixa o recurso indisponível sem impedir a aplicação de
    subir. Nada de chave em log."""
    if not settings.gemini_api_enabled:
        return _GeminiSetup(None, SummaryOutcome.DISABLED)
    key = "" if settings.gemini_api_key is None else settings.gemini_api_key.get_secret_value()
    model = (settings.gemini_model or "").strip()
    timeout = _gemini_number(settings.gemini_timeout_seconds, 0.1, PROVIDER_TIMEOUT_S)
    ttl = _gemini_number(settings.gemini_cache_ttl_seconds, 0, 86_400)
    problems = [name for name, bad in (
        ("GEMINI_API_KEY", not valid_api_key(key.strip())),
        ("GEMINI_MODEL", not valid_model_name(model)),
        ("GEMINI_TIMEOUT_SECONDS", timeout is None),
        ("GEMINI_CACHE_TTL_SECONDS", ttl is None)) if bad]
    if problems or timeout is None or ttl is None:
        # Só os nomes das variáveis com problema; nunca os valores.
        _summary_log.warning("%s misconfigured: %s", feature, ", ".join(problems))
        return _GeminiSetup(None, SummaryOutcome.MISCONFIGURED)
    return _GeminiSetup(GeminiSummaryAdapter(key.strip(), model), SummaryOutcome.OK, model,
                        timeout, ttl)


def build_evidence_summary(settings: Settings) -> SummarizeEvidence:
    """Resumo opcional por IA (ADR-0008, emenda)."""
    setup = _gemini_setup(settings, "evidence_summary")
    if setup.adapter is None:
        return SummarizeEvidence(None, unavailable=setup.unavailable)
    return SummarizeEvidence(setup.adapter, model=setup.model, cache_ttl_s=setup.cache_ttl_s,
                             provider_timeout_s=setup.timeout_s)


def build_lina_conversation(settings: Settings) -> ConverseWithLina:
    """Lina conversacional (ADR-0027). Exige `LINA_CHAT_AI_ENABLED=true` além do Gemini
    configurado, porque envia texto livre da pessoa (já sem dados pessoais) ao provedor; o
    resumo do ADR-0008 só envia códigos. Sem isso, o chat responde pelo catálogo."""
    if not settings.lina_chat_ai_enabled:
        return ConverseWithLina(None, unavailable=SummaryOutcome.DISABLED)
    setup = _gemini_setup(settings, "lina_chat")
    # Fase 4: contexto das análises, só em memória, só com o provedor configurado.
    contexts = None if setup.adapter is None else AnalysisContextStore(time.monotonic)
    return ConverseWithLina(setup.adapter, unavailable=setup.unavailable, contexts=contexts)


_GIT_COMMIT = re.compile(r"[0-9a-f]{7,40}")


BACKEND_ROOT = Path(__file__).resolve().parents[2]  # src/verity/main.py -> raiz do backend


def generator_info(settings: Settings, backend_root: Path = BACKEND_ROOT) -> GeneratorInfo:
    """Versão do projeto, revisão informada e impressão digital da árvore que está rodando.
    Nada é inventado: sem revisão válida, o commit é "unknown"; a árvore nunca é declarada
    igual ao commit (`tree_state` "not_verified")."""
    code_sha256, files, _ = code_fingerprint(backend_root, GENERATOR_SOURCES)
    commit, origin = "unknown", "unavailable"
    for source, value in (("VERITY_GIT_COMMIT", settings.verity_git_commit),
                          ("RENDER_GIT_COMMIT", settings.render_git_commit)):
        if value is not None and _GIT_COMMIT.fullmatch(value.strip().lower()):
            commit, origin = value.strip().lower(), source
            break
    return GeneratorInfo("verity-backend", __version__, commit, origin, code_sha256, files)


def _build_trust(
    settings: Settings, clock: ClockPort, sessions: sessionmaker[Session],
    evm: EvmEvidenceAdapter | None = None,
) -> TrustApi:
    anchors = FileTrustAnchorSource(settings.trust_anchors_path)
    state = TrustRegistryState(
        anchors=anchors,
        documents=FileRegistryDocumentSource(settings.registry_document_path),
        store=SqlTrustStateStore(sessions, clock),
        verify_signature=verify_signature,
        clock=clock,
        params=ValidationParams(
            max_validity=timedelta(hours=settings.registry_max_validity_hours),
            clock_skew=timedelta(seconds=settings.trust_clock_skew_seconds),
        ),
        cache_ttl=timedelta(seconds=settings.trust_cache_ttl_seconds),
    )
    parser, counter = AdaUrlParser(), SqlVerificationCounter(sessions, clock)
    latency = SqlLatencyRecorder(sessions, clock)
    # D-2B-7 (revisada): o EIP-55 de carteiras usa o mesmo Keccak-256 de Transaction
    # Intelligence (D-TX-DEP-1), injetado aqui por porta; Trust não importa outro contexto.
    verify = VerifyIdentifier(state, parser, shared_unicode_security(), clock, counter, latency,
                              keccak=keccak256)
    regulatory_store = SqlRegulatoryStore(sessions, clock)
    regulatory = LookupRegulatory(regulatory_store, clock, settings.regulatory_stale_after_days)
    # ADR-0028: veredito sempre local; evidências gratuitas só com a opção ligada.
    evidence = settings.identification_evidence_enabled
    entities = VerifyEntities(
        verify, state, anchors, verify_signature, parser, clock,
        # Base ODbL só com autorização explícita (B-3); sem ela, a fonte aparece desligada.
        regulatory=regulatory if settings.regulatory_corroboration_enabled else None,
        rdap=RdapAdapter(clock.now) if evidence else None,
        dns=DohAdapter(clock.now) if evidence else None,
        feed=LocalThreatFeed(settings.threat_feed_path, clock.now,
                             max_age_s=settings.threat_feed_max_age_hours * 3600)
        if evidence and settings.threat_feed_path is not None else None,
        evm=evm if evidence else None, evidence_enabled=evidence,
        deadline_s=settings.identification_deadline_seconds,
        source_timeout_s=settings.identification_source_timeout_seconds)
    return TrustApi(
        verify=verify,
        message=VerifyMessage(verify, state, parser, clock, counter, latency,
                              analyzer=PhishingAnalyzer(parser, shared_unicode_security())),
        registry=PublicRegistry(state, anchors),
        regulatory=regulatory,
        entities=entities,
        derived_database=ExportDerivedDatabase(regulatory_store, generator_info(settings)),
        # Q-TX-5: reconhecimento só pelas entradas WALLET do registro assinado.
        recognition=RecognitionQuery(state, clock),
    )


class FrontendFiles(StaticFiles):
    """Arquivos do build do frontend com os cabeçalhos de segurança acima."""
    def __init__(self, *, directory: Path, html: bool,
                 headers: dict[str, str] | None = None) -> None:
        super().__init__(directory=directory, html=html)
        self._security_headers = headers or FRONTEND_SECURITY_HEADERS

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(self._security_headers)
        if path in {".", "index.html"}:
            # index.html aponta para arquivos com hash; precisa ser revalidado a cada carga.
            response.headers["Cache-Control"] = "no-cache"
        return response
_incident_log = logging.getLogger("verity.incident_response.admin")


class AdminWriteDeniedError(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code


async def _admin_write_denied(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AdminWriteDeniedError):  # pragma: no cover - registrado só para ele
        raise exc
    detail = ("Incident writes are disabled." if exc.status_code == 503
              else "Valid administrative credential required.")
    return JSONResponse({"detail": detail, "code": exc.code}, status_code=exc.status_code,
                        headers={"Cache-Control": "no-store"})


def _incident_write_guard(credential: AdminCredential) -> Callable[[Request], None]:
    """Consultas passam; escritas exigem a credencial (ADR-0025). Roda depois do rate limit."""
    def guard(request: Request) -> None:
        if request.method in {"GET", "HEAD"}:
            return
        outcome = credential.check(request.headers.get("authorization"))
        # Log só com o resultado: nunca o token, o cabeçalho ou o corpo.
        _incident_log.info("incident_admin_write outcome=%s method=%s", outcome.value,
                           request.method)
        if outcome is CredentialCheck.NOT_CONFIGURED:
            raise AdminWriteDeniedError(503, "ADMIN_WRITE_DISABLED")
        if outcome is not CredentialCheck.OK:
            raise AdminWriteDeniedError(403, "ADMIN_CREDENTIAL_INVALID")
    return guard


def create_app(settings: Settings | None = None, clock: ClockPort | None = None,
               chain_reader: ChainReaderPort | None = None,
               simulation_port: SimulationPort | None = None) -> FastAPI:
    settings = settings or Settings()
    clock = clock or SystemClock()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="VERITY",
        docs_url=None if settings.app_env == "demo-public" else "/docs",
        redoc_url=None,
        openapi_url=None if settings.app_env == "demo-public" else "/openapi.json",
        lifespan=_lifespan,
    )
    app.state.settings = settings
    sessions = session_factory(create_db_engine(settings.database_url))  # uma engine por processo
    lina = build_lina_conversation(settings)
    # ADR-0027, Fase 4: as rotas de análise entregam a própria resposta à Lina só quando a
    # conversa com IA está ligada; sem isso, as respostas ficam idênticas às atuais.
    publish = lina.publish_context if lina.publishes_context else None
    # ADR-0020: um adaptador por rede pública da D3, configurado só por variáveis do backend.
    reader = chain_reader or build_chain_reader(settings.evm_rpc_urls(),
                                                settings.evm_rpc_allowed_host_set(),
                                                enabled_chains=settings.evm_rpc_enabled_chain_set())
    sourcify = SourcifyClient() if settings.sourcify_enabled else None
    app.state.trust = replace(
        _build_trust(settings, clock, sessions, EvmEvidenceAdapter(reader, sourcify, clock.now)),
        publish_context=publish)
    app.state.incidents = _build_incident_response(sessions, clock)
    app.state.outbox_runner = _build_outbox_runner(settings, clock, sessions)
    # Design §7 (Q-TX-5): contrapartes reconhecidas só pelas entradas WALLET do registro
    # assinado. A ACL de Transaction Intelligence consome a RecognitionQuery de Trust; os dois
    # contextos não se importam.
    recognition = app.state.trust.recognition
    # ADR-0024, emenda D-TX-5: simulação opcional pelo simulador isolado; sem URL, desligada.
    simulator = simulation_port or build_simulator(
        settings.evm_simulator_api_url, settings.app_env, settings.evm_simulator_timeout_seconds,
        lambda address: to_checksum(address, keccak256))
    analyze = AnalyzeTransaction(
        keccak256, None if recognition is None else TrustRecognitionAdapter(recognition),
        clock=clock.now,  # o relógio decide se a revisão do perfil técnico está vigente
        simulator=simulator)
    # ADR-0021: ABI do Sourcify só como decodificação auxiliar; desligada sem SOURCIFY_ENABLED.
    external = ExternalAbiDecoder(reader, sourcify,
                                  keccak256, clock.now,
                                  cache_ttl_s=settings.sourcify_cache_ttl_seconds)
    app.state.transactions = TransactionApi(analyze=analyze, keccak=keccak256, clock=clock.now,
                                            lookup=LookupTransaction(reader, analyze, external),
                                            reader=reader, publish_context=publish)
    if settings.security_findings_path is not None:  # nunca em demo-public (Settings)
        app.state.security_assurance = SecurityAssuranceApi(
            findings=ListFindings(MarkdownFindingSource(settings.security_findings_path)))
    app.state.lina_chat = LinaChatApi(converse=lina)
    app.state.evidence_summary = EvidenceSummaryApi(summarize=build_evidence_summary(settings))
    hsts = settings.app_env == "demo-public"  # HTTPS só no ambiente publicado
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    register_incident_error_handlers(app)
    app.add_exception_handler(AdminWriteDeniedError, _admin_write_denied)
    app.add_exception_handler(Exception, unhandled_error_handler_for(hsts))

    # Middlewares: o último registrado é o mais externo (ver shared/infrastructure/http_security).
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(
        RateLimitMiddleware,
        limiters={
            "verification": SlidingWindowRateLimiter(
                clock, settings.rate_limit_verification_per_minute),
            "transaction": SlidingWindowRateLimiter(
                clock, settings.rate_limit_verification_per_minute),
            "lina_chat": SlidingWindowRateLimiter(
                clock, settings.rate_limit_verification_per_minute),
            "evidence_summary": SlidingWindowRateLimiter(
                clock, settings.rate_limit_verification_per_minute),
            "incident": SlidingWindowRateLimiter(
                clock, settings.rate_limit_verification_per_minute),
            "odbl_export": SlidingWindowRateLimiter(
                clock, settings.rate_limit_odbl_export_per_minute),
        },
        rules=(VERIFICATION_RATE_RULES + TRANSACTION_RATE_RULES + LINA_CHAT_RATE_RULES
               + EVIDENCE_SUMMARY_RATE_RULES + INCIDENT_RATE_RULES + ODBL_EXPORT_RATE_RULES),
        trusted_proxy_hops=settings.trusted_proxy_hops,
        client_ip_header=settings.client_ip_header,
    )

    @app.middleware("http")
    async def correlate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _VALID_REQUEST_ID.fullmatch(incoming) else new_id()
        request.state.request_id = request_id  # o handler de erros genéricos o reutiliza
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    app.add_middleware(SecurityHeadersMiddleware, hsts=hsts)

    app.include_router(health_router)
    app.include_router(trust_router)
    app.include_router(entity_router)
    app.include_router(transactions_router)
    if settings.security_findings_path is not None:
        # Achados do laboratório: só em ambiente local ou de teste, por opção explícita.
        app.include_router(security_assurance_router)
    app.include_router(lina_chat_router)
    app.include_router(evidence_summary_router)
    if settings.incident_public_read_enabled:
        # ADR-0025: consulta pública; escrita só com a credencial administrativa.
        guard = _incident_write_guard(AdminCredential(settings.incident_admin_token_sha256))
        app.include_router(incident_router, dependencies=[Depends(guard)])
    elif settings.incident_admin_api_enabled:
        # Sem autenticação (ADR-0011 ainda não implementado): só montada por opção explícita,
        # nunca em demo-public.
        app.include_router(incident_router)
    if settings.frontend_dist_path is not None:
        # Montado depois das rotas da API, que continuam com precedência.
        app.mount("/", FrontendFiles(directory=settings.frontend_dist_path, html=True,
                      headers=frontend_security_headers(settings.evm_simulator_origin)),
                  name="frontend")
    return app
