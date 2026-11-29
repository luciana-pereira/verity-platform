"""Verificação Ed25519 (RFC 8032) via `cryptography` (Q-DEP-3). Somente verificação.

Assinar é responsabilidade exclusiva do Offline Signer (ADR-0013); este módulo não expõe
nenhuma operação com chave privada.
"""

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC_KEY_SIZE = 32
SIGNATURE_SIZE = 64


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Devolve True só para assinatura válida. Qualquer erro de formato devolve False."""
    if len(public_key) != PUBLIC_KEY_SIZE or len(signature) != SIGNATURE_SIZE:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True
