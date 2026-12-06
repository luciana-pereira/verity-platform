"""Contexto de análise da Lina (ADR-0027, emenda da Fase 4).

Projeção somente leitura e por allowlist das respostas públicas (`/api/v1`) do motor
determinístico: verificação de canal, verificação de mensagem, análise estática de transação e
consulta on-chain (com a decodificação auxiliar do Sourcify, quando houver).

Regras:
- só campos listados aqui; qualquer outro é ignorado;
- códigos precisam ter o formato de código (`A-Z`, dígitos e `_`); valores fora dele são recusados;
- identificadores consultados (domínio, e-mail, telefone, endereços, hashes) nunca entram;
- nomes vindos de ABI externa só passam como identificador simples (anti prompt injection);
- textos próprios da VERITY passam por `redact` e por limite de tamanho;
- formato inesperado recusa o contexto inteiro (`ContextRejectedError`); a análise não muda.
"""

import json
import re
from collections.abc import Callable, Mapping
from enum import StrEnum
from typing import Any, Final

from verity.lina_chat.domain.privacy import redact

MAX_CONTEXT_JSON_CHARS: Final = 8000
MAX_ITEMS: Final = 20
MAX_TEXT: Final = 300
_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SIGNATURE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\([a-z0-9\[\],]{0,200}\)")
_ABI_TYPE = re.compile(r"[a-z0-9\[\]]{1,32}")
_DECIMAL = re.compile(r"(0|[1-9][0-9]{0,77})(\.[0-9]{1,78})?")


class ContextKind(StrEnum):
    VERIFICATION = "VERIFICATION"
    MESSAGE_VERIFICATION = "MESSAGE_VERIFICATION"
    TRANSACTION_ANALYSIS = "TRANSACTION_ANALYSIS"
    TRANSACTION_LOOKUP = "TRANSACTION_LOOKUP"
    ENTITY_VERIFICATION = "ENTITY_VERIFICATION"  # Roteador Unificado (ADR-0028)


class ContextRejectedError(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason  # código fixo, seguro para log


def _fail(reason: str) -> ContextRejectedError:
    return ContextRejectedError(reason)


def _map(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _fail(f"{name}_NOT_OBJECT")
    return value


def _list(value: Any, name: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise _fail(f"{name}_NOT_LIST")
    return value[:MAX_ITEMS]


def _code(value: Any, name: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not _CODE.fullmatch(value):
        raise _fail(f"{name}_NOT_CODE")
    return value


def _codes(value: Any, name: str) -> list[str]:
    return [c for c in (_code(v, name) for v in _list(value, name)) if c is not None]


def _bool(value: Any, name: str, optional: bool = True) -> bool | None:
    if value is None and optional:
        return None
    if not isinstance(value, bool):
        raise _fail(f"{name}_NOT_BOOL")
    return value


def _int(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 2**63:
        raise _fail(f"{name}_NOT_INT")
    return value


def _decimal(value: Any, name: str) -> str | None:
    """Quantidades já formatadas pela VERITY (texto decimal, sem float)."""
    if value is None:
        return None
    if not isinstance(value, str) or not _DECIMAL.fullmatch(value):
        raise _fail(f"{name}_NOT_DECIMAL")
    return value


def _text(value: Any) -> str | None:
    """Texto escrito pela própria VERITY (políticas e justificativas), reduzido e sem dados."""
    if not isinstance(value, str) or not value.strip():
        return None
    clean, _ = redact(value.strip()[:MAX_TEXT])
    return clean


def _rule(value: Any) -> str | None:
    """Identificador de regra do RuleSet (`R-TX-001`), levado ao formato de código."""
    return _code(value.replace("-", "_") if isinstance(value, str) else None, "RULE")


def _ident(value: Any) -> str | None:
    return value if isinstance(value, str) and _IDENT.fullmatch(value) else None


def _signature(value: Any) -> str | None:
    return value if isinstance(value, str) and _SIGNATURE.fullmatch(value) else None


def _amount(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    amount = _map(value, "AMOUNT")
    unit = amount.get("unit")
    return {"display": _decimal(amount.get("display"), "AMOUNT"),
            "unit": unit if isinstance(unit, str) and _IDENT.fullmatch(unit) else None}


# ---------------------------------------------------------------- identificação (ADR-0028)


def _route_identification(value: Any) -> dict[str, Any] | None:
    """Bloco `identification` das rotas principais, só com códigos. Ficam de fora o domínio,
    o host, o endereço da carteira, os nomes de fonte e qualquer valor consultado."""
    if value is None:
        return None
    ident = _map(value, "IDENTIFICATION")
    return {
        "findings": _codes(ident.get("findings"), "FINDING"),
        "domain_identification": _code(ident.get("domain_identification"), "IDENT"),
        "institution": _code(ident.get("institution"), "INSTITUTION"),
        "holder": _holder(ident.get("holder")),
        # Só código e regra: o detalhe (marca da lista, categoria) fica de fora da projeção.
        "signals": [{"code": _code(_map(s, "SIGNAL").get("code"), "SIGNAL"),
                     "rule": _rule(s.get("rule"))} for s in _list(ident.get("signals"), "SIGNALS")],
        "completeness": _code(ident.get("completeness"), "COMPLETENESS"),
        "subdomain": _bool(_map(ident["domain"], "DOMAIN").get("subdomain"), "SUBDOMAIN")
        if ident.get("domain") is not None else None,
        "evidence": [{"source": _code(_map(e, "EVIDENCE").get("source"), "SOURCE"),
                      "outcome": _code(e.get("outcome"), "OUTCOME")}
                     for e in _list(ident.get("evidence"), "EVIDENCE")],
    }


# ---------------------------------------------------------------- verificação de canais


def _verification(body: Mapping[str, Any]) -> dict[str, Any]:
    version = body.get("registry_version")
    code = body.get("reference_code")
    bound = [] if code is None else _list(_map(code, "REFERENCE").get("bound_channels"),
                                          "BOUND")
    return {
        "input_type": _code(body.get("input_type"), "INPUT_TYPE", optional=True),
        "state": _code(body.get("state"), "STATE"),
        "reason_codes": _codes(body.get("reason_codes"), "REASON"),
        "registry_sequence": None if version is None
        else _int(_map(version, "VERSION").get("sequence"), "SEQUENCE"),
        "next_safe_action": _text(body.get("next_safe_action")),
        "identification": _route_identification(body.get("identification")),
        "reference_code_channels": [{
            "channel_type": _code(_map(c, "CHANNEL").get("channel_type"), "CHANNEL"),
            "state": _code(c.get("state"), "STATE"),
            "reason_code": _code(c.get("reason_code"), "REASON")} for c in bound],
    }


def _message(body: Mapping[str, Any]) -> dict[str, Any]:
    analysis = body.get("analysis")
    heuristic = None
    if analysis is not None:
        a = _map(analysis, "PHISHING")
        heuristic = {
            "correlation": _code(a.get("correlation"), "CORRELATION", optional=True),
            "summary": _text(a.get("summary")),
            "indicators": [{
                "code": _code(_map(i, "INDICATOR").get("code"), "INDICATOR"),
                "level": _code(i.get("level"), "LEVEL", optional=True),
                "occurrences": _int(i.get("occurrences"), "OCCURRENCES"),
                "justification": _text(i.get("justification"))}
                for i in _list(a.get("indicators"), "INDICATORS")],
            "links": [{
                "obfuscated": _bool(_map(link, "LINK").get("obfuscated"), "OBFUSCATED"),
                "registry_state": _code(link.get("registry_state"), "STATE", optional=True),
                "signals": _codes(link.get("signals"), "SIGNAL")}
                for link in _list(a.get("links"), "LINKS")],
            "limitations": [t for t in (_text(x) for x in _list(a.get("limitations"), "LIM"))
                            if t],
        }
    return {
        "state": _code(body.get("state"), "STATE", optional=True),
        "next_safe_action": _text(body.get("next_safe_action")),
        "notices": _codes(body.get("notices"), "NOTICE"),
        "items": [{
            "input_type": _code(_map(item, "ITEM").get("input_type"), "INPUT_TYPE"),
            "state": _code(item.get("state"), "STATE"),
            "reason_codes": _codes(item.get("reason_codes"), "REASON"),
            "identification": _route_identification(item.get("identification")),
            "evidence_limitation": _code(item.get("evidence_limitation"), "LIMITATION",
                                         optional=True)}
            for item in _list(body.get("items"), "ITEMS")],
        "phishing_analysis": heuristic,
    }


# ---------------------------------------------------------------- transações


def _network(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    network = _map(value, "NETWORK")
    name = network.get("name")
    return {"chain_id": _int(network.get("chain_id"), "CHAIN_ID"),
            "name": _text(name) if isinstance(name, str) else None}


def _call(value: Any) -> dict[str, Any]:
    call = _map(value, "CALL")
    params = []
    for raw in _list(call.get("params"), "PARAMS"):
        param = _map(raw, "PARAM")
        abi_type = param.get("type")
        abi_type = abi_type if isinstance(abi_type, str) and _ABI_TYPE.fullmatch(abi_type) \
            else None
        shown = param.get("value")
        # Endereços e bytes não vão ao modelo; números e booleanos, sim.
        keep = abi_type is not None and (abi_type.startswith(("uint", "int")) or abi_type == "bool")
        params.append({"name": _ident(param.get("name")), "type": abi_type,
                       "value": shown if keep and isinstance(shown, str)
                       and re.fullmatch(r"(true|false|-?[0-9]{1,78})", shown) else None})
    return {
        "decoding_status": _code(call.get("decoding_status"), "DECODING"),
        "function_id": None if call.get("function_id") is None
        else _rule(call.get("function_id")),  # F-03 vira F_03
        "signature": _signature(call.get("signature")),
        "semantic_type": _code(call.get("semantic_type"), "SEMANTIC", optional=True),
        "semantics_confirmed": _bool(call.get("semantics_confirmed"), "CONFIRMED"),
        "params": params,
    }


def _simulation_facts(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    sim = _map(value, "SIMULATION_EVIDENCE")
    receipt = _map(sim.get("receipt") or {}, "RECEIPT")
    return {
        "origin": _code(sim.get("origin"), "ORIGIN"),
        "real_execution": _bool(sim.get("real_execution"), "REAL_EXECUTION", optional=False),
        "on_chain_observation": _bool(sim.get("on_chain_observation"), "ON_CHAIN",
                                      optional=False),
        "receipt_status": _code(receipt.get("status"), "RECEIPT_STATUS"),
        "token_changes": len(_list(sim.get("token_changes"), "TOKEN_CHANGES")),
        "allowance_changes": len(_list(sim.get("allowance_changes"), "ALLOWANCE_CHANGES")),
        "native_changes": len(_list(sim.get("native_changes"), "NATIVE_CHANGES")),
        "events": len(_list(sim.get("events"), "EVENTS")),
    }


def _analysis(body: Mapping[str, Any]) -> dict[str, Any]:
    if body.get("result") == "REJECTED":
        return {"result": "REJECTED", "reason_codes": _codes(body.get("reason_codes"), "REASON")}
    tx = _map(body.get("transaction") or {}, "TRANSACTION")
    contract = _map(body.get("contract") or {}, "CONTRACT")
    profile = contract.get("profile")
    summary = _map(body.get("summary") or {}, "SUMMARY")
    findings = [_map(f, "FINDING") for f in _list(body.get("findings"), "FINDINGS")] \
        if len(body.get("findings") or []) <= 64 else []
    return {
        "result": _code(body.get("result"), "RESULT"),
        "mode": _code(body.get("mode"), "MODE"),
        "ruleset_version": _text(body.get("ruleset_version")),
        "network": _network(body.get("network")),
        "native_value": {"display": _decimal(tx.get("value_display"), "VALUE"),
                         "unit": _ident(tx.get("value_unit"))},
        "calldata_bytes": _int(tx.get("calldata_bytes"), "CALLDATA"),
        # Perfil técnico (ADR-0016): só estado, padrão, símbolo, origem e se o código foi
        # conferido. Endereço, hash do código, caminho da fonte e datas ficam de fora.
        "contract_profile_status": _code(contract.get("profile_status"), "PROFILE_STATUS",
                                         optional=True),
        "contract_profile": None if profile is None else {
            "standard": _code(_map(profile, "PROFILE").get("standard"), "STANDARD",
                              optional=True),
            "symbol": _ident(profile.get("symbol")),
            "origin": _code(profile.get("origin"), "ORIGIN", optional=True),
            "code_checked": _bool(profile.get("code_checked"), "CODE_CHECKED"),
            "legitimacy": _code(profile.get("legitimacy"), "LEGITIMACY", optional=True)},
        "call": _call(body.get("call")),
        "permissions": [{
            "kind": _code(_map(p, "PERMISSION").get("kind"), "KIND"),
            "unlimited": _bool(p.get("unlimited"), "UNLIMITED"),
            "confirmed": _bool(p.get("confirmed"), "CONFIRMED"),
            "amount": _amount(p.get("amount"))} for p in _list(body.get("permissions"), "PERM")],
        "movements": [{
            "kind": _code(_map(m, "MOVEMENT").get("kind"), "KIND"),
            "confirmed": _bool(m.get("confirmed"), "CONFIRMED"),
            "amount": _amount(m.get("amount"))} for m in _list(body.get("movements"), "MOV")],
        # Regras acionadas ou não avaliadas; as não acionadas ficam só como contagem.
        "findings": [{
            "rule_id": _rule(f.get("rule_id")),
            "outcome": _code(f.get("outcome"), "OUTCOME"),
            "level": _code(f.get("level"), "LEVEL"),
            "reason_code": _code(f.get("reason_code"), "REASON")}
            for f in findings if f.get("outcome") != "NOT_TRIGGERED"],
        "rules_not_triggered": sum(1 for f in findings if f.get("outcome") == "NOT_TRIGGERED"),
        "highest_level": _code(summary.get("highest_level"), "LEVEL", optional=True),
        "undetermined": _bool(summary.get("undetermined"), "UNDETERMINED"),
        "not_evaluated": [_rule(x) for x in _list(summary.get("not_evaluated"),
                                                  "NOT_EVALUATED")],
        "simulation": _code(body.get("simulation"), "SIMULATION", optional=True),
        "simulation_reason": _code(body.get("simulation_reason"), "SIMULATION_REASON",
                                   optional=True),
        # D-TX-5: só o resultado e contagens. Endereços, hashes, valores e o hash local da
        # simulação ficam de fora.
        "simulation_evidence": _simulation_facts(body.get("simulation_evidence")),
        "limitations": _codes(body.get("limitations"), "LIMITATION"),
        # Design §7: só o papel e o estado do reconhecimento. Endereço, rótulo e versão do
        # registro ficam de fora.
        "counterparties": [{
            "role": _ident(_map(c, "COUNTERPARTY").get("role")),
            "recognition": _code(c.get("recognition"), "RECOGNITION")}
            for c in _list(body.get("counterparties"), "COUNTERPARTIES")],
    }


def _external(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    ext = _map(value, "EXTERNAL")
    function = ext.get("function")
    proxy = ext.get("proxy")
    return {
        "source": "SOURCIFY",
        "auxiliary": True,
        "status": _code(ext.get("status"), "EXT_STATUS"),
        "match": None if ext.get("match") is None else _ident(ext.get("match")),
        "runtime_match": None if ext.get("runtime_match") is None
        else _ident(ext.get("runtime_match")),
        "creation_match": None if ext.get("creation_match") is None
        else _ident(ext.get("creation_match")),
        "function": None if function is None else {
            "name": _ident(_map(function, "FUNCTION").get("name")),
            "signature": _signature(function.get("signature"))},
        "params": [{"name": _ident(_map(p, "EXT_PARAM").get("name")),
                    "type": p.get("type") if isinstance(p.get("type"), str)
                    and _ABI_TYPE.fullmatch(p["type"]) else None}
                   for p in _list(ext.get("params"), "EXT_PARAMS")],
        "proxy_standard": None if proxy is None
        else _text(_map(proxy, "PROXY").get("standard")),
        "reasons": _codes(ext.get("reasons"), "EXT_REASON"),
    }


def _block(value: Any) -> dict[str, Any] | None:
    """Cabeçalho do bloco (ADR-0026), sem o hash. None: pendente ou indisponível."""
    if value is None:
        return None
    block = _map(value, "BLOCK")
    time = block.get("time")
    return {"number": _decimal(block.get("number"), "BLOCK_NUMBER"),
            "time_utc": time if isinstance(time, str)
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", time)
            else None,
            "transaction_count": _int(block.get("transaction_count"), "TX_COUNT")}


def _lookup(body: Mapping[str, Any]) -> dict[str, Any]:
    result = _code(body.get("result"), "RESULT")
    facts: dict[str, Any] = {
        "result": result,
        "network": _network(body.get("network")),
        "reason_codes": _codes(body.get("reason_codes"), "REASON"),
        "limitations": _codes(body.get("limitations"), "LIMITATION"),
    }
    chain = body.get("on_chain")
    if chain is not None:
        c = _map(chain, "ON_CHAIN")
        facts["on_chain"] = {
            "status": _code(c.get("status"), "TX_STATUS"),
            "confirmations": _decimal(c.get("confirmations"), "CONFIRMATIONS"),
            "native_value": {"display": _decimal(c.get("value_display"), "VALUE"),
                             "unit": _ident(c.get("value_unit"))},
            "gas_used": _decimal(c.get("gas_used"), "GAS"),
            "destination_has_code": _bool(c.get("destination_has_code"), "HAS_CODE"),
            "contract_creation": c.get("to") is None,
            "rpc_role": _code(c.get("rpc_role"), "ROLE", optional=True),
            # Blockchain Reader (ADR-0026): gás e taxas como a rede informou; nada estimado.
            "tx_type": _int(c.get("tx_type"), "TX_TYPE"),
            "gas_limit": _decimal(c.get("gas_limit"), "GAS_LIMIT"),
            "effective_gas_price_wei": _decimal(c.get("effective_gas_price"), "GAS_PRICE"),
            "execution_fee": {"display": _decimal(c.get("execution_fee_display"), "FEE"),
                              "unit": _ident(c.get("fee_unit"))},
            "l1_fee_wei": _decimal(c.get("l1_fee"), "L1_FEE"),
            "block": _block(c.get("block")),
        }
        facts["events"] = [{
            "kind": _code(_map(e, "EVENT").get("kind"), "EVENT_KIND"),
            "amount": _decimal(e.get("amount"), "EVENT_AMOUNT"),
            "token_id": _decimal(e.get("token_id"), "TOKEN_ID"),
            "approved": _bool(e.get("approved"), "APPROVED")}
            for e in _list(body.get("events"), "EVENTS")]
        facts["unknown_logs"] = _int(body.get("unknown_logs"), "UNKNOWN_LOGS")
        analysis = body.get("analysis")
        facts["analysis"] = None if analysis is None else _analysis(_map(analysis, "ANALYSIS"))
        facts["external_decoding"] = _external(body.get("external_decoding"))
    return facts


def _holder(value: Any) -> dict[str, Any] | None:
    """Só o tipo de titular. Razão social e CNPJ não entram: a explicação usa o código
    `domain_identification`, e o nome de empresário individual (MEI) é nome de pessoa física."""
    if value is None:
        return None
    return {"kind": _code(_map(value, "HOLDER").get("kind"), "HOLDER_KIND")}


def _entity_signals(value: Any) -> list[dict[str, Any]]:
    return [{"code": _code(_map(s, "SIGNAL").get("code"), "SIGNAL"),
             "rule": _rule(s.get("rule")),
             "detail": _text(s.get("detail"))} for s in _list(value, "SIGNALS")]


def _entities(body: Mapping[str, Any]) -> dict[str, Any]:
    items = []
    for raw in _list(body.get("entities"), "ENTITIES"):
        entity = _map(raw, "ENTITY")
        registry = entity.get("registry")
        identification = entity.get("identification")
        pix = entity.get("pix")
        ident = None
        if identification is not None:
            i = _map(identification, "IDENTIFICATION")
            ident = {
                "domain_identification": _code(i.get("domain_identification"), "IDENT"),
                "institution": _code(i.get("institution"), "INSTITUTION"),
                "holder": _holder(i.get("holder")),
                "official_datasets": [_text(_map(m, "OFFICIAL").get("dataset"))
                                      for m in _list(i.get("official_matches"), "OFFICIAL")],
                "signals": _entity_signals(i.get("signals")),
                "completeness": _code(i.get("completeness"), "COMPLETENESS"),
                "evidence": [{"source": _code(_map(e, "EVIDENCE").get("source"), "SOURCE"),
                              "outcome": _code(e.get("outcome"), "OUTCOME")}
                             for e in _list(i.get("evidence"), "EVIDENCE")],
            }
        items.append({
            # Valores consultados (domínio, endereço, telefone, códigos) nunca entram.
            "type": _code(entity.get("type"), "ENTITY_TYPE"),
            "origin": _code(entity.get("origin"), "ORIGIN", optional=True),
            "registry": None if registry is None else {
                "state": _code(_map(registry, "REGISTRY").get("state"), "STATE"),
                "reason_codes": _codes(registry.get("reason_codes"), "REASON")},
            "pix": None if pix is None else {
                "crc_valid": _bool(_map(pix, "PIX").get("crc_valid"), "CRC"),
                "dynamic": _bool(pix.get("dynamic"), "DYNAMIC"),
                "key_type": _code(pix.get("key_type"), "KEY_TYPE")},
            "local_signals": _entity_signals(entity.get("local_signals")),
            "identification": ident,
        })
    return {"rejected": _code(body.get("rejected"), "REJECTED", optional=True),
            "evidence_enabled": _bool(body.get("evidence_enabled"), "EVIDENCE"),
            "entities": items}


_PROJECTIONS: Final[dict[ContextKind, Callable[[Mapping[str, Any]], dict[str, Any]]]] = {
    ContextKind.VERIFICATION: _verification,
    ContextKind.MESSAGE_VERIFICATION: _message,
    ContextKind.TRANSACTION_ANALYSIS: _analysis,
    ContextKind.TRANSACTION_LOOKUP: _lookup,
    ContextKind.ENTITY_VERIFICATION: _entities,
}


def project(kind: str, body: Mapping[str, Any]) -> dict[str, Any]:
    """Projeção autorizada de uma resposta do VERITY. Lança `ContextRejectedError`."""
    try:
        context_kind = ContextKind(kind)
    except ValueError as error:
        raise _fail("KIND") from error
    try:
        facts = _PROJECTIONS[context_kind](_map(body, "BODY"))
    except ContextRejectedError:
        raise
    except (AttributeError, KeyError, TypeError) as error:
        raise _fail("SHAPE") from error
    projected = {"kind": context_kind.value, "facts": facts}
    if len(json.dumps(projected, ensure_ascii=False)) > MAX_CONTEXT_JSON_CHARS:
        raise _fail("TOO_LARGE")
    return projected
