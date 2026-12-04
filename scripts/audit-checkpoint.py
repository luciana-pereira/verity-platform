#!/usr/bin/env python3
"""Checkpoints da auditoria: exporta o pedido e verifica o checkpoint assinado (ADR-0012, 0013).

Roda com o ambiente do backend (`cd apps/backend && PYTHONPATH=src:../../packages/trust-core/src
uv run --frozen python ../../scripts/audit-checkpoint.py ...`) e lê `DATABASE_URL` como a
aplicação. Não assina nada e nunca recebe a chave de auditoria: a assinatura é feita pelo Offline
Signer (`verity-signer checkpoint`), num host isolado.

  export --output pedido.json [--audit-log-id verity-demo]
      grava o checkpoint da cabeça atual (tabela somente inserção) e o pedido para o signer
  verify --input checkpoint-assinado.json --public-key auditoria.json [--audit-log-id ...]
      confere a assinatura com a chave pública de auditoria e o hash contra a cadeia gravada

Códigos de saída: 0 ok; 1 checkpoint inválido ou cadeia divergente; 2 uso ou arquivo inválido.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC
from pathlib import Path

from trust_core import b64url_decode, key_id, loads_strict

from verity.shared.config import Settings
from verity.shared.infrastructure.audit_checkpoints import build_request, verify_signed_checkpoint
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import create_db_engine, session_factory
from verity.shared.kernel.clock import SystemClock


def _write_new(path: Path, data: object) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def _public_key(path: Path) -> tuple[str, bytes]:
    data = loads_strict(path.read_bytes())
    if not isinstance(data, dict) or "public_key" not in data:
        raise ValueError("chave pública de auditoria fora do formato {key_id, public_key}")
    raw = b64url_decode(str(data["public_key"]))
    if len(raw) != 32 or data.get("key_id") != key_id(raw):
        raise ValueError("chave pública de auditoria inválida")
    return key_id(raw), raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit-checkpoint")
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export")
    exp.add_argument("--output", required=True)
    exp.add_argument("--audit-log-id", default="verity-demo")
    ver = sub.add_parser("verify")
    ver.add_argument("--input", required=True)
    ver.add_argument("--public-key", required=True)
    ver.add_argument("--audit-log-id", default="verity-demo")
    args = parser.parse_args(argv)

    clock = SystemClock()
    sessions = session_factory(create_db_engine(Settings().database_url))
    if args.command == "export":
        output = Path(args.output)
        if output.exists():
            print(f"{output} já existe", file=sys.stderr)
            return 2
        with sessions.begin() as session:
            checkpoint = SqlAuditLog(session, clock).record_checkpoint()
        if checkpoint is None:
            print("a auditoria está vazia; nada a exportar", file=sys.stderr)
            return 2
        # Formato exigido pelo signer: segundos inteiros em UTC com "Z".
        exported_at = clock.now().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        request = build_request(checkpoint, audit_log_id=args.audit_log_id,
                                exported_at=exported_at)
        _write_new(output, request)
        print(f"pedido de checkpoint: sequence {checkpoint.sequence} -> {output}")
        return 0
    try:
        envelope = loads_strict(Path(args.input).read_bytes())
        audit_key_id, raw = _public_key(Path(args.public_key))
    except (OSError, ValueError) as error:
        print(f"ERRO: {error}", file=sys.stderr)
        return 2
    with sessions() as session:
        entries = SqlAuditLog(session, clock).entries()
    result = verify_signed_checkpoint(envelope, public_key=raw, audit_key_id=audit_key_id,
                                      audit_log_id=args.audit_log_id, entries=entries)
    if not result.valid:
        detail = f" ({result.chain_reason})" if result.chain_reason else ""
        print(f"REJEITADO: {result.problem}{detail}", file=sys.stderr)
        return 1
    print("VÁLIDO: checkpoint assinado pela chave de auditoria e igual à cadeia gravada")
    return 0


if __name__ == "__main__":
    sys.exit(main())
