"""Documentos versionados citam arquivos reais e não dependem de configuração local (D-REPO-1)."""

import re
from pathlib import Path

import pytest

from tests.support import BACKEND_DIR

REPO = BACKEND_DIR.parents[1]
# Arquivos versionados verificados: os da raiz e tudo nos diretórios do projeto.
ROOT_FILES = ("README.md", "THIRD_PARTY_NOTICES.md", "LICENSE", ".env.example", ".gitattributes",
              ".gitignore")
SCANNED_DIRS = ("docs", "specs", "packages", "apps", "signer", "scripts")
SKIPPED_PARTS = {".venv", ".mypy_cache", ".ruff_cache", ".pytest_cache", "__pycache__",
                 "node_modules"}
# Dados de terceiros e vetores: só a documentação (SOURCES.md) é verificada.
DATA_PARTS = {"unicode_data", "vectors", "test-vectors"}
# Diretório oculto citado, com ou sem caminho depois da barra.
HIDDEN_DIR = re.compile(r"(?<![\w./-])\.[A-Za-z][A-Za-z0-9_-]*/")
# Diretórios ocultos que podem ser citados: o do Git, o de CI previsto e os gerados.
CITABLE_HIDDEN_DIRS = {".git", ".github", ".venv", ".pytest_cache", ".mypy_cache", ".ruff_cache",
                       ".hypothesis"}
# Diretórios ocultos que o .gitignore pode listar: só caches e ambientes gerados.
GENERATED_HIDDEN_DIRS = {".venv/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", ".hypothesis/"}
RULES = REPO / "docs" / "delivery" / "engineering-rules.md"
STATE = REPO / "docs" / "architecture" / "current-state.md"


def _is_text(path: Path) -> bool:
    # Binário: tem byte nulo no início. Texto com bytes inválidos em UTF-8 continua verificado.
    with path.open("rb") as handle:
        return b"\0" not in handle.read(8192)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _versioned_text_files() -> list[Path]:
    files = [REPO / name for name in ROOT_FILES if (REPO / name).is_file()]
    for directory in SCANNED_DIRS:
        for path in sorted((REPO / directory).rglob("*")):
            parts = set(path.relative_to(REPO).parts)
            if not path.is_file() or SKIPPED_PARTS & parts:
                continue
            if DATA_PARTS & parts and path.name != "SOURCES.md":
                continue
            files.append(path)
    return [path for path in files if _is_text(path)]


def test_no_versioned_file_references_local_hidden_paths() -> None:
    files = _versioned_text_files()
    names = {path.relative_to(REPO).as_posix() for path in files}
    assert len(files) > 100
    expected = {"docs/architecture/decisions/ADR-0013-offline-signer.md",
                "docs/delivery/engineering-rules.md", "packages/trust-core/README.md"}
    own_files = ("README.md", "signer/README.md", "scripts/demo-offline-signer.sh")
    expected |= {name for name in own_files if (REPO / name).is_file()}
    expected |= {path.relative_to(REPO).as_posix() for directory in SCANNED_DIRS
                 for path in (REPO / directory).rglob("SOURCES.md")
                 if not SKIPPED_PARTS & set(path.relative_to(REPO).parts)}
    assert expected <= names
    offenders = []
    for path in files:
        if path == Path(__file__):
            continue
        found = HIDDEN_DIR.finditer(_read(path))
        offenders += [f"{path.relative_to(REPO)}: {m.group()}" for m in found
                      if m.group().rstrip("/") not in CITABLE_HIDDEN_DIRS]
    assert offenders == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("ver `.localtool/`", [".localtool/"]),
        ("ver .editor/settings.json", [".editor/"]),
        ("ver `.github/workflows/ci.yml` e `.venv/bin/python`", [".github/", ".venv/"]),
        ("../../packages/x, ./data/v.db, path.parent/x, .env.example", []),
    ],
)
def test_hidden_dir_pattern(text: str, found: list[str]) -> None:
    assert [m.group() for m in HIDDEN_DIR.finditer(text)] == found


def test_binary_files_are_skipped_and_text_files_are_read(tmp_path: Path) -> None:
    binary = tmp_path / "image.bin"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00.localtool/")
    latin = tmp_path / "notes.txt"
    latin.write_bytes("configuração em .localtool/".encode("latin-1"))
    assert not _is_text(binary)
    assert _is_text(latin)
    assert [m.group() for m in HIDDEN_DIR.finditer(_read(latin))] == [".localtool/"]


def test_gitignore_lists_only_generated_hidden_directories() -> None:
    # D-REPO-1: configurações locais de ferramentas são excluídas fora do repositório.
    lines = [line.strip() for line in (REPO / ".gitignore").read_text("utf-8").splitlines()]
    hidden_dirs = [line for line in lines if re.fullmatch(r"!?\.[A-Za-z][\w-]*/.*", line)]
    assert hidden_dirs and set(hidden_dirs) <= GENERATED_HIDDEN_DIRS


def test_engineering_rules_sections_cited_elsewhere_exist() -> None:
    sections = set(re.findall(r"^## (\d+)\. ", RULES.read_text("utf-8"), re.MULTILINE))
    assert sections == {str(n) for n in range(1, 9)}
    cited = set()
    for path in _versioned_text_files():
        cited |= set(re.findall(r"engineering-rules\.md` §(\d+)",
                                path.read_text("utf-8", errors="replace")))
    assert cited and cited <= sections


@pytest.mark.parametrize("document", [RULES, STATE], ids=["engineering-rules", "current-state"])
def test_documents_cite_existing_repository_paths(document: Path) -> None:
    text = document.read_text("utf-8")
    paths = {p for p in re.findall(r"`((?:docs|specs)/[^`<>{}\s]+)`", text)}
    assert paths
    assert [p for p in sorted(paths) if not (REPO / p.rstrip("/")).exists()] == []


def test_decision_register_has_d_repo_1() -> None:
    register = (REPO / "docs" / "architecture" / "decision-register.md").read_text("utf-8")
    assert re.search(r"^\| D-REPO-1 \| .+ \| Decidida \|", register, re.MULTILINE)
