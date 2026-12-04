"""Indisponibilidade e reinicialização do Anvil, com processo real."""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from verity_evm_simulator.anvil import EXPECTED_TOKEN, AnvilManager, InitializationError
from verity_evm_simulator.app import create_app
from verity_evm_simulator.config import ANVIL_RPC_URL
from verity_evm_simulator.rpc import RpcClient

from .conftest import CONTRACT, make_settings, needs_anvil


def test_missing_anvil_binary_means_unavailable_never_a_result() -> None:
    manager = AnvilManager(RpcClient(ANVIL_RPC_URL), "/nonexistent/anvil", CONTRACT,
                           start_timeout_s=1)
    with pytest.raises(InitializationError):
        asyncio.run(manager.start())
    assert manager.state == "UNAVAILABLE"


@needs_anvil
def test_dead_node_is_restarted_and_fixtures_are_recreated() -> None:
    settings = make_settings()
    with TestClient(create_app(settings, watchdog_interval_s=3600)) as client:
        app_manager = _manager(client)
        assert app_manager.starts == 1
        app_manager._process.kill()  # type: ignore[union-attr]
        _wait(lambda: not app_manager.process_alive())
        assert client.get("/health").status_code == 503
        body = client.get("/api/v1/scenarios")  # recria o Anvil e o estado inicial
        assert body.status_code == 200
        assert body.json()["token"]["address"] == EXPECTED_TOKEN
        assert app_manager.starts == 2
        assert client.get("/health").status_code == 200


@needs_anvil
def test_watchdog_recreates_the_node_without_a_request() -> None:
    with TestClient(create_app(make_settings(), watchdog_interval_s=0.2)) as client:
        manager = _manager(client)
        manager._process.kill()  # type: ignore[union-attr]
        _wait(lambda: manager.starts == 2 and manager.process_alive(), timeout=20)
        assert client.get("/health").status_code == 200


@needs_anvil
def test_unreachable_rpc_returns_simulation_unavailable() -> None:
    with TestClient(create_app(make_settings(), watchdog_interval_s=3600)) as client:
        manager = _manager(client)
        tx = client.get("/api/v1/scenarios").json()["scenarios"][0]["transaction"]
        manager._bin = "/nonexistent/anvil"  # a reinicialização vai falhar
        manager._process.kill()  # type: ignore[union-attr]
        _wait(lambda: not manager.process_alive())
        response = client.post("/api/v1/simulations", json=tx)
        assert response.status_code == 503
        assert response.json() == {"error": "SIMULATION_UNAVAILABLE"}
        assert client.get("/health").status_code == 503


@needs_anvil
def test_rate_limit_on_simulations() -> None:
    with TestClient(create_app(make_settings(simulations_per_minute=2))) as client:
        tx = client.get("/api/v1/scenarios").json()["scenarios"][2]["transaction"]
        codes = [client.post("/api/v1/simulations", json=tx).status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        limited = client.post("/api/v1/simulations", json=tx)
        assert limited.json() == {"error": "RATE_LIMITED"} and "retry-after" in limited.headers


def _manager(client: TestClient) -> AnvilManager:
    app = client.app
    for route in app.routes:  # type: ignore[attr-defined]
        endpoint = getattr(route, "endpoint", None)
        if endpoint is not None and endpoint.__name__ == "health":
            for cell in endpoint.__closure__ or ():
                if isinstance(cell.cell_contents, AnvilManager):
                    return cell.cell_contents
    raise AssertionError("manager não encontrado")


def _wait(condition: object, timeout: float = 10) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():  # type: ignore[operator]
            return
        time.sleep(0.05)
    raise AssertionError("condição não atingida")
