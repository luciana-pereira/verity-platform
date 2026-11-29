"""Identificadores de entidade (DM-06).

Decisão Q-DM-3: UUID versão 4. A biblioteca padrão do Python 3.12 não gera UUID v7,
e a ordenação temporal não é requisito do MVP.
"""

import uuid


def new_id() -> str:
    return str(uuid.uuid4())


def is_valid_id(value: str) -> bool:
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return parsed.version == 4 and str(parsed) == value
