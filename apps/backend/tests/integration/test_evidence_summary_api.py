"""API do resumo opcional por IA: desligado por padrão, falha isolada e nenhum vazamento.

O transporte HTTPS do adaptador é substituído por um falso: nenhuma chamada real ao Google.
"""

import logging
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.summary_support import (
    NOT_RECOGNIZED_INPUT,
    NOT_RECOGNIZED_OUTPUT,
    gemini_body,
    raw_output,
)
from tests.support import BACKEND_DIR, FixedClock
from verity.main import create_app
from verity.shared.config import Settings
from verity.trust.infrastructure import gemini_summary

SUMMARIES = "/api/v1/lina/evidence-summaries"
VERIFICATIONS = "/api/v1/verifications"
KEY = "synthetic-test-key-not-real-1111"
ENABLED = {"gemini_api_enabled": True, "gemini_api_key": KEY, "gemini_model": "model-x"}
ClientFactory = Callable[..., TestClient]


class Calls(list[tuple[str, str, bytes, dict[str, str], float]]):
    """Chamadas ao POST HTTPS falso e a resposta que ele devolve."""

    def __init__(self) -> None:
        super().__init__()
        self.state: dict[str, Any] = {"status": 200, "body": gemini_body(raw_output())}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Calls:
    """Substitui o POST HTTPS de produção; registra cada chamada."""
    recorded = Calls()

    def fake(self: object, host: str, path: str, body: bytes, headers: Mapping[str, str],
             timeout_s: float) -> tuple[int, bytes]:
        recorded.append((host, path, body, dict(headers), timeout_s))
        return recorded.state["status"], recorded.state["body"]

    monkeypatch.setattr(gemini_summary.PinnedHttpsPost, "__call__", fake)
    return recorded


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[ClientFactory]:
    url = f"sqlite:///{tmp_path / 'summary.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(**overrides: Any) -> TestClient:
        overrides.setdefault("rate_limit_verification_per_minute", 1000)
        settings = Settings(app_env="test", database_url=url, **overrides)
        return TestClient(create_app(settings, FixedClock()), raise_server_exceptions=False)

    yield factory


# ------------------------------------------------------------------- padrão e configuração

def test_the_integration_is_disabled_by_default(make_client: ClientFactory,
                                                calls: Calls) -> None:
    assert Settings(app_env="test").gemini_api_enabled is False
    response = make_client().post(SUMMARIES, json=NOT_RECOGNIZED_INPUT)
    assert response.status_code == 200
    assert response.json() == {"available": False, "outcome": "DISABLED",
                               "label": "GENERATED_BY_AI", "summary": None}
    assert response.headers["cache-control"] == "no-store"
    assert calls == []


def test_explicit_enabling_with_a_valid_configuration_returns_the_labelled_summary(
        make_client: ClientFactory, calls: Calls) -> None:
    response = make_client(**ENABLED).post(SUMMARIES, json=NOT_RECOGNIZED_INPUT)
    body = response.json()
    assert response.status_code == 200 and body["available"] is True
    assert body["outcome"] == "OK" and body["label"] == "GENERATED_BY_AI"
    assert body["summary"]["overview"] == NOT_RECOGNIZED_OUTPUT["overview"]
    assert len(calls) == 1


@pytest.mark.parametrize("overrides", [
    {"gemini_api_enabled": True},  # nada configurado
    {"gemini_api_enabled": True, "gemini_model": "model-x"},  # sem chave
    {"gemini_api_enabled": True, "gemini_api_key": KEY},  # sem modelo
    {"gemini_api_enabled": True, "gemini_api_key": KEY, "gemini_model": "models/../x"},
    {**ENABLED, "gemini_timeout_seconds": "5"},  # acima de 2 s
    {**ENABLED, "gemini_timeout_seconds": "abc"},
    {**ENABLED, "gemini_cache_ttl_seconds": "-1"},
])
def test_incomplete_or_invalid_configuration_never_blocks_the_application(
        make_client: ClientFactory, calls: Calls, overrides: dict[str, Any],
        capsys: pytest.CaptureFixture[str]) -> None:
    client = make_client(**overrides)
    assert client.get("/api/v1/health").status_code == 200
    response = client.post(SUMMARIES, json=NOT_RECOGNIZED_INPUT)
    assert response.status_code == 200
    assert response.json()["outcome"] == "MISCONFIGURED"
    assert calls == []
    # A aplicação registra o log em JSON no stderr: só os nomes das variáveis com problema.
    logs = capsys.readouterr().err
    assert "evidence_summary misconfigured" in logs
    assert KEY not in logs


def test_an_invalid_enabled_flag_leaves_the_integration_off() -> None:
    assert Settings(app_env="test", gemini_api_enabled="talvez").gemini_api_enabled is False
    assert Settings(app_env="test", gemini_api_enabled="true").gemini_api_enabled is True


# ------------------------------------------------------------------- falhas do provedor

@pytest.mark.parametrize(("status", "body", "outcome"), [
    (401, b"{}", "AUTH_FAILED"),
    (400, b'{"error":{"details":[{"reason":"API_KEY_INVALID"}]}}', "AUTH_FAILED"),
    (404, b"{}", "MODEL_UNAVAILABLE"),
    (429, b"{}", "QUOTA_EXCEEDED"),
    (503, b"{}", "PROVIDER_UNAVAILABLE"),
    (200, b"not json", "INVALID_RESPONSE"),
    (200, gemini_body(raw_output(status="RECOGNIZED")), "REJECTED_OUTPUT"),
])
def test_provider_failures_never_change_the_http_status_or_the_verification(
        make_client: ClientFactory, calls: Calls, status: int, body: bytes,
        outcome: str) -> None:
    calls.state.update(status=status, body=body)
    client = make_client(**ENABLED)
    before = client.post(VERIFICATIONS, json={"input_type": "DOMAIN", "value": "a.example"})
    response = client.post(SUMMARIES, json=NOT_RECOGNIZED_INPUT)
    after = client.post(VERIFICATIONS, json={"input_type": "DOMAIN", "value": "a.example"})
    assert response.status_code == 200
    assert response.json() == {"available": False, "outcome": outcome,
                               "label": "GENERATED_BY_AI", "summary": None}
    assert len(calls) == 1  # sem nova tentativa
    for key in ("state", "reason_codes", "next_safe_action"):
        assert before.json()[key] == after.json()[key]


def test_the_verification_endpoints_never_call_the_provider(make_client: ClientFactory,
                                                           calls: Calls) -> None:
    client = make_client(**ENABLED)
    client.post(VERIFICATIONS, json={"input_type": "DOMAIN", "value": "a.example"})
    client.post(f"{VERIFICATIONS}/message", json={"text": "Mensagem sintética sem link."})
    assert calls == []


# ------------------------------------------------------------------- allowlist na borda

@pytest.mark.parametrize("body", [
    {**NOT_RECOGNIZED_INPUT, "value": "https://banco.example"},
    {**NOT_RECOGNIZED_INPUT, "text": "mensagem do usuário"},
    {**NOT_RECOGNIZED_INPUT, "status": "OFFICIAL"},
    {**NOT_RECOGNIZED_INPUT, "reason_codes": ["https://banco.example"]},
    {**NOT_RECOGNIZED_INPUT, "reason_codes": ["NO_MATCH"] * 13},
    {**NOT_RECOGNIZED_INPUT, "reason_codes": ["X" * 41]},
    {**NOT_RECOGNIZED_INPUT, "signals": ["NOT_A_SIGNAL"]},
    {**NOT_RECOGNIZED_INPUT, "language": "en"},
    {"status": "NOT_RECOGNIZED"},
])
def test_inputs_outside_the_allowlist_are_rejected_without_calling_the_provider(
        make_client: ClientFactory, calls: Calls, body: dict[str, Any]) -> None:
    response = make_client(**ENABLED).post(SUMMARIES, json=body)
    assert response.status_code == 422
    assert "banco.example" not in response.text and "usuário" not in response.text
    assert calls == []


def test_an_oversized_body_is_refused(make_client: ClientFactory, calls: Calls) -> None:
    response = make_client(**ENABLED).post(
        SUMMARIES, content=b'{"status":"' + b"A" * 200_000 + b'"}',
        headers={"Content-Type": "application/json"})
    assert response.status_code in {413, 422}
    assert calls == []


def test_the_provider_receives_only_the_allowed_codes(make_client: ClientFactory,
                                                      calls: Calls) -> None:
    make_client(**ENABLED).post(SUMMARIES, json=NOT_RECOGNIZED_INPUT)
    _host, _path, body, _headers, timeout = calls[0]
    text = body.decode()
    assert '\\"reason_codes\\":[\\"NO_MATCH\\"]' in text
    for forbidden in ("a.example", "127.0.0.1", "testclient", "request_id", "X-Request-ID"):
        assert forbidden not in text
    assert timeout == 2.0


def test_the_endpoint_is_rate_limited_per_client(make_client: ClientFactory,
                                                 calls: Calls) -> None:
    client = make_client(rate_limit_verification_per_minute=2)
    statuses = [client.post(SUMMARIES, json=NOT_RECOGNIZED_INPUT).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]


# ------------------------------------------------------------------- logs

def test_logs_never_contain_the_key_the_payload_or_the_reply(
        make_client: ClientFactory, calls: Calls, caplog: pytest.LogCaptureFixture,
        capsys: pytest.CaptureFixture[str]) -> None:
    caplog.set_level(logging.DEBUG)
    client = make_client(**ENABLED)
    client.post(SUMMARIES, json=NOT_RECOGNIZED_INPUT)
    calls.state.update(status=401, body=b'{"error":"' + KEY.encode() + b'"}')
    client.post(SUMMARIES, json={**NOT_RECOGNIZED_INPUT, "signals": []})
    # O handler da aplicação escreve JSON no stderr; o caplog cobre o que propagar.
    text = caplog.text + capsys.readouterr().err
    assert "outcome=AUTH_FAILED" in text
    assert "outcome=OK" in text
    for secret in (KEY, NOT_RECOGNIZED_OUTPUT["overview"], '"reason_codes"', "LOOKALIKE_SUSPECTED"):
        assert secret not in text
