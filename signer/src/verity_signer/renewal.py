"""Renovação operacional do registro (perfil REGISTRY_RENEWAL; ADR-0013, emenda de 2026-12-04).

Escopo fechado: a renovação só muda `sequence` (+1), `issued_at`, `not_before`, `expires_at`,
a vigência das entradas e `previous_document_hash`. Entradas, prefixos de código, registro,
época e chave ficam exatamente iguais aos do documento atual, que precisa estar assinado por uma
chave ACTIVE das âncoras. Qualquer outra mudança é publicação (cerimônia do custodiante) ou
alteração de confiança (ADR-0014), e é recusada aqui.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, Final

from trust_core import REGISTRY_PREFIX, document_hash, signing_input

from verity_signer.registry import (
    envelope_structure_problems,
    payload_problems,
    previous_problems,
)

MIN_HOURS: Final = 1
MAX_HOURS: Final = 24  # P-TR-01
_WINDOW: Final = ("not_before", "expires_at")


def _fmt(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def anchor_problems(anchors: object, current: Mapping[str, Any], key_id: str) -> list[str]:
    if not isinstance(anchors, dict) or not isinstance(anchors.get("keys"), list):
        return ["âncoras fora do formato {registry_id, trust_epoch, keys}"]
    payload = current["payload"]
    if (anchors.get("registry_id"), anchors.get("trust_epoch")) != (payload.get("registry_id"),
                                                                    payload.get("trust_epoch")):
        return ["as âncoras são de outro registro ou época"]
    statuses = {k.get("key_id"): k.get("status") for k in anchors["keys"] if isinstance(k, dict)}
    if statuses.get(key_id) != "ACTIVE":
        return ["a chave carregada não é uma chave ACTIVE das âncoras; trocar de chave é "
                "rotação (ADR-0014), fora do escopo da renovação"]
    if current.get("key_id") != key_id:
        return ["o documento atual foi assinado por outra chave; renovação não troca de chave"]
    return []


def build_renewal(current: Mapping[str, Any], now: datetime, hours: int) -> dict[str, Any]:
    """Próximo payload a partir do documento atual. Não decide nada sobre o conteúdo."""
    if not MIN_HOURS <= hours <= MAX_HOURS:
        raise ValueError("a validade da renovação vai de 1 a 24 h (P-TR-01)")
    start = now.replace(microsecond=0)
    window = {"not_before": _fmt(start), "expires_at": _fmt(start + timedelta(hours=hours))}
    previous = current["payload"]
    return {
        "schema_version": previous["schema_version"],
        "registry_id": previous["registry_id"],
        "trust_epoch": previous["trust_epoch"],
        "sequence": previous["sequence"] + 1,
        "issued_at": window["not_before"],
        **window,
        "key_id": previous["key_id"],
        "previous_document_hash": document_hash(signing_input(REGISTRY_PREFIX, previous)),
        "code_prefixes": list(previous["code_prefixes"]),
        "entries": [{**entry, **window} for entry in previous["entries"]],
    }


def _without_window(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in entry.items() if k not in _WINDOW}


def renewal_problems(payload: object, current: object, anchors: object, *, key_id: str,
                     public_key: bytes, now: datetime) -> list[str]:
    """Todas as condições da renovação operacional. Lista vazia: pode assinar."""
    structure = envelope_structure_problems(current)
    if structure or not isinstance(current, dict):
        return [f"documento atual: {p}" for p in structure]
    problems = anchor_problems(anchors, current, key_id)
    if problems:
        return problems
    problems = payload_problems(payload, now=now, signer_key_id=key_id)
    if problems or not isinstance(payload, dict):
        return problems
    problems = previous_problems(payload, current, public_key)
    if problems:
        return problems
    previous = current["payload"]
    if payload["sequence"] != previous["sequence"] + 1:
        problems.append("a renovação avança a sequência em exatamente 1")
    for name in ("schema_version", "registry_id", "trust_epoch", "key_id", "code_prefixes"):
        if payload[name] != previous[name]:
            problems.append(f"{name} mudou: isso é publicação, não renovação")
    if [_without_window(e) for e in payload["entries"]] != \
            [_without_window(e) for e in previous["entries"]]:
        problems.append("as entradas mudaram: isso é publicação, não renovação")
    window = {name: payload[name] for name in _WINDOW}
    if any({name: e.get(name) for name in _WINDOW} != window for e in payload["entries"]):
        problems.append("a vigência das entradas precisa ser a mesma do documento")
    return problems
