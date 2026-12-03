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
    # Motor de verificação: latência em faixas (sem tempo individual associado a um pedido) e
    # falhas internas, por tipo de entrada. Nenhum identificador consultado entra aqui.
    "verification_latency": frozenset({"input_type", "bucket"}),
    "verification_internal_error": frozenset({"input_type"}),
}

# Limites superiores das faixas de latência, em milissegundos. Percentis vindos daqui são
# estimativas pelo limite superior da faixa, não valores exatos.
LATENCY_BUCKETS_MS: tuple[tuple[str, int], ...] = (
    ("LE_50MS", 50), ("LE_100MS", 100), ("LE_250MS", 250), ("LE_500MS", 500), ("LE_1S", 1000),
    ("LE_3S", 3000), ("LE_6S", 6000), ("LE_8S", 8000), ("LE_10S", 10_000),
)
LATENCY_OVERFLOW_BUCKET = "GT_10S"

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

def latency_bucket(seconds: float) -> str:
    """Faixa de latência (código estável) de uma duração em segundos."""
    milliseconds = max(0.0, seconds) * 1000
    for code, upper in LATENCY_BUCKETS_MS:
        if milliseconds <= upper:
            return code
    return LATENCY_OVERFLOW_BUCKET


def latency_quantile_upper_bound_ms(counts: Mapping[str, int], quantile: float) -> int | None:
    """Limite superior (ms) da faixa que contém o quantil; `None` se não houver amostras ou se
    o quantil cair na faixa acima de 10 s (sem limite superior conhecido)."""
    total = sum(counts.values())
    if total == 0:
        return None
    target = quantile * total
    seen = 0
    for code, upper in LATENCY_BUCKETS_MS:
        seen += counts.get(code, 0)
        if seen >= target:
            return upper
    return None
