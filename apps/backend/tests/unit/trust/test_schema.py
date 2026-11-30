import copy
from typing import Any

import pytest

from tests.trust_support import DocumentSigner, anchors, entry
from verity.trust.domain.model import ChannelType, EntryStatus, KeyStatus
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import (
    SchemaError,
    consistency_problem,
    parse_anchors,
    parse_payload,
    parse_signed_document,
    parse_timestamp,
)

SIGNER = DocumentSigner()


def test_valid_payload_parses_all_entry_types() -> None:
    payload = parse_payload(SIGNER.payload())
    assert payload.sequence == 1
    assert {e.channel_type for e in payload.entries} == {
        ChannelType.URL_ORIGIN, ChannelType.DOMAIN, ChannelType.EMAIL, ChannelType.PHONE_TEST,
    }
    assert payload.entries[2].status is EntryStatus.REVOKED


def test_wallet_and_code_entries_are_accepted_by_schema() -> None:
    wallet = {**entry("w-1", "WALLET", "0x" + "ab" * 20), "chain_id": 31337}
    code = {**entry("c-1", "INSTITUTION_REFERENCE_CODE", "GLN2026"), "bound_channels": ["w-1"]}
    payload = parse_payload(SIGNER.payload(entries=[wallet, code]))
    assert payload.entries[0].chain_id == 31337
    assert payload.entries[1].bound_channels == ("w-1",)


def _mutate(path: list[Any], value: Any, *, delete: bool = False) -> dict[str, Any]:
    payload = copy.deepcopy(SIGNER.payload())
    target: Any = payload
    for key in path[:-1]:
        target = target[key]
    if delete:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return payload


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (["schema_version"], "2"),
        (["sequence"], 0),
        (["sequence"], True),
        (["sequence"], 1.0),
        (["trust_epoch"], "1"),
        (["issued_at"], "2026-11-28T12:00:00.000Z"),
        (["issued_at"], "2026-11-28T12:00:00+00:00"),
        (["not_before"], "2026-11-31T12:00:00Z"),
        (["expires_at"], "2026-11-28T12:00:00Z"),
        (["key_id"], "ed25519:XYZ"),
        (["previous_document_hash"], "ABC"),
        (["registry_id"], "../etc"),
        (["extra"], "field"),
        (["entries", 0, "channel_type"], "FAX"),
        (["entries", 0, "status"], "PAUSED"),
        (["entries", 0, "chain_id"], 1),
        (["entries", 0, "normalized_value"], ""),
        (["entries", 0, "expires_at"], "2026-11-28T11:00:00Z"),
    ],
)
def test_invalid_payload_is_rejected(path: list[Any], value: Any) -> None:
    with pytest.raises(SchemaError):
        parse_payload(_mutate(path, value))


def test_missing_field_is_rejected() -> None:
    with pytest.raises(SchemaError):
        parse_payload(_mutate(["entries"], None, delete=True))


def test_timestamp_is_strict_utc_seconds() -> None:
    assert parse_timestamp("2026-11-28T12:00:00Z").utcoffset() is not None
    for text in ("2026-11-28 12:00:00Z", "2026-11-28T12:00:00z", "2026-11-28T24:00:00Z"):
        with pytest.raises(SchemaError):
            parse_timestamp(text)


@pytest.mark.parametrize(
    ("entries", "reason"),
    [
        ([entry("a", "DOMAIN", "x.example"), entry("a", "DOMAIN", "y.example")],
         ReasonCode.SCHEMA_INVALID),
        ([entry("a", "DOMAIN", "x.example"), entry("b", "DOMAIN", "x.example")],
         ReasonCode.REVOCATION_STATE_INCONSISTENT),
        ([{**entry("c", "INSTITUTION_REFERENCE_CODE", "GLN1"), "bound_channels": ["zz"]}],
         ReasonCode.SCHEMA_INVALID),
    ],
)
def test_consistency_problems(entries: list[dict[str, Any]], reason: ReasonCode) -> None:
    assert consistency_problem(parse_payload(SIGNER.payload(entries=entries))) is reason


def test_revoked_and_new_active_entry_for_same_value_is_consistent() -> None:
    entries = [entry("a", "DOMAIN", "x.example", status="REVOKED"),
               entry("b", "DOMAIN", "x.example")]
    assert consistency_problem(parse_payload(SIGNER.payload(entries=entries))) is None


def test_signed_document_envelope_is_strict() -> None:
    document = SIGNER.sign(SIGNER.payload())
    assert parse_signed_document(document).key_id == SIGNER.key_id
    with pytest.raises(SchemaError):
        parse_signed_document({**document, "extra": 1})
    with pytest.raises(SchemaError):
        parse_signed_document({**document, "payload": []})


def test_anchors_parse_and_bind_key_id_to_public_key() -> None:
    other = DocumentSigner(status="REVOKED")
    parsed = parse_anchors(anchors(SIGNER, other))
    assert parsed.keys[SIGNER.key_id].status is KeyStatus.ACTIVE
    assert parsed.keys[other.key_id].status is KeyStatus.REVOKED
    forged = anchors(SIGNER)
    forged["keys"][0]["key_id"] = other.key_id
    with pytest.raises(SchemaError):
        parse_anchors(forged)
    with pytest.raises(SchemaError):
        parse_anchors({**anchors(SIGNER), "keys": []})
