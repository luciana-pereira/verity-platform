"""Validação estrutural de `trust_core.advisory` (ADR-0034, Etapa 1), com payloads montados aqui.

Os vetores assinados ficam em `test_advisory_vectors.py`. Nenhum teste aqui usa chave privada.
"""
import ast
import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from trust_core import (
    ADVISORY_KEY_AUTHORIZATION_PREFIX,
    ADVISORY_PREFIX,
    AUDIT_CHECKPOINT_PREFIX,
    REGISTRY_PREFIX,
    EnvelopeError,
    b64url_encode,
    key_id,
    signing_input,
)
from trust_core import advisory as adv

# Chaves públicas da RFC 8032 §7.1 (TEST 1 e TEST 2); só a parte pública.
REGISTRY_PUB = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
ADVISORY_PUB = bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
SIGNATURE = b64url_encode(bytes(64))  # formato apenas; nunca verifica
HASH = "ab" * 32


def advisory_item(advisory_id: object = "adv-001", **changes: object) -> dict[str, Any]:
    item: dict[str, Any] = {
        "advisory_id": advisory_id, "revision": 2, "status": "ACTIVE",
        "category": "FRAUD_CAMPAIGN", "severity": "HIGH",
        "published_at": "2026-12-07T10:00:00Z", "updated_at": "2026-12-07T11:00:00Z",
        "title": "Campanha sintética de mensagens falsas",
        "summary": "Linha 1.\nLinha 2.",
        "investor_guidance": ["Use só os canais oficiais."],
        "official_channel_refs": ["e-0001"],
        "incident_ref": "INC-2026-001",
        "history": [{"revision": 1, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE",
                     "note": "Publicação inicial."}],
    }
    item.update(changes)
    return item


def feed(**changes: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "1", "registry_id": "verity-test", "environment": "TEST",
        "trust_epoch": 1, "sequence": 1, "previous_document_hash": "",
        "issued_at": "2026-12-07T12:00:00Z", "not_before": "2026-12-07T12:00:00Z",
        "expires_at": "2026-12-10T12:00:00Z", "key_id": key_id(ADVISORY_PUB),
        "advisories": [advisory_item("adv-001"), advisory_item("adv-002")],
    }
    payload.update(changes)
    return payload


def authorization(**changes: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "1", "registry_id": "verity-test", "environment": "TEST",
        "key_id": key_id(REGISTRY_PUB), "registry_trust_epoch": 1, "advisory_trust_epoch": 1,
        "advisory_key_id": key_id(ADVISORY_PUB),
        "advisory_public_key": b64url_encode(ADVISORY_PUB), "purpose": "ADVISORY_SIGNING",
        "issued_at": "2026-12-07T12:00:00Z", "not_before": "2026-12-07T12:00:00Z",
    }
    payload.update(changes)
    return payload


def envelope(payload: dict[str, Any], **changes: object) -> dict[str, Any]:
    data: dict[str, Any] = {"payload": payload, "key_id": payload["key_id"],
                            "signature": SIGNATURE}
    data.update(changes)
    return data


def anchors(**changes: object) -> dict[str, Any]:
    data: dict[str, Any] = {
        "registry_id": "verity-test", "environment": "TEST", "trust_epoch": 1,
        "keys": [{"key_id": key_id(ADVISORY_PUB), "public_key": b64url_encode(ADVISORY_PUB),
                  "status": "ACTIVE"}],
        "authorizations": [envelope(authorization())],
    }
    data.update(changes)
    return data


def schema_error(check: Callable[[object], None], value: object) -> adv.AdvisoryFormatError:
    with pytest.raises(adv.AdvisoryFormatError) as raised:
        check(value)
    return raised.value


# --- prefixos -------------------------------------------------------------------------------


def test_advisory_prefixes_are_distinct_and_accepted_by_signing_input() -> None:
    assert ADVISORY_PREFIX == "VERITY-ADVISORY-v1"
    assert ADVISORY_KEY_AUTHORIZATION_PREFIX == "VERITY-ADVISORY-KEY-AUTHORIZATION-v1"
    prefixes = {ADVISORY_PREFIX, ADVISORY_KEY_AUTHORIZATION_PREFIX, REGISTRY_PREFIX,
                AUDIT_CHECKPOINT_PREFIX}
    assert len(prefixes) == 4
    for prefix in (ADVISORY_PREFIX, ADVISORY_KEY_AUTHORIZATION_PREFIX):
        assert signing_input(prefix, feed()).startswith(prefix.encode("ascii") + b"\n{")


def test_same_payload_gives_different_bytes_per_prefix() -> None:
    payload = feed()
    assert signing_input(ADVISORY_PREFIX, payload) != signing_input(REGISTRY_PREFIX, payload)


@pytest.mark.parametrize("prefix", ["verity-advisory-v1", "VERITY-ADVISORY-v0",
                                    "VERITY-ADVISORY", "VERITY-ADVISORY-v1\n"])
def test_malformed_advisory_prefix_is_refused(prefix: str) -> None:
    with pytest.raises(EnvelopeError):
        signing_input(prefix, feed())


# --- feed válido ----------------------------------------------------------------------------


def test_valid_feed_payload_and_envelope() -> None:
    adv.validate_feed_payload(feed())
    adv.validate_feed_envelope(envelope(feed()))


def test_empty_feed_and_feed_without_incident_ref_are_valid() -> None:
    adv.validate_feed_payload(feed(advisories=[]))
    item = advisory_item()
    del item["incident_ref"]
    adv.validate_feed_payload(feed(advisories=[item]))


def test_later_sequence_with_previous_hash_is_valid() -> None:
    adv.validate_feed_payload(feed(sequence=2, previous_document_hash=HASH))


def test_production_is_only_a_format_value_here() -> None:
    # A recusa de PRODUCTION é política do signer (Etapa 2) e do backend (Etapa 4).
    adv.validate_feed_payload(feed(environment="PRODUCTION"))


# --- feed inválido --------------------------------------------------------------------------

FEED_MUTATIONS: dict[str, Callable[[dict[str, Any]], None]] = {
    "campo desconhecido": lambda p: p.update(extra=1),
    "campo ausente": lambda p: p.pop("expires_at"),
    "schema_version 2": lambda p: p.update(schema_version="2"),
    "schema_version inteiro": lambda p: p.update(schema_version=1),
    "ambiente desconhecido": lambda p: p.update(environment="STAGING"),
    "ambiente minúsculo": lambda p: p.update(environment="test"),
    "sequence float": lambda p: p.update(sequence=1.0),
    "sequence bool": lambda p: p.update(sequence=True),
    "sequence zero": lambda p: p.update(sequence=0),
    "sequence acima de 2^53-1": lambda p: p.update(sequence=2**53),
    "trust_epoch texto": lambda p: p.update(trust_epoch="1"),
    "hash anterior na sequência 1": lambda p: p.update(previous_document_hash=HASH),
    "hash anterior vazio na sequência 2": lambda p: p.update(sequence=2),
    "hash anterior maiúsculo": lambda p: p.update(sequence=2, previous_document_hash="AB" * 32),
    "horário com fuso": lambda p: p.update(issued_at="2026-12-07T12:00:00+00:00"),
    "horário com fração": lambda p: p.update(issued_at="2026-12-07T12:00:00.5Z"),
    "horário impossível": lambda p: p.update(issued_at="2026-02-30T12:00:00Z"),
    "dígitos não ASCII": lambda p: p.update(issued_at="٢٠٢٦-12-07T12:00:00Z"),
    "vigência vazia": lambda p: p.update(expires_at=p["not_before"]),
    "vigência invertida": lambda p: p.update(expires_at="2026-12-06T12:00:00Z"),
    "key_id inválido": lambda p: p.update(key_id="ed25519:" + "A" * 32),
    "registry_id inválido": lambda p: p.update(registry_id="-verity"),
    "advisories não lista": lambda p: p.update(advisories={}),
    "51 comunicados": lambda p: p.update(
        advisories=[advisory_item(f"adv-{i:03d}") for i in range(51)]),
    "fora de ordem": lambda p: p.update(
        advisories=[advisory_item("adv-002"), advisory_item("adv-001")]),
    "advisory_id repetido": lambda p: p.update(
        advisories=[advisory_item("adv-001"), advisory_item("adv-001")]),
}


@pytest.mark.parametrize("mutation", sorted(FEED_MUTATIONS))
def test_invalid_feed_payload_is_refused(mutation: str) -> None:
    payload = feed()
    FEED_MUTATIONS[mutation](payload)
    assert schema_error(adv.validate_feed_payload, payload).code == adv.SCHEMA_INVALID


def test_fifty_advisories_is_the_limit() -> None:
    adv.validate_feed_payload(feed(advisories=[advisory_item(f"adv-{i:03d}")
                                               for i in range(50)]))


ITEM_MUTATIONS: dict[str, dict[str, object]] = {
    "advisory_id longo": {"advisory_id": "a" * 65},
    "advisory_id com espaço": {"advisory_id": "adv 1"},
    "revision zero": {"revision": 0},
    "status desconhecido": {"status": "RESOLVED"},
    "categoria desconhecida": {"category": "OTHER"},
    "severidade minúscula": {"severity": "high"},
    "updated_at antes de published_at": {"updated_at": "2026-12-07T09:00:00Z"},
    "title vazio": {"title": ""},
    "title não texto": {"title": 7},
    "summary longo": {"summary": "a" * 2001},
    "11 orientações": {"investor_guidance": ["ok"] * 11},
    "orientação longa": {"investor_guidance": ["a" * 301]},
    "orientação com LF": {"investor_guidance": ["a\nb"]},
    "11 canais": {"official_channel_refs": [f"e-{i}" for i in range(11)]},
    "canal como URL": {"official_channel_refs": ["https://glina.example"]},
    "incident_ref longo": {"incident_ref": "I" * 65},
    "incident_ref com barra": {"incident_ref": "INC/1"},
    "histórico com revisão atual": {"history": [
        {"revision": 2, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE", "note": "x"}]},
    "histórico fora de ordem": {"revision": 4, "history": [
        {"revision": 2, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE", "note": "x"},
        {"revision": 1, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE", "note": "x"}]},
    "histórico repetido": {"revision": 4, "history": [
        {"revision": 1, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE", "note": "x"},
        {"revision": 1, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE", "note": "x"}]},
    "histórico com campo extra": {"history": [
        {"revision": 1, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE", "note": "x",
         "by": "alguém"}]},
    "nota longa": {"history": [
        {"revision": 1, "updated_at": "2026-12-07T10:00:00Z", "status": "ACTIVE",
         "note": "a" * 301}]},
}


@pytest.mark.parametrize("mutation", sorted(ITEM_MUTATIONS))
def test_invalid_advisory_item_is_refused(mutation: str) -> None:
    payload = feed(advisories=[advisory_item(**ITEM_MUTATIONS[mutation])])
    assert schema_error(adv.validate_feed_payload, payload).code == adv.SCHEMA_INVALID


def test_unknown_item_field_is_refused_without_echoing_its_name() -> None:
    item = advisory_item()
    item["campo_secreto_xyz"] = "valor"
    error = schema_error(adv.validate_feed_payload, feed(advisories=[item]))
    assert error.path == "$.advisories[0]"
    assert "campo_secreto_xyz" not in str(error) and "valor" not in str(error)


# --- texto (D5) -----------------------------------------------------------------------------

REFUSED_CHARACTERS = [
    "\u0000", "\u0007", "\u0009", "\u000d", "\u001b", "\u007f", "\u0085", "\u009f",
    "\u061c", "\u200e", "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
    "\u2066", "\u2067", "\u2068", "\u2069", "\u2028", "\u2029", "\ufeff",
    "\ue000", "\U000f0000",  # uso privado
    "\u0378", "\U000e0080",  # não atribuídos
    "\ud800",  # surrogate isolado
]


@pytest.mark.parametrize("char", REFUSED_CHARACTERS, ids=lambda c: f"U+{ord(c):04X}")
def test_refused_characters_in_every_text_field(char: str) -> None:
    text = f"antes{char}depois"
    assert adv.text_problem(text, 300, allow_newline=True)
    for field in ("title", "summary"):
        payload = feed(advisories=[advisory_item(**{field: text})])
        assert schema_error(adv.validate_feed_payload, payload).code == adv.SCHEMA_INVALID
    payload = feed(advisories=[advisory_item(investor_guidance=[text])])
    schema_error(adv.validate_feed_payload, payload)


def test_newline_only_in_summary() -> None:
    assert not adv.text_problem("a\nb", 10, allow_newline=True)
    assert adv.text_problem("a\nb", 10)
    schema_error(adv.validate_feed_payload, feed(advisories=[advisory_item(title="a\nb")]))


def test_nfc_is_required_and_never_applied() -> None:
    decomposed, composed = "Comunicado e\u0301", "Comunicado \u00e9"
    assert adv.text_problem(decomposed, 160)
    assert not adv.text_problem(composed, 160)
    schema_error(adv.validate_feed_payload, feed(advisories=[advisory_item(title=decomposed)]))


def test_length_counts_code_points_not_utf16_units() -> None:
    lock = "\U0001f512"
    exact, over = lock * 160, lock * 161
    assert len(exact.encode("utf-16-le")) // 2 == 320  # `s.length` em JavaScript
    adv.validate_feed_payload(feed(advisories=[advisory_item(title=exact)]))
    schema_error(adv.validate_feed_payload, feed(advisories=[advisory_item(title=over)]))


@pytest.mark.parametrize("text", [
    "Valor < 100 e > 10; <b>negrito</b> é texto",  # `<` e `>` não são mecanismo de segurança
    "Equipe \U0001f469\u200d\U0001f4bb de plantão",  # ZWJ em emoji
    "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",  # ZWNJ em persa
    "Livraria B\u00fccher",
])
def test_accepted_texts(text: str) -> None:
    assert not adv.text_problem(text, 160)
    adv.validate_feed_payload(feed(advisories=[advisory_item(title=text)]))


# --- envelope -------------------------------------------------------------------------------

ENVELOPE_CASES: dict[str, tuple[Callable[[dict[str, Any]], None], str]] = {
    "campo extra": (lambda e: e.update(extra=1), adv.SCHEMA_INVALID),
    "sem assinatura": (lambda e: e.pop("signature"), adv.SCHEMA_INVALID),
    "key_id diferente do payload": (
        lambda e: e.update(key_id=key_id(REGISTRY_PUB)), adv.SCHEMA_INVALID),
    "payload não objeto": (lambda e: e.update(payload=[]), adv.SCHEMA_INVALID),
    "assinatura com padding": (lambda e: e.update(signature=SIGNATURE + "=="),
                               adv.SIGNATURE_INVALID),
    "assinatura de 63 bytes": (lambda e: e.update(signature=b64url_encode(bytes(63))),
                               adv.SIGNATURE_INVALID),
    "assinatura não canônica": (lambda e: e.update(signature=SIGNATURE[:-1] + "B"),
                                adv.SIGNATURE_INVALID),
    "assinatura não texto": (lambda e: e.update(signature=None), adv.SIGNATURE_INVALID),
}


@pytest.mark.parametrize("case", sorted(ENVELOPE_CASES))
def test_invalid_envelope(case: str) -> None:
    mutate, code = ENVELOPE_CASES[case]
    data = envelope(feed())
    mutate(data)
    assert schema_error(adv.validate_feed_envelope, data).code == code


def test_authorization_payload_is_not_a_feed_and_vice_versa() -> None:
    schema_error(adv.validate_feed_envelope, envelope(authorization()))
    schema_error(adv.validate_authorization_envelope, envelope(feed()))


# --- autorização (D12) ----------------------------------------------------------------------


def test_valid_authorization() -> None:
    adv.validate_authorization_payload(authorization())
    adv.validate_authorization_envelope(envelope(authorization()))


def test_authorization_envelope_key_id_must_match_the_signed_registry_key_id() -> None:
    data = envelope(authorization(), key_id=key_id(ADVISORY_PUB))
    assert schema_error(adv.validate_authorization_envelope, data).path == "$envelope.key_id"


AUTHORIZATION_MUTATIONS: dict[str, dict[str, object]] = {
    "sem key_id do registro": {"key_id": None},
    "key_id do registro inválido": {"key_id": "ed25519:xyz"},
    "advisory_key_id não confere com a chave": {"advisory_key_id": key_id(REGISTRY_PUB)},
    "autoautorização": {"advisory_key_id": key_id(REGISTRY_PUB),
                        "advisory_public_key": b64url_encode(REGISTRY_PUB)},
    "chave pública curta": {"advisory_public_key": b64url_encode(bytes(31))},
    "finalidade errada": {"purpose": "REGISTRY_SIGNING"},
    "época zero": {"advisory_trust_epoch": 0},
    "época do registro bool": {"registry_trust_epoch": True},
    "ambiente desconhecido": {"environment": "DEV"},
}


@pytest.mark.parametrize("mutation", sorted(AUTHORIZATION_MUTATIONS))
def test_invalid_authorization_payload(mutation: str) -> None:
    payload = authorization(**AUTHORIZATION_MUTATIONS[mutation])
    assert schema_error(adv.validate_authorization_payload, payload).code == adv.SCHEMA_INVALID


def test_authorization_unknown_or_missing_field() -> None:
    schema_error(adv.validate_authorization_payload, authorization(expires_at="x"))
    payload = authorization()
    del payload["key_id"]
    schema_error(adv.validate_authorization_payload, payload)


# --- âncoras --------------------------------------------------------------------------------


def test_valid_anchors() -> None:
    adv.validate_anchors(anchors())


ANCHOR_MUTATIONS: dict[str, Callable[[dict[str, Any]], None]] = {
    "campo extra": lambda a: a.update(extra=1),
    "sem chaves": lambda a: a.update(keys=[]),
    "key_id não confere com a chave": lambda a: a["keys"][0].update(
        key_id=key_id(REGISTRY_PUB)),
    "status desconhecido": lambda a: a["keys"][0].update(status="DISABLED"),
    "chave pública curta": lambda a: a["keys"][0].update(public_key=b64url_encode(bytes(31))),
    "chave repetida": lambda a: a["keys"].append(dict(a["keys"][0])),
    "autorização inválida": lambda a: a["authorizations"][0]["payload"].update(purpose="x"),
    "ambiente desconhecido": lambda a: a.update(environment="PROD"),
}


@pytest.mark.parametrize("mutation", sorted(ANCHOR_MUTATIONS))
def test_invalid_anchors(mutation: str) -> None:
    data = copy.deepcopy(anchors())
    ANCHOR_MUTATIONS[mutation](data)
    assert schema_error(adv.validate_anchors, data).code == adv.SCHEMA_INVALID


# --- fronteira ------------------------------------------------------------------------------


def test_registry_vector_is_not_an_advisory_feed() -> None:
    vector = json.loads((Path(__file__).resolve().parents[1] / "test-vectors" / "registry"
                         / "v1" / "registry-document-basic.json").read_text(encoding="utf-8"))
    schema_error(adv.validate_feed_payload, vector["payload"])


def test_advisory_module_uses_only_the_standard_library_and_trust_core() -> None:
    import sys

    source = Path(adv.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    for name in names:
        root = name.split(".")[0]
        assert root in sys.stdlib_module_names or name in {"trust_core.envelope",
                                                           "trust_core.jcs"}, name


def test_reason_codes_follow_the_advisory_namespace() -> None:
    assert all(code.startswith("ADVISORY_") for code in adv.REASON_CODES)
    assert len(adv.REASON_CODES) == 10
