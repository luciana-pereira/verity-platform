"""IdentifierExtractor (specs/trust-verification/design.md §3.1; I-TR-17).

Determinístico, sem rede, sem DNS, sem LLM. Não desfaz ofuscação (`hxxp`, `[.]`): texto
ofuscado não é extraído (limitação documentada). Não normaliza: devolve o trecho bruto e
sua posição (índices de code point no texto recebido); a normalização é do normalizador.

Para evitar backtracking (ReDoS), o texto é dividido em tokens por uma única classe de
caracteres e cada token é classificado por testes de prefixo. Só telefone e carteira usam
expressão sobre o texto inteiro, com quantificadores limitados.
"""

import re
from dataclasses import dataclass
from typing import Final

from verity.trust.domain.model import ChannelType
from verity.trust.domain.normalization import NormalizationError, normalize_reference_code

_TOKEN: Final = re.compile(r"[^\s<>\"'`]+")
_SCHEME: Final = re.compile(r"https?://", re.IGNORECASE)
_PHONE: Final = re.compile(r"(?<![\w+])\+[1-9][0-9 ().-]{5,24}[0-9](?![\w])")
_WALLET: Final = re.compile(r"(?<![0-9A-Za-z])0x[0-9a-fA-F]{40}(?![0-9A-Za-z])")
_LEADING: Final = "([{*_~"
_TRAILING: Final = ".,;:!?)]}*_~"
_MIN_PHONE_DIGITS: Final = 8
_MAX_PHONE_DIGITS: Final = 15


@dataclass(frozen=True)
class ExtractedIdentifier:
    input_type: ChannelType
    raw: str
    start: int
    end: int
    scheme_assumed: bool = False


def _trim(token: str, start: int) -> tuple[str, int]:
    lead = len(token) - len(token.lstrip(_LEADING))
    token, start = token[lead:], start + lead
    while token and token[-1] in _TRAILING:
        # Mantém ")" final quando faz par com "(" dentro do token (ex.: URLs com parênteses).
        if token[-1] == ")" and token.count("(") >= token.count(")"):
            break
        token = token[:-1]
    return token, start


def _is_code(candidate: str, prefixes: tuple[str, ...]) -> bool:
    if not prefixes or not any(ch.isdigit() for ch in candidate):
        return False
    if not candidate.upper().startswith(prefixes):
        return False
    try:
        normalize_reference_code(candidate)
    except NormalizationError:
        return False
    return True


def _classify(token: str, start: int, prefixes: tuple[str, ...]) -> ExtractedIdentifier | None:
    scheme = _SCHEME.search(token)
    if scheme is not None:  # cobre "(https://..", "[texto](https://..)" e "link:https://.."
        url, url_start = _trim(token[scheme.start():], start + scheme.start())
        return ExtractedIdentifier(ChannelType.URL_ORIGIN, url, url_start, url_start + len(url))
    candidate, start = _trim(token, start)
    if not candidate:
        return None
    end = start + len(candidate)
    if candidate[:4].lower() == "www." and len(candidate) > 4:
        return ExtractedIdentifier(ChannelType.URL_ORIGIN, candidate, start, end,
                                   scheme_assumed=True)
    if candidate[:7].lower() == "mailto:":
        candidate, start = candidate[7:], start + 7
    if candidate.count("@") == 1 and not candidate.startswith("@") \
            and not candidate.endswith("@"):
        return ExtractedIdentifier(ChannelType.EMAIL, candidate, start, end)
    if _is_code(candidate, prefixes):
        return ExtractedIdentifier(ChannelType.INSTITUTION_REFERENCE_CODE, candidate, start, end)
    return None


def extract(text: str, code_prefixes: tuple[str, ...] = ()) -> list[ExtractedIdentifier]:
    """Candidatos na ordem em que aparecem. Duplicatas e limite são da aplicação."""
    found: list[ExtractedIdentifier] = []
    taken: list[tuple[int, int]] = []
    for match in _PHONE.finditer(text):
        digits = sum(ch.isdigit() for ch in match.group())
        if _MIN_PHONE_DIGITS <= digits <= _MAX_PHONE_DIGITS:
            found.append(ExtractedIdentifier(ChannelType.PHONE_TEST, match.group(),
                                             match.start(), match.end()))
            taken.append(match.span())
    for match in _WALLET.finditer(text):
        found.append(ExtractedIdentifier(ChannelType.WALLET, match.group(),
                                         match.start(), match.end()))
        taken.append(match.span())
    for match in _TOKEN.finditer(text):
        if any(start < match.end() and match.start() < end for start, end in taken):
            continue
        item = _classify(match.group(), match.start(), code_prefixes)
        if item is not None:
            found.append(item)
    return sorted(found, key=lambda item: item.start)
