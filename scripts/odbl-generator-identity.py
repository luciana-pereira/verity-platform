#!/usr/bin/env python3
"""Confere se a árvore de trabalho gera a base ODbL com o mesmo código de um commit (D-ODBL-1).

A aplicação registra no manifesto `generator.code_sha256` (impressão digital dos arquivos de
`GENERATOR_SOURCES`) e `tree_state: "not_verified"`: em execução ela não tem como saber se a
árvore corresponde ao commit. Este script, rodado pelo operador num clone Git, calcula a mesma
impressão digital para a árvore de trabalho e para um commit e diz se são iguais.

    python3 scripts/odbl-generator-identity.py                 # árvore vs HEAD
    python3 scripts/odbl-generator-identity.py --rev <commit>  # árvore vs commit
    python3 scripts/odbl-generator-identity.py --manifest manifest.json  # manifesto vs árvore

Saída `CLEAN` quando a árvore e o commit têm o mesmo código gerador, `MODIFIED` quando diferem
(com a lista de arquivos). Só leitura: nada no repositório é alterado. Só biblioteca padrão.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT_MODULE = "apps/backend/src/verity/trust/application/odbl_export.py"


def generator_sources(root: Path = ROOT) -> tuple[str, ...]:
    """Lê a tupla `GENERATOR_SOURCES` do módulo de exportação, sem importá-lo."""
    tree = ast.parse((root / EXPORT_MODULE).read_text("utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == \
                "GENERATOR_SOURCES" and node.value is not None:
            return tuple(ast.literal_eval(node.value))
    raise SystemExit("GENERATOR_SOURCES não encontrado")


def fingerprint(files: dict[str, bytes | None]) -> tuple[str, list[str]]:
    """Mesmo cálculo de `generator_identity.code_fingerprint`."""
    digest = hashlib.sha256()
    missing = []
    for relative in sorted(files):
        data = files[relative]
        if data is None:
            missing.append(relative)
            continue
        data = data.replace(b"\r\n", b"\n")
        digest.update(f"{relative}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    return ("unknown" if missing else digest.hexdigest()), missing


def worktree_files(root: Path, sources: tuple[str, ...]) -> dict[str, bytes | None]:
    out: dict[str, bytes | None] = {}
    for relative in sources:
        try:
            out[relative] = (root / relative).read_bytes()
        except OSError:
            out[relative] = None
    return out


def commit_files(root: Path, rev: str, sources: tuple[str, ...]) -> dict[str, bytes | None]:
    out: dict[str, bytes | None] = {}
    for relative in sources:
        result = subprocess.run(["git", "-C", str(root), "show", f"{rev}:{relative}"],  # noqa: S603,S607
                                capture_output=True, check=False)
        out[relative] = result.stdout if result.returncode == 0 else None
    return out


def resolve(root: Path, rev: str) -> str | None:
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", f"{rev}^{{commit}}"],  # noqa: S603,S607
                            capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rev", default="HEAD")
    parser.add_argument("--manifest", type=Path, help="manifest.json de um pacote ODbL")
    args = parser.parse_args(argv)
    sources = generator_sources(root)
    work = worktree_files(root, sources)
    work_sha, work_missing = fingerprint(work)
    suffix = f" missing={work_missing}" if work_missing else ""
    print(f"worktree code_sha256={work_sha}{suffix}")
    if args.manifest:
        generator = json.loads(args.manifest.read_text("utf-8"))["generator"]
        same = generator.get("code_sha256") == work_sha
        print(f"manifest code_sha256={generator.get('code_sha256')} "
              f"commit={generator.get('commit')}")
        print("MANIFEST_MATCHES_WORKTREE" if same else "MANIFEST_DIFFERS_FROM_WORKTREE")
        return 0 if same else 1
    commit = resolve(root, args.rev)
    if commit is None:
        print(f"REV_NOT_FOUND {args.rev}", file=sys.stderr)
        return 2
    other = commit_files(root, commit, sources)
    rev_sha, _ = fingerprint(other)
    def normalized(data: bytes | None) -> bytes | None:
        return None if data is None else data.replace(b"\r\n", b"\n")

    changed = sorted(r for r in sources if normalized(work[r]) != normalized(other[r]))
    print(f"commit {commit} code_sha256={rev_sha}")
    if work_sha == rev_sha and not changed:
        print("CLEAN")
        return 0
    print("MODIFIED " + " ".join(changed))
    return 1


if __name__ == "__main__":
    sys.exit(main())
