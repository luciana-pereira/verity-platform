"""API pública do chat da Lina (D-10): mensagem de texto, resposta determinística."""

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

MESSAGES = "/api/v1/lina-chat/messages"

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[ClientFactory]:
    url = f"sqlite:///{tmp_path / 'lina-chat.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(**overrides: Any) -> TestClient:
        settings = Settings(app_env=overrides.pop("app_env", "test"), database_url=url,
                            **overrides)
        return TestClient(create_app(settings, FixedClock()), raise_server_exceptions=False)

    yield factory


def test_a_message_about_a_known_topic_gets_a_deterministic_reply_with_sources(
    make_client: ClientFactory,
) -> None:
    response = make_client().post(MESSAGES, json={"message": "Recebi um phishing agora"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["topic"] == "PHISHING"
    assert body["text"] != ""
    assert all(source.startswith("https://cartilha.cert.br/") for source in body["sources"])


def test_the_same_message_always_gets_the_same_reply(make_client: ClientFactory) -> None:
    client = make_client()
    first = client.post(MESSAGES, json={"message": "Minha conta foi invadida"}).json()
    second = client.post(MESSAGES, json={"message": "Minha conta foi invadida"}).json()
    assert first == second


def test_asking_lina_to_decide_authenticity_is_always_refused(make_client: ClientFactory) -> None:
    body = make_client().post(MESSAGES, json={"message": "Esse link é seguro?"}).json()
    assert body["topic"] == "AUTHENTICITY_REFUSED"


def test_an_unknown_topic_does_not_invent_a_procedure(make_client: ClientFactory) -> None:
    body = make_client().post(MESSAGES, json={"message": "Qual é a capital da França?"}).json()
    assert body["topic"] == "OUT_OF_SCOPE"


def test_an_oversized_message_is_rejected_with_422_without_echo(
    make_client: ClientFactory,
) -> None:
    response = make_client().post(MESSAGES, json={"message": "a" * 2001})
    assert response.status_code == 422
    assert "a" * 50 not in response.text


def test_schema_errors_are_422_without_echo(make_client: ClientFactory) -> None:
    response = make_client().post(MESSAGES, json={"message": "oi", "extra": "SEGREDO-ECO"})
    assert response.status_code == 422
    assert "SEGREDO-ECO" not in response.text


def test_chat_has_its_own_rate_limit_bucket_independent_from_other_routes(
    make_client: ClientFactory,
) -> None:
    client = make_client(rate_limit_verification_per_minute=2)
    statuses = [client.post(MESSAGES, json={"message": "oi"}).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]
    other = client.post("/api/v1/verifications",
                        json={"input_type": "DOMAIN", "value": "exemplo.test"})
    assert other.status_code != 429


def test_chat_writes_nothing_to_the_database(make_client: ClientFactory, tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "lina-chat.db"

    def snapshot() -> dict[str, int]:
        with sqlite3.connect(db_path) as connection:
            tables = [row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")]
            return {t: connection.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                    for t in tables}

    client = make_client()
    before = snapshot()
    client.post(MESSAGES, json={"message": "Recebi um phishing"})
    client.post(MESSAGES, json={"message": "Minha conta foi invadida"})
    assert snapshot() == before
