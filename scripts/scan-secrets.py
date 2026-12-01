#!/usr/bin/env python3
"""Varredura de segredos no repositório (SC-19, SC-24). Só biblioteca padrão e `git`.

Uso:
  python3 scripts/scan-secrets.py              # árvore atual: arquivos versionados e não ignorados
  python3 scripts/scan-secrets.py --history    # todo o histórico alcançável por qualquer referência
  python3 scripts/scan-secrets.py --root DIR   # outro repositório (usado nos testes)

Procura chaves privadas com corpo, tokens de provedores, URLs com senha, atribuições literais de
segredos e arquivos que nunca devem ser versionados (.env, chaves, bancos). Nunca imprime o valor
encontrado: só a regra, o arquivo, a linha e os 4 primeiros caracteres com o tamanho.
Sai com 1 se achar algo, 0 se estiver limpo. Não substitui revisão: é uma rede de segurança.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_BYTES = 2 * 1024 * 1024
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")  # SHA-1 ou SHA-256 do git

# Caminhos com dados SINTÉTICOS de teste ou credenciais efêmeras de serviços de CI; só as regras
# de URL com senha e de atribuição literal os ignoram. Chaves e tokens valem em qualquer lugar.
SYNTHETIC_PREFIXES = (
    "apps/backend/tests/", "signer/tests/", "packages/trust-core/tests/",
    "packages/trust-core/test-vectors/", "apps/frontend/src/test/", ".github/workflows/",
    # Laboratório de segurança (D-10, ADR-0006 revisado): payloads de ataque conhecidos contra
    # um alvo isolado (OWASP Juice Shop), nunca credenciais reais (lab/README.md).
    "lab/tests/", "lab/findings/",
)

PLACEHOLDER_PASSWORDS = frozenset({
    "senha", "password", "passwd", "pass", "pw", "secret", "changeme", "example", "xxxx",
    "xxxxxxxx", "user", "usuario", "seu-token", "sua-senha", "your-password", "redacted",
})

CONTENT_RULES: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    # (nome, expressão, ignorada nos caminhos sintéticos)
    ("chave-privada-com-corpo", re.compile(
        r"(?m)^-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----[ \t]*\r?\n[ \t]*[A-Za-z0-9+/=]{16,}"), False),
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), False),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b"), False),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), False),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), False),
    ("chave-de-api-sk", re.compile(r"\b(?:sk-[A-Za-z0-9]{32,}|sk_live_[A-Za-z0-9]{16,})\b"), False),
    ("url-com-senha", re.compile(
        r"\b[a-z][a-z0-9+.-]*://[^\s/:@'\"<>]+:([^\s/@'\"<>]{3,})@[^\s/'\"<>]+"), True),
    ("segredo-literal", re.compile(
        r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|"
        r"private[_-]?key)\b[\"']?\s*[:=]\s*[\"']([^\"'\s]{12,})[\"']"), True),
)

FORBIDDEN_PATH = re.compile(
    r"(?:^|/)(?:\.env(?!\.example$)(?:\.[^/]+)?|\.netrc|\.git-credentials|credentials\.json|"
    r"id_rsa[^/]*|id_ed25519[^/]*|[^/]+\.(?:pem|key|p12|pfx|jks|keystore|db|sqlite3?))$")


@dataclass(frozen=True)
class Finding:
    rule: str
    path: str
    line: int
    hint: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.rule} ({self.hint})"


def _hint(value: str) -> str:
    return f"{value[:4]}… {len(value)} caracteres"


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return (lowered in PLACEHOLDER_PASSWORDS or value[:1] in "<${%[" or "secret-pw" in lowered
            or set(value) <= {"x", "*", "•", "."})


def synthetic(path: str) -> bool:
    return path.startswith(SYNTHETIC_PREFIXES)


def scan_text(path: str, text: str) -> list[Finding]:
    findings: list[Finding] = []
    if FORBIDDEN_PATH.search(path):
        findings.append(Finding("arquivo-que-nao-deve-ser-versionado", path, 0, PurePosixPath(path).name))
    for rule, pattern, skip_synthetic in CONTENT_RULES:
        if skip_synthetic and synthetic(path):
            continue
        for match in pattern.finditer(text):
            secret = match.group(1) if pattern.groups else match.group(0)
            if rule in {"url-com-senha", "segredo-literal"} and _is_placeholder(secret):
                continue
            line = text.count("\n", 0, match.start()) + 1
            findings.append(Finding(rule, path, line, _hint(secret)))
    return findings


def _git_executable() -> str:
    """Caminho absoluto do git, resolvido uma vez: o PATH não escolhe outro programa depois."""
    found = shutil.which("git")
    if found is None:
        sys.exit("git não encontrado")
    return str(Path(found).resolve())


def repository_root(candidate: str) -> Path:
    """Valida o `--root` antes de qualquer uso em comando ou leitura.

    Devolve um caminho absoluto e canônico de um diretório existente. Um caminho absoluto
    sempre começa com "/", então nunca é interpretado como opção do git.
    """
    root = Path(candidate).resolve(strict=False)
    if not root.is_absolute() or not root.is_dir():
        sys.exit("--root precisa ser um diretório existente")
    return root


def _run_git(root: Path, args: Sequence[str],
             stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    """Executa o git sem shell, com lista de argumentos fixa e a raiz já validada.

    Os subcomandos e opções são constantes deste módulo; o único valor externo é `root`, que
    passa por `repository_root` e vai como valor de `-C`. A entrada padrão de `cat-file`
    só contém identificadores de objeto devolvidos pelo próprio git.
    """
    return subprocess.run(
        [GIT, "-C", str(root), *args], input=stdin, capture_output=True,
        stdin=None if stdin is not None else subprocess.DEVNULL, check=False, shell=False,
    )


GIT = _git_executable()


def _git(root: Path, *args: str, check: bool = True) -> bytes:
    result = _run_git(root, args)
    if check and result.returncode != 0:
        sys.exit(f"git {' '.join(args)} falhou: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def safe_read(root: Path, relative: str) -> bytes | None:
    """Lê `relative` só se for um arquivo regular dentro de `root`, sem seguir links.

    Devolve None (e o conteúdo não é lido) para: caminho absoluto ou com `..`; qualquer
    componente que seja link simbólico, interno ou externo; destino fora da raiz; algo que não
    seja arquivo regular. `root` precisa vir de `repository_root`. O último componente é aberto
    com O_NOFOLLOW, então trocar o arquivo por um link entre a checagem e a leitura não basta.
    """
    pure = PurePosixPath(relative)
    if not relative or pure.is_absolute() or ".." in pure.parts or "\x00" in relative:
        return None
    current = root
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            return None
    try:
        resolved = current.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(root) or not resolved.is_file():
        return None
    try:
        descriptor = os.open(resolved, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    with os.fdopen(descriptor, "rb") as handle:
        return handle.read(MAX_BYTES + 1)


def _decode(data: bytes) -> str | None:
    if len(data) > MAX_BYTES or b"\x00" in data[:8000]:
        return None
    return data.decode("utf-8", errors="replace")


def scan_tree(root: Path) -> list[Finding]:
    names = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0")
    findings: list[Finding] = []
    for raw in names:
        if not raw:
            continue
        path = raw.decode(errors="replace")
        data = safe_read(root, path)
        if data is None:
            # Link, caminho fora da raiz ou arquivo ausente: o conteúdo não é lido, mas o nome
            # ainda é conferido (um link chamado `.env` também não deve ser versionado).
            findings += scan_text(path, "")
            continue
        text = _decode(data)
        findings += scan_text(path, "" if text is None else text)
    return findings


def scan_history(root: Path) -> list[Finding]:
    """Cada blob alcançável por qualquer referência, com o primeiro caminho em que apareceu."""
    objects = _git(root, "rev-list", "--objects", "--all").decode(errors="replace").splitlines()
    names: dict[str, str] = {}
    for line in objects:
        sha, _, path = line.partition(" ")
        names.setdefault(sha, path)
    for path in _git(root, "log", "--all", "--name-only", "--format=").decode(errors="replace").splitlines():
        if path and FORBIDDEN_PATH.search(path):
            names.setdefault(f"path:{path}", path)
    findings: list[Finding] = []
    blob_ids = [sha for sha in names if not sha.startswith("path:")]
    # Só identificadores hexadecimais do próprio git vão para a entrada padrão do cat-file.
    blob_ids = [sha for sha in blob_ids if OBJECT_ID.fullmatch(sha)]
    checked = _run_git(root, ("cat-file", "--batch-check"),
                       ("\n".join(blob_ids) + "\n").encode()).stdout.decode().splitlines()
    kinds = [line.split()[1] if len(line.split()) >= 2 else "" for line in checked]
    blobs = [sha for sha, kind in zip(blob_ids, kinds, strict=False) if kind == "blob"]
    stream = _run_git(root, ("cat-file", "--batch"), ("\n".join(blobs) + "\n").encode()).stdout
    position = 0
    while position < len(stream):
        newline = stream.index(b"\n", position)
        sha, _kind, size_text = stream[position:newline].decode().split()
        size = int(size_text)
        data = stream[newline + 1:newline + 1 + size]
        position = newline + 1 + size + 1
        text = _decode(data)
        path = names.get(sha, sha[:10])
        findings += scan_text(path, "" if text is None else text)
    for key, path in names.items():
        if key.startswith("path:"):
            findings.append(Finding("arquivo-que-nao-deve-ser-versionado", path, 0,
                                    PurePosixPath(path).name + " (no histórico)"))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Varredura de segredos (somente leitura).")
    parser.add_argument("--history", action="store_true", help="varre todo o histórico alcançável")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args(argv)
    root = repository_root(args.root)
    findings = scan_history(root) if args.history else scan_tree(root)
    unique = sorted({str(f) for f in findings})
    scope = "histórico" if args.history else "árvore atual"
    if unique:
        print(f"ACHADOS na varredura de segredos ({scope}): {len(unique)}", file=sys.stderr)
        for item in unique:
            print(f"  {item}", file=sys.stderr)
        return 1
    print(f"Varredura de segredos ({scope}): nenhum achado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
