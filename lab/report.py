"""Relatório do laboratório D-10 a partir dos resultados JUnit do workflow `security-lab.yml`.
Só biblioteca padrão. Não inventa resultado: requisito sem teste executado aparece como
"não executado"; teste ausente do JUnit aparece como "sem resultado".
Uso: python3 lab/report.py <diretório com *.xml> <saída.md>

Os dois caminhos só são aceitos dentro do repositório ou de RUNNER_TEMP, depois de resolvidos
(`..`, caminho absoluto e links simbólicos); cada XML lido também precisa estar, depois de
resolvido, dentro do diretório informado.
"""
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

# Requisito -> trechos do nome do teste (classname::name) que o cobrem. A rastreabilidade
# completa (pré-condições, correção, evidência) está em docs/security/d10-lab-test-matrix.md.
REQUIREMENTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("D10-SEC-00", "Isolamento e guarda de alvo do laboratório",
     ("test_lab_guard",)),
    ("D10-SEC-01", "Autenticação e bypass de autenticação (LAB-001 no alvo; API sem autenticação "
     "nunca publicada na VERITY)",
     ("test_lab_001", "test_the_admin_api_is_not_mounted_unless_explicitly_enabled",
      "test_the_application_refuses_to_start_publicly_with_the_unauthenticated_admin_api",
      "test_incident_admin_api_cannot_be_enabled_in_the_public_demo")),
    ("D10-SEC-02", "SQL injection (LAB-001 no alvo; regressão na VERITY)",
     ("test_lab_001", "test_sql_injection_regression")),
    ("D10-SEC-03", "Validação de entrada e saída (LAB-002 no alvo; limites e escape na VERITY)",
     ("test_lab_002", "xss_regression", "test_a_declared_oversized_body_gets_413",
      "test_an_oversized_chunked_body_without_content_length_gets_413")),
    ("D10-SEC-04", "Rate limiting (só na VERITY; sem teste no alvo)",
     ("test_the_31st_verification_in_a_minute_gets_429",
      "test_a_forged_forwarded_header_cannot_evade_the_limit_without_a_trusted_proxy",
      "test_behind_the_render_edge_new_connections_and_forged_headers_do_not_evade_the_limit")),
    ("D10-SEC-05", "Proteção de segredos (só na VERITY; sem teste no alvo)",
     ("test_scan_secrets", "test_secrets_in_message_are_redacted",
      "test_private_key_path_is_never_loaded", "secret-scan")),
    ("D10-SEC-06", "Tratamento seguro de erros (só na VERITY; sem teste no alvo)",
     ("test_an_unexpected_error_returns_a_generic_500_without_internals",
      "test_the_429_response_is_consistent_and_does_not_leak",
      "test_the_state_store_reports_database_failures_without_leaking_them")),
)


@dataclass(frozen=True)
class Case:
    suite: str
    name: str
    outcome: str  # passed, failed, error, skipped
    seconds: float

    @property
    def key(self) -> str:
        return f"{self.suite}::{self.name}"


REPO = Path(__file__).resolve().parents[1]


class UnsafePathError(ValueError):
    """Caminho vazio, com byte nulo, fora dos diretórios autorizados ou com alvo inseguro."""


def allowed_roots() -> tuple[str, ...]:
    """Onde o relatório lê e grava: o repositório e, no GitHub Actions, RUNNER_TEMP."""
    roots = [os.fspath(REPO)]
    runner_temp = os.environ.get("RUNNER_TEMP")
    if runner_temp:
        roots.append(runner_temp)
    return tuple(os.path.realpath(root) for root in roots if os.path.isdir(root))


def _inside(path: str, roots: tuple[str, ...]) -> bool:
    return any(os.path.commonpath([root, path]) == root for root in roots)


def _text(raw: str | os.PathLike[str]) -> str:
    text = os.fspath(raw)
    if not text or "\x00" in text:
        raise UnsafePathError("caminho vazio ou inválido")
    return text


def safe_input_dir(raw: str | os.PathLike[str], roots: tuple[str, ...]) -> Path:
    real = os.path.realpath(_text(raw))  # resolve `..` e links simbólicos
    if not _inside(real, roots):
        raise UnsafePathError("diretório de evidências fora dos diretórios autorizados")
    if not os.path.isdir(real):
        raise UnsafePathError("diretório de evidências inexistente")
    return Path(real)


def safe_output_file(raw: str | os.PathLike[str], roots: tuple[str, ...]) -> Path:
    absolute = os.path.abspath(_text(raw))
    name = os.path.basename(absolute)
    if name in ("", ".", ".."):
        raise UnsafePathError("nome de arquivo inválido")
    parent = os.path.realpath(os.path.dirname(absolute))
    if not os.path.isdir(parent) or not _inside(parent, roots):
        raise UnsafePathError("diretório de saída fora dos diretórios autorizados")
    target = os.path.join(parent, name)
    if os.path.lexists(target) and (os.path.islink(target) or not os.path.isfile(target)):
        raise UnsafePathError("o destino não pode ser link simbólico nem diretório")
    return Path(target)


def write_text_safely(path: Path, text: str) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    descriptor = os.open(path, flags, 0o644)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)


def evidence_files(directory: Path) -> list[Path]:
    """XMLs do diretório já validado. Um arquivo (ou link) que resolva para fora dele recusa o
    relatório inteiro: evidência fora do lugar não é lida nem ignorada em silêncio."""
    base = (os.path.realpath(directory),)
    files: list[Path] = []
    for candidate in sorted(directory.glob("**/*.xml")):
        real = os.path.realpath(candidate)
        if not _inside(real, base) or not os.path.isfile(real):
            raise UnsafePathError(f"evidência fora do diretório informado: {candidate.name}")
        files.append(Path(real))
    return files


def read_cases(directory: Path) -> list[Case]:
    """Só recebe diretórios já validados por `safe_input_dir`."""
    cases: list[Case] = []
    for path in evidence_files(directory):
        root = ET.parse(path).getroot()  # noqa: S314 - XML gerado pelo próprio workflow
        for case in root.iter("testcase"):
            if case.find("failure") is not None:
                outcome = "failed"
            elif case.find("error") is not None:
                outcome = "error"
            elif case.find("skipped") is not None:
                outcome = "skipped"
            else:
                outcome = "passed"
            suite = case.get("classname") or path.stem
            cases.append(Case(f"{path.stem}:{suite}", case.get("name", "?"), outcome,
                              float(case.get("time") or 0)))
    return cases


def render(cases: list[Case]) -> str:
    lines = ["# Relatório do laboratório D-10", "",
             "Gerado pelo workflow `security-lab.yml`. Alvo único: o Juice Shop isolado que o "
             "próprio workflow cria (rede `internal`, sem portas publicadas). Regressões: testes "
             "da VERITY, sem rede externa.", ""]
    totals = {o: sum(c.outcome == o for c in cases) for o in ("passed", "failed", "error",
                                                             "skipped")}
    lines += [f"Total: {len(cases)} casos; aprovados {totals['passed']}, falhas "
              f"{totals['failed']}, erros {totals['error']}, ignorados {totals['skipped']}.", "",
              "| Requisito | Descrição | Casos | Resultado |", "|---|---|---|---|"]
    for req_id, description, needles in REQUIREMENTS:
        matched = [c for c in cases if any(n in c.key for n in needles)]
        if not matched:
            result = "não executado"
        elif all(c.outcome == "passed" for c in matched):
            result = "aprovado"
        elif any(c.outcome in ("failed", "error") for c in matched):
            result = "**falhou**"
        else:
            result = "parcial (há ignorados)"
        lines.append(f"| {req_id} | {description} | {len(matched)} | {result} |")
    lines += ["", "## Casos", "", "| Suíte | Teste | Resultado | Tempo (s) |", "|---|---|---|---|"]
    lines += [f"| `{c.suite}` | `{c.name}` | {c.outcome} | {c.seconds:.2f} |" for c in cases]
    lines += ["", "Leitura: no alvo (`test_lab_001`, `test_lab_002`), *aprovado* significa que a "
              "falha conhecida do Juice Shop foi **reproduzida**; nas regressões da VERITY, que a "
              "defesa equivalente funcionou. O código do Juice Shop não é corrigido (é de "
              "terceiros); a correção é a defesa da VERITY. Ver "
              "`docs/security/d10-lab-test-matrix.md`.", ""]
    return "\n".join(lines)


def main(argv: list[str], roots: tuple[str, ...] | None = None) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    roots = allowed_roots() if roots is None else tuple(os.path.realpath(r) for r in roots)
    try:
        evidence = safe_input_dir(argv[1], roots)
        output = safe_output_file(argv[2], roots)
        cases = read_cases(evidence)
    except UnsafePathError as error:
        print(f"erro: caminho recusado ({error})", file=sys.stderr)
        return 2
    write_text_safely(output, render(cases))
    failed = any(c.outcome in ("failed", "error") for c in cases)
    return 1 if failed or not cases else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
