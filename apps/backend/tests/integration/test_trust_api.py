import json
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.db import AuditLogRow, MetricCounterRow, OutboxRow

SIGNER = DocumentSigner()


class Env:
    def __init__(self, tmp_path: Path, database_url: str) -> None:
        self.clock = FixedClock(NOW)
        self.anchors_path = write_json(tmp_path / "anchors.json", anchors(SIGNER))
        self.document_path = tmp_path / "registry.json"
        self.publish(SIGNER.sign(SIGNER.payload()))
        settings = Settings(app_env="test", database_url=database_url,
                            trust_anchors_path=self.anchors_path,
                            registry_document_path=self.document_path)
        self.client = TestClient(create_app(settings, self.clock))

    def publish(self, document: dict[str, Any]) -> None:
        write_json(self.document_path, document)

    def verify(self, input_type: str, value: str) -> dict[str, Any]:
        response = self.client.post("/api/v1/verifications",
                                    json={"input_type": input_type, "value": value})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        body: dict[str, Any] = response.json()
        return body


@pytest.fixture
def env(tmp_path: Path, database_url: str, engine: Engine) -> Env:
    return Env(tmp_path, database_url)


def test_recognized_exact_origin(env: Env) -> None:
    body = env.verify("URL_ORIGIN", "https://GLINA.example/login")
    assert body["state"] == "RECOGNIZED"
    assert body["reason_codes"] == ["EXACT_MATCH"]
    assert body["registry_version"] == {"trust_epoch": 1, "sequence": 1}
    assert body["checked_at"] == "2026-11-28T12:00:00Z"


@pytest.mark.parametrize(
    ("input_type", "value", "state", "reason"),
    [
        ("DOMAIN", "absent.example", "NOT_RECOGNIZED", "NO_MATCH"),
        ("EMAIL", "atendimento@glina.example", "NOT_RECOGNIZED", "CHANNEL_REVOKED"),
        ("URL_ORIGIN", "https://glina.example.evil.example", "NOT_RECOGNIZED", "NO_MATCH"),
        ("URL_ORIGIN", "http://glina.example", "UNABLE_TO_CONFIRM", "UNSUPPORTED_SCHEME"),
        # D-2B-7 revisada: carteira sem checksum EIP-55 é recusada com o motivo próprio.
        ("WALLET", "0x" + "ab" * 20, "UNABLE_TO_CONFIRM", "ADDRESS_CHECKSUM_INVALID"),
        ("MESSAGE_TEXT", "texto", "UNABLE_TO_CONFIRM", "INPUT_INVALID"),
        ("DOMAIN", "a" * 2049, "UNABLE_TO_CONFIRM", "INPUT_INVALID"),
        ("PHONE_TEST", "+55 11 99999-0000", "RECOGNIZED", "EXACT_MATCH"),
        ("DOMAIN", "bücher.example", "RECOGNIZED", "EXACT_MATCH"),
    ],
)
def test_states(env: Env, input_type: str, value: str, state: str, reason: str) -> None:
    body = env.verify(input_type, value)
    assert (body["state"], body["reason_codes"][0]) == (state, reason)


ANA = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"
OPERATOR = "0x90F79bf6EB2c4f870365E785982E1f101E93b906"


def _wallet(entry_id: str, address: str, chain_id: int, status: str = "ACTIVE") -> dict[str, Any]:
    from tests.trust_support import entry
    return {**entry(entry_id, "WALLET", address.lower(), status=status), "chain_id": chain_id}


@pytest.mark.parametrize(("value", "chain_id", "state", "reason"), [
    (ANA, 1, "RECOGNIZED", "EXACT_MATCH"),
    (ANA, 137, "NOT_RECOGNIZED", "NO_MATCH"),                 # rede incorreta
    (OPERATOR, 1, "NOT_RECOGNIZED", "CHANNEL_REVOKED"),
    (ANA, None, "UNABLE_TO_CONFIRM", "CHAIN_ID_REQUIRED"),    # rede ausente
    (ANA.lower(), 1, "UNABLE_TO_CONFIRM", "ADDRESS_CHECKSUM_INVALID"),
])
def test_wallet_verification_through_the_api(env: Env, value: str, chain_id: int | None,
                                             state: str, reason: str) -> None:
    entries = [*SIGNER.payload()["entries"], _wallet("w-ana", ANA, 1),
               _wallet("w-op", OPERATOR, 1, "REVOKED")]
    env.publish(SIGNER.sign(SIGNER.payload(entries=entries)))
    payload: dict[str, Any] = {"input_type": "WALLET", "value": value}
    if chain_id is not None:
        payload["chain_id"] = chain_id
    body = env.client.post("/api/v1/verifications", json=payload).json()
    assert (body["state"], body["reason_codes"]) == (state, [reason])
    if state != "RECOGNIZED":
        assert body["state"] != "RECOGNIZED"


def test_wallet_with_expired_registry_is_unable(env: Env) -> None:
    entries = [*SIGNER.payload()["entries"], _wallet("w-ana", ANA, 1)]
    env.publish(SIGNER.sign(SIGNER.payload(entries=entries)))
    env.clock.advance(24 * 3600)
    body = env.client.post("/api/v1/verifications",
                           json={"input_type": "WALLET", "value": ANA, "chain_id": 1}).json()
    _never_positive(body, "REGISTRY_EXPIRED")


def _never_positive(body: dict[str, Any], reason: str) -> None:
    assert body["state"] == "UNABLE_TO_CONFIRM"
    assert reason in body["reason_codes"]


def test_invalid_signature_never_recognizes(env: Env) -> None:
    document = SIGNER.sign(SIGNER.payload())
    document["payload"]["entries"].append(
        {**document["payload"]["entries"][0], "entry_id": "e-evil",
         "normalized_value": "https://evil.example"})
    env.publish(document)
    _never_positive(env.verify("URL_ORIGIN", "https://evil.example"), "SIGNATURE_INVALID")
    _never_positive(env.verify("URL_ORIGIN", "https://glina.example"), "SIGNATURE_INVALID")


def test_expired_document_never_recognizes(env: Env) -> None:
    env.clock.advance(24 * 3600)
    _never_positive(env.verify("URL_ORIGIN", "https://glina.example"), "REGISTRY_EXPIRED")


def test_unavailable_source_never_recognizes(env: Env) -> None:
    env.document_path.unlink()
    _never_positive(env.verify("URL_ORIGIN", "https://glina.example"), "REGISTRY_UNAVAILABLE")


def test_cache_expired_with_unavailable_source(env: Env) -> None:
    assert env.verify("URL_ORIGIN", "https://glina.example")["state"] == "RECOGNIZED"
    env.document_path.write_text("{not json", encoding="utf-8")
    env.clock.advance(301)
    body = env.verify("URL_ORIGIN", "https://glina.example")
    assert body["reason_codes"] == ["CACHE_EXPIRED", "SCHEMA_INVALID"]


def test_rollback_never_recognizes_and_is_audited(env: Env, sessions: sessionmaker[Session]
                                                  ) -> None:
    env.publish(SIGNER.sign(SIGNER.payload(sequence=2)))
    assert env.verify("DOMAIN", "bücher.example")["registry_version"]["sequence"] == 2
    env.publish(SIGNER.sign(SIGNER.payload(sequence=1)))
    env.clock.advance(301)
    _never_positive(env.verify("URL_ORIGIN", "https://glina.example"), "ROLLBACK_DETECTED")
    with sessions() as session:
        assert [row.action for row in session.query(AuditLogRow)] == [
            "REGISTRY_DOCUMENT_REJECTED"]
        assert [row.event_type for row in session.query(OutboxRow)] == ["RollbackDetected"]


def test_counters_store_state_and_primary_reason_only(env: Env,
                                                      sessions: sessionmaker[Session]) -> None:
    env.verify("URL_ORIGIN", "https://glina.example")
    env.verify("DOMAIN", "absent.example")
    env.verify("DOMAIN", "absent.example")
    with sessions() as session:
        # só o contador de estados: a latência tem métricas próprias (test_verification_latency.py)
        rows = {(r.label_key, r.count) for r in
                session.query(MetricCounterRow).filter_by(metric="verification_completed")}
    assert rows == {("reason_code=EXACT_MATCH,state=RECOGNIZED", 1),
                    ("reason_code=NO_MATCH,state=NOT_RECOGNIZED", 2)}


def test_identifier_is_not_logged(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    env.document_path.unlink()
    env.verify("EMAIL", "pessoa-sentinela@absent.example")
    assert "sentinela" not in caplog.text


def test_public_registry_and_anchors(env: Env) -> None:
    current = env.client.get("/api/v1/registry/current")
    assert current.status_code == 200
    assert current.json()["key_id"] == SIGNER.key_id
    assert current.json()["payload"]["sequence"] == 1
    trust = env.client.get("/api/v1/registry/trust-anchors")
    assert trust.status_code == 200
    assert trust.json()["keys"] == [SIGNER.anchor()]
    assert "private" not in json.dumps(trust.json()).lower()


def test_public_registry_unavailable_is_503(env: Env) -> None:
    env.document_path.unlink()
    env.anchors_path.unlink()
    assert env.client.get("/api/v1/registry/current").status_code == 503
    assert env.client.get("/api/v1/registry/trust-anchors").status_code == 503


def test_request_validation(env: Env) -> None:
    response = env.client.post("/api/v1/verifications",
                               json={"input_type": "DOMAIN", "value": "x", "extra": 1})
    assert response.status_code == 422
