#!/usr/bin/env python3
"""Gera os vetores `packages/trust-core/test-vectors/advisory/v1/` (ADR-0034, Etapa 1, decisão D3).

Só assina com as quatro chaves de teste da RFC 8032 §7.1 (TEST 1, TEST 2, TEST 3 e TEST SHA(abc)),
cujas sementes são públicas na própria RFC. Nenhuma outra chave é aceita:
- este arquivo guarda só as quatro chaves PÚBLICAS; nenhuma semente fica no repositório;
- as sementes entram só por pipe na entrada padrão, em JSON `{"TEST 1": "<64 hex>", ...}`, com
  exatamente esses quatro nomes. Terminal interativo, argumento e variável de ambiente não são
  aceitos;
- antes de qualquer assinatura, a chave pública derivada de cada semente precisa ser igual à da
  RFC para aquele nome. Qualquer diferença encerra sem gerar nada. Assim não há como usar este
  gerador com uma chave institucional;
- nenhuma semente, chave derivada ou trecho da entrada aparece em saída, erro, log ou arquivo.

Uso (ambiente do backend, sementes num arquivo fora do repositório, apagado depois):
    cd apps/backend && PYTHONPATH=src:../../packages/trust-core/src uv run --frozen \
        python ../../scripts/generate-advisory-vectors.py \
        --output ../../packages/trust-core/test-vectors/advisory/v1 < /caminho/fora/sementes.json
    ... --check   # recalcula em memória e compara com os arquivos publicados; não grava nada

Vetor publicado nunca muda: um arquivo existente com bytes diferentes encerra sem gravar nada.
Ed25519 é determinístico: rodar de novo com as mesmas sementes gera bytes idênticos.

Códigos de saída: 0 ok; 1 recusado (semente, saída ou vetor divergente); 2 uso inválido.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final, TextIO

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from trust_core import (
    ADVISORY_KEY_AUTHORIZATION_PREFIX,
    ADVISORY_PREFIX,
    REGISTRY_PREFIX,
    b64url_encode,
    document_hash,
    key_id,
    signing_input,
)
from trust_core import advisory as adv

REPO: Final = Path(__file__).resolve().parents[1]
OUTPUT_DIR: Final = REPO / "packages" / "trust-core" / "test-vectors" / "advisory" / "v1"
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
MAX_INPUT_BYTES: Final = 4096

# Chaves públicas da RFC 8032 §7.1 (as mesmas de test-vectors/ed25519/rfc8032-section-7.1.json).
ALLOWED_PUBLIC_KEYS: Final[dict[str, str]] = {
    "TEST 1": "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
    "TEST 2": "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
    "TEST 3": "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
    "TEST SHA(abc)": "ec172b93ad5e563bf4932c70e1245034c35467ef2efd4d64ebf819683467e2bf",
}
_SEED: Final = re.compile(r"[0-9a-f]{64}")

REGISTRY_KEY, ADVISORY_KEY, FOREIGN_KEY, ROTATED_KEY = (
    "TEST 1", "TEST 2", "TEST 3", "TEST SHA(abc)")
ROLES: Final = {
    REGISTRY_KEY: "chave do registro de teste; assina as autorizações",
    ADVISORY_KEY: "chave de comunicados ACTIVE",
    ROTATED_KEY: "segunda chave de comunicados (RETIRED nas âncoras; REVOKED num caso)",
    FOREIGN_KEY: "chave estranha: fora das âncoras; também faz o papel de chave de auditoria",
}
REGISTRY_ID: Final = "verity-test"
T0: Final = "2026-12-07T12:00:00Z"
T0_EXPIRES: Final = "2026-12-10T12:00:00Z"  # 72 h (P-ADV-01)

Sign = Callable[[str, bytes], bytes]


class GeneratorError(Exception):
    """Recusa. A mensagem nunca contém semente, chave derivada nem trecho da entrada."""


def read_seeds(stream: TextIO) -> dict[str, bytes]:
    if stream.isatty():
        raise GeneratorError("as sementes só entram por pipe na entrada padrão")
    raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise GeneratorError("entrada grande demais")
    try:
        data = json.loads(raw)
    except ValueError:
        raise GeneratorError("a entrada não é JSON") from None
    if not isinstance(data, dict) or set(data) != set(ALLOWED_PUBLIC_KEYS):
        raise GeneratorError("a entrada precisa ter exatamente as quatro sementes da RFC 8032 "
                             "§7.1: " + ", ".join(sorted(ALLOWED_PUBLIC_KEYS)))
    seeds: dict[str, bytes] = {}
    for name in sorted(ALLOWED_PUBLIC_KEYS):
        value = data[name]
        if not isinstance(value, str) or not _SEED.fullmatch(value):
            raise GeneratorError(f"semente não permitida para {name}")
        seed = bytes.fromhex(value)
        public = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes_raw()
        if public.hex() != ALLOWED_PUBLIC_KEYS[name]:
            raise GeneratorError(f"semente não permitida para {name}")
        seeds[name] = seed
    return seeds


def signer_from(seeds: dict[str, bytes]) -> Sign:
    keys = {name: Ed25519PrivateKey.from_private_bytes(seed) for name, seed in seeds.items()}

    def sign(name: str, message: bytes) -> bytes:
        return keys[name].sign(message)

    return sign


def resolve_output(path: str) -> Path:
    if Path(path).resolve() != OUTPUT_DIR.resolve():
        raise GeneratorError("a saída só pode ser packages/trust-core/test-vectors/advisory/v1")
    return OUTPUT_DIR


def plan_writes(output: Path, files: dict[str, bytes]) -> list[str]:
    """Nomes a gravar. Arquivo existente com bytes diferentes encerra sem gravar nada."""
    pending: list[str] = []
    for name, content in sorted(files.items()):
        target = output / name
        if target.is_symlink():
            raise GeneratorError(f"{name} é link simbólico")
        if target.exists():
            if target.read_bytes() != content:
                raise GeneratorError(f"{name} já publicado com conteúdo diferente; vetor "
                                     "publicado não muda")
            continue
        pending.append(name)
    return pending


def _write_new(path: Path, content: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)


# --- construção dos vetores -----------------------------------------------------------------


def _public(name: str) -> bytes:
    return bytes.fromhex(ALLOWED_PUBLIC_KEYS[name])


def _kid(name: str) -> str:
    return key_id(_public(name))


def _signed(sign: Sign, description: str, prefix: str, signer: str,
            payload: dict[str, Any]) -> dict[str, Any]:
    message = signing_input(prefix, payload)
    return {
        "description": description, "prefix": prefix,
        "public_key_hex": ALLOWED_PUBLIC_KEYS[signer], "key_id": _kid(signer),
        "payload": payload, "signing_input_hex": message.hex(),
        "document_hash": document_hash(message),
        "signature_b64url": b64url_encode(sign(signer, message)),
    }


def _envelope(vector: dict[str, Any]) -> dict[str, Any]:
    return {"payload": copy.deepcopy(vector["payload"]), "key_id": vector["key_id"],
            "signature": vector["signature_b64url"]}


def _sign_envelope(sign: Sign, prefix: str, signer: str, payload: dict[str, Any],
                   key: str | None = None) -> dict[str, Any]:
    signature = sign(signer, signing_input(prefix, payload))
    return {"payload": payload, "key_id": key or payload["key_id"],
            "signature": b64url_encode(signature)}


def _authorization(advisory_key: str, **changes: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "1", "registry_id": REGISTRY_ID, "environment": "TEST",
        "key_id": _kid(REGISTRY_KEY), "registry_trust_epoch": 1, "advisory_trust_epoch": 1,
        "advisory_key_id": _kid(advisory_key),
        "advisory_public_key": b64url_encode(_public(advisory_key)),
        "purpose": "ADVISORY_SIGNING", "issued_at": T0, "not_before": T0,
    }
    payload.update(changes)
    return payload


def _history(*entries: tuple[int, str, str, str]) -> list[dict[str, Any]]:
    return [{"revision": r, "updated_at": t, "status": s, "note": n} for r, t, s, n in entries]


def _item(advisory_id: str, **fields: object) -> dict[str, Any]:
    item: dict[str, Any] = {"advisory_id": advisory_id}
    item.update(fields)
    return item


def _feed(sequence: int, previous: str, advisories: list[dict[str, Any]], *,
          issued: str = T0, expires: str = T0_EXPIRES, signer: str = ADVISORY_KEY,
          **changes: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "1", "registry_id": REGISTRY_ID, "environment": "TEST",
        "trust_epoch": 1, "sequence": sequence, "previous_document_hash": previous,
        "issued_at": issued, "not_before": issued, "expires_at": expires,
        "key_id": _kid(signer), "advisories": advisories,
    }
    payload.update(changes)
    return payload


FRAUD_V1: Final[dict[str, Any]] = _item(
    "adv-2026-001", revision=1, status="ACTIVE", category="FRAUD_CAMPAIGN", severity="HIGH",
    published_at="2026-12-07T10:00:00Z", updated_at="2026-12-07T10:00:00Z",
    title="Campanha de mensagens falsas em nome da instituição (sintético)",
    summary=("Mensagens sintéticas pedem transferência para uma carteira desconhecida.\n"
             "A instituição não pede transferências por mensagem."),
    investor_guidance=["Não transfira valores pedidos por mensagem.",
                       "Confira o canal na verificação de links antes de responder."],
    official_channel_refs=["e-0001", "e-0002"], incident_ref="INC-2026-001", history=[])
OUTAGE_V2: Final[dict[str, Any]] = _item(
    "adv-2026-002", revision=2, status="CONTAINED", category="SERVICE_UNAVAILABILITY",
    severity="MEDIUM", published_at="2026-12-07T08:00:00Z", updated_at="2026-12-07T09:30:00Z",
    title="Indisponibilidade parcial do portal (sintético)",
    summary="O portal sintético ficou lento entre 08h e 09h. O acesso foi normalizado.",
    investor_guidance=["Use somente o endereço oficial do portal."],
    official_channel_refs=["e-0001"],
    history=_history((1, "2026-12-07T08:00:00Z", "ACTIVE", "Lentidão detectada.")))


def build_vectors(sign: Sign) -> dict[str, bytes]:
    files: dict[str, Any] = {}

    def anchor_key(name: str, status: str) -> dict[str, str]:
        return {"key_id": _kid(name), "public_key": b64url_encode(_public(name)),
                "status": status}

    files["synthetic-key-ids.json"] = {
        "description": "Chaves dos vetores de comunicados: as quatro chaves de teste da RFC 8032 "
                       "§7.1. As sementes são públicas na RFC; qualquer pessoa pode assinar com "
                       "elas. Aceitas só no ambiente TEST; nunca em HOMOLOGATION ou PRODUCTION.",
        "keys": [{"name": name, "role": ROLES[name], "key_id": _kid(name),
                  "public_key_hex": ALLOWED_PUBLIC_KEYS[name], "class": "RFC8032_PUBLIC_SECRET",
                  "accepted_environments": ["TEST"]} for name in sorted(ALLOWED_PUBLIC_KEYS)],
    }
    files["registry-anchors.json"] = {
        "description": "Âncoras do registro de teste (formato de deploy/registry/anchors.json).",
        "anchors": {"registry_id": REGISTRY_ID, "trust_epoch": 1,
                    "keys": [anchor_key(REGISTRY_KEY, "ACTIVE")]},
    }

    auth_main = _signed(sign, "Autorização da chave de comunicados TEST 2 pela chave do "
                        "registro TEST 1 (D12: key_id do registro dentro do payload).",
                        ADVISORY_KEY_AUTHORIZATION_PREFIX, REGISTRY_KEY,
                        _authorization(ADVISORY_KEY))
    auth_rotated = _signed(sign, "Autorização da segunda chave de comunicados (TEST SHA(abc)) "
                           "pela chave do registro TEST 1.",
                           ADVISORY_KEY_AUTHORIZATION_PREFIX, REGISTRY_KEY,
                           _authorization(ROTATED_KEY))
    files["authorization-basic.json"] = auth_main
    files["authorization-rotated-key.json"] = auth_rotated
    advisory_anchors = {
        "registry_id": REGISTRY_ID, "environment": "TEST", "trust_epoch": 1,
        "keys": [anchor_key(ADVISORY_KEY, "ACTIVE"), anchor_key(ROTATED_KEY, "RETIRED")],
        "authorizations": [_envelope(auth_main), _envelope(auth_rotated)],
    }
    files["advisory-anchors.json"] = {
        "description": "Âncoras de comunicados de teste: TEST 2 ACTIVE, TEST SHA(abc) RETIRED, "
                       "cada uma com autorização assinada pela chave do registro.",
        "anchors": advisory_anchors,
    }

    feed1 = _signed(sign, "Feed 1: dois comunicados (ativo e contido).", ADVISORY_PREFIX,
                    ADVISORY_KEY, _feed(1, "", [FRAUD_V1, OUTAGE_V2]))
    fraud_v2 = dict(FRAUD_V1, revision=2, status="CONTAINED", updated_at="2026-12-07T17:00:00Z",
                    history=_history((1, "2026-12-07T10:00:00Z", "ACTIVE",
                                      "Publicação inicial.")))
    outage_v3 = dict(OUTAGE_V2, revision=3, status="CLOSED", updated_at="2026-12-07T16:00:00Z",
                     history=_history((1, "2026-12-07T08:00:00Z", "ACTIVE", "Lentidão detectada."),
                                      (2, "2026-12-07T09:30:00Z", "CONTAINED",
                                       "Acesso normalizado.")))
    feed2 = _signed(sign, "Feed 2: atualiza os dois comunicados; encadeado ao feed 1.",
                    ADVISORY_PREFIX, ADVISORY_KEY,
                    _feed(2, feed1["document_hash"], [fraud_v2, outage_v3],
                          issued="2026-12-07T18:00:00Z", expires="2026-12-10T18:00:00Z"))
    feed3 = _signed(sign, "Feed 3: sem comunicados; encadeado ao feed 2.", ADVISORY_PREFIX,
                    ADVISORY_KEY, _feed(3, feed2["document_hash"], [],
                                        issued="2026-12-08T12:00:00Z",
                                        expires="2026-12-11T12:00:00Z"))
    unicode_item = _item(
        "adv-2026-003", revision=1, status="ACTIVE", category="SECURITY_ALERT", severity="LOW",
        published_at="2026-12-08T13:00:00Z", updated_at="2026-12-08T13:00:00Z",
        title="\U0001f512" * 160,
        summary=("Comunicado \u00e9 texto simples. Valor < 100 e > 10; <b>isto</b> \u00e9 "
                 "texto.\nEquipe \U0001f469\u200d\U0001f4bb de plant\u00e3o. "
                 "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645. Livraria B\u00fccher."),
        investor_guidance=["Confira sempre o endereço exato."], official_channel_refs=[],
        history=[])
    feed4 = _signed(sign, "Feed 4: limites de texto (D5). title com 160 pontos de código "
                    "(320 unidades UTF-16), NFC, ZWJ, ZWNJ, < e > como texto; encadeado ao "
                    "feed 3.", ADVISORY_PREFIX, ADVISORY_KEY,
                    _feed(4, feed3["document_hash"], [unicode_item],
                          issued="2026-12-08T13:00:00Z", expires="2026-12-11T13:00:00Z"))
    files["feed-01-basic.json"] = feed1
    files["feed-02-update.json"] = feed2
    files["feed-03-empty.json"] = feed3
    files["feed-04-unicode.json"] = feed4

    files["cases.json"] = {
        "description": (
            "Casos derivados. `expected.schema`: VALID ou código; `expected.signature`: VALID, "
            "INVALID ou null (não se aplica); `expected.later`: códigos esperados numa etapa "
            "posterior (`expected.later_stage`), lista vazia quando a etapa deve aceitar. "
            "`verify_prefix` e `public_key_hex` dizem como conferir a assinatura."),
        "cases": _cases(sign, feed1, feed2, auth_main, advisory_anchors),
    }
    return {name: (json.dumps(value, ensure_ascii=True, indent=2) + "\n").encode("ascii")
            for name, value in files.items()}


def _case(case_id: str, description: str, kind: str, *, schema: str = "VALID",
          signature: str | None = None, later: list[str] | None = None,
          later_stage: int | None = None, verify_prefix: str | None = None,
          public_key: str | None = None, **data: object) -> dict[str, Any]:
    case: dict[str, Any] = {"id": case_id, "description": description, "kind": kind}
    case.update(data)
    if verify_prefix is not None:
        case["verify_prefix"] = verify_prefix
        case["public_key_hex"] = ALLOWED_PUBLIC_KEYS[public_key or ADVISORY_KEY]
    case["expected"] = {"schema": schema, "signature": signature, "later": later,
                        "later_stage": later_stage}
    return case


def _reverse(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _reverse(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [_reverse(v) for v in value]
    return value


def _cases(sign: Sign, feed1: dict[str, Any], feed2: dict[str, Any],
           auth_main: dict[str, Any], advisory_anchors: dict[str, Any]) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    env1 = _envelope(feed1)
    base = feed1["payload"]
    s = adv.SCHEMA_INVALID

    def mutated_payload(change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        payload: dict[str, Any] = copy.deepcopy(base)
        change(payload)
        return payload

    def setting(**fields: object) -> Callable[[dict[str, Any]], None]:
        return lambda p: p.update(fields)

    def with_signature(signature: str) -> dict[str, Any]:
        return dict(_envelope(feed1), signature=signature)

    # Assinatura e adulteração (chave TEST 2, prefixo do feed).
    raw = bytearray(sign(ADVISORY_KEY, bytes.fromhex(feed1["signing_input_hex"])))
    raw[0] ^= 0x01
    cases.append(_case("sig-01", "Assinatura com 1 bit trocado.", "feed",
                       input=with_signature(b64url_encode(bytes(raw))), signature="INVALID",
                       verify_prefix=ADVISORY_PREFIX))
    for case_id, description, change in (
            ("sig-02", "title alterado depois da assinatura.",
             lambda p: p["advisories"][0].update(title="Título trocado (sintético)")),
            ("sig-03", "environment alterado de TEST para HOMOLOGATION depois da assinatura.",
             lambda p: p.update(environment="HOMOLOGATION")),
            ("sig-04", "expires_at alterado depois da assinatura.",
             lambda p: p.update(expires_at="2026-12-10T13:00:00Z"))):
        cases.append(_case(case_id, description, "feed",
                           input=dict(env1, payload=mutated_payload(change)),
                           signature="INVALID", verify_prefix=ADVISORY_PREFIX))
    indented = ADVISORY_PREFIX.encode() + b"\n" + json.dumps(
        base, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    cases.append(_case("sig-05", "Assinatura feita sobre JSON indentado, não sobre o JCS.",
                       "feed", input=with_signature(b64url_encode(sign(ADVISORY_KEY, indented))),
                       signature="INVALID", verify_prefix=ADVISORY_PREFIX))
    cases.append(_case("sig-06", "Assinatura com 63 bytes.", "feed",
                       input=with_signature(b64url_encode(bytes(63))),
                       schema=adv.SIGNATURE_INVALID))
    cases.append(_case("sig-07", "Assinatura com padding base64.", "feed",
                       input=with_signature(env1["signature"] + "=="),
                       schema=adv.SIGNATURE_INVALID))

    # Prefixo.
    cases.append(_case("pfx-01", "Feed assinado com o prefixo VERITY-REGISTRY-v1.", "feed",
                       input=_sign_envelope(sign, REGISTRY_PREFIX, ADVISORY_KEY,
                                            copy.deepcopy(base)),
                       signature="INVALID", verify_prefix=ADVISORY_PREFIX))
    cases.append(_case("pfx-02", "Feed assinado com o prefixo da autorização.", "feed",
                       input=_sign_envelope(sign, ADVISORY_KEY_AUTHORIZATION_PREFIX,
                                            ADVISORY_KEY, copy.deepcopy(base)),
                       signature="INVALID", verify_prefix=ADVISORY_PREFIX))
    cases.append(_case("pfx-03", "Autorização apresentada como feed.", "feed",
                       input=_envelope(auth_main), schema=s))
    cases.append(_case("pfx-04", "Feed apresentado como autorização.", "authorization",
                       input=env1, schema=s))

    # Canonicalização (texto JSON).
    text = json.dumps(env1, ensure_ascii=False, indent=2)
    cases.append(_case("jcs-01", "Feed 1 em JSON não canônico (chaves em ordem inversa, "
                       "indentação e escapes \\u): mesmos bytes JCS; assinatura válida.",
                       "feed", input_text=json.dumps(_reverse(env1), ensure_ascii=True,
                                                     indent=4),
                       signature="VALID", verify_prefix=ADVISORY_PREFIX))
    for case_id, description, old, new in (
            ("jcs-02", "Propriedade duplicada.", '"sequence": 1,', '"sequence": 1, "sequence": 1,'),
            ("jcs-03", "NaN.", '"sequence": 1,', '"sequence": NaN,'),
            ("jcs-04", "sequence 1.0 (o JCS a escreveria como 1).", '"sequence": 1,',
             '"sequence": 1.0,'),
            ("jcs-05", "sequence true.", '"sequence": 1,', '"sequence": true,'),
            ("jcs-06", "trust_epoch acima de 2^53-1.", '"trust_epoch": 1,',
             '"trust_epoch": 9007199254740992,'),
            ("jcs-07", "Surrogate isolado no title.", '"title": "Campanha',
             '"title": "\\ud800Campanha')):
        if text.count(old) != 1:
            raise GeneratorError(f"{case_id}: trecho de substituição não é único")
        cases.append(_case(case_id, description, "feed", input_text=text.replace(old, new),
                           schema=s))

    # Ambiente.
    for case_id, environment in (("env-01", "STAGING"), ("env-02", "test")):
        cases.append(_case(case_id, f"environment desconhecido ({environment}).", "feed",
                           input=_sign_envelope(sign, ADVISORY_PREFIX, ADVISORY_KEY,
                                                mutated_payload(setting(environment=environment))),
                           schema=s))
    cases.append(_case("env-03", "Feed HOMOLOGATION assinado pela chave de teste; âncoras TEST.",
                       "feed", input=_sign_envelope(sign, ADVISORY_PREFIX, ADVISORY_KEY,
                                                    mutated_payload(lambda p: p.update(
                                                        environment="HOMOLOGATION"))),
                       signature="VALID", later=[adv.ENVIRONMENT_MISMATCH], later_stage=4,
                       verify_prefix=ADVISORY_PREFIX))
    cases.append(_case("env-04", "Feed PRODUCTION assinado por chave RFC (segredo público): "
                       "recusado; o código depende do ambiente esperado pelo verificador.",
                       "feed", input=_sign_envelope(sign, ADVISORY_PREFIX, ADVISORY_KEY,
                                                    mutated_payload(lambda p: p.update(
                                                        environment="PRODUCTION"))),
                       signature="VALID",
                       later=[adv.ENVIRONMENT_MISMATCH, adv.SYNTHETIC_KEY], later_stage=4,
                       verify_prefix=ADVISORY_PREFIX))
    cases.append(_case("env-05", "Autorização HOMOLOGATION para âncoras TEST.", "authorization",
                       input=_sign_envelope(sign, ADVISORY_KEY_AUTHORIZATION_PREFIX,
                                            REGISTRY_KEY,
                                            _authorization(ADVISORY_KEY,
                                                           environment="HOMOLOGATION")),
                       signature="VALID", later=[adv.AUTHORIZATION_INVALID], later_stage=3,
                       verify_prefix=ADVISORY_KEY_AUTHORIZATION_PREFIX, public_key=REGISTRY_KEY))

    # Esquema (só payload).
    def item_change(**fields: object) -> Callable[[dict[str, Any]], None]:
        return lambda p: p["advisories"][0].update(fields)

    def many(count: int) -> Callable[[dict[str, Any]], None]:
        return lambda p: p.update(advisories=[
            dict(FRAUD_V1, advisory_id=f"adv-{i:03d}") for i in range(count)])

    old_history = _history((1, "2026-12-07T08:00:00Z", "ACTIVE", "x"))
    schema_cases: list[tuple[str, str, Callable[[dict[str, Any]], None]]] = [
        ("sch-01", "Campo desconhecido no feed.", lambda p: p.update(publisher="x")),
        ("sch-02", "Campo desconhecido no comunicado.", item_change(author="x")),
        ("sch-03", "Campo ausente (expires_at).", lambda p: p.pop("expires_at")),
        ("sch-04", "51 comunicados (P-ADV-02 = 50).", many(51)),
        ("sch-05", "advisories fora da ordem de advisory_id (D7).",
         lambda p: p["advisories"].reverse()),
        ("sch-06", "advisory_id repetido.",
         lambda p: p["advisories"][1].update(advisory_id="adv-2026-001")),
        ("sch-07", "updated_at antes de published_at.",
         item_change(updated_at="2026-12-07T09:00:00Z")),
        ("sch-08", "Horário com fuso em vez de Z.",
         lambda p: p.update(issued_at="2026-12-07T12:00:00+00:00")),
        ("sch-09", "Horário com fração de segundo.",
         lambda p: p.update(issued_at="2026-12-07T12:00:00.000Z")),
        ("sch-10", "previous_document_hash preenchido na sequência 1.",
         lambda p: p.update(previous_document_hash="ab" * 32)),
        ("sch-11", "previous_document_hash vazio na sequência 2.",
         lambda p: p.update(sequence=2)),
        ("sch-12", "11 official_channel_refs (D6 = 10).",
         item_change(official_channel_refs=[f"e-{i:04d}" for i in range(11)])),
        ("sch-13", "incident_ref com 65 caracteres (D6 = 64).", item_change(incident_ref="I" * 65)),
        ("sch-14", "history com revisão igual à atual (D6).",
         item_change(history=_history((1, "2026-12-07T08:00:00Z", "ACTIVE", "x")))),
        ("sch-15", "history fora de ordem (D6).",
         item_change(revision=4, history=[*_history((2, "2026-12-07T08:00:00Z", "ACTIVE", "x")),
                                          *old_history])),
        ("sch-16", "11 investor_guidance.", item_change(investor_guidance=["ok"] * 11)),
        ("sch-17", "status desconhecido (RESOLVED).", item_change(status="RESOLVED")),
        ("sch-18", "schema_version 2.", lambda p: p.update(schema_version="2")),
        ("sch-19", "Vigência vazia (expires_at = not_before).",
         lambda p: p.update(expires_at=p["not_before"])),
    ]
    for case_id, description, change in schema_cases:
        cases.append(_case(case_id, description, "feed_payload",
                           input=mutated_payload(change), schema=s))
    cases.append(_case("sch-20", "key_id do envelope diferente do key_id do payload.", "feed",
                       input=dict(env1, key_id=_kid(FOREIGN_KEY)), schema=s))
    cases.append(_case("sch-21", "Campo extra no envelope.", "feed",
                       input=dict(env1, document_hash="x"), schema=s))

    # Texto (D5), só payload.
    text_cases = [
        ("txt-01", "title com 161 pontos de código.", "\U0001f512" * 161),
        ("txt-02", "title em NFD (e + acento combinante).", "Comunicado e\u0301"),
        ("txt-03", "Quebra de linha no title.", "linha 1\nlinha 2"),
    ]
    for char in ("\u0000", "\u000d", "\u0085", "\u061c", "\u200e", "\u202e", "\u2066",
                 "\u2028", "\ufeff", "\ue000", "\u0378"):
        text_cases.append((f"txt-U+{ord(char):04X}", f"Caractere recusado U+{ord(char):04X}.",
                           f"antes{char}depois"))
    for case_id, description, title in text_cases:
        cases.append(_case(case_id, description, "feed_payload",
                           input=mutated_payload(item_change(title=title)), schema=s))

    # Autorização (D12).
    cases.append(_case("aut-01", "key_id do envelope diferente do key_id do registro assinado "
                       "no payload.", "authorization",
                       input=_sign_envelope(sign, ADVISORY_KEY_AUTHORIZATION_PREFIX,
                                            REGISTRY_KEY, _authorization(ADVISORY_KEY),
                                            key=_kid(ADVISORY_KEY)), schema=s))
    for case_id, description, changes in (
            ("aut-02", "advisory_key_id não corresponde a advisory_public_key.",
             {"advisory_key_id": _kid(FOREIGN_KEY)}),
            ("aut-03", "Chave do registro autorizando a si mesma.",
             {"advisory_key_id": _kid(REGISTRY_KEY),
              "advisory_public_key": b64url_encode(_public(REGISTRY_KEY))}),
            ("aut-04", "purpose diferente de ADVISORY_SIGNING.", {"purpose": "REGISTRY_SIGNING"})):
        cases.append(_case(case_id, description, "authorization_payload",
                           input=_authorization(ADVISORY_KEY, **changes), schema=s))
    cases.append(_case("aut-05", "Autorização assinada pela chave estranha TEST 3.",
                       "authorization",
                       input=_sign_envelope(sign, ADVISORY_KEY_AUTHORIZATION_PREFIX, FOREIGN_KEY,
                                            _authorization(ADVISORY_KEY,
                                                           key_id=_kid(FOREIGN_KEY))),
                       signature="VALID", later=[adv.AUTHORIZATION_INVALID], later_stage=3,
                       verify_prefix=ADVISORY_KEY_AUTHORIZATION_PREFIX, public_key=FOREIGN_KEY))
    swapped = dict(_envelope(auth_main))
    swapped["payload"] = dict(swapped["payload"], advisory_key_id=_kid(FOREIGN_KEY),
                              advisory_public_key=b64url_encode(_public(FOREIGN_KEY)))
    cases.append(_case("aut-06", "Chave autorizada trocada por TEST 3 depois da assinatura.",
                       "authorization", input=swapped, signature="INVALID",
                       verify_prefix=ADVISORY_KEY_AUTHORIZATION_PREFIX, public_key=REGISTRY_KEY))
    cases.append(_case("aut-07", "registry_trust_epoch 2 (época diferente da atual).",
                       "authorization",
                       input=_sign_envelope(sign, ADVISORY_KEY_AUTHORIZATION_PREFIX,
                                            REGISTRY_KEY,
                                            _authorization(ADVISORY_KEY, registry_trust_epoch=2)),
                       signature="VALID", later=[adv.AUTHORIZATION_INVALID], later_stage=3,
                       verify_prefix=ADVISORY_KEY_AUTHORIZATION_PREFIX, public_key=REGISTRY_KEY))

    # Âncoras.
    def anchors_with(change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        data = copy.deepcopy(advisory_anchors)
        change(data)
        return data

    for case_id, description, change in (
            ("anc-01", "key_id não corresponde a public_key.",
             lambda a: a["keys"][0].update(key_id=_kid(FOREIGN_KEY))),
            ("anc-02", "status de chave desconhecido.",
             lambda a: a["keys"][0].update(status="DISABLED")),
            ("anc-03", "Campo desconhecido nas âncoras.", lambda a: a.update(note="x")),
            ("anc-04", "Chave pública com 31 bytes.",
             lambda a: a["keys"][0].update(public_key=b64url_encode(bytes(31))))):
        cases.append(_case(case_id, description, "anchors", input=anchors_with(change), schema=s))

    # Chaves (Etapa 4), assinatura conferida agora.
    for case_id, description, signer, later in (
            ("key-01", "Feed assinado pela chave TEST 3, fora das âncoras.", FOREIGN_KEY,
             adv.KEY_UNKNOWN),
            ("key-02", "Feed assinado pela chave RETIRED (TEST SHA(abc)).", ROTATED_KEY,
             adv.KEY_NOT_ACTIVE),
            ("key-04", "Feed assinado pela chave do registro (TEST 1).", REGISTRY_KEY,
             adv.KEY_UNKNOWN)):
        cases.append(_case(case_id, description, "feed",
                           input=_sign_envelope(sign, ADVISORY_PREFIX, signer,
                                                mutated_payload(setting(key_id=_kid(signer)))),
                           signature="VALID", later=[later], later_stage=4,
                           verify_prefix=ADVISORY_PREFIX, public_key=signer))
    revoked = anchors_with(lambda a: a["keys"][1].update(status="REVOKED"))
    cases.append(_case("key-03", "Feed assinado pela chave TEST SHA(abc), REVOKED nas âncoras "
                       "do contexto.", "feed",
                       input=_sign_envelope(sign, ADVISORY_PREFIX, ROTATED_KEY,
                                            mutated_payload(lambda p: p.update(
                                                key_id=_kid(ROTATED_KEY)))),
                       context={"advisory_anchors": revoked}, signature="VALID",
                       later=[adv.KEY_NOT_ACTIVE], later_stage=4,
                       verify_prefix=ADVISORY_PREFIX, public_key=ROTATED_KEY))

    # Sequência (Etapa 5): o contexto diz qual feed já foi aceito.
    accepted = {"accepted": "feed-02-update.json"}
    cases.append(_case("seq-01", "Feed 1 apresentado depois do feed 2 aceito.", "feed",
                       input=env1, context=accepted, signature="VALID",
                       later=[adv.ROLLBACK], later_stage=5, verify_prefix=ADVISORY_PREFIX))
    fork = copy.deepcopy(feed2["payload"])
    fork["advisories"][0]["title"] = "Versão alternativa do comunicado (sintético)"
    cases.append(_case("seq-02", "Outro feed com a sequência 2 (hash diferente do aceito).",
                       "feed", input=_sign_envelope(sign, ADVISORY_PREFIX, ADVISORY_KEY, fork),
                       context=accepted, signature="VALID", later=[adv.EQUIVOCATION],
                       later_stage=5, verify_prefix=ADVISORY_PREFIX))
    broken = copy.deepcopy(feed2["payload"])
    broken.update(sequence=3, previous_document_hash=feed1["document_hash"],
                  issued_at="2026-12-08T12:00:00Z", not_before="2026-12-08T12:00:00Z",
                  expires_at="2026-12-11T12:00:00Z")
    cases.append(_case("seq-03", "Sequência 3 apontando para o hash do feed 1.", "feed",
                       input=_sign_envelope(sign, ADVISORY_PREFIX, ADVISORY_KEY, broken),
                       context=accepted, signature="VALID", later=[adv.CHAIN_BROKEN],
                       later_stage=5, verify_prefix=ADVISORY_PREFIX))
    cases.append(_case("seq-04", "Feed 4 depois do feed 2 aceito: salto de sequência é aceito.",
                       "feed_reference", input="feed-04-unicode.json", context=accepted,
                       later=[], later_stage=5))
    return cases


def main(argv: Sequence[str] | None = None, stdin: TextIO | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera os vetores de comunicados (ADR-0034).")
    parser.add_argument("--output", required=True)
    parser.add_argument("--check", action="store_true",
                        help="compara com os arquivos publicados; não grava nada")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    try:
        output = resolve_output(args.output)
        seeds = read_seeds(stdin or sys.stdin)
        files = build_vectors(signer_from(seeds))
        del seeds
        if args.check:
            missing = [n for n in files if not (output / n).is_file()]
            pending = plan_writes(output, files)
            if missing or pending:
                raise GeneratorError("vetores ausentes: " + ", ".join(sorted(missing)))
        else:
            output.mkdir(parents=True, exist_ok=True)
            for name in plan_writes(output, files):
                _write_new(output / name, files[name])
    except GeneratorError as error:
        print(f"recusado: {error}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as error:  # nenhuma mensagem de terceiros, que poderia citar a entrada
        print(f"erro interno ({type(error).__name__}); nada foi gravado", file=sys.stderr)
        return EXIT_REFUSED
    for name, content in sorted(files.items()):
        print(f"{hashlib.sha256(content).hexdigest()}  {name}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
