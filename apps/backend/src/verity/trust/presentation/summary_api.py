"""Rota do resumo explicativo opcional por IA (ADR-0008, emenda de 2026-12-04).

Chamada pelo frontend **depois** de exibir o resultado determinístico; nunca faz parte da
verificação. Recebe só códigos enumerados (allowlist do domínio) e sempre responde 200 para
entrada válida: indisponibilidade, timeout, cota, credencial ou saída reprovada viram
`available: false`, sem mudar nada do resultado já mostrado. Entrada fora da allowlist: 422 com
mensagem fixa, sem eco.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from verity.trust.application.evidence_summary import SummarizeEvidence, SummaryOutcome
from verity.trust.domain.evidence_summary import (
    MAX_REASON_CODES,
    MAX_SIGNALS,
    EvidenceRejectedError,
    parse_evidence,
)

router = APIRouter(prefix="/api/v1/lina", tags=["lina"])
AI_LABEL = "GENERATED_BY_AI"


@dataclass(frozen=True)
class EvidenceSummaryApi:
    summarize: SummarizeEvidence


def _api(request: Request) -> EvidenceSummaryApi:
    api: EvidenceSummaryApi = request.app.state.evidence_summary
    return api


SummaryDep = Annotated[EvidenceSummaryApi, Depends(_api)]
Code = Annotated[StrictStr, Field(max_length=40)]


class EvidenceSummaryRequest(BaseModel):
    """Exatamente os campos permitidos; qualquer outro é recusado (`extra="forbid"`)."""

    model_config = ConfigDict(extra="forbid")
    status: StrictStr = Field(max_length=32)
    reason_codes: list[Code] = Field(max_length=MAX_REASON_CODES)
    completeness: StrictStr | None = Field(default=None, max_length=16)
    signals: list[Code] = Field(default_factory=list, max_length=MAX_SIGNALS)
    language: StrictStr = Field(max_length=8)


class SummaryPointOut(BaseModel):
    code: str
    text: str


class SummaryOut(BaseModel):
    overview: str
    points: list[SummaryPointOut]


class EvidenceSummaryResponse(BaseModel):
    available: bool
    outcome: str
    label: str = AI_LABEL
    summary: SummaryOut | None


@router.post("/evidence-summaries", summary="Resumo opcional por IA (experimental)",
             response_model=EvidenceSummaryResponse,
             responses={422: {"description": "Entrada fora da allowlist."}})
def create_summary(body: EvidenceSummaryRequest, api: SummaryDep,
                   response: Response) -> EvidenceSummaryResponse | JSONResponse:
    try:
        codes = parse_evidence(body.model_dump())
    except EvidenceRejectedError:
        return JSONResponse({"detail": "Evidence outside the allowed codes.",
                             "code": "EVIDENCE_REJECTED"}, status_code=422,
                            headers={"Cache-Control": "no-store"})
    result = api.summarize.execute(codes)
    response.headers["Cache-Control"] = "no-store"
    summary = result.summary
    return EvidenceSummaryResponse(
        available=result.outcome is SummaryOutcome.OK and summary is not None,
        outcome=result.outcome.value,
        summary=None if summary is None else SummaryOut(
            overview=summary.overview,
            points=[SummaryPointOut(code=p.code, text=p.text) for p in summary.points]),
    )
