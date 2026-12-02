"""Contadores agregados sem dados individuais (Q-INT-2, CN-31, QA-SUS-02).

Cada métrica aceita apenas rótulos declarados, e cada valor de rótulo precisa ter o
formato de código em maiúsculas (`[A-Z][A-Z0-9_]*`, até 64 caracteres). Isso impede
gravar identificador consultado, URL, endereço, IP ou texto livre.
"""

import re
from collections.abc import Mapping

METRIC_LABELS: Mapping[str, frozenset[str]] = {
    "verification_completed": frozenset({"state", "reason_code"}),
    "transaction_analyzed": frozenset({"mode", "function", "level"}),
    # Trust: resultado da aplicação de cada evento de incidente na projeção (ADR-0017).
    "incident_projection": frozenset({"outcome"}),
}

_LABEL_VALUE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


class MetricValidationError(ValueError):
    pass


def label_key(metric: str, labels: Mapping[str, str]) -> str:
    """Valida a métrica e os rótulos e devolve a chave agregada estável."""
    allowed = METRIC_LABELS.get(metric)
    if allowed is None:
        raise MetricValidationError(f"unknown metric {metric}")
    unknown = set(labels) - allowed
    if unknown:
        raise MetricValidationError(f"labels not allowed for {metric}: {sorted(unknown)}")
    for name, value in labels.items():
        if not _LABEL_VALUE.fullmatch(value):
            raise MetricValidationError(f"label {name} must be an enumerated code")
    return ",".join(f"{name}={labels[name]}" for name in sorted(labels))
