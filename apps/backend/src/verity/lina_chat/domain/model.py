"""Modelo do chat da Lina: catálogo fechado de tópicos, cada um com resposta fixa e fonte."""

from dataclasses import dataclass
from enum import StrEnum


class TopicId(StrEnum):
    """Catálogo fechado (ADR-0007, ADR-0008): nenhuma resposta é gerada por modelo de
    linguagem; cada tópico tem texto fixo, revisado e com fonte citada."""

    PHISHING = "PHISHING"
    FINANCIAL_SCAM = "FINANCIAL_SCAM"
    IDENTITY_THEFT = "IDENTITY_THEFT"
    COMPROMISED_ACCOUNT = "COMPROMISED_ACCOUNT"
    DATA_BREACH = "DATA_BREACH"
    SUSPICIOUS_MESSAGE = "SUSPICIOUS_MESSAGE"
    GREETING = "GREETING"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"  # pergunta fora do catálogo: nunca inventa procedimento
    AUTHENTICITY_REFUSED = "AUTHENTICITY_REFUSED"  # pede para a Lina decidir autenticidade/risco


@dataclass(frozen=True)
class ChatReply:
    topic: TopicId
    text: str
    sources: tuple[str, ...]  # URLs oficiais citadas; vazio só para GREETING


@dataclass(frozen=True)
class ChatTurn:
    """Uma rodada da conversa, só para o histórico devolvido ao cliente (sem persistência)."""

    role: str  # "user" ou "lina"
    text: str
