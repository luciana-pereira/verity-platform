from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.support import BACKEND_DIR, FixedClock
from verity.shared.infrastructure.db import create_sqlite_engine, session_factory


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    # SQLite somente em diretório temporário de teste, fora do Git.
    return f"sqlite:///{tmp_path / 'verity-test.db'}"


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    engine = create_sqlite_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(engine: Engine) -> sessionmaker[Session]:
    return session_factory(engine)
