"""scripts/scan-secrets.py: detecta segredos reais sem alarmar com marcadores e exemplos (SC-24).

Os segredos de teste são montados em tempo de execução, em repositórios Git temporários, para
que este arquivo não contenha nenhum valor que a própria varredura recusaria.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.support import BACKEND_DIR

REPO = BACKEND_DIR.parents[1]
SCRIPT = REPO / "scripts" / "scan-secrets.py"
GIT = shutil.which("git") or "git"

PEM_HEADER = "-----BEGIN " + "PRIVATE KEY-----"
PEM_FOOTER = "-----END " + "PRIVATE KEY-----"
PEM_BODY = "MC4CAQAwBQYDK2VwBCIEI" + "A" * 30
GITHUB_TOKEN = "ghp_" + "a1B2" * 10
AWS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
DB_PASSWORD = "S3cr3t" + "Pass99"
LITERAL = "q" * 20


class Repo:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
        self.git("init", "-q")

    def git(self, *args: str) -> None:
        subprocess.run([GIT, "-C", str(self.path), *args], check=True, env=self.env,
                       capture_output=True)

    def write(self, name: str, text: str) -> None:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, message: str = "c") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def scan(self, *flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.path), *flags],
                              capture_output=True, text=True, check=False)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


def test_a_clean_repository_passes(repo: Repo) -> None:
    repo.write("README.md", "Nada de segredos aqui.\n")
    repo.commit()
    result = repo.scan()
    assert result.returncode == 0 and "nenhum achado" in result.stdout


@pytest.mark.parametrize(
    ("name", "content", "rule"),
    [
        ("keys/service.txt", f"{PEM_HEADER}\n{PEM_BODY}\n{PEM_FOOTER}\n",
         "chave-privada-com-corpo"),
        ("src/config.py", f'token = "{GITHUB_TOKEN}"\n', "github-token"),
        ("deploy/aws.txt", f"id: {AWS_KEY}\n", "aws-access-key-id"),
        ("src/db.py", f'URL = "postgresql://app:{DB_PASSWORD}@db.internal:5432/x"\n',
         "url-com-senha"),
        ("src/settings.py", f'api_key = "{LITERAL}"\n', "segredo-literal"),
    ],
)
def test_real_looking_secrets_are_found_without_printing_them(
    repo: Repo, name: str, content: str, rule: str,
) -> None:
    repo.write(name, content)
    repo.commit()
    result = repo.scan()
    assert result.returncode == 1
    assert rule in result.stderr and name in result.stderr
    for secret in (PEM_BODY, GITHUB_TOKEN, AWS_KEY, DB_PASSWORD, LITERAL):
        assert secret not in result.stderr  # só 4 caracteres e o tamanho


@pytest.mark.parametrize(
    "name",
    [".env", ".env.production", "keys/registry-private.pem", "id_ed25519", "data/app.db",
     "credentials.json", "deploy/server.key"],
)
def test_files_that_must_never_be_versioned_are_found(repo: Repo, name: str) -> None:
    repo.write(name, "x\n")
    repo.commit()
    result = repo.scan()
    assert result.returncode == 1 and "arquivo-que-nao-deve-ser-versionado" in result.stderr


def test_the_example_env_file_and_public_data_are_allowed(repo: Repo) -> None:
    repo.write(".env.example", "DATABASE_URL=sqlite:///./data/verity.db\n")
    repo.write("anchors.json", '{"public_key": "abc"}\n')
    repo.commit()
    assert repo.scan().returncode == 0


def test_mentions_and_placeholders_are_not_secrets(repo: Repo) -> None:
    repo.write("src/logging.py",
               'PATTERN = r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END|$)"\n'
               "# a regra remove um bloco -----BEGIN PRIVATE KEY----- dos logs\n")
    repo.write("README.md",
               "DATABASE_URL=postgresql://usuario:senha@host:5432/verity\n"
               'password = "<defina-pelo-painel>"\n'
               'secret = "${SECRET_FROM_ENV_VARIABLE}"\n')
    repo.commit()
    assert repo.scan().returncode == 0


def test_synthetic_test_data_may_use_urls_and_literals_but_never_real_tokens(repo: Repo) -> None:
    repo.write("apps/backend/tests/test_x.py",
               f'URL = "postgresql://verity:{DB_PASSWORD}@127.0.0.1:1/verity"\n'
               f'password = "{LITERAL}"\n')
    repo.commit()
    assert repo.scan().returncode == 0  # dado sintético de teste
    repo.write("apps/backend/tests/test_y.py", f'token = "{GITHUB_TOKEN}"\n')
    repo.commit()
    result = repo.scan()
    assert result.returncode == 1 and "github-token" in result.stderr


def test_history_finds_a_secret_that_was_already_removed(repo: Repo) -> None:
    repo.write("src/old.py", f'token = "{GITHUB_TOKEN}"\n')
    repo.commit("add")
    repo.write("src/old.py", "token = None\n")
    repo.commit("remove")
    assert repo.scan().returncode == 0  # a árvore atual está limpa
    result = repo.scan("--history")  # mas o segredo continua no histórico
    assert result.returncode == 1 and "github-token" in result.stderr
    assert GITHUB_TOKEN not in result.stderr


def test_history_also_flags_forbidden_files_deleted_later(repo: Repo) -> None:
    repo.write(".env", "A=1\n")
    repo.commit("add env")
    repo.git("rm", "-q", ".env")
    repo.commit("remove env")
    assert repo.scan().returncode == 0
    result = repo.scan("--history")
    assert result.returncode == 1 and ".env" in result.stderr


def test_untracked_files_that_would_be_committed_are_scanned_too(repo: Repo) -> None:
    repo.write("README.md", "ok\n")
    repo.commit()
    repo.write("novo.py", f'token = "{GITHUB_TOKEN}"\n')  # ainda não commitado
    assert repo.scan().returncode == 1


# --------------------------------------------------------------- leitura segura (path traversal)

def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("scan_secrets", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def scanner() -> ModuleType:
    return _module()


@pytest.fixture
def outside(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Arquivo fora de qualquer repositório do teste, com um segredo que nunca pode ser lido."""
    directory = tmp_path_factory.mktemp("fora-do-repositorio")
    secret = directory / "segredo.txt"
    secret.write_text(f'token = "{GITHUB_TOKEN}"\n', encoding="utf-8")
    return secret


@pytest.fixture
def repo_root(tmp_path: Path, scanner: ModuleType) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    resolved: Path = scanner.repository_root(str(root))
    return resolved


def test_safe_read_reads_a_normal_file(scanner: ModuleType, repo_root: Path) -> None:
    (repo_root / "dir").mkdir()
    (repo_root / "dir" / "a.txt").write_bytes(b"conteudo")
    assert scanner.safe_read(repo_root, "dir/a.txt") == b"conteudo"


def test_safe_read_never_follows_an_internal_symlink(scanner: ModuleType, repo_root: Path) -> None:
    (repo_root / "alvo.txt").write_bytes(b"interno")
    (repo_root / "link.txt").symlink_to(repo_root / "alvo.txt")
    assert scanner.safe_read(repo_root, "link.txt") is None
    assert scanner.safe_read(repo_root, "alvo.txt") == b"interno"  # o alvo é lido por si


def test_safe_read_never_follows_an_external_symlink(
    scanner: ModuleType, repo_root: Path, outside: Path,
) -> None:
    (repo_root / "link.txt").symlink_to(outside)
    (repo_root / "pasta").symlink_to(outside.parent, target_is_directory=True)
    assert scanner.safe_read(repo_root, "link.txt") is None
    assert scanner.safe_read(repo_root, "pasta/segredo.txt") is None  # link no meio do caminho


@pytest.mark.parametrize(
    "path",
    ["../segredo.txt", "a/../../segredo.txt", "../../../../etc/passwd",
     "/etc/passwd", "", "dir/..", "x\x00y", "nao-existe.txt"],
)
def test_safe_read_rejects_malicious_or_missing_paths(
    scanner: ModuleType, repo_root: Path, path: str,
) -> None:
    (repo_root.parent / "segredo.txt").write_text(f"{GITHUB_TOKEN}\n", encoding="utf-8")
    assert scanner.safe_read(repo_root, path) is None


def test_safe_read_rejects_what_is_not_a_regular_file(scanner: ModuleType, repo_root: Path) -> None:
    (repo_root / "pasta").mkdir()
    assert scanner.safe_read(repo_root, "pasta") is None


def test_a_tracked_symlink_to_an_external_secret_is_not_read(
    repo: Repo, outside: Path,
) -> None:
    repo.write("README.md", "ok\n")
    (repo.path / "link-externo.txt").symlink_to(outside)
    repo.commit()  # o git versiona o link, não o conteúdo do alvo
    result = repo.scan()
    assert result.returncode == 0, result.stderr  # o segredo do alvo externo não é lido
    assert GITHUB_TOKEN not in result.stdout + result.stderr


def test_an_internal_symlink_is_not_read_twice_but_its_target_is_scanned(repo: Repo) -> None:
    repo.write("src/config.py", f'token = "{GITHUB_TOKEN}"\n')
    (repo.path / "atalho.py").symlink_to(repo.path / "src" / "config.py")
    repo.commit()
    result = repo.scan()
    assert result.returncode == 1
    assert "src/config.py" in result.stderr
    assert "atalho.py" not in result.stderr  # o link não é seguido


def test_a_symlink_named_like_a_forbidden_file_is_still_flagged_by_name(
    repo: Repo, outside: Path,
) -> None:
    (repo.path / ".env").symlink_to(outside)
    repo.commit()
    result = repo.scan()
    assert result.returncode == 1 and "arquivo-que-nao-deve-ser-versionado" in result.stderr
    assert GITHUB_TOKEN not in result.stderr


@pytest.mark.parametrize("root", ["--help", "/caminho/que/nao/existe"])
def test_an_invalid_root_is_rejected_before_running_git(tmp_path: Path, root: str) -> None:
    result = subprocess.run([sys.executable, str(SCRIPT), f"--root={root}"],
                            capture_output=True, text=True, check=False, cwd=tmp_path)
    assert result.returncode != 0
    assert "--root precisa ser um diretório existente" in result.stderr


def test_the_history_scan_still_works_on_this_repository() -> None:
    result = subprocess.run([sys.executable, str(SCRIPT), "--history"], capture_output=True,
                            text=True, check=False, cwd=REPO)
    assert result.returncode == 0, result.stderr


def test_this_repository_is_clean_now() -> None:
    result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True,
                            check=False, cwd=REPO)
    assert result.returncode == 0, result.stderr
