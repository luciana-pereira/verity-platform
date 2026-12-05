"""`POST /api/v1/verifications/entities`: Roteador Unificado de Entidades (ADR-0028).

Aceita os 10 tipos de verificação e devolve, por entidade, o veredito do registro assinado (o
único, ADR-0009) e, só com `IDENTIFICATION_EVIDENCE_ENABLED=true`, o bloco aditivo
`identification` com as evidências e a correlação determinística. Rotas existentes não mudam.

Exibição: valores digitados pela pessoa (telefone, códigos, chave Pix, nome do recebedor)
não são ecoados; o domínio e o endereço EVM, sim, porque são o assunto da identificação.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from verity.trust.application.entity_router import EntityResult, EntityVerification
from verity.trust.domain.correlation import IDENTIFICATION_NOTICE, RULESET_VERSION
from verity.trust.domain.entities import EntityType, InputKind
from verity.trust.presentation.api import TrustDep
from verity.trust.presentation.identification_out import (
    identification_out,
    registry_out,
    signal_out,
    time_out,
)

router = APIRouter(prefix="/api/v1", tags=["trust"])


class EntityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: InputKind
    value: str = Field(max_length=10_000)
    chain_id: StrictInt | None = Field(default=None, ge=1, le=2**32)


def _entity(item: EntityResult) -> dict[str, Any]:
    entity = item.entity
    body: dict[str, Any] = {"type": entity.type.value,
                            "network_eligible": entity.network_eligible,
                            "origin": None if entity.origin is None else entity.origin.value,
                            "registry": registry_out(item.registry)}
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
        body["seal"] = {"key_id": entity.seal.key_id, "issued_at": time_out(entity.seal.issued_at),
                        "expires_at": time_out(entity.seal.expires_at)}
    body["local_signals"] = [signal_out(s) for s in item.local_signals]
    body["official_matches"] = [{"dataset": m.dataset, "legal_name": m.legal_name,
                                 "institution_type": m.institution_type} for m in item.official]
    body["identification"] = identification_out(item.identification)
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
        "checked_at": time_out(result.checked_at),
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
