"""Identificação do cliente, rate limit, pedidos simultâneos e fila. Sem Anvil."""

from __future__ import annotations

import asyncio
import logging
import types
from typing import Any

import pytest
from fastapi.testclient import TestClient

from verity_evm_simulator.config import ConfigError, Settings
from verity_evm_simulator.http import (
    OVERFLOW_KEY,
    UNIDENTIFIED_KEY,
    InFlightLimitMiddleware,
    ProxyShapeLog,
    RateLimiter,
    RateLimitMiddleware,
    client_key,
    parse_networks,
)
from verity_evm_simulator.simulation import SimulationUnavailableError, Simulator

# Faixas publicadas pelo Cloudflare (https://www.cloudflare.com/ips-v4 e /ips-v6, 2026-12-06),
# reduzidas ao necessário para os testes.
CF = parse_networks("162.158.0.0/15,104.16.0.0/13,2400:cb00::/32")
CF_EDGE = "162.158.10.20"
RENDER_PROXY = "10.201.3.4"
# Formato esperado atrás do Cloudflare (D-HTTP-2): "cliente, Cloudflare, proxy interno". Com
# SIMULATOR_TRUSTED_PROXY_HOPS=2, o salto lido é o do Cloudflare.
HOPS = 2


def via_cf(prefix: str) -> str:
    return f"{prefix}, {CF_EDGE}, {RENDER_PROXY}"


def scope(xff: list[str] | None = None, cf: list[str] | None = None,
          peer: str = RENDER_PROXY, path: str = "/api/v1/scenarios",
          method: str = "GET") -> dict[str, Any]:
    headers = [(b"x-forwarded-for", v.encode()) for v in xff or []]
    headers += [(b"cf-connecting-ip", v.encode()) for v in cf or []]
    return {"type": "http", "method": method, "path": path, "client": (peer, 1234),
            "headers": headers}


# ------------------------------------------------------------------ identificação do cliente

def test_without_trusted_proxies_forwarded_and_cloudflare_headers_are_ignored() -> None:
    forged = scope(xff=["1.1.1.1"], cf=["2.2.2.2"], peer="198.51.100.5")
    assert client_key(forged, 0) == "198.51.100.5"
    assert client_key(forged, 0, CF) == "198.51.100.5"


def test_trusted_cloudflare_edge_uses_cf_connecting_ip() -> None:
    request = scope(xff=[via_cf("198.51.100.7")], cf=["198.51.100.7"])
    assert client_key(request, HOPS, CF) == "198.51.100.7"


def test_forged_cf_connecting_ip_from_an_untrusted_edge_is_ignored() -> None:
    # O cliente chegou à borda sem passar pelo Cloudflare e mandou o próprio CF-Connecting-IP.
    request = scope(xff=[f"9.9.9.9, 198.51.100.9, {RENDER_PROXY}"], cf=["9.9.9.9"])
    assert client_key(request, HOPS, CF) == "198.51.100.9"


def test_cloudflare_header_is_never_used_when_no_networks_are_configured() -> None:
    request = scope(xff=[via_cf("198.51.100.7")], cf=["203.0.113.1"])
    assert client_key(request, HOPS) == CF_EDGE


def test_only_the_trusted_right_side_of_forwarded_for_is_read() -> None:
    honest = scope(xff=[via_cf("198.51.100.7")], cf=["198.51.100.7"])
    forged = scope(xff=[via_cf("6.6.6.6, 7.7.7.7, 198.51.100.7")], cf=["198.51.100.7"])
    assert client_key(honest, HOPS, CF) == client_key(forged, HOPS, CF) == "198.51.100.7"
    # Sem Cloudflare: o N-ésimo a partir da direita; o que o cliente prefixa não muda a chave.
    assert client_key(scope(xff=[f"6.6.6.6, 198.51.100.8, {RENDER_PROXY}"]), HOPS) == \
        "198.51.100.8"
    assert client_key(scope(xff=[f"198.51.100.8, {RENDER_PROXY}"]), HOPS) == "198.51.100.8"


@pytest.mark.parametrize("xff", [
    None,                                            # ausente
    [via_cf("198.51.100.7"), "1.1.1.1"],             # repetido
    [RENDER_PROXY],                                  # menos saltos que os confiáveis
    [f"not-an-ip, {RENDER_PROXY}"],                  # endereço inválido no trecho confiável
    [f"198.51.100.7, {RENDER_PROXY}:443"],           # porta não é aceita
    ["198.51.100.7, "],                              # item vazio
    ["1.1.1.1, " * 200 + via_cf("198.51.100.7")],    # grande demais
])
def test_malformed_forwarded_for_falls_into_the_shared_unidentified_bucket(
        xff: list[str] | None) -> None:
    assert client_key(scope(xff=xff), HOPS, CF) == UNIDENTIFIED_KEY


@pytest.mark.parametrize("cf", [None, ["not-an-ip"], ["198.51.100.7", "198.51.100.8"],
                                ["1" * 80]])
def test_invalid_cf_header_from_cloudflare_uses_the_edge_bucket(cf: list[str] | None) -> None:
    request = scope(xff=[via_cf("198.51.100.7")], cf=cf)
    assert client_key(request, HOPS, CF) == f"cloudflare:{CF_EDGE}"


def test_ipv6_clients_are_grouped_by_64() -> None:
    a = scope(xff=[via_cf("x")], cf=["2001:db8:1:2::a"])
    b = scope(xff=[via_cf("y")], cf=["2001:db8:1:2:ffff::b"])
    other = scope(xff=[via_cf("z")], cf=["2001:db8:1:3::a"])
    assert client_key(a, HOPS, CF) == client_key(b, HOPS, CF) == "2001:db8:1:2::/64"
    assert client_key(other, HOPS, CF) != client_key(a, HOPS, CF)


@pytest.mark.parametrize("raw", ["0.0.0.0/0", "10.0.0.0/8", "127.0.0.0/8", "*", "162.158.0.1/15",
                                 "::/0", "fc00::/7", "1.0.0.0/7", "abc"])
def test_cloudflare_networks_reject_broad_private_or_malformed_values(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_networks(raw)
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_CLOUDFLARE_IPS": raw, "SIMULATOR_TRUSTED_PROXY_HOPS": "2"})


def test_cloudflare_networks_require_trusted_proxy_hops() -> None:
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_CLOUDFLARE_IPS": "162.158.0.0/15"})
    settings = Settings.from_env({"SIMULATOR_CLOUDFLARE_IPS": "162.158.0.0/15, 2400:cb00::/32",
                                  "SIMULATOR_TRUSTED_PROXY_HOPS": "2"})
    assert [str(n) for n in settings.cloudflare_networks] == ["162.158.0.0/15", "2400:cb00::/32"]
    assert Settings.from_env({}).cloudflare_networks == ()


# --------------------------------------------------------------------------- rate limiter

def test_rate_limiter_map_is_bounded_and_does_not_reset_existing_clients() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60, clock=lambda: now[0], max_keys=100)
    assert limiter.allow("victim")[0] and limiter.allow("victim")[0]
    for i in range(5_000):
        limiter.allow(f"key-{i}")
    assert len(limiter) <= 101  # 100 chaves de cliente + o balde comum
    assert not limiter.allow("victim")[0]  # o contador de quem já existia continua valendo
    # Chaves novas, com o mapa cheio, dividem o balde comum (e ele também tem limite).
    assert not limiter.allow("brand-new")[0]
    assert OVERFLOW_KEY in limiter._hits
    # Passada a janela, as chaves sem pedido recente são descartadas e voltam a ter balde próprio.
    now[0] = 120
    assert limiter.allow("brand-new")[0]
    assert len(limiter) <= 2


def _ok_app() -> Any:
    async def app(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})
    return app


def test_two_clients_have_independent_limits_and_cannot_change_their_identity() -> None:
    middleware = RateLimitMiddleware(_ok_app(), simulations=RateLimiter(2), reads=RateLimiter(2),
                                     trusted_proxy_hops=HOPS, cloudflare_networks=CF)
    client = TestClient(middleware)
    ana = {"x-forwarded-for": via_cf("198.51.100.7"), "cf-connecting-ip": "198.51.100.7"}
    assert [client.get("/api/v1/scenarios", headers=ana).status_code
            for _ in range(3)] == [200, 200, 429]
    # Outro cliente, pelo mesmo nó do Cloudflare: balde próprio.
    bruno = {"x-forwarded-for": via_cf("198.51.100.8"), "cf-connecting-ip": "198.51.100.8"}
    assert client.get("/api/v1/scenarios", headers=bruno).status_code == 200
    # A mesma Ana prefixando endereços no X-Forwarded-For continua limitada.
    forged = {**ana, "x-forwarded-for": via_cf("6.6.6.6, 198.51.100.7")}
    assert client.get("/api/v1/scenarios", headers=forged).status_code == 429
    # Quem manda o próprio CF-Connecting-IP sem passar pelo Cloudflare fica na chave da borda,
    # e trocar o valor do cabeçalho não muda essa chave.
    statuses = [client.get("/api/v1/scenarios", headers={
        "x-forwarded-for": f"6.6.6.6, 198.51.100.9, {RENDER_PROXY}",
        "cf-connecting-ip": f"6.6.6.{i}"}).status_code for i in range(3)]
    assert statuses == [200, 200, 429]
    # /health tem balde próprio: a espera do cold start não gasta o limite dos cenários.
    assert client.get("/health", headers=ana).status_code == 200


def test_proxy_shape_is_logged_once_per_shape_without_addresses(
        caplog: pytest.LogCaptureFixture) -> None:
    shapes = ProxyShapeLog(CF)
    with caplog.at_level(logging.INFO, logger="verity.evm_simulator"):
        for _ in range(3):
            shapes.observe(scope(xff=[via_cf("9.9.9.9")], cf=["9.9.9.9"]))
        shapes.observe(scope())
    lines = [r.getMessage() for r in caplog.records if "proxy_chain_shape" in r.getMessage()]
    assert lines == [
        "proxy_chain_shape xff_headers=1 xff_entries=3 last_kinds=public,cloudflare,private "
        "cf_headers=1",
        "proxy_chain_shape xff_headers=0 xff_entries=0 last_kinds=absent cf_headers=0",
    ]
    assert not any(ip in " ".join(lines) for ip in ("9.9.9.9", CF_EDGE, RENDER_PROXY))


# ---------------------------------------------------------------- simultâneos e fila

def test_in_flight_limit_answers_busy_in_json() -> None:
    release = asyncio.Event()
    started: list[int] = []

    async def slow(scope: Any, receive: Any, send: Any) -> None:
        started.append(1)
        await release.wait()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    middleware = InFlightLimitMiddleware(slow, limit=2)

    async def call() -> list[dict[str, Any]]:
        sent: list[dict[str, Any]] = []

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b""}

        await middleware(scope(), receive, send)
        return sent

    async def main() -> list[list[dict[str, Any]]]:
        tasks = [asyncio.create_task(call()) for _ in range(2)]
        while len(started) < 2:
            await asyncio.sleep(0)
        third = await call()  # acima do limite: responde na hora, sem esperar
        release.set()
        return [*(await asyncio.gather(*tasks)), third]

    first, second, third = asyncio.run(main())
    assert first[0]["status"] == second[0]["status"] == 200
    assert third[0]["status"] == 503 and third[1]["body"] == b'{"error":"SIMULATOR_BUSY"}'
    assert middleware.in_flight == 0


def test_settings_defaults_for_queue_and_concurrency() -> None:
    settings = Settings.from_env({})
    assert settings.max_waiting == 1
    assert settings.max_in_flight == 8 and settings.http_limit_concurrency == 16
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_MAX_WAITING": "9"})
    with pytest.raises(ConfigError):
        Settings.from_env({"SIMULATOR_MAX_IN_FLIGHT": "1"})


def test_queue_wait_is_bounded_and_full_queue_is_busy() -> None:
    async def main() -> tuple[str, str, int]:
        manager = types.SimpleNamespace(lock=asyncio.Lock())
        simulator = Simulator(manager, max_waiting=1, timeout_s=10,  # type: ignore[arg-type]
                              queue_timeout_s=0.2)
        await manager.lock.acquire()  # uma execução em andamento

        async def wait_turn() -> str:
            try:
                async with simulator.exclusive():
                    return "ran"
            except SimulationUnavailableError as exc:
                return exc.code

        waiting = asyncio.create_task(wait_turn())
        await asyncio.sleep(0.01)
        full = await wait_turn()  # a fila (1) já está ocupada: ocupado na hora
        timed_out = await waiting  # esperou o prazo da fila e desistiu sem executar
        return full, timed_out, simulator._waiting

    full, timed_out, waiting = asyncio.run(main())
    assert full == "SIMULATOR_BUSY"
    assert timed_out == "SIMULATOR_BUSY"
    assert waiting == 0


def test_lock_is_released_for_the_next_request_after_a_queue_timeout() -> None:
    async def main() -> str:
        manager = types.SimpleNamespace(lock=asyncio.Lock())
        simulator = Simulator(manager, max_waiting=1, timeout_s=10,  # type: ignore[arg-type]
                              queue_timeout_s=0.05)
        await manager.lock.acquire()
        with pytest.raises(SimulationUnavailableError):
            async with simulator.exclusive():
                pass
        manager.lock.release()
        async with simulator.exclusive():
            return "ran" if manager.lock.locked() else "not-locked"

    assert asyncio.run(main()) == "ran"
