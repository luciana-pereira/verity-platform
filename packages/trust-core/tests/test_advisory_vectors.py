"""Vetores `test-vectors/advisory/v1/` (ADR-0034, Etapa 1): bytes, hashes, assinaturas e casos.

A Etapa 1 confere esquema e assinatura. O campo `expected.later` dos casos só é conferido quanto ao
vocabulário: a decisão correspondente é das Etapas 3 a 5.
"""
import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from trust_core import (
    ADVISORY_KEY_AUTHORIZATION_PREFIX,
    ADVISORY_PREFIX,
    CanonicalizationError,
    b64url_decode,
    b64url_encode,
    document_hash,
    key_id,
    loads_strict,
    signing_input,
)
from trust_core import advisory as adv
from trust_core.ed25519 import verify

ROOT = Path(__file__).resolve().parents[1] / "test-vectors"
VECTORS = ROOT / "advisory" / "v1"
RFC = json.loads((ROOT / "ed25519" / "rfc8032-section-7.1.json").read_text(encoding="utf-8"))
RFC_KEYS = {t["name"]: t["public_key_hex"] for t in RFC["tests"]}


def load(name: str) -> Any:
    return json.loads((VECTORS / name).read_text(encoding="utf-8"))


SIGNED = {
    "authorization-basic.json": ADVISORY_KEY_AUTHORIZATION_PREFIX,
    "authorization-rotated-key.json": ADVISORY_KEY_AUTHORIZATION_PREFIX,
    "feed-01-basic.json": ADVISORY_PREFIX,
    "feed-02-update.json": ADVISORY_PREFIX,
    "feed-03-empty.json": ADVISORY_PREFIX,
    "feed-04-unicode.json": ADVISORY_PREFIX,
}
FEEDS = [name for name in SIGNED if name.startswith("feed-")]
SYNTHETIC = load("synthetic-key-ids.json")["keys"]
SYNTHETIC_IDS = {k["key_id"] for k in SYNTHETIC}
CASES = load("cases.json")["cases"]


def envelope_of(vector: dict[str, Any]) -> dict[str, Any]:
    return {"payload": vector["payload"], "key_id": vector["key_id"],
            "signature": vector["signature_b64url"]}


# --- vetores assinados ----------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(SIGNED))
def test_signed_vector_reproduces_bytes_hash_key_id_and_signature(name: str) -> None:
    vector = load(name)
    assert vector["prefix"] == SIGNED[name]
    signed = signing_input(vector["prefix"], vector["payload"])
    assert signed.hex() == vector["signing_input_hex"]
    assert signed.startswith(vector["prefix"].encode("ascii") + b"\n{")
    assert document_hash(signed) == vector["document_hash"]
    public = bytes.fromhex(vector["public_key_hex"])
    assert key_id(public) == vector["key_id"] == vector["payload"]["key_id"]
    assert verify(public, signed, b64url_decode(vector["signature_b64url"]))


@pytest.mark.parametrize("name", sorted(SIGNED))
def test_signed_vector_passes_the_structural_validation(name: str) -> None:
    vector = load(name)
    if SIGNED[name] == ADVISORY_PREFIX:
        adv.validate_feed_envelope(envelope_of(vector))
    else:
        adv.validate_authorization_envelope(envelope_of(vector))


@pytest.mark.parametrize("name", sorted(SIGNED))
def test_signature_does_not_cross_prefixes(name: str) -> None:
    vector = load(name)
    other = (ADVISORY_KEY_AUTHORIZATION_PREFIX if SIGNED[name] == ADVISORY_PREFIX
             else ADVISORY_PREFIX)
    assert not verify(bytes.fromhex(vector["public_key_hex"]),
                      signing_input(other, vector["payload"]),
                      b64url_decode(vector["signature_b64url"]))


def test_feeds_form_one_chain_in_the_test_environment() -> None:
    previous = ""
    for sequence, name in enumerate(FEEDS, start=1):
        payload = load(name)["payload"]
        assert payload["sequence"] == sequence
        assert payload["previous_document_hash"] == previous
        assert (payload["registry_id"], payload["environment"]) == ("verity-test", "TEST")
        previous = load(name)["document_hash"]


def test_unicode_feed_title_counts_code_points_not_utf16_units() -> None:
    title = load("feed-04-unicode.json")["payload"]["advisories"][0]["title"]
    assert len(title) == adv.TITLE_MAX
    assert len(title.encode("utf-16-le")) // 2 == 2 * adv.TITLE_MAX


def test_authorization_binds_the_registry_key_id_inside_the_payload() -> None:
    registry_key = load("registry-anchors.json")["anchors"]["keys"][0]
    for name in ("authorization-basic.json", "authorization-rotated-key.json"):
        vector = load(name)
        assert vector["payload"]["key_id"] == vector["key_id"] == registry_key["key_id"]
        assert vector["payload"]["advisory_key_id"] != registry_key["key_id"]
        public = b64url_decode(registry_key["public_key"])
        assert public.hex() == vector["public_key_hex"]


# --- âncoras e chaves sintéticas ------------------------------------------------------------


def test_anchor_files() -> None:
    advisory = load("advisory-anchors.json")["anchors"]
    adv.validate_anchors(advisory)
    assert advisory["authorizations"] == [envelope_of(load("authorization-basic.json")),
                                          envelope_of(load("authorization-rotated-key.json"))]
    assert [(k["key_id"], k["status"]) for k in advisory["keys"]] == [
        (key_id(bytes.fromhex(RFC_KEYS["TEST 2"])), "ACTIVE"),
        (key_id(bytes.fromhex(RFC_KEYS["TEST SHA(abc)"])), "RETIRED")]
    registry = load("registry-anchors.json")["anchors"]
    assert registry["registry_id"] == advisory["registry_id"] == "verity-test"
    assert registry["keys"] == [{"key_id": key_id(bytes.fromhex(RFC_KEYS["TEST 1"])),
                                 "public_key": b64url_encode(bytes.fromhex(RFC_KEYS["TEST 1"])),
                                 "status": "ACTIVE"}]


def test_synthetic_list_is_exactly_the_rfc8032_keys_and_only_for_test() -> None:
    assert {k["name"]: k["public_key_hex"] for k in SYNTHETIC} == RFC_KEYS
    for item in SYNTHETIC:
        assert item["key_id"] == key_id(bytes.fromhex(item["public_key_hex"]))
        assert item["class"] == "RFC8032_PUBLIC_SECRET"
        assert item["accepted_environments"] == ["TEST"]


def _walk(value: object) -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            found.append((key, item))
            found.extend(_walk(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_walk(item))
    return found


def test_every_key_in_every_vector_is_a_synthetic_rfc_key() -> None:
    hexes = set(RFC_KEYS.values())
    for path in sorted(VECTORS.glob("*.json")):
        for field, value in _walk(json.loads(path.read_text(encoding="utf-8"))):
            if field in {"key_id", "advisory_key_id"} and isinstance(value, str) \
                    and value.startswith("ed25519:") and re.fullmatch(r"ed25519:[0-9a-f]{32}",
                                                                      value):
                assert value in SYNTHETIC_IDS, (path.name, field)
            if field == "public_key_hex":
                assert value in hexes, (path.name, field)
            if field in {"public_key", "advisory_public_key"} and isinstance(value, str):
                try:
                    raw = b64url_decode(value)
                except ValueError:
                    continue
                if len(raw) == 32:
                    assert raw.hex() in hexes, (path.name, field)


def test_vector_files_are_ascii_without_hidden_characters() -> None:
    # Bidi, ZWJ e afins aparecem só escapados (\uXXXX): nada invisível chega à revisão.
    for path in sorted(VECTORS.glob("*.json")):
        path.read_bytes().decode("ascii")


def test_production_never_appears_as_accepted() -> None:
    for name in FEEDS:
        assert load(name)["payload"]["environment"] == "TEST"
    for case in CASES:
        payload = case.get("input", {})
        if isinstance(payload, dict):
            payload = payload.get("payload", payload)
        if isinstance(payload, dict) and payload.get("environment") == "PRODUCTION":
            assert case["expected"]["later"], case["id"]


def test_sources_lists_the_sha256_of_every_vector() -> None:
    sources = (VECTORS / "SOURCES.md").read_text(encoding="utf-8")
    listed = dict(re.findall(r"^([0-9a-f]{64})  (\S+\.json)$", sources, re.MULTILINE))
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
             for p in VECTORS.glob("*.json")}
    assert {name: digest for digest, name in listed.items()} == files


# --- casos ----------------------------------------------------------------------------------

VALIDATORS = {
    "feed": adv.validate_feed_envelope,
    "authorization": adv.validate_authorization_envelope,
    "anchors": adv.validate_anchors,
    "feed_payload": adv.validate_feed_payload,
    "authorization_payload": adv.validate_authorization_payload,
}


def schema_result(case: dict[str, Any]) -> tuple[str, object]:
    validator: Callable[[object], None]
    if case["kind"] == "feed_reference":
        document: object = envelope_of(load(case["input"]))
        validator = adv.validate_feed_envelope
    else:
        validator = VALIDATORS[case["kind"]]
        if "input_text" in case:
            try:
                document = loads_strict(case["input_text"])
            except CanonicalizationError:
                return adv.SCHEMA_INVALID, None
        else:
            document = case["input"]
    try:
        validator(document)
    except adv.AdvisoryFormatError as error:
        return error.code, None
    return "VALID", document


def test_case_ids_are_unique_and_cover_every_group() -> None:
    ids = [case["id"] for case in CASES]
    assert len(ids) == len(set(ids))
    groups = {case_id.split("-")[0] for case_id in ids}
    assert groups == {"sig", "pfx", "jcs", "env", "sch", "txt", "aut", "anc", "key", "seq"}


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_case(case: dict[str, Any]) -> None:
    expected = case["expected"]
    code, document = schema_result(case)
    assert code == expected["schema"]
    if expected["signature"] is not None:
        assert isinstance(document, dict)
        public = bytes.fromhex(case["public_key_hex"])
        assert public.hex() in RFC_KEYS.values()
        signed = signing_input(case["verify_prefix"], document["payload"])
        valid = verify(public, signed, b64url_decode(document["signature"]))
        assert valid == (expected["signature"] == "VALID")
    later = expected["later"]
    if later is None:
        assert expected["later_stage"] is None
    else:
        assert expected["later_stage"] in {3, 4, 5}
        assert set(later) <= adv.REASON_CODES


def test_non_canonical_text_gives_the_same_signed_bytes() -> None:
    case = next(c for c in CASES if c["id"] == "jcs-01")
    document = loads_strict(case["input_text"])
    assert isinstance(document, dict)
    feed = load("feed-01-basic.json")
    assert case["input_text"] != json.dumps(envelope_of(feed))
    assert signing_input(ADVISORY_PREFIX, document["payload"]).hex() == feed["signing_input_hex"]


def test_float_sequence_would_canonicalize_like_an_integer_so_the_schema_refuses_it() -> None:
    case = next(c for c in CASES if c["id"] == "jcs-04")
    document = loads_strict(case["input_text"])
    assert isinstance(document, dict)
    feed = load("feed-01-basic.json")
    # Mesmos bytes JCS e mesma assinatura: só o tipo no esquema distingue 1.0 de 1.
    assert signing_input(ADVISORY_PREFIX, document["payload"]).hex() == feed["signing_input_hex"]
    assert schema_result(case)[0] == adv.SCHEMA_INVALID
