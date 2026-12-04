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

Arquivos: todos os caminhos (`--output`, `--input`, `--public-key`) precisam ficar dentro do
diretório de troca `AUDIT_CHECKPOINT_DIR` (padrão: o diretório atual), ter extensão `.json` e não
ser link simbólico. Caminho relativo é resolvido a partir desse diretório. `..`, caminho absoluto
fora dele e link que aponte para fora são recusados antes de abrir o banco. A saída nunca
sobrescreve arquivo existente (`O_EXCL`, `O_NOFOLLOW`).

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

MAX_INPUT_BYTES = 1_048_576


class PathPolicyError(ValueError):
    """Caminho fora do diretório autorizado ou de tipo não permitido."""


def exchange_dir(env: dict[str, str] | None = None) -> Path:
    """Diretório de troca autorizado, já resolvido (links do próprio diretório seguidos)."""
    raw = (os.environ if env is None else env).get("AUDIT_CHECKPOINT_DIR", "").strip()
    base = Path(raw) if raw else Path.cwd()
    try:
        resolved = base.resolve(strict=True)
    except OSError as error:
        raise PathPolicyError("AUDIT_CHECKPOINT_DIR não existe") from error
    if not resolved.is_dir():
        raise PathPolicyError("AUDIT_CHECKPOINT_DIR não é um diretório")
    return resolved


def confined_path(base: Path, raw: str, *, existing: bool) -> Path:
    """Resolve `raw` dentro de `base`; recusa escape por `..`, caminho absoluto ou link."""
    if not raw or "\x00" in raw:
        raise PathPolicyError("caminho vazio ou inválido")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = base / candidate
    if candidate.suffix != ".json":
        raise PathPolicyError("só arquivos .json são aceitos")
    if candidate.is_symlink():
        raise PathPolicyError("link simbólico não é aceito")
    if existing:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as error:
            raise PathPolicyError("arquivo não encontrado") from error
        if not resolved.is_file():
            raise PathPolicyError("não é um arquivo comum")
    else:
        try:
            parent = candidate.parent.resolve(strict=True)
        except OSError as error:
            raise PathPolicyError("diretório de saída não existe") from error
        resolved = parent / candidate.name
        if os.path.lexists(resolved):
            raise PathPolicyError("arquivo de saída já existe")
    if not resolved.is_relative_to(base):
        raise PathPolicyError("caminho fora de AUDIT_CHECKPOINT_DIR")
    return resolved


def _read_confined(path: Path) -> bytes:
    # O_NOFOLLOW: um link criado depois da validação não é seguido.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as handle:
        data = handle.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise PathPolicyError("arquivo maior que o limite")
    return data


def _write_new(path: Path, data: object) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def _public_key(path: Path) -> tuple[str, bytes]:
    data = loads_strict(_read_confined(path))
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

    # Caminhos validados antes de qualquer acesso ao banco ou ao sistema de arquivos.
    try:
        base = exchange_dir()
        if args.command == "export":
            output = confined_path(base, args.output, existing=False)
        else:
            input_path = confined_path(base, args.input, existing=True)
            key_path = confined_path(base, args.public_key, existing=True)
    except PathPolicyError as error:
        print(f"ERRO: {error}", file=sys.stderr)
        return 2

    clock = SystemClock()
    sessions = session_factory(create_db_engine(Settings().database_url))
    if args.command == "export":
        with sessions.begin() as session:
            checkpoint = SqlAuditLog(session, clock).record_checkpoint()
        if checkpoint is None:
            print("a auditoria está vazia; nada a exportar", file=sys.stderr)
            return 2
        # Formato exigido pelo signer: segundos inteiros em UTC com "Z".
        exported_at = clock.now().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        request = build_request(checkpoint, audit_log_id=args.audit_log_id,
                                exported_at=exported_at)
        try:
            _write_new(output, request)
        except OSError as error:  # criado entre a validação e a escrita: nunca sobrescreve
            print(f"ERRO: {type(error).__name__}", file=sys.stderr)
            return 2
        print(f"pedido de checkpoint: sequence {checkpoint.sequence} -> {output}")
        return 0
    try:
        envelope = loads_strict(_read_confined(input_path))
        audit_key_id, raw = _public_key(key_path)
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
