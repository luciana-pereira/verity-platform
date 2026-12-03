"""Métricas de avaliação do motor de verificação contra o corpus rotulado (funções puras).

Classe positiva (identificadores): o canal é LEGÍTIMO e o motor deveria responder RECOGNIZED.
- VP: legítimo e RECOGNIZED.
- FP (falsa confirmação, o erro grave): não legítimo, revogado ou indeterminável e RECOGNIZED.
- FN: legítimo e não RECOGNIZED (NOT_RECOGNIZED ou UNABLE_TO_CONFIRM).
- VN: demais casos, com rótulo definido.
Casos AMBIGUOUS ficam fora das contas e são reportados à parte.
"""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class IdentifierOutcome:
    case_id: str
    input_type: str
    category: str
    truth: str
    expected_state: str
    observed_state: str
    observed_reason: str
    known_gap: str | None = None


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    ambiguous: int = 0

    @property
    def labeled(self) -> int:
        return self.tp + self.fp + self.fn + self.tn

    def add(self, other: "Counts") -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn
        self.tn += other.tn
        self.ambiguous += other.ambiguous

    def precision(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fp)

    def recall(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fn)

    def false_positive_rate(self) -> float | None:
        return _ratio(self.fp, self.fp + self.tn)

    def false_negative_rate(self) -> float | None:
        return _ratio(self.fn, self.fn + self.tp)


def _ratio(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else numerator / denominator


def classify(truth: str, observed_state: str) -> str | None:
    """`TP`, `FP`, `FN` ou `TN`; `None` para rótulo ambíguo (fora das contas)."""
    if truth == "AMBIGUOUS":
        return None
    positive = truth == "LEGITIMATE"
    recognized = observed_state == "RECOGNIZED"
    if positive:
        return "TP" if recognized else "FN"
    return "FP" if recognized else "TN"


def count(outcomes: Iterable[IdentifierOutcome]) -> Counts:
    counts = Counts()
    for outcome in outcomes:
        kind = classify(outcome.truth, outcome.observed_state)
        if kind is None:
            counts.ambiguous += 1
        else:
            setattr(counts, kind.lower(), getattr(counts, kind.lower()) + 1)
    return counts


def summarize(
    outcomes: Iterable[IdentifierOutcome], key: Callable[[IdentifierOutcome], str]
) -> dict[str, Counts]:
    groups: dict[str, list[IdentifierOutcome]] = defaultdict(list)
    for outcome in outcomes:
        groups[key(outcome)].append(outcome)
    return {name: count(items) for name, items in sorted(groups.items())}


def state_accuracy(outcomes: Iterable[IdentifierOutcome]) -> float | None:
    items = [o for o in outcomes if o.truth != "AMBIGUOUS"]
    return _ratio(sum(o.observed_state == o.expected_state for o in items), len(items))


@dataclass(frozen=True)
class MessageOutcome:
    case_id: str
    label: str  # LEGITIMATE ou PHISHING
    expected: frozenset[tuple[str, str]]
    found: frozenset[tuple[str, str]]
    states: Mapping[tuple[str, str], str] = field(default_factory=dict)
    flagged: bool = False  # algum identificador encontrado não foi RECOGNIZED


def extraction_counts(outcomes: Iterable[MessageOutcome]) -> Counts:
    """Extração: VP, FP (extraído e não esperado) e FN (esperado e não extraído)."""
    counts = Counts()
    for outcome in outcomes:
        counts.tp += len(outcome.expected & outcome.found)
        counts.fp += len(outcome.found - outcome.expected)
        counts.fn += len(outcome.expected - outcome.found)
    return counts


def flagging_counts(outcomes: Iterable[MessageOutcome]) -> Counts:
    """Sinalização no nível da mensagem: positivo = mensagem de phishing; sinalizada = algum
    identificador extraído não foi RECOGNIZED. Mensagem sem identificador nunca é sinalizada."""
    counts = Counts()
    for outcome in outcomes:
        if outcome.label == "PHISHING":
            counts.tp += outcome.flagged
            counts.fn += not outcome.flagged
        else:
            counts.fp += outcome.flagged
            counts.tn += not outcome.flagged
    return counts


def percentile(samples: Iterable[float], quantile: float) -> float | None:
    """Percentil pelo método do posto mais próximo (nearest-rank); `None` sem amostras."""
    ordered = sorted(samples)
    if not ordered:
        return None
    rank = max(1, math.ceil(quantile * len(ordered)))
    return ordered[rank - 1]
