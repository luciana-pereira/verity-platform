"""Incident Response: `CLOSED` é terminal também no banco (ADR-0019, proposta).

Revision ID: 0004_incident_closed_terminal
Revises: 0003_incident_response

O domínio já recusa qualquer transição a partir de `CLOSED`. Este trigger é a defesa adicional
no banco: nenhum UPDATE altera uma linha de `ir_incidents` cujo status atual seja `CLOSED`.
"""

from alembic import op

revision = "0004_incident_closed_terminal"
down_revision = "0003_incident_response"
branch_labels = None
depends_on = None

_TABLE = "ir_incidents"
_TRIGGER = "ir_incidents_closed_is_terminal"
_PG_FUNCTION = "ir_reject_closed_incident_update"
_MESSAGE = "ir_incidents closed rows are terminal"


def _create_statements(dialect: str) -> tuple[str, ...]:
    if dialect == "sqlite":
        return (
            f"CREATE TRIGGER {_TRIGGER} BEFORE UPDATE ON {_TABLE} WHEN OLD.status = 'CLOSED' "
            f"BEGIN SELECT RAISE(ABORT, '{_MESSAGE}'); END;",
        )
    if dialect == "postgresql":
        return (
            f"CREATE FUNCTION {_PG_FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF OLD.status = 'CLOSED' THEN "
            f"RAISE EXCEPTION USING MESSAGE = '{_MESSAGE}', "
            "ERRCODE = 'integrity_constraint_violation'; "
            "END IF; RETURN NEW; END; $$",
            f"CREATE TRIGGER {_TRIGGER} BEFORE UPDATE ON {_TABLE} "
            f"FOR EACH ROW EXECUTE FUNCTION {_PG_FUNCTION}()",
        )
    raise ValueError(f"unsupported database dialect: {dialect}")


def _drop_statements(dialect: str) -> tuple[str, ...]:
    if dialect == "sqlite":
        return (f"DROP TRIGGER IF EXISTS {_TRIGGER}",)
    if dialect == "postgresql":
        return (
            f"DROP TRIGGER IF EXISTS {_TRIGGER} ON {_TABLE}",
            f"DROP FUNCTION IF EXISTS {_PG_FUNCTION}()",
        )
    raise ValueError(f"unsupported database dialect: {dialect}")


def upgrade() -> None:
    for statement in _create_statements(op.get_bind().dialect.name):
        op.execute(statement)


def downgrade() -> None:
    for statement in _drop_statements(op.get_bind().dialect.name):
        op.execute(statement)
