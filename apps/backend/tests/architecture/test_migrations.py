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
