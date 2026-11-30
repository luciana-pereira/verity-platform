from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.support import BACKEND_DIR
from verity.shared.config import Settings

ENV_EXAMPLE = BACKEND_DIR.parents[1] / ".env.example"


def test_defaults_are_local_sqlite(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("APP_ENV", "DATABASE_URL", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings()
    assert settings.app_env == "local-dev"
    assert settings.database_url.startswith("sqlite:///")
    assert settings.log_level == "INFO"


def test_reads_typed_values_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "demo-public")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    settings = Settings()
    assert settings.app_env == "demo-public"
    assert settings.log_level == "WARNING"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE_URL", "postgresql://user:pw@db/verity"),
        ("APP_ENV", "production"),
        ("LOG_LEVEL", "TRACE"),
    ],
)
def test_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_private_key_path_is_never_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    # ADR-0013: o backend não lê a chave privada do registro.
    monkeypatch.setenv("ED25519_PRIVATE_KEY_PATH", "/keys/registry.key")
    settings = Settings()
    assert "/keys/registry.key" not in settings.model_dump_json()
    assert not any("private" in field for field in Settings.model_fields)


def test_env_example_is_accepted_by_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    # O exemplo versionado precisa carregar sem erro e sem variáveis obsoletas de chave.
    names = [line.split("=", 1)[0] for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]
    for name in names:
        monkeypatch.delenv(name, raising=False)
    assert not [name for name in names if name.startswith("ED25519_")]
    settings = Settings(_env_file=ENV_EXAMPLE)
    assert settings.app_env == "local-dev"
    assert settings.log_level == "INFO"
    assert settings.database_url == "sqlite:///./data/verity.db"
    assert settings.trust_anchors_path == Path("data/trust-anchors.json")
    assert settings.registry_document_path == Path("data/registry-document.json")


def test_frontend_dist_path_is_optional_and_documented(monkeypatch: pytest.MonkeyPatch) -> None:
    # D-FE-2: ausente = só a API. O exemplo a documenta comentada (sem build, a subida falharia).
    monkeypatch.delenv("FRONTEND_DIST_PATH", raising=False)
    assert Settings(_env_file=ENV_EXAMPLE).frontend_dist_path is None
    assert "# FRONTEND_DIST_PATH=" in ENV_EXAMPLE.read_text(encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST_PATH", "../frontend/dist")
    assert Settings().frontend_dist_path == Path("../frontend/dist")


def test_settings_are_immutable() -> None:
    settings = Settings()
    with pytest.raises(ValidationError):
        settings.app_env = "test"  # type: ignore[misc]
