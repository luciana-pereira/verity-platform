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
from verity.transaction_intelligence.application.chain_reading import (
    Lookup,
    LookupOutcome,
    LookupTransaction,
)
from verity.transaction_intelligence.application.chain_types import (
    ChainRead,
    ReadAvailability,
    transaction_status,
)
from verity.transaction_intelligence.application.external_abi import ExternalDecoding
from verity.transaction_intelligence.application.ports import ChainReaderPort
from verity.transaction_intelligence.domain.catalog import (
    ABI_CATALOG_VERSION,
    ACTIONS,
    PROFILES,
    ContractProfile,
    ProfileStatus,
)
from verity.transaction_intelligence.domain.effects import Amount, Effects
from verity.transaction_intelligence.domain.events import DecodedEvent
from verity.transaction_intelligence.domain.external_abi import AuxParam
from verity.transaction_intelligence.domain.model import (
    ALLOWED_CHAIN_ID,
    Analysis,
    CounterpartyRecognition,
    DecodedCall,
    EvidenceSource,
    RecognitionStatus,
)
from verity.transaction_intelligence.domain.networks import NETWORKS, Network
from verity.transaction_intelligence.domain.ports import Keccak256Port
from verity.transaction_intelligence.domain.rules import RULES
from verity.transaction_intelligence.domain.simulation import SimAccount, role_of
from verity.transaction_intelligence.domain.units import format_units
from verity.transaction_intelligence.domain.validation import TransactionRejectedError, to_checksum

router = APIRouter(prefix="/api/v1/transactions", tags=["transactions"])


# Fase 4 da Lina (ADR-0027): recebe a resposta pública já calculada e devolve um identificador
# opaco de contexto, ou None. Injetado pela raiz de composição só com a Lina conversacional
# ligada; sem ele, a resposta não muda. O publicador nunca altera a resposta.
ContextPublisher = Callable[[str, dict[str, Any]], str | None]


@dataclass(frozen=True)
class TransactionApi:
    analyze: AnalyzeTransaction
    keccak: Keccak256Port
    clock: Callable[[], datetime]
    lookup: LookupTransaction
    reader: ChainReaderPort
    publish_context: ContextPublisher | None = None


def _with_context(api: TransactionApi, kind: str, body: dict[str, Any]) -> dict[str, Any]:
    """Fase 4 da Lina (ADR-0027): o identificador de contexto só aparece quando a Lina
    conversacional está ligada. A análise em si não muda."""
    if api.publish_context is not None:
        context_id = api.publish_context(kind, body)
        if context_id is not None:
            body["analysis_context_id"] = context_id
    return body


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


class LookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chain_id: StrictInt
    tx_hash: str = Field(max_length=80)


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
    check = result.profile_check
    profile = None if check is None else check.applied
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
            # Estado da conferência; o perfil só aparece quando aplicado (PROFILE_MATCHED).
            # Perfil é dado técnico de ABI, não atesta legitimidade.
            "profile_status": (ProfileStatus.NO_PROFILE if check is None
                               else check.status).value,
            "profile": None if profile is None or check is None else {
                **_profile(profile),
                "code_checked": check.status is ProfileStatus.PROFILE_MATCHED},
        },
        **_effects(result.effects, api.keccak),
        "call": _call(result.call, api.keccak),
        "findings": [{
            "rule_id": f.rule_id,
            "rule_version": f.rule_version,
            "outcome": f.outcome.value,
            "level": f.level.value,
            "reason_code": f.reason_code,
            "evidence": [{"source": e.source.value, "origin": _ORIGIN[e.source],
                          "fields": dict(e.fields)} for e in f.evidence],
        } for f in result.findings],
        "summary": {
            "highest_level": result.summary.highest_level,
            "undetermined": result.summary.undetermined,
            "not_evaluated": list(result.summary.not_evaluated),
        },
        "simulation": result.simulation.value,
        # D-TX-5: motivo quando a simulação foi pedida e não concluída; evidência só quando o
        # próprio backend a obteve do simulador isolado. Nunca execução real nem dado on-chain.
        "simulation_reason": None if result.simulation_failure is None
        else result.simulation_failure.value,
        "simulation_evidence": _simulation(result, api.keccak),
        "limitations": [limitation.value for limitation in result.limitations],
        # Design §7. None: consulta não ligada. O rótulo só existe com KNOWN e é o texto
        # assinado pela instituição no registro vigente; nada é inferido.
        "counterparties": _counterparties(result.counterparties, api.keccak),
        "checked_at": _timestamp(api.clock()),
    }


# De onde vem cada evidência (D-TX-5): análise estática dos dados, registro assinado de Trust ou
# simulação local. A VERITY nunca executa transação real; observação on-chain só existe na
# consulta de transação publicada (`source: PUBLIC_NETWORK_READ`).
_ORIGIN: dict[EvidenceSource, str] = {
    EvidenceSource.STATIC_DECODE: "STATIC_ANALYSIS",
    EvidenceSource.RECOGNITION_LOOKUP: "TRUST_REGISTRY",
    EvidenceSource.STATE_READ_BEFORE: "SIMULATION",
    EvidenceSource.STATE_READ_AFTER: "SIMULATION",
    EvidenceSource.SIMULATION_RECEIPT: "SIMULATION",
    EvidenceSource.RECEIPT_LOG: "SIMULATION",
    EvidenceSource.SIMULATOR: "SIMULATION",
}


def _simulation(result: Analysis, keccak: Keccak256Port) -> dict[str, Any] | None:
    ev = result.simulation_evidence
    if ev is None:
        return None
    tx, call = result.transaction, result.call

    def address(value: bytes) -> str:
        return to_checksum(value, keccak)

    def changes(before: tuple[SimAccount, ...], after: tuple[SimAccount, ...],
                field: str) -> list[dict[str, Any]]:
        new = {a.address: getattr(a, field) for a in after}
        return [{"account": address(a.address), "role": role_of(tx, call, a.address),
                 "before": str(getattr(a, field)), "after": str(new[a.address]),
                 "delta": str(new[a.address] - getattr(a, field))}
                for a in before if new[a.address] != getattr(a, field)]

    return {
        "origin": "SIMULATION",
        "executed_on": "ANVIL_LOCAL_SIMULATOR",
        "chain_id": tx.chain_id,
        "real_execution": False,
        "on_chain_observation": False,
        "state_restored": True,
        "evidence_version": "simulation-evidence-v1",
        "local_tx_hash": "0x" + ev.local_tx_hash.hex(),
        "receipt": {"status": "REVERTED" if ev.reverted else "SUCCESS",
                    "block_number": str(ev.block_number), "gas_used": str(ev.gas_used),
                    "effective_gas_price": str(ev.effective_gas_price),
                    "fee_wei": str(ev.fee_wei)},
        "native_breakdown": {"value_wei": str(tx.value), "fee_wei": str(ev.fee_wei)},
        "target": {"address": address(tx.to), "has_code": ev.target_code_hash is not None,
                   "code_hash": None if ev.target_code_hash is None
                   else "0x" + ev.target_code_hash.hex()},
        "state_contract": {"address": address(ev.state_contract),
                           "symbol": ev.state_contract_symbol,
                           "decimals": ev.state_contract_decimals},
        "token_changes": changes(ev.before, ev.after, "token_units"),
        "native_changes": changes(ev.before, ev.after, "native_wei"),
        "allowance_changes": [{"owner": address(owner), "spender": address(spender),
                               "owner_role": role_of(tx, call, owner),
                               "spender_role": role_of(tx, call, spender),
                               "before": str(old), "after": str(new)}
                              for (owner, spender), (old, new)
                              in ev.allowance_changes().items()],
        "events": [{"kind": e.kind.value, "first": address(e.first), "second": address(e.second),
                    "value": str(e.value)} for e in ev.events],
    }


def _profile(profile: ContractProfile) -> dict[str, Any]:
    return {
        "profile_id": profile.profile_id,
        "profile_version": profile.profile_version,
        "chain_id": profile.chain_id,
        "standard": profile.standard,
        "symbol": profile.display_symbol,
        "decimals": profile.decimals,
        "origin": profile.origin.value,
        "source": profile.source,
        "reviewed_at": _timestamp(profile.reviewed_at),
        "review_valid_until": _timestamp(profile.review_valid_until),
        "legitimacy": "NOT_ASSESSED",  # perfil técnico não é reconhecimento nem reputação
    }


def _counterparties(items: tuple[CounterpartyRecognition, ...] | None,
                    keccak: Keccak256Port) -> list[dict[str, Any]] | None:
    if items is None:
        return None
    return [{
        "role": c.role,
        "address": to_checksum(c.address, keccak),
        "recognition": c.recognition.status.value,
        "label": c.recognition.label if c.recognition.status is RecognitionStatus.KNOWN
        else None,
        "registry_version": None if c.recognition.registry_version is None else {
            "trust_epoch": c.recognition.registry_version[0],
            "sequence": c.recognition.registry_version[1]},
    } for c in items]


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
    return _with_context(api, "TRANSACTION_ANALYSIS", _analysis(result, api))


@router.get("/catalog")
def catalog(api: TransactionDep, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "abi_catalog_version": ABI_CATALOG_VERSION,
        # 1.1.0 com a consulta de reconhecimento ligada; 1.0.0 sem ela.
        "ruleset_version": api.analyze.ruleset_version,
        "chain_id": ALLOWED_CHAIN_ID,
        "networks": [_network(network) for network in NETWORKS],
        "functions": [{"function_id": s.function_id, "signature": s.signature,
                       "selector": "0x" + s.selector.hex(),
                       "semantic_type": s.semantic_type.value,
                       "requires_profile": s.requires_profile} for s in ACTIONS],
        "profiles": len(PROFILES),
        # Só perfis de contratos sintéticos da rede local (ADR-0016, nota de 2026-12-06).
        "contract_profiles": [{**_profile(p), "address": to_checksum(p.address, api.keccak)}
                              for p in PROFILES],
        "rules": [{"rule_id": r.rule_id, "reason_code": r.reason_code, "level": r.level.value}
                  for r in RULES],
    }


def _event(event: DecodedEvent, keccak: Keccak256Port) -> dict[str, Any]:
    roles = {"TRANSFER": ("from", "to"), "APPROVAL": ("owner", "spender"),
             "APPROVAL_FOR_ALL": ("owner", "operator")}[event.kind.value]
    return {
        "kind": event.kind.value,
        "contract": to_checksum(event.contract, keccak),
        roles[0]: to_checksum(event.first, keccak),
        roles[1]: to_checksum(event.second, keccak),
        "amount": None if event.amount is None else str(event.amount),
        "token_id": None if event.token_id is None else str(event.token_id),
        "approved": event.approved,
    }


def _external(ext: ExternalDecoding, keccak: Keccak256Port) -> dict[str, Any]:
    """Decodificação auxiliar (ADR-0021): sempre rotulada como fonte externa e nunca como prova
    de legitimidade. Não muda nada em `analysis`."""
    def address(value: bytes | None) -> str | None:
        return None if value is None else to_checksum(value, keccak)

    def param(p: AuxParam) -> dict[str, Any]:
        value: Any
        if p.abi_type == "address" and isinstance(p.value, bytes):
            value = to_checksum(p.value, keccak)
        elif isinstance(p.value, bool):
            value = p.value
        elif isinstance(p.value, bytes):
            value = "0x" + p.value.hex()
        else:
            value = str(p.value)  # inteiros em decimal, sem float
        return {"name": p.name, "type": p.abi_type, "value": value}

    return {
        "status": ext.status.value,
        "source": ext.source,
        "label": "EXTERNAL_SOURCE_SOURCIFY",
        "auxiliary": True,
        "chain_id": ext.chain_id,
        "contract": address(ext.contract),
        "abi_address": address(ext.abi_address),
        "match": None if ext.match is None else ext.match.value,
        "runtime_match": None if ext.runtime_match is None else ext.runtime_match.value,
        "creation_match": None if ext.creation_match is None else ext.creation_match.value,
        "bytecode_hash": None if ext.bytecode_hash is None else "0x" + ext.bytecode_hash.hex(),
        "checked_at": _timestamp(ext.checked_at),
        "function": None if ext.function is None else {
            "name": ext.function.name, "signature": ext.function.signature,
            "selector": "0x" + ext.function.selector.hex()},
        "params": [param(p) for p in ext.params],
        "proxy": None if ext.proxy is None else {
            "standard": ext.proxy.standard,
            "implementation": address(ext.proxy.implementation),
            "beacon": address(ext.proxy.beacon), "admin": address(ext.proxy.admin)},
        "reasons": list(ext.reasons),
    }


def _wei(value: int | None) -> str | None:
    return None if value is None else str(value)


def _fees(read: ChainRead, network: Network) -> dict[str, Any]:
    """ADR-0026: gás e taxas em inteiros (wei, em decimal). A taxa de execução só existe com
    receipt e `effectiveGasPrice`; nada é estimado. `l1_fee` só aparece em rollups que a
    informam."""
    tx, receipt = read.transaction, read.receipt
    price = None if receipt is None else receipt.effective_gas_price
    fee = None if receipt is None or price is None else receipt.gas_used * price
    return {
        "tx_type": tx.tx_type,
        "gas_limit": _wei(tx.gas_limit),
        "gas_price": _wei(tx.gas_price),
        "max_fee_per_gas": _wei(tx.max_fee_per_gas),
        "max_priority_fee_per_gas": _wei(tx.max_priority_fee_per_gas),
        "effective_gas_price": _wei(price),
        "execution_fee": _wei(fee),
        "execution_fee_display": None if fee is None
        else format_units(fee, network.native_decimals),
        "l1_fee": _wei(None if receipt is None else receipt.l1_fee),
        "fee_unit": network.native_symbol,
    }


def _block(read: ChainRead) -> dict[str, Any] | None:
    block = read.block
    if block is None:
        return None
    return {
        "number": str(block.number),
        "hash": "0x" + block.hash.hex(),
        "timestamp": str(block.timestamp),
        "time": _timestamp(datetime.fromtimestamp(block.timestamp, UTC)),
        "gas_used": str(block.gas_used),
        "gas_limit": str(block.gas_limit),
        "transaction_count": block.transaction_count,
    }


def _lookup(result: Lookup, api: TransactionApi) -> dict[str, Any]:
    body: dict[str, Any] = {
        "result": result.outcome.value,
        "source": "PUBLIC_NETWORK_READ",
        "origin": "ON_CHAIN_OBSERVATION",  # dados lidos da rede pública; a VERITY não executa
        "network": _network(result.network),
        "tx_hash": "0x" + result.tx_hash.hex(),
        "limitations": [limitation.value for limitation in result.limitations],
        "checked_at": _timestamp(api.clock()),
    }
    if result.outcome is LookupOutcome.UNAVAILABLE and result.failure is not None:
        body["reason_codes"] = [result.failure.value]
    read = result.read
    if read is None:
        return body
    tx, receipt = read.transaction, read.receipt
    body["on_chain"] = {
        "status": transaction_status(read).value,
        "block_number": None if tx.block_number is None else str(tx.block_number),
        "latest_block": str(read.latest_block),
        "confirmations": None if tx.block_number is None
        else str(max(0, read.latest_block - tx.block_number + 1)),
        "from": to_checksum(tx.sender, api.keccak),
        "to": None if tx.to is None else to_checksum(tx.to, api.keccak),
        "value": str(tx.value),
        "value_display": format_units(tx.value, result.network.native_decimals),
        "value_unit": result.network.native_symbol,
        "nonce": str(tx.nonce),
        "gas_used": None if receipt is None else str(receipt.gas_used),
        # Código no destino agora (bloco mais recente), não necessariamente na época da transação.
        "destination_has_code": None if read.destination_code_size is None
        else read.destination_code_size > 0,
        "rpc_role": read.role.value,
        "attempts": read.attempts,
        "duration_ms": read.duration_ms,
        **_fees(read, result.network),
        "block": _block(read),
    }
    body["events"] = [_event(event, api.keccak) for event in result.events]
    body["unknown_logs"] = result.unknown_logs
    # Os eventos vêm do receipt. Sem receipt, a lista vazia quer dizer "desconhecidos", não
    # "nenhum evento".
    body["events_available"] = receipt is not None
    body["analysis"] = None if result.analysis is None else _analysis(result.analysis, api)
    body["external_decoding"] = (None if result.external is None
                                 else _external(result.external, api.keccak))
    return body


@router.post("/lookups")
def lookup(body: LookupRequest, api: TransactionDep, response: Response) -> dict[str, Any]:
    """Consulta somente leitura de uma transação publicada numa rede da D3 (ADR-0020)."""
    response.headers["Cache-Control"] = "no-store"
    try:
        result = api.lookup.execute(chain_id=body.chain_id, tx_hash=body.tx_hash)
    except TransactionRejectedError as rejected:
        return {"result": "REJECTED", "reason_codes": [rejected.reason.value],
                "field": rejected.field, "checked_at": _timestamp(api.clock())}
    return _with_context(api, "TRANSACTION_LOOKUP", _lookup(result, api))


@router.get("/networks")
def networks(api: TransactionDep, response: Response) -> dict[str, Any]:
    """Redes aceitas e a disponibilidade de leitura de cada uma. Nunca expõe endpoint."""
    response.headers["Cache-Control"] = "no-store"
    items = []
    for network in NETWORKS:
        if network.public:
            # ADR-0026: habilitada (EVM_RPC_ENABLED_CHAINS) e configurada (RPC primário) são
            # informações separadas; só as duas juntas permitem consulta.
            config = api.reader.configuration(network.chain_id)
            read = api.reader.availability(network.chain_id).value
            enabled, configured = config.enabled, config.configured
        else:
            read, enabled, configured = "LOCAL_ONLY", None, None
        items.append({**_network(network), "read": read, "enabled": enabled,
                      "configured": configured, "analysis": "STATIC"})
    return {"networks": items, "read_values": [v.value for v in ReadAvailability] + ["LOCAL_ONLY"]}
