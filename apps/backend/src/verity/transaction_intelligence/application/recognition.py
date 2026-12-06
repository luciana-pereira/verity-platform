"""ACL do reconhecimento de contrapartes (context map: Trust → Transaction Intelligence,
Customer/Supplier com ACL no downstream; design §7).

Consome o DTO `recognition-query-v1` de Trust pela forma pública dele (`RecognitionSource` e
`RecognitionRecord` em `ports.py`), sem importar Trust: a ligação concreta é feita só em
`main.py`. Tradução pura, sem I/O próprio:

- `RECOGNIZED` → `KNOWN`, com o rótulo assinado pela instituição;
- `NOT_RECOGNIZED` com `CHANNEL_REVOKED` → `REVOKED`;
- demais `NOT_RECOGNIZED` (sem entrada, entrada vencida ou ainda não vigente) → `UNKNOWN`;
- `UNABLE_TO_CONFIRM`, versão de contrato desconhecida, resposta incoerente ou exceção →
  `UNAVAILABLE`. Nada disso vira `KNOWN`.

O endereço consultado não vai para log; só o tipo do erro.
"""

import logging
from typing import Final

from verity.transaction_intelligence.application.ports import (
    RecognitionRecord,
    RecognitionRegistryVersion,
    RecognitionSource,
)
from verity.transaction_intelligence.domain.model import Recognition, RecognitionStatus

logger = logging.getLogger(__name__)

SUPPORTED_VERSION: Final = "recognition-query-v1"
_MAX_LABEL: Final = 256  # mesmo limite do schema do registro
_UNAVAILABLE: Final = Recognition(RecognitionStatus.UNAVAILABLE)


class TrustRecognitionAdapter:
    """Implementa `RecognitionPort` sobre a `RecognitionQuery` de Trust."""

    def __init__(self, source: RecognitionSource) -> None:
        self._source = source

    def recognize(self, chain_id: int, address: bytes) -> Recognition:
        try:
            return _translate(self._source.lookup(chain_id, address), chain_id)
        except Exception as error:
            logger.warning("counterparty recognition unavailable",
                           extra={"error_type": type(error).__name__})
            return _UNAVAILABLE


def _translate(record: RecognitionRecord, chain_id: int) -> Recognition:
    if record.version != SUPPORTED_VERSION or record.chain_id != chain_id:
        return _UNAVAILABLE
    version: RecognitionRegistryVersion | None = record.registry_version
    registry = None if version is None else (int(version.trust_epoch), int(version.sequence))
    state, reason = str(record.state), str(record.reason)
    if state == "RECOGNIZED":
        label = record.display_label
        if not isinstance(label, str) or not label.strip() or len(label) > _MAX_LABEL:
            label = None  # reconhecido, mas sem rótulo utilizável: nada é inventado
        return Recognition(RecognitionStatus.KNOWN, label, registry)
    if state == "NOT_RECOGNIZED":
        status = RecognitionStatus.REVOKED if reason == "CHANNEL_REVOKED" \
            else RecognitionStatus.UNKNOWN
        return Recognition(status, None, registry)
    return Recognition(RecognitionStatus.UNAVAILABLE, None, registry)
