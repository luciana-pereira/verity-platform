"""Rotas públicas da Fatia 2A (design §10). Rate limit fica para a fatia de Security (Q-TR-5)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from trust_core import b64url_encode

from verity.trust.application.verification import PublicRegistry, VerifyIdentifier
from verity.trust.domain.model import VerificationResult

router = APIRouter(prefix="/api/v1", tags=["trust"])


@dataclass(frozen=True)
class TrustApi:
    verify: VerifyIdentifier
    registry: PublicRegistry


def _api(request: Request) -> TrustApi:
    api: TrustApi = request.app.state.trust
    return api


TrustDep = Annotated[TrustApi, Depends(_api)]


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_type: str = Field(max_length=32)
    # Limite de payload; o limite de domínio (P-TR-04, 2048) gera INPUT_INVALID.
    value: str = Field(max_length=8192)


class RegistryVersionOut(BaseModel):
    trust_epoch: int
    sequence: int


class VerificationResponse(BaseModel):
    state: str
    reason_codes: list[str]
    registry_version: RegistryVersionOut | None
    checked_at: str
    next_safe_action: str


def _timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _response(result: VerificationResult) -> VerificationResponse:
    version = result.registry_version
    return VerificationResponse(
        state=result.state.value,
        reason_codes=[reason.value for reason in result.reason_codes],
        registry_version=None if version is None else RegistryVersionOut(
            trust_epoch=version.trust_epoch, sequence=version.sequence),
        checked_at=_timestamp(result.checked_at),
        next_safe_action=result.next_safe_action,
    )


@router.post("/verifications")
def verify(body: VerificationRequest, trust: TrustDep, response: Response) -> VerificationResponse:
    response.headers["Cache-Control"] = "no-store"
    return _response(trust.verify.execute(body.input_type, body.value))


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
