"""API pública do simulador. Não existe rota de proxy RPC nem parâmetro de endpoint."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .abi import has_valid_checksum, is_address, to_checksum
from .anvil import PARTICIPANTS, AnvilManager, InitializationError, SimulatorState
from .config import ANVIL_RPC_URL, CHAIN_ID, Settings
from .http import (
    BodyLimitMiddleware,
    InFlightLimitMiddleware,
    RateLimiter,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from .rpc import RpcClient
from .scenarios import SCENARIOS
from .simulation import SimulationRejectedError, SimulationUnavailableError, Simulator, TxRequest

log = logging.getLogger("verity.evm_simulator")

Address = Annotated[str, StringConstraints(pattern=r"^0x[0-9a-fA-F]{40}$")]
HexData = Annotated[str, StringConstraints(pattern=r"^0x([0-9a-fA-F]{2}){0,1024}$")]
Decimal = Annotated[str, StringConstraints(pattern=r"^(0|[1-9][0-9]{0,77})$")]
_HEX = re.compile(r"^0x([0-9a-fA-F]{2})*$")


class SimulationIn(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, strict=True)
    chain_id: int
    sender: Address = Field(alias="from")
    to: Address
    value: Decimal = "0"
    data: HexData = "0x"


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


def create_app(settings: Settings | None = None, manager: AnvilManager | None = None,
               watchdog_interval_s: float = 5.0) -> FastAPI:
    settings = settings or Settings.from_env()
    rpc = RpcClient(ANVIL_RPC_URL)
    manager = manager or AnvilManager(rpc, settings.anvil_bin, settings.contract_bin_path,
                                      divergent_bin_path=settings.divergent_bin_path)
    simulator = Simulator(manager, settings.max_waiting, settings.simulation_timeout_s,
                          queue_timeout_s=settings.simulation_timeout_s)

    async def watchdog() -> None:
        while True:
            await asyncio.sleep(watchdog_interval_s)
            if manager.lock.locked() or await manager.healthy():
                continue
            async with manager.lock:
                with contextlib.suppress(InitializationError):
                    await manager.ensure_ready()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with manager.lock:
            await manager.start()  # a API só sobe depois do estado inicial conferido
        task = asyncio.create_task(watchdog())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            async with manager.lock:
                await manager.stop()
            await manager.rpc.aclose()

    app = FastAPI(title="VERITY EVM Simulator", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({".".join(str(p) for p in e.get("loc", ())[1:]) for e in exc.errors()})
        return JSONResponse({"error": "INVALID_REQUEST", "fields": fields}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unexpected_error type=%s", type(exc).__name__)
        return _error(500, "INTERNAL_ERROR")

    @app.get("/health")
    async def health() -> JSONResponse:
        if manager.state is SimulatorState.STARTING:
            return JSONResponse({"status": "STARTING"}, status_code=503)
        if not await manager.healthy():
            return JSONResponse({"status": "UNAVAILABLE"}, status_code=503)
        return JSONResponse({"status": "OK", "anvil": "OK", "chain_id": CHAIN_ID})

    @app.get("/api/v1/scenarios")
    async def scenarios() -> Any:
        try:
            token = await simulator.current_token()
        except SimulationUnavailableError as exc:
            return _error(503, exc.code)
        return {
            "environment": {"network": "Anvil local de demonstração", "chain_id": CHAIN_ID,
                            "public_blockchain": False},
            "token": {"address": token.address, "symbol": token.symbol,
                      "decimals": token.decimals},
            # Contratos sintéticos disponíveis; o divergente existe só para testar R-TX-018/019.
            "fixtures": [{"address": t.address, "symbol": t.symbol, "decimals": t.decimals,
                          "role": t.role} for t in (token, manager.divergent) if t is not None],
            "participants": [{"address": a, "label": label} for a, label in PARTICIPANTS.items()],
            "scenarios": [s.as_dict() for s in SCENARIOS
                          if manager.divergent is not None or not s.divergent],
        }

    @app.post("/api/v1/simulations")
    async def simulate(body: SimulationIn) -> Any:
        if body.chain_id != CHAIN_ID:
            return _error(422, "CHAIN_NOT_ALLOWED")
        for address in (body.sender, body.to):
            if not is_address(address) or not has_valid_checksum(address):
                return _error(422, "ADDRESS_CHECKSUM_INVALID")
        if not _HEX.fullmatch(body.data):
            return _error(422, "INVALID_REQUEST")
        request = TxRequest(sender=to_checksum(body.sender), to=to_checksum(body.to),
                            value=int(body.value), data=body.data.lower())
        try:
            return await simulator.run(request)
        except SimulationRejectedError as exc:
            return _error(422, exc.code)
        except SimulationUnavailableError as exc:
            return _error(503, exc.code)

    # Ordem (de fora para dentro): CORS, cabeçalhos, pedidos simultâneos, limite de corpo, rate
    # limit, rotas. Assim até 413, 429 e 503 levam o cabeçalho CORS para a origem permitida.
    app.add_middleware(RateLimitMiddleware,
                       simulations=RateLimiter(settings.simulations_per_minute),
                       reads=RateLimiter(settings.reads_per_minute),
                       trusted_proxy_hops=settings.trusted_proxy_hops,
                       cloudflare_networks=settings.cloudflare_networks)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(InFlightLimitMiddleware, limit=settings.max_in_flight)
    app.add_middleware(SecurityHeadersMiddleware)
    if settings.allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.allowed_origins),
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                           allow_credentials=False, max_age=600)
    return app
