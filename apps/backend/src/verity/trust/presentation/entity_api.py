"""`POST /api/v1/verifications/entities`: Roteador Unificado de Entidades (ADR-0028).

Aceita os 10 tipos de verificação e devolve, por entidade, o veredito do registro assinado (o
único, ADR-0009) e, só com `IDENTIFICATION_EVIDENCE_ENABLED=true`, o bloco aditivo
`identification` com as evidências e a correlação determinística. Rotas existentes não mudam.

Exibição: valores digitados pela pessoa (telefone, códigos, chave Pix, nome do recebedor)
não são ecoados; o domínio e o endereço EVM, sim, porque são o assunto da identificação.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from verity.trust.application.entity_router import EntityResult, EntityVerification
from verity.trust.domain.correlation import (
    IDENTIFICATION_NOTICE,
    RULESET_VERSION,
    EntityIdentification,
    EvidenceItem,
    SignalItem,
)
from verity.trust.domain.entities import EntityType, InputKind
from verity.trust.domain.model import VerificationResult
from verity.trust.presentation.api import TrustDep

router = APIRouter(prefix="/api/v1", tags=["trust"])


class EntityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: InputKind
    value: str = Field(max_length=10_000)
    chain_id: StrictInt | None = Field(default=None, ge=1, le=2**32)


def _time(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _registry(result: VerificationResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    version = result.registry_version
    return {"state": result.state.value,
            "reason_codes": [r.value for r in result.reason_codes],
            "registry_version": None if version is None else {
                "trust_epoch": version.trust_epoch, "sequence": version.sequence},
            "checked_at": _time(result.checked_at),
            "next_safe_action": result.next_safe_action}


def _signal(item: SignalItem) -> dict[str, Any]:
    return {"code": item.code.value, "rule": item.rule, "source": item.source,
            "detail": item.detail}


def _evidence(item: EvidenceItem) -> dict[str, Any]:
    body: dict[str, Any] = {"source": item.source.value, "source_name": item.source_name,
                            "queried_at": _time(item.queried_at),
                            "duration_ms": item.duration_ms, "outcome": item.outcome.value,
                            "cache_age_s": item.cache_age_s}
    if item.rdap is not None:
        holder = item.rdap.holder
        body["rdap"] = {
            "status_active": item.rdap.status_active,
            "holder": {"kind": holder.kind.value, "name": holder.name, "cnpj": holder.cnpj},
            "registered_at": _time(item.rdap.registered_at),
            "expires_at": _time(item.rdap.expires_at), "registrar": item.rdap.registrar,
            "nameserver_count": item.rdap.nameserver_count,
            "dnssec_signed": item.rdap.dnssec_signed}
    if item.dns is not None:
        d = item.dns
        body["dns"] = {"resolves": d.resolves, "nameserver_count": d.nameserver_count,
                       "has_mx": d.has_mx, "has_spf": d.has_spf, "has_dmarc": d.has_dmarc,
                       "dnssec_validated": d.dnssec_validated}
    if item.feed_listed is not None:
        body["feed_listed"] = item.feed_listed
    if item.official:
        body["official"] = [{"dataset": m.dataset, "legal_name": m.legal_name,
                             "institution_type": m.institution_type} for m in item.official]
    if item.evm is not None:
        e = item.evm
        body["evm"] = {"found": e.found, "has_code": e.has_code, "tx_status": e.tx_status,
                       "confirmations": e.confirmations, "source_match": e.source_match}
    return body


def _identification(value: EntityIdentification | None) -> dict[str, Any] | None:
    if value is None:
        return None
    holder = value.holder
    return {
        "domain_identification": value.domain_identification.value,
        "institution": value.institution.value,
        "holder": None if holder is None else {"kind": holder.kind.value, "name": holder.name,
                                               "cnpj": holder.cnpj},
        "official_matches": [{"dataset": m.dataset, "legal_name": m.legal_name,
                              "institution_type": m.institution_type}
                             for m in value.official_matches],
        "signals": [_signal(s) for s in value.signals],
        "completeness": value.completeness.value,
        "unavailable_sources": list(value.unavailable_sources),
        "evidence": [_evidence(e) for e in value.evidence],
    }


def _entity(item: EntityResult) -> dict[str, Any]:
    entity = item.entity
    body: dict[str, Any] = {"type": entity.type.value,
                            "network_eligible": entity.network_eligible,
                            "origin": None if entity.origin is None else entity.origin.value,
                            "registry": _registry(item.registry)}
    if entity.domain is not None:
        body["domain"] = {"host": entity.domain.host, "registrable": entity.domain.registrable,
                          "suffix": entity.domain.suffix,
                          "restricted_category": entity.domain.restricted_category}
    if entity.type in (EntityType.EVM_ADDRESS, EntityType.EVM_TX_HASH):
        body["evm"] = {"value": entity.evm_value, "chain_id_hint": entity.chain_id_hint}
    if entity.pix is not None:
        p = entity.pix
        body["pix"] = {"crc_valid": p.crc_valid, "dynamic": p.dynamic,
                       "key_type": p.key_type.value, "amount_cents": p.amount_cents,
                       "currency_brl": p.currency_brl, "country_br": p.country_br,
                       "merchant_name_present": p.merchant_name_present,
                       "txid_present": p.txid_present, "has_location": p.location_host is not None}
    if entity.seal is not None:
        body["seal"] = {"key_id": entity.seal.key_id, "issued_at": _time(entity.seal.issued_at),
                        "expires_at": _time(entity.seal.expires_at)}
    body["local_signals"] = [_signal(s) for s in item.local_signals]
    body["official_matches"] = [{"dataset": m.dataset, "legal_name": m.legal_name,
                                 "institution_type": m.institution_type} for m in item.official]
    body["identification"] = _identification(item.identification)
    return body


def entity_response(result: EntityVerification) -> dict[str, Any]:
    return {
        "kind": result.kind.value,
        "rejected": None if result.rejected is None else result.rejected.value,
        "notices": list(result.notices),
        "entities": [_entity(item) for item in result.items],
        "evidence_enabled": result.evidence_enabled,
        "ruleset_version": RULESET_VERSION,
        "identification_notice": IDENTIFICATION_NOTICE,
        "checked_at": _time(result.checked_at),
    }


@router.post("/verifications/entities")
def verify_entities(body: EntityRequest, trust: TrustDep,
                    response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    if trust.entities is None:  # composição sem o roteador (não acontece em create_app)
        response.status_code = 503
        return {"reason_codes": ["REGISTRY_UNAVAILABLE"]}
    payload = entity_response(trust.entities.execute(body.kind, body.value, body.chain_id))
    if trust.publish_context is not None:
        context_id = trust.publish_context("ENTITY_VERIFICATION", payload)
        if context_id is not None:
            payload["analysis_context_id"] = context_id
    return payload
