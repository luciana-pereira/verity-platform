"""Leitura, só leitura, dos documentos de achado em `lab/findings/*.md`.

Extrai os poucos campos estruturados do cabeçalho (lista com marcadores logo após o título) com
regras simples e explícitas, e devolve o resto do documento como seções de texto, na ordem
original. Nada é reescrito, resumido ou interpretado como HTML: a interface pública exibe o
corpo como texto pré-formatado.
"""

import re
from pathlib import Path

from verity.security_assurance.domain.model import Finding, FindingSection

_TITLE = re.compile(r"^# (LAB-\d+): (.+)$")
_HEADER_LINE = re.compile(r"^- ([^:]+):(?: (.*))?$")
_SECTION = re.compile(r"^## (.+)$")
_CWE = re.compile(r"\bCWE-\d+\b")
_ASVS = re.compile(r"\bV\d+\.\d+\.\d+\b")
_BOLD_MARKERS = re.compile(r"\*\*")


def _strip_markup(text: str) -> str:
    """Remove só `**negrito**` e `` `código` `` do texto de uma linha do cabeçalho, sem tocar
    em outro conteúdo; usado para os campos curtos (status, severidade), não para o corpo."""
    return _BOLD_MARKERS.sub("", text).replace("`", "").strip()


def parse_finding(text: str) -> Finding:
    """Lança `ValueError` se o documento não seguir a estrutura esperada (sem adivinhar)."""
    lines = text.splitlines()
    title_match = _TITLE.match(lines[0]) if lines else None
    if title_match is None:
        raise ValueError("documento de achado sem título no formato '# LAB-NNN: ...'")
    finding_id, title = title_match.group(1), title_match.group(2)

    body_start = len(lines)
    for index, line in enumerate(lines[1:], start=1):
        if line.startswith("## "):
            body_start = index
            break

    # Agrupa cada item de topo nível do cabeçalho ("- Campo: valor", sem indentação) com as
    # linhas de continuação que vêm depois (sem marcador, ou um sub-item indentado como
    # "  - Correção de ...", que começa um novo bloco, mas não é de topo nível). Isso é
    # necessário porque alguns campos (ex.: "Controles OWASP ASVS...") se estendem por várias
    # linhas antes de uma lista de sub-itens.
    header_items: list[tuple[str, str, str]] = []  # (key, first_line_value, full_text)
    index = 1
    while index < body_start:
        line = lines[index]
        match = _HEADER_LINE.match(line)
        if match and not line.startswith("  "):
            key, value = match.group(1).strip(), (match.group(2) or "")
            block = [value]
            index += 1
            while index < body_start and not re.match(r"^- |^  - ", lines[index]):
                block.append(lines[index])
                index += 1
            header_items.append((key, _strip_markup(value), " ".join(block)))
        else:
            index += 1

    header = {key: value for key, value, _ in header_items}
    origin_match = re.search(r"`(LAB|SELF)`", header.get("Origem", ""))
    cwe_block = next((full for key, _, full in header_items if key == "CWE"), "")
    cwe_match = _CWE.search(cwe_block)
    asvs_block = next((full for key, _, full in header_items if key.startswith("Controle")), "")
    asvs_refs = tuple(dict.fromkeys(_ASVS.findall(asvs_block)))

    sections = []
    current_heading: str | None = None
    current_lines: list[str] = []
    for line in lines[body_start:]:
        match = _SECTION.match(line)
        if match:
            if current_heading is not None:
                sections.append(FindingSection(current_heading, "\n".join(current_lines).strip()))
            current_heading = match.group(1).strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_heading is not None:
        sections.append(FindingSection(current_heading, "\n".join(current_lines).strip()))

    return Finding(
        finding_id=finding_id,
        title=title,
        origin=origin_match.group(1) if origin_match else "LAB",
        status=_strip_markup(header.get("Status", "")),
        severity=header.get("Severidade", ""),
        cwe=cwe_match.group(0) if cwe_match else None,
        asvs_refs=asvs_refs,
        sections=tuple(sections),
    )


class MarkdownFindingSource:
    """Lê todo arquivo `LAB-*.md` de `findings_dir`, em ordem alfabética de nome de arquivo."""

    def __init__(self, findings_dir: Path) -> None:
        self._dir = findings_dir

    def list_findings(self) -> tuple[Finding, ...]:
        if not self._dir.is_dir():
            return ()
        paths = sorted(self._dir.glob("LAB-*.md"))
        return tuple(parse_finding(path.read_text(encoding="utf-8")) for path in paths)
