"""Reconhecimento de contrapartes de ponta a ponta: registro assinado de Trust → ACL → RuleSet
1.1.0 → API e contexto da Lina (design §7; Q-TX-5; AC-TX-09).

Inclui o fluxo com o Offline Signer de verdade (`signer/bin/verity-signer`, chave efêmera):
sem o ambiente do signer, esse teste é ignorado."""

import json
import logging
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import BACKEND_DIR, FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, entry, ts, write_json
from tests.unit.transaction_intelligence.support import (
    OTHER,
    SENDER,
    TOKEN,
    approve,
    set_approval_for_all,
    transfer,
)
from verity.lina_chat.domain.analysis_context import project
from verity.main import create_app
from verity.shared.config import Settings

ANALYSES = "/api/v1/transactions/analyses"
SIGNER = DocumentSigner()
# Contas padrão do Anvil (sintéticas).
KNOWN = OTHER
REVOKED = "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC"
UNKNOWN = "0x90F79bf6EB2c4f870365E785982E1f101E93b906"
LABEL = "Tesouraria sintética GLINA"
NETWORKS = (31337, 1, 137, 56, 42161, 8453)


def wallet(entry_id: str, address: str, chain_id: int, status: str = "ACTIVE",
           label: str = LABEL) -> dict[str, Any]:
    return {**entry(entry_id, "WALLET", address.lower(), status=status, label=label),
            "chain_id": chain_id}


def wallets(chain_id: int) -> list[dict[str, Any]]:
    return [wallet(f"w-known-{chain_id}", KNOWN, chain_id),
            wallet(f"w-revoked-{chain_id}", REVOKED, chain_id, "REVOKED", "Antiga")]


class Env:
    def __init__(self, tmp_path: Path, database_url: str, *, publish: bool = True) -> None:
        self.clock = FixedClock(NOW)
        self.document_path = tmp_path / "registry.json"
        if publish:
            entries = [*SIGNER.payload()["entries"]]
            for chain_id in NETWORKS:
                entries += wallets(chain_id)
            write_json(self.document_path, SIGNER.sign(SIGNER.payload(entries=entries)))
        settings = Settings(app_env="test", database_url=database_url,
                            trust_anchors_path=write_json(tmp_path / "anchors.json",
                                                          anchors(SIGNER)),
                            registry_document_path=self.document_path)
        self.client = TestClient(create_app(settings, self.clock))

    def analyze(self, data: str, chain_id: int = 1, **extra: Any) -> dict[str, Any]:
        body = {"chain_id": chain_id, "from": SENDER, "to": TOKEN, "value": "0", "data": data,
                **extra}
        response = self.client.post(ANALYSES, json=body)
        assert response.status_code == 200
        result: dict[str, Any] = response.json()
        assert result["result"] == "ANALYZED"
        return result


@pytest.fixture
def db(database_url: str, engine: Engine) -> str:
    return database_url  # `engine` aplica as migrations


@pytest.fixture
def env(tmp_path: Path, db: str) -> Env:
    return Env(tmp_path, db)


def finding(result: dict[str, Any], rule_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(f for f in result["findings"] if f["rule_id"] == rule_id)
    return found


def outcomes(result: dict[str, Any]) -> tuple[str, str, str]:
    return (finding(result, "R-TX-005")["outcome"], finding(result, "R-TX-006")["outcome"],
            finding(result, "R-TX-007")["outcome"])


def test_known_wallet_shows_the_signed_label(env: Env) -> None:
    result = env.analyze(transfer(KNOWN, 10))
    assert result["ruleset_version"] == "1.1.0"
    assert outcomes(result) == ("NOT_TRIGGERED", "NOT_TRIGGERED", "NOT_TRIGGERED")
    assert result["counterparties"] == [{
        "role": "to", "address": KNOWN, "recognition": "KNOWN", "label": LABEL,
        "registry_version": {"trust_epoch": 1, "sequence": 1}}]
    assert "WALLET_RECOGNITION_NOT_AVAILABLE" not in result["limitations"]


def test_unknown_wallet_is_caution_without_label(env: Env) -> None:
    result = env.analyze(approve(UNKNOWN, 5))
    assert outcomes(result) == ("TRIGGERED", "NOT_TRIGGERED", "NOT_TRIGGERED")
    assert finding(result, "R-TX-005")["level"] == "CAUTION"
    [counterparty] = result["counterparties"]
    assert (counterparty["role"], counterparty["recognition"], counterparty["label"]) == \
        ("spender", "UNKNOWN", None)
    assert "FRAUD" not in json.dumps(result) and "SCAM" not in json.dumps(result)


def test_revoked_wallet_is_high_without_label(env: Env) -> None:
    result = env.analyze(set_approval_for_all(REVOKED, True))
    assert outcomes(result) == ("NOT_TRIGGERED", "TRIGGERED", "NOT_TRIGGERED")
    assert result["counterparties"][0]["recognition"] == "REVOKED"
    assert result["counterparties"][0]["label"] is None
    assert result["summary"]["highest_level"] == "HIGH"


def test_wallet_on_another_network_is_unknown(tmp_path: Path, db: str) -> None:
    other = Env(tmp_path, db, publish=False)
    entries = [*SIGNER.payload()["entries"], *wallets(137)]
    write_json(other.document_path, SIGNER.sign(SIGNER.payload(entries=entries)))
    assert other.analyze(transfer(KNOWN, 1), chain_id=137)["counterparties"][0]["recognition"] \
        == "KNOWN"
    assert other.analyze(transfer(KNOWN, 1), chain_id=1)["counterparties"][0]["recognition"] \
        == "UNKNOWN"


def test_expired_registry_makes_recognition_unavailable(env: Env) -> None:
    env.clock.advance(24 * 3600)
    result = env.analyze(transfer(KNOWN, 1))
    assert outcomes(result) == ("NOT_EVALUATED", "NOT_EVALUATED", "TRIGGERED")
    assert result["counterparties"][0] == {
        "role": "to", "address": KNOWN, "recognition": "UNAVAILABLE", "label": None,
        "registry_version": None}
    assert "WALLET_RECOGNITION_NOT_AVAILABLE" in result["limitations"]
    assert result["summary"]["undetermined"] is True


def test_trust_unavailable_keeps_the_static_analysis(tmp_path: Path, db: str) -> None:
    missing = Env(tmp_path, db, publish=False)  # documento do registro ausente
    result = missing.analyze(transfer(KNOWN, 1))
    assert result["call"]["function_id"] == "F-01" and result["movements"]
    assert outcomes(result) == ("NOT_EVALUATED", "NOT_EVALUATED", "TRIGGERED")
    assert result["counterparties"][0]["recognition"] == "UNAVAILABLE"
    assert "WALLET_RECOGNITION_NOT_AVAILABLE" in result["limitations"]


@pytest.mark.parametrize("chain_id", NETWORKS)
def test_recognition_on_every_accepted_network(env: Env, chain_id: int) -> None:
    known = env.analyze(transfer(KNOWN, 1), chain_id=chain_id)
    assert known["network"]["chain_id"] == chain_id and known["mode"] == "STATIC"
    assert known["counterparties"][0]["recognition"] == "KNOWN"
    revoked = env.analyze(approve(REVOKED, 1), chain_id=chain_id)
    assert outcomes(revoked) == ("NOT_TRIGGERED", "TRIGGERED", "NOT_TRIGGERED")
    unknown = env.analyze(approve(UNKNOWN, 1), chain_id=chain_id)
    assert outcomes(unknown) == ("TRIGGERED", "NOT_TRIGGERED", "NOT_TRIGGERED")


def test_addresses_and_labels_never_reach_logs_or_the_lina_context(
        env: Env, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    results = [env.analyze(transfer(KNOWN, 1)), env.analyze(approve(UNKNOWN, 1)),
               env.analyze(set_approval_for_all(REVOKED, True))]
    env.clock.advance(24 * 3600)
    results.append(env.analyze(transfer(KNOWN, 1)))
    hexes = [a[2:].lower() for a in (KNOWN, UNKNOWN, REVOKED)]
    logs = " ".join(str(vars(r)) for r in caplog.records).lower()  # mensagem e campos extras
    assert not any(h in logs for h in hexes)
    for result in results:
        context = json.dumps(project("TRANSACTION_ANALYSIS", result), ensure_ascii=False)
        assert not any(h in context.lower() for h in hexes)
        assert LABEL not in context
        assert json.loads(context)["facts"]["counterparties"] == [
            {"role": c["role"], "recognition": c["recognition"]}
            for c in result["counterparties"]]


# ------------------------------------------------ Offline Signer → backend (registro real)

REPO = BACKEND_DIR.parents[1]
OFFLINE_SIGNER = REPO / "signer" / "bin" / "verity-signer"
PASSPHRASE = "synthetic-test-passphrase-2026"


@pytest.mark.skipif(not (REPO / "signer" / ".venv").exists(),
                    reason="ambiente do Offline Signer ausente")
def test_registry_signed_by_the_offline_signer_is_recognized(tmp_path: Path, db: str) -> None:
    def signer(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(OFFLINE_SIGNER), *args], input=PASSPHRASE + "\n",
                              capture_output=True, text=True, check=False)

    keys = tmp_path / "keys"
    created = signer("keygen", "--private-key", str(keys / "registry.pem"), "--public-key",
                     str(keys / "registry.json"), "--passphrase-stdin")
    assert created.returncode == 0, created.stderr
    public = json.loads((keys / "registry.json").read_text())
    # O signer confere o horário real; o backend usa o mesmo instante.
    now = datetime.now(UTC).replace(microsecond=0)
    window = {"not_before": ts(now), "expires_at": ts(now + timedelta(hours=12))}
    payload = {
        "schema_version": "1", "registry_id": "verity-demo", "trust_epoch": 1, "sequence": 1,
        "issued_at": ts(now), **window, "key_id": public["key_id"],
        "previous_document_hash": "", "code_prefixes": [],
        "entries": [
            {"entry_id": "w-1", "channel_type": "WALLET", "normalized_value": KNOWN.lower(),
             "status": "ACTIVE", **window, "display_label": LABEL, "chain_id": 1},
            {"entry_id": "w-2", "channel_type": "WALLET", "normalized_value": REVOKED.lower(),
             "status": "REVOKED", **window, "display_label": "Antiga", "chain_id": 1},
        ],
    }
    write_json(tmp_path / "payload.json", payload)
    signed = signer("sign", "--input", str(tmp_path / "payload.json"), "--key",
                    str(keys / "registry.pem"), "--output", str(tmp_path / "signed.json"),
                    "--passphrase-stdin", "--yes")
    assert signed.returncode == 0, signed.stderr
    # O signer recusa o endereço com checksum: o registro só leva minúsculas (D-2B-7).
    write_json(tmp_path / "bad.json", {**payload, "entries": [
        {**payload["entries"][0], "normalized_value": KNOWN}]})
    refused = signer("sign", "--input", str(tmp_path / "bad.json"), "--key",
                     str(keys / "registry.pem"), "--output", str(tmp_path / "bad-signed.json"),
                     "--passphrase-stdin", "--yes")
    assert refused.returncode == 1 and not (tmp_path / "bad-signed.json").exists()

    anchors_path = write_json(tmp_path / "anchors.json", {
        "registry_id": "verity-demo", "trust_epoch": 1,
        "keys": [{**public, "status": "ACTIVE"}]})
    settings = Settings(app_env="test", database_url=db,
                        trust_anchors_path=anchors_path,
                        registry_document_path=tmp_path / "signed.json")
    client = TestClient(create_app(settings, FixedClock(now)))

    def analyze(data: str) -> dict[str, Any]:
        result: dict[str, Any] = client.post(ANALYSES, json={
            "chain_id": 1, "from": SENDER, "to": TOKEN, "value": "0", "data": data}).json()
        return result

    known = analyze(transfer(KNOWN, 1))
    assert known["counterparties"][0]["recognition"] == "KNOWN"
    assert known["counterparties"][0]["label"] == LABEL
    assert known["counterparties"][0]["registry_version"] == {"trust_epoch": 1, "sequence": 1}
    assert outcomes(analyze(approve(REVOKED, 1))) == ("NOT_TRIGGERED", "TRIGGERED",
                                                      "NOT_TRIGGERED")
    # A verificação de carteira de Trust aceita o mesmo registro (entrada EIP-55 do usuário).
    verified = client.post("/api/v1/verifications", json={
        "input_type": "WALLET", "value": KNOWN, "chain_id": 1}).json()
    assert (verified["state"], verified["reason_codes"]) == ("RECOGNIZED", ["EXACT_MATCH"])
