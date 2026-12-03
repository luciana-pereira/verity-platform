"""Linha de comando da ingestão: configuração, códigos de saída e resumo, sem rede."""

from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from tests.regulatory_support import (
    SENTINEL_PERSON,
    bcb_document,
    bcb_row,
    cia_csv,
    cia_row,
    intermed_row,
    intermed_zip,
    make_cnpj,
)
from tests.support import FixedClock
from verity.trust.application.regulatory import IngestRegulatoryDataset, LookupRegulatory
from verity.trust.application.regulatory_model import FetchedDataset, RegulatoryError, RunStatus
from verity.trust.domain.regulatory import Dataset, IngestionError
from verity.trust.infrastructure.regulatory import cli
from verity.trust.infrastructure.regulatory.bcb import BcbParser
from verity.trust.infrastructure.regulatory.cvm import CvmParser
from verity.trust.infrastructure.regulatory.store import SqlRegulatoryStore

A = make_cnpj("112223330001")
SECRET = "senha-super-secreta-123"


class Scripted:
    def __init__(self, content: dict[Dataset, bytes | RegulatoryError]) -> None:
        self.content = content

    def fetch(self, dataset: Dataset) -> FetchedDataset:
        item = self.content[dataset]
        if isinstance(item, RegulatoryError):
            raise item
        return FetchedDataset(item, None, None)


def _pipeline(
    engine: Engine,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    content: dict[Dataset, bytes | RegulatoryError],
) -> cli.Pipeline:
    store = SqlRegulatoryStore(sessions, clock)
    ingest = IngestRegulatoryDataset(
        cli.RoutingFetcher(Scripted(content), Scripted(content)),
        cli.RoutingParser(CvmParser(), BcbParser()),
        store,
        clock,
    )
    return cli.Pipeline(engine, store, ingest)


def test_missing_or_invalid_database_url_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert cli.main(["--dataset", "all"]) == cli.EXIT_NOT_READY
    monkeypatch.setenv("DATABASE_URL", f"mysql://user:{SECRET}@host/db")
    assert cli.main(["--dataset", "all"]) == cli.EXIT_NOT_READY
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err


def test_an_unmigrated_database_is_reported_without_creating_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = f"sqlite:///{tmp_path / 'vazio.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    assert cli.main(["--dataset", "all"]) == cli.EXIT_NOT_READY
    assert "0006_regulatory_registry" in capsys.readouterr().err
    assert (
        create_engine(url).connect().exec_driver_sql("SELECT count(*) FROM sqlite_master").scalar()
        == 0
    )


def test_freshness_check_fails_without_data_and_passes_with_fresh_data(
    engine: Engine, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    store = SqlRegulatoryStore(sessions, clock)
    lookup = LookupRegulatory(store, clock, 3)
    assert len(cli.check_freshness(lookup)) == 3  # nada publicado ainda

    content: dict[Dataset, bytes | RegulatoryError] = {
        Dataset.CVM_INTERMED: intermed_zip([intermed_row(A)]),
        Dataset.CVM_CIA_ABERTA: cia_csv([cia_row(A)]),
        Dataset.BCB_PROCESSOS_AUTORIZACAO: bcb_document([bcb_row(A)]),
    }
    pipeline = _pipeline(engine, sessions, clock, content)
    cli.run_ingestion(pipeline.ingest, list(Dataset), "SCHEDULE", False)
    assert cli.check_freshness(lookup) == []
    clock.advance(4 * 24 * 3600)
    assert len(cli.check_freshness(lookup)) == 3  # ausência de execução bem-sucedida é detectada


def test_one_failing_source_does_not_stop_the_others_and_the_summary_has_no_names(
    engine: Engine,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    database_url: str,
) -> None:
    content: dict[Dataset, bytes | RegulatoryError] = {
        Dataset.CVM_INTERMED: RegulatoryError(IngestionError.SOURCE_UNAVAILABLE),
        Dataset.CVM_CIA_ABERTA: cia_csv([cia_row(A)]),
        Dataset.BCB_PROCESSOS_AUTORIZACAO: bcb_document(
            [bcb_row(A)], natural_persons=1, without_identifier=3
        ),
    }
    pipeline = _pipeline(engine, sessions, clock, content)
    monkeypatch.setattr(cli, "build", lambda url: pipeline)
    monkeypatch.setenv("DATABASE_URL", database_url)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    code = cli.main(["--dataset", "all", "--trigger", "SCHEDULE"])
    out = capsys.readouterr().out
    assert code == cli.EXIT_FAILED
    assert "cvm-intermed: FAILED" in out and "erro=SOURCE_UNAVAILABLE" in out
    assert "cvm-cia-aberta: PUBLISHED" in out and "bcb-processos-autorizacao: PUBLISHED" in out
    text = summary.read_text("utf-8")
    assert "| cvm-cia-aberta | PUBLISHED |" in text and "SOURCE_UNAVAILABLE" in text
    for forbidden in (A, SENTINEL_PERSON, "COMPANHIA BETA", "FINTECH GAMA"):
        assert forbidden not in out + text


def test_a_dataset_can_be_reprocessed_on_demand_with_force(
    engine: Engine,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    content: dict[Dataset, bytes | RegulatoryError] = {
        Dataset.CVM_CIA_ABERTA: cia_csv([cia_row(A)])
    }
    pipeline = _pipeline(engine, sessions, clock, content)
    monkeypatch.setattr(cli, "build", lambda url: pipeline)
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert cli.main(["--dataset", "cvm-cia-aberta"]) == cli.EXIT_OK
    again = cli.run_ingestion(pipeline.ingest, [Dataset.CVM_CIA_ABERTA], "MANUAL", False)
    assert again[0].status is RunStatus.UNCHANGED
    forced = cli.run_ingestion(pipeline.ingest, [Dataset.CVM_CIA_ABERTA], "MANUAL", True)
    assert forced[0].status is RunStatus.PUBLISHED and forced[0].inserted == 0
