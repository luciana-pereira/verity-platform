"""CLI `verity-signer`: keygen, sign e verify (ADR-0013).

Códigos de saída: 0 sucesso; 1 documento inválido, assinatura inválida ou recusa;
2 uso incorreto; 3 problema com arquivo de chave ou de entrada.

A senha da chave é lida do terminal (`getpass`) ou, com `--passphrase-stdin`, da primeira
linha da entrada padrão. Nunca de variável de ambiente nem de argumento de linha de
comando. Nenhuma mensagem contém material de chave ou a senha.
"""

import argparse
import getpass
import json
import os
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, TextIO

from trust_core import CanonicalizationError, loads_strict

from verity_signer.keys import KeyFileError, generate, load_private, load_public, public_key_of
from verity_signer.registry import (
    InvalidDocumentError,
    envelope_structure_problems,
    payload_problems,
    previous_problems,
    sign,
    signature_valid,
    summary,
)

EXIT_OK: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2
EXIT_FILE: Final = 3
CONFIRM_WORD: Final = "ASSINAR"


class _Io:
    """Entradas e saídas injetáveis para teste; por padrão, terminal real."""

    def __init__(self, stdin: TextIO | None = None, stdout: TextIO | None = None,
                 stderr: TextIO | None = None,
                 prompt: Callable[[str], str] | None = None) -> None:
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout
        self.stderr = stderr or sys.stderr
        self.prompt = prompt or getpass.getpass

    def out(self, text: str) -> None:
        print(text, file=self.stdout)

    def err(self, text: str) -> None:
        print(text, file=self.stderr)


def _read_json(path: Path) -> object:
    try:
        return loads_strict(path.read_bytes())
    except OSError as error:
        raise KeyFileError(f"não foi possível ler {path}") from error
    except CanonicalizationError as error:
        raise InvalidDocumentError([f"{path}: JSON inválido ({error})"]) from error


def _passphrase(args: argparse.Namespace, io: _Io, confirm: bool = False) -> str:
    if args.passphrase_stdin:
        return io.stdin.readline().rstrip("\n")
    first = io.prompt("Senha da chave privada: ")
    if confirm and io.prompt("Repita a senha: ") != first:
        raise KeyFileError("as senhas não conferem")
    return first


def _write_new(path: Path, data: str) -> None:
    """Grava o envelope sem sobrescrever arquivo existente."""
    with path.open("x", encoding="utf-8") as handle:
        handle.write(data)


def cmd_keygen(args: argparse.Namespace, io: _Io) -> int:
    public = generate(Path(args.private_key), Path(args.public_key),
                      _passphrase(args, io, confirm=True), overwrite=args.overwrite)
    io.out(f"chave gerada: key_id={public.key_id}")
    io.out(f"chave privada cifrada (0600): {args.private_key}")
    io.out(f"chave pública (formato das âncoras): {args.public_key}")
    if os.name != "posix":
        io.err("aviso: este sistema não aplica permissões POSIX; proteja o arquivo da chave "
               "privada pelos controles do sistema operacional")
    return EXIT_OK


def _log_signature(path: Path, envelope: dict[str, Any], digest: str) -> None:
    """Registro local das assinaturas emitidas (key-management.md §6). Sem segredos."""
    payload = envelope["payload"]
    line = json.dumps({"signed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "registry_id": payload["registry_id"],
                       "trust_epoch": payload["trust_epoch"], "sequence": payload["sequence"],
                       "key_id": envelope["key_id"], "document_hash": digest})
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def cmd_sign(args: argparse.Namespace, io: _Io) -> int:
    if args.passphrase_stdin and not args.yes:
        io.err("com --passphrase-stdin, a confirmação precisa ser explícita com --yes")
        return EXIT_USAGE
    output = Path(args.output)
    if output.exists():
        io.err(f"{output} já existe; escolha outro arquivo de saída")
        return EXIT_FILE
    payload = _read_json(Path(args.input))
    private = load_private(Path(args.key), _passphrase(args, io))
    public = public_key_of(private)
    problems = payload_problems(payload, now=datetime.now(UTC), signer_key_id=public.key_id)
    previous: dict[str, Any] | None = None
    if not problems and isinstance(payload, dict):
        if args.previous:
            loaded = _read_json(Path(args.previous))
            problems = previous_problems(payload, loaded, public.raw)
            previous = loaded if isinstance(loaded, dict) else None
        elif payload["previous_document_hash"]:
            problems = ["previous_document_hash informado: use --previous com o documento "
                        "anterior assinado"]
    if problems or not isinstance(payload, dict):
        raise InvalidDocumentError(problems)
    for line in summary(payload, previous):
        io.out(line)
    if not args.yes:
        answer = io.stdin.readline().strip() if not io.stdin.isatty() else \
            input(f"Digite {CONFIRM_WORD} para assinar: ").strip()
        if answer != CONFIRM_WORD:
            io.err("assinatura cancelada pelo custodiante")
            return EXIT_INVALID
    envelope = sign(payload, private.sign, public.key_id)
    _write_new(output, json.dumps(envelope.to_json(), ensure_ascii=False, indent=2) + "\n")
    if args.log:
        _log_signature(Path(args.log), envelope.to_json(), envelope.document_hash)
    io.out(f"assinado: key_id={envelope.key_id}")
    io.out(f"document_hash={envelope.document_hash}")
    io.out(f"envelope: {output}")
    return EXIT_OK


def cmd_verify(args: argparse.Namespace, io: _Io) -> int:
    envelope = _read_json(Path(args.input))
    public = load_public(Path(args.public_key))
    problems = envelope_structure_problems(envelope)
    if problems or not isinstance(envelope, dict):
        raise InvalidDocumentError(problems)
    if envelope["key_id"] != public.key_id:
        io.err("REJEITADO: key_id do envelope não corresponde à chave pública informada")
        return EXIT_INVALID
    if not signature_valid(envelope, public.raw):
        io.err("REJEITADO: assinatura inválida para este conteúdo")
        return EXIT_INVALID
    payload = envelope["payload"]
    io.out(f"VÁLIDO: assinatura Ed25519 confere (key_id={public.key_id})")
    io.out(f"registro {payload.get('registry_id')} sequence {payload.get('sequence')}, "
           f"vigência {payload.get('not_before')} até {payload.get('expires_at')}")
    return EXIT_OK


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="verity-signer",
                                     description="VERITY Offline Signer (sem rede).")
    sub = parser.add_subparsers(dest="command", required=True)
    keygen = sub.add_parser("keygen", help="gera par de chaves Ed25519")
    keygen.add_argument("--private-key", default="keys/registry-private.pem")
    keygen.add_argument("--public-key", default="keys/registry-public.json")
    keygen.add_argument("--overwrite", action="store_true",
                        help="substitui chaves existentes (confirmação explícita)")
    signp = sub.add_parser("sign", help="valida e assina um payload de registro")
    signp.add_argument("--input", required=True)
    signp.add_argument("--key", required=True, help="chave privada PEM cifrada")
    signp.add_argument("--output", required=True)
    signp.add_argument("--previous", help="documento anterior assinado (obrigatório se "
                                          "previous_document_hash não for vazio)")
    signp.add_argument("--log", help="arquivo local do registro de assinaturas (JSON Lines)")
    signp.add_argument("--yes", action="store_true", help="confirma a assinatura após o resumo")
    verifyp = sub.add_parser("verify", help="verifica um envelope com a chave pública")
    verifyp.add_argument("--input", required=True)
    verifyp.add_argument("--public-key", required=True)
    for command in (keygen, signp):
        command.add_argument("--passphrase-stdin", action="store_true",
                             help="lê a senha da primeira linha da entrada padrão")
    return parser


COMMANDS: Final = {"keygen": cmd_keygen, "sign": cmd_sign, "verify": cmd_verify}


def main(argv: Sequence[str] | None = None, io: _Io | None = None) -> int:
    io = io or _Io()
    try:
        args = _parser().parse_args(argv)
    except SystemExit as error:
        return EXIT_OK if error.code == 0 else EXIT_USAGE
    try:
        return COMMANDS[args.command](args, io)
    except InvalidDocumentError as error:
        io.err("REJEITADO: o documento não pode ser assinado ou verificado:")
        for problem in error.problems:
            io.err(f"  - {problem}")
        return EXIT_INVALID
    except KeyFileError as error:
        io.err(f"ERRO: {error}")
        return EXIT_FILE
    except KeyboardInterrupt:
        io.err("interrompido")
        return EXIT_INVALID
