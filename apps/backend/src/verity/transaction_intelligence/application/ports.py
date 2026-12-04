"""Portas da aplicação de Transaction Intelligence."""

from typing import Protocol

from verity.transaction_intelligence.application.chain_types import ChainRead, ReadAvailability


class ChainReaderPort(Protocol):
    """Leitura somente leitura de redes públicas da D3 (ADR-0005, ADR-0020).

    Não há operação de envio, assinatura nem simulação. A rede local 31337 nunca passa por aqui.
    """

    def availability(self, chain_id: int) -> ReadAvailability: ...

    def read_transaction(self, chain_id: int, tx_hash: bytes) -> ChainRead | None:
        """None quando a rede responde que a transação não existe. Lança `ChainReadError`."""
        ...
