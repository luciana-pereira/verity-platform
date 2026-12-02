"""Ambiente Alembic (ADR-0004, ADR-0018). URL vinda de config.attributes ou de Settings."""

from alembic import context
from sqlalchemy import text

# Importar os ORMs registra as tabelas de cada contexto em `Base.metadata` antes de ela ser lida.
import verity.incident_response.infrastructure.orm  # noqa: F401
import verity.trust.infrastructure.orm  # noqa: F401

from verity.shared.config import Settings
from verity.shared.infrastructure.db import MIGRATION_LOCK_KEY, Base, create_db_engine

config = context.config
url = config.attributes.get("database_url") or Settings().database_url
# Migrations podem demorar mais que uma requisição: timeout de comando maior que o da aplicação.
engine = create_db_engine(url, statement_timeout_ms=120_000)

with engine.connect() as connection:
    locked = connection.dialect.name == "postgresql"
    if locked:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        connection.commit()  # o lock é da sessão; a transação das migrations começa limpa
    try:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    finally:
        if locked:
            connection.rollback()
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
            connection.commit()
engine.dispose()
