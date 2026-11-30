from datetime import timedelta

import pytest
from trust_core.ed25519 import verify

from tests.trust_support import NOW, DocumentSigner, anchors, entry
from verity.trust.domain.model import AcceptedDocument, ChannelType, NormalizedIdentifier
from verity.trust.domain.policy import NEXT_SAFE_ACTION, decide, unable
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.schema import parse_anchors, parse_signed_document
from verity.trust.domain.validation import validate_document

SIGNER = DocumentSigner()
LATER = NOW + timedelta(hours=2)
ENTRIES = [
    entry("a", "DOMAIN", "active.example"),
    entry("b", "DOMAIN", "revoked.example", status="REVOKED"),
    entry("c", "DOMAIN", "expired.example", hours=1),
    entry("d", "DOMAIN", "future.example", start=NOW + timedelta(hours=3), hours=4),
    entry("e", "DOMAIN", "reissued.example", status="REVOKED"),
    entry("f", "DOMAIN", "reissued.example"),
    entry("g", "EMAIL", "x@active.example"),
]


def _document() -> AcceptedDocument:
    outcome = validate_document(
        parse_signed_document(SIGNER.sign(SIGNER.payload(entries=ENTRIES))),
        parse_anchors(anchors(SIGNER)), LATER, None, verify,
    )
    assert outcome.accepted is not None
    return outcome.accepted


DOCUMENT = _document()


@pytest.mark.parametrize(
    ("channel", "value", "state", "reason"),
    [
        (ChannelType.DOMAIN, "active.example", VerificationState.RECOGNIZED,
         ReasonCode.EXACT_MATCH),
        (ChannelType.DOMAIN, "absent.example", VerificationState.NOT_RECOGNIZED,
         ReasonCode.NO_MATCH),
        (ChannelType.DOMAIN, "revoked.example", VerificationState.NOT_RECOGNIZED,
         ReasonCode.CHANNEL_REVOKED),
        (ChannelType.DOMAIN, "expired.example", VerificationState.NOT_RECOGNIZED,
         ReasonCode.ENTRY_EXPIRED),
        (ChannelType.DOMAIN, "future.example", VerificationState.NOT_RECOGNIZED,
         ReasonCode.ENTRY_NOT_YET_VALID),
        (ChannelType.DOMAIN, "reissued.example", VerificationState.RECOGNIZED,
         ReasonCode.EXACT_MATCH),
        # Mesmo valor com outro tipo não corresponde (I-TR-11).
        (ChannelType.URL_ORIGIN, "active.example", VerificationState.NOT_RECOGNIZED,
         ReasonCode.NO_MATCH),
        (ChannelType.DOMAIN, "sub.active.example", VerificationState.NOT_RECOGNIZED,
         ReasonCode.NO_MATCH),
    ],
)
def test_state_table(channel: ChannelType, value: str, state: VerificationState,
                     reason: ReasonCode) -> None:
    result = decide(DOCUMENT, NormalizedIdentifier(channel, value), LATER)
    assert (result.state, result.reason_codes) == (state, (reason,))
    assert result.registry_version is not None
    assert (result.registry_version.trust_epoch, result.registry_version.sequence) == (1, 1)
    assert result.checked_at == LATER


def test_unable_has_no_positive_state() -> None:
    result = unable((ReasonCode.SIGNATURE_INVALID,), LATER)
    assert result.state is VerificationState.UNABLE_TO_CONFIRM
    assert result.registry_version is None


@pytest.mark.parametrize("state", list(VerificationState))
def test_guidance_never_asserts_fraud_and_asks_independent_confirmation(
    state: VerificationState,
) -> None:
    text = NEXT_SAFE_ACTION[state].lower()
    assert not any(word in text for word in ("fraude", "golpe", "falso", "falsa", "scam"))
    if state is not VerificationState.RECOGNIZED:
        assert "independente" in text
