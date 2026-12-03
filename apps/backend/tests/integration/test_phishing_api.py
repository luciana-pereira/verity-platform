"""Análise de phishing no fluxo de `POST /api/v1/verifications/message` (ADR-0023)."""
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, entry, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.db import AuditLogRow, MetricCounterRow, OutboxRow

SIGNER = DocumentSigner()
SENTINEL = "texto-sentinela-5b2e"
ENTRIES = [entry("e-site", "URL_ORIGIN", "https://glina.example", label="Portal")]


class Env:
    def __init__(self, tmp_path: Path, database_url: str) -> None:
        self.document_path = write_json(tmp_path / "registry.json",
                                        SIGNER.sign(SIGNER.payload(entries=ENTRIES)))
        settings = Settings(app_env="test", database_url=database_url,
                            trust_anchors_path=write_json(tmp_path / "a.json", anchors(SIGNER)),
                            registry_document_path=self.document_path)
        self.client = TestClient(create_app(settings, FixedClock(NOW)))

    def message(self, text: str) -> dict[str, Any]:
        response = self.client.post("/api/v1/verifications/message", json={"text": text})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        body: dict[str, Any] = response.json()
        return body


@pytest.fixture
def env(tmp_path: Path, database_url: str, engine: Engine) -> Env:
    return Env(tmp_path, database_url)


def test_existing_contract_is_kept_and_analysis_is_additive(env: Env) -> None:
    body = env.message("Veja https://glina.example")
    assert set(body) == {"items", "notices", "state", "checked_at", "next_safe_action",
                         "analysis"}
    assert body["state"] is None
    assert body["items"][0]["state"] == "RECOGNIZED"
    analysis = body["analysis"]
    assert analysis["heuristic"] is True
    assert analysis["correlation"] == "NO_INDICATORS"
    assert analysis["rules_version"].startswith("phishing-rules-")
    assert analysis["brands_version"].startswith("brands-")
    assert len(analysis["limitations"]) >= 4
    assert analysis["links"][0]["registry_state"] == "RECOGNIZED"


def test_suspicious_message_lists_signals_with_justification(env: Env) -> None:
    body = env.message("Urgente: sua conta será bloqueada. Informe sua senha em "
                       "https://itau-seguro.example/entrar ou em banco[.]example")
    analysis = body["analysis"]
    assert analysis["correlation"] == "CONVERGING_INDICATORS"
    assert {i["code"] for i in analysis["indicators"]} >= {"URGENCY_THREAT", "CREDENTIAL_REQUEST"}
    assert all(i["justification"] for i in analysis["indicators"])
    links = {link["host"]: link for link in analysis["links"]}
    assert "BRAND_IN_DOMAIN" in links["itau-seguro.example"]["signals"]
    assert links["itau-seguro.example"]["registry_state"] == "NOT_RECOGNIZED"
    assert links["banco.example"]["obfuscated"] is True
    assert links["banco.example"]["registry_state"] is None
    # Os estados continuam sendo os três do ADR-0009.
    assert {item["state"] for item in body["items"]} <= {"RECOGNIZED", "NOT_RECOGNIZED",
                                                         "UNABLE_TO_CONFIRM"}


def test_registry_unavailable_degrades_to_text_only_reading(env: Env) -> None:
    env.document_path.unlink()
    body = env.message("Urgente: acesse https://glina.example agora")
    assert body["items"][0]["state"] == "UNABLE_TO_CONFIRM"
    assert body["analysis"]["correlation"] == "REGISTRY_NOT_AVAILABLE"
    assert body["analysis"]["indicators"]


def test_message_without_url_still_gets_analysis(env: Env) -> None:
    body = env.message("Você ganhou um prêmio! Regularize sua dívida hoje.")
    assert body["items"] == [] and body["notices"] == ["NO_IDENTIFIER_FOUND"]
    assert body["state"] == "UNABLE_TO_CONFIRM"
    assert body["analysis"]["correlation"] == "INDICATORS_WITHOUT_LINK"


def test_oversized_message_has_no_analysis(env: Env) -> None:
    body = env.message("a" * 10_001)
    assert body["notices"] == ["INPUT_INVALID"]
    assert body["analysis"] is None


def test_payload_limit_is_still_enforced(env: Env) -> None:
    response = env.client.post("/api/v1/verifications/message", json={"text": "a" * 20_001})
    assert response.status_code == 422


def test_message_is_not_logged_nor_stored(env: Env, caplog: pytest.LogCaptureFixture,
                                          sessions: sessionmaker[Session]) -> None:
    caplog.set_level(logging.DEBUG)
    env.message(f"Urgente {SENTINEL}: informe a senha em https://itau-{SENTINEL}.example")
    assert SENTINEL not in caplog.text
    with sessions() as session:
        stored = [str(row.__dict__) for model in (AuditLogRow, MetricCounterRow, OutboxRow)
                  for row in session.scalars(select(model))]
    assert SENTINEL not in " ".join(stored)
