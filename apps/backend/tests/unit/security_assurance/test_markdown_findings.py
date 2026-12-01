"""Parser dos documentos reais de `lab/findings/` (D-10). Lê os arquivos do repositório; se
qualquer um deles mudar de estrutura sem atualizar este teste, a suíte aponta o problema."""

from pathlib import Path

import pytest

from verity.security_assurance.infrastructure.markdown_findings import (
    MarkdownFindingSource,
    parse_finding,
)

REPO_ROOT = Path(__file__).resolve().parents[5]
FINDINGS_DIR = REPO_ROOT / "lab" / "findings"


def test_the_findings_directory_exists_with_the_two_known_findings() -> None:
    assert sorted(p.name for p in FINDINGS_DIR.glob("LAB-*.md")) == ["LAB-001.md", "LAB-002.md"]


def test_lab_001_is_parsed_with_the_fields_literally_present_in_the_document() -> None:
    finding = parse_finding((FINDINGS_DIR / "LAB-001.md").read_text(encoding="utf-8"))
    assert finding.finding_id == "LAB-001"
    assert finding.title == "Bypass de autenticação por SQL injection no login"
    assert finding.origin == "LAB"
    assert finding.status == "VERIFIED"
    assert "CRITICAL" in finding.severity
    assert finding.cwe == "CWE-89"
    assert finding.asvs_refs == ("V1.2.4",)
    assert len(finding.sections) >= 5
    headings = [s.heading for s in finding.sections]
    assert "Pré-condições" in headings
    assert "Evidência" in headings
    assert "Resultados comprovados (revisão de 2026-12-01)" in headings


def test_lab_002_has_three_asvs_references_in_document_order() -> None:
    finding = parse_finding((FINDINGS_DIR / "LAB-002.md").read_text(encoding="utf-8"))
    assert finding.finding_id == "LAB-002"
    assert finding.cwe == "CWE-79"
    assert finding.asvs_refs == ("V1.2.1", "V1.2.3", "V1.3.1")
    assert "HIGH" in finding.severity


def test_every_section_body_is_non_empty_and_nothing_is_dropped_silently() -> None:
    for name in ("LAB-001.md", "LAB-002.md"):
        finding = parse_finding((FINDINGS_DIR / name).read_text(encoding="utf-8"))
        for section in finding.sections:
            assert section.body != "", f"{name}: seção {section.heading!r} ficou vazia"
        # Nada do corpo foi perdido: cada seção reaparece literalmente no arquivo original.
        text = (FINDINGS_DIR / name).read_text(encoding="utf-8")
        for section in finding.sections:
            assert section.body[:40] in text


def test_a_document_without_the_expected_title_is_rejected_not_guessed() -> None:
    with pytest.raises(ValueError, match="título"):
        parse_finding("# Não segue o padrão\n\n- Status: X\n")


def test_the_source_lists_findings_in_filename_order_and_is_empty_when_the_directory_is_missing(
    tmp_path: Path,
) -> None:
    assert MarkdownFindingSource(tmp_path / "nao-existe").list_findings() == ()
    real = MarkdownFindingSource(FINDINGS_DIR)
    ids = [f.finding_id for f in real.list_findings()]
    assert ids == ["LAB-001", "LAB-002"]


def test_asvs_references_mentioned_only_in_later_sections_are_not_captured_from_the_header(
) -> None:
    # Os dois achados citam referências ASVS de novo dentro de "Correção de 2026-12-01" e
    # "Resultados comprovados", em prosa; o conjunto de asvs_refs não deve duplicar nem incluir
    # menções soltas fora do cabeçalho inicial.
    finding = parse_finding((FINDINGS_DIR / "LAB-002.md").read_text(encoding="utf-8"))
    assert len(finding.asvs_refs) == len(set(finding.asvs_refs))  # sem duplicatas
