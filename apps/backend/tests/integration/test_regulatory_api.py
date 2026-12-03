"""API de consulta cadastral local por CNPJ: nunca confirma, acusa nem conclui sem dados."""

import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.regulatory_support import (
    bcb_document,
    bcb_row,
    cia_csv,
    cia_row,
    formatted,
    intermed_row,
    intermed_zip,
    make_cnpj,
)
from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.trust.application.regulatory import IngestRegulatoryDataset
from verity.trust.application.regulatory_model import FetchedDataset
from verity.trust.domain.regulatory import Dataset
from verity.trust.infrastructure.regulatory.bcb import BcbParser
from verity.trust.infrastructure.regulatory.cli import RoutingParser
from verity.trust.infrastructure.regulatory.cvm import CvmParser
from verity.trust.infrastructure.regulatory.store import SqlRegulatoryStore

SIGNER = DocumentSigner()
A = make_cnpj("112223330001")
B = make_cnpj("112223330002")
C = make_cnpj("445556660001")
LOOKUP = "/api/v1/regulatory/lookups"


class Fixed:
    def __init__(self) -> None:
        self.content: dict[Dataset, bytes] = {}

    def fetch(self, dataset: Dataset) -> FetchedDataset:
        return FetchedDataset(self.content[dataset], None, None)


class Env:
    def __init__(self, tmp_path: Path, database_url: str, sessions: sessionmaker[Session]) -> None:
        self.clock = FixedClock(NOW)
        write_json(tmp_path / "anchors.json", anchors(SIGNER))
        write_json(tmp_path / "registry.json", SIGNER.sign(SIGNER.payload()))
        settings = Settings(
            app_env="test",
            database_url=database_url,
            trust_anchors_path=tmp_path / "anchors.json",
            registry_document_path=tmp_path / "registry.json",
        )
        self.client = TestClient(create_app(settings, self.clock))
        self.fetcher = Fixed()
        self.ingest = IngestRegulatoryDataset(
            self.fetcher,
            RoutingParser(CvmParser(), BcbParser()),
            SqlRegulatoryStore(sessions, self.clock),
            self.clock,
        )

    def load_all(self) -> None:
        self.fetcher.content = {
            Dataset.CVM_INTERMED: intermed_zip([intermed_row(A), intermed_row(B, CD_CVM="2")]),
            Dataset.CVM_CIA_ABERTA: cia_csv([cia_row(A)]),
            Dataset.BCB_PROCESSOS_AUTORIZACAO: bcb_document([bcb_row(make_cnpj("778889990001"))]),
        }
        for dataset in Dataset:
            assert self.ingest.execute(dataset, trigger="MANUAL").status.value == "PUBLISHED"

    def lookup(self, cnpj: str) -> dict[str, Any]:
        response = self.client.post(LOOKUP, json={"cnpj": cnpj})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        body: dict[str, Any] = response.json()
        return body


@pytest.fixture
def env(tmp_path: Path, database_url: str, engine: Engine, sessions: sessionmaker[Session]) -> Env:
    return Env(tmp_path, database_url, sessions)


def _codes(body: dict[str, Any]) -> set[str]:
    return {finding["code"] for finding in body["findings"]}


def test_without_any_loaded_data_the_answer_is_partial_not_a_conclusion(env: Env) -> None:
    body = env.lookup(formatted(A))
    assert body["completeness"] == "PARTIAL" and body["matches"] == []
    assert _codes(body) == {"REGULATORY_DATA_UNAVAILABLE"}
    assert "NOT_FOUND_IN_REGULATORY_SOURCES" not in _codes(body)


def test_exact_match_returns_the_sources_status_and_reference_dates(env: Env) -> None:
    env.load_all()
    body = env.lookup(formatted(A))
    assert body["input_valid"] is True and body["completeness"] == "COMPLETE"
    assert {m["dataset"] for m in body["matches"]} == {"cvm-intermed", "cvm-cia-aberta"}
    assert {m["status_raw"] for m in body["matches"]} == {"EM FUNCIONAMENTO NORMAL", "ATIVO"}
    assert _codes(body) == {"REGULATORY_RECORD_FOUND"}
    assert [m["cnpj_full"] for m in body["same_root_matches"]] == [B]  # a filial B não se mistura
    assert {d["dataset"] for d in body["datasets"]} == {d.value for d in Dataset}
    assert "evidência complementar" in body["notice"] and "não aprovação" in body["notice"]


def test_same_root_only_is_partial_correspondence(env: Env) -> None:
    env.load_all()
    body = env.lookup(make_cnpj("112223330003"))
    assert _codes(body) == {"REGULATORY_ROOT_ONLY"} and body["matches"] == []
    assert {f["level"] for f in body["findings"]} == {"PARTIAL"}


def test_company_missing_from_the_bases_gets_the_neutral_explanation(env: Env) -> None:
    env.load_all()
    body = env.lookup(formatted(C))
    assert _codes(body) == {"NOT_FOUND_IN_REGULATORY_SOURCES"}
    finding = body["findings"][0]
    assert "não significa fraude" in finding["justification"]
    assert finding["level"] == "NONE" and finding["requires_review"] is False
    assert "fraud" not in str(body["matches"]).lower() and body["matches"] == []


def test_bcb_root_only_records_never_become_an_exact_match(env: Env) -> None:
    env.load_all()
    body = env.lookup(make_cnpj("778889990001"))
    assert body["matches"] == []  # a fonte não informa o CNPJ completo
    [match] = body["same_root_matches"]
    assert (match["cnpj_full"], match["institution_type"]) == (
        None,
        "PROCESSO_AUTORIZACAO_EM_ABERTO",
    )
    [finding] = body["findings"]
    assert (finding["code"], finding["level"]) == ("REGULATORY_ROOT_ONLY", "PARTIAL")
    assert "só a raiz do CNPJ" in finding["justification"]
    assert "não de autorização concedida" in finding["justification"]


def test_invalid_cnpj_is_reported_as_invalid_input_without_a_lookup(env: Env) -> None:
    env.load_all()
    for raw in ("11.222.333/0001-82", "", "abc", "1" * 14):
        body = env.lookup(raw)
        assert body["input_valid"] is False and body["findings"] == [] and body["matches"] == []


def test_stale_data_is_flagged_but_the_last_valid_version_is_still_served(env: Env) -> None:
    env.load_all()
    env.clock.advance(5 * 24 * 3600)
    body = env.lookup(formatted(A))
    assert {"REGULATORY_RECORD_FOUND", "REGULATORY_DATA_STALE"} <= _codes(body)
    assert all(d["stale"] for d in body["datasets"])


def test_status_endpoint_reports_the_age_of_each_dataset(env: Env) -> None:
    assert env.client.get("/api/v1/regulatory/status").json() == []
    env.load_all()
    env.clock.advance(2 * 24 * 3600)
    response = env.client.get("/api/v1/regulatory/status")
    assert response.headers["Cache-Control"] == "no-store"
    items = {item["dataset"]: item for item in response.json()}
    assert set(items) == {d.value for d in Dataset}
    assert all(item["age_days"] == 2 and not item["stale"] for item in items.values())


def test_request_validation_and_extra_fields(env: Env) -> None:
    assert env.client.post(LOOKUP, json={"cnpj": "x" * 33}).status_code == 422
    assert env.client.post(LOOKUP, json={"cnpj": A, "rdap_cnpj": A}).status_code == 422


def test_the_consulted_cnpj_is_never_logged(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    env.load_all()
    caplog.set_level(logging.DEBUG)
    env.lookup(formatted(C))
    env.lookup(formatted(A))
    assert A not in caplog.text and C not in caplog.text
    assert formatted(A) not in caplog.text and formatted(C) not in caplog.text
