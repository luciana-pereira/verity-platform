"""Blueprint do Render e conexão com o Neon (ADR-0018, D-DEPLOY-2), sem rede e sem banco.

O `render.yaml` não pode provisionar banco no Render nem trazer credencial: `DATABASE_URL` é
um secret cadastrado no painel. A URL Direct do Neon (com `sslmode=require` e
`channel_binding=require`) precisa chegar intacta ao driver. As checagens são estruturais, sobre
o texto do arquivo, porque o backend não depende de um parser YAML; a sintaxe e o schema oficial
do Render são validados à parte (docs/delivery/deploy-render.md).
"""

import re

import pytest

from tests.support import BACKEND_DIR
from verity.shared.config import normalize_database_url
from verity.shared.infrastructure.db import create_db_engine

REPO = BACKEND_DIR.parents[1]
BLUEPRINT = REPO / "render.yaml"
ENTRYPOINT = REPO / "deploy" / "entrypoint.sh"
URL_WITH_CREDENTIALS = re.compile(r"[a-z][a-z0-9+.-]*://[^\s/:@'\"]+:[^\s/@'\"]+@")


def _content_lines() -> list[str]:
    """Linhas do Blueprint sem comentários (o que o Render de fato interpreta)."""
    lines = []
    for raw in BLUEPRINT.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if line.strip():
            lines.append(line)
    return lines


def _env_blocks() -> dict[str, list[str]]:
    """Cada item de `envVars`, indexado pela chave, com as linhas que o compõem."""
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in _content_lines():
        match = re.match(r"^\s*- key: (\S+)$", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current is not None and re.match(r"^\s{8,}\S", line):
            blocks[current].append(line.strip())
        else:
            current = None
    return blocks


def test_the_blueprint_does_not_provision_a_database_on_render() -> None:
    content = "\n".join(_content_lines())
    assert not re.search(r"(?m)^databases:", content)
    assert "fromDatabase" not in content
    assert "verity-db" not in content
    assert re.search(r"(?m)^services:$", content)


def test_database_url_is_a_required_secret_without_a_value() -> None:
    block = _env_blocks()["DATABASE_URL"]
    assert block == ["sync: false"]  # o Render pede o valor no painel; nada fixo no arquivo


def test_the_blueprint_has_no_credentials_or_connection_strings() -> None:
    text = BLUEPRINT.read_text(encoding="utf-8")  # inclui os comentários
    assert not URL_WITH_CREDENTIALS.search(text)
    assert not re.search(r"postgres(ql)?(\+psycopg)?://", text)
    assert not re.search(r"\bep-[a-z0-9-]+\.[a-z0-9.-]*neon\.tech\b", text)
    assert not re.search(r"(?i)\b(password|passwd|secret_key|api[_-]?key)\s*:", text)


def test_the_web_service_and_its_settings_are_preserved() -> None:
    content = "\n".join(_content_lines())
    for setting in ("type: web", "name: verity", "runtime: docker", "plan: free",
                    "dockerfilePath: ./Dockerfile", "dockerContext: .",
                    "healthCheckPath: /api/v1/health", "autoDeployTrigger: commit"):
        assert re.search(rf"(?m)^\s+(- )?{re.escape(setting)}$", content), setting
    assert content.count("- type:") == 1  # um único serviço
    env = _env_blocks()
    assert env["APP_ENV"] == ["value: demo-public"]
    assert env["LOG_LEVEL"] == ["value: INFO"]
    # D-HTTP-2: atrás do Cloudflare, o cliente vem de CF-Connecting-IP; 3 saltos como reserva.
    assert env["CLIENT_IP_HEADER"] == ["value: cf-connecting-ip"]
    assert env["TRUSTED_PROXY_HOPS"] == ['value: "3"']
    assert set(env) == {"DATABASE_URL", "APP_ENV", "LOG_LEVEL", "CLIENT_IP_HEADER",
                        "TRUSTED_PROXY_HOPS"}


def test_the_entrypoint_requires_postgresql_and_migrates_before_starting() -> None:
    script = ENTRYPOINT.read_text(encoding="utf-8")
    assert "postgres://?* | postgresql://?* | postgresql+psycopg://?*" in script
    migrate = script.index("alembic upgrade head")
    start = script.index("exec uvicorn")
    assert migrate < start  # migrations antes de subir a API
    assert "DATABASE_URL" in script and "echo \"$DATABASE_URL" not in script  # nunca imprime a URL


NEON_DIRECT = ("postgresql://verity_owner:synthetic-pw@ep-cool-darkness-123456.us-east-2.aws."
               "neon.tech/neondb?sslmode=require&channel_binding=require")


def test_a_neon_direct_url_keeps_its_tls_parameters_and_reaches_the_driver() -> None:
    url = normalize_database_url(NEON_DIRECT)
    assert url.startswith("postgresql+psycopg://")
    assert url.endswith("?sslmode=require&channel_binding=require")
    engine = create_db_engine(url)  # não conecta
    try:
        _args, kwargs = engine.dialect.create_connect_args(engine.url)
        assert kwargs["sslmode"] == "require"
        assert kwargs["channel_binding"] == "require"
        assert kwargs["host"].endswith(".neon.tech") and kwargs["dbname"] == "neondb"
        assert "synthetic-pw" not in repr(engine) and "synthetic-pw" not in str(engine.url)
    finally:
        engine.dispose()


@pytest.mark.parametrize("sslmode", ["require", "verify-full"])
def test_other_tls_modes_are_passed_through_unchanged(sslmode: str) -> None:
    engine = create_db_engine(normalize_database_url(
        f"postgres://u:synthetic-pw@ep-x-1.neon.tech/neondb?sslmode={sslmode}"))
    try:
        assert engine.dialect.create_connect_args(engine.url)[1]["sslmode"] == sslmode
    finally:
        engine.dispose()
