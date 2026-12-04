"""scripts/renew-registry.sh: procedimento de geração e renovação do registro da demonstração.

Só chaves efêmeras e diretórios temporários; nada é gravado no repositório.
"""

import json
import os
import shutil
import stat
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from trust_core import REGISTRY_PREFIX, document_hash, signing_input

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "renew-registry.sh"
SIGNER = REPO / "signer" / "bin" / "verity-signer"
TEMPLATE = REPO / "deploy" / "registry" / "registry-template.json"
PASSPHRASE = "synthetic-test-passphrase-2026"
BASH = shutil.which("bash") or "/bin/bash"


@pytest.fixture
def deploy(tmp_path: Path) -> Path:
    directory = tmp_path / "deploy"
    directory.mkdir()
    shutil.copy(TEMPLATE, directory / "registry-template.json")
    return directory


@pytest.fixture
def keys(tmp_path: Path) -> Path:
    return tmp_path / "keys"


def run(*args: str, deploy: Path, keys: Path,
        passphrase: str = PASSPHRASE) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [BASH, str(SCRIPT), *args, "--deploy-dir", str(deploy), "--key-dir", str(keys),
         "--passphrase-stdin"],
        input=passphrase + "\n", capture_output=True, text=True, cwd=REPO, env=dict(os.environ),
        check=False,
    )


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def verify(deploy: Path, keys: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SIGNER), "verify", "--input", str(deploy / "registry.json"),
         "--public-key", str(keys / "registry-public.json")],
        capture_output=True, text=True, check=False)


def test_init_creates_the_key_outside_the_deploy_dir_and_registry_one(
    deploy: Path, keys: Path,
) -> None:
    result = run("--init", deploy=deploy, keys=keys)
    assert result.returncode == 0, result.stderr + result.stdout
    private = keys / "registry-private.pem"
    assert "BEGIN ENCRYPTED PRIVATE KEY" in private.read_text()
    assert stat.S_IMODE(private.stat().st_mode) == 0o600
    assert stat.S_IMODE(keys.stat().st_mode) == 0o700
    registry = load(deploy / "registry.json")
    payload = registry["payload"]
    assert payload["sequence"] == 1 and payload["previous_document_hash"] == ""
    assert payload["registry_id"] == "verity-demo" and payload["trust_epoch"] == 1
    assert verify(deploy, keys).returncode == 0
    anchors = load(deploy / "anchors.json")
    assert [key["key_id"] for key in anchors["keys"]] == [registry["key_id"]]
    for file in deploy.iterdir():  # nenhuma chave privada no diretório de deploy
        assert "PRIVATE KEY" not in file.read_text()
    assert "PRIVATE KEY" not in result.stdout + result.stderr


def test_renewal_chains_to_the_previous_document_and_moves_the_sequence_forward(
    deploy: Path, keys: Path,
) -> None:
    assert run("--init", deploy=deploy, keys=keys).returncode == 0
    first = load(deploy / "registry.json")["payload"]
    result = run("--hours", "12", deploy=deploy, keys=keys)
    assert result.returncode == 0, result.stderr + result.stdout
    second = load(deploy / "registry.json")["payload"]
    assert second["sequence"] == 2
    assert second["previous_document_hash"] == document_hash(signing_input(REGISTRY_PREFIX, first))
    start = datetime.strptime(str(second["not_before"]), "%Y-%m-%dT%H:%M:%SZ")
    end = datetime.strptime(str(second["expires_at"]), "%Y-%m-%dT%H:%M:%SZ")
    assert (end - start).total_seconds() == 12 * 3600
    assert second["not_before"] != first["not_before"] or second["sequence"] > first["sequence"]
    assert verify(deploy, keys).returncode == 0
    # As entradas seguem o modelo e herdam a janela do registro; o revogado continua revogado.
    template = load(deploy / "registry-template.json")
    entries = second["entries"]
    assert [e["entry_id"] for e in entries] == [e["entry_id"] for e in template["entries"]]
    assert {e["status"] for e in entries if e["entry_id"] == "e-old"} == {"REVOKED"}
    assert all(e["expires_at"] == second["expires_at"] for e in entries)


def _unattended(deploy: Path, keys: Path, passfile: Path,
                *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [BASH, str(SCRIPT), "--unattended", "--passphrase-file", str(passfile),
         "--deploy-dir", str(deploy), "--key-dir", str(keys), *extra],
        capture_output=True, text=True, cwd=REPO, env=dict(os.environ), check=False,
        stdin=subprocess.DEVNULL)


def _passfile(tmp_path: Path) -> Path:
    path = tmp_path / "host-secret" / "passphrase"
    path.parent.mkdir()
    path.write_text(PASSPHRASE + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def test_unattended_renewal_keeps_the_content_and_needs_no_terminal(
    deploy: Path, keys: Path, tmp_path: Path,
) -> None:
    assert run("--init", deploy=deploy, keys=keys).returncode == 0
    first = load(deploy / "registry.json")["payload"]
    result = _unattended(deploy, keys, _passfile(tmp_path), "--hours", "6")
    assert result.returncode == 0, result.stderr + result.stdout
    second = load(deploy / "registry.json")["payload"]
    assert second["sequence"] == first["sequence"] + 1
    assert second["previous_document_hash"] == document_hash(signing_input(REGISTRY_PREFIX, first))
    window = ("not_before", "expires_at")
    assert [{k: v for k, v in e.items() if k not in window} for e in second["entries"]] == \
        [{k: v for k, v in e.items() if k not in window} for e in first["entries"]]
    assert verify(deploy, keys).returncode == 0
    log = (keys / "signatures.jsonl").read_text().splitlines()[-1]
    assert json.loads(log)["profile"] == "REGISTRY_RENEWAL"
    assert PASSPHRASE not in result.stdout + result.stderr + log


def test_unattended_mode_never_generates_keys_or_reads_the_template(
    deploy: Path, keys: Path, tmp_path: Path,
) -> None:
    passfile = _passfile(tmp_path)
    assert _unattended(deploy, keys, passfile).returncode != 0  # sem chave: nunca gera uma
    assert not (keys / "registry-private.pem").exists()
    assert _unattended(deploy, keys, passfile, "--init").returncode != 0
    assert not (deploy / "registry.json").exists()


def test_unattended_mode_refuses_a_passphrase_file_inside_the_repository(
    deploy: Path, keys: Path,
) -> None:
    result = _unattended(deploy, keys, REPO / "README.md")
    assert result.returncode != 0 and "repositório" in result.stderr


def test_a_second_init_never_overwrites_the_key_or_the_registry(deploy: Path, keys: Path) -> None:
    assert run("--init", deploy=deploy, keys=keys).returncode == 0
    key_before = (keys / "registry-private.pem").read_bytes()
    registry_before = (deploy / "registry.json").read_bytes()
    result = run("--init", deploy=deploy, keys=keys)
    assert result.returncode != 0 and "nunca é sobrescrita" in result.stderr
    assert (keys / "registry-private.pem").read_bytes() == key_before
    assert (deploy / "registry.json").read_bytes() == registry_before


def test_a_wrong_passphrase_changes_nothing(deploy: Path, keys: Path) -> None:
    assert run("--init", deploy=deploy, keys=keys).returncode == 0
    before = (deploy / "registry.json").read_bytes()
    result = run(deploy=deploy, keys=keys, passphrase="wrong-passphrase-0000")
    assert result.returncode != 0
    assert (deploy / "registry.json").read_bytes() == before
    assert not list(deploy.glob("registry.json.new"))


def test_renewal_with_a_key_that_is_not_in_the_anchors_is_refused(
    deploy: Path, keys: Path, tmp_path: Path,
) -> None:
    assert run("--init", deploy=deploy, keys=keys).returncode == 0
    other_deploy = tmp_path / "other-deploy"
    other_deploy.mkdir()
    shutil.copy(TEMPLATE, other_deploy / "registry-template.json")
    other_keys = tmp_path / "other-keys"
    assert run("--init", deploy=other_deploy, keys=other_keys).returncode == 0
    before = (deploy / "registry.json").read_bytes()
    result = run(deploy=deploy, keys=other_keys)  # outra chave contra as âncoras do primeiro
    assert result.returncode != 0 and "não consta das âncoras" in result.stderr
    assert (deploy / "registry.json").read_bytes() == before


def test_the_key_directory_can_never_be_inside_the_repository(deploy: Path) -> None:
    inside = REPO / "signer" / ".test-keys-must-not-exist"
    result = run("--init", deploy=deploy, keys=inside)
    assert result.returncode != 0 and "dentro do repositório" in result.stderr
    assert not inside.exists()  # a verificação vem antes de criar qualquer pasta


@pytest.mark.parametrize("hours", ["0", "25", "abc", "-3"])
def test_the_validity_is_limited_to_24_hours(deploy: Path, keys: Path, hours: str) -> None:
    result = run("--init", "--hours", hours, deploy=deploy, keys=keys)
    assert result.returncode != 0
    assert not (deploy / "registry.json").exists()


def test_status_reports_the_remaining_time_and_detects_expiry(deploy: Path, keys: Path) -> None:
    missing = run("--status", deploy=deploy, keys=keys)
    assert missing.returncode != 0 and "--init" in missing.stderr
    assert run("--init", deploy=deploy, keys=keys).returncode == 0
    valid = run("--status", deploy=deploy, keys=keys)
    assert valid.returncode == 0 and "VÁLIDO" in valid.stdout and "sequência 1" in valid.stdout
    registry = load(deploy / "registry.json")
    registry["payload"]["expires_at"] = datetime(2020, 1, 1, tzinfo=UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    (deploy / "registry.json").write_text(json.dumps(registry))
    expired = run("--status", deploy=deploy, keys=keys)
    assert expired.returncode == 2 and "EXPIRADO" in expired.stdout


def test_renewal_without_a_key_asks_for_init(deploy: Path, keys: Path) -> None:
    result = run(deploy=deploy, keys=keys)
    assert result.returncode != 0 and "--init" in result.stderr
