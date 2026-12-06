"""Rotas públicas de Trust (design §10). Ainda sem rate limit (Q-TR-5)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from trust_core import b64url_encode

from verity.trust.application.entity_router import VerifyEntities
from verity.trust.application.message import VerifyMessage
from verity.trust.application.odbl_export import ExportDerivedDatabase
from verity.trust.application.recognition import RecognitionQuery
from verity.trust.application.regulatory import LookupRegulatory
from verity.trust.application.verification import PublicRegistry, VerifyIdentifier
from verity.trust.domain.cadastral_evidence import (
    CadastralAssessment,
    DatasetFreshness,
    RegulatoryLookup,
    RegulatoryMatch,
    assess_cadastral,
)
from verity.trust.domain.cnpj import InvalidCnpjError, normalize_cnpj
from verity.trust.domain.model import (
    ChannelType,
    MessageVerificationResult,
    VerificationResult,
)
from verity.trust.domain.phishing_model import PhishingAnalysis
from verity.trust.domain.regulatory import attribution, derived_database_notice
from verity.trust.presentation.identification_out import route_identification

router = APIRouter(prefix="/api/v1", tags=["trust"])


# Fase 4 da Lina (ADR-0027): recebe a resposta pública já calculada e devolve um identificador
# opaco de contexto, ou None. Injetado pela raiz de composição só com a Lina conversacional
# ligada; sem ele, a resposta não muda. O publicador nunca altera a resposta.
ContextPublisher = Callable[[str, dict[str, Any]], str | None]


@dataclass(frozen=True)
class TrustApi:
    verify: VerifyIdentifier
    message: VerifyMessage
    registry: PublicRegistry
    regulatory: LookupRegulatory
    publish_context: ContextPublisher | None = None
    # Roteador Unificado de Entidades (ADR-0028); rota em `entity_api.py`.
    entities: VerifyEntities | None = None
    # Pacote público da base derivada CVM/BCB (ODbL 4.6, D-ODBL-1).
    derived_database: ExportDerivedDatabase | None = None
    # RecognitionQuery (Q-TX-5): consulta interna, sem rota HTTP; consumida por Transaction
    # Intelligence pela porta e ACL dele, ligadas na composição.
    recognition: RecognitionQuery | None = None


def _api(request: Request) -> TrustApi:
    api: TrustApi = request.app.state.trust
    return api


TrustDep = Annotated[TrustApi, Depends(_api)]


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_type: str = Field(max_length=32)
    # Limite de payload; o limite de domínio (P-TR-04, 2048) gera INPUT_INVALID.
    value: str = Field(max_length=8192)
    # Rede da carteira (`WALLET`): obrigatória para o veredito (D-2B-7 revisada) e usada nas
    # evidências de leitura pública (ADR-0028).
    chain_id: StrictInt | None = Field(default=None, ge=1, le=2**32)


class RegistryVersionOut(BaseModel):
    trust_epoch: int
    sequence: int


class BoundChannelOut(BaseModel):
    channel_type: str
    value: str
    display_label: str
    state: str
    reason_code: str


class ReferenceCodeOut(BaseModel):
    display_label: str
    bound_channels: list[BoundChannelOut]


class VerificationResponse(BaseModel):
    state: str
    reason_codes: list[str]
    registry_version: RegistryVersionOut | None
    checked_at: str
    next_safe_action: str
    reference_code: ReferenceCodeOut | None = None
    # Só presente com a Lina conversacional ligada (ADR-0027, Fase 4).
    analysis_context_id: str | None = None
    # Só presente com IDENTIFICATION_EVIDENCE_ENABLED (ADR-0028): evidências dinâmicas, à parte
    # do veredito. Nunca altera `state`, `reason_codes` nem `next_safe_action`.
    identification: dict[str, Any] | None = None


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Limite de payload; o limite de domínio (P-TR-05, 10 000) gera INPUT_INVALID.
    text: str = Field(max_length=20_000)
    # Rede para as carteiras encontradas no texto (ADR-0028). Sem ela, nenhuma rede é consultada.
    chain_id: StrictInt | None = Field(default=None, ge=1, le=2**32)


class MessageItemOut(VerificationResponse):
    input_type: str
    value_normalized: str | None
    start: int
    end: int
    # Motivo de não haver evidência para o item (ex.: carteira sem rede escolhida).
    evidence_limitation: str | None = None


class IndicatorOut(BaseModel):
    code: str
    level: str
    occurrences: int
    spans: list[list[int]]
    justification: str
class LinkAnalysisOut(BaseModel):
    start: int
    end: int
    host: str
    obfuscated: bool
    registry_state: str | None
    signals: list[str]
    justification: str
class PhishingAnalysisOut(BaseModel):
    """Análise heurística complementar (ADR-0023). Não é estado de verificação."""
    rules_version: str
    brands_version: str
    heuristic: bool
    indicators: list[IndicatorOut]
    links: list[LinkAnalysisOut]
    correlation: str
    summary: str
    limitations: list[str]
class MessageResponse(BaseModel):
    items: list[MessageItemOut]
    notices: list[str]
    state: str | None
    checked_at: str
    next_safe_action: str
    analysis: PhishingAnalysisOut | None = None
    analysis_context_id: str | None = None


def _timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fields(result: VerificationResult) -> dict[str, Any]:
    version = result.registry_version
    code = result.reference_code
    return {
        "state": result.state.value,
        "reason_codes": [reason.value for reason in result.reason_codes],
        "registry_version": None if version is None else RegistryVersionOut(
            trust_epoch=version.trust_epoch, sequence=version.sequence),
        "checked_at": _timestamp(result.checked_at),
        "next_safe_action": result.next_safe_action,
        "reference_code": None if code is None else ReferenceCodeOut(
            display_label=code.display_label,
            bound_channels=[BoundChannelOut(
                channel_type=c.channel_type.value, value=c.value, display_label=c.display_label,
                state=c.state.value, reason_code=c.reason.value) for c in code.bound_channels]),
    }


def _analysis(analysis: PhishingAnalysis | None) -> PhishingAnalysisOut | None:
    if analysis is None:
        return None
    return PhishingAnalysisOut(
        rules_version=analysis.rules_version, brands_version=analysis.brands_version,
        heuristic=analysis.heuristic,
        indicators=[IndicatorOut(code=i.code.value, level=i.level, occurrences=i.occurrences,
                                 spans=[[start, end] for start, end in i.spans],
                                 justification=i.justification) for i in analysis.indicators],
        links=[LinkAnalysisOut(
            start=link.start, end=link.end, host=link.host, obfuscated=link.obfuscated,
            registry_state=None if link.registry_state is None else link.registry_state.value,
            signals=[signal.value for signal in link.signals],
            justification=link.justification) for link in analysis.links],
        correlation=analysis.correlation.value, summary=analysis.summary,
        limitations=list(analysis.limitations))
def _message_response(result: MessageVerificationResult) -> MessageResponse:
    return MessageResponse(
        items=[MessageItemOut(input_type=item.input_type.value,
                              value_normalized=item.value_normalized, start=item.start,
                              end=item.end, **_fields(item.result)) for item in result.items],
        notices=[notice.value for notice in result.notices],
        state=None if result.state is None else result.state.value,
        checked_at=_timestamp(result.checked_at),
        next_safe_action=result.next_safe_action,
        analysis=_analysis(result.analysis),
    )


# `response_model_exclude_unset`: o identificador de contexto só aparece quando existe; os demais
# campos são sempre definidos explicitamente e continuam iguais.
@router.post("/verifications", response_model_exclude_unset=True)
def verify(body: VerificationRequest, trust: TrustDep, response: Response) -> VerificationResponse:
    response.headers["Cache-Control"] = "no-store"
    verdict = trust.verify.execute(body.input_type, body.value, body.chain_id)
    result = VerificationResponse(**_fields(verdict))
    if trust.entities is not None and trust.entities.evidence_enabled:
        [found] = trust.entities.identify_identifiers(
            [(body.input_type, body.value, verdict)], body.chain_id)
        if found is not None:
            result.identification = route_identification(found[0], found[1], verdict)
    if trust.publish_context is not None:
        # O valor consultado nunca vai para o contexto; só o tipo pedido e o resultado.
        context_id = trust.publish_context(
            "VERIFICATION", {"input_type": body.input_type, **result.model_dump()})
        if context_id is not None:
            result.analysis_context_id = context_id
    return result


@router.post("/verifications/message", response_model_exclude_unset=True)
def verify_message(body: MessageRequest, trust: TrustDep, response: Response) -> MessageResponse:
    # SQ-02: o texto não é persistido nem registrado; a resposta é sempre JSON (T-21).
    response.headers["Cache-Control"] = "no-store"
    verified = trust.message.execute(body.text)
    result = _message_response(verified)
    if trust.entities is not None and trust.entities.evidence_enabled:
        # Só os identificadores já extraídos; o texto nunca sai da VERITY. Carteira só com a rede
        # escolhida: nenhuma consulta multi-rede implícita.
        requests, positions = [], []
        for index, item in enumerate(verified.items):
            if item.input_type is ChannelType.WALLET:
                if body.chain_id is None:
                    result.items[index].evidence_limitation = "WALLET_NETWORK_NOT_SELECTED"
                    continue
                requests.append(("WALLET", body.text[item.start:item.end], item.result))
                positions.append(index)
            elif item.value_normalized is not None:
                requests.append((item.input_type.value, item.value_normalized, item.result))
                positions.append(index)
        for index, found in zip(positions,
                                trust.entities.identify_identifiers(requests, body.chain_id),
                                strict=True):
            if found is not None:
                result.items[index].identification = route_identification(
                    found[0], found[1], verified.items[index].result)
    if trust.publish_context is not None:
        context_id = trust.publish_context("MESSAGE_VERIFICATION", result.model_dump())
        if context_id is not None:
            result.analysis_context_id = context_id
    return result


def _unavailable(reasons: list[str]) -> JSONResponse:
    return JSONResponse({"reason_codes": reasons}, status_code=503,
                        headers={"Cache-Control": "no-store"})


@router.get("/registry/current", response_model=None)
def registry_current(trust: TrustDep) -> dict[str, Any] | JSONResponse:
    status = trust.registry.current()
    if status.document is None:
        return _unavailable([reason.value for reason in status.reasons])
    document = status.document
    return {"payload": dict(document.raw_payload), "signature": document.signature,
            "key_id": document.payload.key_id}


@router.get("/registry/trust-anchors", response_model=None)
def trust_anchors(trust: TrustDep) -> dict[str, Any] | JSONResponse:
    anchors = trust.registry.trust_anchors()
    if anchors is None:
        return _unavailable(["REGISTRY_UNAVAILABLE"])
    return {
        "registry_id": anchors.registry_id,
        "trust_epoch": anchors.trust_epoch,
        "keys": [{"key_id": key.key_id, "public_key": b64url_encode(key.public_key),
                  "status": key.status.value} for key in anchors.keys.values()],
    }

class CnpjLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cnpj: str = Field(max_length=32)


class RegulatoryMatchOut(BaseModel):
    cnpj_full: str | None
    cnpj_root: str
    legal_name: str
    trade_name: str | None
    source: str
    dataset: str
    institution_type: str
    regulatory_category: str | None
    status_raw: str | None
    secondary_status_raw: str | None
    valid_from: str | None
    valid_until: str | None
    reference_date: str | None
    source_updated_at: str | None
    # Proveniência, licença e atribuição do conjunto (ODbL 4.3).
    provenance: dict[str, str] | None = None


class CadastralFindingOut(BaseModel):
    code: str
    level: str
    source: str
    reference_date: str | None
    justification: str
    requires_review: bool


class DatasetFreshnessOut(BaseModel):
    dataset: str
    source: str
    reference_date: str | None
    source_updated_at: str | None
    published_at: str | None
    age_days: int | None
    stale: bool


class CnpjLookupResponse(BaseModel):
    input_valid: bool
    completeness: str
    findings: list[CadastralFindingOut]
    matches: list[RegulatoryMatchOut]
    same_root_matches: list[RegulatoryMatchOut]
    datasets: list[DatasetFreshnessOut]
    checked_at: str
    notice: str
    # Base derivada da VERITY (ODbL 1.0) e endereço público do pacote, à parte da atribuição
    # às fontes originais em `provenance`.
    derived_database: dict[str, str] = Field(default_factory=derived_database_notice)


LOOKUP_NOTICE = (
    "Consulta à base cadastral local (CVM e Banco Central, licença ODbL). É evidência "
    "complementar sobre a entidade, não aprovação, garantia de segurança nem prova de fraude. "
    "A base derivada está disponível sob a ODbL 1.0 em /api/v1/regulatory/derived-database."
)


def _freshness_out(item: DatasetFreshness) -> DatasetFreshnessOut:
    return DatasetFreshnessOut(
        dataset=item.dataset, source=item.source, reference_date=item.reference_date,
        source_updated_at=item.source_updated_at, published_at=item.published_at,
        age_days=item.age_days, stale=item.stale)


def _match_out(match: RegulatoryMatch) -> RegulatoryMatchOut:
    return RegulatoryMatchOut(**match.__dict__, provenance=attribution(match.dataset))


def _lookup_response(assessment: CadastralAssessment, matches: tuple[RegulatoryMatch, ...],
                     same_root: tuple[RegulatoryMatch, ...],
                     freshness: tuple[DatasetFreshness, ...],
                     checked_at: str) -> CnpjLookupResponse:
    return CnpjLookupResponse(
        input_valid=True, completeness=assessment.completeness.value,
        findings=[CadastralFindingOut(
            code=f.code.value, level=f.level.value, source=f.source,
            reference_date=f.reference_date, justification=f.justification,
            requires_review=f.requires_review) for f in assessment.findings],
        matches=[_match_out(m) for m in matches],
        same_root_matches=[_match_out(m) for m in same_root],
        datasets=[_freshness_out(item) for item in freshness], checked_at=checked_at,
        notice=LOOKUP_NOTICE)


@router.post("/regulatory/lookups")
def regulatory_lookup(body: CnpjLookupRequest, trust: TrustDep, response: Response
                      ) -> CnpjLookupResponse:
    """Consulta cadastral local por CNPJ completo. O CNPJ consultado não é registrado em log."""
    response.headers["Cache-Control"] = "no-store"
    checked_at = _timestamp(trust.regulatory.now())
    try:
        cnpj = normalize_cnpj(body.cnpj)
    except InvalidCnpjError:
        return CnpjLookupResponse(
            input_valid=False, completeness="PARTIAL", findings=[], matches=[],
            same_root_matches=[], datasets=[], checked_at=checked_at,
            notice=LOOKUP_NOTICE)
    try:
        lookup = trust.regulatory.execute(cnpj)
    except Exception:  # base indisponível: resultado parcial, nunca acusação nem confirmação
        lookup = None
    if lookup is None:
        lookup = RegulatoryLookup(False, (), (), ())
    assessment = assess_cadastral(cnpj, lookup)
    return _lookup_response(assessment, lookup.exact, lookup.same_root, lookup.freshness,
                            checked_at)


@router.get("/regulatory/status")
def regulatory_status(trust: TrustDep, response: Response) -> list[DatasetFreshnessOut]:
    """Idade dos dados por conjunto, para monitoramento externo da ingestão diária."""
    response.headers["Cache-Control"] = "no-store"
    return [_freshness_out(item) for item in trust.regulatory.freshness()]


DERIVED_UNAVAILABLE = {"detail": "DERIVED_DATABASE_UNAVAILABLE"}


@router.get("/regulatory/derived-database")
def derived_database_manifest(trust: TrustDep, response: Response) -> Any:
    """Manifesto da base derivada CVM/BCB (ODbL 1.0): licença, proveniência, versões,
    transformações, método de geração e hash do arquivo de registros."""
    if trust.derived_database is None:
        return JSONResponse(DERIVED_UNAVAILABLE, status_code=503)
    try:
        package = trust.derived_database.execute()
    except Exception:  # banco fora ou leitura inconsistente: indisponível, sem detalhe interno
        return JSONResponse(DERIVED_UNAVAILABLE, status_code=503)
    response.headers["Cache-Control"] = "no-store"
    response.headers["ETag"] = f'"{package.zip_sha256}"'
    return {**package.manifest,
            "package_url": "/api/v1/regulatory/derived-database/package.zip",
            "package_sha256": package.zip_sha256}


@router.get("/regulatory/derived-database/package.zip")
def derived_database_package(trust: TrustDep) -> Response:
    """Base derivada inteira em ZIP: manifest.json, records.jsonl e NOTICE.txt."""
    if trust.derived_database is None:
        return JSONResponse(DERIVED_UNAVAILABLE, status_code=503)
    try:
        package = trust.derived_database.execute()
        data = package.zip_bytes
    except Exception:
        return JSONResponse(DERIVED_UNAVAILABLE, status_code=503)
    return Response(data, media_type="application/zip", headers={
        "Cache-Control": "no-store", "ETag": f'"{package.zip_sha256}"',
        "Content-Disposition": 'attachment; filename="verity-odbl-cvm-bcb.zip"'})
