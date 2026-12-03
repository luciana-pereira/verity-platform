"""scripts/registry-check-mode.sh e o uso dele em .github/workflows/registry-monitor.yml.
O modo `candidate` (que exige renovação) só vale para PR que altera o registro; mudanças só no
script ou no workflow não podem provocar NOT_RENEWED. Repositórios Git temporários, sem rede."""
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.support import BACKEND_DIR

REPO = BACKEND_DIR.parents[1]
SCRIPT = REPO / "scripts" / "registry-check-mode.sh"
WORKFLOW = (REPO / ".github" / "workflows" / "registry-monitor.yml").read_text("utf-8")
GIT = shutil.which("git") or "git"
BASH = shutil.which("bash") or "bash"
REGISTRY = Path("deploy/registry/registry.json")


def git(repo: Path, *args: str) -> str:
    return subprocess.run([GIT, "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                           "-c", "commit.gpgsign=false", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def write(repo: Path, relative: Path | str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Base `master` com registro e script; `origin/master` simulado como no checkout do CI."""
    git(tmp_path, "init", "-q", "-b", "master")
    write(tmp_path, REGISTRY, '{"payload": {"sequence": 2}}\n')
    write(tmp_path, "scripts/check-registry.py", "# v1\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/master", "HEAD")
    git(tmp_path, "switch", "-q", "-c", "feature")
    return tmp_path


def mode(repo: Path, *args: str) -> str:
    result = subprocess.run([BASH, str(SCRIPT), *args], cwd=repo / "deploy", check=True,
                            capture_output=True, text=True)
    return result.stdout.strip()


def commit(repo: Path, relative: Path | str, text: str) -> None:
    write(repo, relative, text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"change {relative}")


def test_a_pr_that_only_changes_the_script_is_not_a_candidate(repo: Path) -> None:
    commit(repo, "scripts/check-registry.py", "# v2\n")
    assert mode(repo, "pull_request", "master") == "document"


def test_a_pr_that_only_changes_the_workflow_is_not_a_candidate(repo: Path) -> None:
    commit(repo, ".github/workflows/registry-monitor.yml", "name: x\n")
    assert mode(repo, "pull_request", "master") == "document"


def test_a_pr_that_changes_the_registry_is_a_candidate(repo: Path) -> None:
    commit(repo, REGISTRY, '{"payload": {"sequence": 3}}\n')
    assert mode(repo, "pull_request", "master") == "candidate"


def test_a_registry_change_mixed_with_other_files_is_still_a_candidate(repo: Path) -> None:
    write(repo, "scripts/check-registry.py", "# v2\n")
    commit(repo, REGISTRY, '{"payload": {"sequence": 3}}\n')
    assert mode(repo, "pull_request", "master") == "candidate"


def test_other_files_under_deploy_registry_do_not_make_a_candidate(repo: Path) -> None:
    commit(repo, "deploy/registry/registry-template.json", "{}\n")
    assert mode(repo, "pull_request", "master") == "document"


def test_without_a_comparable_base_the_mode_is_the_strictest(repo: Path) -> None:
    assert mode(repo, "pull_request", "branch-que-nao-existe") == "candidate"
    assert mode(repo, "pull_request", "") == "candidate"
    assert mode(repo, "pull_request") == "candidate"


@pytest.mark.parametrize(("event", "expected"), [
    ("push", "document"), ("schedule", "published"), ("workflow_dispatch", "published"),
    ("evento-desconhecido", "candidate"), ("", "candidate"),
])
def test_other_events(repo: Path, event: str, expected: str) -> None:
    assert mode(repo, event, "master") == expected


def test_outside_a_git_repository_the_mode_is_the_strictest(tmp_path: Path) -> None:
    result = subprocess.run([BASH, str(SCRIPT), "pull_request", "master"], cwd=tmp_path,
                            check=True, capture_output=True, text=True,
                            env={"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp_path)})
    assert result.stdout.strip() == "candidate"


def test_the_workflow_takes_candidate_mode_only_from_the_script() -> None:
    step = WORKFLOW.split("- name: Verifica o registro", 1)[1].split("- uses:", 1)[0]
    assert 'mode="$(bash ../../scripts/registry-check-mode.sh "$EVENT" "$BASE_REF")"' in step
    assert "BASE_REF: ${{ github.base_ref }}" in step
    assert step.count("--candidate") == 1
    assert "candidate) args+=(--candidate) ;;" in step
    assert "pull_request) args+=(--candidate)" not in WORKFLOW
    assert "published) args+=(--public-url" in step
    assert '*) echo "::error::modo desconhecido' in step


def test_the_workflow_keeps_minimal_permissions_and_no_secrets() -> None:
    assert "permissions:\n  contents: read\n" in WORKFLOW
    assert "secrets." not in WORKFLOW
    assert "write" not in "\n".join(line for line in WORKFLOW.splitlines()
                                    if not line.lstrip().startswith("#")).replace(
        "GITHUB_STEP_SUMMARY", "")
    assert "fetch-depth: 0" in WORKFLOW and "persist-credentials: false" in WORKFLOW


def test_the_workflow_requests_warn_only_in_document_mode() -> None:
    step = WORKFLOW.split("- name: Verifica o registro", 1)[1].split("- uses:", 1)[0]
    assert WORKFLOW.count("--expiry-policy") == 1
    document = step.split("document)", 1)[1].split(";;", 1)[0]
    # warn só no PR sem mudança no registro; o push (publicação) segue a política padrão `fail`.
    assert 'if [[ "$EVENT" == "pull_request" ]]; then args+=(--expiry-policy warn); fi' \
        in document
    for other in ("candidate)", "published)"):
        branch = step.split(other, 1)[1].split(";;", 1)[0]
        assert "--expiry-policy" not in branch

