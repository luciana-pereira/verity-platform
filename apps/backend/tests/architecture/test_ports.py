"""Regras de portas (DR-02, D-ARCH-1).

- `<contexto>/domain/ports.py`: só biblioteca padrão e o próprio domínio; só declara
  `Protocol`, `dataclass(frozen=True)` ou exceção; cada `Protocol` tem consumidor no domínio.
- `<contexto>/application/ports.py`: cada `Protocol` tem consumidor na aplicação.
"""

import ast
import sys
from pathlib import Path

import pytest

from tests.support import SRC_DIR

_EXCEPTION_BASES = frozenset({"Exception", "ValueError", "RuntimeError", "LookupError"})


def _protocols(tree: ast.Module) -> set[str]:
    return {node.name for node in tree.body if isinstance(node, ast.ClassDef)
            and any(isinstance(b, ast.Name) and b.id == "Protocol" for b in node.bases)}


def _is_frozen_dataclass(node: ast.ClassDef) -> bool:
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name) \
                and decorator.func.id == "dataclass":
            return any(k.arg == "frozen" and isinstance(k.value, ast.Constant)
                       and k.value.value is True for k in decorator.keywords)
    return False


def purity_problems(source: str, domain_package: str) -> list[str]:
    """Problemas de um `domain/ports.py`: imports externos ou declarações que não são contrato."""
    tree = ast.parse(source)
    problems = []
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or ""]
            for name in names:
                top = name.split(".")[0]
                if not (top in sys.stdlib_module_names or name.startswith(domain_package)):
                    problems.append(f"import {name}")
        elif isinstance(node, ast.ClassDef):
            bases = {b.id for b in node.bases if isinstance(b, ast.Name)}
            if not ("Protocol" in bases or bases & _EXCEPTION_BASES
                    or _is_frozen_dataclass(node)):
                problems.append(f"class {node.name} is not a contract")
        elif not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            problems.append(f"statement at line {node.lineno}")
    return problems


def unused_ports(ports_source: str, consumer_sources: list[str]) -> set[str]:
    """`Protocol`s declarados sem nenhum consumidor nos módulos informados."""
    used: set[str] = set()
    for source in consumer_sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.alias):
                used.add(node.asname or node.name.rsplit(".", 1)[-1])
    return _protocols(ast.parse(ports_source)) - used


def _context_dirs() -> list[Path]:
    return sorted(p for p in (SRC_DIR / "verity").iterdir()
                  if p.is_dir() and p.name not in {"shared", "__pycache__"})


def _layer_sources(context: Path, layer: str) -> list[str]:
    return [path.read_text("utf-8") for path in sorted((context / layer).rglob("*.py"))
            if path.name != "ports.py"]


DOMAIN_PORTS = sorted(SRC_DIR.glob("verity/*/domain/ports.py"))
APPLICATION_PORTS = sorted(SRC_DIR.glob("verity/*/application/ports.py"))


def test_port_modules_are_visited() -> None:
    names = {p.relative_to(SRC_DIR).as_posix() for p in DOMAIN_PORTS + APPLICATION_PORTS}
    assert {"verity/trust/domain/ports.py", "verity/trust/application/ports.py"} <= names
    trust = SRC_DIR / "verity" / "trust"
    assert _protocols(ast.parse((trust / "domain" / "ports.py").read_text("utf-8"))) == {
        "UrlParserPort", "UnicodeSecurityPort", "SignatureVerifierPort",
        "Keccak256Port"}  # D-2B-7 revisada: EIP-55 de carteiras
    assert len(_protocols(ast.parse((trust / "application" / "ports.py").read_text("utf-8")))) >= 4


@pytest.mark.parametrize("path", DOMAIN_PORTS, ids=lambda p: p.parent.parent.name)
def test_domain_ports_are_pure_contracts(path: Path) -> None:
    package = f"verity.{path.parent.parent.name}.domain"
    assert purity_problems(path.read_text("utf-8"), package) == []


@pytest.mark.parametrize("path", DOMAIN_PORTS, ids=lambda p: p.parent.parent.name)
def test_every_domain_port_has_a_domain_consumer(path: Path) -> None:
    sources = _layer_sources(path.parent.parent, "domain")
    assert sources
    assert unused_ports(path.read_text("utf-8"), sources) == set()


@pytest.mark.parametrize("path", APPLICATION_PORTS, ids=lambda p: p.parent.parent.name)
def test_every_application_port_has_an_application_consumer(path: Path) -> None:
    sources = _layer_sources(path.parent.parent, "application")
    assert sources
    assert unused_ports(path.read_text("utf-8"), sources) == set()


def test_no_protocol_is_declared_outside_ports_modules() -> None:
    # Contratos ficam em ports.py (ou no Shared Kernel); evita portas espalhadas em serviços.
    offenders = []
    for context in _context_dirs():
        for path in sorted(context.rglob("*.py")):
            if path.name != "ports.py" and _protocols(ast.parse(path.read_text("utf-8"))):
                offenders.append(path.relative_to(SRC_DIR).as_posix())
    assert offenders == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import ada_url\n", ["import ada_url"]),
        ("from verity.trust.application.ports import X\n",
         ["import verity.trust.application.ports"]),
        ("from verity.trust.infrastructure.url_parser import AdaUrlParser\n",
         ["import verity.trust.infrastructure.url_parser"]),
        ("class Impl:\n    def parse(self) -> None: ...\n", ["class Impl is not a contract"]),
        ("from dataclasses import dataclass\n@dataclass\nclass Mutable:\n    x: int\n",
         ["class Mutable is not a contract"]),
        ("CACHE = {}\n", ["statement at line 1"]),
    ],
)
def test_purity_rule_detects_synthetic_violations(source: str, expected: list[str]) -> None:
    assert purity_problems(source, "verity.trust.domain") == expected


def test_purity_rule_accepts_contracts() -> None:
    source = ('"""doc"""\nfrom dataclasses import dataclass\nfrom typing import Protocol\n'
              "from verity.trust.domain.model import ChannelType\n"
              "class E(ValueError):\n    pass\n"
              "@dataclass(frozen=True)\nclass D:\n    x: int\n"
              "class P(Protocol):\n    def f(self) -> None: ...\n")
    assert purity_problems(source, "verity.trust.domain") == []


def test_consumer_rule_detects_synthetic_unused_port() -> None:
    ports = ("from typing import Protocol\nclass UsedPort(Protocol): ...\n"
             "class OrphanPort(Protocol): ...\n")
    consumer = "from verity.x.domain.ports import UsedPort\ndef f(p: UsedPort) -> None: ...\n"
    assert unused_ports(ports, [consumer]) == {"OrphanPort"}
    assert unused_ports(ports, []) == {"UsedPort", "OrphanPort"}
