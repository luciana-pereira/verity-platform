import json
from pathlib import Path
from typing import Any

import pytest

from trust_core import (
    REGISTRY_PREFIX,
    EnvelopeError,
    b64url_decode,
    b64url_encode,
    document_hash,
    is_key_id,
    key_id,
    signing_input,
)
from trust_core.ed25519 import verify

VECTOR: dict[str, Any] = json.loads(
    (Path(__file__).resolve().parents[1] / "test-vectors" / "registry" / "v1"
     / "registry-document-basic.json").read_text(encoding="utf-8")
)
PUBLIC_KEY = bytes.fromhex(VECTOR["public_key_hex"])


def test_registry_vector_reproduces_signed_bytes_hash_and_key_id() -> None:
    signed = signing_input(VECTOR["prefix"], VECTOR["payload"])
    assert signed.hex() == VECTOR["signing_input_hex"]
    assert signed.startswith(b"VERITY-REGISTRY-v1\n{")
    assert document_hash(signed) == VECTOR["document_hash"]
    assert key_id(PUBLIC_KEY) == VECTOR["key_id"] == VECTOR["payload"]["key_id"]


def test_registry_vector_signature_verifies() -> None:
    signed = bytes.fromhex(VECTOR["signing_input_hex"])
    signature = b64url_decode(VECTOR["signature_b64url"])
    assert verify(PUBLIC_KEY, signed, signature)


def test_altered_payload_does_not_verify() -> None:
    payload = json.loads(json.dumps(VECTOR["payload"]))
    payload["entries"][2]["status"] = "ACTIVE"
    signature = b64url_decode(VECTOR["signature_b64url"])
    assert not verify(PUBLIC_KEY, signing_input(REGISTRY_PREFIX, payload), signature)


def test_signature_is_bound_to_domain_prefix() -> None:
    signature = b64url_decode(VECTOR["signature_b64url"])
    other = signing_input("VERITY-KEY-TRANSITION-v1", VECTOR["payload"])
    assert not verify(PUBLIC_KEY, other, signature)


@pytest.mark.parametrize("prefix", ["", "verity-registry-v1", "VERITY-REGISTRY-v0", "X\nY"])
def test_invalid_prefix_is_rejected(prefix: str) -> None:
    with pytest.raises(EnvelopeError):
        signing_input(prefix, {})


def test_key_id_format() -> None:
    assert is_key_id(VECTOR["key_id"])
    assert not is_key_id("ed25519:" + "A" * 32)
    with pytest.raises(EnvelopeError):
        key_id(b"\x00" * 31)


def test_b64url_round_trip_without_padding() -> None:
    data = bytes(range(64))
    encoded = b64url_encode(data)
    assert "=" not in encoded and "+" not in encoded and "/" not in encoded
    assert b64url_decode(encoded) == data


@pytest.mark.parametrize("text", ["AA==", "A", "AA+/", "AA AA", "AB"])
def test_b64url_rejects_padding_alphabet_and_non_canonical(text: str) -> None:
    # "AB" decodifica para o mesmo byte que "AA" com bits finais não zerados.
    with pytest.raises(EnvelopeError):
        b64url_decode(text)
