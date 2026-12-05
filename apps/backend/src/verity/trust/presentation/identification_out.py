"""Serialização do bloco `identification` (ADR-0028), comum às rotas existentes e ao
roteador. Só fatos e códigos; nada de valor consultado além do domínio ou endereço analisado."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from verity.trust.domain.correlation import (
    IDENTIFICATION_NOTICE,
    RULESET_VERSION,
    EntityIdentification,
    EvidenceItem,
    SignalItem,
    findings,
)
from verity.trust.domain.entities import Entity, EntityType
from verity.trust.domain.model import VerificationResult


def time_out(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def registry_out(result: VerificationResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    version = result.registry_version
    return {"state": result.state.value,
            "reason_codes": [r.value for r in result.reason_codes],
            "registry_version": None if version is None else {
                "trust_epoch": version.trust_epoch, "sequence": version.sequence},
            "checked_at": time_out(result.checked_at),
            "next_safe_action": result.next_safe_action}


def signal_out(item: SignalItem) -> dict[str, Any]:
    return {"code": item.code.value, "rule": item.rule, "source": item.source,
            "detail": item.detail}


def evidence_out(item: EvidenceItem) -> dict[str, Any]:
    body: dict[str, Any] = {"source": item.source.value, "source_name": item.source_name,
                            "queried_at": time_out(item.queried_at),
                            "duration_ms": item.duration_ms, "outcome": item.outcome.value,
                            "cache_age_s": item.cache_age_s}
    if item.rdap is not None:
        holder = item.rdap.holder
        body["rdap"] = {
            "status_active": item.rdap.status_active,
            "holder": {"kind": holder.kind.value, "name": holder.name, "cnpj": holder.cnpj},
            "registered_at": time_out(item.rdap.registered_at),
            "expires_at": time_out(item.rdap.expires_at), "registrar": item.rdap.registrar,
            "nameserver_count": item.rdap.nameserver_count,
            "dnssec_signed": item.rdap.dnssec_signed}
    if item.dns is not None:
        d = item.dns
        body["dns"] = {"resolves": d.resolves, "nameserver_count": d.nameserver_count,
                       "has_mx": d.has_mx, "has_spf": d.has_spf, "has_dmarc": d.has_dmarc,
                       "dnssec_resolver_ad": d.dnssec_resolver_ad,
                       "dnssec_scope": "RESOLVER_INDICATION_ONLY"}
    if item.feed_listed is not None:
        body["feed_listed"] = item.feed_listed
    if item.official:
        body["official"] = [official_out(m.dataset, m.legal_name, m.institution_type)
                            for m in item.official]
    if item.evm is not None:
        e = item.evm
        body["evm"] = {"found": e.found, "has_code": e.has_code, "tx_status": e.tx_status,
                       "confirmations": e.confirmations, "source_match": e.source_match}
    return body


def identification_out(value: EntityIdentification | None) -> dict[str, Any] | None:
    if value is None:
        return None
    holder = value.holder
    return {
        "domain_identification": value.domain_identification.value,
        "institution": value.institution.value,
        "holder": None if holder is None else {"kind": holder.kind.value, "name": holder.name,
                                               "cnpj": holder.cnpj},
        "official_matches": [official_out(m.dataset, m.legal_name, m.institution_type)
                             for m in value.official_matches],
        "signals": [signal_out(s) for s in value.signals],
        "completeness": value.completeness.value,
        "unavailable_sources": list(value.unavailable_sources),
        "evidence": [evidence_out(e) for e in value.evidence],
    }


# Proveniência e atribuição dos conjuntos CVM/BCB (ODbL 1.0, metadados CKAN oficiais conferidos
# em 2026-12-05). A atribuição da cláusula 4.3 acompanha cada resultado que usa a base.
DATASET_PROVENANCE: dict[str, dict[str, str]] = {
    "cvm-intermed": {"publisher": "Comissão de Valores Mobiliários (CVM)",
                     "title": "Participantes Intermediários: Informação Cadastral",
                     "url": "https://dados.cvm.gov.br/dataset/intermed-cad"},
    "cvm-cia-aberta": {"publisher": "Comissão de Valores Mobiliários (CVM)",
                       "title": "Cias Abertas: Informação Cadastral",
                       "url": "https://dados.cvm.gov.br/dataset/cia_aberta-cad"},
    "bcb-processos-autorizacao": {
        "publisher": "Banco Central do Brasil (BCB/Deorf)", "title": "Processos de autorização",
        "url": "https://dadosabertos.bcb.gov.br/dataset/processos-de-autorizacao"},
}
ODBL_URL = "https://opendatacommons.org/licenses/odbl/1-0/"


def official_out(dataset: str, legal_name: str, institution_type: str) -> dict[str, Any]:
    provenance = DATASET_PROVENANCE.get(dataset)
    body: dict[str, Any] = {"dataset": dataset, "legal_name": legal_name,
                            "institution_type": institution_type}
    if provenance is not None:
        body["provenance"] = {**provenance, "license": "ODbL-1.0", "license_url": ODBL_URL,
                              "attribution": (f"Contém informações de {provenance['title']} "
                                              f"({provenance['publisher']}), disponibilizadas "
                                              "sob a Open Database License (ODbL) 1.0.")}
    return body


def route_identification(entity: Entity, value: EntityIdentification,
                         registry: VerificationResult) -> dict[str, Any]:
    """Bloco aditivo das rotas `/verifications` e `/verifications/message`."""
    body = identification_out(value) or {}
    body["ruleset_version"] = RULESET_VERSION
    body["notice"] = IDENTIFICATION_NOTICE
    body["findings"] = [f.value for f in findings(
        value, registry.state.value, tuple(r.value for r in registry.reason_codes))]
    if entity.domain is not None:
        body["domain"] = {"host": entity.domain.host, "registrable": entity.domain.registrable,
                          "subdomain": entity.domain.host != entity.domain.registrable,
                          "suffix": entity.domain.suffix,
                          "restricted_category": entity.domain.restricted_category}
    if entity.type is EntityType.EVM_ADDRESS:
        body["evm"] = {"value": entity.evm_value}
    return body
