import logging
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, entry, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.db import AuditLogRow, MetricCounterRow, OutboxRow

SIGNER = DocumentSigner()
SENTINEL = "texto-sentinela-7f3a"
ENTRIES = [
    entry("e-site", "URL_ORIGIN", "https://glina.example", label="Portal"),
    entry("e-mail", "EMAIL", "comunicados@glina.example", label="E-mail oficial"),
    entry("e-old", "EMAIL", "antigo@glina.example", status="REVOKED", label="E-mail antigo"),
    {**entry("c-1", "INSTITUTION_REFERENCE_CODE", "GLN202611", label="Atualização cadastral"),
     "bound_channels": ["e-site", "e-mail", "e-old"]},
    {**entry("c-2", "INSTITUTION_REFERENCE_CODE", "GLN202510", status="REVOKED",
             label="Comunicado antigo"), "bound_channels": ["e-site"]},
]


class Env:
    def __init__(self, tmp_path: Path, database_url: str) -> None:
        self.clock = FixedClock(NOW)
        self.document_path = write_json(
            tmp_path / "registry.json",
            SIGNER.sign(SIGNER.payload(entries=ENTRIES, code_prefixes=["GLN"])))
        settings = Settings(app_env="test", database_url=database_url,
                            trust_anchors_path=write_json(tmp_path / "a.json", anchors(SIGNER)),
                            registry_document_path=self.document_path)
        self.client = TestClient(create_app(settings, self.clock))

    def code(self, value: str) -> dict[str, Any]:
        response = self.client.post("/api/v1/verifications",
                                    json={"input_type": "INSTITUTION_REFERENCE_CODE",
                                          "value": value})
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        return body

    def message(self, text: str) -> dict[str, Any]:
        response = self.client.post("/api/v1/verifications/message", json={"text": text})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["content-type"].startswith("application/json")
        body: dict[str, Any] = response.json()
        return body


@pytest.fixture
def env(tmp_path: Path, database_url: str, engine: Engine) -> Env:
    return Env(tmp_path, database_url)


def test_ac_tr_12_recognized_code_shows_label_and_bound_channels(env: Env) -> None:
    body = env.code("gln-2026-11")
    assert (body["state"], body["reason_codes"]) == ("RECOGNIZED", ["EXACT_MATCH"])
    assert "não prova" in body["next_safe_action"]
    assert body["reference_code"] == {
        "display_label": "Atualização cadastral",
        "bound_channels": [
            {"channel_type": "URL_ORIGIN", "value": "https://glina.example",
             "display_label": "Portal", "state": "RECOGNIZED", "reason_code": "EXACT_MATCH"},
            {"channel_type": "EMAIL", "value": "comunicados@glina.example",
             "display_label": "E-mail oficial", "state": "RECOGNIZED",
             "reason_code": "EXACT_MATCH"},
            {"channel_type": "EMAIL", "value": "antigo@glina.example",
             "display_label": "E-mail antigo", "state": "NOT_RECOGNIZED",
             "reason_code": "CHANNEL_REVOKED"},
        ],
    }


@pytest.mark.parametrize(
    ("value", "state", "reason"),
    [("GLN202510", "NOT_RECOGNIZED", "CHANNEL_REVOKED"),
     ("GLN999999", "NOT_RECOGNIZED", "NO_MATCH"),
     ("XYZ202611", "NOT_RECOGNIZED", "NO_MATCH"),
     ("GL-N1", "UNABLE_TO_CONFIRM", "INPUT_INVALID"),
     ("GLN_2026", "UNABLE_TO_CONFIRM", "INPUT_INVALID")],
)
def test_ac_tr_12_other_code_outcomes(env: Env, value: str, state: str, reason: str) -> None:
    body = env.code(value)
    assert (body["state"], body["reason_codes"], body["reference_code"]) == (state, [reason], None)


def test_ac_tr_10_message_has_one_result_per_identifier(env: Env) -> None:
    text = f"{SENTINEL} Ref GLN202611 em https://glina.example e https://glіna.example"
    body = env.message(text)
    assert body["state"] is None
    assert body["notices"] == []
    assert [(i["input_type"], i["state"]) for i in body["items"]] == [
        ("INSTITUTION_REFERENCE_CODE", "RECOGNIZED"), ("URL_ORIGIN", "RECOGNIZED"),
        ("URL_ORIGIN", "NOT_RECOGNIZED")]
    code = body["items"][0]
    assert code["reason_codes"] == ["EXACT_MATCH", "CODE_CHANNEL_MISMATCH"]
    assert text[code["start"]:code["end"]] == "GLN202611"
    lookalike = body["items"][2]
    assert lookalike["reason_codes"] == ["NO_MATCH", "LOOKALIKE_SUSPECTED", "MIXED_SCRIPT"]


def test_ac_tr_11_message_without_identifier(env: Env) -> None:
    body = env.message(f"{SENTINEL}: responda este SMS. hxxp://glina[.]example")
    assert (body["items"], body["state"], body["notices"]) == (
        [], "UNABLE_TO_CONFIRM", ["NO_IDENTIFIER_FOUND"])
    lowered = body["next_safe_action"].lower()
    assert "independente" in lowered and "fraude" not in lowered and "golpe" not in lowered


def test_wallet_in_message_needs_checksum_and_network(env: Env) -> None:
    # D-2B-7 revisada: a mensagem não diz a rede; carteira nunca é reconhecida por ela.
    checksummed = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"
    body = env.message("Envie para 0x" + "ab" * 20 + " ou " + checksummed)
    assert [(i["input_type"], i["state"], i["reason_codes"]) for i in body["items"]] == [
        ("WALLET", "UNABLE_TO_CONFIRM", ["ADDRESS_CHECKSUM_INVALID"]),
        ("WALLET", "UNABLE_TO_CONFIRM", ["CHAIN_ID_REQUIRED"])]


def test_message_limits(env: Env) -> None:
    assert env.message("x" * 10_001)["notices"] == ["INPUT_INVALID"]
    hosts = " ".join(f"https://h{n}.example" for n in range(21))
    body = env.message(hosts)
    assert len(body["items"]) == 20 and body["notices"] == ["IDENTIFIERS_TRUNCATED"]
    oversized = env.client.post("/api/v1/verifications/message", json={"text": "x" * 20_001})
    assert oversized.status_code == 422


def test_inconclusive_registry_never_recognizes_message_items(env: Env) -> None:
    env.document_path.unlink()
    body = env.message("https://glina.example comunicados@glina.example GLN202611")
    assert {i["state"] for i in body["items"]} == {"UNABLE_TO_CONFIRM"}
    assert env.code("GLN202611")["state"] == "UNABLE_TO_CONFIRM"


def test_message_text_is_not_logged_persisted_or_emitted(
    env: Env, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    env.message(f"{SENTINEL} https://glina.example contato-{SENTINEL}@outro.example")
    env.message("y" * 10_001 + SENTINEL)
    assert SENTINEL not in caplog.text
    with sessions() as session:
        stored = [str(vars(row)) for model in (AuditLogRow, OutboxRow, MetricCounterRow)
                  for row in session.query(model)]
    assert not any(SENTINEL in text for text in stored)
    assert stored  # contadores existem, sem o texto


INVALID_BODIES: list[tuple[str, Any]] = [
    ("/api/v1/verifications/message", {"text": SENTINEL * 2_000}),  # > 20 000 caracteres
    ("/api/v1/verifications/message", {"text": [SENTINEL]}),  # tipo errado
    ("/api/v1/verifications/message", {"text": "ok", SENTINEL: SENTINEL}),  # chave extra
    ("/api/v1/verifications/message", {"texto": SENTINEL}),  # campo ausente
    ("/api/v1/verifications", {"input_type": "DOMAIN", "value": SENTINEL * 500}),
    ("/api/v1/verifications", {"input_type": SENTINEL * 3, "value": "x"}),
]


@pytest.mark.parametrize(("path", "body"), INVALID_BODIES)
def test_validation_errors_never_echo_submitted_content(
    env: Env, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture,
    path: str, body: Any,
) -> None:
    caplog.set_level(logging.DEBUG)
    response = env.client.post(path, json=body)
    assert response.status_code == 422
    assert SENTINEL not in response.text
    detail = response.json()["detail"]
    assert detail and all(set(item) == {"type", "loc", "msg"} for item in detail)
    assert response.headers["Cache-Control"] == "no-store"
    assert SENTINEL not in caplog.text
    with sessions() as session:
        stored = [str(vars(row)) for model in (AuditLogRow, OutboxRow, MetricCounterRow)
                  for row in session.query(model)]
    assert not any(SENTINEL in text for text in stored)


def test_invalid_json_body_is_not_echoed(env: Env) -> None:
    response = env.client.post("/api/v1/verifications/message",
                               content=f'{{"text": "{SENTINEL}', headers={
                                   "content-type": "application/json"})
    assert response.status_code == 422
    assert SENTINEL not in response.text


def test_validation_error_keeps_type_and_field_location(env: Env) -> None:
    response = env.client.post("/api/v1/verifications/message", json={"text": "x" * 20_001})
    assert response.json()["detail"] == [
        {"type": "string_too_long", "loc": ["body", "text"], "msg": "Invalid request."}]
    extra = env.client.post("/api/v1/verifications/message",
                            json={"text": "ok", "chave-com-hifen": 1})
    assert extra.json()["detail"][0]["loc"] == ["body", "<redacted>"]


def test_message_endpoint_time_on_adversarial_text(env: Env) -> None:
    # NF2B-02: tempo medido no ambiente de teste, não garantia universal.
    text = ("https://a.example a@b.example +5511999990000 GLN202611 www.c.example " * 200)[:10_000]
    started = time.perf_counter()
    env.message(text)
    elapsed = time.perf_counter() - started
    print(f"\nmessage endpoint, 10000 chars, 20 identifiers: {elapsed * 1000:.1f} ms")
    assert elapsed < 2.0
