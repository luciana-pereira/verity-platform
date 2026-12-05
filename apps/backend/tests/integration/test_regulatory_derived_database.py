"""Base derivada CVM/BCB sob ODbL 1.0 (D-ODBL-1): atribuição, exportação, integridade e
consistência do pacote público. Fixtures sintéticas; nenhuma chamada externa."""
import hashlib
import io
import json
import zipfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.integration.test_regulatory_api import LOOKUP, A, Env
from tests.regulatory_support import (
    SENTINEL_CPF,
    SENTINEL_EMAIL,
    SENTINEL_PERSON,
    formatted,
    intermed_row,
    intermed_zip,
    make_cnpj,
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
    assert [s["dataset"] for s in manifest["sources"]] == sorted(DATASET_PROVENANCE)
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



def _sha(env: Env) -> str:
    return hashlib.sha256(env.client.get(PACKAGE).content).hexdigest()


def test_two_consecutive_packages_are_identical_even_as_time_passes(env: Env,
                                                                    tmp_path: Path) -> None:
    env.load_all()
    first = _sha(env)
    env.clock.current += timedelta(hours=3)  # o relógio do pedido não entra no pacote
    second = _sha(env)
    assert first == second
    manifest = env.client.get(MANIFEST).json()
    assert manifest["package_sha256"] == first
    assert env.client.get(PACKAGE).headers["etag"] == f'"{first}"'
    published = max(s["published_at"] for s in manifest["sources"] if s["published_at"])
    assert manifest["version"]["generated_at"] == published
    generator = manifest["generator"]
    assert generator["commit"] == "unknown"  # ambiente de teste sem revisão
    assert generator["commit_source"] == "unavailable" and generator["tree_state"] == "not_verified"
    assert len(generator["code_sha256"]) == 64  # árvore identificada mesmo sem commit


def test_a_new_application_instance_rebuilds_the_same_bytes(env: Env, tmp_path: Path,
                                                            database_url: str,
                                                            sessions: sessionmaker[Session]
                                                            ) -> None:
    env.load_all()
    (tmp_path / "outra").mkdir()
    other = Env(tmp_path / "outra", database_url, sessions)  # sem cache compartilhado
    assert _sha(env) == _sha(other)


def test_absent_since_history_is_exported_consistently(env: Env) -> None:
    keep = [make_cnpj(f"5566677700{n:02d}") for n in range(1, 4)]
    gone = make_cnpj("556667770009")
    env.fetcher.content = {Dataset.CVM_INTERMED: intermed_zip(
        [intermed_row(c) for c in (*keep, gone)])}
    assert env.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL").status.value == "PUBLISHED"
    before = _sha(env)
    env.fetcher.content = {Dataset.CVM_INTERMED: intermed_zip([intermed_row(c) for c in keep])}
    assert env.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL").status.value == "PUBLISHED"
    manifest, records, _ = package(env)
    lines = [json.loads(line) for line in records.decode("utf-8").splitlines()]
    absent = [line for line in lines if line["absent_since"]]
    assert [line["cnpj_full"] for line in absent] == [gone]  # presente, marcado
    [source] = [s for s in manifest["sources"] if s["dataset"] == "cvm-intermed"]
    assert (source["records_in_package"], source["current_records_in_package"],
            source["published_record_count"]) == (4, 3, 3)
    assert source["license"] == "ODbL-1.0" and source["attribution"]  # proveniência mantida
    for line in absent:
        record = RegulatoryRecord(
            line["cnpj_root"], line["cnpj_full"], line["legal_name"], line["trade_name"],
            InstitutionType(line["institution_type"]), line["regulatory_category"],
            line["regulatory_status_raw"], line["secondary_status_raw"],
            Dataset(line["dataset"]), line["source_record_key"],
            date.fromisoformat(line["valid_from"]) if line["valid_from"] else None,
            date.fromisoformat(line["valid_until"]) if line["valid_until"] else None)
        assert record.content_hash() == line["content_hash"]
    after = _sha(env)
    assert after != before and _sha(env) == after  # nova versão, estável entre exportações


def test_package_downloads_and_verifications_have_separate_limits(env: Env) -> None:
    # Esgota o balde das verificações (30/min por padrão): o pacote continua acessível.
    for _ in range(30):
        assert env.client.post(LOOKUP, json={"cnpj": formatted(A)}).status_code == 200
    assert env.client.post(LOOKUP, json={"cnpj": formatted(A)}).status_code == 429
    assert env.client.get(PACKAGE).status_code == 200
    assert env.client.get(MANIFEST).status_code == 200


def test_the_package_bucket_has_its_own_limit_and_does_not_block_verifications(
        env: Env) -> None:
    codes = [env.client.get(PACKAGE).status_code for _ in range(21)]
    assert codes[:20] == [200] * 20 and codes[20] == 429  # padrão 20/min por cliente
    assert env.client.post(LOOKUP, json={"cnpj": formatted(A)}).status_code == 200


def test_lookup_response_names_source_and_derived_database_separately(env: Env) -> None:
    env.load_all()
    body = env.lookup(formatted(A))
    assert body["derived_database"]["manifest_url"] == MANIFEST
    assert body["derived_database"]["package_url"] == PACKAGE
    assert body["derived_database"]["license"] == "ODbL-1.0"
    assert all(m["provenance"]["publisher"] for m in body["matches"])  # fonte original mantida



def test_etl_changes_reach_the_package_through_the_real_store(env: Env) -> None:
    others = [make_cnpj(f"6677788800{n:02d}") for n in range(1, 4)]
    env.fetcher.content = {Dataset.CVM_INTERMED: intermed_zip([intermed_row(c) for c in others])}
    assert env.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL").status.value == "PUBLISHED"
    base = _sha(env)
    # Alteração de um registro (situação cadastral).
    env.fetcher.content = {Dataset.CVM_INTERMED: intermed_zip(
        [intermed_row(others[0], SIT="CANCELADA"), *[intermed_row(c) for c in others[1:]]])}
    assert env.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL").status.value == "PUBLISHED"
    altered = _sha(env)
    # Inclusão de um registro.
    extra = make_cnpj("667778880009")
    env.fetcher.content = {Dataset.CVM_INTERMED: intermed_zip(
        [intermed_row(others[0], SIT="CANCELADA"),
         *[intermed_row(c) for c in (*others[1:], extra)]])}
    assert env.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL").status.value == "PUBLISHED"
    added = _sha(env)
    assert len({base, altered, added}) == 3
    manifest, records, _ = package(env)
    assert manifest["records"]["count"] == 4
    assert hashlib.sha256(records).hexdigest() == manifest["records"]["sha256"]
