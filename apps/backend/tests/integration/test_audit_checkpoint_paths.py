"""Caminhos aceitos por `scripts/audit-checkpoint.py`: só dentro do diretório de troca.

Cobre a política (`confined_path`, `exchange_dir`) e o script de ponta a ponta: caminho válido,
`..`, absoluto fora do diretório, link simbólico, extensão inesperada e tentativa de sobrescrita.
A validação acontece antes de abrir o banco, então um banco inacessível não muda o resultado.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from alembic import command
from alembic.config import Config

from tests.support import BACKEND_DIR, FixedClock
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import create_db_engine, session_factory

REPO = BACKEND_DIR.parents[1]
SCRIPT = REPO / "scripts" / "audit-checkpoint.py"
UNREACHABLE = "postgresql://verity:secret-pw@127.0.0.1:1/verity"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("audit_checkpoint_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load()


@pytest.fixture
def area(tmp_path: Path) -> Path:
    base = tmp_path / "exchange"
    base.mkdir()
    return base


def _run(base: Path, *args: str, database: str = UNREACHABLE,
         cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DATABASE_URL": database, "AUDIT_CHECKPOINT_DIR": str(base),
           "PYTHONPATH": f"{BACKEND_DIR / 'src'}:{REPO / 'packages' / 'trust-core' / 'src'}"}
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                          env=env, cwd=cwd or BACKEND_DIR, check=False, timeout=60)


# ------------------------------------------------------------------- política

def test_relative_and_absolute_paths_inside_the_directory_are_accepted(area: Path) -> None:
    (area / "sub").mkdir()
    (area / "in.json").write_text("{}")
    assert script.confined_path(area, "out.json", existing=False) == area / "out.json"
    assert script.confined_path(area, "sub/out.json", existing=False) == area / "sub" / "out.json"
    assert script.confined_path(area, str(area / "in.json"), existing=True) == area / "in.json"


@pytest.mark.parametrize("raw", [
    "../escape.json", "sub/../../escape.json", "/etc/escape.json", "/var/escape.json",
])
def test_traversal_and_absolute_paths_outside_are_rejected(area: Path, raw: str) -> None:
    (area / "sub").mkdir()
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, raw, existing=False)


@pytest.mark.parametrize("raw", ["out.txt", "out", "out.json.bak", ".bashrc", "", "a\x00.json"])
def test_unexpected_names_are_rejected(area: Path, raw: str) -> None:
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, raw, existing=False)


def test_symlinks_are_rejected_even_when_they_point_inside(area: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    (area / "inside.json").write_text("{}")
    (area / "to-outside.json").symlink_to(outside)
    (area / "to-inside.json").symlink_to(area / "inside.json")
    (area / "dangling.json").symlink_to(tmp_path / "missing.json")
    for name in ("to-outside.json", "to-inside.json"):
        with pytest.raises(script.PathPolicyError):
            script.confined_path(area, name, existing=True)
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, "dangling.json", existing=False)


def test_a_symlinked_directory_cannot_be_used_to_escape(area: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "key.json").write_text("{}")
    (area / "link").symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, "link/key.json", existing=True)
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, "link/new.json", existing=False)


def test_existing_outputs_and_missing_inputs_are_rejected(area: Path) -> None:
    (area / "taken.json").write_text("{}")
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, "taken.json", existing=False)
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, "missing.json", existing=True)
    with pytest.raises(script.PathPolicyError):
        script.confined_path(area, "nodir/out.json", existing=False)


def test_the_exchange_directory_must_exist(tmp_path: Path) -> None:
    assert script.exchange_dir({"AUDIT_CHECKPOINT_DIR": str(tmp_path)}) == tmp_path.resolve()
    with pytest.raises(script.PathPolicyError):
        script.exchange_dir({"AUDIT_CHECKPOINT_DIR": str(tmp_path / "missing")})
    (tmp_path / "file").write_text("x")
    with pytest.raises(script.PathPolicyError):
        script.exchange_dir({"AUDIT_CHECKPOINT_DIR": str(tmp_path / "file")})


def test_oversized_inputs_are_refused(area: Path) -> None:
    big = area / "big.json"
    big.write_bytes(b" " * (script.MAX_INPUT_BYTES + 1))
    with pytest.raises(script.PathPolicyError):
        script._read_confined(big)


# ------------------------------------------------------------------- script de ponta a ponta

@pytest.fixture
def database(tmp_path: Path) -> str:
    url = f"sqlite:///{tmp_path / 'audit.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    sessions = session_factory(create_db_engine(url))
    with sessions.begin() as session:
        SqlAuditLog(session, FixedClock()).append(actor="system:test", action="TEST_ACTION",
                                                  target="t-1", context="sintético")
    return url


def test_export_to_a_relative_path_inside_the_directory_works(area: Path, database: str) -> None:
    result = _run(area, "export", "--output", "request.json", database=database)
    assert result.returncode == 0, result.stderr
    assert (area / "request.json").exists()
    assert oct((area / "request.json").stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("absolute", [False, True])
def test_export_outside_the_directory_is_refused_before_the_database(
        area: Path, tmp_path: Path, absolute: bool) -> None:
    escape = tmp_path / "escape.json"  # irmão do diretório de troca, fora dele
    target = str(escape) if absolute else "../escape.json"
    result = _run(area, "export", "--output", target)
    assert result.returncode == 2
    assert "AUDIT_CHECKPOINT_DIR" in result.stderr
    assert not escape.exists()


def test_export_never_overwrites_an_existing_or_symlinked_file(
        area: Path, tmp_path: Path, database: str) -> None:
    sensitive = tmp_path / "sensitive.json"
    sensitive.write_text('{"keep": true}')
    (area / "existing.json").write_text('{"keep": true}')
    (area / "link.json").symlink_to(sensitive)
    for name in ("existing.json", "link.json"):
        result = _run(area, "export", "--output", name, database=database)
        assert result.returncode == 2, name
    assert sensitive.read_text() == '{"keep": true}'
    assert (area / "existing.json").read_text() == '{"keep": true}'


@pytest.mark.parametrize(("flag", "value"), [
    ("--input", "../checkpoint.json"), ("--input", "/etc/passwd"),
    ("--public-key", "../audit.json"), ("--public-key", "link.json"),
])
def test_verify_refuses_paths_outside_the_directory(
        area: Path, tmp_path: Path, flag: str, value: str) -> None:
    (tmp_path / "checkpoint.json").write_text("{}")
    (tmp_path / "audit.json").write_text("{}")
    (area / "checkpoint.json").write_text("{}")
    (area / "audit.json").write_text("{}")
    (area / "link.json").symlink_to(tmp_path / "audit.json")
    args = {"--input": "checkpoint.json", "--public-key": "audit.json", flag: value}
    result = _run(area, "verify", *[part for item in args.items() for part in item])
    assert result.returncode == 2
    assert "ERRO" in result.stderr
