"""Porta da aplicação de Security Assurance (DR-02). Implementação em
`verity.security_assurance.infrastructure`. Sem lógica de domínio: só repassa a leitura dos
documentos de achado, por isso não é uma porta de `domain/` (convenção do repositório, ver
`trust/application/ports.py`)."""

from typing import Protocol

from verity.security_assurance.domain.model import Finding


class FindingSourcePort(Protocol):
    """Lista os achados disponíveis, na ordem canônica (por ID)."""

    def list_findings(self) -> tuple[Finding, ...]: ...
