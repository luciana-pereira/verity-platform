"""Modo público de Incident Response (ADR-0025, Proposed): consulta aberta, escrita com credencial.

Não há tela de login: a credencial vai só no cabeçalho `Authorization` de quem opera a API.
"""

import hashlib
import logging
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
from verity.shared.infrastructure.admin_credential import AdminCredential, CredentialCheck

INCIDENTS = "/api/v1/admin/incidents"
TOKEN = "t" * 20 + "-sintetico-de-teste-0123456789"  # 50 caracteres, só para teste
DIGEST = hashlib.sha256(TOKEN.encode()).hexdigest()
VALID: dict[str, Any] = {
    "title": "Canal falso reportado", "description": "Relato sintético.",
    "severity": "HIGH", "priority": "P2", "category": "CHANNEL_IMPERSONATION",
    "source": "USER_REPORT",
}
Factory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Factory]:
    url = f"sqlite:///{tmp_path / 'incidents-public.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(**overrides: Any) -> TestClient:
        settings = Settings(app_env=overrides.pop("app_env", "test"), database_url=url,
                            incident_public_read_enabled=True, **overrides)
        return TestClient(create_app(settings, FixedClock()), raise_server_exceptions=False)

    yield factory


def test_public_read_without_credential(make_client: Factory) -> None:
    client = make_client(incident_admin_token_sha256=DIGEST)
    assert client.get(INCIDENTS).status_code == 200
    assert client.get(f"{INCIDENTS}/summary").status_code == 200


def test_write_without_configured_credential_is_disabled(make_client: Factory) -> None:
    client = make_client()
    response = client.post(INCIDENTS, json=VALID, headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 503
    assert response.json()["code"] == "ADMIN_WRITE_DISABLED"
    assert client.get(INCIDENTS).json()["total"] == 0


@pytest.mark.parametrize("header", [
    None, "", f"Basic {TOKEN}", "Bearer curto", f"Bearer {TOKEN}x", f"bearer {TOKEN[:-1]}",
])
def test_write_with_missing_or_invalid_credential_is_forbidden(
        make_client: Factory, header: str | None, caplog: pytest.LogCaptureFixture) -> None:
    client = make_client(incident_admin_token_sha256=DIGEST)
    headers = {} if header is None else {"Authorization": header}
    with caplog.at_level(logging.INFO):
        response = client.post(INCIDENTS, json=VALID, headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "ADMIN_CREDENTIAL_INVALID"
    assert TOKEN[:20] not in response.text and TOKEN[:20] not in caplog.text
    assert client.get(INCIDENTS).json()["total"] == 0


def test_write_with_valid_credential(make_client: Factory,
                                     caplog: pytest.LogCaptureFixture) -> None:
    client = make_client(incident_admin_token_sha256=DIGEST)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    with caplog.at_level(logging.INFO):
        created = client.post(INCIDENTS, json=VALID, headers=auth)
    assert created.status_code == 201
    incident_id = created.json()["id"]
    moved = client.post(f"{INCIDENTS}/{incident_id}/transitions",
                        json={"new_status": "INVESTIGATING", "reason": "Triagem."}, headers=auth)
    assert moved.status_code == 200
    denied = client.post(f"{INCIDENTS}/{incident_id}/transitions",
                         json={"new_status": "CONTAINMENT", "reason": "x"})
    assert denied.status_code == 403
    assert client.get(f"{INCIDENTS}/{incident_id}").json()["status"] == "INVESTIGATING"
    assert TOKEN not in caplog.text and DIGEST not in caplog.text


def test_invalid_payload_with_valid_credential_is_still_validated(make_client: Factory) -> None:
    client = make_client(incident_admin_token_sha256=DIGEST)
    response = client.post(INCIDENTS, json={**VALID, "title": "<script>x</script>"},
                           headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 422


def test_failed_attempts_count_toward_the_rate_limit(make_client: Factory) -> None:
    client = make_client(incident_admin_token_sha256=DIGEST,
                         rate_limit_verification_per_minute=3)
    codes = [client.post(INCIDENTS, json=VALID, headers={"Authorization": "Bearer " + "z" * 40})
             .status_code for _ in range(4)]
    assert codes == [403, 403, 403, 429]


def test_public_mode_is_allowed_in_demo_public() -> None:
    settings = Settings(app_env="demo-public", incident_public_read_enabled=True,
                        incident_admin_token_sha256=DIGEST)
    assert settings.incident_public_read_enabled and not settings.incident_admin_api_enabled


def test_demo_public_still_refuses_the_unauthenticated_admin_api() -> None:
    with pytest.raises(ValueError):
        Settings(app_env="demo-public", incident_admin_api_enabled=True)


@pytest.mark.parametrize("digest", ["abc", "g" * 64, TOKEN])
def test_token_digest_must_be_sha256_hex(digest: str) -> None:
    with pytest.raises(ValueError) as error:
        Settings(app_env="test", incident_admin_token_sha256=digest)
    assert TOKEN not in str(error.value)


def test_credential_check_outcomes() -> None:
    assert AdminCredential(None).check(f"Bearer {TOKEN}") is CredentialCheck.NOT_CONFIGURED
    credential = AdminCredential(DIGEST)
    assert credential.check(None) is CredentialCheck.MISSING
    assert credential.check(f"Bearer {TOKEN}") is CredentialCheck.OK
    assert credential.check(f"Bearer {TOKEN[::-1]}") is CredentialCheck.INVALID
