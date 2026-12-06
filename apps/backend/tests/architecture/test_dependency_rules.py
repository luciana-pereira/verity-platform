"""Regras de dependência DR-01 a DR-06 (docs/architecture/c4.md), verificadas com `ast`.

As regras são escritas por camada e contexto, para valerem também quando novos contextos
chegarem. Hoje existem `verity.shared` e `verity.trust`.
"""

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.support import BACKEND_DIR, SRC_DIR, TRUST_CORE_SRC

FRAMEWORKS = ("fastapi", "starlette", "sqlalchemy", "alembic", "pydantic", "pydantic_settings",
              "uvicorn", "web3", "eth_abi", "eth_account", "cryptography", "nacl", "ada_url",
              "trust_core.ed25519", "Crypto")
NETWORK = ("requests", "httpx", "urllib.request", "http.client", "socket", "aiohttp")
# Raiz de composição: liga infraestrutura às portas; isenta de DR-03 e DR-05.
COMPOSITION_ROOT = "verity.main"
# Somente estes módulos de trust-core podem importar terceiros (Q-DEP-3).
TRUST_CORE_THIRD_PARTY = {"trust_core.ed25519": {"cryptography"}}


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


_OUTER_LAYERS = frozenset({"application", "infrastructure", "presentation"})


def dr01(module: Module) -> list[str]:
    """Domínio e kernel: sem frameworks e sem camadas externas (presentation → application →
    domain), de nenhum contexto, nem a raiz de composição."""
    if _layer(module) not in {"domain", "kernel"}:
        return []
    outward = [i for i in module.imports if i.startswith("verity.")
               and (_OUTER_LAYERS & set(i.split(".")) or i == COMPOSITION_ROOT)]
    return sorted({*_hits(module, FRAMEWORKS), *outward})


def dr02(module: Module) -> list[str]:
    """`application` e `domain` não importam `infrastructure` (D-ARCH-1)."""
    if _layer(module) not in {"application", "domain"}:
        return []
    return sorted(i for i in module.imports if ".infrastructure" in f".{i}")


def dr03(module: Module) -> list[str]:
    if module.name == COMPOSITION_ROOT:
        return []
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
    if _layer(module) == "infrastructure" or module.name == COMPOSITION_ROOT:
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


# ADR-0020: rede só no cliente de saída restrito (allowlist, SSRF, DNS rebinding). Nenhum outro
# módulo do backend, nem domínio, aplicação ou apresentação, pode abrir conexão.
NETWORK_ALLOWED_MODULES = frozenset({
    "verity.trust.infrastructure.regulatory.egress",
    # ADR-0005 (emenda D3) e ADR-0020: leitura somente das redes públicas aprovadas.
    "verity.transaction_intelligence.infrastructure.evm_rpc",
    # ADR-0024 (emenda de 2026-12-06, D-TX-5): adaptador do simulador isolado; https pelo
    # transporte fixado de evm_rpc, http só no loopback em local-dev e test.
    "verity.transaction_intelligence.infrastructure.simulator_client",
    # ADR-0008 e ADR-0020 (emendas de 2026-12-04): único adaptador do provedor de IA (Gemini),
    # usado só pelo resumo explicativo opcional.
    "verity.trust.infrastructure.gemini_summary",
})


def test_backend_makes_no_network_calls_outside_the_egress_client() -> None:
    violations = {m.name: hits for m in SOURCE
                  if m.name not in NETWORK_ALLOWED_MODULES and (hits := _hits(m, NETWORK))}
    assert violations == {}
    assert {m.name for m in SOURCE} >= NETWORK_ALLOWED_MODULES


def test_only_the_egress_client_is_imported_by_the_regulatory_composition() -> None:
    # Domínio e aplicação nunca importam o cliente de saída (DR-02 já impede `infrastructure`).
    importers = {m.name for m in SOURCE
                 if any(i.endswith("regulatory.egress") for i in m.imports)}
    # ADR-0029/0030: RDAP e DNS sobre HTTPS usam o mesmo cliente de saída restrito.
    assert importers == {"verity.trust.infrastructure.regulatory.cvm",
                         "verity.trust.infrastructure.identification.rdap",
                         "verity.trust.infrastructure.identification.doh",
                         "verity.trust.infrastructure.regulatory.bcb",
                         "verity.trust.infrastructure.regulatory.cli"}


def test_trust_core_is_pure() -> None:
    # DR-06: trust-core não importa backend, signer, rede, banco nem framework; terceiros só
    # onde Q-DEP-3 permite.
    modules = _modules(TRUST_CORE_SRC)
    assert {module.name for module in modules} >= {"trust_core.jcs", "trust_core.ed25519"}
    forbidden = (*NETWORK, "fastapi", "starlette", "sqlalchemy", "pydantic", "ada_url",
                 "verity", "signer", "sqlite3")
    for module in modules:
        assert _hits(module, forbidden) == [], module.name
        tops = {name.split(".")[0] for name in module.imports}
        allowed = set(sys.stdlib_module_names) | {"trust_core"} \
            | TRUST_CORE_THIRD_PARTY.get(module.name, set())
        assert tops <= allowed, module.name


def test_trust_core_root_does_not_load_cryptography() -> None:
    init = next(m for m in _modules(TRUST_CORE_SRC) if m.name == "trust_core.__init__")
    assert not any(i.startswith(("trust_core.ed25519", "cryptography")) for i in init.imports)


def test_canonicalization_lives_only_in_trust_core() -> None:
    names = {module.name for module in SOURCE}
    assert not any(name.endswith(".canonical") for name in names)


def test_third_party_crypto_and_url_parsing_stay_in_infrastructure() -> None:
    allowed = {
        "cryptography": set(),
        # ADR-0012/ADR-0013 (emenda de 2026-12-04): verificação dos checkpoints assinados.
        "trust_core.ed25519": {"verity.trust.infrastructure.adapters",
                               "verity.shared.infrastructure.audit_checkpoints"},
        "ada_url": {"verity.trust.infrastructure.url_parser"},
        # D-TX-DEP-1: Keccak-256 só no adaptador; o domínio recebe a função por porta.
        "Crypto": {"verity.transaction_intelligence.infrastructure.keccak"},
    }
    for name, owners in allowed.items():
        users = {m.name for m in SOURCE if _hits(m, (name,))}
        assert users <= owners, name


PRIVATE_KEY_MARKERS = ("Ed25519PrivateKey", "private_bytes", "-----BEGIN PRIVATE KEY",
                       "load_pem_private",
                       "ED25519_PRIVATE_KEY", "private_key_path")


def test_backend_source_never_handles_private_keys() -> None:
    # FR-TR-13, I-TR-12, AC-TR-17: nenhuma operação ou configuração de chave privada.
    for path in sorted(SRC_DIR.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not [m for m in PRIVATE_KEY_MARKERS if m.lower() in text.lower()], path.name


# SDKs de LLM seguem proibidos em todo o backend, inclusive os do Google: o adaptador do Gemini
# usa só a biblioteca padrão (ADR-0020, emenda de 2026-12-04).
LLM_AND_RESOLVERS = ("openai", "anthropic", "transformers", "langchain", "llama_cpp",
                     "google", "vertexai",
                     "dns", "dnspython", "whois", "tldextract")


def test_no_llm_dns_or_network_anywhere_in_backend() -> None:
    # ADR-0008 e design §3.1: extração e verificação sem LLM, DNS nem rede.
    # LLM e resolvedores DNS seguem proibidos em todo o backend; a rede só no cliente de saída.
    violations = {m.name: hits for m in SOURCE if (hits := _hits(m, LLM_AND_RESOLVERS))}
    assert violations == {}
    network = {m.name: hits for m in SOURCE
               if m.name not in NETWORK_ALLOWED_MODULES and (hits := _hits(m, NETWORK))}
    assert network == {}


def test_unicode_data_is_read_only_by_its_adapter() -> None:
    owner = SRC_DIR / "verity" / "trust" / "infrastructure" / "unicode_security.py"
    readers = {path for path in SRC_DIR.rglob("*.py")
               if "unicode_data" in path.read_text(encoding="utf-8")}
    assert readers == {owner}


def test_message_text_is_never_passed_to_loggers() -> None:
    # I-TR-17, T-20: o use case de mensagem só registra o tipo da exceção.
    source = (SRC_DIR / "verity" / "trust" / "application" / "message.py").read_text("utf-8")
    calls = [line.strip() for line in source.splitlines() if "logger." in line]
    assert calls and all("text" not in call for call in calls)


def test_env_example_has_no_private_key_path() -> None:
    # Q-SEC-7.
    env_example = BACKEND_DIR.parents[1] / ".env.example"
    assert "PRIVATE_KEY" not in env_example.read_text(encoding="utf-8")



def _migration_import_allowed(module_name: str, imported: str) -> bool:
    if not imported.startswith("verity.") or imported.startswith("verity.shared."):
        return True
    # Só o ambiente do Alembic importa os ORMs dos contextos, para registrar as tabelas em
    # `Base.metadata`. As migrations em si ficam autocontidas.
    return module_name == "migrations.env" and imported.endswith(".infrastructure.orm")


def test_migrations_only_touch_shared_infrastructure() -> None:
    for module in _modules(BACKEND_DIR / "migrations", "migrations."):
        assert all(_migration_import_allowed(module.name, i)
                   for i in module.imports), module.name


def test_alembic_environment_registers_every_context_orm() -> None:
    env = next(m for m in _modules(BACKEND_DIR / "migrations", "migrations.")
               if m.name == "migrations.env")
    assert {"verity.trust.infrastructure.orm",
            "verity.incident_response.infrastructure.orm"} <= env.imports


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
        ("DR-01", "verity.trust.domain.v", "from trust_core.ed25519 import verify"),
        ("DR-01", "verity.trust.domain.x", "from verity.trust.application.ports import P"),
        ("DR-01", "verity.trust.domain.x", "from ..presentation import api"),
        ("DR-01", "verity.trust.domain.x", "from verity.incident.application import uc"),
        ("DR-01", "verity.shared.kernel.x", "from verity.shared.infrastructure.db import R"),
        ("DR-01", "verity.trust.domain.x", "import verity.main"),
        ("DR-02", "verity.trust.domain.x", "from verity.trust.infrastructure.adapters import a"),
        ("DR-01", "verity.trust.domain.n", "import ada_url"),
        ("DR-03", "verity.incident.application.x", "from verity.trust.infrastructure import a"),
    ],
)
def test_rules_detect_synthetic_violations(rule: str, name: str, source: str) -> None:
    assert RULES[rule](_parse(source, name, Path("synthetic.py")))

def test_trust_and_incident_response_do_not_import_each_other() -> None:
    # ADR-0017: Trust nunca chama Incident Response; a ligação é só o contrato dos eventos.
    trust = {m.name: _hits(m, ("verity.incident_response",))
             for m in SOURCE if m.name.startswith("verity.trust")}
    incident = {m.name: _hits(m, ("verity.trust",))
                for m in SOURCE if m.name.startswith("verity.incident_response")}
    assert [name for name, hits in trust.items() if hits] == []
    assert [name for name, hits in incident.items() if hits] == []
    assert any(m.name.startswith("verity.incident_response") for m in SOURCE)
    assert any(m.name.startswith("verity.trust.infrastructure.incident_events") for m in SOURCE)


def test_the_incident_projection_is_written_only_by_its_consumer() -> None:
    # CN-30: nenhum outro módulo conhece a tabela da projeção.
    writers = {m.name for m in SOURCE
               if "TrustActiveIncidentRow" in m.path.read_text(encoding="utf-8")}
    assert writers == {"verity.trust.infrastructure.orm",
                       "verity.trust.infrastructure.incident_events"}


# ------------------------------------------------- resumo opcional por IA (ADR-0008, emenda)

GEMINI_ADAPTER = "verity.trust.infrastructure.gemini_summary"


def test_only_the_gemini_adapter_knows_the_provider_endpoint_and_credential_header() -> None:
    markers = ("generativelanguage.googleapis.com", "x-goog-api-key", "generateContent")
    owners = {m.name for m in SOURCE
              if any(marker in m.path.read_text(encoding="utf-8") for marker in markers)}
    assert owners == {GEMINI_ADAPTER}


def test_the_summary_domain_and_application_never_touch_network_or_llm_libraries() -> None:
    names = {"verity.trust.domain.evidence_summary", "verity.trust.application.evidence_summary",
             "verity.trust.application.ports", "verity.trust.presentation.summary_api"}
    modules = [m for m in SOURCE if m.name in names]
    assert len(modules) == len(names)
    for module in modules:
        assert _hits(module, NETWORK + LLM_AND_RESOLVERS + ("ssl",)) == [], module.name
        assert not [i for i in module.imports if i.startswith(GEMINI_ADAPTER)], module.name


def test_only_the_composition_root_wires_the_gemini_adapter() -> None:
    importers = {m.name for m in SOURCE if any(i.startswith(GEMINI_ADAPTER) for i in m.imports)}
    assert importers == {COMPOSITION_ROOT}


# ------------------------------------------------- Lina conversacional (ADR-0027)

LINA_ALLOWED_EXTERNAL = frozenset({"verity.trust.application.ports",
                                   "verity.trust.application.evidence_summary"})


def test_lina_chat_reaches_the_provider_only_through_the_existing_port() -> None:
    # Reaproveita a porta e os controles do resumo (ADR-0008); nunca o adaptador, outro
    # contexto, rede, banco ou bibliotecas de LLM. Não lê verificação, risco nem incidentes.
    modules = [m for m in SOURCE if m.name.startswith("verity.lina_chat")]
    assert any(m.name == "verity.lina_chat.application.conversation" for m in modules)
    for module in modules:
        external = {i for i in module.imports if i.startswith("verity.")
                    and not i.startswith(("verity.lina_chat", "verity.shared"))}
        assert external <= LINA_ALLOWED_EXTERNAL, module.name
        assert _hits(module, NETWORK + LLM_AND_RESOLVERS + ("ssl", "sqlalchemy")) == [], \
            module.name


def test_analysis_routes_never_import_the_lina() -> None:
    # Fase 4 (ADR-0027): as rotas de análise só recebem um publicador injetado pela raiz de
    # composição; Trust e Transaction Intelligence não conhecem a Lina.
    importers = {m.name for m in SOURCE if any(i.startswith("verity.lina_chat")
                                               for i in m.imports)}
    assert {name for name in importers if not name.startswith("verity.lina_chat")} == {
        COMPOSITION_ROOT}
