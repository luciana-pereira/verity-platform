"""Portas da aplicação de Transaction Intelligence."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from verity.transaction_intelligence.application.chain_types import (
    ChainRead,
    ContractState,
    ReadAvailability,
    ReadConfiguration,
)


class ChainReaderPort(Protocol):
    """Leitura somente leitura de redes públicas da D3 (ADR-0005, ADR-0020).

    Não há operação de envio, assinatura nem simulação. A rede local 31337 nunca passa por aqui.
    """

    def availability(self, chain_id: int) -> ReadAvailability: ...

    def configuration(self, chain_id: int) -> ReadConfiguration:
        """ADR-0026: se a rede está habilitada e se tem RPC definido. Nunca expõe endpoint."""
        ...

    def read_transaction(self, chain_id: int, tx_hash: bytes) -> ChainRead | None:
        """None quando a rede responde que a transação não existe. Lança `ChainReadError`."""
        ...

    def read_contract_state(self, chain_id: int, address: bytes, slots: tuple[bytes, ...],
                            budget_ms: int) -> ContractState:
        """`eth_getCode` e `eth_getStorageAt` no bloco mais recente, dentro de `budget_ms`.
        Usado só para identificar o bytecode e ler slots de proxy (ADR-0021). Lança
        `ChainReadError`."""
        ...


# ------------------------------------------------- ABI externa: Sourcify v2 (ADR-0021)

class SourceMatch(StrEnum):
    """Níveis de correspondência devolvidos pelo Sourcify, sem conversão entre eles."""
    EXACT_MATCH = "exact_match"
    MATCH = "match"


@dataclass(frozen=True)
class SourcifyContract:
    """Resposta do Sourcify já conferida quanto ao formato; a coerência é conferida na aplicação."""
    chain_id: str
    address: str
    match: SourceMatch | None
    creation_match: SourceMatch | None
    runtime_match: SourceMatch | None
    abi: object  # lista crua, validada por `parse_abi` no domínio
    runtime_bytecode: bytes | None


class AbiSourceFailure(StrEnum):
    DISABLED = "SOURCE_DISABLED"
    TIMEOUT = "SOURCE_TIMEOUT"
    RATE_LIMITED = "SOURCE_RATE_LIMITED"
    UNAVAILABLE = "SOURCE_UNAVAILABLE"
    CIRCUIT_OPEN = "SOURCE_TEMPORARILY_DISABLED"
    INVALID_RESPONSE = "SOURCE_INVALID_RESPONSE"


class AbiSourceError(Exception):
    def __init__(self, failure: AbiSourceFailure) -> None:
        super().__init__(failure.value)
        self.failure = failure


class ContractAbiSourcePort(Protocol):
    """Fonte complementar de ABI verificada (ADR-0021). Recebe só rede e endereço públicos."""

    def fetch(self, chain_id: int, address: bytes, timeout_ms: int) -> SourcifyContract | None:
        """None quando o contrato não está verificado na fonte. Lança `AbiSourceError`."""
        ...
