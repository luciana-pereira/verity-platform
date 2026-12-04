"""Perfis separados, renovação operacional e checkpoint de auditoria (ADR-0013, emenda
2026-12-04). Só chaves efêmeras e registros sintéticos."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from trust_core import (
    AUDIT_CHECKPOINT_PREFIX,
    REGISTRY_PREFIX,
    b64url_decode,
    document_hash,
    signing_input,
)
from trust_core.ed25519 import verify

from tests.helpers import NOW, PASSPHRASE, Signer, payload, ts
from verity_signer import cli
from verity_signer.checkpoint import checkpoint_valid
from verity_signer.profiles import (
    KEY_REVOCATION_PREFIX,
    KEY_TRANSITION_PREFIX,
    Profile,
    ProfileError,
    authorize,
)
from verity_signer.registry import signature_valid
from verity_signer.renewal import build_renewal, renewal_problems


@pytest.fixture
def signer(tmp_path: Path) -> Signer:
    root = tmp_path / "registry"
    root.mkdir()
    return Signer(root)


# ---------------------------------------------------------------- autorização por perfil


@pytest.mark.parametrize(("profile", "prefix"), [
    (Profile.REGISTRY_RENEWAL, AUDIT_CHECKPOINT_PREFIX),
    (Profile.REGISTRY_RENEWAL, KEY_TRANSITION_PREFIX),
    (Profile.REGISTRY_RENEWAL, KEY_REVOCATION_PREFIX),
    (Profile.REGISTRY_PUBLICATION, AUDIT_CHECKPOINT_PREFIX),
    (Profile.REGISTRY_PUBLICATION, KEY_REVOCATION_PREFIX),
    (Profile.AUDIT_CHECKPOINT, REGISTRY_PREFIX),
    (Profile.AUDIT_CHECKPOINT, KEY_TRANSITION_PREFIX),
    (Profile.ROOT_CUSTODY, REGISTRY_PREFIX),
    (Profile.REGISTRY_RENEWAL, "VERITY-ANYTHING-v1"),
])
def test_each_profile_only_signs_its_own_prefixes(profile: Profile, prefix: str) -> None:
    for unattended in (False, True):
        with pytest.raises(ProfileError):
            authorize(profile, prefix, unattended=unattended)


def test_operational_credential_cannot_sign_publication_or_root_custody() -> None:
    authorize(Profile.REGISTRY_RENEWAL, REGISTRY_PREFIX, unattended=True)
    authorize(Profile.AUDIT_CHECKPOINT, AUDIT_CHECKPOINT_PREFIX, unattended=True)
    with pytest.raises(ProfileError, match="cerimônia"):
        authorize(Profile.REGISTRY_PUBLICATION, REGISTRY_PREFIX, unattended=True)
    for prefix in (KEY_TRANSITION_PREFIX, KEY_REVOCATION_PREFIX):
        with pytest.raises(ProfileError):
            authorize(Profile.ROOT_CUSTODY, prefix, unattended=True)


def test_root_custody_is_never_executed_by_the_signer_even_with_a_custodian() -> None:
    # Transição, rotação e revogação seguem a aprovação dupla do ADR-0014, fora deste signer.
    for prefix in (KEY_TRANSITION_PREFIX, KEY_REVOCATION_PREFIX):
        with pytest.raises(ProfileError, match="ADR-0014"):
            authorize(Profile.ROOT_CUSTODY, prefix, unattended=False)


def test_profile_is_checked_before_the_key_is_touched(signer: Signer,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise ProfileError("bloqueado no teste")

    def must_not_load(*args: object, **kwargs: object) -> None:
        raise AssertionError("a chave foi carregada antes da autorização")

    monkeypatch.setattr(cli, "authorize", refuse)
    monkeypatch.setattr(cli, "load_private", must_not_load)
    current = signer.write("current.json", {})
    result = signer.run("renew", "--current", str(current), "--anchors", str(current),
                        "--key", "x.pem", "--output", str(signer.root / "o.json"), "--yes")
    assert result.code == cli.EXIT_INVALID and "RECUSADO" in result.stderr


# ---------------------------------------------------------------- renovação operacional


def _anchors(signer: Signer, status: str = "ACTIVE") -> Path:
    public = json.loads(signer.public.read_text())
    return signer.write("anchors.json", {"registry_id": "verity-demo", "trust_epoch": 1,
                                         "keys": [{**public, "status": status}]})


def _passfile(signer: Signer, mode: int = 0o600, content: str = PASSPHRASE) -> Path:
    path = signer.root / "secret" / "passphrase"
    path.parent.mkdir(exist_ok=True)
    path.write_text(content + "\n", encoding="utf-8")
    path.chmod(mode)
    return path


def _first_registry(signer: Signer) -> Path:
    assert signer.keygen().code == 0
    assert signer.sign(payload(signer.key_id()), "current.json").code == 0
    return signer.root / "current.json"


def _renew(signer: Signer, current: Path, *extra: str, anchors: Path | None = None,
           output: str = "renewed.json") -> Any:
    return signer.run("renew", "--current", str(current), "--anchors",
                      str(anchors or _anchors(signer)), "--key", str(signer.private),
                      "--output", str(signer.root / output), *extra)


def test_unattended_renewal_signs_only_validity_and_sequence(signer: Signer) -> None:
    current = _first_registry(signer)
    log = signer.root / "signatures.jsonl"
    result = _renew(signer, current, "--unattended", "--passphrase-file",
                    str(_passfile(signer)), "--hours", "12", "--log", str(log))
    assert result.code == 0, result.stderr
    old = json.loads(current.read_text())
    new = json.loads((signer.root / "renewed.json").read_text())
    pub = json.loads(signer.public.read_text())
    raw = b64url_decode(pub["public_key"])
    # Assinatura conferida com a chave pública (e não só "assinado").
    assert verify(raw, signing_input(REGISTRY_PREFIX, new["payload"]),
                  b64url_decode(new["signature"]))
    assert new["payload"]["sequence"] == old["payload"]["sequence"] + 1
    assert new["payload"]["previous_document_hash"] == document_hash(
        signing_input(REGISTRY_PREFIX, old["payload"]))
    def strip(entry: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in entry.items() if k not in ("not_before", "expires_at")}

    assert [strip(e) for e in new["payload"]["entries"]] == \
        [strip(e) for e in old["payload"]["entries"]]
    start = datetime.strptime(new["payload"]["not_before"], "%Y-%m-%dT%H:%M:%SZ")
    end = datetime.strptime(new["payload"]["expires_at"], "%Y-%m-%dT%H:%M:%SZ")
    assert end - start == timedelta(hours=12)
    record = json.loads(log.read_text().splitlines()[-1])
    assert record["profile"] == "REGISTRY_RENEWAL" and record["unattended"] is True
    assert PASSPHRASE not in log.read_text() and "PRIVATE" not in log.read_text()
    assert PASSPHRASE not in result.stdout + result.stderr


@pytest.mark.parametrize("problem", ["mode", "symlink", "missing"])
def test_passphrase_file_must_be_a_private_regular_file(signer: Signer, problem: str) -> None:
    current = _first_registry(signer)
    secret = _passfile(signer, mode=0o644 if problem == "mode" else 0o600)
    if problem == "symlink":
        link = signer.root / "link"
        os.symlink(secret, link)
        secret = link
    if problem == "missing":
        secret = signer.root / "nope"
    result = _renew(signer, current, "--unattended", "--passphrase-file", str(secret))
    assert result.code == cli.EXIT_FILE
    assert not (signer.root / "renewed.json").exists()


@pytest.mark.parametrize("args", [["--unattended"], ["--passphrase-file", "x"]])
def test_unattended_mode_requires_exactly_the_passphrase_file(signer: Signer,
                                                              args: list[str]) -> None:
    current = _first_registry(signer)
    assert _renew(signer, current, *args).code == cli.EXIT_USAGE


@pytest.mark.parametrize("status", ["REVOKED", "RETIRED"])
def test_renewal_requires_an_active_anchor_key(signer: Signer, status: str) -> None:
    current = _first_registry(signer)
    result = _renew(signer, current, "--unattended", "--passphrase-file", str(_passfile(signer)),
                    anchors=_anchors(signer, status))
    assert result.code == cli.EXIT_INVALID and "ACTIVE" in result.stderr


def test_renewal_with_a_key_outside_the_anchors_is_rotation_and_is_refused(
        signer: Signer, tmp_path: Path) -> None:
    current = _first_registry(signer)
    other = Signer(tmp_path / "other")
    other.root.mkdir()
    assert other.keygen().code == 0
    result = signer.run("renew", "--current", str(current), "--anchors", str(_anchors(signer)),
                        "--key", str(other.private), "--output", str(signer.root / "r.json"),
                        "--unattended", "--passphrase-file", str(_passfile(signer)))
    assert result.code == cli.EXIT_INVALID and "rotação" in result.stderr


def test_tampered_current_document_is_not_renewed(signer: Signer) -> None:
    current = _first_registry(signer)
    data = json.loads(current.read_text())
    data["payload"]["entries"][0]["display_label"] = "Alterado"
    current.write_text(json.dumps(data))
    result = _renew(signer, current, "--unattended", "--passphrase-file", str(_passfile(signer)))
    assert result.code == cli.EXIT_INVALID and "assinatura" in result.stderr


@pytest.mark.parametrize("hours", ["0", "25"])
def test_renewal_validity_is_limited_to_24_hours(signer: Signer, hours: str) -> None:
    current = _first_registry(signer)
    result = _renew(signer, current, "--unattended", "--passphrase-file", str(_passfile(signer)),
                    "--hours", hours)
    assert result.code == cli.EXIT_INVALID


def _raw(signer: Signer) -> bytes:
    return b64url_decode(json.loads(signer.public.read_text())["public_key"])


@pytest.mark.parametrize("change", [
    lambda p: p["entries"].append({**p["entries"][0], "entry_id": "e-novo"}),
    lambda p: p["entries"][0].update(normalized_value="https://outro.example"),
    lambda p: p.update(code_prefixes=["GLN", "XYZ"]),
    lambda p: p.update(sequence=p["sequence"] + 1),
])
def test_content_changes_are_publication_not_renewal(signer: Signer, change: Any) -> None:
    current_path = _first_registry(signer)
    current = json.loads(current_path.read_text())
    renewed = build_renewal(current, datetime.now(UTC), 24)
    change(renewed)
    problems = renewal_problems(renewed, current, json.loads(_anchors(signer).read_text()),
                                key_id=signer.key_id(), public_key=_raw(signer),
                                now=datetime.now(UTC))
    assert problems


def test_interactive_publication_is_unchanged_and_still_needs_confirmation(
        signer: Signer) -> None:
    signer.keygen()
    source = signer.write("p.json", payload(signer.key_id()))
    result = signer.run("sign", "--input", str(source), "--key", str(signer.private),
                        "--output", str(signer.root / "s.json"), stdin="não\n")
    assert result.code == cli.EXIT_INVALID and "cancelada" in result.stderr


# ---------------------------------------------------------------- checkpoint de auditoria


def _audit(tmp_path: Path) -> Signer:
    audit = Signer(tmp_path / "audit")
    audit.root.mkdir()
    assert audit.run("keygen", "--private-key", str(audit.root / "keys" / "audit.pem"),
                     "--public-key", str(audit.root / "keys" / "audit.json"),
                     "--passphrase-stdin", stdin=f"{PASSPHRASE}\n").code == 0
    return audit


def _request(signer: Signer, sequence: int = 7, **overrides: Any) -> Path:
    data = {"schema_version": "1", "audit_log_id": "verity-demo", "sequence": sequence,
            "entry_hash": "ab" * 32, "exported_at": ts(NOW), **overrides}
    return signer.write(f"request-{sequence}.json", data)


def _checkpoint(audit: Signer, registry_anchors: Path, request: Path, output: str,
                *extra: str, key: Path | None = None) -> Any:
    return audit.run("checkpoint", "--request", str(request), "--key",
                     str(key or audit.root / "keys" / "audit.pem"), "--registry-anchors",
                     str(registry_anchors), "--output", str(audit.root / output),
                     "--unattended", "--passphrase-file", str(_passfile(audit)), *extra)


def test_checkpoint_is_signed_with_the_audit_key_and_chained(signer: Signer,
                                                             tmp_path: Path) -> None:
    _first_registry(signer)
    anchors = _anchors(signer)
    audit = _audit(tmp_path)
    first = _checkpoint(audit, anchors, _request(audit, 7), "cp-7.json")
    assert first.code == 0, first.stderr
    second = _checkpoint(audit, anchors, _request(audit, 9), "cp-9.json", "--previous",
                         str(audit.root / "cp-7.json"))
    assert second.code == 0, second.stderr
    cp7 = json.loads((audit.root / "cp-7.json").read_text())
    cp9 = json.loads((audit.root / "cp-9.json").read_text())
    raw = b64url_decode(json.loads((audit.root / "keys" / "audit.json").read_text())
                        ["public_key"])
    assert checkpoint_valid(cp9, raw)
    assert cp9["payload"]["previous_checkpoint_hash"] == document_hash(
        signing_input(AUDIT_CHECKPOINT_PREFIX, cp7["payload"]))
    # Separação de domínio: um checkpoint nunca passa como registro, e vice-versa.
    assert not signature_valid(cp9, raw)
    verified = audit.run("verify-checkpoint", "--input", str(audit.root / "cp-9.json"),
                         "--public-key", str(audit.root / "keys" / "audit.json"))
    assert verified.code == 0


def test_registry_key_cannot_sign_checkpoints(signer: Signer, tmp_path: Path) -> None:
    _first_registry(signer)
    audit = _audit(tmp_path)
    result = _checkpoint(audit, _anchors(signer), _request(audit), "cp.json",
                         key=signer.private)
    assert result.code == cli.EXIT_INVALID and "SoD-05" in result.stderr


@pytest.mark.parametrize("change", [
    {"sequence": 0}, {"entry_hash": "AB" * 32}, {"entry_hash": "ab"},
    {"exported_at": ts(NOW - timedelta(hours=25))}, {"exported_at": ts(NOW + timedelta(hours=1))},
    {"extra": "x"}, {"schema_version": "2"},
])
def test_invalid_checkpoint_requests_are_refused(signer: Signer, tmp_path: Path,
                                                 change: dict[str, Any]) -> None:
    _first_registry(signer)
    audit = _audit(tmp_path)
    result = _checkpoint(audit, _anchors(signer), _request(audit, **change), "cp.json")
    assert result.code == cli.EXIT_INVALID
    assert not (audit.root / "cp.json").exists()


def test_checkpoint_sequence_must_move_forward(signer: Signer, tmp_path: Path) -> None:
    _first_registry(signer)
    anchors = _anchors(signer)
    audit = _audit(tmp_path)
    assert _checkpoint(audit, anchors, _request(audit, 9), "cp-9.json").code == 0
    again = _checkpoint(audit, anchors, _request(audit, 9), "cp-9b.json", "--previous",
                        str(audit.root / "cp-9.json"))
    assert again.code == cli.EXIT_INVALID


def test_tampered_checkpoint_does_not_verify(signer: Signer, tmp_path: Path) -> None:
    _first_registry(signer)
    audit = _audit(tmp_path)
    assert _checkpoint(audit, _anchors(signer), _request(audit), "cp.json").code == 0
    path = audit.root / "cp.json"
    data = json.loads(path.read_text())
    data["payload"]["entry_hash"] = "cd" * 32
    path.write_text(json.dumps(data))
    result = audit.run("verify-checkpoint", "--input", str(path), "--public-key",
                       str(audit.root / "keys" / "audit.json"))
    assert result.code == cli.EXIT_INVALID
