from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from trust_core.ed25519 import verify

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors
from verity.trust.application.ports import SourceUnavailableError
from verity.trust.application.registry_state import TrustRegistryState
from verity.trust.domain.model import SignedDocument, TrustAnchors, Watermark
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import parse_anchors, parse_signed_document
from verity.trust.domain.validation import ValidationParams

SIGNER = DocumentSigner()


@dataclass
class Sources:
    anchors: dict[str, Any] | None = field(default_factory=lambda: anchors(SIGNER))
    document: dict[str, Any] | None = None
    loads: int = 0

    def load_anchors(self) -> TrustAnchors:
        if self.anchors is None:
            raise SourceUnavailableError
        return parse_anchors(self.anchors)

    def load_document(self) -> SignedDocument:
        self.loads += 1
        if self.document is None:
            raise SourceUnavailableError
        return parse_signed_document(self.document)


@dataclass
class MemoryStore:
    marks: dict[tuple[str, int], Watermark] = field(default_factory=dict)
    rejections: list[tuple[ReasonCode, int, int]] = field(default_factory=list)

    def watermark(self, registry_id: str, trust_epoch: int) -> Watermark | None:
        return self.marks.get((registry_id, trust_epoch))

    def advance(self, mark: Watermark) -> bool:
        current = self.marks.get((mark.registry_id, mark.trust_epoch))
        if current is None or current.sequence < mark.sequence:
            self.marks[(mark.registry_id, mark.trust_epoch)] = mark
            return True
        return current == mark

    def report_rejection(self, reason: ReasonCode, registry_id: str, trust_epoch: int,
                         presented_sequence: int, high_water_mark: int) -> None:
        self.rejections.append((reason, presented_sequence, high_water_mark))


class _Anchors:
    def __init__(self, sources: Sources) -> None:
        self.load = sources.load_anchors


class _Documents:
    def __init__(self, sources: Sources) -> None:
        self.load = sources.load_document


def _state(sources: Sources, store: MemoryStore, clock: FixedClock) -> TrustRegistryState:
    return TrustRegistryState(_Anchors(sources), _Documents(sources), store, verify, clock,
                              ValidationParams(), timedelta(minutes=5))


def test_accepts_caches_for_ttl_and_advances_watermark() -> None:
    sources, store, clock = Sources(document=SIGNER.sign(SIGNER.payload(sequence=3))), \
        MemoryStore(), FixedClock(NOW)
    state = _state(sources, store, clock)
    assert state.current().document is not None
    clock.advance(299)
    assert state.current().document is not None
    assert sources.loads == 1
    clock.advance(2)  # 5 min + 1 s: obriga nova leitura
    assert state.current().document is not None
    assert sources.loads == 2
    assert store.marks[("verity-demo", 1)].sequence == 3


def test_cache_never_outlives_expires_at() -> None:
    sources = Sources(document=SIGNER.sign(SIGNER.payload(hours=1)))
    clock = FixedClock(NOW + timedelta(minutes=58))
    state = _state(sources, MemoryStore(), clock)
    assert state.current().document is not None
    clock.advance(120)  # 2 min depois: ainda no TTL, mas além de expires_at
    status = state.current()
    assert status.document is None
    assert status.reasons == (ReasonCode.CACHE_EXPIRED, ReasonCode.REGISTRY_EXPIRED)


def test_expired_cache_with_unavailable_source_is_cache_expired() -> None:
    sources = Sources(document=SIGNER.sign(SIGNER.payload()))
    clock = FixedClock(NOW)
    state = _state(sources, MemoryStore(), clock)
    assert state.current().document is not None
    sources.document = None
    clock.advance(301)
    status = state.current()
    assert status.document is None
    assert status.reasons == (ReasonCode.CACHE_EXPIRED, ReasonCode.REGISTRY_UNAVAILABLE)


def test_unavailable_sources_without_history() -> None:
    assert _state(Sources(), MemoryStore(), FixedClock(NOW)).current().reasons == (
        ReasonCode.REGISTRY_UNAVAILABLE,)
    no_anchors = Sources(anchors=None, document=SIGNER.sign(SIGNER.payload()))
    assert _state(no_anchors, MemoryStore(), FixedClock(NOW)).current().reasons == (
        ReasonCode.REGISTRY_UNAVAILABLE,)


def test_rollback_is_rejected_reported_once_and_watermark_kept() -> None:
    store, clock = MemoryStore(), FixedClock(NOW)
    sources = Sources(document=SIGNER.sign(SIGNER.payload(sequence=7)))
    state = _state(sources, store, clock)
    assert state.current().document is not None
    sources.document = SIGNER.sign(SIGNER.payload(sequence=6))
    for _ in range(3):
        clock.advance(301)
        status = state.current()
        assert status.document is None
        assert status.reasons == (ReasonCode.CACHE_EXPIRED, ReasonCode.ROLLBACK_DETECTED)
    assert store.marks[("verity-demo", 1)].sequence == 7
    assert store.rejections == [(ReasonCode.ROLLBACK_DETECTED, 6, 7)]


def test_new_epoch_resets_watermark_and_old_epoch_is_rejected() -> None:
    store, clock = MemoryStore(), FixedClock(NOW)
    sources = Sources(document=SIGNER.sign(SIGNER.payload(sequence=50)))
    assert _state(sources, store, clock).current().document is not None
    new_signer = DocumentSigner(epoch=2)
    sources.anchors = anchors(new_signer, epoch=2)
    sources.document = new_signer.sign(new_signer.payload(sequence=1))
    assert _state(sources, store, clock).current().document is not None
    sources.document = SIGNER.sign(SIGNER.payload(sequence=51))
    assert _state(sources, store, clock).current().reasons == (ReasonCode.KEY_UNKNOWN,)
