"""Modelo da análise heurística de phishing (ADR-0023).
A análise é complementar: não altera estado de verificação (ADR-0009), não é um escore de
risco e nunca afirma fraude. Só tipos; as regras estão em `phishing.py`.
"""
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from verity.trust.domain.reason_codes import VerificationState


class IndicatorCode(StrEnum):
    """Indícios de engenharia social no texto (português)."""
    URGENCY_THREAT = "URGENCY_THREAT"
    CREDENTIAL_REQUEST = "CREDENTIAL_REQUEST"
    PAYMENT_DEMAND = "PAYMENT_DEMAND"
    PRIZE_OR_BENEFIT = "PRIZE_OR_BENEFIT"
    CALL_TO_ACTION = "CALL_TO_ACTION"


class LinkSignal(StrEnum):
    """Características de um link. Os dois primeiros valores repetem os motivos
    `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` já calculados pelo verificador (D-2B-4, D-2B-5)."""
    LOOKALIKE_SUSPECTED = "LOOKALIKE_SUSPECTED"
    MIXED_SCRIPT = "MIXED_SCRIPT"
    BRAND_IN_DOMAIN = "BRAND_IN_DOMAIN"
    BRAND_LOOKALIKE = "BRAND_LOOKALIKE"
    OBFUSCATED_LINK = "OBFUSCATED_LINK"
    SHORTENED_LINK = "SHORTENED_LINK"
    INSECURE_SCHEME = "INSECURE_SCHEME"


class Correlation(StrEnum):
    """Resultado da correlação entre indícios e registro assinado. Não é estado de
    verificação nem veredito."""
    NO_INDICATORS = "NO_INDICATORS"
    WEAK_INDICATORS = "WEAK_INDICATORS"
    INDICATORS_WITHOUT_LINK = "INDICATORS_WITHOUT_LINK"
    LINK_INDICATORS_ONLY = "LINK_INDICATORS_ONLY"
    INDICATORS_WITH_UNCONFIRMED_LINK = "INDICATORS_WITH_UNCONFIRMED_LINK"
    CONVERGING_INDICATORS = "CONVERGING_INDICATORS"
    INDICATORS_WITH_REGISTERED_CHANNEL = "INDICATORS_WITH_REGISTERED_CHANNEL"
    REGISTRY_NOT_AVAILABLE = "REGISTRY_NOT_AVAILABLE"


ATTENTION: Final = "ATTENTION"
INFO: Final = "INFO"


@dataclass(frozen=True)
class TextIndicator:
    code: IndicatorCode
    level: str  # ATTENTION ou INFO
    occurrences: int
    spans: tuple[tuple[int, int], ...]  # índices de code point; no máximo MAX_SPANS
    justification: str


@dataclass(frozen=True)
class LinkAnalysis:
    start: int
    end: int
    host: str  # U-label, só para exibição
    obfuscated: bool
    # None para link ofuscado: um link escrito para esconder o domínio nunca é confirmado,
    # mesmo que o domínio desofuscado conste do registro.
    registry_state: VerificationState | None
    signals: tuple[LinkSignal, ...]
    justification: str


@dataclass(frozen=True)
class PhishingAnalysis:
    rules_version: str
    brands_version: str
    heuristic: bool
    indicators: tuple[TextIndicator, ...]
    links: tuple[LinkAnalysis, ...]
    correlation: Correlation
    summary: str
    limitations: tuple[str, ...]
