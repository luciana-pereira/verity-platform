#!/usr/bin/env python3
"""Atualização controlada da cópia estática da Public Suffix List (D-06). Só para o operador.

A VERITY nunca baixa a PSL em execução. Este script troca a cópia versionada e os valores
fixados em `registrable.py` (versão, commit e SHA-256); a mudança passa por revisão de diff e
pelos testes antes do commit.

    # baixar da fonte oficial (a publicsuffix.org pede que a lista venha só deste endereço)
    python3 scripts/update-public-suffix-list.py --download
    # instalar um arquivo já baixado
    python3 scripts/update-public-suffix-list.py --from-file public_suffix_list.dat
    # conferir a cópia atual contra os valores fixados
    python3 scripts/update-public-suffix-list.py --check

Validações antes da troca: UTF-8, aviso MPL-2.0 no cabeçalho, linhas VERSION e COMMIT,
seções ICANN e PRIVATE, número mínimo de regras e regras essenciais (`com.br`, `co.uk`,
`github.io`). A troca do arquivo é atômica. Só biblioteca padrão.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAIN_DIR = ROOT / "apps" / "backend" / "src" / "verity" / "trust" / "domain"
DEFAULT_DEST = DOMAIN_DIR / "data" / "public_suffix_list.dat"
DEFAULT_MODULE = DOMAIN_DIR / "registrable.py"
SOURCE_URL = "https://publicsuffix.org/list/public_suffix_list.dat"
MAX_BYTES = 4 * 1024 * 1024
MIN_RULES = 5000
REQUIRED_RULES = ("com.br", "co.uk", "github.io")
MPL_NOTICE = "This Source Code Form is subject to the terms of the Mozilla Public"


class PslError(Exception):
    pass


def validate(data: bytes) -> tuple[str, str, str, int]:
    """Devolve (versão, commit, sha256, número de regras)."""
    if len(data) > MAX_BYTES:
        raise PslError("PSL_TOO_LARGE")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise PslError("PSL_NOT_UTF8") from error
    head = "\n".join(text.splitlines()[:12])
    if MPL_NOTICE not in head or "https://mozilla.org/MPL/2.0/" not in head:
        raise PslError("PSL_LICENSE_NOTICE_MISSING")
    version = re.search(r"^// VERSION: (\S+)$", head, re.MULTILINE)
    commit = re.search(r"^// COMMIT: ([0-9a-f]{40})$", head, re.MULTILINE)
    if not version or not commit:
        raise PslError("PSL_VERSION_MISSING")
    for marker in ("===BEGIN ICANN DOMAINS===", "===END ICANN DOMAINS===",
                   "===BEGIN PRIVATE DOMAINS===", "===END PRIVATE DOMAINS==="):
        if marker not in text:
            raise PslError("PSL_SECTION_MISSING")
    rules = {line.strip().split()[0] for line in text.splitlines()
             if line.strip() and not line.strip().startswith("//")}
    if len(rules) < MIN_RULES or not set(REQUIRED_RULES) <= rules:
        raise PslError("PSL_TOO_FEW_RULES")
    return version.group(1), commit.group(1), hashlib.sha256(data).hexdigest(), len(rules)


def _atomic_write(target: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def pin(module: Path, version: str, commit: str, digest: str) -> str:
    """Texto de registrable.py com PSL_VERSION, PSL_COMMIT e PSL_SHA256 novos."""
    text = module.read_text("utf-8")
    for name, value in (("PSL_VERSION", version), ("PSL_COMMIT", commit),
                        ("PSL_SHA256", digest)):
        text, count = re.subn(rf'^{name}: Final = "[^"]*"$', f'{name}: Final = "{value}"',
                              text, flags=re.MULTILINE)
        if count != 1:
            raise PslError(f"PSL_PIN_NOT_FOUND: {name}")
    return text


def pinned(module: Path) -> dict[str, str]:
    text = module.read_text("utf-8")
    return {name: m.group(1) for name in ("PSL_VERSION", "PSL_COMMIT", "PSL_SHA256")
            if (m := re.search(rf'^{name}: Final = "([^"]*)"$', text, re.MULTILINE))}


def _download() -> bytes:
    request = urllib.request.Request(SOURCE_URL,
                                     headers={"User-Agent": "verity-psl-updater"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (fixa HTTPS)
            data: bytes = response.read(MAX_BYTES + 1)
    except OSError as error:
        raise PslError(f"PSL_FETCH_FAILED: {type(error).__name__}") from None
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Atualiza a cópia estática da PSL (D-06)")
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--download", action="store_true")
    origin.add_argument("--from-file", type=Path)
    origin.add_argument("--check", action="store_true")
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--module", type=Path, default=DEFAULT_MODULE)
    args = parser.parse_args(argv)
    try:
        if args.check:
            version, commit, digest, count = validate(args.dest.read_bytes())
            if pinned(args.module) != {"PSL_VERSION": version, "PSL_COMMIT": commit,
                                       "PSL_SHA256": digest}:
                raise PslError("PSL_PIN_MISMATCH")
            print(f"PSL_OK version={version} commit={commit} rules={count}")
            return 0
        data = _download() if args.download else args.from_file.read_bytes()
        version, commit, digest, count = validate(data)
        module_text = pin(args.module, version, commit, digest)  # falha antes de gravar
        _atomic_write(args.dest, data)
        _atomic_write(args.module, module_text.encode("utf-8"))
    except (PslError, OSError) as error:
        print(f"PSL_REJECTED {error}", file=sys.stderr)
        return 1
    print(f"PSL_INSTALLED version={version} commit={commit} sha256={digest} rules={count}")
    print("Revise o diff, rode os testes de PSL e atualize THIRD_PARTY_NOTICES.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
