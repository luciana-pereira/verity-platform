"""Contrato com o backend: mesmo envelope, mesmos bytes assinados, mesmo verificador.

Usa o vetor versionado `registry/v1`, que o backend também executa. A semente da chave do
vetor não está no repositório; aqui só a verificação e o formato são conferidos.
"""

import ast
import json
import sys
from pathlib import Path

from trust_core import REGISTRY_PREFIX, b64url_encode, key_id, signing_input

from tests.helpers import Signer
from verity_signer.cli import EXIT_OK
from verity_signer.registry import envelope_structure_problems, signature_valid

SIGNER_DIR = Path(__file__).resolve().parents[1]
VECTOR = json.loads((SIGNER_DIR.parent / "packages" / "trust-core" / "test-vectors" / "registry"
                     / "v1" / "registry-document-basic.json").read_text(encoding="utf-8"))


def _vector_envelope() -> dict[str, object]:
    return {"payload": VECTOR["payload"], "signature": VECTOR["signature_b64url"],
            "key_id": VECTOR["key_id"]}


def test_signing_bytes_match_published_vector() -> None:
    assert signing_input(REGISTRY_PREFIX, VECTOR["payload"]).hex() == VECTOR["signing_input_hex"]


def test_signer_verify_accepts_the_published_registry_vector(tmp_path: Path) -> None:
    raw = bytes.fromhex(VECTOR["public_key_hex"])
    public = Signer(tmp_path).write("vector-public.json",
                                    {"key_id": key_id(raw), "public_key": b64url_encode(raw)})
    envelope = Signer(tmp_path).write("vector.json", _vector_envelope())
    result = Signer(tmp_path).run("verify", "--input", str(envelope), "--public-key", str(public))
    assert result.code == EXIT_OK, result.stderr
    assert envelope_structure_problems(_vector_envelope()) == []
    assert signature_valid(_vector_envelope(), raw)


def test_signer_does_not_import_backend_network_or_database() -> None:
    # DR-06 e key-management.md §1: sem apps/backend, rede, banco nem framework web.
    forbidden = ("verity", "fastapi", "starlette", "sqlalchemy", "sqlite3", "socket", "http",
                 "urllib", "requests", "httpx", "ada_url")
    for path in sorted((SIGNER_DIR / "src").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        bad = [n for n in names if n.split(".")[0] in forbidden]
        assert bad == [], path.name
        assert all(n.split(".")[0] in sys.stdlib_module_names
                   or n.split(".")[0] in {"cryptography", "trust_core", "verity_signer"}
                   for n in names), path.name


def test_signer_never_reads_environment_variables() -> None:
    for path in sorted((SIGNER_DIR / "src").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "os.environ" not in text and "getenv" not in text, path.name
