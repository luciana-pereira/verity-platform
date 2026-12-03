"""Compatibilidade com PostgreSQL real (ADR-0018).

Exige `VERITY_TEST_POSTGRES_URL` (ver tests/conftest.py); sem ela, estes testes são ignorados.
O restante da suíte de persistência roda nos dois bancos pela fixture `database_url`.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.support import BACKEND_DIR, SRC_DIR, TRUST_CORE_SRC, FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, write_json
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import MIGRATION_LOCK_KEY, create_db_engine, session_factory

pytestmark = pytest.mark.postgres

APPEND_ONLY_TRIGGERS = {
    f"{table}_no_{op}"
    for table in ("shared_audit_log", "shared_audit_checkpoints", "ir_incident_events")
    for op in ("update", "delete", "truncate")
} | {"ir_incidents_closed_is_terminal"}  # trigger de estado terminal (migration 0004)
FUNCTIONS = {"shared_reject_modification", "ir_reject_closed_incident_update"}
EXPECTED_TABLES = {
    "shared_audit_log", "shared_audit_checkpoints", "shared_outbox", "shared_processed_events",
    "shared_metric_counters", "trust_watermarks", "trust_active_incidents", "ir_incidents",
    "ir_incident_events", "alembic_version",
    "trust_reg_datasets", "trust_reg_runs", "trust_reg_entities", "trust_reg_staging",
}


def _config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    return config


def _scalars(engine: Engine, sql: str) -> set[str]:
    with engine.connect() as connection:
        return {row[0] for row in connection.execute(text(sql))}


def _triggers(engine: Engine) -> set[str]:
    return _scalars(engine, "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")


def _functions(engine: Engine) -> set[str]:
    names = ', '.join(f"'{name}'" for name in sorted(FUNCTIONS))
    return _scalars(engine, f"SELECT proname FROM pg_proc WHERE proname IN ({names})")


def test_migrations_build_the_expected_schema_on_an_empty_database(
    postgres_database: str,
) -> None:
    command.upgrade(_config(postgres_database), "head")
    engine = create_db_engine(postgres_database)
    try:
        assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
        assert _triggers(engine) == APPEND_ONLY_TRIGGERS
        assert _functions(engine) == FUNCTIONS
        checks = _scalars(engine, "SELECT conname FROM pg_constraint WHERE contype = 'c'")
        assert {"ck_audit_sequence_positive", "ck_outbox_integration_only"} <= checks
        versions = _scalars(engine, "SELECT version_num FROM alembic_version")
        assert versions == {"0006_regulatory_registry"}
    finally:
        engine.dispose()


def test_upgrade_head_twice_is_a_no_op(postgres_database: str) -> None:
    command.upgrade(_config(postgres_database), "head")
    command.upgrade(_config(postgres_database), "head")
    engine = create_db_engine(postgres_database)
    try:
        assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
    finally:
        engine.dispose()


def test_downgrade_removes_everything_and_upgrade_rebuilds_it(postgres_database: str) -> None:
    config = _config(postgres_database)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = create_db_engine(postgres_database)
    try:
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
        assert _triggers(engine) == set()
        assert _functions(engine) == set()
    finally:
        engine.dispose()
    command.upgrade(config, "head")
    engine = create_db_engine(postgres_database)
    try:
        assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
        assert _triggers(engine) == APPEND_ONLY_TRIGGERS
    finally:
        engine.dispose()


def test_truncate_of_the_append_only_tables_is_rejected(postgres_database: str) -> None:
    command.upgrade(_config(postgres_database), "head")
    engine = create_db_engine(postgres_database)
    try:
        for table in ("shared_audit_log", "shared_audit_checkpoints"):
            with engine.connect() as connection, pytest.raises(IntegrityError, match="append-only"):
                connection.execute(text(f"TRUNCATE {table}"))
    finally:
        engine.dispose()


def _migrate_in_a_new_process(url: str) -> subprocess.Popen[bytes]:
    path = f"{SRC_DIR}{os.pathsep}{TRUST_CORE_SRC}"
    env = {**os.environ, "DATABASE_URL": url, "PYTHONPATH": path}
    return subprocess.Popen([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_DIR,
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def test_concurrent_migrations_wait_for_the_advisory_lock(postgres_database: str) -> None:
    holder = create_engine(postgres_database)
    try:
        with holder.connect() as connection:
            connection.execute(text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK_KEY})
            connection.commit()
            processes = [_migrate_in_a_new_process(postgres_database) for _ in range(2)]
            time.sleep(4)
            # Com o lock retido, nenhuma migração termina nem cria tabelas.
            assert all(process.poll() is None for process in processes)
            assert set(inspect(holder).get_table_names()) == set()
            connection.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_KEY})
            connection.commit()
        results = [process.communicate(timeout=90) for process in processes]
        assert [process.returncode for process in processes] == [0, 0], results
        assert set(inspect(holder).get_table_names()) == EXPECTED_TABLES
        assert _triggers(holder) == APPEND_ONLY_TRIGGERS
    finally:
        holder.dispose()


def test_audit_chain_and_counters_survive_a_restart(postgres_database: str) -> None:
    command.upgrade(_config(postgres_database), "head")
    clock = FixedClock()
    first = create_db_engine(postgres_database)
    with session_factory(first).begin() as session:
        log = SqlAuditLog(session, clock)
        for index in range(3):
            log.append(actor="admin-1", action="CHANNEL_REVOKED", target=f"ch-{index}",
                       context="trust")
        log.record_checkpoint()
    first.dispose()  # "reinício": nova engine, novas conexões, mesmo banco
    second = create_db_engine(postgres_database)
    try:
        with session_factory(second)() as session:
            log = SqlAuditLog(session, clock)
            assert [entry.sequence for entry in log.entries()] == [1, 2, 3]
            assert log.verify().valid
        with session_factory(second).begin() as session:
            SqlAuditLog(session, clock).append(actor="admin-1", action="CHANNEL_REVOKED",
                                               target="ch-3", context="trust")
        with session_factory(second)() as session:
            assert SqlAuditLog(session, clock).verify().valid
    finally:
        second.dispose()


def test_anti_rollback_watermark_survives_an_application_restart(
    postgres_database: str, tmp_path: Path,
) -> None:
    """A marca d'água fica no PostgreSQL: um novo processo ainda recusa um registro antigo."""
    command.upgrade(_config(postgres_database), "head")
    signer = DocumentSigner()
    anchors_path = write_json(tmp_path / "anchors.json", anchors(signer))
    document_path = tmp_path / "registry.json"

    def start() -> TestClient:
        settings = Settings(app_env="test", database_url=postgres_database,
                            trust_anchors_path=anchors_path, registry_document_path=document_path)
        return TestClient(create_app(settings, FixedClock(NOW)))

    def verify(client: TestClient) -> dict[str, object]:
        response = client.post("/api/v1/verifications",
                               json={"input_type": "URL_ORIGIN", "value": "https://glina.example"})
        assert response.status_code == 200
        body: dict[str, object] = response.json()
        return body

    write_json(document_path, signer.sign(signer.payload(sequence=5)))
    assert verify(start())["state"] == "RECOGNIZED"
    write_json(document_path, signer.sign(signer.payload(sequence=4)))
    after_restart = verify(start())  # novo app, mesmo banco
    assert after_restart["state"] == "UNABLE_TO_CONFIRM"
    assert "ROLLBACK_DETECTED" in after_restart["reason_codes"]  # type: ignore[operator]
    engine = create_db_engine(postgres_database)
    try:
        with session_factory(engine)() as session:
            assert SqlAuditLog(session, FixedClock(NOW)).verify().valid
    finally:
        engine.dispose()
