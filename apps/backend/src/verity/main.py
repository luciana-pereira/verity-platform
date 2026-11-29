"""Composição da aplicação FastAPI (Fatia 1: saúde e correlação de requisições).

Execução local, em `apps/backend`:
`PYTHONPATH=src:../../packages/trust-core/src uv run uvicorn verity.main:create_app --factory`.
"""

import re
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response

from verity.shared.config import Settings
from verity.shared.infrastructure.logging import configure_logging, request_id_var
from verity.shared.kernel.ids import new_id

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")

health_router = APIRouter(prefix="/api/v1", tags=["health"])


@health_router.get("/health")
def health() -> dict[str, str]:
    # Não expõe versão, ambiente nem detalhes internos.
    return {"status": "ok"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="VERITY",
        docs_url=None if settings.app_env == "demo-public" else "/docs",
        redoc_url=None,
        openapi_url=None if settings.app_env == "demo-public" else "/openapi.json",
    )
    app.state.settings = settings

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
    return app
