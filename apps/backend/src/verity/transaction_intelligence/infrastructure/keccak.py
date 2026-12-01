"""Keccak-256 com PyCryptodome (D-TX-DEP-1). Único módulo que importa `Crypto`."""

from Crypto.Hash import keccak as _keccak


def keccak256(data: bytes) -> bytes:
    digest = _keccak.new(digest_bits=256)
    digest.update(data)
    return digest.digest()
