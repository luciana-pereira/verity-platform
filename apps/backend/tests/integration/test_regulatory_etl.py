"""Ingestão regulatória ponta a ponta sobre o banco (SQLite e PostgreSQL), com fontes simuladas.

Nenhum teste acessa a CVM ou o BCB: o `ScriptedFetcher` entrega bytes sintéticos no layout real.
"""

import hashlib
import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from tests.regulatory_support import (
    CIA_COLUMNS,
    SENTINEL_CPF,
    SENTINEL_EMAIL,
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
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.trust.application.regulatory import IngestRegulatoryDataset, LookupRegulatory
from verity.trust.application.regulatory_model import (
    FetchedDataset,
    RegulatoryError,
    RunStatus,
    RunSummary,
)
from verity.trust.domain.cnpj import normalize_cnpj
from verity.trust.domain.regulatory import Dataset, IngestionError
from verity.trust.infrastructure.orm import (
    TrustRegDatasetRow,
    TrustRegEntityRow,
    TrustRegRunRow,
    TrustRegStagingRow,
)
from verity.trust.infrastructure.regulatory.bcb import BcbParser
from verity.trust.infrastructure.regulatory.cli import RoutingParser
from verity.trust.infrastructure.regulatory.cvm import CvmParser
from verity.trust.infrastructure.regulatory.store import SqlRegulatoryStore

A = make_cnpj("112223330001")
B = make_cnpj("112223330002")  # mesma raiz de A
C = make_cnpj("445556660001")
D = make_cnpj("778889990001")
SOURCE_DATE = datetime(2026, 11, 28, 4, 10, tzinfo=UTC)


class ScriptedFetcher:
    def __init__(self) -> None:
        self.content: dict[Dataset, bytes | RegulatoryError] = {}
        self.calls: list[Dataset] = []
        self.before_return: Any = None

    def fetch(self, dataset: Dataset) -> FetchedDataset:
        self.calls.append(dataset)
        if self.before_return is not None:
            self.before_return()
        item = self.content[dataset]
        if isinstance(item, RegulatoryError):
            raise item
        return FetchedDataset(item, SOURCE_DATE, SOURCE_DATE.date())


@dataclass
class World:
    sessions: sessionmaker[Session]
    clock: FixedClock
    store: SqlRegulatoryStore
    fetcher: ScriptedFetcher
    ingest: IngestRegulatoryDataset
    runs: list[RunSummary] = field(default_factory=list)

    def run(
        self,
        dataset: Dataset,
        content: bytes | RegulatoryError | None = None,
        *,
        force: bool = False,
    ) -> RunSummary:
        if content is not None:
            self.fetcher.content[dataset] = content
        summary = self.ingest.execute(dataset, trigger="MANUAL", force=force)
        self.runs.append(summary)
        self.clock.advance(60)
        return summary

    def entities(
        self, dataset: Dataset | None = None, *, current_only: bool = True
    ) -> list[TrustRegEntityRow]:
        with self.sessions() as session:
            query = select(TrustRegEntityRow)
            if dataset:
                query = query.where(TrustRegEntityRow.dataset == dataset.value)
            if current_only:
                query = query.where(TrustRegEntityRow.absent_since.is_(None))
            return list(session.scalars(query.order_by(TrustRegEntityRow.cnpj_full)))

    def pointer(self, dataset: Dataset) -> TrustRegDatasetRow:
        with self.sessions() as session:
            row = session.get(TrustRegDatasetRow, dataset.value)
            assert row is not None
            session.expunge(row)
            return row

    def run_row(self, run_id: str) -> TrustRegRunRow:
        with self.sessions() as session:
            row = session.get(TrustRegRunRow, run_id)
            assert row is not None
            session.expunge(row)
            return row

    def staging(self) -> int:
        with self.sessions() as session:
            return len(list(session.scalars(select(TrustRegStagingRow))))


@pytest.fixture
def world(sessions: sessionmaker[Session], clock: FixedClock) -> World:
    store = SqlRegulatoryStore(sessions, clock)
    fetcher = ScriptedFetcher()
    ingest = IngestRegulatoryDataset(fetcher, RoutingParser(CvmParser(), BcbParser()), store, clock)
    return World(sessions, clock, store, fetcher, ingest)


def two_intermed() -> bytes:
    return intermed_zip(
        [intermed_row(A), intermed_row(B, "CORRETORA ALFA FILIAL S.A.", CD_CVM="1002")]
    )


# --- publicação e registro da execução -----------------------------------------------------


def test_first_load_publishes_records_the_run_and_audits_it(world: World) -> None:
    content = two_intermed()
    run = world.run(Dataset.CVM_INTERMED, content)

    assert run.status is RunStatus.PUBLISHED
    assert (run.inserted, run.updated, run.removed, run.unchanged) == (2, 0, 0, 0)
    assert len(world.entities()) == 2 and world.staging() == 0

    row = world.run_row(run.run_id)
    assert (row.status, row.dataset, row.source, row.trigger) == (
        "PUBLISHED",
        "cvm-intermed",
        "CVM",
        "MANUAL",
    )
    assert row.file_sha256 == hashlib.sha256(content).hexdigest()
    assert (row.records_read, row.records_valid, row.rejected, row.inserted) == (2, 2, 0, 2)
    assert row.collected_at and row.finished_at and row.reference_date == "2026-11-28"
    assert row.error_code is None

    pointer = world.pointer(Dataset.CVM_INTERMED)
    assert (pointer.current_run_id, pointer.record_count) == (run.run_id, 2)
    assert pointer.lease_run_id is None and pointer.last_success_at == pointer.published_at

    with world.sessions.begin() as session:
        audit = SqlAuditLog(session, world.clock)
        actions = [(e.actor, e.action, e.target) for e in audit.entries()]
        assert (
            "system:regulatory-etl",
            "REGULATORY_INGESTION_PUBLISHED",
            "cvm-intermed",
        ) in actions
        assert audit.verify().valid


def test_cnpj_full_and_root_are_stored_separately_and_branches_stay_distinct(world: World) -> None:
    world.run(Dataset.CVM_INTERMED, two_intermed())
    rows = world.entities()
    assert {(r.cnpj_full, r.cnpj_root) for r in rows} == {(A, A[:8]), (B, B[:8])}
    assert len({r.cnpj_full for r in rows}) == 2 and len({r.cnpj_root for r in rows}) == 1
    first = rows[0]
    assert (first.source, first.institution_type) == ("CVM", "PARTICIPANTE_INTERMEDIARIO")
    assert first.regulatory_status_raw == "EM FUNCIONAMENTO NORMAL"  # situação original
    assert first.source_updated_at and first.ingested_at


def test_each_dataset_has_its_own_published_version(world: World) -> None:
    world.run(Dataset.CVM_INTERMED, two_intermed())
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A), cia_row(C, "OUTRA S.A.", CD_CVM="3")]))
    world.run(Dataset.BCB_PROCESSOS_AUTORIZACAO, bcb_document([bcb_row(D)]))
    assert {r.dataset for r in world.entities()} == {d.value for d in Dataset}
    # o mesmo CNPJ em duas fontes são dois registros: nada é inferido de uma fonte para a outra
    assert sorted(r.dataset for r in world.entities() if r.cnpj_full == A) == [
        "cvm-cia-aberta",
        "cvm-intermed",
    ]
    bcb = [r for r in world.entities() if r.dataset == "bcb-processos-autorizacao"]
    assert [(r.institution_type, r.regulatory_status_raw) for r in bcb] == [
        ("PROCESSO_AUTORIZACAO_EM_ABERTO", "Em Agenda")
    ]
    # o BCB só informa a raiz: o CNPJ completo fica nulo, nunca é completado
    assert [(r.cnpj_full, r.cnpj_root) for r in bcb] == [(None, D[:8])]


# --- idempotência e reprocessamento --------------------------------------------------------


def test_same_file_is_unchanged_and_force_reprocesses_without_changes(world: World) -> None:
    content = two_intermed()
    first = world.run(Dataset.CVM_INTERMED, content)
    before = world.pointer(Dataset.CVM_INTERMED)
    snapshot = [(r.cnpj_full, r.content_hash, r.ingested_at) for r in world.entities()]

    second = world.run(Dataset.CVM_INTERMED)
    assert second.status is RunStatus.UNCHANGED and second.unchanged == 2
    assert world.run_row(second.run_id).status == "UNCHANGED"
    assert [(r.cnpj_full, r.content_hash, r.ingested_at) for r in world.entities()] == snapshot
    after = world.pointer(Dataset.CVM_INTERMED)
    assert after.current_run_id == first.run_id  # a versão publicada não mudou
    assert after.last_success_at and after.last_success_at > (before.last_success_at or "")

    forced = world.run(Dataset.CVM_INTERMED, force=True)
    assert forced.status is RunStatus.PUBLISHED
    assert (forced.inserted, forced.updated, forced.removed, forced.unchanged) == (0, 0, 0, 2)
    assert len(world.entities()) == 2


def test_changes_removals_and_returns_are_tracked_without_deleting(world: World) -> None:
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A), cia_row(C, CD_CVM="3")]))

    changed = world.run(
        Dataset.CVM_CIA_ABERTA,
        cia_csv([cia_row(A, SIT="SUSPENSO(A) - DECISÃO ADM"), cia_row(D, "NOVA S.A.", CD_CVM="4")]),
    )
    assert (changed.inserted, changed.updated, changed.removed) == (1, 1, 1)
    current = {r.cnpj_full: r for r in world.entities()}
    assert set(current) == {A, D}
    assert current[A].regulatory_status_raw == "SUSPENSO(A) - DECISÃO ADM"
    everything = {r.cnpj_full: r for r in world.entities(current_only=False)}
    assert everything[C].absent_since is not None  # histórico preservado, fora das consultas

    back = world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(C, CD_CVM="3"), cia_row(A)]))
    assert back.updated == 2 and back.inserted == 0 and back.removed == 1  # D sumiu; A e C voltaram
    assert {r.cnpj_full for r in world.entities()} == {A, C}
    assert next(r for r in world.entities() if r.cnpj_full == C).absent_since is None


# --- falhas preservam a última carga válida ------------------------------------------------


def _intact(world: World, dataset: Dataset, before: TrustRegDatasetRow, count: int) -> None:
    after = world.pointer(dataset)
    assert (after.current_run_id, after.file_sha256, after.record_count) == (
        before.current_run_id,
        before.file_sha256,
        before.record_count,
    )
    assert after.last_success_at == before.last_success_at
    assert len(world.entities(dataset)) == count
    assert world.staging() == 0 and after.lease_run_id is None


def test_source_unavailable_keeps_the_last_valid_version(world: World) -> None:
    world.run(Dataset.CVM_INTERMED, two_intermed())
    before = world.pointer(Dataset.CVM_INTERMED)
    failed = world.run(Dataset.CVM_INTERMED, RegulatoryError(IngestionError.SOURCE_UNAVAILABLE))
    assert failed.status is RunStatus.FAILED and failed.error_code == "SOURCE_UNAVAILABLE"
    row = world.run_row(failed.run_id)
    assert (row.status, row.error_code, row.inserted) == ("FAILED", "SOURCE_UNAVAILABLE", 0)
    _intact(world, Dataset.CVM_INTERMED, before, 2)
    with world.sessions() as session:
        actions = [e.action for e in SqlAuditLog(session, world.clock).entries()]
    assert "REGULATORY_INGESTION_FAILED" in actions


def _bad_payloads() -> list[tuple[str, bytes, str]]:
    many_bad = [intermed_row(A)] + [
        {
            **intermed_row(make_cnpj(f"55566677{n:04d}")),
            "CNPJ": "11.111.111/1111-11",
            "CD_CVM": str(n),
        }
        for n in range(1, 4)
    ]
    return [
        ("corrupted", b"PK\x03\x04lixo", "CORRUPT_ARCHIVE"),
        ("not_a_zip", b"<html>", "CORRUPT_ARCHIVE"),
        (
            "utf8",
            intermed_zip([intermed_row(A, "ÁGUIA S.A.")], encoding="utf-8"),
            "UNEXPECTED_ENCODING",
        ),
        ("duplicates", intermed_zip([intermed_row(A), intermed_row(A)]), "DUPLICATE_KEYS"),
        ("empty", intermed_zip([]), "EMPTY_SOURCE"),
        ("rejections", intermed_zip(many_bad), "TOO_MANY_REJECTIONS"),
    ]


@pytest.mark.parametrize(
    ("payload", "code"),
    [pytest.param(payload, code, id=name) for name, payload, code in _bad_payloads()],
)
def test_invalid_data_never_replaces_the_last_valid_version(
    world: World, payload: bytes, code: str
) -> None:
    world.run(Dataset.CVM_INTERMED, two_intermed())
    before = world.pointer(Dataset.CVM_INTERMED)
    failed = world.run(Dataset.CVM_INTERMED, payload)
    assert failed.status is RunStatus.FAILED and failed.error_code == code
    _intact(world, Dataset.CVM_INTERMED, before, 2)


def test_header_change_is_refused_and_keeps_the_previous_data(world: World) -> None:
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A)]))
    before = world.pointer(Dataset.CVM_CIA_ABERTA)
    columns_without_sit = [c for c in CIA_COLUMNS if c != "SIT"]
    failed = world.run(Dataset.CVM_CIA_ABERTA, cia_csv([], columns=columns_without_sit))
    assert failed.error_code == "SCHEMA_CHANGED"
    _intact(world, Dataset.CVM_CIA_ABERTA, before, 1)


def test_a_suspicious_shrink_is_refused(world: World) -> None:
    rows = [cia_row(make_cnpj(f"55566677{n:04d}"), CD_CVM=str(n)) for n in range(1, 11)]
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv(rows))
    before = world.pointer(Dataset.CVM_CIA_ABERTA)
    failed = world.run(Dataset.CVM_CIA_ABERTA, cia_csv(rows[:5]))
    assert failed.error_code == "SUSPICIOUS_SHRINK"
    _intact(world, Dataset.CVM_CIA_ABERTA, before, 10)
    smaller_ok = world.run(Dataset.CVM_CIA_ABERTA, cia_csv(rows[:8]))
    assert smaller_ok.status is RunStatus.PUBLISHED and smaller_ok.removed == 2


def test_failure_inside_the_publication_transaction_rolls_everything_back(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A), cia_row(C, CD_CVM="3")]))
    before = world.pointer(Dataset.CVM_CIA_ABERTA)
    original = SqlAuditLog.append

    def boom(self: SqlAuditLog, **kwargs: str) -> Any:
        if kwargs["action"] == "REGULATORY_INGESTION_PUBLISHED":
            raise RuntimeError("falha simulada no meio da publicação")
        return original(self, **kwargs)

    monkeypatch.setattr(SqlAuditLog, "append", boom)
    failed = world.run(
        Dataset.CVM_CIA_ABERTA,
        cia_csv([cia_row(A, SIT="CANCELADA"), cia_row(D, "NOVA S.A.", CD_CVM="4")]),
    )
    assert failed.status is RunStatus.FAILED and failed.error_code == "PUBLISH_FAILED"
    _intact(world, Dataset.CVM_CIA_ABERTA, before, 2)
    current = {r.cnpj_full: r.regulatory_status_raw for r in world.entities()}
    assert current == {A: "ATIVO", C: "ATIVO"}  # nenhum insert, update ou remoção vazou

    monkeypatch.setattr(SqlAuditLog, "append", original)  # recuperação na execução seguinte
    recovered = world.run(Dataset.CVM_CIA_ABERTA)
    assert recovered.status is RunStatus.PUBLISHED and recovered.inserted == 1


# --- concorrência --------------------------------------------------------------------------


def test_a_second_run_while_the_lease_is_held_is_skipped(world: World) -> None:
    world.fetcher.content[Dataset.CVM_INTERMED] = two_intermed()
    assert world.store.acquire(Dataset.CVM_INTERMED, "outra-execucao", world.clock.now(), 1800)
    skipped = world.run(Dataset.CVM_INTERMED)
    assert skipped.status is RunStatus.SKIPPED_LOCKED
    assert world.fetcher.calls == [] and world.entities() == []
    with world.sessions() as session:
        assert list(session.scalars(select(TrustRegRunRow))) == []  # nem registro nem efeito

    world.store.release(Dataset.CVM_INTERMED, "outra-execucao")
    assert world.run(Dataset.CVM_INTERMED).status is RunStatus.PUBLISHED


def test_release_only_works_for_the_owner_and_an_expired_lease_can_be_taken(world: World) -> None:
    now = world.clock.now()
    assert world.store.acquire(Dataset.CVM_INTERMED, "dono", now, 60)
    world.store.release(Dataset.CVM_INTERMED, "intruso")  # não libera o de outro
    assert not world.store.acquire(Dataset.CVM_INTERMED, "outro", now, 60)
    world.clock.advance(61)
    assert world.store.acquire(Dataset.CVM_INTERMED, "outro", world.clock.now(), 60)


def test_two_executions_running_at_the_same_time_publish_only_once(world: World) -> None:
    world.fetcher.content[Dataset.CVM_INTERMED] = two_intermed()
    inside, release = threading.Event(), threading.Event()

    def block() -> None:
        inside.set()
        assert release.wait(30)

    world.fetcher.before_return = block
    results: list[RunSummary] = []
    thread = threading.Thread(
        target=lambda: results.append(
            world.ingest.execute(Dataset.CVM_INTERMED, trigger="SCHEDULE")
        )
    )
    thread.start()
    try:
        assert inside.wait(30)
        world.fetcher.before_return = None
        concurrent = world.ingest.execute(Dataset.CVM_INTERMED, trigger="MANUAL")
        assert concurrent.status is RunStatus.SKIPPED_LOCKED
    finally:
        release.set()
        thread.join(30)
    assert [r.status for r in results] == [RunStatus.PUBLISHED]
    assert len(world.entities()) == 2
    with world.sessions() as session:
        assert len(list(session.scalars(select(TrustRegRunRow)))) == 1


def test_an_abandoned_running_row_is_closed_by_the_next_execution(world: World) -> None:
    now = world.clock.now()
    abandoned = RunSummary(
        "abandonada-0001", Dataset.CVM_INTERMED, RunStatus.FAILED, "SCHEDULE", now
    )
    world.store.start_run(abandoned)  # fica RUNNING, como se o processo tivesse morrido
    world.run(Dataset.CVM_INTERMED, two_intermed())
    assert world.run_row("abandonada-0001").status == "FAILED"
    assert world.run_row("abandonada-0001").error_code == "ABANDONED"


# --- dados pessoais e logs -----------------------------------------------------------------


def test_no_personal_data_or_contact_is_stored_anywhere(world: World, engine: Engine) -> None:
    world.run(Dataset.CVM_INTERMED, intermed_zip([intermed_row(A)], with_resp=True))
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A)]))
    world.run(Dataset.BCB_PROCESSOS_AUTORIZACAO, bcb_document([bcb_row(D)], natural_persons=2))
    tables = [
        name
        for name in inspect(engine).get_table_names()
        if name.startswith(("trust_reg_", "shared_audit"))
    ]
    assert {
        "trust_reg_entities",
        "trust_reg_runs",
        "trust_reg_datasets",
        "shared_audit_log",
    } <= set(tables)
    with engine.connect() as connection:
        dump = " ".join(
            str(tuple(row))
            for name in tables
            for row in connection.execute(text(f"SELECT * FROM {name}"))
        )
    for forbidden in (
        SENTINEL_PERSON,
        SENTINEL_EMAIL,
        SENTINEL_CPF,
        "AUDITORIA SINTETICA",
        "RUA DOS TESTES",
        "30000000",
    ):
        assert forbidden not in dump, forbidden
    run = next(r for r in world.runs if r.dataset is Dataset.BCB_PROCESSOS_AUTORIZACAO)
    assert run.rejection_summary == {"NATURAL_PERSON": 2}
    assert run.status is RunStatus.PUBLISHED  # exclusão por política não é defeito de dado


def test_logs_never_contain_cnpj_names_or_personal_data(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    world.run(Dataset.CVM_INTERMED, two_intermed())
    world.run(Dataset.CVM_INTERMED, intermed_zip([], with_resp=False))  # falha com dados vazios
    world.run(Dataset.CVM_INTERMED, RegulatoryError(IngestionError.SOURCE_UNAVAILABLE))
    text_logged = caplog.text + " ".join(str(r.__dict__) for r in caplog.records)
    for forbidden in (A, B, "CORRETORA ALFA", SENTINEL_PERSON, SENTINEL_EMAIL, "RUA DOS TESTES"):
        assert forbidden not in text_logged, forbidden


# --- índices e consultas -------------------------------------------------------------------


def test_the_expected_indexes_exist(engine: Engine) -> None:
    indexes = {
        i["name"]: i["column_names"] for i in inspect(engine).get_indexes("trust_reg_entities")
    }
    assert indexes["ix_trust_reg_entities_cnpj_full"] == ["cnpj_full"]
    assert indexes["ix_trust_reg_entities_cnpj_root"] == ["cnpj_root"]
    assert indexes["ix_trust_reg_entities_source_status"] == ["source", "regulatory_status_raw"]
    runs = {i["name"] for i in inspect(engine).get_indexes("trust_reg_runs")}
    assert "ix_trust_reg_runs_dataset_started" in runs


def test_cnpj_lookups_use_the_indexes(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        pytest.skip("o plano de consulta é verificado no SQLite; no PostgreSQL só a existência")
    with engine.connect() as connection:

        def plan(where: str) -> str:
            rows = connection.execute(
                text(f"EXPLAIN QUERY PLAN SELECT * FROM trust_reg_entities WHERE {where}")
            )
            return " ".join(str(row[-1]) for row in rows)

        assert "ix_trust_reg_entities_cnpj_full" in plan("cnpj_full = '1' AND absent_since IS NULL")
        assert "ix_trust_reg_entities_cnpj_root" in plan("cnpj_root = '1' AND cnpj_full != '2'")
        assert "ix_trust_reg_entities_source_status" in plan(
            "source = 'CVM' AND regulatory_status_raw = 'ATIVO'"
        )


# --- consulta (aplicação) ------------------------------------------------------------------


def _lookup(world: World, days: int = 3) -> LookupRegulatory:
    return LookupRegulatory(world.store, world.clock, days)


def test_lookup_returns_exact_matches_and_other_establishments_of_the_same_root(
    world: World,
) -> None:
    world.run(Dataset.CVM_INTERMED, two_intermed())
    world.run(Dataset.CVM_CIA_ABERTA, cia_csv([cia_row(A)]))
    result = _lookup(world).execute(normalize_cnpj(A))
    assert result.available
    assert {m.dataset for m in result.exact} == {"cvm-intermed", "cvm-cia-aberta"}
    assert [m.cnpj_full for m in result.same_root] == [B]  # filial: correspondência só da raiz
    assert result.missing_datasets == ("bcb-processos-autorizacao",)

    world.run(Dataset.BCB_PROCESSOS_AUTORIZACAO, bcb_document([bcb_row(A, 7)]))
    with_bcb = _lookup(world).execute(normalize_cnpj(A))
    assert {m.dataset for m in with_bcb.exact} == {
        "cvm-intermed",
        "cvm-cia-aberta",
    }  # BCB não é exato
    assert {(m.dataset, m.cnpj_full) for m in with_bcb.same_root} == {
        ("cvm-intermed", B),
        ("bcb-processos-autorizacao", None),
    }
    assert with_bcb.missing_datasets == ()

    only_root = _lookup(world).execute(normalize_cnpj(make_cnpj("112223330003")))
    assert only_root.exact == () and len(only_root.same_root) >= 1

    unknown = _lookup(world).execute(normalize_cnpj(C))
    assert unknown.exact == () and unknown.same_root == ()


def test_lookup_without_any_published_data_is_unavailable(world: World) -> None:
    result = _lookup(world).execute(normalize_cnpj(A))
    assert not result.available and len(result.missing_datasets) == 3


def test_failed_updates_make_the_data_age_visible_without_hiding_it(world: World) -> None:
    world.run(Dataset.CVM_INTERMED, two_intermed())
    world.clock.advance(5 * 24 * 3600)
    world.run(Dataset.CVM_INTERMED, RegulatoryError(IngestionError.SOURCE_UNAVAILABLE))
    [item] = [i for i in _lookup(world).freshness() if i.dataset == "cvm-intermed"]
    assert item.stale and item.age_days == 5
    assert _lookup(world).execute(normalize_cnpj(A)).exact  # a última versão válida continua em uso
    ok = world.run(Dataset.CVM_INTERMED, two_intermed())  # mesmo arquivo: confirma a atualidade
    assert ok.status is RunStatus.UNCHANGED
    [fresh] = [i for i in _lookup(world).freshness() if i.dataset == "cvm-intermed"]
    assert not fresh.stale and fresh.age_days == 0
