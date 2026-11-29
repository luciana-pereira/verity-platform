"""trust-core: código puro compartilhado por backend e Offline Signer (ADR-0013, DR-06).

Sem rede, banco, framework web nem estado global. Nesta versão contém apenas o JCS;
a verificação Ed25519 chega em fatia futura.
"""

from trust_core.jcs import MAX_SAFE_INTEGER, CanonicalizationError, canonicalize, canonicalize_json

__all__ = ["MAX_SAFE_INTEGER", "CanonicalizationError", "canonicalize", "canonicalize_json"]
