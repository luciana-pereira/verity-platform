"""Regras de rate limit com segmentos `{nome}` no caminho (rotas com identificador)."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.support import FixedClock
from verity.shared.infrastructure.http_security import RateLimitMiddleware, RateLimitRule
from verity.shared.infrastructure.rate_limit import SlidingWindowRateLimiter


def _app(limit: int) -> TestClient:
    app = FastAPI()

    @app.post("/items")
    def create() -> dict[str, str]:
        return {"ok": "create"}

    @app.post("/items/{item_id}/act")
    def act(item_id: str) -> dict[str, str]:
        return {"ok": item_id}

    @app.post("/items/{item_id}/other")
    def other(item_id: str) -> dict[str, str]:
        return {"ok": item_id}

    app.add_middleware(
        RateLimitMiddleware,
        limiters={"items": SlidingWindowRateLimiter(FixedClock(), limit)},
        rules=(
            RateLimitRule("POST", "/items", "items"),
            RateLimitRule("POST", "/items/{item_id}/act", "items"),
        ),
    )
    return TestClient(app)


def test_a_templated_rule_shares_the_bucket_with_the_exact_rule() -> None:
    client = _app(limit=2)

    assert client.post("/items").status_code == 200
    assert client.post("/items/abc/act").status_code == 200
    assert client.post("/items").status_code == 429
    assert client.post("/items/other-id/act").status_code == 429


def test_a_templated_rule_matches_exactly_one_segment() -> None:
    client = _app(limit=1)

    assert client.post("/items/abc/other").status_code == 200  # rota sem regra
    assert client.post("/items/abc/other").status_code == 200
    assert client.post("/items/a/b/act").status_code == 404  # dois segmentos: não casa
    assert client.post("/items/abc/act").status_code == 200
    assert client.post("/items/abc/act").status_code == 429


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
def test_other_methods_are_not_counted(method: str) -> None:
    client = _app(limit=1)

    assert client.request(method, "/items/abc/act").status_code == 405
    assert client.post("/items/abc/act").status_code == 200


def test_rules_may_be_a_one_shot_iterable() -> None:
    rules = iter([RateLimitRule("POST", "/items/{item_id}/act", "items")])
    app = FastAPI()

    @app.post("/items/{item_id}/act")
    def act(item_id: str) -> dict[str, str]:
        return {"ok": item_id}

    app.add_middleware(
        RateLimitMiddleware,
        limiters={"items": SlidingWindowRateLimiter(FixedClock(), 1)},
        rules=rules,
    )
    client = TestClient(app)

    assert client.post("/items/x/act").status_code == 200
    assert client.post("/items/x/act").status_code == 429

