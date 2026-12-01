"""Modelo da visão pública de um achado de laboratório (D-10).

Campos extraídos do cabeçalho de `lab/findings/<id>.md` (lista com marcadores no início do
documento) mais o corpo dividido em seções por título de nível 2 (`## `). Nenhum campo é
inventado: tudo vem do próprio arquivo, lido em tempo de execução.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FindingSection:
    heading: str
    body: str  # texto em Markdown, sem interpretação: a interface exibe como texto pré-formatado


@dataclass(frozen=True)
class Finding:
    finding_id: str  # "LAB-001"
    title: str  # resto do título de nível 1, depois do ID
    origin: str  # "LAB" ou "SELF" (docs/domain/security-assurance.md §2)
    status: str  # ciclo de vida do achado (ex.: "VERIFIED"); texto literal do cabeçalho
    severity: str  # texto literal do cabeçalho, inclui a nota "(qualitativa; ...)"
    cwe: str | None  # ex.: "CWE-89"
    asvs_refs: tuple[str, ...]  # ex.: ("V1.2.4",) ou ("V1.2.1", "V1.2.3", "V1.3.1")
    sections: tuple[FindingSection, ...]  # corpo completo, na ordem do documento
