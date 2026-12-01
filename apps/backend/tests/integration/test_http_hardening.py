"""Rate limit, limite de corpo, erros genéricos e cabeçalhos de segurança (SC-13, SC-15, T-18)."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.support import BACKEND_DIR, FixedClock
from verity.main import create_app
from verity.shared.config import Settings

VERIFY = "/api/v1/verifications"
MESSAGE = "/api/v1/verifications/message"
BODY = {"input_type": "DOMAIN", "value": "glina.example"}
API_HEADERS = {
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-resource-policy": "same-origin",
    "cache-control": "no-store",
}

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[ClientFactory]:
    url = f"sqlite:///{tmp_path / 'hardening.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(clock: FixedClock | None = None, **overrides: Any) -> TestClient:
        settings = Settings(app_env=overrides.pop("app_env", "test"), database_url=url,
                            **overrides)
        return TestClient(create_app(settings, clock or FixedClock()),
                          raise_server_exceptions=False)

    yield factory


def _verify(client: TestClient, **headers: str) -> int:
    return int(client.post(VERIFY, json=BODY, headers=headers).status_code)


# --------------------------------------------------------------------------- rate limiting

def test_the_31st_verification_in_a_minute_gets_429(make_client: ClientFactory) -> None:
    client = make_client()
    assert [_verify(client) for _ in range(30)] == [200] * 30
    assert _verify(client) == 429


def test_both_public_routes_share_one_limit(make_client: ClientFactory) -> None:
    client = make_client()
    for _ in range(15):
        assert client.post(VERIFY, json=BODY).status_code == 200
        assert client.post(MESSAGE, json={"text": "oi"}).status_code == 200
    assert client.post(MESSAGE, json={"text": "oi"}).status_code == 429
    assert client.post(VERIFY, json=BODY).status_code == 429


def test_the_429_response_is_consistent_and_does_not_leak(make_client: ClientFactory) -> None:
    client = make_client(rate_limit_verification_per_minute=1)
    assert _verify(client) == 200
    response = client.post(VERIFY, json=BODY, headers={"X-Request-ID": "abcdef12-0001"})
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many requests."}
    assert 1 <= int(response.headers["retry-after"]) <= 60
    assert response.headers["x-request-id"] == "abcdef12-0001"
    for name, value in API_HEADERS.items():
        assert response.headers[name] == value


def test_the_limit_is_released_after_the_window(make_client: ClientFactory) -> None:
    clock = FixedClock()
    client = make_client(clock, rate_limit_verification_per_minute=2)
    assert [_verify(client), _verify(client), _verify(client)] == [200, 200, 429]
    clock.advance(61)
    assert _verify(client) == 200


def test_other_routes_are_not_limited(make_client: ClientFactory) -> None:
    client = make_client(rate_limit_verification_per_minute=1)
    assert _verify(client) == 200
    assert _verify(client) == 429
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/registry/current").status_code == 503  # sem registro: não é 429
    assert client.get(VERIFY).status_code == 405  # GET não conta


def test_a_forged_forwarded_header_cannot_evade_the_limit_without_a_trusted_proxy(
    make_client: ClientFactory,
) -> None:
    client = make_client(rate_limit_verification_per_minute=3)
    statuses = [_verify(client, **{"X-Forwarded-For": f"203.0.113.{n}"}) for n in range(5)]
    assert statuses == [200, 200, 200, 429, 429]


def test_with_a_trusted_proxy_clients_are_separated_and_the_left_side_is_not_trusted(
    make_client: ClientFactory,
) -> None:
    client = make_client(rate_limit_verification_per_minute=2, trusted_proxy_hops=1)
    one = "X-Forwarded-For"
    assert _verify(client, **{one: "9.9.9.9, 198.51.100.1"}) == 200
    # Esquerda forjada: continua sendo o mesmo cliente.
    assert _verify(client, **{one: "8.8.8.8, 198.51.100.1"}) == 200
    assert _verify(client, **{one: "7.7.7.7, 198.51.100.1"}) == 429
    assert _verify(client, **{one: "7.7.7.7, 198.51.100.2"}) == 200  # outro cliente real


def test_behind_the_render_edge_new_connections_and_forged_headers_do_not_evade_the_limit(
    make_client: ClientFactory,
) -> None:
    # D-HTTP-2: regressão da falha observada em produção. Cada conexão nova chegava por um
    # proxy interno diferente, e o último endereço de X-Forwarded-For mudava a cada requisição.
    # Sem saltos confiáveis: a identidade só pode vir do cabeçalho da borda.
    client = make_client(rate_limit_verification_per_minute=2, client_ip_header="cf-connecting-ip")
    statuses = []
    for n in range(4):
        statuses.append(_verify(client, **{
            "CF-Connecting-IP": "203.0.113.7",
            "X-Forwarded-For": f"198.51.100.{n}, 203.0.113.7, 172.71.195.{n}, 10.226.0.{n}",
        }))
    assert statuses == [200, 200, 429, 429]
    # Mesmo proxy interno e mesmo X-Forwarded-For forjado, outro cliente real: limite próprio.
    other = {"CF-Connecting-IP": "203.0.113.8",
             "X-Forwarded-For": "198.51.100.0, 203.0.113.7, 172.71.195.0, 10.226.0.0"}
    assert _verify(client, **other) == 200


def test_a_missing_edge_header_is_logged_once_without_addresses(
    make_client: ClientFactory, capsys: pytest.CaptureFixture[str],
) -> None:
    client = make_client(trusted_proxy_hops=3, client_ip_header="cf-connecting-ip")
    capsys.readouterr()
    for _ in range(3):
        _verify(client, **{"X-Forwarded-For": "203.0.113.9, 172.71.195.1, 10.226.0.1"})
    logged = capsys.readouterr().err
    assert logged.count("client IP header missing or invalid: header=cf-connecting-ip") == 1
    assert "203.0.113.9" not in logged


def test_the_limit_can_only_be_configured_within_bounds(make_client: ClientFactory) -> None:
    with pytest.raises(ValueError, match="rate_limit_verification_per_minute"):
        Settings(rate_limit_verification_per_minute=0)
    with pytest.raises(ValueError, match="trusted_proxy_hops"):
        Settings(trusted_proxy_hops=-1)
    with pytest.raises(ValueError, match="client_ip_header"):
        Settings(client_ip_header="x-forwarded-for")


def test_the_rate_limit_event_is_logged_without_the_client_address(
    make_client: ClientFactory, capsys: pytest.CaptureFixture[str],
) -> None:
    client = make_client(rate_limit_verification_per_minute=1, trusted_proxy_hops=1)
    _verify(client, **{"X-Forwarded-For": "198.51.100.77"})
    capsys.readouterr()
    assert _verify(client, **{"X-Forwarded-For": "198.51.100.77"}) == 429
    logged = capsys.readouterr().err  # os logs estruturados saem no stderr
    assert "rate limit exceeded: bucket=verification" in logged
    assert "198.51.100.77" not in logged


# --------------------------------------------------------------------------- tamanho do corpo

def test_a_declared_oversized_body_gets_413_before_processing(make_client: ClientFactory) -> None:
    client = make_client(max_request_body_bytes=1024)
    response = client.post(VERIFY, content=b"x" * 2048,
                           headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json() == {"detail": "Request body too large."}
    for name, value in API_HEADERS.items():
        assert response.headers[name] == value


def test_an_oversized_chunked_body_without_content_length_gets_413(
    make_client: ClientFactory,
) -> None:
    client = make_client(max_request_body_bytes=1024)

    def chunks() -> Iterator[bytes]:
        for _ in range(8):
            yield b"x" * 512

    response = client.post(VERIFY, content=chunks(),
                           headers={"content-type": "application/json"})
    assert response.status_code == 413


def test_a_body_inside_the_limit_is_processed_normally(make_client: ClientFactory) -> None:
    client = make_client(max_request_body_bytes=1024)
    assert client.post(VERIFY, json=BODY).status_code == 200


def test_chunked_bodies_inside_the_limit_reach_the_application(make_client: ClientFactory) -> None:
    client = make_client(max_request_body_bytes=1024)
    payload = json.dumps(BODY).encode()

    def chunks() -> Iterator[bytes]:
        yield payload[:10]
        yield payload[10:]

    response = client.post(VERIFY, content=chunks(), headers={"content-type": "application/json"})
    assert response.status_code == 200
    assert response.json()["state"] == "UNABLE_TO_CONFIRM"  # sem registro configurado


def test_the_default_limit_accepts_the_largest_legitimate_message(
    make_client: ClientFactory,
) -> None:
    """10 000 code points fora do plano básico, escapados em JSON, ainda cabem no limite."""
    client = make_client()
    body = json.dumps({"text": "\U0001F600" * 10_000}, ensure_ascii=True).encode()
    assert 100_000 < len(body) < 131_072
    response = client.post(MESSAGE, content=body, headers={"content-type": "application/json"})
    assert response.status_code == 200


def test_get_requests_are_not_subject_to_the_body_limit(make_client: ClientFactory) -> None:
    client = make_client(max_request_body_bytes=1024)
    assert client.get("/api/v1/health").status_code == 200


# --------------------------------------------------------------------------- erros genéricos

def test_an_unexpected_error_returns_a_generic_500_without_internals(
    make_client: ClientFactory, capsys: pytest.CaptureFixture[str],
) -> None:
    client = make_client()

    def boom() -> None:
        raise RuntimeError("sentinel-internal-detail-4242")

    client.app.add_api_route("/api/v1/_boom", boom)  # type: ignore[attr-defined]
    capsys.readouterr()
    response = client.get("/api/v1/_boom", headers={"X-Request-ID": "abcdef12-0002"})
    logged = capsys.readouterr().err
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
    assert "sentinel-internal-detail-4242" not in response.text
    assert "Traceback" not in response.text and "RuntimeError" not in response.text
    assert response.headers["x-request-id"] == "abcdef12-0002"
    for name, value in API_HEADERS.items():
        assert response.headers[name] == value
    # O log registra o tipo e o local, mas não a mensagem da exceção.
    assert "unhandled exception RuntimeError" in logged
    assert "sentinel-internal-detail-4242" not in logged


# --------------------------------------------------------------------------- cabeçalhos

def test_json_responses_carry_the_security_headers(make_client: ClientFactory) -> None:
    client = make_client()
    for response in (client.get("/api/v1/health"), client.get("/api/v1/nao-existe"),
                     client.post(VERIFY, json={"extra": 1})):
        for name, value in API_HEADERS.items():
            assert response.headers[name] == value, (response.status_code, name)
    assert client.post(VERIFY, json={"extra": 1}).status_code == 422


def test_cache_control_set_by_a_route_is_kept(make_client: ClientFactory) -> None:
    response = make_client().post(VERIFY, json=BODY)
    assert response.headers["cache-control"] == "no-store"
    assert response.headers.get_list("cache-control") == ["no-store"]  # sem duplicar


def test_hsts_only_in_the_published_environment(make_client: ClientFactory) -> None:
    assert "strict-transport-security" not in make_client().get("/api/v1/health").headers
    public = make_client(app_env="demo-public").get("/api/v1/health")
    assert public.headers["strict-transport-security"] == "max-age=31536000"
    assert public.headers["content-security-policy"] == API_HEADERS["content-security-policy"]


def test_the_interactive_docs_outside_the_api_keep_working(make_client: ClientFactory) -> None:
    response = make_client(app_env="local-dev").get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers  # a CSP restritiva é só da API
