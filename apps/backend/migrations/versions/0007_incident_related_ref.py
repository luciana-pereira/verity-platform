"""Incident Response: referência opcional a um incidente anterior encerrado (ADR-0019).

Revision ID: 0007_incident_related_ref
Revises: 0006_regulatory_registry

`related_incident_id` liga uma nova ocorrência a um incidente anterior. A referência nunca
reabre nem altera o incidente original (o trigger de 0004 já impede qualquer UPDATE de linha
`CLOSED`). Defesas no banco, iguais em SQLite e PostgreSQL:
- na inserção, o incidente referenciado precisa existir, ser outro e estar `CLOSED`;
- a referência é imutável: nenhum UPDATE a altera.
Como o alvo precisa existir antes e já estar encerrado, e a referência nunca muda, não há
autorreferência nem ciclo possível. Coluna simples, sem FK declarada, para que o downgrade em
SQLite seja um DROP COLUMN direto; a existência do alvo é garantida pelo trigger de inserção.
"""

from alembic import op

revision = "0007_incident_related_ref"
down_revision = "0006_regulatory_registry"
branch_labels = None
depends_on = None

_TABLE = "ir_incidents"
_INSERT_TRIGGER = "ir_incidents_related_must_be_closed"
_UPDATE_TRIGGER = "ir_incidents_related_is_immutable"
_PG_INSERT_FUNCTION = "ir_check_related_incident"
_PG_UPDATE_FUNCTION = "ir_reject_related_incident_change"
_INVALID = "ir_incidents related incident must be another closed incident"
_IMMUTABLE = "ir_incidents related incident is immutable"


_ADD_COLUMN = f"ALTER TABLE {_TABLE} ADD COLUMN related_incident_id VARCHAR(36) NULL"
_DROP_COLUMN = f"ALTER TABLE {_TABLE} DROP COLUMN related_incident_id"

# Triggers por dialeto. A coluna é acrescentada antes e removida depois deles.
_CREATE_TRIGGERS: dict[str, tuple[str, ...]] = {
    "sqlite": (
        f"CREATE TRIGGER {_INSERT_TRIGGER} BEFORE INSERT ON {_TABLE} "
        "WHEN NEW.related_incident_id IS NOT NULL AND ("
        "NEW.related_incident_id = NEW.id OR "
        f"(SELECT status FROM {_TABLE} WHERE id = NEW.related_incident_id) IS NOT 'CLOSED') "
        f"BEGIN SELECT RAISE(ABORT, '{_INVALID}'); END;",
        f"CREATE TRIGGER {_UPDATE_TRIGGER} BEFORE UPDATE OF related_incident_id ON {_TABLE} "
        "WHEN OLD.related_incident_id IS NOT NEW.related_incident_id "
        f"BEGIN SELECT RAISE(ABORT, '{_IMMUTABLE}'); END;",
    ),
    "postgresql": (
        f"CREATE FUNCTION {_PG_INSERT_FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN IF NEW.related_incident_id IS NOT NULL AND ("
        "NEW.related_incident_id = NEW.id OR "
        f"(SELECT status FROM {_TABLE} WHERE id = NEW.related_incident_id) "
        "IS DISTINCT FROM 'CLOSED') THEN "
        f"RAISE EXCEPTION USING MESSAGE = '{_INVALID}', "
        "ERRCODE = 'integrity_constraint_violation'; "
        "END IF; RETURN NEW; END; $$",
        f"CREATE TRIGGER {_INSERT_TRIGGER} BEFORE INSERT ON {_TABLE} "
        f"FOR EACH ROW EXECUTE FUNCTION {_PG_INSERT_FUNCTION}()",
        f"CREATE FUNCTION {_PG_UPDATE_FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN IF OLD.related_incident_id IS DISTINCT FROM NEW.related_incident_id THEN "
        f"RAISE EXCEPTION USING MESSAGE = '{_IMMUTABLE}', "
        "ERRCODE = 'integrity_constraint_violation'; "
        "END IF; RETURN NEW; END; $$",
        f"CREATE TRIGGER {_UPDATE_TRIGGER} BEFORE UPDATE ON {_TABLE} "
        f"FOR EACH ROW EXECUTE FUNCTION {_PG_UPDATE_FUNCTION}()",
    ),
}
_DROP_TRIGGERS: dict[str, tuple[str, ...]] = {
    "sqlite": (
        f"DROP TRIGGER IF EXISTS {_UPDATE_TRIGGER}",
        f"DROP TRIGGER IF EXISTS {_INSERT_TRIGGER}",
    ),
    "postgresql": (
        f"DROP TRIGGER IF EXISTS {_UPDATE_TRIGGER} ON {_TABLE}",
        f"DROP FUNCTION IF EXISTS {_PG_UPDATE_FUNCTION}()",
        f"DROP TRIGGER IF EXISTS {_INSERT_TRIGGER} ON {_TABLE}",
        f"DROP FUNCTION IF EXISTS {_PG_INSERT_FUNCTION}()",
    ),
}


def _for_dialect(table: dict[str, tuple[str, ...]], dialect: str) -> tuple[str, ...]:
    if dialect not in table:
        raise ValueError(f"unsupported database dialect: {dialect}")
    return table[dialect]


def _create_statements(dialect: str) -> list[str]:
    """Coluna primeiro, depois os triggers do dialeto (lista de comandos, tamanho variável)."""
    return [_ADD_COLUMN, *_for_dialect(_CREATE_TRIGGERS, dialect)]


def _drop_statements(dialect: str) -> list[str]:
    """Triggers e funções do dialeto primeiro, depois a coluna."""
    return [*_for_dialect(_DROP_TRIGGERS, dialect), _DROP_COLUMN]


def upgrade() -> None:
    for statement in _create_statements(op.get_bind().dialect.name):
        op.execute(statement)


def downgrade() -> None:
    for statement in _drop_statements(op.get_bind().dialect.name):
        op.execute(statement)
