"""CLI `verity-signer` (ADR-0013 e emenda de 2026-12-04).

Cada comando tem um único perfil fixo (`profiles.py`):
- `sign`: publicação do registro (REGISTRY_PUBLICATION), cerimônia com confirmação;
- `renew`: renovação operacional (REGISTRY_RENEWAL), pode rodar sem custodiante presente;
- `checkpoint`: checkpoint de auditoria (AUDIT_CHECKPOINT), chave própria, pode rodar sozinho;
- `keygen`, `verify`, `verify-checkpoint`: não assinam nada de produção.
Transição, rotação e revogação de chave (ROOT_CUSTODY) não têm comando: exigem o ADR-0014.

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

from trust_core import (
    AUDIT_CHECKPOINT_PREFIX,
    REGISTRY_PREFIX,
    CanonicalizationError,
    loads_strict,
)

from verity_signer import checkpoint as audit
from verity_signer.keys import (
    KeyFileError,
    generate,
    load_private,
    load_public,
    public_key_of,
    read_passphrase_file,
)
from verity_signer.profiles import Profile, ProfileError, authorize
from verity_signer.registry import (
    InvalidDocumentError,
    envelope_structure_problems,
    payload_problems,
    previous_problems,
    sign,
    signature_valid,
    summary,
)
from verity_signer.renewal import build_renewal, renewal_problems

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
    if getattr(args, "passphrase_file", None):
        return read_passphrase_file(Path(args.passphrase_file))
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


def _log_signature(path: Path, envelope: dict[str, Any], digest: str,
                   profile: Profile = Profile.REGISTRY_PUBLICATION,
                   unattended: bool = False) -> None:
    """Registro local das assinaturas emitidas (key-management.md §6). Sem segredos: só
    identificadores, o perfil, se houve custodiante e o hash do documento."""
    payload = envelope["payload"]
    record: dict[str, Any] = {
        "signed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profile": profile.value, "unattended": unattended,
        "sequence": payload["sequence"], "key_id": envelope["key_id"], "document_hash": digest}
    if profile is Profile.AUDIT_CHECKPOINT:
        record["audit_log_id"] = payload["audit_log_id"]
    else:
        record["registry_id"] = payload["registry_id"]
        record["trust_epoch"] = payload["trust_epoch"]
    line = json.dumps(record)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def cmd_sign(args: argparse.Namespace, io: _Io) -> int:
    if args.passphrase_stdin and not args.yes:
        io.err("com --passphrase-stdin, a confirmação precisa ser explícita com --yes")
        return EXIT_USAGE
    authorize(Profile.REGISTRY_PUBLICATION, REGISTRY_PREFIX, unattended=False)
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


def _unattended_ok(args: argparse.Namespace, io: _Io) -> bool:
    """Sem custodiante presente só com --passphrase-file; com custodiante, terminal ou stdin."""
    if args.unattended and not args.passphrase_file:
        io.err("--unattended exige --passphrase-file (nunca variável de ambiente)")
        return False
    if args.passphrase_file and not args.unattended:
        io.err("--passphrase-file só existe para a operação automática (--unattended)")
        return False
    if args.passphrase_stdin and not args.yes:
        io.err("com --passphrase-stdin, a confirmação precisa ser explícita com --yes")
        return False
    return True


def _confirmed(args: argparse.Namespace, io: _Io) -> bool:
    if args.unattended or args.yes:
        return True
    answer = io.stdin.readline().strip() if not io.stdin.isatty() else \
        input(f"Digite {CONFIRM_WORD} para assinar: ").strip()
    if answer != CONFIRM_WORD:
        io.err("assinatura cancelada pelo custodiante")
        return False
    return True


def cmd_renew(args: argparse.Namespace, io: _Io) -> int:
    """Renovação operacional: mesmo conteúdo, sequência +1, nova vigência (REGISTRY_RENEWAL)."""
    authorize(Profile.REGISTRY_RENEWAL, REGISTRY_PREFIX, unattended=args.unattended)
    if not _unattended_ok(args, io):
        return EXIT_USAGE
    output = Path(args.output)
    if output.exists():
        io.err(f"{output} já existe; escolha outro arquivo de saída")
        return EXIT_FILE
    current = _read_json(Path(args.current))
    anchors = _read_json(Path(args.anchors))
    structure = envelope_structure_problems(current)
    if structure or not isinstance(current, dict):
        raise InvalidDocumentError([f"documento atual: {p}" for p in structure])
    try:
        payload = build_renewal(current, datetime.now(UTC), args.hours)
    except (KeyError, TypeError, ValueError) as error:
        raise InvalidDocumentError([f"não foi possível montar a renovação: {error}"]) from error
    private = load_private(Path(args.key), _passphrase(args, io))
    public = public_key_of(private)
    problems = renewal_problems(payload, current, anchors, key_id=public.key_id,
                                public_key=public.raw, now=datetime.now(UTC))
    if problems:
        raise InvalidDocumentError(problems)
    for line in summary(payload, current):
        io.out(line)
    if not _confirmed(args, io):
        return EXIT_INVALID
    envelope = sign(payload, private.sign, public.key_id)
    # Só conta como renovada depois da verificação criptográfica com a chave pública.
    if not signature_valid(envelope.to_json(), public.raw):
        raise InvalidDocumentError(["a assinatura gerada não confere; nada foi gravado"])
    _write_new(output, json.dumps(envelope.to_json(), ensure_ascii=False, indent=2) + "\n")
    if args.log:
        _log_signature(Path(args.log), envelope.to_json(), envelope.document_hash,
                       Profile.REGISTRY_RENEWAL, args.unattended)
    io.out(f"renovado: sequence={payload['sequence']} até {payload['expires_at']}")
    io.out(f"document_hash={envelope.document_hash}")
    io.out(f"envelope: {output}")
    return EXIT_OK


def cmd_checkpoint(args: argparse.Namespace, io: _Io) -> int:
    """Assina o checkpoint exportado pelo backend com a chave de auditoria (AUDIT_CHECKPOINT)."""
    authorize(Profile.AUDIT_CHECKPOINT, AUDIT_CHECKPOINT_PREFIX, unattended=args.unattended)
    if not _unattended_ok(args, io):
        return EXIT_USAGE
    output = Path(args.output)
    if output.exists():
        io.err(f"{output} já existe; escolha outro arquivo de saída")
        return EXIT_FILE
    request = _read_json(Path(args.request))
    registry_anchors = _read_json(Path(args.registry_anchors))
    problems = audit.request_problems(request, now=datetime.now(UTC))
    if problems or not isinstance(request, dict):
        raise InvalidDocumentError(problems)
    private = load_private(Path(args.key), _passphrase(args, io))
    public = public_key_of(private)
    problems = audit.separation_problems(public.key_id, registry_anchors)
    previous: dict[str, Any] | None = None
    if not problems and args.previous:
        loaded = _read_json(Path(args.previous))
        problems = audit.previous_problems(request, loaded, public.key_id, public.raw)
        previous = loaded if isinstance(loaded, dict) else None
    if problems:
        raise InvalidDocumentError(problems)
    payload = audit.build_payload(request, public.key_id, previous)
    io.out(f"checkpoint: {payload['audit_log_id']} sequence {payload['sequence']} "
           f"entry_hash {payload['entry_hash']}")
    if not _confirmed(args, io):
        return EXIT_INVALID
    signed = audit.sign_checkpoint(payload, private.sign, public.key_id)
    if not audit.checkpoint_valid(signed.to_json(), public.raw):
        raise InvalidDocumentError(["a assinatura gerada não confere; nada foi gravado"])
    _write_new(output, json.dumps(signed.to_json(), ensure_ascii=False, indent=2) + "\n")
    if args.log:
        _log_signature(Path(args.log), signed.to_json(), signed.document_hash,
                       Profile.AUDIT_CHECKPOINT, args.unattended)
    io.out(f"assinado: key_id={signed.key_id}")
    io.out(f"document_hash={signed.document_hash}")
    io.out(f"envelope: {output}")
    return EXIT_OK


def cmd_verify_checkpoint(args: argparse.Namespace, io: _Io) -> int:
    envelope = _read_json(Path(args.input))
    public = load_public(Path(args.public_key))
    if not isinstance(envelope, dict) or envelope.get("key_id") != public.key_id:
        io.err("REJEITADO: key_id do checkpoint não corresponde à chave pública informada")
        return EXIT_INVALID
    if not audit.checkpoint_valid(envelope, public.raw):
        io.err("REJEITADO: assinatura do checkpoint inválida")
        return EXIT_INVALID
    payload = envelope["payload"]
    io.out(f"VÁLIDO: checkpoint {payload.get('audit_log_id')} sequence {payload.get('sequence')}")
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
    renewp = sub.add_parser("renew", help="renovação operacional do registro (só vigência)")
    renewp.add_argument("--current", required=True, help="registro assinado atual")
    renewp.add_argument("--anchors", required=True, help="âncoras do registro (chave pública)")
    renewp.add_argument("--key", required=True, help="chave privada PEM cifrada do registro")
    renewp.add_argument("--output", required=True)
    renewp.add_argument("--hours", type=int, default=24, help="validade, de 1 a 24")
    renewp.add_argument("--log")
    checkp = sub.add_parser("checkpoint", help="assina um checkpoint de auditoria")
    checkp.add_argument("--request", required=True, help="pedido exportado pelo backend")
    checkp.add_argument("--key", required=True, help="chave privada PEM cifrada de auditoria")
    checkp.add_argument("--registry-anchors", required=True,
                        help="âncoras do registro, para recusar a chave do registro (SoD-05)")
    checkp.add_argument("--previous", help="checkpoint assinado anterior (encadeamento)")
    checkp.add_argument("--output", required=True)
    checkp.add_argument("--log")
    for command in (renewp, checkp):
        command.add_argument("--yes", action="store_true", help="confirma depois do resumo")
        command.add_argument("--unattended", action="store_true",
                             help="operação automática, sem custodiante; exige "
                                  "--passphrase-file")
        command.add_argument("--passphrase-file",
                             help="arquivo 0600 do host isolado com a senha da chave")
    verifycp = sub.add_parser("verify-checkpoint", help="verifica um checkpoint assinado")
    verifycp.add_argument("--input", required=True)
    verifycp.add_argument("--public-key", required=True)
    for command in (keygen, signp, renewp, checkp):
        command.add_argument("--passphrase-stdin", action="store_true",
                             help="lê a senha da primeira linha da entrada padrão")
    return parser


COMMANDS: Final = {"keygen": cmd_keygen, "sign": cmd_sign, "verify": cmd_verify,
                   "renew": cmd_renew, "checkpoint": cmd_checkpoint,
                   "verify-checkpoint": cmd_verify_checkpoint}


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
    except ProfileError as error:
        io.err(f"RECUSADO: {error}")
        return EXIT_INVALID
    except KeyFileError as error:
        io.err(f"ERRO: {error}")
        return EXIT_FILE
    except KeyboardInterrupt:
        io.err("interrompido")
        return EXIT_INVALID
