"""Impressão digital do código que gera a base derivada ODbL (D-ODBL-1).

SHA-256 sobre (caminho relativo, SHA-256 do conteúdo) de cada arquivo de `GENERATOR_SOURCES`, em
ordem alfabética, com quebras de linha normalizadas para LF. Não entra horário, máquina, usuário
nem caminho absoluto. A mesma árvore dá o mesmo valor em qualquer lugar; qualquer mudança num
desses arquivos muda o valor, mesmo sem commit. `scripts/odbl-generator-identity.py` usa o mesmo
cálculo para comparar a árvore com um commit.
"""

import hashlib
from collections.abc import Iterable
from pathlib import Path

BACKEND_PREFIX = "apps/backend/"


def code_fingerprint(backend_root: Path,
                     sources: Iterable[str]) -> tuple[str, int, tuple[str, ...]]:
    """(sha256 ou "unknown", arquivos lidos, arquivos ausentes)."""
    digest = hashlib.sha256()
    read, missing = 0, []
    for relative in sorted(sources):
        local = backend_root / relative.removeprefix(BACKEND_PREFIX)
        try:
            data = local.read_bytes().replace(b"\r\n", b"\n")
        except OSError:
            missing.append(relative)
            continue
        digest.update(f"{relative}\0{hashlib.sha256(data).hexdigest()}\n".encode())
        read += 1
    return ("unknown" if missing else digest.hexdigest()), read, tuple(missing)
