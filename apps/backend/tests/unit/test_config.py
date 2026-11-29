import pytest
from pydantic import ValidationError

from verity.shared.config import Settings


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


def test_settings_are_immutable() -> None:
    settings = Settings()
    with pytest.raises(ValidationError):
        settings.app_env = "test"  # type: ignore[misc]
