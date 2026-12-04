"""Rotas administrativas de Incident Response (`/api/v1/admin/incidents`).

SEM AUTENTICAÇÃO: o projeto ainda não tem sessões, CSRF nem papéis (ADR-0011 está planejado),
então estas rotas aceitariam qualquer cliente. Por isso o composition root só as monta com
`INCIDENT_ADMIN_API_ENABLED` ligado de propósito, e nunca em `demo-public`. Ligar a opção não
as torna protegidas: só dados sintéticos, em ambiente local. Há rate limit nas escritas (por
instância, em memória). Nenhuma rota apaga incidentes ou altera a timeline, e `CLOSED` é
terminal: não existe reabertura.
"""

import re
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

from verity.incident_response.application.commands import (
    CreateIncident,
    IncidentNotFoundError,
    TransitionIncident,
)
from verity.incident_response.application.ports import IncidentStoreUnavailableError
from verity.incident_response.application.queries import (
    GetIncident,
    GetIncidentSummary,
    ListIncidentEvents,
    ListIncidents,
)
from verity.incident_response.domain.enums import (
    IncidentEventType,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.domain.errors import (
    IncidentConcurrencyError,
    InvalidIncidentError,
    InvalidIncidentTransitionError,
)
from verity.incident_response.domain.model import Incident, IncidentEvent
from verity.shared.kernel.clock import to_rfc3339
from verity.shared.kernel.ids import is_valid_id

router = APIRouter(prefix="/api/v1/admin/incidents", tags=["incident-response-admin"])

_CODE_PATTERN = r"^[A-Z][A-Z0-9_]{1,63}$"
# Texto simples: nada que pareça marcação HTML (`<tag`, `</tag`, `<!--`).
_MARKUP = re.compile(r"<\s*/?\s*[A-Za-z!]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class IncidentResponseApi:
    create_incident: CreateIncident
    get_incident: GetIncident
    list_incidents: ListIncidents
    transition_incident: TransitionIncident
    list_events: ListIncidentEvents
    get_summary: GetIncidentSummary


def _api(request: Request) -> IncidentResponseApi:
    api: IncidentResponseApi = request.app.state.incidents
    return api


IncidentApiDep = Annotated[IncidentResponseApi, Depends(_api)]


def _plain_text(value: str) -> str:
    if _MARKUP.search(value):
        raise ValueError("markup is not accepted")
    if _CONTROL.search(value):
        raise ValueError("control characters are not accepted")
    return value


class CreateIncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: StrictStr = Field(min_length=1, max_length=160)
    description: StrictStr = Field(max_length=5000)
    severity: IncidentSeverity
    priority: IncidentPriority
    category: StrictStr = Field(pattern=_CODE_PATTERN)
    source: StrictStr = Field(pattern=_CODE_PATTERN)
    # ADR-0019: incidente anterior encerrado ao qual esta nova ocorrência se relaciona.
    related_incident_id: StrictStr | None = Field(default=None, max_length=36)

    @field_validator("title", "description")
    @classmethod
    def _text(cls, value: str) -> str:
        return _plain_text(value)


class TransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    new_status: IncidentStatus
    reason: StrictStr | None = Field(default=None, max_length=500)
    # Versão que o cliente viu; se o incidente mudou desde então, a resposta é 409.
    expected_version: StrictInt | None = Field(default=None, ge=1)

    @field_validator("reason")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return None if value is None else _plain_text(value)


class IncidentOut(BaseModel):
    id: str
    title: str
    description: str
    severity: IncidentSeverity
    priority: IncidentPriority
    status: IncidentStatus
    category: str
    source: str
    created_at: str
    updated_at: str
    closed_at: str | None
    version: int
    allowed_transitions: list[IncidentStatus]
    related_incident_id: str | None = None


class IncidentPageOut(BaseModel):
    items: list[IncidentOut]
    total: int
    limit: int
    offset: int


class TimelineEventOut(BaseModel):
    id: str
    event_type: IncidentEventType
    occurred_at: str
    previous_status: IncidentStatus | None
    new_status: IncidentStatus | None
    description: str | None


class TimelineOut(BaseModel):
    incident_id: str
    events: list[TimelineEventOut]


class SummaryOut(BaseModel):
    total: int
    open: int
    investigating: int
    containment: int
    resolved: int
    closed: int
    critical_active: int


class ErrorOut(BaseModel):
    detail: str
    code: str


def _incident_out(incident: Incident) -> IncidentOut:
    return IncidentOut(
        id=incident.id, title=incident.title, description=incident.description,
        severity=incident.severity, priority=incident.priority, status=incident.status,
        category=incident.category, source=incident.source,
        created_at=to_rfc3339(incident.created_at), updated_at=to_rfc3339(incident.updated_at),
        closed_at=None if incident.closed_at is None else to_rfc3339(incident.closed_at),
        version=incident.version, allowed_transitions=list(incident.allowed_transitions),
        related_incident_id=incident.related_incident_id,
    )


def _event_out(event: IncidentEvent) -> TimelineEventOut:
    return TimelineEventOut(
        id=event.id, event_type=event.event_type, occurred_at=to_rfc3339(event.occurred_at),
        previous_status=event.previous_status, new_status=event.new_status,
        description=event.description,
    )


def _require_valid_id(incident_id: str) -> str:
    # Identificador malformado e identificador inexistente respondem igual (404).
    if not is_valid_id(incident_id):
        raise IncidentNotFoundError("invalid-id")
    return incident_id


_ERRORS: dict[int, dict[str, Any]] = {
    404: {"model": ErrorOut, "description": "Incidente não encontrado."},
    409: {"model": ErrorOut, "description": "Transição inválida ou incidente alterado."},
    422: {"description": "Requisição inválida."},
    429: {"description": "Limite de requisições excedido."},
    503: {"model": ErrorOut, "description": "Armazenamento indisponível."},
}


@router.post(
    "", status_code=201, summary="Criar incidente",
    description="Cria um incidente `OPEN` e registra o evento `CREATED` na timeline. "
                "Sem autenticação nesta versão: usar só dados sintéticos.",
    responses={code: _ERRORS[code] for code in (422, 429, 503)},
)
def create_incident(
    body: CreateIncidentRequest, api: IncidentApiDep, response: Response,
) -> IncidentOut:
    incident = api.create_incident.execute(
        title=body.title, description=body.description, severity=body.severity,
        priority=body.priority, category=body.category, source=body.source,
        related_incident_id=body.related_incident_id,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Location"] = f"/api/v1/admin/incidents/{incident.id}"
    return _incident_out(incident)


@router.get(
    "", summary="Listar incidentes",
    description="Mais recentes primeiro. `q` busca por trecho do identificador, título, "
                "categoria ou origem.",
    responses={code: _ERRORS[code] for code in (422, 503)},
)
def list_incidents(
    api: IncidentApiDep, response: Response,
    status: IncidentStatus | None = None,
    severity: IncidentSeverity | None = None,
    priority: IncidentPriority | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> IncidentPageOut:
    page = api.list_incidents.execute(
        status=status, severity=severity, priority=priority, search=q,
        limit=limit, offset=offset,
    )
    response.headers["Cache-Control"] = "no-store"
    return IncidentPageOut(
        items=[_incident_out(item) for item in page.items],
        total=page.total, limit=page.limit, offset=page.offset,
    )


@router.get(
    "/summary", summary="Totais para o painel",
    description="`critical_active`: incidentes de severidade `CRITICAL` que não estão `CLOSED`.",
    responses={503: _ERRORS[503]},
)
def incident_summary(api: IncidentApiDep, response: Response) -> SummaryOut:
    response.headers["Cache-Control"] = "no-store"
    summary = api.get_summary.execute()
    return SummaryOut(
        total=summary.total, open=summary.open, investigating=summary.investigating,
        containment=summary.containment, resolved=summary.resolved, closed=summary.closed,
        critical_active=summary.critical_active,
    )


@router.get(
    "/{incident_id}", summary="Consultar incidente",
    responses={code: _ERRORS[code] for code in (404, 503)},
)
def get_incident(incident_id: str, api: IncidentApiDep, response: Response) -> IncidentOut:
    response.headers["Cache-Control"] = "no-store"
    return _incident_out(api.get_incident.execute(_require_valid_id(incident_id)))


@router.post(
    "/{incident_id}/transitions", summary="Alterar o status do incidente",
    description="Aplica uma transição permitida (`allowed_transitions`) e registra o evento "
                "`STATUS_CHANGED`. `CLOSED` é terminal: não há transição a partir dele. Com "
                "`expected_version`, recusa a mudança se o incidente foi alterado depois da "
                "leitura.",
    responses={code: _ERRORS[code] for code in (404, 409, 422, 429, 503)},
)
def transition_incident(
    incident_id: str, body: TransitionRequest, api: IncidentApiDep, response: Response,
) -> IncidentOut:
    incident = api.transition_incident.execute(
        incident_id=_require_valid_id(incident_id), new_status=body.new_status,
        reason=body.reason, expected_version=body.expected_version,
    )
    response.headers["Cache-Control"] = "no-store"
    return _incident_out(incident)


@router.get(
    "/{incident_id}/timeline", summary="Consultar a timeline",
    description="Eventos em ordem cronológica. A timeline só recebe inserções.",
    responses={code: _ERRORS[code] for code in (404, 503)},
)
def incident_timeline(incident_id: str, api: IncidentApiDep, response: Response) -> TimelineOut:
    response.headers["Cache-Control"] = "no-store"
    events = api.list_events.execute(_require_valid_id(incident_id))
    return TimelineOut(incident_id=incident_id, events=[_event_out(e) for e in events])


def _json_error(status_code: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail, "code": code}, status_code=status_code,
                        headers={"Cache-Control": "no-store"})


async def _not_found(_request: Request, _exc: Exception) -> JSONResponse:
    return _json_error(404, "INCIDENT_NOT_FOUND", "Incident not found.")


async def _invalid(_request: Request, exc: Exception) -> JSONResponse:
    # As mensagens do domínio são fixas e não repetem o conteúdo enviado.
    return _json_error(422, "INVALID_INCIDENT", str(exc))


async def _invalid_transition(_request: Request, exc: Exception) -> JSONResponse:
    return _json_error(409, "INVALID_TRANSITION", str(exc))


async def _conflict(_request: Request, _exc: Exception) -> JSONResponse:
    return _json_error(409, "VERSION_CONFLICT", "Incident was changed by another request.")


async def _unavailable(_request: Request, _exc: Exception) -> JSONResponse:
    return _json_error(503, "STORE_UNAVAILABLE", "Incident store unavailable.")


def register_incident_error_handlers(app: FastAPI) -> None:
    """Mapeia os erros do módulo para respostas JSON sem detalhes internos."""
    app.add_exception_handler(IncidentNotFoundError, _not_found)
    app.add_exception_handler(InvalidIncidentError, _invalid)
    app.add_exception_handler(InvalidIncidentTransitionError, _invalid_transition)
    app.add_exception_handler(IncidentConcurrencyError, _conflict)
    app.add_exception_handler(IncidentStoreUnavailableError, _unavailable)
