"""Composição da aplicação FastAPI (raiz de composição).

Execução local, em `apps/backend`:
`PYTHONPATH=src:../../packages/trust-core/src uv run uvicorn verity.main:create_app --factory`.
"""

import re
from collections.abc import Awaitable, Callable
from datetime import timedelta

from fastapi import APIRouter, FastAPI, Request, Response

from verity.shared.config import Settings
from verity.shared.infrastructure.db import create_sqlite_engine, session_factory
from verity.shared.infrastructure.logging import configure_logging, request_id_var
from verity.shared.kernel.clock import ClockPort, SystemClock
from verity.shared.kernel.ids import new_id
from verity.trust.application.registry_state import TrustRegistryState
from verity.trust.application.verification import PublicRegistry, VerifyIdentifier
from verity.trust.domain.validation import ValidationParams
from verity.trust.infrastructure.adapters import SqlVerificationCounter, verify_signature
from verity.trust.infrastructure.file_sources import (
    FileRegistryDocumentSource,
    FileTrustAnchorSource,
)
from verity.trust.infrastructure.sql_trust_state import SqlTrustStateStore
from verity.trust.infrastructure.url_parser import AdaUrlParser
from verity.trust.presentation.api import TrustApi
from verity.trust.presentation.api import router as trust_router

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")

health_router = APIRouter(prefix="/api/v1", tags=["health"])


@health_router.get("/health")
def health() -> dict[str, str]:
    # Não expõe versão, ambiente nem detalhes internos.
    return {"status": "ok"}


def _build_trust(settings: Settings, clock: ClockPort) -> TrustApi:
    sessions = session_factory(create_sqlite_engine(settings.database_url))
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
    return TrustApi(
        verify=VerifyIdentifier(state, AdaUrlParser(), clock,
                                SqlVerificationCounter(sessions, clock)),
        registry=PublicRegistry(state, anchors),
    )


def create_app(settings: Settings | None = None, clock: ClockPort | None = None) -> FastAPI:
    settings = settings or Settings()
    clock = clock or SystemClock()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="VERITY",
        docs_url=None if settings.app_env == "demo-public" else "/docs",
        redoc_url=None,
        openapi_url=None if settings.app_env == "demo-public" else "/openapi.json",
    )
    app.state.settings = settings
    app.state.trust = _build_trust(settings, clock)

    @app.middleware("http")
    async def correlate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _VALID_REQUEST_ID.fullmatch(incoming) else new_id()
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    app.include_router(health_router)
    app.include_router(trust_router)
    return app
