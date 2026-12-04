"""Checkpoint assinado da auditoria: exportação, verificação e o fluxo real com o Offline Signer.

O backend nunca recebe a chave de auditoria. O teste ponta a ponta usa o signer de verdade
(`signer/bin/verity-signer`, perfil AUDIT_CHECKPOINT) com chave efêmera; sem o ambiente do signer,
ele é ignorado.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from trust_core import (
    AUDIT_CHECKPOINT_PREFIX,
    REGISTRY_PREFIX,
    b64url_encode,
    key_id,
    signing_input,
)

from tests.support import BACKEND_DIR, FixedClock
from verity.shared.infrastructure.audit_checkpoints import (
    CheckpointProblem,
    build_request,
    verify_signed_checkpoint,
)
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import create_db_engine, session_factory
from verity.shared.kernel.audit import AuditEntry

REPO = BACKEND_DIR.parents[1]
SIGNER = REPO / "signer" / "bin" / "verity-signer"
SCRIPT = REPO / "scripts" / "audit-checkpoint.py"
PASSPHRASE = "synthetic-test-passphrase-2026"


@pytest.fixture
def database(tmp_path: Path) -> str:
    url = f"sqlite:///{tmp_path / 'audit.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    return url


def _entries(url: str, count: int = 3) -> list[AuditEntry]:
    sessions = session_factory(create_db_engine(url))
    with sessions.begin() as session:
        log = SqlAuditLog(session, FixedClock())
        for index in range(count):
            log.append(actor="system:test", action="TEST_ACTION", target=f"t-{index}",
                       context="sintético")
    with sessions() as session:
        return SqlAuditLog(session, FixedClock()).entries()


def _sign(payload: dict[str, object], private: Ed25519PrivateKey,
          prefix: str = AUDIT_CHECKPOINT_PREFIX) -> dict[str, object]:
    raw = private.public_key().public_bytes_raw()
    return {"payload": payload, "key_id": key_id(raw),
            "signature": b64url_encode(private.sign(signing_input(prefix, payload)))}


def _payload(entry: AuditEntry, kid: str) -> dict[str, object]:
    return {"schema_version": "1", "audit_log_id": "verity-demo", "sequence": entry.sequence,
            "entry_hash": entry.entry_hash, "exported_at": "2026-11-28T12:00:00Z",
            "key_id": kid, "previous_checkpoint_hash": ""}


def test_valid_checkpoint_matches_the_recorded_chain(database: str) -> None:
    entries = _entries(database)
    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes_raw()
    envelope = _sign(_payload(entries[-1], key_id(raw)), private)
    result = verify_signed_checkpoint(envelope, public_key=raw, audit_key_id=key_id(raw),
                                      audit_log_id="verity-demo", entries=entries)
    assert result.valid


def test_forged_tampered_or_misplaced_checkpoints_are_rejected(database: str) -> None:
    entries = _entries(database)
    private, other = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes_raw()
    kid = key_id(raw)

    def check(envelope: object) -> CheckpointProblem | None:
        return verify_signed_checkpoint(envelope, public_key=raw, audit_key_id=kid,
                                        audit_log_id="verity-demo", entries=entries).problem

    good = _payload(entries[-1], kid)
    tampered = _sign(good, private)
    tampered["payload"] = {**good, "sequence": 1}
    assert check(tampered) is CheckpointProblem.SIGNATURE_INVALID
    # Mesma chave, prefixo do registro: separação de domínio impede reaproveitar a assinatura.
    assert check(_sign(good, private, REGISTRY_PREFIX)) is CheckpointProblem.SIGNATURE_INVALID
    forged = _sign({**good, "key_id": key_id(other.public_key().public_bytes_raw())}, other)
    assert check(forged) is CheckpointProblem.WRONG_KEY
    assert check(_sign({**good, "entry_hash": "ab" * 32}, private)) is \
        CheckpointProblem.CHAIN_INVALID
    assert check(_sign({**good, "audit_log_id": "outra"}, private)) is \
        CheckpointProblem.OTHER_AUDIT_LOG
    assert check({"payload": good}) is CheckpointProblem.MALFORMED


def test_export_request_contains_only_identifiers_and_the_head_hash(database: str) -> None:
    entries = _entries(database)
    sessions = session_factory(create_db_engine(database))
    with sessions.begin() as session:
        checkpoint = SqlAuditLog(session, FixedClock()).record_checkpoint()
    assert checkpoint is not None
    request = build_request(checkpoint, audit_log_id="verity-demo",
                            exported_at="2026-11-28T12:00:00Z")
    assert request == {"schema_version": "1", "audit_log_id": "verity-demo",
                       "sequence": entries[-1].sequence, "entry_hash": entries[-1].entry_hash,
                       "exported_at": "2026-11-28T12:00:00Z"}


needs_signer = pytest.mark.skipif(not (REPO / "signer" / ".venv").exists(),
                                  reason="ambiente do Offline Signer ausente")


@needs_signer
def test_end_to_end_export_sign_with_the_offline_signer_and_verify(
        database: str, tmp_path: Path) -> None:
    _entries(database)
    # Diretório de troca autorizado do script (só caminhos dentro dele são aceitos).
    env = {**os.environ, "DATABASE_URL": database, "AUDIT_CHECKPOINT_DIR": str(tmp_path),
           "PYTHONPATH": f"{BACKEND_DIR / 'src'}:{REPO / 'packages' / 'trust-core' / 'src'}"}

    def backend(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                              text=True, env=env, cwd=BACKEND_DIR, check=False)

    def signer(*args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(SIGNER), *args], input=stdin, capture_output=True,
                              text=True, check=False)

    keys = tmp_path / "audit-keys"
    assert signer("keygen", "--private-key", str(keys / "audit.pem"), "--public-key",
                  str(keys / "audit.json"), "--passphrase-stdin",
                  stdin=PASSPHRASE + "\n").returncode == 0
    secret = tmp_path / "host" / "passphrase"
    secret.parent.mkdir()
    secret.write_text(PASSPHRASE + "\n")
    secret.chmod(0o600)

    exported = backend("export", "--output", str(tmp_path / "request.json"))
    assert exported.returncode == 0, exported.stderr
    signed = signer("checkpoint", "--request", str(tmp_path / "request.json"), "--key",
                    str(keys / "audit.pem"), "--registry-anchors",
                    str(REPO / "deploy" / "registry" / "anchors.json"), "--output",
                    str(tmp_path / "checkpoint.json"), "--unattended", "--passphrase-file",
                    str(secret))
    assert signed.returncode == 0, signed.stderr
    verified = backend("verify", "--input", str(tmp_path / "checkpoint.json"), "--public-key",
                       str(keys / "audit.json"))
    assert verified.returncode == 0, verified.stderr
    assert PASSPHRASE not in exported.stdout + signed.stdout + signed.stderr + verified.stdout

    data = json.loads((tmp_path / "checkpoint.json").read_text())
    data["payload"]["entry_hash"] = "cd" * 32
    (tmp_path / "forged.json").write_text(json.dumps(data))
    rejected = backend("verify", "--input", str(tmp_path / "forged.json"), "--public-key",
                       str(keys / "audit.json"))
    assert rejected.returncode == 1
