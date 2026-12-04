"""Frontend servido pelo FastAPI na mesma origem da API (D-FE-2)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from verity.main import FRONTEND_SECURITY_HEADERS, create_app
from verity.shared.config import Settings


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>VERITY</title>", encoding="utf-8")
    (tmp_path / "assets" / "app-abc123.js").write_text("export {};", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(dist: Path) -> TestClient:
    return TestClient(create_app(Settings(app_env="test", frontend_dist_path=dist)))


def test_index_is_served_at_root_with_security_headers(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "<title>VERITY</title>" in response.text
    assert response.headers["Cache-Control"] == "no-cache"
    for name, value in FRONTEND_SECURITY_HEADERS.items():
        assert response.headers[name] == value


def test_csp_connects_only_to_self_without_simulator(client: TestClient) -> None:
    csp = client.get("/").headers["Content-Security-Policy"]
    assert "connect-src 'self';" in csp


def test_csp_allows_only_the_configured_simulator_origin(dist: Path) -> None:
    settings = Settings(app_env="test", frontend_dist_path=dist,
                        evm_simulator_origin="https://Verity-Sim.example")
    csp = TestClient(create_app(settings)).get("/").headers["Content-Security-Policy"]
    assert "connect-src 'self' https://verity-sim.example;" in csp
    assert "script-src 'self';" in csp  # nada além do connect-src muda


@pytest.mark.parametrize("origin", [
    "http://verity-sim.example", "https://verity-sim.example/path", "https://*.example",
    "https://a.example; script-src *", "javascript:alert(1)",
])
def test_simulator_origin_must_be_a_plain_https_origin(origin: str) -> None:
    with pytest.raises(ValueError):
        Settings(app_env="test", evm_simulator_origin=origin)


def test_assets_are_served(client: TestClient) -> None:
    response = client.get("/assets/app-abc123.js")
    assert response.status_code == 200
    assert response.text == "export {};"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_api_keeps_precedence_over_static_files(client: TestClient) -> None:
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    assert client.get("/api/v1/does-not-exist").status_code == 404


def test_paths_outside_dist_are_not_served(client: TestClient, dist: Path) -> None:
    (dist.parent / "secret.txt").write_text("x", encoding="utf-8")
    assert client.get("/../secret.txt").status_code == 404
    assert client.get("/assets/..%2F..%2Fsecret.txt").status_code == 404


def test_no_cors_headers(client: TestClient) -> None:
    response = client.get("/", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_without_setting_only_the_api_is_served() -> None:
    client = TestClient(create_app(Settings(app_env="test")))
    assert client.get("/").status_code == 404
    assert client.get("/api/v1/health").status_code == 200


def test_missing_dist_fails_at_startup(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        create_app(Settings(app_env="test", frontend_dist_path=tmp_path / "missing"))
