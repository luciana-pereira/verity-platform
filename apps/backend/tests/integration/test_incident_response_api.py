"""API administrativa de Incident Response: contrato, validação, erros, rate limit e exposição.

A API não tem autenticação (ADR-0011 planejado): ela só é montada com
`INCIDENT_ADMIN_API_ENABLED`, e estes testes a ligam de propósito, em ambiente `test`.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.support import BACKEND_DIR, FixedClock
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.kernel.ids import new_id

INCIDENTS = "/api/v1/admin/incidents"
UNREACHABLE = "postgresql://verity:secret-pw@127.0.0.1:1/verity"
VALID: dict[str, Any] = {
    "title": "Canal falso reportado",
    "description": "Relato sintético de um site parecido com o oficial.",
    "severity": "HIGH",
    "priority": "P2",
    "category": "CHANNEL_IMPERSONATION",
    "source": "USER_REPORT",
}
ClientFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[ClientFactory]:
    url = f"sqlite:///{tmp_path / 'incidents-api.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(clock: FixedClock | None = None, **overrides: Any) -> TestClient:
        overrides.setdefault("incident_admin_api_enabled", True)
        settings = Settings(app_env="test", database_url=overrides.pop("database_url", url),
                            **overrides)
        return TestClient(create_app(settings, clock or FixedClock()),
                          raise_server_exceptions=False)

    yield factory


@pytest.fixture
def client(make_client: ClientFactory) -> TestClient:
    return make_client()


def _create(client: TestClient, **changes: Any) -> dict[str, Any]:
    response = client.post(INCIDENTS, json={**VALID, **changes})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _transition(client: TestClient, incident_id: str, status: str, **extra: Any) -> Any:
    return client.post(f"{INCIDENTS}/{incident_id}/transitions",
                       json={"new_status": status, **extra})


# --------------------------------------------------------------------------- criação

def test_create_returns_the_open_incident(client: TestClient) -> None:
    response = client.post(INCIDENTS, json=VALID)

    assert response.status_code == 201
    body = response.json()
    assert response.headers["location"] == f"{INCIDENTS}/{body['id']}"
    assert response.headers["cache-control"] == "no-store"
    assert body["status"] == "OPEN"
    assert body["version"] == 1
    assert body["closed_at"] is None
    assert body["allowed_transitions"] == ["INVESTIGATING"]
    assert body["created_at"] == body["updated_at"]
    assert {k: body[k] for k in VALID} == VALID


def test_create_strips_surrounding_whitespace(client: TestClient) -> None:
    body = _create(client, title="  Título com espaços  ")

    assert body["title"] == "Título com espaços"


@pytest.mark.parametrize(
    "changes",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 161},
        {"title": 123},
        {"description": "x" * 5001},
        {"description": None},
        {"severity": "SEVERE"},
        {"severity": "high"},
        {"priority": "P5"},
        {"category": "lowercase"},
        {"category": "WITH SPACE"},
        {"category": "A" * 65},
        {"source": ""},
        {"title": "<script>alert(1)</script>"},
        {"description": "ver <img src=x onerror=alert(1)>"},
        {"description": "<!-- comentário -->"},
        {"title": "bad\x00title"},
        {"extra_field": "not allowed"},
        {"id": new_id()},
        {"status": "CLOSED"},
    ],
)
def test_create_rejects_invalid_input(client: TestClient, changes: dict[str, Any]) -> None:
    response = client.post(INCIDENTS, json={**VALID, **changes})

    assert response.status_code == 422
    assert client.get(INCIDENTS).json()["total"] == 0


def test_create_rejects_a_missing_field_and_a_non_object_body(client: TestClient) -> None:
    incomplete = {k: v for k, v in VALID.items() if k != "severity"}

    assert client.post(INCIDENTS, json=incomplete).status_code == 422
    assert client.post(INCIDENTS, json=[VALID]).status_code == 422
    assert client.post(INCIDENTS, content=b"{not json",
                       headers={"Content-Type": "application/json"}).status_code == 422


def test_validation_errors_do_not_echo_the_submitted_text(client: TestClient) -> None:
    secret = "SEGREDO-<script>-no-eco"

    response = client.post(INCIDENTS, json={**VALID, "title": secret, "campo-" + secret: 1})

    assert response.status_code == 422
    assert "SEGREDO" not in response.text


def test_an_oversized_body_is_refused_before_processing(make_client: ClientFactory) -> None:
    client = make_client()

    response = client.post(INCIDENTS, json={**VALID, "description": "x" * 200_000})

    assert response.status_code == 413


# --------------------------------------------------------------------------- consulta

def test_get_returns_the_incident(client: TestClient) -> None:
    created = _create(client)

    response = client.get(f"{INCIDENTS}/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("incident_id", [new_id(), "not-a-uuid", "1", "%27%20OR%201=1"])
def test_unknown_or_malformed_identifiers_are_404(client: TestClient, incident_id: str) -> None:
    for path in (f"{INCIDENTS}/{incident_id}", f"{INCIDENTS}/{incident_id}/timeline"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json() == {"detail": "Incident not found.", "code": "INCIDENT_NOT_FOUND"}
    assert _transition(client, incident_id, "INVESTIGATING").status_code == 404


def test_list_paginates_newest_first(make_client: ClientFactory) -> None:
    clock = FixedClock()
    client = make_client(clock, rate_limit_verification_per_minute=100)
    for index in range(5):
        _create(client, title=f"Incidente {index}")
        clock.advance(5)

    first = client.get(INCIDENTS, params={"limit": 2}).json()
    last = client.get(INCIDENTS, params={"limit": 2, "offset": 4}).json()

    assert (first["total"], first["limit"], first["offset"]) == (5, 2, 0)
    assert [i["title"] for i in first["items"]] == ["Incidente 4", "Incidente 3"]
    assert [i["title"] for i in last["items"]] == ["Incidente 0"]


def test_list_filters_by_status_severity_priority_and_search(client: TestClient) -> None:
    moved = _create(client, title="Rollback do registro", severity="CRITICAL", priority="P1")
    _create(client, title="Mensagem suspeita", severity="LOW", priority="P4",
            category="MESSAGE_REVIEW")
    assert _transition(client, moved["id"], "INVESTIGATING").status_code == 200

    def total(**params: str) -> int:
        response = client.get(INCIDENTS, params=params)
        assert response.status_code == 200
        return int(response.json()["total"])

    assert total() == 2
    assert total(status="INVESTIGATING") == 1
    assert total(status="OPEN") == 1
    assert total(severity="CRITICAL") == 1
    assert total(priority="P4") == 1
    assert total(q="rollback") == 1
    assert total(q="message_review") == 1
    assert total(severity="CRITICAL", priority="P4") == 0


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0}, {"limit": 101}, {"offset": -1}, {"status": "ARCHIVED"},
        {"severity": "x"}, {"priority": "P0"}, {"q": "x" * 101}, {"limit": "abc"},
    ],
)
def test_list_rejects_invalid_parameters(client: TestClient, params: dict[str, Any]) -> None:
    assert client.get(INCIDENTS, params=params).status_code == 422


def test_summary_counts_the_dashboard_indicators(client: TestClient) -> None:
    assert client.get(f"{INCIDENTS}/summary").json() == {
        "total": 0, "open": 0, "investigating": 0, "containment": 0, "resolved": 0,
        "closed": 0, "critical_active": 0,
    }
    critical = _create(client, severity="CRITICAL")
    _create(client)
    _transition(client, critical["id"], "INVESTIGATING")
    _transition(client, critical["id"], "CONTAINMENT")

    summary = client.get(f"{INCIDENTS}/summary").json()

    assert summary["total"] == 2
    assert (summary["open"], summary["investigating"], summary["containment"]) == (1, 0, 1)
    assert summary["critical_active"] == 1


# --------------------------------------------------------------------------- transições

def test_transition_changes_the_status_and_lists_the_next_options(client: TestClient) -> None:
    created = _create(client)

    response = _transition(client, created["id"], "INVESTIGATING", reason="Triagem iniciada")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "INVESTIGATING"
    assert body["version"] == 2
    assert body["allowed_transitions"] == ["CONTAINMENT", "RESOLVED"]
    assert client.get(f"{INCIDENTS}/{created['id']}").json() == body


def test_transition_not_allowed_is_a_409_and_changes_nothing(client: TestClient) -> None:
    created = _create(client)

    response = _transition(client, created["id"], "CLOSED")

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_TRANSITION"
    assert client.get(f"{INCIDENTS}/{created['id']}").json()["status"] == "OPEN"
    assert len(client.get(f"{INCIDENTS}/{created['id']}/timeline").json()["events"]) == 1


def test_transition_with_a_stale_version_is_a_409(client: TestClient) -> None:
    created = _create(client)
    first = _transition(client, created["id"], "INVESTIGATING", expected_version=1)
    assert first.status_code == 200

    response = _transition(client, created["id"], "CONTAINMENT", expected_version=1)

    assert response.status_code == 409
    assert response.json()["code"] == "VERSION_CONFLICT"
    assert client.get(f"{INCIDENTS}/{created['id']}").json()["status"] == "INVESTIGATING"


def test_closed_is_terminal_through_the_api(make_client: ClientFactory) -> None:
    clock = FixedClock()
    client = make_client(clock, rate_limit_verification_per_minute=100)
    created = _create(client)
    for status in ("INVESTIGATING", "RESOLVED", "CLOSED"):
        clock.advance(60)
        assert _transition(client, created["id"], status).status_code == 200
    closed = client.get(f"{INCIDENTS}/{created['id']}").json()
    assert closed["closed_at"] is not None
    assert closed["allowed_transitions"] == []
    events_before = client.get(f"{INCIDENTS}/{created['id']}/timeline").json()["events"]

    for status in ("OPEN", "INVESTIGATING", "CONTAINMENT", "RESOLVED", "CLOSED"):
        response = _transition(client, created["id"], status, reason="Reopen attempt")
        assert response.status_code == 409, status
        assert response.json()["code"] == "INVALID_TRANSITION"

    assert client.get(f"{INCIDENTS}/{created['id']}").json() == closed
    assert client.get(f"{INCIDENTS}/{created['id']}/timeline").json()["events"] == events_before

@pytest.mark.parametrize(
    "body",
    [
        {},
        {"new_status": "ARCHIVED"},
        {"new_status": "investigating"},
        {"new_status": "INVESTIGATING", "reason": "x" * 501},
        {"new_status": "INVESTIGATING", "reason": "<b>negrito</b>"},
        {"new_status": "INVESTIGATING", "reason": 5},
        {"new_status": "INVESTIGATING", "expected_version": 0},
        {"new_status": "INVESTIGATING", "expected_version": "1"},
        {"new_status": "INVESTIGATING", "extra": True},
    ],
)
def test_transition_rejects_invalid_input(client: TestClient, body: dict[str, Any]) -> None:
    created = _create(client)

    response = client.post(f"{INCIDENTS}/{created['id']}/transitions", json=body)

    assert response.status_code == 422
    assert client.get(f"{INCIDENTS}/{created['id']}").json()["status"] == "OPEN"


# --------------------------------------------------------------------------- timeline

def test_timeline_lists_creation_and_status_changes_in_order(client: TestClient) -> None:
    created = _create(client)
    _transition(client, created["id"], "INVESTIGATING", reason="Triagem iniciada")
    _transition(client, created["id"], "RESOLVED")

    response = client.get(f"{INCIDENTS}/{created['id']}/timeline")

    assert response.status_code == 200
    body = response.json()
    assert body["incident_id"] == created["id"]
    assert [(e["event_type"], e["previous_status"], e["new_status"]) for e in body["events"]] == [
        ("CREATED", None, "OPEN"),
        ("STATUS_CHANGED", "OPEN", "INVESTIGATING"),
        ("STATUS_CHANGED", "INVESTIGATING", "RESOLVED"),
    ]
    assert body["events"][1]["description"] == "Triagem iniciada"
    assert body["events"][2]["description"] is None


# --------------------------------------------------------------------------- superfície

def test_there_is_no_way_to_delete_or_rewrite_incidents_or_the_timeline(
    client: TestClient,
) -> None:
    created = _create(client)
    paths = [f"{INCIDENTS}/{created['id']}", f"{INCIDENTS}/{created['id']}/timeline", INCIDENTS,
             f"{INCIDENTS}/{created['id']}/transitions"]

    for path in paths:
        for method in ("DELETE", "PUT", "PATCH"):
            assert client.request(method, path).status_code == 405, (method, path)
    assert client.post(f"{INCIDENTS}/{created['id']}/timeline", json={}).status_code == 405
    assert client.post(f"{INCIDENTS}/{created['id']}", json={}).status_code == 405
    assert client.get(f"{INCIDENTS}/{created['id']}").json() == created


def test_openapi_documents_the_incident_routes(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert set(paths[INCIDENTS]) == {"get", "post"}
    assert set(paths[f"{INCIDENTS}/{{incident_id}}"]) == {"get"}
    assert set(paths[f"{INCIDENTS}/{{incident_id}}/transitions"]) == {"post"}
    assert set(paths[f"{INCIDENTS}/{{incident_id}}/timeline"]) == {"get"}
    assert set(paths[f"{INCIDENTS}/summary"]) == {"get"}


def test_responses_carry_the_api_security_headers(client: TestClient) -> None:
    response = client.get(INCIDENTS)

    policy = response.headers["content-security-policy"]
    assert policy == "default-src 'none'; frame-ancestors 'none'"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


# --------------------------------------------------------------------------- rate limit

def test_writes_share_one_rate_limit_and_reads_are_not_limited(make_client: ClientFactory) -> None:
    client = make_client(rate_limit_verification_per_minute=3)
    created = _create(client)
    assert _transition(client, created["id"], "INVESTIGATING").status_code == 200
    assert _transition(client, created["id"], "CONTAINMENT").status_code == 200

    blocked_create = client.post(INCIDENTS, json=VALID)
    blocked_transition = _transition(client, created["id"], "RESOLVED")

    assert blocked_create.status_code == 429
    assert blocked_transition.status_code == 429
    assert blocked_create.json() == {"detail": "Too many requests."}
    assert 1 <= int(blocked_create.headers["retry-after"]) <= 60
    for _ in range(10):
        assert client.get(INCIDENTS).status_code == 200
    assert client.get(f"{INCIDENTS}/{created['id']}/timeline").status_code == 200
    assert client.get(INCIDENTS).json()["total"] == 1


def test_the_write_limit_is_released_after_the_window(make_client: ClientFactory) -> None:
    clock = FixedClock()
    client = make_client(clock, rate_limit_verification_per_minute=1)
    _create(client)
    assert client.post(INCIDENTS, json=VALID).status_code == 429

    clock.advance(61)

    assert client.post(INCIDENTS, json=VALID).status_code == 201


# --------------------------------------------------------------------------- indisponibilidade

def test_database_down_is_a_generic_503(make_client: ClientFactory) -> None:
    client = make_client(database_url=UNREACHABLE)

    responses = [client.get(INCIDENTS), client.get(f"{INCIDENTS}/summary"),
                 client.get(f"{INCIDENTS}/{new_id()}"), client.post(INCIDENTS, json=VALID)]

    for response in responses:
        assert response.status_code == 503
        assert response.json() == {"detail": "Incident store unavailable.",
                                   "code": "STORE_UNAVAILABLE"}
        assert "secret-pw" not in response.text

# --------------------------------------------------------------------------- exposição

def test_the_admin_api_is_not_mounted_unless_explicitly_enabled(
    make_client: ClientFactory,
) -> None:
    client = make_client(incident_admin_api_enabled=False)

    assert client.get(INCIDENTS).status_code == 404
    assert client.get(f"{INCIDENTS}/summary").status_code == 404
    assert client.post(INCIDENTS, json=VALID).status_code == 404
    assert client.get(f"{INCIDENTS}/{new_id()}/timeline").status_code == 404
    assert INCIDENTS not in client.get("/openapi.json").json()["paths"]


def test_the_old_public_path_no_longer_exists(client: TestClient) -> None:
    assert client.get("/api/v1/incidents").status_code == 404
    assert client.post("/api/v1/incidents", json=VALID).status_code == 404


def test_the_admin_api_is_off_by_default() -> None:
    assert Settings(app_env="test").incident_admin_api_enabled is False


def test_the_application_refuses_to_start_publicly_with_the_unauthenticated_admin_api(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="no authentication"):
        Settings(app_env="demo-public", database_url=f"sqlite:///{tmp_path / 'x.db'}",
                 incident_admin_api_enabled=True)


def test_the_admin_write_path_is_rate_limited(
    make_client: ClientFactory,
) -> None:
    client = make_client(rate_limit_verification_per_minute=1)
    assert client.post(INCIDENTS, json=VALID).status_code == 201

    assert client.post(INCIDENTS, json=VALID).status_code == 429


# ------------------------------------------------- referência a incidente anterior (ADR-0019)
# Estes testes usam a fixture `database_url` (SQLite e PostgreSQL), então a migration 0007 e os
# triggers de `related_incident_id` são exercitados pela API nos dois bancos.

RELATED_REJECTION = {
    "detail": "Related incident must be another existing closed incident.",
    "code": "INVALID_INCIDENT",
}


@pytest.fixture
def related_api(database_url: str) -> tuple[TestClient, FixedClock]:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    clock = FixedClock()
    settings = Settings(app_env="test", database_url=database_url,
                        incident_admin_api_enabled=True, rate_limit_verification_per_minute=200)
    return TestClient(create_app(settings, clock), raise_server_exceptions=False), clock


def _closed_incident(client: TestClient, clock: FixedClock) -> dict[str, Any]:
    created = _create(client)
    for status in ("INVESTIGATING", "RESOLVED", "CLOSED"):
        clock.advance(60)
        assert _transition(client, created["id"], status).status_code == 200
    body: dict[str, Any] = client.get(f"{INCIDENTS}/{created['id']}").json()
    assert body["status"] == "CLOSED"
    return body


def test_a_new_incident_can_reference_a_closed_one_through_the_api(
    related_api: tuple[TestClient, FixedClock],
) -> None:
    client, clock = related_api
    original = _closed_incident(client, clock)
    timeline_before = client.get(f"{INCIDENTS}/{original['id']}/timeline").json()
    clock.advance(60)

    response = client.post(INCIDENTS, json={**VALID, "related_incident_id": original["id"]})

    assert response.status_code == 201, response.text
    created = response.json()
    assert created["related_incident_id"] == original["id"]
    assert created["status"] == "OPEN" and created["id"] != original["id"]
    assert client.get(f"{INCIDENTS}/{created['id']}").json() == created
    # O original não é reaberto nem alterado, e a timeline dele não ganha entradas.
    assert client.get(f"{INCIDENTS}/{original['id']}").json() == original
    assert client.get(f"{INCIDENTS}/{original['id']}/timeline").json() == timeline_before
    # Sem referência, o campo vem nulo.
    assert _create(client)["related_incident_id"] is None


@pytest.mark.parametrize("target", ["open", "unknown", "malformed", "not-a-uuid", "empty"])
def test_invalid_references_get_one_generic_422_that_reveals_nothing(
    related_api: tuple[TestClient, FixedClock], target: str,
) -> None:
    client, _clock = related_api
    open_incident = _create(client)
    reference = {"open": open_incident["id"], "unknown": new_id(), "malformed": "x",
                 "not-a-uuid": "0f6c1d4e-5b7a-4c2d-8e3f-ZZZZZZZZZZZZ", "empty": ""}[target]
    total = client.get(INCIDENTS).json()["total"]

    response = client.post(INCIDENTS, json={**VALID, "related_incident_id": reference})

    assert response.status_code == 422
    # Mesma resposta para alvo aberto e inexistente: a API não diz se o incidente existe.
    assert response.json() == RELATED_REJECTION
    assert response.headers["cache-control"] == "no-store"
    assert len(reference) < 8 or reference not in response.text  # sem eco do valor enviado
    assert client.get(INCIDENTS).json()["total"] == total


def test_open_and_unknown_targets_are_indistinguishable(
    related_api: tuple[TestClient, FixedClock],
) -> None:
    client, _clock = related_api
    open_incident = _create(client)
    existing = client.post(INCIDENTS, json={**VALID, "related_incident_id": open_incident["id"]})
    missing = client.post(INCIDENTS, json={**VALID, "related_incident_id": new_id()})
    assert (existing.status_code, existing.json()) == (missing.status_code, missing.json())


@pytest.mark.parametrize("value", ["a" * 37, 5, ["x"], {"id": "x"}])
def test_references_with_the_wrong_shape_are_schema_errors_without_echo(
    related_api: tuple[TestClient, FixedClock], value: Any,
) -> None:
    client, _clock = related_api
    response = client.post(INCIDENTS, json={**VALID, "related_incident_id": value})
    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [
        ["body", "related_incident_id"]]
    assert "a" * 37 not in response.text


def test_a_client_cannot_choose_the_id_so_self_reference_is_impossible_through_the_api(
    related_api: tuple[TestClient, FixedClock],
) -> None:
    # O id é gerado no servidor; mandar `id` é recusado pelo schema. A autorreferência também é
    # recusada no domínio e no banco (testes de domínio e de repositório).
    client, _clock = related_api
    own = new_id()
    response = client.post(INCIDENTS, json={**VALID, "id": own, "related_incident_id": own})
    assert response.status_code == 422
    assert client.get(INCIDENTS).json()["total"] == 0


def test_the_reference_cannot_be_changed_after_creation_through_the_api(
    related_api: tuple[TestClient, FixedClock],
) -> None:
    client, clock = related_api
    first, second = _closed_incident(client, clock), _closed_incident(client, clock)
    clock.advance(60)
    created = _create(client, related_incident_id=first["id"])
    path = f"{INCIDENTS}/{created['id']}"

    for method in ("PUT", "PATCH"):
        response = client.request(method, path, json={"related_incident_id": second["id"]})
        assert response.status_code == 405, method
    for value in (second["id"], None):
        response = _transition(client, created["id"], "INVESTIGATING", related_incident_id=value)
        assert response.status_code == 422
    assert client.get(path).json() == created

    # As transições normais seguem e preservam a referência até o encerramento.
    for status in ("INVESTIGATING", "RESOLVED", "CLOSED"):
        clock.advance(60)
        moved = _transition(client, created["id"], status)
        assert moved.status_code == 200
        assert moved.json()["related_incident_id"] == first["id"]
