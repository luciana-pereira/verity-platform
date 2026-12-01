"""UC-TR-07: obter, validar e manter o registro confiável (design §6, §6.1, §6.3).

Cache em memória até `min(aceito_em + TTL, expires_at)`; instância única (ADR-0004).
Expirado o cache, a próxima consulta tenta atualizar; se falhar, `CACHE_EXPIRED`.
"""

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import (
    RegistryDocumentSource,
    SourceUnavailableError,
    StateStoreUnavailableError,
    TrustAnchorSource,
    TrustStateStore,
)
from verity.trust.domain.model import AcceptedDocument, Watermark
from verity.trust.domain.ports import SignatureVerifierPort
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import SchemaError
from verity.trust.domain.validation import ValidationOutcome, ValidationParams, validate_document

logger = logging.getLogger(__name__)

_SECURITY_SIGNALS = frozenset({ReasonCode.ROLLBACK_DETECTED, ReasonCode.SEQUENCE_CONFLICT})


@dataclass(frozen=True)
class RegistryStatus:
    document: AcceptedDocument | None
    reasons: tuple[ReasonCode, ...] = ()


class TrustRegistryState:
    def __init__(
        self,
        anchors: TrustAnchorSource,
        documents: RegistryDocumentSource,
        store: TrustStateStore,
        verify_signature: SignatureVerifierPort,
        clock: ClockPort,
        params: ValidationParams,
        cache_ttl: timedelta,
    ) -> None:
        self._anchors = anchors
        self._documents = documents
        self._store = store
        self._verify = verify_signature
        self._clock = clock
        self._params = params
        self._ttl = cache_ttl
        self._lock = threading.Lock()
        self._cached: AcceptedDocument | None = None
        self._cache_until: datetime | None = None
        self._ever_accepted = False
        self._reported: set[tuple[str, str, int, int]] = set()

    def current(self) -> RegistryStatus:
        with self._lock:
            now = self._clock.now()
            if self._cached is not None and self._cache_until is not None \
                    and now < self._cache_until:
                return RegistryStatus(self._cached)
            self._cached = self._cache_until = None
            reason = self._refresh(now)
            if reason is None and self._cached is not None:
                return RegistryStatus(self._cached)
            reason = reason or ReasonCode.REGISTRY_UNAVAILABLE
            if self._ever_accepted:
                return RegistryStatus(None, (ReasonCode.CACHE_EXPIRED, reason))
            return RegistryStatus(None, (reason,))

    def _refresh(self, now: datetime) -> ReasonCode | None:
        """Devolve None quando um documento é aceito; caso contrário, o motivo."""
        try:
            anchors = self._anchors.load()
        except (SourceUnavailableError, SchemaError):
            logger.warning("trust anchors unavailable or invalid")
            return ReasonCode.REGISTRY_UNAVAILABLE
        try:
            document = self._documents.load()
        except SourceUnavailableError:
            return ReasonCode.REGISTRY_UNAVAILABLE
        except SchemaError:
            return ReasonCode.SCHEMA_INVALID
        try:
            for _attempt in range(2):
                mark = self._store.watermark(anchors.registry_id, anchors.trust_epoch)
                outcome = validate_document(document, anchors, now, mark, self._verify,
                                            self._params)
                if outcome.accepted is None:
                    self._signal(outcome, anchors.registry_id, anchors.trust_epoch, mark)
                    return outcome.reason or ReasonCode.REGISTRY_UNAVAILABLE
                payload = outcome.accepted.payload
                if self._store.advance(Watermark(payload.registry_id, payload.trust_epoch,
                                                 payload.sequence,
                                                 outcome.accepted.document_hash)):
                    self._accept(outcome.accepted, now)
                    return None
                # Outra atualização avançou a marca d'água: revalidar contra a nova marca.
        except StateStoreUnavailableError:
            # Fail closed: sem a marca d'água não há como recusar um rollback.
            logger.warning("trust state store unavailable")
            return ReasonCode.REGISTRY_UNAVAILABLE
        return ReasonCode.ROLLBACK_DETECTED

    def _accept(self, document: AcceptedDocument, now: datetime) -> None:
        self._cached = document
        self._cache_until = min(now + self._ttl, document.payload.expires_at)
        self._ever_accepted = True

    def _signal(self, outcome: ValidationOutcome, registry_id: str, trust_epoch: int,
                mark: Watermark | None) -> None:
        if outcome.reason not in _SECURITY_SIGNALS or outcome.presented_sequence is None \
                or mark is None:
            return
        key = (outcome.reason.value, registry_id, trust_epoch, outcome.presented_sequence)
        if key in self._reported:  # um registro por documento rejeitado, por processo
            return
        self._store.report_rejection(outcome.reason, registry_id, trust_epoch,
                                     outcome.presented_sequence, mark.sequence)
        self._reported.add(key)
