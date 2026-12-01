"""O modelo de `deploy/registry` gera um registro que o backend aceita.

O script de renovação (`scripts/renew-registry.sh`) monta o payload a partir deste modelo e o
assina no Offline Signer. Aqui a assinatura é feita com chave efêmera; o que se prova é que o
formato das entradas, a janela e os canais vinculados passam por toda a validação do backend.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import BACKEND_DIR, FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, ts, write_json
from verity.main import create_app
from verity.shared.config import Settings

TEMPLATE = BACKEND_DIR.parents[1] / "deploy" / "registry" / "registry-template.json"


@pytest.fixture
def client(tmp_path: Path, database_url: str, engine: Engine) -> TestClient:
    template: dict[str, Any] = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    window = {"not_before": ts(NOW), "expires_at": ts(NOW + timedelta(hours=24))}
    signer = DocumentSigner(epoch=template["trust_epoch"])
    payload = signer.payload(
        entries=[{**entry, **window} for entry in template["entries"]],
        code_prefixes=template["code_prefixes"], registry_id=template["registry_id"])
    settings = Settings(
        app_env="test", database_url=database_url,
        trust_anchors_path=write_json(tmp_path / "anchors.json", anchors(signer)),
        registry_document_path=write_json(tmp_path / "registry.json", signer.sign(payload)))
    return TestClient(create_app(settings, FixedClock(NOW)))


def verify(client: TestClient, input_type: str, value: str) -> dict[str, Any]:
    response = client.post("/api/v1/verifications", json={"input_type": input_type, "value": value})
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def test_the_template_registry_is_accepted_and_serves_the_demo_cases(client: TestClient) -> None:
    assert client.get("/api/v1/registry/current").status_code == 200
    assert verify(client, "URL_ORIGIN", "https://glina.example")["state"] == "RECOGNIZED"
    assert verify(client, "DOMAIN", "glina.example")["state"] == "RECOGNIZED"
    assert verify(client, "EMAIL", "atendimento@glina.example")["state"] == "RECOGNIZED"
    assert verify(client, "PHONE_TEST", "+5511999990000")["state"] == "RECOGNIZED"
    revoked = verify(client, "EMAIL", "antigo@glina.example")
    assert revoked["state"] == "NOT_RECOGNIZED" and revoked["reason_codes"] == ["CHANNEL_REVOKED"]
    lookalike = verify(client, "URL_ORIGIN", "https://g1ina.example")
    assert lookalike["state"] == "NOT_RECOGNIZED"
    assert "LOOKALIKE_SUSPECTED" in lookalike["reason_codes"]


def test_the_reference_code_lists_its_three_bound_channels(client: TestClient) -> None:
    code = verify(client, "INSTITUTION_REFERENCE_CODE", "GLN202611")
    assert code["state"] == "RECOGNIZED"
    channels = {c["value"]: c["state"] for c in code["reference_code"]["bound_channels"]}
    assert channels == {"https://glina.example": "RECOGNIZED",
                        "atendimento@glina.example": "RECOGNIZED",
                        "antigo@glina.example": "NOT_RECOGNIZED"}


def test_the_template_has_only_synthetic_data_and_no_secrets() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "PRIVATE KEY" not in text and "signature" not in text
    template = json.loads(text)
    assert {e["status"] for e in template["entries"]} == {"ACTIVE", "REVOKED"}
    assert all(e["normalized_value"].endswith((".example", "0000", "202611"))
               for e in template["entries"])  # só dados sintéticos
