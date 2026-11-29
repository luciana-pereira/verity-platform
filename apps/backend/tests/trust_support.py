"""Fábrica de documentos assinados para testes.

A chave privada é efêmera, gerada em memória em cada execução de teste e nunca gravada.
O código de produção (`apps/backend/src`) não tem acesso a operações de assinatura; isso é
verificado em tests/architecture.
"""

import copy
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from trust_core import REGISTRY_PREFIX, b64url_encode, key_id, signing_input

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
REGISTRY_ID = "verity-demo"


def ts(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class DocumentSigner:
    epoch: int = 1
    status: str = "ACTIVE"
    _key: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)

    @property
    def public_key(self) -> bytes:
        return self._key.public_key().public_bytes_raw()

    @property
    def key_id(self) -> str:
        return key_id(self.public_key)

    def anchor(self) -> dict[str, str]:
        return {"key_id": self.key_id, "public_key": b64url_encode(self.public_key),
                "status": self.status}

    def payload(self, *, sequence: int = 1, start: datetime = NOW,
                hours: int = 24, entries: list[dict[str, Any]] | None = None,
                **overrides: Any) -> dict[str, Any]:
        window = {"not_before": ts(start), "expires_at": ts(start + timedelta(hours=hours))}
        payload: dict[str, Any] = {
            "schema_version": "1", "registry_id": REGISTRY_ID, "trust_epoch": self.epoch,
            "sequence": sequence, "issued_at": ts(start), **window, "key_id": self.key_id,
            "previous_document_hash": "", "code_prefixes": [],
            "entries": entries if entries is not None else default_entries(start),
        }
        payload.update(overrides)
        return payload

    def sign(self, payload: dict[str, Any]) -> dict[str, Any]:
        signature = self._key.sign(signing_input(REGISTRY_PREFIX, payload))
        return {"payload": copy.deepcopy(payload), "signature": b64url_encode(signature),
                "key_id": payload.get("key_id", self.key_id)}


def entry(entry_id: str, channel_type: str, value: str, *, status: str = "ACTIVE",
          start: datetime = NOW, hours: int = 24, label: str = "Canal de teste") -> dict[str, Any]:
    return {"entry_id": entry_id, "channel_type": channel_type, "normalized_value": value,
            "status": status, "not_before": ts(start),
            "expires_at": ts(start + timedelta(hours=hours)), "display_label": label}


def default_entries(start: datetime = NOW) -> list[dict[str, Any]]:
    return [
        entry("e-0001", "URL_ORIGIN", "https://glina.example", start=start),
        entry("e-0002", "DOMAIN", "xn--bcher-kva.example", start=start),
        entry("e-0003", "EMAIL", "atendimento@glina.example", status="REVOKED", start=start),
        entry("e-0004", "PHONE_TEST", "+5511999990000", start=start),
        entry("e-0005", "URL_ORIGIN", "https://portal.glina.example:8443", start=start),
    ]


def anchors(*signers: DocumentSigner, epoch: int = 1) -> dict[str, Any]:
    return {"registry_id": REGISTRY_ID, "trust_epoch": epoch,
            "keys": [signer.anchor() for signer in signers]}


def write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path
