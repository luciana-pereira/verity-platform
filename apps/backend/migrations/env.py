"""Ambiente Alembic (ADR-0004). URL vinda de config.attributes ou de Settings."""

from alembic import context

from verity.shared.config import Settings
from verity.shared.infrastructure.db import Base, create_sqlite_engine

config = context.config
url = config.attributes.get("database_url") or Settings().database_url
engine = create_sqlite_engine(url)

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
