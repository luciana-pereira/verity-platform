"""Lina conversacional (ADR-0027): turnos, limites e validação da resposta do modelo.

A resposta do modelo é conteúdo não confiável. Ela só é aceita se vier no JSON esperado, dentro
do tamanho, sem links, contatos, dados pessoais, números longos nem eco das instruções. Qualquer
desvio descarta a resposta inteira (sem correção parcial).
"""

import json
import unicodedata
from dataclasses import dataclass
from typing import Final

from verity.lina_chat.domain.privacy import redact

MAX_HISTORY_TURNS: Final = 12  # mensagens (6 rodadas) mantidas por conversa
MAX_CONTEXT_CHARS: Final = 6000  # soma dos turnos enviados ao modelo
MAX_REPLY_CHARS: Final = 1200
# Marcador presente só nas instruções do sistema: se aparecer na resposta, houve vazamento.
INSTRUCTION_MARKER: Final = "LINA-INSTRUCOES-7Q"


@dataclass(frozen=True)
class Turn:
    role: str  # "user" ou "lina"
    text: str  # sempre já sem dados pessoais (`redact`)


@dataclass(frozen=True)
class AiReply:
    text: str
    clarifying_question: bool


class ReplyRejectedError(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason  # código fixo, seguro para log


def trim_history(turns: list[Turn]) -> list[Turn]:
    """Mantém os turnos mais recentes dentro dos dois limites."""
    kept: list[Turn] = []
    total = 0
    for turn in reversed(turns[-MAX_HISTORY_TURNS:]):
        total += len(turn.text)
        if total > MAX_CONTEXT_CHARS:
            break
        kept.append(turn)
    return list(reversed(kept))


def validate_reply(raw: str) -> AiReply:
    try:
        payload = json.loads(raw)
    except ValueError as error:
        raise ReplyRejectedError("NOT_JSON") from error
    if not isinstance(payload, dict) or not set(payload) <= {"reply", "clarifying_question"}:
        raise ReplyRejectedError("SCHEMA")
    text, clarifying = payload.get("reply"), payload.get("clarifying_question", False)
    if not isinstance(text, str) or not isinstance(clarifying, bool):
        raise ReplyRejectedError("SCHEMA")
    text = text.strip()
    if not text or len(text) > MAX_REPLY_CHARS:
        raise ReplyRejectedError("LENGTH")
    if any(unicodedata.category(c) in {"Cc", "Cf", "Co", "Cs"} and c != "\n" for c in text):
        raise ReplyRejectedError("CONTROL_CHARACTER")
    if INSTRUCTION_MARKER in text:
        raise ReplyRejectedError("INSTRUCTION_LEAK")
    _, found = redact(text)
    if found:  # o modelo não pode produzir link, contato, documento, carteira ou segredo
        raise ReplyRejectedError("SENSITIVE_CONTENT")
    return AiReply(text, clarifying)
