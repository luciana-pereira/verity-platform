"""Dados sintéticos para os testes do signer. Nenhuma chave ou registro real."""

import io
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from verity_signer.cli import _Io, main

PASSPHRASE = "synthetic-test-passphrase-2026"
NOW = datetime.now(UTC).replace(microsecond=0)


def ts(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def payload(key_id: str, *, sequence: int = 1, hours: int = 24, previous_hash: str = "",
            **overrides: Any) -> dict[str, Any]:
    start, end = ts(NOW), ts(NOW + timedelta(hours=hours))
    window = {"not_before": start, "expires_at": end}
    data: dict[str, Any] = {
        "schema_version": "1", "registry_id": "verity-demo", "trust_epoch": 1,
        "sequence": sequence, "issued_at": start, **window, "key_id": key_id,
        "previous_document_hash": previous_hash, "code_prefixes": ["GLN"],
        "entries": [
            {"entry_id": "e-site", "channel_type": "URL_ORIGIN",
             "normalized_value": "https://glina.example", "status": "ACTIVE", **window,
             "display_label": "Portal sintético"},
            {"entry_id": "c-1", "channel_type": "INSTITUTION_REFERENCE_CODE",
             "normalized_value": "GLN202611", "status": "ACTIVE", **window,
             "display_label": "Comunicado sintético", "bound_channels": ["e-site"]},
        ],
    }
    data.update(overrides)
    return data


@dataclass
class Run:
    code: int
    stdout: str
    stderr: str


@dataclass
class Signer:
    root: Path
    prompts: list[str] = field(default_factory=list)

    @property
    def private(self) -> Path:
        return self.root / "keys" / "registry-private.pem"

    @property
    def public(self) -> Path:
        return self.root / "keys" / "registry-public.json"

    def run(self, *argv: str, stdin: str = "", passphrase: str = PASSPHRASE) -> Run:
        out, err = io.StringIO(), io.StringIO()

        def prompt(text: str) -> str:
            self.prompts.append(text)
            return passphrase

        code = main(list(argv), _Io(stdin=io.StringIO(stdin), stdout=out, stderr=err,
                                     prompt=prompt))
        return Run(code, out.getvalue(), err.getvalue())

    def keygen(self, *extra: str) -> Run:
        return self.run("keygen", "--private-key", str(self.private), "--public-key",
                        str(self.public), *extra)

    def key_id(self) -> str:
        value: str = json.loads(self.public.read_text())["key_id"]
        return value

    def write(self, name: str, data: object) -> Path:
        path = self.root / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def sign(self, document: object, output: str = "signed.json", *extra: str) -> Run:
        source = self.write("input.json", document)
        return self.run("sign", "--input", str(source), "--key", str(self.private),
                        "--output", str(self.root / output), "--yes", *extra)
