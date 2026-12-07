"""Rotas efetivamente registradas na aplicação principal (`verity.main.create_app`).

Em `demo-public`, `/docs` e `/openapi.json` ficam desligados de propósito (`main.py`,
`docs/delivery/deploy-render.md`). Este teste confere as rotas pela própria aplicação, sem
depender da documentação OpenAPI.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.unit.transaction_intelligence.simulation_support import FakeSimulator, evidence
from verity.main import create_app
from verity.shared.config import Settings

TRANSACTION_ROUTES = {
    ("POST", "/api/v1/transactions/analyses"),
    ("GET", "/api/v1/transactions/catalog"),
    ("POST", "/api/v1/transactions/lookups"),
    ("GET", "/api/v1/transactions/networks"),
}


def _routes(app: FastAPI) -> set[tuple[str, str]]:
    # FastAPI 0.165 guarda os routers incluídos como `_IncludedRouter`, sem `path` por rota. O
    # esquema gerado em memória lista as rotas efetivas mesmo com `openapi_url=None` (nada é
    # publicado por isso).
    paths = app.openapi()["paths"]
    return {(method.upper(), path) for path, operations in paths.items() for method in operations}


def test_transaction_routes_are_registered_in_the_public_app() -> None:
    routes = _routes(create_app(Settings(app_env="demo-public")))
    assert routes >= TRANSACTION_ROUTES
    assert ("GET", "/api/v1/health") in routes
    # Não existe um segundo prefixo para o mesmo contexto.
    assert not any("transaction-intelligence" in path for _, path in routes)


def test_public_demo_keeps_openapi_disabled_and_serves_the_real_catalog_path() -> None:
    client = TestClient(create_app(Settings(app_env="demo-public")))
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404
    assert client.get("/api/v1/transaction-intelligence/catalog").status_code == 404
    assert client.get("/api/v1/transactions/catalog").status_code == 200


def test_catalog_reports_ruleset_1_2_0_and_both_profiles_with_the_simulator_wired() -> None:
    app = create_app(Settings(app_env="demo-public"), simulation_port=FakeSimulator(evidence()))
    body = TestClient(app).get("/api/v1/transactions/catalog").json()
    assert (body["ruleset_version"], body["abi_catalog_version"]) == ("1.2.0", "1.0.0")
    assert body["profiles"] == 2
    assert {(p["profile_id"], p["chain_id"]) for p in body["contract_profiles"]} == {
        ("DEMO_TOKEN_31337", 31337), ("DIVERGENT_TOKEN_31337", 31337)}


def test_without_simulator_the_catalog_reports_the_preserved_ruleset() -> None:
    body = TestClient(create_app(Settings(app_env="demo-public"))).get(
        "/api/v1/transactions/catalog").json()
    assert body["ruleset_version"] == "1.1.0"
