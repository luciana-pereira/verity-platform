"""Cadeia de migrations: uma única head, ordem esperada e migrations históricas determinísticas."""

import importlib.util
from types import ModuleType

from alembic.config import Config
from alembic.script import ScriptDirectory

from tests.support import BACKEND_DIR
from verity.shared.kernel.events import INTEGRATION_EVENT_TYPES

VERSIONS = BACKEND_DIR / "migrations" / "versions"
EXPECTED_CHAIN = [
    "0001_shared_kernel",
    "0002_trust_watermarks",
    "0003_incident_response",
    "0004_incident_closed_terminal",
    "0005_trust_active_incidents",
    "0006_regulatory_registry",
    "0007_incident_related_ref",
]


def _script() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, VERSIONS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_there_is_a_single_linear_head() -> None:
    script = _script()

    assert script.get_heads() == [EXPECTED_CHAIN[-1]]
    assert [r.revision for r in reversed(list(script.walk_revisions()))] == EXPECTED_CHAIN


def test_every_revision_id_fits_the_alembic_version_column() -> None:
    assert all(len(revision) <= 32 for revision in EXPECTED_CHAIN)


def test_migration_0001_does_not_import_the_event_catalog_from_the_code() -> None:
    source = (VERSIONS / "0001_shared_kernel.py").read_text(encoding="utf-8")

    assert "verity.shared.kernel.events" not in source
    assert "import INTEGRATION_EVENT_TYPES" not in source


def test_frozen_outbox_types_in_0001_match_the_code_catalog() -> None:
    # Se este teste falhar, um tipo de evento foi acrescentado ou removido no código sem uma
    # migration que recrie o CHECK `ck_outbox_integration_only` (SQLite exige reconstruir a tabela).
    frozen = _load("0001_shared_kernel").EVENT_TYPES_AT_0001

    assert set(frozen) == set(INTEGRATION_EVENT_TYPES)
    assert list(frozen) == sorted(frozen)  # mesma ordem do DDL original


def test_historical_migrations_do_not_depend_on_incident_or_trust_code() -> None:
    for name in EXPECTED_CHAIN:
        source = (VERSIONS / f"{name}.py").read_text(encoding="utf-8")
        assert "verity.incident_response" not in source, name
        assert "verity.trust" not in source, name


# ------------------------------------------------- 0007: todos os caminhos dos dois dialetos

def test_0007_statements_per_dialect_keep_the_column_and_trigger_order() -> None:
    module = _load("0007_incident_related_ref")
    add, drop = module._ADD_COLUMN, module._DROP_COLUMN
    sqlite_up = module._create_statements("sqlite")
    pg_up = module._create_statements("postgresql")
    # A coluna vem antes dos triggers no upgrade e depois deles no downgrade.
    assert sqlite_up[0] == add and pg_up[0] == add
    assert [s.split()[1] for s in sqlite_up[1:]] == ["TRIGGER", "TRIGGER"]
    assert [s.split()[1] for s in pg_up[1:]] == ["FUNCTION", "TRIGGER", "FUNCTION", "TRIGGER"]
    for statements in (sqlite_up, pg_up):
        text = " ".join(statements)
        assert "ir_incidents_related_must_be_closed" in text
        assert "ir_incidents_related_is_immutable" in text
    sqlite_down = module._drop_statements("sqlite")
    pg_down = module._drop_statements("postgresql")
    assert sqlite_down[-1] == drop and pg_down[-1] == drop
    assert len(sqlite_down) == 3 and len(pg_down) == 5
    assert all(s.startswith("DROP ") and "IF EXISTS" in s for s in sqlite_down[:-1] + pg_down[:-1])


def test_0007_rejects_unsupported_dialects_in_both_directions() -> None:
    module = _load("0007_incident_related_ref")
    for function in (module._create_statements, module._drop_statements):
        for dialect in ("mysql", "oracle", ""):
            try:
                function(dialect)
            except ValueError as error:
                assert "unsupported database dialect" in str(error)
            else:
                raise AssertionError(f"{function.__name__} accepted {dialect!r}")
