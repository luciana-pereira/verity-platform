"""Relatório do laboratório D-10 a partir dos resultados JUnit do workflow `security-lab.yml`.
Só biblioteca padrão. Não inventa resultado: requisito sem teste executado aparece como
"não executado"; teste ausente do JUnit aparece como "sem resultado".
Uso: python3 lab/report.py <diretório com *.xml> <saída.md>
"""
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


def read_cases(directory: Path) -> list[Case]:
    cases: list[Case] = []
    for path in sorted(directory.glob("**/*.xml")):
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


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    cases = read_cases(Path(argv[1]))
    Path(argv[2]).write_text(render(cases), encoding="utf-8")
    failed = any(c.outcome in ("failed", "error") for c in cases)
    return 1 if failed or not cases else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
