"""Base derivada CVM/BCB sob ODbL 1.0 (D-ODBL-1): atribuição, exportação, integridade e
consistência do pacote público. Fixtures sintéticas; nenhuma chamada externa."""
import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.integration.test_regulatory_api import A, Env
from tests.regulatory_support import (
    SENTINEL_CPF,
    SENTINEL_EMAIL,
    SENTINEL_PERSON,
    formatted,
    intermed_row,
    intermed_zip,
)
from verity.trust.application.odbl_export import EXPORT_FIELDS
from verity.trust.domain.regulatory import (
    DATASET_PROVENANCE,
    ODBL_URL,
    Dataset,
    InstitutionType,
    RegulatoryRecord,
)

MANIFEST = "/api/v1/regulatory/derived-database"
PACKAGE = "/api/v1/regulatory/derived-database/package.zip"


@pytest.fixture
def env(tmp_path: Path, database_url: str, engine: Engine, sessions: sessionmaker[Session]) -> Env:
    return Env(tmp_path, database_url, sessions)


def package(env: Env) -> tuple[dict[str, Any], bytes, str]:
    response = env.client.get(PACKAGE)
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    assert "verity-odbl-cvm-bcb.zip" in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == ["NOTICE.txt", "manifest.json", "records.jsonl"]
        manifest = json.loads(archive.read("manifest.json"))
        return manifest, archive.read("records.jsonl"), archive.read("NOTICE.txt").decode()


def test_empty_base_still_publishes_license_and_provenance(env: Env) -> None:
    manifest = env.client.get(MANIFEST).json()
    assert manifest["license"]["id"] == "ODbL-1.0" and manifest["license"]["url"] == ODBL_URL
    assert "código-fonte da VERITY continua sob a licença do repositório" in \
        manifest["license"]["scope"]
    assert manifest["records"]["count"] == 0
    assert manifest["records"]["sha256"] == hashlib.sha256(b"").hexdigest()
    assert [s["dataset"] for s in manifest["sources"]] == list(DATASET_PROVENANCE)
    assert all(s["published_at"] is None for s in manifest["sources"])
    assert manifest["package_url"] == PACKAGE


def test_package_is_complete_consistent_and_attributed(env: Env) -> None:
    env.load_all()
    manifest, records, notice = package(env)
    lines = [json.loads(line) for line in records.decode("utf-8").splitlines()]
    # Integridade: contagem e hash do manifesto conferem com o arquivo de registros.
    assert manifest["records"]["count"] == len(lines) == 4
    assert manifest["records"]["sha256"] == hashlib.sha256(records).hexdigest()
    assert manifest["records"]["fields"] == list(EXPORT_FIELDS)
    assert all(list(line) == list(EXPORT_FIELDS) for line in lines)
    # Consistência: por conjunto, o pacote tem o que a versão publicada declara.
    for source in manifest["sources"]:
        assert source["records_in_package"] == source["published_record_count"]
        assert source["file_sha256"] and source["published_at"]
        assert source["license"] == "ODbL-1.0" and source["url"].startswith("https://")
        assert source["attribution"] in notice
    # Cada registro bate com o próprio content_hash (nenhum campo alterado na exportação).
    for line in lines:
        record = RegulatoryRecord(
            line["cnpj_root"], line["cnpj_full"], line["legal_name"], line["trade_name"],
            InstitutionType(line["institution_type"]), line["regulatory_category"],
            line["regulatory_status_raw"], line["secondary_status_raw"],
            Dataset(line["dataset"]), line["source_record_key"],
            date.fromisoformat(line["valid_from"]) if line["valid_from"] else None,
            date.fromisoformat(line["valid_until"]) if line["valid_until"] else None)
        assert record.content_hash() == line["content_hash"]
    assert manifest["transformations"] and manifest["method"]["code"]
    assert "Open Database License (ODbL) 1.0" in notice


def test_the_package_never_contains_personal_data_discarded_by_the_etl(env: Env) -> None:
    env.fetcher.content = {Dataset.CVM_INTERMED: intermed_zip([intermed_row(A)])}
    assert env.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL").status.value == \
        "PUBLISHED"
    _, records, _ = package(env)
    text = records.decode("utf-8")
    assert A in text
    for sentinel in (SENTINEL_PERSON, SENTINEL_EMAIL, SENTINEL_CPF):
        assert sentinel not in text


def test_lookups_carry_attribution_and_point_to_the_derived_database(env: Env) -> None:
    env.load_all()
    body = env.lookup(formatted(A))
    assert body["matches"]
    for match in body["matches"]:
        prov = match["provenance"]
        assert prov["license"] == "ODbL-1.0" and prov["license_url"] == ODBL_URL
        assert prov["url"] == DATASET_PROVENANCE[match["dataset"]]["url"]
    assert MANIFEST in body["notice"]


def test_same_base_and_time_give_identical_package_bytes(env: Env) -> None:
    env.load_all()
    first, second = env.client.get(PACKAGE).content, env.client.get(PACKAGE).content
    assert first == second


def test_database_failure_is_unavailable_without_details(env: Env) -> None:
    trust = env.client.app.state.trust  # type: ignore[attr-defined]

    class Broken:
        def execute(self) -> None:
            raise RuntimeError("detalhe interno")

    object.__setattr__(trust, "derived_database", Broken())
    for path in (MANIFEST, PACKAGE):
        response = env.client.get(path)
        assert response.status_code == 503 and "detalhe" not in response.text
