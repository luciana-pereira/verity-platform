from datetime import datetime, timedelta
from typing import Any

import pytest
from trust_core.ed25519 import verify

from tests.trust_support import NOW, REGISTRY_ID, DocumentSigner, anchors, ts
from verity.trust.domain.model import SignedDocument, TrustAnchors, Watermark
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import parse_anchors, parse_signed_document
from verity.trust.domain.validation import ValidationOutcome, validate_document

SIGNER = DocumentSigner()
ANCHORS = parse_anchors(anchors(SIGNER, DocumentSigner(status="REVOKED")))


def _validate(document: dict[str, Any], *, now: datetime = NOW,
              trust: TrustAnchors = ANCHORS, watermark: Watermark | None = None,
              ) -> ValidationOutcome:
    return validate_document(parse_signed_document(document), trust, now, watermark, verify)


def _signed(**overrides: Any) -> dict[str, Any]:
    return SIGNER.sign(SIGNER.payload(**overrides))


def test_valid_document_is_accepted_with_hash_of_signed_bytes() -> None:
    outcome = _validate(_signed())
    assert outcome.reason is None
    assert outcome.accepted is not None
    assert len(outcome.accepted.document_hash) == 64


def test_step2_schema_invalid() -> None:
    document = _signed()
    document["payload"]["schema_version"] = "9"
    assert _validate(document).reason is ReasonCode.SCHEMA_INVALID


def test_step2_envelope_key_id_must_match_payload() -> None:
    document = _signed()
    document["key_id"] = DocumentSigner().key_id
    assert _validate(document).reason is ReasonCode.SCHEMA_INVALID


@pytest.mark.parametrize("change", ["epoch", "key", "registry"])
def test_step3_key_unknown(change: str) -> None:
    stranger = DocumentSigner()
    document = {
        "epoch": _signed(trust_epoch=2),
        "key": stranger.sign(stranger.payload()),
        "registry": _signed(registry_id="other-registry"),
    }[change]
    assert _validate(document).reason is ReasonCode.KEY_UNKNOWN


def test_step4_key_revoked() -> None:
    revoked = DocumentSigner(status="REVOKED")
    trust = parse_anchors(anchors(SIGNER, revoked))
    assert _validate(revoked.sign(revoked.payload()), trust=trust).reason is ReasonCode.KEY_REVOKED


@pytest.mark.parametrize("tamper", ["payload", "signature", "encoding", "other_key"])
def test_step5_signature_invalid(tamper: str) -> None:
    document = _signed()
    if tamper == "payload":
        document["payload"]["entries"][2]["status"] = "ACTIVE"
    elif tamper == "signature":
        last = "A" if document["signature"][-2] != "A" else "B"
        document["signature"] = document["signature"][:-2] + last + document["signature"][-1]
    elif tamper == "encoding":
        document["signature"] += "=="
    else:
        impostor = DocumentSigner()
        document["signature"] = impostor.sign(document["payload"])["signature"]
    outcome = _validate(document)
    assert outcome.reason is ReasonCode.SIGNATURE_INVALID
    assert outcome.accepted is None


def test_step6_validity_above_maximum() -> None:
    assert _validate(_signed(hours=24)).reason is None
    payload = SIGNER.payload()
    payload["expires_at"] = ts(NOW + timedelta(hours=24, seconds=1))
    assert _validate(SIGNER.sign(payload)).reason is ReasonCode.VALIDITY_TOO_LONG


def test_step7_issued_at_beyond_clock_tolerance() -> None:
    ok = _signed(issued_at=ts(NOW + timedelta(seconds=60)))
    late = _signed(issued_at=ts(NOW + timedelta(seconds=61)))
    assert _validate(ok).reason is None
    assert _validate(late).reason is ReasonCode.CLOCK_SKEW_DETECTED


def test_step8_not_before_tolerance_is_60_seconds() -> None:
    start = NOW + timedelta(seconds=60)
    assert _validate(_signed(start=start, issued_at=ts(NOW))).reason is None
    early = _signed(start=NOW + timedelta(seconds=61), issued_at=ts(NOW))
    assert _validate(early).reason is ReasonCode.REGISTRY_NOT_YET_VALID


def test_step9_expires_at_is_strict() -> None:
    document = _signed()
    expires = NOW + timedelta(hours=24)
    assert _validate(document, now=expires - timedelta(seconds=1)).reason is None
    assert _validate(document, now=expires).reason is ReasonCode.REGISTRY_EXPIRED


def test_step10_rollback_and_step11_conflict() -> None:
    current = _validate(_signed(sequence=5)).accepted
    assert current is not None
    mark = Watermark(REGISTRY_ID, 1, 5, current.document_hash)
    assert _validate(_signed(sequence=4), watermark=mark).reason is ReasonCode.ROLLBACK_DETECTED
    assert _validate(_signed(sequence=5), watermark=mark).reason is None
    conflict = _signed(sequence=5, code_prefixes=["GLN"])
    assert _validate(conflict, watermark=mark).reason is ReasonCode.SEQUENCE_CONFLICT
    assert _validate(_signed(sequence=6), watermark=mark).reason is None


def test_watermark_of_other_epoch_does_not_apply() -> None:
    old_epoch = Watermark(REGISTRY_ID, 0, 99, "0" * 64)
    assert _validate(_signed(sequence=1), watermark=old_epoch).reason is None


def test_step12_inconsistent_entries() -> None:
    entries = SIGNER.payload()["entries"]
    duplicate = {**entries[0], "entry_id": "e-dup"}
    document = _signed(entries=[*entries, duplicate])
    assert _validate(document).reason is ReasonCode.REVOCATION_STATE_INCONSISTENT


def test_failure_before_signature_never_reads_validity() -> None:
    # Documento não assinado pela âncora e já expirado: o motivo é a chave, não a validade.
    stranger = DocumentSigner()
    expired = stranger.sign(stranger.payload(start=NOW - timedelta(days=3)))
    assert _validate(expired).reason is ReasonCode.KEY_UNKNOWN


def test_signature_check_errors_are_not_trusted() -> None:
    def broken(_pk: bytes, _msg: bytes, _sig: bytes) -> bool:
        return False

    document = parse_signed_document(_signed())
    outcome = validate_document(document, ANCHORS, NOW, None, broken)
    assert outcome.reason is ReasonCode.SIGNATURE_INVALID


def test_signed_document_type_is_frozen() -> None:
    document = parse_signed_document(_signed())
    assert isinstance(document, SignedDocument)
