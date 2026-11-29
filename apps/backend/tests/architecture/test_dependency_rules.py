"""Regras de dependência DR-01 a DR-06 (docs/architecture/c4.md), verificadas com `ast`.

As regras são escritas por camada e contexto, para valerem também quando os contextos
chegarem nas próximas fatias. Por enquanto só existe `verity.shared`.
"""

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.support import BACKEND_DIR, SRC_DIR, TRUST_CORE_SRC

FRAMEWORKS = ("fastapi", "starlette", "sqlalchemy", "alembic", "pydantic", "pydantic_settings",
              "uvicorn", "web3", "eth_abi", "eth_account", "cryptography", "nacl")
NETWORK = ("requests", "httpx", "urllib.request", "http.client", "socket", "aiohttp")


@dataclass(frozen=True)
class Module:
    name: str
    path: Path
    imports: frozenset[str]

    @property
    def parts(self) -> tuple[str, ...]:
        return tuple(self.name.split("."))


def _imports(tree: ast.AST, module_name: str) -> frozenset[str]:
    found: set[str] = set()
    package = module_name.rsplit(".", 1)[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                found.add(".".join([*base, node.module] if node.module else base))
            elif node.module:
                found.add(node.module)
    return frozenset(found)


def _parse(source: str, name: str, path: Path) -> Module:
    return Module(name, path, _imports(ast.parse(source), name))


def _modules(root: Path, prefix: str = "") -> list[Module]:
    modules = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).with_suffix("")
        name = prefix + ".".join(relative.parts)
        modules.append(_parse(path.read_text(encoding="utf-8"), name, path))
    return modules


def _hits(module: Module, forbidden: tuple[str, ...]) -> list[str]:
    return sorted(i for i in module.imports
                  if any(i == f or i.startswith(f + ".") for f in forbidden))


def _context(module: Module) -> str | None:
    return module.parts[1] if len(module.parts) > 2 and module.parts[0] == "verity" else None


def _layer(module: Module) -> str | None:
    for layer in ("domain", "application", "infrastructure", "presentation", "kernel"):
        if layer in module.parts:
            return layer
    return None


def dr01(module: Module) -> list[str]:
    return _hits(module, FRAMEWORKS) if _layer(module) in {"domain", "kernel"} else []


def dr02(module: Module) -> list[str]:
    if _layer(module) != "application":
        return []
    return sorted(i for i in module.imports if ".infrastructure" in f".{i}")


def dr03(module: Module) -> list[str]:
    own = _context(module)
    bad = []
    for name in module.imports:
        parts = name.split(".")
        if len(parts) > 2 and parts[0] == "verity" and parts[1] not in {own, "shared"} \
                and ("domain" in parts or "infrastructure" in parts):
            bad.append(name)
    return sorted(bad)


def dr04(module: Module) -> list[str]:
    if _context(module) != "shared":
        return []
    return sorted(i for i in module.imports if i.startswith("verity.")
                  and i.split(".")[1] not in {"shared"})


def dr05(module: Module) -> list[str]:
    if _layer(module) == "infrastructure":
        return []
    orm = tuple(i for i in module.imports if i == "sqlalchemy" or i.startswith("sqlalchemy."))
    rows = tuple(i for i in module.imports if i.endswith(".infrastructure.db"))
    return sorted(orm + rows)


def dr06(module: Module) -> list[str]:
    return _hits(module, ("signer",))


RULES = {"DR-01": dr01, "DR-02": dr02, "DR-03": dr03, "DR-04": dr04, "DR-05": dr05,
         "DR-06": dr06}
SOURCE = _modules(SRC_DIR)


def test_source_tree_is_scanned() -> None:
    names = {module.name for module in SOURCE}
    assert {"verity.main", "verity.shared.kernel.audit", "verity.shared.infrastructure.db"} <= names


@pytest.mark.parametrize("rule", sorted(RULES))
def test_backend_respects_rule(rule: str) -> None:
    violations = {m.name: hits for m in SOURCE if (hits := RULES[rule](m))}
    assert violations == {}


def test_backend_makes_no_network_calls() -> None:
    violations = {m.name: hits for m in SOURCE if (hits := _hits(m, NETWORK))}
    assert violations == {}


def test_trust_core_is_pure_standard_library() -> None:
    # DR-06: trust-core não importa backend, signer, rede, banco nem framework.
    modules = _modules(TRUST_CORE_SRC)
    assert {module.name for module in modules} >= {"trust_core.jcs"}
    forbidden = (*FRAMEWORKS, *NETWORK, "verity", "signer", "sqlite3")
    for module in modules:
        assert _hits(module, forbidden) == [], module.name
        tops = {name.split(".")[0] for name in module.imports}
        assert tops <= set(sys.stdlib_module_names) | {"trust_core"}, module.name


def test_canonicalization_lives_only_in_trust_core() -> None:
    names = {module.name for module in SOURCE}
    assert not any(name.endswith(".canonical") for name in names)
    users = {m.name for m in SOURCE if any(i.startswith("trust_core") for i in m.imports)}
    assert users <= {m.name for m in SOURCE if _layer(m) in {"kernel", "domain"}}


def test_migrations_only_touch_shared_infrastructure() -> None:
    for module in _modules(BACKEND_DIR / "migrations", "migrations."):
        assert all(not i.startswith("verity.") or i.startswith("verity.shared.")
                   for i in module.imports), module.name


@pytest.mark.parametrize(
    ("rule", "name", "source"),
    [
        ("DR-01", "verity.trust.domain.key", "from sqlalchemy import select"),
        ("DR-01", "verity.shared.kernel.x", "import fastapi"),
        ("DR-02", "verity.trust.application.revoke", "from ..infrastructure import repo"),
        ("DR-03", "verity.trust.application.q", "from verity.incident.domain import Incident"),
        ("DR-04", "verity.shared.kernel.x", "from verity.trust.application import api"),
        ("DR-05", "verity.trust.presentation.api", "from verity.shared.infrastructure.db import X"),
        ("DR-06", "verity.trust.application.s", "import signer.cli"),
    ],
)
def test_rules_detect_synthetic_violations(rule: str, name: str, source: str) -> None:
    assert RULES[rule](_parse(source, name, Path("synthetic.py")))
