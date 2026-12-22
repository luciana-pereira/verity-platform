"""trust-core: código compartilhado por backend e Offline Signer (ADR-0013, DR-06).

Sem rede, banco, framework web nem estado global. O pacote raiz expõe só o que usa a
biblioteca padrão (JCS e envelope). A verificação Ed25519 fica em `trust_core.ed25519`,
importada explicitamente por adaptadores, para que domínio e kernel não carreguem
biblioteca de criptografia (DR-01).
"""

from trust_core.envelope import (
    ADVISORY_KEY_AUTHORIZATION_PREFIX,
    ADVISORY_PREFIX,
    AUDIT_CHECKPOINT_PREFIX,
    REGISTRY_PREFIX,
    EnvelopeError,
    b64url_decode,
    b64url_encode,
    document_hash,
    is_key_id,
    key_id,
    signing_input,
)
from trust_core.jcs import (
    MAX_SAFE_INTEGER,
    CanonicalizationError,
    canonicalize,
    canonicalize_json,
    loads_strict,
)

__all__ = [
    "ADVISORY_KEY_AUTHORIZATION_PREFIX",
    "ADVISORY_PREFIX",
    "AUDIT_CHECKPOINT_PREFIX",
    "MAX_SAFE_INTEGER",
    "REGISTRY_PREFIX",
    "CanonicalizationError",
    "EnvelopeError",
    "b64url_decode",
    "b64url_encode",
    "canonicalize",
    "canonicalize_json",
    "document_hash",
    "is_key_id",
    "key_id",
    "loads_strict",
    "signing_input",
]
