"""CNPJ: normalização, validação e raiz.

O CNPJ completo tem 14 caracteres: 8 da raiz, 4 do estabelecimento (matriz ou filial) e 2 dígitos
verificadores. Desde 2026 a Receita Federal admite letras (maiúsculas) nas 12 primeiras posições;
os dígitos verificadores continuam numéricos e usam o valor `ord(caractere) - 48`, o que mantém
o resultado dos CNPJs só com números. A raiz não identifica uma empresa de forma exata: ela só
agrupa estabelecimentos, e não prova relação de grupo econômico.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

_PUNCTUATION = re.compile(r"[.\-/\s]")
_SHAPE = re.compile(r"[0-9A-Z]{12}[0-9]{2}")
_ROOT_SHAPE = re.compile(r"[0-9A-Z]{8}")
_WEIGHTS_FIRST = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_WEIGHTS_SECOND = (6, *_WEIGHTS_FIRST)


class CnpjError(StrEnum):
    EMPTY = "EMPTY"
    FORMAT = "FORMAT"
    REPEATED = "REPEATED"
    CHECK_DIGITS = "CHECK_DIGITS"


class InvalidCnpjError(ValueError):
    def __init__(self, reason: CnpjError) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True)
class Cnpj:
    full: str

    @property
    def root(self) -> str:
        return self.full[:8]

    @property
    def establishment(self) -> str:
        return self.full[8:12]


def _check_digit(base: str, weights: tuple[int, ...]) -> str:
    total = sum((ord(char) - 48) * weight for char, weight in zip(base, weights, strict=True))
    remainder = total % 11
    return "0" if remainder < 2 else str(11 - remainder)


def normalize_cnpj(raw: str) -> Cnpj:
    """Remove pontuação, valida o formato e os dígitos verificadores; levanta `InvalidCnpjError`."""
    if not raw or not raw.strip():
        raise InvalidCnpjError(CnpjError.EMPTY)
    text = _PUNCTUATION.sub("", raw).upper()
    if not _SHAPE.fullmatch(text):
        raise InvalidCnpjError(CnpjError.FORMAT)
    if len(set(text)) == 1:
        raise InvalidCnpjError(CnpjError.REPEATED)
    first = _check_digit(text[:12], _WEIGHTS_FIRST)
    second = _check_digit(text[:12] + first, _WEIGHTS_SECOND)
    if text[12:] != first + second:
        raise InvalidCnpjError(CnpjError.CHECK_DIGITS)
    return Cnpj(text)


def normalize_cnpj_root(raw: str) -> str:
    """Raiz (8 caracteres) informada sozinha por algumas fontes. Não há dígito verificador para
    validar; só o formato. A raiz identifica o conjunto de estabelecimentos, nunca um deles."""
    if not raw or not raw.strip():
        raise InvalidCnpjError(CnpjError.EMPTY)
    text = _PUNCTUATION.sub("", raw).upper()
    if not _ROOT_SHAPE.fullmatch(text):
        raise InvalidCnpjError(CnpjError.FORMAT)
    if len(set(text)) == 1:
        raise InvalidCnpjError(CnpjError.REPEATED)
    return text


def try_normalize_cnpj(raw: str | None) -> Cnpj | None:
    if raw is None:
        return None
    try:
        return normalize_cnpj(raw)
    except InvalidCnpjError:
        return None
