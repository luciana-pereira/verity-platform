"""Portas da aplicação Trust (DR-02). Implementações em `verity.trust.infrastructure`."""

from typing import Protocol

from verity.trust.domain.model import SignedDocument, TrustAnchors, Watermark
from verity.trust.domain.reason_codes import ReasonCode, VerificationState


class SourceUnavailableError(Exception):
    """Fonte de âncoras ou documento inacessível ou ilegível."""


class StateStoreUnavailableError(Exception):
    """Armazenamento da marca d'água inacessível (ex.: banco fora do ar).

    Sem ele não é possível garantir o anti-rollback; o registro passa a "indisponível".
    """


class TrustAnchorSource(Protocol):
    def load(self) -> TrustAnchors: ...


class RegistryDocumentSource(Protocol):
    def load(self) -> SignedDocument: ...


class TrustStateStore(Protocol):
    def watermark(self, registry_id: str, trust_epoch: int) -> Watermark | None: ...

    def advance(self, mark: Watermark) -> bool:
        """Grava a marca se for maior (ou igual com mesmo hash). False se outra for maior."""
        ...

    def report_rejection(self, reason: ReasonCode, registry_id: str, trust_epoch: int,
                         presented_sequence: int, high_water_mark: int) -> None:
        """Auditoria e, para rollback, evento `RollbackDetected`, na mesma transação."""
        ...


class VerificationCounter(Protocol):
    def record(self, state: VerificationState, primary_reason: ReasonCode) -> None: ...
