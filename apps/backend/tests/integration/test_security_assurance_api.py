"""API de Security Assurance (D-10): visão só leitura dos achados do laboratório.
Desde 2026-12-03 a rota não faz parte do produto publicado: só é montada com
`security_findings_path` explícito e é recusada em `demo-public` (separação PRD x laboratório).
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

FINDINGS = "/api/v1/security-assurance/findings"
REPO_FINDINGS_DIR = BACKEND_DIR.parents[1] / "lab" / "findings"

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[ClientFactory]:
    url = f"sqlite:///{tmp_path / 'sec-assurance.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(**overrides: Any) -> TestClient:
        settings = Settings(app_env=overrides.pop("app_env", "test"), database_url=url,
                            **overrides)
        return TestClient(create_app(settings, FixedClock()), raise_server_exceptions=False)

    yield factory


def test_lists_the_two_real_findings_with_no_invented_content(make_client: ClientFactory) -> None:
    response = make_client(security_findings_path=REPO_FINDINGS_DIR).get(FINDINGS)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["lab_status"] == "ACTIVE"
    ids = [f["finding_id"] for f in body["findings"]]
    assert ids == ["LAB-001", "LAB-002"]

    lab_001 = body["findings"][0]
    assert lab_001["status"] == "VERIFIED"
    assert lab_001["cwe"] == "CWE-89"
    assert lab_001["asvs_refs"] == ["V1.2.4"]
    assert any(s["heading"] == "Evidência" for s in lab_001["sections"])

    lab_002 = body["findings"][1]
    assert lab_002["cwe"] == "CWE-79"
    assert lab_002["asvs_refs"] == ["V1.2.1", "V1.2.3", "V1.3.1"]


def test_without_a_configured_path_the_route_does_not_exist(make_client: ClientFactory) -> None:
    assert make_client().get(FINDINGS).status_code == 404


def test_the_published_product_refuses_to_serve_lab_findings(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not part of the published product"):
        Settings(app_env="demo-public", database_url=f"sqlite:///{tmp_path / 'x.db'}",
                 security_findings_path=REPO_FINDINGS_DIR)


def test_the_published_product_has_no_lab_route(make_client: ClientFactory) -> None:
    client = make_client(app_env="demo-public")
    assert client.get(FINDINGS).status_code == 404
    paths = {getattr(route, "path", "") for route in client.app.routes}  # type: ignore[attr-defined]
    assert not any("security-assurance" in path for path in paths)


def test_a_missing_directory_also_yields_an_empty_list(
    make_client: ClientFactory, tmp_path: Path,
) -> None:
    response = make_client(security_findings_path=tmp_path / "nao-existe").get(FINDINGS)
    assert response.status_code == 200
    assert response.json()["findings"] == []


def test_the_response_never_declares_full_asvs_compliance(make_client: ClientFactory) -> None:
    text = make_client(security_findings_path=REPO_FINDINGS_DIR).get(FINDINGS).text
    assert "conform" not in text.lower()
    assert "certifi" not in text.lower()
