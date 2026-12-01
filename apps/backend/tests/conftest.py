import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from tests.support import BACKEND_DIR, FixedClock
from verity.shared.infrastructure.db import create_db_engine, session_factory

# URL administrativa de um servidor PostgreSQL descartável onde os testes podem criar e remover
# bancos (ex.: postgresql+psycopg://postgres:senha@127.0.0.1:5432/postgres).
# `scripts/test-postgres.sh` sobe um container local e o CI usa um serviço PostgreSQL.
# Sem a variável, os testes `postgres` são ignorados.
POSTGRES_ADMIN_ENV = "VERITY_TEST_POSTGRES_URL"


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


def postgres_admin_url() -> str:
    url = os.environ.get(POSTGRES_ADMIN_ENV)
    if not url:
        pytest.skip(f"{POSTGRES_ADMIN_ENV} não definida: sem servidor PostgreSQL para testar")
    return url


@pytest.fixture
def postgres_database() -> Iterator[str]:
    """Banco PostgreSQL novo e vazio, removido ao final (nunca toca em bancos existentes)."""
    admin_url = postgres_admin_url()
    name = f"verity_test_{uuid4().hex[:16]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=pytest.mark.postgres)])
def database_url(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[str]:
    """O mesmo teste roda em SQLite (padrão) e em PostgreSQL (ADR-0018)."""
    if request.param == "sqlite":
        # SQLite somente em diretório temporário de teste, fora do Git.
        yield f"sqlite:///{tmp_path / 'verity-test.db'}"
    else:
        yield request.getfixturevalue("postgres_database")


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    engine = create_db_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(engine: Engine) -> sessionmaker[Session]:
    return session_factory(engine)
