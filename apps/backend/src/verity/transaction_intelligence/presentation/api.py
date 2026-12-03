"""Rotas públicas de Transaction Intelligence (design §11).

A análise não é gravada: não há `analysis_id` nem rota de consulta posterior nesta versão.
Inteiros saem como texto decimal, para não perder precisão em clientes JavaScript (AC-TX-08).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.domain.catalog import (
    ABI_CATALOG_VERSION,
    ACTIONS,
    PROFILES,
    profile_for,
)
from verity.transaction_intelligence.domain.effects import Amount, Effects
from verity.transaction_intelligence.domain.model import ALLOWED_CHAIN_ID, Analysis, DecodedCall
from verity.transaction_intelligence.domain.networks import NETWORKS, Network
from verity.transaction_intelligence.domain.ports import Keccak256Port
from verity.transaction_intelligence.domain.rules import RULES, RULESET_VERSION
from verity.transaction_intelligence.domain.units import format_units
from verity.transaction_intelligence.domain.validation import TransactionRejectedError, to_checksum

router = APIRouter(prefix="/api/v1/transactions", tags=["transactions"])


@dataclass(frozen=True)
class TransactionApi:
    analyze: AnalyzeTransaction
    keccak: Keccak256Port
    clock: Callable[[], datetime]


def _api(request: Request) -> TransactionApi:
    api: TransactionApi = request.app.state.transactions
    return api


TransactionDep = Annotated[TransactionApi, Depends(_api)]


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    chain_id: StrictInt
    sender: str = Field(alias="from", max_length=64)
    to: str = Field(max_length=64)
    value: str = Field(default="0", max_length=80)
    # Folga acima de P-TX-02 (4096 bytes): o excesso vira INPUT_INVALID no domínio, não 422.
    data: str = Field(default="0x", max_length=8202)
    simulate: StrictBool = False


def _timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _call(call: DecodedCall, keccak: Keccak256Port) -> dict[str, Any]:
    params = []
    for param in call.params:
        if isinstance(param.value, bytes):
            shown = to_checksum(param.value, keccak)
        elif isinstance(param.value, bool):
            shown = "true" if param.value else "false"
        else:
            shown = str(param.value)
        params.append({"name": param.name, "type": param.abi_type, "value": shown})
    return {
        "decoding_status": call.status.value,
        "function_id": call.function_id,
        "signature": call.signature,
        "selector": None if call.selector is None else "0x" + call.selector.hex(),
        "semantic_type": None if call.semantic_type is None else call.semantic_type.value,
        "semantics_confirmed": call.semantics_confirmed,
        "profile_required": call.profile_required,
        "params": params,
    }


def _network(network: Network) -> dict[str, Any]:
    return {"chain_id": network.chain_id, "name": network.name,
            "native_symbol": network.native_symbol, "native_decimals": network.native_decimals,
            "environment": network.environment.value}


def _amount(amount: Amount | None) -> dict[str, Any] | None:
    if amount is None:
        return None
    return {"raw": str(amount.raw), "display": amount.display, "unit": amount.unit}


def _effects(effects: Effects | None, keccak: Keccak256Port) -> dict[str, Any]:
    if effects is None:
        return {"permissions": [], "movements": []}
    def address(value: bytes) -> str:
        return to_checksum(value, keccak)

    return {
        "permissions": [{
            "kind": p.kind.value, "owner": address(p.owner), "grantee": address(p.grantee),
            "contract": address(p.contract), "amount": _amount(p.amount),
            "unlimited": p.unlimited, "confirmed": p.confirmed} for p in effects.permissions],
        "movements": [{
            "kind": m.kind.value, "from": address(m.source), "to": address(m.destination),
            "contract": None if m.contract is None else address(m.contract),
            "amount": _amount(m.amount), "confirmed": m.confirmed} for m in effects.movements],
    }


def _analysis(result: Analysis, api: TransactionApi) -> dict[str, Any]:
    tx = result.transaction
    network = result.network
    profile = profile_for(tx.chain_id, tx.to)
    return {
        "result": "ANALYZED",
        "mode": result.mode.value,
        "abi_catalog_version": result.abi_catalog_version,
        "ruleset_version": result.ruleset_version,
        "transaction": {
            "chain_id": tx.chain_id,
            "from": to_checksum(tx.sender, api.keccak),
            "to": to_checksum(tx.to, api.keccak),
            "value": str(tx.value),
            "value_display": None if network is None
            else format_units(tx.value, network.native_decimals),
            "value_unit": None if network is None else network.native_symbol,
            "calldata_bytes": len(tx.data),
        },
        "network": None if network is None else _network(network),
        # O endereço chamado. Sem perfil, o padrão do contrato não é confirmado; estar numa rede
        # conhecida não o torna confiável.
        "contract": {
            "address": to_checksum(tx.to, api.keccak),
            "profile": None if profile is None else {
                "standard": profile.standard, "symbol": profile.display_symbol,
                "decimals": profile.decimals},
        },
        **_effects(result.effects, api.keccak),
        "call": _call(result.call, api.keccak),
        "findings": [{
            "rule_id": f.rule_id,
            "rule_version": f.rule_version,
            "outcome": f.outcome.value,
            "level": f.level.value,
            "reason_code": f.reason_code,
            "evidence": [{"source": e.source.value, "fields": dict(e.fields)} for e in f.evidence],
        } for f in result.findings],
        "summary": {
            "highest_level": result.summary.highest_level,
            "undetermined": result.summary.undetermined,
            "not_evaluated": list(result.summary.not_evaluated),
        },
        "simulation": result.simulation.value,
        "limitations": [limitation.value for limitation in result.limitations],
        "checked_at": _timestamp(api.clock()),
    }


@router.post("/analyses")
def analyze(body: AnalysisRequest, api: TransactionDep, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    try:
        result = api.analyze.execute(chain_id=body.chain_id, sender=body.sender, to=body.to,
                                     value=body.value, data=body.data, simulate=body.simulate)
    except TransactionRejectedError as rejected:
        # Recusa determinística, sem eco do valor recebido.
        return {"result": "REJECTED", "reason_codes": [rejected.reason.value],
                "field": rejected.field, "checked_at": _timestamp(api.clock())}
    return _analysis(result, api)


@router.get("/catalog")
def catalog(response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "abi_catalog_version": ABI_CATALOG_VERSION,
        "ruleset_version": RULESET_VERSION,
        "chain_id": ALLOWED_CHAIN_ID,
        "networks": [_network(network) for network in NETWORKS],
        "functions": [{"function_id": s.function_id, "signature": s.signature,
                       "selector": "0x" + s.selector.hex(),
                       "semantic_type": s.semantic_type.value,
                       "requires_profile": s.requires_profile} for s in ACTIONS],
        "profiles": len(PROFILES),
        "rules": [{"rule_id": r.rule_id, "reason_code": r.reason_code, "level": r.level.value}
                  for r in RULES],
    }
