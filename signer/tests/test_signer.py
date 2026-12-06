import json
import stat
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from trust_core import REGISTRY_PREFIX, b64url_decode, document_hash, signing_input
from trust_core.ed25519 import verify

from tests.helpers import NOW, PASSPHRASE, Signer, payload, ts
from verity_signer.cli import EXIT_FILE, EXIT_INVALID, EXIT_OK, EXIT_USAGE
from verity_signer.keys import load_private, load_public


@pytest.fixture
def signer(tmp_path: Path) -> Signer:
    created = Signer(tmp_path)
    assert created.keygen().code == EXIT_OK
    return created


# --- chaves -----------------------------------------------------------------------------


def test_keygen_creates_encrypted_0600_private_key_and_anchor_public_key(signer: Signer) -> None:
    assert stat.S_IMODE(signer.private.stat().st_mode) == 0o600
    pem = signer.private.read_text()
    assert pem.startswith("-----BEGIN ENCRYPTED PRIVATE KEY-----")
    public = json.loads(signer.public.read_text())
    assert set(public) == {"key_id", "public_key"} and public["key_id"].startswith("ed25519:")
    assert load_public(signer.public).key_id == public["key_id"]
    assert load_private(signer.private, PASSPHRASE) is not None
    assert signer.prompts == ["Senha da chave privada: ", "Repita a senha: "]


def test_existing_keys_are_not_overwritten_without_explicit_flag(signer: Signer) -> None:
    before = signer.private.read_bytes()
    result = signer.keygen()
    assert result.code == EXIT_FILE and "--overwrite" in result.stderr
    assert signer.private.read_bytes() == before
    assert signer.keygen("--overwrite").code == EXIT_OK
    assert signer.private.read_bytes() != before


def test_wrong_passphrase_is_refused_with_generic_message(signer: Signer) -> None:
    source = signer.write("p.json", payload(signer.key_id()))
    wrong = signer.run("sign", "--input", str(source), "--key", str(signer.private),
                       "--output", str(signer.root / "x.json"), "--yes",
                       passphrase="wrong-passphrase-123")
    assert wrong.code == EXIT_FILE and "senha ou arquivo inválido" in wrong.stderr
    assert not (signer.root / "x.json").exists()


def test_short_passphrase_is_refused(tmp_path: Path) -> None:
    result = Signer(tmp_path).run("keygen", "--private-key", str(tmp_path / "k.pem"),
                                  "--public-key", str(tmp_path / "k.json"), passphrase="short")
    assert result.code == EXIT_FILE and "12 caracteres" in result.stderr
    assert not (tmp_path / "k.pem").exists()


def test_private_key_readable_by_others_is_refused(signer: Signer) -> None:
    signer.private.chmod(0o644)
    loose = signer.sign(payload(signer.key_id()))
    assert loose.code == EXIT_FILE and "chmod 600" in loose.stderr


def test_private_key_is_never_read_from_environment(signer: Signer,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERITY_SIGNER_PASSPHRASE", "env-passphrase-ignored")
    monkeypatch.setenv("ED25519_PRIVATE_KEY", "-----BEGIN PRIVATE KEY-----")
    result = signer.sign(payload(signer.key_id()))
    assert result.code == EXIT_OK  # usou a senha do prompt, não as variáveis
    assert len(signer.prompts) == 3


# --- assinatura e verificação ----------------------------------------------------------


def test_full_flow_keygen_sign_verify(signer: Signer) -> None:
    result = signer.sign(payload(signer.key_id()))
    assert result.code == EXIT_OK, result.stderr
    envelope = json.loads((signer.root / "signed.json").read_text())
    assert set(envelope) == {"payload", "signature", "key_id"}
    assert envelope["key_id"] == signer.key_id() == envelope["payload"]["key_id"]
    signed = signing_input(REGISTRY_PREFIX, envelope["payload"])
    assert f"document_hash={document_hash(signed)}" in result.stdout
    public = load_public(signer.public)
    assert verify(public.raw, signed, b64url_decode(envelope["signature"]))
    checked = signer.run("verify", "--input", str(signer.root / "signed.json"),
                         "--public-key", str(signer.public))
    assert checked.code == EXIT_OK and checked.stdout.startswith("VÁLIDO")


def _verify_mutated(signer: Signer, mutate: Any) -> int:
    assert signer.sign(payload(signer.key_id())).code == EXIT_OK
    envelope = json.loads((signer.root / "signed.json").read_text())
    mutate(envelope)
    path = signer.write("tampered.json", envelope)
    return signer.run("verify", "--input", str(path), "--public-key", str(signer.public)).code


def test_tampered_payload_is_rejected(signer: Signer) -> None:
    def change(envelope: dict[str, Any]) -> None:
        envelope["payload"]["entries"][0]["normalized_value"] = "https://evil.example"
    assert _verify_mutated(signer, change) == EXIT_INVALID


def test_invalid_signature_is_rejected(signer: Signer) -> None:
    def change(envelope: dict[str, Any]) -> None:
        raw = bytearray(b64url_decode(envelope["signature"]))
        raw[0] ^= 0x01
        from trust_core import b64url_encode
        envelope["signature"] = b64url_encode(bytes(raw))
    assert _verify_mutated(signer, change) == EXIT_INVALID


def test_other_public_key_is_rejected(signer: Signer) -> None:
    assert signer.sign(payload(signer.key_id())).code == EXIT_OK
    other = Signer(signer.root / "other")
    assert other.keygen().code == EXIT_OK
    result = signer.run("verify", "--input", str(signer.root / "signed.json"),
                        "--public-key", str(other.public))
    assert result.code == EXIT_INVALID and "key_id" in result.stderr


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "2"},
        {"sequence": 0},
        {"trust_epoch": 1.0},
        {"key_id": "ed25519:" + "0" * 32},
        {"expires_at": ts(NOW + timedelta(hours=24, seconds=1))},
        {"not_before": ts(NOW - timedelta(hours=2)), "issued_at": ts(NOW - timedelta(hours=2)),
         "expires_at": ts(NOW - timedelta(hours=1))},
        {"issued_at": ts(NOW + timedelta(minutes=5))},
        {"previous_document_hash": "ABC"},
        {"code_prefixes": ["gln"]},
        {"extra": "campo"},
        {"entries": [{"entry_id": "x", "channel_type": "FAX"}]},
    ],
    ids=["schema", "sequence", "float", "key_id", "validity", "expired", "issued_future",
         "prev_hash", "prefix", "extra_field", "bad_entry"],
)
def test_invalid_payload_is_not_signed(signer: Signer, change: dict[str, Any]) -> None:
    result = signer.sign({**payload(signer.key_id()), **change})
    assert result.code == EXIT_INVALID and "REJEITADO" in result.stderr
    assert not (signer.root / "signed.json").exists()


def test_inconsistent_entries_are_not_signed(signer: Signer) -> None:
    document = payload(signer.key_id())
    document["entries"].append({**document["entries"][0], "entry_id": "e-dup"})
    result = signer.sign(document)
    assert result.code == EXIT_INVALID and "ACTIVE" in result.stderr


# --- carteiras (D-2B-7): mesmas regras que o backend aplica em `trust/domain/schema.py` --------
_WALLET_VALUE = "0x" + "ab" * 20


def _with_wallet(signer: Signer, **fields: Any) -> dict[str, Any]:
    document = payload(signer.key_id())
    window = {k: document[k] for k in ("not_before", "expires_at")}
    wallet = {"entry_id": "w-1", "channel_type": "WALLET", "normalized_value": _WALLET_VALUE,
              "status": "ACTIVE", **window, "display_label": "Carteira sintética",
              "chain_id": 31337}
    wallet.update(fields)
    document["entries"].append({k: v for k, v in wallet.items() if v is not None})
    return document


def test_valid_wallet_entry_is_signed(signer: Signer) -> None:
    assert signer.sign(_with_wallet(signer)).code == EXIT_OK
    signed = json.loads((signer.root / "signed.json").read_text())
    wallet = signed["payload"]["entries"][-1]
    assert (wallet["normalized_value"], wallet["chain_id"]) == (_WALLET_VALUE, 31337)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"chain_id": None}, "chain_id ausente"),
        ({"chain_id": 0}, "chain_id inválido"),
        ({"chain_id": True}, "chain_id inválido"),
        ({"normalized_value": "0x" + "AB" * 20}, "minúsculos"),
        ({"normalized_value": "0xAbAbababababababababababababababababABab"}, "minúsculos"),
        ({"normalized_value": "0x1234"}, "minúsculos"),
        ({"normalized_value": "ab" * 20}, "minúsculos"),
        ({"normalized_value": "0x" + "zz" * 20}, "minúsculos"),
    ],
    ids=["missing_chain", "chain_zero", "chain_bool", "uppercase", "checksummed", "short",
         "no_prefix", "not_hex"],
)
def test_invalid_wallet_entry_is_not_signed(signer: Signer, fields: dict[str, Any],
                                            message: str) -> None:
    result = signer.sign(_with_wallet(signer, **fields))
    assert result.code == EXIT_INVALID and message in result.stderr
    assert not (signer.root / "signed.json").exists()


def test_same_wallet_may_be_active_on_two_networks_but_not_twice_on_one(signer: Signer) -> None:
    document = _with_wallet(signer)
    document["entries"].append({**document["entries"][-1], "entry_id": "w-2", "chain_id": 1})
    assert signer.sign(document).code == EXIT_OK
    document["entries"].append({**document["entries"][-1], "entry_id": "w-3"})
    result = signer.sign(document, "dup.json")
    assert result.code == EXIT_INVALID and "ACTIVE" in result.stderr


def test_duplicate_json_keys_are_rejected(signer: Signer) -> None:
    source = signer.root / "dup.json"
    source.write_text('{"schema_version": "1", "schema_version": "2"}', encoding="utf-8")
    result = signer.run("sign", "--input", str(source), "--key", str(signer.private),
                        "--output", str(signer.root / "o.json"), "--yes")
    assert result.code == EXIT_INVALID and "JSON inválido" in result.stderr


def test_chain_requires_and_checks_previous_document(signer: Signer) -> None:
    assert signer.sign(payload(signer.key_id())).code == EXIT_OK
    first = json.loads((signer.root / "signed.json").read_text())
    digest = document_hash(signing_input(REGISTRY_PREFIX, first["payload"]))
    second = payload(signer.key_id(), sequence=2, previous_hash=digest)
    assert signer.sign(second, "s2.json").code == EXIT_INVALID  # sem --previous
    previous = str(signer.root / "signed.json")
    ok = signer.sign(second, "s2.json", "--previous", previous)
    assert ok.code == EXIT_OK and "em relação ao anterior" in ok.stdout
    stale = signer.sign(payload(signer.key_id(), sequence=1, previous_hash=digest), "s3.json",
                        "--previous", previous)
    assert stale.code == EXIT_INVALID and "sequence" in stale.stderr
    wrong = signer.sign(payload(signer.key_id(), sequence=3, previous_hash="a" * 64), "s4.json",
                        "--previous", previous)
    assert wrong.code == EXIT_INVALID and "previous_document_hash" in wrong.stderr


def test_confirmation_is_required(signer: Signer) -> None:
    source = signer.write("p.json", payload(signer.key_id()))
    base = ("sign", "--input", str(source), "--key", str(signer.private), "--output")
    assert signer.run(*base, str(signer.root / "a.json"), stdin="nao\n").code == EXIT_INVALID
    assert not (signer.root / "a.json").exists()
    assert signer.run(*base, str(signer.root / "b.json"), stdin="ASSINAR\n").code == EXIT_OK
    assert signer.run(*base, str(signer.root / "c.json"), "--passphrase-stdin",
                      stdin=PASSPHRASE + "\n").code == EXIT_USAGE  # stdin sem --yes


def test_output_is_never_overwritten(signer: Signer) -> None:
    assert signer.sign(payload(signer.key_id())).code == EXIT_OK
    again = signer.sign(payload(signer.key_id()))
    assert again.code == EXIT_FILE


def test_signature_log_has_no_secrets(signer: Signer) -> None:
    log = signer.root / "signatures.jsonl"
    assert signer.sign(payload(signer.key_id()), "signed.json", "--log", str(log)).code == 0
    entry = json.loads(log.read_text().splitlines()[0])
    # Emenda de 2026-12-04 do ADR-0013: o registro também diz o perfil e se houve custodiante.
    assert set(entry) == {"signed_at", "registry_id", "trust_epoch", "sequence", "key_id",
                          "document_hash", "profile", "unattended"}
    assert (entry["profile"], entry["unattended"]) == ("REGISTRY_PUBLICATION", False)
    assert stat.S_IMODE(log.stat().st_mode) == 0o600


def test_private_key_and_passphrase_never_leave_the_process(signer: Signer) -> None:
    pem = signer.private.read_text()
    body = "".join(pem.splitlines()[1:-1])
    runs = [signer.sign(payload(signer.key_id())),
            signer.run("verify", "--input", str(signer.root / "signed.json"),
                       "--public-key", str(signer.public)),
            signer.keygen("--overwrite")]
    envelope_text = (signer.root / "signed.json").read_text()
    for text in [envelope_text, *(r.stdout + r.stderr for r in runs)]:
        assert "PRIVATE KEY" not in text
        assert body[:40] not in text
        assert PASSPHRASE not in text
