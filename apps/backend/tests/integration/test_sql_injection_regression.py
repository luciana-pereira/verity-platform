"""Regressão de LAB-001 (lab/findings/LAB-001.md): bypass de login por SQL injection,
reproduzido no Juice Shop isolado do laboratório. A VERITY não tem login nesta entrega, então o
achado é testado contra a classe de falha (concatenação de entrada em SQL), nas rotas públicas
que recebem texto livre do usuário e o levam à persistência: `POST /api/v1/verifications`,
`POST /api/v1/verifications/message` e `POST /api/v1/transactions/analyses`.

Defesa equivalente (já aplicada, D-ARCH-SEC-1): todo acesso a banco usa SQLAlchemy ORM/Core com
parâmetros ligados (`session.execute`, `session.get`, `session.add`); nenhuma rota concatena
entrada do usuário em uma string SQL. Este teste prova isso de ponta a ponta: os mesmos payloads
que comprometem o Juice Shop não alteram nenhuma tabela da VERITY e nunca produzem um erro de
banco vazado ao cliente (T-20, SC-13).
"""

import sqlite3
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

# Os mesmos payloads clássicos do achado LAB-001, mais variações de T-20 (erro vazado) e de
# injeção baseada em tempo, que tentariam prender a conexão do banco.
SQLI_PAYLOADS = [
    "' OR 1=1--",
    "' OR '1'='1",
    "'; DROP TABLE shared_audit_log;--",
    "' UNION SELECT 1,2,3--",
    "1'; SELECT pg_sleep(5);--",
    "glina.example'); DELETE FROM trust_watermarks;--",
]

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "sqli.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{path}"
    command.upgrade(config, "head")
    return path


@pytest.fixture
def make_client(db_path: Path) -> Iterator[ClientFactory]:
    def factory(**overrides: Any) -> TestClient:
        settings = Settings(app_env=overrides.pop("app_env", "test"),
                            database_url=f"sqlite:///{db_path}", **overrides)
        return TestClient(create_app(settings, FixedClock()), raise_server_exceptions=False)

    yield factory


# Única tabela que uma verificação pública sempre incrementa, de propósito: um contador
# agregado por estado e motivo, sem o valor consultado (CN-31, D-F2-5). Não é efeito do
# payload; é o comportamento normal de qualquer entrada, válida ou não.
EXPECTED_TO_CHANGE = {"shared_metric_counters"}


def _table_counts(db_path: Path) -> dict[str, int]:
    with sqlite3.connect(db_path) as connection:
        tables = [row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                for table in tables if table not in EXPECTED_TO_CHANGE}


@pytest.mark.parametrize("payload", SQLI_PAYLOADS)
def test_sqli_payloads_as_a_channel_value_never_alter_the_database_or_leak_a_db_error(
    make_client: ClientFactory, db_path: Path, payload: str,
) -> None:
    before = _table_counts(db_path)
    client = make_client()
    response = client.post("/api/v1/verifications", json={"input_type": "DOMAIN", "value": payload})
    # Nunca um 500 vazando detalhe de banco; sempre um dos três estados do contrato (ADR-0009).
    assert response.status_code in (200, 422), response.text
    if response.status_code == 200:
        assert response.json()["state"] in ("RECOGNIZED", "NOT_RECOGNIZED", "UNABLE_TO_CONFIRM")
    assert "sqlite3" not in response.text.lower()
    assert "sql" not in response.text.lower() or "sqlite3" not in response.text.lower()
    assert _table_counts(db_path) == before  # nenhuma tabela foi alterada pelo payload


@pytest.mark.parametrize("payload", SQLI_PAYLOADS)
def test_sqli_payloads_in_a_message_never_alter_the_database(
    make_client: ClientFactory, db_path: Path, payload: str,
) -> None:
    before = _table_counts(db_path)
    client = make_client()
    response = client.post("/api/v1/verifications/message", json={"text": f"veja {payload} agora"})
    assert response.status_code in (200, 422), response.text
    assert _table_counts(db_path) == before


@pytest.mark.parametrize("payload", SQLI_PAYLOADS)
def test_sqli_payloads_in_a_transaction_address_never_alter_the_database(
    make_client: ClientFactory, db_path: Path, payload: str,
) -> None:
    before = _table_counts(db_path)
    client = make_client()
    body = {"chain_id": 31337, "from": payload, "to": payload, "value": "0", "data": "0x"}
    response = client.post("/api/v1/transactions/analyses", json=body)
    # Endereço inválido: sempre REJECTED determinístico, nunca erro de banco (análise não grava).
    assert response.status_code == 200, response.text
    assert response.json()["result"] == "REJECTED"
    assert _table_counts(db_path) == before


def _function_param_names(func: Any) -> set[str]:
    args = func.args
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names


def _references_a_name(node: Any, names: set[str]) -> bool:
    import ast

    return any(isinstance(n, ast.Name) and n.id in names for n in ast.walk(node))


def _sql_fstrings_referencing_params(tree: Any) -> list[str]:
    """f-strings que montam SQL interpolando um PARÂMETRO DA FUNÇÃO (dado que entrou de fora
    dela, possivelmente vindo do usuário), direta ou indiretamente (ex.: `param.lower()`).
    Constantes do módulo (como os nomes fixos em `APPEND_ONLY_TABLES`) e variáveis de laço sobre
    constantes do próprio módulo não contam: isso é a prática normal para DDL gerado em código,
    não o padrão de risco de T-20.
    """
    import ast

    sql_keywords = ("select", "insert", "update", "delete", "drop", "truncate")
    hits = []
    for func in ast.walk(tree):
        if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        params = _function_param_names(func)
        if not params:
            continue
        for node in ast.walk(func):
            if not isinstance(node, ast.JoinedStr):
                continue
            text = "".join(str(v.value) for v in node.values
                          if isinstance(v, ast.Constant)).lower()
            if not any(keyword in text for keyword in sql_keywords):
                continue
            for value in node.values:
                if not isinstance(value, ast.FormattedValue):
                    continue
                if _references_a_name(value.value, params):
                    hits.append(f"{func.name}: {ast.dump(value.value)}")
    return hits


def test_no_backend_function_builds_sql_by_interpolating_one_of_its_own_parameters() -> None:
    """Defesa equivalente verificada estaticamente (T-20): nenhuma função monta uma string SQL
    interpolando um dos próprios parâmetros, que é o padrão exato do achado LAB-001 (o `email`
    recebido pela rota de login do Juice Shop entra direto na consulta). DDL que interpola
    constantes do próprio módulo (nomes de tabela fixos) não é esse padrão e está fora do alvo
    desta checagem.
    """
    import ast

    violations = {}
    src = BACKEND_DIR / "src"
    for path in src.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        hits = _sql_fstrings_referencing_params(tree)
        if hits:
            violations[str(path.relative_to(BACKEND_DIR))] = hits
    assert violations == {}
