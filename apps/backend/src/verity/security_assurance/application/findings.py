"""Caso de uso: listar os achados visíveis publicamente (só leitura)."""

from verity.security_assurance.application.ports import FindingSourcePort
from verity.security_assurance.domain.model import Finding


class ListFindings:
    def __init__(self, source: FindingSourcePort) -> None:
        self._source = source

    def execute(self) -> tuple[Finding, ...]:
        return self._source.list_findings()
