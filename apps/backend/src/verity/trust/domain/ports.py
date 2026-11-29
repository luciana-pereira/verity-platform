"""Portas usadas por serviços de domínio. Implementações ficam em `trust.infrastructure`."""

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
