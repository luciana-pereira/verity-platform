"""scripts/odbl-generator-identity.py: árvore de trabalho vs commit, com o mesmo cálculo da
aplicação. Repositório Git temporário; nada no repositório real é alterado."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.support import BACKEND_DIR
from verity.trust.application.odbl_export import GENERATOR_SOURCES
from verity.trust.infrastructure.regulatory.generator_identity import code_fingerprint

REPO = BACKEND_DIR.parents[1]
SCRIPT = REPO / "scripts" / "odbl-generator-identity.py"
GIT = shutil.which("git") or "git"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("odbl_generator_identity", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["odbl_generator_identity"] = module
    spec.loader.exec_module(module)
    return module


identity = load()


def git(root: Path, *args: str) -> None:
    subprocess.run([GIT, "-C", str(root), "-c", "user.name=teste", "-c",
                    "user.email=teste@exemplo.invalid", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for relative in GENERATOR_SOURCES:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relative, target)
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "base")
    return root


def test_script_reads_the_same_list_and_computes_the_same_value_as_the_application() -> None:
    assert identity.generator_sources(REPO) == GENERATOR_SOURCES
    files = identity.worktree_files(REPO, GENERATOR_SOURCES)
    assert identity.fingerprint(files)[0] == code_fingerprint(BACKEND_DIR, GENERATOR_SOURCES)[0]


def test_clean_tree_matches_its_commit(clone: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert identity.main([], root=clone) == 0
    assert "CLEAN" in capsys.readouterr().out


def test_modified_tree_is_reported_with_the_changed_file(clone: Path,
                                                         capsys: pytest.CaptureFixture[str]
                                                         ) -> None:
    changed = "apps/backend/src/verity/trust/infrastructure/regulatory/cvm.py"
    (clone / changed).write_text((clone / changed).read_text() + "\n# local\n")
    assert identity.main([], root=clone) == 1
    out = capsys.readouterr().out
    assert f"MODIFIED {changed}" in out and "CLEAN" not in out


def test_manifest_is_compared_with_the_worktree(clone: Path, tmp_path: Path) -> None:
    sha = identity.fingerprint(identity.worktree_files(clone, GENERATOR_SOURCES))[0]
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"generator": {"code_sha256": sha, "commit": "unknown"}}))
    assert identity.main(["--manifest", str(manifest)], root=clone) == 0
    manifest.write_text(json.dumps({"generator": {"code_sha256": "0" * 64}}))
    assert identity.main(["--manifest", str(manifest)], root=clone) == 1


def test_unknown_revision_is_an_error(clone: Path) -> None:
    assert identity.main(["--rev", "nao-existe"], root=clone) == 2
