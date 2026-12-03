"""Latência e falhas internas do motor de verificação: contadores agregados, sem identificador."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.db import MetricCounterRow
from verity.shared.infrastructure.metrics_store import latency_counts

SIGNER = DocumentSigner()


@pytest.fixture
def client(tmp_path: Path, database_url: str, engine: Engine) -> TestClient:
    write_json(tmp_path / "anchors.json", anchors(SIGNER))
    write_json(tmp_path / "registry.json", SIGNER.sign(SIGNER.payload()))
    settings = Settings(app_env="test", database_url=database_url,
                        trust_anchors_path=tmp_path / "anchors.json",
                        registry_document_path=tmp_path / "registry.json")
    return TestClient(create_app(settings, FixedClock(NOW)))


def _rows(sessions: sessionmaker[Session], metric: str) -> list[MetricCounterRow]:
    with sessions() as session:
        query = select(MetricCounterRow).where(MetricCounterRow.metric == metric)
        return list(session.scalars(query))


def test_each_verification_records_one_latency_sample_by_input_type(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    for _ in range(3):
        response = client.post("/api/v1/verifications",
                               json={"input_type": "DOMAIN", "value": "glina.example"})
        assert response.status_code == 200
    client.post("/api/v1/verifications", json={"input_type": "EMAIL", "value": "a@glina.example"})
    with sessions() as session:
        assert sum(latency_counts(session, "DOMAIN").values()) == 3
        assert sum(latency_counts(session, "EMAIL").values()) == 1
        assert sum(latency_counts(session).values()) == 4


def test_message_verification_records_latency_as_message_text(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    client.post("/api/v1/verifications/message", json={"text": "veja https://glina.example"})
    with sessions() as session:
        assert sum(latency_counts(session, "MESSAGE_TEXT").values()) == 1


def test_unknown_input_type_is_aggregated_and_never_stored_verbatim(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    client.post("/api/v1/verifications", json={"input_type": "segredo-do-usuario", "value": "x"})
    rows = _rows(sessions, "verification_latency")
    assert [row.label_key for row in rows if "UNKNOWN" in row.label_key]
    assert not [row for row in rows if "segredo" in row.label_key.lower()]


def test_metrics_never_contain_the_consulted_value(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    client.post("/api/v1/verifications", json={"input_type": "DOMAIN", "value": "glina.example"})
    client.post("/api/v1/verifications/message", json={"text": "contato atendimento@glina.example"})
    with sessions() as session:
        keys = [row.label_key for row in session.scalars(select(MetricCounterRow))]
    assert keys
    assert not [key for key in keys if "glina" in key.lower() or "@" in key]


def test_internal_failure_is_counted_and_never_confirms(
    client: TestClient, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_: Any, **__: Any) -> None:
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(client.app.state.trust.verify, "_verify", boom)  # type: ignore[attr-defined]
    body = client.post("/api/v1/verifications",
                       json={"input_type": "DOMAIN", "value": "glina.example"}).json()
    assert body["state"] == "UNABLE_TO_CONFIRM"
    errors = _rows(sessions, "verification_internal_error")
    assert [(row.label_key, row.count) for row in errors] == [("input_type=DOMAIN", 1)]
    with sessions() as session:  # a amostra de latência também é registrada
        assert sum(latency_counts(session, "DOMAIN").values()) == 1
