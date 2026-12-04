"""Chaves Ed25519 do custodiante (docs/security/key-management.md §2 e §3).

- Chave privada em PKCS#8 PEM cifrado com senha (`BestAvailableEncryption` da
  `cryptography`), criada com permissão 0600 e nunca sobrescrita sem pedido explícito.
- Chave pública exportada no formato das âncoras: `{"key_id", "public_key"}` com
  base64url sem padding e `key_id` derivado por `trust_core.key_id` (D-F2-2).
"""

import json
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from trust_core import EnvelopeError, b64url_decode, b64url_encode, key_id, loads_strict

MIN_PASSPHRASE_LENGTH: Final = 12
POSIX: Final = os.name == "posix"


class KeyFileError(Exception):
    """Falha ao gerar, gravar ou carregar chave. A mensagem nunca contém material da chave."""


@dataclass(frozen=True)
class PublicKey:
    key_id: str
    raw: bytes

    def to_json(self) -> dict[str, str]:
        return {"key_id": self.key_id, "public_key": b64url_encode(self.raw)}


def public_key_of(private: Ed25519PrivateKey) -> PublicKey:
    raw = private.public_key().public_bytes_raw()
    return PublicKey(key_id(raw), raw)


def check_passphrase(passphrase: str) -> bytes:
    if len(passphrase) < MIN_PASSPHRASE_LENGTH:
        raise KeyFileError(f"a senha precisa ter pelo menos {MIN_PASSPHRASE_LENGTH} caracteres")
    return passphrase.encode("utf-8")


def permission_problem(path: Path) -> str | None:
    """Em POSIX, a chave privada não pode ser acessível por grupo ou outros."""
    if not POSIX:
        return "o sistema não oferece permissões POSIX; proteja o arquivo pelo sistema operacional"
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        return f"permissão {oct(mode)} é ampla demais; use chmod 600"
    return None


def _write_private(path: Path, data: bytes, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not overwrite:
        raise KeyFileError(f"{path} já existe; use --overwrite para substituir explicitamente")
    # mkstemp cria o arquivo com 0600; a troca por os.replace é atômica.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-key-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def generate(private_path: Path, public_path: Path, passphrase: str,
             overwrite: bool = False) -> PublicKey:
    secret = check_passphrase(passphrase)
    if public_path.exists() and not overwrite:
        raise KeyFileError(f"{public_path} já existe; use --overwrite para substituir "
                           "explicitamente")
    private = Ed25519PrivateKey.generate()  # gerador aleatório do sistema operacional
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(secret),
    )
    _write_private(private_path, pem, overwrite)
    problem = permission_problem(private_path)
    if problem is not None and POSIX:
        private_path.unlink()
        raise KeyFileError(f"não foi possível proteger {private_path}: {problem}")
    public = public_key_of(private)
    public_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.write_text(json.dumps(public.to_json(), indent=2) + "\n", encoding="utf-8")
    return public


MAX_PASSPHRASE_FILE_BYTES: Final = 1024


def read_passphrase_file(path: Path) -> str:
    """Senha da operação automática (renovação e checkpoint), num arquivo do host isolado.

    Exige arquivo regular (não link), do próprio usuário, sem acesso de grupo ou outros (0600) e
    pequeno. Nunca variável de ambiente nem argumento. A chave continua cifrada; o arquivo é o
    que separa a credencial automática da cerimônia interativa.
    """
    try:
        info = path.lstat()
    except OSError as error:
        raise KeyFileError(f"arquivo de senha não encontrado: {path}") from error
    if not stat.S_ISREG(info.st_mode):
        raise KeyFileError("o arquivo de senha precisa ser um arquivo regular (sem link)")
    if POSIX:
        if info.st_uid != os.geteuid():
            raise KeyFileError("o arquivo de senha precisa pertencer ao usuário do signer")
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise KeyFileError("o arquivo de senha precisa ter permissão 0600")
    if info.st_size > MAX_PASSPHRASE_FILE_BYTES:
        raise KeyFileError("arquivo de senha grande demais")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise KeyFileError("não foi possível ler o arquivo de senha") from error
    return text.splitlines()[0] if text else ""


def load_private(path: Path, passphrase: str) -> Ed25519PrivateKey:
    if not path.is_file():
        raise KeyFileError(f"chave privada não encontrada: {path}")
    problem = permission_problem(path)
    if problem is not None and POSIX:
        raise KeyFileError(f"chave privada recusada: {problem}")
    try:
        key = serialization.load_pem_private_key(path.read_bytes(),
                                                 password=passphrase.encode("utf-8"))
    except (ValueError, TypeError) as error:
        # Mensagem genérica: não distingue senha errada de arquivo corrompido.
        raise KeyFileError("não foi possível abrir a chave privada (senha ou arquivo "
                           "inválido)") from error
    if not isinstance(key, Ed25519PrivateKey):
        raise KeyFileError("a chave privada não é Ed25519")
    return key


def load_public(path: Path) -> PublicKey:
    try:
        data = loads_strict(path.read_bytes())
        if not isinstance(data, dict) or not {"key_id", "public_key"} <= set(data) \
                or set(data) - {"key_id", "public_key", "status"}:
            raise KeyFileError("formato de chave pública inválido")
        raw = b64url_decode(str(data["public_key"]))
    except (OSError, ValueError, EnvelopeError) as error:
        raise KeyFileError(f"não foi possível ler a chave pública: {path}") from error
    if len(raw) != 32 or data.get("key_id") != key_id(raw):
        raise KeyFileError("chave pública inválida ou key_id não corresponde à chave")
    return PublicKey(key_id(raw), raw)
