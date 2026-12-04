"""Remoção de dados pessoais e sensíveis antes de qualquer texto sair para o modelo (ADR-0027).

Determinística e local. Cada trecho reconhecido vira um marcador (`[EMAIL]`, `[CPF]`...): o texto
original nunca é enviado, guardado no histórico nem registrado em log. É uma redução de risco,
não uma garantia: nomes próprios, endereços postais e frases de recuperação escritas por extenso
não são reconhecidos (limitação documentada).
"""

import re
from typing import Final

# Ordem importa: padrões mais específicos antes dos genéricos (hash antes de token, CNPJ antes
# de CPF, cartão antes de telefone, sequências numéricas por último).
_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("LINK", re.compile(r"(?i)\b(?:https?://|www\.)\S+")),
    ("EMAIL", re.compile(r"(?i)\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("SEGREDO", re.compile(
        r"(?i)\b(senha|password|token|chave|api[_ -]?key|seed|frase de recupera[cç][aã]o|"
        r"c[oó]digo de verifica[cç][aã]o|pin)\s*[:=]\s*\S+")),
    ("HASH_TRANSACAO", re.compile(r"(?i)\b0x[0-9a-f]{64}\b")),
    ("CARTEIRA", re.compile(r"(?i)\b0x[0-9a-f]{40}\b")),
    ("DADO_HEX", re.compile(r"(?i)\b0x[0-9a-f]{16,}\b")),
    ("CNPJ", re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")),
    ("CPF", re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")),
    ("CARTAO", re.compile(r"\b(?:\d[ -]?){12,18}\d\b")),
    ("TELEFONE", re.compile(r"(?:\+?55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b")),
    ("NUMERO", re.compile(r"\b\d{6,}\b")),
    ("SEGREDO", re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")),
)


def redact(text: str) -> tuple[str, tuple[str, ...]]:
    """Devolve o texto com marcadores e as categorias encontradas (ordenadas, sem repetição)."""
    found: set[str] = set()
    for category, pattern in _PATTERNS:
        def mark(match: re.Match[str], category: str = category) -> str:
            found.add(category)
            if category == "SEGREDO" and match.lastindex:
                return f"{match.group(1)}: [SEGREDO]"
            return f"[{category}]"
        text = pattern.sub(mark, text)
    return text, tuple(sorted(found))
