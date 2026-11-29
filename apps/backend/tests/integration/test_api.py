import pytest
from fastapi.testclient import TestClient

from verity.main import REQUEST_ID_HEADER, create_app
from verity.shared.config import Settings
from verity.shared.kernel.ids import is_valid_id


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings(app_env="test")))


def test_health_returns_only_status(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_valid_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "abc-12345678"})
    assert response.headers[REQUEST_ID_HEADER] == "abc-12345678"


@pytest.mark.parametrize("incoming", ["", "short", "bad id with spaces", "x" * 65, "id;DROP-TABLE"])
def test_invalid_request_id_is_replaced(client: TestClient, incoming: str) -> None:
    response = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: incoming})
    assert is_valid_id(response.headers[REQUEST_ID_HEADER])


def test_docs_available_outside_public_demo(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 200


def test_public_demo_hides_docs_and_openapi() -> None:
    client = TestClient(create_app(Settings(app_env="demo-public")))
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1/health").status_code == 200
