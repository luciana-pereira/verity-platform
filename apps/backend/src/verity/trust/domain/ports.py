"""Portas exigidas por serviços de domínio de Trust (DR-02, D-ARCH-1).

Só entram aqui capacidades técnicas que o domínio não implementa sem biblioteca concreta,
com contrato expresso em termos do domínio, e que têm consumidor em `trust/domain/`.
Portas consumidas por casos de uso ficam em `trust/application/ports.py`. Implementações
ficam em `trust/infrastructure/`. Este módulo só importa a biblioteca padrão.
"""

from dataclasses import dataclass
from typing import Protocol


class UrlParseError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedUrl:
    """Componentes de uma URL já processada pelo algoritmo WHATWG (host em A-label)."""

    scheme: str
    username: str
    password: str
    hostname: str
    port: str
    is_ip: bool


class UrlParserPort(Protocol):
    """WHATWG URL com IDNA UTS #46 não transicional (ADR-0010, Q-DEP-4)."""

    def parse(self, text: str) -> ParsedUrl: ...

    def to_unicode(self, host: str) -> str:
        """A-label para U-label, só para exibição e sinais; nunca para correspondência."""
        ...


class Keccak256Port(Protocol):
    """Keccak-256 (não o SHA3-256 do NIST), para conferir o EIP-55 de carteiras. A implementação
    é injetada pela composição (`main.py`); Trust não importa outro contexto nem a biblioteca."""

    def __call__(self, data: bytes) -> bytes: ...


class UnicodeSecurityPort(Protocol):
    """Confusáveis e restrição de scripts (UTS #39, D-2B-3)."""

    def skeleton(self, text: str) -> str: ...

    def is_highly_restrictive(self, label: str) -> bool: ...


class SignatureVerifierPort(Protocol):
    """Verificação Ed25519 (passo 5 do design §6; Q-DEP-3).

    Devolve True só para assinatura válida; erro de formato devolve False.
    """

    def __call__(self, public_key: bytes, message: bytes, signature: bytes, /) -> bool: ...
