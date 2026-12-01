"""SQLite e PostgreSQL (ADR-0018): configuração, engine e DDL dos triggers, sem servidor."""

from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from verity.shared.config import Settings, normalize_database_url
from verity.shared.infrastructure.db import (
    APPEND_ONLY_TRIGGERS,
    append_only_statements,
    create_db_engine,
    drop_append_only_statements,
)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("sqlite:///./data/verity.db", "sqlite:///./data/verity.db"),
        ("postgresql://u:p@db:5432/verity", "postgresql+psycopg://u:p@db:5432/verity"),
        ("postgres://u:p@db:5432/verity", "postgresql+psycopg://u:p@db:5432/verity"),
        ("postgresql+psycopg://u:p@db/verity?sslmode=require",
         "postgresql+psycopg://u:p@db/verity?sslmode=require"),
    ],
)
def test_database_url_accepts_sqlite_and_postgresql_and_uses_the_psycopg_driver(
    monkeypatch: pytest.MonkeyPatch, given: str, expected: str,
) -> None:
    assert normalize_database_url(given) == expected
    monkeypatch.setenv("DATABASE_URL", given)
    assert Settings().database_url == expected


@pytest.mark.parametrize(
    "given",
    ["mysql://u:secret-pw@db/verity", "postgresql://", "postgres://", "sqlite://x",
     "https://u:secret-pw@host/db", "secret-pw", ""],
)
def test_database_url_errors_never_echo_the_credentials(
    monkeypatch: pytest.MonkeyPatch, given: str,
) -> None:
    monkeypatch.setenv("DATABASE_URL", given)
    with pytest.raises(ValidationError) as error:
        Settings()
    # `str()` é o que aparece num erro de inicialização; `hide_input_in_errors` o protege.
    assert "secret-pw" not in str(error.value)
    assert "secret-pw" not in repr(error.value.errors(include_input=False))


def test_sqlite_engine_enables_foreign_keys(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
    finally:
        engine.dispose()


def test_postgres_engine_is_built_lazily_with_the_psycopg_driver() -> None:
    engine = create_db_engine("postgresql+psycopg://u:p@127.0.0.1:1/verity")  # sem conectar
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.url.drivername == "postgresql+psycopg"
    finally:
        engine.dispose()


@pytest.mark.parametrize("url", ["mysql://u:secret-pw@h/d", "not a url secret-pw"])
def test_unsupported_or_invalid_urls_are_rejected_without_the_credentials(url: str) -> None:
    with pytest.raises(ValueError) as error:
        create_db_engine(url)
    assert "secret-pw" not in str(error.value)
    assert "secret-pw" not in repr(error.value.__cause__)


def test_append_only_ddl_per_dialect() -> None:
    assert append_only_statements("sqlite") == APPEND_ONLY_TRIGGERS
    postgres = append_only_statements("postgresql")
    assert postgres[0].startswith("CREATE FUNCTION shared_reject_modification()")
    assert "integrity_constraint_violation" in postgres[0]
    triggers = [s for s in postgres if s.startswith("CREATE TRIGGER")]
    assert len(triggers) == 6  # 2 tabelas x (update, delete, truncate)
    assert sum("BEFORE TRUNCATE" in s for s in triggers) == 2
    assert all("FOR EACH" in s and "shared_reject_modification()" in s for s in triggers)
    drops = drop_append_only_statements("postgresql")
    assert len(drops) == 7 and drops[-1] == "DROP FUNCTION IF EXISTS shared_reject_modification()"
    assert len(drop_append_only_statements("sqlite")) == 4
    for dialect in ("mysql", ""):
        with pytest.raises(ValueError, match="unsupported"):
            append_only_statements(dialect)
        with pytest.raises(ValueError, match="unsupported"):
            drop_append_only_statements(dialect)
