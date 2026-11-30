"""Skeleton de confusáveis e nível de restrição de scripts (UTS #39, Unicode 15.0.0).

Dados versionados em `unicode_data/` (D-2B-3), conferidos por SHA-256 na carga. Busca em
tabela, sem rede. Implementa:
- skeleton (UTS #39 §4): NFD, troca de cada caractere pelo protótipo, NFD de novo;
- conjunto de scripts resolvido com Script_Extensions e conjuntos aumentados (§5.1);
- "Highly Restrictive" (§5.2): script único, ou coberto por Latin + Han + Hiragana +
  Katakana, Latin + Han + Bopomofo ou Latin + Han + Hangul.
"""

import hashlib
import unicodedata
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path
from typing import Final

DATA_DIR: Final = Path(__file__).resolve().parent / "unicode_data"
EXPECTED_SHA256: Final = {
    "confusables.txt": "2b10130885c3370b101c52d7baedc452ab7f0e257b86c1e52ee657ecfc29ce64",
    "Scripts.txt": "cca85d830f46aece2e7c1459ef1249993dca8f2e46d51e869255be140d7ea4b0",
    "ScriptExtensions.txt": "7e07313d9d0bee42220c476b64485995130ae30917bbcf7780b602d677d7e33f",
    "PropertyValueAliases.txt":
        "13a7666843abea5c6b7eb8c057c57ab9bb2ba96cfc936e204224dd67d71cafad",
}
_COMMON: Final = frozenset({"Zyyy", "Zinh"})
_AUGMENT: Final = {"Hani": {"Hanb", "Jpan", "Kore"}, "Hira": {"Jpan"}, "Kana": {"Jpan"},
                   "Hang": {"Kore"}, "Bopo": {"Hanb"}}
_HIGHLY_RESTRICTIVE: Final = (
    frozenset({"Latn", "Hani", "Hira", "Kana"}),
    frozenset({"Latn", "Hani", "Bopo"}),
    frozenset({"Latn", "Hani", "Hang"}),
)


class UnicodeDataError(RuntimeError):
    pass


def _read(name: str) -> str:
    data = (DATA_DIR / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256[name]:
        raise UnicodeDataError(f"{name} does not match the pinned Unicode 15.0.0 data")
    return data.decode("utf-8-sig")


def _records(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        content = line.split("#", 1)[0].strip()
        if content:
            rows.append([field.strip() for field in content.split(";")])
    return rows


def _range(field: str) -> tuple[int, int]:
    start, _, end = field.partition("..")
    return int(start, 16), int(end or start, 16)


class _RangeTable:
    def __init__(self, ranges: list[tuple[int, int, frozenset[str]]]) -> None:
        ranges.sort()
        self._starts = [start for start, _, _ in ranges]
        self._ranges = ranges

    def get(self, code_point: int) -> frozenset[str] | None:
        index = bisect_right(self._starts, code_point) - 1
        if index >= 0:
            start, end, value = self._ranges[index]
            if start <= code_point <= end:
                return value
        return None


@lru_cache(maxsize=1)
def shared_unicode_security() -> "UnicodeSecurity":
    """Instância única por processo (os dados são imutáveis e conferidos na carga)."""
    return UnicodeSecurity()


class UnicodeSecurity:
    """Implementa `UnicodeSecurityPort`. Use `shared_unicode_security()`."""

    def __init__(self) -> None:
        self._prototypes = {
            chr(int(row[0], 16)): "".join(chr(int(cp, 16)) for cp in row[1].split())
            for row in _records(_read("confusables.txt"))
        }
        short = {row[2]: row[1] for row in _records(_read("PropertyValueAliases.txt"))
                 if row[0] == "sc"}
        self._scripts = _RangeTable([
            (*_range(row[0]), frozenset({short[row[1]]}))
            for row in _records(_read("Scripts.txt"))
        ])
        self._extensions = _RangeTable([
            (*_range(row[0]), frozenset(row[1].split()))
            for row in _records(_read("ScriptExtensions.txt"))
        ])

    def skeleton(self, text: str) -> str:
        decomposed = unicodedata.normalize("NFD", text)
        mapped = "".join(self._prototypes.get(char, char) for char in decomposed)
        return unicodedata.normalize("NFD", mapped)

    @lru_cache(maxsize=4096)  # noqa: B019 (instância única por processo)
    def _script_set(self, char: str) -> frozenset[str]:
        code_point = ord(char)
        scripts = self._extensions.get(code_point) or self._scripts.get(code_point) \
            or frozenset({"Zzzz"})
        augmented = set(scripts)
        for script in scripts:
            augmented |= _AUGMENT.get(script, set())
        return frozenset(augmented)

    def is_highly_restrictive(self, label: str) -> bool:
        sets = [s for s in (self._script_set(c) for c in label) if not s & _COMMON]
        if not sets:
            return True
        resolved = frozenset.intersection(*sets)
        if resolved:
            return True
        return any(all(s & allowed for s in sets) for allowed in _HIGHLY_RESTRICTIVE)
