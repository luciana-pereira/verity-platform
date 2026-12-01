"""Portas do domínio de Transaction Intelligence."""

from typing import Protocol


class Keccak256Port(Protocol):
    """Keccak-256 original (o do Ethereum), não o SHA3-256 padronizado pelo NIST."""

    def __call__(self, data: bytes) -> bytes: ...
