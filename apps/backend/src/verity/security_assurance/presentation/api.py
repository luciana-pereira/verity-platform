"""Rota pública de Security Assurance (D-10): visão só leitura dos achados do laboratório.

Não é o ciclo de vida completo de `docs/domain/security-assurance.md` (sem autorização de
laboratório, sem persistência, sem papéis). Lê `lab/findings/*.md` a cada requisição.
"""

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from verity.security_assurance.application.findings import ListFindings

router = APIRouter(prefix="/api/v1/security-assurance", tags=["security-assurance"])


@dataclass(frozen=True)
class SecurityAssuranceApi:
    findings: ListFindings


def _api(request: Request) -> SecurityAssuranceApi:
    api: SecurityAssuranceApi = request.app.state.security_assurance
    return api


SecurityAssuranceDep = Annotated[SecurityAssuranceApi, Depends(_api)]


@router.get("/findings")
def list_findings(api: SecurityAssuranceDep, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    findings = api.findings.execute()
    return {
        "lab_status": "ACTIVE",  # ADR-0006 revisado, D-LAB-1: não mais pending official lab
        "findings": [
            {
                "finding_id": f.finding_id,
                "title": f.title,
                "origin": f.origin,
                "status": f.status,
                "severity": f.severity,
                "cwe": f.cwe,
                "asvs_refs": list(f.asvs_refs),
                "sections": [{"heading": s.heading, "body": s.body} for s in f.sections],
            }
            for f in findings
        ],
    }
