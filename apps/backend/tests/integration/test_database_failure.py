"""Banco indisponível: falha de dependência vira estado explícito, nunca sucesso presumido.

Cobre o cache frio (processo recém-iniciado). Com o registro já validado em cache, a resposta
continua vindo dele até o fim do cache; isso é exercitado com PostgreSQL real em
`scripts/smoke-image.sh`.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.db import create_db_engine, session_factory
from verity.trust.application.ports import StateStoreUnavailableError
from verity.trust.domain.model import Watermark
from verity.trust.infrastructure.sql_trust_state import SqlTrustStateStore

UNREACHABLE = "postgresql://verity:secret-pw@127.0.0.1:1/verity"  # porta fechada: recusa imediata


def _client(tmp_path: Path) -> TestClient:
    signer = DocumentSigner()
    settings = Settings(
        app_env="test", database_url=UNREACHABLE,
        trust_anchors_path=write_json(tmp_path / "anchors.json", anchors(signer)),
        registry_document_path=write_json(tmp_path / "registry.json",
                                          signer.sign(signer.payload())),
    )
    return TestClient(create_app(settings, FixedClock(NOW)), raise_server_exceptions=False)


def test_verification_with_the_database_down_and_a_cold_cache_is_never_recognized(
    tmp_path: Path,
) -> None:
    response = _client(tmp_path).post("/api/v1/verifications", json={
        "input_type": "URL_ORIGIN", "value": "https://glina.example"})
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "UNABLE_TO_CONFIRM"
    assert body["state"] != "RECOGNIZED"
    assert "secret-pw" not in response.text


def test_registry_endpoint_with_the_database_down_is_unavailable(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/api/v1/registry/current")
    assert response.status_code == 503
    assert response.json() == {"reason_codes": ["REGISTRY_UNAVAILABLE"]}
    assert "secret-pw" not in response.text


def test_the_state_store_reports_database_failures_without_leaking_them() -> None:
    engine = create_db_engine(UNREACHABLE)
    store = SqlTrustStateStore(session_factory(engine), FixedClock(NOW))
    try:
        with pytest.raises(StateStoreUnavailableError) as error:
            store.watermark("verity-demo", 1)
        with pytest.raises(StateStoreUnavailableError):
            store.advance(Watermark("verity-demo", 1, 1, "a" * 64))
        assert "secret-pw" not in str(error.value)
    finally:
        engine.dispose()
